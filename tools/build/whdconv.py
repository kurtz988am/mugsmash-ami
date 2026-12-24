"""The WHDLoad install's converter, host side (session 35, item 2 part A; the author's option (b)): the hard-drive install
converts every packed data file once, at install time (src/whd/conv.s, inst/MugConv on the install floppy), so that a
load under WHDLoad only copies (no ShrinklerDecompress, no zq_pack). This tool makes the same files on the host (the
proof's reference) and the list the Amiga tool works from (inst/MugConv.lst, written by whdinst.py).
Kinds come from the set's manifest (made at build time), not from name patterns: a graphics file = a file some unit's
bank takes (manifest units[u].files; checked against every U_<u>.DIR's file table: same ids, same tile counts); every
other data file of the manifest is raw (U_<u>.DIR, SND_<u>.DAT, SI_*); files outside the manifest (MUGW.PRG,
DISK.TOC, ...) are not listed and stay as they are.
Formats (big-endian):
  graphics  'MRW1'.l, tiles.w, 0.w, tiles x one byte (the tile's A8 block length rounded up to even, / 2: bank.s's BK_LEN),
            one 0 byte when tiles is odd, then every tile's A8 block (zq.pack OFFS_A8 = src/hal/zq.s zq_pack, byte-exact)
            in tile order, each followed by a 0 byte when its length is odd (as bank.s's bk_pack pads).
  raw       'MRR1'.l, the raw length.l, the raw (Shrinkler-unpacked) bytes.
List (inst/MugConv.lst): 'MCL1'.l, files.w, 0.w; per file: kind.b (1 graphics, 2 raw), name length.b, packed length.l,
raw length.l, converted length.l, the converted file's CRC-32 (zlib's).l, the name, one 0 byte when the name length is odd.
  whdconv.py conv --pset SET/pset --out DIR [--list L] [--table T]   the converted drawer (DIR must not exist) + table
  whdconv.py list --pset SET/pset --out L                            the list only"""
import argparse, concurrent.futures as cf, json, struct, sys, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bankfill  # noqa: E402  (pack_check: zq.pack OFFS_A8 + the 68k unpacker's round trip; parse_udir)

TAG_G, TAG_R, TAG_L = b"MRW1", b"MRR1", b"MCL1"
K_GFX, K_RAW = 1, 2
LD_RAWMAX = 196608      # src/hal/load.s LD_RAWMAX (diskset.py MAXRAW): the loader's raw buffer
BA_PK = 61440           # src/hal/load.s BA_PK / BA_PK2: the packed buffers
ZQ_MAXB = 160


def kinds(pset: Path):
    """[(kind, name, packed bytes, raw bytes)] for every data file of the manifest, sorted by name."""
    man = json.loads((pset / "manifest.json").read_text())
    F = man["files"]
    gfx = {n for u in man["units"].values() for n in u["files"]}
    for u in man["units"]:
        files = bankfill.parse_udir((pset / "files" / f"U_{u}.DIR.raw").read_bytes())[0]
        ids = {int(F[n]["id"], 16): n for n in F}
        if {ids[fid] for fid, _, _, _ in files} != set(man["units"][u]["files"]):
            sys.exit(f"U_{u}.DIR: its files differ from the manifest's")
        for fid, nt, _, _ in files:
            if F[ids[fid]]["raw"] != 128 * nt:
                sys.exit(f"{ids[fid]}: {F[ids[fid]]['raw']} raw bytes, {nt} tiles in U_{u}.DIR")
    out = []
    for n in sorted(F):
        pk = (pset / "files" / n).read_bytes()
        if len(pk) != F[n]["packed"] or pk[:4] in (TAG_G, TAG_R):
            sys.exit(f"{n}: packed size {len(pk)} (manifest {F[n]['packed']}) or a tag at its start")
        out.append((K_GFX if n in gfx else K_RAW, n, len(pk), F[n]["raw"]))
    return out


