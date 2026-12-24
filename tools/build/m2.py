#!/usr/bin/env python3
"""Milestone 2 build: the user's ROMs -> patched program image + tile store -> HAL + M2 renderer
payload -> bootable ADF. Modelled on tools/build/m1.py; the M2 interfaces are in src/hal/m2api.i,
the chip-RAM map in tools/build/m2map.py and the tile store in tools/build/stores.py.

  tools/.venv/bin/python tools/build/m2.py [--out build/m2/mugsmash-m2.adf]
        [--modules all=real | pf=src/hal/pf.s,spr=stub,...] [--hal work|head|git:REV|PATH]
        [--boot work|head|git:REV|PATH] [--shim auto|on|off] [--define NAME=VALUE]...
        [--store auto|m2|m2_1p|scenario|none|DIR] [--tables auto|hal|s2] [--no-fill-gap]
        [--verify [all|scenario]] [--capture]
        [--blob PATH@ADDR[:bytes]]... [--include PATH]... [--image-data PATH@ADDR]...
        [--roms DIR|ZIP] [--patches TSV]
        [--scenario tools/scenarios/X.json | --dips default|freeplay] [--scheme N[,N]] [--port1 auto|joystick]
        [--credits N]
        [--debug-halt] [--pace CSV | --irqpts CSV] [--force-vbl N] [--boot-line L]
        [--cal-ticks N] [--shrink-level 1..9] [--work DIR] [--jobs N]
  tools/.venv/bin/python tools/build/m2.py --all DIR [--irqpts-dir D]... [same options]
                                                                     (the whole M2 ADF set)

Steps (every output goes under build/, which is gitignored):
  1. tools/build/m2map.py checks the chip-RAM map and generates m2map.i / m2map.json, into the
     build's work directory (used for this build) and into build/m2/gen/ (shared, replaced
     atomically).
  2. tools/roms.py verifies every ROM file by SHA1 and loads the MAME regions.
  3. The maincpu region (512 KB at $000000) is patched with tools/build/m2_patches.tsv (M1's list:
     the M2 baseline adds no game patch).
  4. tools/build/stores.py builds the tile store of the content set (--store) into the work
     directory: directory and blocks in S1, S2 and S3, blank flags in TFLAGS (m2-design 6.3).
  5. The image, the store regions S1, S3 and BLANK, and any --blob files are packed with Shrinkler
     (raw data mode; for store regions both parity modes are tried and the smaller kept; content-
     addressed cache in build/m2/cache, safe with parallel builds).
  6. The HAL (src/hal/hal.s, by default the working-tree file) is assembled with vasm into a
     'MUGP' payload. Its data include (generated) pulls in m2api.i, the M1 shim if the HAL does
     not call r_init (the M1 HAL), the five renderer modules, the scripted-input table, the replay tables, the
     blob table, the packed blobs and the store's S2 image.
  7. tools/amiga/adf.py writes the ADF with the bootblock (src/boot/boot.s, by default the
     working-tree file).

Payload layout at load time (it is read in one piece to LOADADDR by the bootblock):
  $100800  HAL code and data, renderer modules, scripted-input table and replay tables (unless
           they lie in S2, see there), blob table: the resident part, which must end below
           $110000 (the HAL region)
  ...      packed blobs that fit before $110000 (the build splits the largest store blob so that
           its first part fills this gap; --no-fill-gap turns that off), then zero padding
  $110000  the store's S2 image, loaded in place (no unpacking); then the scripted-input
           table and the replay tables, together, if they do not all fit the HAL region (--tables
           auto) or with --tables s2 (the store then leaves room; the HAL reaches them by label)
  ...      the other packed blobs, up to LOAD_LIMIT ($1BFFFF). They lie over $140000-$1BFFFF,
           which the renderer initialises only after unpacking. Dead after the boot.
Checks: the map; the resident part inside the HAL region; S2's in-place part inside S2 and at
MAP_S2; every blob destination inside one region (store blobs: their own region), disjoint from
the other destinations and from the payload; the payload end within LOAD_LIMIT and one disk; the
m2api.i entry points; hal_tick_end at TICK_HOOK. Measured (emulated A1200, KS 3.1, floppy at
real speed): a payload filling the whole window (784,384 bytes, the m1_stage1 exact build plus a
156,144-byte tail of distinct patterned bytes) boots, every tail byte is in chip RAM at vbl 0,
and m1_stage1 runs in exact lockstep, so the bootblock's single read covers every payload the
map allows. Constraint for the HAL: packed blobs lie between the resident part's end and $110000
and above S2 until the unpacking ends, so nothing (stack, scratch, buffers) may write those
ranges before then.

Store (--store): auto (default: the m2 set when the gfx module, the store's only reader, is not
the stub; none with the stub, so stub-module builds keep M1's small payload and short boot; and
the scenario's own store when a replay build's tables must go to S2, T6), m2
(the playable set: title, attract, stage 1, one or two players), m2_1p (one player only),
scenario (the scenario's own tile use: smaller, leaves room for big replay tables), a store
directory (stores.py build --out DIR, or an earlier build's WORK/store), or none. A store
directory is read from DIR itself; its region files must match the sizes and SHA1s in its
store.json, and every tile must decode to its ROM tile, else the build stops. Every store is then
written to WORK/store, and the build packs exactly those files (checked byte for byte against the
store it verifies). A content-set build stops when one of the set's source captures is missing
(stores.py sets --made). --verify checks every scenario's tile use (tools/scenarios/*.json;
`--verify scenario`: only --scenario's) against this build's store, decoding through the RAM
image as gfx_decode does; --capture makes missing MAME captures.

Modules (--modules): each of blit, r_main, pf, spr, gfx is `stub` (src/hal/stub/<name>.s),
`real` (src/hal/<name>.s) or a path. `all=VALUE` sets every module; later items override
earlier ones. Default: all=real (the integrated renderer; T6). Until T6 the default was all=stub,
so that a parallel task never picked up another task's work in progress. Example:
--modules all=stub,pf=src/hal/pf.s  or  --modules all=real,gfx=stub.

HAL and bootblock source (--hal, --boot): `work` = the working-tree file (default since T6),
`head` = the file as committed at git HEAD (read with `git show`, which changes nothing),
`git:REV` = that revision, or a path. `--hal git:1916923` is the M1 HAL (it calls bg_init, so
`--shim auto` adds the M1 shim).

--all DIR builds the M2 ADF set in parallel: DIR/mugsmash-m2.adf (playable: joystick, default coinage: attract until a press, M4 S5),
and for every scenario with an <name>/irqpts.csv (in the --irqpts-dir directories, then
build/m2/irqpts, then build/m1/irqpts) the exact replay build DIR/exact_<name>.adf (--debug-halt,
and M2_STRIPE=1 for the checkers' frame stripe) and the timing build DIR/time_<name>.adf; summary
in DIR/all.json. The other options apply to every build.

The other options are those of m1.py (docs/hal.md section 7, docs/m1.md section 2).
--content s1 (M5 Q5, the playable build only): the stage-1 build: store set s1 (stores.py) and the assembler
symbol CONTENT_S1=1 (src/hal/hal.s: the short attract, the bonus round's end to the attract); default m2p.
With --content s1, --snd-blob is allowed on both profiles and S3's free tail (after the store's S3 blocks, up
to MAP_S3_END) is a piece: the chip build's only one, the fast build's third (after SND_PIECES) (s3i2b).
--define NAME=VALUE passes an assembler symbol (vasm -D) to the whole payload, e.g. module
switches or M2_STRIPE=1. --define PAL_R3C in a --bank 1 build (pal9): R3c's chip routines (src/hal/r_main.s
r3c_cbeg..r3c_cend, run only from PMC in chip RAM) leave the resident part: pass 0 assembles them in place, checks
them position-independent (the fast assemblies A and B equal but for the head's vector) and writes
WORK/r3c_block.bin; every later assembly has R3C_XBLK (left out) and R3C_TAIL: the file in the payload's tail after
fast_reloc, copied to PMC by hal.s hal_r3c before bank_boot (report: fast.r3c_tail). --blob PATH@ADDR unpacks a file to ADDR at boot (Shrinkler; ":bytes"
for byte-oriented data); ADDR must lie in a region of the map that accepts blobs (S1, S2, S3,
TFLAGS), outside the payload window and outside the store's own regions when a store is built.
--include PATH adds a source file to the payload, after the renderer modules (the benchmark
disk, tools/build/bench.py). --image-data PATH@ADDR writes a file into the patched program image
at ADDR before packing; every byte it replaces must be the ROM's $FF fill (docs/analysis/
code-map.md: never read). Both default to nothing, which leaves every M2 build unchanged.

Outputs: OUT.adf, OUT.json (build report), OUT.manifest.json, and the work directory
(default OUT_DIR/OUT_STEM.work/: gen/ includes, payload.bin, payload.lst, image.bin, boot.bin,
store/ with the region images, store.json, tiles.json and the load plan). The report has M1's
keys plus: modules, hal and boot sources, map (version, checks), store (set, id, sizes, free
bytes per region, self-check, where it was built from, SHA1 of each region shipped), layout (the
payload segment by segment), replay_tables, scen_table (bytes; at: hal or s2), blobs (with where each was placed), boot_read_bytes,
store_verify (with --verify), api (every equate of src/hal/m2api.i with its value, for the
Python tools), the payload symbols, and renderer_caches (the cache sizes the renderer assembled
with: spr.s TC_N tile entries, OC_CAP composed units, the cell count; the offline model's
`--caches OUT.json` reads it).
Python tools can also `import m2` and call m2.api_symbols() (m2api.i) and m2map.symbols().
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "amiga"))
sys.path.insert(0, str(ROOT / "tools" / "analysis"))
sys.path.insert(0, str(ROOT / "tools" / "build"))

import roms  # noqa: E402
import adf  # noqa: E402
import m1_scenario  # noqa: E402
import m1  # noqa: E402  (patches, interrupt points, vasm helpers)
import m2map  # noqa: E402
import stores  # noqa: E402

BIN = ROOT / "tools" / "bin"
VASM = BIN / "vasmm68k_mot"
SHRINKLER = BIN / "shrinkler"
SHRINKLER_SRC = ROOT / "tools" / "src-ext" / "shrinkler" / "decrunchers"
HAL_DIR = ROOT / "src" / "hal"
STUB_DIR = HAL_DIR / "stub"
API = HAL_DIR / "m2api.i"
SHIM = STUB_DIR / "m1shim.s"
HAL_PATH = "src/hal/hal.s"
BOOT_PATH = "src/boot/boot.s"
OUT = ROOT / "build" / "m2"
CACHE = Path(os.environ["M2_CACHE"]).resolve() if os.environ.get("M2_CACHE") else OUT / "cache"   # M2_CACHE: tests
PATCHES_M2 = ROOT / "tools" / "build" / "m2_patches.tsv"
PATCHES_M1 = ROOT / "tools" / "build" / "m1_patches.tsv"

MODULES = ("blit", "r_main", "pf", "spr", "gfx")     # include order in the payload
# entry points every complete payload must define (src/hal/m2api.i, section "calls")
API_ENTRIES = {
    # T6: plus r_cpu (the render's CPU clock) and the HAL hooks of m2api.i (r_halt, r_lev6, r_yield;
    # bq_poll, bq_state, bq_parked, bq_start, bq_arm), on T0's request, so a module that lacks one
    # gets this check's message instead of vasm's "undefined symbol". r_pact is an equate: not listed.
    "r_main": ("r_init", "r_vertb", "r_tickend", "r_now", "r_cpu", "r_halt", "r_lev6", "r_yield"),
    "blit": ("bq_init", "bq_begin", "bq_copy8", "bq_cell", "bq_object", "bq_compose", "bq_fill", "bq_end",
             "bq_copy8n", "bq_composen", "bq_objects",
             "bq_submit", "bq_wait", "bq_poll", "bq_state", "bq_parked", "bq_start", "bq_arm"),
    "pf": ("pf_init", "pf_view", "pf_snap", "pf_prepare", "pf_emit", "pf_header", "pf_commit"),
    "spr": ("spr_init", "spr_snap", "spr_prepare", "spr_emit", "spr_commit"),
    "gfx": ("gfx_init", "gfx_decode"),
}
SYMBOL_PREFIXES = ("hal_", "r_", "bq_", "pf_", "spr_", "gfx_", "bg_init", "bg_frame", "bg_shadow", "bg_scroll",
                   "scen_table", "blob_table", "irq_table", "pace_table", "payload_end")

MAP = m2map.symbols()
DISK_BYTES = 901120 - 1024             # a DD ADF after the bootblock (docs/toolchain.md 2)
# Bootblock single read (src/boot/boot.s: AllocMem(len, MEMF_CHIP) + one CMD_READ, then a move to
# LOADADDR). On the emulated A1200 (KS 3.1, 2 MB chip) payloads up to this size were booted
# (measured, tools/build/m2.py; the a500c ceiling is 440-470 KB, docs/toolchain.md 3).
BOOT_READ_TESTED = 784384
LOADADDR = MAP["LOADADDR"]
TICK_HOOK = MAP["TICK_HOOK"]
MARK_VEC = MAP["MARK_VEC"]
# patch kind mark: the slots of the HAL's mark vector (hal.s, slot n at MARK_VEC + 6 n): the hook
# and the 6-byte instruction it performs (opcode word, long operand; None = the sprite RAM base).
# The first four read their routine's registers or frame: one site each.
MARK_SLOTS = (("hal_mk_clr", 0x207C, None), ("hal_mk_meta", 0x247C, None), ("hal_mk_upl", 0x207C, None),
              ("hal_mk_txt", 0xD3FC, 6), ("hal_mk_a1", 0x227C, None), ("hal_mk_a3", 0x267C, None),
              ("hal_mk_fill", 0x2F3C, None))
MARK_ONCE = 4
# the sites of slots 0-3 (m2_patches.tsv): slots 0 and 2 perform the same instruction, which the
# game has at both $0040E8 and $00460A, so only the site tells them apart (review marks L1)
MARK_SITES = {0: 0x0040E8, 1: 0x0044C2, 2: 0x00460A, 3: 0x0041E6}
RESIDENT_END = MAP["HAL_END"]          # HAL code + data must end below this
# --profile fast (hal.s fast_boot): the regions that move to fast RAM, each with the MAP_ symbols that name
# it, its offset in the fast block (same offset within a 4 KB page as in chip RAM) and the two distances by
# which its symbols are shifted in the two assemblies (A, B). The resident part is assembled far from the
# map, so vasm cannot turn a reference to a map address into a PC-relative one (it would, within 32 KB);
# A and B differ in exactly the address fields of these regions, and the difference tells the region.
def _fast_names(r: str) -> tuple:
    """Region r's MAP_ address symbols and its subregions' (r_0, r_0_END, ...): the names fast_map shifts."""
    lo, hi = MAP[r], MAP[f"{r}_END"]
    return tuple(k for k in MAP if (k == r or k.startswith(r + "_")) and not k.endswith(("_SIZE", "_CHIP"))
                 and isinstance(MAP[k], int) and lo <= MAP[k] <= hi)


FAST_CLASSES = (
    ("HAL", ("HAL", "HAL_END", "LOADADDR", "ENTRY", "TICK_HOOK", "MARK_VEC"), 0x00800, 0x20000000, 0x24346000),
    ("PFDATA", ("PFDATA", "PFDATA_END"), 0x10000, 0x30000000, 0x3256A000),
    ("R_VARS", ("R_VARS", "R_VARS_END"), 0x15200, 0x38000000, 0x3978E000),
    ("TINDEX", ("TINDEX", "TINDEX_END"), 0x15C00, 0x3C000000, 0x3E9B2000),
    # the game's work RAM with the stack, and its sprite buffer: the image names them too (fast_image)
    ("WRAM", ("WRAM", "WRAM_END", "WRAM_FREE", "GAME_WRAM"), 0x16000, 0x28000000, 0x2957C000),
    ("SPRBUF", ("SPRBUF", "SPRBUF_END"), 0x26000, 0x2C000000, 0x2D1E8000),
    # the front end's CPU-only data (M6-1, decision 42; session 22's oracle +9 / +10 / +13 % 2P on 020 + 1 MB / 030 / 060):
    # the VRAM shadows, the piece lists, spr.s's SPR_DATA (region SPRD, at offset $160 in its page)
    ("VSHADOW", _fast_names("VSHADOW"), 0x2A000, 0x44000000, 0x4512E000),
    ("PIECES", _fast_names("PIECES"), 0x30000, 0x48000000, 0x4987A000),
    ("SPRD", _fast_names("SPRD"), 0x37160, 0x4C000000, 0x4D35C000),
)
# lv2 (session 35, lever 2): a class's spare fast room after its region, inside the block (its fields relocated with
# the class): PIECES's page $36000-$36FFF (SPRD starts at $37160) holds R3c's state head under R3C_FAST (r_main.s PM)
FAST_TAIL = {"PIECES": 0x1000}
assert all(c[2] + MAP[f"{c[0]}_END"] - MAP[c[0]] + FAST_TAIL[c[0]] <= d[2] for c, d in zip(FAST_CLASSES, FAST_CLASSES[1:])
           if c[0] in FAST_TAIL), "m2.py: FAST_TAIL reaches the next class"
FAST_BLOCK = 0x49000                   # bytes of the fast block, at a 4 KB boundary (SPRD ends at $48F00)
FAST_ALLOC = FAST_BLOCK + 0x1000       # what the bootblock asks exec for (boot.s): the block at any 4 KB boundary
BANK_FAST = 0x9D400                     # M6-5 (--bank 1): the bank's control block, tables, buffers and fast bank after
                                        # the block (src/hal/load.s BA_END); FAST_ALLOC grows by it (session 30,
                                        # deferred 239: $72800 + bankfill.SND_TOP, the fast bank's growth, + $C00 the player's state)
PF_TEC = 256                            # deferred 255 (lift2): pf.s's TE cache (--bank 1), PF_TEC entries of 4 + 160 bytes
PF_TEC_BYTES = PF_TEC * (4 + 160)       # after the bank area (pf_init: ST_FBASE - FAST_HAL + FAST_BLOCK + BANK_FAST)
FAST_ALLOC_MMU = FAST_BLOCK + 0x85000  # --fast-mmu 1 (boot.s, hal.s fast_mmu): the block, $2400 bytes of MMU tables, the 512 KB
                                       # image copy at an 8 KB boundary; covers the block's 4 KB and the copy's 8 KB alignment
FAST_RELOC_WORDS = 360                 # reserved for the relocation table (fast_reloc): res1, in the payload's tail before the
                                       # after-blobs (past the resident part and S2), read once by hal.s fast_boot
FAST_RELOC_DIAG = ("GFX_OVRLOG", "LD_SUSPLOG")   # fx1: measuring defines whose builds reserve 8 words more (main)
FAST_PAD = 16                          # assembly B: extra bytes between the resident part and the tail
FAST_DEFAULT = "HAL,PFDATA,R_VARS,TINDEX,WRAM,SPRBUF,VSHADOW,PIECES,SPRD"   # --fast-regions: what a fast build moves (HAL always)
# FAST_POISON mask (hal.s fast_poison); 16 is taken there; WRAM and SPRBUF: FASTG_W, FASTG_S (hal.s fast_mirror)
FAST_BITS = {"HAL": 1, "PFDATA": 2, "TINDEX": 4, "R_VARS": 8, "WRAM": 32, "SPRBUF": 64, "VSHADOW": 128, "PIECES": 256, "SPRD": 512}
FAST_IMAGE = ROOT / "tools/build/fast_wram.tsv"     # the image's fields that name the work RAM
PAYLOAD_END = MAP["LOAD_LIMIT"]        # the payload may extend up to $1BFFFF at load time
# b3e (M5): --snd-blob destinations: the chip ranges a fast build vacates (the HAL region; PFDATA + WRAM + SPRBUF)
# piece A from HAL + 64: the fast build keeps $100800-$10083F live (TICK_HOOK, MARK_VEC; hal.s fast_boot) (b3e2)
# piece B ends 1 KiB below the boot stack ($1D0000 down, live until the game's reset; deepest use MEASURED 162 b) (b3e2)
SND_PIECES = ((MAP["HAL"] + 64, MAP["HAL_END"]), (MAP["PFDATA"], MAP["BOOT_STACK"] - 1024))


class BuildError(Exception):
    pass


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        raise BuildError(f"command failed ({r.returncode}): {' '.join(map(str, cmd))}\n{r.stdout}{r.stderr}")
    return r


def sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


# ---------------------------------------------------------------------------- sources
def resolve_modules(spec: str | None) -> dict[str, Path]:
    """--modules: comma-separated NAME=VALUE, NAME in MODULES or 'all', VALUE stub|real|PATH."""
    sel = {m: "real" for m in MODULES}
    for item in (spec or "").split(","):
        item = item.strip()
        if not item:
            continue
        name, eq, val = item.partition("=")
        name, val = name.strip(), val.strip()
        if not eq or not val:
            raise BuildError(f"--modules: '{item}' is not NAME=VALUE")
        if name == "all":
            sel = {m: val for m in MODULES}
        elif name in MODULES:
            sel[name] = val
        else:
            raise BuildError(f"--modules: unknown module '{name}' (known: {', '.join(MODULES)}, all)")
    out = {}
    for m, v in sel.items():
        if v == "stub":
            p = STUB_DIR / f"{m}.s"
        elif v == "real":
            p = HAL_DIR / f"{m}.s"
        else:
            p = Path(v)
            p = p if p.is_absolute() else (ROOT / p)
        if not p.is_file():
            raise BuildError(f"module {m}: {p} does not exist")
        out[m] = p.resolve()
    return out


def module_kind(name: str, path: Path) -> str:
    if path == (STUB_DIR / f"{name}.s").resolve():
        return "stub"
    return "real" if path == (HAL_DIR / f"{name}.s").resolve() else "custom"


def resolve_source(spec: str, default_path: str, work: Path, label: str) -> tuple[Path, str]:
    """--hal / --boot: head | work | git:REV | PATH. Returns (file to assemble, description)."""
    if spec == "work":
        return ROOT / default_path, f"{default_path} (working tree)"
    rev = "HEAD" if spec == "head" else spec[4:] if spec.startswith("git:") else None
    if rev is None:
        p = Path(spec)
        p = p if p.is_absolute() else ROOT / p
        if not p.is_file():
            raise BuildError(f"--{label}: {p} does not exist")
        return p.resolve(), str(p)
    r = subprocess.run(["git", "-C", str(ROOT), "show", f"{rev}:{default_path}"], capture_output=True)
    if r.returncode:
        if spec == "head":       # no git checkout (e.g. a source archive): the file itself
            print(f"m2.py: warning: git show HEAD:{default_path} failed; using the working-tree file",
                  file=sys.stderr)
            return ROOT / default_path, f"{default_path} (working tree; git HEAD not available)"
        raise BuildError(f"--{label} {spec}: git show {rev}:{default_path} failed: {r.stderr.decode().strip()}")
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", rev)
    p = work / f"{Path(default_path).stem}_{safe}{Path(default_path).suffix}"
    p.write_bytes(r.stdout)
    return p, f"{default_path} at git {rev} (sha1 {sha1(r.stdout)[:12]})"


# ---------------------------------------------------------------------------- equates (api)
_EQU = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|\s+equ\s+)\s*([^;]+)", re.I)
_GEQU = re.compile(r"^\s+M2_EQU\s+([A-Za-z_][A-Za-z0-9_]*)\s*,\s*([^;]+)")


def _eval(expr: str, env: dict[str, int]) -> int | None:
    e = expr.strip()
    e = re.sub(r"'([^']{1,4})'", lambda m: str(int.from_bytes(m.group(1).encode(), "big")), e)
    e = re.sub(r"\$([0-9A-Fa-f]+)", r"0x\1", e)
    e = re.sub(r"%([01]+)", r"0b\1", e)
    names = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", re.sub(r"0[xb][0-9A-Fa-f]+", "", e)))
    if any(n not in env for n in names):
        return None
    e = e.replace("/", "//")
    try:
        return int(eval(e, {"__builtins__": {}}, {n: env[n] for n in names}))  # noqa: S307 (own files)
    except Exception:
        return None


def parse_equates(path: Path, env: dict[str, int] | None = None) -> dict[str, int]:
    """Equates of an assembler include (NAME = expr, NAME equ expr, M2_EQU NAME,expr), in file
    order, outside macro bodies; conditionals are ignored. env supplies earlier symbols."""
    env = dict(env or {})
    out: dict[str, int] = {}
    in_macro = False
    for ln in path.read_text(errors="replace").splitlines():
        s = ln.split(";", 1)[0].rstrip()
        if re.match(r"^\S+\s+macro\b", s, re.I):
            in_macro = True
            continue
        if in_macro:
            if re.match(r"^\s+endm\b", s, re.I):
                in_macro = False
            continue
        m = _EQU.match(s) or _GEQU.match(s)
        if not m:
            continue
        name, expr = m.group(1), m.group(2)
        if _GEQU.match(s) and name in env:
            continue
        v = _eval(expr, env)
        if v is not None:
            env[name] = v
            out[name] = v
    return out


def renderer_caches(syms: dict) -> dict | None:
    """The cache sizes this payload's renderer assembled with (spr.s TC_N tile entries and OC_CAP
    composed units of 160 bytes, pf.s's MAP_CC_ENTRIES cells), from the listing's symbols, for the
    offline model (m2_cachesim.cache_sizes takes this build report). None if the real sprite module
    is not in the build."""
    if "TC_N" not in syms or "OC_CAP" not in syms:
        return None
    return {"tiles": syms["TC_N"], "comp_units": syms["OC_CAP"], "comp_bytes": syms["OC_CAP"] * 160,
            "cells": syms.get("MAP_CC_ENTRIES", MAP["CC_ENTRIES"]),
            "source": "payload.lst (spr.s TC_N, OC_CAP; MAP_CC_ENTRIES)"}


def api_symbols() -> dict[str, int]:
    """Every equate of src/hal/m2api.i with its value (MAP_* from the current map)."""
    env = {f"MAP_{k}": v for k, v in MAP.items()}
    return parse_equates(API, env)


# ---------------------------------------------------------------------------- packing
def shrink(data: bytes, level: int, parity: bool = True) -> tuple[Path, dict]:
    """Shrinkler raw-data pack with a content-addressed cache (atomic, parallel-safe)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(data + bytes([level, parity])).hexdigest()
    out = CACHE / f"{key}.shr"
    t0 = time.time()
    cached = out.exists()
    if not cached:
        fd, src = tempfile.mkstemp(prefix=f".{key}.", suffix=".raw", dir=CACHE)
        os.close(fd)
        tmp = Path(src).with_suffix(".shr")
        try:
            Path(src).write_bytes(data)
            run([SHRINKLER, "-d", "-p", f"-{level}"] + ([] if parity else ["-b"]) + [src, tmp])
            os.replace(tmp, out)
        finally:
            for f in (Path(src), tmp):
                if f.exists():
                    f.unlink()
    return out, {"packed": out.stat().st_size, "unpacked": len(data), "pack_s": round(time.time() - t0, 2),
                 "cached": cached}


