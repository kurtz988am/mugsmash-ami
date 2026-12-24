# HAL core and build pipeline (M1), blit engine and scheduler (M2)

Status:
- **M1** (sections 1-9): milestone 1 core done (results in section 8), integrated with the BG
  renderer; the milestone report is [m1.md](m1.md).
- **M2 step 2, task T2** (sections 10-14, 2026-11-21): the HAL changes for M2, the blit engine
  (`src/hal/blit.s`), the render loop and scheduler (`src/hal/r_main.s`), the bootblock change
  and the integration of `src/hal/cpu.s`. The sequential baseline is done and checked; the
  overlap mode is built and measured. Design: [m2-design.md](m2-design.md) sections 2, 5, 8
  and 15.

All Amiga figures are **emulated** (PUAE libretro core, WinUAE 5.3.1 based, A1200 model,
cycle-exact mode unless a line names another model), not measured on hardware. Estimates are
marked "(est.)".

Scope: the hardware abstraction layer (HAL) that boots the original, patched 68000 program of
the arcade game on an A1200 (68EC020, AGA, 2 MB chip RAM), and the build pipeline from the
user's ROM files to a bootable ADF. This file holds no ROM content: only addresses, sizes,
counts and measurements.

| File | Purpose |
|---|---|
| `src/hal/hal.s` | HAL core: boot, vector table, unpacking, inputs, VERTB handler, tick hook, measurement. One source for both builds: M1 (`tools/build/m1.py`) and M2 (`tools/build/m2.py`, which defines `M2_BUILD`) |
| `src/hal/cpu.s` | CPU detection and cache setup for 68000-68060 (spike H, [hwtest.md](hwtest.md) section 6); included by the HAL |
| `src/hal/blit.s` | M2: the blit queue `bq_*` (copper chain and direct mode), section 11 |
| `src/hal/r_main.s` | M2: the render loop and scheduler `r_*`, section 12 |
| `src/boot/boot.s` | bootblock (all disks): load, take over the machine, enter the payload |
| `src/hal/nobg.s` | stand-in for the BG renderer (`--no-bg`): same API, no display |
| `src/hal/bg.s` | BG renderer (separate work, docs/bg-renderer.md); included by the HAL |
| `tools/build/m1.py` | build: ROMs -> patched image -> packed blobs -> payload -> ADF |
| `tools/build/m1_patches.tsv` | patch table (addresses and our replacement values) |
| `tools/build/m1run.py` | harness: boot, exact state dumps and screenshots, tick records, per-frame handler log, lockstep, BG pen check, speed and frame-budget reports, MAME interrupt-point capture |
| `tools/build/m1_irqpts.lua` | MAME driver for the interrupt-point capture (runs `tools/mame/lua/m1_scenario.lua` plus two taps) |

## 1. Memory map as built (A1200 chip RAM, Plan A)

| Range | Content | Owner |
|---|---|---|
| $000000-$07FFFF | patched program image, unpacked by the HAL at boot | game |
| $080000-$080FFF | layer 0 (FG) VRAM, written by the game | game |
| $082000-$082FFF | layer 1 (BG) VRAM | game |
| $083000-$0830CF | stray writes of the game's screen copier (unmapped on the arcade) | game |
| $083100-$0BFFFF, $0C0010-$0FFFFF | BG tile store (unpacked blobs) | BG renderer |
| $0C0000-$0C0007 | scroll registers (plain RAM) | game |
| $100000-$1005FF | palette (plain RAM) | game |
| $100600-$1007FF | unused (the bootblock's stack lies below the payload until the HAL moves it) | - |
| $100800-$1xxxxx | payload: HAL code and data (resident, < $140000), then the packed blobs (dead after unpacking) | HAL |
| $140000-$140007 | latch / acknowledge registers (plain RAM, written by the game) | game |
| $140008-$17FFFF, $180008-$1BFFFF | display bitmaps and copper lists | BG renderer |
| $180000-$180007 | input words IN0-IN3, written by the HAL before each vblank body | HAL |
| $1C0000-$1CFFFF | game work RAM; its top is the HAL boot stack until the game's reset | game |
| $1D0000-$1D3FFF | sprite RAM buffer (patch A1) | game |
| $1D4000-$1FEFFF | reserved for M2 | - |
| $1FF000-$1FFFFF | status block (section 4) | HAL |

The vector table (VBR) is 1 KB of HAL data inside the payload. The game runs in supervisor
mode on its own stack ($1C3FF0, set by its reset code); the HAL's interrupt handlers share it.

## 2. Boot sequence

(M1 as built. M2 changes: section 10.)

1. The bootblock (`src/boot/boot.s`) loads the payload with trackdisk.device, takes over the
   machine and enters the payload at $100808 (contract: docs/toolchain.md section 3).
2. `hal_boot`: SR=$2700, stack at $1D0000 (top of the arcade work RAM, unused until the game
   resets). Clears the status block and writes the magic. Fills the 256-entry vector table
   (every vector = crash handler, then: spurious and levels 2, 4-7 = count and return, level 1 =
   SOFTINT for extra vblank bodies, level 3 = VERTB handler; replay builds also route ILLEGAL
   (4) and trace (9) to the breakpoint handlers) and sets VBR. The game uses no TRAP, no other
   vector and no user mode (its only SR writes are the two in its reset code), so no game
   vector is copied; its level-6 vector is not used on the Amiga.
3. Clears the arcade regions the game only writes (VRAM $080000-$083FFF, scroll, palette,
   sprite buffer), so they start at zero like MAME's RAM. The latches at $140000-$140007 are
   cleared after step 4, because the packed blobs may extend over $140000 (the payload may
   reach $1BFFFF at load time; nothing in $140000-$1BFFFF is touched before unpacking ends).
4. Enables VERTB (boot mode: counts frames only) and unpacks every blob of the blob table with
   the Shrinkler decompressor (assembled from `tools/src-ext/shrinkler/decrunchers`, not copied
   into src/): the program image to $000000, then the BG renderer's blobs.
5. Sets CACR = $0009 (68EC020 instruction cache on and cleared; the image is fresh code).
6. Writes the input words for vbl 0 (the game reads its DIP switches during start-up), sets
   POTGO for the second joystick button, sets DMACON master enable, calls `bg_init`.
7. Boot calibration (`--cal-ticks N`, default 16): N+1 empty logic ticks run through the real
   VERTB handler, `bg_frame` and tick hook, with a stand-in vblank body that only decrements
   the main-loop flag. Their busy time is the measurement floor (status +$B4-$C0). Then the
   counters and the tick ring are reset.
8. Debug builds (`--debug-halt`) wait here until the harness releases them.
9. Game mode: optionally waits for beam line `BOOT_LINE`, takes the tick-0 timestamp, raises
   `FORCE_VBL` SOFTINT requests (vblank bodies that run back to back when the game first
   lowers its interrupt mask, see section 6), arms the first breakpoint in replay builds,
   clears D0-D7/A0-A6 (the arcade CPU starts with zero registers), and jumps to the reset
   entry $00011A with SR=$2700. The game sets its own stack, clears its work RAM and lowers
   the mask to 0 (patch A2).

## 3. Patches (`tools/build/m1_patches.tsv`, addresses only)

Applied by `m1.py` to a copy of the 512 KB maincpu region under `build/m1/image.bin`. The ROM
SHA1 check pins the original bytes; `m1.py` also checks each site's operand kind before
patching (sprite-RAM address, SR immediate, or the documented main-loop store).

| Id | Sites (operand at +offset) | New value |
|---|---|---|
| A1 | $0001DC, $00279C, $0027A2, $0028A6, $0040E8, $004182, $0043FC, $0044C2, $00460A, $0058D4, $005982 (4-byte operand at +2) | $1D0000, except $00279C: $1D1FFF |
| A2 | $000186 (2-byte SR immediate at +2) | $2000 (IPL 0) |
| H1 | $001A02 (6-byte main-loop store) | `jsr $10080C` (`hal_tick_end`, which performs the store) |

12 mandatory edits plus the hook; no size change, no relocation.

Step 3 of performance item 2 (2026-11-22) added no patch. It examined the upload hook
(m2-design decision G) and did not adopt it: other game routines write visible entries into
sprite entries 50-349, so the hook alone would not let the snapshot skip any entry (perf2.md
7.3).

**The patch kind `mark`** (performance item 2 step 4, 2026-11-22; perf2.md 7.4) is in the M2
build's list, `tools/build/m2_patches.tsv`: 8 lines, the first game patches since M1. A mark
replaces one 6-byte instruction of a game routine that writes sprite RAM by a `jsr` to a slot
of the **mark vector**: 7 slots of `jmp abs.L` at LOADADDR+20 ($100814, `MAP_MARK_VEC`), which
lie inside `hal_tick_end` behind a short branch. The slot's hook in `hal.s` performs the
replaced instruction and notes what the routine writes, for the sprite snapshot
(spr-renderer.md 2). The upload hook of decision G is adopted in this form: the upload is
marked, not replaced, and sprite RAM stays byte-identical to MAME.

| Site | Slot | Hook | The mark covers |
|---|---:|---|---|
| $0040E8 (the clear routine) | 0 | `hal_mk_clr` | the 8-entry blocks of its range of entries |
| $0044C2 (the metasprite writer) | 1 | `hal_mk_meta` | the blocks of the entries its rows write |
| $00460A (the upload) | 2 | `hal_mk_upl` | the highest entry the uploads touched (`SM_UPMAX`) |
| $0041E6 (the text writer, per entry) | 3 | `hal_mk_txt` | the block of the entry just written |
| $0043FC (the other fixed-slot writer) | 4 | `hal_mk_a1` | everything (`SM_ALL`) |
| $0058D4, $005982 | 5 | `hal_mk_a3` | everything |
| $0027A2 (the fill of the buffer's first half) | 6 | `hal_mk_fill` | everything |

7 of the 8 lines replace `sprbuf` lines, that is, A1 sites; $0041E6 is not an A1 site. The A1
sites $0001DC, $00279C, $0028A6 and $004182 stay as they were: the first two only set the
high-water pointer, the third is the end address of the fill, the fourth the text writer's
base. Build-time checks (`apply_marks` in `m2.py`): a line's value is a slot; the instruction
at the site is the one the slot's hook performs; slots 0-3, whose hooks read their routine's
frame or registers, are used once; every slot is used, or none (M1's list, for which nothing
changes); after assembly each slot of the payload jumps to its hook's symbol; with `--irqpts`
no recorded interrupt point lies strictly inside a replaced instruction. `m2map.py` checks the
vector's address (`MARK_VEC`).

## 4. Status block ($1FF000, 4 KB)

Layout version 2 (M1). M2 builds use version 3: section 10.3.

| Offset | Size | Field |
|---|---|---|
| +$00 | 4 | 'MUG1' |
| +$04 | l | HAL frame count (VERTB since the HAL enabled it, boot included) |
| +$08 | l | vbl: game vblank bodies started since the reset entry (at a halt point: bodies executed) |
| +$0C | l | logic ticks completed (stores of 1 to $1C17AC) |
| +$10 | l | address of the BG renderer's layer-1 VRAM shadow (0 = no renderer) |
| +$14 | l | address of the renderer's effective scroll (word sx, word sy; 0 = none) |
| +$18 | 4 | 'CRSH' after an error exception, else 0 |
| +$1C | l | exception vector number |
| +$20 | l | stacked PC |
| +$24 | l | stacked SR (low word) |
| +$28 | l | fault address (frame format $A/$B) or instruction address (format 2), else 0 |
| +$2C | l | stacked format/vector word |
| +$30 | l | address of the exception frame (SP) |
| +$34 | l | vbl at the crash |
| +$38 | l | HAL frame count at the crash |
| +$3C | l | A0 at the crash |
| +$40 | l | tick records written (record i is in ring slot i mod N) |
| +$44 | l | ring capacity N (240) |
| +$48 | l | ring address ($1FF100) |
| +$4C | l | record size (16) |
| +$50 | l | halt point: the HAL halts before the vblank body when vbl equals this ($FFFFFFFF = never) |
| +$54 | l | halted: the HAL sets 1 while halted; the harness clears it to resume |
| +$58 | l | AttnFlags passed by the bootblock |
| +$5C | l | unexpected interrupts (spurious, levels 2, 4-7) |
| +$60 / +$64 | l | VERTB handler cost: sum / maximum (colour clocks, CCK) |
| +$68 / +$6C | l | game vblank body cost inside the handler: sum / maximum |
| +$70 | l | number of game-mode VERTB handlers measured |
| +$74 / +$78 | l | `bg_frame` cost: sum / maximum |
| +$7C | l | vblank bodies that started while a logic tick was running (overruns) |
| +$80 | l | HAL frame count at the jump to the reset entry (boot + unpack time) |
| +$84 | l | IN0:IN1 last written |
| +$88 | l | IN2:IN3 last written |
| +$8C | l | build flags: bit 0 scenario, 1 BG renderer, 2 debug halt, 3 forced first vblank, 4 lockstep pacing, 5 interrupt-point replay |
| +$90 | l | timestamp (CCK) of the jump to the reset entry |
| +$94 | l | highest beam line seen by the timestamp routine |
| +$98 | l | maximum HAL-own handler cost (handler minus body minus `bg_frame`) |
| +$9C | l | layout version (2) |
| +$A0 | l | pacing builds: ticks that ended later on the Amiga than on the arcade |
| +$A4 | l | pacing builds: first such tick + 1 (0 = none) |
| +$A8 | 3 l | entry times of the first three game vblank handlers, CCK after the reset jump |
| +$B4 | l | boot calibration: empty ticks measured (`--cal-ticks`, default 16) |
| +$B8 / +$BC / +$C0 | l | boot calibration: minimum / maximum / sum of the busy CCK of an empty tick (the measurement floor) |
| +$C4 | l | replay builds: first vbl + 1 at which the interrupt-point replay lost sync (0 = never) |
| +$C8 | l | replay builds: bodies delivered at a breakpoint |
| +$CC | l | replay builds: breakpoint hits that did not match (stepped over) |
| +$D0 | l | replay builds: interrupt-point table entries |
| +$D4 | l | replay builds: Amiga frames minus bodies delivered (signed) |
| +$D8 | l | clock check: timestamps lower than the previous one |
| +$DC | l | clock check: largest such backward step (CCK) |
| +$100 | 240 x 16 | tick ring (below) |

Tick record (written by `hal_tick_end`): +0 tick index, +4 vbl at the tick end, +8 busy CCK
(tick start to tick end minus the interrupt time inside the tick), +12 bits 0-23 interrupt CCK
inside the tick, bits 24-30 number of interrupts inside, bit 31 perturbed (a harness halt
happened inside the tick).

## 5. Inputs

### 5.1 The scripted table (every build; the only source of scenario, timing and bench builds)

The HAL writes $180000-$180007 before every vblank body (and once before the reset entry), from
the input table `scen_table` (records `dc.l from_vbl` / `dc.w IN0,IN1,IN2,IN3`, generated by
`tools/analysis/m1_scenario.py`, format in docs/m1-reference.md).

Where the table lies in the builds of `tools/build/m2.py` (since 2026-11-22, perf2.md 7.4,
"Preparation for step 5"): with the replay tables. When the table and the replay tables all fit
in the HAL region they are resident data there (the playable build, the m1_stage1 and
m1_attract builds). Otherwise, or with `--tables s2`, they lie in store region S2 behind the
store image (label `m2_s2_tables`), the scripted-input table first; S2 is loaded in place, and
the HAL reaches the table by its assembled address as before. `--tables hal` keeps the old
layout, the table in the HAL region; the benchmark disk's builds use it. Until that date the
table always lay in the HAL region (26,424 bytes of it in the duo1_stage1 builds).

- `--scenario F`: the table is the scenario; the joystick is ignored. Inputs of vbl N are the
  words written before body N; this is the semantics of the MAME reference driver.
- No scenario: one record with the DIP preset (`--dips freeplay`, default, or `default`), and
  IN0 comes from the joystick in port 2:

| Amiga | Arcade (IN0, active low) |
|---|---|
| joystick right / left / up / down | P1 Right / Left / Up / Down (bits 0-3) |
| fire (CIA-A PRA bit 7) | P1 Button 1 (bit 4) |
| second button (pin 9, POTINP bit 14) | 1 Player Start (bit 7) |

Service (IN1 $0100) and Freeze (IN3 $0200) always read 1 (off). Coinage is Free Play in the
`freeplay` preset (IN1 = $EFFF), 1 coin 1 credit in `default` (IN1 = $E1FF).

The port-2 table above was the playable build's until M3; since M4 the playable build takes
IN0 / IN1 from 5.2 (the preset record still gives IN2 / IN3 and the presets of IN0 / IN1).

### 5.2 The playable build's input layer (M4; design: [m4-design.md](m4-design.md) 8, 9, 19)

Build rule (m4-design 12.4): all of it sits in `ifeq HAS_SCENARIO` blocks (hal.s 1541-1557 in
`hal_inputs`, 1562 on, 3824 on), so the scenario, timing and bench ADFs stay byte-identical. As
built (READ, hal.s line numbers at S13):
- **Keyboard** (8.3): `hal_lev2` (3830) on vector 26 (set at 775), level 2. A CIA-A SP interrupt:
  read SDR, hold the data line (CRA bit 6 = 1), start timer B one-shot (`KEY_HS` = 64 E ticks,
  about 90 us); the TB interrupt releases the line. The code sets or clears its bit in the bitmap
  at `KEY_BASE` ($00-$67); $F9 / $FA clear it; a code >= $68 down only flags the redefine screen.
  `hal_keyinit` (3884, after the unpacking: 883): state cleared, one polled handshake, ICR mask
  SP + TB, INTENA PORTS.
- **Key sets** (8.4, 8.5; 19 S9, S10): 16 raw codes at `SET_KEYS` (per player R L U D, Buttons
  1-3, Start = IN bits 0-7); defaults `set_dflt` (1578): P1 cursor keys, Right Alt / Right Shift
  / Right Amiga, Return; P2 D A W X, Left Shift / Left Alt / Ctrl, Tab. `hal_keybuild` (3909)
  makes `KEY_INV` (104 b: raw code -> 8p + IN bit) at boot, DEFAULTS and after the redefine
  screen; `key_scan` (3933, every body) turns the bitmap into `KEY_CUR` [p] (last body's:
  `KEY_PRV`). Fixed keys, in a game only, taken after a tick end: P toggles `KEY_PAUSE` (the VERTB
  handler then withholds the body: 3501); Esc while paused clears $1A8 and both state words (quit).
- **Ports** (8.1): `hal_pads` (1590) reads port 2 (JOY1DAT, PRA bit 7, POTINP 14 / 12) = P1 and
  port 1 (JOY0DAT, PRA bit 6, POTINP 10 / 8) = P2 into `SET_RAW` [p] (`pad_read` 1640: bits 0-3
  R L U D, 4 fire, 5 pin 9, 6 pin 5); POTGO $FF00 in every body, the pot bits from ST_VBL =
  `POT_K` (2) on. Port 1 always counts on JOYSTICK (`SET_DEV`+1, default since S9), on AFTER
  JOINING only while P2 is in.
- **CD32 pad** (8.7 reversed by 19 Q7): `pad_cd32` (3238) clocks pin 6 / reads pin 9 in every 8th
  body (every body once found; pin 6 never driven while a stick's fire is down). A pad (`SET_PAD`
  bit p): red / blue / yellow = Buttons 1 / 2 / 3, green = 2 + 3, Play = Start, shoulders nothing.
- **Schemes** (8.6; 19 Q4, after S1, S8): `SET_SCHEME` [p] 1 / 2 / 3 buttons; 3 and a CD32 pad =
  as wired; 1 and 2 through `pad_sch` (3109): the stick picks fire's move at the press; fire held
  `SET_HOLD` (20) bodies = Buttons 2 + 3.
- **IN words** (`pad_player` 1671): the scheme's bits 4-6 and the stick, active low, ANDed with the
  player's keys (`KEY_CUR` bits 0-6) into the preset. Bit 7 only by the Start rule (8.2): while he
  is out (A5+$588+2p = 0 or 4) with a credit (A5+$1A4), a new press of a button or his Start key
  sets a latch that holds Start; an in-game latch lapses after 50 vblanks (S11), the join
  screen's holds until he is in.
- **Flow** (`hal_flow` 1730; 9.1-9.4): FL_ST attract / menu / game, run after the Start rule (the
  press that leaves attract is no Start). On the menu a press does not latch: `hal_menu` (2122)
  reads ports and keys itself (button 2 = back, fresh presses only: 19 S11) and sets the latches
  at the join; the start's hold (`HOLD_T` 50 bodies, 19 S10) ignores input. In a game: the
  continue hurry (a tap of left / right = Button 1 for `HURRY_T` 25 bodies); outside one: the
  DIP words from the settings.

## 6. VERTB handler, tick hook, timing

(M1 as built. M2 adds the renderer calls, the STOP wait in the tick hook and A5 for the body:
section 10.2.)

- **Level 3 (VERTB)**: acknowledge, count the frame, timestamp, halt point (harness), write the
  inputs, count the vbl, then restore the interrupted registers (the body needs the game's
  A5), push a 68020 format-0 frame (SR, PC = `hal_vertb_ret`) and jump to the vblank body
  $000102. Its RTE returns into the HAL, which times the body, calls `bg_frame`, updates the
  statistics and returns with RTE. One body per Amiga frame (50 Hz).
- **Tick hook** (`hal_tick_end` at $10080C, called by patch H1 at the end of each main-loop
  pass): timestamps the tick end, writes the tick record, performs the original store
  `move.w #1,$17AC(a5)` and marks the main loop idle. The tick starts when a vblank body
  clears $1C17AC (the HAL's handler exit time). In M2 builds with marks (section 3;
  `MARK_HOOKS`) `hal_tick_end` branches over the mark vector at $100814 after its first two
  instructions. The mark hooks behind the vector run inside the game's sprite-RAM writers, in
  game-logic time: each performs the replaced instruction, sets its mark, keeps all registers
  and the condition codes and uses up to 22 bytes below the game's stack pointer (the lockstep
  ignores the stack window).
- **Clock**: beam position. `hal_now` returns frames x 71,051 + line x 227 + horizontal
  position, in PAL colour clocks (1 CCK = 1/3,546,895 s = 282 ns = 4 CPU clocks of the
  14.19 MHz 68EC020). It reads VPOSR/VHPOSR twice until both reads are on the same line, and
  counts a pending, unserviced VERTB in the top half of the frame as a new frame. The line
  number changes at horizontal position 2, so positions 0 and 1 still read the previous line
  (measured with a probe on the emulated A1200: the line changes between positions 1 and 2);
  the clock reads again there. At line 0, position below 16, it also reads again (the VERTB
  request may not be visible yet).
  Resolution 1 CCK. PAL frames are 313 lines (the highest line seen is in the status block).
  Each call costs about 100 CCK (two custom-register reads, a 32-bit multiply, status-block
  accesses in chip RAM). The clock checks itself: status +$D8/+$DC count timestamps that
  come out lower than the previous one (section 8.4).
- **Busy time of a tick** = tick end - tick start - time of the interrupt handlers that ran
  inside the tick (measured from each handler's entry timestamp to its exit timestamp).
  - Cycles that the timestamps do not see are charged to the tick: interrupt entry and exit,
    the handler's tail after its exit timestamp, and the hook's call and prologue.
  - The boot calibration measures this floor directly on empty ticks: 177-197 CCK (50-56 us)
    in the runs of section 8. The speed report subtracts it as S_corr.
  - About 30 CCK more per interrupt inside a tick is not measured.
  - In replay builds, frames that arrive during a tick only count the debt. Their few
    instructions are charged to the tick. This only happens in ticks longer than a frame.
  - The tick start is the exit timestamp of the body that releases the main loop. The tick
    end is the hook's timestamp.
- **Forced boot bodies and boot line** (lockstep builds): on the arcade, the vblank IRQ is
  already pending when the reset code lowers the mask at $000186, and the next one follows
  about 1,760 cycles later, so two bodies run back to back at the start of main(). The HAL
  reproduces this with `--force-vbl 2` (two SOFTINT requests, level 1, not counted as frames)
  and fixes the time of the first real vblank after it with `--boot-line` (beam line of the
  reset jump; the reset code takes 39,500 CCK = 11.1 ms on the emulated A1200, so line 61
  puts the first real vblank 78 lines, about 5 ms, after the unmask).
- **Lockstep pacing** (`--pace REF/ticks.csv`, test builds only): ticks 0 and 1 overrun on
  the arcade (2 vblanks each at boot). The hook of tick k arms the main-loop flag only once as
  many bodies have started as at the end of the arcade's tick k (it waits with interrupts
  enabled; the wait is not counted as busy time). Ticks that end later on the Amiga than on
  the arcade are counted in the status block (+$A0). Pacing aligns the tick ends but not the
  points inside a tick where the arcade's vblank bodies land; section 8.2 shows where that
  is not enough.
- **Interrupt-point replay** (`--irqpts CSV`, exact-lockstep test builds):
  - `m1run.py irqpts` runs the scenario on MAME with `tools/build/m1_irqpts.lua`. At every
    level-6 vector fetch it records the stacked PC, D0-D7/A0-A6, the main-loop flag and the
    cycles since the previous body's acknowledge write ($140004).
  - `m1.py` keeps the bodies that did not land in the main loop's frame wait (flag 1 and PC
    $001A08/$001A0C) and compiles them into `irq_table`: vbl, PC (bit 0 = back to back: gap
    under 200 cycles, no main-thread instruction in between), and a register hash
    (h = rol(h,5) + r over D0-D7, A0-A6; sprite-RAM addresses relocated as patch A1 does).
  - When such a body is next, the HAL writes ILLEGAL ($4AFC) at its PC and clears the
    I-cache. The illegal handler restores the word; if the stacked SR has mask 0 and the
    registers hash the same, it runs the body right there (the exception frame serves as the
    interrupt frame). Otherwise it steps the original instruction with T1 and the trace
    handler re-arms. If the main thread already stands at the next body's PC, it first steps
    one instruction (unless back to back), so a loop that returns to the same PC and
    registers is not matched one pass early.
  - All other bodies run only while the main loop waits. A frame that arrives during a tick
    is owed (+$D4) and is paid by a SOFTINT from the tick hook. Bodies delivered ahead of
    the frames make later frames skip.
  - If a tick ends while its breakpoint body is still due, the replay has lost sync: +$C4
    records the vbl and the HAL falls back to normal delivery.
  - Ticks with breakpoint activity are marked perturbed (bit 31 of the tick record); the
    other ticks run undisturbed and are timed as in a normal build.
  - Mark sites (section 3; M2 builds since performance item 2 step 4): a mark replaces one
    instruction, so the arcade has no instruction boundary inside a site, and a recorded point
    can lie at a site but not in it (`m2.py` checks this). A point at a site works as before:
    the ILLEGAL goes over the call's opcode, and a miss steps the call. Breakpoints exist only
    at game addresses, so no replayed body starts while a hook runs, and the hooks keep the
    registers, which hash as on the arcade. The six captures have no point at or in a site.

