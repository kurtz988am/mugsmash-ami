"""lpic.py: MUG.PIC, the loading picture's file on disk 1 (session 35). art/loading.png (320 x 256, 64 colours, an
indexed PNG; art/README.md) -> the area's first PIC_RAW bytes (src/hal/lpic.i): the copper list at PIC_COP (FMODE 0,
DDF $38-$D0 and the window $2C81-$2CC1 as er_on's list, 6 planes, BPLCON2 KILLEHB, the 64 colours in 24 bits by
BPLCON3's banks and LOCT, colours 64-255 for the bar's two extra planes (64-127 and 192-255 the band's bar colour,
128-191 black: the ring), the sprites on a zero long, the border black), copper no-ops to the bar's slot PIC_BSLOT (an
END until er_on writes the bar: src/hal/load.s er_pb), the bar's dark ring (the 8th plane's PIC_MROWS rows at PIC_MASK),
'LPIC' at PIC_MAGIC, then the 6 planes one after the other. They are packed by
ZX0 (tools/bin/zx0, format v2; Shrinkler until session 36: deferred 289) behind their stage, src/boot/lpic.s, assembled here. tools/build/diskset.py calls build() for
disk 1: its bootblock reads the file first (boot.s LPIC); the WHDLoad slave (src/whd/mug.s) loads it from data/.

  lpic.py build OUT.PIC [--png PNG]   the file; prints its bytes, the packed and the raw bytes
  lpic.py raw OUT.BIN [--png PNG]     the area's unpacked bytes (proofs compare chip RAM at PIC_AREA with them)
  lpic.py mock OUT.PNG [--fill N]     the picture as shown with the bar N of its 22 fill bytes full (a model, no Amiga)
"""
import argparse, re, struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BIN = ROOT / "tools/bin"
VASM = BIN / "vasmm68k_mot"
ZX0 = BIN / "zx0"
ZX0_SRC = ROOT / "tools/src-ext/unzx0_68000"
PNG = ROOT / "art/loading.png"
CACHE = ROOT / "build/diskset_cache"     # session 45: kept between visits by the web builder (tools/web/site.py PERSIST)
COP_NOP = 0x01FE0000          # a copper MOVE to NO-OP ($1FE)
COP_END = 0xFFFFFFFE
BAR_RGB = (255, 255, 255)     # load.s: the band's bar colour ($0FFF); the ring black


def consts() -> dict:
    """lpic.i's equates as ints (each a number or an expression of earlier ones)."""
    c = {}
    for ln in (ROOT / "src/hal/lpic.i").read_text().splitlines():
        m = re.match(r"(\w+)\s*=\s*([^;]+)", ln)
        if m:
            c[m.group(1)] = int(eval(m.group(2).strip().replace("$", "0x"), {"__builtins__": {}}, dict(c)))
    return c


def picture(png: Path):
    """-> (indices [256, 320] uint8, palette [(r, g, b)] x 64)."""
    import numpy as np
    from PIL import Image
    im = Image.open(png)
    if im.mode != "P" or im.size != (320, 256):
        sys.exit(f"lpic: {png}: an indexed 320 x 256 PNG is needed (got {im.mode} {im.size})")
    idx = np.array(im, dtype=np.uint8)
    if int(idx.max()) > 63:
        sys.exit(f"lpic: {png}: colour index {int(idx.max())} > 63")
    pal = list(im.getpalette()[:192])
    pal += [0] * (192 - len(pal))
    return idx, [tuple(pal[3 * i:3 * i + 3]) for i in range(64)]


