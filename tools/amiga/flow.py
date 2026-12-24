#!/usr/bin/env python3
"""M4 S5 acceptance (docs/m4-design.md section 15, S5): the flow of the playable build, attract -> the menu -> the join
screen -> a game -> the continue countdown -> the name entry -> attract, judged on the emulated A1200.

  tools/.venv/bin/python tools/amiga/flow.py [--models a1200,a1200f1] [--out build/flow] [--reuse] [--jobs 10]

Each scenario is one m2play.py run (its renderer self-check, rgbself on an M3_DEBUGPAL=0 build, and its store-miss
scan; m2play's own "the game never started" is not a failure here) with a per-frame log of the flow's state words
(OUT/MODEL/SCEN/w.tsv): FL_ST $180040, FL_MS $180042 (the HAL's settings block), the players byte (m2play.game_peek),
ST_VBL / ST_TICKS ($1FF008 / $1FF00C) and, on the chip build only, the work-RAM words $1A8, $1B0, $588, $1A4, $1714.
The fast profile's work RAM is moved into fast RAM (build/perf/m4b/s3d2_note.md 4): those words are not read there
and the checkpoints that need them are not judged on it. Builds: build/perf/m4b/scen/play/chip.adf (a1200) and
fast.adf (a1200f1), N = 3 credits. Frames move whenever the HAL changes (s5d2_note), so the checks judge the ORDER of
the states and the LENGTHS of windows, anchored at the presses and at the states themselves, not fixed frames.
Scenario anchors besides m2play's frame / hal / start: "demo" (the first frame with $1B0 = $E, the attract demo) and
"out" (the first frame with $588 = 4 after the game's start: player 1 out, the continue countdown).
The late ticks at the menu's two scene builds (it opens; it closes into the join screen) are counted, with no limit
(m4r 5): over the 300 frames after the build, each gap between two ST_TICKS changes longer than the window's
median gap counts (gap - median) late ticks (frames); the tick count and the longest gap are printed.
Prints per model "flow MODEL: N checkpoints, X failed", then "flow: ok" or "flow: FAIL"."""
import argparse
import ctypes as C
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "tools/.venv/bin/python"
ADF = {"a1200": ROOT / "build/perf/m4b/scen/play/chip.adf", "a1200f1": ROOT / "build/perf/m4b/scen/play/fast.adf",
       "a1200f": ROOT / "build/perf/m4b/scen/play/fast.adf", "a1200_060": ROOT / "build/perf/m4b/scen/play/fast.adf"}   # S13: the closing suite's models
PROF = {"a1200": "chip", "a1200f1": "fast", "a1200f": "fast", "a1200_060": "fast"}
N = 3

def fire(at, f0, n=6, port=0, press=("b",)):
    return {"at": at, "from": f0, "frames": n, "port": port, "press": list(press)}


def key(at, f0, k, n=6):
    return {"at": at, "from": f0, "frames": n, "key": k}


JOIN = [fire("frame", 1800), key("frame", 1900, 13)]          # leave attract; Return: START GAME (s5c t1)
# name: (builtin script, events, frames, check-every, chip only)
SCEN = {
    "full": (True, [], 18500, 100, False),
    "d100": (False, [fire("demo", 100)], 5200, 25, True),
    "d1000": (False, [fire("demo", 1000)], 5200, 25, True),
    "p1": (False, JOIN + [fire("frame", 2000)], 3000, 25, False),
    "both": (False, JOIN + [fire("frame", 2000), key("frame", 2050, 9)], 3000, 25, False),
    "p2": (False, JOIN + [key("frame", 2000, 9)], 3000, 25, False),
    "none": (False, list(JOIN), 4500, 25, False),
    "cont": (True, [fire("out", 100)], 12900, 100, True),
    "tap": (True, [fire("out", 100, press=("right",)), fire("out", 200, press=("left",)),
                   fire("out", 300, press=("right",))], 12800, 100, True),
}
FAST_FRAMES = {"full": 5000}


