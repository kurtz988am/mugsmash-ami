"""M4 CD32 step acceptance (docs/m4-design.md 19 Q7, 8.7): PUAE's CD32 pad (libretro device 517) in port 2 and then
in port 1 gives the expected IN word for each of its 7 buttons and 4 directions on every frame of the answer and no
other bit, and a plain stick (device 1) in the other port keeps its words. Builds the playable ADF (m2.py --scheme 1,1
--port1 joystick, M3_DEBUGPAL=0) or takes --adf, then two headless PUAE runs (a1200, turbo floppy): libretro port 0
= Amiga port 2 = IN0, port 1 = Amiga port 1 = IN1. Script: port 0 f1800 (leaves attract, M4 S5), start presses (port 0 f1899 START GAME, port 0 f1909-2048 the join held:
the countdown 4 times as fast, s5c; port 1 f1950 player 2 joins on the join screen: S11, an in-game press in the intro expires after 50 vblanks), the pad's 11
answers from f2600 (80 apart, 10 frames), then the stick's 6 (fire, pin 9, 4 directions). Judged on every frame from
f2600 (port 1's join latch, St, ends by f2482: the game polls Start from stage 1's play on, s5c2) like inmap.py: inside an answer the expected word from its settle frame a + 3 on (SETTLE 3 since s6c: PUAE false pad, sub-frame phase; before it and in the release tail
only sub-words of it), between answers the idle word, both ports, the high bytes constant. PUAE artifact
(c32b note 2): after the first input the core makes the stick's port a CD32 pad too, so that port skips pad_sch
and its scheme state goes stale: a stick answer's onset / tail frames off its word while the core has a pad on
the stick's port are counted apart ("PUAE false pad"), not as mismatches; inside the answer it is judged strictly. Mapping (c32a, c32b): red
(B) B1, blue (A) B2, yellow (X) B3, green (Y) B2+B3, Play (START) St, shoulders (L, R) nothing. Also prints, per run,
the frames on which the pad port's SET_PAD bit was clear after it was first set (failed pad reads; c32c note 1).
Usage: cd32.py [--out DIR] [--adf ADF] [--frames F]. Prints "cd32 pad in port P: N answers, K frames, X mismatches"
per port, then "cd32: ok" or "cd32: FAIL"."""
import argparse
import ctypes as C
import json
import os
import subprocess
import sys
from pathlib import Path

M = Path(__file__).resolve().parents[2]
PY = sys.executable
STATUS, SET_BASE, SET_PAD = 0x1FF000, 0x180008, 39       # status (IN0/IN1 at +$84), hal.s settings base, SET_PAD
BN = ["R", "L", "U", "D", "B1", "B2", "B3", "St"]
BIT = {n: 1 << i for i, n in enumerate(BN)}
FIRST, GAP, LEN, TAIL, SETTLE = 2600, 80, 10, 5, 3  # s6c: SETTLE 3 (lead default; the A/B in build/perf/m4b/s6c_note.md 1)
PAD = [("B red", 0, "B1"), ("A blue", 8, "B2"), ("X yellow", 9, "B3"), ("Y green", 1, "B2+B3"), ("L shoulder", 10, ""),
       ("R shoulder", 11, ""), ("START Play", 3, "St"), ("up", 4, "U"), ("down", 5, "D"), ("left", 6, "L"),
       ("right", 7, "R")]
STICK = [("stick fire", 0, "B1"), ("stick pin 9", 8, "B2"), ("stick up", 4, "U"), ("stick down", 5, "D"),
         ("stick left", 6, "L"), ("stick right", 7, "R")]
DIRS = {4: BIT["U"], 5: BIT["D"], 6: BIT["L"], 7: BIT["R"]}


def w(s):
    return sum(BIT[n] for n in s.split("+") if n)


def name(v):
    return "+".join(n for i, n in enumerate(BN) if v >> i & 1) or "-"


def script(pad):
    """pad = the pad's libretro port; returns events [[port, [ids], from, to]] and answers."""
    ev, ans = [[0, [0], 1800, 1806], [0, [0], 1899, 1905], [0, [0], 1909, 2049], [1, [0], 1950, 1956]], []   # attract, START GAME, join held (s5c); S11: P2 joins on the join screen (an intro press expires, s11i2)
    plan = [(lb, r, e, pad) for lb, r, e in PAD] + [(lb, r, e, 1 - pad) for lb, r, e in STICK]
    for i, (label, rid, exp, port) in enumerate(plan):
        a = FIRST + i * GAP
        ev.append([port, [rid], a, a + LEN])
        ans.append({"label": label, "port": port, "a": a, "b": a + LEN, "exp": w(exp), "stick": DIRS.get(rid, 0)})
    return ev, ans


