#!/usr/bin/env python3
"""M6-5's bank fill, the host model (docs/m6-design.md 1.19, 1.20): the spec the 68k fill (src/hal/bank.s) must match.

  tools/.venv/bin/python tools/build/bankfill.py [--set build/diskset] [--out build/m7/opt/m28/bank] [--jobs 6]

From M6-4's product set (tools/build/diskset.py: files/<name>.raw = 128-B tiles, files/U_<u>.DIR.raw, manifest.json)
each unit's bank is built in the form A8 (decision 71: ZX0 with offsets 8 and 16, tools/build/zq.py) as the 68k
fill does: the unit's files in its directory's order, each file's taken tiles in order (bitmap files: the marked
ones), every block at an even address (an odd block gets a 0 pad byte); the block table (a long per block index:
its address), the length table (a byte per block index: its even length / 2), the page table of each set (a long
per 64 tile numbers, 0 = absent) and its pages (64 words of block index, $FFFF = absent; MST1 v2, m2api.i SD_*).

Segments (session 28): the bank fills the chip store regions in ADDRESS order, S4 ($057700), S1 after the store
directory's header and its extension (SD_EXT bytes at MAP_STORE_DIR), S2, S3, then the fast bank (FBANK bytes);
next fit: a block that does not fit a segment's tail opens the next segment (a block never straddles a segment's
end). Address order makes the kept files' old address order their memory order.

Keep (decision 73): at a unit change the files both units hold whole (no bitmap: flags bit 0 clear in both, the
same tile count) keep their blocks: in their old address order each kept block moves down to the next fit (never
upward: the move is a forward copy), then the new files' blocks follow; the block table maps the new unit's indexes
to wherever the blocks lie. The 68k reads the blocks' lengths from the length table.

The CRC form the 68k payload reports (zlib's CRC-32): BANK = the segments' bytes [base, base + fill) in segment
order; TABLE = the block table's longs, a fast address written FAST_TAG + its offset from the fast bank's base;
DIR = the canonical directory: 'MST1', version.w 2, flags.w 0, sprite pages.w, tile pages.w, blocks.w twice (the
extension's +32 / +34), then per set per page its 128 bytes, or 4 zero bytes for an absent page (0 in the table).

Checks: every distinct block decodes (stores.unzx0_68k, gfx_unzx0's model) to its tile and ends within it; every
directory parses whole, its tile numbers equal manifest.json's counts; the flag rule for keep equals the name rule
(not SMALL_*); after every unit change of the chains the bank holds, for every block index, the fresh fill's block.
Writes OUT/bankfill.txt and OUT/bankfill.json (sizes, fills per segment, the CRCs per unit and per unit change).
"""
import argparse
import concurrent.futures as cf
import json
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/build"))
import m2map  # noqa: E402
import stores  # noqa: E402
import zq  # noqa: E402

SEG_NAMES = ("S4", "S1", "S2", "S3")   # address order; then the fast bank
SD_EXT = 64                     # the store directory's header (SD_SIZE 32) and its extension (32) at S1's start
FAST_TAG = 0x80000000           # the CRC form of a fast address: FAST_TAG + its offset from the fast bank's base
SND_TOP = 0x22000               # session 30 (deferred 239): S3's top bytes for the sound area in a bank build
FBANK = 0x30000 + SND_TOP       # the fast bank (192 KB + SND_TOP; 160 KB before deferred 253: S3's top moved to it): load.s BA_FBSZ
ZQ_MAXB = 160                   # the 68k packs straight into a segment's tail only when this much is left
RD, UP, PK = 21.03e3, 65e3, 0.97e-3   # tl_file B/s (1.18), Shrinkler B/s out (1.15), A8 s a block (1.17)
CHAINS = [["A", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "E", "A", "S1"]] + \
         [[f"S{i}", "A"] for i in range(1, 8)]


def segments():
    R = {r.name: r for r in list(m2map.REGIONS) + list(getattr(m2map, "SUBREGIONS", []))}
    segs = []
    for n in SEG_NAMES:
        b, s = R[n].start, R[n].size
        if n == "S1":
            b, s = b + SD_EXT, s - SD_EXT
        if n == "S3":
            s -= SND_TOP
        segs.append((b, s))
    return segs + [(FAST_TAG, FBANK)]


