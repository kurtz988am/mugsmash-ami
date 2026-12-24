# Milestone 1: MAME reference data and the lockstep check

This file describes the MAME reference for milestone 1:
- the scripted-input scenario format and the scenarios;
- the reference data generated from them (all under `build/m1/`, gitignored);
- the tool that compares an Amiga chip-RAM dump with that data.

All figures were measured on MAME 0.289 (emulated arcade board, 68000 at 12 MHz, 60 Hz).
Nothing in this file is ROM content: it holds only addresses, counts and measurements.

## 1. Definitions

- **vbl**: the number of game vblank bodies ($000102) executed since the game's reset entry.
  - The body that starts when N bodies have already run is "vbl N". The first one, taken right
    after the reset code lowers the interrupt mask, is vbl 0.
  - On MAME a body starts at each read of the level-6 autovector ($000078). On the Amiga the HAL
    counts the bodies it calls (status block +$08).
- **Inputs of vbl N**: the four words IN0-IN3 ($180000-$180007) that the game reads from the
  start of body N until the start of body N+1.
  - Before the first body (boot, DIP reads), the words of vbl 0 apply.
  - This is exactly what the HAL does when it writes $180000-$180007 just before it calls body N,
    and writes the vbl-0 words before it jumps to the reset entry.
- **Dump at vbl N**: the state at the IRQ entry of vbl N, before body N runs.
  - At that point N bodies have run (the status block's +$08 reads N).
  - The Amiga equivalent is a dump taken in the HAL just before it calls body N.
- **Tick**: one pass of main()'s loop. A tick ends when the loop stores 1 to $1C17AC (at
  $001A02); `ticks` counts these stores since reset. Status block +$0C should count the same
  thing.
- **Overrun**: a tick that spans more than one vblank body without being in a scripted wait.

## 2. Scenario format (`tools/scenarios/<name>.json`)

```json
{
 "name": "m1_stage1",
 "description": "free text",
 "dips": "freeplay",
 "end": 4400,
 "events": [
  {"from": 120, "to": 126, "hold": ["1 Player Start"], "note": "free text"},
  {"from": 760, "to": 762, "every": 6, "until": 4360, "hold": ["P1 Button 1"]}
 ]
}
```

- `hold`: MAME input field names, pressed for every vbl with `from <= vbl < to`. Overlapping
  events add up.
- Optional repeat (an extension of the format): `every` P and `until` U repeat the window every P
  vbls while the window's start is below U. `to - from` must be less than P.
- `end`: the vbl at which the reference run stops. It is the last dump.
- `note`: ignored by the tools.

**`dips` presets.** Each preset gives the four idle words (nothing pressed):

| Preset | IN0 | IN1 | IN2 | IN3 | Meaning |
|---|---|---|---|---|---|
| `freeplay` | $FFFF | $EFFF | $DAFF | $FFFF | MAME defaults, except Coinage = Free Play (IN1 $0E00) |
| `default` | $FFFF | $E1FF | $DAFF | $FFFF | all MAME defaults (1 coin, 1 credit) |

- In both presets, Service (IN1 $0100) and Freeze (IN3 $0200) read 1 (off). The other defaults
  are 2 lives, Easy, demo sounds on, and continues allowed.
- With Free Play the game never runs its attract demo. It boots straight to the 1P/2P start
  screen and waits there, so the `default` preset exists only for the demo scenario.
- The HAL needs nothing special for either preset: the DIP words are part of the compiled table.

**Input fields** (port, bit), from MAME's `INPUT_PORTS`. All are active low:

| Port | Bits |
|---|---|
| IN0 | `P1 Right` $0001, `P1 Left` $0002, `P1 Up` $0004, `P1 Down` $0008, `P1 Button 1` $0010, `P1 Button 2` $0020, `P1 Button 3` $0040, `1 Player Start` $0080, `Coin 1` $0100, `Coin 2` $0200 |
| IN1 | `P2 Right` $0001, `P2 Left` $0002, `P2 Up` $0004, `P2 Down` $0008, `P2 Button 1` $0010, `P2 Button 2` $0020, `P2 Button 3` $0040, `2 Players Start` $0080, `Service Mode` $0100 |

The MAME driver checks this layout at every input read. With nothing held, it compares the word
MAME itself would return with the compiled word. All three references had **0 mismatches**
(`inputs_check.txt`).

**Compiling** (`tools/analysis/m1_scenario.py`):

