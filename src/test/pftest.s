; Mug Smashers Amiga - M2 playfield display test (A1200, AGA): spike D of step 1 and T1's
; acceptance test of src/hal/pf.s. Build and run: tools/amiga/pftest.py (it generates the data
; file into build/m2/t1/... or build/m2s1/display/). Holds no game data: the synthetic pictures
; are pseudo-random; the real-data runs read ROM-derived tiles and VRAM images from the data
; file under build/.
;
; Two modes (assembly switch PFT_PF):
;   PFT_PF = 0  step-1 spike D: the payload's own display code draws a world-coordinate pattern
;               with the CPU (pftest.py explore and run --spike). Assemble:
;                 vasmm68k_mot -Fbin -m68020 -I <data dir> -o pftest.bin src/test/pftest.s
;   PFT_PF = 1  the real playfield module: every state is a snapshot (VRAM images or a
;               procedural VRAM, the four scroll words) that the payload renders with pf_snap,
;               pf_view, pf_prepare, pf_emit and pf_header, using the blit stub in direct mode
;               and a test tile decoder (gfx_decode over a pre-decoded tile store in the data
;               file). Assemble with -DPFT_PF=1 -I <data dir> -I build/m2/t1/gen -I src/hal -I .
;   PFT_PF = 1, PFT_BENCH = 1: microbenchmarks instead of the state run (pftest.py bench).
; Planted faults for the self-test (PFT_PLANT): 1 = plane pointers without the "- 1" of the
; pointer formula (8 bytes too far when x is a multiple of 64); 2 = one BG cell of the VRAM
; shadow changed after pf_snap in the state the data file names (the renderer then shows a
; stale cell); 3 = every new pal2bank table also written into pf's own copy (PFV_P2B) before
; pf_snap, so pf cannot see the change (the clean background keeps the old banks).
;
; Spike mode (step 1, unchanged): the pattern is defined in world coordinates, independent of
; the memory layout. World pixel (X, line L) of buffer b: plane p bit = bit (15 - (X & 15)) of
;   H(w, k) = R[(k + 37 w + 2048 b) & 4095] XOR S(w),  w = X >> 4 (floor), k = 8 L + p,
;   S(w) = high 16 bits of the low 32 bits of w * $9E3779B1, R = 4096 random words (data file).
; A state = world scroll WX (first displayed world pixel), Y (first displayed bitmap line,
; 0-16), drawn into buffer b = state index & 1. Each buffer has a world origin O (multiple of
; 16); its bitmap x = WX - O. If x leaves [XMIN, XMAX] (the slack limits), the buffer is
; rebased: O = WX & -16, all columns invalid. Only the window's columns that the buffer does
; not hold are drawn (CPU, 2048 words each); a column write invalidates the columns that share
; its residue mod 24 (the shear aliases). Display list of the state:
;   plane p pointer = base + 8 * ((x - 1) asr 6) + 384 Y + 48 p,  d = (-x) & 63,
;   BPLCON1 = (d & 15) * $11 + ((d >> 4) & 3) * $4400.
;
; Both modes: state order: wait until the other buffer is shown (INTREQR bit at VERTB), draw,
; build the list, build the chain [WAIT L][MOVE COP1LCL = list][WAIT end] and commit it in a
; beam window [Lmin, Lmax): mode 0 = write COP2LC and strobe COPJMP2 (shown from the next
; frame), mode 1 = write COP2LC only (the next frame's list jumps there; shown one frame
; later). Border and frame id: the VERTB handler clears BRDRBLNK and sets COLOR00 = VERTB count
; & $FFF, so lines 0-49 show the frame number in the top border; the display list sets
; BRDRBLNK and COLOR00 = pen 0's colour at line 50 (pf mode: pf_header under M2_STRIPE = 1).
; Debug palette: colour v = 12-bit $RGF with R = v >> 4, G = v & 15 (never black).
;
; Status block at $1FF000:
;   +$00 'PFT1' (spike) / 'PFT2' (pf) / 'PFT3' (bench)  +$04 l VERTB count  +$08 l phase
;   (1 bench, 2 states running, 3 done)  +$0C l state being processed  +$10 l number of states
;   +$14 l shown-bit wait timeouts  +$18 l rebases (spike)  +$1C l DDFSTRT<<24 | DDFSTOP<<16 |
;   FMODE<<8 | PTRADJ  +$20 l modulo  +$24 l origin A  +$28 l origin B  +$2C l SLOG  +$30 l VLOG
;   +$34 l R table address (spike) / data header (pf)  +$38 l SLOG entry size
;   +$40.. spike: DMA bench (see bench); bench mode: results (see pftb_*)
; SLOG (32 bytes per state in spike mode, 64 in pf mode), index state & 2047:
;   +0 l VERTB count at commit, +4 l beam at commit, +8 l x, +12 l origin, +16 l plane-0
;   pointer, +20 w BPLCON1, +22 w columns drawn (spike) / Y (pf), +24 w flags (bit 0 rebased
;   (spike) / full redraw (pf), bit 1 flip lost: list forced by the CPU), +26 w buffer, +28 l
;   beam when drawing ended; pf mode also: +32 w cells into the clean background, +34 w column
;   copies, +36 w cell copies, +38 w cell-cache misses, +40 w accesses, +42 w dirty-list
;   entries, +44 l compose CCK, +48 l render CCK (pf_view to bq_end), +52 l pf_snap CCK,
;   +56 l world X, +60 l copy words.
; VLOG (8 bytes per VERTB, index count & 8191): w count, w INTREQR at handler entry (bit 15
;   set: the CPU was in STOP), l VPOSR:VHPOSR at handler entry (just before that read).
;
; Data file pftest_data.bin
;   spike: +0 'PFTD' +4 l states +8 l offset of the state table +12 l offset of R (6144 words:
;   R[0..4095] then R[0..2047] again); state (16 bytes): l WX, w Y, w L (0 = no wait), w Lh
;   (wait hpos), w Lmin, w Lmax, b mode, b hold (frames)
;   pf: header (PH_*) + blob table (offset, length, destination) + blobs, copied at start;
;   state (PS_*, 48 bytes), poke (8 bytes: b layer (0 FG, 1 BG), b row, b column, b 0, l raw).

	machine	68020

	ifnd	PFT_PF
PFT_PF		= 0
	endc
	ifnd	PFT_BENCH
PFT_BENCH	= 0
	endc
	ifnd	PFT_PLANT
PFT_PLANT	= 0
	endc
	ifnd	PFT_GFXSTUB
PFT_GFXSTUB	= 0			; 1: the T0 stub gfx_decode (every tile "not in the store")
	endc
	ifnd	DDFSTRT_V
DDFSTRT_V	= $18
	endc
	ifnd	DDFSTOP_V
DDFSTOP_V	= $a0
	endc
	ifnd	BPLMOD_V
BPLMOD_V	= 336
	endc
	ifnd	FMODE_V
FMODE_V		= 3
	endc
	ifnd	PTRADJ
PTRADJ		= 0			; probe only: added to every plane pointer
	endc
	ifnd	BENCH
BENCH		= 1
	endc

LOADADDR	= $100800
STATUS		= $1FF000
LIST_A		= $175000
LIST_B		= $175400
CHAIN0		= $175800
CHAIN1		= $175C00
CHAINIDLE	= $176000

	ifeq	PFT_PF
; ------------------------------------------------------------------ spike-mode constants
SLOG		= $1D0000
SLOGSZ		= 32
VLOG		= $1E0000
BUF_A		= $141000
BUF_B		= $15B000
BMSIZE		= 106496
SLACK		= 4096
BENCHDST	= $1A0000
XMIN		= -32767
XMAX		= 32832
COL0		= $00f			; debug colour of pen 0
BD_BASE		= 0			; l bitmap start + SLACK
BD_ORG		= 4			; l world origin
BD_LIST		= 8			; l display list
BD_OWN		= 12			; 24 l: world column held per residue class mod 24
BD_SIZE		= 12+96
ST_WX		= 0
ST_Y		= 4
CS_L		= 6			; commit fields of a state
CS_LH		= 8
CS_LMIN		= 10
CS_LMAX		= 12
CS_MODE		= 14
CS_HOLD		= 15
CS_SIZE		= 16
PFT_SHOWN_BIT	= 11			; spike D's own lists use INTREQ bit 11
	else
; ------------------------------------------------------------------ pf-mode constants
	ifeq	PFT_BENCH
M2_STRIPE	= 1			; pf_header ends with the frame-stripe restore
	else
M2_STRIPE	= 0			; bench: the header as in the game (no stripe, no WAIT)
	endc
	include	"m2api.i"
