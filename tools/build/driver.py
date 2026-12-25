#!/usr/bin/env python3
"""tools/build/driver.py: the release build in Python, as a list of steps (deferred 293, decision 154).

tools/prepare.sh, tools/build/release.sh and tools/build/mkwhd.sh call it, with their arguments unchanged
(README.md, "Building"). Each step is a Python command: a script of the tree and its arguments, run with this
driver's interpreter from the tree's root, its output in its own log. The few things the bash scripts did in the
shell (mkdir, cp, cmp / md5, sha1, a JSON read, a grep, ymrender's C++ compile, the two vasm calls) are this
driver's own helpers, steps too (`driver.py do NAME ARGS`), so a web build can run every step in Python.

  driver.py prepare                          the ROM check, the sound chain, the manifest (the data under build/)
  driver.py release OUT                      the program, the disks, the install floppy and its archive, OUT/sha1.txt
  driver.py whd TREE SET OUT.adf [DEFINES]   the install floppy alone (mkwhd.sh's arguments), its archive OUT.lha
  driver.py steps prepare | release OUT | whd TREE SET OUT.adf [DEFINES]
                                             the same steps as JSON, not run (the web builder's recipe reads it)
  driver.py do NAME ARGS                     one helper: mkdir, copy, same, ymrender, instr, vasm, slave, sha1

A step: name, group (a heading), argv (argv[0] a script path relative to the tree; DRIVER is this file), log (the
step's output), weight (its seconds in a cold build, measured on this Intel Mac in session 42: a progress bar's share), native (true for a
step that builds a native tool: ymrender, which a web build replaces with its WebAssembly build). The steps run in
the order listed; each reads only what the earlier ones wrote.
"""
import glob
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import time

DRIVER = "tools/build/driver.py"
ROMS = "arc/mugsmash"
MEASURED = "tools/sound/measured"
VASM = "tools/bin/vasmm68k_mot"
# the product build's flags (the fast profile, the colour rule R3c with its state in fast RAM; README.md)
M2_FLAGS = ("--define M3_DEBUGPAL=0 --force-vbl 2 --boot-line 61 --profile fast --shrink-level 9 --fast-mmu 0"
            " --gate 1 --store none --bank 1 --tables hal").split()
DEFINES = ["PAL_R3C", "R3C_FAST"]
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def step(name, group, argv, log, weight, native=False):
    return {"name": name, "group": group, "argv": argv, "log": log, "weight": weight, "native": native}


def prepare_steps():
    """tools/prepare.sh's steps, from the tree's root; returns (steps, notes)."""
    L, M = "build/prepare", MEASURED
    g1, g2 = "the ROM set (%s)" % ROMS, "the sound"
    s = [step("roms", g1, ["tools/roms.py", ROMS], L + "/roms.log", 1),
         step("z80seq", g2, ["tools/analysis/sound_z80seq.py"], L + "/z80seq.log", 1),
         step("songc", g2, ["tools/sound/songc.py", "--all"], L + "/songc.log", 1),
         step("ymrender", g2, [DRIVER, "do", "ymrender"], L + "/ymrender.log", 2, native=True),
         step("measured", g2, [DRIVER, "do", "copy", M + "/ident/*.json", "build/m5/ident/",
                               M + "/linebal/*.json", "build/m5/linebal/",
                               M + "/played.json", "build/m5/instr/played.json"], L + "/measured.log", 1),
         step("songm", g2, ["tools/sound/songm.py", "--all"], L + "/songm.log", 60),
         step("songs", g2, ["tools/sound/songs.py", "--all"], L + "/songs.log", 1),
         step("oki", g2, ["tools/assets/oki.py", "--used", M + "/oki_used.json"], L + "/oki.log", 1),
         step("instr", g2, [DRIVER, "do", "instr", "11025,8363,5512", "--played", "--attack", "auto"],
              L + "/instr.log", 62),
         step("s10port", g2, ["tools/sound/s10port.py"], L + "/s10port.log", 1),
         step("roles", g2, ["tools/sound/roles.py"], L + "/roles.log", 1),
         step("manifest", g2, ["tools/sound/manifest.py"], L + "/manifest.log", 1)]
    return s, ["prepared: now tools/build/release.sh OUT"]


