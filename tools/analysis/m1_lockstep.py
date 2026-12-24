#!/usr/bin/env python3
"""Lockstep check: compare an Amiga chip-RAM dump with the MAME reference state at the same vbl.

  m1_lockstep.py CHIP REF_DIR [--vbl N] [--align vbl|tick] [--mame-vbl N]
                 [--stack LO-HI] [--first K] [--json]
  m1_lockstep.py selftest REF_DIR      build synthetic Amiga dumps from the reference and
                                       check that the tool finds exactly the planted faults

CHIP is a chip-RAM image (2 MB, address 0 = chip $000000), e.g. `tools/amiga/emu.py run
--dump` or `Emu.chip_ram()`. REF_DIR is a reference made by tools/analysis/m1_ref.py
(build/m1/ref/<scenario>). The Amiga state must be taken where the HAL is about to call the
game's vblank body for vbl N (= the IRQ entry of vbl N on MAME); the status block at $1FF000
gives N (+$08, game vblank bodies executed) and the logic ticks completed (+$0C).

Alignment:
  --align vbl   (default) compare with the MAME dump at the same vbl. The MAME tick count at
                that vbl (vbl.csv) is checked against the Amiga's: if they differ, the two runs
                have a different number of vblank bodies per logic tick (an overrun, for
                example at boot), and the report says by how much.
  --align tick  compare with the MAME dump whose tick count equals the Amiga's (the first
                such vbl among the dumps). Useful for input-free scenarios once the vbl phase
                has drifted. If the reference has no dump there, the tool prints the MAME vbls
                to request with `m1_ref.py run ... --dumps`.
  --mame-vbl N  compare with the MAME dump at vbl N, whatever the status block says.

Regions (MAME address -> Amiga address, bytes); "strict" ones decide the exit status:
  fg_vram   $080000 -> $080000  $1000  strict
  bg_vram   $082000 -> $082000  $1000  strict
  scroll    $0C0000 -> $0C0000  8      strict (MAME: write shadow of the write-only registers)
  palette   $100000 -> $100000  $600   strict
  sprites   $200000 -> $1D0000  $4000  strict (patch A1 moves sprite RAM)
  workram   $1C0000 -> $1C0000  $10000 strict, minus the stack window (default
            $1C3C00-$1C3FFF); a long that differs only because it is a pointer into sprite
            RAM relocated by patch A1 ($20xxxx vs $1Dxxxx) counts as equal
  stray     $083000 -> $083000  $D0    info (written by the game outside the arcade map)
  inputs    $180000 -> $180000  8      info (the HAL may have written vbl N's words already)
  renderer  info: bg_shadow (+$10) vs MAME layer 1 at vbl N-1, bg_scroll (+$14) vs MAME's
            effective BG scroll at vbl N (the renderer runs after the body of vbl N-1)
Exit status: 0 all strict regions equal, 1 differences, 2 usage or input error.
"""
from __future__ import annotations

import argparse
import csv
import json
import struct
import sys
from pathlib import Path

STATUS = 0x1FF000
MAGIC = b"MUG1"
SPR_MAME, SPR_AMIGA, SPR_SIZE = 0x200000, 0x1D0000, 0x4000
WORK, WORK_SIZE = 0x1C0000, 0x10000
DEFAULT_STACK = (0x1C3C00, 0x1C3FFF)
# session 33 (deferred 276 (a)): blit.s's bq_queue (the HAL's blitter queue) lives here, in the work RAM's tail that
# the game clears at its reset and never reads or writes again (MAME watches: build/m7/opt/m33/ww_*): ignored too
BQ_WINDOW = (0x1C8000, 0x1C9FFF)


def _bq(x: int) -> bool:
    return BQ_WINDOW[0] <= x <= BQ_WINDOW[1]