PFT_SHOWN_BIT	= R_SHOWN_BIT		; pf mode: the API's shown-buffer bit (T6: COPER, was 11)
SLOG		= $1D0000		; 64 bytes per state, 2048 states
SLOGSZ		= 64
VLOG		= $1C0000		; 8 bytes per VERTB, 8192
; data header
PH_MAGIC	= 0			; 'PFTE'
PH_NSTATES	= 4
PH_KIND		= 8			; 0 procedural VRAM, 1 VRAM images
PH_STATES	= 12			; destination addresses (after the copy)
PH_TILETAB	= 16			; 16384 w: tile -> tile-store entry ($FFFF: not in the store)
PH_TESTORE	= 20			; tile entries, MAP_TE_SIZE each, unflipped
PH_COMBOF	= 24			; FG combination table (raw VRAM longs)
PH_COMBOB	= 28			; BG combination table
PH_POKES	= 32			; poke entries
PH_IMAGES	= 36			; VRAM images: FG 4 KB then BG 4 KB
PH_PLANT	= 40			; state of planted fault 2 (-1: none)
PH_NBLOBS	= 44
PH_P2B		= 48			; pal2bank tables (32 bytes each: FG 0-15, BG 16-31), 0: none
PH_BLOBS	= 64			; n x (l offset, l length, l destination)
; state
PS_BGX		= 0			; w effective scroll (9 bits)
PS_BGY		= 2
PS_FGX		= 4
PS_FGY		= 6
PS_GEN0		= 8			; l BG world column of the window start (procedural) / image
PS_GEN1		= 12			; l FG world column of the window start (procedural)
CS_L		= 16			; w chain WAIT line (0 = none)
CS_LH		= 18			; w its hpos
CS_LMIN		= 20			; w commit window
CS_LMAX		= 22
CS_MODE		= 24			; b 0 strobe, 1 header
CS_HOLD		= 25			; b frames
PS_NCB		= 26			; w BG combinations in use
PS_NCF		= 28			; w FG combinations
PS_NPOKE	= 30			; w pokes after the VRAM update
PS_POKE		= 32			; l first poke
PS_P2B		= 36			; w pal2bank table (index into PH_P2B), copied to r_export
CS_SIZE		= 48
	endc

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
start:
	lea	$dff000,a6
	move.w	#$7fff,$9a(a6)
	move.w	#$7fff,$9c(a6)
	move.w	#$7fff,$96(a6)
	lea	STATUS,a5
	ifne	PFT_PF
	bsr	pft_copyblobs		; first: the blobs may overlap the renderer's regions
	endc
	move.l	a5,a0
	move.w	#256/4-1,d0
.cs:	clr.l	(a0)+
	dbf	d0,.cs
	ifeq	PFT_PF
	move.l	#'PFT1',(a5)
	else
	ifne	PFT_BENCH
	move.l	#'PFT3',(a5)
	else
	move.l	#'PFT2',(a5)
	endc
	endc
	move.l	#SLOG,$2c(a5)
	move.l	#VLOG,$30(a5)
	move.l	#SLOGSZ,$38(a5)
	move.l	#(DDFSTRT_V<<24)|(DDFSTOP_V<<16)|(FMODE_V<<8)|(PTRADJ&$ff),$1c(a5)
	move.l	#BPLMOD_V,$20(a5)
	ifeq	PFT_PF
	lea	pft_data,a4
	move.l	4(a4),$10(a5)
	move.l	12(a4),d0
	lea	(a4,d0.l),a0
	move.l	a0,rtab_ptr
	move.l	a0,$34(a5)
	else
	lea	pft_data,a4
	move.l	PH_NSTATES(a4),$10(a5)
	move.l	a4,$34(a5)
	endc
	; clear the logs (SLOG and VLOG)
	lea	SLOG,a0
	move.l	#SLOGSZ*2048/4-1,d0
.cl:	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.cl
	lea	VLOG,a0
	move.l	#8*8192/4-1,d0
.cv:	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.cv
	ifeq	PFT_PF
	lea	BUF_A,a0
	move.l	#2*BMSIZE/4-1,d0
.cb:	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.cb
	bsr	set_palette
	else
	move.w	#$8000|$0200|$0040,$96(a6)	; DMAEN, BLTEN: the blit stub needs them
	bsr	pft_setup
	ifne	PFT_BENCH
	bra	pftb_main
	endc
	endc
	move.l	#$fffffffe,CHAINIDLE
	ifne	PFT_PF
	move.l	#vbl_irq,$6c.w		; pf mode: frames are counted from here on (r_now)
	move.w	#$7fff,$9c(a6)
	move.w	#$c020,$9a(a6)
	move.w	#$2000,sr
	endc
	; state 0 into buffer A, shown first
	moveq	#0,d7
	bsr	do_state
	ifne	PFT_PF
	move.w	#$2700,sr
	endc
	move.l	#LIST_A,$80(a6)		; COP1LC (high word $0017 for every list and chain)
	move.l	#CHAINIDLE,$84(a6)	; COP2LC
	move.w	#0,$2e(a6)		; COPCON
	move.w	d0,$88(a6)		; COPJMP1
	move.w	#$8000|$0200|$0100|$0080|$0040,$96(a6)	; DMAEN BPLEN COPEN BLTEN
	ifeq	PFT_PF
	ifne	BENCH
	bsr	bench
	endc
	endc
	move.l	#vbl_irq,$6c.w
	move.w	#$7fff,$9c(a6)
	move.w	#$c020,$9a(a6)		; INTEN | VERTB
	move.l	#2,8(a5)
	move.w	#$2000,sr
	moveq	#1,d7
.loop:	cmp.l	$10(a5),d7
	bhs.w	.done
	move.l	d7,$0c(a5)
	; a render into buffer b may start only when the other buffer is shown
	move.w	d7,d0
	and.w	#1,d0
	eor.w	#1,d0
	move.l	4(a5),d1
	addq.l	#8,d1
.ws:	cmp.w	shown(pc),d0
	beq.s	.go
	cmp.l	4(a5),d1
	bhi.s	.ws
	; the previous state's flip did not happen within 8 frames: count it, flag it (SLOG
	; flags bit 1) and select its list by a CPU write of COP1LC (shown from the next frame)
	addq.l	#1,$14(a5)
	lea	SLOG,a0
	move.l	d7,d1
	subq.l	#1,d1
	and.l	#2047,d1
	mulu.l	#SLOGSZ,d1
	or.w	#2,24(a0,d1.l)
	move.l	#LIST_A,d1
	tst.w	d0
	beq.s	.f0
	move.l	#LIST_B,d1
.f0:	move.l	d1,$dff080
	move.l	4(a5),d1
	addq.l	#8,d1
.ws2:	cmp.w	shown(pc),d0
	beq.s	.go
	cmp.l	4(a5),d1
	bhi.s	.ws2
.go:
	ifne	PFT_PF
	bsr	pf_view			; d0 = buffer of the previous state, now on screen:
	move.l	a0,a1			; its render is complete
	bsr	pf_commit
	endc
	bsr	do_state
	bsr	commit			; d0 = VERTB count at which the next state may start
.wh:	move.w	#$2700,sr		; sleep (STOP) until then, as the M2 HAL will
	cmp.l	4(a5),d0
	bls.s	.whd
	st	in_stop
	stop	#$2000
	bra.s	.wh
.whd:	move.w	#$2000,sr
	addq.l	#1,d7
	bra.w	.loop
.done:	move.l	#3,8(a5)
.idle:	stop	#$2000
	bra.s	.idle

; ------------------------------------------------------------------ VERTB
vbl_irq:
	movem.l	d0-d2/a0/a5-a6,-(sp)
	lea	$dff000,a6
	move.l	$04(a6),d1		; beam at entry
	move.w	$1e(a6),d0		; INTREQR (bit 11 = shown buffer)
	tst.b	in_stop
	beq.s	.ns
	bset	#15,d0			; logged: the CPU was in STOP
	sf	in_stop
.ns:	lea	STATUS,a5
	addq.l	#1,4(a5)
	move.l	4(a5),d2
	move.w	#$0c00,$106(a6)		; BPLCON3: border visible, bank 0, LOCT 0
	move.w	d2,-(sp)
	and.w	#$0fff,(sp)
	move.w	(sp)+,$180(a6)		; COLOR00 = frame number (top border, lines 0-49)
	clr.w	shown
	btst	#PFT_SHOWN_BIT,d0	; spike mode: 11 (its own lists), pf mode: R_SHOWN_BIT
	beq.s	.a
	move.w	#1,shown
.a:	and.l	#8191,d2
	lea	VLOG,a0
	lea	(a0,d2.l*8),a0
	move.w	6(a5),(a0)+
	move.w	d0,(a0)+
	move.l	d1,(a0)
	move.w	#$0020,$9c(a6)
	move.w	#$0020,$9c(a6)
	movem.l	(sp)+,d0-d2/a0/a5-a6
	rte

; d7 = state index -> a3 = its state entry
state_addr:
	move.l	d0,-(sp)
	ifeq	PFT_PF
	lea	pft_data,a3
	add.l	8(a3),a3
	else
	move.l	pft_data+PH_STATES,a3
	endc
	move.l	d7,d0
	mulu.l	#CS_SIZE,d0
	add.l	d0,a3
	move.l	(sp)+,d0
	rts

	ifeq	PFT_PF