```sh
PY=tools/.venv/bin/python
$PY tools/analysis/m1_scenario.py check   tools/scenarios/m1_stage1.json
$PY tools/analysis/m1_scenario.py asm     tools/scenarios/m1_stage1.json -o build/m1/m1_stage1_inputs.s [--label scenario_inputs]
$PY tools/analysis/m1_scenario.py compile tools/scenarios/m1_stage1.json -o F   # text for the Lua driver
$PY tools/analysis/m1_scenario.py words   tools/scenarios/m1_stage1.json --vbl 800
```

The `asm` output is a vasm table for the HAL:
- one 12-byte record per run of constant words: `dc.l from_vbl` then `dc.w IN0,IN1,IN2,IN3`;
- records are sorted, and each applies until the next record's vbl;
- the first record has from = 0, so it also holds the DIP words to write before the reset entry;
- the table ends with from = $FFFFFFFF, plus `<label>_end_vbl equ <end>`;
- m1_stage1 compiles to 1,204 records (14.4 KB); it assembles with vasm.

Python users can import `m1_scenario.runs(sc)`, `words_at(sc, vbl)` and `load(path)`.

## 3. Scenarios

| Scenario | DIPs | End (vbl) | Content |
|---|---|---|---|
| `m1_attract` | freeplay | 1,800 | no input. Boot, then the start screen with its blinking prompt. Little changes after vbl 10 |
| `m1_demo` | default | 6,000 | no input. The attract cycle (about 5,400 vbl): high-score table, title, story and character screens, the how-to-play demo with two fighters (vbl about 2,040-5,140, sprites only; the scroll registers stay constant), then the second cycle, which uses a different background (area byte $1C0173 = 3 from vbl 5,510) |
| `m1_stage1` | freeplay | 4,400 | start at vbl 120, then stage 1 with 60 s of play (details below) |

**m1_stage1 timeline** (from snapshots, D6/D5 and the CPU accounting):

| vbl | What happens |
|---|---|
| 0-6 | boot: ticks 0 and 1 overrun (bodies 0-3 and 4-6). The screen is black until about vbl 7 |
| 10-119 | 1P/2P start screen (scene code D6 = $01) |
| 120-125 | `1 Player Start` held |
| 120 | D6 becomes $10 (stage 1), D5 = $00, then $10 from vbl 121. Player 1 plays the left character: no separate character selection exists |
| 122-126 | tick 117 overruns (5 bodies): loading for the stage |
| 124 | players-in-game byte $1C01A9 = 1 |
| 323 | D5 = $20 |
| 323-626 | one long tick with scripted waits: map screen (about 180-300), wipe (about 360), stage 1 shown from about 420, walk-in until 626 |
| 626-759 | player controllable, no input |
| 760-4359 | `P1 Right` held, `P1 Button 1` tapped 2 of every 6 vbl. The BG scrolls by 860 px in total by vbl 4,200 (unwrapped). There are long stops while enemies are on screen: 660 px from 2,400 to 3,000, 772 px from 3,300 to 3,900 |
| 4,400 | end (the player is still in play; 4,090 ticks) |

**Choices.**
- Start at vbl 120: the start screen is up from vbl 10, and a press at vbl 200 worked the same.
- Pattern: right held, plus Button 1 tapped 2 of every 6 vbl. It scrolled furthest of four
  patterns tried:

  | Pattern | BG x scroll by vbl 4,500 |
  |---|---|
  | right held, Button 1 tapped 2 of every 6 vbl (chosen) | 891 px |
  | right held, Button 1 tapped 4 of every 16 vbl | 811 px |
  | walk 40 vbl, then punch | 807 px |
  | walk 48 vbl, then kick | stuck at 159 px |

## 4. Reference data (`build/m1/ref/<scenario>/`)

Generate:

```sh
tools/.venv/bin/python tools/analysis/m1_ref.py run tools/scenarios/m1_stage1.json   # about 10-20 s per scenario
tools/.venv/bin/python tools/analysis/m1_ref.py run tools/scenarios/m1_stage1.json --dumps 0,500,501 --out build/m1/ref/x
tools/.venv/bin/python tools/analysis/m1_ref.py post build/m1/ref/m1_stage1          # post-processing only
```

How it runs:
- `run` goes through `tools/mame/run.py`: headless, SDL dummy drivers, `-video none`, no window.
- The Lua driver is `tools/mame/lua/m1_scenario.lua`. It loads `tools/mame/lua/cpu_frames.lua`
  for the per-tick CPU accounting.
- Inputs are forced through a read tap on $180000-$180007, so they don't depend on MAME's
  ioport timing.
- MAME is deterministic. A second stage-1 run, with video, palette and sprite RAM pre-filled
  with $A5, gave the same state from vbl 10 to 4,400.

