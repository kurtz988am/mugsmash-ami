#!/usr/bin/env bash
# Reproducible setup of the Amiga build/test toolchain (macOS / Linux).
#
#   tools/setup.sh            # everything: asm packers emu
#   tools/setup.sh asm        # vasm (m68k, mot syntax) + vlink  -> tools/bin/
#   tools/setup.sh packers    # Shrinkler + ZX0 (+ 68000 depacker sources) -> tools/bin/
#   tools/setup.sh emu        # PUAE libretro core (headless test harness) -> tools/bin/
#   tools/setup.sh wasm       # Shrinkler, ZX0, ymrender in WebAssembly (a web build's tools; after packers;
#                             # needs node and npm) -> tools/bin/wasm/ (not part of all)
#
# Sources are downloaded into tools/src-ext/ and binaries go to tools/bin/ (both gitignored).
# Nothing here touches ROMs or Kickstarts. Kickstart paths are configured separately
# (tools/local.cfg or env vars, see docs/toolchain.md).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/tools/src-ext"
BIN="$ROOT/tools/bin"
JOBS="${JOBS:-$( (sysctl -n hw.ncpu 2>/dev/null || nproc 2>/dev/null || echo 4) )}"
mkdir -p "$SRC/dl" "$BIN"

# --- pinned inputs ---------------------------------------------------------------------------
# vasm: Volker Barthelmann's own source snapshot (www.compilers.de/vasm.html). Its address has no version in it,
# so the sha256 pins the one tested: vasm 2.0g of 14 Dec 2026 (m68k backend 2.8e, mot syntax 3.20; decision 154;
# the release builds byte-equal with it and with 2.0f, session 41). sun.hasenbraten.de no longer offers vasm's
# source (its release address answers 404 since 2026-12). Fallback: the Internet Archive's capture of the snapshot.
# vlink: the official "release" tarball (replaced in place on each new release, so the sha256 pins vlink 0.18a);
# sun.hasenbraten.de was "under maintenance" on 2026-11-20, hence the Internet Archive fallback of the same URL.
VASM_URLS=(
  "http://www.compilers.de/vasm.tar.gz"
  "https://web.archive.org/web/20261215185754id_/http://www.compilers.de/vasm.tar.gz"
)
VASM_SHA256="45a00dd9f97a3a29d63370fdf8cb15e6450539c2ad70d4309ac4e259dd9ced67"
VLINK_URLS=(
  "http://sun.hasenbraten.de/vlink/release/vlink.tar.gz"
  "https://web.archive.org/web/20260903181732id_/http://sun.hasenbraten.de/vlink/release/vlink.tar.gz"
)
VLINK_SHA256="8d151cdd30a4feb575a364e68810c2bc300fe1a7c074dbbee6fd1175a6c5bfae"

SHRINKLER_GIT="https://github.com/askeksa/Shrinkler.git"
SHRINKLER_REV="17cff110fcded387fe90e632805258d9c8359e94"
ZX0_GIT="https://github.com/einar-saukas/ZX0.git"
ZX0_REV="ecde3a2ae05061fe06469ed46df81a33b7de7d86"
UNZX0_GIT="https://github.com/emmanuel-marty/unzx0_68000.git"
UNZX0_REV="c807773edffae8b12155a980d8031ef7701ccfa1"
PUAE_GIT="https://github.com/libretro/libretro-uae.git"
PUAE_REV="d366f77c60e5a5f059f129cc3773d3048306083b"

# --- helpers ---------------------------------------------------------------------------------
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

fetch() {  # fetch <dest> <sha256> <url>...
  local dest="$1" want="$2"; shift 2
  if [[ -f "$dest" && "$(sha256 "$dest")" == "$want" ]]; then echo "ok: $(basename "$dest") (cached)"; return; fi
  local url
  for url in "$@"; do
    echo "fetch: $url"
    if curl -fsSL --max-time 300 -o "$dest.part" "$url"; then
      local got; got="$(sha256 "$dest.part")"
      if [[ "$got" == "$want" ]]; then mv "$dest.part" "$dest"; echo "ok: $(basename "$dest") sha256 verified"; return; fi
      echo "warn: sha256 mismatch ($got) from $url" >&2
      if [[ "${ALLOW_NEW_RELEASE:-0}" == "1" ]]; then mv "$dest.part" "$dest"; echo "warn: accepted (ALLOW_NEW_RELEASE=1)" >&2; return; fi
    fi
  done
  rm -f "$dest.part"; echo "error: could not fetch a verified $(basename "$dest")" >&2; exit 1
}

git_at() {  # git_at <dir> <url> <rev>
  local dir="$1" url="$2" rev="$3"
  if [[ ! -d "$dir/.git" ]]; then git clone -q "$url" "$dir"; fi
  if [[ "$(git -C "$dir" rev-parse HEAD)" != "$rev" ]]; then
    git -C "$dir" fetch -q --depth 1 origin "$rev" 2>/dev/null || git -C "$dir" fetch -q origin
    git -C "$dir" checkout -q "$rev"
  fi
  echo "ok: $(basename "$dir") @ ${rev:0:12}"
}

