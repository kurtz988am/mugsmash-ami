"""M4 S3 acceptance (docs/m4-design.md 15, S3): every joystick source PUAE delivers reaches its IN bit and no other,
in each button scheme. For each scheme N (3, 2, 1): build the playable ADF (m2.py --scheme N,N --port1 joystick,
M3_DEBUGPAL=0) or take it from --adf-dir, then per port (0 = player 1 / IN0, 1 = player 2 / IN1) a headless PUAE run
(a1200, turbo floppy, RetroPad on both ports) presses a script of answers (the 12 single answers: 4 directions, fire,
pin 9, on each port; plus the scheme's translated combinations: up / side / down + fire, both buttons, down + both,
the hold) and logs IN0 / IN1 (status +$84) on every frame to OUT/sN_pP_inputs.tsv. Judged on every frame from the
first answer to the end: inside an answer the expected word (from its settle frame on; before it and in the release
tail only sub-words of the expected word plus the held stick), between answers the idle word; the other port's word
idle throughout; the high bytes constant. Pin 5 (Button 3 wired, scheme 3) is not delivered by PUAE: not tested.
Expected words: build/perf/m4b/s3d2_note.md section 3 (measured in s3c, s3d, s3d2).
Usage: inmap.py [--schemes 3,2,1] [--out DIR] [--adf-dir DIR (sN/chip.adf)] [--profile chip|fast] [--frames F]
Prints per scheme "scheme N: M answers, K frames, X mismatches", then "inmap: ok" or "inmap: FAIL"."""
import argparse
import collections
import ctypes as C
import json
import os
import subprocess
import sys
from pathlib import Path

M = Path(__file__).resolve().parents[2]
PY = sys.executable
STATUS = 0x1FF000
D7_AT = 0x1C0000 + 0x688                # A5+$688+2p: the player's state (chip profile; d3i 2)
F, J, UP, DOWN, LEFT, RIGHT = 0, 8, 4, 5, 6, 7          # RetroPad ids: b = fire, a = pin 9
BN = ["R", "L", "U", "D", "B1", "B2", "B3", "St"]
BIT = {n: 1 << i for i, n in enumerate(BN)}
STICK = {UP: BIT["U"], DOWN: BIT["D"], LEFT: BIT["L"], RIGHT: BIT["R"]}
FAST_HAL, FAST_WRAM = 0x800, 0x16000   # m2.py FAST_CLASSES: HAL (LOADADDR) and WRAM (GAME_WRAM) in the fast block
FIRST, GAP, TAIL = 2400, 80, 5                            # first answer, answer spacing, release tail judged loosely


def w(*names):
    return sum(BIT[n] for n in names)


def name(v):
    return "+".join(n for i, n in enumerate(BN) if v >> i & 1) or "-"


def answers(scheme):
    """[(label, [(ids, from_off, to_off)], kind, expected word, settle frames)]; kinds core / tap / hold."""
    a = [("right", [([RIGHT], 0, 10)], w("R")), ("left", [([LEFT], 0, 10)], w("L")),
         ("up", [([UP], 0, 10)], w("U")), ("down", [([DOWN], 0, 10)], w("D"))]
    if scheme == 3:
        a += [("F", [([F], 0, 10)], w("B1")), ("J", [([J], 0, 10)], w("B2")),
              ("F+J", [([F, J], 0, 10)], w("B1", "B2")), ("down+F", [([DOWN, F], 0, 10)], w("D", "B1"))]
        return [(l, p, "core", e, 2) for l, p, e in a]
    if scheme == 2:
        a = [(l, p, "core", e, 2) for l, p, e in a]
        return a + [("F", [([F], 0, 10)], "core", w("B1"), 4), ("J", [([J], 0, 10)], "core", w("B3"), 4),
                    ("J+right", [([J, RIGHT], 0, 10)], "core", w("R", "B3"), 4),
                    ("F+J", [([F, J], 0, 10)], "core", w("B2"), 2),
                    ("down+F+J", [([DOWN, F, J], 0, 10)], "core", w("D", "B2", "B3"), 2),
                    ("F, J 1 f later", [([F], 0, 10), ([J], 1, 10)], "core", w("B2"), 3),
                    ("F tap 2 f", [([F], 0, 2)], "tap", w("B1"), 0), ("J tap 2 f", [([J], 0, 2)], "tap", w("B3"), 0)]
    a = [(l, p, "core", e, 2) for l, p, e in a]
    return a + [("F", [([F], 0, 10)], "core", w("B1"), 2), ("J", [([J], 0, 8)], "core", w("B2"), 2),
                ("up+F", [([UP, F], 0, 8)], "core", w("U", "B2"), 2),
                ("right+F", [([RIGHT, F], 0, 8)], "core", w("R", "B3"), 2),
                ("left+F", [([LEFT, F], 0, 8)], "core", w("L", "B3"), 2),
                ("down+F", [([DOWN, F], 0, 8)], "core", w("D", "B3"), 2),
                ("down+right+F", [([DOWN, RIGHT, F], 0, 8)], "core", w("D", "B3"), 2),
                ("up+right+F", [([UP, RIGHT, F], 0, 8)], "core", w("R", "U", "B2"), 2),
                ("down+J", [([DOWN, J], 0, 8)], "core", w("D", "B2", "B3"), 2),
                ("left", [([LEFT], 0, 6)], "core", w("L"), 2),
                ("F hold 40 f", [([F], 0, 40)], "hold", w("B2", "B3"), 2)]


