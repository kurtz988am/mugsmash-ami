#!/usr/bin/env python3
"""M2 playable test (T7): drive the playable ADF headless with a scripted joystick, from the start
screen through stage-1 play to the game over and the name entry, and fail if the picture is wrong
or the tile store lacks a tile the game shows.

  tools/.venv/bin/python tools/amiga/m2play.py [--adf build/m2/mugsmash-m2.adf] [--frames 15000]
                                               [--out build/m2/play] [--check-every 250]
                                               [--scan-every 5] [--png]
  tools/.venv/bin/python tools/amiga/m2play.py --boot-time [--adf A] [--frames 4500] [--out build/m2/boot]

Why: the acceptance scenarios replay recorded inputs, and the replay builds use the scenarios' own
tile stores or the m2 set, whose --verify covers only the tiles the scenarios' captures show. Free
play reaches screens no recording showed; T7's verification found the name entry drawing letters
that the m2 set lacked, and the renderer left them out without a trace. This test plays the
playable build itself.

Input script (port 2 joystick; m2.md 9): idle 1,500 frames after the HAL starts (the playable
build's default coinage, M4 S5), then tap fire every 150 frames until a player is in the game: the
first tap in attract (about f1825) leaves it (the HAL writes the credits, design 9.2), the next (about
f1975) selects START GAME on the menu (M4 S5: the join screen); fire held from about f1990 for 160 frames joins
player 1 and runs the join screen's countdown 4 times as fast (s5c2: the game starts about f2125); 450 frames later walk right with punches until +2,600,
walk left until +3,000, then walk right again with up and down moves until the end; after the
start no presses while player 1 is out (his state word P1STATE 0 or 4, the HAL's Start rule), so
a press does not continue the game (a fast build with the work RAM moved presses on). The HAL's
start and the game's start are detected on a 25-frame grid, as in the script of the final M2
verification (build/verify/m2/final/scripts/myplay.py), so the default run replays that run
exactly: the player is beaten in stage 1, and the game over and the name entry show letters that
the m2 set lacked before T7 (emulated, deterministic). The play depends on the frame at which the
game starts, so a build whose boot takes a different time plays a different (equally valid) game.

Checks (emulated A1200, PUAE, turbo floppy):
  - every --scan-every frames once the HAL runs: r_stats RT_DECMISS (gfx_decode answers "not in
    the store", src/hal/m2api.i) must stay 0, and every non-blank sprite tile of the shown export
    slot's piece list must be in the store directory in chip RAM (stores.Reader; a cross-check
    that also sees tiles the renderer has not asked for yet);
  - every --check-every frames: the renderer self-check (m2check rule cur, then best) must be
    exact (the screenshot equals the export slot on screen); before the game's start too (M4 S2,
    design 13.2): a checked frame with an export slot is judged, the summary's pre_start line says
    "pre-start judged N, failed M" (frames before r_init's first commit are not checkable, not judged);
    --plant-prestart inverts a 16x16 block at the screen's centre in the screenshots of those frames
    (the planted fault: the run must FAIL);
  - no crash ('CRSH' in the status block), no unexpected interrupt, and the game must start.
The summary also lists the sprite tiles of pages 0-3 (fonts and HUD, stores.STATIC_SPR_HUD) that
the run showed, a measure of how much of the text the run exercised.
Exit 0 = PASS. OUT/summary.json holds the verdict and the counts; OUT/checks.json the checked
frames; OUT/scan.json the frames with missing tiles; with --png the checked frames' screenshots.
No ROM content is written outside OUT (under build/).

--model M: the emulated machine (an emu.py model: a1200, a1200f1, a1200f, a1200_060, ...); default the profile's
(chip: a1200, fast: a1200f). The summary records model and machine. --mode auto (default) picks rgbself for an
M3_DEBUGPAL=0 build (its X.json "defines"; m2.py --all's playable job, M4 D11), else pen.

Script files (--script F.json, M4 S2): {"builtin": true, "events": [...]}. builtin (default true) keeps the script
above on libretro port 0 (Amiga port 2); false drops it. Each event holds for `frames` frames (default 1) from
`from`, counted from `at`: "frame" (the run's frame), "hal" (the HAL's start; the default) or "start" (the game's
start; no event before it), both as detected on the 25-frame grid above. A joystick event:
{"at": "start", "from": 100, "frames": 6, "port": 1, "press": ["right", "b"]}: port 0 or 1 = libretro port =
Amiga port 2 or 1; press = RetroPad names (PAD_IDS: b = fire 1, a = fire 2, up, down, left, right, ...) or ids;
an id answered by the built-in script or any event is 1. A key event: {"at": "hal", "from": 1600, "frames": 3,
"key": "space"}: an int RETROK_* code, one character or a KEY_CODES name; pressed with retro_keyboard_event
before the frame's run, released after its last frame. OUT/inputs.tsv: one row per frame after its run: the
frame, the frame from the HAL's start, the status block's ST_VBL (+$08), ST_IN01 (+$84) and ST_IN23 (+$88) in
hex, the RetroPad ids answered 1 on ports 0 and 1 (hex masks, bit = id) and the keys held.

--boot-time measures the boot instead: no input and no checks, the ADF from power-on at the real
floppy speed (the wrapper's defaults, emu.BASE_OPTIONS: puae_floppy_speed 100 = the drive's own
speed, cycle-exact CPU, no immediate blits; the test above and the harness runs use turbo, 0).
Frames are counted from power-on; seconds are frames / 50. The events, each the first frame at
which chip RAM or the picture shows it:
  bootblock    the ADF's first 64 bytes are somewhere in chip RAM: Kickstart has read the bootblock;
  load_first / load_last   the first / last 64 bytes of the bootblock's read (the build report
               next to the ADF, X.json: adf_manifest) are somewhere in chip RAM;
  hal          the status block's magic: the HAL runs, the unpacking of the blobs starts;
  unpack_end   the last frame before the game's entry at which a blob's destination changed (the
               report's blobs; CRC per frame; per blob the first and the last such frame);
  game_entry   the HAL has jumped to the game's reset entry (ST_BOOTFR set);
  first_body   the game's first vblank body has run (ST_VBL >= 1);
  first_commit the renderer has shown its first render;
  first_picture / full_picture   from the first commit, the screenshot holds more than one
               colour / at least 16 colours.
OUT/boot.json: the events, the phases between them, the blobs' unpacking, the core options in
force, the changes of the screenshot's colour count; OUT/first_picture.png and full_picture.png.
Exit 0 if a picture came.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("tools/amiga", "tools/build", "tools/analysis", "tools/assets", "tools"):
    sys.path.insert(0, str(ROOT / p))

STATUS = 0x1FF000
PLAYERS = 0x1C01A9           # game work RAM: player-in-game byte (0 or $FF: none), as T6's smoke test
BGX = 0x1C0192               # game work RAM: BG scroll X (word)
P1STATE = 0x1C0588           # game work RAM: player 1's state word (0 or 4: out; hal.s pad_player)
FPEEK = STATUS + 0xFA8       # fast builds with the work RAM moved (hal.s ST_FPEEK): 'PEEK', w BGX, b players


def game_peek(ram: bytes) -> tuple[int, int]:
    """(players byte, BG scroll X): of the moved work RAM, as the HAL copies it into the status block each
    VBL, when that copy is there; else at the work RAM's chip addresses."""
    if ram[FPEEK:FPEEK + 4] == b"PEEK":
        return ram[FPEEK + 6], struct.unpack_from(">H", ram, FPEEK + 4)[0]
    return ram[PLAYERS], struct.unpack_from(">H", ram, BGX)[0]