; ------------------------------------------------------------------ spike: state processing
; d7 = state index. Draws the state into buffer d7 & 1 and builds its display list.
do_state:
	movem.l	d0-d7/a0-a4,-(sp)
	bsr	state_addr		; a3 = state entry
	move.l	d7,d6
	and.l	#1,d6			; d6 = buffer
	lea	bufdesc,a2
	move.l	d6,d0
	mulu.w	#BD_SIZE,d0
	add.l	d0,a2			; a2 = buffer descriptor
	lea	SLOG,a1
	move.l	d7,d0
	and.l	#2047,d0
	lsl.l	#5,d0
	add.l	d0,a1			; a1 = SLOG entry
	clr.w	24(a1)
	move.w	d6,26(a1)
	move.l	ST_WX(a3),d1
	move.l	d1,d2
	sub.l	BD_ORG(a2),d2		; x
	bvs.s	.rebase
	cmp.l	#XMIN,d2
	blt.s	.rebase
	cmp.l	#XMAX,d2
	ble.s	.norb
.rebase:
	move.l	d1,d0
	and.l	#-16,d0
	move.l	d0,BD_ORG(a2)
	move.l	d1,d2
	sub.l	d0,d2
	lea	BD_OWN(a2),a0
	moveq	#24-1,d0
.inv:	move.l	#$80000000,(a0)+
	dbf	d0,.inv
	addq.l	#1,$18(a5)
	move.w	#1,24(a1)
.norb:	move.l	d2,8(a1)
	move.l	BD_ORG(a2),12(a1)
	move.l	BD_ORG(a2),d0
	move.l	d0,$24(a5,d6.l*4)
	; columns cL..cR of the window
	move.l	d2,d3
	asr.l	#4,d3			; c = cL
	move.l	d2,d4
	add.l	#319,d4
	asr.l	#4,d4			; cR
	moveq	#0,d5			; columns drawn
.col:	move.l	BD_ORG(a2),d0
	asr.l	#4,d0
	add.l	d3,d0			; w = c + O/16
	move.l	d3,d1
	add.l	#24*4096,d1
	divul.l	#24,d7:d1		; d7 = c mod 24
	cmp.l	BD_OWN(a2,d7.l*4),d0
	beq.s	.have
	move.l	d0,BD_OWN(a2,d7.l*4)
	move.l	d3,d1
	bsr	draw_col		; d0 = w, d1 = c, d6 = buffer
	addq.w	#1,d5
.have:	addq.l	#1,d3
	cmp.l	d4,d3
	ble.s	.col
	move.w	d5,22(a1)
	move.l	$dff004,28(a1)
	; plane-0 pointer and BPLCON1
	move.l	d2,d0
	subq.l	#1,d0
	asr.l	#6,d0
	lsl.l	#3,d0
	add.l	BD_BASE(a2),d0
	moveq	#0,d1
	move.w	ST_Y(a3),d1
	mulu.w	#384,d1
	add.l	d1,d0
	add.l	#PTRADJ,d0		; d0 = plane-0 pointer
	move.l	d0,16(a1)
	move.l	d2,d1
	neg.l	d1
	and.l	#63,d1			; d = (-x) & 63
	move.l	d1,d3
	and.w	#15,d3
	mulu.w	#$11,d3
	lsr.w	#4,d1
	mulu.w	#$4400,d1
	or.w	d3,d1			; d1 = BPLCON1
	move.w	d1,20(a1)
	; display list
	move.l	BD_LIST(a2),a0
	move.l	#$009c0800,d2		; INTREQ: clear bit 11 (buffer A)
	tst.w	d6
	beq.s	.la
	move.l	#$009c8800,d2		; INTREQ: set bit 11 (buffer B)
.la:	move.l	d2,(a0)+
	move.l	#$01000211,(a0)+	; BPLCON0: 8 planes, colour, ECSENA
	move.w	#$0102,(a0)+
	move.w	d1,(a0)+		; BPLCON1
	move.l	#$01040000,(a0)+	; BPLCON2
	move.l	#$010c0011,(a0)+	; BPLCON4
	move.l	#$01fc0000|FMODE_V,(a0)+
	move.l	#$008e3481,(a0)+	; DIWSTRT
	move.l	#$009024c1,(a0)+	; DIWSTOP
	move.l	#$00920000|DDFSTRT_V,(a0)+
	move.l	#$00940000|DDFSTOP_V,(a0)+
	move.l	#$01080000|(BPLMOD_V&$ffff),(a0)+
	move.l	#$010a0000|(BPLMOD_V&$ffff),(a0)+
	move.w	#$00e0,d1
	moveq	#8-1,d3
.bp:	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	add.l	#48,d0
	dbf	d3,.bp
	move.l	#$3201fffe,(a0)+	; WAIT line 50
	move.l	#$01060c20,(a0)+	; BPLCON3: BRDRBLNK
	move.l	#$01800000|COL0,(a0)+	; COLOR00 = pen 0
	move.l	#$008a0000,(a0)+	; COPJMP2: into the chain
	movem.l	(sp)+,d0-d7/a0-a4
	rts

; d0.l = world column w, d1.l = bitmap column c, d6.l = buffer index, a2 = descriptor.
; Writes the 2048 words of column c (k = 0..2047 at base + 2c + 48k).
draw_col:
	movem.l	d0-d7/a0-a1,-(sp)
	move.l	BD_BASE(a2),a0
	add.l	d1,d1
	add.l	d1,a0
	move.l	d0,d4
	mulu.l	#$9e3779b1,d4
	swap	d4			; S(w)
	move.l	d0,d5
	mulu.l	#37,d5
	move.l	d6,d2
	moveq	#11,d3
	lsl.l	d3,d2
	add.l	d2,d5
	and.l	#4095,d5
	move.l	rtab_ptr(pc),a1
	lea	(a1,d5.l*2),a1
	move.w	#256-1,d7
.lp:	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,(a0)
	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,48(a0)
	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,96(a0)
	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,144(a0)
	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,192(a0)
	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,240(a0)
	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,288(a0)
	move.w	(a1)+,d3
	eor.w	d4,d3
	move.w	d3,336(a0)
	lea	384(a0),a0
	dbf	d7,.lp
	movem.l	(sp)+,d0-d7/a0-a1
	rts
	endc				; spike mode

; d7 = state index (its list is built). Builds the chain and commits it in the state's beam
; window. Returns d0 = VERTB count from which the next state may be processed.
commit:
	movem.l	d1-d7/a0-a4,-(sp)
	bsr	state_addr		; a3
	lea	CHAIN0,a0
	btst	#0,d7
	beq.s	.c0
	lea	CHAIN1,a0
.c0:	move.l	a0,a1			; a1 = chain start
	move.w	CS_L(a3),d1
	beq.s	.nowait
	cmp.w	#256,d1
	blo.s	.w1
	move.l	#$ffdffffe,(a0)+	; past line 255
.w1:	lsl.w	#8,d1
	move.w	CS_LH(a3),d2
	and.w	#$fe,d2
	or.w	d2,d1
	or.w	#1,d1
	move.w	d1,(a0)+
	move.w	#$fffe,(a0)+
.nowait:
	move.w	#$0082,(a0)+		; MOVE COP1LCL = this state's list
	move.l	#LIST_A,d1
	btst	#0,d7
	beq.s	.l0
	move.l	#LIST_B,d1
.l0:	move.w	d1,(a0)+
	move.l	#$fffffffe,(a0)+
	; beam window [Lmin, Lmax)
	move.w	CS_LMIN(a3),d3
	move.w	CS_LMAX(a3),d4
.wb:	move.l	$dff004,d1
	move.l	$dff004,d2
	eor.l	d1,d2
	and.l	#$1ff00,d2
	bne.s	.wb
	lsr.l	#8,d1
	and.w	#$1ff,d1
	cmp.w	d3,d1
	blo.s	.wb
	cmp.w	d4,d1
	bhs.s	.wb
	move.w	#$2700,sr
	move.l	a1,$dff084		; COP2LC
	tst.b	CS_MODE(a3)
	bne.s	.hdr
	move.w	d0,$dff08a		; COPJMP2 strobe: the chain runs now
.hdr:	move.l	$dff004,d2
	move.l	4(a5),d0
	lea	SLOG,a2
	move.l	d7,d1
	and.l	#2047,d1
	mulu.l	#SLOGSZ,d1
	add.l	d1,a2
	move.l	d0,(a2)
	move.l	d2,4(a2)
	move.w	#$2000,sr
	moveq	#0,d1
	move.b	CS_HOLD(a3),d1
	add.l	d1,d0
	tst.b	CS_MODE(a3)
	beq.s	.x
	addq.l	#1,d0
.x:	movem.l	(sp)+,d1-d7/a0-a4
	rts

	ifeq	PFT_PF
; ------------------------------------------------------------------ palette (spike)
set_palette:
	moveq	#0,d2			; v
	moveq	#8-1,d3
.bank:	move.w	d2,d0
	lsl.w	#8,d0			; bank (v >> 5) into bits 15-13
	and.w	#$e000,d0
	or.w	#$0c00,d0
	move.w	d0,$106(a6)
	lea	$180(a6),a0
	moveq	#32-1,d4
