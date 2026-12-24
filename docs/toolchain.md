# Amiga toolchain and automated test harness

Status: Phase 0 done. Toolchain builds from pinned sources; the headless harness boots ADFs on
emulated A500 (KS1.2) and A1200 (KS3.1) and checks screenshots/RAM programmatically
(selftest passes on all three models); blitter benchmark results in section 5.

**Verification (2026-11-20): confirmed with corrections.** An independent re-run reproduced the
selftest and bobbench byte-identically; a probe payload confirmed the entry contract and memory
maps (slow RAM on a500 only, 24-bit 68EC020 on a1200); a single-blit timing payload showed PUAE's
blitter timing matches the HRM (ABCD 4 / ABD 3 / AD 2 colour clocks per word plus ~2 % refresh)
on OCS and AGA; no window or GUI registration during runs. Corrections: the hello-loop cycle count
(34, not 30), the reading of the nasty-off loss, and the boot-payload ceiling (measured).

Quick start (from the repo root; tested on macOS 26 / Intel; the Linux code paths exist but are
untested; needs cc/c++/make/git/curl and Python 3):

```sh
python3 -m venv tools/.venv && tools/.venv/bin/pip install -r tools/requirements.txt
tools/hooks/install.sh                            # ROM-content guard on commit, message and push
tools/setup.sh                                  # vasm, vlink, shrinkler, zx0, PUAE core -> tools/bin/
tools/setup.sh wasm                             # (after packers; node + npm) the web build's tools -> tools/bin/wasm/
tools/.venv/bin/python tools/amiga/emu.py selftest
```

The release build (the disks from your ROM set): README.md, "Building" (`tools/prepare.sh`, then
`tools/build/release.sh OUT`). Both run their steps through `tools/build/driver.py` (`driver.py steps prepare` lists
them); no step needs MAME: the install's icon is rendered from the ROMs (tools/build/whdicons.py, since session 42).

`selftest` assembles `src/boot/boot.s` and `src/test/hello.s`, writes `build/amiga/hello.adf`, boots
it headless on each emulated model, and checks the screenshot pixels and a chip-RAM dump.
It prints one JSON line per model and `SELFTEST PASS` (exit code 0) or `SELFTEST FAIL` (exit code 1).

## 1. Toolchain (`tools/setup.sh`)

| Tool | Version | Source | Licence | Output |
|---|---|---|---|---|
| vasm (CPU=m68k SYNTAX=mot) | 2.0g (m68k backend 2.8e, mot syntax 3.20; the snapshot of 14 Dec 2026) | Volker Barthelmann's snapshot `www.compilers.de/vasm.tar.gz` | free for non-commercial use (see vasm docs) | `tools/bin/vasmm68k_mot`, `vobjdump` |
| vlink | 0.18a | official `vlink/release/vlink.tar.gz` | free for non-commercial use | `tools/bin/vlink` |
| Shrinkler | git 17cff110 (2022, v4.7 line) | github.com/askeksa/Shrinkler | own permissive licence (LICENSE.txt); decrunch headers unrestricted; `ShrinklerDecompress.S`: "free to use ... for any legal purpose" | `tools/bin/shrinkler` |
| ZX0 compressor | git ecde3a2a (2021) | github.com/einar-saukas/ZX0 | BSD-3-Clause | `tools/bin/zx0` |
| ZX0 68000 depacker | git c807773e | github.com/emmanuel-marty/unzx0_68000 | zlib | source only: `tools/src-ext/unzx0_68000/unzx0_68000.S` |
| PUAE libretro core | git d366f77c (2026-11-09; WinUAE 5.3.1 based) | github.com/libretro/libretro-uae | GPL-2 | `tools/bin/puae_libretro.dylib` |

- `tools/setup.sh [all|asm|packers|emu]`. Everything is downloaded into `tools/src-ext/` and built
  into `tools/bin/` (both gitignored). Build time on the reference host (8-core i9, macOS): vasm+vlink ~15 s,
  packers ~10 s, PUAE ~60 s with `-j14`.
- vasm/vlink tarballs are pinned by sha256 (the "release" URL is overwritten in place at every
  release, so the hash pins the exact version tested):
  - `vasm.tar.gz`  sha256 `45a00dd9f97a3a29d63370fdf8cb15e6450539c2ad70d4309ac4e259dd9ced67` (2.0g, compilers.de; 2.0f's
    official tarball, sha256 `c84b2de1...`, until 2026-12-24: the release builds byte-equal with both, session 41)
  - `vlink.tar.gz` sha256 `8d151cdd30a4feb575a364e68810c2bc300fe1a7c074dbbee6fd1175a6c5bfae`