# --- steps -----------------------------------------------------------------------------------
do_asm() {
  fetch "$SRC/dl/vasm.tar.gz" "$VASM_SHA256" "${VASM_URLS[@]}"
  fetch "$SRC/dl/vlink.tar.gz" "$VLINK_SHA256" "${VLINK_URLS[@]}"
  rm -rf "$SRC/vasm" "$SRC/vlink"
  tar -C "$SRC" -xzf "$SRC/dl/vasm.tar.gz"
  tar -C "$SRC" -xzf "$SRC/dl/vlink.tar.gz"
  mkdir -p "$SRC/vasm/obj"                  # 2.0g's archive has no obj/ (make stops without it)
  make -C "$SRC/vasm" CPU=m68k SYNTAX=mot -j"$JOBS" >/dev/null
  mkdir -p "$SRC/vlink/objects"
  make -C "$SRC/vlink" -j"$JOBS" >/dev/null
  cp "$SRC/vasm/vasmm68k_mot" "$SRC/vasm/vobjdump" "$SRC/vlink/vlink" "$BIN/"
  # (run in a scratch dir: vasm without arguments writes an empty "a.out")
  local t; t="$(mktemp -d)"
  (cd "$t" && "$BIN/vasmm68k_mot" </dev/null 2>&1 | head -1; "$BIN/vlink" 2>&1 | head -1) || true
  rm -rf "$t"
}

do_packers() {
  git_at "$SRC/shrinkler" "$SHRINKLER_GIT" "$SHRINKLER_REV"
  make -C "$SRC/shrinkler" -j"$JOBS" >/dev/null
  cp "$SRC/shrinkler/build/native/Shrinkler" "$BIN/shrinkler"
  git_at "$SRC/zx0" "$ZX0_GIT" "$ZX0_REV"
  (cd "$SRC/zx0/src" && cc -O2 -o zx0 zx0.c optimize.c compress.c memory.c)
  cp "$SRC/zx0/src/zx0" "$BIN/zx0"
  git_at "$SRC/unzx0_68000" "$UNZX0_GIT" "$UNZX0_REV"
  echo "68000 depackers: $SRC/shrinkler/decrunchers/ShrinklerDecompress.S, $SRC/unzx0_68000/unzx0_68000.S"
}

# The tools a web build runs (deferred 293): Shrinkler, ZX0 and ymrender compiled to wasm32-wasip1 with YoWASP's clang
# in Node, the compiler pinned by tools/wasm/package-lock.json (npm's integrity hash; installed into $SRC/wasm), the
# sources as `packers` pins them (and tools/ext/ymfm, tools/sound/ymrender), session 41's flags: Shrinkler and ymrender
# without C++ exceptions (the wasm C++ library has no exception runtime; Shrinkler's one try / catch, for running out
# of memory, defined away), 8 MB of stack; Shrinkler's banner date pinned to the epoch (its __DATE__ / __TIME__). The results are checked against tools/wasm/SHA256SUMS (the build is
# reproducible); tools/wasm/check.py runs them against the native tools.
do_wasm() {
  local W="$SRC/wasm" O="$BIN/wasm" L="-Wl,-z,stack-size=8388608" M="-Wl,--max-memory=4294967296"
  command -v node >/dev/null && command -v npm >/dev/null || { echo "wasm: needs node (20 or later) and npm" >&2; exit 1; }
  [[ -d "$SRC/shrinkler/cruncher" && -d "$SRC/zx0/src" ]] || { echo "wasm: run tools/setup.sh packers first" >&2; exit 1; }
  mkdir -p "$W" "$O"
  cp "$ROOT/tools/wasm/package.json" "$ROOT/tools/wasm/package-lock.json" "$ROOT/tools/wasm/yclang.mjs" "$W/"
  (cd "$W" && npm ci --ignore-scripts --no-audit --no-fund --loglevel=error)
  node "$W/yclang.mjs" "$O/shrinkler.wasm" cruncher="$SRC/shrinkler/cruncher" decrunchers_bin="$SRC/shrinkler/decrunchers_bin" \
    -- clang++ -O3 -Wall -Wno-sign-compare -fno-exceptions '-Dtry=if(1)' '-Dcatch(x)=if(0)' -Wno-builtin-macro-redefined \
    '-D__DATE__="Jan  1 1970"' '-D__TIME__="00:00:00"' -I decrunchers_bin \
    cruncher/Shrinkler.cpp -o shrinkler.wasm "$L" "$M" 2>/dev/null
  node "$W/yclang.mjs" "$O/zx0.wasm" src="$SRC/zx0/src" \
    -- clang -O2 src/zx0.c src/optimize.c src/compress.c src/memory.c -o zx0.wasm "$L" "$M" 2>/dev/null
  node "$W/yclang.mjs" "$O/ymrender.wasm" ymrender="$ROOT/tools/sound/ymrender" ymfm="$ROOT/tools/ext/ymfm" \
    -- clang++ -O2 -std=c++14 -fno-exceptions -I ymfm/src ymrender/ymrender.cpp ymfm/src/ymfm_opm.cpp -o ymrender.wasm \
    "$L" 2>/dev/null
  if command -v shasum >/dev/null; then (cd "$O" && shasum -a 256 -c "$ROOT/tools/wasm/SHA256SUMS")
  else (cd "$O" && sha256sum -c "$ROOT/tools/wasm/SHA256SUMS"); fi
}

do_emu() {
  git_at "$SRC/libretro-uae" "$PUAE_GIT" "$PUAE_REV"
  local plat=unix ext=so
  [[ "$(uname -s)" == "Darwin" ]] && { plat=osx; ext=dylib; }
  make -C "$SRC/libretro-uae" platform="$plat" -j"$JOBS" >/dev/null 2>&1 || make -C "$SRC/libretro-uae" platform="$plat" -j1
  cp "$SRC/libretro-uae/puae_libretro.$ext" "$BIN/"
  echo "ok: $BIN/puae_libretro.$ext"
}

what="${1:-all}"
case "$what" in
  asm) do_asm ;;
  packers) do_packers ;;
  emu) do_emu ;;
  wasm) do_wasm ;;
  all) do_asm; do_packers; do_emu ;;
  *) echo "usage: $0 [all|asm|packers|emu|wasm]" >&2; exit 2 ;;
esac
