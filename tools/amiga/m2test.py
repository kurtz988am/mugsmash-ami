#!/usr/bin/env python3
"""M2 standalone renderer test (docs/m2-design.md section 11; docs/m2-reference.md section 5).

  tools/.venv/bin/python tools/amiga/m2test.py run [--modules all=stub] [--painter] [--plant]
        [--suite core|full|quick|tickend] [--nest 0|1] [--max-frames N] [--build-only] [--out DIR]
  tools/.venv/bin/python tools/amiga/m2test.py cases [--suite core]     (list the schedule)
  tools/.venv/bin/python tools/amiga/m2test.py planner [--out DIR]      (planner rule cases
        through the offline model m2_cachesim.RenderSim, with the rules on and off)

What it does:
  1. Builds a schedule of states (VRAM of both layers, the sprite buffer, the scroll registers):
     MAME states of the M1 reference dumps (build/m1/ref/) and gfx captures (build/gfx/capture/:
     the start screen, attract pictures, the map, stage 1, the 1P bonus scene), exact R(V) states
     of the M2 references (build/m2/ref/ or $M2T_RVREF, made by m2run.py ref), a sequence of
     consecutive MAME frames with HUD and scrolling, and synthetic cases on real VRAM: fine and
     coarse scroll both ways (columns on both sides), the slack reset (34,560 px in one
     direction), a scene build, an object at all 16 shifts and at the four window edges, flips,
     overlapping clusters, HUD changes while scrolling, and the targeted cases of the two rarely
     exercised planner rules (order change; word column: a vanishing object that shares a word
     with a static one, and a static object revealed by a 2-px scroll inside one word column).
  2. Writes the data (build/m2/t4/m2test/, ROM-derived, never tracked), assembles
     src/test/m2test.s with the selected renderer modules (--modules as tools/build/m2.py:
     blit, r_main, pf, spr, gfx = stub | real | PATH; --painter replaces pf and spr by the
     test fixture inside m2test.s), packs the data with Shrinkler and writes the ADF.
  3. Boots it on the emulated A1200 (tools/amiga/emu.py, headless, cycle-exact) and checks every
     frame with tools/amiga/m2check.py: the frame stripe and (painter) the tag stripe pick the
     export slot on screen; the window and the border must match it in (bank, pen); the slot's
     contents (VRAM shadows, scroll, piece list) must equal the state the test wrote for that
     tag (the "snapshot check"); the R(V) states must also equal MAME's R(V) (the MAME check of
     m2check.py). With --plant, five states carry a fault planted in the emulated
     picture itself (a pen bit, a bank bit, the header x + 1, two pieces in swapped order, the
     previous snapshot drawn: a wrong tag); their frames must equal the predicted faulty picture
     and must be reported as mismatches by m2check, all other frames must stay exact.
  4. Writes results.json and fail/*.png (diffs). Exit code 0 = pass.

Tick-end suite (--suite tickend; the real r_main.s, any pf/spr incl. --painter): the fixture
runs in its tick-end mode (M2T_TE, see m2test.s): a main loop runs the ticks and calls r_tickend
at each tick end, the VERTB handler releases the next tick and suspends a tick-end planning
(r_yield), as hal.s does. Cases: te_short (ticks end at line 40), te_blit (a new screen per tick,
ticks end at line 200: a tick end finds the previous render's blits running), te_plan (a new
screen per tick, ticks end at line 150: the planning is suspended at the VERTB and the next tick
ends while it is still unfinished), te_fallback (ticks of 16 frames: the suspended planning is
completed inside a VERTB handler, then VERTB fallback snapshots), te_long (ticks of 2-3 frames:
no fallback, the renders wait for the tick ends). Every frame is checked as above, pixel for
pixel with any modules, and each case must reach its path (results.json "tickend"). With
--plant (no --painter needed) the fixture plants M2T_TEFAULT: a tick that runs while a planning
is suspended writes its VRAM into that planning's VRAM shadows; the run must then FAIL by the
snapshot check (the control of the suite).

With the T0 stubs (all=stub, no --painter) nothing is drawn and no VRAM shadow is exported: the
run then checks the export, the tags, the stripes and the snapshot scroll only, and reports the
pictures as not checkable. Everything is emulated (PUAE); nothing ran on real hardware.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for _p in ("tools", "tools/amiga", "tools/build", "tools/analysis", "tools/assets"):
    if str(ROOT / _p) not in sys.path:
        sys.path.insert(0, str(ROOT / _p))
import m2check as MC  # noqa: E402

OUT = ROOT / "build" / "m2" / "t4" / "m2test"
SRC = ROOT / "src" / "test" / "m2test.s"
REF1 = ROOT / "build" / "m1" / "ref"
GCAP = ROOT / "build" / "gfx" / "capture"
M1CAP = ROOT / "build" / "m2s1" / "data" / "m1cap"
RVREF = Path(os.environ.get("M2T_RVREF", ROOT / "build" / "m2" / "ref"))   # m2run.py ref outputs
# inputs of the schedule that were not found (schedule() fills it; `run` refuses to start with any
# unless --allow-missing, and the verdict notes them): a missing reference must not silently
# remove the states, and with them the checks, it would have given
MISSING: list[str] = []
DATA_ADDR = 0x001000
DATA_END = 0x080000
STATUS = MC.STATUS
MT = STATUS + 0x100
TLOG = 0x1C0000
TLOG_N = 8192
TLOG_TE, TLOG_N_TE = 0x1C1000, 4096     # the tick log of the tick-end mode (m2test.s)
FLT = {"none": 0, "xor": 1, "scroll": 2, "order": 3, "tag": 4}
SE_SIZE = 40


# ============================================================================ states
@dataclass
class State:
    label: str
    case: str
    fg: bytes
    bg: bytes
    spr: np.ndarray                 # uint16[1024, 8]: the sprite buffer image (words 0-4 used)
    regs: tuple
    hold: int = 1
    dregs: tuple = (0, 0, 0, 0)
    sdx: int = 0
    fault: tuple = ("none", 0, 0, 0)
    note: str = ""
    rv: tuple | None = None         # (reference dir, V): the state is R(V) of a MAME reference
    tick: int = 0                   # tick-end suite: tick length, frames << 9 | beam line (te_len)


def regs_at(st: State, k: int) -> tuple:
    return tuple(((st.regs[i] + k * st.dregs[i]) & 0xFFFF) for i in range(4))


def spr_at(st: State, k: int) -> np.ndarray:
    """The sprite buffer as m2test.s writes it at step k (9-bit x moved by k x sdx)."""
    s = st.spr.astype(np.int64).copy()
    s[:, 5:] = 0
    if st.sdx and k:
        live = (s[:, :5] != 0).any(1)
        x9 = (s[:, 0] & 0xFF) | (((s[:, 1] >> 5) & 1) << 8)
        x9 = (x9 + k * st.sdx) & 511
        s[live, 0] = (s[live, 0] & 0xFF00) | (x9[live] & 0xFF)
        s[live, 1] = (s[live, 1] & ~0x20) | ((x9[live] >> 8) << 5)
    return s.astype(np.uint16)


def scroll_of(regs) -> tuple:
    r0, r1, r2, r3 = regs
    return ((r2 + 7) & 511, (r3 + 4) & 511, (r0 + 3) & 511, (r1 + 4) & 511)


def load_ref(scen: str, v: int):
    b = REF1 / scen / "dumps" / f"v{v:06d}"
    regs = json.loads(Path(str(b) + ".regs.json").read_text())
    rd = lambda s: Path(str(b) + s).read_bytes()  # noqa: E731
    return rd(".vram0.bin"), rd(".vram1.bin"), np.frombuffer(rd(".spr.bin"), ">u2").astype(np.uint16).reshape(1024, 8), \
        tuple(regs["regs"])


def load_gcap(run: str, f: int):
    b = GCAP / run / f"f{f:06d}"
    regs = json.loads(Path(str(b) + ".regs.json").read_text())
    rd = lambda s: Path(str(b) + s).read_bytes()  # noqa: E731
    return rd(".vram0.bin"), rd(".vram1.bin"), np.frombuffer(rd(".spr.bin"), ">u2").astype(np.uint16).reshape(1024, 8), \
        tuple(regs["regs"])


def regs_for(bgx: int, bgy: int, fgx: int | None = None, fgy: int | None = None) -> tuple:
    """Raw registers that give this effective scroll (one X for both layers by default)."""
    fgx = bgx if fgx is None else fgx
    fgy = bgy if fgy is None else fgy
    return ((fgx - 3) & 0xFFFF, (fgy - 4) & 0xFFFF, (bgx - 7) & 0xFFFF, (bgy - 4) & 0xFFFF)


def entry(x: int, y: int, tile: int, pal: int = 0, flip: int = 0) -> list[int]:
    """Words 0-4 of a sprite entry at window position (x, y) (y = window line)."""
    X = (x + 28) & 511
    Y = (y + 24) & 511
    attr = (flip << 7) | ((X >> 8) << 5) | ((Y >> 8) << 4) | (pal & 15)
    return [X & 0xFF, attr, (tile >> 8) & 0xFF, tile & 0xFF, Y & 0xFF]


def spr_image(entries: dict[int, list[int]]) -> np.ndarray:
    s = np.zeros((1024, 8), np.uint16)
    for e, w in entries.items():
        s[e, :5] = w
    return s


def visible_entries(spr: np.ndarray) -> np.ndarray:
    """bool[1024]: entries the snapshot keeps (non-zero, on the window)."""
    s = MC.mame_sprites(spr)
    return (s[:, 5] == 0) & (s[:, 0] > -16) & (s[:, 0] < 320) & (s[:, 1] > -16) & (s[:, 1] < 240)


def pick_tiles() -> dict[str, int]:
    """Sprite tiles chosen by property at build time (nothing ROM-derived is stored in the source):
    full = all 256 pixels opaque with >= 6 pens and asymmetric (flip shows), left = opaque left half
    only, sparse = 40-120 opaque pixels; plus 8 more 'full' tiles for clusters."""
    t = MC.tiles()["sprites"]
    op = (t != 0)
    npix = op.reshape(len(t), -1).sum(1)
    pens = np.array([len(np.unique(x)) for x in t[:8192]] + [0] * (len(t) - 8192))
    asym = (t != t[:, :, ::-1]).reshape(len(t), -1).sum(1)
    full = [i for i in np.nonzero((npix == 256) & (pens >= 6) & (asym >= 64))[0]]
    left = [i for i in np.nonzero(op[:, :, :8].all((1, 2)) & ~op[:, :, 8:].any((1, 2)))[0]]
    sparse = [i for i in np.nonzero((npix >= 40) & (npix <= 120) & (asym >= 20))[0]]
    if len(full) < 9 or not left or not sparse:
        raise SystemExit("m2test: could not pick test tiles from the sprite set")
    return {"full": int(full[0]), "left": int(left[0]), "sparse": int(sparse[0]),
            "cluster": [int(i) for i in full[1:9]]}


def schedule(suite: str = "core") -> list[State]:
    """The states, in order. Every state is snapshotted `hold` times (one per step)."""
    S: list[State] = []
    MISSING.clear()
    if suite == "tickend":
        return schedule_tickend()
    T = pick_tiles()
    # --- MAME states: the M1 reference dumps and gfx captures (hold 3)
    mame = [("m1_attract", 10, "start screen"), ("m1_demo", 600, "title"), ("m1_demo", 900, "story"),
            ("m1_demo", 1200, "profile picture"), ("m1_demo", 2100, "instructions"), ("m1_demo", 3000, "demo fight"),
            ("m1_demo", 5700, "second attract cycle"), ("m1_stage1", 240, "map"), ("m1_stage1", 600, "stage 1 walk-in"),
            ("m1_stage1", 2100, "stage 1 play"), ("m1_stage1", 3300, "stage 1 scrolled"),
            ("m1_stage1", 4400, "stage 1 end")]
    for scen, v, note in mame:
        if (REF1 / scen / "dumps" / f"v{v:06d}.regs.json").exists():
            fg, bg, spr, regs = load_ref(scen, v)
            S.append(State(f"{scen}_v{v}", "mame", fg, bg, spr, regs, hold=3, note=note))
        else:
            MISSING.append(str(REF1 / scen / "dumps" / f"v{v:06d}.*"))
    for run, f, note in (("full1", 750, "start screen (full1)"), ("full1", 14500, "1P bonus scene"),
                         ("attract", 1200, "profile (capture)")):
        if (GCAP / run / f"f{f:06d}.regs.json").exists():
            fg, bg, spr, regs = load_gcap(run, f)
            S.append(State(f"gcap_{run}_{f}", "mame", fg, bg, spr, regs, hold=3, note=note))
        else:
            MISSING.append(str(GCAP / run / f"f{f:06d}.*"))
    # --- R(V) states of the M2 MAME references (m2run.py ref): the state is exactly R(V) (VRAM and
    # fixed entries of dump V, entries 50-349 by the list rule, registers of dump V + 1), so the
    # MAME check of m2check.py must find the picture exact
    rvs = {"m2_attract_pics": (551, 1300, 2030, 3000), "m2_stage1_long": (1200, 4200, 11500, 13300)}
    for scen, vs in rvs.items():
        rd = RVREF / scen
        if not (rd / "dumps").exists():
            MISSING.append(f"{rd} (m2run.py ref --scenario tools/scenarios/{scen}.json)")
            continue
        ref = MC.MameRef(rd)
        for v in vs:
            st = ref.r_state(v)
            if st is None:
                MISSING.append(f"{rd}: dumps {v} and {v + 1}")
                continue
            regs1 = ref.raw(v + 1)["regs"]
            if st["scroll_case"] != "shadow":       # R(V)'s scroll is not V + 1's shadow (m2check SCROLL_RULES)
                regs1 = regs_for(st["bgx"], st["bgy"], st["fgx"], st["fgy"])
            S.append(State(f"rv_{scen}_{v}", "rv", st["vram0"], st["vram1"], st["spr"], tuple(regs1), hold=2,
                           note=f"R({v}) of {scen}", rv=(str(rd), v)))
    # --- consecutive MAME frames: stage 1 with HUD and scrolling (capture stream)
    cap = M1CAP / "m1_stage1" / "capture.vfr.gz"
    n_seq = {"core": 24, "quick": 8}.get(suite, 240)
    if not cap.exists():
        MISSING.append(str(cap))
    else:
        from video_capture_io import read_capture
        for fr in read_capture(cap):
            if fr.frame < 2160:
                continue
            if fr.frame >= 2160 + n_seq:
                break
            spr = fr.spr.copy()
            spr[~visible_entries(spr)] = 0       # entries the snapshot skips anyway (data size)
            S.append(State(f"seq_s1_{fr.frame}", "sequence", fr.vram0.astype(">u2").tobytes(),
                           fr.vram1.astype(">u2").tobytes(), spr, tuple(int(x) for x in fr.regs), hold=1,
                           note="capture frame (only the entries on the window kept)"))
    # --- synthetic cases on real stage-1 VRAM
    fg, bg, spr_s1, regs_s1 = load_ref("m1_stage1", 2100)
    hud = spr_image({e: [int(w) for w in spr_s1[e, :5]] for e in range(550, 868) if (spr_s1[e, :5] & 0xFF).any()})
    empty = spr_image({})

    def add(label, case, spr, regs, **kw):
        S.append(State(label, case, fg, bg, spr, regs, **kw))
    base_x = 40
    add("scroll_fine_right", "scroll", hud, regs_for(base_x, 504), hold=40, dregs=(1, 0, 1, 0))
    add("scroll_fine_left", "scroll", hud, regs_for(base_x + 40, 504), hold=40, dregs=(-1, 0, -1, 0))
    add("scroll_steps_right", "scroll", hud, regs_for(100, 504), hold=12, dregs=(23, 0, 23, 0))
    add("scroll_steps_left", "scroll", hud, regs_for(376, 504), hold=12, dregs=(-37, 0, -37, 0))
    add("scroll_big_jumps", "scroll", hud, regs_for(20, 504), hold=8, dregs=(200, 0, 200, 0))
    n_slack = 270 if suite != "quick" else 20
    add("slack_reset", "slack", empty, regs_for(0, 504), hold=n_slack, dregs=(128, 0, 128, 0),
        note="270 steps of 128 px to the right: 34,560 px, beyond the slack limit +32,832 (design 3.2); "
             "the quick suite does 20 steps")
    # objects over a static BG
    obj = lambda x, y, t=T["full"], pal=3, flip=0: entry(x, y, t, pal, flip)  # noqa: E731
    add("obj_shifts", "object", spr_image({60: obj(100, 100), 61: obj(116, 100), 62: obj(100, 116),
                                           63: obj(116, 116)}), regs_for(64, 504), hold=16, sdx=1,
        note="2x2-piece object at all 16 shifts")
    for nm, (x, y) in {"edge_left": (-15, 60), "edge_left_1": (-1, 60), "edge_right": (305, 60), "edge_right_1": (319, 60),
                       "edge_top": (150, -15), "edge_top_1": (150, -1), "edge_bottom": (150, 225),
                       "edge_bottom_1": (150, 239)}.items():
        add(f"obj_{nm}", "object", spr_image({60: obj(x, y), 61: obj(x + 7, y + 3, T["sparse"], 5)}),
            regs_for(64 + (x & 7), 504), hold=2)
    add("obj_flips", "object", spr_image({60: obj(40, 40, flip=0), 61: obj(70, 40, flip=1),
                                          62: obj(100, 40, T["left"], 6, 0), 63: obj(130, 40, T["left"], 6, 1),
                                          64: obj(160, 41, T["sparse"], 7, 1), 65: obj(165, 47, T["sparse"], 8, 0)}),
        regs_for(64, 504), hold=2)
    # overlapping clusters, moving apart one step at a time
    for k in range(8):
        ent = {}
        for i, t in enumerate(T["cluster"]):
            dx, dy = (i % 4 - 1.5) * k, (i // 4 - 0.5) * k
            ent[60 + i] = obj(150 + 6 * (i % 4) + int(dx), 110 + 7 * (i // 4) + int(dy), t, 1 + i)
        add(f"cluster_{k}", "overlap", spr_image(ent), regs_for(64, 504), hold=1)
    # HUD changes while scrolling: the HUD stays on screen, its tiles change, the BG scrolls
    hud_e = sorted(e for e in range(550, 868) if (spr_s1[e, :5] & 0xFF).any())
    hud_t = sorted({int(((spr_s1[e, 2] & 0xFF) << 8) | (spr_s1[e, 3] & 0xFF)) for e in hud_e})
    for k in range(10):
        ent = {e: [int(w) for w in spr_s1[e, :5]] for e in hud_e}
        for j, e in enumerate(hud_e[:6]):
            t = hud_t[(j + k) % len(hud_t)]
            ent[e][2], ent[e][3] = (t >> 8) & 0xFF, t & 0xFF
        add(f"hud_scroll_{k}", "hud", spr_image(ent), regs_for(150 + 5 * k, 504), hold=1)
    # scene build: everything changes at once
    if (REF1 / "m1_demo" / "dumps" / "v000600.regs.json").exists():
        fg2, bg2, spr2, regs2 = load_ref("m1_demo", 600)
        S.append(State("scene_build_title", "scene", fg2, bg2, spr2, regs2, hold=2))
        add("scene_build_back", "scene", hud, regs_for(64, 504), hold=2)
    # --- targeted planner cases (design 4.5): render n goes into buffer n % 2, so a buffer's
    # previous render is two snapshots older
    A = {60: obj(100, 80, T["cluster"][0], 2), 61: obj(116, 80, T["cluster"][1], 2)}
    B = {70: obj(108, 88, T["cluster"][2], 9), 71: obj(124, 88, T["cluster"][3], 9)}
    AB = {**A, **B}
    BA = {60 + (e - 70): w for e, w in B.items()} | {70 + (e - 60): w for e, w in A.items()}
    for k, (nm, ent) in enumerate((("AB", AB), ("AB", AB), ("BA", BA), ("BA", BA), ("AB", AB), ("AB", AB))):
        add(f"order_change_{k}_{nm}", "planner_order", spr_image(ent), regs_for(64, 504), hold=1,
            note="same objects, same positions; only their order changes (the order-change rule)")
    # word column (a): V vanishes; N shares word 7 with V but no pixel (V 100-115, N 120-135)
    V = {60: obj(100 - (64 & 15), 150, T["full"], 4)}
    N = {61: obj(120 - (64 & 15), 150, T["full"], 5)}
    for k, (nm, ent) in enumerate((("VN", {**V, **N}), ("VN", {**V, **N}), ("N", N), ("N", N), ("VN", {**V, **N}),
                                   ("VN", {**V, **N}))):
        add(f"word_column_neighbour_{k}_{nm}", "planner_word", spr_image(ent), regs_for(64, 504), hold=1,
            note="restoring V's old rectangle in whole words wipes part of N")
    # word column (b): a static object (fixed world position) partly outside the window; a 2-px
    # scroll inside one word column reveals pixels that must already be in the buffer (design 3.2,
    # "exact columns"). Left edge: world x of window pixel 0 = 16 c + 4, then - 2, - 4; right edge:
    # the window's last column stays the same while it moves right by 2.
    LX, RX = 16 * 9 - 6, 16 * 29 + 2
    for k, wx in enumerate((148, 148, 146, 146, 144, 144, 146, 146, 148, 148, 150, 150)):
        ent = {}
        if LX - wx > -16:
            ent[60] = obj(LX - wx, 70, T["full"], 6)
        if RX - wx < 320:
            ent[61] = obj(RX - wx, 120, T["full"], 7)
        add(f"word_column_edge_{k}_wx{wx}", "planner_word", spr_image(ent), regs_for(wx & 511, 504), hold=1,
            note="pixels of a static object revealed by a 2-px scroll inside one word column")
    # planted-fault carriers (faults only with --plant): distinct pictures, hold 1
    for k in range(8):
        ent = {60: obj(60 + 9 * k, 60, T["cluster"][4], 3), 61: obj(68 + 9 * k, 66, T["cluster"][5], 12),
               62: obj(200, 150 - 3 * k, T["sparse"], 14)}
        add(f"fault_carrier_{k}", "fault", spr_image(ent), regs_for(64 + k, 504), hold=1)
    S.append(State("end", "end", fg, bg, hud, regs_for(64, 504), hold=4))
    return S


def te_len(frames: int, line: int) -> int:
    """A tick that ends `frames` frames after its start, at beam line `line`."""
    return frames << 9 | line


# what each case of the tick-end suite must reach (counted per tick from the tick log)
TE_NEED = {"te_short": ("a new render at a tick end", lambda c: c["path"][4] > 0),
           "te_blit": ("a tick end with the previous render's blits running", lambda c: c["path"][2] > 0),
           "te_plan": ("a tick end that resumes a suspended planning", lambda c: c["path"][1] > 0),
           "te_fallback": ("a VERTB fallback snapshot", lambda c: c["fallback"] > 0),
           "te_long": ("ticks longer than a frame, no fallback", lambda c: c["busy"] > 0 and c["fallback"] == 0)}


def schedule_tickend() -> list[State]:
    """The tick-end suite (m2test.s M2T_TE): every state's ticks have the length `tick`."""
    S: list[State] = []
    keys = [("m1_stage1", 2100), ("m1_attract", 10), ("m1_demo", 2100), ("m1_stage1", 240), ("m1_demo", 5700),
            ("m1_stage1", 3300), ("m1_demo", 600), ("m1_stage1", 600), ("m1_demo", 3000), ("m1_stage1", 4400),
            ("m1_demo", 1200)]
    ref = {}
    for scen, v in keys:
        if (REF1 / scen / "dumps" / f"v{v:06d}.regs.json").exists():
            ref[(scen, v)] = load_ref(scen, v)
        else:
            MISSING.append(str(REF1 / scen / "dumps" / f"v{v:06d}.*"))
    if ("m1_stage1", 2100) not in ref:
        return S
    fg, bg, spr_s1, _ = ref[("m1_stage1", 2100)]
    hud = spr_image({e: [int(w) for w in spr_s1[e, :5]] for e in range(550, 868) if (spr_s1[e, :5] & 0xFF).any()})

    def screens(case, sel, tick, note):
        for scen, v in sel:
            if (scen, v) in ref:
                f_, b_, s_, r_ = ref[(scen, v)]
                S.append(State(f"{case}_{scen}_v{v}", case, f_, b_, s_, r_, hold=1, tick=tick, note=note))
    S.append(State("te_short", "te_short", fg, bg, hud, regs_for(40, 504), hold=8, dregs=(1, 0, 1, 0),
                   tick=te_len(0, 40), note="ticks end at line 40, scrolling"))
    screens("te_blit", keys[1:6], te_len(0, 200), "a new screen per tick, ticks end at line 200")
    screens("te_plan", keys[6:] + keys[:1], te_len(0, 150), "a new screen per tick, ticks end at line 150")
    for k, x in enumerate((64, 96, 128)):
        S.append(State(f"te_fallback_{k}", "te_fallback", fg, bg, spr_s1, regs_for(x, 504 - 2 * k), hold=1,
                       tick=te_len(16, 100), note="ticks of 16 frames (a scripted wait)"))
    S.append(State("te_long", "te_long", fg, bg, spr_s1, regs_for(160, 504), hold=4, dregs=(3, 0, 3, 0), sdx=1,
                   tick=te_len(2, 150), note="ticks end two frames after they start, at line 150"))
    S.append(State("end", "end", fg, bg, hud, regs_for(64, 504), hold=4, tick=te_len(0, 40)))
    return S


