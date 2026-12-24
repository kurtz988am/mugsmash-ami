#!/usr/bin/env python3
"""Milestone 2 chip-RAM map: the single source of the A1200 memory layout (m2-design.md
section 7, with the fast-RAM tags of section 15.3).

  tools/.venv/bin/python tools/build/m2map.py [--out-dir build/m2/gen] [--check] [--table]
                                              [--selftest]

Default: check the map, then write OUT_DIR/m2map.i (assembler equates) and OUT_DIR/m2map.json
(for the Python tools). --check only checks (exit 1 on a failed check). --table prints the
map as a Markdown table. --selftest plants faults (overlap, gap, misalignment, a copper list
outside the copper page, a misplaced game constant, a region too small for its content,
a payload-window conflict) and checks that each one is caught.

What the map holds:
- REGIONS: the top-level regions. Together they tile chip RAM ($000000-$1FFFFF) without a gap.
  Each has a tag: chip-required (the blitter, copper, display or Paula touch it) or CPU-only
  (a later fast-RAM profile may move it; section 15). The renderer reaches every region
  through these symbols only.
- SUBREGIONS: fixed parts of a region that other modules or the harness must find (the copper
  page's display lists and chain buffers, the renderer state block, ...). They lie inside
  their parent and do not overlap each other; they need not fill the parent.
- GAME: the game's own addresses and our boot contract (section 15.3: GAME_WRAM, SPRBUF,
  GAME_RESET, GAME_VBLANK and the image base become symbols here, so a relocated profile can
  change them in one place).
- PARAMS: sizing parameters (cache entries, bitmap geometry, list sizes). The checks verify
  that each region is large enough for what the parameters put into it.

Generated symbols (m2map.i), for region R:
  MAP_R  start   MAP_R_END  end (exclusive)   MAP_R_SIZE  size   MAP_R_CHIP  1 chip-required,
  0 CPU-only. Game constants and parameters: MAP_<NAME>. Derived addresses: MAP_COP_IDLE,
  MAP_R_DONE, MAP_PIECES_0..2, MAP_BMA_BASE (bitmap start + slack), ...

Choices made here where the design is open (also listed in docs/m2-design.md terms by the T0
report):
- The piece lists (snapshot plus the export slots "cur" and "prev": 3 x 1,024 x 8 bytes) do not
  fit the 4 KB renderer state block of section 7. They get their own CPU-only region PIECES
  (24 KB). The three VRAM shadow sets the export needs (3 x 8 KB) do not fit PFDATA (20 KB)
  next to the cell hash; they get the CPU-only region VSHADOW (24 KB). Both come from the top
  of store region S1 (240 KB -> 192 KB).
- The copper page holds list A ($175000), list B ($175400), chain buffers 0 and 1 of 19,328
  bytes each (the design's "20 KB each" does not fit 40 KB with the lists), and a 256-byte
  block with the idle end block and r_done. r_done must be in chip RAM because the chain's
  done blit writes it.
- The renderer state block ($17F000, 4 KB) is split into the export block, the snapshot, the
  renderer statistics, T2's variables and a ring of per-render records.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = ROOT / "build" / "m2" / "gen"
MAP_VERSION = 1

KB = 1024
CHIP_END = 0x200000            # 2 MB chip RAM (A1200)
PAGE = 0x10000                 # 64 KB: copper low-word rule, blitter low-word pointer rule

CHIP, CPU = True, False        # region tags


@dataclass(frozen=True)
class Region:
    name: str                  # symbol stem: MAP_<name>
    start: int
    size: int
    chip: bool                 # True = chip-required, False = CPU-only
    owner: str                 # game, HAL, T1 (pf), T2 (r_/bq_), T3 (spr_/gfx_), T5 (stores)
    content: str
    kind: str = "renderer"     # game | hal | renderer | store | copper
    align: int = 2             # required alignment of the start address
    fixed: bool = False        # address is an external contract (game code, harness, boot)
    blob: bool = False         # build blobs may be unpacked into it at boot
    parent: str | None = None  # sub-region of this region
    note: str = ""

    @property
    def end(self) -> int:
        return self.start + self.size


# ------------------------------------------------------------------------------------- params
PARAMS = {
    # bitmaps (section 3.2): interleaved, 8 plane rows of 48 bytes per line, 256 lines, 4 KB slack
    "BM_PLANES": 8,
    "BM_ROW": 48,               # bytes per plane row (6 FMODE 3 fetches of 8 bytes)
    "BM_LINE": 384,             # bytes per line (8 plane rows)
    "BM_LINES": 256,            # 240 visible + one 16-px cell row of margin
    "BM_BYTES": 384 * 256,      # 98,304
    "BM_SLACK": 4096,           # at each end; plane pointers start at bitmap start + slack
    "BM_XMIN": -32767,          # slack range of the bitmap x of window pixel 0 (measured, step 1)
    "BM_XMAX": 32832,
    # caches (sections 4.2, 4.4)
    "TC_ENTRIES": 1024,         # sprite tile cache entries
    "TE_SIZE": 160,             # 16 lines x 5 word rows (planes 0-3, mask)
    "OC_BYTES": 88 * KB,        # composed-object cache region OCACHE (with COP_PAL_A/B at its end)
    "COP_PAL_BYTES": 2176,      # per palette list COP_PAL_A/B (M3 S3, option B'), carved from OCACHE's end
    "OC_AVAIL": 88 * KB - 2 * 2176,  # OCACHE bytes before COP_PAL_A: composed cache (default: + SPR_DATA)
    "SPR_DATA_AT": 0x0EC160,    # spr.s's SPR_DATA in its default layout (after the composed ring; spr.s checks it): region SPRD
    "CC_ENTRIES": 512,          # composite cell cache entries
    "CELL_SIZE": 256,           # 16 lines x 8 plane rows x 1 word
    "BLANK_BITS": 24576,        # blank-tile flags: one bit per sprite tile (3 KB)
    # snapshot and export (section 8)
    "PIECE_MAX": 1024,          # entries per piece list (= sprite RAM entries)
    "PIECE_SIZE": 8,
    "PIECE_LISTS": 3,           # snapshot + export cur + export prev (double buffering); also
                                # the number of VRAM shadow sets
    "VSHADOW_SET": 8192,        # one set: FG VRAM copy (4 KB) then BG VRAM copy (4 KB)
    "RLOG_N": 16,               # per-render records in the ring
    "RLOG_SIZE": 128,
    # copper page (section 5)
    "COP_LIST_BYTES": 1024,     # per display list
    "COP_CHAIN_BYTES": 19328,   # per chain buffer (2 of them)
}

# ------------------------------------------------------------------------------------- game
# Addresses fixed by the game's code or by our boot contract (m1: hal.md 1-2, docs/toolchain.md 3).
# The image base and the addresses inside the image are symbols so that a relocated profile
# (section 15, B1) changes them here.
GAME = {
    "IMAGE_BASE": 0x000000,     # patched program image
    "GAME_RESET_OFF": 0x00011A,  # reset entry, offset in the image
    "GAME_VBLANK_OFF": 0x000102,  # vblank body (ends with RTE), offset in the image
    "GAME_WRAM": 0x1C0000,      # the game's A5 (work RAM base)
    "GAME_TICKFLAG": 0x17AC,    # main-loop vblank flag, offset from A5
    "SPRBUF": 0x1D0000,         # sprite RAM buffer (patch A1 target)
    "SPRBUF_SIZE": 0x4000,
    "ARC_FGVRAM": 0x080000,     # layer 0 (FG) VRAM, 4 KB
    "ARC_BGVRAM": 0x082000,     # layer 1 (BG) VRAM, 4 KB
    "ARC_STRAY": 0x083000,      # stray writes of the game's screen copier ($D0 bytes)
    "ARC_SCROLL": 0x0C0000,     # scroll registers 0-3 (8 bytes)
    "ARC_PALETTE": 0x100000,    # palette RAM ($600 bytes)
    "ARC_LATCH": 0x140000,      # latch / acknowledge registers (8 bytes)
    "ARC_INPUTS": 0x180000,     # IN0-IN3 (8 bytes), written by the HAL
    "LOADADDR": 0x100800,       # payload load address ('MUGP' header, entry at +8)
    "TICK_HOOK": 0x10080C,      # hal_tick_end: patch H1 calls it at LOADADDR+12
    "MARK_VEC": 0x100814,       # hal.s mark vector (patch kind mark): 7 slots of 6 bytes at TICK_HOOK+8
    "LOAD_LIMIT": 0x1C0000,     # the payload may extend to $1BFFFF at load time
    "BOOT_STACK": 0x1D0000,     # HAL boot stack (top of work RAM, until the game's reset)
    "STATUS": 0x1FF000,         # status block (harness contract)
    "WRAM_FREE": 0x1C4602,      # work RAM tail never read after reset (needs a write watch)
}

# ------------------------------------------------------------------------------------- regions
P = PARAMS
_BM_TOTAL = P["BM_BYTES"] + 2 * P["BM_SLACK"]          # 106,496 = 104 KB

REGIONS: list[Region] = [
    Region("IMAGE", 0x000000, 512 * KB, CPU, "game", "patched program image", "game", 0x1000, True),
    Region("VRAM", 0x080000, 16 * KB, CPU, "game", "FG VRAM, BG VRAM, stray page", "game", 0x1000, True),
    Region("S1", 0x084000, 192 * KB, CPU, "T5/T3",
           "store region S1: store directory (at its start), ZX0 blocks, directories, block tables",
           "store", 0x1000, blob=True, note="design: 240 KB; its top 48 KB is now VSHADOW and PIECES"),
    Region("VSHADOW", 0x0B4000, 24 * KB, CPU, "T1",
           "VRAM shadows for the snapshot and the export slots (3 x (FG 4 KB + BG 4 KB))", "renderer", 0x1000,
           note="new in step 2 (T0): three sets do not fit PFDATA with the cell hash"),
    Region("PIECES", 0x0BA000, 24 * KB, CPU, "T2/T3",
           "piece lists: snapshot and export slots (3 x 1,024 x 8 bytes)", "renderer", 0x1000,
           note="new in step 2 (T0): does not fit the 4 KB state block"),
    Region("SCROLL", 0x0C0000, 4 * KB, CPU, "game", "scroll page (registers at +0..+7)", "game", 0x1000, True),
    Region("TCACHE", 0x0C1000, 160 * KB, CHIP, "T3", "sprite tile cache, 1,024 x 160 bytes (spr.s default: TCACHE+OCACHE hold 768 entries, a ~335-unit composed cache (357 before COP_PAL_A/B, M3 S3) and spr.s's CPU data, spr-renderer.md 7)", "renderer", 0x1000),
    Region("OCACHE", 0x0E9000, 88 * KB, CHIP, "T3", "composed-object cache (MAP_OC_AVAIL bytes up to MAP_OC_END), then the palette lists COP_PAL_A/B", "renderer", 0x1000),
    Region("TFLAGS", 0x0FF000, 4 * KB, CPU, "T3", "blank-tile flags (3 KB), cache index tables",
           "renderer", 0x1000, blob=True),
    Region("PALETTE", 0x100000, 2 * KB, CPU, "game", "palette page (palette RAM at +0..+$5FF)", "game", 0x800, True),
    Region("HAL", 0x100800, 62 * KB, CPU, "T2", "HAL and renderer code and data (resident payload)",
           "hal", 0x800, True, note="the packed blobs follow the resident part at load time"),
    Region("S2", 0x110000, 192 * KB, CPU, "T5", "store region S2", "store", 0x1000, blob=True,
           note="overlaps the payload at load time; T5 places its blob so it loads in place"),
    Region("LATCH", 0x140000, 4 * KB, CPU, "game", "latch page (registers at +0..+7)", "game", 0x1000, True),
    Region("BMA", 0x141000, _BM_TOTAL, CHIP, "T1", "display bitmap A (4 KB slack at each end)", "renderer", 0x1000),
    Region("BMB", 0x15B000, _BM_TOTAL, CHIP, "T1", "display bitmap B", "renderer", 0x1000),
    Region("COPPER", 0x175000, 40 * KB, CHIP, "T2", "copper page: 2 display lists, 2 chain buffers, idle block, r_done",
           "copper", 0x1000),
    Region("RSTATE", 0x17F000, 4 * KB, CPU, "T2", "renderer state, export block, snapshot, statistics",
           "renderer", 0x1000),
    Region("INPUT", 0x180000, 4 * KB, CPU, "HAL", "input page (IN0-IN3 at +0..+7)", "game", 0x1000, True),
    Region("CLEAN", 0x181000, _BM_TOTAL, CHIP, "T1", "clean background (BG + FG, no objects)", "renderer", 0x1000),
    Region("CCACHE", 0x19B000, 128 * KB, CHIP, "T1", "composite cell cache, 512 x 256 bytes", "renderer", 0x1000),
    Region("PFDATA", 0x1BB000, 20 * KB, CPU, "T1", "cell hash, dirty-cell bitmaps, column bookkeeping, views",
           "renderer", 0x1000, note="design: also the VRAM shadows; they are in VSHADOW now"),
    Region("WRAM", 0x1C0000, 64 * KB, CPU, "game", "game work RAM (its top is the boot stack until the reset)",
           "game", 0x1000, True, note="$1C4602-$1CFFFF never read after reset: usable only after a write watch"),
    Region("SPRBUF", 0x1D0000, 16 * KB, CPU, "game", "sprite RAM buffer (patch A1)", "game", 0x1000, True),
    Region("S3", 0x1D4000, 172 * KB, CPU, "M5/T5", "reserved for sound (M5); in M2 store region S3", "store",
           0x1000, blob=True),
    Region("STATUS", 0x1FF000, 4 * KB, CPU, "HAL", "status block (harness reads it at this address)", "hal",
           0x1000, True),
]

_C = 0x175000
SUBREGIONS: list[Region] = [
    Region("FGVRAM", 0x080000, 4 * KB, CPU, "game", "layer 0 (FG) VRAM", "game", 0x1000, True, parent="VRAM"),
    Region("BGVRAM", 0x082000, 4 * KB, CPU, "game", "layer 1 (BG) VRAM", "game", 0x1000, True, parent="VRAM"),
    Region("STRAY", 0x083000, 4 * KB, CPU, "game", "stray-write page ($D0 bytes used)", "game", 0x1000, True,
           parent="VRAM"),
    Region("COP_PAL_A", 0x0E9000 + P["OC_AVAIL"], P["COP_PAL_BYTES"], CHIP, "T2",
           "palette list A (M3 S3; reserved, unused until i3)", "copper", 128, parent="OCACHE"),
    Region("COP_PAL_B", 0x0E9000 + P["OC_AVAIL"] + P["COP_PAL_BYTES"], P["COP_PAL_BYTES"], CHIP, "T2",
           "palette list B (M3 S3; reserved, unused until i3)", "copper", 128, parent="OCACHE"),
    Region("COP_LIST_A", _C, P["COP_LIST_BYTES"], CHIP, "T2", "display list of bitmap A", "copper", 8,
           parent="COPPER"),
    Region("COP_LIST_B", _C + 0x400, P["COP_LIST_BYTES"], CHIP, "T2", "display list of bitmap B", "copper", 8,
           parent="COPPER"),
    Region("COP_CHAIN0", _C + 0x800, P["COP_CHAIN_BYTES"], CHIP, "T2", "chain buffer 0", "copper", 128,
           parent="COPPER"),
    Region("COP_CHAIN1", _C + 0x800 + P["COP_CHAIN_BYTES"], P["COP_CHAIN_BYTES"], CHIP, "T2", "chain buffer 1",
           "copper", 128, parent="COPPER"),
    Region("COP_MISC", 0x17EF00, 256, CHIP, "T2", "idle end block (+0), r_done word (+$80), segment marker (+$82, blit.s), one-off lists",
           "copper", 256, parent="COPPER"),
    Region("R_EXPORT", 0x17F000, 256, CPU, "T2", "r_export: export block for the checkers (section 8.4)",
           "renderer", 256, parent="RSTATE"),
    Region("R_SNAP", 0x17F100, 128, CPU, "T2", "r_snap: the snapshot (section 8.2)", "renderer", 128,
           parent="RSTATE"),
    Region("R_STATS", 0x17F180, 128, CPU, "T2", "r_stats: renderer statistics", "renderer", 128, parent="RSTATE"),
    Region("R_VARS", 0x17F200, 0x600, CPU, "T2", "scheduler variables (T2 internal)", "renderer", 256,
           parent="RSTATE"),
    Region("R_LOG", 0x17F800, P["RLOG_N"] * P["RLOG_SIZE"], CPU, "T2", "ring of per-render records",
           "renderer", 256, parent="RSTATE"),
    Region("BLANK", 0x0FF000, P["BLANK_BITS"] // 8, CPU, "T3", "blank-tile flags, 1 bit per sprite tile",
           "renderer", 0x400, blob=True, parent="TFLAGS"),
    Region("S4", 0x057700, 0x060000 - 0x057700, CPU, "T5",
           "store region S4: the program image's $FF fill hole $057700-$05FFFF, used only by the playable "
           "store set m2p (stores.py); m2.py writes its bytes into the image", "store", 0x100, parent="IMAGE",
           note="M4 s9h: the game never writes or reads it to stage 2 (MAME taps, build/perf/m4b/s9h_note.md 1)"),
    Region("TINDEX", 0x0FFC00, 1 * KB, CPU, "HAL/T3",
           "sprite RAM marks (hal.s mark hooks) and spr_snap's kept blocks, spr_group_only's last grouping: m2api.i SM_*, SK_*, SG_* (292 bytes); at +512 the M3 S1 allocator state (r_alloc, m2api.i AL_*, 500 bytes with the per-set records AL_REC): 1012 bytes used",
           "renderer", 0x400, parent="TFLAGS"),
]
# spr.s's CPU-only data (SPR_DATA: indexes, object lists, rasters) at the tail of OCACHE, up to MAP_OC_END: a region of its
# own so that the fast profile can move it (m2.py FAST_CLASSES SPRD; M6-1, decision 42); chip builds keep its address
SUBREGIONS += [Region("SPRD", P["SPR_DATA_AT"], 0x0E9000 + P["OC_AVAIL"] - P["SPR_DATA_AT"], CHIP, "T3",
                      "spr.s SPR_DATA (CPU-only: indexes, object lists, rasters), after the composed ring up to MAP_OC_END; "
                      "the fast profile moves it (m2.py FAST_CLASSES SPRD)", "renderer", 16, parent="OCACHE")]
SUBREGIONS += [Region(f"PIECES_{i}", 0x0BA000 + i * P["PIECE_MAX"] * P["PIECE_SIZE"],
                      P["PIECE_MAX"] * P["PIECE_SIZE"], CPU, "T2/T3", f"piece list {i}", "renderer", 0x1000,
                      parent="PIECES") for i in range(P["PIECE_LISTS"])]
SUBREGIONS += [Region(f"VSHADOW_{i}", 0x0B4000 + i * P["VSHADOW_SET"], P["VSHADOW_SET"], CPU, "T1",
                      f"VRAM shadow set {i}: FG (layer 0) at +0, BG (layer 1) at +$1000", "renderer", 0x1000,
                      parent="VSHADOW") for i in range(P["PIECE_LISTS"])]

# Derived addresses (symbol -> (region, offset)).
DERIVED = {
    "OC_END": ("COP_PAL_A", 0x00),        # end of the composed cache (spr.s): COP_PAL_A/B follow
    "COP_IDLE": ("COP_MISC", 0x00),       # idle end block: MOVE COP2LCL = itself; WAIT $FFFF,$FFFE
    "R_DONE": ("COP_MISC", 0x80),         # r_done word: the chain's done blit writes the render's sequence
                                          # id (SN_INDEX + 1); +$82: blit.s's segment marker word
    "COP_ONEOFF": ("COP_MISC", 0x88),     # 120 bytes for short one-off copper lists
    "STORE_DIR": ("S1", 0x00),            # store directory header (proposal: m2api.i SD_*)
    "BMA_BASE": ("BMA", P["BM_SLACK"]),   # address of bitmap pixel (0, line 0), plane 0
    "BMB_BASE": ("BMB", P["BM_SLACK"]),
    "CLEAN_BASE": ("CLEAN", P["BM_SLACK"]),
}

# Content that must fit (region -> bytes needed).
CONTENT = {
    "TCACHE": P["TC_ENTRIES"] * P["TE_SIZE"],
    "OCACHE": P["OC_AVAIL"] + 2 * P["COP_PAL_BYTES"],
    "CCACHE": P["CC_ENTRIES"] * P["CELL_SIZE"],
    "BMA": _BM_TOTAL, "BMB": _BM_TOTAL, "CLEAN": _BM_TOTAL,
    "PIECES": P["PIECE_LISTS"] * P["PIECE_MAX"] * P["PIECE_SIZE"],
    "VSHADOW": P["PIECE_LISTS"] * P["VSHADOW_SET"],
    "BLANK": P["BLANK_BITS"] // 8,
    "R_LOG": P["RLOG_N"] * P["RLOG_SIZE"],
    "COP_LIST_A": P["COP_LIST_BYTES"], "COP_LIST_B": P["COP_LIST_BYTES"],
    "COP_CHAIN0": P["COP_CHAIN_BYTES"], "COP_CHAIN1": P["COP_CHAIN_BYTES"],
    "COP_PAL_A": P["COP_PAL_BYTES"], "COP_PAL_B": P["COP_PAL_BYTES"],
    "SPRBUF": GAME["SPRBUF_SIZE"],
    "IMAGE": 512 * KB,
}

# Game addresses that must sit at the start of a region, or inside one.
AT_START = {"IMAGE_BASE": "IMAGE", "GAME_WRAM": "WRAM", "SPRBUF": "SPRBUF", "ARC_FGVRAM": "FGVRAM",
            "ARC_BGVRAM": "BGVRAM", "ARC_STRAY": "STRAY", "ARC_SCROLL": "SCROLL", "ARC_PALETTE": "PALETTE",
            "ARC_LATCH": "LATCH", "ARC_INPUTS": "INPUT", "LOADADDR": "HAL", "STATUS": "STATUS"}
# The arcade's own addresses (the unrelocated game code uses them). M2 does not relocate.
ARCADE_FIXED = {"IMAGE_BASE": 0x000000, "GAME_WRAM": 0x1C0000, "ARC_FGVRAM": 0x080000, "ARC_BGVRAM": 0x082000,
                "ARC_STRAY": 0x083000, "ARC_SCROLL": 0x0C0000, "ARC_PALETTE": 0x100000, "ARC_LATCH": 0x140000,
                "ARC_INPUTS": 0x180000, "LOADADDR": 0x100800, "TICK_HOOK": 0x10080C, "STATUS": 0x1FF000}
# Regions the HAL writes before (or while) it unpacks the payload's blobs: they must lie outside
# the payload window [LOADADDR, LOAD_LIMIT), except the resident HAL region itself.
WRITTEN_AT_BOOT = ("VRAM", "SCROLL", "PALETTE", "SPRBUF", "WRAM", "STATUS", "IMAGE")
# Copper rule (section 5): every display list and chain buffer in one 64 KB page.
COPPER_PAGE = ("COPPER", "COP_LIST_A", "COP_LIST_B", "COP_CHAIN0", "COP_CHAIN1", "COP_MISC")
# FMODE 3: bitplane pointers and modulos are multiples of 8 bytes.
FMODE3 = ("BMA", "BMB", "CLEAN")
# Fast-RAM tags (section 7, 15.3): the regions the blitter, copper, display or Paula touch are
# chip-required; every other region is CPU-only. M2 has no sound output buffers yet (M5 adds them
# to this list). The chip-required total is the design's 728 KB.
CHIP_REQUIRED = ("BMA", "BMB", "CLEAN", "COPPER", "TCACHE", "OCACHE", "CCACHE")
CHIP_REQUIRED_KB = 728
# Store regions (T5, tools/build/stores.py): the tile store's directory starts S1; the blocks fill
# S2, S1 and S3 (in that order); the blank flags are at BLANK. All CPU-only (packed data the CPU
# decodes), so a fast-RAM profile can move them. S4 (inside the image, M4 s9h) holds blocks of the
# playable set m2p only.
STORE_REGIONS = ("S1", "S2", "S3", "S4", "BLANK")


# ------------------------------------------------------------------------------------- symbols
def game_symbols(game: dict | None = None) -> dict[str, int]:
    g = dict(GAME if game is None else game)
    g["GAME_RESET"] = g["IMAGE_BASE"] + g["GAME_RESET_OFF"]
    g["GAME_VBLANK"] = g["IMAGE_BASE"] + g["GAME_VBLANK_OFF"]
    g["ENTRY"] = g["LOADADDR"] + 8
    return g


def by_name(regions: list[Region], subs: list[Region]) -> dict[str, Region]:
    return {r.name: r for r in regions + subs}


def symbols(regions: list[Region] | None = None, subs: list[Region] | None = None,
            game: dict | None = None, params: dict | None = None) -> dict[str, int]:
    """Every MAP_* symbol of m2map.i, without the MAP_ prefix."""
    regions = REGIONS if regions is None else regions
    subs = SUBREGIONS if subs is None else subs
    out: dict[str, int] = {"VERSION": MAP_VERSION, "TAG_CPU": 0, "TAG_CHIP": 1}
    for r in regions + subs:
        out[r.name] = r.start
        out[f"{r.name}_END"] = r.end
        out[f"{r.name}_SIZE"] = r.size
        out[f"{r.name}_CHIP"] = int(r.chip)
    rs = by_name(regions, subs)
    for k, (reg, off) in DERIVED.items():
        if reg in rs:
            out[k] = rs[reg].start + off
    out.update(game_symbols(game))
    out.update(PARAMS if params is None else params)
    return out


# ------------------------------------------------------------------------------------- checks
def check(regions: list[Region] | None = None, subs: list[Region] | None = None,
          game: dict | None = None) -> list[str]:
    """Returns a list of problems (empty = the map is good)."""
    regions = REGIONS if regions is None else regions
    subs = SUBREGIONS if subs is None else subs
    g = game_symbols(game)
    errs: list[str] = []
    names = [r.name for r in regions + subs]
    for n in sorted({n for n in names if names.count(n) > 1}):
        errs.append(f"duplicate region name {n}")
    rs = by_name(regions, subs)

    def rng(r: Region) -> str:
        return f"{r.name} ${r.start:06X}-${r.end - 1:06X}"

    # 1. top-level regions tile chip RAM: sorted, no overlap, no gap
    top = sorted(regions, key=lambda r: r.start)
    pos = 0
    for r in top:
        if r.start > pos:
            errs.append(f"gap ${pos:06X}-${r.start - 1:06X} before {r.name}")
        elif r.start < pos:
            errs.append(f"{rng(r)} overlaps the region before it (which ends at ${pos - 1:06X})")
        pos = max(pos, r.end)
    if pos != CHIP_END:
        errs.append(f"top-level regions end at ${pos:06X}, not at ${CHIP_END:06X}")
    # 2. alignment and size
    for r in regions + subs:
        if r.size <= 0 or r.size % 2:
            errs.append(f"{r.name}: size {r.size} is not a positive even number")
        if r.align < 1 or r.start % r.align:
            errs.append(f"{rng(r)} is not aligned to {r.align}")
        if r.chip and r.end > CHIP_END:
            errs.append(f"{rng(r)} is chip-required but lies outside chip RAM")
    # 3. sub-regions inside their parent, siblings disjoint
    for s in subs:
        p = rs.get(s.parent or "")
        if p is None or p.parent is not None:
            errs.append(f"{s.name}: parent {s.parent!r} is not a top-level region")
            continue
        if not (p.start <= s.start and s.end <= p.end):
            errs.append(f"{rng(s)} lies outside its parent {rng(p)}")
        if s.chip != p.chip:
            errs.append(f"{s.name}: tag differs from its parent {p.name}")
    for i, a in enumerate(subs):
        for b in subs[i + 1:]:
            if a.parent == b.parent and a.start < b.end and b.start < a.end:
                errs.append(f"{rng(a)} overlaps {rng(b)}")
    # 4. copper page: one 64 KB page for every list and chain (COP1LC/COP2LC low-word moves)
    pages = {(rs[n].start // PAGE, (rs[n].end - 1) // PAGE) for n in COPPER_PAGE if n in rs}
    if len({p for pr in pages for p in pr}) > 1:
        errs.append("the copper lists and chain buffers are not in one 64 KB page")
    for n in ("COP_IDLE", "R_DONE"):
        reg, off = DERIVED[n]
        if reg in rs and (off >= rs[reg].size or (rs[reg].start + off) % 4):
            errs.append(f"{n} is not a long-aligned address inside {reg}")
    if "R_DONE" in DERIVED and DERIVED["R_DONE"][0] in rs and not rs[DERIVED["R_DONE"][0]].chip:
        errs.append("R_DONE must be in a chip-required region (the done blit writes it)")
    # 5. FMODE 3 bitmaps: plane-pointer base multiple of 8, size = bitmap + 2 x slack
    for n in FMODE3:
        if n in rs:
            r = rs[n]
            if (r.start + PARAMS["BM_SLACK"]) % 8 or PARAMS["BM_ROW"] % 8 or PARAMS["BM_LINE"] % 8:
                errs.append(f"{n}: plane pointers would not be multiples of 8 (FMODE 3)")
    # 6. content fits
    for n, need in CONTENT.items():
        if n in rs and rs[n].size < need:
            errs.append(f"{rng(rs[n])} holds {rs[n].size} bytes, needs {need}")
    # 7. game constants: at their region's start, and at the arcade's addresses (no relocation in M2)
    for k, n in AT_START.items():
        if n in rs and g[k] != rs[n].start:
            errs.append(f"{k} ${g[k]:06X} is not the start of region {n} (${rs[n].start:06X})")
    for k, v in ARCADE_FIXED.items():
        if g[k] != v:
            errs.append(f"{k} = ${g[k]:06X}, but the unrelocated game needs ${v:06X}")
    for k in ("GAME_RESET", "GAME_VBLANK"):
        im = rs.get("IMAGE")
        if im and not (im.start <= g[k] < im.end):
            errs.append(f"{k} ${g[k]:06X} lies outside the image")
    if g["TICK_HOOK"] != g["LOADADDR"] + 12:
        errs.append("TICK_HOOK must be LOADADDR + 12 (patch H1)")
    if g.get("MARK_VEC", g["TICK_HOOK"] + 8) != g["TICK_HOOK"] + 8:
        errs.append("MARK_VEC must be TICK_HOOK + 8 (patch kind mark)")
    if g["SPRBUF_SIZE"] != 0x4000:
        errs.append("SPRBUF_SIZE must be 16 KB (the arcade's sprite RAM)")
    # a game constant named like a region symbol must have the same value (one MAP_ symbol)
    for r in regions + subs:
        for suf, v in (("", r.start), ("_END", r.end), ("_SIZE", r.size), ("_CHIP", int(r.chip))):
            if f"{r.name}{suf}" in g and g[f"{r.name}{suf}"] != v:
                errs.append(f"game constant {r.name}{suf} = ${g[r.name + suf]:X} differs from the region "
                            f"symbol MAP_{r.name}{suf} = ${v:X}")
    for k in list(g) + list(PARAMS):
        if k in DERIVED:
            errs.append(f"{k} is both a derived address and a constant")
    if "WRAM" in rs and not (rs["WRAM"].start < g["WRAM_FREE"] < rs["WRAM"].end):
        errs.append("WRAM_FREE lies outside WRAM")
    # 8. payload window at load time
    lo, hi = g["LOADADDR"], g["LOAD_LIMIT"]
    for n in WRITTEN_AT_BOOT:
        if n in rs and rs[n].start < hi and lo < rs[n].end:
            errs.append(f"{rng(rs[n])} is written at boot but lies in the payload window ${lo:06X}-${hi - 1:06X}")
    if "WRAM" in rs and not (rs["WRAM"].start < g["BOOT_STACK"] <= rs["WRAM"].end):
        errs.append("BOOT_STACK is not inside or at the top of WRAM")
    if hi > rs.get("WRAM", Region("x", hi, 2, CPU, "", "")).start:
        errs.append("LOAD_LIMIT reaches into work RAM (the boot stack)")
    # 9. fast-RAM tags: chip-required exactly where the blitter, copper, display or Paula reach
    for r in regions:
        want = r.name in CHIP_REQUIRED
        if r.chip != want:
            errs.append(f"{r.name} is tagged {'chip-required' if r.chip else 'CPU-only'}, but the design makes it "
                        f"{'chip-required' if want else 'CPU-only'} (section 7)")
    kb = sum(r.size for r in regions if r.chip) / KB
    if kb != CHIP_REQUIRED_KB:
        errs.append(f"chip-required regions total {kb:g} KB, not the design's {CHIP_REQUIRED_KB} KB")
    for n in STORE_REGIONS:
        if n in rs and rs[n].chip:
            errs.append(f"store region {n} must be CPU-only")
    if "STORE_DIR" in DERIVED and DERIVED["STORE_DIR"] != ("S1", 0):
        errs.append("the store directory must start region S1 (stores.py, m2api.i SD_*)")
    return errs


def page_crossings(regions: list[Region]) -> dict[str, list[str]]:
    """64 KB page boundaries inside chip-required regions (information for the low-word rule)."""
    out = {}
    for r in regions:
        if r.chip:
            b = [f"${p * PAGE:06X}" for p in range(r.start // PAGE + 1, (r.end - 1) // PAGE + 1)]
            if b:
                out[r.name] = b
    return out


# ------------------------------------------------------------------------------------- output
def gen_asm(regions: list[Region] | None = None, subs: list[Region] | None = None) -> str:
    regions = REGIONS if regions is None else regions
    subs = SUBREGIONS if subs is None else subs
    syms = symbols(regions, subs)
    L = ["; m2map.i - the M2 chip-RAM map (m2-design.md section 7).",
         "; GENERATED by tools/build/m2map.py - do not edit; change the map there.",
         "; Region R: MAP_R start, MAP_R_END end (exclusive), MAP_R_SIZE size, MAP_R_CHIP 1 = chip-",
         "; required (blitter, copper, display or Paula touch it), 0 = CPU-only (a fast-RAM profile",
         "; may move it). Reach every region through these symbols only.",
         "\tifnd\tMAP_VERSION",
         f"MAP_VERSION\t= {MAP_VERSION}",
         "MAP_TAG_CPU\t= 0",
         "MAP_TAG_CHIP\t= 1",
         ""]

    def emit(r: Region, ind: str = ""):
        L.append(f"; {ind}{r.name}: {r.content} [{'chip-required' if r.chip else 'CPU-only'}, {r.owner}]"
                 + (f" ({r.note})" if r.note else ""))
        L.append(f"MAP_{r.name}\t= ${r.start:06X}")
        L.append(f"MAP_{r.name}_END\t= ${r.end:06X}")
        L.append(f"MAP_{r.name}_SIZE\t= ${r.size:X}\t\t; {r.size}")
        L.append(f"MAP_{r.name}_CHIP\t= {int(r.chip)}")

    L.append("; ---- regions (they tile $000000-$1FFFFF)")
    for r in sorted(regions, key=lambda r: r.start):
        emit(r)
        for s in sorted((s for s in subs if s.parent == r.name), key=lambda s: s.start):
            emit(s, "  ")
    L += ["", "; ---- derived addresses"]
    for k in DERIVED:
        if k in syms:
            L.append(f"MAP_{k}\t= ${syms[k]:06X}")
    L += ["", "; ---- game constants and boot contract (section 15.3: relocatable later)"]
    done = {f"{r.name}{s}" for r in regions + subs for s in ("", "_END", "_SIZE", "_CHIP")}
    for k in game_symbols():
        v = syms[k]
        if k in done:           # same name as a region symbol (SPRBUF, SPRBUF_SIZE, STATUS)
            L.append(f"; MAP_{k} = ${v:06X} (region symbol above)")
            continue
        L.append(f"MAP_{k}\t= ${v:06X}" if v >= 0 else f"MAP_{k}\t= {v}")
    L += ["", "; ---- sizing parameters"]
    for k, v in PARAMS.items():
        L.append(f"MAP_{k}\t= {v}")
    L += ["\tendc", ""]
    return "\n".join(L)


def gen_json(regions: list[Region] | None = None, subs: list[Region] | None = None) -> dict:
    regions = REGIONS if regions is None else regions
    subs = SUBREGIONS if subs is None else subs

    def rd(r: Region) -> dict:
        d = asdict(r)
        d.update(start=f"${r.start:06X}", end=f"${r.end:06X}", start_int=r.start, end_int=r.end,
                 tag="chip-required" if r.chip else "CPU-only")
        return d

    top = sorted(regions, key=lambda r: r.start)
    return {
        "version": MAP_VERSION,
        "generator": "tools/build/m2map.py",
        "regions": [rd(r) for r in top],
        "subregions": [rd(s) for s in sorted(subs, key=lambda s: s.start)],
        "symbols": {k: v for k, v in symbols(regions, subs).items()},
        "totals_kb": {
            "chip_required": sum(r.size for r in top if r.chip) / KB,
            "cpu_only": sum(r.size for r in top if not r.chip) / KB,
            "cpu_only_not_game": sum(r.size for r in top if not r.chip and r.kind != "game") / KB,
        },
        "page_crossings": page_crossings(top),
        "checks": check(regions, subs) or "ok",
    }


def atomic_write(path: Path, text: str) -> bool:
    """Write text to path through a temporary file and a rename (safe with parallel builds).
    Returns True if the file changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() == text:
        return False
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def write(out_dir: Path = GEN_DIR) -> dict:
    errs = check()
    if errs:
        raise SystemExit("m2map.py: map check failed:\n  " + "\n  ".join(errs))
    out_dir = Path(out_dir)
    a = atomic_write(out_dir / "m2map.i", gen_asm())
    j = atomic_write(out_dir / "m2map.json", json.dumps(gen_json(), indent=1) + "\n")
    return {"m2map.i": str(out_dir / "m2map.i"), "m2map.json": str(out_dir / "m2map.json"),
            "changed": a or j}