def region_of(addr: int, end: int) -> m2map.Region | None:
    for r in m2map.REGIONS:
        if r.start <= addr and end <= r.end:
            return r
    return None


def parse_blob(spec: str) -> dict:
    path, at, rest = spec.partition("@")
    if not at:
        raise BuildError(f"--blob {spec}: expected PATH@ADDR[:bytes]")
    addr, _, mode = rest.partition(":")
    p = Path(path)
    p = p if p.is_absolute() else ROOT / p
    if not p.is_file():
        raise BuildError(f"--blob {spec}: {p} does not exist")
    try:
        dest = int(addr.replace("$", "0x"), 0)
    except ValueError:
        raise BuildError(f"--blob {spec}: bad address {addr!r}") from None
    if mode not in ("", "bytes"):
        raise BuildError(f"--blob {spec}: unknown mode {mode!r}")
    return {"path": p, "dest": dest, "parity": mode != "bytes", "name": p.stem}


# ---------------------------------------------------------------------------- mark patches
def apply_marks(img: bytearray, patches: list[dict]) -> list[dict]:
    """Patch kind mark (m2_patches.tsv): `jsr abs.L` to a slot of the HAL's mark vector in place
    of one 6-byte instruction of a routine that writes sprite RAM. Checked: the value is a slot,
    the instruction at the site is the one the slot's hook performs, the slots that belong to
    one routine are at its site (MARK_SITES) and used once, and every slot is used (the marks are a set: spr_snap trusts
    them only when every writer is covered). Returns a log (addresses and our values only)."""
    log, used = [], []
    for p in patches:
        n, r = divmod(p["value"] - MARK_VEC, 6)
        if p["off"] != 0 or p["size"] != 6 or r or not 0 <= n < len(MARK_SLOTS):
            raise BuildError(f"mark at ${p['site']:06X}: the value is not a slot of the mark vector")
        if n in MARK_SITES and p["site"] != MARK_SITES[n]:
            raise BuildError(f"mark at ${p['site']:06X}: slot {n} belongs to the routine at ${MARK_SITES[n]:06X}")
        _, opc, operand = MARK_SLOTS[n]
        if struct.unpack_from(">HI", img, p["site"]) != (opc, m1.ARC_SPRITE[0] if operand is None else operand):
            raise BuildError(f"mark at ${p['site']:06X}: not the instruction that slot {n} performs")
        if n < MARK_ONCE and n in used:
            raise BuildError(f"mark at ${p['site']:06X}: slot {n} belongs to one routine and is used twice")
        struct.pack_into(">HI", img, p["site"], 0x4EB9, p["value"])   # jsr abs.L
        used.append(n)
        log.append({"kind": "mark", "site": f"${p['site']:06X}", "offset": 0, "size": 6, "value": f"${p['value']:X}"})
    if used and set(used) != set(range(len(MARK_SLOTS))):
        raise BuildError("mark patches: every slot of the mark vector must be used, unused: "
                         + ", ".join(str(n) for n in range(len(MARK_SLOTS)) if n not in used))
    return log


