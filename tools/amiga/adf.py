#!/usr/bin/env python3
"""ADF writer for non-DOS (trackloader) Amiga DD floppies.

A DD ADF is 80 cylinders x 2 heads x 11 sectors x 512 bytes = 901,120 bytes; the file is the
plain sector dump in (cyl, head, sector) order, so "byte offset" == position in the file.

Disk 1 of a set gets a bootable bootblock (bytes 0..1023): the 1 KB image built from
src/boot/boot.s with its parameter block (offset 16, magic 'MUGB') patched here
(payload disk offset/length/destination/entry, disk-set id) and the checksum recomputed.
Disks 2..N get a non-bootable 1 KB header: 'MUGD', set id, disk number, disk count.
Everything else is raw data at 512-byte aligned offsets, described in a JSON manifest.

Payload format (see src/test/hello.s): 'MUGP', load address (big-endian long), code...
Entry point = load address + 8.

CLI:
  adf.py build --boot build/amiga/boot.bin --payload build/amiga/hello.bin \
               --out build/amiga/hello.adf [--file NAME=PATH[@DISK:OFFSET]]... [--max-disks 3]
      -> hello.adf (or NAME_1.adf, NAME_2.adf ... when the data spills) + NAME.manifest.json
  adf.py info DISK.adf           # verify checksum/headers, print the boot parameters
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

ADF_SIZE = 80 * 2 * 11 * 512          # 901,120
SECTOR = 512
BOOTBLOCK_SIZE = 1024
TRACK_BYTES = 11 * SECTOR             # 5,632 (one head of one cylinder)
PARAM_OFF = 16                        # 'MUGB' parameter block in boot.s
DATA_START = BOOTBLOCK_SIZE           # first byte usable for data on every disk


def bootblock_checksum(bb: bytes) -> int:
    """Kickstart bootblock checksum: ~(sum of the 256 longs with end-around carry), long 1 = 0."""
    assert len(bb) == BOOTBLOCK_SIZE
    s = 0
    for i in range(256):
        if i == 1:
            continue
        s += struct.unpack_from(">I", bb, i * 4)[0]
        if s > 0xFFFFFFFF:
            s = (s & 0xFFFFFFFF) + 1
    return (~s) & 0xFFFFFFFF


def make_bootblock(boot_bin: bytes, offset: int, length: int, dest: int, entry: int,
                   set_id: int) -> bytes:
    if len(boot_bin) > BOOTBLOCK_SIZE:
        raise ValueError(f"bootblock binary is {len(boot_bin)} bytes > 1024")
    bb = bytearray(boot_bin.ljust(BOOTBLOCK_SIZE, b"\0"))
    if bb[0:4] != b"DOS\0" or bb[PARAM_OFF:PARAM_OFF + 4] != b"MUGB":
        raise ValueError("boot binary lacks 'DOS\\0' or the 'MUGB' parameter block at offset 16")
    if offset % SECTOR or length % SECTOR or length <= 0:
        raise ValueError("payload offset/length must be positive multiples of 512")
    struct.pack_into(">IIIII", bb, PARAM_OFF + 4, offset, length, dest, entry, set_id)
    struct.pack_into(">I", bb, 4, 0)
    struct.pack_into(">I", bb, 4, bootblock_checksum(bytes(bb)))
    return bytes(bb)


def data_header(set_id: int, disk_no: int, disk_count: int) -> bytes:
    hdr = bytearray(BOOTBLOCK_SIZE)
    hdr[0:4] = b"MUGD"              # not 'DOS': Kickstart will not try to boot it
    struct.pack_into(">III", hdr, 4, set_id, disk_no, disk_count)
    return bytes(hdr)


def parse_payload(data: bytes) -> tuple[int, int]:
    """Return (load_address, entry) from a 'MUGP' payload header."""
    if data[0:4] != b"MUGP":
        raise ValueError("payload has no 'MUGP' header")
    load = struct.unpack_from(">I", data, 4)[0]
    if load < 0x1000 or load & 1:
        raise ValueError(f"payload load address ${load:X} must be even and >= $1000")
    return load, load + 8


def align(n: int, a: int = SECTOR) -> int:
    return (n + a - 1) // a * a


class DiskSet:
    def __init__(self, max_disks: int = 3):
        self.max_disks = max_disks
        self.disks: list[bytearray] = [bytearray(ADF_SIZE)]
        self.cursor: list[int] = [DATA_START]
        self.used: list[list[tuple[int, int, str]]] = [[]]
        self.entries: list[dict] = []

    def _disk(self, i: int) -> bytearray:
        while len(self.disks) <= i:
            if len(self.disks) >= self.max_disks:
                raise ValueError(f"data does not fit on {self.max_disks} disks")
            self.disks.append(bytearray(ADF_SIZE))
            self.cursor.append(DATA_START)
            self.used.append([])
        return self.disks[i]

    def place(self, name: str, data: bytes, disk: int | None = None, offset: int | None = None):
        size = len(data)
        span = align(size)
        if span > ADF_SIZE - DATA_START:
            raise ValueError(f"{name}: {size} bytes cannot fit on one disk")
        if disk is None:                       # first fit, sequential
            disk = 0
            while True:
                self._disk(disk)
                if self.cursor[disk] + span <= ADF_SIZE:
                    break
                disk += 1
        self._disk(disk)
        if offset is None:
            offset = self.cursor[disk]
        if offset % SECTOR or offset < DATA_START or offset + span > ADF_SIZE:
            raise ValueError(f"{name}: bad offset {offset} on disk {disk + 1}")
        for (a, b, other) in self.used[disk]:
            if offset < b and a < offset + span:
                raise ValueError(f"{name} overlaps {other} on disk {disk + 1}")
        self.disks[disk][offset:offset + size] = data
        self.used[disk].append((offset, offset + span, name))
        self.cursor[disk] = max(self.cursor[disk], offset + span)
        e = {"name": name, "disk": disk + 1, "offset": offset, "size": size, "span": span,
             "track": offset // TRACK_BYTES, "sha1": hashlib.sha1(data).hexdigest()}
        self.entries.append(e)
        return e


def build(boot_path: Path, payload_path: Path, out: Path, files: list[str], max_disks: int,
          set_id: int | None = None) -> dict:
    boot_bin = boot_path.read_bytes()
    payload = payload_path.read_bytes()
    load, entry = parse_payload(payload)
    ds = DiskSet(max_disks)
    pe = ds.place("payload", payload, 0, DATA_START)
    for spec in files:
        name, _, rest = spec.partition("=")
        path, _, where = rest.partition("@")
        disk = off = None
        if where:
            d, _, o = where.partition(":")
            disk = int(d) - 1
            off = int(o, 0) if o else None
        ds.place(name, Path(path).read_bytes(), disk, off)
    if set_id is None:
        h = zlib.crc32(b"".join(bytes(d) for d in ds.disks))
        set_id = h & 0xFFFFFFFF
    n = len(ds.disks)
    ds.disks[0][0:BOOTBLOCK_SIZE] = make_bootblock(boot_bin, DATA_START, pe["span"], load, entry,
                                                   set_id)
    for i in range(1, n):
        ds.disks[i][0:BOOTBLOCK_SIZE] = data_header(set_id, i + 1, n)
    out.parent.mkdir(parents=True, exist_ok=True)
    stem = out.with_suffix("")
    names = [out] if n == 1 else [Path(f"{stem}_{i + 1}.adf") for i in range(n)]
    disks = []
    for i, (p, d) in enumerate(zip(names, ds.disks)):
        p.write_bytes(bytes(d))
        disks.append({"disk": i + 1, "file": p.name, "size": len(d),
                      "used_bytes": ds.cursor[i], "free_bytes": ADF_SIZE - ds.cursor[i],
                      "sha1": hashlib.sha1(d).hexdigest()})
    manifest = {"format": "mugsmash-adf-1", "set_id": f"{set_id:08X}", "disk_count": n,
                "adf_size": ADF_SIZE, "boot": {"payload_offset": DATA_START,
                                               "payload_length": pe["span"],
                                               "load_address": f"${load:06X}",
                                               "entry": f"${entry:06X}"},
                "disks": disks, "entries": ds.entries}
    Path(f"{stem}.manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def info(path: Path) -> dict:
    d = path.read_bytes()
    r = {"file": str(path), "size": len(d), "size_ok": len(d) == ADF_SIZE}
    bb = d[:BOOTBLOCK_SIZE]
    if bb[0:3] == b"DOS":
        stored = struct.unpack_from(">I", bb, 4)[0]
        tmp = bytearray(bb)
        struct.pack_into(">I", tmp, 4, 0)
        r["bootable"] = True
        r["checksum_ok"] = stored == bootblock_checksum(bytes(tmp))
        if bb[PARAM_OFF:PARAM_OFF + 4] == b"MUGB":
            o, ln, dest, ent, sid = struct.unpack_from(">IIIII", bb, PARAM_OFF + 4)
            r["boot"] = {"payload_offset": o, "payload_length": ln, "load_address": f"${dest:06X}",
                         "entry": f"${ent:06X}", "set_id": f"{sid:08X}"}
    elif bb[0:4] == b"MUGD":
        sid, no, cnt = struct.unpack_from(">III", bb, 4)
        r.update(bootable=False, data_disk={"set_id": f"{sid:08X}", "disk": no, "of": cnt})
    else:
        r["bootable"] = False
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--boot", type=Path, required=True)
    b.add_argument("--payload", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--file", action="append", default=[], help="NAME=PATH[@DISK[:OFFSET]]")
    b.add_argument("--max-disks", type=int, default=3)
    b.add_argument("--set-id", type=lambda s: int(s, 0))
    i = sub.add_parser("info")
    i.add_argument("adf", type=Path, nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        m = build(a.boot, a.payload, a.out, a.file, a.max_disks, a.set_id)
        print(json.dumps({k: m[k] for k in ("set_id", "disk_count", "boot")}, indent=1))
        return 0
    ok = True
    for p in a.adf:
        r = info(p)
        print(json.dumps(r, indent=1))
        ok &= r["size_ok"] and r.get("checksum_ok", True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
