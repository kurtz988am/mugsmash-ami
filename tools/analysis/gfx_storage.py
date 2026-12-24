#!/usr/bin/env python3
"""Storage / compression measurements for the Mug Smashers graphics (and code/sound regions).

Usage:
  tools/.venv/bin/python tools/analysis/gfx_storage.py [--jobs 10] [--skip-zx0]

Needs tools/bin/shrinkler and tools/bin/zx0 (built from tools/src-ext, see the doc) and the
per-stage files written by tools/analysis/gfx_stages.py (build/gfx/used_gfx_full1_stageN.json).

Data sets (tile numbers -> pixel data; exact duplicates removed, first occurrence kept):
  content     every tile that is neither blank (all pen 0) nor filler (all pen 15 = erased EPROM)
  used        union of every gfx_usage run (attract, bots, recording):  build/gfx/used_gfx_all.json
              plus build/video/used_*.json when the video agent has written them
  full1_stageX  sprites + bg tiles of one stage of the recording (build/gfx/used_gfx_full1_stageX.json)
  union_stageX  same, union over the recording and the bot runs (build/gfx/used_gfx_union_stageX.json)
                (both written by tools/analysis/gfx_stages.py)
Layouts (all 4 bpp, 128 bytes per 16x16 tile, no mask):
  chunky      2 pixels per byte, row-major (convert to planar at load time)
  interleaved per tile, per row: plane0..plane3 words (Amiga blitter interleaved BOB; direct load)
  sequential / planemajor / romlayout: only compared with zlib/lzma (layout study)
Compressors (sizes in bytes):
  zlib       Python zlib level 9, one stream
  lzma       Python raw LZMA1 preset 9e, one stream (reference upper bound for LZ+range coders)
  shr3_64k   Shrinkler -d -3, independent 64 KiB input chunks (what a streaming loader would use)
  shr1_whole Shrinkler -d -1, one stream (only for the big sets; -9 is ~1 % better than -3 but 9x
             slower, measured on a 256 KiB sample)
  shr3_whole Shrinkler -d -3, one stream (per-stage files, code/sound regions)
  zx0        ZX0 v2.2 (optimal) is ~50 s per 32 KiB on this host, so it is MEASURED ON SAMPLES:
             evenly spaced 32 KiB chunks of each set, compared with Shrinkler -3 and zlib on the same
             chunks; the set total is then ESTIMATED as shr3_64k * (zx0 / shr3 on the samples).
Writes build/gfx/storage.json and prints a table.
"""
from __future__ import annotations

import argparse
import json
import lzma
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gfx_common as gc  # noqa: E402
from gfx_common import gfx  # noqa: E402

BIN = gc.ROOT / "tools" / "bin"
POOL: ThreadPoolExecutor | None = None


def c_zlib(b: bytes) -> int:
    return len(zlib.compress(b, 9))


def c_lzma(b: bytes) -> int:
    return len(lzma.compress(b, format=lzma.FORMAT_RAW,
                             filters=[{"id": lzma.FILTER_LZMA1, "preset": 9 | lzma.PRESET_EXTREME}]))


def _ext(cmd, b: bytes) -> int:
    with tempfile.TemporaryDirectory() as td:
        i, o = Path(td) / "in.bin", Path(td) / "out.bin"
        i.write_bytes(b)
        r = subprocess.run(cmd(str(i), str(o)), capture_output=True)
        if r.returncode != 0 or not o.exists():
            raise RuntimeError(f"{cmd('in', 'out')} failed: {r.stderr[-300:]}")
        return o.stat().st_size


def shr(level: int):
    return lambda b: _ext(lambda i, o: [str(BIN / "shrinkler"), "-d", f"-{level}", "-p", i, o], b)


def zx0(b: bytes) -> int:
    return _ext(lambda i, o: [str(BIN / "zx0"), "-f", i, o], b)


def chunked(fn, b: bytes, size: int):
    """Submit fn on each chunk; returns a future-like callable giving the summed size."""
    futs = [POOL.submit(fn, b[i: i + size]) for i in range(0, len(b), size)]
    return lambda: sum(f.result() for f in futs)


