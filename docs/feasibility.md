# Mug Smashers on the Amiga: Phase 0 feasibility conclusion

Date: 2026-11-20. Scope: the arcade game Mug Smashers (Electronic Devices Italy), ported to
the Commodore Amiga as bootable DD floppies, ideally by running the **original 68000 game code**
natively behind a thin Amiga hardware layer (HAL), with every asset converted at build time from
the user's own ROMs.

This document summarises six Phase 0 investigations. Each was checked by an independent verifier,
using different methods and fresh emulator runs; the corrections are already applied in the
detailed reports:

| Area | Report | Verification |
|---|---|---|
| CPU budget per frame | [analysis/cpu-budget.md](analysis/cpu-budget.md) | confirmed with corrections (A500 blitter assumption was optimistic) |
| Code map and relocation | [analysis/code-map.md](analysis/code-map.md) | confirmed with corrections (init-image constants, dead code) |
| Video usage profile | [analysis/video-profile.md](analysis/video-profile.md) | confirmed with corrections (bonus-scene sprites, per-run figures) |
| Graphics assets | [analysis/gfx-assets.md](analysis/gfx-assets.md) | confirmed with corrections (A1200 memory margin, A500 reduction factor) |
| Sound system | [analysis/sound.md](analysis/sound.md) | confirmed with corrections (prefetch PCs, Z80 emulation cost) |
| Amiga toolchain and harness | [toolchain.md](toolchain.md) | confirmed with corrections (minor) |

How to read the numbers:
- **Measured** means counted in MAME or in the PUAE Amiga emulator on the datasets below.
- **(est.)** means derived from measurements with a stated model. Estimates carry a range.
- **Datasets:** the user's 1-player recording, about 34,000 frames covering stages 1-3. Bot runs
  (1P and 2P, deterministic) supply the worst cases.
- **Stages 4 and later have no data at all.**
- No measurement was made on real Amiga hardware. All Amiga figures come from the PUAE (WinUAE
  5.3.1) core.

---------------------------------------------------------------------------------------------------

## 1. Verdict

**The port is feasible on the A1200, and its main idea holds: the original code runs natively.**
- The game is compiled C. Every hardware access already goes through about a dozen small
  routines, and it never reads video, palette or sprite RAM back.
- On a 2 MB A1200 the 512 KB program ROM can sit at its original address $000000 in chip RAM. No
  relocation is needed: 11 mandatory operand patches, 1 interrupt-mask patch, and 97 optional
  sound-capture patches.

**The CPU is not the A1200's problem; the blitter and chip RAM are.**
- The arcade logic needs at most 67-69 % of a 12 MHz 60 Hz frame (measured). It never overran a
  frame in 97,000 gameplay ticks.
- An A1200 runs it at about 0.98-1.78x the arcade CPU's speed (est.).
- The game draws 120-180 sprite pieces of 16x16 per frame (p50, from the 1P recording to the 2P
  bots). Drawn naively as individual BOBs, the world pieces alone are 2.4-7.9x over the 50 Hz
  blitter budget (est. from measured blit rates). The A1200 at 8 planes is the worst case,
  because the AGA blitter is no faster than the OCS one. The renderer therefore needs:
  - a static HUD,
  - object-level (metasprite) blits,
  - dirty-rectangle redraw,
  - probably a 25 Hz display in busy scenes.
- Chip RAM fits the stage 2 tile cache only with a lean display design (est.).

**The A500 with 512 KB chip + 512 KB slow RAM is possible only with compromises: playable, not
arcade-perfect.** The original code still runs, through a build-time relocator of about 87
patches plus 47 IO patches. But three things must change:
- a **much smaller graphics set** (8-18x fewer tiles per stage, generated from the ROMs at build
  time) or a RAM expansion;
- a 32-colour display at about 25 Hz;
- 2-3-voice music.

**A 512 KB chip-only A500 is not feasible with this approach.** The program image and the
arcade work RAM alone fill its memory.

---------------------------------------------------------------------------------------------------

## 2. Per-target verdict

### 2.1 Summary

