#!/usr/bin/env python3
"""M2 spike B: the blit engine's mechanics on the emulated A1200 (src/test/blittest.s).

  tools/.venv/bin/python tools/amiga/blittest.py [--jobs N] [--only JOB ...] [--build-only]
                                                 [--quick] [--report-only] [--q-range LO:HI]
                                                 [--groups all|spike|m2] [--out DIR]

1. Generates synthetic test data (random bitmaps, objects, cells, tiles: nothing from the
   ROMs) and the blit descriptor tables into build/m2s1/blit/<job>/blittest_data.i.
2. Assembles src/test/blittest.s once per job (vasm -m68020) and writes one ADF per job.
   The full set is 26 jobs (the long pause sweeps are split by blit or by sweep range);
   --quick is a 6-job smoke test.
3. Boots the ADFs headless on the emulated A1200 (PUAE, cycle-exact, turbo floppy), one
   process per job, --jobs at a time; each run ends when the payload writes 'DONE'.
   The full set takes about 1 minute of wall time with 12 processes on a 16-thread host.
4. Checks each chip-RAM dump:
   - every reference result the payload made (unpaused, CPU-fed) against a Python model of
     the blitter (minterms, shifts, first/last-word masks, modulos, BLTBDAT shifted when it
     is written), so the test blits really are the blits of m2-design.md 4.3-4.4 and 5;
   - every paused, toggled or restarted run against its reference (0 differing longs);
   - pause coverage (distinct pause points inside each blit), BBUSY/BZERO while paused, no
     progress while paused (G_Q);
   - chain-end swap and shown-buffer bit, CDANG, timing and throughput tables;
   - every chain-block writer's output (T4/T5) against a Python mirror of the writer, and the
     chains the object writer tw_obj writes, run on the copper, against the blitter model (T6);
   - (M2 step 2) group E, the ported engine of the M2 renderer (src/hal/blit.s): its chains
     against a Python mirror of blit.s (EngineMirror), its direct mode against the model, the
     chain under BLTEN toggles, copper restarts and a restart at every instruction gap, the
     frame schedule with its own self-swap and shown-buffer bit (RBF, COPER, SOFT), its write
     cost and block idle; group M, the shown-buffer margin at line 0 (docs/hal.md 13.2-13.5).
Writes OUT/results.json and results.md (the tables, also printed); OUT = build/m2s1/blit
(step 1's) unless --out is given. --groups spike / m2 selects step 1's jobs or the 16 M2 jobs
(E, M). Exit 0 = all checks passed. --report-only re-checks the existing dumps; --q-range limits the G_Q sweep
(debugging). All figures are EMULATED (PUAE), not real hardware. Time unit: colour clocks
(CCK, 1/3,546,895 s; 71,051 per frame).

Reusable parts for M2: D (blit descriptor), assign_masks() (which registers a chain block
writes, including the low-word pointer rule), Blitter (reference model, CPU or chain
register semantics), the blit builders restore(), cell(), compose(), obj_plane(), clear(),
done() (the blits of m2-design 4.2-4.4 on this test's memory map), and tw_chain() (the
exact copper instructions of the object writer tw_obj in src/test/blittest.s).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "tools" / ".venv" / "bin" / "python"
VASM = ROOT / "tools" / "bin" / "vasmm68k_mot"
OUT = ROOT / "build" / "m2s1" / "blit"
SRC_ASM = ROOT / "src" / "test" / "blittest.s"
M2_GEN = ROOT / "build" / "m2" / "gen"         # m2map.i (tools/build/m2map.py writes it)
LISTS = False                                  # --lists: BT_LISTS=1 (bq_copy8n, bq_composen, bq_objects)

# ---- chip RAM map (= src/test/blittest.s)
RES = 0x001000
CLEAN, SRC, PRIST = 0x03C000, 0x041000, 0x043000
WORK = 0x040000 - 20 * 384             # screen part in page $03, slot + done word in $04
WORKSZ = SRC - WORK                    # compared area ($2E00): up to SRC, so blits that run on
                                       # into page $04 are compared too
DONEW = 0x0401FC
REFS, REFSTR = 0x052000, WORKSZ
GUARD = WORK + 0x10000                 # see blittest.s: a wrong-page re-run would write here
T6OUT = 0x134000
BIG = 0x090000
LOGS = 0x180000
LINE, PROW = 384, 48                  # interleaved line = 8 plane rows of 48 bytes
SLOT = WORK + 20 * LINE               # composed-object slot (W = 2: 320 bytes)
OBJ2, OBJ3, CELL, TILE, RAND = SRC, SRC + 512, SRC + 1024, SRC + 1280, SRC + 2048
TAG = 0xD0E5
FRAME = 313 * 227
REF_C, REF_L = REFS, REFS + REFSTR
GROUP_NAMES = ["cal", "p", "c", "c3", "c4", "t", "r", "d", "q", "e", "m"]
Q_H0 = 0x30                            # src/test/blittest.s

REGS = ["con0", "con1", "afwm", "alwm", "cmod", "bmod", "amod", "dmod", "cdat", "bdat", "adat"]
PTRS = ["cpt", "bpt", "apt", "dpt"]
ALL_MASK = (1 << 15) - 1
BIT = {r: i for i, r in enumerate(REGS + PTRS)}


# ============================================================================ descriptors
@dataclass
class D:
    con0: int
    con1: int = 0
    afwm: int = 0xFFFF
    alwm: int = 0xFFFF
    cmod: int = 0
    bmod: int = 0
    amod: int = 0
    dmod: int = 0
    cdat: int = 0
    bdat: int = 0
    adat: int = 0
    cpt: int = 0
    bpt: int = 0
    apt: int = 0
    dpt: int = 0
    rows: int = 1
    words: int = 1
    kind: str = ""
    force: int = 0          # registers to write even when unchanged (timing formats)
    mask: int = 0
    lo: int = 0             # pointers (bit 0 C, 1 B, 2 A, 3 D) written as their low word only

    def use(self, ch: str) -> bool:
        return bool(self.con0 & {"a": 0x800, "b": 0x400, "c": 0x200, "d": 0x100}[ch])

    def size(self) -> tuple[int, int, int]:
        if self.rows <= 1024 and self.words <= 64:
            return ((self.rows & 1023) << 6) | (self.words & 63), 0, 0
        return self.rows, self.words, 1

    def est_cck(self) -> float:
        return self.rows * self.words * {"ABCD": 4, "ACD": 3}.get(self.mode(), 2) * 1.15 + 12

    def mode(self) -> str:
        return "".join(c.upper() for c in "abcd" if self.use(c))


def minterm_uses(mt: int, ch: str) -> bool:
    sh = {"a": 2, "b": 1, "c": 0}[ch]
    for i in range(8):
        j = i ^ (1 << sh)
        if ((mt >> i) & 1) != ((mt >> j) & 1):
            return True
    return False


def relevant(d: D, r: str) -> bool:
    """Does register r affect blit d? (BLTCON0/1 always; the masks when A is read; a modulo
    when its channel is enabled; a data register when its channel is off but the minterm
    reads it.)"""
    mt = d.con0 & 0xFF
    if r in ("con0", "con1"):
        return True
    if r in ("afwm", "alwm"):
        return d.use("a") or minterm_uses(mt, "a")
    if r.endswith("mod"):
        return d.use(r[0])
    if r.endswith("dat"):
        return not d.use(r[0]) and minterm_uses(mt, r[0])
    return False


def end_ptr(d: D, ch: str) -> int:
    mod = ((getattr(d, ch + "mod") & 0xFFFE) ^ 0x8000) - 0x8000
    return (getattr(d, ch + "pt") + d.rows * (2 * d.words + mod)) & 0x1FFFFE


def assign_masks(lst: list[D], lo_opt: bool = False) -> list[D]:
    """Registers each block writes: all in the first block of a list. Afterwards: the
    relevant registers whose value differs from the last value written to them, the pointers
    of every enabled channel (the blitter moves them), and the data register of every
    disabled channel the minterm reads (DMA of an earlier blit may have overwritten it).
    Fixed order: regtab (BLTCON1 before BLTBDAT), then the C, B, A, D pointers.
    lo_opt: write a pointer as its low word only when its high word is already right: the
    register (after the last blit that used it, or as last written) has the same high word
    as the new start, and the blit does not move it into another 64 KB page, so a re-run of
    the block after a restart also finds the right high word."""
    state: dict[str, int] = {}
    pstate: dict[str, int] = {}
    for d in lst:
        d.lo = 0
        if not state:
            m = ALL_MASK
        else:
            m = 0
            for r in REGS:
                if relevant(d, r) and (state.get(r) != getattr(d, r) or r.endswith("dat")):
                    m |= 1 << BIT[r]
            for ch in "abcd":
                if d.use(ch):
                    m |= 1 << BIT[ch + "pt"]
        d.mask = m | d.force
        for r in REGS:
            if d.mask & (1 << BIT[r]):
                state[r] = getattr(d, r)
        prev_dma = [ch for ch in "abc" if d.use(ch)]
        for ch in prev_dma:                 # DMA overwrites the channel's data register
            state.pop(ch + "dat", None)
        for i, ch in enumerate("cbad"):
            p = ch + "pt"
            if not d.mask & (1 << BIT[p]):
                continue
            start = getattr(d, p)
            if (lo_opt and p in pstate and pstate[p] >> 16 == start >> 16
                    and (not d.use(ch) or end_ptr(d, ch) >> 16 == start >> 16)):
                d.lo |= 1 << i
            pstate[p] = end_ptr(d, ch) if d.use(ch) else start
    return lst


def moves_of(d: D) -> int:
    """Copper instructions of the block (WAIT + MOVEs incl. size and checkpoint)."""
    n = 1
    for r in REGS:
        n += bool(d.mask & (1 << BIT[r]))
    for i, r in enumerate(PTRS):
        if d.mask & (1 << BIT[r]):
            n += 1 if d.lo & (1 << i) else 2
    n += 2 if d.size()[2] else 1
    return n + 1


# ============================================================================ blitter model
class Blitter:
    """Ascending-mode blitter as PUAE models it: per word A (masked by AFWM on the first and
    ALWM on the last word of a row) and B are shifted with the previous word of the same
    channel; both previous words are cleared when a blit starts. A BLTBDAT write is shifted
    at write time by BLTCON1's BSH, with the previous B word (HRM: "loading data shifts it
    immediately"), so a constant B with B DMA off keeps that value for the whole blit."""

    def __init__(self, mem: bytearray):
        self.m = mem
        self.r = {k: 0 for k in REGS + PTRS}
        self.aold = self.bold = self.bhold = 0
        self.zero = True

    def rd(self, a: int) -> int:
        a &= 0x1FFFFE
        return (self.m[a] << 8) | self.m[a + 1]

    def wr(self, a: int, v: int):
        a &= 0x1FFFFE
        self.m[a] = v >> 8
        self.m[a + 1] = v & 0xFF

    def write(self, reg: str, v: int):
        if reg == "bdat":
            sh = self.r["con1"] >> 12
            self.bhold = (((self.bold << 16) | v) >> sh) & 0xFFFF
            self.bold = v
        self.r[reg] = v

    def reset(self):                       # blittest.s blt_reset
        self.write("con1", 0)
        self.write("bdat", 0)
        self.write("bdat", 0)

    def run(self, d: D, chain: bool = False):
        """chain=True: as the copper block writes it (low-word-only pointers keep the high
        word the register has); False: as the CPU writes it (full pointers)."""
        for r in REGS + PTRS:
            if d.mask & (1 << BIT[r]):
                v = getattr(d, r)
                if chain and r in PTRS and d.lo & (1 << "cbad".index(r[0])):
                    v = (self.r[r] & 0x1F0000) | (v & 0xFFFF)
                self.write(r, v)
        self.blit(d.rows, d.words)

    def blit(self, rows: int, words: int):
        r = self.r
        con0, con1 = r["con0"], r["con1"]
        assert not (con1 & 0x3), "line/descending mode not modelled"
        ua, ub, uc, ud = con0 & 0x800, con0 & 0x400, con0 & 0x200, con0 & 0x100
        ash, bsh, mt = con0 >> 12, con1 >> 12, con0 & 0xFF
        mods = {k: ((r[k + "mod"] & 0xFFFE) ^ 0x8000) - 0x8000 for k in "abcd"}
        apt, bpt, cpt, dpt = r["apt"], r["bpt"], r["cpt"], r["dpt"]
        self.aold = self.bold = 0
        zero = True
        for _y in range(rows):
            for x in range(words):
                if ua:
                    r["adat"] = self.rd(apt)
                    apt += 2
                if ub:
                    bd = self.rd(bpt)
                    bpt += 2
                    r["bdat"] = bd
                    self.bhold = (((self.bold << 16) | bd) >> bsh) & 0xFFFF
                    self.bold = bd
                if uc:
                    r["cdat"] = self.rd(cpt)
                    cpt += 2
                a = r["adat"]
                if x == 0:
                    a &= r["afwm"]
                if x == words - 1:
                    a &= r["alwm"]
                ah = (((self.aold << 16) | a) >> ash) & 0xFFFF
                self.aold = a
                dv = minterm(mt, ah, self.bhold, r["cdat"])
                if dv:
                    zero = False
                if ud:
                    self.wr(dpt, dv)
                    dpt += 2
            if ua:
                apt += mods["a"]
            if ub:
                bpt += mods["b"]
            if uc:
                cpt += mods["c"]
            if ud:
                dpt += mods["d"]
        r["apt"], r["bpt"], r["cpt"], r["dpt"] = (p & 0x1FFFFE for p in (apt, bpt, cpt, dpt))
        self.zero = zero


def minterm(mt: int, a: int, b: int, c: int) -> int:
    na, nb, nc = ~a, ~b, ~c
    d = 0
    for bit, t in ((0x80, a & b & c), (0x40, a & b & nc), (0x20, a & nb & c), (0x10, a & nb & nc),
                   (0x08, na & b & c), (0x04, na & b & nc), (0x02, na & nb & c), (0x01, na & nb & nc)):
        if mt & bit:
            d |= t
    return d & 0xFFFF


# ============================================================================ test data
def planes_from_chunky(pix: list[list[int]], w_words: int, nplanes: int = 4) -> bytes:
    """5-row-per-line object format of m2-design 4.2: planes 0-3, then the mask (OR)."""
    out = bytearray()
    for row in pix:
        rows = [[0] * w_words for _ in range(nplanes + 1)]
        for x, pen in enumerate(row):
            bit = 15 - (x & 15)
            for p in range(nplanes):
                if (pen >> p) & 1:
                    rows[p][x >> 4] |= 1 << bit
            if pen:
                rows[nplanes][x >> 4] |= 1 << bit
        for rr in rows:
            for wv in rr:
                out += struct.pack(">H", wv)
    return bytes(out)


def make_data(seed: int = 5150) -> dict[str, bytes]:
    rng = random.Random(seed)

    def rbytes(n):
        return bytes(rng.getrandbits(8) for _ in range(n))

    def chunky(w, h, p0=0.35):
        return [[0 if rng.random() < p0 else rng.randrange(1, 16) for _ in range(w)] for _ in range(h)]

    prist = bytearray(rbytes(8192))
    prist[DONEW - WORK:DONEW - WORK + 4] = bytes(4)
    src = bytearray(8192)
    o2 = planes_from_chunky(chunky(32, 16), 2)
    o3 = planes_from_chunky(chunky(48, 16), 3)
    tl = planes_from_chunky(chunky(16, 16), 1)
    src[OBJ2 - SRC:OBJ2 - SRC + len(o2)] = o2
    src[OBJ3 - SRC:OBJ3 - SRC + len(o3)] = o3
    src[CELL - SRC:CELL - SRC + 256] = rbytes(256)
    src[TILE - SRC:TILE - SRC + len(tl)] = tl
    src[RAND - SRC:] = rbytes(8192 - (RAND - SRC))
    clean = rbytes(8192)
    ext = random.Random(seed + 1)             # the compared area beyond the first 8 KB
    prist += bytes(ext.getrandbits(8) for _ in range(WORKSZ - 8192))
    return {"prist": bytes(prist), "clean": clean, "src": bytes(src)}


def initial_mem(data: dict[str, bytes]) -> bytearray:
    mem = bytearray(0x200000)
    mem[PRIST:PRIST + WORKSZ] = data["prist"]
    mem[WORK:WORK + WORKSZ] = data["prist"]
    mem[CLEAN:CLEAN + 8192] = data["clean"]
    mem[SRC:SRC + 8192] = data["src"]
    return mem


