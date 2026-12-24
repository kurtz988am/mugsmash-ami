# The blit race test (saved files; not in the build)

A test disk for REAL HARDWARE. It runs rounds of the game's own blit chain and compares the buffer after every
round, to measure whether a chain's blits survive BLTEN being switched off and on while a blit runs: the fault
behind the blinking cells (`docs/perf4.md` 11.9, "The blinking cells: the cause and the fix"). It is kept because
it is the only regression test for that fault. PUAE does not model the fault (a BLTEN switch during a blit is a
clean pause there): every emulated run reports nothing. What it runs, the table's columns and both hardware
result tables: `docs/bench.md` 9.9 (not repeated here).

## Files
- `race.diff` (1,020 lines, sha1 bf5afc7fe465...): the whole test as one patch against the current tree, paths
  relative to the repository's root (`patch -p0`). Three files: `src/bench/bench.s` (5 hunks, the hooks, all
  inside `ifd BN_RACE` / `ifnd BN_RACE`), `src/bench/race.s` (as a new file, the same bytes as `race.s` here)
  and `tools/build/bench.py` (`--race`, `--rpass`). It does not touch `src/hal/r_main.s`.
- `race.s` (933 lines, sha1 703b691f487e...): the test, ported to the fixed tree on 2026-11-25. 8 configurations:
  V0H0, V7H0, V9H0, V9H1, then the same with the small shape.
- `parse.py`: the results parser (`RESULTnn.TXT` to the table of `docs/bench.md` 9.9). Unchanged.
- `p3.py`: history only. It made RT2's 8 configurations from RT's 6 in the tree that held the hold design. It is
  not part of the recipe and is not to be run on `race.s` here.
