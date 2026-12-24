# The WebAssembly tools (deferred 293)

A web build of the disks (the disk builder page, its own repository) runs the release build's Python steps
(tools/build/driver.py) in the visitor's browser; the three native programs those steps call are compiled to
WebAssembly (wasm32-wasip1) here, and vasm is compiled by the page itself from its author's archive.

    tools/setup.sh packers && tools/setup.sh wasm      # -> tools/bin/wasm/{shrinkler,zx0,ymrender}.wasm
    tools/.venv/bin/python tools/wasm/check.py shrinkler FILE...   # the wasm tool against the native one

- The compiler: YoWASP's clang (the npm package @yowasp/clang, version 22.0.0-git20695-13: LLVM's clang and lld
  compiled to WebAssembly, run in Node), pinned by package-lock.json's integrity hash. Needs Node 20 or later and npm.
- The sources: Shrinkler and ZX0 at the commits tools/setup.sh pins, ymfm (tools/ext/ymfm) and tools/sound/ymrender.
- The flags (session 41's measuring step, build/m7/opt/m42/measure41.md): Shrinkler -O3, ZX0 -O2, ymrender -O2
  -std=c++14; Shrinkler and ymrender with -fno-exceptions (the wasm C++ library has no exception runtime), Shrinkler's
  one try / catch (its message when memory runs out) defined away, and the build date in its banner pinned to the
  epoch (__DATE__ / __TIME__, so the bytes do not depend on the day); 8 MB of stack; Shrinkler and ZX0 may grow to 4 GB.
- The results are the same bytes on every build: SHA256SUMS holds them, and tools/setup.sh wasm checks them.
- Session 41 measured them against the native tools: Shrinkler on 7 of the release's blobs and ZX0 on the release's
  own job (the loading picture) byte-equal, ymrender on all 329 of the release's schedules byte-equal. Node's own
  WASI crashed once while ZX0's memory grew (on a 34,816-byte blob; with 2 GB of initial memory it ran byte-equal):
  the page's WASI layer must handle a growing memory.

Licences of what the .wasm files contain (not tracked here; tools/setup.sh downloads the sources):

| part | licence |
|---|---|
| Shrinkler (Aske Simon Christensen) | its own licence (tools/src-ext/shrinkler/LICENSE.txt): use, copy and distribute; a source copy carries the licence, a binary must not be misattributed |
| ZX0 (Einar Saukas) | BSD 3-Clause (tools/src-ext/zx0/LICENSE) |
| ymfm (Aaron Giles) | BSD 3-Clause (tools/ext/ymfm/LICENSE) |
| ymrender, these scripts | GPL-3.0-or-later (LICENSE) |
| the C and C++ libraries clang links in (wasi-libc, libc++) | their own licences, as @yowasp/clang ships them in its llvm-resources.tar |
| the compiler, @yowasp/clang (not in the outputs) | Apache 2.0, LLVM's base licence |
