# The documents: where to start

These are the port's design documents and working notes, written as the work went. The port was built in
milestones (M1-M7), each with a design document (written before the work) and a report (written after it). Many
documents are long and full of measurements; the list below says which ones to read first.

## Start here

- [feasibility.md](feasibility.md): why the port is possible on each Amiga, the architecture chosen, and the plan
  that the later milestones followed.
- [arcade-hardware.md](arcade-hardware.md): the arcade board in one page (CPUs, memory map, video, sound, inputs),
  from MAME's driver (edevices/mugsmash.cpp) and the studies; the details are in
  [analysis/code-map.md](analysis/code-map.md) 4.2, [analysis/sound.md](analysis/sound.md) 2-3,
  [analysis/video-profile.md](analysis/video-profile.md) and [hal.md](hal.md) 5.
- [toolchain.md](toolchain.md): the build tools, the disk image writer and the automated emulator tests.
- [hal.md](hal.md): the "HAL", the hardware layer that replaces the arcade hardware under the arcade's own
  68000 program, and the build pipeline that patches that program.

## The milestones

| Milestone | Design | Report | What it adds |
| --- | --- | --- | --- |
| M1 | [bg-renderer.md](bg-renderer.md), [m1-reference.md](m1-reference.md) | [m1.md](m1.md) | The arcade program running on an A1200, background layer only, checked against MAME frame by frame. |
| M2 | [m2-design.md](m2-design.md), [m2-step1.md](m2-step1.md), [m2-reference.md](m2-reference.md) | [m2.md](m2.md) | Sprites and the foreground layer. Renderer details: [pf-renderer.md](pf-renderer.md), [spr-renderer.md](spr-renderer.md). |
| M3 | [m3-design.md](m3-design.md) | (in [STATUS.md](STATUS.md)) | The arcade's colours on the AGA palette. |
| M4 | [m4-design.md](m4-design.md) | [m4.md](m4.md) | Joysticks, keyboard, menus and options. |
| M5 | [m5-design.md](m5-design.md) | [m5.md](m5.md) | The music and sound effects on Paula. |
| M6 | [m6-design.md](m6-design.md) | (in m6-design.md) | The trackloader, the three-disk set, the loading screens and the WHDLoad install. Its numbered decisions list is the record of what was decided and why. |
| M7 | [m7-ceiling.md](m7-ceiling.md), [perf2.md](perf2.md), [perf3.md](perf3.md), [perf4.md](perf4.md) | (in [STATUS.md](STATUS.md)) | Speed: what limits a plain A1200, the fast-RAM profile, cheaper planning and scheduling. |

## Studies of the arcade game (docs/analysis)

[code-map.md](analysis/code-map.md) (the 68000 program), [cpu-budget.md](analysis/cpu-budget.md),
[video-profile.md](analysis/video-profile.md), [gfx-assets.md](analysis/gfx-assets.md),
[sound.md](analysis/sound.md), [fastram.md](analysis/fastram.md), and the coverage of the recorded play-throughs
used by the build: [full2-coverage.md](analysis/full2-coverage.md) (one player, stages 3-7),
[duo1-coverage.md](analysis/duo1-coverage.md) (two players).

## Testing on real machines

[bench.md](bench.md) (the benchmark disk), [hwtest.md](hwtest.md) (the hardware test disk),
[recording-2p.md](recording-2p.md) (recording a two-player game alone in MAME).

## Working notes

- [STATUS.md](STATUS.md): the session-by-session log of the work, newest at the end.
- [deferred.md](deferred.md): every work item by number, open ones first. The documents refer to items by these
  numbers ("deferred 230") and to decisions by the numbers in m6-design.md ("decision 139").

The working notes use the project's shorthand: "session N" is a work session, "hwN" a run on the real A1200,
"PUAE" the emulator core of the automated tests, "the product set" the three game disks as released,
"the stock A1200" one without an accelerator, and "TF1260" the 68060 accelerator board of the test machine.