def convert(pset: Path, jobs: int = 6):
    """{name: (kind, packed, raw, converted bytes, tiles)}; every A8 block checked by the 68k unpacker's model."""
    ks = kinds(pset)
    raw = {n: (pset / "files" / f"{n}.raw").read_bytes() for _, n, _, _ in ks}
    for k, n, _, r in ks:
        if len(raw[n]) != r:
            sys.exit(f"{n}.raw: {len(raw[n])} bytes, manifest {r}")
    tiles = sorted({raw[n][i:i + 128] for k, n, _, _ in ks if k == K_GFX for i in range(0, len(raw[n]), 128)})
    with cf.ProcessPoolExecutor(jobs) as ex:
        res = list(ex.map(bankfill.pack_check, tiles, chunksize=256))
    if not all(ok for _, ok in res) or max(len(b) for b, _ in res) > ZQ_MAXB:
        sys.exit("an A8 block fails its round trip or passes ZQ_MAXB")
    blk = {t: b for t, (b, _) in zip(tiles, res)}
    conv = {}
    for k, n, pk, r in ks:
        b = raw[n]
        if k == K_RAW:
            conv[n] = (k, pk, r, TAG_R + struct.pack(">I", r) + b, 0)
            continue
        ev = [blk[b[i:i + 128]] for i in range(0, r, 128)]
        ev = [e + b"\0" * (len(e) & 1) for e in ev]
        nt = len(ev)
        head = TAG_G + struct.pack(">HH", nt, 0) + bytes(len(e) // 2 for e in ev) + b"\0" * (nt & 1)
        conv[n] = (k, pk, r, head + b"".join(ev), nt)
    return conv


def list_bytes(conv) -> bytes:
    out = bytearray(TAG_L + struct.pack(">HH", len(conv), 0))
    for n, (k, pk, r, c, _) in sorted(conv.items()):
        nm = n.encode("latin-1")
        if not 0 < len(nm) <= 26:  # the tool appends '.cv' (30-character names)
            sys.exit(f"{n}: name length")
        if len(c) == pk:  # MugConv tells a converted file by its length first
            sys.exit(f"{n}: packed and converted lengths equal")
        out += struct.pack(">BBIIII", k, len(nm), pk, r, len(c), zlib.crc32(c)) + nm + b"\0" * (len(nm) & 1)
    return bytes(out)


def table(conv) -> str:
    def group(n, k):
        if k == K_GFX:
            return "gfx SMALL_" if n.startswith("SMALL_") else "gfx"
        return "U_*.DIR" if n.startswith("U_") else "SND_*.DAT" if n.startswith("SND_") else "SI_*"
    G = {}
    for n, (k, pk, r, c, nt) in conv.items():
        g = G.setdefault(group(n, k), [0, 0, 0, 0, 0, ""])
        g[0] += 1; g[1] += pk; g[2] += r; g[3] += len(c); g[4] += nt
        if len(c) > len(g[5] and conv[g[5]][3] or b""):
            g[5] = n
    L = ["kind (labels for the table only) | files | packed B | raw B | converted B | tiles | largest converted",
         "--- | --- | --- | --- | --- | --- | ---"]
    for g, (f, pk, r, c, nt, big) in sorted(G.items()):
        L.append(f"{g} | {f} | {pk:,} | {r:,} | {c:,} | {nt:,} | {big} {len(conv[big][3]):,}")
    T = [sum(v[i] for v in G.values()) for i in range(5)]
    L.append(f"total | {T[0]} | {T[1]:,} | {T[2]:,} | {T[3]:,} | {T[4]:,} |")
    big = max(conv, key=lambda n: len(conv[n][3]))
    over = [n for n in conv if len(conv[n][3]) > LD_RAWMAX]
    pk = sorted(n for n in conv if len(conv[n][3]) > BA_PK)
    L.append(f"largest converted: {big} {len(conv[big][3]):,} B; LD_RAWMAX {LD_RAWMAX:,}: "
             + (f"OVER: {', '.join(over)}" if over else "every file fits"))
    L.append(f"converted files over BA_PK ({BA_PK:,} B): {len(pk)}: {', '.join(pk)}")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("conv")
    c.add_argument("--pset", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--list", type=Path)
    c.add_argument("--table", type=Path)
    s = sub.add_parser("list")
    s.add_argument("--pset", type=Path, required=True)
    s.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    conv = convert(a.pset)
    if a.cmd == "list":
        a.out.write_bytes(list_bytes(conv))
        print(f"{a.out}: {len(conv)} files")
        return 0
    if a.out.exists():
        sys.exit(f"exists {a.out}")
    a.out.mkdir(parents=True)
    for n, v in conv.items():
        (a.out / n).write_bytes(v[3])
    if a.list:
        a.list.write_bytes(list_bytes(conv))
    t = table(conv)
    if a.table:
        a.table.write_text(t + "\n")
    print(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