.c:	move.w	d2,d0
	lsr.w	#4,d0
	lsl.w	#8,d0			; R = v >> 4
	move.w	d2,d1
	and.w	#15,d1
	lsl.w	#4,d1			; G = v & 15
	or.w	d1,d0
	or.w	#$f,d0			; B = 15
	move.w	d0,(a0)+
	addq.w	#1,d2
	dbf	d4,.c
	dbf	d3,.bank
	move.w	#$0c00,$106(a6)
	rts

; ------------------------------------------------------------------ DMA bench (spike)
; Interrupts off, copper idle after line 50. Each measurement stores the beam before and after
; (VPOSR:VHPOSR) at STATUS+$40+8i. Blits run with BLTPRI (blitter priority) so the blitter
; takes every free slot; the CPU waits for the end by reading DMACONR. AD and ABCD blits use
; the bus in every one of their cycles (2 and 4 per word), so their rate counts free slots.
;  0/1  AD blit 4096/8192 words from line 64, display on
;  2/3  same, display off (BPLEN cleared)
;  4/5  ABCD blit 2048/4096 words from line 64, display on
;  6/7  A-only blit 4096/8192 words from line 64, display on (2 cycles per word, one idle)
;  8/9  CPU long writes 2048/4096 from line 64, display on
;  10/11 same, display off
;  12/13 CPU long reads 2048/4096 from line 64, display on
;  14/15 AD blit 1024/2048 words from line 292 (no bitplane DMA on those lines), display on
;  16   when the copper's display list clears INTREQ bit 11 at line 0 (CPU sets it before)
;  17/18 AD blit 1024/2048 words from line 292, display off
;  19/20 AD blit 2048/4096 words from line 120, display on
bench:
	move.l	#1,8(a5)
	lea	$40(a5),a4
	move.w	#$8400,$96(a6)		; BLTPRI
	move.l	#$ffffffff,$44(a6)	; AFWM, ALWM
	move.l	#0,$64(a6)		; AMOD, DMOD
	move.l	#0,$60(a6)		; CMOD, BMOD
	move.w	#0,$42(a6)		; BLTCON1
	; 0-3 AD, display on and off
	moveq	#1,d6
.disp:	move.w	#$09f0,d4
	moveq	#64,d0
	move.w	#64,d5			; rows (64 words wide)
	bsr	bench_blit
	move.w	#128,d5
	bsr	bench_blit
	tst.w	d6
	beq.s	.d1
	bsr	wait_frame
	move.w	#$0100,$96(a6)		; BPLEN off
	moveq	#0,d6
	bra.s	.disp
.d1:	bsr	wait_frame
	move.w	#$8100,$96(a6)		; BPLEN on
	bsr	wait_frame
	; 4/5 ABCD
	move.w	#$0fca,d4
	moveq	#64,d0
	move.w	#32,d5
	bsr	bench_blit
	move.w	#64,d5
	bsr	bench_blit
	; 6/7 A only
	move.w	#$0800,d4
	move.w	#64,d5
	bsr	bench_blit
	move.w	#128,d5
	bsr	bench_blit
	; 8-11 CPU writes
	moveq	#1,d6
.cw:	moveq	#64,d0
	move.w	#2048/16,d5
	bsr	bench_write
	move.w	#4096/16,d5
	bsr	bench_write
	tst.w	d6
	beq.s	.cw1
	bsr	wait_frame
	move.w	#$0100,$96(a6)
	moveq	#0,d6
	bra.s	.cw
.cw1:	bsr	wait_frame
	move.w	#$8100,$96(a6)
	bsr	wait_frame
	; 12/13 CPU reads
	moveq	#64,d0
	move.w	#2048/16,d5
	bsr	bench_read
	move.w	#4096/16,d5
	bsr	bench_read
	; 14/15 AD blit outside the bitplane lines (ends before line 312)
	move.w	#$09f0,d4
	move.w	#292,d0
	move.w	#16,d5
	bsr	bench_blit
	move.w	#292,d0
	move.w	#32,d5
	bsr	bench_blit
	move.w	#$0400,$96(a6)		; BLTPRI off
	; 16: the CPU sets INTREQ bit 11 late in the frame; list A clears it at line 0
	move.w	#300,d0
	bsr	wait_line
	move.w	#$8800,$9c(a6)
.l0:	move.l	$04(a6),d1
	move.l	d1,d2
	and.l	#$1ff00,d2
	bne.s	.l0
	move.l	d1,$c0(a5)
.l1:	move.w	$1e(a6),d2
	move.l	$04(a6),d1
	btst	#11,d2
	bne.s	.l1
	move.l	d1,$c4(a5)
	bsr	wait_frame
	; 17-20
	lea	$c8(a5),a4
	move.w	#$8400,$96(a6)
	move.w	#$0100,$96(a6)		; BPLEN off
	move.w	#$09f0,d4
	move.w	#292,d0
	move.w	#16,d5
	bsr	bench_blit
	move.w	#292,d0
	move.w	#32,d5
	bsr	bench_blit
	bsr	wait_frame
	move.w	#$8100,$96(a6)		; BPLEN on
	bsr	wait_frame
	move.w	#120,d0
	move.w	#32,d5
	bsr	bench_blit
	move.w	#120,d0
	move.w	#64,d5
	bsr	bench_blit
	move.w	#$0400,$96(a6)
	bsr	wait_frame
	rts

; d0.w = start line, d4.w = BLTCON0, d5.w = rows of 64 words. Stores 8 bytes at (a4)+.
bench_blit:
	move.w	d0,-(sp)
	bsr	wait_line
	move.w	d4,$40(a6)
	move.l	#BUF_A,$50(a6)		; A
	move.l	#BUF_A,$4c(a6)		; B
	move.l	#BUF_A,$48(a6)		; C
	move.l	#BENCHDST,$54(a6)	; D
	move.w	d5,$5c(a6)		; BLTSIZV
	move.l	$04(a6),(a4)+
	move.w	#64,$5e(a6)		; BLTSIZH: starts
	tst.b	$02(a6)
.w:	btst	#6,$02(a6)
	bne.s	.w
	move.l	$04(a6),(a4)+
	move.w	(sp)+,d0
	rts

; d0.w = start line, d5.w = 16-long groups.
bench_write:
	move.w	d0,-(sp)
	bsr	wait_line
	lea	BENCHDST,a0
	moveq	#0,d1
	move.w	d5,d2
	subq.w	#1,d2
	move.l	$04(a6),(a4)+
.l:	rept	16
	move.l	d1,(a0)+
	endr
	dbf	d2,.l
	move.l	$04(a6),(a4)+
	move.w	(sp)+,d0
	rts

bench_read:
	move.w	d0,-(sp)
	bsr	wait_line
	lea	BENCHDST,a0
	move.w	d5,d2
	subq.w	#1,d2
	move.l	$04(a6),(a4)+
.l:	rept	16
	move.l	(a0)+,d1
	endr
	dbf	d2,.l
	move.l	$04(a6),(a4)+
	move.w	(sp)+,d0
	rts
	endc				; spike mode

; d0.w = line: returns at the start of that line
wait_line:
	move.l	d1,-(sp)
.a:	move.l	$04(a6),d1
	lsr.l	#8,d1
	and.w	#$1ff,d1
	cmp.w	d0,d1
	beq.s	.a
.b:	move.l	$04(a6),d1
	lsr.l	#8,d1
	and.w	#$1ff,d1
	cmp.w	d0,d1
	bne.s	.b
	move.l	(sp)+,d1
	rts

wait_frame:
	move.w	d0,-(sp)
	moveq	#10,d0
	bsr	wait_line
	move.w	(sp)+,d0
	rts

	ifne	PFT_PF
; ================================================================== pf mode
; Copies the data file's blobs to their destinations (before anything else runs).
pft_copyblobs:
	lea	pft_data,a4
	move.l	PH_NBLOBS(a4),d0
	beq.s	.x
	subq.l	#1,d0
	lea	PH_BLOBS(a4),a0
.b:	move.l	(a0)+,d1		; offset in the data file
	move.l	(a0)+,d2		; length (multiple of 4)
	move.l	(a0)+,a1		; destination
	lea	(a4,d1.l),a2
	lsr.l	#2,d2
	bra.s	.n
.c:	move.l	(a2)+,(a1)+
.n:	subq.l	#1,d2
	bpl.s	.c
	dbf	d0,.b
.x:	rts

; r_export (pal2bank identity), r_stats, the procedural VRAM's column records, the bit-reverse
; table, pf_init. Interrupts off, DMAEN and BLTEN on.
pft_setup:
	lea	MAP_RSTATE,a0
	move.w	#MAP_RSTATE_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	MAP_R_EXPORT,a0
	move.l	#EX_MAGIC_V,EX_MAGIC(a0)
	move.w	#EX_VERSION_V,EX_VERSION(a0)
	move.w	#ES_SIZE,EX_SLOTSIZE(a0)
	lea	EX_PAL2BANK(a0),a1
	moveq	#PAL2BANK_SIZE-1,d0
	moveq	#0,d1