def m2_argv(defines, work, out, extra=()):
    return ["tools/build/m2.py", *M2_FLAGS, *[a for d in defines for a in ("--define", d)], *extra,
            "--work", work, "--out", out]


def whd_steps(S, O, defines, group="the install floppy"):
    """mkwhd.sh's steps: MUGW.PRG (the set's payload rebuilt with --define WHD), the slave, MugConv, the floppy O
    and its archive (O without .adf + .lha). S: the set (S/pset, S/m2/prod.work/payload.bin); work files in O without
    .adf + _w."""
    W = O[:-4] + "_w" if O.endswith(".adf") else O + "_w"
    A = (O[:-4] if O.endswith(".adf") else O) + ".lha"
    return [step("whd_dir", group, [DRIVER, "do", "mkdir", W], W + "/mkdir.log", 1),
            step("whd_m0", group, m2_argv(defines, W + "/m0.work", W + "/m0.adf"), W + "/m0.log", 1),
            step("whd_same", group, [DRIVER, "do", "same", W + "/m0.work/payload.bin",
                                     S + "/m2/prod.work/payload.bin"], W + "/same.log", 1),
            step("whd_m2", group, m2_argv(defines, W + "/w.work", W + "/w.adf", ("--define", "WHD")),
                 W + "/w.log", 1),
            step("whd_prg", group, [DRIVER, "do", "copy", W + "/w.work/payload.bin", W + "/MUGW.PRG"],
                 W + "/prg.log", 1),
            step("whd_slave", group, [DRIVER, "do", "slave", W + "/w.work/payload.lst", "-quiet", "-m68020",
                                      "-Fhunkexe", "-nosym", "-DEXPMEM={FAST_ALLOC}", "-o",
                                      W + "/MugSmashers.slave", "src/whd/mug.s"], W + "/slave.log", 1),
            step("whd_conv", group, [DRIVER, "do", "vasm", "-quiet", "-m68020", "-Fhunkexe", "-nosym",
                                     "-Isrc/hal", "-o", W + "/MugConv", "src/whd/conv.s"], W + "/conv.log", 1),
            step("whd_inst", group, ["tools/build/whdinst.py", "build", "--pset", S + "/pset", "--prg",
                                     W + "/MUGW.PRG", "--slave", W + "/MugSmashers.slave", "--conv", W + "/MugConv",
                                     "--readme", "src/whd/README", "--out", O, "--lha", A],
                 W + "/inst.log", 3)]


def release_steps(O):
    """tools/build/release.sh's steps into the new folder O (absolute): its disks, sha1.txt, the work in O/set."""
    S = O + "/set"
    gp, gd = "the program (m2.py)", "the disks (diskset.py)"
    s = [step("set", gp, [DRIVER, "do", "mkdir", S + "/m2"], S + "/mkdir.log", 1),
         step("m2", gp, m2_argv(DEFINES, S + "/m2/prod.work", S + "/m2/prod.adf"), S + "/m2/m2.log", 58),
         step("diskset", gd, ["tools/build/diskset.py", "build", "--out", S + "/pset", "--prg",
                              S + "/m2/prod.work/payload.bin"], S + "/diskset.log", 366),
         step("verify", gd, ["tools/build/diskset.py", "verify", "--out", S + "/pset"], S + "/verify.log", 1),
         step("disks", gd, [DRIVER, "do", "copy"] + [a for d in (1, 2, 3) for a in
                                                       ("%s/pset/mug_m64_d%d.adf" % (S, d),
                                                        "%s/MugSmashers_d%d.adf" % (O, d))], S + "/disks.log", 1)]
    s += whd_steps(S, S + "/inst.adf", DEFINES)
    s.append(step("inst", "the install floppy", [DRIVER, "do", "copy", S + "/inst.adf", O + "/MugSmashers_inst.adf",
                                                 S + "/inst.lha", O + "/MugSmashers_inst.lha"],
                  S + "/inst.log", 1))
    s.append(step("sha1", "the SHA-1s", [DRIVER, "do", "sha1", O], S + "/sha1.log", 1))
    return s, ["done: " + O]


