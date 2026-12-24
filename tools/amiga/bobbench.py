#!/usr/bin/env python3
"""Run the blitter BOB micro-benchmark (src/test/bobbench.s) on the emulated A500 and A1200.

  tools/.venv/bin/python tools/amiga/bobbench.py [--models a500 a1200] [--seconds 20]

Builds build/amiga/bobbench.adf, boots it headless (cycle-exact) on each model, decodes the
result table the payload leaves at $000200 in chip RAM, prints a table and writes
build/amiga/bench/bobbench.json.
"""
from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "tools" / ".venv" / "bin" / "python"
OUT = ROOT / "build" / "amiga" / "bench"
MODE = {0: "restore+draw", 1: "draw only", 2: "restore only"}
PAL_CYCLES_PER_FRAME = 313 * 227  # PAL non-interlaced long frame: 313 lines x 227 colour clocks


def build() -> Path:
    b = ROOT / "build" / "amiga"
    b.mkdir(parents=True, exist_ok=True)
    vasm = str(ROOT / "tools/bin/vasmm68k_mot")
    for src, dst in (("src/boot/boot.s", "boot.bin"), ("src/test/bobbench.s", "bobbench.bin")):
        subprocess.run([vasm, "-Fbin", "-m68000", "-quiet", "-o", str(b / dst), str(ROOT / src)], check=True)
    subprocess.run([str(PY), str(ROOT / "tools/amiga/adf.py"), "build", "--boot", str(b / "boot.bin"),
                    "--payload", str(b / "bobbench.bin"), "--out", str(b / "bobbench.adf")],
                   check=True, stdout=subprocess.DEVNULL)
    return b / "bobbench.adf"


def theory(planes: int, mode: int, fmode: int) -> dict:
    """Blitter-only upper bound: free DMA cycles / cycles per object (OCS blitter timings)."""
    words = 2 * 16 * planes
    cyc = {0: words * 4 + words * 2, 1: words * 4, 2: words * 2}[mode]
    fetch_words_per_line = 20 * planes // {0: 1, 1: 2, 2: 2, 3: 4}[fmode]
    used = fetch_words_per_line * 256 + 4 * 313  # bitplanes + refresh
    return {"cycles_per_object": cyc, "free_cycles": PAL_CYCLES_PER_FRAME - used,
            "max_objects": round((PAL_CYCLES_PER_FRAME - used) / cyc, 1)}


def decode(chip: bytes) -> list[dict]:
    if chip[0x200:0x204] != b"BNCH":
        raise SystemExit("no benchmark results in chip RAM (payload did not run?)")
    n, nframes, attn = struct.unpack(">III", chip[0x204:0x210])
    rows = []
    for i in range(n):
        cfg, objs, frames, _ = struct.unpack(">IIII", chip[0x210 + 16 * i:0x220 + 16 * i])
        p, fm, nasty, mode = cfg & 255, (cfg >> 8) & 3, (cfg >> 16) & 1, cfg >> 24
        rows.append({"planes": p, "fmode": fm, "blitter_nasty": bool(nasty), "mode": MODE[mode],
                     "objects": objs, "frames": frames, "per_frame": round(objs / frames, 2),
                     "theory": theory(p, mode, fm)})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["a500", "a1200"])
    ap.add_argument("--seconds", type=float, default=20.0)
    a = ap.parse_args()
    adf = build()
    OUT.mkdir(parents=True, exist_ok=True)
    result = {}
    for m in a.models:
        chip = OUT / f"{m}.chip"
        r = subprocess.run([str(PY), str(ROOT / "tools/amiga/emu.py"), "run", "--model", m, "--adf", str(adf),
                            "--seconds", str(a.seconds), "--png", str(OUT / f"{m}.png"), "--dump", str(chip)],
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stdout, r.stderr, file=sys.stderr)
            return 1
        rows = decode(chip.read_bytes())
        result[m] = {"run": json.loads(r.stdout.strip().splitlines()[-1]), "results": rows}
        print(f"== {m}")
        for x in rows:
            print(f"  {x['planes']} planes fmode {x['fmode']} nasty {int(x['blitter_nasty'])} "
                  f"{x['mode']:<13} {x['per_frame']:7.2f} objects/frame   (blitter-only bound "
                  f"{x['theory']['max_objects']})")
    (OUT / "bobbench.json").write_text(json.dumps(result, indent=1) + "\n")
    print(f"wrote {OUT / 'bobbench.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
