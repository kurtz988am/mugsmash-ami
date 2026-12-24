"""Amiga .info icons: a writer and a reader for both formats in one file (wi5, session 35).

- The classic part (OS 1.x-3.x DiskObject): a planar image (here 2 planes = the Workbench's first 4 colours) and an
  optional selected image, the default tool, tooltypes, the stack, a drawer's window (DrawerData).
- The OS 3.5 colour part (GlowIcons): an IFF FORM ICON after the classic data: FACE (width, height, flags, aspect)
  and one or two IMAG chunks (palette-mapped pixels, RLE-packed bit streams, an RGB palette, a transparent colour).
  An OS 3.5+ icon.library shows the colour images; older systems show the planar ones.

  icon.py dump FILE.info ...          print the fields (both formats; NewIcons' IM1= tooltypes are named)
  icon.py png FILE.info OUT.png       the images side by side (planar normal, planar selected, colour normal,
                                      colour selected), 3x, on the Workbench's grey
"""
import struct, sys, zlib

WB4 = [(0xAA, 0xAA, 0xAA), (0, 0, 0), (0xFF, 0xFF, 0xFF), (0x66, 0x88, 0xBB)]  # OS 2.x-3.x Workbench pens 0-3
NOPOS = 0x80000000
WBDISK, WBDRAWER, WBTOOL, WBPROJECT = 1, 2, 3, 4


# ---- the classic (planar) part ----------------------------------------------------------------------------------
def planar(px: list, depth: int = 2) -> bytes:
    """An Image struct (20 bytes) + its plane data from rows of pen numbers."""
    h, w = len(px), len(px[0])
    wpr = (w + 15) // 16
    out = bytearray(struct.pack(">hhhhhIBBI", 0, 0, w, h, depth, 1, (1 << depth) - 1, 0, 0))
    for p in range(depth):
        for row in px:
            bits = 0
            for x in range(wpr * 16):
                bits = (bits << 1) | ((row[x] >> p) & 1 if x < w else 0)
            out += bits.to_bytes(wpr * 2, "big")
    return bytes(out)


def _string(s: str) -> bytes:
    b = s.encode("latin-1") + b"\0"
    return struct.pack(">I", len(b)) + b


# ---- the colour (GlowIcon) part --------------------------------------------------------------------------------
def rle_pack(vals: list, depth: int) -> bytes:
    """GlowIcon RLE: a bit stream of 8-bit controls (0..127: n+1 literals; 129..255: the next value 257-n times),
    each value `depth` bits, MSB first, the stream padded to a byte at its end."""
    bits = []

    def put(v, n):
        bits.extend((v >> (n - 1 - i)) & 1 for i in range(n))
    i, n = 0, len(vals)
    while i < n:
        r = 1
        while i + r < n and r < 128 and vals[i + r] == vals[i]:
            r += 1
        if r >= 2:
            put(257 - r, 8), put(vals[i], depth)
            i += r
            continue
        j = i
        while j < n and j - i < 128 and not (j + 1 < n and vals[j + 1] == vals[j]):
            j += 1
        j = max(j, i + 1)
        put(j - i - 1, 8)
        for v in vals[i:j]:
            put(v, depth)
        i = j
    bits += [0] * (-len(bits) % 8)
    return bytes(int("".join(map(str, bits[k:k + 8])), 2) for k in range(0, len(bits), 8))


def rle_unpack(data: bytes, depth: int, count: int) -> list:
    pos, out = 0, []

    def get(n):
        nonlocal pos
        v = 0
        for _ in range(n):
            v = (v << 1) | ((data[pos >> 3] >> (7 - (pos & 7))) & 1)
            pos += 1
        return v
    while len(out) < count:
        c = get(8)
        if c < 128:
            out += [get(depth) for _ in range(c + 1)]
        elif c > 128:
            out += [get(depth)] * (257 - c)
    return out[:count]


