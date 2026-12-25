#!/usr/bin/env python3
"""M6-4 part 2: the product disk set on layout gm8 (docs/m6-design.md 1.15-1.18; decisions 44-51, 59, 66-71).

  tools/.venv/bin/python tools/build/diskset.py build  [--out build/diskset] [--jobs 6]
  tools/.venv/bin/python tools/build/diskset.py verify [--out build/diskset]

Units A (attract), S1-S7 (stages), E (ending) on 3 disks: [A S1 E] [S2 S3 S4] [S5 S6 S7] (decision 82: E on disk 1). A unit's tiles are its
recorded usage (tools/build/usage.txt: the 1P and 2P recordings merged, tools/build/usage.py), blank sprites
dropped, each tile once by its pixel key (the canonical number: the first one seen, the units taken in the order
A E S1-S7, as m6-design 1.14-1.15 measured them).

Graphics files (layout gm8, 1.15): a file holds the tiles used by exactly one set of units; the sets under 8 KB
raw are merged into one file per set of disks (SMALL_Dn). The bytes: 128-B tiles in stores.py's block form
(format version 2, block_bytes: the chunky byte renamed by BLOCK_TAB, what gfx_decode reads after ZX0; session 30,
deferred 246: the chunky bytes before it), sprites then background, by number; Shrinkler -d -p -9; the same name and
bytes on every disk that holds the file, so the disks copied into one directory hold each tile once (L4).

U_<unit>.DIR (Shrinkler -9 too; big-endian): 'UDIR', version.w 1, files.w, blocks.w, spr pages.w, bg pages.w,
0.w; per file (in the bank's order): id.l, tiles.w, flags.w (1: a bitmap of the tiles the unit takes follows
the list, one bit a tile, MSB first, word-padded); then for sprites and for background: a bitmap of the tile numbers
the unit uses (pages x 8 bytes, MSB first) and, for each used number in ascending order, its bank block as a word
delta from the previous one (the first from 0), from which M6-5 writes the store's directory pages (gfx.s). The bank's blocks: the files in order, each file's tiles in order (bitmap
files: the marked ones only). M6-5 builds the bank (the quick ZX0 form A8, decision 71) from these.

The sound (deferred 239, tools/sound/sndlay.py): per unit SND_<unit>.DAT (its set's tables and item list) and per disk
the shared item files SI_<units>_<n> (byte deltas, Shrinkler -9 too); the program MUG.PRG (--prg; default a 1.10
EST.-size filler: a stub that clears interrupts and DMA, turns COLOR00 green and writes 'M64P' at $4000). Disk 1's bootblock: boot.s -DSPLIT_READ -DGATE
-DFAST_ALLOC (m2.py's), the gate on (decision 59). The file table: tl.s version 2 (tools/amiga/tltest.py).

OUT: mug_m64_d1.adf .. d3.adf, files/ (raw and packed), manifest.json, fill.txt. Everything written is
ROM-derived and goes under build/ only; this file holds no ROM data.
"""
import os
import argparse
import collections
import concurrent.futures as cf
import hashlib
import json
import random
import re
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/analysis"))
sys.path.insert(0, str(ROOT / "tools/amiga"))
sys.path.insert(0, str(ROOT / "tools/sound"))
BIN = ROOT / "tools/bin"
VASM = BIN / "vasmm68k_mot"
NOTICE = ROOT / "NOTICE"                            # session 39 (decision 142): the credits and licences, on disk 2
NOTICE_DISK = 2
UNITS = ["A", "E", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]
# Deferred 243 (session 29): the content logs hold the frames one recorded game showed, so a stage missed the
# players' rarer frames (an idle P1 knocked down: tiles $118D-$11E5, 46-178 misses a stage). The six player objects
# (frame lists of (code, first tile) word pairs in the program ROM; P1 $7F8 / $CD1 / $10FA in the 1P run's logs,
# P2 $D2 / $2F1 / $5F2 in the 2P run's), whole in every stage; A's start screen's sprite tile $2C (in no log).
# Session 32 (decision 102): the three records' own ranges (objects(): $D2-$7F7, $7F8-$F70, $10FA-$135A); the old six
# ranges were the logs' runs and ended 2 tiles inside the next records ($F71-$F72, $135B-$135C).
PLAYER_OBJS = [(0x0D2, 0x7F7), (0x7F8, 0xF70), (0x10FA, 0x135A)]
# Deferred 253 (session 30, the author's hw12 game: OPTIONS' heading without O / P / I, a bonus tally without some
# digits, a weapon gone while it swung): the game's text routine ($4170) draws sprite tile base - $20 + the character
# (bases $0E the small font, $4E the large one): both fonts' 128 tiles in every unit; every stage closed over the
# sprite objects it touches (objects(): a stage that showed one frame of an object holds all its frames).
FONT_TILES = set(range(0x0E, 0x8E))
# Deferred 272 (session 32, decision 92): the player's fall frame (sprite tiles $CBB-$CD0, just below PLAYER_OBJS'
# fifth range; the playthroughs show it only in 3b and 5a-5c): a fall into stage 4's hole drew a thin strip because
# S4 did not hold the tiles. In every stage unit.
FALL_TILES = set(range(0xCBB, 0xCD1))
UNIT_ADD = {**{f"S{i}": {t for lo, hi in PLAYER_OBJS for t in range(lo, hi + 1)} | FONT_TILES | FALL_TILES for i in range(1, 8)},
            "A": {0x2C} | FONT_TILES, "E": set(FONT_TILES)}
