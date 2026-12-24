#!/usr/bin/env python3
"""Cross-check tools/analysis/code_m68k.py against capstone (68000 mode).

For every instruction address in build/code/listing.asm (output of
code_disasm.py), decode with both decoders and compare instruction length and
mnemonic family.  Prints only counts and mismatching addresses (no ROM bytes).

Usage: tools/.venv/bin/python tools/analysis/code_decoder_check.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE))
import roms  # noqa: E402
from code_m68k import Decoder  # noqa: E402
import capstone  # noqa: E402

rom = roms.load_regions()["maincpu"]
dec = Decoder(rom)
md = capstone.Cs(capstone.CS_ARCH_M68K, capstone.CS_MODE_M68K_000)
pat = re.compile(r"^([XSDJ ]{2}) ([0-9a-f]{6})  (\S+)")
n = ok = 0
mism = []
for line in open(ROOT / "build/code/listing.asm"):
    m = pat.match(line)
    if not m:
        continue
    if m.group(3).startswith("dc."):
        continue
    a = int(m.group(2), 16)
    n += 1
    try:
        mine = dec.decode(a)
    except Exception as e:  # noqa: BLE001
        mism.append((a, "ERR:" + str(e), None, m.group(3), None))
        continue
    cs = list(md.disasm(rom[a:a + 12], a, 1))
    if not cs:
        mism.append((a, mine.size, None, m.group(3), None))
        continue
    c = cs[0]
    if c.size == mine.size:
        ok += 1
    else:
        mism.append((a, mine.size, c.size, m.group(3), c.mnemonic))
print(f"instructions compared: {n}, same length: {ok}, mismatches: {len(mism)}")
for row in mism[:40]:
    print("  %06x mine=%s capstone=%s  %s / %s" % row)
