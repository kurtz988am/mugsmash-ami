#!/usr/bin/env python3
"""Play Mug Smashers in MAME with the deterministic player-2 helper, and check the recordings.

Instructions for recording: docs/recording-2p.md. The helper is tools/mame/lua/p2_helper.lua.

  play.py record NAME [--params K=V,..] [--window]   play P1 with a visible MAME, recording
                                                      rec/inp/NAME.inp (+ NAME.p2.json sidecar,
                                                      NAME.p2log, NAME.p2_helper.lua)
  play.py practice [--params K=V,..] [--window]      the same without recording
  play.py verify rec/inp/NAME.inp [--frames N]       replay headless with the helper, check that
                                                      P2's inputs and the RAM checkpoints repeat,
                                                      print P2 statistics (exit 0 = match)
  play.py selftest [--frames N] [--behaviour-frames N]  headless record -> replay determinism test
                                                      and a P2 behaviour run on full2's P1 inputs

record/practice open a window and take the keyboard: they are for the person playing. Every
other subcommand runs MAME through tools/mame/run.py (SDL dummy drivers, no window).
--dry-run prints the MAME command of record/practice without starting it.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as mrun  # noqa: E402  (tools/mame/run.py: sidecar and log helpers)

ROOT = mrun.ROOT
PY = sys.executable
RUN = ROOT / "tools" / "mame" / "run.py"
REC_INP = ROOT / "rec" / "inp"
REC_CFG = ROOT / "rec" / "cfg"
FULL2 = REC_INP / "full2.inp"
PLAY_DIR = ROOT / "build" / "play"
SELFTEST_DIR = ROOT / "build" / "p2helper" / "selftest"


# ----------------------------------------------------------------- .inp files ---

def inp_frames(path: Path) -> list[tuple[int, int, int, int]]:
    """Per-frame port values (IN0-IN3 as the game reads them) of a MAME 0.289 .inp for mugsmash.

    Format: 64-byte header, then a zlib stream of frame records: s32 seconds, s64 attoseconds,
    u32 speed, then per port (IN0..IN3) u32 default value and u32 pressed bits."""
    b = Path(path).read_bytes()
    if b[:8] != b"MAMEINP\0":
        raise SystemExit(f"{path}: not a MAME .inp file")
    d = zlib.decompress(b[64:])
    out = []
    for off in range(0, len(d) - 47, 48):
        r = struct.unpack_from("<iqI8I", d, off)
        out.append(tuple((r[3 + 2 * k] ^ r[4 + 2 * k]) & 0xFFFF for k in range(4)))
    return out


# --------------------------------------------------------- interactive MAME ---

def mame_interactive_cmd(a, workdir: Path, record_name: str | None) -> list[str]:
    cmd = [shutil.which("mame") or "mame", "mugsmash",
           "-rompath", str(ROOT / "arc"),
           "-cfg_directory", str(workdir / "cfg"),
           "-nvram_directory", str(workdir / "nvram"),
           "-state_directory", str(workdir / "sta"),
           "-diff_directory", str(workdir / "diff"),
           "-snapshot_directory", str(PLAY_DIR / "snap"),
           "-skip_gameinfo", "-noreadconfig", "-norewind", "-noautosave",
           "-autoboot_script", str(mrun.HELPER)]
    cmd += ["-window", "-nomaximize"] if a.window else ["-nowindow"]
    if record_name:
        cmd += ["-input_directory", str(REC_INP), "-record", record_name]
    return cmd


def check_params(params: str) -> None:
    """Reject unknown helper parameters before MAME starts (the helper would stop with an error)."""
    m = re.search(r"^local KEYS = \{([^}]*)\}", mrun.HELPER.read_text(), re.M)
    keys = set(re.findall(r'"(\w+)"', m.group(1))) if m else set()
    for item in filter(None, re.split(r"[,\s]+", params)):
        k, eq, v = item.partition("=")
        if not eq or k not in keys:
            raise SystemExit(f"--params: unknown or malformed '{item}'; known keys: {', '.join(sorted(keys))}")


def interactive(a, record: bool) -> int:
    check_params(a.params or "")
    if record:
        name = a.name[:-4] if a.name.endswith(".inp") else a.name
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
            raise SystemExit("NAME: letters, digits, '_', '-', '.' only (no path)")
        inp = REC_INP / f"{name}.inp"
        taken = [p for p in [inp, *mrun.p2_paths(inp).values()] if p.exists()]
        if taken:
            raise SystemExit(f"{taken[0]} exists: choose another name (recordings are never overwritten)")
        run_dir = PLAY_DIR / name
        log = mrun.p2_paths(inp)["log"]
    else:
        name = None
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        run_dir = PLAY_DIR / f"practice-{stamp}"
        inp = None
        log = run_dir / "p2log.txt"
    params = a.params or ""
    cfg_from = Path(a.cfg_from).resolve()
    if not (cfg_from / "mugsmash.cfg").exists():
        raise SystemExit(f"{cfg_from}/mugsmash.cfg not found (it holds the Free Play DIP setting)")
    cfg_rel = str(cfg_from.relative_to(ROOT)) if ROOT in cfg_from.parents else str(cfg_from)
    workdir = run_dir / "mame"
    cmd = mame_interactive_cmd(a, workdir, f"{name}.inp" if record else None)
    env = {k: v for k, v in os.environ.items() if k not in ("SDL_VIDEODRIVER", "SDL_AUDIODRIVER")}
    env.update(MUG_ROOT=str(ROOT), P2_PARAMS=params, P2_LOG=str(log),
               P2_STATS=str(run_dir / "p2stats.json"), P2_OSD="1")
    if a.dry_run:
        print("P2_PARAMS=%r P2_LOG=%s P2_OSD=1" % (params, log))
        print(" ".join(cmd))
        return 0
    for d in ("cfg", "nvram", "sta", "diff"):
        (workdir / d).mkdir(parents=True, exist_ok=True)
    (PLAY_DIR / "snap").mkdir(parents=True, exist_ok=True)
    for f in cfg_from.glob("*.cfg"):
        shutil.copy(f, workdir / "cfg" / f.name)
    if record:
        REC_INP.mkdir(parents=True, exist_ok=True)
        # written before MAME starts, so the parameters survive even if the session crashes
        sc = mrun.write_sidecar(inp, params, None, cfg_from=cfg_rel,
                                how="tools/mame/play.py record (interactive)")
        print(f"recording {inp.relative_to(ROOT)}; sidecar {sc.relative_to(ROOT)}")
    print("starting MAME: play P1 (P2 is the helper). Esc quits. Do not use save states, rewind or reset.")
    r = subprocess.run(cmd, env=env, cwd=workdir)
    if record:
        if inp.exists() and log.exists():
            mrun.write_sidecar(inp, params, log, cfg_from=cfg_rel,
                               how="tools/mame/play.py record (interactive)")
            s = mrun.log_summary(log)
            print(f"\nrecorded {inp.relative_to(ROOT)}: {s['log_vbls']:,} vbls "
                  f"({s['log_vbls'] / 60 / 60:.1f} min){'' if s['log_closed'] else ' (P2 log not closed: MAME crashed?)'}")
            print(f"verify it with:\n  tools/.venv/bin/python tools/mame/play.py verify {inp.relative_to(ROOT)}")
        else:
            print(f"\nno recording written ({inp.relative_to(ROOT)} or its P2 log is missing); MAME exit code {r.returncode}")
            if not inp.exists():
                # only the files this launcher wrote a moment ago, so the name can be used again
                for k in ("sidecar", "helper", "log"):
                    mrun.p2_paths(inp)[k].unlink(missing_ok=True)
    stats = run_dir / "p2stats.json"
    if stats.exists():
        print_stats(json.loads(stats.read_text()))
    return r.returncode


# -------------------------------------------------------------------- verify ---

def run_tool(args: list[str], env_extra: dict | None = None, log: Path | None = None) -> subprocess.Popen:
    env = dict(os.environ, **(env_extra or {}))
    fh = open(log, "w") if log else None
    return subprocess.Popen([PY, str(RUN), *args], env=env, stdout=fh or subprocess.DEVNULL,
                            stderr=subprocess.STDOUT if fh else subprocess.DEVNULL)


def print_stats(s: dict, title: str = "P2 statistics") -> None:
    v = max(s.get("vbls", 0), 1)
    pp = max(s.get("p2_in_play", 0), 1)
    print(f"{title}:")
    print(f"  vbls {s['vbls']:,} ({s['vbls'] / 3600:.1f} min); P2 in the game {s['p2_in_game'] / v:.0%}, "
          f"in play {s['p2_in_play'] / v:.0%} (P1 in play {s['p1_in_play'] / v:.0%})")
    print(f"  joins {s['joins']}, continues {s['continues']}, deaths {s['deaths']}, hits taken {s['hits_taken']} "
          f"(health lost {s['health_lost']}), start presses {s['start_presses']}")
    print(f"  attacks {s['attacks']} ({s['attacks'] / pp * 3600:.0f}/min in play; specials {s['specials']}, "
          f"back {s['back_attacks']}), jumps {s['jumps']}, score +{s['score_gained'] * 100:,}")
    print(f"  distance to P1 mean {s['dist_mean']:.0f} px {s['dist_hist']}; off screen {s['off_screen']} vbls; "
          f"stuck escapes {s['stuck_escapes']}; fighting {s['fights'] / pp:.0%} of play, "
          f"mean enemies on screen {s['enemies_sum'] / pp:.2f}")


def verify(a) -> int:
    inp = Path(a.inp).resolve()
    paths = mrun.p2_paths(inp)
    if not paths["sidecar"].exists():
        raise SystemExit(f"{paths['sidecar']} not found: not a 2P helper recording (or the sidecar was moved)")
    sc = mrun.read_sidecar(paths["sidecar"])
    out = Path(a.out).resolve() if a.out else ROOT / "build" / "p2helper" / "verify" / inp.stem
    if out.exists():
        shutil.rmtree(out)
    n = len(inp_frames(inp))
    frames = a.frames or 0
    seconds = (frames or n) // 60 + 30
    cfg = Path(sc.get("cfg_from") or REC_CFG)
    cfg = cfg if cfg.is_absolute() else ROOT / cfg
    args = ["--p2", "--playback", str(inp), "--cfg-from", str(cfg),
            "--frames", str(frames), "--seconds", str(seconds), "--out", str(out), "--", "-exit_after_playback"]
    print(f"replaying {inp.name}: {n:,} frames ({n / 3600:.1f} min of game time), headless ...")
    out.parent.mkdir(parents=True, exist_ok=True)
    runlog = out.parent / f"{inp.stem}.run.log"
    rc = run_tool(args, log=runlog).wait()
    vj = out / "p2verify.json"
    if not vj.exists():
        print(f"FAIL: no verification result (MAME exit code {rc}); see {runlog}")
        return 1
    res = json.loads(vj.read_text())
    print(mrun.describe_compare(res))
    st = out / "p2stats.json"
    if st.exists():
        print_stats(json.loads(st.read_text()))
    ok = res["ok"] and (res["complete"] or frames)
    print("OK: the recording replays exactly" if ok else "FAIL: the replay does not reproduce the recording")
    return 0 if ok else 1


# ------------------------------------------------------------------ selftest ---

P1_DRIVER = r'''-- selftest P1 driver (generated by tools/mame/play.py selftest).
-- ST_MODE=drive: presses P1's inputs through MAME's ioport fields, so -record stores them in the
--   .inp like a person's keys; ST_P1 has one line per frame (hex bits 01 R, 02 L, 04 U, 08 D,
--   10 B1, 20 B2, 40 B3, 80 start).  ST_MODE=check: inputs come from the .inp being replayed.
-- Both modes hash work RAM and sprite RAM at the IRQ entry of every ST_HASH_EVERY-th vbl
-- (hashes.txt) and end the run at MUG_FRAMES.
local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES") or "0")
local mode = os.getenv("ST_MODE") or "check"
local every = tonumber(os.getenv("ST_HASH_EVERY") or "500")
local m = manager.machine
local sp = m.devices[":maincpu"].spaces["program"]
local scr = m.screens[":screen"]
local seq = {}
if mode == "drive" then
  for line in io.lines(os.getenv("ST_P1")) do seq[#seq + 1] = tonumber(line, 16) end
end
local names = {"P1 Right", "P1 Left", "P1 Up", "P1 Down", "P1 Button 1", "P1 Button 2", "P1 Button 3", "1 Player Start"}
local fields = {}
for i, n in ipairs(names) do fields[i] = m.ioport.ports[":IN0"].fields[n] end
local function fnv(lo, hi)
  local h = 0x811c9dc5
  for a = lo, hi, 4 do h = ((h ~ sp:read_direct_u32(a)) * 0x01000193) & 0xffffffff end
  return h
end
local hf = io.open(out .. "/hashes.txt", "w")
local vbl = -1
ST_TAP = sp:install_read_tap(0x78, 0x7b, "st_vec", function(off)
  if off ~= 0x78 then return end
  vbl = vbl + 1
  if vbl % every == 0 then
    hf:write(string.format("%d %d %08x %08x\n", vbl, scr:frame_number(), fnv(0x1c0000, 0x1cfffc), fnv(0x200000, 0x203ffc)))
  end
end)
local done = false
local function close() if not done then done = true; hf:close() end end
ST_STOP = emu.add_machine_stop_notifier(close)
ST_FRAME = emu.add_machine_frame_notifier(function()
  local f = scr:frame_number()
  if mode == "drive" then
    local v = seq[f + 2] or 0
    for i = 1, 8 do
      if (v >> (i - 1)) & 1 == 1 then fields[i]:set_value(1) else fields[i]:clear_value() end
    end
  end
  if frames > 0 and f >= frames then close(); m:exit() end
end)
'''


def p1_pattern(n: int) -> list[int]:
    """P1 inputs when full2.inp is absent: start, then walk right with punches and depth changes."""
    seq, x = [], 12345
    for f in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        v = 0x80 if 120 <= f < 126 else 0
        if f >= 700:
            v |= 0x01 if (f // 240) % 4 != 3 else 0x02
            v |= 0x10 if f % 6 < 2 else 0
            v |= (0x04, 0x08, 0, 0)[(f // 90) % 4]
            if x % 400 == 0:
                v |= 0x20
        seq.append(v)
    return seq


def selftest(a) -> int:
    out = Path(a.out).resolve()
    if ROOT / "build" not in out.parents:
        raise SystemExit("--out must be under build/")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    driver = out / "p1_driver.lua"
    driver.write_text(P1_DRIVER)
    n = a.frames
    if FULL2.exists():
        p1 = [w[0] for w in inp_frames(FULL2)[: n + 2]]
        p1 = [(~v) & 0xFF for v in p1]          # IN0 is active low: pressed bits
        src = f"P1 inputs of {FULL2.relative_to(ROOT)} frames 0-{n}"
    else:
        p1 = p1_pattern(n + 2)
        src = "a scripted P1 pattern (full2.inp not found)"
    (out / "p1_inputs.txt").write_text("".join(f"{v:02x}\n" for v in p1))
    cfg = ["--cfg-from", str(REC_CFG)] if REC_CFG.exists() else []
    result: dict = {"frames": n, "p1_source": src}
    print(f"selftest in {out.relative_to(ROOT)}; P1 = {src}")

    # 1. record: P1 through ioport fields (stored in the .inp), P2 by the helper
    rec = out / "rec.inp"
    p = run_tool(["--p2", "--lua", str(driver), "--frames", str(n), *cfg, "--record", str(rec),
                  "--out", str(out / "record")], {"ST_MODE": "drive", "ST_P1": str(out / "p1_inputs.txt")},
                 log=out / "record.log")
    if p.wait() != 0 or not rec.exists():
        print("FAIL: recording failed, see record.log")
        return 1
    print(f"  recorded {rec.name} ({rec.stat().st_size:,} bytes) with sidecar {mrun.p2_paths(rec)['sidecar'].name}")

    # 2. two replays of the recording + two behaviour runs on full2 (4 MAME processes at once)
    jobs = {}
    for k in ("play1", "play2"):
        jobs[k] = run_tool(["--p2", "--lua", str(driver), "--playback", str(rec), "--frames", str(n), *cfg,
                            "--out", str(out / k), "--", "-exit_after_playback"], {"ST_MODE": "check"},
                           log=out / f"{k}.log")
    bn = a.behaviour_frames
    if FULL2.exists() and bn:
        for k in ("behaviour_a", "behaviour_b"):
            jobs[k] = run_tool(["--p2", "--p2-params", a.params or "", "--lua", str(driver), "--playback", str(FULL2),
                                "--frames", str(bn), "--seconds", str(bn // 60 + 30), *cfg, "--out", str(out / k),
                                "--", "-exit_after_playback"], {"ST_MODE": "check"}, log=out / f"{k}.log")
    rcs = {k: j.wait() for k, j in jobs.items()}

    ok = True
    ref = (out / "record" / "hashes.txt").read_text()
    for k in ("play1", "play2"):
        same_hash = (out / k / "hashes.txt").exists() and (out / k / "hashes.txt").read_text() == ref
        vj = out / k / "p2verify.json"
        v = json.loads(vj.read_text()) if vj.exists() else {"ok": False, "compared_vbls": 0, "checkpoints_compared": 0}
        same_stats = (out / k / "p2stats.json").read_bytes() == (out / "record" / "p2stats.json").read_bytes()
        result[k] = {"rc": rcs[k], "ram_hashes_equal": same_hash, "hash_points": ref.count("\n"),
                     "p2_log_ok": v["ok"], "p2_vbls_compared": v["compared_vbls"],
                     "p2_checkpoints": v["checkpoints_compared"], "p2_stats_equal": same_stats}
        good = same_hash and v["ok"] and v.get("complete", False) and same_stats
        ok &= good
        print(f"  {k}: {'PASS' if good else 'FAIL'}  work+sprite RAM hashes at {ref.count(chr(10))} vbls "
              f"{'equal' if same_hash else 'DIFFER'}; {mrun.describe_compare(v) if 'expected_vbls' in v else 'no P2 check'}; "
              f"P2 stats {'equal' if same_stats else 'DIFFER'}")
    if "behaviour_a" in jobs:
        sa, sb = out / "behaviour_a" / "p2stats.json", out / "behaviour_b" / "p2stats.json"
        same = sa.exists() and sb.exists() and sa.read_bytes() == sb.read_bytes() and \
            (out / "behaviour_a" / "p2log.txt").read_bytes() == (out / "behaviour_b" / "p2log.txt").read_bytes()
        result["behaviour_runs_identical"] = same
        ok &= same
        if sa.exists():
            s = json.loads(sa.read_text())
            result["behaviour"] = s
            print_stats(s, f"  behaviour on full2's P1 inputs, {bn:,} frames (two runs "
                           f"{'identical' if same else 'DIFFER'})")
            active = s["p2_in_play"] > 0.5 * s["vbls"] and s["attacks"] > 0 and s["joins"] >= 1
            result["behaviour_active"] = active
            ok &= active
    (out / "selftest.json").write_text(json.dumps(result, indent=1) + "\n")
    print("SELFTEST PASS" if ok else "SELFTEST FAIL")
    return 0 if ok else 1


# ---------------------------------------------------------------------- main ---

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("record", "practice"):
        s = sub.add_parser(name, help=f"{name} with a visible MAME (for the person playing)")
        if name == "record":
            s.add_argument("name", help="recording name: writes rec/inp/NAME.inp and its P2 files")
        s.add_argument("--params", default="", help="P2 helper parameters 'k=v,...' (default: the helper's defaults)")
        s.add_argument("--window", action="store_true", help="windowed instead of full screen")
        s.add_argument("--cfg-from", default=str(REC_CFG), help="cfg directory to start from (copied; default rec/cfg)")
        s.add_argument("--dry-run", action="store_true", help="print the MAME command, do not start it")
    s = sub.add_parser("verify", help="replay a 2P recording headless and check it")
    s.add_argument("inp")
    s.add_argument("--frames", type=int, default=0, help="stop after this many frames (default: whole recording)")
    s.add_argument("--out", help="output directory (default build/p2helper/verify/NAME)")
    s = sub.add_parser("selftest", help="headless determinism and behaviour test")
    s.add_argument("--frames", type=int, default=6000, help="length of the test recording")
    s.add_argument("--behaviour-frames", type=int, default=36000, help="length of the full2 behaviour runs (0 = skip)")
    s.add_argument("--params", default="", help="helper parameters for the behaviour runs")
    s.add_argument("--out", default=str(SELFTEST_DIR))
    a = ap.parse_args(argv)
    if a.cmd == "record":
        return interactive(a, record=True)
    if a.cmd == "practice":
        return interactive(a, record=False)
    if a.cmd == "verify":
        return verify(a)
    return selftest(a)


if __name__ == "__main__":
    sys.exit(main())
