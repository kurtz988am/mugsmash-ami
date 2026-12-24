#!/usr/bin/env python3
"""CPU load of the full2 recording per stage and game state (docs/analysis/full2-coverage.md).

Inputs: build/full2/cpu/{frames,ticks}.csv (tools/mame/lua/cpu_frames.lua on rec/inp/full2.inp)
        build/full2/segments.json        (tools/analysis/full2_timeline.py)
Output: Markdown tables on stdout, build/full2/cpu_stats.json.

Groups:
  * every (d6, d5) state with at least 60 frames (state of a frame = state of the tick that
    ends in it, as in cpu_stats.py for the bot runs);
  * per stage, gameplay only (d5 = $20) and everything inside the stage's d6;
  * 1-player vs 2-player gameplay frames ($1C01A9 = 1 / 3).
Statistics reuse tools/analysis/cpu_stats.py (busy cycles per 200,000-cycle vblank interval,
lag frames = main thread still busy at the next vblank, tick cost = work + mean IRQ of a
logic tick without scripted waits). Frame numbers here are MAME frame numbers.

--amiga also prints the Amiga budget table of cpu-budget.md section 8 for the gameplay ticks of
stages 1-2 (d6 $10-$22) and of the later stages (d6 >= $30), with the model and speed factors
of tools/analysis/cpu_amiga.py (estimates; needs build/cpu/trace/*/profile.json).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpu_stats as cs  # noqa: E402
import cpu_amiga as ca  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "full2"


def player_mask(frames_mame: np.ndarray) -> np.ndarray:
    """$1C01A9 per frame, from the player-mask changes in segments.json."""
    ev = json.loads((OUT / "segments.json").read_text())["events"]
    ch = [(e["frame"], int(e["what"].split("->")[1])) for e in ev if e["what"].startswith("players")]
    fr = np.array([0] + [f for f, _ in ch])
    pl = np.array([0] + [p for _, p in ch])
    return pl[np.searchsorted(fr, frames_mame, side="right") - 1]


def tick_costs(T, keep):
    """per tick: work + mean IRQ for the kept gameplay ticks, None elsewhere (breaks windows)."""
    out = []
    for i in range(len(T["tick"])):
        if not keep[i] or T["idle_sec"][i] > 0:
            out.append(None)
        else:
            out.append(float(T["work"][i]) + float(T["irq"][i]) / max(1, int(T["nirq"][i])))
    return out


def amiga_budget(T) -> dict:
    """cpu_amiga.py section D for full2's gameplay ticks (A500 p99 / max, A1200 max range)."""
    S, frac = [], []
    for w in ca.WINDOWS:
        p = json.loads((ROOT / f"build/cpu/trace/{w}/profile.json").read_text())
        n, cm = p["irqs"], p["cache_model"]
        busy = (p["thread_cycles"]["main"] + p["thread_cycles"]["irq"]) / n
        insn, miss = cm["insn"] / n, cm["fetch_misses"] / n
        d32 = (cm["data_acc32_aligned"] / n, cm["data_acc32_misaligned"] / n)
        t_lo = ((miss + d32[0]) * ca.A1200_CHIP_CLK[0] + insn * ca.A1200_EXEC_CLK[0]) / ca.A1200_HZ
        t_hi = ((miss + d32[1]) * ca.A1200_CHIP_CLK[1] + insn * ca.A1200_EXEC_CLK[1]) / ca.A1200_HZ
        S.append((busy / ca.ARC_HZ / t_hi, busy / ca.ARC_HZ / t_lo))
        fn = {f["fn"]: f for f in p["functions"]}
        frac.append((fn.get("sub_004602", {"excl": 0})["excl"] / n / busy, fn.get("sub_004550", {"excl": 0})["excl"] / n / busy,
                     4 * (cm["fetch_words_68000"] + cm["data_acc16"]) / max(1, cm["busy_cycles_68000"])))
    smin, smax = min(x[0] for x in S), max(x[1] for x in S)
    f_up, f_meta = min(x[0] for x in frac), min(x[1] for x in frac)
    util = float(np.mean([x[2] for x in frac]))
    d6 = T["d6"].astype(int)
    play = T["d5"].astype(int) == 0x20
    sets = {"stages 1-2 (d6 $10-$22)": tick_costs(T, play & (d6 >= 0x10) & (d6 <= 0x22)),
            "later stages (d6 $30-$70)": tick_costs(T, play & (d6 >= 0x30) & (d6 <= 0x70))}
    variants = {"HAL skips IRQ sprite upload": 1.0 - f_up, "+ metasprite hook": 1.0 - f_up - 0.8 * f_meta}
    scen = {"A500 best (4 pl, H=10k)": (0.0, 0.0, 10_000),
            "A500 typical (5 pl, blitter 50 %, H=15k)": (ca.FETCH_WINDOW * 0.25 * util, 0.5 * (1 - ca.BLIT_CPU_SHARE) * util, 15_000)}
    options = [("50 Hz logic, 1 tick / 50 Hz frame", 1, 1), ("50 Hz logic, 25 Hz display", 2, 2),
               ("60 Hz logic, 50 Hz display, buffered (6 ticks / 5 frames)", 5, 6)]
    res = {"S": [smin, smax], "rows": []}
    print(f"\nAmiga budget (estimate; A1200 S = {smin:.2f}-{smax:.2f}; needed / available, A500 p99 / max)")
    print("| option | ticks | variant | 1 tick p99 / max (k cycles) | " + " | ".join(scen) + " | A1200 max (blitter 50 %) |")
    print("|---|---|---|---|" + "---:|" * (len(scen) + 1))
    for oname, nfr, k in options:
        for dname, costs in sets.items():
            sl = ca.sliding(costs, k)
            s1 = ca.sliding(costs, 1)
            for vname, v in variants.items():
                p99, mx = v * np.percentile(sl, 99), v * sl.max()
                cells = []
                for (ld, lb, H) in scen.values():
                    avail = nfr * ca.A500_FRAME * (1 - ld) * (1 - lb) - nfr * H
                    cells.append(f"{100 * p99 / avail:.0f} % / {100 * mx / avail:.0f} %")
                avail12 = nfr * ca.PAL_FRAME_S * (1 - 0.5 * (1 - ca.BLIT_CPU_SHARE) * 0.8) - nfr * ca.H1200_S
                lo, hi = mx / ca.ARC_HZ / smax / avail12, mx / ca.ARC_HZ / smin / avail12
                cells.append(f"{100 * lo:.0f}-{100 * hi:.0f} %")
                res["rows"].append({"option": oname, "set": dname, "variant": vname, "cells": cells})
                print(f"| {oname} | {dname} | {vname} | {v * np.percentile(s1, 99) / 1e3:.1f} / {v * s1.max() / 1e3:.1f} | "
                      + " | ".join(cells) + " |")
    return res