def plant_faults(S: list[State]) -> dict:
    """Faults in carriers 1, 2, 3, 5 and 7; carriers 0, 4 and 6 stay clean, so the wrong-tag fault
    (the painter draws the previous snapshot) shows a clean picture of carrier 6."""
    car = {s.label: i for i, s in enumerate(S) if s.case == "fault"}
    plan = {"fault_carrier_1": ("xor", 33, 66, 0), "fault_carrier_2": ("xor", 160, 20, 5),
            "fault_carrier_3": ("scroll", 0, 0, 0), "fault_carrier_5": ("order", 0, 1, 0),
            "fault_carrier_7": ("tag", 0, 0, 0)}
    out = {}
    for lab, f in plan.items():
        S[car[lab]].fault = f
        out[lab] = f[0]
    return out


# ============================================================================ model
def written(st: State, k: int) -> dict:
    regs = regs_at(st, k)
    return {"fg": st.fg, "bg": st.bg, "spr": spr_at(st, k), "regs": regs, "scroll": scroll_of(regs)}


def expected_export(w: dict) -> dict:
    """What a VERTB-fallback snapshot of the written state must export."""
    return {"fgvram": w["fg"], "bgvram": w["bg"], "scroll": w["scroll"],
            "pieces": MC.pieces_from_mame(w["spr"], src_vertb=True)}


