#!/usr/bin/env python3
"""Post-process gfx_usage.lua runs: used-tile sets, working sets, flip usage, timelines.

Usage:
  tools/.venv/bin/python tools/analysis/gfx_usage.py [--usage-dir build/gfx/usage] [--runs a b ...]

Inputs: every complete run directory written by tools/mame/lua/gfx_usage.lua.
Outputs (build/gfx/):
  used_gfx_<run>.json      shared format {"sprites", "bgtiles", "palettes"} + extras
  used_gfx_all.json        union over all runs given (attract + bots [+ .inp playback])
  usage_summary.json       per-run numbers quoted in docs/analysis/gfx-assets.md
  timeline_<run>.png       x = time (1 px per 60-frame window), y = tile number;
                           top: sprite tiles (0..24575), bottom: layer1 (red) / layer0 (cyan) tiles
Definitions:
  * "used" = drawn inside the visible 320x240 area at least once (sprites: tile not fully
    transparent; tilemaps: visible cells at the effective scroll).
  * scene segments: a new segment starts when fewer than 30% of the layer-1 tiles visible
    in a 60-frame window were visible in the previous window (hard cut: stage change,
    title/attract/continue screen). Scrolling within a stage never drops below that.
  * sliding working set W(T) = max over start windows of |union of tiles over T seconds|.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402

CUT_OVERLAP = 0.30
SPR_BYTES = 128        # 4bpp planar
MASK_BYTES = 32        # 1 mask plane


def jaccard_prev(a: set, b: set) -> float:
    return len(a & b) / max(1, len(a))


def segments(run: gc.UsageRun) -> list[tuple[int, int]]:
    segs, start = [], 0
    for i in range(1, len(run.windows)):
        cur, prev = set(run.windows[i]["l1"]), set(run.windows[i - 1]["l1"])
        if jaccard_prev(cur, prev) < CUT_OVERLAP:
            segs.append((start, i - 1))
            start = i
    segs.append((start, len(run.windows) - 1))
    return segs


def sliding_max(run: gc.UsageRun, key_sets, secs: int, blank: set) -> dict:
    n = len(run.windows)
    best = {"sprites": 0, "bgtiles": 0, "bytes_4bpp": 0}
    for s in range(0, max(1, n - secs + 1)):
        spr, bg = set(), set()
        for w in run.windows[s: s + secs]:
            spr.update(w["spr"])
            for k in key_sets:
                bg.update(w[k])
        spr -= blank
        best["sprites"] = max(best["sprites"], len(spr))
        best["bgtiles"] = max(best["bgtiles"], len(bg))
        best["bytes_4bpp"] = max(best["bytes_4bpp"], 128 * (len(spr) + len(bg)))
    return best


def churn(run: gc.UsageRun, history: int, blank: set) -> dict:
    """Tiles per 1-s window that were not seen in the previous `history` windows.

    = what an LRU tile cache holding ~`history` seconds of graphics must (re)convert per
    second: decompress / build mask / mirror. Reported as max and 95th percentile."""
    ns, nb = [], []
    for i in range(history, len(run.windows)):
        ps, pb = set(), set()
        for w in run.windows[i - history: i]:
            ps.update(w["spr"]); pb.update(w["l0"]); pb.update(w["l1"])
        w = run.windows[i]
        ns.append(len(set(w["spr"]) - ps - blank))
        nb.append(len((set(w["l0"]) | set(w["l1"])) - pb))
    if not ns:
        return {}
    return {"spr_max": int(max(ns)), "spr_p95": int(np.percentile(ns, 95)), "spr_mean": round(float(np.mean(ns)), 1),
            "bg_max": int(max(nb)), "bg_p95": int(np.percentile(nb, 95)), "bg_mean": round(float(np.mean(nb)), 1)}


def flip_usage(run_pairs: list[dict]) -> dict:
    """Merge pairs.json masks: sprites -> tiles used normal only / X-flipped only / both."""
    spr: dict[int, int] = {}
    l0: dict[int, int] = {}
    l1: dict[int, int] = {}
    for p in run_pairs:
        for src, dst in ((p["spr"], spr), (p["l0"], l0), (p["l1"], l1)):
            for k, v in src.items():
                dst[int(k)] = dst.get(int(k), 0) | v
    def cls(d, nflip):
        out = {}
        for k, v in d.items():
            st = tuple(i for i in range(nflip) if v >> (16 + i) & 1)
            out[st] = out.get(st, 0) + 1
        return out
    sp = cls(spr, 2)
    names = {(): "unknown", (0,): "normal_only", (1,): "xflip_only", (0, 1): "both"}
    res = {"sprites": {names.get(k, str(k)): v for k, v in sp.items()}}
    for nm, d in (("l0", l0), ("l1", l1)):
        c = cls(d, 4)
        res[nm] = {"/".join(["n", "x", "y", "xy"][i] for i in k) or "unknown": v for k, v in c.items()}
    pals_per_tile = {nm: np.bincount([bin(v & 0xFFFF).count("1") for v in d.values()], minlength=17)[1:].tolist()
                     for nm, d in (("sprites", spr), ("l0", l0), ("l1", l1))}
    res["palettes_per_tile_hist_1_to_16"] = pals_per_tile
    res["_masks"] = {"spr": spr, "l0": l0, "l1": l1}
    return res


def timeline(run: gc.UsageRun, out: Path, blank: set) -> None:
    n = len(run.windows)
    H_S, H_B = 24576 // 64, 16384 // 64
    img = np.zeros((H_S + 4 + H_B, max(n, 1), 3), dtype=np.uint8)
    for x, w in enumerate(run.windows):
        for t in w["spr"]:
            if t not in blank:
                img[t // 64, x] = (230, 230, 230)
        for t in w["l1"]:
            img[H_S + 4 + t // 64, x] = (255, 80, 80)
        for t in w["l0"]:
            img[H_S + 4 + t // 64, x] = (80, 220, 255)
    img[H_S: H_S + 4, :] = (60, 60, 0)
    Image.fromarray(img).save(out / f"timeline_{run.name}.png")


def run_summary(run: gc.UsageRun, tiles: dict, out: Path) -> dict:
    blank = set(np.nonzero(gc.blank_mask(tiles["sprites"]))[0].tolist())
    sets = gc.used_sets([run], tiles["sprites"], tiles["bgtiles"])
    sets_all = gc.used_sets([run], tiles["sprites"], tiles["bgtiles"], vram_all=True)
    gc.write_used_json(out / f"used_gfx_{run.name}.json", sets,
                       {"bg_l0": sorted(sets["bg_l0"]), "bg_l1": sorted(sets["bg_l1"]), "source": run.name})
    fr = run.frames()
    # discovery curve: cumulative distinct tiles vs window
    cs, cb, curve = set(), set(), []
    for i, w in enumerate(run.windows):
        cs.update(set(w["spr"]) - blank)
        cb.update(w["l0"]); cb.update(w["l1"])
        if (i + 1) % 30 == 0 or i == len(run.windows) - 1:
            curve.append((w["f1"], len(cs), len(cb)))
    segs = []
    for a, b in segments(run):
        ws = run.windows[a: b + 1]
        spr, l0, l1 = set(), set(), set()
        for w in ws:
            spr.update(w["spr"]); l0.update(w["l0"]); l1.update(w["l1"])
        spr -= blank
        bg = l0 | l1
        l1s = sorted(l1)
        segs.append({"w0": a, "w1": b, "f0": ws[0]["f0"], "f1": ws[-1]["f1"], "secs": round((ws[-1]["f1"] - ws[0]["f0"] + 1) / 60, 1),
                     "sprites": len(spr), "bg_l0": len(l0), "bg_l1": len(l1), "bgtiles": len(bg),
                     "l1_median_tile": int(l1s[len(l1s) // 2]) if l1s else -1,
                     "bytes_4bpp": 128 * (len(spr) + len(bg)),
                     "bytes_mem_sprmask": 160 * len(spr) + 128 * len(bg)})
    s = {
        "frames": int(fr["frame"][-1]) if len(fr) else 0,
        "windows": len(run.windows),
        "used": {k: len(v) for k, v in sets.items()},
        "used_incl_offscreen_vram": {k: len(v) for k, v in sets_all.items()},
        "max_visible_sprites_frame": int(fr["nspr"].max()),
        "max_visible_nonblank_sprites_frame": int(fr["nspr_nonblank"].max()) if "nspr_nonblank" in fr.dtype.names else None,
        "mean_visible_nonblank_sprites": round(float(fr["nspr_nonblank"].mean()), 1) if "nspr_nonblank" in fr.dtype.names else None,
        "p99_visible_nonblank_sprites": int(np.percentile(fr["nspr_nonblank"], 99)) if "nspr_nonblank" in fr.dtype.names else None,
        "max_sprite_palettes_frame": int(fr["nsprpal"].max()),
        "max_l0_palettes_frame": int(fr["nl0pal"].max()),
        "max_l1_palettes_frame": int(fr["nl1pal"].max()),
        "discovery_curve_frame_spr_bg": curve,
        "segments": segs,
        "sliding_working_set": {f"{T}s": sliding_max(run, ("l0", "l1"), T, blank) for T in (1, 2, 5, 10, 30, 60, 120)},
        "churn_per_s": {f"vs_prev_{H}s": churn(run, H, blank) for H in (5, 10, 30)},
    }
    timeline(run, out, blank)
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--usage-dir", type=Path, default=gc.USAGE)
    ap.add_argument("--runs", nargs="*", help="run directory names (default: all complete runs)")
    ap.add_argument("--out", type=Path, default=gc.BUILD)
    a = ap.parse_args()
    tiles = gfx.load_tiles()
    runs = [r for r in gc.load_runs(a.runs, base=a.usage_dir) if r.complete]
    if not runs:
        print("no complete usage runs found", file=sys.stderr)
        return 1
    summary = {"runs": {}}
    for r in runs:
        summary["runs"][r.name] = run_summary(r, tiles, a.out)
        u = summary["runs"][r.name]["used"]
        print(f"{r.name:14s} frames {summary['runs'][r.name]['frames']:6d}  sprites {u['sprites']:5d}  "
              f"bg {u['bgtiles']:5d} (l0 {u['bg_l0']}, l1 {u['bg_l1']})  segments {len(summary['runs'][r.name]['segments'])}")
    allsets = gc.used_sets(runs, tiles["sprites"], tiles["bgtiles"])
    gc.write_used_json(a.out / "used_gfx_all.json", allsets,
                       {"bg_l0": sorted(allsets["bg_l0"]), "bg_l1": sorted(allsets["bg_l1"]),
                        "source": [r.name for r in runs]})
    fl = flip_usage([r.pairs for r in runs])
    masks = fl.pop("_masks")
    summary["union"] = {k: len(v) for k, v in allsets.items()}
    summary["flip_usage"] = fl
    # sprites that need an X-flipped copy in memory (blitter cannot mirror)
    summary["sprites_needing_xflip_copy"] = sum(1 for t, v in masks["spr"].items() if v >> 17 & 1 and t in allsets["sprites"])
    summary["sprites_needing_normal_copy"] = sum(1 for t, v in masks["spr"].items() if v >> 16 & 1 and t in allsets["sprites"])
    (a.out / "usage_summary.json").write_text(json.dumps(summary, indent=1))
    print("union:", summary["union"], "xflip copies:", summary["sprites_needing_xflip_copy"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