def worker(adf, pad, evf, out, frames):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    sys.path.insert(0, str(M / "tools/amiga"))
    from emu import Emu
    ev = json.loads(Path(evf).read_text())
    e = Emu("a1200", [Path(adf)], {"puae_floppy_speed": "0"})
    e.lib.retro_set_controller_port_device.argtypes = [C.c_uint, C.c_uint]
    for p in (0, 1):
        e.lib.retro_set_controller_port_device(p, 517 if p == pad else 1)
    e.input_fn = lambda f, p, dev, idx, i: int(any(q == p and i in ids and a <= f < b for q, ids, a, b in ev)) \
        if dev == 1 else 0
    rows, base = [], [None]
    ce = (C.c_int * 2).in_dll(e.lib, "cd32_pad_enabled")    # the core's pad flag per uae port (0 = Amiga 1)

    def on(e):
        if base[0] is None:
            base[0] = e.lib.retro_get_memory_data(2)
        i0, i1 = (int.from_bytes(C.string_at(base[0] + STATUS + 0x84 + k, 2), "big") for k in (0, 2))
        sp = C.string_at(base[0] + SET_BASE + SET_PAD, 1)[0]
        rows.append(f"{e.frames_run}\t{i0:04x}\t{i1:04x}\t{sp:02x}\t{ce[0]}{ce[1]}")
    e.run(frames, on)
    Path(out).write_text("frame\tin0\tin1\tset_pad\tcde01\n" + "\n".join(rows) + "\n")


def judge(tsv, ans, frames):
    rows = [l.split("\t") for l in Path(tsv).read_text().splitlines()[1:]]
    word = {int(r[0]): (int(r[1], 16), int(r[2], 16)) for r in rows}
    pads = [int(r[3], 16) for r in rows]
    ce = {int(r[0]): r[4] for r in rows}
    art = []
    hi0 = {k: word[FIRST][k] & 0xFF00 for k in (0, 1)}
    bad, n = [], 0
    for f in range(FIRST, frames + 1):
        n += 1
        if any(word[f][k] & 0xFF00 != hi0[k] for k in (0, 1)):
            bad.append(f"f{f} high byte changed")
        for k in (0, 1):
            v = ~word[f][k] & 0xFF
            cur = [x for x in ans if x["port"] == k and x["a"] <= f < x["b"] + TAIL]
            if not cur:
                if v:
                    bad.append(f"f{f} IN{k}: idle expected, got {name(v)}")
                continue
            x = cur[0]
            if x["a"] + SETTLE <= f < x["b"]:
                if v != x["exp"]:
                    bad.append(f"f{f} IN{k} {x['label']}: {name(x['exp'])} expected, got {name(v)}")
            elif v & ~(x["exp"] | x["stick"]):
                (art if x["label"].startswith("stick") and ce[f][1 - k] == "1" else bad).append(f"f{f} IN{k} {x['label']}: only {name(x['exp'])} allowed, got {name(v)}")
    return n, bad, pads, art


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worker", nargs=4, metavar=("ADF", "PAD", "EV", "OUT"))
    ap.add_argument("--out", default=str(M / "build/cd32"))
    ap.add_argument("--adf", help="take this ADF instead of building")
    ap.add_argument("--frames", type=int, default=0, help="default: the last answer + 100")
    a = ap.parse_args()
    if a.worker:
        adf, pad, evf, out = a.worker
        return worker(adf, int(pad), evf, out, a.frames)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    adf = Path(a.adf) if a.adf else out / "chip.adf"
    if not a.adf and subprocess.run([PY, str(M / "tools/build/m2.py"), "--scheme", "1,1", "--port1", "joystick",
                                     "--define", "M3_DEBUGPAL=0", "--force-vbl", "2", "--boot-line", "61", "--out",
                                     str(adf)], cwd=M, stdout=open(out / "build.log", "w"),
                                    stderr=subprocess.STDOUT).returncode:
        print("cd32: FAIL (build failed, see", out / "build.log", ")")
        return 1
    jobs, plan = [], {}
    for pad in (0, 1):
        ev, ans = script(pad)
        frames = a.frames or ans[-1]["b"] + 100
        evf, tsv = out / f"pad{pad}_ev.json", out / f"pad{pad}_inputs.tsv"
        evf.write_text(json.dumps(ev))
        plan[pad] = (ans, tsv, frames)
        jobs.append(subprocess.Popen([PY, __file__, "--frames", str(frames), "--worker", str(adf), str(pad), str(evf),
                                      str(tsv)], cwd=M, stdout=open(out / f"pad{pad}.log", "w"),
                                     stderr=subprocess.STDOUT))
    for p in jobs:
        p.wait()
    fail = 0
    for pad in (0, 1):
        ans, tsv, frames = plan[pad]
        port = 2 - pad
        if not tsv.exists():
            print(f"cd32 pad in port {port}: no inputs.tsv (see {out}/pad{pad}.log)")
            fail = 1
            continue
        n, bad, pads, art = judge(tsv, ans, frames)
        bit = 1 << pad                                   # SET_PAD bit 0 = port 2 (libretro 0), bit 1 = port 1
        first = next((i for i, s in enumerate(pads) if s & bit), None)
        clear = sum(1 for s in pads[first:] if not s & bit) if first is not None else len(pads)
        print(f"cd32 pad in port {port}: {len(ans)} answers, {n} frames, {len(bad)} mismatches "
              f"(SET_PAD bit clear on {clear} frames after its first set; PUAE false pad: {len(art)} stick onset/tail frames)")
        for x in art[:4]:
            print("   (PUAE false pad)", x)
        for x in bad[:12]:
            print("  ", x)
        fail |= bool(bad)
    print("cd32: FAIL" if fail else "cd32: ok")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