## 7. Build and run

```sh
PY=tools/.venv/bin/python
# playable build (joystick in port 2, Free Play, BG renderer if src/hal/bg.s exists)
$PY tools/build/m1.py                       # -> build/m1/mugsmash-m1.adf (+ .json report)
$PY tools/build/m1.py --no-bg --dips default --out build/m1/mugsmash-m1-nobg.adf

# exact lockstep (interrupt-point replay): capture on MAME, build, run with dumps, compare
$PY tools/build/m1run.py irqpts --scenario tools/scenarios/m1_demo.json     # -> build/m1/irqpts/m1_demo/
$PY tools/build/m1.py --no-bg --debug-halt --scenario tools/scenarios/m1_demo.json \
    --irqpts build/m1/irqpts/m1_demo/irqpts.csv --out build/m1/exact_m1_demo.adf
$PY tools/build/m1run.py run --adf build/m1/exact_m1_demo.adf --frames 24000 --turbo \
    --out build/m1/core/exact_m1_demo --dump-vbl 0,1,2,3,10,30,60,120-600/60,900-6000/300
$PY tools/build/m1run.py lockstep --run build/m1/core/exact_m1_demo --ref build/m1/ref/m1_demo

# speed factor: the same replay build without --debug-halt and without dumps
$PY tools/build/m1.py --no-bg --scenario tools/scenarios/m1_demo.json \
    --irqpts build/m1/irqpts/m1_demo/irqpts.csv --out build/m1/time_m1_demo.adf
$PY tools/build/m1run.py run --adf build/m1/time_m1_demo.adf --frames 30000 --until-vbl 6001 --turbo \
    --out build/m1/core/time_m1_demo
$PY tools/build/m1run.py speed --run build/m1/core/time_m1_demo --mame build/m1/ref/m1_demo/ticks.csv

# older paced lockstep (tick ends aligned, interrupt points not)
$PY tools/build/m1.py --no-bg --debug-halt --scenario tools/scenarios/m1_attract.json \
    --pace build/m1/ref/m1_attract_3600/ticks.csv --out build/m1/lock_attract.adf
```

- More harness options (m1.md section 2):
  - `run --dump-png` also saves the frame shown before each dump (`chip_vNNNNNN.png`);
  - `run --frame-log` writes `frames.csv` (the handler counters of the status block after
    every frame);
  - `run --final-dump` writes `chip_final.bin`;
  - `bgcheck --run DIR [--ref REF]` checks every dump's screenshot against the renderer's
    exported state and MAME's layer 1 (`bgcheck.json`);
  - `budget --run DIR [--from-vbl V --to-vbl V]` reports the CPU load per frame, handler plus
    tick busy time (`budget.json`).
- The build report (`<adf>.json`) lists the HAL symbols plus `bg_init`, `bg_frame`,
  `bg_shadow`, `bg_shadow_prev`, `bg_scroll` and `bg_stats`.
- `--turbo` sets PUAE's floppy speed to turbo. Only the boot load is faster; the
  measurements start after it. `tools/amiga/m2play.py --boot-time --adf X.adf` measures the
  boot itself at the drive's own speed ([perf2.md](perf2.md) section 6.4).
- The MAME references come from `tools/analysis/m1_ref.py` (docs/m1-reference.md).
  `build/m1/ref/m1_attract_3600` is m1_attract run to vbl 3,600:
  `m1_ref.py run tools/scenarios/m1_attract.json --end 3600 --out build/m1/ref/m1_attract_3600`.
- Replay builds run slower than real time in ticks that hold breakpoints (each miss costs an
  illegal and a trace exception), so give them more frames, or use `--until-vbl`.

## 8. Emulated results

All Amiga figures: PUAE (WinUAE 5.3.1 based) libretro core, model A1200, cycle-exact,
68EC020 at 14.19 MHz with chip RAM only. All MAME figures: MAME 0.289. Run directories are
under `build/m1/core/` (gitignored).

### 8.1 Boot

- Every build boots and runs. No crash, no unexpected interrupt (status +$5C = 0).
- Unpacking (Shrinkler level 1, raw data, decompressor in chip RAM):
  - program image 524,288 -> 127,222 bytes: 517 frames, 10.3 s;
  - with the two BG blobs (249,536 + 173,824 -> 65,692 + 51,372 bytes): 960 frames, 19.2 s.
  - Shrinkler was chosen for disk space. ZX0 would unpack several times faster; see the open
    points in section 9.
- Payload: 130,744 bytes without the renderer ($100800-$1206B7), 249,232 with it. The
  resident HAL (code, data, vector table, generated tables) ends at $1015C0 in the playable
  no-renderer build and at $101B48 with the renderer. Replay builds add the interrupt-point
  table: up to 41 KB (m1_demo).
- The playable build shows the start screen's BG layer in the fixed grey palette
  (`build/m1/core/play_bg/end.png`).

### 8.2 Lockstep with MAME

State compared at the IRQ entry of vbl N on MAME and just before the HAL calls body N on
the Amiga, with `tools/analysis/m1_lockstep.py` (strict regions: both VRAM layers, scroll,
palette, sprite buffer, work RAM minus the stack window).

| Scenario (inputs) | Build | Dumps compared | Equal | Breakpoint bodies / misses |
|---|---|---|---|---|
| m1_attract (Free Play, no input), to vbl 1,800 | replay | 20 | 20 | 6 / 477 |
| m1_attract, to vbl 3,600 (reference `m1_attract_3600`) | replay | 26 | 26 | 6 / 477 |
| m1_demo (default DIPs, no input: the full attract cycle with the demo fight), to vbl 6,000 | replay | 34 | 34 | 3,404 / 27,315 |
| m1_stage1 (scripted start and play), to vbl 4,400 | replay | 29 | 29 | 312 / 11,023 |
| m1_attract, to vbl 3,600 | paced | 26 | 24 (all idle points from vbl 10) | - |
| m1_demo, to vbl 6,000 | paced | 34 | 13 (first difference at vbl 900) | - |

- **Replay builds: every dump is identical**, including vbl 0-3, where the main thread is in
  the middle of its boot work. No replay lost sync (status +$C4 = 0).
- **Paced builds** (tick ends aligned, interrupt points not): Free Play attract is identical
  at every idle point. vbl 2 and 3 differ because the boot bodies land elsewhere in the
  boot code.
- **Diagnosis of the paced m1_demo difference.** The first difference is one work-RAM word,
  the timer at $1C17B0, 2 lower on the Amiga at vbl 900.
  - Tick 627 starts at vbl 676 (a screen change). On MAME it takes 3 bodies: bodies 677 and
    678 interrupt it.
  - The timer store of $C8 comes after those two bodies on MAME: it lands in interval 678,
    measured with `m1run.py irqpts --watch 1C17B0`.
  - On the Amiga the whole tick takes 13 ms, so the store comes first and the two bodies then
    count the timer down. The attract sequence advances 2 vbl early, and the tick phase
    drifts from there (6 ticks by vbl 1,800).
  - This is a timing difference of the interleaving, not a HAL defect. The replay builds
    remove it.
- **Reference artefact.** In m1_stage1 the Amiga's tick count is 1 lower than the
  reference's from vbl 540 on, with identical state. The stage-entry code loads the main-loop
  word $1C17AC with a 100-vbl countdown. The reference counts every write of the value 1 to
  that word as a tick, so it counts the step from 2 to 1 as well. The counter is the write tap
  in `tools/mame/lua/m1_scenario.lua`; `cpu_frames.lua`'s `ticks.csv`, used for S, counts only
  while the main thread is busy and is aligned 1:1 with the Amiga.
- **Matching needs the timer block.** With the registers alone, the stage walk-in loop
  (registers constant, state in memory) matched one pass early (first difference at vbl 600).
  So did the demo fight's frame wait (vbl 2,100). Adding the 16 timer words to the hash, and
  the step-first rule for a repeated PC, fixed both.