def _chunk(cid: bytes, body: bytes) -> bytes:
    return cid + struct.pack(">I", len(body)) + body + (b"\0" if len(body) & 1 else b"")


def glow(images: list, w: int, h: int, frameless: bool = False) -> bytes:
    """FORM ICON: images = [(pixels (rows of colour indices), palette [(r, g, b)], transparent index or None)];
    the second image's palette may be None (it then uses the first's)."""
    pal_max = max(len(p) * 3 for _, p, _ in images if p)
    body = b"ICON" + _chunk(b"FACE", struct.pack(">BBBBH", w - 1, h - 1, 1 if frameless else 0, 0x11, pal_max - 1))
    ncol = len(images[0][1])
    for px, pal, tr in images:
        flat = [v for row in px for v in row]
        assert len(px) == h and all(len(r) == w for r in px) and max(flat) < ncol
        depth = max(1, (ncol - 1).bit_length())
        img = rle_pack(flat, depth)
        raw = bytes(c for rgb in pal for c in rgb) if pal else b""
        hdr = struct.pack(">BBBBBBHH", tr or 0, ncol - 1, (1 if tr is not None else 0) | (2 if pal else 0), 1, 0,
                          depth, len(img) - 1, max(len(raw), 1) - 1)
        body += _chunk(b"IMAG", hdr + img + raw)
    return b"FORM" + struct.pack(">I", len(body)) + body


# ---- the whole .info ----------------------------------------------------------------------------------------------
def diskobject(kind: int, px: list, sel: list | None = None, tool: str | None = None, tooltypes: list | None = None,
               stack: int = 0, colour: list | None = None, drawer_box=(40, 30, 360, 120)) -> bytes:
    """kind WBDRAWER / WBTOOL / WBPROJECT; px / sel: rows of pens 0-3 (the planar images); colour: glow()'s image list
    (the OS 3.5 part, appended). Gadget UserData = 1 (an OS 2.x+ icon; drawers get DrawerData2's 6 bytes)."""
    h, w = len(px), len(px[0])
    gflags = 4 | (2 if sel else 0)  # GFLG_GADGIMAGE (+ GADGHIMAGE: a selected image) else GADGHCOMP
    gad = struct.pack(">IhhhhHHHIIIiIHI", 0, 0, 0, w, h, gflags, 3, 1, 1, 1 if sel else 0, 0, 0, 0, 0, 1)
    do = struct.pack(">HH", 0xE310, 1) + gad + struct.pack(">BBIIIIIIi", kind, 0, 1 if tool else 0,
                                                            1 if tooltypes else 0, NOPOS, NOPOS,
                                                            1 if kind == WBDRAWER else 0, 0, stack)
    assert len(do) == 78
    if kind == WBDRAWER:  # DrawerData: NewWindow (48) + dd_CurrentX / Y
        x, y, ww, wh = drawer_box
        do += struct.pack(">hhhhBBIIIIIIIhhHHH", x, y, ww, wh, 255, 255, 0, 0, 0, 0, 0, 0, 0,
                          90, 40, 0xFFFF, 0xFFFF, 1) + struct.pack(">ii", 0, 0)
    do += planar(px)
    if sel:
        do += planar(sel)
    if tool:
        do += _string(tool)
    if tooltypes:
        do += struct.pack(">I", (len(tooltypes) + 1) * 4) + b"".join(_string(t) for t in tooltypes)
    if kind == WBDRAWER:  # DrawerData2 (UserData 1): dd_Flags 0 (default view), dd_ViewModes 0 (default)
        do += struct.pack(">IH", 0, 0)
    if colour:
        cw, ch = len(colour[0][0][0]), len(colour[0][0])
        do += glow(colour, cw, ch)
    return do