# decision 95 (deferred 275): enemy frames a stage's logged playthrough never showed (the hooded soldier's long punch
# in S4, the hammer man's swing in S6: seen missing in play) and the four other gaps of at most 128 tiles below $4000
# that a unit lacked between tiles it holds while another stage's unit holds them (build/m7/opt/m32/p13)
GAPS275 = {"S4": [(0x109D, 0x10A0), (0x3227, 0x325C)], "S6": [(0x14C6, 0x14C7), (0x14EF, 0x1535), (0x2054, 0x2081)],
           "S7": [(0x0C8D, 0x0C90), (0x109D, 0x10A0)]}
for _u, _g in GAPS275.items():
    UNIT_ADD[_u] |= {t for lo, hi in _g for t in range(lo, hi + 1)}
# decisions 102 / 104 (session 32, 2026-12-17; build/m7/opt/m32/p19/STUDY.md, deferred 275): the closure is by the ROM's
# own records now (objects(): a record = one figure's whole frame set). KEEP275: records a stage unit held whole under
# the old closure though its log never drew them stay (the small UI records $8E-$A0, $B4-$CF in every stage; six
# weapon / object records in the stages that had them): nothing a stage had whole is taken away. LESS275: stage 6's
# bank is 2.5 KB short of the exact closure; the hooded soldier's slide down a rope (record $2FCF-$32BF's frames 20-22,
# tiles $3198-$31EC; in no log of any stage) is left out of S6 only (the author, decision 104).
# Session 33 (deferred 275): S2 also keeps the gun (record 73, $47FA-$486B): area 3's weapon list names it (kind 8;
# build/m7/opt/m32/p20/lists.txt) though no S2 log drew it.
# Session 33 continued (the author: 'fit more items into the next hardware run'): S2 and S4 also keep the hydrant's water
# jet (record 66, $4617-$4688): area 2's and area 7's environment lists name it (kind 0; lists.txt) though no S2 / S4 log
# drew it. Area 13's (S7) lists name a chicken, five containers and four weapons no S7 log drew: left for the author.
_UI275 = [(0x8E, 0xA0), (0xB4, 0xCF)]
KEEP275 = {"S1": [(0x46A5, 0x46DF), (0x48B1, 0x4920)], "S2": [(0x44EA, 0x4511), (0x4580, 0x45BE), (0x48B1, 0x4920), (0x47FA, 0x486B), (0x4617, 0x4688)],
           "S3": [(0x46A5, 0x46DF), (0x48B1, 0x4920), (0x4C71, 0x4CBA)], "S4": [(0x4580, 0x45BE), (0x4BD6, 0x4C2E), (0x4617, 0x4688)],
           "S5": [(0x4512, 0x453A)], "S6": [], "S7": []}
for _u, _g in KEEP275.items():
    UNIT_ADD[_u] |= {t for lo, hi in _g + _UI275 for t in range(lo, hi + 1)}
