#!/usr/bin/env python3
"""M4 S6 acceptance (docs/m4-design.md section 15, S6): the options screen of the playable build (section 10.3).

  tools/.venv/bin/python tools/amiga/opts.py [--models a1200,a1200f1] [--out build/opts] [--reuse]

Each scenario is one m2play.py run (renderer self-check, rgbself, store-miss scan) of build/perf/m4b/scen/play/
{chip,fast}.adf with a per-frame log (OUT/MODEL/SCEN/w.tsv): FL_ST, FL_MS, FL_CUR, the settings bytes SET_SCHEME[2],
SET_DEV[2], SET_CRED, SET_LIVES, SET_DIFF (SET_BASE $180008), the status words IN0 / IN1 ($1FF084 / $1FF086), and on
the chip build the work-RAM words $1A8, $1A4, $17D0, $17DA, $17E4, $1724 (the fast profile moves the work RAM into
fast RAM: those are not judged there). Scenarios:
- vals (both models): every line and value of 10.3 by scripted presses, one every 30 frames: left / right wrap,
  fire = +1, up / down wrap over the 10 lines, the KEYS lines inert, DEFAULTS, BACK, reopen, Esc. A model of the
  screen (src/hal/hal.s hal_menu .m2, opt_tb) gives the expected FL_MS, FL_CUR and settings bytes, checked 25 frames
  after each press (one body later and more); on chip also $1A4 = CREDITS, $17D0 = LIVES, $17DA = DIFFICULTY,
  $17E4 = DIFFICULTY + 3 (written in every body outside a game). Every frame checked while the screen is open and
  after BACK must be exact, decmiss 0; the late ticks at the opening and at BACK are counted (no limit, m4r 5).
- game, game1 (chip): LIVES 4 (game) and P1 BUTTONS 2 (game) or unchanged (game1), START GAME: $1724 = 4 at the
  game's start (game); a pin-9 press (fire 2) in the game: the IN0 words seen in its window must differ between the
  two runs (the scheme set on the screen reaches the game).
Prints per model "opts MODEL: N checkpoints, X failed", then "opts: ok" or "opts: FAIL"."""
import argparse
import ctypes as C
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/amiga"))
import flow  # noqa: E402
from flow import fire, key  # noqa: E402

SB = 0x180008
NAMES = ("sch0", "sch1", "dev0", "dev1", "cred", "lives", "diff", "mus", "efx", "demo", "filt")
DFLT = (1, 1, 1, 1, 3, 2, 1, 4, 4, 1, 0)   # set_dflt (hal.s) for the playable build: scheme 1/1, port 1 joystick (s9i), N 3;
#                                          s4m1 (M5 B6): MUSIC 4, EFFECTS 4, DEMO SOUND ON, FILTER OFF (SB+13/+14/+15/+35)
TB = {0: (4, 1, 6), 1: (5, 1, 4), 2: (6, 0, 3), 3: (0, 1, 3), 4: (1, 1, 3), 5: (3, 0, 1)}   # line: (index, min, max)
TB1 = {0: (7, 0, 4), 1: (8, 0, 4), 2: (9, 0, 1), 3: (10, 0, 1)}   # s4m1: the SOUND page (RD_PG 1), opt_tb rows 6-9
NL = (11, 6)                             # s4m1: the lines per page: OPTIONS (SOUND = 9, BACK = 10), SOUND (BACK = 5)
RD_PG, SND_LV, D16C = 0x1800CD, 0x140EF0, 0x140002   # RD_BASE+7; SL_ML .w, SL_EV .w, SL_MS .b, SL_FL .b; SND_CELL
R, L, U, D, F, P9, E = ("right",), ("left",), ("up",), ("down",), ("b",), ("a",), "esc"
SHIFT = int(os.environ.get("OPTS_SHIFT", "0"))   # s4m1b: all events / checkpoints N frames later (a set build boots
F0, STEP, LAG = 2050 + SHIFT, 30, 25             # ~285 (chip) / ~309 (fast) frames later: OPTS_SHIFT=320 for those)
OPEN = [fire("frame", 1800 + SHIFT), fire("frame", 1900 + SHIFT, press=D), fire("frame", 1950 + SHIFT)]   # leave attract; OPTIONS; fire
SOUNDP = ([L, L, R, R, R, L, F, F] + [D, L, R, R, F] + [D, R, L, F] + [D, F, R, L] +   # s4m1: the SOUND page's
          [D, L, F, P9, D, R, D, U, F] + [F, P9])   # MUSIC, EFFECTS, DEMO, FILTER (wraps); SOUND TEST (s4p2: fire