def layout_bytes(tiles: np.ndarray, layout: str) -> bytes:
    if layout in ("interleaved", "sequential", "chunky"):
        return gfx.amiga_blob(tiles, 4, False, layout)
    if layout == "planemajor":
        return np.ascontiguousarray(gfx.to_planes(tiles, 4).transpose(1, 0, 2, 3)).tobytes()
    raise ValueError(layout)


def unique_in_order(tiles: np.ndarray, idx) -> np.ndarray:
    idx = np.asarray(sorted(int(i) for i in idx), dtype=np.int64)
    keys = gfx.tile_keys(tiles[idx]) if len(idx) else []
    seen, keep = set(), []
    for i, k in zip(idx, keys):
        if k not in seen:
            seen.add(k)
            keep.append(i)
    return np.array(keep, dtype=np.int64)


def samples(b: bytes, n: int, size: int = 32768) -> list[bytes]:
    if len(b) <= size:
        return [b]
    starts = np.linspace(0, len(b) - size, n).astype(int)
    return [b[s: s + size] for s in sorted(set(starts.tolist()))]


def used_files() -> list[Path]:
    files = [gc.BUILD / "used_gfx_all.json"]
    files += sorted((gc.ROOT / "build" / "video").glob("used_*.json"))
    return [p for p in files if p.exists()]