# ---------------------------------------------------------------------------- --tables auto
def pass1_blob_count(n_store: int, fill_gap: bool, n_user: int) -> int:
    """blob_table entries of pass 1's placeholders: the image, the store regions (n_store), the
    --blob files and, with a store and the gap fill, one more for the split of a store blob that
    pass 3 may make (split_blob adds an entry before hal_resident_end; review marks L2)."""
    return 1 + n_store + (1 if n_store and fill_gap else 0) + n_user


def tables_at_for(req: str, res1: int) -> str:
    """--tables: the region of the scripted-input and replay tables; auto: the HAL region when
    pass 1's resident end (tables in the HAL, pass1_blob_count placeholders) is within it."""
    return "hal" if req == "hal" or (req == "auto" and res1 <= RESIDENT_END) else "s2"


# ---------------------------------------------------------------------------- payload sources
def settings_defaults(a) -> dict:
    """M4 D10: the settings block's built-in defaults (src/hal/hal.s SET_*), from --scheme and --port1."""
    s = [int(x) for x in str(getattr(a, "scheme", "1")).split(",")]
    s = s * 2 if len(s) == 1 else s
    if len(s) != 2 or any(x not in (1, 2, 3) for x in s):
        raise SystemExit(f"m2.py: --scheme takes 1, 2 or 3, or two of them (players 1,2): {a.scheme!r}")
    c = int(getattr(a, "credits", 3))
    if not 1 <= c <= 6:
        raise SystemExit(f"m2.py: --credits takes 1-6 (design 19 Q2): {c}")
    return {"scheme": s, "port1": getattr(a, "port1", "joystick"), "credits": c}


def settings_cfg(a) -> str:
    d = settings_defaults(a)
    return (f"SET_D_SCHEME1\t= {d['scheme'][0]}\nSET_D_SCHEME2\t= {d['scheme'][1]}\n"
            f"SET_D_PORT1\t= {1 if d['port1'] == 'joystick' else 0}\nSET_D_CREDITS\t= {d['credits']}\n")


def gen_cfg(a, has_scen: int, pace: list, irqs: list, marks: bool = False) -> str:
    return ("; generated by tools/build/m2.py - do not edit\n"
            f"HAS_SCENARIO\t= {has_scen}\nHAS_BG\t\t= 1\nDEBUG_HALT\t= {1 if a.debug_halt else 0}\n"
            f"FORCE_VBL\t= {a.force_vbl}\nBOOT_LINE\t= {a.boot_line}\nCAL_TICKS\t= {a.cal_ticks}\n"
            f"PACE\t\t= {1 if pace else 0}\n" + (f"PACE_N\t\t= {len(pace)}\n" if pace else "")
            + f"IRQPTS\t\t= {1 if a.irqpts else 0}\n" + (f"IRQ_N\t\t= {len(irqs)}\n" if a.irqpts else "")
            + "M2_BUILD\t= 1\n" + ("MARK_HOOKS\t= 1\n" if marks else "")
            + ("" if has_scen else settings_cfg(a)))


def gen_tables(pace: list, irqs: list, irqpts: bool) -> tuple[str, int]:
    """The replay tables of test builds (pace_table, irq_table) and their size in bytes."""
    d, n = [], 0
    if pace:
        d += ["\tcnop\t0,4", "pace_table:"] + [f"\tdc.l\t{','.join(str(v) for v in pace[i:i + 16])}"
                                              for i in range(0, len(pace), 16)]
        n += 4 * len(pace)
    if irqpts:
        d += ["\tcnop\t0,4", "irq_table:\t\t\t; vbl, PC, register hash (arcade interrupt points)"]
        d += [f"\tdc.l\t{v},${pc:06X},${h:08X}" for v, pc, h in irqs] + ["\tdc.l\t-1,0,0"]
        n += 12 * (len(irqs) + 1)
    return "\n".join(d), n + (8 if d else 0)


# ---------------------------------------------------------------------------- --start-state
SS_STACK = 0x2000           # the top of WRAM stays the boot stack while the blobs unpack (hal.s BOOT_STACK)
SS_TICKFLAG = 0x17AC        # hal.s GAME_TICKFLAG: 1 = the main loop waits for the vblank
SS_PAGES = ("VRAM", "PALETTE", "WRAM", "SPRBUF")    # the game pages a state blob may go to


def scen_asm(sc: dict, rs: list) -> str:
    """m1_scenario.compile_asm's text for the run list rs (--start-state: the runs from the start vbl on)."""
    lines = [f"; scripted inputs of scenario {sc['name']} (generated by tools/analysis/m1_scenario.py)",
             "; record: dc.l from_vbl / dc.w IN0,IN1,IN2,IN3 ; end: from = $FFFFFFFF", "scen_table:"]
    lines += [f"\tdc.l\t{f}\n\tdc.w\t" + ",".join(f"${x:04X}" for x in w) for f, w in rs]
    lines.append("\tdc.l\t$FFFFFFFF\n\tdc.w\t" + ",".join(f"${x:04X}" for x in m1_scenario.DIPS[sc["dips"]]))
    if sc.get("end"):
        lines.append(f"scen_table_end_vbl\tequ\t{sc['end']}")
    return "\n".join(lines) + "\n"


def start_state(a, work: Path, patches: list[dict], sc: dict, irqs: list) -> dict:
    """--start-state STATE.json (test builds; hal.s `ifd SCEN_START`): the game starts from a MAME state taken at
    the IRQ entry of vbl N with the main thread in its frame wait, in place of the reset. The json names the dump
    files; their bytes go to blobs in the work directory, never into a source: the VRAM region, the palette,
    sprite RAM and the work RAM (cut at its last non-zero byte; the longs "reloc_spr" moved from the arcade's
    sprite RAM to SPRBUF). Returns the blobs, the runs and interrupt points from N on, the m1cfg.i lines and the
    register table. The port's tick count at N = the reference's ticks.csv rows that ended before N."""
    if not a.scenario or getattr(a, "profile", "chip") == "fast" or a.force_vbl or a.pace:
        raise BuildError("--start-state: a chip-profile --scenario build with --force-vbl 0 and no --pace")
    p = Path(a.start_state)
    p = p if p.is_absolute() else ROOT / p
    st = json.loads(p.read_text())
    f = {k: (p.parent / v).read_bytes() for k, v in st["files"].items()}
    n, cpu = int(st["vbl"]), {k: int(v, 16) for k, v in st["cpu"].items()}
    reg = {r.name: r for r in m2map.REGIONS + m2map.SUBREGIONS}
    hook = next(q["site"] for q in patches if q["kind"] == "hook")
    mask = next(q["value"] for q in patches if q["kind"] == "sr") & 0x0700
    pc, sp, sr = (int(st[k], 16) for k in ("main_pc", "main_sp_before_irq", "main_sr"))
    wr, w0 = bytearray(f["work"]), reg["WRAM"].start
    if pc not in (hook + 6, hook + 10) or struct.unpack_from(">H", wr, SS_TICKFLAG)[0] != 1 or cpu["A5"] != w0:
        raise BuildError(f"--start-state: the main thread is not in the frame wait (PC ${pc:06X}, the flag, A5)")
    if any(v == n for v, _, _ in irqs):
        raise BuildError(f"--start-state: --irqpts has a body at vbl {n} outside the frame wait")
    lo, hi = m1.ARC_SPRITE
    for o in (int(x, 16) for x in st.get("reloc_spr", [])):
        v = struct.unpack_from(">I", wr, o)[0]
        if not lo <= v < hi:
            raise BuildError(f"--start-state: the long at work RAM +${o:04X} does not point into sprite RAM")
        struct.pack_into(">I", wr, o, v - lo + MAP["SPRBUF"])
    wlen = (len(bytes(wr).rstrip(b"\0")) + 3) & ~3
    if len(wr) != reg["WRAM"].end - w0 or wlen > len(wr) - SS_STACK or not w0 < sp <= w0 + len(wr):
        raise BuildError(f"--start-state: work RAM of {len(wr)} bytes, used to ${wlen:X}, SP ${sp:06X}")
    vr = bytearray(reg["VRAM"].end - reg["VRAM"].start)
    for k, r in (("vram0", "FGVRAM"), ("vram1", "BGVRAM"), ("stray", "STRAY")):
        o = reg[r].start - reg["VRAM"].start
        if len(f[k]) > reg[r].end - reg[r].start:
            raise BuildError(f"--start-state: {k} is larger than {r}")
        vr[o:o + len(f[k])] = f[k]
    blobs = []
    for nm, dest, data in (("state_vram", reg["VRAM"].start, bytes(vr)), ("state_pal", reg["PALETTE"].start, f["pal"]),
                           ("state_work", w0, bytes(wr[:wlen])), ("state_spr", MAP["SPRBUF"], f["spr"])):
        (work / f"{nm}.bin").write_bytes(data)
        blobs.append({"path": work / f"{nm}.bin", "dest": dest, "parity": "try", "name": nm, "state": True})
    with open((p.parent / st["files"]["work"]).parent.parent / "ticks.csv") as fh:
        ticks = sum(1 for r in csv.DictReader(fh) if int(r["vbl_end"]) < n)
    rs = m1_scenario.runs(sc)
    if scen_asm(sc, rs) != m1_scenario.compile_asm(sc, "scen_table") or not rs or rs[0][0] > n:
        raise BuildError("--start-state: scen_asm is not m1_scenario.compile_asm's format, or no run at the start vbl")
    end = a.end_vbl if getattr(a, "end_vbl", None) is not None else 1 << 32    # --end-vbl: the tables stop there
    rs = [x for x in rs[max(i for i, (v, _) in enumerate(rs) if v <= n):] if x[0] <= end]
    irqs = [x for x in irqs if x[0] <= end]
    cfg = (f"SCEN_START\t= 1\nSS_VBL\t\t= {n}\nSS_TICKS\t= {ticks}\nSS_SP\t\t= ${sp:06X}\n"
           f"SS_SR\t\t= ${sr & ~0x0700 | mask:04X}\nSS_PC\t\t= ${hook:06X}\nSS_WLEN\t\t= ${wlen:X}\n")
    tab = ("\tcnop\t0,4\nss_regs:\t\t\t; --start-state: D0-D7, A0-A6, then the scroll registers\n\tdc.l\t"
           + ",".join(f"${cpu[r]:08X}" for r in [f"D{i}" for i in range(8)] + [f"A{i}" for i in range(7)])
           + "\nss_scroll:\tdc.w\t" + ",".join(f"${x & 0xFFFF:04X}" for x in st["scroll_regs_0c0000"]))
    return {"vbl": n, "ticks": ticks, "blobs": blobs, "runs": rs, "irqs": [x for x in irqs if x[0] > n],
            "cfg": cfg, "tab": tab, "tab_bytes": 72, "scen": scen_asm(sc, rs), "wlen": wlen}


