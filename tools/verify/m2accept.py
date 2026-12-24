#!/usr/bin/env python3
"""M2 acceptance: rebuild everything from the ROMs, run every check and every negative control,
and judge the lot with one exit code.

  tools/verify/m2accept.py --out build/accept/run1 [--seed N | --points DIR] [--ref-cache DIR]
                           [--expect-playable SHA1] [--baseline-adfs DIR] [--unfixed-adf FILE]
  tools/verify/m2accept.py --out DIR --points-only [--seed N | --points DIR]
  tools/verify/m2accept.py --out DIR --summary-only

Exit 0 only when every check passes AND every negative control fails. Everything else is exit 1
and is listed by name under "== result": a check that fails, a control that passes, a job without
a done marker, an output that is missing or cannot be parsed, a count below expectation (for
example fewer dumps compared than dump points requested). Exit 2: wrong usage.

What runs (about 12 minutes on a 16-core host; the emulators run headless):
  1. dump points: copies of the six scenarios (tools/scenarios/) with their own "ref_dumps" (MAME
     windows [D-16, D+1] around each Amiga dump D) and "amiga_dumps", into OUT/scen. --seed N
     (default 1) picks fresh points; --points DIR takes existing copies as they are.
  2. MAME: the interrupt points of the scenarios and the references at the dump points.
  3. builds with an empty packer cache (M2_CACHE = OUT/cache): the 13-ADF set, the playable ADF,
     the three overlap builds (R_OVERLAP=1) and the control ADF (below).
  4. exact runs of the six scenarios (lockstep with MAME, then m2check: pen-exact, MAME-exact,
     no store miss) and the six timing runs;
  5. the three overlap timing runs, the m1_stage1 exact run on four other CPU models (--profile fast:
     the 040 and 060 ones with data-cache emulation, a1200_040dc/a1200_060dc), and the
     playable tests (tools/amiga/m2play.py over 12,000 and 18,000 frames, the tile scan and the
     every-frame probe of tools/verify/m2playx.py, from 20 frames before to 560 after the game
     over that the 12,000-frame play reports (the 18,000-frame play's when it comes later), so
     that it follows the game over and the name entry
     when the boot time changes; it runs after that play and must see the same game start);
  6. negative controls (each must FAIL, and for the stated reason):
       neg_lock    the m1_stage1 run against the m1_demo reference: the two shared dump points
                   must differ;
       store_run   m1_stage1 built with the m1_demo tile store: m2check must count store misses;
       plant_*     15 faults planted in the MAME check (tools/verify/m2plant.py; 5 kinds on 3
                   scenarios): exit code 1 with mame_exact below mame_compared. All 15 are
                   required; the three "none" runs must pass. list_from_v is only visible at a
                   dump point where sprite entries 50-349 are in use; on m2_attract_pics that
                   holds for part of the demo scene only, so a point set without such a point
                   fails the acceptance by this control;
       play_ctl, scan_ctl   the playable build with the m1_demo tile store (it lacks pages the
                   game needs): m2play.py and the tile scan must report missing tiles;
       play_old, scan_old   only with --unfixed-adf FILE: the same two tests on that ADF (its
                   store's tiles.json is expected at FILE's .work/store/).
       reg_m2test_tickend_ctl   m2test.py --suite tickend --plant (a tick that runs while a
                   planning is suspended writes its VRAM into that planning's VRAM shadows):
                   exit code 1 with "snapshot check failed" in the verdict line.
  7. regressions: m2test (four variants: real modules with --nest 1 and 0, the painter with its
     planted faults, the tick-end suite), pftest (two), blittest (two: the plain run, and --lists, where the engine group's calls go
     through the list entry points bq_composen, bq_copy8n and bq_objects), twelve sprtest runs.
Every job writes OUT/done/JOB (its exit code) when it has finished; running the command again
skips those jobs (--retry-failed runs the ones with an unexpected exit code again). OUT/tree.txt and
OUT/tree_end.txt hold a key of the files of src/ and tools/ and of the ROMs (arc/) at the start
and at the end of the jobs: resuming on another tree is refused (exit 2), and a run whose tree
changed while its jobs ran fails. Progress:
OUT/status.txt. Result: OUT/summary.txt (also printed) and OUT/result.json.

The timing runs are judged by their own checks only (the run and its reports succeed, the window
holds renders and paired ticks); the summary prints renders per second, the RL_FECCK mean and S
for comparison by the reader.

Dump-point freshness: picked points must not coincide with (a) the scenario file's own
"amiga_dumps" and "ref_dumps", ranges included, (b) the default dump list of
tools/analysis/m1_ref.py for the scenario's end, (c) and (d) the point lists of the two earlier
verifications (EARLIER1, EARLIER2 below). The picker moves each point of EARLIER2 by a seeded
random offset (small inside dense groups, up to 40 vbl elsewhere; wider only when everything
near is excluded), never before vbl 40 (MIN_PT: m1_attract's first renderer commit comes after
vbl 13, and earlier frames cannot be checked), so the number of points and their spread stay the same; m1_demo takes its
second and third point from m1_stage1 for the neg_lock control. The overlap of the points above
vbl 3 with each set is always printed; it must be zero for picked points.

--ref-cache DIR keeps the MAME outputs between runs: the interrupt points keyed by the content of
the scenario file, the references by the content of the scenario copy, both together with the
ROMs (arc/) and the MAME-side tools (MAME_INPUTS below). OUT/irqpts and OUT/ref then hold links
into DIR. The MAME binary itself is not part of the key: empty the cache when it changes.

The optional comparisons fail the acceptance when they differ: --expect-playable SHA1 (the
playable ADF), --baseline-adfs DIR (every *.adf there against OUT/adf; DIR/../ovl against the
overlap builds when it exists, or --baseline-ovl), --baseline-irqpts DIR (repeatable; the first
that holds NAME/irqpts.csv).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# The title logo's slide (src/hal/pf.s pf_bands: both views of the logo in one picture, in faded colours; decisions
# 103 / 106) is judged by eye: a picture taken inside it matches no single MAME frame. This tool compares pictures
# with MAME's, so its M7OPT builds leave the slide out (PF_BANDSOFF; deferred 278). M2ACCEPT_BANDS=1 keeps it in.
_md = os.environ.get("M2_DEFINES", "").split()
if "M7OPT" in [d.split("=")[0] for d in _md] and "PF_BANDSOFF" not in [d.split("=")[0] for d in _md] \
        and not os.environ.get("M2ACCEPT_BANDS"):
    os.environ["M2_DEFINES"] = " ".join(_md + ["PF_BANDSOFF=1"])

ROOT = Path(__file__).resolve().parents[2]
VENV = ROOT / "tools/.venv/bin/python"
PY = "tools/.venv/bin/python" if VENV.exists() else sys.executable
M2, M2RUN = "tools/build/m2.py", "tools/build/m2run.py"

SCEN = ("m1_attract", "m1_demo", "m1_stage1", "m2_attract_pics", "m2_stage1_long", "duo1_stage1")
EXACT = {"m1_attract": (1800, 8000), "m1_demo": (6000, 14000), "m1_stage1": (4400, 12000),       # end vbl, frames
         "m2_attract_pics": (5600, 12000), "m2_stage1_long": (14130, 20000), "duo1_stage1": (13000, 18000)}
TIMING = {"m1_attract": (5000, 10, 1800), "m1_demo": (9500, 10, 6000), "m1_stage1": (9000, 760, 4360),   # frames, window
          "m2_attract_pics": (9000, 90, 5600), "m2_stage1_long": (18000, 549, 11100),
          "duo1_stage1": (17000, 4400, 12900)}
OVERLAP = ("m1_stage1", "m2_stage1_long", "duo1_stage1")
MODELS = ("a1200_030", "a1200_040", "a1200_060", "a1200_ec060")
# --profile fast (item 35): its builds default to FAST_CACHE 2 (DTT1 copyback over the fast block on a 040/060), and
# only PUAE's data-cache models could show a copyback error (a missing CPUSH, a stale line; their effect is not yet
# proven, emu.py), so its 040/060 runs use them
FAST_MODELS = ("a1200_030", "a1200_040dc", "a1200_060dc", "a1200_ec060")
PLANT_SCEN = ("m2_stage1_long", "duo1_stage1", "m2_attract_pics")
FAULTS = ("fgy_plus1", "bgx_plus1", "list_from_v", "vref_eq_tag", "vref_minus1")
PROBE = (-20, 560)              # every-frame probe: frames from 20 before to 560 after the game over (probe_range)
PLAY = 12000                    # play_new, play_ctl (play_old), tile scans: past the game over (chip 10,575, fast step 2 10,000)
PLAY_LONG = 30000               # play_long's frames: it must reach the game over when play_new's 12,000 do not
                                # (M4 S8b: 18,000 -> 30,000; fast's game over came at 23,550, s8r/logs/play36.log)
MAME_INPUTS = ("arc", "tools/mame", "tools/build/m1run.py", "tools/build/m1_irqpts.lua", "tools/build/m2run.py",
               "tools/analysis/m1_ref.py", "tools/analysis/m1_scenario.py", "tools/analysis/gfx.py",
               "tools/analysis/ref_render.py")  # what the MAME outputs depend on besides the scenario
SPRTEST = (("shifts", "overlap", "edge"), ("scroll", "tickend", "cache"), ("wl:m1_demo:0:330:2",),
           ("wl:m1_demo:600:930:2",), ("wl:m1_demo:2450:2750",), ("wl:m1_attract:0:300",),
           ("wl:m1_stage1:640:940",), ("wl:m1_stage1:2300:2600",), ("wl:m1_stage1:3500:3740:2",),
           ("order", "collide"), ("wl:p2:186259:186409",), ("big",))
REG = {"reg_m2test_nest1": "m2test_real_nest1", "reg_m2test_nest0": "m2test_real_nest0",
       "reg_m2test_plant": "m2test_plant", "reg_m2test_tickend": "m2test_tickend", "reg_pftest_run": "pftest_run", "reg_pftest_scenes": "pftest_scenes",
       "reg_blittest": "blit", "reg_blittest_lists": "blit_lists"}
# Dump points of the two earlier verifications (vbl numbers only). EARLIER2 is also the picker's pattern.
EARLIER1 = {
    "m1_attract": [55, 333, 777, 1111, 1599, 1790],
    "m1_demo": [140, 640, 1010, 1555, 2040, 2777, 3500, 4444, 5150, 5480, 5960],
    "m1_stage1": [125, 260, 360, 500, 700, 1003, 1700, 2468, 3141, 3900, 4390],
    "m2_attract_pics": [120, 260, 520, 850, 1400, 1777, 2020, 2031, 2047, 2060, 2600, 3900, 5133, 5160, 5181, 5300,
                        5470, 5501, 5555],
    "m2_stage1_long": [50, 150, 333, 365, 390, 480, 777, 1500, 2600, 3900, 5555, 7000, 8888, 10500, 11300, 12000,
                       12800, 13100, 13300, 13500, 13700, 13900, 14000, 14120],
    "duo1_stage1": [200, 2000, 3695, 3800, 4100, 4316, 4400, 5000, 5800, 6600, 7400, 8200, 9000, 9900, 10700, 11600,
                    12400, 12950, 12999],
}
EARLIER2 = {
    "m1_attract": [40, 210, 480, 905, 1290, 1705, 1795],
    "m1_demo": [95, 300, 430, 890, 1300, 1820, 2400, 3050, 3980, 4700, 5300, 5700, 5995],
    "m1_stage1": [130, 300, 430, 610, 820, 1250, 1950, 2700, 3333, 3777, 4200, 4399],
    "m2_attract_pics": [100, 230, 470, 700, 1100, 1650, 2010, 2025, 2040, 2053, 2300, 3200, 4500, 5140, 5150, 5170,
                        5190, 5400, 5485, 5590],
    "m2_stage1_long": [70, 200, 345, 377, 420, 600, 1000, 2000, 3100, 4400, 6000, 7600, 9200, 10900, 11600, 12300,
                       12900, 13050, 13200, 13400, 13600, 13800, 13950, 14050, 14125],
    "duo1_stage1": [150, 1500, 3690, 3750, 4000, 4310, 4330, 4420, 4800, 5400, 6200, 7000, 7800, 8600, 9400, 10300,
                    11100, 12000, 12700, 12980],
}
SHARED = (300, 430)             # the EARLIER2 points that m1_demo and m1_stage1 share
MIN_PT = 40                     # no picked point before this vbl (frames before the renderer's first commit cannot be checked)
EXCL = ("scenario", "m1_ref", "earlier1", "earlier2")
# Fixed points added to every picked set, for the planted-fault controls only. They are not fresh and are
# left out of the freshness test and the point count; the positive checks run on them too. A planted
# fault shows only where the snapshot on screen uses the state it changes, and which snapshot is on
# screen at a point moves with the build's speed. Each thin control therefore has several points inside
# stretches where the fault showed with both the step-1 and the step-2 build of performance item 2
# (docs/perf2.md 7.2):
# - m2_attract_pics, list_from_v (sprite entries 50-349 in use and changing: about a third of the demo
#   scene's frames; a seed may pick no such point, and seed 2 did). Of the first two fixed points (vbl
#   2300 and 3177) only 2300 ever showed the fault, and step 2's faster build showed another snapshot
#   there. The eight points lie inside stretches of three to eight consecutive points of a scan of every
#   16th frame of the demo scene (32 to 112 frames; 2,800 to 6,800 differing pixels).
# - m2_stage1_long and duo1_stage1, vref_eq_tag (snapshots that take the late-snapshot rule: in these
#   scenarios the few hundred frames before and after the stage's gameplay; the picked sets caught the
#   fault at 2 of 25 and 2 of 20 frames). Six points each, inside stretches of four to eleven consecutive
#   points of a scan of every 8th frame (1,900 to 7,300 differing pixels).
CONTROL_PTS = {"m2_attract_pics": (2174, 2206, 2558, 2670, 2782, 3582, 3742, 4046),
               "m2_stage1_long": (300, 324, 444, 532, 13092, 13220),
               "duo1_stage1": (4052, 4084, 4292, 12818, 12946, 12962)}
DUMP_KEYS = ("ref_dumps", "amiga_dumps", "name")


# ---------------------------------------------------------------- small helpers

def rel(p) -> str:
    """A path as the tools get it: relative to the repository when it is inside."""
    q = os.path.abspath(str(p))             # links (the reference cache) stay as they are named
    return os.path.relpath(q, ROOT) if q.startswith(str(ROOT) + os.sep) else q


def sha1(p) -> str | None:
    try:
        return hashlib.sha1(Path(p).read_bytes()).hexdigest()
    except OSError:
        return None


def files_key(paths) -> str:
    """One SHA-1 over the names and contents of the files (directories recursively)."""
    h = hashlib.sha1()
    for p in paths:
        q = ROOT / p
        fs = sorted(f for f in q.rglob("*") if f.is_file() and "__pycache__" not in f.parts) if q.is_dir() else [q]
        for f in fs:
            h.update(f"{f.relative_to(ROOT)}\0{sha1(f) or 'missing'}\n".encode())
    return h.hexdigest()


def tree_key() -> str:
    """A key of the files of src/ and tools/ (tracked or untracked, not ignored) and of the ROMs."""
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "src", "tools"],
                         cwd=ROOT, capture_output=True, check=True).stdout.decode()
    return files_key(sorted({p for p in out.split("\0") if p}) + ["arc"])


def read(p) -> str | None:
    try:
        return Path(p).read_text(errors="replace")
    except OSError:
        return None


def last_json(p):
    """The JSON result of a log: the whole file, else its last non-empty line. None when the file
    is missing or neither parses to an object (a cut-off log counts as no result)."""
    text = read(p)
    if text is None or not text.strip():
        return None
    for cand in (text, text.strip().splitlines()[-1]):
        try:
            j = json.loads(cand)
        except ValueError:
            continue
        return j if isinstance(j, dict) else None
    return None


def tail(p, n=1, w=200) -> list[str]:
    text = read(p)
    return [ln[:w] for ln in text.strip().splitlines()[-n:]] if text and text.strip() else ["(missing)"]


def parse_vbls(s) -> list[int]:
    sys.path.insert(0, str(ROOT / "tools/build"))
    sys.path.insert(0, str(ROOT / "tools/analysis"))
    import m1run
    return m1run.parse_vbls(str(s or ""))


# ---------------------------------------------------------------- dump points

def exclusion_sets(name: str) -> dict[str, set[int]]:
    sys.path.insert(0, str(ROOT / "tools/analysis"))
    import m1_ref
    sc = json.loads((ROOT / "tools/scenarios" / f"{name}.json").read_text())
    return {"scenario": set(parse_vbls(sc.get("amiga_dumps"))) | set(parse_vbls(sc.get("ref_dumps"))),
            "m1_ref": set(m1_ref.default_dumps(int(sc["end"]))),
            "earlier1": set(EARLIER1[name]), "earlier2": set(EARLIER2[name])}


def pick_points(seed: int) -> dict[str, list[int]]:
    """EARLIER2's pattern, each point moved by a seeded offset to a vbl outside every exclusion set."""
    excl = {n: set().union(*exclusion_sets(n).values(), CONTROL_PTS.get(n, ())) for n in SCEN}
    end = {n: EXACT[n][0] for n in SCEN}
    shared: dict[int, int] = {}
    out = {}
    for n in ("m1_stage1",) + tuple(s for s in SCEN if s != "m1_stage1"):
        base = EARLIER2[n]
        got = [shared[p] for p in base if n == "m1_demo" and p in SHARED]
        for p in base:
            both = n == "m1_stage1" and p in SHARED
            if n == "m1_demo" and p in SHARED:
                continue

            def free(c):
                if not (MIN_PT <= c <= end[n]) or c in excl[n] or c in got:
                    return False
                return not both or (c <= end["m1_demo"] and c not in excl["m1_demo"])

            rng = random.Random(f"{seed}/{n}/{p}")
            w = max(1, min(40, min(abs(p - q) for q in base if q != p) // 3))
            while True:
                cand = [c for c in range(p - w, p + w + 1) if free(c)]
                if cand:
                    break
                w *= 2
                if w > 4 * end[n]:
                    raise SystemExit(f"no free dump point near vbl {p} of {n}")
            got.append(rng.choice(cand))
            if both:
                shared[p] = got[-1]
        assert len(set(got)) == len(base), n
        out[n] = sorted(got + list(CONTROL_PTS.get(n, ())))
    return out


def write_copy(name: str, pts: list[int], dest: Path) -> None:
    sc = json.loads((ROOT / "tools/scenarios" / f"{name}.json").read_text())
    end = int(sc["end"])
    ref = {0, 1, 2, 3}
    for d in pts:
        ref.update(v for v in range(max(0, d - 16), d + 2) if v <= end)
    sc["ref_dumps"] = ",".join(str(v) for v in sorted(ref))
    sc["amiga_dumps"] = ",".join(str(v) for v in sorted({0, 1, 2, 3, *pts}))
    sc["name"] = name
    dest.write_text(json.dumps(sc, indent=1) + "\n")


def check_copies(scen: Path, picked: bool) -> tuple[dict, list[tuple[str, str]], list[str]]:
    """Read OUT/scen: the points per scenario, the problems, and the report lines."""
    info, probs, lines = {}, [], []
    lines.append("== dump points (points above vbl 3; overlap with: scenario = the scenario file's own amiga_dumps and "
                 "ref_dumps with ranges, m1_ref = tools/analysis/m1_ref.py defaults, earlier1/2 = the two earlier "
                 "verifications; own = scenario or m1_ref)")
    tot = dict.fromkeys(EXCL + ("own", "points"), 0)
    for n in SCEN:
        own_file = ROOT / "tools/scenarios" / f"{n}.json"
        try:
            sc = json.loads((scen / f"{n}.json").read_text())
            src = json.loads(own_file.read_text())
            dumps, refs = parse_vbls(sc.get("amiga_dumps")), set(parse_vbls(sc.get("ref_dumps")))
        except (OSError, ValueError) as e:
            probs.append((f"scen:{n}", f"scenario copy missing or not readable ({e})"))
            continue
        end = int(src["end"])
        pts = [d for d in dumps if d > 3]
        if {k: v for k, v in sc.items() if k not in DUMP_KEYS} != {k: v for k, v in src.items() if k not in DUMP_KEYS}:
            probs.append((f"scen:{n}", "the copy differs from tools/scenarios in more than its dump lists"))
        if end != EXACT[n][0]:
            probs.append((f"scen:{n}", f"end {end} is not the run table's {EXACT[n][0]}"))
        if not pts or not set(range(4)) <= set(dumps) or max(pts) > end:
            probs.append((f"scen:{n}", "amiga_dumps must hold vbl 0-3 and points up to the scenario's end"))
        lone = [d for d in pts if not {d, min(d + 1, end)} <= refs]
        if lone:
            probs.append((f"scen:{n}", f"no MAME dump pair for the points {lone[:8]}"))
        ex = exclusion_sets(n)
        ctl = [d for d in CONTROL_PTS.get(n, ()) if picked]
        fresh = [d for d in pts if d not in ctl]
        ov = {k: len(set(fresh) & ex[k]) for k in EXCL}
        ov["own"] = len(set(fresh) & (ex["scenario"] | ex["m1_ref"]))
        info[n] = {"dumps": len(dumps), "points": pts, "control_points": ctl, "overlap": ov}
        tot["points"] += len(fresh)
        for k in ov:
            tot[k] += ov[k]
        lines.append(f"  {n}: {len(fresh)} points; overlap " + ", ".join(f"{k} {ov[k]}" for k in EXCL) + f"; own {ov['own']}"
                     + (f"; plus control points {ctl} (not counted)" if ctl else ""))
        if picked and any(ov.values()):
            probs.append((f"scen:{n}", f"picked points coincide with excluded ones: {ov}"))
        if picked and len(fresh) != len(EARLIER2[n]):
            probs.append((f"scen:{n}", f"{len(fresh)} points picked, {len(EARLIER2[n])} expected"))
        if ctl and not set(ctl) <= set(pts):
            probs.append((f"scen:{n}", f"control points {ctl} missing from the copy"))
    lines.append(f"  total: {tot['points']} points; overlap " + ", ".join(f"{k} {tot[k]}" for k in EXCL) + f"; own {tot['own']}")
    both = sorted(set(info.get("m1_demo", {}).get("points", [])) & set(info.get("m1_stage1", {}).get("points", [])))
    lines.append(f"  shared by m1_demo and m1_stage1 (the neg_lock control): {both}")
    if len(both) < 2:
        probs.append(("scen:shared", f"m1_demo and m1_stage1 share {len(both)} points, 2 needed for the neg_lock control"))
    info["_shared"] = both
    return info, probs, lines


# ---------------------------------------------------------------- the jobs

class Ctx:
    def __init__(self, out: Path, opt: dict):
        self.out, self.opt = out, opt
        for d in ("adf", "adf_play", "adf_ovl", "adf_ctl", "runs", "done", "logs", "ref", "irqpts", "scen", "plant",
                  "plant_store", "negctl", "reg"):
            setattr(self, d, out / d)
        self.env = dict(os.environ, M2_CACHE=str(out / "cache"))
        self.cache = Path(opt["ref_cache"]) if opt.get("ref_cache") else None
        self.unfixed = Path(opt["unfixed_adf"]) if opt.get("unfixed_adf") else None
        # --profile fast: fast builds on model a1200f (the other CPU models too); every run must show the relocation
        self.prof = ["--profile", "fast"] if opt.get("profile") == "fast" else []
        self.models = FAST_MODELS if opt.get("profile") == "fast" else MODELS
        # --rgb: MAME check in RGB mode (M3 S2) against --rgb-pal's reference palette (m3s3c; default tag = the slot's tag's state),
        # on builds with the game's colours (M3 S3: M3_DEBUGPAL=0; pen mode keeps the default 1)
        self.mode = ["--mode", "rgb", "--rgb-pal", opt.get("rgb_pal") or "tag"] if opt.get("rgb") else []
        self.defs = ["--define", "M3_DEBUGPAL=0"] if opt.get("rgb") else []
        # the play jobs (a bot play has no MAME state) then judge in m2check's mode rgbself (m3s3x2 / x3): play_new,
        # play_long, play_ctl and probe_new; play_old (an --unfixed-adf disk, built elsewhere) stays in pen mode
        self.pmode = ["--mode", "rgbself"] if opt.get("rgb") else []
        self._mame_key: str | None = None
        self.play_adf = self.adf_play / "mugsmash-m2.adf"
        self.ctl_adf = self.adf_ctl / "mugsmash-m2.adf"
        self.ctl_store = self.adf / "exact_m1_demo.work/store"       # lacks the pages free play needs

    def mkdirs(self):
        for d in ("adf", "adf_play", "adf_ovl", "adf_ctl", "runs", "done", "logs", "ref", "irqpts", "scen", "plant",
                  "plant_store", "negctl", "reg"):
            (self.out / d).mkdir(parents=True, exist_ok=True)
        (self.reg / "sprtest").mkdir(exist_ok=True)

    def sh(self, log, *cmd) -> int:
        """Run one tool from the repository root with its output in `log`; returns its exit code."""
        with open(log, "wb") as f:
            return subprocess.run([c if c in (PY, "nice") else rel(c) if isinstance(c, Path) else str(c) for c in cmd],
                                  cwd=ROOT, env=self.env, stdout=f, stderr=subprocess.STDOUT).returncode

    def cached(self, kind: str, name: str, keyfile: Path, dest: Path, make) -> int:
        """`make(dir)` into dest, or into the reference cache with dest as a link to it."""
        if self.cache is None:
            return make(dest)
        if self._mame_key is None:
            self._mame_key = files_key(MAME_INPUTS)
        key = hashlib.sha1(f"{sha1(keyfile)}\n{self._mame_key}\n".encode()).hexdigest()
        d = self.cache.resolve() / f"{kind}_{name}_{key[:16]}"
        rc = 0
        if not (d / ".complete").exists():
            shutil.rmtree(d, ignore_errors=True)
            d.parent.mkdir(parents=True, exist_ok=True)
            rc = make(d)
            if rc == 0:
                (d / ".complete").write_text("complete\n")
        else:
            (self.logs / f"{kind}_{name}.log").write_text(f"taken from the reference cache: {d.name}\n")
        if dest.is_symlink():
            dest.unlink()
        elif dest.exists():
            shutil.rmtree(dest)
        dest.symlink_to(d)
        return rc

    def exact(self, run: Path, adf: Path, scen: str, frames: int, end: int, *more) -> int:
        """An exact run at the scenario copy's dump points, then lockstep and m2check."""
        ref = self.ref / scen
        if self.sh(f"{run}.run.log", PY, M2RUN, "run", *self.prof, *more, "--adf", adf, "--frames", frames, "--turbo", "--dump-png",
                   "--gzip", "--dump-vbl", "@" + rel(self.scen / f"{scen}.json"), "--until-vbl", end + 1, "--out", run):
            return 90
        r1 = self.sh(f"{run}.lock.log", PY, M2RUN, "lockstep", "--run", run, "--ref", ref)
        r2 = self.sh(f"{run}.check.log", PY, M2RUN, "m2check", "--run", run, "--ref", ref,
                     "--capture", ref / "capture/capture.vfr.gz", "--mame-banks", "export", *self.mode)
        return r1 * 10 + r2

    def timing(self, name: str, adf: Path, scen: str) -> int:
        frames, w0, w1 = TIMING[scen]
        run, ref = self.runs / name, self.ref / scen
        if self.sh(f"{run}.run.log", PY, M2RUN, "run", *self.prof, "--adf", adf, "--frames", frames, "--turbo", "--frame-log",
                   "--final-dump", "--dump-vbl", f"{w0},{w1}", "--until-vbl", EXACT[scen][0] + 1, "--out", run):
            return 90
        rs = self.sh(f"{run}.speed.log", PY, M2RUN, "speed", "--run", run, "--mame", ref / "ticks.csv")
        rb = self.sh(f"{run}.budget.log", PY, M2RUN, "budget", "--run", run, "--from-vbl", w0, "--to-vbl", w1, "--ref", ref)
        rr = self.sh(f"{run}.rate.log", PY, M2RUN, "rate", "--run", run, "--from-vbl", w0, "--to-vbl", w1)
        rf = self.sh(f"{run}.figures.json", PY, "tools/verify/m2rate.py", run, ref / "ticks.csv", w0, w1)
        return (1 if rr else 0) | (2 if rs else 0) | (4 if rb else 0) | (8 if rf else 0)

    def store_points(self) -> list[int]:
        """Three dump points in the middle of m1_stage1's list, for the store-miss control."""
        pts = [d for d in parse_vbls(json.loads((self.scen / "m1_stage1.json").read_text())["amiga_dumps"]) if d > 3]
        return pts[5:8] if len(pts) >= 8 else pts[-3:]

    def store_run(self) -> int:
        pts, d = self.store_points(), self.plant_store
        if self.sh(d / "run.log", PY, M2RUN, "run", *self.prof, "--adf", d / "exact_m1_stage1_demostore.adf", "--frames", 12000,
                   "--turbo", "--dump-png", "--gzip", "--dump-vbl", ",".join(map(str, pts)), "--until-vbl", pts[-1] + 1,
                   "--out", d / "run"):
            return 90
        ref = self.ref / "m1_stage1"
        return self.sh(d / "check.log", PY, M2RUN, "m2check", "--run", d / "run", "--ref", ref,
                       "--capture", ref / "capture/capture.vfr.gz", "--mame-banks", "export", *self.mode)

    def scen_job(self) -> int:
        o = self.opt
        if o.get("points"):
            for n in SCEN:
                shutil.copyfile(Path(o["points"]) / f"{n}.json", self.scen / f"{n}.json")
        else:
            for n, pts in pick_points(o["seed"]).items():
                write_copy(n, pts, self.scen / f"{n}.json")
        _, probs, lines = check_copies(self.scen, picked=not o.get("points"))
        (self.logs / "points.log").write_text("\n".join(lines + [f"PROBLEM {n}: {w}" for n, w in probs]) + "\n")
        return 1 if probs else 0

    def stages(self) -> list[list[tuple[str, object]]]:
        """The jobs, in batches that run in parallel (name, function returning the exit code)."""
        c, sh = self, self.sh
        st: list[list] = [[("scen", c.scen_job)]]
        b = []
        for n in SCEN:
            b.append((f"irqpts_{n}", lambda n=n: c.cached(
                "irqpts", n, ROOT / "tools/scenarios" / f"{n}.json", c.irqpts / n,
                lambda d: sh(c.logs / f"irqpts_{n}.log", PY, M2RUN, "irqpts", "--scenario", f"tools/scenarios/{n}.json", "--out", d))))
            b.append((f"ref_{n}", lambda n=n: c.cached(
                "ref", n, c.scen / f"{n}.json", c.ref / n,
                lambda d: sh(c.logs / f"ref_{n}.log", PY, M2RUN, "ref", "--scenario", c.scen / f"{n}.json", "--out", d, "--capture"))))
        st.append(b)
        # M4 S2: m2.py --all builds its playable job at M3_DEBUGPAL=0 unless a define names it; pen mode (no --rgb)
        # names the default 1 so that the set's playable ADF equals build_play's (judge: build:adf/mugsmash-m2.adf)
        st.append([("build_all", lambda: sh(c.logs / "build_all.log", PY, M2, *c.prof, *(c.defs or ["--define", "M3_DEBUGPAL=1"]), "--all", c.adf, "--irqpts-dir", c.irqpts, "--verify", "--capture")),
                   ("build_play", lambda: sh(c.logs / "build_play.log", PY, M2, *c.prof, *c.defs, "--verify", "--capture", "--out", c.play_adf))])
        b = [(f"build_ovl_{n}", lambda n=n: sh(c.logs / f"build_ovl_{n}.log", PY, M2, *c.prof, *c.defs, "--scenario", f"tools/scenarios/{n}.json",
                                               "--irqpts", c.irqpts / n / "irqpts.csv", "--define", "R_OVERLAP=1",
                                               "--out", c.adf_ovl / f"time_{n}_ovl.adf")) for n in OVERLAP]
        b.append(("build_ctl", lambda: sh(c.logs / "build_ctl.log", PY, M2, *c.prof, *c.defs, "--store", c.ctl_store, "--out", c.ctl_adf)))
        st.append(b)
        b = [(f"exact_{n}", lambda n=n: c.exact(c.runs / f"exact_{n}", c.adf / f"exact_{n}.adf", n, EXACT[n][1], EXACT[n][0]))
             for n in SCEN]
        b += [(f"time_{n}", lambda n=n: c.timing(f"time_{n}", c.adf / f"time_{n}.adf", n)) for n in SCEN]
        st.append(b)
        b = [(f"time_{n}_ovl", lambda n=n: c.timing(f"time_{n}_ovl", c.adf_ovl / f"time_{n}_ovl.adf", n)) for n in OVERLAP]
        b += [(f"cpu_{m}", lambda m=m: c.exact(c.runs / f"cpu_{m}", c.adf / "exact_m1_stage1.adf", "m1_stage1", 14000,
                                               EXACT["m1_stage1"][0], "--model", m)) for m in c.models]

        def play(name, adf, *more):
            return name, lambda: sh(c.logs / f"{name}.log", PY, "tools/amiga/m2play.py", *c.prof, "--adf", adf, "--out", c.out / name, *(c.pmode if name != "play_old" else []), *more)

        def scan(name, adf, tiles):
            return name, lambda: sh(c.logs / f"play_{name}.log", PY, "tools/verify/m2playx.py", "scan", adf, tiles,
                                    c.out / f"play_{name}.json", PLAY, *c.prof)

        b += [play("play_new", c.play_adf, "--frames", PLAY), play("play_ctl", c.ctl_adf, "--frames", PLAY),
              play("play_long", c.play_adf, "--frames", PLAY_LONG, "--check-every", 50, "--scan-every", 1),
              scan("scan_new", c.play_adf, c.play_adf.with_suffix(".work") / "store/tiles.json"),
              scan("scan_ctl", c.ctl_adf, c.ctl_store / "tiles.json")]
        if c.unfixed:
            b += [play("play_old", c.unfixed, "--frames", PLAY),
                  scan("scan_old", c.unfixed, c.unfixed.with_suffix(".work") / "store/tiles.json")]
        st.append(b)
        b = [("neg_lock", lambda: sh(c.negctl / "lock_wrongref.log", PY, M2RUN, "lockstep", "--run", c.runs / "exact_m1_stage1",
                                     "--ref", c.ref / "m1_demo")),
             ("store_build", lambda: sh(c.plant_store / "build.log", PY, M2, *c.prof, *c.defs, "--scenario", "tools/scenarios/m1_stage1.json",
                                        "--irqpts", c.irqpts / "m1_stage1/irqpts.csv", "--store", c.ctl_store,
                                        "--out", c.plant_store / "exact_m1_stage1_demostore.adf"))]

        def probe() -> int:
            r = probe_range(c)
            if r is None:
                (c.logs / "play_probe_new.log").write_text("play_new and play_long report no game over frame: the probe has no range\n")
                return 97
            return sh(c.logs / "play_probe_new.log", PY, "tools/verify/m2playx.py", "probe", c.play_adf, c.out / "play_probe_new", *r, *c.pmode, *c.prof)

        b.append(("probe_new", probe))
        for s in PLANT_SCEN:
            for k in ("none",) + FAULTS:
                b.append((f"plant_{s}_{k}", lambda s=s, k=k: sh(
                    c.plant / f"{s}_{k}.log", "nice", PY, "tools/verify/m2plant.py", k, c.runs / f"exact_{s}", c.ref / s,
                    c.ref / s / "capture/capture.vfr.gz", c.plant / f"{s}_{k}", *c.mode)))
        st.append(b)
        st.append([("store_run", c.store_run)])
        r = c.reg
        st.append([
            ("reg_m2test_nest1", lambda: sh(r / "m2test_real_nest1.log", PY, "tools/amiga/m2test.py", "run", "--modules", "all=real", "--out", r / "m2test_real_nest1")),
            ("reg_m2test_nest0", lambda: sh(r / "m2test_real_nest0.log", PY, "tools/amiga/m2test.py", "run", "--modules", "all=real", "--nest", 0, "--out", r / "m2test_real_nest0")),
            ("reg_m2test_plant", lambda: sh(r / "m2test_plant.log", PY, "tools/amiga/m2test.py", "run", "--modules", "all=stub", "--painter", "--plant", "--out", r / "m2test_plant")),
            ("reg_m2test_tickend", lambda: sh(r / "m2test_tickend.log", PY, "tools/amiga/m2test.py", "run", "--modules", "all=real", "--suite", "tickend", "--out", r / "m2test_tickend")),
            ("reg_m2test_tickend_ctl", lambda: sh(r / "m2test_tickend_ctl.log", PY, "tools/amiga/m2test.py", "run", "--modules", "all=real", "--suite", "tickend", "--plant", "--out", r / "m2test_tickend_ctl")),
            ("reg_pftest_run", lambda: sh(r / "pftest_run.log", PY, "tools/amiga/pftest.py", "run", "--out", r / "pftest_run")),
            ("reg_pftest_scenes", lambda: sh(r / "pftest_scenes.log", PY, "tools/amiga/pftest.py", "scenes", "--out", r / "pftest_scenes")),
            ("reg_blittest", lambda: sh(r / "blit.log", PY, "tools/amiga/blittest.py", "--groups", "m2", "--out", r / "blit", "--jobs", 4)),
            ("reg_blittest_lists", lambda: sh(r / "blit_lists.log", PY, "tools/amiga/blittest.py", "--groups", "m2", "--lists", "--out", r / "blit_lists", "--jobs", 4))])
        spr = [(f"spr_{i + 1}", lambda a=a: sh(r / "sprtest" / (spr_name(a) + ".log"), PY, "tools/amiga/sprtest.py", "run", *a,
                                              "--out", r / "sprtest" / spr_name(a))) for i, a in enumerate(SPRTEST)]
        st += [spr[:6], spr[6:]]
        return st

    def controls(self) -> set[str]:
        s = {"neg_lock", "store_run", "play_ctl", "scan_ctl", "reg_m2test_tickend_ctl"} | {f"plant_{n}_{k}" for n in PLANT_SCEN for k in FAULTS}
        return s | ({"play_old", "scan_old"} if self.unfixed else set())


def spr_name(args) -> str:
    return " ".join(args).replace(" ", "_").replace(":", "_")


def probe_range(c: Ctx) -> tuple[int, int] | None:
    """The probe's first and last frame: around the game over that play_new reports, or, when the game
    over comes after play_new's last frame, the one play_long reports (the same ADF and inputs over
    18,000 frames; the frame moves with the build's speed). None when neither reports one."""
    for name in ("play_new", "play_long"):
        o = (last_json(c.logs / f"{name}.log") or {}).get("game_over_frame")
        if isinstance(o, int):
            return o + PROBE[0], o + PROBE[1]
    return None


def run_jobs(c: Ctx, retry_failed: bool) -> None:
    status = c.out / "status.txt"
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout  # noqa: E731
    with open(status, "a") as f:
        f.write(f"start {time.strftime('%F %T')} head {git('rev-parse', '--short', 'HEAD').strip()}\n")
    (c.logs / "git_status.txt").write_text(git("status", "--short"))
    (c.logs / "git_head.txt").write_text(git("rev-parse", "HEAD"))
    controls = c.controls()

    def one(name, fn):
        mark = c.done / name
        if mark.exists():
            code = mark.read_text().strip()
            if not retry_failed or (code != "0") == (name in controls):
                return
            mark.unlink()
        try:
            rc = int(fn())
        except Exception:  # noqa: BLE001 - a job that cannot run is a failed job, not the end of the run
            (c.logs / f"{name}.error.txt").write_text(traceback.format_exc())
            rc = 99
        with open(status, "a") as f:
            f.write(f"{name} rc={rc} {time.strftime('%T')}\n")
        mark.write_text(f"{rc}\n")

    for i, batch in enumerate(c.stages()):
        print(f"[m2accept] batch {i + 1}: {batch[0][0]} ... ({len(batch)} jobs) {time.strftime('%T')}", file=sys.stderr, flush=True)
        with ThreadPoolExecutor(max_workers=len(batch)) as ex:
            list(ex.map(lambda nf: one(*nf), batch))
    (c.out / "tree_end.txt").write_text(tree_key() + "\n")
    with open(status, "a") as f:
        f.write(f"end {time.strftime('%F %T')}\n")


# ---------------------------------------------------------------- the judgement

CHECK_KEYS = ("frames", "checked", "renderer_exact", "renderer_mismatching_frames", "not_checkable", "slot_rules",
              "mame_compared", "mame_exact", "mame_mismatching_frames", "store_misses", "pieces_compared", "pieces_equal")


def judge(c: Ctx, summary_only: bool) -> tuple[list[str], dict]:
    o, L = c.opt, []
    fails: list[tuple[str, str]] = []
    n_ok = [0]

    def need(name, cond, why) -> bool:
        if cond:
            n_ok[0] += 1
        else:
            fails.append((name, why))
        return bool(cond)

    def result(name, path):
        j = last_json(path)
        need(name, j is not None, f"{rel(path)}: missing, cut off or not a result")
        return j

    L += ["== tree", "head " + (read(c.logs / "git_head.txt") or "?").strip()]
    gs = read(c.logs / "git_status.txt")
    L.append("git status --short: " + ("?" if gs is None else gs.strip() or "(clean)"))
    t0, t1 = ((read(c.out / f) or "").strip() for f in ("tree.txt", "tree_end.txt"))
    need("tree", t0 and t0 == t1, "src/, tools/ or the ROMs changed while the jobs ran" if t0 and t1 else
         "no key of the tree at the start or at the end of the jobs (OUT/tree.txt, OUT/tree_end.txt)")
    L.append(f"tree key (src/, tools/, ROMs): start {t0[:16] or '?'}, end {t1[:16] or '?'}")

    info, probs, lines = check_copies(c.scen, picked=not o.get("points"))
    L += [""] + lines
    for n, w in probs:
        need(n, False, w)
    npts = {n: info.get(n, {}).get("dumps", -1) for n in SCEN}

    # ---- jobs
    expected = [n for b in c.stages() for n, _ in b]
    controls = c.controls()
    codes: dict[str, int | None] = {}
    for n in expected:
        try:
            codes[n] = int((c.done / n).read_text().strip())
        except (OSError, ValueError):
            codes[n] = None
            need(n, False, "no done marker: the job did not run or did not finish")
    odd = {n: v for n, v in codes.items() if v is not None and ((v == 0) if n in controls else (v != 0))}
    for n, v in odd.items():
        need(n, False, "a control that passed (exit code 0)" if n in controls else f"exit code {v}")
    for n, v in codes.items():
        if v is not None and n not in odd:
            n_ok[0] += 1
    done = {n: v for n, v in codes.items() if v is not None}
    L += ["", "== jobs (exit codes; the controls must fail)",
          f"{len(done)} jobs finished; unexpected exit codes: { {n: str(v) for n, v in odd.items()} if odd else 'none'}",
          f"without a done marker: {[n for n in expected if codes[n] is None] or 'none'}",
          f"controls: { {n: str(codes.get(n)) for n in sorted(controls)} }",
          f"not planted (must be 0): { {f'plant_{s}_none': str(codes.get(f'plant_{s}_none')) for s in sorted(PLANT_SCEN)} }"]

    # ---- builds
    arts = [f"adf/{k}_{n}.adf" for k in ("exact", "time") for n in SCEN] + ["adf/mugsmash-m2.adf", "adf_play/mugsmash-m2.adf",
            "adf_ctl/mugsmash-m2.adf"] + [f"adf_ovl/time_{n}_ovl.adf" for n in OVERLAP] + [f"irqpts/{n}/irqpts.csv" for n in SCEN]
    rec = (json.loads(read(c.out / "hashes.json") or "{}") if summary_only else {})
    for a in arts:
        if (c.out / a).exists():
            rec[a] = sha1(c.out / a)
    if not summary_only:
        (c.out / "hashes.json").write_text(json.dumps(rec, indent=1) + "\n")
    for a in arts:
        need(f"build:{a}", rec.get(a), "not built (no file and no recorded SHA-1)")
    L += ["", "== builds (SHA-1; comparisons only where an option asks for them)"]
    ps = rec.get("adf_play/mugsmash-m2.adf")
    line = f"playable {ps}"
    if o.get("expect_playable"):
        eq = need("expect-playable", ps == o["expect_playable"], f"the playable ADF is {ps}, expected {o['expect_playable']}")
        line += f" expected {o['expect_playable']} {'EQUAL' if eq else 'DIFFERENT'}"
    if c.prof:      # the fast profile: --all's playable job and build_play both build the m2p content
        eq = need("build:adf/mugsmash-m2.adf", ps is not None and rec.get("adf/mugsmash-m2.adf") == ps,
                  "the set's playable ADF differs from the single build's")
        L.append(line + f" | the set's mugsmash-m2.adf {'EQUAL' if eq else 'DIFFERENT'}")
    else:           # deferred 189 (session 38): on the chip profile build_play builds the s1 content (m2.py's default
                    # since cbb01c7, M5 Q5) and --all's playable job the m2p content: different builds, not compared
        L.append(line + " | the set's mugsmash-m2.adf not compared (chip profile: build_play = s1, --all = m2p)")
    need("build_ctl", rec.get("adf_ctl/mugsmash-m2.adf") != ps, "the control ADF equals the playable ADF")
    mine = sum(1 for a in arts if a.startswith("adf/") and rec.get(a))
    if o.get("baseline_adfs"):
        base = sorted(Path(o["baseline_adfs"]).glob("*.adf"))
        n_eq = 0
        for p in base:
            eq = rec.get(f"adf/{p.name}") == sha1(p)
            n_eq += eq
            if not need(f"baseline:adf/{p.name}", eq, f"differs from {rel(p)}"):
                L.append(f"  DIFFERENT {p.name} {rec.get(f'adf/{p.name}')} {sha1(p)}")
        need("baseline-adfs", base, f"no *.adf in {o['baseline_adfs']}")
        L.append(f"set: {n_eq} of {len(base)} ADFs equal to {rel(o['baseline_adfs'])}; mine has {mine} ADFs")
    else:
        L.append(f"set: mine has {mine} ADFs")
    ovl = Path(o["baseline_ovl"]) if o.get("baseline_ovl") else (
        Path(o["baseline_adfs"]).parent / "ovl" if o.get("baseline_adfs") else None)
    for n in sorted(OVERLAP):
        a = f"time_{n}_ovl.adf"
        if ovl is not None and (o.get("baseline_ovl") or ovl.is_dir()):
            eq = need(f"baseline:adf_ovl/{a}", rec.get(f"adf_ovl/{a}") == sha1(ovl / a), f"differs from {rel(ovl / a)}")
            L.append(f"  overlap {a} {'EQUAL' if eq else 'DIFFERENT'}")
        else:
            L.append(f"  overlap {a} {rec.get(f'adf_ovl/{a}')}")
    for n in SCEN:
        mine_h = rec.get(f"irqpts/{n}/irqpts.csv")
        if o.get("baseline_irqpts"):
            old = next((Path(d) / n / "irqpts.csv" for d in o["baseline_irqpts"] if (Path(d) / n / "irqpts.csv").exists()), None)
            eq = need(f"baseline:irqpts/{n}", old is not None and mine_h == sha1(old), "differs from the baseline or no baseline file")
            L.append(f"  irqpts {n} {'EQUAL' if eq else 'DIFFERENT/missing'}")
        else:
            L.append(f"  irqpts {n} {mine_h}")
    bj = result("build_play", c.logs / "build_play.log") or {}
    need("build_play", bj.get("store_verify") == "PASS", f"store_verify is {bj.get('store_verify')!r}")
    L.append("playable build report: store_verify " + json.dumps(bj.get("store_verify"))[:300])

    # ---- lockstep and m2check of the exact runs
    runs = [(f"cpu_{m}", "m1_stage1") for m in c.models] + [(f"exact_{n}", n) for n in sorted(SCEN)]
    L += ["", "== lockstep with MAME at the dump points (last line of each lock.log)"]
    tc = te = 0
    for name, s in runs:
        j = result(name, c.runs / f"{name}.lock.log") or {}
        if j:
            need(name, j.get("compared") == npts[s], f"lockstep compared {j.get('compared')} dumps, {npts[s]} requested")
            need(name, j.get("equal") == j.get("compared") and j.get("first_differing_vbl") is None,
                 f"lockstep: {j.get('equal')} of {j.get('compared')} dumps equal, first differing vbl {j.get('first_differing_vbl')}")
        tc += j.get("compared") or 0
        te += j.get("equal") or 0
        L.append(f"  {name} {json.dumps(j)}")
    L.append(f"total: {te} of {tc} dumps equal")

    def check_rules(name, j, frames):
        v = j.get("verdict") if isinstance(j.get("verdict"), dict) else {}
        exc = (v.get("excused") or {}).get("no_slot_before_first_commit") or []
        want = frames - len(exc)
        need(name, j.get("frames") == frames, f"m2check saw {j.get('frames')} frames, {frames} requested")
        need(name, set(exc) <= {0, 1, 2, 3}, f"m2check excused frames beyond vbl 3: {exc}")
        need(name, want > 0 and j.get("checked") == want, f"m2check checked {j.get('checked')} frames, {want} expected")
        need(name, j.get("renderer_exact") == j.get("checked") and not j.get("renderer_mismatching_frames"),
             f"pen-exact {j.get('renderer_exact')} of {j.get('checked')}; not exact: {j.get('renderer_mismatching_frames')}")
        need(name, j.get("mame_compared") == j.get("checked"), f"MAME compared {j.get('mame_compared')} of {j.get('checked')} checked frames")
        need(name, j.get("mame_exact") == j.get("mame_compared") and not j.get("mame_mismatching_frames"),
             f"MAME-exact {j.get('mame_exact')} of {j.get('mame_compared')}; not exact: {j.get('mame_mismatching_frames')}")
        need(name, j.get("store_misses") == 0, f"store_misses {j.get('store_misses')}")
        need(name, v.get("pass") is True, f"m2check verdict: {v.get('failure_count')}")

    L += ["", "== m2check (pen-exact = renderer_exact of checked; MAME-exact = mame_exact of mame_compared; store_misses)"]
    tot = dict(checked=0, renderer_exact=0, mame_compared=0, mame_exact=0, store_misses=0, frames=0)
    checks = {}
    for name, s in runs:
        j = result(name, c.runs / f"{name}.check.log") or {}
        if j:
            check_rules(name, j, npts[s])
        checks[name] = j
        for k in tot:
            tot[k] += j.get(k) or 0
        L.append(f"  {name} {json.dumps({k: j.get(k) for k in CHECK_KEYS})}")
    L.append("total: " + json.dumps(tot))

    # ---- negative controls
    L += ["", "== negative controls"]
    j = result("neg_lock", c.negctl / "lock_wrongref.log") or {}
    text = read(c.negctl / "lock_wrongref.log") or ""
    shared = info.get("_shared", [])
    diff = [v for v in shared if any(ln.split(":")[0].split() == ["vbl", str(v)] and "DIFF" in ln for ln in text.splitlines())]
    if j:
        need("neg_lock", codes.get("neg_lock") == 1 and (j.get("compared") or 0) >= 4 + len(shared) and (j.get("equal") or 0) < j["compared"],
             f"exit code {codes.get('neg_lock')}, {j.get('equal')} of {j.get('compared')} equal: the wrong reference must differ")
        need("neg_lock", len(shared) >= 2 and diff == shared, f"the shared points {shared} must all differ; differing: {diff}")
    L.append("lockstep, m1_stage1 run against the m1_demo reference: " + json.dumps(j))
    L += ["    " + ln for ln in tail(c.negctl / "lock_wrongref.log", 4, 220)]
    need("store_build", (c.plant_store / "build.log").exists(), "no build log")
    j = result("store_run", c.plant_store / "check.log") or {}
    if j:
        need("store_run", codes.get("store_run") == 1 and j.get("frames") == 3 and (j.get("store_misses") or 0) > 0,
             f"exit code {codes.get('store_run')}, frames {j.get('frames')}, store_misses {j.get('store_misses')}: the store fault must show")
    L.append("store fault (m1_stage1 with the m1_demo store): build " + str(tail(c.plant_store / "build.log", 1, 160)))
    L.append("   check: " + json.dumps({k: j.get(k) for k in CHECK_KEYS}))
    L.append("planted faults in the MAME check (exit code, mame_exact / mame_compared):")
    for s in PLANT_SCEN:
        row = []
        base = checks.get(f"exact_{s}", {}).get("mame_compared")
        for k in ("none",) + FAULTS:
            name = f"plant_{s}_{k}"
            j = result(name, c.plant / f"{s}_{k}.log") or {}
            me, mc = j.get("mame_exact"), j.get("mame_compared")
            try:  # rows the plant made un-judgeable (no palette state fits the planted vref): failures, not compared
                nr = sum(1 for r in json.load(open(c.plant / f"{s}_{k}" / "m2check.json"))["rows"] if r.get("status") == "no-ref")
            except (OSError, ValueError, KeyError):
                nr = 0
            if j and k == "none":
                need(name, codes.get(name) == 0 and mc and mc == base and me == mc,
                     f"exit code {codes.get(name)}, MAME-exact {me} of {mc} (the exact run compared {base}): must pass unplanted")
            elif j:
                need(name, codes.get(name) == 1 and mc and mc + nr == base and me is not None and me < mc,
                     f"exit code {codes.get(name)}, MAME-exact {me} of {mc} + {nr} no-ref (the exact run compared {base}): the planted fault was not caught")
            row.append(f"{k} rc={codes.get(name)} {me}/{mc}")
        L.append(f"    {s}: " + "; ".join(row))

    # ---- playable ADF
    L += ["", "== playable ADF (m2play.py; tile scan and every-frame probe of m2playx.py; ctl = the build with the m1_demo store)"]
    plays = ["play_new", "play_ctl", "play_long"] + (["play_old"] if c.unfixed else [])
    for name in plays:
        j = result(name, c.logs / f"{name}.log") or {}
        j.pop("hud_tiles_seen_list", None)
        missing = (j.get("frames_with_missing_tiles") or 0) + (j.get("decmiss_final") or 0)
        if j and name in controls:
            need(name, codes.get(name) == 1 and j.get("verdict") == "FAIL" and j.get("hal_frame") is not None and missing > 0,
                 f"exit code {codes.get(name)}, verdict {j.get('verdict')}, missing tiles {missing}: the control must fail by missing tiles")
        elif j:
            need(name, j.get("verdict") == "PASS" and j.get("game_started_frame") is not None and (j.get("exact") or 0) > 0
                 and (j.get("scanned_frames") or 0) > 0 and missing == 0,
                 f"verdict {j.get('verdict')}: {j.get('failures')}; started {j.get('game_started_frame')}, exact {j.get('exact')}, scanned {j.get('scanned_frames')}")
        L.append(f"  {name} rc {codes.get(name)} {json.dumps(j)[:900]}")
    for name in ["scan_new", "scan_ctl"] + (["scan_old"] if c.unfixed else []):
        j = result(name, c.out / f"play_{name}.json") or {}
        if j and name in controls:
            need(name, codes.get(name) == 1 and (j.get("frames_with_missing_tiles") or 0) > 0,
                 f"exit code {codes.get(name)}, {j.get('frames_with_missing_tiles')} frames with missing tiles: the control must show some")
        elif j:
            need(name, (j.get("frames_scanned") or 0) > 0 and j.get("frames_with_missing_tiles") == 0 and j.get("started") is not None,
                 f"scanned {j.get('frames_scanned')}, with missing tiles {j.get('frames_with_missing_tiles')}, started {j.get('started')}")
        if "missing_tiles" in j and len(j["missing_tiles"]) > 12:
            j["missing_tiles"] = f"{len(j['missing_tiles'])} tiles"
        L.append(f"  play_{name} {json.dumps(j)}")
    rng = probe_range(c)
    try:
        if rng is None:
            raise ValueError("play_new and play_long report no game over frame")
        rows = json.loads((c.out / "play_probe_new/rows.json").read_text())
        ahead = [r.get("frame") for r in rows if r.get("best") == "block-ahead"]   # rgbself: not checkable, apart
        badr = [r for r in rows if r.get("best") not in ("exact", "block-ahead")]
        if ahead:
            L.append(f"  probe_new: {len(ahead)} frames not checkable (block ahead), not counted exact: {ahead[:20]}")
        cur = [r for r in rows if r.get("cur") == "exact"]
        st = (last_json(c.logs / "play_probe_new.log") or {}).get("started")
        pst = (last_json(c.logs / "play_new.log") or {}).get("game_started_frame")
        need("probe_new", st is not None and st == pst, f"the probe's game started at frame {st}, play_new's at {pst}: not the same game")
        need("probe_new", len(rows) == rng[1] - rng[0] + 1 and rows[0].get("frame") == rng[0] and rows[-1].get("frame") == rng[1]
             and not badr, f"frames {rows[0].get('frame')}-{rows[-1].get('frame')} probed ({len(rows)}), {rng[0]}-{rng[1]} wanted "
             f"(the play's game over {rng[0] - PROBE[0]}), {len(badr)} not exact")
        L.append(f"  play_probe_new: frames {rows[0].get('frame')}-{rows[-1].get('frame')} (the play's game over {rng[0] - PROBE[0]}, "
                 f"game start {st}), {len(rows)} probed, "
                 f"{len(rows) - len(badr)} exact (rule best), {len(cur)} exact (rule cur); not exact: {badr[:5]}")
    except (OSError, ValueError, IndexError, AttributeError) as e:
        need("probe_new", False, f"play_probe_new/rows.json missing or not readable ({e})")
        L.append(f"  play_probe_new missing {e} {tail(c.logs / 'play_probe_new.log', 2)}")

    # ---- timing runs
    L += ["", "== timing runs (judged by their own checks; figures of tools/verify/m2rate.py in the run's window)"]
    timing = {}
    for name in sorted([f"time_{n}" for n in SCEN] + [f"time_{n}_ovl" for n in OVERLAP]):
        j = result(name, c.runs / f"{name}.figures.json") or {}
        s = j.get("S") or {}
        if j:
            need(name, not j.get("error") and (j.get("renders_window") or 0) > 0 and (s.get("n") or 0) > 0 and (j.get("rate_hz") or 0) > 0,
                 f"no figures: {j.get('error') or 'empty window'}")
        timing[name] = {"renders_per_s": j.get("rate_hz"), "fe_mean": j.get("fe_mean"), "S_median": s.get("median")}
        L.append(f"  {name}: renders/s {j.get('rate_hz')}, RL_FECCK mean {j.get('fe_mean')}, S {s.get('median')} | figures {json.dumps(j)[:260]}")

    # ---- regressions
    L += ["", "== regressions (last lines)"]
    for job, stem in sorted(REG.items(), key=lambda kv: kv[1]):
        last = tail(c.reg / f"{stem}.log", 1, 200)[0]
        need(job, "PASS" in last and "FAIL" not in last, f"last line: {last[:120]}")
        L.append(f"  {stem}.log rc {codes.get(job)} | {last}")
    last = tail(c.reg / "m2test_tickend_ctl.log", 1, 200)[0]
    need("reg_m2test_tickend_ctl", codes.get("reg_m2test_tickend_ctl") == 1 and last.startswith("FAIL")
         and "snapshot check failed" in last and "crash" not in last and "not finished" not in last,
         f"rc {codes.get('reg_m2test_tickend_ctl')}, last line: {last[:120]}: the control must fail by the snapshot check")
    L.append(f"  m2test_tickend_ctl.log rc {codes.get('reg_m2test_tickend_ctl')} (control) | {last}")
    for i, a in sorted(enumerate(SPRTEST), key=lambda ia: spr_name(ia[1])):
        v = [ln for ln in (read(c.reg / "sprtest" / (spr_name(a) + ".log")) or "").splitlines()
             if ln.startswith("[sprtest") and ("PASS" in ln or "FAIL" in ln)]
        need(f"spr_{i + 1}", v and v[-1].rstrip().endswith("PASS"), f"sprtest {spr_name(a)}: " + (v[-1][:120] if v else "no verdict line"))
        L.append(f"  sprtest {spr_name(a)} | " + (v[-1][:200] if v else "NO VERDICT"))

    # ---- result
    by_name: dict[str, list[str]] = {}
    for n, w in fails:
        by_name.setdefault(n, []).append(w)
    L += ["", "== result"]
    if by_name:
        L.append(f"FAIL: {len(by_name)} items ({n_ok[0]} conditions hold)")
        L += [f"  FAIL {n}: " + "; ".join(w) for n, w in by_name.items()]
    else:
        L.append(f"PASS: every check passes and every control fails ({len(expected)} jobs, {len(controls)} controls, {n_ok[0]} conditions)")
    res = {"pass": not by_name, "failures": by_name, "jobs": len(expected), "controls": sorted(controls), "conditions_ok": n_ok[0],
           "lockstep": {"equal": te, "compared": tc}, "m2check": tot, "timing": timing, "playable_sha1": ps,
           "points": {n: info[n] for n in SCEN if n in info}, "options": o}
    return L, res


# ---------------------------------------------------------------- command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="output directory (under build/); an existing one is resumed")
    ap.add_argument("--profile", default="chip", choices=("chip", "fast"), help="fast: the same jobs with m2.py --profile fast "
                    "builds on model a1200f (CPU models as listed, the 040/060 ones with data-cache emulation); a run whose status shows "
                    "no relocation fails")
    ap.add_argument("--rgb", action="store_true", help="the MAME check in RGB mode (m2run.py m2check --mode rgb, m2plant): for M3_DEBUGPAL=0 builds (M3 S3 on); default (bank, pen)")
    ap.add_argument("--rgb-pal", default="tag", choices=("tag", "v", "next"), help="--rgb: the reference palette (m2run.py m2check --rgb-pal): tag = the palette RAM state of each slot's tag (the port's colours, default); forced controls: v = state Vref's, next = state Vref + 1's (MAME's own picture)")
    ap.add_argument("--points", help="directory of scenario copies to use as they are")
    ap.add_argument("--seed", type=int, help="pick fresh dump points with this seed (default 1)")
    ap.add_argument("--points-only", action="store_true", help="write and check OUT/scen, run nothing")
    ap.add_argument("--summary-only", action="store_true", help="judge an existing OUT again (options as stored there)")
    ap.add_argument("--retry-failed", action="store_true", help="run the jobs with an unexpected exit code again")
    ap.add_argument("--ref-cache", help="directory that keeps MAME interrupt points and references between runs")
    ap.add_argument("--expect-playable", metavar="SHA1")
    ap.add_argument("--baseline-adfs", metavar="DIR")
    ap.add_argument("--baseline-ovl", metavar="DIR")
    ap.add_argument("--baseline-irqpts", metavar="DIR", action="append")
    ap.add_argument("--unfixed-adf", metavar="FILE", help="also run the playable controls on this ADF (it must fail them)")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    stored = json.loads(read(out / "options.json") or "{}")
    if a.points and a.seed is not None:
        ap.error("--points and --seed exclude each other")
    if a.summary_only:
        if not stored:
            ap.error(f"{a.out} holds no run (no options.json)")
        opt = stored
    else:
        full = lambda v: str(Path(v).resolve()) if v else None  # noqa: E731
        opt = {"points": full(a.points), "seed": None if a.points else (a.seed or 1), "ref_cache": full(a.ref_cache),
               "expect_playable": a.expect_playable, "baseline_adfs": full(a.baseline_adfs),
               "baseline_ovl": full(a.baseline_ovl), "baseline_irqpts": [full(d) for d in a.baseline_irqpts or []] or None,
               "unfixed_adf": full(a.unfixed_adf), "profile": a.profile, "rgb": a.rgb, "rgb_pal": a.rgb_pal}
        if stored and any(stored.get(k) != opt[k] for k in ("points", "seed")) or (stored and (stored.get("profile", "chip"), stored.get("rgb", False), stored.get("rgb_pal", "v")) != (opt["profile"], opt["rgb"], opt["rgb_pal"])):
            ap.error(f"{a.out} holds a run with other dump points; use another --out")
    c = Ctx(out, opt)
    if a.points_only:
        c.scen.mkdir(parents=True, exist_ok=True)
        c.logs.mkdir(exist_ok=True)
        rc = c.scen_job()
        print(read(c.logs / "points.log"), end="")
        return rc
    if not a.summary_only:
        key, old = tree_key(), (read(out / "tree.txt") or "").strip()
        if old != key and any((out / "done").glob("*")):
            ap.error(f"{a.out} holds jobs run on another tree (src/, tools/ or the ROMs differ, or no key); use another --out")
        c.mkdirs()
        (out / "options.json").write_text(json.dumps(opt, indent=1) + "\n")
        (out / "tree.txt").write_text(key + "\n")
        run_jobs(c, a.retry_failed)
    lines, res = judge(c, a.summary_only)
    text = "\n".join(lines) + "\n"
    (out / "summary.txt").write_text(text)
    (out / "result.json").write_text(json.dumps(res, indent=1) + "\n")
    sys.stdout.write(text)
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    if VENV.exists() and sys.prefix == sys.base_prefix and not os.environ.get("M2ACCEPT_REEXEC"):
        os.environ["M2ACCEPT_REEXEC"] = "1"             # the tools need the project's Python environment
        os.execv(str(VENV), [str(VENV), *sys.argv])
    sys.exit(main())