# ============================================================================ blit builders
def scr(base: int, line: int, plane: int, byte: int) -> int:
    return base + line * LINE + plane * PROW + byte


def restore(xw: int, y: int, w: int, h: int) -> D:
    """Restore from the clean background: one AD blit over all 8 interleaved plane rows."""
    off = y * LINE + 2 * xw
    return D(0x09F0, apt=CLEAN + off, dpt=WORK + off, amod=PROW - 2 * w, dmod=PROW - 2 * w,
             rows=8 * h, words=w, kind="restore")


def cell(xw: int, y: int) -> D:
    off = y * LINE + 2 * xw
    return D(0x09F0, apt=CELL, dpt=WORK + off, amod=0, dmod=PROW - 2, rows=128, words=1, kind="cell")


def compose(col: int, slot_w: int = 2, tile: int = TILE) -> D:
    """Tile (16 lines x 5 one-word rows) into a composed slot: 80 rows of stride 2*slot_w."""
    return D(0x09F0, apt=tile, dpt=SLOT + 2 * col, amod=0, dmod=2 * slot_w - 2, rows=80, words=1,
             kind="compose")


def obj_plane(ent: int, w: int, x: int, y: int, k: int, bank: int = 0, c_base: int = WORK,
              bsh_naive: bool = False) -> D:
    """One of the 8 per-plane blits of m2-design 4.3: W+1 words (ALWM = 0 carries the shift),
    source modulo 8W-2, destination modulo 384-2(W+1). Planes 0-3 ABCD $CA, 4-7 ACD with
    BLTBDAT = bank bit ($0000/$FFFF), BSH 0 (bsh_naive: BSH = the shift, the pitfall)."""
    sh, xb = x & 15, (x >> 4) * 2
    mask_row = ent + 8 * w
    d = D(0, afwm=0xFFFF, alwm=0x0000, apt=mask_row, amod=8 * w - 2,
          cpt=scr(c_base, y, k, xb), dpt=scr(WORK, y, k, xb), cmod=LINE - 2 * (w + 1),
          dmod=LINE - 2 * (w + 1), rows=16, words=w + 1)
    if k < 4:
        d.con0 = (sh << 12) | 0x0FCA
        d.con1 = sh << 12
        d.bpt, d.bmod = ent + 2 * w * k, 8 * w - 2
        d.kind = "obj_abcd" if c_base == WORK else "obj_combined"
    else:
        d.con0 = (sh << 12) | 0x0BCA
        d.con1 = (sh << 12) if bsh_naive else 0
        d.bdat = 0xFFFF if (bank >> (k - 4)) & 1 else 0
        d.kind = "obj_acd" if not bsh_naive else "obj_acd_naive_bsh"
    return d


def clear(xw: int, y: int, w: int, rows: int) -> D:
    return D(0x0100, dpt=WORK + y * LINE + 2 * xw, dmod=PROW - 2 * w, rows=rows, words=w, kind="clear")


def done(tag: int = TAG) -> D:
    return D(0x01F0, adat=tag, dpt=DONEW + 2, rows=1, words=1, kind="done")


def general_masks() -> D:
    return D(0x3FCA, con1=0xB000, afwm=0x0FF0, alwm=0xF00F, apt=RAND, bpt=RAND + 512, amod=2,
             bmod=6, cpt=scr(WORK, 6, 3, 20), dpt=scr(WORK, 6, 3, 20), cmod=LINE - 8,
             dmod=LINE - 8, rows=16, words=4, kind="abcd_masks")


def big_abcd() -> D:
    return D(0x9FCA, con1=0x9000, afwm=0xFFFF, alwm=0x0000, apt=RAND, bpt=RAND + 1600, amod=0,
             bmod=0, cpt=scr(WORK, 2, 0, 8), dpt=scr(WORK, 2, 0, 8), cmod=PROW - 12,
             dmod=PROW - 12, rows=128, words=6, kind="abcd_big")


# ---- P tests: (name, prefix list, target, kstep)
def p_tests() -> list[tuple[str, list[D], D, int]]:
    return [
        ("restore_ad_3w", [], restore(4, 1, 3, 16), 1),
        ("cell_ad", [], cell(10, 2), 1),
        ("obj_abcd_p0_s0", [], obj_plane(OBJ2, 2, 64, 2, 0), 1),
        ("obj_abcd_p2_s5", [], obj_plane(OBJ2, 2, 69, 2, 2), 1),
        ("obj_abcd_p3_s15", [], obj_plane(OBJ2, 2, 79, 3, 3), 1),
        ("obj_acd_p5_s9_ff", [], obj_plane(OBJ2, 2, 105, 1, 5, bank=0b0010), 1),
        ("obj_acd_p6_s3_00", [], obj_plane(OBJ2, 2, 131, 2, 6, bank=0b0000), 1),
        ("obj_combined_p1_s7", [], obj_plane(OBJ3, 3, 39, 2, 1, c_base=CLEAN), 1),
        ("abcd_masks_ash3_bsh11", [], general_masks(), 1),
        ("compose_ad", [], compose(1), 1),
        ("clear_d", [], clear(2, 8, 4, 32), 1),
        ("done_d_1word", [], done(), 1),
        ("acd_naive_bsh_after_abcd", [obj_plane(OBJ2, 2, 69, 2, 2)],
         obj_plane(OBJ2, 2, 69, 2, 5, bank=0b0010, bsh_naive=True), 1),
        ("abcd_big_768w", [], big_abcd(), 3),
    ]


def chain_c(lo_opt: bool = True) -> list[D]:
    """The mixed chain of the C tests (17 blocks, block order of m2-design 8.3). The last
    clear runs from the screen area (page $03) into the slot area (page $04)."""
    lst = [restore(4, 1, 3, 16), cell(10, 2), compose(0), compose(1)]
    lst += [obj_plane(SLOT, 2, 70, 2, k, bank=0b1011) for k in range(8)]
    lst += [obj_plane(OBJ2, 2, 171, 3, 0, c_base=CLEAN), clear(0, 12, 2, 24),
            obj_plane(OBJ3, 3, 81, 1, 2), clear(1, 18, 2, 48), done()]
    return assign_masks(lst, lo_opt)


def chain_l(n: int = 300, seed: int = 77) -> list[D]:
    """A long random chain for the frame-schedule test."""
    rng = random.Random(seed)
    lst: list[D] = []
    while len(lst) < n:
        t = rng.random()
        y = rng.randrange(0, 4)
        if t < 0.15:
            w = rng.randrange(1, 5)
            lst.append(restore(rng.randrange(0, 24 - w), y, w, 16))
        elif t < 0.25:
            lst.append(cell(rng.randrange(0, 24), y))
        elif t < 0.33:
            lst.append(compose(rng.randrange(0, 2)))
        elif t < 0.43:
            lst.append(clear(rng.randrange(0, 20), rng.randrange(0, 18), rng.randrange(1, 4),
                             rng.randrange(1, 17)))
        else:
            ent, w = rng.choice([(OBJ2, 2), (OBJ3, 3), (SLOT, 2)])
            x = rng.randrange(0, 16 * (24 - w - 1))
            bank = rng.randrange(16)
            cb = CLEAN if rng.random() < 0.2 else WORK
            for k in range(8):
                lst.append(obj_plane(ent, w, x, y, k, bank=bank, c_base=cb if k < 4 else WORK))
        if rng.random() < 0.03:             # a blit that crosses into the next 64 KB page
            lst.append(clear(rng.randrange(0, 20), 18, rng.randrange(1, 4), rng.randrange(20, 60)))
    lst = lst[:n - 1] + [done()]
    return assign_masks(lst, True)


def c4_schedule(nr: int, nf: int, seed: int = 99) -> list[list[tuple[int, int, int, int]]]:
    rng = random.Random(seed)
    out = []
    for r in range(nr):
        run = []
        for _f in range(nf):
            lt = rng.choice([rng.randrange(8, 60), rng.randrange(60, 160), rng.randrange(160, 230)])
            hp = rng.randrange(0, 450)
            if rng.random() < 0.3:
                toff = min(lt + rng.randrange(4, 40), 280)
                ton = min(toff + rng.randrange(1, 20), 300)
            else:
                toff = ton = 0
            run.append((lt, hp, toff, ton))
        out.append(run)
    return out


# ---- T formats: (id, name, small list, big list, end flags)
def contiguous(make, n: int, rows: int) -> tuple[list[D], list[D]]:
    small = [make(k, rows) for k in range(n)]
    big = [make(0, rows * n)]
    return small, big


def t_formats(n: int = 48) -> list[tuple[int, str, list[D], list[D], int]]:
    A, B, C, Dd = BIG, BIG + 0x10000, BIG + 0x20000, BIG + 0x30000
    w = 3
    seg = 2 * w * 16

    def ad(k, rows):
        return D(0x09F0, apt=A + k * seg, dpt=Dd + k * seg, rows=rows, words=w, kind="t_ad")

    def abcd(k, rows):
        return D(0x5FCA, con1=0x5000, alwm=0, apt=A + k * seg, bpt=B + k * seg, cpt=C + k * seg,
                 dpt=Dd + k * seg, rows=rows, words=w, kind="t_abcd")

    def acd(k, rows):
        return D(0x5BCA, con1=0, alwm=0, bdat=0xFFFF, apt=A + k * seg, cpt=C + k * seg,
                 dpt=Dd + k * seg, rows=rows, words=w, kind="t_acd")

    def tiny(k, rows):
        return D(0x01F0, adat=0x1234, dpt=Dd + 2 * k, rows=rows, words=1, kind="t_tiny")

    def celld(k, rows):
        return D(0x09F0, apt=A + 256 * k, dpt=Dd + 256 * k, rows=rows, words=1, kind="t_cell")

    full_ad = sum(1 << BIT[r] for r in ("con0", "con1", "afwm", "alwm", "amod", "dmod"))
    con = (1 << BIT["con0"]) | (1 << BIT["con1"])
    full_abcd = con | sum(1 << BIT[r] for r in ("afwm", "alwm", "cmod", "bmod", "amod", "dmod"))
    fm = []
    for fid, name, mk, rows, force, flags, nn in (
            (0, "abcd: con0,con1,A,B,C,D", abcd, 16, con, 0, n),
            (1, "ad_min: A,D", ad, 16, 0, 0, n),
            (2, "ad_full: con0,con1,masks,amod,dmod,A,D", ad, 16, full_ad, 0, n),
            (3, "abcd_full: + masks + 4 mods", abcd, 16, full_abcd, 0, n),
            (4, "acd: con0,con1,bdat,A,C,D", acd, 16, con, 0, n),
            (5, "abcd without checkpoint", abcd, 16, con, 1, n),
            (6, "tiny 1-word D: con0,adat,D", tiny, 1, 1 << BIT["con0"], 0, n),
            (7, "cell 1w x 128: A,D", celld, 128, 0, 0, 24),
            (8, "abcd_lo: con0,con1,A,B,C,D (low words)", abcd, 16, con, 0, n),
            (9, "plane_lo: A,B,C,D (low words)", abcd, 16, 0, 0, n),
            (10, "acd_lo: bdat,A,C,D (low words)", acd, 16, 0, 0, n),
            (11, "ad_lo: A,D (low words)", ad, 16, 0, 0, n)):
        small, big = contiguous(mk, nn, rows)
        for d in small:
            d.force = force
        assign_masks(small, fid >= 8)
        assign_masks(big)
        fm.append((fid, name, small, big, flags))
    return fm


def t_fast(n: int = 48) -> tuple[D, list[tuple], tuple]:
    A, B, C, Dd = BIG, BIG + 0x10000, BIG + 0x20000, BIG + 0x30000
    seg = 96
    pre = assign_masks([D(0x5FCA, con1=0x5000, alwm=0)])[0]
    small = [(0x5FCA5000, A + k * seg, B + k * seg, C + k * seg, Dd + k * seg, (16 << 6) | 3)
             for k in range(n)]
    big = (0x5FCA5000, A, B, C, Dd, ((16 * n) << 6) | 3)
    return pre, small, big


