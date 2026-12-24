"""LhA archives for the Amiga (session 34: the WHDLoad installer packed on its floppy): a writer only.
Level-2 headers: OS 'A' (Amiga), the reserved byte 0x20 (as LHa writes it; libarchive needs it: no
protection bits are kept, files unpack as plain rwed), extended headers: the header CRC (0x00), the name (0x01),
the drawer (0x02, 0xFF separators); drawers as -lhd- entries.
Files are packed with -lh5- (LZSS, 8 KB window, matches 3-256, static Huffman blocks as LHa's encoder writes them)
and kept stored (-lh0-) when that is not smaller, as LhA does. Read back with bsdtar (libarchive) and 7z.
  lzh.py c OUT.lha DIR      archive DIR's tree (DIR's own name is the top drawer)"""
import calendar, heapq, struct, sys
from pathlib import Path

NC, NT, NP, CBIT, TBIT, PBIT = 510, 19, 14, 9, 5, 4  # -lh5-: 8 KB window, p codes 0-13
WIN, MAXM, CHAIN, BLOCK = 8191, 256, 64, 32768
CRCT = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0xA001 if _c & 1 else _c >> 1
    CRCT.append(_c)


def crc16(b: bytes, c: int = 0) -> int:
    for x in b:
        c = (c >> 8) ^ CRCT[(c ^ x) & 255]
    return c


class Bits:
    def __init__(self):
        self.b, self.acc, self.n = bytearray(), 0, 0

    def put(self, n: int, v: int):
        self.acc = (self.acc << n) | (v & ((1 << n) - 1))
        self.n += n
        while self.n >= 8:
            self.n -= 8
            self.b.append((self.acc >> self.n) & 255)
        self.acc &= (1 << self.n) - 1

    def done(self) -> bytes:
        if self.n:
            self.b.append((self.acc << (8 - self.n)) & 255)
        return bytes(self.b)


def lz(d: bytes) -> list:
    """Greedy LZSS: a literal (int) or (length, p) with p = distance - 1; matches stay inside the data."""
    out, head, n, i = [], {}, len(d), 0
    while i < n:
        bl = bp = 0
        if i + 2 < n:
            lim = min(MAXM, n - i)
            for j in reversed(head.get(d[i:i + 3], [])[-CHAIN:]):
                if i - j > WIN:
                    break
                if bl and d[j + bl] != d[i + bl]:  # bl < lim here (a match of lim ends the search)
                    continue
                m = 3
                while m < lim and d[j + m] == d[i + m]:
                    m += 1
                if m > bl:
                    bl, bp = m, i - j - 1
                    if m == lim:
                        break
        step = bl if bl >= 3 else 1
        out.append((bl, bp) if bl >= 3 else d[i])
        for t in range(i, min(i + step, n - 2)):
            head.setdefault(d[t:t + 3], []).append(t)
        i += step
    return out


