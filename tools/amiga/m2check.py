#!/usr/bin/env python3
"""M2 picture checker: an emulator screenshot against the renderer's own export and against MAME
(docs/m2-design.md section 11, docs/m2-reference.md). Successor of tools/amiga/bgcheck.py.

Inputs: an emulator screenshot (tools/amiga/emu.py, 360x287 lores frame) and the chip RAM read in
the same emulated frame (a dump or Emu.chip_ram()). The tool
  1. decodes the screenshot through the M2 debug palette: colour register v = 12-bit $RGF, red =
     bank, green = pen, blue 15. A pixel decodes only if blue is 255 and red and green are
     nibble colours (n x 17; RGB565 output is decoded to the nearest nibble). The window
     (320x240) is at frame pixel (20, 26); outside it, everything must be black (BRDRBLNK)
     except the top stripes;
  2. reads the frame stripe (COLOR00 = VERTB count & $FFF in beam lines 28-38, test builds with
     M2_STRIPE = 1) and the tag stripe (COLOR00 = shown render tag & $FFF in lines 42-48, the
     m2test painter) when present;
  3. reads status block v3 and r_export (src/hal/m2api.i: +$10 address of r_export; slots cur and
     prev with scroll, VRAM shadows and piece list; pal2bank);
  4. (a) renderer self-check: picks the slot that must be on screen (tag stripe, else frame stripe
     and the slots' commit frames, else "cur") and renders it in (bank, pen) with
     tools/assets/ref_render.py's model: BG at (bgx, bgy), FG at (fgx, fgy) (FG at the BG X when
     SNF_MODEMISS is set), pen 0 transparent, then the pieces in draw order; bank =
     pal2bank[layer x 16 + palette]. 0 mismatches required, window and border;
  5. (b) MAME check: for the shown slot with tag V, Vref = V for a tick-end snapshot and V - 1 for a
     VERTB-fallback snapshot (the snapshot after body V-1 holds R(V-1); m2-reference.md 2.2). The
     reference R(Vref) is ref_render of VRAM from MAME state Vref, sprite RAM from Vref with
     entries 50-349 by the list rule, and the scroll by the scroll rule, with no FG lag
     (m2-reference.md 2.1 and 2.3; LIST_RULES and SCROLL_RULES below). Defaults: entries 50-349
     from Vref + 1 only if the list-ready flag is set in dumps Vref and Vref + 1, else from Vref;
     BG = MAME's latched BG of Vref + 1 (the formula (reg2 + 7, reg3 + 4) on its register shadow
     everywhere except where the tick wrote the registers), FG = (reg0 + 3, reg1 + 4) on Vref + 1's
     shadow (on Vref's where the tick wrote the registers). --list-rule design --scroll-rule
     design give m2-design section 11 as written; --list-rule records takes the list range from
     body V's upload of dump V's record list (the sprite RAM as body V leaves it; LIST_RULES).
     Runs for any shown slot, with or without VRAM shadows. MAME states come from a reference
     directory (tools/analysis/m1_ref.py: dumps V and V + 1 must both exist), a capture stream
     (tools/mame/lua/video_capture.lua: every frame; with the list log of m2run.py ref --capture
     the list rules work in every frame) or several of them (MultiRef). Compared in (bank, pen)
     with bank = palette & 15 (design 3.3 and 11: the M2 identity; mame_banks="export" uses the
     export's pal2bank instead).
  6. run_verdict: the pass/fail rule of a run (m2run.py m2check): every frame exact, no frame
     showing a render outside the export after the first commit, no unreadable dump, no tile
     missing from the store (r_stats RT_DECMISS = 0 at every dump, T7), and with a reference every
     compared frame MAME-exact.

CLI:
  m2check.py check SHOT.png CHIP.bin [--ref REFDIR | --capture C.vfr.gz] [--rule auto|cur|best]
                   [--list-rule R] [--scroll-rule R] [--diff OUT.png]   exit 0 = exact
  m2check.py rvcheck (--ref REFDIR | --capture C.vfr.gz) [--writes W] [--list-rule R]
                   [--scroll-rule R] [--from-vbl V] [--to-vbl V] [--plant all|K,...] [--out FILE.json]
                   R(V) on MAME data alone (m2-reference.md 2.4) against the truth of MAME's write
                   log (m2run.py ref --capture: capture/writes.txt.gz, listend.bin.gz); --plant: the
                   same with each planted mapping fault of RV_PLANTS, which must all fail; exit 0 = pass
  m2check.py selftest [--run RUNDIR] [--ref REFDIR] [--max-frames N]   planted faults on the
                   expected side (RUNDIR: PNG + .bin/.chip/.bin.gz pairs of exact frames, painter
                   samples or game dumps), decoder, chain interpreter and run-verdict checks
  m2check.py chain CHIP.bin[.gz] [--start ADDR | --slot cur] [--region LO-HI]...   a completed
                   render's copper chain re-run with blittest.py's Blitter model must change
                   nothing (design 5); --slot cur: the chain of the render on screen
API (used by tools/build/m2run.py and tools/amiga/m2test.py):
  decode_screen, read_stripe, read_export, Renderer, MameRef, CaptureRef, MultiRef, check_frame,
  run_verdict, pieces_from_mame, compare_pieces, rvcheck, rv_selftest, read_write_log,
  read_list_end, list_info, apply_upload, chaincheck.
All figures this tool reports are from emulated runs (PUAE) unless stated otherwise.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for _p in ("tools/assets", "tools/build", "tools/analysis", "tools/amiga"):
    if str(ROOT / _p) not in sys.path:
        sys.path.insert(0, str(ROOT / _p))

# ---------------------------------------------------------------------------- constants
STATUS = 0x1FF000
FRAME_W, FRAME_H = 360, 287
WIN_W, WIN_H = 320, 240
WIN_OFF = (20, 26)                 # frame pixel of window pixel (0, 0); pftest.py, measured
STRIPE_ZONE = 24                   # frame rows 0-23 = beam lines 26-49 (BRDRBLNK from line 50)
FRAME_STRIPE_ROWS = (2, 13)        # beam lines 28-38: COLOR00 = VERTB count & $FFF
TAG_STRIPE_ROWS = (16, 23)         # beam lines 42-48: COLOR00 = shown render tag & $FFF
PEN0_RGB12 = 0x00F                 # colour of pixel value 0 (bank 0, pen 0): not a stripe value
VIS_Y0 = 8                         # MAME visible area starts at bitmap line 8 = window line 0
# PC_Y convention: the piece list's y of window line 0. PC_Y is the window line, Y + 256 Ymsb - 24
# (m2api.i since T6; the offline model m2_workload.py uses window lines too), so 0. A list in MAME
# screen lines (Y + 256 Ymsb - 16, the API's first formula) would need 8 (--piece-y0 8).
PIECE_Y0 = 0
N_SPR, N_BG = 24576, 16384
LAYER_FG, LAYER_BG, LAYER_SPR = 0, 1, 2


@lru_cache(maxsize=1)
def api() -> dict[str, int]:
    """Every equate of src/hal/m2api.i and every MAP_* symbol of the chip-RAM map, by name."""
    import m2  # tools/build/m2.py
    import m2map
    return {f"MAP_{k}": v for k, v in m2map.symbols().items()} | m2.api_symbols()


@lru_cache(maxsize=1)
def tiles() -> dict[str, np.ndarray]:
    import gfx
    t = gfx.load_tiles()
    return {"sprites": t["sprites"], "bgtiles": t["bgtiles"],
            "spr_opaque": (t["sprites"] != 0).reshape(len(t["sprites"]), -1).any(1)}


# ---------------------------------------------------------------------------- screen
@lru_cache(maxsize=1)
def _nib_lut() -> np.ndarray:
    lut = np.full(256, -1, dtype=np.int16)
    for v in range(256):
        n = int(round(v / 17))
        if abs(v - 17 * n) <= 4:          # exact for RGB888; RGB565 lands within 4
            lut[v] = n
    return lut


def decode_screen(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """RGB frame -> (val int16[h,w]: bank*16+pen, -1 where the colour is no debug-palette colour;
    black bool[h,w])."""
    i = np.asarray(img)[..., :3]
    lut = _nib_lut()
    r, g, b = lut[i[..., 0]], lut[i[..., 1]], i[..., 2]
    ok = (b == 255) & (r >= 0) & (g >= 0)
    val = np.where(ok, r * 16 + g, -1).astype(np.int16)
    black = (i == 0).all(-1)
    return val, black


def rgb12_of(pix) -> int | None:
    lut = _nib_lut()
    n = [int(lut[int(c)]) for c in pix[:3]]
    if min(n) < 0:
        return None
    return (n[0] << 8) | (n[1] << 4) | n[2]


def read_stripe(img: np.ndarray, rows: tuple[int, int]) -> int | None:
    """12-bit COLOR00 value shown uniformly over frame rows [rows) (all columns), or None (black,
    torn, not a 12-bit colour, or the pen-0 colour of the display)."""
    blk = np.asarray(img)[rows[0]:rows[1], :, :3]
    first = blk[0, 0]
    if not (blk == first).all() or not first.any():
        return None
    v = rgb12_of(first)
    if v is None or v == PEN0_RGB12:
        return None
    return v


def stripes(img: np.ndarray) -> dict:
    f = read_stripe(img, FRAME_STRIPE_ROWS)
    t = read_stripe(img, TAG_STRIPE_ROWS)
    if t is not None and t == f:
        # one colour over the whole zone: a frame stripe alone (T2's M2_STRIPE), no tag stripe
        whole = read_stripe(img, (FRAME_STRIPE_ROWS[0], TAG_STRIPE_ROWS[1]))
        if whole is not None:
            t = None
    return {"frame12": f, "tag12": t}


def border_bad(img: np.ndarray, black: np.ndarray, stripe_on: bool) -> int:
    """Non-black pixels outside the window, without the stripe zone when a stripe is shown. The
    last stripe row may end in black (from about column 345 a row shows the next beam line)."""
    ox, oy = WIN_OFF
    out = np.ones(black.shape, bool)
    out[oy:oy + WIN_H, ox:ox + WIN_W] = False
    if stripe_on:
        out[:STRIPE_ZONE] = False
    return int((out & ~black).sum())


def unwrap12(v12: int, near: int) -> int:
    """Full counter value with low 12 bits v12, at or below `near` and closest to it."""
    return near - ((near - v12) & 0xFFF)


# ---------------------------------------------------------------------------- export
def _u16(ram, a):
    return (ram[a] << 8) | ram[a + 1]


def _s16(ram, a):
    v = _u16(ram, a)
    return v - 0x10000 if v & 0x8000 else v


def _u32(ram, a):
    return struct.unpack_from(">I", ram, a)[0]


FAST_SEEN: set = set()     # the fast classes fast_chip has mapped a pointer into (live_ram's choice)


def fast_chip(ram: bytes, v: int) -> int:
    """--profile fast: a pointer into the fast block (a moved region: M6-1's VRAM shadows and piece lists) -> its chip
    address, where hal.s fast_mirror copies the region at the harness halt; other values unchanged."""
    if v < len(ram):
        return v
    fb = _u32(ram, STATUS + 0x14)          # ST_FBASE (hal.s): the fast address of LOADADDR's copy; 0: in place
    if not fb:
        return v
    import m2  # tools/build/m2.py
    blk = fb - m2.FAST_CLASSES[0][2]       # the block: ST_FBASE - FAST_HAL
    for nm, _, off, _, _ in m2.FAST_CLASSES:
        lo, hi = m2.MAP[nm], m2.MAP[f"{nm}_END"]
        if blk + off <= v < blk + off + hi - lo:
            FAST_SEEN.add(nm)
            return lo + v - blk - off
    return v


def live_ram(e) -> bytes:
    """The chip RAM of a RUNNING build (emu.Emu; the playable's checks, m2play.py / m2playx.py), as fast_chip expects it:
    with no harness halt hal.s fast_mirror never runs, so every fast class the export's slots point into (M6-1's VRAM
    shadows and piece lists) is copied here from the fast block to its chip address, through the core's
    memory_get_real_address (redef.py). Chip builds and builds with nothing moved: the chip RAM unchanged."""
    ram = e.chip_ram()
    if len(ram) < STATUS + 0x18 or not _u32(ram, STATUS + 0x14):
        return ram
    FAST_SEEN.clear()
    try:
        read_export(ram)
    except ValueError:
        return ram
    if not FAST_SEEN:
        return ram
    import ctypes as C
    import m2  # tools/build/m2.py
    ra = e.lib.memory_get_real_address
    ra.restype, ra.argtypes = C.c_void_p, [C.c_uint32]
    out = bytearray(ram)
    blk = _u32(ram, STATUS + 0x14) - m2.FAST_CLASSES[0][2]
    for nm, _, off, _, _ in m2.FAST_CLASSES:
        if nm in FAST_SEEN:
            lo, hi = m2.MAP[nm], m2.MAP[f"{nm}_END"]
            p = ra(blk + off)
            if not p:
                raise ValueError(f"live_ram: no host address for fast ${blk + off:X} ({nm})")
            out[lo:hi] = C.string_at(p, hi - lo)
    return bytes(out)


def read_slot(ram: bytes, a: int) -> dict:
    A = api()
    s = {"addr": a, "tag": _u32(ram, a + A["ES_TAG"]), "tick": _u32(ram, a + A["ES_TICK"]),
         "bgx": _u16(ram, a + A["ES_BGX"]) & 511, "bgy": _u16(ram, a + A["ES_BGY"]) & 511,
         "fgx": _u16(ram, a + A["ES_FGX"]) & 511, "fgy": _u16(ram, a + A["ES_FGY"]) & 511,
         "fgvram": fast_chip(ram, _u32(ram, a + A["ES_FGVRAM"])), "bgvram": fast_chip(ram, _u32(ram, a + A["ES_BGVRAM"])),
         "npieces": _u16(ram, a + A["ES_NPIECES"]), "flags": _u16(ram, a + A["ES_FLAGS"]),
         "pieces": fast_chip(ram, _u32(ram, a + A["ES_PIECES"])), "list": _u32(ram, a + A["ES_LIST"]),
         "buf": _u16(ram, a + A["ES_BUF"]), "src": _u16(ram, a + A["ES_SRC"]),
         "frame": _u32(ram, a + A["ES_FRAME"]), "snapframe": _u32(ram, a + A["ES_SNAPFRAME"])}
    s["vref"] = s["tag"] - (1 if s["src"] == A["SNS_VERTB"] else 0)
    return s


def slot_pieces(ram: bytes, s: dict) -> np.ndarray:
    """int32[n, 5]: x, y, tile, attr, flags of the slot's piece list (draw order)."""
    n, a = s["npieces"], s["pieces"]
    if n == 0 or not (0 < a and a + 8 * n <= len(ram)):
        return np.zeros((0, 5), np.int32)
    raw = np.frombuffer(ram, dtype=np.uint8, count=8 * n, offset=a).reshape(n, 8)
    x = raw[:, 0].astype(np.int32) << 8 | raw[:, 1]
    y = raw[:, 2].astype(np.int32) << 8 | raw[:, 3]
    x = np.where(x & 0x8000, x - 0x10000, x)
    y = np.where(y & 0x8000, y - 0x10000, y)
    t = raw[:, 4].astype(np.int32) << 8 | raw[:, 5]
    return np.stack([x, y, t, raw[:, 6].astype(np.int32), raw[:, 7].astype(np.int32)], 1)


def slot_vram(ram: bytes, s: dict) -> tuple[bytes | None, bytes | None]:
    def rd(a):
        return bytes(ram[a:a + 0x1000]) if 0 < a <= len(ram) - 0x1000 else None
    return rd(s["fgvram"]), rd(s["bgvram"])


def read_alloc(ram: bytes, ex: int) -> dict:
    """r_export version 2 (M3 S1): cur's allocator record EX_ALLOC (m2api.i AR_*): tag = cur's snapshot,
    nfirst / nmove / novf / nout = first loads, moves, overflow snapshots and left-out slot-snapshots
    (cumulative since r_init, at that snapshot), nscr = slots on screen, scr / out = bitmaps of the slots
    on screen / left out (bit s = slot s = 16 * layer + palette; a left-out slot is drawn in pal2bank[s])."""
    A = api()
    a = ex + A["EX_ALLOC"]
    r = {k[3:].lower(): _u32(ram, a + A[k]) for k in ("AR_TAG", "AR_NFIRST", "AR_NMOVE", "AR_NOVF", "AR_NOUT")}
    r["nscr"], r["flags"] = _u16(ram, a + A["AR_NSCR"]), _u16(ram, a + A["AR_FLAGS"])
    for k in ("scr", "out"):
        o = a + A["AR_" + k.upper()]
        r[k] = int.from_bytes(bytes(ram[o:o + 6]), "little")
    return r


def slot_p2b(ex: dict, name: str) -> np.ndarray:
    """The pal2bank of export slot name: prev's own table (EX_P2BPREV, version 3) for "prev", else cur's."""
    return ex["pal2bank_prev"] if name == "prev" else ex["pal2bank"]


def read_export(ram: bytes) -> dict:
    """Status block v3 and r_export (version 1-3; "alloc" = read_alloc from version 2, else None;
    "pal2bank_prev" = EX_P2BPREV (prev's table) from version 3, else the one "pal2bank": older exports
    still parse). Raises ValueError if they are not there."""
    A = api()
    if bytes(ram[STATUS:STATUS + 4]) != b"MUG1":
        raise ValueError("no status block ('MUG1' at $1FF000)")
    st = {k: _u32(ram, STATUS + A[k]) for k in ("ST_FRAMES", "ST_VBL", "ST_TICKS", "ST_VERSION", "ST_RSTART",
                                                 "ST_RDONE", "ST_RBLOCKS", "ST_RBLT", "ST_RFE", "ST_RSHOWN",
                                                 "ST_RMODE", "ST_RMISS", "ST_OVERRUN")}
    ex = _u32(ram, STATUS + A["ST_EXPORT"])
    if not (0 < ex <= len(ram) - A["EX_SIZE"]) or _u32(ram, ex + A["EX_MAGIC"]) != A["EX_MAGIC_V"]:
        raise ValueError(f"no r_export at status +$10 (${ex:06X}, version {st['ST_VERSION']})")
    p2b = np.frombuffer(ram, dtype=np.uint8, count=48, offset=ex + A["EX_PAL2BANK"]).astype(np.int32) & 15
    p2bp = (np.frombuffer(ram, dtype=np.uint8, count=48, offset=ex + A["EX_P2BPREV"]).astype(np.int32) & 15
            if _u16(ram, ex + A["EX_VERSION"]) >= 3 else p2b)   # version < 3: one table for both slots
    return {"status": st, "addr": ex, "version": _u16(ram, ex + A["EX_VERSION"]),
            "cur": read_slot(ram, ex + A["EX_CUR"]), "prev": read_slot(ram, ex + A["EX_PREV"]),
            "pal2bank": p2b, "pal2bank_prev": p2bp, "stats": _u32(ram, ex + A["EX_STATS"]),
            "piecemax": _u32(ram, ex + A["EX_PIECEMAX"]), "commits": _u32(ram, ex + A["EX_COMMITS"]),
            "alloc": read_alloc(ram, ex) if _u16(ram, ex + A["EX_VERSION"]) >= 2 else None}


RL_LONGS = ("RL_TAG", "RL_TICK", "RL_FSNAP", "RL_FDONE", "RL_FSHOWN", "RL_FECCK", "RL_DECCCK", "RL_CELLCCK",
            "RL_BLTCCK", "RL_WDRAW", "RL_WREST", "RL_HDRAW", "RL_HREST", "RL_PFWORDS", "RL_COMPWORDS", "RL_WORDS")
RL_WORDS_ = ("RL_BLOCKS", "RL_SEGS", "RL_NPIECES", "RL_NOBJ", "RL_NOBJDRAWN", "RL_NHUDDRAWN", "RL_TACC", "RL_TMISS",
             "RL_OACC", "RL_OMISS", "RL_CACC", "RL_CMISS", "RL_SRC", "RL_FLAGS", "RL_NCLEAN", "RL_NCOLS",
             "RL_NCCOPY", "RL_NCOMP", "RL_BUF")


def read_ring(ram: bytes) -> tuple[int, list[tuple[int, dict]]]:
    """(records written, [(index, record)]) of the per-render ring (RL_*) still in RAM."""
    A = api()
    stats = A["MAP_R_STATS"]
    count = _u32(ram, stats + A["RT_LOGCOUNT"])
    n = _u32(ram, stats + A["RT_LOGN"]) or A["MAP_RLOG_N"]
    size = _u32(ram, stats + A["RT_LOGSIZE"]) or A["RL_SIZE"]
    base = _u32(ram, stats + A["RT_LOG"]) or A["MAP_R_LOG"]
    out = []
    for i in range(max(0, count - n), count):
        a = base + (i % n) * size
        rec = {k[3:].lower(): _u32(ram, a + A[k]) for k in RL_LONGS}
        rec.update({k[3:].lower(): _u16(ram, a + A[k]) for k in RL_WORDS_})
        out.append((i, rec))
    return count, out


def read_stats(ram: bytes) -> dict:
    A = api()
    s = A["MAP_R_STATS"]
    return {k[3:].lower(): _u32(ram, s + A[k]) for k in ("RT_BLTMAX", "RT_FEMAX", "RT_SNAPVB", "RT_SNAPTE",
                                                          "RT_LATESEEN", "RT_DEADLINE", "RT_OVERRUN",
                                                          "RT_LONGTICK", "RT_SEGMENTS", "RT_BQERR",
                                                          "RT_MODEMISS", "RT_DECMISS", "RT_LOGCOUNT")}


# ---------------------------------------------------------------------------- rendering
class Renderer:
    """(bank, pen) pictures of the window in M2's terms (ref_render.py's model)."""

    def __init__(self):
        self.t = tiles()
        self._tm: dict = {}

    def layer(self, vram: bytes) -> tuple[np.ndarray, np.ndarray]:
        key = hash(vram)
        hit = self._tm.get(key)
        if hit is not None and hit[0] == vram:
            return hit[1], hit[2]
        import ref_render
        pen, pal = ref_render.tilemap_pixels(vram, self.t["bgtiles"])
        if len(self._tm) > 24:
            self._tm.clear()
        self._tm[key] = (vram, pen.astype(np.uint8), pal.astype(np.uint8))
        return self._tm[key][1], self._tm[key][2]

    def render(self, fgvram: bytes | None, bgvram: bytes | None, bgx: int, bgy: int, fgx: int, fgy: int,
               pieces: np.ndarray, pal2bank: np.ndarray, modemiss: bool = False) -> dict:
        """pieces: int[n, >=4] (window x, window y, tile, attr) in draw order.
        -> {'val': uint8[240,320] bank*16+pen, 'layer': uint8, 'piece': int16 (-1 = none)}"""
        val = np.zeros((WIN_H, WIN_W), np.uint8)
        layer = np.full((WIN_H, WIN_W), 255, np.uint8)
        ys = np.arange(VIS_Y0, VIS_Y0 + WIN_H)
        xs = np.arange(WIN_W)
        p2b = np.asarray(pal2bank, np.int32)
        if bgvram is not None:
            pen, pal = self.layer(bgvram)
            yy, xx = (ys[:, None] + bgy) & 511, (xs[None, :] + bgx) & 511
            val[:] = p2b[16 * LAYER_BG + pal[yy, xx]] * 16 + pen[yy, xx]
            layer[:] = LAYER_BG
        if fgvram is not None:
            pen, pal = self.layer(fgvram)
            fx = bgx if modemiss else fgx
            yy, xx = (ys[:, None] + fgy) & 511, (xs[None, :] + fx) & 511
            p0, c0 = pen[yy, xx], pal[yy, xx]
            m = p0 != 0
            val[m] = (p2b[16 * LAYER_FG + c0] * 16 + p0)[m]
            layer[m] = LAYER_FG
        pidx = np.full((WIN_H, WIN_W), -1, np.int16)
        spr = self.t["sprites"]
        for k, (x, y, t, a) in enumerate(np.asarray(pieces)[:, :4].tolist()):
            if x <= -16 or x >= WIN_W or y <= -16 or y >= WIN_H:
                continue
            img = spr[t % N_SPR]
            if a & 0x80:
                img = img[:, ::-1]
            y0, y1, x0, x1 = max(y, 0), min(y + 16, WIN_H), max(x, 0), min(x + 16, WIN_W)
            sub = img[y0 - y:y1 - y, x0 - x:x1 - x]
            m = sub != 0
            if not m.any():
                continue
            v = val[y0:y1, x0:x1]
            v[m] = (int(p2b[16 * LAYER_SPR + (a & 15)]) * 16 + sub)[m]
            layer[y0:y1, x0:x1][m] = LAYER_SPR
            pidx[y0:y1, x0:x1][m] = k
        return {"val": val, "layer": layer, "piece": pidx}

    def render_slot(self, ram: bytes, s: dict, pal2bank, piece_y0: int = PIECE_Y0) -> dict | None:
        fg, bg = slot_vram(ram, s)
        if bg is None and fg is None:
            return None
        pcs = slot_pieces(ram, s).copy()
        pcs[:, 1] -= piece_y0
        A = api()
        return self.render(fg, bg, s["bgx"], s["bgy"], s["fgx"], s["fgy"], pcs, pal2bank,
                           bool(s["flags"] & A["SNF_MODEMISS"]))

    def render_mame(self, st: dict, pal2bank=None, fg_lag: bool = False) -> dict:
        """R(V) of a MAME state (MameRef.r_state) in (bank, pen); pal2bank default identity."""
        p2b = np.tile(np.arange(16), 3) if pal2bank is None else pal2bank
        pcs = mame_sprites(st["spr"])
        fgx, fgy = (st["fgx_lag"], st["fgy_lag"]) if fg_lag else (st["fgx"], st["fgy"])
        return self.render(st["vram0"], st["vram1"], st["bgx"], st["bgy"], fgx, fgy, pcs, p2b)


def mame_sprites(spr: np.ndarray) -> np.ndarray:
    """MAME sprite RAM words uint16[1024, 8] -> int[n, 6] of every entry: window x, window y, tile,
    attr (flip | palette), entry index, zero flag; RAM order (= draw order)."""
    w = np.asarray(spr, dtype=np.int64)
    attr = w[:, 1]
    x = (w[:, 0] & 0xFF) + ((attr >> 5) & 1) * 256 - 28
    y = (w[:, 4] & 0xFF) + ((attr >> 4) & 1) * 256 - 16 - VIS_Y0
    tile = (((w[:, 2] & 0xFF) << 8) | (w[:, 3] & 0xFF)) % N_SPR
    zero = ((w[:, :5] & 0xFF) == 0).all(1)
    return np.stack([x, y, tile, attr & 0x8F, np.arange(len(w)), zero], 1)


def pieces_from_mame(spr: np.ndarray, src_vertb: bool = True) -> np.ndarray:
    """The normalised piece list (design 4.1) of a MAME sprite RAM image as the snapshot would
    build it: zero, off-window and blank pieces skipped, RAM order. -> int[n, 5] (x, y, tile,
    attr, flags) with window coordinates."""
    A = api()
    s = mame_sprites(spr)
    opaque = tiles()["spr_opaque"]
    x, y, t, e = s[:, 0], s[:, 1], s[:, 2], s[:, 4]
    keep = (s[:, 5] == 0) & (x > -16) & (x < WIN_W) & (y > -16) & (y < WIN_H) & opaque[t]
    s = s[keep]
    e = s[:, 4]
    fl = np.where((e >= 550) & (e <= 867), A["PCF_HUD"], 0)
    fl |= np.where((e >= 50) & (e <= 349) & (not src_vertb), A["PCF_REC"], A["PCF_FIXED"])
    return np.stack([s[:, 0], s[:, 1], s[:, 2], s[:, 3], fl], 1).astype(np.int32)


def compare_pieces(got: np.ndarray, want: np.ndarray, piece_y0: int = PIECE_Y0) -> dict:
    """Export piece list vs the normalised MAME list: (x, y, tile, attr & $8F) in order."""
    g = np.asarray(got)[:, :4].copy()
    g[:, 1] -= piece_y0
    g[:, 3] &= 0x8F
    w = np.asarray(want)[:, :4]
    res = {"n_export": len(g), "n_mame": len(w), "equal": bool(len(g) == len(w) and (g == w).all())}
    if not res["equal"]:
        n = min(len(g), len(w))
        d = np.nonzero((g[:n] != w[:n]).any(1))[0]
        res["first_diff"] = int(d[0]) if len(d) else n
        for dy in (8, -8):          # diagnose a y-origin mix-up
            gg = g.copy()
            gg[:, 1] -= dy
            if len(gg) == len(w) and (gg == w).all():
                res["equal_with_y_offset"] = dy
        if len(g) == len(w) and sorted(map(tuple, g.tolist())) == sorted(map(tuple, w.tolist())):
            res["same_set_other_order"] = True
    return res


# ---------------------------------------------------------------------------- MAME states
LIST_FLAG = 0x19E          # work RAM offset of the list-ready flag (bit 0; design 2.3, A5 + $19E)
# The game's record list (docs/spr-renderer.md 2, confirmed by T3 against MAME dumps): 5-byte
# records (low bytes of sprite words 0-4) from A5 + $C7A up to the end pointer at A5 + $168; the
# previous upload's high-water pointer into sprite RAM at A5 + $C76 (MAME addresses, $200000 +
# 16 x entry). Body V, if the flag is set, copies record k to entry 50 + k and clears the tile
# words (2, 3) of the entries after the new end up to the high-water entry.
LIST_END, LIST_HW, LIST_RECS = 0x168, 0xC76, 0xC7A
WRAM_BASE, SPRRAM_MAME = 0x1C0000, 0x200000
# Rules for the record-list range (entries 50-349) of R(V), docs/m2-reference.md 2.3:
# The default is "records" since T6 (on T4's evidence: against the write log's truth it is right in
# all 31,928 capture frames of the five references, "flag" wrong in 22; m2-reference.md 2.3/2.4).
#   flag    (the default until T6) dump V + 1 if the flag is set in dumps V and V + 1 (body V uploaded the list
#           and tick V built the next one), else dump V: with the flag clear in V the body uploads
#           nothing, and with the flag clear in V + 1 tick V wrote the range directly, so dump
#           V + 1's range is tick V's (it belongs to R(V + 1), the fixed-entry timing);
#   records body V's upload applied to dump V's sprite RAM from dump V's work RAM (the record
#           list, its end and the high water; T3's rule), dump V as it is with the flag clear: the
#           sprite RAM as body V leaves it, which is what both snapshot kinds read. Equal to
#           "flag" wherever tick V does not rewrite the range after the upload; it also gives the
#           game's picture where tick V does (stage vbl 13256). Needs work RAM of dump V (dumps,
#           or a capture with a list log, m2run.py ref --capture); without it: the "flag" rule;
#   flag-v  dump V + 1 if the flag is set in dump V (T4's first rule; wrong where tick V switches
#           to direct writes, attract vbl 2035 and 5488);
#   design  always dump V + 1 (m2-design section 11 as written).
LIST_RULES = ("flag", "records", "flag-v", "design")


def list_info(work: bytes | None) -> dict | None:
    """The record list in a work RAM image (64 KB from $1C0000, or the list log's slice: at least
    up to A5 + $C7A + 5 n): {flag, n, recs uint8[n, 5], hw (sprite entry of the high water)}."""
    if work is None or len(work) < LIST_RECS:
        return None
    flag = work[LIST_FLAG] & 1
    end = _u32(work, LIST_END)
    n = max(0, min(974, -(-(end - WRAM_BASE - LIST_RECS) // 5)))
    n = min(n, max(0, (len(work) - LIST_RECS) // 5))
    recs = np.frombuffer(bytes(work[LIST_RECS:LIST_RECS + 5 * n]), np.uint8).reshape(n, 5)
    hw = (_u32(work, LIST_HW) - SPRRAM_MAME) // 16
    return {"flag": flag, "n": n, "recs": recs, "hw": hw}


def apply_upload(spr: np.ndarray, li: dict) -> np.ndarray:
    """Body V's upload (flag set) applied to sprite RAM uint16[1024, 8]; a copy. High bytes are
    the copy loop's residue (MAME and the checker use the low bytes only), so they are cleared."""
    s = np.array(spr, dtype=np.uint16).reshape(1024, 8).copy()
    if not li["flag"]:
        return s
    n = li["n"]
    s[50:50 + n, :5] = li["recs"]
    if li["hw"] > 50 + n:
        s[50 + n:min(li["hw"] + 1, 1024), 2:4] = 0
    return s
# Rules for the scroll of R(V):
#   latch  (default) BG = MAME's latched BG of dump V + 1 (bg_scrollx/y), which equals the design
#          formula on V + 1's register shadow except where tick V wrote the scroll registers
#          after body V (the scene changes: the tick zeroes them, MAME's latch keeps body V's BG);
#          FG = the formula on V + 1's shadow, except in those frames: there the shadow no longer
#          holds body V's FG, and FG comes from dump V's shadow (the registers before body V; the
#          game's export agrees on the static scene-change screens of both references);
#          Where ticks V - 1 and V both wrote the registers, dump V's shadow holds tick V - 1's
#          zeros and the FG is wrong (stage vbl 121, m1_stage1 vbl 124: rvcheck on captures);
#          dumps do not hold body V's FG there, the write log does ("log");
#   design BG = (reg2 + 7, reg3 + 4), FG = (reg0 + 3, reg1 + 4) on V + 1's shadow;
#   log    the same formula on the registers after body V's last write, from the write log of
#          the reference (capture/writes.txt.gz of m2run.py ref --capture; WRITE_LOG below):
#          exact in every frame; where the log has no entry for V, the latch rule.
SCROLL_RULES = ("latch", "design", "log")


def _state(a: dict, b: dict, list_rule: str = "records", scroll_rule: str = "latch") -> dict:
    """Inputs of R(V) from MAME state V (a) and V + 1 (b): dicts with vram0, vram1, spr
    (uint16[1024, 8]), regs (shadow 0-3), eff (MAME's latched fg_x, fg_y, bg_x, bg_y), flag
    (list-ready bit, None = unknown) and optionally lst (list_info of V's work RAM)."""
    fa, fb = a.get("flag"), b.get("flag")
    li = a.get("lst")
    up = apply_upload(a["spr"], li) if li is not None else None
    if list_rule == "records" and up is not None:
        nxt, lcase = False, ("records" if li["flag"] else "direct")
    elif list_rule == "design" or fa is None:
        nxt, lcase = True, "design" if list_rule == "design" else "flag-unknown"
    elif not fa:
        nxt, lcase = False, "direct"                  # body V uploads nothing: the range of dump V
    elif list_rule == "flag-v" or fb is None or fb:
        nxt, lcase = True, "upload"                   # body V uploads: the range of dump V + 1
    else:
        nxt, lcase = False, "upload-then-direct"      # tick V wrote the range: dump V + 1 is R(V + 1)'s
    if list_rule == "records" and up is not None:
        spr = up                                      # = dump V's sprite RAM when the flag is clear
    else:
        spr = np.array(a["spr"], dtype=np.uint16).reshape(1024, 8).copy()
    if nxt:
        spr[50:350] = np.asarray(b["spr"], dtype=np.uint16).reshape(1024, 8)[50:350]
    # the upload model against MAME: body V's upload (from V's work RAM) vs dump V + 1's list range;
    # they differ only where tick V rewrote the range after the upload (or the model is wrong)
    up_eq = None
    if up is not None:
        nb = np.asarray(b["spr"], dtype=np.uint16).reshape(1024, 8)
        up_eq = bool(((up[50:350, :5] & 0xFF) == (nb[50:350, :5] & 0xFF)).all())
    r0, r1, r2, r3 = (int(v) for v in b["regs"])
    eff1 = [int(v) & 511 for v in b["eff"]]
    bg_f = ((r2 + 7) & 511, (r3 + 4) & 511)
    fg_f = ((r0 + 3) & 511, (r1 + 4) & 511)
    tick_wrote = bg_f != (eff1[2], eff1[3])
    scase = "shadow"
    bg, fg = bg_f, fg_f
    if scroll_rule == "log" and a.get("bend") is not None:
        e0, e1, e2, e3 = (int(v) for v in a["bend"])
        bg, fg = ((e2 + 7) & 511, (e3 + 4) & 511), ((e0 + 3) & 511, (e1 + 4) & 511)
        scase = "log-tick-wrote" if tick_wrote else "log"
    elif scroll_rule in ("latch", "log") and tick_wrote:
        q0, q1 = (int(v) for v in a["regs"][:2])
        bg, fg = (eff1[2], eff1[3]), ((q0 + 3) & 511, (q1 + 4) & 511)
        scase = "tick-wrote-registers"
    return {"vram0": bytes(a["vram0"]), "vram1": bytes(a["vram1"]), "spr": spr, "list_from_next": nxt,
            "pal": a.get("pal"), "pal_next": b.get("pal"),     # palette RAM of states V, V + 1 (RGB mode)
            "list_case": lcase, "scroll_case": scase, "tick_wrote_scroll": bool(tick_wrote),
            "flag_v": fa, "flag_v1": fb, "nrec": (li["n"] if li is not None else None), "upload_eq_next": up_eq,
            "bgx": bg[0], "bgy": bg[1], "fgx": fg[0], "fgy": fg[1],
            "bgx_formula": bg_f[0], "bgy_formula": bg_f[1],
            "fgx_lag": eff1[0], "fgy_lag": eff1[1], "bgx_mame": eff1[2], "bgy_mame": eff1[3]}


class MameRef:
    """MAME states from a reference directory (tools/analysis/m1_ref.py run; dumps/vNNNNNN.*).
    list_rule and scroll_rule: see LIST_RULES and SCROLL_RULES above (defaults "records" and
    "latch", docs/m2-reference.md 2.3)."""

    def __init__(self, ref: Path, list_rule: str = "records", scroll_rule: str = "latch", writes: Path | None = None):
        self.ref = Path(ref)
        if list_rule not in LIST_RULES or scroll_rule not in SCROLL_RULES:
            raise ValueError(f"list rule {list_rule!r} / scroll rule {scroll_rule!r}")
        self.list_rule = list_rule
        self.scroll_rule = scroll_rule
        self.wl = _scroll_log(scroll_rule, Path(writes) if writes else self.ref / "capture" / WRITE_LOG)
        self.dumps = {int(p.name[1:7]): p.parent / p.name[:7] for p in (self.ref / "dumps").glob("v*.regs.json")}
        self._c: dict = {}

    def has(self, v: int) -> bool:
        return v in self.dumps and v + 1 in self.dumps

    def _raw(self, v: int) -> dict:
        if v not in self._c:
            if len(self._c) > 64:
                self._c.clear()
            b = self.dumps[v]
            regs = json.loads(Path(str(b) + ".regs.json").read_text())
            rd = lambda s: Path(str(b) + s).read_bytes()  # noqa: E731
            work = rd(".work.bin") if Path(str(b) + ".work.bin").exists() else None
            self._c[v] = {"vram0": rd(".vram0.bin"), "vram1": rd(".vram1.bin"),
                          "spr": np.frombuffer(rd(".spr.bin"), dtype=">u2").astype(np.uint16).reshape(1024, 8),
                          "pal": rd(".pal.bin"), "regs": regs["regs"],
                          "flag": (work[LIST_FLAG] & 1) if work is not None else None, "lst": list_info(work),
                          "eff": (regs["fg_scrollx"], regs["fg_scrolly"], regs["bg_scrollx"], regs["bg_scrolly"]),
                          "png": Path(str(b) + ".png")}
        return self._c[v]

    def raw(self, v: int) -> dict | None:
        return self._raw(v) if v in self.dumps else None

    def r_state(self, v: int) -> dict | None:
        """Inputs of R(v): needs dumps v and v + 1."""
        if not self.has(v):
            return None
        return _state(_with_bend(self._raw(v), self.wl, v), self._raw(v + 1), self.list_rule, self.scroll_rule)


def _scroll_log(scroll_rule: str, path: Path) -> dict | None:
    """The write log for scroll rule "log" (else None); an error if it is missing."""
    if scroll_rule != "log":
        return None
    if not path.exists():
        raise ValueError(f"scroll rule log: no write log {path} (m2run.py ref --capture)")
    return read_write_log(path)


def _with_bend(st: dict, wl: dict | None, v: int) -> dict:
    """State V with body V's registers from the write log (scroll rule "log")."""
    if wl is None or v not in wl:
        return st
    return dict(st, bend=wl[v]["end"])


LIST_LOG = "lists.bin.gz"     # next to capture.vfr.gz: the record list of every frame (m2run.py ref --capture)
LIST_LOG_HDR = struct.Struct(">4sIIBIH")   # 'LST1', frame, end pointer, flag byte, high-water pointer, n


def read_list_log(path: Path, need: set[int] | None = None) -> dict[int, dict]:
    """The list log of a capture (m2run.py ref --capture: per frame, at the same point as the capture
    frame, the end pointer A5 + $168, the flag byte A5 + $19E, the high water A5 + $C76 and the
    5-byte records) -> {frame: list_info-style dict}."""
    import gzip
    out: dict[int, dict] = {}
    with gzip.open(path, "rb") as f:
        while True:
            h = f.read(LIST_LOG_HDR.size)
            if len(h) < LIST_LOG_HDR.size:
                break
            magic, fr, _end, flag, hw, n = LIST_LOG_HDR.unpack(h)
            if magic != b"LST1":
                raise ValueError(f"{path}: bad list log record at frame {fr}")
            recs = f.read(5 * n)
            if need is None or fr in need:
                out[fr] = {"flag": flag & 1, "n": n, "recs": np.frombuffer(recs, np.uint8).reshape(n, 5),
                           "hw": (hw - SPRRAM_MAME) // 16}
    return out


class CaptureRef:
    """MAME states from a capture stream (tools/mame/lua/video_capture.lua): capture frame f is the
    state at the IRQ entry of vbl f (m2_workload.py, checked against the reference dumps). The
    frames needed are read in one pass (`want`: the vbls V whose R(V) will be asked for). Work RAM
    is in the stream only every VIDEO_RAM_EVERY frames; a list log next to the stream
    (lists.bin.gz, written by m2run.py ref --capture) gives the list flag and the record list of
    every frame. Without either, the list rule falls back to "design" (list_case
    "flag-unknown"): use dump pairs or a capture with a list log where it matters."""

    def __init__(self, path: Path, want: set[int], list_rule: str = "records", scroll_rule: str = "latch",
                 list_log: Path | None = None, writes: Path | None = None):
        from video_capture_io import read_capture
        if list_rule not in LIST_RULES or scroll_rule not in SCROLL_RULES:
            raise ValueError(f"list rule {list_rule!r} / scroll rule {scroll_rule!r}")
        self.list_rule = list_rule
        self.scroll_rule = scroll_rule
        self.wl = _scroll_log(scroll_rule, Path(writes) if writes else Path(path).parent / WRITE_LOG)
        need = set(want) | {v + 1 for v in want}
        ll = Path(list_log) if list_log else Path(path).parent / LIST_LOG
        lists = read_list_log(ll, need) if ll.exists() else {}
        self.list_log = str(ll) if ll.exists() else None
        self.f: dict = {}
        for fr in read_capture(Path(path)):
            if fr.frame in need:
                li = list_info(bytes(fr.ram)) if fr.ram is not None else lists.get(fr.frame)
                self.f[fr.frame] = {"vram0": fr.vram0.astype(">u2").tobytes(), "vram1": fr.vram1.astype(">u2").tobytes(),
                                    "spr": fr.spr.copy(), "regs": fr.regs, "eff": fr.scroll,
                                    "pal": np.asarray(fr.pal, np.uint16).copy(),
                                    "flag": li["flag"] if li is not None else None, "lst": li}
            if self.f and fr.frame > max(need):
                break

    def has(self, v: int) -> bool:
        return v in self.f and v + 1 in self.f

    def r_state(self, v: int) -> dict | None:
        if not self.has(v):
            return None
        return _state(_with_bend(self.f[v], self.wl, v), self.f[v + 1], self.list_rule, self.scroll_rule)


class MultiRef:
    """Several MAME references in order of preference (for example a reference directory's dump
    pairs, then a capture stream): R(V) comes from the first one that has states V and V + 1; the
    state's "source" names it."""

    def __init__(self, refs: list[tuple[str, object]]):
        self.refs = list(refs)

    def has(self, v: int) -> bool:
        return any(r.has(v) for _, r in self.refs)

    def r_state(self, v: int) -> dict | None:
        for name, r in self.refs:
            st = r.r_state(v)
            if st is not None:
                st["source"] = name
                return st
        return None


# ---------------------------------------------------------------------------- frame check
def choose_slot(ex: dict, st: dict, rule: str = "auto") -> tuple[str | None, str]:
    """Which export slot must be on screen. rule: auto (tag stripe, else frame stripe, else cur),
    cur, best (decided by the caller: the better of the two)."""
    cur, prev = ex["cur"], ex["prev"]
    if rule in ("auto", "tag") and st.get("tag12") is not None:
        for name in ("cur", "prev"):
            s = ex[name]
            if s["tag"] and (s["tag"] & 0xFFF) == st["tag12"]:
                return name, "tag-stripe"
        return None, "tag-stripe"
    if rule in ("auto", "frame") and st.get("frame") is not None:
        f = st["frame"]
        for name in ("cur", "prev"):
            s = ex[name]
            if s["tag"] and s["frame"] <= f:
                return name, "frame-stripe"
        return None, "frame-stripe"
    if rule == "best":
        return "best", "best"
    return ("cur" if cur["tag"] else None), "cur"


def check_frame(img: np.ndarray, ram: bytes, R: Renderer, ref=None, rule: str = "auto",
                piece_y0: int = PIECE_Y0, diff_png: Path | None = None, cache: dict | None = None,
                pieces_check: bool = False, mame_banks: str = "identity", mode: str = "pen", rgb_pal: str = "tag", pal_hist: dict | None = None) -> dict:
    """One screenshot + the chip RAM of the same frame. See the module doc for the rules.
    mame_banks: the banks of the MAME check (b): "identity" (bank = palette & 15, design 3.3 and
    11: the M2 table) or "export" (the export's own pal2bank, for a later milestone's table).
    mode: "pen" (default: the debug-palette shot in (bank, pen)), "rgb" (a real-colour shot, M3_DEBUGPAL=0,
    against MAME's RGB reference: _rgb_frame) or "rgbself" (a real-colour shot with no MAME reference, a bot
    play: each slot's own render through its buffer's palette list: _rgb_self; pal_hist: one dict the caller
    keeps over the frames it walks in order, see rgbself_keep)."""
    img = np.asarray(img)
    if img.shape[:2] != (FRAME_H, FRAME_W):
        raise ValueError(f"frame is {img.shape[1]}x{img.shape[0]}, expected {FRAME_W}x{FRAME_H}")
    ex = read_export(ram)
    stv = ex["status"]
    val, black = decode_screen(img)
    ox, oy = WIN_OFF
    win = val[oy:oy + WIN_H, ox:ox + WIN_W]
    sp = stripes(img)
    if sp["frame12"] is None and sp["tag12"] is not None:
        # T6 (T2's and T3's request): a frame stripe that starts a few rows late (the VERTB handler
        # ran late) shows only in the tag zone. A "tag" that is the frame counter of the frame just
        # shown and matches neither slot's tag is that frame stripe, not a tag stripe (the game
        # builds have no tag stripe); read it as the frame stripe instead of reporting no slot.
        f = unwrap12(sp["tag12"], stv["ST_FRAMES"])
        tags = {ex[n]["tag"] & 0xFFF for n in ("cur", "prev") if ex[n]["tag"]}
        if stv["ST_FRAMES"] - f <= 3 and sp["tag12"] not in tags:
            sp["frame12"], sp["tag12"], sp["late_frame_stripe"] = sp["tag12"], None, True
    if sp["frame12"] is not None:
        f = unwrap12(sp["frame12"], stv["ST_FRAMES"])
        if stv["ST_FRAMES"] - f <= 3:          # the frame just shown; otherwise not a frame stripe
            sp["frame"] = f
        else:
            sp["frame12"] = None
    res = {"ram_frames": stv["ST_FRAMES"], "vbl": stv["ST_VBL"], "ticks": stv["ST_TICKS"],
           "frame_stripe": sp.get("frame"), "tag_stripe": sp["tag12"], "commits": ex["commits"],
           "late_frame_stripe": bool(sp.get("late_frame_stripe")),
           "cur_tag": ex["cur"]["tag"], "prev_tag": ex["prev"]["tag"],
           "nonpen": int((win < 0).sum()), "picture": bool((win >= 0).any()),
           "pal2bank_identity": bool((np.asarray(ex["pal2bank"]) == np.tile(np.arange(16), 3)).all())}
    res["border_bad"] = border_bad(img, black, sp["frame12"] is not None or sp["tag12"] is not None)
    if mode == "rgb":
        return _rgb_frame(res, img, ex, R, ref, rule, sp, diff_png, rgb_pal)
    cache = {} if cache is None else cache
    exp = {}
    for name in ("cur", "prev"):
        s = ex[name]
        if not s["tag"]:
            continue
        key = ("slot", s["addr"] - ex["addr"], s["tag"], s["frame"], s["fgvram"], s["bgvram"], s["pieces"],
               s["npieces"], piece_y0, bytes(ram[s["pieces"]:s["pieces"] + 8 * s["npieces"]]) if s["npieces"] else b"",
               slot_vram(ram, s), tuple(slot_p2b(ex, name).tolist()), s["bgx"], s["bgy"], s["fgx"], s["fgy"], s["flags"])
        if key not in cache:
            if len(cache) > 12:
                cache.clear()
            cache[key] = R.render_slot(ram, s, slot_p2b(ex, name), piece_y0)
        exp[name] = cache[key]
    if mode == "rgbself":
        return _rgb_self(res, img, ram, ex, exp, rule, sp, diff_png, pal_hist)
    mis = {n: (int((win != e["val"]).sum()) if e is not None else None) for n, e in exp.items()}
    res["mismatch_by_slot"] = mis
    name, how = choose_slot(ex, sp, rule)
    if name == "best":
        cands = [n for n in mis if mis[n] is not None]
        name = min(cands, key=lambda n: (mis[n], n != "cur")) if cands else None
    res["slot"], res["slot_rule"] = name, how
    if name is None or name not in exp:
        res["status"] = "no-slot"
        res["self_mismatch"] = None
        return res
    s = ex[name]
    e = exp[name]
    res.update(tag=s["tag"], src=s["src"], vref=s["vref"], buf=s["buf"], commit_frame=s["frame"],
               snap_frame=s["snapframe"], lag_tag=stv["ST_VBL"] - 1 - s["tag"], lag_ref=stv["ST_VBL"] - 1 - s["vref"])
    if e is None:
        res["status"] = "no-shadow"          # the slot has no VRAM shadows (stub renderer)
        res["self_mismatch"] = None
    else:
        bad = win != e["val"]
        res["self_mismatch"] = int(bad.sum())
        other = [n for n in mis if n != name and mis[n] is not None]
        if other and res["self_mismatch"]:
            res["other_slot_mismatch"] = mis[other[0]]
        if bad.any():
            ys, xs = np.nonzero(bad)
            res["bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
            lay = e["layer"][bad]
            res["bad_by_layer"] = {k: int((lay == v).sum()) for k, v in (("fg", 0), ("bg", 1), ("spr", 2))}
        res["status"] = "exact" if res["self_mismatch"] == 0 and res["border_bad"] == 0 and res["nonpen"] == 0 \
            else "mismatch"
        if diff_png is not None and (bad.any() or res["border_bad"]):
            save_diff(Path(diff_png), img, e["val"], bad)
    if ref is not None:
        # (b) needs only the shown slot's tag and source, so it also runs for a slot without shadows
        rs = ref.r_state(s["vref"])
        if rs is None:
            res["mame_mismatch"] = None
        else:
            me = R.render_mame(rs, None if mame_banks == "identity"
                               else slot_p2b(ex, "prev" if s is ex["prev"] else "cur"))   # the shown slot's
            mb = win != me["val"]
            res["mame_mismatch"] = int(mb.sum())
            res["rv_list_case"], res["rv_scroll_case"] = rs["list_case"], rs["scroll_case"]
            if rs.get("source"):
                res["rv_source"] = rs["source"]
            if rs.get("upload_eq_next") is not None:
                res["rv_upload_eq_next"] = rs["upload_eq_next"]
            if e is not None:
                # what a pen-exact renderer of this slot gives against R(Vref): separates a snapshot
                # (export content) or R(V) mapping problem from a drawing problem
                res["slot_mame_mismatch"] = int((e["val"] != me["val"]).sum())
            if mb.any():
                lay = me["layer"][mb]
                res["mame_bad_by_layer"] = {k: int((lay == v).sum()) for k, v in (("fg", 0), ("bg", 1), ("spr", 2))}
                if diff_png is not None:
                    save_diff(Path(diff_png).with_name(Path(diff_png).stem + ".mame.png"), img, me["val"], mb)
            if pieces_check:
                want = pieces_from_mame(rs["spr"], s["src"] == api()["SNS_VERTB"])
                res["pieces"] = compare_pieces(slot_pieces(ram, s), want, piece_y0)
                fg, bg = slot_vram(ram, s)
                res["vram_equal"] = [fg == rs["vram0"] if fg else None, bg == rs["vram1"] if bg else None]
                res["scroll_equal"] = [s["bgx"], s["bgy"], s["fgx"], s["fgy"]] == [rs["bgx"], rs["bgy"], rs["fgx"], rs["fgy"]]
    return res


def _rgb_frame(res: dict, img: np.ndarray, ex: dict, R: Renderer, ref, rule: str, sp: dict,
               diff_png: Path | None = None, rgb_pal: str = "tag") -> dict:
    """check_frame's RGB mode (M3 S2, docs/m3-design.md 6; palette timing: M3 S3 item 88): the shot is real colour
    (no debug decode, no (bank, pen) self check); the reference is the shown slot's R(Vref) through the palette RAM
    rgb_pal picks, per slot: "tag" (default; m3s3d1) the palette RAM of the slot's TAG, which is what the port
    shows (ARC_PALETTE converted at the snapshot, m3s3_decisions.md point 7): state Vref's (rs["pal"]) at a tick-end
    snapshot (vref = tag), state Vref + 1's (rs["pal_next"]) at a VERTB fallback snapshot (vref = tag - 1: that
    VBL's body has already run); any other vref has no state at hand -> "no-ref". Forced controls: "v" state
    Vref's for every slot, "next" state Vref + 1's (MAME's own picture V + 1 = R(V) with state V + 1's palette,
    m3s2p / m3s2x). rgb_pal_state = the state that judged the row ("v" | "next"). rgb_compare; left out = cur's EX_ALLOC AR_OUT when its tag is cur's,
    else rgb_left_out_shared. self_mismatch = mame_mismatch = the error pixels (overflow is reported, not failed);
    status exact / mismatch as in pen mode (error 0 and border 0); "no-ref" when R(Vref) or the picked palette RAM
    is missing (run_verdict: a failure; the other state's palette is never a stand-in). rgb_timing = the compared
    pixels whose references through state Vref's and Vref + 1's palette RAM differ (q565): reported, never an
    error (None without both). Every ref's r_state needs state V + 1 (last frame, a dump without dump V + 1: None)."""
    ox, oy = WIN_OFF
    win = np.asarray(img)[oy:oy + WIN_H, ox:ox + WIN_W, :3].astype(np.uint8)
    res["nonpen"], res["picture"] = None, True
    al = ex.get("alloc")
    out: dict = {}
    if rgb_pal not in ("tag", "v", "next"):
        raise ValueError(f"rgb_pal {rgb_pal!r}: tag, v or next")
    res["rgb_pal"] = rgb_pal

    def pk(s):    # the slot's reference palette RAM: "pal" (state Vref's) / "pal_next" (Vref + 1's) / None
        if rgb_pal != "tag":
            return "pal" if rgb_pal == "v" else "pal_next"
        return {0: "pal", 1: "pal_next"}.get(s["tag"] - s["vref"])

    def one(name):
        if name not in out:
            s = ex[name]
            rs = ref.r_state(s["vref"]) if ref is not None and s["tag"] else None
            k = pk(s)
            if rs is None or k is None or rs.get(k) is None:
                out[name] = (rs, None, None)
            else:
                me = R.render_mame(rs, None)
                lo = al["out"] if name == "cur" and al is not None and al["tag"] == s["tag"] else None
                out[name] = (rs, rgb_compare(me["layer"], me["val"], rs[k], win, slot_p2b(ex, name), lo), me)
        return out[name][1]
    name, how = choose_slot(ex, sp, rule)
    if name == "best":
        cands = [n for n in ("cur", "prev") if ex[n]["tag"] and one(n) is not None]
        name = min(cands, key=lambda n: (one(n)["n_error"], n != "cur")) if cands else None
    res["slot"], res["slot_rule"] = name, how
    if name is None or not ex[name]["tag"]:
        res["status"], res["self_mismatch"], res["mismatch_by_slot"] = "no-slot", None, {}
        return res
    s, stv = ex[name], ex["status"]
    res.update(tag=s["tag"], src=s["src"], vref=s["vref"], buf=s["buf"], commit_frame=s["frame"],
               snap_frame=s["snapframe"], lag_tag=stv["ST_VBL"] - 1 - s["tag"], lag_ref=stv["ST_VBL"] - 1 - s["vref"])
    r = one(name)
    rs = out[name][0]
    res["mismatch_by_slot"] = {n: (x[1]["n_error"] if x[1] is not None else None) for n, x in out.items()}
    res["rgb_pal_state"] = {"pal": "v", "pal_next": "next"}.get(pk(s))    # the state that judges this row
    if r is None:
        res["status"], res["self_mismatch"], res["mame_mismatch"] = "no-ref", None, None
        return res
    res["rv_list_case"], res["rv_scroll_case"] = rs["list_case"], rs["scroll_case"]
    if rs.get("source"):
        res["rv_source"] = rs["source"]
    me, pv, pn = out[name][2], rs.get("pal"), rs.get("pal_next")
    res["rgb_timing"] = None
    if pv is not None and pn is not None:    # item 88: pixels the palette timing alone decides (never an error)
        alt = rgb_reference(me["layer"], me["val"], pn if pk(s) == "pal" else pv)
        res["rgb_timing"] = int(((q565(r["ref"]) != q565(alt)) & (rgb_slots(me["layer"], me["val"]) >= 0)).sum())
    res.update(rgb_compared=r["n_compared"], rgb_error=r["n_error"], rgb_overflow=r["n_overflow"],
               rgb_error_by_layer=r["error_by_layer"], rgb_overflow_by_layer=r["overflow_by_layer"],
               rgb_error_slots=r["error_slots"][:16], rgb_left_out=[int(x) for x in np.nonzero(r["left_out"])[0]],
               rgb_left_out_src=r["left_out_src"])
    res["self_mismatch"] = res["mame_mismatch"] = r["n_error"]
    if r["error"].any():
        ys, xs = np.nonzero(r["error"])
        res["bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    res["status"] = "exact" if r["n_error"] == 0 and res["border_bad"] == 0 else "mismatch"
    if diff_png is not None and (r["diff"].any() or res["border_bad"]):
        from PIL import Image
        shot = win.copy()
        shot[r["error"]], shot[r["overflow"]] = (255, 0, 255), (0, 255, 255)
        rr = r["ref"]
        refi = np.stack([(rr >> 16) & 255, (rr >> 8) & 255, rr & 255], -1).astype(np.uint8)
        dp = Path(diff_png)
        dp.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.concatenate([shot, refi], axis=1)).save(dp.with_name(dp.stem + ".rgb.png"))
    return res


def cop_table(ram: bytes, buf: int) -> np.ndarray | None:
    """The 256 colours (0xRRGGBB; index = bank * 16 + pen) in a buffer's palette list (M3_DEBUGPAL=0; m3s3i3): block
    MAP_COP_PAL_A (buf = BUF_A) / MAP_COP_PAL_B, src/hal/m2api.i's PL_* layout: colour v is in group v >> 5 (group 0
    at 0, group k >= 1 at k * PL_GRP - (PL_GRP - PL_LINK)), its high nibbles at the group's PL_COL + 4 * (v & 31),
    its low nibbles PL_PASS further. None when a colour's two moves are not there: a M3_DEBUGPAL=1 build (no lists)
    or a M2_STRIPE build (colour 0's moves are NOOPs there: not supported)."""
    A = api()
    if buf not in (A["BUF_A"], A["BUF_B"]):
        return None
    base = A["MAP_COP_PAL_B" if buf == A["BUF_B"] else "MAP_COP_PAL_A"]
    w = np.frombuffer(ram, dtype=">u2", count=A["PL_SIZE"] // 2, offset=base).astype(np.uint32)
    v = np.arange(256)
    g = v >> 5
    i = (np.where(g > 0, g * A["PL_GRP"] - (A["PL_GRP"] - A["PL_LINK"]), 0) + A["PL_COL"] + 4 * (v & 31)) // 2
    j = i + A["PL_PASS"] // 2
    reg = 0x180 + 2 * (v & 31)                  # MOVE COLORxx: the register word before each data word
    if not ((w[i - 1] == reg) & (w[j - 1] == reg)).all():
        return None
    r, gr, b = (((w[i] >> s) & 15) << 4 | ((w[j] >> s) & 15) for s in (8, 4, 0))
    return (r << 16 | gr << 8 | b).astype(np.uint32)


def ring_newest(ram: bytes) -> tuple[dict, list]:
    """({buffer: the newest snapshot tag into it that the per-render ring holds}, the ring's 3 newest records as
    [tag, buf, snapshot frame, src]); ({}, []) for a dump without a ring. The record is written at the snapshot
    (r_main.s RL_TAG / RL_BUF, before r_pal): the ring slot after the last counted one is read too and taken when
    its tag is newer than every counted one (a render in progress, should the count move only at its end)."""
    try:
        count, recs = read_ring(ram)
        recs = [r for _, r in recs]
        A = api()
        stats = A["MAP_R_STATS"]
        n = _u32(ram, stats + A["RT_LOGN"]) or A["MAP_RLOG_N"]
        size = _u32(ram, stats + A["RT_LOGSIZE"]) or A["RL_SIZE"]
        a = (_u32(ram, stats + A["RT_LOG"]) or A["MAP_R_LOG"]) + (count % n) * size
        nxt = {"tag": _u32(ram, a + A["RL_TAG"]), "buf": _u16(ram, a + A["RL_BUF"]),
               "fsnap": _u32(ram, a + A["RL_FSNAP"]), "src": None}
        top = max((r["tag"] for r in recs), default=0)
        if recs and top < nxt["tag"] <= top + 4096 and nxt["buf"] in (A["BUF_A"], A["BUF_B"]):
            recs.append(nxt)
    except Exception:
        return {}, []
    newest: dict = {}
    for r in recs:
        if r["tag"]:
            newest[r["buf"]] = max(newest.get(r["buf"], 0), r["tag"])
    top3 = sorted((r for r in recs if r["tag"]), key=lambda r: r["tag"])[-3:]
    return newest, [[r["tag"], r["buf"], r.get("fsnap"), r.get("src")] for r in top3]


def rgbself_keep(ram: bytes, hist: dict | None, ex: dict | None = None, newest: dict | None = None) -> None:
    """Mode rgbself's memory between frames (the caller walks the frames in order and passes one dict): each
    buffer's palette list as dumped, under (buffer, the newest snapshot tag into it). An entry is overwritten
    while its tag stays the newest, so what stays is the block as it was in the LAST dump before the next snapshot
    into that buffer. The 3 newest tags per buffer are kept. A caller may call it on frames it does not check."""
    if hist is None:
        return
    A = api()
    ex = read_export(ram) if ex is None else ex
    newest = ring_newest(ram)[0] if newest is None else newest
    for buf in (A["BUF_A"], A["BUF_B"]):
        t = max([newest.get(buf, 0)] + [ex[n]["tag"] for n in ("cur", "prev") if ex[n]["tag"] and ex[n]["buf"] == buf])
        tab = cop_table(ram, buf) if t else None
        if tab is not None:
            hist[(buf, t)] = tab
            for k in sorted(k for k in hist if k[0] == buf)[:-3]:
                del hist[k]


def _rgb_self(res: dict, img: np.ndarray, ram: bytes, ex: dict, exp: dict, rule: str, sp: dict,
              diff_png: Path | None = None, pal_hist: dict | None = None) -> dict:
    """check_frame's mode "rgbself" (m3s3x2): a real-colour shot (M3_DEBUGPAL=0) that has no MAME reference (a bot
    play: m2play.py, m2playx.py probe). The pen path's self check in RGB: each slot's own (bank, pen) render (exp)
    through ITS buffer's palette list (cop_table: the words r_pal converted at that slot's snapshot) against the
    shot, both RGB565. Slot rule, status and fields as in pen mode (exact = 0 px and border 0; nonpen None), plus
    status "no-list" (the buffer holds no palette list) and bad_by_bank (the bad pixels by bank = val >> 4).
    Limits: two values with one colour hide a swap (as on the screen); the conversion from ARC_PALETTE is not
    checked here (mode rgb against MAME checks it: m2accept's exact_*, cpu_* and plant_* jobs).
    The dump can be AHEAD of its picture (m3s3d1 6, m3s3x3 B): when the ring holds a snapshot newer than the slot
    INTO the slot's buffer, that render's r_pal has rewritten the block the dump holds. The slot is then judged
    through the block kept in pal_hist from the last dump before that snapshot (pal_block "kept"): the old
    picture under the NEW colours (a swap after the rewrite) is a mismatch. With no such block at hand the status
    is "block-ahead": not checkable, never exact (the callers count it apart). pal_block "dump" otherwise;
    pal_block_newer = that newer tag; ring = the ring's 3 newest [tag, buf, snapshot frame, src]."""
    ox, oy = WIN_OFF
    shot = np.asarray(img)[oy:oy + WIN_H, ox:ox + WIN_W, :3].astype(np.uint8)
    win = q565(shot)
    res["nonpen"], res["picture"] = None, True
    newest, ring3 = ring_newest(ram)
    tab, blk = {}, {}
    for n, e in exp.items():
        if e is None:
            tab[n], blk[n] = None, None
        elif newest.get(ex[n]["buf"], 0) > ex[n]["tag"]:       # a newer snapshot into this buffer: the block is ahead
            tab[n] = pal_hist.get((ex[n]["buf"], ex[n]["tag"])) if pal_hist is not None else None
            blk[n] = "kept" if tab[n] is not None else "ahead"
        else:
            tab[n], blk[n] = cop_table(ram, ex[n]["buf"]), "dump"
    rgbself_keep(ram, pal_hist, ex, newest)
    res["ring"] = ring3
    bad = {n: (q565(t)[exp[n]["val"]] != win if t is not None else None) for n, t in tab.items()}
    mis = {n: (int(b.sum()) if b is not None else None) for n, b in bad.items()}
    res["mismatch_by_slot"] = mis
    name, how = choose_slot(ex, sp, rule)
    if name == "best":
        cands = [n for n in mis if mis[n] is not None]
        name = min(cands, key=lambda n: (mis[n], n != "cur")) if cands else None
        if blk.get("cur") == "ahead" and (name is None or mis[name]):
            name = "cur"            # cur is not checkable and the other slot does not explain the shot: say so
    res["slot"], res["slot_rule"] = name, how
    if name is None or name not in exp:
        res["status"], res["self_mismatch"] = "no-slot", None
        return res
    s, e, b, stv = ex[name], exp[name], bad[name], ex["status"]
    res["pal_block"] = blk[name]
    if blk[name] in ("kept", "ahead"):
        res["pal_block_newer"] = newest.get(s["buf"])
    res.update(tag=s["tag"], src=s["src"], vref=s["vref"], buf=s["buf"], commit_frame=s["frame"],
               snap_frame=s["snapframe"], lag_tag=stv["ST_VBL"] - 1 - s["tag"], lag_ref=stv["ST_VBL"] - 1 - s["vref"])
    if b is None:
        res["status"] = "no-shadow" if e is None else "block-ahead" if blk[name] == "ahead" else "no-list"
        res["self_mismatch"] = None
        return res
    res["self_mismatch"] = int(b.sum())
    other = [n for n in mis if n != name and mis[n] is not None]
    if other and res["self_mismatch"]:
        res["other_slot_mismatch"] = mis[other[0]]
    if b.any():
        ys, xs = np.nonzero(b)
        res["bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        lay = e["layer"][b]
        res["bad_by_layer"] = {k: int((lay == v).sum()) for k, v in (("fg", 0), ("bg", 1), ("spr", 2))}
        bk, bn = np.unique(np.asarray(e["val"])[b] >> 4, return_counts=True)
        res["bad_by_bank"] = {int(k): int(c) for k, c in zip(bk, bn)}
    res["status"] = "exact" if res["self_mismatch"] == 0 and res["border_bad"] == 0 else "mismatch"
    if diff_png is not None and (b.any() or res["border_bad"]):
        from PIL import Image
        shot = shot.copy()
        shot[b] = (255, 0, 255)
        rr = tab[name][e["val"]]
        refi = np.stack([(rr >> 16) & 255, (rr >> 8) & 255, rr & 255], -1).astype(np.uint8)
        dp = Path(diff_png)
        dp.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.concatenate([shot, refi], axis=1)).save(dp.with_name(dp.stem + ".rgb.png"))
    return res


def run_verdict(rows: list[dict], mame: bool) -> dict:
    """Pass/fail of a run's checked frames (check_frame results, plus {"status": "error"} rows for
    dumps that could not be read). A run passes only if it has at least one checked frame and:
      - every frame is "exact" (self-check: window, border, every window pixel decodable), except
        "no-slot" frames before the first commit (commits == 0: nothing rendered is shown yet);
      - so "mismatch", "no-shadow" (the shown slot cannot be checked), "error", and "no-slot" after
        the first commit (the screen shows a render that is in no export slot: a commit or latency
        fault, found through the tag or frame stripe) are failures;
      - with a MAME reference (mame=True): every frame compared has 0 MAME mismatches, and at least
        one frame was compared. Frames whose R(Vref) has no dumps are reported, not failed;
      - no dump has a nonzero "decmiss" (r_stats RT_DECMISS: gfx_decode found a tile missing from
        the store and drew it transparent; T7). The count is cumulative, so every dump after the
        first miss fails.
    -> {"pass": bool, "failures": {kind: [vbl...]}, "excused": {...}, "mame_not_compared": [...]}"""
    fail = {"mismatch": [], "no_shadow": [], "no_slot": [], "error": [], "mame_mismatch": [], "store_miss": []}
    excused = {"no_slot_before_first_commit": []}
    not_cmp = []
    checked = 0
    for r in rows:
        v = r.get("vbl")
        st = r.get("status")
        if r.get("decmiss"):
            fail["store_miss"].append(v)
        if st == "no-slot" and not r.get("commits"):
            excused["no_slot_before_first_commit"].append(v)
            continue
        if st == "exact":
            checked += 1
        elif st == "mismatch":
            checked += 1
            fail["mismatch"].append(v)
        elif st == "no-shadow":
            fail["no_shadow"].append(v)
        elif st == "no-slot":
            fail["no_slot"].append(v)
        else:
            fail["error"].append(v)
        if mame and st in ("exact", "mismatch", "no-shadow"):
            if r.get("mame_mismatch") is None:
                not_cmp.append(v)
            elif r["mame_mismatch"]:
                fail["mame_mismatch"].append(v)
    mame_cmp = sum(1 for r in rows if r.get("mame_mismatch") is not None)
    ok = checked > 0 and not any(fail.values()) and (not mame or mame_cmp > 0)
    notes = []
    if checked == 0:
        notes.append("no frame could be checked")
    if mame and mame_cmp == 0:
        notes.append("MAME reference given but no frame had dumps Vref and Vref + 1")
    return {"pass": bool(ok), "checked_frames": checked, "failures": fail,
            "failure_count": {k: len(x) for k, x in fail.items()}, "excused": excused,
            "mame_compared": mame_cmp, "mame_not_compared": not_cmp, "notes": notes}


def verdict_selftest() -> dict:
    """run_verdict on synthetic rows: each failing kind alone must fail a run of exact frames; a
    no-slot frame before the first commit and a frame without MAME dumps must not."""
    ex = {"vbl": 10, "status": "exact", "commits": 3, "mame_mismatch": 0}
    cases = {
        "all_exact": ([ex], True, True),
        "mismatch": ([ex, {"vbl": 11, "status": "mismatch", "commits": 3, "mame_mismatch": 0}], True, False),
        "no_slot_after_commit": ([ex, {"vbl": 11, "status": "no-slot", "commits": 4}], True, False),
        "no_slot_before_first_commit": ([{"vbl": 1, "status": "no-slot", "commits": 0}, ex], True, True),
        "no_shadow": ([ex, {"vbl": 11, "status": "no-shadow", "commits": 4, "mame_mismatch": 0}], True, False),
        "error": ([ex, {"vbl": 11, "status": "error", "error": "no r_export"}], True, False),
        "mame_mismatch": ([ex, {"vbl": 11, "status": "exact", "commits": 4, "mame_mismatch": 7}], True, False),
        "mame_not_compared": ([ex, {"vbl": 11, "status": "exact", "commits": 4, "mame_mismatch": None}], True, True),
        "no_mame_frame": ([{"vbl": 11, "status": "exact", "commits": 4, "mame_mismatch": None}], True, False),
        "nothing_checked": ([{"vbl": 1, "status": "no-slot", "commits": 0}], False, False),
        "self_only_exact": ([{"vbl": 11, "status": "exact", "commits": 4}], False, True),
        "store_miss": ([ex, {"vbl": 11, "status": "exact", "commits": 4, "mame_mismatch": 0, "decmiss": 2}],
                       True, False),
        "store_miss_zero": ([ex, {"vbl": 11, "status": "exact", "commits": 4, "mame_mismatch": 0, "decmiss": 0}],
                            True, True),
    }
    out = {k: run_verdict(rows, mame)["pass"] == want for k, (rows, mame, want) in cases.items()}
    return {"cases": out, "pass": all(out.values())}


def pen_rgb(val: np.ndarray) -> np.ndarray:
    v = val.astype(np.int64)
    return np.stack([(v >> 4) * 17, (v & 15) * 17, np.full_like(v, 255)], -1).astype(np.uint8)


# ---------------------------------------------------------------------------- RGB mode (M3 S2)
# docs/m3-design.md section 6: the reference is MAME's (layer, palette, pen) through that frame's palette RAM
# (video_gfx.pal_rgb = MAME pal5bit); both sides are quantised to RGB565; a differing pixel is "overflow" when
# its slot (16 * layer + palette) is left out (has no bank), else "error" (must be 0).
PALRAM_BASE = np.array([0x100, 0x200, 0x000], np.int32)   # colour-RAM index base by layer: FG, BG, SPR


def palram_words(pal) -> np.ndarray:
    """Palette RAM as uint16[0x300]: a dump's .pal.bin bytes (big-endian words, measured m3s2i2) or words."""
    if isinstance(pal, (bytes, bytearray, memoryview)):
        return np.frombuffer(bytes(pal), dtype=">u2").astype(np.uint16)
    return np.asarray(pal, dtype=np.uint16)


def bits48(x: int) -> np.ndarray:
    """Slot bitmap (bit s = slot s, EX_ALLOC AR_SCR / AR_OUT) -> bool[48]."""
    return ((int(x) >> np.arange(48)) & 1).astype(bool)


def q565(rgb) -> np.ndarray:
    """uint8[..., 3] or 0xRRGGBB (integer array) -> RGB565 uint16 (r >> 3, g >> 2, b >> 3)."""
    a = np.asarray(rgb)
    if a.dtype == np.uint8 and a.ndim >= 1 and a.shape[-1] == 3:
        r, g, b = (a[..., i].astype(np.uint32) for i in range(3))
    else:
        a = a.astype(np.uint32)
        r, g, b = (a >> 16) & 255, (a >> 8) & 255, a & 255
    return (((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)).astype(np.uint16)


def rgb_slots(layer, val) -> np.ndarray:
    """Slot 16 * layer + palette per pixel of an identity render (val = palette * 16 + pen); -1 = no layer."""
    lay, v = np.asarray(layer).astype(np.int32), np.asarray(val).astype(np.int32)
    return np.where(lay < 3, 16 * lay + (v >> 4), -1)


def rgb_reference(layer, val, palram) -> np.ndarray:
    """0xRRGGBB per pixel of an identity render: pal_rgb(colour RAM)[base(layer) + palette * 16 + pen]; 0 = no layer."""
    from video_gfx import pal_rgb
    lay, v = np.asarray(layer).astype(np.int32), np.asarray(val).astype(np.int32)
    out = pal_rgb(palram_words(palram))[PALRAM_BASE[np.minimum(lay, 2)] + v]
    return np.where(lay < 3, out, 0).astype(np.uint32)


def rgb_left_out_shared(slots, pal2bank) -> np.ndarray:
    """Fallback left-out set (no allocator record, e.g. a prev frame): the on-screen slots whose bank is also
    another on-screen slot's. Lenient for the owner of a shared bank; strict (error) for a left-out slot whose
    bank's owner is off screen."""
    s = np.asarray(slots)
    on = np.zeros(48, bool)
    on[np.unique(s[s >= 0])] = True
    p2b = np.asarray(pal2bank, np.int32) & 15
    cnt = np.bincount(p2b[on], minlength=16)
    return on & (cnt[p2b] > 1)


def rgb_compare(layer, val, palram, amiga, pal2bank, left_out=None) -> dict:
    """The RGB check of one window (pure numpy, no I/O). layer, val: MAME's identity render (Renderer.render_mame
    with pal2bank None: val = palette * 16 + pen, layer 0 FG / 1 BG / 2 SPR / 255 none); palram: that frame's
    palette RAM (bytes or uint16[0x300]); amiga: the Amiga window, uint8[240, 320, 3] or 0xRRGGBB; pal2bank: the
    table the (bank, pen) check uses (int[48]); left_out: bool[48] or a slot bitmap (EX_ALLOC AR_OUT), None =
    rgb_left_out_shared. -> counts, left-out set, masks diff / error / overflow and the reference (0xRRGGBB)."""
    slots = rgb_slots(layer, val)
    ref = rgb_reference(layer, val, palram)
    if left_out is None:
        lo, src = rgb_left_out_shared(slots, pal2bank), "shared"
    elif isinstance(left_out, (int, np.integer)):
        lo, src = bits48(left_out), "given"
    else:
        lo, src = np.asarray(left_out, bool).reshape(48), "given"
    have = slots >= 0
    diff = (q565(ref) != q565(amiga)) & have
    over = diff & lo[np.maximum(slots, 0)]
    err = diff & ~over
    lay = np.asarray(layer)

    def by(m):
        return {k: int((lay[m] == v).sum()) for k, v in (("fg", LAYER_FG), ("bg", LAYER_BG), ("spr", LAYER_SPR))}
    return {"n_compared": int(have.sum()), "n_diff": int(diff.sum()), "n_error": int(err.sum()),
            "n_overflow": int(over.sum()), "error_by_layer": by(err), "overflow_by_layer": by(over),
            "error_slots": sorted({int(x) for x in slots[err]}), "left_out": lo, "left_out_src": src,
            "diff": diff, "error": err, "overflow": over, "ref": ref}


def save_diff(path: Path, img: np.ndarray, exp: np.ndarray, bad: np.ndarray):
    """Left: the screenshot's window with mismatches in magenta. Right: the expected picture."""
    from PIL import Image
    ox, oy = WIN_OFF
    shot = np.asarray(img)[oy:oy + WIN_H, ox:ox + WIN_W, :3].copy()
    shot[bad] = (255, 0, 255)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.concatenate([shot, pen_rgb(exp)], axis=1)).save(path)


# ---------------------------------------------------------------------------- R(V) on MAME data
# MAME's own record of what body V set up (m2run.py ref --capture writes it next to the capture
# stream; WRITE_LOG_LUA there). Per vbl interval [IRQ entry V, IRQ entry V + 1): the scroll-register
# shadow at the IRQ entry ("pre") and after body V's last write ("end"); per region the number of
# body writes (CPU interrupt mask 6 or more: the level-6 handler) and tick writes (mask below 6);
# "order", body writes that came after a tick write (0 expected); "listend" = 1 if LIST_END_LOG
# holds entries 50-349 as body V left them (saved at the first tick write into them in the
# interval). rvcheck takes the truth about R(V) from these logs, not from the R(V) rules it checks.
WRITE_LOG, LIST_END_LOG = "writes.txt.gz", "listend.bin.gz"
WL_REGIONS = ("vram0", "vram1", "fixed", "list", "scroll", "pal")
LIST_END_HDR = struct.Struct(">4siH")       # 'LEN1', vbl, bytes (4,800: entries 50-349)
# The scroll formula of m2-design section 11 (MAME's reg_w), stated again here on purpose: the
# check must not share code with _state, the mapping it checks.
RV_BG_OFF, RV_FG_OFF = (7, 4), (3, 4)


def rv_scroll(regs) -> tuple[int, int, int, int]:
    """(bgx, bgy, fgx, fgy) of a scroll-register image (reg0-3) by the design's formula."""
    r0, r1, r2, r3 = (int(x) for x in regs)
    return ((r2 + RV_BG_OFF[0]) & 511, (r3 + RV_BG_OFF[1]) & 511,
            (r0 + RV_FG_OFF[0]) & 511, (r1 + RV_FG_OFF[1]) & 511)


def read_write_log(path: Path) -> dict[int, dict]:
    """The write log (WRITE_LOG) -> {vbl: {pre, end, b_<region>, t_<region>, order, listend}}."""
    import gzip
    out: dict[int, dict] = {}
    with gzip.open(path, "rt") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            x = [int(t) for t in line.split()]
            d = {"pre": tuple(x[1:5]), "end": tuple(x[5:9]), "order": x[21], "listend": x[22]}
            for i, r in enumerate(WL_REGIONS):
                d["b_" + r], d["t_" + r] = x[9 + 2 * i], x[10 + 2 * i]
            out[x[0]] = d
    return out


def read_list_end(path: Path) -> dict[int, np.ndarray]:
    """LIST_END_LOG -> {vbl: uint16[300, 8], sprite entries 50-349 as body V left them}."""
    import gzip
    out: dict[int, np.ndarray] = {}
    with gzip.open(path, "rb") as f:
        while True:
            h = f.read(LIST_END_HDR.size)
            if len(h) < LIST_END_HDR.size:
                break
            magic, v, nb = LIST_END_HDR.unpack(h)
            if magic != b"LEN1":
                raise ValueError(f"{path}: bad record after vbl {v}")
            out[v] = np.frombuffer(f.read(nb), dtype=">u2").astype(np.uint16).reshape(-1, 8)
    return out


def _low5(s) -> np.ndarray:
    """The sprite bytes MAME and ref_render use: the low bytes of words 0-4."""
    return np.asarray(s, dtype=np.uint16).reshape(-1, 8)[:, :5] & 0xFF


def _rv_dump_states(ref: "MameRef", limit: int | None, v0: int, v1: int | None):
    vs = sorted(v for v in ref.dumps if ref.has(v) and v >= v0 and (v1 is None or v <= v1))
    for v in vs[:limit] if limit else vs:
        yield v, ref.raw(v), ref.raw(v + 1), ref.raw(v + 2)


def _rv_capture_states(path: Path, list_log: Path | None, limit: int | None, v0: int, v1: int | None):
    """(V, state V, state V + 1, state V + 2 or None) from a capture stream, every frame."""
    from video_capture_io import read_capture
    ll = Path(list_log) if list_log else Path(path).parent / LIST_LOG
    lists = read_list_log(ll) if ll.exists() else {}
    win: list[dict] = []
    n = 0

    def pair():
        a, b = win[0], win[1]
        c = win[2] if len(win) > 2 and win[2]["frame"] == a["frame"] + 2 else None
        return a["frame"], a, b, c

    for fr in read_capture(Path(path)):
        if fr.frame < v0:
            continue
        li = list_info(bytes(fr.ram)) if fr.ram is not None else lists.get(fr.frame)
        win.append({"frame": fr.frame, "vram0": fr.vram0.astype(">u2").tobytes(),
                    "vram1": fr.vram1.astype(">u2").tobytes(), "spr": fr.spr.copy(), "regs": fr.regs,
                    "eff": fr.scroll, "flag": li["flag"] if li is not None else None, "lst": li,
                    "png": None})
        if len(win) == 3:
            if v1 is not None and win[0]["frame"] > v1 or limit and n >= limit:
                return
            if win[1]["frame"] == win[0]["frame"] + 1:
                yield pair()
                n += 1
            win.pop(0)
    if len(win) >= 2 and win[1]["frame"] == win[0]["frame"] + 1 and (v1 is None or win[0]["frame"] <= v1) \
            and not (limit and n >= limit):
        yield pair()


# Planted faults in the mapping under test (rvcheck --plant): each must make rvcheck fail.
RV_PLANTS = {
    "fg_formula": "FG formula reg0 + 4 instead of + 3 (in _state's inputs)",
    "fg_lag": "R(V) keeps MAME's FG lag (decision 13.1-B violated)",
    "bg_formula": "BG formula reg2 + 8 instead of + 7 (in _state's inputs, before the scroll rule)",
    "bg_after_rule": "BG X + 1 after the scroll rule",
    "scroll_from_v": "scroll from dump V's shadow (one frame late)",
    "scroll_from_next": "scroll from dump V + 1's shadow everywhere (the design's scroll rule)",
    "list_from_v": "entries 50-349 always from dump V",
    "list_from_next": "entries 50-349 always from dump V + 1 (the design's list rule)",
    "fixed_from_next": "entries 0-49 and 350-1023 from dump V + 1",
    "vram_from_next": "VRAM from dump V + 1",
    "piece_order": "two different entries of 50-349 swapped",
    "piece_tile": "tile low byte of entry 50 XOR 1",
    "upload_model": "the upload model writes record k to entry 51 + k",
}


def _rv_plant_inputs(kind: str | None, a: dict, b: dict) -> tuple[dict, dict]:
    def bump(s, i):
        out = dict(s)
        for k in ("regs", "bend"):             # the formula's input wherever the rule reads it
            if s.get(k) is not None:
                r = [int(x) for x in s[k]]
                r[i] += 1
                out[k] = r
        return out
    if kind == "fg_formula":
        return bump(a, 0), bump(b, 0)
    if kind == "bg_formula":
        return bump(a, 2), bump(b, 2)
    return a, b


def _rv_plant_state(kind: str | None, rs: dict, a: dict, b: dict) -> None:
    A = np.asarray(a["spr"], dtype=np.uint16).reshape(1024, 8)
    B = np.asarray(b["spr"], dtype=np.uint16).reshape(1024, 8)
    if kind == "fg_lag":
        rs["fgx"], rs["fgy"] = rs["fgx_lag"], rs["fgy_lag"]
    elif kind == "bg_after_rule":
        rs["bgx"] = (rs["bgx"] + 1) & 511
    elif kind == "scroll_from_v":
        rs["bgx"], rs["bgy"], rs["fgx"], rs["fgy"] = rv_scroll(a["regs"])
    elif kind == "scroll_from_next":
        rs["bgx"], rs["bgy"], rs["fgx"], rs["fgy"] = rv_scroll(b["regs"])
    elif kind == "list_from_v":
        rs["spr"][50:350] = A[50:350]
    elif kind == "list_from_next":
        rs["spr"][50:350] = B[50:350]
    elif kind == "fixed_from_next":
        rs["spr"][:50], rs["spr"][350:] = B[:50], B[350:]
    elif kind == "vram_from_next":
        rs["vram0"], rs["vram1"] = bytes(b["vram0"]), bytes(b["vram1"])
    elif kind == "piece_order":
        lo = _low5(rs["spr"][50:350])
        nz = np.nonzero(lo.any(1))[0]
        for j in nz[1:]:
            if (lo[j] != lo[nz[0]]).any():
                i, j = 50 + int(nz[0]), 50 + int(j)
                rs["spr"][[i, j]] = rs["spr"][[j, i]]
                break
    elif kind == "piece_tile":
        rs["spr"][50, 3] ^= 1


def _apply_upload_shifted(spr: np.ndarray, li: dict) -> np.ndarray:
    s = _APPLY_UPLOAD(spr, li)
    if li["flag"] and li["n"]:
        m = min(li["n"], 1024 - 51)
        s[50, :5] = 0
        s[51:51 + m, :5] = li["recs"][:m]
    return s


_APPLY_UPLOAD = apply_upload
# gates of rvcheck, in the order they are tested (the doc names them; m2-reference.md 2.4)
RV_GATES = ("write_log", "aligned", "order", "body_writes", "listend", "vram", "sprites", "scroll",
            "mame_bg", "mame_fg_lag", "mame_fg_next", "upload", "model", "H", "R", "R_lag")
# the picture gates alone (with the log checks they rest on): rvcheck --picture-only and the
# second pass of rv_selftest show that the picture comparison with the log's classification
# catches a wrong mapping by itself, without the input gates vram, sprites and scroll
RV_PICTURE_GATES = ("write_log", "aligned", "order", "body_writes", "listend", "model", "H", "R", "R_lag")


def rvcheck(ref_dir: Path | None = None, limit: int | None = None, list_rule: str = "records",
            scroll_rule: str = "latch", writes: Path | None = None, capture: Path | None = None,
            list_log: Path | None = None, v0: int = 0, v1: int | None = None, plant: str | None = None,
            stop_on_fail: bool = False, gates: tuple[str, ...] | None = None) -> dict:  # noqa: C901
    """The R(V) mapping checked on MAME data alone (m2-design 12, T4; m2-reference.md 2.4).

    For every V with MAME states V and V + 1 (dump pairs of ref_dir, or every frame of a capture
    stream), R(V) is the mapping under test (_state with list_rule / scroll_rule). The truth is
    MAME's own record of body V (the write log, WRITE_LOG and LIST_END_LOG): the state body V
    leaves is dump V's VRAM and fixed entries (the log shows that bodies write neither), entries
    50-349 as the log saved them at the first tick write after body V (else dump V + 1's), and
    the scroll registers after body V's last write. S = MAME's own picture of [V, V + 1): dump
    V + 1's PNG, and in colour-RAM index ref_render's rendering of state V + 1 with MAME's latched
    scroll (the only form a capture stream has; "model" checks it against the PNG). Gates:
      write_log, aligned, order, body_writes, listend: the log exists, matches the reference
        (its register shadow at IRQ entries V and V + 1 equals the states'), has no body write
        after a tick write, shows no body write to VRAM or fixed entries, and has the saved list
        range wherever a tick wrote into it;
      vram, sprites, scroll: R(V)'s inputs equal the truth (sprites: low bytes of words 0-4 of all
        1,024 entries; scroll: the design's formula on body V's registers);
      mame_bg, mame_fg_lag, mame_fg_next: the formula agrees with MAME's latch: MAME's BG of
        [V, V + 1) is the formula on body V's registers (every frame); MAME's FG of [V, V + 1) is
        the formula on the registers before body V (the lag), where the tick wrote no scroll
        register; and MAME's FG of [V + 1, V + 2) is body V's (R(V)'s FG shows up one frame later);
      upload: the upload model (apply_upload of dump V's record list) equals the truth's entries
        50-349, every frame with dump V's work RAM (for every list rule);
      model, H: ref_render of state V + 1 equals the PNG; H(V) (VRAM and sprite RAM of V + 1, BG
        at R(V)'s BG, FG at MAME's latched FG) equals S: the sprite and BG timing;
      R, R_lag: frames are classified from MAME data and the log alone. A change frame is one
        where tick V changed what R(V) shows of body V: VRAM or the fixed entries differ between
        dumps V and V + 1, or entries 50-349 differ between the truth and dump V + 1. An FG frame
        is one where MAME's FG of [V, V + 1) is not body V's: body V moved the FG, or the tick
        wrote the scroll registers. Outside change frames R(V) must equal S, in FG frames with
        MAME's latched FG (R_lag(V) = S): the FG difference is only in FG frames.
    plant: one of RV_PLANTS (a fault in the mapping); stop_on_fail: stop at the first failing row;
    gates: count only these gates (e.g. RV_PICTURE_GATES)."""
    import gfx
    import ref_render
    from PIL import Image
    global apply_upload
    if list_rule not in LIST_RULES or scroll_rule not in SCROLL_RULES:
        raise ValueError(f"list rule {list_rule!r} / scroll rule {scroll_rule!r}")
    if plant is not None and plant not in RV_PLANTS:
        raise ValueError(f"plant {plant!r}: one of {', '.join(RV_PLANTS)}")
    t = tiles()
    if capture is not None:
        src = _rv_capture_states(Path(capture), list_log, limit, v0, v1)
        wl_path = Path(writes) if writes else Path(capture).parent / WRITE_LOG
    else:
        wl_path = Path(writes) if writes else Path(ref_dir) / "capture" / WRITE_LOG
        src = _rv_dump_states(MameRef(ref_dir, list_rule, scroll_rule, writes=wl_path), limit, v0, v1)
    wl = read_write_log(wl_path) if wl_path.exists() else None
    le_path = wl_path.parent / LIST_END_LOG
    le = read_list_end(le_path) if wl is not None and le_path.exists() else {}

    def index_img(vram0, vram1, spr, bgx, bgy, fgx, fgy):
        stt = ref_render.VideoState(vram0, vram1, b"\0" * 0x600,
                                    np.asarray(spr, dtype=np.uint16).astype(">u2").tobytes(), fgx, fgy, bgx, bgy)
        return ref_render.render_indexed(stt, {"bgtiles": t["bgtiles"], "sprites": t["sprites"]})

    rows: list[dict] = []
    if plant == "upload_model":
        apply_upload = _apply_upload_shifted
    try:
        for v, a, b, c in src:
            a1 = _with_bend(a, wl if scroll_rule == "log" else None, v)
            a2, b2 = _rv_plant_inputs(plant, a1, b)
            rs = _state(a2, b2, list_rule, scroll_rule)
            _rv_plant_state(plant, rs, a, b)
            planted = None
            if plant is not None:           # did the fault change R(V) (or the upload model) in this row?
                r0 = _state(a1, b, list_rule, scroll_rule) if plant != "upload_model" else None
                if r0 is None:
                    li = a.get("lst")
                    planted = bool(li is not None and li["flag"] and li["n"])
                else:
                    planted = bool(bytes(r0["vram0"]) != bytes(rs["vram0"]) or bytes(r0["vram1"]) != bytes(rs["vram1"])
                                   or (_low5(r0["spr"]) != _low5(rs["spr"])).any()
                                   or (r0["bgx"], r0["bgy"], r0["fgx"], r0["fgy"]) != (rs["bgx"], rs["bgy"], rs["fgx"], rs["fgy"]))
            L = wl.get(v) if wl is not None else None
            L1 = wl.get(v + 1) if wl is not None else None
            A = np.asarray(a["spr"], dtype=np.uint16).reshape(1024, 8)
            B = np.asarray(b["spr"], dtype=np.uint16).reshape(1024, 8)
            fx_l, fy_l, bx_m, by_m = (int(x) & 511 for x in b["eff"])
            row = {"v": v, "list_case": rs["list_case"], "scroll_case": rs["scroll_case"], "flag_v": rs.get("flag_v"),
                   "flag_v1": rs.get("flag_v1"), "nrec": rs.get("nrec"), "fail": []}
            if planted is not None:
                row["planted_changed"] = planted
            fail = row["fail"]
            row["log"] = L is not None
            if L is None:
                fail.append("write_log")
            else:
                row["aligned"] = (tuple(L["pre"]) == tuple(int(x) for x in a["regs"])
                                  and (L1 is None or tuple(L1["pre"]) == tuple(int(x) for x in b["regs"])))
                row["body_vram_fixed"] = L["b_vram0"] + L["b_vram1"] + L["b_fixed"]
                row["tick_scroll"] = L["t_scroll"] > 0
                row["tick_list"] = L["t_list"] > 0
                row["body_list"] = L["b_list"] > 0
                snap = le.get(v)
                row["listend_missing"] = bool((L["t_list"] > 0 or L["listend"]) and snap is None)
                for g, bad in (("aligned", not row["aligned"]), ("order", L["order"] != 0),
                               ("body_writes", row["body_vram_fixed"] != 0), ("listend", row["listend_missing"])):
                    if bad:
                        fail.append(g)
                # the truth: the video state as body V left it
                t_list = snap if snap is not None else B[50:350]
                T = A.copy()
                T[50:350] = t_list
                ts = rv_scroll(L["end"])
                row["scroll_truth"] = list(ts)
                row["vram_ok"] = bool(bytes(rs["vram0"]) == bytes(a["vram0"]) and bytes(rs["vram1"]) == bytes(a["vram1"]))
                bad_e = (_low5(rs["spr"]) != _low5(T)).any(1)
                row["spr_bad_list"] = int(bad_e[50:350].sum())
                row["spr_bad_fixed"] = int(bad_e.sum()) - row["spr_bad_list"]
                row["scroll_ok"] = (rs["bgx"], rs["bgy"], rs["fgx"], rs["fgy"]) == ts
                row["mame_bg_ok"] = (bx_m, by_m) == ts[:2]
                row["mame_fg_lag_ok"] = None if row["tick_scroll"] else (fx_l, fy_l) == rv_scroll(L["pre"])[2:]
                row["mame_fg_next_ok"] = None
                if c is not None and L1 is not None and not row["tick_scroll"] and L1["t_scroll"] == 0:
                    row["mame_fg_next_ok"] = tuple(int(x) & 511 for x in c["eff"][:2]) == ts[2:]
                row["upload_ok"] = None
                if a.get("lst") is not None:
                    row["upload_ok"] = bool((_low5(apply_upload(A, a["lst"])[50:350]) == _low5(t_list)).all())
                for g, bad in (("vram", not row["vram_ok"]), ("sprites", bool(bad_e.any())),
                               ("scroll", not row["scroll_ok"]), ("mame_bg", not row["mame_bg_ok"]),
                               ("mame_fg_lag", row["mame_fg_lag_ok"] is False),
                               ("mame_fg_next", row["mame_fg_next_ok"] is False),
                               ("upload", row["upload_ok"] is False)):
                    if bad:
                        fail.append(g)
                # classification from MAME data and the log alone
                row["vram_change"] = bool(bytes(a["vram0"]) != bytes(b["vram0"]) or bytes(a["vram1"]) != bytes(b["vram1"]))
                row["fixed_change"] = bool((np.concatenate([_low5(A[:50]), _low5(A[350:])]) !=
                                            np.concatenate([_low5(B[:50]), _low5(B[350:])])).any())
                row["list_change"] = bool((_low5(t_list) != _low5(B[50:350])).any())
                row["change"] = row["vram_change"] or row["fixed_change"] or row["list_change"]
                row["fg_moved"] = rv_scroll(L["end"])[2:] != rv_scroll(L["pre"])[2:]
                row["fg_frame"] = bool(row["fg_moved"] or row["tick_scroll"])
            if gates is not None:
                fail[:] = [g for g in fail if g in gates]
            if stop_on_fail and fail:
                rows.append(row)
                break
            # pictures (index: ref_render of MAME state V + 1 with its latched scroll stands for S)
            m_idx = index_img(b["vram0"], b["vram1"], B, bx_m, by_m, fx_l, fy_l)
            h_idx = index_img(b["vram0"], b["vram1"], B, rs["bgx"], rs["bgy"], fx_l, fy_l)
            r_idx = index_img(rs["vram0"], rs["vram1"], rs["spr"], rs["bgx"], rs["bgy"], rs["fgx"], rs["fgy"])
            if L is not None and {"vram", "sprites", "scroll"} & set(fail):
                # how much of the picture the wrong inputs change: R(V) against the truth's picture
                t_idx = index_img(a["vram0"], a["vram1"], T, *ts)
                row["R_vs_truth_index"] = int((r_idx != t_idx).sum())
            png = None
            if b.get("png") is not None and Path(b["png"]).exists():
                png = np.asarray(Image.open(b["png"]).convert("RGB"))
                lut = gfx.xrgb555_to_rgb(gfx.palram_words(b["pal"]))
            row["H_vs_mame_index"] = int((h_idx != m_idx).sum())
            row["R_vs_mame_index"] = int((r_idx != m_idx).sum())
            if png is not None:
                row["mame_model_vs_png"] = int((lut[m_idx] != png).any(-1).sum())
                row["H_vs_png"] = int((lut[h_idx] != png).any(-1).sum())
                row["R_vs_png"] = int((lut[r_idx] != png).any(-1).sum())
                if row["mame_model_vs_png"]:
                    fail.append("model")
            if row["H_vs_mame_index"] or row.get("H_vs_png"):
                fail.append("H")
            if L is not None and not row["change"]:
                if not row["fg_frame"]:
                    if row["R_vs_mame_index"] or row.get("R_vs_png"):
                        fail.append("R")
                else:
                    rl_idx = index_img(rs["vram0"], rs["vram1"], rs["spr"], rs["bgx"], rs["bgy"], fx_l, fy_l)
                    row["Rlag_vs_mame_index"] = int((rl_idx != m_idx).sum())
                    if png is not None:
                        row["Rlag_vs_png"] = int((lut[rl_idx] != png).any(-1).sum())
                    if row["Rlag_vs_mame_index"] or row.get("Rlag_vs_png"):
                        fail.append("R_lag")
            if gates is not None:
                fail[:] = [g for g in fail if g in gates]
            rows.append(row)
            if stop_on_fail and fail:
                break
    finally:
        apply_upload = _APPLY_UPLOAD
    summ = _rv_summary(rows, wl is not None)
    summ.update({"list_rule": list_rule, "scroll_rule": scroll_rule, "plant": plant,
                 "source": str(capture) if capture is not None else str(ref_dir), "write_log": str(wl_path)
                 if wl is not None else None})
    return {"summary": summ, "rows": rows}


def _rv_summary(rows: list[dict], have_log: bool) -> dict:
    def vs(sel, n=20):
        return [r["v"] for r in rows if sel(r)][:n]
    lg = [r for r in rows if r["log"]]
    plain = [r for r in lg if not r["change"]]
    hist_l: dict = {}
    hist_s: dict = {}
    for r in rows:
        hist_l[r["list_case"]] = hist_l.get(r["list_case"], 0) + 1
        hist_s[r["scroll_case"]] = hist_s.get(r["scroll_case"], 0) + 1
    gates = {}
    for g in RV_GATES:
        bad = [r["v"] for r in rows if g in r["fail"]]
        gates[g] = {"ok": not bad, "failed": len(bad), "first": bad[:20]}
    s = {
        "pairs": len(rows), "with_log": len(lg), "with_png": sum("H_vs_png" in r for r in rows),
        "gates": gates,
        "R_inputs": {"vram_ok": sum(r["vram_ok"] for r in lg),
                     "sprites_ok": sum(r["spr_bad_list"] + r["spr_bad_fixed"] == 0 for r in lg),
                     "scroll_ok": sum(r["scroll_ok"] for r in lg)},
        "mame_scroll": {"bg_ok": sum(r["mame_bg_ok"] for r in lg),
                        "fg_lag_ok": sum(r["mame_fg_lag_ok"] is True for r in lg),
                        "fg_lag_applicable": sum(r["mame_fg_lag_ok"] is not None for r in lg),
                        "fg_next_ok": sum(r["mame_fg_next_ok"] is True for r in lg),
                        "fg_next_applicable": sum(r["mame_fg_next_ok"] is not None for r in lg)},
        "upload": {"ok": sum(r["upload_ok"] is True for r in lg),
                   "applicable": sum(r["upload_ok"] is not None for r in lg),
                   "flag_set_in_v": sum(bool(r["flag_v"]) and r["upload_ok"] is not None for r in lg)},
        "H_exact_index": sum(r.get("H_vs_mame_index") == 0 for r in rows),
        "H_exact_png": sum(r.get("H_vs_png") == 0 for r in rows),
        "model_exact_png": sum(r.get("mame_model_vs_png") == 0 for r in rows),
        "tick_scroll_frames": vs(lambda r: r.get("tick_scroll")),
        "tick_list_frames": sum(bool(r.get("tick_list")) for r in lg),
        "change_frames": sum(r["change"] for r in lg),
        "change_kinds": {"vram": sum(r["vram_change"] for r in lg), "fixed": sum(r["fixed_change"] for r in lg),
                         "list": sum(r["list_change"] for r in lg)},
        "fg_frames": sum(r["fg_frame"] for r in lg),
        "fg_frames_moved": sum(bool(r["fg_moved"]) for r in lg),
        "R_eq_S": {"ok": sum(r.get("R_vs_mame_index") == 0 and not r.get("R_vs_png") for r in plain if not r["fg_frame"]),
                   "of": sum(not r["fg_frame"] for r in plain)},
        "Rlag_eq_S_in_fg_frames": {"ok": sum(r.get("Rlag_vs_mame_index") == 0 and not r.get("Rlag_vs_png")
                                             for r in plain if r["fg_frame"]),
                                   "of": sum(r["fg_frame"] for r in plain),
                                   "R_differs": sum((r.get("R_vs_mame_index") or 0) > 0 for r in plain if r["fg_frame"])},
        "R_differs_in_change_frames": {"n": sum((r.get("R_vs_mame_index") or 0) > 0 for r in lg if r["change"]),
                                       "of": sum(r["change"] for r in lg)},
        "list_cases": dict(sorted(hist_l.items())), "scroll_cases": dict(sorted(hist_s.items())),
        "max_records": max((r["nrec"] or 0 for r in rows), default=0),
    }
    s["pass"] = bool(rows and have_log and all(g["ok"] for g in gates.values()))
    if any("planted_changed" in r for r in rows):
        s["planted_rows"] = sum(bool(r.get("planted_changed")) for r in rows)
    if not have_log:
        s["why"] = "no write log (m2run.py ref --capture writes capture/writes.txt.gz; or give --writes)"
    return s


def rv_selftest(plants=None, **kw) -> dict:
    """rvcheck with no fault (must pass) and with each planted mapping fault (must fail)."""
    clean = rvcheck(**kw)["summary"]
    res = {"clean": {k: clean[k] for k in ("pass", "pairs", "list_rule", "scroll_rule", "source")}
           | {"failed_gates": [g for g, x in clean["gates"].items() if not x["ok"]]}, "plants": {}}
    for k in plants or RV_PLANTS:
        e = {"what": RV_PLANTS[k]}
        for tag, gs in (("", None), ("picture_", RV_PICTURE_GATES)):
            out = rvcheck(plant=k, stop_on_fail=True, gates=gs, **kw)
            s = out["summary"]
            last = out["rows"][-1] if out["rows"] else {}
            e |= {tag + "caught": not s["pass"], tag + "rows_read": s["pairs"],
                  tag + "at_v": last.get("v") if not s["pass"] else None,
                  tag + "gates": last.get("fail", []) if not s["pass"] else []}
            if tag == "":
                # a fault that changes R(V) in no row of this reference cannot be caught here
                e["effective"] = bool(s.get("planted_rows")) or e["caught"]
        res["plants"][k] = e
    # every fault that changes R(V) somewhere must be caught by the full check; the picture gates
    # alone are reported
    res["pass"] = bool(clean["pass"] and all(p["caught"] for p in res["plants"].values() if p["effective"]))
    res["effective"] = sum(p["effective"] for p in res["plants"].values())
    res["caught"] = sum(p["caught"] for p in res["plants"].values())
    res["picture_gates_caught"] = sum(p["picture_caught"] for p in res["plants"].values())
    return res


# ---------------------------------------------------------------------------- chain level
BLT_REGS = {0x040: "con0", 0x042: "con1", 0x044: "afwm", 0x046: "alwm", 0x060: "cmod", 0x062: "bmod",
            0x064: "amod", 0x066: "dmod", 0x070: "cdat", 0x072: "bdat", 0x074: "adat"}
BLT_PTRS = {0x048: "cpt", 0x04C: "bpt", 0x050: "apt", 0x054: "dpt"}


def copper_blits(mem: bytearray, start: int, blitter=None, max_instr: int = 1 << 20) -> dict:
    """Interpret a copper chain from `start` the way the copper runs it, applying every blit with
    tools/amiga/blittest.py's Blitter model (minterms, shifts, masks, modulos, the BLTBDAT
    write-time shift) to `mem` in place. Blitter waits are satisfied at once (each blit is done
    before the next instruction), COP2LC checkpoint moves are only counted, and the chain ends at
    WAIT $FFFF,$FFFE or after max_instr instructions. -> {blits, words, moves, waits, end}"""
    from blittest import Blitter
    B = blitter or Blitter(mem)
    pc = start
    st = {"blits": 0, "words": 0, "moves": 0, "waits": 0, "checkpoints": 0, "end": None, "sizv": 1}
    for _ in range(max_instr):
        if pc + 4 > len(mem):
            st["end"] = "out of memory"
            break
        ir1 = (mem[pc] << 8) | mem[pc + 1]
        ir2 = (mem[pc + 2] << 8) | mem[pc + 3]
        pc += 4
        if ir1 & 1:
            if ir1 == 0xFFFF and ir2 == 0xFFFE:
                st["end"] = "wait-forever"
                break
            st["waits"] += 1                  # beam or blitter wait: blits are already done
            continue
        reg = ir1 & 0x1FE
        st["moves"] += 1
        if reg in BLT_REGS:
            B.write(BLT_REGS[reg], ir2)
        elif (reg & ~2) in BLT_PTRS:
            name = BLT_PTRS[reg & ~2]
            v = B.r[name]
            B.r[name] = ((ir2 & 0x1F) << 16) | (v & 0xFFFF) if not reg & 2 else (v & 0x1F0000) | (ir2 & 0xFFFE)
        elif reg == 0x05A:                   # BLTCON0L: the minterm byte
            B.r["con0"] = (B.r["con0"] & 0xFF00) | (ir2 & 0xFF)
        elif reg == 0x05C:
            st["sizv"] = ir2 & 0x7FFF or 0x8000
        elif reg in (0x058, 0x05E):          # BLTSIZE / BLTSIZH: start
            rows, words = ((ir2 >> 6) or 1024, (ir2 & 63) or 64) if reg == 0x058 else (st["sizv"], ir2 & 0x7FF or 0x800)
            B.blit(rows, words)
            st["blits"] += 1
            st["words"] += rows * words
        elif reg in (0x084, 0x086):
            st["checkpoints"] += 1
        elif reg in (0x088, 0x08A):          # a jump ends the linear chain walk
            st["end"] = "jump"
            break
    return st


def chaincheck(ram: bytes, start: int, regions: list[tuple[int, int]]) -> dict:
    """Idempotence of a completed render (design 5): re-running its whole chain on the dump's
    memory must leave every given region (bitmaps, cache slots, the clean background) unchanged."""
    mem = bytearray(ram)
    st = copper_blits(mem, start)
    st["changed"] = {f"${a:06X}": sum(1 for i in range(a, b) if mem[i] != ram[i]) for a, b in regions}
    st["idempotent"] = not any(st["changed"].values())
    return st


def chain_slot_check(ram: bytes, slot: str = "cur", regions: list[tuple[int, int]] | None = None) -> dict:
    """chaincheck of the chain of an export slot's render (T2: a render into display buffer b
    builds its chain in chain buffer b). The check means something only when that chain is still
    the render's whole chain and its inputs are as it read them: no render in progress
    (ST_RSTART = ST_RDONE), the slot's render is the newest in the per-render ring (a later
    render's planning and group-1 blits rewrite the cell cache and the clean background it read)
    and it ran in one segment. Otherwise "applicable" is false and "why" says which."""
    A = api()
    ex = read_export(ram)
    s = ex[slot]
    st = ex["status"]
    regions = regions or [(A["MAP_BMA"], A["MAP_BMA_END"]), (A["MAP_BMB"], A["MAP_BMB_END"])]
    _, ring = read_ring(ram)
    mine = [r for _, r in ring if r["tag"] == s["tag"] and r["buf"] == s["buf"]]
    why = None
    if not s["tag"] or not ex["commits"]:
        why = "no committed render in the slot"
    elif st["ST_RSTART"] != st["ST_RDONE"]:
        why = "a render is in progress"
    elif not mine:
        why = "the slot's render is not in the per-render ring"
    elif ring and ring[-1][1] is not mine[-1]:
        why = "a later render ran after it"
    elif mine[-1]["segs"] > 1:
        why = "the render ran in several segments"
    start = A["MAP_COP_CHAIN0"] + s["buf"] * A["MAP_COP_CHAIN0_SIZE"]
    res = {"slot": slot, "tag": s["tag"], "start": f"${start:06X}", "applicable": why is None, "why": why}
    if why is None:
        res.update(chaincheck(ram, start, regions))
        # a chain of the end block alone (the done-id blit: nothing drawn) is idempotent trivially
        res["trivial"] = res.get("blits", 0) <= 1
    return res


def chain_selftest() -> dict:
    """The interpreter against blittest.py's own model: the object chains of spike B's T5/T6
    (tw_chain, low-word pointers, bank planes with BLTBDAT) interpreted from copper memory give
    the same memory as Blitter.run of the same blits; a planted wrong word in the chain changes
    the result."""
    import blittest as BT
    data = BT.make_data()
    out = {}
    for name, objs in BT.tobj_lists():
        longs, _ = BT.tw_chain(objs, BT.CHAIN1)
        longs = BT.tw_end(longs, BT.CHAIN1)
        m1 = BT.initial_mem(data)
        for i, v in enumerate(longs):
            struct.pack_into(">I", m1, BT.CHAIN1 + 4 * i, v)
        m2 = bytearray(m1)
        st = copper_blits(m1, BT.CHAIN1)
        ref = BT.Blitter(m2)
        ref.reset()
        for o in objs:
            for d in o.blits():
                d.mask = (1 << 15) - 1
                ref.run(d)
        same = m1[BT.WORK:BT.WORK + BT.WORKSZ] == m2[BT.WORK:BT.WORK + BT.WORKSZ]
        m3 = BT.initial_mem(data)
        bad = list(longs)
        k = next(i for i, v in enumerate(bad) if (v >> 16) == BT.R["bdat"] and (v & 0xFFFF) == 0xFFFF)
        bad[k] = (bad[k] & 0xFFFF0000)
        for i, v in enumerate(bad):
            struct.pack_into(">I", m3, BT.CHAIN1 + 4 * i, v)
        copper_blits(m3, BT.CHAIN1)
        planted = m3[BT.WORK:BT.WORK + BT.WORKSZ] != m2[BT.WORK:BT.WORK + BT.WORKSZ]
        out[name] = {"blits": st["blits"], "end": st["end"], "equal_to_model": same, "planted_bank_caught": planted}
    return {"lists": out, "pass": all(v["equal_to_model"] and v["planted_bank_caught"] and v["end"] == "wait-forever"
                                      for v in out.values())}


# ---------------------------------------------------------------------------- selftest
def plant(ram: bytes, slot_name: str, what: str):
    """Candidate copies of the chip RAM with one fault planted in the export (the expected side):
    yields (ram, description); the caller keeps the first that changes the expected picture."""
    A = api()
    ex = read_export(ram)
    s = ex[slot_name]
    a = s["addr"]
    pcs = slot_pieces(ram, s)
    if what == "scroll":                       # BG and FG X + 1
        m = bytearray(ram)
        for k in ("ES_BGX", "ES_FGX"):
            struct.pack_into(">H", m, a + A[k], (_u16(ram, a + A[k]) + 1) & 511)
        yield bytes(m), "export BG/FG x + 1"
    elif what == "bank":                       # pal2bank of the BG palette at window (0, 0), then others
        fg, bg = slot_vram(ram, s)
        if bg is None:
            return
        pal = int(R0().layer(bg)[1][(VIS_Y0 + s["bgy"]) & 511, s["bgx"] & 511])
        for p in [pal] + [q for q in range(16) if q != pal]:
            m = bytearray(ram)
            o = ex["addr"] + A["EX_P2BPREV" if s is ex["prev"] and ex["version"] >= 3 else "EX_PAL2BANK"] \
                + 16 * LAYER_BG + p           # the planted slot's own table
            m[o] = (m[o] + 1) & 15
            yield bytes(m), f"pal2bank[BG][{p}] + 1"
    elif what == "pen":                        # one BG VRAM shadow cell in the window: another tile
        if not s["bgvram"]:
            return
        for k in range(60):
            cx, cy = (s["bgx"] >> 4) + 1 + (k * 7) % 19, ((VIS_Y0 + s["bgy"]) >> 4) + 1 + (k * 5) % 14
            o = s["bgvram"] + ((cy & 31) * 32 + (cx & 31)) * 4 + 2
            m = bytearray(ram)
            struct.pack_into(">H", m, o, (_u16(ram, o) + 1) & 0x3FFF)
            yield bytes(m), f"BG cell ({cx & 31},{cy & 31}) tile + 1"
    elif what == "order":                      # swap two overlapping pieces
        n = len(pcs)
        for i in range(n):
            for j in range(i + 1, n):
                if abs(pcs[i, 0] - pcs[j, 0]) < 16 and abs(pcs[i, 1] - pcs[j, 1]) < 16 and \
                        tuple(pcs[i, 2:4]) != tuple(pcs[j, 2:4]):
                    m = bytearray(ram)
                    pa, pb = s["pieces"] + 8 * i, s["pieces"] + 8 * j
                    m[pa:pa + 8], m[pb:pb + 8] = ram[pb:pb + 8], ram[pa:pa + 8]
                    yield bytes(m), f"pieces {i} and {j} swapped"
    elif what == "tag":                        # the slot claims another tag
        m = bytearray(ram)
        struct.pack_into(">I", m, a + A["ES_TAG"], s["tag"] - 1)
        yield bytes(m), "tag - 1"
    else:
        raise ValueError(what)


@lru_cache(maxsize=1)
def R0() -> Renderer:
    return Renderer()


def _read_ram(b: Path) -> bytes:
    ram = b.read_bytes()
    if b.suffix == ".gz":
        import gzip
        ram = gzip.decompress(ram)
    return ram


def selftest(run_dir: Path | None, ref_dir=None, max_frames: int = 12, captures=None) -> dict:
    """Planted faults on the expected side: for a saved exact frame (screenshot + chip RAM) of a run
    (m2run.py run --dump-png, or m2test.py's saved pairs), each fault must turn the frame into a
    mismatch; the unmodified frame must stay exact. The faults: pen (a BG cell's tile), bank
    (pal2bank), scroll (x + 1), piece order (two overlapping pieces swapped), tag (with a MAME
    reference: R(tag - 1) must differ). Also: decoding checks on synthetic screens.
    ref_dir: one reference directory or a list; captures: capture streams used after them
    (MultiRef, as m2run.py m2check), so the tag fault also runs where dump pairs are missing."""
    from PIL import Image
    out = {"synthetic": synthetic_selftest(), "chain": chain_selftest(), "verdict": verdict_selftest()}
    pairs = []
    if run_dir:
        for png in sorted(Path(run_dir).glob("*.png")):
            for suf in (".bin", ".chip", ".bin.gz"):
                b = png.with_suffix(suf)
                if b.exists():
                    pairs.append((png, b))
                    break
    dirs = [ref_dir] if isinstance(ref_dir, (str, Path)) else list(ref_dir or [])
    refs: list[tuple[str, object]] = [(f"ref:{Path(d).name}", MameRef(Path(d))) for d in dirs]
    if captures:
        want: set[int] = set()
        for _, b in pairs:
            try:
                ex = read_export(_read_ram(b))
            except ValueError:
                continue
            for n in ("cur", "prev"):
                if ex[n]["tag"]:
                    want |= {ex[n]["vref"], ex[n]["vref"] - 1}
        for c in captures:
            refs.append((f"capture:{Path(c).parent.parent.name}", CaptureRef(Path(c), want)))
    ref = None if not refs else refs[0][1] if len(refs) == 1 else MultiRef(refs)
    R = R0()
    res = []
    for png, b in pairs:
        img = np.asarray(Image.open(png).convert("RGB"))
        ram = _read_ram(b)
        try:
            base = check_frame(img, ram, R, ref)
        except ValueError:
            continue
        if base.get("status") != "exact":
            continue
        row = {"frame": png.name, "base": "exact", "faults": {}}
        ex0 = read_export(ram)
        base_exp = R.render_slot(ram, ex0[base["slot"]], slot_p2b(ex0, base["slot"]))["val"]
        for what in ("pen", "bank", "scroll", "order", "tag"):
            got = None
            for m, desc in plant(ram, base["slot"], what):
                if what != "tag":               # keep a fault only if it changes the expected picture
                    ex2 = read_export(m)
                    e2 = R.render_slot(m, ex2[base["slot"]], slot_p2b(ex2, base["slot"]))
                    if e2 is None or not (e2["val"] != base_exp).any():
                        continue
                got = (m, desc)
                break
            if got is None:
                row["faults"][what] = {"skipped": "no planting changes this picture"}
                continue
            m, desc = got
            if what == "tag" and base["slot_rule"] != "tag-stripe":
                # without a tag stripe a wrong tag shows only through the MAME check, and only where
                # R(Vref - 1) differs from the picture (a game frame without a stripe: m2run dumps)
                why = None
                if ref is None or base.get("mame_mismatch") != 0:
                    why = "no tag stripe and no MAME check that passes on the frame"
                else:
                    r1 = ref.r_state(base["vref"] - 1)
                    if r1 is None:
                        why = "no tag stripe and no dumps for Vref - 1"
                    elif not (R.render_mame(r1)["val"] != base_exp).any():
                        why = "no tag stripe and R(Vref - 1) shows the same picture"
                if why:
                    row["faults"][what] = {"skipped": why}
                    continue
            r = check_frame(img, m, R, ref, rule="cur" if base["slot_rule"] == "cur" else "auto")
            # the MAME check counts only where it passed on the unmodified frame
            caught = (r.get("status") != "exact") or (base.get("mame_mismatch") == 0 and bool(r.get("mame_mismatch")))
            row["faults"][what] = {"desc": desc, "caught": bool(caught), "self": r.get("self_mismatch"),
                                   "mame": r.get("mame_mismatch"), "status": r.get("status")}
        res.append(row)
        if len(res) >= max_frames:
            break
    out["frames"] = res
    fl = [f for r in res for f in r["faults"].values() if "caught" in f]
    out["summary"] = {"frames": len(res), "faults_planted": len(fl), "caught": sum(f["caught"] for f in fl),
                      "synthetic_pass": out["synthetic"]["pass"], "chain_pass": out["chain"]["pass"],
                      "verdict_pass": out["verdict"]["pass"]}
    out["pass"] = bool(out["synthetic"]["pass"] and out["chain"]["pass"] and out["verdict"]["pass"]
                       and (not res or all(f["caught"] for f in fl)))
    return out


def synthetic_selftest() -> dict:
    """Decoder checks without the emulator: a synthetic frame in the debug palette decodes back
    exactly (RGB888 and RGB565 output), stripes read back, a black border passes and a lit border
    pixel, a pen bit, a bank bit and a 1-px shift are each detected."""
    rng = np.random.default_rng(7)
    val = rng.integers(0, 256, (WIN_H, WIN_W)).astype(np.uint8)
    img = np.zeros((FRAME_H, FRAME_W, 3), np.uint8)
    ox, oy = WIN_OFF
    img[oy:oy + WIN_H, ox:ox + WIN_W] = pen_rgb(val)
    f12, t12 = 0xA5C, 0x3B1
    for rows, v in ((FRAME_STRIPE_ROWS, f12), (TAG_STRIPE_ROWS, t12)):
        img[rows[0]:rows[1]] = [((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17]
    img[:FRAME_STRIPE_ROWS[0]] = img[FRAME_STRIPE_ROWS[0]]
    img[FRAME_STRIPE_ROWS[1]:TAG_STRIPE_ROWS[0]] = img[FRAME_STRIPE_ROWS[0]]
    img[TAG_STRIPE_ROWS[1]:STRIPE_ZONE] = img[TAG_STRIPE_ROWS[0]]
    checks = {}
    d, blk = decode_screen(img)
    checks["decode_rgb888"] = bool((d[oy:oy + WIN_H, ox:ox + WIN_W] == val).all())
    r5 = (img[..., 0].astype(int) >> 3)
    g6 = (img[..., 1].astype(int) >> 2)
    b5 = (img[..., 2].astype(int) >> 3)
    i565 = np.stack([(r5 * 255 + 15) // 31, (g6 * 255 + 31) // 63, (b5 * 255 + 15) // 31], -1).astype(np.uint8)
    d5, _ = decode_screen(i565)
    checks["decode_rgb565"] = bool((d5[oy:oy + WIN_H, ox:ox + WIN_W] == val).all())
    s = stripes(img)
    checks["stripes"] = s == {"frame12": f12, "tag12": t12}
    checks["border_ok"] = border_bad(img, blk, True) == 0
    lit = img.copy()
    lit[200, 5] = (0, 0, 17)
    checks["border_pixel_caught"] = border_bad(lit, decode_screen(lit)[1], True) == 1
    for name, fault in (("pen_bit", 0x01), ("bank_bit", 0x10)):
        e = val.copy()
        e[100, 100] ^= fault
        checks[name + "_caught"] = int((d[oy:oy + WIN_H, ox:ox + WIN_W] != e).sum()) == 1
    sh = np.roll(val, 1, axis=1)
    checks["shift_caught"] = int((d[oy:oy + WIN_H, ox:ox + WIN_W] != sh).sum()) > 0
    nb = img.copy()
    nb[oy + 10, ox + 10] = (17, 34, 254)                 # blue not 255: not a debug colour
    checks["blue_not_255_rejected"] = int((decode_screen(nb)[0][oy:oy + WIN_H, ox:ox + WIN_W] < 0).sum()) == 1
    only_frame = img.copy()
    only_frame[:STRIPE_ZONE] = img[FRAME_STRIPE_ROWS[0]]
    checks["frame_stripe_alone"] = stripes(only_frame) == {"frame12": f12, "tag12": None}
    return {"checks": checks, "pass": all(checks.values())}


# ---------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="one screenshot + chip RAM")
    c.add_argument("shot", type=Path)
    c.add_argument("chip", type=Path)
    c.add_argument("--ref", type=Path)
    c.add_argument("--capture", type=Path)
    c.add_argument("--rule", default="auto", choices=("auto", "cur", "best", "frame", "tag"))
    c.add_argument("--piece-y0", type=int, default=PIECE_Y0)
    c.add_argument("--diff", type=Path)
    c.add_argument("--pieces", action="store_true", help="also compare the export's piece list with MAME's")
    c.add_argument("--list-rule", default="records", choices=LIST_RULES)
    c.add_argument("--scroll-rule", default="latch", choices=SCROLL_RULES)
    c.add_argument("--mode", default="pen", choices=("pen", "rgb"), help="rgb: a real-colour shot against MAME's RGB")
    c.add_argument("--rgb-pal", default="tag", choices=("tag", "v", "next"),
                   help="rgb mode's reference palette: tag (default) = the palette RAM state of the slot's tag "
                        "(Vref's at a tick-end snapshot, Vref + 1's at a VERTB fallback one: the port's); forced "
                        "controls: v = state Vref's, next = state Vref + 1's (MAME's); rgb_timing counts the "
                        "pixels where the two states differ")
    r = sub.add_parser("rvcheck", help="R(V) mapping on MAME data alone")
    rg = r.add_mutually_exclusive_group(required=True)
    rg.add_argument("--ref", type=Path, help="reference directory: its dump pairs")
    rg.add_argument("--capture", type=Path, help="capture stream (capture.vfr.gz): every frame, colour-RAM index only")
    r.add_argument("--writes", type=Path, help="write log (default REF/capture/writes.txt.gz or next to --capture)")
    r.add_argument("--list-log", type=Path, help="list log of --capture (default next to it)")
    r.add_argument("--out", type=Path)
    r.add_argument("--limit", type=int)
    r.add_argument("--from-vbl", type=int, help="first V (default 0; with --capture 2: capture frames 0 and 1 "
                                                 "are not at IRQ entries, the first IRQ comes before them)")
    r.add_argument("--to-vbl", type=int)
    r.add_argument("--list-rule", default="records", choices=LIST_RULES)
    r.add_argument("--scroll-rule", default="latch", choices=SCROLL_RULES)
    r.add_argument("--plant", help="all, or a comma list of RV_PLANTS: the check with no fault must pass and "
                                   "with each planted mapping fault must fail")
    ch = sub.add_parser("chain", help="re-run a completed render's copper chain on the dump (idempotence)")
    ch.add_argument("chip", type=Path)
    ch.add_argument("--start", type=lambda v: int(v.replace("$", "0x"), 0),
                    help="first chain block (e.g. MAP_COP_CHAIN0)")
    ch.add_argument("--slot", choices=("cur", "prev"),
                    help="the chain of that export slot's render: chain buffer = the slot's display buffer")
    ch.add_argument("--region", action="append", default=[],
                    help="LO-HI (hex) regions that must not change; default: both display bitmaps")
    s = sub.add_parser("selftest", help="planted faults")
    s.add_argument("--run", type=Path, help="directory with PNG + .bin/.chip/.bin.gz pairs of exact frames")
    s.add_argument("--ref", type=Path, action="append", help="reference directory; repeatable")
    s.add_argument("--capture", type=Path, action="append", help="capture stream used after the --ref "
                                                                  "directories; repeatable")
    s.add_argument("--out", type=Path)
    s.add_argument("--max-frames", type=int, default=12, help="exact frames to plant faults in")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        from PIL import Image
        ram = a.chip.read_bytes()
        if a.chip.suffix == ".gz":
            import gzip
            ram = gzip.decompress(ram)
        ref = None
        if a.ref:
            ref = MameRef(a.ref, a.list_rule, a.scroll_rule)
        elif a.capture:
            ex = read_export(ram)
            ref = CaptureRef(a.capture, {ex["cur"]["vref"], ex["prev"]["vref"]}, a.list_rule, a.scroll_rule)
        res = check_frame(np.asarray(Image.open(a.shot).convert("RGB")), ram, R0(), ref, a.rule, a.piece_y0,
                          a.diff, pieces_check=a.pieces, mode=a.mode, rgb_pal=a.rgb_pal)
        print(json.dumps(res))
        return 0 if res.get("status") == "exact" and not res.get("mame_mismatch") else 1
    if a.cmd == "chain":
        ram = a.chip.read_bytes()
        if a.chip.suffix == ".gz":
            import gzip
            ram = gzip.decompress(ram)
        A = api()
        regs = [tuple(int(x, 16) for x in r.split("-")) for r in a.region] or \
            [(A["MAP_BMA"], A["MAP_BMA_END"]), (A["MAP_BMB"], A["MAP_BMB_END"])]
        if a.slot:
            res = chain_slot_check(ram, a.slot, regs)
            print(json.dumps(res))
            return 0 if res.get("idempotent") or not res["applicable"] else 1
        if a.start is None:
            raise SystemExit("chain: --start or --slot")
        res = chaincheck(ram, a.start, regs) | {"start": f"${a.start:06X}"}
        print(json.dumps(res))
        return 0 if res["idempotent"] else 1
    if a.cmd == "rvcheck":
        kw = dict(ref_dir=a.ref, capture=a.capture, writes=a.writes, list_log=a.list_log, limit=a.limit,
                  v0=a.from_vbl if a.from_vbl is not None else (2 if a.capture else 0), v1=a.to_vbl,
                  list_rule=a.list_rule, scroll_rule=a.scroll_rule)
        if a.plant:
            res = rv_selftest(None if a.plant == "all" else a.plant.split(","), **kw)
            show = res
        else:
            res = rvcheck(**kw)
            show = res["summary"]
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(json.dumps(res, indent=1) + "\n")
        print(json.dumps(show, indent=1))
        return 0 if show["pass"] else 1
    res = selftest(a.run, a.ref, a.max_frames, a.capture)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res["summary"] | {"synthetic": res["synthetic"]["checks"], "pass": res["pass"]}, indent=1))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
