#!/bin/bash
# M5 T1: build the synthetic known-tone ADF -> build/m5/tone/tone.adf (bootblock src/boot/boot.s + tone.s)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
OUT="$ROOT/build/m5/tone"
mkdir -p "$OUT"
VASM="$ROOT/tools/bin/vasmm68k_mot"
"$VASM" -Fbin -m68000 -quiet -o "$OUT/boot.bin" "$ROOT/src/boot/boot.s"
"$VASM" -Fbin -m68000 -quiet -o "$OUT/tone.bin" "$ROOT/tools/sound/tone/tone.s"
"$ROOT/tools/.venv/bin/python" "$ROOT/tools/amiga/adf.py" build --boot "$OUT/boot.bin" \
    --payload "$OUT/tone.bin" --out "$OUT/tone.adf"
ls -l "$OUT/tone.adf"