**Default dump vbls** (`m1_ref.py dumplist END`):
- 0, 1, 2, 3, 10, 30;
- every 60 from 60 to 600;
- every 300 from 900;
- plus `end`.

| Scenario | Dumps |
|---|---|
| m1_attract | 0 1 2 3 10 30 60 120 180 240 300 360 420 480 540 600 900 1200 1500 1800 (20 dumps) |
| m1_demo | the same up to 600, then every 300 from 900 to 6000 (34 dumps) |
| m1_stage1 | the same up to 600, then every 300 from 900 to 4200, plus 4400 (29 dumps) |

**Files**

| File | Content |
|---|---|
| `scenario.json`, `inputs.txt` | the scenario (with `end`) and its compiled input runs |
| `vbl.csv` | one row per vbl (IRQ entry) |
| `ticks.csv` | one row per tick |
| `frames.csv` | per vbl interval [IRQ N, IRQ N+1), cycles by state (busy, IRQ, idle in the main wait, idle in a scripted wait), `lag` = main thread busy at the next IRQ |
| `raw_frames.csv`, `raw_ticks.csv`, `worst.txt`, `meta.txt` | `cpu_frames.lua`'s own outputs (its frame index is the vbl) |
| `timeline.json` | see below |
| `dumps/vNNNNNN.*` | see below |
| `index.json` | the dump list, with `main_busy_at_irq`, `flag_17ac`, `d6`, `has_prev_vram1` |
| `render_check.json` | `tools/assets/ref_render.py` against each dump's snapshot |
| `strays.txt` | writes outside the arcade's RAM/IO map: to ROM, $081000-$081FFF, $083000-$0BFFFF, $0C0008-$0FFFFF, $100600-$13FFFF, $140008-$17FFFF, $180000-$1BFFFF, $1D0000-$1FFFFF, $204000 and up. On the Amiga (Plan A) these would hit chip RAM |
| `inputs_check.txt` | input-tap statistics and layout mismatches |

**`vbl.csv` columns:**
- vbl, MAME frame;
- `ticks` completed so far;
- the input words;
- `flag_17ac`: 1 = main() is idle in its frame wait;
- the RAM bytes $1C0171 (scene), $1C0173 (area) and $1C01A9 (players);
- D6, D5 and SP at the IRQ entry. D6 and D5 at the IRQ entry are only meaningful when main() is
  in its frame wait;
- the effective scroll as last written.

**`ticks.csv` columns:**
- `tick`;
- `vbl`: the body that released this tick (the tick starts right after it);
- `vbl_end`: the interval in which the tick finished;
- `busy_cycles` and `irq_cycles` (68000 cycles at 12 MHz);
- `idle_sec_cycles`: time in scripted "wait N vblanks" loops;
- `nirq`: bodies during the tick;
- `overrun`: more than one body without a scripted wait;
- `nspr`;
- D6 and D5 at the end of the tick, in hex.

**`timeline.json` keys:**
- `d6_d5`: runs of (scene code D6, phase D5) by start vbl, from the ticks, with `scene_names`;
- `ram`: runs of the three scene bytes;
- `markers`: the scenario events;
- `overruns`;
- `secondary_waits`: vbl ranges with scripted waits;
- `bg_scroll_x_unwrapped_every_300`;
- `summary`;
- `d6_mirror`: work-RAM words equal to D6 in every dump. **None was found.** Use D6 from
  `ticks.csv` and the three scene bytes instead.

**Dump files** (`dumps/vNNNNNN.*`, all at the IRQ entry of vbl NNNNNN). The names are those of
`gfx_capture.lua`, so `ref_render.VideoState.load(base)` reads them.

| Suffix | Content |
|---|---|
| `.vram0.bin` | $080000-$080FFF |
| `.vram1.bin` | $082000-$082FFF |
| `.pal.bin` | $100000-$1005FF |
| `.spr.bin` | $200000-$203FFF |
| `.work.bin` | $1C0000-$1CFFFF |
| `.stray.bin` | $083000-$0830CF, as plain RAM would hold it (a write shadow: it is unmapped on MAME) |
| `.vram1_prev.bin` | layer 1 at the IRQ entry of vbl N-1 |
| `.regs.json` | see below |
| `.png` | MAME's snapshot of the frame displayed just before this IRQ |

`.regs.json` holds:
- `regs`: a write shadow of the scroll registers $0C0000-$0C0007;
- the effective scroll `fg_scrollx/fg_scrolly/bg_scrollx/bg_scrolly`, latched as `reg_w` does
  (same semantics as gfx_capture.lua and ref_render.py; not masked to 9 bits);