#                                                 opens it, RD_PG 2; Button 2 sends $00, back on it); BACK; Button 2
VALS = ([R] * 5 + [L, L, F] + [D, R, R, R, L, F] + [D, R, R, R, L, L] + [D, R, R, R, L] + [D, R, R, R, L] +
        [D, R, R, L, F] + [D, R, L, F] + [D, R, F] + [D, D, D, U, U, F] + [D, F] + SOUNDP + [D, F] + [D, F, R, E] +
        [D, F, U, D] + [U, U, F, E, D, F])   # s10i2: BACK -> START GAME, D to OPTIONS; s4m1: Esc from the SOUND page, reopen
GAME = [D, R, R, D, D, R, E, U, F]
GAME1 = [E, U, F]
DEMO = {"demo0": [U, U, F, D, D, F, E], "demo1": [U, U, F, D, D, F, F, E]}   # s4m1: DEMO SOUND OFF / OFF-ON, Esc, idle
IDLE = 1500 + 900                        # MENU_IDLE (hal.s) and 18 s of the attract


def seq(ps):
    return [key("frame", F0 + STEP * i, 27) if p == E else fire("frame", F0 + STEP * i, press=p) for i, p in enumerate(ps)]


def game_ev(ps):                         # START GAME, the join countdown held (s6c drv2), then a pin-9 press
    f = F0 + STEP * (len(ps) - 1)
    return seq(ps) + [fire("frame", f + 30, n=140), fire("frame", f + 410, n=10, press=P9)], f + 410


SCEN = {"vals": (OPEN + seq(VALS), F0 + STEP * len(VALS) + 400, 5, False),
        "game": (OPEN + game_ev(GAME)[0], game_ev(GAME)[1] + 200, 5, True),
        "game1": (OPEN + game_ev(GAME1)[0], game_ev(GAME1)[1] + 200, 5, True)}
SCEN.update({k: (OPEN + seq(ps), F0 + STEP * len(ps) + IDLE, 5, True) for k, ps in DEMO.items()})
# w.tsv columns; s4m1: MU..FI = SB+13/+14/+15/+35, PG = RD_PG, SL* = SND_LV's 4 fields, D6 / P16 = $17D6 .w / $16C .l
FR, FL, MS, CUR, S0, IN0, IN1, A8, A4, LV, DF, DE, LI, TICKS = 0, 1, 2, 3, 4, 11, 12, 13, 14, 15, 16, 17, 18, 19
MU, PG, SLM, SLE, SLS, SLF, D6, P16 = 20, 24, 25, 26, 27, 28, 29, 30


def sv(r):
    """The 11 settings of a w.tsv row (NAMES' order)."""
    return tuple(r[S0:S0 + 7] + r[MU:MU + 4])


def has_lvl(adf):
    """True when the ADF's listing (ADF stem.work/payload.lst) holds snd_lvl (a build with a sound set, SND_SET)."""
    lst = Path(adf).parent / (Path(adf).stem + ".work/payload.lst")
    return lst.exists() and any(ln.startswith("snd_lvl ") for ln in lst.read_text(errors="replace").split("\n"))


def late(rows, t, n=300):
    """flow.late on this log's ST_TICKS column."""
    return flow.late([[r[FR]] + [0] * 9 + [r[TICKS]] for r in rows], t, n)


def model(ps):
    """The expected (FL_MS, FL_CUR, settings) after each press, from the screen open at line 0 with DFLT."""
    ms, pg, cur, s, out = 2, 0, 0, list(DFLT), []
    for p in ps:
        if ms == 2:
            tb = TB if pg == 0 else TB1
            if pg == 2 and p != E:                # s4p2: the SOUND TEST (RD_PG 2): left / right step its number,
                if p == P9:                       # fire sends it (no setting); Button 2: $00, the SOUND page with
                    pg, cur = 1, 4                # the cursor on SOUND TEST (hal.s .tb); up / down inert
            elif p == E or (pg == 0 and (p == P9 or (p == F and cur == 10))):
                ms, cur = 1, 0                    # s10i2: BACK / Esc / Button 2: the cursor on START GAME (RD_PG kept)
            elif p == P9 or (p == F and pg == 1 and cur == 5):
                pg, cur = 0, 9                    # s4m1: the SOUND page's BACK / Button 2: OPTIONS, the cursor on SOUND
            elif p == F and pg == 0 and cur == 9:
                pg, cur = 1, 0                    # s4m1: SOUND opens the SOUND page
            elif p == F and pg == 1 and cur == 4:
                pg, cur = 2, 0                    # s4p2: SOUND TEST opens its page (hal.s .f1 -> .pg, FL_CUR 0)
            elif p in (U, D):
                cur = (cur + (1 if p == D else -1)) % NL[pg]
            elif p == F and pg == 0 and cur == 8:
                s = list(DFLT)
            elif cur in tb and p in (R, L, F):
                i, lo, hi = tb[cur]
                v = s[i] + (-1 if p == L else 1)
                s[i] = hi if v < lo else lo if v > hi else v
        elif p in (U, D):
            cur = 1 if p == D else 0          # s10i2: the menu's cursor
        elif p == F and cur == 1:
            ms, pg, cur = 2, 0, 0
        out.append((ms, cur, tuple(s), pg))
    return out