def copper(c: dict, pal: list) -> list:
    cop = []

    def mv(reg: int, val: int):
        cop.append(((reg & 0x1FE) << 16) | (val & 0xFFFF))
    mv(0x1FC, 0x0000)                                   # FMODE 0 (as er_on's list)
    mv(0x100, 0x6201)                                   # BPLCON0: 6 planes, COLOR, ECSENA
    mv(0x102, 0x0000)                                   # BPLCON1
    mv(0x104, 0x0200)                                   # BPLCON2: KILLEHB (64 colours, not extra half-brite)
    mv(0x10C, 0x0011)                                   # BPLCON4 (as er_on's list)
    for reg, val in ((0x08E, 0x2C81), (0x090, 0x2CC1), (0x092, 0x0038), (0x094, 0x00D0), (0x108, 0), (0x10A, 0)):
        mv(reg, val)                                    # the window, the fetch, the modulos
    for p in range(6):
        a = c["PIC_PLANES"] + p * c["PIC_PLSZ"]
        mv(0x0E0 + 4 * p, a >> 16)
        mv(0x0E2 + 4 * p, a)
    for s in range(8):                                  # sprites: a zero long (their DMA is off too)
        mv(0x120 + 4 * s, c["PIC_ZERO"] >> 16)
        mv(0x122 + 4 * s, c["PIC_ZERO"])
    for bank in range(2):
        for lo in (0, 1):
            mv(0x106, (bank << 13) | 0x0C20 | (lo << 9))    # BPLCON3: the bank, LOCT for the low nibbles, BRDRBLNK
            sh = 0 if lo else 4
            for i in range(32):
                r, g, b = pal[32 * bank + i]
                mv(0x180 + 2 * i, (((r >> sh) & 15) << 8) | (((g >> sh) & 15) << 4) | ((b >> sh) & 15))
    for bank in range(2, 8):                            # the bar's planes 7 / 8 (er_pb): 64-127, 192-255 the bar's
        mv(0x106, (bank << 13) | 0x0C20)                # colour, 128-191 the ring's; LOCT off: both nibbles
        v = 0x0FFF if bank in (2, 3, 6, 7) else 0x0000
        for i in range(32):
            mv(0x180 + 2 * i, v)
    mv(0x106, 0x0C20)                                   # bank 0, LOCT off
    if len(cop) * 4 > c["PIC_BSLOT"] or c["PIC_BSLOT"] + 4 * c["PIC_BSLOTN"] > c["PIC_INT"] - c["PIC_AREA"]:
        sys.exit(f"lpic: the copper list ({len(cop) * 4} bytes) reaches PIC_BSLOT")
    cop += [COP_NOP] * (c["PIC_BSLOT"] // 4 - len(cop))
    return cop + [COP_END]


def bar_frame(c: dict, fill: int = 0):
    """-> [8, 320] bool: load.s ld_bclr's frame (+ ld_bar's first `fill` bytes of 22): the 7th plane's rows."""
    import numpy as np
    b = np.zeros((8, 320), bool)
    x0 = 8 * c["PIC_BX"]
    b[0, x0 + 8:x0 + 8 * (c["PIC_BW"] - 1)] = True     # the top and bottom: bytes 1 .. BW-2
    b[7] = b[0]
    b[:, x0 + 7] = True                                 # the sides: the pixel before, the pixel after
    b[:, x0 + 8 * (c["PIC_BW"] - 1)] = True
    b[1:7, x0 + 8:x0 + 8 + 8 * fill] = True
    return b


def ring(c: dict):
    """-> [PIC_MROWS, 320] bool: the 8th plane: one pixel round the frame, outside and inside (the bar covers it)."""
    import numpy as np
    f = np.zeros((10, 322), bool)
    f[1:9, 1:321] = bar_frame(c)
    d = f.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            d |= np.roll(np.roll(f, dy, 0), dx, 1)
    return (d & ~f)[:, 1:321]


def area(png: Path = PNG) -> bytes:
    import numpy as np
    c = consts()
    idx, pal = picture(png)
    cop = copper(c, pal)
    hs = c["PIC_PLANES"] - c["PIC_AREA"]
    head = bytearray(struct.pack(f">{len(cop)}I", *cop)).ljust(hs, b"\0")
    mo = c["PIC_MASK"] - c["PIC_AREA"]
    mk = np.packbits(ring(c).astype(np.uint8), axis=1).tobytes()
    if mo < len(cop) * 4 or mo + len(mk) > c["PIC_ZERO"] - c["PIC_AREA"]:
        sys.exit("lpic: the ring's rows overlap the list or PIC_ZERO")
    head[mo:mo + len(mk)] = mk
    m = c["PIC_MAGIC"] - c["PIC_AREA"]
    head[m:m + 4] = b"LPIC"
    planes = b"".join(np.packbits(((idx >> p) & 1).astype(np.uint8), axis=1).tobytes() for p in range(6))
    raw = bytes(head) + planes
    if len(raw) != c["PIC_RAW"]:
        sys.exit(f"lpic: {len(raw)} bytes, lpic.i's PIC_RAW {c['PIC_RAW']}")
    return raw


def zx0(raw: bytes) -> bytes:
    """raw -> tools/bin/zx0 -f's output, kept in CACHE by the SHA-1 of the options, zx0's own bytes and the raw bytes
    (session 45, deferred 293: the pack took 77 s of a second build in the web builder). Packed in files of its own and
    published by a rename, as diskset.py's shrink()."""
    import hashlib, os
    sums = ROOT / "tools/wasm/SHA256SUMS"         # zx0.wasm's identity: in the web builder tools/bin/zx0 is an empty stub
    h = hashlib.sha1(b"zx0 -f\0" + ZX0.read_bytes() + b"\0" + (sums.read_bytes() if sums.is_file() else b"") + b"\0"
                     + raw).hexdigest()
    p = CACHE / f"lpic_{h}.zx0"
    if not p.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        i, o = (CACHE / f"lpic_{h}.{os.getpid()}-{os.urandom(3).hex()}.{x}" for x in ("raw", "zx0"))
        i.write_bytes(raw)
        try:
            subprocess.run([str(ZX0), "-f", str(i), str(o)], check=True, capture_output=True)
        finally:
            i.unlink(missing_ok=True)
        o.replace(p)
    return p.read_bytes()


def build(out: Path, png: Path = PNG, pack=None) -> dict:
    """pack: raw -> ZX0 (format v2) bytes, else tools/bin/zx0 here (session 36, deferred 289: ZX0 replaced Shrinkler,
    whose unpack before the picture took 2-4 s in PUAE and about 18 s on a TF1260)."""
    raw = area(png)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        if pack is None:
            (t / "lpic.zx0").write_bytes(zx0(raw))
        else:
            (t / "lpic.zx0").write_bytes(pack(raw))
        packed = (t / "lpic.zx0").stat().st_size
        subprocess.run([str(VASM), "-Fbin", "-m68000", "-quiet", "-I", str(ROOT / "src/hal"), "-I", str(ZX0_SRC),
                        "-I", str(t), "-o", str(out), str(ROOT / "src/boot/lpic.s")], check=True, cwd=ROOT)
    n = out.stat().st_size
    return {"bytes": n, "packed": packed, "raw": len(raw), "code": n - packed}


def mock(out: Path, png: Path, fill: int):
    import numpy as np
    from PIL import Image
    c = consts()
    idx, pal = picture(png)
    rgb = np.array(pal, np.uint8)[idx]
    y = c["PIC_BARY"] - 1
    rg = ring(c)
    bar = np.zeros_like(rg)
    bar[1:9] = bar_frame(c, fill)
    sl = rgb[y:y + c["PIC_MROWS"]]
    sl[rg & ~bar] = (0, 0, 0)
    sl[bar] = BAR_RGB
    Image.fromarray(rgb).save(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "raw", "mock"])
    ap.add_argument("out")
    ap.add_argument("--png", default=str(PNG))
    ap.add_argument("--fill", type=int, default=11)
    a = ap.parse_args(argv)
    if a.cmd == "mock":
        mock(Path(a.out), Path(a.png), a.fill)
        return 0
    if a.cmd == "raw":
        Path(a.out).write_bytes(area(Path(a.png)))
        return 0
    r = build(Path(a.out), Path(a.png))
    print(f"{a.out}: {r['bytes']:,} B (packed {r['packed']:,} of {r['raw']:,} raw; the stage {r['code']} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