- On 2026-11-20 `sun.hasenbraten.de` answered "Server is under maintenance" (HTTP 404 on
  `/vasm/` and `/vlink/`). setup.sh therefore tries the official URL first and falls back to the
  Internet Archive capture of the same official URL (snapshot 2026-09-03, raw `id_` mode).
  Both paths are verified against the pinned sha256; `ALLOW_NEW_RELEASE=1` accepts a newer
  official tarball (then update the pins).
- Since 2026-12 `sun.hasenbraten.de` no longer offers vasm's source (its release address answers 404);
  setup.sh takes vasm 2.0g from Volker Barthelmann's own snapshot at www.compilers.de (decision 154), with the
  Internet Archive's capture of it (2026-12-15) as the fallback, both checked against the pin. The snapshot's
  archive has no `obj/` folder: setup.sh makes it before `make`.
- Git sources (Shrinkler, ZX0, unzx0_68000, PUAE) are pinned to commit hashes.
- 68000 depackers available for later: `ShrinklerDecompress.S` (best ratio, slow
  context-mixing decoder) and `unzx0_68000.S` (much faster LZ decoder, lower ratio).
  Decompression speeds were not measured here (can be done with the harness). Smoke test on
  a 200,000-byte host binary (not ROM data): Shrinkler `-d` 96,232 bytes, ZX0 100,417 bytes.
  Choice deferred to the asset-packing phase; both licences allow shipping them in the build.

Assemble a flat binary: `tools/bin/vasmm68k_mot -Fbin -m68000 -quiet -o out.bin src.s`
(`-m68020` for A1200-only code; the bootblock uses `machine 68020` only around `movec`).

## 2. ADF writer (`tools/amiga/adf.py`)

- DD ADF = 80 cyl x 2 heads x 11 sectors x 512 B = 901,120 bytes, sector dump in
  (cyl, head, sector) order, so a "disk byte offset" is simply the file offset.
  One track (one head of one cylinder) = 5,632 bytes.
- `adf.py build --boot build/amiga/boot.bin --payload P.bin --out X.adf [--file NAME=PATH[@DISK[:OFFSET]]]... [--max-disks 3]`
  - disk 1, bytes 0-1023: the bootblock from `boot.s`; adf.py fills its parameter block
    (offset 16, magic `MUGB`: payload disk offset, length, load address, entry, disk-set id)
    and computes the Kickstart checksum (sum of 256 longs with end-around carry, inverted).
  - the payload (format: `'MUGP'`, load address, code; entry = load address + 8) at byte 1024.
  - extra files: 512-byte aligned, first-fit in order, spilling onto disks 2..N (a file never
    straddles disks). Disks 2..N start with a non-bootable 1 KB header `MUGD`, set id,
    disk number, disk count (so a trackloader can verify the inserted disk).
  - output: `X.adf` (or `X_1.adf`, `X_2.adf`, ...) plus `X.manifest.json` (per disk: file, sha1,
    used/free bytes; per entry: disk, offset, size, span, track, sha1; boot parameters).
- `adf.py info X.adf ...` verifies size, bootblock checksum, prints the boot parameters or the
  data-disk header; exit code 1 on a bad checksum/size.
- Capacity per disk for raw data: 901,120 - 1,024 = 900,096 bytes.

## 3. Boot code

### `src/boot/boot.s` (1024-byte bootblock, KS1.2 to KS3.1)

1. Kickstart enters at offset 12 with A1 = trackdisk IOStdReq (DF0:), A6 = ExecBase.
2. `AllocMem(len, MEMF_CHIP)` (KS1.x trackdisk can only DMA into chip RAM), `CMD_READ` of
   `len` bytes from the payload offset, `TD_MOTOR` off. On failure: red screen.
3. Reads AttnFlags, MaxLocMem, exec version; `Disable()`, `Supervisor()`; then INTENA/INTREQ/
   DMACON all off, CIA-A/B interrupt masks cleared, VBR = 0 on 68010+, CACR = $0809 on 68020+
   (I-cache on and invalidated, data cache off).
4. A 58-byte position-independent mover is copied to $0000C0-$0000FF (unused vectors 48-63)
   and run from there: overlap-safe memmove of the payload to its load address, I-cache
   invalidate on 68020+, SSP = load address, jump to the entry.

