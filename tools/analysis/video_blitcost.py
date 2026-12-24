#!/usr/bin/env python3
"""Blitter-load model for the Amiga renderer (video usage profile, A500/OCS sizing).

For every --step'th frame of a capture run it takes the visible non-blank sprite
pieces, splits them into HUD (sprite RAM slots HUD_LO..HUD_HI, measured to be the
score/time/credit overlay drawn in palette 0) and world objects, and counts the
16-bit words a blitter would have to move per bitplane under three strategies:

  piece    every 16x16 piece is its own shifted blit: 2 words x 16 rows
  trimmed  as piece, but only the rows that contain opaque pixels
  group    pieces merged into metasprites (same grouping rule as
           video_analyze.group_sprites) and blitted as one bounding box:
           (ceil(width/16)+1) words x height rows

Output: build/video/blitcost_<run>.json with per-strategy percentiles (over the
run's action frames) of words per bitplane per frame and of the blit count. Cycle costs are applied in the
report (docs/analysis/video-profile.md), not here.

Usage:
  tools/.venv/bin/python tools/analysis/video_blitcost.py build/video/runs/<run> [--step 4]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_analyze import group_sprites  # noqa: E402
from video_capture_io import read_capture  # noqa: E402
from video_gfx import H, VIS_Y0, W, Renderer  # noqa: E402

HUD_LO, HUD_HI = 550, 867   # sprite RAM slots used by the HUD overlay (video-profile.md, sprite RAM map)


def pct(v) -> dict:
    v = np.asarray(v)
    return {"p50": float(np.percentile(v, 50)), "p95": float(np.percentile(v, 95)),
            "p99": float(np.percentile(v, 99)), "max": int(v.max()), "mean": round(float(v.mean()), 1)}


def run_one(run: Path, step: int, out: Path) -> dict:
    R = Renderer()
    rows_opq = R.spr_opaque.any(2)          # (N,16) rows containing opaque pixels
    rec = {k: [] for k in ("frame", "hud_pieces", "world_pieces", "world_groups",
                           "w_piece", "w_trim", "w_group", "hud_w_piece")}
    for fr in read_capture(run / "capture.vfr.gz"):
        if fr.frame % step:
            continue
        rec["frame"].append(fr.frame)
        s = R.decode_sprites_ram(fr.spr)
        act = R.visible_mask(s) & (R.spr_npix[s["code"]] > 0)
        slot = np.arange(1024)
        hud = act & (slot >= HUD_LO) & (slot <= HUD_HI)
        world = act & ~hud
        wi = np.nonzero(world)[0]
        rec["hud_pieces"].append(int(hud.sum()))
        rec["world_pieces"].append(len(wi))
        rec["hud_w_piece"].append(int(hud.sum()) * 32)
        # clip to the visible window like the renderer does
        y = s["y"][wi] - VIS_Y0
        vis_rows = np.clip(np.minimum(y + 16, H) - np.maximum(y, 0), 0, 16)
        rec["w_piece"].append(int((2 * vis_rows).sum()))
        trim = 0
        for i, yy in zip(wi, y):
            r = rows_opq[s["code"][i]].copy()
            lo, hi = max(0, -yy), min(16, H - yy)
            trim += 2 * int(r[lo:hi].sum()) if hi > lo else 0
        rec["w_trim"].append(trim)
        groups = group_sprites(s, wi) if len(wi) else []
        rec["world_groups"].append(len(groups))
        gw = 0
        for g in groups:
            xs, ys = s["x"][g], s["y"][g] - VIS_Y0
            x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 16, W)
            y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 16, H)
            if x1 > x0 and y1 > y0:
                gw += ((x1 - x0 + 15) // 16 + 1) * (y1 - y0)
        rec["w_group"].append(gw)
    # statistics over "action" frames only (gameplay scenes without bonus scenes,
    # full-screen sprite pictures or wipes; same mask as video_report.Run.action)
    from video_report import Run
    r = Run(run)
    fr = np.array(rec["frame"])
    act = r.action[np.clip(np.searchsorted(r.col("frame"), fr), 0, len(r.M) - 1)]
    res = {"run": run.name, "step": step, "frames_sampled": len(fr), "action_frames_sampled": int(act.sum()),
           "hud_slots": [HUD_LO, HUD_HI],
           **{k: pct(np.array(v)[act]) for k, v in rec.items() if k != "frame" and act.any()}}
    (out / f"blitcost_{run.name}.json").write_text(json.dumps(res, indent=1))
    print(f"{run.name}: {res['frames_sampled']} frames sampled", file=sys.stderr)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--step", type=int, default=4)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "build" / "video")
    a = ap.parse_args()
    for r in a.runs:
        run_one(r, a.step, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
