"""The WHDLoad install's icons (tools/build/whdinst.py; tools/amiga/icon.py writes them): every icon in both formats,
a 4-colour planar image (the Workbench's pens 0-3: grey, black, white, blue) and an OS 3.5 colour image (GlowIcon).

- The game's icon (MugSmashers.info): made at build time from the arcade's title (the author's choice, 2026-12-20). It is
  the attract's first still frame after the logo's slide, without sprites, rendered (tools/assets/ref_render.py) from
  the user's ROMs alone: the frame's two tilemaps are two screen records of the program ROM and its colours two of
  the ROM's palettes (TITLE_* below: where, in numbers; deferred 293, decision 154). Until session 42 it was rendered from MAME's
  capture of the attract (build/video/runs/attract/capture.vfr.gz); `check` compares the two (every word of both
  tilemaps, the palettes, the scroll, the icon's crop pixel for pixel). The colour image at rest: the logo on its brick wall, cropped to the logo + WALL_MARGIN pixels,
  shrunk COLOUR_SHRINK times (about 76 x 44, the planar image's size: the size of other WHDLoad icons; hw32's 152 x 87
  in 256 colours did not show on the author's Workbench 3.2) in COLOUR_NCOL colours + grey; selected (clicked): the
  logo alone at the same size, transparent around it. The planar (4-pen) images: the logo alone. Nothing of it is in the repository: no capture, no ROM bytes; only this recipe.
- Install, README and the install drawer: drawn here (a floppy and an arrow into a hard drive; a page; a drawer).

  whdicons.py preview OUTDIR [--capture C.vfr.gz]   every icon's .info and its PNG preview (planar normal / selected,
                                                    colour normal / selected), parsed back; from the ROM, or from a
                                                    capture's frame
  whdicons.py check [--capture C.vfr.gz]            the ROM's title screen against the capture's still title frame
"""
import argparse, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in ("tools", "tools/amiga", "tools/analysis", "tools/assets"):
    sys.path.insert(0, str(ROOT / p))
import icon  # noqa: E402

CAPTURE = ROOT / "build/video/runs/attract/capture.vfr.gz"
SEL_PLANAR = {0: 3, 1: 1, 2: 2, 3: 0}  # selected: the field turns blue, blue parts grey
WALL_MARGIN = 6                          # the colour icon: the wall around the logo, in arcade pixels
COLOUR_SHRINK = 4                        # the colour icon: arcade pixels a side per icon pixel (hw32 W3: 2 was too big)
COLOUR_NCOL = 63                         # the colour icon: its colours besides the Workbench grey (depth 6)
# The title screen once the logo's slide has stopped (frame 508 of the attract's capture), from the program ROM
# (roms.load_regions()["maincpu"]), measured in session 42 against the capture: each layer is one screen record of the
# ROM (5 words: 1, two words not used here, the columns, the rows; then the tile numbers column by column, 0 for an
# empty cell; every attribute 0), placed at a row and column of its 32 x 32 map, the rest of the map empty; the colours
# are two 16-word palettes of the ROM at palette RAM's entries 0x100 (the front layer's palette 0) and 0x200 (the back
# layer's); the scroll registers' effective values in ref_render.VideoState's order. Numbers only: no ROM bytes.
TITLE_LAYERS = {"vram0": (0x478BE, 3, 1), "vram1": (0x4765C, 0, 0)}   # record offset, row, column: the logo, the wall
TITLE_PALETTES = ((0x4A930, 0x100), (0x4A910, 0x200))                  # ROM offset, palette RAM entry
TITLE_SCROLL = (512, 512, 512, 504)                                     # front x, y; back x, y