def run(steps, root, notes):
    """Runs the steps in order from root; stops at the first that fails (its log's last lines shown)."""
    group = None
    for st in steps:
        if st["group"] != group:
            group = st["group"]
            print(group + " ...", flush=True)
        log = os.path.join(root, st["log"])
        os.makedirs(os.path.dirname(log), exist_ok=True)
        script = os.path.abspath(__file__) if st["argv"][0] == DRIVER else st["argv"][0]
        t = time.time()
        with open(log, "wb") as f:
            rc = subprocess.run([sys.executable, script, *st["argv"][1:]], cwd=root, stdout=f,
                                stderr=subprocess.STDOUT).returncode
        if rc:
            print("%s failed: %s" % (st["name"], st["log"]))
            with open(log, "rb") as f:
                print("\n".join(f.read().decode("utf-8", "replace").splitlines()[-3:]))
            sys.exit(1)
        print("  %s (%d s)" % (st["name"], time.time() - t), flush=True)
    for n in notes:
        print(n)


# --- the helpers (`driver.py do NAME ARGS`), each run as a step of its own -------------------------------------
def do_mkdir(a):
    for d in a:
        os.makedirs(d, exist_ok=True)


def do_copy(a):
    """copy SRC DST [SRC DST]...: as cp; SRC may be a glob when DST is a folder (ends in /, made if missing)."""
    if not a or len(a) % 2:
        sys.exit("copy: SRC DST pairs")
    for src, dst in zip(a[0::2], a[1::2]):
        srcs = sorted(glob.glob(src)) if glob.has_magic(src) else [src]
        if not srcs:
            sys.exit("copy: no file matches " + src)
        if dst.endswith("/"):
            os.makedirs(dst, exist_ok=True)
        elif len(srcs) != 1:
            sys.exit("copy: %d files to one file %s" % (len(srcs), dst))
        else:
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
        for f in srcs:
            shutil.copy(f, dst)