def gen_data(mods: dict[str, Path], shim: bool, sc: dict, tables: str, layout: dict,
             extra: list | None = None, fast: bool = False, fast_img: str = "", scen: str | None = None,
             ss_tab: str = "") -> str:
    """The payload's data include. layout: tables 'hal' | 's2' (the scripted-input table and
    the replay tables, together); gap = blobs placed between the
    resident part and S2; after = blobs after S2 (or after the resident part); s2 = the store's
    S2 image (loaded in place at MAP_S2) or None."""
    d = ["; generated by tools/build/m2.py - do not edit",
         "\tcnop\t0,4",
         "\tinclude\t\"m2api.i\""]
    if shim:
        d += ["\tcnop\t0,4", f"\tinclude\t\"{SHIM}\"\t; M1 HAL -> M2 API"]
    for m in MODULES:
        d += ["\tcnop\t0,4", f"\tinclude\t\"{mods[m]}\"\t; {m}"]
    for x in extra or []:
        d += ["\tcnop\t0,4", f"\tinclude\t\"{x}\"\t; --include"]
    if ss_tab:                              # --start-state: the register table (resident, 68 bytes)
        d.append(ss_tab)
    tabs = ["\tcnop\t0,4", scen or m1_scenario.compile_asm(sc, "scen_table"), "\tcnop\t0,4"] + ([tables] if tables else [])
    if layout["tables"] == "hal":
        d += tabs
    blobs = layout["gap"] + layout["after"]
    d += ["\tcnop\t0,4", "blob_table:\t\t\t; packed source, destination, parity-context flag"]
    for b in blobs:
        d.append(f"\tdc.l\tblob_{b['id']},${b['dest']:06X},{1 if b['parity'] else 0}\t; {b['name']}")
    d += ["\tdc.l\t0", "\tcnop\t0,4"]
    if layout.get("snd"):                   # b3e: the sound set's pieces, unpacked by snd.s snd_load (fast build)
        d += ["snd_blob_table:"] + [f"\tdc.l\tsnd_blob_{b['id']},${b['dest']:06X},{1 if b['parity'] else 0}\t; {b['name']}"
                                    for b in layout["snd"]] + ["\tdc.l\t0"]
    if fast_img:
        d.append(fast_img)
    if fast:
        d.append("\tcnop\t0,4")
    d.append("hal_resident_end:\t\t; packed blobs follow (dead after unpacking)")
    if fast:
        d += ["\tifd\tFASTB_PAD", "\tdcb.b\tFASTB_PAD,0", "\tendc"]

    def emit(b):
        return [f"blob_{b['id']}:\tincbin\t\"{b['packed_path']}\"", "\tdc.b\t0\t\t; Shrinkler may read one byte past the end",
                "\tcnop\t0,4"]
    for b in layout["gap"]:
        d += emit(b)
    if layout["s2"] is not None or layout["tables"] == "s2":
        # no assembly-time `ifgt label-MAP_S2 / fail` here: vasm evaluates conditionals in its
        # first pass, before branch optimisation shrinks the code, so such a check fires on a
        # provisional (too large) label value (seen with the real renderer modules). build()
        # checks m2_gap_end and m2_s2_end against the final symbols instead (T6).
        d += ["m2_gap_end:",
              f"\tdcb.b\t{'M2_S2_ORG' if fast else 'MAP_S2'}-m2_gap_end,0\t; up to S2 (loads in place)",
              "m2_s2_image:"]
        if layout["s2"] is not None:
            d.append(f"\tincbin\t\"{layout['s2']}\"\t; store, region S2 (in place)")
        if layout["tables"] == "s2":
            d += ["\tcnop\t0,4", "m2_s2_tables:"] + tabs
        d += ["m2_s2_end:",
              "\tcnop\t0,4"]
    if fast:                                # res1 (R2): the relocation table lies in the tail, not in the resident part:
        # hal.s fast_boot reads it once in chip RAM before the blob loop (nothing writes here before it, as for the
        # blobs); after the B pad and S2, so fast_link sees `lea fast_reloc` as a tail field (kept at its chip address)
        d += ["\tcnop\t0,4", "fast_reloc:\t\t\t; relocation table (hal.s fast_boot), filled in by m2.py fast_link",
              "\tdcb.w\tFAST_RELOC_WORDS,0", "\tcnop\t0,4"]
    if layout.get("r3c"):                   # pal9: R3c's chip routines (bank builds), hal.s hal_r3c copies them to PMC
        d += ["\tcnop\t0,4", "r3c_tail:\t\t\t; r_main.s r3c_cbeg..r3c_cend (m2.py pass 0), not in the resident part",
              f"\tincbin\t\"{layout['r3c']}\"", "r3c_tail_end:", "\tcnop\t0,4"]
    for b in layout["after"]:
        d += emit(b)
    for b in reversed(layout.get("snd", [])):   # b3e: the first unpacked lies highest (snd_load's order)
        d += [f"snd_blob_{b['id']}:\tincbin\t\"{b['packed_path']}\"", "\tdc.b\t0", "\tcnop\t0,4"]
    d.append("payload_end:")
    return "\n".join(d) + "\n"


def fast_regions(names: str | None) -> tuple:
    """The rows of FAST_CLASSES a --fast-regions list names (default FAST_DEFAULT); HAL is always in."""
    want = [x.strip().upper() for x in (names or FAST_DEFAULT).split(",") if x.strip()]
    bad = [x for x in want if x not in FAST_BITS]
    if bad or "HAL" not in want:
        raise BuildError(f"--fast-regions {names!r}: names out of {', '.join(FAST_BITS)}, HAL always in" + (f" (unknown: {bad})" if bad else ""))
    return tuple(c for c in FAST_CLASSES if c[0] in want)


def fast_map(text: str, which: int, cls: tuple) -> str:
    """m2map.i for assembly A (which 0) or B (1) of the fast profile: the symbols of the moved regions shifted."""
    col = 3 + which
    shift = {f"MAP_{n}": c[col] for c in cls for n in c[1]}
    seen, out = set(), []
    for ln in text.split("\n"):
        name, _, rest = ln.partition("\t= ")
        if rest.startswith("$") and name in shift:
            num, _, tail = rest.partition("\t")
            ln = f"{name}\t= ${int(num[1:], 16) + shift[name]:08X}" + (f"\t{tail}" if tail else "")
            seen.add(name)
        out.append(ln)
    if seen != set(shift):
        raise BuildError(f"fast profile: m2map.i lacks {sorted(set(shift) - seen)}")
    s2 = MAP["S2"] + FAST_CLASSES[0][col] + (FAST_PAD if which else 0)
    end = len(out) - 1 - out[::-1].index("\tendc")          # the include guard's end
    out[end:end] = [f"M2_S2_ORG\t= ${s2:08X}", f"FAST_BLOCK\t= ${FAST_BLOCK:X}", f"FAST_ALLOC\t= ${FAST_ALLOC:X}", f"FAST_HAL\t= ${FAST_CLASSES[0][2]:X}",
                    f"FAST_RELOC_WORDS\t= {FAST_RELOC_WORDS}"] + [f"FASTC_{c[0]}\t= ${MAP[c[0]]:06X}" for c in FAST_CLASSES] + \
                   [f"FASTT_{k}\t= ${v:X}" for k, v in FAST_TAIL.items()]
    w, s = FAST_BITS["WRAM"], FAST_BITS["SPRBUF"]
    out[end:end] = [f"FAST_MASK\t= {sum(FAST_BITS[c[0]] for c in cls)}", f"FASTG_W\t= {w}", f"FASTG_S\t= {s}",
                    f"FASTG_V\t= {FAST_BITS['VSHADOW']}", f"FASTG_P\t= {FAST_BITS['PIECES']}", f"FASTG_D\t= {FAST_BITS['SPRD']}",
                    f"FASTG\t= {w + s}"]
    return "\n".join(out)


def fast_image_fields(img: bytes, patches: list[dict]) -> dict[str, list[int]]:
    """The 32-bit fields of the patched image that name a moved game region, by class: the rows of FAST_IMAGE
    (its header pins their number and their values, by a CRC) and the sprbuf patches. Addresses, ascending."""
    rows, want = [], None
    for ln in FAST_IMAGE.read_text().splitlines():
        if ln.startswith("# fields "):
            want = (int(ln.split()[2]), int(ln.split()[4], 16))
        elif ln.strip() and not ln.startswith("#"):
            site, off, *_ = ln.split("\t")
            rows.append(int(site, 16) + int(off))
    out = {"WRAM": sorted(rows), "SPRBUF": sorted(p["site"] + p["off"] for p in patches if p["kind"] == "sprbuf")}
    for nm, fl in out.items():
        for x, y in zip(fl, fl[1:] + [1 << 30]):
            v = struct.unpack_from(">I", img, x)[0]
            if x & 1 or x >= 0x20000 or y - x < 4 or not MAP[nm] <= v < MAP[f"{nm}_END"]:
                raise BuildError(f"fast profile: image field ${x:06X} ({nm}): ${v:08X} is not an address in it")
    crc = zlib.crc32(b"".join(img[x:x + 4] for x in out["WRAM"]))
    if want != (len(out["WRAM"]), crc):
        raise BuildError(f"fast profile: {FAST_IMAGE.name} wants {want}, the image has {len(out['WRAM'])} fields, CRC {crc:08x}")
    return out


def fast_image(img: bytes, patches: list[dict], cls: tuple, drop: str | None) -> tuple[str, dict]:
    """fast_img, the table hal.s fast_image adds the deltas by, and its report. drop: field addresses (hex,
    comma-separated) left out (--fast-drop: a negative control of the acceptance test)."""
    fl = fast_image_fields(img, patches)
    drops = {int(x, 16) for x in (drop or "").split(",") if x.strip()}
    have = [c for c in cls if c[0] in fl]
    if drops - {x for c in have for x in fl[c[0]]}:
        raise BuildError(f"--fast-drop {drop}: not a field of the moved regions")
    if not have:
        return "", {}
    d, rep = ["\tcnop\t0,4", "fast_img:\t\t\t; the image's fields (hal.s fast_image): K, fields - 1, addresses / 2"], {}
    for nm, _, off, _, _ in have:
        x = [y for y in fl[nm] if y not in drops]
        d += [f"\tdc.l\t${MAP[nm] - off:X}", f"\tdc.w\t{len(x) - 1}"]
        d += ["\tdc.w\t" + ",".join(f"${y >> 1:X}" for y in x[i:i + 16]) for i in range(0, len(x), 16)]
        rep[nm] = len(x)
    d += ["\tdc.l\t0", "\tcnop\t0,4"]
    return "\n".join(d), {"image_fields": rep, **({"image_dropped": [f"${x:06X}" for x in sorted(drops)]} if drops else {})}


def fast_unshift(syms: dict, n: int, cls: tuple) -> dict:
    """Symbols of assembly A back at their chip addresses (n: payload bytes)."""
    out = {}
    for k, v in syms.items():
        for nm, _, _, sa, _ in cls:
            lo, hi = MAP[nm], LOADADDR + n + 64 if nm == "HAL" else MAP[f"{nm}_END"]
            if sa + lo <= v <= sa + hi:
                v -= sa
                break
        out[k] = v
    return out


def fast_link(A: bytes, B: bytes, syms: dict, cls: tuple) -> tuple[bytes, dict]:
    """The fast profile's payload from the two assemblies: every field that names a moved region back at its
    chip address (the resident part runs in place when there is no fast RAM), and the relocation table."""
    res = syms["hal_resident_end"] - LOADADDR
    tab = syms["fast_reloc"] - LOADADDR
    if len(B) != len(A) + FAST_PAD:
        raise BuildError(f"fast profile: the two assemblies differ in length ({len(A)}, {len(B)})")
    if A[res:] != B[res + FAST_PAD:]:
        raise BuildError("fast profile: the tail (packed blobs, store, tables) holds address fields of a moved region")
    out = bytearray(A)
    fields: dict[str, list[int]] = {c[0]: [] for c in cls}
    tail, bad, i = [], [], 0
    while i < res:
        if A[i:i + 2] == B[i:i + 2]:
            i += 2
            continue
        va, vb = struct.unpack_from(">I", A, i)[0], struct.unpack_from(">I", B, i)[0]
        for k, (nm, _, _, sa, sb) in enumerate(cls):
            lo, hi = MAP[nm], MAP[f"{nm}_END"]
            if k == 0 and vb - va == sb - sa + FAST_PAD and res <= va - sa - LOADADDR <= len(A):
                tail.append(i)                      # into the tail: stays in chip RAM
                break
            if vb - va == sb - sa and lo <= va - sa <= (syms["hal_resident_end"] if k == 0 else hi + FAST_TAIL.get(nm, 0)):
                fields[nm].append(i)
                break
        else:
            bad.append(i)
            i += 2
            continue
        struct.pack_into(">I", out, i, va - sa)
        i += 4
    if bad:
        raise BuildError("fast profile: words that differ between the two assemblies and are no 32-bit address "
                         "field: " + ", ".join(f"${LOADADDR + x:06X}" for x in bad[:8]) + f" ({len(bad)})")
    t = bytearray()
    for nm, _, off, _, _ in cls:
        if fields[nm]:
            t += struct.pack(">IH", MAP[nm] - off, len(fields[nm]) - 1)
            t += b"".join(struct.pack(">H", x) for x in fields[nm])
    t += struct.pack(">I", 0)
    if len(t) > 2 * FAST_RELOC_WORDS:
        raise BuildError(f"fast profile: the relocation table needs {len(t)} bytes, {2 * FAST_RELOC_WORDS} reserved")
    if any(out[tab:tab + 2 * FAST_RELOC_WORDS]) or tab < res or tab + 2 * FAST_RELOC_WORDS > len(A):
        raise BuildError("fast profile: the relocation table's room is not in the tail (past hal_resident_end) or not empty")
    out[tab:tab + len(t)] = t
    rep = {"block_bytes": FAST_BLOCK, "classes": {nm: {"chip": f"${MAP[nm]:06X}", "offset": f"${off:05X}",
                                                        "fields": len(fields[nm])}
                                                  for nm, _, off, _, _ in cls},
           "fields": sum(map(len, fields.values())), "tail_fields": len(tail), "table_bytes": len(t),
           "table_reserved": 2 * FAST_RELOC_WORDS, "resident_bytes": res,
           "regions": [c[0] for c in cls], "hal_offset": f"${FAST_CLASSES[0][2]:X}",
           "status_offset": "$14 (ST_FBASE: fast address of LOADADDR's copy, 0 = in place)"}
    return bytes(out), rep


def r3c_pass0(a, work: Path, gen: Path, hal_src: Path, assemble, dummy: list) -> dict | None:
    """pal9: R3c's chip routines (r_main.s r3c_cbeg..r3c_cend: run only from PMC in chip RAM, copied there by
    hal.s hal_r3c) out of a bank build's resident part. Pass 0 assembles them in place (tables hal, the placeholder
    blobs: no layout check), A and B (the moved regions' symbols, the HAL's origin shifted): equal but for the head's
    vector (+4 gfx_unzx0, +8 MAP_PFDATA: hal_r3c writes them), so position-independent. WORK/r3c_block.bin takes
    them with the vector zeroed; every later assembly gets R3C_XBLK (r_main.s leaves them out) and R3C_TAIL (the
    file in the tail: gen_data; hal.s hal_r3c). None when the build has no R3c (PAL_R3C without V / P moved)."""
    pa, syms = assemble({"tables": "hal", "gap": [], "after": dummy, "s2": None})
    if "r3c_cbeg" not in syms:
        return None
    lo, hi = syms["r3c_cbeg"] - LOADADDR, syms["r3c_cend"] - LOADADDR
    pbb = work / "r3c_b.bin"
    asm_bin(hal_src, pbb, "68020", [work / "gen_b", gen, HAL_DIR, SHRINKLER_SRC, ROOT], list(a.define) + ["FASTPROF=1"])
    pb = pbb.read_bytes()
    pbb.unlink()
    blk, blk_b = bytearray(pa[lo:hi]), pb[lo:hi]
    if len(pa) != len(pb) or len(blk) < 28 or len(blk) % 4 or blk[:4] != b"R3C1":
        raise BuildError(f"R3c pass 0: r3c_cbeg..r3c_cend ({len(blk)} b) is no routine block ('R3C1' head, longs)")
    diff = [i for i in range(0, len(blk), 2) if blk[i:i + 2] != blk_b[i:i + 2] and not 4 <= i < 12]
    if diff:
        raise BuildError("R3c pass 0: the routines differ between the fast assemblies A and B at "
                         + ", ".join(f"+{i}" for i in diff[:8]) + ": not position-independent")
    cap, pmc = syms.get("PM_CODESZ", 2048), syms.get("PMC", 0)
    if len(blk) > cap:
        raise BuildError(f"R3c pass 0: the routines ({len(blk)} b) do not fit PM_CODESZ ({cap})")
    blk[4:12] = bytes(8)
    path = work / "r3c_block.bin"
    path.write_bytes(bytes(blk))
    a.define = list(a.define) + ["R3C_XBLK=1", "R3C_TAIL=1"]
    return {"path": path, "block": bytes(blk), "pmc": f"${pmc:06X}"}


