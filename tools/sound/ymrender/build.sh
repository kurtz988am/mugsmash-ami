#!/bin/bash
# Build ymrender (YM2151 schedule -> WAV, via the vendored ymfm) into build/m5/bin/ymrender.
set -e
R="$(cd "$(dirname "$0")/../../.." && pwd)"
mkdir -p "$R/build/m5/bin"
"${CXX:-c++}" -O2 -std=c++14 -I"$R/tools/ext/ymfm/src" \
  "$R/tools/sound/ymrender/ymrender.cpp" "$R/tools/ext/ymfm/src/ymfm_opm.cpp" \
  -o "$R/build/m5/bin/ymrender"
echo "built $R/build/m5/bin/ymrender"