def main() -> int:
    amiga = "--amiga" in sys.argv
    F, T = cs.load(OUT / "cpu")
    mame = F["mame_frame"]
    # state per frame from the tick that ends in it (frames.csv 'frame' = IRQ index)
    tstate = np.full(int(F["frame"].max()) + 2, -1, dtype=np.int64)
    for i in range(len(T["tick"])):
        a, b = int(T["start_frame"][i]), int(T["end_frame"][i])
        tstate[a:b + 1] = int(T["d6"][i]) * 256 + int(T["d5"][i])
    fst = tstate[F["frame"].astype(int)]
    tst = (T["d6"].astype(int) * 256 + T["d5"].astype(int))
    tpl = player_mask(T["start_frame"] + 1)
    fpl = player_mask(mame)
    groups = []
    for key in sorted(set(fst.tolist())):
        if key < 0:
            continue
        fm = fst == key
        if fm.sum() < 60:
            continue
        groups.append((f"state d6=${key >> 8:02X} d5=${key & 255:02X}", fm, tst == key))
    stages = sorted({k >> 8 for k in set(fst.tolist()) if k >= 0x1000})
    for d6 in stages:
        fm = (fst >> 8) == d6
        groups.append((f"d6=${d6:02X} all", fm, (tst >> 8) == d6))
        fm = fst == d6 * 256 + 0x20
        groups.append((f"d6=${d6:02X} gameplay (d5=$20)", fm, tst == d6 * 256 + 0x20))
    play = ((fst & 255) == 0x20) & (fst >= 0x1000) & (fst < 0x7100)
    playt = ((tst & 255) == 0x20) & (tst >= 0x1000) & (tst < 0x7100)
    old = np.isin(fst >> 8, [0x10, 0x20, 0x21, 0x22])
    oldt = np.isin(tst >> 8, [0x10, 0x20, 0x21, 0x22])
    groups.append(("ALL GAMEPLAY d6 $10-$22 (Phase 0 stages 1-3)", play & old, playt & oldt))
    groups.append(("ALL GAMEPLAY d6 $30-$70 (new)", play & ~old, playt & ~oldt))
    groups.append(("gameplay d6 $10-$70, 1 player ($1C01A9=1)", play & (fpl == 1), playt & (tpl == 1)))
    groups.append(("gameplay d6 $10-$70, 2 players ($1C01A9=3)", play & (fpl == 3), playt & (tpl == 3)))
    groups.append(("whole recording", np.ones_like(fst, dtype=bool), np.ones_like(tst, dtype=bool)))
    res = []
    for label, fm, tm in groups:
        d = cs.seg_stats(F, T, fm, tm)
        if d["busy"]:
            # report MAME frame numbers
            d["busy"]["argmax_frame"] = int(mame[fm][d["busy"]["argmax"]])
            if d["tick_cost"]:
                d["tick_cost"]["argmax_frame"] += 1
            d["ticks_over_200k"] = int(((T["work"] + T["irq"] / np.maximum(1, T["nirq"]))[tm & (T["idle_sec"] == 0)]
                                        > cs.ARCADE_FRAME).sum())
        res.append((label, d))
    print(cs.table({"full2": res}))
    print()
    print("| group | ticks | ticks over 200k cycles (work + mean IRQ) | lag frames | lag % |")
    print("|---|---:|---:|---:|---:|")
    for label, d in res:
        if d["busy"]:
            print(f"| {label} | {d['ticks']} | {d['ticks_over_200k']} | {d['lag_frames']} | "
                  f"{100 * d['lag_frames'] / max(1, d['frames']):.1f} |")
    out = {"groups": [{"group": l, **d} for l, d in res]}
    if amiga:
        out["amiga"] = amiga_budget(T)
    (OUT / "cpu_stats.json").write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