# ============================================================================ painter data
def compose_cells(st_list: list[tuple[State, int]], R: MC.Renderer) -> dict:
    """Painter cell maps and cells: one map per (FG image, BG image, FG pixel offset); a cell is the
    BG+FG picture over one 16x16 BG tilemap cell (FG at its pixel offset; at the BG X when the X
    offsets differ by a non-multiple of 16, as the renderer's mode-miss rule). Only the tilemap
    cells some step shows get real cells. -> {maps: [uint16[1024]], cells: [bytes], map_of: [per step]}"""
    cells: dict[bytes, int] = {bytes(256): 0}
    order: list[bytes] = [bytes(256)]
    used: dict = {}
    keys = []
    for st, k in st_list:
        bgx, bgy, fgx, fgy = scroll_of(regs_at(st, k))
        dfx = 0 if (fgx - bgx) & 15 else (fgx - bgx) & 511
        dfy = (fgy - bgy) & 511
        key = (st.fg, st.bg, dfx, dfy)
        keys.append(key)
        u = used.setdefault(key, set())
        ty0, tx0 = ((8 + bgy) & 511) >> 4, bgx >> 4
        for cy in range(16):
            for cx in range(21):
                u.add(((ty0 + cy) & 31, (tx0 + cx) & 31))
    out_maps, map_index = [], {}
    for key, u in used.items():
        fgv, bgv, dfx, dfy = key
        pen_b, pal_b = R.layer(bgv)
        pen_f, pal_f = R.layer(fgv)
        val = pal_b.astype(np.int32) * 16 + pen_b
        yy = (np.arange(512)[:, None] + dfy) & 511
        xx = (np.arange(512)[None, :] + dfx) & 511
        pf, cf = pen_f[yy, xx], pal_f[yy, xx]
        val = np.where(pf != 0, cf.astype(np.int32) * 16 + pf, val).astype(np.uint8)
        m = np.zeros(1024, np.uint16)
        for (ty, tx) in u:
            b = cell_bytes(val[16 * ty:16 * ty + 16, 16 * tx:16 * tx + 16])
            if b not in cells:
                cells[b] = len(order)
                order.append(b)
            m[ty * 32 + tx] = cells[b]
        map_index[key] = len(out_maps)
        out_maps.append(m)
    return {"maps": out_maps, "cells": order, "map_of": [map_index[k] for k in keys]}