- `regs2`: a write shadow of $140000-$140007;
- `inputs`: the words of vbl N;
- `d6`, `d5`, `sp`, `flag_17ac` and `ticks`.

**Measured facts from the three references:**
- **Snapshots:** every dump's snapshot is reproduced pixel-exactly by ref_render.py (20/20,
  34/34 and 29/29). The PNG and the dump describe the same displayed frame.
- **Initialisation:** the game initialises video, palette and sprite RAM itself during the boot
  ticks. With all of it pre-filled with $A5, the state still differs at vbl 0-1 but is
  identical from vbl 10 on. So the HAL's initial content of these regions only matters before
  vbl 10. Zero them to match MAME at vbl 0-3.
- **Stray writes:** none in these scenarios. That includes the $083000-$0830CF ones the code map
  found in other runs.
- **Main thread busy at a dump:** only at vbl 0-3 (boot work) in all three.
  All other dumps fall where main() is idle, in its frame wait or in a scripted wait, so they are
  valid lockstep points.
- **Overruns on MAME:**

  | Scenario | Overruns (tick: bodies, vbls) |
  |---|---|
  | m1_attract | tick 0: 4 bodies, vbl 0-3. Tick 1: 3 bodies, 4-6 |
  | m1_stage1 | the same two, plus tick 117: 5 bodies, 122-126 |
  | m1_demo | 2-3 bodies each at vbl 218, 421, 676, 1,078 and 5,883: screen changes. Ticks 0 and 1 are not overruns there: tick 0 is a 47-body scripted wait |

- **Busy cycles per tick** (68000 cycles; one 60 Hz frame is 200,000):

  | Scenario | Ticks counted | p50 | p99 | Max | IRQ body per vbl |
  |---|---|---|---|---|---|
  | m1_stage1, play from vbl 626 | 3,775 | 54,854 | 67,257 | 75,988 (38 % of a frame) | 9,804 (p50), 17,454 (max) |
  | m1_demo | 2,585 | 1,528 | 123,190 | 144,908 | |

  Ticks with overruns or scripted waits are excluded.

## 5. Lockstep tool (`tools/analysis/m1_lockstep.py`)

```sh
PY=tools/.venv/bin/python
$PY tools/amiga/emu.py run --model a1200 --adf build/amiga/m1.adf --seconds 30 --dump build/m1/amiga.chip
$PY tools/analysis/m1_lockstep.py build/m1/amiga.chip build/m1/ref/m1_stage1            # text report
$PY tools/analysis/m1_lockstep.py build/m1/amiga.chip build/m1/ref/m1_stage1 --json
$PY tools/analysis/m1_lockstep.py CHIP REF --align tick | --mame-vbl N | --vbl N | --stack 0x1C3C00-0x1C3FFF
$PY tools/analysis/m1_lockstep.py selftest build/m1/ref/m1_stage1   # plants faults in synthetic dumps
```

How it works:
- It reads the status block at $1FF000: magic 'MUG1', +$08 vbl, +$0C ticks, +$10 bg_shadow
  address, +$14 bg_scroll address, +$18..+$3F crash record (printed raw when non-zero).
- It picks the MAME dump at that vbl, then compares region by region and reports the first
  differing runs (Amiga address, MAME address, both values).
- Exit status: 0 = all strict regions equal, 1 = differences, 2 = usage error or no dump at
  that vbl (it names the nearest dumps and the `--dumps` value to request).