### 8.3 CPU speed factor S

S = (arcade busy time of a tick) / (Amiga busy time of the same tick). Arcade: `busy_cycles`
of the MAME reference `ticks.csv` / 12 MHz. Amiga: the tick record's busy CCK / 3,546,895 Hz.

- **Timing runs** are replay builds without halts or dumps, so every tick does exactly the
  arcade's work, run to the scenario end (`--until-vbl`).
- **Pairing**: by the vbl interval in which each tick ends.
- **Ticks used**: tick > 0, no scripted wait on MAME, and no breakpoint inside the tick.
- **S_corr** subtracts the boot-calibrated empty-tick floor: 178-185 CCK (50-52 us) in these
  runs (194 CCK in the playable build). This is HAL cost inside the measured interval: the handler's exit after its
  timestamp, the hook's entry before its timestamp, and the clock read. S_corr slightly
  overstates S for the smallest ticks, because the floor also contains a few loop
  instructions that the game's own loop replaces.

| Scenario | Ticks used | S min | S median | S p95 | S max | S weighted | S_corr median | Amiga busy median / max |
|---|---|---|---|---|---|---|---|---|
| m1_stage1 gameplay (vbl 760-4,360), no renderer | 3,601 | 1.07 | **1.16** | 1.20 | 1.26 | 1.16 | 1.17 | 3.95 / 5.12 ms (19.7 / 25.6 % of a 50 Hz frame) |
| same, ticks >= 50,000 arcade cycles | 2,215 | 1.07 | 1.16 | 1.19 | 1.26 | | 1.17 | |
| m1_stage1 gameplay (vbl 760-4,360), BG renderer running | 3,601 | 1.01 | **1.10** | 1.14 | 1.22 | 1.09 | 1.11 | 4.18 / 5.44 ms (20.9 / 27.2 %) |
| same, ticks >= 50,000 arcade cycles | 2,215 | 1.01 | 1.09 | 1.13 | 1.19 | | 1.11 | |
| m1_stage1 whole run (vbl 3-4,400), no renderer | 4,085 | 0.59 | 1.15 | 1.20 | 1.79 | 1.15 | 1.17 | 3.83 / 5.12 ms |
| m1_stage1 whole run (vbl 3-4,400), BG renderer running | 4,085 | 0.58 | 1.10 | 1.14 | 1.80 | 1.09 | 1.11 | 4.04 / 5.44 ms |
| m1_demo (attract cycle), no renderer (core build) | 2,584 | 0.70 | 0.71 | 1.17 | 2.91 | 1.42 | 0.99 | 0.18 / 4.26 ms |
| same, ticks >= 50,000 arcade cycles | 93 | 1.61 | 2.52 | 2.66 | 2.91 | | 2.59 | |
| m1_attract (Free Play start screen), no renderer (core build) | 1,793 | 0.72 | 0.73 | 1.23 | 1.30 | 0.92 | 1.04 | 0.17 / 0.66 ms |

The whole-run rows include the start screen, the map and the walk-in, which supply their
extreme values. The demo and attract rows come from the core's builds without the renderer;
the BG-build figures for them are in m1.md section 4.1.

- **Gameplay**: the emulated A1200 runs the original code about 1.15x as fast as the arcade's
  68000. With the renderer's bitplane and blitter DMA on the chip bus, the factor is 1.10x.
  - The spread is narrow: p95/median = 1.04.
  - The worst gameplay tick is 5.1 ms (5.4 ms with the renderer), a quarter of a 50 Hz frame.
  - On MAME the same tick is 6.3 ms.
- **Attract**:
  - Ticks of about 1,500 arcade cycles (0.13 ms) take 0.17-0.18 ms here (S about 0.72). Most
    of that is fixed cost (corrected, S is about 0.99-1.04).
  - The large screen-building ticks (123,000 arcade cycles) run 2.5x faster: their tight
    loops fit the 68EC020's instruction cache.
- **Per tick**: `build/m1/core/time_<scenario>/speed.csv` holds both machines' busy time and
  S for every tick.

### 8.4 HAL cost per vblank

| Build | Whole handler mean | Game body mean | `bg_frame` mean / max | HAL own mean / max |
|---|---|---|---|---|
| playable, no renderer (Free Play start screen) | 1,129 CCK (318 us) | 671 CCK | 141 CCK (stub: mostly the two clock reads) | 317 CCK, 89 us / 90 us |
| playable, BG renderer | 6,734 CCK (1.90 ms) | 677 CCK | 5,732 / 21,609 CCK (1.62 / 6.1 ms) | 325 CCK, 92 us / 92 us |
| m1_stage1 replay timing, no renderer | 2,467 CCK (0.70 ms) | 2,058 CCK | 147 CCK | 262 CCK, 74 us / 77 us |

- The HAL's own part (acknowledge, input words, counters, frame and replay bookkeeping) is
  0.4-0.5 % of a 50 Hz frame.
- Most of it is the four clock reads of the measurement, at about 100 CCK each. A build
  without measurement would drop them.
- **Clock check** (status +$D8): in an earlier version the clock took the line number from
  horizontal positions 0-1, where it is still the previous line. That version stepped back
  up to 844 times per non-halting run, by at most 98 CCK. Since the fix (section 6), every
  non-halting run has 0 backward steps. Runs with harness halts show 1, of 170-190 CCK, at
  the boot halt. Their timing is not used.
- **Bodies per frame**: the game's vblank body runs exactly once per Amiga frame in normal
  builds. For example, the playable no-renderer run measured 1,379 handlers for 1,380 bodies
  started; the difference is the body that was running at the end.

## 9. Open points

The milestone-level open issues (display latency, chip RAM, S under blitter load) are in
m1.md section 6.

- **Boot time**: Shrinkler takes 10 s for the image (19 s with the BG blobs) on the
  emulated A1200. Unpacking with ZX0, or unpacking only the BG blobs that a stage needs,
  would cut this. Disk space is not short at this stage.
- **MAME reference tick count**: it also counts the timer step 2->1 of $1C17AC (section 8.2).
  A tick definition based on the PC of the store ($001A02) would fix it.
- **Replay builds are slow in breakpoint ticks.** For example, m1_demo takes 6,683 frames
  for 6,001 vbl. That is fine for tests; a misses-per-PC counter would show where the time
  goes.

---------------------------------------------------------------------------------------------------

## 10. M2: the HAL changes (task T2)

Terms used in sections 10-14:
- **Chain**: the copper program that runs one render's blits; **block**: the copper
  instructions of one blit; **checkpoint**: the block's last instruction, `MOVE COP2LCL` = the
  next block, where a copper restart at the next vblank resumes.
- **Render**: drawing one snapshot of the game state into the back buffer; **commit**: making a
  finished render the one the export block reports as shown.
- **Shown-buffer bit**: an INTREQ bit that display list B sets and list A clears at line 0, so
  the CPU can tell which buffer the copper shows (the CPU cannot read COP1LC).
- **CCK**: PAL colour clock (1/3,546,895 s); a 50 Hz frame is 71,051 CCK.
- **S**: arcade busy time / Amiga busy time of the same logic tick (section 8.3).

### 10.1 One source, two builds

`hal.s` assembles either way. `tools/build/m2.py` writes `M2_BUILD = 1` into the generated
`m1cfg.i`; `tools/build/m1.py` does not. The M2 path:
- takes the game and HAL constants from the generated chip-RAM map `m2map.i` (fast-RAM
  readiness, m2-design 15.3): `LOADADDR`, `BOOT_STACK`, `STATUS`, `SPRBUF`, `GAME_RESET` and
  `GAME_VBLANK` (image base + $11A / + $102), `GAME_WRAM`, `GAME_TICKFLAG`, and the arcade
  pages it clears at boot (VRAM, scroll, palette, latch) and the input page;
- calls `r_init`, `r_vertb`, `r_tickend` (section 12) instead of `bg_init` and `bg_frame`;
- uses status block layout 3 (10.3).

Changes in both paths:
- `src/hal/cpu.s` is integrated as [hwtest.md](hwtest.md) 6.3 describes, with one change of
  order (resume pass, 13.8): `cpu_detect` and `cpu_setup(CPUF_SUPER)` without a fast window
  (instruction and 68060 branch caches on, no data cache, superscalar dispatch on a 68060) run
  right after the vector table is set, **before** the unpacking, and `cpu_flush` after it (the
  image is code just written). So the decompressor runs with the instruction cache on also on a
  68040/68060, where the bootblock turns every cache off (on a 68020/68030 its CACR $0809 already
  has the instruction cache on). Nothing cpu.s uses lies where the unpacking writes: its state
  is in the HAL's data, its probe handlers go through `hal_vectors`. `hal_icflush` is
  `cpu_flush`; the crash record takes the fault address from 68060 format 4 (+8) and 68040
  format 7 (+$14) frames too.
- **STOP in the tick hook.** `hal_tick_end` no longer returns to the game's own frame-wait
  loop: it waits for the releasing vblank body itself, with `STOP #$2000`. The flag test and
  the STOP are atomic (the test runs at mask 7, and STOP lowers the mask and sleeps in one
  instruction), so a VERTB between them is taken by the STOP and never missed. The CPU is off
  the chip bus while it waits.
- **Double beam reads** at the three places that read VPOSR once (the boot line wait, the
  halt line and the resume line of the harness halt), with the macro `HAL_BEAM`.
- `IRQ_TIMEOUT` = 20,000 frames (M1: 100), for slowed replay builds and the emulated
  68040/68060 (m2-design 12, T2).

### 10.2 Tick hook and VERTB handler (M2 path)

- `hal_tick_end`: tick record, flag store, replay sync check as before; then
  `r_tickend` with SR = $2300 (VERTB masked, so the snapshot reads the game state before any
  body can run; it lowers the mask itself for the planning); then, in replay builds, the owed
  body (SOFTINT) is requested, after the snapshot; then the STOP wait. The flag `hal_inrt` is
  set while the main thread is in `r_tickend`.
- **Release during the planning.** When the tick accounting at the end of a VERTB handler
  releases the next tick (`hal_idle` cleared) while `r_pact` is set (the handler interrupted
  the renderer's tick-end planning), the handler ends with `jmp r_yield` instead of its RTE:
  the planning is suspended and the main thread returns from `r_tickend`, so the released
  tick starts at once (12.2).
- **Overrun counters** (status +$FF8, +$FFC, 10.3). Replay builds: a VERTB whose body the
  arcade ran while its main loop waited, but which finds the Amiga's main loop still busy,
  owes the body (as in M1) and counts one Amiga-only overrun (+$FF8). All M2 builds: a VERTB
  that finds the next tick released but the main thread still in `r_tickend` counts one tick
  delayed by the renderer (+$FFC).
- **A5 for the body.** The game sets A5 = `GAME_WRAM` once at reset and never changes it
  (one write in the whole program). Since a VERTB can now arrive while the main thread runs the
  renderer's planning, the handler gives the body A5 = `GAME_WRAM` and restores the
  interrupted A5 after it (two instructions per frame). The body sees the same registers as
  on the arcade in every other respect.
- `r_vertb` runs after the body, where `bg_frame` ran (its cost is still recorded in status
  +$74/+$78).
- **Harness halt.** At the halt point (before the body) the HAL calls `r_halt`: if the pending
  render's swap landed at this vblank, it is committed now, so a dump's export matches the
  frame the copper shows while the HAL is halted (12.5).
- Level 6 (CIA-B) goes to `r_lev6`, the overlap mode's deadline handler; `hal_unexp` no longer
  clears the shown-buffer bit.
- `M2_STRIPE` test builds: the handler first writes BPLCON3 without BRDRBLNK and COLOR00 =
  frame count & $FFF (the frame stripe of pftest), but only when it starts by line 40 (one
  double beam read). A later write would repaint colour 0 and the border for the rest of the
  frame, after the header's line-50 tail has restored them (T4's request, m2-reference 9);
  such a frame simply has no stripe.
- Boot calibration: the renderer does nothing while it runs (`hal_calib`).
- Remark of 2026-11-22 (performance item 3 step 1, [perf3.md](perf3.md) sections 4 and 5):
  early planning (`R_EARLY`, default 1). `hal_tick_end` calls `r_early` before every STOP of its
  wait: after the tick end, and again after each interrupt that did not release the tick. The
  level-1 handler `hal_soft` tests INTREQR first and passes INTREQ bit 0 (TBE, `R_WAKE_BIT`),
  which the end of a render's chain raises, to `r_wake`. That interrupt ends the STOP, and
  `r_early` may then start the next render's snapshot and planning before the pending render is
  committed. `r_vertb` no longer starts a chain while a VERTB is pending (the strobe fix of
  the same day; since the review's fix `r_strobe` also returns instead of waiting when one
  becomes pending). Sections 12.1-12.7 describe the sequential scheduler and 12.8 early planning
  in short; the header of `src/hal/r_main.s` and perf3.md hold the schedule as built.

### 10.3 Status block, layout version 3

Version 2 (section 4), with these differences:

| Offset | Field |
|---|---|
| +$10 | address of `r_export` (was the BG shadow) |
| +$14 | 0 (was the BG scroll); fast builds: `ST_FBASE` (10.5) |
| +$54 | 1 = halted, as in version 2; fast builds that move a game region: first 2, while the HAL mirrors (10.5) |
| +$9C | 3 |
| +$E0 | renders started |
| +$E4 | renders completed (done id seen) |
| +$E8 | chain blocks of completed renders (cumulative) |
| +$EC | blitter-phase CCK of the last complete frame (from `r_blten`'s call to line 0; blitter DMA stays on since 2026-11-25, so it under-reports the chain's running time, 12.1; maximum in `r_stats`) |
| +$F0 | front-end CCK of the last render: snapshot, planning and chain writing (maximum in `r_stats`) |
| +$F4 | tag of the displayed render (= `r_export` cur) |
| +$F8 | scheduler mode: 0 sequential, 1 overlap, 2 free; $80 = direct mode |
| +$FC | `r_mode_miss` (snapshots with FG/BG offsets that differ in X) |
| +$100 | tick ring: **236** records (was 240); fast builds **234** (10.5); +$44 says so, tools read it from there |
| +$FA8 | fast builds that move a game region: `ST_FPEEK` (10.5): 'PEEK', w BG scroll X, b players byte, b 0 |
| +$FB0 | the same builds: the mirror's fields (10.5): magic, l hits, l first, w mask, w mirrors |
| +$FC0 | 'FMEM' when the bootblock passed exec's memory list |
| +$FC4 | w fast-RAM ranges recorded, w memory headers exec listed |
| +$FC8 | 6 x (lower.l, upper.l): the MEMF_FAST headers, in exec's order (was 7). Chip builds do not use them; fast builds do (10.5) |
| +$FF8 | replay builds: Amiga-only overruns (VERTBs whose body the arcade ran while its main loop waited, owed because the Amiga's main loop was still busy); 0 in other builds |
| +$FFC | VERTBs that found the next tick released but the main thread still in the renderer's tick-end step (ticks the renderer delayed) |

Criterion 4 of m2-design 11 ("no Amiga-only overrun") is read from +$FF8 in replay builds:
there +$7C counts only the bodies the replay delivers inside a tick, which are the arcade's own
overruns. In free-running builds (a body at every VERTB) +$7C counts every body that ran inside
a tick, Amiga-only or not.

`r_export`, `r_snap`, `r_stats` and the per-render records are defined in `src/hal/m2api.i`.

### 10.4 Bootblock (`src/boot/boot.s`)

- **68040/68060** (AttnFlags bit 3, or bit 7 from a 68060.library): `CPUSHA BC` (every dirty
  copyback line is written back), then CACR = 0 (all caches off). The old value $0809 turned
  every cache off there without the push. The mover then skips its cache flush. 68020/68030:
  CACR = $0809 as before. The payload's `cpu_setup` turns on what it needs.
- **Exec's memory list**: before taking over, the bootblock copies up to 8 memory headers
  (attributes, lower, upper) to $000100-$000167 ('MEML', count; unused vectors 64-89). The M2
  HAL reads them before the image is unpacked over them.
- **Fast block** (fast builds only, item 24, 2026-11-23; [perf4.md](perf4.md) section 9): assembled with
  `FAST_ALLOC` (bytes; `m2.py` passes `FAST_BLOCK` + $1000), the bootblock calls `AllocMem(FAST_ALLOC,
  MEMF_FAST)` before `Disable()` and stores the result at `BOOT_FBASE` = $000168, the long after the memory
  list; 0 = the allocation failed or there is no fast RAM. The HAL's `fast_boot` reads it (10.5). The code
  ends with 'MUGF' and the size: `m2.py` checks the boot source for it and refuses a fast build with an older
  one (for example `--boot git:b1035de`). Without the define nothing changes: `boot.bin` is identical.
- **MMU allocation first** (`m2.py --fast-mmu 1`, the fast profile's default since item 4 step 3, 2026-11-23;
  [perf4.md](perf4.md) section 11): assembled also with `FAST_ALLOC_MMU` (`FAST_BLOCK` + $85000 = $AF000 bytes:
  the block, the page tables and the 512 KB copy of the image), the bootblock first calls
  `AllocMem(FAST_ALLOC_MMU, MEMF_FAST)` and only when that fails `AllocMem(FAST_ALLOC, MEMF_FAST)` as before. It
  stores the size it got at `BOOT_FSIZE` = $00016C (the long after `BOOT_FBASE`), which `fast_boot` checks with
  the base (10.5). The code also ends with 'MUGM' and the size, after 'MUGF'; `m2.py` and `bench.py` check for
  it. With `--fast-mmu 0` the bootblock is the one above.
- 424 of 1,024 bytes used (fast builds: 450); the mover is 56 of its 64 bytes. All other disks that use this
  bootblock (pftest, blittest) keep their contract: the table is an addition.

### 10.5 The fast profile (`m2.py --profile fast`, performance item 4)

Added 2026-11-22 (step 1, f2fa250), extended 2026-11-23 (step 2, a7be0db: work RAM, stack and sprite buffer);
item 24 (2026-11-23, [perf4.md](perf4.md) section 9): the block lies in memory the bootblock allocates from exec.
[perf4.md](perf4.md) has the figures, the build steps and the open points. Emulated; since 2026-11-23 also run
on the TF1260 (68060 with fast RAM) from the benchmark disk ([bench.md](bench.md) 9.3). Cache variants
(`FAST_CACHE`, commit 475f2e5; 2 is the default since item 35) and the register report: below, after **Return**;
the image through the 040/060 MMU (item 4 step 3, option b, 2026-11-23): **Image through the MMU**, at the end.

- **Where.** Assembly option `FASTPROF`. `hal_boot` calls `fast_boot` after the `ST_FMEM_*` fields are
  recorded (after `.nofm`) and before the vector table. A chip build has none of it and is byte-identical
  to before.
- **Range.** A 68020 or better. Since item 24 the block (`FAST_BLOCK`, $2A000 bytes; step 1: $16000) lies in
  the bootblock's allocation (10.4): `BOOT_FBASE` ($000168) holds its address, rounded up to 4 KB for the block;
  `FAST_ALLOC` = `FAST_BLOCK` + $1000 bytes leaves room for the rounding. The rounded block must end inside the
  allocation, and the allocation must lie inside one recorded fast range (`ST_FMEM_R`) whose lower bound is at
  least $200000 and not in $C00000-$DFFFFF. Otherwise (no 68020, base 0, an allocation that wraps or that no
  recorded range holds) the routine returns at once and everything runs in place, with no message, even when
  another range would fit. There is no fallback to a range's bottom (steps 1 and 2 put the block at the bottom
  of the first usable range and took that memory as dead).
