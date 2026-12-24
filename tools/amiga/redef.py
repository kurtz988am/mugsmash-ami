#!/usr/bin/env python3
"""M4 S7 acceptance (docs/m4-design.md section 15, S7): the redefine screen of the playable build (section 8.5).

  tools/.venv/bin/python tools/amiga/redef.py [--models a1200,a1200f1] [--out build/redef] [--reuse]

Each scenario is one m2play.py run (renderer self-check, store-miss scan) of build/perf/m4b/scen/play/{chip,fast}.adf
with a per-frame log (OUT/MODEL/SCEN/w.tsv): FL_ST, FL_MS, FL_CUR ($180040/42/43), RD_P, RD_I, RD_W ($1800C6-8), the
settings block $180008-$180029 (SET_KEYS = its last 18 bytes, $180018), IN0 / IN1 ($1FF084 / $1FF086), the players
byte (chip: work RAM +$1A9; fast: ST_FPEEK+6 when present) and row 8 (the message line) as its text, decoded as
build/perf/m4b/s9v/dec.py does (s9n2): SPRBUF entries 700-727, the non-zero ones, glyph = byte 7 + $12; chip: SPRBUF
$1D0000; fast: SPRBUF in the fast block at ST_FBASE + $25800 (m2.py FAST_CLASSES), read by the core's
memory_get_real_address ("<->" while ST_FBASE is 0).
Scenarios (keys by RETROK code; the screen's keys 30 frames apart, held 6; game keys 40 apart, held 10):
- all (both models): P1 KEYS with refusals (Caps Lock twice: PUAE brings LShift down early while Caps is on; the
  duplicate I), his 8 new keys; Esc; P2 KEYS: P1's new I refused (IN USE across the sets), his 8 new keys; the test
  line; the game joined by both NEW Start keys only (no fire); then S4's key test with the new set: the 14 new stick
  / button keys set their IN bits, the 16 old keys (the 14 and Return, Tab) are dead.
- refuse (both): refusals, then Esc cancels at prompt 2 (SET_KEYS unchanged); P2 KEYS Esc; the old set alive in game.
- dflt (a1200): a new P1 set, then DEFAULTS: the old set alive, the new dead (the inverse table rebuilt).
- clash (both; s9n, docs/deferred.md 129): P1's defaults re-entered (no warning); P2 KEYS: LAmiga, S refused
  "CANNOT BE HELD WITH LEFT" (the hint ~100 frames later), X, kp4 taken "TAKEN  JAMS P1 UP IN 2P" (the hint ~100
  later), kp6 taken with it and Q 30 later (the hint; no stale timer), Return / X / RAlt "IN USE BY P1 START / P2 DOWN
  / P1 B1", W "CANNOT BE HELD WITH BUTTON 1", LAlt, F1 "TAKEN  JAMS P1 LEFT IN 2P" and Tab 30 later (the test line
  kept); Esc; P1 KEYS: kp8 "TAKEN  JAMS P2 LEFT IN 2P", Esc 30 later (the options screen kept, SET_KEYS unchanged);
  s9n2: P2 KEYS: LAmiga (his UP again), Esc at line 1 (row 8 keeps the hint until the screen is left: no warning
  for Esc; before s9n2 "TAKEN  JAMS P1 LEFT IN 2P"); P2 KEYS again: his 7 keys re-entered, Esc at START (the screen left, SET_KEYS unchanged); the game joined by Return + Tab: P1's defaults and P2's new set set their IN bits, P2's old keys dead.
  REDEF_PNG=1: a1200 PNGs of each message (OUT/a1200/clash/png/fNNNNN.png; ROM-derived, local).
Judged: m2play PASS, decmiss 0, every checked frame from f1950 exact; per screen key (taken: RD_I +1 and the hint
back unless the 8th; refused: RD_I and the whole settings block unchanged, the message; Esc: FL_MS 2, FL_CUR 6 + RD_P);
every row-8 message by its exact text on both models (s9n2; was the glyph count, on chip only);
SET_KEYS on every frame against the set committed by the 8th key; the test line; the game's IN bits.
Not judged: codes >= $68 (no PUAE key sends one); row 8's glyph positions and colours.
Prints per model "redef MODEL: N checkpoints, X failed", then "redef: ok" or "redef: FAIL"."""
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

