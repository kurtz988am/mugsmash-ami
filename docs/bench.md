# M2 benchmark disk for real hardware (A1200, AGA, Kickstart 2.0 or later)

The M2 game runs on the emulated A1200 at 9.4 renders per second in 1-player stage 1 and 5.1 in
2-player stage 1 ([m2.md](m2.md) 4.1). The real 68EC020 is 13-31 % slower alone than PUAE's but
suffers less from the blitter ([hwtest.md](hwtest.md)), so the emulator alone could not give the
real figures. This disk measures them on the author's machines, the same way the emulator measures
them, and writes the results to a file that AmigaOS can read, copy and delete.

**Measured (section 9.1, build 340715):** the stock A1200 reaches 7.3 renders per second in 1-player stage 1 and
3.9 in 2-player stage 1, about 0.8x the emulated figures; with the TF1260 and everything in chip
RAM, 1.9 and 0.7.

All Amiga figures here are EMULATED (PUAE, cycle-exact A1200) unless they say otherwise. The fast profile's
emulated runs (models a1200_030, a1200_040, a1200_060) are NOT cycle-exact: PUAE's 68030-68060 timing is
approximate (`tools/amiga/emu.py`).

---------------------------------------------------------------------------------------------------

## 0. The disks to use

Two disks of one build (282859, 2026-11-23), one per machine, and below them the four disks of build
965734 (commit 475f2e5: the cache variants and the register report). All are built from your ROMs:
**personal, never distribute them**. All but the chip disk of build 965734 ran on the author's machines on
2026-11-23 (section 9.3).

| | Chip disk | Fast disk |
|---|---|---|
| File (gitignored, 901,120 bytes) | `build/bench/i1/mugbench.adf` | `build/bench/i1/mugbench_fast.adf` |
| Build | `tools/.venv/bin/python tools/build/bench.py build` | the same with `--profile fast` |
| Report | `build/bench/i1/mugbench.json` | `build/bench/i1/mugbench_fast.json` |
| SHA-1 | `b991827045f4e2de1a484b83a953c64d45f580ad` | `4bcc3bcccd733791ad9919a0ea013797fb88e171` |
| Machine | the stock A1200 | the A1200 with the TF1260 (68060 and fast RAM) |
| Emulated baseline (section 8) | `build/bench/i1/verify2/chip_full/RESULT01.TXT` | `build/bench/i1/verify2/fast_full/RESULT01.TXT` |

- **Build id:** printed in the report's first line; a hash of `src/bench/*.s`, `src/hal/*.s`,
  `src/hal/*.i`, `src/boot/boot.s` and `src/hwtest/text.s`, so both disks have the same one.
  `bench.py build` makes the same ROM checks as `m2.py`.
- **The fast disk** is the fast-RAM profile (`m2.py --profile fast`, [perf4.md](perf4.md) sections
  7-9): on a machine with fast RAM its bootblock gets a block of fast RAM from exec and the
  program runs from it; without fast RAM it runs in chip RAM, in place, and measures what the chip
  disk does (section 8). It says so in its `README.TXT` (three more lines) and in the first line of
  its results file: "fast RAM profile", or "fast RAM profile, in chip RAM (no fast block)" when it
  ran in place; the header of the data part also gets `fbase=` (where the program ran, 0 in
  place). The chip disk's texts are as before. Since disk C5, row 2 of the screen names the profile
  (item 37 of [deferred.md](deferred.md)): "chip RAM profile" was read on the real stock A1200 on
  2026-11-25 (section 9.11); the fast disk's row has not been seen on hardware yet.
- `bench.py compare` checks only the build id, which both disks share: pass the baseline of the
  results file's own disk with `--emu` (the default is still `build/bench/emu/RESULT01.TXT`, build
  340715; section 5).
- **Default output of `bench.py build`:** `build/bench/mugbench.adf` since 2026-11-25 (deferred.md, item 37;
  `--profile fast`: `build/bench/mugbench_fast.adf`, or `mugbench_fast_cN[m].adf` with a `--fast-cache` or
  `--fast-mmu` other than the fast default), no longer `build/bench/i1/`. The two disks of the table above
  are build 282859's and stay in `build/bench/i1/`; the current tree gives another build id.
**Build 965734 (2026-11-23, commit 475f2e5)**, in `build/bench/i2/` (gitignored, 901,120 bytes each, a report
`.json` beside each disk): the same benchmark with the fast profile's cache variants (`FAST_CACHE`,
[hal.md](hal.md) 10.5, [perf4.md](perf4.md) section 10) and the register report (1.2). Built with `bench.py
build`, `--profile fast --fast-cache N` for the fast disks, and `--out` (the default output was
`build/bench/i1/` then; it is `build/bench/` since 2026-11-25).

| File | Profile | SHA-1 | Emulated baseline | Real hardware |
|---|---|---|---|---|
| `build/bench/i2/mugbench.adf` | chip | `c2c2da3efc058a3ec3df5a2bb312ed2e30d3d8d8` | see `build/bench/i2/verify/summary.md` | not run |
| `build/bench/i2/mugbench_fast_c0.adf` | fast, `FAST_CACHE` 0 (as the default build until item 35) | `50797d658db5865aae56e7882436611b41f50ebf` | `build/bench/i2/verify/c0_060/RESULT01.TXT` (060 model) | TF1260, 2026-11-23 |
| `build/bench/i2/mugbench_fast_c1.adf` | fast, `FAST_CACHE` 1 (instruction cache over the fast block) | `1f0a6952f7feed2ae28bf0f36cad05ab49650b68` | `build/bench/i2/verify/c1_060/RESULT01.TXT` (060 model) | TF1260, 2026-11-23 |
| `build/bench/i2/mugbench_fast_c2.adf` | fast, `FAST_CACHE` 2 (also the data cache, copyback, over the block) | `074c1c12ebe7400c13312e8141dc5aab9d3bebeb` | `build/bench/i2/verify/c2_060/RESULT01.TXT` (060 model) | TF1260, 2026-11-23 |

**Item 4 step 3 (2026-11-23; run on the TF1260, section 9.5).** `bench.py build --profile fast` now
defaults to `--fast-cache 2` (item 35) and `--fast-mmu 1` (the game's image through the 040/060 MMU,
[perf4.md](perf4.md) section 11): its default output was `build/bench/i1/mugbench_fast_c2m.adf` then and is
`build/bench/mugbench_fast.adf` since 2026-11-25 (`--fast-mmu 0`: `mugbench_fast_c2.adf`, as the c2 disk above;
`--fast-cache 0 --fast-mmu 0`: `mugbench_fast_c0.adf`, no longer `mugbench_fast.adf`). The disk
to use on the TF1260 now is **`build/bench/i3/E_fix.adf`** (build 455530, the working tree: the image through the
MMU, the branch cache off on the 060; SHA-1 `257cccd3806053d6b6f062711b9f57fa8a9a66f1`, report `E_fix.json`),
run there on 2026-11-23 (section 9.5). The other disks of `build/bench/i3/` were that session's experiments (9.5);
the first, `build/bench/i3/mugbench_fast_c2m.adf` (build 450729), stops starting renders in run 1.

Which to use:
- **TF1260 (68060 with fast RAM):** `build/bench/i3/E_fix.adf` for the fastest figures (item 4 step 3: +24 to
  +52 % renders per second over c2, section 9.5; cells may blink on this disk, 9.5: fixed in the tree since, disks F4
  and F5 of section 9.10); `mugbench_fast_c2.adf`
  without the MMU (+39 to +64 % renders per second over c0, section 9.3); `mugbench_fast_c0.adf` for the fast profile as `m2.py --profile fast` built it
  by default until item 35 (its renders equal those of 282859's fast disk within 0.6 %); `mugbench_fast_c1.adf` only to
  compare the instruction-cache window (no measurable change on 2026-11-23). The data cache of c2 has no
  emulated test (section 9.2): report any wrong picture.
- **Stock A1200:** `build/bench/i3/C5_chip.adf` (build 589798, the stock bundle's tree with records 1 and 2: run on
  2026-11-25, section 9.11), or `build/bench/i3/C6_chip.adf` (build 429321, the same plus record 3: run on
  2026-11-25, section 9.12). Before them: `build/bench/i3/C4_chip.adf` (build 39434, the tree with the blink fix: run
  on 2026-11-25, faster than 282859's in all four runs, section 9.10), or an earlier chip disk: 282859's
  (`build/bench/i1/mugbench.adf`, run on 2026-11-23) or 965734's
  (`build/bench/i2/mugbench.adf`, with the register report; not yet run on hardware). The fast disks run in
  place there (no fast RAM), and `FAST_CACHE` has no effect on a 68020 or 68030.
- The fast disks' emulated baselines are PUAE's 68060, which is not cycle-exact: `bench.py compare` against
  them gives real / emulated ratios that mean nothing. Compare the real runs with each other.

- **Superseded:** `build/bench/mugbench.adf`, build 340715 (SHA-1
  `d8cea73ad96bc60196149d58a44ed741c0f5c5c2`), the disk run on the author's machines on 2026-11-21
  (section 9.1), with its baseline in `build/bench/emu/`. This path is `bench.py build`'s default output
  again since 2026-11-25 (item 37): the next bare `bench.py build` overwrites the old disk, and it may
  (the author, 2026-11-25; the file still had the SHA-1 above then). For new runs use the disks above, not
  it, nor an image of an
  earlier build (610500, 742792: they lack the fixes and the hardening of section 7.2, "Builds").

Each disk is a normal Fast File System floppy (DOS\1) named `MUGBENCH`:

| File | Content |
|---|---|
| `MUGBENCH.BIN` | the program (the M2 payload: 669,052 bytes on the chip disk, 670,892 on the fast one), **protected against deletion** (its `d` flag is cleared) |
| `README.TXT` | a short note on what the disk does |
| `RESULTnn.TXT` | written by the benchmark, one per session (none on a new disk) |

Every block in use belongs to a file, and the bitmap matches exactly (`tools/amiga/ffs.py check`).
The bootblock reads the program's data blocks directly (blocks 2-879 and 882 on, around the root
and bitmap blocks), so the program must stay where it is: do not delete `MUGBENCH.BIN`, and do not
copy the disk file by file (copy the whole disk, or write the ADF again).

---------------------------------------------------------------------------------------------------

## 1. What the disk does

Boot it from DF0 like a game disk; no Workbench is needed, and it touches no hard disk.

1. It loads (about 30 s at floppy speed) and unpacks the game (about 31 s).
2. It runs the M2 game in timing mode four times, one after another, without rebooting:

   | Run | Scenario | Scheduler | Window (vblank bodies) | Emulated time |
   |---|---|---|---|---|
   | 1 | `m1_stage1`: 1 player, stage 1 | sequential | 760-4,360 | 1.5 min |
   | 2 | `m1_stage1` | overlap | 760-4,360 | 1.5 min |
   | 3 | `duo1_stage1`: 2 players, stage 1 | sequential | 4,400-12,900 | 4.3 min |
   | 4 | `duo1_stage1` | overlap | 4,400-12,900 | 4.3 min |

   Timing mode = the M2 timing replay builds: scripted inputs, and the arcade's own interrupt
   points replayed, so the game does exactly the same work on every machine and the logic ticks
   of two machines can be compared one by one. The windows are those of [m2.md](m2.md) 4.1. The
   screen shows the game in the M2 debug palette.
3. After each run the screen turns dark blue and shows a table of all runs so far, and the
   results are written to `RESULTnn.TXT` on the disk (a few seconds; the drive light is on). A
   later run that hangs therefore keeps the earlier results.
4. After run 4 the final table stays on screen: "All runs done. You can switch off now."

**In all about 13 minutes** (emulated A1200). On a real machine allow 30 minutes before
calling it a hang.

Between runs the game is restarted in place (section 6.1): fresh HAL, renderer and game state,
the game's reset entry, the program image only checked, not reloaded. A software reboot is not used
(unreliable on 68060 boards once the OS is gone).

### 1.1 What it measures, per run

Aggregated on the machine, in the windows above (the definitions are `tools/build/m2run.py`'s
`rate` and `budget`, so the emulator harness and the disk agree; section 8.1):

- **display rate**: renders per second (display changes per frame x 50), and p50 / p5 of the
  per-render rate (from the frames between display changes);
- **latency**: snapshot to screen, frames (p50, mean);
- **front-end CPU per render**: the planning's CPU time, CCK (mean, p50, p95, max);
- **blitter phase per render** (mean, max) and per frame (mean), **chain blocks per render**;
- **CPU per frame**: VERTB handler + logic ticks, % of a frame (p50, mean);
- **logic busy per tick**: mean, p50, p95, max, the number of ticks, and the **total**, so the
  speed against the emulator (and S) can be derived offline (section 5);
- **counters over the window**: arcade overruns, Amiga-only overruns, ticks the renderer delayed,
  deadline hits (overlap), late swaps, `RT_DECMISS`, blit-queue errors, unexpected interrupts. The
  screen's "late swaps" (parser key `late_swaps`) is the counter `RT_LATESEEN`: a late swap whose done id
  was read a frame early, never a false count (the rule of b03dff0, item 62). By design it misses a late
  swap first read in the frame of its COP1LC move: INFERRED, not measured (`build/perf/i4s3/m62r_note.md`),
  about 1 render in 3,500-7,000, 0.2-0.4 per benchmark run, each one frame of latency for one render, no
  fault ([hal.md](hal.md), point "Late swap");
- **per run**: the replay's breakpoints and misses and whether it lost sync, crash record (vector,
  PC, SR, address, vbl) if the game crashed, frames from the start to the window, and whether
  the program image changed;
- **the machine**: CPU, FPU, MMU, 68060 PCR, AttnFlags, exec and Kickstart versions, Agnus/Alice
  and Denise/Lisa ids, chip and fast RAM, exec's memory list.

Percentiles come from fixed-bin histograms (CCK bins of 4,096 for the front end and the blitter,
2,048 for ticks, 1 frame for periods and latency, 1 % for CPU, 2 blocks), which the file carries
in full.

### 1.2 The results file

`RESULTnn.TXT`, nn = one more than the highest `RESULTnn.TXT` on the disk (01 if none). It is
created at the first save of a session and rewritten after each later run of the same session.
Plain text (about 13,300 bytes after four runs):

- a readable part: machine lines, then 9-10 lines per run;
- a machine-readable part from `#MUGBENCH-DATA` to `#END n=... sum=...`: every counter of every
  run as `key=value`, and every histogram (`H<run> <name> w=<bin width> at=<first bin> c=<counts>`).
  `bench.py parse` checks the byte count and sum, so a damaged file is detected.

Since build 965734 (commit 475f2e5) the file also reports the CPU's cache and MMU registers (the register
report: `bench_cpuregs` in `src/bench/bench.s`, called by the HAL after `cpu_setup`; BENCH builds only):
- the first line of a fast disk's file says "fast RAM profile, fast cache N" (N = `FAST_CACHE`, 0-2; and
  `fcache` in the data part's `M` line);
- on a 68040 or 68060: "SYS mmu rom ..." (the registers as found at boot) and "SYS mmu hal ... fast cache N"
  (CACR, ITT1, DTT1 and PCR after `cpu_setup`; in `FAST_MMU` builds `bench_mmuregs` reads the CACR again after
  `fast_mmu`, so the line shows the running value: item 40, 2026-11-26);
- on a 68020 or 68030: "SYS cache boot cacr / hal cacr" (CACR only); a 68000 or 68010 gets no line.
- since item 4 step 3 (`--fast-mmu 1`, the fast default; [perf4.md](perf4.md) section 11), on a 68040 or 68060
  after `SYS mmu`: "SYS fmmu fimg X tc X urp X srp X" (`bench_mmuregs`, after `fast_mmu`): `fimg` = `ST_FIMG`,
  the copy of the image that the MMU maps (0: the image ran in chip RAM), then TC, URP and SRP, read only when
  `fimg` is not 0. On PUAE's 060: `SYS fmmu fimg $4003C000 tc $0000C000 urp $40038000 srp $40038000`, with
  `SYS mmu hal cacr $A0808000 itt1 $4000C000 dtt1 $4000C020` (`build/perf/i4s3/b/bench3/emu060`).
  On the TF1260, disk F6 (`rec/hw/2026-11-25f`; items 39 and 40 in): `SYS mmu hal cacr $A0808000`, EBC on.

The values of 2026-11-23 are in section 9.3.

---------------------------------------------------------------------------------------------------

## 2. Writing the disk

- **Floppy:** write `build/bench/i1/mugbench.adf` (stock A1200) or `build/bench/i1/mugbench_fast.adf`
  (TF1260) to a DD disk with an ADF-capable writer (for
  example a Greaseweazle: `gw write --format amiga.amigados mugbench.adf`).
- **Gotek (FlashFloppy):** copy the ADF to the USB stick. The benchmark writes its results into
  the ADF on the stick.
- Leave the disk **write-enabled** (the tab closed). Write protection is not needed and not
  recommended: with a protected disk the benchmark runs but cannot save (section 4.2).

---------------------------------------------------------------------------------------------------

## 3. Running it

- **Stock A1200 (2 MB chip RAM):** power on with the disk in DF0. With a hard disk installed, the
  floppy boots first as usual.
- **A1200 + TF1260 (LC060, 128 MB fast RAM):** the same. No 68060.library is needed: the payload's
  `cpu.s` sets the caches itself (instruction and branch caches on, no data cache for chip RAM,
  superscalar dispatch), as the M2 disk does. The program runs from chip RAM, so the chip bus still
  limits it. Run it once with the TF1260 enabled; if it hangs, note the screen and run it with the
  board disabled.
- **Not for:** the A500 or other OCS/ECS machines (M2 needs AGA), Kickstart 1.x (it cannot read
  a Fast File System disk without extra software).

One boot gives one `RESULTnn.TXT`; the stock A1200 and the TF1260 runs can share the disk
(`RESULT01.TXT`, `RESULT02.TXT`, ...). Note which file is which machine.

---------------------------------------------------------------------------------------------------

## 4. Getting the results off with AmigaOS

### 4.1 Normal case

Boot Workbench (from the hard disk) and insert the benchmark disk: it appears as `MUGBENCH`. In
a Shell:

```
dir DF0:
copy DF0:RESULT01.TXT SYS:RESULT01-stock.TXT
```

then move the file to the Mac (CF card, network). You may delete result files at any time
(`delete DF0:RESULT01.TXT`); the next session takes the next free number (01 again if none is
left). Your own files on the disk are never touched. Do not delete `MUGBENCH.BIN` (AmigaOS
refuses it unless you change its protection) and do not run a disk optimiser on the disk.

### 4.2 When the screen says "NOT SAVED"

The benchmark writes nothing and says why on its screen; the results are then on the screen only:
photograph it. The reasons:

