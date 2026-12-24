#!/usr/bin/env python3
"""M2 playfield display test: step 1's spike D and T1's acceptance test of src/hal/pf.s.

  tools/.venv/bin/python tools/amiga/pftest.py run [--spike] [--max-frames N] [--build-only]
  tools/.venv/bin/python tools/amiga/pftest.py scenes [--max-frames N]
  tools/.venv/bin/python tools/amiga/pftest.py bench [--define PFTB_BIT=N] [--define PFTB_HPAD=N]
  tools/.venv/bin/python tools/amiga/pftest.py game --scenario m1_stage1|m1_attract|m1_demo
  tools/.venv/bin/python tools/amiga/pftest.py selftest
  tools/.venv/bin/python tools/amiga/pftest.py explore [--jobs 4] [--only NAME ...]

Everything is emulated (PUAE, A1200 model of tools/amiga/emu.py, headless). Outputs go to
build/m2/t1/ (pf mode: run/, scenes/, bench/, selftest/; spike mode: spike/), never into the
step-1 directories.

run (pf mode, the default; measurement 1 of m2-design section 10 with T1's own display code)
  1. Builds a schedule of display states and a synthetic world: a tile store of random tiles
     (no game data), tables of raw VRAM cell values, a procedural VRAM in which each tilemap
     column holds the world column nearest to the window (as the game streams its maps), and
     pokes of single cells. The schedule covers all 64 fine positions in both buffers and both
     directions, steps of 1-255 px, fixed vertical offsets, both exact ends of the 4 KB slack
     (x = -32,767 and +32,832) and the rebase one pixel past them, scene changes, cell
     changes on both layers, pal2bank changes (permuted, merged, one layer only; with and
     without a scroll), FG offsets (column, row, inside a cell, mode miss), cell-cache
     pressure and copper flips at many beam positions.
  2. The payload (src/test/pftest.s with PFT_PF = 1) renders every state with src/hal/pf.s
     (pf_snap, pf_view, pf_prepare, pf_emit, pf_header), the T0 blit stub in direct mode and a
     test gfx_decode over the pre-decoded store, and flips with copper chains as in step 1.
  3. Every emulated frame is compared pixel by pixel with the expected picture: the window
     against a reference render of the state's VRAM and scroll (MAME's composition: BG opaque,
     FG pen 0 transparent, pixel = bank x 16 + pen through the $RGF debug palette, bank =
     the state's pal2bank of the palette), the frame-number stripe on top, black elsewhere.
  4. After the run: per state, the payload's log (x, origin, plane pointer, BPLCON1, Y, full
     redraw, cells into the clean background, column and cell copies, cell-cache misses and
     accesses, dirty-list entries, copy words) against an independent Python model of pf.s;
     first-shown frame against the commit; the shown-buffer bit against the picture.
  5. Exit code 0 only if: every frame exact, every non-probe state's log and timing right,
     every state shown, every state's expected first frame inside the captured frames, the
     shown bit right in every frame, the run complete (phase 3, all states), no shown-bit wait
     timeout outside the probes, and pf's own error counters zero. Probe cases (a chain WAIT at
     line 312, hpos $C0-$E2) are reported as findings.

run --spike: step 1's spike D unchanged (the payload's own CPU-drawn pattern and display
  code), with the same global checks.

scenes: M1's bgtest snapshots (MAME captures, both layers) re-run at 8 planes through pf.s,
  plus real-VRAM scroll sweeps and FG offsets. ROM-derived data stays under build/.

bench: microbenchmarks (pftest.s PFT_BENCH): cell composition per cell, the cell-cache hit
  and miss paths, the display header's copper time with and without M3-style palette loads,
  the shown-buffer bit's landing time and margin for three display-list orders, and a delay
  sweep: 0-15 copper no-op moves before MOVE INTREQ until the VERTB handler's very first read
  sees the old bit (the margin in units of 4 CCK). --define PFTB_BIT=N measures another bit;
  --define PFTB_HPAD=N moves the test handler to 16 n + N bytes (its timing depends on it).

selftest: planted faults. (a) in the expectation, on a saved pf-mode frame: 1, 16 and 64 px
  shifts, a line shift, another state's VRAM, swapped planes, one bank bit, another pal2bank;
  each must mismatch. (b) in the payload itself: PFT_PLANT=1 (plane pointers without the
  "- 1": wrong at d = 0), PFT_PLANT=2 (one stale cell) and PFT_PLANT=3 (pf never sees a
  pal2bank change): each run must fail, and where expected.

explore: step 1's register variants (spike mode) and the raw fetch-model fit.

Screenshot geometry (measured): emu.py's frame is 360x287, one pixel per lores pixel and one
row per PAL line; window pixel (0,0) (DIWSTRT $3481) is at (20,26).
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "amiga"))

PY = ROOT / "tools" / ".venv" / "bin" / "python"
VASM = ROOT / "tools" / "bin" / "vasmm68k_mot"
T1 = ROOT / "build" / "m2" / "t1"
OUT = T1 / "spike"                   # spike mode (step 1 wrote build/m2s1/display/)
SRC = ROOT / "src" / "test" / "pftest.s"

# --- constants of src/test/pftest.s ----------------------------------------------------------
STATUS = 0x1FF000
SLOG = 0x1D0000
BUF = (0x141000, 0x15B000)
BMSIZE = 106496
SLACK = 4096
LINEB = 384
ROWB = 48
XMIN, XMAX = -32767, 32832
INVALID = -(1 << 31)
ORG0 = 0xC0000000 - (1 << 32)        # initial origin: forces a rebase
WIN_W, WIN_H = 320, 240
FRAME_W, FRAME_H = 360, 287
WIN_OFF = (20, 26)                   # expected; measured by the search on the first frame
LINE_CC, FRAME_LINES = 227, 313
FRAME_CC = LINE_CC * FRAME_LINES
SEED = 0x4D3253                      # R table seed (synthetic data)

DESIGN = {"DDFSTRT_V": 0x18, "DDFSTOP_V": 0xA0, "BPLMOD_V": 336, "FMODE_V": 3, "PTRADJ": 0}


def rtable() -> np.ndarray:
    return np.random.default_rng(SEED).integers(0, 65536, 4096, dtype=np.int64)


def s_of(w):
    return ((np.asarray(w, dtype=np.int64) * 0x9E3779B1) & 0xFFFFFFFF) >> 16


# ============================================================================== spike mode
@dataclass
class St:
    wx: int
    y: int = 0
    L: int = 0          # chain WAIT line (0 = none)
    Lh: int = 0         # chain WAIT hpos
    lmin: int = 56      # commit window [lmin, lmax)
    lmax: int = 250
    mode: int = 0       # 0 = COP2LC + COPJMP2 strobe, 1 = COP2LC only (entered by the next header)
    hold: int = 1
    case: str = ""


@dataclass
class Sim:
    """Python model of the spike payload's state processing (docs/m2-design.md 3.2)."""
    org: list = field(default_factory=lambda: [ORG0, ORG0])
    own: list = field(default_factory=lambda: [[INVALID] * 24, [INVALID] * 24])
    n: int = 0

    def x_of(self, b: int, wx: int) -> int:
        return wx - self.org[b]

    def step(self, st: St) -> dict:
        b = self.n & 1
        self.n += 1
        x = st.wx - self.org[b]
        rebased = not (XMIN <= x <= XMAX)
        if rebased:
            self.org[b] = st.wx & -16
            x = st.wx - self.org[b]
            self.own[b] = [INVALID] * 24
        cl, cr = x >> 4, (x + 319) >> 4
        ncols = 0
        for c in range(cl, cr + 1):
            w = c + (self.org[b] >> 4)
            r = (c + 24 * 4096) % 24
            if self.own[b][r] != w:
                self.own[b][r] = w
                ncols += 1
        base = BUF[b] + SLACK
        p0 = base + ((x - 1) >> 6) * 8 + LINEB * st.y
        d = (-x) & 63
        con1 = (d & 15) * 0x11 | ((d >> 4) & 3) * 0x4400
        fetch = (p0 - BUF[b], p0 + LINEB * (WIN_H - 1) + LINEB - 1 - BUF[b])
        draw = (base + 2 * cl - BUF[b], base + 2 * cr + ROWB * 2047 + 1 - BUF[b])
        return {"buf": b, "x": x, "org": self.org[b], "p0": p0, "d": d, "con1": con1,
                "rebased": rebased, "ncols": ncols, "fetch": fetch, "draw": draw,
                "in_bitmap": 0 <= fetch[0] and fetch[1] < BMSIZE and 0 <= draw[0] and draw[1] < BMSIZE}


def schedule() -> list[St]:
    sts: list[St] = []
    sim = Sim()
    wx = 1000

    def add(case, **kw):
        nonlocal wx
        st = St(wx=wx, case=case, **kw)
        sts.append(st)
        sim.step(st)

    add("init")
    add("init")
    for case, step in (("fine_right_1px", 1), ("fine_left_1px", -1)):
        for i in range(129):
            if i != 64:
                wx += step
            add(case)
    for k in (2, 3, 15, 16, 64, 383):
        n = 16 if k == 383 else 40
        for case, step in ((f"step{k}_right", k), (f"step{k}_left", -k)):
            for _ in range(n):
                wx += step
                add(case)
    for y in list(range(17)) + list(range(16, -1, -1)):
        wx += 7 if len(sts) % 2 else -5
        add("vertical_y", y=y)
    for case, lim, big in (("slack_right", XMAX, 3000), ("slack_left", XMIN, -3000)):
        sgn = 1 if big > 0 else -1
        while (lim - sim.x_of(len(sts) & 1, wx + big)) * sgn >= 400:
            wx += big
            add(case + "_travel")
        for j in range(65, -1, -1):
            for _ in range(2):
                wx = sim.org[len(sts) & 1] + lim - sgn * j
                add(case, y=16 if sgn > 0 else 0)
        for _ in range(2):
            wx += sgn
            add(case + "_rebase")
        for _ in range(6):
            wx += 3 * sgn
            add(case + "_after")
    for jump in (100003, -250011):
        wx += jump
        add("jump")
        wx += 1
        add("jump")
    for L in (0, 52, 60, 100, 200, 255, 256, 291, 292, 300, 311, 312):
        wx += 5
        lmax = L - 1 if L > 57 else 250
        add("flip_strobe", L=L, lmax=min(lmax, 250), hold=2)
    for Lh in (0xC0, 0xD0, 0xD4, 0xD6, 0xD8, 0xDA, 0xDC, 0xDE, 0xE0, 0xE2):
        wx += 5
        add(f"flip_strobe_probe_L312_h{Lh:02X}", L=312, Lh=Lh, hold=2)
        wx += 5
        add("flip_probe_recovery", hold=2)
    wx += 5
    add("flip_strobe_after_wait_line", L=100, lmin=150, lmax=250, hold=2)
    for L in (0, 60, 150, 291, 300, 312):
        wx += 5
        add("flip_header", L=L, mode=1, lmin=60, lmax=250, hold=2)
    for _ in range(3):
        wx += 2
        add("end", hold=2)
    return sts


def simulate(sts: list[St]) -> list[dict]:
    sim = Sim()
    return [sim.step(st) for st in sts]


def make_data(sts: list[St]) -> bytes:
    r = rtable()
    r2 = np.concatenate([r, r[:2048]]).astype(">u2").tobytes()
    tab = b"".join(struct.pack(">ihHHHHBB", st.wx, st.y, st.L, st.Lh, st.lmin, st.lmax,
                               st.mode, st.hold) for st in sts)
    off_tab = 16
    off_r = off_tab + len(tab)
    return b"PFTD" + struct.pack(">III", len(sts), off_tab, off_r) + tab + r2


def _boot_and_adf(out: Path, payload: Path) -> Path:
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-o", str(out / "boot.bin"),
                    str(ROOT / "src/boot/boot.s")], check=True)
    subprocess.run([str(PY), str(ROOT / "tools/amiga/adf.py"), "build", "--boot", str(out / "boot.bin"),
                    "--payload", str(payload), "--out", str(out / "pftest.adf")],
                   check=True, stdout=subprocess.DEVNULL)
    return out / "pftest.adf"