def snd_pieces():
    """deferred 239: the bank build's sound area (m2.py SND_SET = the first piece's address): the HAL's chip copy past
    its first 64 bytes and PFDATA up to 1 KB under the boot stack (the fast build's vacated pieces, m2.py SND_PIECES),
    S3's top SND_TOP bytes (the bank's S3 segment ends below them)."""
    R = {r.name: r for r in m2map.REGIONS}
    hal, pf, s3 = R["HAL"], R["PFDATA"], R["S3"]
    return [(hal.start + 64, hal.size - 64), (pf.start, m2map.GAME["BOOT_STACK"] - 1024 - pf.start),
            (s3.start + s3.size - SND_TOP, SND_TOP)]


def parse_udir(b: bytes):
    if b[:4] != b"UDIR":
        raise ValueError("not a unit directory")
    ver, nf, nb, sp, bp, _ = struct.unpack_from(">HHHHHH", b, 4)
    o, files = 16, []
    for _ in range(nf):
        fid, nt, fl = struct.unpack_from(">IHH", b, o)
        o += 8
        files.append([fid, nt, fl, None])
    for f in files:
        if f[2] & 1:
            n = (f[1] + 15) // 16 * 2
            bits = b[o:o + n]
            o += n
            f[3] = [i for i in range(f[1]) if bits[i >> 3] & (0x80 >> (i & 7))]
        else:
            f[3] = list(range(f[1]))
    sets = []
    for npg in (sp, bp):
        bits = b[o:o + 8 * npg]
        o += 8 * npg
        nums = [c for c in range(64 * npg) if bits[c >> 3] & (0x80 >> (c & 7))]
        deltas = struct.unpack_from(f">{len(nums)}H", b, o)
        o += 2 * len(nums)
        m, prev = {}, 0
        for c, d in zip(nums, deltas):
            prev = (prev + d) & 0xFFFF
            m[c] = prev
        sets.append((npg, m))
    if o != len(b) or sum(len(f[3]) for f in files) != nb or ver != 1:
        raise ValueError(f"directory: parsed {o} of {len(b)} bytes, version {ver}")
    return files, nb, sets


def pack_check(tile: bytes):
    blk = zq.pack(tile, zq.OFFS_A8)[0]
    out, end = stores.unzx0_68k(blk + bytes(8), 0)
    return blk, (bytes(out[:128]) == tile and end <= len(blk))


def dir_canon(nb: int, sets) -> bytes:
    (sp, _), (bp, _) = sets
    out = bytearray(b"MST1" + struct.pack(">HHHHHH", 2, 0, sp, bp, nb, nb))
    for npg, m in sets:
        for p in range(npg):
            e = [m.get(64 * p + i, 0xFFFF) for i in range(64)]
            out += bytes(4) if all(x == 0xFFFF for x in e) else struct.pack(">64H", *e)
    return bytes(out)


def directory_bytes(npg: int, m: dict) -> int:
    return 4 * npg + 128 * len({c >> 6 for c in m})


