#!/usr/bin/env python3
"""Tile-cache simulation: how many tiles per second a fixed-size chip-RAM tile cache must refill.

Usage:
  tools/.venv/bin/python tools/analysis/gfx_cache.py [--runs full1 bot2_s5_long ...]

Input: build/gfx/usage/<run>/windows.jsonl (tools/mame/lua/gfx_usage.lua): for every 60-frame
(1 s) window the distinct sprite tiles ('spr') and tilemap tiles of layer 0/1 ('l0', 'l1') drawn.
Tile numbers are first mapped to a canonical id (exact pixel duplicates merged).

Model (estimate, 1-s granularity): an LRU cache holding N decoded tiles. At each window W the
tiles of W not in the cache are "misses" (must be decoded from the packed store during that
second); then W becomes most recent and the least recently used tiles are evicted. Sprite tiles
and tilemap tiles are simulated in separate caches (sprites need mask + X-flip handling, map
tiles are only drawn when a column/row scrolls in or the map is rewritten). A window larger than N
cannot be satisfied (reported as 'overfull' windows). Granularity is optimistic for misses
inside one second and pessimistic for N close to the window size.

With --base usage_fx (runs made by tools/mame/gfx_runs.sh usage_fx, windows carry 'sprx'/'sprn' = tiles
drawn X-flipped / unflipped) a third cache 'sprites_xf' is simulated whose entries are
(tile, orientation): the blitter cannot mirror, so a flipped tile needs its own pre-flipped copy.

Writes build/gfx/cache.json (or cache_<base>.json).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import OrderedDict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402

SIZES = [512, 768, 1024, 1280, 1536, 2048, 3072, 4096]


def canon(tiles: np.ndarray) -> np.ndarray:
    keys = gfx.tile_keys(tiles)
    first: dict = {}
    return np.array([first.setdefault(k, i) for i, k in enumerate(keys)], dtype=np.int64)


def simulate(windows: list[set[int]], n: int) -> dict:
    lru: OrderedDict[int, None] = OrderedDict()
    miss, over = [], 0
    for w in windows:
        m = 0
        for t in w:
            if t in lru:
                lru.move_to_end(t)
            else:
                m += 1
                lru[t] = None
        while len(lru) > n:
            lru.popitem(last=False)
        if len(w) > n:
            over += 1
        miss.append(m)
    a = np.array(miss[1:] or [0])  # first window = initial fill (stage load)
    return {"misses_total": int(a.sum()), "per_s_mean": round(float(a.mean()), 1),
            "per_s_p90": int(np.percentile(a, 90)), "per_s_p99": int(np.percentile(a, 99)),
            "per_s_max": int(a.max()), "overfull_windows": over}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", nargs="*", default=["full1", "bot2_s5_long", "bot2_s23", "bot2_s11"])
    ap.add_argument("--base", default="usage", help="subdir of build/gfx holding the usage runs")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    out = a.out or gc.BUILD / ("cache.json" if a.base == "usage" else f"cache_{a.base}.json")
    tiles = gfx.load_tiles()
    cs, cb = canon(tiles["sprites"]), canon(tiles["bgtiles"])
    res = {"sizes": SIZES, "runs": {}}
    for run in a.runs:
        p = gc.BUILD / a.base / run / "windows.jsonl"
        if not p.exists():
            print("skip", p)
            continue
        ws = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
        spr = [{int(cs[t]) for t in w["spr"]} for w in ws]
        bg = [{int(cb[t]) for t in w["l0"] + w["l1"]} for w in ws]
        kinds = {"sprites": spr, "bgtiles": bg}
        if "sprx" in ws[0]:
            kinds["sprites_xf"] = [{2 * int(cs[t]) + 1 for t in w["sprx"]} | {2 * int(cs[t]) for t in w["sprn"]}
                                   for w in ws]
        r = {"windows": len(ws), "window_max": {k: max(map(len, v)) for k, v in kinds.items()}}
        r.update({k: {n: simulate(v, n) for n in SIZES} for k, v in kinds.items()})
        res["runs"][run] = r
        print(run, "windows", len(ws), "max/s", r["window_max"])
        for kind in kinds:
            for n in SIZES:
                s = r[kind][n]
                print(f"  {kind:8s} N={n:5d} miss/s mean {s['per_s_mean']:7.1f} p90 {s['per_s_p90']:5d} "
                      f"p99 {s['per_s_p99']:5d} max {s['per_s_max']:5d} total {s['misses_total']:6d} "
                      f"overfull {s['overfull_windows']}")
    out.write_text(json.dumps(res, indent=1))
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