# name, MAME dump suffix, Amiga address, size, strict
REGIONS = [
    ("fg_vram", ".vram0.bin", 0x080000, 0x1000, True),
    ("bg_vram", ".vram1.bin", 0x082000, 0x1000, True),
    ("scroll", "regs:regs", 0x0C0000, 8, True),
    ("palette", ".pal.bin", 0x100000, 0x600, True),
    ("sprites", ".spr.bin", SPR_AMIGA, SPR_SIZE, True),
    ("workram", ".work.bin", WORK, WORK_SIZE, True),
    ("stray", ".stray.bin", 0x083000, 0xD0, False),
    ("inputs", "regs:inputs", 0x180000, 8, False),
]
MAME_ADDR = {"sprites": SPR_MAME}


class RefError(Exception):
    pass


def status_block(chip: bytes) -> dict:
    if len(chip) < STATUS + 0x40:
        raise RefError(f"chip dump is {len(chip)} bytes; need at least {STATUS + 0x40:#x}")
    st = chip[STATUS:STATUS + 0x40]
    frames, vbl, ticks, shadow, scroll = struct.unpack(">IIIII", st[4:24])
    crash = st[0x18:0x40]
    return {"magic_ok": st[:4] == MAGIC, "magic": st[:4].hex(), "hal_frames": frames, "vbl": vbl,
            "ticks": ticks, "bg_shadow": shadow, "bg_scroll": scroll,
            "crash": crash.hex() if any(crash) else None}


def fast_layout(chip: bytes, run: Path) -> dict | None:
    """Where a fast-profile build (m2.py --profile fast) has the game's work RAM and sprite buffer, for a dump
    taken at a halt of `run` (run.json names the ADF, the build JSON beside it the regions): the deltas fast -
    chip (0: not moved) and the mirror's fields (hal.s fast_mirror, ST_FC). None: a chip dump, or in place."""
    base = struct.unpack_from(">I", chip, STATUS + 0x14)[0]     # ST_FBASE; chip builds: 0 or a chip address
    if base < 0x200000:
        return None
    root = Path(__file__).resolve().parents[2]
    try:
        rep = json.loads((root / json.loads((run / "run.json").read_text())["adf"]).with_suffix(".json").read_text())
        f = rep["fast"]
        cls = {k: tuple(int(v[x].lstrip("$"), 16) for x in ("chip", "offset")) for k, v in f["classes"].items()}
        block = base - int(f.get("hal_offset", "$800").lstrip("$"), 16)
    except (OSError, ValueError, KeyError) as e:
        raise RefError(f"a relocated fast-profile dump (ST_FBASE ${base:08X}), but {run}: no build JSON ({e!r})") from None
    d = {k: block + cls[k][1] - cls[k][0] if k in cls else 0 for k in ("WRAM", "SPRBUF")}
    lay = {"block": block, "wd": d["WRAM"], "sd": d["SPRBUF"], "moved": [k for k in d if d[k]]}
    if not lay["moved"]:
        return lay
    magic, hits, first, mask, n = struct.unpack_from(">4sIIHH", chip, STATUS + 0xFB0)
    want = (32 if d["WRAM"] else 0) | (64 if d["SPRBUF"] else 0)
    if magic not in (b"FCK1", b"FCMR") or mask != want or not n:
        raise RefError(f"no mirror of the moved regions in this dump (magic {magic!r}, mask {mask}, {n} mirrors)")
    lay.update(checked=magic == b"FCK1", hits=hits, first=f"${first:06X}" if first else None, mirrors=n)
    return lay


def reloc_kind(mv: int, av: int, lay: dict | None) -> str | None:
    """The kind of relocated pointer a differing work-RAM long is (MAME's value mv, the Amiga's av), or None."""
    if SPR_MAME <= mv < SPR_MAME + SPR_SIZE and av == mv - SPR_MAME + SPR_AMIGA + (lay["sd"] if lay else 0):
        return "spr_ptr"
    if lay and lay["wd"] and WORK <= mv < WORK + WORK_SIZE and av == mv + lay["wd"]:
        return "wram_ptr"
    return None