.p:	move.b	d1,(a1)+
	addq.b	#1,d1
	and.b	#15,d1
	dbf	d0,.p
	move.l	#MAP_R_STATS,EX_STATS(a0)
	lea	MAP_R_STATS,a0
	move.l	#MAP_R_LOG,RT_LOG(a0)
	move.l	#1,RT_LOGN(a0)
	move.l	#RL_SIZE,RT_LOGSIZE(a0)
	lea	pft_held,a0
	moveq	#64-1,d0
.h:	move.l	#$80000000,(a0)+
	dbf	d0,.h
	move.l	#-1,pft_lastimg
	lea	pft_rev,a0		; bit-reverse table for X flips
	moveq	#0,d0
.r:	moveq	#0,d1
	moveq	#8-1,d2
	move.w	d0,d3
.rb:	lsr.w	#1,d3
	addx.w	d1,d1
	dbf	d2,.rb
	move.b	d1,(a0)+
	addq.w	#1,d0
	cmp.w	#256,d0
	blo.s	.r
	bsr	pf_init
	rts

; ------------------------------------------------------------------ pf: state processing
; d7 = state index: its VRAM, a snapshot, the render into buffer d7 & 1 (pf_snap, pf_view,
; bq_begin, pf_prepare, pf_emit, display list with pf_header, bq_end) and its SLOG entry.
do_state:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	STATUS,a5
	bsr	state_addr		; a3 = state
	lea	SLOG,a4
	move.l	d7,d0
	and.l	#2047,d0
	mulu.l	#SLOGSZ,d0
	add.l	d0,a4			; a4 = SLOG entry
	lea	8(a4),a0
	moveq	#(SLOGSZ-8)/4-1,d0
.cs:	clr.l	(a0)+
	dbf	d0,.cs
	move.l	d7,d6
	and.w	#1,d6			; d6 = buffer
	move.w	d6,26(a4)
	bsr	pft_vram
	lea	MAP_R_LOG,a2		; the render's record
	moveq	#RL_SIZE/4-1,d0
.cr:	clr.l	(a2)+
	dbf	d0,.cr
	lea	MAP_R_LOG,a2
	move.l	a2,MAP_R_STATS+RT_CURLOG
	lea	MAP_R_SNAP,a0		; the snapshot
	moveq	#SN_SIZE/4-1,d0
.cn:	clr.l	(a0)+
	dbf	d0,.cn
	lea	MAP_R_SNAP,a0
	move.l	d7,d0
	addq.l	#1,d0
	move.l	d0,SN_TAG(a0)
	move.l	d7,SN_TICK(a0)
	move.w	#SNS_VERTB,SN_SRC(a0)
	move.l	PS_BGX(a3),SN_BGX(a0)	; BGX, BGY
	move.l	PS_FGX(a3),SN_FGX(a0)	; FGX, FGY
	move.l	#MAP_PIECES_0,SN_PIECES(a0)
	move.l	d7,d0
	divul.l	#3,d1:d0
	move.w	d1,SN_LIST(a0)
	move.l	4(a5),SN_FRAME(a0)
	move.l	d7,SN_INDEX(a0)
	move.l	a2,SN_LOG(a0)
	move.l	pft_data+PH_P2B,d0	; the state's pal2bank table (FG, BG) into r_export
	beq.s	.nb
	moveq	#0,d1
	move.w	PS_P2B(a3),d1
	lsl.l	#5,d1
	add.l	d1,d0
	move.l	d0,a1
	lea	MAP_R_EXPORT+EX_PAL2BANK,a2
	moveq	#32/4-1,d1
.pb:	move.l	(a1)+,(a2)+
	dbf	d1,.pb
	ifeq	PFT_PLANT-3
	sub.w	#32,a1			; planted fault 3: pf's own copy too (it sees no change)
	lea	MAP_PFDATA+PFV_P2B,a2
	moveq	#32/4-1,d1
.pp:	move.l	(a1)+,(a2)+
	dbf	d1,.pp
	endc
.nb:	bsr	r_now
	move.l	d0,d5			; d5 = t0
	bsr	pf_snap
	ifeq	PFT_PLANT-2
	cmp.l	pft_data+PH_PLANT,d7
	bne.s	.np
	move.l	SN_BGVRAM(a0),a1	; one BG cell of the window: flip its palette bit 0
	move.w	SN_BGY(a0),d0
	add.w	#8+120,d0
	lsr.w	#4,d0
	and.w	#31,d0
	lsl.w	#7,d0
	move.w	SN_BGX(a0),d1
	add.w	#160,d1
	lsr.w	#4,d1
	and.w	#31,d1
	lsl.w	#2,d1
	add.w	d1,d0
	eor.w	#1,(a1,d0.w)
.np:
	endc
	bsr	r_now
	move.l	d0,d1
	sub.l	d5,d1
	move.l	d1,52(a4)		; pf_snap CCK
	move.l	d0,d5
	move.w	d6,d0
	bsr	pf_view
	move.l	a0,a1			; a1 = target view
	bsr	bq_begin
	lea	MAP_R_SNAP,a0
	bsr	pf_prepare		; a2 = dirty list
	move.w	PD_COUNT(a2),42(a4)
	move.w	PD_FLAGS(a2),d0
	and.w	#PDF_ALL,d0
	move.w	d0,24(a4)
	bsr	pf_emit
	lea	LIST_A,a0
	move.l	#(INTREQ<<16)|R_SHOWN_CLR,d0
	tst.w	d6
	beq.s	.la
	lea	LIST_B,a0
	move.l	#(INTREQ<<16)|R_SHOWN_SET,d0
.la:	move.l	a0,a6			; a6 = list start
	CMOVE	DMACON,DMAF_BLTEN,a0	; the design's display list (m2-design section 5)
	move.l	d0,(a0)+
	bsr	pf_header
	CMOVE	COPJMP2,0,a0
	move.l	a6,a0
	bsr	pft_scanlist		; d0 = plane-0 pointer, d1 = BPLCON1
	ifeq	PFT_PLANT-1
	tst.w	d1
	bne.s	.np1
	move.l	a6,a0			; planted fault: no "- 1" in the pointer formula
	bsr	pft_plant1
	move.l	a6,a0
	bsr	pft_scanlist
.np1:
	endc
	move.l	d0,16(a4)
	move.w	d1,20(a4)
	sub.l	a0,a0
	move.l	d7,d0
	addq.l	#1,d0
	bsr	bq_end			; waits for the last blit
	bsr	r_now
	sub.l	d5,d0
	move.l	d0,48(a4)		; render CCK
	move.l	$dff004,28(a4)
	move.l	BV_WX(a1),d0
	move.l	d0,56(a4)
	sub.l	BV_ORGX(a1),d0
	move.l	d0,8(a4)		; x
	move.l	BV_ORGX(a1),12(a4)
	move.w	BV_Y(a1),22(a4)
	lea	MAP_R_LOG,a2
	move.w	RL_NCLEAN(a2),32(a4)
	move.w	RL_NCOLS(a2),34(a4)
	move.w	RL_NCCOPY(a2),36(a4)
	move.w	RL_CMISS(a2),38(a4)
	move.w	RL_CACC(a2),40(a4)
	move.l	RL_CELLCCK(a2),44(a4)
	move.l	RL_PFWORDS(a2),60(a4)
	clr.l	MAP_R_STATS+RT_CURLOG
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; a0 = display list: d0 = plane-0 pointer, d1.w = BPLCON1 (moves until COPJMP2)
pft_scanlist:
	movem.l	d2/a0,-(sp)
	moveq	#0,d0
	moveq	#0,d1
.l:	move.w	(a0)+,d2
	cmp.w	#COPJMP2,d2
	beq.s	.x
	cmp.w	#BPLCON1,d2
	bne.s	.a
	move.w	(a0),d1
.a:	cmp.w	#BPL1PT,d2
	bne.s	.b
	swap	d0
	move.w	(a0),d0
	swap	d0
.b:	cmp.w	#BPL1PT+2,d2
	bne.s	.c
	move.w	(a0),d0
.c:	addq.l	#2,a0
	bra.s	.l
.x:	movem.l	(sp)+,d2/a0
	rts

	ifeq	PFT_PLANT-1
; a0 = display list: adds 8 to every plane pointer (planted fault 1)
pft_plant1:
	movem.l	d0-d2/a0,-(sp)
.l:	move.w	(a0),d2
	cmp.w	#COPJMP2,d2
	beq.s	.x
	cmp.w	#BPL1PT,d2
	blo.s	.n
	cmp.w	#BPL1PT+4*MAP_BM_PLANES,d2
	bhs.s	.n
	btst	#1,d2
	bne.s	.n
	move.w	2(a0),d0		; high word, then the low word 4 bytes later
	swap	d0
	move.w	6(a0),d0
	addq.l	#8,d0
	move.w	d0,6(a0)
	swap	d0
	move.w	d0,2(a0)
.n:	addq.l	#4,a0
	bra.s	.l
.x:	movem.l	(sp)+,d0-d2/a0
	rts
	endc