def asm_bin(src: Path, out: Path, cpu: str, incs: list[Path], defines: list[str],
            listing: Path | None = None) -> bytes:
    cmd = [VASM, "-Fbin", f"-m{cpu}", "-quiet"]
    for i in incs:
        cmd += ["-I", i]
    for dfn in defines:
        cmd += [f"-D{dfn}"]
    if listing:
        cmd += ["-L", listing, "-Lnf"]
    cmd += ["-o", out, src]
    run(cmd, cwd=ROOT)
    return out.read_bytes()


# ---------------------------------------------------------------------------- build
def resolve_store(spec: str, mods: dict[str, Path], playable: bool = False, content: str = "m2p") -> str:
    """--store auto: the m2 set when the gfx module (the store's only reader, gfx_decode) is not
    the stub, else none, so stub-module builds keep M1's small payload and short boot. A playable
    build (no --scenario) takes m2p instead: m2 plus the player frames no capture shows, in region
    S4 (M4 s9h); the scenario, timing and bench builds keep m2 and stay byte-identical."""
    if spec != "auto":
        return spec
    return "none" if module_kind("gfx", mods["gfx"]) == "stub" else (content if playable else "m2")


STORE_FILES = ("s1.bin", "s2.bin", "s3.bin", "s4.bin", "blank.bin", "store.json", "tiles.json", "loadplan.json")


def clear_store_dir(od: Path) -> None:
    """Remove an earlier build's store files from WORK/store, so that nothing stale can be packed."""
    for n in STORE_FILES:
        (od / n).unlink(missing_ok=True)


def define_number(defines, name: str) -> int | None:
    """The value of a --define NAME=VALUE (decimal, 0x.. or $..); None when NAME is not given."""
    for d in defines:
        k, _, v = d.partition("=")
        if k == name:
            try:
                return int(v[1:], 16) if v.startswith("$") else int(v, 0)
            except ValueError:
                raise BuildError(f"--define {d}: not a number (the store check reads it)") from None
    return None


def store_for_build(a, work: Path, sc_path: Path | None, reserve: dict) -> tuple[stores.Store | None, dict | None]:
    """The build's tile store (--store): a content set, the scenario's own set, a store directory, or
    none. Whatever the source, the store ends up written to WORK/store, and the build packs and
    ships exactly those files (build() checks them against the returned store's regions)."""
    if a.store == "none":
        return None, None
    od = work / "store"
    if a.store == "scenario":
        if sc_path is None:
            raise BuildError("--store scenario needs --scenario")
        c = stores.scenario_content(sc_path, tiles=stores.rom_tiles(a.roms))
        clear_store_dir(od)
        return stores.build(c.name, od, a.roms, a.jobs, reserve=reserve, content_override=c)
    if a.store in stores.CONTENT_SETS:
        clear_store_dir(od)
        return stores.build(a.store, od, a.roms, a.jobs, reserve=reserve)
    # a store directory (stores.py build --out DIR, or an earlier build's WORK/store): read from DIR
    # itself, checked against its own store.json and decoded against the ROMs, then copied to WORK/store
    d = Path(a.store)
    d = d if d.is_absolute() else ROOT / d
    if not (d / "store.json").exists():
        raise BuildError(f"--store {a.store}: not a content set ({', '.join(stores.CONTENT_SETS)}, scenario, none) "
                         "and not a store directory (no store.json)")
    try:
        st = stores.load_store(d)
    except (ValueError, KeyError) as e:
        raise BuildError(f"--store {a.store}: {e}") from None
    probs = stores.store_problems(st)
    if probs:
        raise BuildError(f"--store {a.store}: the directory's files disagree with its store.json: " + "; ".join(probs))
    want = {"S1", "BLANK"}
    if not want <= set(st.regions) or not set(st.regions) <= {"S1", "S2", "S3", "S4", "BLANK"}:
        raise BuildError(f"--store {a.store}: regions {', '.join(sorted(st.regions))}; a store has S1 and BLANK, "
                         "and S2, S3 and S4 at most")
    ck = stores.check_store(st, stores.rom_tiles(a.roms))
    bad = [f"{s}: {ck[s]['bad']} of {ck[s]['checked']} tiles ({'; '.join(ck[s]['examples'][:3])})"
           for s in stores.SETS if ck[s]["bad"]]
    if bad or ck["blank_flags"] != "ok" or ck["block_overlaps"] or ck["blocks_below_directory"]:
        raise BuildError(f"--store {a.store}: the store does not decode to the ROM tiles: " + "; ".join(
            bad + [f"blank flags {ck['blank_flags']}, {ck['block_overlaps']} block overlaps, "
                   f"{ck['blocks_below_directory']} blocks below the directory end"]))
    st.report["check"] = ck
    if reserve.get("S2") and "S2" in st.regions and len(st.regions["S2"][1]) + reserve["S2"] > m2map.by_name(
            m2map.REGIONS, m2map.SUBREGIONS)["S2"].size:
        raise BuildError(f"store {d} leaves no room in S2 for the scripted-input and replay tables ({reserve['S2']} bytes)")
    clear_store_dir(od)                 # after the load: DIR may be this very WORK/store
    rep = stores.write_store(st, od)
    return st, rep


def store_file(work: Path, st: stores.Store, rn: str) -> Path:
    """WORK/store/<region>.bin, checked to hold exactly the store's region rn (what verify checks)."""
    p = work / "store" / f"{rn.lower()}.bin"
    data = p.read_bytes() if p.exists() else None
    if data != st.regions[rn][1]:
        raise BuildError(f"{p} does not hold the store's region {rn} "
                         f"({'missing' if data is None else 'different bytes'}); refusing to pack it")
    return p


def pack_blob(b: dict, level: int) -> dict:
    """Shrinkler-pack one blob; parity 'try' packs both ways and keeps the smaller."""
    data = Path(b["path"]).read_bytes()
    modes = (True, False) if b["parity"] == "try" else (b["parity"],)
    best = None
    for par in modes:
        path, info = shrink(data, level, par)
        if best is None or info["packed"] < best[1]["packed"]:
            best = (path, info, par)
    path, info, par = best
    return {**b, "parity": par, "packed_path": path, "range": (b["dest"], b["dest"] + len(data)), "sha1": sha1(data),
            **info}


def split_blob(b: dict, room: int, level: int, work: Path, next_id: int, step: int = 512) -> tuple[dict, dict] | None:
    """Split blob b's raw data at the largest point (multiple of step) whose packed head fits room
    bytes; head and tail unpack to consecutive destinations. None if no useful split exists."""
    data = Path(b["path"]).read_bytes()
    lo, hi, best = 0, len(data) // step, None
    while lo < hi:
        mid = (lo + hi + 1) // 2
        hp = work / f"{Path(b['path']).stem}.head.bin"
        hp.write_bytes(data[:step * mid])
        h = pack_blob({**b, "path": hp, "parity": b["parity"]}, level)
        if (h["packed"] + 1 + 3) & ~3 <= room:
            lo, best = mid, h
        else:
            hi = mid - 1
    if best is None or step * lo < 8192 or step * lo >= len(data):
        return None
    k = step * lo
    hp = work / f"{Path(b['path']).stem}.head.bin"
    hp.write_bytes(data[:k])
    tp = work / f"{Path(b['path']).stem}.tail.bin"
    tp.write_bytes(data[k:])
    head = pack_blob({**b, "path": hp, "dest": b["dest"], "name": b["name"] + "_head"}, level)
    tail = pack_blob({**b, "path": tp, "dest": b["dest"] + k, "name": b["name"] + "_tail"}, level)
    head.update(id=b["id"], region=b["region"])
    tail.update(id=next_id, region=b["region"])
    return head, tail


def check_blob(b: dict) -> str:
    lo, hi = b["range"]
    reg = region_of(lo, hi)
    if b["name"] == "image":
        if reg is None or reg.name != "IMAGE":
            raise BuildError("the image does not fit the IMAGE region")
    elif b["name"].startswith("store_"):
        want = b["name"][6:].split("_")[0].upper()
        if reg is None or reg.name != ("TFLAGS" if want == "BLANK" else want):
            raise BuildError(f"store blob {b['name']} -> ${lo:06X}-${hi - 1:06X} is not inside region {want}")
    elif b.get("state"):                    # --start-state: the game's pages, nothing else
        if reg is None or reg.name not in SS_PAGES:
            raise BuildError(f"state blob {b['name']} -> ${lo:06X}-${hi - 1:06X} is not inside one game page")
    elif reg is None or not reg.blob:
        raise BuildError(f"blob {b['name']} -> ${lo:06X}-${hi - 1:06X} is not inside one region that accepts "
                         f"blobs ({', '.join(r.name for r in m2map.REGIONS if r.blob)})")
    return reg.name