D = ("down",)
OPEN = [fire("frame", 1800), fire("frame", 1900, press=D), fire("frame", 1950)]   # attract -> OPTIONS -> open
NEW = [56, 57, 260, 262, 282, 311, 312, 104]          # s9j: 8 9 kp4 kp6 F1 LAmiga RAmiga h (clash-free) (UP DOWN LEFT RIGHT B1 B2 B3 START)
OLD = [273, 274, 276, 275, 307, 303, 312, 13]           # s10i2: cursor U D L R, RAlt RShift RAmiga, Return
P2N = [116, 121, 103, 106, 98, 304, 308, 49]            # s9j: t y g j b LShift LAlt 1 (clash-free)
P2O = [119, 120, 97, 100, 304, 308, 306, 9]            # w x a d LShift LAlt Ctrl, Tab
RAW = {56: 0x08, 57: 0x09, 260: 0x2D, 262: 0x2F, 282: 0x50, 311: 0x66, 312: 0x67, 104: 0x25, 120: 0x32, 113: 0x10, 9: 0x42,
       116: 0x14, 121: 0x15, 103: 0x24, 106: 0x26, 98: 0x35, 304: 0x60, 308: 0x64, 49: 0x01}
DFLT = [0x4E, 0x4F, 0x4C, 0x4D, 0x65, 0x61, 0x67, 0x44, 0x22, 0x20, 0x11, 0x32, 0x60, 0x64, 0x63, 0x42, 0x19, 0x45]
IX = [2, 3, 1, 0, 4, 5, 6, 7]                           # SET_KEYS index of the lines UP .. START
UDLR = [2, 3, 1, 0, 4, 5, 6, 7]                         # their IN bits
CAPS = 301
MSG = {"hint": "PRESS A KEY  ESC CANCELS", "na": "NOT ALLOWED", "h2": "ESC TO LEAVE",
       "iu1u": "IN USE BY P1 UP", "iu2r": "IN USE BY P2 RIGHT", "iu2b1": "IN USE BY P2 B1",      # s9n: the owner named
       "iu1s": "IN USE BY P1 START", "iu2d": "IN USE BY P2 DOWN", "iu1b1": "IN USE BY P1 B1",
       "cbl": "CANNOT BE HELD WITH LEFT", "cbb1": "CANNOT BE HELD WITH BUTTON 1",               # s9n: refused
       "tk1u": "TAKEN  JAMS P1 UP IN 2P", "tk1l": "TAKEN  JAMS P1 LEFT IN 2P", "tk2l": "TAKEN  JAMS P2 LEFT IN 2P",
       "tk1d": "TAKEN  JAMS P1 DOWN IN 2P",
       "tk2d": "TAKEN  JAMS P2 DOWN IN 2P", "tk2u": "TAKEN  JAMS P2 UP IN 2P"}   # s10i3: x jams the cursor DOWN (row 3)
TK = ("tk1u", "tk1l", "tk2l", "tk1d", "tk2d", "tk2u")                           # s9n: taken with a warning
# s9n scenario "clash", P2 KEYS: (key, class, frames to the next); s10i3: classes for P1 on the cursor keys (s9j/clash.py)
CLS = [(311, "acc", 30), (115, "cbl", 140), (120, "tk1d", 140), (260, "acc", 30), (262, "acc", 30), (113, "tk1l", 30),
       (13, "iu1s", 30), (120, "iu2d", 30), (307, "iu1b1", 30), (119, "cbb1", 30), (308, "acc", 30),
       (282, "acc", 30), (9, "acc", 140)]