| Message | What to do |
|---|---|
| the disk is write-protected | close the tab and boot again |
| the disk is full | delete result files (or your own) in AmigaOS |
| the disk is not validated (insert it once in AmigaOS) | insert the disk in AmigaOS and let it validate, then boot again |
| RESULT99.TXT exists | delete some result files |
| no disk in DF0 / the drive did not find track 0 / did not answer | check the drive. "No disk" is also the answer when the disk leaves the drive during a save: nothing more is written, even to a disk put back at once; let AmigaOS validate the disk, then boot again |
| a track could not be read (track n) / a track write failed its read-back check (track n) | see section 9: please report it |
| this is not the benchmark disk / the root directory looks damaged / the bitmap block is damaged | the disk was changed, renamed or damaged (only a `DOS\1` disk named `MUGBENCH` is written to): write the ADF again |

### 4.3 If AmigaOS cannot read the disk

Read the whole disk into an ADF (Greaseweazle `gw read --format amiga.amigados run.adf`, or on
the Gotek just copy the ADF) and on the Mac:

```
tools/.venv/bin/python tools/amiga/ffs.py check run.adf        # what is wrong
tools/.venv/bin/python tools/amiga/ffs.py list run.adf
tools/.venv/bin/python tools/amiga/ffs.py cat run.adf RESULT01.TXT -o RESULT01.TXT
```

---------------------------------------------------------------------------------------------------

## 5. Comparing with the emulated baseline

```sh
PY=tools/.venv/bin/python
$PY tools/build/bench.py parse RESULT01-stock.TXT                   # checksum, derived figures
$PY tools/build/bench.py compare RESULT01-stock.TXT --emu build/bench/i1/verify2/chip_full/RESULT01.TXT  # chip disk's baseline (default: build/bench/emu/, build 340715)
$PY tools/build/bench.py compare RESULT01-stock.TXT --emu build/bench/i1/verify2/chip_full/RESULT01.TXT --json cmp.json
```

`compare` prints per run the real and the emulated value and their ratio: renders per second
(mean, p50, p5), latency, front end, blitter, blocks, CPU per frame, logic per tick, Amiga-only
overruns, deadline hits, `RT_DECMISS`. Both files must come from the same build (it warns
otherwise). For the logic it also prints, when both runs used the same ticks (same first/last
tick index and count, which the replay guarantees unless it lost sync), the **logic speed real /
emulated** = emulated busy total / real busy total over those ticks, and **S (est.)** = that
times the emulated gameplay S median of [m2.md](m2.md) (1.054 for `m1_stage1`, 1.077 for
`duo1_stage1`). The per-tick busy times include the replay's breakpoint handling in both
machines (the "perturbed" ticks are counted in `ntpert` / `tsump`), so S (est.) is an estimate.

---------------------------------------------------------------------------------------------------

## 6. How it works

### 6.1 The program and the restart in place

`tools/build/bench.py build` builds one payload with `tools/build/m2.py` (the real renderer, the
m2 tile store, as the playable ADF) plus:

- `--include src/bench/bench.s`: the benchmark (with `src/bench/mfm.s`, `src/bench/ffs.s` and the
  hardware test's `src/hwtest/text.s`); HAL region left free in build 282859: 10,656 bytes (chip),
  8,648 (fast); 13,892 in build 340715;
- `--define BENCH=1`: hooks in `src/hal/hal.s` (all under `ifd BENCH`): `bench_preboot` first in
  `hal_boot`, the label `hal_restart` after the unpacking, `bench_go` before the game mode, the
  run's interrupt-point table instead of the built-in one, and `bench_crash` instead of the red
  crash screen;
- `--define R_OVERLAP=1`: the overlap code is assembled; `bench_go` sets the scheduler mode of each
  run in `RV_MODE` (sequential runs never start the overlap's deadline timer);
- `--define NAME=VALUE` (`bench.py build --define`, since 2026-12-01; may be repeated; deferred.md, item 96):
  each symbol is passed on to `m2.py` after the bench's own defines and listed in the disk's report `.json` as
  `"defines"`; unless `--build-id` is given, the symbols are mixed into the build id, so such a disk has an id
  of its own. Without the option the `m2.py` arguments, the build id and the report are as before. Used for
  `M3_DEBUGPAL=0` (the game's colours instead of the debug palette: [m3-design.md](m3-design.md); section
  9.13) and for two switches of `bench.s`, both off by default. With both off the disks are the earlier ones
  byte for byte (MEASURED, `cmp`, with a fixed `--build-id`: chip and fast at = 1 with 732588, fast at = 0 with
  972253); the DEFAULT build id moved from 732588 to 703690, because it is a hash of the sources and `bench.s`'s
  text changed, so the earlier disks' bytes need the fixed id. The two switches:
  - `BN_NOIK=1`: record 3 (section 9.12) is not assembled (`BN_IK` in `bench.s`: not `FASTPROF` and not
    `BN_NOIK`). It is for a chip disk whose resident part has no room for it: `M3_DEBUGPAL` = 0 adds 2,304
    bytes, 1,096 more than the 1,208 the = 1 chip disk has free (MEASURED). Record 3 is the part to drop: it
    is the only large part outside the timed path with a switch already in place (the fast disk never had it,
    and `bench.py parse` reads a file without `IK`), and it takes 6,120 bytes for about 2 KB of code (its 23
    loops start at multiples of 256). Such a disk's file lacks the `IK` line, and parse's output `ikinds`, and
    nothing else. The kinds' times belong to the machine, not to the build: the = 1 disk gives them there;
  - `BN_DATA2=1`: the data lines of runs 3 and 4 go to a second report buffer (`BS_RPTC`; 76 bytes more), and
    `#END` counts and sums both. It works around `rpt_c`'s silent cut at 12,271 characters (deferred.md, item
    76; section 9.12): the chip disk's data part is 12,092 characters at `M3_DEBUGPAL` = 1 and 12,969 at = 0
    (longer histogram lines), so with `BN_NOIK` alone the = 0 file had no `#END` and `bench.py parse` refused
    it (MEASURED, PUAE a1200). `src/hwtest/text.s` is not changed;
- `--profile fast` (the fast disk only): `m2.py --profile fast`, so the resident part (with
  `bench.s`) and the data of [perf4.md](perf4.md) sections 7 and 8 run from the fast block when
  there is one (section 6.2). `fast_reloc` relocates the addresses in `bench.s` like the HAL's; its
  table gets 576 words (`BENCH_RELOC_WORDS`, bench.py:62: 461 needed on 2026-11-23, 520 since M3
  S1, when 512 failed with "needs 1040 bytes, 1024 reserved", m2.py:665-666; 576 since M3 S2,
  build/perf/i4s3/m3s2x_note.md B; `m2.py` keeps 320 for its own builds);
- a dummy one-run scenario and an empty interrupt-point table; the real tables of both scenarios
  (scripted inputs as 12-byte runs, interrupt points) lie in the program image's $FF fill
  (`--image-data`: `m1_stage1` at $04AB00, `duo1_stage1` at $057700; the fill is never read,
  [analysis/code-map.md](analysis/code-map.md)), and the run records at $07BDA0 (4 x 2,760
  bytes, also fill). `bench.py` builds with `--tables hal`, so the dummy scenario's table stays
  in the HAL region: the placement of a scenario's scripted-input table in S2 (2026-11-22,
  [perf2.md](perf2.md) 7.4) does not apply to the disk's builds, which are as before.

Per run: `bench_go` selects the tables, the mode and the sampler (level 3 = `bench_vertb`, which
samples, then jumps to the HAL's handler; its own time inside a running tick is added to the
tick's interrupt time, so tick busy times stay the HAL's). At the first VERTB past the window it
closes the window's counters and lets the game run 30 more vblank bodies (at most 150 frames), so
the window's renders complete, then stops: copper off, the blit in progress completed, all DMA and
interrupts off, CIA timers stopped, the replay's breakpoint removed from the image. After the
save, `bn_restart` rebuilds the state `hal_boot` leaves after the unpacking (status block, level 3
vector, the arcade pages the game only writes, every HAL variable at its load-time value,
interrupts) and enters `hal_restart`: `r_init`, the boot calibration, `bench_go`, the game's reset
entry. The game clears its own work RAM. The renderer regions are re-initialised by `r_init`
(after the first boot they held packed data, so nothing relies on their contents); the benchmark
uses them as scratch between runs (screen, track buffers, the file text).

**The restart in the fast profile** (all under `ifd FASTPROF` in `bench.s`; the chip disk's code
is unchanged). The relocation and the copy into the fast block run once, before `hal_restart`;
every later run restarts from the copy. The additions:

- `bn_restart` keeps `ST_FBASE` (status block +$14) across its clear of the status block. It
  cleared it with the block, so after run 1 the readers of `ST_FBASE` (`bench.py emu`'s `fbase`
  among them) saw "in place".
- `bn_restart` clears `R_VARS` (`MAP_R_VARS`, relocated like every resident field). `r_init`
  clears only `MAP_RSTATE`, which stays in chip RAM, and relies on that for the renderer's
  scheduler variables; in the fast profile `R_VARS` lies in the fast block (+$15200), so a
  restart kept run 1's last scheduler state (`RV_STATE` = `RS_RUN`, with a pending render whose
  done id never came, so no snapshot was taken again): runs 2-4 rendered nothing on a machine
  with fast RAM. The first run of the verification found it (section 7.1). In place (`ST_FBASE`
  0) `R_VARS` lies inside `MAP_RSTATE`, which `r_init` clears anyway.
- `bn_mirror` copies `bn_state`..`bn_run` (40 bytes) to their chip addresses at each phase change
  and after each save, because `bench.py emu` reads chip RAM only; never during a measured run.
- the bounds of `bn_okptr` (its pointer check) are taken at boot.

**Restart check (emulated):** a test build ran `m1_stage1` sequential (vbl 760-1,000) twice and
then in overlap mode (`build/bench/t/rst1/`). The second run reproduced the first exactly: 55
renders, front-end sum 7,907,348 CCK, blitter sum 5,885,722 CCK, tick total 2,623,869 CCK over the
same 241 ticks; the replay never lost sync, the image checksum stayed the same, and all three runs
agreed with the m2run harness (renders per second within 0.02 %, the rest identical). The program image is checked before every run (the report
says "image unchanged").

### 6.2 The bootblock

`src/boot/boot.s` assembled with `-DSPLIT_READ` (the default build is byte-identical to the M2
bootblock): magic `DOS\1`, and two reads with trackdisk.device while the OS still runs, blocks
2-879 and 882 on, to consecutive memory. The root block of a DD disk is 880 (the file system
computes it from the geometry), and the payload (1,299 blocks in build 340715) does not fit on either side of it,
so a single contiguous read was not possible.

The fast disk's bootblock is also assembled with `-DFAST_ALLOC` (`m2.FAST_ALLOC`, the one copy of
the size in `m2.py`): while the OS still runs it asks exec for the fast block
(`AllocMem(FAST_ALLOC, MEMF_FAST)`; [perf4.md](perf4.md) section 9, [hal.md](hal.md) 10.4), and
the HAL checks the result against exec's memory ranges or runs in place. `bench.py` checks the
bootblock's `MUGF` marker as `m2.py` does, and refuses a bootblock over 1,024 bytes. Bytes used
(build 282859): 486 of 1,024 on the chip disk, 512 on the fast one.

### 6.3 The disk writer (`src/bench/mfm.s`)

The OS is gone, so the benchmark drives DF0 itself (CIA-A/CIA-B port bits, Paula disk DMA), with
SR = $2700 and every wait measured in beam lines (64 us), the same on every CPU:

- select DF0 and latch the motor on, wait for DSKRDY (at most 500 ms) plus 20 ms;
- one step in (it releases the disk-change latch), then step out to track 0 (4 ms per step, at
  most 90), settle 15 ms; no disk (disk change still active) and write protection (DSKPROT) are
  checked there;
- disk change during a save: once a disk has been seen, a low disk-change line means that it has
  left the drive. The line is tested before every step pulse, before every track read (the
  read-back included) and before every track write, and the save then ends with "no disk in
  DF0". The drive raises the line again only on a step pulse with a disk in, and no pulse is
  sent while it is low, so a disk put in during a save is never read or written;