def main() -> int:
    global POOL
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--skip-zx0", action="store_true")
    ap.add_argument("--stages-only", action="store_true", help="recompute only the per-stage sets (merge into --out)")
    ap.add_argument("--out", type=Path, default=gc.BUILD / "storage.json")
    a = ap.parse_args()
    POOL = ThreadPoolExecutor(max_workers=a.jobs)
    import roms
    regs = roms.load_regions()
    tiles = gfx.load_tiles()
    S, B = tiles["sprites"], tiles["bgtiles"]
    uf = used_files()
    used = gc.read_used_json(uf)
    res: dict = {"used_files": [str(p.relative_to(gc.ROOT)) for p in uf], "sets": {}, "zx0_samples": {}}

    sets: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for kind, t in (("sprites", S), ("bgtiles", B)):
        content = np.nonzero(~(gc.filler_mask(t) | gc.blank_mask(t)))[0]
        sets[f"{kind}/content"] = (t, unique_in_order(t, content))
        sets[f"{kind}/used"] = (t, unique_in_order(t, [i for i in used[kind] if i < len(t)]))
    for prefix in ("full1", "union"):
      for p in sorted(gc.BUILD.glob(f"used_gfx_{prefix}_stage*.json")):
        u = json.loads(p.read_text())
        lab = p.stem.replace("used_gfx_", "")
        sets[f"sprites/{lab}"] = (S, unique_in_order(S, u["sprites"]))
        sets[f"bgtiles/{lab}"] = (B, unique_in_order(B, u["bgtiles"]))

    if a.stages_only:   # recompute only the per-stage sets, keep everything else from the last run
        old = json.loads(a.out.read_text())
        old["sets"] = {k: v for k, v in old["sets"].items() if "stage" not in k}
        res = old
        sets = {k: v for k, v in sets.items() if "stage" in k}
    pending = []   # (key, field, callable)
    for key, (t, idx) in sets.items():
        e = {"tiles": int(len(idx)), "raw_4bpp": int(len(idx) * 128), "raw_4bpp_mask": int(len(idx) * 160)}
        res["sets"][key] = e
        big = key.endswith("/content") or key.endswith("/used")
        lays = ["chunky", "interleaved"] if big else ["chunky"]
        if key.endswith("/content"):
            lays += ["sequential", "planemajor"]
        for lay in lays:
            b = layout_bytes(t[idx], lay)
            d = e.setdefault(lay, {"raw": len(b)})
            d["zlib"] = c_zlib(b)
            d["lzma"] = c_lzma(b)
            if lay in ("chunky", "interleaved"):
                pending.append((d, "shr3_64k", chunked(shr(3), b, 65536)))
                if big:
                    f = POOL.submit(shr(1), b)
                    pending.append((d, "shr1_whole", f.result))
                else:
                    f = POOL.submit(shr(3), b)
                    pending.append((d, "shr3_whole", f.result))
        if key.endswith("/content") and not a.skip_zx0:
            b = layout_bytes(t[idx], "chunky")
            res["zx0_samples"][key + "/chunky"] = [
                {"raw": len(s), "zlib": c_zlib(s), "shr3": POOL.submit(shr(3), s), "zx0": POOL.submit(zx0, s)}
                for s in samples(b, 4 if key.startswith("sprites") else 3)]
    e = res["sets"]
    if a.stages_only:
        for d, field, fn in pending:
            d[field] = fn()
        for key, ent in e.items():
            r = res["zx0_ratio_vs_shr3"].get(("sprites" if key.startswith("sprites") else "bgtiles") + "/content/chunky")
            if "stage" in key and r:
                ent["chunky"]["zx0_est"] = int(ent["chunky"]["shr3_64k"] * r)
        POOL.shutdown()
        a.out.write_text(json.dumps(res, indent=1))
        print("updated stage sets in", a.out)
        return 0
    e["sprites/content"]["romlayout_all"] = {"raw": len(regs["sprites"]), "zlib": c_zlib(regs["sprites"]),
                                             "lzma": c_lzma(regs["sprites"])}
    e["bgtiles/content"]["romlayout_all"] = {"raw": len(regs["bgtiles"]), "zlib": c_zlib(regs["bgtiles"]),
                                             "lzma": c_lzma(regs["bgtiles"])}
    # code / sound regions for the disk budget
    res["other_regions"] = {}
    for k in ("maincpu", "audiocpu", "oki"):
        b = regs[k]
        d = {"raw": len(b), "zlib": c_zlib(b), "lzma": c_lzma(b)}
        f = POOL.submit(shr(3), b)
        pending.append((d, "shr3_whole", f.result))
        res["other_regions"][k] = d
        if not a.skip_zx0 and k != "audiocpu":
            res["zx0_samples"][k] = [{"raw": len(s), "zlib": c_zlib(s), "shr3": POOL.submit(shr(3), s),
                                      "zx0": POOL.submit(zx0, s)} for s in samples(b, 2)]
    print(f"submitted; waiting for Shrinkler/ZX0 jobs ...", flush=True)
    for d, field, fn in pending:
        d[field] = fn()
    for k, lst in res["zx0_samples"].items():
        for s in lst:
            s["shr3"] = s["shr3"].result()
            s["zx0"] = s["zx0"].result()
    # ZX0 estimates: ratio zx0/shr3 on the samples of the same kind of data
    def zratio(k):
        lst = res["zx0_samples"].get(k)
        if not lst:
            return None
        return sum(s["zx0"] for s in lst) / sum(s["shr3"] for s in lst)
    res["zx0_ratio_vs_shr3"] = {k: round(zratio(k), 4) for k in res["zx0_samples"]}
    for key, ent in e.items():
        r = zratio(("sprites" if key.startswith("sprites") else "bgtiles") + "/content/chunky")
        if r and "chunky" in ent:
            ent["chunky"]["zx0_est"] = int(ent["chunky"]["shr3_64k"] * r)
    for k, d in res["other_regions"].items():
        r = zratio(k)
        if r:
            d["zx0_est"] = int(d["shr3_whole"] * r)
    POOL.shutdown()
    a.out.write_text(json.dumps(res, indent=1))
    for key, ent in e.items():
        for lay in ("chunky", "interleaved"):
            if lay in ent:
                d = ent[lay]
                print(f"{key:20s} {lay:11s} tiles {ent['tiles']:6d} raw {d['raw']:8d} " +
                      " ".join(f"{c} {d[c]}" for c in ("zlib", "lzma", "shr3_64k", "shr1_whole", "shr3_whole", "zx0_est") if c in d))
    for k, d in res["other_regions"].items():
        print(f"{k:20s} {d}")
    print("zx0/shr3 ratios:", res["zx0_ratio_vs_shr3"])
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
