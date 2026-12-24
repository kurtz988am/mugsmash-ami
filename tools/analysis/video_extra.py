#!/usr/bin/env python3
"""Supplemental pass of the video usage profile (complements video_analyze.py).

For one capture run (<run>/capture.vfr.gz from tools/mame/lua/video_capture.lua):
  * sprite RAM format checks over ALL frames: which bits of the 8 words per
    entry are ever set (all entries / visible non-blank entries), how unused
    entries look (pattern histogram), whether active entries are packed at the
    start of the table, top-of-RAM index in use;
  * tilemap attribute bits ever set per layer;
  * on every --step'th frame, a full render to measure colour depth as the
    Amiga would see it: distinct colours after reduction to 12-bit RGB444
    (OCS/ECS DAC) per layer and per screen band (top HUD band lines 8..47
    vs. play area 48..247), and which layer draws the HUD band;
  * "referenced" tile sets: every tile code present anywhere in the two
    tilemaps and every non-blank sprite entry (on or off screen), per
    60-frame block (scene labels are applied by video_report.py) - a superset
    of the visible "used" sets.

Outputs (ROM/RAM-derived, build/ only):
  <run>/extra.npz   per-sampled-frame metrics (columns in "cols")
  <run>/extra.json  aggregates
  <run>/extra_ref.npz  referenced tile bitsets per 60-frame block (packed)

Usage:
  tools/.venv/bin/python tools/analysis/video_extra.py build/video/runs/<run> [--step 2]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_capture_io import read_capture  # noqa: E402
from video_gfx import H, N_BG, N_SPR, VIS_Y0, Renderer, pal_rgb  # noqa: E402
BLOCK = 60   # same aggregation block as video_analyze.py (labels are applied per block by video_report.py)

TOP0, TOP1 = 8, 48      # screen lines of the top band (HUD) [8, 48)
COLS = ["frame", "rgb12_all", "rgb12_pf", "rgb12_bg", "rgb12_fg", "rgb12_spr",
        "rgb_top", "rgb_play", "rgb12_top", "rgb12_play", "rgb12_play_pf", "rgb12_play_spr",
        "rgb_play_pf", "rgb_play_spr",
        "top_px_spr", "top_px_fg", "top_px_bg", "play_px_fg", "spr_top_pieces",
        "n_nonzero", "n_active", "last_active", "last_nonzero", "n_zero",
        "fg_scroll_eq_bg"]
CI = {c: i for i, c in enumerate(COLS)}


def rgb12(lut24: np.ndarray) -> np.ndarray:
    """0xRRGGBB (from 5-bit) -> 12-bit key keeping the top 4 bits of each gun."""
    return ((lut24 >> 12) & 0xF00) | ((lut24 >> 8) & 0xF0) | ((lut24 >> 4) & 0xF)


def run_one(run: Path, step: int, max_frames: int = 0) -> None:
    t0 = time.time()
    R = Renderer()
    npix = R.spr_npix
    or_all = np.zeros(8, np.uint16)
    or_act = np.zeros(8, np.uint16)
    unused_pat = Counter()
    zero_unused = 0
    unused_total = 0
    or_v0 = np.uint16(0)
    or_v1 = np.uint16(0)
    attr_hist = {0: Counter(), 1: Counter()}
    ref = {}
    rows = []
    packed_frames = 0
    nfr = 0
    for fr in read_capture(run / "capture.vfr.gz"):
        if max_frames and nfr >= max_frames:
            break
        nfr += 1
        spr = fr.spr
        s = R.decode_sprites_ram(spr)
        vis = R.visible_mask(s)
        nonzero = spr.any(1)
        active = vis & (npix[s["code"]] > 0)
        or_all |= np.bitwise_or.reduce(spr, axis=0)
        if active.any():
            or_act |= np.bitwise_or.reduce(spr[active], axis=0)
        un = ~active
        unused_total += int(un.sum())
        uz = un & ~nonzero
        zero_unused += int(uz.sum())
        unz = spr[un & nonzero]
        if len(unz):
            u, c = np.unique(unz, axis=0, return_counts=True)
            for row, k in zip(u[:64], c[:64]):
                unused_pat[" ".join(f"{w:04x}" for w in row)] += int(k)
        ai = np.nonzero(active)[0]
        n_act = len(ai)
        last_act = int(ai[-1]) if n_act else -1
        if n_act == 0 or last_act + 1 == n_act:
            packed_frames += 1
        a0, a1 = fr.vram0[0::2], fr.vram1[0::2]
        or_v0 |= np.bitwise_or.reduce(a0)
        or_v1 |= np.bitwise_or.reduce(a1)
        if fr.frame % 30 == 0:
            attr_hist[0].update((a0 & 0xFFF0).tolist())
            attr_hist[1].update((a1 & 0xFFF0).tolist())
        blk = fr.frame // BLOCK
        rs = ref.get(blk)
        if rs is None:
            rs = ref[blk] = dict(spr=np.zeros(N_SPR, bool), fg=np.zeros(N_BG, bool), bg=np.zeros(N_BG, bool), n=0)
        rs["spr"][s["code"][nonzero & (npix[s["code"]] > 0)]] = True
        c0 = fr.vram0[1::2].astype(np.int64) % N_BG
        rs["fg"][c0[R.bg_npix[c0] > 0]] = True
        rs["bg"][fr.vram1[1::2].astype(np.int64) % N_BG] = True
        rs["n"] += 1

        if fr.frame % step:
            continue
        sc = tuple(v & 511 for v in fr.scroll)
        idx, s2, vis2 = R.render(fr.vram0, fr.vram1, spr, sc)
        lut = pal_rgb(fr.pal)
        l12 = rgb12(lut)
        m = np.zeros(len(COLS), np.int64)
        m[CI["frame"]] = fr.frame
        pres = np.nonzero(np.bincount(idx.ravel(), minlength=0x300))[0]
        m[CI["rgb12_all"]] = len(np.unique(l12[pres]))
        m[CI["rgb12_pf"]] = len(np.unique(l12[pres[pres >= 0x100]]))
        m[CI["rgb12_fg"]] = len(np.unique(l12[pres[(pres >= 0x100) & (pres < 0x200)]]))
        m[CI["rgb12_bg"]] = len(np.unique(l12[pres[pres >= 0x200]]))
        m[CI["rgb12_spr"]] = len(np.unique(l12[pres[pres < 0x100]]))
        top = idx[TOP0 - VIS_Y0:TOP1 - VIS_Y0]
        play = idx[TOP1 - VIS_Y0:]
        pt = np.unique(top)
        pp = np.unique(play)
        m[CI["rgb_top"]] = len(np.unique(lut[pt]))
        m[CI["rgb_play"]] = len(np.unique(lut[pp]))
        m[CI["rgb12_top"]] = len(np.unique(l12[pt]))
        m[CI["rgb12_play"]] = len(np.unique(l12[pp]))
        m[CI["rgb12_play_pf"]] = len(np.unique(l12[pp[pp >= 0x100]]))
        m[CI["rgb12_play_spr"]] = len(np.unique(l12[pp[pp < 0x100]]))
        m[CI["rgb_play_pf"]] = len(np.unique(lut[pp[pp >= 0x100]]))
        m[CI["rgb_play_spr"]] = len(np.unique(lut[pp[pp < 0x100]]))
        m[CI["top_px_spr"]] = int((top < 0x100).sum())
        m[CI["top_px_fg"]] = int(((top >= 0x100) & (top < 0x200)).sum())
        m[CI["top_px_bg"]] = int((top >= 0x200).sum())
        m[CI["play_px_fg"]] = int(((play >= 0x100) & (play < 0x200)).sum())
        y = s["y"]
        m[CI["spr_top_pieces"]] = int((active & (y + 15 >= TOP0) & (y < TOP1)).sum())
        m[CI["n_nonzero"]] = int(nonzero.sum())
        m[CI["n_active"]] = n_act
        m[CI["last_active"]] = last_act
        nz = np.nonzero(nonzero)[0]
        m[CI["last_nonzero"]] = int(nz[-1]) if len(nz) else -1
        m[CI["n_zero"]] = int((~nonzero).sum())
        m[CI["fg_scroll_eq_bg"]] = int(sc[0] == sc[2] and sc[1] == sc[3])
        rows.append(m)
    M = np.array(rows, np.int64)
    np.savez_compressed(run / "extra.npz", m=M, cols=np.array(COLS))
    labs = sorted(ref)
    np.savez_compressed(run / "extra_ref.npz", block=np.array(labs),
                        spr=np.packbits(np.array([ref[k]["spr"] for k in labs]), axis=1),
                        fg=np.packbits(np.array([ref[k]["fg"] for k in labs]), axis=1),
                        bg=np.packbits(np.array([ref[k]["bg"] for k in labs]), axis=1),
                        n=np.array([ref[k]["n"] for k in labs]))
    J = {
        "frames": nfr, "sampled_frames": len(M), "step": step,
        "sprite_word_or_all_entries": [f"{w:04x}" for w in or_all],
        "sprite_word_or_active_entries": [f"{w:04x}" for w in or_act],
        "unused_entries_total": unused_total, "unused_entries_all_zero": zero_unused,
        "unused_nonzero_patterns_top": dict(unused_pat.most_common(12)),
        "frames_active_entries_packed_from_0": packed_frames,
        "vram0_attr_or": f"{int(or_v0):04x}", "vram1_attr_or": f"{int(or_v1):04x}",
        "vram0_attr_hi_hist_sampled": {f"{k:04x}": v for k, v in attr_hist[0].most_common(12)},
        "vram1_attr_hi_hist_sampled": {f"{k:04x}": v for k, v in attr_hist[1].most_common(12)},
    }
    (run / "extra.json").write_text(json.dumps(J, indent=1))
    print(f"{run.name}: extra done {nfr} frames ({len(M)} rendered) in {time.time() - t0:.0f}s", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--max-frames", type=int, default=0)
    a = ap.parse_args()
    for r in a.runs:
        run_one(r, a.step, a.max_frames)
    return 0


if __name__ == "__main__":
    sys.exit(main())