P2K = [311, 120, 260, 262, 113, 308, 282, 9]            # LAmiga x kp4 kp6 q LAlt F1 Tab
# w.tsv columns
FR, FL, MS, CUR, RP, RI, RW, SB, SK, IN0, PL, TX = 0, 1, 2, 3, 4, 5, 6, 7, 23, 41, 43, 44     # TX: row 8's text
FAST_R8 = 0x26000 - 0x800 + 16 * 700     # s9n2: row 8 from ST_FBASE (m2.py FAST_CLASSES: SPRBUF $26000, HAL $800)


def keys_at(f0, ks, step=30, n=6):
    return [key("frame", f0 + step * i, k, n) for i, k in enumerate(ks)]


def with_set(p, ks, base=DFLT):
    e = list(base)
    for i, k in enumerate(ks):
        e[8 * p + IX[i]] = RAW[k]
    return e


def menu_game(f, esc=1, join=None):
    """Esc(s) from f (60 apart) to the menu, up, fire: the join screen; the join by fire held, or by the keys join."""
    ev = [key("frame", f + 60 * i, 27) for i in range(esc)]
    f += 60 * (esc - 1)
    ev += [fire("frame", f + 60, press=("up",)), fire("frame", f + 90)]
    ev += [key("frame", f + 120, k, 140) for k in join] if join else [fire("frame", f + 120, n=140)]
    return ev, f + 120, f + 540


def game_keys(g, ks):
    """[(code, IN word, bit or None)]: the key test's answers; events 40 apart, held 10."""
    return ks, keys_at(g, [k for k, _, _ in ks], step=40, n=10)