- seek: 3 ms per step, 18 ms after a change of direction, 15 ms settle; 1 ms after a head change;
  a seek that needs track 0 and does not find it ends the save ("the drive did not find track
  0");
- read: ADKCON $9500 (MFM, word sync, 2 us cells), DSKSYNC $4489, 7,040 words (a revolution and a
  sector), DSKBLK awaited at most 1 s; every sector whose header (format $FF, this track, sector
  < 11) and header and data checksums are right is decoded; up to 3 reads until all 11 are there,
  then "a track could not be read". Before the third read the head goes back to track 0 and
  seeks again, so a lost step recovers;
- write: the whole track, encoded as AmigaDOS writes it (1,632 bytes of $AAAA gap, the 11
  sectors with the label area zero, 32 pad bytes of MFM-encoded zeros; 13,632 bytes). ADKCON
  $9100 (MFM, 2 us, no word sync) below cylinder 40 and $B100 from cylinder 40 on (**140 ns
  precompensation**; on this disk every write is on cylinder 40 or higher, the blocks below the
  root belong to the program). DSKLEN stays on for 4 beam lines after DSKBLK (below), then 2
  ms; then the track is read back and compared with what was meant; 3 tries. A write never
  moves the head: `ffs.s` has just read the whole track from the same position, and the
  read-back does not go back to track 0.

**The end of a track write.** DSKBLK comes when Paula has fetched the last word, not when that
word is on the disk, and the hardware loses the last three bits it sends (Hardware Reference
Manual, disk controller). So sector 10 is followed by a 32-byte pad that may be cut, and DSKLEN
(the write gate) is cleared only 4 beam lines after DSKBLK is seen: 0.19 to 0.32 ms after
DSKBLK, 12 to 21 byte times, where four words still inside Paula would need 8. The margins, for
a revolution of 12,668 bytes (300 rpm, PAL's 1.97 us bit cells):

- the write starts anywhere and ends in its own gap: 964 bytes into it at nominal speed, which
  leaves 668 gap bytes in front of sector 0, less a tail of at most 21;
- sector 0 survives while the sectors, the pad, the tail and 32 gap bytes in front of sector 0
  (12,053 bytes) fit in a revolution: **a drive up to 5.1 % fast** (build 742792, with a 4-byte
  pad and no tail: 5.5 % by the same count);
- no older sector survives while the 13,632 bytes cover a revolution: **a drive up to 7.6 %
  slow** (unchanged: the gap was shortened by what the pad gained);
- the read needs a revolution and a sector in its 14,080 bytes: a drive more than about 2.5 %
  slow gives read errors, which are reported and damage nothing (unchanged).

Sources: the Amiga Hardware Reference Manual (disk controller and CIA chapters) for the
registers, the disk-change line, the lost bits and the ADKCON precompensation codes; for the
timing, AROS's open re-implementation of trackdisk.device
(`arch/m68k-amiga/devs/trackdisk`): step 3 ms, settle 15 ms, 18 ms for a direction change, 500
ms motor wait, 1 s DMA timeout for DD, 2 ms after a write, ADKCON $9500 / $9100, a 13,630-byte
track with a $AAAA gap. The precompensation (none below cylinder 40, 140 ns from there on) is
what Commodore's trackdisk.device is reported to use through the `tdu_Comp01Track` field of
`devices/trackdisk.h`; it was not checked against the ROM here, and AROS writes without any.

## 7. Tests (emulated, headless)

### 7.1 Build 282859, chip and fast disks (2026-11-23)

The deferred verification "Benchmark disk" of [STATUS.md](STATUS.md), by script:
`build/bench/i1/verify.sh` (resumable, at most four emulators at once, about 15 minutes wall),
outputs and `summary.md` in `build/bench/i1/verify2/`. All emulated (PUAE), and the script is the
implementer's own runner, so this is not an independent verification. The first run of the
script (`build/bench/i1/verify/`) came before the fix of section 6.1: on the fast disk with fast
RAM, runs 2-4 rendered nothing.

- Reproducible: two rebuilds of each disk are byte-identical to the disk under test.
- The chip disk's code is unchanged by the fast-profile work: with the build id forced to the
  earlier one, the chip disk is byte-identical to the chip disk built before the fix (and that
  one to a build from the committed `bench.s`).

| Session | Disk, model | Expected | Result: wall time; saves; track writes / retries; renders per run |
|---|---|---|---|
| `chip_full` | chip, a1200, `--log` | four runs saved, the harness agrees (section 8.1) | finished, 262 s; 4 saves; 18 / 0; 948, 1,038, 1,260, 1,384 |
| `fast_full` | fast, a1200f, `--log` | four runs saved, `fbase` not 0 | finished, 290 s; 4 saves; 19 / 0; `fbase` $0020E800; 1,341, 1,468, 1,858, 2,060 |
| `fast_a1200` | fast, a1200 (no fast RAM) | in place (`fbase` 0), finishes | finished, 253 s; 4 saves; 20 / 0; `fbase` 0; 945, 1,046, 1,263, 1,389 |
| `fast_060` | fast, short four-run variant, a1200_060 | function check: four runs | finished, 141 s; 4 saves; 18 / 0; `fbase` $4000E800; 144, 150, 68, 71 |
| `short1` | chip, short variant, a1200 | saved | saved into `RESULT01.TXT`; 3 / 0; 83 |
| `wp` | the same, write-protected | "NOT SAVED", disk unchanged | as expected |
| `full` | the same, 4 free blocks | "the disk is full", disk unchanged | as expected |
| `frag` | the same, 12 free blocks, every 9th block | saved into scattered blocks | saved; 8 / 0 |
| `notval` | the same, bitmap flag invalid | "not validated", disk unchanged | as expected |
| `wd_dos0`, `wd_name` | the same, boot block `DOS\0`; volume renamed | "not the benchmark disk", disk unchanged | as expected (both) |
| `sess2` | second session on the disk AmigaOS wrote to | saved | saved; 3 / 0 |
| AmigaOS 3.1, steps b, d, v | `bench.py ostest` | as in section 7.2 | all exit 0; step d: DF1: validated, `MUGBENCH.BIN` listed with 669,052 bytes and protection bits 1; step v: validated after 2 s |

Every results file's byte count and sum are correct, and `ffs.py check` passed after every
session but `wd_dos0`, which exits 1 as intended: its test disk is `DOS\0`, which `ffs.py` refuses
to check; the benchmark refused it and wrote nothing. The figures: section 8.

**Not run:** real hardware (section 9.2); the floppy writer's fault tests of section 7.2 (the
planted faults, the disk taken out, the lost step, the independent MFM decode; `src/bench/mfm.s`
is unchanged); the full-length fast session on the 060 model (only the short variant ran).

Re-run (`verify.sh` tests the two disks in `build/bench/i1/`, not the default outputs of `bench.py build`,
which were there until 2026-11-25 and are `build/bench/mugbench.adf` and `mugbench_fast.adf` since; so the
disks are built there with `--out`):

```sh
PY=tools/.venv/bin/python
$PY tools/build/bench.py build --out build/bench/i1/mugbench.adf                      # chip disk (+ .json)
$PY tools/build/bench.py build --profile fast --out build/bench/i1/mugbench_fast.adf  # fast disk (+ .json)
VERIFY_DIR=build/bench/i1/verify3 build/bench/i1/verify.sh   # default output build/bench/i1/verify/
```

What a re-run overwrites: the two build lines replace the disks of build 282859 in `build/bench/i1/` and their
`.json`, which this section's results and the hardware runs of 2026-11-23 belong to. The tree has changed
since, so the new disks are another build: copy the old ones first if they are to be kept. Without the two
build lines `verify.sh` still builds its own disks (two rebuilds per profile and the short variants) from the
current tree and compares the rebuilds with the disks in `build/bench/i1/`. A job that has its `.done` file is
skipped on a rerun; delete the file to redo it. `build/bench/i1/verify2/` holds this section's recorded
outputs and their `.done` files: with that `VERIFY_DIR` the jobs are skipped and `summary.md` is written again,
and a job whose `.done` is deleted overwrites its outputs there. A new directory (`verify3` above) leaves the
record as it is.

### 7.2 Build 340715 (2026-11-21), history

| Test | Result |
|---|---|
| The full disk on the emulated A1200 (KS 3.1, chip RAM only): four runs, `RESULT01.TXT` | finished in 13.2 emulated minutes; 4 saves into `RESULT01.TXT` (13,540 bytes), 20 track writes, no retry; data checksum OK; the replay never lost sync; no crash, no unexpected interrupt; disk consistent |
| The same session: on-target figures against the m2run harness (frame log, `m2run.py rate`) | renders per second within 0.08 % (the harness rounds to 2 decimals); p50, p5, latency p50, front-end mean, renders, frames and display changes identical (section 8.1) |
| `ffs.py check` after every write-back (benchmark and AmigaOS, every test below) | all OK |
| A short four-run variant on the emulated a1200_060 (function check) | 4 runs done and saved, replay in sync, disk consistent (PUAE's 68060 is not cycle-exact: its figures mean nothing) |
| **AmigaOS 3.1** (step b): boots our test disk in DF0 (our tool `mbtool`, `src/bench/ostool.s`, from `S/Startup-Sequence`; no Commodore commands), the benchmark disk in DF1: lists DF1:, Info = validated (state 82), reads `RESULT01.TXT` and copies it to DF0: (identical to `ffs.py`'s copy), deleting `MUGBENCH.BIN` is refused (error 222), deletes `RESULT01.TXT`, writes `FOREIGN.DAT` (20,000 bytes) and `CADO.DAT` (1,000 bytes, same hash slot as `RESULT01.TXT`) | all OK |
| Second benchmark session on that disk | `RESULT01.TXT` created at the head of hash slot 38, in front of `CADO.DAT`; every block of `FOREIGN.DAT`, `CADO.DAT`, `README.TXT` and `MUGBENCH.BIN` unchanged |
| AmigaOS (step d): reads the new `RESULT01.TXT` (identical to `ffs.py`'s copy), both foreign files intact, validated | all OK |
| AmigaOS (step v): a copy with the bitmap flag invalid | validated after 1 s; the bitmap AmigaOS rebuilt equals ours on all 1,758 blocks; the payload's blocks stay allocated |
| Write-protected disk | no write, the disk unchanged, "NOT SAVED: the disk is write-protected", results on screen, finished normally |
| Disk with 4 free blocks | "the disk is full", no write, disk unchanged |
| Disk with 12 free blocks scattered every 9th block | file written into 7 scattered blocks over several tracks; the filler file unchanged |
| Disk with the bitmap flag invalid | "not validated", no write, disk unchanged |
| Not the benchmark disk: the boot block changed to `DOS\0`; the volume renamed (two test disks) | "this is not the benchmark disk", no write, disk unchanged (both) |
| Planted fault: the encoder stores a wrong data checksum, so no written sector reads back | 3 writes of track 80, each read back 3 times, then "a track write failed its read-back check"; finished in the normal time (build 610500 read the track again for ever) |
| Disk taken out during a save: the test ejects it after the 1st, 2nd or 3rd track write and leaves it out, or puts it back 0.06 s, 0.1 s or 1.2 s later (five runs) | "no disk in DF0" in every run, no track written after the removal, finished in the normal time; the disk is left "not validated" and consistent (build 742792 went on writing to the disk put back) |
| A lost step, simulated: after the first track write the test changes the writer's cylinder count from 40 to 41, so the next seek ends one cylinder short | the track reads on the third try, after the return to track 0; saved, 4 track writes, no retry, the same blocks changed as in a normal save (build 742792: "a track could not be read", the disk left "not validated") |
| The MFM of a written track (track 80, from the write buffer), through the reviewer's independent decoder | 1,632 gap bytes, 11 correct sectors, 32 pad bytes, no clock violation outside the sync words |
| Planted fault: 5 free blocks and a bitmap that marks the root and itself free (7 counted, 7 needed) | "the disk is full", no write, disk unchanged (build 610500 wrote a data block over the boot block) |
| A short four-run variant on the emulated A1200 | 4 saves into `RESULT01.TXT`, 18 track writes, no retry, disk consistent |
| M2 regressions | the M2 playable ADF and the `m1_stage1` exact build are byte-identical to their builds before this task |

**Builds.** Every row is from build 340715, except the M2 regressions (not run again: `hal.s`,
`boot.s` and `m2.py` have not changed). The first two rows are the full disk, the others the
short variants (script `build/verify/bench-harden/runall.sh`, outputs under
`build/verify/bench-harden/r/`). Build 610500 was the first disk. Build 742792 fixed what the
floppy-code review found: the read retry counter of `mfm_read` (it was overwritten by the
decoder, so a track that never decoded was read for ever), the volume name and boot block checks,
the refusal when the block search finds nothing, and one message text. Build 340715 hardens the
writer for real drives (section 6.3): the pad and the write-gate tail at the end of a track
write, the precompensation, the disk-change checks, the return to track 0 before the last read
try, and seeks that pass on "no track 0". `ffs.py check` now fails on a boot block that is not
`DOS\1`. The measuring code did not change or move: the short session's figures are identical
on all three builds. Apart from the build number, its results file differs in one
boot-calibration sample of build 340715 (`calmin` 249 -> 250, `calsum` 4036 -> 4037), probably
because the program is one disk block longer and the boot ends at a slightly different moment.
For the runs after the first one, see section 8.

**AmigaOS's validator and the bitmap's tail:** AmigaOS 3.1 sets the two spare bits of the last
bitmap long (blocks 1760-1761, which do not exist) and leaves bitmap longs 56-127 as its buffer
held them (memory contents). So bits past block 1759 carry no meaning; `ffs.py check` compares
blocks 2-1759 only.

Re-run (outputs under `build/bench/`; these commands built and tested build 340715. The tree gives a later
build now. A bare `bench.py build` wrote `build/bench/i1/mugbench.adf` at build 282859; since 2026-11-25 it
writes `build/bench/mugbench.adf` again and overwrites build 340715's disk, which is allowed: section 0,
"Superseded"):

```sh
PY=tools/.venv/bin/python
B="tools/build/bench.py"
$PY $B build                                                   # the disk
$PY $B emu --adf build/bench/mugbench.adf --out build/bench/emu --log   # baseline + harness (about 4 min)
$PY $B build --out build/bench/t/short.adf --runs m1:seq:760-1000        # short variant for the tests
$PY $B emu --adf build/bench/t/short.adf --out build/bench/t/short1      # writes RESULT01.TXT
$PY $B ostest b --adf build/bench/t/short1/disk.adf --out build/bench/t/os_b
$PY $B emu --adf build/bench/t/os_b/bench.adf --out build/bench/t/sess2  # (copy short.json next to it first)
$PY $B ostest d --adf build/bench/t/sess2/disk.adf --out build/bench/t/os_d
$PY tools/amiga/ffs.py setbm build/bench/t/sess2/disk.adf --invalid -o build/bench/t/inval.adf
$PY $B ostest v --adf build/bench/t/inval.adf --out build/bench/t/os_v
$PY $B emu --adf build/bench/t/short.adf --out build/bench/t/wp --wp
$PY $B fill --adf build/bench/t/short.adf --out build/bench/t/full.adf --leave 4
$PY $B fill --adf build/bench/t/short.adf --out build/bench/t/frag.adf --leave 12 --step 9
$PY $B build --out build/bench/t/four.adf --runs m1:seq:760-1000,m1:ovl:760-1000,duo1:seq:4400-4600,duo1:ovl:4400-4600
$PY $B emu --adf build/bench/t/four.adf --out build/bench/t/four060 --model a1200_060
```

`bench.py emu` needs the build's `.json` next to the ADF (symbol addresses); `fill` copies it.

---------------------------------------------------------------------------------------------------

## 8. Emulated baseline

**Build 282859 (2026-11-23), the current disks.** `build/bench/i1/verify2/chip_full/` (the chip
disk on the emulated A1200, `a1200`) and `build/bench/i1/verify2/fast_full/` (the fast disk on
`a1200f`, the emulated A1200 with fast RAM; `fbase` $0020E800), each with `emu.json`,
`RESULT01.TXT`, `harness.json` and the frame logs in `run1`-`run4` (section 7.1). Renders per
second, mean, per run (from `RESULT01.TXT`):

| Disk, model | 1 m1_stage1 seq | 2 m1_stage1 overlap | 3 duo1_stage1 seq | 4 duo1_stage1 overlap |
|---|---|---|---|---|
| chip, a1200 | 13.14 | 14.39 | 7.46 | 8.19 |
| fast, a1200f | 18.60 | 20.36 | 11.04 | 12.24 |
| fast, a1200 (no fast RAM: in place) | 13.10 | 14.50 | 7.47 | 8.21 |
| fast, a1200_060, short four-run variant | 29.46 | 30.70 | 16.91 | 17.66 |

The 060 row is a function check: shorter windows, and PUAE's 68060 is not cycle-exact, so its
figures mean nothing. The other figures of each run are in the results files and are not
restated here; the table below and section 8.2 are build 340715's.

**Build 340715 (2026-11-21, the disk of section 9.1), history.** `build/bench/emu/` (`emu.json`,
`RESULT01.TXT`, `harness.json`, the frame logs in `run1`-`run4`): the disk on the emulated A1200
(KS 3.1, 68EC020, 2 MB chip RAM, floppy at real speed), 13.2 minutes from power-on to the final
screen. `bench.py compare` accepts it for that build's results files (those of section 9.1). The
baseline of build 610500 is kept in `build/bench/emu-610500/`.

| Run | Renders/s mean (p50 / p5) | Latency p50 (mean), frames | Front end per render, mean (p50 / p95 / max) | Blitter per render, mean | Blocks per render | CPU per frame, p50 (mean) | Logic per tick, mean (p95) | Ticks, busy total | Overruns (Amiga-only) | Deadline hits |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 m1_stage1 seq | 9.12 (10.00 / 5.56) | 5 (5.49) | 163k (141k / 301k / 412k) | 129k | 97.6 | 26 % (25.2 %) | 14.9k (19.5k) | 3,601, 53,507,820 | 0 (0) | - |
| 2 m1_stage1 overlap | 9.66 (10.00 / 6.25) | 5 (5.17) | 160k (141k / 297k / 489k) | 113k | 97.8 | 28 % (33.3 %) | 20.3k (37.9k) | 3,601, 73,043,163 | 0 (0) | 0 |
| 3 duo1_stage1 seq | 5.04 (5.56 / 2.63) | 9 (9.89) | 333k (313k / 618k / 956k) | 168k | 200.2 | 30 % (30.4 %) | 17.8k (25.6k) | 8,360, 148,994,926 | 141 (0) | - |
| 4 duo1_stage1 overlap | 5.29 (5.56 / 2.78) | 9 (9.43) | 332k (313k / 625k / 987k) | 159k | 198.9 | 34 % (37.5 %) | 22.6k (44.0k) | 8,360, 189,357,465 | 152 (0) | 63 |

CCK per render or tick; p50/p95 of the front end, the CPU and the logic are histogram bin centres
(approx.), the rate and latency percentiles are exact. "Overruns" are the replay's bodies
delivered inside a tick (the arcade's own overruns); `RT_DECMISS` 0, late swaps 0, no ticks
delayed by the renderer in every run.

**Against build 610500's baseline.** Run 1 is identical in every figure (one of its 16
boot-calibration samples differs by one unit, section 7). Runs 2 to 4 differ a little: 9.72 -> 9.66, 5.01 -> 5.04 and 5.27 -> 5.29 renders per second (-0.6 %, +0.6 %, +0.4 %),
the other means within about 2 %, percentiles, maxima and event counts more (front-end maximum
389k -> 489k in run 2, overruns 152 -> 141 in run 3, deadline hits 58 -> 63 in run 4). The
measuring code is the same. What moved is the moment at which a later run starts: it follows
from the length of the save before it, and the saves changed. A test image with nothing but the
write-gate tail lengthened by two beam lines (0.13 ms per track write) flips run 3 of the short
four-run variant from 22 renders to 21, the figures build 742792 gave. Run 1 starts from
power-on and did not move. On a real drive the length of a save depends on where the disk is in
its rotation, so runs 2 to 4 scatter in the same way there: read a difference of about 1 % in
their means as noise, and compare their maxima and event counts loosely.

### 8.1 Against the m2run harness (same disk, same session)

`bench.py emu --log` records m2run's frame log (status block, tick ring, render ring after every
emulator frame) per run and runs `m2run.py rate` on each window. Build 340715, target minus harness: renders
per second +0.02 %, +0.04 %, -0.04 %, -0.08 % (the harness rounds to two decimals); p50, p5,
latency p50, the front-end mean, the number of renders, frames and display changes are identical
in all four runs. Two definitions differ at the window's end and are not errors: the disk closes
the window's counters at the first frame past it, the harness at the last frame inside it; in 2P
the end (vbl 12,900) falls inside a burst of replay bodies (vbl 12,875 to 12,903 in one frame,
the last stage-1 tick being a long scripted wait), so the disk counts more overruns there (28 in build 610500's session). The
first test build (one short run, then the same run after a restart) also agreed exactly.

**Build 282859** (sessions `chip_full` and `fast_full` of section 7.1, `--log`): per run, the
largest difference over the renders per second mean, p50, latency p50, front-end mean, renders and
frames lies between 0.008 % and 0.398 % on the chip disk and between 0.097 % and 0.149 % on the
fast disk.

### 8.2 Against M2's own timing builds (m2.md 4.1)

Build 340715 (not redone for build 282859).

| Run | M2 timing build | This disk | Difference |
|---|---|---|---|
| 1 | 9.36 | 9.12 | -2.6 % |
| 2 | 9.79 | 9.66 | -1.3 % |
| 3 | 5.12 | 5.04 | -1.6 % |
| 4 | 5.46 | 5.29 | -3.1 % |

The disk is not the same build: its per-frame sampling, the overlap code assembled in every run,
the m2 tile store also in 2P (the M2 2P timing build had the scenario's own store), and a
different code layout. Measured for run 1 with the m2run harness alone (`--nosample`: the disk
without its sampling): 9.28 renders per second without the sampling, 9.12 with it (-1.7 %, the
sampler's cost; its first version cost -2.7 % and was trimmed), and 9.28 against 9.36 (-0.9 %)
for the other build differences. These costs are the same on every machine, so real / emulated
ratios of the same disk are not affected; for the absolute M2 figure, `bench.py compare` also
prints "M2 renders/s on this machine (est.)" = real x M2's emulated figure / the disk's emulated
figure. Run-to-run noise in the emulator (the same code, a different session): 9.10 and 9.04 renders per
second in run 1 of the first sampler version (0.6 %).


---------------------------------------------------------------------------------------------------

## 9. Real hardware: results, what is still untested, and what to report

### 9.1 The author's two machines (2026-11-21, build 340715)

REAL HARDWARE. The files are `rec/hw/RESULT01.TXT` (stock A1200: 68EC020, 2 MB chip RAM, no fast
RAM, Kickstart 40.68) and `rec/hw/RESULT02.TXT` (the same A1200 with the TF1260: 68060, PCR
$04310402, 128 MB fast RAM). `bench.py parse` accepts both checksums; `bench.py compare` gives the
tables below (its outputs are kept in `build/bench/hw/`). On both machines all four runs finished,
the replay never lost sync, the program image was unchanged after every run, `RT_DECMISS`, late
swaps and unexpected interrupts are 0, and no track needed a second write (`wretry=0`).

**Stock A1200** (real / emulated baseline of section 8):

| Run | Renders/s, mean (p50 / p5) | Emulated | Real / emulated | Latency p50, frames | Front end per render | Blitter per render | CPU per frame, mean | Logic speed, real / emulated | S (est.) | Deadline hits |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 m1_stage1 seq | 7.32 (8.33 / 4.55) | 9.12 | 0.80 | 6 / 5 | 222k / 163k (1.36x) | 132k / 129k (1.02x) | 28.1 % / 25.2 % | 0.915 | 0.96 | - |
| 2 m1_stage1 overlap | 7.71 (8.33 / 5.00) | 9.66 | 0.80 | 6 / 5 | 220k / 160k (1.37x) | 118k / 113k (1.05x) | 34.9 % / 33.3 % | 0.976 | 1.03 | 0 / 0 |
| 3 duo1_stage1 seq | 3.92 (4.17 / 2.00) | 5.04 | 0.78 | 12 / 9 | 450k / 333k (1.35x) | 172k / 168k (1.03x) | 34.0 % / 30.4 % | 0.915 | 0.99 | - |
| 4 duo1_stage1 overlap | 4.11 (4.55 / 2.17) | 5.29 | 0.78 | 11 / 9 | 450k / 332k (1.36x) | 162k / 159k (1.02x) | 39.7 % / 37.5 % | 0.971 | 1.05 | 131 / 63 |

- **The display rate is about 0.8x the emulated one.** In the M2 timing builds' terms (section
  8.2; est.): 7.5 and 7.8 renders per second in 1P stage 1, 4.0 and 4.3 in 2P.
- **The loss is in the planning.** The front end takes 1.35-1.37x the emulated CPU time; the
  blitter phase is within 2-5 %. This agrees with the hardware test disk: the real 68EC020 runs
  memory-heavy code slower than PUAE's, and the blitter is the same.
- **The game logic keeps full speed:** no Amiga-only overrun in any window; the logic runs at
  0.92x (sequential) and 0.97-0.98x (overlap) of the emulated speed, S about 1.0 (est.). The
  arcade's own overruns in 2P are as emulated (153 and 149 against 141 and 152).
- **Overlap gains as emulated:** +5.3 % in 1P and +4.8 % in 2P (emulated +5.9 % and +5.0 %). In
  2P it reaches its deadline twice as often (131 against 63).

**A1200 + TF1260, code and data in chip RAM** (as M2 is built):

| Run | Renders/s, mean (p50 / p5) | Emulated | Real / emulated | Latency p50, frames | Front end per render | CPU per frame, mean | Logic speed, real / emulated | S (est.) | Amiga-only overruns |
|---|---|---|---|---|---|---|---|---|---|
| 1 m1_stage1 seq | 1.93 (2.08 / 1.11) | 9.12 | 0.21 | 24 | 841k (5.2x) | 60.8 % | 0.466 | 0.49 | 722 |
| 2 m1_stage1 overlap | 2.03 (2.27 / 1.06) | 9.66 | 0.21 | 22 | 827k (5.2x) | 61.2 % | 0.610 | 0.64 | 563 |
| 3 duo1_stage1 seq | 0.73 (1.21 / 0.39) | 5.04 | 0.15 | 40 | 2,009k (6.0x) | 71.6 % | 0.466 | 0.50 | 1,004 |
| 4 duo1_stage1 overlap | 0.74 (1.21 / 0.39) | 5.29 | 0.14 | 40 | 2,070k (6.2x) | 72.0 % | 0.583 | 0.63 | 767 |

- **From chip RAM this board is 4-5x slower than the same A1200 without it** (1.9 against 7.3
  renders per second in 1P, 0.7 against 3.9 in 2P). The hardware test disk had shown why: the
  board does not cache code that runs from chip RAM.
- **The game itself slows down:** the logic runs at about half speed (S 0.49-0.64, est.) and
  misses 563-1,004 ticks per run (Amiga-only overruns; none on the stock machine).
- **This board needs the fast-RAM version** (STATUS.md, performance item 4). These figures say
  nothing about its speed from fast RAM, where the hardware test disk measured 4-17x.
- Limits of this file: in the 2P runs the front end's p50 and p95 sit in the histogram's last bin
  (1,047k CCK), so only its mean is valid. The blitter phase per render (14k and 16k CCK in the
  sequential runs) is not comparable: the phase is counted per frame and credited to the render
  whose chain is running, and on a machine this slow most of it is credited to none (the
  per-frame total over the window, `bltfsum`, gives 239k and 510k per render).

### 9.2 Still untested, and what to report

The disk writer has now saved on the author's A1200 in seven sessions (two on 2026-11-21 without a retry,
five on 2026-11-23, section 9.3). The list below still holds for other drives and machines.

- **The MFM writer above all.** Before these runs it had run only in PUAE, whose disk emulation accepts what real
  drives might not: write timing, the write splice, the end of the write, precompensation, motor
  and DSKRDY timing, step timing, the disk-change line, Gotek behaviour. PUAE stores decoded
  sectors, so the pad, the write-gate tail and the precompensation of section 6.3 change nothing
  there: they follow the Hardware Reference Manual and trackdisk.device practice, and the first
  real save is their first test. Each written track is read back and compared, and on a failure
  nothing more is written in that session's save (the disk then says "not validated" at worst,
  and AmigaOS repairs it).
- "No disk in DF0" with the disk in the drive would mean that the drive's disk-change line does
  not behave as an Amiga drive's does (a Gotek: its interface setting). The line is now tested
  throughout a save, not only at its start.
- The font: the disk takes the Kickstart's 8x8 font from memory (graphics.library's default font, else a
  search of the ROM for topaz 8; the emulated A1200 used the ROM search). Without a font the screen is blank
  but the file is still written. (The 68060 and the restart on real hardware: done, see below.)
- Boot and total time on real drives.
- **Ran on 2026-11-23** (section 9.3): both disks of build 282859 (the chip disk on the stock A1200, the fast
  disk on the TF1260) and the three fast disks of build 965734 on the TF1260: the 68060 with the benchmark, the
  bootblock's `AllocMem`, the run from the fast block, the restart in place and in the fast profile, the cache
  variants and the register report. Still untested: `FAST_CACHE` 2 in the acceptance (`m2accept` never ran
  with it) and under any emulated data-cache model (PUAE has one for the 040 and 060, but no `emu.py` model
  turns it on, so copyback errors cannot show in emulation; the TF1260 runs passed the benchmark's own
  checks); the chip disk of build 965734 on hardware.

**With every results file**, say which disk it came from and on which machine. Its first line
names the build and the profile: the fast disk's says "fast RAM profile" (build 965734: "fast RAM profile, fast cache N"), or "fast RAM profile,
in chip RAM (no fast block)" when the program found no fast block and ran in place (on the TF1260
machine, worth a report); the chip disk's first line names no profile. The screen does not show
the profile.

**If a write fails** ("NOT SAVED: ... (track n)"), please report:
- a photo of the screen (the run table and the message);
- `wretry=` in the `M` line of a results file, if one was written (above 0: a track needed a
  second write, also worth a report when the save succeeded);
- the machine (stock / TF1260), the drive (internal floppy, external, Gotek with its firmware);
- an image of the disk afterwards (Greaseweazle `gw read`, or the Gotek's ADF), and `ffs.py
  check` of it;
- whether AmigaOS can still read the disk, and what `dir DF0:` shows.

### 9.3 Real hardware, 2026-11-23 (builds 282859 and 965734)

REAL HARDWARE, five sessions on the author's A1200. Files: `build/bench/hw/2026-11-23/` (`RESULT01.TXT`: the
chip disk of build 282859 on the stock A1200; `RESULT02.TXT`: the fast disk of 282859 on the TF1260) and
`build/bench/hw/2026-11-23b/` (`RESULT00.TXT`, `RESULT01.TXT`, `RESULT02.TXT`: the fast disks of build 965734,
`FAST_CACHE` 0, 1 and 2, all on the TF1260); beside each, the outputs of `bench.py parse` (`.parse.*`) and
`bench.py compare` (`.cmp.*`, which names its emulated baseline in its second line). The lead's summary of
these files: `build/bench/i2/facts_hw.md`.

**Machines** (from the results files):
- stock: 68EC020, no FPU or MMU, 2,048K chip RAM, no fast RAM, Kickstart 40.68, exec 40.10;
- TF1260: 68060 (PCR $04310402 at boot; the HAL sets $04310403, superscalar on), with MMU, 131,071K fast RAM
  at $08000020-$10000000 (attributes $0505), chip RAM $00001020-$00200000. The fast block from the bootblock's
  `AllocMem` (item 24, [perf4.md](perf4.md) section 9): block $08017000, `ST_FBASE` $08017800, in every fast run.

**The 68060's registers** (the register report of 1.2, build 965734):
- at boot, in all three runs (PUAE shows the same values): TC $00000000 (MMU off); ITT0 and ITT1 $00FFC000
  (all addresses, cachable); DTT0 $0000C040 ($00xxxxxx, cache-inhibited precise); DTT1 $00FFC000 (all
  addresses, cachable write-through); CACR $00000000 (the bootblock cleared it). URP and SRP differ per run
  (meaningless with TC 0);
- after the HAL's `cpu_setup`: c0 CACR $00808000, ITT1 0, DTT1 0; c1 ITT1 $0800C000 (the instruction-cache
  window over $08xxxxxx); c2 CACR $A0808000, ITT1 $0800C000, DTT1 $0800C020 (copyback over $08xxxxxx). ITT0 and
  DTT0 are not in the report: `cpu_setup` sets $0000C000 ($00xxxxxx cachable for instructions) and $0000C040
  ($00xxxxxx cache-inhibited precise for data) (`src/hal/cpu.s`, `CPU_TTR_CHIP_I`, `CPU_TTR_CHIP_D`).

**Renders per second** (runs 1-4: m1_stage1 sequential and overlap, duo1_stage1 sequential and overlap; windows
760-4360 and 4400-12900), with the game logic's CCK per tick, the front end's CCK per render and the deadline
hits:

| Disk, machine | Run 1 | Run 2 | Run 3 | Run 4 | Logic, CCK per tick (runs 1-4) | Front end, CCK per render (runs 1-4) | Deadline hits (runs 1-4) |
|---|---|---|---|---|---|---|---|
| chip 282859, stock A1200 | 10.41 | 11.39 | 5.75 | 6.26 | 16,629 / 22,856 / 19,880 / 25,383 | 145k / 142k / 278k / 272k | 0 / 0 / 0 / 220 |
| fast 282859, TF1260 | 12.70 | 14.92 | 6.79 | 7.77 | 24,976 / 36,409 / 31,076 / 39,404 | 70.7k / 68.7k / 128.0k / 124.5k | 0 / 922 / 0 / 2,921 |
| fast c0 965734, TF1260 | 12.69 | 14.88 | 6.75 | 7.81 | 24,937 / 36,334 / 31,058 / 39,394 | 71.1k / 69.2k / 128.6k / 123.8k | 0 / 899 / 0 / 2,917 |
| fast c1 965734 (instruction-cache window), TF1260 | 12.69 | 14.84 | 6.72 | 7.81 | 24,975 / 36,276 / 31,052 / 39,472 | 71.3k / 68.8k / 129.4k / 123.9k | 0 / 910 / 0 / 2,935 |
| fast c2 965734 (also the data cache), TF1260 | 18.63 | 20.67 | 11.08 | 12.66 | 15,699 / 26,249 / 19,938 / 32,469 | 53.9k / 53.0k / 88.1k / 85.9k | 0 / 0 / 0 / 430 |

Emulated, build 282859 (section 8): a1200 with the chip disk 13.15 / 14.40 / 7.46 / 8.19 renders per second,
logic 15,254 / 22,672 / 18,172 / 25,175 CCK per tick; a1200f (68020 with fast RAM) with the fast disk 18.61 /
20.37 / 11.05 / 12.24, logic 11,412 / 16,661 / 13,528 / 18,934.

- **Correct.** All four TF1260 sessions: 4 of 4 runs, the replay never lost sync, "image unchanged" after every
  run, results checksum OK, saved. The stock session: results checksum OK (`RESULT01.cmp.txt`). No screen
  corruption was reported. The restart, in place (stock) and in the fast profile (TF1260), ran on real
  hardware for the first time.
- **Stock A1200:** 0.76-0.79x the emulated renders (build 340715: 0.78-0.80, 9.1); the logic at 0.91-0.99x the
  emulated speed. Against build 340715 on the same machine (9.1): +42 to +52 % renders per second.
- **TF1260, fast profile without the data cache (282859, c0, c1):** 1.2-1.3x the stock machine's renders, with
  1.5-1.6x its logic CCK per tick; the front end takes about half the stock machine's CCK. c0 reproduces
  282859's fast run within 0.6 % (renders); c1 = c0 (no measurable change).
- **c2 (the data cache over the fast block):** +39 to +64 % renders over c0 (1.8-2.0x the stock machine); logic
  CCK per tick -37 % in run 1 (-18 to -37 % over runs 1-4), front end per render -24 % in run 1 (-23 to -32 %);
  deadline hits 0 except 430 in run 4. These runs are the only test of the copyback data cache (9.2).
- **Compare the real runs with each other.** The `.cmp.*` files of `2026-11-23b` use the baselines
  `build/bench/i2/verify/c0_060`, `c1_060` and `c2_060`: PUAE's 68060, which is not cycle-exact, so their real
  / emulated ratios mean nothing. Those of `2026-11-23` use the a1200 and a1200f baselines of build 282859
  (section 0).
- **Interpretation (the lead's; not proven).** c1 changes nothing, probably because the fast block's code was
  already instruction-cachable: with the MMU off (TC 0) the default cache mode is cachable, and the HAL's TTRs
  never excluded $08xxxxxx. The data cache (c2) is what helps: the work RAM, the stack and the HAL's data are in
  the fast block. Even with c2 the 060 needs 15.7k CCK per logic tick (run 1), the stock A1200 16.6k, the
  emulated a1200f 11.4k. The game's program image is in chip RAM: its data reads are never cached and its code
  is fetched from chip RAM on every instruction-cache miss; how much of the 15.7k CCK per tick this is: not
  measured (item 4 step 3's premise estimates 80-100 %, [perf4.md](perf4.md) 11.1). (Through ITT0 the image's code in chip RAM is
  instruction-cachable on the 040 and 060, 8 KB of instruction cache on the 060; DTT0 keeps its data reads, the
  image's tables and the other chip regions, out of the data cache.) Moving the image (item 4 step 3) is the
  next lever for the logic. The blitter, about 114k CCK per render on both machines, caps 1P at roughly 30
  renders per second (est.).

### 9.4 Next: the step 3 disk on the TF1260 (what it should show)

Done on 2026-11-23: section 9.5 (the MMU path on, the speed above this estimate, every run correct by these
checks; the first disk stalled in run 1, and cells blinked). The text below is as written before the run. Build it from the current tree with `tools/.venv/bin/python tools/build/bench.py
build --profile fast` (`FAST_CACHE` 2 and `--fast-mmu 1` by default: `build/bench/i1/mugbench_fast_c2m.adf` then,
`build/bench/mugbench_fast.adf` since 2026-11-25; the
disk in `build/perf/i4s3/b/bench3/` predates the `FM_DIMG` fix, [perf4.md](perf4.md) 11.6, and is not the one to
run). On the TF1260 it should show:
- **The MMU path on:** `SYS fmmu fimg` not 0 (the copy's address in the fast allocation; $4003C000 on PUAE's 060),
  `tc $0000C000`, URP = SRP inside the allocation. `fimg` 0 means the image stayed in chip RAM (no 716,800 bytes of
  fast RAM in one piece, or the MMU test failed): the run is then a c2 run.
- **Correct:** as in 9.3: 4 of 4 runs, replay sync never lost, "image unchanged" (a CPU read, so of the copy),
  results checksum OK, saved; no wrong picture.
- **Speed** against c2 of build 965734 (9.3: 18.63 / 20.67 / 11.08 / 12.66 renders per second in runs 1-4): the
  estimate (perf4.md 11.1, est.) is about 22.5 in run 1 (+21 %, range +15 to +30 %) and about 14.3 in run 3 (+29 %,
  range +20 to +32 %), with the logic falling from 15.7k CCK per tick (run 1) to est. 2-4k. A logic figure near
  15.7k with `fimg` not 0 would refute the premise (code fetch from chip RAM as most of the tick).
- Report the results file as for 9.3, with the `SYS mmu` and `SYS fmmu` lines.

### 9.5 Real hardware, 2026-11-23: item 4 step 3 (disks A-G)

REAL HARDWARE, the author's A1200 with the TF1260 (68LC060, fast RAM at $08000000), one session per disk; every
disk the fast profile with `FAST_CACHE` 2. Disks in `build/bench/i3/` (gitignored; B, C and D in `abc/`), results
files in `rec/hw/`. "Before" is c2 of build 965734 (no MMU, 9.3: `build/bench/hw/2026-11-23b/RESULT02.TXT`).

| Disk | File | Build | What it tested | Results file |
|---|---|---|---|---|
| A | `mugbench_fast_c2m.adf` | 450729 | step 3 as built: the image through the MMU | `rec/hw/2026-11-23c/RESULT01.TXT` |
| B | `abc/B_image_nocache.adf` | 43415 | A with the image pages noncachable (scratch copy) | `rec/hw/2026-11-23d/B.TXT` |
| C | `abc/C_no_mmu.adf` | 450729 | A's tree with `--fast-mmu 0` (no MMU) | `rec/hw/2026-11-23d/C.TXT` |
| D | `abc/D_no_branchcache.adf` | 346979 | A with `CPU_CACR_060` $00408000: the branch cache off (scratch copy) | `rec/hw/2026-11-23d/D.TXT` |
| E | `E_fix.adf` | 455530 | the working tree: MMU, the branch cache off in `FAST_MMU` builds on the 060 ([hal.md](hal.md) 10.5; removed 2026-11-26, item 39) | `rec/hw/2026-11-23e/E.TXT` |
| G | `G_copwait.adf` | 354573 | E with an extra copper NOOP after each BLTSIZE (scratch copy, `build/perf/i4s3/g.diff`; not ported) | `rec/hw/2026-11-23f/G.TXT` |

- **The MMU path on** (A, B, D, E, G): `SYS fmmu fimg $08044000 tc $0000C000 urp $08041000 srp $08041000`; C has
  no `SYS fmmu` line. `fbase=` $08017800 on every disk (as in 9.3).
- **Renders per second** (runs 1-4 as in 9.3) and the logic's CCK per tick in run 1:

  | Disk | Run 1 | Run 2 | Run 3 | Run 4 | Logic, run 1 |
  |---|---|---|---|---|---|
  | c2 (before) | 18.63 | 20.67 | 11.08 | 12.66 | 16k |
  | A | 13.53 (stalled) | 25.77 | 17.07 | 17.35 | 1k |
  | B | 8.69 (stalled) | 25.24 | - | - | 3k |
  | C | 18.56 | 20.78 | - | - | - |
  | D | 25.25 | 25.52 | - | - | - |
  | E | 25.29 | 25.54 | 16.80 | 17.09 | 2k (p95 1k) |
  | G | 25.14 | 25.43 | 16.70 | 17.05 | - |

  "-": not summarised here (in the results files).
- **Correct by the benchmark's checks**, every run of A-G: replay sync never lost, "image unchanged", the
  renderer, deadline, `decmiss` and unexpected-interrupt counters 0. Not correct on the screen: blinking cells
  (below).
- **E against c2:** +36 / +24 / +52 / +35 % renders per second, the logic from 16k to 2k CCK per tick (run 1);
  above 9.4's estimate (+21 % in run 1, +29 % in run 3). G's speed equals E's.
- **The stall (A and B, run 1 only):** renders stop at about in-game TIME 94 until the run's end (A 975 renders, B
  626; `rstart` = `rdone`: no new render starts), while the ticks and the sync stay normal. D and E: no stall.
  Cause: the 68060's branch cache with the MMU-translated image; the mechanism is not found ([perf4.md](perf4.md)
  11.9). E carries the workaround (the branch cache off), at no measurable cost.
- **Reporting gap (fixed 2026-11-26, item 40):** `SYS mmu hal cacr` was read before `fast_mmu`, so on E it still
  shows $A0808000 (EBC set); it is now read again after `fast_mmu` and shows the CACR the game runs with.
- **Blinking cells (open):** real hardware only, timing-dependent, fixed in place until scrolling redraws them:
  C run 2 (TIME 88-87, the ground), D run 1 (TIME 94, the HUD's TIME display), E run 1 (TIME 94, an '8' of the TIME
  digits; TIME 87, the "SMILE" wall), G run 3 (TIME 81, the hi-score display at the top). Not from the MMU (C has
  it); not reproduced in PUAE; G's copper change did not cure it. Report any you see with the run and the TIME
  shown. Disk H recorded them (9.6), disk K4 captured one (9.8), the race disks measured the cause (9.9) and
  disk F3 ran the fix (9.10): solved in the tree on 2026-11-25, confirmed in one hardware session
  ([perf4.md](perf4.md) 11.9, "The blinking cells: the cause and the fix").
- **Not examined:** the 2-3 s pause at the map-to-game transition, on every disk (also before step 3).

### 9.6 Disk H: the diagnostic records (`build --diag`)

A diagnostic disk for the blinking cells (9.5): it records, per render, a checksum of every word column of the
picture on screen, and `bench.py diag` compares them offline with MAME's picture. **Committed** in 51f6994:
`src/bench/bench.s` (`bn_dgrec`, `bn_dgsave`, `bn_dgcfg`), `src/hal/r_main.s` (`r_export`'s call),
`tools/build/bench.py` (`--diag`, `--build-id`, `diag`) and `tools/build/benchdiag.py` (the later forced mode and
dump, 9.7, are not); notes `build/perf/i4s3/x_note.md` (the disk) and `y_note.md` (the analysis).

- **The switch:** `tools/.venv/bin/python tools/build/bench.py build --profile fast --diag` (needs the fast profile
  and `--fast-mmu 1`, the default: the records lie in the MMU allocation). It defines `BN_DIAG` = $25000 and
  enlarges `FAST_ALLOC_MMU` by as much (the bootblock and `hal.s` see the same allocation) and the relocation
  reserve by 64 words. Without `--diag` nothing is defined and every new line sits in `ifd BN_DIAG`: the disks are
  byte-identical to HEAD's. Checked with the test option `--build-id 455530` (the build id is a hash of the sources,
  so any edit changes it): the fast disk has disk E's sha1, the chip disk that of HEAD's chip disk.
- **What it records:** at each render's export (`r_export`, inside the interrupt, the render on screen), every 3rd
  render (the buffers alternate, so both are covered) in runs 1 and 3, at most 1000 per run; runs 2 and 4 record
  nothing. A record (52 bytes): the tag, the buffer, the source, the bitmap x of the window's pixel 0, the line, and
  21 sums: word columns (x >> 4) + 0 to 20, the first and last masked to the window's pixels, each the sum mod
  $10000 of the column's words over 8 planes and 240 lines. The records lie at the end of the bootblock's fast
  allocation and are written after the run's results file as further `RESULTnn.TXT` files: binary despite the name
  (a 32-byte `MBDG` header, at most 708 records per file). Room: about 300 blocks; 407 blocks free on a fresh H.
- **Running it:** write the disk and boot it as in section 3, with all 4 runs untouched. Watch runs 1 and 3 (the
  recorded ones) and note each blink with the run, the TIME shown and the place on screen. Wait for the final screen
  ("Saved: RESULT01"), then copy every RESULT file (`copy DF0:RESULT#?.TXT <medium>`) or image the whole disk.
  `RESULT01.TXT` is the results file; `RESULT02.TXT` and up are the records.
- **`bench.py diag`:** `tools/.venv/bin/python tools/build/bench.py diag SRC [--json OUT] [--capture-m1 C]
  [--capture-duo1 C] [--plant RUN:REC:COL]`. SRC is the directory with the copied files, one file, or an `.adf`.
  For each record the reference is MAME's picture at Vref = tag - 1 (`m2check`'s renderer, from the captures
  `build/accept/i4s3fast/ref/m1_stage1` and `build/accept/f1fix/ref/duo1_stage1` by default, read only), summed the
  same way at the recorded fine scroll. It lists the differing records (run, record, tag, Vref, buffer, columns
  with their window pixels; in the JSON `differing_list` and `first_per_buffer`). Exit 0 only if every record had
  a reference and none differs. `--plant` alters one record's column before the compare (tests).
- **Emulated controls** (PUAE, headless, `bench.py emu`; `build/bench/i3/emu_H_a1200_060/`, `emu_H_a1200f/`):

  | Model | Run 1 renders/s (disk F without the records) | Run 3 | Records run 1 / run 3 | Compare |
  |---|---|---|---|---|
  | a1200_060 | 19.82 (25.67) | 13.76 (16.64) | 477 / 768 | 0 differing |
  | a1200f | 15.49 | 9.75 | 373 / 548 | 0 differing |

  All 4 runs finished on both, sync never lost, image unchanged. Planted faults (`--plant 1:100:7`, `3:500:20`)
  were each found as the only difference.
- **Limits:**
  - the cost: the sums read the shown buffer from chip RAM inside the interrupt; in PUAE -23 % renders per second
    in run 1 and -17 % in run 3; on the TF1260 amiga-only overruns 499 (run 1) and 836 (run 3). A timing-dependent
    fault may hide or move under it;
  - every 3rd render: a faulty render shows in its buffer's next record, up to about 6 renders later, so the first
    differing record bounds the fault from above; a write into the shown buffer after the export shows only in
    that buffer's next record;
  - a 16-bit sum misses changes that cancel mod $10000 (any single changed word is caught); sums give columns, not
    rows;
  - the records' fast-RAM location (past the MMU block's tables and copy): tested in PUAE (060, a1200f) and on the
    TF1260 by the one run below, on no other board;
  - runs 2 and 4 (overlap) are not recorded: a rebase by the next render's planning could change the x before the
    export.