def script(scheme, port):
    ev, ans = [[port, [F], 1800, 1806], [port, [F], 1900, 1906], [port, [F], 1910, 2050]], []   # leaves attract, START GAME, the join held (M4 S5; s5c)
    for i, (label, presses, kind, exp, settle) in enumerate(answers(scheme)):
        a = FIRST + i * GAP
        b = a + max(t for _, _, t in presses)
        held = 0
        for ids, f0, f1 in presses:
            ev.append([port, ids, a + f0, a + f1])
            held |= sum(STICK.get(x, 0) for x in ids)
        ans.append({"label": label, "a": a, "b": b, "kind": kind, "exp": exp, "settle": settle, "stick": held})
    return ev, ans


def worker(adf, port, evf, out, frames):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    sys.path.insert(0, str(M / "tools/amiga"))
    from emu import Emu
    ev = json.loads(Path(evf).read_text())
    e = Emu(os.environ.get("INMAP_MODEL", "a1200"), [Path(adf)], {"puae_floppy_speed": "0"})
    e.lib.retro_set_controller_port_device.argtypes = [C.c_uint, C.c_uint]
    e.lib.retro_set_controller_port_device(0, 1)
    e.lib.retro_set_controller_port_device(1, 1)
    e.input_fn = lambda f, p, dev, idx, i: int(any(q == p and i in ids and a <= f < b for q, ids, a, b in ev)) \
        if dev == 1 else 0
    rows, base = [], [None]
    mode = os.environ.get("INMAP_D7")
    if mode == "2":     # M5 s4d1: fast profile: GAME_WRAM moves to the fast block (ST_FBASE = the block + FAST_HAL;
        e.lib.memory_get_word.argtypes, e.lib.memory_get_word.restype = [C.c_uint32], C.c_uint32   # m2.py
        regs, seen, at = (C.c_uint32 * 16).in_dll(e.lib, "regs"), collections.Counter(), [None]  # FAST_CLASSES);
        # read there through PUAE's exported memory_get_word; ST_FBASE 0 (no fast RAM): in place, as chip.

    def on(e):
        if base[0] is None:
            base[0] = e.lib.retro_get_memory_data(2)
        i0, i1 = (int.from_bytes(C.string_at(base[0] + STATUS + 0x84 + k, 2), "big") for k in (0, 2))
        d7 = f"{int.from_bytes(C.string_at(base[0] + D7_AT + 2 * port, 2), 'big'):x}" if mode == "1" else "-"
        if mode == "2" and e.frames_run < FIRST:
            if e.frames_run > 300:
                seen[regs[13]] += 1
        elif mode == "2":
            if at[0] is None:            # once: GAME_WRAM from ST_FBASE, checked against the frame-end A5 seen most
                fb = int.from_bytes(C.string_at(base[0] + STATUS + 0x14, 4), "big")
                gw = fb - FAST_HAL + FAST_WRAM if fb else D7_AT - 0x688
                a5, k = seen.most_common(1)[0]
                at[0] = gw if a5 == gw else 0
                print(f"D7: ST_FBASE ${fb:x}, GAME_WRAM ${gw:x}, A5 mode ${a5:x} ({k} of {sum(seen.values())} frames)"
                      + ("" if at[0] else ": DISAGREE, D7 not logged"), flush=True)
            if at[0] and at[0] == D7_AT - 0x688:
                d7 = f"{int.from_bytes(C.string_at(base[0] + D7_AT + 2 * port, 2), 'big'):x}"
            elif at[0]:
                d7 = f"{e.lib.memory_get_word(at[0] + 0x688 + 2 * port):x}"
        rows.append(f"{e.frames_run}\t{i0:04x}\t{i1:04x}\t{d7}")
    e.run(frames, on)
    Path(out).write_text("frame\tin0\tin1\td7\n" + "\n".join(rows) + "\n")