def build(a) -> dict:
    t0 = time.time()
    out = Path(a.out)
    out = out if out.is_absolute() else ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(a.work) if a.work else out.parent / f"{out.stem}.work"
    work = work if work.is_absolute() else ROOT / work
    gen = work / "gen"
    gen.mkdir(parents=True, exist_ok=True)

    # 1. map: checks, then the includes (this build's copy, and the shared one)
    errs = m2map.check()
    if errs:
        raise BuildError("chip-RAM map check failed:\n  " + "\n  ".join(errs))
    m2map.atomic_write(gen / "m2map.i", m2map.gen_asm())
    m2map.atomic_write(gen / "m2map.json", json.dumps(m2map.gen_json(), indent=1) + "\n")
    shared = m2map.write(m2map.GEN_DIR)
    if m1.AMI_SPRITE[0] != MAP["SPRBUF"] or m1.TICK_HOOK != TICK_HOOK or m1.LOADADDR != LOADADDR:
        raise BuildError("m1.py's patch constants differ from the M2 map (SPRBUF, TICK_HOOK, LOADADDR)")

    # sources
    mods = resolve_modules(a.modules)
    store_req = a.store
    a.store = resolve_store(a.store, mods, playable=not a.scenario, content=getattr(a, "content", "m2p"))
    xd = [d for d in os.environ.get("M2_DEFINES", "").split() if d not in a.define]    # M7: for tools without --define (m2accept.py)
    if not a.scenario and not any(d.split("=")[0] in ("M7OPT", "M7O_OFF") for d in list(a.define) + xd):
        xd.append("M7OPT=1")                 # M7 speed work (plan.md F1): on in the playable build; --define M7O_OFF=1: the old paths
    if not a.scenario and not any(d.split("=")[0] in ("M7O_C1", "M7O_C1OFF", "M7O_OFF") for d in list(a.define) + xd):
        xd.append("M7O_C1=5")                # decision 90 (deferred 261): D, the planning beside the running chain, on in the playable build; --define M7O_C1OFF: off
    a.define = list(a.define) + xd
    hal_src, hal_desc = resolve_source(a.hal, HAL_PATH, work, "hal")
    boot_src, boot_desc = resolve_source(a.boot, BOOT_PATH, work, "boot")
    hal_text = hal_src.read_text(errors="replace")
    # auto: the M1 shim only for a HAL that does not call r_init (the M1 HAL). T2's hal.s still
    # names bg_init in its M1 build path, so testing for "bg_init" (T0) included the shim needlessly.
    shim = {"on": True, "off": False}.get(a.shim, re.search(r"\br_init\b", hal_text) is None)

    # 2-3. ROMs, patched image
    regions = roms.load_regions(Path(a.roms)) if a.roms else roms.load_regions()
    img = bytearray(regions["maincpu"])
    ptab = Path(a.patches) if a.patches else (PATCHES_M2 if PATCHES_M2.exists() else PATCHES_M1)
    patches = m1.load_patches(ptab)
    marks = [p for p in patches if p["kind"] == "mark"]
    plog = m1.apply_patches(img, [p for p in patches if p["kind"] != "mark"]) + apply_marks(img, marks)
    image_data = []
    for spec in getattr(a, "image_data", None) or []:
        pth, _, at = spec.rpartition("@")
        addr = int(at[1:], 16) if at.startswith("$") else int(at, 0)
        data = Path(pth).read_bytes()
        if addr < 0 or addr + len(data) > len(img):
            raise BuildError(f"--image-data {spec}: outside the program image")
        if any(b != 0xFF for b in img[addr:addr + len(data)]):
            raise BuildError(f"--image-data {spec}: ${addr:06X}-${addr + len(data) - 1:06X} is not all $FF fill")
        img[addr:addr + len(data)] = data
        image_data.append({"file": pth, "addr": f"${addr:06X}", "bytes": len(data), "sha1": sha1(data)})
    (work / "image.bin").write_bytes(img)

    # inputs: scenario or DIP preset
    sc_path = None
    if a.scenario:
        sc_path = Path(a.scenario)
        sc_path = sc_path if sc_path.is_absolute() else ROOT / sc_path
        sc = m1_scenario.load(sc_path)
    else:
        sc = {"name": f"joystick_{a.dips}", "dips": a.dips, "events": []}
        m1_scenario.validate(sc)
    has_scen = 1 if a.scenario else 0

    # lockstep pacing table (test builds): bodies started at each arcade tick end
    pace = []
    if a.pace:
        with open(a.pace) as f:
            for r in csv.DictReader(f):
                if int(r["tick"]) != len(pace):
                    raise BuildError(f"{a.pace}: ticks not consecutive at {r['tick']}")
                pace.append(int(r.get("vbl_end", r.get("end_frame"))) + 1)
        pace = pace[:a.pace_max]
    irqs = m1.irq_points(Path(a.irqpts)) if a.irqpts else []
    for _, pc, _ in irqs:       # a body is entered at an instruction of the game: none inside a replaced one
        if any(p["site"] < (pc & ~1) < p["site"] + 6 for p in marks):
            raise BuildError(f"{a.irqpts}: interrupt point ${pc & ~1:06X} lies inside an instruction a mark patch replaces")
    ss = None
    if getattr(a, "start_state", None):     # test builds: start from a MAME state (hal.s SCEN_START)
        ss = start_state(a, work, patches, sc, irqs)
        irqs = ss["irqs"]
    elif getattr(a, "end_vbl", None) is not None:
        raise BuildError("--end-vbl: only with --start-state")
    tables, tables_bytes = gen_tables(pace, irqs, bool(a.irqpts))
    (gen / "m1cfg.i").write_text(gen_cfg(a, has_scen, pace, irqs, bool(marks)) + (ss["cfg"] if ss else ""))
    payload = work / "payload.bin"
    lst = work / "payload.lst"

    fast = getattr(a, "profile", "chip") == "fast"
    if fast:
        if shim:
            raise BuildError("--profile fast needs the M2 HAL (no M1 shim)")
        fcls = fast_regions(getattr(a, "fast_regions", None))
        fimg, fimg_rep = fast_image(img, patches, fcls, getattr(a, "fast_drop", None))
        for k, nm in enumerate(("gen_a", "gen_b")):
            (work / nm).mkdir(exist_ok=True)
            m2map.atomic_write(work / nm / "m2map.i", fast_map((gen / "m2map.i").read_text(), k, fcls))

    r3c = None                              # pal9: R3c's chip routines in the tail (bank builds with PAL_R3C: r3c_pass0)

    def assemble(layout: dict) -> tuple[bytes, dict]:
        (gen / "m1data.i").write_text(gen_data(mods, shim, sc, tables, {**layout, "snd": snd_blobs, "r3c": r3c and r3c["path"]},
                                            getattr(a, "include", None), fast,
                                            fimg if fast else "", *((ss["scen"], ss["tab"]) if ss else ())))
        if fast:            # assembly A: the moved regions' symbols shifted (fast_link puts them back)
            asm_bin(hal_src, payload, "68020", [work / "gen_a", gen, HAL_DIR, SHRINKLER_SRC, ROOT],
                    list(a.define) + ["FASTPROF=1"], lst)
            pa = payload.read_bytes()
            return pa, fast_unshift(m1.symbols(lst), len(pa), fcls)
        asm_bin(hal_src, payload, "68020", [gen, HAL_DIR, SHRINKLER_SRC, ROOT], a.define, lst)
        return payload.read_bytes(), m1.symbols(lst)

    # 4. blobs: the image, the store regions S1/S3/BLANK, then --blob files (placeholders first)
    user_blobs = [parse_blob(x) for x in a.blob]
    snd_blobs = []                          # b3e: --snd-blob, the sound set's pieces (playable fast build only)
    snd_s1 = getattr(a, "content", "m2p") == "s1"   # s3i2b: --content s1, both profiles (pieces checked after the store)
    for k, x in enumerate(a.snd_blob):
        if a.scenario or not (fast or snd_s1):
            raise BuildError("--snd-blob: the playable fast build only (--profile fast, no --scenario), "
                             "or the playable --content s1 build")
        b = pack_blob({**parse_blob(x), "parity": "try", "name": f"snd{k}"}, a.shrink_level)
        if not snd_s1 and not any(lo <= b["range"][0] and b["range"][1] <= hi for lo, hi in SND_PIECES):
            raise BuildError(f"--snd-blob {x}: not inside one vacated piece")
        snd_blobs.append({**b, "id": k})
    if snd_blobs:                           # snd.s: the set's base (its header and tables), no run-time relocation
        a.define = list(a.define) + [f"SND_SET={snd_blobs[0]['dest']}"]
    # s4m2b: a build with a sound set (playable only) assembles the decruncher without ShrinklerLoad /
    # ShrinklerFree (dos loaders, never called): a trimmed copy in gen/ shadows SHRINKLER_SRC's
    trim = gen / "ShrinklerDecompress.S"
    if snd_blobs:
        src = (SHRINKLER_SRC / "ShrinklerDecompress.S").read_text()
        trim.write_text(src[:src.index("; Load and decompress a Shrinkler-compressed data file with header.")])
    elif trim.exists():
        trim.unlink()
    store_names = ("S1", "S3", "BLANK")
    n_blobs = pass1_blob_count(len(store_names) if a.store != "none" else 0, a.fill_gap,
                               len(user_blobs) + (len(ss["blobs"]) if ss else 0))
    dummy = [{"id": i, "dest": 0, "parity": True, "name": f"placeholder{i}", "packed_path": SHIM}
             for i in range(n_blobs)]
    if fast and getattr(a, "bank", 0) and any(x.partition("=")[0] == "PAL_R3C" for x in a.define) \
            and not any(x.partition("=")[0] == "R3C_FAST" for x in a.define):    # R3C_FAST: in the resident
        r3c = r3c_pass0(a, work, gen, hal_src, assemble, dummy)
    # pass 1: is the HAL region large enough for the scripted-input table and the replay tables?
    _, syms1 = assemble({"tables": "hal", "gap": [], "after": dummy, "s2": None})
    res1 = syms1.get("hal_resident_end", 0)
    tables_at = tables_at_for(a.tables, res1)
    scen_bytes = 12 * (len(ss["runs"] if ss else m1_scenario.runs(sc)) + 1)    # dc.l vbl, dc.w IN0-IN3 per run, and the end record
    reserve = {"S2": (scen_bytes + (tables_bytes or 4) + 3) & ~3} if tables_at == "s2" else {}
    # T6: --store auto in a replay build whose tables do not fit the HAL region: the m2 store
    # leaves only about 5 KB in S1-S3, so take the scenario's own (smaller) store, which leaves
    # room for the tables in S2 (m1_demo, m2_attract_pics, m2_stage1_long with the real modules).
    if store_req == "auto" and a.store == "m2" and reserve and sc_path is not None:
        a.store = "scenario"

    # the tile store (content set) for this build
    try:
        st, srep = store_for_build(a, work, sc_path, reserve)
    except ValueError as e:
        raise BuildError(f"tile store: {e}") from None
    # --define SPR_DATA=ADDR SPR_DATA_SIZE=N (measuring builds: spr.s's CPU data in a bank region, with
    # SPR_IN_STORE=1 that switches spr.s's own check off): the store must not reach into that block.
    sd, sn = define_number(a.define, "SPR_DATA"), define_number(a.define, "SPR_DATA_SIZE")
    if st is not None and sd is not None and sn is not None:
        spans = {rn: (ad, ad + len(dt)) for rn, (ad, dt) in st.regions.items() if len(dt)}
        for rn, n in reserve.items():           # the replay tables behind S2's blocks
            lo, hi = spans.get(rn, (MAP[rn], MAP[rn]))
            spans[rn] = (lo, hi + n)
        for rn, (lo, hi) in sorted(spans.items()):
            if lo < sd + sn and sd < hi:
                raise BuildError(f"tile store: region {rn} ${lo:06X}-${hi - 1:06X} reaches into SPR_DATA "
                                 f"${sd:06X}-${sd + sn - 1:06X} (--define SPR_DATA / SPR_DATA_SIZE)")
    if snd_blobs and snd_s1:                # s3i2b (M5 Q5): S3's free tail (stores.py fills S3 from its start) is
        s3 = st.regions.get("S3") if st is not None else None   # a piece: chip its only one, fast a third one
        tail = (s3[0] + len(s3[1]) if s3 else MAP["S3"], MAP["S3_END"])
        pieces = (SND_PIECES if fast else ()) + (tail,)
        for b in snd_blobs:
            if not any(lo <= b["range"][0] and b["range"][1] <= hi for lo, hi in pieces):
                raise BuildError(f"--snd-blob {a.snd_blob[b['id']]}: not inside one piece ("
                                 + ", ".join(f"${lo:06X}-${hi - 1:06X}" for lo, hi in pieces) + ")")
    if st is not None and "S4" in st.regions:     # M4 s9h: S4 lies in the image's $FF fill hole, so its
        s4a, s4d = st.regions["S4"]                  # blocks travel in the image blob
        o = s4a - MAP["IMAGE_BASE"]
        if o < 0 or o + len(s4d) > len(img) or any(b != 0xFF for b in img[o:o + len(s4d)]):
            raise BuildError(f"store region S4 ${s4a:06X}-${s4a + len(s4d) - 1:06X} is not $FF fill in the image")
        img[o:o + len(s4d)] = s4d
        (work / "image.bin").write_bytes(img)
    blobs = [{"path": work / "image.bin", "dest": MAP["IMAGE_BASE"], "parity": True, "name": "image"}]
    s2_path = None
    if st is not None:
        for rn in store_names:
            if rn in st.regions and len(st.regions[rn][1]):
                addr, _ = st.regions[rn]
                blobs.append({"path": store_file(work, st, rn), "dest": addr, "parity": "try",
                              "name": f"store_{rn.lower()}"})
        if "S2" in st.regions and len(st.regions["S2"][1]):
            s2_path = store_file(work, st, "S2")
            if st.regions["S2"][0] != MAP["S2"]:
                raise BuildError("the store's S2 image does not start at MAP_S2")
    blobs += user_blobs + (ss["blobs"] if ss else [])
    packed = []
    for i, b in enumerate(blobs):
        pb_ = pack_blob(b, a.shrink_level)
        pb_["id"] = i
        pb_["region"] = check_blob(pb_)
        packed.append(pb_)
    for i, x in enumerate(packed):                  # destinations must not overlap each other
        for y in packed[i + 1:]:
            if x["range"][0] < y["range"][1] and y["range"][0] < x["range"][1]:
                raise BuildError(f"blobs {x['name']} and {y['name']} have overlapping destinations")

    # pass 2: final resident size; pass 3: blobs that fit between the resident part and S2
    s2_used = s2_path is not None or tables_at == "s2"
    layout = {"tables": tables_at, "gap": [], "after": packed, "s2": s2_path}
    pb, syms = assemble(layout)
    res2 = syms.get("hal_resident_end", LOADADDR + len(pb))
    if s2_used and a.fill_gap:
        room = MAP["S2"] - ((res2 + 3) & ~3)
        gap, after = [], []
        for b in sorted(packed, key=lambda x: -x["packed"]):
            need = (b["packed"] + 1 + 3) & ~3
            if need <= room:
                gap.append(b)
                room -= need
            else:
                after.append(b)
        # split the largest store blob left after S2 so that its first part fills the rest of the gap
        cand = [b for b in after if b["name"].startswith("store_")]
        split = cand and room >= 8192
        for _ in range(2):
            if split:
                big = max(cand, key=lambda x: x["packed"])
                # +1 blob_table entry (12 b); s4m2b: a build with a sound set (playable only) at 64-b steps
                part = split_blob(big, room - (16 if snd_blobs else 64), a.shrink_level, work, len(packed),
                                  64 if snd_blobs else 512)
                if part:
                    head, tail = part
                    after = [tail if b is big else b for b in after]
                    gap.append(head)
                    packed = [x for x in packed if x is not big] + [head, tail]
            if gap:
                layout = {"tables": tables_at, "gap": sorted(gap, key=lambda x: x["id"]),
                          "after": sorted(after, key=lambda x: x["id"]), "s2": s2_path}
                pb, syms = assemble(layout)
            # s4m2b: with 1024..8191 b of room the split is made only where the payload overflows without it,
            # so every build that fits without it is unchanged
            if split or not cand or room < 1024 or (len(pb) + 511) // 512 * 512 + LOADADDR <= PAYLOAD_END:
                break
            split = True
    fast_rep = None
    if fast:
        pbb = work / "payload_b.bin"
        asm_bin(hal_src, pbb, "68020", [work / "gen_b", gen, HAL_DIR, SHRINKLER_SRC, ROOT],
                list(a.define) + ["FASTPROF=1", f"FASTB_PAD={FAST_PAD}"])
        pb, fast_rep = fast_link(pb, pbb.read_bytes(), syms, fcls)
        fast_rep.update(fimg_rep)
        if r3c:                             # pal9: where the block lies in the payload (chip, dead after bank_boot)
            at = pb.find(r3c["block"])
            if at < syms["hal_resident_end"] - LOADADDR or pb.find(r3c["block"], at + 1) != -1:
                raise BuildError("R3c's tail block is not once in the payload's tail")
            fast_rep["r3c_tail"] = {"bytes": len(r3c["block"]), "at": f"${LOADADDR + at:06X}", "pmc": r3c["pmc"],
                                    "sha1": hashlib.sha1(r3c["block"]).hexdigest()}
        payload.write_bytes(pb)
        pbb.unlink()
    load = struct.unpack_from(">I", pb, 4)[0]
    if pb[:4] != b"MUGP" or load != LOADADDR:
        raise BuildError("payload header is not 'MUGP' at LOADADDR")
    missing = [f"{m}: {x}" for m, ss in API_ENTRIES.items() for x in ss if x not in syms]
    if missing:
        raise BuildError("payload lacks m2api.i entry points: " + ", ".join(missing))
    if syms.get("hal_tick_end", TICK_HOOK) != TICK_HOOK:
        raise BuildError("hal_tick_end moved")
    for n, (sym, _, _) in enumerate(MARK_SLOTS if marks else ()):
        if struct.unpack_from(">HI", pb, MARK_VEC - LOADADDR + 6 * n) != (0x4EF9, syms.get(sym, -1)):
            raise BuildError(f"the HAL's mark vector: slot {n} at ${MARK_VEC + 6 * n:06X} is not `jmp {sym}`")
    resident_end = syms.get("hal_resident_end", LOADADDR + len(pb))
    pend = LOADADDR + len(pb)
    if resident_end > RESIDENT_END:
        raise BuildError(f"HAL + renderer code and data end at ${resident_end:06X}, beyond the HAL region "
                         f"(${RESIDENT_END:06X})" + ("; the tables count too (--tables s2 moves them)"
                                                    if tables_at == "hal" else ""))
    psz = syms.get("SND_PSZ", 0)            # M5 (s3o7c): the music player's state lies past hal_resident_end (sndplay.s snd_pse)
    if "BA_PST" in syms:                    # session 30: a bank build keeps it in its bank area (load.s BA_PST, snd.s)
        psz = 0
    if resident_end + psz > RESIDENT_END:
        raise BuildError(f"the music player's state ({psz} b past hal_resident_end ${resident_end:06X}) runs beyond "
                         f"the HAL region (${RESIDENT_END:06X}): {RESIDENT_END - resident_end} b free")
    for k, b in enumerate(snd_blobs):       # b3e: a packed source must not lie in its own or an earlier destination
        s0 = syms[f"snd_blob_{k}"]
        b["source"] = (s0, s0 + b["packed"] + 1)
        if any(s0 < c["range"][1] and c["range"][0] < s0 + b["packed"] + 1 for c in snd_blobs[:k + 1]):
            raise BuildError(f"snd blob {k}: its packed source ${s0:06X} lies in a destination unpacked before it")
    if (pend - LOADADDR + 511) // 512 * 512 + LOADADDR > PAYLOAD_END:
        raise BuildError(f"payload end ${pend:06X} beyond ${PAYLOAD_END:06X}")
    if len(pb) > DISK_BYTES:
        raise BuildError(f"payload of {len(pb)} bytes does not fit one disk ({DISK_BYTES})")
    if s2_used and syms.get("m2_gap_end", 0) > MAP["S2"]:
        raise BuildError(f"the resident part and the gap blobs reach into S2 (end ${syms['m2_gap_end']:06X})")
    if s2_used and syms.get("m2_s2_end", 0) > MAP["S2_END"]:
        raise BuildError(f"the in-place S2 part is larger than S2 (end ${syms['m2_s2_end']:06X})")
    if s2_used and syms.get("m2_s2_image") != MAP["S2"]:
        raise BuildError("the in-place S2 part does not start at MAP_S2")
    for b in packed:
        lo, hi = b["range"]
        if lo < pend and LOADADDR < hi:
            raise BuildError(f"blob {b['name']} destination ${lo:06X}-${hi - 1:06X} overlaps the payload "
                             f"${LOADADDR:06X}-${pend - 1:06X} (it would overwrite packed data while unpacking)")
    for k in ("m2_s2_tables", "scen_table", "pace_table", "irq_table"):
        if k in syms and tables_at == "s2" and not (MAP["S2"] <= syms[k] < MAP["S2_END"]):
            raise BuildError(f"{k} is not inside S2")
    seg = layout_segments(syms, packed, layout, resident_end, pend, st)

    # 6. ADF
    boot = work / "boot.bin"
    bdef = [f"FAST_ALLOC={FAST_ALLOC}"] if fast else []         # the bootblock's AllocMem (boot.s)
    if fast and getattr(a, "fast_mmu", 0):
        bdef.append(f"FAST_ALLOC_MMU={FAST_ALLOC_MMU}")      # the larger allocation first (boot.s)
    if getattr(a, "gate", 0):                                # M6-2: the boot gate (boot.s GATE)
        if not fast:
            raise BuildError("--gate 1 needs --profile fast (the gate checks the fast block)")
        bdef.append("GATE=1")
    bb = asm_bin(boot_src, boot, "68000", [], bdef)
    if fast:
        if bb.count(b"MUGF" + struct.pack(">I", FAST_ALLOC)) != 1:
            raise BuildError(f"--profile fast: the bootblock ({boot_desc}) does not allocate the fast block: its "
                             f"'MUGF' marker for {FAST_ALLOC} bytes is missing (src/boot/boot.s, FAST_ALLOC)")
        fast_rep["boot_alloc"] = {"define": bdef[0], "bytes": FAST_ALLOC}
        if getattr(a, "fast_mmu", 0):
            if bb.count(b"MUGM" + struct.pack(">I", FAST_ALLOC_MMU)) != 1:
                raise BuildError(f"--fast-mmu 1: the bootblock ({boot_desc}) does not try the larger allocation: its "
                                 f"'MUGM' marker for {FAST_ALLOC_MMU} bytes is missing (src/boot/boot.s, FAST_ALLOC_MMU)")
            fast_rep["boot_alloc"]["mmu_bytes"] = FAST_ALLOC_MMU
    man = adf.build(boot, payload, out, [], 1)

    store_info = None
    if st is not None:
        rp = srep or st.report
        store_info = {"requested": store_req, "set": rp.get("set"), "set_id": rp.get("set_id"), "tiles": rp.get("tiles"),
                      "blocks": rp.get("blocks"), "bytes": rp.get("bytes"), "regions": rp.get("regions"),
                      "check": rp.get("check"), "dir": str(work / "store"),
                      "built_from": ("content set" if a.store in stores.CONTENT_SETS else
                                     "the scenario's own tile use" if a.store == "scenario" else
                                     f"store directory {rp.get('loaded_from', a.store)}"),
                      "shipped_sha1": {rn: sha1(data) for rn, (_, data) in sorted(st.regions.items())}}
    rep = {
        "adf": str(out), "payload_bytes": len(pb), "payload_range": f"${LOADADDR:06X}-${pend - 1:06X}",
        "hal_resident_end": f"${resident_end:06X}", "hal_region_end": f"${RESIDENT_END:06X}",
        "resident_bytes_free": RESIDENT_END - resident_end,
        "boot_read_bytes": (len(pb) + 511) // 512 * 512, "boot_read_tested_a1200": BOOT_READ_TESTED,
        "scenario": sc["name"], "dips": sc["dips"], "settings": None if has_scen else settings_defaults(a),
        "has_scenario": bool(has_scen), "has_bg": True,
        "debug_halt": bool(a.debug_halt), "force_vbl": a.force_vbl, "boot_line": a.boot_line,
        "pace": {"source": a.pace, "ticks": len(pace)} if pace else None,
        "irqpts": {"source": a.irqpts, "entries": len(irqs)} if a.irqpts else None, "cal_ticks": a.cal_ticks,
        "replay_tables": {"bytes": tables_bytes, "at": tables_at} if tables_bytes else None,
        "scen_table": {"bytes": scen_bytes, "at": tables_at},
        "packer": f"shrinkler -d -{a.shrink_level}",
        "snd_blobs": [{"dest": f"${b['dest']:06X}", "unpacked": b["unpacked"], "packed": b["packed"],
                       "source": f"${b['source'][0]:06X}-${b['source'][1] - 1:06X}"} for b in snd_blobs],
        "blobs": [{"name": b["name"], "dest": f"${b['dest']:06X}", "region": b["region"], "unpacked": b["unpacked"],
                   "packed": b["packed"], "parity": b["parity"], "sha1": b["sha1"],
                   "placed": "gap" if b in layout["gap"] else "after"} for b in packed],
        "store": store_info, "layout": seg,
        "patches": plog, "patch_table": str(ptab.relative_to(ROOT) if ptab.is_relative_to(ROOT) else ptab),
        "modules": {m: {"path": str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p),
                        "kind": module_kind(m, p), "sha1": sha1(p.read_bytes())} for m, p in mods.items()},
        "shim": bool(shim), "hal_source": hal_desc, "boot_source": boot_desc, "defines": a.define,
        "map": {"version": m2map.MAP_VERSION, "checks": "ok", "json": str(gen / "m2map.json"),
                "shared": shared["m2map.json"]},
        "api": api_symbols(),
        "symbols": {k: f"${v:06X}" for k, v in sorted(syms.items()) if k.startswith(SYMBOL_PREFIXES)},
        "renderer_caches": renderer_caches(syms),
        "work": str(work), "adf_manifest": man["boot"],
    }
    if fast:
        rep["profile"], rep["fast"] = "fast", fast_rep
    if image_data or getattr(a, "include", None):
        rep["image_data"] = image_data
        rep["includes"] = list(getattr(a, "include", None) or [])
    if a.verify and st is not None:
        # a scenario store holds only its scenario's tiles: verify that one (T6)
        scs = [sc_path] if (a.verify == "scenario" or a.store == "scenario") and sc_path else stores.scenario_files()
        if getattr(a, "content", None) == "s1" and len(scs) > 1:
            # deferred 189: the s1 set (CONTENT_S1) shows the short attract only; the two scenarios that play the whole
            # attract cannot be covered by it (1,487 of 2,047 tiles missing), so they are left out of its check
            scs = [p for p in scs if p.stem not in ("m1_demo", "m2_attract_pics")]
        v = stores.verify(st, stores.rom_tiles(a.roms), scs, capture=a.capture, loo=False)
        rep["store_verify"] = {k: (x if k != "scenarios" else {n: {kk: vv for kk, vv in y.items() if kk != "examples"}
                                                              for n, y in x.items()}) for k, x in v.items()}
        if v["status"] == "FAIL":
            out.with_suffix(".json").write_text(json.dumps(rep, indent=1) + "\n")
            raise BuildError("store verify failed: " + json.dumps({n: y.get("status") for n, y in v["scenarios"].items()}))
        if v["status"] == "INCOMPLETE":
            print(f"m2.py: warning: store verify incomplete, not checked (no MAME capture): "
                  + ", ".join(n for n, y in v["scenarios"].items() if y.get("status") == "NO CAPTURE")
                  + " (--capture makes them)", file=sys.stderr)
    if ss:
        rep["start_state"] = {"source": a.start_state, "vbl": ss["vbl"], "ticks": ss["ticks"], "runs": len(ss["runs"]),
                              "work_bytes": ss["wlen"], "blobs": [b["name"] for b in ss["blobs"]]}
    rep["build_s"] = round(time.time() - t0, 1)
    out.with_suffix(".json").write_text(json.dumps(rep, indent=1) + "\n")
    return rep