# ---- the title logo -------------------------------------------------------------------------------------------
def logo_frame(capture: Path = CAPTURE):
    """The first frame after the front layer's scroll moved (the slide) that stays still for 30 frames."""
    import video_capture_io as vio
    moved, prev, still = False, None, 0
    for f in vio.read_capture(capture):
        cells = int((f.vram0[1::2] != 0).sum())
        if prev is not None and cells and f.scroll[:2] != prev:
            moved, still = True, 0
        elif moved and cells:
            still += 1
            if still == 30:
                return f
        prev = f.scroll[:2]
        if f.frame > 3000:
            break
    raise SystemExit(f"whdicons: no still title logo in the first 3000 frames of {capture}")


def title_state(regs: dict):
    """The title screen's video state (ref_render.VideoState, no sprites) from the ROM regions, by TITLE_*."""
    import ref_render as rr
    P = regs["maincpu"]
    layers = {}
    for name, (o, r0, c0) in TITLE_LAYERS.items():
        one, _, _, nc, nr = (int(x) for x in np.frombuffer(P, ">u2", 5, o))
        assert one == 1 and r0 + nr <= 32 and c0 + nc <= 32, ("not a screen record", name, hex(o), one, nc, nr)
        m = np.zeros((32, 32, 2), ">u2")
        m[r0:r0 + nr, c0:c0 + nc, 1] = np.frombuffer(P, ">u2", nc * nr, o + 10).reshape(nc, nr).T
        layers[name] = m.tobytes()
    pal = np.zeros(0x300, ">u2")
    for src, dst in TITLE_PALETTES:
        pal[dst:dst + 16] = np.frombuffer(P, ">u2", 16, src)
    return rr.VideoState(layers["vram0"], layers["vram1"], pal.tobytes(), b"\0" * 0x4000, *TITLE_SCROLL)


def capture_state(capture: Path):
    """(video state, frame number) of the capture's first still title frame (logo_frame), without sprites."""
    import ref_render as rr
    f = logo_frame(capture)
    return rr.VideoState(f.vram0.astype(">u2").tobytes(), f.vram1.astype(">u2").tobytes(),
                         f.pal.astype(">u2").tobytes(), b"\0" * 0x4000, *f.scroll), f.frame


def logo(capture: Path | None = None, margin: int = 0) -> tuple[np.ndarray, np.ndarray, str]:
    """-> (rgb [h, w, 3]: the logo over its wall, mask [h, w]: the logo's pixels, its source), cropped to the logo
    + margin pixels (within the screen); from the ROM's title screen, or from a capture's frame."""
    import gfx, ref_render as rr, roms
    regs = roms.load_regions()
    if capture is None:
        st, src = title_state(regs), "the ROM's title screen"
    else:
        st, n = capture_state(capture)
        src = f"frame {n} of {capture}"
    tiles = {"bgtiles": gfx.decode_bgtiles(regs["bgtiles"]), "sprites": gfx.decode_sprites(regs["sprites"])}
    idx = rr.render_indexed(st, tiles)
    rgb = gfx.xrgb555_to_rgb(gfx.palram_words(st.palram))[idx]
    mask = (idx >= gfx.FG_PAL_BASE) & (idx < gfx.BG_PAL_BASE)
    ys, xs = np.nonzero(mask)
    assert len(ys) > 2000 and xs.max() - xs.min() > 150, ("no logo in", src, len(ys))
    y0, y1 = max(ys.min() - margin, 0), min(ys.max() + 1 + margin, rgb.shape[0])
    x0, x1 = max(xs.min() - margin, 0), min(xs.max() + 1 + margin, rgb.shape[1])
    return rgb[y0:y1, x0:x1], mask[y0:y1, x0:x1], src