- **REAL HARDWARE, 2026-11-23g** (the A1200 with the TF1260; `build/bench/i3/H_diag.adf`, build 935410, sha1
  2c5a78f8...; `rec/hw/2026-11-23g/`, the compare in `diag.json`): 20.68 / 25.50 / 14.43 / 17.15 renders per
  second in runs 1-4; the renderer, deadline, `decmiss` and unexpected-interrupt counters 0. Run 1: 7 of 498
  records differ, all buffer B, tags 4265-4360, x 869, columns 6-13 narrowing to 6-8 (window px 91-218); the user
  saw the blink at about TIME 80, by a wall in the background. Run 3: 32 of 807 differ, buffer B from tag 4856 (x
  415, px 65-192) and buffer A once (tag 10937, px 13-60). The same disk in PUAE (a1200_060): 0 differences. What
  this locates and what is ruled out: [perf4.md](perf4.md) 11.9.

### 9.7 Disks K2 and K3: the dump (`build --dump`), and the forced mode (`build --force`)

Dump disks for the blinking cells (9.5, 9.6): they save whole display buffers with the renderer state, and
`bench.py dump` compares every pixel offline with MAME's picture. **Not committed** (2026-11-25):
`src/bench/bench.s`, `src/hal/r_main.s`, `tools/build/bench.py`, `tools/build/benchdiag.py`, `tools/amiga/emu.py`
and the new `tools/build/benchdump.py`; notes `build/perf/i4s3/z2_note.md` (the design), `z3_note.md` (the
proofs, K2) and `z4_note.md` (the pair, K3).