def table() -> str:
    rows = ["| Range | Size | Region | Content | Tag | Owner |", "|---|---|---|---|---|---|"]
    for r in sorted(REGIONS, key=lambda r: r.start):
        rows.append(f"| ${r.start:06X}-${r.end - 1:06X} | {r.size // KB} KB | {r.name} | {r.content} | "
                    f"{'chip-required' if r.chip else 'CPU-only'} | {r.owner} |")
        for s in sorted((s for s in SUBREGIONS if s.parent == r.name), key=lambda s: s.start):
            sz = f"{s.size // KB} KB" if s.size % KB == 0 else f"{s.size} B"
            rows.append(f"| ${s.start:06X}-${s.end - 1:06X} | {sz} | &nbsp;&nbsp;{s.name} | {s.content} | "
                        f"{'chip-required' if s.chip else 'CPU-only'} | {s.owner} |")
    return "\n".join(rows)


# ------------------------------------------------------------------------------------- selftest
def selftest() -> int:
    """Each planted fault must be caught; the real map must pass."""
    rs = {r.name: r for r in REGIONS}

    def edit(base: list[Region], **changes) -> list[Region]:
        """changes: NAME={field: value}; regions not named stay as they are."""
        return [replace(r, **changes[r.name]) if r.name in changes else r for r in base]

    tc, sc, oc, cp = rs["TCACHE"], rs["SCROLL"], rs["OCACHE"], rs["COPPER"]
    cases = [
        ("real map", REGIONS, SUBREGIONS, None, False),
        ("overlap", edit(REGIONS, BMB=dict(start=rs["BMB"].start - 0x1000)), SUBREGIONS, None, True),
        ("gap", edit(REGIONS, S3=dict(size=rs["S3"].size - 0x1000)), SUBREGIONS, None, True),
        ("misaligned region", edit(REGIONS, SCROLL=dict(size=sc.size + 2),
                                   TCACHE=dict(start=tc.start + 2, size=tc.size - 2)), SUBREGIONS, None, True),
        ("chain buffer outside the copper page", REGIONS,
         edit(SUBREGIONS, COP_CHAIN1=dict(start=0x180000 - 0x4B80)), None, True),
        ("copper region across a 64 KB page", edit(REGIONS, COPPER=dict(size=cp.size + 0x1000),
                                                   RSTATE=dict(start=0x180000, size=0x1000),
                                                   INPUT=dict(start=0x181000, size=0x1000),
                                                   CLEAN=dict(start=0x182000, size=rs["CLEAN"].size - 0x2000)),
         SUBREGIONS, None, True),
        ("sub-region overlap", REGIONS, edit(SUBREGIONS, COP_LIST_B=dict(start=0x175200)), None, True),
        ("tile cache too small", edit(REGIONS, TCACHE=dict(size=tc.size - 0x1000),
                                      OCACHE=dict(start=oc.start - 0x1000, size=oc.size + 0x1000)),
         SUBREGIONS, None, True),
        ("sprite buffer constant moved without the region", REGIONS, SUBREGIONS, dict(GAME, SPRBUF=0x1D1000), True),
        ("game RAM relocated (not in M2)", REGIONS, SUBREGIONS, dict(GAME, GAME_WRAM=0x1C1000), True),
        ("reset entry outside the image", REGIONS, SUBREGIONS, dict(GAME, GAME_RESET_OFF=0x80000), True),
        ("load limit into work RAM", REGIONS, SUBREGIONS, dict(GAME, LOAD_LIMIT=0x1C8000), True),
        ("r_done in CPU-only memory", REGIONS,
         [replace(s, chip=CPU) if s.parent == "COPPER" else s for s in SUBREGIONS],
         None, True),
        ("status block moved", edit(REGIONS, S3=dict(size=rs["S3"].size - 0x1000),
                                    STATUS=dict(start=0x1FE000, size=0x2000)), SUBREGIONS,
         dict(GAME, STATUS=0x1FE000), True),
        ("bitmap pointer base not a multiple of 8", edit(REGIONS, BMA=dict(start=0x141004, align=4),
                                                         LATCH=dict(size=0x1004),
                                                         BMB=dict(start=0x15B004, size=rs["BMB"].size - 4,
                                                                  align=4)),
         SUBREGIONS, None, True),
        ("chip-required region outside chip RAM", edit(REGIONS, STATUS=dict(chip=CHIP, size=0x2000)),
         SUBREGIONS, None, True),
        ("bitmap tagged CPU-only", edit(REGIONS, BMB=dict(chip=CPU)), SUBREGIONS, None, True),
        ("store region tagged chip-required", edit(REGIONS, S3=dict(chip=CHIP)), SUBREGIONS, None, True),
    ]
    bad = 0
    for name, regs, subs, game, want in cases:
        errs = check(regs, subs, game)
        ok = bool(errs) == want
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {name}: {len(errs)} problem(s)" + (f" - {errs[0]}" if errs else ""))
    print("SELFTEST " + ("PASS" if not bad else "FAIL"))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(GEN_DIR))
    ap.add_argument("--check", action="store_true", help="check only")
    ap.add_argument("--table", action="store_true", help="print the map as a Markdown table")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.table:
        print(table())
        return 0
    errs = check()
    if errs:
        print("m2map.py: map check FAILED:\n  " + "\n  ".join(errs), file=sys.stderr)
        return 1
    j = gen_json()
    summary = {"checks": "ok", "regions": len(REGIONS), "subregions": len(SUBREGIONS),
               "chip_required_kb": j["totals_kb"]["chip_required"], "cpu_only_kb": j["totals_kb"]["cpu_only"]}
    if not a.check:
        summary.update(write(Path(a.out_dir)))
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