def scen(name):
    """(events, frames, g, x): x["cls"] [(frame, class)]; x["sk"] [(from, to, expected SET_KEYS)]; x["test"] the test
    line's first key; x["join"] the join frame (new Starts); x["game"] [(key, IN word, bit or None)] from g."""
    p1 = [fire("frame", 2050 + 30 * i, press=D) for i in range(6)] + [key("frame", 2250, 13)]
    if name == "all":
        k1 = [(CAPS, "nacap"), (CAPS, "keep"), (NEW[0], "acc"), (NEW[0], "iu1u")] + [(k, "acc") for k in NEW[1:]]
        ev = OPEN + p1 + keys_at(2300, [k for k, _ in k1])
        f = 2300 + 30 * len(k1)                                     # 2630
        ev += [key("frame", f + 40, 27), fire("frame", f + 120, press=D), key("frame", f + 170, NEW[7])]   # select: P1's new Start
        k2 = [(NEW[0], "iu1u")] + [(k, "acc") for k in P2N]
        f2 = f + 220
        ev += keys_at(f2, [k for k, _ in k2])
        cls = [(2300 + 30 * i, c) for i, (_, c) in enumerate(k1)] + [(f + 40, "out")]
        cls += [(f2 + 30 * i, c) for i, (_, c) in enumerate(k2)]
        a1, a2 = 2300 + 30 * (len(k1) - 1), f2 + 30 * (len(k2) - 1)
        f = f2 + 30 * len(k2)
        ev += [key("frame", f + 40, P2N[0], 20), key("frame", f + 45, P2N[2], 15)]
        t, j, g = menu_game(f + 100, esc=2, join=[NEW[7], P2N[7]])
        e1 = with_set(0, NEW)
        e2 = with_set(1, P2N, e1)
        gk = [(k, 0, b) for k, b in zip(NEW[:7], UDLR)] + [(k, 1, b) for k, b in zip(P2N[:7], UDLR)]
        gk += [(k, 0, None) for k in OLD if k not in NEW + P2N] + [(k, 1, None) for k in P2O if k not in NEW + P2N]
        x = {"cls": cls, "sk": [(2000, a1, DFLT), (a1 + 12, a2, e1), (a2 + 12, None, e2)], "test": (f + 40, "T G "),
             "join": j, "opens": 2}
    elif name == "refuse":
        ref = [(CAPS, "nacap"), (CAPS, "keep"), (112, "na"), (NEW[0], "acc"), (NEW[0], "iu1u"), (100, "iu2r"), (304, "iu2b1"),
               (NEW[1], "acc"), (27, "esc")]
        ev = OPEN + p1 + keys_at(2300, [k for k, _ in ref])
        ev += [fire("frame", 2620, press=D), key("frame", 2670, 13), key("frame", 2720, OLD[0]), key("frame", 2770, 27)]
        t, j, g = menu_game(2870)
        cls = [(2300 + 30 * i, c) for i, (_, c) in enumerate(ref)] + [(2720, "iu1u"), (2770, "esc")]
        gk = [(k, 0, b) for k, b in zip(OLD[:7], UDLR)] + [(NEW[0], 0, None), (NEW[1], 0, None)]
        x = {"cls": cls, "sk": [(2000, None, DFLT)], "opens": 2}
    elif name == "dflt":
        ev = OPEN + p1 + keys_at(2300, NEW)
        f = 2300 + 30 * 8
        ev += [key("frame", f + 40, NEW[0], 20), key("frame", f + 45, NEW[1], 15), key("frame", f + 100, 27),
               fire("frame", f + 160, press=D), fire("frame", f + 190, press=D), fire("frame", f + 230)]
        t, j, g = menu_game(f + 300)
        a1, d = 2300 + 30 * 7, f + 230
        gk = [(k, 0, b) for k, b in zip(OLD[:7], UDLR)] + [(k, 0, None) for k in NEW[:7] if k not in OLD]
        x = {"cls": [(2300 + 30 * i, "acc") for i in range(8)] + [(f + 100, "out")], "test": (f + 40, "8 9 "),
             "sk": [(2000, a1, DFLT), (a1 + 12, d, with_set(0, NEW)), (d + 12, None, DFLT)], "opens": 1}
    elif name == "clash":
        ev = OPEN + p1 + keys_at(2300, OLD)
        ev += [key("frame", 2580, 27), fire("frame", 2640, press=D), key("frame", 2690, 13)]
        fr, f = [], 2740
        for k, _, s in CLS:
            fr.append(f)
            f += s
        ev += [key("frame", a, k, 6) for a, (k, _, _) in zip(fr, CLS)]
        ev += [key("frame", f, 27), fire("frame", f + 60, press=("up",)), key("frame", f + 110, 13),
               key("frame", f + 160, 264), key("frame", f + 190, 27)]   # s10i3: kp8 (row 4) jams P2 LEFT kp4
        h = f + 360     # s9n2: P2 KEYS: LAmiga, Esc at line 1; P2 KEYS again: 7 keys, Esc at START (not saved)
        ev += [fire("frame", h, press=D), key("frame", h + 50, 13), key("frame", h + 100, 311), key("frame", h + 130, 27),
               key("frame", h + 190, 13)] + keys_at(h + 240, P2K[:7]) + [key("frame", h + 450, 27)]
        t, j, g = menu_game(h + 510, join=[13, 9])
        cls = [(2300 + 30 * i, c) for i, c in enumerate(("acc", "tk2d", "tk2u", "tk2l", "acc", "acc", "acc", "acc"))]   # s10i3: cursor D L R jam P2 X W A
        cls += [(2580, "out")] + [(a, c) for a, (_, c, _) in zip(fr, CLS)]
        cls += [(f, "out"), (f + 160, "tk2l"), (f + 190, "esc"), (h + 100, "acc"), (h + 130, "out")]
        cls += [(h + 240 + 30 * i, c) for i, c in enumerate(("acc", "tk1d", "acc", "acc", "tk1l", "acc", "acc"))]
        cls += [(h + 450, "out")]
        r8 = [(fr[1] + d, "cbl") for d in (12, 60, 95)] + [(fr[1] + 112, "hint")]
        r8 += [(fr[2] + d, "tk1d") for d in (12, 60, 95)] + [(fr[2] + 112, "hint")]   # s10i3
        r8 += [(fr[5] + 12, "tk1l"), (fr[4] + 112, "iu2d"), (fr[11] + 12, "hint"), (fr[11] + 112, "h2"), (fr[11] + 150, "h2")]
        gk = [(k, 0, b) for k, b in zip(OLD[:7], UDLR)] + [(k, 1, b) for k, b in zip(P2K[:7], UDLR)]
        gk += [(k, 1, None) for k in P2O if k not in P2K]
        x = {"cls": cls, "row8": r8, "still": (f + 202, f + 340), "join": j, "opens": 5, "calm": [(h + 130, "hint")],
             "sk": [(2000, fr[-1], DFLT), (fr[-1] + 12, None, with_set(1, P2K))],
             "png": [fr[1] + 20, fr[3] + 20, fr[3] + 112, fr[4] + 112, fr[6] + 20, fr[7] + 20, fr[8] + 20, fr[9] + 20,
                     fr[11] + 20, fr[11] + 112, f + 180, f + 250]}
    else:
        raise SystemExit("scenario?")
    x["game"], gev = game_keys(g, gk)
    return ev + t + gev, g + 40 * len(gk) + 100, g, x