def child(model, scen, out):
    """One scenario: m2play.main under the frame logger and the extra anchors."""
    sys.path.insert(0, str(ROOT / "tools/amiga"))
    import emu
    import m2play
    builtin, events, frames, every, _ = SCEN[scen]
    frames = FAST_FRAMES.get(scen, frames) if model != "a1200" else frames
    chip = model == "a1200"
    anch, st, pr = {"demo": None, "out": None}, {"f": 0, "rows": []}, set()
    orig_run, orig_init, orig_rel = emu.Emu.run, m2play.Inputs.__init__, m2play.Inputs._rel
    orig_call, orig_keys = m2play.Inputs.__call__, m2play.Inputs.keys_now

    def run(self, n=1):
        r = orig_run(self, n)
        st["f"] += n
        f = st["f"] - 1
        self.lib.retro_get_memory_data.restype = C.c_void_p
        b = self.lib.retro_get_memory_data(2)
        if not b:
            return r
        ram = C.string_at(b, 0x200000)
        w = (lambda a: int.from_bytes(ram[0x1C0000 + a:0x1C0002 + a], "big")) if chip else (lambda a: -1)
        row = [f, ram[0x180040], ram[0x180042], m2play.game_peek(ram)[0], w(0x1A8), w(0x1B0), w(0x588), w(0x1A4),
               w(0x1714), int.from_bytes(ram[0x1FF008:0x1FF00C], "big"), int.from_bytes(ram[0x1FF00C:0x1FF010], "big"),
               int(f in pr)]
        st["rows"].append(row)
        if anch["demo"] is None and row[5] == 0xE:
            anch["demo"] = f
        if anch["out"] is None and row[1] == 3 and row[6] == 4:
            anch["out"] = f
        return r

    def init(self, builtin_, spec):
        spec = dict(spec or {})
        ev = spec.get("events", [])
        spec["events"] = [e for e in ev if e.get("at", "hal") not in anch]
        orig_init(self, builtin_, spec)
        for e in ev:
            if e.get("at") in anch:
                f0, f1 = int(e["from"]), int(e["from"]) + int(e.get("frames", 1))
                if "key" in e:
                    self.keys.append([e["at"], f0, f1, m2play.key_code(e["key"])])
                else:
                    ids = [m2play.PAD_IDS[p] for p in e["press"]]
                    self.pads.append([e["at"], f0, f1, int(e.get("port", 0)), sum(1 << i for i in ids)])

    def rel(self, at, frame):
        if at in anch:
            return None if anch[at] is None else frame - anch[at]
        return orig_rel(self, at, frame)

    def call(self, frame, port, device, index, ident):
        v = orig_call(self, frame, port, device, index, ident)
        if v:
            pr.add(frame)
        return v

    def keys(self, frame):
        k = orig_keys(self, frame)
        if k:
            pr.add(frame)
        return k

    emu.Emu.run, m2play.Inputs.__init__, m2play.Inputs._rel = run, init, rel
    m2play.Inputs.__call__, m2play.Inputs.keys_now = call, keys
    out.mkdir(parents=True, exist_ok=True)
    sp = out / "script.json"
    sp.write_text(json.dumps({"builtin": builtin, "events": events}) + "\n")
    orig_finish = emu._finish

    def finish(*args):              # m2play ends through emu._finish (which does not return): write the log first
        (out / "w.tsv").write_text("".join("\t".join(map(str, r)) + "\n" for r in st["rows"]))
        (out / "anchors.json").write_text(json.dumps(anch) + "\n")
        return orig_finish(*args)
    emu._finish = finish
    return m2play.main(["--adf", str(ADF[model]), "--profile", PROF[model], "--model", model, "--frames", str(frames),
                        "--check-every", str(every), "--script", str(sp), "--out", str(out / "mp")])


# w.tsv columns
FR, FL, MS, PL, W1A8, W1B0, W588, W1A4, W1714, VBL, TICKS, PRESS = range(12)


