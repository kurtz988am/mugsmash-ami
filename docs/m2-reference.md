# Milestone 2: verification tools and the MAME reference (T4)

This file describes the tools that check the M2 renderer (m2-design.md section 11) and the
MAME reference they compare with:
- `tools/amiga/m2check.py`: the picture checker (successor of `bgcheck.py`);
- `tools/build/m2run.py`: the harness (successor of `m1run.py`);
- `src/test/m2test.s` and `tools/amiga/m2test.py`: the standalone renderer test;
- `tools/scenarios/m2_attract_pics.json` and `m2_stage1_long.json`: the M2 scenarios.

**How to read the numbers.** Every Amiga figure is **emulated** (PUAE, the cycle-exact A1200 of
`tools/amiga/emu.py`); nothing here ran on real hardware. MAME figures come from MAME 0.289,
headless. This file holds no ROM content: only addresses, counts and measurements. All data the
tools write (dumps, captures, decoded tiles, test data) stays under `build/`.

**Terms.**
- **vbl V**: the game's vblank body V (m1-reference.md 1). **MAME dump V** is the state at the
  interrupt entry of vbl V, before body V runs; its `.png` is the frame MAME showed just before,
  the interval [V-1, V).
- **Tag**: `SN_TAG` of a snapshot = `ST_VBL` when it was taken (m2api.i). A tick-end snapshot of
  tick T has tag T + 1; a VERTB-fallback snapshot taken after body V has tag V + 1.
- **R(V)**: the MAME reference picture of m2-design section 11 (defined in section 2 below).
- **Vref**: the V whose R(V) a snapshot must equal (section 2.2).
- **Export slot**: `r_export`'s "cur" (on screen) and "prev" slots (m2api.i, design 8.4).
- **Debug palette**: colour register v shows the 12-bit colour $RGF with R = bank, G = pen,
  B = 15 (design 3.3). A screenshot pixel decodes to (bank, pen).
- **Frame stripe**: COLOR00 = VERTB count & $FFF in the top border (test builds); **tag stripe**:
  COLOR00 = tag of the shown render & $FFF, below it (the m2test painter only).
- **Record list**: the game's list of moving objects that a tick builds in work RAM and the next
  vblank body copies ("uploads") into sprite RAM entries 50 and up (spr-renderer.md 2). The
  **upload model** is that copy rule in Python (`m2check.apply_upload`); the **list log** is a
  per-frame record of the list in a MAME capture (section 2.3).