; a3 = state: the arcade VRAM for this state (procedural columns or an image), then its pokes.
pft_vram:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	pft_data,a4
	tst.l	PH_KIND(a4)
	beq.s	.proc
	move.l	PS_GEN0(a3),d0		; image index
	cmp.l	pft_lastimg,d0
	beq.s	.pk
	move.l	d0,pft_lastimg
	moveq	#13,d1
	lsl.l	d1,d0			; x 8,192
	move.l	PH_IMAGES(a4),a0
	add.l	d0,a0
	lea	MAP_ARC_FGVRAM,a1
	move.w	#4096/4-1,d0
.i0:	move.l	(a0)+,(a1)+
	dbf	d0,.i0
	lea	MAP_ARC_BGVRAM,a1
	move.w	#4096/4-1,d0
.i1:	move.l	(a0)+,(a1)+
	dbf	d0,.i1
	bra.s	.pk
.proc:	moveq	#1,d0			; BG
	move.l	PS_GEN0(a3),d1
	move.w	PS_NCB(a3),d2
	bsr	pft_genlayer
	moveq	#0,d0			; FG
	move.l	PS_GEN1(a3),d1
	move.w	PS_NCF(a3),d2
	bsr	pft_genlayer
.pk:	move.w	PS_NPOKE(a3),d0
	beq.s	.x
	subq.w	#1,d0
	move.l	PS_POKE(a3),d1
	lsl.l	#3,d1
	move.l	PH_POKES(a4),a0
	add.l	d1,a0
.p:	moveq	#0,d1
	move.b	(a0),d1			; layer
	mulu.w	#MAP_ARC_BGVRAM-MAP_ARC_FGVRAM,d1
	add.l	#MAP_ARC_FGVRAM,d1
	move.l	d1,a1
	moveq	#0,d1
	move.b	1(a0),d1		; row
	lsl.w	#7,d1
	moveq	#0,d2
	move.b	2(a0),d2		; column
	lsl.w	#2,d2
	add.w	d2,d1
	move.l	4(a0),(a1,d1.w)
	addq.l	#8,a0
	dbf	d0,.p
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; d0 = layer (0 FG, 1 BG), d1.l = world column of the window start, d2.w = combinations.
; Tilemap column tc holds world column v = s + ((tc - s) & 31), s = d1 - 5; a column whose v
; changed is regenerated: row r = combo[layer][h mod d2], h = bits 16-31 of
; ((v << 7) + (r << 1) + layer) x $9E3779B1 (low 32 bits).
pft_genlayer:
	movem.l	d0-d7/a0-a3,-(sp)
	move.l	d0,d7			; layer
	lea	MAP_ARC_FGVRAM,a1
	move.l	pft_data+PH_COMBOF,a3
	lea	pft_held,a2
	tst.l	d7
	beq.s	.f
	lea	MAP_ARC_BGVRAM,a1
	move.l	pft_data+PH_COMBOB,a3
	lea	pft_held+128,a2
.f:	subq.l	#5,d1			; s
	moveq	#0,d6			; tc
.tc:	move.l	d6,d3
	sub.l	d1,d3
	and.l	#31,d3
	add.l	d1,d3			; v
	cmp.l	(a2,d6.w*4),d3
	beq.s	.nx
	move.l	d3,(a2,d6.w*4)
	lsl.l	#7,d3
	add.l	d7,d3			; (v << 7) + layer
	lea	(a1,d6.w*4),a0		; row 0 of column tc
	moveq	#0,d5			; row
.r:	move.l	d5,d4
	add.l	d4,d4
	add.l	d3,d4
	mulu.l	#$9e3779b1,d4
	swap	d4
	and.l	#$ffff,d4
	divu.w	d2,d4
	swap	d4			; h mod n
	move.l	(a3,d4.w*4),(a0)
	lea	128(a0),a0
	addq.w	#1,d5
	cmp.w	#32,d5
	blo.s	.r
.nx:	addq.w	#1,d6
	cmp.w	#32,d6
	blo.s	.tc
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; ------------------------------------------------------------------ r_now (test version)
; d0.l = VERTB count x 71,051 + line x 227 + hpos (double beam read, interrupts masked).
; r_cpu (m2api.i, T6) = r_now: this test never suspends a planning.
r_cpu:
r_now:
	movem.l	d1-d2/a0,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	lea	CUSTOM,a0
.rd:	move.l	VPOSR(a0),d0
	move.l	VPOSR(a0),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0
	bne.s	.rd
	moveq	#0,d2
	move.b	d1,d2			; hpos
	lsr.l	#8,d1
	and.l	#$1ff,d1		; line
	move.l	STATUS+4,d0
	btst	#5,INTREQR+1(a0)	; a VERTB not yet counted?
	beq.s	.np
	cmp.w	#156,d1
	bhs.s	.np
	addq.l	#1,d0
.np:	mulu.l	#CCK_FRAME,d0
	mulu.w	#CCK_LINE,d1
	add.l	d1,d0
	add.l	d2,d0
	move.w	(sp)+,sr
	movem.l	(sp)+,d1-d2/a0
	rts

; ------------------------------------------------------------------ gfx_decode (test version)
; Over the data file's pre-decoded tile store (TE format, unflipped): copies the entry with the
; flips applied (X: bit reversal of every word, Y: line order). A tile without an entry is
; cleared and answered with -1, as the real decoder does.
	ifeq	PFT_GFXSTUB
gfx_init:
	rts

gfx_decode:
	movem.l	d1-d7/a0-a3,-(sp)
	and.w	#$3fff,d0
	move.l	pft_data+PH_TILETAB,a1
	moveq	#0,d2
	move.w	(a1,d0.w*2),d2
	cmp.w	#$ffff,d2
	beq.s	.miss
	mulu.l	#MAP_TE_SIZE,d2
	move.l	pft_data+PH_TESTORE,a1
	add.l	d2,a1
	lea	pft_rev,a3
	moveq	#TE_LINE,d5
	btst	#1,d1			; GFX_FLIPY
	beq.s	.ny
	lea	15*TE_LINE(a1),a1
	moveq	#-TE_LINE,d5
.ny:	moveq	#16-1,d7
.l:	moveq	#5-1,d6
	move.l	a1,a2
.w:	move.w	(a2)+,d3
	btst	#0,d1			; GFX_FLIPX
	beq.s	.nx
	moveq	#0,d4
	move.b	d3,d4
	move.b	(a3,d4.w),d4
	lsl.w	#8,d4
	lsr.w	#8,d3
	move.b	(a3,d3.w),d4
	move.w	d4,d3
.nx:	move.w	d3,(a0)+
	dbf	d6,.w
	add.w	d5,a1
	dbf	d7,.l
	moveq	#0,d0
	bra.s	.x
.miss:	moveq	#MAP_TE_SIZE/4-1,d2
.c:	clr.l	(a0)+
	dbf	d2,.c
	moveq	#-1,d0
.x:	movem.l	(sp)+,d1-d7/a0-a3
	rts
	endc

	ifne	PFT_BENCH
