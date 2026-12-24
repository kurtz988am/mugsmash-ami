#!/usr/bin/env python3
"""Run MAME headless on mugsmash with a Lua measurement script.

Every run gets its own isolated cfg/nvram/snap directories under build/mame/,
so concurrent runs never interfere and nothing is written to the repo root.

The Lua script can read these environment variables:
  MUG_OUT     output directory for this run (created)
  MUG_FRAMES  number of frames to run (0 = until -seconds_to_run expires)
  MUG_DEBUG   "1" when MAME runs with the debugger core enabled
  MUG_ROOT    repository root (e.g. dofile(MUG_ROOT.."/tools/mame/lua/bot.lua"))

Debugger commands (trace, bpset, dasm, ...) work headless when driven from
Lua: manager.machine.debugger:command("trace <file>,maincpu,noloop").
The -debugscript option is NOT executed with -debugger none.

Several scripts: --pre-lua A.lua [--pre-lua B.lua] loads A, B, then --lua, in one session
(through tools/mame/lua/chain.lua).

Two-player recordings (docs/recording-2p.md): --p2 loads the player-2 helper
(tools/mame/lua/p2_helper.lua) before the other scripts. With --playback X.inp it reads the
sidecar X.p2.json written at recording time (parameters, helper hash; the helper copy
X.p2_helper.lua is used if the tracked helper has changed since), writes the replayed P2 log
to <out>/p2log.txt and P2 statistics to <out>/p2stats.json, and compares the log with the
recorded X.p2log (result in <out>/p2verify.json; exit code 3 on a mismatch). --record Y.inp
records an .inp headlessly (tests); with --p2 it also writes Y's sidecar, log and helper copy.

Examples:
  tools/mame/run.py --lua tools/mame/lua/foo.lua --frames 3600 --out build/analysis/foo
  tools/mame/run.py --lua x.lua --playback rec/inp/full1.inp --cfg-from rec/cfg --out build/x
  tools/mame/run.py --p2 --lua tools/mame/lua/cpu_frames.lua --frames 0 --seconds 3400 \\
    --playback rec/inp/duo1.inp --cfg-from rec/cfg --out build/duo1/cpu -- -exit_after_playback
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROMPATH = ROOT / "arc"
LUA = ROOT / "tools" / "mame" / "lua"
HELPER = LUA / "p2_helper.lua"
CHAIN = LUA / "chain.lua"
SIDECAR_FORMAT = "mugsmash-p2-sidecar/1"


# ----------------------------------------------------------------- P2 sidecar ---

def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def helper_version(path: Path) -> str:
    m = re.search(r'^local VERSION = "([^"]+)"', Path(path).read_text(), re.M)
    return m.group(1) if m else "?"


def p2_paths(inp: Path) -> dict[str, Path]:
    """Files that belong to a 2P recording X.inp: X.p2.json, X.p2log, X.p2_helper.lua."""
    inp = Path(inp)
    stem = inp.with_suffix("")
    return {"sidecar": Path(f"{stem}.p2.json"), "log": Path(f"{stem}.p2log"),
            "helper": Path(f"{stem}.p2_helper.lua")}


def read_sidecar(path: Path) -> dict:
    sc = json.loads(Path(path).read_text())
    if sc.get("format") != SIDECAR_FORMAT:
        raise SystemExit(f"{path}: not a P2 sidecar (format {sc.get('format')!r})")
    return sc


def pick_helper(sc: dict, sidecar: Path) -> Path:
    """The helper that made the recording: the tracked one if unchanged, else the stored copy."""
    want = sc["helper"]["sha256"]
    if sha256(HELPER) == want:
        return HELPER
    copy = sidecar.parent / sc["helper"]["copy"]
    if copy.exists() and sha256(copy) == want:
        print(f"note: {HELPER.relative_to(ROOT)} changed since the recording; using the stored copy {copy}",
              file=sys.stderr)
        return copy
    raise SystemExit(f"{sidecar}: no helper with sha256 {want[:12]}... (tracked helper changed and "
                     f"{copy.name} is missing or different)")


def write_sidecar(inp: Path, params: str, log_src: Path | None, *, cfg_from: str | None,
                  how: str, extra: dict | None = None) -> Path:
    """Write X.p2.json (and copy the helper, plus the P2 log if given) next to the recording X.inp."""
    inp = Path(inp)
    paths = p2_paths(inp)
    shutil.copy(HELPER, paths["helper"])
    sc = {
        "format": SIDECAR_FORMAT,
        "inp": inp.name,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "how": how,
        "helper": {"file": str(HELPER.relative_to(ROOT)), "version": helper_version(HELPER),
                   "sha256": sha256(HELPER), "copy": paths["helper"].name},
        "params": params,
        "p2log": paths["log"].name,
        "cfg_from": cfg_from,
        "mame": mame_version(),
    }
    if extra:
        sc.update(extra)
    if log_src and Path(log_src).exists():
        if Path(log_src).resolve() != paths["log"].resolve():
            shutil.copy(log_src, paths["log"])
        sc.update(log_summary(paths["log"]))
    paths["sidecar"].write_text(json.dumps(sc, indent=1) + "\n")
    return paths["sidecar"]


def mame_version(mame: str | None = None) -> str:
    try:
        r = subprocess.run([mame or shutil.which("mame") or "mame", "-version"], capture_output=True,
                           text=True, timeout=30)
        return r.stdout.strip().split()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return "?"


# ------------------------------------------------------------------- P2 logs ---

def read_log(path: Path) -> dict:
    """Parse a p2_helper log: per-vbl (frame, bits), checkpoints, header and end."""
    vbls: list[tuple[int, int]] = []
    chk: dict[int, tuple[int, str, str]] = {}
    header: list[str] = []
    end = None
    with open(path) as fh:
        for line in fh:
            if line.startswith("#"):
                header.append(line[1:].strip())
                continue
            w = line.split()
            if not w:
                continue
            if w[0] == "c":
                chk[int(w[1])] = (int(w[2]), w[3], w[4])
            elif w[0] == "e":
                end = (int(w[1]), int(w[2]))
            else:
                v = int(w[0])
                if v != len(vbls):
                    raise ValueError(f"{path}: vbl {v} out of sequence (expected {len(vbls)})")
                vbls.append((int(w[1]), int(w[2], 16)))
    return {"vbls": vbls, "chk": chk, "header": header, "end": end}


def log_summary(path: Path) -> dict:
    lg = read_log(path)
    v = lg["vbls"]
    return {"log_vbls": len(v), "log_last_frame": v[-1][0] if v else None,
            "log_checkpoints": len(lg["chk"]), "log_params": next(
                (h[len("params "):] for h in lg["header"] if h.startswith("params ")), None),
            "log_closed": lg["end"] is not None}


def compare_logs(expected: Path, got: Path) -> dict:
    """Compare a replayed P2 log with the recorded one over their common vbls."""
    e, g = read_log(expected), read_log(got)
    ev, gv = e["vbls"], g["vbls"]
    n = min(len(ev), len(gv))
    res = {"expected": str(expected), "got": str(got), "expected_vbls": len(ev), "got_vbls": len(gv),
           "compared_vbls": n, "first_mismatch": None, "checkpoints_compared": 0,
           "first_checkpoint_mismatch": None, "params_expected": None, "params_got": None}
    for lg, key in ((e, "params_expected"), (g, "params_got")):
        res[key] = next((h[len("params "):] for h in lg["header"] if h.startswith("params ")), None)
    for i in range(n):
        if ev[i] != gv[i]:
            res["first_mismatch"] = {"vbl": i, "expected_frame": ev[i][0], "got_frame": gv[i][0],
                                     "expected_bits": f"{ev[i][1]:02x}", "got_bits": f"{gv[i][1]:02x}"}
            break
    for v in sorted(set(e["chk"]) & set(g["chk"])):
        if v >= n:
            continue
        res["checkpoints_compared"] += 1
        if e["chk"][v] != g["chk"][v] and res["first_checkpoint_mismatch"] is None:
            res["first_checkpoint_mismatch"] = {"vbl": v, "expected": list(e["chk"][v]), "got": list(g["chk"][v])}
    res["complete"] = len(gv) >= len(ev) - 2
    res["ok"] = n > 0 and res["first_mismatch"] is None and res["first_checkpoint_mismatch"] is None
    return res


def describe_compare(r: dict) -> str:
    cov = f"{r['compared_vbls']:,} of {r['expected_vbls']:,} recorded vbls, {r['checkpoints_compared']} RAM checkpoints"
    if r["ok"]:
        return f"P2 log MATCHES the recording ({cov}{'' if r['complete'] else '; replay stopped early'})"
    if r["first_mismatch"]:
        m = r["first_mismatch"]
        return (f"P2 log MISMATCH at vbl {m['vbl']} (frame {m['expected_frame']} recorded / {m['got_frame']} "
                f"replayed): recorded bits {m['expected_bits']}, replayed {m['got_bits']} ({cov})")
    if r["first_checkpoint_mismatch"]:
        m = r["first_checkpoint_mismatch"]
        return f"RAM checkpoint MISMATCH at vbl {m['vbl']}: {m['expected']} vs {m['got']} ({cov})"
    return f"P2 log: nothing to compare ({cov})"


# ---------------------------------------------------------------------- main ---

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lua", help="Lua autoboot script (optional with --p2: then only the helper runs)")
    ap.add_argument("--out", required=True, help="output directory (exported as MUG_OUT)")
    ap.add_argument("--frames", type=int, default=0, help="frames to run; the script should exit at this frame")
    ap.add_argument("--seconds", type=int, default=0, help="hard emulated-time limit (default: frames/60 + 5)")
    ap.add_argument("--playback", help="path to a MAME .inp file to replay")
    ap.add_argument("--record", help="record a MAME .inp to this path (headless tests; must not exist)")
    ap.add_argument("--cfg-from", help="directory with mugsmash.cfg (DIP settings) to copy in; needed for faithful .inp playback")
    ap.add_argument("--nvram-from", help="directory with nvram to copy in")
    ap.add_argument("--pre-lua", action="append", default=[], help="Lua script to load before --lua (repeatable)")
    ap.add_argument("--p2", nargs="?", const="auto", metavar="SIDECAR",
                    help="load the P2 helper first; with --playback, parameters come from the recording's sidecar "
                         "(default <inp>.p2.json) and the replayed P2 log is checked against the recorded one")
    ap.add_argument("--p2-params", help="P2 helper parameters 'k=v,...' (instead of the sidecar's)")
    ap.add_argument("--p2-expect", help="recorded P2 log to compare with (default: the sidecar's)")
    ap.add_argument("--debug", action="store_true", help="enable debugger core (needed for trace/bpset); slower")
    ap.add_argument("--video", action="store_true", help="render video (needed for screen:pixels()); -video soft into SDL's dummy driver, no window")
    ap.add_argument("--wav", help="write audio to this wav file")
    ap.add_argument("--mame", default=shutil.which("mame") or "mame")
    ap.add_argument("extra", nargs="*", help="extra MAME args after --")
    a = ap.parse_args()

    if not a.lua and not a.p2:
        ap.error("--lua is required (unless --p2 is given)")
    if a.record and a.playback:
        ap.error("--record and --playback exclude each other")
    if (a.p2_params or a.p2_expect) and not a.p2:
        ap.error("--p2-params/--p2-expect need --p2")
    rec_dest = Path(a.record).resolve() if a.record else None
    if rec_dest and rec_dest.exists():
        ap.error(f"{rec_dest} exists; not overwriting a recording")

    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    # P2 helper: which file, which parameters, which log to check against
    p2_env: dict[str, str] = {}
    chain = [Path(p).resolve() for p in a.pre_lua]
    expect = Path(a.p2_expect).resolve() if a.p2_expect else None
    p2_params = a.p2_params
    if a.p2:
        helper = HELPER
        sidecar = None
        if a.p2 != "auto":
            sidecar = Path(a.p2).resolve()
        elif a.playback and p2_paths(Path(a.playback).resolve())["sidecar"].exists():
            sidecar = p2_paths(Path(a.playback).resolve())["sidecar"]
        if sidecar:
            sc = read_sidecar(sidecar)
            helper = pick_helper(sc, sidecar)
            if p2_params is None:
                p2_params = sc["params"]
            elif p2_params != sc["params"]:
                print(f"note: --p2-params differ from the recording's ({sc['params']!r})", file=sys.stderr)
            if expect is None and (sidecar.parent / sc["p2log"]).exists():
                expect = sidecar.parent / sc["p2log"]
        elif a.playback:
            print("note: no P2 sidecar for this recording; the helper runs with "
                  f"{'--p2-params' if p2_params else 'its defaults'} and nothing is verified", file=sys.stderr)
        print(f"P2 helper: {helper} (params {p2_params!r}{', sidecar ' + str(sidecar) if sidecar else ''})",
              file=sys.stderr)
        p2_env = {"P2_PARAMS": p2_params or "", "P2_LOG": str(out / "p2log.txt"),
                  "P2_STATS": str(out / "p2stats.json")}
        (out / "p2log.txt").unlink(missing_ok=True)
        chain.insert(0, helper)
    if a.lua:
        chain.append(Path(a.lua).resolve())
    autoboot = chain[0] if len(chain) == 1 else CHAIN

    (ROOT / "build" / "mame").mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=ROOT / "build" / "mame"))
    for d in ("cfg", "nvram", "snap", "inp", "diff", "sta"):
        (work / d).mkdir(parents=True, exist_ok=True)
    if a.cfg_from:
        for f in Path(a.cfg_from).glob("*.cfg"):
            shutil.copy(f, work / "cfg" / f.name)
    if a.nvram_from:
        shutil.copytree(a.nvram_from, work / "nvram", dirs_exist_ok=True)

    seconds = a.seconds or (a.frames // 60 + 5 if a.frames else 60)
    cmd = [
        a.mame, "mugsmash",
        "-rompath", str(ROMPATH),
        "-cfg_directory", str(work / "cfg"),
        "-nvram_directory", str(work / "nvram"),
        "-snapshot_directory", str(work / "snap"),
        "-diff_directory", str(work / "diff"),
        "-state_directory", str(work / "sta"),
        "-input_directory", str(work / "inp"),
        "-skip_gameinfo", "-nothrottle", "-noreadconfig",
        "-sound", "none" if not a.wav else "auto",
        "-seconds_to_run", str(seconds),
        "-autoboot_script", str(autoboot),
    ]
    if a.video:
        cmd += ["-video", "soft", "-window", "-nomaximize"]
    else:
        cmd += ["-video", "none"]
    if a.wav:
        cmd += ["-wavwrite", str(Path(a.wav).resolve())]
    if a.debug:
        cmd += ["-debug", "-debugger", "none"]
    if a.playback:
        inp = Path(a.playback).resolve()
        shutil.copy(inp, work / "inp" / inp.name)
        cmd += ["-playback", inp.name]
    if rec_dest:
        cmd += ["-record", rec_dest.name]
    cmd += a.extra

    env = dict(os.environ, MUG_ROOT=str(ROOT), MUG_OUT=str(out), MUG_FRAMES=str(a.frames), MUG_DEBUG="1" if a.debug else "0")
    env.update(p2_env)
    if len(chain) > 1:
        env["MUG_CHAIN"] = ";".join(str(p) for p in chain)
    # Always keep MAME away from the macOS window server: otherwise every instance
    # registers as a GUI app after ~10 s and steals keyboard focus. --video renders
    # into SDL's dummy framebuffer, which is enough for screen:pixels() and snapshots
    # (checked: 320x240 frame content and PNG snapshots). Interactive sessions are
    # started by tools/mame/play.py, not by this runner.
    env.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    print("+", " ".join(cmd), file=sys.stderr)
    r = subprocess.run(cmd, env=env, cwd=work)
    rc = r.returncode
    if rec_dest:
        made = work / "inp" / rec_dest.name
        if rc != 0:
            print(f"error: MAME exited with {rc}; recording discarded", file=sys.stderr)
        elif made.exists():
            rec_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(made, rec_dest)
            if a.p2:
                cfg = Path(a.cfg_from).resolve() if a.cfg_from else None
                cfg_rel = None if cfg is None else str(cfg.relative_to(ROOT)) if ROOT in cfg.parents else str(cfg)
                write_sidecar(rec_dest, p2_params or "", out / "p2log.txt", cfg_from=cfg_rel,
                              how="tools/mame/run.py --record (headless)")
            print(f"recorded {rec_dest}", file=sys.stderr)
        else:
            print(f"error: MAME wrote no {made.name}", file=sys.stderr)
            rc = rc or 1
    shutil.rmtree(work, ignore_errors=True)

    if a.p2 and expect is not None:
        got = out / "p2log.txt"
        if not got.exists():
            print(f"P2 check: no replayed log {got}", file=sys.stderr)
            return rc or 3
        res = compare_logs(expect, got)
        (out / "p2verify.json").write_text(json.dumps(res, indent=1) + "\n")
        print(describe_compare(res), file=sys.stderr)
        if not res["ok"] and rc == 0:
            rc = 3
    return rc


if __name__ == "__main__":
    sys.exit(main())