def state_diff(name: str, a: bytes, b: bytes, addr: int, la: dict | None, lb: dict | None, stack=DEFAULT_STACK) -> int:
    """Differing bytes of a region in two Amiga dumps (the stack window excepted); a work-RAM long that points
    into a moved region counts as equal if both point to the same chip address (the two bases may differ)."""
    equal_long = None
    if name == "workram" and (la or lb):
        (wa, sa), (wb, sb) = (((x["wd"], x["sd"]) if x else (0, 0)) for x in (la, lb))

        def equal_long(o):
            x, y = (int.from_bytes(z[o:o + 4], "big") for z in (a, b))
            return (x - wa == y - wb and WORK <= x - wa < WORK + WORK_SIZE) or \
                   (x - sa == y - sb and SPR_AMIGA <= x - sa < SPR_AMIGA + SPR_SIZE)
    return sum(n for _, n in diff_runs(a, b, addr, lambda x: stack[0] <= x <= stack[1] or _bq(x), equal_long))


def plant(chip: bytearray, mbase: Path, lay: dict) -> list[tuple[str, int]]:
    """Negative controls of compare() on a fast-profile dump: a work-RAM byte flip and, of each kind there is,
    the first relocated pointer + 2. What was planted, where."""
    chip[WORK + 0x2001] ^= 1
    out, m = [("work-RAM byte flip", WORK + 0x2001)], mame_region(mbase, ".work.bin")
    for kind in ("wram_ptr", "spr_ptr"):
        for o in range(0, WORK_SIZE - 2, 2):
            mv, av = int.from_bytes(m[o:o + 4], "big"), int.from_bytes(chip[WORK + o:WORK + o + 4], "big")
            if not DEFAULT_STACK[0] - 4 < WORK + o <= DEFAULT_STACK[1] and not _bq(WORK + o) and mv != av and reloc_kind(mv, av, lay) == kind:
                struct.pack_into(">I", chip, WORK + o, av + 2)
                out.append((f"{kind} + 2", WORK + o))
                break
    return out


def load_ref(ref: Path) -> tuple[dict, dict]:
    """(vbl -> ticks completed at its IRQ entry, vbl -> dump base path)."""
    ticks = {}
    with open(ref / "vbl.csv") as f:
        for r in csv.DictReader(f):
            ticks[int(r["vbl"])] = int(r["ticks"])
    dumps = {}
    for p in (ref / "dumps").glob("v*.regs.json"):
        n = int(p.name[1:7])
        dumps[n] = ref / "dumps" / f"v{n:06d}"
    return ticks, dumps


def mame_region(base: Path, suffix: str) -> bytes:
    if suffix.startswith("regs:"):
        regs = json.loads(Path(str(base) + ".regs.json").read_text())
        return struct.pack(">4H", *[w & 0xFFFF for w in regs[suffix[5:]]])
    return Path(str(base) + suffix).read_bytes()


def diff_runs(a: bytes, b: bytes, base: int, skip=None, equal_long=None) -> list[tuple[int, int]]:
    """Differing byte ranges [(addr, length)], addresses at `base`. skip(addr) excludes bytes;
    equal_long(off) may accept a word-aligned 4-byte window starting at off as equal."""
    n = min(len(a), len(b))
    bad = bytearray(n)
    for i in range(n):
        if a[i] != b[i] and not (skip and skip(base + i)):
            bad[i] = 1
    if equal_long:
        for i in range(n):
            if bad[i]:
                for o in ((i & ~1) - 2, i & ~1):
                    if 0 <= o and o + 4 <= n and equal_long(o):
                        for k in range(o, o + 4):
                            bad[k] = 0
                        break
    out, i = [], 0
    while i < n:
        if bad[i]:
            j = i
            while j < n and bad[j]:
                j += 1
            out.append((base + i, j - i))
            i = j
        else:
            i += 1
    return out