| Region | MAME → Amiga | Size | Kind |
|---|---|---|---|
| fg_vram | $080000 → $080000 | $1000 | strict |
| bg_vram | $082000 → $082000 | $1000 | strict |
| scroll | $0C0000 → $0C0000 | 8 | strict (MAME side: write shadow) |
| palette | $100000 → $100000 | $600 | strict |
| sprites | $200000 → $1D0000 | $4000 | strict (patch A1) |
| workram | $1C0000 → $1C0000 | $10000 | strict, minus the stack window $1C3C00-$1C3FFF. A long that is a sprite-RAM pointer relocated by A1 ($20xxxx on MAME, $1Dxxxx on the Amiga) counts as equal |
| stray | $083000 → $083000 | $D0 | info |
| inputs | $180000 → $180000 | 8 | info (equal if the HAL dumps after writing vbl N's words) |
| renderer | bg_shadow vs layer 1 at vbl N-1; bg_scroll vs MAME's effective BG scroll at vbl N (mod 512) | | info |

The stack window: the deepest stack seen in Phase 0 was $1C3EC8. The window adds room for the
HAL's interrupt frame and register saves, which the game's vblank body extends further.

**Phase warning: vbl alignment needs the same overruns on both machines.**
- Lockstep by vbl holds only if every tick spans the same number of vblank bodies on MAME and on
  the Amiga.
- MAME itself overruns at boot: ticks 0 and 1 take 7 bodies (vbl 0-6). In m1_stage1, tick 117
  also takes 5 bodies (vbl 122-126). An A1200 running the same code at 50 Hz will almost
  certainly take a different number. From then on, the Amiga's tick count at vbl N differs from
  MAME's.
- The tool detects this: it compares the status block's ticks with MAME's ticks at that vbl and
  prints the offset. Once the phase differs, input events land on other ticks, so scripted-input
  runs diverge.
- Two ways to handle it:
  1. **The HAL replicates MAME's body count per overrun tick** (a lockstep build).
     - The `overruns` list in `timeline.json` gives tick, vbl and body count for every MAME
       overrun.
     - The HAL can skip bodies while a tick already has its MAME quota, and run missing bodies
       before releasing the tick.
     - For the boot ticks this is safe in practice: the game initialises everything by vbl 10
       regardless of what the extra bodies saw.
  2. **For the input-free scenarios** (`m1_attract`, `m1_demo`), compare by tick with
     `--align tick`. The tool then uses the first MAME dump with the Amiga's tick count, or names
     the vbl to dump (`m1_ref.py run ... --dumps V`).

**Selftest.**
- It builds a synthetic Amiga image from a reference dump: regions at their Amiga addresses and a
  status block.
- It checks that the tool:
  - picks the right MAME dump;
  - reports identical state as equal;
  - ignores the stack window;
  - accepts a relocated sprite pointer and still finds a wrong one;
  - finds single-byte faults in sprites, work RAM, scroll, palette and both layers.
- It never modifies the reference (it works on a temporary copy). Passes on all three references.

## 6. Tool fixes left over from Phase 0, and the outputs they changed

**`tools/amiga/emu.py`** (replaced atomically: a temp file, then a rename; the API is unchanged):
- `check_hello` no longer raises on a wrong picture. An all-red frame now returns
  `ok: false, error: "expected 8 bars of 16 lines ..."`, where it used to raise IndexError.
- It now requires exactly 8 bars of 16 lines and 15 bands (colours 1-15) of 20 px, and checks
  that the band row is inside the frame.
- `_finish()` calls libc `fflush(NULL)` through ctypes before `os._exit()`, so the core log is
  complete. The logs are now about 8.7 KB each, over the 8 KB stdio buffer.
- `emu.py selftest`: **PASS** on a500, a500c and a1200 (bars 16 lines, bands 20 px; emulated).

**`tools/analysis/code_report.py`:**
- It now appends to `build/code/patches_A.tsv`:
  - the A2 site (category `A2 interrupt mask immediate`, $000186, ext_off 2, ext_len 2);
  - the 95 A3 pattern sites (category `A3 sound pointer load -> A4`: 92; `-> A0`: 3; ext_off 0,
    ext_len 4).
- The columns are unchanged, and running it again replaces these rows.
- `patches_A.tsv`: 14 → 110 rows (11 A1, 1 A2, 95 A3, 3 direct sound-latch writes).
  `report.json` gains `patches_A_added`; nothing else in it changed.

**`tools/analysis/video_blitcost.py`:**
- HUD = sprite indices 550-867 (was 550-749).
- `build/video/blitcost_{full1,bot1p_s1,bot2p_s2}.json` were regenerated:

  | Run | HUD pieces p99/max | World pieces p99 |
  |---|---|---|
  | full1 | 52/56 → 64/72 | 149 → 147 |
  | bot1p_s1 | 48/56 → 58/72 | 133 → 123 |
  | bot2p_s2 | 67/75 → 77/91 | 170 → 169 |

  The world-piece medians move by 0-4. The table in video-profile.md section 3.3 still shows the
  old split.

**`tools/analysis/video_report.py`:**
- Comments only: scene 4 (and area index 2) is the glass elevator.
- The label `stage3_ninja` is kept, because gfx_pack.py and the output file names use it.

**`build/gfx/stats.json`:**
- Regenerated with `gfx_stats.py --used build/gfx/used_gfx_all.json build/video/used_all.json`.
- Sprite tiles in the used subset: 10,050 → 10,475. Unique, exact: 9,007 → 9,357. Unique,
  modulo all flips: 8,880 → 9,223.
- The BG-tile figures are unchanged.
- The contact sheets and usage maps were rewritten by the same run.