class Bank:
    """The 68k fill's memory: the segments as byte arrays, the block / length tables, the unit's file list."""

    def __init__(self, U, blkof):
        self.U, self.blkof, self.segs = U, blkof, segments()
        self.mem = [bytearray(s) for _, s in self.segs]
        self.unit, self.table, self.lens, self.flist = None, [], [], []

    def seg_of(self, a):
        for i, (b, s) in enumerate(self.segs):
            if b <= a < b + s:
                return i, a - b
        raise ValueError(f"address {a:08X} in no segment")

    def place(self, L):
        while self.cur[1] + L > self.segs[self.cur[0]][1]:
            self.fill[self.cur[0]] = self.cur[1]
            self.cur = [self.cur[0] + 1, 0]
            if self.cur[0] == len(self.segs):
                raise ValueError("the bank passes the fast bank")
        i, o = self.cur
        self.cur[1] += L
        return i, o

    def put(self, b):
        L = (len(b) + 1) & ~1
        i, o = self.place(L)
        self.mem[i][o:o + L] = b + bytes(L - len(b))
        return self.segs[i][0] + o, L

    def fill_unit(self, u, keep):
        d = self.U[u]
        old = {f[0]: f for f in self.flist} if keep and self.unit else {}
        self.fill, self.cur = [0] * len(self.segs), [0, 0]
        table, lens, kept, k = [None] * d["nb"], [None] * d["nb"], [], 0
        flist = []
        for fid, nt, fl, take in d["files"]:
            o = old.get(fid)
            if o and not (fl & 1) and not (o[2] & 1) and o[1] == len(take):
                kept.append((self.table[o[3]], fid, o[3], k, len(take)))
            flist.append((fid, len(take), fl, k))
            k += len(take)
        moved = 0
        for _a, _fid, ok, nk, cnt in sorted(kept):
            for j in range(cnt):
                i, so = self.seg_of(self.table[ok + j])
                L = 2 * self.lens[ok + j]
                b = bytes(self.mem[i][so:so + L])
                di, do = self.place(L)
                if (di, do) != (i, so):
                    moved += L
                self.mem[di][do:do + L] = b
                table[nk + j], lens[nk + j] = self.segs[di][0] + do, L // 2
        keptf = {x[1] for x in kept}
        newf, nbl = [], 0
        for (fid, nt, fl, take), (_f, _c, _fl, nk) in zip(d["files"], flist):
            if fid in keptf:
                continue
            newf.append(fid)
            for j, t in enumerate(take):
                a, L = self.put(self.blkof(fid, t))
                table[nk + j], lens[nk + j] = a, L // 2
                nbl += 1
        self.fill[self.cur[0]] = self.cur[1]
        self.unit, self.table, self.lens, self.flist = u, table, lens, flist
        return {"kept": len(kept), "keptf": keptf, "moved": moved, "newf": newf, "new_blocks": nbl}

    def crcs(self):
        bank = 0
        for i, f in enumerate(self.fill):
            bank = zlib.crc32(self.mem[i][:f], bank)
        d = self.U[self.unit]
        return {"bank": bank, "table": zlib.crc32(struct.pack(f">{len(self.table)}I", *self.table)),
                "dir": zlib.crc32(dir_canon(d["nb"], d["sets"])), "fills": list(self.fill), "nb": d["nb"]}

    def block_at(self, k):
        i, o = self.seg_of(self.table[k])
        return bytes(self.mem[i][o:o + 2 * self.lens[k]])


def load(S: Path, jobs: int):
    man = json.loads((S / "manifest.json").read_text())
    name_of = {int(v["id"], 16): n for n, v in man["files"].items()}
    raw = {n: (S / "files" / f"{n}.raw").read_bytes() for n in man["files"]}
    U = {}
    for u in man["units"]:
        files, nb, sets = parse_udir((S / "files" / f"U_{u}.DIR.raw").read_bytes())
        U[u] = {"files": [(fid, nt, fl, take) for fid, nt, fl, take in files], "nb": nb, "sets": sets,
                "bank": [(name_of[fid], i) for fid, nt, fl, take in files for i in take]}
    tiles = sorted({raw[n][128 * i:128 * i + 128] for u in U for n, i in U[u]["bank"]})
    with cf.ProcessPoolExecutor(jobs) as ex:
        res = list(ex.map(pack_check, tiles, chunksize=256))
    blk = {t: r[0] for t, r in zip(tiles, res)}
    bad = sum(1 for r in res if not r[1])

    def blkof(fid, t):
        return blk[raw[name_of[fid]][128 * t:128 * t + 128]]
    return man, name_of, U, blk, blkof, bad