def lengths(freq: list, limit: int = 16) -> list:
    """Huffman code lengths (<= limit, a complete code when 2+ symbols are used)."""
    while True:
        L = [0] * len(freq)
        h = [(f, s, [s]) for s, f in enumerate(freq) if f]
        if len(h) < 2:
            return L
        heapq.heapify(h)
        k = len(freq)
        while len(h) > 1:
            f1, _, a = heapq.heappop(h)
            f2, _, b = heapq.heappop(h)
            for s in a + b:
                L[s] += 1
            heapq.heappush(h, (f1 + f2, k, a + b))
            k += 1
        if max(L) <= limit:
            return L
        freq = [(f + 1) // 2 for f in freq]


def codes(L: list) -> list:
    """Canonical codes: by length, then by symbol (LHa's make_code / make_table)."""
    c, nxt = [0] * len(L), 0
    for ln in range(1, 17):
        for s, l in enumerate(L):
            if l == ln:
                c[s], nxt = nxt, nxt + 1
        nxt <<= 1
    return c


def write_pt(w: Bits, L: list, nbit: int, special: int):
    n = len(L)
    while n and L[n - 1] == 0:
        n -= 1
    w.put(nbit, n)
    i = 0
    while i < n:
        k = L[i]
        i += 1
        w.put(3, k) if k <= 6 else w.put(k - 3, 0xFFFE)
        if i == special:
            while i < 6 and L[i] == 0:
                i += 1
            w.put(2, i - 3)


def tree(w: Bits, freq: list, nbit: int, special: int) -> tuple[list, list]:
    """Write a T or P tree (or the one-symbol form); return (lengths, codes)."""
    used = [s for s, f in enumerate(freq) if f]
    if len(used) < 2:
        w.put(nbit, 0)
        w.put(nbit, used[0] if used else 0)
        return [0] * len(freq), [0] * len(freq)
    L = lengths(freq)
    write_pt(w, L, nbit, special)
    return L, codes(L)


def block(w: Bits, toks: list):
    cf, pf = [0] * NC, [0] * NP
    for t in toks:
        if type(t) is int:
            cf[t] += 1
        else:
            cf[t[0] + 253] += 1
            pf[t[1].bit_length()] += 1
    w.put(16, len(toks))
    used = [s for s, f in enumerate(cf) if f]
    if len(used) < 2:
        w.put(TBIT, 0), w.put(TBIT, 0), w.put(CBIT, 0), w.put(CBIT, used[0])
        cl = cc = [0] * NC
    else:
        cl = lengths(cf)
        n = NC
        while n and cl[n - 1] == 0:
            n -= 1
        seq, i = [], 0  # the C lengths as T symbols (+ extra bits)
        while i < n:
            k = cl[i]
            i += 1
            if k:
                seq.append((k + 2, 0, 0))
                continue
            cnt = 1
            while i < n and cl[i] == 0:
                i, cnt = i + 1, cnt + 1
            if cnt <= 2:
                seq += [(0, 0, 0)] * cnt
            elif cnt <= 18:
                seq.append((1, 4, cnt - 3))
            elif cnt == 19:
                seq += [(0, 0, 0), (1, 4, 15)]
            else:
                seq.append((2, CBIT, cnt - 20))
        tf = [0] * NT
        for s, _, _ in seq:
            tf[s] += 1
        tl, tc = tree(w, tf, TBIT, 3)
        w.put(CBIT, n)
        for s, eb, v in seq:
            w.put(tl[s], tc[s])
            w.put(eb, v)
        cc = codes(cl)
    pl, pc = tree(w, pf, PBIT, -1)
    for t in toks:
        if type(t) is int:
            w.put(cl[t], cc[t])
        else:
            c = t[1].bit_length()
            w.put(cl[t[0] + 253], cc[t[0] + 253])
            w.put(pl[c], pc[c])
            if c > 1:
                w.put(c - 1, t[1])


def lh5(d: bytes) -> bytes:
    toks, w = lz(d), Bits()
    for k in range(0, len(toks), BLOCK):
        block(w, toks[k:k + BLOCK])
    return w.done()


def header(path: str, method: bytes, packed: int, size: int, crc: int, when: int) -> bytes:
    parts = path.rstrip("/").split("/")
    name, drawers = ("", parts) if method == b"-lhd-" else (parts[-1], parts[:-1])
    exts = [(0, b"\0\0")]
    if name:
        exts.append((1, name.encode("latin-1")))
    if drawers:
        exts.append((2, b"".join(p.encode("latin-1") + b"\xff" for p in drawers)))
    for pad in (0, 1):  # a size with a 0 low byte reads as the archive's end: then an MS-DOS attribute (0x40, 0x20)
        h = bytearray(struct.pack("<H5sIIIBBHBH", 0, method, packed, size, when, 0x20, 2, crc, ord("A"), 5))
        for k, (t, b) in enumerate(exts):  # (LHa pads with one byte instead: 7z then misreads the data)
            h += bytes([t]) + b + struct.pack("<H", 3 + len(exts[k + 1][1]) if k + 1 < len(exts) else 0)
        if len(h) & 255:
            break
        exts.append((0x40, b"\x20\0"))
    struct.pack_into("<H", h, 0, len(h))
    struct.pack_into("<H", h, 27, crc16(h))  # 0x00's CRC field (26: its type byte) was 0 while summed
    return bytes(h)


def archive(entries: list, when, method: str = "lh5") -> tuple[bytes, list]:
    """entries: (path, data or None for a drawer); drawers before their files.
    Returns the archive and per entry (path, method, size, packed)."""
    t = calendar.timegm(when.timetuple())
    out, info = bytearray(), []
    for path, data in entries:
        if data is None:
            out += header(path, b"-lhd-", 0, 0, 0, t)
            info.append((path + "/", "lhd", 0, 0))
            continue
        m, body = b"-lh0-", data
        if method == "lh5" and data:
            z = lh5(data)
            if len(z) < len(data):
                m, body = b"-lh5-", z
        out += header(path, m, len(body), len(data), crc16(data), t) + body
        info.append((path, m[1:4].decode(), len(data), len(body)))
    return bytes(out + b"\0"), info


def main(argv=None) -> int:
    import datetime as dt
    a = argv or sys.argv[1:]
    if len(a) != 3 or a[0] != "c":
        print(__doc__)
        return 2
    root = Path(a[2])
    ents = [(root.name, None)]
    for p in sorted(root.rglob("*")):
        rel = f"{root.name}/{p.relative_to(root).as_posix()}"
        ents.append((rel, None if p.is_dir() else p.read_bytes()))
    b, info = archive(ents, dt.datetime(2026, 12, 20, 12, 0))
    Path(a[1]).write_bytes(b)
    for i in info:
        print(*i)
    print(f"{a[1]}: {len(b)} B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
