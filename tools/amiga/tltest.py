#!/usr/bin/env python3
"""M6-3: the trackloader's test disks and their PUAE run (src/hal/tl.s, src/test/tlt.s; docs/m6-design.md 1.12).

  tltest.py build OUT [--fault TRACK]   the test program and three DOS\\1 ADFs, each with the file table
      (the TOC, version 2, src/hal/tl.s) from block 2 and every file's data blocks contiguous:
        tl1.adf  the boot disk (DF0): the split-read bootblock (src/boot/boot.s -DSPLIT_READ), TLTEST.BIN,
                 two files of pseudo-random bytes filling the rest of both halves
        tl2.adf  DF1: disk 2 of the test set, three pseudo-random files
        tl3.adf  swapped into DF0 after phase 2: disk 3, seventy files (its table spans three blocks): twelve
                 of odd sizes (1 byte to 300,001) and 58 small ones, packed so that files share tracks, on both
                 sides of the root block; each found again by its id (tl_find), and an absent id refused
      --fault TRACK (default 41; 0: none): the first read of that track loses sector 5 (TL_FAULT)
  tltest.py hwbuild OUT / hwrun OUT [--model a1200]: the stock A1200's loader floppies (src/test/tlhw.s; decision 62)
  tltest.py run OUT [--model a1200] [--name RUN]   boots tl1 with tl2 in DF1 (PUAE's floppy multidrive),
      swaps tl3 into DF0 when phase 2 is done; compares each phase's buffer with the ADFs' bytes (every
      sector) and phase 4's files with ffs.py's reading of tl3 / tl2; OUT/RUN.json; exit 1 on a failure
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "amiga"))
import adf  # noqa: E402
import ffs  # noqa: E402

VASM = ROOT / "tools" / "bin" / "vasmm68k_mot"
WHEN = dt.datetime(2026, 12, 11, 12, 0, 0)
LOADADDR, RES, BUF_A, BUF_B = 0x8000, 0xC000, 0x20000, 0x100000
DISKB = ffs.NBLK * ffs.BS
TOC_BLOCK, TOC_BLOCKS = 2, 4
TOC_MAX = (TOC_BLOCKS * 512 - 32) // 16      # 126 files (deferred 232)
SET_ID = 0x544C5331                      # 'TLS1'
FAULT_SECTOR = 5


def nblk(n: int) -> int:
    return (n + ffs.BS - 1) // ffs.BS


def file_sum(data: bytes) -> int:
    """The TOC's sum (tl.s tl_sum): the whole longs added, then each of the last 0-3 bytes added."""
    n = len(data) & ~3
    return (sum(struct.unpack(f">{n // 4}I", data[:n])) + sum(data[n:])) & 0xFFFFFFFF


def toc_blocks(n_files: int) -> int:
    return (32 + 16 * n_files + 511) // 512


def file_id(name: str) -> int:
    """A file's id in the table: the CRC-32 of its name (a file on several disks has the same name and content
    there, L4, so the same id); never 0 (tl_find's test asks for id 0 as the absent one)."""
    i = zlib.crc32(name.encode("ascii")) & 0xFFFFFFFF
    if not i:
        raise ValueError(f"{name}: id 0")
    return i


def make_toc(set_id: int, disk_no: int, n_disks: int, files: list[tuple[str, int, bytes]]) -> bytes:
    """The file table src/hal/tl.s reads from block 2 (version 2): files = (name, first block, data)."""
    if len(files) > TOC_MAX:
        raise ValueError(f"{len(files)} files: the table holds {TOC_MAX}")
    nb = toc_blocks(len(files))
    ids = [file_id(n) for n, _, _ in files]
    if len(set(ids)) != len(ids):
        raise ValueError("two files with one id")
    b = bytearray(512 * nb)
    b[0:4] = b"MUGT"
    struct.pack_into(">HHIHHH", b, 4, 2, len(files), set_id, disk_no, n_disks, nb)
    for i, (name, first, data) in enumerate(files):
        struct.pack_into(">IIII", b, 32 + 16 * i, ids[i], first, len(data), file_sum(data))
    struct.pack_into(">I", b, 28, -sum(struct.unpack(f">{128 * nb}I", b)) & 0xFFFFFFFF)
    return bytes(b)