| | **A1200** (AGA, 68EC020 14 MHz, 2 MB chip, KS3.1) | **A500** (OCS, 68000 7.09 MHz, 512K chip + 512K slow) | **A500 512K chip only** |
|---|---|---|---|
| Overall | **Yes, with renderer compromises** (frame rate in busy scenes) | **With heavy compromises** (reduced graphics, 32 colours, 25 Hz, reduced music) | **No** |
| CPU (game logic) | Yes: 35-66 % of a 50 Hz frame worst case (est.) | Yes at 50 Hz logic (game 17 % slower), if the blitter load is kept down | same CPU as left, irrelevant |
| Video: colours | Exact (≤ 127 colours per frame, 256 AGA registers) | 32 per-scene colours; reduction needed on almost every frame | - |
| Video: playfields | 1 scrolled playfield with BG+FG composited; dual playfield only for the elevator | same, 4-5 planes | - |
| Video: sprites | BOBs: metasprite blits + dirty rectangles + static HUD; AGA sprites optional for the 2 players | BOBs of pre-composed objects; hardware sprites for small items | - |
| Sound | Faithful: new 68k sequencer for the original song format, sampled FM instruments, 8 voices software-mixed into 2 channels, 2 SFX channels | Reduced: 2-3 music voices in hardware, SFX steal channels | - |
| Memory | Fits, margin small: 1,428 KB free chip; graphics need 664-824 KB at stage 2 | Original graphics do not fit: 66-156 KB left vs 357-552 KB needed | Program + work RAM ≈ 504 KB of 512 KB |
| Disks | **3 DD** (0.5-0.9 MB spare, est.) | **2-3 DD** (est., depends on the reduced set) | - |

### 2.2 A1200 (AGA, 2 MB chip, no fast RAM): **yes**

**CPU** ([cpu-budget.md](analysis/cpu-budget.md)):
- **Arcade load, measured.**
  - 1P recording: mean 63.6k of 200k cycles per tick, p99 103.2k, worst 134.6k.
  - 2P bot: worst 138.0k.
  - 0 overruns in about 31,000 1P and 66,000 2P gameplay ticks.
- **A1200 speed, modelled.** S = 0.98-1.78x the arcade 68000, central about 1.3 (est.). The model
  counts chip-RAM accesses at 8-10 clocks and a 256-byte I-cache hit rate of about 70 %.
- **Budgets (est.):**
  - 50 Hz logic, one tick per frame: worst tick 35-66 % of a frame. About 77 % at a pessimistic
    corner (S 0.84). **Robust.**
  - Arcade-speed 60 Hz logic on a CIA timer with a 50 Hz display (buffered): worst 39-76 %. This
    is **conditional**: with a saturated blitter it reaches about 103-120 %.
- **On top of the logic (est.):**
  - the music mixer: 15-30 %, budgeted pessimistically for a chip-RAM-only machine;
  - tile-cache refills: about 4-10 % mean, and up to 20-40 % in the worst second.
- **The worst seconds can therefore exceed 100 %.** This has to be measured in milestone 1. The
  levers are cache prefetching, fewer mixed voices, 50 Hz logic, and the metasprite hook
  (-20 % of logic time).

**Video** ([video-profile.md](analysis/video-profile.md)):
- **Colours: exact.**
  - Per frame (measured): ≤ 127 distinct 24-bit colours, ≤ 204 colour-RAM entries, and ≤ 16
    arcade palettes in 98.5 % of frames.
  - Scheme: treat the 256 AGA registers as 16 banks of 16. Store graphics as 4 bpp and write the
    bank number into the upper 4 planes at draw time.
  - Open point: in stage 1 the tile palettes total 17 (12 FG + 5 BG). They must not co-occur on
    screen, or two of them must be merged at conversion time.
- **Playfields.**
  - Both tilemap layers share one X scroll. It moves right only, in 2.5-6.6 % of frames, at
    2-4 px per frame (measured).
  - Tilemaps change one 15-tile column at a time.
  - BG and FG can therefore be composited into **one scrolled playfield**, fed by column
    streaming. Two scenes need special handling: the stage 3 elevator (vertical BG scroll under
    a fixed FG) and the 2P bonus scene (FG hidden). Use dual playfield or a scene mode there.