LESS275 = {"S6": set(range(0x3198, 0x31ED))}
CLOSE = {f"S{i}" for i in range(1, 8)}    # the units closed over their objects (A and E replay the same frames)
# Deferred 283 (session 34, decision 121: 'do it, and find room on the disks if needed'): the stages' background sets
# closed by the ROM's own level maps, as decision 102 closed the sprites by its records. The init data holds two
# 16-entry tables of map header offsets (layer 1 at work RAM +$1E2, layer 0 at +$202; tools/build/bgtiles.py, code-map
# 7.2; 29 distinct headers): a map goes whole to the stage unit(s) whose recordings hold most of its non-blank tiles
# (a tie: to each). The recordings missed 13 tiles, each in its map's last column, which shows (1 px) only when the
# camera overshoots its stop by a pixel: S5's $173C-$173E (layer 1 map 10, col 159) and S6's $190B-$1914 (layer 1 map
# 13, col 223), drawn transparent in g241's bot games (build/m7/opt/m36/bg283_note.md).
MAP_TABLES = (0x1E2, 0x202)
DISKS = [["A", "S1", "E"], ["S2", "S3", "S4"], ["S5", "S6", "S7"]]    # decision 82 (session 30): E on disk 1
DISK_OF = {u: d for d, us in enumerate(DISKS, 1) for u in us}
ORDER = ["A", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "E"]          # the files' names and the directories' order (before decision 82)
GN = {"A": "attract", "E": "area 100_ending", **{f"S{i}": f"stage {i}" for i in range(1, 8)}}
SMALL = 8192
PKMAX = 0xF000           # session 30 (deferred 247): a file's packed bytes at most (load.s BA_PK2 - BA_PK, 60 KB)
MAXRAW = 196608          # M6-5 part 4 (decision 76): a file's raw bytes at most (load.s LD_RAW: the raw buffer in chip RAM)
SHR = ["-d", "-p", "-9"]
SET_ID = 0x4D363431                                                  # 'M641'
LOAD = 0x100800                                                      # the game's p_dest (m2.py)
PROGRAM = 158_143 + 63_488                                           # 1.10's EST.: the image (Shrinkler) + the HAL region
# SOUND (the sound reserves, decisions 77, 79, 81) and START (START.DAT) are gone: the real sound files (deferred 239)
EST_FILL = {1: 97.8, 2: 90.1, 3: 96.7}                               # 1.15 (gfill.txt)


def fast_alloc() -> int:
    t = (ROOT / "tools/build/m2.py").read_text()
    m = re.search(r"^FAST_BLOCK\s*=\s*(0x[0-9A-Fa-f]+)", t, re.M)
    b = re.search(r"^BANK_FAST\s*=\s*(0x[0-9A-Fa-f]+)", t, re.M)    # M6-5: the product profile's bank area (m2.py --bank 1)
    c = re.search(r"^PF_TEC\s*=\s*(\d+)", t, re.M)                  # deferred 255: pf.s's TE cache after the bank area
    tec = int(c.group(1)) * (4 + 160) if c else 0                    # (m2.py PF_TEC_BYTES; its FAST_ALLOC with --bank 1)
    return int(m.group(1), 16) + int(b.group(1), 16) + tec + 0x1000


def objects(ns: int):
    """The sprite objects' tile ranges [(first, last)], one a figure (session 32, decision 102; it replaces session
    29's runs of strips): the program ROM's metasprite records from $30000 on, as the draw routine $4492 reads them:
    words (3, frames, the largest frame's tile count), an entry a frame (offset from the entry to its strips, strip
    count), the strips (code, first tile; (code >> 8) & 15 tiles). The 116 records cut the sprite tiles $0001-$5278
    into one run each. ns = the sprite tiles."""
    sys.path.insert(0, str(ROOT / "tools"))
    import roms
    b = roms.load_regions()["maincpu"]
    w = lambda a: int.from_bytes(b[a:a + 2], "big")

    def rec(a):
        n = w(a + 2)
        if w(a) != 3 or not 1 <= n <= 600:
            return None
        t0, tiles, big = a + 6, [], 0
        end = t0 + 4 * n
        for k in range(n):
            e = t0 + 4 * k
            s, c = e + w(e), w(e + 2)
            if c > 64 or w(e) % 2 or s < t0 + 4 * n or s + 4 * c > len(b):
                return None
            fr = 0
            for i in range(c):
                code, t = w(s + 4 * i), w(s + 4 * i + 2)
                m = (code >> 8) & 15
                if m == 0 or t + m > ns:
                    return None
                tiles += [t, t + m - 1]
                fr += m
            big, end = max(big, fr), max(end, s + 4 * c)
        return (min(tiles), max(tiles), end) if tiles and big == w(a + 4) else None
    out, a = [], 0x30000
    while a < len(b) - 8:
        r = rec(a)
        if r:
            out.append(r[:2])
            a = r[2]
        else:
            a += 2
    assert len(out) == 116 and all(x[1] < y[0] for x, y in zip(out, out[1:])), f"metasprite records: {len(out)}"
    return out


