#!/usr/bin/env python3
"""Aggregate a MAME 68000 instruction trace (file or FIFO) into a coverage set.

Reads the trace written by `trace <path>,maincpu` (loop collapsing ON, i.e.
without `noloop`).  MAME suppresses a PC only after it has already been printed
twice within the last 64 printed PCs, so every executed PC appears at least
once: the PC set is complete.  Frame markers "@F <n>" are written by
tools/mame/lua/code_cov.lua after every frame.

Output JSON (build/code/runs/<name>/pcs.json):
  pcs        sorted list of [pc, first_frame, printed_hits]
  frames     per-frame executed instruction counts (printed lines + collapsed loops)
  idle       per-frame instructions spent in the idle/vblank-wait loop PCs given by --idle
  lines      total trace lines processed
Nothing derived from ROM bytes (no disassembly text) is kept.
"""
from __future__ import annotations

import argparse
import json
import sys


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("trace", help="trace file or FIFO")
    ap.add_argument("out", help="output JSON")
    ap.add_argument("--idle", default="", help="comma list of hex PCs forming the idle loop")
    a = ap.parse_args()
    idle = {int(x, 16) for x in a.idle.split(",") if x}

    first: dict[int, int] = {}
    hits: dict[int, int] = {}
    frame_counts: list[int] = []
    frame_idle: list[int] = []
    frame = 0
    cur = 0
    cur_idle = 0
    last_pc = -1
    nlines = 0
    with open(a.trace, "rb", buffering=1 << 20) as f:
        for line in f:
            nlines += 1
            c = line[:1]
            if c == b"@":
                # "@F <n>"
                try:
                    newf = int(line[3:].strip())
                except ValueError:
                    continue
                frame_counts.append(cur)
                frame_idle.append(cur_idle)
                cur = 0
                cur_idle = 0
                frame = newf + 1
                continue
            if c == b" " or c == b"\n" or c == b"\r":
                s = line.strip()
                if s.startswith(b"(loops for"):
                    try:
                        n = int(s.split()[2])
                    except (IndexError, ValueError):
                        n = 0
                    cur += n
                    if last_pc in idle:
                        cur_idle += n
                continue
            try:
                pc = int(line[:6], 16)
            except ValueError:
                continue
            last_pc = pc
            cur += 1
            if pc in idle:
                cur_idle += 1
            h = hits.get(pc)
            if h is None:
                hits[pc] = 1
                first[pc] = frame
            else:
                hits[pc] = h + 1
    frame_counts.append(cur)
    frame_idle.append(cur_idle)
    res = {
        "lines": nlines,
        "pcs": [[pc, first[pc], hits[pc]] for pc in sorted(hits)],
        "frames": frame_counts,
        "idle": frame_idle if idle else [],
        "idle_set": sorted(f"{x:06x}" for x in idle),
    }
    with open(a.out, "w") as f:
        json.dump(res, f)
    print(f"trace_agg: {nlines} lines, {len(hits)} unique PCs, {len(frame_counts)} frames", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