def r_modes() -> list[tuple[str, D, int]]:
    A, B, C, Dd = BIG, BIG + 0x10000, BIG + 0x20000, BIG + 0x30000
    w = 20
    out = []
    for name, con0, words in (("ABCD", 0x0FCA, 15000), ("ACD", 0x0BCA, 20000),
                              ("AD", 0x09F0, 30000), ("D", 0x0100, 30000)):
        d = D(con0, apt=A, bpt=B, cpt=C, dpt=Dd, rows=words // w, words=w, kind="r_" + name)
        assign_masks([d])
        out.append((name, d, d.rows * d.words))
    return out


def cal_hog() -> D:
    d = D(0x0FCA, apt=BIG, bpt=BIG + 0x10000, cpt=BIG + 0x20000, dpt=BIG + 0x30000, rows=300,
          words=24, kind="hog")
    return assign_masks([d])[0]


# ============================================================================ chain-block writers
# Copper register numbers and fixed instructions (= src/test/blittest.s)
R = {"con0": 0x040, "con1": 0x042, "afwm": 0x044, "alwm": 0x046, "cpt": 0x048, "bpt": 0x04C,
     "apt": 0x050, "dpt": 0x054, "size": 0x058, "cmod": 0x060, "bmod": 0x062, "amod": 0x064,
     "dmod": 0x066, "bdat": 0x072, "cop2lcl": 0x086}
COP_WAIT_BLT, TRAP_MOVE, COP_NEVER = 0x00010000, (0x09C << 16) | 0x8010, 0xFFFFFFFE
CHAIN1, CHAIN2, ENDBLK = 0x081000, 0x088000, 0x080E00
T4_N, T5_N = 128, 32
T4_WRITERS = [  # (name, copper instructions per block)
    ("ABCD plane, word writes (first version)", 13),
    ("ABCD plane, long writes put together per instruction (first version)", 13),
    ("AD restore, word writes (first version)", 7),
    ("later plane, low-word pointers, word writes (first version)", 7),
    ("ABCD plane, template long writes", 13),
    ("later plane, low-word pointers, template long writes", 7),
    ("AD restore, template long writes", 7),
    ("writer 0 with loop and routine in the same I-cache lines", 13)]
T5_WRITERS = ["tw_obj (straightforward)", "tw2_obj (compact)"]
T4_CONDS = ["display window, blitter idle", "display window, blit running",
            "above the window, blitter idle", "above the window, blit running"]


def mv(reg: int, val: int) -> int:
    return ((reg & 0xFFFF) << 16) | (val & 0xFFFF)


def csum(longs) -> int:
    """blittest.s csum: per long rol 1, add."""
    c = 0
    for v in longs:
        c = (((c << 1) | (c >> 31)) + v) & 0xFFFFFFFF
    return c


def ckpt(out: list[int], base: int) -> None:
    out.append(mv(R["cop2lcl"], base + 4 * len(out) + 4))


def t4_expected(r: int, n: int, base: int = CHAIN2) -> list[int]:
    """The copper instructions T4 writer r writes for n blocks (A, B, C = D advance by 96)."""
    out: list[int] = []
    size = (16 << 6) | 3
    for k in range(n):
        a, b, c = 0x090000 + 96 * k, 0x0A0000 + 96 * k, 0x0B0000 + 96 * k
        out.append(COP_WAIT_BLT)
        if r in (0, 1, 7):
            out += [mv(R["con0"], 0x0FCA), mv(R["con1"], 0), mv(R["apt"], a >> 16), mv(R["apt"] + 2, a),
                    mv(R["bpt"], b >> 16), mv(R["bpt"] + 2, b), mv(R["cpt"], c >> 16), mv(R["dpt"], c >> 16),
                    mv(R["cpt"] + 2, c), mv(R["dpt"] + 2, c)]
        elif r in (2, 6):
            out += [mv(R["apt"], a >> 16), mv(R["apt"] + 2, a), mv(R["dpt"], c >> 16), mv(R["dpt"] + 2, c)]
        elif r == 3:
            out += [mv(R["apt"] + 2, a), mv(R["bpt"] + 2, b), mv(R["cpt"] + 2, c), mv(R["dpt"] + 2, c)]
        elif r == 4:
            out += [mv(R["con0"], 0x0FCA), mv(R["con1"], 0), mv(R["cpt"], c >> 16), mv(R["cpt"] + 2, c),
                    mv(R["bpt"], b >> 16), mv(R["bpt"] + 2, b), mv(R["apt"], a >> 16), mv(R["apt"] + 2, a),
                    mv(R["dpt"], c >> 16), mv(R["dpt"] + 2, c)]
        elif r == 5:
            out += [mv(R["cpt"] + 2, c), mv(R["bpt"] + 2, b), mv(R["apt"] + 2, a), mv(R["dpt"] + 2, c)]
        out.append(mv(R["size"], size))
        ckpt(out, base)
    return out


@dataclass
class Obj:
    """An object for the object writer: cache entry ent (W words), bitmap position, bank,
    C source base (WORK, or CLEAN for a combined restore and draw), flags (bit 0: every
    pointer in full)."""
    ent: int
    w: int
    x: int
    y: int
    bank: int
    c_base: int = WORK
    flags: int = 0

    def record(self) -> tuple[int, int, int, int, int, int, int]:
        xb = (self.x >> 4) * 2
        return (scr(self.c_base, self.y, 0, xb), self.ent, scr(WORK, self.y, 0, xb), self.w,
                self.x & 15, self.bank, self.flags)

    def blits(self) -> list[D]:
        return [obj_plane(self.ent, self.w, self.x, self.y, k, bank=self.bank, c_base=self.c_base)
                for k in range(8)]


def tw_row(w: int) -> tuple[int, ...]:
    """tw_wtab row: BLTSIZE, source modulo, screen modulo, mask row offset, A span, B span,
    2W, W (blittest.s tw_obj)."""
    return ((16 << 6) | (w + 1), 8 * w - 2, LINE - 2 * (w + 1), 8 * w, 160 * w, 166 * w, 2 * w, w)


TW_CDSPAN = 7 * PROW + 16 * LINE


def tobj_lists() -> list[tuple[str, list[Obj]]]:
    """Object lists of T5/T6. S: one width; M: two widths (modulos change); F: every
    pointer in full (flag); X: mixed, a quarter in full, and two objects whose screen
    pointers run into the next 64 KB page (y = 5: line 20 is in page $04)."""
    def gen(seed, ents, full_p=0.0, cross=()):
        rng = random.Random(seed)
        out = []
        for i in range(T5_N):
            ent, w = rng.choice(ents)
            if i in cross:
                ent, w = rng.choice([(OBJ2, 2), (OBJ3, 3)])
            x = rng.randrange(0, 16 * (24 - w - 1))
            y = 5 if i in cross else rng.randrange(0, 4)
            bank = rng.randrange(16)
            cb = CLEAN if rng.random() < 0.2 else WORK
            out.append(Obj(ent, w, x, y, bank, cb, 1 if rng.random() < full_p else 0))
        return out
    w2 = [(OBJ2, 2), (SLOT, 2)]
    mix = [(OBJ2, 2), (OBJ3, 3), (SLOT, 2)]
    return [("S: one width (W = 2)", gen(11, w2)),
            ("M: widths 2 and 3 mixed", gen(12, mix)),
            ("F: mixed, every pointer in full", gen(13, mix, full_p=1.0)),
            ("X: mixed, 1/4 in full, 2 page-crossing", gen(14, mix, full_p=0.25, cross=(5, 20)))]


def tw_chain(objs: list[Obj], base: int) -> tuple[list[int], list[dict]]:
    """The copper instructions tw_begin + tw_obj write for objs at base, and per object
    {instructions, blocks, full}. Mirrors src/test/blittest.s tw_obj exactly."""
    out: list[int] = []
    hi: list = [None] * 4
    last_w = -1
    info = []
    for o in objs:
        csrc, ent, dst, w, sh, bank, flags = o.record()
        a = ent + 8 * w
        n0 = len(out)
        fast = not flags & 1 and all((p & 0xFFFF) + span < 0x10000 for p, span in
                                     ((a, 160 * w), (ent, 166 * w), (csrc, TW_CDSPAN), (dst, TW_CDSPAN)))
        out.append(COP_WAIT_BLT)
        out.append(mv(R["con0"], (sh << 12) | 0x0FCA))
        if last_w < 0 or sh:
            out.append(mv(R["con1"], sh << 12))
        if last_w < 0:
            out += [mv(R["afwm"], 0xFFFF), mv(R["alwm"], 0)]
        if w != last_w:
            last_w = w
            out += [mv(R["cmod"], LINE - 2 * (w + 1)), mv(R["bmod"], 8 * w - 2), mv(R["amod"], 8 * w - 2),
                    mv(R["dmod"], LINE - 2 * (w + 1))]
        size = mv(R["size"], (16 << 6) | (w + 1))

        def bank_moves(k):
            m = []
            if k == 4:
                m.append(mv(R["con0"], (sh << 12) | 0x0BCA))
                if sh:
                    m.append(mv(R["con1"], 0))
            m.append(mv(R["bdat"], 0xFFFF if (bank >> (k - 4)) & 1 else 0))
            return m
        if fast:
            for i, (reg, ptr) in enumerate((("cpt", csrc), ("bpt", ent), ("apt", a), ("dpt", dst))):
                if hi[i] != ptr >> 16:
                    hi[i] = ptr >> 16
                    out.append(mv(R[reg], ptr >> 16))
                out.append(mv(R[reg] + 2, ptr))
            out.append(size)
            ckpt(out, base)
            for k in range(1, 8):
                out.append(COP_WAIT_BLT)
                if k >= 4:
                    out += bank_moves(k)
                out.append(mv(R["cpt"] + 2, csrc + PROW * k))
                if k < 4:
                    out.append(mv(R["bpt"] + 2, ent + 2 * w * k))
                out += [mv(R["apt"] + 2, a), mv(R["dpt"] + 2, dst + PROW * k), size]
                ckpt(out, base)
        else:
            hi = [None] * 4
            for k in range(8):
                if k:
                    out.append(COP_WAIT_BLT)
                if k >= 4:
                    out += bank_moves(k)
                ptrs = [("cpt", csrc + PROW * k)] + ([("bpt", ent + 2 * w * k)] if k < 4 else []) + \
                       [("apt", a), ("dpt", dst + PROW * k)]
                for reg, ptr in ptrs:
                    out += [mv(R[reg], ptr >> 16), mv(R[reg] + 2, ptr)]
                out.append(size)
                ckpt(out, base)
        info.append({"instructions": len(out) - n0, "full": not fast})
    return out, info


def tw_end(out: list[int], base: int) -> list[int]:
    """T6's chain end: WAIT blitter, COPER, COP2LCL = the end block, WAIT forever."""
    return out + [COP_WAIT_BLT, TRAP_MOVE, mv(R["cop2lcl"], ENDBLK), COP_NEVER]


# ============================================================================ G_E: the M2 engine
# The ported blit engine (src/hal/blit.s) in chain mode on this test's memory. E_* = the M2
# copper page of the chip-RAM map (tools/build/m2map.py); the other addresses are this test's.
sys.path.insert(0, str(ROOT / "tools" / "build"))
import m2map  # noqa: E402

_MAP = m2map.symbols()
E_CH0, E_CH1, E_IDLE, E_RDONE = _MAP["COP_CHAIN0"], _MAP["COP_CHAIN1"], _MAP["COP_IDLE"], _MAP["R_DONE"]
E_LIST_A, E_LIST_B, E_CHAINBYTES = _MAP["COP_LIST_A"], _MAP["COP_LIST_B"], _MAP["COP_CHAIN_BYTES"]
E_ID = 0xE1D0
E6OUT, REF_E, REF_E4 = 0x154000, 0x164000, 0x167000
E7_BIG = 0x090000
ER = {"con0": 0x040, "con1": 0x042, "afwm": 0x044, "alwm": 0x046, "cmod": 0x060, "bmod": 0x062,
      "amod": 0x064, "dmod": 0x066, "bdat": 0x072, "adat": 0x074}
EPT = {"c": 0x048, "b": 0x04C, "a": 0x050, "d": 0x054}
E_SIZE, E_SIZV, E_SIZH, E_COP1LCL, E_COP2LCL, E_COPJMP2 = 0x058, 0x05C, 0x05E, 0x082, 0x086, 0x08A
SHOWN_BITS = {11: "RBF", 4: "COPER", 2: "SOFT"}


@dataclass
class Call:
    """One bq_* call: op 1 copy8 (a0 src, a1 dst, d0 words, d1 lines), 2 cell (a0, a1), 3 compose
    (a0 tile, a1 slot dst, d0 slot width), 4 fill (a1, d0 value, d1 words), 5 object (bo)."""
    op: int
    a0: int = 0
    a1: int = 0
    d0: int = 0
    d1: int = 0
    bo: dict | None = None

    def record(self) -> bytes:
        rec = struct.pack(">HHHHII", self.op, self.d0 & 0xFFFF, self.d1 & 0xFFFF, 0, self.a0, self.a1)
        if self.bo:
            b = self.bo
            rec += struct.pack(">IIIHHHHHHHH", b["slot"], b["dst"], b["csrc"], b["w"], b["h"], b["shift"], b["bank"],
                               b.get("stride", 0), b.get("fwm", 0), b.get("lwm", 0), b.get("flags", 0)) + bytes(4)
        else:
            rec += bytes(32)
        return rec

    def blits(self) -> list[D]:
        """The blits of the call (m2api.i semantics), for the blitter model."""
        if self.op == 1:
            m = PROW - 2 * self.d0
            return [D(0x09F0, apt=self.a0, dpt=self.a1, amod=m & 0xFFFF, dmod=m & 0xFFFF, rows=8 * self.d1,
                      words=self.d0, kind="e_copy8")]
        if self.op == 2:
            return [D(0x09F0, apt=self.a0, dpt=self.a1, amod=0, dmod=PROW - 2, rows=128, words=1, kind="e_cell")]
        if self.op == 3:
            return [D(0x09F0, apt=self.a0, dpt=self.a1, amod=0, dmod=(2 * self.d0 - 2) & 0xFFFF, rows=80, words=1,
                      kind="e_compose")]
        if self.op == 4:
            return [D(0x01F0, adat=self.d0, dpt=self.a1, dmod=0, rows=1, words=self.d1, kind="e_fill")]
        b = self.bo
        w, s, h, sh = b["w"], b.get("stride") or b["w"], b["h"], b["shift"] & 15
        smod, dm = (10 * s - 2 * w - 2) & 0xFFFF, (LINE - 2 * w - 2) & 0xFFFF
        fwm, lwm = (b["fwm"], b["lwm"]) if b.get("flags", 0) & 1 else (0xFFFF, 0)
        out = []
        for k in range(8):
            d = D(0, afwm=fwm, alwm=lwm, apt=b["slot"] + 8 * s, amod=smod, cpt=b["csrc"] + PROW * k, cmod=dm,
                  dpt=b["dst"] + PROW * k, dmod=dm, rows=h, words=w + 1, kind="e_obj")
            if k < 4:
                d.con0, d.con1, d.bpt, d.bmod = (sh << 12) | 0x0FCA, sh << 12, b["slot"] + 2 * s * k, smod
            else:
                d.con0, d.con1 = (sh << 12) | 0x0BCA, 0
                d.bdat = 0xFFFF if (b["bank"] >> (k - 4)) & 1 else 0
            out.append(d)
        return out


class EngineMirror:
    """The copper instructions src/hal/blit.s writes in chain mode (bq_begin at base, the calls,
    bq_end), with its register tracking and low-word pointer rule. Single buffer only."""

    def __init__(self, base: int, chainbytes: int = E_CHAINBYTES):
        self.base, self.lim, self.out, self.st = base, base + chainbytes - 512, [], {}
        self.labels: list[str] = []          # per instruction, for the trap report

    def addr(self) -> int:
        return self.base + 4 * len(self.out)

    def emit(self, v: int, label: str):
        self.out.append(v & 0xFFFFFFFF)
        self.labels.append(label)

    def room(self):
        assert self.addr() <= self.lim, "the mirror models one chain buffer only"

    def qset(self, r: str, v: int):
        if self.st.get(r) != v:
            self.st[r] = v
            self.emit(mv(ER[r], v), f"MOVE {r}")

    def qcon1(self):
        if self.st.get("con1") is None:
            self.st["con1"] = 0
            self.emit(mv(ER["con1"], 0), "MOVE con1")

    def qptr(self, ch: str, start: int, end: int):
        h = EPT[ch]
        if (start ^ end) >> 16:
            self.emit(mv(h, start >> 16), f"MOVE {ch}ptH")
            self.emit(mv(h + 2, start), f"MOVE {ch}ptL")
            self.st["h" + ch] = end >> 16
        else:
            if self.st.get("h" + ch) != start >> 16:
                self.st["h" + ch] = start >> 16
                self.emit(mv(h, start >> 16), f"MOVE {ch}ptH")
            self.emit(mv(h + 2, start), f"MOVE {ch}ptL")

    def wait(self):
        self.emit(COP_WAIT_BLT, "WAIT")

    def ckpt(self):
        self.emit(mv(E_COP2LCL, self.addr() + 4), "checkpoint")

    def qsize(self, rows: int, words: int):
        if rows <= 1024 and words <= 63:
            self.emit(mv(E_SIZE, (rows << 6) | words), "MOVE size")
        else:
            self.emit(mv(E_SIZV, rows), "MOVE sizv")
            self.emit(mv(E_SIZH, words), "MOVE size")
        self.ckpt()

    def ad(self, con0: int, amod: int, dmod: int):
        self.wait()
        self.qset("con0", con0)
        self.qcon1()
        self.qset("afwm", 0xFFFF)
        self.qset("alwm", 0xFFFF)
        self.qset("amod", amod & 0xFFFF)
        self.qset("dmod", dmod & 0xFFFF)

    def e_fill(self, dst: int, val: int, n: int):
        self.wait()
        self.qset("con0", 0x01F0)
        self.qcon1()
        self.qset("afwm", 0xFFFF)
        self.qset("alwm", 0xFFFF)
        self.qset("dmod", 0)
        self.emit(mv(ER["adat"], val), "MOVE adat")
        self.qptr("d", dst, dst + 2 * n)
        self.qsize(1, n)

    def call(self, c: Call):
        self.room()
        if c.op == 1:
            m = PROW - 2 * c.d0
            self.ad(0x09F0, m, m)
            span = LINE * c.d1
            self.qptr("a", c.a0, c.a0 + span)
            self.qptr("d", c.a1, c.a1 + span)
            self.qsize(8 * c.d1, c.d0)
        elif c.op == 2:
            self.ad(0x09F0, 0, PROW - 2)
            self.qptr("a", c.a0, c.a0 + 256)
            self.qptr("d", c.a1, c.a1 + 128 * PROW)
            self.emit(mv(E_SIZE, (128 << 6) | 1), "MOVE size")
            self.ckpt()
        elif c.op == 3:
            self.ad(0x09F0, 0, 2 * c.d0 - 2)
            self.qptr("a", c.a0, c.a0 + 160)
            self.qptr("d", c.a1, c.a1 + 160 * c.d0)
            self.emit(mv(E_SIZE, (80 << 6) | 1), "MOVE size")
            self.ckpt()
        elif c.op == 4:
            self.e_fill(c.a1, c.d0, c.d1)
        else:
            self.obj(c.bo)

    def obj(self, b: dict):
        w, s, h, sh = b["w"], b.get("stride") or b["w"], b["h"], b["shift"] & 15
        smod, dm, n = (10 * s - 2 * w - 2) & 0xFFFF, (LINE - 2 * w - 2) & 0xFFFF, w + 1
        fwm, lwm = (b["fwm"], b["lwm"]) if b.get("flags", 0) & 1 else (0xFFFF, 0)
        self.wait()
        self.qset("con0", (sh << 12) | 0x0FCA)
        self.qset("con1", sh << 12)
        self.qset("afwm", fwm)
        self.qset("alwm", lwm)
        self.qset("cmod", dm)
        self.qset("bmod", smod)
        self.qset("amod", smod)
        self.qset("dmod", dm)
        slot, csrc, dst = b["slot"], b["csrc"], b["dst"]
        a = slot + 8 * s
        sspan, cspan = 10 * s * h, LINE * h
        size = mv(E_SIZE, ((h << 6) | n) & 0xFFFF)
        fast = not ((a + sspan) ^ slot) >> 16 and not ((csrc + cspan + 7 * PROW) ^ csrc) >> 16 \
            and not ((dst + cspan + 7 * PROW) ^ dst) >> 16
        acd = (sh << 12) | 0x0BCA

        def plane4():
            self.emit(mv(ER["con0"], acd), "MOVE con0")
            self.st["con0"] = acd
            if self.st.get("con1") != 0:
                self.st["con1"] = 0
                self.emit(mv(ER["con1"], 0), "MOVE con1")
        if fast:
            for ch, p in (("c", csrc), ("b", slot), ("a", a), ("d", dst)):
                if self.st.get("h" + ch) != p >> 16:
                    self.st["h" + ch] = p >> 16
                    self.emit(mv(EPT[ch], p >> 16), f"MOVE {ch}ptH")
                self.emit(mv(EPT[ch] + 2, p), f"MOVE {ch}ptL")
            self.emit(size, "MOVE size")
            self.ckpt()
            c, bp, d = csrc & 0xFFFF, slot & 0xFFFF, dst & 0xFFFF
            for _k in range(1, 4):
                c, bp, d = (c + PROW) & 0xFFFF, (bp + 2 * s) & 0xFFFF, (d + PROW) & 0xFFFF
                self.wait()
                for ch, p in (("c", c), ("b", bp), ("a", a), ("d", d)):
                    self.emit(mv(EPT[ch] + 2, p), f"MOVE {ch}ptL")
                self.emit(size, "MOVE size")
                self.ckpt()
            self.wait()
            plane4()
            for k in range(4, 8):
                if k > 4:
                    self.wait()
                c, d = (c + PROW) & 0xFFFF, (d + PROW) & 0xFFFF
                self.emit(mv(ER["bdat"], 0xFFFF if (b["bank"] >> (k - 4)) & 1 else 0), "MOVE bdat")
                for ch, p in (("c", c), ("a", a), ("d", d)):
                    self.emit(mv(EPT[ch] + 2, p), f"MOVE {ch}ptL")
                self.emit(size, "MOVE size")
                self.ckpt()
        else:
            c, bp, d = csrc, slot, dst
            for k in range(8):
                if k:
                    self.wait()
                    if k == 4:
                        plane4()
                if k >= 4:
                    self.emit(mv(ER["bdat"], 0xFFFF if (b["bank"] >> (k - 4)) & 1 else 0), "MOVE bdat")
                ptrs = [("c", c)] + ([("b", bp)] if k < 4 else []) + [("a", a), ("d", d)]
                for ch, p in ptrs:
                    self.emit(mv(EPT[ch], p >> 16), f"MOVE {ch}ptH")
                    self.emit(mv(EPT[ch] + 2, p), f"MOVE {ch}ptL")
                self.emit(size, "MOVE size")
                self.ckpt()
                c, d = c + PROW, d + PROW
                if k < 4:
                    bp += 2 * s
            self.st["ha"] = (a + sspan) >> 16
            self.st["hb"] = (slot + 6 * s + sspan) >> 16
            self.st["hc"] = (csrc + 7 * PROW + cspan) >> 16
            self.st["hd"] = (dst + 7 * PROW + cspan) >> 16

    def end(self, list_addr: int, tag: int):
        self.room()
        self.e_fill(E_RDONE, tag, 1)
        self.wait()
        if list_addr:
            self.emit(mv(E_COP1LCL, list_addr), "MOVE cop1lcl")
        self.emit(mv(E_COP2LCL, E_IDLE), "MOVE cop2lcl idle")
        self.emit(mv(E_COPJMP2, 0), "MOVE copjmp2")


def engine_chain(calls: list[Call], base: int, list_addr: int = 0) -> EngineMirror:
    em = EngineMirror(base)
    for c in calls:
        em.call(c)
    em.end(list_addr, E_ID)
    return em


def calls_blits(calls: list[Call]) -> list[D]:
    return assign_masks([d for c in calls for d in c.blits()])


def e_obj(slot: int, w: int, x: int, y: int, bank: int, c_base: int = WORK, h: int = 16, **kw) -> Call:
    xb = (x >> 4) * 2
    dst = scr(WORK, y, 0, xb)
    return Call(5, bo={"slot": slot, "dst": dst, "csrc": scr(c_base, y, 0, xb), "w": w, "h": h, "shift": x & 15,
                       "bank": bank, **kw})


def calls_e() -> list[Call]:
    """The mixed render of E0-E3: the blits of chainC as engine calls, plus a masked object,
    a narrower view of a slot (stride), a fill and a copy that run into page $04 (the copy
    ends exactly at the page boundary). Kept under about 9,000 CCK on the copper, so the E1/E2
    sweeps cover all of it and every timing difference stays under fixd's 12,939 CCK."""
    return [Call(1, CLEAN + LINE + 8, WORK + LINE + 8, 3, 8),
            Call(2, CELL, WORK + 2 * LINE + 20),
            Call(3, TILE, SLOT, 2), Call(3, TILE, SLOT + 2, 2),
            e_obj(SLOT, 2, 70, 2, 0b1011, h=8),
            e_obj(OBJ2, 2, 171, 3, 0, c_base=CLEAN, h=4),
            Call(4, a1=WORK + 12 * LINE, d0=0x5A3C, d1=48),
            e_obj(OBJ3, 3, 81, 1, 0b0101, h=8),
            e_obj(OBJ2, 2, 40, 0, 0b1100, h=8, fwm=0x3FFF, lwm=0, flags=1),
            e_obj(OBJ2, 1, 200, 2, 0b0110, h=8, stride=2),
            Call(2, CELL, WORK + 3 * LINE + 40),
            Call(1, CLEAN + 14 * LINE + 4, WORK + 14 * LINE + 4, 4, 6),
            Call(4, a1=WORK + 19 * LINE + 100, d0=0xC3A5, d1=300)]


def calls_e4(n: int = 80, seed: int = 79) -> list[Call]:
    """A long random render for the frame-schedule test E4 (about 300 blocks)."""
    rng = random.Random(seed)
    out: list[Call] = [Call(3, TILE, SLOT, 2), Call(3, TILE, SLOT + 2, 2)]
    while len(out) < n:
        t = rng.random()
        y = rng.randrange(0, 4)
        if t < 0.15:
            w = rng.randrange(1, 5)
            xw = rng.randrange(0, 24 - w)
            out.append(Call(1, CLEAN + y * LINE + 2 * xw, WORK + y * LINE + 2 * xw, w, rng.randrange(1, 17)))
        elif t < 0.25:
            out.append(Call(2, CELL, WORK + y * LINE + 2 * rng.randrange(0, 24)))
        elif t < 0.33:
            out.append(Call(4, a1=WORK + rng.randrange(0, 16) * LINE + 2 * rng.randrange(0, 24),
                            d0=rng.getrandbits(16), d1=rng.randrange(1, 40)))
        else:
            ent, w = rng.choice([(OBJ2, 2), (OBJ3, 3), (SLOT, 2)])
            out.append(e_obj(ent, w, rng.randrange(0, 16 * (24 - w - 1)), y, rng.randrange(16),
                             c_base=CLEAN if rng.random() < 0.2 else WORK))
    return out


E5_N = 24


def e_lists() -> list[tuple[str, list[Call]]]:
    """E5/E6: object lists (S one width, M two widths, X mixed with 2 objects running into page
    $04) and R, a render in the block order of m2-design 8.3 (restores, cells, compose,
    objects, fills; 9 restores, three at page $04, and 17 composes: lists of the game's lengths
    8 and 16 with --lists)."""
    def objs(seed, ents, cross=()):
        rng = random.Random(seed)
        out = []
        for i in range(E5_N):
            ent, w = rng.choice(ents)
            y = 5 if i in cross else rng.randrange(0, 4)
            out.append(e_obj(ent, w, rng.randrange(0, 16 * (24 - w - 1)), y, rng.randrange(16),
                             c_base=CLEAN if rng.random() < 0.2 else WORK))
        return out
    mix = [(OBJ2, 2), (OBJ3, 3), (SLOT, 2)]
    rng = random.Random(15)
    # 9 restores (SPR_RL_N = 8 and one); WORK row 20 is $040000: rows 19-20 run across it, rows
    # 20-21 lie in page $04 between rectangles in page $03, rows 14-19 at x 20-23 end exactly at it
    r = [Call(1, CLEAN + y * LINE + 2 * x, WORK + y * LINE + 2 * x, w, h) for x, y, w, h in
         ((2, 0, 3, 16), (8, 1, 4, 16), (6, 19, 4, 2), (14, 2, 3, 16), (12, 20, 3, 2), (18, 3, 2, 16),
          (20, 14, 4, 6), (5, 1, 2, 16), (11, 0, 3, 16))]
    r += [Call(2, CELL, WORK + rng.randrange(0, 4) * LINE + 2 * rng.randrange(0, 24)) for _ in range(4)]
    r += [Call(3, TILE, SLOT + 2 * (i & 1), 2) for i in range(17)]     # SPR_CMP_N = 16 pieces and one
    r += objs(16, mix)[:10]
    r += [Call(4, a1=WORK + 8 * LINE, d0=0x1234, d1=24), Call(4, a1=WORK + 9 * LINE + 6, d0=0x4321, d1=12)]
    return [("S: objects, one width (W = 2)", objs(11, [(OBJ2, 2), (SLOT, 2)])),
            ("M: objects, widths 2 and 3", objs(12, mix)),
            ("X: objects, 2 run into page $04", objs(14, mix, cross=(5, 20))),
            ("R: a render (restores, cells, compose, objects, fills)", r)]


def e_tformats() -> list[tuple[int, str, list[Call], list[Call]]]:
    """E7: (id, name, 48 calls of one kind, one call with the same blit words and mode; objects:
    12 objects against one, so that the chain stays within one frame)."""
    big = E7_BIG
    c8 = [Call(1, SRC + 2 * (i & 7), big + LINE * i, 3, 1) for i in range(48)]
    alt = [Call(1, SRC + 2 * (i & 7), big + LINE * i, 3 if i & 1 else 2, 1) for i in range(48)]
    cel = [Call(2, CELL, big + 2 * i) for i in range(48)]
    fil = [Call(4, a1=big + 40 * i, d0=0x55AA, d1=20) for i in range(48)]
    obj = [Call(5, bo={"slot": OBJ2, "dst": big + 2 * (i % 20), "csrc": big + 2 * (i % 20), "w": 2, "h": 16,
                       "shift": i & 15, "bank": i & 15}) for i in range(12)]   # 12 x ~2k CCK: one frame
    return [(0, "AD copy, same width (bq_copy8 3 words x 1 line)", c8, [Call(1, SRC, big, 3, 48)]),
            (1, "AD copy, widths 3 and 2 alternating (modulos change)", alt, [Call(1, SRC, big, 5, 24)]),
            (2, "AD cell (bq_cell)", cel, [Call(1, SRC, big, 2, 384)]),
            (3, "D fill, 20 words (bq_fill)", fil, [Call(4, a1=big, d0=0x55AA, d1=960)]),
            (4, "object, W = 2, H = 16 (bq_object, 8 blocks)", obj, obj[:1])]


def fmt_calls(label: str, calls: list[Call]) -> str:
    out = [f"{label}:"]
    for c in calls:
        out.append("\tdc.b\t" + ",".join(f"${x:02X}" for x in c.record()))
    out.append("\tdc.w\t0,0")
    return "\n".join(out) + "\n"


def e_include() -> str:
    out = ["\tcnop\t0,4\n", fmt_calls("callsE", calls_e()), "\tcnop\t0,4\n", fmt_calls("callsE4", calls_e4())]
    el = e_lists()
    out.append("\tcnop\t0,4\nelists:\n" + "".join(f"\tdc.l\tel{i}\n\tdc.w\t{len(c)},0\n" for i, (_n, c) in enumerate(el))
               + "\tdc.l\t0,0\n")
    for i, (_n, c) in enumerate(el):
        out.append("\tcnop\t0,4\n" + fmt_calls(f"el{i}", c))
    tf = e_tformats()
    out.append("\tcnop\t0,4\netfmts:\t" + "".join(f"dc.l\tetf{f[0]}\n\t" for f in tf) + "dc.l\t0\n")
    for fid, _name, small, big in tf:
        out.append(f"\tcnop\t0,4\netf{fid}:\tdc.w\t{fid},0\n\tdc.l\tetf{fid}s,etf{fid}b\n")
        out.append("\tcnop\t0,4\n" + fmt_calls(f"etf{fid}s", small))
        out.append("\tcnop\t0,4\n" + fmt_calls(f"etf{fid}b", big))
    return "".join(out)


E_KMAX_ALL = 32000           # delay steps of the E1/E2 sweeps (16-bit counter): about 7,400-10,900 CCK
                             # (0.23-0.34 CCK per step), past the end of the callsE chain (about 8,000)


def e_est() -> int:
    lst = calls_blits(calls_e())
    return int(sum(d.est_cck() for d in lst) + 45 * len(lst))


# ---- checks of G_E and G_M
def raw_line_h(raw: int) -> tuple[int, int]:
    """Line and hpos of a single move.l read of VPOSR/VHPOSR. Across 312 -> 0 such a read
    can return line 256 (V8 from before, V7-V0 after): line 256 early in the line is line 0."""
    ln, h = (raw >> 8) & 0x1FF, raw & 0xFF
    if ln == 256 and h < 40:
        ln = 0
    return ln, h


def check_e(job, ram, rec, data, rep) -> list[str]:
    """G_E records in payload order: E0; then the E1/E2 sweep rows (e_kinds); the E3 trap rows
    (e_parts bit 0); the E4 header and runs (bit 1); E5, E6, E7 (bits 2, 3). Sweep and trap
    rows have no tag (their first word is a counter), so they are taken by position."""
    errs: list[str] = []
    ce = calls_e()
    model, _z = model_ref(data, calls_blits(ce))
    mm = ref_check(ram, REF_E, model)
    rep["direct_ref_vs_model_mismatch_longs"] = mm
    if mm:
        errs.append(f"callsE direct-mode reference differs from the model in {mm} longs")
    em = engine_chain(ce, E_CH0)
    if not rec or rec[0][:2] != b"E0":
        return errs + ["no E0 record"]
    _, mis, nbytes, cs, to, cck = struct.unpack(">HHIIHH", rec[0])
    ok = nbytes == 4 * len(em.out) and cs == csum(em.out)
    rep["e0"] = {"chain_bytes": nbytes, "mirror_bytes": 4 * len(em.out), "chain_exact": ok,
                 "instructions": len(em.out), "blits": len(calls_blits(ce)), "calls": len(ce),
                 "unpaused_mismatch_longs": mis, "timeout": to, "unpaused_chain_cck": cck}
    if cck >= WRAP_SHORT - 2000:
        errs.append(f"E0: the chain takes {cck} CCK: too long for the E1/E2 sweeps' timing correction")
    if not ok or mis or to:
        errs.append(f"E0: chain exact {ok}, unpaused mismatch {mis}, timeout {to}")
    pos = 1
    for kind, label in ((1, "e1_blten_toggle"), (2, "e2_copper_restart")):
        if not job.get("e_kinds", 0) & kind:
            continue
        n = (job["e_kmax"] - job["e_kmin"]) // job["e_kstep"] + 1
        rs = rec[pos:pos + n]
        pos += n
        a = analyse_sweep(rs, e_est())
        a["kind_ok"] = all((u16(r, 14) >> 12) == kind for r in rs)
        # timing records that are still out of range after the beam-tear correction: reported,
        # not failed (the results are checked by the mismatch count; the only case seen is the
        # first restart of a job, before the chain's first blit, see docs/hal.md 13.2)
        a["timing_outliers"] = [list(struct.unpack(">8H", r)) for r in rs
                                if max(fixd(u16(r, 2)), fixd(u16(r, 4))) >= WRAP_SHORT]
        rep.setdefault(label, {})[job["name"]] = a
        if len(rs) != n or not a["kind_ok"]:
            errs.append(f"{label}: {len(rs)} sweep records, expected {n}")
        if len(a["timing_outliers"]) > 1:
            errs.append(f"{label}: {len(a['timing_outliers'])} timing records still >= {WRAP_SHORT} CCK after "
                        f"the correction")
        if a["mismatching_runs"]:
            errs.append(f"{label}: {a['mismatching_runs']} runs differ from the reference")
    if job.get("e_parts", 0) & 1:
        n_instr = len(em.out)
        rows = [struct.unpack(">8H", r) for r in rec[pos:pos + 2 * n_instr]]
        pos += 2 * n_instr
        by: dict[str, list[int]] = {}
        for n, _j, v, m, to, s, _li, _ in rows:
            lab = "before " + (em.labels[n] if n < n_instr else "?")
            e = by.setdefault(lab, [0, 0, 0, 0])
            e[0] += 1
            e[1] += bool(m)
            e[2] += bool(to)
            e[3] += bits(s, 14)
        d = {"runs": len(rows), "expected_runs": 2 * n_instr, "instructions": n_instr,
             "every_gap": sorted({r[0] for r in rows}) == list(range(n_instr)),
             "mismatching_runs": sum(1 for r in rows if r[3]), "timeouts": sum(1 for r in rows if r[4]),
             "by_gap": {k: {"runs": v[0], "mismatch": v[1], "timeouts": v[2], "blitter_busy_at_trap": v[3]}
                        for k, v in sorted(by.items())}}
        rep["e3_traps"] = d
        if len(rows) != 2 * n_instr or not d["every_gap"] or d["mismatching_runs"] or d["timeouts"]:
            errs.append(f"E3: {len(rows)} runs (expected {2 * n_instr}), {d['mismatching_runs']} mismatching, "
                        f"{d['timeouts']} timeouts")
    if job.get("e_parts", 0) & 2:
        c4 = calls_e4()
        m4, _ = model_ref(data, calls_blits(c4))
        mm4 = ref_check(ram, REF_E4, m4)
        hdr = struct.unpack(">4HII", rec[pos])
        rows = [struct.unpack(">8H", r) for r in rec[pos + 1:pos + 1 + C4_NR]]
        pos += 1 + C4_NR
        emb = engine_chain(c4, E_CH0, E_LIST_B)
        bit = hdr[3]
        d = {"shown_bit": f"INTREQ bit {bit} ({SHOWN_BITS.get(bit, '?')})", "ref_vs_model_mismatch_longs": mm4,
             "unpaused_mismatch_longs": hdr[1], "chain_bytes": hdr[4], "mirror_bytes": 4 * len(emb.out),
             "chain_exact_size": hdr[4] == 4 * len(emb.out), "blocks": len(calls_blits(c4)) + 1,
             "blit_words": sum(x.rows * x.words for x in calls_blits(c4)), "runs": len(rows),
             "mismatching_runs": sum(1 for r in rows if r[2]), "timeouts": sum(1 for r in rows if r[6]),
             "frames_per_run": [min((r[1] for r in rows), default=0), max((r[1] for r in rows), default=0)],
             "late_swap_frames": sum(r[4] for r in rows),
             "bit_ok_at_line2": sum(1 for i, r in enumerate(rows) if bits(r[3], bit) == (1 - (i & 1))),
             "bit_new_at_vertb_entry": sum(1 for i, r in enumerate(rows) if bits(r[5], bit) == (1 - (i & 1)))}
        rep.setdefault("e4_frames", {})[job["name"]] = d
        if rec[pos - 1 - C4_NR][:2] != b"E4" or mm4 or hdr[1] or d["mismatching_runs"] or d["timeouts"] \
                or not d["chain_exact_size"] or d["bit_ok_at_line2"] != len(rows) or len(rows) != C4_NR:
            errs.append(f"E4: {d}")
    el = e_lists()
    rest = rec[pos:]
    for r in rest:
        tagr = r[:2]
        if tagr == b"E5":
            _, lc, n, nbytes, dt, cs = struct.unpack(">4HII", r)
            li, cond = lc & 0xFF, lc >> 8
            name, calls = el[li]
            em5 = engine_chain(calls[:n], E_CH1)
            ok = cs == csum(em5.out) and nbytes == (4 * len(em5.out)) & 0xFFFF
            nobj = sum(1 for c in calls[:n] if c.op == 5)
            rep.setdefault("e5_write", []).append({
                "list": li, "name": name, "cond": T4_CONDS[cond], "calls": n, "objects": nobj, "bytes": nbytes,
                "instructions": len(em5.out), "blocks": len(calls_blits(calls[:n])) + 1, "cck": dt,
                "cck_per_call": round(dt / n, 1), "cck_per_object": round(dt / n, 1) if nobj == n else None,
                "cck_per_instruction": round(dt / len(em5.out), 2), "output_exact": ok})
            if not ok:
                errs.append(f"E5 list {li} cond {cond}: output differs from the mirror")
        elif tagr == b"E6":
            _, li, to, n, nbytes, cs = struct.unpack(">4HII", r)
            name, calls = el[li]
            em6 = engine_chain(calls, E_CH0)
            ok = cs == csum(em6.out) and nbytes == 4 * len(em6.out)
            m6, _ = model_ref(data, calls_blits(calls))
            mm6 = ref_check(ram, E6OUT + 0x4000 * li, m6)
            full = sum(1 for c in calls if c.op == 5 and not _e_fast(c.bo))
            rep.setdefault("e6_end_to_end", []).append({
                "list": li, "name": name, "calls": n, "chain_bytes": nbytes, "chain_exact": ok,
                "work_mismatch_longs": mm6, "timeout": to, "objects_with_full_pointers": full,
                "instructions_per_object": _e_obj_instr(calls)})
            if not ok or mm6 or to:
                errs.append(f"E6 list {li}: chain exact {ok}, WORK differs in {mm6} longs, timeout {to}")
        elif tagr == b"E7":
            _, fid, dn, db, line, _z = struct.unpack(">HHIIHH", r)
            _id, name, small, big = {f[0]: f for f in e_tformats()}[fid]
            per = _e_block_instr(small)
            rep.setdefault("e7_idle", []).append({
                "id": fid, "format": name, "start_line": line, "cck_48": dn, "cck_big": db,
                "cck_per_block_or_object": round((dn - db) / (len(small) - 1), 1),
                "instructions_per_call_steady": per[2] if len(per) > 2 else None,
                "words_per_call": sum(x.rows * x.words for x in small[1].blits())})
        else:
            errs.append(f"unexpected G_E record {r!r}")
    return errs


def _e_fast(b: dict) -> bool:
    w, s, h = b["w"], b.get("stride") or b["w"], b["h"]
    a = b["slot"] + 8 * s
    return not ((a + 10 * s * h) ^ b["slot"]) >> 16 and all(
        not ((p + LINE * h + 7 * PROW) ^ p) >> 16 for p in (b["csrc"], b["dst"]))


def _e_block_instr(calls: list[Call]) -> list[int]:
    em = EngineMirror(E_CH0)
    out = []
    for c in calls:
        n0 = len(em.out)
        em.call(c)
        out.append(len(em.out) - n0)
    return out


def _e_obj_instr(calls: list[Call]) -> dict:
    n = [k for c, k in zip(calls, _e_block_instr(calls)) if c.op == 5]
    return {"mean": round(sum(n) / len(n), 1), "min": min(n), "max": max(n), "first": n[0]} if n else {}


def check_m(job, ram, rec, data, rep) -> list[str]:
    errs: list[str] = []
    bit = job.get("e_bit", 11)
    land: dict[int, list] = {}
    entry: dict[int, list] = {}
    for r in rec:
        if r[:2] == b"M1":
            _, var, b, fr, raw0, raw1 = struct.unpack(">4HII", r)
            land.setdefault(var, []).append((raw_line_h(raw0), raw_line_h(raw1)))
        elif r[:2] == b"M2":
            _, cpu, seen, fr, raw, _z = struct.unpack(">4HII", r)
            entry.setdefault(cpu, []).append((raw_line_h(raw), seen, fr))
    d = {"bit": f"INTREQ bit {bit} ({SHOWN_BITS.get(bit, '?')})"}
    names = {0: "MOVE INTREQ first", 1: "MOVE INTREQ second (after MOVE DMACON): the M2 display list",
             2: "second, then a 256-colour palette load"}
    lands = {}
    for var, rows in sorted(land.items()):
        # The V counter steps a moment after a line starts, so the first CCKs of a line read as the line before:
        # a read on the frame's last line (312: the test's frames have 313 lines) at an hpos below that of the read
        # before it (on that line) is on line 0. Only that line: the same pattern on line 311 would be line 312.
        wrap = [(p0, p1) for p0, p1 in rows if p1[0] == p0[0] == 312 and p1[1] < p0[1]]
        rows = [(p0, (0, p1[1]) if (p0, p1) in wrap else p1) for p0, p1 in rows]
        at = [h for (_l0, _h0), (l1, h) in rows if l1 == 0]
        before = [h0 for (l0, h0), (l1, _h) in rows if l0 == 0 and l1 == 0]
        other = [(l1, h) for _x, (l1, h) in rows if l1 != 0]
        lands[var] = max(at) if at else None
        d[f"land_{var}"] = {"list": names[var], "frames": len(rows), "line0_hpos_first_seen": [min(at), max(at)] if at else None,
                            "hpos_read_before": [min(before), max(before)] if before else None,
                            "changes_not_on_line0": other[:4], "reads_at_frame_wrap": wrap[:4]}
        if other:
            errs.append(f"G_M variant {var}: bit changed outside line 0: {other[:4]}")
    for cpu, rows in sorted(entry.items()):
        hs = [h for (ln, h), _s, _f in rows if ln == 0]
        nl = [(ln, h) for (ln, h), _s, _f in rows if ln != 0]
        ok = sum(1 for (_lh, s, f) in rows if s == (f & 1))
        d[f"entry_{['stop', 'loop'][cpu]}"] = {
            "frames": len(rows), "line0_hpos": [min(hs), max(hs)] if hs else None, "not_line0": nl[:4],
            "bit_read_in_handler_new": ok,
            "margin_cck_vs_variant1": (min(hs) - lands[1]) if hs and lands.get(1) is not None else None}
    rep.setdefault("margin", {})[job["name"]] = d
    return errs


# ============================================================================ include writer
def fmt_desc(d: D) -> str:
    sv, sh, fl = d.size()
    fl |= d.lo << 1
    w = [d.mask] + [getattr(d, r) & 0xFFFF for r in REGS]
    return (f"\tdc.w\t{','.join(f'${v:04x}' for v in w)}\n"
            f"\tdc.l\t{','.join(f'${getattr(d, p):06x}' for p in PTRS)}\n"
            f"\tdc.w\t${sv:04x},${sh:04x},${fl:04x},0\t; {d.kind}\n")


def fmt_list(label: str, lst: list[D]) -> str:
    return f"{label}:\tdc.w\t{len(lst)}\n" + "".join(fmt_desc(d) for d in lst)


@dataclass
class Job:
    name: str
    groups: int
    ptests: list[int] = field(default_factory=list)
    c_kinds: int = 3
    c_kmin: int = 0
    c_kmax: int = 0
    c_kstep: int = 2
    q_mmin: int = 0
    q_mmax: int = 0x7FFF
    max_frames: int = 30000
    e_kinds: int = 0        # G_E: bit 0 E1 (BLTEN toggles), bit 1 E2 (copper restarts)
    e_parts: int = 0        # G_E: bit 0 E3 traps, 1 E4 frames, 2 E5/E6 writer, 3 E7 idle
    e_kmin: int = 0
    e_kmax: int = 0
    e_kstep: int = 2
    e_bit: int = 11         # G_E E4 / G_M: the shown-buffer bit (11 RBF, 4 COPER, 2 SOFT)


def p_ref(i: int) -> int:
    return REFS + REFSTR * (2 + i)


def write_include(job: Job, jd: Path, c4: tuple[int, int]) -> None:
    out = ["; generated by tools/amiga/blittest.py - synthetic test tables, do not edit\n"]
    pts = p_tests()
    out.append("ptests:\t" + "".join(f"dc.l\tpt{i}\n\t" for i in job.ptests) + "dc.l\t0\n")
    for i in job.ptests:
        name, pre, tgt, step = pts[i]
        lst = assign_masks(pre + [tgt])
        kmax = int(tgt.est_cck() * 1.4 / DLY_CCK) + 40
        qmax = int(tgt.est_cck() * 1.4 / 2) + 10
        out.append(f"pt{i}:\tdc.w\t{kmax},{step},{len(lst)},{qmax}\t; {name}\n\tdc.l\t${p_ref(i):06x}\n")
        out += [fmt_desc(d) for d in lst]
    out.append(fmt_list("chainC", chain_c()))
    out.append(fmt_list("chainCf", chain_c(False)))
    out.append(fmt_list("chainL", chain_l()))
    nr, nf = c4
    out.append("c4sched:\n")
    for run in c4_schedule(nr, nf):
        out.append("\tdc.w\t" + ",".join(f"{a},{b},{c},{d}" for a, b, c, d in run) + "\n")
    tf = t_formats()
    out.append("tfmts:\t" + "".join(f"dc.l\ttf{f[0]}\n\t" for f in tf) + "dc.l\t0\n")
    for fid, name, small, big, flags in tf:
        out.append(f"tf{fid}:\tdc.w\t{fid},{flags}\n\tdc.l\ttf{fid}s,tf{fid}b\t; {name}\n")
        out.append(fmt_list(f"tf{fid}s", small))
        out.append(fmt_list(f"tf{fid}b", big))
    out.append("tempty:\tdc.w\t0\n")
    pre, small, big = t_fast()
    out.append("tfast_pre:\n" + fmt_desc(pre))
    out.append(f"tfast_small:\tdc.w\t{len(small)}\n")
    for e in small:
        out.append("\tdc.l\t" + ",".join(f"${v:08x}" for v in e[:5]) + f"\n\tdc.w\t${e[5]:04x},0\n")
    out.append("tfast_big:\tdc.w\t1\n\tdc.l\t" + ",".join(f"${v:08x}" for v in big[:5]) +
               f"\n\tdc.w\t${big[5]:04x},0\n")
    rm = r_modes()
    out.append("rmodes:\t" + "".join(f"dc.l\trm{i},{w}\n\t" for i, (_n, _d, w) in enumerate(rm)) + "dc.l\t0\n")
    for i, (name, d, _w) in enumerate(rm):
        out.append(f"rm{i}:\n" + fmt_desc(d))
    out.append("cal_hog:\n" + fmt_desc(cal_hog()))
    out.append("\tcnop\t0,4\ntobjs:\n" + "".join(f"\tdc.l\ttol{i}\n\tdc.w\t{len(o)},0\n"
                                                  for i, (_n, o) in enumerate(tobj_lists())) + "\tdc.l\t0\n")
    for i, (_n, objs) in enumerate(tobj_lists()):
        out.append(f"tol{i}:\n" + "".join(f"\tdc.l\t${r[0]:06x},${r[1]:06x},${r[2]:06x}\n"
                                          f"\tdc.b\t{r[3]},{r[4]},{r[5]},{r[6]}\n" for r in map(Obj.record, objs)))
    out.append("tw_wtab:\n" + "".join("\tdc.w\t" + ",".join(f"${v & 0xFFFF:04x}" for v in tw_row(w)) + "\n"
                                      for w in range(16)))
    out.append(e_include())
    out.append("\tcnop\t0,4\nblobtab:\n\tdc.l\tblob_prist,$%06x,%d\n\tdc.l\tblob_clean,$%06x,8192\n"
               "\tdc.l\tblob_src,$%06x,8192\n\tdc.l\t0\n" % (PRIST, WORKSZ, CLEAN, SRC))
    out.append("\tcnop\t0,4\nblob_prist:\tincbin\t\"prist.bin\"\nblob_clean:\tincbin\t\"clean.bin\"\n"
               "blob_src:\tincbin\t\"src.bin\"\n")
    (jd / "blittest_data.i").write_text("".join(out))


# ============================================================================ build and run
C4_NR, C4_NF = 256, 8
DLY_CCK = 0.23                         # CCK per delay step k while a blit runs (G_CAL kind 1:
                                       # 0.23-0.4; idle 0.34): sweeps are sized for the slow case


def chain_c_est() -> int:
    lst = chain_c()
    return int(sum(d.est_cck() for d in lst) + 60 * len(lst))


def make_jobs(quick: bool) -> list[Job]:
    ckmax = int(chain_c_est() * 1.35 / DLY_CCK) + 100
    if quick:
        return [Job("cal", 1 << 0), Job("p_small", 1 << 1, ptests=[2, 11, 12]),
                Job("c_quick", 1 << 2, c_kmax=ckmax, c_kstep=37),
                Job("c3", 1 << 3), Job("c4", 1 << 4), Job("trd", (1 << 5) | (1 << 6) | (1 << 7))] + e_jobs(True)
    jobs = [Job("cal", 1 << 0),
            Job("p_a", 1 << 1, ptests=[0, 11]),
            Job("p_b", 1 << 1, ptests=[1, 2]),
            Job("p_c", 1 << 1, ptests=[3, 4]),
            Job("p_d", 1 << 1, ptests=[5, 6, 12]),
            Job("p_e", 1 << 1, ptests=[7, 8]),
            Job("p_f", 1 << 1, ptests=[9, 10]),
            Job("p_g", 1 << 1, ptests=[13]),
            Job("c3", 1 << 3), Job("c4", 1 << 4), Job("trd", (1 << 5) | (1 << 6) | (1 << 7)),
            Job("q_a", 1 << 8, ptests=[0, 1, 2, 3, 4, 11]),
            Job("q_b", 1 << 8, ptests=[5, 6, 7, 8, 9, 10, 12]),
            Job("q_c", 1 << 8, ptests=[13])]
    nsplit = 6
    step = ((ckmax // nsplit) + 1) & ~1
    for kind in (1, 2):
        for i in range(nsplit):
            lo, hi = i * step, min((i + 1) * step - 2, ckmax)
            jobs.append(Job(f"c{kind}_{i}", 1 << 2, c_kinds=kind, c_kmin=lo, c_kmax=hi))
    return jobs + e_jobs(False)


def e_jobs(quick: bool) -> list[Job]:
    """G_E (the M2 engine) and G_M (shown-buffer margin) jobs."""
    ekmax = E_KMAX_ALL
    ge, gm = 1 << 9, 1 << 10
    if quick:
        return [Job("e_quick", ge, e_kinds=3, e_kmax=ekmax, e_kstep=41, e_parts=8),
                Job("e4", ge, e_parts=2), Job("m", gm)]
    jobs = [Job("e3", ge, e_parts=1), Job("e5", ge, e_parts=4 | 8)]
    jobs += [Job(f"e4_{SHOWN_BITS[b].lower()}", ge, e_parts=2, e_bit=b) for b in (11, 4, 2)]
    jobs += [Job(f"m_{SHOWN_BITS[b].lower()}", gm, e_bit=b) for b in (11, 4, 2)]
    nsplit = 4
    step = ((ekmax // nsplit) + 1) & ~1
    for kind in (1, 2):
        for i in range(nsplit):
            lo, hi = i * step, min((i + 1) * step - 2, ekmax)
            jobs.append(Job(f"e{kind}_{i}", ge, e_kinds=kind, e_kmin=lo, e_kmax=hi))
    return jobs


def build_job(job: Job, data: dict[str, bytes]) -> Path:
    jd = OUT / job.name
    jd.mkdir(parents=True, exist_ok=True)
    for k, v in data.items():
        (jd / f"{k}.bin").write_bytes(v)
    write_include(job, jd, (C4_NR, C4_NF))
    boot = OUT / "boot.bin"                # (this test's own copy: no shared build/amiga path)
    if not boot.exists() or boot.stat().st_mtime < (ROOT / "src/boot/boot.s").stat().st_mtime:
        subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-o", str(boot),
                        str(ROOT / "src/boot/boot.s")], check=True)
    defs = (["-DBT_LISTS=1"] if LISTS else []) + [f"-DGROUPS={job.groups}", f"-DC_KINDS={job.c_kinds}", f"-DC_KMIN={job.c_kmin}",
            f"-DC_KMAX={job.c_kmax}", f"-DC_KSTEP={job.c_kstep}", f"-DC4_NR={C4_NR}", f"-DC4_NF={C4_NF}",
            f"-DQ_MMIN={job.q_mmin}", f"-DQ_MMAX={job.q_mmax}", f"-DE_KINDS={job.e_kinds}",
            f"-DE_PARTS={job.e_parts}", f"-DE_KMIN={job.e_kmin}", f"-DE_KMAX={job.e_kmax}",
            f"-DE_KSTEP={job.e_kstep}", f"-DE_BIT={job.e_bit}", f"-DM_BIT={job.e_bit}",
            "-DBQ_QBYTES=1024"]             # the engine's overflow queue: unused by these tests
    if not (M2_GEN / "m2map.i").exists():
        m2map.write(M2_GEN)
    r = subprocess.run([str(VASM), "-Fbin", "-m68020", "-quiet", *defs, "-I", str(jd), "-I", str(M2_GEN),
                        "-I", str(ROOT / "src" / "hal"), "-o", str(jd / "blittest.bin"), str(SRC_ASM)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"vasm failed for {job.name}:\n{r.stdout}\n{r.stderr}")
    size = (jd / "blittest.bin").stat().st_size
    if 0x10000 + size > CLEAN:
        raise SystemExit(f"payload {job.name} too large: {size} bytes (it must end below CLEAN)")
    subprocess.run([str(PY), str(ROOT / "tools/amiga/adf.py"), "build", "--boot", str(boot),
                    "--payload", str(jd / "blittest.bin"), "--out", str(jd / "blittest.adf")],
                   check=True, stdout=subprocess.DEVNULL)
    (jd / "job.json").write_text(json.dumps(job.__dict__, indent=1) + "\n")
    return jd / "blittest.adf"


def child(adf: str, outdir: str, max_frames: int) -> int:
    """One emulator run (separate process: the libretro core is not re-entrant)."""
    sys.path.insert(0, str(ROOT / "tools" / "amiga"))
    import emu
    od = Path(outdir)
    out_fd = emu._quiet_fds(od / "core.log")
    t0 = time.time()
    e = emu.Emu("a1200", [Path(adf)], {"puae_floppy_speed": "0"})
    state = b""
    while e.frames_run < max_frames:
        e.run(50)
        ram = e.chip_ram()
        state = ram[RES + 12:RES + 16]
        if state == b"DONE":
            break
    e.run(3)
    ram = e.chip_ram()
    (od / "chip.bin").write_bytes(ram)
    e.save_png(od / "final.png")
    res = {"frames": e.frames_run, "wall_s": round(time.time() - t0, 1),
           "state": ram[RES + 12:RES + 16].decode(errors="replace")}
    emu._flush_c_stdio()
    os.write(out_fd, (json.dumps(res) + "\n").encode())
    os._exit(0)


def run_jobs(jobs: list[Job], adfs: dict[str, Path], par: int) -> dict[str, dict]:
    pending = list(jobs)
    running: dict[str, tuple[subprocess.Popen, float]] = {}
    out: dict[str, dict] = {}
    while pending or running:
        while pending and len(running) < par:
            j = pending.pop(0)
            jd = OUT / j.name
            for f in ("chip.bin", "final.png"):
                (jd / f).unlink(missing_ok=True)
            p = subprocess.Popen([str(PY), __file__, "--child", str(adfs[j.name]), str(jd), str(j.max_frames)],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            running[j.name] = (p, time.time())
            print(f"  started {j.name}", flush=True)
        time.sleep(1.0)
        for name, (p, t0) in list(running.items()):
            if p.poll() is not None:
                so, se = p.communicate()
                try:
                    out[name] = json.loads(so.strip().splitlines()[-1])
                except Exception:  # noqa: BLE001
                    out[name] = {"error": (so + se)[-2000:]}
                print(f"  finished {name}: {out[name]}", flush=True)
                del running[name]
    return out


# ============================================================================ decode and check
def u16(b: bytes, o: int) -> int:
    return struct.unpack_from(">H", b, o)[0]


def u32(b: bytes, o: int) -> int:
    return struct.unpack_from(">I", b, o)[0]


def records(ram: bytes, g: int) -> list[bytes]:
    gs = RES + 0x100 + g * 0x40
    if ram[gs] != ord("G"):
        return []
    start, count = u32(ram, gs + 4), u32(ram, gs + 8)
    return [ram[start + 16 * i:start + 16 * i + 16] for i in range(count)]


def gsum(ram: bytes, g: int) -> dict:
    gs = RES + 0x100 + g * 0x40
    return {"magic": ram[gs:gs + 4].decode(errors="replace").strip("\0"), "records": u32(ram, gs + 8),
            "checks": u32(ram, gs + 12), "fail": u32(ram, gs + 16), "err": u32(ram, gs + 20)}


def model_ref(data, lst: list[D], chain: bool = False) -> tuple[bytes, bool]:
    mem = initial_mem(data)
    b = Blitter(mem)
    b.reset()
    for d in lst:
        b.run(d, chain)
    return bytes(mem[WORK:WORK + WORKSZ]), b.zero


def ref_check(ram: bytes, ref_addr: int, model: bytes) -> int:
    got = ram[ref_addr:ref_addr + WORKSZ]
    return sum(1 for i in range(0, WORKSZ, 4) if got[i:i + 4] != model[i:i + 4])


def bits(v: int, b: int) -> int:
    return (v >> b) & 1


WRAP_GLITCH = 256 * 227                # a torn read is off by 256 lines ...
WRAP_SHORT = FRAME - WRAP_GLITCH       # ... i.e. by 57 lines (12,939 CCK) modulo the frame


def fixd(d: int) -> int:
    """A single move.l of VPOSR/VHPOSR is not atomic: across 255 -> 256 it returns line 0
    (256 lines early), across 312 -> 0 line 256 (256 lines late). The timed paths here read
    once (as bg.s bg_beam documents, hal.s reads twice), so a difference t1 - t0 (mod one
    frame) can be off by +256 lines (t1 late or t0 early: 58,112 CCK) or by +57 lines (t1
    early or t0 late: 256 lines back, mod 313 lines = +12,939 CCK). Every true difference
    in these sweeps is under 12,939 CCK (blits and chainC take up to about 6,400 CCK; the
    chain sweeps' pause points run on past the chain's end to about 10,500), so both are
    undone (rare); the checks fail if a corrected value is still 12,939 or more."""
    if d >= 50000:
        return d - WRAP_GLITCH
    if d >= WRAP_SHORT:
        return d - WRAP_SHORT
    return d


def analyse_sweep(recs: list[bytes], est: float) -> dict:
    """Records of G_P / G_C sweeps: w k, d01, d23, s1, s2, s3, m, plen|kind."""
    raw = [struct.unpack(">8H", r) for r in recs]
    rows = [(r[0], fixd(r[1]), fixd(r[2])) + r[3:] for r in raw]
    glitches = sum(1 for a, b in zip(raw, rows) if a[1:3] != b[1:3])
    inside = [r for r in rows if bits(r[3], 14)]        # BBUSY still set at the pause
    d_in = sorted({r[1] for r in inside})
    span = (d_in[0], d_in[-1]) if d_in else (0, 0)
    gaps = [x for x in range(span[0], span[1] + 1) if x not in set(d_in)]
    return {
        "iterations": len(rows),
        "mismatching_runs": sum(1 for r in rows if r[6]),
        "paused_inside": len(inside),
        "pause_points_cck": len(d_in),
        "pause_span_cck": list(span),
        "pause_points_missing_in_span": len(gaps),
        "bbusy_lost_while_paused": sum(1 for r in inside if not bits(r[4], 14)),
        "bbusy_after_end": sum(1 for r in rows if bits(r[5], 14)),
        "bzero_at_pause_1": sum(1 for r in inside if bits(r[3], 13)),
        "bzero_final": sorted({bits(r[5], 13) for r in rows}),
        "remaining_cck_after_resume": [min((r[2] for r in inside), default=0),
                                       max((r[2] for r in inside), default=0)],
        "largest_difference_after_correction": max((max(r[1], r[2]) for r in rows), default=0),
        "est_blit_cck": round(est),
        "paused_blitter_idle_not_done": sum(1 for r in rows if not bits(r[3], 14) and r[2] > 40),
        "beam_read_wrap_corrections": glitches,
        "_points": d_in,
    }


def check_job(name: str, job: dict, ram: bytes, data, report: dict) -> list[str]:
    errs: list[str] = []
    if ram[RES:RES + 4] != b"BLTT":
        return [f"{name}: no result block"]
    if ram[RES + 12:RES + 16] != b"DONE":
        errs.append(f"{name}: payload did not finish ({ram[RES + 12:RES + 16]!r})")
    if u32(ram, RES + 0x10):
        errs.append(f"{name}: {u32(ram, RES + 0x10)} timeouts")
    if u32(ram, RES + 0x20):
        errs.append(f"{name}: log full")
    if u32(ram, RES + 0x24):
        errs.append(f"{name}: {u32(ram, RES + 0x24)} longs of the guard page area changed (a blit wrote "
                    f"one 64 KB page off: a pointer kept a wrong high word)")
    report.setdefault("guard_longs_changed", {})[name] = u32(ram, RES + 0x24)
    groups = job["groups"]
    for g in range(len(GROUP_NAMES)):
        if not (groups >> g) & 1:
            continue
        gname = GROUP_NAMES[g]
        s = gsum(ram, g)
        if s["fail"]:
            errs.append(f"{name}/{gname}: payload self-check failures {s['fail']}")
        rec = records(ram, g)
        rep = report.setdefault(gname, {})
        rep.setdefault("jobs", {})[name] = s
        fn = globals()[f"check_{gname}"]
        errs += [f"{name}/{gname}: {e}" for e in fn(job, ram, rec, data, rep)]
    return errs


BEAMBUF, BEAM_N = 0x0D0000, 600


def check_cal(job, ram, rec, data, rep) -> list[str]:
    # beam-read probe: lines decoded from raw move.l reads around 255->256 and 312->0
    probe = {}
    for st, (a, b) in enumerate(((255, 256), (312, 0))):
        bad = bursts = 0
        for k in range(32):
            base = BEAMBUF + 4 * BEAM_N * (32 * st + k)
            lines = [(u32(ram, base + 4 * i) >> 8) & 0x1FF for i in range(BEAM_N)]
            seen = set(lines)
            if a in seen and b in seen:
                bursts += 1
            wrong = 0 if st == 0 else 256
            # a value outside the true neighbourhood of the transition = a torn read
            bad += sum(1 for i, ln in enumerate(lines) if ln == wrong and 0 < i < BEAM_N - 1
                       and lines[i - 1] in (a, b) and lines[i + 1] in (a, b))
        probe[f"{a}->{b}"] = {"bursts_crossing": bursts, "torn_reads": bad,
                              "torn_value": "line 0" if st == 0 else "line 256"}
    rep["beam_read_probe"] = probe
    rows = [struct.unpack(">HHI", r[:8]) for r in rec]
    for kind in (0, 1):
        d = [t for k, kd, t in rows if kd == kind]
        rep[f"kind{kind}"] = {"dt_k0_to_k11": d[:12], "dt_k95": d[-1] if d else None,
                              "slope_cck_per_k": round((d[-1] - d[0]) / (len(d) - 1), 3) if len(d) > 1 else None,
                              "steps": sorted({b - a for a, b in zip(d, d[1:])})}
    return []


def check_p(job, ram, rec, data, rep) -> list[str]:
    errs = []
    pts = p_tests()
    tests = rep.setdefault("tests", {})
    cur, cur_rows = None, []

    def flush():
        if cur is None:
            return
        i, hdr = cur
        name, pre, tgt, _step = pts[i]
        lst = assign_masks(pre + [tgt])
        model, zero = model_ref(data, lst)
        mm = ref_check(ram, p_ref(i), model)
        t = analyse_sweep(cur_rows, tgt.est_cck())
        t.update({"mode": tgt.mode(), "words": tgt.rows * tgt.words, "ref_vs_model_mismatch_longs": mm,
                  "bzero_ref": bits(hdr[2], 13), "bzero_model": int(zero),
                  "before_start": {"bbusy_after_bltsize": bits(hdr[5], 14), "words_changed": hdr[4],
                                   "result_mismatch_longs": hdr[3]}})
        if name.startswith("acd_naive"):
            ok_lst = assign_masks(pre + [obj_plane(OBJ2, 2, 69, 2, 5, bank=0b0010)])
            intended, _ = model_ref(data, ok_lst)
            diff_bits = sum(bin(a ^ b).count("1") for a, b in zip(model, intended))
            t["pitfall_pixels_vs_bsh0"] = diff_bits
        tests[name] = t
        if t["largest_difference_after_correction"] >= WRAP_SHORT:
            errs.append(f"{name}: a timing difference is still >= {WRAP_SHORT} CCK after the correction")
        if mm:
            errs.append(f"{name}: reference differs from the model in {mm} longs")
        if t["mismatching_runs"]:
            errs.append(f"{name}: {t['mismatching_runs']} paused runs differ from the reference")
        if t["bbusy_lost_while_paused"] or t["bbusy_after_end"]:
            errs.append(f"{name}: BBUSY anomaly")
        if bits(hdr[2], 13) != int(zero):
            errs.append(f"{name}: BZERO {bits(hdr[2], 13)} != model {int(zero)}")
        if hdr[3] or hdr[4] or not bits(hdr[5], 14):
            errs.append(f"{name}: pause-before-start check failed {hdr}")
        if t["bzero_final"] != [int(zero)]:
            errs.append(f"{name}: BZERO after paused runs {t['bzero_final']} != {int(zero)}")

    for r in rec:
        if r[:2] == b"PT":
            flush()
            hdr = struct.unpack(">8H", r)
            cur, cur_rows = (job["ptests"][hdr[1]], hdr), []
        else:
            cur_rows.append(r)
    flush()
    return errs


def check_q(job, ram, rec, data, rep) -> list[str]:
    errs = []
    pts = p_tests()
    tests = rep.setdefault("tests", {})
    groups: list[tuple[tuple, list]] = []
    for r in rec:
        if r[:2] == b"PQ":
            groups.append((struct.unpack(">8H", r), []))
        elif groups:
            groups[-1][1].append(struct.unpack(">8H", r))
    for hdr, rows in groups:
        i = job["ptests"][hdr[1]]
        name, pre, tgt, _ = pts[i]
        model, zero = model_ref(data, assign_masks(pre + [tgt]))
        mm = ref_check(ram, p_ref(i), model)
        inside = [r for r in rows if bits(r[4], 14)]
        offs = sorted({2 * r[0] - (((r[1] * 227 + Q_H0 + 2 * r[0]) % 227) & 1) for r in inside})
        prog = [r[3] for r in rows]
        t = {"mode": tgt.mode(), "words": tgt.rows * tgt.words, "iterations": len(rows),
             "paused_inside": len(inside), "distinct_offsets_cck": len(offs),
             "offset_span_cck": [offs[0], offs[-1]] if offs else [0, 0],
             "largest_gap_between_offsets_cck": max((b - a for a, b in zip(offs, offs[1:])), default=0),
             "progress_levels_longs": len({r[3] for r in inside}),
             "progress_max_longs": max(prog) if prog else 0,
             "progress_backsteps": sum(1 for a, b in zip(prog, prog[1:]) if b < a),
             "mismatching_runs": sum(1 for r in rows if r[6]), "timeouts": sum(r[7] >> 15 for r in rows),
             "progress_during_pause": sum(1 for r in rows if (r[7] & 0x7FFF) != r[3]),
             "bbusy_after_end": sum(1 for r in rows if bits(r[5], 14)),
             "bzero_final": sorted({bits(r[5], 13) for r in rows}), "bzero_model": int(zero),
             "ref_vs_model_mismatch_longs": mm}
        tests[name] = t
        if (mm or t["mismatching_runs"] or t["timeouts"] or t["bbusy_after_end"] or t["bzero_final"] != [int(zero)]
                or t["progress_during_pause"]):
            errs.append(f"{name}: copper-timed pause failures {t}")
    return errs


def chain_ref_check(ram, data, lst, addr) -> int:
    """Payload's CPU-fed reference vs the model; also asserts that the chain's register
    writes (low-word-only pointers) give the same picture in the model."""
    model, _ = model_ref(data, lst)
    as_chain, _ = model_ref(data, lst, chain=True)
    assert as_chain == model, "low-word pointer flags change the result in the model"
    return ref_check(ram, addr, model)


def check_c(job, ram, rec, data, rep) -> list[str]:
    errs = []
    lst = chain_c()
    mm = chain_ref_check(ram, data, lst, REF_C)
    rep["ref_vs_model_mismatch_longs"] = mm
    if mm:
        errs.append(f"chainC reference differs from the model in {mm} longs")
    hdr = struct.unpack(">HHIHHI", rec[0])
    rep["unpaused"] = {"mismatch_longs": hdr[1], "chain_cck_polled": hdr[2], "blocks": hdr[3],
                       "chain_bytes": hdr[5], "copper_instructions": sum(moves_of(d) for d in lst) + 3}
    if hdr[1]:
        errs.append("unpaused chain differs from the reference")
    for kind, label in ((1, "c1_blten_toggle"), (2, "c2_copper_restart")):
        rs = [r for r in rec[1:] if (u16(r, 14) >> 12) == kind]
        if not rs:
            continue
        a = analyse_sweep(rs, chain_c_est())
        d = rep.setdefault(label, {})
        d[job["name"]] = a
        if a["largest_difference_after_correction"] >= WRAP_SHORT:
            errs.append(f"{label}: a timing difference is still >= {WRAP_SHORT} CCK after the correction")
        if a["mismatching_runs"]:
            errs.append(f"{label}: {a['mismatching_runs']} runs differ from the reference")
    return errs


def c3_gap_labels(lst: list[D]) -> list[list[str]]:
    out = []
    for d in lst:
        g = ["block start (before WAIT)", "after WAIT"]
        regs = [r for r in REGS if d.mask & (1 << BIT[r])]
        g += [f"after MOVE {r}" for r in regs]
        for i, p in enumerate(PTRS):
            if d.mask & (1 << BIT[p]):
                g += ([f"after MOVE {p}L"] if d.lo & (1 << i) else [f"after MOVE {p}H", f"after MOVE {p}L"])
        if d.size()[2]:
            g.append("after MOVE BLTSIZV")
        g.append("after BLTSIZE (before checkpoint)")
        out.append(g)
    out.append(["chain end"])
    return out


def check_c3(job, ram, rec, data, rep) -> list[str]:
    errs = []
    lists = [chain_c(), chain_c(False)]
    mm = chain_ref_check(ram, data, lists[0], REF_C) + chain_ref_check(ram, data, lists[1], REF_C)
    if mm:
        errs.append(f"chainC reference differs from the model in {mm} longs")
    labels = [c3_gap_labels(x) for x in lists]
    rows = [struct.unpack(">8H", r) for r in rec]
    by: dict[str, list[int]] = {}
    for i, j, v, m, to, s, li, _ in rows:
        lb = labels[li]
        lab = lb[i][j] if i < len(lb) and j < len(lb[i]) else f"?{i},{j}"
        key = lab.split(" MOVE ")[0] + (" MOVE reg/ptr" if " MOVE " in lab and "BLTSIZV" not in lab else "")
        if "BLTSIZV" in lab:
            key = "after MOVE BLTSIZV"
        e = by.setdefault(key, [0, 0, 0, 0])
        e[0] += 1
        e[1] += bool(m)
        e[2] += bool(to)
        e[3] += bits(s, 14)
    expected = sum(len(g) for lb in labels for g in lb) * 2
    rep.update({"runs": len(rows), "expected_runs": expected,
                "per_list_runs": [sum(1 for r in rows if r[6] == k) for k in (0, 1)],
                "mismatching_runs": sum(1 for r in rows if r[3]), "timeouts": sum(1 for r in rows if r[4]),
                "by_gap": {k: {"runs": v[0], "mismatch": v[1], "timeouts": v[2], "blitter_busy_at_trap": v[3]}
                           for k, v in by.items()}})
    if len(rows) != expected:
        errs.append(f"{len(rows)} trap runs, expected {expected}")
    if rep["mismatching_runs"] or rep["timeouts"]:
        errs.append(f"trap runs: {rep['mismatching_runs']} mismatching, {rep['timeouts']} timeouts")
    return errs


def check_c4(job, ram, rec, data, rep) -> list[str]:
    errs = []
    lst = chain_l()
    mm = chain_ref_check(ram, data, lst, REF_L)
    rep["ref_vs_model_mismatch_longs"] = mm
    if mm:
        errs.append(f"chainL reference differs from the model in {mm} longs")
    hdr = struct.unpack(">4HII", rec[0])
    rep["unpaused_mismatch_longs"] = hdr[1]
    rep["chain_blocks"] = len(lst)
    rep["chain_bytes"] = hdr[4]
    rep["blit_words"] = sum(d.rows * d.words for d in lst)
    rows = [struct.unpack(">8H", r) for r in rec[1:]]
    rep["runs"] = len(rows)
    rep["mismatching_runs"] = sum(1 for r in rows if r[2])
    rep["timeouts"] = sum(1 for r in rows if r[6])
    rep["frames_per_run"] = sorted(r[1] for r in rows)
    rep["late_swap_frames"] = sum(r[4] for r in rows)
    rep["rbf_ok_at_line2"] = sum(1 for i, r in enumerate(rows) if bits(r[3], 11) == (1 - (i & 1)))
    rep["rbf_new_at_vertb_entry"] = sum(1 for i, r in enumerate(rows) if bits(r[5], 11) == (1 - (i & 1)))
    if hdr[1] or rep["mismatching_runs"] or rep["timeouts"]:
        errs.append(f"C4: unpaused {hdr[1]}, mismatching runs {rep['mismatching_runs']}, timeouts {rep['timeouts']}")
    return errs


def check_t(job, ram, rec, data, rep) -> list[str]:
    tf = {f[0]: f for f in t_formats()}
    tl = tobj_lists()
    errs: list[str] = []
    t1, te = [], {}
    for r in rec:
        tag = r[:2]
        if tag == b"T1":
            _, idc, dn, db, line, n = struct.unpack(">HHIIHH", r)
            t1.append((idc & 0xFF, idc >> 8, line, n, dn, db))
        elif tag == b"TE":
            _, fid, de = struct.unpack(">HHI", r[:8])
            te.setdefault(fid, []).append(de)
        elif tag == b"T2" or tag == b"T3":
            _, n, dn, db = struct.unpack(">HHII", r[:12])
            rep["t2_poll" if tag == b"T2" else "t3_irq"] = {
                "n": n, "cck_n": dn, "cck_big": db, "overhead_per_blit_cck": round((dn - db) / (n - 1), 1)}
        elif tag == b"T4":
            _, rt, cond, n, dt, cs = struct.unpack(">4HII", r)
            exp = csum(t4_expected(rt, n))
            rep.setdefault("t4_block_write", []).append({
                "writer": rt, "name": T4_WRITERS[rt][0], "instructions": T4_WRITERS[rt][1],
                "cond": cond, "n": n, "cck": dt, "cck_per_block": round(dt / n, 1), "output_exact": cs == exp})
            if cs != exp:
                errs.append(f"T4 writer {rt} cond {cond}: output checksum {cs:08x} != mirror {exp:08x}")
        elif tag == b"T5":
            _, lc, n, nbytes, dt, cs = struct.unpack(">4HII", r)
            li, cond, wr = lc & 0xFF, (lc >> 8) & 0xF, lc >> 12
            name, objs = tl[li]
            exp, info = tw_chain(objs[:n], CHAIN2)
            ok = cs == csum(exp) and nbytes == 4 * len(exp)
            rep.setdefault("t5_object_write", []).append({
                "writer": wr, "writer_name": T5_WRITERS[wr], "list": li, "name": name, "cond": cond, "n": n, "bytes": nbytes, "cck": dt,
                "cck_per_object": round(dt / n, 1), "instructions": len(exp),
                "cck_per_instruction": round(dt / len(exp), 2), "output_exact": ok})
            if not ok:
                errs.append(f"T5 writer {wr} list {li} cond {cond}: output differs from tw_chain ({nbytes} vs {4 * len(exp)} bytes)")
        elif tag == b"T6":
            _, lw, to, n, nbytes, cs = struct.unpack(">4HII", r)
            li, wr = lw & 0xFF, lw >> 8
            name, objs = tl[li]
            body, info = tw_chain(objs, CHAIN1)
            exp = tw_end(body, CHAIN1)
            chain_ok = cs == csum(exp) and nbytes == 4 * len(exp)
            model, _z = model_ref(data, assign_masks([d for o in objs for d in o.blits()]))
            mm = ref_check(ram, T6OUT + 0x4000 * (4 * wr + li), model)
            moves = [x["instructions"] for x in info]
            rep.setdefault("t6_end_to_end", []).append({
                "writer": wr, "writer_name": T5_WRITERS[wr], "list": li, "name": name, "objects": n, "chain_bytes": nbytes, "chain_exact": chain_ok,
                "work_mismatch_longs": mm, "timeout": to, "objects_full_pointers": sum(x["full"] for x in info),
                "instructions_per_object": {"mean": round(sum(moves) / len(moves), 1), "min": min(moves),
                                            "max": max(moves), "first": moves[0],
                                            "mean_after_first": round(sum(moves[1:]) / (len(moves) - 1), 1)},
                "objects_changing_w": sum(1 for a, b in zip(objs, objs[1:]) if a.w != b.w)})
            if not chain_ok or mm or to:
                errs.append(f"T6 writer {wr} list {li}: chain exact {chain_ok}, WORK differs in {mm} longs, timeout {to}")
    out = []
    for fid, cpu, line, n, dn, db in t1:
        f = tf[fid]
        small = f[2]
        moves = moves_of(small[1]) - (1 if f[4] & 1 else 0)
        out.append({"format": f[1], "id": fid, "cpu": ["STOP", "chip loop"][cpu], "start_line": line,
                    "n": n, "copper_instr_per_block": moves, "cck_n": dn, "cck_big": db,
                    "idle_per_block_cck": round((dn - db) / (n - 1), 1),
                    "blit_words_per_block": small[1].rows * small[1].words})
    rep["t1_chain"] = out
    rep["empty_chain_cck"] = te
    # idle = a * instructions + b, least squares over the STOP rows; the no-checkpoint format
    # (5) and the 1-word D format (6) are left out (their idle does not follow the line)
    pts = [(x["copper_instr_per_block"], x["idle_per_block_cck"]) for x in out
           if x["cpu"] == "STOP" and x["id"] not in (5, 6)]
    if len(pts) > 2:
        n = len(pts)
        sx, sy = sum(p[0] for p in pts), sum(p[1] for p in pts)
        sxx, sxy = sum(p[0] ** 2 for p in pts), sum(p[0] * p[1] for p in pts)
        a = (n * sxy - sx * sy) / (n * sxx - sx * sx)
        b = (sy - a * sx) / n
        rep["idle_fit"] = {"cck_per_instruction": round(a, 3), "cck_per_block": round(b, 2), "points": n,
                           "max_residual": round(max(abs(y - a * x - b) for x, y in pts), 2),
                           "left_out": "formats 5 (no checkpoint) and 6 (1-word D)"}
    return errs


def check_r(job, ram, rec, data, rep) -> list[str]:
    names = [n for n, _d, _w in r_modes()]
    conds = ["STOP", "spin on chip flag", "chip RMW loop", "spin, I-cache off", "RMW loop, I-cache off",
             "STOP, bitplane DMA off"]
    tab = {}
    for r in rec:
        _, m, c, _z, words, d = struct.unpack(">4HII", r)
        tab.setdefault(names[m], {})[conds[c]] = {"cck": d, "cck_per_word": round(d / words, 3)}
    for m, row in tab.items():
        base = row.get("STOP", {}).get("cck_per_word")
        for c, v in row.items():
            if base:
                v["speed_vs_stop"] = round(base / v["cck_per_word"], 3)
    rep["throughput"] = tab
    return []


def check_d(job, ram, rec, data, rep) -> list[str]:
    cases = ["copper sets up a blit, CDANG=0", "copper sets up a blit, CDANG=1",
             "copper writes INTREQ/DMACON only, CDANG=0"]
    out = []
    for r in rec:
        _, copcon, case, tag, coper, blten = struct.unpack(">6H", r[:12])
        out.append({"case": cases[case], "COPCON": copcon, "blit_done": tag, "copper_reached_end": coper,
                    "blten_after": blten})
    rep["cdang"] = out
    return []


# ============================================================================ report
def _yes(b: bool) -> str:
    return "yes" if b else "NO"


def md_report(rep: dict) -> str:
    L: list[str] = []
    cal = rep.get("cal", {})
    if cal:
        L.append("### Delay calibration (CCK per step k of the timed path)\n")
        for k in ("kind0", "kind1"):
            if k in cal:
                L.append(f"- {'blitter idle' if k == 'kind0' else 'ABCD blit running'}: "
                         f"{cal[k]['slope_cck_per_k']} CCK per k; k = 0..11: {cal[k]['dt_k0_to_k11']}")
        L.append("")
    p = rep.get("p", {}).get("tests", {})
    if p:
        L.append("### G_P: CPU-timed pause (DMACON BLTEN off, wait, BLTEN on) of single blits\n")
        L.append("| Blit | Mode | Words | Runs | Paused mid-blit | Distinct pause offsets (span, CCK) | "
                 "Offsets missing in span | Differing results | Ref = model | BBUSY held | BZERO ok | "
                 "Paused before start ok |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for n, t in p.items():
            bs = t["before_start"]
            L.append(f"| {n} | {t['mode']} | {t['words']} | {t['iterations']} | {t['paused_inside']} | "
                     f"{t['pause_points_cck']} ({t['pause_span_cck'][0]}-{t['pause_span_cck'][1]}) | "
                     f"{t['pause_points_missing_in_span']} | {t['mismatching_runs']} | "
                     f"{_yes(t['ref_vs_model_mismatch_longs'] == 0)} | "
                     f"{_yes(not t['bbusy_lost_while_paused'] and not t['bbusy_after_end'])} | "
                     f"{_yes(t['bzero_final'] == [t['bzero_model']])} | "
                     f"{_yes(not bs['words_changed'] and not bs['result_mismatch_longs'] and bs['bbusy_after_bltsize'])} |")
        L.append("")
    q = rep.get("q", {}).get("tests", {})
    if q:
        L.append("### G_Q: copper-timed pause (copper starts the blit, MOVE DMACON 2m CCK later)\n")
        L.append("| Blit | Mode | Words | Runs | Paused mid-blit | Distinct offsets (span) | Largest gap | "
                 "Progress levels seen (longs) | Runs that progressed while paused | Differing results |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for n, t in q.items():
            L.append(f"| {n} | {t['mode']} | {t['words']} | {t['iterations']} | {t['paused_inside']} | "
                     f"{t['distinct_offsets_cck']} ({t['offset_span_cck'][0]}-{t['offset_span_cck'][1]}) | "
                     f"{t['largest_gap_between_offsets_cck']} | {t['progress_levels_longs']}/{t['progress_max_longs']} | "
                     f"{t['progress_during_pause']} | {t['mismatching_runs']} |")
        L.append("")
    c = rep.get("c", {})
    if c:
        L.append("### G_C: chainC under CPU BLTEN toggles (C1) and copper restarts (C2)\n")
        u = c.get("unpaused", {})
        L.append(f"- chainC: {u.get('blocks')} blocks, {u.get('copper_instructions')} copper instructions, "
                 f"{u.get('chain_bytes')} bytes; unpaused run exact: {_yes(u.get('mismatch_longs') == 0)}; "
                 f"reference = model: {_yes(c.get('ref_vs_model_mismatch_longs') == 0)}")
        L.append("")
        L.append("| Sweep | Runs | Paused mid-blit | Paused between blits (copper writing registers) | "
                 "Distinct pause offsets (CCK) | Span | Differing results |")
        L.append("|---|---|---|---|---|---|---|")
        for key, label in (("c1_blten_toggle", "C1: CPU clears BLTEN"),
                           ("c2_copper_restart", "C2: COPJMP1 restart into the display list")):
            if key not in c:
                continue
            js = c[key].values()
            pts = set()
            for j in js:
                pts |= set(j.get("_points", []))
            L.append(f"| {label} | {sum(j['iterations'] for j in js)} | {sum(j['paused_inside'] for j in js)} | "
                     f"{sum(j['paused_blitter_idle_not_done'] for j in js)} | {len(pts)} | "
                     f"{min(pts) if pts else 0}-{max(pts) if pts else 0} | {sum(j['mismatching_runs'] for j in js)} |")
        L.append("")
    c3 = rep.get("c3", {})
    if c3:
        L.append("### G_C3: forced restart at every instruction gap (trap), both chain formats\n")
        L.append(f"- runs {c3['runs']} (expected {c3['expected_runs']}; low-word format {c3['per_list_runs'][0]}, "
                 f"plain format {c3['per_list_runs'][1]}), differing results {c3['mismatching_runs']}, "
                 f"timeouts {c3['timeouts']}\n")
        L.append("| Gap where the restart landed | Runs | Blitter busy at the trap | Differing results |")
        L.append("|---|---|---|---|")
        for k, v in c3["by_gap"].items():
            L.append(f"| {k} | {v['runs']} | {v['blitter_busy_at_trap']} | {v['mismatch']} |")
        L.append("")
    c4 = rep.get("c4", {})
    if c4:
        from collections import Counter
        L.append("### G_C4: chainL under the OLD frame schedule (real vblank restarts with BLTEN cleared at line 0, set at a tick-end line; not the product's schedule since 2026-11-24)\n")
        L.append(f"- chainL: {c4['chain_blocks']} blocks, {c4['blit_words']} blit words, {c4['chain_bytes']} bytes")
        L.append(f"- runs {c4['runs']}, differing results {c4['mismatching_runs']}, timeouts {c4['timeouts']}, "
                 f"unpaused exact: {_yes(c4['unpaused_mismatch_longs'] == 0)}, reference = model: "
                 f"{_yes(c4['ref_vs_model_mismatch_longs'] == 0)}")
        L.append(f"- frames per run: {dict(sorted(Counter(c4['frames_per_run']).items()))}")
        L.append(f"- shown-buffer bit right at line 2 after the swap: {c4['rbf_ok_at_line2']}/{c4['runs']}; "
                 f"already right when read on VERTB entry: {c4['rbf_new_at_vertb_entry']}/{c4['runs']}; "
                 f"frames with the done tag but no swap yet: {c4['late_swap_frames']}")
        L.append("")
    t = rep.get("t", {})
    if t:
        L.append("### G_T: blitter idle per chain block (STOP; N = 48 blocks vs one blit of the same words)\n")
        L.append("| Block format | Copper instructions | Idle per block, start line 30 / 130 (CCK) |")
        L.append("|---|---|---|")
        rows: dict = {}
        for x in t.get("t1_chain", []):
            if x["cpu"] != "STOP":
                continue
            rows.setdefault((x["id"], x["format"], x["copper_instr_per_block"]), {})[x["start_line"]] = x["idle_per_block_cck"]
        for (fid, name, n), v in sorted(rows.items()):
            L.append(f"| {name} | {n} | {v.get(30)} / {v.get(130)} |")
        cpu = [x for x in t.get("t1_chain", []) if x["cpu"] != "STOP"]
        for x in cpu:
            L.append(f"| {x['format']}, CPU running a chip-RAM loop | {x['copper_instr_per_block']} | "
                     f"{x['idle_per_block_cck']} (line {x['start_line']}) |")
        L.append("")
        if "idle_fit" in t:
            f = t["idle_fit"]
            L.append(f"- fit: idle = {f['cck_per_instruction']} x instructions + {f['cck_per_block']} CCK "
                     f"({f['points']} points, largest residual {f['max_residual']} CCK; {f['left_out']} left out)")
        if "t2_poll" in t:
            tp, ti = t["t2_poll"], t["t3_irq"]
            L.append(f"- CPU-fed, polling BBUSY: {tp['overhead_per_blit_cck']} CCK idle per blit; the polling also "
                     f"slows every blit: single big blit {tp['cck_big']} CCK vs {ti['cck_big']} with the CPU asleep "
                     f"({round(ti['cck_big'] / tp['cck_big'], 3)}x)")
            L.append(f"- CPU-fed, blitter interrupt (CPU in STOP between blits): {ti['overhead_per_blit_cck']} CCK idle per blit")
        L.append("")
        L.append("CPU cost of writing one chain block, CCK per block (T4: 128 blocks in the display window "
                 "from line 100, 32 above it from line 8):\n")
        L.append("| Writer | Instructions | " + " | ".join(T4_CONDS) + " | Output exact |")
        L.append("|---|---|" + "---|" * (len(T4_CONDS) + 1))
        w: dict = {}
        for x in t.get("t4_block_write", []):
            e = w.setdefault(x["writer"], {"name": x["name"], "instr": x["instructions"], "ok": True})
            e[x["cond"]] = x["cck_per_block"]
            e["ok"] &= x["output_exact"]
        for k, v in sorted(w.items()):
            L.append(f"| {k}: {v['name']} | {v['instr']} | " + " | ".join(str(v.get(c)) for c in range(4)) +
                     f" | {_yes(v['ok'])} |")
        L.append("")
        if t.get("t5_object_write"):
            L.append("Object writers tw_obj and tw2_obj (8 plane blocks per object, template long writes), CCK per object "
                     f"(T5: {T5_N} objects in the display window, {T5_N // 4} above it; includes tw_begin and the "
                     "call per object):\n")
            L.append("| Writer | Object list | " + " | ".join(T4_CONDS) + " | Instructions (display-window run) | "
                     "CCK per instruction (window, idle) | Output exact |")
            L.append("|---|---|" + "---|" * (len(T4_CONDS) + 3))
            w = {}
            for x in t["t5_object_write"]:
                e = w.setdefault((x["writer"], x["list"]), {"name": f"{x['writer_name']} | {x['name']}", "ok": True})
                e[x["cond"]] = x["cck_per_object"]
                if x["cond"] == 0:
                    e["instr"] = x["instructions"]
                    e["cpi"] = x["cck_per_instruction"]
                e["ok"] &= x["output_exact"]
            for k, v in sorted(w.items()):
                L.append(f"| {v['name']} | " + " | ".join(str(v.get(c)) for c in range(4)) +
                         f" | {v.get('instr')} | {v.get('cpi')} | {_yes(v['ok'])} |")
            L.append("")
        if t.get("t6_end_to_end"):
            L.append("T6: each list's chain written by each object writer, run on the copper (vblank restarts resume at the "
                     "checkpoints), result against the blitter model:\n")
            L.append("| Writer | Object list | Objects | Chain bytes | Instructions per object: mean (first, mean "
                     "of the rest, min-max) | Objects in full-pointer form | Width changes | Chain = mirror | "
                     "Differing longs vs model | Timeout |")
            L.append("|---|---|---|---|---|---|---|---|---|---|")
            for x in t["t6_end_to_end"]:
                ip = x["instructions_per_object"]
                L.append(f"| {x['writer_name']} | {x['name']} | {x['objects']} | {x['chain_bytes']} | {ip['mean']} ({ip['first']}, "
                         f"{ip['mean_after_first']}, {ip['min']}-{ip['max']}) | {x['objects_full_pointers']} | "
                         f"{x['objects_changing_w']} | {_yes(x['chain_exact'])} | {x['work_mismatch_longs']} | "
                         f"{x['timeout']} |")
            L.append("")
    r = rep.get("r", {}).get("throughput", {})
    if r:
        conds = list(next(iter(r.values())).keys())
        L.append("### G_R: blitter throughput, CCK per word (wall clock, about one frame, 8-plane FMODE 3 display)\n")
        L.append("| Mode | " + " | ".join(conds) + " |")
        L.append("|---|" + "---|" * len(conds))
        for m, row in r.items():
            L.append(f"| {m} | " + " | ".join(f"{row[cd]['cck_per_word']} ({row[cd].get('speed_vs_stop')}x)"
                                             for cd in conds) + " |")
        L.append("")
    d = rep.get("d", {}).get("cdang", [])
    if d:
        L.append("### G_D: COPCON CDANG on AGA\n")
        L.append("| Case | Blit done | Copper reached the end | BLTEN after |")
        L.append("|---|---|---|---|")
        for x in d:
            L.append(f"| {x['case']} | {x['blit_done']} | {x['copper_reached_end']} | {x['blten_after']} |")
        L.append("")
    return "\n".join(L)


def md_report_m2(rep: dict) -> str:
    L: list[str] = []
    e = rep.get("e", {})
    if e.get("e0"):
        x = e["e0"]
        L.append("### G_E: the M2 blit engine (src/hal/blit.s)\n")
        L.append(f"- E0: chain = mirror {_yes(x['chain_exact'])} ({x['chain_bytes']} bytes, {x['instructions']} "
                 f"instructions, {x['calls']} calls, {x['blits']} blits); direct mode vs model "
                 f"{e.get('direct_ref_vs_model_mismatch_longs')} longs; unpaused mismatch {x['unpaused_mismatch_longs']}")
    for k, lab in (("e1_blten_toggle", "E1 BLTEN toggles"), ("e2_copper_restart", "E2 copper restarts")):
        if e.get(k):
            v = e[k].values()
            L.append(f"- {lab}: {sum(a['iterations'] for a in v)} runs, {sum(a['paused_inside'] for a in v)} paused "
                     f"inside a blit, {sum(a['mismatching_runs'] for a in v)} mismatching")
    if e.get("e3_traps"):
        t = e["e3_traps"]
        L.append(f"- E3 traps: {t['runs']} of {t['expected_runs']} runs (every gap {_yes(t['every_gap'])}), "
                 f"{t['mismatching_runs']} mismatching, {t['timeouts']} timeouts")
    for n, d in e.get("e4_frames", {}).items():
        L.append(f"- E4 {n} ({d['shown_bit']}): {d['runs']} runs, {d['mismatching_runs']} mismatching, frames "
                 f"{d['frames_per_run']}, bit right at line 2 {d['bit_ok_at_line2']}, at VERTB entry "
                 f"{d['bit_new_at_vertb_entry']}")
    if e.get("e5_write"):
        L.append("\n| E5 list | condition | calls | CCK per call | CCK per instruction | exact |\n|---|---|---|---|---|---|")
        for r in e["e5_write"]:
            L.append(f"| {r['name']} | {r['cond']} | {r['calls']} | {r['cck_per_call']} | {r['cck_per_instruction']} | "
                     f"{_yes(r['output_exact'])} |")
    if e.get("e6_end_to_end"):
        for r in e["e6_end_to_end"]:
            L.append(f"- E6 {r['name']}: chain exact {_yes(r['chain_exact'])}, WORK mismatch {r['work_mismatch_longs']}, "
                     f"instructions per object {r['instructions_per_object']}")
    if e.get("e7_idle"):
        L.append("\n| E7 format | start line | CCK per block (object) | instructions |\n|---|---|---|---|")
        for r in e["e7_idle"]:
            L.append(f"| {r['format']} | {r['start_line']} | {r['cck_per_block_or_object']} | "
                     f"{r['instructions_per_call_steady']} |")
    for n, d in rep.get("m", {}).get("margin", {}).items():
        L.append(f"\n### G_M {n}: {d['bit']}\n")
        for i in range(3):
            x = d.get(f"land_{i}")
            if x:
                L.append(f"- {x['list']}: first seen at line 0 hpos {x['line0_hpos_first_seen']}")
        for c in ("stop", "loop"):
            x = d.get(f"entry_{c}")
            if x:
                L.append(f"- VERTB entry ({c}): hpos {x['line0_hpos']}, bit new in the handler {x['bit_read_in_handler_new']} of "
                         f"{x['frames']}, margin {x['margin_cck_vs_variant1']} CCK")
    return "\n".join(L) + ("\n" if L else "")


def strip_private(o):
    if isinstance(o, dict):
        return {k: strip_private(v) for k, v in o.items() if not (isinstance(k, str) and k.startswith("_"))}
    if isinstance(o, list):
        return [strip_private(v) for v in o]
    return o


def main() -> int:
    global OUT, LISTS
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        return child(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=8, help="parallel emulator processes")
    ap.add_argument("--only", nargs="*", help="job names to run (default all)")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--report-only", action="store_true", help="re-check existing dumps")
    ap.add_argument("--quick", action="store_true", help="small smoke-test job set")
    ap.add_argument("--q-range", help="G_Q: only m in LO:HI (debugging)")
    ap.add_argument("--out", help=f"output directory (default {OUT.relative_to(ROOT)}, step 1's)")
    ap.add_argument("--lists", action="store_true",
                    help="the G_E calls go through the list entry points (bq_copy8n, bq_composen, bq_objects)")
    ap.add_argument("--groups", choices=("all", "spike", "m2"), default="all",
                    help="job set: spike = step 1's groups, m2 = the M2 engine and margin groups (E, M)")
    a = ap.parse_args()
    LISTS = a.lists
    if a.out:
        OUT = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    OUT.mkdir(parents=True, exist_ok=True)
    data = make_data()
    jobs = make_jobs(a.quick)
    if a.groups != "all":
        jobs = [j for j in jobs if (j.groups >= 1 << 9) == (a.groups == "m2")]
    if a.only:
        jobs = [j for j in jobs if j.name in a.only]
    if a.q_range:
        lo, hi = (int(x) for x in a.q_range.split(":"))
        for j in jobs:
            j.q_mmin, j.q_mmax = lo, hi
    if not a.report_only:
        adfs = {j.name: build_job(j, data) for j in jobs}
        print(f"built {len(adfs)} job ADFs under {OUT}")
        if a.build_only:
            return 0
        t0 = time.time()
        runs = run_jobs(jobs, adfs, a.jobs)
        (OUT / "runs.json").write_text(json.dumps(runs, indent=1) + "\n")
        print(f"all jobs finished in {time.time() - t0:.0f} s")
    report: dict = {"note": "EMULATED (PUAE cycle-exact A1200, 68EC020 14 MHz, 2 MB chip, 8-plane FMODE 3 display on)"}
    errs: list[str] = []
    for j in jobs:
        jd = OUT / j.name
        if not (jd / "chip.bin").exists():
            errs.append(f"{j.name}: no dump")
            continue
        ram = (jd / "chip.bin").read_bytes()
        errs += check_job(j.name, json.loads((jd / "job.json").read_text()), ram, data, report)
    report["errors"] = errs
    md = md_report(report) + md_report_m2(report)
    (OUT / "results.json").write_text(json.dumps(strip_private(report), indent=1) + "\n")
    (OUT / "results.md").write_text(md + "\n")
    print(md)
    print("ERRORS:" if errs else "ALL CHECKS PASSED", *errs, sep="\n  ")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