def judge(tsv, ans, port, frames):
    rows = [l.split("\t") for l in Path(tsv).read_text().splitlines()[1:]]
    word = {int(r[0]): (int(r[1], 16), int(r[2], 16)) for r in rows}
    d7 = {int(r[0]): int(r[3], 16) for r in rows if len(r) > 3 and r[3] != "-"}   # M5 s3: the player's state (chip)
    lo = ans[0]["a"]
    hi0 = {k: word[lo][k] & 0xFF00 for k in (0, 1)}
    bad, n = [], 0

    def act(f, k):
        return ~word[f][k] & 0xFF

    def miss(f, why):
        if len(bad) < 400:
            bad.append(f"f{f} {why}: IN0 {word[f][0]:04x} IN1 {word[f][1]:04x}")
    nxt = {x["a"]: x for x in ans}
    cur = None
    for f in range(lo, frames + 1):
        n += 1
        if any(word[f][k] & 0xFF00 != hi0[k] for k in (0, 1)):
            miss(f, "high byte changed")
        if act(f, 1 - port):
            miss(f, f"other port's word not idle ({name(act(f, 1 - port))})")
        cur = nxt.get(f, cur)
        v = act(f, port)
        if cur is None or f >= cur["b"] + TAIL:
            if v:
                miss(f, f"idle expected, got {name(v)}")
            continue
        x, rel = cur, f - cur["a"]
        loose = x["exp"] | x["stick"]
        if x["kind"] == "core":
            ok = v == x["exp"] if x["settle"] <= rel < x["b"] - x["a"] else v & ~loose == 0
            if not ok:
                miss(f, f"{x['label']}: {name(x['exp'])} expected, got {name(v)}")
        elif x["kind"] == "tap":
            if v & ~loose:
                miss(f, f"{x['label']}: only {name(x['exp'])} allowed, got {name(v)}")
        if f == x["b"] + TAIL - 1:                       # whole-answer checks at its last judged frame
            seq = [act(g, port) for g in range(x["a"], x["b"] + TAIL)]
            if x["kind"] == "tap" and seq.count(x["exp"]) < 2:
                miss(f, f"{x['label']}: {name(x['exp'])} on {seq.count(x['exp'])} frames (>= 2 bodies expected)")
            if x["kind"] == "hold":
                runs = []
                for s in seq:
                    if not runs or runs[-1][0] != s:
                        runs.append([s, 0])
                    runs[-1][1] += 1
                core = runs[1:] if runs[0][0] == 0 else runs[:]
                core = core[:-1] if core and core[-1][0] == 0 else core
                exp = [w("B1"), 0, w("B2", "B3")]
                ok = [r[0] for r in core] == exp and core[1][1] >= 2 and core[2][1] >= 2
                if ok and core[1][1] > 4:                # M5 s3 (d3i 4a): a longer none only while the player cannot act
                    s0 = x["a"] + sum(r[1] for r in runs[:next(i for i, r in enumerate(runs) if r is core[2])])   # B2+B3's first frame
                    back = [g for g in range(x["a"] + 1, s0 + 1) if g in d7 and g - 1 in d7 and d7[g] <= 2 < d7[g - 1]]
                    ok = bool(back) and s0 - back[-1] <= 2
                    n0 = s0 - core[1][1]                 # s3p1 limit 2: D7 > 2 on every none frame past the 4th (the last 2: lag)
                    ok = ok and all(d7.get(g, 0) > 2 for g in range(n0 + 4, s0 - 2))
                if not ok:  # every output >= 2 bodies; none 2..4, or longer while D7 > 2 (pad_sch waits: hal.s pad_sch)
                    miss(f, f"{x['label']}: B1, none 2 bodies, B2+B3 expected, got "
                         + " ".join(f"{name(r[0])}x{r[1]}" for r in runs))
    return len(ans), n, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worker", nargs=4, metavar=("ADF", "PORT", "EV", "OUT"))
    ap.add_argument("--schemes", default="3,2,1")
    ap.add_argument("--out", default=str(M / "build/inmap"))
    ap.add_argument("--adf-dir", help="take sN/chip.adf from here instead of building")
    ap.add_argument("--profile", default="chip", choices=("chip", "fast"))
    ap.add_argument("--frames", type=int, default=0, help="default: the last answer + 100")
    ap.add_argument("--model", default="a1200", help="emulated machine (S13; the workers read INMAP_MODEL)")
    a = ap.parse_args()
    os.environ["INMAP_MODEL"] = a.model
    os.environ.setdefault("INMAP_D7", "1" if a.profile == "chip" else "2")   # M5 s3: chip; s4d1: fast (memory_get_word)
    if a.worker:
        adf, port, evf, out = a.worker
        return worker(adf, int(port), evf, out, a.frames)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sch = [int(s) for s in a.schemes.split(",")]
    adfs = {}
    builds = []
    for s in sch:
        if a.adf_dir:
            adfs[s] = Path(a.adf_dir) / f"s{s}/chip.adf"
            continue
        d = out / f"s{s}"
        d.mkdir(exist_ok=True)
        adfs[s] = d / "chip.adf"
        builds.append(subprocess.Popen([PY, str(M / "tools/build/m2.py"), "--scheme", f"{s},{s}", "--port1",
                                        "joystick", "--profile", a.profile, "--define", "M3_DEBUGPAL=0",
                                        "--force-vbl", "2", "--boot-line", "61", "--out", str(adfs[s])],
                                       cwd=M, stdout=open(d / "build.log", "w"), stderr=subprocess.STDOUT))
    if any(p.wait() for p in builds):
        print("inmap: FAIL (build failed, see", out, "sN/build.log)")
        return 1
    jobs, plan = [], {}
    for s in sch:
        for port in (0, 1):
            ev, ans = script(s, port)
            frames = a.frames or ans[-1]["b"] + 100
            evf, tsv = out / f"s{s}_p{port}_ev.json", out / f"s{s}_p{port}_inputs.tsv"
            evf.write_text(json.dumps(ev))
            plan[s, port] = (ans, tsv, frames)
            jobs.append(subprocess.Popen([PY, __file__, "--frames", str(frames), "--model", a.model,   # s4d1: else a1200
                                          "--worker", str(adfs[s]), str(port),
                                          str(evf), str(tsv)], cwd=M, stdout=open(out / f"s{s}_p{port}.log", "w"),
                                         stderr=subprocess.STDOUT))
    for p in jobs:
        p.wait()
    fail = 0
    for s in sch:
        na = nf = 0
        bad = []
        for port in (0, 1):
            ans, tsv, frames = plan[s, port]
            if not tsv.exists():
                bad.append(f"port {port}: no inputs.tsv (see {out}/s{s}_p{port}.log)")
                continue
            k, n, b = judge(tsv, ans, port, frames)
            na, nf = na + k, nf + n
            bad += [f"port {port} {x}" for x in b]
        print(f"scheme {s}: {na} answers, {nf} frames, {len(bad)} mismatches")
        for x in bad[:12]:
            print("  ", x)
        fail |= bool(bad)
    print("not tested: pin 5 (Button 3 wired, scheme 3): PUAE does not deliver it (s3c 7.4)")
    print("inmap: FAIL" if fail else "inmap: ok")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