- **The switch:** `tools/.venv/bin/python tools/build/bench.py build --profile fast --dump [--dump-at
  RUN:TAG,...]` defines `BN_DUMP`. Without it the disks are byte-identical: with `--build-id 455530` the fast disk
  has disk E's sha1 (257cccd3...) and the chip disk that of HEAD's chip disk (4fbfc6ea...); `--diag --build-id
  935410` gives disk H's (2c5a78f8...); rerun by z3 and z4. That was the state until the blink fix was applied
  to the working tree (2026-11-25, 9.10): the tree's disks now differ from HEAD's by the fix, and the proof
  compares with HEAD + `min2.diff`: the same disks byte for byte without `--dump` (fixed `--build-id`: fast
  64cbe473..., chip caa0e44d..., fast `--diag` 2df58971...; `build/perf/i4s3/d1/off65c.sh`).
- **The counters** (a `DBB` line per run in `RESULT01.TXT`): at the copper's chain-end wake (p0), at `r_render`'s
  planning start (p1) and at `r_estart` (p2): DMACONR read twice, a BBUSY count and the beam position; also CACR,
  PCR and TC as the game runs. A `DBS` line: slots, saves, files.
- **The pair (K3):** the next two exports after a trigger (both buffers, each on screen). The triggers: a mouse
  press (the left button, CIA-A bit 6) or, by itself, run 1's first export with tag >= 2180; the first trigger
  takes the only pair. The second slot keeps its pixels, its own buffer's sprite state and chain; the shared state
  comes from slot 0. K2 saved one buffer per press.
- **Room:** the packed pair is 84,662 + 71,604 bytes = 311 blocks; the results reserve goes from 40 to 30 blocks.
- **`bench.py dump`:** `tools/.venv/bin/python tools/build/bench.py dump SRC` (`tools/build/benchdump.py`): per
  dump, MAME's picture at the tag, the differing pixels with their rows, columns, 8-line bands and bounding box,
  got / want / diff PNGs and the sprite objects overlapping them; the state regions as `.bin` files (in
  `SRC/dump/`). Exit 0 only if no dump differs.
- **Running K3** (`build/bench/i3/K3_dump.adf`, build 171584, sha1 0858851b6ed3...; z4_note 5):
  1. write the disk to a floppy as for disks E, H and K2, write-enabled; the mouse in port 1; boot the A1200 with
     the TF1260 from it; it runs the 4 runs alone (about 7 minutes, as disk E);
  2. watch the picture, above all run 1 around TIME 94 (the blink of disks D, E and K2). A blink = cells (16-pixel
     tiles or parts of objects) wrong for a moment, then right again;
  3. on a blink in run 1 before TIME 94, press the left mouse button once, at once: the press takes the pair (the
     buffer on screen at the next render, then the other buffer at the render after it); presses within 1 s of a
     press are ignored;
  4. without a press the disk takes the pair itself at run 1's first render with tag >= 2180 (about TIME 94; K2's
     late press landed at tag 2175); after the pair is taken a press does nothing;
  5. the pair is written after the run it was taken in (5 files after run 1): more disk activity than usual;
     leave the floppy in until the final screen;
  6. copy every `RESULTnn.TXT` into a new folder `rec/hw/<date>/` (`RESULT01.TXT` is the results file, the others
     the dump parts, binary despite the name; 6 files in PUAE);
  7. offline: `tools/.venv/bin/python tools/build/bench.py dump rec/hw/<date>`. Per dump: run, trigger (mouse or
     auto), tag, buffer (A, B), `differing_pixels` (0: that buffer was right); the second dump shows
     `shared_from_slot` 0. In `RESULT01.TXT`, `DBS slots=2/2 saved=2 files=5 res=$00000000` = both on the disk
     (`files 3`: the second skipped for room).
- **Limit:** each dump is one render; a blink redrawn before it (or, for the automatic pair, one outside tags
  2181-2183 in that run) is not in it.
- **Emulated proofs** (PUAE a1200_060): K2 and K3 ran to the end (sync never lost, image unchanged, renderer,
  deadline and `decmiss` 0, busyev 0); the dumps 0 differing pixels; planted faults found in each slot. Disk K
  (`build/bench/i3/K_dump.adf`, z2) captured wrong pixels for x >= 64: unusable.
- **REAL HARDWARE** (the A1200 with the TF1260, 68LC060 revision 4; renders per second):

  | Disk, folder | Run 1 | Run 2 | Run 3 | Run 4 | Dump | busyev |
  |---|---|---|---|---|---|---|
  | K2, `rec/hw/2026-11-23h` | 25.15 | 25.39 | 16.77 | 17.06 | press, tag 2175, buffer B: 0 differing | 0 all runs |
  | K3, `rec/hw/2026-11-24a` | 25.22 | 25.45 | 16.78 | 12.00 (stall) | auto pair 2181 A, 2183 B: 0 differing | 0 all runs |

  The counters: 1,600-6,800 checks per run at each point, 0 busy. As the game runs: CACR $A0008000 (EBC off), PCR
  $04310403, TC $0000C000. K3 run 4 stopped starting renders for about a minute before the run's end, with the
  branch cache off. The blinks the user saw and K3 run 4: [perf4.md](perf4.md) 11.9. No buffer dumped by K2 or
  K3 was wrong; disk K4 caught one (9.8).
- **The forced mode** (`BN_FORCE`, emulated only; `build/perf/i4s3/z_note.md`): `bench.py build --profile fast
  --diag --force TABLE.s` makes forced render j start no earlier than vbl T[j] (the TF1260's tags of every 3rd
  render from disk H; the 2 renders between placed by `SPLIT` even, early or late); the records carry late counts.
  PUAE's a1200_060 (cycle-exact chipset setting; its 68060 is not cycle-exact, timing approximate:
  `tools/amiga/emu.py`) cannot keep the TF1260's schedule with the records on (every render late after the first
  records, also on the model a1200_060x), and a1200_060nce (no cycle-exact chipset) gives differing records read
  as an emulation artefact: not a test of the schedule (perf4.md 11.9).

### 9.8 Disk K4: a press anywhere, the render history, the stall watchdog (the capture that caught the fault)

K3's dump (9.7) with four changes, under the same `build --dump` switch (not committed;
`build/perf/i4s3/k4_note.md`, part "k4b FINAL"):

- **A press anywhere:** every press of the left mouse button, in any of the 4 runs, takes a new pair (the buffer
  on screen at the next render, then the other buffer one render later) and replaces the pair held; the last
  press is what gets saved. Without a press the disk keeps the automatic pair of run 1 (first render with tag >=
  2180); any later press replaces it. Up to 8 triggers are listed in the results; presses within 1 s of a press
  are ignored; presses count at exports only (between runs and in a stalled run nothing is taken).
- **The ring:** the last 256 renders before the pair's second dump, one line each in `bench.py dump`'s output
  (run, tag, buffer, start vbl, chain end vbl, id, blocks, flags): the schedule around the capture.