def md5(p):
    with open(p, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def do_same(a):
    """same A B: A and B byte-equal (the tree builds the set's own payload with WHD off), or exit 1."""
    x, y = md5(a[0]), md5(a[1])
    if x != y:
        sys.exit("the tree's payload %s is not the set's %s: another tree, set or DEFINES" % (x, y))
    print("WHD off = the set's payload (%s)" % x)


def do_ymrender(a):
    """ymrender's native build (tools/sound/ymrender/build.sh's compile): build/m5/bin/ymrender."""
    R = os.getcwd()
    os.makedirs(R + "/build/m5/bin", exist_ok=True)
    cxx = os.environ.get("CXX") or "c++"
    sys.exit(subprocess.run([cxx, "-O2", "-std=c++14", "-I" + R + "/tools/ext/ymfm/src",
                             R + "/tools/sound/ymrender/ymrender.cpp", R + "/tools/ext/ymfm/src/ymfm_opm.cpp",
                             "-o", R + "/build/m5/bin/ymrender"]).returncode)


INSTR_IN = ["tools/sound/instr.py", "tools/sound/songs.py", "tools/sound/songm.py", "tools/sound/resample.py",
            "tools/roms.py", "tools/analysis/sound_patchrender.py", "tools/assets/oki.py", "build/m5/instr_req.json",
            "build/m5/instr/played.json", "build/sound/patches.json", "build/m5/bin/ymrender",
            "tools/wasm/SHA256SUMS"]   # session 45: traced; SHA256SUMS = ymrender.wasm (the web builder's stub is empty)


def do_instr(a):
    """instr ARGS: tools/sound/instr.py make SONGS ARGS, SONGS the list in build/m5/instr_req.json (songs.py's).
    Session 45 (deferred 293): the rates' folders are kept in build/stepcache (tools/build/stepcache.py) by the content
    of what instr reads (INSTR_IN, traced), the sound CPU's ROM, the arguments and the INSTR_ / M5_ switches."""
    with open("build/m5/instr_req.json") as f:
        songs = ",".join(json.load(f)["songs"])
    p = "tools/sound/instr.py"
    sys.path.insert(0, os.path.dirname(os.path.abspath(p)))
    print("songs " + songs, flush=True)

    def build():
        sys.argv = [p, "make", songs, *a]
        try:
            runpy.run_path(p, run_name="__main__")
        except SystemExit as e:             # instr.py ends with sys.exit(main()): 0 / None is a success
            if e.code not in (None, 0):
                raise
    try:
        rates = [str(int(float(r))) for r in a[0].split(",")] if a and not a[0].startswith("-") else []
    except ValueError:
        rates = []
    if not rates or "0" in rates or "--rate" in a:      # --rate auto writes build/m5/instr/auto
        return build()
    import hashlib
    import instr
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import stepcache
    outs = [os.path.relpath(os.path.join(os.environ.get("INSTR_DIR", "build/m5/instr"), r), str(stepcache.ROOT))
            for r in rates]
    k = stepcache.key("instr", [songs, *a, "z80 " + hashlib.sha1(instr.z80()).hexdigest()],
                      stepcache.files(INSTR_IN), ("INSTR_", "M5_"))
    if stepcache.run("instr", k, outs, build):
        print("instr: kept (build/stepcache/instr_%s)" % k[:20], flush=True)


def vasm(args):
    sys.stdout.flush()
    sys.exit(subprocess.run([VASM, *args]).returncode)


def do_vasm(a):
    vasm(a)


def do_slave(a):
    """slave LST ARGS: vasm ARGS with {FAST_ALLOC} replaced by the payload's FAST_ALLOC from its listing LST."""
    with open(a[0], encoding="latin-1") as f:
        m = re.search(r"FAST_ALLOC\t= (\$[0-9A-Fa-f]*)", f.read())
    if not m:
        sys.exit("no FAST_ALLOC in " + a[0])
    print("EXPMEM " + m.group(1))
    vasm([x.replace("{FAST_ALLOC}", m.group(1)) for x in a[1:]])


def do_sha1(a):
    """sha1 DIR: DIR/sha1.txt, the SHA-1 of each DIR/MugSmashers_*.adf and *.lha; printed too."""
    lines = []
    for p in sorted(glob.glob(os.path.join(a[0], "MugSmashers_*.adf")) + glob.glob(os.path.join(a[0], "MugSmashers_*.lha"))):
        with open(p, "rb") as f:
            lines.append("%s  %s\n" % (hashlib.sha1(f.read()).hexdigest(), os.path.basename(p)))
    with open(os.path.join(a[0], "sha1.txt"), "w") as f:
        f.writelines(lines)
    print("".join(lines), end="")


HELPERS = {"mkdir": do_mkdir, "copy": do_copy, "same": do_same, "ymrender": do_ymrender, "instr": do_instr,
           "vasm": do_vasm, "slave": do_slave, "sha1": do_sha1}


# --- the commands ---------------------------------------------------------------------------------------------
def need_tools():
    if not os.access(os.path.join(ROOT, VASM), os.X_OK):
        sys.exit("no %s: run tools/setup.sh first" % VASM)


def plan(a):
    """(steps, notes, root) for: prepare | release OUT | whd TREE SET OUT.adf [DEFINES]; checks the outputs."""
    if a[:1] == ["prepare"] and len(a) == 1:
        return (*prepare_steps(), ROOT)
    if a[:1] == ["release"] and len(a) == 2:
        O = os.path.abspath(a[1])
        if os.path.exists(O):
            sys.exit("exists " + O)
        return (*release_steps(O), ROOT)
    if a[:1] == ["whd"] and len(a) in (4, 5):
        T, S = os.path.abspath(a[1]), os.path.abspath(a[2])
        O = os.path.abspath(a[3])
        W = O[:-4] + "_w" if O.endswith(".adf") else O + "_w"
        for p in (T, S):
            if not os.path.isdir(p):
                sys.exit("no folder " + p)
        for p in (W, O, (O[:-4] if O.endswith(".adf") else O) + ".lha"):
            if os.path.exists(p):
                sys.exit("exists " + p)
        return whd_steps(S, O, (a[4] if len(a) == 5 else "").split()), [], T
    sys.exit(__doc__.split("\n\n")[1])


def main(a):
    if a[:1] == ["do"] and len(a) >= 2 and a[1] in HELPERS:
        return HELPERS[a[1]](a[2:])
    if a[:1] == ["steps"]:
        steps, notes, root = plan(a[1:])
        print(json.dumps({"command": a[1:], "root": root, "steps": steps, "notes": notes}, indent=1))
        return
    steps, notes, root = plan(a)
    if a[0] != "whd":
        need_tools()
    run(steps, root, notes)


if __name__ == "__main__":
    main(sys.argv[1:])