def build(out: Path, sts: list[St], defs: dict | None = None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    (out / "pftest_data.bin").write_bytes(make_data(sts))
    dl = [f"-D{k}={v}" for k, v in (defs or {}).items()]
    subprocess.run([str(VASM), "-Fbin", "-m68020", "-quiet", *dl, "-I", str(out),
                    "-o", str(out / "pftest.bin"), str(SRC)], check=True, cwd=ROOT)
    return _boot_and_adf(out, out / "pftest.bin")


def expected_pens(r: np.ndarray, b: int, wx: int, y: int) -> np.ndarray:
    """uint8[240,320]: pens of the window for buffer b at world scroll wx, line offset y."""
    xs = wx + np.arange(WIN_W, dtype=np.int64)
    w = xs >> 4
    bit = 15 - (xs & 15)
    sw = s_of(w)
    lines = y + np.arange(WIN_H, dtype=np.int64)
    pen = np.zeros((WIN_H, WIN_W), dtype=np.int64)
    for p in range(8):
        idx = (8 * lines[:, None] + p + 37 * w[None, :] + 2048 * b) & 4095
        word = r[idx] ^ sw[None, :]
        pen |= ((word >> bit[None, :]) & 1) << p
    return pen.astype(np.uint8)


# ============================================================================== picture
def pen_rgb(pens: np.ndarray) -> np.ndarray:
    p = pens.astype(np.int64)
    return np.stack([(p >> 4) * 17, (p & 15) * 17, np.full_like(p, 255)], -1).astype(np.uint8)


def screen_pens(img: np.ndarray) -> np.ndarray:
    """RGB -> int16 pixel values through the debug palette ($RGF), -1 where no pen colour."""
    i = img[..., :3].astype(np.int16)
    r, g, b = i[..., 0], i[..., 1], i[..., 2]
    ok = (b == 255) & (r % 17 == 0) & (g % 17 == 0)
    return np.where(ok, (r // 17) * 16 + g // 17, -1).astype(np.int16)


def stripe_value(img: np.ndarray, row: int = 10) -> int | None:
    line = img[row, :, :3].astype(np.int16)
    if (line != line[0]).any() or (line[0] % 17).any() or not line[0].any():
        return None                    # black = no stripe (or frame number & $FFF = 0)
    r, g, b = (int(v) // 17 for v in line[0])
    return (r << 8) | (g << 4) | b


def find_window(img: np.ndarray, exp: np.ndarray) -> tuple[int, int, int]:
    sp = screen_pens(img)
    best = (0, 0, WIN_W * WIN_H + 1)
    for oy in range(0, FRAME_H - WIN_H + 1):
        for ox in range(0, FRAME_W - WIN_W + 1):
            n = int((sp[oy:oy + WIN_H, ox:ox + WIN_W] != exp).sum())
            if n < best[2]:
                best = (ox, oy, n)
                if n == 0:
                    return best
    return best


def save_diff(path: Path, img: np.ndarray, exp: np.ndarray, off: tuple[int, int]):
    from PIL import Image
    ox, oy = off
    shot = img[oy:oy + WIN_H, ox:ox + WIN_W, :3].copy()
    bad = screen_pens(img)[oy:oy + WIN_H, ox:ox + WIN_W] != exp
    shot[bad] = (255, 0, 255)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.concatenate([shot, pen_rgb(exp)], axis=1)).save(path)


# ============================================================================== logs
def beam(v: int) -> tuple[int, int]:
    return (v >> 8) & 0x1FF, v & 0xFF


def read_slog(ram: bytes, n: int, size: int = 32) -> list[dict]:
    out = []
    for s in range(n):
        a = SLOG + size * (s & 2047)
        vbl, bm, x, org, p0, con1, w22, flags, buf, bm_draw = struct.unpack_from(">IIiiIHHHHI", ram, a)
        rec = {"vbl": vbl, "beam": beam(bm), "x": x, "org": org, "p0": p0, "con1": con1,
               "flags": flags, "flip_lost": bool(flags & 2), "buf": buf, "draw_end": beam(bm_draw)}
        if size == 32:
            rec.update(ncols=w22, rebased=bool(flags & 1))
        else:
            (nclean, ncols, nccopy, cmiss, cacc, npd, cck, rcck, scck, wx,
             words) = struct.unpack_from(">HHHHHHIIIiI", ram, a + 32)
            rec.update(Y=w22, full=bool(flags & 1), nclean=nclean, ncols=ncols, nccopy=nccopy,
                       cmiss=cmiss, cacc=cacc, npd=npd, cell_cck=cck, render_cck=rcck,
                       snap_cck=scck, wx=wx, words=words)
        out.append(rec)
    return out


def read_vlog(ram: bytes, v: int, vlog: int, bit: int = 11) -> dict | None:
    """bit: the shown-buffer bit of the lists (spike mode 11; pf mode m2api.i R_SHOWN_BIT)."""
    a = vlog + 8 * (v & 8191)
    cnt, intreq, bm = struct.unpack_from(">HHI", ram, a)
    if cnt != (v & 0xFFFF):
        return None
    return {"intreqr": intreq & 0x7FFF, "shown": (intreq >> bit) & 1, "beam": beam(bm),
            "cpu_was_stopped": bool(intreq & 0x8000)}


def bench_report(ram: bytes) -> dict:
    m = [struct.unpack_from(">II", ram, STATUS + 0x40 + 8 * i) for i in range(16)]
    m += [struct.unpack_from(">II", ram, STATUS + 0xC8 + 8 * i) for i in range(4)]
    m.insert(16, (0, 0))

    def dt(i):
        (l0, h0), (l1, h1) = beam(m[i][0]), beam(m[i][1])
        return ((l1 - l0) % FRAME_LINES) * LINE_CC + (h1 - h0)

    def rate(i, j, n):
        return n / (dt(j) - dt(i))

    ad_on = 2 * rate(0, 1, 4096) * LINE_CC
    ad_off = 2 * rate(2, 3, 4096) * LINE_CC
    ad_vb = 2 * rate(14, 15, 1024) * LINE_CC
    abcd_on = 4 * rate(4, 5, 2048) * LINE_CC
    c0 = struct.unpack_from(">II", ram, STATUS + 0xC0)
    res = {
        "raw_cck": [dt(i) for i in range(21)],
        "free_slots_per_line_lines_292_310_display_off_AD": round(2 * rate(17, 18, 1024) * LINE_CC, 2),
        "free_slots_per_line_lines_120_display_on_AD": round(2 * rate(19, 20, 2048) * LINE_CC, 2),
        "free_slots_per_line_display_lines_display_on_AD": round(ad_on, 2),
        "free_slots_per_line_display_lines_display_on_ABCD": round(abcd_on, 2),
        "free_slots_per_line_display_lines_display_off_AD": round(ad_off, 2),
        "free_slots_per_line_lines_without_bitplane_dma_AD": round(ad_vb, 2),
        "bitplane_slots_per_line": round(ad_off - ad_on, 2),
        "AD_cck_per_word_display_on": round(1 / rate(0, 1, 4096), 3),
        "AD_cck_per_word_display_off": round(1 / rate(2, 3, 4096), 3),
        "ABCD_cck_per_word_display_on": round(1 / rate(4, 5, 2048), 3),
        "A_only_cck_per_word_display_on": round(1 / rate(6, 7, 4096), 3),
        "cpu_long_write_cck_display_on": round(1 / rate(8, 9, 2048), 3),
        "cpu_long_write_cck_display_off": round(1 / rate(10, 11, 2048), 3),
        "cpu_long_read_cck_display_on": round(1 / rate(12, 13, 2048), 3),
        "line0_first_cpu_read_beam": beam(c0[0]),
        "line0_intreq_bit11_cleared_by_copper_seen_at": beam(c0[1]),
    }
    res["free_slots_per_frame"] = round(WIN_H * ad_on + (FRAME_LINES - WIN_H) * ad_vb)
    return res


# ============================================================================== frame loop
def run_frames(adf: Path, n: int, exp_of, magic: bytes, out: Path, max_frames: int, say) -> dict:
    """Boots the ADF and checks every emulated frame from phase 2 on: decodes the frame number,
    matches the window with the expected picture of the next states (exp_of(s)), checks the
    stripe and the black border. Returns per-frame records and the final chip RAM."""
    import emu
    e = emu.Emu("a1200", [adf], {"puae_floppy_speed": "0"})
    frames: dict[int, dict] = {}
    bad_frames = []
    off = None
    stripe_rows = None
    stripe_tail = FRAME_W
    cur = 0
    resync = 200                   # extended searches left (frames that match none of the next 6)
    last_vbl = None
    t0 = time.time()
    done_at = None
    sample = None
    skipped_start = 0
    for f in range(max_frames):
        e.run(1)
        ram = e.chip_ram()
        if ram[STATUS:STATUS + 4] != magic:
            continue
        phase, = struct.unpack_from(">I", ram, STATUS + 8)
        if phase < 2:
            continue
        img = e.screenshot()
        v12 = stripe_value(img)
        if v12 is None:
            continue
        ram_vbl, = struct.unpack_from(">I", ram, STATUS + 4)
        if last_vbl is None:
            vbl = ram_vbl - ((ram_vbl - v12) & 0xFFF)
        else:
            vbl = last_vbl + ((v12 - last_vbl) & 0xFFF)
        if vbl == last_vbl:
            continue
        if off is None:
            ox, oy, nmis = min((find_window(img, exp_of(s)) for s in range(min(3, n))), key=lambda t: t[2])
            if nmis:                       # e.g. the frame before the copper started (the
                skipped_start += 1         # screenshot is the previous frame): try the next
                if skipped_start > 50:
                    say("window not found in 50 frames")
                    break
                continue
            off = (ox, oy)
            say(f"window found at {off} after {skipped_start} frames")
        last_vbl = vbl
        ox, oy = off
        sp = screen_pens(img)
        win = sp[oy:oy + WIN_H, ox:ox + WIN_W]
        best = None
        exact = []
        for s in range(cur, min(cur + 6, n)):
            mis = int((win != exp_of(s)).sum())
            if mis == 0:
                exact.append(s)
            if best is None or mis < best[1]:
                best = (s, mis)
        if best[1] and resync > 0:
            # after a run of wrong frames the payload may be far ahead: look for an exact match
            # among the later states it has already rendered (status +$0C), so that the states
            # after a fault are judged again (planted fault 3)
            resync -= 1
            hi = min(struct.unpack_from(">I", ram, STATUS + 0x0C)[0] + 1, n, cur + 6 + 64)
            for s2 in range(cur + 6, hi):
                if not (win != exp_of(s2)).any():
                    exact.append(s2)
                    best = (s2, 0)
                    break
        s, mis = best
        black = (img[..., :3] == 0).all(-1)
        if stripe_rows is None:
            stripe_rows = int(np.argmax(black[:, 0]))
            stripe_tail = int(np.argmax(black[stripe_rows - 1])) if black[stripe_rows - 1].any() else FRAME_W
        outside = np.ones((FRAME_H, FRAME_W), bool)
        outside[oy:oy + WIN_H, ox:ox + WIN_W] = False
        top = np.zeros_like(outside)
        top[:stripe_rows] = True
        top[stripe_rows - 1, stripe_tail:] = False
        stripe_ok = (img[..., :3] == img[0, 0, :3]).all(-1) | ~top
        border_bad = int((outside & ~top & ~black).sum()) + int((~stripe_ok).sum())
        if mis == 0:
            cur = min(exact)
            if s >= 3 and sample is None and len(exact) == 1:
                from PIL import Image
                sample = s
                Image.fromarray(img).save(out / "frame_sample.png")
                (out / "frame_sample.json").write_text(json.dumps({"state": s, "vbl": vbl, "offset": off}) + "\n")
        rec = {"state": s, "mis": mis, "border_bad": border_bad, "frame": f, "exact": exact}
        frames[vbl] = rec
        if mis or border_bad:
            bad_frames.append(vbl)
            if len(bad_frames) <= 40:
                save_diff(out / "fail" / f"v{vbl:05d}_s{s:04d}.png", img, exp_of(s), off)
        if phase == 3 and done_at is None:
            done_at = f
        if done_at is not None and f > done_at + 3:
            break
    ram = e.chip_ram()
    return {"frames": frames, "bad_frames": bad_frames, "offset": off,
            "stripe_rows": [stripe_rows, stripe_tail], "ram": ram,
            "status": struct.unpack_from(">IIIIIIIIIIII", ram, STATUS),
            "wall_s": round(time.time() - t0, 1), "emu_frames": e.frames_run}


def timing_and_bits(n: int, cases: list[str], modes: list[int], slog: list[dict], res: dict,
                    vlog: int, bit: int = 11) -> dict:
    """First-shown frames against the commits, the shown-buffer bit, and the global checks."""
    frames, ram = res["frames"], res["ram"]
    # states with identical pictures cannot be told apart by content: such a frame is
    # attributed to the state the commit log puts on screen, if that state is among its exact
    # matches (the content check itself is unchanged)
    expect_first = [0] + [slog[s]["vbl"] + (2 if modes[s] else 1) for s in range(1, n)]
    order = sorted(range(n), key=lambda s: expect_first[s])
    ties = 0
    for vbl in sorted(frames):
        rec = frames[vbl]
        if len(rec.get("exact", [])) > 1:
            logs = [s for s in order if expect_first[s] <= vbl]
            e = logs[-1] if logs else 0
            if e in rec["exact"] and e != rec["state"]:
                rec["state"] = e
            ties += 1
    first_seen: dict[int, int] = {}
    shown_frames: dict[int, list[int]] = {}
    for vbl in sorted(frames):
        rec = frames[vbl]
        if rec["mis"] == 0 and rec["border_bad"] == 0:
            first_seen.setdefault(rec["state"], vbl)
            shown_frames.setdefault(rec["state"], []).append(vbl)
    vmin, vmax = (min(frames), max(frames)) if frames else (0, -1)
    per = []
    for s in range(n):
        ps = {"state": s, "case": cases[s], "ok": True, "notes": []}
        if s == 0:
            per.append(ps)
            continue
        lg = slog[s]
        expect = lg["vbl"] + (2 if modes[s] else 1)
        ps.update(commit_vbl=lg["vbl"], commit_beam=lg["beam"], expected_first=expect,
                  first_seen=first_seen.get(s), frames_shown=len(shown_frames.get(s, [])))
        if lg["flip_lost"]:
            ps["notes"].append("flip lost: list forced by the CPU after 8 frames")
        if not (vmin < expect <= vmax):
            ps["ok"] = False
            ps["notes"].append("outside captured frames")
        elif first_seen.get(s) != expect and not (expect & 0xFFF == 0 and first_seen.get(s) == expect + 1):
            ps["ok"] = False
            ps["notes"].append(f"first shown in frame {first_seen.get(s)}, expected {expect}")
        elif first_seen.get(s) != expect:  # lift8: frame number & $FFF = 0 has no stripe (stripe_value): not captured
            ps["notes"].append("first frame has tag 0: not captured")
        else:
            prev = frames.get(expect - 1)
            if prev is None and (expect - 1) & 0xFFF == 0:
                ps["notes"].append("frame before the flip has tag 0: not captured")
            elif not prev or prev["mis"] or prev["state"] != s - 1:
                ps["ok"] = False
                ps["notes"].append(f"frame before the flip shows {prev}")
        per.append(ps)
    bit_ok = bit_bad = bit_missing = 0
    entry_beams, entry_stop, bit_bad_list = [], [], []
    for vbl, rec in frames.items():
        vl = read_vlog(ram, vbl, vlog, bit)
        if vl is None:
            bit_missing += 1
            continue
        entry_beams.append(vl["beam"])
        if vl["cpu_was_stopped"]:
            entry_stop.append(vl["beam"])
        if rec["mis"]:
            continue
        if vl["shown"] == (rec["state"] & 1):
            bit_ok += 1
        else:
            bit_bad += 1
            bit_bad_list.append(vbl)
    hpos = [b[1] for b in entry_beams if b[0] == 0]
    never = [s for s in range(1, n) if s not in first_seen]
    outside = [p["state"] for p in per if "outside captured frames" in p["notes"]]
    return {
        "per_state": per, "first_seen": first_seen, "never": never, "outside": outside, "tie_frames": ties,
        "shown_bit": {"ok": bit_ok, "bad": bit_bad, "missing_log": bit_missing, "bad_first": bit_bad_list[:10],
                      "vertb_entry_lines": sorted({b[0] for b in entry_beams})[:5],
                      "vertb_entry_hpos_line0": [min(hpos), int(np.median(hpos)), max(hpos)] if hpos else None,
                      "vertb_entry_hpos_cpu_stopped": ([min(b[1] for b in entry_stop), max(b[1] for b in entry_stop),
                                                        len(entry_stop)] if entry_stop else None)},
    }


def global_checks(rep: dict, n: int, cases: list[str], status: tuple, probe_timeouts: int) -> dict:
    """The checks step 1's exit code left out (m2-design 12, T1): shown bit, never-shown
    states, run completion, states outside the captured frames."""
    st = status
    timeouts = st[5]
    nonprobe_fail = [p for p in rep["per_state"] if not p["ok"] and "probe" not in cases[p["state"]]]
    g = {
        "frames_exact": rep["frames_bad"] == 0 and rep["frames_checked"] > 0,
        "states_ok_except_probes": not nonprobe_fail,
        "all_states_shown": not rep["never"],
        "no_state_outside_captured_frames": not rep["outside"],
        "shown_bit_right_every_frame": rep["shown_bit"]["bad"] == 0 and rep["shown_bit"]["missing_log"] == 0,
        "run_complete": st[2] == 3 and st[3] == n - 1,
        "no_shown_wait_timeout_outside_probes": timeouts <= probe_timeouts,
    }
    return g


# ============================================================================== spike: run
def cmd_run_spike(a) -> int:
    out = Path(a.out) if a.out else OUT
    sts = schedule()
    model = simulate(sts)
    adf = build(out, sts)
    print(f"built {adf}: {len(sts)} states, payload {(out / 'pftest.bin').stat().st_size} bytes")
    if a.build_only:
        return 0
    import emu
    import shutil
    out_fd = emu._quiet_fds(out / "core.log")
    say = lambda msg: os.write(out_fd, (msg + "\n").encode())
    shutil.rmtree(out / "fail", ignore_errors=True)
    r = rtable()
    cache: dict[int, np.ndarray] = {}

    def exp_of(s):
        if s not in cache:
            if len(cache) > 6:
                cache.pop(next(iter(cache)))
            cache[s] = expected_pens(r, model[s]["buf"], sts[s].wx, sts[s].y)
        return cache[s]

    res = run_frames(adf, len(sts), exp_of, b"PFT1", out, a.max_frames, say)
    slog = read_slog(res["ram"], len(sts), 32)
    rep = {"frames_checked": len(res["frames"]), "frames_bad": len(res["bad_frames"]),
           "bad_frames_first": res["bad_frames"][:20]}
    tb = timing_and_bits(len(sts), [s.case for s in sts], [s.mode for s in sts], slog, res, 0x1E0000)
    for s in range(len(sts)):
        lg, md = slog[s], model[s]
        for k in ("x", "org", "p0", "con1", "ncols", "rebased", "buf"):
            if lg[k] != md[k]:
                tb["per_state"][s]["ok"] = False
                tb["per_state"][s]["notes"].append(f"payload {k}={lg[k]} model {md[k]}")
        if not md["in_bitmap"]:
            tb["per_state"][s]["ok"] = False
            tb["per_state"][s]["notes"].append("outside bitmap")
    rep.update(shown_bit=tb["shown_bit"], n_never_shown=len(tb["never"]), outside=tb["outside"])
    rep["per_state"] = tb["per_state"]
    rep["never"] = tb["never"]
    cases = [s.case for s in sts]
    nprobe = sum(1 for c in cases if "probe" in c and "recovery" not in c)
    rep["global"] = global_checks(rep, len(sts), cases, res["status"], nprobe)
    rep["cases"] = case_table(cases, tb["per_state"], res["frames"])
    rep["bench"] = bench_report(res["ram"])
    rep.update(offset=res["offset"], stripe_rows=res["stripe_rows"], wall_s=res["wall_s"],
               emu_frames=res["emu_frames"], design=DESIGN)
    rep.pop("per_state")
    rep["state_failures"] = [p for p in tb["per_state"] if not p["ok"]][:30]
    (out / "results.json").write_text(json.dumps(rep, indent=1, default=str) + "\n")
    ok = all(rep["global"].values())
    for k, v in rep["global"].items():
        say(f"{'ok  ' if v else 'FAIL'} {k}")
    say(f"frames {rep['frames_checked']} bad {rep['frames_bad']}; shown bit {rep['shown_bit']}; {res['wall_s']} s")
    say("RESULT " + ("PASS" if ok else "FAIL"))
    emu._flush_c_stdio()
    os._exit(0 if ok else 1)


def case_table(cases: list[str], per_state: list[dict], frames: dict) -> dict:
    out: dict[str, dict] = {}
    for s, c in enumerate(cases):
        e = out.setdefault(c, {"states": 0, "frames": 0, "frames_exact": 0, "mismatch_px": 0,
                               "border_bad_px": 0, "state_fail": 0})
        e["states"] += 1
        e["state_fail"] += not per_state[s]["ok"]
    for vbl, rec in frames.items():
        e = out[cases[rec["state"]]]
        e["frames"] += 1
        e["frames_exact"] += rec["mis"] == 0 and rec["border_bad"] == 0
        e["mismatch_px"] += rec["mis"]
        e["border_bad_px"] += rec["border_bad"]
    for e in out.values():
        e["pass"] = e["frames"] > 0 and e["frames"] == e["frames_exact"] and not e["state_fail"]
    return out


# ============================================================================== pf mode
_C = None


def C() -> SimpleNamespace:
    """The M2 map, the m2api.i equates and pf.s's PFDATA layout (tools/build/m2.py parsers)."""
    global _C
    if _C is None:
        for p in ("tools", "tools/build", "tools/analysis", "tools/assets"):
            if str(ROOT / p) not in sys.path:
                sys.path.insert(0, str(ROOT / p))
        import m2
        import m2map
        MAP = m2map.symbols()
        API = m2.api_symbols()
        env = {f"MAP_{k}": v for k, v in MAP.items()} | API
        PF = m2.parse_equates(ROOT / "src/hal/pf.s", env)
        _C = SimpleNamespace(MAP=MAP, API=API, PF=PF, m2map=m2map,
                             BASE=(MAP["BMA_BASE"], MAP["BMB_BASE"], MAP["CLEAN_BASE"]),
                             XMIN=MAP["BM_XMIN"], XMAX=MAP["BM_XMAX"])
    return _C


PINV = -(1 << 31)
PF_VLOG = 0x1C0000
PF_SLOGSZ = 64
DEST = {"testore": 0x002000, "testore_end": 0x080000, "tiletab": 0x084000, "combof": 0x08C000,
        "combob": 0x090000, "pokes": 0x094000, "pokes_end": 0x0A8000, "images": 0x08C000,
        "images_end": 0x0A8000, "tec": 0x0A8000, "states": 0x0C1000, "states_end": 0x0E8000, "p2b": 0x0E8000,
        "p2b_end": 0x0E9000, "pokes_real": 0x0E9000, "pokes_real_end": 0x0FF000}
STATE_FMT = ">HHHHiiHHHHBBHHHIH10x"    # pftest.s PS_* / CS_*, 48 bytes


def p2b_tables() -> list[list[int]]:
    """pal2bank tables of the pf-mode runs (pftest.s PH_P2B; 32 entries each: the banks of FG
    palettes 0-15, then of BG palettes 0-15): 0 = identity (M2); 1 = both layers permuted; 2 = a
    merge (several palettes on one bank, as M3's bank sharing will do); 3 = BG only changed;
    4 = FG only changed."""
    ident = list(range(16))
    return [ident + ident,
            [(5 * p + 3) & 15 for p in range(16)] + [(7 * p + 1) & 15 for p in range(16)],
            [p >> 1 for p in range(16)] + [(p & 3) | 8 for p in range(16)],
            ident + [15 - p for p in range(16)],
            [p ^ 8 for p in range(16)] + ident]


P2B = p2b_tables()


@dataclass
class PSt:
    """One pf-mode display state: the snapshot's four scroll words and its VRAM."""
    bgx: int
    bgy: int
    fgx: int
    fgy: int
    gen0: int = 0          # procedural: BG world column of the window start; images: index
    gen1: int = 0          # procedural: FG world column of the window start
    L: int = 0
    Lh: int = 0
    lmin: int = 56
    lmax: int = 250
    mode: int = 0
    hold: int = 1
    ncb: int = 16
    ncf: int = 8
    pokes: list = field(default_factory=list)     # (layer 0 FG / 1 BG, row, column, raw)
    case: str = ""
    wx: int = 0            # pf's world X (schedule bookkeeping)
    p2b: int = 0           # pal2bank table (P2B index) in r_export during this state


class VramSim:
    """The payload's VRAM: procedural columns (pft_genlayer) or images, then pokes."""

    def __init__(self, combof=None, combob=None, images=None):
        self.v = np.zeros((2, 32, 32), dtype=np.int64)        # [layer 0 FG, 1 BG][row][column]
        self.held = [[PINV] * 32, [PINV] * 32]
        self.combo = [combof, combob]
        self.images = images
        self.last = None

    def gen(self, layer: int, g: int, nc: int):
        s = g - 5
        for tc in range(32):
            v = s + ((tc - s) & 31)
            if self.held[layer][tc] != v:
                self.held[layer][tc] = v
                base = ((v << 7) + layer) & 0xFFFFFFFF
                for r in range(32):
                    x = (base + 2 * r) & 0xFFFFFFFF
                    h = ((x * 0x9E3779B1) & 0xFFFFFFFF) >> 16
                    self.v[layer, r, tc] = int(self.combo[layer][h % nc])

    def apply(self, st: PSt, kind: int):
        if kind == 0:
            self.gen(1, st.gen0, st.ncb)
            self.gen(0, st.gen1, st.ncf)
        elif st.gen0 != self.last:
            self.last = st.gen0
            self.v[:] = self.images[st.gen0]
        for layer, row, col, raw in st.pokes:
            self.v[layer, row, col] = raw


def layer_pixels(v: np.ndarray, pens: np.ndarray, banks=None) -> tuple[np.ndarray, np.ndarray]:
    """(pen, bank) of every tilemap pixel; banks = the layer's 16 pal2bank entries (None:
    identity, bank = palette)."""
    tile = (v & 0x3FFF).ravel()
    attr = (v >> 16) & 0xFFFF
    t = pens[tile].copy()
    fx = ((attr >> 6) & 1).ravel().astype(bool)
    fy = ((attr >> 7) & 1).ravel().astype(bool)
    t[fx] = t[fx][:, :, ::-1]
    t[fy] = t[fy][:, ::-1, :]
    pen = t.reshape(32, 32, 16, 16).transpose(0, 2, 1, 3).reshape(512, 512)
    pal = attr & 15
    if banks is not None:
        pal = np.asarray(banks, dtype=np.int64)[pal]
    bank = np.repeat(np.repeat(pal.astype(np.uint8), 16, 0), 16, 1)
    return pen, bank


def pf_expected(vram: np.ndarray, st: PSt, pens: np.ndarray, p2b=None) -> np.ndarray:
    """uint8[240,320]: the window as MAME composes it (BG opaque, FG pen 0 transparent),
    pixel = bank x 16 + pen with bank = pal2bank[layer][palette] (p2b: 32 entries, FG then BG;
    None: identity); FG at the X offset rounded down to the cell grid (mode miss)."""
    bp, bb = layer_pixels(vram[1], pens, None if p2b is None else p2b[16:32])
    fp, fb = layer_pixels(vram[0], pens, None if p2b is None else p2b[0:16])
    ys, xs = np.arange(WIN_H), np.arange(WIN_W)
    yb, xb = (ys + 8 + st.bgy) & 511, (xs + st.bgx) & 511
    fgx = (st.bgx + ((st.fgx - st.bgx) & 0x1F0)) & 511
    yf, xf = (ys + 8 + st.fgy) & 511, (xs + fgx) & 511
    out = (bb[yb][:, xb].astype(np.int64) * 16 + bp[yb][:, xb]).astype(np.uint8)
    f = fp[yf][:, xf]
    m = f != 0
    out[m] = (fb[yf][:, xf].astype(np.int64) * 16 + f)[m].astype(np.uint8)
    return out


class PfModel:
    """Independent model of src/hal/pf.s's state (docs/pf-renderer.md): world X, rebase, the
    clean background's columns and keys, the buffers' versions, dirty cells and windows, the
    copy plan, and the cell cache (512 entries, ring allocation, serial pins)."""

    def __init__(self, present: set[int], store: dict | None = None, tec: int = 0):
        c = C()
        self.base, self.xmin, self.xmax = c.BASE, c.XMIN, c.XMAX
        self.present = present
        self.opaque = {t for t, p in (store or {}).items() if (p != 0).all()}   # no pen 0
        self.store = store or {}       # deferred 255 (c): pixels of a cell key (pix), absent tiles pen 0
        self.pcache: dict[tuple, bytes] = {}
        self.opq = [0] * 24            # PFD_OPQ: bit i = the clean cell's FG is opaque
        self.cstale = False            # deferred 286 (pf.s pf_cst): the clean's pixels lag its records (a direct render)
        self.lift = False              # lift mode (deferred 255): PFV_LIFT, PFV_LFGX/LFGY, PFV_LBGY
        self.lfg = None
        self.lbgy = None
        self.tec = int(tec)            # pf.s's TE cache (deferred 255): sets (direct-mapped), tags, this compose's lines
        self.tags = [-1] * self.tec
        self.tsh = 7 if self.tec <= 512 else self.tec.bit_length() - 3   # lift6: the flips at the mask's top two bits
        self.tep: list = []
        self.shi = [[None] * 16 for _ in range(24)]   # lift7 (a): PFD_SHI, (entry, serial) of the cell's last put
        self.nomemo = self.nolp = False  # lift7: pftest A/B (--define L7NOMEMO / L7NOLP)
        self.scn1off = False             # deferred 286: --define PF_SCN1OFF (scene renders as before)
        self.lok, self.lcnt, self.lpall, self.prev = False, 0, False, None   # lift7 (a): PFV_LOK / PFV_LCNT
        self.lps = False               # lift7: the last render took lift entries (coverage)
        self.memo = None               # lift7 (b2): (the last compose's K2 & $FFFFFF, its line), per render
        self.first = True
        self.lbgx = 0
        self.wx = 0
        self.orgx = None
        self.r0 = self.fdx = self.dyf = -1
        self.own = [PINV] * 24
        self.ver = [0] * 24
        self.vercnt = 0
        self.keys = [[(0, 0)] * 16 for _ in range(24)]
        self.key2 = [[0] * 16 for _ in range(24)]
        self.bver = [[0] * 24, [0] * 24]
        self.bdirty = [[0] * 24, [0] * 24]
        self.bvalid = [False, False]
        self.bpcl = [0, 0]
        self.bpcr = [0, 0]
        self.bser = [0, 0]
        self.flags = [1, 1, 1]
        self.serial = 0
        self.relser = 0
        self.ce = [[-1, 0, 0, 0] for _ in range(512)]
        self.lookup: dict[tuple, int] = {}
        self.ring = 0
        self.p2b = [0] * 32            # pf_init clears pf's copy (PFV_P2B)
        self.tot = Counter()

    def commit(self, b: int):
        self.relser = max(self.relser, self.bser[b])
        self.flags[b] = 0

    def norm(self, raw: int, layer: int) -> int:
        attr, tile = (raw >> 16) & 0xFFFF, raw & 0x3FFF
        bank = self.p2b[(16 if layer else 0) + (attr & 15)]
        return ((((attr & 0xC0) | bank) << 16) | tile) & 0xFFFFFFFF

    def alloc(self) -> int:
        e = self.ring
        for _ in range(512):
            if self.ce[e][3] <= self.relser:
                break
            e = (e + 1) & 511
        else:
            for _ in range(512):
                if self.ce[e][3] < self.serial:
                    self.tot["pinevict"] += 1
                    break
                e = (e + 1) & 511
            else:
                self.tot["forced"] += 1
        self.ring = (e + 1) & 511
        return e

    def pix(self, K: tuple) -> bytes:
        """deferred 255 (c): the composite cell of key K as 16 x 16 pixels (bank x 16 + pen), as pf_compose
        makes it: K0 BG, K1 FG (pen 0 transparent), K2 = 0 or a lift mode lower BG cell from line OFF."""
        if K in self.pcache:
            return self.pcache[K]

        def tile(k):
            t = self.store.get(k & 0x3FFF)
            t = np.zeros((16, 16), np.int64) if t is None else t.astype(np.int64)
            if (k >> 22) & 1:
                t = t[:, ::-1]
            if (k >> 23) & 1:
                t = t[::-1, :]
            return t, (k >> 16) & 15
        bp, bb = tile(K[0])
        fp, fb = tile(K[1])
        bg = bb * 16 + bp
        if K[2]:
            assert K[2] & 0x40000000, "pix: lift mode keys only"
            o = (K[2] >> 24) & 15
            lp, lb = tile(K[2])
            bg = np.concatenate([bg[o:], (lb * 16 + lp)[:o]])
        v = np.where(fp != 0, fb * 16 + fp, bg).astype(np.uint8).tobytes()
        self.pcache[K] = v
        return v

    def lkey(self, k0: int, k1: int, k2: int, off: int) -> tuple:
        """lift mode key of raw (BG upper, FG, BG lower) at offset off."""
        return (self.norm(k0, 1), self.norm(k1, 0), (self.norm(k2, 1) | (off << 24) | 0xC0000000) if off else 0)

    def shown_entry(self, cell: tuple, shown: tuple):
        """lift7: pf_shown: PFD_SHI's fast answer (the entry of the cell's last put in this 64-render epoch, the
        cell not opaque, the entry's serial unchanged since), else the lookup of the record's key (linked only)."""
        rr, i = cell
        s = self.shi[rr][i]
        lk = self.lookup.get(shown)
        if s is not None and s[1] >> 6 == self.serial >> 6 and not (self.opq[rr] >> i) & 1 \
                and self.ce[s[0]][3] == s[1]:
            if self.ce[s[0]][0] != -1 and lk != s[0]:
                self.tot["shi_mismatch"] += 1
            if self.ce[s[0]][0] == -1:
                self.tot["shi_lift"] += 1
            return s[0]
        return lk

    def getcell(self, k0: int, k1: int, k2: int, off: int, r: dict, shown: tuple | None = None,
                cell: tuple | None = None, lp: bool = False) -> tuple:
        """k0 / k1 / k2 = BG / FG / second FG (lift mode: BG upper / FG / BG lower). Returns the
        FG tile's opacity (PFD_OPQC of the entry) and (deferred 255 (c)) whether the clean cell keeps its
        pixels: shown = the key of the clean cell's record, looked up before this cell's lookup / allocation;
        same <=> it is in the cache and its pixels equal the new composite's."""
        if self.lift:
            K = self.lkey(k0, k1, k2, off)
        else:
            K = (self.norm(k0, 1), self.norm(k1, 0), (self.norm(k2, 0) | (off << 24) | 0x80000000) if off else 0)
        es = None if shown is None else self.shown_entry(cell, shown)
        same = es is not None and (shown == K or self.pix(shown) == self.pix(K))
        opq = (K[1] & 0x3FFF) in self.opaque
        r["cacc"] += 1
        e = None if lp else self.lookup.get(K)     # lift7 (a): the lift path looks nothing up
        if es is not None:             # coverage of pf.s's paths (model only): hit same entry / cmpm; miss pf_mcw
            kind = ("c_hit_same" if e == es else "c_hit_cmp_" + ("eq" if same else "ne")) if e is not None \
                else "c_miss_cmp_" + ("eq" if same else "ne")
            self.tot[kind] += 1
        if e is not None:
            self.ce[e][3] = self.serial
            return opq, same, e
        r["cmiss"] += 1
        e = self.alloc()
        if es is not None and e == es:     # pf_alloc hands back the shown entry: compared in place
            self.tot["c_inplace_" + ("eq" if same else "ne")] += 1
        old = self.ce[e]
        if old[0] != -1:
            del self.lookup[(old[0], old[1], old[2])]
        elif old[1] == -1:             # a lift entry taken again (coverage)
            self.tot["lreuse_lp" if lp else "lgiveback"] += 1
        if lp:                         # lift7 (a): a lift entry, never linked
            self.ce[e] = [-1, -1, -1, self.serial]
            self.tot["lpath"] += 1
            r["lp"] += 1
        else:
            self.ce[e] = [K[0], K[1], K[2], self.serial]
            self.lookup[K] = e
        self.tep = []
        m, self.memo = self.memo, None
        for j, k in enumerate(K[:2] + ((K[2],) if K[2] else ())):
            if j == 0 and m is not None and m[0] == k and not self.nomemo:     # lift7 (b2): K0 = the last compose's K2: its TE
                self.tep.append(m[1])
                self.tot["memo"] += 1
                continue
            if (k & 0x3FFF) not in self.present:
                self.tot["decfail"] += 1
            self.tedec(k, r)
            r["dec"] += 1
        if K[2] and (K[2] & 0x3FFF) in self.present and self.tec and self.tep[-1] is not None:
            self.memo = (K[2] & 0xFFFFFF, self.tep[-1])    # a TE-cache line (pf.s: a slot-2 memo is not used)
        return opq, same, e

    def tedec(self, k: int, r: dict):
        """pf_decode: the TE cache lookup; counts gfx_decode calls (PFS_TEDEC)."""
        tag = k & 0x00C03FFF
        if not self.tec:
            r["tdec"] += 1
            return
        s = ((tag & 0x3FFF) ^ (((tag >> 22) & 3) << self.tsh)) & (self.tec - 1)
        if self.tags[s] == tag:
            self.tep.append(s)
            return
        r["tdec"] += 1
        if s in self.tep[:2]:          # the line holds an earlier TE of this compose: decoded into the slot
            self.tep.append(None)
            return
        self.tags[s] = tag if (tag & 0x3FFF) in self.present else -1
        self.tep.append(s)

    def put(self, rr: int, i: int, k0: int, k1: int, k2: int, off: int, r: dict, shown: tuple | None = None,
            lp: bool = False) -> bool:
        """pf_putcell: the cell (stored key order; lift mode: FG, BG upper, BG lower) and its opacity bit;
        deferred 255 (c): no cell into the clean background when it keeps its pixels (returns True)."""
        o, same, e = self.getcell(k1, k0, k2, off, r, shown, (rr, i), lp) if self.lift \
            else self.getcell(k0, k1, k2, off, r)
        self.shi[rr][i] = (e, self.serial)
        self.opq[rr] = (self.opq[rr] | (1 << i)) if o else (self.opq[rr] & ~(1 << i))
        r["skip" if same else "nclean"] += 1
        return same

    def invalidate(self):
        self.own = [PINV] * 24
        self.bvalid = [False, False]
        self.flags = [1, 1, 1]
        self.cstale = False
        self.tot["inval"] += 1

    def render(self, st: PSt, vram: np.ndarray, b: int) -> dict:
        self.serial += 1
        self.memo = None
        p = self.prev                      # lift7 (a): pf_prepare's PFV_LOK from the last render
        if p is not None and p[0] and p[1] and not p[2]:
            if self.lok:
                self.lcnt += 1
                if self.lcnt >= 16:
                    self.lok, self.lcnt = False, 0
            else:
                self.lok = p[4] * 16 >= p[3] * 15
        bgx = st.bgx & 511
        plift = self.lift                  # deferred 274: pf_prepare's pal2bank compare reads the last render's PFV_LIFT
        lift = self.lift                   # lift mode (deferred 255), decided as pf_prepare does
        if not self.first and (st.fgx, st.fgy) == self.lfg and not (st.fgx - bgx) & 15 and bgx == self.lbgx:
            lift = lift or st.bgy != self.lbgy
        else:
            lift = False
        lchg = lift != self.lift
        self.lift, self.lfg, self.lbgy = lift, (st.fgx, st.fgy), st.bgy
        if self.first:
            self.first = False
            self.wx = bgx
        else:
            d = (bgx - self.lbgx) & 511
            self.wx += d - 512 if d >= 256 else d
        self.lbgx = bgx
        gy, oy = (st.fgy, st.bgy) if lift else (st.bgy, st.fgy)    # grid layer, offset layer
        t = (8 + gy) & 511
        Y, R0 = t & 15, t & 0x1F0
        inval = lchg
        tab = P2B[st.p2b]
        pmove = 0                          # deferred 274: the entries that changed (bit n: FG palette n, 16 + n: BG palette n)
        if tab != self.p2b:                # pal2bank of FG / BG changed: in lift mode everything is redrawn, else only
            pmove = sum(1 << k for k in range(32) if tab[k] != self.p2b[k])   # the cells that use a moved palette (below)
            self.p2b = list(tab)
            self.tot["p2b"] += 1
            inval = inval or plift
        if R0 != self.r0:
            self.r0, inval = R0, True
        fdx = (st.fgx - st.bgx) & 0x1F0
        if fdx != self.fdx:
            self.fdx, inval = fdx, True
        fc = fdx >> 4
        dyf = (oy - gy) & 511
        loff = self.dyf & 15               # deferred 255 (c): PFV_LOFF, the records' OFF
        lmove = False
        if dyf != self.dyf:
            self.dyf, lmove = dyf, True
            inval = inval or not lift
        off = dyf & 15
        brow, frow = R0 >> 4, ((R0 + dyf) >> 4) & 31
        rebased = False
        if self.orgx is None or not (self.xmin <= self.wx - self.orgx <= self.xmax):
            self.orgx, inval, rebased = self.wx & -16, True, True
            self.tot["rebase"] += 1
        self.flags[2] = 0
        if inval and self.lps:         # lift7 coverage: INVAL right after a render with lift entries
            self.tot["lx_inval_mid" if lift and not lchg else "lx_exit"] += 1
            if any(c[1] == -1 and c[0] == -1 and c[3] > self.relser for c in self.ce):
                self.tot["lx_pinned"] += 1
        if inval:
            self.invalidate()
        direct = inval and not lift and not self.scn1off   # deferred 286 (pf.s pf_s1sel): a direct scene render
        full = bool(self.flags[b])
        x = self.wx - self.orgx
        cl, cr = x >> 4, (x + 319) >> 4
        oc = self.orgx >> 4
        if pmove and not inval:            # deferred 274 (pf.s .pmc): a held column outside the window is dropped; a cell
            mfg, mbg = pmove & 0xFFFF, pmove >> 16     # whose BG, FG or second FG key uses a moved palette gets its BG
            for rr in range(24):                       # key complemented: the diff below composes it again
                if not 0 <= self.own[rr] - (cl + oc) <= cr - cl:
                    self.own[rr] = PINV
                for i in range(16):
                    (k0, k1), k2 = self.keys[rr][i], self.key2[rr][i]
                    if (mbg >> ((k0 >> 16) & 15)) & 1 or (mfg >> ((k1 >> 16) & 15)) & 1 or (mfg >> ((k2 >> 16) & 15)) & 1:
                        self.keys[rr][i] = (k0 ^ 0xFFFFFFFF, k1)
        r = Counter()
        vb, vf = vram[1], vram[0]
        for c in range(cl, cr + 1):
            w, rr = c + oc, c % 24
            tcb, tcf = w & 31, (w + fc) & 31
            if lift:                       # the FG is the grid layer: (FG, BG upper, BG lower)
                cells = [(int(vf[(brow + i) & 31, tcf]), int(vb[(frow + i) & 31, tcb]),
                          int(vb[(frow + i + 1) & 31, tcb]) if off else 0) for i in range(16)]
            else:
                cells = [(int(vb[(brow + i) & 31, tcb]), int(vf[(frow + i) & 31, tcf]),
                          int(vf[(frow + i + 1) & 31, tcf]) if off else 0) for i in range(16)]
            if self.own[rr] != w:
                self.own[rr] = w
                self.vercnt += 1
                self.ver[rr] = self.vercnt
                for i, (k0, k1, k2) in enumerate(cells):
                    self.keys[rr][i], self.key2[rr][i] = (k0, k1), k2
                    self.put(rr, i, k0, k1, k2, off, r)
            elif self.cstale:              # deferred 286 (pf.s pf_crep): every cell put again; a changed key marks it dirty
                for i, (k0, k1, k2) in enumerate(cells):
                    if (k0, k1) != self.keys[rr][i] or k2 != self.key2[rr][i]:
                        self.bdirty[0][rr] |= 1 << i
                        self.bdirty[1][rr] |= 1 << i
                    self.keys[rr][i], self.key2[rr][i] = (k0, k1), k2
                    self.put(rr, i, k0, k1, k2, off, r)
            else:
                for i, (k0, k1, k2) in enumerate(cells):
                    if lift:               # pf_cdiff .lf: an opaque FG cell only if its FG changed
                        if (self.opq[rr] >> i) & 1 and k0 == self.keys[rr][i][0]:
                            continue
                        chg = lmove or (k0, k1) != self.keys[rr][i] or k2 != self.key2[rr][i]
                    else:
                        chg = (k0, k1) != self.keys[rr][i] or (off and k2 != self.key2[rr][i])
                    if chg:
                        shown = None
                        if lift:           # deferred 255 (c): pf_shown, from the record before it changes
                            (f0, b0), l0 = self.keys[rr][i], self.key2[rr][i]
                            shown = self.lkey(b0, f0, l0, loff)
                        lp = lift and lmove and not self.nolp and (self.lok or self.lpall)   # lift7 (a): PFV_LPA
                        if lp and k0 != self.keys[rr][i][0]:
                            self.tot["lpoke_fg"] += 1
                        self.keys[rr][i], self.key2[rr][i] = (k0, k1), k2
                        if not self.put(rr, i, k0, k1, k2, off, r, shown, lp):
                            self.bdirty[0][rr] |= 1 << i
                            self.bdirty[1][rr] |= 1 << i
        if self.cstale:                    # deferred 286 (pf.s pf_cdrop): held columns outside the window dropped
            for rr in range(24):
                if not 0 <= self.own[rr] - (cl + oc) <= cr - cl:
                    self.own[rr] = PINV
            self.cstale = False
        # the target's copy plan
        self.bser[b] = self.serial
        valid = (not full) and self.bvalid[b]
        masks = []
        for c in range(cl, cr + 1):
            rr = c % 24
            m = 0xFFFF
            if valid and self.bpcl[b] <= c <= self.bpcr[b] and self.bver[b][rr] == self.ver[rr]:
                m = self.bdirty[b][rr]
            masks.append(m)
            self.bver[b][rr] = self.ver[rr]
            self.bdirty[b][rr] = 0
        self.bpcl[b], self.bpcr[b], self.bvalid[b] = cl, cr, True
        entries = []
        if direct:                         # deferred 286: no copies; the clean's pixels lag
            self.cstale = True
        k = 0
        while k < len(masks) and not direct:
            m = masks[k]
            if not m:
                k += 1
                continue
            j = k + 1
            while j < len(masks) and masks[j] == m:
                j += 1
            width = j - k
            i = 0
            while i < 16:
                if not (m >> i) & 1:
                    i += 1
                    continue
                i0 = i
                while i < 16 and (m >> i) & 1:
                    i += 1
                entries.append((cl + k, 16 * i0, width, 16 * (i - i0)))
                if m == 0xFFFF:
                    r["ncols"] += width
                else:
                    r["nccopy"] += width * (i - i0)
                r["words"] += 16 * (i - i0) * width * 8
            k = j
        self.lps = r["lp"] > 0
        self.prev = (lift, lmove, inval, r["cacc"], r["cmiss"])
        self.tot["lp_renders"] += int(self.lps)
        d = (-x) & 63
        for kk in ("nclean", "cacc", "cmiss", "words", "dec", "tdec", "skip"):
            self.tot[kk] += r[kk]
        return {"x": x, "org": self.orgx, "Y": Y, "wx": self.wx, "full": full, "rebased": rebased,
                "inval": inval, "p0": self.base[b] + 8 * ((x - 1) >> 6) + LINEB * Y,
                "con1": (d & 15) * 0x11 | ((d >> 4) & 3) * 0x4400, "d": d,
                "nclean": r["nclean"], "ncols": r["ncols"], "nccopy": r["nccopy"], "cmiss": r["cmiss"],
                "cacc": r["cacc"], "npd": len(entries), "words": r["words"], "entries": entries,
                "buf": b, "lift": int(lift), "lmove": int(lmove), "dec": r["dec"], "tdec": r["tdec"],
                "skip": r["skip"]}


def te_entry(p: np.ndarray) -> bytes:
    """16x16 pens -> tile entry (m2api.i TE): per line planes 0-3, then the mask (pen != 0)."""
    weights = (1 << (15 - np.arange(16))).astype(np.int64)
    out = np.zeros((16, 5), dtype=np.int64)
    for k in range(4):
        out[:, k] = (((p.astype(np.int64) >> k) & 1) * weights).sum(1)
    out[:, 4] = ((p != 0) * weights).sum(1)
    return out.astype(">u2").tobytes()


def pf_make_data(kind: int, sts: list[PSt], store: dict[int, np.ndarray], combof=None, combob=None,
                 images=None, plant: int = -1) -> bytes:
    tiletab = np.full(16384, 0xFFFF, dtype=">u2")
    te = bytearray()
    for i, t in enumerate(sorted(store)):
        tiletab[t] = i
        te += te_entry(store[t])
    pokes = bytearray()
    rows = []
    for st in sts:
        first = len(pokes) // 8
        for layer, row, col, raw in st.pokes:
            pokes += struct.pack(">BBBxI", layer, row, col, raw & 0xFFFFFFFF)
        rows.append(struct.pack(STATE_FMT, st.bgx & 511, st.bgy & 511, st.fgx & 511, st.fgy & 511,
                                st.gen0, st.gen1, st.L, st.Lh, st.lmin, st.lmax, st.mode, st.hold,
                                st.ncb, st.ncf, len(st.pokes), first, st.p2b))
    tab = b"".join(rows)
    p2b = bytes(b for t in P2B for b in t)
    blobs = [(bytes(te), DEST["testore"], DEST["testore_end"]), (tiletab.tobytes(), DEST["tiletab"], DEST["combof"]),
             (tab, DEST["states"], DEST["states_end"]), (p2b, DEST["p2b"], DEST["p2b_end"])]
    if kind == 0:
        blobs += [(np.asarray(combof, dtype=">u4").tobytes(), DEST["combof"], DEST["combob"]),
                  (np.asarray(combob, dtype=">u4").tobytes(), DEST["combob"], DEST["pokes"]),
                  (bytes(pokes), DEST["pokes"], DEST["pokes_end"])]
        a_cf, a_cb, a_pk, a_im = DEST["combof"], DEST["combob"], DEST["pokes"], 0
    else:
        im = np.asarray(images, dtype=">u4").tobytes()
        blobs += [(im, DEST["images"], DEST["images_end"]), (bytes(pokes), DEST["pokes_real"], DEST["pokes_real_end"])]
        a_cf = a_cb = 0
        a_pk, a_im = DEST["pokes_real"], DEST["images"]
    for data, lo, hi in blobs:
        if lo + len(data) > hi:
            raise ValueError(f"data blob of {len(data)} bytes at ${lo:06X} exceeds ${hi:06X}")
    head = struct.pack(">4sIIIIIIIIIiII", b"PFTE", len(sts), kind, DEST["states"], DEST["tiletab"],
                       DEST["testore"], a_cf, a_cb, a_pk, a_im, plant, len(blobs), DEST["p2b"])
    head += bytes(64 - len(head))
    off = 64 + 12 * len(blobs)
    table, body = b"", b""
    for data, lo, _ in blobs:
        data = data + bytes(-len(data) % 4)
        table += struct.pack(">III", off + len(body), len(data), lo)
        body += data
    return head + table + body


PF_TEC = 256          # pf.s's TE cache (deferred 255): entries; at DEST["tec"] (--define NOTEC=1: none)
assert DEST["tec"] + PF_TEC * 164 <= 0x0B4000
SCENES_TEC, SCENES_TEC_BASE = 32, 0x0B2000     # cmd_scenes: its images end at $B2000 (see there)
assert SCENES_TEC_BASE + SCENES_TEC * 164 <= 0x0B4000


TEC_HI = 0x057700     # lift6: a larger --define PF_TEC=N (power of 2) goes under MAP_S4, over the store (testore_end)


def pf_defs(defs: dict | None) -> dict:
    d = {"PFT_PF": 1, **(defs or {})}
    if "NOTEC" in d:
        return d
    n = int(d.get("PF_TEC", PF_TEC))
    if n > PF_TEC and "PF_TEC_BASE" not in d:   # lift6: the variable cache's size (pf.s PFV_TEM / PFV_TES)
        assert n & (n - 1) == 0
        base = (TEC_HI - n * 164) & ~0xF
        DEST["testore_end"] = min(DEST["testore_end"], base)
        d = {"PF_TEC_BASE": base, **d}
    return {"PF_TEC": PF_TEC, "PF_TEC_BASE": DEST["tec"], **d}


def pf_build(out: Path, data: bytes, defs: dict | None = None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    (out / "pftest_data.bin").write_bytes(data)
    gen = out / "gen"
    C().m2map.write(gen)
    dl = [f"-D{k}={v}" for k, v in pf_defs(defs).items()]
    subprocess.run([str(VASM), "-Fbin", "-m68020", "-quiet", *dl, "-I", str(out), "-I", str(gen),
                    "-I", str(ROOT / "src" / "hal"), "-I", str(ROOT), "-L", str(out / "pftest.lst"), "-Lnf",
                    "-o", str(out / "pftest.bin"), str(SRC)], check=True, cwd=ROOT)
    return _boot_and_adf(out, out / "pftest.bin")


# ---------------------------------------------------------------------------- synthetic world
SYN_SEED = 0x71A7


def syn_world() -> dict:
    """A synthetic tile store (random pens, no game data) and VRAM combination tables."""
    rng = np.random.default_rng(SYN_SEED)
    nums = rng.choice(16384, size=112, replace=False)
    bgt, fgt, miss = nums[:48], nums[48:96], nums[96:]
    store = {}
    for t in bgt:
        store[int(t)] = rng.integers(0, 16, (16, 16)).astype(np.uint8)
    for i, t in enumerate(fgt):
        p = rng.integers(1, 16, (16, 16)).astype(np.uint8)
        dens = 0.0 if i < 6 else (0.25 if i < 26 else 0.8)
        p[rng.random((16, 16)) >= dens] = 0
        store[int(t)] = p

    def combos(pool, junk_attr):
        n = 4096
        tiles = np.where(rng.random(n) < 0.95, rng.choice(pool, n), rng.choice(miss, n)).astype(np.int64)
        attr = rng.integers(0, 16, n) | (rng.integers(0, 4, n) << 6)
        j = rng.random(n) < 0.25
        attr = attr | np.where(j, (rng.integers(0, 4, n) << 4) | (rng.integers(0, 256, n) << 8), 0)
        tiles = tiles | np.where(rng.random(n) < 0.25, rng.integers(0, 4, n) << 14, 0)
        return ((attr.astype(np.int64) << 16) | tiles).astype(np.int64)

    cf, cb = combos(fgt, True), combos(bgt, True)
    lr = np.random.default_rng(SYN_SEED + 7)   # lift mode (deferred 255): 4 opaque FG tiles
    opq = []
    for k in range(4):
        t = 100 + 997 * k
        assert t not in store and t not in miss
        store[t] = lr.integers(1, 16, (16, 16)).astype(np.uint8)
        opq.append(t)
    ur = np.random.default_rng(SYN_SEED + 11)  # deferred 255 (c): vertically uniform BG tiles, a near miss
    uni = []
    for k in range(3):
        t = 300 + 997 * k
        assert t not in store and t not in miss
        store[t] = np.repeat(ur.integers(0, 16, (1, 16)), 16, 0).astype(np.uint8)
        uni.append(t)
    near = 700 + 997 * 3
    assert near not in store and near not in miss
    p = store[uni[0]].copy()
    p[9, 5] = (p[9, 5] + 1) & 15                 # one pixel differs from uni[0]
    store[near] = p
    return {"store": store, "combof": cf, "combob": cb, "rng": rng, "opaque_fg": opq,
            "clear_fg": [int(t) for t in fgt[:6]], "part_fg": [int(t) for t in fgt[6:26]],
            "uni_bg": uni, "near_bg": near}


INPLACE_ADJ = 0                                # lift_skip_schedule: misses tuning of the in-place part


def lift_skip_schedule(B: "SchedB", W: int, gofs: int, world: dict) -> int:
    """deferred 255 (c): lift mode cells that keep their pixels across BG steps (skipped: no bq_cell, no dirty
    mark): whole BG columns of vertically uniform tiles (one with alternating flip Y rows: keys change, pixels do
    not; one with a near-miss tile: one pixel differs, not skipped), under clear / partial / opaque FG cells;
    steps of 1-4 and 16 px (same offset: same keys), FG and BG pokes on skipped cells, holds, then the exit."""
    lr = np.random.default_rng(SYN_SEED + 13)
    cb = world["combob"]
    opq, clr, prt = world["opaque_fg"], world["clear_fg"], world["part_fg"]
    uni, near = world["uni_bg"], world["near_bg"]
    DX, FGY = 32, 2

    def add(case, bgy, **kw):
        return B.add(case, W, bgy=bgy, dx=DX, dy=(FGY - bgy) & 511, gofs=gofs, **kw)

    W += 3
    bgy = 100
    st = add("liftu_setup", bgy)
    cb0, cf0, r0 = (st.bgx >> 4) & 31, ((st.bgx + DX) >> 4) & 31, ((8 + FGY) >> 4) & 31
    pal = 5 << 16
    cols = {3: "uni", 4: "flipy", 9: "uni2", 15: "near", 16: "uni"}
    for j, kind in cols.items():
        for row in range(32):
            if kind == "flipy":
                raw = pal | (((row & 1) << 7) << 16) | uni[0]
            elif kind == "uni2":
                raw = (3 << 16) | uni[1]
            elif kind == "near":
                raw = pal | (near if row == 11 else uni[0])
            else:
                raw = pal | uni[0]
            st.pokes.append((1, row, (cb0 + j) & 31, raw))
        for i in range(16):                     # the FG over it: clear, some partial, one opaque
            if i == 6:
                t = (2 << 16) | opq[0]
            elif i in (2, 9, 13):
                t = (int(lr.integers(0, 16)) << 16) | prt[int(lr.integers(0, len(prt)))]
            else:
                t = (1 << 16) | clr[0]
            st.pokes.append((0, (r0 + i) & 31, (cf0 + j) & 31, t))
    for d in (2, 3, 1, 4, 16, 16, -3, -16, 1, 2, 2, -4, 32, 3, 1):
        bgy = (bgy + d) & 511
        add("liftu_step", bgy)
    bgy = (bgy + 2) & 511
    st = add("liftu_poke_fg", bgy)               # FG changes on skipped cells during a BG step
    for j, i in ((3, 4), (16, 10), (9, 1)):
        st.pokes.append((0, (r0 + i) & 31, (cf0 + j) & 31, (7 << 16) | prt[int(lr.integers(0, len(prt)))]))
    add("liftu_step", (bgy + 1) & 511)
    bgy = (bgy + 1) & 511
    st = add("liftu_hold_poke_bg", bgy)          # BG Y held: flip Y (same pixels) and another tile on skipped cells
    vr = ((8 + bgy) >> 4) & 31
    st.pokes.append((1, (vr + 3) & 31, (cb0 + 3) & 31, pal | (0x80 << 16) | uni[0]))
    st.pokes.append((1, (vr + 5) & 31, (cb0 + 16) & 31, pal | uni[2]))
    st.pokes.append((1, (vr + 8) & 31, (cb0 + 9) & 31, int(cb[int(lr.integers(16, 4096))])))
    st = add("liftu_hold_poke_bank", bgy)        # the same pens, another bank (pf_mcw's later longs differ)
    for j, i, p in ((16, 9, 7), (3, 11, 1), (4, 4, 4), (15, 1, 13)):
        st.pokes.append((1, (vr + i) & 31, (cb0 + j) & 31, (p << 16) | uni[0]))
    for d in (3, 2, 16):
        bgy = (bgy + d) & 511
        st = add("liftu_step_poke_bg", bgy)      # BG changes during BG steps
        vr = ((8 + bgy) >> 4) & 31
        st.pokes.append((1, (vr + 2 + d % 5) & 31, (cb0 + 4) & 31, pal | uni[0]))
        st.pokes.append((1, (vr + 7) & 31, (cb0 + 3) & 31, pal | (uni[2] if d == 2 else uni[0])))
    for _ in range(2):
        add("liftu_hold", bgy)
    # pf_alloc hands back the shown entry (compared in place): OFF = 0 (one BG tile per cell), clear FG, X1 / X2
    # recomposed (A), then exactly 510 other misses (absent tiles 6000+, unique keys), then X1 (flip Y: same
    # pixels) and X2 (another tile) again: the ring is back at their entries.
    d = (2 - bgy) % 16 or 16
    bgy = (bgy + d) & 511
    st = add("liftu_inplace_prep", bgy)
    for i in range(2, 14):
        for j in range(1, 20):
            st.pokes.append((0, (r0 + i) & 31, (cf0 + j) & 31, (1 << 16) | clr[1]))
    add("liftu_hold", bgy)
    vr = ((8 + bgy) >> 4) & 31
    st = add("liftu_inplace_a", bgy)
    st.pokes += [(1, (vr + 3) & 31, (cb0 + 1) & 31, (6 << 16) | uni[0]), (1, (vr + 4) & 31, (cb0 + 1) & 31, (6 << 16) | uni[1])]
    cells = [(i, j) for j in range(1, 20) for i in range(2, 14) if (i, j) not in ((3, 1), (4, 1))]
    used = set(world["store"]) | {int(v) & 0x3FFF for v in world["combob"]} | {int(v) & 0x3FFF for v in world["combof"]}
    free = (t for t in range(6000, 16384) if t not in used)
    for n in (226, 226, 58 + INPLACE_ADJ):
        st = add("liftu_inplace_b", bgy)
        for i, j in cells[:n]:
            st.pokes.append((1, (vr + i) & 31, (cb0 + j) & 31, (9 << 16) | next(free)))
    st = add("liftu_inplace_c", bgy)
    st.pokes += [(1, (vr + 3) & 31, (cb0 + 1) & 31, (6 << 16) | (0x80 << 16) | uni[0]),
                 (1, (vr + 4) & 31, (cb0 + 1) & 31, (6 << 16) | uni[2])]
    for d in (4, 4):
        bgy = (bgy + d) & 511
        add("liftu_step", bgy)
    W += 1
    add("liftu_exit_bgx", bgy)                    # BG X moved: leave (full redraw) after skips
    bgy = (bgy + 1) & 511
    add("liftu_after_exit", bgy)
    return W


def lift_schedule(B: "SchedB", W: int, gofs: int, world: dict) -> int:
    """deferred 255: the lift mode (FG scroll and BG X fixed, (FGX - BGX) & 15 = 0, BG Y moving):
    an FG with opaque rows / columns and clear cells, BG steps across 511 -> 0, pokes, holds, exits."""
    lr = np.random.default_rng(SYN_SEED + 3)
    cf, cb = world["combof"], world["combob"]
    opq, clr = world["opaque_fg"], world["clear_fg"]
    DX = 32
    fgy = [509]

    def fgraw(tiles):
        t = int(tiles[int(lr.integers(0, len(tiles)))])
        return ((int(lr.integers(0, 16)) | (int(lr.integers(0, 4)) << 6)) << 16) | t

    def add(case, bgy, **kw):
        return B.add(case, W, bgy=bgy, dx=DX, dy=(fgy[0] - bgy) & 511, gofs=gofs, **kw)

    W += 3
    bgy = 504
    st = add("lift_setup", bgy)
    r0, c0 = ((8 + fgy[0]) >> 4) & 31, ((st.bgx + DX) >> 4) & 31
    for i in range(16):
        for j in range(22):
            if i in (0, 1, 14) or j % 5 == 0:
                st.pokes.append((0, (r0 + i) & 31, (c0 + j) & 31, fgraw(opq)))
            elif (i + 2 * j) % 7 == 0:
                st.pokes.append((0, (r0 + i) & 31, (c0 + j) & 31, fgraw(clr)))
    for d, n in ((3, 12), (4, 6), (1, 4), (2, 4), (-4, 16), (-3, 6), (-1, 4), (-2, 4)):
        for _ in range(n):
            bgy = (bgy + d) & 511
            add("lift_step", bgy)
    for k in (1, 1, 0, 0):                            # lift8 coverage: pal2bank changes mid-lift (INVAL, the lift
        bgy = (bgy + 2) & 511                         # stays) right after lift-path renders: lx_inval_mid
        add("lift_p2b", bgy, p2b=k)
    bgy = (bgy + 3) & 511
    st = add("lift_poke_bg", bgy)                     # a BG run during a BG step
    for row, col in window_cells(st, 1, lr, 0, (3, 4)):
        st.pokes.append((1, row, col, int(cb[int(lr.integers(16, 4096))])))
    st = add("lift_hold_poke_bg", bgy)                # a BG run, BG Y held (key diff only)
    for row, col in window_cells(st, 1, lr, 0, (3, 4)):
        st.pokes.append((1, row, col, int(cb[int(lr.integers(16, 4096))])))
    st = add("lift_hold_poke_fg", bgy)                # FG cells opaque <-> clear, BG Y held
    for row, col in window_cells(st, 0, lr, 0, (3, 4)):
        st.pokes.append((0, row, col, fgraw(opq if (row + col) & 1 else clr)))
    bgy = (bgy - 2) & 511
    st = add("lift_poke_fg", bgy)                     # FG changes during a BG step
    for row, col in window_cells(st, 0, lr, 6):
        st.pokes.append((0, row, col, fgraw(opq) if lr.random() < 0.5 else int(cf[int(lr.integers(16, 4096))])))
    for _ in range(2):
        add("lift_hold", bgy)
    fgy[0] = (fgy[0] + 3) & 511
    add("lift_exit_fgy", bgy)                          # FG Y moved: leave (full redraw)
    for _ in range(3):
        bgy = (bgy + 2) & 511
        add("lift_reenter", bgy)                       # enter again, stay
    W += 1
    add("lift_exit_bgx", bgy)                          # BG X moved: leave
    return W


def ring_schedule(B: "SchedB", W: int, gofs: int, world: dict) -> int:
    """deferred 255, the lift ring (PF_RING): a cabin-like FG (opaque rows 0-2 and 13-15, every 5th column and all
    around; the windows from six FG tiles, so their masks fit beside the ring), BG steps both ways across 511 -> 0 and
    across tile rows (ring rows rewritten), holds, BG pokes in the windows during a step and a hold (ring tiles
    rewritten), an opaque FG change (ring mode stays), a window cell's FG change and an opaque cell opened (ring mode
    left, entered again), pal2bank (left), FG Y and BG X moves (lift mode left). Without PF_RING: lift states."""
    lr = np.random.default_rng(SYN_SEED + 5)
    cf, cb = world["combof"], world["combob"]
    opq, clr = world["opaque_fg"], world["clear_fg"]
    DX = 32
    fgy = [509]
    bgy = 500

    def fgraw(tiles):
        t = int(tiles[int(lr.integers(0, len(tiles)))])
        return ((int(lr.integers(0, 16)) | (int(lr.integers(0, 4)) << 6)) << 16) | t

    def add(case, y, **kw):
        return B.add(case, W, bgy=y, dx=DX, dy=(fgy[0] - y) & 511, gofs=gofs, **kw)

    def steps(case, seq):
        nonlocal bgy
        for d, n in seq:
            for _ in range(n):
                bgy = (bgy + d) & 511
                add(case, bgy)

    win = [int(cf[int(lr.integers(16, 4096))]) for _ in range(5)] + [fgraw(clr)]
    W += 5
    st = add("ring_setup", bgy)
    r0, c0 = ((8 + fgy[0]) >> 4) & 31, ((st.bgx + DX) >> 4) & 31
    for i in range(-2, 18):
        for j in range(-2, 24):
            v = fgraw(opq) if i < 3 or i > 12 or j < 0 or j > 21 or j % 5 == 0 else win[(3 * i + j) % len(win)]
            st.pokes.append((0, (r0 + i) & 31, (c0 + j) & 31, v))
    steps("ring_step", ((2, 8), (3, 6), (1, 5), (4, 8), (-3, 10), (-1, 4), (-4, 12), (2, 3)))
    for _ in range(3):
        add("ring_hold", bgy)
    bgy = (bgy + 3) & 511
    st = add("ring_poke_bg", bgy)                       # BG tiles in the windows change during a step
    for row, col in window_cells(st, 1, lr, 0, (3, 4)):
        st.pokes.append((1, row, col, int(cb[int(lr.integers(16, 4096))])))
    st = add("ring_hold_poke_bg", bgy)                  # and during a hold
    for row, col in window_cells(st, 1, lr, 0, (3, 4)):
        st.pokes.append((1, row, col, int(cb[int(lr.integers(16, 4096))])))
    steps("ring_step2", ((-2, 6),))
    bgy = (bgy - 2) & 511
    st = add("ring_poke_fg_opq", bgy)                   # an opaque FG cell changes, stays opaque: ring mode stays
    st.pokes.append((0, (r0 + 1) & 31, (c0 + 7) & 31, fgraw(opq)))
    steps("ring_step3", ((3, 4),))
    bgy = (bgy + 3) & 511
    st = add("ring_poke_fg_win", bgy)                   # a window cell's FG changes: left, then entered again
    st.pokes.append((0, (r0 + 6) & 31, (c0 + 8) & 31, win[(3 * 6 + 9) % len(win)]))
    steps("ring_step4", ((-3, 12),))
    bgy = (bgy - 3) & 511
    st = add("ring_fg_open", bgy)                       # an opaque cell opened (one window cell more): left, again
    st.pokes.append((0, (r0 + 2) & 31, (c0 + 10) & 31, win[0]))
    steps("ring_step5", ((2, 12),))
    bgy = (bgy + 2) & 511
    add("ring_p2b", bgy, p2b=1)                         # pal2bank: a full redraw, left
    steps("ring_step6", ((1, 14),))                     # (the cool-down, then entered again)
    fgy[0] = (fgy[0] + 3) & 511
    add("ring_exit_fgy", bgy)                           # FG Y moved: lift mode left
    steps("ring_reenter", ((2, 14),))
    W += 1
    add("ring_exit_bgx", bgy)                           # BG X moved
    return W


class SchedB:
    """Builds pf-mode states in pf's world-X domain (each BGX step is unwrapped as pf does)."""

    def __init__(self):
        c = C()
        self.xmin, self.xmax = c.XMIN, c.XMAX
        self.sts: list[PSt] = []
        self.W = None
        self.lbgx = None
        self.orgx = None

    def x(self) -> int:
        return self.W - self.orgx

    def add(self, case: str, W: int, bgy: int = 504, dx: int = 0, dy: int = 0, gofs: int = 0, **kw) -> PSt:
        bgx = W & 511
        if self.W is None:
            Wpf = bgx
        else:
            d = (bgx - self.lbgx) & 511
            Wpf = self.W + (d - 512 if d >= 256 else d)
        self.W, self.lbgx = Wpf, bgx
        if self.orgx is None or not (self.xmin <= Wpf - self.orgx <= self.xmax):
            self.orgx = Wpf & -16
        st = PSt(bgx=bgx, bgy=bgy & 511, fgx=(bgx + dx) & 511, fgy=(bgy + dy) & 511,
                 gen0=(Wpf >> 4) + gofs, gen1=((Wpf + dx) >> 4) + gofs, case=case, wx=Wpf, **kw)
        self.sts.append(st)
        return st


def window_cells(st: PSt, layer: int, rng, n: int, run: tuple[int, int] | None = None) -> list[tuple]:
    """n random (row, column) tilemap cells of the layer that the window shows."""
    sx = st.bgx if layer else (st.bgx + ((st.fgx - st.bgx) & 0x1F0)) & 511
    sy = st.bgy if layer else st.fgy
    r0, c0 = ((8 + sy) >> 4) & 31, (sx >> 4) & 31
    if run:
        h, w = run
        rr, cc = int(rng.integers(0, 15 - h)), int(rng.integers(0, 20 - w))
        return [((r0 + rr + i) & 31, (c0 + cc + j) & 31) for i in range(h) for j in range(w)]
    return [((r0 + int(rng.integers(0, 15))) & 31, (c0 + int(rng.integers(0, 21))) & 31) for _ in range(n)]


# pal2bank cases (pf_schedule): (case, P2B table, scroll steps); a state without a step leaves
# VRAM and scroll alone, so only the bank change can redraw it
P2B_CASES = (("p2b_perm", 1, (0, 0)), ("p2b_perm_scroll", 1, (3, 3, 3, 3)), ("p2b_merge", 2, (1, 0)),
             ("p2b_bg_only", 3, (0, 0)), ("p2b_fg_only", 4, (2, 0)), ("p2b_identity", 0, (0, 0)))


def pf_schedule(world: dict, plant_short: bool = False, plant: int = 0) -> list[PSt]:
    rng = np.random.default_rng(SYN_SEED + 1)
    cf, cb = world["combof"], world["combob"]
    B = SchedB()
    W = 300
    B.add("init", W)
    W += 1
    B.add("init", W)
    if plant_short and plant == 3:        # planted fault 3: bank changes, then an FG offset
        for _ in range(8):                # change that redraws everything
            W += 1
            B.add("fine_right_1px", W)
        for case, k, steps in P2B_CASES:
            for step in steps:
                W += step
                B.add(case, W, p2b=k)
        for _ in range(4):
            W += 3
            B.add("fg_dx32", W, dx=32)
        for _ in range(4):
            W += 2
            B.add("end", W, dx=32, hold=2)
        return B.sts
    if plant_short:                       # the planted-fault runs: fine steps through d = 0
        for _ in range(140):
            W += 1
            B.add("fine_right_1px", W)
        for _ in range(4):
            W += 2
            B.add("end", W, hold=2)
        return B.sts
    for case, step in (("fine_right_1px", 1), ("fine_left_1px", -1)):
        for i in range(129):
            W += 2 * step if i == 64 else step      # one 2-px step swaps the buffers' parities
            B.add(case, W)
    for k in (2, 3, 15, 16, 64, 255):
        n = 16 if k == 255 else 40
        for case, step in ((f"step{k}_right", k), (f"step{k}_left", -k)):
            for _ in range(n):
                W += step
                B.add(case, W)
    for y in list(range(17)) + list(range(16, -1, -1)):
        W += 7 if len(B.sts) % 2 else -5
        B.add("vertical_y", W, bgy=(y - 8) & 511)
    for case, sgn in (("slack_right", 1), ("slack_left", -1)):
        lim = B.xmax if sgn > 0 else B.xmin
        bgy = 7 if sgn > 0 else 504           # Y = 15 at the right end, 0 at the left end
        start = lim - 65 * sgn                # the sweep starts 65 px before the limit
        while (start - B.x()) * sgn > 250:
            W += 250 * sgn
            B.add(case + "_travel", W, bgy=bgy)
        for j in range(65, -1, -1):
            for _ in range(2):
                W = B.orgx + lim - sgn * j
                B.add(case, W, bgy=bgy)
        for _ in range(2):
            W += sgn
            B.add(case + "_rebase", W, bgy=bgy)
        for _ in range(6):
            W += 3 * sgn
            B.add(case + "_after", W, bgy=bgy)
    for jump in (300, -411, 100003):          # BGX jumps (pf unwraps them as steps < 256)
        W += jump
        B.add("jump", W)
        W = B.W + 1
        B.add("jump", W)
    gofs = 0
    for _ in range(2):                        # scene changes: every VRAM cell new, in place
        gofs += 1000
        W += 3
        B.add("scene_vram", W, gofs=gofs)
    for case, layer, n, run in (("poke_bg_1", 1, 1, None), ("poke_fg_1", 0, 1, None),
                                ("poke_bg_run", 1, 0, (6, 1)), ("poke_fg_block", 0, 0, (3, 3)),
                                ("poke_both", 2, 12, None), ("poke_bg_row", 1, 0, (1, 8))):
        for rep in range(2):
            st = B.add(case, W + 3 * rep + 1, gofs=gofs)
            layers = (0, 1) if layer == 2 else (layer,)
            for L in layers:
                for row, col in window_cells(st, L, rng, n, run):
                    raw = int((cb if L else cf)[int(rng.integers(16, 4096))])
                    st.pokes.append((L, row, col, raw))
        W = B.W
    for case, k, steps in P2B_CASES:          # pal2bank changes (M3): redrawn with the new banks
        for step in steps:
            W += step
            B.add(case, W, gofs=gofs, p2b=k)
    for case, dx, dy in (("fg_dx32", 32, 0), ("fg_dxm16", -16, 0), ("fg_dy16", 0, 16),
                         ("fg_yoff1", 0, 1), ("fg_yoff7", 0, 7), ("fg_yoff15", 0, 15),
                         ("fg_dx48_yoff5", 48, 5), ("modemiss_dx5", 5, 0), ("fg_aligned", 0, 0)):
        for i in range(8):
            W += 3 if i % 2 else 17
            st = B.add(case, W, dx=dx, dy=dy, gofs=gofs)
            if i == 5:
                for row, col in window_cells(st, 0, rng, 4):
                    st.pokes.append((0, row, col, int(cf[int(rng.integers(16, 4096))])))
    W = lift_schedule(B, W, gofs, world)       # deferred 255: the lift mode
    W = lift_skip_schedule(B, W, gofs, world)  # deferred 255 (c): cells that keep their pixels
    W = ring_schedule(B, W, gofs, world)       # deferred 255: the lift ring (PF_RING)
    for i in range(10):                       # cell-cache pressure: unique cells (misses, evictions)
        W += 64
        B.add("cache_cold_scroll", W, gofs=gofs, ncb=4096, ncf=4096)
    for _ in range(2):
        gofs += 777
        W += 1
        B.add("cache_cold_scene", W, gofs=gofs, ncb=4096, ncf=4096)
    gofs += 555
    W += 1
    B.add("cache_warm_scene", W, gofs=gofs)
    for L in (0, 52, 60, 100, 200, 255, 256, 291, 292, 300, 311, 312):
        W += 5
        lmax = L - 1 if L > 57 else 250
        B.add("flip_strobe", W, gofs=gofs, L=L, lmax=min(lmax, 250), hold=2)
    for Lh in (0xC0, 0xD0, 0xD4, 0xD6, 0xD8, 0xDA, 0xDC, 0xDE, 0xE0, 0xE2):
        W += 5
        B.add(f"flip_strobe_probe_L312_h{Lh:02X}", W, gofs=gofs, L=312, Lh=Lh, hold=2)
        W += 5
        B.add("flip_probe_recovery", W, gofs=gofs, hold=2)
    W += 5
    B.add("flip_strobe_after_wait_line", W, gofs=gofs, L=100, lmin=150, lmax=250, hold=2)
    for L in (0, 60, 150, 291, 300, 312):
        W += 5
        B.add("flip_header", W, gofs=gofs, L=L, mode=1, lmin=60, lmax=250, hold=2)
    for _ in range(3):
        W += 2
        B.add("end", W, gofs=gofs, hold=2)
    return B.sts


# ---------------------------------------------------------------------------- real data (scenes)
def scenes_world() -> dict:
    """M1's bgtest snapshots (MAME captures, both layers) and real-VRAM sweeps. ROM-derived:
    the tiles come from the user's ROMs (tools/assets/gfx.py); everything stays in build/."""
    C()
    import bgtest
    import gfx
    tiles = gfx.load_tiles()["bgtiles"]
    imgs: list[bytes] = []
    sts: list[PSt] = []

    def image(ref: str, col=None) -> int:
        base = bgtest.CAP / ref
        fg = Path(str(base) + ".vram0.bin").read_bytes()
        bg = Path(str(base) + ".vram1.bin").read_bytes()
        if col:
            oref, c = col
            ob = Path(str(bgtest.CAP / oref) + ".vram1.bin").read_bytes()
            v = np.frombuffer(bg, dtype=">u4").reshape(32, 32).copy()
            v[:, c] = np.frombuffer(ob, dtype=">u4").reshape(32, 32)[:, c]
            bg = v.tobytes()
        blob = fg + bg
        if blob not in imgs:
            imgs.append(blob)
        return imgs.index(blob)

    def regs(ref: str) -> list[int]:
        return json.loads(Path(str(bgtest.CAP / ref) + ".regs.json").read_text())["regs"]

    def add(case, img, bgx, bgy, fgx, fgy, hold=4):
        sts.append(PSt(bgx=bgx & 511, bgy=bgy & 511, fgx=fgx & 511, fgy=fgy & 511, gen0=img, case=case, hold=hold))

    for label, ref, ov in bgtest.SNAPSHOTS:
        r = regs(ref)
        img = image(ref, ov.get("col"))
        bgx, bgy = (r[2] + 7) & 511, (r[3] + 4) & 511
        fgx, fgy = (r[0] + 3) & 511, (r[1] + 4) & 511
        ofx, ofy = fgx - bgx, fgy - bgy
        if "sx" in ov:
            bgx = ov["sx"]
        if "sy" in ov:
            bgy = ov["sy"]
        fgx, fgy = bgx + ofx, bgy + ofy
        if ov.get("dx") or ov.get("dy"):
            for i in range(32):
                add(label, img, bgx + i * ov.get("dx", 0), bgy + i * ov.get("dy", 0),
                    fgx + i * ov.get("dx", 0), fgy + i * ov.get("dy", 0))
        else:
            add(label, img, bgx, bgy, fgx, fgy, hold=8)
    for ref, case, step, n in (("full1/f004250", "street_scroll_right_7", 7, 80),
                               ("full1/f008250", "street_scroll_left_13", -13, 48),
                               ("full1/f001250", "street_fg_scroll_right_3", 3, 40)):
        r = regs(ref)
        img = image(ref)
        bgx, bgy = (r[2] + 7) & 511, (r[3] + 4) & 511
        fgx, fgy = (r[0] + 3) & 511, (r[1] + 4) & 511
        for i in range(n):
            add(case, img, bgx + i * step, bgy, fgx + i * step, fgy, hold=1)
    r = regs("full1/f002000")
    img = image("full1/f002000")
    for case, dx, dy in (("street_fg_dx16", 16, 0), ("street_fg_dx_m32", -32, 0), ("street_fg_dy1", 0, 1),
                         ("street_fg_dy_m6", 0, -6)):
        bgx, bgy = (r[2] + 7) & 511, (r[3] + 4) & 511
        for i in range(6):
            add(case, img, bgx + 5 * i, bgy, bgx + 5 * i + dx, bgy + dy, hold=2)
    for _ in range(3):
        add("end", 0, 0, 504, 0, 504, hold=2)
    images = np.zeros((len(imgs), 2, 32, 32), dtype=np.int64)
    for i, blob in enumerate(imgs):
        images[i] = np.frombuffer(blob, dtype=">u4").reshape(2, 32, 32).astype(np.int64)
    used = sorted({int(t) for blob in imgs for t in (np.frombuffer(blob, dtype=">u2")[1::2] & 0x3FFF)})
    store = {t: tiles[t] for t in used}
    return {"sts": sts, "images": images, "store": store, "pens": tiles}


# ---------------------------------------------------------------------------- run (pf mode)
def pf_run(kind: int, sts: list[PSt], store: dict, pens: np.ndarray, out: Path, max_frames: int,
           combof=None, combob=None, images=None, defs: dict | None = None, plant: int = -1,
           build_only: bool = False, quiet_fd: int | None = None) -> dict:
    """Builds and runs a pf-mode payload, checks every frame and the payload log. Returns the
    report (also written to out/results.json)."""
    import shutil
    pf_defs(defs)          # lift6: a larger TE cache lowers DEST["testore_end"] before the data is packed
    data = pf_make_data(kind, sts, store, combof, combob, images, plant)
    adf = pf_build(out, data, defs)
    n = len(sts)
    info = {"states": n, "payload_bytes": (out / "pftest.bin").stat().st_size, "data_bytes": len(data)}
    if build_only:
        return info
    import emu
    out_fd = quiet_fd if quiet_fd is not None else emu._quiet_fds(out / "core.log")
    say = lambda msg: os.write(out_fd, (msg + "\n").encode())
    shutil.rmtree(out / "fail", ignore_errors=True)
    for f in ("frame_sample.png", "frame_sample.json"):
        (out / f).unlink(missing_ok=True)
    # simulate VRAM and pf, state by state
    vs = VramSim(combof, combob, images)
    model = PfModel(set(store), store, pf_defs(defs).get("PF_TEC", 0) if "NOTEC" not in pf_defs(defs) else 0)
    model.nomemo = "L7MEMO" not in defs or "L7NOMEMO" in defs   # lift9: the memo and the lift path opt-in
    model.scn1off = "PF_SCN1OFF" in defs
    model.nolp = "L7LP" not in defs or "L7NOLP" in defs
    model.lpall = "L7LPALL" in defs
    vrams, md = [], []
    for s, st in enumerate(sts):
        if s:
            model.commit((s - 1) & 1)
        vs.apply(st, kind)
        v = vs.v.copy()                # (plant 2 corrupts the payload's shadow, not this VRAM)
        vrams.append(v)
        md.append(model.render(st, v, s & 1))
    cache: dict[int, np.ndarray] = {}

    def exp_of(s):
        if s not in cache:
            if len(cache) > 8:
                cache.pop(next(iter(cache)))
            cache[s] = pf_expected(vrams[s], sts[s], pens, P2B[sts[s].p2b])
        return cache[s]

    res = run_frames(adf, n, exp_of, b"PFT2", out, max_frames, say)
    ram = res["ram"]
    slog = read_slog(ram, n, PF_SLOGSZ)
    tb = timing_and_bits(n, [s.case for s in sts], [s.mode for s in sts], slog, res, PF_VLOG,
                         C().API["R_SHOWN_BIT"])
    keys = ("x", "org", "p0", "con1", "Y", "full", "nclean", "ncols", "nccopy", "cmiss", "cacc", "npd", "words",
            "wx", "buf")
    model_fail = 0
    # PF_RING: from the first lift state on, the cell counters are not the model's (ring renders compose no cells;
    # the cache keeps 32 entries while in ring mode): the pictures are checked, the counters are not
    ring = "PF_RING" in defs
    r0 = next((s for s in range(n) if sts[s].case.startswith(("lift", "ring"))), n) if ring else n
    ckeys = ("nclean", "ncols", "nccopy", "cmiss", "cacc", "npd", "words")
    for s in range(n):
        for k in keys:
            if s >= r0 and k in ckeys:
                continue
            if slog[s][k] != md[s][k]:
                tb["per_state"][s]["ok"] = False
                tb["per_state"][s]["notes"].append(f"payload {k}={slog[s][k]} model {md[s][k]}")
        if not tb["per_state"][s]["ok"] and any(t.startswith("payload") for t in tb["per_state"][s]["notes"]):
            model_fail += 1
    pf = C().PF
    pfd = C().MAP["PFDATA"]
    pfs = {k: struct.unpack_from(">I", ram, pfd + pf[k])[0] for k in pf if k.startswith("PFS_")}
    cases = [s.case for s in sts]
    rep = {"info": info, "frames_checked": len(res["frames"]), "frames_bad": len(res["bad_frames"]),
           "bad_frames_first": res["bad_frames"][:20], "shown_bit": tb["shown_bit"],
           "never": tb["never"][:20], "outside": tb["outside"][:20], "per_state": tb["per_state"]}
    nprobe = sum(1 for c in cases if "probe" in c and "recovery" not in c)
    rep["global"] = global_checks(rep, n, cases, res["status"], nprobe)
    rep["global"]["payload_log_matches_model"] = model_fail == 0
    rep["global"]["pf_no_pinned_eviction"] = pfs["PFS_PINEVICT"] == 0 and pfs["PFS_FORCED"] == 0
    rep["global"]["pf_counters_match_model"] = (
        pfs["PFS_RENDERS"] == n and pfs["PFS_MISS"] == model.tot["cmiss"] and pfs["PFS_ACC"] == model.tot["cacc"]
        and pfs["PFS_CELLS"] == model.tot["nclean"] and pfs["PFS_DECFAIL"] == model.tot["decfail"]
        and pfs["PFS_REBASE"] == model.tot["rebase"] and pfs["PFS_INVAL"] == model.tot["inval"]
        and pfs["PFS_P2B"] == model.tot["p2b"] and pfs.get("PFS_TEDEC") == model.tot["tdec"]
        and pfs.get("PFS_SKIP") == model.tot["skip"])
    if ring:                                   # (the ring's counters by the listing: parse_equates misreads them)
        import re
        lsy = {m.group(2): int(m.group(1), 16) for m in re.finditer(r"^([0-9A-F]{8}) (PFS_R\w+)$",
               (out / "pftest.lst").read_text(errors="replace"), re.M)}
        rc = {k: struct.unpack_from(">I", ram, pfd + v)[0] for k, v in lsy.items()}
        rep["global"]["pf_counters_match_model"] = pfs["PFS_RENDERS"] == n
        rep["global"]["ring_entered"] = rc.get("PFS_RENT", 0) > 0
        rep["ring"] = {"counters_from_state": r0, **rc}
    rep["pf_counters"] = pfs
    rep["model_totals"] = dict(model.tot)
    rep["cases"] = case_table(cases, tb["per_state"], res["frames"])
    rep["coverage"] = coverage(md, sts)
    rep["costs"] = cost_summary(slog, md, sts)
    rep.update(offset=res["offset"], stripe_rows=res["stripe_rows"], wall_s=res["wall_s"],
               emu_frames=res["emu_frames"], status=list(res["status"][:8]))
    rep["state_failures"] = [p for p in tb["per_state"] if not p["ok"]][:40]
    rep["probes"] = [p for p in tb["per_state"] if "probe" in cases[p["state"]]]
    per_state = rep.pop("per_state")
    (out / "results.json").write_text(json.dumps(rep, indent=1, default=str) + "\n")
    (out / "states.json").write_text(json.dumps(
        [{**{k: v for k, v in st.__dict__.items() if k != "pokes"}, "npokes": len(st.pokes),
          **{k: v for k, v in md[s].items() if k != "entries"}, "log": slog[s], "check": per_state[s]}
         for s, st in enumerate(sts)], default=str) + "\n")
    (out / "pftest.chip").write_bytes(ram)
    rep["_say"] = say
    rep["_fd"] = out_fd
    return rep


def coverage(md: list[dict], sts: list[PSt]) -> dict:
    d = {b: set() for b in (0, 1)}
    for m in md:
        d[m["buf"]].add(m["d"])
    xs = [m["x"] for m in md]
    return {"fine_positions_buffer_A": len(d[0]), "fine_positions_buffer_B": len(d[1]),
            "x_min": min(xs), "x_max": max(xs), "rebases": sum(m["rebased"] for m in md),
            "full_redraws": sum(m["full"] for m in md), "Y_values": sorted({m["Y"] for m in md}),
            "fg_offsets": sorted({((s.fgx - s.bgx) & 511, (s.fgy - s.bgy) & 511) for s in sts})}


def cost_summary(slog: list[dict], md: list[dict], sts: list[PSt]) -> dict:
    """Per-render CPU costs (emulated, CCK, direct mode: blits included in render CCK)."""
    def stat(v):
        v = [x for x in v if x is not None]
        if not v:
            return None
        a = np.array(v, dtype=np.float64)
        return {"n": len(v), "min": int(a.min()), "p50": int(np.median(a)), "max": int(a.max()),
                "mean": round(float(a.mean()), 1)}
    rows = [(lg, m) for lg, m in zip(slog[1:], md[1:])]
    idle = [lg["render_cck"] for lg, m in rows if m["nclean"] == 0 and m["npd"] == 0]
    one = [lg["render_cck"] for lg, m in rows if m["nclean"] == 16 and m["ncols"] == 1 and m["nccopy"] == 0
           and m["cmiss"] == 0 and not m["full"]]
    full = [lg["render_cck"] for lg, m in rows if m["full"]]
    per_miss = [lg["cell_cck"] / lg["cmiss"] for lg, m in rows if lg["cmiss"]]
    lstep = [(lg, m) for lg, m in rows if m["lift"] and m["lmove"] and not m["inval"]]   # lift7
    return {"snap_cck": stat([lg["snap_cck"] for lg, _ in rows]),
            "render_no_change_cck": stat(idle),
            "render_one_new_column_cck": stat(one),
            "render_full_redraw_cck": stat(full),
            "compose_cck_per_miss_in_place": stat(per_miss),
            "lift_step_render_cck": stat([lg["render_cck"] for lg, _ in lstep]),
            "lift_step_cell_cck": stat([lg["cell_cck"] for lg, _ in lstep]),
            "misses_total": int(sum(lg["cmiss"] for lg, _ in rows))}


def pf_report(rep: dict, label: str) -> bool:
    say = rep["_say"]
    for name, c in rep["cases"].items():
        say(f"{'PASS' if c['pass'] else 'FAIL'} {name:32s} states {c['states']:4d} frames {c['frames']:5d} "
            f"exact {c['frames_exact']:5d} px {c['mismatch_px']:7d} border {c['border_bad_px']:5d} "
            f"state_fail {c['state_fail']}")
    for k, v in rep["global"].items():
        say(f"{'ok  ' if v else 'FAIL'} {k}")
    say(f"{label}: frames {rep['frames_checked']} bad {rep['frames_bad']}; shown bit {rep['shown_bit']}; "
        f"coverage {rep['coverage']}; {rep['wall_s']} s")
    say("costs (emulated CCK): " + json.dumps(rep["costs"]))
    say("pf counters: " + json.dumps(rep["pf_counters"]))
    ok = all(rep["global"].values())
    say("RESULT " + ("PASS" if ok else "FAIL"))
    return ok


def _defs(a) -> dict:
    return dict(d.split("=", 1) for d in (getattr(a, "define", None) or []))


def cmd_run(a) -> int:
    if a.spike:
        return cmd_run_spike(a)
    out = Path(a.out) if a.out else T1 / "run"
    w = syn_world()
    sts = pf_schedule(w)
    pens = np.zeros((16384, 16, 16), dtype=np.uint8)
    for t, p in w["store"].items():
        pens[t] = p
    rep = pf_run(0, sts, w["store"], pens, out, a.max_frames, w["combof"], w["combob"],
                 defs=_defs(a), build_only=a.build_only)
    if a.build_only:
        print(json.dumps(rep))
        return 0
    import emu
    ok = pf_report(rep, "run")
    emu._flush_c_stdio()
    os._exit(0 if ok else 1)


def cmd_scenes(a) -> int:
    out = Path(a.out) if a.out else T1 / "scenes"
    w = scenes_world()
    # deferred 255 (the lead, after m30c7): the scenes' images (155,648 B from $8C000) need the area up to $B2000, where
    # `run` keeps its TE cache ($A8000); scenes get a 32-entry cache in the gap above them ($B2000-$B3480 < $B4000):
    # small, so the cache's evictions are exercised on the MAME scenes too
    DEST["images_end"] = SCENES_TEC_BASE
    defs = _defs(a)
    if "NOTEC" not in defs:
        defs = {"PF_TEC": SCENES_TEC, "PF_TEC_BASE": SCENES_TEC_BASE, **defs}
    rep = pf_run(1, w["sts"], w["store"], w["pens"], out, a.max_frames, images=w["images"],
                 defs=defs, build_only=a.build_only)
    if a.build_only:
        print(json.dumps(rep))
        return 0
    import emu
    ok = pf_report(rep, "scenes")
    emu._flush_c_stdio()
    os._exit(0 if ok else 1)


# ============================================================================== game
# The real game with pf.s: the HAL as committed (git HEAD, through the T0 shim), the T0 stubs of
# r_main, blit and spr, and a synthetic tile decoder generated here (no tile store needed: the
# tiles are pseudo-random functions of the tile number). Checks: lockstep with MAME at every
# reference dump, and every checked frame pen-exact against the export slot (cur or prev).
SYNTH_GFX = r"""; GENERATED by tools/amiga/pftest.py (game test) - synthetic tile decoder, test builds only.
; Tile t, line l: plane k = bits 16-31 of ((t << 8) + (l << 3) + k) x $9E3779B1; tiles with
; t & 3 = 0 are empty, t & 3 = 1 sparse (planes AND h4 AND h5), others dense. Mask = OR of
; the planes. Flips applied after generation. No game data.
	include	"m2api.i"
	cnop	0,4
gfx_init:
	movem.l	d0-d3/a0,-(sp)
	lea	gfxs_rev,a0
	moveq	#0,d0
.r:	moveq	#0,d1
	moveq	#8-1,d2
	move.w	d0,d3
.b:	lsr.w	#1,d3
	addx.w	d1,d1
	dbf	d2,.b
	move.b	d1,(a0)+
	addq.w	#1,d0
	cmp.w	#256,d0
	blo.s	.r
	movem.l	(sp)+,d0-d3/a0
	rts

gfx_decode:
	movem.l	d1-d7/a0-a3,-(sp)
	move.w	d1,a2			; flags
	moveq	#0,d2
	move.w	d0,d2
	and.w	#$3fff,d2
	moveq	#3,d6
	and.w	d2,d6			; kind
	lsl.l	#8,d2			; t << 8
	move.l	a0,a1
	moveq	#0,d7			; line
.l:	move.l	d7,d3
	lsl.l	#3,d3
	add.l	d2,d3
	move.l	d3,d4
	moveq	#4-1,d5
.p:	move.l	d4,d0
	mulu.l	#$9e3779b1,d0
	swap	d0
	move.w	d0,(a1)+
	addq.l	#1,d4
	dbf	d5,.p
	tst.w	d6
	bne.s	.k1
	clr.l	-8(a1)
	clr.l	-4(a1)
	bra.s	.m
.k1:	cmp.w	#1,d6
	bne.s	.m
	move.l	d4,d0
	mulu.l	#$9e3779b1,d0
	swap	d0
	move.l	d4,d1
	addq.l	#1,d1
	mulu.l	#$9e3779b1,d1
	swap	d1
	and.w	d1,d0
	and.w	d0,-8(a1)
	and.w	d0,-6(a1)
	and.w	d0,-4(a1)
	and.w	d0,-2(a1)
.m:	move.w	-8(a1),d0
	or.w	-6(a1),d0
	or.w	-4(a1),d0
	or.w	-2(a1),d0
	move.w	d0,(a1)+
	addq.w	#1,d7
	cmp.w	#16,d7
	blo.s	.l
	move.w	a2,d1
	btst	#1,d1			; GFX_FLIPY: swap lines l and 15 - l
	beq.s	.nx
	move.l	a0,a1
	lea	15*TE_LINE(a0),a3
	moveq	#8-1,d7
.y:	move.l	(a1),d0
	move.l	(a3),(a1)+
	move.l	d0,(a3)+
	move.l	(a1),d0
	move.l	(a3),(a1)+
	move.l	d0,(a3)+
	move.w	(a1),d0
	move.w	(a3),(a1)+
	move.w	d0,(a3)+
	lea	-2*TE_LINE(a3),a3
	dbf	d7,.y
.nx:	btst	#0,d1			; GFX_FLIPX: reverse the bits of every word
	beq.s	.x
	lea	gfxs_rev,a3
	move.l	a0,a1
	moveq	#TE_ROWS-1,d7
.w:	move.w	(a1),d3
	moveq	#0,d4
	move.b	d3,d4
	move.b	(a3,d4.w),d4
	lsl.w	#8,d4
	lsr.w	#8,d3
	move.b	(a3,d3.w),d4
	move.w	d4,(a1)+
	dbf	d7,.w
.x:	moveq	#0,d0
	movem.l	(sp)+,d1-d7/a0-a3
	rts
	cnop	0,4
gfxs_rev:	ds.b	256
"""


def synth_pens() -> np.ndarray:
    """uint8[16384,16,16]: the pens of SYNTH_GFX's tiles (the same function, vectorised)."""
    t = np.arange(16384, dtype=np.uint64)[:, None, None]
    l = np.arange(16, dtype=np.uint64)[None, :, None]
    k = np.arange(6, dtype=np.uint64)[None, None, :]
    h = ((((t << np.uint64(8)) + (l << np.uint64(3)) + k) * np.uint64(0x9E3779B1)) & np.uint64(0xFFFFFFFF)) >> np.uint64(16)
    h = h.astype(np.int64)
    planes = h[..., :4].copy()
    kind = (np.arange(16384) & 3)[:, None, None]
    planes = np.where(kind == 0, 0, planes)
    sparse = (h[..., 4] & h[..., 5])[..., None]
    planes = np.where(kind == 1, planes & sparse, planes)
    bits = 15 - np.arange(16)
    pens = np.zeros((16384, 16, 16), dtype=np.uint8)
    for kk in range(4):
        pens |= (((planes[:, :, kk, None] >> bits[None, None, :]) & 1) << kk).astype(np.uint8)
    return pens


def read_slot(ram_read, exp_addr: int, which: int) -> dict:
    a = C().API
    base = exp_addr + (a["EX_CUR"] if which == 0 else a["EX_PREV"])
    raw = ram_read(base, a["ES_SIZE"])
    tag, tick, bgx, bgy, fgx, fgy, fgv, bgv, npc, flags, pcs, lst, buf, src, fr, sfr = struct.unpack(
        ">IIHHHHIIHHIIHHII", raw)
    return {"tag": tag, "bgx": bgx, "bgy": bgy, "fgx": fgx, "fgy": fgy, "fgvram": fgv, "bgvram": bgv,
            "flags": flags, "buf": buf, "src": src, "commit_frame": fr, "snap_frame": sfr}


def read_snap(ram_read) -> dict:
    a = C().API
    raw = ram_read(C().MAP["R_SNAP"], a["SN_SIZE"])
    tag, = struct.unpack_from(">I", raw, a["SN_TAG"])
    bgx, bgy, fgx, fgy = struct.unpack_from(">HHHH", raw, a["SN_BGX"])
    fgv, bgv = struct.unpack_from(">II", raw, a["SN_FGVRAM"])
    flags, = struct.unpack_from(">H", raw, a["SN_FLAGS"])
    return {"tag": tag, "bgx": bgx, "bgy": bgy, "fgx": fgx, "fgy": fgy, "fgvram": fgv, "bgvram": bgv,
            "flags": flags}


def cmd_game(a) -> int:
    """Lockstep and the playfield pen check in the running game (stub scheduler, sprites off)."""
    sc = a.scenario
    out = Path(a.out) if a.out else T1 / "game"
    out.mkdir(parents=True, exist_ok=True)
    gfx = out / "gfx_synth.s"
    gfx.write_text(SYNTH_GFX)
    adf = out / f"exact_pf_{sc}.adf"
    ref = ROOT / "build" / "m1" / "ref" / sc
    irq = ROOT / "build" / "m1" / "irqpts" / sc / "irqpts.csv"
    cmd = [str(PY), str(ROOT / "tools/build/m2.py"), "--debug-halt", "--scenario", str(ROOT / f"tools/scenarios/{sc}.json"),
           "--irqpts", str(irq), "--modules", f"all=stub,pf=src/hal/pf.s,gfx={gfx}", "--out", str(adf),
           "--hal", "git:1916923", "--boot", "git:1916923",          # the M1 HAL + shim, as T1 ran it
           "--patches", str(ROOT / "tools/build/m1_patches.tsv")]     # the committed M1 list
    # (T6: m2.py's defaults became the integrated build - all=real, working-tree HAL and boot - so
    # this component test now names T1's original configuration explicitly.)
    for d in a.define or []:
        cmd += ["--define", d]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if r.returncode:
        print(r.stdout, r.stderr)
        return 1
    build_rep = json.loads(adf.with_suffix(".json").read_text())
    for p in ("tools/analysis", "tools/build"):
        sys.path.insert(0, str(ROOT / p))
    import m1_lockstep as LS
    import m1run
    mticks, mdumps = LS.load_ref(ref)
    until = a.until or max(mdumps)
    want = sorted(set(range(a.step, until + 1, a.step)) | set(v for v in mdumps if v <= until))
    import emu
    out_fd = emu._quiet_fds(out / f"core_{sc}.log")
    say = lambda msg: os.write(out_fd, (msg + "\n").encode())
    pens = synth_pens()
    e = emu.Emu("a1200", [adf], {"puae_floppy_speed": "0"})
    chip = m1run.Chip(e)
    F = m1run.F
    pending = list(want)
    started = False
    halted_seen = 0
    rows, lock = [], []
    rlog_seen = 0
    renders = []
    t0 = time.time()
    first_frame = None
    api = C().API
    for fr in range(1, a.frames + 1):
        e.run(1)
        if chip.read(STATUS, 4) != b"MUG1":
            continue
        if first_frame is None:
            first_frame = fr
            if pending and not chip.st("halted"):
                chip.wl(STATUS + F["halt_at"], pending[0])
        if chip.st("halted"):
            vbl = chip.st("vbl")
            boot = not started and chip.st("t0") == 0 and vbl == 0
            if not boot and pending and pending[0] == vbl:
                halted_seen += 1
                if vbl in mdumps:
                    res = LS.compare(chip.read(0, 0x200000), mdumps[vbl], LS.DEFAULT_STACK, 4)
                    bad = {k: v["diff_bytes"] for k, v in res["regions"].items() if v["strict"] and v["diff_bytes"]}
                    lock.append({"vbl": vbl, "ok": res["strict_ok"], "diff": bad,
                                 "amiga_ticks": chip.st("ticks"), "mame_ticks": mticks.get(vbl)})
                img = e.screenshot()
                exp_addr = chip.rl(STATUS + api["ST_EXPORT"])
                p2b = list(chip.read(exp_addr + api["EX_PAL2BANK"], 32))   # FG, BG (identity in M2)
                best = None
                for which in (0, 1, 2):
                    # 2 = the pending render (the latest snapshot, r_snap): a halt can capture
                    # the frame that already shows it, before r_vertb commits it after the body
                    sl = read_slot(chip.read, exp_addr, which) if which < 2 else read_snap(chip.read)
                    if not sl["tag"] or not sl["fgvram"] or not sl["bgvram"]:
                        continue
                    vr = np.stack([np.frombuffer(chip.read(sl["fgvram"], 4096), dtype=">u4").reshape(32, 32),
                                   np.frombuffer(chip.read(sl["bgvram"], 4096), dtype=">u4").reshape(32, 32)]
                                  ).astype(np.int64)
                    st = PSt(bgx=sl["bgx"], bgy=sl["bgy"], fgx=sl["fgx"], fgy=sl["fgy"])
                    exp = pf_expected(vr, st, pens, p2b)
                    win = screen_pens(img)[WIN_OFF[1]:WIN_OFF[1] + WIN_H, WIN_OFF[0]:WIN_OFF[0] + WIN_W]
                    mis = int((win != exp).sum())
                    outside = np.ones((FRAME_H, FRAME_W), bool)
                    outside[WIN_OFF[1]:WIN_OFF[1] + WIN_H, WIN_OFF[0]:WIN_OFF[0] + WIN_W] = False
                    border = int((outside & ~(img[..., :3] == 0).all(-1)).sum())
                    cand = (mis + border, which, mis, border, sl)
                    if best is None or cand[0] < best[0]:
                        best = cand
                if best is not None:
                    tot, which, mis, border, sl = best
                    rows.append({"vbl": vbl, "slot": ("cur", "prev", "pending")[which], "mis": mis, "border": border,
                                 "tag": sl["tag"], "lag": vbl - sl["tag"], "bgx": sl["bgx"], "bgy": sl["bgy"],
                                 "fgdx": (sl["fgx"] - sl["bgx"]) & 511, "fgdy": (sl["fgy"] - sl["bgy"]) & 511,
                                 "flags": sl["flags"]})
                    if (mis or border) and sum(1 for x in rows if x["mis"] or x["border"]) <= 20:
                        from PIL import Image
                        Image.fromarray(img).save(out / f"bad_{sc}_v{vbl:05d}.png")
                # per-render records (ring of MAP_RLOG_N)
                stats = C().MAP["R_STATS"]
                cnt = chip.rl(stats + api["RT_LOGCOUNT"])
                n_ring = C().MAP["RLOG_N"]
                for i in range(max(rlog_seen, cnt - n_ring), cnt - 1):   # the newest may be in progress
                    rec = chip.read(C().MAP["R_LOG"] + (i % n_ring) * api["RL_SIZE"], api["RL_SIZE"])
                    renders.append({"cck": struct.unpack_from(">I", rec, api["RL_FECCK"])[0],
                                    "cell_cck": struct.unpack_from(">I", rec, api["RL_CELLCCK"])[0],
                                    "cmiss": struct.unpack_from(">H", rec, api["RL_CMISS"])[0],
                                    "nclean": struct.unpack_from(">H", rec, api["RL_NCLEAN"])[0],
                                    "ncols": struct.unpack_from(">H", rec, api["RL_NCOLS"])[0],
                                    "nccopy": struct.unpack_from(">H", rec, api["RL_NCCOPY"])[0],
                                    "pfwords": struct.unpack_from(">I", rec, api["RL_PFWORDS"])[0],
                                    "flags": struct.unpack_from(">H", rec, api["RL_FLAGS"])[0]})
                rlog_seen = max(rlog_seen, cnt - 1)
                pending.pop(0)
            while pending and pending[0] < vbl + (0 if boot else 1):
                pending.pop(0)
            chip.wl(STATUS + F["halt_at"], pending[0] if pending else 0xFFFFFFFF)
            chip.wl(STATUS + F["halted"], 0)
        if chip.st("t0"):
            started = True
        if chip.read(STATUS + 0x18, 4) == b"CRSH":
            break
        if started and chip.st("vbl") >= until + 1 and not pending:
            break
    pfd = C().MAP["PFDATA"]
    pf = C().PF
    pfs = {k: chip.rl(pfd + pf[k]) for k in pf if k.startswith("PFS_")}
    st = m1run.decode_status(chip.read(STATUS, 0x100))
    checked = [x for x in rows]
    exact = [x for x in rows if x["mis"] == 0 and x["border"] == 0]
    lags = Counter(x["lag"] for x in rows)
    rc = np.array([r["cck"] for r in renders]) if renders else np.zeros(1)
    res = {"scenario": sc, "adf": str(adf), "modules": {k: v["kind"] for k, v in build_rep["modules"].items()},
           "hal_source": build_rep["hal_source"], "halts": halted_seen, "missed": pending[:10],
           "frames_checked": len(checked), "frames_exact": len(exact),
           "slots": dict(Counter(x["slot"] for x in rows)), "lag_histogram": dict(sorted(lags.items())),
           "bad": [x for x in rows if x["mis"] or x["border"]][:20],
           "lockstep": {"compared": len(lock), "equal": sum(x["ok"] for x in lock),
                        "first_bad": next((x for x in lock if not x["ok"]), None)},
           "status": {k: st[k] for k in ("vbl", "ticks", "overrun", "crash", "irq_fail", "irq_miss")},
           "pf_counters": pfs, "renders": len(renders),
           "render_cck_incl_direct_blits": {"p50": int(np.median(rc)), "max": int(rc.max())},
           "cell_misses": int(sum(r["cmiss"] for r in renders)),
           "fg_offsets": sorted({(x["fgdx"], x["fgdy"]) for x in rows}),
           "wall_s": round(time.time() - t0, 1)}
    ok = (res["lockstep"]["compared"] and res["lockstep"]["equal"] == res["lockstep"]["compared"]
          and res["frames_checked"] and res["frames_exact"] == res["frames_checked"] and not res["missed"]
          and not st["crash"] and pfs["PFS_PINEVICT"] == 0 and pfs["PFS_FORCED"] == 0)
    res["pass"] = bool(ok)
    (out / f"game_{sc}.json").write_text(json.dumps({**res, "rows": rows, "lockstep_rows": lock}, indent=1,
                                                    default=str) + "\n")
    say(json.dumps(res, default=str))
    say("RESULT " + ("PASS" if ok else "FAIL"))
    emu._flush_c_stdio()
    os._exit(0 if ok else 1)


# ============================================================================== selftest
def cmd_selftest(a) -> int:
    """(a) planted faults in the expectation, on the pf run's sample frame; (b) planted faults
    in the payload (each in its own process): each must fail where expected."""
    out = T1 / "selftest"
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    run_dir = T1 / "run"
    meta_f = run_dir / "frame_sample.json"
    if not meta_f.exists():
        print("selftest: run `pftest.py run` first (it saves the sample frame)")
        return 1
    from PIL import Image
    meta = json.loads(meta_f.read_text())
    img = np.asarray(Image.open(run_dir / "frame_sample.png").convert("RGB"))
    w = syn_world()
    sts = pf_schedule(w)
    pens = np.zeros((16384, 16, 16), dtype=np.uint8)
    for t, p in w["store"].items():
        pens[t] = p
    s = meta["state"]
    vs = VramSim(w["combof"], w["combob"])
    vr = []
    for i in range(s + 2):
        vs.apply(sts[i], 0)
        vr.append(vs.v.copy())
    st = sts[s]
    ox, oy = meta["offset"]
    win = screen_pens(img)[oy:oy + WIN_H, ox:ox + WIN_W]
    import copy

    def shifted(**kw):
        t = copy.copy(st)
        for k, v in kw.items():
            setattr(t, k, (getattr(t, k) + v) & 511)
        return pf_expected(vr[s], t, pens)

    exp = pf_expected(vr[s], st, pens)
    perm = ((exp & 0x55) << 1) | ((exp & 0xAA) >> 1)
    one = exp.copy()
    one[120, 160] ^= 0x80
    other_p2b = pf_expected(vr[s], st, pens, P2B[1])
    faults = {"none": exp, "x+1": shifted(bgx=1, fgx=1), "x-1": shifted(bgx=-1, fgx=-1),
              "x+16": shifted(bgx=16, fgx=16), "x+64": shifted(bgx=64, fgx=64), "y+1": shifted(bgy=1, fgy=1),
              "fg x+1 only": shifted(fgx=16), "next state's VRAM": pf_expected(vr[s + 1], sts[s + 1], pens),
              "planes swapped": perm.astype(np.uint8), "one pixel bank bit": one,
              "another pal2bank": other_p2b}
    mis = {k: int((win != v).sum()) for k, v in faults.items()}
    res["expectation"] = {"state": s, "mismatches": mis,
                          "pass": mis["none"] == 0 and all(v > 0 for k, v in mis.items() if k != "none")}
    print(json.dumps(res["expectation"]))
    # (b) payload plants, in subprocesses
    for plant in (1, 2, 3):
        p = subprocess.run([str(PY), __file__, "plant", str(plant)], capture_output=True, text=True)
        line = (p.stdout.strip().splitlines() or ["{}"])[-1]
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            r = {"error": p.stdout[-400:] + p.stderr[-400:]}
        r["exit"] = p.returncode
        res[f"plant{plant}"] = r
        print(json.dumps({f"plant{plant}": r}))
    ok = (res["expectation"]["pass"] and res["plant1"].get("caught") and res["plant2"].get("caught")
          and res["plant3"].get("caught"))
    (out / "selftest.json").write_text(json.dumps(res, indent=1) + "\n")
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def cmd_plant(a) -> int:
    """(internal) one planted-fault payload run; prints whether the checks caught it."""
    plant = a.which
    out = T1 / "selftest" / f"plant{plant}"
    w = syn_world()
    sts = pf_schedule(w, plant_short=True, plant=plant)
    pens = np.zeros((16384, 16, 16), dtype=np.uint8)
    for t, p in w["store"].items():
        pens[t] = p
    import emu
    out.mkdir(parents=True, exist_ok=True)
    fd = emu._quiet_fds(out / "core.log")
    pstate = 77 if plant == 2 else -1
    rep = pf_run(0, sts, w["store"], pens, out, 3000, w["combof"], w["combob"],
                 defs={"PFT_PLANT": plant}, plant=pstate, quiet_fd=fd)
    ok = all(rep["global"].values())
    # Where it failed. A wrong picture matches no state, so the frame loop files it under the
    # closest one; the commit log says which state each frame should show (the latest state
    # whose expected first frame is not after it).
    states = json.loads((out / "states.json").read_text())
    exp_first = [0] + [st["log"]["vbl"] + (2 if st["mode"] else 1) for st in states[1:]]
    def on_screen(vbl):
        c = [i for i, f in enumerate(exp_first) if f <= vbl]
        return max(c, key=lambda i: exp_first[i]) if c else 0
    bad_vbls = rep["bad_frames_first"]
    bad_states = sorted({on_screen(v) for v in bad_vbls})
    p0_bad = sorted(st["check"]["state"] for st in states
                    if any(n.startswith("payload p0=") for n in st["check"]["notes"]))
    d0 = p2s = None
    if plant == 1:
        d0 = [i for i, st in enumerate(states) if st["d"] == 0 and i > 0]
        caught = (not ok) and bool(bad_vbls) and set(bad_states) <= set(d0) and p0_bad == d0
    elif plant == 3:
        # pf never sees a bank change, so the picture is stale from the first change until the
        # FG offset change after the pal2bank cases redraws everything: the failing states are
        # pal2bank states, the first among them, and every state after them passes again (the
        # first one after them only notes that the frame before its flip was wrong)
        p2s = [i for i, st in enumerate(sts) if st.case.startswith("p2b_")]
        first = next(i for i, st in enumerate(sts) if st.p2b)
        after = max(p2s) + 1
        failing = [i for i, st in enumerate(states) if not st["check"]["ok"]]
        after_ok = all(n.startswith("frame before the flip") for n in states[after]["check"]["notes"])
        caught = ((not ok) and bool(bad_vbls) and set(bad_states) <= set(p2s) and first in failing
                  and set(failing) <= set(p2s) | {after} and after_ok
                  and not rep["global"]["pf_counters_match_model"])
    else:
        caught = (not ok) and bool(bad_vbls) and bad_states == [pstate]
    r = {"plant": plant, "run_pass": ok, "frames_bad": rep["frames_bad"], "bad_frames": bad_vbls,
         "states_on_screen_in_bad_frames": bad_states, "states_with_wrong_pointer_in_log": p0_bad,
         "failed_checks": [k for k, v in rep["global"].items() if not v], "caught": bool(caught)}
    if d0 is not None:
        r["d0_states"] = d0
    if p2s is not None:
        r["p2b_states"] = p2s
        r["failing_states"] = failing
    emu._flush_c_stdio()
    os.write(fd, (json.dumps(r) + "\n").encode())
    os._exit(0)


# ============================================================================== explore (spike)
VARIANTS = {
    "design": {},
    "ddfstop_98": {"DDFSTOP_V": 0x98}, "ddfstop_a8": {"DDFSTOP_V": 0xA8},
    "ddfstop_b0": {"DDFSTOP_V": 0xB0}, "ddfstop_b8": {"DDFSTOP_V": 0xB8},
    "ddfstop_c0": {"DDFSTOP_V": 0xC0}, "ddfstop_d0": {"DDFSTOP_V": 0xD0},
    "ddfstop_d8": {"DDFSTOP_V": 0xD8},
    "ddfstrt_20": {"DDFSTRT_V": 0x20}, "ddfstrt_28": {"DDFSTRT_V": 0x28},
    "ddfstrt_30": {"DDFSTRT_V": 0x30}, "ddfstrt_38": {"DDFSTRT_V": 0x38},
    "ddfstrt_10": {"DDFSTRT_V": 0x10},
    "fmode_1": {"FMODE_V": 1}, "fmode_0": {"FMODE_V": 0},
    "ptr_plus2": {"PTRADJ": 2}, "ptr_plus4": {"PTRADJ": 4}, "mod_340": {"BPLMOD_V": 340},
}


def explore_schedule() -> list[St]:
    sts = [St(wx=2000, case="init")]
    for x in (0, 1, 15, 16, 17, 32, 33, 48, 63, 64, 65):
        sts.append(St(wx=2048 + x, hold=3, case=f"x{x}"))
    sts.append(St(wx=2200, hold=3, case="end"))
    return sts


def fetched_pens(ram: bytes, p0: int, F: int, M: int, align: bool, planes: int = 8) -> np.ndarray:
    """uint8[240, 8F]: pens of the fetched pixels of each line under a plain memory model:
    plane p starts at p0 + 48p, each line fetches F bytes then adds the modulo M."""
    mem = np.frombuffer(ram, dtype=np.uint8)
    out = np.zeros((WIN_H, 8 * F), dtype=np.int64)
    j = np.arange(WIN_H)
    for p in range(planes):
        start = p0 + ROWB * p + j * (F + M)
        if align:
            start = start & ~7
        idx = start[:, None] + np.arange(F)[None, :]
        idx = np.clip(idx, 0, len(mem) - 1)
        bits = np.unpackbits(mem[idx].astype(np.uint8), axis=1).astype(np.int64)
        out |= bits << p
    return out.astype(np.uint8)


def fit_model(win: np.ndarray, ram: bytes, p0: int, M: int) -> dict:
    """Best (F, align, g) so that window pixel i of line j = fetched pixel i + g of line j."""
    best = None
    for F in (32, 40, 48, 56, 64):
        for align in (False, True):
            fp = fetched_pens(ram, p0, F, M, align)
            for g in range(-64, 8 * F - 1):
                lo, hi = max(0, -g), min(WIN_W, 8 * F - g)
                if hi - lo < 200:
                    continue
                mis = int((win[:, lo:hi] != fp[:, lo + g:hi + g]).sum())
                cand = (mis, -(hi - lo), F, align, g, lo, hi)
                if best is None or cand < best:
                    best = cand
    mis, negv, F, align, g, lo, hi = best
    outside = np.concatenate([win[:, :lo], win[:, hi:]], axis=1)
    vals, cnt = np.unique(outside, return_counts=True) if outside.size else (np.array([]), np.array([]))
    return {"F_bytes": F, "aligned_model": align, "g": g, "valid_cols": [lo, hi], "mismatch": mis,
            "outside_cols_pens": {int(v): int(c) for v, c in zip(vals[:6], cnt[:6])}}


def cmd_variant(a) -> int:
    import emu
    name = a.name
    out = OUT / "var" / name
    defs = {**DESIGN, **VARIANTS[name]}
    sts = explore_schedule()
    adf = build(out, sts, defs)
    out_fd = emu._quiet_fds(out / "core.log")
    e = emu.Emu("a1200", [adf], {"puae_floppy_speed": "0"})
    shots: dict[int, tuple] = {}
    done = None
    for f in range(900):
        e.run(1)
        ram = e.chip_ram()
        if ram[STATUS:STATUS + 4] != b"PFT1":
            continue
        phase, = struct.unpack_from(">I", ram, STATUS + 8)
        if phase < 2:
            continue
        img = e.screenshot()
        v12 = stripe_value(img)
        if v12 is not None:
            ram_vbl, = struct.unpack_from(">I", ram, STATUS + 4)
            vbl = ram_vbl - ((ram_vbl - v12) & 0xFFF)
            shots[vbl] = (img, ram)
        if phase == 3 and done is None:
            done = f
        if done is not None and f > done + 3:
            break
    ram = e.chip_ram()
    slog = read_slog(ram, len(sts), 32)
    model = simulate(sts)
    rows = []
    for s in range(1, len(sts) - 1):
        v = slog[s]["vbl"] + 2
        if v not in shots:
            rows.append({"state": s, "error": "frame not captured"})
            continue
        img, fram = shots[v]
        ox, oy = WIN_OFF
        win = screen_pens(img)[oy:oy + WIN_H, ox:ox + WIN_W]
        exp = expected_pens(rtable(), model[s]["buf"], sts[s].wx, sts[s].y)
        fit = fit_model(win, fram, slog[s]["p0"], defs["BPLMOD_V"])
        d = (-slog[s]["x"]) & 63
        rows.append({"state": s, "x": slog[s]["x"], "d": d, "con1": f"{slog[s]['con1']:04X}",
                     "design_mismatch": int((win != exp).sum()), "non_pen_px": int((win < 0).sum()), **fit})
    rep = {"variant": name, "defs": defs, "bench": bench_report(ram), "states": rows}
    (out / "explore.json").write_text(json.dumps(rep, indent=1) + "\n")
    emu._flush_c_stdio()
    os.write(out_fd, (json.dumps({"variant": name, "ok": True}) + "\n").encode())
    os._exit(0)


def cmd_explore(a) -> int:
    names = a.only or list(VARIANTS)
    procs: list = []
    t0 = time.time()
    pending = list(names)
    while pending or procs:
        while pending and len(procs) < a.jobs:
            nm = pending.pop(0)
            procs.append((nm, subprocess.Popen([str(PY), __file__, "variant", nm],
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        time.sleep(0.5)
        for nm, p in list(procs):
            if p.poll() is not None:
                procs.remove((nm, p))
                print(f"{nm}: exit {p.returncode} ({time.time() - t0:.0f} s)")
    summary = {}
    for nm in names:
        f = OUT / "var" / nm / "explore.json"
        if not f.exists():
            summary[nm] = {"error": "no result"}
            continue
        r = json.loads(f.read_text())
        st = r["states"]
        summary[nm] = {
            "defs": r["defs"],
            "slots_per_line": r["bench"]["bitplane_slots_per_line"],
            "free_slots_per_line": r["bench"]["free_slots_per_line_display_lines_display_on_AD"],
            "design_exact_states": sum(1 for s in st if s.get("design_mismatch") == 0),
            "states": len(st),
            "fits": [{k: s.get(k) for k in ("x", "d", "con1", "design_mismatch", "F_bytes", "aligned_model",
                                            "g", "valid_cols", "mismatch", "outside_cols_pens")} for s in st],
        }
        g = [s["g"] + s["d"] for s in st if "g" in s]
        summary[nm]["g_plus_d"] = sorted(set(g))
        summary[nm]["F"] = sorted({s["F_bytes"] for s in st if "F_bytes" in s})
        summary[nm]["fit_mismatch_max"] = max((s["mismatch"] for s in st if "mismatch" in s), default=None)
        print(f"{nm:12s} slots/line {summary[nm]['slots_per_line']:6.2f} design-exact "
              f"{summary[nm]['design_exact_states']}/{len(st)} F {summary[nm]['F']} g+d {summary[nm]['g_plus_d']} "
              f"fit mismatch max {summary[nm]['fit_mismatch_max']}")
    (OUT / "explore.json").write_text(json.dumps(summary, indent=1) + "\n")
    return 0


# ============================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="pf-mode display test (measurement 1 with pf.s); --spike: step 1's spike")
    r.add_argument("--spike", action="store_true")
    r.add_argument("--max-frames", type=int, default=12000)
    r.add_argument("--build-only", action="store_true")
    r.add_argument("--out")
    r.add_argument("--define", action="append", help="payload assembler symbol NAME=VALUE (e.g. PF_SHADOW=2)")
    s = sub.add_parser("scenes", help="M1's bgtest snapshots and real-VRAM sweeps at 8 planes through pf.s")
    s.add_argument("--max-frames", type=int, default=6000)
    s.add_argument("--build-only", action="store_true")
    s.add_argument("--out")
    s.add_argument("--define", action="append", help="payload assembler symbol NAME=VALUE")
    g = sub.add_parser("game", help="lockstep and the playfield pen check in the game (synthetic tiles)")
    g.add_argument("--scenario", default="m1_stage1", choices=("m1_stage1", "m1_attract", "m1_demo"))
    g.add_argument("--step", type=int, default=5, help="check a frame every STEP vblank bodies")
    g.add_argument("--until", type=int, help="last vbl (default: the last MAME reference dump)")
    g.add_argument("--frames", type=int, default=20000)
    g.add_argument("--define", action="append", help="m2.py --define NAME=VALUE")
    g.add_argument("--out")
    b = sub.add_parser("bench", help="microbenchmarks: cell composition, header, shown-bit margin")
    b.add_argument("--out")
    b.add_argument("--define", action="append", help="payload symbol NAME=VALUE (PFTB_BIT=11: RBF as the shown bit)")
    x = sub.add_parser("explore", help="register variants and the raw fetch-model fit (spike mode)")
    x.add_argument("--jobs", type=int, default=4)
    x.add_argument("--only", nargs="*")
    sub.add_parser("selftest", help="planted faults in the expectation and in the payload")
    p = sub.add_parser("plant", help="(internal) one planted-fault payload run")
    p.add_argument("which", type=int, choices=(1, 2, 3))
    v = sub.add_parser("variant", help="(internal) run one explore variant")
    v.add_argument("name", choices=list(VARIANTS))
    a = ap.parse_args()
    return {"run": cmd_run, "scenes": cmd_scenes, "bench": cmd_bench, "explore": cmd_explore, "game": cmd_game,
            "variant": cmd_variant, "selftest": cmd_selftest, "plant": cmd_plant}[a.cmd](a)


def _dt(b0: int, b1: int) -> int:
    (l0, h0), (l1, h1) = beam(b0), beam(b1)
    return ((l1 - l0) % FRAME_LINES) * LINE_CC + (h1 - h0)


def cmd_bench(a) -> int:
    """Microbenchmarks (pftest.s PFT_BENCH = 1): cell composition, the cell cache, the display
    header with and without M3-style palette loads, and the shown-buffer bit's landing time and
    margin. Emulated (PUAE A1200, 68EC020, chip RAM only), interrupts off unless stated."""
    out = Path(a.out) if a.out else T1 / "bench"
    w = syn_world()
    st = [PSt(bgx=0, bgy=504, fgx=0, fgy=504, case="bench")]
    data = pf_make_data(0, st, w["store"], w["combof"], w["combob"])
    defs = _defs(a)
    adf = pf_build(out, data, {"PFT_BENCH": 1, **defs})
    import emu
    out_fd = emu._quiet_fds(out / "core.log")
    say = lambda msg: os.write(out_fd, (msg + "\n").encode())
    e = emu.Emu("a1200", [adf], {"puae_floppy_speed": "0"})
    ram = b""
    for f in range(3000):
        e.run(1)
        ram = e.chip_ram()
        if ram[STATUS:STATUS + 4] == b"PFT3" and struct.unpack_from(">I", ram, STATUS + 8)[0] == 3:
            break
    if struct.unpack_from(">I", ram, STATUS + 8)[0] != 3:
        say("bench did not complete")
        emu._flush_c_stdio()
        os._exit(1)
    L = lambda off: struct.unpack_from(">I", ram, STATUS + off)[0]
    pair = lambda off: _dt(L(off), L(off + 4))
    N = 16
    cal = pair(0x100)
    r = {"emulated": "PUAE A1200 68EC020 14 MHz, chip RAM only, 8-plane FMODE 3 display on", "n": N,
         "calibration_cck": cal}
    per = lambda off, n=N: round((pair(off) - cal * n / N) / n, 1)
    r["compose_merge_only_cck_per_cell"] = per(0x108)
    r["compose_merge_only_cck_per_cell_abcd_blit_running"] = per(0x110)
    r["abcd_blit_still_busy_1"] = bool(L(0x118) & 0x4000)
    r["getcell_miss_cck_per_cell"] = per(0x120, 8)
    r["getcell_hit_cck_per_cell"] = per(0x128, 8)
    r["getcell_miss_cck_per_cell_abcd_blit_running"] = per(0x130, 8)
    r["getcell_hit_cck_per_cell_abcd_blit_running"] = per(0x138, 8)
    r["abcd_blit_still_busy_2"] = bool(L(0x140) & 0x4000)
    r["getcell_miss_fg_y_offset_cck_per_cell"] = per(0x148, 8)
    r["test_gfx_decode_xy_flip_cck_per_tile"] = per(0x150)
    r["test_gfx_decode_no_flip_cck_per_tile"] = per(0x158)
    r["getcell_miss_minus_two_test_decodes"] = round(r["getcell_miss_cck_per_cell"]
                                                     - 2 * r["test_gfx_decode_no_flip_cck_per_tile"], 1)
    names = ["v0 INTREQ first (step 1)", "v1 DMACON, INTREQ, header (design)",
             "v2 v1 + M3-style palette loads (265 moves)", "v3 v1 with SOFT as the shown bit"]
    lists = []
    for v in range(4):
        base = 0x200 + 0x80 * v
        land = [beam(L(base + 8 * i)) for i in range(8)]
        hend = [beam(L(base + 8 * i + 4)) for i in range(8)]
        cck = [l * LINE_CC + h for l, h in hend]
        lists.append({"variant": names[v], "list_bytes": L(0x400 + 4 * v),
                      "shown_bit_seen_changed_at": sorted(set(land)),
                      "header_end_seen_at_cck_after_line0": [min(cck), max(cck)],
                      "header_end_lines": round(max(cck) / LINE_CC, 2)})
    r["display_lists"] = lists
    r["palette_load_copper_cck"] = (lists[2]["header_end_seen_at_cck_after_line0"][1]
                                    - lists[1]["header_end_seen_at_cck_after_line0"][1])
    r["palette_load_lines"] = round(r["palette_load_copper_cck"] / LINE_CC, 2)
    runs = {0: "v1 + CPU in STOP", 1: "v1 + CPU busy in chip RAM", 2: "v2 + CPU in STOP", 3: "v2 + CPU busy"}
    bitn = int(str(defs.get("PFTB_BIT", C().API["R_SHOWN_BIT"])), 0)
    bit = 1 << bitn
    r["shown_bit"] = (f"INTREQ bit {bitn} (" + ("R_SHOWN_BIT" if "PFTB_BIT" not in defs else "PFTB_BIT")
                      + "; v3: SOFT, bit 2)")
    hl = []
    kmax = 15
    for i in range(4 * 32 + (kmax + 1) * 2 * 16):
        bm, ir, run = struct.unpack_from(">IHH", ram, PF_VLOG + 8 * i)
        hl.append((run, beam(bm), ir))
    land1 = min(h for l, h in lists[1]["shown_bit_seen_changed_at"] if l == 0)
    land2 = min(h for l, h in lists[2]["shown_bit_seen_changed_at"] if l == 0)
    margin = []
    for run in range(4):
        rows = [(b, ir) for rr, b, ir in hl if rr == run]
        hp = [b[1] for b, _ in rows if b[0] == 0]
        stale = sum(1 for _, ir in rows if ir & bit)
        land = land1 if run < 2 else land2
        margin.append({"run": runs[run], "frames": len(rows), "stale_reads": stale,
                       "handler_first_read_hpos_line0": [min(hp), int(np.median(hp)), max(hp)] if hp else None,
                       "landing_hpos": land,
                       "margin_cck_min": (min(hp) - land) if hp else None})
    r["shown_bit_margin"] = margin
    # delay sweep: k copper no-op moves (4 CCK each) delay MOVE INTREQ of list v1; the first k
    # with a stale read in the handler's very first instruction bounds the margin
    sweep = []
    for k in range(kmax + 1):
        row = {"k": k, "delay_cck": 4 * k}
        for m, name in ((0, "stop"), (1, "busy")):
            rows = [(b, ir) for rr, b, ir in hl if rr == 16 + 2 * k + m]
            row[f"{name}_frames"] = len(rows)
            row[f"{name}_stale"] = sum(1 for _, ir in rows if ir & bit)
            hp = [b[1] for b, _ in rows if b[0] == 0]
            row[f"{name}_read_hpos"] = [min(hp), max(hp)] if hp else None
        sweep.append(row)
    r["delay_sweep"] = sweep
    for name in ("stop", "busy"):
        first = next((x["k"] for x in sweep if x[f"{name}_stale"]), None)
        clean = all(x[f"{name}_frames"] == 16 for x in sweep)
        if first is None:
            mc = f">= {4 * kmax} (no stale read up to k = {kmax})"
        elif first == 0:
            mc = "none: stale reads with the unchanged list v1"
        else:
            mc = f">= {4 * (first - 1)} and < {4 * first}"
        r[f"margin_moves_{name}"] = {"first_k_with_stale_read": first, "all_runs_complete": clean,
                                     "margin_cck": mc}
    (out / "bench.json").write_text(json.dumps(r, indent=1) + "\n")
    say(json.dumps(r, indent=1))
    emu._flush_c_stdio()
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