def level_maps() -> list[set]:
    """Deferred 283: the background tiles of each level map the two tables name (32 entries), read as
    bgtiles.Rom.level_combos reads layer 1's: header cols.w, rows.w, dictionary.l, then a byte a map column; a
    dictionary column = rows x (attr.w, tile.w)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import roms
    import bgtiles
    b = roms.load_regions()["maincpu"]
    rom, out = bgtiles.Rom(b), []
    for tab in MAP_TABLES:
        for i in range(16):
            h = bgtiles.LEVEL_BASE + 2 * struct.unpack_from(">H", rom.ram, tab + 2 * i)[0]
            cols, rows, dic = rom.w(h), rom.w(h + 2), rom.l(h + 4)
            assert 0 < cols < 4096 and 0 < rows <= 15 and bgtiles.LEVEL_BASE <= dic < len(b), f"map ${tab:X}[{i}]"
            out.append({rom.w(dic + bgtiles.DICT_COL_BYTES * c + 4 * k + 2) % bgtiles.T_ENTRIES
                        for c in set(b[h + 8:h + 8 + cols]) for k in range(rows)})
    return out


def unit_sets():
    """-> T (tile arrays), sets {unit: {kind: {canonical numbers}}}, canon {kind: {number: canonical}}, used
    {unit: {kind: {numbers}}}: as build/m7/opt/m23/g/pk_u2/m6f2/pack.py's gfx_group."""
    import gfx_common as gc
    from gfx_common import gfx
    tiles = gfx.load_tiles()
    T = {"spr": tiles["sprites"], "bg": tiles["bgtiles"]}
    blank = set(np.nonzero(gc.blank_mask(T["spr"]))[0].tolist())
    keys, canon = {"spr": {}, "bg": {}}, {"spr": {}, "bg": {}}

    def canonical(kind, idx):
        idx = sorted(int(i) for i in idx if int(i) < len(T[kind]))
        todo = [i for i in idx if i not in canon[kind]]
        if todo:
            for i, k in zip(todo, gfx.tile_keys(T[kind][np.array(todo)])):
                canon[kind][i] = keys[kind].setdefault(k, i)
        return idx, {canon[kind][i] for i in idx}

    import usage                                    # decision 144: the tracked tile-usage lists (tools/build/usage.txt)
    objs = objects(len(T["spr"]))
    recs = usage.read()
    bblank = set(np.nonzero(gc.blank_mask(T["bg"]))[0].tolist())
    st = [u for u in UNITS if u in CLOSE]
    madd = {u: set() for u in st}                   # deferred 283: the level maps' tiles the recordings lack
    for ts in level_maps():
        ts -= bblank
        held = {u: len(ts & set(recs[u]["bgtiles"])) for u in st}
        for u in st:
            if held[u] and held[u] == max(held.values()):
                madd[u] |= ts - set(recs[u]["bgtiles"])
    sets, used = {}, {}
    for u in UNITS:
        d = recs[u]
        spr = d["sprites"] | UNIT_ADD.get(u, set())
        if u in CLOSE:                          # deferred 253: the objects this stage touches, whole
            seen = spr - blank
            for lo, hi in objs:
                if any(t in seen for t in range(lo, hi + 1)):
                    spr |= set(range(lo, hi + 1))
        spr -= LESS275.get(u, set())            # decision 104
        us, cs = canonical("spr", spr - blank)
        ub, cb = canonical("bg", set(d["bgtiles"]) | madd.get(u, set()))
        sets[u], used[u] = {"spr": cs, "bg": cb}, {"spr": us, "bg": ub}
    return T, sets, canon, used


def tile_bytes(T, kind, c) -> bytes:
    import stores                                   # session 30 (deferred 246): the block form gfx_decode reads
    return stores.block_bytes(np.asarray(T[kind][c]).reshape(16, 16))


