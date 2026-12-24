#!/usr/bin/env python3
"""Per-frame / per-tick CPU budget statistics of Mug Smashers (docs/analysis/cpu-budget.md).

Reads the frames.csv / ticks.csv files written by tools/mame/lua/cpu_frames.lua
(one directory per dataset under build/cpu/runs/) and prints Markdown tables:

  * per-frame busy cycles (main thread work + vblank IRQ handler inside one
    vblank interval of 200,000 cycles = 12 MHz / 60 Hz), distribution and lag
    frames (the main thread was still busy when the next vblank IRQ arrived);
  * per-logic-tick cost (main-loop iteration work + its IRQ), which is what an
    Amiga has to execute per game tick, and the share of ticks that needed
    more than one vblank;
  * a translation to Amiga budgets with the explicit model parameters below.

Segments of the user's recording are defined by game state (D6 = main state,
D5 = sub state, logged by cpu_frames.lua at every tick end) and, for the boss
fights, by the last scroll lock of the stage (checked on periodic snapshots).
Frame numbers are cpu_frames.lua frame indices (= MAME frame number - 1).

Nothing here contains ROM-derived data; only measurements.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ARCADE_FRAME = 200_000           # 12 MHz / 60 Hz

# ----------------------------------------------------------------- datasets ---
# (label, first frame, last frame) for the recording rec/inp/full1.inp (1 player).
# State boundaries come from ticks.csv (d6/d5); boss starts from the scroll-lock
# analysis (frames.csv scroll_bg) confirmed on periodic snapshots.
INP_SEGMENTS = [
    ("boot (RAM/ROM test, not ported)", 0, 484),
    ("title / start (d6=1)", 485, 702),
    ("stage 1 load (d6=$10 d5=$10)", 703, 905),
    ("stage 1 street play (before boss)", 906, 12441),
    ("stage 1 boss (BIGMAN)", 12442, 14077),
    ("POWER bonus scene (d6=$10 d5=$50)", 14078, 15167),
    ("stage 2 load (d6=$20 d5=$10)", 15168, 15368),
    ("stage 2 factory play (before boss)", 15369, 25568),
    ("stage 2 boss (hammer man)", 25569, 27837),
    ("stage 3a elevator (d6=$21)", 27838, 30075),
    ("stage 3b hotel/ninjas (d6=$22, to end of input)", 30076, 34200),
]
# summary groups for the recording (labels above that belong to "gameplay")
INP_GAMEPLAY = {"stage 1 street play (before boss)", "stage 1 boss (BIGMAN)",
                "stage 2 factory play (before boss)", "stage 2 boss (hammer man)",
                "stage 3a elevator (d6=$21)", "stage 3b hotel/ninjas (d6=$22, to end of input)"}

STATE_LABEL = {
    (0x10, 0x20): "stage 1 play", (0x10, 0x50): "POWER bonus", (0x10, 0x10): "stage 1 load",
    (0x20, 0x20): "stage 2 play", (0x20, 0x10): "stage 2 load",
    (0x21, 0x20): "stage 3a play", (0x22, 0x20): "stage 3b play",
}


def load(run: Path):
    fr = list(csv.DictReader(open(run / "frames.csv")))
    tk = list(csv.DictReader(open(run / "ticks.csv")))
    F = {k: np.array([float(r[k]) for r in fr]) for k in fr[0].keys()}
    T = {k: np.array([float(r[k]) for r in tk]) for k in tk[0].keys()}
    return F, T


def dist(x):
    if len(x) == 0:
        return None
    return {"mean": float(np.mean(x)), "p50": float(np.percentile(x, 50)),
            "p90": float(np.percentile(x, 90)), "p99": float(np.percentile(x, 99)),
            "max": float(np.max(x)), "argmax": int(np.argmax(x))}


def seg_stats(F, T, fmask, tmask):
    busy = F["busy"][fmask]
    irq = F["irq"][fmask]
    lag = F["lag"][fmask]
    # ticks fully inside the segment, without scripted waits (cut-scene "work"
    # spans many frames there and is reported per frame only)
    tsel = tmask & (T["idle_sec"] == 0)
    nirq = np.maximum(1, T["nirq"][tsel])
    cost = T["work"][tsel] + T["irq"][tsel] / nirq
    fidx = F["frame"][fmask]
    tick_start = T["start_frame"][tsel]
    d = {
        "frames": int(fmask.sum()),
        "busy": dist(busy), "irq": dist(irq),
        "lag_frames": int(lag.sum()),
        "ticks": int(tsel.sum()),
        "ticks_multi": int((T["nirq"][tsel] >= 2).sum()),
        "tick_cost": dist(cost),
    }
    if d["busy"]:
        d["busy"]["argmax_frame"] = int(fidx[d["busy"]["argmax"]])
    if d["tick_cost"]:
        d["tick_cost"]["argmax_frame"] = int(tick_start[d["tick_cost"]["argmax"]])
    return d


def segments_for(name, F, T):
    out = []
    if name.startswith("inp"):
        for label, a, b in INP_SEGMENTS:
            fm = (F["frame"] >= a) & (F["frame"] <= b)
            tm = (T["start_frame"] >= a) & (T["end_frame"] <= b)
            out.append((label, fm, tm))
        g = np.zeros_like(F["frame"], dtype=bool)
        gt = np.zeros_like(T["start_frame"], dtype=bool)
        for label, a, b in INP_SEGMENTS:
            if label in INP_GAMEPLAY:
                g |= (F["frame"] >= a) & (F["frame"] <= b)
                gt |= (T["start_frame"] >= a) & (T["end_frame"] <= b)
        out.append(("ALL GAMEPLAY (stages 1-3 play + bosses)", g, gt))
    else:
        # state of each frame = state of the tick that ends in it (ticks are 1 frame)
        st = {}
        for i in range(len(T["tick"])):
            for f in range(int(T["start_frame"][i]), int(T["end_frame"][i]) + 1):
                st[f] = (int(T["d6"][i]), int(T["d5"][i])) if "d6" in T else (0, 0)
        fstate = [st.get(int(f), (-1, -1)) for f in F["frame"]]
        tstate = list(zip(T["d6"].astype(int), T["d5"].astype(int))) if "d6" in T else []
        if name.startswith("attract"):
            fm = F["frame"] > 484
            tm = T["start_frame"] > 484
            out.append(("attract (after boot)", fm, tm))
            return out
        play = np.zeros_like(F["frame"], dtype=bool)
        playt = np.zeros_like(T["start_frame"], dtype=bool)
        for key, label in STATE_LABEL.items():
            fm = np.array([s == key for s in fstate])
            tm = np.array([s == key for s in tstate])
            if fm.sum() == 0:
                continue
            out.append((label, fm, tm))
            if key[1] == 0x20:
                play |= fm
                playt |= tm
        out.append(("ALL GAMEPLAY (play states)", play, playt))
    return out


def fmt_k(x):
    return f"{x/1000:.1f}k"


def table(results):
    lines = []
    lines.append("| dataset / segment | frames | busy mean | p50 | p90 | p99 | max (frame) | max % of 200k | IRQ mean | lag frames | ticks | ticks >1 frame | tick cost p99 | tick cost max (frame) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for ds, segs in results.items():
        for label, d in segs:
            b, tc = d["busy"], d["tick_cost"]
            if not b:
                continue
            lines.append(
                f"| {ds}: {label} | {d['frames']} | {fmt_k(b['mean'])} | {fmt_k(b['p50'])} | {fmt_k(b['p90'])} | "
                f"{fmt_k(b['p99'])} | {fmt_k(b['max'])} ({b['argmax_frame']}) | {100*b['max']/ARCADE_FRAME:.0f}% | "
                f"{fmt_k(d['irq']['mean'])} | {d['lag_frames']} | {d['ticks']} | {d['ticks_multi']} | "
                + (f"{fmt_k(tc['p99'])} | {fmt_k(tc['max'])} ({tc['argmax_frame']}) |" if tc else "- | - |"))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", default=str(ROOT / "build/cpu/runs"))
    ap.add_argument("--datasets", nargs="*", default=["inp_full1", "attract", "bot2p_s1", "bot2p_s2"])
    ap.add_argument("--json", default=str(ROOT / "build/cpu/stats.json"))
    a = ap.parse_args()
    results = {}
    for ds in a.datasets:
        run = Path(a.runs) / ds
        if not (run / "frames.csv").exists():
            continue
        F, T = load(run)
        results[ds] = [(label, seg_stats(F, T, fm, tm)) for label, fm, tm in segments_for(ds, F, T)]
    print(table(results))
    Path(a.json).write_text(json.dumps({ds: [{"segment": l, **d} for l, d in segs]
                                        for ds, segs in results.items()}, indent=1))


if __name__ == "__main__":
    main()