def compare(chip: bytes, mbase: Path, stack=DEFAULT_STACK, first: int = 8, lay: dict | None = None) -> dict:
    """lay (fast_layout): the dump is a fast-profile build's. A differing long in the work RAM is accepted only
    if it is exactly a relocated pointer (reloc_kind); writes into the old locations fail (the mirror's count)."""
    res = {"regions": {}, "strict_ok": True}
    acc: dict[str, int] = {}
    if lay and lay["moved"]:
        res["fast"] = {**lay, "accepted": acc}
        res["strict_ok"] = not lay["hits"]
    for name, suffix, aaddr, size, strict in REGIONS:
        m = mame_region(mbase, suffix)[:size]
        a = chip[aaddr:aaddr + size]
        skip = equal_long = None
        if name == "workram":
            def skip(addr, lo=stack[0], hi=stack[1]):
                return lo <= addr <= hi or _bq(addr)

            def equal_long(o, m=m, a=a):
                mv = int.from_bytes(m[o:o + 4], "big")
                av = int.from_bytes(a[o:o + 4], "big")
                k = reloc_kind(mv, av, lay)
                if k:
                    acc[k] = acc.get(k, 0) + 1
                return k is not None
            if lay and lay["wd"]:
                # longs equal to MAME's that would be pointers into the work RAM: chance data, or pointers that
                # were not relocated (a single dump cannot tell; m2run.py lockstep does, over a run's dumps)
                res["fast"]["unmoved"] = [aaddr + o for o in range(0, WORK_SIZE - 2, 2)
                                          if m[o:o + 2] == b"\x00\x1c" and a[o:o + 4] == m[o:o + 4]
                                          and not stack[0] - 4 < aaddr + o <= stack[1]]
        runs = diff_runs(m, a, aaddr, skip, equal_long)
        nbytes = sum(n for _, n in runs)
        ent = {"strict": strict, "amiga": f"${aaddr:06X}", "mame": f"${MAME_ADDR.get(name, aaddr):06X}",
               "size": size, "diff_bytes": nbytes, "diff_runs": len(runs), "first": []}
        for addr, n in runs[:first]:
            o = addr - aaddr
            k = min(n, 8)
            ent["first"].append({"amiga_addr": f"${addr:06X}",
                                 "mame_addr": f"${addr - aaddr + MAME_ADDR.get(name, aaddr):06X}",
                                 "len": n, "mame": m[o:o + k].hex(), "amiga": a[o:o + k].hex()})
        res["regions"][name] = ent
        if strict and nbytes:
            res["strict_ok"] = False
    return res


def renderer_check(chip: bytes, st: dict, mbase: Path) -> dict:
    out = {}
    prev = Path(str(mbase) + ".vram1_prev.bin")
    sh = st["bg_shadow"]
    if sh and sh + 0x1000 <= len(chip) and prev.exists():
        runs = diff_runs(prev.read_bytes(), chip[sh:sh + 0x1000], 0)
        out["bg_shadow_vs_layer1_prev"] = {"diff_bytes": sum(n for _, n in runs),
                                           "first_offsets": [f"+${o:03X}" for o, _ in runs[:8]]}
    sc = st["bg_scroll"]
    if sc and sc + 4 <= len(chip):
        regs = json.loads(Path(str(mbase) + ".regs.json").read_text())
        sx, sy = struct.unpack(">hh", chip[sc:sc + 4])
        want = (regs["bg_scrollx"] & 511, regs["bg_scrolly"] & 511)
        out["bg_scroll"] = {"amiga": [sx, sy], "mame_effective_mod512": list(want),
                            "equal_mod512": (sx & 511, sy & 511) == want}
    return out


