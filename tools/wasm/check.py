#!/usr/bin/env python3
"""tools/wasm/check.py TOOL FILE...: the WebAssembly build of TOOL against the native one, byte for byte, on each input
(deferred 293). The wasm tool is tools/bin/wasm/TOOL.wasm (tools/setup.sh wasm), run in Node's WASI by
tools/wasm/wrun.mjs; the native one is tools/bin's (tools/setup.sh packers) or, for ymrender, build/m5/bin/ymrender
(tools/prepare.sh's). TOOL and its arguments: shrinkler (-d -p -9 IN OUT), zx0 (-f IN OUT), ymrender (IN.txt OUT.wav:
a schedule). Each input is copied into a scratch folder under build/ (Node's WASI opens the working folder only).
Prints one line per input (sizes, times, equal or not) and exits 1 when any output differs or a run fails."""
import shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = {"shrinkler": ("tools/bin/shrinkler", ["-d", "-p", "-9"], ".shr"),
         "zx0": ("tools/bin/zx0", ["-f"], ".zx0"),
         "ymrender": ("build/m5/bin/ymrender", [], ".wav")}


def run(argv, cwd):
    t = time.time()
    rc = subprocess.run(argv, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    return rc, time.time() - t


def main(a):
    if len(a) < 2 or a[0] not in TOOLS:
        sys.exit(__doc__)
    native, opts, ext = TOOLS[a[0]]
    wasm, wrun = ROOT / "tools/bin/wasm" / (a[0] + ".wasm"), ROOT / "tools/wasm/wrun.mjs"
    for p in (ROOT / native, wasm):
        if not p.is_file():
            sys.exit(f"no {p}")
    (ROOT / "build").mkdir(exist_ok=True)
    bad = 0
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="wasmcheck_") as d:
        for i, f in enumerate(a[1:]):
            src = f"in{i}{Path(f).suffix}"
            shutil.copyfile(f, Path(d) / src)
            rn, tn = run([str(ROOT / native), *opts, src, f"n{i}{ext}"], d)
            rw, tw = run(["node", str(wrun), str(wasm), *opts, src, f"w{i}{ext}"], d)
            n, w = Path(d) / f"n{i}{ext}", Path(d) / f"w{i}{ext}"
            ok = rn == rw == 0 and n.is_file() and w.is_file() and n.read_bytes() == w.read_bytes()
            bad += not ok
            print(f"{a[0]} {Path(f).name}: {Path(f).stat().st_size} B -> {n.stat().st_size if n.is_file() else '-'} B; "
                  f"native {tn:.1f} s, wasm {tw:.1f} s; {'equal' if ok else f'DIFFERENT (rc {rn} / {rw})'}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
