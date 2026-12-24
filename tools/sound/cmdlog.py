"""M5 T2's reader: the engine's command log (a chip-RAM ring) against what MAME's Z80 received.

Ring (build/perf/m5b/formats.md "command log"), big-endian, at a parameter address:
  +0 u16 'CL' ($434C), +2 u16 N (entries, power of two), +4 u16 write index (next slot), +6 u16 count
  (commands logged in total, saturating at $FFFF); +8 N entries of 4 b: u16 tick (engine tick, 99.875 Hz,
  mod 65536), u8 command, u8 flags (0).

Usage:
  tools/.venv/bin/python tools/sound/cmdlog.py compare DUMP --addr ADDR --zlatch TSV [--mode attract|play]
        [--tol 0.2] [--keep-zero]
  tools/.venv/bin/python tools/sound/cmdlog.py synth --zlatch TSV --out DUMP --addr ADDR [--n 256]
        [--drop K] [--dump-size BYTES]
DUMP = a raw memory image from address 0 (tools/amiga/emu.py --dump: chip RAM). TSV = MAME's
build/sound/log/<run>/zlatch.tsv (frame, time, value: what the Z80 received). Exit 0 = match, 1 = differs.
"""
import argparse, sys
from pathlib import Path

M = Path(__file__).resolve().parents[2]
TICK_HZ = 99.875
MAGIC = 0x434C


def songs():
    """commands that start a song: those with a stream (build/m5/streams/<cmd>.bin)."""
    return {int(p.stem, 16) for p in (M / "build/m5/streams").glob("*.bin")}


def read_zlatch(path):
    out = []
    for ln in Path(path).read_text().splitlines()[1:]:
        fr, t, v = ln.split("\t")
        out.append((float(t), int(v, 16)))
    return out


def read_ring(dump, addr):
    u16 = lambda o: int.from_bytes(dump[o:o + 2], "big")
    if u16(addr) != MAGIC:
        raise SystemExit(f"no ring at ${addr:06X} (magic {u16(addr):04X})")
    n, wi, cnt = u16(addr + 2), u16(addr + 4), u16(addr + 6)
    k = min(cnt, n)
    ents, t0, base = [], None, 0
    for j in range(k):
        o = addr + 8 + 4 * ((wi - k + j) % n)
        tk, c = u16(o), dump[o + 2]
        if t0 is not None and tk < t0:
            base += 65536  # tick wrap
        t0 = tk
        ents.append(((base + tk) / TICK_HZ, c))
    return ents, {"n": n, "count": cnt, "lost": max(0, cnt - n)}


def make_ring(cmds, n, wi_count=None):
    """cmds: [(time s, cmd)] -> ring bytes (the last n kept, as the engine would)."""
    cnt = min(len(cmds), 0xFFFF)
    ring = bytearray(8 + 4 * n)
    ring[0:8] = MAGIC.to_bytes(2, "big") + n.to_bytes(2, "big") + (len(cmds) % n).to_bytes(2, "big") \
        + cnt.to_bytes(2, "big")
    for j, (t, c) in enumerate(cmds):
        o = 8 + 4 * (j % n)
        ring[o:o + 4] = (round(t * TICK_HZ) & 0xFFFF).to_bytes(2, "big") + bytes([c, 0])
    return bytes(ring)


def scenes(seq, sset):
    """split at song commands: [(song or None, {cmd: count})]."""
    out = [[None, {}]]
    for _, c in seq:
        if c in sset:
            out.append([c, {}])
        else:
            out[-1][1][c] = out[-1][1].get(c, 0) + 1
    return out


def compare(got, want, mode, tol, lost=0):
    """got = ring entries, want = MAME's (both filtered). Returns a list of differences."""
    diffs = []
    if lost and len(want) > len(got):  # the ring wrapped: it holds only the tail
        want = want[len(want) - len(got):]
    if mode == "attract":
        for j, ((tg, cg), (tw, cw)) in enumerate(zip(got, want)):
            if cg != cw:
                diffs.append(f"entry {j}: ring {cg:02X} at {tg:.2f} s, MAME {cw:02X} at {tw:.2f} s")
                break
        if len(got) != len(want):
            diffs.append(f"length: ring {len(got)}, MAME {len(want)}")
        if not diffs and got:
            d0 = got[0][0] - want[0][0]
            drift = max(abs((tg - tw) - d0) for (tg, _), (tw, _) in zip(got, want))
            print(f"exact: {len(got)} commands; time drift after alignment max {drift:.3f} s")
        return diffs
    sset = songs()
    sg, sw = scenes(got, sset), scenes(want, sset)
    og, ow = [s for s, _ in sg[1:]], [s for s, _ in sw[1:]]
    if og != ow:
        diffs.append(f"songs: ring {' '.join(f'{c:02X}' for c in og)} / MAME {' '.join(f'{c:02X}' for c in ow)}")
    for k, ((s, cg), (_, cw)) in enumerate(zip(sg, sw)):
        for c in sorted(set(cg) | set(cw)):
            a, b = cg.get(c, 0), cw.get(c, 0)
            if abs(a - b) > max(1, tol * b):
                diffs.append(f"scene {k} (song {s if s is None else f'{s:02X}'}): cmd {c:02X} ring {a}, MAME {b}")
    print(f"play: {len(sw) - 1} songs, {len(sw)} scenes; ring {len(got)} commands, MAME {len(want)}")
    return diffs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["compare", "synth"])
    ap.add_argument("dump", nargs="?")
    ap.add_argument("--addr", type=lambda s: int(s, 0), required=True)
    ap.add_argument("--zlatch", required=True)
    ap.add_argument("--mode", dest="cmp", choices=["attract", "play"], default="attract")
    ap.add_argument("--tol", type=float, default=0.2)
    ap.add_argument("--keep-zero", action="store_true", help="keep command $00 (dropped on both sides by default)")
    ap.add_argument("--out")
    ap.add_argument("--n", type=int, default=256)
    ap.add_argument("--drop", type=int, default=-1, help="synth: drop the K-th command (a planted difference)")
    ap.add_argument("--dump-size", type=int, default=2 * 1024 * 1024)
    a = ap.parse_args()
    keep = (lambda c: True) if a.keep_zero else (lambda c: c != 0)
    want = [(t, c) for t, c in read_zlatch(a.zlatch) if keep(c)]
    if a.mode == "synth":
        cmds = [x for j, x in enumerate(want) if j != a.drop]
        img = bytearray(a.dump_size)
        r = make_ring(cmds, a.n)
        img[a.addr:a.addr + len(r)] = r
        Path(a.out).write_bytes(img)
        print(f"synth: {len(cmds)} commands, ring {len(r)} b at ${a.addr:06X}, dropped {a.drop}")
        return 0
    got, h = read_ring(Path(a.dump).read_bytes(), a.addr)
    got = [x for x in got if keep(x[1])]
    print(f"ring ${a.addr:06X}: N {h['n']}, count {h['count']}, lost to wrap {h['lost']}")
    diffs = compare(got, want, a.cmp, a.tol, h["lost"])
    print("MATCH" if not diffs else "DIFFERS:\n  " + "\n  ".join(diffs[:10]))
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