def cell_bytes(blk: np.ndarray) -> bytes:
    """16x16 values (bank*16+pen) -> 8-plane cell: 16 lines x 8 rows x 1 word (row = 8 line + plane)."""
    v = blk.astype(np.uint16)
    out = np.zeros((16, 8), np.uint16)
    wbit = (1 << (15 - np.arange(16))).astype(np.uint16)
    for p in range(8):
        out[:, p] = (((v >> p) & 1) * wbit[None, :]).sum(1)
    return out.astype(">u2").tobytes()


def te_bytes(tile: int, flip: int) -> bytes:
    """Tile entry: 16 lines x [planes 0-3, mask] words."""
    t = MC.tiles()["sprites"][tile]
    if flip:
        t = t[:, ::-1]
    v = t.astype(np.uint16)
    wbit = (1 << (15 - np.arange(16))).astype(np.uint16)
    out = np.zeros((16, 5), np.uint16)
    for p in range(4):
        out[:, p] = (((v >> p) & 1) * wbit[None, :]).sum(1)
    out[:, 4] = ((v != 0) * wbit[None, :]).sum(1)
    return out.astype(">u2").tobytes()


def blank_bits() -> bytes:
    op = MC.tiles()["spr_opaque"]
    bits = np.packbits(~op, bitorder="little")    # bit (tile & 7) of byte tile >> 3 = blank (as stores.py)
    return bits.tobytes()[:3072]