def layout(sets):
    """gm8 (units/hdm.py layout(8192)): name -> (units, [(kind, number)] in file order)."""
    tiles = {(k, c) for u in ORDER for k in ("spr", "bg") for c in sets[u][k]}
    uses = {t: tuple(u for u in ORDER if t[1] in sets[u][t[0]]) for t in tiles}
    g = collections.defaultdict(set)
    for t in tiles:
        g[uses[t]].add(t)
    files = {}
    for k, ts in g.items():
        if len(ts) * 128 >= SMALL:
            files["+".join(k)] = (set(k), ts)
        else:
            n = "SMALL_D" + "".join(str(x) for x in sorted({DISK_OF[u] for u in k}))
            us, tt = files.get(n, (set(), set()))
            files[n] = (us | set(k), tt | ts)
    out = {}
    for n, (us, ts) in files.items():       # a group above MAXRAW: equal parts n, n.2, ... (decision 76; "." since session 35: no "~" in AmigaDOS names)
        ts = sorted(ts, key=lambda t: (t[0] != "spr", t[1]))
        k = -(-len(ts) * 128 // MAXRAW)
        for i in range(k):
            out[n if i == 0 else f"{n}.{i + 1}"] = (us, ts[i * len(ts) // k:(i + 1) * len(ts) // k])
    return out


def shrink(raw: bytes, cache: Path) -> tuple[bytes, bool]:
    h = hashlib.sha1(raw).hexdigest()
    p, ok = cache / f"{h}.shr", cache / f"{h}.ok"
    if not (p.exists() and ok.exists()):
        # Builds that run at the same time may pack the same new data (session 32: two sets built side by side both
        # stopped on the shared .raw). Each call packs in files of its own and publishes them by an atomic rename:
        # no reader sees a half-written file, and equal data gives equal files, whoever comes last.
        i, o, k = (cache / f"{h}.{os.getpid()}-{os.urandom(3).hex()}.{x}" for x in ("raw", "shr", "ok"))
        i.write_bytes(raw)
        try:            # (also when the call does not return: in the web builder a pooled call first stops the step)
            r = subprocess.run([str(BIN / "shrinkler"), *SHR, str(i), str(o)], capture_output=True, text=True)
        finally:
            i.unlink(missing_ok=True)
        good = r.returncode == 0 and "verif" in (r.stdout + r.stderr).lower()
        k.write_text("1" if good else (r.stdout + r.stderr)[-400:])
        if o.exists():
            o.replace(p)
        k.replace(ok)
    return p.read_bytes(), ok.read_text() == "1"


def udir(u, lay, used, canon, bank_of, ids) -> tuple[bytes, list]:
    """U_<u>.DIR and the unit's bank ([(file, index in the file)])."""
    fl = sorted(n for n, (us, _) in lay.items() if u in us)
    head, bms, bank = [], b"", []
    for n in fl:
        us, ts = lay[n]
        mixed = n.startswith("SMALL_")
        take = [i for i, t in enumerate(ts) if not mixed or u in _TU[t]]
        bank += [(n, i) for i in take]
        head.append(struct.pack(">IHH", ids[n], len(ts), 1 if mixed else 0))
        if mixed:
            bits = bytearray((len(ts) + 15) // 16 * 2)
            for i in take:
                bits[i >> 3] |= 0x80 >> (i & 7)
            bms += bytes(bits)
    blk = {(lay[n][1][i]): k for k, (n, i) in enumerate(bank)}
    pages = b""
    npg = []
    for kind in ("spr", "bg"):
        nums = sorted(used[u][kind])
        np_ = (nums[-1] >> 6) + 1 if nums else 0
        npg.append(np_)
        bits = bytearray(8 * np_)
        prev, body = 0, []
        for c in nums:
            bits[c >> 3] |= 0x80 >> (c & 7)
            b = blk[(kind, canon[kind][c])]
            body.append((b - prev) & 0xFFFF)
            prev = b
        pages += bytes(bits) + struct.pack(f">{len(body)}H", *body)
    hdr = b"UDIR" + struct.pack(">HHHHHH", 1, len(fl), len(bank), npg[0], npg[1], 0)
    return hdr + b"".join(head) + bms + pages, bank


_TU = {}                                   # tile -> the units that use it (build)


def stub(out: Path) -> bytes:
    s = out / "stub.s"
    s.write_text(f"\torg\t${LOAD:X}\n\tdc.b\t'MUGP'\n\tdc.l\t${LOAD:X}\n\tmove.w\t#$2700,sr\n\tlea\t$dff000,a0\n"
                 "\tmove.w\t#$7fff,$9a(a0)\n\tmove.w\t#$7fff,$96(a0)\n\tmove.w\t#$0c0,$180(a0)\n"
                 "\tmove.l\t#'M64P',$4000.w\n.l:\tbra.s\t.l\n")
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-o", str(out / "stub.bin"), str(s)], check=True)
    b = (out / "stub.bin").read_bytes()
    return b + random.Random(64).randbytes(PROGRAM - len(b))


def bootblock(out: Path, first_block: int, n_bytes: int) -> bytes:
    import adf
    bb_bin = out / "boot.bin"
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-DSPLIT_READ", "-DGATE", "-DFAST_CACHE", "-DLPIC", f"-DFAST_ALLOC={fast_alloc()}",
                    "-o", str(bb_bin), "src/boot/boot.s"], check=True, cwd=ROOT)
    bb = bytearray(bb_bin.read_bytes().ljust(1024, b"\0"))
    if len(bb) != 1024 or bb[:4] != b"DOS\x01" or bb[16:20] != b"MUGB":
        raise ValueError("the gated bootblock: not 1,024 bytes, or no 'DOS\\1' / 'MUGB'")
    for off, val in ((20, first_block * 512), (24, (n_bytes + 511) // 512 * 512), (28, LOAD), (32, LOAD + 8),
                     (36, SET_ID), (40, 0), (44, 0)):
        struct.pack_into(">I", bb, off, val)
    struct.pack_into(">I", bb, 4, 0)
    struct.pack_into(">I", bb, 4, adf.bootblock_checksum(bytes(bb)))
    return bytes(bb)


def fblocks(n: int) -> int:                       # an FFS file: data blocks + header + extension blocks
    db = (n + 511) // 512
    return db + 1 + max(0, (db - 1) // 72)


def split_halves(files, first, keep=1):
    """First fit decreasing: the first `keep` files first (lower half, from `first`; disk 1: the program and its
    loading picture), then the rest by size."""
    import ffs
    lo_cap = ffs.ROOT - first
    lo, hi, used = list(files[:keep]), [], sum((len(f[1]) + 511) // 512 for f in files[:keep])
    for f in sorted(files[keep:], key=lambda f: -len(f[1])):
        nb = (len(f[1]) + 511) // 512
        if used + nb <= lo_cap:
            lo.append(f)
            used += nb
        else:
            hi.append(f)
    return lo, hi


def build(out: Path, jobs: int, prg: str | None = None) -> dict:
    import tltest
    tltest.SET_ID = SET_ID
    out.mkdir(parents=True, exist_ok=True)
    (out / "files").mkdir(exist_ok=True)
    cache = ROOT / "build/diskset_cache"
    cache.mkdir(exist_ok=True)
    T, sets, canon, used = unit_sets()
    lay = layout(sets)
    for n, (us, ts) in lay.items():
        for t in ts:
            _TU[t] = {u for u in ORDER if t[1] in sets[u][t[0]]}
    raw = {n: b"".join(tile_bytes(T, k, c) for k, c in ts) for n, (_, ts) in lay.items()}
    ids = {n: tltest.file_id(n) for n in lay}
    dirs, banks = {}, {}
    for u in ORDER:
        dirs[f"U_{u}.DIR"], banks[u] = udir(u, lay, used, canon, None, ids)
    import sndlay                                   # session 30 (deferred 239): the sound files
    sfiles, stabs, sfu = sndlay.build(DISKS, cache, tltest.file_id)
    snd = {**sfiles, **{f"SND_{u}.DAT": b for u, b in stabs.items()}}
    todo = {**raw, **dirs, **snd}
    with cf.ThreadPoolExecutor(jobs) as ex:
        packed = dict(zip(todo, ex.map(lambda n: shrink(todo[n], cache), todo)))
    for n, b in todo.items():
        (out / "files" / f"{n}.raw").write_bytes(b)
        (out / "files" / n).write_bytes(packed[n][0])
    prog = stub(out) if prg is None else Path(prg).read_bytes()     # M6-5: the real program (m2.py --bank 1)
    import lpic                                     # session 35: MUG.PIC, the loading picture (disk 1, boot.s LPIC)
    lpic.build(out / "files" / "MUG.PIC")  # ZX0, packed by lpic.py (deferred 289)
    picb = (out / "files" / "MUG.PIC").read_bytes()
    man = {"set_id": f"{SET_ID:08X}", "shrinkler": SHR, "units": {}, "files": {}, "disks": {}}
    for n in todo:
        man["files"][n] = {"raw": len(todo[n]), "packed": len(packed[n][0]), "verified": packed[n][1],
                           "sha1": hashlib.sha1(packed[n][0]).hexdigest(), "id": f"{tltest.file_id(n):08X}",
                           "units": sorted(lay[n][0], key=ORDER.index) if n in lay else sorted(sfu[n], key=ORDER.index) if n in sfu
                           else [n[4:-4]] if n.startswith("SND_") else [n[2:-4]]}
    over = {n: len(p[0]) for n, p in packed.items() if len(p[0]) > PKMAX}
    if over:
        raise ValueError(f"packed files over the loader's buffers (load.s BA_PK2 - BA_PK, {PKMAX} B): {over}")
    fill = ["| disk | files | graphics packed B | directories packed B | sound packed B (disk 1: + MUG.PRG, MUG.PIC) | blocks used | fill | 1.15 EST. | free KB |",
            "|---|---|---|---|---|---|---|---|---|"]
    for d, us in enumerate(DISKS, 1):
        gf = sorted(n for n, (uu, _) in lay.items() if uu & set(us))
        df = [f"U_{u}.DIR" for u in us]
        res = [(f"SND_{u}.DAT", packed[f"SND_{u}.DAT"][0]) for u in us] + [(n, packed[n][0]) for n in sorted(sfiles) if sfu[n] & set(us)]
        if d == 1:
            res.insert(0, ("MUG.PRG", prog))
            res.insert(1, ("MUG.PIC", picb))         # session 35: right after the program
        k = 2 if d == 1 else 1
        fs = res[:k] + [(n, packed[n][0]) for n in gf + df] + res[k:]
        nfiles = len(fs)
        first = tltest.TOC_BLOCK + tltest.toc_blocks(nfiles)
        boot = bootblock(out, first, len(prog)) if d == 1 else None
        lo, hi = split_halves(fs, first, k)
        img, placed = tltest.make_disk(f"MUG{d}", boot, d, lo, hi)
        if d == 1 and (placed[0][0] != "MUG.PRG" or placed[0][1] != first):
            raise ValueError("MUG.PRG must be the first file after the table")
        if d == 1:                                  # session 35: the bootblock's p_poff / p_plen (48 / 52): MUG.PIC
            import adf
            pf = next(p for p in placed if p[0] == "MUG.PIC")
            plen = (len(picb) + 511) // 512 * 512
            if plen > (len(prog) + 511) // 512 * 512:
                raise ValueError("MUG.PIC is larger than the bootblock's buffer (MUG.PRG's bytes)")
            img = bytearray(img)
            struct.pack_into(">II", img, 48, pf[1] * 512, plen)
            struct.pack_into(">I", img, 4, 0)
            struct.pack_into(">I", img, 4, adf.bootblock_checksum(bytes(img[:1024])))
            img = bytes(img)
        nt = b""
        if d == NOTICE_DISK:                        # session 39 (decision 142): the release's NOTICE as a plain FFS file,
            import ffs                              # not in the table: the game never reads it and the files keep their places
            nt = NOTICE.read_bytes()
            v = ffs.Volume(img)
            ffs.add_file(v, "NOTICE", nt, tltest.WHEN)
            chk = v.check()
            if chk.get("errors"):
                raise ValueError(f"disk {d}: ffs check after NOTICE: {chk['errors'][:3]}")
            img = bytes(v.d)
        (out / f"mug_m64_d{d}.adf").write_bytes(img)
        nb = 2 + 2 + fblocks(512 * tltest.toc_blocks(nfiles)) + sum(fblocks(len(b)) for _, b in fs) + (fblocks(len(nt)) if nt else 0)
        g = sum(len(packed[n][0]) for n in gf)
        dd = sum(len(packed[n][0]) for n in df)
        r = sum(len(b) for _, b in res)
        man["disks"][d] = {"adf": f"mug_m64_d{d}.adf", "sha1": hashlib.sha1(img).hexdigest(), "files": [
            (n, first_b, len(b)) for n, first_b, b in placed], "blocks": nb, "toc_blocks": tltest.toc_blocks(nfiles)}
        fill.append(f"| {d} | {nfiles} ({len(gf)} graphics) | {g:,} | {dd:,} | {r:,} | {nb} / 1760 | {100 * nb / 1760:.1f} % | "
                    f"{EST_FILL[d]} % | {(1760 - nb) / 2:.1f} |")
    for u in ORDER:
        man["units"][u] = {"disk": DISK_OF[u], "blocks": len(banks[u]), "spr_numbers": len(used[u]["spr"]),
                           "bg_numbers": len(used[u]["bg"]), "files": sorted(n for n, (uu, _) in lay.items() if u in uu)}
    fill.append("")
    fill.append(f"whole game, each file once: graphics {sum(len(packed[n][0]) for n in raw):,} B packed "
                f"({sum(len(b) for b in raw.values()):,} raw, {sum(len(ts) for _, ts in lay.values())} tiles in {len(raw)} files); "
                f"directories {sum(len(packed[n][0]) for n in dirs):,} B packed ({sum(len(b) for b in dirs.values()):,} raw); "
                f"Shrinkler's verification: {'every file OK' if all(v[1] for v in packed.values()) else 'FAILED'}")
    (out / "fill.txt").write_text("\n".join(fill) + "\n")
    (out / "manifest.json").write_text(json.dumps(man, indent=1))
    return man


def verify(out: Path) -> int:
    """The table and every file read back from the ADFs; every unit's bank rebuilt from the raw files through its
    directory, byte-equal to its tiles (tile_bytes of the canonical number of every tile number it uses)."""
    import tltest
    man = json.loads((out / "manifest.json").read_text())
    L, bad = [], 0
    for d in (1, 2, 3):
        img = (out / f"mug_m64_d{d}.adf").read_bytes()
        toc = img[1024:]
        if toc[:4] != b"MUGT":
            L.append(f"disk {d}: no table")
            bad += 1
            continue
        ver, n, sid, dn, nd, nb = struct.unpack_from(">HHIHHH", toc, 4)
        ok = ver == 2 and sid == SET_ID and dn == d and nd == 3
        if sum(struct.unpack(f">{128 * nb}I", toc[:512 * nb])) & 0xFFFFFFFF:
            ok = False
        files = {f[0]: f for f in man["disks"][str(d)]["files"]}
        exact = 0
        for i in range(n):
            fid, first, size, s = struct.unpack_from(">IIII", toc, 32 + 16 * i)
            data = img[first * 512:first * 512 + size]
            name = next((k for k in files if tltest.file_id(k) == fid), None)
            want = (out / "files" / name).read_bytes() if name in man["files"] else None
            good = name is not None and tltest.file_sum(data) == s and (want is None or data == want)
            exact += good
        ok &= exact == n
        bad += not ok
        L.append(f"disk {d}: table v{ver} set {sid:08X} disk {dn}/{nd}, {n} files, {exact} read back exact: {'PASS' if ok else 'FAIL'}")
    T, sets, canon, used = unit_sets()
    for u in ORDER:
        dirb = (out / "files" / f"U_{u}.DIR.raw").read_bytes()
        _, ver, nf, nbk, np_s, np_b, _ = struct.unpack_from(">4sHHHHHH", dirb, 0)
        p, bank, mixed = 16, [], []
        ids = {tltest.file_id(k): k for k in man["files"]}
        heads = [struct.unpack_from(">IHH", dirb, p + 8 * i) for i in range(nf)]
        p += 8 * nf
        for fid, nt, fl in heads:
            rawf = (out / "files" / f"{ids[fid]}.raw").read_bytes()
            if fl & 1:
                bits = dirb[p:p + (nt + 15) // 16 * 2]
                p += len(bits)
                take = [i for i in range(nt) if bits[i >> 3] & (0x80 >> (i & 7))]
            else:
                take = range(nt)
            bank += [rawf[128 * i:128 * i + 128] for i in take]
        wrong = 0
        for kind, npg in (("spr", np_s), ("bg", np_b)):
            bits = dirb[p:p + 8 * npg]
            p += len(bits)
            nums = [c for c in range(64 * npg) if bits[c >> 3] & (0x80 >> (c & 7))]
            wrong += nums != sorted(used[u][kind])
            b = 0
            for c in nums:
                b = (b + struct.unpack_from(">H", dirb, p)[0]) & 0xFFFF
                p += 2
                if b >= len(bank) or bank[b] != tile_bytes(T, kind, canon[kind][c]):
                    wrong += 1
        n_used = len(used[u]["spr"]) + len(used[u]["bg"])
        ok = wrong == 0 and len(bank) == nbk == len(sets[u]["spr"]) + len(sets[u]["bg"]) and p == len(dirb)
        bad += not ok
        L.append(f"unit {u}: {nbk} blocks, {n_used} tile numbers, {wrong} wrong: {'PASS' if ok else 'FAIL'}")
    L.append("Shrinkler's own verification: " + ("every file OK" if all(v["verified"] for v in man["files"].values()) else "FAILED"))
    bad += not all(v["verified"] for v in man["files"].values())
    (out / "verify.txt").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "verify"])
    ap.add_argument("--out", default=str(ROOT / "build/diskset"))
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--prg", help="MUG.PRG: the product payload (m2.py --bank 1: WORK/payload.bin); default the reserved filler")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if a.cmd == "build":
        build(out, a.jobs, a.prg)
        print((out / "fill.txt").read_text())
        return 0
    return verify(out)


if __name__ == "__main__":
    sys.exit(main())