def check(capture: Path = CAPTURE) -> int:
    """The ROM's title screen (TITLE_*) against the capture's still title frame: both tilemaps word for word, the
    palettes' 16 words each, the scroll, and the icon's crop (rgb and mask) pixel for pixel."""
    import roms
    a, (b, n) = title_state(roms.load_regions()), capture_state(capture)
    ok = {"vram0": a.vram0 == b.vram0, "vram1": a.vram1 == b.vram1,
          "palettes": all(a.palram[2 * d:2 * d + 32] == b.palram[2 * d:2 * d + 32] for _, d in TITLE_PALETTES),
          "scroll": (a.fg_scrollx, a.fg_scrolly, a.bg_scrollx, a.bg_scrolly) ==
                    (b.fg_scrollx, b.fg_scrolly, b.bg_scrollx, b.bg_scrolly)}
    (r1, m1, _), (r2, m2, _) = logo(None, WALL_MARGIN), logo(capture, WALL_MARGIN)
    ok["crop"] = r1.shape == r2.shape and bool((r1 == r2).all() and (m1 == m2).all())
    print(f"the ROM's title screen against frame {n} of {capture}: "
          + ", ".join(f"{k} {'equal' if v else 'DIFFERENT'}" for k, v in ok.items()))
    return 0 if all(ok.values()) else 1


