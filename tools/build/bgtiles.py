#!/usr/bin/env python3
"""Build the BG (layer 1) tile store for the M1 renderer (src/hal/bg.s).

Everything is computed from the user's ROMs at build time (tools/roms.py checks them by SHA1)
and written under build/ only. This file holds addresses and our own format, no ROM data.

Which tiles: the (tile, flip) combinations that layer 1 can show in the title, attract and
stage 1 scenes, taken from the game's own data (docs/analysis/code-map.md 7.5):
  * Level maps (block L). The init-data image (copied to work RAM at reset) holds a table of
    16 header offsets for layer 1 at work RAM +$1E2 (layer 0 at +$202). A header is: word
    columns, word rows, long column dictionary, then one byte per map column. A dictionary
    column is 15 x (attr word, tile word). We take every dictionary column the map uses, with
    the flip bits of its attr words. Levels 0 (street), 1 and 2 (bonus 1P/2P) and 3 (factory,
    shown by the attract demo).
  * Fixed screens (block D, drawn by $004C4A). They form a chain from $040006: word columns,
    word rows, columns*rows tile words, then a 6-byte header before the next screen. The
    screens drawn on layer 1 are listed below by address (from the call sites of $004C4A
    whose layer argument selects $082000), plus two offset tables used by dynamic calls.
    Fixed screens take the caller's attr word, so they are unflipped except where listed.
--verify checks the result against every MAME capture of the attract run and of the
user recording up to the end of stage 1 (build/gfx/capture/, measured data).

Store format (read by src/hal/bg.s; addresses are A1200 chip RAM):
  * Region A $083100-$0BFFFF, region B $0C0010-$0FFFFF (the BG tile store regions).
  * Image = one 16x16 tile in one orientation, 128 bytes, interleaved: for each of the 16 rows,
    plane 0..3 words (MSB = leftmost pixel, plane k = pen bit k). One A->D blit (1 word x 64
    lines) copies it into an interleaved bitmap. Images are 16-byte aligned.
    Image code = (address - $080000) >> 4 (15 bits).
  * T at $083100: 16384 words indexed by tile number & $3FFF.
      bit 15 clear: image code of the tile, used for every orientation (tile seen unflipped only);
      bit 15 set:   record index r; the record at R + 8*r holds 4 image codes for flips
                    0 (none), 1 (X), 2 (Y), 3 (XY) where flip = (attr >> 6) & 3.
    Unused tiles and orientations point to the MISSING image (a checkerboard of pens 1/15).
  * R (records) follows T at $08B100; images follow R in region A, then fill region B.
  * Identical images are stored once (blank tiles, symmetric tiles, duplicates).

Outputs (build/m1/bg/): store_a.bin, store_b.bin (raw, unpacked), blobs.json
([{"path", "dest"}], read by the core build which packs them), store.json (report).

CLI:  bgtiles.py [--roms DIR|ZIP] [--out build/m1/bg] [--verify]
API:  build(out_dir, roms_src=None) -> report dict;  combos() -> {(tile, flip)};  Store (in-memory layout)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "assets"))
import roms  # noqa: E402
import gfx  # noqa: E402

# ---------------------------------------------------------------- store geometry
VRAM_BASE = 0x080000                 # image code origin
REGION_A = (0x083100, 0x0C0000)      # [start, end)
REGION_B = (0x0C0010, 0x100000)
T_ADDR = REGION_A[0]
T_ENTRIES = 16384
R_ADDR = T_ADDR + 2 * T_ENTRIES      # $08B100
IMG_BYTES = 128
ALIGN = 16

# ---------------------------------------------------------------- ROM data locations (addresses)
INIT_IMAGE = 0x01E6BE                # init-data records copied to $1C0000 at reset
WORKRAM = 0x1C0000
LEVEL_TABLE_BG = 0x1E2               # work RAM offset: 16 words, layer-1 header offset / 2
LEVEL_BASE = 0x060000
LEVELS = (0, 1, 2, 3)                # street, bonus 1P, bonus 2P, factory (attract demo)
DICT_COL_BYTES = 60
SCREEN_CHAIN = 0x040006              # first fixed screen; $004C4A adds its offset argument
# Fixed screens drawn on layer 1 by static calls of $004C4A, as the offset argument (the
# screen is at SCREEN_CHAIN + offset) -> extra flips (1 = X). The call at $003892 draws the
# $4E68 screen X-flipped.
_SCREEN_OFFSETS_L1 = {                # offset argument -> extra flips
    0x106C: (), 0x2EA0: (), 0x4E68: (1,), 0x4E9A: (), 0x11B6: (), 0x765C: (), 0x8FF2: (),
    0x9254: (), 0x99E8: (), 0x8C28: (), 0x8654: (), 0x94B6: (),
}
SCREENS_L1 = [(SCREEN_CHAIN + off, fl) for off, fl in sorted(_SCREEN_OFFSETS_L1.items())]
# Word tables of screen offsets read by dynamic layer-1 calls ($0029DE, $003284).
SCREEN_TABLES_L1 = (0x021B08, 0x021C6C)

CAPTURES = [("attract", None), ("full1", 14400)]   # (run, last frame) for --verify


def missing_image() -> np.ndarray:
    """Our own marker for absent tiles: 4x4 checkerboard of pens 1 and 15."""
    y, x = np.mgrid[0:16, 0:16]
    return np.where(((x >> 2) + (y >> 2)) & 1, 15, 1).astype(np.uint8)


class Rom:
    def __init__(self, maincpu: bytes):
        self.r = maincpu
        self.ram = self._init_ram()

    def w(self, a: int) -> int:
        return struct.unpack_from(">H", self.r, a)[0]

    def l(self, a: int) -> int:
        return struct.unpack_from(">I", self.r, a)[0]

    def _init_ram(self) -> bytearray:
        """Replay the reset copy of the init-data records (long length, long dest, bytes)."""
        ram = bytearray(0x10000)
        a = INIT_IMAGE
        while (n := self.l(a)) != 0:
            d = self.l(a + 4) - WORKRAM
            ram[d:d + n] = self.r[a + 8:a + 8 + n]
            a += 8 + ((n + 1) & ~1)
        return ram

    def level_combos(self, idx: int) -> set[tuple[int, int]]:
        off = struct.unpack_from(">H", self.ram, LEVEL_TABLE_BG + 2 * idx)[0]
        h = LEVEL_BASE + 2 * off
        cols, rows, dic = self.w(h), self.w(h + 2), self.l(h + 4)
        out = set()
        for c in set(self.r[h + 8:h + 8 + cols]):
            for k in range(rows):
                e = dic + DICT_COL_BYTES * c + 4 * k
                out.add((self.w(e + 2) % T_ENTRIES, (self.w(e) >> 6) & 3))
        return out

    def screen_chain(self) -> dict[int, tuple[int, int]]:
        """ROM address -> (columns, rows) of every fixed screen in the chain."""
        out, a = {}, SCREEN_CHAIN
        while True:
            hdr0, hdr2 = self.w(a - 6), self.w(a - 2)
            c, r = self.w(a), self.w(a + 2)
            if hdr0 != 1 or c == 0 or c * r != hdr2:
                return out
            out[a] = (c, r)
            a += 4 + 2 * c * r + 6

    def screen_combos(self, addr: int, flips=()) -> set[tuple[int, int]]:
        c, r = self.w(addr), self.w(addr + 2)
        tiles = {self.w(addr + 4 + 2 * i) % T_ENTRIES for i in range(c * r)}
        return {(t, f) for t in tiles for f in (0,) + tuple(flips)}


def sources(rom: Rom) -> list[tuple[str, set]]:
    """Ordered (name, combos) list: fixed screens first (title/attract), then levels."""
    chain = rom.screen_chain()
    out = []
    scr = set()
    for a, fl in SCREENS_L1:
        if a not in chain:
            raise SystemExit(f"fixed screen ${a:06X} is not on the screen chain (ROM mismatch?)")
        scr |= rom.screen_combos(a, fl)
    for tab in SCREEN_TABLES_L1:
        i = 0
        while (a := SCREEN_CHAIN + rom.w(tab + 2 * i)) in chain:
            scr |= rom.screen_combos(a)
            i += 1
    out.append(("fixed_screens", scr))
    for lv in LEVELS:
        out.append((f"level{lv}", rom.level_combos(lv)))
    return out


def orient(img: np.ndarray, flip: int) -> np.ndarray:
    if flip & 1:
        img = img[:, ::-1]
    if flip & 2:
        img = img[::-1, :]
    return img


class Store:
    """In-memory layout of the store: images, T, R and the two region blobs."""

    def __init__(self, bgtiles: np.ndarray, ordered: list[tuple[str, set]]):
        self.images: list[bytes] = []          # pen bytes (256) per unique image
        self.index: dict[bytes, int] = {}
        self.combo_img: dict[tuple[int, int], int] = {}
        self.dropped: list[tuple[int, int]] = []
        self._add(missing_image().tobytes())
        seen = set()
        n_rec_max = len({t for _, s in ordered for t, f in s if f})
        r_bytes = 8 * n_rec_max
        img_a0 = (R_ADDR + r_bytes + ALIGN - 1) & ~(ALIGN - 1)
        cap = (REGION_A[1] - img_a0) // IMG_BYTES + (REGION_B[1] - REGION_B[0]) // IMG_BYTES
        self.capacity = cap
        for name, combos in ordered:
            for t, f in sorted(combos):
                if (t, f) in seen:
                    continue
                seen.add((t, f))
                key = orient(bgtiles[t], f).tobytes()
                if key not in self.index and len(self.images) >= cap:
                    self.dropped.append((t, f))
                    continue
                self.combo_img[(t, f)] = self._add(key)
        self.img_a0 = img_a0
        self.addr = [self._img_addr(i) for i in range(len(self.images))]
        # T and R
        flips_of: dict[int, set[int]] = {}
        for t, f in self.combo_img:
            flips_of.setdefault(t, set()).add(f)
        miss = self.code(0)
        self.T = np.full(T_ENTRIES, miss, dtype=np.uint16)
        self.R: list[list[int]] = []
        for t in sorted(flips_of):
            fs = flips_of[t]
            if fs == {0}:
                self.T[t] = self.code(self.combo_img[(t, 0)])
            else:
                rec = [self.code(self.combo_img[(t, f)]) if f in fs else miss for f in range(4)]
                self.T[t] = 0x8000 | len(self.R)
                self.R.append(rec)
        assert len(self.R) <= n_rec_max

    def _add(self, key: bytes) -> int:
        if key not in self.index:
            self.index[key] = len(self.images)
            self.images.append(key)
        return self.index[key]

    def _img_addr(self, i: int) -> int:
        n_a = (REGION_A[1] - self.img_a0) // IMG_BYTES
        if i < n_a:
            return self.img_a0 + IMG_BYTES * i
        return REGION_B[0] + IMG_BYTES * (i - n_a)

    def code(self, i: int) -> int:
        c = (self._img_addr(i) - VRAM_BASE) >> 4
        assert 0 < c < 0x8000
        return c

    def blobs(self) -> tuple[bytes, bytes]:
        imgs = np.frombuffer(b"".join(self.images), dtype=np.uint8).reshape(-1, 16, 16)
        planar = gfx.amiga_blob(imgs, 4, layout="interleaved")
        a = bytearray()
        a += self.T.astype(">u2").tobytes()
        for rec in self.R:
            a += struct.pack(">4H", *rec)
        a += bytes(self.img_a0 - T_ADDR - len(a))
        b = bytearray()
        for i, addr in enumerate(self.addr):
            chunk = planar[IMG_BYTES * i: IMG_BYTES * (i + 1)]
            if addr < REGION_A[1]:
                assert addr - T_ADDR == len(a)
                a += chunk
            else:
                assert addr - REGION_B[0] == len(b)
                b += chunk
        assert T_ADDR + len(a) <= REGION_A[1] and REGION_B[0] + len(b) <= REGION_B[1]
        return bytes(a), bytes(b)

    def lookup(self, tile: int, flip: int) -> int:
        """Image address the renderer will use for a cell (same rule as bg.s)."""
        v = int(self.T[tile % T_ENTRIES])
        if v & 0x8000:
            v = self.R[v & 0x7FFF][flip & 3]
        return VRAM_BASE + (v << 4)


def combos(rom: Rom | None = None) -> set[tuple[int, int]]:
    rom = rom or Rom(roms.load_regions()["maincpu"])
    return set().union(*(s for _, s in sources(rom)))


def verify(store: Store) -> dict:
    """Every (tile, flip) in layer 1 of the attract/stage-1 captures must have its image."""
    res = {}
    for run, last in CAPTURES:
        files = sorted(glob.glob(str(ROOT / f"build/gfx/capture/{run}/f*.vram1.bin")))
        n = bad = 0
        for f in files:
            fr = int(Path(f).name[1:7])
            if last is not None and fr > last:
                continue
            v = np.frombuffer(Path(f).read_bytes(), dtype=">u2").reshape(1024, 2)
            cs = {(int(t) % T_ENTRIES, (int(a) >> 6) & 3) for a, t in v}
            n += 1
            bad += any(c not in store.combo_img for c in cs)
        res[run] = {"frames": n, "frames_with_missing": bad}
    return res


def build(out_dir: Path = ROOT / "build/m1/bg", do_verify: bool = False, roms_src: str | None = None) -> dict:
    regs = roms.load_regions(Path(roms_src)) if roms_src else roms.load_regions()
    rom = Rom(regs["maincpu"])
    bgtiles = gfx.decode_bgtiles(regs["bgtiles"])
    ordered = sources(rom)
    store = Store(bgtiles, ordered)
    a, b = store.blobs()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "store_a.bin").write_bytes(a)
    (out_dir / "store_b.bin").write_bytes(b)
    def rel(p: Path) -> str:   # repo-relative when possible, absolute otherwise
        return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)
    blobs = [{"path": rel(out_dir / "store_a.bin"), "dest": REGION_A[0]},
             {"path": rel(out_dir / "store_b.bin"), "dest": REGION_B[0]}]
    (out_dir / "blobs.json").write_text(json.dumps(blobs, indent=1) + "\n")
    allc = set().union(*(s for _, s in ordered))
    rep = {
        "sources": {n: len(s) for n, s in ordered},
        "combos": len(allc),
        "tiles": len({t for t, _ in allc}),
        "combos_flipped": sum(1 for _, f in allc if f),
        "images": len(store.images),
        "images_capacity": store.capacity,
        "records": len(store.R),
        "store_bytes": {"a": len(a), "b": len(b), "total": len(a) + len(b),
                        "images": IMG_BYTES * len(store.images), "T": 2 * T_ENTRIES,
                        "R": 8 * len(store.R)},
        "region_a": [f"${REGION_A[0]:06X}", f"${REGION_A[0] + len(a) - 1:06X}"],
        "region_b": [f"${REGION_B[0]:06X}", f"${REGION_B[0] + max(len(b), 1) - 1:06X}"],
        "free_bytes": (REGION_A[1] - REGION_A[0] - len(a)) + (REGION_B[1] - REGION_B[0] - len(b)),
        "dropped": [list(c) for c in store.dropped],
        "missing_code": store.code(0),
        "blobs": blobs,
    }
    if do_verify:
        rep["verify"] = verify(store)
    (out_dir / "store.json").write_text(json.dumps(rep, indent=1) + "\n")
    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--roms", default=os.environ.get("MUG_ROMS"),
                    help="ROM directory or zip (default: $MUG_ROMS, else arc/mugsmash)")
    ap.add_argument("--out", type=Path, default=ROOT / "build/m1/bg")
    ap.add_argument("--verify", action="store_true", help="check against the MAME captures")
    a = ap.parse_args()
    rep = build(a.out.resolve(), a.verify, a.roms)
    show = {k: v for k, v in rep.items() if k not in ("blobs",)}
    print(json.dumps(show, indent=1))
    bad = rep["dropped"] or any(v["frames_with_missing"] for v in rep.get("verify", {}).values())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
