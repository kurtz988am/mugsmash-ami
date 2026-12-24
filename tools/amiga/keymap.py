"""M4 S4 acceptance (docs/m4-design.md 15, S4): every default key, sent by retro_keyboard_event, reaches its IN bit.
Per model (a1200 with the chip playable ADF, a1200f1 with the fast one) a headless PUAE run (turbo floppy) presses
a script of keys and logs IN0 / IN1 (status +$84), the unexpected-interrupt count (status +$5C) and the players byte
on every frame. The script: Return at FIRST-40 (leaves attract, M4 S5), Return at FIRST-20 (START GAME: the join screen, M4 S5), Return at FIRST held 140 frames (the join; the countdown 4 times
as fast: bit 7 from a+"on" = its end + the latch, "win" frames for the players byte; s5c); the HAL's Start rule gives
Start, IN0 bit 7, and a 1P game), Tab 800 frames later (after stage 1's title card and load, where the game polls no Start; s5c2) (player 2 out in a running 1P game: IN1 bit 7, a join); then, with
both players in, each of the 14 stick / button keys held HOLD frames, GAP apart; then 4 keys pressed in one frame.
Frame f's keys are sent before frame f runs. FIRST = the frame the HAL comes up + LEAD (halup; s9m). Judged: a key's bit is set by frame a+1 (2 frames run) and every frame up
to its release b-1; clear by frame b+1; no other bit of either IN word set from FIRST to the end outside an answer;
high bytes constant; status +$5C 0 on every frame. The two Start keys: the Start rule (8.2) holds Start (bit 7) from
the new press until the player is in, so bit 7 must be set by frame a+1, the players byte (chip: work RAM +$1A9; fast:
ST_FPEEK+6) must reach 1, then 3, within 20 frames of the press, and bit 7 must be clear 2 frames after that.
Usage: keymap.py [--models a1200,a1200f1] [--out DIR] [--adf-dir DIR (chip.adf, fast.adf)]
Prints per model "keymap MODEL: N keys, K frames, X mismatches", then "keymap: ok" or "keymap: FAIL"."""
import argparse
import ctypes as C
import json
import os
import subprocess
import sys
from pathlib import Path

M = Path(__file__).resolve().parents[2]
PY = sys.executable
STATUS = 0x1FF000
PROFILE = {"a1200": "chip", "a1200f1": "fast", "a1200f": "fast", "a1200_060": "fast"}
# (name, RETROK code, IN word 0/1, bit); bit 7 = Start (only through the Start rule)
KEYS = [("Right", 275, 0, 0), ("Left", 276, 0, 1), ("Up", 273, 0, 2), ("Down", 274, 0, 3), ("RAlt", 307, 0, 4),
        ("RShift", 303, 0, 5), ("RAmiga", 312, 0, 6), ("Return", 13, 0, 7),
        ("D", 100, 1, 0), ("A", 97, 1, 1), ("W", 119, 1, 2), ("X", 120, 1, 3), ("LShift", 304, 1, 4),
        ("LAlt", 308, 1, 5), ("Ctrl", 306, 1, 6), ("Tab", 9, 1, 7)]
LEAD, HOLD, GAP, TAIL, UPMAX = 150, 10, 40, 100, 4000
FOUR = ["Up", "RShift", "D", "Ctrl"]


def halup(in0s):
    """s9m: the frame the HAL comes up: the first frame after the boot's zero IN0 word with IN0 <> 0 (None: not up).
    FIRST = it + LEAD (not a fixed frame from power-on: the m2p store set's chip boot brings the HAL up 64 frames
    later, and a first Return before the game's RAM clear is dropped; s9k). The menu draws ~70 frames after HAL up."""
    zero = False
    for f, v in enumerate(in0s):
        zero |= v == 0
        if zero and v:
            return f
    return None