def parse(b: bytes) -> dict:
    """Read a .info back: the classic fields and images (decoded), then any FORM ICON (decoded)."""
    magic, ver = struct.unpack_from(">HH", b, 0)
    (_, _, _, gw, gh, flags, act, gtype, rend, sel, _, _, _, _, ud) = struct.unpack_from(">IhhhhHHHIIIiIHI", b, 4)
    kind, _, tool, tts, cx, cy, ddp, twin, stack = struct.unpack_from(">BBIIIIIIi", b, 48)
    o = 78
    r = {"magic": hex(magic), "version": ver, "gadget": (gw, gh, hex(flags), act, gtype), "userdata": ud,
         "type": kind, "stack": stack, "pos": (hex(cx), hex(cy))}
    if ddp:
        r["drawer"] = struct.unpack_from(">hhhh", b, o)
        o += 56
    r["images"] = []
    for p in (rend, sel):
        if p:
            _, _, iw, ih, dep, _, pick, onoff, _ = struct.unpack_from(">hhhhhIBBI", b, o)
            o += 20
            wpr = (iw + 15) // 16
            px = [[0] * iw for _ in range(ih)]
            pl = 0
            for k in range(dep):
                if pick >> k & 1:
                    for y in range(ih):
                        row = int.from_bytes(b[o + (pl * ih + y) * wpr * 2:o + (pl * ih + y + 1) * wpr * 2], "big")
                        for x in range(iw):
                            px[y][x] |= ((row >> (wpr * 16 - 1 - x)) & 1) << k
                    pl += 1
            o += wpr * 2 * ih * pl
            r["images"].append({"w": iw, "h": ih, "depth": dep, "pick": pick, "px": px})

    def rs(o):
        n = struct.unpack_from(">I", b, o)[0]
        return b[o + 4:o + 4 + n].rstrip(b"\0").decode("latin-1"), o + 4 + n
    if tool:
        r["tool"], o = rs(o)
    if tts:
        n = struct.unpack_from(">I", b, o)[0] // 4 - 1
        o += 4
        r["tooltypes"] = []
        for _ in range(n):
            s, o = rs(o)
            r["tooltypes"].append(s)
    if twin:
        r["toolwindow"], o = rs(o)
    if ddp and ud & 0xFF:
        r["drawerdata2"] = struct.unpack_from(">IH", b, o)
        o += 6
    r["classic_bytes"] = o
    if b[o:o + 4] == b"FORM" and b[o + 8:o + 12] == b"ICON":
        end = o + 8 + struct.unpack_from(">I", b, o + 4)[0]
        q, g = o + 12, {"images": []}
        while q + 8 <= end:
            cid, n = b[q:q + 4], struct.unpack_from(">I", b, q + 4)[0]
            d = b[q + 8:q + 8 + n]
            if cid == b"FACE":
                fw, fh, ff, asp, mp = struct.unpack_from(">BBBBH", d)
                g.update(w=fw + 1, h=fh + 1, flags=ff, aspect=hex(asp), max_palette_bytes=mp + 1)
            elif cid == b"IMAG":
                tr, nc, fl, ifmt, pfmt, dep, nib, npb = struct.unpack_from(">BBBBBBHH", d)
                img = d[10:10 + nib + 1]
                count = g["w"] * g["h"]
                vals = rle_unpack(img, dep, count) if ifmt == 1 else list(img[:count])
                pal = None
                if fl & 2:
                    pd = d[10 + nib + 1:10 + nib + 1 + npb + 1]
                    raw = bytes(rle_unpack(pd, 8, (nc + 1) * 3)) if pfmt == 1 else pd
                    pal = [tuple(raw[i:i + 3]) for i in range(0, (nc + 1) * 3, 3)]
                g["images"].append({"transparent": tr if fl & 1 else None, "colours": nc + 1, "depth": dep,
                                    "image_rle": ifmt, "palette_rle": pfmt, "image_bytes": nib + 1,
                                    "palette": pal, "px": [vals[y * g["w"]:(y + 1) * g["w"]] for y in range(g["h"])]})
            else:
                g.setdefault("other", []).append(cid.decode("latin-1"))
            q += 8 + n + (n & 1)
        r["glow"], o = g, end
    if any(t.startswith("IM1=") for t in r.get("tooltypes", [])):
        r["newicons"] = True
    r["parsed_bytes"], r["file_bytes"] = o, len(b)
    return r


