#!/usr/bin/env python3
"""M2 T3: build, run and check the standalone sprite-renderer test (src/test/sprtest.s).

  tools/.venv/bin/python tools/amiga/sprtest.py run CASE [CASE ...] [--bench] [--out DIR]
                                                [--max-frames N] [--keep-going] [--prefetch]
                                                [--define NAME=VAL ...]
  tools/.venv/bin/python tools/amiga/sprtest.py accept      (every acceptance case, one run each)
  tools/.venv/bin/python tools/amiga/sprtest.py bench       (decode microbenchmark only)
  tools/.venv/bin/python tools/amiga/sprtest.py selftest    (planted faults in the checks)
  tools/.venv/bin/python tools/amiga/sprtest.py list        (the cases)

CASE is a synthetic sweep (see `list`) or a captured workload segment
`wl:NAME:START:END[:STEP]`, NAME one of m1_stage1, m1_demo, m1_attract, full2, p2, i.e.
build/m2s1/data/NAME/workload.npz (MAME captures, ROM-derived, build/ only). Several cases are
concatenated into one replay. Everything is emulated (PUAE A1200, tools/amiga/emu.py, headless).

A run:
  1. Builds the snapshot sequence: per snapshot the world scroll and the sprite-buffer entries
     (VERTB snapshots) or the sprite buffer plus the game's record list, end pointer, list flag
     and high-water pointer (tick-end snapshots). The expected sprite RAM of a tick-end snapshot
     is the next body's upload as the game does it (records at entry 50.., tile words of the
     retired entries cleared up to the high water), confirmed against MAME dumps (docs/
     spr-renderer.md 2).
  2. Builds the tile store for the tiles used (ZX0 per tile, tools/bin/zx0, cached in
     build/m2/t3/zx0cache), the blank-tile flags, the data blob and the payload; writes the ADF.
  3. Boots it. In every emulated frame the top-border stripe names the snapshot shown; the
     320x240 window is compared pen by pen ($RGF debug palette: bank, pen) with the expected
     picture: the synthetic clean background of the payload, then every visible piece in
     sprite-RAM order.
  4. Compares each render's plan with m2_cachesim.RenderSim (planner "minimal", HUD strips
     hudstrip32, 2 buffers, the payload's cache sizes read from the listing: TC_N tile entries,
     a ring of OC_CAP units) run on the same snapshots: the drawn and combined-restore (iso)
     objects, the restore raster, tile and composed-cache accesses and misses. Two references:
     the model as is, and the model with the renderer's blit rectangle for objects clipped at
     the left window edge (the only intended difference, docs/spr-renderer.md 4.4).
  5. Writes DIR/results.json (default build/m2/t3/run_<cases>/) with per-render timings
     (CCK, emulated): snapshot, group, plan, cache, decode, CPU compose, emit groups 2-3,
     emit group 5 (direct mode: these include the blits).
Exit status 0 = every frame pen-exact and every plan equal to the adjusted reference.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "amiga"))
sys.path.insert(0, str(ROOT / "tools" / "analysis"))
sys.path.insert(0, str(ROOT / "tools" / "build"))

import m2map  # noqa: E402
import stores  # noqa: E402  (the block form of a tile, the format version)

PY = ROOT / "tools" / ".venv" / "bin" / "python"
VASM = ROOT / "tools" / "bin" / "vasmm68k_mot"
ZX0 = ROOT / "tools" / "bin" / "zx0"
SRC = ROOT / "src" / "test" / "sprtest.s"
OUT = ROOT / "build" / "m2" / "t3"
ZCACHE = OUT / "zx0cache"
MAP = m2map.symbols()

TD = 0x110000
WIN_W, WIN_H = 320, 240
FRAME_W, FRAME_H = 360, 287
WIN_OFF = (20, 26)
N_SPR = 24576
PAT_K = 0x9E3779B1
BV_Y = 4
HUD_LO, HUD_HI = 550, 867
TLOG = MAP["WRAM"] + 0x4000
TLOG_N = 300
TLOG_SIZE = 160
BENCH = MAP["S3"]
BENCH_RES = BENCH + 0xC000
STATUS = MAP["STATUS"]
SPRBUF = MAP["SPRBUF"]

_GFX = None


def gfx():
    global _GFX
    if _GFX is None:
        from video_gfx import load_gfx
        spr, bg = load_gfx()
        _GFX = (spr, bg, (spr != 0).reshape(len(spr), -1).sum(1), (bg != 0).reshape(len(bg), -1).sum(1))
    return _GFX


# =============================================================================== store
def block_bytes(pens: np.ndarray) -> bytes:
    """The 128 bytes a store block unpacks to (stores.py, format version 2)."""
    return stores.block_bytes(pens.reshape(16, 16))


def zx0(data: bytes) -> bytes:
    key = hashlib.sha1(data).hexdigest()
    f = ZCACHE / f"{key[:2]}" / f"{key}.zx0"
    if f.exists():
        return f.read_bytes()
    f.parent.mkdir(parents=True, exist_ok=True)
    src = f.with_suffix(f".{os.getpid()}.raw")
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    src.write_bytes(data)
    subprocess.run([str(ZX0), "-f", str(src), str(tmp)], check=True, stdout=subprocess.DEVNULL)
    src.unlink()
    os.replace(tmp, f)
    return f.read_bytes()


def build_store(spr_tiles: list[int], tile_tiles: list[int], base: int) -> bytes:
    """Store directory (m2api.i SD_*) at `base`: page tables, pages, block tables, blocks."""
    spr, bg, _, _ = gfx()
    out = bytearray(32)

    def here():
        return base + len(out)

    def align(n=4):
        while len(out) % n:
            out.append(0)

    sets = []
    for tiles, src, npages in ((spr_tiles, spr, (N_SPR + 63) // 64), (tile_tiles, bg, (len(bg) + 63) // 64)):
        tiles = sorted(set(tiles))
        align()
        ptab = here()
        out += bytes(4 * npages)
        pages = {}
        for t in tiles:
            pages.setdefault(t >> 6, []).append(t)
        page_addr = {}
        for pg in sorted(pages):
            align(2)
            page_addr[pg] = here()
            out += b"\xff\xff" * 64
        align()
        btab = here()
        out += bytes(4 * len(tiles))
        blocks = []
        for i, t in enumerate(tiles):
            align(2)
            blocks.append(here())
            out += zx0(block_bytes(src[t]))
            off = page_addr[t >> 6] - base + 2 * (t & 63)
            out[off:off + 2] = struct.pack(">H", i)
        for pg, a in page_addr.items():
            struct.pack_into(">I", out, ptab - base + 4 * pg, a)
        for i, a in enumerate(blocks):
            struct.pack_into(">I", out, btab - base + 4 * i, a)
        sets.append((ptab, btab, npages))
    align()
    (sp, sb, sn), (tp, tb, tn) = sets
    struct.pack_into(">4sHHIIIIIHH", out, 0, stores.SD_MAGIC, stores.SD_VERSION, 0, sp, sb, tp, tb, MAP["BLANK"], sn, tn)
    return bytes(out)


def blank_bits() -> bytes:
    _, _, npix, _ = gfx()
    b = bytearray(MAP["BLANK_SIZE"])
    for t in np.nonzero(npix == 0)[0].tolist():
        b[t >> 3] |= 1 << (t & 7)
    return bytes(b)


# =============================================================================== snapshots
class Snap:
    """One snapshot: the sprite buffer the payload holds before spr_snap (`ram`, 1024 entries of
    (X, attr, hi, lo, Y)), the world scroll, and for tick-end snapshots the records, list flag
    and high-water entry. `eff` = the sprite RAM MAME would show (the upload applied)."""
    __slots__ = ("wx", "src", "ram", "recs", "flag", "hw", "hib", "eff", "case")

    def __init__(self, wx, ram, src=1, recs=None, flag=0, hw=50, hib=0, case=""):
        self.wx, self.ram, self.src, self.recs, self.flag, self.hw, self.hib, self.case = \
            wx, ram, src, recs or [], flag, hw, hib, case
        self.eff = upload(ram, self.recs, hw) if (src == 0 and flag) else ram


def upload(ram, recs, hw):
    """The game's vblank upload (docs/spr-renderer.md 2): records to entries 50.., then the tile
    words of entries 50 + n .. hw (inclusive) cleared when hw > 50 + n."""
    r = list(ram)
    for k, rec in enumerate(recs):
        if 50 + k < 1024:
            r[50 + k] = tuple(rec)
    e = 50 + len(recs)
    if hw > e:
        for j in range(e, min(hw, 1023) + 1):
            X, a, _, _, Y = r[j]
            r[j] = (X, a, 0, 0, Y)
    return r


ZERO = (0, 0, 0, 0, 0)


def entry_of(x, y_win, tile, flip, pal):
    """Sprite-RAM fields of a piece at window x, window line y_win."""
    X = x + 28
    Y = y_win + 8 + 16
    attr = (0x80 if flip else 0) | (0x20 if X & 0x100 else 0) | (0x10 if Y & 0x100 else 0) | (pal & 15)
    return (X & 255, attr, (tile >> 8) & 255, tile & 255, Y & 255)


def pieces_of(ram):
    """Visible pieces of a sprite RAM, in order: (x, y_win, code, attr(flip<<7|pal), entry)."""
    _, _, npix, _ = gfx()
    out = []
    for e, (X, a, hi, lo, Y) in enumerate(ram):
        X, a, hi, lo, Y = X & 255, a & 255, hi & 255, lo & 255, Y & 255
        if not (X or a or hi or lo or Y):
            continue
        x = X + ((a >> 5) & 1) * 256 - 28
        y = Y + ((a >> 4) & 1) * 256 - 16 - 8
        code = ((hi << 8) | lo) % N_SPR
        if x > -16 and x < WIN_W and y > -16 and y < WIN_H and npix[code] > 0:
            out.append((x, y, code, (a & 0x80) | (a & 15), e))
    return out


def opaque_tiles(n, seed=1, lo=0, hi=N_SPR):
    _, _, npix, _ = gfx()
    rng = np.random.default_rng(seed)
    cand = np.nonzero(npix[lo:hi] > 20)[0] + lo
    return [int(t) for t in rng.choice(cand, n, replace=False)]


def char(ram, e0, x, y, w, h, tiles, pal, flip=False):
    """A w x h grid object at window (x, y) into entries e0.. (row-major); returns next entry."""
    k = 0
    for r in range(h):
        for c in range(w):
            ram[e0 + k] = entry_of(x + 16 * c, y + 16 * r, tiles[k % len(tiles)], flip, pal)
            k += 1
    return e0 + k


def hud(ram, e0, x, y, n, tiles, pal, step=8):
    for k in range(n):
        ram[e0 + k] = entry_of(x + step * k, y, tiles[k % len(tiles)], False, pal)
    return e0 + n


def case_shifts():
    """An object at every sub-word shift, both flips, moving 1 px per snapshot; a second one
    crossing the left and right window edges; one crossing the top and bottom edges."""
    T = opaque_tiles(40, 11)
    out = []
    wx = 3000
    for i in range(40):
        ram = [ZERO] * 1024
        e = char(ram, 50, 40 + i, 60, 3, 2, T[:6], 3, flip=False)
        e = char(ram, e, 100 + i, 120, 2, 3, T[6:12], 5, flip=True)
        e = char(ram, e, -40 + 2 * i, 20, 4, 2, T[12:20], 7)          # left edge
        e = char(ram, e, 300 - 2 * i + 30, 150, 3, 2, T[20:26], 9, flip=True)   # right edge
        char(ram, e, 160 + (i % 16), -30 + 3 * i if i < 20 else 200 + (i - 20) * 3, 2, 2, T[26:30], 11)
        out.append(Snap(wx, ram, case="shifts"))
    return out


def case_scroll():
    """The window scrolls right and left by 1-70 px steps over static world objects; HUD strips
    (entries 550+, 8-px offsets, overlapping) change content now and then."""
    T = opaque_tiles(64, 22)
    steps = [1, 2, 3, 7, 16, 16, 33, 1, 0, 0, 5, 64, 70, 2, -1, -2, -16, -33, -7, -64, -3, 0, 9, 15, 17, 1]
    out = []
    wx = 5000
    for i, st in enumerate(steps * 2):
        wx += st
        ram = [ZERO] * 1024
        e = 50
        for k in range(6):                      # static world objects (world coordinates)
            e = char(ram, e, 5040 + 70 * k - wx, 40 + 25 * (k % 3), 2, 3, T[k * 6:k * 6 + 6], k + 1)
        e = char(ram, e, 120 + (i % 5), 150, 3, 3, T[36:45], 12)    # a "player" (screen-relative)
        digits = T[45:55]
        h = hud(ram, 550, 16, 0, 8, [digits[(i // 3 + k) % 10] for k in range(8)], 14)
        h = hud(ram, h, 200, 0, 6, digits[:6], 13)
        h = hud(ram, h, 24, 210, 5, digits[3:8], 15, step=16)
        out.append(Snap(wx, ram, case="scroll"))
    return out


def case_overlap():
    """Overlapping objects and clusters of different palettes; two overlapping objects swap
    their sprite order; an object appears, vanishes, reappears (cache keep/pin)."""
    T = opaque_tiles(48, 33)
    out = []
    wx = 777
    for i in range(36):
        ram = [ZERO] * 1024
        a = (60 + i, 80, 3, 3, T[:9], 2)
        b = (80, 90 + (i % 4), 3, 2, T[9:15], 4)
        order = (a, b) if (i // 6) % 2 == 0 else (b, a)
        e = 50
        for (x, y, w, h, t, p) in order:
            e = char(ram, e, x, y, w, h, t, p)
        e = char(ram, e, 200, 50, 2, 2, T[15:19], 6)
        e = char(ram, e, 208, 58, 2, 2, T[19:23], 8)      # off the first one's grid: separate
        if i % 5 != 2:
            e = char(ram, e, 150, 150, 4, 3, T[23:35], 10, flip=bool(i % 2))
        for k in range(5):                                  # a cluster of small single pieces
            ram[300 + k] = entry_of(30 + 9 * k, 170 + 5 * k, T[35 + k], k % 2 == 0, 1 + k)
        out.append(Snap(wx, ram, case="overlap"))
    return out


def case_edgecases():
    """Masking and skipping: high bytes set in every field, zero entries, parked entries,
    blank tiles, tile numbers above 24,575 (wrap), Y and X most-significant bits, a list of
    more than OBJ_MAX (128) objects (the renderer's REST fallback)."""
    T = opaque_tiles(260, 44)
    _, _, npix, _ = gfx()
    blank = [int(t) for t in np.nonzero(npix == 0)[0][:8]]
    out = []
    for i in range(14):
        ram = [ZERO] * 1024
        e = char(ram, 50, 20, 30, 3, 2, T[:6], 3)
        ram[60] = entry_of(100, 100, blank[0], False, 5)         # blank tile: skipped
        ram[61] = (40, 0x10, 0, 5, 250)                           # parked (Y msb, y >= 248)
        X, a, hi, lo, Y = entry_of(140, 60, T[7], True, 6)
        t = T[7] + N_SPR                                          # wraps to T[7]
        ram[62] = (X, a, (t >> 8) & 255, t & 255, Y)
        ram[63] = entry_of(-15, 225, T[8], False, 7)              # 1 px visible at the corner
        ram[64] = entry_of(319, -15, T[9], True, 8)
        if i >= 7:                                                # 200+ single-piece objects
            for k in range(210):
                ram[350 + k] = entry_of(8 * (k % 40), 8 + 5 * (k // 40) + i, T[10 + k % 240], k % 2 == 1,
                                        (k * 7) % 16)
        out.append(Snap(900 + 3 * i, ram, hib=0x5f if i % 2 else 0x03, case="edge"))
    return out


def case_tickend():
    """Tick-end snapshots: record lists of changing length (the upload's clearing of retired
    tile words up to the high water), the list flag clear (kept list), fixed entries 0-49 and
    the HUD written directly."""
    T = opaque_tiles(80, 55)
    out = []
    state = [ZERO] * 1024
    hw = 50
    for i in range(30):
        n = [12, 20, 20, 8, 30, 3, 0, 15][i % 8]
        recs = []
        for k in range(n):
            recs.append(entry_of(10 + 14 * (k % 20) + i, 30 + 40 * (k // 20) + (k % 3) * 9, T[k], k % 3 == 0,
                                 (k + i) % 16))
        ram = list(state)
        ram[3] = entry_of(250, 180, T[70 + i % 5], False, 2)      # fixed entries, written directly
        ram[600] = entry_of(20 + i, 4, T[75], False, 9)
        flag = 0 if i % 7 == 3 else 1
        s = Snap(1234 + i, ram, src=0, recs=recs, flag=flag, hw=hw, case="tickend")
        out.append(s)
        state = s.eff                                             # the body uploaded
        if flag:
            hw = 50 + n
    return out


def case_cache():
    """Many distinct composed objects (the composed ring wraps, pins and keeps) and more than
    1,024 distinct tiles over the run (tile LRU eviction)."""
    T = opaque_tiles(2400, 66)
    out = []
    for i in range(60):
        ram = [ZERO] * 1024
        e = 50
        for k in range(10):
            base = (i * 37 + k * 11) % (len(T) - 32)
            e = char(ram, e, 10 + 30 * k, 20 + 20 * (k % 4) + (i % 3), 3 + k % 2, 4, T[base:base + 16], k)
        out.append(Snap(4000, ram, case="cache"))
    return out


def case_big():
    """Big renders: more visible pieces than tile entries (about 950 single pieces of up to 880
    distinct tiles in entries 59-1023, so also more than OBJ_MAX objects: the REST object), with
    a moving grid object and a HUD strip, between ordinary snapshots. The renderer empties the
    composed ring and uses its units as extra tile entries (docs/spr-renderer.md 5.1)."""
    T = opaque_tiles(900, 88)
    out = []
    for i in range(12):
        ram = [ZERO] * 1024
        char(ram, 50, 40 + 2 * i, 60, 3, 3, T[:9], 3)               # entries 50-58, moving
        hud(ram, 560, 20, 4, 6, T[9:15], 14)                         # entries 560-565
        if 3 <= i < 9:                                              # the big snapshots
            for k, e in enumerate(x for x in range(59, 1024) if not 560 <= x < 566):
                ram[e] = entry_of((k * 23 + 7 * i) % 330 - 10, (k * 37) % 250 - 8, T[(k + i) % 880 + 20],
                                  k % 3 == 0, k % 16)
        out.append(Snap(3000 + 8 * i, ram, case="big"))
    return out


def case_collide():
    """Objects whose identity hashes collide (the verifier's construction): grid pairs of tiles
    (1, 932) and (3, 930) side by side, masked HUD strips (1790, 3175) and (1792, 3111) at an
    8-px offset; at the same position and palette (the old/new match must reject them) and
    elsewhere (the composed-cache lookup must reject them); and the same set of pieces in
    another order (a grid object: the set compare must accept it)."""
    A, B, A2 = [(0, 1), (16, 932)], [(0, 3), (16, 930)], [(16, 932), (0, 1)]
    M1, M2 = [(0, 1790), (8, 3175)], [(0, 1792), (8, 3111)]
    T = opaque_tiles(12, 99)
    plan = ([("A", 100), ("M1", 0)] * 4 + [("B", 100), ("M2", 0)] * 4 + [("B", 140), ("M2", 0)] * 4
            + [("A", 140), ("M1", 0)] * 4 + [("A2", 100), ("M1", 0)] * 4 + [("A", 100), ("M2", 0)] * 4
            + [("B", 100), ("M1", 0)] * 4)
    out = []
    for i in range(0, len(plan), 2):
        (g, x), (m, _) = plan[i], plan[i + 1]
        ram = [ZERO] * 1024
        e = 50
        for dx, t in {"A": A, "B": B, "A2": A2}[g]:
            ram[e] = entry_of(x + dx, 60, t, False, 5)
            e += 1
        char(ram, e, 200, 120, 2, 2, T[:4], 7)                    # an unrelated static object
        h = 560
        for dx, t in {"M1": M1, "M2": M2}[m]:
            ram[h] = entry_of(40 + dx, 4, t, False, 14)
            h += 1
        out.append(Snap(4000, ram, case="collide"))
    return out


def case_order():
    """Static overlapping objects whose sprite order flips every 6 snapshots (the order-change
    rule: the one now on top must be redrawn although nothing moved), a third static object over
    the second (propagation), and a single piece under them that vanishes now and then."""
    T = opaque_tiles(40, 77)
    out = []
    for i in range(30):
        ram = [ZERO] * 1024
        a = (60, 80, 3, 3, T[:9], 2)
        b = (84, 92, 3, 2, T[9:15], 4)
        e = 50
        for (x, y, w, h, t, p) in ((a, b) if (i // 6) % 2 == 0 else (b, a)):
            e = char(ram, e, x, y, w, h, t, p)
        char(ram, e, 120, 100, 2, 2, T[15:19], 6)
        if i % 7 != 3:
            ram[300] = entry_of(70, 70, T[20], False, 9)
        out.append(Snap(2500, ram, case="order"))
    return out


SYNTH = {"shifts": case_shifts, "scroll": case_scroll, "overlap": case_overlap, "edge": case_edgecases,
         "tickend": case_tickend, "cache": case_cache, "collide": case_collide, "order": case_order,
         "big": case_big}


def case_workload(spec: str):
    _, name, a, b, *rest = spec.split(":")
    step = int(rest[0]) if rest else 1
    from m2_workload import Workload
    W = Workload(ROOT / "build" / "m2s1" / "data" / name / "workload.npz")
    out = []
    for i in range(int(a), min(int(b), W.n), step):
        ram = [ZERO] * 1024
        p0, n = int(W.p_off[i]), int(W.np[i])
        for q in range(p0, p0 + n):
            a_ = int(W.pc_attr[q])
            ram[int(W.pc_ent[q])] = entry_of(int(W.pc_x[q]), int(W.pc_y[q]), int(W.pc_code[q]), a_ >> 7, a_ & 15)
        out.append(Snap(int(W.wx[i]), ram, case=spec))
    return out


def make_snaps(cases: list[str]) -> list[Snap]:
    out = []
    for c in cases:
        out += SYNTH[c]() if c in SYNTH else case_workload(c)
    return out


# =============================================================================== payload
def make_blob(snaps: list[Snap], bench: bool, bench_tiles: list[int]) -> tuple[bytes, dict]:
    wxs = [s.wx for s in snaps]
    orgx = (min(wxs) & -16) - 1024
    assert max(wxs) - orgx < 32000
    spr_tiles = set(bench_tiles)
    for s in snaps:
        for (_, _, code, _, _) in pieces_of(s.eff):
            spr_tiles.add(code)
    store = build_store(sorted(spr_tiles), [1, 2, 3, 5, 8, 13, 21, 34], MAP["STORE_DIR"])
    assert len(store) <= MAP["S1_SIZE"], f"store {len(store)} bytes > S1"
    blank = blank_bits()
    stream = bytearray()
    prev = [ZERO] * 1024
    prevhib = 0
    for s in snaps:
        writes = [(e, v) for e, v in enumerate(s.ram) if v != prev[e] or (s.hib != prevhib and v != ZERO)]
        stream += struct.pack(">iHHHHHH", s.wx, len(writes), len(s.recs), s.src, s.flag, s.hw, 0)
        for e, v in writes:
            stream += struct.pack(">H6B", e, *v, s.hib)
        for r in s.recs:
            stream += bytes(r)
        if len(stream) & 1:
            stream.append(0)
        prev, prevhib = list(s.ram), s.hib
    hdr = 64
    bl = struct.pack(">HH", 0, 0)
    off_stream = hdr
    off_bench = off_stream + len(stream)
    benchlist = struct.pack(f">{len(bench_tiles)}H", *bench_tiles)
    off_store = (off_bench + len(benchlist) + 3) & -4
    off_blank = (off_store + len(store) + 3) & -4
    head = struct.pack(">4sIIIIIiHHIHHI", b"SPTD", len(snaps), off_stream, off_store, len(store), off_blank,
                       orgx, BV_Y, 1 if bench else 0, off_bench, len(bench_tiles), 8, 0)
    blob = bytearray(head.ljust(hdr, b"\0")) + stream + benchlist
    blob = blob.ljust(off_store, b"\0") + store
    blob = blob.ljust(off_blank, b"\0") + blank
    assert TD + off_bench + len(benchlist) <= MAP["BMA"], "stream does not fit below bitmap A"
    assert len(snaps) <= TLOG_N, "more snapshots than log records"
    return bytes(blob), {"orgx": orgx, "store_bytes": len(store), "stream_bytes": len(stream),
                         "tiles": len(spr_tiles), "snapshots": len(snaps)}


def git_boot(out: Path) -> Path:
    r = subprocess.run(["git", "-C", str(ROOT), "show", "HEAD:src/boot/boot.s"], capture_output=True, check=True)
    src = out / "boot_head.s"
    src.write_bytes(r.stdout)
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-o", str(out / "boot.bin"), str(src)], check=True)
    return out / "boot.bin"


def listing_symbols(lst: Path, names=("TC_N", "OC_CAP", "OC_BASE", "TC_BASE", "SPR_DATA", "SPR_DATA_USED",
                                        "SPR_DATA_SIZE", "OBJ_MAX", "SPR_L1")) -> dict:
    """Values of spr.s's layout equates from a vasm listing (its symbol table)."""
    import re
    out = {}
    for ln in lst.read_text(errors="replace").splitlines():
        m = re.match(r"^(\w+)\s+E:([0-9A-F]{8})$", ln.strip())
        if m and m.group(1) in names:
            out[m.group(1)] = int(m.group(2), 16)
    missing = [n for n in names if n not in out]
    if missing:
        raise SystemExit(f"{lst}: symbols {missing} not in the listing")
    return out


def build(out: Path, blob: bytes, defs: dict | None = None) -> Path:  # noqa: C901
    out.mkdir(parents=True, exist_ok=True)
    m2map.write(m2map.GEN_DIR)
    dl = [f"-D{k}={v}" for k, v in (defs or {}).items()]
    subprocess.run([str(VASM), "-Fbin", "-m68020", "-quiet", *dl, "-I", str(m2map.GEN_DIR), "-I",
                    str(ROOT / "src" / "hal"), "-I", str(ROOT), "-L", str(out / "sprtest.lst"), "-o",
                    str(out / "code.bin"), str(SRC)], check=True, cwd=ROOT)
    code = (out / "code.bin").read_bytes()
    load = MAP["LOADADDR"]
    assert load + len(code) <= TD
    payload = code.ljust(TD - load, b"\0") + blob
    (out / "sprtest.bin").write_bytes(payload)
    boot = git_boot(out)
    subprocess.run([str(PY), str(ROOT / "tools/amiga/adf.py"), "build", "--boot", str(boot), "--payload",
                    str(out / "sprtest.bin"), "--out", str(out / "sprtest.adf")], check=True,
                   stdout=subprocess.DEVNULL)
    return out / "sprtest.adf"


# =============================================================================== pictures
def pattern_word(off: np.ndarray) -> np.ndarray:
    h = (np.asarray(off, dtype=np.int64) >> 1) & 0xFFFFFFFF
    return ((h * PAT_K) & 0xFFFFFFFF) >> 16


def background(wx: int, orgx: int) -> np.ndarray:
    xs = wx - orgx + np.arange(WIN_W, dtype=np.int64)
    w = xs >> 4
    bit = 15 - (xs & 15)
    lines = BV_Y + np.arange(WIN_H, dtype=np.int64)
    pen = np.zeros((WIN_H, WIN_W), dtype=np.int64)
    for p in range(8):
        off = 384 * lines[:, None] + 48 * p + 2 * w[None, :]
        pen |= ((pattern_word(off) >> bit[None, :]) & 1) << p
    return pen.astype(np.int16)


def expected(s: Snap, orgx: int) -> np.ndarray:
    spr = gfx()[0]
    img = background(s.wx, orgx)
    for (x, y, code, a, e) in pieces_of(s.eff):
        t = spr[code][:, ::-1] if a & 0x80 else spr[code]
        xa, ya, xb, yb = max(x, 0), max(y, 0), min(x + 16, WIN_W), min(y + 16, WIN_H)
        if xa >= xb or ya >= yb:
            continue
        sub = t[ya - y:yb - y, xa - x:xb - x].astype(np.int16)
        dst = img[ya:yb, xa:xb]
        np.copyto(dst, sub + (a & 15) * 16, where=sub != 0)
    return img


def screen_pens(img: np.ndarray) -> np.ndarray:
    i = img[..., :3].astype(np.int16)
    r, g, b = i[..., 0], i[..., 1], i[..., 2]
    ok = (b == 255) & (r % 17 == 0) & (g % 17 == 0)
    return np.where(ok, (r // 17) * 16 + g // 17, -1).astype(np.int16)


def stripe(img: np.ndarray, row: int = 12) -> int | None:
    line = img[row, 30:300, :3].astype(np.int16)
    if (line != line[0]).any() or (line[0] % 17).any():
        return None
    r, g, b = (int(v) // 17 for v in line[0])
    return (r << 8) | (g << 4) | b


# =============================================================================== model reference
class SnapWorkload:
    """A Workload-like view of a snapshot sequence for m2_cachesim.RenderSim (static VRAM)."""

    def __init__(self, snaps: list[Snap]):
        from m2_workload import KIND_FIXED, KIND_HUD, KIND_LIST, KIND_OTHER, group_strips, signature
        P = {k: [] for k in ("pc_x", "pc_y", "pc_code", "pc_attr", "pc_ent")}
        O = {k: [] for k in ("ob_x", "ob_y", "ob_w", "ob_h", "ob_n", "ob_p", "ob_col", "ob_kind", "ob_sig",
                             "ob_wpx", "ob_hpx", "ob_masked")}
        no, npc = [], []
        for s in snaps:
            ps = pieces_of(s.eff)
            a0 = len(P["pc_x"])
            xs, ys, cs, at, es = ([p[k] for p in ps] for k in range(5))
            for k, v in zip(P, (xs, ys, cs, at, es)):
                P[k].extend(v)
            groups = group_strips(xs, ys, at, es, masked_h=32)
            for (g0, gn, gx0, gy0, wpx, hpx, masked) in groups:
                sl = slice(g0, g0 + gn)
                sig = signature(cs[sl], [q >> 7 for q in at[sl]], xs[sl], ys[sl], gx0, gy0, ordered=bool(masked))
                e0 = es[g0]
                kind = KIND_LIST if 50 <= e0 < 350 else KIND_HUD if 550 <= e0 <= 867 else KIND_FIXED if e0 < 50 else KIND_OTHER
                for k, v in zip(O, (gx0, gy0, (wpx + 15) >> 4, (hpx + 15) >> 4, gn, a0 + g0, at[g0] & 15, kind, sig,
                                    wpx, hpx, masked)):
                    O[k].append(v)
            no.append(len(groups))
            npc.append(len(ps))
        for k, v in P.items():
            setattr(self, k, np.array(v, dtype=np.int64))
        for k, v in O.items():
            setattr(self, k, np.array(v, dtype=np.uint64 if k == "ob_sig" else np.int64))
        self.n = len(snaps)
        self.no = np.array(no)
        self.np = np.array(npc)
        self.o_off = np.r_[0, np.cumsum(self.no)[:-1]].astype(np.int64)
        self.p_off = np.r_[0, np.cumsum(self.np)[:-1]].astype(np.int64)
        self.wx = np.array([s.wx for s in snaps], dtype=np.int64)
        self.bgy = np.full(self.n, 500)
        self.frame = np.arange(self.n)
        self.d6 = np.full(self.n, 0x10)
        self.d5 = np.full(self.n, 0x20)
        self.pl = np.ones(self.n)
        for k in ("ev_i", "ev_layer", "ev_ent", "ev_attr", "ev_code"):
            setattr(self, k, np.zeros(0, dtype=np.int64))
        self.ev_start = np.zeros(self.n + 1, dtype=np.int64)
        self.vram0_init = np.zeros(2048, dtype=np.int64)
        self.vram1_init = np.zeros(2048, dtype=np.int64)

    def objects(self, i):
        o = int(self.o_off[i])
        return range(o, o + int(self.no[i]))

    def events(self, i):
        return slice(0, 0)


def rol(v, n):
    v &= 0xFFFFFFFF
    return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF


def model_sim(W, geo: dict | None, sim_cls=None):
    """RenderSim (planner minimal, 2 buffers) with the payload's cache sizes: geo["TC_N"] tile
    entries and a ring of geo["OC_CAP"] units of 160 bytes (spr.s placement, docs/spr-renderer.md
    7); None = the model's defaults (1,024 tiles, 88 KB)."""
    import m2_cachesim as cs
    sim = (sim_cls or cs.RenderSim)(W, nbuf=2, costs=cs.Costs(planner="minimal"))
    sim.l1 = bool((geo or {}).get("SPR_L1", 0))    # spr.s's SPR_L1 (op2): clipped redraws of matched objects
    if geo:
        sim.tile = cs.LRU(geo["TC_N"])
        sim.comp = cs.Ring(geo["OC_CAP"] * cs.UNIT_BYTES)
    return sim


def model_plans(snaps: list[Snap], adjusted: bool, geo: dict | None = None) -> list[dict]:
    """RenderSim plans of the sequence: per render the checksums the payload logs."""
    import m2_cachesim as cs
    W = SnapWorkload(snaps)

    class Sim(cs.RenderSim):
        def _draw_words(self, r, bx_orig):
            if r[2] <= r[0]:
                return 0
            if adjusted and bx_orig < r[0]:
                # the renderer's left-clipped blit writes words r0 // 16 .. bx // 16 + W
                # (W = the object's width in words; such an object is never right-clipped)
                w = (r[2] - bx_orig + 15) // 16
                return bx_orig // 16 + w - r[0] // 16 + 1
            return (r[2] - r[0] + 15) // 16 + 1

    sim = model_sim(W, geo, Sim)
    sim.trace = []
    out = []
    for i in range(W.n):
        rec = sim.render(i)
        ops = list(sim.trace)
        o0 = int(W.o_off[i])
        dsum, ndr, niso = 0, 0, 0
        rsum, rest = 0, 0
        for op in ops[1:]:
            if op[0] == "draw":
                k = op[1] - o0
                fl = 3 if op[2] else 1
                dsum = (rol(dsum, 5) + ((fl << 16) | k)) & 0xFFFFFFFF
                ndr += 1
                niso += 1 if op[2] else 0
            elif op[0] == "restmask":
                m = op[2]
                for y in range(m.shape[0]):
                    bits = 0
                    for j in np.nonzero(m[y])[0].tolist():
                        bits |= 1 << j
                    if bits:
                        rsum = rol(rsum, 3) ^ ((bits + y) & 0xFFFFFFFF)
                        rest += bin(bits).count("1")
        out.append({"tacc": rec["tile_acc"], "tmiss": rec["tile_miss"], "oacc": rec["comp_acc"],
                    "omiss": rec["comp_miss"], "drawn": ndr, "iso": niso, "dsum": dsum, "rsum": rsum, "rest": rest,
                    "nobj": int(W.no[i]), "h_cck": rec["h_draw"] + rec["h_rest"], "h_dirty": rec["h_dirty"],
                    "scroll": rec["scroll"], "w_cck": rec["w_draw"] + rec["w_rest"], "blit_cck": rec["blit_cck"]})
    return out


# =============================================================================== run
LOG_FIELDS = ("s", "frame", "tacc", "tmiss", "oacc", "omiss", "drawn", "nobj", "iso", "hdrawn", "rest", "rsum",
              "dsum", "ncomp", "nblit", "t_snap", "t_group", "t_plan", "t_cache", "t_dec", "t_mcomp", "t_em23",
              "t_em5", "hrest", "wdraw", "hdraw", "npieces", "c_vfail", "c_tskip", "c_oovf", "c_lover", "c_aover",
              "c_frest", "c_terr", "full", "snflags", "bwords", "bblits", "c_big", "t_match", "t_dirty", "t_iso",
              "t_rast", "t_hud", "t_pf", "c_pfuse")
LOG_FMT = ">II" + "HH" * 4 + "III" + "HH" + "I" * 8 + "IIII" + "I" * 7 + "HH" + "IHH" + "IIII" + "III"


def read_log(ram: bytes, n: int) -> list[dict]:
    """Per-render records. A phase time that came out negative (the test's r_now, read twice
    across a beam-counter step, can go back by a few CCK; seen as -20 in 2 of 296 renders) is
    set to 0 and counted in the record's "t_glitch"."""
    out = []
    for s in range(n):
        a = TLOG + TLOG_SIZE * (s % TLOG_N)
        v = struct.unpack_from(LOG_FMT, ram, a)
        r = dict(zip(LOG_FIELDS, v))
        r["t_glitch"] = 0
        for k in LOG_FIELDS:
            if k.startswith("t_") and r[k] >= 1 << 31:
                r[k] = 0
                r["t_glitch"] += 1
        out.append(r)
    return out


def run_emu(adf: Path, snaps: list[Snap], orgx: int, max_frames: int, say, out: Path) -> dict:
    import emu
    e = emu.Emu("a1200", [adf], {"puae_floppy_speed": "0"})
    n = len(snaps)
    cache: dict = {}
    frames = []
    bad = []
    seen = set()
    off = None
    done_at = None
    t0 = time.time()
    for f in range(max_frames):
        e.run(1)
        ram = e.chip_ram()
        if ram[STATUS:STATUS + 4] != b"SPT1":
            continue
        phase, = struct.unpack_from(">I", ram, STATUS + 8)
        if phase == 0xDEAD0000:
            raise SystemExit("payload halted: bad blob")
        if phase >= 4 and done_at is None:
            done_at = f
        if done_at is not None and f > done_at + 3:
            break
        if phase < 3:
            continue
        img = e.screenshot()
        st = stripe(img)
        if st is None or st == 0xFFF or st >= n:
            continue
        s = st
        if s not in cache:
            if len(cache) > 8:
                cache.pop(next(iter(cache)))
            cache[s] = expected(snaps[s], orgx)
        exp = cache[s]
        sp = screen_pens(img)
        if off is None:
            off = WIN_OFF               # measured by pftest (spike D); checked by the first frame
            mis0 = int((sp[off[1]:off[1] + WIN_H, off[0]:off[0] + WIN_W] != exp).sum())
            say(f"window at {off}: {mis0} mismatches in the first checked frame")
        ox, oy = off
        win = sp[oy:oy + WIN_H, ox:ox + WIN_W]
        mis = int((win != exp).sum())
        frames.append((f, s, mis))
        seen.add(s)
        if mis:
            bad.append((f, s, mis))
            if len(bad) <= 12:
                save_diff(out / "fail" / f"f{f:05d}_s{s:04d}.png", img[oy:oy + WIN_H, ox:ox + WIN_W], win, exp)
    ram = e.chip_ram()
    return {"frames": frames, "bad": bad, "seen": sorted(seen), "ram": ram, "offset": off,
            "wall_s": round(time.time() - t0, 1), "emu_frames": f + 1}


def save_diff(path: Path, shot, win, exp):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    a = shot[..., :3].copy()
    a[win != exp] = (255, 0, 255)
    e = np.stack([(exp >> 4) * 17, (exp & 15) * 17, np.full_like(exp, 255)], -1).astype(np.uint8)
    Image.fromarray(np.concatenate([a, e], axis=1)).save(path)


def compare_plans(log: list[dict], ref: list[dict]) -> dict:
    """Per render: the payload's plan checksums and counts against the model's. Renders whose
    object list overflowed (more than OBJ_MAX objects: the renderer redraws everything over a
    restored window, a fallback the model does not have) are reported apart; so are big renders
    (more pieces than tile entries: the ring is emptied, docs/spr-renderer.md 5.1) and every
    render after the first one, because the model's composed cache is not emptied. The render
    after an overflowing one into the same buffer (render i + 2: the payload's renders alternate
    B, A, B, ...) is a full repaint too, because that buffer's list overflowed (docs/
    spr-renderer.md 3): it is reported apart as well, with whether it still matched the model."""
    keys = ("tacc", "tmiss", "oacc", "omiss", "drawn", "iso", "dsum", "rsum", "rest", "nobj")
    diffs, over, big, after, after_diff = [], [], [], [], []
    prev = 0
    follow = set()
    for i, (g, r) in enumerate(zip(log, ref)):
        lover = g.get("c_lover", 0)
        overflow = lover > prev
        prev = lover
        d = {k: (g[k], r[k]) for k in keys if g[k] != r[k]}
        if g.get("c_big", 0):
            big.append(i)
        elif overflow:
            over.append(i)
            follow.add(i + 2)
        elif i in follow:
            after.append(i)
            if d:
                after_diff.append(i)
        elif d:
            diffs.append({"render": i, **{k: list(v) for k, v in d.items()}})
    return {"renders": len(ref), "renders_differing": len(diffs), "first": diffs[:8],
            "renders_list_overflow_excluded": len(over), "renders_big_excluded": len(big),
            "renders_after_overflow_excluded": len(after), "renders_after_overflow_differing": len(after_diff)}


def pct(v):
    v = np.asarray(v, dtype=float)
    if not len(v):
        return None
    return {"mean": round(float(v.mean()), 1), "p50": round(float(np.percentile(v, 50)), 1),
            "p90": round(float(np.percentile(v, 90)), 1), "p99": round(float(np.percentile(v, 99)), 1),
            "max": round(float(v.max()), 1)}


def bench_tiles(snaps, n=64):
    _, _, npix, _ = gfx()
    rng = np.random.default_rng(7)
    cand = np.nonzero(npix > 0)[0]
    return [int(t) for t in rng.choice(cand, n, replace=False)]


def cmd_run(a) -> int:
    cases = a.cases
    name = a.name or "run_" + "_".join(c.replace(":", "-") for c in cases)[:80]
    out = Path(a.out) if a.out else OUT / name
    out.mkdir(parents=True, exist_ok=True)
    say = lambda m: print(f"[sprtest {name}] {m}", flush=True)  # noqa: E731
    snaps = make_snaps(cases)
    bt = bench_tiles(snaps) if a.bench else []
    blob, info = make_blob(snaps, a.bench, bt)
    say(f"{info}")
    defs = {"TRAST_R": a.raster} if a.raster >= 0 else {}
    if a.prefetch:
        defs["SPRT_PREFETCH"] = 1
    for d in a.define or []:
        k, _, v = d.partition("=")
        defs[k] = v or 1
    adf = build(out, blob, defs)
    geo = listing_symbols(out / "sprtest.lst")
    say(f"caches: {geo['TC_N']} tile entries, ring {geo['OC_CAP']} units at ${geo['OC_BASE']:06X}, SPR_DATA "
        f"${geo['SPR_DATA']:06X} ({geo['SPR_DATA_USED']} bytes)")
    res = run_emu(adf, snaps, info["orgx"], a.max_frames or (len(snaps) * 6 + 2000), say, out)
    ram = res.pop("ram")
    (out / "chip_final.bin").write_bytes(ram)
    log = read_log(ram, len(snaps))
    ref = model_plans(snaps, adjusted=False, geo=geo)
    refa = model_plans(snaps, adjusted=True, geo=geo)
    plans = compare_plans(log, ref)
    plans_adj = compare_plans(log, refa)
    missing = [s for s in range(len(snaps)) if s not in set(res["seen"])]
    st = struct.unpack_from(">IIIIIIII", ram, STATUS)
    timing = {k: pct([r[k] for r in log]) for k in ("t_snap", "t_group", "t_plan", "t_match", "t_dirty", "t_iso",
                                                    "t_rast", "t_cache", "t_dec", "t_mcomp", "t_em23", "t_em5",
                                                    "t_hud", "t_pf")}
    front = [r["t_snap"] + r["t_group"] + r["t_plan"] + r["t_cache"] for r in log]
    per_miss = [r["t_dec"] / r["tmiss"] for r in log if r["tmiss"]]
    out_res = {
        "cases": cases, "info": info, "layout": geo, "emu_frames": res["emu_frames"], "wall_s": res["wall_s"],
        "frames_checked": len(res["frames"]), "frames_bad": len(res["bad"]), "bad": res["bad"][:20],
        "snapshots_never_shown": missing[:20], "n_never_shown": len(missing), "window_offset": res["offset"],
        "status": {"phase": st[2], "renders": st[4], "timeouts": st[5]},
        "plans_vs_model": plans, "plans_vs_model_adjusted": plans_adj,
        "timing_cck": timing, "front_end_cck": pct(front), "decode_cck_per_miss": pct(per_miss),
        "timing_glitches": sum(r["t_glitch"] for r in log),
        "counters_final": {k: log[-1][k] for k in ("c_vfail", "c_tskip", "c_oovf", "c_lover", "c_aover", "c_frest",
                                                    "c_terr")} if log else {},
        "per_render": log,
    }
    if a.bench:
        out_res["bench"] = read_bench(ram, bt)
    if a.raster >= 0:
        out_res["raster_debug"] = raster_debug(ram, snaps, a.raster, geo)
    (out / "results.json").write_text(json.dumps(out_res, indent=1) + "\n")
    ok = (not res["bad"]) and not missing and plans_adj["renders_differing"] == 0 and st[2] == 4
    say(f"frames {len(res['frames'])}, bad {len(res['bad'])}, never shown {len(missing)}, plan diffs "
        f"{plans['renders_differing']} (model) / {plans_adj['renders_differing']} (adjusted), "
        f"front-end p50 {out_res['front_end_cck'] and out_res['front_end_cck']['p50']} CCK -> {'PASS' if ok else 'FAIL'}")
    if a.bench:
        say(json.dumps(out_res["bench"]["timing"]))
    return 0 if ok or a.keep_going else 1


def raster_debug(ram: bytes, snaps: list[Snap], k: int, geo: dict | None = None) -> dict:
    """The payload's NEED / COV rasters of render k against the model's restore mask."""
    base = MAP["S3"] + 0xE000
    need = struct.unpack_from(">240I", ram, base)
    cov = struct.unpack_from(">240I", ram, base + 960)
    W = SnapWorkload(snaps)
    sim = model_sim(W, geo)
    sim.trace = []
    for i in range(k + 1):
        sim.render(i)
    m = None
    for op in sim.trace:
        if op[0] == "restmask":
            m = op[2]
    lines = []
    for y in range(240):
        mine = need[y] & ~cov[y] & 0xFFFFFFFF
        ref = sum(1 << j for j in np.nonzero(m[y])[0].tolist()) if m is not None else 0
        if mine != ref:
            lines.append({"y": y, "need": hex(need[y]), "cov": hex(cov[y]), "mine": hex(mine), "model": hex(ref)})
    return {"render": k, "lines_differing": len(lines), "first": lines[:12],
            "draws": [(op[1] - int(W.o_off[k]), op[2], op[3]) for op in sim.trace if op[0] == "draw"][:30]}


def read_bench(ram: bytes, tiles: list[int]) -> dict:
    spr = gfx()[0]
    bad = 0
    for i, t in enumerate(tiles):
        for f in range(4):
            got = np.frombuffer(ram[BENCH + 640 * i + 160 * f:BENCH + 640 * i + 160 * (f + 1)], ">u2").reshape(16, 5)
            pen = spr[t]
            if f & 1:
                pen = pen[:, ::-1]
            if f & 2:
                pen = pen[::-1, :]
            exp = np.zeros((16, 5), dtype=np.int64)
            for k in range(4):
                exp[:, k] = (((pen >> k) & 1) << (15 - np.arange(16))).sum(1)
            exp[:, 4] = ((pen != 0) << (15 - np.arange(16))).sum(1)
            if not (got == exp).all():
                bad += 1
    names = ["decode", "decode_flipx", "zx0_only", "pass_only", "pass_flipx",
             "decode_under_abcd", "decode_flipx_under_abcd", "zx0_only_under_abcd"]
    tm = {}
    for k, nm in enumerate(names):
        cck, items, busy = struct.unpack_from(">III", ram, BENCH_RES + 12 * k)
        tm[nm] = {"cck_per_tile": round(cck / max(items, 1), 1), "tiles": items,
                  **({"blitter_busy_at_end": bool(busy)} if k >= 5 else {})}
    return {"tiles_checked": len(tiles), "decodes_checked": 4 * len(tiles), "decodes_wrong": bad, "timing": tm}


ACCEPT = [
    ["shifts", "overlap", "edge"],
    ["scroll", "tickend", "cache"],
    ["wl:m1_demo:0:330:2"],
    ["wl:m1_demo:600:930:2"],
    ["wl:m1_demo:2450:2750"],
    ["wl:m1_attract:0:300"],
    ["wl:m1_stage1:640:940"],
    ["wl:m1_stage1:2300:2600"],
    ["wl:m1_stage1:3500:3740:2"],
    ["order", "collide"],
    ["wl:p2:186259:186409"],
    ["big"],
]


def cmd_accept(a) -> int:
    """Every acceptance case, each in its own process (the emulator core is not re-entrant)."""
    rc = 0
    for cs in ACCEPT:
        r = subprocess.run([str(PY), str(Path(__file__).resolve()), "run", *cs, *a.extra], capture_output=True, text=True)
        verdict = [ln for ln in r.stdout.splitlines() if ln.startswith("[sprtest") and ("PASS" in ln or "FAIL" in ln)]
        for ln in verdict:
            print(ln, flush=True)
        if not verdict:
            print(f"[sprtest {' '.join(cs)}] ERROR: no verdict; {r.stderr.strip().splitlines()[-1:]}", flush=True)
            rc |= 1
        rc |= r.returncode
    return rc


def cmd_bench(a) -> int:
    ns = argparse.Namespace(cases=["shifts"], bench=True, out=str(OUT / "bench"), max_frames=0, keep_going=True, raster=-1, prefetch=False,
                            name="bench", define=[])
    return cmd_run(ns)



def cmd_store(a) -> int:
    """Tile store and blank flags for a game build (tools/build/m2.py --blob): every sprite tile
    of the scenario's MAME capture (build/m2s1/data/NAME/workload.npz)."""
    from m2_workload import Workload
    W = Workload(ROOT / "build" / "m2s1" / "data" / a.name / "workload.npz")
    tiles = sorted(set(int(t) for t in W.pc_code.tolist()))
    out = Path(a.out) if a.out else OUT / "store" / a.name
    out.mkdir(parents=True, exist_ok=True)
    st = build_store(tiles, [], MAP["STORE_DIR"])
    (out / "store.bin").write_bytes(st)
    (out / "blank.bin").write_bytes(blank_bits())
    print(json.dumps({"tiles": len(tiles), "store_bytes": len(st), "dir": str(out),
                      "blobs": [f"{out / 'store.bin'}@${MAP['STORE_DIR']:06X}", f"{out / 'blank.bin'}@${MAP['BLANK']:06X}"]}))
    return 0


def cmd_report(a) -> int:
    """Measurements 3, 4 and 8 from earlier runs (results.json of each run directory), with the
    model's figures for the same renders; writes build/m2/t3/report.json and costs_t3.json (unit
    costs in m2_cachesim.Costs fields, for T5's model)."""
    runs = {}
    names = ["run_" + "_".join(c.replace(":", "-") for c in cs)[:80] for cs in ACCEPT] + ["pf_synth", "pf_s1"]
    for d in [OUT / n for n in names]:
        f = d / "results.json"
        if f.exists():
            runs[d.name] = json.loads(f.read_text())
    rep = {"runs": {}, "measurement_3_front_end": {}, "measurement_8_hud": {}}
    allfe = []
    fit_pts, fit_runs = [], []
    for name, r in runs.items():
        glitches = 0
        for x in r["per_render"]:                      # results written before read_log clamped them
            for k in list(x):
                if k.startswith("t_") and k != "t_glitch" and x[k] >= 1 << 31:
                    x[k] = 0
                    glitches += 1
        log = r["per_render"][4:]                      # skip the first (full) renders of both buffers
        rep["runs"][name] = {k: r[k] for k in ("frames_checked", "frames_bad", "n_never_shown")} | {
            "renders": r["plans_vs_model"]["renders"],
            "plan_diffs_model": r["plans_vs_model"]["renders_differing"],
            "plan_diffs_adjusted": r["plans_vs_model_adjusted"]["renders_differing"],
            "renders_list_overflow": r["plans_vs_model_adjusted"].get("renders_list_overflow_excluded", 0),
            "layout": r.get("layout"), "counters_final": r.get("counters_final"),
            "timing_glitches": r.get("timing_glitches", 0) + glitches}
        if not log:
            continue
        ph = {k: pct([x[k] for x in log]) for k in ("t_snap", "t_group", "t_match", "t_dirty", "t_iso", "t_rast",
                                                       "t_cache", "t_dec", "t_mcomp", "t_pf")}
        fe = [x["t_snap"] + x["t_group"] + x["t_plan"] + x["t_cache"] for x in log]
        own = [x["t_group"] + x["t_plan"] + x["t_cache"] for x in log]
        rep["measurement_3_front_end"][name] = {"pieces": pct([x["npieces"] for x in log]),
                                                "objects": pct([x["nobj"] for x in log]),
                                                "front_end": pct(fe), "planner_own": pct(own), "phases": ph}
        if name.startswith("run_wl-m1_stage1"):
            allfe += fe
        if name.startswith("run_wl-"):
            fit_pts += [(x["npieces"], f) for x, f in zip(log, fe)]
            fit_runs.append(name)
        cases = r["cases"]
        if any(c.startswith("wl:") or c == "scroll" for c in cases) and "pf" not in name:
            snaps = make_snaps(cases)
            ref = model_plans(snaps, adjusted=True, geo=r.get("layout"))
            sc, st = [], []
            for i, (g, m) in enumerate(zip(r["per_render"], ref)):
                if i < 4:
                    continue
                row = {"hud_strips": g["hdrawn"], "hud_draw_pw": 8 * g["hdraw"], "hud_rest_pw": 8 * g["hrest"],
                       "hud_cck_direct": g["t_hud"], "model_hud_cck": m["h_cck"]}
                (sc if m["scroll"] else st).append(row)
            def agg(rows):
                if not rows:
                    return None
                return {"renders": len(rows), **{k: pct([x[k] for x in rows]) for k in rows[0]}}
            rep["measurement_8_hud"][name] = {"scroll_renders": agg(sc), "other_renders": agg(st)}
    b = OUT / "bench" / "results.json"
    if b.exists():
        rep["measurement_4_decode"] = json.loads(b.read_text()).get("bench")
    rep["stage1_front_end_all"] = pct(allfe)
    # front end = a + b x pieces, least squares over every captured-workload run
    fit = None
    if fit_pts:
        P = np.array(fit_pts, dtype=float)
        b, a0 = np.polyfit(P[:, 0], P[:, 1], 1)
        fit = {"renders": len(P), "per_render": round(float(a0)), "per_piece": round(float(b), 1),
               "runs": sorted(set(fit_runs))}
    rep["front_end_fit"] = fit
    (OUT / "report.json").write_text(json.dumps(rep, indent=1) + "\n")
    tm = (rep.get("measurement_4_decode") or {}).get("timing", {})
    src = ("T3, sprtest.py report: emulated A1200 (PUAE), 8-plane FMODE 3 display on, code and data in chip RAM, "
           "standalone test with VERTB snapshots, direct-mode blit stub (no chain writing); docs/spr-renderer.md 8")
    costs = {"planner": "minimal"}
    if fit:
        costs["front_end_cpu"] = {"value": fit["per_render"], "status": "measured",
                                  "source": f"{src}: front end (snapshot + group + plan + cache) = a + b x pieces "
                                            f"fitted over {fit['renders']} renders; a"}
        costs["fe_per_piece"] = {"value": fit["per_piece"], "status": "measured", "source": f"{src}: the same fit; b"}
    if tm.get("decode"):
        costs["tile_decode_cpu"] = {"value": tm["decode"]["cck_per_tile"], "status": "measured",
                                    "source": f"{src}: gfx_decode per tile, blitter idle (x1.9 while an ABCD blit runs)"}
    (OUT / "costs_t3.json").write_text(json.dumps(costs, indent=1) + "\n")
    print(json.dumps({"runs": rep["runs"], "stage1_front_end_all": rep["stage1_front_end_all"], "front_end_fit": fit,
                      "costs": costs}, indent=1))
    return 0


def cmd_selftest(a) -> int:
    """The checks must catch planted faults: a wrong pen, a wrong bank, a piece 1 px off, a
    missing piece, swapped order, a wrong background column."""
    snaps = case_overlap()[:3]
    orgx = (snaps[0].wx & -16) - 1024
    good = expected(snaps[1], orgx)
    faults = {}
    f = good.copy(); f[100, 100] ^= 1; faults["pen"] = f
    f = good.copy(); f[50, 50] ^= 0x10; faults["bank"] = f
    s = snaps[1]
    ram = list(s.eff)
    X, at, hi, lo, Y = ram[50]
    ram2 = list(ram); ram2[50] = (X + 1, at, hi, lo, Y)
    faults["shift"] = expected(Snap(s.wx, ram2), orgx)
    ram3 = list(ram); ram3[51] = ZERO
    faults["missing"] = expected(Snap(s.wx, ram3), orgx)
    ram4 = list(ram); ram4[50:59], ram4[59:65] = ram[59:65] + ram[50:56], ram[56:59] + ram[56:59]
    faults["order"] = expected(Snap(s.wx, ram4), orgx)
    faults["scroll"] = expected(Snap(s.wx + 16, ram), orgx)
    res = {k: int((v != good).sum()) for k, v in faults.items()}
    res["identical"] = int((expected(snaps[1], orgx) != good).sum())
    print(json.dumps(res))
    ok = all(v > 0 for k, v in res.items() if k != "identical") and res["identical"] == 0
    # plan reference: a planted model change must alter the checksums
    ref = model_plans(case_overlap(), adjusted=True)
    import copy
    ref2 = copy.deepcopy(ref)
    ref2[5]["dsum"] ^= 1
    ok &= compare_plans(ref, ref2)["renders_differing"] == 1
    print("selftest", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("cases", nargs="+")
    r.add_argument("--bench", action="store_true")
    r.add_argument("--out")
    r.add_argument("--name")
    r.add_argument("--max-frames", type=int, default=0)
    r.add_argument("--keep-going", action="store_true")
    r.add_argument("--raster", type=int, default=-1, help="dump the restore rasters of this render")
    r.add_argument("--prefetch", action="store_true", help="call spr_prefetch before every spr_prepare")
    r.add_argument("--define", action="append", metavar="NAME=VAL",
                   help="vasm -D for the payload, e.g. SPR_TC_N=768 (with SPR_TC_SMALL=1) or SPR_OC_CAP=300")
    ac = sub.add_parser("accept")
    ac.add_argument("extra", nargs="*", help="options passed to every run, e.g. -- --prefetch")
    sub.add_parser("bench")
    sub.add_parser("selftest")
    sub.add_parser("report")
    st = sub.add_parser("store")
    st.add_argument("name")
    st.add_argument("--out")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        print("synthetic:", ", ".join(SYNTH), "\nworkload: wl:NAME:START:END[:STEP]\naccept:", ACCEPT)
        return 0
    return {"run": cmd_run, "accept": cmd_accept, "bench": cmd_bench, "selftest": cmd_selftest,
            "store": cmd_store, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