def pick(ref: Path, st: dict, a) -> tuple[int, dict]:
    ticks, dumps = load_ref(ref)
    info = {"amiga_vbl": st["vbl"], "amiga_ticks": st["ticks"]}
    if a.mame_vbl is not None:
        n = a.mame_vbl
    elif a.align == "tick":
        cands = sorted(v for v, t in ticks.items() if t == st["ticks"])
        if not cands:
            raise RefError(f"MAME never had {st['ticks']} ticks completed at an IRQ entry")
        have = [v for v in cands if v in dumps]
        info["mame_vbls_with_same_ticks"] = [cands[0], cands[-1]]
        if not have:
            raise RefError(f"no MAME dump with {st['ticks']} ticks; rerun m1_ref.py with --dumps {cands[0]}")
        n = have[0]
    else:
        n = st["vbl"]
    if n not in dumps:
        near = sorted(dumps, key=lambda v: abs(v - n))[:3]
        raise RefError(f"no MAME dump at vbl {n} (nearest: {sorted(near)}); "
                       f"rerun m1_ref.py with --dumps including {n}")
    info["mame_vbl"] = n
    info["mame_ticks"] = ticks.get(n)
    if info["mame_ticks"] is not None and info["mame_ticks"] != st["ticks"]:
        info["tick_offset"] = st["ticks"] - info["mame_ticks"]
        info["warning"] = ("tick counts differ at this vbl: the vblank-body count per tick differs "
                           "(overrun), so the runs are out of phase")
    return n, dumps[n], info


def report(res: dict, info: dict, st: dict, rend: dict) -> str:
    lines = [f"amiga vbl {info['amiga_vbl']} ticks {info['amiga_ticks']}  |  mame vbl {info['mame_vbl']} "
             f"ticks {info.get('mame_ticks')}"]
    if "warning" in info:
        lines.append(f"WARNING: {info['warning']} (amiga - mame = {info['tick_offset']} ticks)")
    if not st["magic_ok"]:
        lines.append(f"WARNING: status block magic is {st['magic']}, not 'MUG1'")
    if st["crash"]:
        lines.append(f"CRASH RECORD: {st['crash']}")
    for name, e in res["regions"].items():
        tag = "strict" if e["strict"] else "info"
        if not e["diff_bytes"]:
            lines.append(f"  {name:8s} {tag:6s} equal ({e['size']} bytes)")
            continue
        lines.append(f"  {name:8s} {tag:6s} {e['diff_bytes']} bytes differ in {e['diff_runs']} runs")
        for d in e["first"]:
            lines.append(f"      amiga {d['amiga_addr']} (mame {d['mame_addr']}) len {d['len']}: "
                         f"mame {d['mame']} amiga {d['amiga']}")
    if "fast" in res:
        res["fast"]["unmoved"] = [f"${x:06X}" for x in res["fast"].get("unmoved", [])]
        lines.append(f"  moved to fast RAM: {json.dumps(res['fast'])}")
    for k, v in rend.items():
        lines.append(f"  renderer {k}: {json.dumps(v)}")
    lines.append("LOCKSTEP OK" if res["strict_ok"] else "LOCKSTEP DIFFERS")
    return "\n".join(lines)


def run(a) -> int:
    chip = Path(a.chip).read_bytes()
    st = status_block(chip)
    if a.vbl is not None:
        st["vbl"] = a.vbl
    n, mbase, info = pick(Path(a.ref), st, a)
    res = compare(chip, mbase, a.stack, a.first, fast_layout(chip, Path(a.chip).parent))
    rend = renderer_check(chip, st, mbase)
    if a.json:
        print(json.dumps({"align": info, "status": st, **res, "renderer": rend}, indent=1))
    else:
        print(report(res, info, st, rend))
    return 0 if res["strict_ok"] else 1


# ---------------------------------------------------------------- selftest ---
def synth_chip(mbase: Path, vbl: int, ticks: int) -> bytearray:
    """A chip image holding the MAME state at the Amiga addresses + a status block."""
    chip = bytearray(0x200000)
    for name, suffix, aaddr, size, _ in REGIONS:
        chip[aaddr:aaddr + size] = mame_region(mbase, suffix)[:size]
    chip[STATUS:STATUS + 4] = MAGIC
    struct.pack_into(">IIIII", chip, STATUS + 4, vbl, vbl, ticks, 0, 0)
    return chip