- **Sprites, the hard part.** Measured per action frame in the recording: 123 drawn 16x16
  pieces at p50, of which 48 are HUD and 76 world (p99 147 world). The 2P bots reach 174-177.
  25 % of the recording's pieces are X-flipped. The measured blit rate of an A1200 at 8 planes
  with FMODE=3 is 28.6-35.8 restore+draw objects per 50 Hz frame, no faster than an OCS A500.
  - Redrawing every world piece per frame costs 2.4-7.9x the 50 Hz budget (est.).
  - The plan: a static HUD (35-40 % of pieces), metasprite blits pre-composed at build time
    (-18 % words), dirty rectangles (only 40-45 % of world pieces change between frames), and a
    25 Hz display under load.
  - If that is still short: 6 planes (3/4 of the 8-plane cost), or AGA hardware sprites (4
    attached 64-px pairs) for the two player characters.
  - Whether a steady 50 Hz display is reachable is **unknown until milestone 2**. Expect 25 Hz in
    busy 2P scenes (est.).
- Option not evaluated: a 60 Hz NTSC/PAL60 display via BEAMCON0, giving the arcade's speed with
  1:1 logic. Its cost is a shorter frame and the vertical overscan needed to show 240 lines.

**Sound** ([sound.md](analysis/sound.md)):
- The Z80 sound driver takes one-byte commands. The 68000 never reads anything back.
- **Plan (b):**
  - Write a new 68k player for the song bytecode format (no translation of the Z80 code), driven by a CIA timer at its 99.88 Hz tick.
  - Render the 37 FM voices into looped samples at build time with a YM2151 emulator. 10 of the
    voices vary in brightness and need several TL layers.
  - Play the 23 used OKI phrases (202 KB at 8.5 kHz) as plain samples.
- **Channels:** 8 FM voices software-mixed into 2 Paula channels, and 2 hardware channels for
  SFX.
- **Memory:** about 0.3-0.7 MB of chip RAM and 0.4-0.6 MB on disk (est.).
- **Run-time emulation of the sound hardware is out.** Interpreting the Z80 driver's idle loop
  alone would cost about 17-35 M cycles/s, and the YM2151 is heavier still.

**Memory** ([gfx-assets.md](analysis/gfx-assets.md) section 7.1, [code-map.md](analysis/code-map.md) section 4.2):
- **Fixed use.** The ROM image (512 KB), VRAM (12 KB), work RAM (64 KB), a sprite stand-in
  (16 KB) and the IO pages (16 KB) all sit at their arcade addresses. That leaves **1,428 KB of
  free chip RAM** in six 192-256 KB holes.
- **Graphics need (est.)** at stage 2, the worst stage: **664-824 KB** (610-770 KB with 16-tile
  store blocks). This covers:
  - the packed per-stage tile store, 392 KB;
  - a decoded sprite cache of 1,024-2,048 entries, 160-320 KB;
  - a tilemap-tile cache, 80 KB;
  - tables, 32 KB.
- **Display + sound + HAL (est.):** 192-448 + 300-700 + 64 KB.
- **Verdict.** It fits only with a lean display and sound at its low end.
  - Two 512x512 layer caches (the 448 KB display) leave **about zero margin**.
  - The recommended single composited playfield needs two 8-plane display buffers plus one clean
    background bitmap: about 280 KB (est.). With sound at 300 KB, that leaves about 780 KB for
    graphics, which is enough for 664 KB.

**Disks:** **3 DD disks** (2,640 KB).
- The 512 KB program image packs to 119 KB with Shrinkler (measured).
- The random-access tile store holds every unique tile: 1,140-1,383 KB (measured).
- Sound takes 400-600 KB and the loader/HAL about 40 KB (est.).
- **Spare: 486-929 KB (est.).**
- Two disks would need the Shrinkler-only store, with an on-Amiga re-encode at each stage load.
  Not recommended.
- Stage loads take about 13-16 s from scratch (est. at about 25 KB/s).

### 2.3 A500 (OCS, 512 KB chip + 512 KB slow at $C00000): **with compromises**

**CPU:**
- **Same 68000 instruction timings** as the arcade, at 7.09 MHz instead of 12 MHz.
- **CPU alone (est.):** with 50 Hz logic (the game runs 17 % slower) and the sprite-upload
  patch, logic takes p99 67-70 % / max 85-90 % of a frame. The metasprite hook brings that to
  p99 51-53 % / max 65-69 %.
