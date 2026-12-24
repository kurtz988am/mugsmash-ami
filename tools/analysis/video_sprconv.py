#!/usr/bin/env python3
"""Video profile, sprite-RAM convention check (complements video_extra.py).

Classifies every one of the 1024 sprite-RAM entries on sampled frames of a capture
run and reports how the game lays out and retires entries, in words and counts only
(no RAM bytes are written to tracked files); also counts the sprite
tiles drawn unflipped / x-flipped (pre-flipped storage sizing) and the palettes used
by the HUD slots (index >= 534), and on EVERY game frame how many drawn world pieces
(index < 534) are new or changed (x, y, tile, attr) versus the previous frame, split
into frames without and with a scroll change (dirty-rectangle potential):
  Z  all 8 words zero
  A  visible and non-blank (draws pixels)
  B  on screen but the tile has no opaque pixel (blank spacer)
  O  non-zero but entirely off screen
Per entry index it accumulates class frequencies over game frames (players byte
$1C01A9 != 0 in the 60-frame work-RAM dump) and over attract frames, then prints
the dominant-class layout as index ranges, the off-screen reasons per region,
the length of the dynamic list (first zero entry at or after index 50) and
whether everything after it up to the next region is zero.

Usage:
  tools/.venv/bin/python tools/analysis/video_sprconv.py build/video/runs/<run> [--step 60]
Output: <run>/sprconv.json (build/ only) and a short text summary on stdout.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_capture_io import read_capture  # noqa: E402
from video_gfx import VIS_Y0, VIS_Y1, W, Renderer  # noqa: E402

RAM_PLAYERS = 0x1A9
DYN0 = 50                      # first entry of the vblank-copied list (code map)
REGIONS = ((0, 50), (50, 350), (350, 534), (534, 1024))
CLS = "ZABO"


def layout(freq: np.ndarray, min_frac: float = 0.02) -> list[str]:
    """Index ranges with the same 'classes seen in >= min_frac of frames' signature."""
    sig = ["".join(c for k, c in enumerate(CLS) if freq[i, k] >= min_frac) for i in range(len(freq))]
    out, start = [], 0
    for i in range(1, len(sig) + 1):
        if i == len(sig) or sig[i] != sig[start]:
            seg = freq[start:i].mean(0)
            pct = " ".join(f"{c}{100 * seg[k]:.0f}%" for k, c in enumerate(CLS) if seg[k] >= 0.005)
            out.append(f"{start}-{i - 1}: {pct}")
            start = i
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--step", type=int, default=60)
    a = ap.parse_args()
    R = Renderer()
    npix = R.spr_npix
    acc = {"game": np.zeros((1024, 4), np.int64), "attract": np.zeros((1024, 4), np.int64)}
    nfr = Counter()
    off = Counter()
    offy = Counter()
    hi_bytes = Counter()
    dyn_len = []
    dyn_tail_zero = 0
    in_game = False
    flip_codes = [np.zeros(len(npix), bool), np.zeros(len(npix), bool)]   # drawn unflipped / x-flipped
    hud_pals = Counter()
    prev_set, prev_scroll = None, None
    chg = {"still": [], "scroll": []}   # per game frame: world pieces (index < 534) new/changed vs previous frame
    tot = {"still": [], "scroll": []}
    for fr in read_capture(a.run / "capture.vfr.gz"):
        if fr.ram is not None:
            in_game = fr.ram[RAM_PLAYERS] != 0
        # frame-to-frame persistence of drawn world pieces (every frame, not only sampled ones)
        s0 = R.decode_sprites_ram(fr.spr)
        d0 = fr.spr.any(1) & R.visible_mask(s0) & (npix[s0["code"]] > 0)
        d0[534:] = False
        cur = set(zip(s0["x"][d0].tolist(), s0["y"][d0].tolist(), s0["code"][d0].tolist(), s0["attr"][d0].tolist()))
        if in_game and prev_set is not None:
            k = "still" if fr.scroll == prev_scroll else "scroll"
            chg[k].append(len(cur - prev_set))
            tot[k].append(len(cur))
        prev_set, prev_scroll = cur, fr.scroll
        if fr.frame % a.step:
            continue
        mode = "game" if in_game else "attract"
        nfr[mode] += 1
        spr = fr.spr
        s = R.decode_sprites_ram(spr)
        nz = spr.any(1)
        vis = R.visible_mask(s)
        blank = npix[s["code"]] == 0
        cls = np.zeros(1024, np.int64)               # Z
        cls[nz & vis & ~blank] = 1                   # A
        cls[nz & vis & blank] = 2                    # B
        cls[nz & ~vis] = 3                           # O
        acc[mode][np.arange(1024), cls] += 1
        if mode != "game":
            continue
        for i in np.nonzero(cls == 3)[0]:
            y, x = int(s["y"][i]), int(s["x"][i])
            r = []
            if y >= VIS_Y1:
                r.append("y>=248")
            if y + 15 < VIS_Y0:
                r.append("y<-7")
            if x >= W:
                r.append("x>=320")
            if x <= -16:
                r.append("x<=-16")
            reg = next(f"{lo}-{hi - 1}" for lo, hi in REGIONS if lo <= i < hi)
            off[f"{reg}:{'+'.join(r)}"] += 1
            offy[f"{reg}:ymsb={(int(s['attr'][i]) >> 4) & 1}"] += 1
        act = cls == 1
        for fl in (0, 1):
            flip_codes[fl][s["code"][act & (s["flipx"] == fl)]] = True
        hud_pals.update(s["col"][act & (np.arange(1024) >= 534)].tolist())
        for w in range(5):
            hi_bytes[f"w{w}"] += int(((spr[act, w] >> 8) != 0).sum())
        hi_bytes["drawn"] += int(act.sum())
        z = np.nonzero(~nz[DYN0:350])[0]
        n = int(z[0]) if len(z) else 300
        dyn_len.append(n)
        dyn_tail_zero += int((~nz[DYN0 + n:350]).all())
    res = {"run": a.run.name, "step": a.step, "frames_sampled": dict(nfr)}
    for mode, f in acc.items():
        if nfr[mode]:
            res[f"layout_{mode}"] = layout(f / nfr[mode])
            res[f"ever_nonzero_{mode}"] = layout(np.stack([f[:, 0] == nfr[mode], f[:, 0] < nfr[mode],
                                                           np.zeros(1024), np.zeros(1024)], 1).astype(float), 0.5)
    dl = np.array(dyn_len) if dyn_len else np.zeros(1)
    res["game_dyn_list_len"] = {"p50": float(np.percentile(dl, 50)), "p99": float(np.percentile(dl, 99)),
                                "max": int(dl.max()), "mean": round(float(dl.mean()), 1)}
    res["game_frames_zero_after_dyn_list_to_349"] = dyn_tail_zero
    res["game_offscreen_reasons"] = dict(off.most_common(16))
    res["game_offscreen_ymsb"] = dict(offy.most_common(8))
    res["game_drawn_entries_with_nonzero_high_byte"] = dict(hi_bytes)
    res["game_tiles_drawn"] = {"unflipped": int(flip_codes[0].sum()), "xflipped": int(flip_codes[1].sum()),
                               "both": int((flip_codes[0] & flip_codes[1]).sum()),
                               "xflipped_only": int((flip_codes[1] & ~flip_codes[0]).sum()),
                               "any": int((flip_codes[0] | flip_codes[1]).sum())}
    for k in chg:
        if chg[k]:
            c_, t_ = np.array(chg[k]), np.array(tot[k])
            res[f"game_world_pieces_changed_{k}"] = {
                "frames": len(c_), "changed_p50": float(np.percentile(c_, 50)), "changed_p99": float(np.percentile(c_, 99)),
                "changed_max": int(c_.max()), "drawn_p50": float(np.percentile(t_, 50)), "drawn_p99": float(np.percentile(t_, 99)),
                "changed_share_mean": round(float(c_.sum() / max(t_.sum(), 1)), 3)}
    res["game_hud_region_534plus_palettes"] = dict(hud_pals.most_common(6))
    (a.run / "sprconv.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
