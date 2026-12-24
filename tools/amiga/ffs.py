#!/usr/bin/env python3
"""Amiga Fast File System (DOS\\1) on DD ADFs: reader, image writer, consistency checker.

Used by tools/build/bench.py (the benchmark disk, docs/bench.md) to build the disk and to check
it after every write by the benchmark or by AmigaOS. 1,760 blocks of 512 bytes, root block 880.

  ffs.py list X.adf                 every entry (recursive), size, protection, blocks
  ffs.py cat X.adf PATH [-o OUT]    a file's contents
  ffs.py check X.adf [--json OUT]   full consistency check (exit 1 on any error):
      boot block, root, bitmap, every header/extension/directory block's checksum, type,
      own key, parent and hash slot; hash chains without loops; data block counts against
      the byte size; no block owned twice; the bitmap equal to the union of all blocks the
      structure uses (exactly what an AmigaOS validation rebuilds, `rebuilt_bitmap`)
  ffs.py setbm X.adf --invalid|--valid -o Y.adf   the root's bitmap-valid flag (tests)

Python API: Volume(bytes) (.entries(), .read(path), .check(), .rebuilt_bitmap()), mkfs(),
add_file(), mkdir(), name_hash(). All block layouts follow the AmigaDOS on-disk format (root,
file header, extension, user directory and bitmap blocks; FFS data blocks hold raw data).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import struct
import sys
from pathlib import Path

BS = 512
NBLK = 1760
ADF_SIZE = NBLK * BS
ROOT = 880
HT = 72
T_HEADER, T_LIST = 2, 16
ST_ROOT, ST_USERDIR, ST_FILE = 1, 2, -3 & 0xFFFFFFFF
ST_SOFTLINK, ST_LINKDIR, ST_LINKFILE = 3, 4, -4 & 0xFFFFFFFF
FIBF_DELETE = 1                       # protection bit 0 set: delete not allowed
EPOCH = dt.date(1978, 1, 1)


def be32(b, o: int) -> int:
    return struct.unpack_from(">I", b, o)[0]


def put32(b: bytearray, o: int, v: int):
    struct.pack_into(">I", b, o, v & 0xFFFFFFFF)


def block_sum(b) -> int:
    return sum(struct.unpack(">128I", bytes(b))) & 0xFFFFFFFF


def fix_sum(b: bytearray, off: int = 20):
    put32(b, off, 0)
    put32(b, off, -block_sum(b))


def name_hash(name: str) -> int:
    """The non-international hash of DOS\\0 / DOS\\1 (ASCII upper case only)."""
    h = len(name)
    for c in name:
        o = ord(c)
        if 97 <= o <= 122:
            o -= 32
        h = (h * 13 + o) & 0x7FF
    return h % HT


def upper(name: str) -> str:
    return "".join(chr(ord(c) - 32) if "a" <= c <= "z" else c for c in name)


def amiga_date(d: dt.datetime) -> tuple[int, int, int]:
    days = (d.date() - EPOCH).days
    return days, d.hour * 60 + d.minute, d.second * 50


def bstr(b: bytes, off: int) -> str:
    return bytes(b[off + 1:off + 1 + min(b[off], 30)]).decode("latin-1")


class FFSError(Exception):
    pass


# ------------------------------------------------------------------------------- reading
class Volume:
    def __init__(self, data: bytes):
        if len(data) != ADF_SIZE:
            raise FFSError(f"not a DD ADF: {len(data)} bytes")
        self.d = bytearray(data)

    def blk(self, n: int) -> bytearray:
        if not 0 <= n < NBLK:
            raise FFSError(f"block {n} out of range")
        return self.d[n * BS:(n + 1) * BS]

    def put(self, n: int, b: bytes):
        self.d[n * BS:(n + 1) * BS] = b

    @property
    def root(self) -> bytearray:
        return self.blk(ROOT)

    def label(self) -> str:
        return bstr(self.root, 432)

    def bm_blocks(self) -> list[int]:
        r = self.root
        return [be32(r, 316 + 4 * i) for i in range(25) if be32(r, 316 + 4 * i)]

    def free_set(self) -> set[int]:
        out = set()
        bms = self.bm_blocks()
        for blk in range(2, NBLK):
            i = blk - 2
            page, bit = divmod(i, 127 * 32)
            if page >= len(bms):
                continue
            w, b = divmod(bit, 32)
            if be32(self.blk(bms[page]), 4 + 4 * w) >> b & 1:
                out.add(blk)
        return out

    def chain(self, dirblk: int):
        """(slot, header block) of every entry of a directory, in hash-table order."""
        d = self.blk(dirblk)
        for slot in range(HT):
            h, seen = be32(d, 24 + 4 * slot), 0
            while h:
                yield slot, h
                seen += 1
                if seen > NBLK:
                    raise FFSError(f"hash chain loop in directory {dirblk} slot {slot}")
                h = be32(self.blk(h), 496)

    def file_blocks(self, hdr: int) -> tuple[list[int], list[int]]:
        """(data blocks in order, extension blocks) of a file header."""
        data, ext = [], []
        b, seen = hdr, 0
        while b:
            if not 2 <= b < NBLK:
                raise FFSError(f"file {hdr}: extension block {b} out of range")
            hb = self.blk(b)
            n = be32(hb, 8)
            data += [be32(hb, 24 + 4 * (71 - i)) for i in range(min(n, 72))]
            b = be32(hb, 504)
            if b:
                ext.append(b)
            seen += 1
            if seen > NBLK:
                raise FFSError(f"extension loop in file {hdr}")
        return data, ext

    def entries(self, dirblk: int = ROOT, prefix: str = "") -> list[dict]:
        out = []
        for slot, h in self.chain(dirblk):
            hb = self.blk(h)
            name = bstr(hb, 432)
            st = be32(hb, 508)
            e = {"path": prefix + name, "block": h, "slot": slot, "sec_type": st if st < 0x80000000 else st - (1 << 32),
                 "protect": be32(hb, 320), "date": [be32(hb, 420), be32(hb, 424), be32(hb, 428)]}
            if st == ST_FILE:
                e["size"] = be32(hb, 324)
                e["data"], e["ext"] = self.file_blocks(h)
            out.append(e)
            if st == ST_USERDIR:
                out += self.entries(h, prefix + name + "/")
        return out

    def find(self, path: str, dirblk: int = ROOT) -> int | None:
        parts = [p for p in path.split("/") if p]
        for i, p in enumerate(parts):
            for _, h in self.chain(dirblk):
                if upper(bstr(self.blk(h), 432)) == upper(p):
                    dirblk = h
                    break
            else:
                return None
        return dirblk

    def read(self, path: str) -> bytes:
        h = self.find(path)
        if h is None:
            raise FFSError(f"{path}: not found")
        hb = self.blk(h)
        if be32(hb, 508) != ST_FILE:
            raise FFSError(f"{path}: not a file")
        size = be32(hb, 324)
        data, _ = self.file_blocks(h)
        return b"".join(bytes(self.blk(b)) for b in data)[:size]

    # ------------------------------------------------------------------- checking
    def structure(self) -> tuple[dict[int, str], list[str]]:
        """Every block the structure uses -> its role, and the errors found walking it."""
        errs: list[str] = []
        used: dict[int, str] = {}

        def own(b: int, role: str):
            if not 2 <= b < NBLK:
                errs.append(f"{role}: block {b} out of range")
                return False
            if b in used:
                errs.append(f"block {b} used twice: {used[b]} and {role}")
                return False
            used[b] = role
            return True

        r = self.root
        if be32(r, 0) != T_HEADER or be32(r, 508) != ST_ROOT or be32(r, 12) != HT:
            errs.append("root block: wrong type, secondary type or hash table size")
        if block_sum(r):
            errs.append("root block: bad checksum")
        own(ROOT, "root")
        for bm in self.bm_blocks():
            if own(bm, "bitmap") and block_sum(self.blk(bm)):
                errs.append(f"bitmap block {bm}: bad checksum")
        if be32(r, 416):
            errs.append("root: bitmap extension block set (not expected on DD)")

        def walk(dirblk: int, path: str):
            try:
                ents = list(self.chain(dirblk))
            except FFSError as e:
                errs.append(str(e))
                return
            for slot, h in ents:
                if not 2 <= h < NBLK:
                    errs.append(f"{path}: entry block {h} out of range")
                    continue
                hb = self.blk(h)
                name = bstr(hb, 432)
                where = f"{path}{name} (block {h})"
                if block_sum(hb):
                    errs.append(f"{where}: bad checksum")
                if be32(hb, 0) != T_HEADER or be32(hb, 4) != h:
                    errs.append(f"{where}: wrong type or own key")
                if be32(hb, 500) != dirblk:
                    errs.append(f"{where}: parent {be32(hb, 500)}, expected {dirblk}")
                if name_hash(name) != slot:
                    errs.append(f"{where}: in hash slot {slot}, its name hashes to {name_hash(name)}")
                st = be32(hb, 508)
                if not own(h, f"header {path}{name}"):
                    continue
                if st == ST_USERDIR:
                    walk(h, f"{path}{name}/")
                elif st == ST_FILE:
                    size = be32(hb, 324)
                    try:
                        data, ext = self.file_blocks(h)
                    except FFSError as e:
                        errs.append(str(e))
                        continue
                    if len(data) != (size + BS - 1) // BS:
                        errs.append(f"{where}: {len(data)} data blocks for {size} bytes")
                    if data and be32(hb, 16) != data[0]:
                        errs.append(f"{where}: first_data {be32(hb, 16)} is not the first data block {data[0]}")
                    if be32(hb, 8) > 72:
                        errs.append(f"{where}: high_seq {be32(hb, 8)} > 72")
                    for i, x in enumerate(ext):
                        xb = self.blk(x)
                        if block_sum(xb) or be32(xb, 0) != T_LIST or be32(xb, 4) != x or be32(xb, 500) != h \
                                or be32(xb, 508) != ST_FILE:
                            errs.append(f"{where}: extension block {x} bad (checksum, type, key or parent)")
                        own(x, f"extension {i} of {path}{name}")
                    for i, x in enumerate(data):
                        own(x, f"data {i} of {path}{name}")
                elif st in (ST_SOFTLINK, ST_LINKDIR, ST_LINKFILE):
                    pass
                else:
                    errs.append(f"{where}: unknown secondary type {st:#x}")
        walk(ROOT, "")
        return used, errs

    def rebuilt_bitmap(self, tail: int = 0) -> dict[int, bytes]:
        """The bitmap block(s) an AmigaOS validation writes: a block is free (bit = 1) unless
        the directory structure uses it. `tail` = bits for blocks past the disk's end (0)."""
        used, _ = self.structure()
        out = {}
        bms = self.bm_blocks() or [ROOT + 1]
        for p, bm in enumerate(bms):
            b = bytearray(BS)
            for w in range(127):
                v = 0
                for bit in range(32):
                    blk = 2 + (p * 127 + w) * 32 + bit
                    free = (blk not in used) if blk < NBLK else bool(tail)
                    v |= int(free) << bit
                put32(b, 4 + 4 * w, v)
            put32(b, 0, 0)
            put32(b, 0, -block_sum(b))
            out[bm] = bytes(b)
        return out

    def check(self) -> dict:
        errs = []
        bb = self.d[:1024]
        if bb[:4] != b"DOS\x01":
            errs.append(f"boot block: not 'DOS\\1' (Fast File System) but {bytes(bb[:4])!r}")
        used, e2 = self.structure()
        errs += e2
        bm_valid = be32(self.root, 312) == 0xFFFFFFFF
        free = self.free_set()
        wrong_used = sorted(b for b in range(2, NBLK) if b in free and b in used)
        wrong_free = sorted(b for b in range(2, NBLK) if b not in free and b not in used)
        if wrong_used:
            errs.append(f"bitmap marks {len(wrong_used)} used blocks free: {wrong_used[:12]}")
        if wrong_free:
            errs.append(f"bitmap marks {len(wrong_free)} blocks used that nothing owns: {wrong_free[:12]}")
        # bits past the disk's last block mean nothing: AmigaOS 3.1's validator sets the spare
        # bits of the last long and leaves the rest of the block as its buffer held it (seen in
        # the emulator, docs/bench.md 7), so only blocks 2-1759 are compared
        rebuilt = self.rebuilt_bitmap()
        tail_same = all(bytes(self.blk(bm)) == b for bm, b in rebuilt.items())
        try:
            files = [{k: v for k, v in e.items() if k not in ("data", "ext")} |
                     ({"data_blocks": len(e["data"]), "ext_blocks": len(e["ext"])} if "data" in e else {})
                     for e in self.entries()]
        except FFSError as e:
            files = []
            errs.append(f"listing failed: {e}")
        return {"ok": not errs, "errors": errs, "label": self.label(), "bm_valid": bm_valid,
                "used": len(used), "free": len(free), "blocks": NBLK - 2,
                "bitmap_equals_rebuilt": not (wrong_used or wrong_free), "bitmap_tail_as_ours": tail_same,
                "files": files}