def layout_segments(syms: dict, packed: list, layout: dict, resident_end: int, pend: int, st) -> list[dict]:
    """The payload at load time, segment by segment, and where each piece ends up after the boot."""
    seg = [{"what": "HAL, renderer modules, tables (resident)", "load": f"${LOADADDR:06X}-${resident_end - 1:06X}",
            "after_boot": "resident (HAL region)"}]

    def blob_seg(b):
        lo = syms.get(f"blob_{b['id']}", 0)
        return {"what": f"packed blob {b['name']} ({b['packed']} bytes)", "load": f"${lo:06X}-${lo + b['packed'] - 1:06X}",
                "after_boot": f"unpacked to ${b['range'][0]:06X}-${b['range'][1] - 1:06X} ({b['region']}); "
                              "the packed copy is dead"}
    seg += [blob_seg(b) for b in layout["gap"]]
    if "m2_s2_image" in syms:
        gap_end = syms.get("m2_gap_end", MAP["S2"])
        if gap_end < MAP["S2"]:
            seg.append({"what": "padding", "load": f"${gap_end:06X}-${MAP['S2'] - 1:06X}", "after_boot": "HAL region (free)"})
        e = syms.get("m2_s2_tables", syms.get("m2_s2_end"))
        if e and e > MAP["S2"]:
            seg.append({"what": "store, region S2", "load": f"${MAP['S2']:06X}-${e - 1:06X}", "after_boot": "in place"})
        if "m2_s2_tables" in syms:
            seg.append({"what": "scripted-input table, replay tables", "load": f"${syms['m2_s2_tables']:06X}-${syms['m2_s2_end'] - 1:06X}",
                        "after_boot": "in place (S2)"})
    seg += [blob_seg(b) for b in layout["after"]]
    seg.append({"what": "payload end", "load": f"${pend:06X}", "after_boot": ""})
    return seg


ALL_TARGETS = ("playable", "exact", "time")


def build_all(a) -> int:
    """--all DIR: the M2 ADF set: the playable build and, per scenario with an irqpts.csv, the exact
    (debug-halt) and timing replay builds; built in parallel; summary in DIR/all.json."""
    import copy
    import multiprocessing as mp
    d = Path(a.all)
    d = d if d.is_absolute() else ROOT / d
    d.mkdir(parents=True, exist_ok=True)
    jobs = []
    base = copy.copy(a)
    base.all = None
    pl = copy.copy(base)
    pl.out, pl.work, pl.scenario, pl.debug_halt, pl.irqpts = str(d / "mugsmash-m2.adf"), None, None, False, None
    pl.force_vbl, pl.boot_line = 2, 61
    if not any(x.startswith("M3_DEBUGPAL=") for x in base.define):
        pl.define = list(base.define) + ["M3_DEBUGPAL=0"]    # M4 D11: the playable build in the game's colours
    jobs.append(("playable", pl))
    skipped = []
    irq_dirs = [Path(x) if Path(x).is_absolute() else ROOT / x for x in a.irqpts_dir] + \
        [ROOT / "build/m2/irqpts", ROOT / "build/m1/irqpts"]     # T6: m2-reference.md 7 puts M2's in build/m2
    for scp in stores.scenario_files():
        name = json.loads(scp.read_text())["name"]
        irq = next((p / name / "irqpts.csv" for p in irq_dirs if (p / name / "irqpts.csv").exists()), None)
        if irq is None:
            skipped.append({"scenario": name, "why": f"no {name}/irqpts.csv in "
                                                    f"{', '.join(stores.rel(p) for p in irq_dirs)} "
                                                    f"(tools/build/m1run.py irqpts --scenario {scp.relative_to(ROOT)})"})
            continue
        for kind in ("exact", "time"):
            j = copy.copy(base)
            j.out, j.work = str(d / f"{kind}_{name}.adf"), None
            j.scenario, j.irqpts, j.debug_halt = str(scp), str(irq), kind == "exact"
            j.force_vbl, j.boot_line = 0, -1
            if kind == "exact" and not any(x.startswith("M2_STRIPE=") for x in base.define):
                j.define = list(base.define) + ["M2_STRIPE=1"]     # T6: the checkers' frame stripe
            jobs.append((f"{kind}_{name}", j))
    # warm the shared caches (usage scans, ZX0 blocks) once, so the parallel builds do not each scan
    if resolve_store(a.store, resolve_modules(a.modules)) in stores.CONTENT_SETS:
        a_store = resolve_store(a.store, resolve_modules(a.modules))
        stores.content(a_store, jobs=a.jobs, tiles=stores.rom_tiles(a.roms))
        stores.build(a_store, d / "store_warmup", a.roms, a.jobs, check=False)
        if a.verify:
            spr_npix = (stores.rom_tiles(a.roms)["spr"].reshape(stores.N_SPR, -1) != 0).sum(1)
            for scp in stores.scenario_files():
                src = stores.scenario_source(scp, a.capture)
                if src is not None:
                    stores.usage(src, spr_npix)
    with mp.get_context("fork").Pool(min(len(jobs), max(1, a.jobs))) as pool:
        res = pool.map(_build_job, jobs)
    summary = {"dir": str(d), "builds": dict(res), "skipped": skipped,
               "ok": all(r.get("ok") for _, r in res)}
    (d / "all.json").write_text(json.dumps(summary, indent=1) + "\n")
    for n, r in res:
        print(f"{'OK  ' if r.get('ok') else 'FAIL'} {n}: " + (f"{r['payload_bytes']} bytes, resident free "
              f"{r['resident_bytes_free']}, store {r['store']}, tables {r['tables']}, verify {r.get('store_verify')}"
              if r.get("ok") else r["error"]))
    for x in skipped:
        print(f"SKIP {x['scenario']}: {x['why']}")
    return 0 if summary["ok"] else 1