Payload entry contract: supervisor, SR=$2700, all DMA/interrupts off, VBR=0, SSP = load
address (keep load address >= $1000; the stack grows down below the payload),
D0 = AttnFlags, D1 = MaxLocMem (chip RAM top), D2 = exec version, A0 = load address.
No OS calls after that point. Size of the bootblock code: ~350 bytes of the 1012 available.

Limits / notes: the bootblock loads the whole payload in one `CMD_READ` (any size that fits
in free chip RAM at boot; on a500c (KS1.2, 512 KB chip only) a 440 KB payload boots and 470 KB
fails with the red screen, so the ceiling is between 440 and 470 KB, measured). Bigger
games must load the rest with their own trackloader (to be written; the boot payload is
the natural place for it). Slow RAM ($C00000) is not touched by the bootblock.
Because the mover lives at $C0-$FF, the boot payload can never be loaded at $000000 itself. For
milestone 1 (ROM image at its native $000000 on the A1200), the payload (load address >= $1000,
enforced by adf.py) must copy or load the ROM image to $0 after taking over the vectors.

### `src/test/hello.s` (test payload, load address $2000, 488 bytes)

PAL lores 320x256, 4 bitplanes, OCS-compatible (writes FMODE=0, BPLCON3=$0C00,
BPLCON4=$0011 so AGA shows the same thing). Lines 0-127: eight copper colour bars of 16
lines (red, green, blue, yellow, cyan, magenta, white, orange). Lines 128-255: sixteen 20-px
vertical bands, band k = colour register k (bitplane test pattern). A level-3 vblank
interrupt counts frames. Status block at $000100: 'HELO', vblank count, AttnFlags,
MaxLocMem, exec version, DENISEID/LISAID, VPOSR, main-loop counter.

## 4. Emulator harness (`tools/amiga/emu.py`)

### Choice: PUAE (libretro-uae) driven by a tiny headless libretro front-end

- The core is a plain shared library (links only `libSystem`); `emu.py` loads it with
  Python `ctypes`, answers the libretro environment calls (core options, system dir,
  pixel format), discards audio, feeds input (none by default, or a Python callback), and
  calls `retro_run()` once per emulated frame as fast as the host allows. No window, no
  SDL, no Cocoa, no audio device: it cannot steal focus. Verified with `lsappinfo list`
  during a run (no python/uae/retro entry).
- Covers both targets with one engine: WinUAE 5.3.1 core = cycle-exact 68000 + OCS
  (A500) and 68EC020 + AGA (A1200). Options used: `cpu_compatibility=exact` (WinUAE
  `cpu_cycle_exact`, `cpu_memory_cycle_exact`, `blitter_cycle_exact`), no frameskip, no
  immediate blits, PAL, real floppy speed.
- Fully deterministic: emulated time is counted in frames, screenshots/dumps are taken at
  exact frame numbers (two identical runs give identical results). "Seconds" are converted
  with the 50.0 fps the core reports; a real PAL Amiga frame is 313 x 227 colour clocks
  (49.92 Hz), so "N seconds" is N x 50 emulated frames (0.16% longer than N real seconds).
- Screenshot = the core's framebuffer (XRGB8888) converted to PNG with numpy/Pillow:
  360x287 with `video_resolution=lores`, `vresolution=single`, `crop=disabled`, i.e. one
  output pixel per lores pixel and one line per PAL line (hello.s's 16-line bars measure
  exactly 16 px, its 20-px bands exactly 20 px).
- Memory dump = chip RAM via `retro_get_memory_data(RETRO_MEMORY_SYSTEM_RAM)` (512 KB on
  A500, 2 MB on A1200). Slow RAM is not exposed by the core; tests should report through
  chip RAM.
- Multi-disk sets: several `--adf` are passed to the core as an .m3u list; `--swap FRAME:INDEX`
  swaps DF0 through the libretro disk-control interface.

