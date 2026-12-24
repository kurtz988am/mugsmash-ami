#!/usr/bin/env python3
"""Packed size vs. block size: what random access to packed tiles costs in compression.

Usage:
  tools/.venv/bin/python tools/analysis/gfx_blocks.py [--set stage1|stage2|...|used|content] [--kinds sprites bgtiles]
        [--tiles-per-block 1 4 16 128] [--jobs 4]

A tile cache refilled at run time must decode single tiles (or small groups) from the packed
store, so the store has to be cut into independently decodable blocks. This measures ZX0
(tools/bin/zx0, optimal) and zlib-9 on blocks of 1, 4, 16 and 128 tiles (128 B .. 16 KiB) of one
set (unique tiles in tile-number order, chunky 4 bpp), plus a 4-plane interleaved planar layout
for the 16-tile block (what a loader could copy without chunky-to-planar conversion).
Set = the same union as gfx_pack.py (STAGES table), or 'content' (every non-blank, non-filler tile).
Writes build/gfx/blocks_<set>.json (sprites only, the default) or blocks_<set>_<kinds>.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402
from gfx_pack import STAGES, VID, unique_in_order, zx0, load_union  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", default="stage1")
    ap.add_argument("--kinds", nargs="*", default=["sprites"])
    ap.add_argument("--tiles-per-block", nargs="*", type=int, default=[1, 4, 16, 128])
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    tiles = gfx.load_tiles()
    if a.set == "content":
        u = {k: np.nonzero(~(gc.filler_mask(t) | gc.blank_mask(t)))[0].tolist() for k, t in tiles.items()}
    else:
        gf, vf = STAGES[a.set]
        u = load_union([gc.BUILD / f for f in gf] + [VID / vf])
    res = {"set": a.set, "kinds": a.kinds, "blocks": {}}
    pool = ThreadPoolExecutor(max_workers=a.jobs)
    for kind in a.kinds:
      S = tiles[kind]
      idx = unique_in_order(S, u[kind])
      res[f"{kind}_tiles"] = int(len(idx))
      for layout in ("chunky", "interleaved"):
        if layout == "interleaved" and a.kinds != ["sprites"]:
            continue
        b = gfx.amiga_blob(S[idx], 4, False, layout)
        for nt in (a.tiles_per_block if layout == "chunky" else (16,)):
            size = nt * 128
            blocks = [b[i:i + size] for i in range(0, len(b), size)]
            z = sum(pool.map(zx0, blocks))
            zl = sum(len(zlib.compress(x, 9)) for x in blocks)
            res["blocks"][f"{kind}_{layout}_{nt}tiles" if a.kinds != ["sprites"] else f"{layout}_{nt}tiles"] = {"block_bytes": size, "n": len(blocks), "zx0": z, "zlib": zl,
                                                   "zx0_ratio": round(z / len(b), 3)}
            print(f"{kind:8s} {layout:11s} {nt:4d} tiles/block ({size:6d} B) x {len(blocks):5d}: zx0 {z:8d} ({z / len(b):.1%}) zlib {zl:8d}",
                  flush=True)
    pool.shutdown()
    name = f"blocks_{a.set}.json" if a.kinds == ["sprites"] else f"blocks_{a.set}_{'_'.join(a.kinds)}.json"
    (gc.BUILD / name).write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