# ------------------------------------------------------------------------------- writing
def _alloc(v: Volume, free: set[int], n: int, start: int = ROOT) -> list[int]:
    """n free blocks, searching upwards from `start` and wrapping (as FFS does near the root)."""
    order = list(range(start, NBLK)) + list(range(2, start))
    got = [b for b in order if b in free][:n]
    if len(got) < n:
        raise FFSError(f"disk full: {n} blocks wanted, {len(free)} free")
    for b in got:
        free.discard(b)
    return got


def _write_bitmap(v: Volume, free: set[int]):
    bm = v.bm_blocks()[0]
    b = bytearray(BS)
    for blk in range(2, NBLK):
        if blk in free:
            i = blk - 2
            o = 4 + 4 * (i // 32)
            put32(b, o, be32(b, o) | (1 << (i % 32)))
    put32(b, 0, 0)
    put32(b, 0, -block_sum(b))
    v.put(bm, b)


def _touch_root(v: Volume, when: dt.datetime):
    r = v.root
    days, mins, ticks = amiga_date(when)
    for o in (420, 472):
        put32(r, o, days)
        put32(r, o + 4, mins)
        put32(r, o + 8, ticks)
    fix_sum(r)
    v.put(ROOT, r)


def mkfs(label: str, when: dt.datetime, boot: bytes | None = None) -> Volume:
    """An empty DOS\\1 disk: boot block (`boot`, 1,024 bytes, or a non-bootable 'DOS\\1'),
    root block 880, bitmap block 881."""
    v = Volume(bytes(ADF_SIZE))
    bb = bytearray(boot if boot is not None else b"DOS\x01".ljust(1024, b"\0"))
    v.d[:1024] = bb
    r = bytearray(BS)
    put32(r, 0, T_HEADER)
    put32(r, 12, HT)
    put32(r, 312, 0xFFFFFFFF)
    put32(r, 316, ROOT + 1)
    days, mins, ticks = amiga_date(when)
    for o in (420, 472, 484):
        put32(r, o, days)
        put32(r, o + 4, mins)
        put32(r, o + 8, ticks)
    r[432] = len(label)
    r[433:433 + len(label)] = label.encode("ascii")
    put32(r, 508, ST_ROOT)
    fix_sum(r)
    v.put(ROOT, r)
    free = set(range(2, NBLK)) - {ROOT, ROOT + 1}
    _write_bitmap(v, free)
    return v


def _link(v: Volume, parent: int, hdr: int, name: str):
    pb = v.blk(parent)
    slot = name_hash(name)
    hb = v.blk(hdr)
    put32(hb, 496, be32(pb, 24 + 4 * slot))      # at the head of the chain
    fix_sum(hb)
    v.put(hdr, hb)
    put32(pb, 24 + 4 * slot, hdr)
    fix_sum(pb)
    v.put(parent, pb)


def add_file(v: Volume, name: str, data: bytes, when: dt.datetime, parent: int = ROOT,
             data_blocks: list[int] | None = None, protect: int = 0) -> dict:
    """A file (FFS: raw data blocks, extension blocks for more than 72). `data_blocks`
    places the data; header and extension blocks are taken from the free blocks."""
    if v.find(name, parent) is not None:
        raise FFSError(f"{name} exists")
    free = v.free_set()
    n = (len(data) + BS - 1) // BS
    if data_blocks is None:
        data_blocks = _alloc(v, free, n)
    else:
        if len(data_blocks) != n or any(b not in free for b in data_blocks):
            raise FFSError(f"{name}: data blocks not free or not {n}")
        free -= set(data_blocks)
    nx = max(0, (n - 1) // 72)
    hdr, *exts = _alloc(v, free, 1 + nx)
    days, mins, ticks = amiga_date(when)
    groups = [data_blocks[i:i + 72] for i in range(0, max(n, 1), 72)] or [[]]
    for gi, (blk, grp) in enumerate(zip([hdr] + exts, groups)):
        b = bytearray(BS)
        put32(b, 0, T_HEADER if gi == 0 else T_LIST)
        put32(b, 4, blk)
        put32(b, 8, len(grp))
        if gi == 0:
            put32(b, 16, data_blocks[0] if data_blocks else 0)
        for i, x in enumerate(grp):
            put32(b, 24 + 4 * (71 - i), x)
        if gi == 0:
            put32(b, 320, protect)
            put32(b, 324, len(data))
            put32(b, 420, days)
            put32(b, 424, mins)
            put32(b, 428, ticks)
            b[432] = len(name)
            b[433:433 + len(name)] = name.encode("ascii")
            put32(b, 500, parent)
        else:
            put32(b, 500, hdr)
        put32(b, 504, exts[gi] if gi < len(exts) else 0)
        put32(b, 508, ST_FILE)
        fix_sum(b)
        v.put(blk, b)
    for i, x in enumerate(data_blocks):
        v.put(x, data[i * BS:(i + 1) * BS].ljust(BS, b"\0"))
    _link(v, parent, hdr, name)
    _write_bitmap(v, free)
    _touch_root(v, when)
    return {"name": name, "header": hdr, "ext": exts, "data": data_blocks}


def mkdir(v: Volume, name: str, when: dt.datetime, parent: int = ROOT) -> int:
    free = v.free_set()
    (blk,) = _alloc(v, free, 1)
    b = bytearray(BS)
    put32(b, 0, T_HEADER)
    put32(b, 4, blk)
    days, mins, ticks = amiga_date(when)
    put32(b, 420, days)
    put32(b, 424, mins)
    put32(b, 428, ticks)
    b[432] = len(name)
    b[433:433 + len(name)] = name.encode("ascii")
    put32(b, 500, parent)
    put32(b, 508, ST_USERDIR)
    fix_sum(b)
    v.put(blk, b)
    _link(v, parent, blk, name)
    _write_bitmap(v, free)
    _touch_root(v, when)
    return blk


def set_bmflag(v: Volume, valid: bool):
    r = v.root
    put32(r, 312, 0xFFFFFFFF if valid else 0)
    fix_sum(r)
    v.put(ROOT, r)


# ------------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("adf")
    p = sub.add_parser("cat")
    p.add_argument("adf")
    p.add_argument("path")
    p.add_argument("-o", "--out")
    p = sub.add_parser("check")
    p.add_argument("adf")
    p.add_argument("--json")
    p = sub.add_parser("setbm")
    p.add_argument("adf")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--invalid", action="store_true")
    g.add_argument("--valid", action="store_true")
    p.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    v = Volume(Path(a.adf).read_bytes())
    if a.cmd == "list":
        print(f"volume {v.label()}  free {len(v.free_set())} of {NBLK - 2} blocks  "
              f"bitmap {'valid' if be32(v.root, 312) == 0xFFFFFFFF else 'INVALID'}")
        for e in v.entries():
            kind = {ST_USERDIR: "dir"}.get(e["sec_type"] & 0xFFFFFFFF, "")
            print(f"  {e['path']:<32} {kind or e.get('size', ''):>8}  prot {e['protect']:02x}  "
                  f"header {e['block']}" + (f"  data {len(e['data'])} blocks {e['data'][:1]}..{e['data'][-1:]}"
                                            if e.get("data") else ""))
        return 0
    if a.cmd == "cat":
        data = v.read(a.path)
        if a.out:
            Path(a.out).write_bytes(data)
        else:
            sys.stdout.buffer.write(data)
        return 0
    if a.cmd == "check":
        res = v.check()
        if a.json:
            Path(a.json).write_text(json.dumps(res, indent=1) + "\n")
        print(f"{'OK' if res['ok'] else 'FAIL'}: {a.adf}: {res['used']} blocks used, {res['free']} free, "
              f"bitmap {'valid' if res['bm_valid'] else 'not valid'}, rebuilt bitmap "
              f"{'equal' if res['bitmap_equals_rebuilt'] else 'DIFFERENT'}")
        for e in res["errors"]:
            print("  " + e)
        return 0 if res["ok"] else 1
    if a.cmd == "setbm":
        set_bmflag(v, bool(a.valid))
        Path(a.out).write_bytes(v.d)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