def script(FIRST):
    """[{label, keys: [(code, word, bit)], a, b, players}]"""
    k = {n: (c, w, b) for n, c, w, b in KEYS}
    ans = [{"label": "Return (leaves attract)", "keys": [k["Return"]], "a": FIRST - 40, "b": FIRST - 34},
           {"label": "Return (START GAME)", "keys": [k["Return"]], "a": FIRST - 20, "b": FIRST - 14},
           {"label": "Return (join, held)", "keys": [k["Return"]], "a": FIRST, "b": FIRST + 190, "players": 1,
            "on": 174, "win": 210},   # s10i2: + the start screen's 50-frame hold;   # s5c: (500 - 19) / 4 = 121 bodies to the countdown's end, + the latch, + 1
           {"label": "Tab", "keys": [k["Tab"]], "a": FIRST + 800, "b": FIRST + 806, "players": 3}]
    t = FIRST + 900
    for n, c, w, b in KEYS:
        if b != 7:
            ans.append({"label": n, "keys": [(c, w, b)], "a": t, "b": t + HOLD})
            t += GAP
    ans.append({"label": "4 in one frame (" + "+".join(FOUR) + ")", "keys": [k[n] for n in FOUR], "a": t, "b": t + HOLD})
    return ans


def worker(model, adf, out):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    sys.path.insert(0, str(M / "tools/amiga"))
    from emu import Emu
    ans, frames, in0s = [], UPMAX, []   # no keys until the HAL is up; then script(HAL up + LEAD)
    e = Emu(model, [Path(adf)], {"puae_floppy_speed": "0"})
    L = e.lib
    L.retro_keyboard_event.restype = None
    L.retro_keyboard_event.argtypes = [C.c_bool, C.c_uint, C.c_uint32, C.c_uint16]
    L.retro_get_memory_data.restype = C.c_void_p
    base, down, rows, f = None, set(), [], -1

    def rd(a, n):
        return int.from_bytes(C.string_at(base + a, n), "big")
    while f + 1 < frames:
        f += 1
        now = {c for x in ans if x["a"] <= f < x["b"] for c, _, _ in x["keys"]}
        for c in sorted(now ^ down):
            L.retro_keyboard_event(c in now, c, 0, 0)
        down = now
        e.run(1)
        if base is None:
            base = L.retro_get_memory_data(2)
        if PROFILE[model] == "chip":
            pl = rd(0x1C01A9, 1)
        else:
            pl = rd(STATUS + 0xFAE, 1) if C.string_at(base + STATUS + 0xFA8, 4) == b"PEEK" else 255
        in0s.append(rd(STATUS + 0x84, 2))
        if not ans and halup(in0s) is not None:
            ans = script(f + LEAD)
            frames = ans[-1]["b"] + TAIL
        rows.append(f"{f}\t{in0s[-1]:04x}\t{rd(STATUS + 0x86, 2):04x}\t{rd(STATUS + 0x5C, 4)}\t{pl}")
    Path(out).write_text("frame\tin0\tin1\tunexp\tplayers\n" + "\n".join(rows) + "\n")