def adf_of(mdl, adfdir):
    """flow.ADF, or ADFDIR/{chip,fast}.adf by the model's profile (s4m1b: a build with a sound set)."""
    return Path(adfdir) / f"{flow.PROF[mdl]}.adf" if adfdir else flow.ADF[mdl]


def child(mdl, scen, out, adfdir=None):
    import emu
    import m2play
    events, frames, every, _ = SCEN[scen]
    chip = mdl == "a1200"
    st = {"f": 0, "rows": []}
    orig_run = emu.Emu.run

    def run(self, n=1):
        r = orig_run(self, n)
        st["f"] += n
        self.lib.retro_get_memory_data.restype = C.c_void_p
        p = self.lib.retro_get_memory_data(2)
        if not p:
            return r
        ram = C.string_at(p, 0x200000)
        w = (lambda a, n=2: int.from_bytes(ram[0x1C0000 + a:0x1C0000 + n + a], "big")) if chip else (lambda a, n=2: -1)
        b2 = lambda a: int.from_bytes(ram[a:a + 2], "big")   # noqa: E731
        st["rows"].append([st["f"] - 1, ram[0x180040], ram[0x180042], ram[0x180043]] + [ram[SB + o] for o in range(6, 13)] +
                          [int.from_bytes(ram[a:a + 2], "big") for a in (0x1FF084, 0x1FF086)] +
                          [w(a) for a in (0x1A8, 0x1A4, 0x17D0, 0x17DA, 0x17E4, 0x1724)] +
                          [int.from_bytes(ram[0x1FF00C:0x1FF010], "big")] +
                          [ram[SB + o] for o in (13, 14, 15, 35)] + [ram[RD_PG], b2(SND_LV), b2(SND_LV + 2)] +
                          [ram[SND_LV + 4], ram[SND_LV + 5], w(0x17D6), w(0x16C, 4)])
        return r

    emu.Emu.run = run
    out.mkdir(parents=True, exist_ok=True)
    sp = out / "script.json"
    sp.write_text(json.dumps({"builtin": False, "events": events}) + "\n")
    orig_finish = emu._finish

    def finish(*args):
        (out / "w.tsv").write_text("".join("\t".join(map(str, r)) + "\n" for r in st["rows"]))
        return orig_finish(*args)
    emu._finish = finish
    return m2play.main(["--adf", str(adf_of(mdl, adfdir)), "--profile", flow.PROF[mdl], "--model", mdl, "--frames",
                        str(frames), "--check-every", str(every), "--script", str(sp), "--out", str(out / "mp")])


class J:
    def __init__(self):
        self.res = []

    def ck(self, name, ok, info=""):
        self.res.append(ok)
        if not ok or os.environ.get("OPTS_V"):
            print(f"  {'ok  ' if ok else 'FAIL'} {name}{': ' + info if info else ''}")


def load(d):
    rows = [[int(x) for x in ln.split("\t")] for ln in (d / "w.tsv").read_text().split("\n") if ln]
    s = json.loads((d / "mp/summary.json").read_text())
    ck = json.loads((d / "mp/checks.json").read_text())
    return rows, {r[FR]: r for r in rows}, s, ck if isinstance(ck, list) else ck.get("checks", [])