# ---- previews --------------------------------------------------------------------------------------------------
def png(path: str, rows: list):
    """rows of (r, g, b) tuples -> an RGB PNG."""
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\0" + bytes(c for p in row for c in p) for row in rows)

    def ck(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + ck(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + ck(b"IDAT", zlib.compress(raw, 9)) + ck(b"IEND", b""))


def preview_rows(r: dict, scale: int = 3, bg=WB4[0]) -> list:
    """The icon's images side by side: planar (WB4 pens), then the colour ones (transparent = the grey)."""
    tiles = [[[WB4[v & 3] if v < 4 else (255, 0, 255) for v in row] for row in im["px"]] for im in r["images"]]
    g = r.get("glow")
    if g:
        pal0 = g["images"][0]["palette"]
        for im in g["images"]:
            pal = im["palette"] or pal0
            tiles.append([[bg if v == im["transparent"] else pal[v] for v in row] for row in im["px"]])
    gap = 4
    H = max(len(t) for t in tiles) * scale + 2 * gap
    W = sum(len(t[0]) * scale + gap for t in tiles) + gap
    out = [[(0x80, 0x80, 0x80)] * W for _ in range(H)]
    x0 = gap
    for t in tiles:
        for y in range(len(t) * scale):
            for x in range(len(t[0]) * scale):
                out[gap + y][x0 + x] = t[y // scale][x // scale]
        x0 += len(t[0]) * scale + gap
    return out


def preview(r: dict, path: str, scale: int = 3):
    png(path, preview_rows(r, scale))


def sheet(path: str, blocks: list):
    """preview_rows() blocks stacked top to bottom (left-aligned) in one PNG."""
    W = max(len(b[0]) for b in blocks)
    png(path, [row + [(0x80, 0x80, 0x80)] * (W - len(row)) for b in blocks for row in b])


def summary(r: dict) -> str:
    s = (f"type {r['type']} gadget {r['gadget']} userdata {r['userdata']} stack {r['stack']} "
         f"classic images {[(i['w'], i['h'], i['depth'], i['pick']) for i in r['images']]}")
    for k in ("tool", "tooltypes", "toolwindow", "drawer", "drawerdata2", "newicons"):
        if k in r:
            v = r[k]
            if k == "tooltypes":
                v = [t if len(t) < 40 else t[:20] + f"...({len(t)})" for t in v]
            s += f"\n  {k}: {v}"
    g = r.get("glow")
    if g:
        s += (f"\n  FORM ICON: FACE {g['w']}x{g['h']} flags {g['flags']} aspect {g['aspect']} "
              f"maxpal {g['max_palette_bytes']}" + (f" other {g['other']}" if "other" in g else ""))
        for im in g["images"]:
            s += (f"\n   IMAG colours {im['colours']} depth {im['depth']} transparent {im['transparent']} "
                  f"rle {im['image_rle']}/{im['palette_rle']} {im['image_bytes']} B palette "
                  f"{'own' if im['palette'] else 'first'}")
    s += f"\n  bytes: classic {r['classic_bytes']}, parsed {r['parsed_bytes']} of {r['file_bytes']}"
    return s


def main(argv=None) -> int:
    a = argv if argv is not None else sys.argv[1:]
    if a[:1] == ["dump"]:
        for f in a[1:]:
            print(f"{f}:\n  " + summary(parse(open(f, "rb").read())))
        return 0
    if a[:1] == ["png"] and len(a) == 3:
        preview(parse(open(a[1], "rb").read()), a[2])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