- **But the A500 is blitter-bound before it is CPU-bound** (verifier correction):
  - At the display-aware cost of 0.31 ms per 16x16 BOB at 4 planes (0.43 ms at 5 planes), the
    blitter alone overruns a 25 Hz frame in 6.7 % (4 planes) to about 40 % (5 planes) of 1P
    ticks, with per-piece BOBs.
  - Combined CPU+blitter for the 25 Hz + hook scheme: p99 116-121 %, with 6-18 % of displayed
    frames over budget (est.).
- **A playable A500 frame rate therefore needs a graphics design that cuts blitter time:**
  pre-composed objects (fewer, larger blits), 4 planes, hardware sprites for small items, and a
  25 Hz (or lower under load) display.
- Arcade-speed 60 Hz logic is not realistic.
- $C00000 slow RAM gives no CPU advantage: it shares the chip bus.

**Video:**
- **Colour reduction is unavoidable.** Per frame (measured): 80 distinct 12-bit colours at p50,
  114 at max. Only 1.8 % of the recording's frames fit 32 colours (24.9 % fit 64).
  - Recommended mode: a single 5-plane playfield (or 4 planes in busy scenes) with per-scene
    32-colour palettes chosen at build time.
  - Dual playfield fails: the BG alone needs 23-35 colours.
- **Sprites:** hardware sprites (8 x 16 px, 3 or 15 colours) cannot replace BOBs. They can take
  digits, projectiles or effects.

**Sound:**
- Music reduced to 2-3 hardware voices with no mixing, chosen per song at build time. SFX take
  1 channel plus a stolen music channel.
- 68k sequencer: about 4.5-9 % of the CPU, up to about 11 % for a naive implementation
  (est.).
- Chip RAM: about 130-180 KB per stage (est.).

**Memory:**
- **Program placement.** Plan B2 keeps code and tables at their native addresses in low chip RAM
  (136.5 KB). It moves the big data blocks (D/D2/L) to slow RAM, at about 87 relocation patches
  plus 47 IO patches.
- **Aliasing.** The arcade work RAM at $1C0000 aliases chip $040000 with no patch. This is
  confirmed in the PUAE A500 harness.
- **The consequence:** every IO site must be patched, because a missed one silently overwrites
  vectors, code or globals.
- **Room for graphics:** 66-156 KB, against 357-552 KB needed for the original graphics (tile
  store plus a minimal decoded cache). **The original graphics do not fit.**
- **The options:**
  1. a **reduced asset set**: about 420-1,000 masked tiles per stage against 7,629 for stage 2,
     i.e. 8-18x fewer. Built from the ROMs by a deterministic script (keep lists of frame and
     tile numbers, 3-plane art), because hand-edited art cannot be published;
  2. a RAM expansion beyond the target (1 MB chip on ECS, or more slow/fast RAM);
  3. per-stage overlays of the program's ROM data. This needs a per-stage read map, which does
     not exist yet.

**Disks:** 2-3 DD (est.).
- With the full A1200 asset store, 3 disks with about 0.7-1.0 MB spare (graphics room
  2,069-2,169 KB).
- With a reduced set, probably 2.

### 2.4 A500 with 512 KB chip RAM only: **no**

- The ROM image is 440 KB without its $FF fill (a 495 KB span). The arcade work RAM aliases into
  the same 512 KB at $040000 (64 KB). Together that is already about 504 KB, before any display,
  sound or tile memory.
- The bootblock's single-read payload ceiling on this machine is 440-470 KB (measured).
- Paula can only play samples from chip RAM, and sound alone wants 130-180 KB.
- Getting there would mean per-stage overlays of all ROM data, relocated work RAM (+93-126
  patches), and a drastically reduced game. That is a rewrite, not a wrapper.
- The CPU budget is the same as the 512K+512K machine, so the CPU is not the reason.

---------------------------------------------------------------------------------------------------

## 3. Recommended architecture (A1200 first)

### 3.1 Memory layout and boot (Plan A, [code-map.md](analysis/code-map.md) sections 4-5)

**Boot sequence:**
1. The bootblock (works on KS1.2-3.1, already written and tested) loads the HAL payload (at
   $1000 or above) with trackdisk.
2. The payload takes over the machine and sets VBR to its own vector table.
3. It unpacks the patched program image to **$000000-$07FFFF**.
   - This must happen after the takeover, because the boot mover lives at $C0-$FF.
   - The packed image is Shrinkler, 119 KB.