def frames_exact(j, tag, rows, s, ck, chip):
    """Every check while the screen is open and after it closes exact; decmiss 0; the late ticks reported."""
    fails = [x for x in s["failures"] if x != "the game never started"]
    op, st = next((r[FR] for r in rows if r[MS] == 2), 0), s.get("game_started_frame")
    gm0 = next((r[FR] for r in rows if r[FL] == 3), 10 ** 9)
    ne = [x for x in ck if st is not None and x["frame"] >= st and x["status"] != "exact"]
    if ne and st < op and gm0 > op and all(x["frame"] < op for x in ne):
        # s4m1b: a set build boots ~300 frames later; m2play's start heuristic (players byte not 0 / $FF 1500 frames
        # after MUG1) fires on boot garbage before FL_GAME: its boot / attract frames count as "not rgbself-exact"
        fails = [x for x in fails if not x.endswith("after the start are not rgbself-exact")]
        print(f"  {tag}: m2play's start f{st} is the boot (set build; FL_GAME from f{gm0}): {len(ne)} frames not "
              f"exact, all before the screen (f{op}) ({sorted({x['status'][:28] for x in ne})}), not counted")
    j.ck(f"{tag} m2play", not fails, str(fails))
    j.ck(f"{tag} decmiss 0", s["decmiss_final"] == 0, str(s["decmiss_final"]))
    op = next((r[FR] for r in rows if r[MS] == 2), None)
    j.ck(f"{tag} the screen opens", op is not None)
    if op is None:
        return None, None
    bk = next((r[FR] for r in rows if r[FR] > op and r[MS] != 2), None)
    gm = next((r[FR] for r in rows if r[FL] == 3), 10 ** 9)          # FL_GAME (3): the game's own frames are flow's
    for n, (a, b) in {"open": (op, bk or 10 ** 9), "after close": (bk or 10 ** 9, gm)}.items():
        c = [x for x in ck if a <= x["frame"] < b]
        bad = [(x["frame"], x["status"]) for x in c if x["status"] != "exact"]
        j.ck(f"{tag} frames {n} exact", not bad, f"{len(c) - len(bad)} of {len(c)}; not exact {bad[:6]}")
    print(f"  {tag}: late ticks, open f{op}: {late(rows, op)}; close f{bk}: {late(rows, bk) if bk else None}")
    return op, bk


def judge_vals(j, mdl, d, snd):
    """snd (s4m1b): the ADF holds snd_lvl: SL_ML = MUSIC, SL_EV = 16 EFFECTS, SL_FL $ff / $fe (FILTER OFF / ON) at each
    checkpoint; without it SND_LV stays 0 (snd_reset's clear, no tick writer)."""
    rows, by, s, ck = load(d)
    chip = mdl == "a1200"
    op, _ = frames_exact(j, f"{mdl} vals", rows, s, ck, chip)
    if op is None:
        return
    first = by.get(F0 - 5)
    j.ck(f"{mdl} vals f{F0 - 5} defaults", first and (first[MS], first[CUR], sv(first), first[PG]) == (2, 0, DFLT, 0),
         str(first and sv(first)))
    if not snd:
        bad = [(r[FR], r[SLM:SLF + 1]) for r in rows if r[FR] >= op and r[SLM:SLF + 1] != [0, 0, 0, 0]]   # boot: garbage
        j.ck(f"{mdl} vals no set: SND_LV 0 from the screen's opening", not bad, str(bad[:3]))
    for i, (p, e) in enumerate(zip(VALS, model(VALS))):
        f = F0 + STEP * i + LAG
        r = by.get(f)
        got = r and (r[MS], r[CUR], sv(r), r[PG])
        if r and r[MS] == 1 and e[0] == 1:          # FL_MS 0 for a body after BACK: the menu draws, then 1
            got = (1,) + got[1:]
        info = f"press {i} {p if p == E else p[0]}: FL_MS/FL_CUR/{','.join(NAMES)}/RD_PG {got} expected {e}"
        ok = got == e
        if chip and r:
            dr = (r[A4], r[LV], r[DF], r[DE], r[D6], r[P16])
            ex = (e[2][4], e[2][5], e[2][6], e[2][6] + 3, 1 - e[2][9], D16C)
            ok = ok and dr == ex
            info += f"; $1A4 $17D0 $17DA $17E4 $17D6 $16C {dr} expected {ex}"
        if snd and r:
            sl, xl = (r[SLM], r[SLE], r[SLF]), (min(e[2][7], 4), 16 * min(e[2][8], 4), 0xFE if e[2][10] else 0xFF)
            ok = ok and sl == xl
            info += f"; SL_ML SL_EV SL_FL {sl} expected {xl} (SL_MS {r[SLS]})"
        j.ck(f"{mdl} vals f{f}", ok, info)