def shrink(rgb: np.ndarray, mask: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """k x k blocks: a logo pixel where at least half the block is logo, its colour the mean of those pixels."""
    h, w = (rgb.shape[0] + k - 1) // k * k, (rgb.shape[1] + k - 1) // k * k
    r = np.zeros((h, w, 3)); m = np.zeros((h, w))
    r[:rgb.shape[0], :rgb.shape[1]] = rgb * mask[..., None]; m[:mask.shape[0], :mask.shape[1]] = mask
    rb = r.reshape(h // k, k, w // k, k, 3).sum((1, 3)); mb = m.reshape(h // k, k, w // k, k).sum((1, 3))
    out = rb / np.maximum(mb, 1)[..., None]
    return out.round().astype(np.uint8), mb >= (k * k) / 2


def median_cut(cols: np.ndarray, n: int) -> np.ndarray:
    """cols [m, 3] -> a palette [<= n, 3] (median cut, the boxes' means)."""
    boxes = [cols]
    while len(boxes) < n:
        i = max(range(len(boxes)), key=lambda j: (np.ptp(boxes[j], 0).max() if len(boxes[j]) > 1 else -1))
        b = boxes[i]
        if len(b) < 2:
            break
        c = np.ptp(b, 0).argmax()
        b = b[b[:, c].argsort(kind="stable")]  # (stable: equal values in their first order, the same on every
                                                # machine; the default sort's order of ties is its SIMD code's)
        boxes[i:i + 1] = [b[:len(b) // 2], b[len(b) // 2:]]
    return np.array([b.mean(0).round() for b in boxes]).astype(np.uint8)


def indexed(rgb: np.ndarray, mask: np.ndarray, ncol: int = 255) -> tuple[list, list]:
    """-> (rows of indices, 0 = transparent; palette [(r, g, b)], entry 0 = the Workbench grey)."""
    cols = rgb[mask].astype(int)
    uniq = np.unique(cols, axis=0)
    pal = uniq if len(uniq) <= ncol else median_cut(cols, ncol)
    d = ((rgb[..., None, :].astype(int) - pal[None, None].astype(int)) ** 2).sum(-1)
    ix = np.where(mask, d.argmin(-1) + 1, 0)
    return ix.tolist(), [icon.WB4[0]] + [tuple(int(v) for v in c) for c in pal]


def logo_planar(rgb: np.ndarray, mask: np.ndarray) -> list:
    """The 4-pen version: the field grey; the logo's dark outline black, its light fill white, the rest blue."""
    lum = rgb.astype(int) @ np.array([299, 587, 114]) // 1000
    pen = np.where(lum < 60, 1, np.where(lum >= 110, 2, 3))
    return np.where(mask, pen, 0).tolist()


def darker(images: list) -> list:
    """A colour image's selected copy: the same pixels, the palette at 60 %."""
    px, pal, tr = images[0]
    return [(px, [tuple(int(v * 0.6) for v in c) for c in pal], tr)]


# ---- drawn icons ----------------------------------------------------------------------------------------------
# materials: 0 field, 1 outline, 2 light, 3 blue, 4 metal, 5 red, 6 paper shade; planar pens and colour bases
PEN = {0: 0, 1: 1, 2: 2, 3: 3, 4: 2, 5: 1, 6: 0}
BASE = {1: (24, 24, 32), 2: (246, 244, 232), 3: (64, 104, 186), 4: (176, 182, 192), 5: (214, 48, 40),
        6: (200, 196, 182)}


class Canvas:
    def __init__(self, w, h):
        self.w, self.h, self.m = w, h, [[0] * w for _ in range(h)]

    def rect(self, x0, y0, x1, y1, fill, edge=1):
        for y in range(max(0, y0), min(self.h, y1 + 1)):
            for x in range(max(0, x0), min(self.w, x1 + 1)):
                self.m[y][x] = edge if edge is not None and (x in (x0, x1) or y in (y0, y1)) else fill

    def put(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.m[y][x] = c

    def planar(self):
        return [[PEN[v] for v in row] for row in self.m]

    def colour(self):
        """Each material shaded top to bottom (8 steps); 0 transparent."""
        pal, ix, rows = [icon.WB4[0]], {}, []
        for y, row in enumerate(self.m):
            out = []
            for x, v in enumerate(row):
                if v == 0:
                    out.append(0)
                    continue
                s = (y * 8) // self.h if v not in (1,) else 0
                key = (v, s)
                if key not in ix:
                    f = 1.12 - 0.04 * s
                    ix[key] = len(pal)
                    pal.append(tuple(min(255, int(c * f)) for c in BASE[v]))
                out.append(ix[key])
            rows.append(out)
        return [(rows, pal, 0)]


def page(w, h) -> Canvas:
    c = Canvas(w, h)
    x0, y0, x1, y1 = 2, 1, w - 4, h - 2
    f = max(4, h // 5)
    c.rect(x0 + 2, y0 + 2, x1 + 2, y1 + 1, 1, None)  # shadow
    c.rect(x0, y0, x1, y1, 2)
    for i in range(f + 1):  # the folded corner
        for x in range(x1 - f + i, x1 + 1):
            c.put(x, y0 + i, 0)
        c.put(x1 - f + i, y0 + i, 1)
        for x in range(x1 - f, x1 - f + i):
            c.put(x, y0 + i, 6)
    c.rect(x1 - f, y0 + f, x1, y0 + f, 1, None)
    lens = [0.95, 0.8, 0.9, 0.6, 0.85, 0.95, 0.7, 0.9, 0.5]
    for i, y in enumerate(range(y0 + f + 3, y1 - 2, 3)):
        span = int((x1 - x0 - 6) * lens[i % len(lens)])
        for x in range(x0 + 3, x0 + 3 + span):
            c.put(x, y, 3)
    return c


def install(w, h) -> Canvas:
    c = Canvas(w, h)
    s = h - 3  # the floppy: a square
    fx0, fy0 = 1, 1
    c.rect(fx0, fy0, fx0 + s, fy0 + s, 3)
    c.rect(fx0 + s // 4, fy0, fx0 + s * 3 // 4, fy0 + s * 2 // 5, 4)  # the shutter
    c.rect(fx0 + s // 2 + 1, fy0 + 2, fx0 + s // 2 + 3, fy0 + s * 2 // 5 - 2, 1, None)
    c.rect(fx0 + s // 6, fy0 + s // 2, fx0 + s * 5 // 6, fy0 + s - 1, 2)  # the label
    ay = fy0 + s // 2  # the arrow
    ax0, ax1 = fx0 + s + 3, fx0 + s + 3 + max(6, w // 6)
    for x in range(ax0, ax1):
        for d in (-1, 0, 1):
            c.put(x, ay + d, 5)
    for i in range(5):
        for d in range(-4 + i, 5 - i):
            c.put(ax1 + i, ay + d, 5)
    dx0, dx1 = ax1 + 7, w - 2  # the hard drive
    dy0, dy1 = ay - h // 6, ay + h // 6
    c.rect(dx0, dy0, dx1, dy1, 4)
    c.rect(dx0 + 3, ay, dx1 - 8, ay, 1, None)
    c.rect(dx1 - 5, dy1 - 3, dx1 - 3, dy1 - 2, 5, None)
    return c


def drawer(w, h) -> Canvas:
    c = Canvas(w, h)
    c.rect(1, 1, w - 2, h - 2, 2)
    c.rect(1, 1, w - 2, h // 3, 4)
    c.rect(4, h // 3 + 3, w - 5, h - 5, 3)
    c.rect(w // 2 - 6, h // 3 + 6, w // 2 + 6, h // 3 + 8, 1, None)
    return c


def icons(capture: Path | None = None) -> dict:
    """name -> (planar, planar selected, colour images): Mug (the game), Install, README, drawer."""
    rgb, mask, source = logo(capture, WALL_MARGIN)
    out = {}
    wrgb, wm = shrink(rgb, np.ones(mask.shape, bool), COLOUR_SHRINK)   # at rest: the logo on its wall, all opaque
    lrgb, lm = shrink(rgb, mask, COLOUR_SHRINK)                         # selected: the logo alone, the same size
    wm[:] = True                                                # (an odd edge: its half blocks too)
    assert wrgb.shape == lrgb.shape
    wpx, wpal = indexed(wrgb, wm, COLOUR_NCOL)
    lpx, lpal = indexed(lrgb, lm, COLOUR_NCOL)
    ys, xs = np.nonzero(mask)
    t = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    prgb, pm = shrink(rgb[t], mask[t], 4)                       # planar: the logo alone, as before
    pl = logo_planar(prgb, pm)
    out["Mug"] = (pl, [[SEL_PLANAR[v] for v in r] for r in pl], [(wpx, wpal, 0), (lpx, lpal, 0)])
    for name, fn, pw, ph, cw, ch in (("Install", install, 60, 24, 76, 36), ("README", page, 30, 30, 38, 44),
                                     ("drawer", drawer, 46, 22, 48, 30)):
        p, col = fn(pw, ph).planar(), fn(cw, ch).colour()
        out[name] = (p, [[SEL_PLANAR[v] for v in r] for r in p], col + darker(col))
    out["_source"] = source
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview")
    p.add_argument("out")
    p.add_argument("--capture", default=None, help="a capture's frame instead of the ROM's title screen")
    c = sub.add_parser("check")
    c.add_argument("--capture", default=str(CAPTURE))
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return check(Path(a.capture))
    o = Path(a.out)
    o.mkdir(parents=True, exist_ok=True)
    ic = icons(Path(a.capture) if a.capture else None)
    print(f"logo: {ic.pop('_source')}")
    kinds = {"Mug": (icon.WBPROJECT, "WHDLoad"), "Install": (icon.WBPROJECT, "C:IconX"),
             "README": (icon.WBPROJECT, "MultiView"), "drawer": (icon.WBDRAWER, None)}
    blocks = []
    for n, (pl, sel, col) in ic.items():
        k, tool = kinds[n]
        b = icon.diskobject(k, pl, sel, tool, None, 8192 if tool else 0, col)
        r = icon.parse(b)
        assert r["parsed_bytes"] == len(b) and r["images"][0]["px"] == pl and r["glow"]["images"][0]["px"] == col[0][0]
        (o / f"{n}.info").write_bytes(b)
        icon.preview(r, str(o / f"{n}.png"))
        blocks.append(icon.preview_rows(r))
        print(f"{n}.info {len(b)} B: planar {len(pl[0])}x{len(pl)}, colour {r['glow']['w']}x{r['glow']['h']} "
              f"{r['glow']['images'][0]['colours']} colours")
    icon.sheet(str(o / "all.png"), blocks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