- **Block layout.** One block, one base; `m2.py --fast-regions` takes a subset (default all six, HAL always in):

  | Region | Offset | Bytes |
  |---|---|---|
  | HAL (resident code and data from `LOADADDR`) | +$800 | by build |
  | PFDATA | +$10000 | $5000 |
  | R_VARS | +$15200 | $600 |
  | TINDEX | +$15C00 | $400 |
  | WRAM (the game's work RAM with its stack) | +$16000 | $10000 |
  | SPRBUF (the game's sprite buffer) | +$26000 | $4000 |

- **Copy.** `LOADADDR`..`hal_resident_end` goes to the block (+$800), the rest of the block is cleared, and
  each field in the table `fast_reloc` is relocated (per class: K = chip address minus offset in the
  block, a count minus 1, word offsets from `LOADADDR`; 0 ends). R_EXPORT, R_LOG, R_STATS, R_SNAP,
  PIECES, VSHADOW and BLANK stay in chip RAM, with all DMA regions and the game's image.
- **Image fields.** The image on disk stays the chip image. `fast_image`, once after the unpacking and before
  the image runs, relocates the 132 fields of the image that name the two game regions: 128 from
  `tools/build/fast_wram.tsv` (tracked, addresses only) and the 4 `sprbuf` patches. The table `fast_img` has, per
  region, K (chip address minus offset in the block; 0 ends), a count minus 1 and each field address / 2 as a
  word (fields are below $20000, checked). In place (`ST_FBASE` = 0) the image stays as it is.
- **Mirror.** At each harness halt `fast_mirror` copies the work RAM and the sprite buffer to their chip
  addresses for every reader of chip dumps. It is in every fast build that moves a game region. Debug-halt
  builds first count the longs of the old chip locations that no longer hold the poison ($4AFC), and
  `fast_mpoison` writes it again after each halt (and once before the first tick).
- **Stubs.** `LOADADDR`+12 and the seven mark slots in chip RAM hold a jump to the copy, so every patch
  value in the HAL region ($10080C and $100814-$100838, step 6) still reaches it.
- **Return.** The routine adds the delta to its return address, flushes the caches (68020 / 68030: CACR
  $0809; AttnFlags & $88: `CPUSHA BC`) and returns in the copy. The data caches stay as they were.
- **Cache variants** (`FAST_CACHE`, `m2.py --fast-cache 0|1|2`, fast profile only; commit 475f2e5;
  [perf4.md](perf4.md) section 10). 0 without `FAST_MMU` assembles none of it (byte-identical to the build before 475f2e5); with `FAST_MMU`
  `fast_cwin` runs for 0 too (ITT1, as 1). 2 is the default since item 35 (2026-11-23, [perf4.md](perf4.md) 10.5).
  With 1 or 2, `hal.s` calls `fast_cwin` before `cpu_setup`, which then gets the fast block as its window (a0 =
  the block, d1 = `FAST_BLOCK`). 1 = ITT1 cachable over the block's 16 MB (the whole block, nothing of the chip
  bus) and `CPUF_FASTEXEC`; 2 = also `CPUF_DCACHE`: DTT1 copyback over the same 16 MB, CACR EDC (the 040's DE)
  and the 060's store buffer (ESB). No effect in place, on a 68020 or 68030, below $01000000, or when the block
  crosses a 16 MB boundary. Code written after `cpu_setup` goes through `cpu_flush` (`CPUSHA BC`). On a 68040
  or 68060 `cpu_setup` sets, in every variant, ITT0 = $0000C000 ($00xxxxxx cachable for instructions) and DTT0
  = $0000C040 ($00xxxxxx cache-inhibited precise for data) (`CPU_TTR_CHIP_I`, `CPU_TTR_CHIP_D` in
  `src/hal/cpu.s`). On the TF1260 after `cpu_setup`: c0 CACR $00808000, ITT1 0, DTT1 0; c1 ITT1 $0800C000; c2
  CACR $A0808000, ITT1 $0800C000, DTT1 $0800C020 ([bench.md](bench.md) 9.3). `FAST_CACHE` 2 ran in the
  acceptances `build/accept/i35fast` and `i4s3fast` (PASS; [perf4.md](perf4.md) 10.5, 11.7). With `FAST_MMU`,
  `cpu_mmuon` turns ITT0 and DTT0 off (below).
- **Register report** (BENCH builds only): after `cpu_setup` the HAL calls `bench_cpuregs`
  (`src/bench/bench.s`), which keeps CACR, ITT1, DTT1 and PCR for the results file (68020 / 68030: CACR only;
  68000 / 68010: nothing; [bench.md](bench.md) 1.2).
- **Status.** `ST_FBASE` at +$14: the fast address of `LOADADDR`'s copy ($0020E800 on a1200f and the 030 model,
  $4000E800 on the 040, 060 and EC060 models; before item 24 $00201800 and $40001800), 0 = in place;
  the block is $800 below it.
  `ST_HALTED` (+$54) is 2 while the HAL mirrors (about 3 frames), then 1: `m2run.py` takes the screenshot and
  the frame at the first 2. Mirror fields: +$FB0 'FCK1' (mirrored and checked, debug-halt builds) or 'FCMR'
  (mirrored only), +$FB4 `ST_FC_HITS`, +$FB8 `ST_FC_FIRST`, +$FBC w regions mirrored (bits as in
  `m2.py` `FAST_BITS`), +$FBE w mirrors made. `ST_FPEEK` at +$FA8: 'PEEK', +$FAC w BG scroll X, +$FAE b the
  game's players byte, +$FAF 0, copied at each VBL (product builds too), because the harness cannot read
  fast RAM; read by `m2play.game_peek`. The tick ring before it has 234 records (235 before `ST_FPEEK` was
  added, 236 in chip builds and in step 1).
  `ST_FIMG` at +$FA0 (between the tick ring's end and `ST_FPEEK`; `FAST_MMU` builds): the copy of the image that
  the MMU maps, 0 = the image runs in chip RAM (below).
  `ST_VERSION` (+$9C) stays 3. Chip builds keep 0 at +$14 and `r_init` clears it; fast builds skip that clear.
  `m1run.py` decodes +$14 as M1's BG scroll, so a fast run's `status.json` shows the base there; `m2run.py`
  with `--profile fast` reads it and exits 1 when it is 0.
- **Image through the MMU** (`fast_mmu`, assembly option `FAST_MMU`, `m2.py --fast-mmu 1`, the fast profile's
  default; item 4 step 3, option b, 2026-11-23; [perf4.md](perf4.md) section 11; emulated, and on the TF1260
  since 2026-11-23, perf4.md 11.9).
  - *When.* Once, after `fast_image` and before `hal_restart` (then `fast_ipoison` in `FAST_IPOISON` builds and
    `bench_mmuregs` in BENCH builds), SR $2700 throughout. It acts only if all hold: `cpu_type` 40 or 60;
    `fast_boot` kept the whole allocation (`fast_asz` = `FAST_ALLOC_MMU`, from `BOOT_FSIZE`, checked with the base
    against exec's ranges); `fast_cwin` gave the ITT1 window (`ST_FBASE` not 0, the block at $01000000 or above,
    not across 16 MB); the copy ends in the block's 16 MB; and the MMU translates: `cpu_mmu` YES (MC68040 with FPU,
    MC68060 with PCR $0430) or `cpu_mmutest`'s test passes (a 68060 with PCR $0431, such as the TF1260's 68LC060:
    PLPAR, as the hardware test does; a 68040 without FPU: `PTESTR (a1)` with DFC 5, then MMUSR's R bit and
    physical page, each under `cpu_arm`; this 68040 branch is assembled in `FAST_MMU` builds only; scratch = the
    table area). Otherwise it returns: the image runs in chip RAM, `ST_FIMG` 0, steps 1 and 2 as before.
  - *Order.* The copy of $000000-$07FFFF, the tables, `cpu_mmuon`, `ST_FIMG`.
  - *Tables.* 8 KB pages (TC $0000C000), three levels over the first 16 MB: root, pointer and 2,048 page
    descriptors, $2400 bytes (`FM_TABS`) in the allocation after the block (URP = SRP = $40038000 on PUAE's 060);
    the copy follows, 8 KB-aligned ($4003C000 there). Used and modified are preset (the table walk only reads).
    Root entries 1-127 and pointer entries 64-127 are invalid: above 16 MB only the fast block's ITT1/DTT1
    window is reached, and the TTRs match before the MMU.
  - *Cache modes.* $000000-$07FFFF -> the copy, cachable write-through (`FM_DIMG` = $19, also with `FAST_CACHE`
    2: copyback gains nothing on an image written only for breakpoints, and in PUAE it made chip writes copyback;
    [perf4.md](perf4.md) 11.6); $080000-$F7FFFF identity, noncachable serialized (chip RAM, slow RAM, CIAs,
    custom chips, autoconfig, accelerator I/O at $F0xxxx); $F80000-$FFFFFF identity, cachable write-through
    (Kickstart ROM).
  - *`cpu_mmuon`* (`src/hal/cpu.s`, `FAST_MMU` only): `CPUSHA BC`, CACR 0, `PFLUSHA`, URP = SRP = the root;
    DTT1 = ITT1's window write-through (no DE: data not cached) if `cpu_setup` left DTT1 0 (`FAST_CACHE` 0 and
    1); **ITT0 = DTT0 = 0** (they would let $00xxxxxx bypass the MMU); TC; `PFLUSHA`; `CINVA BC`; CACR =
    `cpu_set_cacr` (as `cpu_setup` set it; the 060's EBC included since 2026-11-26: next point).
  - *Branch cache (68060, `FAST_MMU` builds).* On: since 2026-11-26 (item 39) `fast_mmu` no longer clears EBC
    (CACR bit 23) in `cpu_set_cacr`. That workaround was for the first MMU disk on the TF1260 (REAL HARDWARE,
    2026-11-23), which stopped starting renders at about in-game TIME 94 in the benchmark's first run, ticks and
    sync normal; with EBC off (disk D, then the working tree's E) no stall ([perf4.md](perf4.md) 11.9,
    [bench.md](bench.md) 9.5). Its cause is not established (most likely a displaced blit landing on chain memory:
    the blink, fixed by min2); every run-time code write already ends in `cpu_flush`, which sets CABC and so
    clears the branch cache (`src/hal/cpu.s` 416-423). Disk F6 (build 27258, `rec/hw/2026-11-25f`, REAL HARDWARE)
    ran clean on the TF1260 without the workaround: 4 of 4 runs, checksum ok, no stall, CACR $A0808000, 25.82 /
    25.86 / 17.47 / 17.46 renders per second. PUAE models no branch cache: no emulated test covers this. The
    benchmark's `SYS mmu hal cacr` is read again after `fast_mmu` (item 40) and shows the running CACR.
  - *Run time.* Writes into $000000-$07FFFF (`hal_bp_arm`'s breakpoints) reach the copy; `cpu_flush` and
    `hal_icflush` use `CPUSHA BC` (physical lines): unchanged. The bench's restart keeps `ST_FIMG`. A tool that
    read the image from chip RAM would see the boot-time image: read `ST_FIMG` and the copy instead.
  - *Status.* `ST_FIMG` (+$FA0) = the copy's physical address. Emulated: $4003C000 on a1200_040, a1200_040dc,
    a1200_060 and a1200_060dc; 0 on a1200f, a1200_030 and a1200_ec060 (`build/accept/i4s3fast`, perf4.md 11.7).
  - *Not done.* `cpu_restore` does not clear TC (the HAL never returns to the OS); `FAST_CACHE` 0 or 1 with the
    MMU on has not run.

---------------------------------------------------------------------------------------------------

## 11. M2 blit engine (`src/hal/blit.s`)

The `bq_*` calls of `src/hal/m2api.i`. `bq_init(BQ_CHAIN)` selects the copper chain,
`bq_init(BQ_DIRECT)` CPU-driven blits (each call waits for the previous blit with BLTEN set,
then starts its own; not re-entrant). Both give the same pixels (11.5).

**Block format** (m2-design section 5): `WAIT` for the blitter; the registers that change, in
the fixed order BLTCON0, BLTCON1, AFWM, ALWM, CMOD, BMOD, AMOD, DMOD, BDAT, ADAT, then the
pointers C, B, A, D; `BLTSIZE` (or `BLTSIZV` + `BLTSIZH` for more than 1,024 rows or 63
words); the checkpoint. BLTCON1 therefore always precedes BLTBDAT. Every instruction is
written as one ready-made long word.

**Register tracking.** The engine keeps, per register, the value the chain leaves in it, and
writes a register only when the block needs another value. The first block of a chain (and of
each later round) writes everything. Blocks without B leave BLTCON1 as it is once it holds no
line, descending or fill bits.

**Low-word pointer rule.** A block writes only BLTxPTL when the register's high word (the
previous blit's end pointer, or the last value written) equals the start's high word and the
blit does not leave its 64 KB page; otherwise the full pointer, and the engine then expects the
end pointer's high word. Objects use the per-object form: if no pointer of the 8 blits leaves
its page, plane 0 writes a high word only where the register differs and planes 1-7 write low
words only; else all 8 blocks write full pointers.

**Chain end** (`bq_end`): `WAIT`; a 1-word D-only blit of the id into `MAP_R_DONE`; `WAIT`;
`MOVE COP1LCL` = the new display list (the self-swap); `MOVE COP2LCL` = the idle block;
`MOVE COPJMP2`. The second `WAIT` makes "the shown-buffer bit swapped" imply "the done id is
written". The copper ends in the idle block (`MOVE COP2LCL` = itself, `WAIT` forever), outside
the chain buffers, so the CPU may rewrite a chain buffer as soon as the done id is there.
Self-swap deadline (measured in step 1): the `WAIT` before `MOVE COP1LCL` must be satisfied by
line 312 hpos $DC; later, the swap lands one frame later (the scheduler counts it, 12.3).
**Test switch `BQ_LATE`** (a power of 2; off by default, and off it changes no byte of the
build): the end of every `BQ_LATE`-th render (by its done id) gets `MOVE COP2LCL` = the swap and
`WAIT` forever after the done blit, so the vblank restart cuts it off and the next display
list's `COPJMP2` runs the swap a frame later, exactly as for a missed deadline (13.8).

**Segments.** A render that does not fit its chain buffer (19,328 bytes, 512 kept free for the
largest call and an end) continues in the other buffer, linked by `MOVE COP2LCL` + `MOVE
COPJMP2`. If both are full, the round ends with a segment marker (a 1-word D blit of a sequence
number into `MAP_R_DONE` + 2) and the copper waits in the idle block; further calls go to an
overflow queue (8 KB in the module's data, `BQ_QBYTES`). The scheduler's `bq_poll` writes the
next round when the marker is there, starting in the buffer the copper did not end in. The
queue always keeps room for the render's end; a call that does not fit is dropped and counted
(`RT_BQERR`), and the render still ends.

**Rules kept** (m2-design 5): COPCON CDANG is set once by the CPU (`r_init`); chains and
display lists live only in the copper page; the copper only ever writes low words of COP1LC and
COP2LC; a running chain is never extended (only `bq_start` strobes COPJMP2, and `bq_arm`
writes COP2LC without a strobe, both only when the copper waits in the idle block);
direct-mode calls set BLTEN themselves.

**Counting.** Each call adds its blits and words to the render record `RT_CURLOG` points to
(`RL_BLOCKS`, `RL_WORDS`; `RL_SEGS` = rounds). Rounds written later count into the record of
the render they belong to.

**List entry points** (performance item 2 step 2, [perf2.md](perf2.md) 7.2). Three calls take
a list where `bq_compose`, `bq_copy8` and `bq_object` take one element:

- `bq_composen`: a0 = a list of d1.w pieces (a long tile entry, a long slot destination),
  d0.w = the slot width;
- `bq_copy8n`: a0 = the list, a1 = its end; an entry is a long source, a long destination, a
  word of words and a word of lines;
- `bq_objects`: a0 = a list of d0.w descriptors, `BO_SIZE` apart.

All three preserve every register. Each saves the registers, tests the gate and counts once
per list and keeps the pointer state in registers over its loop (macro `QPTRF`: `QPTR`'s
output and state rule in a register-only form; the A and D high-word states go back to `bq_st`
at the end). The composition loop is 112 bytes and the copy loop about 240, within the 68020's
256-byte instruction cache; `bq_objects` loops over the unchanged `bq_e_object`, whose common
path is about 530 bytes. **Fallback to the plain entry points:** the room test (`bq_wp`
against `bq_lim`) is made per element, as before. An element that finds no room, and every
element in direct mode or while calls are queued, goes through the plain entry point together
with all elements after it, so linking to the other buffer, parking, the overflow queue and
its replay are the plain calls' code. No block format, chain content or queue format changed.
The stub module (`src/hal/stub/blit.s`) has the three calls as loops over its plain entry
points; `tools/build/m2.py` lists them in `API_ENTRIES["blit"]`. **Test:** `blittest.py
--groups m2 --lists` (switch `BT_LISTS` of `src/test/blittest.s`, off by default and then no
code) sends the G_E calls 1, 3 and 5 through the list entry points, up to 5 equal calls in a
row as one list, forced page crossings and the no-room path included: all checks pass. The
acceptance command runs it as the job `reg_blittest_lists` (perf2.md section 2); the list
writers' page-crossing branches and no-room exit have this run only.

**Entry points for the scheduler** (T2 internal): `bq_start` (strobe the ready round),
`bq_arm` (COP2LC only: the next display list's own `COPJMP2` enters the round), `bq_poll`
(write the next round after a segment marker), `bq_parked`, `bq_state`.

---------------------------------------------------------------------------------------------------

## 12. M2 render loop and scheduler (`src/hal/r_main.s`)

### 12.1 Sequential mode (the M2 baseline)

Per frame:
1. Line 0: the shown buffer's display list starts with a `MOVE DMACON` of data 0 (it switches
   nothing: a blit in flight runs on) and sets or clears the shown-buffer bit; then the header
   (`pf_header`) and `MOVE COPJMP2`, which re-enters a chain in progress at its checkpoint
   (else the idle block, or a round armed late, below).
2. VERTB handler: the body, then `r_vertb` (12.3).
3. The logic tick. A chain in progress runs on beside it (blitter DMA stays on, below); no
   round is started into a tick.
4. Tick end, `r_tickend`: if a planning is suspended, it is resumed (12.2); else, if the
   renderer is free, the snapshot (VERTB masked), then the planning with interrupts enabled:
   `pf_view`, `bq_begin`, `pf_prepare`, `spr_prepare`, `pf_emit`, `spr_emit`, the display
   list of the target buffer, `bq_end`, `bq_submit`. Then `r_go`: the chain is started
   (`r_strobe`, below) and `r_blten` notes its start (RV_BLTON, RV_BLTONF; its BLTEN set
   changes nothing, the bit is on already). The HAL then STOPs until the next VERTB, and the
   chain runs.
- **Blitter DMA is never switched off.** `r_init` sets BLTEN with its one DMACON write, before
  any round exists, and no write clears it while a chain can run (`src/hal/r_main.s` writes
  DMAF_BLTEN with SETCLR only; the overlap deadline, `r_lev6`, does not clear it either). So
  nothing pauses a chain: it runs across line 0, beside the VERTB handler and beside the
  tick. What holds a chain back is its start: a ready round waits for `r_strobe`, and a
  chain's end leaves COP2LC at the idle block, so the list's `COPJMP2` enters the idle block
  until then. What follows from it:
  - the tick's busy time includes blitter DMA contention whenever a chain is in progress
    (large in the chip profile, small in the fast profile);
  - a chain can end inside a tick; the tick end (`r_echk`) then starts the next render
    early, as overlap mode does. Sequential and overlap mode differ only in where a ready
    round starts (tick end against VERTB) and in the overlap bookkeeping;
  - the blitter accounting (ST_RBLT, RT_BLTMAX, RL_BLTCCK) still counts from `r_blten`'s call
    to line 0 and under-reports the chain's running time; the late-swap counter (now RT_LATESEEN)
    could over-count under its rule of that time (accounting only; exact rule since b03dff0,
    [deferred.md](deferred.md) item 62; the "Late swap" point below).

  Until 2026-11-24 the list's first move cleared BLTEN at line 0 and `r_blten` set it again
  at the tick end, so the chain was paused through the VERTB handler and the tick; on real
  hardware that switch displaced blits ([perf4.md](perf4.md) 11.9, "The blinking cells: the
  cause and the fix").
- **Starting a chain** (`r_strobe`). A CPU strobe of COPJMP2 sends the copper to COP2LC at
  once, so it must never come while the copper still runs this frame's display list:
  - from line `R_STROBE_LINE` on: 20 by default, where every header has ended (at most
    1,000 bytes of moves from line 0, done by about line 5, est.); **52 in `M2_STRIPE`
    builds**, whose header waits for line 50 before its last two moves (BPLCON3 with
    BRDRBLNK, COLOR00). A strobe in lines 20-50 skipped that tail for the frame: the border
    and colour 0 kept the stripe colour from line 50 to the bottom (found by the verifier in
    5 of 229 screenshots). The build fails if `R_STROBE_LINE` is set inside the header;
  - before `R_STROBE_END` (310): later, the strobe could land after the vblank restart, inside
    the next frame's header (bitplane pointers and the shown bit not written for that
    frame). There the round is only armed (`bq_arm`: COP2LC), and the next display list
    enters it by its own `COPJMP2` (the copper is parked in the idle block, whose own COP2LC
    move ran long before);
  - before line `R_STROBE_LINE` it waits for the beam.
- **`r_go`** starts the round (and calls `r_blten`) only if the frame has not ended during the
  step (no VERTB pending: the next frame's CPU phase has begun) and no body has released the
  next tick meanwhile. Otherwise the next tick end, or a long-tick VERTB, does it. So in
  sequential mode no round is started into a tick; a chain already in progress does run into
  the ticks that follow (above). A VERTB that
  becomes pending after that test is caught by `r_strobe` itself, which tests for it while
  it waits for its line and then returns NE with the round kept, so `r_go` skips `r_blten`
  (12.8; before the first strobe fix, a planning that ended at line 312 made the strobe wait
  to line 20 with the VERTB pending).
- A render into a buffer starts only after the previous render is committed: its done id was
  in `r_done` and the shown-buffer bit confirmed the swap. With early planning (12.8) its
  snapshot and planning may start before that commit; its chain still waits for it.
- A VERTB that arrives during the planning only does its bookkeeping (`RV_PLAN`); one whose
  body releases the next tick suspends the planning (12.2).
- **The render runs on the renderer's own stack** (the rest of `MAP_R_VARS`, 1,252 bytes since early planning, 1,324 before): the
  snapshot and the planning, so every call into T1's, T3's and the blit queue's code, and a
  VERTB with the game's body nested on it, stay off the game's stack window. The game's stack
  only carries `r_tickend` and `r_vertb` themselves: under 200 bytes, except when `r_vertb`'s
  `bq_poll` writes a queued round (segments), which runs on the game's stack: about 265 bytes,
  about 290 with a level-6 interrupt on top (est., counted from the code by the verifier).
- **Snapshot** (`r_snap`, m2-design 2.3, 8.2): tag = ST_VBL, tick, source, frame, index, the
  set (index mod 3: piece list and VRAM shadows). Scroll at the tick end: from the game's
  globals with the body's register formula and MAME's latch offsets, i.e. BG X = W[A5+$192],
  BG Y = W[A5+$196] - 8, FG X = W[A5+$194], FG Y = W[A5+$198] - 8 (all & 511, no FG lag);
  at a VERTB fallback: from the scroll registers. Then `spr_snap` and `pf_snap`.
- **Done id.** `r_done` holds the render's sequence number (snapshot index + 1, low 16 bits,
  never 0: 127 where that is 0, which differs from its neighbours; perf3.md section 8), not
  the low word of its ST_VBL tag: replay builds can take two snapshots in one
  vbl, and a stale copy of the previous id after a restart must not count as done.

### 12.2 Suspended planning (`R_YIELD`)

m2-design 2.2 requires that the renderer never delays a tick. Before this change a planning
longer than the time the tick left ran on into the next frame: the body released the next
tick, but the main thread was still planning, so the tick started late, and a planning that
crossed a second VERTB cost the game a tick (an Amiga-only overrun; measured in 13.6).

Now the planning is a second CPU context:
- **Suspend** (`r_yield`). The planning runs on the renderer's own stack. When a VERTB handler
  that interrupted it releases the next tick, the HAL ends the handler with `jmp r_yield`
  instead of its RTE (10.2). `r_yield` pushes the planning's registers on top of the
  handler's exception frame, keeps that stack pointer, and returns on the game's stack to
  where `r_render` was called in `r_tickend`. `r_tickend` ends; the released tick starts
  immediately.
- **Resume** (`r_resume`). The next `r_tickend` resumes it: the planning's registers, then an
  RTE through its own exception frame, with interrupts enabled. It may be suspended again at
  the next release. Its front-end time (`RL_FECCK`, status +$F0) adds up the segments.
- **Long ticks.** If the released tick is still busy at the `R_LONGTICK`-th body in a row
  (default 6; no tick end soon: a scripted wait), `r_vertb` resumes the planning inside the
  handler and completes it there, then starts its chain (the long-tick rule, 12.3). The resume
  returns through the planning's own exception frame, so the planning runs with interrupts
  enabled, as a fallback render in a long tick does: a VERTB meanwhile nests on it and only
  does its bookkeeping. So the display does not freeze during a scripted wait. A shorter busy
  stretch is one of the arcade's own CPU-bound overruns: the planning waits for its tick end.
- **When.** Only for tick-end plannings, and only when the snapshot is self-contained: `pf_snap`
  gave VRAM shadows (`SN_FGVRAM` and `SN_BGVRAM` not 0). The rule for the planning code (T1's
  and T3's `pf_prepare`, `spr_prepare`, `pf_emit`, `spr_emit`, `pf_header` and all they call):
  after the snapshot it reads only `r_snap`, its piece list and its shadows, never live game
  state, because the next tick may run in the middle of it. T1's `pf.s` meets this with its
  default `PF_SHADOW` (its pf-renderer.md 2.6); with `PF_SHADOW = 0` (live VRAM) the
  suspension is off by itself. The T0 stubs leave the shadows at 0, so with them nothing is
  ever suspended. `--define R_YIELD=0` turns it off.
- While a planning is suspended, `r_vertb` and `r_halt` do only their bookkeeping (no commit is
  pending, no new snapshot starts); the blit queue is not touched by anyone else.

### 12.3 VERTB (`r_vertb`)

- **Commit**, keyed on the shown-buffer bit, read late (after the body): when the bit shows the
  pending render's buffer and its done id is in `r_done`, export prev <- cur <- render, then
  `pf_commit` and `spr_commit` with the view now shown. A set bit without the id is counted
  (`RV_ANOM`) and ignored: 0 in every run.
- **Late swap**: the done id is in `r_done` but the bit still shows the old buffer, and the id
  was written before this frame's line 0: the swap was due at this vblank, missed its deadline
  and lands one frame later (`RT_LATESEEN`, counted once per render). "Written before line 0"
  = seen in an earlier frame (`RV_DONEF`, the frame of `r_chkdone`'s read), or, in builds with
  the header WAIT (M2_STRIPE), read while the copper is still in the display header, before
  line `R_HDR_WAIT`. Otherwise the chain may have ended in this frame: the swap is due at the
  next vblank, and the next frame's test counts it if it does not come.
  - **What `RT_LATESEEN` counts** (the exact rule of b03dff0, item 62, renamed after it): a late
    swap whose done id was read a frame early. It never counts falsely.
  - **What it misses, by design**: in builds without the header WAIT (game, bench) a late swap
    whose id is first read in the frame of its COP1LC move cannot be told from an on-time one
    (agent f4's control in PUAE: 83 + 83 renders planted one frame late, 32 + 48 counted). The
    bound is INFERRED, not measured (`build/perf/i4s3/m62r_note.md`, VERDICT): about 1 render
    in 3,500-7,000, 0.2-0.4 per benchmark run, each one frame of latency for one render, no fault.
  - Before b03dff0 the second test was "`r_blten` not called yet in this frame" (`RV_BLTONF`):
    exact while the display list cleared BLTEN at line 0 (until 2026-11-24: no blit ran before
    the call), loose with blitter DMA always on, so the counter over-counted (the old rule;
    12.1). Until the resume pass the counter needed the first condition only, so it missed the
    usual case, an id first seen at the VERTB itself (13.8).
  (Owed and breakpoint bodies of replay builds call `r_vertb` later in the frame too, after a
  tick end may have set BLTEN; only the first call per frame does the frame's accounting.)
- **Fallback snapshot** when the renderer has been free for a whole frame without a tick end
  (scripted waits, long ticks): the render is planned inside the handler. When the main loop
  is busy, only from the `R_LONGTICK`-th busy body in a row on (a scripted wait), never inside
  the arcade's own short overruns (13.8); then with interrupts enabled (`RV_PLAN` set): a VERTB meanwhile is taken
  on time, nests on the planning, and its body runs inside the tick as it would; before this,
  a long fallback render masked VERTB for more than a frame (VERTBs and bodies were lost, the
  timestamps stepped back by a frame, and a late handler wrote the `M2_STRIPE` stripe
  mid-frame). When the main loop waits, VERTB stays masked: a nested body would then run
  before the released tick. Cost: a nested handler overwrites the HAL's per-handler timing
  variables, so the handler statistics of such frames are approximate.
- **Suspended planning**: nothing but the bookkeeping, and the long-tick resume of 12.2.
- **Long ticks**: when the main loop is still busy at the `R_LONGTICK`-th body in a row
  (`RV_BUSYVB` counts the bodies whose `r_vertb` found it busy), a ready round is started here
  (`r_blten`; `RT_LONGTICK`; until 2026-11-24 this also resumed a chain paused through BLTEN,
  12.1). All three long-tick actions (fallback planning, completing a suspended planning,
  starting a round) take CPU time or chip bus from the running tick. That is free
  only while the tick spins in a scripted wait, which on the arcade lasts 34 bodies or more;
  the arcade's CPU-bound overruns last at most 5 (MAME, full2: 193,123 ticks; 13.8). So the
  default `R_LONGTICK` = 6 acts in every scripted wait and in no overrun. T2's first rule (2)
  acted inside the overruns at screen changes and made them end frames late.
- **Segments**: `bq_poll` here and at the tick end.
- Blitter phase accounting: status +$EC, `RT_BLTMAX`, and the running render's `RL_BLTCCK`.

### 12.4 Overlap mode

`R_OVERLAP` = 1 (default: on in playable builds, i.e. without scenario, replay, pacing or
debug halt; off in every test build, m2-design 13.1-D):
- at VERTB, when a new tick starts after the handler and a chain can run, a ready round is
  started at once (`r_blten`; a chain in progress runs on anyway since 2026-11-25, 12.1)
  and CIA-B timer A (one-shot, level 6) is armed for a deadline D after now such that the rest
  of the tick, run alone, still ends by 95 % of the frame: P + (1 - f) D = 0.95 frame end -
  now, with P = the largest unloaded busy time of the last 8 ticks + 15 % and f = the CPU's
  speed while the blitter runs;
- `r_lev6`, at the deadline, if the tick has not ended, records it (`RT_DEADLINE`, `RV_OVL` = 2,
  `RV_DLT`). It no longer clears BLTEN (it did until 2026-11-24): the chain runs on beside the
  rest of the tick, which therefore does not run alone ([perf4.md](perf4.md) 11.9);
- the tick end stops the timer (the frame end too); the tick's unloaded time (busy -
  overlapped x (1 - f)) goes into the prediction; an overlapped tick that ends in a later
  frame than its overlap started is counted at its tick end (`RT_OVERRUN`). It was counted at
  the next VERTB before, which replay builds never reach in that case (the VERTB owes the body
  and runs no `r_vertb`), so it read 0 there by construction (verifier). `RT_OVERRUN` counts
  overlapped ticks that overran, whether Amiga-only or arcade overruns; status +$FF8 (10.3)
  counts the Amiga-only overruns of replay builds in every mode;
- **profile values** (`R_PROFILE`): 0 chip only, CPU 0.43 / blitter 0.79 (the default); 1 work
  RAM in fast RAM, 0.505 / 0.82; 2 everything in fast RAM, 0.98 / 0.99 (m2-design 15.3).

### 12.5 Harness halts

At a halt (dumps), the HAL stops before the body. The copper keeps showing frames while the HAL
is halted, so a swap that landed at that vblank is on screen although `r_vertb` (after the
body) has not committed it yet. `r_halt` commits it at the halt point. Found by the screen
check of 13.3: one dump in 151 showed a newer render than the export before this change.

### 12.6 The shown-buffer bit: COPER (was RBF)

`m2api.i` fixes the bit as INTREQ bit 11 (RBF, serial receive buffer full) with its interrupt
off. SOFT (bit 2) is not free: the HAL uses SOFTINT (level 1, enabled) for forced and owed
vblank bodies. A serial device can set RBF at any time. Mitigations in this build: the commit
also requires the done id, and the HAL no longer clears the bit in `hal_unexp`. What remains:
a received byte in a frame where a swap is pending and missed its deadline would commit one
frame early (both events are rare; never seen). **Recommendation:** COPER (bit 4, level 3, its
interrupt off): only the copper or the CPU can set it, and it passed the same checks as RBF
(13.4). **T6 made the change:** `R_SHOWN_BIT = 4` (COPER) since the integration (m2.md); the
display lists now set and clear $0010. `r_vertb` and `r_halt` used to test the bit with
`btst #R_SHOWN_BIT-8,INTREQR(a6)`,
which only assembles for bits 8-15 (vasm: "operand value out of range: -4" for bit 4, found by
the verifier). Both now use `btst #R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a6)`, which
assembles to the right byte and bit for any bit (checked for bits 2, 4 and 11: `btst #2,$1F`,
`#4,$1F`, `#3,$1E`). The change to COPER is now the one line `R_SHOWN_BIT = 4` in `m2api.i`;
the HAL's `hal_unexp` mask and blittest's E/M lists already follow the symbol.

### 12.7 Build switches (`m2.py --define`)

| Symbol | Default | Effect |
|---|---|---|
| `R_DIRECT` | 0 | 1: bq direct mode (renders run at once, as the T0 stub did) |
| `R_OVERLAP` | auto | 1: overlap mode; auto = on only in playable builds |
| `R_PROFILE` | 0 | overlap factors (12.4) |
| `R_YIELD` | 1 | 0: a tick-end planning is never suspended (12.2), and no early planning (12.8) |
| `R_EARLY` | 1 | 1: early planning (12.8). `R_EP` = `R_EARLY` and `R_YIELD`, defined in `m2api.i`, is what `r_main.s` and `hal.s` test |
| `R_STROBE_LINE` | 20; 52 with `M2_STRIPE` | first beam line for a chain strobe; the build fails inside the header |
| `R_STROBE_END` | 310 | from this line on a ready round is only armed for the next frame |
| `R_DL_PCT` | 95 | overlap: the tick must end by this share of the frame |
| `R_LONGTICK` | 6 | bodies in a row with the main loop busy before the renderer acts inside a VERTB handler (12.3); at least 2 |
| `BQ_LATE` | (off) | test builds: a power of 2; every `BQ_LATE`-th render's swap is made to miss its frame (11) |
| `BQ_QBYTES` | 8192 | overflow queue size |
| `BQ_CHAINBYTES` | 19,328 | usable bytes per chain buffer (tests force segments with less) |
| `MARK_HOOKS` | set by `m2.py` | not a `--define`: set in `m1cfg.i` when the patch list has `mark` lines; `hal.s` then assembles the mark vector and the seven mark hooks (section 3). Without it (the M1 build, a build with M1's list) nothing changes |
| `SPR_MARKS` | = `MARK_HOOKS`; 0 in the test builds | `spr.s`: 1 = the snapshot works by blocks from the marks (`spr_snap_inc`); 0 = the full parse (`spr_snap_full`). `--define SPR_MARKS=0` gives a game build with the hooks and the full parse, for comparison (perf2.md 7.4) |
| `SPR_GRPKEEP` | = `SPR_MARKS` | `spr.s`: 1 = the grouping takes unchanged groups over from the previous grouping; 0 = the plain grouping (the code of before performance item 2 step 4). 1 with `SPR_MARKS` = 0 fails to assemble |
| `SPR_GRPCHK` | 0 | `spr.s`, test builds: 1 = every grouping is made a second time by the plain grouping and compared; a difference stops with 'CRSH' in the status block. 2 = the same with a planted difference. Snapshots over 210 pieces are not compared. No code when 0 (perf2.md 7.4) |
| `SPR_SNAPCHK` | 0 | `spr.s`, test builds: 1 = every snapshot is parsed a second time by the full parse (`spr_snap_full`) and compared; a difference stops with 'CRSH' in the status block. 2 = the same with a planted difference. No code when 0. At performance item 2 step 3 the reference was the parse routines of before that step (perf2.md 7.3); since step 4 it is the full parse, against the snapshot by blocks (perf2.md 7.4) |

### 12.8 Early planning (`R_EARLY`, `R_EP`)

Performance item 3 step 1; [perf3.md](perf3.md) sections 4, 5 and 8 hold the numbers, the strobe
fix and the review. `R_EP` = `R_EARLY` and `R_YIELD` (both default 1) is defined in `m2api.i` and
is the one switch that `r_main.s` and `hal.s` test. With either at 0 the schedule is that of
12.1-12.3: no wake-up instruction, no `r_early` call from the STOP wait, no INTREQR tests in
`hal_soft`.

- **At the chain's end.** `bq_end` appends `MOVE INTREQ,$8001` after the chain's COP1LC move (the
  instruction is held in `R_WAKE_INS`, which `r_init` sets in chain mode only). It raises INTREQ
  bit 0 (`R_WAKE_BIT`, TBE; nothing writes SERDAT). `hal_soft` tests INTREQR first and passes the
  bit to `r_wake`, which notes the ended chain's id in `RV_CEID`; the interrupt ends the main
  thread's STOP. `hal_tick_end` calls `r_early` before every STOP: after the tick end, and after
  each interrupt that did not release the tick.
- **When a render starts early** (`r_echk`, `r_early`): the newest render is pending, so nothing
  is being planned; no render is waiting; chain mode; the pending render's chain has ended
  (`RV_CEID` = `RV_PID`); a tick has ended since its snapshot; that snapshot had both VRAM
  shadows, so the next planning can be suspended; no software interrupt is pending; no body has
  run since the tick end; and the **"at least a frame" rule**: RL_FECCK plus the chain's time in
  the current frame reach a frame, or the chain ran in an earlier frame too. Without the rule a
  render whose planning and chain fit one frame would be snapshotted early and show a state one
  tick older at the same vblank.
- **The start** (`r_estart`): the pending render is parked (`RV_WAIT` = 1, `RV_WBUF` and the other
  `RV_W*` variables), `pf_commit` and `spr_commit` run for the parked view, and `r_render` plans
  the next render into the buffer still shown; a tick release suspends it as in 12.2. `r_wswap`,
  at the top of `r_vertb` and in `r_halt`, commits the waiting render (`r_export`) when the
  shown-buffer bit shows its buffer.
- **Gates.** While `RV_WAIT` is set, `r_strobe` starts no chain, `r_blten` does not set BLTEN,
  `r_ovl_start` arms no overlap deadline and `r_vertb` skips the pending render's checks. After the
  commit the same VERTB (overlap mode, a long tick) or the next tick end starts the chain.
- **`r_strobe`'s contract** (since the review's fix, perf3.md section 8): it returns NE when its
  caller must not set BLTEN: a VERTB became pending while the beam was above `R_STROBE_LINE` (it
  tests INTREQR bit 5 at the top of its wait loop, at every wait step), with the round kept
  (`RV_STRB` stays set); or, under `R_EP`, `RV_WAIT` holds the round. EQ: no round, or the round
  was started or armed late. Its two callers, `r_vertb` and `r_go` (reached from `r_tickend` and
  `r_early`), then skip `r_blten`; each also tests for a pending VERTB before the call, which
  covers the paths without a beam read. The VERTB is taken at once and its `r_vertb` starts the
  round. `r_blten`'s own pending-VERTB branch is reached only by a VERTB a few instructions before
  its test.
- **Modes.** Early planning needs chain mode and `R_YIELD` = 1. `r_tickend` starts no early render.
  In replay builds a VERTB without a body calls neither `r_vertb` nor `r_halt`, so the waiting
  render's commit and the gated chain wait for the next body. m2test.py's `--nest 0` has no early
  render. The planning stack is 1,252 bytes (1,324 before).

---------------------------------------------------------------------------------------------------

## 13. M2 results (emulated)

All figures: PUAE, cycle-exact A1200 (68EC020 at 14.19 MHz, 2 MB chip RAM) unless a line names
another model. The 68030-68060 models are not cycle-exact (function only). Renderer modules pf,
spr and gfx: T0's stubs ("dummy renderer") unless a line names the stand-ins of 13.3.

### 13.1 Lockstep with MAME

Exact replay builds (`m2.py --debug-halt --irqpts`), strict state compare at every dump
(section 8.2's method), the real `blit.s` and `r_main.s`, the working-tree `hal.s` and
`boot.s` (final code of the fix pass, 2026-11-21):

| Scenario | Dumps | a1200 (68EC020) | a1200_030 | a1200_040 | a1200_060 | a1200_ec060 |
|---|---|---|---|---|---|---|
| m1_attract, to vbl 1,800 | 20 | 20 equal | 20 | 20 | 20 | 20 |
| m1_demo, to vbl 6,000 | 34 | 34 equal | 34 | 34 | 34 | 34 |
| m1_stage1, to vbl 4,400 | 29 | 29 equal | 29 | 29 | 29 | 29 |

- Dummy renderer (T0 stubs; with them a planning is never suspended, 12.2). No replay lost
  sync (status +$C4 = 0), no unexpected interrupt.
- m1_stage1 on the A1200: 4,032 renders committed by vbl 4,400 (4,008 from tick-end
  snapshots, 24 VERTB fallbacks), 0 late swaps, 0 anomalies; at the dump of vbl 4,400 the
  displayed tag is 4,400. The other models: 4,017-4,038 commits.
- **With the stand-in renderer of 13.3** (8-plane display, real blit load, VRAM shadow
  pointers set, so plannings are suspended and resumed): 22 runs, every dump equal. m1_stage1
  29 of 29 with loads 1, 12 and 40 (1, 6-28 and 20-95 objects per render, 13.3); load 40 also
  on the four other models,
  with forced segments (`BQ_CHAINBYTES` 2,048: 1,386 extra rounds), with `R_YIELD=0`, and in
  four `M2_STRIPE` builds; m1_attract 20 of 20 (load 40; 16 with `M2_STRIPE`; 12 in direct
  mode, `R_DIRECT=1`); m1_demo 34 of 34 (loads 12 and 40; 40 with `M2_STRIPE`, with and
  without suspension). Load 40, stage 1, A1200: 631 suspensions in 365 renders.
- With the verifier's own stand-in (`build/verify/m2/t2/mods/`, read-only) at the verifier's
  MAME dump points: m1_stage1 8 of 8 (its load 40, `M2_STRIPE`), m1_attract 7 of 7 (its load
  16, `M2_STRIPE`).
- Fast-RAM ranges recorded (+$FC0): none on the A1200; $00200020-$00A00000 on the 68030 model
  (8 MB Zorro II); $40000020-$42000000 (68040, 32 MB Zorro III); $40000020-$48000000 (68060
  and EC060, 128 MB) (before the fix pass; the table now holds 6 ranges, 10.3).
- The M1 build (`m1.py`, BG renderer, the same `hal.s` on its M1 path): m1_attract 20 of 20
  (before the fix pass; the fix pass changed only M2-path code, `ifd M2_BUILD`).

### 13.2 Blit engine

**Random call lists** (scratch test with T0's API-level pixel model: `bq_*` calls of every kind,
objects with shifts, banks, strides and masks, 124-300 calls, 541-1,167 blocks):

| Run | Result |
|---|---|
| direct mode | 0 mismatching words |
| chain mode, BLTEN cleared at every frame start and set at a random line, random extra pauses, self-swap at the end (3 seeds) | 0 mismatching words, 19-28 frames |
| chain mode with forced segments (`BQ_CHAINBYTES` 1,200-6,000: 3-12 rounds through the overflow queue) | 0 mismatching words |
| planted fault in the expected image | caught (1 word) |
| overflow queue too small (2 KB) | 99 calls dropped and counted, the render still ended |

**Spike B harness** (`tools/amiga/blittest.py`, new groups G_E and G_M: 16 jobs; 42 jobs with
step 1's 26; all checks passed, about 1-2 minutes with 12-14 processes):

| Part | What | Result |
|---|---|---|
| E0 | the engine's chain for a 13-call render (48 blits: restore, cells, composition, objects with masks, a stride and a combined restore-and-draw, fills and a copy that cross into the next 64 KB page) against a Python mirror of `blit.s`; the direct-mode result against the blitter model | chain identical (1,600 bytes, 400 instructions, 9,012 CCK unpaused); direct mode = model; unpaused chain = direct mode |
| E1 | CPU BLTEN toggles swept over the whole chain | 16,000 runs (11,322 paused inside a blit), 0 mismatches, BBUSY never lost while paused |
| E2 | copper restarts (COPJMP1 into a list that clears BLTEN) swept over the whole chain | 16,000 runs (9,879 inside a blit in the final run; 9,878 before `bq_arm` moved the code, 13.7), 0 mismatches. One timing record (the job's first restart, before the chain's first blit) took about 24,000 CCK longer than the chain; its picture was exact; reported, not explained |
| E3 | a forced restart before every one of the 400 instructions, twice (blit running / blitter idle) | 800 of 800 runs, 0 mismatches, 0 timeouts |
| E4 | a 417-block render under the frame schedule of that time, the product's until 2026-11-24 (BLTEN off at line 0, on at a scheduled line, extra pauses) set by the test's own display list, the engine's own end and self-swap, 256 runs. Kept as a test of that OLD schedule; the product's schedule since 2026-11-25 (blitter DMA never off) gets no blittest test, because PUAE cannot show the fault: its guards are the static check `tools/verify/blten.py` and the race disk on real hardware ([deferred.md](deferred.md) 64) | 0 mismatches; 3-6 frames per run; the shown bit right at line 2 and at the VERTB entry in 256 of 256 runs; repeated with RBF, COPER and SOFT |
| E5/E6 | the engine writing 4 lists (objects of one width, two widths, two that cross a page, and a mixed render), timed (13.5), then run on the copper | output identical to the mirror; picture = model |
| E7 | blitter idle per block of the engine's formats | 13.5 |

### 13.3 The screen matches the export

A stand-in renderer (scratch, `build/m2/t2/mods/`, version 2 of the fix pass): a playfield
module with the M2 display (8 planes, FMODE 3, the registers of m2-design 3.2, and the
`M2_STRIPE` header of `m2api.i`) that writes each render's tag and its complement into
lines 0 and 1 of its bitmap, and a sprite module that gives each render 1 to 95 objects (W 3,
H 32: 8 blits each) plus restores through `bq_*` (load N: N/2 to 23N/8 objects, chosen by the
tag; load 1: always 1), then writes the tag again into lines 238
and 239 as the render's last blits. Its `pf_snap` sets the VRAM shadow pointers (it reads no
VRAM), so plannings are suspended (12.2). Screenshots are checked with the verifier's checker
(`build/verify/m2/t2/vcheck.py`, run read-only): the top tag must decode, equal the bottom tag
(never a half-drawn buffer) and equal the export's cur slot and status +$F4; the border must
be black from line 50 to 305.

- **20 runs, 4,198 dumps with screenshots** (stage 1 with dense 61-vbl windows, attract,
  demo; 5 CPU models; segments; direct mode; with and without suspension): 4,126 show exactly
  the export's cur render, the other 72 come before the first commit; 0 wrong, 0 half drawn,
  0 with a bad border.
- **The `M2_STRIPE` builds** (7 of the 20 runs, 1,176 dumps, including the verifier's stand-in
  at its own dump points): 0 bad borders, 0 undecodable tags. This is the first blocking item
  of the verification: with `R_STROBE_LINE` 20 a strobe in lines 20-50 skipped the header's
  line-50 tail (12.1).
- **Negative controls** (a planted `r_main.s` with `R_STROBE_LINE` 20 under `M2_STRIPE`,
  scratch `build/m2/t2/fix/plant/`): the verifier's stand-in, 3 bad borders (lines 50-305) and
  3 undecodable tags in 130 dumps (the verifier's original finding, reproduced); this
  stand-in with `R_YIELD=0`, 6 and 2 in 272. With suspension on, the same plant showed no bad
  frame in 272 dumps: the chain then starts at the tick end, and strobes in lines 20-50 (from
  a long-tick VERTB) became rare. The checker caught a planted wrong tag before (98 of 98,
  verifier).
- **Late frame-stripe writes.** Two failures of the first fix-pass run were not strobes: the
  border went wrong from lines 61-157, where a VERTB handler started late and wrote the frame
  stripe's colour mid-frame. Their cause was a fallback render planned inside the handler with
  VERTB masked for more than a frame (now unmasked in a long tick, 12.3), and the handler now
  skips the stripe write after line 40 (10.2). Both gone in the final runs (the 40-object demo
  with `M2_STRIPE`: 116 of 116 dumps right).
- Lag between the dump's vbl and the displayed tag (stage 1): 1-53 vbl at load 12, up to 143
  at load 40.

### 13.4 Shown-buffer margin (G_M)

Display lists toggling the bit every frame; the CPU polls INTREQR through line 0 with
interrupts off (64 frames per variant); then the VERTB handler's first instruction stamps the
beam (64 frames with the CPU in STOP, 64 running a chip-RAM loop):

| | RBF | COPER | SOFT |
|---|---|---|---|
| MOVE INTREQ first: first read showing the new value, line 0 hpos | 2-14 | 12-14 | 2-14 |
| second, after MOVE DMACON (the M2 list) | 12-14 | 12-14 | 12-14 |
| second, then a 256-colour palette load | 14-16 | 14-16 | 14-16 |
| VERTB handler's first instruction, hpos (STOP / loop) | 32 / 34-40 | 32 / 34-40 | 32 / 34-40 |
| bit read in the handler shows the new value | 128 of 128 | 128 of 128 | 128 of 128 |
| margin at the handler's first instruction (M2 list; STOP / loop) | 18 / 20 CCK | 18 / 20 | 18 / 20 |

(Values of the final `blittest.py` run, after `bq_arm` was added: `results.md` of
build/m2/t2/fix/blit; the verifier's re-run gives identical G_M and G_E sections. The run
before `bq_arm` (build/m2/t2/blit) had the first-read ranges of the first row the other way
round, 12-14 / 2-14 / 12-14; the low value 2 moves between the bits from build to build.) The polling loop sees line 0 first at about
hpos 12, so the true landing time can be earlier. The M2 HAL reads the bit only in `r_vertb`,
after the body (stage-1 body mean 1,984 CCK): a margin of about 2,000 CCK (est.). The step-1
estimate of 3-4 CCK for MOVE INTREQ second is not confirmed: the measured margin is at least
18 CCK even at the handler's first instruction. Palette loads after the move delay it by about
2 CCK.

**The check's frame-wrap rule** (performance item 2 step 2, [perf2.md](perf2.md) 7.2). The
emulated V counter steps after hpos 1, so a read in the first colour clocks of line 0 still
reports the line before. `blittest.py` counts a read that first shows the new value as line 0
when its raw line is 312 (the last line: the test's frames have 313), the read before it has
the same raw line, and its hpos is lower; the job's JSON lists such reads as
`reads_at_frame_wrap`. The same pattern on line 311 still fails. Until step 2 the earliest
sighting was hpos 2; with that step's larger `blit.s`, G_M variant 0 sees it at hpos 1 with raw
line 312, after a read at (312, 220), and the report gives hpos 1-14 there. The cause is the
test's sampling phase, which moves with the code layout; G_M does not call the block writers.

### 13.5 Measurement 7: block idle and the real chain writer

**Blitter idle per block** (E7: a 48-block chain against one blit of the same words and channel
mode, chain started at line 30 / line 130):

| Format | Instructions per block | Idle per block, CCK |
|---|---|---|
| AD copy (`bq_copy8`), same width | 5 | 23.9 / 29.9 |
| AD copy, widths alternating (modulos change) | 7 | 32.2 / 40.4 |
| AD cell (`bq_cell`) | 5 | 31.7 / 30.1 |
| D fill (`bq_fill`) | 5 | 24.0 / 30.5 |

Inside the display window (line 130) this matches step 1's fit (5.09 x instructions + 4.37:
29.8 and 40.0 CCK). An object (W 2, H 16, 60 instructions in 8 blocks) takes 2,004-2,081 CCK
on the copper, blits included.

**CPU cost of writing chains** (E5, chip RAM only, the whole call path from the caller):

| List | In the display window, blitter idle | While an ABCD blit runs | Above the window, idle |
|---|---|---|---|
| 24 objects, W 2 | 952 CCK per object (15.7 per instruction) | 1,953 | 867 |
| 24 objects, W 2 and 3 | 1,009 | 2,004 | 928 |
| 24 objects, 2 cross a page | 1,041 | 2,031 | 964 |
| a mixed render (26 calls) | 682 per call | 1,463 | 487 |

- The engine's output is identical to the mirror in every case.
- About 60 instructions per object (58-70; 88 when the pointers are written in full).
- **This is about twice the spike's compact writer** (`tw2_obj`: 402-480 CCK per object with
  its code warm in the instruction cache). The full call path is about 670 bytes of code, far
  more than the 68020's 256-byte instruction cache, so every object fetches its code from chip
  RAM again (about 400 CCK (est.)); the 60 instruction words written cost about 160. A first
  rewrite of the object writer (no multiplies, no memory scratch, movem.l block writes, a
  geometry check that skips unchanged masks and modulos) gained 14 % (1,110 -> 952).
- A batch call (one call for a list of objects, its loop under 256 bytes) or code in fast RAM
  would be needed for the 250-300 CCK per object the design hoped for (est.).

### 13.6 Measurement 9: the overlap mode with real chains, and Amiga-only overruns

m1_stage1, gameplay vbl 760-4,360 (3,600 frames), the stand-in renderer of 13.3 (8-plane
display on), final code. Two kinds of timing build (no halts):
- **replay**: `--irqpts`, bodies at the arcade's interrupt points (as M1's speed runs). An
  Amiga-only overrun is a body the arcade ran while its main loop waited but the Amiga's loop
  was still busy: status +$FF8 (10.3). +$7C counts only the replay's bodies inside a tick
  (the arcade's own overruns).
- **free**: `--scenario` without `--irqpts`, a body at every VERTB. Every body inside a tick
  counts in +$7C; with the dummy renderer it is 0 in this window, so any count is the Amiga's.

"Blocks per frame" = chain blocks of completed renders per frame (blitter work done); +$FFC =
VERTBs that found the next tick released but the main thread still planning; "suspension" =
`R_YIELD` (12.2).

**Replay builds:**

| Load (13.3) | Mode | Suspension | Renders/s | Blocks/frame | S median (p05 / p95) | Deadline hits / overlap frames | Amiga-only overruns (+$FF8) | +$FFC |
|---|---|---|---|---|---|---|---|---|
| dummy (stubs) | sequential | (none) | 50.0 | 0 | 1.151 (1.110 / 1.190) | - | 0 | 0 |
| dummy (stubs) | overlap | (none) | 50.0 | 0 | 1.151 (1.110 / 1.190) | 0 / 0 | 0 | 0 |
| 1 | sequential | on | 50.0 | 41.0 | 1.064 (1.020 / 1.133) | - | 0 | 0 |
| 1 | overlap | on | 50.0 | 41.0 | 1.063 (1.020 / 1.132) | 0 / 0 | 0 | 0 |
| 12 (6-28 objects, mean 17) | sequential | on | 13.8 | 47.5 | 1.064 (1.017 / 1.134) | - | 0 | 0 |
| 12 | overlap | on | 15.1 (+9 %) | 51.9 (+9 %) | 0.533 (0.464 / 1.107) | 0 / 2,254 | 0 | 0 |
| 40 (20-95 objects, mean 57) | sequential | on | 4.2 | 49.8 | 1.062 (1.014 / 1.133) | - | 0 | 0 |
| 40 | overlap | on | 4.5 (+6 %) | 56.2 (+13 %) | 0.491 (0.457 / 1.086) | 0 / 2,662 | 0 | 0 |
| 12 | sequential | off | 13.8 | 47.4 | 1.063 (0.865 / 1.135) | - | 0 | 0 |
| 12 | overlap | off | 15.0 | 51.9 | 0.531 (0.464 / 1.105) | 9 / 2,252 | 0 | 0 |
| 40 | sequential | off | 4.5 | 50.9 | 1.059 (0.213 / 1.133) | - | **368** | 156 |
| 40 | overlap | off | 5.9 | 56.0 | 0.488 (0.203 / 1.073) | 399 / 1,034 | **331** | 175 |

**Free-running builds** (3,600 bodies in the window):

| Load (13.3) | Mode | Suspension | Ticks | Bodies inside a tick (+$7C) | +$FFC | Renders/s | Blocks/frame | Deadline hits / overlap frames |
|---|---|---|---|---|---|---|---|---|
| dummy | sequential / overlap | (none) | 3,600 / 3,600 | 0 / 0 | 0 / 0 | 50.0 | 0 | - / 0 |
| 12 | sequential | on | 3,600 | 0 | 0 | 13.8 | 47.7 | - |
| 12 | overlap | on | 3,600 | 0 | 0 | 15.1 (+10 %) | 51.8 (+9 %) | 0 / 2,261 |
| 40 | sequential | on | 3,600 | 0 | 0 | 4.1 | 50.2 | - |
| 40 | overlap | on | 3,600 | 0 | 0 | 4.6 (+12 %) | 56.2 (+12 %) | 0 / 2,657 |
| 12 | sequential / overlap | off | 3,600 / 3,600 | 0 / 0 | 0 / 0 | 13.9 / 15.1 | 47.7 / 51.8 | - / 8 of 2,262 |
| 40 | sequential | off | **3,332** | **268** | 190 | 3.9 | 52.8 | - |
| 40 | overlap | off | **3,398** | **202** | 148 | 6.1 | 56.3 | 299 / 901 |

- **The verifier's finding stands for the code it checked**: the old "Amiga-only overruns 0"
  came from replay builds where the old counter could not count (the VERTB that owes the body
  runs no `r_vertb`). With real counters, the old scheduler (suspension off) loses 268-368
  ticks in 3,600 frames at 20-95 objects per render, the planning being on the critical path
  (+$FFC 148-190: the VERTBs that found the main thread still planning after the release).
  The verifier measured 513 / 440 with its own heavier stand-in.
- **With suspended planning, criterion 4 of m2-design 11 holds at every load measured**:
  sequential S median 1.062-1.064 (>= 1.05; p05 >= 1.014), 0 Amiga-only overruns and 0
  delayed ticks in both kinds of build, from 1 to 95 objects per render. The suspension costs
  some display rate in the heaviest replay case (4.2 against 4.5 renders/s at load 40:
  the planning now gets only the time the ticks leave) and is neutral at load 12.
- **Overlap gain** (suspension on): +9-10 % renders and +9 % blitter work at load 12;
  +6-12 % renders and +12-13 % blitter work at load 40, against the +25-35 % capacity the design
  estimated. S of the overlapped ticks 0.49-0.53, as section 1.1 predicts. The deadline never
  fired with suspension on (without it: 8-9 hits at load 12, 299-399 at load 40, where planning
  delayed the ticks): the prediction holds when ticks start on time.
- **`RT_OVERRUN` now counts** (12.4): 0 in every stage-1 run, also with the deadline turned off
  (`R_DL_PCT` = 400: the overlapped stage-1 ticks still fit in their frame). On m1_demo, whose
  arcade ticks are often long, it counts 7 (load 12) and 8 (load 40) with the deadline, 15 and
  26 without it; there it includes the arcade's own overruns that fall into an overlapped
  tick.
- **Not solved: fallback renders in long ticks.** On m1_demo (exact builds, whole run to vbl
  6,000) +$FF8 is 16 (load 12) and 26 (load 40) against 2 with the dummy renderer, with +$FFC = 0.
  These are not tick-end plannings; most likely (est., not isolated) the 89-233 fallback
  renders planned inside the VERTB handler during long ticks, which take CPU time from a
  CPU-bound long tick. The same effect adds 2-3 bodies inside the game's first two ticks at
  boot in the playable build at load 40 (13.7).
- These are synthetic chains; T6 repeats the measurement with T1's and T3's real renders.

### 13.7 Other costs and checks

- S with the dummy renderer (bitplanes off): m1_stage1 median 1.151 in the gameplay window
  (13.6), 1.149 over the whole run before the fix pass (M1 without a renderer: 1.15).
- VERTB handler mean 2,979 CCK in stage 1: body 1,984, `r_vertb` 784 (M1's `bg_frame` stub:
  141-147), HAL own 228. Empty-tick floor 236-242 CCK (M1: 178-185; the tick-end path is
  longer). (Before the fix pass; it added a flag test per VERTB and two byte stores per tick
  end, and in `M2_STRIPE` builds one beam read per VERTB.)
- **Chain starts** (stage 1, load 40, A1200): 2 strobes waited for `R_STROBE_LINE`, 4 rounds
  were armed for the next frame (strobe past `R_STROBE_END`), in 365 renders. In a deterministic
  attract stretch at load 40 about a quarter of the plannings ended in lines 305-312, and the
  debug log of the first fix-pass build showed one strobe that crossed into line 0 and then
  waited to line 20 with the VERTB pending; `r_go` and `bq_arm` now cover both cases.
- **Front-end time** (`RL_FECCK`, status +$F0) is the CPU time of all of a planning's
  segments, nested interrupt handlers included; maximum 198-199k CCK at load 40 in stage 1.
  The negative values the verifier found (long fallback renders with VERTB masked) are gone
  with the unmasked fallback, and a segment is clamped at 0. The largest backward step of the
  HAL clock (+$DC) is now under 600 CCK in every run: 491-560 in T2's runs, up to 581 in the
  verifier's (`M2_STRIPE` builds), 30-420 on the 68030-68060 models (before: up to 70,720, a
  lost frame).
- **Playable builds** (no scenario, overlap on by default, 3,908 frames of the attract cycle):
  dummy, load 12 and load 40 all run without a crash or an unexpected interrupt; 2,103 and
  2,519 overlap frames with load; bodies inside a tick 3, 4 and 6. The extra ones at load 40
  are in the game's first two ticks (busy 153k and 92k CCK against 89k with the dummy), where
  the first render is a fallback planned inside the VERTB handler (13.6, the open item).
- The renderer's stack: 1,328 bytes now (the scheduler's variables grew by 32 bytes); 289
  bytes peak measured before the fix pass, plus 60 bytes of registers and an exception frame
  while a planning is suspended.
- Payload of the playable build with the stub renderer modules: 148,356 bytes (147,944 before
  the fix pass: +412 for the suspension, `r_go`, `bq_arm` and the counters), 42,356 bytes free
  in the HAL region; an exact replay build of m1_stage1 (with its interrupt-point tables)
  leaves 24,052.
- **blittest** (`--groups m2`, 16 jobs, after `bq_arm` was added): all checks passed (38 s,
  12 processes). E0, E1, E3 and E4 are identical to T2's final run; E2 has 9,879 instead of
  9,878 runs paused inside a blit; the writer costs of E5 moved by at most 0.3 % (952.0
  instead of 949.2 CCK per object): the engine's code addresses moved. G_M: the same values
  (margin 18 / 20 CCK); only the first-read range of "MOVE INTREQ first" (2-14 or 12-14)
  changed bits. The single E2 timing outlier repeats exactly (e2_0, first restart, 33,624
  CCK; picture exact).
- Hardware test disk: no CPU or cache code changed in the fix pass (`cpu.s`, `boot.s` and
  `src/hwtest/` untouched); `hwtest.py build` still gives SHA-1
  b9e5b9c900977e535448a597dc58360969c17d9e, the disk of H2 and of the verifier's baseline run
  (10 of 10 models equal).
- The M1 build path (`m1.py`, outputs redirected to a scratch folder): its payload is
  byte-identical to the one the verifier ran in exact lockstep (20 of 20), so the fix pass
  left the M1 path unchanged.

### 13.8 Resume pass (2026-11-21): re-verification, long ticks, late swaps, boot caches

All figures emulated (PUAE). The other step-2 tasks ran in parallel with this pass and changed
their working-tree files during it (`pf.s`, `spr.s`, `m2run.py`, `m2check.py`). So every test
here with the real renderer uses a frozen copy of the modules T6 accepted: T6's saved originals
(`build/m2/t6/orig/`) plus T6's two equates in `spr.s` (`SPR_YOFF` 24, `SPR_WIN_Y0` 0), in
`build/m2/t2/r2/mods/`.

**The tree as found.**
- With that copy, `m2.py --all` gives all 11 ADFs (playable, five exact, five timing)
  byte-identical to T6's accepted set. So T2's files were exactly what T6 accepted, and T6's
  results (m2.md 2-4) held for them unchanged (the emulator is deterministic).
- Dummy renderer (T0 stubs, real `blit.s` and `r_main.s`): m1_attract 20 of 20, m1_demo 34 of 34,
  m1_stage1 29 of 29 dumps equal; m1_stage1 29 of 29 on a1200_030, a1200_040, a1200_060 and
  a1200_ec060.
- `blittest.py`, all 42 jobs: all checks passed. G_E and G_M equal the final run of 13.2-13.5
  (E5: 952.0 CCK per object, display window, blitter idle; shown-bit margin 18 / 20 CCK on RBF,
  COPER and SOFT). Measurement 7 stands.
- `cpu.s` is H2's current version (with `cpu_mmutest`); the hardware test disk rebuilds
  bit-identically (`hwtest.py build --out` a scratch folder: SHA-1 b9e5b9c9..., build 385871),
  so H2's emulated baseline of 10 models applies unchanged.

**Long ticks: `R_LONGTICK`** (12.2, 12.3). T6's m1_demo timing run had 31 Amiga-only overruns.
Eight of them came at screen changes (vbl 220, 424, 1,080 four times, 5,886 twice). There the
arcade's own tick spans 3 bodies (m1-reference: 2-3 bodies at vbl 218, 421, 676, 1,078 and
5,883). The renderer acted at the first or second busy body inside those ticks:
- it planned a VERTB fallback inside the handler (272k CCK at vbl 1,080);
- or it completed a suspended tick-end planning inside the handler (plannings of up to 1.07 M
  CCK);
- or it set BLTEN, which slows a CPU-bound tick to about 0.43x.

The Amiga tick then ended frames after the arcade's. How long the two kinds of long tick last on
the arcade (MAME, full2, 193,123 ticks; `nirq` = vblank intervals the tick spans):

| | 1 | 2 | 3 | 4 | 5 | 45 or more |
|---|---|---|---|---|---|---|
| ticks without a scripted wait | 192,951 | 130 | 7 | 1 | 1 | 1 (81: the bonus-scene wait that `cpu_frames.lua` misses) |
| ticks with a scripted wait | - | - | - | - | - | 32 |

(The M1 scenarios agree: no overrun longer than 5, scripted waits of 34 or more in m1_demo.) So a
CPU-bound tick has at most 4 bodies inside it, and a scripted wait at least 33. With
`R_LONGTICK` = 6 the renderer acts in every scripted wait (4 frames later than before) and in
no overrun. Results: below (final runs).

**What still causes Amiga-only overruns outside gameplay** (m1_demo: boot, vbl 5,199-5,226 and
5,510-5,566). These are scripted waits.
- In replay builds, the arcade bodies inside a wait are delivered at the wait loop's PC
  (breakpoints), so they need the main thread to run. A fallback planning inside the handler
  (96-459k CCK in m1_demo's wait at tick 2,108) blocks the main thread, so the replay falls
  behind.
- After the wait it catches up at 4-6 bodies per frame, and every VERTB of the catch-up counts
  as an Amiga-only overrun.
- In a playable build the bodies nest on the planning at every VERTB, so the wait itself ends
  on time. Only the tick after it can start late, if a planning in the handler is still running
  when the wait ends (at most one planning).
- A fix needs the wait's end. Either the planning in the handler is suspended at the body that
  ends the wait (the wait loops poll timer words at A5+$17AE-$17CA, analysis/code-map.md 6), or it is
  planned in time slices. Open (14).

**Late swaps: the counter, and a deliberate test.**
- **The old counter missed the usual case.** It counted a late swap only when the done id had
  been seen in an earlier frame. In sequential mode a missed deadline shows as "done id first
  seen at VERTB k + 1, bit still old, commit at k + 2", which it did not count. So the "0 late
  swaps" of 13.1 and m2.md proved little.
- **The new condition** (12.3): the id is visible and was written before this frame's line 0,
  i.e. it was seen in an earlier frame, or BLTEN has not been set yet in this frame.
- **A false-positive source in its first version.** That version counted 24 late swaps in each
  of m1_demo and m2_attract_pics. A diagnostic copy of `r_main.s`/`blit.s` logged every count
  (scratch, `build/m2/t2/r2/diag/`), and its display lists also wrote ADKCON:
  - bit 0 = 1 in list B (a second shown-buffer marker, independent of COPER);
  - bit 1 cleared at line 0 and set right after the end block's `MOVE COP1LCL`.

  ADKCON's audio-modulation bits do nothing without audio DMA, and ADKCONR reads them back. In
  every logged case, ADKCON agreed with COPER (the old list was on screen) and bit 1 showed the
  swap move had run after line 0 of the current frame. Each was a VERTB fallback planned inside
  the handler whose planning ended just after line 0, with the VERTB pending and masked. Its
  `r_blten` stamped BLTEN with the old frame number, and the chain then ended inside the new
  frame.
- `r_blten` now counts a pending VERTB as the next frame (as `hal_now` does). After that fix the
  diagnostic logged 0 late swaps in both scenarios.
- **The deliberate test** (`BQ_LATE` = 4, every 4th render's swap one frame late; m1_stage1, real
  renderer copy):
  - timing build: 200 renders forced late in the run and `RT_LATESEEN` (the rule of that time) = 200, so there are no
    false counts and no unforced deadline misses. Each forced render was committed 1 frame
    (197) or 2 frames (3) after its done id was seen; 0 anomalies (`RV_ANOM`). The display rate
    falls from 9.12 to 8.44 renders per second (vbl 760-4,360): the lost frame of every 4th
    render;
  - exact build, with the standard dumps plus every vbl from 3,000 to 3,060: lockstep 29 of 29
    (30 of 30 against the dense reference); all 84 checked frames equal their export slot, 0
    frames showing a render that is in no slot.

**Boot: caches on during the unpacking** (10.1). Frames the unpacking takes (status +$80; exact
m1_stage1 build with the m2 store, turbo floppy, real renderer copy):

| Model | T6 (`cpu_setup` after the unpacking) | now (before) | lockstep, pen-exact (now) |
|---|---|---|---|
| a1200 (68EC020) | 1,510 | 1,510 | 29 / 29, 24 / 24 |
| a1200_030 | 939 | 939 | 29 / 29, 24 / 24 |
| a1200_040 | 4,832 | **1,405** | 29 / 29, 24 / 24 |
| a1200_060 | 4,832 | **1,405** | 29 / 29, 24 / 24 |
| a1200_ec060 | 4,291 | **1,188** | 29 / 29, 24 / 24 |

PUAE's 68040/68060 timing is approximate, so the factor (about 3.4x) is not a prediction for the
TF1260. On a 68020/68030 nothing changes, because the bootblock's CACR already enables the
instruction cache. The M1 build path with this `hal.s`: m1_attract 20 of 20. The test disk's
emulated reports (`hwtest.py run --out` a scratch folder) are byte-identical to H2's baseline on
a1200, a1200_040, a1200_060 and a1200_ec060.

**Final code, all checks** (the code as delivered; real renderer copy; `m2.py --all` set).

| Scenario | Lockstep (dumps) | Pen-exact (checked frames) | MAME-exact |
|---|---|---|---|
| m1_attract | 20 / 20 | 15 / 15 | 15 / 15 |
| m1_demo | 34 / 34 | 29 / 29 | 29 / 29 |
| m1_stage1 | 29 / 29 | 24 / 24 | 24 / 24 |
| m2_attract_pics | 269 / 269 | 264 / 264 | 264 / 264 |
| m2_stage1_long | 206 / 206 | 201 / 201 | 201 / 201 |

- Every MAME comparison above is made against dump pairs. The scheduler change moves the
  renders, so the displayed tags differ from T6's runs. The dense M1 references and the M2
  references were therefore completed by small headless MAME runs that hold only the missing
  pairs (`build/m2/t2/r2/ref/*_sup`, `*_sup2`); no frame needed the capture-stream fallback.
- Not checkable: 25 of the 558 dumps, 5 per scenario (vbl 0, 1, 2, 3 and 10, before the first
  commit). T6 had 23: in m1_demo and m2_attract_pics its first commit came before vbl 10,
  because a fallback was planned inside the boot's first tick.
- m2_attract_pics was checked with `--rule cur`. In 4 of its frames (vbl 102, 2,100, 2,102,
  2,104) the VERTB handler started at about line 35, so the frame stripe began mid-zone. T4's
  current checker then reads the lower stripe rows as a "tag stripe" and finds no slot, but
  the picture equals the cur slot in all 4 (0 differing pixels). Why the handler started late
  is in 14 (`r_strobe`).
- Dummy renderer: m1_attract 20 / 20, m1_demo 34 / 34, m1_stage1 29 / 29; m1_stage1 29 / 29 on
  a1200_030, a1200_040, a1200_060 and a1200_ec060.

Timing replay builds, sequential (the M2 baseline). Gameplay windows: m1_stage1 vbl
760-4,360, m2_stage1_long 549-11,100. Whole runs include boot, attract and demo.

| | m1_attract | m1_demo | m1_stage1 | m2_attract_pics | m2_stage1_long |
|---|---|---|---|---|---|
| renders per second in the window, T6 / now | 24.6 / 24.6 | 18.3 / 18.1 | 9.07 / 9.12 | 18.3 / 18.1 | 8.09 / 8.16 |
| S median (p05), gameplay window | - | - | 1.053 (1.005) | - | 1.076 (1.009) |
| Amiga-only overruns (+$FF8), window, T6 / now | 0 / 1 | 31 / 24 | 0 / 0 | 20 / 14 | 0 / 0 |
| the same, whole run, T6 / now | 1 / 5 | 31 / 24 | 10 / 13 | 29 / 23 | 11 / 15 |
| late swaps (`RT_LATESEEN`, the old rule), whole run | 0 | 1 | 0 | 1 | 0 |
| ticks delayed by the renderer (+$FFC) | 0 | 0 | 0 | 0 | 0 |

- At screen changes the Amiga-only overruns are gone (m1_demo vbl 220, 424, 1,080 and 5,886:
  8 -> 0).
- The rest come from scripted waits (above) and from boot. At boot all three scenarios that
  start from the title (m1_attract, m1_stage1, m2_stage1_long) now count 4 at vbl 7: the
  Amiga's tick 1 runs about 6-7 frames against the arcade's 3. T6's run shows the same tick
  taking 4-5 frames. It counted none there, because the fallback planned inside tick 0 had
  already put the replay behind. The renderer stays out of these two ticks (CPU-bound
  overruns of 4 and 3 bodies). Why tick 1 is now 2 frames longer is not isolated (est.: a
  memory-bound initialisation tick under the 8-plane display's DMA).
- The two late swaps over all runs (in 2,172 and 1,999 commits) are most likely real deadline
  misses (est.). The corrected counter counted exactly the forced ones in the `BQ_LATE` test,
  and the false-positive path found above is fixed. Each one only delays its commit by a frame:
  the commit keys on the shown-buffer bit.

**Measurement 9 again** (overlap mode, `R_OVERLAP` = 1, final code, real renderer copy, against
the sequential runs above):

| | Renders per second (gain) | S median (p05) | Overlap frames | Deadline hits | Amiga-only overruns |
|---|---|---|---|---|---|
| m1_stage1, replay | 9.57 (+4.9 %) | 1.026 (0.462) | 1,204 of 3,601 | 0 | 0 |
| m2_stage1_long, replay | 8.41 (+3.1 %) | 1.048 (0.474) | 3,081 of 10,552 | 0 | 0 |
| m1_stage1, free-running (a body every VERTB) | 9.46 against 9.04 (+4.6 %) | - | 1,204 | 0 | 0 bodies inside a tick |

The integration's final figures, with its builds' boot options (`--force-vbl 2 --boot-line 61`;
here the `--all` options `0 / -1`), are 9.79 against 9.36 (+4.6 %) for m1_stage1 and 8.44 against
8.07 (+4.6 %) for m2_stage1_long ([m2.md](m2.md) 4.1); its first attempt had measured +6.0 % and
+4.6 %. The gain moves by a few points with the boot phase.

---------------------------------------------------------------------------------------------------

## 14. M2: re-run, and open points

```sh
PY=tools/.venv/bin/python
# exact build (real engine and scheduler, stub renderer modules), run, lockstep
$PY tools/build/m2.py --hal work --boot work --shim off --store none --modules all=stub,blit=real,r_main=real \
    --debug-halt --scenario tools/scenarios/m1_stage1.json --irqpts build/m1/irqpts/m1_stage1/irqpts.csv \
    --out build/m2/t2/lock/a1200_m1_stage1.adf
$PY tools/build/m1run.py run --adf build/m2/t2/lock/a1200_m1_stage1.adf --frames 16000 --turbo --dump-png \
    --out build/m2/t2/lock/a1200_m1_stage1 --dump-vbl 0,1,2,3,10,30,60,120-600/60,900-4400/300,4400 --until-vbl 4401
$PY tools/build/m1run.py lockstep --run build/m2/t2/lock/a1200_m1_stage1 --ref build/m1/ref/m1_stage1
# the same on another CPU model: build/m2/t2/m1acc.py (m1run.py with env M1MODEL=a1200_060 ...)
# timing: the same build without --debug-halt, then run --frame-log, speed (section 7)
# blit engine and shown-buffer margin (G_E, G_M), and step 1's spike groups as a regression
$PY tools/amiga/blittest.py --groups m2 --out build/m2/t2/blit --jobs 12
$PY tools/amiga/blittest.py --out build/m2/t2/blit --jobs 12        # all 42 jobs
# the engine group through the list entry points (performance item 2 step 2; a job of m2accept.py)
$PY tools/amiga/blittest.py --groups m2 --lists --out build/perf/step2w/blit_lists
```

Resume pass (13.8; scratch, not tracked, all in `build/m2/t2/r2/`):
- `mods/` holds the frozen renderer modules.
- `lock.sh TAG SCEN MODEL stub|real` does an exact build, run and lockstep, on any model through
  `m2acc.py`.
- `final.sh SETDIR` is T6's acceptance recipe on an `m2.py --all` set; `time.sh` does the timing
  runs (always with `mods/`).
- `refs_sup.sh` makes the supplementary MAME references (the dump pairs the checks need,
  `ref_need.json`).
- `late.sh N` is the `BQ_LATE` test; `batch_final.sh` runs everything on the final code;
  `tsum2.py` gives the summaries.
- `diag/` has the logging copies of `r_main.s` and `blit.s` (ADKCON markers).

```sh
M=build/m2/t2/r2/mods
$PY tools/build/m2.py --all build/m2/t2/r2/fin2 --modules pf=$M/pf.s,spr=$M/spr.s,gfx=$M/gfx.s --jobs 6
build/m2/t2/r2/final.sh build/m2/t2/r2/fin2        # criteria 1-4 on the set
build/m2/t2/r2/late.sh 4                           # the late-swap path (BQ_LATE = 4)
```

Scratch scripts of these results (not tracked): `build/m2/t2/lock.sh`, `time.sh`,
`time2.sh`, `tagrun.sh`, `tagcheck.py`, `m9.py`, the stand-in modules in
`build/m2/t2/mods/`, the random engine test in `build/m2/t2/bqchain/`. Fix pass (13.1, 13.3,
13.6, 13.7): `build/m2/t2/fix/` with `lock.sh`, `tag.sh` (exact build, dense dumps, lockstep,
the verifier's screen checker), `vrun.sh` (the verifier's stand-in and references),
`time.sh` (`replay` or `free` timing runs), `demo_ov.sh`, `play.sh`, `m9f.py` (the tables of
13.6), `st2.py` (status and scheduler counters of a dump), `plant/` (the negative control),
`dbg/` (an event-logging copy of `r_main.s`), `m1w.py` (the M1 path into a scratch folder).

**Open points.**
- **Front-end cost.** The chain writer costs about 950-1,040 CCK per object from chip RAM
  (13.5). Planning no longer delays a tick (12.2), but its cost still sets the display rate:
  about 2,000 CCK of CPU per object for the stand-in's restore and draw (interrupts
  included), so a 50-object render needs about 100k CCK, more than two frames of the time
  stage-1 ticks leave (est.). With the real renderer, T6 measured 159k CCK of front end per
  render in stage-1 play (328k in 2P), with draw blocks 2.2k per drawn object (m2.md 4.3). A batch call
  `bq_objects`, whose loop fits the 68020's instruction cache, or code in fast RAM, is the T2
  part of that lever (M7; T6 did not adopt `bq_objects` for M2). Performance item 2 step 2 added
  `bq_objects` and two more list calls (section 11): 1,883 -> 1,629 CCK per drawn object in 1P
  stage 1 (trace builds, emulated; perf2.md 7.2). The object writer's own loop (`bq_e_object`,
  about 530 bytes on its common path) still does not fit the cache.
- **Plannings inside the handler during scripted waits** (13.8). `R_LONGTICK` keeps the renderer
  out of the arcade's own short overruns, which removed the Amiga-only overruns at screen
  changes. What remains (m1_demo: at boot and after two scripted waits) is the wait itself:
  - in replay builds a planning inside the handler blocks the main thread, so the bodies the
    replay delivers at the wait loop's PC fall behind, and the catch-up after the wait counts
    overruns;
  - in a playable build the tick after a wait can start late by the rest of one planning.

  Fix: suspend the planning at the body that ends the wait (the wait loops poll timer words at
  A5+$17AE-$17CA), or plan in time slices. A nested VERTB during such a planning also overwrites
  the HAL's per-handler timing variables (statistics only).
- **Planning code must read only the snapshot** after `pf_snap` / `spr_snap` (12.2); `m2api.i`
  states the rule since T6.
- **Overlap gain** with the real renderer: T6 and 13.8. The playable build keeps it on, as
  decided (13.1-D).
- **Shown-buffer bit**: COPER since T6 (12.6); `R_SHOWN_BIT = 4` in `m2api.i`.
- `r_strobe` still waits for `R_STROBE_LINE` when a long-tick or overlap VERTB handler ends
  before it (up to about 11 lines, 43 in `M2_STRIPE` builds). When a planning inside the handler
  ends just after line 0 (13.8), it waits with the next VERTB pending, so that frame's handler
  and body start up to 20 lines late. `r_go` avoids this at the tick end; a pending VERTB
  could instead leave the round to the next handler.
- **Late swaps**: the counter is correct since 13.8, and `BQ_LATE` exercises the path on
  target. Real deadline misses seen in the game runs of 13.8: see there.
- `r_vertb` costs 784 CCK per frame with the stub renderer (1.1 % of a frame); it could be
  trimmed (fewer timestamp reads, a cheaper commit copy).
- The overflow queue (rounds beyond two chain buffers) is exercised only by the random engine
  test and the forced-segment runs (`BQ_CHAINBYTES`); the game has not needed it yet (T6:
  attract pictures and wipes).
- Not done here: the relocation-aware replay register hash of m2-design 15.3 (not in T2's list;
  spike F's copies have it).
- Real hardware: the M2 game has not run on it. The 68040/68060 cache handling (`cpu.s`, the
  bootblock's CPUSHA, and since 13.8 the instruction cache on during the unpacking) is untested
  against real caches (risk R10); the test disk's run 2 ran `cpu_detect` and `cpu_setup` on the
  author's TF1260 (m2.md 5).