def judge_demo(j, tag, d):
    """s4m1b (chip): DEMO SOUND OFF (demo0) / ON (demo1) set on the SOUND page, Esc, the menu idles into the attract:
    $17D6 = 1 / 0 and A5+$16C = $1C4600 (the work-RAM dummy: the attract muted) / $140002 (SND_CELL) there."""
    rows, by, s, ck = load(d)
    frames_exact(j, f"a1200 {tag}", rows, s, ck, True)
    t = F0 + STEP * len(DEMO[tag])
    at = next((r[FR] for r in rows if r[FR] > t and r[FL] == 0), None)
    j.ck(f"a1200 {tag} the attract after the idle", at is not None, f"f{at}")
    ch = [(r[FR], f"{r[P16]:x}") for k, r in enumerate(rows[1:]) if r[P16] != rows[k][P16]]
    print(f"  a1200 {tag}: attract from f{at}; $16C changes {ch[:6]}; $1A4 at the end {rows[-1][A4]}")
    exp = (1, 0x1C4600) if tag == "demo0" else (0, D16C)
    got = (rows[-1][D6], rows[-1][P16])
    j.ck(f"a1200 {tag} in the attract: $17D6 / $16C", at is not None and got == exp,
         f"f{rows[-1][FR]} ({got[0]}, {got[1]:x}) expected ({exp[0]}, {exp[1]:x})")


def judge_game(j, d1, d2):
    out = {}
    for tag, d in (("game", d1), ("game1", d2)):
        rows, by, s, ck = load(d)
        frames_exact(j, f"a1200 {tag}", rows, s, ck, True)
        g = next((r[FR] for r in rows if r[A8] == 1 and r[FL] == 3), None)
        j.ck(f"a1200 {tag} the game starts", g is not None)
        exp = (4, 2) if tag == "game" else (2, 1)
        r = by.get((g or 0) + 5)
        j.ck(f"a1200 {tag} at the start: $1724 / P1 BUTTONS = {exp}", r and (r[LI], r[S0]) == exp,
             f"f{(g or 0) + 5} {r and (r[LI], r[S0])}")
        p9 = SCEN[tag][0][-1]["from"]
        out[tag] = sorted({f"{r[IN0]:04x}" for r in rows if p9 <= r[FR] < p9 + 30})
        print(f"  a1200 {tag}: IN0 in f{p9}-{p9 + 29} (pin 9 held 10 frames): {out[tag]}")
    j.ck("a1200 pin 9 differs, P1 BUTTONS 2 vs 1", out["game"] != out["game1"], f"{out['game']} vs {out['game1']}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="a1200,a1200f1")
    ap.add_argument("--out", type=Path, default=ROOT / "build/opts")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--child", nargs=2)
    ap.add_argument("--adfdir", help="s4m1b: run DIR/{chip,fast}.adf (a build with a sound set) in place of flow.ADF")
    ap.add_argument("--scen", default=",".join(SCEN), help="s4m1b: the scenarios (default all)")
    ap.add_argument("--jobs", type=int, default=10, help="s4m1b: emulators at a time")
    a = ap.parse_args(argv)
    if a.child:
        return child(a.child[0], a.child[1], a.out / a.child[0] / a.child[1], a.adfdir)
    models, scens = a.models.split(","), a.scen.split(",")
    jobs = [(m, s) for m in models for s in scens if m == "a1200" or not SCEN[s][3]]
    if not a.reuse:
        def go(ms):
            d = a.out / ms[0] / ms[1]
            d.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
            with open(d / "run.log", "w") as lg:
                return subprocess.run([str(flow.PY), __file__, "--out", str(a.out), "--child", *ms] +
                                      (["--adfdir", a.adfdir] if a.adfdir else []), stdout=lg,
                                      stderr=subprocess.STDOUT, env=env).returncode
        with ThreadPoolExecutor(a.jobs) as ex:
            list(ex.map(go, jobs))
    bad = False
    for m in models:
        j = J()
        snd = has_lvl(adf_of(m, a.adfdir))
        print(f"  {m}: {adf_of(m, a.adfdir)}: snd_lvl {'present: SL_* judged' if snd else 'absent (no set): SND_LV 0'}")
        try:
            if "vals" in scens:
                judge_vals(j, m, a.out / m / "vals", snd)
            if m == "a1200" and "game" in scens and "game1" in scens:
                judge_game(j, a.out / m / "game", a.out / m / "game1")
            for t in DEMO:
                if m == "a1200" and t in scens:
                    judge_demo(j, t, a.out / m / t)
        except Exception as e:
            j.ck(f"{m}: no result", False, repr(e))
        nf = j.res.count(False)
        bad |= nf > 0
        print(f"opts {m}: {len(j.res)} checkpoints, {nf} failed")
    print("opts: ok" if not bad else "opts: FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
