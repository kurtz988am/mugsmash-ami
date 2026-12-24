#!/usr/bin/env python3
"""Per-phase timing report of a render for the three stage-1 timing scenarios.

  tools/.venv/bin/python tools/build/m2phases.py run --out DIR [--scenarios A,B]
        [--irqpts-dir DIR] [--ref-dir DIR] [--variants noyield,yield] [--jobs N] [--analyse-only]
  tools/.venv/bin/python tools/build/m2phases.py compare DIR_A DIR_B [--out FILE]

run builds, from the current sources, for m1_stage1 (gameplay vbl 760-4360), m2_stage1_long
(549-11100) and duo1_stage1 (4400-12900):
  adf/time_NAME.adf    the timing replay build, as "tools/build/m2.py --all" makes it. Its figures
                       are the ones that count: renders per second, RL_FECCK (front end per
                       render), the blitter phase, S.
  adf/trace_NAME.adf   the trace build: the same replay with the scenario's own tile store and
                       SPR_TRACE=2 (a 128-byte record per render, spr.s spr_trace, in a ring of
                       1,024 at the end of store region S3), SPR_EXCL=1 (the clock leaves out the
                       VERTB handlers that nest inside a phase), R_PHASES=1 (the time of each
                       call of the render in the record's RL_PH* fields, r_main.s) and R_YIELD=0
                       (the planning is not suspended, so no logic tick runs inside a phase).
  adf/tracey_NAME.adf  the trace build with R_YIELD=1 (suspended planning, as in the game): the
                       check of the method. A phase counts only in the renders in which no logic
                       tick ended during it.
The runs go through tools/build/m2run.py (headless), all in parallel; the trace ring and the raw
render records are read every frame (m2run.py --ring, --renders-raw), so the ring never wraps
unread. Outputs: DIR/report.md and DIR/report.json (DIR/adf, DIR/runs and DIR/logs hold the
builds, runs and logs). --analyse-only writes the report again from the runs in DIR.

A trace run is "in sync" when its replay did not fail (status irq_fail 0, no crash), it reached
the window's end with the same tick count as the timing run, and the game's memory at the
window's two ends (the regions tools/analysis/m1_lockstep.py compares, without the stack) equals
the timing run's. The report's phase column comes from the R_YIELD=0 build when it is in sync,
else from the R_YIELD=1 build.

All times are CCK (3,546,895 per second) on the emulated A1200, means per render over the
renders whose tag lies in the gameplay window. The emulator is deterministic: the same ADF gives
the same figures, so a difference between two reports is exact.

compare prints the before/after table of two reports per scenario and figure: A, B, B - A and
the change in percent.

--irqpts-dir: the interrupt points (DIR/NAME/irqpts.csv; default build/accept/proof/irqpts, as
the acceptance command tools/verify/m2accept.py leaves them). --ref-dir: the MAME references
(DIR/NAME/ticks.csv, for S; default build/accept/proof/ref).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics as st
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in ("tools/build", "tools/amiga", "tools/analysis", "tools/verify"):
    sys.path.insert(0, str(ROOT / _p))
PY = sys.executable
M2, M2RUN = "tools/build/m2.py", "tools/build/m2run.py"

# name: frames of the timing run, gameplay window (vbl)
SCEN = {"m1_stage1": (9000, 760, 4360), "m2_stage1_long": (18000, 549, 11100), "duo1_stage1": (17000, 4400, 12900)}
RING_N, RING_REC = 1024, 128
TRACE_DEFS = ("SPR_TRACE=2", "SPR_EXCL=1", "SPR_IN_STORE=1", "R_PHASES=1")
VARIANTS = {"noyield": ("trace", "R_YIELD=0"), "yield": ("tracey", "R_YIELD=1")}

# the trace record (spr.s spr_trace): longs at 8, words at 84
T_LONGS = ("snap", "group", "match", "dirty", "iso", "rast", "cache", "dec", "mcomp", "em2", "em23", "em5", "hud",
           "wall", "hal", "tym", "rest", "wdraw", "hdraw")
T_WORDS = ("npieces", "nobj", "drawn", "iso_n", "hdrawn", "tacc", "tmiss", "oacc", "omiss", "ncomp", "nblit", "nobjc",
           "src", "flags", "full", "wx")
# phase -> its bit in the record's tick mask (spr.s SV_TYM: (SV_T_x - SV_T_SNAP) / 8)
T_BIT = {"snap": 0, "cache": 2, "dec": 3, "mcomp": 4, "em23": 5, "em5": 6, "group": 7, "match": 10, "dirty": 11,
         "iso": 12, "rast": 13}
CALLS = (("c_spr_snap", "RL_PHSSNAP"), ("c_pf_snap", "RL_PHPSNAP"), ("c_pf_prepare", "RL_PHPPREP"),
         ("c_spr_prepare", "RL_PHSPREP"), ("c_pf_emit", "RL_PHPEMIT"), ("c_spr_emit", "RL_PHSEMIT"), ("c_tail", "RL_PHTAIL"))
RL_L = ("tag", "fsnap", "fshown", "fecck", "deccck", "cellcck", "bltcck", "words", "hdraw", "hrest")
RL_W = ("buf", "nobj", "nobjdrawn", "nhuddrawn", "cmiss", "ncols", "tmiss", "src")

# report and compare rows: build ("n" timing build, "t" trace build), key, label, kind
ROWS = (
    ("n", "rate_hz", "renders per second", "hz"),
    ("n", "fe_mean", "front end per render (RL_FECCK), mean", "cck"),
    ("n", "fe_p50", "front end per render, p50", "cck"),
    ("n", "fe_p95", "front end per render, p95", "cck"),
    ("n", "blt_mean", "blitter phase per render", "cck"),
    ("n", "S", "S (median)", "s"),
    ("n", "renders", "renders in the window", "n0"),
    ("n", "skip_share_world", "world objects not redrawn (dirty skip)", "pct"),
    ("t", "c_spr_snap", "spr_snap", "cck"),
    ("t", "c_pf_snap", "pf_snap", "cck"),
    ("t", "c_pf_prepare", "pf_prepare", "cck"),
    ("t", "cell", "- of it cell compose (RL_CELLCCK)", "cck"),
    ("t", "c_spr_prepare", "spr_prepare", "cck"),
    ("t", "group", "- group", "cck"),
    ("t", "match", "- match", "cck"),
    ("t", "dirty", "- dirty", "cck"),
    ("t", "iso", "- iso", "cck"),
    ("t", "rast", "- raster", "cck"),
    ("t", "cache", "- cache pass", "cck"),
    ("t", "dec", "- tile decode", "cck"),
    ("t", "dec_per_miss", "  per tile miss", "cck"),
    ("t", "mcomp", "- CPU composition", "cck"),
    ("t", "em2", "- composition blocks", "cck"),
    ("t", "em2_per_call", "  per call", "cck"),
    ("t", "em3", "- restore blocks", "cck"),
    ("t", "em3_per_call", "  per call", "cck"),
    ("t", "c_pf_emit", "pf_emit", "cck"),
    ("t", "c_spr_emit", "spr_emit", "cck"),
    ("t", "em5", "- draw blocks", "cck"),
    ("t", "em5_per_call", "  per call", "cck"),
    ("t", "hud", "  of it HUD strips", "cck"),
    ("t", "c_tail", "display list, end, submit", "cck"),
    ("t", "calls_total", "total of the seven calls", "cck"),
    ("t", "spr_renderer", "sprite renderer (snap + phases)", "cck"),
    ("t", "hal", "VERTB handlers nested in a render (left out above)", "cck"),
    ("t", "fe_mean", "RL_FECCK of this build (handlers included)", "cck"),
    ("t", "renders", "renders in the window", "n0"),
    ("t", "npieces", "pieces per render", "n"),
    ("t", "nobj", "objects per render (HUD strips included)", "n"),
    ("t", "drawn", "objects drawn per render", "n"),
    ("t", "tacc", "tile accesses per render", "n"),
    ("t", "oacc", "composed accesses per render", "n"),
    ("t", "tmiss", "tile misses per render", "n"),
    ("t", "ncomp", "composition calls per render", "n"),
    ("t", "nblit", "restore calls per render", "n"),
    ("t", "nobjc", "draw calls per render", "n"),
    ("t", "skip_share", "objects not redrawn (dirty skip, HUD strips included)", "pct"),
    ("t", "iso_share_drawn", "isolated objects, of the drawn", "pct"),
    ("t", "iso_share_all", "isolated objects, of all", "pct"),
    ("t", "scroll_share", "renders that scroll", "pct"),
    ("t", "hud_scroll_strips", "HUD strips drawn, scroll renders", "n"),
    ("t", "hud_other_strips", "HUD strips drawn, other renders", "n"),
    ("t", "hud_scroll_cpu", "HUD draw CPU, scroll renders", "cck"),
    ("t", "hud_other_cpu", "HUD draw CPU, other renders", "cck"),
    ("t", "hud_scroll_words", "HUD draw + restore plane-words, scroll renders", "n0"),
    ("t", "hud_other_words", "HUD draw + restore plane-words, other renders", "n0"),
    ("t", "hud_scroll_blit", "HUD blits, scroll renders (est.: the timing build's CCK per plane-word)", "cck"),
    ("t", "hud_other_blit", "HUD blits, other renders (est.)", "cck"),
    # not a timing figure: the room left in the HAL region, from the build's report beside its ADF
    ("n", "resident_free", "free resident bytes (HAL region)", "n0"),
    ("t", "resident_free", "free resident bytes (HAL region)", "n0"),
)


def sh(log: Path, *cmd) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "w") as f:
        return subprocess.run([str(c) for c in cmd], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT).returncode


def rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def ring_base(A: dict, n: int = RING_N) -> int:
    """The trace ring's address: the last n (RING_N, or run --ring-n) records' worth of store region S3."""
    return (A["MAP_S3_END"] - 4 - n * RING_REC) & ~0xFF


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def pctl(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def ratio(a, b):
    return a / b if b else None


# ------------------------------------------------------------------------------------- builds, runs
def build_and_run(a, A: dict, out: Path) -> list[str]:
    adf, runs, logs = out / "adf", out / "runs", out / "logs"
    n = getattr(a, "ring_n", RING_N)        # run --ring-n: a smaller ring leaves S3's tail to --define SPR_DATA=
    base = ring_base(A, n)
    dv = dict(d.split("=", 1) for d in a.define if "=" in d)
    if a.variants and dv.get("SPR_DATA", "").isdigit() and dv.get("SPR_DATA_SIZE", "").isdigit():
        lo, hi = int(dv["SPR_DATA"]), int(dv["SPR_DATA"]) + int(dv["SPR_DATA_SIZE"])
        if lo < base + 4 + n * RING_REC and base < hi:
            return [f"the trace ring ${base:06X} ({n} records) reaches into SPR_DATA ${lo:06X}-${hi - 1:06X}: give a smaller --ring-n"]
    # the trace builds' own defines: one already given by --define is not repeated (vasm: repeatedly defined symbol)
    tdefs = tuple(d for d in TRACE_DEFS if d not in a.define) + ((f"SPR_TRACE_N={n}",) if n != RING_N else ())
    prof = ["--profile", "fast"] if a.profile == "fast" else []
    regions = ["--fast-regions", a.fast_regions] if a.fast_regions else []      # a build option
    xdefs = [x for d in a.define for x in ("--define", d)]      # --define: every build (e.g. M3_DEBUGPAL=0)
    jobs, errs = [], []
    L = getattr(a, "load_d", None) or {}        # --load: its own scenario, interrupt points, m2.py arguments and store
    for name in a.scen:
        scen = ROOT / "tools/scenarios" / f"{name}.json"
        irq = a.irqpts_dir / name / "irqpts.csv"
        if L:
            scen, irq = ROOT / L["scenario"], ROOT / L["irqpts"]
        if not irq.exists():
            raise SystemExit(f"m2phases: {rel(irq)} is missing (--irqpts-dir; tools/build/m2run.py irqpts makes it)")
        common = [PY, M2, *prof, *regions, *xdefs, "--scenario", scen, "--irqpts", irq, "--force-vbl", 0, "--boot-line", -1]
        store = ["--store", "scenario"]
        if L:       # the load's store directory in BOTH builds (the timing build must hold the window's tiles too)
            common += [*L.get("m2_args", []), "--store", ROOT / L["store"]]
            store = []
        jobs.append((f"time_{name}", common, name, False))
        for v in a.variants:
            stem, yld = VARIANTS[v]
            defs = [x for d in tdefs + (yld, f"SPR_TRACE_BASE={base}") for x in ("--define", d)]
            jobs.append((f"{stem}_{name}", common + store + defs, name, True))

    def build(job):
        tag, cmd, _, _ = job
        return tag, sh(logs / f"build_{tag}.log", *cmd, "--out", adf / f"{tag}.adf")

    with ThreadPoolExecutor(a.jobs) as ex:
        for tag, rc in ex.map(build, jobs):
            if rc:
                errs.append(f"build {tag}: exit {rc} (see {rel(logs / f'build_{tag}.log')})")
    if errs:
        return errs
    for tag, _, name, trace in jobs:        # the trace ring must lie in the free part of S3
        if trace:
            s3 = json.loads((adf / f"{tag}.json").read_text())["store"]["regions"].get("S3")
            end = int(s3["start"].lstrip("$"), 16) + s3["used"] if s3 else A["MAP_S3"]
            if end > base:
                errs.append(f"{tag}: the tile store ends at ${end:06X}, inside the trace ring (${base:06X})")
    if errs:
        return errs

    def run(job):
        tag, _, name, trace = job
        frames, w0, w1 = SCEN[name]
        more = prof + ["--renders-raw", "--ring", f"sprtrace={base}:{n}:{RING_REC}"] if trace else prof
        return tag, sh(logs / f"run_{tag}.log", PY, M2RUN, "run", "--adf", adf / f"{tag}.adf", "--frames",
                       frames * (2 if trace else 1), "--turbo", "--frame-log", "--dump-vbl", f"{w0},{w1}",
                       "--until-vbl", w1 + 100, "--out", runs / tag, *more)

    with ThreadPoolExecutor(len(jobs)) as ex:
        for tag, rc in ex.map(run, jobs):
            if rc:
                errs.append(f"run {tag}: exit {rc} (see {rel(logs / f'run_{tag}.log')})")
    return errs


# ------------------------------------------------------------------------------------- analysis
def timing_figures(run: Path, ref_ticks: Path, w0: int, w1: int) -> dict:
    """The timing build's figures: tools/verify/m2rate.py for the rate, RL_FECCK and S; the rest
    from renders.csv over the same renders (tag in the window, shown)."""
    import m2rate
    out = {}
    if ref_ticks.exists():
        f = m2rate.figures(run, ref_ticks, w0, w1)
        out.update({"rate_hz": f.get("rate_hz"), "S": (f.get("S") or {}).get("median"), "m2rate_fe_mean": f.get("fe_mean")})
    with open(run / "renders.csv", newline="") as fh:
        rows = {int(r["index"]): r for r in csv.DictReader(fh)}
    rw = [r for r in rows.values() if w0 <= int(r["tag"]) <= w1 and int(r["fshown"]) != 0]
    if not rw:
        return out | {"error": "no shown renders in the window"}

    def col(k):
        return [int(r[k]) for r in rw]

    if "rate_hz" not in out:            # no MAME reference: the rate from the shown renders alone
        with open(run / "frames.csv", newline="") as fh:
            fr = [r for r in csv.DictReader(fh) if w0 <= int(r["vbl"]) <= w1]
        out["rate_hz"] = round(len(rw) / ((int(fr[-1]["frame"]) - int(fr[0]["frame"])) / 50.0), 3) if len(fr) > 1 else None
    fe = col("fecck")
    out.update({"fe_mean": mean(fe), "fe_p50": st.median(fe), "fe_p95": pctl(fe, .95), "blt_mean": mean(col("bltcck")),
                "renders": len(rw), "npieces": mean(col("npieces")), "world_objects": mean(col("nobj")),
                "world_drawn": mean(col("nobjdrawn")), "hud_strips": mean(col("nhuddrawn")),
                "skip_share_world": 1 - ratio(sum(col("nobjdrawn")), sum(col("nobj"))) if sum(col("nobj")) else None,
                "deccck": mean(col("deccck")), "cellcck": mean(col("cellcck")), "tmiss": mean(col("tmiss")),
                "blocks": mean(col("blocks")), "blt_per_word": ratio(sum(col("bltcck")), sum(col("words")))})
    return out


def trace_records(path: Path) -> dict[int, dict]:
    b = path.read_bytes()
    out = {}
    for o in range(0, len(b) - RING_REC - 3, RING_REC + 4):
        a = o + 4
        r = dict(zip(T_LONGS, struct.unpack_from(f">{len(T_LONGS)}I", b, a + 8)))
        r.update(zip(T_WORDS, struct.unpack_from(f">{len(T_WORDS)}H", b, a + 84)))
        r["tag"], r["index"] = struct.unpack_from(">II", b, a)
        out[r["index"]] = r                 # by snapshot number = the render record's index
    return out


def render_records(path: Path, A: dict) -> dict[int, dict]:
    b, size = path.read_bytes(), A["RL_SIZE"]
    out = {}
    for o in range(0, len(b) - size - 3, size + 4):
        i, = struct.unpack_from(">I", b, o)
        rec = b[o + 4:o + 4 + size]
        r = {k: struct.unpack_from(">I", rec, A["RL_" + k.upper()])[0] for k in RL_L}
        r.update({k: struct.unpack_from(">H", rec, A["RL_" + k.upper()])[0] for k in RL_W})
        for key, sym in CALLS:
            if sym == "RL_PHTAIL":
                v, = struct.unpack_from(">H", rec, A[sym])
                r[key], r[key + "_tick"] = v & 0x7FFF, v >> 15
            else:
                v, = struct.unpack_from(">I", rec, A[sym])
                r[key], r[key + "_tick"] = v & 0x7FFFFFFF, v >> 31
        out[i] = r
    return out


def trace_figures(run: Path, A: dict, w0: int, w1: int, per_word: float | None = None) -> dict:
    T = trace_records(run / "sprtrace.bin")
    R = render_records(run / "renders.bin", A)
    rj = json.loads((run / "run.json").read_text())
    scroll, last_wx = {}, {}
    for i in sorted(T):                     # a scroll render: the window's world X differs from the
        if i in R and R[i]["tag"] == T[i]["tag"]:       # one of the last render into the same buffer
            buf = R[i]["buf"]
            scroll[i] = buf in last_wx and last_wx[buf] != T[i]["wx"]
            last_wx[buf] = T[i]["wx"]
    ids = [i for i in sorted(scroll) if w0 <= T[i]["tag"] <= w1]
    out = {"renders": len(ids), "trace_records": len(T), "ring": (rj.get("rings") or {}).get("sprtrace"),
           "unjoined": sum(1 for i in T if w0 <= T[i]["tag"] <= w1) - len(ids)}
    if not ids:
        return out | {"error": "no trace records in the window"}
    dropped = {}

    def tmean(key, bit, f=None):            # mean over the renders in which no tick ended in the phase
        ok = [i for i in ids if not T[i]["tym"] >> bit & 1]
        dropped[key] = len(ids) - len(ok)
        return ok, mean((f(T[i]) if f else T[i][key]) for i in ok)

    for key in ("snap", "group", "match", "dirty", "iso", "rast", "cache", "dec", "mcomp", "em5"):
        _, out[key] = tmean(key, T_BIT[key])
    ok23, out["em2"] = tmean("em2", T_BIT["em23"])
    _, out["em3"] = tmean("em3", T_BIT["em23"], lambda r: r["em23"] - r["em2"])
    ok5, out["hud"] = tmean("hud", T_BIT["em5"])
    okd = [i for i in ids if not T[i]["tym"] >> T_BIT["dec"] & 1]
    out["dec_per_miss"] = ratio(sum(T[i]["dec"] for i in okd), sum(T[i]["tmiss"] for i in okd))
    out["em2_per_call"] = ratio(sum(T[i]["em2"] for i in ok23), sum(T[i]["ncomp"] for i in ok23))
    out["em3_per_call"] = ratio(sum(T[i]["em23"] - T[i]["em2"] for i in ok23), sum(T[i]["nblit"] for i in ok23))
    out["em5_per_call"] = ratio(sum(T[i]["em5"] for i in ok5), sum(T[i]["nobjc"] for i in ok5))
    for key, _ in CALLS:
        ok = [i for i in ids if not R[i][key + "_tick"]]
        dropped[key] = len(ids) - len(ok)
        out[key] = mean(R[i][key] for i in ok)
    parts = [out[k] for k, _ in CALLS]
    out["calls_total"] = sum(parts) if all(p is not None for p in parts) else None
    parts = [out[k] for k in ("snap", "group", "match", "dirty", "iso", "rast", "cache", "dec", "mcomp", "em2", "em3", "em5")]
    out["spr_renderer"] = sum(parts) if all(p is not None for p in parts) else None
    out["hal"] = mean(T[i]["hal"] for i in ids)
    out["fe_mean"] = mean(R[i]["fecck"] for i in ids)
    out["cell"] = mean(R[i]["cellcck"] for i in ids)
    out["cells"] = mean(R[i]["cmiss"] for i in ids)
    out["renders_with_a_tick_inside"] = sum(1 for i in ids if T[i]["tym"])
    for key in ("npieces", "nobj", "drawn", "iso_n", "hdrawn", "tacc", "tmiss", "oacc", "omiss", "ncomp", "nblit", "nobjc"):
        out[key] = mean(T[i][key] for i in ids)
    nobj, drawn, iso = (sum(T[i][k] for i in ids) for k in ("nobj", "drawn", "iso_n"))
    out["skip_share"] = 1 - ratio(drawn, nobj) if nobj else None
    out["iso_share_drawn"], out["iso_share_all"] = ratio(iso, drawn), ratio(iso, nobj)
    out["skip_share_world"] = (1 - sum(R[i]["nobjdrawn"] for i in ids) / sum(R[i]["nobj"] for i in ids)
                               if sum(R[i]["nobj"] for i in ids) else None)
    # the HUD on scroll renders: strips, the CPU that draws them, the plane-words of its draw and
    # restore blits, and those priced with the timing build's blitter CCK per plane-word of all
    # blits (est.: RL_BLTCCK / RL_WORDS over the window; this build's own if none is given)
    per_word = per_word or ratio(sum(R[i]["bltcck"] for i in ids), sum(R[i]["words"] for i in ids))
    out["blit_cck_per_word"] = per_word
    out["scroll_share"] = sum(scroll[i] for i in ids) / len(ids)
    for name, sel in (("scroll", [i for i in ids if scroll[i]]), ("other", [i for i in ids if not scroll[i]])):
        out[f"hud_{name}_renders"] = len(sel)
        out[f"hud_{name}_strips"] = mean(T[i]["hdrawn"] for i in sel)
        out[f"hud_{name}_cpu"] = mean(T[i]["hud"] for i in sel if i in ok5)
        words = mean(R[i]["hdraw"] + R[i]["hrest"] for i in sel)
        out[f"hud_{name}_words"] = words
        out[f"hud_{name}_blit"] = words * per_word if words is not None and per_word else None
    out["dropped"] = dropped
    return out


def sync_check(norm: Path, tr: Path, w0: int, w1: int) -> dict:
    """Does the trace run replay the same game as the timing run (see the module text)?"""
    import m1_lockstep as L
    sn, stt = (json.loads((r / "status.json").read_text()) for r in (norm, tr))
    out = {"irq_fail": stt.get("irq_fail"), "crash": stt.get("crash"), "irq_fail_timing": sn.get("irq_fail")}
    ok = not stt.get("irq_fail") and not stt.get("crash")
    for w in (w0, w1):
        pa, pb = (r / f"chip_v{w:06d}.bin" for r in (norm, tr))
        if not (pa.exists() and pb.exists()):
            out[f"vbl_{w}"] = "dump missing"
            ok = False
            continue
        ca, cb = pa.read_bytes(), pb.read_bytes()
        ta, tb = L.status_block(ca)["ticks"], L.status_block(cb)["ticks"]
        try:
            la, lb = L.fast_layout(ca, norm), L.fast_layout(cb, tr)
        except L.RefError as e:
            out[f"vbl_{w}"] = str(e)
            ok = False
            continue
        diff = {}
        for name, _, addr, size, strict in L.REGIONS:
            if not strict:
                continue
            n = L.state_diff(name, ca[addr:addr + size], cb[addr:addr + size], addr, la, lb)
            if n:
                diff[name] = n
        out[f"vbl_{w}"] = {"ticks": [ta, tb], "differing_bytes": diff}
        for k, x in (("timing", la), ("trace", lb)):
            if x and x["moved"]:        # fast profile: the dumps hold mirrors of these regions (hal.s fast_mirror)
                out[f"vbl_{w}"].setdefault("mirrored", {})[k] = x["moved"] + [f"hits {x['hits']}"] * bool(x["hits"])
                ok = ok and not x["hits"]
        ok = ok and ta == tb and not diff
    frames = []
    for r in (norm, tr):
        with open(r / "frames.csv", newline="") as fh:
            fr = [int(x["frame"]) for x in csv.DictReader(fh) if w0 <= int(x["vbl"]) <= w1]
        frames.append(fr[-1] - fr[0] if fr else None)
    out["frames_in_window"] = frames        # the timing run, the trace run
    out["in_sync"] = bool(ok)
    return out


def resident_free(out: Path, tag: str):
    """Free bytes of the HAL region in a build (resident_bytes_free of its report beside the ADF), or None."""
    try:
        return json.loads((out / "adf" / f"{tag}.json").read_text()).get("resident_bytes_free")
    except (OSError, ValueError):
        return None


def analyse(a, A: dict, out: Path) -> dict:
    rep = {"window_unit": "vbl", "cck_per_second": 3546895, "ring_base": f"${ring_base(A, getattr(a, 'ring_n', RING_N)):06X}", "scenarios": {}}
    for name in a.scen:
        _, w0, w1 = SCEN[name]
        runs = out / "runs"
        s = {"window": [w0, w1], "adf_sha1": {}}
        for tag in [f"time_{name}"] + [f"{VARIANTS[v][0]}_{name}" for v in a.variants]:
            p = out / "adf" / f"{tag}.adf"
            if p.exists():
                s["adf_sha1"][tag] = hashlib.sha1(p.read_bytes()).hexdigest()
        L = getattr(a, "load_d", None)
        ref_ticks = ROOT / L["ref_ticks"] if L else a.ref_dir / name / "ticks.csv"
        s["n"] = timing_figures(runs / f"time_{name}", ref_ticks, w0, w1)
        s["n"]["resident_free"] = resident_free(out, f"time_{name}")
        for v in a.variants:
            run = runs / f"{VARIANTS[v][0]}_{name}"
            s[v] = trace_figures(run, A, w0, w1, s["n"].get("blt_per_word"))
            s[v]["sync"] = sync_check(runs / f"time_{name}", run, w0, w1)
            s[v]["resident_free"] = resident_free(out, f"{VARIANTS[v][0]}_{name}")
        good = [v for v in a.variants if s[v]["sync"]["in_sync"] and "error" not in s[v]]
        s["primary"] = "noyield" if "noyield" in good else (good[0] if good else a.variants[0])
        s["t"] = s[s["primary"]]
        rep["scenarios"][name] = s
    return rep


# ------------------------------------------------------------------------------------- report
def fmt(v, kind: str) -> str:
    if v is None:
        return "-"
    if kind == "cck":
        return f"{v:,.0f}"
    if kind == "pct":
        return f"{100 * v:.1f} %"
    if kind == "hz":
        return f"{v:.3f}"
    if kind == "s":
        return f"{v:.4f}"
    return f"{v:,.0f}" if kind == "n0" else f"{v:,.1f}"


def report_md(rep: dict, variants: list[str]) -> str:
    L = ["# Per-phase timing report (tools/build/m2phases.py)", "",
         "CCK per render, means over the renders of the gameplay window, emulated A1200. \"timing\" is the",
         "timing replay build (the figures that count). \"trace\" is the trace build the phases come from",
         "(R_YIELD=0 when that run is in sync, else R_YIELD=1); \"check\" is the other trace build. In the",
         "R_YIELD=1 build a phase counts only in the renders in which no logic tick ended during it: long",
         "phases are dropped more often (last column), so its totals of long phases are low; its short",
         "phases and per-call costs are the check. The trace builds carry the measurement itself (the",
         "timestamps and the record) and the R_YIELD=0 build has fewer handlers inside a planning, so",
         "their RL_FECCK differs from the timing build's."]
    for name, s in rep["scenarios"].items():
        prim = s["primary"]
        other = next((v for v in variants if v != prim), None)
        L += ["", f"## {name} (vbl {s['window'][0]}-{s['window'][1]})", ""]
        for v in variants:
            y, t = s[v]["sync"], s[v]
            n = s["n"]
            d = 100 * (t["fe_mean"] / n["fe_mean"] - 1) if t.get("fe_mean") and n.get("fe_mean") else None
            L.append(f"- trace build {v} ({'the phase column' if v == prim else 'the check column'}): "
                     f"{'in sync' if y['in_sync'] else 'NOT in sync'} (irq_fail {y['irq_fail']}, ticks and differing "
                     f"game bytes at the window's ends: "
                     + "; ".join(f"{k[4:]}: {json.dumps(y[k]['ticks'])} {json.dumps(y[k]['differing_bytes'])}"
                                 if isinstance(y[k], dict) else f"{k[4:]}: {y[k]}" for k in y if k.startswith("vbl_"))
                     + f"), {t.get('renders')} renders against {n.get('renders')}, RL_FECCK {fmt(t.get('fe_mean'), 'cck')}"
                     + (f" ({d:+.1f} %)" if d is not None else "")
                     + f", frames in the window {y['frames_in_window'][1]} against {y['frames_in_window'][0]}, "
                     f"renders with a tick end inside {t.get('renders_with_a_tick_inside')}")
        L += ["", f"| Figure | timing | trace ({prim}) | check ({other or '-'}) | renders dropped (trace / check) |",
              "|---|---:|---:|---:|---:|"]
        for build, key, label, kind in ROWS:
            if build == "n":
                L.append(f"| {label} | {fmt(s['n'].get(key), kind)} | | | |")
            else:
                dr = "/".join(str(s[v].get("dropped", {}).get(key, "")) for v in ([prim] + ([other] if other else [])))
                L.append(f"| {label} | | {fmt(s[prim].get(key), kind)} | "
                         f"{fmt(s[other].get(key), kind) if other else '-'} | {dr if dr.strip('/') else ''} |")
    return "\n".join(L) + "\n"


def cmd_run(a) -> int:
    import m2check
    A = m2check.api()
    out = Path(a.out)
    out = out if out.is_absolute() else ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    a.load_d = json.loads(Path(a.load).read_text()) if a.load else None
    if a.load_d:        # --load FILE.json: a measuring load outside tools/scenarios/, the only entry of this run
        SCEN[a.load_d["name"]] = (a.load_d["frames"], *a.load_d["window"])
        a.scenarios = a.load_d["name"]
    a.scen = a.scenarios.split(",") if a.scenarios else list(SCEN)
    a.variants = a.variants.split(",")
    if a.ring_n < 2 or a.ring_n & (a.ring_n - 1) or a.ring_n > RING_N:
        raise SystemExit(f"m2phases: --ring-n takes a power of two up to {RING_N} (spr.s masks with SPR_TRACE_N-1): {a.ring_n}")
    bad = [x for x in a.scen if x not in SCEN] + [x for x in a.variants if x not in VARIANTS]
    if bad:
        raise SystemExit(f"m2phases: unknown scenario or variant: {', '.join(bad)}")
    a.irqpts_dir, a.ref_dir = (p if p.is_absolute() else ROOT / p for p in (Path(a.irqpts_dir), Path(a.ref_dir)))
    if not a.analyse_only:
        errs = build_and_run(a, A, out)
        if errs:
            print("\n".join(errs))
            return 1
    rep = analyse(a, A, out)
    if a.profile == "fast":
        rep["profile"] = "fast"
    (out / "report.json").write_text(json.dumps(rep, indent=1) + "\n")
    (out / "report.md").write_text(report_md(rep, a.variants))
    for name, s in rep["scenarios"].items():
        n, t = s["n"], s["t"]
        print(f"{name}: timing {fmt(n.get('rate_hz'), 'hz')} renders/s, RL_FECCK {fmt(n.get('fe_mean'), 'cck')}; "
              f"trace ({s['primary']}, {'in sync' if t['sync']['in_sync'] else 'NOT in sync'}) "
              f"calls {fmt(t.get('calls_total'), 'cck')}, sprite renderer {fmt(t.get('spr_renderer'), 'cck')}")
    print(f"report: {rel(out / 'report.md')}")
    return 0 if all(s[v]["sync"]["in_sync"] for s in rep["scenarios"].values() for v in [s["primary"]]) else 1


def cmd_compare(a) -> int:
    ra, rb = (json.loads((Path(p) / "report.json").read_text()) for p in (a.a, a.b))
    L = [f"# Per-phase comparison: A = {a.a}, B = {a.b}", ""]
    for name, sa in ra["scenarios"].items():
        sb = rb["scenarios"].get(name)
        if sb is None:
            continue
        L += [f"## {name} (trace build: A {sa['primary']}, B {sb['primary']})", "",
              "| Figure | A | B | B - A | % |", "|---|---:|---:|---:|---:|"]
        for build, key, label, kind in ROWS:
            va, vb = sa[build].get(key), sb[build].get(key)
            if va is None or vb is None:
                L.append(f"| {label.strip()} ({'timing' if build == 'n' else 'trace'}) | {fmt(va, kind)} | {fmt(vb, kind)} | | |")
                continue
            d = vb - va
            ds = f"{100 * d:+.1f} pt" if kind == "pct" else (f"{d:+,.0f}" if kind in ("cck", "n0") else f"{d:+,.3f}")
            L.append(f"| {label.strip()} ({'timing' if build == 'n' else 'trace'}) | {fmt(va, kind)} | {fmt(vb, kind)} | {ds} | "
                     f"{f'{100 * d / va:+.1f}' if va else ''} |")
        L.append("")
    text = "\n".join(L)
    if a.out:
        Path(a.out).write_text(text)
    print(text)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", required=True)
    r.add_argument("--scenarios", help="comma-separated (default: all three)")
    r.add_argument("--irqpts-dir", default="build/accept/proof/irqpts")
    r.add_argument("--ref-dir", default="build/accept/proof/ref")
    r.add_argument("--variants", default="noyield,yield", help="trace builds: noyield (R_YIELD=0), yield (R_YIELD=1)")
    r.add_argument("--jobs", type=int, default=6, help="parallel builds")
    r.add_argument("--profile", default="chip", choices=("chip", "fast"), help="fast: m2.py --profile fast builds, run on "
                   "model a1200f; a run without relocation fails (m2run.py --profile fast)")
    r.add_argument("--fast-regions", help="--profile fast: m2.py --fast-regions (default: m2.py's)")
    r.add_argument("--define", action="append", default=[], help="assembler symbol NAME=VALUE for every build (m2.py --define), e.g. M3_DEBUGPAL=0: the game's colours (M3 S3)")
    r.add_argument("--ring-n", type=int, default=RING_N, help="records of the trace ring (a power of two; default 1024): a smaller ring "
                   "starts higher in S3 (256: $1F6F00) and leaves the tail below it to --define SPR_DATA=; passed as SPR_TRACE_N")
    r.add_argument("--analyse-only", action="store_true", help="no builds or runs: the report from the runs in --out")
    r.add_argument("--load", metavar="FILE.json", help="a measuring load outside tools/scenarios/ in place of --scenarios: "
                   '{"name", "scenario", "irqpts", "ref_ticks", "store" (paths from the repo root; the store directory goes '
                   'to both builds), "frames", "window": [vbl0, vbl1], "m2_args": [...]} (e.g. m2.py --start-state / --end-vbl)')
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--out")
    a = ap.parse_args(argv)
    return cmd_run(a) if a.cmd == "run" else cmd_compare(a)


if __name__ == "__main__":
    raise SystemExit(main())