def simulate(steps, S=ROOT / "build/diskset", jobs=6, loaded=None):
    """steps: [(unit, keep)] -> [the CRC form after each step]: the expectation of the 68k payload's records."""
    man, name_of, U, blk, blkof, bad = loaded or load(S, jobs)
    bk, out = Bank(U, blkof), []
    for u, keep in steps:
        w = bk.fill_unit(u, keep)
        out.append({"unit": u, "keep": keep, **bk.crcs(), "kept": w["kept"], "moved": w["moved"],
                    "new_blocks": w["new_blocks"]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="build/diskset")
    ap.add_argument("--out", default="build/m7/opt/m28/bank")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    S, O = ROOT / a.set, ROOT / a.out
    O.mkdir(parents=True, exist_ok=True)
    L0 = load(S, a.jobs)
    man, name_of, U, blk, blkof, bad_dec = L0
    maxb = max(len(b) for b in blk.values())
    segs = segments()
    L, J = [], {"units": {}, "changes": [], "bad_decode": bad_dec, "distinct_blocks": len(blk), "max_block": maxb,
                "segments": [[b, s] for b, s in segs], "fast_tag": FAST_TAG}
    L.append("# M6-5's bank fill, host model in segment form (tools/build/bankfill.py; session 28; MEASURED on M6-4's set)")
    L.append(f"distinct tiles packed {len(blk)}, A8 bytes {sum(len(b) for b in blk.values())}, largest block {maxb} B "
             f"(ZQ_MAXB {ZQ_MAXB}); decode by gfx_unzx0's model: {len(blk) - bad_dec} exact, {bad_dec} wrong")
    L.append("segments: " + ", ".join(f"{n} ${b:06X} {s}" for n, (b, s) in zip(SEG_NAMES + ('F',), segs)))
    L.append("unit | blocks | fill per segment S4 S1 S2 S3 F (B) | fast KB | table B | dir B | spr / bg | CRC bank table dir | check")
    flag_rule_ok = True
    for u, d in U.items():
        bk = Bank(U, blkof)
        bk.fill_unit(u, False)
        c = bk.crcs()
        (sp, ms), (bp, mb) = d["sets"]
        mu = man["units"][u]
        ok = (len(ms), len(mb)) == (mu["spr_numbers"], mu["bg_numbers"]) and d["nb"] == mu["blocks"] and \
            all(b < d["nb"] for b in list(ms.values()) + list(mb.values())) and \
            all(bk.block_at(k) [:len(blkof(fid, t))] == blkof(fid, t)
                for k, (fid, t) in enumerate((fid, t) for fid, nt, fl, take in d["files"] for t in take))
        for fid, nt, fl, take in d["files"]:
            if bool(fl & 1) != name_of[fid].startswith("SMALL_"):
                flag_rule_ok = False
        dirb = directory_bytes(sp, ms) + directory_bytes(bp, mb) + SD_EXT
        J["units"][u] = {**c, "dir_bytes": dirb, "ok": ok}
        L.append(f"{u:3} | {d['nb']:6} | {' '.join(f'{f:6}' for f in c['fills'])} | {c['fills'][4] / 1024:5.1f} | "
                 f"{4 * d['nb']:6} | {dirb:6} | {len(ms)} / {len(mb)} | {c['bank']:08X} {c['table']:08X} {c['dir']:08X} | "
                 f"{'PASS' if ok else 'FAIL'}")
    L.append("")
    L.append("unit change (keep) | kept files / KB moved | new files: packed KB, raw KB, blocks | EST. s: read, cpu, "
             "overlapped | CRC bank table dir | bank = fresh")
    seen = set()
    for ch in CHAINS:
        bk = Bank(U, blkof)
        for j, u in enumerate(ch):
            pu = bk.unit
            w = bk.fill_unit(u, j > 0)
            if j == 0:
                continue
            fr = Bank(U, blkof)
            fr.fill_unit(u, False)
            same = all(bk.block_at(k) == fr.block_at(k) for k in range(U[u]["nb"]))
            c = bk.crcs()
            names = [name_of[f] for f in w["newf"]]
            npk = sum(man["files"][n]["packed"] for n in names)
            nraw = sum(man["files"][n]["raw"] for n in names)
            r, cp = npk / RD, nraw / UP + w["new_blocks"] * PK
            if (pu, u) in seen:
                continue
            seen.add((pu, u))
            J["changes"].append({"from": pu, "to": u, **c, "kept": w["kept"], "moved": w["moved"], "new_files": len(names),
                                 "packed": npk, "raw": nraw, "blocks": w["new_blocks"], "read_s": r, "cpu_s": cp,
                                 "same": same})
            L.append(f"{pu:>3} -> {u:3} | {w['kept']:2} / {w['moved'] / 1024:6.1f} | {len(names):2}: {npk / 1e3:6.1f}, "
                     f"{nraw / 1e3:7.1f}, {w['new_blocks']:5} | {r:5.1f}, {cp:5.1f}, {max(r, cp):5.1f} | "
                     f"{c['bank']:08X} {c['table']:08X} {c['dir']:08X} | {'PASS' if same else 'FAIL'}")
    ok = bad_dec == 0 and maxb <= ZQ_MAXB - 2 and flag_rule_ok and all(v["ok"] for v in J["units"].values()) and \
        all(c["same"] for c in J["changes"])
    L.append("")
    L.append(f"keep's flag rule (bitmap flag) = the name rule (SMALL_*): {flag_rule_ok}")
    L.append(f"RESULT: {'PASS' if ok else 'FAIL'}")
    (O / "bankfill.txt").write_text("\n".join(L) + "\n")
    (O / "bankfill.json").write_text(json.dumps(J, indent=1))
    print("\n".join(L))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
