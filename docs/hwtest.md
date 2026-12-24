# Real-hardware test disk and CPU readiness

Status (2026-11-21): M2 step 1, spike H, revised twice: after its verification (section 10),
and in M2 step 2 (task H2, section 11) after a completeness review of the disk and this guide.
The disk is built and runs on every emulated model. The author has since run it on the four
machines of section 3.1: build 139396 on all four, and this build (385871) on the A1200 +
TF1260. m2.md section 5 compares those reports with the emulated baseline; this guide does not
repeat them. All other Amiga figures here are **emulated** (PUAE libretro core, WinUAE 5.3.1
based) unless a line says otherwise. Estimates are marked (est.).

**Terms.**
- **CCK**: the PAL colour clock, 1/3,546,895 s. A PAL line is 227 CCK, a 50 Hz frame 71,051.
- **Contention**: the CPU and the blitter waiting for each other on the shared chip-RAM bus.
- **Chip / slow / fast RAM**: chip RAM is shared with the custom chips (DMA). Slow RAM (the A500
  trapdoor 512 KB at $C00000) sits on the same bus but cannot be used for DMA. Fast RAM is on
  the CPU's own bus (accelerator or trapdoor board).
- **Workload**: a fixed piece of CPU work, run alone and while the blitter runs (section 4).
- **Model**: an emulated machine configuration of `tools/amiga/emu.py` (section 5).
- **MMU**: the paged memory management unit, which translates addresses through tables in
  memory. **EC** parts (68EC030, 68EC040, 68EC060) have none; **LC** parts (68LC040, 68LC060)
  have the MMU but no FPU (floating-point unit).
- **TTR**: a transparent translation register of the 68040/68060 (ITT0/1 for instructions,
  DTT0/1 for data). It gives a 16 MB-granular address range a fixed cache mode, untranslated.
  The EC parts have them too.
- **ADF**: an image of an 880 KB Amiga floppy.

Why this exists. The M2 design rests on one emulator-only number: while the blitter runs,
the A1200's CPU runs game code at 0.43x its normal speed, and the blitter at 0.79x
(m2-design.md section 1.1, risk R6). This disk measures the same thing on real machines, and
it checks other M2 assumptions on the author's hardware: blitter pause and resume through
DMACON, the FMODE 3 shear-scroll picture, and the CPU state and memory layout the port finds
at boot (risk R10, m2-design.md 15.4).

---------------------------------------------------------------------------------------------------

## 0. The disk to use

| | |
|---|---|
| File | `build/hwtest/hwtest.adf` (gitignored), 901,120 bytes |
| SHA-1 | `b9e5b9c900977e535448a597dc58360969c17d9e` |
| Build id | **385871**: printed in the report's first line and in every RESULTS.TXT |
| Manifest | `build/hwtest/hwtest.manifest.json` (program 17,662 bytes, 479 relocations, payload 19,584 bytes) |
| Checked | in emulation on all 10 models (section 5), by task H2, and re-run by an independent verifier (identical reports on all 10 models; m2.md lists the verdict). Real-hardware runs by the author: section 5 of m2.md compares them with this baseline |

Rebuild it with:

```sh
PY=tools/.venv/bin/python
$PY tools/build/hwtest.py build          # -> build/hwtest/hwtest.adf + manifest
shasum build/hwtest/hwtest.adf           # must print the SHA-1 above
```

The build needs no ROM and is reproducible: two builds of the same sources gave the same
SHA-1. The build id is a hash of `src/hwtest/*.s` and `src/hal/cpu.s`, so any source change
gives a new id, and a new emulated baseline is needed (section 3.7 does that by itself).

The step-1 disk, `build/m2s1/hw/final/hwtest.adf` (SHA-1 `17fce88d908b73bee2660a092c18ebe160bd8466`,
build 139396), stays as the step-1 reference. Do not use it for real runs: it claims an MMU on
every 68030-68060 whose MMU registers answer, so it cannot tell an LC060 from an EC060
(section 6.4).

---------------------------------------------------------------------------------------------------

## 1. What the disk does

Boot it like a game disk. It needs no Workbench and touches no hard disk.

1. **With the OS running** it reads the CPU flags, the Kickstart version, the memory list and
   the graphics chip revisions, copies the ROM's own 8x8 font (the disk carries no font), and
   allocates its buffers: about 219 KB of chip RAM (199 KB more on AGA for the scroll test),
   plus 56 KB in slow RAM and in fast RAM when the machine has them.
2. **It borrows the machine**: blitter ownership, a blank view, interrupts off, supervisor
   mode, its own stack and level-3 handler. It detects the CPU and sets the caches through
   `src/hal/cpu.s` (the screen is purple meanwhile). For chip RAM these are the port's
   settings. Unlike the port, the disk also caches its fast-RAM test block (section 6.3).
3. **It measures** for about a minute. The screen shows "running", and its third line of text
   names the step that runs. It measures:
   - the blitter alone, four channel modes;
   - four CPU workloads alone and while the blitter runs, in every RAM type;
   - the caches' effect (68020 and up);
   - blitter pause and resume (480 random trials);
   - which blitter state survives from one blit into the next.
4. **It gives the machine back** (caches, vectors, DMA, interrupts, copper, view) and writes
   the report into `RESULTS.TXT` on the disk through trackdisk.device.
