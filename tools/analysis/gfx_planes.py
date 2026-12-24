#!/usr/bin/env python3
"""Bitplane-level redundancy of the gfx tiles (how many of the 4 planes carry real data).

For every tile and plane k (bit k of the pen):
  zero   the plane is all 0                      -> nothing to store, nothing to blit (OR mode)
  mask   the plane equals the opacity mask        -> no data: blit the mask itself into the plane
         (pen != 0 <=> bit set)                       (or, for opaque bg tiles, a solid fill)
  data   anything else                            -> must be stored
Bytes needed = 32 * (#data planes) + 32 (mask, sprites/layer-0 only) + a 1-byte plane code.
Sets: 'content' (non-blank, non-filler, exact duplicates merged) and 'used' (build/gfx/used_gfx_all.json).
Writes build/gfx/planes.json.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402
from gfx_storage import unique_in_order  # noqa: E402


def plane_classes(t: np.ndarray) -> np.ndarray:
    """-> int8[n,4]: 0 zero, 1 equals mask, 2 data."""
    n = len(t)
    m = (t != 0).reshape(n, -1)
    out = np.full((n, 4), 2, dtype=np.int8)
    for k in range(4):
        p = ((t >> k) & 1).astype(bool).reshape(n, -1)
        out[(~p.any(axis=1)), k] = 0
        out[(p == m).all(axis=1) & p.any(axis=1), k] = 1
    return out


def main() -> int:
    tiles = gfx.load_tiles()
    used = gc.read_used_json([gc.BUILD / "used_gfx_all.json"])
    res = {}
    for kind in ("sprites", "bgtiles"):
        t = tiles[kind]
        content = np.nonzero(~(gc.filler_mask(t) | gc.blank_mask(t)))[0]
        for sname, idx in (("content", unique_in_order(t, content)), ("used", unique_in_order(t, used[kind]))):
            c = plane_classes(t[idx])
            nd = (c == 2).sum(axis=1)
            r = {"tiles": int(len(idx)),
                 "data_planes_hist_0_to_4": np.bincount(nd, minlength=5).tolist(),
                 "mean_data_planes": round(float(nd.mean()), 3),
                 "zero_planes": int((c == 0).sum()), "mask_planes": int((c == 1).sum()),
                 "bytes_4planes_plus_mask": int(len(idx) * 160),
                 "bytes_data_planes_plus_mask": int(32 * nd.sum() + 33 * len(idx)),
                 "bytes_4planes": int(len(idx) * 128),
                 "bytes_data_planes_nomask": int(32 * nd.sum() + len(idx))}
            res[f"{kind}/{sname}"] = r
            print(kind, sname, r)
    (gc.BUILD / "planes.json").write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