# libretro RetroPad ids (PUAE joystick: B = fire 1, A = fire 2)
B, UP, DOWN, LEFT, RIGHT, A = 0, 4, 5, 6, 7, 8


MODEL = {"chip": "a1200", "fast": "a1200f"}      # emulated machine per build profile (m2.py --profile)


def fast_state(ram: bytes, model: str) -> dict:
    """Where a fast-profile build's HAL runs (m2run.py fast_state)."""
    sys.path.insert(0, str(ROOT / "tools/build"))
    import m2run
    return m2run.fast_state(ram, model)


def u32(r: bytes, a: int) -> int:
    return struct.unpack_from(">I", r, a)[0]


class Script:
    """The joystick script (module doc). hal / started are set by the main loop."""

    def __init__(self):
        self.hal: int | None = None
        self.started: int | None = None
        self.over: int | None = None
        self.out = False                   # player 1 out after the start (set by the main loop)

    def __call__(self, frame: int, port: int, device: int, index: int, ident: int) -> int:
        if port != 0 or device != 1 or self.hal is None:
            return 0
        if self.started is None:
            t = frame - self.hal - 1500     # s5a2: every 150: about f1825 leaves attract, f1975 START GAME
            if ident == B and 315 <= t < 525:   # s10x3: + 50 (the start's hold, HOLD_T): fire still down at the game's
                return 1                    # s5c2: fire held from about f1990: the join, the countdown 4x   start (title card skip, A5+$1D4) as before S10
            t += 1 if t >= 299 else 0       # s5b2: the f1975 tap on 1 frame early (the menu's START GAME, module doc)
            return 1 if ident == B and t >= 0 and t % 150 < 6 else 0
        t = frame - self.started
        if t < 450 or self.out:
            return 0
        ph = "R" if t < 2600 else "L" if t < 3000 else "R2"
        if ident == RIGHT:
            return 1 if ph in ("R", "R2") and (t // 160) % 5 != 4 else 0
        if ident == LEFT:
            return 1 if ph == "L" else 0
        if ident == UP:
            return 1 if ph == "R2" and (t // 100) % 4 == 1 else 0
        if ident == DOWN:
            return 1 if ph == "R2" and (t // 100) % 4 == 3 else 0
        if ident == B:
            return 1 if t % 30 < 5 else 0
        return 0


PAD_IDS = {"b": 0, "y": 1, "select": 2, "start": 3, "up": 4, "down": 5, "left": 6, "right": 7, "a": 8, "x": 9,
           "l": 10, "r": 11, "l2": 12, "r2": 13, "l3": 14, "r3": 15}      # libretro RetroPad ids
KEY_CODES = {"backspace": 8, "tab": 9, "return": 13, "escape": 27, "space": 32, "delete": 127, "up": 273,
             "down": 274, "right": 275, "left": 276, "help": 277, "rshift": 303, "lshift": 304, "rctrl": 305,
             "lctrl": 306, "ralt": 307, "lalt": 308, **{f"f{i}": 281 + i for i in range(1, 11)}}   # libretro RETROK_*


def key_code(k) -> int:
    """A --script key: an int (RETROK_* code), one character (its lower-case code) or a KEY_CODES name."""
    if isinstance(k, int):
        return k
    return ord(k.lower()) if len(k) == 1 else KEY_CODES[k.lower()]


class Inputs:
    """The run's inputs: today's built-in port-0 script (Script) and the --script file's events (module doc,
    "Script files"). Records, per frame, the RetroPad ids answered 1 per libretro port (bit = id)."""

    def __init__(self, builtin: Script, spec: dict | None):
        self.sc = builtin
        spec = spec or {}
        self.builtin = spec.get("builtin", True)
        self.pads, self.keys = [], []          # [anchor, first, end, port, ids mask] / [anchor, first, end, code]
        for ev in spec.get("events", []):
            at, f0 = ev.get("at", "hal"), int(ev["from"])
            if at not in ("frame", "hal", "start"):
                raise ValueError(f"--script: 'at' must be frame, hal or start: {ev}")
            f1 = f0 + int(ev.get("frames", 1))
            if "key" in ev:
                self.keys.append([at, f0, f1, key_code(ev["key"])])
            else:
                port = int(ev.get("port", 0))
                if port not in (0, 1):
                    raise ValueError(f"--script: port must be 0 or 1 (libretro): {ev}")
                ids = [PAD_IDS[p] if isinstance(p, str) else int(p) for p in ev["press"]]
                self.pads.append([at, f0, f1, port, sum(1 << i for i in ids)])
        self.mask = {0: 0, 1: 0}              # answered this frame (reset by the main loop)
        self.down: set[int] = set()            # keys held now

    def _rel(self, at: str, frame: int) -> int | None:
        base = 0 if at == "frame" else self.sc.hal if at == "hal" else self.sc.started
        return None if base is None else frame - base

    def __call__(self, frame: int, port: int, device: int, index: int, ident: int) -> int:
        v = self.sc(frame, port, device, index, ident) if self.builtin else 0
        if not v and device == 1 and port in (0, 1):
            for at, f0, f1, p, m in self.pads:
                t = self._rel(at, frame)
                if p == port and t is not None and f0 <= t < f1 and m >> ident & 1:
                    v = 1
                    break
        if v and port in (0, 1) and ident < 16:
            self.mask[port] |= 1 << ident
        return v

    def keys_now(self, frame: int) -> set[int]:
        out = set()
        for at, f0, f1, c in self.keys:
            t = self._rel(at, frame)
            if t is not None and f0 <= t < f1:
                out.add(c)
        return out


def boot_time(a) -> int:
    """--boot-time (module doc)."""
    import hashlib
    import re
    import zlib

    import emu
    import numpy as np
    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    rep = json.loads(a.adf.with_suffix(".json").read_text())
    man = rep["adf_manifest"]
    off, n = man["payload_offset"], man["payload_length"]
    adf = a.adf.read_bytes()
    marks = {"bootblock": adf[:64], "load_first": adf[off:off + 64], "load_last": adf[off + n - 64:off + n]}
    # the blobs' destinations (without the vector table, which the HAL writes): [name, start, end, crc, first, last]
    blobs = [[b["name"], max(int(b["dest"].lstrip("$"), 16), 0x400), int(b["dest"].lstrip("$"), 16) + b["unpacked"],
              None, None, None] for b in rep.get("blobs", [])]
    log_fd = emu._quiet_fds(out / "core.log")
    e = emu.Emu(a.model, [a.adf], {})                # emu.BASE_OPTIONS as they are: no turbo
    ev: dict[str, int] = {}
    colours: list[list[int]] = []                      # [frame, colours] at each change, from the HAL's start
    ncol, last_frame = 0, 0
    for f in range(1, a.frames + 1):
        e.run(1)
        last_frame = f
        ram = e.chip_ram()
        if "hal" not in ev:
            for k, m in marks.items():
                if k not in ev and ram.find(m) >= 0:
                    ev[k] = f
            if ram[STATUS:STATUS + 4] != b"MUG1":
                continue
            ev["hal"] = f
        if "game_entry" not in ev:
            for b in blobs:
                c = zlib.crc32(ram[b[1]:b[2]])
                if b[3] is not None and c != b[3]:
                    b[4], b[5] = b[4] or f, f
                b[3] = c
            if u32(ram, STATUS + 0x80):                # ST_BOOTFR
                ev["game_entry"] = f
                ev["hal_frames_at_game_entry"] = u32(ram, STATUS + 0x80)
        else:
            if "first_body" not in ev and u32(ram, STATUS + 8) >= 1:
                ev["first_body"] = f
            ex = u32(ram, STATUS + 0x10)               # ST_EXPORT; EX_COMMITS at +160 (m2api.i)
            if "first_commit" not in ev and 0 < ex < len(ram) - 164 and u32(ram, ex + 160):
                ev["first_commit"] = f
        img = e.screenshot().astype(np.uint32)
        k = int(np.unique(img[:, :, 0] << 16 | img[:, :, 1] << 8 | img[:, :, 2]).size)
        if k != ncol:
            ncol = k
            if len(colours) < 400:
                colours.append([f, k])
        if "first_commit" in ev:
            for name, need in (("first_picture", 2), ("full_picture", 16)):
                if name not in ev and k >= need:
                    ev[name] = f
                    e.save_png(out / f"{name}.png")
            if "full_picture" in ev and f >= ev["full_picture"] + 50:
                break
    done = [b[5] for b in blobs if b[5]]
    if done and "game_entry" in ev:
        ev["unpack_end"] = max(done)
    packed = {b["name"]: b for b in rep.get("blobs", [])}
    brows = [{"blob": b[0], "packed": packed[b[0]]["packed"], "unpacked": packed[b[0]]["unpacked"],
              "first_change": b[4], "last_change": b[5], "frames": b[5] - b[4] + 1,
              "packed_kb_per_s": round(packed[b[0]]["packed"] / 1024 / ((b[5] - b[4] + 1) / 50), 1),
              "unpacked_kb_per_s": round(packed[b[0]]["unpacked"] / 1024 / ((b[5] - b[4] + 1) / 50), 1)}
             for b in sorted(blobs, key=lambda b: b[4] or 0) if b[4]]
    order = [("bootblock", "Kickstart, to the bootblock in memory"),
             ("load_last", "loading the payload from the floppy"),
             ("hal", "the bootblock's copy to the load address"),
             ("unpack_end", "unpacking the blobs (Shrinkler, in the HAL)"),
             ("game_entry", "the HAL's set-up after the unpacking"),
             ("first_picture", "the game's start, to its first picture"),
             ("full_picture", "to a picture of 16 colours")]
    pts = [("power-on", 0)] + [(k, ev[k]) for k, _ in order if k in ev]
    names = dict(order)
    phases = [{"phase": names[b], "from": a_, "to": b, "frames": fb - fa, "seconds": round((fb - fa) / 50, 2)}
              for (a_, fa), (b, fb) in zip(pts, pts[1:])]
    keys = sorted(k for k in set(e.opts) | set(e.defaults) if re.search("floppy_speed|cpu|blit|puae_model$", k))
    res = {"adf": str(a.adf), "sha1": hashlib.sha1(adf).hexdigest(), "model": a.model, "machine": emu.MODELS[a.model]["desc"],
           "note": "emulated (PUAE); frames from power-on, seconds = frames / 50",
           "options": {k: e.opts.get(k, e.defaults.get(k)) for k in keys},
           "options_set_by_the_wrapper": sorted(k for k in keys if k in e.opts),
           "payload_bytes_read": n, "events": dict(sorted(ev.items(), key=lambda kv: kv[1])),
           "frames_run": last_frame, "phases": phases, "blobs": brows,
           "seconds_to_first_picture": round(ev["first_picture"] / 50, 2) if "first_picture" in ev else None,
           "seconds_to_full_picture": round(ev["full_picture"] / 50, 2) if "full_picture" in ev else None}
    (out / "boot.json").write_text(json.dumps({**res, "colour_changes": colours}, indent=1) + "\n")
    emu._finish(log_fd, res, 0 if "first_picture" in ev else 1)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--adf", type=Path, default=ROOT / "build/m2/mugsmash-m2.adf")
    ap.add_argument("--profile", default="chip", choices=tuple(MODEL), help="fast: an m2.py --profile fast build on model "
                    "a1200f; without relocation the verdict is FAIL")
    ap.add_argument("--frames", type=int, help="frames to run (default 15000, past the game over (f14150 since M4 S5); --boot-time: at most 4500)")
    ap.add_argument("--out", type=Path, help="default build/m2/play (--boot-time: build/m2/boot)")
    ap.add_argument("--boot-time", action="store_true", help="measure the boot at the real floppy speed instead")
    ap.add_argument("--check-every", type=int, default=250, help="frames between renderer self-checks")
    ap.add_argument("--scan-every", type=int, default=5, help="frames between store-miss scans")
    ap.add_argument("--png", action="store_true", help="save the checked frames' screenshots")
    ap.add_argument("--mode", default="auto", choices=("auto", "pen", "rgbself"),
                    help="the renderer self-check: pen (the debug palette's (bank, pen)) or rgbself (a "
                         "M3_DEBUGPAL=0 build's colours: m2check.py _rgb_self; a frame whose palette list is ahead of "
                         "its picture with no kept list is counted apart as block-ahead, not checkable); auto "
                         "(default): rgbself if the build report beside the ADF (X.json) lists M3_DEBUGPAL=0, else pen")
    ap.add_argument("--model", help="emulated machine, an emu.py model (a1200, a1200f1, a1200f, a1200_060, ...); "
                                    "default: the profile's (chip: a1200, fast: a1200f)")
    ap.add_argument("--script", type=Path, help="a JSON input script added to (or replacing) the built-in one "
                                                "(module doc, \"Script files\")")
    ap.add_argument("--plant-prestart", action="store_true", help="planted fault (M4 S2): invert a 16x16 block of "
                    "the screenshot of every checked frame before the game's start; the pre-start checks must fail")
    a = ap.parse_args(argv)
    a.model = a.model or MODEL[a.profile]
    import emu
    if a.model not in emu.MODELS:
        ap.error(f"--model {a.model}: not an emu.py model ({', '.join(emu.MODELS)})")
    if a.mode == "auto":                # M4 D11: m2.py --all builds the playable job at M3_DEBUGPAL=0
        try:
            defs = json.loads(a.adf.with_suffix(".json").read_text()).get("defines") or []
        except (OSError, ValueError):
            defs = []
        a.mode = "rgbself" if "M3_DEBUGPAL=0" in defs else "pen"
    a.frames = a.frames or (4500 if a.boot_time else 15000)
    a.out = a.out or ROOT / ("build/m2/boot" if a.boot_time else "build/m2/play")
    if a.boot_time:
        return boot_time(a)
    import emu
    import m2check as MC
    import stores

    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    A_ = MC.api()
    stats = A_["MAP_R_STATS"]
    decmiss_off = A_["RT_DECMISS"]
    log_fd = emu._quiet_fds(out / "core.log")
    sc = Script()
    inp = Inputs(sc, json.loads(a.script.read_text()) if a.script else None)
    e = emu.Emu(a.model, [a.adf], {"puae_floppy_speed": "0"})
    e.input_fn = inp
    e.lib.retro_set_controller_port_device.argtypes = [ctypes.c_uint, ctypes.c_uint]
    e.lib.retro_set_controller_port_device(0, 1)       # joystick in Amiga port 2 (libretro port 1 answers without
    #                                                    a set device: m4h 8, MEASURED)
    e.lib.retro_set_controller_port_device(1, 1)       # joystick in Amiga port 1: without it PUAE answers
    #                                                    port 1 but JOY0DAT and its fire stay idle (s3c, MEASURED)
    if inp.keys:
        e.lib.retro_keyboard_event.restype = None
        e.lib.retro_keyboard_event.argtypes = [ctypes.c_bool, ctypes.c_uint, ctypes.c_uint32, ctypes.c_uint16]
    e.lib.retro_get_memory_data.restype = ctypes.c_void_p
    inlog = open(out / "inputs.tsv", "w")              # per frame: the answers and the status block's IN words
    inlog.write("frame\thal_rel\tst_vbl\tst_in01\tst_in23\tport0_ids\tport1_ids\tkeys_down\n")
    R = MC.Renderer()
    checks, scan_rows, missing = [], [], {}
    decmiss, max_bgx, scanned = 0, 0, 0
    last: dict = {}
    hud_lo, hud_hi = stores.STATIC_SPR_HUD[0], stores.STATIC_SPR_HUD[1]
    hud_seen: set[int] = set()
    hist = {} if a.mode == "rgbself" else None      # rgbself: the palette lists kept frame to frame
    for f in range(a.frames):
        if inp.keys:
            now = inp.keys_now(f)
            for c in sorted(now ^ inp.down):
                e.lib.retro_keyboard_event(c in now, c, 0, 0)
            inp.down = now
        inp.mask = {0: 0, 1: 0}
        e.run(1)
        base = e.lib.retro_get_memory_data(2)
        vbl, in01, in23 = (struct.unpack(">I", ctypes.string_at(base + STATUS + 8, 4))      # ST_VBL
                           + struct.unpack(">II", ctypes.string_at(base + STATUS + 0x84, 8))  # ST_IN01, ST_IN23
                           ) if base else (0, 0, 0)
        if base and sc.started is not None:        # s3d: no presses while player 1 is out (module doc)
            sc.out = ctypes.string_at(base + FPEEK, 4) != b"PEEK" and \
                struct.unpack(">H", ctypes.string_at(base + P1STATE, 2))[0] in (0, 4)
        inlog.write(f"{f}\t{'' if sc.hal is None else f - sc.hal}\t{vbl}\t{in01:08X}\t{in23:08X}\t{inp.mask[0]:04X}\t"
                    f"{inp.mask[1]:04X}\t{','.join(map(str, sorted(inp.down)))}\n")
        grid = f % 25 == 0                 # the verification script's detection grid
        if f % a.scan_every and not grid and (sc.hal is None or (f - sc.hal) % a.check_every) \
                and f != a.frames - 1:
            if hist is not None and sc.hal is not None and ((f - sc.hal) % a.check_every >= a.check_every - 4
                                                            or f >= a.frames - 5):
                try:                    # rgbself: the palette lists of the 4 frames before a checked one
                    MC.rgbself_keep(MC.live_ram(e), hist)
                except ValueError:
                    pass                # no r_export yet
            continue
        ram = MC.live_ram(e)               # M6-1: the moved shadows / piece lists (m2check.live_ram)
        if sc.hal is None:
            if grid and ram[STATUS:STATUS + 4] == b"MUG1":
                sc.hal = f
            else:
                continue
        players, bgx = game_peek(ram)
        if grid and sc.started is None and players not in (0, 0xFF) and f > sc.hal + 1500:
            sc.started = f
        if sc.started is not None:
            max_bgx = max(max_bgx, bgx)
            if grid and sc.over is None and f > sc.started and players in (0, 0xFF):
                sc.over = f
        last = {"frame": f, "vbl": u32(ram, STATUS + 8), "ticks": u32(ram, STATUS + 12),
                "crash": u32(ram, STATUS + 0x18), "unexp": u32(ram, STATUS + 0x5C), "players": players, "bgx": bgx}
        try:
            ex = MC.read_export(ram)        # r_init has run: r_stats is valid
        except ValueError:
            ex = None
        if ex is not None:
            decmiss = u32(ram, stats + decmiss_off)
            MC.rgbself_keep(ram, hist, ex)       # rgbself: the palette lists, frame to frame (None in pen mode)
        if f % a.scan_every == 0 and ex and ex["cur"]["npieces"]:
            scanned += 1
            rd = stores.Reader(stores.Mem.dump(ram))
            ts = {int(t) % stores.N_SPR for t in MC.slot_pieces(ram, ex["cur"])[:, 2].tolist()}
            ts = {t for t in ts if not rd.is_blank(t)}
            hud_seen |= {t for t in ts if hud_lo <= t < hud_hi}
            bad = sorted(t for t in ts if rd.lookup("spr", t)[0] != "ok")
            if bad:
                scan_rows.append({"frame": f, "tiles": bad, "decmiss": decmiss})
                for t in bad:
                    missing[t] = missing.get(t, 0) + 1
        if (f - sc.hal) % a.check_every == 0 or f == a.frames - 1:
            img = e.screenshot()
            if a.plant_prestart and (sc.started is None or f <= sc.started):     # M4 S2: the planted fault
                img = img.copy()
                cy, cx = img.shape[0] // 2, img.shape[1] // 2
                img[cy - 8:cy + 8, cx - 8:cx + 8] ^= 0xFF
            if a.png:
                e.save_png(out / f"f{f:06d}.png")
            try:
                r = MC.check_frame(img, ram, R, None, "cur", mode=a.mode, pal_hist=hist)
                if r.get("status") != "exact":
                    r2 = MC.check_frame(img, ram, R, None, "best", mode=a.mode, pal_hist=hist)
                    r["best_status"] = r2.get("status")
                    if r2.get("status") == "exact":
                        r = {**r2, "rule_used": "best"}
            except ValueError as ex_:
                r = {"status": f"not checkable: {ex_}"}
            checks.append({"frame": f, "status": r.get("status"), "self_mismatch": r.get("self_mismatch"),
                           "tag": r.get("tag"), "players": players, "bgx": bgx, "decmiss": decmiss,
                           "commits": ex["commits"] if ex else None})
            if a.mode != "pen":              # rgbself: the slot judged, its block, the bad pixels by bank, the ring
                checks[-1].update(slot=r.get("slot"), pal_block=r.get("pal_block"), bad_by_bank=r.get("bad_by_bank"),
                                  **({} if r.get("status") == "exact" else {"ring": r.get("ring")}))
    # frames before r_init (unpacking) or the first commit have no export slot on screen: not
    # checkable, not a failure
    exact = [c for c in checks if c["status"] == "exact"]
    ahead = [c for c in checks if c["status"] == "block-ahead"]    # rgbself only: not checkable, counted apart
    bad_checks = [c for c in checks if c["status"] not in ("exact", "block-ahead") and sc.started is not None and c["frame"] > sc.started]
    pre = [c for c in checks if sc.started is None or c["frame"] <= sc.started]       # M4 S2: before the start
    # s5b2: a no-slot frame before r_init's first commit (commits 0: nothing rendered is shown yet) is not
    # checkable either (m2check.run_verdict's excuse; the module doc), counted apart
    pre_nocommit = [c["frame"] for c in pre if c["status"] == "no-slot" and c.get("commits") == 0]
    pre_judged = [c for c in pre if c["status"] and not c["status"].startswith("not checkable")
                  and c["status"] != "block-ahead" and c["frame"] not in pre_nocommit]
    pre_bad = [c for c in pre_judged if c["status"] != "exact"]
    fails = []
    if sc.hal is None:
        fails.append("the HAL never started")
    if sc.started is None:
        fails.append("the game never started")
    if last.get("crash"):
        fails.append("crash")
    if last.get("unexp"):
        fails.append(f"{last['unexp']} unexpected interrupts")
    if decmiss:
        fails.append(f"RT_DECMISS = {decmiss} (tiles missing from the store)")
    if scan_rows:
        fails.append(f"{len(scan_rows)} scanned frames show tiles missing from the store")
    if bad_checks:
        fails.append(f"{len(bad_checks)} checked frames after the start are not {a.mode}-exact")
    if pre_bad:
        fails.append(f"{len(pre_bad)} checked frames before the start are not {a.mode}-exact")
    if a.profile == "fast":
        fs = fast_state(e.chip_ram(), a.model)
        if not fs["ok"]:
            fails.append(f"fast profile: {fs['why']}")
    summ = {"verdict": "PASS" if not fails else "FAIL", "failures": fails, "adf": str(a.adf), "frames": a.frames,
            "model": a.model, "machine": emu.MODELS[a.model]["desc"], "mode": a.mode,
            "script": str(a.script) if a.script else None, "inputs_log": "inputs.tsv",
            "hal_frame": sc.hal, "game_started_frame": sc.started, "game_over_frame": sc.over,
            "max_bgx_after_start": max_bgx, "checks": len(checks), "exact": len(exact),
            "not_exact_after_start": bad_checks[:20],
            "pre_start": f"pre-start judged {len(pre_judged)}, failed {len(pre_bad)}", "pre_start_judged": len(pre_judged),
            "pre_start_failed": len(pre_bad), "not_exact_before_start": pre_bad[:20], "planted_prestart": a.plant_prestart, "pre_start_no_slot_before_commit": pre_nocommit, "scanned_frames": scanned, "decmiss_final": decmiss,
            "frames_with_missing_tiles": len(scan_rows), "missing_tiles": dict(sorted(missing.items())),
            "hud_tiles_seen": len(hud_seen), "hud_tiles_seen_list": sorted(hud_seen),
            "last": last, **({"mode": a.mode, "block_ahead": len(ahead), "block_ahead_frames": [c["frame"] for c in ahead][:30],
                               "kept_block": sum(c.get("pal_block") == "kept" for c in checks)} if a.mode != "pen" else {})}
    inlog.close()
    (out / "checks.json").write_text(json.dumps(checks, indent=1) + "\n")
    (out / "scan.json").write_text(json.dumps(scan_rows, indent=1) + "\n")
    (out / "summary.json").write_text(json.dumps(summ, indent=1) + "\n")
    emu._finish(log_fd, summ, 0 if not fails else 1)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
