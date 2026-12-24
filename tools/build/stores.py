#!/usr/bin/env python3
"""M2 tile stores: content sets of ZX0 blocks with directories and blank flags (m2-design.md 6.3).

Replaces tools/build/bgtiles.py for M2. A content set is the tiles one build can show; the store
holds each of them once, as an independent ZX0 block that decodes to one 16x16 4 bpp tile, and a
directory that maps a tile number to its block. The renderer decodes a tile on a cache miss
(gfx_decode, T3); it never keeps block addresses anywhere else.

  tools/.venv/bin/python tools/build/stores.py build  [--set m2] [--out DIR] [--roms DIR|ZIP]
                                                      [--allow-missing-sources]
  tools/.venv/bin/python tools/build/stores.py verify [--set m2 | --store DIR] [--scenario S.json ...] [--capture]
  tools/.venv/bin/python tools/build/stores.py usage  [--set m2]     (scan the sources, print counts)
  tools/.venv/bin/python tools/build/stores.py dump   CHIP.bin [--set m2 | --store DIR]  (check a chip-RAM dump)
  tools/.venv/bin/python tools/build/stores.py selftest
  tools/.venv/bin/python tools/build/stores.py sets [--made]   (sources, whether they exist, how they are made)

A store directory (build's --out, default build/m2/stores/SET/) holds s1.bin, s2.bin, s3.bin and
blank.bin (region images, each starting at its region's address), store.json (the report, with
each region file's size and SHA1), tiles.json and loadplan.json. --store DIR always reads the
files in DIR itself; a region file whose size or SHA1 differs from store.json, or a directory
header whose set name or id differs, makes verify and dump FAIL (and m2.py refuse the directory).

Everything written is ROM-derived (tile numbers, compressed tiles) and goes under build/ only.
This file holds the format, the content-set rules and addresses; no ROM data.

------------------------------------------------------------------------------------------------
Store format, version 2 (in RAM; all multi-byte values big-endian; addresses are absolute A1200
chip-RAM addresses, 24-bit values in 32-bit longs). It is the proposal of src/hal/m2api.i (SD_*),
with these details fixed:

  Directory header at MAP_STORE_DIR (the start of S1), SD_SIZE = 32 bytes as in m2api.i, then
  32 bytes of extension that readers may ignore:
     +0  l 'MST1'                    +4  w version 2        +6  w flags (SDF_*)
     +8  l sprite page table          +12 l sprite block table
     +16 l tilemap page table         +20 l tilemap block table
     +24 l blank-flag bits (= MAP_BLANK)
     +28 w sprite pages (SPR_NPAGES)  +30 w tilemap pages (TILE_NPAGES)
     extension:
     +32 w sprite blocks              +34 w tilemap blocks
     +36 l content-set id (CRC-32 of the set's tile lists; changes when the content changes)
     +40 l bytes of block data        +44 l end of the directory (first byte after the tables)
     +48 16 bytes: content-set name, ASCII, zero-padded
  Page table: one long per 64 tile numbers: the address of that page, or 0 (no tile of the
     page is in the store). Page p covers tile numbers 64 p .. 64 p + 63.
  Page: 64 words; word t & 63 = block index of tile t, or $FFFF (absent).
  Block table: one long per block index: the block's address, or 0 = not loaded (an M6 loader
     fills it when the block arrives; M2 loads everything at boot, so no entry is 0).
  Block: a ZX0 stream (format v2, as tools/bin/zx0 writes it and src-ext unzx0_68000.S reads
     it) that decodes to exactly 128 bytes: one tile, 16 rows of 8 bytes, a byte per pair of
     pixels, left pair first. The byte holds the pair's four bitplanes as bit pairs, the left
     pixel in the higher bit of each: bits 7-6 plane 2, 5-4 plane 0, 3-2 plane 3, 1-0 plane 1
     (plane k = bit k of the arcade pen). That is the order from which gfx_decode reaches
     bitplane rows in 4 delta swaps per row (TE_STEPS below; version 1 held the chunky byte,
     pen of the left pixel in the high nibble, which took 7). Byte for byte it is a renaming of
     the chunky byte (BLOCK_TAB), so a block has exactly the packed size of its chunky form;
     rows of plain bitplane words would pack 16-24 % worse over the m2 set and not fit the
     regions. Unflipped: the reader applies the flips. Every block starts at an even address
     and is position-independent. Identical tiles of one set share one block (several page
     entries hold the same index).
  Lookup: tile t of a set -> page = page_table[t >> 6]; 0 -> absent. index = page[t & 63];
     $FFFF -> absent. address = block_table[index]; 0 -> not loaded. Tile numbers at or above
     64 x pages are absent. Callers reduce the arcade code first as MAME does: sprites
     code mod 24,576, tilemap tiles code & $3FFF.
  Blank flags at MAP_BLANK, 3,072 bytes: bit (t & 7) of byte (t >> 3) is 1 when sprite tile t
     has no opaque pixel (all pens 0); that is the bit `btst d0,(a0,d1.w)` tests with
     d1 = t >> 3 and d0 = t. Global (all 24,576 sprite tiles, whatever the content set), so the
     front-end can skip blank pieces before any lookup. Blank sprite tiles are not stored.
  Tilemap tiles that are blank (all pen 0) are stored like any other tile (they share one block),
     so a tilemap lookup of a used tile always succeeds.

Placement: the directory first in S1; then the blocks, in first-use order over both sets (the
order in which the content set's sources first show them), filling the regions in FILL order:
S2 first (it is inside the payload window, so its bytes load in place at no unpacking cost),
then the rest of S1, then S3 (the M5 sound reserve). A block never straddles a region end.

Why this suits interrupt-driven loading (M6): blocks are self-contained and position-independent,
so a loader can append the next area's blocks chunk by chunk and set their block-table entries as
they arrive (entry 0 = not loaded); pages and page tables can be prepared before the blocks;
shared tiles keep their blocks; decoded caches never point into the store. The build also writes
a load plan (blocks in load order, in 5,632-byte track chunks, with the indices each chunk
completes) for that loader.

------------------------------------------------------------------------------------------------
Content sets (CONTENT_SETS): the union of the tiles that a list of usage sources shows, plus the
tilemap tiles of the game's own level maps and fixed screens where listed. A usage source is a
MAME capture stream (tools/mame/lua/video_capture.lua) with a frame range:
  - sprites: every sprite RAM entry that is non-zero, whose 16x16 box meets the 320x240 window
    and whose tile has an opaque pixel (as the renderer's front-end, m2-design 4.1); for frame
    c the list entries 50-349 come from frame c + 1, as at the tick-end snapshot;
  - tilemap tiles: every VRAM cell of both layers in the window at the frame's scroll, with a
    margin of TILE_MARGIN_X cells left and right and TILE_MARGIN_Y above and below, at the BG
    scroll and at the FG scroll (M2 shows FG at the BG X, decision 13.1-B; the margin covers the
    renderer's incoming column).
Sprite tile ranges listed in a set's static_spr (STATIC_SPR_HUD: sprite pages 0-3, the fonts and
the HUD) are held whole, whatever the captures showed: what the text and HUD routines draw depends
on play (T7). The renderer counts every tile it asks for and the store lacks (r_stats RT_DECMISS).
The scans are cached in build/m2/cache/usage/ (keyed by the capture's size and time and the scan
rule). The sources are MAME captures under build/ (not tracked); `stores.py sets --made` shows
how each one is made. A source whose capture is missing is skipped with a warning on stderr, and
a build refuses the set (it would silently lack those tiles and get another set id) unless
--allow-missing-sources is given; the report then lists the missing sources.

--verify (verify command; m2.py --verify-store): for every scenario (tools/scenarios/*.json, or
those given), the tiles its own MAME capture shows (the same scan) are looked up and decoded
through the built RAM image exactly as gfx_decode does (header, page table, page, block table,
then the ZX0 stream with a bit-exact model of the depacker), and each decoded block is compared
with the block form of the tile decoded from the ROMs (te_from_block models gfx_decode's row
conversion and flips; the selftest checks it against the bitplanes for every bit and flip). A scenario passes when every used tile decodes to the ROM
tile. The report also gives leave-one-out coverage: how many of the scenario's tiles the store
would hold without the scenario's own capture among the sources (a measure of the margin for play
the recordings never showed).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import multiprocessing as mp
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "assets"))
sys.path.insert(0, str(ROOT / "tools" / "analysis"))
sys.path.insert(0, str(ROOT / "tools" / "build"))

import m2map  # noqa: E402

ZX0 = ROOT / "tools" / "bin" / "zx0"
DZX0 = ROOT / "tools" / "bin" / "dzx0"
CACHE = Path(os.environ["M2_CACHE"]).resolve() if os.environ.get("M2_CACHE") else ROOT / "build" / "m2" / "cache"
ZX0_CACHE = CACHE / "zx0"
USAGE_CACHE = CACHE / "usage"
OUT = ROOT / "build" / "m2" / "stores"

MAP = m2map.symbols()

# ------------------------------------------------------------------------------------- format
SD_MAGIC = b"MST1"
SD_VERSION = 2                  # 2: blocks hold plane bit pairs per pixel pair (1: chunky bytes)
SD_SIZE = 32                    # m2api.i SD_SIZE
SD_EXT = 64                     # header including the extension
SD_NAME_LEN = 16
SDF_NONE = 0
PAGE_TILES = 64
ABSENT = 0xFFFF
TILE_BYTES = 128                # 16 rows x 8 bytes, one byte per pixel pair (block_bytes)
N_SPR = 24576
N_TILE = 16384
SETS = ("spr", "tile")          # sprite set, tilemap set (layers 0 and 1 share it)
NPAGES = {"spr": N_SPR // PAGE_TILES, "tile": N_TILE // PAGE_TILES}    # 384, 256
BLANK_BYTES = N_SPR // 8        # 3,072
FILL = ("S2", "S1", "S3")       # block placement order
TRACK = 5632                    # one track of a DD floppy (adf.py)

# header field offsets (m2api.i SD_*)
SD_MAGIC_O, SD_VERSION_O, SD_FLAGS_O = 0, 4, 6
SD_SPR_PAGES, SD_SPR_BLOCKS, SD_TILE_PAGES, SD_TILE_BLOCKS, SD_BLANK = 8, 12, 16, 20, 24
SD_SPR_NPAGES, SD_TILE_NPAGES = 28, 30
SD_SPR_NBLOCKS, SD_TILE_NBLOCKS, SD_SETID, SD_BLOCKBYTES, SD_DIREND, SD_NAME = 32, 34, 36, 40, 44, 48

# ------------------------------------------------------------------------------------- usage scan
WIN_W, WIN_H, VIS_Y0 = 320, 240, 8
TILE_MARGIN_X = 2               # cells beyond the window, left and right
TILE_MARGIN_Y = 1               # cells above and below
SCAN_VERSION = 2                # bump when the scan rule changes (invalidates the cache)


@dataclass(frozen=True)
class Source:
    """A MAME capture and the frames of it that belong to a content set.
    until: 'all' (every frame), 'stage2' (frames before the first frame of stage 2: d6 in
    [$20, $100] from the timeline, or scene index $1C0171 >= 3 with a player in the game from the
    capture's work-RAM samples).
    frames: frame windows (first, end) that belong to the set, end exclusive; empty = every frame (s3i2a, the
    stage-1 set: the attract screens that CONTENT_S1 shows). Only a source that has windows hashes them into its
    scan key, so the other sources' cached scans and the stores built from them stay the same."""
    name: str
    capture: str                # repo-relative path
    until: str = "all"
    timeline: str | None = None  # full2_timeline.lua timeline.csv (d6 per frame)
    note: str = ""
    made: str = ""              # how the capture is (re)made: the command or the doc that has it
    frames: tuple = ()          # ((first, end), ...): only these frames are scanned (empty = all)


_VP = "tools/analysis/video_profile.py capture --name {n} {args} (docs/analysis/video-profile.md, section 10)"
_M1CAP = ("step 1's capture of the M1 scenario (docs/m2-step1.md, spike W: m1_scenario.lua chained with "
          "video_capture.lua; stores.capture_scenario runs the same headless capture)")
_BOT = _VP.replace("{args}", "--bot {bot} --seed {seed} --frames 54000")
SOURCES = {s.name: s for s in [
    Source("attract", "build/video/runs/attract/capture.vfr.gz", "all",
           note="Phase 0: 18,000 frames of the attract loop (title, profiles, demo fight)",
           made=_VP.format(n="attract", args="--frames 18000")),
    Source("m1_attract", "build/m2s1/data/m1cap/m1_attract/capture.vfr.gz", "all", note="scenario capture", made=_M1CAP),
    Source("m1_demo", "build/m2s1/data/m1cap/m1_demo/capture.vfr.gz", "all", note="scenario capture", made=_M1CAP),
    # m1_demo's frames that the stage-1 build's short attract shows (s3i2a; frames from s3i2a/s1b.py and the
    # work-RAM samples of A5+$1B0): stage 1's street before the ranking, the title (logo), the how-to demo, the
    # second title; not the ranking, the story, the bios, the FBI screen or the second cycle's stage preview
    Source("m1_demo_s1", "build/m2s1/data/m1cap/m1_demo/capture.vfr.gz", "all", note="m1_demo, CONTENT_S1 frames",
           made=_M1CAP, frames=((0, 240), (422, 677), (2036, 5143), (5885, 1 << 30))),
    Source("m1_stage1", "build/m2s1/data/m1cap/m1_stage1/capture.vfr.gz", "all", note="scenario capture", made=_M1CAP),
    Source("full1", "build/video/runs/full1/capture.vfr.gz", "stage2", note="1P recording full1",
           made=_VP.format(n="full1", args="--playback rec/inp/full1.inp --cfg-from rec/cfg --frames 34500")),
    Source("full2", "build/full2/video/capture.vfr.gz", "stage2", "build/full2/timeline/timeline.csv",
           note="1P recording of the whole game",
           made="video_capture.lua and full2_timeline.lua runs of rec/inp/full2.inp "
                "(docs/analysis/full2-coverage.md, section 11)"),
    Source("p2", "build/m2s1/data/p2/video/capture.vfr.gz", "stage2", "build/m2s1/data/p2/timeline/timeline.csv",
           note="2P approximation: full2's P1 inputs plus the P2 helper",
           made="build/m2s1/data/p2/run_p2.sh: full2.inp replayed with tools/mame/run.py --p2 "
                "(docs/m2-step1.md, spike W)"),
    Source("bot1p_s1", "build/video/runs/bot1p_s1/capture.vfr.gz", "stage2", note="Phase 0 bot, 1P",
           made=_BOT.format(n="bot1p_s1", bot=1, seed=1)),
    Source("bot1p_s2", "build/video/runs/bot1p_s2/capture.vfr.gz", "stage2", note="Phase 0 bot, 1P",
           made=_BOT.format(n="bot1p_s2", bot=1, seed=2)),
    Source("bot2p_s1", "build/video/runs/bot2p_s1/capture.vfr.gz", "stage2", note="Phase 0 bot, 2P",
           made=_BOT.format(n="bot2p_s1", bot=2, seed=1)),
    Source("bot2p_s2", "build/video/runs/bot2p_s2/capture.vfr.gz", "stage2", note="Phase 0 bot, 2P",
           made=_BOT.format(n="bot2p_s2", bot=2, seed=2)),
    Source("bot2p_s3", "build/video/runs/bot2p_s3/capture.vfr.gz", "stage2", note="Phase 0 bot, 2P",
           made=_BOT.format(n="bot2p_s3", bot=2, seed=3)),
]}

# Sprite tiles that a content set holds whole (every tile with an opaque pixel), whatever the
# captures showed: (first, end, what). Sprite pages 0-3 hold the game's two fonts, the HUD's labels,
# digits, bars and icons, the start screen's banners and the player portraits. What the game's text
# and HUD routines draw depends on play (scores, counters, the letters of the name entry), so no set
# of recordings can be relied on to show all of it: in the final M2 verification, a play to the
# name entry showed three letters that no capture had (sprite tiles 63, 70 and 72), and the
# renderer left them out (T7). Pages 0-3 add 38 tiles to the captures' set.
STATIC_SPR_HUD = (0, 256, "sprite pages 0-3: fonts, HUD labels, digits, bars and icons, banners, portraits")
# The playable set m2p (M4 s9h): 23 player frames that no capture shows (P2's carry walk among them:
# gfx_decode found their tiles absent and the pose drew empty, the M4 "blink"), as 12 sprite tile
# ranges (lo, hi exclusive; build/perf/m4b/s9g/add.txt). Their blocks go to region S4 (the image's
# $FF fill hole), so the scenario, timing and bench builds keep set m2 and stay byte-identical.
_PLAYERS_WHAT = "player frames no capture shows (M4 s9h)"
STATIC_SPR_PLAYERS = tuple((lo, hi + 1, _PLAYERS_WHAT) for lo, hi in (
    (0x299, 0x2F0), (0x323, 0x34E), (0x49A, 0x4B0), (0x524, 0x533), (0x5A2, 0x5B3), (0x5DE, 0x5F1),
    (0x7AC, 0x7B9), (0x7C6, 0x7D2), (0x959, 0x96D), (0x9CB, 0x9F5), (0xCBB, 0xCD0), (0xE3D, 0xECE)))

_SRC_1P = ["attract", "m1_attract", "m1_demo", "m1_stage1", "full2", "full1", "bot1p_s1", "bot1p_s2"]
_SRC_2P = ["p2", "bot2p_s1", "bot2p_s2", "bot2p_s3"]
CONTENT_SETS = {
    "m2": {
        "description": "M2 playable set: boot, title, attract, start screen, map, stage 1 and bonus scene 1, "
                       "one or two players, game over and the name entry (m2-design 6.3); covers every M2 "
                       "test scenario",
        "sources": _SRC_1P + _SRC_2P,
        "static_l1": "shown",   # layer-1 level maps 0-3 and fixed screens that the captures show
        "static_spr": [STATIC_SPR_HUD],
    },
    "m2_1p": {
        "description": "the m2 set without the second player's graphics (about 25 KB smaller): "
                       "the fallback if the m2 set outgrows S1-S3",
        "sources": _SRC_1P,
        "static_l1": "shown",
        "static_spr": [STATIC_SPR_HUD],
    },
    "m2p": {
        "description": "the playable builds' set (m2.py --store auto without --scenario): m2 plus the player "
                       "frames no capture shows, in region S4 after S2, S1 and S3; S3 keeps m2's free room "
                       "(the M5 sound reserve)",
        "sources": _SRC_1P + _SRC_2P,
        "static_l1": "shown",
        "static_spr": [STATIC_SPR_HUD, *STATIC_SPR_PLAYERS],
        "fill": ("S2", "S1", "S3", "S4"),
        "reserve": {"S3": 3998},
    },
    "s1": {
        "description": "the stage-1 build's set (m2.py --content s1, CONTENT_S1; M5 Q5): stage 1, its bonus round "
                       "(1P and 2P), the title and the short attract (stage 1's street, the title, the how-to "
                       "demo); S3 last, its free room for the sound set (b2b2's s1bx plus m1_demo's CONTENT_S1 frames)",
        "sources": ["m1_stage1", "full2", "full1", "bot1p_s1", "bot1p_s2"] + _SRC_2P + ["m1_demo_s1"],
        "static_l1": "shown",
        "static_spr": [STATIC_SPR_HUD, *STATIC_SPR_PLAYERS],
        "fill": ("S2", "S1", "S4", "S3"),
    },
    "s1u": {
        "description": "s1 with all of m1_demo (every attract screen of one cycle): a measurement, not a build's set",
        "sources": ["m1_stage1", "full2", "full1", "bot1p_s1", "bot1p_s2"] + _SRC_2P + ["m1_demo"],
        "static_l1": "shown",
        "static_spr": [STATIC_SPR_HUD, *STATIC_SPR_PLAYERS],
        "fill": ("S2", "S1", "S4", "S3"),
    },
}


def rel(p: Path) -> str:
    p = Path(p)
    return str(p.relative_to(ROOT)) if p.is_absolute() and p.is_relative_to(ROOT) else str(p)


def atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def atomic_json(path: Path, obj) -> None:
    atomic_bytes(path, (json.dumps(obj, indent=1) + "\n").encode())


# ------------------------------------------------------------------------------------- ROM tiles
_TILES: dict | None = None


def rom_tiles(roms_src: str | None = None) -> dict[str, np.ndarray]:
    """Decoded pens [n, 16, 16] of both gfx regions, from the user's ROMs (SHA1-checked)."""
    global _TILES
    if _TILES is None:
        import gfx  # tools/assets/gfx.py
        import roms
        regs = roms.load_regions(Path(roms_src)) if roms_src else roms.load_regions()
        _TILES = {"spr": gfx.decode_sprites(regs["sprites"]), "tile": gfx.decode_bgtiles(regs["bgtiles"]),
                  "maincpu": regs["maincpu"]}
    return _TILES


def chunky(pens: np.ndarray) -> bytes:
    """[16, 16] pens -> 128 bytes, left pixel in the high nibble."""
    p = pens.astype(np.uint8)
    return ((p[:, 0::2] << 4) | p[:, 1::2]).tobytes()


# gfx.s's row conversion (GFX_LINE): the two longs of a stored row, d1 (first) and d0, become
# d0 = planes 0:1 and d1 = planes 2:3. ("x", s, m): bit i of d1 changes places with bit i + s
# of d0 for the bits i of m; ("w", s, m): bits i and i + s change places in d0 and in d1.
TE_STEPS = (("x", 8, 0x00FF00FF), ("x", 2, 0x33333333), ("w", 12, 0x0000F0F0))
TE_BYTES = 160                  # MAP_TE_SIZE: 16 rows x [plane 0, 1, 2, 3, mask] words


def _te_step(st: tuple, d0: int, d1: int) -> tuple[int, int]:
    kind, s, m = st
    if kind == "x":
        t = ((d0 >> s) ^ d1) & m
        return d0 ^ (t << s), d1 ^ t
    t0, t1 = ((d0 >> s) ^ d0) & m, ((d1 >> s) ^ d1) & m
    return d0 ^ t0 ^ (t0 << s), d1 ^ t1 ^ (t1 << s)


def row_to_block(d0: int, d1: int) -> bytes:
    """8 stored bytes of a row from its plane longs (planes 0:1, planes 2:3): the steps undone."""
    for st in reversed(TE_STEPS):
        d0, d1 = _te_step(st, d0, d1)
    return struct.pack(">II", d1, d0)


def _block_tab() -> bytes:
    """Chunky byte (left pen high) -> stored byte: the row conversion undone on one pixel pair."""
    tab = bytearray(256)
    for b in range(256):
        pl = [(((b >> 4) >> k) & 1) << 15 | ((b >> k) & 1) << 14 for k in range(4)]
        row = row_to_block(pl[0] << 16 | pl[1], pl[2] << 16 | pl[3])
        if any(row[1:]):
            raise AssertionError("TE_STEPS do not keep a pixel pair in its byte")
        tab[b] = row[0]
    if len(set(tab)) != 256:
        raise AssertionError("TE_STEPS: the byte map is not one to one")
    return bytes(tab)


BLOCK_TAB = _block_tab()


def block_bytes(pens: np.ndarray) -> bytes:
    """[16, 16] pens -> the 128 bytes a store block decodes to (format version 2)."""
    return chunky(pens).translate(BLOCK_TAB)


def te_bytes(pens: np.ndarray, flags: int = 0) -> bytes:
    """The tile entry gfx_decode must write: 16 rows of planes 0-3 and the mask, straight from
    the pens. flags: 1 = flip x, 2 = flip y."""
    p = np.asarray(pens).astype(np.int64)
    if flags & 1:
        p = p[:, ::-1]
    if flags & 2:
        p = p[::-1, :]
    w = 1 << (15 - np.arange(16))
    cols = [(((p >> k) & 1) * w).sum(1) for k in range(4)] + [((p != 0) * w).sum(1)]
    return np.stack(cols, 1).astype(">u2").tobytes()


def te_from_block(b: bytes, flags: int = 0) -> bytes:
    """Model of gfx.s gfx_pass: the unpacked block -> the 160-byte tile entry, the same steps on
    the same registers. flags: 1 = flip x, 2 = flip y."""
    rows = []
    for r in range(16):
        first, second = struct.unpack_from(">II", b, 8 * r)
        if flags & 1:                                # gfx_flipx: halves, pairs, pixels of a pair
            d0, d1 = (int.from_bytes(x.to_bytes(4, "big"), "little") for x in (first, second))
            d0 = ((d0 & 0x55555555) << 1) | ((d0 >> 1) & 0x55555555)
            d1 = ((d1 & 0x55555555) << 1) | ((d1 >> 1) & 0x55555555)
        else:
            d1, d0 = first, second
        for st in TE_STEPS:
            d0, d1 = _te_step(st, d0, d1)
        m = d0 | d1
        rows.append(struct.pack(">IIH", d0, d1, (m | (m >> 16)) & 0xFFFF))
    return b"".join(rows[::-1] if flags & 2 else rows)


def unchunky(b: bytes) -> np.ndarray:
    a = np.frombuffer(b, dtype=np.uint8).reshape(16, 8)
    out = np.empty((16, 16), dtype=np.uint8)
    out[:, 0::2] = a >> 4
    out[:, 1::2] = a & 15
    return out


def blank_bits(spr: np.ndarray) -> bytes:
    """Blank flags: bit (t & 7) of byte (t >> 3) = sprite tile t has no opaque pixel."""
    blank = ~(spr.reshape(len(spr), -1) != 0).any(1)
    out = bytearray(BLANK_BYTES)
    for t in np.nonzero(blank)[0].tolist():
        out[t >> 3] |= 1 << (t & 7)
    return bytes(out)


# ------------------------------------------------------------------------------------- usage
def _cut_frame(src: Source) -> int | None:
    """First frame that no longer belongs to the set (None = all frames), from a timeline."""
    if src.until == "all" or not src.timeline:
        return None
    p = ROOT / src.timeline
    if not p.exists():
        return None
    with open(p) as f:
        for r in csv.DictReader(f):
            if r["d6"] and 0x20 <= int(r["d6"]) <= 0x100:
                return int(r["frame"])
    return None


def scan_key(src: Source) -> str:
    p = ROOT / src.capture
    st = p.stat()
    tl = (ROOT / src.timeline).stat().st_size if src.timeline and (ROOT / src.timeline).exists() else 0
    s = f"{SCAN_VERSION}|{src.capture}|{st.st_size}|{int(st.st_mtime)}|{src.until}|{tl}|{TILE_MARGIN_X}|{TILE_MARGIN_Y}"
    if src.frames:
        s += f"|frames={src.frames}"
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def scan_capture(src: Source, spr_npix: np.ndarray) -> dict:
    """Tile use of one source: first-use frame of every sprite tile and tilemap tile."""
    from video_capture_io import read_capture
    cap = ROOT / src.capture
    cut = _cut_frame(src)
    ent = np.arange(1024)
    list_rows = ((ent >= 50) & (ent < 350))[:, None]
    first_spr = np.full(N_SPR, -1, dtype=np.int64)
    first_tile = np.full(N_TILE, -1, dtype=np.int64)
    first_tile_all = np.full(N_TILE, -1, dtype=np.int64)     # any VRAM cell (information)
    ys = np.arange(-TILE_MARGIN_Y * 16, WIN_H + TILE_MARGIN_Y * 16, 16)
    xs = np.arange(-TILE_MARGIN_X * 16, WIN_W + TILE_MARGIN_X * 16, 16)
    prev = None
    n = 0
    stop = "end of capture"
    t0 = time.time()
    for fr in read_capture(cap):
        if src.until == "stage2" and cut is None and fr.ram is not None:
            if fr.ram[0x1A9] > 0 and fr.ram[0x171] >= 3:     # a player in the game, scene >= stage 2a
                cut = fr.frame
        if prev is not None and src.frames and not any(a <= prev.frame < b for a, b in src.frames):
            prev = None                              # outside the source's frame windows
        if prev is not None:
            # frame c = prev: its fixed entries and VRAM, the list entries of frame c + 1
            _scan_sprites(np.where(list_rows, fr.spr, prev.spr), spr_npix, prev.frame, first_spr)
            _scan_vram(prev, xs, ys, first_tile, first_tile_all)
            n += 1
            prev = None
        if cut is not None and fr.frame >= cut:
            stop = f"stage 2 from frame {cut}"
            break
        prev = fr
    if prev is not None and src.frames and not any(a <= prev.frame < b for a, b in src.frames):
        prev = None
    if prev is not None:                             # the last frame of the capture
        _scan_sprites(prev.spr, spr_npix, prev.frame, first_spr)
        _scan_vram(prev, xs, ys, first_tile, first_tile_all)
        n += 1
    return {"name": src.name, "capture": src.capture, "frames": n, "cut": cut, "stop": stop,
            "first_spr": first_spr, "first_tile": first_tile, "first_tile_all": first_tile_all,
            "seconds": round(time.time() - t0, 1)}


def _scan_sprites(spr: np.ndarray, spr_npix: np.ndarray, frame: int, first: np.ndarray) -> None:
    w = spr[:, :5].astype(np.int64)
    nz = w.any(1)
    attr = w[:, 1] & 0xFF
    x = (w[:, 0] & 0xFF) + ((attr >> 5) & 1) * 256 - 28
    y = (w[:, 4] & 0xFF) + ((attr >> 4) & 1) * 256 - 16 - VIS_Y0
    code = (((w[:, 2] & 0xFF) << 8) | (w[:, 3] & 0xFF)) % N_SPR
    vis = nz & (x > -16) & (x < WIN_W) & (y > -16) & (y < WIN_H) & (spr_npix[code] > 0)
    t = code[vis]
    new = t[first[t] < 0]
    first[new] = frame


def _scan_vram(fr, xs: np.ndarray, ys: np.ndarray, first: np.ndarray, first_all: np.ndarray) -> None:
    fgx, fgy, bgx, bgy = fr.scroll
    cells = set()
    for sx, sy in ((bgx, bgy), (fgx, fgy), (bgx, fgy)):
        rows = (((ys + VIS_Y0 + sy) & 511) >> 4)
        cols = (((xs + sx) & 511) >> 4)
        e = (rows[:, None] * 32 + cols[None, :]).ravel()
        cells.update(e.tolist())
    e = np.fromiter(cells, dtype=np.int64)
    for v in (fr.vram0, fr.vram1):
        codes = v.reshape(1024, 2)[:, 1].astype(np.int64) & (N_TILE - 1)
        t = codes[e]
        new = np.unique(t[first[t] < 0])
        first[new] = fr.frame
        ta = np.unique(codes)
        first_all[ta[first_all[ta] < 0]] = fr.frame


def usage(name: str, spr_npix: np.ndarray, refresh: bool = False, quiet: bool = False) -> dict | None:
    """Cached scan of one source (None if its capture does not exist)."""
    src = SOURCES[name] if isinstance(name, str) else name
    if not (ROOT / src.capture).exists():
        return None
    key = scan_key(src)
    p = USAGE_CACHE / f"{src.name}-{key}.npz"
    if p.exists() and not refresh:
        z = np.load(p, allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        return {**meta, "first_spr": z["first_spr"], "first_tile": z["first_tile"],
                "first_tile_all": z["first_tile_all"], "cached": True}
    if not quiet:
        print(f"stores.py: scanning {src.name} ({src.capture})", file=sys.stderr, flush=True)
    r = scan_capture(src, spr_npix)
    meta = {k: v for k, v in r.items() if not k.startswith("first_")}
    USAGE_CACHE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".npz", dir=USAGE_CACHE)
    os.close(fd)
    np.savez_compressed(tmp, first_spr=r["first_spr"], first_tile=r["first_tile"],
                        first_tile_all=r["first_tile_all"], meta=np.array(json.dumps(meta)))
    os.replace(tmp, p)
    return {**r, "cached": False}


def _usage_job(args):
    name, spr_npix = args
    u = usage(name, spr_npix)
    return name, (None if u is None else {k: v for k, v in u.items()})


def scan_sources(names: list[str], spr_npix: np.ndarray, jobs: int = 6) -> dict[str, dict | None]:
    """Scan (or load from the cache) several sources, in parallel."""
    todo = [n for n in names if n in SOURCES]
    cold = [n for n in todo if (ROOT / SOURCES[n].capture).exists()
            and not (USAGE_CACHE / f"{n}-{scan_key(SOURCES[n])}.npz").exists()]
    if jobs > 1 and len(cold) > 1 and _can_fork():
        with mp.get_context("fork").Pool(min(jobs, len(todo))) as pool:
            res = dict(pool.map(_usage_job, [(n, spr_npix) for n in todo]))
    else:
        res = dict(_usage_job((n, spr_npix)) for n in todo)
    return {n: res.get(n) for n in names}


# ------------------------------------------------------------------------------------- static tiles
def static_l1_parts(maincpu: bytes) -> list[tuple[str, set[int]]]:
    """Layer-1 tiles of each fixed screen and level map 0-3 (tools/build/bgtiles.py's sources,
    verified against the attract and stage-1 captures in M1), one entry per screen or level."""
    import bgtiles
    rom = bgtiles.Rom(maincpu)
    chain = rom.screen_chain()
    parts = []
    for a, fl in bgtiles.SCREENS_L1:
        parts.append((f"screen ${a:06X}", {t for t, _ in rom.screen_combos(a, fl)}))
    for tab in bgtiles.SCREEN_TABLES_L1:
        i = 0
        while (a := bgtiles.SCREEN_CHAIN + rom.w(tab + 2 * i)) in chain:
            parts.append((f"screen ${a:06X} (table ${tab:06X})", {t for t, _ in rom.screen_combos(a)}))
            i += 1
    for lv in bgtiles.LEVELS:
        parts.append((f"level {lv}", {t for t, _ in rom.level_combos(lv)}))
    return parts


# ------------------------------------------------------------------------------------- content set
@dataclass
class Content:
    name: str
    order: dict[str, list[int]]          # set -> tiles in first-use order
    first: dict[str, dict[int, tuple]]   # set -> tile -> (source index, frame)
    sources: list[dict]                  # per source: name, frames, counts, skipped
    static: dict
    missing: list[str] = field(default_factory=list)     # sources whose capture does not exist


def content(set_name: str, exclude: tuple = (), jobs: int = 6, tiles: dict | None = None) -> Content:
    """The tiles of a content set, in first-use order (sources in their listed order, then frame)."""
    cs = CONTENT_SETS[set_name]
    tiles = tiles or rom_tiles()
    spr_npix = (tiles["spr"].reshape(N_SPR, -1) != 0).sum(1)
    names = [n for n in cs["sources"] if n not in exclude]
    scans = scan_sources(names, spr_npix, jobs)
    first: dict[str, dict[int, tuple]] = {"spr": {}, "tile": {}}
    info = []
    for si, n in enumerate(names):
        u = scans[n]
        if u is None:
            info.append({"name": n, "capture": SOURCES[n].capture, "skipped": "capture not found"})
            print(f"stores.py: warning: set {set_name}: source {n} skipped, its capture {SOURCES[n].capture} does "
                  f"not exist (made by: {SOURCES[n].made or 'see stores.py sets'})", file=sys.stderr)
            continue
        for s, key in (("spr", "first_spr"), ("tile", "first_tile")):
            f = u[key]
            for t in np.nonzero(f >= 0)[0].tolist():
                k = (si, int(f[t]))
                if t not in first[s] or k < first[s][t]:
                    first[s][t] = k
        info.append({"name": n, "capture": u["capture"], "frames": u["frames"], "cut": u["cut"],
                     "stop": u["stop"], "spr": int((u["first_spr"] >= 0).sum()),
                     "tile": int((u["first_tile"] >= 0).sum()),
                     "tile_any_vram_cell": int((u["first_tile_all"] >= 0).sum())})
    static: dict = {}
    if cs.get("static_spr"):
        # sprite tile ranges held whole (STATIC_SPR_HUD); blank tiles are never stored. Ordered after
        # every source's tiles, so the blocks the captures order come first.
        added_spr, ranges = 0, []
        for lo, hi, what in cs["static_spr"]:
            n0 = added_spr
            for t in range(lo, hi):
                if spr_npix[t] and t not in first["spr"]:
                    first["spr"][t] = (len(names) + 1, t)
                    added_spr += 1
            ranges.append({"tiles": f"{lo}-{hi - 1}", "what": what, "added": added_spr - n0})
        static["spr_ranges"] = ranges
        static["spr_tiles_added"] = added_spr
    if cs.get("static_l1"):
        # a fixed screen or level map that the captures show (at least one of its tiles) is
        # included whole: the parts the recordings never scrolled to or never drew are then in
        # the store too. Screens the captures never show belong to later areas.
        seen = set(first["tile"])
        added, shown, unseen = 0, [], []
        for pname, ts in static_l1_parts(tiles["maincpu"]):
            if cs["static_l1"] == "shown" and not (ts & seen):
                unseen.append(pname)
                continue
            shown.append(pname)
            for t in sorted(ts):
                if t not in first["tile"]:
                    first["tile"][t] = (len(names), t)
                    added += 1
        static.update({"rule": cs["static_l1"], "parts_included": len(shown), "parts_not_shown": len(unseen),
                       "tiles_added": added})
    order = {s: sorted(first[s], key=lambda t: (first[s][t], t)) for s in SETS}
    return Content(set_name, order, first, info, static, [x["name"] for x in info if "skipped" in x])


# ------------------------------------------------------------------------------------- ZX0
def zx0_pack(data: bytes) -> bytes:
    """ZX0 (v2) stream of data, with a content-addressed cache (atomic, parallel-safe)."""
    key = hashlib.sha1(data).hexdigest()
    p = ZX0_CACHE / key[:2] / f"{key}.zx0"
    if p.exists():
        return p.read_bytes()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, src = tempfile.mkstemp(prefix=f".{key}.", suffix=".raw", dir=p.parent)
    os.close(fd)
    dst = src + ".zx0"
    try:
        Path(src).write_bytes(data)
        r = subprocess.run([str(ZX0), "-f", src, dst], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"zx0 failed: {r.stdout}{r.stderr}")
        out = Path(dst).read_bytes()
        os.replace(dst, p)
    finally:
        for f in (src, dst):
            if os.path.exists(f):
                os.unlink(f)
    return out


def _can_fork() -> bool:
    return not mp.current_process().daemon        # pool workers may not start pools of their own


def _zx0_cached(data: bytes) -> bool:
    key = hashlib.sha1(data).hexdigest()
    return (ZX0_CACHE / key[:2] / f"{key}.zx0").exists()


def zx0_pack_many(blobs: list[bytes], jobs: int = 8) -> list[bytes]:
    todo = list({b for b in blobs if not _zx0_cached(b)})
    if jobs > 1 and len(todo) > 64 and _can_fork():
        with mp.get_context("fork").Pool(jobs) as pool:
            pool.map(zx0_pack, todo, chunksize=32)
    return [zx0_pack(b) for b in blobs]


def unzx0_68k(mem, a0: int, limit: int = 1 << 16) -> tuple[bytes, int]:
    """Bit-exact model of gfx.s gfx_unzx0, which is tools/src-ext/unzx0_68000/unzx0_68000.S with
    the Elias reader written out at its call sites, long-by-long copies of the longer matches and
    an offset high part of 1 taken for granted (anything else ends the block; the labels in the
    comments are the upstream file's): the same control flow and the register and flag semantics
    (C, X, Z) of the 68000 instructions it uses. A long-by-long copy writes up to 3 bytes past the
    match's end; a byte of the result that was never written is an error, and so is a block whose
    end is not the end marker (an offset above 128, which a tile's 128 bytes cannot need). mem: bytes-like
    indexed by address. Returns (output, address after the stream). Raises ValueError when the
    stream writes more than limit bytes or copies from before the output's start."""
    POISON = -1
    out: list[int] = []                              # the buffer from the output's start; POISON = never written
    M = 0xFFFFFFFF
    r = {"d1": 0x80, "d2": M, "x": 0, "a0": a0, "n": 0}      # moveq #-128,d1; moveq #-1,d2; n = a1 - start

    def put(i: int, v: int) -> None:
        if i >= len(out):
            out.extend([POISON] * (i + 1 - len(out)))
        out[i] = v

    def add_b() -> tuple[int, bool]:                 # add.b d1,d1: C = X = old bit 7, Z
        c = (r["d1"] >> 7) & 1
        r["d1"] = (r["d1"] << 1) & 0xFF
        r["x"] = c
        return c, r["d1"] == 0

    def ctl() -> int:                                # a control bit
        c, z = add_b()                               # .elias_loop: add.b d1,d1
        if z:                                        # bne.s .got_bit not taken: refill
            b = mem[r["a0"]]                         # move.b (a0)+,d1
            r["a0"] += 1
            c = (b >> 7) & 1                         # addx.b d1,d1
            r["d1"] = ((b << 1) | r["x"]) & 0xFF
            r["x"] = c
        return c

    def elias_loop(d0: int) -> int:
        while not ctl():                             # .got_bit: bcs.s .got_elias (rts)
            d0 = elias_bt(d0)                        # .elias_bt, then bra.s .elias_loop
        return d0

    def elias_bt(d0: int) -> int:
        add_b()                                      # add.b d1,d1 (data bit into X)
        new = ((d0 << 1) | r["x"]) & M               # addx.l d0,d0
        r["x"] = (d0 >> 31) & 1
        return new

    def copy(count_m1: int) -> None:                 # gfx.s .copy: d0.w + 1 bytes from the offset d2
        d2 = r["d2"]
        off = d2 - (1 << 32) if d2 & 0x80000000 else d2     # negative byte offset
        n = r["n"]
        if off >= 0 or -off > n:
            raise ValueError(f"match offset {off} outside the output ({n} bytes)")
        if count_m1 <= 2 or off > -4:                # cmp.w d6,d0 / bls; cmp.l d3,d2 / bgt: byte by byte
            for _ in range(count_m1 + 1):
                put(n, out[n + off])
                n += 1
        else:                                        # long by long, up to 3 bytes past the match's end
            end = n + count_m1 + 1                   # lea -3(a1,d4.w),a1 with d4 = d0 & 3
            for _ in range((count_m1 >> 2) + 1):     # lsr.w #2,d0; move.l (a2)+,(a1)+; dbf
                four = [out[n + off + k] if n + off + k < len(out) else POISON for k in range(4)]
                for k in range(4):
                    put(n + k, four[k])
                n += 4
            n = end
        r["n"] = n

    state = "literals"
    while True:
        if state == "literals":                      # .literals
            d0 = elias_loop(1)                       # bsr .get_elias (moveq #1,d0)
            for _ in range(_dbf_count(d0)):          # subq.l #1,d0; .copy_lits ... dbf
                put(r["n"], mem[r["a0"]])
                r["n"] += 1
                r["a0"] += 1
            if r["n"] > limit:
                raise ValueError("stream too long")
            c, _ = add_b()                           # add.b d1,d1; bcs.s .get_offset
            state = "offset" if c else "rep"
            continue
        if state == "rep":                           # .rep_match
            d0 = elias_loop(1)
            copy((d0 - 1) & 0xFFFF)                  # .do_copy: subq.l #1,d0
        else:                                        # .get_offset
            if not ctl():                            # gfx.s .o1: a high part other than 1 ends the block
                res = out[:r["n"]]
                if POISON in res:
                    raise ValueError("the output holds a byte that was never written")
                end = r["a0"]
                d0 = elias_loop(elias_bt(0xFFFFFFFE))    # the model reads on (gfx_unzx0 does not): it
                if (d0 + 1) & 0xFF:                      # must be the end marker (upstream: beq.s .done)
                    raise ValueError("an offset above 128: not a block gfx_unzx0 reads")
                return bytes(res), end
            d2 = 0xFFFFFF00 | mem[r["a0"]]           # moveq #-1,d2 (upstream's result for the high part 1); move.b (a0)+,d2
            r["a0"] += 1
            cbit = d2 & 1                                        # asr.l #1,d2
            d2 = ((d2 >> 1) | (d2 & 0x80000000)) & M
            r["d2"], r["x"] = d2, cbit
            d0 = 1                                               # moveq #1,d0
            if not cbit:                                         # bcs.s .do_copy_offs
                d0 = elias_loop(elias_bt(d0))                    # bsr.s .elias_bt
            copy(d0 & 0xFFFF)                                    # .do_copy_offs (no subq)
        if r["n"] > limit:
            raise ValueError("stream too long")
        c, _ = add_b()                               # add.b d1,d1; bcc.s .literals
        state = "offset" if c else "literals"


def _dbf_count(d0: int) -> int:
    """subq.l #1,d0 then a dbf d0 loop: iterations."""
    d0 = (d0 - 1) & 0xFFFFFFFF
    return (d0 & 0xFFFF) + 1


# ------------------------------------------------------------------------------------- the store
@dataclass
class Store:
    name: str
    set_id: int
    regions: dict[str, tuple[int, bytes]]      # region -> (address, bytes from the region start)
    dir_end: int
    nblocks: dict[str, int]
    tile_block: dict[str, dict[int, int]]      # set -> tile -> block index
    block_addr: dict[str, list[int]]           # set -> block index -> address
    block_size: dict[str, list[int]]
    load_order: list[tuple[str, int]]          # (set, block index) in placement order
    report: dict = field(default_factory=dict)
    file_check: dict = field(default_factory=dict)   # load_store: region file / directory -> "ok" or why not

    def memory(self) -> "Mem":
        return Mem({a: b for a, b in self.regions.values()})


def store_problems(st: Store) -> list[str]:
    """What load_store found inconsistent in a store directory (empty for a store built in memory)."""
    return [f"{k}: {v}" for k, v in st.file_check.items() if v != "ok"]


class Mem:
    """Sparse byte view of chip RAM built from region images (or a whole chip dump)."""

    def __init__(self, parts: dict[int, bytes]):
        self.parts = sorted(parts.items())

    @classmethod
    def dump(cls, data: bytes) -> "Mem":
        return cls({0: data})

    def __getitem__(self, a: int) -> int:
        for base, b in self.parts:
            if base <= a < base + len(b):
                return b[a - base]
        raise IndexError(f"address ${a:06X} is not in the store image")

    def w(self, a: int) -> int:
        return (self[a] << 8) | self[a + 1]

    def l(self, a: int) -> int:
        return (self.w(a) << 16) | self.w(a + 2)


def pack_pages(pages: dict) -> tuple[list[int], dict]:
    """Lay pages (64-word lists, ABSENT = $FFFF) into one word array, each page overlapping the
    end of the array by as many words as both have absent there (greedy: next the page whose
    leading absent run best matches the current trailing run). Returns (array, page -> offset)."""
    def lead(w):
        n = 0
        while n < len(w) and w[n] == ABSENT:
            n += 1
        return n

    def trail(w):
        n = 0
        while n < len(w) and w[-1 - n] == ABSENT:
            n += 1
        return n

    info = {k: (lead(w), trail(w)) for k, w in pages.items()}
    todo = sorted(pages, key=lambda k: (-info[k][1], k))
    area: list[int] = []
    off: dict = {}
    tail = 0
    while todo:
        best = max(todo, key=lambda k: (min(tail, info[k][0]), info[k][1]))
        ov = min(tail, info[best][0])
        o = len(area) - ov
        w = pages[best]
        for j in range(64):
            if o + j < len(area):
                assert area[o + j] == ABSENT and w[j] == ABSENT
            else:
                area.append(w[j])
        off[best] = o
        tail = trail(area)
        todo.remove(best)
    for k, w in pages.items():                  # every page reads back exactly
        assert area[off[k]:off[k] + 64] == w
    return area, off


def build_store(c: Content, tiles: dict, jobs: int = 8, fill: tuple = FILL, reserve: dict | None = None) -> Store:
    """Blocks, directory and blank flags of a content set, laid out in the map's store regions.
    reserve: region -> bytes kept free at the region's end (m2.py puts test-build replay tables
    there)."""
    reserve = reserve or {}
    rs = {r.name: r for r in m2map.REGIONS + m2map.SUBREGIONS}
    # unique tiles per set -> blocks; a block is shared by identical tiles of the same set
    blocks: dict[str, list[bytes]] = {s: [] for s in SETS}
    bkey: dict[str, dict[bytes, int]] = {s: {} for s in SETS}
    tile_block: dict[str, dict[int, int]] = {s: {} for s in SETS}
    bfirst: dict[str, list[tuple]] = {s: [] for s in SETS}
    for s in SETS:
        for t in c.order[s]:
            raw = block_bytes(tiles[s][t])
            if raw not in bkey[s]:
                bkey[s][raw] = len(blocks[s])
                blocks[s].append(raw)
                bfirst[s].append(c.first[s][t])
            tile_block[s][t] = bkey[s][raw]
    if any(len(blocks[s]) >= ABSENT for s in SETS):
        raise ValueError("more than 65,534 blocks in one set")
    flat = [(s, i) for s in SETS for i in range(len(blocks[s]))]
    packed_list = zx0_pack_many([blocks[s][i] for s, i in flat], jobs)
    packed = {s: [b""] * len(blocks[s]) for s in SETS}
    for (s, i), z in zip(flat, packed_list):
        packed[s][i] = z
    # directory layout in S1
    s1 = rs["S1"]
    base = MAP["STORE_DIR"]
    if base != s1.start:
        raise ValueError("MAP_STORE_DIR is not the start of S1")
    pages = {s: sorted({t >> 6 for t in tile_block[s]}) for s in SETS}
    a = base + SD_EXT
    ptab = {}
    for s in SETS:
        ptab[s] = a
        a += 4 * NPAGES[s]
    btab = {}
    for s in SETS:
        btab[s] = a
        a += 4 * len(blocks[s])
    # pages, packed: a page may start inside the previous one where the previous page's trailing
    # absent entries and its own leading absent entries coincide (a reader only follows the page
    # pointer, so overlapping pages are invisible to it)
    page_words = {(s, p): [tile_block[s].get(t, ABSENT) for t in range(64 * p, 64 * p + 64)]
                  for s in SETS for p in pages[s]}
    area, page_off = pack_pages(page_words)
    area_addr = a
    page_addr = {s: {p: area_addr + 2 * page_off[(s, p)] for p in pages[s]} for s in SETS}
    a += 2 * len(area)
    dir_end = (a + 1) & ~1
    if dir_end > s1.end - reserve.get("S1", 0):
        raise ValueError(f"store {c.name}: the directory ({dir_end - base} bytes) does not fit region S1")
    # block placement: first-use order over both sets, regions in fill order
    order = sorted(flat, key=lambda si: (bfirst[si[0]][si[1]], si[0], si[1]))
    cursors = {}
    for rn in fill:
        r = rs[rn]
        cursors[rn] = [dir_end if rn == "S1" else r.start, r.end - reserve.get(rn, 0)]
    block_addr = {s: [0] * len(blocks[s]) for s in SETS}
    fi = 0
    for s, i in order:
        z = packed[s][i]
        size = (len(z) + 1) & ~1
        while fi < len(fill) and cursors[fill[fi]][0] + size > cursors[fill[fi]][1]:
            fi += 1
        if fi >= len(fill):
            need = sum((len(packed[q][j]) + 1) & ~1 for q, j in order)
            cap = sum(cursors[rn][1] - (dir_end if rn == "S1" else rs[rn].start) for rn in fill)
            raise ValueError(f"store {c.name} does not fit: {need} bytes of blocks after a directory of "
                             f"{dir_end - base} bytes; regions {', '.join(fill)} hold {cap} bytes of blocks"
                             + (f" (reserved: {reserve})" if reserve else ""))
        block_addr[s][i] = cursors[fill[fi]][0]
        cursors[fill[fi]][0] += size
    # region images
    img = {rn: bytearray(cursors[rn][0] - rs[rn].start) for rn in fill}
    img.setdefault("S1", bytearray(dir_end - base))
    if len(img["S1"]) < dir_end - base:
        img["S1"].extend(bytes(dir_end - base - len(img["S1"])))

    def put(addr: int, data: bytes):
        for rn, b in img.items():
            r0 = rs[rn].start
            if r0 <= addr and addr + len(data) <= r0 + len(b):
                b[addr - r0:addr - r0 + len(data)] = data
                return
        raise ValueError(f"write at ${addr:06X} outside the store regions")

    for s, i in order:
        put(block_addr[s][i], packed[s][i])
    tiles_crc = zlib.crc32(json.dumps({s: sorted(tile_block[s]) for s in SETS}).encode())
    set_id = zlib.crc32(c.name.encode(), tiles_crc) & 0xFFFFFFFF
    nbytes = sum((len(packed[s][i]) + 1) & ~1 for s, i in flat)
    hdr = bytearray(SD_EXT)
    struct.pack_into(">4sHH", hdr, 0, SD_MAGIC, SD_VERSION, SDF_NONE)
    struct.pack_into(">IIIII", hdr, 8, ptab["spr"], btab["spr"], ptab["tile"], btab["tile"], MAP["BLANK"])
    struct.pack_into(">HH", hdr, 28, NPAGES["spr"], NPAGES["tile"])
    struct.pack_into(">HHIII", hdr, 32, len(blocks["spr"]), len(blocks["tile"]), set_id, nbytes, dir_end)
    hdr[SD_NAME:SD_NAME + SD_NAME_LEN] = c.name.encode()[:SD_NAME_LEN].ljust(SD_NAME_LEN, b"\0")
    put(base, bytes(hdr))
    for s in SETS:
        pt = bytearray(4 * NPAGES[s])
        for p, pa in page_addr[s].items():
            struct.pack_into(">I", pt, 4 * p, pa)
        put(ptab[s], bytes(pt))
        put(btab[s], struct.pack(f">{len(blocks[s])}I", *block_addr[s]))
    if area:
        put(area_addr, struct.pack(f">{len(area)}H", *area))
    regions = {rn: (rs[rn].start, bytes(b)) for rn, b in img.items() if len(b)}
    regions["BLANK"] = (MAP["BLANK"], blank_bits(tiles["spr"]))
    if len(regions["BLANK"][1]) > rs["BLANK"].size:
        raise ValueError("blank flags do not fit MAP_BLANK")
    st = Store(c.name, set_id, regions, dir_end, {s: len(blocks[s]) for s in SETS}, tile_block, block_addr,
               {s: [len(z) for z in packed[s]] for s in SETS}, order)
    used = {rn: cursors[rn][0] - rs[rn].start for rn in fill}
    st.report = {
        "set": c.name, "set_id": f"${set_id:08X}", "format": f"MST1 v{SD_VERSION}",
        "tiles": {s: len(tile_block[s]) for s in SETS}, "blocks": st.nblocks,
        "duplicate_tiles_merged": {s: len(tile_block[s]) - len(blocks[s]) for s in SETS},
        "pages_present": {s: len(pages[s]) for s in SETS},
        "bytes": {
            "directory": dir_end - base,
            "header": SD_EXT, "page_tables": sum(4 * NPAGES[s] for s in SETS),
            "pages": 2 * len(area), "pages_unpacked": sum(2 * PAGE_TILES * len(pages[s]) for s in SETS),
            "block_tables": sum(4 * len(blocks[s]) for s in SETS),
            "blocks": nbytes, "blocks_spr": sum((n + 1) & ~1 for n in st.block_size["spr"]),
            "blocks_tile": sum((n + 1) & ~1 for n in st.block_size["tile"]),
            "raw_tiles": TILE_BYTES * sum(st.nblocks.values()),
            "blank_flags": BLANK_BYTES,
        },
        "ratio_blocks_vs_raw": round(nbytes / max(1, TILE_BYTES * sum(st.nblocks.values())), 4),
        "regions": {rn: {"start": f"${rs[rn].start:06X}", "used": used[rn], "size": rs[rn].size,
                         "free": rs[rn].size - used[rn]} for rn in fill},
        "regions_used_bytes": sum(used.values()),
        "fill_order": list(fill), "reserved": reserve,
        "sources": c.sources, "static": c.static,
    }
    return st


# ------------------------------------------------------------------------------------- reader
class Reader:
    """Looks a tile up in a store's RAM image exactly as gfx_decode does."""

    def __init__(self, mem: Mem, base: int = MAP["STORE_DIR"]):
        self.m = mem
        self.base = base
        if bytes(mem[base + i] for i in range(4)) != SD_MAGIC:
            raise ValueError(f"no store directory at ${base:06X} (magic)")
        self.version = mem.w(base + SD_VERSION_O)
        if self.version != SD_VERSION:
            raise ValueError(f"store directory version {self.version}, this reader knows {SD_VERSION}")
        self.ptab = {"spr": mem.l(base + SD_SPR_PAGES), "tile": mem.l(base + SD_TILE_PAGES)}
        self.btab = {"spr": mem.l(base + SD_SPR_BLOCKS), "tile": mem.l(base + SD_TILE_BLOCKS)}
        self.npages = {"spr": mem.w(base + SD_SPR_NPAGES), "tile": mem.w(base + SD_TILE_NPAGES)}
        self.nblocks = {"spr": mem.w(base + SD_SPR_NBLOCKS), "tile": mem.w(base + SD_TILE_NBLOCKS)}
        self.blank = mem.l(base + SD_BLANK)
        self.set_id = mem.l(base + SD_SETID)

    def lookup(self, s: str, t: int) -> tuple[str, int]:
        """('ok', block address) or (reason, 0)."""
        p = t >> 6
        if p >= self.npages[s]:
            return "beyond the page table", 0
        pa = self.m.l(self.ptab[s] + 4 * p)
        if pa == 0:
            return "page absent", 0
        idx = self.m.w(pa + 2 * (t & 63))
        if idx == ABSENT:
            return "tile absent", 0
        if idx >= self.nblocks[s]:
            return f"block index {idx} beyond the block table", 0
        ba = self.m.l(self.btab[s] + 4 * idx)
        if ba == 0:
            return "block not loaded", 0
        if ba & 1:
            return "odd block address", 0
        return "ok", ba

    def decode(self, s: str, t: int) -> tuple[str, bytes | None]:
        why, ba = self.lookup(s, t)
        if why != "ok":
            return why, None
        try:
            out, _ = unzx0_68k(self.m, ba, limit=TILE_BYTES)
        except (ValueError, IndexError) as e:
            return f"bad stream: {e}", None
        if len(out) != TILE_BYTES:
            return f"stream decodes to {len(out)} bytes", None
        return "ok", out

    def is_blank(self, t: int) -> bool:
        return bool(self.m[self.blank + (t >> 3)] >> (t & 7) & 1)


def check_tiles(rd: Reader, tiles: dict, want: dict[str, list[int]], label: str = "") -> dict:
    """Decode every wanted tile through the RAM image and compare with the ROM tile."""
    res = {}
    for s in SETS:
        bad = []
        for t in want.get(s, []):
            why, out = rd.decode(s, t)
            if why == "ok" and out != block_bytes(tiles[s][t]):
                why = "decodes to a different tile"
            if why != "ok":
                bad.append((t, why))
        res[s] = {"checked": len(want.get(s, [])), "bad": len(bad),
                  "examples": [f"{t}: {w}" for t, w in bad[:8]]}
    return res


def check_store(st: Store, tiles: dict) -> dict:
    """Self-consistency of a built store: every tile of the set decodes to its ROM tile through the
    RAM image, the blank flags match the ROM, and every block stream also decodes with dzx0."""
    rd = Reader(st.memory())
    res = check_tiles(rd, tiles, {s: sorted(st.tile_block[s]) for s in SETS})
    bb = blank_bits(tiles["spr"])
    res["blank_flags"] = "ok" if st.regions["BLANK"][1] == bb else "MISMATCH"
    res["blank_tiles"] = int(sum(bin(b).count("1") for b in bb))
    # blocks: no overlap, inside the store regions, even addresses
    spans = sorted((st.block_addr[s][i], st.block_addr[s][i] + st.block_size[s][i]) for s, i in st.load_order)
    res["block_overlaps"] = sum(1 for (a0, a1), (b0, b1) in zip(spans, spans[1:]) if b0 < a1)
    res["blocks_below_directory"] = sum(1 for a0, _ in spans if MAP["S1"] <= a0 < st.dir_end)
    return res


def dzx0_check(st: Store, sample: int = 0) -> dict:
    """Cross-check: every block (or a sample) decodes with the reference C decoder too."""
    flat = st.load_order if not sample else st.load_order[::max(1, len(st.load_order) // sample)]
    mem = st.memory()
    bad = 0
    with tempfile.TemporaryDirectory(prefix="dzx0.") as d:
        for s, i in flat:
            a, n = st.block_addr[s][i], st.block_size[s][i]
            src = Path(d) / "b.zx0"
            src.write_bytes(bytes(mem[a + k] for k in range(n)))
            r = subprocess.run([str(DZX0), "-f", str(src), str(Path(d) / "b.raw")], capture_output=True)
            got = (Path(d) / "b.raw").read_bytes() if r.returncode == 0 else b""
            ref, _ = unzx0_68k(mem, a, TILE_BYTES)
            bad += got != ref
    return {"blocks": len(flat), "dzx0_differs_from_68k_model": bad}


# ------------------------------------------------------------------------------------- build
def store_dir(name: str) -> Path:
    return OUT / name


def write_store(st: Store, out_dir: Path) -> dict:
    """Region images, the load plan and the report (atomic writes)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for rn, (addr, data) in st.regions.items():
        p = out_dir / f"{rn.lower()}.bin"
        atomic_bytes(p, data)
        files[rn] = {"path": rel(p), "dest": addr, "dest_hex": f"${addr:06X}", "bytes": len(data),
                     "sha1": hashlib.sha1(data).hexdigest()}
    # load plan for an interrupt-driven loader (M6): blocks in placement order, track chunks
    plan, cur, acc, done = [], [], 0, []
    for s, i in st.load_order:
        n = (st.block_size[s][i] + 1) & ~1
        if acc + n > TRACK and cur:
            plan.append({"bytes": acc, "blocks": done})
            cur, acc, done = [], 0, []
        cur.append((s, i))
        acc += n
        done.append([s, i, st.block_addr[s][i]])
    if cur:
        plan.append({"bytes": acc, "blocks": done})
    atomic_json(out_dir / "loadplan.json", {"set": st.name, "set_id": f"${st.set_id:08X}", "chunk_bytes": TRACK,
                                            "chunks": plan})
    tb = {s: {str(t): b for t, b in sorted(st.tile_block[s].items())} for s in SETS}
    atomic_json(out_dir / "tiles.json", {"set": st.name, "tile_block": tb,
                                         "block_addr": st.block_addr, "block_size": st.block_size})
    rep = dict(st.report, files=files, load_plan_chunks=len(plan))
    atomic_json(out_dir / "store.json", rep)
    return rep


def build(set_name: str = "m2", out_dir: Path | None = None, roms_src: str | None = None, jobs: int = 8,
          check: bool = True, reserve: dict | None = None, content_override: Content | None = None,
          allow_missing: bool = False) -> tuple[Store, dict]:
    """Build a content set's store into out_dir (default build/m2/stores/SET). A listed source whose
    capture is missing would silently shrink the set (and change its id), so the build refuses it
    (ValueError) unless allow_missing; the report then lists the missing sources."""
    t0 = time.time()
    tiles = rom_tiles(roms_src)
    c = content_override or content(set_name, jobs=jobs, tiles=tiles)
    if c.missing and not allow_missing:
        raise ValueError(f"content set {c.name}: {len(c.missing)} source capture(s) missing, the store would lack "
                         f"their tiles: " + "; ".join(f"{n} ({SOURCES[n].capture}; made by: {SOURCES[n].made})"
                                                      for n in c.missing)
                         + ". Make them, or build with stores.py build --allow-missing-sources and pass the "
                           "directory to m2.py --store DIR")
    cs = CONTENT_SETS.get(c.name, {})       # a set's own fill order and reserve (m2p)
    st = build_store(c, tiles, jobs, fill=cs.get("fill", FILL), reserve={**cs.get("reserve", {}), **(reserve or {})})
    if c.missing:
        st.report["missing_sources"] = c.missing
    if check:
        st.report["check"] = check_store(st, tiles)
    od = out_dir or store_dir(c.name)
    rep = write_store(st, od)
    rep["seconds"] = round(time.time() - t0, 1)
    atomic_json(od / "store.json", rep)
    return st, rep


def scenario_content(sc_path: Path, capture: bool = False, tiles: dict | None = None) -> Content:
    """A per-scenario content set (test builds, m2-design 6.3): the tiles of the scenario's own MAME
    capture, plus the static screens and level maps it shows."""
    tiles = tiles or rom_tiles()
    src = scenario_source(sc_path, capture)
    if src is None:
        raise ValueError(f"no capture of scenario {sc_path}; run stores.py verify --capture --scenario {sc_path}")
    name = json.loads(Path(sc_path).read_text())["name"]
    SOURCES[src.name] = src
    CONTENT_SETS[f"sc_{name}"] = {"description": f"scenario {name}'s own tile use", "sources": [src.name],
                                  "static_l1": "shown"}
    return content(f"sc_{name}", jobs=1, tiles=tiles)


def load_store(out_dir: Path) -> Store:
    """Re-read a store directory written by write_store: the region images out_dir/<region>.bin
    (s1.bin, s2.bin, s3.bin, blank.bin), tiles.json and loadplan.json. Every file is read from
    out_dir itself, never from the paths store.json recorded at build time, so a copied or moved
    store directory is read as it is. st.file_check compares each region file with the size and
    SHA1 that store.json recorded, and the directory header in S1 with store.json's set name and
    id; store_problems(st) lists the disagreements (verify and dump then FAIL; m2.py refuses the
    directory). Raises ValueError when a file is missing or unreadable."""
    out_dir = Path(out_dir)
    try:
        rep = json.loads((out_dir / "store.json").read_text())
        tj = json.loads((out_dir / "tiles.json").read_text())
        plan = json.loads((out_dir / "loadplan.json").read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"store directory {out_dir}: {e}") from None
    regions, files, fc = {}, {}, {}
    for rn, f in rep["files"].items():
        p = out_dir / f"{rn.lower()}.bin"
        try:
            data = p.read_bytes()
        except OSError as e:
            raise ValueError(f"store directory {out_dir}: region {rn}: {e}") from None
        regions[rn] = (int(f["dest"]), data)
        h = hashlib.sha1(data).hexdigest()
        fc[rn] = "ok" if (len(data) == f["bytes"] and h == f["sha1"]) else (
            f"{p.name} has {len(data)} bytes, SHA1 {h[:12]}; store.json recorded {f['bytes']} bytes, "
            f"SHA1 {f['sha1'][:12]}")
        files[rn] = dict(f, path=rel(p))
    rep = dict(rep, files=files, loaded_from=rel(out_dir))
    tb = {s: {int(t): b for t, b in tj["tile_block"][s].items()} for s in SETS}
    order = []
    for ch in plan["chunks"]:
        order += [(s, i) for s, i, _ in ch["blocks"]]
    st = Store(rep["set"], int(rep["set_id"][1:], 16), regions, 0, {s: len(tj["block_addr"][s]) for s in SETS},
               tb, tj["block_addr"], tj["block_size"], order, rep, fc)
    try:
        m = Reader(st.memory()).m
        base = MAP["STORE_DIR"]
        sid = m.l(base + SD_SETID)
        name = bytes(m[base + SD_NAME + k] for k in range(SD_NAME_LEN)).rstrip(b"\0").decode("ascii", "replace")
        st.dir_end = m.l(base + SD_DIREND)
        want = st.name.encode()[:SD_NAME_LEN].decode("ascii", "replace")
        fc["directory"] = "ok" if (sid == st.set_id and name == want) else (
            f"the header in S1 names set {name} ${sid:08X}; store.json names {st.name} ${st.set_id:08X}")
    except (ValueError, IndexError) as e:
        fc["directory"] = f"no readable directory header at ${MAP['STORE_DIR']:06X}: {e}"
    return st


# ------------------------------------------------------------------------------------- verify
def scenario_source(sc_path: Path, capture: bool = False) -> Source | None:
    """The MAME capture of a scenario: the step-1 capture (m1cap) if it exists, else the one under
    build/m2/cache/scenarios/<name>/ (made with --capture)."""
    import m1_scenario
    sc = m1_scenario.load(Path(sc_path))
    name = sc["name"]
    # "store_frames": [[first, end], ...] in the scenario (a load that starts from a state at a vbl, m11s2): only these
    # capture frames make the store (end exclusive). Absent = every frame: no window, the same scan key and store.
    win = tuple((int(a), int(b)) for a, b in sc.get("store_frames", ()))
    for cand in (ROOT / f"build/m2s1/data/m1cap/{name}/capture.vfr.gz", CACHE / f"scenarios/{name}/capture.vfr.gz"):
        if cand.exists() and _capture_complete(cand, sc):
            return Source(f"scenario:{name}", rel(cand), "all", frames=win)
    if capture:
        cap = capture_scenario(Path(sc_path))
        return Source(f"scenario:{name}", rel(cap), "all", frames=win)
    return None


def _scenario_key(sc: dict) -> str:
    """What a capture depends on: the compiled inputs (with the DIPs) and the end."""
    import m1_scenario
    return hashlib.sha1((m1_scenario.compile_text(sc) + f"|{sc.get('end')}|{sc.get('dips')}").encode()).hexdigest()


# _scenario_key of the M1 scenarios as committed with M1, from which step 1 made its m1cap captures
# (build/m2s1/data/m1cap/<name>/; they have no capture.done of their own).
M1CAP_KEYS = {
    "m1_attract": "2a9ae6cd42762958209df3dd2552935174af6b4f",
    "m1_demo": "1ee8efee5d058687abb07c61f5ef7b6fe1893a0d",
    "m1_stage1": "55064c0a87229fbdacc7aeaf19c296295bff2cf3",
}


def _capture_complete(cap: Path, sc: dict) -> bool:
    """A capture made by capture_scenario for the scenario as it is now (its key in capture.done),
    or a step-1 capture (m1cap; those ran to completion) while the scenario still compiles to the
    inputs step 1 captured (M1CAP_KEYS). An edited scenario is therefore captured again
    (--capture) instead of being checked against a stale capture."""
    done = cap.parent / "capture.done"
    if done.exists():
        return done.read_text().split()[0] == _scenario_key(sc)
    return "m1cap" in str(cap) and M1CAP_KEYS.get(sc["name"]) == _scenario_key(sc)


def capture_scenario(sc_path: Path) -> Path:
    """Headless MAME capture of a scenario's scripted inputs (video_capture.lua), as step 1's
    m1cap: m1_scenario.lua (inputs) chained with video_capture.lua; SDL dummy drivers."""
    import fcntl
    import m1_scenario
    sc = m1_scenario.load(sc_path)
    out = CACHE / "scenarios" / sc["name"]
    out.mkdir(parents=True, exist_ok=True)
    # One capture of a scenario at a time: m2accept runs builds side by side that capture the same scenario into the
    # same cache (build_all and build_play); without the lock the second MAME rewrites capture.vfr.gz while the first
    # one's reader scans it ('bad record magic'). The one that waited takes the capture the other one finished.
    with open(out / "capture.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        cap = out / "capture.vfr.gz"
        if cap.exists() and _capture_complete(cap, sc):
            return cap
        return _capture_scenario_locked(sc, out)


def _capture_scenario_locked(sc: dict, out: Path) -> Path:
    import m1_scenario
    (out / "capture.done").unlink(missing_ok=True)
    (out / "inputs.txt").write_text(m1_scenario.compile_text(sc))
    env = dict(os.environ, M1_INPUTS=str(out / "inputs.txt"), M1_DUMP_AT="", M1_SNAP="0", CPU_SNAP="0",
               CPU_BOT="0", VIDEO_SNAP_EVERY="0")
    secs = int(sc.get("end", 4400) / 50 + 30)
    cmd = [sys.executable, str(ROOT / "tools/mame/run.py"), "--pre-lua", str(ROOT / "tools/mame/lua/m1_scenario.lua"),
           "--lua", str(ROOT / "tools/mame/lua/video_capture.lua"), "--frames", "0", "--seconds", str(secs),
           "--out", str(out)]
    print(f"stores.py: capturing scenario {sc['name']} with headless MAME ({secs} s emulated)", file=sys.stderr)
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    (out / "mame.log").write_text(r.stdout + r.stderr)
    cap = out / "capture.vfr.gz"
    if r.returncode or not cap.exists():
        raise RuntimeError(f"MAME capture of {sc['name']} failed (rc {r.returncode}); see {out / 'mame.log'}")
    (out / "capture.done").write_text(f"{_scenario_key(sc)} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    return cap


def scenario_files() -> list[Path]:
    return sorted((ROOT / "tools" / "scenarios").glob("*.json"))


def verify(st: Store, tiles: dict, scenarios: list[Path], capture: bool = False, loo: bool = True,
           jobs: int = 6, mem: Mem | None = None) -> dict:
    """Every scenario's tile use against the store (decoded through the RAM image)."""
    rd = Reader(mem or st.memory())
    spr_npix = (tiles["spr"].reshape(N_SPR, -1) != 0).sum(1)
    out = {"set": st.name, "set_id": f"${st.set_id:08X}", "scenarios": {}}
    for scp in scenarios:
        sc = json.loads(Path(scp).read_text())
        src = scenario_source(scp, capture)
        if src is None:
            out["scenarios"][sc["name"]] = {"status": "NO CAPTURE",
                                            "hint": "stores.py verify --capture runs a headless MAME capture"}
            continue
        u = usage(src, spr_npix)
        want = {"spr": np.nonzero(u["first_spr"] >= 0)[0].tolist(), "tile": np.nonzero(u["first_tile"] >= 0)[0].tolist()}
        r = check_tiles(rd, tiles, want)
        ok = all(r[s]["bad"] == 0 for s in SETS)
        ent = {"status": "PASS" if ok else "FAIL", "capture": src.capture, "frames": u["frames"], **r}
        if loo and st.name not in CONTENT_SETS:
            ent["without_own_capture"] = f"set {st.name} is not a listed content set"
        elif loo:
            # leave-one-out: the same set without this scenario's own capture among its sources
            own = [n for n in CONTENT_SETS[st.name]["sources"] if SOURCES[n].capture == src.capture]
            if own:
                c2 = content(st.name, exclude=tuple(own), jobs=jobs, tiles=tiles)
                cov = {s: sum(1 for t in want[s] if t in c2.first[s]) for s in SETS}
                ent["without_own_capture"] = {s: f"{cov[s]} of {len(want[s])}" for s in SETS}
            else:
                ent["without_own_capture"] = "its capture is not a source of the set"
        out["scenarios"][sc["name"]] = ent
    st_ = [v.get("status") for v in out["scenarios"].values()]
    probs = store_problems(st)
    if st.file_check:                   # a store read from a directory: what its files are
        out["store_files"] = st.file_check
    out["status"] = "FAIL" if "FAIL" in st_ or probs else "INCOMPLETE" if "NO CAPTURE" in st_ else "PASS"
    if probs:
        out["note"] = "the store directory's files disagree with its store.json: " + "; ".join(probs)
    elif out["status"] == "INCOMPLETE":
        out["note"] = "scenarios without a MAME capture were not checked; --capture makes the captures (headless MAME)"
    return out


def check_dump(st: Store, tiles: dict, dump: bytes) -> dict:
    """A chip-RAM dump (e.g. emu.py / m1run.py chip_v*.bin) holds the store byte for byte, and every
    tile of the set decodes through it."""
    res = {}
    for rn, (addr, data) in st.regions.items():
        got = dump[addr:addr + len(data)]
        res[rn] = "ok" if got == data else f"{sum(1 for a, b in zip(got, data) if a != b)} bytes differ"
    rd = Reader(Mem.dump(dump))
    res["decode"] = check_tiles(rd, tiles, {s: sorted(st.tile_block[s]) for s in SETS})
    probs = store_problems(st)
    res["status"] = "PASS" if not probs and all(v == "ok" for k, v in res.items() if k != "decode") and all(
        res["decode"][s]["bad"] == 0 for s in SETS) else "FAIL"
    if st.file_check:
        res["store_files"] = st.file_check
    return res


# ------------------------------------------------------------------------------------- selftest
def selftest(tiles: dict | None = None) -> int:
    """Planted faults in a small store must be caught by the reader and the checks."""
    tiles = tiles or rom_tiles()
    rng = np.random.default_rng(7)
    spr_ok = np.nonzero((tiles["spr"].reshape(N_SPR, -1) != 0).any(1))[0]
    spr = sorted(rng.choice(spr_ok, 300, replace=False).tolist())
    til = sorted(rng.choice(N_TILE, 200, replace=False).tolist())
    first = {"spr": {t: (0, k) for k, t in enumerate(spr)}, "tile": {t: (0, k) for k, t in enumerate(til)}}
    c = Content("selftest", {"spr": spr, "tile": til}, first, [], {})
    st = build_store(c, tiles)
    want = {"spr": spr, "tile": til}
    base = st.memory()
    ok = 0
    bad = 0

    def run(name, mem, expect_fail, want_=want):
        nonlocal ok, bad
        try:
            r = check_tiles(Reader(mem), tiles, want_)
            failed = any(r[s]["bad"] for s in SETS)
            why = "; ".join(e for s in SETS for e in r[s]["examples"][:1])
        except (ValueError, IndexError) as e:
            failed, why = True, str(e)
        good = failed == expect_fail
        ok += good
        bad += not good
        print(f"{'PASS' if good else 'FAIL'} {name}: {'caught' if failed else 'clean'}" + (f" ({why})" if why else ""))

    def patched(addr: int, data: bytes) -> Mem:
        parts = {}
        for a, b in base.parts:
            b = bytearray(b)
            if a <= addr < a + len(b):
                b[addr - a:addr - a + len(data)] = data
            parts[a] = bytes(b)
        return Mem(parts)

    rd = Reader(base)
    run("clean store", base, False)
    # 1. a tile the scenario uses but the set lacks
    missing = next(t for t in spr_ok.tolist() if t not in st.tile_block["spr"])
    run("tile missing from the set", base, True, {"spr": spr + [missing], "tile": til})
    # 2. wrong block address in the block table
    s0 = spr[5]
    idx = st.tile_block["spr"][s0]
    run("block table entry points at the next block", patched(rd.btab["spr"] + 4 * idx,
        struct.pack(">I", st.block_addr["spr"][(idx + 1) % st.nblocks["spr"]])), True)
    # 3. block not loaded (0)
    run("block table entry 0 (not loaded)", patched(rd.btab["spr"] + 4 * idx, bytes(4)), True)
    # 4. corrupt byte inside a block
    run("one byte of a block flipped", patched(st.block_addr["tile"][3] + 1,
        bytes([base[st.block_addr["tile"][3] + 1] ^ 0x5A])), True)
    # 5. page table entry cleared
    run("page table entry cleared", patched(rd.ptab["tile"] + 4 * (til[0] >> 6), bytes(4)), True)
    # 6. page entry pointing at a duplicate block of another tile
    pa = base.l(rd.ptab["spr"] + 4 * (s0 >> 6))
    other = st.tile_block["spr"][spr[100]]
    run("page entry holds another tile's block index", patched(pa + 2 * (s0 & 63), struct.pack(">H", other)), True)
    # 7. wrong magic
    run("directory magic wrong", patched(MAP["STORE_DIR"], b"XXXX"), True)
    # 8. the ZX0 model against dzx0 on every block of the small store
    dz = dzx0_check(st)
    good = dz["dzx0_differs_from_68k_model"] == 0
    ok += good
    bad += not good
    print(f"{'PASS' if good else 'FAIL'} 68k ZX0 model agrees with dzx0 on {dz['blocks']} blocks")
    # 8b. the block form and the model of gfx_decode's row conversion, against the bitplanes
    good = True
    for k in range(64):                               # every bit of a row on its own
        pens = np.zeros((16, 16), dtype=np.uint8)
        pens[k % 16, k // 4] = 1 << (k % 4)
        good &= all(te_from_block(block_bytes(pens), f) == te_bytes(pens, f) for f in range(4))
    for t in rng.choice(spr_ok, 200, replace=False).tolist() + til:
        pens = tiles["spr" if t in st.tile_block["spr"] or t >= N_TILE else "tile"][t]
        blk = block_bytes(pens)
        good &= all(te_from_block(blk, f) == te_bytes(pens, f) for f in range(4))
        pl = np.frombuffer(te_bytes(pens), ">u2").reshape(16, 5).astype(np.int64)
        good &= blk == b"".join(row_to_block(int(a << 16 | b), int(c << 16 | d)) for a, b, c, d, _ in pl.tolist())
    ok += good
    bad += not good
    print(f"{'PASS' if good else 'FAIL'} block form: rows undo the conversion, the model of gfx_pass gives the bitplanes (4 flips)")
    # 9. blank flags against the ROM
    bb = st.regions["BLANK"][1]
    probe = [t for t in range(N_SPR) if bool(bb[t >> 3] >> (t & 7) & 1) != (not (tiles["spr"][t] != 0).any())]
    good = not probe
    ok += good
    bad += not good
    print(f"{'PASS' if good else 'FAIL'} blank flags match the ROM tiles ({sum(bin(b).count('1') for b in bb)} blank)")
    print("SELFTEST " + ("PASS" if not bad else "FAIL"))
    return 1 if bad else 0


# ------------------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build a content set's store")
    b.add_argument("--set", default="m2", choices=sorted(CONTENT_SETS))
    b.add_argument("--out", type=Path)
    b.add_argument("--roms", default=os.environ.get("MUG_ROMS"))
    b.add_argument("--jobs", type=int, default=8)
    b.add_argument("--dzx0", action="store_true", help="also decode every block with tools/bin/dzx0")
    b.add_argument("--allow-missing-sources", action="store_true",
                   help="build even when a source capture is missing (the set is then smaller; the report lists them)")
    v = sub.add_parser("verify", help="check every scenario's tile use against the store")
    v.add_argument("--set", default="m2", choices=sorted(CONTENT_SETS))
    v.add_argument("--store", type=Path, help="store directory (default build/m2/stores/SET; built if missing)")
    v.add_argument("--scenario", action="append", default=[], help="scenario JSON (default: tools/scenarios/*.json)")
    v.add_argument("--capture", action="store_true", help="capture scenarios that have no capture yet (headless MAME)")
    v.add_argument("--no-loo", action="store_true", help="skip the leave-one-out coverage")
    v.add_argument("--json", type=Path)
    u = sub.add_parser("usage", help="scan the sources of a set and print their counts")
    u.add_argument("--set", default="m2", choices=sorted(CONTENT_SETS))
    u.add_argument("--jobs", type=int, default=6)
    d = sub.add_parser("dump", help="check a chip-RAM dump against a built store")
    d.add_argument("dump", type=Path)
    d.add_argument("--store", type=Path)
    d.add_argument("--set", default="m2")
    sub.add_parser("selftest", help="planted faults in a small store")
    ss = sub.add_parser("sets", help="list the content sets and their sources")
    ss.add_argument("--made", action="store_true", help="also show how each source capture is made")
    a = ap.parse_args(argv)

    if a.cmd == "sets":
        for n, cs in CONTENT_SETS.items():
            print(f"{n}: {cs['description']}")
            for s in cs["sources"]:
                src = SOURCES[s]
                have = "ok" if (ROOT / src.capture).exists() else "MISSING"
                print(f"   {s:12s} {src.until:6s} {have:7s} {src.capture}  {src.note}")
                if have != "ok" or a.made:
                    print(f"   {'':12s} made by: {src.made}")
            if cs.get("static_l1"):
                print("   + layer-1 level maps 0-3 and fixed screens (static, from the program ROM)")
            for lo, hi, what in cs.get("static_spr", ()):
                print(f"   + sprite tiles {lo}-{hi - 1} whole ({what})")
        return 0
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "usage":
        c = content(a.set, jobs=a.jobs)
        print(json.dumps({"sources": c.sources, "static": c.static,
                          "tiles": {s: len(c.order[s]) for s in SETS}}, indent=1))
        return 0
    if a.cmd == "build":
        try:
            st, rep = build(a.set, a.out, a.roms, a.jobs, allow_missing=a.allow_missing_sources)
        except ValueError as e:
            print(f"stores.py: {e}", file=sys.stderr)
            return 1
        if a.dzx0:
            rep["dzx0"] = dzx0_check(st)
            atomic_json((a.out or store_dir(a.set)) / "store.json", rep)
        show = {k: rep[k] for k in ("set", "set_id", "tiles", "blocks", "bytes", "ratio_blocks_vs_raw", "regions",
                                    "check", "seconds") if k in rep}
        if "dzx0" in rep:
            show["dzx0"] = rep["dzx0"]
        print(json.dumps(show, indent=1))
        ck = rep.get("check", {})
        return 0 if all(ck.get(s, {}).get("bad", 0) == 0 for s in SETS) and ck.get("blank_flags") == "ok" else 1
    if a.cmd == "verify":
        d_ = a.store or store_dir(a.set)
        if not (d_ / "store.json").exists():
            if a.store:
                print(f"stores.py: --store {a.store}: not a store directory (no store.json)", file=sys.stderr)
                return 1
            try:
                build(a.set, d_)
            except ValueError as e:
                print(f"stores.py: {e}", file=sys.stderr)
                return 1
        try:
            st = load_store(d_)
        except ValueError as e:
            print(f"stores.py: {e}", file=sys.stderr)
            return 1
        tiles = rom_tiles()
        scs = [Path(s) for s in a.scenario] or scenario_files()
        res = verify(st, tiles, scs, a.capture, not a.no_loo)
        print(json.dumps(res, indent=1))
        if a.json:
            atomic_json(a.json, res)
        return {"PASS": 0, "INCOMPLETE": 2}.get(res["status"], 1)
    if a.cmd == "dump":
        try:
            st = load_store(a.store or store_dir(a.set))
        except ValueError as e:
            print(f"stores.py: {e}", file=sys.stderr)
            return 1
        res = check_dump(st, rom_tiles(), a.dump.read_bytes())
        print(json.dumps(res, indent=1))
        return 0 if res["status"] == "PASS" else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