def make_disk(label: str, boot: bytes | None, disk_no: int, lo: list[tuple[str, bytes]],
              hi: list[tuple[str, bytes]]) -> tuple[bytes, list[tuple[str, int, bytes]]]:
    """A DOS\\1 disk: the TOC from block 2, the `lo` files' data after it up to the root, the `hi` files'
    after the root, the bitmap and the header room (headers and extension blocks go from the root upward)."""
    v = ffs.mkfs(label, WHEN, boot)
    nb = toc_blocks(len(lo) + len(hi))
    files, b = [], TOC_BLOCK + nb
    for name, data in lo:
        files.append((name, b, data))
        b += nblk(len(data))
    if b > ffs.ROOT:
        raise ValueError(f"{label}: the lower half overflows ({b} > {ffs.ROOT})")
    room = 1 + sum(1 + max(0, (nblk(len(d)) - 1) // 72) for _, d in lo + hi)
    b = ffs.ROOT + 2 + room
    for name, data in hi:
        files.append((name, b, data))
        b += nblk(len(data))
    if b > ffs.NBLK:
        raise ValueError(f"{label}: the upper half overflows ({b} > {ffs.NBLK})")
    toc = make_toc(SET_ID, disk_no, 3, files)
    ffs.add_file(v, "DISK.TOC", toc, WHEN, data_blocks=list(range(TOC_BLOCK, TOC_BLOCK + nb)))
    for name, first, data in files:
        ffs.add_file(v, name, data, WHEN, data_blocks=list(range(first, first + nblk(len(data)))))
    chk = v.check()
    if chk.get("errors"):
        raise ValueError(f"{label}: ffs check: {chk['errors'][:3]}")
    return bytes(v.d), files


def rnd(seed: int, n: int) -> bytes:
    return random.Random(seed).randbytes(n)


def bootblock(out: Path, n_blocks: int) -> bytes:
    """boot.s -DSPLIT_READ with the payload at block 3 (one part) to LOADADDR, entry LOADADDR + 8."""
    bb_bin = out / "boot_split.bin"
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-DSPLIT_READ", "-o", str(bb_bin), "src/boot/boot.s"],
                   check=True, cwd=ROOT)
    bb = bytearray(bb_bin.read_bytes().ljust(1024, b"\0"))
    if len(bb) != 1024 or bb[:4] != b"DOS\x01" or bb[16:20] != b"MUGB":
        raise ValueError("the split bootblock: not 1,024 bytes, or no 'DOS\\1' / 'MUGB'")
    for off, val in ((20, 3 * 512), (24, n_blocks * 512), (28, LOADADDR), (32, LOADADDR + 8), (36, SET_ID),
                     (40, 0), (44, 0)):
        struct.pack_into(">I", bb, off, val)
    struct.pack_into(">I", bb, 4, 0)
    struct.pack_into(">I", bb, 4, adf.bootblock_checksum(bytes(bb)))
    return bytes(bb)


def font_bin(path: Path):
    """96 glyphs (32-127) of 8 x 12 pixels, one byte a line, drawn with PIL's own default bitmap font."""
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.load_default_imagefont() if hasattr(ImageFont, "load_default_imagefont") else ImageFont.load_default()
    g = bytearray()
    for c in range(32, 128):
        im = Image.new("1", (8, 12), 0)
        ImageDraw.Draw(im).text((1, 0), chr(c), font=f, fill=1)
        for y in range(12):
            g.append(sum((1 << (7 - x)) for x in range(8) if im.getpixel((x, y))))
    path.write_bytes(bytes(g))


def build(out: Path, fault: int, src: str = "src/test/tlt.s") -> dict:
    out.mkdir(parents=True, exist_ok=True)
    defs = [f"-DTL_FAULT={fault}", f"-DTL_FSEC={FAULT_SECTOR}"] if fault else []
    font_bin(out / "font.bin")
    prog = out / "tlt.bin"
    subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", *defs, "-I", str(out), "-o", str(prog), src],
                   check=True, cwd=ROOT)
    p = prog.read_bytes()
    if LOADADDR + len(p) > RES:
        raise ValueError(f"tlt.bin ({len(p)} bytes) runs into RES")
    n_p = nblk(len(p))
    boot = bootblock(out, n_p)
    # disk 1: TLTEST.BIN from block 3, then fillers to the root and from the header room to the end
    lo1 = 880 - 3 - n_p
    hdr = lambda nb: 1 + max(0, (nb - 1) // 72)          # noqa: E731 (header + extension blocks, as ffs.add_file)
    hi1 = ffs.NBLK - (ffs.ROOT + 2) - (1 + hdr(n_p) + hdr(lo1))
    while ffs.ROOT + 2 + 1 + hdr(n_p) + hdr(lo1) + hdr(hi1) + hi1 > ffs.NBLK:
        hi1 -= 1
    d1, f1 = make_disk("MUGTL1", boot, 1, [("TLTEST.BIN", p), ("FILL1.DAT", rnd(1, lo1 * 512 - 77))],
                       [("FILL2.DAT", rnd(2, hi1 * 512 - 300))])
    d2, f2 = make_disk("MUGTL2", None, 2, [("A.DAT", rnd(21, 20000)), ("B.DAT", rnd(22, 400000))],
                       [("C.DAT", rnd(23, 420001))])
    sizes = [1, 511, 512, 513, 5631, 5632, 5633, 30001, 100003, 250001]
    small = [(f"H{i:02d}.DAT", rnd(100 + i, 1 + (i * 97) % 500)) for i in range(58)]
    d3, f3 = make_disk("MUGTL3", None, 3, [(f"F{i:02d}.DAT", rnd(30 + i, s)) for i, s in enumerate(sizes)] + small,
                       [("G10.DAT", rnd(50, 77777)), ("G11.DAT", rnd(51, 300001))])
    if f1[0][1] != 3:
        raise ValueError("disk 1: TLTEST.BIN must start at block 3 (the bootblock reads it there)")
    for n, d in (("tl1.adf", d1), ("tl2.adf", d2), ("tl3.adf", d3)):
        (out / n).write_bytes(d)
    man = {"fault": fault, "fault_sector": FAULT_SECTOR, "tlt_bytes": len(p),
           "disks": {k: [(n, b, len(d)) for n, b, d in f] for k, f in (("tl1", f1), ("tl2", f2), ("tl3", f3))}}
    (out / "manifest.json").write_text(json.dumps(man, indent=1))
    return man


def u32(r, o):
    return struct.unpack_from(">I", r, o)[0]


def u16(r, o):
    return struct.unpack_from(">H", r, o)[0]


def sectors_off(got: bytes, want: bytes) -> list[int]:
    return [i for i in range(len(want) // 512) if got[i * 512:(i + 1) * 512] != want[i * 512:(i + 1) * 512]]


def run(out: Path, model: str, name: str, max_frames: int = 30000) -> int:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import emu
    adfs = [out / f"tl{i}.adf" for i in (1, 2, 3)]
    img = [a.read_bytes() for a in adfs]
    man = json.loads((out / "manifest.json").read_text())
    e = emu.Emu(model, adfs, {"puae_floppy_multidrive": "enabled"})
    res: dict = {"model": model, "phases": {}}
    seen, f, ok = 0, 0, True
    while f < max_frames and seen < 4:
        e.run(10)
        f += 10
        r = e.chip_ram()
        if r[RES:RES + 4] != b"TLT1":
            continue
        ph = u16(r, RES + 4)
        if ph <= seen:
            continue
        if ph > seen + 1:
            res["phases"][f"skipped_{seen + 1}"] = f"phase {ph} seen at frame {f}"
            ok = False
        seen = ph
        P = {"frame": f}
        if ph in (1, 2, 3):
            buf, want, rc_o, t0, t1 = {1: (BUF_A, img[0], 36, 8, 12), 2: (BUF_B, img[1], 44, 16, 20),
                                        3: (BUF_A, img[2], 68, 24, 28)}[ph]
            bad = sectors_off(r[buf:buf + DISKB], want)
            frames = (u32(r, RES + t1) - u32(r, RES + t0)) & 0xFFFFFF
            P.update(rc=u32(r, RES + rc_o), tries=u16(r, RES + rc_o + 4), rlast=u16(r, RES + rc_o + 6),
                     sectors_bad=len(bad), first_bad=bad[:5], tod_frames=frames,
                     kb_s=round(DISKB / 1024 / (frames / 50), 2) if frames else None)
            ok &= P["rc"] == 0 and not bad
            P["long_reads"] = r[RES + 0x200:RES + 0x204].hex()
            lg = RES + 0x220 + 64 * (ph - 1)
            P["fail_log"] = ["t%d w%d seen%03X dec%03X" % struct.unpack_from(">4H", r, lg + 8 * i)
                             for i in range(min(P["tries"], 8))]
            if ph == 1:
                P["fault_copies"] = u16(r, RES + 6)
                if man["fault"]:
                    ok &= P["tries"] >= 1 and P["rlast"] == man["fault"] and P["fault_copies"] >= 1
            if ph == 3:
                P.update(mount_rc=u32(r, RES + 52), mounts=u16(r, RES + 56), set=f"{u32(r, RES + 60):08X}",
                         disk=u16(r, RES + 64))
            if ph == 2:
                e.insert_disk(2)                 # tl3 into DF0 (the libretro disk control's drive)
                P["swapped_tl3_at_frame"] = f
        else:
            v3, v2 = ffs.Volume(img[2]), ffs.Volume(img[1])
            files = []
            nf = u16(r, RES + 76)
            for i in range(nf):
                o = RES + 0x400 + 16 * i
                off, rc, nb, tr, fd = u32(r, o), u32(r, o + 4), u32(r, o + 8), u16(r, o + 12), u16(r, o + 14)
                fname, _, ln = man["disks"]["tl3"][i]
                want = v3.read(fname)
                good = rc == 0 and nb == ln and r[BUF_B + off:BUF_B + off + ln] == want and fd == i
                files.append({"file": fname, "bytes": ln, "rc": rc, "tries": tr, "found": fd, "exact": good})
                ok &= good
            o = RES + 84
            off, rc, nb = u32(r, o), u32(r, o + 4), u32(r, o + 8)
            want = v2.read(man["disks"]["tl2"][0][0])
            x = {"mount_rc": u32(r, RES + 80), "rc": rc, "bytes": nb,
                 "exact": rc == 0 and r[BUF_B + off:BUF_B + off + len(want)] == want}
            x["absent_id_rc"] = u32(r, RES + 100)              # tl_find(id 0): TE_NOFILE (10)
            ok &= x["exact"] and len(files) == len(man["disks"]["tl3"]) and x["mount_rc"] == 0
            ok &= x["absent_id_rc"] == 10
            P.update(files_tl3=files, df1_file0=x, tod_frames=(u32(r, RES + 32) - u32(r, RES + 28)) & 0xFFFFFF)
        res["phases"][str(ph)] = P
    res["ok"] = bool(ok and seen == 4)
    res["frames"] = f
    (out / f"{name}.json").write_text(json.dumps(res, indent=1))
    e.save_png(out / f"{name}.png")
    for k, P in res["phases"].items():
        print(k, {a: b for a, b in P.items() if a != "files_tl3"})
        if "files_tl3" in P:
            print("  tl3 files exact:", sum(x["exact"] for x in P["files_tl3"]), "of", len(P["files_tl3"]),
                  "tries", sum(x["tries"] for x in P["files_tl3"]))
    print("RESULT", "PASS" if res["ok"] else "FAIL", "frames", f)
    return 0 if res["ok"] else 1


HW = ["mug_m63_tl1_b.adf", "mug_m63_tl2_b.adf", "mug_m63_tl3_b.adf"]   # new names for every hardware set (FS-UAE's cache)


def hwbuild(out: Path) -> dict:
    """The stock A1200's loader floppies: src/test/tlhw.s on tl1, no planted fault; the ADFs under their hardware names
    and an FS-UAE config (stock A1200, the three disks in its swap list)."""
    m = build(out, 0, "src/test/tlhw.s")
    for i, n in enumerate(HW):
        (out / n).write_bytes((out / f"tl{i + 1}.adf").read_bytes())
    cfg = ["[fs-uae]", "# M6-3 loader floppies (session 25): a stock A1200. Swap to disk 2 and 3 when the screen asks.",
           "amiga_model = A1200", "fast_memory = 0", f"floppy_drive_0 = {out / HW[0]}", "floppy_drive_speed = 100"]
    cfg += [f"floppy_image_{i} = {out / n}" for i, n in enumerate(HW)]
    (out / "mug_m63_tl_b_stock.fs-uae").write_text("\n".join(cfg) + "\n")
    return m


def hwrun(out: Path, model: str, name: str, max_frames: int = 40000) -> int:
    """PUAE: one drive; disk 2 / 3 put into DF0 when the screen asks; the results at RES; OUT/NAME.json, .png."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import emu
    e = emu.Emu(model, [out / n for n in HW], {"puae_floppy_multidrive": "disabled"})
    f, swapped, st = 0, 1, 0
    while f < max_frames and st != 99:
        e.run(25)
        f += 25
        r = e.chip_ram()
        if r[RES:RES + 4] != b"TLH1":
            continue
        st = u16(r, RES + 4)
        if st in (12, 13) and swapped < st - 10:
            e.insert_disk(st - 11)
            swapped = st - 10
            print("swap to disk", swapped, "at frame", f)
    recs = []
    for i in range(4):
        o = RES + 32 + 32 * i
        recs.append(dict(rc=u32(r, o), tries=u16(r, o + 4), long=u16(r, o + 6), frames=u32(r, o + 8), files_ok=u16(r, o + 12),
                         files=u16(r, o + 14), file_rc=u32(r, o + 16), disk=u16(r, o + 28), mounts=u16(r, o + 30),
                         kb_s=round(DISKB / 1024 / (u32(r, o + 8) / 50), 2) if u32(r, o + 8) else None))
    ok = st == 99 and u16(r, RES + 6) == 1 and all(x["rc"] == 0 and x["files_ok"] == x["files"] > 0 for x in recs[:3])
    (out / f"{name}.json").write_text(json.dumps({"model": model, "ok": ok, "frames": f, "records": recs}, indent=1))
    e.save_png(out / f"{name}.png")
    for x in recs:
        print(x)
    print("RESULT", "PASS" if ok else "FAIL", "frames", f)
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("out", type=Path)
    b.add_argument("--fault", type=int, default=41)
    r = sp.add_parser("run")
    r.add_argument("out", type=Path)
    r.add_argument("--model", default="a1200")
    r.add_argument("--name", default="run")
    hb = sp.add_parser("hwbuild")
    hb.add_argument("out", type=Path)
    hr = sp.add_parser("hwrun")
    hr.add_argument("out", type=Path)
    hr.add_argument("--model", default="a1200")
    hr.add_argument("--name", default="hwrun")
    a = ap.parse_args(argv)
    if a.cmd == "hwbuild":
        m = hwbuild(a.out)
        print("tlhw bytes", m["tlt_bytes"])
        return 0
    if a.cmd == "hwrun":
        return hwrun(a.out, a.model, a.name)
    if a.cmd == "build":
        m = build(a.out, a.fault)
        print(json.dumps({k: v for k, v in m.items() if k != "disks"}),
              {k: len(v) for k, v in m["disks"].items()})
        return 0
    return run(a.out, a.model, a.name)


if __name__ == "__main__":
    sys.exit(main())
