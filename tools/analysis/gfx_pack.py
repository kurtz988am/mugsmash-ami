#!/usr/bin/env python3
"""Measured packed sizes of the graphics sets (zlib, ZX0, Shrinkler) for the disk/memory budget.

Usage:
  tools/.venv/bin/python tools/analysis/gfx_pack.py [--jobs 14] [--out build/gfx/pack.json]

Complements gfx_storage.py (layout study, lzma, Shrinkler -1) with *measured* ZX0 sizes (no
sample-ratio estimate) and with the final per-stage sets, which are the union of this agent's
stage sets (build/gfx/used_gfx_union_<stage>.json, gfx_stages.py) and the video agent's
(build/video/used_<stage>.json, video_report.py):

  set              gfx file(s)                                       video file
  boot_attract     used_gfx_union_boot_attract + used_gfx_attract    used_attract
  stage1           used_gfx_union_stage1                             used_stage1 (street + bonus)
  stage2           used_gfx_union_stage2                             used_stage2
  stage3a          used_gfx_union_stage3a                            used_stage3_ninja
  stage3b          used_gfx_union_stage3b                            used_stage3_hotel
  used             used_gfx_all                                      used_all
  content          every tile that is neither blank (all pen 0) nor erased-EPROM filler (all pen 15)
  unused_content   content minus used (stages 4+ and anything never seen)

Every set: exact duplicates removed (first occurrence kept), tiles stored "chunky" (4 bpp,
2 pixels per byte, 128 bytes per 16x16 tile; planar conversion and mask generation happen at
load time). Compressors, all MEASURED on the full set:
  zlib       Python zlib level 9, one stream
  zx0_16k    tools/bin/zx0 v2.2 (optimal), independent 16 KiB chunks. ZX0's optimal parser is
             super-linear on this data (8 KiB 0.7 s, 16 KiB 3.4 s, 32 KiB 23 s, 64 KiB several
             minutes), so whole streams are not affordable for 11 MB of sets. The chunking penalty
             is calibrated on 64 KiB samples ('zx0_calibration': one 64 KiB stream vs 4 x 16 KiB)
             and applied as 'zx0_stream_est' = zx0_16k * ratio (an ESTIMATE).
  shr3_64k   tools/bin/shrinkler -d -3, independent 64 KiB chunks
  shr3_whole tools/bin/shrinkler -d -3, one stream (per-stage file); only for sets < 1.5 MB
Code/sound ROM regions (maincpu, audiocpu, oki) are measured the same way.
Writes build/gfx/pack.json (never tracked; contains only sizes and counts).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402

BIN = gc.ROOT / "tools" / "bin"
VID = gc.ROOT / "build" / "video"
STAGES = {  # name -> (gfx files, video file)
    "boot_attract": (["used_gfx_union_boot_attract.json", "used_gfx_attract.json"], "used_attract.json"),
    "stage1": (["used_gfx_union_stage1.json"], "used_stage1.json"),
    "stage2": (["used_gfx_union_stage2.json"], "used_stage2.json"),
    "stage3a": (["used_gfx_union_stage3a.json"], "used_stage3_ninja.json"),
    "stage3b": (["used_gfx_union_stage3b.json"], "used_stage3_hotel.json"),
    "used": (["used_gfx_all.json"], "used_all.json"),
}


def _ext(cmd, b: bytes) -> int:
    with tempfile.TemporaryDirectory() as td:
        i, o = Path(td) / "in.bin", Path(td) / "out.bin"
        i.write_bytes(b)
        r = subprocess.run(cmd(str(i), str(o)), capture_output=True)
        if r.returncode != 0 or not o.exists():
            raise RuntimeError(f"{cmd('in', 'out')} failed: {r.stderr[-300:]}")
        return o.stat().st_size


def zx0(b: bytes) -> int:
    return _ext(lambda i, o: [str(BIN / "zx0"), "-f", i, o], b)


def shr3(b: bytes) -> int:
    return _ext(lambda i, o: [str(BIN / "shrinkler"), "-d", "-3", "-p", i, o], b)


def unique_in_order(tiles: np.ndarray, idx) -> np.ndarray:
    idx = np.asarray(sorted({int(i) for i in idx if int(i) < len(tiles)}), dtype=np.int64)
    keep, seen = [], set()
    for i, k in zip(idx, gfx.tile_keys(tiles[idx]) if len(idx) else []):
        if k not in seen:
            seen.add(k)
            keep.append(int(i))
    return np.array(keep, dtype=np.int64)


def load_union(files: list[Path]) -> dict[str, set[int]]:
    out = {"sprites": set(), "bgtiles": set()}
    for p in files:
        if p.exists():
            d = json.loads(p.read_text())
            for k in out:
                out[k] |= {int(x) for x in d.get(k, [])}
        else:
            print("missing", p, file=sys.stderr)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=14)
    ap.add_argument("--out", type=Path, default=gc.BUILD / "pack.json")
    a = ap.parse_args()
    t0 = time.time()
    pool = ThreadPoolExecutor(max_workers=a.jobs)
    import roms
    regs = roms.load_regions()
    tiles = gfx.load_tiles()
    S, B = tiles["sprites"], tiles["bgtiles"]
    content = {k: set(np.nonzero(~(gc.filler_mask(t) | gc.blank_mask(t)))[0].tolist())
               for k, t in (("sprites", S), ("bgtiles", B))}
    sets: dict[str, dict[str, set[int]]] = {}
    for name, (gf, vf) in STAGES.items():
        sets[name] = load_union([gc.BUILD / f for f in gf] + [VID / vf])
    sets["content"] = content
    sets["unused_content"] = {k: content[k] - sets["used"][k] for k in content}
    res: dict = {"inputs": {n: [str(f) for f in gf] + ["build/video/" + vf] for n, (gf, vf) in STAGES.items()},
                 "sets": {}, "regions": {}}
    jobs = []  # (dict, field, [futures])
    # chunking-penalty calibration: 64 KiB samples, one ZX0 stream vs 4 x 16 KiB
    cal_src = {"sprites": gfx.amiga_blob(S[unique_in_order(S, sets["used"]["sprites"])], 4, False, "chunky"),
               "bgtiles": gfx.amiga_blob(B[unique_in_order(B, sets["used"]["bgtiles"])], 4, False, "chunky"),
               "maincpu": regs["maincpu"]}
    res["zx0_calibration"] = {}
    for k, b in cal_src.items():
        for j, off in enumerate((len(b) // 4, len(b) // 2)):
            smp = b[off - off % 16384: off - off % 16384 + 65536]
            e = {"raw": len(smp)}
            res["zx0_calibration"][f"{k}_{j}"] = e
            jobs.append((e, "zx0_stream", [pool.submit(zx0, smp)]))
            jobs.append((e, "zx0_16k", [pool.submit(zx0, smp[i:i + 16384]) for i in range(0, len(smp), 16384)]))
    for name, s in sets.items():
        for kind, t in (("sprites", S), ("bgtiles", B)):
            idx = unique_in_order(t, s[kind])
            refs = len(s[kind])
            b = gfx.amiga_blob(t[idx], 4, False, "chunky") if len(idx) else b""
            e = {"tiles_referenced": refs, "tiles_unique": int(len(idx)), "raw_4bpp": len(b),
                 "raw_4bpp_mask": int(len(idx)) * 160, "zlib": len(zlib.compress(b, 9)) if b else 0}
            res["sets"][f"{name}/{kind}"] = e
            chunks = [b[i:i + 65536] for i in range(0, len(b), 65536)]
            jobs.append((e, "zx0_16k", [pool.submit(zx0, b[i:i + 16384]) for i in range(0, len(b), 16384)]))
            jobs.append((e, "shr3_64k", [pool.submit(shr3, c) for c in chunks]))
            if 0 < len(b) < 1_500_000:
                jobs.append((e, "shr3_whole", [pool.submit(shr3, b)]))
    for k in ("maincpu", "audiocpu", "oki"):
        b = regs[k]
        e = {"raw": len(b), "zlib": len(zlib.compress(b, 9))}
        res["regions"][k] = e
        chunks = [b[i:i + 65536] for i in range(0, len(b), 65536)]
        jobs.append((e, "zx0_16k", [pool.submit(zx0, b[i:i + 16384]) for i in range(0, len(b), 16384)]))
        jobs.append((e, "shr3_whole", [pool.submit(shr3, b)]))
    print(f"submitted {sum(len(f) for _, _, f in jobs)} compressor jobs", flush=True)
    for e, field, futs in jobs:
        e[field] = sum(f.result() for f in futs)
    pool.shutdown()
    cal = res["zx0_calibration"]
    ratio = sum(e["zx0_stream"] for e in cal.values()) / sum(e["zx0_16k"] for e in cal.values())
    res["zx0_stream_over_16k"] = round(ratio, 4)
    for e in list(res["sets"].values()) + list(res["regions"].values()):
        e["zx0_stream_est"] = int(e["zx0_16k"] * ratio)
    res["seconds"] = round(time.time() - t0, 1)
    a.out.write_text(json.dumps(res, indent=1))
    for k, e in res["sets"].items():
        print(f"{k:28s} " + " ".join(f"{f} {e.get(f, '-')}" for f in
              ("tiles_referenced", "tiles_unique", "raw_4bpp", "zlib", "zx0_16k", "zx0_stream_est", "shr3_64k", "shr3_whole")))
    for k, e in res["regions"].items():
        print(f"{k:28s} {e}")
    print("zx0 calibration", cal, "ratio", res["zx0_stream_over_16k"])
    print("wrote", a.out, "in", res["seconds"], "s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