class Judge:
    def __init__(self, model):
        self.model, self.res = model, []

    def ck(self, name, ok, why=""):
        self.res.append((name, ok, why))
        print(f"  {'ok  ' if ok else 'FAIL'} {self.model} {name}" + (f": {why}" if why else ""))


def first(rows, f0, cond, f1=None):
    for r in rows:
        if r[FR] >= f0 and (f1 is None or r[FR] < f1) and cond(r):
            return r
    return None


def press_after(rows, f0, cond=lambda r: True):
    return first(rows, f0, lambda r: r[PRESS] and cond(r))


def load(d):
    rows = [[int(x) for x in ln.split("\t")] for ln in (d / "w.tsv").read_text().split("\n") if ln]
    s = json.loads((d / "mp/summary.json").read_text())
    return rows, s


def picture(j, scen, s):
    f = [x for x in s["failures"] if x != "the game never started"]
    j.ck(f"{scen}: pictures and stores", not f, "; ".join(f) or
         f"{s['exact']} exact of {s['checks']} checks, {s['pre_start']}, misses 0, decmiss {s['decmiss_final']}")


def late(rows, t, n=300):
    by = {r[FR]: r for r in rows}
    if t - n not in by or t + n not in by:
        return None
    tk = [by[f][TICKS] for f in range(t, t + n + 1)]
    ch = [i for i in range(1, len(tk)) if tk[i] != tk[i - 1]]
    gap = max((b - a for a, b in zip(ch, ch[1:])), default=None)
    gs = sorted(b - a for a, b in zip(ch, ch[1:]))
    med = gs[len(gs) // 2] if gs else 0
    late = sum(g - med for g in gs if g > med)
    return f"{late} late ticks (ticks {tk[-1] - tk[0]} in {n} frames, usual gap {med}, longest gap {gap} frames)"


def attract_exit(j, rows, tag, f0=0):
    fl = {r[FR]: r[FL] for r in rows}         # the HAL may act in the press's own frame: FL_ST of the frame before
    p = press_after(rows, f0, lambda r: fl.get(r[FR] - 1) == 0)
    m = p and first(rows, p[FR], lambda r: r[FL] == 1)
    # s8f3: a press in the demo ($1B0 = $E) leaves only at its loop top: its inner loop ($01DF12, steps until $17B8
    # := $32 runs out) has no credit test (READ), so up to 50 steps (one body each since the demo hook) plus slack
    lim = 55 if p and p[W1B0] == 0xE else 10
    j.ck(f"{tag}: attract left by a press", bool(m and m[FR] - p[FR] <= lim),
         f"press f{p and p[FR]} ($1B0 {('%#x' % p[W1B0]) if p else None}, limit {lim}), menu f{m and m[FR]}"
         + (f", $1A4 {m[W1A4]}" if m and m[W1A4] >= 0 else ""))
    return p, m


def join_start(j, rows, tag, f0):
    """The menu's START GAME -> the join screen (FL_MS 4) [-> the hold (FL_MS 6)] -> the game (FL_ST 3) or the menu: (join, end row)."""
    js = first(rows, f0, lambda r: r[MS] == 4)
    end = js and first(rows, js[FR], lambda r: r[MS] not in (4, 6))   # s10i2: FL_MS 6 = the start's hold (50 vblanks)
    g = end and first(rows, end[FR], lambda r: r[FL] == 3, end[FR] + 30)
    j.ck(f"{tag}: START GAME -> the join screen", js is not None, f"f{js and js[FR]}")
    return js, (g or end)


def judge(model, out, only=None):
    j, chip, info = Judge(model), model == "a1200", {}
    print(f"flow {model}:")
    R = {}
    for scen, (_, _, _, _, chip_only) in SCEN.items():
        if (chip_only and not chip) or (only and scen not in only):
            continue
        d = out / model / scen
        try:
            R[scen] = load(d)
        except (OSError, ValueError, KeyError) as e:
            j.ck(f"{scen}: run", False, f"no output ({e})")
    if all(r[FL] == 0 for rows, _ in R.values() for r in rows):
        j.ck("FL_ST readable", False, "FL_ST never left 0: the flow state is not where this harness reads it")
        return j, info
    for scen, (rows, s) in R.items():
        picture(j, scen, s)
    jl = {}
    for scen, want in (("p1", (1, N - 1)), ("both", (3, N - 2)), ("p2", (2, N - 1)), ("none", None)):
        if scen not in R:
            continue
        rows = R[scen][0]
        p, m = attract_exit(j, rows, scen)
        js, end = join_start(j, rows, scen, m[FR] if m else 0)
        if not (js and end):
            j.ck(f"{scen}: the join screen ends", False, "no end")
            continue
        jl[scen] = end[FR] - js[FR]
        if want is None:
            j.ck("none: nobody joined -> the menu", end[FL] == 1,
                 f"join f{js[FR]}-f{end[FR]} ({jl[scen]} frames), FL {end[FL]} MS {end[MS]}")
            a = first(rows, end[FR], lambda r: r[FL] == 0)
            j.ck("none: an idle menu -> attract within 30 s", bool(a and 1400 <= a[FR] - end[FR] <= 1550),
                 f"menu f{end[FR]}, attract f{a and a[FR]} ({a and a[FR] - end[FR]} frames)")
            continue
        g = first(rows, end[FR] + 5, lambda r: True)
        ok = end[FL] == 3 and g and g[PL] == want[0] and (not chip or g[W1A4] == want[1])
        j.ck(f"{scen}: start, players {want[0]}" + (f", $1A4 {want[1]}" if chip else ""), bool(ok),
             f"join f{js[FR]}, game f{end[FR]} ({jl[scen]} frames), players {g and g[PL]}"
             + (f", $1A4 {g and g[W1A4]}" if chip else ""))
    if "full" in R:
        rows = R["full"][0]
        p, m = attract_exit(j, rows, "full")
        if m:
            info[f"late ticks, menu opens f{m[FR]}"] = late(rows, m[FR])
        js, end = join_start(j, rows, "full", m[FR] if m else 0)
        if js:
            info[f"late ticks, menu closes (join) f{js[FR]}"] = late(rows, js[FR])
        if js and end and "p1" in jl:
            n = end[FR] - js[FR]
            j.ck("full: a hurried join countdown is shorter", end[FL] == 3 and n < jl["p1"] - 100,
                 f"{n} frames (fire held) against p1's {jl['p1']}")
        if chip and end:
            g = first(rows, end[FR] + 5, lambda r: True)
            j.ck("full: 1P start, players 1, $1A4 2", bool(g and g[PL] == 1 and g[W1A4] == N - 1),
                 f"f{end[FR]}, players {g and g[PL]}, $1A4 {g and g[W1A4]}")
            o = first(rows, end[FR], lambda r: r[W588] == 4)
            # s8f3: the countdown ends in the name entry ($588 = 5) only if the bot's score ranks (m4-design 4.5);
            # otherwise straight to game over: either is the game's own rule
            ce = o and first(rows, o[FR], lambda r: r[W588] != 4)
            ne = ce if ce and ce[W588] == 5 else None
            go = ce and first(rows, ce[FR], lambda r: r[W1A8] == 0)
            at = go and first(rows, go[FR], lambda r: r[FL] == 0)
            j.ck("full: P1 out -> countdown -> name entry (if ranked) -> game over -> attract",
                 bool(at and at[FR] - go[FR] <= 10 and at[W1A4] == 0),
                 f"out f{o and o[FR]}, name entry f{ne and ne[FR]}, game over f{go and go[FR]}, attract f{at and at[FR]}"
                 f" $1A4 {at and at[W1A4]}")
            info["full countdown end"] = ce and ce[FR]
            info["full out"] = o and o[FR]
            if at:
                p2, m2 = attract_exit(j, rows, "full, after the game over", at[FR])
                a2 = m2 and first(rows, m2[FR], lambda r: r[FL] == 0)
                j.ck("full: an idle menu -> attract within 30 s", bool(a2 and 1400 <= a2[FR] - m2[FR] <= 1550),
                     f"menu f{m2 and m2[FR]}, attract f{a2 and a2[FR]}")
    for scen in ("d100", "d1000"):
        if scen in R:
            rows = R[scen][0]
            dm = json.loads((out / model / scen / "anchors.json").read_text())["demo"]
            p, m = attract_exit(j, rows, f"{scen} (demo f{dm})", dm or 0)
            j.ck(f"{scen}: the press at demo frame {scen[1:]}, $1A4 {N}",
                 bool(dm and p and p[FR] == dm + int(scen[1:]) and m and m[W1A4] == N),
                 f"demo f{dm}, press f{p and p[FR]}")
    if "cont" in R and info.get("full out"):
        rows, o = R["cont"][0], info["full out"]
        c0 = first(rows, o, lambda r: True)
        c1 = first(rows, o + 140, lambda r: True)
        ne = first(rows, o, lambda r: r[W588] == 5, o + 1100)
        j.ck("cont: a continue with a credit ($1A4 one less, no name entry)",
             bool(c0 and c1 and c1[W1A4] == c0[W1A4] - 1 and ne is None),
             f"out f{o}, $1A4 {c0 and c0[W1A4]} -> {c1 and c1[W1A4]} at f{o + 140}, name entry {ne and ne[FR]}")
    if "tap" in R and info.get("full countdown end"):
        rows, o = R["tap"][0], info["full out"]
        t4 = first(rows, o, lambda r: r[W588] == 4)
        ne = t4 and first(rows, t4[FR], lambda r: r[W588] != 4)	# the countdown's end (s8f3)
        c0, c1 = first(rows, o, lambda r: True), ne
        j.ck("tap: three stick taps shorten the continue countdown",
             bool(ne and ne[FR] <= info["full countdown end"] - 50 and c1[W1A4] == c0[W1A4]),
             f"countdown end f{ne and ne[FR]} against full's f{info['full countdown end']}, $1A4 {c0[W1A4]} -> "
             f"{c1 and c1[W1A4]}")
    return j, info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--models", default="a1200,a1200f1")
    ap.add_argument("--out", type=Path, default=ROOT / "build/flow")
    ap.add_argument("--reuse", action="store_true", help="judge the outputs of an earlier run")
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--only", help="scenarios to run (comma list)")
    ap.add_argument("--child", nargs=2, metavar=("MODEL", "SCEN"))
    a = ap.parse_args(argv)
    a.out = a.out.resolve()
    if a.child:
        return child(a.child[0], a.child[1], a.out / a.child[0] / a.child[1])
    models = a.models.split(",")
    if not a.reuse:
        jobs = [(m, s) for m in models for s in SCEN if (m == "a1200" or not SCEN[s][4])
                and (not a.only or s in a.only.split(","))]

        def go(ms):
            d = a.out / ms[0] / ms[1]
            d.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
            with open(d / "run.log", "w") as lg:
                return subprocess.run([str(PY), __file__, "--out", str(a.out), "--child", *ms], stdout=lg,
                                      stderr=subprocess.STDOUT, env=env).returncode
        with ThreadPoolExecutor(a.jobs) as ex:
            list(ex.map(go, jobs))
    bad = 0
    for m in models:
        j, info = judge(m, a.out, a.only and a.only.split(","))
        for k, v in info.items():
            if k.startswith("late"):
                print(f"  {m} {k}: {v}; no limit (m4r 5)")
        nf = sum(1 for x in j.res if not x[1])
        print(f"flow {m}: {len(j.res)} checkpoints, {nf} failed")
        bad += nf
    print("flow: ok" if not bad else "flow: FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