**Arcade regions:**
- Every arcade RAM and IO region below $200000 exists as plain chip RAM at its own address and
  is used as-is:
  - VRAM $080000;
  - scroll $0C0000;
  - palette $100000;
  - latch $140000;
  - inputs $180000;
  - work RAM $1C0000.
- The game never reads video, palette or latch memory back. The HAL reads it.
- Sprite RAM ($200000) does not exist on an A1200. **11 constants** are patched to point to a
  16 KB chip buffer (e.g. $1D0000).

**Patches, applied at build time to the image under `build/`:**
- **Mandatory:** the 11 sprite-RAM constants, plus 1 interrupt-mask word. The game's
  `SR=$2400` would block Amiga levels 1-4 (keyboard, VERTB, blitter, audio).
- **Recommended:** 97 sound-capture sites (A3) that keep every command.
- **Optional speed hooks:** at $004602 (sprite upload, 14 % of the logic's time), $004550
  (metasprite expansion, 26 %), $004DD4 (palette) and $004ABC (tile columns).
- No checksum test exists, so the patches cannot trip a self-test.

### 3.2 HAL

- **Tick.** The HAL first writes the joystick/keyboard state into $180000-$180007 (Freeze DIP
  off), then calls the game's vblank body ($000102).
  - The tick source is selectable: VERTB at 50 Hz, or a CIA-B timer at 60 Hz with buffered
    display.
  - The game synchronises only through the $1C17AC flag and IRQ-decremented timers, so
    decoupling logic from display is safe.
- **Sprites.**
  - Read the game's 5-byte object list (A5+$C7A up to the end pointer at A5+$168), the fixed HUD
    block (entries 550-867) and **entries 0-49**. The 1P bonus scene's punch pad lives at 0-7.
  - Mask fields to 8 bits. Skip zero, parked (y ≥ 248) and blank-tile entries.
  - Draw from a decoded-tile cache keyed by (tile, orientation). The blitter cannot mirror.
  - Later, move to object-level drawing via the $4550 hook.
- **Tilemaps.**
  - One scrolled playfield. BG then FG are blitted into the incoming 16-px column of a clean
    background bitmap. Tilemap tiles are also X-flipped (about 15 % of entries).
  - BOBs restore from that bitmap.
  - The game's VRAM column writes are queued and applied to the back buffer.
- **Palette.**
  - On AGA: the game's dirty-bank shadow ($1C4000) is mapped to 16 banks of 16 via the copper.
    Fades rewrite up to all 768 entries for 2-17 frames.
  - On OCS: per-scene 32-colour palettes.
- **Sound.**
  - Each A3 hook pushes the command into a mailbox with the arcade's overwrite rule: about 50 µs
    in arcade time, scaled to the target, and a newer write replaces a pending one. The hook
    must check the mute pointer A5+$16C.
  - The 68k sequencer and the OKI player consume the mailbox.
  - Command $24 is always lost in the arcade, so it must stay silent.
- **Acceptance test.** `tools/assets/ref_render.py` reproduces MAME pixel-exact (246/246 frames,
  independently confirmed). Dump the HAL-visible state (VRAM, palette, sprite buffer, scroll)
  from the emulated Amiga, render it with the reference, and compare it with the Amiga
  screenshot.

### 3.3 Build pipeline (all outputs under `build/`, gitignored)

1. `tools/roms.py` `verify()` checks every ROM file by SHA1. The build stops on any missing or
   bad dump, and `load_regions()` provides the regions.
2. **Program:** extract the maincpu image, apply the patch list (addresses plus our own
   replacement operands; the original bytes are never stored in the repo), pack it with
   Shrinkler.
3. **Graphics:** decode with `tools/assets/gfx.py`, which matches MAME on all 40,960 tiles. Then:
   - drop blank, filler and duplicate tiles;
   - order the store by first use (title, stage 1, new tiles of stage 2, ...);
   - pack chunky 4 bpp as random-access ZX0 blocks of 1-16 tiles, one global store.
   Masks and mirrored copies are built on the Amiga when a tile enters the cache. Metasprite
   compositions are made at build time from the ROM's definition data.
4. **Sound:**
   - OKI phrases to 8-bit PCM (`tools/assets/oki.py`, bit-exact against an independent decoder);
   - YM2151 patches rendered to looped instrument samples;
   - the song bytecode kept as data for the 68k sequencer.
5. **Disks:** the ADF writer (`tools/amiga/adf.py`) builds the 3-disk set, using its multi-disk
   spill and manifest.
6. **Legal.** The repository (tools/, src/, docs/) contains no ROM-derived bytes. The finished
   ADFs contain converted ROM content and are personal builds that must not be distributed.

---------------------------------------------------------------------------------------------------

## 4. Main risks and unknowns

1. **Stages 4 and later are completely unmeasured.** That covers CPU load, sprite counts,
   palettes, tiles, songs and memory.
   - Half of the sprite content and two thirds of the BG content were never seen. 35 OKI phrases
     and 6 songs were never triggered.
   - A heavier later stage moves every A500 number up and eats into the A1200 chip margin.
   - **Mitigation:** a full-game recording by the user early in Phase 1. The disk budget already
     counts all content.
2. **The blitter is the bottleneck on both machines.** The renderer design (metasprites, dirty
   rectangles, 25 Hz, planes, hardware sprites) is unproven. Blit rates come from emulator
   benchmarks: PUAE's blitter timing matches the HRM, but there is no hardware check.
3. **The A1200 speed factor S is a model.** It is measured for the first time when the real code
   runs in milestone 1. The total A1200 CPU budget (logic + mixer 15-30 % + tile refills up to
   20-40 % in the worst second) can exceed 100 % at peaks (est.).
4. **A1200 chip RAM is tight.** The margin is about zero if both tilemap layers are kept as
   bitmaps. The tile cache size trades memory against refill CPU time.
5. **A500 graphics reduction.** A build-time, scripted 8-18x tile reduction that still looks
   right is a substantial design task, and its quality is unknown. Without it, the A500 needs
   more RAM than the target.
6. **Sound fidelity.**
   - Sampled FM instruments lose some timbre. 10 of the 37 voices change brightness per note
     (TL), so they need extra layers.
   - Released notes add to the polyphony.
   - **Mitigation:** an early listening test against the MAME WAVs.
7. **Latch-loss behaviour.**
   - 429 of the 504 lost commands are clock-independent back-to-back writes.
   - 75 depend on the unverified 4 MHz Z80 clock in MAME.
8. **Colour banks on AGA.** In stage 1 the tile palettes total 17, over the 16 banks. The fix is
   to check that they never co-occur, or to merge palettes at conversion time.
9. **Emulator-only evidence.** Results not yet checked on real hardware or a second emulator
   (e.g. vAmiga): A500 address aliasing, blitter rates, the 68000 chip-bus alignment penalty
   (possibly a few % on the A500), and the bootblock memory ceiling.
10. **Special scenes:** the stage 3 elevator (vertical BG scroll under a fixed FG), the 2P bonus
    scene (FG hidden via Y = 247), the full-screen wipes (350-520 pieces; re-implement with the
    blitter or copper), and attract pictures in entries 0-259.

---------------------------------------------------------------------------------------------------

## 5. Phase 1 milestone plan

Each milestone ends with an automated check in the headless PUAE harness (`tools/amiga/emu.py`),
comparing screenshots or RAM against `ref_render.py` or the MAME captures.

| # | Milestone | Content | Done when |
|---|---|---|---|
| **M1** | **A1200 first boot of the original code, BG layer only** | Payload: takeover, VBR table, trackloader; unpack the patched image to $000000; A2 interrupt patch + 11 sprite patches; VERTB tick calling the game's vblank body; fixed palette; BG tilemap ($082000) rendered into a 4-plane playfield with scroll | Attract/title BG matches `ref_render.py` on dumped state; the game reaches stage 1 on scripted input; **busy cycles per frame measured on the A1200 (first real S)** |
| M2 | Sprites + FG | Sprite-list hook (list + HUD 550-867 + entries 0-49), decoded-tile cache with X-flip, per-piece BOBs first, then the composited single playfield, metasprite blits, static HUD, dirty rectangles; elevator and bonus-scene special cases | Frames pixel-exact against the reference (palette aside); blitter time per frame logged; decision on 50 vs 25 Hz display, plane count and AGA hardware sprites |
| M3 | Palette and colours | AGA 16x16 bank allocation, copper palette updates from the dirty-bank shadow, fades and colour cycling | Pixel-exact colours on the 185-246 reference frames; stage 1 bank conflict resolved |
| M4 | Input | Joystick/keyboard into $180000-$180007, DIPs, coins/start, 2P (second joystick or keyboard) | Playable stages 1-3 in the emulator; bot replays via scripted input |
| M5 | Sound | A3 capture hooks with the overwrite rule and mute check; OKI SFX on 2 Paula channels; then the new 68k sequencer + build-time FM patch rendering + 2-channel mixer | Command stream matches MAME's received-command log (1,416 of 1,920 in full1); mixer CPU cost measured; listening test |
| M6 | Disk loader and ADF set | Hardware trackloader, global ZX0 tile store in first-use order, per-stage loads, 3-disk set with swap prompts, full `tools/roms.py`-gated build | Clean build from ROMs to 3 ADFs; boots and loads every stage in the harness; repo legal audit clean |
| M7 | A1200 performance and coverage | Full-game recording (stages 4+); worst-case profiling; cache prefetch; 60 Hz CIA logic if the budget allows | No sustained overruns in the 2P worst cases; stages 4+ covered |
| M8 | A500 shrink | Decide the A500 graphics scheme (scripted reduced set vs expansion); B2 relocator (≈ 87 + 47 patches); OCS 32-colour per-scene palettes; 25 Hz display; 2-3-voice music; re-run `cpu_amiga.py` with the chosen blit costs | Playable on an emulated 512K+512K A500 at a stable 25 Hz in stage 1 |

Before M1 (small, recommended):
- Fix the known harness defects listed in [toolchain.md](toolchain.md) section 8.
- Extend `patches_A.tsv` with the A2 site and the 95 A3 sites.
- Use HUD = 550-867 in `video_blitcost.py`.
- Regenerate `build/gfx/stats.json` from the union used set.

## Addendum: stages 4 and later (full2 recording)

Added 2026-11-20 after the user's full-game recording `rec/inp/full2.inp` (1P, 199,089 frames,
all stages and the ending, 22 continues, an idle P2 in the final room). Details in
[analysis/full2-coverage.md](analysis/full2-coverage.md), section 10 in particular; the text above
is unchanged. The game numbers its stages by the high nibble of D6, so Phase 0's "stage 3" ($21 elevator,
$22 hotel) is the end of stage 2; the new data is stages 3-7 ($30-$70) and the ending ($100).