def _build_job(job):
    name, a = job
    try:
        rep = build(a)
        return name, {"ok": True, "adf": rep["adf"], "payload_bytes": rep["payload_bytes"],
                      "resident_bytes_free": rep["resident_bytes_free"],
                      "store_verify": (rep.get("store_verify") or {}).get("status"),
                      "store": (rep["store"] or {}).get("set"), "tables": (rep["replay_tables"] or {}).get("at"),
                      "build_s": rep["build_s"]}
    except Exception as e:      # noqa: BLE001 - reported per build
        return name, {"ok": False, "error": f"{type(e).__name__}: {e}"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--roms", default=os.environ.get("MUG_ROMS"),
                    help="ROM directory or zip (default: $MUG_ROMS, else arc/mugsmash)")
    ap.add_argument("--out", help="default build/m2/mugsmash-m2.adf (--profile fast: mugsmash-m2-fast.adf)")
    ap.add_argument("--profile", default="chip", choices=("chip", "fast"),
                    help="fast: the resident HAL and renderer code and the renderer's CPU-only regions run from "
                         "fast RAM when the machine has some (hal.s fast_boot; m2-design.md 15); default chip")
    ap.add_argument("--fast-regions", metavar="LIST", help="--profile fast: the regions that move to fast RAM, comma-separated out of "
                    + ", ".join(FAST_BITS) + f"; HAL always in (default {FAST_DEFAULT})")
    ap.add_argument("--fast-drop", metavar="LIST", help="--profile fast: image fields (hex addresses) left out of the "
                    "relocation, a negative control of the acceptance test")
    ap.add_argument("--fast-cache", type=int, default=None, choices=(0, 1, 2),
                    help="--profile fast: caches over the fast block on a 68040/68060 (hal.s fast_cwin, FAST_CACHE): "
                    "0 none (no fast window, no data cache), 1 instructions cached from it (ITT1), "
                    "2 also data (DTT1 copyback, data cache, 060 store buffer; the fast profile's default, item 35)")
    ap.add_argument("--fast-mmu", type=int, default=None, choices=(0, 1),
                    help="--profile fast: the image $000000-$07FFFF from a copy in fast RAM through the 68040/68060 MMU "
                    "(hal.s fast_mmu, FAST_MMU; the bootblock asks for FAST_ALLOC_MMU first): 1 the fast profile's default, 0 off")
    ap.add_argument("--bank", type=int, default=0, choices=(0, 1),
                    help="M6-5's product profile (src/hal/load.s, bank.s): no store in the payload; unit A's bank filled from the "
                    "product disk set at boot; needs --profile fast, --store none, --fast-mmu 0, no scenario")
    ap.add_argument("--gate", type=int, default=0, choices=(0, 1),
                    help="--profile fast: the boot gate (M6-2, boot.s GATE): 68020+, AGA and FAST_ALLOC bytes of fast RAM, "
                    "else one alert and no read; 020 / 030 skip FAST_ALLOC_MMU (0, the default: the bootblock as before)")
    ap.add_argument("--work", help="work directory (default: OUT_DIR/OUT_STEM.work)")
    ap.add_argument("--modules", help="module selection, e.g. all=stub,pf=src/hal/pf.s (default all=real)")
    ap.add_argument("--hal", default="work", help="HAL source: work (default), head, git:REV or a path")
    ap.add_argument("--boot", default="work", help="bootblock source: work (default), head, git:REV or a path")
    ap.add_argument("--shim", default="auto", choices=("auto", "on", "off"),
                    help="include src/hal/stub/m1shim.s (auto: if the HAL does not call r_init)")
    ap.add_argument("--define", action="append", default=[], help="assembler symbol NAME=VALUE (vasm -D)")
    ap.add_argument("--blob", action="append", default=[], help="PATH@ADDR[:bytes]: unpack a file at boot")
    ap.add_argument("--snd-blob", action="append", default=[], help="b3e: PATH@ADDR, a sound set piece in a "
                    "vacated chip range (playable fast build); with --content s1 also S3's free tail (both "
                    "profiles; the chip build's only piece) (s3i2b); snd.s snd_load unpacks them in this order")
    ap.add_argument("--include", action="append", default=[], help="extra payload source (after the modules)")
    ap.add_argument("--image-data", action="append", default=[],
                    help="PATH@ADDR: write a file into the program image's $FF fill before packing")
    ap.add_argument("--patches", help="patch table (default: tools/build/m2_patches.tsv, else m1_patches.tsv)")
    ap.add_argument("--scenario", help="scripted-input scenario JSON (tools/scenarios/)")
    ap.add_argument("--dips", default="default", choices=sorted(m1_scenario.DIPS),
                    help="playable build: default coinage (M4 S5, D1: attract, then N credits at a press)")
    ap.add_argument("--credits", type=int, default=3, help="M4 S5 (10.1, 19 Q2): the credits N, 1-6, the HAL "
                    "writes as the game leaves attract (playable build; src/hal/hal.s SET_CRED)")
    ap.add_argument("--scheme", default="1", help="M4 D10: the button scheme default, 1, 2 or 3, or P1,P2 "
                    "(playable build; the settings block, src/hal/hal.s SET_SCHEME)")
    ap.add_argument("--port1", default="joystick", choices=("auto", "joystick"), help="M4 D10: port 1 (player 2) "
                    "counts only while player 2 is in (auto) or always (joystick, default since S9)")
    ap.add_argument("--debug-halt", action="store_true")
    ap.add_argument("--force-vbl", type=int, default=2, choices=range(0, 4),
                    help="vblank bodies run back to back when the game first unmasks (default 2)")
    ap.add_argument("--boot-line", type=int, default=61,
                    help="jump to the reset entry at this beam line, -1 = at once (default 61)")
    ap.add_argument("--pace", help="MAME reference ticks.csv: lockstep pacing (test builds only)")
    ap.add_argument("--cal-ticks", type=int, default=16,
                    help="empty ticks measured at boot to calibrate the measurement floor (0 = off)")
    ap.add_argument("--pace-max", type=int, default=20000, help="pace at most this many ticks")
    ap.add_argument("--irqpts", help="irqpts.csv (m1run.py irqpts): exact interrupt-point replay")
    ap.add_argument("--start-state", metavar="STATE.json", help="test builds: start the game from a MAME state at the IRQ "
                    "entry of a frame-wait vbl (its dump files as blobs into the game pages; hal.s SCEN_START), not from the reset")
    ap.add_argument("--end-vbl", type=int, help="with --start-state: the input and interrupt tables stop at this vbl "
                    "(a window's store leaves room for its own tables only; end the run there)")
    ap.add_argument("--shrink-level", type=int, default=1, choices=range(1, 10))
    ap.add_argument("--store", default="auto",
                    help="tile store: auto (default: m2 when the gfx module is not the stub, else none), a content "
                         "set (" + ", ".join(stores.CONTENT_SETS) + "), 'scenario' (the scenario's own tile use), a "
                         "store directory, or 'none'")
    ap.add_argument("--tables", default="auto", choices=("auto", "hal", "s2"),
                    help="the scripted-input table and the replay tables (pace/irq) in the HAL region or in S2 "
                         "after the store (auto: S2 only when the HAL region is too small for them)")
    ap.add_argument("--no-fill-gap", dest="fill_gap", action="store_false",
                    help="do not place packed blobs between the resident part and S2")
    ap.add_argument("--verify", nargs="?", const="all", choices=("all", "scenario"),
                    help="check every scenario's tile use (or only --scenario's) against this build's store")
    ap.add_argument("--capture", action="store_true", help="with --verify: capture scenarios that have no MAME "
                                                            "capture yet (headless MAME)")
    ap.add_argument("--all", metavar="DIR", help="build the M2 ADF set into DIR (playable + exact and timing per "
                                                 "scenario with an irqpts.csv), in parallel")
    ap.add_argument("--irqpts-dir", action="append", default=[], metavar="DIR",
                    help="with --all: also look for DIR/<scenario>/irqpts.csv (searched before build/m1/irqpts)")
    ap.add_argument("--jobs", type=int, default=6, help="parallel jobs (--all builds, store compression)")
    ap.add_argument("--content", default=None, choices=("m2p", "s1"),
                    help="the playable build's content: m2p or s1, the stage-1 build (set s1, CONTENT_S1=1); default: s1 on the chip profile (THE stock build until M6), m2p on the fast profile")
    a = ap.parse_args(argv)
    if any(x.partition("=")[0] in FAST_RELOC_DIAG for x in a.define):
        global FAST_RELOC_WORDS               # fx1 (measuring builds only): their absolute references' fields
        FAST_RELOC_WORDS += 8
    if any(x.partition("=")[0] == "R3C_FAST" for x in list(a.define) + os.environ.get("M2_DEFINES", "").split()):
        FAST_RELOC_WORDS += 96                # lv2: R3c's state head in fast RAM: its fields relocated (~64); M2_DEFINES too (m2accept)
    if a.content is None:                    # M5 Q5: the stage-1 build is THE stock build until M6
        a.content = "s1" if a.profile != "fast" and not a.scenario and not a.all else "m2p"
    if a.content == "s1":                    # M5 Q5: the playable build only; scenario/timing/bench builds keep m2
        if a.scenario or a.all:
            ap.error("--content s1: the playable build only (no --scenario, no --all)")
        a.define.append("CONTENT_S1=1")
    if a.fast_cache is None:                 # item 35: the fast profile caches its block (2) unless told otherwise
        a.fast_cache = 2 if a.profile == "fast" else 0
    if a.fast_cache:
        if a.profile != "fast":
            ap.error("--fast-cache needs --profile fast")
        a.define.append(f"FAST_CACHE={a.fast_cache}")
    if a.fast_mmu is None:                   # item 4 step 3: the fast profile runs its image through the MMU unless told otherwise
        a.fast_mmu = 1 if a.profile == "fast" else 0
    if a.fast_mmu:
        if a.profile != "fast":
            ap.error("--fast-mmu needs --profile fast")
        a.define += ["FAST_MMU=1", f"FAST_ALLOC_MMU={FAST_ALLOC_MMU}"]
    if a.bank:                               # M6-5: the product profile (docs/m6-design.md 1.21)
        if a.profile != "fast" or a.store != "none" or a.fast_mmu or getattr(a, "scenario", None):
            ap.error("--bank 1 needs --profile fast, --store none, --fast-mmu 0 and no scenario")
        global FAST_ALLOC
        FAST_ALLOC = FAST_BLOCK + BANK_FAST + PF_TEC_BYTES + 0x1000     # deferred 255: + pf.s's TE cache
        a.define.append(f"PF_TEC={PF_TEC}")
        sys.path.insert(0, str(ROOT / "tools/amiga"))
        import tltest
        a.define += ["BANK=1", "BK_OVERLAP=1", "TL_YIELD=1", f"BANK_FAST={BANK_FAST}", f"BK_SET={0x4D363431}"] + \
            [f"BK_U_{u}={tltest.file_id(f'U_{u}.DIR')}" for u in ("A", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "E")]
        if not any(d.split("=")[0] in ("KEEP_UNITS", "KEEP_UNITSOFF") for d in list(a.define) + os.environ.get("M2_DEFINES", "").split()):
            a.define.append("KEEP_UNITS")     # decision 91 (deferred 260): the kept stages, on in the product profile; --define KEEP_UNITSOFF: off
        dn = {d.split("=")[0] for d in list(a.define) + os.environ.get("M2_DEFINES", "").split()}
        if not dn & {"PF_XFG", "PF_XFGOFF", "PF_XOFF"}:
            a.define.append("PF_XFG")         # decision 93 (deferred 271): the playfield on the FG's grid for X, on in the product profile; --define PF_XFGOFF: off
            if not dn & {"PF_XSUB", "PF_XSUBOFF"}:
                a.define.append("PF_XSUB=4")  # decision 94: the sea's step 4 px (stage 4's deck); --define PF_XSUBOFF: 16 px
        if not dn & {"PF_RING", "PF_RINGOFF"}:
            a.define.append("PF_RING")        # session 33 (deferred 255): the lift ring, on in the product profile; --define PF_RINGOFF: off
        import bankfill                       # session 30 (deferred 239): the sound area, the units' sound files
        if BANK_FAST != 0x7A800 + bankfill.SND_TOP + 0xC00:
            ap.error("m2.py BANK_FAST: load.s BA_END ($7A800 + bankfill.SND_TOP + $C00)")
        a.define += [f"SND_SET={bankfill.snd_pieces()[0][0]}", f"SND_TOP={bankfill.SND_TOP}"] + \
            [f"SN_U_{u}={tltest.file_id(f'SND_{u}.DAT')}" for u in ("A", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "E")]
        bl = OUT / "bank_blank.bin"               # the game-wide blank flags: resident (MAP_BLANK, a blob)
        OUT.mkdir(parents=True, exist_ok=True)    # deferred 291: a fresh tree has no build/m2 yet
        bl.write_bytes(stores.blank_bits(stores.rom_tiles(a.roms)["spr"]))
        a.blob.append(f"{bl}@{[r for r in list(m2map.REGIONS) + list(m2map.SUBREGIONS) if r.name == 'BLANK'][0].start:#x}")
    a.out = a.out or str(OUT / ("mugsmash-m2-fast.adf" if a.profile == "fast" else "mugsmash-m2.adf"))
    if a.all:
        try:
            return build_all(a)
        except (BuildError, m1.BuildError, roms.RomError, m1_scenario.ScenarioError, ValueError) as e:
            # T7: bad ROMs gave a raw traceback here (the store warm-up reads them first)
            print(f"m2.py: {e}", file=sys.stderr)
            return 1
    if a.irqpts:
        if a.pace:
            ap.error("--irqpts and --pace exclude each other")
        a.force_vbl, a.boot_line = 0, -1
    try:
        rep = build(a)
    except (BuildError, m1.BuildError, roms.RomError, m1_scenario.ScenarioError, ValueError) as e:
        print(f"m2.py: {e}", file=sys.stderr)
        return 1
    print(json.dumps({k: rep[k] for k in ("adf", "payload_bytes", "payload_range", "hal_resident_end",
                                          "resident_bytes_free", "scenario", "shim", "build_s")}
                     | {"modules": {m: v["kind"] for m, v in rep["modules"].items()},
                        "store": (rep["store"] or {}).get("set"),
                        "tables": (rep["replay_tables"] or {}).get("at"),
                        "store_verify": (rep.get("store_verify") or {}).get("status")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