def selftest(ref: Path) -> int:
    """Plant faults in synthetic Amiga dumps built from the reference (which is not modified)."""
    import shutil
    import tempfile
    ticks, dumps = load_ref(ref)
    n = sorted(dumps)[len(dumps) // 2]
    tmp = Path(tempfile.mkdtemp(prefix="m1_lockstep_"))
    for f in dumps[n].parent.glob(dumps[n].name + ".*"):
        shutil.copy(f, tmp / f.name)
    mbase = tmp / dumps[n].name
    ok = True

    def check(name, chip, want_ok, want_region=None):
        nonlocal ok
        res = compare(bytes(chip), mbase)
        got = res["strict_ok"]
        hit = want_region is None or res["regions"][want_region]["diff_bytes"] > 0
        good = got == want_ok and hit
        ok &= good
        print(f"{'PASS' if good else 'FAIL'} {name}: strict_ok={got}")

    base = synth_chip(mbase, n, ticks[n])
    st = status_block(bytes(base))
    _, picked, info = pick(ref, st, argparse.Namespace(mame_vbl=None, align="vbl"))
    good = picked == dumps[n] and "warning" not in info
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} status block -> MAME dump at vbl {info['mame_vbl']}")
    check("identical state", base, True)
    c = bytearray(base); c[SPR_AMIGA + 0x10] ^= 0x40
    check("sprite byte flipped", c, False, "sprites")
    c = bytearray(base); c[0x1C3E00] ^= 0xFF
    check("stack window ignored", c, True)
    c = bytearray(base); c[BQ_WINDOW[0] + 0x10] ^= 0xFF
    check("blitter queue window ignored", c, True)
    c = bytearray(base); c[WORK + 0x100] ^= 0x01
    check("work RAM byte flipped", c, False, "workram")
    w = bytearray(Path(str(mbase) + ".work.bin").read_bytes())
    struct.pack_into(">I", w, 0x1800, SPR_MAME + 0x20)
    Path(str(mbase) + ".work.bin").write_bytes(w)
    c = synth_chip(mbase, n, ticks[n]); struct.pack_into(">I", c, WORK + 0x1800, SPR_AMIGA + 0x20)
    check("relocated sprite pointer accepted", c, True)
    struct.pack_into(">I", c, WORK + 0x1800, SPR_AMIGA + 0x24)
    check("wrong sprite pointer found", c, False, "workram")
    c = bytearray(base); c[0x0C0001] ^= 0x01
    check("scroll register differs", c, False, "scroll")
    c = bytearray(base); c[0x100002] ^= 0x10
    check("palette differs", c, False, "palette")
    c = bytearray(base); c[0x080FFF] ^= 0x01; c[0x082000] ^= 0x01
    check("both layers differ", c, False, "bg_vram")
    shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def parse_range(s: str) -> tuple[int, int]:
    lo, hi = s.split("-")
    return int(lo.replace("$", "0x"), 0), int(hi.replace("$", "0x"), 0)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "selftest":
        if len(argv) != 2:
            print("usage: m1_lockstep.py selftest REF_DIR", file=sys.stderr)
            return 2
        return selftest(Path(argv[1]))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chip")
    ap.add_argument("ref")
    ap.add_argument("--vbl", type=int, help="override the vbl from the status block")
    ap.add_argument("--align", choices=["vbl", "tick"], default="vbl")
    ap.add_argument("--mame-vbl", type=int)
    ap.add_argument("--stack", type=parse_range, default=DEFAULT_STACK, help="work RAM window to ignore, LO-HI")
    ap.add_argument("--first", type=int, default=8, help="differing runs to list per region")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        return run(a)
    except (RefError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
