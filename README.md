# Mug Smashers AGA

An unofficial port of the arcade game *Mug Smashers* to the Amiga 1200 and other AGA Amigas: a side-scrolling
beat 'em up for one or two players, on three floppy disks or installed on a hard drive with WHDLoad.

```
TL;DR for those who don't feel confident setting up a toolchain to build this game: just head to [this webpage](https://kurtz988am.github.io/mugsmash-ami-builder/) and drop your MAME ROMs in it (they do not get uploaded) to build your Amiga game.
```

Version **0.9.3 (beta)**. This repository holds the port's source code and its build tools only. **It contains no
graphics, sound or code from the arcade game**, and no disk images are published. To get the game, you build the
disks yourself from your own copy of the arcade ROM set (see [Building](#building)).

This project is not affiliated with or endorsed by the owners of *Mug Smashers*. The game's name, its characters
and its content belong to their respective owners.

## What you need to play

- An Amiga with the AGA chipset (A1200 or A4000) and a 68020 or better CPU.
- At least **1 MB of fast RAM** besides the 2 MB of chip RAM. Without fast RAM the game says so and stops.
- From floppies: the three game disks (MUG1, MUG2, MUG3). The game boots from disk 1 in DF0 and asks for disks 2
  and 3 when a stage needs them; it finds a disk in any drive, so a second drive saves most of the swaps.
- On a hard drive: WHDLoad 17 or newer and **2 MB of fast RAM** (about 3 MB more, 5 MB in all, to use the PRELOAD
  tooltype, an estimate). The install floppy made by the build installs the game from the three disks; its ReadMe
  says how ([src/whd/README](src/whd/README)).
- One or two players, with joysticks or the keyboard (one-, two- and three-button schemes, keys can be redefined).

Faster CPUs (a 68030, 68040 or 68060 accelerator) make the game run closer to the arcade's speed; on a plain A1200
with 1 MB of fast RAM it runs slower than the arcade in busy scenes. Loading between stages takes about 15-30
seconds from floppy.

Known limit: the port's display holds 256 colours, room for 16 of the arcade's 16-colour palettes at once. In the
few scenes where the arcade shows more (at some bomb carriers and item drops), one figure or piece of scenery can
briefly appear in the wrong colours.

## Building

**In your browser:** https://kurtz988am.github.io/mugsmash-ami-builder/ builds the same disks from your ROM set
with nothing to install (rom-disk-builder; Chrome or Firefox; the first build about 15 minutes).

The build runs on macOS (tested: macOS 26 on Intel) or Linux (the code paths exist, not tested). It needs:

- Python 3 (tested with 3.14 and 3.15) with the packages in `tools/requirements.txt`, in a virtual environment at
  `tools/.venv`;
- a C/C++ compiler and make (for the assembler, the packers and a small sound renderer), git and curl;
- **your own copy of the arcade ROM set `mugsmash`**, as MAME uses it. The build checks every file against the
  checksums MAME lists and refuses anything else. MAME itself is not needed.

Steps, from the repository's root:

1. `tools/setup.sh` downloads and builds the Amiga tools into `tools/bin/` and `tools/src-ext/` (not tracked): the
   vasm assembler and vlink linker, the Shrinkler and ZX0 packers and the 68000 unpackers' sources, and the PUAE
   emulator core used by the tests (about a minute).
2. `python3 -m venv tools/.venv && tools/.venv/bin/pip install -r tools/requirements.txt`
3. Put the ROM set's files in `arc/mugsmash/` (unzipped; that folder is ignored by git: ROM files never go into
   the repository).
4. `tools/prepare.sh` checks the ROM set and makes from it the music and sound data the disks are built from (about
   two minutes).
5. `tools/build/release.sh OUT` builds into the new folder `OUT` the three game disks `MugSmashers_d1.adf` to
   `_d3.adf`, the WHDLoad install floppy `MugSmashers_inst.adf`, the same install as a plain LhA archive
   `MugSmashers_inst.lha` (for a hard drive or an emulator's folder) and their SHA-1s in `sha1.txt` (about six
   minutes the first time: the packers' results are cached in `build/` for the next builds).

Both scripts run their steps through `tools/build/driver.py`, each step a Python command with its own log
(`tools/.venv/bin/python tools/build/driver.py steps prepare` lists them).

The graphics need no preparation: the build reads them from the ROMs, with the list of the tiles each stage uses
(`tools/build/usage.txt`); the install's icon is the arcade's title screen, drawn from the ROMs too. That list and a few sound figures (`tools/sound/measured/`) were measured once from MAME
playthroughs and are kept as plain numbers: no ROM content. With the same ROM set your disks are identical to the
release's; `sha1.txt` should read:

```
b77c5f7ddf7fd4a366b12a3d03037be2a9888291  MugSmashers_d1.adf
c9cdbb1a067392f2be64620d164398e781bd6f7c  MugSmashers_d2.adf
d26d5dd5ecbd3b47560fa437baf8435937104ab3  MugSmashers_d3.adf
7da5678e5dc80deefbd719fbfd464c6e63c10d9a  MugSmashers_inst.adf
7171d14cde9e1a90971c4de3de6c508609113146  MugSmashers_inst.lha
```

Everything the build makes goes into `build/` or the folder you name; none of it is tracked by git. The disks you
build hold content from the arcade ROMs: they are for your own use, do not share them.

## How it works, in short

The port does not emulate the arcade machine. It runs the arcade game's own 68000 program, patched at build time,
on the Amiga's 68020, and replaces the arcade hardware around it: new code draws the sprites and the scrolling
backgrounds with the Amiga's blitter and AGA display, plays the music on Paula from instruments sampled at build
time, reads the joysticks and the keyboard, and loads each stage's graphics from floppy or hard drive. The patches
are applied to the ROM data during the build and checked against the ROM checksums, so the repository holds only
the patch descriptions and the new code.

## Repository layout

| Folder | What it holds |
| --- | --- |
| `src/` | The Amiga code in 68000 assembly: `boot/` the bootblock and loading picture, `hal/` the replacement hardware layer (display, sprites, backgrounds, sound, input, loading), `whd/` the WHDLoad slave and the install's converter, `test/` and `bench/` test programs. |
| `tools/` | The build and test tools, in Python: `build/` the build (`m2.py` the game program, `diskset.py` the disks, `mkwhd.sh` the install floppy, `driver.py` the release build's steps), `sound/` the music conversion, `analysis/` studies of the arcade game, `mame/` the MAME runs, `amiga/` disk images and the emulator harness, `verify/` the checks. |
| `docs/` | Design documents and working notes: see [docs/README.md](docs/README.md) for where to start. |
| `art/` | New artwork made for the port (the loading picture); see [art/README.md](art/README.md). |

## Credits

- The Amiga port: kurtz988am.
- *Mug Smashers*: the original arcade game (Electronic Devices Italy / 3D Games England, as MAME lists it).
- Shrinkler by Aske Simon Christensen: the packer, and its 68000 decompressor, used in the game.
- ZX0 by Einar Saukas, and its 68000 decompressor by Emmanuel Marty, used in the game.
- vasm and vlink by Volker Barthelmann and Frank Wille: the assembler and linker.
- MAME, its developers: the reference the port is checked against, and the build's source of how the game plays.
- ymfm by Aaron Giles (in `tools/ext/ymfm`): the YM2151 sound chip model used to sample the music's instruments.
- PUAE (libretro-uae): the Amiga emulator core the automated tests run on.
- WHDLoad by Bert Jahn: the hard-drive install runs under it (not included).

The third-party code included in this repository and in the built disks, with its licences, is listed in
[NOTICE](NOTICE).

## Licence

The port's own code and documents are free software: you can redistribute and change them under the terms of the
GNU General Public License as published by the Free Software Foundation, either version 3 of the License or (at
your option) any later version (SPDX: GPL-3.0-or-later). See [LICENSE](LICENSE). The licence covers this repository's code
only; it grants no rights to the arcade game or its content.