SCEN = {"all": ("a1200", "a1200f1", "a1200f", "a1200_060"), "refuse": ("a1200", "a1200f1", "a1200f", "a1200_060"), "dflt": ("a1200",), "clash": ("a1200", "a1200f1", "a1200f", "a1200_060")}   # S13: + a1200f, a1200_060


def child(mdl, name, out):
    import emu
    import m2play
    events, frames, _, x = scen(name)
    chip = mdl == "a1200"
    png = set(x.get("png", [])) if chip and os.environ.get("REDEF_PNG") else set()   # s9n: the messages' PNGs
    st = {"f": 0, "rows": []}
    orig_run = emu.Emu.run
    sb = 0x1D0000

    def run(self, n=1):
        r = orig_run(self, n)
        st["f"] += n
        self.lib.retro_get_memory_data.restype = C.c_void_p
        p = self.lib.retro_get_memory_data(2)
        if not p:
            return r
        m = C.string_at(p, 0x200000)
        if chip:
            pl, r8 = m[0x1C01A9], m[sb + 16 * 700:sb + 16 * 728]
        else:   # s9n2: row 8 in the fast block (ST_FBASE = $1FF014: the copy's LOADADDR; 0 = not moved)
            pl, fb, r8 = (m[0x1FFFAE] if m[0x1FFFA8:0x1FFFAC] == b"PEEK" else 255), int.from_bytes(m[0x1FF014:0x1FF018], "big"), None
            if fb:
                ra = self.lib.memory_get_real_address
                ra.restype, ra.argtypes = C.c_void_p, [C.c_uint32]
                q = ra(fb + FAST_R8)
                r8 = C.string_at(q, 448) if q else None
        tx = "<->" if r8 is None else \
            "".join(chr(r8[16 * e + 7] + 0x12) for e in range(28) if r8[16 * e:16 * e + 16] != bytes(16))
        st["rows"].append([st["f"] - 1, m[0x180040], m[0x180042], m[0x180043], m[0x1800C6], m[0x1800C7], m[0x1800C8]] +
                          list(m[0x180008:0x18002A]) +
                          [int.from_bytes(m[a:a + 2], "big") for a in (0x1FF084, 0x1FF086)] + [pl, tx])
        if st["f"] - 1 in png and getattr(self, "frame", None):
            try:
                (out / "png").mkdir(parents=True, exist_ok=True)
                self.save_png(out / "png" / ("f%05d.png" % (st["f"] - 1)))
            except Exception as e:
                print("png", e)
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
    return m2play.main(["--adf", str(flow.ADF[mdl]), "--profile", flow.PROF[mdl], "--model", mdl, "--frames",
                        str(frames), "--check-every", "5", "--script", str(sp), "--out", str(out / "mp")])


class J:
    def __init__(self):
        self.res = []

    def ck(self, name, ok, info=""):
        self.res.append(ok)
        if not ok or os.environ.get("REDEF_V"):
            print(f"  {'ok  ' if ok else 'FAIL'} {name}{': ' + info if info else ''}")