Rejected alternatives:
- FS-UAE 3.2.35 (installed app): SDL2/OpenGL GUI app; no real headless mode in that build
  (the `headless` string is WinUAE's window-style option), no "run N seconds then quit",
  screenshots only via hotkey. Would need `open -g` and still register with
  LaunchServices. Current FS-UAE master (4.x dev) has test-only env hooks
  (`FSEMU_AUTO_SCREENSHOT_FRAMES`, `FSUAE_GL_GRAB_FRAMES`) but still needs a GL window.
- vAmiga: very accurate OCS/ECS and has a headless runner, but no AGA, so it could not
  cover the A1200 target. Could be added later as a second opinion for A500 timing.

### Usage

```sh
PY=tools/.venv/bin/python
$PY tools/amiga/emu.py run --model a500  --adf build/amiga/hello.adf --seconds 8 \
    --png build/amiga/emu/a500.png --dump build/amiga/emu/a500.chip
$PY tools/amiga/emu.py run --model a1200 --adf build/amiga/d1.adf --adf build/amiga/d2.adf --swap 1500:1 \
    --shot 10:build/amiga/emu/s10.png --shot 40:build/amiga/emu/s40.png --opt puae_floppy_speed=0
$PY tools/amiga/emu.py check build/amiga/emu/a500.png --dump build/amiga/emu/a500.chip
$PY tools/amiga/emu.py selftest [--models a500 a500c a1200] [--seconds 8]
```

`run` prints one JSON line (frames, emulated seconds, wall time, speed, frame size, files).
The core's own log (it is chatty) goes to `build/amiga/emu/last_<model>.log` unless `--verbose`.
`--opt KEY=VALUE` overrides any PUAE core option (e.g. `puae_floppy_speed=0` for turbo
loading, `puae_cpu_compatibility=normal` for fast non-exact runs).
Python API: `Emu(model, [adf...]).run(frames, on_frame=cb)`, `.screenshot()` (numpy),
`.save_png()`, `.chip_ram()`, `.insert_disk(i)`, `.input_fn = f(frame, port, dev, idx, id)`.
One emulator instance per process (libretro cores keep global state).

| Model | Kickstart | CPU | Chipset | RAM | PUAE preset |
|---|---|---|---|---|---|
| `a500` | 1.2 (33.180) | 68000 7.09 MHz | OCS | 512 KB chip + 512 KB slow | `A500` |
| `a500c` | 1.2 (33.180) | 68000 7.09 MHz | OCS | 512 KB chip | `A500OG` |
| `a1200` | 3.1 (40.68) | 68EC020 14.18 MHz | AGA | 2 MB chip | `A1200OG` |

Kickstarts are never copied into the repo. Lookup order: env `MUG_KS12` / `MUG_KS31`, then
`tools/local.cfg` (gitignored; lines `KS12=/path/to/kick.rom`, `KS31=...`), then the default
FS-UAE folder `~/Documents/FS-UAE/Kickstarts/` with the usual dump file names. The SHA1 is
checked (warning on mismatch). The harness creates symlinks with PUAE's expected names
(`kick33180.A500`, `kick40068.A1200`) in `build/amiga/emu/system/` (gitignored).

### Results of the selftest (2026-11-20)

| Model | Result | Payload started at | Status block read back from chip RAM |
|---|---|---|---|
| a500 | PASS (bars + bands exact) | frame ~209 (4.2 s after power-on) | exec 33, AttnFlags 0, MaxLocMem $080000, DENISEID $FFFF (OCS), Agnus id 0 |
| a500c | PASS | frame ~188 (3.8 s) | exec 33, AttnFlags 0, MaxLocMem $080000 |
| a1200 | PASS | frame ~79 (1.6 s) | exec 40, AttnFlags 3 (68010+68020), MaxLocMem $200000, LISAID $F8, Alice id $23 |

("payload started at" = 400 frames - vblank count in the status block; measured.)
CPU sanity check from the same run: the hello main loop (`addq.l #1,d16(An)` + `bra.s`) ran
4,013 iterations/frame on the A500 (about 35.4 cycles each at 7.09 MHz, consistent with the
nominal 34 cycles, 24 for `addq.l` + 10 for a taken `bra.s`, plus ~1.4 cycles of chip-bus
alignment/DMA; non-cycle-exact mode gives 4,169 = 34.1 cycles) and 16,832/frame on the A1200 (about 17 clocks each at
14.18 MHz), i.e. the emulated CPUs run at the expected speeds.

Host speed: cycle-exact runs at ~1-1.6x real time on the reference host while it was heavily loaded
(load average > 100 during the test); non-exact (`puae_cpu_compatibility=normal`)
~2.7x under the same load. Expect several times faster on an idle machine. Emulated
results do not depend on host speed.

## 5. Blitter benchmark (stretch goal)

### Method

- Payload `src/test/bobbench.s` (load address $2000), driver `tools/amiga/bobbench.py`
  (builds `build/amiga/bobbench.adf`, boots it on each model for 20 emulated seconds, decodes
  the result table the payload leaves at $000200 in chip RAM, writes
  `build/amiga/bench/bobbench.json` and screenshots `build/amiga/bench/<model>.png`).
- Emulation: PUAE `cpu_compatibility=exact` (WinUAE `cpu_cycle_exact`,
  `cpu_memory_cycle_exact`, `blitter_cycle_exact`), immediate blits off, PAL.
- Object = 16x16 masked BOB at an arbitrary x (all 16 shift values occur), P interleaved
  bitplanes, 64 different positions on a displayed 320x256 lores screen:
  1. restore: A->D copy (minterm $F0) of the 32x16xP area from a pristine background buffer;
  2. draw: cookie-cut A=mask, B=data, C=D=screen (minterm $CA), 2-word width with the
     ALWM=0 trick, height 16xP (one blit for all planes thanks to interleaving).
  The CPU polls BBUSY before each blit and then writes the registers (the per-blit CPU
  setup time is included; nothing else runs). Bitplane DMA is on with P planes
  (copper on, sprites/audio/disk off). Code and all buffers are in chip RAM.
- Each configuration: 2 settle frames, then complete objects are counted over 50 frames
  (VBL to VBL, level-3 interrupt), so 100% of the frame time goes to BOBs.
  Two full runs gave identical counts (deterministic emulation).
- "Bound" = blitter-only upper limit: (PAL colour clocks per frame 313 x 227 = 71,051 - bitplane fetch
  slots - 4 refresh slots/line) / blitter cycles per object (OCS timings: ABCD 4 cycles/word,
  AD 2 cycles/word; restore+draw of a 2-word x 16 x P blit = 192xP cycles).

### Results (measured, emulated, 2026-11-20)

16x16 objects per 50 Hz frame (strictly: blits started before the end VBL; < 0.02/frame from completed):

| Machine | Planes | FMODE | Blitter nasty | restore+draw | draw only | restore only | bound (r+d) |
|---|---|---|---|---|---|---|---|
| A500 OCS 68000 | 4 | - | off | **43.2** | 64.3 | 121.6 | 64.2 |
| A500 OCS 68000 | 4 | - | on | **52.5** | | | 64.2 |
| A500 OCS 68000 | 5 | - | off | **31.2** | 47.3 | 91.5 | 46.0 |
| A500 OCS 68000 | 5 | - | on | **39.0** | | | 46.0 |
| A1200 AGA 68EC020 | 4 | 0 | off | 45.1 | 68.5 | 134.0 | 64.2 |
| A1200 AGA 68EC020 | 4 | 0 | on | 59.6 | | | 64.2 |
| A1200 AGA 68EC020 | 5 | 0 | off | 33.3 | 49.9 | 98.0 | 46.0 |
| A1200 AGA 68EC020 | 5 | 0 | on | 43.4 | | | 46.0 |
| A1200 AGA 68EC020 | 8 | 0 | off | 14.5 | | | 18.8 |
| A1200 AGA 68EC020 | 8 | 3 | off | **28.6** | 43.1 | 85.2 | 38.8 |
| A1200 AGA 68EC020 | 8 | 3 | on | **35.8** | | | 38.8 |

Equivalent cost per object (restore+draw, 313-line frame): A500 4 planes 7.3 raster lines
(nasty off) / 6.0 (on); A500 5 planes 10.0 / 8.0; A1200 8 planes FMODE 3 10.9 / 8.7.
Fraction of the blitter-only bound reached: A500 67-68% (nasty off) / 82-85% (on);
A1200 70-77% (off) / 92-94% (on).

Reading the numbers:
- On the A500 the blitter reaches 67% (nasty off) to 85% (nasty on) of its theoretical
  throughput. Only the ~15% that nasty-on runs also lose is CPU setup time with the blitter
  idle. The extra loss with nasty off comes mainly from the CPU's polling bus accesses taking
  slots while the blitter runs: a single-blit verification test measured ABCD at 5.07 colour
  clocks per word with nasty off and the CPU polling BBUSY, against 4.08 with nasty on (24%
  slower), on both A500 and A1200. The nasty-off figure is still a reasonable proxy for a CPU
  that runs game code in chip or slow RAM. Nasty on is better here only because the CPU has
  nothing else to do (it would stall game logic in chip RAM).
- Going from 4 to 5 planes costs ~28% of the BOB budget (25% more words per blit plus
  more display DMA).
- The AGA blitter is no faster than the OCS one. 8 planes double the words per blit, so
  an A1200 at 8 planes draws fewer BOBs than an A500 at 4 planes. FMODE=3 (64-bit bitplane
  fetch) matters: it doubles the 8-plane result versus FMODE=0. The faster 68020 shows only in
  the shorter setup gaps (A1200 at 4 planes: 45 vs 43 per frame).
- Cost scales with the blit size: words = (W/16 + 1) x H x P (the +1 is the shift word),
  so merged objects are cheaper per pixel than separate 16x16 tiles: a 32x16 object as one
  blit is 3 words per row instead of 2 x 2 (-25%); a 64x64 character as one blit is
  5 x 64 = 320 words per plane instead of 16 tiles x 32 = 512 (-37.5%). This ignores per-blit
  setup overhead (which favours merging even more) and the chip-RAM cost of storing
  pre-composed character frames plus masks instead of reusing the arcade's 16x16 tiles; that
  trade-off is part of the A500 graphics decision.

### Caveats

- Emulator, not hardware: PUAE = WinUAE 5.3.1 core. Its OCS DMA slot model and 68000
  cycle-exact mode are considered very accurate, but these numbers were not cross-checked on
  real hardware or with a second emulator (vAmiga could be used for the A500 figures).
  WinUAE's 68020 "cycle-exact" mode is an approximation of the 68EC020 bus timing; the
  A1200 numbers are blitter-bound, so this mostly affects the setup-gap part.
- Upper bound for a game: 100% of the frame, no game logic, no sprite sorting/clipping, no
  double-buffer bookkeeping, no music. A real frame budget will leave maybe 50-70% of it to
  BOBs.
- The FMODE=3 8-plane display (DDFSTRT $38, DDFSTOP $D0, modulo -8) was set up for DMA load
  only and was not visually validated.
- 16x16 tiles are the arcade's sprite unit; whether the port blits per tile or per merged
  object will change the costs (see the scaling rule above).

## 6. File list

| Path | Tracked | Purpose |
|---|---|---|
| `tools/setup.sh` | yes | download (sha256/commit pinned) + build of vasm, vlink, packers, PUAE core |
| `tools/amiga/adf.py` | yes | ADF/bootblock writer, multi-disk sets, manifest, `info` checker |
| `tools/amiga/emu.py` | yes | headless libretro front-end: run/screenshot/dump/swap, hello checker, selftest |
| `tools/amiga/bobbench.py` | yes | blitter benchmark driver |
| `src/boot/boot.s` | yes | bootblock (KS1.2-3.1) |
| `src/test/hello.s` | yes | boot test pattern payload |
| `src/test/bobbench.s` | yes | BOB throughput benchmark payload |
| `tools/bin/`, `tools/src-ext/` | no | built tools and downloaded sources |
| `build/amiga/` | no | assembled binaries, ADFs, manifests, screenshots, dumps, logs, Kickstart symlinks |
| `tools/local.cfg` | no | optional Kickstart paths (`KS12=`, `KS31=`) |

Nothing in these files is derived from the arcade ROMs.

## 7. Re-run

```sh
tools/setup.sh                                        # once
tools/.venv/bin/python tools/amiga/emu.py selftest    # boot test on a500, a500c, a1200
tools/.venv/bin/python tools/amiga/bobbench.py        # blitter benchmark (a500, a1200)
tools/.venv/bin/python tools/amiga/adf.py info build/amiga/hello.adf
```

## 8. Open points

- Disk swap (`--swap`) is verified at the libretro level (the core reports the new image
  index) but not yet by a payload that reads disk 2 after a disk change.
- Our own hardware trackloader (for data beyond the boot payload and for disks 2-3) is not
  written yet; the bootblock uses trackdisk.device only for the first load.
- Optional second emulator (vAmiga headless, OCS only) to cross-check A500 timings.
- Known harness defects (from the verification; code fixes for the main session):
  `check_hello` raises IndexError on an all-red (bootblock failure) frame instead of returning
  ok:false (selftest still exits non-zero), and it checks bar/band uniformity rather than the
  exact 16-line / 20-px sizes. The core log `last_<model>.log` is truncated at 4/8 KB boundaries
  because `_finish()` calls `os._exit()` without flushing the core's C stdio buffers.
  bobbench counts objects whose blits were *started* before the end VBL, not completed ones
  (error < 0.02 objects/frame, negligible).
- Slow RAM ($C00000) contents are not exposed by the core's memory API; tests must report
  through chip RAM.
