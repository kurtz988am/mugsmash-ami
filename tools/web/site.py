#!/usr/bin/env python3
"""tools/web/site.py: Mug Smashers' recipe and site for the web disk builder (deferred 293, decision 155).

  tools/.venv/bin/python tools/web/site.py recipe FILE
  tools/.venv/bin/python tools/web/site.py site OUT --wheels DIR [--rdb DIR]

The builder is rom-disk-builder (beside this repository; --rdb, default ../rom-disk-builder, after its `npm ci`): a
static web page that builds the disks in the visitor's browser from their own ROM set, nothing uploaded. "recipe"
writes the builder's recipe (rom-disk-builder's docs/recipe.md) from this tree:
  - inputs: the MAME set's 15 files (tools/roms.py's names and SHA-1s), at arc/mugsmash/ as tools/prepare.sh reads
    them; the page takes them loose or in a zip archive;
  - steps: tools/build/driver.py's prepare and release steps (the release into out/), but its one native step,
    ymrender's C++ compile: the site carries ymrender as WebAssembly in its place;
  - tools: tools/bin/wasm's Shrinkler, ZX0 and ymrender (tools/setup.sh wasm), by tools/wasm/SHA256SUMS; stubs
    (empty files) at the native tools' paths, which the build checks before it calls them;
  - packages: numpy and Pillow (Pyodide's builds);
  - outputs: the three game disks, the install floppy and its archive alone (LhA), with README.md's SHA-1s;
  - each step's weight (its share of the progress bar) and tool calls (its own progress): WEB, measured;
  - persist: the build's own caches, which the page keeps in the visitor's browser after a build and puts back
    before the next (diskset.py's packs and sound blobs, lpic.py's ZX0 pack, m2.py's packs: content-addressed, by
    their data's SHA-1; build/stepcache: songm.py's channel renders and instr.py's samples, by their inputs' contents);
  - tree: the tracked files but docs/ (git ls-files), and the two 68000 unpackers' sources the program's assembly
    includes (tools/src-ext, tools/setup.sh packers);
  - licence_files: LICENSE, NOTICE and the licence texts of the third-party code in the tree.
"site" writes the recipe and runs rom-disk-builder's site/make_site.py into the new folder OUT, with the tools and
their licence texts (tools/src-ext), vasm's source archive (tools/src-ext/dl/vasm.tar.gz, setup.sh asm), Pyodide and
YoWASP's clang from rom-disk-builder's node_modules, and the packages' wheels from --wheels DIR (as Pyodide's release
or CDN serves them; make_site.py checks each against Pyodide's lock file). OUT is then a static site: any web
server serves it (rom-disk-builder's tests/run_site.mjs builds through it in Node).
GPL-3.0-or-later (LICENSE).
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[0:0] = [os.path.join(ROOT, "tools"), os.path.join(ROOT, "tools", "build")]
import driver                                       # noqa: E402  (tools/build/driver.py)
import roms                                         # noqa: E402  (tools/roms.py)

OUT = "out"                                         # the release's folder in the site's tree
PACKAGES = ["numpy", "pillow"]
STUBS = ["tools/bin/vasmm68k_mot", "tools/bin/shrinkler", "tools/bin/zx0", "build/m5/bin/ymrender"]
PERSIST = ["build/diskset_cache", "build/m2/cache",   # the caches kept between visits (diskset.py shrink() / sndlay /
           "build/stepcache"]   # lpic.py zx0(), m2.py shrink(), songm.py audible() and driver.py do instr: stepcache.py)
POOL = {"shrinkler", "zx0"}   # the tools whose calls in a pool run in the page's workers (each reads and writes only the files it is given)
TOOLS = {   # name: (what, licence, source, the licence text's path)
    "shrinkler": ("Shrinkler, Aske Simon Christensen's packer", "its own licence (use, copy and distribute)",
                  "https://github.com/askeksa/Shrinkler", "tools/src-ext/shrinkler/LICENSE.txt"),
    "zx0": ("ZX0, Einar Saukas's packer", "BSD 3-Clause", "https://github.com/einar-saukas/ZX0",
            "tools/src-ext/zx0/LICENSE"),
    "ymrender": ("ymrender, this project's YM2151 renderer (tools/sound/ymrender) with Aaron Giles's ymfm",
                 "GPL-3.0-or-later (ymrender), BSD 3-Clause (ymfm: its licence text here)",
                 "tools/sound/ymrender and tools/ext/ymfm in this project's tree", "tools/ext/ymfm/LICENSE"),
}
EXTRA = ["tools/src-ext/shrinkler/decrunchers/ShrinklerDecompress.S", "tools/src-ext/shrinkler/LICENSE.txt",
         "tools/src-ext/unzx0_68000/unzx0_68000.S", "tools/src-ext/unzx0_68000/LICENSE.md"]
LICENCES = ["LICENSE", "NOTICE", "tools/ext/ymfm/LICENSE", "tools/src-ext/shrinkler/LICENSE.txt",
            "tools/src-ext/unzx0_68000/LICENSE.md"]
DISKS = {"MugSmashers_d1.adf": "game disk 1 of 3", "MugSmashers_d2.adf": "game disk 2 of 3",
         "MugSmashers_d3.adf": "game disk 3 of 3", "MugSmashers_inst.adf": "the WHDLoad install floppy",
         "MugSmashers_inst.lha": "the same install as a plain LhA archive (for a hard drive or an emulator's folder)"}
# each step's seconds and tool calls in the browser's build (session 43: the release built through the site in Node,
# one tool call at a time; build/m7/opt/m45): the progress bar's weights (natively, driver.py's, the packing runs in
# parallel) and each step's own progress; a step not listed: 1 s, no calls counted. diskset's from session 44's
# build with the page's worker pool (Node, 5 workers: 752 s on a machine loaded about 1.4x; about 540 s unloaded)
WEB = {"songc": (2, 0), "songm": (48, 133), "instr": (50, 585), "s10port": (1, 1), "roles": (1, 0), "m2": (61, 6),
       "diskset": (540, 101), "verify": (3, 0), "whd_m0": (1, 4), "whd_m2": (1, 4), "whd_inst": (12, 0)}
REGIONS = {"maincpu": "the main program (68000)", "audiocpu": "the sound program (Z80)", "oki": "the samples",
           "sprites": "the sprites", "bgtiles": "the background tiles"}


def die(msg):
    sys.exit("site.py: " + msg)


def about():
    first = open(os.path.join(ROOT, "NOTICE")).readline().strip()
    m = re.match(r"(.+?) (\d+\.\d+\.\d+.*)$", first) or die("NOTICE's first line: no name and version")
    return {"name": m.group(1), "version": m.group(2), "licence": "GPL-3.0-or-later",
            "text": "An unofficial port of the arcade game Mug Smashers to the Amiga 1200 and other AGA Amigas "
                    "with at least 1 MB of fast RAM. This page builds the port's three game disks, its WHDLoad "
                    "install floppy and the same install as an LhA archive from your own copy of the arcade's "
                    "ROM set (MAME's mugsmash: 15 files, loose or in a zip archive), here in your browser: your "
                    "files are not sent anywhere. With the right files the disks are identical to the release's. "
                    "The first build takes about 15 minutes on a recent computer; the page keeps its work in your "
                    "browser, so a later build takes about a minute. Tested in Chrome and Firefox. This project "
                    "is not affiliated with or endorsed by the owners of Mug Smashers.",
            "links": [{"text": "The port's source", "url": "https://github.com/kurtz988am/mugsmash-ami"},
                      {"text": "The page's builder, rom-disk-builder",
                       "url": "https://github.com/kurtz988am/rom-disk-builder"}]}


def inputs():
    out, seen = [], {}
    for r in roms.ROMSET:
        n = sum(1 for x in roms.ROMSET if x.region == r.region)
        seen[r.region] = seen.get(r.region, 0) + 1
        what = REGIONS[r.region] + (f", part {seen[r.region]} of {n}" if n > 1 else "")
        out.append({"name": r.name, "path": f"arc/mugsmash/{r.name}", "sha1": r.sha1, "what": what})
    return out


def steps():
    pre, _ = driver.prepare_steps()
    rel, _ = driver.release_steps(OUT)
    out = []
    for s in pre + rel:
        if not s.get("native"):
            w, n = WEB.get(s["name"], (1, 0))
            out.append({"name": s["name"], "group": s["group"], "argv": s["argv"], "weight": w, **({"calls": n} if n else {})})
    return out


def outputs():
    text = open(os.path.join(ROOT, "README.md")).read()
    sums = dict((n, h) for h, n in re.findall(r"^([0-9a-f]{40})  (MugSmashers_\S+\.(?:adf|lha))$", text, re.M))
    if sorted(sums) != sorted(DISKS):
        die(f"README.md's SHA-1s: {sorted(sums)}")
    return [{"path": f"{OUT}/{n}", "name": n, "sha1": sums[n], "what": w} for n, w in DISKS.items()]


def tools():
    sums = dict(reversed(x.split()) for x in open(os.path.join(ROOT, "tools/wasm/SHA256SUMS")).read().splitlines() if x)
    return {n: {"sha256": sums[n + ".wasm"], "what": w, "licence": lic, "source": src, **({"pool": True} if n in POOL else {})}
            for n, (w, lic, src, _) in TOOLS.items()}


def tree():
    files = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, check=True).stdout.decode()
    files = [f for f in files.split("\0") if f and not f.startswith("docs/")]
    for f in EXTRA:
        if not os.path.isfile(os.path.join(ROOT, f)):
            die(f"no {f}: run tools/setup.sh packers first")
    return {"root": ".", "files": sorted(files + EXTRA)}


def recipe():
    return {"about": about(), "inputs": inputs(), "packages": PACKAGES, "vasm_name": "vasmm68k_mot",
            "tools": tools(), "stubs": STUBS, "steps": steps(), "outputs": outputs(), "persist": PERSIST,
            "tree": tree(), "licence_files": LICENCES}


def write_recipe(path):
    with open(path, "w") as f:
        json.dump(recipe(), f, indent=1)
        f.write("\n")


def site(out, wheels, rdb):
    if os.path.exists(out):
        die("exists " + out)
    for n in TOOLS:
        if not os.path.isfile(os.path.join(ROOT, "tools/bin/wasm", n + ".wasm")):
            die(f"no tools/bin/wasm/{n}.wasm: run tools/setup.sh wasm first")
    with tempfile.TemporaryDirectory() as t:
        r = os.path.join(t, "recipe.json")
        write_recipe(r)
        cmd = [sys.executable, os.path.join(rdb, "site/make_site.py"), "--project", ROOT, "--recipe", r,
               "--pyodide", os.path.join(rdb, "node_modules/pyodide"), "--wheels", wheels,
               "--clang", os.path.join(rdb, "node_modules/@yowasp/clang"),
               "--vasm-archive", os.path.join(ROOT, "tools/src-ext/dl/vasm.tar.gz"), "--out", out]
        for n, (_, _, _, lic) in TOOLS.items():
            cmd += ["--tool", f"{n}={os.path.join(ROOT, 'tools/bin/wasm', n + '.wasm')}",
                    "--tool-license", f"{n}={os.path.join(ROOT, lic)}"]
        sys.exit(subprocess.run(cmd).returncode)


def main(a):
    if a[:1] == ["recipe"] and len(a) == 2:
        return write_recipe(a[1])
    if a[:1] == ["site"] and len(a) >= 2:
        import argparse
        p = argparse.ArgumentParser(prog="site.py site")
        p.add_argument("out")
        p.add_argument("--wheels", required=True, help="the folder of numpy's and Pillow's Pyodide wheels")
        p.add_argument("--rdb", default=os.path.join(os.path.dirname(ROOT), "rom-disk-builder"))
        o = p.parse_args(a[1:])
        return site(os.path.abspath(o.out), os.path.abspath(o.wheels), os.path.abspath(o.rdb))
    sys.exit(__doc__.split("\n\n")[0])


if __name__ == "__main__":
    main(sys.argv[1:])