def judge(j, mdl, name, d):
    tag = f"{mdl} {name}"
    rows = [[int(v) for v in ln.split("\t")[:-1]] + [ln.split("\t")[-1]] for ln in (d / "w.tsv").read_text().split("\n") if ln]
    by = {r[FR]: r for r in rows}
    s = json.loads((d / "mp/summary.json").read_text())
    c = json.loads((d / "mp/checks.json").read_text())
    c = [f for f in (c if isinstance(c, list) else c.get("checks", [])) if f["frame"] >= 1950]
    ev, frames, g, x = scen(name)
    fails = [f for f in s["failures"] if f != "the game never started"]
    j.ck(f"{tag} m2play", not fails, str(fails))
    j.ck(f"{tag} decmiss 0", s["decmiss_final"] == 0, str(s["decmiss_final"]))
    bad = [(f["frame"], f["status"]) for f in c if f["status"] != "exact"]
    j.ck(f"{tag} every checked frame from f1950 exact", not bad and len(c) > 0, f"{len(c) - len(bad)} of {len(c)}; {bad[:6]}")
    ops = [r[FR] for p, r in zip(rows, rows[1:]) if r[MS] == 5 and p[MS] != 5]
    j.ck(f"{tag} the screen opens {x['opens']} times", len(ops) == x["opens"], str(ops))

    def m8(r, m):   # s9n2: row 8's text is exactly MSG[m]
        return r[TX] == MSG[m]
    for o in ops:
        j.ck(f"{tag} f{o} opens with the hint", m8(by[o + 3], "hint"), f"row 8 {by[o + 3][TX]!r}")
    for a, cl in x["cls"]:
        b, r = by[a - 1], by[a + 12]
        same = r[SB:SK + 18] == b[SB:SK + 18]
        if cl == "acc":
            ok = r[RI] == b[RI] + 1 and (r[RI] == 8 or m8(r, "hint"))
        elif cl in TK:
            ok = r[RI] == b[RI] + 1 and m8(r, cl)
        elif cl == "nacap":   # s13f: PUAE sends one Caps press as down + up in one frame (libretro-mapper.c:934)
            ok = r[RI] == b[RI] and same and (m8(r, "na") or   # a pass between the two: refused now; none: unseen,
                 (all(by[a + i][RW] == 0 for i in range(30)) and m8(by[a + 42], "na")))   # the next Caps press refused
        elif cl in ("esc", "out"):
            ok = r[MS] == 2 and r[CUR] == 6 + b[RP] and same
        else:
            ok = r[RI] == b[RI] and same and (cl == "keep" or m8(r, cl))
        j.ck(f"{tag} f{a} {cl}", ok, f"RD_P {b[RP]} RD_I {b[RI]}->{r[RI]}, row 8 {b[TX]!r}->{r[TX]!r}, FL_MS {r[MS]} "
             f"FL_CUR {r[CUR]}, settings block same {same}")
    for a, m in x.get("row8", []):
        j.ck(f"{tag} f{a} row 8: {m}", m8(by[a], m), f"row 8 {by[a][TX]!r}")
    for a, m in x.get("calm", []):   # s9n2: Esc on a line: row 8 keeps MSG[m] from before it until the screen is left
        w = [r for r in rows if r[FR] >= a - 1]
        w = w[:next((i for i, r in enumerate(w) if r[MS] != 5), len(w))]
        j.ck(f"{tag} f{a} Esc: row 8 stays {m} until the screen is left", bool(w) and {r[TX] for r in w} == {MSG[m]},
             f"f{a - 1}-{a - 1 + len(w)}: {sorted({r[TX] for r in w})}")
    if "still" in x:
        a, b = x["still"]
        w = [r for r in rows if a <= r[FR] < b]
        j.ck(f"{tag} f{a}-{b}: the options screen, row 8 unchanged", bool(w) and all(r[MS] == 2 for r in w) and
             len({r[TX] for r in w}) == 1, f"FL_MS {sorted({r[MS] for r in w})}, row 8 {sorted({r[TX] for r in w})}")
    for a, b, e in x["sk"]:
        bad = [r[FR] for r in rows if a <= r[FR] < (b or 10 ** 9) and r[SK:SK + 18] != e]
        j.ck(f"{tag} SET_KEYS f{a}-{b or 'end'} as expected", not bad,
             f"differs at {bad[:3]}: {[hex(v) for v in by[bad[0]][SK:SK + 18]] if bad else ''}")
    if "test" in x:
        t, nm = x["test"]
        j.ck(f"{tag} test line: two keys down named", by[t + 12][TX] == nm, f"row 8 {by[t + 12][TX]!r}")
        j.ck(f"{tag} test line: none down: the hint", m8(by[t + 35], "h2"), f"row 8 {by[t + 35][TX]!r}")
    gs = next((r[FR] for r in rows if r[FL] == 3), None)
    j.ck(f"{tag} the game starts before f{g}", gs is not None and gs < g, f"f{gs}")
    if "join" in x:
        a = x["join"]
        w = [r for r in rows if a <= r[FR] < a + 140]
        j.ck(f"{tag} join f{a}: new Starts H / 1 hold IN0 / IN1 bit 7", any(not r[IN0] >> 7 & 1 for r in w) and
             any(not r[IN0 + 1] >> 7 & 1 for r in w), str(sorted({f"{r[IN0]:04x}/{r[IN0 + 1]:04x}" for r in w})[:8]))
        pls = sorted({r[PL] for r in rows if a <= r[FR] < g})
        j.ck(f"{tag} both players in by the new Starts (players byte 3)", 3 in pls or pls == [255],
             f"players {pls}" + (" (not readable)" if pls == [255] else ""))
        j.ck(f"{tag} players byte 3 at the key test", by[g][PL] in (3, 255), str(by[g][PL]))
    al = dd = 0
    for i, (k, w, bit) in enumerate(x["game"]):
        a = g + 40 * i
        v = [r[IN0 + w] & 0xFF for r in rows if a <= r[FR] < a + 14]
        o = [r[IN0 + 1 - w] & 0xFF for r in rows if a <= r[FR] < a + 14]
        seen = sorted({f"{r[IN0]:04x}/{r[IN0 + 1]:04x}" for r in rows if a <= r[FR] < a + 14})
        if bit is None:
            ok = all(u == 0xFF for u in v + o)
            dd += ok
            j.ck(f"{tag} key {k} f{a} dead", ok, str(seen))
        else:
            ok = any(u == 0xFF ^ (1 << bit) for u in v) and all(u | (1 << bit) == 0xFF for u in v) and \
                all(u == 0xFF for u in o)
            al += ok
            j.ck(f"{tag} key {k} f{a} sets IN{w} bit {bit}", ok, str(seen))
    nd = sum(b is None for _, _, b in x["game"])
    print(f"  {tag}: game f{gs}, key test f{g}: {al} of {len(x['game']) - nd} keys set their bit, {dd} of {nd} old keys dead")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="a1200,a1200f1")
    ap.add_argument("--out", type=Path, default=ROOT / "build/redef")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--child", nargs=2)
    a = ap.parse_args(argv)
    if a.child:
        return child(a.child[0], a.child[1], a.out / a.child[0] / a.child[1])
    models = a.models.split(",")
    jobs = [(m, s) for s in SCEN for m in SCEN[s] if m in models]
    if not a.reuse:
        def go(ms):
            d = a.out / ms[0] / ms[1]
            d.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
            with open(d / "run.log", "w") as lg:
                return subprocess.run([str(flow.PY), __file__, "--out", str(a.out), "--child", *ms], stdout=lg,
                                      stderr=subprocess.STDOUT, env=env).returncode
        with ThreadPoolExecutor(4) as ex:   # s9n: at most 4 emulators at a time
            list(ex.map(go, jobs))
    bad = False
    for m in models:
        j = J()
        for mm, s in jobs:
            if mm == m:
                try:
                    judge(j, m, s, a.out / m / s)
                except Exception as e:
                    j.ck(f"{m} {s}: no result", False, repr(e))
        nf = j.res.count(False)
        bad |= nf > 0
        print(f"redef {m}: {len(j.res)} checkpoints, {nf} failed")
    print("redef: ok" if not bad else "redef: FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