5. **68060 with PCR ID $0431 only** (an LC060 or an EC060, such as the TF1260's): it borrows
   the machine once more for the MMU translation test (section 6.4), with its own screen,
   completes the report and writes RESULTS.TXT again. Should the test hang, the file of step 4
   already holds every other result.
6. **It shows the report** in pages of 30 lines, 80 columns:
   - left mouse button or joystick fire (port 2): next page;
   - right mouse button: reboot.
   On AGA machines the page after the last one is the visual scroll test (section 3.8).

In the emulator the first page appears 38-71 s after power-on, boot and saving included. On a
real machine allow up to 5 minutes before calling it a hang (section 3.5).

The disk is a normal OFS floppy named `MUGHWTEST`:
- the bootblock (`src/hwtest/boot.s`);
- the program (`src/hwtest/hwtest.s` and its includes, 18 KB), in blocks that the bitmap marks
  as used but no file owns;
- `README.TXT`;
- `RESULTS.TXT`, pre-allocated with 24 blocks (up to 11,712 bytes).

It holds no Kickstart, Workbench or game data.

---------------------------------------------------------------------------------------------------

## 2. Writing the disk

The ADF is a standard 880 KB image. Ways to get it onto a machine:

- **Gotek (FlashFloppy or HxC firmware).** Copy one image per run to the USB stick and select
  it (section 3.2). The program writes its results into the image on the stick. Afterwards,
  copy the image back and read it with `hwtest.py results` (section 3.7). *Untested: Gotek
  write-back has not been tried, in emulation or on hardware.*
- **A real floppy written on an Amiga.** Copy the ADF to the A1200 (hard disk, CF card or
  network) and write it to a DD disk with an ADF tool from Aminet (for example TransADF).
  *Untested.*
- **A real floppy written on the Mac** with a flux interface such as Greaseweazle
  (`gw write hwtest.adf`), KryoFlux or SuperCard Pro. A PC USB floppy drive cannot write Amiga
  disks. *Untested.*

The disk must be **write-enabled** (tab closed) for `RESULTS.TXT`. A write-protected disk
still runs the test, and the footer of every page then says "NOT saved, error 28". *Checked
in emulation only* (Kickstart 1.2 and 3.1: that footer, and the image unchanged). On a 68060
with PCR ID $0431 the MMU test (section 6.4) still runs after the failed save and before the
first page appears, so a hang there would leave neither a file nor pages to photograph.

---------------------------------------------------------------------------------------------------

## 3. What to run, and what to bring back

### 3.1 Machines and configurations

| # | Machine and configuration | Kickstart | Compare with emulated model | Why |
|---|---|---|---|---|
| 1 | **A1200 without the TF1260** (board removed, or disabled if it can be) | 3.1 | `a1200` (cycle-exact) | **The key run**: the stock 68EC020 numbers that M2's design rests on (risk R6) |
| 2 | A1200 + TF1260 | 3.1 | `a1200_060`, or `a1200_ec060` if the MMU test says "untranslated"; function only | How a 68060 board behaves on the A1200 chip bus; LC060 or EC060; where its fast RAM is; the CPU state the port finds at boot (risk R10); pause and scroll tests on this machine |
| 3 | **A500, Classic 520 disabled** (stock 68000, 512 KB chip + 512 KB slow) | 1.2 | `a500` (cycle-exact) | Checks the emulator's 68000/OCS contention model, which the A500 port (M8) will rely on |
| 4 | A500 + Classic 520 enabled (68020 25 MHz, 8 MB fast) | 3.1 | `a500acc` (approximate) | A 68020 with fast RAM: the "fast RAM" profile on real hardware |

- Run 1 matters most. If the TF1260 cannot be disabled, removing it (power off first) is the
  only way to measure the stock A1200. Whether that is worth doing is the author's call.
- Two runs per configuration show the run-to-run spread (the emulator has none). They need two
  images (section 3.2). The second run is optional except for run 1.
- On the TF1260, note the CPU clock set with the board's `cpuspeed` tool. The disk cannot
  read it. Read section 3.5 before run 2.

### 3.2 One run per image

Every run writes `RESULTS.TXT` over the previous one, so **one image holds one run**.
- Gotek: put one copy of the ADF per run on the stick and name it by run, for example
  `hwtest-1a.adf`, `hwtest-1b.adf`, `hwtest-2a.adf`.
- Real floppies: use one floppy per run, or copy `RESULTS.TXT` off (section 3.4) and rename it
  (for example `RES-1a.TXT`) before the next run on the same floppy.
- Photos: note which run they belong to.

### 3.3 What to bring back

- **Best:** `RESULTS.TXT` of every run (or the whole image), named by run (section 3.4).
- **Otherwise:** a photo of every result page (2-3 pages; the footer shows "Page n/m"). If you
  type lines in instead, type all of them. In order of importance:
  - SYS (CPU, FPU, MMU, chips, Kickstart);
  - **MEM** (every memory region: where the TF1260's fast RAM appears);
  - **CPC** (all four lines: the CPU registers at entry and as set, and `CPC mmutest`);
  - CPU, BLR, BLT, CAC, PAU, BST, DSP, END.
  Risk R10 and m2-design.md 15.4 depend on the CPC and MEM lines of run 2.
- **Notes:** machine, configuration and Kickstart; the TF1260's clock; the run name (1a, 1b,
  ...); how long the run took to the first page; anything odd on screen.
- **On AGA:** one or two photos of the scroll-test screen, and a note on whether it looked as
  the screen text says it should (section 3.8).
- **If it crashed or hung:** what section 3.5 asks for.

### 3.4 Getting RESULTS.TXT off the disk

- **Write-protect the floppy first** (open the tab) before you put it into a machine running
  Workbench. AmigaDOS then cannot change it. A disk validation or repair could mark the
  program's blocks free, since no file owns them.
- **A1200 with its hard disk:** boot Workbench, insert the floppy. It appears as `MUGHWTEST`
  with `README.TXT` and `RESULTS.TXT`. In a Shell: `copy DF0:RESULTS.TXT SYS:RES-1a.TXT` (name it
  by run), then move the file to the Mac (CF card or network). *Untested: AmigaDOS has not yet
  read this disk.*
- **The stock A500 (run 3), no hard disk:** take the write-protected floppy to the A1200 and copy
  the file there as above. With a Gotek on the A500, copy the image from the stick instead.
- **If AmigaDOS cannot read it** ("not a DOS disk", read errors, an empty or garbled file):
  read the whole floppy into an ADF and run `hwtest.py results` on that image (section 3.7).
  Its own OFS reader reads the root block and the header and data blocks of both files on the
  disk (RESULTS.TXT and README.TXT), and checks their checksums. A bad block in either file
  stops it with an error, even when RESULTS.TXT itself is intact (checked: one changed byte in
  README.TXT's first data block). Ways to read the floppy:
  - on the Mac with a flux interface, for example Greaseweazle:
    `gw read --format amiga.amigados run-1a.adf`;
  - on the A1200 with an ADF tool from Aminet (for example TransADF).
  *Untested, both.*
- **Last resort:** the photos of section 3.3.

### 3.5 If the disk crashes or hangs

**Wait 5 minutes** after power-on before calling it a hang. In the emulator the first page
appears after 38-71 s. On real machines the floppy and some cache-off runs can take longer.

**What to record:**
- a photo of the screen, and what it shows (table below);
- a **Guru Meditation** or "Software Failure" box: write down both numbers exactly (for
  example `8000 0004` and the task address), and whether it reboots by itself;
- the third line of text if the "running" screen is up (the step that ran);
- the page number in the footer, if the result pages had appeared;
- the time from power-on, and whether the floppy light stays on;
- the configuration (TF1260 clock, jumpers, anything connected).

| What you see | Where it stopped |
|---|---|
| Red screen right after the boot | The bootblock could not load the program (read error, or no chip RAM) |
| Colours flicker for a few seconds, then a reboot | Not enough memory for the buffers |
| **The whole screen purple** | CPU detection or cache setup (`cpu.s`), before any measurement (checked in emulation with a planted hang) |
| "MUG HW TEST: running" for more than 5 minutes | The measurement step named on the third line |
| The MMU test screen ("68060 MMU test") for more than 30 seconds | The MMU test (section 6.4). On a write-enabled disk RESULTS.TXT is already written: everything except the MMU answer; its line `CPC mmutest result pending` says so (checked in emulation with a planted hang) |
| A Guru box | An exception; the numbers say which |
| Result pages, then a freeze while paging | The page shown, or the scroll test |

Then switch off. Keep the floppy or image: after an MMU-test hang it holds the results.

**Run 2 on the TF1260: booting Kickstart 3.1 from a bootblock without 68060.library.**
- Kickstart 3.1 predates the 68060 and treats it as a 68040 (AttnFlags shows the 68040 bit).
  The 68060.library, which normally supplies what the 68060 leaves to software, is loaded from
  the hard disk during the Workbench startup, and a bootblock boot never gets there.
- Without it, the instructions the 68060 does not implement trap, and Kickstart 3.1 has no
  handler for them: a Guru. They are MOVEP, CAS2, CHK2/CMP2, the 64-bit MULx.L/DIVx.L and every
  FPU instruction (an LC060 or EC060 has no FPU anyway).
- **The disk uses none of them.** A scan of the program listing finds no MOVEP, CAS, CAS2,
  CHK2, CMP2 and no long MUL/DIV at all, and the bootblock has none either.
- **Kickstart's own routines** that the disk calls are AllocMem, AllocAbs, OpenLibrary,
  Forbid/Permit, Disable/Enable, SuperState/UserState, OwnBlitter, LoadView, WaitTOF, the
  trackdisk DoIO, CacheClearU and ColdReboot. They ran without such a trap on PUAE's 68060
  model, which traps unimplemented instructions as the chip does. That is emulated evidence
  only.
- **Other risks:**
  - Kickstart sets the caches for a "68040" (the CPC entry line shows what it left);
  - the board's fast RAM may be missing from the memory list without the board's own
    software: no `MEM fast` line, so the fast-RAM rows are missing and the rest runs;
  - the MMU test (section 6.4).
- If run 2 crashes, record it as above and stop. Do not change the configuration for a second
  attempt without writing down what changed.

### 3.6 FS-UAE as a second opinion (optional)

FS-UAE (a WinUAE-based emulator with a window) can run the same disk in cycle-exact A1200
mode. It is a cheaper check of the emulator family's figures, not of real hardware. It uses
its own, older WinUAE core, so its 68020 timing may differ from PUAE's by more than the
build-to-build spread of section 5. *Untested here: FS-UAE opens a window, so only the
author runs it.*

1. Copy the ADF, for example to `hwtest-fsuae-a1200.adf`. One copy per run (section 3.2).
2. Write a configuration file, for example `hwtest-a1200.fs-uae`:
   ```
   [fs-uae]
   amiga_model = A1200
   floppy_drive_0 = /path/to/hwtest-fsuae-a1200.adf
   writable_floppy_images = 1
   floppy_drive_speed = 100
   accuracy = 1
   uae_cpu_compatible = true
   uae_cpu_cycle_exact = true
   uae_cpu_memory_cycle_exact = true
   uae_blitter_cycle_exact = true
   ```
   - `amiga_model = A1200` is a 68EC020 at 14 MHz with 2 MB chip RAM, no fast RAM, like the
     `a1200` model. The `uae_` lines pass WinUAE options through: cycle-exact CPU, memory and
     blitter, as `emu.py` sets them.
   - Kickstart: FS-UAE takes the 3.1 (40.68) A1200 ROM from its Kickstarts folder, the same
     `~/Documents/FS-UAE/Kickstarts/` that `emu.py` uses. Or name the file with
     `kickstart_file = /path/to/the ROM`. Its SHA-1 is in `KICKSTARTS` in `emu.py`.
   - For the A500 comparison: `amiga_model = A500` with `kickstart_file` set to the
     Kickstart 1.2 ROM, as the `a500` model uses.
3. Start it and let the disk run until the result pages appear, then quit FS-UAE.
4. `$PY tools/build/hwtest.py results hwtest-fsuae-a1200.adf --ref a1200`

**`writable_floppy_images = 1` is needed.** Without it FS-UAE keeps every floppy write in a
separate overlay file in its own save-state folder and leaves the ADF unchanged. The disk then
looks unrun: `hwtest.py results` finds the placeholder text in RESULTS.TXT, says so and stops.
It does not read FS-UAE's overlay files. With the option, FS-UAE writes into the ADF, which is
why step 1 uses a copy.

### 3.7 Reading the results back

```sh
$PY tools/build/hwtest.py results path/to/run-1a.adf --ref a1200   # or RESULTS.TXT, or typed lines
```

This prints the report, then the main figures as "real/emulated" next to the chosen model's
baseline: SYS, `CPC mmutest`, every CPU and BLR figure (3 decimals), BLT, CAC and the BST line.
`--ref` takes a model name from section 5.

**It works out of the box.** It compares with an emulated baseline **of the same build** (the
build id in the report's first line). It looks for one, in order:
1. in `--baseline DIR` (if given);
2. in `build/hwtest/emu/`, which `hwtest.py run` writes. For build 385871 the full baseline of
   all models is there (section 5);
3. in any other `emu/` directory under `build/`, such as step 1's `build/m2s1/hw/out2/emu/`
   for build 139396.

If none exists, it runs the model headless (about 30 s) on an image of that build: the results
image itself, or a built disk whose manifest has that build id. The new baseline goes to
`build/hwtest/baseline-<build>/emu/`. With `--no-run`, or without an image of that build, it
falls back to another build's baseline and warns. A rebuild moves the emulated figures by up
to about 1 % (section 5). Typed lines without the report's first line carry no build id; they
are compared with the first baseline found, in the order above.

It also says when RESULTS.TXT still holds the placeholder (no run wrote to the image), and when
the MMU test did not finish (`pending`).

### 3.8 The AGA scroll test: what correct looks like

The screen is the M2 design's playfield:
- PAL lores, 8 bitplanes, FMODE 3 (the AGA 64-bit fetch);
- interleaved planes, 48 bytes per plane and line (modulos 336);
- a 384-pixel fetch: DDFSTRT $18, DDFSTOP $A0, which is six 64-pixel units, one of them left
  of the window;
- **pointer shear**: the coarse position moves all 8 plane pointers by 8 bytes per 64 px, and
  the fine position (0-63 px) is BPLCON1's AGA delay.

Lines 50-241 hold 64 bands of 3 lines. Band n is shown at fine delay n through a copper write
at the start of its first line. Every band is drawn through the renderer's own shear
addressing, so that a correct display shows:
- **four white bars**, 4 px wide, at the same screen columns in every band, so they look like
  four straight lines from top to bottom;
- **red bars from hardware sprite 0**, which does not scroll, touching the leftmost white bar
  on both sides in the upper half and the rightmost one in the lower half: red-white-red, with
  no gap and no overlap;
- **every band evenly filled**, grey and blue alternating, from the left edge of the window to
  the right edge, with no other colour anywhere.

Every 1.5 s the coarse position steps (0-15, shown as "coarse NN"). The whole picture must not
change while it does.

Faults to look for, and what they would mean:

| What you see | Meaning |
|---|---|
| A white bar kinks or breaks in some bands | That fine position is shifted |
| Coloured noise or black at a band's left or right end | Wrong fetch window: DDFSTRT/DDFSTOP |
| Diagonal smearing | The fetch length and the modulos disagree |
| The picture jumps when the coarse step changes | Wrong pointer shear |
| No red bars at all | Sprite DMA lost, not a scroll fault |

With an 8-plane fetch starting at $18, the emulated A1200 gives sprite DMA only to sprite 0.
Sprites 1-7 are lost.

**Emulated:** all 64 fine positions and all 16 coarse steps are pixel-exact on PUAE, checked
automatically (`hwtest.py scrollcheck`).
- `hwtest.py run` takes a screenshot every 10 frames, from the button press that starts the
  test until all 16 coarse steps were seen, and checks every shot. It keeps the first shot
  of each step as `<model>_scrollNN.png` (NN = the coarse position).
- Build 385871: 122-129 shots per AGA model, all exact, all 16 coarse steps seen in order, on
  a1200, a1200f, a1200_030, a1200_040, a1200_060, a1200_ec040 and a1200_ec060.
- Planted faults that are caught:
  - one band shifted by 1 px, and a DDFSTRT of $38 instead of $18 (spike H);
  - one band shown at fine delay n+1; the even planes' (PF2) delay 1 px off in one band;
    DDFSTOP one unit short; a wrong pointer shear at one coarse step (its verification);
  - the same wrong shear at coarse step 9 run through `hwtest.py run`: 8 of 199 shots fail
    and only 15 steps pass, so the run reports it;
  - one band 1 px off at a single coarse step, through `hwtest.py run` (second
    verification): coarse 0 band 0 and coarse 15 band 63 on the a1200, coarse 7 band 31 on
    the a1200_060. Each gives 8-17 failing shots and 15 steps seen.

---------------------------------------------------------------------------------------------------

## 4. How to read the report

| Tag | Content |
|---|---|
| SYS | CPU (680x0); FPU; **MMU: `1` present, `0` none, `?` not determined** (section 6.4); exec AttnFlags; exec and Kickstart versions; ROM base and size. Agnus/Alice ID (VPOSR bits 14-8). Denise/Lisa ID: OCS Denise has no ID register, so "none" when the reads are unstable, $FFFF on the emulated A500; $00FC = ECS Denise; $00F8 = Lisa. Graphics ChipRevBits0, chipset, PAL/NTSC, lines per frame, CIA-B TOD counts in 50 frames (15,650 on PAL hardware), exec's vertical-blank frequency |
| MEM | every entry of exec's memory list: kind, range, size, free, attributes; then the addresses of the test blocks |
| CPC | CPU control registers found at boot ("entry") and as the test set them ("test"): CACR, VBR, TC, the 68040/68060 TTRs ITT0/1 and DTT0/1, the 68060 PCR. Then `CPC mmutest result ...`: how the MMU answer was found (section 6.4) |
| DSP | the display during the measurements. AGA: 8 planes lores FMODE 3, 48 bytes per plane and line, DDFSTRT $38 / DDFSTOP $D0, **256 lines** (display window $2C81-$2CC1). This is not the M2 design's display (DDFSTRT $18 / DDFSTOP $A0, 240 lines), nor the prototype's that measured the game (DDFSTRT $38, 240 lines). All three fetch 48 bytes per plane and line; section 5.1 measures what the difference does. OCS/ECS: 4 planes lores, 40 bytes per plane and line, DDFSTRT $38, 256 lines |
| BLT | the blitter alone, per channel mode, in wall-clock CCK per word: with the CPU asleep (STOP) and with the CPU polling a chip-RAM flag ("spin"), and their ratio. It includes the bitplane DMA of that display, so 4 CCK per ABCD word on a free bus shows as 4.97 on AGA and 5.79 on OCS |
| CPU | per RAM region and workload: units N per run, CCK per unit alone, then the CPU's speed while the blitter runs in each mode, as a fraction of its speed alone |
| BLR | the blitter's speed while the CPU runs that workload, as a fraction of the blitter alone |
| CAC | 68020 and up: workload time with all caches off ("nocache"); 68060: with superscalar dispatch off ("noss"); cck/unit, then the time as a ratio to the normal setting |
| PAU | blitter pause/resume trials per method and mode: trials, pass, fail, hits (pauses that really froze a busy blit), leaks (a blit that finished while paused) |
| BST | blitter state carried from one blit into the next (section 7.2) |
| END | totals |

**`CPC mmutest result` values:**

| Value | Meaning | SYS mmu |
|---|---|---|
| `none` | 68000-68020: no MMU registers. A 68851 next to a 68020 is not probed | 0 |
| `known` | decided by the CPU's identity: MC68040 (the only 040 with an FPU, and it has the MMU) or MC68060 (PCR ID $0430) | 1 |
| `unsafe` | 68030, or a 68040 without FPU (LC040 or EC040): no test exists that is safe on the EC part, so not run | ? |
| `translated` | 68060: the MMU translated the test address to the test page (`pa` = `want`): an LC060 | 1 |
| `untranslated` | 68060: the address came back unchanged: no working paged MMU, as on an EC060 | 0 |
| `other` / `trapped` | 68060: an unexpected answer, or an exception during the test | ? |
| `mmu-on` | 68060: the MMU was already enabled at entry, so the test left it alone | ? |
| `address` | 68060: memory the test would touch lies at $C0000000 or above, so not run | ? |
| `pending` | the test was about to run when RESULTS.TXT was written; if the final file says this, it hung | ? |

`la`, `pa` and `want` are the test's logical address, the address the MMU returned and the
expected physical address.

**Blitter modes:**
- ABCD: cookie-cut, minterm $CA;
- ACD: B data from BLTBDAT;
- AD: copy;
- D: fill from BLTADAT.
Every blit is 64 words x 64 lines. The copper starts them, as M2 will: a wait for
blitter-finished, then the register moves.

**Workloads:**
- `loop`: a 30-byte register loop that fits every instruction cache;
- `strt`: 24 KB of straight-line register code, which no cache holds;
- `data`: a MOVEM copy loop, 16 KB of memory traffic per unit;
- `mix`: 24 KB of straight-line code with 7 memory operands per 16 instructions over a 32 KB
  window, a synthetic stand-in for 68000 game code.
The code is generated at run time into the RAM under test.

**Time base:** the vertical-blank count plus the beam position, as in M1's `hal_now`. Runs
last 0.2 s (CPU) and 0.64 s (blitter chains) on PAL.

---------------------------------------------------------------------------------------------------

## 5. Emulated baseline

Models (`tools/amiga/emu.py`):

| Model | Machine | Timing |
|---|---|---|
| `a500` | A500, KS 1.2, 68000 7.09 MHz, OCS, 512 KB chip + 512 KB slow | cycle-exact |
| `a500c` | the same, 512 KB chip only | cycle-exact |
| `a1200` | A1200, KS 3.1, 68EC020 14.19 MHz, AGA, 2 MB chip | cycle-exact (68020 approximation) |
| `a1200f` | `a1200` + 8 MB fast RAM at $200000 | as `a1200` |
| `a500acc` | A500 OCS, KS 3.1 (the A1200 ROM), 68020 at 24.8 MHz, 512 KB chip + 512 KB slow + 8 MB fast (like a Classic 520) | 68020 approximation |
| `a1200_030` | A1200 + 68030 28 MHz, no FPU, 8 MB fast | **not cycle-exact** (PUAE's MMU path) |
| `a1200_040` | A1200 + 68LC040 28 MHz, 32 MB Zorro III fast | **not cycle-exact** |
| `a1200_060` | A1200 + 68LC060 57 MHz, 128 MB Zorro III fast (like a TF1260 with an LC060) | **not cycle-exact** |
| `a1200_ec040` | `a1200_040` with PUAE's MMU emulation off, like a 68EC040 (H2) | **not cycle-exact**, function only |
| `a1200_ec060` | `a1200_060` with PUAE's MMU emulation off, like a 68EC060 (H2) | **not cycle-exact**, function only |

PUAE emulates 68030-68060 through its MMU core, which is not cycle-exact. Those models show
impossible timings:
- on the 68040 the blitter alone is faster than its DMA limit;
- on the 68060 the blitter speeds up while the CPU runs;
- on both, turning the caches off does not slow fast-RAM code at all.

The EC models run on PUAE's other CPU core and give other, equally approximate figures. **Use
the 030/040/060 rows for function only** (detection, cache setup, pause test, scroll test,
register values), never for timing.

The EC models load one extra UAE configuration line (`mmu_model=0`). PUAE reads it from a
`.uae` file beside the content; `emu.py` writes that file next to a temporary `.m3u` and
deletes both after loading. Their MMU registers still answer and their TTRs still work, but
nothing is translated, which is what an EC part does.

**Results of build 385871, all 10 models.** The first page is up 38-71 emulated seconds after
power-on, boot and saving included. On every model:
- the pause test passes all 480 trials (0 fail, 0 leak);
- the BST line reads `a_carry $0000 b_carry $0000 bdat_shift $FF00 bdat_twice $0000`;
- `RESULTS.TXT` read back from the written disk equals the final report in memory
  (`run --write`), including on the 68060 models, which write it twice;
- the AGA scroll test passes every shot and shows all 16 coarse steps in order (section 3.8);
- the CPC entry and test lines equal those of build 139396;
- the MMU answers are: `none` on a500, a500c, a1200, a1200f and a500acc; `unsafe` on
  a1200_030, a1200_040 and a1200_ec040; `translated` on a1200_060; `untranslated` on
  a1200_ec060.

**Build-to-build spread.** A run of a given build is exactly repeatable in the emulator. A
rebuild that changes code size moves the program and the start phase of each run against the
frame. Between builds 139396 and 385871 the figures moved by:
- up to 0.80 % on the cycle-exact models (a1200 ACD blitter 3.75 -> 3.72 CCK/word; `mix` CPU
  0.438 -> 0.439);
- up to 2.8 % on the approximate 040/060 models (D-only columns).
Read the last digit as noise.

**Blitter alone**, wall-clock CCK per word, CPU asleep / CPU spinning on a chip-RAM flag:

| Model | ABCD | ACD | AD | D |
|---|---|---|---|---|
| a500, a500c | 5.79 / 7.77 | 4.34 / 5.83 | 2.90 / 3.89 | 2.90 / 2.90 |
| a1200, a1200f | 4.97 / 6.26 | 3.72 / 4.70 | 2.49 / 3.13 | 2.49 / 2.57 |
| a500acc | 5.79 / 7.80 | 4.34 / 5.85 | 2.90 / 3.89 | 2.90 / 2.90 |
| a1200_030 | 4.96 / 6.27 | 3.72 / 4.70 | 2.48 / 3.14 | 2.48 / 2.57 |
| a1200_040 (artefact) | 4.37 / 5.98 | 3.28 / 4.49 | 2.19 / 2.99 | 2.19 / 2.55 |
| a1200_060 | 4.96 / 5.98 | 3.72 / 4.49 | 2.49 / 2.99 | 2.48 / 2.56 |
| a1200_ec040, a1200_ec060 | 4.96 / 6.22 | 3.72 / 4.67 | 2.49 / 3.12 | 2.49 / 2.56 |

**CPU speed while the blitter runs** (fraction of alone), ABCD / ACD / AD / D:

| Model | Region | loop | strt | data | mix |
|---|---|---|---|---|---|
| a500 | chip | 0.54 / 0.54 / 0.54 / 0.88 | 0.46 / 0.46 / 0.46 / 0.80 | 0.37 / 0.37 / 0.37 / 0.71 | 0.39 / 0.39 / 0.39 / 0.72 |
| a500 | slow | 0.54 / 0.54 / 0.54 / 0.88 | 0.46 / 0.46 / 0.46 / 0.80 | 0.37 / 0.37 / 0.37 / 0.71 | 0.39 / 0.39 / 0.39 / 0.72 |
| a1200 | chip | 1.00 / 1.00 / 1.00 / 1.00 | 0.49 / 0.49 / 0.49 / 0.82 | 0.42 / 0.42 / 0.42 / 0.95 | **0.44** / 0.44 / 0.44 / 0.91 |
| a1200f | fast | 1.00 / 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 0.99 / 1.00 | 1.00 / 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 / 1.00 |
| a500acc | chip | 1.00 / 1.00 / 0.99 / 1.00 | 0.42 / 0.42 / 0.42 / 0.74 | 0.36 / 0.36 / 0.36 / 0.70 | 0.39 / 0.39 / 0.39 / 0.71 |
| a500acc | slow | 1.00 / 1.00 / 0.99 / 1.00 | 0.42 / 0.42 / 0.42 / 0.74 | 0.36 / 0.36 / 0.36 / 0.70 | 0.39 / 0.39 / 0.39 / 0.71 |
| a500acc | fast | 1.00 / 1.00 / 0.99 / 1.00 | 0.99 / 0.99 / 0.99 / 1.00 | 1.00 / 1.00 / 1.00 / 1.00 | 0.99 / 0.99 / 0.99 / 1.00 |
| a1200_060 | chip | 1.00 / 1.00 / 0.99 / 0.99 | 0.50 / 0.50 / 0.49 / 1.00 | 0.42 / 0.42 / 0.42 / 0.91 | 0.47 / 0.47 / 0.47 / 0.85 |
| a1200_060 | fast | 1.00 / 1.00 / 0.99 / 0.99 | 0.99 / 0.99 / 0.99 / 0.99 | 1.00 / 1.00 / 0.99 / 0.99 | 0.99 / 0.99 / 0.99 / 0.99 |

- The a500c rows equal the a500 chip rows. The a1200f chip rows equal the a1200 rows.
- The a1200_060 figures come from an approximate model.
- The EC models' chip `mix` reads 0.42 / 0.42 / 0.42 / 0.92-0.93 on PUAE's other core.

**Blitter speed while the CPU runs** (fraction of alone), ABCD / ACD / AD / D. Chip-RAM
workloads only. With the workload in fast RAM, or with `loop` on a CPU with an instruction
cache, it is 1.00 everywhere (a1200 `loop`: up to 1.001), except the 68060 artefact
(1.13-1.14). The 68000 has no cache: a500 `loop` gives 0.80 / 0.80 / 0.80 / 0.98.

| Model | strt | data | mix |
|---|---|---|---|
| a500 (chip and slow) | 0.77 / 0.77 / 0.77 / 1.00 | 0.74 / 0.74 / 0.74 / 1.00 | 0.75 / 0.75 / 0.75 / 0.99 |
| a1200 | 0.80 / 0.80 / 0.80 / 0.97 | 0.79 / 0.79 / 0.79 / 0.97 | **0.79** / 0.79 / 0.79 / 0.97 |
| a500acc (chip and slow) | 0.75 / 0.75 / 0.75 / 0.99-1.00 | 0.74 / 0.74 / 0.74 / 1.00 | 0.74-0.75 / 0.74 / 0.74 / 1.00 |
| a1200_060 | 0.80 / 0.80 / 0.80 / 0.97 | 0.79 / 0.79 / 0.79 / 0.97 | 0.80 / 0.80 / 0.80 / 0.97 |

**Workload time per unit alone**, CCK:

| Model | Region | loop | strt | data | mix |
|---|---|---|---|---|---|
| a500 | chip and slow | 2,019 | 36,464 | 22,632 | 38,859 |
| a1200 | chip | 272 | 18,505 | 10,184 | 26,944 |
| a1200f | fast | 272 | 6,471 | 3,888 | 9,102 |
| a500acc | chip | 155 | 29,960 | 16,610 | 37,089 |
| a500acc | fast | 155 | 3,693 | 2,218 | 5,191 |

**Caches** (CAC: workload time with all caches off, as a ratio to the normal setting):

| Model | Region | `loop` | `strt` |
|---|---|---|---|
| a1200, a1200f | chip | 5.13 | 1.00 |
| a1200f | fast | 1.59 | 1.00 |
| a500acc | chip and slow | 13.8 | 1.00 |
| a500acc | fast | 1.59 | 1.00 |
| a1200_030 (approximate) | chip / fast | 58.5 / 9.02 | 1.00 / 1.00 |
| a1200_040, a1200_060 (approximate) | chip / fast | 12.7 / **1.00** | 1.09-1.20 / 1.00 |
| a1200_ec040, a1200_ec060 (approximate) | chip / fast | 11.7 / **1.00** | 1.09-1.21 / 1.00 |

- The first build printed wrong `loop` ratios on the fast models: the ratio arithmetic
  overflowed 32 bits (section 10). Every printed ratio now matches cck/unit (caches off) /
  cck/unit (alone) within the rounding of cck/unit.
- On the 68040/68060 models, turning the caches off leaves fast-RAM code exactly as fast
  (1.00). That is an emulator artefact. On the 68060, superscalar dispatch off ("noss")
  changes nothing measurable (1.00).

**CPU state at boot.** On the emulated 68040/68060 (with and without MMU), Kickstart 3.1 had
already set:
- DTT0 = $0000C040: $00000000-$00FFFFFF, data cache-inhibited, precise;
- ITT0 = ITT1 = DTT1 = $00FFC000: everything else cachable;
- CACR $00008000 (68040) / $0000A000 (68060): no data cache;
- on the 68060, PCR $04310602: an LC/EC060, revision 6, superscalar dispatch off;
- TC $00000000: the MMU off.
The real TF1260 may differ; its CPC lines will show it.

Re-run: `$PY tools/build/hwtest.py run --write` (all 10 models; 2 min 24 s wall time with
`--jobs 6`), then `hwtest.py table`. The baseline of this section is in `build/hwtest/emu/`
(gitignored), the step-1 baseline (build 139396) in `build/m2s1/hw/out2/emu/`.

### 5.1 Calibration against the game (emulated A1200)

The game itself, measured in the M2 prototype: S = 0.463 with ABCD blits all frame vs 1.075
without, so the CPU runs at **0.431x**, and the blitter at 0.79x.

| Workload in chip RAM, ABCD blits | CPU speed | Blitter speed |
|---|---|---|
| loop (cached) | 0.997 | 1.00 |
| strt (instruction fetch only) | 0.487 | 0.80 |
| data (memory traffic only) | 0.421 | 0.79 |
| **mix** | **0.438-0.440** | **0.79** |
| the game (prototype) | 0.431 | 0.79 |

- `mix` is within about 2 % of the game on both sides: the CPU figure is 0.439 in build
  385871, 0.438 in build 139396 and 0.439-0.440 in the first build (+1.6 % to +2.1 % against
  0.431). `data` is within 3 %. A re-seeded `mix` with half-length runs gives the same figure
  (0.439, verification). So the `CPU chip mix` ABCD figure of a real stock A1200 is the number
  to compare with R6.

**The display.** The disk measures on a display of 256 lines with DDFSTRT $38. The prototype
measured the game on 240 lines with DDFSTRT $38, and the design uses 240 lines with DDFSTRT
$18. The 16 extra lines take 768 more bitplane slots per frame (16 lines x 48 slots, about 1.1 %
of the frame). H2 measured all three displays with otherwise identical disks (emulated a1200,
`build/m2/h2/dsp/`):

| Display | BLT ABCD alone, CCK/word | `mix` CPU, ABCD | `mix` blitter, ABCD | `mix` alone, CCK/unit |
|---|---|---|---|---|
| the disk: 256 lines, DDFSTRT $38 | 4.97 | 0.439 | 0.794 | 26,944 |
| the prototype: 240 lines, DDFSTRT $38 | 4.89 | 0.438 | 0.794 | 26,597 |
| the design: 240 lines, DDFSTRT $18 | 4.89 | 0.436 | 0.794 | 26,560 |

- The extra lines make the blitter and the CPU each about 1.3-1.6 % slower in absolute terms,
  but the speed **ratios** move by 0.001 at most. The calibration therefore holds. Of the
  0.008 gap between `mix` and the game, the display explains at most 0.001.
- On the design's own display `mix` reads 0.436 (+1.2 % against the game).
- So compare a real machine's figures with the emulated **disk** figures (0.439, same
  display). The display difference to the design moves the ratio by less than 1 %.

**On real hardware**, read the figure as follows (est., if the effect is proportional):
- a figure near 0.44 confirms the time-sliced design;
- a clearly higher figure would make overlap mode (decision D) worth more than section 9
  estimates.

ACD and AD blits load the CPU like ABCD (0.44). D-only fills leave much more of the bus free
(0.91).

---------------------------------------------------------------------------------------------------

## 6. Readiness of the port for 68020-68060 machines

### 6.1 Findings

| Topic | M1 HAL as committed | With `src/hal/cpu.s` (6.3) |
|---|---|---|
| **VBR** | Moved to the HAL's table with MOVEC on 68020+ (bootblock: VBR = 0 first). Correct on 68010-68060. The vectors live in chip RAM, which is right for any CPU | unchanged |
| **CACR** | Bootblock and HAL write $0809/$09 (the 68020/68030 layout). On a 68040/68060 these bits mean nothing, so **all caches end up off**. That is safe but slow, and the "clear" bit then clears nothing | per-CPU values: 020 I-cache; 030 I-cache, data cache off; 040/060 instruction cache (+ 060 branch cache), data cache off for chip RAM; 060 superscalar on |
| **MMU / transparent translation** | Untouched. Chip RAM is identity-mapped in every Amiga MMU setup. If a board ROM or library had enabled the MMU with page tables in chip RAM, the unpacked game image would overwrite them (**risk**). Kickstart 3.1 alone leaves the MMU off and sets DTT0 = chip uncached (emulated) | TTRs pinned: DTT0 = $00000000-$00FFFFFF data cache-inhibited precise, ITT0 = same range cachable. TTRs take precedence over page tables, so the HAL's whole address space no longer depends on the MMU state. TC is never written. MMU presence is reported only where it is certain (6.4) |
| **Copyback data** | The bootblock disables the 040/060 caches **without pushing them**. If anything had left chip RAM in copyback mode, dirty lines of the just-loaded payload would be lost. Kickstart 3.1 leaves no data cache on (emulated), so this does not happen at boot | CPUSHA before every cache change |
| **Exception frames and the body's RTE** | The HAL builds a format-0 frame (SR, PC, format word) before jumping to the game's vblank body, which ends in RTE. Valid on 68010-68060. The game never runs with the M bit set, so the 020/030/040 never stack throwaway frames. A 68000 (A500 port, M8) needs a 3-word frame instead | unchanged; the crash handler also decodes 68040 format 7 and 68060 format 4 fault addresses |
| **Replay breakpoints** (self-modified code, test builds) | `hal_icflush` sets CACR bit 3: right on 020/030, a no-op on 040/060. Harmless today only because those caches are off | `hal_icflush` = `cpu_flush`: CPUSHA BC on 040/060, plus the branch-cache clear (CACR CABC) on the 060 |
| **Unimplemented on the 68060** (MOVEP, CAS/CAS2, CHK2/CMP2, 64-bit MULx/DIVx) | None in the game (code-map section 6), the HAL, bg.s, both bootblocks, the test program, Shrinkler or unzx0 (checked with a pattern search; the test program rechecked for build 385871). The HAL's MULU.L is the 32-bit form, which the 060 implements | unchanged |
| **Address space** | 030/040/060 have 32-bit addresses. All game pointers seen have a zero top byte (code-map section 6), and every HAL address is below $01000000, so 24-bit aliasing never matters | unchanged |
| **Timing** | Beam-timed (VPOSR, VERTB), never CPU loops. The game is timer-driven. A faster CPU only raises S. Blitter waits do the dummy DMACONR read first (bg.s); INTREQ is cleared twice | unchanged |

### 6.2 Evidence (emulated)

The M1 exact-replay build of the attract scenario (with the BG renderer and replay
breakpoints) was run on each model and compared with MAME at 20 state dumps to vbl 1,800
(`m1run.py lockstep`, through a scratch wrapper that swaps the model):

| HAL | a1200 | a1200_030 | a1200_040 | a1200_060 | a1200_ec060 |
|---|---|---|---|---|---|
| as committed | 20/20 equal (M1) | 20/20 | 20/20 | 20/20 | - |
| with `cpu.s` (step-1 final version) | 20/20 | 20/20 | 20/20 | 20/20 | - |
| with `cpu.s` (H2 version) | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 |

- The H2 row uses the committed HAL (from git HEAD) patched as in 6.3. It runs with no crash,
  no unexpected interrupt, no failed replay interrupt and no missed dump (scratch:
  `build/m2/h2/halcpu/`).
- No crash, no unexpected interrupt and no lost replay sync in the step-1 runs either. The
  verification of spike H also ran the first version of the `cpu.s` HAL on another scenario
  (m1_demo, 34 dumps to vbl 6,000): 34/34 on all four models (and 34/34 with the step-1 final
  version on the a1200_040).

**Replay timeout on the 040/060 (second verification of step 1).** m1_attract has only 6
bodies delivered at replay breakpoints, so it tests the breakpoint path lightly. m1_stage1 (312
breakpoint bodies, 29 dumps to vbl 4,400):
- the committed HAL: 29/29 on a1200, a1200_030, a1200_040 and a1200_060;
- the `cpu.s` HAL (first and final version): 29/29 on a1200 and a1200_030, but only 8/29 on
  a1200_040 and a1200_060. The replay loses sync at vbl 124-126 (6-8 of 312 breakpoint
  bodies delivered) and the game then drifts by one tick;
- the cause is the replay harness, not the game: the breakpoint-heavy stretch after the start
  press keeps a body due for just over 100 frames (vbl 120-180 takes 113 frames with the
  committed HAL, 118 with `cpu.s`), and the HAL gives up after `IRQ_TIMEOUT` = 100 frames.
  The extra time comes from `hal_icflush` = `cpu_flush` (CPUSHA BC) on PUAE's 040/060 core.
  Bisected: `cpu.s` with caches off still fails, `cpu.s` with the committed `hal_icflush`
  passes 29/29, `cpu_flush` without `cpu_setup` fails;
- with `IRQ_TIMEOUT` = 1,000 the final `cpu.s` HAL passes 29/29 on a1200_040 and a1200_060.
So T2 should raise `IRQ_TIMEOUT` (replay test builds only) before it uses emulated 040/060
lockstep runs as evidence. Normal builds call `cpu_flush` only once, after the unpacking.
H2 changed neither `cpu_flush` nor `cpu_setup`, so this finding stands.

The probe handler of `cpu_detect` was also tested on its own with hand-built exception
frames, because PUAE never stacks the 68LC040's format $4 frame for a line-F instruction
(its `a1200_040` model passed with the old handler). On the emulated 68020, 68030, 68040 and
68060, a format $0 frame (PC = the probe) and, on the 040/060, a format $4 frame (PC = the
next instruction) both resume right after the probe, with a balanced stack. The handler of
the first version (add 4 to the stacked PC) resumes 4 bytes too far on the format $4 frame,
which is the crash a real 68LC040/EC040 would have had.

Timing (step 1), with both HALs built through the same scratch pipeline (the same payload,
without the BG tile blob, so the boot is shorter than the committed M1 build's):

| Model | HAL | Boot (frames) | Empty tick (CCK) | Vblank body (CCK) |
|---|---|---|---|---|
| a1200 | as committed / `cpu.s` | 517 / 517 | 183.1 / 187.6 | 657.6 / 663.0 |
| a1200_030 (approximate) | as committed / `cpu.s` | 328 / 328 | 163.6 / 169.0 | 596.7 / 606.7 |
| a1200_040 (approximate) | as committed / `cpu.s` | 1,589 / 1,517 | 278.9 / 118.2 | 1,128 / 509 |
| a1200_060 (approximate) | as committed / `cpu.s` | 1,589 / 1,517 | 278.9 / 118.2 | 1,128 / 480 |

- "Boot" counts frames to the end of the unpacking, which runs before `cpu.s` does. On the
  040/060 it is slow in both builds because the bootblock's CACR write turns every cache off
  there (6.3). The 72 frames between the two builds there arise before `cpu.s` runs, so they
  belong to the payload or to the approximate timing, not to `cpu.s`. H2's build with the
  larger `cpu.s` takes 1,589 frames there.
- On the a1200 and the 68030 the small differences come from code layout. The H2 build gives
  the same vblank body figures (a1200 663.0, a1200_030 606.7 CCK).
- On the 040/060 the HAL with `cpu.s` runs with the instruction cache on, the committed one
  with all caches off. The body figures are approximate-timing figures for this scenario
  only; in m1_demo the verification measured about 1,666 CCK on the 040/060 against 1,334
  on the a1200. Do not quote them as a speed-up.

**Not verifiable here:**
- PUAE does not model 68040/68060 cache incoherency, so a missing flush would not show in the
  emulator;
- the TF1260's own boot state.
Both need the real machine: the CPC lines of run 2, and the M2 build later.

### 6.3 `src/hal/cpu.s` and how M2 step 2 integrates it

API (supervisor mode; each routine masks interrupts while it runs and preserves registers
except the result):

| Routine | In | Does |
|---|---|---|
| `cpu_detect` | d0 = AttnFlags | Fills `cpu_info` (type 0/10/20/30/40/60, FPU, MMU 0/1/2, entry VBR/CACR/TC/TTRs/PCR); returns the type in d0. MOVEC VBR/CACR only when AttnFlags says 010/020; everything finer is probed with a temporary illegal-instruction/line-F handler. Each probe is armed first (`cpu_arm` records the address after the 4-byte probe instruction) and the handler resumes there, whatever PC the frame holds: a 68LC040/EC040 stacks the *next* instruction's address for an FPU instruction (format $4), every other case the probe's own address (format $0) |
| `cpu_setup` | d0 = CPUF_* options, a0/d1 = fast window base/size (0 = none) | Sets the caches as in 6.1. `CPUF_DCACHE` and `CPUF_FASTEXEC` add DTT1 copyback / ITT1 for a fast-RAM window (a future fast-RAM profile); `CPUF_SUPER` turns on 060 superscalar dispatch; `CPUF_NOCACHE` turns everything off |
| `cpu_flush` | - | After writing code: CI on 020; CI+CD on 030; CPUSHA BC on 040; CPUSHA BC + CABC on 060 |
| `cpu_restore` | - | Puts CACR, the TTRs and PCR back (programs that return to the OS) |
| `cpu_mmutest` (H2, optional) | a0 = `CPU_MT_BUF` (2,048) bytes of scratch RAM below $C0000000 | 68060 with `cpu_mmu` = 2 only: the translation test of 6.4; returns `cpu_mmu` in d0 and fills `cpu_mmu_st`, `cpu_mmu_pa`, `cpu_mmu_want`. The M2 HAL does not need it; a future MMU HAL (fast-RAM option b) would call it |

`cpu_mmu` (byte): `CPU_MMU_NONE` 0, `CPU_MMU_YES` 1, `CPU_MMU_UNKNOWN` 2 (6.4). Until H2 it
was 1 whenever the MMU registers answered.

**What the test disk does, and how the port differs.** The disk calls `cpu_setup` with
`CPUF_DCACHE | CPUF_SUPER | CPUF_FASTEXEC` and its fast-RAM test block as the fast window.
- For chip RAM that equals the port's settings: data cache off through DTT0, instruction
  cache on, the 060 branch cache and superscalar dispatch on.
- On a 68040/68060 the disk also caches its fast-RAM test block: copyback data through DTT1
  and instructions through ITT1. Its `CPC test` line therefore shows non-zero `dtt1`/`itt1`,
  and its `cacr` has the data-cache bits.
- The M2 port calls `cpu_setup(CPUF_SUPER)` without a window: DTT1 = ITT1 = 0, no data cache.
- On a 68020/68030 the window changes nothing.

Changes for `src/hal/hal.s` (T2 owns it; tested on a scratch copy, see 6.2):

1. Replace the "68EC020: instruction cache on" block after the unpacking with the lines below.
   (As integrated by T2 in step 2, `cpu_detect` and `cpu_setup` run **before** the unpacking,
   so it runs with the instruction cache on, and only `cpu_flush` follows it; hal.md 13.8. The
   test disk itself is unaffected.)
   ```
	move.l	d7,d0			; AttnFlags
	bsr	cpu_detect
	moveq	#CPUF_SUPER,d0		; chip RAM only: no data cache, no fast window
	sub.l	a0,a0
	moveq	#0,d1
	bsr	cpu_setup
	bsr	cpu_flush		; the image is code just written
   ```
2. Make `hal_icflush` a `bra cpu_flush`.
3. In `hal_exc`, also take the fault address from frame format 4 (68060, +8) and format 7
   (68040, +$14).
4. Add `include "cpu.s"` before the data section. It ends with `machine 68020`.

H2 changed nothing in these steps. `cpu.s` grew by `cpu_mmutest` and three `cpu_info` fields
(about 520 bytes).

Change for `src/boot/boot.s` (not owned here): on a 68040/68060 (AttnFlags bit 3), run
`CPUSHA BC` and then write CACR = 0 instead of $0809, so no dirty line is ever dropped and
the mover runs with clean caches. The payload's `cpu_setup` then enables what it needs.

### 6.4 MMU detection: what can be told apart safely (H2)

The EC parts answer the MMU register probes like the full parts. Until H2, `cpu_detect` set
"MMU present" whenever MOVEC TC (PMOVE TC on the 030) answered. So it reported an MMU on an
EC040 or EC060, and the PCR ID $0431 is the same for the LC060 and the EC060. What the
Motorola manuals say about the EC parts decides what can be probed:
- **MC68EC060** (M68060 User's Manual, 1.1.2 and appendix B): the TTRs work normally. MOVEC to
  URP, SRP and the TC E bit report no exception, but are undefined. PFLUSH and PLPA (load
  physical address) are "not supported" and "must not be used"; appendix D gives PLPA's
  MC68EC060 operation as "No Operation" and says it "must not be executed on an MC68EC060".
  PFLUSH "operates as a virtual NOP".
  PLPA does no table search: an address that misses the TTRs gets the default transparent
  translation of the TC, so the address register is "never changed". It takes an access error
  only on a supervisor or write-protection violation; neither applies to the test's PLPAR
  (supervisor mode, a read, the TC's default write protection off).
- **MC68EC040** (M68040 User's Manual, appendix B): PTEST "causes random bus cycles", MOVEC to
  URP/SRP "will produce indeterminate results", PFLUSH is indeterminate.
- **MC68EC030**: the programmer's reference lists PMOVE to TC/SRP/CRP for the full 68030 only,
  and says nothing on what the EC030 does with it.

So `cpu.s` now reports:
- **1 (present)** only from the CPU's identity: a 68040 with an FPU (only the MC68040 has one,
  and it has the MMU), or a 68060 with PCR ID $0430 (MC68060);
- **0 (none)** on 68000-68020 (a 68851 is not probed), on a 68030 whose PMOVE TC traps, or when
  the 68060 test finds no translation;
- **2, "?" (not determined)** for a 68030 that answers PMOVE TC, a 68040 without FPU, and a
  68060 with ID $0431 until the test has run.

**The 68060 test** (`cpu_mmutest`, run by the disk after its first save). It asks the MMU to
translate one test address with PLPAR, through a three-level table (4 KB pages) in a 2 KB
chip-RAM buffer that maps that one page to a page of the buffer. Why it should be safe on every
68060 variant (on the EC060 it relies on the documented behaviour of instructions and
registers that Motorola says must not be used there):
- During the test the four TTRs cover $00000000-$BFFFFFFF, which holds everything the CPU
  really accesses meanwhile: the code, the stack, the vectors and the buffer (checked first;
  otherwise result `address`). TTRs work the same on all variants and take precedence over
  the MMU, so setting TC E changes no real access.
- The test address, $C3A5C123, lies in the uncovered range and **is never accessed**: PLPA
  only translates it. On the EC060 PLPA leaves it unchanged, and the result is
  `untranslated`.
- Caches are pushed and off during the test. The descriptors are preset "used", so the table
  walk only reads them. PFLUSHA runs before and after (no operation on an EC060).
- An access error during the walk, or an unexpected illegal-instruction or line-F trap, is
  caught by the armed probe handler. The test then resumes after PLPA: result `trapped`.
- If TC E is already set (someone uses the MMU), it is not run: result `mmu-on`.
- CACR, TC, URP, SRP, DFC, the TTRs and the vectors are put back as found.

The residual risk is a chip that behaves like neither documented part, for example a
relabelled one with a partly working MMU. That is why the disk runs the test only after the
first save, under its own screen (section 3.5).

**Emulated evidence (build 385871 and planted faults):**

| Case | Model | Result |
|---|---|---|
| LC060 (PUAE MMU on) | a1200_060 | `translated`, pa = want = $00041123, SYS mmu 1 |
| EC060 (PUAE MMU off) | a1200_ec060 | `untranslated`, pa = $C3A5C123, SYS mmu 0 |
| 68LC040 / EC040 / 68030 | a1200_040, a1200_ec040, a1200_030 | `unsafe`, SYS mmu ? |
| Planted: root descriptor invalid (access error in the walk) | a1200_060 | `trapped`; the run completes normally |
| Planted: expected page off by 8 KB | a1200_060 | `other`, pa $00041123, want $00043123 |
| Planted: TC E set at entry | a1200_060 | `mmu-on` |
| Planted: address limit $1000 | a1200_060 | `address` |
| Planted: endless loop instead of PLPA | a1200_060 | the MMU-test screen stays; the written RESULTS.TXT holds everything, with `CPC mmutest result pending` and `SYS mmu ?` |

Every planted run except the hang reached the result pages, passed the scroll test (126/126)
and ended with a complete report. PUAE models no real EC060's undefined behaviour, so the
safety argument rests on Motorola's documentation, not on the emulator.

---------------------------------------------------------------------------------------------------

## 7. Results that matter for M2

### 7.1 Pause and resume through BLTEN

Pause and resume is exact on every model, 480 random trials each. The trials cover:
- ABCD, ACD, AD, D-only and descending AD;
- random shifts, masks and sizes;
- 1-3 CPU-timed pauses per blit, or a copper-timed pause like the M2 display list's;
- pauses spanning a vertical blank.
Hits, i.e. pauses that really froze a busy blit, number 378-530 per model (503 on the
a1200). A paused blit never finished while BLTEN was off. The fallback of
m2-design.md section 5 (copper restart only) is not needed, pending real hardware.

### 7.2 Blitter state between blits (design rule for T2/T3)

PUAE clears the A and B "previous word" registers at every blit start (a_carry and b_carry
$0000). A CPU or copper write to **BLTBDAT** is different: it is shifted at once by the
current BSH, together with the B word left over from the previous blit (bdat_shift $FF00).

The M2 plane 4-7 draw (m2-design.md 4.3: ACD, BLTBDAT = the bank bit, BSH = the object's
shift) would therefore take `BSH` bits of the previous blit's B data into every word of the
bank planes. **Rule:** in those blocks, write BLTCON1 with BSH = 0 *before* BLTBDAT. The
constant $0000/$FFFF needs no shift. Alternatively, write BLTBDAT twice. The pause test hit
this effect before its reference and paused runs were made to start from the same state.
The BST line of the real machines will confirm or correct it.

### 7.3 Contention beyond the A1200 (est. from the emulated figures)

- **A500 (68000).** Code and data in chip or slow RAM run at 0.39x under ABCD/ACD/AD blits
  (mix), and the blitter at 0.75x. Slow RAM gives no relief. Time slicing matters even more
  there (M8).
- **Fast RAM** removes the contention completely, both ways (1.00x):
  - on the 14 MHz A1200, `mix` runs 2.96x faster from fast RAM than from chip RAM, even with
    the blitter idle;
  - on the 25 MHz 68020 A500 it runs 7.1x faster.
  These are synthetic figures. For the game they would hold only for code and data that a
  relocated build places in fast RAM (decision A, option 3).
- **68060 on the A1200 chip bus** (function-level model only): its chip-RAM workloads lose
  about as much as the 68EC020's. A TF1260 running the port from chip RAM is therefore
  bounded by the chip bus. Real figures come from run 2.

---------------------------------------------------------------------------------------------------

## 8. Files and re-run

| Path | Purpose |
|---|---|
| `src/hwtest/boot.s` | OS-friendly bootblock: loads the program to any chip RAM address, keeps the OS |
| `src/hwtest/hwtest.s` | main program: relocation stub, OS phase, takeover and give-back, system info, report header, results file, the 68060 MMU phase, result pages, reboot |
| `src/hwtest/measure.s` | time base, workloads, copper chain, contention runs, cache variants |
| `src/hwtest/pause.s` | pause/resume trials, blitter-state test |
| `src/hwtest/scroll.s` | AGA FMODE 3 shear-scroll test |
| `src/hwtest/text.s` | font copy, text screen, report buffer, number formatting, 68000 arithmetic |
| `src/hal/cpu.s` | CPU detection, MMU test, cache setup and flush (shared with the HAL) |
| `tools/build/hwtest.py` | build (relocation by double assembly, OFS writer), emulator runs, tables, results reader with same-build baselines, scroll check |
| `tools/amiga/emu.py` | models `a1200f`, `a500acc`, `a1200_030`, `a1200_040`, `a1200_060` (per-model core options), `a1200_ec040`, `a1200_ec060` (extra UAE config lines) |

```sh
PY=tools/.venv/bin/python
$PY tools/build/hwtest.py build [--out DIR]                 # default build/hwtest/
$PY tools/build/hwtest.py run [--models a500 a1200 ...] [--write] [--jobs N]  # emulated runs, DIR/emu/
$PY tools/build/hwtest.py table                             # markdown tables of section 5
$PY tools/build/hwtest.py results FILE --ref a1200 [--baseline DIR] [--no-run]   # section 3.7
$PY tools/build/hwtest.py scrollcheck DIR/emu/a1200_scroll*.png
$PY tools/amiga/emu.py selftest --models a500 a500c a1200 a1200f a500acc a1200_030 a1200_040 a1200_060 a1200_ec040 a1200_ec060
```

**Build notes.**
- The program is assembled twice (origins 0 and $10010, `-no-opt` so that both have the same
  layout). Every 32-bit difference is a relocation; any other difference stops the build.
- The 16-byte report header in chip RAM ('HWTR', length, 'RUN '/'DONE') lets the harness find
  the report in a chip-RAM dump. Since H2 the state turns 'DONE' only when the report is final
  and saved (after the 68060 MMU phase).
- `run --write` uses a writable copy of the disk and reads RESULTS.TXT back with an
  independent OFS reader. On all 10 models, KS 1.2 and KS 3.1, it was written byte-identical
  to the final report in memory.
- Build 385871: program 17,662 bytes, 479 relocations, payload 19,584 bytes (section 0).

---------------------------------------------------------------------------------------------------

## 9. Open points

- Real hardware: the author ran build 139396 on all four machines and build 385871 on the
  A1200 + TF1260 (m2.md section 5). Sections 5 and 7 are the comparison points; run 1 (a stock
  A1200) is the one that settles risk R6.
- Untested anywhere: AmigaDOS reading the disk, Gotek write-back, Greaseweazle or TransADF
  reading or writing it, and the FS-UAE procedure (3.6). Tested in emulation only: the
  write-protected disk, the purple and MMU-test hang screens.
- The 68060 MMU test rests on Motorola's documentation of the LC060 and EC060. On the EC060
  that documentation gives PLPA as a no-operation and the MMU registers as raising no
  exception, but also says they must not be used there (6.4). The test works on both emulated
  variants and on the author's TF1260 (an LC060: `translated`, no hang); a real EC060 is
  untested. LC040 against EC040, and 68030 against EC030, stay "not determined": no probe is
  documented as safe on the EC part.
- Whether the TF1260 can be disabled, its boot-time MMU state, and where its fast RAM appears
  are unknown here. The CPC and MEM lines of run 2 will show the latter two.
- 68030-68060 timings cannot be emulated with PUAE (section 5). PUAE also does not model
  68040/68060 cache incoherency, so `cpu_flush` on a real 040/060 is untested.
- `RESULTS.TXT` keeps all 24 pre-allocated data blocks, the unused ones with a data size of
  0. Kickstart reads and writes it correctly, but AmigaDOS itself would never lay out a file
  like that; the first Workbench check (3.4) covers it.
- NTSC is tolerated: CCK figures assume 227 CCK per line, about 0.2 % off on NTSC.
- The "NOT saved" footer prints the error code a few columns right of its text (cosmetic).

---------------------------------------------------------------------------------------------------

## 10. Revision after verification (step 1)

The independent verification of spike H reproduced the build bit for bit and every figure
the M2 design uses, and found the following, now fixed:

| Finding | Fix | Check (emulated) |
|---|---|---|
| The CAC ratio overflowed 32 bits above about 6x and printed wrong values on fast CPUs (blocking for real hardware) | `muldiv` (text.s) forms the full 64-bit product and divides 64 by 32 bits. `udiv32` got an extra carry check for divisors of 2^31 and up; that check never fires (with a 32-bit dividend the remainder cannot pass 32 bits), so the old `udiv32` was already correct | 2,000 random vectors of every magnitude (904 products above 32 bits, 144 divisors of 2^31 and up) on the emulated 68000 and 68020: 0 errors, against 824 errors with the old routines (all in `muldiv`). Second verification, own vectors read from disk (6,500, incl. edge cases; 3,487 products above 32 bits, 390 divisors of 2^31 and up): 0 errors on both CPUs; the old `muldiv` fails 3,401; planted faults in the new `muldiv` (no carry check: 163 fails; middle carry dropped: 8) are caught. All 8 models re-run: every CAC ratio matches its cck/unit column (section 5) and lies inside the interval allowed by the raw run times |
| `cpu_detect` would crash a real 68LC040/EC040 at its FPU probe | probes are armed with `cpu_arm`; the handler resumes at the recorded address (6.3) | synthetic format $0/$4 frames (6.2); detection lines (SYS, CPC) unchanged on all 8 models; M1 lockstep with the `cpu.s` HAL 20/20 on a1200, a1200_030, a1200_040, a1200_060 |
| `hwtest.py run` never captured scroll step 0 (and missed step 15 on the a1200) | a shot every 10 frames until all 16 steps were seen | 16/16 steps on every AGA model; a planted fault at one step is reported (3.8) |
| `hwtest.py results` skipped the comparison silently without a baseline and ignored BLR lines; CAC lines were never parsed | an error without a baseline; BLR, CAC and BST compared; CAC parsed and tabulated | run on the written a500acc image |
| `emu.py` said 25 MHz for `a500acc`; PUAE runs it at 24.8 MHz | text corrected (the option is unchanged) | `emu.py selftest` passes |
| measure.s claimed the emulator does not advance the CIA-B TOD every line | comment corrected (tod50 = 15,650 = 50 x 313) | - |

---------------------------------------------------------------------------------------------------

## 11. Revision in M2 step 2 (task H2)

A completeness review of step 1 found gaps in the disk and this guide. All fixed; build
385871 (section 0). Scratch and evidence: `build/m2/h2/`.

| Finding | Fix | Check (emulated) |
|---|---|---|
| The guide named no prebuilt disk | Section 0: path, SHA-1, build id, rebuild | two builds bit-identical |
| The bring-back list lacked CPC, MEM and CAC | Section 3.3 | - |
| "Two runs per configuration" conflicted with "one image per configuration" | Section 3.2: one run per image | - |
| No guidance for run 2 on the TF1260 or for a crash or hang | Section 3.5; the disk now shows a purple screen during CPU setup; README.TXT points there | planted hangs: purple screen in CPU detection; MMU-test screen and a complete RESULTS.TXT with `pending` |
| No FS-UAE procedure | Section 3.6, including `writable_floppy_images`; `results` reports an unwritten image | the placeholder message |
| No fallback when AmigaDOS cannot read RESULTS.TXT; no plan for the A500 without hard disk | Section 3.4 | - |
| The DSP row called the disk's display the M2 design's | DSP row and the report's own DSP line corrected; section 5.1 measures the three displays | 0.439 / 0.438 / 0.436 |
| "Sets the caches exactly as the port will" was wrong | Section 6.3: the disk also caches its fast-RAM block | - |
| Untested paths were not marked | Sections 2, 3.4, 3.6, 9 | write-protected disk: "NOT saved, error 28", image unchanged (KS 1.2, KS 3.1) |
| `hwtest.py results --ref` needed a baseline in `build/hwtest/emu/` that did not exist | That baseline now exists for build 385871 (all 10 models); `results` finds a baseline of the same build anywhere under `build/`, or runs the model headless on an image of that build | same build, step-1 build, generated baseline (26 s), `--no-run` warning, typed lines |
| `cpu.s` claimed an MMU whenever MOVEC TC answered; PCR ID $0431 is shared by the LC060 and EC060 | `cpu_mmu` 0/1/2 (6.4); `cpu_mmutest` for the 68060; the disk runs it after the first save and rewrites the file | a1200_060 `translated`, a1200_ec060 `untranslated`; four planted faults reach their branch; M1 lockstep 20/20 on 5 models |
| No emulated EC part | `a1200_ec040`, `a1200_ec060` in `emu.py` (additive) | `emu.py selftest` passes on all 10 models |
