#!/usr/bin/env python3
"""Translate the measured arcade CPU load into Amiga budgets (docs/analysis/cpu-budget.md, section 5).

Inputs (all measurements, no ROM data):
  build/cpu/runs/<ds>/ticks.csv        per-logic-tick cost (cpu_frames.lua)
  build/cpu/trace/<win>/profile.json   per-routine profile + bus/cache model (cpu_trace.py)
Every model parameter is a named constant below; change them and re-run.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/analysis"))
from cpu_stats import INP_SEGMENTS, INP_GAMEPLAY  # noqa: E402

ARC_HZ = 12_000_000
A500_HZ = 7_093_790
A500_FRAME = 141_876            # CPU clocks per 50 Hz PAL frame
A1200_HZ = 14_187_580
PAL_FRAME_S = 1 / 50.0

# A1200 chip-RAM access cost for the 68EC020 (clocks at 14.19 MHz). The CPU gets
# at most one chip-bus slot every 2 colour clocks (~564 ns = 8 clocks); 10 adds
# slot-synchronisation / refresh / display DMA losses. Execution overlap:
# 0..2 extra clocks per instruction not hidden behind bus cycles.
A1200_CHIP_CLK = (8, 10)
A1200_EXEC_CLK = (0, 2)

# A500 contention model (estimates, see report):
#   display: lores fetch window = ~240 of 312 lines x 160 of 227 colour clocks = 0.54
#   of the frame; a 5th (6th) lores plane takes 1 (2) of the 4 even slots the CPU uses.
#   blitter: busy a fraction B of the frame; without BLTPRI the CPU gets about half of
#   the bus slots it wants while the blitter runs.
FETCH_WINDOW = (240 / 312) * (160 / 227)
BLIT_CPU_SHARE = 0.5
# HAL + sound + input overhead per displayed frame on the A1200 (seconds): ~10k A500
# cycles of work at ~2x A500 speed
H1200_S = 0.0007

WINDOWS = ["s1_play", "s1_boss", "s2_play", "s3_hotel", "bot2p_s1"]


def load_ticks(ds, gameplay_filter):
    rows = list(csv.DictReader(open(ROOT / f"build/cpu/runs/{ds}/ticks.csv")))
    out = []
    for r in rows:
        if float(r["idle_sec"]) > 0 or not gameplay_filter(r):
            out.append(None)          # breaks sliding windows
            continue
        n = max(1, int(r["nirq"]))
        out.append(float(r["work"]) + float(r["irq"]) / n)
    return out


def sliding(costs, k):
    """sums of k consecutive gameplay ticks (windows containing a gap are skipped)"""
    res = []
    for i in range(len(costs) - k + 1):
        w = costs[i:i + k]
        if any(x is None for x in w):
            continue
        res.append(sum(w))
    return np.array(res)


def main():
    prof = {w: json.load(open(ROOT / f"build/cpu/trace/{w}/profile.json")) for w in WINDOWS}
    print("## A. Bus/cache model per trace window (per arcade frame)\n")
    print("| window | busy cyc | 68000 bus util | insns | I-cache miss | data acc 32-bit | A1200 time (ms) | S = arcade time / A1200 time | A500 time (ms) |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    S_all, frac = [], {}
    util_all = []
    for w in WINDOWS:
        p = prof[w]
        n = p["irqs"]
        cm = p["cache_model"]
        busy = (p["thread_cycles"]["main"] + p["thread_cycles"]["irq"]) / n
        insn = cm["insn"] / n
        miss = cm["fetch_misses"] / n
        d32 = (cm["data_acc32_aligned"] / n, cm["data_acc32_misaligned"] / n)
        util = 4 * (cm["fetch_words_68000"] + cm["data_acc16"]) / max(1, cm["busy_cycles_68000"])
        util_all.append(util)
        t_lo = ((miss + d32[0]) * A1200_CHIP_CLK[0] + insn * A1200_EXEC_CLK[0]) / A1200_HZ
        t_hi = ((miss + d32[1]) * A1200_CHIP_CLK[1] + insn * A1200_EXEC_CLK[1]) / A1200_HZ
        t_mid = ((miss + sum(d32) / 2) * sum(A1200_CHIP_CLK) / 2 + insn * sum(A1200_EXEC_CLK) / 2) / A1200_HZ
        t_arc = busy / ARC_HZ
        S = (t_arc / t_hi, t_arc / t_mid, t_arc / t_lo)
        S_all.append(S)
        fn = {f["fn"]: f for f in p["functions"]}
        g = lambda k: fn.get(k, {"excl": 0})["excl"] / n  # noqa: E731
        frac[w] = {"upload": g("sub_004602") / busy, "meta": g("sub_004550") / busy,
                   "sort": g("sub_0047EC") / busy, "irq": p["thread_cycles"]["irq"] / n / busy,
                   "busy": busy}
        print(f"| {w} | {busy:.0f} | {100*util:.0f}% | {insn:.0f} | {miss:.0f} ({100*cm['miss_rate']:.0f}%) | "
              f"{d32[0]:.0f}-{d32[1]:.0f} | {1000*t_lo:.2f}-{1000*t_hi:.2f} | {S[0]:.2f}-{S[2]:.2f} (mid {S[1]:.2f}) | "
              f"{1000*busy/A500_HZ:.2f} |")
    Smin = min(s[0] for s in S_all)
    Smid = float(np.median([s[1] for s in S_all]))
    Smax = max(s[2] for s in S_all)
    util = float(np.mean(util_all))
    print(f"\nA1200 speed factor vs the 12 MHz arcade 68000: {Smin:.2f} .. {Smax:.2f} (median of mids {Smid:.2f}); "
          f"68000 bus utilisation {100*util:.0f}%\n")

    print("## B. Share of busy time in routines that only feed / build arcade video data\n")
    print("| window | busy cyc | IRQ total | $4602 sprite-RAM upload (IRQ) | $4550 metasprite -> sprite list | $47EC depth sort (excl) |")
    print("|---|---:|---:|---:|---:|---:|")
    for w in WINDOWS:
        f = frac[w]
        print(f"| {w} | {f['busy']:.0f} | {100*f['irq']:.1f}% | {100*f['upload']:.1f}% | {100*f['meta']:.1f}% | {100*f['sort']:.1f}% |")
    f_up = min(frac[w]["upload"] for w in WINDOWS)
    f_meta = min(frac[w]["meta"] for w in WINDOWS)
    print(f"\nconservative (minimum over windows): upload {100*f_up:.1f}%, metasprite {100*f_meta:.1f}%\n")

    # ---- tick cost distributions and sliding sums
    def inp_filter(r):
        f = int(r["start_frame"])
        return any(a <= f <= b for (label, a, b) in INP_SEGMENTS if label in INP_GAMEPLAY)

    def bot_filter(r):
        return int(r["d5"]) == 0x20 and int(r["d6"]) >= 0x10

    sets = {"1P recording (stages 1-3)": load_ticks("inp_full1", inp_filter)}
    b = []
    for ds in ("bot2p_s1", "bot2p_s2"):
        b += load_ticks(ds, bot_filter) + [None]
    sets["bot 2P (2 seeds, stages 1-2)"] = b

    variants = {
        "original code": 1.0,
        "HAL skips IRQ sprite upload": 1.0 - f_up,
        "+ metasprite hook (80% of $4550 saved)": 1.0 - f_up - 0.8 * f_meta,
    }
    print("## C. Arcade 68000 cycles per logic tick and per k consecutive ticks (gameplay ticks only)\n")
    print("| dataset | variant | 1 tick mean | 1 tick p99 | 1 tick max | 2 ticks p99 | 2 ticks max | 3 ticks max |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    need = {}
    for name, costs in sets.items():
        sl = {k: sliding(costs, k) for k in (1, 2, 3, 6, 12)}
        s1 = sl[1]
        for vname, v in variants.items():
            row = {"mean1": v * s1.mean()}
            for k, x in sl.items():
                row[f"p99_{k}"] = v * np.percentile(x, 99)
                row[f"max{k}"] = v * x.max()
            need[(name, vname)] = row
            print(f"| {name} | {vname} | {row['mean1']/1e3:.1f}k | {row['p99_1']/1e3:.1f}k | {row['max1']/1e3:.1f}k | "
                  f"{row['p99_2']/1e3:.1f}k | {row['max2']/1e3:.1f}k | {row['max3']/1e3:.1f}k |")

    # ---- budgets
    print("\n## D. Budget check: CPU time needed per display frame / time available (100% = exactly fits)\n")
    print("Needed = game ticks per display frame (worst window: max over the dataset) on the target CPU; "
          "available = display frame time minus contention and minus HAL/sound overhead H.\n")
    scen_a500 = {
        "A500 best (4 planes, blitter idle while logic runs, H=10k)": (0.0, 0.0, 10_000),
        "A500 typical (5 planes, blitter busy 50%, H=15k)": (FETCH_WINDOW * 0.25 * util, 0.5 * (1 - BLIT_CPU_SHARE) * util, 15_000),
    }
    options = [
        ("50 Hz logic, 1 tick / 50 Hz frame (game 17% slow)", 1, 1, "max1", "p99_1"),
        ("60 Hz logic, 50 Hz display (every 5th frame runs 2 ticks)", 1, 2, "max2", "p99_2"),
        ("50 Hz logic, 25 Hz display (2 ticks / frame)", 2, 2, "max2", "p99_2"),
        ("60 Hz logic, 50 Hz display, buffered (6 ticks per 5 frames)", 5, 6, "max6", "p99_6"),
        ("60 Hz logic, 25 Hz display (2.4 ticks / frame; worst 3)", 2, 3, "max3", "p99_3"),
        ("60 Hz logic, 25 Hz display, buffered (12 ticks per 10 frames)", 10, 12, "max12", "p99_12"),
    ]
    print("| option | dataset (code variant) | " + " | ".join(list(scen_a500) + ["A1200 (S min..max, blitter busy 50%, H=0.7 ms)"]) + " |")
    print("|---|---|" + "---:|" * (len(scen_a500) + 1))
    for oname, nframes, k, kmax, kp99 in options:
        for dname in sets:
            for vname in ("HAL skips IRQ sprite upload", "+ metasprite hook (80% of $4550 saved)"):
                r = need[(dname, vname)]
                cells = []
                for sname, (ldisp, lblit, H) in scen_a500.items():
                    avail = nframes * A500_FRAME * (1 - ldisp) * (1 - lblit) - nframes * H
                    cells.append(f"{100*r[kp99]/avail:.0f}% / {100*r[kmax]/avail:.0f}%")
                # A1200: arcade cycles -> seconds on the A1200; budget nframes*20ms, blitter 50%
                tot = nframes * PAL_FRAME_S
                lblit1200 = 0.5 * (1 - BLIT_CPU_SHARE) * 0.8   # bus-bound share of 020 time ~80%
                avail1200 = tot * (1 - lblit1200) - nframes * H1200_S
                lo = r[kmax] / ARC_HZ / Smax / avail1200
                hi = r[kmax] / ARC_HZ / Smin / avail1200
                cells.append(f"{100*lo:.0f}-{100*hi:.0f}% (max)")
                print(f"| {oname} | {dname} ({vname}) | " + " | ".join(cells) + " |")
    print("\nA500 cells: p99 / max of the needed ticks. >100% = that frame would lag (the game slows down "
          "momentarily, like the arcade would on a slower CPU).")


if __name__ == "__main__":
    main()
