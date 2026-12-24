# art/: pictures made for the Amiga port (not derived from the ROMs)

Everything else the game shows is built from the user's own ROMs at build time and never stored here. The files in
this folder are new artwork, made for the port (session 35, 2026-12-20).

## loading.png: the loading picture shown at boot

- 320 x 256 (PAL lowres), 64 colours from the AGA 24-bit palette, indexed PNG: what the build packs onto disk 1.
- Made from the source painting (below): a Lanczos shrink to 320 x 256, then 64 colours by median cut with 8 k-means passes, the
  palette trained with extra weight on the five main faces (the hero, his partner, the girl, the hooded soldier, the
  knife fighter), no dithering (build/m7/opt/m37/lay/fitvar.py, variant 3). About 54 KB packed with ZX0 (Shrinkler until session 36: deferred 289) (6 planes +
  palette).

## How the game shows it

- Packed as MUG.PIC on disk 1 (55,550 bytes) by tools/build/lpic.py; the bootblock's stage (src/boot/lpic.s) reads and shows it
  before the game's program loads, and the progress bar of that first load is drawn over the picture's foot (rows
  244-251). Every later load keeps the game's loading band.
- Under WHDLoad the picture stays until the fire button or a key is pressed, or for 10 seconds. On the minimum (2 MB of
  fast RAM) WHDLoad has no room to preload, and the picture goes black for a moment at each file read (accepted by
  the author: docs/m6-design.md 1.45, decision 130).

## The source painting (1200 x 896, not in the repository)

- Kept outside the repository (2.2 MB, above romguard's 1 MiB limit; the build does not read it): the author's copy and
  build/m7/opt/m37/lay/loading_src.png.
- Painted cover-art style, after the home-computer poster of an earlier game: the hero's flying kick in a San Francisco
  street at sunset, his partner, the gang, the girl tied to the boss's helicopter, the Golden Gate Bridge, the
  Transamerica Pyramid and a cable car.
- Made with Layer (model nano-banana-3) from the author's notes over four rounds of edits; the game's characters and
  places were given to it as references cut from the arcade's own frames (those references are not stored here).
