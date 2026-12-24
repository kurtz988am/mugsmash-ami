#!/usr/bin/env python3
"""Summarise tools/mame/lua/cpu_vidwrites.lua output (docs/analysis/cpu-budget.md, section 4).

* bytes written per frame to each arcade hardware region (sprite RAM, tilemap
  VRAM, palette, scroll, sound latch) for the recording segments / bot runs;
* the writing routines: every PC reported by the write taps is mapped to the
  enclosing subroutine (nearest lower jsr/bsr target found by a capstone sweep
  of the user's maincpu ROM, loaded at run time through tools/roms.py).

Usage: tools/.venv/bin/python tools/analysis/cpu_vw.py [build/cpu/runs/vw_inp_full1 ...]
Nothing ROM-derived is stored; output goes to stdout.
"""
from __future__ import annotations

import bisect
import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/analysis"))


def function_entries():
    import roms
    from capstone import Cs, CS_ARCH_M68K, CS_MODE_BIG_ENDIAN, CS_MODE_M68K_000
    rom = roms.load_regions()["maincpu"]
    md = Cs(CS_ARCH_M68K, CS_MODE_BIG_ENDIAN | CS_MODE_M68K_000)
    md.skipdata = True
    ent = {0x102, 0x200}
    for ins in md.disasm(rom, 0):
        if ins.mnemonic in ("jsr", "bsr", "bsr.w", "bsr.b", "bsr.s", "bsr.l"):
            op = ins.op_str.split(",")[0].strip()
            if op.startswith("$"):
                try:
                    t = int(op[1:].split(".")[0], 16)
                except ValueError:
                    continue
                if t < len(rom):
                    ent.add(t)
    return sorted(ent)


def main():
    runs = [Path(p) for p in sys.argv[1:]] or [ROOT / "build/cpu/runs/vw_inp_full1",
                                                ROOT / "build/cpu/runs/vw_bot2p_s1"]
    ent = function_entries()
    from cpu_stats import INP_SEGMENTS, INP_GAMEPLAY
    for run in runs:
        print(f"## {run.name}")
        rows = list(csv.DictReader(open(run / "vw_frames.csv")))
        cols = [c for c in rows[0] if c.endswith("_bytes")]
        A = {c: np.array([float(r[c]) for r in rows]) for c in cols}
        fr = np.array([int(r["frame"]) for r in rows])
        segs = [("all frames", fr >= 0)]
        if "inp" in run.name:
            g = np.zeros_like(fr, dtype=bool)
            for label, a, b in INP_SEGMENTS:
                if label in INP_GAMEPLAY:
                    g |= (fr - 1 >= a) & (fr - 1 <= b)   # MAME frame -> cpu_frames index
            segs.append(("gameplay", g))
        else:
            segs.append(("after frame 600", fr > 600))
        print("| frames | " + " | ".join(c.replace("_bytes", "") + " mean/max B" for c in cols) + " |")
        for label, m in segs:
            print(f"| {label} ({m.sum()}) | " + " | ".join(
                f"{A[c][m].mean():.0f} / {A[c][m].max():.0f}" for c in cols) + " |")
        agg = defaultdict(lambda: [0, 0])
        nfr = len(rows)
        for line in open(run / "vw_pcs.txt"):
            if line.startswith("#"):
                continue
            reg, pc, n, b = line.split()
            pc = int(pc, 16)
            i = bisect.bisect_right(ent, pc) - 1
            fn = ent[i] if i >= 0 else 0
            agg[(reg, fn)][0] += int(n)
            agg[(reg, fn)][1] += int(b)
        print(f"\nwriting routines (bytes per frame over {nfr} frames):")
        for (reg, fn), (n, b) in sorted(agg.items(), key=lambda kv: -kv[1][1])[:25]:
            print(f"  {reg:10s} sub_{fn:06X} {b / nfr:9.1f} B/frame  ({n} accesses)")
        print()


if __name__ == "__main__":
    main()