# ============================================================================ build
def build(a, S: list[State]) -> dict:
    import m2
    import m2map
    from adf import build as adf_build
    out = Path(a.out)
    gen = out / "gen"
    gen.mkdir(parents=True, exist_ok=True)
    A = MC.api()
    MAP = m2map.symbols()
    m2map.atomic_write(gen / "m2map.i", m2map.gen_asm())
    R = MC.Renderer()
    # tables
    vimg: dict[bytes, int] = {}
    lists: dict[bytes, int] = {}
    list_bytes: list[bytes] = []

    def vid(b):
        if b not in vimg:
            vimg[b] = len(vimg)
        return vimg[b]

    def lid(spr):
        ents = [e for e in range(1024) if (spr[e, :5] != 0).any()]
        b = struct.pack(">H", len(ents)) + b"".join(struct.pack(">6H", e, *[int(w) for w in spr[e, :5]]) for e in ents)
        if b not in lists:
            lists[b] = len(lists)
            list_bytes.append(b)
        return lists[b]

    steps = [(st, k) for st in S for k in range(st.hold)]
    paint = {}
    if a.painter:
        paint = compose_cells(steps, R)
        tes = sorted({(int(p[2]), int(p[3]) >> 7) for st, k in steps
                      for p in MC.pieces_from_mame(spr_at(st, k), True)})
    # state map index: the map of its first step (all steps of a state share it)
    st_map = {}
    if a.painter:
        i = 0
        for st in S:
            ms = set(paint["map_of"][i:i + st.hold])
            if len(ms) != 1:
                raise SystemExit(f"m2test: the steps of {st.label} need different cell maps")
            st_map[id(st)] = ms.pop()
            i += st.hold
    srec = b""
    for st in S:
        f = st.fault
        srec += struct.pack(">4H4h4hhHHH3HH", vid(st.fg), vid(st.bg), lid(st.spr), st.hold,
                            *[((r + 0x8000) & 0xFFFF) - 0x8000 for r in st.regs],
                            *st.dregs, st.sdx, 1 if a.painter else 0, st_map.get(id(st), 0), FLT[f[0]],
                            f[1] & 0xFFFF, f[2] & 0xFFFF, f[3] & 0xFFFF, st.tick & 0xFFFF)
    assert len(srec) == SE_SIZE * len(S)
    # painter blobs: cells and tile entries into free chip regions (outside the payload window)
    blobs = []
    cell_addr, te_tab = [], []
    if a.painter:
        regions = [("TCACHE", MAP["TCACHE"], MAP["TCACHE_SIZE"]), ("OCACHE", MAP["OCACHE"], MAP["OCACHE_SIZE"]),
                   ("S1", MAP["S1"], MAP["S1_SIZE"]), ("S3", MAP["S3"], MAP["S3_SIZE"]),
                   ("CCACHE", MAP["CCACHE"], MAP["CCACHE_SIZE"]), ("CLEAN", MAP["CLEAN"], MAP["CLEAN_SIZE"])]
        items = [("cell", i, b) for i, b in enumerate(paint["cells"])] + \
                [("te", i, te_bytes(t, fl)) for i, (t, fl) in enumerate(tes)]
        ri, used, cur = 0, 0, bytearray()
        placed = {}
        for kind, i, b in items:
            while used + len(b) > regions[ri][2]:
                if cur:
                    blobs.append((regions[ri][0], regions[ri][1], bytes(cur)))
                ri += 1
                used, cur = 0, bytearray()
                if ri >= len(regions):
                    raise SystemExit(f"m2test: painter data does not fit ({len(paint['cells'])} cells, {len(tes)} tile entries)")
            placed[(kind, i)] = regions[ri][1] + used
            cur += b
            used += len(b)
        if cur:
            blobs.append((regions[ri][0], regions[ri][1], bytes(cur)))
        cell_addr = [placed[("cell", i)] for i in range(len(paint["cells"]))]
        te_tab = [(2 * t + fl, placed[("te", i)]) for i, (t, fl) in enumerate(tes)]
        blobs.append(("BLANK", MAP["BLANK"], blank_bits()))
    store_info = None
    if not a.painter and "gfx" in m2.resolve_modules(a.modules) and \
            m2.module_kind("gfx", m2.resolve_modules(a.modules)["gfx"]) != "stub":
        # T6: the real gfx_decode reads a tile store (T5's format) and spr_snap its blank flags:
        # a store of every tile the schedule's states use, in S1 and S3 only (S2 lies in the
        # payload window, which this payload does not load in place), plus the blank flags.
        import stores
        tiles = stores.rom_tiles()
        spr_t, til_t = set(), set()
        for st in S:
            for k in range(st.hold):
                w = spr_at(st, k)[:, :5].astype(np.int64)
                nz = w.any(1)
                code = (((w[:, 2] & 0xFF) << 8) | (w[:, 3] & 0xFF)) % stores.N_SPR
                spr_t.update(int(t) for t in code[nz].tolist())
            for v in (st.fg, st.bg):
                codes = np.frombuffer(v, dtype=">u2").reshape(-1, 2)[:, 1].astype(np.int64) & (stores.N_TILE - 1)
                til_t.update(int(t) for t in codes.tolist())
        order = {"spr": sorted(spr_t), "tile": sorted(til_t)}
        c = stores.Content("m2test", order, {k: {t: (0, 0) for t in v} for k, v in order.items()}, [], {})
        stv = stores.build_store(c, tiles, fill=("S1", "S3"))
        for rn, (addr, data) in sorted(stv.regions.items()):
            if len(data):
                blobs.append((f"store_{rn}", addr, data))
        store_info = {"tiles": {k: len(v) for k, v in order.items()}, "regions": {rn: len(d) for rn, (_, d) in stv.regions.items()}}
    # data blob at DATA
    hdr_len = 64
    vram_blob = b"".join(sorted(vimg, key=vimg.get))
    off = hdr_len
    off_states = off
    off += len(srec)
    off_vram = (off + 15) & ~15
    off_lists = off_vram + len(vram_blob)
    list_tab_len = 4 * len(list_bytes)
    lofs, lb = [], b""
    base = off_lists + list_tab_len
    for b in list_bytes:
        lofs.append(base + len(lb))
        lb += b + bytes(len(b) & 1)
    off_maps = (base + len(lb) + 15) & ~15
    maps_blob = b"".join(m.astype(">u2").tobytes() for m in paint.get("maps", []))
    off_cells = off_maps + len(maps_blob)
    cells_blob = b"".join(struct.pack(">I", x) for x in cell_addr)
    off_te = off_cells + len(cells_blob)
    te_blob = b"".join(struct.pack(">II", k, x) for k, x in te_tab)
    hdr = b"M2TD" + struct.pack(">9I", len(S), off_states, off_vram, off_lists, len(list_bytes),
                                off_maps if a.painter else 0, off_cells if a.painter else 0,
                                off_te if a.painter else 0, len(te_tab))
    data = hdr + bytes(hdr_len - len(hdr)) + srec
    data += bytes(off_vram - len(data)) + vram_blob
    data += b"".join(struct.pack(">I", x) for x in lofs) + lb
    data += bytes(off_maps - len(data)) + maps_blob + cells_blob + te_blob
    if DATA_ADDR + len(data) > DATA_END:
        raise SystemExit(f"m2test: data is {len(data)} bytes, more than ${DATA_END - DATA_ADDR:X}")
    (out / "data.bin").write_bytes(data)
    blobs.insert(0, ("DATA", DATA_ADDR, data))
    # configuration and the generated include
    mods = m2.resolve_modules(a.modules)
    if a.painter:
        mods.pop("pf", None)
        mods.pop("spr", None)
    te = a.suite == "tickend"
    (gen / "m2tcfg.i").write_text(f"; generated by tools/amiga/m2test.py\nM2T_PAINT\t= {1 if a.painter else 0}\n"
                                  f"M2T_NEST\t= {a.nest}\nM2T_TE\t= {1 if te else 0}\n"
                                  f"M2T_TEFAULT\t= {1 if te and a.plant else 0}\n"
                                  f"M3_ALLOC\t= 1\n")  # m3s1g2: the suites keep testing r_alloc
    packed = []
    for name, dest, b in blobs:
        path, info = m2.shrink(b, 1, True)
        packed.append({"name": name, "dest": dest, "path": path, "bytes": len(b), "packed": info["packed"]})
    d = ["; generated by tools/amiga/m2test.py - do not edit", "\tcnop\t0,4"]
    for m, p in mods.items():
        d += ["\tcnop\t0,4", f"\tinclude\t\"{p}\"\t; {m}"]
    d += ["\tcnop\t0,4", "m2t_blobs:"]
    for i, b in enumerate(packed):
        d.append(f"\tdc.l\tm2t_blob_{i},${b['dest']:06X},1\t; {b['name']}")
    d += ["\tdc.l\t0", "\tcnop\t0,4"]
    for i, b in enumerate(packed):
        d += [f"m2t_blob_{i}:\tincbin\t\"{b['path']}\"", "\tdc.b\t0", "\tcnop\t0,4"]
    d.append("m2t_end:")
    (gen / "m2tdata.i").write_text("\n".join(d) + "\n")
    payload = out / "m2test.bin"
    lst = out / "m2test.lst"
    # T6: with the real pf.s the frame stripe needs M2_STRIPE (pf_header then shows the border until
    # line 50 and restores BRDRBLNK and COLOR00 there); the painter writes its own stripes.
    defs = [] if a.painter else ["M2_STRIPE=1"]
    m2.asm_bin(SRC, payload, "68020", [gen, ROOT / "src" / "hal", m2.SHRINKLER_SRC, ROOT], defs, lst)
    pb = payload.read_bytes()
    pend = MAP["LOADADDR"] + len(pb)
    if (len(pb) + 511) // 512 * 512 + MAP["LOADADDR"] > MAP["LOAD_LIMIT"]:
        raise SystemExit(f"m2test: payload ends at ${pend:06X}, beyond ${MAP['LOAD_LIMIT']:06X}")
    for b in packed:
        lo, hi = b["dest"], b["dest"] + b["bytes"]
        if lo < pend and MAP["LOADADDR"] < hi:
            raise SystemExit(f"m2test: blob {b['name']} ${lo:06X}-${hi - 1:06X} overlaps the payload (ends ${pend:06X})")
    boot_src, _ = m2.resolve_source("head", m2.BOOT_PATH, out, "boot")
    boot = out / "boot.bin"
    m2.asm_bin(boot_src, boot, "68000", [], [])
    adf = out / "m2test.adf"
    adf_build(boot, payload, adf, [], 1)
    syms = __import__("m1").symbols(lst)
    rep = {"adf": str(adf), "states": len(S), "steps": len(steps), "payload_bytes": len(pb),
           "payload_end": f"${pend:06X}", "data_bytes": len(data), "vram_images": len(vimg), "sprite_lists": len(lists),
           "modules": {m: str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p) for m, p in mods.items()},
           "painter": bool(a.painter), "nest": a.nest,
           "blobs": [{k: v for k, v in b.items() if k != "path"} for b in packed]}
    if a.painter:
        rep.update(cells=len(paint["cells"]), cell_maps=len(paint["maps"]), tile_entries=len(te_tab))
    rep["symbols"] = {k: f"${v:06X}" for k, v in syms.items() if k.startswith(("m2t_", "pf_", "spr_", "r_", "bq_"))}
    (out / "build.json").write_text(json.dumps(rep, indent=1) + "\n")
    return rep


# ============================================================================ run
def faulty_picture(R: MC.Renderer, ram: bytes, ex: dict, s: dict, st: State):
    """The picture the painter draws for slot s when its state carries a planted fault."""
    kind, p0, p1, p2 = st.fault
    p2b = ex["pal2bank"]
    if kind == "tag":
        pv = ex["prev"]
        return R.render_slot(ram, pv, p2b)["val"] if pv["tag"] else None
    pcs = MC.slot_pieces(ram, s).copy()
    fg, bg = MC.slot_vram(ram, s)
    mm = bool(s["flags"] & MC.api()["SNF_MODEMISS"])
    bgx, bgy, fgx, fgy = s["bgx"], s["bgy"], s["fgx"], s["fgy"]
    if kind == "scroll":
        bgx, fgx = bgx + 1, fgx + 1
        pcs[:, 0] -= 1
    if kind == "order":
        pcs[[p0, p1]] = pcs[[p1, p0]]
    v = R.render(fg, bg, bgx, bgy, fgx, fgy, pcs, p2b, mm)["val"].copy()
    if kind == "xor":
        v[p1, p0] ^= 1 << p2
    return v