- **The watchdog:** after 150 ticks (3 s) without a render start inside the measured window, one state dump per
  run (the renderer's variables, 8 samples of beam, DMACONR, INTREQR and INTENAR over one frame, the chain
  builder's variables, the ring). Emulated, proved on a test stall only.
- **Deferred saves:** no floppy access for dumps inside or between runs; everything is written after run 4,
  after the results file. So the `DBS` line always says `saved=0`; the index file (the last one, 192 bytes) has
  the save's outcome. New results lines: `DBH held= triggers= wdumps= ring=`; `DBP r=<run> trig=<1 mouse, 4
  auto> tag= vbl= replaced|HELD` per trigger; `DBW r= vbl= ticks= laststart= rstart=` per watchdog dump.
- **The disk:** `build/bench/i3/K4_dump.adf`, build 56406, sha1 2ed8c707d836... (`bench.py build --profile fast
  --dump`). Emulated proofs (PUAE a1200_060; k4_note k4b.2): 4 runs done, sync never lost and image unchanged in
  all 4, busyev 0; the automatic pair 0 differing pixels; real presses through the emulator's mouse replace the
  pair held; planted pixels found in each slot; the ring agrees with the renderer's own log (16 of 16). Not
  proved: the short-room path, more than one watchdog dump, the power LED's toggle.
- **Running it:** as K3 (9.7), with these differences: press at every blink, in any run; in a stall do nothing
  and let the run end; leave the floppy in until the final screen shows and the drive LED is off (the writing
  after run 4 was about 70 s in PUAE). Offline: `tools/.venv/bin/python tools/build/bench.py dump rec/hw/<date>
  --out rec/hw/<date>/dump --json rec/hw/<date>/dump.json`; exit 1 = a wrong buffer was caught.
- **REAL HARDWARE** (the A1200 with the TF1260, 2026-11-24; `rec/hw/2026-11-24b`, 7 files): 25.22 / 25.42 /
  16.79 / 17.11 renders per second; in all 4 runs sync lost never, image unchanged, renderer, deadline and
  `decmiss` 0, busyev 0; late swaps 1 / 0 / 0 / 1; no watchdog dump (`DBH held=2 triggers=1 wdumps=0
  ring=18144`). One trigger, the user's press at the end of TIME 94: `DBP r=1 trig=1 tag=2173 vbl=2176 HELD`.
  `bench.py dump` (`dump.json`): slot 0, tag 2173, buffer A, x 638: **386 differing pixels**; slot 1, tag 2175,
  buffer B, x 642: 0. All 386 lie in plane 7, window x 88-117, lines 40-56: plane 7 cleared under the mask of
  the timer's "93", at a place the timer never had; the bytes fit the timer's own plane-7 blit with its
  destination 378 bytes off (1 line down, 3 words left). The analysis (`build/perf/i4s3/c1_note.md`) and what
  it led to: [perf4.md](perf4.md) 11.9, "The blinking cells: the cause and the fix".

### 9.9 The race disks RT and RT2 (`build --race`; real hardware only)

A test disk, not a benchmark: it measures whether a chain's blits survive the frame's BLTEN switch. It is the
only regression test for the blinking cells' fault, and it shows the fault on real hardware only: PUAE does not
model it (a BLTEN switch during a blit is a clean pause there), and every emulated run reports nothing. The
test is NOT in the tree's build. Its files are kept in `tools/hwtest/race/` (the `README.md` there: what they
are, their base, how to build them in); they were made against the working tree BEFORE the fix. Since
2026-11-25 the saved `race.diff` and `race.s` are ported to the fixed tree (base: HEAD 4feccdf plus the stock
bundle; c4's failed hold design is stripped from them), and the README has the recipe: the commands from a
scratch copy to the disk, the run and the parse. Fast and chip disks of the ported build (`--race 100
--rpass 1`) ran in PUAE: 8 configurations, 0 events, and `parse.py` reads the result; that proves build, save
and parser only. NOT DONE: any hardware run of the ported build (V0's sensitivity in it is unknown; the
hardware tables below are those of 2026-11-24) and any run of the full-length disk (`--race 1500`: built for the
TF1260 session, not run: `build/perf/i4s3/m3d/RACE_fast.adf`, build 92504, with items 39 + 40, 120 resident bytes
free; run sheet `build/perf/i4s3/m3d/runsheet.md`). The saved `race.s` is
RT2's (8 configurations); RT's 6-configuration version is not saved. Notes: `build/perf/i4s3/c3_note.md`,
`c4_note.md` (V9), `e7_note.md` (the port).

- **What it runs:** rounds of the game's own blit chain (`bq_begin`, `bq_object`, `bq_end`, `bq_submit`,
  `bq_start`: the 8 blocks per object, the checkpoints and the chain end are `src/hal/blit.s`'s, no block is
  built by hand) under the game's display list, into a buffer filled with ones; after each round the CPU
  compares the buffer with the expected picture. Two shapes: the HUD timer's blit, 4 words x 32 lines, as big
  boxes, 3 x 6 on the screen; and many small boxes, 8 x 16 (the "s" rows). The chain's start line and, in every
  later frame of the chain, the line of the CPU's BLTEN set are swept (the latter over lines 2-97, the game's
  tick-end range), so the chains cross the vblank at varying phases.
- **The configurations:** V0 = the game's display list: BLTEN cleared at line 0 and set again by the CPU, by a
  call of the game's own `r_blten`; V7 = blitter DMA never off (the list's first move keeps its place and
  timing, its data is 0); V9 (RT2 only) = c4's hold-and-release design ([perf4.md](perf4.md) 11.9); H0 = the
  CPU only polls while the chain runs; H1 = the CPU also writes chip RAM while the chain runs (16 longs per
  poll). In the ported files of 2026-11-25 the V9 rows run V7's list with the product's `r_blten`: not a test
  of the hold design, kept as a second negative control.
- **What differs from a benchmark run** (c3_note P2 and step 2): no game body, no `r_vertb`, no sound; the CPU
  polls chip RAM while the chain runs; the tick end is a swept line, not a logic tick's length; no call of
  `r_blten` from the VERTB handler; chain buffer 0 only; DMACONR is $03C0 while a chain runs.
- **Running it** (c3_note, the run sheets): the TF1260 in, the floppy NOT write-protected, boot; about 60 s of
  loading, then nothing to press. Each configuration runs 30 s; after each the text screen shows the totals for
  1 s, after a pass's last one for 4 s. RT: six configurations, one pass = 3 min 9 s, 8 passes = 25 min; then
  the disk saves `RESULTnn.TXT` and stops by itself (also at once when a chain does not end). To end earlier
  hold the left mouse button from the pass's last configuration until "Saved: RESULTnn.TXT" shows. Copy the
  file to `rec/hw/<date>/`; offline: `tools/.venv/bin/python tools/hwtest/race/parse.py
  rec/hw/<date>/RESULT*.TXT`.
- **The table** (one row per configuration): rounds; blocks (8 per object and round); displaced = a box found
  at another place than its own (an offsets column says where); missing = a box not drawn; other = any other
  difference; the rate per 1e6 blocks; cross = vblanks crossed by a running chain; /s = crossings per second;
  boff = those crossings at which blitter DMA was found off; the events per plane 0-7. `EV` lines: the first 32
  events; for an "other" event the parser names where its stray zeros lie and the nearest box of the same plane
  ("= object N + 378 bytes"). The `RACE` line: state 2 = finished (3 = a chain did not end), passes, events,
  timeouts, DMACONR while a chain ran.
- **How to read it:** events in the V0 rows and none in the V7 rows = the BLTEN clear at line 0 is the cause.
  In the HUD rows a dropped block is seen only in the 7th repetition, and a displaced block of repetitions 1-6
  is counted as "other" (the parser resolves it). In both runs below "displaced" is 0 in every row: the
  displacements show as "other" events.
- **REAL HARDWARE** (the A1200 with the TF1260, 2026-11-24; both runs: 8 passes, state 2, timeouts 0, DMACONR
  $03C0). RT (`build/bench/i3/RT_race.adf`, build 442308, sha1 35992e9048b9...; `rec/hw/2026-11-24c`), 55
  events:

  | cfg | rounds | blocks | displaced | missing | other | per 1e6 blocks | cross | /s | boff |
  |---|---|---|---|---|---|---|---|---|---|
  | V0H0 | 664 | 669,312 | 0 | 2 | 9 | 16.4 | 8061 | 33.6 | 8061 |
  | V0H1 | 663 | 668,304 | 0 | 0 | 5 | 7.5 | 8096 | 33.7 | 8096 |
  | V7H0 | 754 | 760,032 | 0 | 0 | 0 | 0.0 | 7540 | 31.4 | 0 |
  | V0H0s | 1482 | 1,517,568 | 0 | 26 | 13 | 25.7 | 3072 | 12.8 | 3072 |
  | V0H1s | 1498 | 1,533,952 | 0 | 0 | 0 | 0.0 | 3094 | 12.9 | 3094 |
  | V7H0s | 1549 | 1,586,176 | 0 | 0 | 0 | 0.0 | 2854 | 11.9 | 0 |

  RT2 (`build/bench/i3/RT2_race.adf`, build 603051, sha1 00480a6b3224...; `rec/hw/2026-11-24d`), 37 events:

  | cfg | rounds | blocks | displaced | missing | other | per 1e6 blocks | cross | /s | boff |
  |---|---|---|---|---|---|---|---|---|---|
  | V0H0 | 664 | 669,312 | 0 | 2 | 5 | 10.5 | 8057 | 33.6 | 8057 |
  | V7H0 | 754 | 760,032 | 0 | 0 | 0 | 0.0 | 7539 | 31.4 | 0 |
  | V9H0 | 668 | 673,344 | 0 | 0 | 0 | 0.0 | 8073 | 33.6 | 0 |
  | V9H1 | 665 | 670,320 | 0 | 0 | 0 | 0.0 | 8082 | 33.7 | 0 |
  | V0H0s | 1485 | 1,520,640 | 0 | 20 | 10 | 19.7 | 3068 | 12.8 | 3068 |
  | V7H0s | 1547 | 1,584,128 | 0 | 0 | 0 | 0.0 | 2862 | 11.9 | 0 |
  | V9H0s | 1498 | 1,533,952 | 0 | 0 | 0 | 0.0 | 3090 | 12.9 | 0 |
  | V9H1s | 1496 | 1,531,904 | 0 | 0 | 0 | 0.0 | 3106 | 12.9 | 0 |

  Blitter DMA never off (RT's V7 rows): 2,346,208 blocks, 0 events. The hold-and-release (RT2's V9 rows):
  4,409,520 blocks, 0 events. The game's list (the V0 rows): events in both runs. The 27 logged "other" events (of 42;
  the disk logs 32 events per run) resolve to an object's block plus 340-394 bytes (K4's 378 among them, 9.8) or plus
  0 bytes; the exact hardware behaviour (these offsets, the missing pairs, the stray zeros at offset 0) is not
  determined.
- **Emulated** (PUAE a1200_060): nothing in any configuration (RT's disk, first pass:
  `build/perf/i4s3/c3/run6_rt2/RESULT01.TXT`; RT2's disk, first pass: all 8 rows 0, timeouts 0).
- **Limits:** not built: the block variants V1-V6 and V8, the 3 words x 16 shape, a longer small-shape round
  (its chain spans only 1.4 frames: 13 crossings per second against 34 on the HUD shape). The test overwrites
  display list A's first move, so it cannot catch a regression in the product's own list. Cosmetic: one screen
  line is cut at the right edge; "The next run starts" shows after the save although nothing starts.

### 9.10 Disks F1 and F3: the two fixes on the TF1260 (and F4, F5, C4)

Benchmark disks with the dump on (`build --profile fast --dump`: K4's functions, 9.8), each built from a
scratch copy of the tree with one candidate fix. REAL HARDWARE: the A1200 with the TF1260, 2026-11-24. The
fixes themselves: [perf4.md](perf4.md) 11.9, "The blinking cells: the cause and the fix".

- **F1, the hold design** (`build/bench/i3/F1_fix.adf`, sha1 e04bf6729144..., build 603051: the build id is a
  hash of the sources, so F1 and RT2 show the same one). Emulated (PUAE a1200_060, no press): 4 of 4 runs, 25.68
  / 25.97 / 16.83 / 17.08 renders per second, sync never lost, image unchanged, the automatic pair 0 differing
  pixels. On the TF1260 (`rec/hw/2026-11-24e`, one file, written after run 1 of 4): **nothing rendered**: 0.00
  renders per second, 0 changes in 3601 frames, "blitter per frame 97 %", sync lost never, image unchanged; the
  `DBB` line shows one planning start (p1 = 1) and no chain-end wake (p0 = 0); the watchdog fired (`DBW r=1
  vbl=910 ticks=599 laststart=449 rstart=1`), and its dump was lost in a crash after the save (the crash was
  not looked at). On the screen: blue, with blinking garbage. The blue is the text screen's colour, which stays
  until the first commit (the game's list loads no palette); the garbage is unexplained. The failure was not
  reproduced in PUAE and is not explained (`build/perf/i4s3/c5_note.md`). The design is set aside; its patch
  (`build/perf/i4s3/c4/fix.diff`) is not to be applied.
- **F3, the minimal fix** (`build/bench/i3/F3_min.adf`, sha1 87e319ed3720..., build 68771): `min.diff` alone,
  blitter DMA never switched off, WITHOUT the export hunk that the applied patch `min2.diff` adds. Run on
  2026-11-24 at about 23:40; `rec/hw/2026-11-24f` (8 files). Its four runs against K4's (9.8: the same
  benchmark without a fix):

  | | Disk | Run 1 | Run 2 | Run 3 | Run 4 |
  |---|---|---|---|---|---|
  | renders per second | K4 | 25.22 | 25.42 | 16.79 | 17.11 |
  | | F3 | 25.64 | 25.56 | 17.25 | 17.19 |
  | late swaps | K4 | 1 | 0 | 0 | 1 |
  | | F3 | 20 | 12 | 36 | 32 |
  | overruns | K4 | 0 | 0 | 155 | 144 |
  | | F3 | 0 | 0 | 167 | 162 |

  F3 in all 4 runs: sync lost never, image unchanged, renderer, deadline and `decmiss` 0, busyev 0; no stall,
  no watchdog dump. No press: the automatic pair (`DBP r=1 trig=4 tag=2180 vbl=2184 HELD`; tags 2180 and 2183),
  0 differing pixels in both. **The user saw not one blinking artifact.** The late swaps are the counter's
  over-count with blitter DMA always on (accounting only, from the code; perf4.md 11.9), not late pictures.
  This was ONE hardware session, without the export hunk; F4 below carries the hunk.
- **F4, F5 and C4, the applied tree** (`min2.diff`, with the export hunk; built on 2026-11-25 by
  `build/perf/i4s3/d1/mk.sh`; emulated first, PUAE, headless, `d1/smoke.txt`: all three ran to the end). REAL
  HARDWARE, 2026-11-25, the author's machines:
  - F4 (`build/bench/i3/F4_min2.adf`, build 39434): fast profile, with the dump as F3, on the A1200 with the
    TF1260; `rec/hw/2026-11-25a` (8 files);
  - F5 (`F5_ebc.adf`, build 954813): F4 with the 68060 branch cache left on, on the same machine;
    `rec/hw/2026-11-25b` (7 files);
  - C4 (`C4_chip.adf`, build 39434, the same id as F4's: a hash of the sources): chip profile, on the stock
    A1200; `rec/hw/2026-11-25c` (1 file).

  The figures (`build/perf/i4s3/d1/hw.txt`, made by `d1/hw.sh` from the results files):

  | | Disk | Run 1 | Run 2 | Run 3 | Run 4 |
  |---|---|---|---|---|---|
  | renders per second | F4 | 25.52 | 25.65 | 17.14 | 17.16 |
  | | F5 | 25.77 | 25.81 | 17.48 | 17.45 |
  | | C4 | 11.76 | 11.76 | 6.51 | 6.39 |
  | late swaps | F4 | 26 | 22 | 32 | 31 |
  | | F5 | 7 | 17 | 21 | 38 |
  | | C4 | 105 | 106 | 173 | 162 |
  | overruns | F4 | 0 | 0 | 162 | 162 |
  | | F5 | 0 | 0 | 148 | 162 |
  | | C4 | 0 | 0 | 148 | 146 |
  | Amiga-only overruns | F4 | 3 | 0 | 0 | 0 |
  | | F5 | 2 | 0 | 0 | 0 |
  | | C4 | 0 | 0 | 96 | 122 |
  | deadline hits | F4 | 0 | 0 | 0 | 0 |
  | | F5 | 0 | 0 | 0 | 0 |
  | | C4 | 0 | 0 | 0 | 523 |

  All three disks, in all 4 runs: sync lost never, no stall. F4 and F5: busyev 0; the running CACR $A0008000
  (F4, the branch cache off) and $A0808000 (F5, on) in all 4 runs; no watchdog dump; no press: the automatic
  pair (F4: `DBP r=1 trig=4 tag=2180 vbl=2184 HELD`, tags 2180 and 2183; F5: `vbl=2183`, tags 2180 and 2182),
  0 differing pixels in both dumps of each disk (`bench.py dump`). C4's file has no dump lines. **The author:
  "I haven't seen blinking glitches on any of these runs."** F4 is the first hardware run of the export hunk.
  F5 is the hardware run with the branch cache on and the fix in (perf4.md 11.9, open point 39): no stall, in
  one session. The late swaps come from the over-counting counter (F3 above; open point 62); how many of C4's
  are truly late is not determined. The TF1260 has been taken out of the machine since.
- **C4 against the stock A1200's chip run of 2026-11-23** (9.3: build 282859,
  `build/bench/hw/2026-11-23/RESULT01.TXT`; the author's stock A1200 both times, the same four scenarios and
  windows, one run of each disk). Renders per second:

  | Scenario | 282859, 2026-11-23 | C4, 2026-11-25 | Change |
  |---|---|---|---|
  | run 1, m1_stage1, sequential | 10.41 | 11.76 | +13.0 % |
  | run 2, m1_stage1, overlap | 11.39 | 11.76 | +3.2 % |
  | run 3, duo1_stage1, sequential | 5.75 | 6.51 | +13.2 % |
  | run 4, duo1_stage1, overlap | 6.26 | 6.39 | +2.1 % |

  C4 is faster in all four runs: about +13 % in the sequential runs, +2 to +3 % in the overlap runs; the
  deadline hits of run 4 rise from 220 to 523. The two builds differ by more than min2: between build 282859
  and the applied tree lie the register report of build 965734 (section 0; 965734's chip disk never ran on
  hardware), item 4 step 3 and the benchmark's diagnostic, forced-mode and dump code. The docs state that chip
  builds are unchanged by step 3 ([deferred.md](deferred.md), item 7) and that the debug code, switched off,
  changes nothing ([STATUS.md](STATUS.md), 65); this compare does not separate min2 from the rest, so it is
  the change of the tree since 282859, not a measurement of min2 alone. The author on C4: "2P mode on a stock
  A1200 is still too slow, but that might be matter for later work." (deferred.md, item 69).

### 9.11 Disk C5: the exact late-swap rule, the profile row, two diagnostic records (stock A1200)

A chip disk from the tree of the stock bundle (HEAD 4feccdf plus the bundle of 2026-11-25):
`build/bench/i3/C5_chip.adf`, build 589798, sha1 1b3a9212c45ef3f380d4ae1dee8a705e8b1859ce. It runs the same
four scenarios as C4 (9.10). The two records are there to find why the real stock A1200's front end takes
about 1.4 times the CCK that PUAE counts ([deferred.md](deferred.md), item 69). Figures marked PUAE are
EMULATED (the cycle-exact A1200 model); figures marked REAL HARDWARE are from the author's stock A1200. The
two side by side: `build/perf/i4s3/f1/cmp.txt` (made by `f1/parse.sh` and `f1/cmp.py` from the results
files).

What is new on it, against C4:

- **The exact late-swap rule** (deferred.md, item 62). With blitter DMA always on, the counter (now `RT_LATESEEN`)
  over-counted (9.10). The `.old` branches of `r_vertb` and `r_wswap` no longer compare with `RV_BLTONF`, and
  `r_chkdone`'s `RV_DONEF` has a correction for a pending VERTB; a beam-line test exists under `M2_STRIPE`
  (that branch never ran). Residual by design, as before: in builds without the header WAIT (game, bench) a
  truly late swap first read in the frame of its COP1LC move is not counted. NOT SHOWN: that a truly late
  swap is still counted (no run has one and none could be forced, so an under-count is not excluded).
  The user's decision (2026-11-25, 23:10): the residual stays, the counter is renamed `RT_LATESEEN` (1.1).
- **Row 2 of the screen shows the profile** (item 37): `chip RAM profile` on a chip disk, `fast RAM profile,
  fast cache N` on a fast disk. The results file is unchanged by it.
- **Record 1: the renderer's phase sums and the tile misses, per run.** No timing code was added. The phases
  are the front end's: snap, group, plan (the phase tables' match, dirty, iso and raster), cache, dec (the
  tile decode), mcomp, em23 (their composition and restore blocks), em5.
- **Record 2: the display calibration.** At the end of every run, with the interrupts and the copper off and
  the blitter idle, three loops are timed in the blank lines and in displayed lines: 16 repetitions of 512
  bodies per measure, the minimum kept. `reg` is a register-only body that runs from the 68020's instruction
  cache; `mem` is `reg` plus one long read and one long write of chip RAM per body; `big` is the same
  instructions fetched from chip RAM (a body too large for the cache). A measure that leaves its lines is
  flagged and enters no minimum. Meanwhile the screen shows a garbage picture for about a second (the game's
  display registers with the bitplane pointers running free): that is the calibration, not a crash. In
  PUAE the disk runs 5.5 s longer than disk C_e1 (275 frames; `build/perf/i4s3/e3b_note.md`; no hardware
  timing compared).

**In PUAE** (MEASURED, model a1200; `build/perf/i4s3/e3b_note.md`; the disk run there is byte-identical to
C5): 4 of 4 runs, 14.79 / 14.69 / 8.42 / 8.42 renders per second, each within 1 % of the same tree without
the records; late swaps 0 in all four runs. The game disk is byte-identical with and without the records,
and the parser reads C4's hardware file as before (2,743 keys, none differs). Record 1: the decode costs
1,942 to 1,949 CCK per tile miss in the four runs and is 9.3 / 9.5 / 28.4 / 28.5 % of the front end; the
eight phases sum to 62.6 / 62.5 / 76.9 / 76.8 % of it. NOT RESOLVED: the disk counts 28.0 misses per render
in 2P where the phase tables count 32.0, so compare hardware with the disk's own figures. Record 2, CCK for
512 bodies (the four runs agree within 1 CCK; no measure flagged):

| Loop | Blank lines | Displayed lines | Displayed / blank |
|---|---|---|---|
| `reg` | 1,452 | 1,457 | 1.003 |
| `mem` | 2,663 | 3,245 | 1.219 |
| `big` | 3,950 | 5,014 | 1.269 |

The longest blank measure takes 17.4 of the 50 lines allowed, the longest displayed one 22 of 231.

**On the real stock A1200** (REAL HARDWARE, 2026-11-25, the author's machine, the disk run once;
`rec/hw/2026-11-25d/RESULT01.TXT`: build 589798, checksum good, 4 of 4 runs, sync lost never, 68020). C5 on
hardware beside C4 on hardware (9.10) and C5 in PUAE:

| | | Run 1 | Run 2 | Run 3 | Run 4 |
|---|---|---|---|---|---|
| renders per second | C5, hardware | 11.71 | 11.65 | 6.47 | 6.41 |
| | C4, hardware | 11.76 | 11.76 | 6.52 | 6.39 |
| | C5, PUAE | 14.79 | 14.69 | 8.42 | 8.42 |
| late swaps | C5, hardware | 0 | 0 | 0 | 0 |
| | C4, hardware | 105 | 106 | 173 | 162 |
| | C5, PUAE | 0 | 0 | 0 | 0 |
| overruns | C5, hardware | 0 | 0 | 142 | 150 |
| | C5, PUAE | 0 | 0 | 152 | 151 |
| Amiga-only overruns | C5, hardware | 0 | 0 | 73 | 105 |
| | C4, hardware | 0 | 0 | 96 | 122 |
| | C5, PUAE | 0 | 0 | 39 | 59 |
| deadline hits | C5, hardware | 0 | 0 | 0 | 512 |
| | C5, PUAE | 0 | 0 | 0 | 409 |
| front end, CCK per render | C5, hardware | 141,700 | 142,069 | 270,015 | 272,292 |
| | C5, PUAE | 101,049 | 101,574 | 191,852 | 191,528 |
| | hardware / PUAE | 1.402 | 1.399 | 1.407 | 1.422 |
| blitter phase, CCK | hardware / PUAE | 0.986 | 1.024 | 0.973 | 1.020 |
| tick, CCK | hardware / PUAE | 1.005 | 0.996 | 1.004 | 1.000 |

The table's rates are bench.py parse's (changes / frames x 50, rounded); the disks' display lines truncate (C4 run 3:
6.51 displayed, 6.516 parsed).

**What the author saw:** row 2 of the screen read `chip RAM profile`; the garbage picture for about a second
at the end of each run; no blink; two-player mode just as slow as on C4.

**Late swaps:** 0 in all four runs where C4 read 105 / 106 / 173 / 162, with renders per second within 1 % of
C4's: the exact rule reads on the real 68020 what it reads in PUAE. A 0 cannot tell an exact rule from one
that under-counts, and the control, run since in PUAE (item 62 of [deferred.md](deferred.md), 2026-11-25), shows
that it does under-count: of 83 + 83 swaps planted one frame late it counted 32 + 48, and no unplanted one. A late
swap first read in the frame of its COP1LC move is never counted (the residual, by design), and a natural deadline
miss is INFERRED to fall there always. The 0 therefore says that the over-count is gone, not that no swap is late;
deadline hits remain the measure. The 68060 stays open.

**Record 2 on hardware** (CCK for 512 bodies; the same value in all four runs and in all 16 repetitions, no
measure flagged), beside PUAE on the same disk:

| Loop | Lines | A1200 | PUAE | A1200 / PUAE |
|---|---|---|---|---|
| `reg` | blank | 2,184 | 1,452 | 1.504 |
| | displayed | 2,191 | 1,457 | 1.504 |
| `mem` | blank | 4,226 | 2,663 | 1.587 |
| | displayed | 5,211 | 3,245 | 1.606 |
| `big` | blank | 4,192 | 3,950 | 1.061 |
| | displayed | 5,063 | 5,014 | 1.010 |

Displayed / blank: `reg` 1.003, `mem` 1.233, `big` 1.208 on the A1200; 1.003, 1.219, 1.269 in PUAE.

- **Not display DMA.** Displayed / blank on the real machine is about PUAE's (`reg`; `mem`, 1.233 against
  1.219) or below it (`big`).
- **Instruction timing, the main part.** `reg` runs from the instruction cache without bus access and takes
  17.1 CPU clocks per body where PUAE counts 11.3. The body is shift-heavy (two of its five instructions), so
  1.50 is this body's factor, not one for all register code (record 3, 9.12, asks per instruction kind).
- **Chip-RAM data access, a second part.** `mem` minus `reg` is 3.99 CCK per body for one long read and one
  long write, against PUAE's 2.37: 1.69 times.
- **Code fetched from chip RAM carries no excess.** `big` is within 6 % (blank) and 1 % (displayed) of PUAE.
  The boot calibration (`calmin`: 292 CCK on the A1200, 254 to 255 in PUAE on this disk) is another loop, an
  empty tick through the VERTB handler, and its ratio is not a plain fetch cost.

**Record 1 on hardware**, CCK per render, A1200 / PUAE on the same disk:

| Phase | Run 1 | Run 2 | Run 3 | Run 4 |
|---|---|---|---|---|
| snap | 1.38 | 1.38 | 1.40 | 1.42 |
| group | 1.38 | 1.37 | 1.33 | 1.32 |
| plan | 1.33 | 1.35 | 1.38 | 1.40 |
| cache | 1.43 | 1.43 | 1.44 | 1.48 |
| dec | 1.57 | 1.56 | 1.50 | 1.50 |
| mcomp | 1.58 | 1.60 | 1.60 | 1.61 |
| em23 | 1.50 | 1.52 | 1.39 | 1.41 |
| em5 | 1.23 | 1.22 | 1.18 | 1.24 |
| the eight together | 1.396 | 1.396 | 1.400 | 1.417 |
| decode, CCK per tile miss, A1200 | 2,475.0 | 2,485.5 | 2,528.7 | 2,528.8 |
| decode, CCK per tile miss, PUAE | 1,941.7 | 1,942.4 | 1,945.8 | 1,948.7 |
| tile misses per render, A1200 | 6.0 | 6.1 | 32.3 | 32.3 |
| tile misses per render, PUAE | 4.8 | 5.0 | 28.0 | 28.0 |

The excess is in every phase, not in the decode alone. The eight phases are 62 % of the front end in 1P and
77 % in 2P on both machines; the decode is 30.2 % of the 2P front end on hardware and 28.4 % in PUAE. The
real machine counts more misses per render because it renders fewer frames, so each render covers more
change: compare per miss (1.28 to 1.30), not per render. INFERRED, not measured: the phases lie between the
uncached loop's 1.06 and the cached loops' 1.50 to 1.61 as a mix of the two kinds of code would.

**Result.** The 1.4 is PUAE's 68020 model, which counts too little for code that runs from the instruction
cache and for data moves to and from chip RAM. It is not something the real machine does that the port
could switch off, and no fix in the port's code follows from it; two-player mode stays at 6.4 to 6.5 renders
per second on the stock A1200. PUAE's chip-profile CCK understate the real front end by about 1.4, so its
absolute render rates are too high; gains in percent carry over (a tile miss removed is worth 0.46 % of the
2P render period on both: 2,529 of 548k CCK on hardware, 1,946 of 421k in PUAE).

**Open:** which instruction kinds PUAE under-counts (record 3, 9.12); the 28.0 against 32.0 misses; the fast
disk with the two records builds but has run nowhere, not in PUAE and not on the TF1260.

### 9.12 Record 3 and disk C6: the instruction kinds (stock A1200, 2026-11-25)

**Why.** 9.11's result is that the 1.4 is PUAE's 68020 model. Record 2 has one mixed register body (five
instructions, two of them shifts): its 1.504 cannot say which instruction kinds the real chip runs slower
than PUAE counts, and without that the decode's and mcomp's loops cannot be tuned for the real 68020's
costs. Record 3 times the kinds one by one. It is in the tree since 2026-11-25 (`src/bench/bench.s`:
`bn_ikal`, `bn_ikline`, `bn_iktab` and the kind loops, all under `ifnd FASTPROF`; `tools/build/bench.py`:
the table `IK_KINDS` and the parser's `ikinds`). Disk C6 ran on the stock A1200 on 2026-11-25: its
figures are at the section's end ("Hardware run"); the figures before it are PUAE's.

**What it times.** 23 kinds (the table below). A kind's loop holds 8 bodies, each k times the kind's
instruction, and ends in a `dbf`; it is passed 64 times (512 bodies per measure) and timed by record 2's
routine (`bn_dc1`) in the blank lines only, 4 times, one measure per frame; the minimum is kept. The kind
`body` is record 2's `reg` loop itself, as the control; the other 22 have a loop of their own. Every loop
starts at a multiple of 256 bytes and is at most 120 bytes long, and the timing code lies at offsets 120-255
of its block: a 68020 caches instruction longs by address bits 7-2 (256 bytes), so the timed code never
evicts the loop it times. k is the most that 120 bytes hold, lowered until the kind's time in PUAE times 4
(the kinds PUAE charges 2.1 to 3.2 clocks an instruction: the A1200 took 2 to 6, Hardware run below) or times 2 (the others)
stays under 10,500 CCK of the blank lines' 11,350: `mulu` 1, `rdl` `wrl` `rdw` 4, `mm` 2. A measure that
leaves the blank lines is void: it enters no minimum and sets the kind's bit in the void mask, and the run
goes on.

It is taken at the end of EVERY run, behind record 2 and in the same state (interrupts off, copper off,
blitter idle, no DMACON write): 23 kinds x 4 = 92 measures = 92 frames = 1.84 s per run, 7.4 s over the four
runs (READ from the code; MEASURED in PUAE: the session ends 350 frames = 7.0 s later than C5's, counted in
steps of 25 frames). The garbage picture of 9.11 therefore stays about 2.8 s (48 + 92 frames) at the end of
each run instead of about 1 s. Chip profile only: under `FASTPROF` nothing of record 3 is assembled, because
the fast image and its relocation table have no room for it (the chip image has 1,464 resident bytes free
with record 3, 7,584 without).

**How it is reported.** ONE line per results file, before `#END`, not one per run: `IK n=23 v=<void mask>
c=<23 values>`. n is the number of kinds; v the void bits of all runs or-ed (bit n = kind n of the table); c
per kind, in the table's order, the minimum over the runs done, CCK for 512 bodies (0: no measure of the
kind stayed in the window). The line has no names: order and k are `IK_KINDS` in bench.py, and the parser
refuses a line with another n or another count of values. It is one line because the report buffer has no
room for more: `rpt_c` (`src/hwtest/text.s`) stores at most 12,271 bytes of data and cuts the rest SILENTLY;
the parser then refuses the file ("the data block has no #END (file cut short?)") and nothing on the screen
shows it. Printed per run, record 3 would have needed 792 bytes. With the one line (126 bytes in PUAE, 150
with every value a digit longer) 403 bytes stay free in PUAE and about 170 on the real machine (ESTIMATED
from C5's hardware file, whose data part is 11,951 bytes with 320 free). The silent cut is an open defect
(deferred.md, item 76, found with item 69). Since 2026-12-01 a disk whose data part is longer can be built with
`bench.py build --define BN_DATA2=1`: runs 3 and 4's data lines go to a second buffer and `rpt_c` is not changed
(sections 6.1 and 9.13: the chip disk at `M3_DEBUGPAL` = 0 has 12,969 bytes of data).

**How to read it.** `bench.py parse` (the tree's: the parser before record 3 skips the IK line without a
word) gives `ikinds`: per kind `k`, `cck_min` and `clk_per_ins`, and the list `void`. `clk_per_ins` is
(`cck_min` - the empty loop's) x 4 / (512 x k), CPU clocks per instruction. A kind's factor is its A1200
`cck_min` divided by its PUAE CCK below (same disk, same k). For the register kinds `clk_per_ins` is the
68020's clocks per instruction. For the chip-RAM kinds (`rdl` `wrl` `rdw` `rdbx` `mm` `btst` `rdbp`) use the
CCK ratio: the empty-loop subtraction is not exact there. `body` must equal the runs' smallest `dc_regb_min`
within 1 CCK (`body_minus_regb` 0 on the A1200, 1 in PUAE on C6: `c6hw/cmp.txt`). If v is not 0, the kinds it names left the blank lines in some measure: their minimum
is from the measures that stayed in, 0 if none did, and their k is too high for the machine.

The PUAE reference (MEASURED, model a1200, on C6's bytes; CCK for 512 bodies, in the line's order):

| Kind | Instruction | k | CCK | Clocks per instruction |
|---|---|---|---|---|
| `body` | record 2's `reg` body (the control) | 5 | 1,452 | 2.125 |
| `empty` | the `dbf` alone | 0 | 92 | - |
| `add` | `add.l d0,d1` | 7 | 1,996 | 2.125 |
| `lsr1` | `lsr.l #1,d4` | 7 | 1,996 | 2.125 |
| `lsrw4` | `lsr.w #4,d1` | 7 | 1,995 | 2.124 |
| `rol5` | `rol.l #5,d1` | 7 | 1,996 | 2.125 |
| `lsld` | `lsl.l d4,d1` with d4 = 8 | 7 | 1,998 | 2.127 |
| `swap` | `swap d0` | 7 | 1,995 | 2.124 |
| `mvq` | `moveq #$55,d0` + `move.l d0,d1` (mean of the two) | 6 | 1,724 | 2.125 |
| `andi` | `and.l #$0f0f0f0f,d0` | 2 | 1,660 | 6.125 |
| `mulu` | `mulu.w d4,d1` with d4 = $9e37 | 1 | 2,926 | 22.141 |
| `bra` | `bra.s` taken, over one word | 3 | 908 | 2.125 |
| `bnent` | `bne.s` not taken | 7 | 1,998 | 2.127 |
| `lea` | `lea 4(a1),a1` + `addq.l #4,a1` (mean of the two) | 4 | 1,692 | 3.125 |
| `rdl` | `move.l (a5),d0`, chip RAM | 4 | 4,261 | 8.143 |
| `wrl` | `move.l d0,(a5)`, chip RAM | 4 | 4,259 | 8.139 |
| `rdw` | `move.w (a5),d0`, chip RAM | 4 | 4,261 | 8.143 |
| `rdbx` | `move.b (a5,d1.w),d0`, chip RAM | 3 | 3,201 | 8.096 |
| `mm` | `move.l (a5),(a0)`, chip RAM to chip RAM | 2 | 4,203 | 16.059 |
| `btst` | `btst #1,(a5)`, chip RAM | 3 | 3,201 | 8.096 |
| `eor` | `eor.l d1,d0` (`gfx_decode`'s most frequent) | 7 | 1,995 | 2.124 |
| `addx` | `add.b d1,d1` + `addx.l d0,d0` (`gfx_unzx0`'s bit reader; mean) | 6 | 1,724 | 2.125 |
| `rdbp` | `move.b (a0)+,d1` + `subq.l #1,a0`, chip RAM (`gfx_unzx0`'s byte fetch; mean) | 6 | 3,303 | 4.181 |

PUAE charges every cached register instruction the same 2.125 clocks, the shifts, the rotate and the taken
branch included. That is the model's flaw, and the reason for this record.

**Proofs** (MEASURED in PUAE unless marked; made in a scratch copy whose disk is byte-identical to C6;
`build/perf/i4s3/f2_note.md`):

- The fast disk is untouched: with a fixed build id it is byte-identical with and without record 3 (the
  control: the two chip disks with the same id differ in 12,842 bytes). The game disk is byte-identical too.
- Older results files parse to the same JSON as before: C5's hardware file (2,967 leaves), C4's (2,743) and
  C5's PUAE file (2,786); none differs, none added or lost.
- The four runs are as C5's in PUAE: 14.788 / 14.704 / 8.419 / 8.411 renders per second, all within 0.5 %
  of C5's; record 2 within 1 CCK of C5's in every run; the per-run lines have the same keys as C5's. The
  results file has 139 lines (C5: 138) and 15,210 bytes (C5: 15,022), with the IK line as line 138.
- The parser refuses a damaged file and writes no JSON: the file without its `#END` line, cut inside the IK
  line, cut at 12,000 bytes; an IK line with n=22, with 22 values, with 24 values.
- The loops (from the payload's listing): `bn_ikal` and the 22 kind loops all start at a multiple of 256;
  the longest are 120 bytes (`bnent`, `lsld`). Record 2's routines kept their addresses.
- The forced-void control (`build/perf/i4s3/f2/log/void_apply.out`): a disk whose `mulu` kind overruns the
  window reports `v=1024` (bit 10 = `mulu`) and 0 for `mulu`; the parser gives `void = ['mulu']`; no other
  kind moves by more than 2 CCK, and the session ends with its four runs done.
- READ, not measured: that the loops touch only their two data longs in the run record, and that record 3
  uses saved registers only and writes no custom register. COMPUTED: a kind leaves the window (at least
  11,250 CCK) only above about 12.4 clocks per instruction at k = 7, 14.5 at 6, 21.8 at 4, 29 at 3, 43 at 2
  and 87 at 1 (`mulu`).
- `tools/verify/blten.py` on the tree with record 3: 0 violations.

**Disk C6** = `build/bench/i3/C6_chip.adf`, build 429321, sha1 1a7354e0549a8e4e19e5f9861412c599b42de0eb,
chip profile, built from the tree. Its session is 7.4 s longer than C5's, the garbage picture stays about
2.8 s after each run, the result screens are as C5's. If `bench.py parse` says "no #END" on a results file,
the IK line is the part that was lost: the data part was cut at 12,271 bytes.

**Hardware run** (stock A1200, 2026-11-25; `rec/hw/2026-11-25e/RESULT01.TXT`, 15,451 bytes, 139 lines, the
IK line as line 138, `#END` present, 153 bytes of the report buffer left free (12,118 of 12,271 with the `#END` line;
counted as C5's 320 above); parsed and compared by
`build/perf/i4s3/c6hw/run.sh`, figures in `c6hw/cmp.txt`; all MEASURED). The run repeats C5's (9.11):
renders per second 11.71 / 11.65 / 6.47 / 6.41 (within 0.09 %), late swaps 0 in all four runs, record 2's
six minima identical in all four runs, record 1's phases within 0.6 % (one small phase, `snap` in run 4,
-3.6 %). `body` is 2,184 CCK, record 2's `reg` (`body_minus_regb` 0); no kind is void (v = 0). Factor =
A1200 CCK / PUAE CCK; clocks per instruction as under "How to read it".

| Kind | k | A1200 CCK | PUAE CCK | Factor | Clocks per instruction, A1200 | PUAE |
|---|---|---|---|---|---|---|
| `body` | 5 | 2,184 | 1,452 | 1.504 | 3.202 | 2.125 |
| `empty` | 0 | 135 | 92 | 1.467 | - | - |
| `add` | 7 | 1,930 | 1,996 | 0.967 | 2.003 | 2.125 |
| `lsr1` | 7 | 3,722 | 1,996 | 1.865 | 4.003 | 2.125 |
| `lsrw4` | 7 | 3,722 | 1,995 | 1.866 | 4.003 | 2.124 |
| `rol5` | 7 | 5,515 | 1,996 | 2.763 | 6.004 | 2.125 |
| `lsld` | 7 | 5,515 | 1,998 | 2.760 | 6.004 | 2.127 |
| `swap` | 7 | 3,722 | 1,995 | 1.866 | 4.003 | 2.124 |
| `mvq` | 6 | 1,671 | 1,724 | 0.969 | 2.000 | 2.125 |
| `andi` | 2 | 1,671 | 1,660 | 1.007 | 6.000 | 6.125 |
| `mulu` | 1 | 3,721 | 2,926 | 1.272 | 28.016 | 22.141 |
| `bra` | 3 | 2,439 | 908 | 2.686 | 6.000 | 2.125 |
| `bnent` | 7 | 3,723 | 1,998 | 1.863 | 4.004 | 2.127 |
| `lea` | 4 | 1,671 | 1,692 | 0.988 | 3.000 | 3.125 |
| `rdl` | 4 | 6,291 | 4,261 | 1.476 | 12.023 | 8.143 |
| `wrl` | 4 | 4,154 | 4,259 | 0.975 | 7.850 | 8.139 |
| `rdw` | 4 | 6,291 | 4,261 | 1.476 | 12.023 | 8.143 |
| `rdbx` | 3 | 6,266 | 3,201 | 1.958 | 15.966 | 8.096 |
| `mm` | 2 | 4,154 | 4,203 | 0.988 | 15.699 | 16.059 |
| `btst` | 3 | 4,819 | 3,201 | 1.505 | 12.198 | 8.096 |
| `eor` | 7 | 1,930 | 1,995 | 0.967 | 2.003 | 2.124 |
| `addx` | 6 | 1,671 | 1,724 | 0.969 | 2.000 | 2.125 |
| `rdbp` | 6 | 4,819 | 3,303 | 1.459 | 6.099 | 4.181 |

**What the factors say.**

- As PUAE models them (0.97-1.01): `add`, `eor`, `mvq` and `addx` at 2.0 clocks, `lea` at 3.0, `andi` at
  6.0, the chip-RAM long write `wrl` (2 CCK) and the chip-to-chip move `mm` (4 CCK).
- Slower, register kinds: a shift by a constant (`lsr1`, `lsrw4`: the count does not matter), `swap` and
  the branch not taken (`bnent`) take 4.0 clocks (1.86-1.87); the rotate (`rol5`), the shift by a register
  (`lsld`) and the branch taken (`bra`) take 6.0 (2.69-2.76); `mulu` takes 28.0 against 22.1 (1.27).
- Slower, chip RAM: a read takes 12 clocks, 3 CCK, where PUAE counts 2 CCK (`rdl`, `rdw`, `btst`, `rdbp`:
  1.46-1.51); the indexed byte read `rdbx` takes 16 clocks (1.96). A write takes 2 CCK on both.
- The empty `dbf` loop: 135 against 92 CCK (1.47).
- The control: `body`'s 16.0 clocks are the sum of its five instructions (add 2, rol 6, eor 2, lsr 4, add 2).

So PUAE's a1200 model charges every cached register instruction one flat 2.125 clocks and every chip access
one 2-CCK slot; the real 68EC020 does neither. RECALLED, not looked up: the A1200's clocks are the
cache-case times of Motorola's MC68020 manual.

**For the renderer** (deferred.md, item 69). The front end's 1.40 is its mix of kinds: `em5`, mostly
writes, is at 1.18-1.24; the decode and `mcomp`, which read, branch and shift, are at 1.50-1.61. PUAE cannot
measure a change that trades slow kinds for fast ones (it counts a shift as an add and a taken branch as
one that falls through): such a change is judged by a cost model with the clocks above and by a run on the
real machine, and "gains in percent carry over" (9.11) does not hold for it. Code tuned for the real chip
avoids, in this order: taken branches, rotates and shifts by a register (6 clocks); shifts by a constant,
swaps and untaken branches (4); chip-RAM reads (3 CCK, 4 with an index). It prefers adds, moves,
exclusive-ors and chip-RAM writes. No such pass is made: the estimate is in deferred.md, item 69.

### 9.13 The M3 colour disks BF1, BF0, BC1 and BC0: `M3_DEBUGPAL` 1 against 0 (TF1260 and stock A1200, 2026-12-01)

**Why.** Milestone 3 gives the game its colours ([m3-design.md](m3-design.md)). The build switch
`M3_DEBUGPAL` is 1 by default (the debug palette) and 0 for the game's colours. These disks measure what = 0
costs in renders/s, on both profiles, against = 1 and against the M2 record (disk F6, `rec/hw/2026-11-25f`,
build 27258), and they are the bench disks of the design's hardware runs. Below, "= 1" and "= 0" are
`M3_DEBUGPAL`'s values; runs 1 and 2 are one player (`m1_stage1`: sequential, overlap), runs 3 and 4 two
players (`duo1_stage1`: the same).

**The disks** (`build/bench/i4/`, with `sha256.txt`; a name's 1 or 0 is `M3_DEBUGPAL`):

| Disk | Profile | `M3_DEBUGPAL` | Build | `bench.py build` options |
|---|---|---|---|---|
| `BF1.adf` | fast | 1 | 732588 | `--profile fast` |
| `BF0.adf` | fast | 0 | 972253 | `--profile fast --define M3_DEBUGPAL=0` |
| `BC1.adf` | chip | 1 | 732588 | none |
| `BC0.adf` | chip | 0 | 791448 | `--define M3_DEBUGPAL=0 --define BN_NOIK=1 --define BN_DATA2=1` |

- BF1, BF0 and BC1 are the disks of the tree before the switches `BN_NOIK` and `BN_DATA2` (S3's sources;
  default id 732588 there): the tree with them gives the same bytes with `--build-id 732588`, for BF0 with
  `--build-id 972253` (MEASURED, `cmp`; section 6.1). BC0 needs both switches, and its file has no `IK` line.
- The bench options are F6's: fast cache 2, `FAST_MMU` 1, no dump. `--dump` adds code to the render path
  (`BN_DUMP`) and would break the comparisons. The build ids differ, so the result files tell themselves
  apart (`check.sh` names the disk by its id).
- The playable disks beside them: `PF0`, `PF1` (fast, = 0 and = 1) and `PC0`, `PC1` (chip), byte-identical
  (`cmp`) to S3's accepted playable ADFs (`build/accept/m3s3fast3r`, `m3s3fast3`, `m3s3chip3r`, `m3s3chip3`).

**Emulated (PUAE, MEASURED).** Fast, model a1200_060 (68060 with fast RAM; NOT cycle-exact), renders/s in runs
1 / 2 / 3 / 4: BF1 25.10 / 25.10 / 16.18 / 16.20, BF0 24.91 / 24.90 / 16.09 / 16.08, so = 0 against = 1
is -0.8 / -0.8 / -0.6 / -0.8 %. `RT_LATESEEN` 0 in all 8 runs; overruns 0 / 0 / 155 / 158 and 0 / 0 / 154 / 160
(`build/perf/i4s3/m3s4d_note.md`, step 2). Chip, model a1200 (the stock A1200), BC1 against BC0
(`build/perf/i4s3/m3s4b_note.md`; the files are in `build/perf/i4s3/m3s4b/emu2/`):

| Run | Renders/s, = 1 | Renders/s, = 0 | Change | Front end per render | Blitter phase per render |
|---|---|---|---|---|---|
| 1 (one player, sequential) | 14.607 | 13.705 | -6.2 % | +9.3 % | +2.8 % |
| 2 (one player, overlap) | 14.579 | 13.677 | -6.2 % | +8.7 % | +4.7 % |
| 3 (two players, sequential) | 8.305 | 7.497 | -9.7 % | +10.2 % | +9.7 % |
| 4 (two players, overlap) | 8.240 | 7.474 | -9.3 % | +9.3 % | +11.4 % |

The front end per render goes from 103,123 to 112,674 CCK in run 1. m2phases' saved figures gave -5.7 % (one
player) and -7.1 % (two); the bench gives -6.2 % and -9.7 %. The two switches do not touch the timed path:
at = 1, runs 1 and 3 give the same R and H figures with and without them, except record 2's `dc_*` sums (1 CCK
apart).

**Real hardware (TF1260, 2026-12-01).** The author's A1200 with the TF1260: 68060, fast cache 2, EBC on
(`SYS mmu hal cacr $A0808000`, as on F6). `build/perf/i4s3/m3s4d/check.sh`, given the two folders, finds both
files GOOD: 4 of 4 runs, checksum ok, `#END`.

| Disk | File | Renders/s, runs 1 / 2 / 3 / 4 | Late swaps | Overruns |
|---|---|---|---|---|
| BF1 (= 1) | `rec/hw/2026-12-01a/RESULT01.TXT` | 25.05 / 25.03 / 16.46 / 16.44 | 0 / 0 / 0 / 0 | 0 / 0 / 159 / 158 |
| BF0 (= 0) | `rec/hw/2026-12-01b/RESULT01.TXT` | 24.91 / 24.84 / 16.28 / 16.34 | 0 / 0 / 0 / 0 | 0 / 0 / 159 / 167 |

- **= 0 against = 1:** -0.6 / -0.8 / -1.1 / -0.6 % (PUAE a1200_060: -0.8 / -0.8 / -0.6 / -0.8 %).
- **Real against PUAE** (not cycle-exact): BF1 -0.2 / -0.3 / +1.7 / +1.5 %; BF0 +0.0 / -0.2 / +1.2 / +1.6 %.
- **Against the M2 record F6** (25.83 / 25.87 / 17.48 / 17.47): BF1 -3.0 / -3.2 / -5.8 / -5.9 %,
  BF0 -3.5 / -4.0 / -6.9 / -6.5 %; in PUAE, BF1 against PUAE's F6 run: -3.4 / -3.4 / -5.6 / -5.3 %. The lead's
  attribution, NOT measured apart: S1's accepted allocator cost on fast builds (deferred.md, item 79), by the
  size of S1's m2phases figures (-3.5 / -3.7 / -5.4 %).
- **The playable disks** PF0 (= 0) and PF1 (= 1), played by the author on the same machine: "no
  colour-related issues" on both (the sheet's watch points: the top lines, the fades, one-frame wrong colours
  at bank moves). That session left no notes files (`rec/hw/2026-12-01c` and `d` hold the stock session's
  results, below); whether one disk moved more smoothly than the other was not reported.
- **Not a colour finding:** on a playable disk the author reached stage 2 (past bonus scene 1) and was "hit by
  something invisible": the playable m2 set ends at bonus scene 1, a graphic that is not in the store is
  drawn transparent (counted in `RT_DECMISS`, `src/hal/gfx.s`) and the game's logic runs on ([m2.md](m2.md),
  "Stage 2 in the playable build"; from the docs and the code, not re-run); it stays until per-area loading (M6).
- With this the design's TF1260 list is done ([m3-design.md](m3-design.md), "Hardware runs"): colours right
  from the top line, fades, no one-frame wrong colours (by eye: BF0's two-player runs and PF0), `RT_LATESEEN`
  0, the render rate against the M2 record.

**Real hardware (stock A1200, 2026-12-01).** The author's A1200 with the TF1260 out: 68EC020, 2 MB chip, no
fast RAM (the `SYS` line: `cpu 68020`, `attn $0003`). `build/perf/i4s3/m3s4d/check_stock.sh`, given the two
folders, finds both files GOOD: 4 of 4 runs, checksum ok, `#END`.

| Disk | File | Renders/s, runs 1 / 2 / 3 / 4 | Late swaps | Overruns |
|---|---|---|---|---|
| BC1 (= 1) | `rec/hw/2026-12-01c/RESULT01.TXT` | 11.66 / 11.57 / 6.31 / 6.32 | 0 / 0 / 0 / 0 | 0 / 0 / 141 / 152 |
| BC0 (= 0) | `rec/hw/2026-12-01d/RESULT01.TXT` | 10.69 / 10.65 / 5.89 / 5.88 | 0 / 0 / 0 / 0 | 0 / 0 / 149 / 145 |

- **= 0 against = 1:** -8.3 / -7.9 / -6.7 / -7.1 % (PUAE a1200: -6.2 / -6.2 / -9.7 / -9.3 %): more than PUAE
  with one player, less with two; all within the sheet's limit of 12 %.
- **The sheet's estimates** (EST.: C6's real figures times PUAE's ratio): BC1 11.6 / 11.5 / 6.4 / 6.3, BC0
  10.8 / 10.8 / 5.8 / 5.7: met within 2 %.
- **Real against PUAE:** BC1 -20.2 / -20.7 / -24.0 / -23.3 %, BC0 -22.0 / -22.1 / -21.4 / -21.4 % (the known
  factor: the real stock machine gave 0.76 to 0.79 of PUAE on C6).
- **Against the M2 record on this machine, C6** (`rec/hw/2026-11-25e`: 11.71 / 11.65 / 6.47 / 6.41): BC1
  -0.4 / -0.7 / -2.5 / -1.4 %, BC0 -8.7 / -8.6 / -9.0 / -8.4 %; in PUAE, BC1 against PUAE's C6 run:
  -1.2 / -0.8 / -1.4 / -2.0 %. The lead's attribution for BC1 under C6, NOT measured apart: S3's placement
  (the composed-object ring 357 -> 335 units; deferred.md, item 90).
- **Front end per render** (the files' own means, which the report rounds to 1,000 CCK; script-extracted,
  the lead's reading): BC1 143k / 143k / 279k / 277k, BC0 159k / 159k / 298k / 297k: +11 / +11 / +7 / +7 %.
  PUAE, from the same rounded means: 103k / 103k / 196k / 197k to 113k / 112k / 216k / 216k, +10 / +9 / +10 /
  +10 % (unrounded in the table above). Real against PUAE: 1.38 to 1.42 on both disks (the known ~1.4).
- **Blitter per render** (the same rounded means): BC1 50k / 87k / 55k / 121k, BC0 51k / 91k / 55k / 123k:
  +2 / +5 / 0 / +2 % (PUAE +4 / +6 / +9 / +12 %). PUAE's blitter growth with two players did not show on the
  real machine. Logic per tick: 22k / 22k / 25k / 25k on both disks. Renders in the window: BC1 841 / 834 /
  1,068 / 1,070, BC0 771 / 767 / 999 / 995.
- **`BN_DATA2` on real hardware:** BC0's final file is whole at 16,527 bytes (no `IK` line, by design), past
  `rpt_c`'s cut (12,271 characters per buffer): the second buffer works there. BC1's file is 15,591 bytes,
  with the `IK` line. The files after runs 1 to 3 are still unchecked (deferred.md, item 105).
- **The playable disks** PC0 (= 0) and PC1 (= 1), played by the author on the same machine: "no issues to
  report" on both (no notes file; the sheet asks for notes only if something was seen). Whether one disk
  moved more smoothly than the other was not reported.
- With this the design's hardware list is done on both machines ([m3-design.md](m3-design.md), "Hardware
  runs").

**Open.**

- `BN_DATA2`: the final file, after run 4, is whole in PUAE (parsed) and on the real stock A1200 (BC0, above);
  the files written after runs 1 to 3 are NOT checked (deferred.md, item 105).
- Runs 2 and 4 (overlap) move by up to 0.4 % with the place of the code alone (PUAE a1200 at = 1, run 2:
  14.579 / 14.607 / 14.524 over three layouts of the resident part); runs 1 and 3 do not move at all. To keep
  in mind when BC1 and BC0 are compared.

---------------------------------------------------------------------------------------------------

## 10. Files

| File | What |
|---|---|
| `src/bench/bench.s` | the benchmark: runs, sampler, restart, report, screen; the fast profile's additions under `ifd FASTPROF` (section 6.1) |
| `src/bench/mfm.s` | DF0 track read and write by the hardware |
| `src/bench/ffs.s` | the Fast File System writer |
| `src/bench/osboot.s`, `src/bench/ostool.s` | the AmigaOS test disk: bootblock, the `mbtool` command |
| `src/hal/hal.s` | the `ifd BENCH` hooks (no change to other builds) |
| `src/boot/boot.s` | the `SPLIT_READ` option (no change to other builds); `FAST_ALLOC` for the fast disk (section 6.2), `FAST_ALLOC_MMU` tried first with `--fast-mmu 1` |
| `tools/build/m2.py` | `--include`, `--image-data` (default: nothing, no change to other builds) |
| `tools/build/bench.py` | build (`--profile chip`, the default, or `fast`; `--fast-cache` 0, 1 or 2 and `--fast-mmu` 0 or 1 with `fast`, defaults 2 and 1; `--diag`, section 9.6; `--force` and `--dump`, section 9.7; output by default in `build/bench/i1/`), emulator runs, parse, compare, `diag`, `dump` (section 9.7), AmigaOS tests, test disks |
| `tools/build/benchdiag.py` | `bench.py diag`: reads disk H's records and compares them with MAME's picture (section 9.6; a one-line change for 9.7 not committed) |
| `tools/build/benchdump.py` | `bench.py dump`: reads the dump disks' pairs and compares every pixel with MAME's picture (section 9.7; new, not committed) |
| `src/hal/r_main.s` | `r_export`'s call of `bn_dgrec`, under `ifd BN_DIAG` only (section 9.6); the dump's and the forced mode's hooks, under `ifd BN_DUMP` and `BN_FORCE` (section 9.7; not committed) |
| `tools/amiga/emu.py` | (for this disk) the models a1200_060x (CPU multiplier 24) and a1200_060nce (no cycle-exact chipset), tried for the forced mode (section 9.7; not committed) |
| `tools/amiga/ffs.py` | FFS reader, image writer, checker, validation rebuild |
| `build/bench/i1/verify.sh` | the verification of section 7.1, both disks (`VERIFY_DIR`: the output directory, default `build/bench/i1/verify/`) |
| `build/bench/i2/` | the four disks of build 965734 with their reports (section 0); `verify/`: their emulated verification (`summary.md`) and the 060 baselines (`c0_060`, `c1_060`, `c2_060`) |
| `build/bench/hw/2026-11-23/`, `build/bench/hw/2026-11-23b/` | the real-hardware results of section 9.3, with the outputs of `bench.py parse` and `compare` |
| `build/bench/i3/` | the item 4 step 3 disks of sections 9.5 to 9.7 (A, E, G, H; the dump disks K, K2, K3; `abc/`: B, C, D), each with its report `.json`; `emu_H_*`: H's emulated controls |
| `rec/hw/2026-11-23c/` to `rec/hw/2026-11-23g/` | the real-hardware results of sections 9.5 and 9.6 (A; B, C, D; E; G; H with `diag.json`) |
| `rec/hw/2026-11-23h/`, `rec/hw/2026-11-24a/` | the real-hardware results of section 9.7 (K2; K3, with `bench.py dump`'s output in `dump/`) |
| `rec/hw/2026-11-24b/` to `rec/hw/2026-11-24f/` | the real-hardware results of sections 9.8 to 9.10 (K4 with `dump/` and `dump.json`; RT; RT2; F1; F3 with `dump/` and `dump.json`) |
| `build/bench/i3/` (from 2026-11-24) | also the disks of sections 9.8 to 9.10: `K4_dump.adf`, `RT_race.adf`, `RT2_race.adf`, `F1_fix.adf`, `F3_min.adf`; the disks of the applied tree, built and run on 2026-11-25: `F4_min2.adf`, `F5_ebc.adf`, `C4_chip.adf` |
| `rec/hw/2026-11-25a/` to `rec/hw/2026-11-25c/` | the real-hardware results of section 9.10's disks of the applied tree (F4 and F5, each with `dump/` and `dump.json`; C4) |
| `build/perf/i4s3/d1/` | the builds of F4, F5 and C4 (`mk.sh`, `adf/`; `ebc.diff`: F5's branch cache left on), their PUAE smoke runs (`smoke.txt`) and the hardware figures of section 9.10 (`hw.sh`, `hw.txt`) |
| `tools/hwtest/race/` | the race test of section 9.9 as saved files (`race.s`, `race.diff`, `p3.py`, `parse.py`, `README.md`); not in the build, not committed |
| `build/bench/i4/` | the eight disks of section 9.13 with `sha256.txt`: the benchmark disks `BF1`, `BF0` (fast) and `BC1`, `BC0` (chip), the playable disks `PF0`, `PF1` (fast) and `PC0`, `PC1` (chip); 1 or 0 is `M3_DEBUGPAL` |
| `rec/hw/2026-12-01a/`, `rec/hw/2026-12-01b/` | the real-hardware results of section 9.13 (TF1260: BF1; BF0) |
| `rec/hw/2026-12-01c/`, `rec/hw/2026-12-01d/` | the real-hardware results of section 9.13 (stock A1200: BC1; BC0) |
| `build/perf/i4s3/m3s4d/check.sh` | `bash check.sh DIR...`: checks section 9.13's result files (4 of 4 runs, checksum, `#END`) and names each disk by its build id; `runsheet.md` beside it is that session's sheet |
| `build/perf/i4s3/m3s4d/check_stock.sh` | the stock session's check (BC1, BC0); `runsheet_stock.md` is its sheet |
