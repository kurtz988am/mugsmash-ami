; Mug Smashers Amiga - M2 renderer: the cross-module interfaces (docs/m2-design.md sections 7, 8).
; Every module of the M2 renderer includes this file: blit.s and r_main.s (T2), pf.s (T1),
; spr.s and gfx.s (T3), the stubs in src/hal/stub/ and the standalone tests. It holds no code,
; only equates, structure offsets and macros. It includes the generated chip-RAM map m2map.i
; (tools/build/m2map.py writes it; tools/build/m2.py puts it on the include path).
;
; Include it with `include "m2api.i"`; any number of times (include guard). Symbols that the M1
; HAL (src/hal/hal.s) defines itself - custom chip registers, the status block fields, STATUS,
; CUSTOM - are defined here only if they are not defined yet (M2_EQU), so this file works both
; included after hal.s (today, through the build's data include) and included by a HAL that
; drops its own copies.
;
; ------------------------------------------------------------------------------------------
; Conventions
; - Every call preserves every register except the outputs it names. Condition codes are not
;   preserved unless named.
; - Addresses of regions come from m2map.i (MAP_*) only, never as literals, so that a fast-RAM
;   profile can move CPU-only data (section 15).
; - Time unit: PAL colour clock (CCK); 227 per line, 71,051 per 50 Hz frame.
; - Stack: r_vertb runs on the game's supervisor stack inside the VERTB handler, and r_tickend
;   in the game's main thread (a VERTB can nest on top of it). Keep r_tickend + r_vertb
;   together under 512 bytes of stack: the lockstep check excludes only $1C3C00-$1C3FFF, and
;   the deepest game stack seen is $1C3EC8. (T6, from T2: the render itself - snapshot and
;   planning, i.e. every pf_/spr_/gfx_/bq_ call r_main makes - runs on T2's own renderer stack,
;   the rest of MAP_R_VARS, 1,328 bytes; so the 512-byte rule now bounds only T2's own frames on
;   the game stack, about 265-290 bytes when r_vertb's bq_poll writes a queued round.)
; - Planning reads only the snapshot (T6, from T2's suspended planning, R_YIELD): after pf_snap
;   and spr_snap, pf_prepare, spr_prepare, pf_emit, spr_emit, pf_header and everything they call
;   read only r_snap, its piece list and its VRAM shadows, never live game state: a body that
;   releases the next tick suspends the planning, and that tick runs before it resumes. A pf_snap
;   that leaves SN_FGVRAM / SN_BGVRAM at 0 (no shadows: the T0 stubs, pf.s with PF_SHADOW = 0)
;   turns the suspension off for that render.
; - Boot (T6, from T5): until the HAL has unpacked every blob, packed blobs lie between the
;   resident part's end (hal_resident_end) and MAP_S2 and above S2; nothing (stack, scratch,
;   buffers placed after MAP_HAL_END-relative addresses) may write those ranges before then.
; - Label prefixes (section 8.1): r_ and bq_ T2; pf_ T1; spr_ and gfx_ T3. Module-internal
;   labels use the same prefix; module-internal equates use the prefix in upper case.
;
; Choices made here where the design leaves a point open (the T0 report lists them too):
;  1. The renderer calls of the modules (pf_*, spr_*, gfx_*), the buffer view (BV_*), the dirty
;     list (PD_*) and the object descriptor (BO_*) are defined here; section 8 names only r_*,
;     bq_* and gfx_decode.
;  2. bq_object takes its seven arguments in a descriptor (BO_*) at a0, plus a slot stride and
;     optional masks for clipping.
;  3. An export slot holds a pointer to its piece list and pointers to its VRAM shadows; the
;     lists and shadows rotate in three sets with the snapshot index (SN_INDEX mod 3).
;  4. Status block v3, +$E0-$FC: eight longs. The design names ten values for eight slots: the
;     two maxima (blitter phase, front-end) live in r_stats (RT_*), reached from the export.
;  5. The shown-buffer bit is INTREQ bit 4 (COPER; T6, on T2's recommendation: RBF, bit 11,
;     the first choice, can be set by a serial device). SOFT (bit 2) is not free: the M1 HAL
;     uses SOFTINT (level 1, enabled) for forced and owed vblank bodies.
;  6. r_done holds the low 16 bits of the render tag (the done blit writes one word); it lives
;     in the copper page (MAP_R_DONE) because a blit writes it.
;  7. r_now (timestamp) is part of the r_ API, so modules can time their parts (section 10
;     items 3 and 4) without calling HAL internals. r_cpu (T6, on T3's request) is the
;     planning's own clock: r_now without the ticks that ran while the planning was suspended,
;     so RL_DECCCK and RL_CELLCCK count only the render's CPU time, as RL_FECCK does.
;  8. A per-render record ring (RL_*) carries the per-render costs the budget report and the
;     offline model compare (section 11 criterion 5).
;  9. A store directory header at the start of S1 (SD_*): T5's format MST1 v2 (writer
;     stores.py, reader gfx.s; see "store directory" below).
; ------------------------------------------------------------------------------------------

	ifnd	M2API_I
M2API_I		= 1
M2API_VERSION	= 1

	include	"m2map.i"

M2_EQU	macro				; M2_EQU NAME,VALUE: define NAME unless it exists
	ifnd	\1
\1	= \2
	endc
	endm

; ========================================================================== hardware
	M2_EQU	CUSTOM,$dff000
	M2_EQU	DMACONR,$002
	M2_EQU	VPOSR,$004
	M2_EQU	VHPOSR,$006
	M2_EQU	INTENAR,$01c
	M2_EQU	INTREQR,$01e
	M2_EQU	COPCON,$02e
	M2_EQU	BLTCON0,$040
	M2_EQU	BLTCON1,$042
	M2_EQU	BLTAFWM,$044
	M2_EQU	BLTALWM,$046
	M2_EQU	BLTCPT,$048
	M2_EQU	BLTBPT,$04c
	M2_EQU	BLTAPT,$050
	M2_EQU	BLTDPT,$054
	M2_EQU	BLTSIZE,$058
	M2_EQU	BLTCON0L,$05a
	M2_EQU	BLTSIZV,$05c
	M2_EQU	BLTSIZH,$05e
	M2_EQU	BLTCMOD,$060
	M2_EQU	BLTBMOD,$062
	M2_EQU	BLTAMOD,$064
	M2_EQU	BLTDMOD,$066
	M2_EQU	BLTCDAT,$070
	M2_EQU	BLTBDAT,$072
	M2_EQU	BLTADAT,$074
	M2_EQU	COP1LC,$080
	M2_EQU	COP2LC,$084
	M2_EQU	COPJMP1,$088
	M2_EQU	COPJMP2,$08a
	M2_EQU	DIWSTRT,$08e
	M2_EQU	DIWSTOP,$090
	M2_EQU	DDFSTRT,$092
	M2_EQU	DDFSTOP,$094
	M2_EQU	DMACON,$096
	M2_EQU	INTENA,$09a
	M2_EQU	INTREQ,$09c
	M2_EQU	BPL1PT,$0e0
	M2_EQU	BPLCON0,$100
	M2_EQU	BPLCON1,$102
	M2_EQU	BPLCON2,$104
	M2_EQU	BPLCON3,$106
	M2_EQU	BPL1MOD,$108
	M2_EQU	BPL2MOD,$10a
	M2_EQU	BPLCON4,$10c
	M2_EQU	COLOR00,$180
	M2_EQU	FMODE,$1fc
	M2_EQU	NOOP,$1fe
	M2_EQU	CIAB_BASE,$bfd000
; M5 (B3): SND = 1 in the playable build only (no scenario, pacing, replay or debug halt; not the bench):
; src/hal/snd.s, CIA-B timer B (the tick, SND_TB counts) and r_lev6's dispatch. --define SND=0: without.
	ifnd	SND
	ifd	HAS_SCENARIO
	ifeq	HAS_SCENARIO|PACE|IRQPTS|DEBUG_HALT
	ifnd	BENCH
SND		= 1
	endc
	endc
	endc
	endc
	M2_EQU	SND,0
	M2_EQU	SND_TB,7102		; E clock 709,379 Hz / 7,102 = 99.88 Hz (m5-design 10.1)
	M2_EQU	CCK_LINE,227
	M2_EQU	CCK_FRAME,313*227

DMAF_SETCLR	= $8000
DMAF_BLTPRI	= $0400
DMAF_DMAEN	= $0200
DMAF_BPLEN	= $0100
DMAF_COPEN	= $0080
DMAF_BLTEN	= $0040
DMAB_BBUSY	= 14			; DMACONR (bit 6 of the high byte)

; ========================================================================== display (3.2, 3.3)
; Values tested pen-exact in step 1 (spike D). T1 writes them in pf_header.
	ifd	CEIL_P6			; c9b1: O9, the 6-plane ceiling disk (with CEIL only)
	ifnd	CEIL
	ifnd	P6_NOCEIL		; (session 18) O9 outside the oracle build: the bench disks build/m7/hw10
	fail	"m2api.i: CEIL_P6 needs CEIL"	; (its picture is the oracle's: planes cut, not a 64-colour look)
	endc
	endc
DISP_BPLCON0	= $6201			; 6 planes (BPU 6), COLOR, ECSENA; 8-plane layout kept
DISP_BPLCON0_8	= $0211			; the 8-plane value (the pages' fallback)
P6_FLMS		= MAP_ARC_INPUTS+8+56+2	; byte = hal.s FL_MS (SET_BASE+SET_FLOW+2): 2 = OPTIONS (the pages):
					; there 8 planes shown and full cells (pf_header, bq_cell)
	else
DISP_BPLCON0	= $0211			; 8 planes, COLOR, ECSENA
	endc
	ifd	CEIL			; c9b2: O8, FL_MS for the CEIL builds (= P6_FLMS; 2 = OPTIONS, the pages)
CL_FLMS		= MAP_ARC_INPUTS+8+56+2
	endc
DISP_BPLCON2	= $0000
DISP_BPLCON3	= $0c20			; BRDRBLNK (black border), bank 0, LOCT 0
DISP_BPLCON4	= $0011
DISP_FMODE	= 3			; 64-bit bitplane fetch
DISP_DIWSTRT	= $3481
DISP_DIWSTOP	= $24c1
DISP_DDFSTRT	= $18
DISP_DDFSTOP	= $a0			; 6 fetches = 48 bytes per plane and line
DISP_BPLMOD	= 7*MAP_BM_ROW		; 336, both modulos
WIN_W		= 320			; window, display lines $34-$123
WIN_H		= 240
WIN_LINE0	= $34
; plane p pointer = base + 8 x ((x - 1) asr 6) + 384 x Y + 48 x p;  d = (-x) & 63;
; BPLCON1 = (d & 15) x $11 + ((d >> 4) & 3) x $4400  (x = bitmap x of window pixel 0,
; Y = bitmap line of window line 0, base = MAP_BMA_BASE / MAP_BMB_BASE).
; Debug palette (M2): colour register v = 12-bit $RGF, R = v >> 4 (bank), G = v & 15 (pen),
; blue 15; written through BPLCON3 bank select with LOCT = 0.
; Test builds with M2_STRIPE = 1 (m2.py --define M2_STRIPE=1): the VERTB handler (T2) writes
; BPLCON3 without BRDRBLNK and COLOR00 = ST_FRAMES & $FFF first thing, and pf_header ends with
; WAIT line 50, BPLCON3 = DISP_BPLCON3, COLOR00 = colour of pixel value 0 (pftest's stripe).
	ifnd	M2_STRIPE
M2_STRIPE	= 0
	endc

; Pixel value = bank x 16 + pen; bank = pal2bank[layer][palette] (EX_PAL2BANK; identity in M2).
PAL_FG		= 0			; pal2bank layer index: FG (layer 0, VRAM $080000)
PAL_BG		= 1			; BG (layer 1, VRAM $082000)
PAL_SPR		= 2			; sprites
PAL2BANK_SIZE	= 3*16			; bytes: [layer * 16 + palette] = bank (0-15)
; (T6, from T1) Change EX_PAL2BANK only while the renderer is free, between a commit and the
; next pf_prepare; pf_snap flags a change as SNF_SCENE. The export carries one table per slot
; (version 3, m3s1x): EX_PAL2BANK = cur's, EX_P2BPREV = prev's (r_export copies EX_PAL2BANK there
; before cur changes); with one table the checkers judged "prev" with the newer banks.

; ========================================================================== data formats
; Bitmaps (BMA, BMB, CLEAN): interleaved, MAP_BM_LINE (384) bytes per line = 8 plane rows of
; MAP_BM_ROW (48) bytes; MAP_BM_LINES lines; MAP_BM_SLACK bytes of slack at each end. The word
; holding bitmap x (any integer, shear: column c + 24 of row k is column c of row k + 1) of line
; L, plane p is at  base + 384 L + 48 p + 2 (x asr 4),  base = bitmap start + slack.
; Cell (composite cell cache entry, bq_cell source): MAP_CELL_SIZE (256) bytes, 16 lines x 8
; plane rows x 1 word; row r = 8 x line + plane. Opaque, banks baked in.
CELL_ROWS	= 16*8
; Tile entry (sprite tile cache entry, gfx_decode output, bq_compose source): MAP_TE_SIZE (160)
; bytes, 16 lines x 5 word rows: planes 0-3 (pen bits), then the mask (pen != 0).
TE_LINE		= 10			; bytes per line
TE_MASK		= 8			; offset of the mask word in a line
TE_ROWS		= 16*5
; Composed object (composed-object cache slot, bq_object source): W words x H lines x 5 rows,
; the same row order as a tile entry; line stride 10 W bytes; row p of line l at
; slot + 10 W l + 2 W p (p = 4: mask). Pieces of a group land at word-aligned offsets.

; ========================================================================== snapshot r_snap (8.2)
; At MAP_R_SNAP. Built at the snapshot point (tick end: r_tickend; fallback: r_vertb).
; r_main fills TAG..FGY, SRC, PIECES (a free list), INDEX, FRAME, LOG; spr_snap fills NPIECES
; and the list (and SNF_KEPT); pf_snap fills FGVRAM, BGVRAM and SNF_MODEMISS / SNF_SCENE.
SN_TAG		= 0			; l ST_VBL at the snapshot (tick end of tick T: T + 1; VERTB
					;   after body V: V + 1). MAME dump "vbl V" = state at IRQ V
SN_TICK		= 4			; l ST_TICKS at the snapshot
SN_SRC		= 8			; w SNS_TICKEND or SNS_VERTB
SN_BGX		= 10			; w effective BG scroll x, 9 bits ((reg2 + 7) & 511)
SN_BGY		= 12			; w effective BG scroll y ((reg3 + 4) & 511)
SN_FGX		= 14			; w effective FG scroll x ((reg0 + 3) & 511; no FG lag, 13.1-B)
SN_FGY		= 16			; w effective FG scroll y ((reg1 + 4) & 511)
SN_NPIECES	= 18			; w pieces in the list
SN_PIECES	= 20			; l the piece list (PC_* entries, draw order; MAP_PIECE_MAX max)
SN_FLAGS	= 24			; w SNF_*
SN_LIST		= 26			; w set index 0-2 (= SN_INDEX mod 3): piece list and VRAM shadows
SN_FGVRAM	= 28			; l 4 KB copy of FG VRAM as of the snapshot (0: none)
SN_BGVRAM	= 32			; l 4 KB copy of BG VRAM as of the snapshot (0: none)
SN_FRAME	= 36			; l ST_FRAMES at the snapshot
SN_INDEX	= 40			; l snapshot number (0, 1, 2, ...)
SN_LOG		= 44			; l this render's record in the ring (RL_*), 0: none
SN_P2B		= 48			; l M3 S1: this snapshot's pal2bank (48 b, one table per set 0-2), 0: EX_PAL2BANK
SN_SIZE		= 64
SNS_TICKEND	= 0
SNS_VERTB	= 1
SNS_EARLY	= 2			; RL_SRC only: a tick-end snapshot taken early, at the end of
	;   the previous render's chain (R_EARLY; SN_SRC and ES_SRC stay SNS_TICKEND)
SNS_EWAIT	= 4			; RL_SRC only, with SNS_EARLY: planned before the previous
	;   render's commit (its chain start waited for it)
SNF_KEPT	= $0001			; record list kept from the previous snapshot (list flag clear)
SNF_MODEMISS	= $0002			; FG and BG X offsets differ by a non-multiple of 16 (3.4)
SNF_SCENE	= $0004			; scene-build hint (many changed cells)
SNF_FGYOFF	= $0008			; FG offset in Y only: FG overlaid per cell in the clean bg

; Piece (normalised sprite entry, 8.2 / 4.1): 8 bytes, in draw order (later on top).
PC_X		= 0			; w window x = X + 256 Xmsb - 28 (signed)
PC_Y		= 2			; w window line = Y + 256 Ymsb - 24 (signed; MAME screen line - 8)
PC_TILE		= 4			; w tile number
PC_ATTR		= 6			; b bit 7 flip x, bits 0-3 palette (position bits 4-5 cleared)
PC_FLAGS	= 7			; b PCF_*
PC_SIZE		= 8
PCF_HUD		= $01			; HUD entry (550-867): masked-strip grouping (3.5)
PCF_REC		= $02			; from the record list (entries 50-349)
PCF_FIXED	= $04			; from the sprite buffer (entries 0-49, 350-1023, or VERTB)

; ---- sprite RAM marks and kept blocks (performance item 2 step 4; MAP_TINDEX, 256 bytes) ----
; The sprite buffer in blocks of 8 entries: block b = entries 8b .. 8b+7 = bit b of a 16-byte
; map, counted from the most significant bit of its first byte (the 68020 bit field order).
; SM_*: set by the HAL's mark hooks (hal.s; patch kind mark of m2_patches.tsv) when a game
; routine writes sprite RAM; taken (read and cleared) by spr_snap at a tick end, with VERTB
; masked. SK_*: spr_snap's own (spr.s, SPR_MARKS = 1). After a snapshot the grouping may read
; SK_PARSED, SK_NE, SK_CNT, SK_B0 and SK_P2: the list holds the pieces of blocks 0-5 at its
; start and those of blocks SK_B0 .. 127 from SK_P2 on, SK_CNT pieces per block of SK_NE; a
; block of these that is clear in SK_PARSED has the pieces it had in the snapshot before.
SK_CNT		= 0			; 128 b: pieces of block b in the last list (where SK_NE is set)
SM_MAP		= 128			; 16 b: blocks written since the marks were last taken
SM_UPMAX	= 144			; w  the uploads since then touched entries 50 .. SM_UPMAX - 1 (0: none)
SM_ALL		= 146			; b  not 0: any entry may have been written
SK_INV		= 148			; 16 b: blocks whose pieces in the last list are not valid
SK_NE		= 164			; 16 b: blocks with pieces in the last list
SK_U		= 180			; 16 b: scratch (SK_INV | SK_NE at the start of a snapshot)
SK_PARSED	= 196			; 16 b: blocks the last snapshot did not copy from the list before
SK_LIST		= 212			; l  the last list spr_snap made (0: none yet)
SK_P2		= 216			; l  in it: the first piece of block SK_B0
SK_B0		= 220			; w  first block after the list part (6: the whole buffer was taken)
SK_NSNAP	= 224			; l  snapshots made
SK_NFULL	= 228			; l  of them with nothing kept (first, VERTB, SM_ALL)
SK_NPARSE	= 232			; l  blocks parsed
SK_SIZE		= 256
; SG_*: spr_group_only's own (spr.s, SPR_GRPKEEP = 1), behind the SK block: the last grouping,
; whose unchanged groups the next grouping takes over. Counters for the tools.
SG_LH		= 256			; l  the object list of the last grouping (0: none yet)
SG_PCS		= 260			; l  the piece list it was made from
SG_NSNAP	= 264			; l  SK_NSNAP at that grouping
SG_OPL		= 268			; l  scratch of a grouping: the piece longs of the last grouping's list
SG_NKEPT	= 272			; l  groups taken over
SG_NGRP		= 276			; l  groups in all (lists over OBJ_MAX not counted; SPR_GRPCHK: counted twice)
SG_NCHK		= 280			; l  SPR_GRPCHK: groupings compared
SG_NUNCHK	= 284			; l  SPR_GRPCHK: groupings not compared (over 210 pieces: no room)
SG_PLAIN	= 288			; b  SPR_GRPCHK: the second grouping is running (takes nothing over)
SG_END		= 292
; ---- M3 S1 bank allocator state (r_alloc, r_main.s): MAP_TINDEX + AL_BASE, all 0 at r_init ----
; slot s = 16 * layer + palette (EX_PAL2BANK order); 0 everywhere = no bank held, home[s] = palette (identity)
AL_BASE		= 512			; offset in MAP_TINDEX (above SG_END)
AL_USES		= 0			; 48 w uses per slot in this snapshot (SPR pieces, FG/BG window cells)
AL_HELD		= 96			; 48 b bank + 1 the slot holds, 0: none
AL_HOME		= 144			; 48 b bit 7: placed before; bits 0-3: home[s] ^ (s & 15)
AL_OWN		= 192			; 16 b slot + 1 holding the bank, 0: free
AL_FT		= 208			; 16 l snapshot number at which the bank became free (0 initially)
AL_NEW		= 272			; 48 b newcomers of this snapshot, rank order (scratch)
AL_NFIRST	= 320			; l first loads (cumulative)
AL_NMOVE	= 324			; l moves (cumulative)
AL_NOVF		= 328			; l snapshots with more than 16 slots on screen (part 4: overflow rule)
AL_NSCR		= 332			; w slots on screen in the last snapshot
AL_NOUT		= 336			; l left-out slot-snapshots (cumulative; rule 9)
AL_TAG		= 340			; l the last snapshot's tag (RL_TAG)
AL_REC		= 344			; 3 x 48 b: allocator record (AR_*) per snapshot set, at AL_REC + (SN_P2B - RV_P2BS)
AL_LP2B		= AL_REC+3*PAL2BANK_SIZE ; 488 l fix 1 (m3s1o2): the last snapshot's table (its SN_P2B) when it had
			; <= 16 slots on screen (its state is then a fixed point), 0: none (r_init, overflow)
AL_LPRES	= AL_LP2B+4	; 492 3 w that snapshot's presence: FG, BG, SPR (bit p: palette p on screen); the fast
			; path leaves AL_USES and AL_NEW as the last full path left them
	ifnd	AL_XWOFF
AL_WIN		= AL_LPRES+8	; 500 2 l deferred 265: this snapshot's counted windows, BG then FG, each x.w, y.w: the snapshot's
			; scroll with each layer's X as pf_prepare will show it (pf.s pf_xwin); --define AL_XWOFF: none
AL_SIZE		= AL_WIN+8	; 508
	else
AL_SIZE		= AL_LPRES+8	; 500
	endc
; Allocator record (M3 S1 part 5): r_alloc writes it at the end of every snapshot (per set, like the
; set's pal2bank: unchanged while its render is cur or prev); r_export copies cur's to EX_ALLOC.
AR_TAG		= 0			; l the snapshot's tag (RL_TAG): equals cur's ES_TAG in the export
AR_NFIRST	= 4			; l AL_NFIRST after this snapshot (first loads, cumulative since r_init)
AR_NMOVE	= 8			; l AL_NMOVE (moves, cumulative)
AR_NOVF		= 12			; l AL_NOVF (snapshots with more than 16 slots on screen, cumulative)
AR_NOUT		= 16			; l AL_NOUT (left-out slot-snapshots, cumulative)
AR_NSCR		= 20			; w slots on screen in this snapshot
AR_FLAGS	= 22			; w 0 (spare)
AR_SCR		= 24			; 6 b slots on screen: slot s = bit (s & 7) of byte s >> 3 (held or left out)
AR_OUT		= 30			; 6 b slots left out (on screen, no bank held: drawn in pal2bank[s], rule 9)
AR_SIZE		= 36
PCA_FLIPX	= $80
PCA_PAL		= $0f

; ========================================================================== export r_export (8.4)
; At MAP_R_EXPORT; status block +$10 holds its address. Commit (r_vertb, keyed on the shown-
; buffer bit, never on r_done): copy cur to prev, then the new render into cur; so one complete
; slot always matches the screen. The piece list and the VRAM shadows a slot points to stay
; unchanged while the slot is cur or prev.
EX_MAGIC	= 0			; l 'M2EX'
EX_VERSION	= 4			; w 1
EX_SLOTSIZE	= 6			; w ES_SIZE
EX_CUR		= 8			; slot: the render on screen
EX_PREV		= EX_CUR+48		; slot: the render shown before it
EX_PAL2BANK	= EX_PREV+48		; 48 bytes: pal2bank[layer * 16 + palette]
EX_STATS	= EX_PAL2BANK+PAL2BANK_SIZE ; l address of r_stats (MAP_R_STATS)
EX_PIECEMAX	= EX_STATS+4		; l entries per piece list (MAP_PIECE_MAX)
EX_COMMITS	= EX_PIECEMAX+4		; l commits so far
EX_ALLOC	= EX_COMMITS+4		; AR_SIZE b (version 2, M3 S1): cur's allocator record (AR_*), r_export
EX_P2BPREV	= EX_ALLOC+AR_SIZE	; PAL2BANK_SIZE b (version 3, m3s1x): prev's pal2bank, r_export
EX_SIZE		= EX_P2BPREV+PAL2BANK_SIZE ; 248
EX_MAGIC_V	= 'M2EX'
EX_VERSION_V	= 3			; 3: + EX_P2BPREV; 2: + EX_ALLOC (M3 S1); the fields before them as in 1
; Export slot
ES_TAG		= 0			; l render tag (= its SN_TAG); 0 = empty slot
ES_TICK		= 4			; l
ES_BGX		= 8			; w the 4 scroll words of the snapshot
ES_BGY		= 10
ES_FGX		= 12
ES_FGY		= 14
ES_FGVRAM	= 16			; l FG VRAM shadow (4 KB) of the snapshot, 0: none
ES_BGVRAM	= 20			; l BG VRAM shadow (4 KB), 0: none
ES_NPIECES	= 24			; w
ES_FLAGS	= 26			; w the snapshot's SNF_*
ES_PIECES	= 28			; l piece list (PC_* entries)
ES_LIST		= 32			; l display list of the buffer that shows it
ES_BUF		= 36			; w buffer id (BUF_A, BUF_B)
ES_SRC		= 38			; w SNS_*
ES_FRAME	= 40			; l ST_FRAMES at the commit (first frame that shows it)
ES_SNAPFRAME	= 44			; l ST_FRAMES at the snapshot
ES_SIZE		= 48
BUF_A		= 0
BUF_B		= 1

; ========================================================================== statistics r_stats
; At MAP_R_STATS (EX_STATS points here). T2 fills it; T1 and T3 add their counts to the record
; of the render being planned (RT_CURLOG, RL_*).
RT_CURLOG	= 0			; l record of the render being planned (0: none)
RT_LOG		= 4			; l ring base (MAP_R_LOG)
RT_LOGN		= 8			; l records in the ring (MAP_RLOG_N)
RT_LOGSIZE	= 12			; l record size (RL_SIZE)
RT_LOGCOUNT	= 16			; l records written; record i is at slot i mod RT_LOGN
RT_BLTMAX	= 20			; l blitter-phase CCK, max over frames
RT_FEMAX	= 24			; l front-end CCK, max over renders
RT_SNAPVB	= 28			; l VERTB-fallback snapshots
RT_SNAPTE	= 32			; l tick-end snapshots
RT_LATESEEN	= 36			; l late swaps seen: done id read a frame before (r_main; misses some)
RT_DEADLINE	= 40			; l overlap mode: BLTEN cleared by the deadline timer
RT_OVERRUN	= 44			; l overlap mode: overlapped ticks that ended in a later frame
					;   than their overlap started (counted at the tick end; includes
					;   arcade overruns). Amiga-only overruns: ST_AOVR (T6, from T2)
RT_LONGTICK	= 48			; l long ticks: BLTEN set at a second busy VERTB
RT_SEGMENTS	= 52			; l chain segments beyond the first of a render
RT_BQERR	= 56			; l blit-queue errors (overflow without a segment, timeouts)
RT_MODEMISS	= 60			; l snapshots with SNF_MODEMISS (r_mode_miss)
					; +64-+123 free (T6's per-call diagnostic builds sum into +64-+99)
RT_EARLY	= 100			; l early renders (R_EARLY, r_main.s)
RT_EWAIT	= 104			; l early plannings that ended before the previous render's commit
RT_DECMISS	= 124			; l gfx_decode answers "not in the store" (both sets; the tile is
					;   drawn transparent). Nonzero = the content set lacks a tile the
					;   game showed: m2run.py m2check and m2play.py fail on it (T7)
RT_SIZE		= 128

; Per-render record (ring at MAP_R_LOG, MAP_RLOG_N records). Who fills what: T2 the times,
; frames, blocks and segments; T3 the pieces, objects, tile and composed-cache fields and the
; world/HUD words; T1 the playfield fields and the cell-cache fields.
RL_TAG		= 0			; l render tag
RL_TICK		= 4			; l
RL_FSNAP	= 8			; l ST_FRAMES at the snapshot
RL_FDONE	= 12			; l ST_FRAMES when its done tag was seen (0: not yet)
RL_FSHOWN	= 16			; l ST_FRAMES of its commit (0: not shown yet)
RL_FECCK	= 20			; l front-end CPU: snapshot + planning + chain writing (CCK)
RL_DECCCK	= 24			; l CPU in gfx_decode for sprite tiles (CCK)
RL_CELLCCK	= 28			; l CPU composing cells (decode + c2p + overlay + banks) (CCK)
RL_BLTCCK	= 32			; l blitter-phase CCK of its chain: each frame's whole phase
					;   until the done tag is seen at a VERTB, so the idle rest
					;   of the chain's last frame is included (docs/perf3.md 2.1)
RL_BLOCKS	= 36			; w chain blocks (direct mode: blits)
RL_SEGS		= 38			; w chain segments
RL_NPIECES	= 40			; w pieces in the snapshot
RL_NOBJ		= 42			; w world objects in the render
RL_NOBJDRAWN	= 44			; w world objects drawn
RL_NHUDDRAWN	= 46			; w HUD strips drawn
RL_TACC		= 48			; w tile-cache accesses
RL_TMISS	= 50			; w tile-cache misses
RL_OACC		= 52			; w composed-object cache accesses
RL_OMISS	= 54			; w composed-object cache misses
RL_CACC		= 56			; w cell-cache accesses
RL_CMISS	= 58			; w cell-cache misses
RL_SRC		= 60			; w SNS_*
RL_FLAGS	= 62			; w SNF_*
RL_WDRAW	= 64			; l world draw words
RL_WREST	= 68			; l world restore words
RL_HDRAW	= 72			; l HUD draw words
RL_HREST	= 76			; l HUD restore words
RL_NCLEAN	= 80			; w cells blitted into the clean background
RL_NCOLS	= 82			; w column copies into the buffer
RL_NCCOPY	= 84			; w cell copies into the buffer
RL_NCOMP	= 86			; w pieces composed into the composed cache
RL_PFWORDS	= 88			; l playfield copy words (columns + cells into the buffer)
RL_COMPWORDS	= 92			; l composition words
RL_WORDS	= 96			; l all blit words (blit.s counts them)
RL_BUF		= 100			; w target buffer
; R_PHASES = 1 only (diagnostic builds, r_main.s): the time of each call of the render in CCK,
; without the VERTB handlers that nested inside it; bit 31 (RL_PHTAIL: bit 15) is set when a
; logic tick ended during the call. Zero in every other build.
RL_PHTAIL	= 102			; w display list, export slot, bq_end, bq_submit (at most $7fff)
RL_PHSSNAP	= 104			; l spr_snap
RL_PHPSNAP	= 108			; l pf_snap
RL_PHPPREP	= 112			; l pf_prepare
RL_PHSPREP	= 116			; l spr_prepare
RL_PHPEMIT	= 120			; l pf_emit
RL_PHSEMIT	= 124			; l spr_emit
RL_SIZE		= 128

; ========================================================================== status block v3
; At STATUS ($1FF000, fixed: the harness reads it there). Layout version 3 = M1's version 2
; (docs/hal.md section 4) plus: +$10 = address of r_export, +$14 = 0, and +$E0-+$FC.
	M2_EQU	STATUS,MAP_STATUS
	M2_EQU	ST_MAGIC,$00		; 'MUG1'
	M2_EQU	ST_FRAMES,$04		; VERTB count since the HAL enabled it
	M2_EQU	ST_VBL,$08		; game vblank bodies started since the reset entry
	M2_EQU	ST_TICKS,$0C		; logic ticks completed
	M2_EQU	ST_CRASH,$18
	M2_EQU	ST_RCOUNT,$40
	M2_EQU	ST_HALT_AT,$50
	M2_EQU	ST_HALTED,$54
	M2_EQU	ST_ATTN,$58
	M2_EQU	ST_OVERRUN,$7C
	M2_EQU	ST_FLAGS,$8C
	M2_EQU	ST_VERSION,$9C
	M2_EQU	ST_RING,$100
ST_EXPORT	= $10			; l address of r_export (was the M1 BG shadow)
ST_ZERO14	= $14			; l 0 (was the M1 BG scroll export)
ST_RSTART	= $E0			; l renders started
ST_RDONE	= $E4			; l renders completed (done tag seen)
ST_RBLOCKS	= $E8			; l chain blocks of completed renders (cumulative)
ST_RBLT		= $EC			; l blitter-phase CCK of the last complete frame (max: RT_BLTMAX)
ST_RFE		= $F0			; l front-end CCK of the last render (max: RT_FEMAX)
ST_RSHOWN	= $F4			; l tag of the displayed render (= r_export cur tag)
ST_RMODE	= $F8			; l scheduler mode (RMODE_*)
ST_RMISS	= $FC			; l r_mode_miss: snapshots with SNF_MODEMISS
; v3 additions by T2 (hal.s defines them too; T6 added them here for the checkers):
	M2_EQU	ST_FMEM,$FC0		; 'FMEM', w ranges, w headers, 6 x (lower.l, upper.l): fast RAM
					;   exec listed at boot (M2 does not use it)
	M2_EQU	ST_AOVR,$FF8		; l replay builds: Amiga-only overruns (VERTBs whose body the
					;   arcade ran while its loop waited, owed because the Amiga's
					;   loop was busy). Free-running builds: ST_OVERRUN (+$7C)
	M2_EQU	ST_ROVR,$FFC		; l VERTBs that found the next tick released while the main
					;   thread was still in r_tickend (ticks the renderer delayed)
; The tick ring at ST_RING has 236 records in layout v3 (count at +$44; never assume 240).
ST_VERSION_M2	= 3
RMODE_SEQ	= 0			; sequential: blitter off during the tick (the M2 baseline)
RMODE_OVERLAP	= 1			; overlap with the CIA-B deadline (playable build)
RMODE_FREE	= 2			; no BLTEN pause (fast-RAM profiles, 15.3)
RMODE_DIRECT	= $80			; flag: blits are CPU-driven (bq direct mode: stubs, tests)

; ========================================================================== shown buffer, copper
; Display list (section 5), one per buffer, at MAP_COP_LIST_A / MAP_COP_LIST_B:
;   MOVE DMACON,BLTEN clear; MOVE INTREQ,shown bit; <pf_header>; MOVE COPJMP2.
; The shown-buffer bit must stay among the first two instructions. The VERTB path reads
; INTREQR late (after the body), never as the handler's first instruction.
R_SHOWN_BIT	= 4			; INTREQ COPER, interrupt disabled: set by list B, cleared by A
					;   (T6: was 11 = RBF, which a serial device can set; COPER has
					;   no hardware source. Test it with the btst form of r_main.s:
					;   btst #R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(An).)
R_SHOWN_SET	= $8000|(1<<R_SHOWN_BIT)
R_SHOWN_CLR	= 1<<R_SHOWN_BIT
; Early planning (r_main.s header). R_EARLY = 1 (default): the next render's snapshot and planning
; start when the pending render's chain has ended; 0: at the first tick end after its commit.
; The chain's end raises INTREQ bit R_WAKE_BIT after its COP1LC move: bq_end appends the copper
; instruction in R_WAKE_INS (0: none; bq_init clears it, r_init sets it in chain mode). With the
; HAL the bit's level-1 interrupt is on: hal_soft passes it to r_wake, and it ends the STOP wait.
	ifnd	R_EARLY
R_EARLY	= 1
	endc
; R_EP: early planning built, the one switch of hal.s and r_main.s (from r_main.s): it needs
; the suspended planning (an early planning must never delay a tick). R_YIELD = 0 (or
; R_EARLY = 0) builds the old schedule: no r_early in the STOP wait, no INTREQR test in hal_soft.
	ifnd	R_YIELD
R_YIELD		= 1			; suspend a tick-end planning when the next tick is released
	endc
	ifne	R_EARLY
	ifne	R_YIELD
R_EP	= 1
	else
R_EP	= 0
	endc
	else
R_EP	= 0
	endc
; M7 C1 (hal.s: --define M7O_C1=n builds its stages S1..Sn; m2.py's default in the playable build: 5): the stages' switches, only where
; early planning is built (a build without it, such as the no-yield trace build, has nothing for C1 to act on).
	ifd	M7O_C1
	ifne	R_EP
C1_S1	= 1
	ifge	M7O_C1-2
C1_S2	= 1
	endc
	ifge	M7O_C1-3
C1_S3	= 1
	endc
	ifge	M7O_C1-4
C1_S4	= 1
	endc
	endc
	endc
; M3 S3 switch (m3s3i2a): M3_DEBUGPAL = 1 (the default in this step): the M2 debug palette ($RGF, section
; display) and the pen-mode checks; every build byte-identical to S3's baseline B1. m2.py --define
; M3_DEBUGPAL=0: the game's colours (tools/verify/m2accept.py --rgb builds it).
	ifnd	M3_DEBUGPAL
M3_DEBUGPAL	= 1
	endc
; Palette list of a buffer (MAP_COP_PAL_A: BUF_A, MAP_COP_PAL_B: BUF_B; 2,176 b each), M3_DEBUGPAL = 0 (m3s3i3).
; 8 groups (AGA colours 32k-32k+31 = pal2bank banks 2k, 2k+1). A group: MOVE BPLCON3 (bank k, LOCT 0), 32 MOVE
; COLORxx (high nibbles), MOVE BPLCON3 (LOCT 1), 32 MOVE COLORxx (low nibbles): colour v has its hi word at the
; group's PL_COL + (v & 31) * 4 and its lo word PL_PASS further (r_main.s r_pal). Groups 1-6 end with a link (MOVE
; COP1LCL = the next group to load or the exit, MOVE COPJMP1); group 0 has none (the block has no room for it) and
; runs on into group 1; group 7 runs on into the exit (PL_EXIT: MOVE COP1LCH, MOVE COP1LCL, MOVE COPJMP1: back into
; the display list, r_ljmp). Group 0 starts at 0, group k >= 1 at k * PL_GRP - (PL_GRP - PL_LINK).
PL_BANK		= 4+32*4		; 132: one pass of a group
PL_PASS		= PL_BANK		; from a colour's hi word to its lo word
PL_COL		= 4+2			; the first colour move's data word in a pass
PL_LINK		= 2*PL_BANK		; 264: a group's link
PL_GRP		= PL_LINK+8		; 272
PL_EXIT		= 8*PL_GRP-16		; 2,160
PL_SIZE		= PL_EXIT+16		; 2,176 = MAP_COP_PAL_A_SIZE (12 b exit, 4 b spare)
PL_ENDLINE	= 12			; a frame's loads end above this beam line (hal.s's stripe waits for it)
	ifnd	M3_PLMEAS
M3_PLMEAS	= 0			; 1 (with M2_STRIPE): measurement build, the handler notes the loads' end line
	endc
; M3 S1 profile switch (m3s1g): the bank allocator r_alloc on fast builds only (m2.py --profile fast
; defines FASTPROF); chip builds keep HEAD's colours. m2.py --define M3_ALLOC=0|1 forces either.
	ifnd	M3_ALLOC
	ifd	FASTPROF
M3_ALLOC	= 1			; r_alloc writes each snapshot's pal2bank
	else
	ifeq	M3_DEBUGPAL
M3_ALLOC	= 1			; M3 S3: the game's colours need r_alloc's banks on chip builds too
	else
M3_ALLOC	= 0			; each snapshot's pal2bank is a copy of RV_P2BG (identity)
	endc
	endc
	endc
	ifnd	M3_P2BPERM
M3_P2BPERM	= 0			; M3 S1 test only: N > 0 rotates pal2bank's sprite row every N snapshots
	endc
R_WAKE_BIT	= 0			; INTREQ TBE (level 1): no hardware source while nothing
	;   writes SERDAT
R_WAKE_SET	= $8000|(1<<R_WAKE_BIT)
R_WAKE_CLR	= 1<<R_WAKE_BIT
R_WAKE_INS	= MAP_R_DONE+4		; l the chain end's extra copper instruction (copper page)
COP_WAITBLT	= $00010000		; WAIT $0001,$0000: blitter finished, no beam condition
COP_END		= $fffffffe		; WAIT $FFFF,$FFFE: wait forever
COP_DEADLINE_V	= 312			; the WAIT before the self-swap's MOVE COP1LCL must be met by
COP_DEADLINE_H	= $dc			;   line 312, hpos $DC (measured, step 1)
PF_HEADER_MAX	= 1000			; bytes pf_header may write into a 1 KB display list
R_TAGMASK	= $ffff			; r_done (MAP_R_DONE) holds the low word of the render's
					;   sequence id = SN_INDEX + 1, never 0 (127 where the low word is 0) (T2: not the tag; replay
					;   builds can take two snapshots in one vbl). MAP_R_DONE + 2:
					;   T2's segment marker word

; ========================================================================== buffer view (T1)
; pf_view returns one per bitmap. All three bitmaps share one world origin (BV_ORGX), so the
; same world position differs between views only by BV_BASE; a rebase rebases all three and
; marks both display buffers BVF_REBASED.
BV_BASE		= 0			; l address of bitmap x 0, line 0, plane 0 (start + slack)
BV_ORGX		= 4			; l world X of bitmap x 0 (multiple of 16)
BV_WX		= 8			; l world X of window pixel 0 for the render being planned
BV_Y		= 12			; w bitmap line of window line 0 (0-16)
BV_ID		= 14			; w PV_A, PV_B, PV_CLEAN
BV_TAG		= 16			; l tag of the last render into this view (0: none)
BV_FLAGS	= 20			; w BVF_*
BV_SIZE		= 32
PV_A		= 0
PV_B		= 1
PV_CLEAN	= 2
BVF_REBASED	= $0001			; origin changed since this buffer's last render: all stale
; world X -> bitmap x = X - BV_ORGX; window pixel (x, y) of an object -> world X = x + BV_WX,
; bitmap line = y + BV_Y.

; ========================================================================== dirty list (T1 -> T3)
; pf_prepare's output for the target buffer: areas whose content changes in this render
; (columns entering since the buffer's last render, changed cells). The planner (4.5) redraws
; every object that meets them. Word-aligned rectangles in the view's bitmap coordinates.
PD_COUNT	= 0			; w entries
PD_FLAGS	= 2			; w PDF_*
PD_ENTRY	= 4			; first entry
PDE_X		= 0			; w bitmap word column (bitmap x asr 4), signed
PDE_Y		= 2			; w first bitmap line
PDE_W		= 4			; w width in words
PDE_H		= 6			; w lines
PDE_SIZE	= 8
PDF_ALL		= $0001			; everything is stale (rebase, scene build): redraw all

; ========================================================================== object descriptor
; bq_object's argument block (a0). Zero-initialised fields give the normal case (masks
; $FFFF / $0000, stride = W).
BO_SLOT		= 0			; l slot address of the first word to read (plane-0 row of
					;   the first line drawn; clipping adds to it)
BO_DST		= 4			; l destination word (plane-0 row of the first line)
BO_CSRC		= 8			; l C source, same layout: = BO_DST (screen) or the clean
					;   background at the same offset (combined restore and draw)
BO_W		= 12			; w source words per row W (the blits are W + 1 words wide)
BO_H		= 14			; w lines
BO_SHIFT	= 16			; w 0-15
BO_BANK		= 18			; w 0-15: constant bits of planes 4-7
BO_STRIDE	= 20			; w slot width in words (line stride 10 x stride); 0 = W
BO_FWM		= 22			; w A first-word mask (only with BOF_MASKS)
BO_LWM		= 24			; w A last-word mask (only with BOF_MASKS)
BO_FLAGS	= 26			; w BOF_*
BO_SIZE		= 32
BOF_MASKS	= $0001			; use BO_FWM / BO_LWM instead of $FFFF / $0000

; ========================================================================== gfx_decode flags
GFX_FLIPX	= $0001
GFX_FLIPY	= $0002
GFX_SET_SPR	= $0000			; sprite tile set
GFX_SET_TILE	= $0010			; tilemap tile set (layers 0 and 1 share it)
GFX_SET_MASK	= $0030

; ========================================================================== store directory
; Format MST1 version 2 (T5 writes it: tools/build/stores.py, whose docstring is the full
; specification; T3's gfx.s reads it). At MAP_STORE_DIR (start of S1). Per tile set: a page
; table of longs, one per 64 tile numbers (page address or 0 = absent); a page is 64 words of
; block index ($FFFF = absent; pages may overlap where both hold absent entries); the block
; table maps a block index to the block's address (0 = not loaded). A block is a ZX0 (v2)
; stream that decodes to one tile, 128 bytes, unflipped: 16 rows of 8 bytes, a byte per pair
; of pixels holding the pair's planes as bit pairs (bits 7-6 plane 2, 5-4 plane 0, 3-2 plane
; 3, 1-0 plane 1; left pixel in the higher bit). Version 1 held chunky bytes. Callers reduce the tile code first: sprite codes modulo 24,576,
; tilemap codes & $3FFF. Blank flags (SD_BLANK): bit (t & 7) of byte (t >> 3) set = sprite
; tile t is all pen 0 (blank sprite tiles are not stored; blank tilemap tiles are). The header
; has a 32-byte extension after SD_SIZE: +32/+34 block counts (sprite, tilemap), +36 content-set
; id (CRC-32), +40 block bytes, +44 directory end, +48 set name (16 bytes). (T6, from T5.)
SD_MAGIC	= 0			; l 'MST1'
SD_VERSION	= 4			; w SD_VERSION_V
SD_FLAGS	= 6			; w
SD_SPR_PAGES	= 8			; l sprite set: page table
SD_SPR_BLOCKS	= 12			; l sprite set: block table
SD_TILE_PAGES	= 16			; l tilemap set: page table
SD_TILE_BLOCKS	= 20			; l tilemap set: block table
SD_BLANK	= 24			; l blank-flag bits (normally MAP_BLANK), 1 bit per sprite tile
SD_SPR_NPAGES	= 28			; w
SD_TILE_NPAGES	= 30			; w
SD_SIZE		= 32
SD_MAGIC_V	= 'MST1'
SD_VERSION_V	= 2			; gfx_decode treats another version as "no store"

; ========================================================================== calls
; ---- r_ (T2: src/hal/r_main.s) -----------------------------------------------------------
; r_init     boot, once: after the payload's blobs are unpacked, before the game starts.
;            SR = $2700, DMAEN on. Initialises r_export, r_snap, r_stats and the ring, calls
;            bq_init, gfx_init, pf_init, spr_init (in this order), builds the display lists and
;            starts the copper. Replaces M1's bg_init.
; r_vertb    every VERTB, from the level-3 handler after the game's vblank body (SR = $2300).
;            The commit (keyed on the shown-buffer bit), the fallback snapshot, the overlap
;            start, long-tick handling. Replaces M1's bg_frame.
; r_tickend  in hal_tick_end, after the tick record and the flag store, before the STOP wait.
;            Entered with SR = $2300 (VERTB masked for the snapshot); T2 lowers the mask for
;            the planning, which a releasing body may suspend (r_yield, see "Planning reads
;            only the snapshot" above). The snapshot and planning, then BLTEN on.
; r_now      out d0.l = timestamp in CCK (ST_FRAMES x CCK_FRAME + line x 227 + hpos),
;            monotonic. Call with the VERTB interrupt masked (SR >= $2300).
; r_cpu      out d0.l = the render's CPU clock in CCK: r_now minus the time the planning spent
;            suspended (R_YIELD: the logic ticks that ran meanwhile), counted from the render's
;            start; nested interrupts count, as in RL_FECCK. Meaningful only inside a render
;            (snapshot and planning); the difference of two calls is the CPU time between them.
;            Call with SR >= $2300, as r_now. Modules time their parts with it (T6). The stub
;            and the standalone tests, which never suspend a planning, define it as r_now.
; HAL hooks: further symbols T2's hal.s (built with M2_BUILD) takes from r_main, so every
; r_main module, the stub included, defines them:
; r_halt     at the harness halt point, before the halted vbl's body (debug-halt builds;
;            SR = $2300): commit a render whose swap landed at this vblank, so a dump's export
;            matches the frame shown during the halt. Preserves every register.
; r_pact     a word (an address, not a call): non-zero while the tick-end planning runs on the
;            main thread and may be suspended. A VERTB handler whose body releases the next
;            tick then ends with `jmp r_yield` instead of its RTE.
; r_yield    entered in place of that RTE, with the planning's registers and the handler's
;            exception frame on the stack; it suspends the planning and returns from
;            r_tickend (the stub: never reached; an RTE).
; r_lev6     the level-6 (CIA-B) autovector handler: the overlap mode's deadline timer. Ends
;            with RTE and preserves every register.
; Render order inside r_main (8.3): snapshot: fill r_snap, spr_snap, pf_snap. Render into the
; back buffer: pf_view, bq_begin, pf_prepare (group 1: clean-background cells), spr_prepare
; (2: composition, 3: restores), pf_emit (4: column and cell copies), spr_emit (5: object draws,
; HUD last), display list (pf_header), bq_end (6: end and swap), bq_submit. Commit: export
; prev <- cur <- render, then pf_commit, spr_commit.
;
; ---- bq_ (T2: src/hal/blit.s) ------------------------------------------------------------
; Block list of one render. Chain mode: copper blocks (section 5); direct mode: CPU-driven
; blits executed at once (each call first waits for the previous blit; BLTEN is set by the
; call itself, because the display lists clear it every frame). Direct mode is not re-entrant:
; use bq_* from one context at a time.
; bq_init    d0.w = requested mode (BQ_DIRECT, BQ_CHAIN). Out: d0.w = mode in use.
; bq_begin   d0.w = chain buffer (0, 1). Starts a render's block list.
; bq_copy8   a0 = source, a1 = destination (both: plane-0 row of the first line of a
;            384-byte-line bitmap), d0.w = width in words (1-24), d1.w = lines (1-256).
;            AD copy over all 8 plane rows. Restores, column copies.
; bq_cell    a0 = cell (CELL format), a1 = destination word (plane-0 row of the top line). AD.
; bq_object  a0 = object descriptor (BO_*): the 8 per-plane blits of 4.3. Planes 0-3 ABCD
;            (A = mask row, B = plane row, C = BO_CSRC, D = BO_DST, minterm $CA), planes 4-7
;            ACD with BLTBDAT = bank bit (BLTCON1 with B shift 0 written first). Each W + 1 words
;            wide; source modulo 10 x stride - 2 (W + 1); destination modulo 384 - 2 (W + 1).
; bq_compose a0 = tile entry (TE format), a1 = slot destination (the word where the piece's
;            top-left lands, plane-0 row of its first line), d0.w = slot width in words. AD,
;            1 word x 80 rows, destination modulo 2 x width - 2.
; bq_composen a0 = list of d1.w pieces, each l tile entry, l slot destination (bq_compose's a0
;            and a1); d0.w = slot width in words. The blocks of one bq_compose per piece, in
;            list order, for one call's overhead.
; bq_copy8n  a0 = list of rectangles, a1 = its end; each l source, l destination, w width in
;            words, w lines (bq_copy8's arguments). The blocks of one bq_copy8 per rectangle.
; bq_objects a0 = list of d0.w object descriptors (BO_*, BO_SIZE apart). The blocks of one
;            bq_object per descriptor.
; bq_fill    a1 = destination, d0.w = value, d1.w = words (1-1024, contiguous). D-only.
; bq_end     a0 = display list to show after this render (0: none), d0.w = render tag (low 16
;            bits, written to MAP_R_DONE after the last blit). Ends the block list.
; bq_submit  hands the ended list to the copper (chain mode, T2's scheduler). Direct: no-op.
; bq_wait    direct mode: waits until the blitter is idle. Chain mode: no-op.
; Scheduler entry points (r_main -> blit, both T2; every blit module, the stub included,
; defines them; in direct mode there are no rounds: d0.l = 0, no-ops):
; bq_poll    if a round is parked at a segment end with calls queued, write the next round.
;            Out: d0.l = 1 if a round is ready to start, else 0. VERTB masked or main thread.
; bq_state   out d0.l = the round ready to start (its first block), 0: none.
; bq_parked  out d0.l = 1 if the chain is parked at a segment end with calls queued, else 0.
; bq_start   start the ready round: COP2LC = its first block, strobe COPJMP2 (the caller
;            guarantees the copper waits in the idle block and the beam is below the header).
; bq_arm     arm the ready round without a strobe (COP2LC only; the next display list's
;            COPJMP2 enters it). bq_start and bq_arm preserve every register.
BQ_DIRECT	= 0
BQ_CHAIN	= 1
;
; ---- pf_ (T1: src/hal/pf.s) --------------------------------------------------------------
; pf_init    once, from r_init: bitmaps, clean background, cell cache, views, debug palette.
; pf_view    d0.w = PV_A, PV_B, PV_CLEAN. Out: a0 = view (BV_*).
; pf_snap    a0 = r_snap (scroll filled): copies both VRAM layers into the shadow set SN_LIST
;            (MAP_VSHADOW_0..2) and sets SN_FGVRAM / SN_BGVRAM and SNF_MODEMISS, SNF_SCENE,
;            SNF_FGYOFF. The window diff against the clean background runs in pf_prepare,
;            against the shadow (so the planning may run after the next tick started; T1).
; pf_prepare a0 = r_snap, a1 = target view. Emits group 1 (cells and new columns into the
;            clean background). Out: a2 = the target buffer's dirty list (PD_*). Reads
;            EX_PAL2BANK (FG and BG entries); if they changed since the previous render it
;            redraws the whole playfield (PDF_ALL). (T6, from T1.)
; pf_emit    a0 = r_snap, a1 = target view. Emits group 4 (column and cell copies into the
;            buffer; the buffer is then exact over every word column the window touches).
; pf_header  a0 = output in a display list, a1 = target view. Writes the display header moves
;            (BPLCON0-4, FMODE, DIW/DDF, modulos, BPLCON1, 8 plane pointers; at most
;            PF_HEADER_MAX bytes). Out: a0 = after the last move.
; pf_commit  a1 = view of the buffer now shown (r_vertb, at the commit).
;
; ---- spr_ (T3: src/hal/spr.s) ------------------------------------------------------------
; spr_init   once, from r_init.
; spr_snap   a0 = r_snap (TAG, TICK, SRC, PIECES set; PIECES has room for MAP_PIECE_MAX
;            entries). Fills the normalised piece list and SN_NPIECES, sets SNF_KEPT. Tick
;            end: records of tick T + entries 0-49 and 350-1023 of MAP_SPRBUF; VERTB: entries
;            0-1023 of MAP_SPRBUF. Every field masked to 8 bits; zero, off-window and blank
;            pieces skipped.
; spr_prepare a0 = r_snap, a1 = target view, a2 = dirty list (from pf_prepare). Plans the
;            render (minimal planner, 4.5); emits group 2 (composition) and group 3 (restores).
; spr_emit   a0 = r_snap, a1 = target view. Emits group 5 (object draws, HUD last).
; spr_commit a1 = view of the buffer now shown.
;
; ---- gfx_ (T3: src/hal/gfx.s; gfx_decode is shared with T1) --------------------------------
; gfx_init   once, from r_init.
; gfx_decode a0 = destination (TE format, 160 bytes), d0.w = tile number, d1.w = GFX_* (flip
;            x, flip y, tile set). Out: d0.l = 0 decoded, -1 tile not in the store (the
;            destination is then cleared: transparent).

; ========================================================================== macros
; CMOVE reg,value,An: write the copper move "reg = value" at (An)+.
CMOVE	macro
	move.l	#((\1)<<16)|((\2)&$ffff),(\3)+
	endm
; CWAIT line,hpos,An: write a copper WAIT for beam (line & 255, hpos) at (An)+ (lines >= 256:
; wait for 255 first, then line & 255).
CWAIT	macro
	move.l	#((((\1)&$ff)<<24)|(((\2)&$fe)<<16)|$0001fffe),(\3)+
	endm
; BEAM_LINE Dn,Dm,An: Dn.l = beam line (0-312), read twice until both reads agree on the line
; (a single read tears across lines 255/256 and 312/0). An = CUSTOM. Trashes Dm.
BEAM_LINE	macro
.r\@:	move.l	VPOSR(\3),\1
	move.l	VPOSR(\3),\2
	eor.l	\1,\2
	and.l	#$0001ff00,\2
	bne.s	.r\@
	lsr.l	#8,\1
	and.l	#$1ff,\1
	endm
; BQ_WAITBLT An: wait until the blitter is idle, setting BLTEN while waiting (a display list
; may clear it meanwhile). An = CUSTOM. Direct mode only.
BQ_WAITBLT	macro
.w\@:	move.w	#DMAF_SETCLR|DMAF_BLTEN,DMACON(\1)
	tst.b	DMACONR(\1)
	btst	#DMAB_BBUSY-8,DMACONR(\1)
	bne.s	.w\@
	endm

; ========================================================================== consistency
	ifne	PC_SIZE-MAP_PIECE_SIZE
	fail	"m2api.i: PC_SIZE differs from the map's MAP_PIECE_SIZE"
	endc
	ifne	RL_SIZE-MAP_RLOG_SIZE
	fail	"m2api.i: RL_SIZE differs from the map's MAP_RLOG_SIZE"
	endc
	ifgt	EX_SIZE-MAP_R_EXPORT_SIZE
	fail	"m2api.i: r_export does not fit MAP_R_EXPORT"
	endc
	ifgt	SN_SIZE-MAP_R_SNAP_SIZE
	fail	"m2api.i: r_snap does not fit MAP_R_SNAP"
	endc
	ifgt	RT_SIZE-MAP_R_STATS_SIZE
	fail	"m2api.i: r_stats does not fit MAP_R_STATS"
	endc
	ifne	MAP_TE_SIZE-16*TE_LINE
	fail	"m2api.i: tile entry size differs from the map"
	endc
	ifne	MAP_CELL_SIZE-2*CELL_ROWS
	fail	"m2api.i: cell size differs from the map"
	endc
	ifne	(ES_SIZE-48)|(EX_PREV-EX_CUR-ES_SIZE)
	fail	"m2api.i: export slot layout"
	endc

	endc	; M2API_I