def run(a, S: list[State], rep: dict, say) -> dict:
    import emu
    from PIL import Image
    R = MC.Renderer()
    e = emu.Emu("a1200", [Path(rep["adf"])], {"puae_floppy_speed": "0"})
    fail_dir = Path(a.out) / "fail"
    import shutil
    shutil.rmtree(fail_dir, ignore_errors=True)
    model_cache: dict = {}
    per = {st.label: {"case": st.case, "frames": 0, "exact": 0, "mismatch_px": 0, "unchecked": 0, "snap_bad": 0,
                      "fault": st.fault[0], "fault_caught": 0, "emu_eq_model": 0, "shown_tags": set()} for st in S}
    first_shown, snap_frames, lags = {}, {}, []
    totals = {"frames": 0, "checked": 0, "exact": 0, "no_slot": 0, "no_shadow": 0, "border_bad": 0, "snap_bad": 0,
              "frame_stripe": 0, "tag_stripe": 0, "slot_rules": {}}
    bad_saved = 0
    done_at = None
    started = None
    last_tick = -1
    cache: dict = {}
    t0 = time.time()
    tlog = {}
    te = a.suite == "tickend"
    tl_addr, tl_n, kmask = (TLOG_TE, TLOG_N_TE, 0x7FF) if te else (TLOG, TLOG_N, 0xFFFF)
    samples: dict = {}
    for f in range(a.max_frames):
        e.run(1)
        ram = e.chip_ram()
        if ram[MT:MT + 4] != b"M2T1":
            continue
        phase, tick = struct.unpack_from(">II", ram, MT + 4)
        if bytes(ram[STATUS + 0x18:STATUS + 0x1C]) == b"CRSH":
            vec, pc = struct.unpack_from(">II", ram, MT + 36)
            say(f"CRASH: vector offset ${vec:03X} PC ${pc:06X} at frame {f}")
            totals["crash"] = {"vector_offset": vec, "pc": pc, "frame": f}
            break
        if phase < 2:
            continue
        if started is None:
            started = f
        if phase == 3 and done_at is None:
            done_at = f
        if done_at is not None and f > done_at + 8:
            break
        for t in range(max(last_tick, tick - tl_n + 1), tick):
            s_, k_ = struct.unpack_from(">HH", ram, tl_addr + 4 * (t % tl_n))
            if s_ != 0xFFFF:
                tlog[t] = (s_, k_ & kmask)
        last_tick = tick
        img = e.screenshot()
        try:
            res = MC.check_frame(img, ram, R, rule="auto", cache=cache)
        except ValueError as ex_:
            totals.setdefault("errors", []).append(str(ex_))
            continue
        totals["frames"] += 1
        totals["frame_stripe"] += res["frame_stripe"] is not None
        totals["tag_stripe"] += res["tag_stripe"] is not None
        totals["slot_rules"][res["slot_rule"]] = totals["slot_rules"].get(res["slot_rule"], 0) + 1
        if res["status"] == "no-slot":
            if res["commits"] == 0:
                totals["before_first_commit"] = totals.get("before_first_commit", 0) + 1
            else:
                totals["no_slot"] += 1
                if len(totals.setdefault("no_slot_at", [])) < 12:
                    lt = tlog.get(tick - 1)
                    totals["no_slot_at"].append({"frame": f, "state": S[lt[0]].label if lt and lt[0] < len(S) else None,
                                                 **{k_: res.get(k_) for k_ in ("frame_stripe", "late_frame_stripe",
                                                                                "cur_tag", "prev_tag", "ram_frames")}})
            continue
        ex = MC.read_export(ram)
        s = ex[res["slot"]]
        tag = s["tag"]
        tk = tag - 1
        if tk not in tlog:
            totals.setdefault("tag_without_log", 0)
            totals["tag_without_log"] += 1
            continue
        si, k = tlog[tk]
        st = S[si]
        p = per[st.label]
        p["frames"] += 1
        p["shown_tags"].add(tag)
        first_shown.setdefault(tag, res["frame_stripe"])
        snap_frames[tag] = s["snapframe"]
        if res["frame_stripe"] is not None:
            lags.append(res["frame_stripe"] - s["snapframe"])
        # snapshot check: the slot's content against what the test wrote for that tick
        w = expected_export(written(st, k))
        sb = []
        if [s["bgx"], s["bgy"], s["fgx"], s["fgy"]] != list(w["scroll"]):
            sb.append(f"scroll {[s['bgx'], s['bgy'], s['fgx'], s['fgy']]} want {list(w['scroll'])}")
        fgv, bgv = MC.slot_vram(ram, s)
        if fgv is not None and (fgv != w["fgvram"] or bgv != w["bgvram"]):
            sb.append("VRAM shadow differs")
        if fgv is not None or s["npieces"]:
            pc = MC.compare_pieces(MC.slot_pieces(ram, s), w["pieces"])
            if not pc["equal"]:
                sb.append(f"pieces {pc}")
        if sb:
            p["snap_bad"] += 1
            totals["snap_bad"] += 1
            p.setdefault("snap_notes", sb[:3])
        if res["status"] == "no-shadow":
            p["unchecked"] += 1
            totals["no_shadow"] += 1
            continue
        totals["checked"] += 1
        totals["border_bad"] += res["border_bad"] > 0
        ok = res["status"] == "exact"
        p["exact"] += ok
        if ok and st.fault[0] == "none" and st.case not in samples:      # one saved exact frame per case
            samples[st.case] = f
            (Path(a.out) / "samples").mkdir(exist_ok=True)
            Image.fromarray(img).save(Path(a.out) / "samples" / f"{st.case}.png")
            (Path(a.out) / "samples" / f"{st.case}.chip").write_bytes(ram)
        p["mismatch_px"] += res["self_mismatch"] or 0
        totals["exact"] += ok
        if st.rv is not None and res["status"] in ("exact", "mismatch"):
            key = ("rv",) + st.rv
            if key not in model_cache:
                model_cache[key] = R.render_mame(MC.MameRef(Path(st.rv[0])).r_state(st.rv[1]), ex["pal2bank"])["val"]
            ox, oy = MC.WIN_OFF
            win = MC.decode_screen(img)[0][oy:oy + MC.WIN_H, ox:ox + MC.WIN_W]
            mm = int((win != model_cache[key]).sum())
            p["mame_checked"] = p.get("mame_checked", 0) + 1
            p["mame_exact"] = p.get("mame_exact", 0) + (mm == 0)
            totals["mame_checked"] = totals.get("mame_checked", 0) + 1
            totals["mame_exact"] = totals.get("mame_exact", 0) + (mm == 0)
        if st.fault[0] != "none":
            # the painter drew a planted fault: the picture must equal the predicted faulty one,
            # and m2check must report a mismatch against the export
            key = ("f", tag, res["slot"])
            if key not in model_cache:
                model_cache[key] = faulty_picture(R, ram, ex, s, st)
            fp = model_cache[key]
            ox, oy = MC.WIN_OFF
            win = MC.decode_screen(img)[0][oy:oy + MC.WIN_H, ox:ox + MC.WIN_W]
            if fp is not None and int((win != fp).sum()) == 0:
                p["emu_eq_model"] += 1
            p["fault_caught"] += not ok
        elif not ok and bad_saved < 40:
            bad_saved += 1
            MC.check_frame(img, ram, R, rule="auto", diff_png=fail_dir / f"f{f:05d}_{st.label}.png")
            p.setdefault("first_bad", {k_: res.get(k_) for k_ in ("self_mismatch", "bbox", "bad_by_layer",
                                                                  "border_bad", "nonpen", "slot", "slot_rule")})
    if started is not None and done_at is None:
        totals["unfinished"] = True
    ram = e.chip_ram()
    mt = struct.unpack_from(">13I", ram, MT)
    totals.update(emu_frames=e.frames_run, started_frame=started, wall_s=round(time.time() - t0, 1),
                  ticks=mt[2], snaps=mt[11], busy_vertb=mt[8], phase=mt[1], states=len(S))
    if te:
        # per case: tick ends by the renderer's state (index 1-4 as m2test.s, 0: not ended), ticks a
        # VERTB found running, VERTB fallback snapshots
        cases: dict = {}
        for t in range(max(0, mt[2] - tl_n), mt[2]):
            s_, k_ = struct.unpack_from(">HH", ram, tl_addr + 4 * (t % tl_n))
            if s_ >= len(S):
                continue
            c = cases.setdefault(S[s_].case, {"ticks": 0, "path": [0] * 8, "busy": 0, "fallback": 0})
            c["ticks"] += 1
            c["path"][k_ >> 13] += 1
            c["busy"] += k_ >> 11 & 1
            c["fallback"] += k_ >> 12 & 1
        ext = struct.unpack_from(">5I", ram, MT + 56)
        rv = __import__("m2map").symbols()["R_VARS"]
        totals["tickend"] = {"cases": cases, "tick_end_paths_1_4": list(ext[:4]), "fallback_snaps": ext[4],
                             "yields": struct.unpack_from(">I", ram, rv + 140)[0],
                             "resumed_in_vertb": struct.unpack_from(">I", ram, rv + 144)[0]}
    totals["export"] = {k: v for k, v in MC.read_export(ram)["status"].items()}
    totals["stats"] = MC.read_stats(ram)
    totals["latency_frames_snapshot_to_screen"] = (
        {"min": int(min(lags)), "median": float(np.median(lags)), "max": int(max(lags))} if lags else None)
    Image.fromarray(e.screenshot()).save(Path(a.out) / "last.png")
    (Path(a.out) / "last.chip").write_bytes(ram)
    for p in per.values():
        p["shown_tags"] = len(p["shown_tags"])
    return {"totals": totals, "states": per}