- Before the port: `git show 4feccdf:tools/hwtest/race/race.s` (RT2's version, 936 lines) and `.../race.diff`
  (against the tree BEFORE the fix; the 9 hunks of c4's failed hold design in `r_main.s` already stripped).

## Base, and what the port changed
The diff applies to HEAD 4feccdf plus the stock bundle's changes (the working tree of 2026-11-25):
`src/bench/bench.s` sha1 e2884c0514c9..., `tools/build/bench.py` e3384ba2044d..., and it was built with
`src/hal/r_main.s` 127c2443fd8d... (the test calls its `r_blten` and `bq_start` and uses `RV_WAIT`). On a later
tree: `patch -p0 --dry-run` first.

The stripped diff of 2026-11-24 still applied without a reject, but the result did not build. Two causes, both
ported (no new mechanism, and no hold design):
1. `race.s` used the hold design: `RV_RELF` (undefined on the fixed tree) and, for V9, a `COP_END` written over
   the list's last instruction (the hold, which `r_blten` then released). Both are removed. V9's list is now
   V7's, and nothing waits for a release.
2. Fast profile only: the resident area was 388 bytes short ("address space overflow" at `gen/m1data.i` line 65).
   The race build's relocation-table reserve in the `bench.py` hunk is 256 words instead of 512. The table fits
   (`m2.py` checks it); 120 resident bytes are left (fast, --race 1500; a --race 100 build has 124). The chip profile has 3,532 left.

## The configurations on the fixed tree
In every configuration the test itself writes list A's first move and last instruction, then runs rounds.
`s` = the small shape; H1 = the CPU writes chip RAM while the chain runs.

| rows | list A | BLTEN set by | what it is |
|---|---|---|---|
| V0H0, V0H0s | the OLD list: the first move clears BLTEN at line 0 | an inline write | the positive control: the fault's cause. Events are EXPECTED here on real hardware |
| V7H0, V7H0s | the first move clears nothing (as the fixed product's list) | an inline write | the negative control: 0 events |
| V9H0, V9H0s | as V7 | the product's `r_blten` (since the fix: the same write plus bookkeeping) | V7H0 again. As a test of the hold design: NOT APPLICABLE, the design is gone |
| V9H1, V9H1s | as V7 | the product's `r_blten` | the never-off list under CPU chip-RAM writes: 0 events expected. As a test of the hold design: NOT APPLICABLE |

The V9 rows were kept so that the table and `parse.py` stay as RT2's. They cost half of a pass's time and add
one thing V7 does not have (H1).

## Recipe: from a clean tree to the disk
Build in a scratch copy, never in the repository's tree (the test is not part of the product's build).
1. A scratch copy of the working tree: `build/perf/i4s3/e7/tree.sh` is the recipe (rsync with anchored excludes,
   build inputs linked); set its `T` to a new folder. Below, M = the repository, T = the copy.
2. `cd T && patch -p0 < M/tools/hwtest/race/race.diff`: three "patching file" lines, no reject;
   `src/bench/race.s` is created.
3. `cd T && tools/.venv/bin/python tools/build/bench.py build --profile fast --out RACE.adf --race 1500`
   - `--race N` = frames per configuration (1500 = 30 s each, as RT and RT2); `--rpass P` = passes at most
     (default 8). `--profile fast` = as RT and RT2 (the TF1260); `--profile chip` for a machine without fast RAM.
   - The last output line names the ADF, its sha1 and "build"; "resident_bytes_free" is 120 (fast, --race 1500; a --race 100 build has 124) or 3532 (chip).
4. Optional: `tools/.venv/bin/python tools/verify/blten.py` in T says "22 DMACON writes in enforced code ... 0
   violations" (20 without the test: `race.s` adds two SET writes). It does not see V0's clear, which is a
   copper-list word (`move.w #DMAF_BLTEN,MAP_COP_LIST_A+2`), not a DMACON write. That clear belongs to the test
   only.

## The run on the machine (as RT and RT2 ran; not repeated with this build)
- The floppy NOT write-protected; boot; about 60 s of loading, then nothing to press
  (`build/perf/i4s3/c3_note.md`, "RUN SHEET, FINAL DISK").
- One pass = 8 configurations x 30 s, about 4.2 min (PUAE figure for RT2's set); 8 passes, then the disk saves
  `RESULTnn.TXT` and stops by itself. To end earlier hold the left mouse button from the pass's last
  configuration until "Saved: RESULTnn.TXT" shows.
- Copy the file(s) off the floppy to `rec/hw/<date>/`.

## The parse, and what a clean and a faulty result look like
`tools/.venv/bin/python tools/hwtest/race/parse.py rec/hw/<date>/RESULT*.TXT`

Header line: `state=2` (3 = a chain did not end: the test stopped there), `events`, `timeouts`. Then one row per
configuration: rounds, blocks, displaced / missing / other (the three kinds of event), cross = vblanks crossed
by a running chain, boff = those after which blitter DMA was found off.

The fault present (RT2 on the TF1260, `rec/hw/2026-11-24d`, 8 passes): events in the V0 rows only.

    V0H0       664    669312         0       2     5            10.5   8057  33.6   8057
    V7H0       754    760032         0       0     0             0.0   7539  31.4      0
    V0H0s     1485   1520640         0      20    10            19.7   3068  12.8   3068
      EV cfg=V0H0s round=413 obj=63 plane=4 offs=0 w=1 h=8

Reading a hardware run:
- The fix holds: displaced = missing = other = 0 and boff = 0 in all V7 and V9 rows, WHILE the V0 rows show
  events (RT: 55, RT2: 37 in 8 passes) and boff = cross. A run whose V0 rows show nothing says nothing about
  the other rows: the test did not provoke the fault.
- The fault is back in the mechanism: any event in a V7 or V9 row, or boff above 0 there (something switched
  blitter DMA off while a chain ran).
- `state=3` or timeouts above 0: a chain did not end; the run is not a result.

Nothing to see (every PUAE run; this build, fast disk, 1 pass of 2 s per configuration):

    V0H0         6      6048         0       0     0             0.0     66  33.0     66
    V7H0         7      7056         0       0     0             0.0     70  35.0      0
    V9H1         7      7056         0       0     0             0.0     70  35.0      0

## What was tested on 2026-11-25, and what was not
Tested (files in `build/perf/i4s3/e7/`, note `build/perf/i4s3/e7_note.md`):
- The diff, applied to copies of the two base files, gives the built sources byte for byte.
- Both profiles build with `--race 100 --rpass 1` (build 238554): fast sha1 4ccce4444908..., chip 7b3e166f7080....
- PUAE, headless, one pass: the fast disk on `a1200_060` (the image ran from fast RAM, so the smaller
  relocation table worked) and the chip disk on `a1200`. Each: `state=2`, all 8 configurations ran, 0 events, 0
  timeouts; V0 rows boff = cross (the list's clear is in effect), V7 and V9 rows boff = 0; the disk saved
  `RESULT01.TXT` and `parse.py` printed the 8 rows.

NOT tested:
- Nothing on real hardware. 0 events in PUAE prove the build, the save and the parser, nothing about the fault.
- Whether V0 still provokes the fault in this build (the code moved; RT and RT2 are the only evidence).
- A full-length disk (`--race 1500`, 8 passes) was not built or run after the port (only `BN_RACE` differs).
- A chip-profile race disk has never run on a real machine; its pass time on a stock A1200 is unknown.

## Limits (also `docs/bench.md` 9.9, "Limits")
- The test writes list A's first move itself, so it measures the mechanism (clear at line 0 against never
  off), not whether the product's own list still holds the fix. That is `tools/verify/blten.py`'s job.
- The fast build has 120 resident bytes left (--race 1500; a --race 100 build has 124). The next growth of the benchmark or the HAL breaks it with
  "address space overflow" at `m1data.i` line 65 (`build/perf/i4s3/e7/ovf.py` measures by how much). How far
  the 256-word reserve can still shrink is not determined (`m2.py` stops with "the relocation table needs N
  bytes" when it is too small).
- Not built: the block variants V1-V6 and V8, the 3 words x 16 shape, a longer small-shape round (its chain
  spans only 1.4 frames: 13 crossings per second against 34 on the HUD shape).
- In the HUD configurations a dropped block is seen only in the 7th repetition, and a displaced block of
  repetitions 1-6 is counted as "other" (`parse.py` resolves it).
- No emulated test can catch the fault's return.

## The two hardware runs (before the fix; the TF1260, 2026-11-24)
- RT (`rec/hw/2026-11-24c`, build 442308; 6 configurations): 55 events, all in the V0 rows; the V7 rows:
  2,346,208 blocks, 0 events.
- RT2 (`rec/hw/2026-11-24d`, build 603051; built WITH the hold design): 37 events, all in the V0 rows; V7 rows
  0; V9 rows 4,409,520 blocks, 0 events (the hold design's own disk F1 nevertheless rendered nothing:
  `docs/bench.md` 9.10). This folder does not rebuild RT2.