- **Write log**: MAME's per-vbl record of who wrote the video state (2.3). A **body write** is a
  write by the vblank body (the CPU's interrupt mask is 6 or more), a **tick write** one by the
  game's main loop. The **truth** of `rvcheck` is the video state as body V left it, taken from
  the write log (2.4).
- **View** (`--out`): a directory of symbolic links to a run's inputs, where an analysis command
  writes its outputs instead of the run directory.

---------------------------------------------------------------------------------------------------

## 1. Summary of results

Step 2 ran T4 three times. The first run (2026-11-21, about 01:00-03:20) built the tools against
the T0 stubs; T6 then used them for the integration ([m2.md](m2.md)). The second run ("resume",
about 08:45-09:30, after T6) re-checked every acceptance criterion against the integrated tree
and closed the gaps T6 had to work around with scratch scripts. The third run ("fix run", about
09:55-10:40) fixed the verifier's blocking finding: `rvcheck`, the test of the R(V) mapping on
MAME data alone, could not fail (below and 2.4). All Amiga figures are emulated. Scratch and data:
`build/m2/t4/resume/` and `build/m2/t4/rvfix/`.

**T4's acceptance (design 12)**

| Check | First run | Resume run |
|---|---|---|
| `m2check` self-test, faults planted on the expected side (`m2check.py selftest`): a wrong pen, bank, scroll, piece order or tag | 55 of 55 caught on 12 painter frames | 55 of 55 again; and on real-renderer game frames (T6's exact runs, now readable as `.bin.gz`): **98 of 98** (30 frames of m2_attract_pics) and **88 of 88** (22 frames of m2_stage1_long): pen 26 + 22, bank 26 + 22, scroll 24 + 22, order 7 + 19, tag 15 + 3 (without a tag stripe a wrong tag shows only where R(Vref - 1) differs from the picture; elsewhere it is skipped, not counted) |
| Faults planted in the emulated picture itself (`m2test.py run --painter --plant`): a pen bit, a bank bit, header x + 1, two pieces swapped, the previous snapshot drawn | 17 of 17 faulty frames equal the predicted faulty picture and are reported; 2,144 others exact | the same, the ADF byte-identical |
| Targeted planner cases (`m2test.py planner`; order-change and word-column rules, 4.5) | reference plan exact in 24 of 24 renders; each rule removed breaks 2, 4 and 4 renders | the same |
| R(V) on MAME data alone (`m2check.py rvcheck`): H(V) = MAME's snapshot for the sprite and BG timing; R(V) = it outside change frames, FG differences only in FG scroll frames | passes on both references (279 and 223 pairs) | the same numbers; **but the check had no power** (verifier: four wrong mappings passed). Replaced in the fix run, below |

**Section 11 tools on the integrated tree**

| Check | Result (resume run) |
|---|---|
| `m2run.py run`, `lockstep`, `speed`, `irqpts` against `m1run.py` | same ADF (all stubs, M1 HAL): `ticks.csv`, the frame log's M1 columns, `run.json` and three chip dumps byte-identical; `lockstep.json` identical; `irqpts.csv` of m2_attract_pics identical to `build/m2/irqpts/` |
| Lockstep, all T0 stubs on the M1 HAL (`--hal git:1916923 --shim auto`) | m1_stage1 **29 of 29**, m2_attract_pics **269 of 269**, m2_stage1_long **206 of 206** dumps equal |
| `m2run.py m2check` on T6's exact runs (real renderer), dump pairs | 15 / 30 / 24 / 265 / 201 checked frames pen-exact, MAME-exact where dump pairs exist (15 / 30 / 24 / 241 / 91): T6's figures, reproduced |
| The same with T6's dump pairs **and the new capture streams** (`--ref ... --capture ...`) | **265 of 265** and **201 of 201** MAME-exact, every frame compared, run verdict pass. T6 needed a merge script for this (`capcheck.py`) |
| The new capture streams alone (`--capture`, list rule `records`) | **265 of 265** and **201 of 201** MAME-exact. The old captures without a list log: 140 and 185 (the 141 false mismatches T6 merged away) |
| New list rule `records` (body V's upload from dump V's record list, section 2.3) | the upload model equals MAME's next dump in **439 of 440** dump pairs (7 references) where the game uploads and then builds a new list; the one exception is stage vbl 13256, the frame where tick V removes every piece after the upload, and there the rule gives the game's picture: slot against R(Vref) **114 of 114** on the verifier's dumps (113 of 114 with `flag`). On T6's runs `records` and `flag` give identical results |
| Chain check (`m2check.py chain --slot cur`) on T6's dumps | the shown render's chain re-run with blittest.py's Blitter model changes nothing in **145 of 145** dumps where the check applies (section 4) |
| `plan` against T6's `plancmp.py` (m1_stage1, 655 renders) | identical counts and statistics in every field |
| `rate` window counters and S against T6's `st2.py` / `tsum.py` | S median 1.053 (m1_stage1) and 1.075 (m2_stage1_long), as T6; overrun counters equal (m1_demo 31, m2_attract_pics 20 Amiga-only overruns); commits and ticks within 1-2 at the window ends (frame-end samples against halting dumps) |
| Standalone test, T0 stubs / painter / `--nest 0` | 568 frames, no snapshot error / 2,161 of 2,161 exact, R(V) 108 of 108 / 2,151 of 2,159 (the known `--nest 0` interaction, section 5): all as in the first run |
| ROM guard | `tools/romguard.py` OK on every T4 file and `--all` (172 files) |

**Fix run: the R(V) check** (section 2.4; MAME data only)

| Check | Result |
|---|---|
| New: MAME's **write log** (`m2run.py ref --capture`: which writes each vblank body and each tick made, the scroll registers after each body, the list range as each body left it), for all five references | 31,938 vbls: bodies never write VRAM or a fixed sprite entry, every body writes the four scroll registers once; the ticks' scroll writes are exactly the scene changes of 2.3 |
| `rvcheck` now takes its truth from the log and its frame classes from MAME data and the log only (16 gates, 2.4) | default rules: **pass** on all five references' dump pairs (279, 223, 84, 169, 151 pairs) |
| The same check with the design's rules as written | **fails** on all five (as it must: 2.3); `flag-v` fails on two |
| Planted mapping faults (`rvcheck --plant all`, 13 kinds, among them the verifier's four) | **every fault that changes R(V) is caught**: 13 of 13 on four references, 9 of 9 on m1_attract (no upload there) |
| Every frame of the five capture streams (`rvcheck --capture`, 31,928 frames) | `records` + `log` pass on all five. Found: `flag` is wrong in 22 frames (13 distinct vbls), the latch scroll rule's FG in 2 (0 pixels) |
| T6's five runs with the capture streams alone (`records`, `log`) | **535 of 535** frames MAME-exact; with the default rules, dump pairs and captures as before: 535 of 535 |
| Non-blocking items of the verifier | MAME check (b) now in the design's banks (palette & 15); `selftest` takes several `--ref` and `--capture` (m2_stage1_long: 101 of 101, the tag fault now on 16 of 22 frames); the chain check reports trivial chains (82 of the 145; 63 real chains, all idempotent); m2test defaults to `build/m2/ref` and refuses to run with missing inputs (ADFs unchanged); recipes with `--boot head` and `--out` |

The first run's own figures (R(V) rules, slot pictures on T4's dumps, screenshot timing) are in
sections 2-5; they still hold. Section 9 lists the open points.

---------------------------------------------------------------------------------------------------

## 2. The MAME reference R(V)

### 2.1 Definition (design 2.3 and 11)

R(V) is `ref_render` (tools/assets/ref_render.py's model of MAME) of:
- VRAM of both layers from MAME dump V;
- sprite RAM from dump V, with entries 50-349 from dump V + 1 (the record list the body
  uploads), refined in 2.3: only if the list-ready flag is set in dumps V and V + 1;
- the scroll from dump V + 1's register shadow: BG = (reg2 + 7, reg3 + 4), FG = (reg0 + 3,
  reg1 + 4), all & 511. FG has no lag (decision 13.1-B). Refined in 2.3 for the frames where the
  tick, not the body, wrote the registers: BG from MAME's latch, FG from dump V's shadow.

In short, R(V) shows what the game had set up when body V ended: VRAM and the directly written
entries of tick V - 1, the list body V uploaded, the scroll body V wrote. The dumps are taken at
interrupt entries, after the next tick, so the refinements of 2.3 undo what tick V wrote after
body V.

It is compared in (bank, pen) of the winning layer, with bank = `pal2bank[layer][palette]` of the
export (the identity in M2; from M3 S1 the slot's own table, (a) and (b) below). Dumps V and V + 1 must both exist, or a capture stream that holds
every frame (tools/mame/lua/video_capture.lua; capture frame f is the state at the interrupt
entry of vbl f, as m2_workload.py found).

### 2.2 Which V a snapshot shows (Vref)

- A **tick-end snapshot** of tick T (tag T + 1) takes VRAM and fixed entries written by tick T
  (dump T + 1), the records the next body uploads (dump T + 2) and the scroll the next body
  latches (dump T + 2): it is R(T + 1), so **Vref = tag**.
- A **VERTB-fallback snapshot** after body V (tag V + 1) takes VRAM and fixed entries of tick
  V - 1 (dump V), the list body V uploaded (dump V + 1) and the registers body V wrote (dump
  V + 1's shadow): it is R(V), so **Vref = tag - 1**. It shows the same content as the tick-end
  snapshot of tick V - 1, one frame later (design 2.3).
- `m2check.py` computes Vref from the slot's `ES_SRC`. Measured on the game (section 1): the
  VRAM shadows of the stub r_main's VERTB snapshots equal R(tag - 1) in every dump, and R(tag)
  only where the two agree; the scroll equals R(tag - 1) in every dump with the scroll rule of
  2.3 (with the design's formula, every dump except the scene changes of 2.3). Example:
  at dump 2100 of m1_stage1 the displayed tag is 2099 with BG X 90, which is dump 2099's
  register shadow (BG X 92 would be R(2099)).

### 2.3 Refinements found on the game

Both have one cause. A dump is taken at an interrupt entry, after the tick that follows body V,
and that tick sometimes writes what the design assumed only the body writes. `MameRef` and
`CaptureRef` apply both refinements by default; `--list-rule design --scroll-rule design` gives
the rules as section 11 wrote them.

**The list-ready rule** (`--list-rule flag`, the default until T6; since T6 the default is `records`, below). Entries 50-349 come from dump V + 1
only if the list-ready flag (work RAM $1C019E bit 0, A5 + $19E) is set in dump V and in dump
V + 1; otherwise they come from dump V.
- Flag clear in dump V: body V uploads nothing. The game writes that range directly in the tick
  (attract pictures and wipes, some stage frames), so it follows the fixed-entry timing: dump V.
- Flag set in dump V but clear in dump V + 1: body V uploaded the list, then tick V went back to
  direct writes, so dump V + 1's range is tick V's work, which belongs to R(V + 1). In the
  references' dump pairs this happens 4 times in m2_attract_pics (vbl 2035, 5143, 5488 and 5510,
  each just after a scene change) and never in m2_stage1_long. The verifier's other dump points
  found 8 in m2_attract_pics (also 25, 423, 678 and 1080) and 6 in m2_stage1_long (4, 6, 121,
  123, 277 and 13257). Each time the record list of dump V is empty (the end pointer at A5 + $168
  equals A5 + $C7A), and the game's slot equals dump V's range (14 of 14).
- Not covered by the flag rule (verifier, re-verification): at stage vbl 13256, the start of the
  1P bonus scene, the flag is set in dumps V and V + 1, body V uploads 25 pieces into entries
  50-349, and tick V then removes every piece, so neither dump's sprite RAM holds them (dump
  V + 1 has no visible piece in any entry). The game's slot has 91 pieces (dump V's 66 fixed
  entries plus those 25), R(V) by the flag rule has 66, and a pen-exact renderer differs from it
  by 3,180 pixels. MAME never shows the 25 pieces. The scenario's own dump list does not reach
  this frame. The `records` rule below covers it.
- Measured on the game (VERTB snapshots of the stub r_main): the piece lists equal R(Vref) in
  451 of 451 dumps. With the flag of dump V alone (T4's first rule, `--list-rule flag-v`): 449 of
  451; vbl 2035 and 5488 fail by 36,480 pixels each. With the design's rule (always V + 1): 322
  of 451.
- A capture stream has work RAM only every `VIDEO_RAM_EVERY` frames; where the flag of V is
  unknown, `CaptureRef` falls back to the design rule (`list_case` "flag-unknown"). Since the
  resume run, `m2run.py ref --capture` also writes a **list log** (`capture/lists.bin.gz`: per
  frame the end pointer, the flag byte, the high-water pointer and the records, read at the same
  point as the capture frame), so every rule works in every frame. Checked: the list content
  (flag, records, high water) equals the dumps' work RAM at all 297 + 248 dump points; the raw
  end pointer differs only at vbl 0 (0 in the log, $1C0C7A in the dump, both lists empty:
  capture frames 0 and 1 are not at interrupt entries, see the write log below).
- For T3: a tick-end snapshot whose list flag is clear keeps "the previous list" (design 2.3);
  MAME shows the tick's direct writes in that range. Whether the tick-end path should read the
  sprite buffer's list range in that case is for T3 to decide; the checker will tell.

**The records rule** (`--list-rule records`; resume run). Body V's upload, applied to dump V's
sprite RAM from dump V's work RAM, is exactly the sprite RAM that body V leaves, which is what
both snapshot kinds read (a VERTB snapshot reads it after body V; a tick-end snapshot of tick
V - 1 computes it from the same record list). The upload is T3's confirmed rule
(spr-renderer.md 2): with the flag (A5 + $19E bit 0) set, record k (5 bytes from A5 + $C7A up to
the end pointer at A5 + $168) goes to entry 50 + k, and the tile words of the entries after the
new end up to the previous upload's high-water entry (the pointer at A5 + $C76) are cleared;
with the flag clear, dump V's sprite RAM as it is. So this rule needs no dump V + 1 for the
sprites, only for the scroll.
- Checked on MAME data alone (`rvcheck`, `upload_model`): where the flag is set in dumps V and
  V + 1 (tick V built a new list and wrote no entries), the upload equals dump V + 1's entries
  50-349 in 439 of 440 dump pairs over seven references (both M2 references, the three dense M1
  references, the verifier's two). The exception is stage vbl 13256 above, where tick V removed
  the pieces after the upload. Where the flag is clear in V + 1 (tick V wrote entries directly)
  they agree in 14 of 23, as expected: those are change frames.
- On the game: on the verifier's run with VERTB snapshots (T4's shadow fixtures, 114 dumps with
  pairs), the slot's picture equals R(Vref) in 114 of 114 with `records` (113 of 114 with `flag`,
  the exception being 13256) and the piece lists in 114 of 114. On T6's five exact runs
  (real renderer, mostly tick-end snapshots) `records` and `flag` give the same result in every
  frame, with dump pairs and with capture streams.
- `flag` stayed the default during step 2 because design section 11 stated it; **T6 made
  `records` the default** (section 9, on the fix run's evidence). Where a reference has
  no work RAM for V (old capture streams between their work-RAM frames), `records` falls back to
  the `flag` rule.
- Fix run, every frame of the five capture streams against the write log's truth (`rvcheck
  --capture`, 2.4): `records` is right in all 31,928 frames. `flag` is wrong in 22 frames, all
  of the kind "flag set in dump V, clear in dump V + 1" where the tick did *not* write the range
  (body V uploaded 25-57 records, then tick V cleared the flag without writing entries): attract
  vbl 2234, 2316, 2861, 3628, 3849, 4077, 4436, 4599 and 5069 (the same 9 in m1_demo, which
  plays the same attract sequence), and stage vbl 13049, 13118 and 13936, plus 13256 above. In
  the 3 stage frames MAME's own picture shows the uploaded pieces and R(V) by `flag` lacks them
  (1,490-3,134 pixels); the other 19 (13256 and the 18 attract frames) are change frames. None
  of these vbls is a Vref of T6's checked frames, which is why `flag` and `records` agreed
  there.

**The scroll rule** (`--scroll-rule latch`, the default). At a scene change the tick zeroes the
four scroll registers after body V, and body V + 1 writes them again. Dump V + 1's register
shadow then holds the tick's zeros, while the Amiga's VERTB snapshot, taken after body V, sees
body V's values. MAME's latch keeps body V's BG: MAME latches the BG scroll when reg0 and reg1
are written, from reg2 and reg3 at that moment, and the latched values show that the tick
writes reg0 and reg1 before reg2 and reg3.
- So R(V)'s BG is MAME's latched BG of dump V + 1 (`bg_scrollx` and `bg_scrolly` in its
  regs.json). In every other frame this equals the design's formula on V + 1's shadow (the
  resume run's rvcheck: 275 of 279 and 222 of 223 pairs; since the fix run the gate `mame_bg`
  checks the formula on body V's registers against the latch in every frame, 2.4).
- Where the latch and the formula differ (the tick wrote the registers: in the references' dump
  pairs attract vbl 1, 2034, 5142 and 5487, stage vbl 1), FG comes from dump V's shadow: the
  registers as they were before body V. On these static scene-change screens body V wrote the
  same values. MAME keeps no copy of body V's FG, so this part rests on the game's export: the
  slot's FG equals it in all 5. In the two references the pictures do not depend on it (0 pixels
  change between the two FG positions).
- The capture streams show more such frames: attract 24, 421, 676 and 1078, stage 4, 120, 121
  and 13256 (verifier, re-verification). With dumps there, the slot's scroll equals the rule's in
  10 of 11. At attract 421 and 676 the FG position matters (15,646 and 18,217 pixels) and the
  rule agrees with the game. At stage 121 the tick wrote the registers in two vbls in a row, so
  dump V's shadow holds the zeros of tick V - 1: the slot's FG is (0, 504), the rule's (3, 4).
  The FG layer is empty there, so the pictures are equal.
- Measured on the game: the slot's scroll equals R(Vref) in 451 of 451 dumps. With the design's
  formula the slot's picture differs from R(V) at attract vbl 2034, 5142 and 5487 by 23,767,
  25,687 and 20,810 pixels: that R(V) combines dump V's VRAM with the tick's zeroed registers, a
  picture MAME never shows. With the rule, R(V) there equals MAME's own frame [V - 1, V), as the
  slot does. The screen is blank only at vbl 1.
- Fix run, against the write log's truth on every frame of the captures: the latch rule is
  right everywhere except where ticks V - 1 and V both wrote the registers: stage vbl 121 and
  m1_stage1 vbl 124 (FG (3, 4) instead of body V's (0, 504); 0 pixels, the FG layer shows
  nothing there). Dumps cannot give body V's FG in such a frame; the write log can. T6's sixth
  capture, duo1_stage1, adds one more such frame: vbl 3693, at P1's start (0 pixels; the final
  verification's rvcheck with the default rules on every capture frame). So a reference whose
  dump pairs include vbl 121, 124 or 3693 makes the default `rvcheck` fail its `scroll` gate
  there; with `--scroll-rule log` it passes.

**The scroll rule `log`** (`--scroll-rule log`, fix run; optional). BG and FG are the design's
formula on the registers after body V's last write, from the reference's write log
(`REF/capture/writes.txt.gz`, or the log next to a capture stream). It is exact in every frame
of the five captures, including 121 and 124. Where the log has no entry for V it falls back to
`latch`; without a log it is an error. On T6's five runs, the capture streams alone with
`records` and `log` give **535 of 535** frames MAME-exact (15 / 30 / 24 / 265 / 201), the same as
the default rules with dump pairs and captures.

**The write log** (fix run; `m2run.py ref --capture` writes it, `rvcheck` reads it). For the
verifier's blocking point (2.4) rvcheck needs to know what body V set up without using the R(V)
rules. MAME can tell: a Lua script (`WRITE_LOG_LUA` in m2run.py, chained into the capture pass)
counts interrupt entries as m1_scenario.lua does (reads of the level-6 autovector $000078), so
the interval of vbl V, [IRQ entry V, IRQ entry V + 1), holds body V and then the tick code that
runs until the next entry. A write is a *body write* when the CPU's interrupt mask (SR bits
8-10) is 6 or more, else a *tick write*. Measured: bodies run at mask 6, the game's main loop at
mask 4. Per interval, `capture/writes.txt.gz` has one line: the scroll-register shadow at the
interrupt entry and after the body's last write, the body and tick write counts of VRAM layer
0, layer 1, the fixed sprite entries, entries 50-349, the scroll registers and palette RAM, the
number of body writes after a tick write, and whether the list range was saved.
`capture/listend.bin.gz` holds entries 50-349 as the body left them, saved at the first tick
write into them in the interval.
- Over the five captures (31,938 vbls): 0 body writes to VRAM or to a fixed entry, 0 body writes
  after a tick write, every body writes the four scroll registers once. Ticks wrote the scroll
  registers at attract vbl 1, 24, 421, 676, 1078, 2034, 5142 and 5487 (m1_demo: the same and
  5883), stage 1, 4, 120, 121 and 13256, m1_stage1 1, 4, 123 and 124, m1_attract 1 and 4: the
  scene changes of the scroll rule above, found here without the rule. Ticks wrote into entries
  50-349 in 4 / 213 / 240 / 210 / 258 vbls; bodies uploaded in 0 / 3,043 / 3,845 / 3,043 /
  13,317; both in one vbl at attract 5120 and 5142 and stage 13256.
- Capture frames 0 and 1 are not at interrupt entries (the first IRQ comes before the first
  frame end; capture frame 1 holds body 0's half-written registers), so `rvcheck --capture`
  starts at vbl 2; its `aligned` gate found exactly these two.

### 2.4 R(V) checked on MAME data alone (`m2check.py rvcheck`)

**Why it changed (fix run).** The first two runs' `rvcheck` compared R(V) with MAME's picture,
but it took its frame classes from R(V) itself: an "FG scroll frame" was a frame where R(V)'s FG
differed from MAME's, and a list range that R(V) took from dump V counted as a "change". So it
could not fail on what it claimed to check. The verifier planted four wrong mappings (FG formula
reg0 + 4, R(V) keeping MAME's FG lag, BG formula reg2 + 8, entries 50-349 always from dump V) and
each one still passed. Since the fix run, `rvcheck` takes the truth about body V from MAME's write
log (2.3), not from the rules it checks, and it classifies frames from MAME data and the log only.

**The truth** is the video state as body V left it:
- VRAM and the fixed entries of dump V (the log shows that no body writes either);
- entries 50-349 as the log saved them at the first tick write after body V, else dump V + 1's;
- the scroll registers after body V's last write, through the design's formula (BG = reg2 + 7,
  reg3 + 4; FG = reg0 + 3, reg1 + 4; all & 511). The formula is written out again in `rvcheck`
  (`rv_scroll`), so the check shares no code with `_state`, the mapping under test.

**S** is MAME's own picture of [V, V + 1): dump V + 1's PNG, and in colour-RAM index
`ref_render`'s picture of state V + 1 with MAME's latched scroll. The index form is the only one a
capture stream has; gate `model` checks it against the PNG wherever there is one. "MAME's latched
scroll" is what the Lua scripts record from the register writes the way MAME's `reg_w` applies
them (m1_scenario.lua, video_capture.lua); gates `model` and `H` tie it to MAME's own pictures.

**Gates.** Every row must pass every gate that applies to it. `pass` needs all of them, and the
command exits 1 otherwise.

| Gate | Requirement |
|---|---|
| `write_log`, `aligned`, `order`, `body_writes`, `listend` | the log exists; its register shadow at interrupt entries V and V + 1 equals the states' (so the log belongs to these dumps); no body write after a tick write; no body write to VRAM or a fixed entry; the saved list range exists wherever a tick wrote into it |
| `vram`, `sprites`, `scroll` | R(V)'s inputs equal the truth: the VRAM bytes; the low bytes of words 0-4 of all 1,024 sprite entries; the four scroll values |
| `mame_bg` | MAME's BG of [V, V + 1) is the formula on body V's registers (every row) |
| `mame_fg_lag` | MAME's FG of [V, V + 1) is the formula on the registers *before* body V, in rows where the tick wrote no scroll register: MAME's one-frame FG lag, which R(V) does not have (decision 13.1-B) |
| `mame_fg_next` | MAME's FG of [V + 1, V + 2) is body V's, in rows with state V + 2 and no tick scroll write in V and V + 1: R(V)'s FG shows up in MAME one frame later |
| `upload` | the upload model (`apply_upload` of dump V's record list) equals the truth's entries 50-349, in every row with dump V's work RAM, for every list rule |
| `model`, `H` | `ref_render` of state V + 1 equals the PNG; H(V) (VRAM and sprites of V + 1, R(V)'s BG, MAME's FG) equals S: the sprite and BG timing |
| `R`, `R_lag` | outside change frames R(V) equals S; in FG frames (without change) R(V) with MAME's FG equals S. A *change frame* is one where tick V changed what R(V) shows of body V: VRAM or the fixed entries differ between dumps V and V + 1, or entries 50-349 differ between the truth and dump V + 1. An *FG frame* is one where MAME's FG of [V, V + 1) is not body V's: body V moved the FG (its registers 0-1 against the registers before it), or the tick wrote the scroll registers. So "the FG difference only in scroll frames" is now a test, not a definition |

`--plant all` runs the check once with no fault, which must pass, and once with each of 13
planted mapping faults (`RV_PLANTS`), each of which must fail if it changes R(V) in any row:

| Fault | What is planted |
|---|---|
| `fg_formula`, `bg_formula` | the verifier's controls: FG reg0 + 4, BG reg2 + 8 (in `_state`'s inputs, before the scroll rule) |
| `fg_lag` | R(V) keeps MAME's FG lag |
| `bg_after_rule` | BG X + 1 after the scroll rule |
| `scroll_from_v`, `scroll_from_next` | the formula on dump V's shadow (one frame late); on dump V + 1's everywhere (the design's scroll rule) |
| `list_from_v`, `list_from_next` | entries 50-349 always from dump V (the verifier's control); always from dump V + 1 (the design's list rule) |
| `fixed_from_next`, `vram_from_next` | entries 0-49 and 350-1023 from dump V + 1; VRAM from dump V + 1 |
| `piece_order`, `piece_tile` | two different entries of 50-349 swapped; entry 50's tile low byte XOR 1 |
| `upload_model` | the upload model writes record k to entry 51 + k |

A second pass counts only the picture gates (`R`, `R_lag`, `H`, `model`, with the log checks
they rest on). It shows what MAME's pictures alone can see.

**Results on the dump pairs** (`build/m2/t4/rvfix/rv/`; the references' dumps with the write
logs of `ref --capture-only`). Every number below is MAME data; nothing here is Amiga output.

| Reference (pairs) | `flag` + `latch` (default until T6) | `records` + `latch` | `records` + `log` | `flag-v` + `latch` | `design` + `design` |
|---|---|---|---|---|---|
| m2_attract_pics (279) | pass | pass | pass | fails: sprites at 2035, 5143, 5488 | fails: sprites in 105 rows, scroll at 1, 2034, 5142, 5487 |
| m2_stage1_long (223) | pass | pass | pass | pass | fails: sprites in 33 rows, scroll at 1 |
| m1_attract dense (84) | pass | pass | pass | pass | fails: scroll at 1 |
| m1_demo dense (169) | pass | pass | pass | fails: sprites at 3, 25 | fails: sprites in 8 rows, scroll at 1, 24 |
| m1_stage1 dense (151) | pass | pass | pass | pass | fails: sprites in 19 rows, scroll at 1 |

So the check now separates the rules: the design's rules as written are wrong wherever the tick
wrote what the design assumed only the body writes (2.3), and `rvcheck` says so. With the
defaults, per reference:

| Reference | H = S (index, PNG) | `model` | R(V)'s inputs = truth | `mame_bg` | `mame_fg_lag` | `mame_fg_next` | `upload` | change frames (VRAM / fixed / list) | FG frames (body moved FG; tick wrote) | R = S outside | R_lag = S in FG frames (R itself differs) | R differs in change frames |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| m2_attract_pics | 279, 279 | 279 | 279 | 279 | 275 of 275 | 256 of 256 | 279 of 279 | 149 (8 / 112 / 105) | 9 (5; 1, 2034, 5142, 5487) | 128 of 128 | 2 of 2 (0) | 147 of 149 |
| m2_stage1_long | 223, 223 | 223 | 223 | 223 | 222 of 222 | 199 of 199 | 223 of 223 | 61 (4 / 25 / 33) | 13 (12; 1) | 154 of 154 | 8 of 8 (6) | 61 of 61 |
| m1_attract dense | 84, 84 | 84 | 84 | 84 | 83 of 83 | 65 of 65 | 84 of 84 | 11 (1 / 11 / 0) | 3 (2; 1) | 71 of 71 | 2 of 2 (0) | 11 of 11 |
| m1_demo dense | 169, 169 | 169 | 169 | 169 | 167 of 167 | 122 of 122 | 169 of 169 | 20 (5 / 13 / 8) | 12 (10; 1, 24) | 140 of 140 | 9 of 9 (4) | 20 of 20 |
| m1_stage1 dense | 151, 151 | 151 | 151 | 151 | 150 of 150 | 110 of 110 | 151 of 151 | 35 (5 / 18 / 19) | 18 (17; 1) | 101 of 101 | 15 of 15 (13) | 33 of 35 |

**Planted faults** (`--plant all`, defaults; the same with `records`):

| Reference | faults that change R(V) | caught by the full check | caught by the picture gates alone |
|---|---|---|---|
| m2_attract_pics | 13 | **13** | 4 (`fg_formula`, `bg_after_rule`, `list_from_v`, `piece_tile`) |
| m2_stage1_long | 13 | **13** | 5 (the same and `scroll_from_v`) |
| m1_attract dense | 9 (no upload in its pairs: the 4 list faults change nothing) | **9** | 1 (`bg_after_rule`) |
| m1_demo dense | 13 | **13** | 4 |
| m1_stage1 dense | 13 | **13** | 5 |

On m2_stage1_long the first failing gate is `scroll` at vbl 0-1 for the six scroll faults,
`sprites` for `list_from_v` (vbl 1196), `list_from_next` (341), `fixed_from_next` (2),
`piece_order` (340) and `piece_tile` (0), `vram` for `vram_from_next` (236) and `upload` for
`upload_model` (1196). The picture gates alone catch fewer, and that is expected, not a gap:
MAME never shows R(V) in a change frame (its picture of [V, V + 1) already has tick V's
changes), and in an FG frame the check must replace R(V)'s FG by MAME's. What MAME's pictures
can show (H = S, R = S elsewhere) holds; what they cannot show, the write log supplies.

The same on capture windows, with `records` + `log` (the rules that pass on every capture frame;
m2_attract_pics vbl 2-2,100 and m2_stage1_long vbl 2-3,000): 13 of 13 faults caught on both, and
6 of 13 by the picture gates alone (with the `log` rule the BG faults move the BG itself, which
`H` sees; `fg_formula`, `scroll_from_v`, `list_from_v` and `piece_tile` are seen by `R` or `H`
too).

**Results on every frame of the capture streams** (`rvcheck --capture`, colour-RAM index only,
from vbl 2):

| Capture (frames) | H = S | `mame_bg`; `mame_fg_lag`; `mame_fg_next` | `upload` | change frames | FG frames | R = S outside | R_lag = S in FG frames (R itself differs) | `records` + `log` | `records` + `latch` | `flag` + `latch` (default until T6) |
|---|---|---|---|---|---|---|---|---|---|---|
| m2_attract_pics (5,599) | 5,599 | 5,599; 5,592 of 5,592; 5,584 of 5,584 | 5,599 | 358 | 195 | 5,064 of 5,064 | 177 of 177 (167) | pass | pass | fails: sprites at 2234, 2316, 2861, 3628, 3849, 4077, 4436, 4599, 5069 |
| m2_stage1_long (14,129) | 14,129 | 14,129; 14,125 of 14,125; 14,121 of 14,121 | 14,129 | 2,065 | 1,258 | 11,085 of 11,085 | 979 of 979 (977) | pass | fails: scroll at 121 | fails: sprites at 13049, 13118, 13256, 13936 (R at 13049, 13118, 13936); scroll at 121 |
| m1_attract (1,800) | 1,800 | 1,800; 1,799 of 1,799; 1,797 of 1,797 | 1,800 | 228 | 3 | 1,571 of 1,571 | 1 of 1 (0) | pass | pass | pass |
| m1_demo (6,000) | 6,000 | 6,000; 5,992 of 5,992; 5,983 of 5,983 | 6,000 | 374 | 249 | 5,398 of 5,398 | 228 of 228 (218) | pass | pass | fails: sprites at the 9 vbls of m2_attract_pics |
| m1_stage1 (4,400) | 4,400 | 4,400; 4,397 of 4,397; 4,394 of 4,394 | 4,400 | 594 | 413 | 3,478 of 3,478 | 328 of 328 (326) | pass | fails: scroll at 124 | fails: scroll at 124 |

Over the 31,928 frames: H = S in all; R(V) = S in all 26,596 frames without change and FG
difference; in all 1,713 FG frames without change R(V) with MAME's FG = S, and in 1,688 of them
R(V) itself differs from S, so the FG difference is real and is found only there; 3,619 change
frames. The columns are those of `records` + `log`; the gates other than `sprites`, `scroll` and
`R` give the same counts for every rule. What the other rules get wrong (2.3): `flag` the
list range in 22 frames (R(V) against the truth: 129-5,586 pixels; in 3 stage frames MAME's own
picture shows it), `latch` the FG in 2 frames (0 pixels).

The verifier's independent check (rv_indep.py, 1,203 pairs) agrees with all of this: MAME's FG
of dump V + 1 equals the formula on dump V's shadow outside the tick-written frames, the BG
formula equals MAME's latch outside them, and the upload model agrees in 439 of 440 pairs (the
exception, stage 13256, is a frame where the tick wrote the list range after the upload: with
the write log's truth the upload model now agrees in every row).

`ref_render` itself reproduces every MAME snapshot (render_check: 297 of 297 and 248 of 248).

---------------------------------------------------------------------------------------------------

## 3. Screenshots, stripes and which slot is on screen

**Geometry** (pftest.py, measured): emu.py frames are 360 x 287, one pixel per lores pixel and
one row per PAL line. Window pixel (0,0) (DIWSTRT $3481) is at frame pixel (20,26); frame column
c = DIW horizontal position $6D + c, frame row r = beam line r + 26. Outside the window the frame
must be black (BRDRBLNK), except the stripe rows.

**Debug palette decoding** (`decode_screen`): a pixel decodes only if blue is 255 and red and
green are nibble colours (n x 17; RGB565 output decodes to the nearest nibble, within 4). Value
= red nibble x 16 + green nibble = bank x 16 + pen. Checked on RGB888 and RGB565 synthetic
frames, and a blue of 254 is rejected.

**Stripes** (top border, frame rows 0-23 = beam lines 26-49):
- frame stripe: rows 2-12 (lines 28-38) uniform, COLOR00 = ST_FRAMES & $FFF, written by the VERTB
  handler as its first act (m2api.i `M2_STRIPE`; m2test.s does it too). Accepted only if it is
  within 3 of `ST_FRAMES` in the RAM, and never the pen-0 colour $00F;
- tag stripe: rows 16-22 (lines 42-48), COLOR00 = tag & $FFF, written by the display list (WAIT
  line 40). Only m2test's painter has it today (interface request, section 9).

**Which slot must be on screen** (`choose_slot`, rule `auto`): the tag stripe names it; else the
newest slot with a commit frame (`ES_FRAME`) not after the frame stripe; else "cur".
- At a harness halt (`m2.py --debug-halt`, `m2run.py run --dump-png`) the screenshot is the frame
  before the halt, and it shows the cur slot: measured 31 of 31 dumps on a probe build whose
  display list painted the tag (`build/m2/t4/probe/`), with cur's commit frame = `ST_FRAMES - 1`.
- Not at boot: the verifier rebuilt the probe for m1_stage1 with dumps from vbl 5. 42 of 43
  screenshots show cur; at vbl 6 the screen shows tag 6 while cur is 5 and prev 4 (a render in
  no slot), and at vbl 5 cur's commit frame equals `ST_FRAMES`. This is the stub r_main during
  the HAL's boot renders; without a tag stripe such a dump gives a mismatch with rule `cur`.
- So rule `cur` is right for halting dumps without stripes after boot; `best` (the better of cur
  and prev, M1's bgcheck rule) is still available for diagnosis but would hide a one-frame
  latency error.

**Displayed-tag lag.** For the frame just shown, `lag_tag = (ST_VBL - 1) - tag` and `lag_ref =
(ST_VBL - 1) - Vref`. Bodies and frames 1:1 with the stub r_main: lag_tag 0, lag_ref 1. In replay
builds the HAL delivers owed bodies in bursts, which gives lag_tag 2-27 (lag_ref 3-28) in 9 of
206 stage dumps;
the 2 boot dumps show -17 (the HAL's 17 calibration renders counted their own tags).

---------------------------------------------------------------------------------------------------

## 4. m2check.py

```sh
PY=tools/.venv/bin/python
$PY tools/amiga/m2check.py check SHOT.png CHIP.bin[.gz] [--ref REF | --capture C.vfr.gz] [--rule auto|cur|best]
      [--list-rule flag|records|flag-v|design] [--scroll-rule latch|design|log] [--pieces] [--diff OUT.png]
      [--mode pen|rgb] [--rgb-pal tag|v|next]
$PY tools/amiga/m2check.py rvcheck (--ref REF | --capture C.vfr.gz) [--writes W.txt.gz] [--list-rule R]
      [--scroll-rule R] [--from-vbl V] [--to-vbl V] [--plant all|KIND,...] [--out F.json]
$PY tools/amiga/m2check.py selftest --run DIR_WITH_PNG_AND_CHIP_PAIRS [--ref REF]... [--capture C.vfr.gz]...
      [--max-frames N] [--out F.json]
$PY tools/amiga/m2check.py chain CHIP.bin[.gz] (--slot cur | --start $175800) [--region LO-HI]...
```

**(a) Renderer self-check.** The chosen slot is rendered from its own data: BG from its BG VRAM
shadow at (bgx, bgy), FG from its FG shadow at (fgx, fgy) with pen 0 transparent (at the BG X when
`SNF_MODEMISS` is set, design 3.4), then its pieces in order (pen 0 transparent), each with its
bank from the slot's `pal2bank` (`slot_p2b`: export version 3, M3 S1, carries one table per
slot, `EX_PAL2BANK` = cur's, `EX_P2BPREV` = prev's; versions 1-2 have one table for both slots;
version 2 added `EX_ALLOC`, cur's allocator record `AR_*`, read by `read_alloc`). The window (320 x 240) and the border must match: status `exact` needs 0
mismatching pixels, 0 lit border pixels and no undecodable window pixel. Other statuses:
`no-shadow` (the slot has no VRAM shadow: stubs), `no-slot` (the screen shows a render that is in
no slot), `mismatch`. A diff PNG shows the screenshot with mismatches in magenta beside the
expected picture.

**(b) MAME check.** With `--ref` (dumps) or `--capture`, the screenshot is also compared with
R(Vref) of the shown slot (`mame_mismatch`), by the rules of 2.3 (`rv_list_case` and
`rv_scroll_case` in the result say which case applied). The banks of R(Vref) are the design's
(3.3 and 11): bank = palette & 15, the M2 identity, not the export's own `pal2bank` (fix run;
before, a wrong `pal2bank` that the renderer also followed would have passed both checks). The
result reports `pal2bank_identity`; `check_frame(..., mame_banks="export")` keeps the old
behaviour for a later milestone's table. The CLI option is `--mame-banks identity|export`
(default `identity`); from M3 S1 on `m2accept.py` and `m2plant.py` pass `export`: R(Vref) then
takes the shown slot's table (`slot_p2b`, as in (a)). On chip builds (`M3_ALLOC` = 0) every
table is a copy of `RV_P2BG` (the identity), so both settings agree there
(M3 S3: a chip build with `M3_DEBUGPAL` = 0 defaults to `M3_ALLOC` = 1, the allocator's tables).
On T6's five runs the results are unchanged. `MultiRef` chains several references
(`m2run.py m2check` builds one from all its `--ref` and `--capture` options): R(Vref) comes
from the first that has states Vref and Vref + 1, and `rv_source` names it. It needs only the slot's tag and
source, so it also runs for a slot without VRAM shadows. When the slot can be rendered,
`slot_mame_mismatch` is the slot's own picture against R(Vref): what a pen-exact renderer of
that slot would give. A frame with `mame_mismatch` > 0 and `slot_mame_mismatch` = 0 has a drawing
fault; with both > 0, the snapshot (the export's content) or the R(V) mapping is at fault.
`--pieces` also compares the slot's contents with R(Vref): the piece list against MAME's sprite
RAM normalised as the snapshot must (zero, off-window and blank pieces skipped, RAM order; it
also tests a y offset of 8 to diagnose the PC_Y convention, section 9), the VRAM shadows and the
scroll.

**(c) RGB mode** (M3 S2; `--mode rgb`, default `pen`), for real-colour screenshots
(`M3_DEBUGPAL` = 0 builds, S3 on). `rgb_compare` (pure numpy) compares the screenshot with
`_rgb_frame`: R(Vref)'s (palette, pen) through the palette RAM of state Vref + 1 (`pal_next`, S2: S3 below;
MAME draws frame V with state V + 1's palette: with state V's, a 39600 differed by 1259 px).
Both sides are RGB565. A pixel whose palette has no bank in the checked table counts as
`rgb_overflow` (cur: `EX_ALLOC` AR_OUT; prev: the fallback, build/perf/i4s3/m3s2i_note.md
Decisions); every other difference is `rgb_error` (must be 0); `rgb_compared` counts the
compared pixels. Without R(Vref) or state Vref + 1's palette RAM the frame is `no-ref` (a
failure in `run_verdict`). `m2check.py check --mode rgb` exits 1 on any error; `m2run.py
m2check --mode rgb` adds an `rgb` summary to `m2check.json` (pixels and frames compared, in
error and in overflow; the error and no-ref frame lists), prints `rgb_compared`, `rgb_error`
and `rgb_overflow` (N px in M frames) and exits 1 on any error. MEASURED (m3s2p_note.md
Verdict, m3s2x_note.md A): 30 MAME frames (a, b, c 10 each) against MAME's screenshots at
RGB565, 26 at 0 px, 4 off by M2's R(V) geometry (a one-frame shift, pre-existing:
deferred.md item 87); the colour path on MAME's exact geometry 30/30 at 0 px.

M3 S3 (build/perf/i4s3/m3s3c_note.md, m3s3d1_note.md points 1-5, m3s3x3_note.md points 1-2;
deferred.md item 88 = A): R(V)'s palette is an option, `--rgb-pal tag|v|next` on `m2check.py
check`, `m2run.py m2check`, `m2accept.py` and `m2plant.py`. `tag` (default, per slot) = the
palette RAM state of the slot's tag: the port's colours (the port reads `ARC_PALETTE` at the
snapshot, the same timing as VRAM; m3-design.md 5). That is state Vref's at a tick-end snapshot
(vref = tag) and state Vref + 1's at a VERTB-sourced one (vref = tag - 1: that VBL's body has
already run; it equals MAME's own screen); any other tag - vref gives `no-ref` (a failure).
`v` (state Vref's) and `next` (state Vref + 1's: `pal_next`, S2's reference above) are forced
controls; a row carries `rgb_pal_state`. MEASURED: 3 VERTB-sourced snapshots with a palette
change are exact under `tag` and fail under `v` (chip m2_stage1_long tag 300; duo1 tags 12985
chip, 12986 fast). The pixels where `v`'s and `next`'s palettes differ are the class
`rgb_timing`: reported apart, never an error. `m2accept.py --rgb` builds `M3_DEBUGPAL` = 0 and
passes `--rgb-pal`; `m2plant.py --mode rgb`; `m2phases.py run --define NAME=VALUE`
(m3s3i2a_note.md lines 23-25).

`check_frame` mode `rgbself` (M3 S3; build/perf/i4s3/m3s3x1_note.md, m3s3x3_note.md points 3-5)
judges the playable disk at `M3_DEBUGPAL` = 0, which has no MAME reference: the shown slot's
(bank, pen) picture, rendered through the shown buffer's palette block, is compared with the
displayed frame. When the ring holds a snapshot newer than the slot into that buffer, the block
kept from the last dump before that snapshot is used (`pal_block` "kept"; the caller keeps
`pal_hist` over frames walked in order); with no kept block the row is `block-ahead`: not
judged, neither exact nor a failure, counted apart. `m2play.py --mode pen|rgbself` (default pen)
and `m2playx.py probe ... [--mode M]`; `m2accept.py --rgb` passes `--mode rgbself` for play_new,
play_ctl, play_long and probe_new (play_old, an `--unfixed-adf` disk, stays in pen mode).
MEASURED: 581 saved probe frames, 581 exact (3 through a kept block); the control "the old
picture under the new colours" mismatches at 31,971 px.

**Run verdict** (`run_verdict`, used by `m2run.py m2check`). A run passes only if at least one
frame was checked and every frame is `exact`, with one exception: a `no-slot` frame before the
first commit (`EX_COMMITS` = 0) is excused. So a mismatch, a `no-shadow` frame, an unreadable
dump (`error`) and a `no-slot` frame after the first commit fail the run; a `no-slot` frame is
a render on screen that is in neither export slot, a commit or latency fault the tag or frame
stripe exposes. With a MAME reference, every compared frame must also be MAME-exact, and at
least one frame must have been compared; frames whose R(Vref) has no dumps are listed
(`mame_not_compared`), not failed. The T0 stubs therefore fail it (`no-shadow`): they draw
nothing.

**Selftest** (`selftest`): on each saved exact frame, faults are planted in the expected side
and must turn the frame into a mismatch: a BG cell's tile (pen), a `pal2bank` entry (bank), the
slot's X scroll + 1, two overlapping pieces swapped (order), the slot's tag - 1 (tag: with the
tag stripe the slot is then not found; with a MAME reference R(tag - 2) differs). A fault is kept
only if it changes the expected picture, and the MAME check counts as catching it only if it
passed on the unmodified frame. Synthetic checks cover the decoder, the stripes and the border,
and 11 synthetic cases check the run verdict (each failure kind alone fails a run of exact
frames; a frame before the first commit and a frame without MAME dumps do not). Result: 55 of 55
on 12 frames of the painter run, 10 of 10 synthetic checks, 11 of 11 verdict cases.
- Since the resume run the selftest also reads `.bin.gz` dumps, so it runs on game frames of
  the real renderer (`m2run.py run --dump-png --gzip`). Game frames have no tag stripe: a wrong
  tag can then only be seen through the MAME check, so the tag fault is skipped (with the reason
  in the result) where no MAME state pair of Vref passes the MAME check or where R(Vref - 1)
  shows the same picture. Result on frames of T6's exact runs (every ninth dump, `--max-frames
  40`): 98 of 98 (m2_attract_pics, 30 frames) and 88 of 88 (m2_stage1_long, 22 frames).
- Since the fix run `--ref` and `--capture` may be given more than once, as for `m2run.py
  m2check` (verifier: with one `--ref` the tag fault was skipped wherever dump pairs were
  missing). With the capture streams added, the same frames give 98 of 98 (attract: the 15
  skipped tag faults are frames where R(Vref - 1) shows the same picture, a static screen) and
  **101 of 101** on m2_stage1_long (the tag fault now runs on 16 of 22 frames instead of 3).

**Chain check** (`chain`, for T2's chain mode): a copper interpreter walks a chain from its start
and applies every blit with `tools/amiga/blittest.py`'s `Blitter` (minterms, shifts, masks,
modulos, the BLTBDAT write-time shift), honouring high and low pointer-word writes, BLTSIZE and
BLTSIZV/BLTSIZH. Re-running a completed render's chain must change nothing (design 5,
idempotence). The selftest checks the interpreter against blittest's own model on spike B's four
object lists (tw_chain, 256 blits each, low-word pointers, bank planes): equal in 4 of 4, and a
planted wrong bank word changes the result.
- `--slot cur` (resume run, `chain_slot_check`) picks the chain of the render on screen: r_main
  builds a render into display buffer b in chain buffer b. The check means something only while
  that chain and its inputs are as the render left them, so it is marked not applicable when a
  render is in progress (`ST_RSTART` != `ST_RDONE`), when a later render ran (its planning and
  its group-1 blits rewrite the cell cache and the clean background), or when the render ran in
  several segments (the walk stops at the first jump). Without these conditions 2 of 24
  m1_stage1 dumps and 1 of 30 m1_demo dumps "changed", all explained by them.
- On T6's five exact runs (the real T2 chains): **145 of 145** applicable dumps idempotent (14
  m1_demo, 3 m1_stage1, 85 m2_attract_pics, 43 m2_stage1_long; m1_attract has none: a render is
  in progress at every halt). Of the 558 dumps, 383 catch a render in progress, 7 follow a later
  render and 23 come before the first commit.
- Of the 145, **82 are trivial** (verifier): the render's chain is the end block alone (one
  blit, the done id; nothing was drawn), which no fault in drawing could change. Since the fix
  run the result says so (`trivial`). Only **63 dumps re-run real chains** (2 m1_demo, 2
  m1_stage1, 22 m2_attract_pics, 37 m2_stage1_long; 2 to 618 blits), all idempotent. On those
  the verifier showed that the check works: a 1-byte bitmap flip and a 1-word chain change
  (AFWM $FFFF to $7FFF) are both caught.

---------------------------------------------------------------------------------------------------

## 5. The standalone test (m2test)

```sh
PY=tools/.venv/bin/python
$PY tools/amiga/m2test.py run [--modules all=stub|all=real,...] [--painter] [--plant] [--suite core|quick|full]
      [--nest 0|1] [--allow-missing] [--out DIR]  # default DIR build/m2/t4/m2test: give --out
$PY tools/amiga/m2test.py cases [--suite core]  # the schedule
$PY tools/amiga/m2test.py planner               # the planner cases through RenderSim
```

**What the payload is.** `src/test/m2test.s` stands in for the game and the HAL. It plays a
schedule of states (both VRAM layers, the sprite buffer, the four scroll registers, as a game
body would leave them), calls `r_init` once and `r_vertb` once per tick, and maintains status
block v3 (`ST_FRAMES`, `ST_VBL` = tick + 1, `ST_TICKS`, +$10 = `MAP_R_EXPORT`). It uses the
renderer modules only through m2api.i, so the same payload runs with the T0 stubs now and with
the real modules at integration (`--modules`, as tools/build/m2.py).
- The VERTB handler writes the frame stripe first, then (`--nest 1`, default) requests a level-1
  interrupt: the tick runs at SR $2100, so a long render never delays a VERTB. `--nest 0` runs the
  tick inside the VERTB handler, as the HAL does.
- A schedule step advances only when a render started (`ST_RSTART` changed), so every step of
  every state is snapshotted once whatever a render costs. The tick log (`TLOG` at $1C0000:
  state and step per tick) tells the checker which state a tag shows.
- After each tick the payload sets BLTEN (the tick end), so a chain-mode r_main gets its blitter
  phase. It never calls `r_tickend` (section 9).

**The painter** (`--painter`) is a test fixture inside m2test.s, not a renderer: it provides
`pf_*` and `spr_*`. `pf_snap` copies both VRAM layers into the shadow set; `spr_snap` normalises
the sprite buffer into the piece list (design 4.1, every field masked to 8 bits; blank flags in
the store's format, `tools/build/stores.py`: bit (tile & 7) of byte tile >> 3). Every render is
drawn in full through `bq_*` (21 x 16 precomposed 8-plane cells, one `bq_object` per piece) and
its display header follows design 3.2, then the tag stripe and the border. It exists to check the
checking chain end to end before T1 and T3 exist. Planted faults (`--plant`) live in five
"fault carrier" states.

**Every frame** is checked: the stripes pick the slot, the window and the border must equal it
(m2check (a)), and the slot's contents must equal the state the test wrote for that tag (the
"snapshot check": VRAM shadows, scroll, piece list). For the R(V) states, the picture must also
equal R(V) (m2check (b)). The run fails on any of these, on a frame whose shown render is in no
slot after the first commit, on a shown tag without a tick-log entry and on an undecodable
frame.

**Schedule** (`--suite core`: 116 states, 559 steps; checked frames per case in the painter run in
brackets, all exact):

| Case | What it exercises |
|---|---|
| mame (15) [221] | MAME states of the M1 references and gfx captures: start screen, title, story, profile, instructions, demo fight, second cycle, map, walk-in, stage 1, 1P bonus scene |
| rv (8) [108] | exact R(V) states of the two M2 references (title, profile, wipe, demo fight, stage play, boss, bonus) |
| sequence (24) [149] | consecutive MAME frames of stage 1 with HUD and scrolling |
| scroll (5) [558] | 1-px steps right and left over 40 positions, steps of 23 and -37 px, jumps of 200 px (columns on both sides) |
| slack (1) [810] | 270 steps of 128 px to the right: 34,560 px, beyond the slack limit +32,832 (design 3.2) |
| object (10) [102] | a 2 x 2-piece object at all 16 shifts; objects at the four window edges, inside by 15 px and by 1 px |
| overlap (8) [26] | flipped and unflipped tiles side by side; eight overlapping objects moving apart |
| hud (10) [49] | HUD tiles changing while the BG scrolls |
| scene (2) [17] | everything changes at once, and back |
| planner_order (6) [18] | the order-change rule (below) |
| planner_word (18) [54] | the word-column rules (below) |
| fault (8) [26] | carriers of the planted faults |

**Targeted planner cases** (design 4.5: "two of its rules are rarely exercised"). Render n goes
into buffer n mod 2, so each buffer's previous render is two states older.
- *Order change:* objects A and B overlap and never move; their order goes AB, AB, BA, BA, AB, AB.
  Every render into a buffer must redraw both, though neither changed.
- *Word column, neighbour:* V at x 100-115 and N at x 120-135 share word 7 but no pixel; V
  vanishes and returns. Restoring V's old rectangle in whole words wipes part of N, so N must be
  redrawn.
- *Word column, window edge:* a static object partly left of the window, while the world x of
  window pixel 0 goes 148, 146, 144 (same word column), then one partly right of the window while
  it goes 146, 148, 150. The 2-px scrolls reveal pixels that must already be in the buffer, which
  is exact over whole word columns (design 3.2).

`m2test.py planner` turns each group into a capture stream and a workload, plans it with
`m2_cachesim.RenderSim` (planner "minimal") and replays the plan on pixels (`m2_cachesim.py
check`): 0 bad pixels in 6 and 18 renders. The trace shows the rules at work (both objects drawn
in every order-change render; N redrawn after V's restore; no redraw after the 2-px scrolls).
A compact re-implementation of the same planner then runs with each rule removed: 2, 4 and 4 bad
renders. So the cases detect the bugs they target.

**Results** (core suite, emulated):
- painter: 2,171 frames, 2,161 checked (10 before the first commit), 2,161 exact, 0 snapshot
  errors, 108 of 108 R(V) frames MAME-exact; latency from snapshot to screen 3-27 frames (median
  5; the painter redraws everything, about 4 frames per render). Data: 35 VRAM images, 86 sprite
  lists, 1,892 cells, 917 tile entries; 933 KB unpacked, 150 KB packed; the payload is 156 KB.
- painter with `--plant`: the 17 frames of the 5 faulted states equal the predicted faulty
  picture and are all reported (1 pixel per frame for the two bit faults, 22,511 for the scroll,
  80 for the order, 22,649 for the wrong tag, per frame); the other 2,144 frames are exact.
- T0 stubs: 568 frames, frame stripe in 566, 0 snapshot (scroll) errors, pictures not checkable.
- painter with `--nest 0` (the tick inside the VERTB handler, as the HAL does): 2,151 of 2,159
  exact. The 8 others are a real interaction, not a renderer fault: a render inside the VERTB
  handler delays the next VERTB, whose frame-stripe write then lands in the middle of a frame and
  repaints pixel value 0 (COLOR00) until line 50 of the next frame; m2check reports those pixels
  as not decodable, and one frame shows a render not yet committed (`no-slot`). See section 9.
- After the R(V) rule changes of 2.3 all four runs were repeated: the ADFs are byte-identical
  (no R(V) state of the schedule is a case the rules changed) and every count above is the same.

**Inputs** (fix run). The schedule reads the M1 reference dumps (`build/m1/ref/`), the gfx
captures (`build/gfx/capture/`), the M2 references (`$M2T_RVREF`, default now `build/m2/ref/`,
the integrated references; before, T4's scratch `build/m2/t4/ref/`) and spike W's stage-1
capture (`build/m2s1/data/m1cap/`). A missing input used to drop its states, and with them their
checks, without notice (verifier). Now `run` lists every missing input and refuses to start;
`--allow-missing` runs without them, and the verdict notes it (`missing_inputs` in
results.json). With `build/m2/ref/` the stub, painter and `--plant` ADFs are byte-identical to
the resume run's (md5 6c7bf638..., 7b12639a..., 013b5acb...): T6's references hold the same
dumps.

---------------------------------------------------------------------------------------------------

## 6. m2run.py

```sh
PY=tools/.venv/bin/python
$PY tools/build/m2run.py run --adf A.adf --frames N --out DIR [--dump-vbl LIST | --dump-vbl @SCENARIO.json]
      [--dump-png] [--gzip] [--frame-log] [--final-dump] [--turbo] [--until-vbl V]
$PY tools/build/m2run.py lockstep --run DIR --ref REF [--out O]
$PY tools/build/m2run.py speed --run DIR --mame REF/ticks.csv [--out O]
$PY tools/build/m2run.py budget --run DIR [--from-vbl V] [--to-vbl V] [--ref REF] [--out O]
$PY tools/build/m2run.py irqpts --scenario S.json [--out DIR]       # default build/m2/irqpts/<name>
$PY tools/build/m2run.py m2check --run DIR [--ref REF]... [--capture C.vfr.gz]... [--rule auto]
      [--list-rule flag|records|flag-v|design] [--scroll-rule latch|design|log] [--no-diffs] [--out O]
      [--mode pen|rgb] [--rgb-pal tag|v|next]
$PY tools/build/m2run.py rate --run DIR [--from-vbl V] [--to-vbl V] [--out O]
$PY tools/build/m2run.py ref --scenario S.json [--out DIR] [--capture] [--capture-only [--inputs REF/inputs.txt]]
$PY tools/build/m2run.py plan --run DIR --workload W.npz [--grouping hudstrip32] [--tiles 768] [--comp-units 357]
      [--costs C.json] [--from-vbl V] [--to-vbl V] [--all-renders] [--out O]
```

- `run`, `lockstep`, `speed`, `budget` and `irqpts` behave as in m1run.py (`speed` and `irqpts`
  are delegated to it). Checked in the resume run on one ADF: `m1run.py run` and `m2run.py run`
  give byte-identical `ticks.csv`, chip dumps and the frame log's M1 columns, and the same
  `run.json`; the two `lockstep` commands write identical `lockstep.json`. `run` also writes
  `renders.csv` (every record of the per-render ring RL_*, read after every frame), status v3,
  r_stats and the export in `status.json`, and with `--frame-log` the v3 fields and the
  export's cur slot in `frames.csv` (columns: frame, vbl, nmeas, hal_sum, body_sum, bgf_sum,
  ticks, st_frames, rstart, rdone, rblocks, rblt, rfe, rshown, rmode, rmiss, commits, cur_tag,
  cur_src, cur_frame, aovr, rovr, st_overrun). `--gzip` writes `chip_vNNNNNN.bin.gz` (every
  reader takes both). `--dump-vbl @S.json` takes the scenario's `amiga_dumps`.
- **`--out O`** (every analysis command): the outputs go into O, a view of the run made of
  symbolic links to its inputs (dumps, screenshots, `run.json`, `status.json`, `ticks.csv`,
  `frames.csv`, `renders.csv`; never to outputs), so someone else's run directory stays
  untouched. T6 did this by hand (`refcheck.sh`, `capcheck.py`).
- `m2check`: every dump with a screenshot; `m2check.json` (per dump and a summary with the lag
  histograms, the coverage per scenario label, the slot-against-R(Vref) counts, the MAME
  comparisons per reference (`mame_by_source`) and the verdict) and diffs in `O/m2check/`
  (`--no-diffs`: none). `--ref` and `--capture` may be repeated: R(Vref) comes from the first
  `--ref` with dumps Vref and Vref + 1, then from the first capture that has both frames. Exit 0
  only if the run verdict of section 4 passes. Each row's `vbl` is the dump's vbl; `ram_vbl` is
  `ST_VBL` in its RAM.
- `rate`: display rate (commits per second; display period per render, p50 and p5 of the rate),
  the displayed-tag lag per frame, CPU per frame (VERTB handler + tick, % of a frame), blitter
  phase per frame (`ST_RBLT`), render latency (`RL_FSHOWN - RL_FSNAP`), and for criterion 4:
  - `window_counters`: commits, renders started and done, blocks, mode misses, ticks, the
    replay-body count (+$7C), T2's Amiga-only overruns (+$FF8) and planning overruns (+$FFC),
    from the first frame whose vbl is at least `--from-vbl` to the last whose vbl is at most
    `--to-vbl`. With the M1 HAL, whose tick ring covers +$FC0-$FFF, the T2 counters are
    reported as null. Against T6's halting-dump figures (`st2.py`) the overrun counts are equal
    and commits and ticks differ by 1-2 at the window ends;
  - `S_window`: S over the window from `speed.csv` (run `speed` first), the ticks used whose Amiga
    end vbl lies in the window: m1_stage1 median 1.053, m2_stage1_long 1.075 (T6's runs).
- `budget`: M1's CPU budget (`budget.json`, unchanged), plus each render's parts in the offline
  model's fields (`REC_FIELDS` of m2_cachesim.py) in `renders_model.csv` and their distributions
  in `budget_render.json`. `--from-vbl` and `--to-vbl` select renders by tag. Counts map one to
  one; word counts are turned into the model's CCK with its `Costs()` (est.); `blit_cck` and
  `cpu_cck` are measured:

| REC_FIELDS | from RL_* |
|---|---|
| w_obj, w_dirty_obj, h_dirty_obj | NOBJ, NOBJDRAWN, NHUDDRAWN |
| w_dirty, h_dirty (word columns x lines) | WDRAW / 8, HDRAW / 8 (RL_ holds plane-words) |
| w_draw, h_draw / w_rest, h_rest (CCK, est.) | WDRAW, HDRAW / 8 x 28.2 / WREST, HREST / 8 x 16 |
| cb_cells, cb_cck | NCLEAN, NCLEAN x (128 x 2 + 50) |
| cols, cells, pf_cck | NCOLS, NCCOPY, PFWORDS x 2 |
| comp_acc, comp_miss, comp_pieces, comp_cck | OACC, OMISS, NCOMP, COMPWORDS x 2 |
| tile_acc, tile_miss, cell_acc, cell_miss | TACC, TMISS, CACC, CMISS |
| blit_cck (measured) | BLTCCK |
| cpu_cck (measured) | FECCK (it holds DECCCK and CELLCCK) |
| d6, d5, pl (with `--ref`) | MAME's vbl.csv at Vref |

- `ref`: `tools/analysis/m1_ref.py run` with the scenario's `ref_dumps`, and with `--capture` a
  per-frame capture stream (`m1_scenario.lua` chained with `video_capture.lua`, work RAM every
  600 frames), the list log and, since the fix run, the write log (section 2.3; Lua scripts that
  m2run.py writes into the capture directory and chains between the two) in `DIR/capture/`.
  `--capture-only` runs only the capture pass, with the compiled inputs of an existing reference
  (`--inputs REF/inputs.txt`), so another task's reference gets a write log in a directory of
  one's own without its dumps being rewritten (MAME is deterministic; `rvcheck`'s `aligned` gate
  checks that the log belongs to the dumps). Time with the write log: 9 s (m1_attract) to 4
  minutes (m2_stage1_long); MAME runs at 5-11 times real time.
- `plan`: the on-target renders against `m2_cachesim.RenderSim` planning the same snapshots in
  the same order (workload snapshot i holds R(frame i), so a render with Vref V is the model's
  snapshot with frame V), with the payload's cache sizes (`--tiles`, `--comp-units`: T3's default
  placement, 768 tile entries, 357 composed units of 160 bytes) and optionally measured unit costs
  (`--costs`, e.g. the preset `step2`). Since T6, `--caches BUILD.json` takes the sizes from the
  build report itself (its `renderer_caches`), or a `m2_cachesim.CACHE_SIZES` name. The model plans every render in order;
  the renders shown on screen with a tag in the window are compared: counts per render side by
  side, equal counts per field, mean and p50 of model and target (`plan.json`). It now folds in
  T6's `plancmp.py`: on T6's m1_stage1 timing run (vbl 760-4,360, 655 renders) every count and
  statistic is identical to T6's.

---------------------------------------------------------------------------------------------------

## 7. Scenarios and references

The scenario format is m1-reference.md 2, with three optional keys the M2 tools read:
`ref_dumps` (MAME dumps, m1run list syntax), `amiga_dumps` (the Amiga dumps: each window two
vbls shorter at the start, so dumps Vref and Vref + 1 exist for lags up to 2) and `labels`
(named vbl windows for the coverage report).

| Scenario | Content | Dumps (MAME / Amiga) |
|---|---|---|
| `m1_attract`, `m1_demo`, `m1_stage1` | the M1 scenarios, unchanged | M1's |
| `m2_attract_pics` | default DIPs, no input, to vbl 5,600: street and high scores, the title picture, the story, the profile pictures, three diamond wipes (up to 184 wipe pieces), the how-to-play demo and its fight | 297 / 269 |
| `m2_stage1_long` | Free Play, the inputs of `rec/inp/full2.inp` (the author's 1P recording) to vbl 14,130: start screen, map and wipe, walk-in, stage 1 (2,736 px of scrolling with the HUD), the boss, the stage clear, the 1P bonus scene, the load of stage 2 | 248 / 206 |
| `duo1_stage1` (T6) | Free Play, the inputs of `rec/inp/duo1.inp` (the author's 2P recording, P2 the helper bot) to vbl 13,000: start screen, P1 starts at vbl 3,692, P2 joins at 4,313, stage 1 with both players in play to its end (vbl 12,982). Made like m2_stage1_long (a headless MAME playback with the helper logged the four input words per vbl; 2,045 events, 2,201 compiled runs); a scripted run reproduces the playback, work RAM identical at all 27 checkpoints (every 500th vbl) | 147 / 113 |

**How m2_stage1_long was made.** A MAME playback of full2.inp logged, per vbl, the four input words
the game read (all reads within one vbl agreed); the words were turned into events (1,510 events,
2,063 compiled runs) against the `freeplay` preset; no bit outside the named input fields
differed. A scripted run of the scenario reproduces the playback: work RAM identical at all 29
checkpoints (every 500th vbl, 0 bytes different). Room left in the HAL region (`resident_bytes_free`
of the build reports): T4's first-run exact-replay build on the M1 HAL 23,792 bytes (m2_attract_pics:
16,208); the all-stub build on the M1 HAL now 24,080 (16,496); T6's final real-module builds on T2's
HAL 5,740 (30,472), with their replay tables placed after S2.

**References.**
- First run: `m2run.py ref` under `build/m2/t4/ref/` (render_check 297 of 297 and 248 of 248;
  captures 3.8 MB and 14.1 MB); interrupt points under `build/m2/t4/irqpts/`. T6's copies in
  `build/m2/ref/` and `build/m2/irqpts/` are byte-identical.
- Resume run: `build/m2/t4/resume/ref/<S>` with the list logs (108 KB and 1.4 MB). MAME is
  deterministic here: the dumps' render_check is again 297 of 297 and 248 of 248, and the
  capture streams are byte-for-byte the size of the earlier ones. `irqpts` of m2_attract_pics
  re-run: identical to `build/m2/irqpts/`.
- Fix run: `build/m2/t4/rvfix/ref/<S>/capture/` for all five of T6's references (m2_attract_pics,
  m2_stage1_long and the three `_dense` M1 ones), made with `ref --capture-only --inputs
  build/m2/ref/<S>/inputs.txt`: capture stream, list log and write log (6-99 KB of write log,
  0.2-99 KB of saved list ranges). `rvcheck --ref build/m2/ref/<S> --writes
  build/m2/t4/rvfix/ref/<S>/capture/writes.txt.gz` uses T6's dumps with them; the `aligned` gate
  passes on every pair, so the log belongs to those dumps.

**Acceptance recipe** (S = a scenario, END its last vbl, ADF from tools/build/m2.py). Since the
resume run no scratch script is needed for criteria 1-5:
```sh
PY=tools/.venv/bin/python
$PY tools/build/m2run.py ref --scenario tools/scenarios/S.json --out build/m2/ref/S --capture
$PY tools/build/m2run.py irqpts --scenario tools/scenarios/S.json --out build/m2/irqpts/S
$PY tools/build/m2.py --debug-halt --scenario tools/scenarios/S.json --irqpts build/m2/irqpts/S/irqpts.csv \
    --modules all=real --define M2_STRIPE=1 --out build/m2/t6/exact_S.adf
$PY tools/build/m2run.py run --adf build/m2/t6/exact_S.adf --frames 20000 --turbo --dump-png --gzip \
    --dump-vbl @tools/scenarios/S.json --until-vbl END+1 --out build/m2/t6/exact_S
$PY tools/amiga/m2check.py rvcheck --ref build/m2/ref/S --plant all                        # the R(V) mapping (2.4)
$PY tools/amiga/m2check.py rvcheck --capture build/m2/ref/S/capture/capture.vfr.gz --list-rule records --scroll-rule log
$PY tools/build/m2run.py lockstep --run build/m2/t6/exact_S --ref build/m2/ref/S          # criterion 1
$PY tools/build/m2run.py m2check --run build/m2/t6/exact_S --ref build/m2/ref/S \
    --capture build/m2/ref/S/capture/capture.vfr.gz                                     # criteria 2, 3
$PY tools/build/m2.py --scenario tools/scenarios/S.json --modules all=real --out build/m2/t6/time_S.adf
$PY tools/build/m2run.py run --adf build/m2/t6/time_S.adf --frames 20000 --turbo --frame-log --final-dump \
    --out build/m2/t6/time_S
$PY tools/build/m2run.py speed --run build/m2/t6/time_S --mame build/m2/ref/S/ticks.csv
$PY tools/build/m2run.py rate --run build/m2/t6/time_S --from-vbl W0 --to-vbl W1          # criteria 4, 5
$PY tools/build/m2run.py budget --run build/m2/t6/time_S --from-vbl W0 --to-vbl W1 --ref build/m2/ref/S
$PY tools/build/m2run.py plan --run build/m2/t6/time_S --workload WORKLOAD.npz --from-vbl W0 --to-vbl W1
$PY tools/amiga/m2test.py run --modules all=real --out build/m2/t6/m2test               # standalone test
```
`rvcheck` needs the write log in `build/m2/ref/S/capture/`: `ref --capture` writes it (for an
existing reference, `ref --capture-only --out build/m2/ref/S` adds it without rewriting the
dumps). Without it `rvcheck` fails with "no write log".
For the M1 scenarios, give the dense reference first (`--ref build/m2/ref/S_dense --ref
build/m1/ref/S`).

---------------------------------------------------------------------------------------------------

## 8. Files

| File | Content |
|---|---|
| `tools/amiga/m2check.py` | decoder, export reader, renderer model, MameRef / CaptureRef / MultiRef (R(V) rules, the list log reader, the upload model), frame check, run verdict, rvcheck (write-log truth, gates, planted mapping faults), the write log readers, selftest, chain interpreter and `chain_slot_check` |
| `tools/build/m2run.py` | the harness (with the list-log and write-log Lua scripts that `ref --capture` writes into the capture directory) |
| `src/test/m2test.s`, `tools/amiga/m2test.py` | the standalone test, its painter fixture and the planner cases |
| `tools/scenarios/m2_attract_pics.json`, `m2_stage1_long.json` | the M2 scenarios |
| `build/m2/t4/` (not tracked) | first run: references, interrupt points, test runs, probe builds, scratch fixtures |
| `build/m2/t4/resume/` (not tracked) | resume run: references with list logs (`ref/`), the stub game runs (`game/`), the checks of T6's runs (`t6chk/`, views by `--out`), the verifier's run re-checked (`vchk/`), m2test runs, rvcheck outputs, `chainscan.py` |
| `build/m2/t4/rvfix/` (not tracked) | fix run: write logs of the five references (`ref/<S>/capture/`), rvcheck outputs (`rv/`; the first, superseded attempt in `rv_old/`), T6's runs re-checked (`t6chk/`), selftests, chain scans, m2test builds, the SR probe (`probe/`), `run_all.sh`, `run_t6chk.sh` |

**Re-running the resume run's checks** (all outputs under `build/m2/t4/resume/`; T6's run
directories are only read):
```sh
PY=tools/.venv/bin/python; R=build/m2/t4/resume; T=build/m2/t6/final/runs
$PY tools/amiga/m2test.py run --modules all=stub [--painter [--plant] [--nest 0]] --out $R/m2t_X
$PY tools/amiga/m2test.py planner --out $R
$PY tools/amiga/m2check.py selftest --run $R/m2t_paint/samples
$PY tools/amiga/m2check.py rvcheck --ref build/m2/ref/S [--list-rule records] --out $R/rv_S.json   # (see the fix run below)
$PY tools/build/m2run.py ref --scenario tools/scenarios/S.json --out $R/ref/S --capture
$PY tools/build/m2run.py m2check --run $T/exact_S --ref build/m2/ref/S --capture $R/ref/S/capture/capture.vfr.gz \
    [--list-rule records] --no-diffs --out $R/t6chk/excap_S
$PY build/m2/t4/resume/chainscan.py $T/exact_S        # chain_slot_check over every dump
# stub game runs on the M1 HAL (m1_stage1 shown; the M2 scenarios likewise with @S.json dumps)
$PY tools/build/m2.py --modules all=stub --hal git:1916923 --shim auto --boot head --debug-halt --define M2_STRIPE=1 \
    --scenario tools/scenarios/m1_stage1.json --irqpts build/m1/irqpts/m1_stage1/irqpts.csv --out $R/game/exact_m1_stage1.adf
```
The resume run built these stub games with m2.py's default `--boot work`, so they contained
T2's working-tree boot.s (verifier); `--boot head` takes the committed boot, as m2test does. The
verifier's rebuilds with `--boot head` give the same lockstep results (21 of 21, 41 of 41 and 46
of 46 at its own dump points).

**Re-running the fix run** (outputs under `build/m2/t4/rvfix/`; T6's directories are only read):
```sh
PY=tools/.venv/bin/python; X=build/m2/t4/rvfix; T=build/m2/t6/final/runs
$PY tools/build/m2run.py ref --scenario build/m2/ref/S/scenario.json --out $X/ref/S --capture-only \
    --inputs build/m2/ref/S/inputs.txt                                   # write log (S: all five references)
$PY tools/amiga/m2check.py rvcheck --ref build/m2/ref/S --writes $X/ref/S/capture/writes.txt.gz \
    [--list-rule R] [--scroll-rule R] [--plant all] --out $X/rv/S.json
$PY tools/amiga/m2check.py rvcheck --capture $X/ref/S/capture/capture.vfr.gz [--list-rule R] [--scroll-rule R] \
    [--to-vbl V --plant all] --out $X/rv/cap_S.json
$PY tools/build/m2run.py m2check --run $T/exact_S --capture $X/ref/S/capture/capture.vfr.gz --list-rule records \
    --scroll-rule log --no-diffs --out $X/t6chk/caplog_S
$PY tools/amiga/m2check.py selftest --run build/m2/t4/resume/selftest_game/S --ref build/m2/ref/S \
    --capture $X/ref/S/capture/capture.vfr.gz --max-frames 40 --out $X/selftest_game_S.json
$PY $X/chainscan2.py $T/exact_S                                          # chain check, trivial chains apart
$PY tools/amiga/m2test.py run --modules all=stub [--painter [--plant]] --build-only --out $X/m2t_X
```
`build/m2/t4/rvfix/run_all.sh` and `run_t6chk.sh` run the whole matrix.

---------------------------------------------------------------------------------------------------

## 9. Open points and interface notes

- **`records` is the default list rule since T6** (section 2.3; design section 11 updated). It is exact by construction for
  what both snapshot kinds read, needs no dump V + 1 for the sprites, and gives the same result as
  `flag` on every frame of T6's acceptance runs. The fix run's check of every capture frame
  against the write log settles it: `records` is right in all 31,928 frames, `flag` is wrong in 22
  (attract vbl 2234-5069, nine vbls, in both attract captures; stage 13049, 13118, 13256 and
  13936), in three of them visibly against MAME's own picture. T6 changed the defaults of
  m2check.py and m2run.py and the sentence in design section 11; `--list-rule flag` still
  selects the old rule.
- **Capture streams with list and write logs.** T6's references in `build/m2/ref/` have capture
  streams without list logs or write logs. Re-running `m2run.py ref --capture` there (or `ref
  --capture-only --out build/m2/ref/S`, 10 s to 4 minutes per scenario) adds both, so
  `m2check --capture` is exact on every frame and `rvcheck --ref build/m2/ref/S` finds its write
  log. The fix run wrote its copies under `build/m2/t4/rvfix/ref/` only.
- **PC_Y convention.** Resolved by T6: `PC_Y` is the window line, `Y + 256 Ymsb - 24` (m2api.i
  and spr.s changed; m2.md). The checker's default `--piece-y0 0` is right for the real renderer;
  with the earlier screen-line convention every tick-end frame mismatched by 16-17k pixels, which
  is how the integration found it.
- **Tag stripe** (not adopted by T6). With T2's `r_halt` every halting dump after the first commit
  shows a render of the export (0 `no-slot` frames in 535), so rule `cur` and the frame stripe
  suffice for game dumps. Without a tag stripe a wrong tag is visible only through the MAME check
  (section 4, selftest).
- **R(V) scroll rule.** Settled by the write log (fix run, 2.3): the latch rule is right in every
  capture frame except where ticks V - 1 and V both wrote the registers (stage 121, m1_stage1
  124; 0 pixels). The optional rule `log` is exact there; it needs the reference's write log.
  Default unchanged (`latch`).
- **`rvcheck` needs a write log.** Without `REF/capture/writes.txt.gz` (or `--writes`) it fails
  with "no write log": the dump pairs alone cannot tell what body V set up in the frames the
  rules are about. The `aligned` gate checks that a log from another directory belongs to the
  dumps.
- **Missing frame stripes in T6's game screenshots** (verifier). About 40% of T6's halting
  screenshots show no readable frame stripe (m2_attract_pics 112 of 269, m2_stage1_long 75 of
  206), although the build has `M2_STRIPE = 1`. For those frames `m2check` falls back to rule
  `cur`, so a latency fault there would show only as a picture mismatch. The header and the stripe
  are T1's and T2's code; this bears on the withdrawn tag-stripe request (next item).
- **The tick-end path in m2test.** m2test calls `r_vertb` only, so with T2's r_main every
  snapshot of the standalone test is a VERTB fallback; the tick-end path is covered by the game
  runs only (535 frames). Driving `r_tickend` needs the game's record list in m2test's fake work
  RAM (format: spr-renderer.md 2; `m2check.apply_upload` is the model to check it against) and a
  real r_main to test it, which the resume run could not include (another task's source).
- **Painter limits.** The painter draws through `bq_*` and pokes one bitmap word for the XOR
  faults after `bq_wait`, which needs direct mode; `--plant` with a chain-mode blit module is not
  meaningful. Its data must fit the free chip regions (about 1.1 MB; the core suite uses ~0.6 MB).
- **Scene changes.** With the design's rules as written, R(V) at attract vbl 2034, 5142 and 5487
  (scroll) and 2035 and 5488 (piece list) is a picture MAME never shows, and a pen-exact renderer
  fails the MAME check there by 20,810-36,480 pixels. With the default rules, R(V) there equals
  MAME's own frame [V - 1, V) and the game's slot (T6: 535 of 535 MAME-exact).
- **Frame stripe and slow VERTB handlers.** With `M2_STRIPE`, a VERTB handler that starts late
  (the previous handler ran a render for more than a frame, as the stub r_main does) writes
  COLOR00 mid-frame and repaints every pixel of value 0 until line 50 of the next frame
  (m2test `--nest 0` with the painter, section 5: 8 of 2,159 frames). T2's r_main does not keep
  the handler that long (m2test with the real modules and `--nest 0`: 2,826 of 2,826, T6).
- **Chain check applicability** (section 4): most halting dumps catch a render in progress, so
  the chain check applies to about a quarter of them. A dump taken right after a render's
  completion (for example a halt keyed on `ST_RDONE`) would make it apply everywhere.
- **Window ends.** `rate`'s window counters use frame-end samples, T6's `st2.py` used halting
  dumps; they can differ by one event at the window's ends (m1_attract: 1 Amiga-only overrun in
  the frame that reaches vbl 10, where the run halts for its dump; `st2.py` counts 0). Compare
  windows that start after the boot frames.
- **Lockstep tick counts** (verifier). From vbl 537 on, lockstep rows show Amiga ticks one below
  MAME's (for example 314 against 315) while memory compares equal. m1run gives the same, so this
  is M1's counting, not a T4 change.