- **Risk 1 is closed for one player.** The overall verdicts stand (A1200 yes with renderer
  compromises, A500 with heavy compromises, 512K-only A500 no), but the A1200 has less slack.
- **CPU (measured on the arcade):** still no overrun, but the worst tick is 80 % of a frame
  (stage 6b), not 67-69 %. A1200 worst case 42-77 % of a 50 Hz frame (est.; about 90 % at
  S = 0.84). 60 Hz logic on the A1200 now depends on the S measured in M1.
- **Blitter (est.):** one player in stages 5-6 is as heavy as Phase 0's 2P bots (grouped p99
  6.5 frames on the A1200 at 8 planes). Metasprites, static HUD and dirty rectangles are required.
- **A1200 chip RAM (est.):** negative with both layers as bitmaps (-60 to -152 KB per stage);
  +40 KB at worst with the single pre-composited playfield (1P, N = 1,024). The lean design is
  mandatory, and stages 3-6 should load per area.
- **Display:** stage 4 and the car bonus scene scroll their two layers independently (parallax),
  so they need two layers; the final room scrolls both ways; the tube elevator ($30) is a second
  vertical-scroll scene; the ending shows full-screen BG pictures with up to 455 sprite pieces.
- **AGA colour banks (risk 8):** up to 21 palettes per frame and 29 tile palettes per stage
  (stage 5): palette merging at conversion is required, not just a stage-1 check.
- **A500:** 10-24x fewer tiles per stage (was 8-18x).
- **Patch lists unchanged** (A1 11, A2 1, A3 97): no new I/O, sprite-RAM or sound-writer site
  pattern; 93.8 % of the code has now run.
- **Plan:** M2 adds the parallax mode, two-way scroll and the ending; M3 must share colour banks;
  M5's capture queue needs 13 slots per frame; M6 uses per-area stores; M7 still needs a 2-player
  recording of stages 5-6.
