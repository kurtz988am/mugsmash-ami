#!/usr/bin/env python3
"""Speed and display-rate figures of a timing run, computed from the run's raw logs (ticks.csv,
frames.csv, renders.csv, status.json) and the MAME reference's ticks.csv. A second computation
beside tools/build/m2run.py rate and speed: it shares no code with them, only the definitions.

  tools/.venv/bin/python tools/verify/m2rate.py RUN MAME_TICKS W0 W1      (window in vbl)

  S    = (MAME busy cycles / 12 MHz) / (Amiga busy CCK / 3,546,895 Hz) per game tick. Ticks are
         paired by the vblank interval they end in (exact replay: Amiga record vbl - 1 equals
         MAME vbl_end). A tick counts if it is not tick 0, MAME did not wait in it
         (idle_sec_cycles = 0), it is not perturbed, and neither it nor the tick paired before it
         ended later on the Amiga. The window applies to the Amiga vbl.
  rate = commits in the window / (frames in the window / 50).
  fe_mean = mean of the fecck column (RL_FECCK, planning time per render in CCK) over the
         renders of the window that were shown.
Prints one JSON object. Exit 0 when the window holds frames and renders, 1 otherwise.
"""
import csv
import json
import statistics as st
import sys
from pathlib import Path

CCK, ARC = 3_546_895.0, 12_000_000.0


def quantile(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def figures(run: Path, mame_ticks: Path, w0: int, w1: int) -> dict:
    by_end: dict[int, list] = {}
    for r in rows(mame_ticks):
        by_end.setdefault(int(r["vbl_end"]), []).append(r)
    s_win, s_all, late_prev = [], [], True
    for r in sorted(rows(run / "ticks.csv"), key=lambda r: int(r["tick"])):
        t, v = int(r["tick"]), int(r["vbl"])
        m = by_end.get(v - 1)
        if not m or len(m) != 1:
            continue
        m = m[0]
        late = v - 1 > int(m["vbl_end"])
        busy_a, busy_m = float(r["busy_cck"]), float(m["busy_cycles"])
        ok = (t > 0 and float(m["idle_sec_cycles"]) == 0 and int(r["perturbed"]) == 0 and busy_m > 0
              and busy_a > 0 and not late and not late_prev)
        late_prev = late
        if ok:
            s = (busy_m / ARC) / (busy_a / CCK)
            s_all.append(s)
            if w0 <= v - 1 <= w1:
                s_win.append(s)

    fr = rows(run / "frames.csv")
    fw = [r for r in fr if w0 <= int(r["vbl"]) <= w1]
    if not fw:
        return {"run": str(run), "window": [w0, w1], "error": "no frames in the window"}
    before = [r for r in fr if int(r["vbl"]) < w0]
    base, last = (before[-1] if before else fw[0]), fw[-1]

    def delta(col):
        return int(last[col]) - int(base[col])

    nframes = delta("frame")
    shown_by_index = {}
    for r in rows(run / "renders.csv"):
        shown_by_index[int(r["index"])] = r            # the last record of each render index
    rw = [r for r in shown_by_index.values() if w0 <= int(r["tag"]) <= w1 and int(r["fshown"]) != 0]
    if not rw or nframes <= 0:
        return {"run": str(run), "window": [w0, w1], "error": "no shown renders in the window"}

    def col(name):
        return [int(r[name]) for r in rw]

    lat = [int(r["fshown"]) - int(r["fsnap"]) for r in rw]
    shown = sorted(col("fshown"))
    per = [b - a for a, b in zip(shown, shown[1:])]    # frames between consecutive shown renders
    status = json.loads((run / "status.json").read_text())

    def r4(x):
        return round(x, 4) if x is not None else None

    return {
        "run": str(run), "window": [w0, w1], "frames_in_window": nframes,
        "S": {"n": len(s_win), "median": r4(st.median(s_win)) if s_win else None, "p05": r4(quantile(s_win, .05)),
              "p95": r4(quantile(s_win, .95)), "mean": r4(st.fmean(s_win)) if s_win else None},
        "S_whole_run_median": r4(st.median(s_all)) if s_all else None,
        "commits_window": delta("commits"), "rate_hz": round(delta("commits") / (nframes / 50.0), 3),
        "renders_window": len(rw), "rate_from_renders_hz": round(len(rw) / (nframes / 50.0), 3),
        "rate_per_render_p50_hz": round(50.0 / st.median(per), 3) if per else None,
        "rate_per_render_p5_hz": round(50.0 / quantile(per, .95), 3) if per else None,
        "latency_p50": st.median(lat), "latency_p95": quantile(lat, .95),
        "fe_mean": round(st.fmean(col("fecck"))), "fe_p50": st.median(col("fecck")),
        "blt_mean": round(st.fmean(col("bltcck"))), "blocks_mean": round(st.fmean(col("blocks")), 1),
        "decode_mean": round(st.fmean(col("deccck"))),
        "tile_miss_mean": round(st.fmean(col("tmiss")), 2), "tile_acc_mean": round(st.fmean(col("tacc")), 2),
        "pieces_mean": round(st.fmean(col("npieces")), 1),
        "amiga_only_overruns_window": delta("aovr"), "planning_overruns_window": delta("rovr"),
        "st_overrun_window": delta("st_overrun"),
        "aovr_whole_run": status.get("v3", {}).get("aovr"),
        "deadline_whole_run": status.get("r_stats", {}).get("deadline"),
        "longtick_whole_run": status.get("r_stats", {}).get("longtick"),
    }


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 4:
        raise SystemExit(__doc__)
    res = figures(Path(argv[0]), Path(argv[1]), int(argv[2]), int(argv[3]))
    print(json.dumps(res, indent=1))
    return 1 if "error" in res else 0


if __name__ == "__main__":
    sys.exit(main())