; ================================================================== microbenchmarks
; Results at STATUS+$100 (beam pairs = VPOSR:VHPOSR longs before / after; pftest.py bench
; turns them into CCK; every measurement lasts less than a frame). Interrupts off unless
; stated; the copper shows bitmap A with the 8-plane FMODE 3 fetch (list v0 for the CPU
; benches: the design's list v1 would freeze the benches' own ABCD blit at every frame start).
;   +$100 calibration: 16 empty passes of the timing loop      +$108 16 x pf_merge (compose only)
;   +$110 16 x pf_merge while an ABCD blit runs; +$118 l DMACONR at the end (BBUSY must be set)
;   +$120 8 x pf_getcell, misses (decode BG + FG with the test decoder, merge, cache insert)
;   +$128 8 x pf_getcell, hits                                  +$130 misses while an ABCD blit runs
;   +$138 hits while an ABCD blit runs; +$140 l DMACONR         +$148 8 misses, FG Y offset 7
;   +$150 16 x gfx_decode (test decoder: copy with flips X and Y) alone; +$158 the same, no flip
;   +$200 + $80 v, v = 0..3 list variants, 8 frames: (l beam of the first read that sees the
;     shown bit changed, l beam of the first read that sees the header-end marker)
;     (the CPU polls INTREQR from line 311 on, so the first beam is the landing time + one read)
;     v0: INTREQ first (step 1); v1: MOVE DMACON, MOVE INTREQ, header (the design); v2: v1 with
;     the M3-style palette loads (pf_palhdr) between INTREQ and the header; v3: v1 with SOFT
;     (INTREQ bit 2) as the shown bit (marker: the API's bit). v0-v2 use the API's shown bit
;     (R_SHOWN_BIT, COPER since T6), with SOFT as the header-end marker.
;   +$400 l list bytes of v0..v3 (4 longs)
;   VLOG ($1C0000): VERTB handler log, 8 bytes per frame (l beam right after the handler's
;     first instruction, a read of INTREQR; w INTREQR; w run): runs 0-3 x 32 frames: run 0
;     list v1 + STOP, 1 v1 + busy CPU, 2 v2 + STOP, 3 v2 + busy CPU; then the delay sweep,
;     runs 16 + 2 k + m x 16 frames, k = 0..PFTB_KMAX copper no-op moves between MOVE DMACON
;     and MOVE INTREQ of list v1 (each delays the bit's write by one copper move, 4 CCK),
;     m = 0 STOP, 1 busy CPU: the first k whose handler read sees the old bit bounds the margin
PFTB_LIST	= $176400		; list variants (copper page, high word $0017)
PFTB_N		= 16
PFTB_NM		= 8			; cells per pf_getcell measurement
PFTB_KMAX	= 15			; delay sweep: up to 15 no-op moves (60 CCK)
	ifnd	PFTB_BIT
PFTB_BIT	= R_SHOWN_BIT		; the shown bit of v0-v2 and the margin runs (-D to compare)
	endc
PFTB_SET	= $8000|(1<<PFTB_BIT)
PFTB_CLR	= 1<<PFTB_BIT

pftb_main:
	move.l	#1,8(a5)
	lea	pftb_pal,a0		; the debug palette as a table, for pf_palhdr
	moveq	#0,d0
.pl:	move.w	d0,d1
	lsr.w	#4,d1
	lsl.w	#8,d1
	move.w	d0,d2
	and.w	#15,d2
	lsl.w	#4,d2
	or.w	d2,d1
	or.w	#$f,d1
	move.w	d1,(a0)+
	addq.w	#1,d0
	cmp.w	#256,d0
	blo.s	.pl
	moveq	#0,d0
	bsr	pf_view
	move.l	a0,a1			; view A (cleared bitmap)
	moveq	#0,d0
	bsr	pftb_list		; list v0 (no BLTEN clear: the benches' own blits keep running)
	move.l	#$fffffffe,CHAINIDLE
	move.l	#PFTB_LIST,$80(a6)
	move.l	#CHAINIDLE,$84(a6)
	move.w	#0,$2e(a6)
	move.w	d0,$88(a6)
	move.w	#$8000|$0200|$0100|$0080|$0040,$96(a6)
	bsr	wait_frame
	bsr	wait_frame
	; ---- composition: two decoded tile entries, banks 5 and 10
	lea	pft_te0,a0
	move.l	pft_data+PH_TILETAB,a1
	moveq	#0,d0			; the first tile of the store
.ft:	cmp.w	#$ffff,(a1,d0.w*2)
	bne.s	.ff
	addq.w	#1,d0
	bra.s	.ft
.ff:	move.w	d0,pftb_tile
	moveq	#GFX_SET_TILE,d1
	bsr	gfx_decode
	lea	pft_te1,a0
	move.w	pftb_tile,d0
	moveq	#GFX_SET_TILE|GFX_FLIPX,d1
	bsr	gfx_decode
	lea	STATUS+$100,a4
	moveq	#PFTB_N-1,d7		; calibration: the timing frame alone
	bsr	pftb_t
.c0:	dbf	d7,.c0
	bsr	pftb_t
	bsr	pftb_merge16
	bsr	pftb_blit		; start a long ABCD blit
	bsr	pftb_merge16
	moveq	#0,d0
	move.w	$02(a6),d0
	move.l	d0,(a4)+
	clr.l	(a4)+			; (8-byte slot)
	bsr	pftb_blitwait
	; ---- the cell cache: misses, hits (pf_getcell with its own variables)
	lea	MAP_PFDATA,a5
	lea	MAP_R_EXPORT+EX_PAL2BANK,a0
	lea	PFV_P2B(a5),a1
	moveq	#32/4-1,d0
.p2:	move.l	(a0)+,(a1)+
	dbf	d0,.p2
	move.l	#1,PFV_SERIAL(a5)
	clr.l	PFV_LOG(a5)
	clr.w	PFV_OFF(a5)
	move.l	#$00000000,d6		; key series base (attr 0, tiles of the store)
	bsr	pftb_cells		; misses
	bsr	pftb_cells		; the same keys again: hits
	move.l	#$00050000,d6
	bsr	pftb_blit
	bsr	pftb_cells		; misses while the blit runs
	bsr	pftb_cells		; hits while the blit runs
	moveq	#0,d0
	move.w	$02(a6),d0
	move.l	d0,(a4)+
	clr.l	(a4)+			; (8-byte slot)
	bsr	pftb_blitwait
	move.w	#7,PFV_OFF(a5)		; FG Y offset: two FG cells per composite
	move.l	#$00090000,d6
	bsr	pftb_cells
	clr.w	PFV_OFF(a5)
	lea	STATUS,a5
	bsr	pftb_t			; 16 x gfx_decode alone, flipped in X and Y
	moveq	#PFTB_N-1,d7
.dc:	lea	pft_te2,a0
	move.w	pftb_tile,d0
	moveq	#GFX_SET_TILE|GFX_FLIPX|GFX_FLIPY,d1
	bsr	gfx_decode
	dbf	d7,.dc
	bsr	pftb_t
	bsr	pftb_t			; +$158: 16 x gfx_decode, no flip
	moveq	#PFTB_N-1,d7
.du:	lea	pft_te2,a0
	move.w	pftb_tile,d0
	moveq	#GFX_SET_TILE,d1
	bsr	gfx_decode
	dbf	d7,.du
	bsr	pftb_t
	; ---- display lists: landing time of the shown bit and the header's end
	lea	STATUS+$400,a3
	lea	STATUS+$200,a4
	moveq	#0,d5			; variant
.v:	moveq	#0,d0
	bsr	pf_view
	move.l	a0,a1
	move.w	d5,d0
	bsr	pftb_list		; d0 = list bytes
	move.l	d0,(a3)+
	move.l	#PFTB_LIST,$80(a6)	; COP1LC: taken at the next vertical blank
	bsr	wait_frame
	bsr	wait_frame
	move.w	#PFTB_CLR,d2		; the shown bit (v0-v2: R_SHOWN_BIT; v3: SOFT)
	move.w	#$0004,d3		; the header-end marker (SOFT; v3: R_SHOWN_BIT)
	cmp.w	#3,d5
	bne.s	.b
	exg	d2,d3
.b:	moveq	#8-1,d7
.fr:	move.w	#300,d0
	bsr	wait_line
	move.w	d2,d0
	or.w	#$8000,d0
	move.w	d0,$9c(a6)		; set the shown bit: the list clears it at line 0
	move.w	d3,$9c(a6)		; clear the marker: the list sets it after the header
	move.w	#311,d0			; poll from line 311 on, through the frame start
	bsr	wait_line
.l1:	move.w	$1e(a6),d0
	move.l	$04(a6),d1
	and.w	d2,d0
	bne.s	.l1
	move.l	d1,(a4)+		; beam right after the first read with the bit cleared
.l2:	move.w	$1e(a6),d0
	and.w	d3,d0
	beq.s	.l2
	move.l	$04(a6),(a4)+		; first read with the marker set
	dbf	d7,.fr
	move.w	d5,d0
	addq.w	#1,d0
	mulu.w	#$80,d0
	lea	STATUS+$200,a4
	add.w	d0,a4
	addq.w	#1,d5
	cmp.w	#4,d5
	blo.w	.v
	; ---- the VERTB handler's first read of INTREQR: with the CPU in STOP or busy
	move.l	#VLOG,pftb_ptr
	move.l	#pftb_irq,$6c.w
	moveq	#0,d5			; run
.r:	moveq	#0,d0
	bsr	pf_view
	move.l	a0,a1
	moveq	#1,d0			; runs 0, 1: list v1; runs 2, 3: v2
	cmp.w	#2,d5
	blo.s	.r1
	moveq	#2,d0
.r1:	bsr	pftb_list
	move.l	#PFTB_LIST,$80(a6)
	bsr	wait_frame
	bsr	wait_frame
	move.w	d5,pftb_run
	move.w	#$7fff,$9c(a6)
	move.w	#$c020,$9a(a6)
	moveq	#32-1,d7
.rf:	move.w	#$2000,sr
	move.w	#300,d0
	bsr	wait_line
	move.w	#PFTB_SET,$9c(a6)	; the list clears it at line 0
	move.l	pftb_ptr,d6
	btst	#0,d5
	bne.s	.busy
	stop	#$2000
	bra.s	.rn
.busy:	lea	pftb_pal,a0		; a loop that reads chip RAM until the handler has run
.bl:	move.l	(a0),d0
	cmp.l	pftb_ptr,d6
	beq.s	.bl
.rn:	dbf	d7,.rf
	move.w	#$2700,sr
	move.w	#$0020,$9a(a6)
	addq.w	#1,d5
	cmp.w	#4,d5
	blo.s	.r
	; ---- delay sweep: list v1 with k no-op moves before MOVE INTREQ (k = 0: v1 itself)
	moveq	#0,d5			; k
.k:	moveq	#0,d0
	bsr	pf_view
	move.l	a0,a1
	move.w	d5,d0
	bsr	pftb_klist
	move.l	#PFTB_LIST,$80(a6)
	bsr	wait_frame
	bsr	wait_frame
	moveq	#0,d4			; m: 0 STOP, 1 busy
.km:	move.w	d5,d0
	add.w	d0,d0
	add.w	d4,d0
	add.w	#16,d0
	move.w	d0,pftb_run
	move.w	#$7fff,$9c(a6)
	move.w	#$c020,$9a(a6)
	moveq	#16-1,d7
.kf:	move.w	#$2000,sr
	move.w	#300,d0
	bsr	wait_line
	move.w	#PFTB_SET,$9c(a6)	; the list clears it at line 0
	move.l	pftb_ptr,d6
	tst.w	d4
	bne.s	.kb
	stop	#$2000
	bra.s	.kn
.kb:	lea	pftb_pal,a0
.kl:	move.l	(a0),d0
	cmp.l	pftb_ptr,d6
	beq.s	.kl
.kn:	dbf	d7,.kf
	move.w	#$2700,sr
	move.w	#$0020,$9a(a6)
	addq.w	#1,d4
	cmp.w	#2,d4
	blo.s	.km
	addq.w	#1,d5
	cmp.w	#PFTB_KMAX+1,d5
	blo.w	.k
	move.l	#3,STATUS+8
.i:	stop	#$2700
	bra.s	.i

; VERTB handler of the margin runs: INTREQR is its very first read (the worst case).
; PFTB_HPAD (-D) places it at 16 n + PFTB_HPAD bytes (code placement changes its timing).
	ifd	PFTB_HPAD
	cnop	0,16
	ds.b	PFTB_HPAD
	endc
pftb_irq:
	move.w	$dff01e,-(sp)
	move.l	$dff004,-(sp)
	move.l	a0,-(sp)
	move.l	pftb_ptr,a0
	move.l	4(sp),(a0)+
	move.w	8(sp),(a0)+
	move.w	pftb_run,(a0)+
	move.l	a0,pftb_ptr
	move.l	(sp)+,a0
	addq.l	#6,sp
	move.w	#$0020,$dff09c
	move.w	#$0020,$dff09c
	addq.l	#1,STATUS+4
	rte

; stores the beam (double read) at (a4)+
pftb_t:
	movem.l	d0-d1,-(sp)
.r:	move.l	$04(a6),d0
	move.l	$04(a6),d1
	eor.l	d0,d1
	and.l	#$1ff00,d1		; both reads on the same line
	bne.s	.r
	move.l	d0,(a4)+
	movem.l	(sp)+,d0-d1
	rts

; 16 x pf_merge (16 lines, BG pft_te0, FG pft_te1, into cache entry 0), timed at (a4)+
pftb_merge16:
	movem.l	d0-d7/a0-a2,-(sp)
	bsr	pftb_t
	moveq	#PFTB_N-1,d6
.m:	move.w	d6,-(sp)
	lea	pft_te0,a0
	lea	pft_te1,a1
	lea	MAP_CCACHE,a2
	move.l	#$ffff0000,d4		; BG bank 5: planes 4, 6
	move.l	#$ffff0000,d5
	move.l	#$0000ffff,d2		; FG bank 10: planes 5, 7 (XOR the BG planes)
	eor.l	d4,d2
	move.l	#$0000ffff,d3
	eor.l	d5,d3
	moveq	#16-1,d7
	bsr	pf_merge
	move.w	(sp)+,d6
	dbf	d6,.m
	bsr	pftb_t
	movem.l	(sp)+,d0-d7/a0-a2
	rts

; PFTB_NM x pf_getcell: BG raw = attr (d6 >> 16) | tile i, FG raw = attr + 1 | tile i + 1,
; tiles = the store's first tiles (pftb_tiles); timed. a5 = MAP_PFDATA.
pftb_cells:
	movem.l	d0-d7/a0-a3,-(sp)
	bsr	pftb_tiles
	bsr	pftb_t
	lea	pftb_tlist,a3
	moveq	#PFTB_NM-1,d7
.c:	moveq	#0,d0
	move.w	(a3)+,d0
	or.l	d6,d0			; BG raw: attr d6 >> 16, tile
	moveq	#0,d1
	move.w	(a3),d1			; FG raw: the next tile, attr d6 >> 16 + 1
	move.l	d6,d4
	add.l	#$00010000,d4
	or.l	d4,d1
	move.l	d1,d4			; second FG cell (FG Y offset only)
	bsr	pf_getcell
	dbf	d7,.c
	bsr	pftb_t
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; pftb_tlist = the first 17 tile numbers of the store
pftb_tiles:
	movem.l	d0-d1/a0-a1,-(sp)
	move.l	pft_data+PH_TILETAB,a0
	lea	pftb_tlist,a1
	moveq	#0,d0
	moveq	#0,d1
.t:	cmp.w	#$ffff,(a0,d0.w*2)
	beq.s	.n
	move.w	d0,(a1)+
	addq.w	#1,d1
	cmp.w	#PFTB_N+1,d1
	bhs.s	.x
.n:	addq.w	#1,d0
	cmp.w	#16384,d0
	blo.s	.t
.x:	movem.l	(sp)+,d0-d1/a0-a1
	rts

; a long ABCD blit (minterm $CA, BLTPRI off): A, B = bitmap B, C, D = bitmap A,
; 48 words x 1,024 rows (about 3.6 frames)
pftb_blit:
	move.l	d0,-(sp)
	bsr	pftb_blitwait
	move.w	#$0fca,$40(a6)
	move.w	#0,$42(a6)
	move.l	#$ffffffff,$44(a6)
	move.l	#MAP_BMB,$50(a6)
	move.l	#MAP_BMB,$4c(a6)
	move.l	#MAP_BMA,$48(a6)
	move.l	#MAP_BMA,$54(a6)
	move.l	#0,$60(a6)
	move.l	#0,$64(a6)
	move.w	#1024,$5c(a6)
	move.w	#48,$5e(a6)
	move.l	(sp)+,d0
	rts

pftb_blitwait:
.w:	move.w	#$8240,$96(a6)		; DMAEN, BLTEN (a display list may have cleared it)
	tst.b	$02(a6)
	btst	#6,$02(a6)
	bne.s	.w
	rts

; d0 = variant 0-3, a1 = view: builds the list at PFTB_LIST. Out: d0 = its length in bytes.
pftb_list:
	movem.l	d1/a0,-(sp)
	lea	PFTB_LIST,a0
	tst.w	d0
	beq.s	.v0
	CMOVE	DMACON,DMAF_BLTEN,a0
	cmp.w	#3,d0
	beq.s	.v3
	CMOVE	INTREQ,PFTB_CLR,a0
	cmp.w	#2,d0
	bne.s	.h
	move.l	a1,-(sp)
	lea	pftb_pal,a1
	bsr	pf_palhdr
	move.l	(sp)+,a1
	bra.s	.h
.v3:	CMOVE	INTREQ,$0004,a0		; SOFT as the shown bit
	bsr	pf_header
	CMOVE	INTREQ,PFTB_SET,a0	; marker: the API's bit
	bra.s	.e
.v0:	CMOVE	INTREQ,PFTB_CLR,a0
.h:	bsr	pf_header
	CMOVE	INTREQ,$8004,a0		; marker: SOFT
.e:	CMOVE	COPJMP2,0,a0
	move.l	a0,d0
	sub.l	#PFTB_LIST,d0
	movem.l	(sp)+,d1/a0
	rts

; d0 = k, a1 = view: list v1 with k copper no-op moves (MOVE $1FE) between MOVE DMACON and
; MOVE INTREQ, at PFTB_LIST
pftb_klist:
	movem.l	d1/a0,-(sp)
	lea	PFTB_LIST,a0
	CMOVE	DMACON,DMAF_BLTEN,a0
	move.w	d0,d1
	bra.s	.n
.k:	CMOVE	$1fe,0,a0
.n:	dbf	d1,.k
	CMOVE	INTREQ,PFTB_CLR,a0
	bsr	pf_header
	CMOVE	COPJMP2,0,a0
	movem.l	(sp)+,d1/a0
	rts

	cnop	0,4
pftb_ptr:	dc.l	0
pftb_run:	dc.w	0
pftb_tile:	dc.w	0
pftb_tlist:	ds.w	PFTB_N+2
pftb_pal:	ds.w	256
pft_te0:	ds.b	MAP_TE_SIZE
pft_te1:	ds.b	MAP_TE_SIZE
pft_te2:	ds.b	MAP_TE_SIZE
	endc

	cnop	0,4
pft_held:	ds.l	64		; procedural VRAM: world column per tilemap column, FG, BG
pft_lastimg:	dc.l	-1
pft_rev:	ds.b	256

; ------------------------------------------------------------------ modules
	cnop	0,4
	include	"src/hal/stub/blit.s"
	ifne	PFT_GFXSTUB
	include	"src/hal/stub/gfx.s"
	endc
	cnop	0,4
	include	"src/hal/pf.s"
	endc				; pf mode

; ------------------------------------------------------------------ data
	cnop	0,4
	ifeq	PFT_PF
rtab_ptr:	dc.l	0
	endc
shown:		dc.w	0
in_stop:	dc.b	0
	even
	ifeq	PFT_PF
	cnop	0,4
bufdesc:
	dc.l	BUF_A+SLACK, $c0000000, LIST_A
	dcb.l	24,$80000000
	dc.l	BUF_B+SLACK, $c0000000, LIST_B
	dcb.l	24,$80000000
	endc

	cnop	0,8
pft_data:	incbin	"pftest_data.bin"