def verdict(res: dict, planted: dict, painter: bool, te: bool = False) -> tuple[bool, list[str]]:
    T, P = res["totals"], res["states"]
    notes = []
    ok = "crash" not in T and not T.get("unfinished") and T["frames"] > 0
    if "crash" in T:
        notes.append("crash")
    if T.get("unfinished"):
        notes.append("schedule not finished")
    never = [k for k, v in P.items() if v["frames"] == 0]
    if never:
        ok = False
        notes.append(f"states never on screen: {never[:8]}")
    if T["snap_bad"]:
        ok = False
        notes.append(f"snapshot check failed in {T['snap_bad']} frames")
    if T["no_slot"]:
        ok = False
        notes.append(f"{T['no_slot']} frames whose shown render is in no export slot")
    if T["border_bad"]:
        ok = False
        notes.append(f"{T['border_bad']} frames with a lit border outside the stripe zone (a late VERTB or a cut header)")
    if T.get("tag_without_log"):
        ok = False
        notes.append(f"{T['tag_without_log']} frames whose shown tag has no tick-log entry")
    if T.get("errors"):
        ok = False
        notes.append(f"{len(T['errors'])} frames could not be decoded: {T['errors'][:2]}")
    rv_bad = [k for k, v in P.items() if v["case"] == "rv" and v.get("mame_checked") and v["mame_exact"] != v["mame_checked"]]
    if rv_bad:
        ok = False
        notes.append(f"MAME check (R(V) states) failed: {rv_bad}")
    if te:
        tt = T.get("tickend") or {}
        for case, (what, cond) in TE_NEED.items():
            c = tt.get("cases", {}).get(case)
            if not c or not cond(c):
                ok = False
                notes.append(f"tick-end case {case}: {what} not reached ({c})")
        if not tt.get("yields") or not tt.get("resumed_in_vertb"):
            ok = False
            notes.append(f"tick-end suite: suspensions {tt.get('yields')}, completed in a VERTB {tt.get('resumed_in_vertb')}")
    if painter or te:
        clean_bad = [k for k, v in P.items() if v["fault"] == "none" and v["exact"] != v["frames"]]
        if clean_bad:
            ok = False
            notes.append(f"states with mismatching frames: {clean_bad[:8]}")
        for lab, kind in planted.items():
            v = P[lab]
            if not (v["frames"] and v["fault_caught"] == v["frames"] and v["emu_eq_model"] == v["frames"]):
                ok = False
                notes.append(f"planted {kind} in {lab}: frames {v['frames']} caught {v['fault_caught']} "
                             f"emulated == predicted {v['emu_eq_model']}")
    return ok, notes


