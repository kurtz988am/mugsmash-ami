#!/usr/bin/env python3
"""Pass 1 of the video usage profile: per-frame metrics for one capture run.

Input : <run>/capture.vfr.gz (+ <run>/snap/*.png) from tools/mame/lua/video_capture.lua
Output: <run>/frames.npz      per-frame metric arrays (one entry per captured frame) and
                              per-frame sprites-per-scanline counts
        <run>/blocks.npz      per 60-frame block: packed bitsets of visible sprite tiles,
                              FG/BG tiles, colour-RAM entries, palettes, per-entry palette
                              change counts, RGB colour
                              lists, BG+FG composite cell keys and the work-RAM dump
                              taken at the block start
        <run>/linehist.npy    histogram [line, n] of sprites per scanline
        <run>/groups.json     metasprite composition statistics (sampled frames)
        <run>/validate.json   pixel comparison of the reference renderer vs MAME snapshots

Everything written here is ROM/RAM-derived and stays under build/.

Usage:
  tools/.venv/bin/python tools/analysis/video_analyze.py build/video/runs/<run> [--max-frames N]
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
from video_gfx import H, N_BG, N_SPR, VIS_Y0, W, Renderer, pal_rgb  # noqa: E402

BLOCK = 60          # frames per aggregation block (= work-RAM dump period)
GROUP_EVERY = 10    # metasprite grouping on every Nth frame

# per-frame integer metrics (column order of frames.npz["m"])
COLS = [
    "frame",
    # write counts from the taps and beam line of first/last write
    "w_v0", "w_v1", "w_pal", "w_scr", "w_spr",
    "vp_v0_a", "vp_v0_b", "vp_v1_a", "vp_v1_b", "vp_pal_a", "vp_pal_b",
    "vp_scr_a", "vp_scr_b", "vp_spr_a", "vp_spr_b",
    # scroll: raw registers and MAME-applied values
    "r0", "r1", "r2", "r3", "fg_x", "fg_y", "bg_x", "bg_y",
    # content changes vs previous frame
    "chg_v0", "chg_v1", "chg_pal", "chg_spr",
    # sprites
    "spr_nonzero", "spr_vis", "spr_vis_nb", "spr_offscreen_nz", "spr_blank_vis",
    "spr_opaque_px", "spr_cover_px", "spr_line_bbox", "spr_line_opq",
    "spr_line_bbox_play", "spr_pals", "spr_flipx", "spr_bit6", "spr_tiles",
    "spr_num_hi",  # entries whose tile number >= 24576 (wraps in MAME)
    # tilemaps
    "fg_tiles_vis", "bg_tiles_vis", "fg_opaque_px", "fg_final_px", "bg_final_px",
    "fg_flip", "bg_flip", "fg_attr_x", "bg_attr_x", "fg_code_hi", "bg_code_hi",
    "fg_flip_vis", "bg_flip_vis",
    # colours on the final frame
    "rgb", "idx", "idx_spr", "idx_fg", "idx_bg", "rgb_spr", "rgb_fg", "rgb_bg",
    "pals_vis_spr", "pals_vis_fg", "pals_vis_bg", "rgb_pal_used",
    "same_scroll", "combo_vis",
    "rgb_pf", "rgb_spr_mid", "idx_spr_mid",
    "spr_maxdup",                       # most repeats of one tile code among visible non-blank sprites
] + [f"spr_pal{i}" for i in range(16)]  # visible non-blank sprites per sprite palette
MID_Y0, MID_Y1 = 48, 232   # screen lines used for "sprite colours outside the HUD bands"
LAYERS = (("spr", 0, 0x100), ("fg", 0x100, 0x200), ("bg", 0x200, 0x300))
CI = {c: i for i, c in enumerate(COLS)}
PLAY_Y0 = 48   # lines >= this (screen coords, 8..247 visible) treated as "below the top HUD"


def tile_window(sx: int, sy: int):
    rows = (np.arange(((VIS_Y0 + sy) >> 4), ((VIS_Y0 + H - 1 + sy) >> 4) + 1)) & 31
    cols = (np.arange((sx >> 4), ((W - 1 + sx) >> 4) + 1)) & 31
    return (rows[:, None] * 32 + cols[None, :]).ravel()


def group_sprites(s, idxs):
    """Metasprite grouping: consecutive (RAM order) visible non-blank entries with the
    same attribute word whose 16x16 boxes touch a box already in the group."""
    groups = []
    cur = []
    for i in idxs:
        if cur and s["attr"][i] == s["attr"][cur[-1]] and any(
                abs(int(s["x"][i]) - int(s["x"][j])) <= 16 and abs(int(s["y"][i]) - int(s["y"][j])) <= 16
                for j in cur):
            cur.append(i)
        else:
            if cur:
                groups.append(cur)
            cur = [i]
    if cur:
        groups.append(cur)
    return groups


def analyze(run: Path, max_frames: int | None = None) -> None:
    t0 = time.time()
    R = Renderer()
    spr_npix = R.spr_npix
    spr_rows = R.spr_opaque.any(2)            # (N,16) rows with opaque pixels
    bg_npix = R.bg_npix
    rows_out = []
    lines_out = []    # per frame: visible non-blank sprite pieces per screen line (uint8[240])
    blocks = {}       # block id -> dict of accumulators
    linehist = np.zeros((H, 160), np.int64)
    grp_sizes = Counter()
    grp_dims = Counter()
    grp_per_frame = []
    validate = {}
    snapdir = run / "snap"
    snaps = {int(p.stem[1:]): p for p in snapdir.glob("f*.png")} if snapdir.exists() else {}
    prev = None
    n = 0
    for fr in read_capture(run / "capture.vfr.gz"):
        if max_frames and n >= max_frames:
            break
        n += 1
        m = np.zeros(len(COLS), np.int64)
        m[CI["frame"]] = fr.frame
        for k, c in zip(("vram0", "vram1", "pal", "scroll", "spr"), ("v0", "v1", "pal", "scr", "spr")):
            m[CI["w_" + c]] = fr.writes[k]
            m[CI[f"vp_{c}_a"]], m[CI[f"vp_{c}_b"]] = fr.vpos[k]
        for i in range(4):
            m[CI[f"r{i}"]] = fr.regs[i]
        fx, fy, bx, by = (v & 511 for v in fr.scroll)
        m[CI["fg_x"]], m[CI["fg_y"]], m[CI["bg_x"]], m[CI["bg_y"]] = fx, fy, bx, by
        pdiff = None
        if prev is None:
            for c in ("chg_v0", "chg_v1", "chg_pal", "chg_spr"):
                m[CI[c]] = -1
        else:
            m[CI["chg_v0"]] = np.count_nonzero((fr.vram0 != prev.vram0).reshape(1024, 2).any(1))
            m[CI["chg_v1"]] = np.count_nonzero((fr.vram1 != prev.vram1).reshape(1024, 2).any(1))
            pdiff = fr.pal != prev.pal
            m[CI["chg_pal"]] = np.count_nonzero(pdiff)
            m[CI["chg_spr"]] = np.count_nonzero((fr.spr != prev.spr).any(1))

        # ---- render (same composition as MAME) ----
        out, s, vis = R.render(fr.vram0, fr.vram1, fr.spr, (fx, fy, bx, by), layers=(True, True, False))
        fgwin = R.window(R.layer_image(0, fr.vram0), fx, fy)
        m[CI["fg_opaque_px"]] = np.count_nonzero(fgwin)
        nonzero = fr.spr.any(1)
        blank = spr_npix[s["code"]] == 0
        visn = vis & ~blank
        m[CI["spr_nonzero"]] = nonzero.sum()
        m[CI["spr_vis"]] = vis.sum()
        m[CI["spr_vis_nb"]] = visn.sum()
        m[CI["spr_blank_vis"]] = (vis & blank).sum()
        m[CI["spr_offscreen_nz"]] = (nonzero & ~vis).sum()
        m[CI["spr_flipx"]] = (s["flipx"][visn]).sum()
        m[CI["spr_bit6"]] = (s["bit6"][nonzero]).sum()
        m[CI["spr_num_hi"]] = (s["num"][nonzero] >= N_SPR).sum()
        vi = np.nonzero(visn)[0]
        m[CI["spr_pals"]] = len(set(s["col"][vi].tolist()))
        m[CI["spr_tiles"]] = len(set(s["code"][vi].tolist()))
        if len(vi):
            m[CI["spr_maxdup"]] = int(np.bincount(s["code"][vi]).max())
            pc = np.bincount(s["col"][vi], minlength=16)
            for i in range(16):
                m[CI[f"spr_pal{i}"]] = pc[i]
        line_bbox = np.zeros(H, np.int32)
        line_opq = np.zeros(H, np.int32)
        opx = 0
        for i in vi:
            R.blit(out, s, i)
            y = int(s["y"][i]) - VIS_Y0
            x = int(s["x"][i])
            y0, y1 = max(y, 0), min(y + 16, H)
            x0, x1 = max(x, 0), min(x + 16, W)
            line_bbox[y0:y1] += 1
            line_opq[y0:y1] += spr_rows[s["code"][i]][y0 - y:y1 - y]
            if x0 == x and x1 == x + 16 and y0 == y and y1 == y + 16:
                opx += int(spr_npix[s["code"][i]])
            else:
                opx += int(R.spr_opaque[s["code"][i]][y0 - y:y1 - y, x0 - x:x1 - x].sum())
        m[CI["spr_opaque_px"]] = opx
        m[CI["spr_line_bbox"]] = line_bbox.max(initial=0)
        m[CI["spr_line_opq"]] = line_opq.max(initial=0)
        m[CI["spr_line_bbox_play"]] = line_bbox[PLAY_Y0 - VIS_Y0:].max(initial=0)
        np.add.at(linehist, (np.arange(H), np.minimum(line_bbox, 159)), 1)
        lines_out.append(np.minimum(line_bbox, 255).astype(np.uint8))

        # ---- validation against MAME snapshots ----
        if fr.frame in snaps:
            from PIL import Image
            ref = np.asarray(Image.open(snaps[fr.frame]).convert("RGB"))
            mine = R.to_rgb(out, fr.pal)
            validate[fr.frame] = int((ref != mine).any(-1).sum()) if ref.shape == mine.shape else -1

        # ---- colours ----
        cnt = np.bincount(out.ravel(), minlength=0x300)
        present = np.nonzero(cnt)[0]
        lut = pal_rgb(fr.pal)
        m[CI["rgb"]] = len(np.unique(lut[present]))
        m[CI["idx"]] = len(present)
        for lname, lo, hi in (("spr", 0, 0x100), ("fg", 0x100, 0x200), ("bg", 0x200, 0x300)):
            p = present[(present >= lo) & (present < hi)]
            m[CI["idx_" + lname]] = len(p)
            m[CI["rgb_" + lname]] = len(np.unique(lut[p]))
            m[CI["pals_vis_" + lname]] = len(np.unique(p >> 4))
        pf = present[present >= 0x100]
        m[CI["rgb_pf"]] = len(np.unique(lut[pf]))
        mid = out[MID_Y0 - VIS_Y0:MID_Y1 - VIS_Y0]
        pm = np.unique(mid[mid < 0x100])
        m[CI["idx_spr_mid"]] = len(pm)
        m[CI["rgb_spr_mid"]] = len(np.unique(lut[pm]))
        m[CI["spr_cover_px"]] = int(cnt[:0x100].sum())
        m[CI["fg_final_px"]] = int(cnt[0x100:0x200].sum())
        m[CI["bg_final_px"]] = int(cnt[0x200:].sum())

        # ---- tilemaps ----
        a0, c0 = fr.vram0[0::2], fr.vram0[1::2]
        a1, c1 = fr.vram1[0::2], fr.vram1[1::2]
        m[CI["fg_flip"]] = np.count_nonzero(a0 & 0xC0)
        m[CI["bg_flip"]] = np.count_nonzero(a1 & 0xC0)
        m[CI["fg_attr_x"]] = np.count_nonzero(a0 & 0xFF30)
        m[CI["bg_attr_x"]] = np.count_nonzero(a1 & 0xFF30)
        m[CI["fg_code_hi"]] = np.count_nonzero(c0 >= N_BG)
        m[CI["bg_code_hi"]] = np.count_nonzero(c1 >= N_BG)
        wf = tile_window(fx, fy)
        wb = tile_window(bx, by)
        fcodes = c0[wf].astype(np.int64) % N_BG
        fvis = bg_npix[fcodes] > 0                         # FG tiles with any opaque pixel
        bcodes = c1[wb].astype(np.int64) % N_BG
        m[CI["fg_tiles_vis"]] = len(np.unique(fcodes[fvis]))
        m[CI["bg_tiles_vis"]] = len(np.unique(bcodes))
        m[CI["fg_flip_vis"]] = np.count_nonzero(a0[wf][fvis] & 0xC0)
        m[CI["bg_flip_vis"]] = np.count_nonzero(a1[wb] & 0xC0)

        # composite cells: when both layers have the same applied scroll their 16x16
        # grids coincide, so BG+FG could be pre-merged into one layer of unique cells
        same = (fx == bx) and (fy == by)
        m[CI["same_scroll"]] = int(same)
        if same:
            fpart = np.where(fvis, ((a0[wf].astype(np.int64) & 0xCF) << 16) | c0[wf].astype(np.int64), 0)
            key = (((a1[wb].astype(np.int64) & 0xCF) << 16 | c1[wb].astype(np.int64)) << 32) | fpart
            m[CI["combo_vis"]] = len(np.unique(key))
            combo_frame = key
        else:
            combo_frame = None

        # palettes referenced by visible things (shared format: entry/16 -> 0..47)
        pal_ref = np.zeros(48, bool)
        pal_ref[np.unique(s["col"][vi])] = True
        pal_ref[16 + np.unique(a0[wf][fvis] & 15)] = True
        pal_ref[32 + np.unique(a1[wb] & 15)] = True
        used_entries = (np.arange(0x300) >> 4)
        m[CI["rgb_pal_used"]] = len(np.unique(lut[pal_ref[used_entries]]))

        # ---- block accumulators ----
        b = fr.frame // BLOCK
        B = blocks.get(b)
        if B is None:
            B = blocks[b] = dict(spr=np.zeros(N_SPR, bool), fg=np.zeros(N_BG, bool), bg=np.zeros(N_BG, bool),
                                 idx=np.zeros(0x300, bool), pal=np.zeros(48, bool),
                                 rgb={k: set() for k in ("all", "spr", "fg", "bg", "spr_mid")},
                                 palram=fr.pal.copy(),
                                 combo=set(), palchg=np.zeros(0x300, np.int32), ram=None, nfr=0,
                                 first=fr.frame)
        B["spr"][s["code"][vi]] = True
        B["fg"][fcodes[fvis]] = True
        B["bg"][bcodes] = True
        B["idx"][present] = True
        B["pal"] |= pal_ref
        B["rgb"]["all"].update(lut[present].tolist())
        for lname, lo, hi in LAYERS:
            B["rgb"][lname].update(lut[present[(present >= lo) & (present < hi)]].tolist())
        B["rgb"]["spr_mid"].update(lut[pm].tolist())
        if pdiff is not None:
            B["palchg"] += pdiff
        if combo_frame is not None:
            B["combo"].update(combo_frame.tolist())
        B["nfr"] += 1
        if fr.ram is not None and B["ram"] is None:
            B["ram"] = np.frombuffer(fr.ram, np.uint8)

        # ---- metasprite grouping (sampled) ----
        if fr.frame % GROUP_EVERY == 0 and len(vi):
            gs = group_sprites(s, vi)
            grp_per_frame.append(len(gs))
            for g in gs:
                grp_sizes[len(g)] += 1
                xs = s["x"][g]
                ys = s["y"][g]
                grp_dims[f"{(xs.max() - xs.min()) // 16 + 1}x{(ys.max() - ys.min()) // 16 + 1}"] += 1

        rows_out.append(m)
        prev = fr
        if n % 5000 == 0:
            print(f"{run.name}: {n} frames, {time.time() - t0:.0f}s", file=sys.stderr, flush=True)

    M = np.array(rows_out, np.int64)
    np.savez_compressed(run / "frames.npz", m=M, cols=np.array(COLS),
                        lines=np.array(lines_out, np.uint8).reshape(-1, H))
    bids = sorted(blocks)
    ram = np.zeros((len(bids), 0x10000), np.uint8)
    has_ram = np.zeros(len(bids), bool)
    rgb_lists = {k: [] for k in ("all", "spr", "fg", "bg", "spr_mid")}
    rgb_off = {k: [0] for k in rgb_lists}
    combo_lists, combo_off = [], [0]
    for k, b in enumerate(bids):
        if blocks[b]["ram"] is not None:
            ram[k] = blocks[b]["ram"]
            has_ram[k] = True
        for k in rgb_lists:
            r = np.array(sorted(blocks[b]["rgb"][k]), np.int32)
            rgb_lists[k].append(r)
            rgb_off[k].append(rgb_off[k][-1] + len(r))
        cmb = np.array(sorted(blocks[b]["combo"]), np.int64)
        combo_lists.append(cmb)
        combo_off.append(combo_off[-1] + len(cmb))
    np.savez_compressed(
        run / "blocks.npz",
        block=np.array(bids), first=np.array([blocks[b]["first"] for b in bids]),
        nfr=np.array([blocks[b]["nfr"] for b in bids]),
        spr=np.packbits(np.array([blocks[b]["spr"] for b in bids]), axis=1),
        fg=np.packbits(np.array([blocks[b]["fg"] for b in bids]), axis=1),
        bg=np.packbits(np.array([blocks[b]["bg"] for b in bids]), axis=1),
        idx=np.array([blocks[b]["idx"] for b in bids]),
        pal=np.array([blocks[b]["pal"] for b in bids]),
        palchg=np.array([blocks[b]["palchg"] for b in bids]),
        palram=np.array([blocks[b]["palram"] for b in bids]),
        **{f"rgb_{k}": np.concatenate(v) if v else np.zeros(0, np.int32) for k, v in rgb_lists.items()},
        **{f"rgb_{k}_off": np.array(v) for k, v in rgb_off.items()},
        combo=np.concatenate(combo_lists) if combo_lists else np.zeros(0, np.int64),
        combo_off=np.array(combo_off), ram=ram, has_ram=has_ram)
    np.save(run / "linehist.npy", linehist)
    (run / "groups.json").write_text(json.dumps({
        "method": f"every {GROUP_EVERY}th frame; consecutive visible non-blank entries with equal attr word and touching 16x16 boxes",
        "frames_sampled": len(grp_per_frame),
        "groups_per_frame_max": max(grp_per_frame, default=0),
        "groups_per_frame_mean": float(np.mean(grp_per_frame)) if grp_per_frame else 0,
        "size_hist": {str(k): v for k, v in sorted(grp_sizes.items())},
        "dims_hist": dict(grp_dims.most_common(40)),
    }, indent=1))
    (run / "validate.json").write_text(json.dumps({str(k): v for k, v in sorted(validate.items())}, indent=1))
    print(f"{run.name}: done {n} frames in {time.time() - t0:.0f}s; validation mismatches: "
          f"{sum(1 for v in validate.values() if v)} of {len(validate)} snapshots", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--max-frames", type=int)
    a = ap.parse_args()
    for r in a.runs:
        analyze(r, a.max_frames)
    return 0


if __name__ == "__main__":
    sys.exit(main())