def judge(tsv):
    rows = [l.split("\t") for l in Path(tsv).read_text().splitlines()[1:]]
    r = {int(x[0]): (int(x[1], 16), int(x[2], 16), int(x[3]), int(x[4])) for x in rows}
    up, frames = halup([r[f][0] for f in range(len(r))]), len(r)
    if up is None:
        return 0, 0, [f"HAL not up in {frames} frames"], [0, 0], None
    FIRST = up + LEAD
    ans, bad, lat = script(FIRST), [], [0, 0]
    if frames < ans[-1]["b"] + TAIL:
        return len(ans), 0, [f"tsv ends at f{frames - 1}"], lat, up

    def miss(f, why):
        if len(bad) < 400:
            bad.append(f"f{f} {why}: IN0 {r[f][0]:04x} IN1 {r[f][1]:04x}")
    hi = (r[FIRST][0] & 0xFF00, r[FIRST][1] & 0xFF00)
    for x in ans:   # end = the release; a Start answer: the later of it and the frame the players byte arrives
        pf = next((f for f in range(x["a"], x["a"] + x.get("win", 20)) if r[f][3] == x["players"]), x["b"]) if "players" in x else 0
        x["end"], x["set"] = max(x["b"], pf), pf or x["b"]   # set: bit held up to here (Start: until the player is in)
    for f in range(frames):
        if r[f][2]:
            miss(f, f"status +$5C = {r[f][2]}")
    for f in range(FIRST, frames):
        if (r[f][0] & 0xFF00, r[f][1] & 0xFF00) != hi:
            miss(f, "high byte changed")
        act = (~r[f][0] & 0xFF, ~r[f][1] & 0xFF)
        cur = next((x for x in ans if x["a"] <= f < x["end"] + 2), None)
        allow = [0, 0]
        for _, w, b in (cur["keys"] if cur else []):
            allow[w] |= 1 << b
        for w in (0, 1):
            if act[w] & ~allow[w]:
                miss(f, f"IN{w} bits {act[w] & ~allow[w]:02x} not expected ({cur['label'] if cur else 'idle'})")
        if cur:
            for _, w, b in cur["keys"]:
                on = act[w] >> b & 1
                if cur["a"] + cur.get("on", 1) <= f < cur["set"] and not on:
                    miss(f, f"{cur['label']}: IN{w} bit {b} not set")
                if f == cur["end"] + 1 and on:
                    miss(f, f"{cur['label']}: IN{w} bit {b} not clear 2 frames after the release")
    for x in ans:
        for _, w, b in x["keys"]:
            fo = next((f for f in range(x["a"], x["b"] + 2) if ~r[f][w] >> b & 1), None)
            ff = next((f for f in range(x["end"], x["end"] + 40) if not ~r[f][w] >> b & 1), None)
            if fo is not None and "win" not in x:   # s5c: the join's Start comes at the countdown's end
                lat[0] = max(lat[0], fo - x["a"] + 1)
            if ff is not None and "win" not in x:
                lat[1] = max(lat[1], ff - x["end"] + 1)
        if "players" in x:
            got = [r[f][3] for f in range(x["a"], x["a"] + x.get("win", 20))]
            if x["players"] not in got:
                miss(x["a"], f"{x['label']}: players byte {x['players']} not reached in 20 frames (got {sorted(set(got))})")
    return len(ans), frames - FIRST, bad, lat, up


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--worker", nargs=3, metavar=("MODEL", "ADF", "OUT"))
    ap.add_argument("--models", default="a1200,a1200f1")
    ap.add_argument("--out", default=str(M / "build/keymap"))
    ap.add_argument("--adf-dir", help="take chip.adf / fast.adf from here instead of building")
    a = ap.parse_args()
    ans = script(0)   # the keys only (the frames come from each run's HAL up)
    if a.worker:
        return worker(a.worker[0], a.worker[1], a.worker[2])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    models = a.models.split(",")
    adfs, builds = {}, []
    for m in models:
        p = PROFILE[m]
        adfs[m] = Path(a.adf_dir or out) / f"{p}.adf"
        if not a.adf_dir:
            builds.append(subprocess.Popen([PY, str(M / "tools/build/m2.py"), "--profile", p, "--define",
                                            "M3_DEBUGPAL=0", "--force-vbl", "2", "--boot-line", "61", "--out",
                                            str(adfs[m])], cwd=M, stdout=open(out / f"build_{p}.log", "w"),
                                           stderr=subprocess.STDOUT))
    if any(p.wait() for p in builds):
        print("keymap: FAIL (build failed, see", out, "build_*.log)")
        return 1
    jobs = [subprocess.Popen([PY, __file__, "--worker", m, str(adfs[m]), str(out / f"{m}.tsv")], cwd=M,
                             stdout=open(out / f"{m}.log", "w"), stderr=subprocess.STDOUT) for m in models]
    for p in jobs:
        p.wait()
    fail = 0
    for m in models:
        tsv = out / f"{m}.tsv"
        if not tsv.exists():
            print(f"keymap {m}: no tsv (see {out}/{m}.log)")
            fail = 1
            continue
        n, k, bad, lat, up = judge(tsv)
        nk = len({c for x in ans for c, _, _ in x["keys"]})
        print(f"keymap {m}: {nk} keys, {k} frames, {len(bad)} mismatches (latency: on <= {lat[0]}, off <= {lat[1]} "
              f"frames; {n} answers; HAL up f{up}, FIRST f{up + LEAD if up is not None else None})")
        for x in bad[:12]:
            print("  ", x)
        fail |= bool(bad)
    print("keymap: FAIL" if fail else "keymap: ok")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