# ============================================================================ planner cases offline
def cmd_planner(a) -> int:
    """The targeted planner cases (design 4.5) through the offline model: each group of states
    becomes a capture stream and a workload (tools/analysis/m2_workload.py extract), planned by
    m2_cachesim.RenderSim (planner "minimal", double buffering, one render per state) and replayed
    on pixels by `m2_cachesim.py check`: the reference plan must be exact, and its trace must show
    the rule at work (objects redrawn although unchanged). Then a compact re-implementation of the
    same planner runs with each rule removed: the removal must show up as wrong pixels in these
    cases (a test that cannot fail would prove nothing)."""
    import m2_cachesim as CS
    import m2_workload as WL
    out = Path(a.out) / "planner"
    out.mkdir(parents=True, exist_ok=True)
    S = [st for st in schedule("core") if st.case in ("planner_order", "planner_word")]
    res = {}
    for group in ("planner_order", "planner_word"):
        sts = [st for st in S if st.case == group]
        rows = [written(st, k) for st in sts for k in range(st.hold)]
        cap = out / f"{group}.vfr.gz"
        write_vfr(cap, rows)
        wl = out / f"{group}_workload.npz"
        z = lambda fr: (np.zeros(len(fr), int), np.zeros(len(fr), int), np.ones(len(fr), int))  # noqa: E731
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            WL.extract(cap, wl, z, False, None)
        chk = CS.check(wl, "grid", 1, 0, len(rows), 2, costs={"planner": "minimal"})
        W = WL.Workload(wl, "grid")
        sim = CS.RenderSim(W, nbuf=2, costs=CS.Costs(planner="minimal"))
        sim.trace = []
        trace = []
        for i in range(W.n):
            rec = sim.render(i)
            ops = [op[0] for op in sim.trace]
            trace.append({"render": i, "buffer": i % 2, "objects": rec["w_obj"], "drawn": rec["w_dirty_obj"],
                          "restore_blits": rec["w_blits"] - 8 * rec["w_dirty_obj"], "ops": {o: ops.count(o) for o in set(ops)}})
        mut = {m: plan_replay(rows, m)["bad_renders"] for m in ("no_order_rule", "pixel_dirty_test", "visible_only_draws")}
        res[group] = {"renders": len(rows), "rendersim_check": {k: chk[k] for k in ("renders", "bad_renders", "bad_pixels")},
                      "rendersim_trace": trace, "replay_rules_on": plan_replay(rows, None),
                      "replay_rule_removed_bad_renders": mut}
    (out / "planner.json").write_text(json.dumps(res, indent=1) + "\n")
    ok = all(r["rendersim_check"]["bad_renders"] == 0 and r["replay_rules_on"]["bad_renders"] == 0 for r in res.values())
    ok &= res["planner_order"]["replay_rule_removed_bad_renders"]["no_order_rule"] > 0
    ok &= res["planner_word"]["replay_rule_removed_bad_renders"]["pixel_dirty_test"] > 0
    ok &= res["planner_word"]["replay_rule_removed_bad_renders"]["visible_only_draws"] > 0
    for g, r in res.items():
        print(g, json.dumps({k: v for k, v in r.items() if k != "rendersim_trace"}))
        for t in r["rendersim_trace"]:
            print("   ", json.dumps(t))
    print("PLANNER CASES", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def write_vfr(path: Path, rows: list[dict]):
    """A capture stream (tools/mame/lua/video_capture.lua format) whose tick-end snapshots
    (m2_workload.py: snapshot i = VRAM and fixed entries of frame i, list and registers of frame
    i + 1) are exactly the given states."""
    import gzip
    from video_capture_io import HDR
    n = len(rows)
    lst = np.zeros(1024, bool)
    lst[50:350] = True
    with gzip.open(path, "wb") as f:
        for j in range(n + 1):
            cur, prv = rows[min(j, n - 1)], rows[max(j - 1, 0)]
            spr = np.where(lst[:, None], prv["spr"], cur["spr"]).astype(np.uint16)
            regs = prv["regs"]
            bgx, bgy, fgx, fgy = prv["scroll"]
            f.write(HDR.pack(b"VFR1", j, 0, 0, 0, 0, 0, *([-1] * 10), *[r & 0xFFFF for r in regs], fgx, fgy, bgx, bgy, 0))
            f.write(cur["fg"] + cur["bg"] + bytes(0x600) + spr.astype(">u2").tobytes())


def plan_replay(rows: list[dict], mutate: str | None) -> dict:
    """A compact re-implementation of the minimal planner (design 4.5) over 2 buffers, on a pixel
    canvas, against a full render, with optional rule mutations (for the targeted cases only)."""
    R = MC.Renderer()
    p2b = np.tile(np.arange(16), 3)
    wx_prev, unwrapped = None, 0
    bufs = [None, None]
    bad = []
    for n, w in enumerate(rows):
        bgx, bgy, fgx, fgy = w["scroll"]
        if wx_prev is not None:
            unwrapped += ((bgx - wx_prev + 256) & 511) - 256
        wx_prev = bgx
        wx = 100000 + unwrapped              # world x of window pixel 0 (any fixed origin)
        pcs = MC.pieces_from_mame(w["spr"], True)
        full = R.render(w["fg"], w["bg"], bgx, bgy, fgx, fgy, pcs, p2b)["val"]
        bgonly = R.render(w["fg"], w["bg"], bgx, bgy, fgx, fgy, pcs[:0], p2b)["val"]
        # world canvas over the word columns the window touches
        c0, c1 = wx // 16, (wx + 319) // 16
        X0, X1 = 16 * c0, 16 * (c1 + 1)
        objs = [(int(p[0]) + wx, int(p[1]), int(p[2]), int(p[3])) for p in pcs]
        b = n % 2
        B = bufs[b]
        # clean background over the canvas columns (window pixels + the column margins)
        clean = np.zeros((240, X1 - X0), np.int16)
        bgw = R.render(w["fg"], w["bg"], (X0 - wx + bgx) & 511, bgy, (X0 - wx + fgx) & 511, fgy, pcs[:0], p2b)
        ext = R.render(w["fg"], w["bg"], (X0 - wx + bgx + 320) & 511, bgy, (X0 - wx + fgx + 320) & 511, fgy, pcs[:0], p2b)
        clean[:, :320] = bgw["val"][:, :min(320, X1 - X0)]
        if X1 - X0 > 320:
            clean[:, 320:] = ext["val"][:, :X1 - X0 - 320]
        if B is None or B["X0"] != X0 or B["X1"] != X1 or (B["bg"] != clean).any():
            canvas = clean.copy()
            dirty_all = True
            old = []
        else:
            canvas = B["canvas"].copy()
            dirty_all = False
            old = B["objs"]

        def rect(o):
            return (o[0], o[1], o[0] + 16, o[1] + 16)

        def ov(r, q):
            return r[0] < q[2] and q[0] < r[2] and r[1] < q[3] and q[1] < r[3]
        olds = list(old)
        match = [-1] * len(objs)
        for i, o in enumerate(objs):
            if o in olds:
                j = olds.index(o)
                match[i] = j
                olds[j] = None
        vanished = [o for o in olds if o is not None]
        dirty = [dirty_all or m < 0 for m in match]
        if mutate != "no_order_rule":
            mk = [i for i in range(len(objs)) if match[i] >= 0]
            for ia in range(len(mk)):
                for ib in range(ia + 1, len(mk)):
                    i1, i2 = mk[ia], mk[ib]
                    if match[i1] > match[i2] and ov(rect(objs[i1]), rect(objs[i2])):
                        dirty[i1] = dirty[i2] = True
        stale = [(r[0] // 16 * 16, r[1], (r[2] + 15) // 16 * 16, r[3]) for r in map(rect, vanished)]
        test = [rect(o) for o in vanished] if mutate == "pixel_dirty_test" else stale
        for r in stale:                          # restore from the clean background, whole words
            x0, x1 = max(r[0], X0) - X0, min(r[2], X1) - X0
            y0, y1 = max(r[1], 0), min(r[3], 240)
            if x0 < x1 and y0 < y1:
                canvas[y0:y1, x0:x1] = clean[y0:y1, x0:x1]
        for i, o in enumerate(objs):
            if not dirty[i] and any(ov(rect(o), r) for r in test):
                dirty[i] = True
        for i in range(len(objs)):
            if not dirty[i] and any(dirty[j] and ov(rect(objs[j]), rect(objs[i])) for j in range(i)):
                dirty[i] = True
        spr = MC.tiles()["sprites"]
        for i, o in enumerate(objs):
            if not dirty[i]:
                continue
            x, y, t, at = o
            img = spr[t][:, ::-1] if at & 0x80 else spr[t]
            lo, hi = (X0, X1) if mutate != "visible_only_draws" else (wx, wx + 320)
            for yy in range(16):
                if not 0 <= y + yy < 240:
                    continue
                for xx in range(16):
                    X = x + xx
                    if lo <= X < hi and img[yy, xx]:
                        canvas[y + yy, X - X0] = (at & 15) * 16 + img[yy, xx]
        shown = canvas[:, wx - X0:wx - X0 + 320]
        nbad = int((shown != full).sum())
        if nbad:
            bad.append({"render": n, "pixels": nbad})
        bufs[b] = {"canvas": canvas, "objs": objs, "X0": X0, "X1": X1, "bg": clean}
    return {"renders": len(rows), "bad_renders": len(bad), "bad": bad[:6]}


# ============================================================================ CLI
def cmd_cases(a) -> int:
    S = schedule(a.suite)
    cases: dict = {}
    for st in S:
        c = cases.setdefault(st.case, {"states": 0, "steps": 0})
        c["states"] += 1
        c["steps"] += st.hold
    for st in S:
        print(f"{st.case:14s} {st.label:34s} hold {st.hold:3d} regs {list(st.regs)} dregs {list(st.dregs)} "
              f"sdx {st.sdx} {st.note}")
    print(json.dumps(cases))
    return 0


def cmd_run(a) -> int:
    S = schedule(a.suite)
    if MISSING and not a.allow_missing:
        raise SystemExit("m2test: inputs not found (their states and checks would be missing; "
                         "--allow-missing runs without them):\n  " + "\n  ".join(MISSING))
    te = a.suite == "tickend"
    planted = plant_faults(S) if a.plant and not te else {}
    if a.plant and not a.painter and not te:
        raise SystemExit("--plant needs --painter (the faults are planted by the painter)")
    if te and __import__("m2").resolve_modules(a.modules)["r_main"].parent.name == "stub":
        raise SystemExit("--suite tickend needs the real r_main (the stub has no tick-end render)")
    Path(a.out).mkdir(parents=True, exist_ok=True)
    rep = build(a, S)
    print(json.dumps({k: rep[k] for k in ("adf", "states", "steps", "payload_bytes", "data_bytes", "painter")}
                     | ({"cells": rep["cells"], "tile_entries": rep["tile_entries"]} if a.painter else {})))
    if a.build_only:
        return 0
    import emu
    out_fd = emu._quiet_fds(Path(a.out) / "core.log")
    say = lambda msg: os.write(out_fd, (msg + "\n").encode())  # noqa: E731
    res = run(a, S, rep, say)
    ok, notes = verdict(res, planted, a.painter, te)
    if MISSING:
        notes.append(f"run without {len(MISSING)} missing inputs (--allow-missing): {MISSING[:3]}")
    res.update(build=rep, planted=planted, pass_=ok, notes=notes, missing_inputs=list(MISSING),
               options={"modules": a.modules, "painter": a.painter, "plant": a.plant, "suite": a.suite, "nest": a.nest})
    (Path(a.out) / "results.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    cases: dict = {}
    for lab, p in res["states"].items():
        c = cases.setdefault(p["case"], {"states": 0, "frames": 0, "exact": 0, "unchecked": 0, "snap_bad": 0,
                                         "mismatch_px": 0})
        c["states"] += 1
        for k in ("frames", "exact", "unchecked", "snap_bad", "mismatch_px"):
            c[k] += p[k]
    for name, c in cases.items():
        say(f"{name:14s} " + " ".join(f"{k} {v}" for k, v in c.items()))
    say("totals: " + json.dumps({k: v for k, v in res["totals"].items() if k not in ("export", "stats")}))
    say(("PASS" if ok else "FAIL") + (": " + "; ".join(notes) if notes else ""))
    emu._flush_c_stdio()
    os._exit(0 if ok else 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--modules", default="all=stub")
    r.add_argument("--painter", action="store_true", help="pf and spr from the test fixture in m2test.s")
    r.add_argument("--plant", action="store_true", help="plant five faults in the emulated picture (painter)")
    r.add_argument("--suite", default="core", choices=("core", "full", "quick", "tickend"))
    r.add_argument("--nest", type=int, default=1, choices=(0, 1))
    r.add_argument("--max-frames", type=int, default=20000)
    r.add_argument("--build-only", action="store_true")
    r.add_argument("--allow-missing", action="store_true",
                   help="run even if some inputs of the schedule (references, captures) are missing")
    r.add_argument("--out", default=str(OUT))
    c = sub.add_parser("cases")
    c.add_argument("--suite", default="core", choices=("core", "full", "quick", "tickend"))
    p = sub.add_parser("planner")
    p.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    return {"run": cmd_run, "cases": cmd_cases, "planner": cmd_planner}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
