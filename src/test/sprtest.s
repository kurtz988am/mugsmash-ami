; Mug Smashers Amiga - M2 T3 standalone test of the sprite renderer (src/hal/spr.s, gfx.s).
; Build and run: tools/amiga/sprtest.py (it writes the data blob and assembles this file with
; the generated build/m2/gen/m2map.i, src/hal/m2api.i and the direct-mode blit stub).
; Holds no game data; every tile, piece list and scroll value comes from the data blob, built
; under build/ from the user's ROMs and MAME captures.
;
; What it does (docs/spr-renderer.md 9):
;  1. Copies the blob's tile store to MAP_STORE_DIR (S1) and its blank flags to MAP_BLANK.
;  2. Fills the clean background with a synthetic pattern defined by the byte offset from the
;     bitmap base (word at offset o = high word of (o / 2) x $9E3779B1), which is consistent
;     with the shear layout by construction, and copies it into both display buffers.
;  3. Optional bench (header flags bit 0): gfx_decode of a tile list with each flip
;     combination into the log area (checked by the runner), then timed loops: gfx_decode,
;     the ZX0 step alone and the c2p step alone, with the blitter idle and while an ABCD blit
;     runs (BBUSY checked after each loop).
;  4. Replay: each snapshot of the stream writes its sprite-buffer entries (and, for tick-end
;     snapshots, the game's record list, end pointer, list flag and high-water pointer), takes
;     a snapshot (spr_snap), renders it into the buffer not on screen in bq direct mode
;     (test pf_prepare, spr_prepare, test pf_emit, spr_emit), builds the buffer's display
;     list and selects it (bq_end). The next snapshot waits until the list is on screen.
;     Each display list writes COLOR00 = snapshot number & $FFF above line 50 (the stripe), so
;     every screenshot names the snapshot it shows.
;  5. Logs per render (TLOG): counts, plan checksums, phase timings (r_now, CCK).
;
; The test playfield (pf_*): three views (A, B, clean) with a common origin; per buffer, the
; word columns of its last render; a render copies every column that entered the window from
; the clean background (bq_copy8, 1 word x 240 lines) and lists it in the dirty list; the first
; render into a buffer copies the whole window and sets PDF_ALL. The display header follows
; m2-design 3.2.
;
; Status block (STATUS): +0 'SPT1', +4 l VERTB count, +8 l phase (1 init, 2 bench, 3 replay,
; 4 done), +12 l snapshot being rendered, +16 l renders done, +20 l shown-bit wait timeouts,
; +24 l bench results address, +28 l bench words.
; Blob (TD = $110000): +0 'SPTD', +4 l snapshots, +8 l stream offset, +12 l store offset,
; +16 l store size, +20 l blank offset, +24 l ORGX, +28 w BV_Y, +30 w flags (bit 0 bench),
; +32 l bench list offset, +36 w bench tiles, +38 w bench repeats, +40 l bench gfx-set flags.
; Stream record: +0 l world X, +4 w entry writes, +6 w records, +8 w src (0 tick end, 1 VERTB),
; +10 w flags (bit 0 list flag), +12 w high-water entry, +14 w pad; then the writes (8 bytes:
; w entry, b X, attr, tile hi, tile lo, Y, b high byte for words 0-4), then the records
; (5 bytes each), padded to a word.

	machine	68020

	include	"m2api.i"

TD		= $110000		; data blob (appended by the runner)
TLOG		= MAP_WRAM+$4000	; per-render log, TLOG_SIZE bytes per render (above the game's
TLOG_SIZE	= 160			;   globals and record list the tick-end snapshots write)
TLOG_N		= 300			; below the sprite buffer at $1D0000
TRAST		= MAP_S3+$e000		; debug: NEED and COV rasters of render TRAST_R (2 x 960 bytes)
	ifnd	TRAST_R
TRAST_R		= -1
	endc
	ifnd	SPRT_PREFETCH
SPRT_PREFETCH	= 0			; 1: spr_prefetch between spr_snap and spr_prepare
	endc
TBENCH		= MAP_S3		; bench output: decoded tiles (4 x 160 bytes per tile)
TBLITBUF	= MAP_S3+$10000		; 128-byte target of the bench's ABCD blit
PAT_K		= $9e3779b1

	org	MAP_LOADADDR
	dc.b	'MUGP'
	dc.l	MAP_LOADADDR
start:
	lea	CUSTOM,a6
	move.w	#$7fff,INTENA(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,DMACON(a6)
	lea	STATUS,a5
	move.l	a5,a0
	move.w	#$400/4-1,d0
.cs:	clr.l	(a0)+
	dbf	d0,.cs
	move.l	#'SPT1',(a5)
	move.l	#1,8(a5)
	; 1. blobs: store -> S1, blank flags -> MAP_BLANK
	lea	TD,a4
	cmp.l	#'SPTD',(a4)
	bne.w	t_halt
	move.l	12(a4),d0
	lea	(a4,d0.l),a0
	lea	MAP_STORE_DIR,a1
	move.l	16(a4),d0
	addq.l	#3,d0
	lsr.l	#2,d0
	bsr	copyl
	move.l	20(a4),d0
	lea	(a4,d0.l),a0
	lea	MAP_BLANK,a1
	move.l	#MAP_BLANK_SIZE/4,d0
	bsr	copyl
	; log area
	lea	TLOG,a0
	move.l	#TLOG_N*TLOG_SIZE/4-1,d0
.cl:	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.cl
	; 2. clean background pattern, both display buffers
	bsr	fill_clean
	lea	MAP_CLEAN,a0
	lea	MAP_BMA,a1
	move.l	#MAP_BMA_SIZE/4,d0
	bsr	copyl
	lea	MAP_CLEAN,a0
	lea	MAP_BMB,a1
	move.l	#MAP_BMB_SIZE/4,d0
	bsr	copyl
	; renderer state the modules read: export (pal2bank identity), stats
	lea	MAP_RSTATE,a0
	move.w	#MAP_RSTATE_SIZE/4-1,d0
.cr:	clr.l	(a0)+
	dbf	d0,.cr
	lea	MAP_R_EXPORT,a0
	move.l	#EX_MAGIC_V,EX_MAGIC(a0)
	move.w	#EX_VERSION_V,EX_VERSION(a0)
	move.w	#ES_SIZE,EX_SLOTSIZE(a0)
	lea	EX_PAL2BANK(a0),a1
	moveq	#PAL2BANK_SIZE-1,d0
	moveq	#0,d1
.p2:	move.b	d1,(a1)+
	addq.b	#1,d1
	and.b	#15,d1
	dbf	d0,.p2
	move.l	#MAP_R_STATS,EX_STATS(a0)
	lea	MAP_R_STATS,a0
	move.l	#MAP_R_LOG,RT_LOG(a0)
	move.l	#MAP_R_LOG,RT_CURLOG(a0)	; one record, reused by every render
	; views
	bsr	pf_init
	moveq	#BQ_DIRECT,d0
	bsr	bq_init
	bsr	gfx_init
	bsr	spr_init
	; display: palette, list A for snapshot 0's scroll, copper, VERTB
	bsr	set_palette
	lea	TD,a0			; first stream record: its world X
	move.l	TD+8,d0
	move.l	(a0,d0.l),d0
	moveq	#PV_A,d1
	bsr	pf_setwx
	moveq	#PV_A,d0
	move.w	#$fff,d1
	bsr	build_list
	moveq	#PV_B,d1
	lea	TD,a0
	move.l	TD+8,d0
	move.l	(a0,d0.l),d0
	bsr	pf_setwx
	lea	MAP_COP_IDLE,a0
	move.l	#COP_END,(a0)
	move.l	#MAP_COP_IDLE,COP2LC(a6)
	move.l	#MAP_COP_LIST_A,COP1LC(a6)
	move.w	#0,COPCON(a6)
	move.w	d0,COPJMP1(a6)
	move.w	#DMAF_SETCLR|DMAF_DMAEN|DMAF_BPLEN|DMAF_COPEN|DMAF_BLTEN,DMACON(a6)
	move.l	#vbl_irq,$6c.w
	move.w	#$7fff,INTREQ(a6)
	move.w	#$c020,INTENA(a6)	; INTEN | VERTB
	move.w	#$2000,sr
	bsr	wait_frame
	bsr	wait_frame
	; 3. bench
	btst	#0,TD+31
	beq.s	.nb
	move.l	#2,8(a5)
	bsr	bench
.nb:	; 4. replay
	move.l	#3,8(a5)
	bsr	replay
	move.l	#4,8(a5)
.done:	stop	#$2000
	bra.s	.done
t_halt:	move.l	#$dead0000,8(a5)
.h:	bra.s	.h

; copyl: a0 -> a1, d0.l longs (> 0)
copyl:	subq.l	#1,d0
.c:	move.l	(a0)+,(a1)+
	subq.l	#1,d0
	bpl.s	.c
	rts

; ---------------------------------------------------------------- clean background
; word at byte offset o from MAP_CLEAN_BASE (o even, may be negative) = high word of the low
; 32 bits of (o asr 1) x PAT_K
fill_clean:
	lea	MAP_CLEAN,a0
	move.l	#MAP_CLEAN-MAP_CLEAN_BASE,d1	; byte offset of the first word
	move.l	#MAP_CLEAN_SIZE/2-1,d2
	move.l	#PAT_K,d3
.f:	move.l	d1,d0
	asr.l	#1,d0
	mulu.l	d3,d0
	swap	d0
	move.w	d0,(a0)+
	addq.l	#2,d1
	subq.l	#1,d2
	bpl.s	.f
	rts

; ---------------------------------------------------------------- palette: $RGF debug colours
set_palette:
	moveq	#0,d2
	moveq	#8-1,d3
.bank:	move.w	d2,d0
	lsl.w	#8,d0
	and.w	#$e000,d0
	or.w	#$0c00,d0
	move.w	d0,BPLCON3(a6)
	lea	COLOR00(a6),a0
	moveq	#32-1,d4
.c:	move.w	d2,d0
	lsr.w	#4,d0
	lsl.w	#8,d0
	move.w	d2,d1
	and.w	#15,d1
	lsl.w	#4,d1
	or.w	d1,d0
	or.w	#$f,d0
	move.w	d0,(a0)+
	addq.w	#1,d2
	dbf	d4,.c
	dbf	d3,.bank
	move.w	#$0c00,BPLCON3(a6)
	rts

; ---------------------------------------------------------------- VERTB
vbl_irq:
	movem.l	d0/a0,-(sp)
	lea	CUSTOM,a0
	addq.l	#1,STATUS+4
	moveq	#0,d0
	btst	#R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a0)	; any bit (T6)
	beq.s	.a
	moveq	#1,d0
.a:	move.w	d0,shown
	move.w	#$0020,INTREQ(a0)
	move.w	#$0020,INTREQ(a0)
	movem.l	(sp)+,d0/a0
	rte

wait_frame:
	move.l	d0,-(sp)
	move.l	STATUS+4,d0
.w:	cmp.l	STATUS+4,d0
	beq.s	.w
	move.l	(sp)+,d0
	rts

; ---------------------------------------------------------------- r_now (test version)
; d0.l = VERTB count x 71,051 + line x 227 + hpos. Call with VERTB masked (spr.s raises the
; level itself). r_cpu (m2api.i, T6) = r_now: this test never suspends a planning.
r_cpu:
r_now:
	movem.l	d1-d2/a0,-(sp)
	lea	CUSTOM,a0
.rd:	move.l	VPOSR(a0),d0
	move.l	VPOSR(a0),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0
	bne.s	.rd
	moveq	#0,d2
	move.b	d1,d2
	lsr.l	#8,d1
	and.l	#$1ff,d1
	move.l	STATUS+4,d0
	btst	#5,INTREQR+1(a0)	; a VERTB not counted yet
	beq.s	.np
	cmp.w	#156,d1
	bhs.s	.np
	addq.l	#1,d0
.np:	mulu.l	#CCK_FRAME,d0
	mulu.w	#CCK_LINE,d1
	add.l	d1,d0
	add.l	d2,d0
	movem.l	(sp)+,d1-d2/a0
	rts
tnow:					; d0 = r_now with VERTB masked
	move.w	sr,-(sp)
	ori.w	#$0300,sr
	bsr	r_now
	move.w	(sp)+,sr
	rts

; ================================================================ test playfield (pf_*)
pf_init:
	movem.l	d0/a0,-(sp)
	lea	tpf_views,a0
	moveq	#3*BV_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	tpf_views,a0
	move.l	#MAP_BMA_BASE,BV_BASE(a0)
	move.w	#PV_A,BV_ID(a0)
	move.l	#MAP_BMB_BASE,BV_BASE+BV_SIZE(a0)
	move.w	#PV_B,BV_ID+BV_SIZE(a0)
	move.l	#MAP_CLEAN_BASE,BV_BASE+2*BV_SIZE(a0)
	move.w	#PV_CLEAN,BV_ID+2*BV_SIZE(a0)
	moveq	#3-1,d0
.v:	move.l	TD+24,BV_ORGX(a0)
	move.w	TD+28,BV_Y(a0)
	lea	BV_SIZE(a0),a0
	dbf	d0,.v
	clr.l	tpf_cols		; no columns held by either buffer
	move.w	#-1,tpf_held
	move.w	#-1,tpf_held+2
	movem.l	(sp)+,d0/a0
	rts

pf_view:				; d0.w = PV_*: a0 = view
	move.l	d0,-(sp)
	and.w	#3,d0
	mulu.w	#BV_SIZE,d0
	lea	tpf_views,a0
	add.l	d0,a0
	move.l	(sp)+,d0
	rts

pf_setwx:				; d0.l = world X of window pixel 0, d1.w = view
	movem.l	d0/a0,-(sp)
	move.l	d0,-(sp)
	move.w	d1,d0
	bsr	pf_view
	move.l	(sp)+,d0
	move.l	d0,BV_WX(a0)
	movem.l	(sp)+,d0/a0
	rts

; pf_prepare: a1 = target view: the dirty list of the columns that entered its window since
; its last render (all of them and PDF_ALL for its first render). Out a2 = dirty list.
pf_prepare:
	movem.l	d0-d7/a0-a1,-(sp)
	lea	tpf_dirty,a2
	clr.l	PD_COUNT(a2)
	moveq	#1,d7
	and.w	BV_ID(a1),d7		; buffer
	move.l	BV_WX(a1),d0
	sub.l	BV_ORGX(a1),d0
	move.l	d0,d1
	asr.l	#4,d0			; c0
	add.l	#WIN_W-1,d1
	asr.l	#4,d1			; c1
	lea	tpf_held,a0
	tst.w	(a0,d7.w*2)
	bpl.s	.old
	move.w	#PDF_ALL,PD_FLAGS(a2)
	lea	tpf_c0,a0		; the held range: empty
	move.l	#$7fff0000,d2
	move.l	d2,(a0,d7.w*4)
.old:	lea	tpf_c0,a0
	move.w	(a0,d7.w*4),d2		; held c0 .. c1 (c0 > c1: none)
	move.w	2(a0,d7.w*4),d3
	lea	PD_ENTRY(a2),a0
	move.w	d0,d4
.c:	cmp.w	d1,d4
	bgt.s	.e
	cmp.w	d2,d4
	blt.s	.new
	cmp.w	d3,d4
	ble.s	.n
.new:	move.w	d4,PDE_X(a0)
	move.w	BV_Y(a1),PDE_Y(a0)
	move.w	#1,PDE_W(a0)
	move.w	#WIN_H,PDE_H(a0)
	addq.l	#PDE_SIZE,a0
	addq.w	#1,PD_COUNT(a2)
.n:	addq.w	#1,d4
	bra.s	.c
.e:	lea	tpf_c0,a0
	move.w	d0,(a0,d7.w*4)
	move.w	d1,2(a0,d7.w*4)
	lea	tpf_held,a0
	move.w	#1,(a0,d7.w*2)
	movem.l	(sp)+,d0-d7/a0-a1
	rts

; pf_emit: a1 = target view: copy the listed columns from the clean background.
pf_emit:
	movem.l	d0-d3/a0-a3,-(sp)
	lea	tpf_dirty,a2
	move.w	PD_COUNT(a2),d3
	lea	PD_ENTRY(a2),a3
	subq.w	#1,d3
	bmi.s	.x
	pea	0.w
	moveq	#PV_CLEAN,d0
	bsr	pf_view
	move.l	BV_BASE(a0),(sp)
.c:	moveq	#0,d1
	move.w	PDE_Y(a3),d1
	mulu.w	#MAP_BM_LINE,d1
	move.w	PDE_X(a3),d0
	ext.l	d0
	add.l	d0,d0
	add.l	d0,d1			; offset
	move.l	(sp),a0
	add.l	d1,a0
	move.l	BV_BASE(a1),d2
	add.l	d1,d2
	move.l	a1,-(sp)
	move.l	d2,a1
	move.w	PDE_W(a3),d0
	move.w	PDE_H(a3),d1
	bsr	bq_copy8
	move.l	(sp)+,a1
	addq.l	#PDE_SIZE,a3
	dbf	d3,.c
	addq.l	#4,sp
.x:	movem.l	(sp)+,d0-d3/a0-a3
	rts

pf_snap:
pf_commit:
	rts

; build_list: d0.w = view (PV_A, PV_B), d1.w = stripe colour (snapshot number & $FFF).
; MOVE INTREQ (shown bit), the stripe, the header of m2-design 3.2, the border at line 50.
build_list:
	movem.l	d0-d4/a0-a1,-(sp)
	move.w	d0,d4
	bsr	pf_view
	move.l	a0,a1
	lea	MAP_COP_LIST_A,a0
	move.l	#(INTREQ<<16)|R_SHOWN_CLR,d2
	tst.w	d4
	beq.s	.a
	lea	MAP_COP_LIST_B,a0
	move.l	#(INTREQ<<16)|R_SHOWN_SET,d2
.a:	move.l	d2,(a0)+
	CMOVE	BPLCON3,$0c00,a0
	move.w	#COLOR00,(a0)+
	move.w	d1,(a0)+
	CMOVE	BPLCON0,DISP_BPLCON0,a0
	CMOVE	BPLCON2,DISP_BPLCON2,a0
	CMOVE	BPLCON4,DISP_BPLCON4,a0
	CMOVE	FMODE,DISP_FMODE,a0
	CMOVE	DIWSTRT,DISP_DIWSTRT,a0
	CMOVE	DIWSTOP,DISP_DIWSTOP,a0
	CMOVE	DDFSTRT,DISP_DDFSTRT,a0
	CMOVE	DDFSTOP,DISP_DDFSTOP,a0
	CMOVE	BPL1MOD,DISP_BPLMOD,a0
	CMOVE	BPL2MOD,DISP_BPLMOD,a0
	move.l	BV_WX(a1),d0
	sub.l	BV_ORGX(a1),d0		; x
	move.l	d0,d1
	neg.l	d1
	and.w	#63,d1			; d = (-x) & 63
	move.w	d1,d2
	and.w	#15,d2
	mulu.w	#$11,d2
	lsr.w	#4,d1
	and.w	#3,d1
	mulu.w	#$4400,d1
	or.w	d1,d2
	move.w	#BPLCON1,(a0)+
	move.w	d2,(a0)+
	subq.l	#1,d0			; pointer = base + 8 ((x - 1) asr 6) + 384 Y + 48 p
	asr.l	#6,d0
	lsl.l	#3,d0
	add.l	BV_BASE(a1),d0
	moveq	#0,d1
	move.w	BV_Y(a1),d1
	mulu.w	#MAP_BM_LINE,d1
	add.l	d1,d0
	move.w	#BPL1PT,d1
	moveq	#8-1,d3
.p:	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	add.l	#MAP_BM_ROW,d0
	dbf	d3,.p
	CWAIT	50,0,a0
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	CMOVE	COLOR00,$00f,a0
	move.l	#COP_END,(a0)+
	movem.l	(sp)+,d0-d4/a0-a1
	rts

; ================================================================ replay
replay:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	STATUS,a5
	lea	TD,a4
	add.l	TD+8,a4			; a4 = stream
	moveq	#0,d7			; d7 = snapshot index
.s:	cmp.l	TD+4,d7
	bhs.w	.x
	move.l	d7,12(a5)
	; target buffer: renders alternate B, A, B, ...; wait until it is not on screen
	moveq	#1,d6
	and.w	d7,d6
	eor.w	#1,d6			; d6 = target (render 0 -> B)
	move.l	4(a5),d5
	add.l	#50,d5
.w:	cmp.w	shown,d6
	bne.s	.go
	cmp.l	4(a5),d5
	bhi.s	.w
	addq.l	#1,20(a5)		; timeout (counted; the run goes on)
.go:	; apply the record: entry writes, records, game flags
	move.l	(a4)+,d0		; world X
	move.w	d6,d1
	bsr	pf_setwx
	move.w	(a4)+,d2		; writes
	move.w	(a4)+,d3		; records
	move.w	(a4)+,d4		; src
	move.w	(a4)+,d5		; flags
	moveq	#0,d1
	move.w	(a4)+,d1		; high-water entry
	addq.l	#2,a4
	lsl.l	#4,d1
	add.l	#MAP_SPRBUF,d1
	lea	MAP_GAME_WRAM,a0
	move.l	d1,$c76(a0)
	move.b	d5,$19e(a0)
	subq.w	#1,d2
	bmi.s	.nw
.wr:	move.w	(a4)+,d0		; entry
	lsl.w	#4,d0
	lea	MAP_SPRBUF,a1
	add.w	d0,a1
	moveq	#0,d0
	move.b	5(a4),d0		; high byte pattern for words 0-4 (residue, masked away)
	lsl.w	#8,d0
	moveq	#5-1,d1
	move.l	a4,a2
.wb:	move.b	(a2)+,d0
	move.w	d0,(a1)+
	dbf	d1,.wb
	clr.l	(a1)+
	clr.w	(a1)+
	addq.l	#6,a4
	dbf	d2,.wr
.nw:	lea	MAP_GAME_WRAM+$c7a,a1	; records and end pointer
	move.w	d3,d0
	mulu.w	#5,d0
	move.l	a1,d1
	add.l	d0,d1
	move.l	d1,MAP_GAME_WRAM+$168
	subq.w	#1,d0
	bmi.s	.nr
.rc:	move.b	(a4)+,(a1)+
	dbf	d0,.rc
.nr:	move.l	a4,d0
	addq.l	#1,d0
	and.l	#-2,d0
	move.l	d0,a4
	; snapshot
	lea	MAP_R_SNAP,a0
	move.l	d7,d0
	addq.l	#1,d0
	move.l	d0,SN_TAG(a0)
	move.l	d7,SN_TICK(a0)
	move.w	d4,SN_SRC(a0)
	move.l	d7,SN_INDEX(a0)
	move.l	d7,d0
	divu.w	#3,d0
	swap	d0
	and.l	#3,d0
	moveq	#13,d1
	lsl.l	d1,d0
	add.l	#MAP_PIECES,d0
	move.l	d0,SN_PIECES(a0)
	clr.w	SN_FLAGS(a0)
	move.l	#MAP_R_LOG,SN_LOG(a0)
	bsr	spr_snap
	ifne	SPRT_PREFETCH
	bsr	spr_prefetch
	endc
	; render into the target buffer
	move.w	d6,d0
	bsr	pf_view
	move.l	a0,a1
	lea	MAP_R_SNAP,a0
	move.w	d6,d0
	bsr	bq_begin
	bsr	pf_prepare
	bsr	spr_prepare
	bsr	pf_emit
	bsr	spr_emit
	bsr	tnow
	move.l	d0,tlast_end
	move.w	d6,d0
	move.w	d7,d1
	and.w	#$fff,d1
	bsr	build_list
	lea	MAP_COP_LIST_A,a0
	tst.w	d6
	beq.s	.la
	lea	MAP_COP_LIST_B,a0
.la:	move.w	d7,d0
	bsr	bq_end
	bsr	tlog
	addq.l	#1,16(a5)
	addq.l	#1,d7
	bra.w	.s
.x:	bsr	wait_frame
	bsr	wait_frame
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; tlog: render d7's log record (TLOG + 128 x (d7 mod TLOG_N)).
tlog:
	movem.l	d0/a0-a1,-(sp)
	move.l	d7,d0
	cmp.l	#TLOG_N,d0
	bhs.w	.nr0			; (the runner never sends more snapshots than records)
	mulu.w	#TLOG_SIZE,d0
	lea	TLOG,a0
	add.l	d0,a0
	lea	SPR_DATA,a1
	move.l	d7,(a0)+			; 0
	move.l	STATUS+4,(a0)+			; 4 frame
	move.l	SV_R_TACC(a1),(a0)+		; 8 TACC, TMISS
	move.l	SV_R_OACC(a1),(a0)+		; 12 OACC, OMISS
	move.l	SV_R_DRAWN(a1),(a0)+		; 16 DRAWN, NOBJ
	move.l	SV_R_ISO(a1),(a0)+		; 20 ISO, HDRAWN
	move.l	SV_R_REST(a1),(a0)+		; 24
	move.l	SV_R_RSUM(a1),(a0)+		; 28
	move.l	SV_R_DSUM(a1),(a0)+		; 32
	move.l	SV_R_NCOMP(a1),(a0)+		; 36 NCOMP, NBLIT
	move.l	SV_T_SNAP(a1),(a0)+		; 40
	move.l	SV_T_GROUP(a1),(a0)+		; 44
	move.l	SV_T_PLAN(a1),(a0)+		; 48
	move.l	SV_T_CACHE(a1),(a0)+		; 52
	move.l	SV_T_DEC(a1),(a0)+		; 56
	move.l	SV_T_MCOMP(a1),(a0)+		; 60
	move.l	SV_T_EM23(a1),(a0)+		; 64
	move.l	SV_T_EM5(a1),(a0)+		; 68
	move.l	SV_R_HREST(a1),(a0)+		; 72
	move.l	SV_R_WDRAW(a1),(a0)+		; 76
	move.l	SV_R_HDRAW(a1),(a0)+		; 80
	moveq	#0,d0
	move.w	MAP_R_SNAP+SN_NPIECES,d0
	move.l	d0,(a0)+			; 84
	move.l	SV_C_VFAIL(a1),(a0)+		; 88
	move.l	SV_C_TSKIP(a1),(a0)+		; 92
	move.l	SV_C_OOVF(a1),(a0)+		; 96
	move.l	SV_C_LOVER(a1),(a0)+		; 100
	move.l	SV_C_AOVER(a1),(a0)+		; 104
	move.l	SV_C_FREST(a1),(a0)+		; 108
	move.l	SV_C_TERR(a1),(a0)+		; 112
	move.w	SV_FULL(a1),(a0)+		; 116
	move.w	MAP_R_SNAP+SN_FLAGS,(a0)+	; 118
	move.l	MAP_R_LOG+RL_WORDS,(a0)+	; 120 blit words (stub count)
	move.w	MAP_R_LOG+RL_BLOCKS,(a0)+	; 124 blits
	move.w	SV_C_BIG+2(a1),(a0)+		; 126 big renders (low word)
	move.l	SV_T_MATCH(a1),(a0)+		; 128
	move.l	SV_T_DIRTY(a1),(a0)+		; 132
	move.l	SV_T_ISO(a1),(a0)+		; 136
	move.l	SV_T_RAST(a1),(a0)+		; 140
	move.l	SV_T_HUD(a1),(a0)+		; 144
	move.l	SV_T_PF(a1),(a0)+		; 148
	move.l	SV_C_PFUSE(a1),(a0)+		; 152
	clr.w	MAP_R_LOG+RL_BLOCKS
	clr.l	MAP_R_LOG+RL_WORDS
	cmp.l	#TRAST_R,d7		; debug copy of the restore rasters
	bne.s	.nr
	lea	RAST_NEED(a1),a0
	lea	TRAST,a1
	move.w	#2*WIN_H-1,d0
.rc:	move.l	(a0)+,(a1)+
	dbf	d0,.rc
.nr:	movem.l	(sp)+,d0/a0-a1
	rts
.nr0:	movem.l	(sp)+,d0/a0-a1
	rts

; ================================================================ bench (measurement 4)
; Results at TBENCH+$C000 (bench words, l each): for each of 8 loops: CCK total, items, BBUSY
; at the end (blit loops). Loops: 0 gfx_decode no flip, 1 flip x, 2 ZX0 only, 3 line pass only
; (gfx_pass, no flip), 4 line pass flip x; 5-7 = 0, 1, 2 while an ABCD blit runs.
BENCH_RES	= TBENCH+$c000
bench:
	movem.l	d0-d7/a0-a6,-(sp)
	; correctness: every tile with flags 0, X, Y, XY into TBENCH (640 bytes per tile)
	lea	TD,a3
	add.l	TD+32,a3		; tile list (words)
	move.w	TD+36,d7
	subq.w	#1,d7
	lea	TBENCH,a2
.t:	move.w	(a3)+,d5
	moveq	#0,d4
.f:	move.l	a2,a0
	move.w	d5,d0
	move.w	d4,d1
	or.w	TD+42,d1		; tile set
	bsr	gfx_decode
	lea	MAP_TE_SIZE(a2),a2
	addq.w	#1,d4
	cmp.w	#4,d4
	blo.s	.f
	dbf	d7,.t
	lea	BENCH_RES,a4
	move.l	a4,STATUS+24
	moveq	#0,d6			; loop number
.lp:	bsr	wait_frame
	cmp.w	#5,d6
	blo.s	.nob
	bsr	bench_blit		; start the ABCD blit
.nob:	bsr	tnow
	move.l	d0,-(sp)
	move.w	TD+38,d5		; repeats
	cmp.w	#5,d6
	blo.s	.r1
	moveq	#1,d5			; while the blit runs: one repeat (the blit must outlast it)
.r1:	moveq	#0,d3			; items
.rp:	lea	TD,a3
	add.l	TD+32,a3
	move.w	TD+36,d7
	cmp.w	#5,d6
	blo.s	.nl
	cmp.w	#32,d7			; while the blit runs: 32 tiles per repeat at most
	bls.s	.nl
	moveq	#32,d7
.nl:	subq.w	#1,d7
.it:	move.w	(a3)+,d0
	lea	TBENCH+$d000,a0
	move.w	d6,d1
	cmp.w	#5,d1
	blo.s	.k
	subq.w	#5,d1
.k:	bsr	bench_one
	addq.l	#1,d3
	dbf	d7,.it
	subq.w	#1,d5
	bgt.s	.rp
	bsr	tnow
	sub.l	(sp)+,d0
	move.l	d0,(a4)+
	move.l	d3,(a4)+
	moveq	#0,d0
	btst	#DMAB_BBUSY-8,DMACONR(a6)
	sne	d0
	move.l	d0,(a4)+
	bsr	bq_wait
	addq.w	#1,d6
	cmp.w	#8,d6
	blo.w	.lp
	move.l	#24,STATUS+28
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; bench_one: d1 = kind (0 decode, 1 decode flip x, 2 ZX0 only, 3 line pass, 4 line pass flip x), d0 = tile,
; a0 = output
bench_one:
	movem.l	d0-d7/a0-a6,-(sp)
	cmp.w	#2,d1
	bhs.s	.part
	or.w	TD+42,d1
	bsr	gfx_decode
	movem.l	(sp)+,d0-d7/a0-a6
	rts
.part:	cmp.w	#2,d1
	bne.s	.pass
	; ZX0 only: the block of tile d0 (sprite set) into the block buffer
	lea	MAP_STORE_DIR,a2
	move.l	SD_SPR_PAGES(a2),a3
	move.l	SD_SPR_BLOCKS(a2),a5
	moveq	#0,d2
	move.w	d0,d2
	lsr.w	#6,d2
	move.l	(a3,d2.w*4),a3
	moveq	#63,d2
	and.w	d0,d2
	move.w	(a3,d2.w*2),d2
	and.l	#$ffff,d2
	move.l	(a5,d2.l*4),a0
	lea	gfx_tbuf,a1
	bsr	gfx_unzx0
	movem.l	(sp)+,d0-d7/a0-a6
	rts
.pass:	moveq	#0,d7			; the line pass alone, on the block the buffer holds
	cmp.w	#4,d1
	bne.s	.p1
	moveq	#GFX_FLIPX,d7
.p1:	bsr.s	.p2
	movem.l	(sp)+,d0-d7/a0-a6
	rts
.p2:	movem.l	d1-d7/a0-a2,-(sp)	; gfx_decode's frame (GFX_REGS): a0 = the destination
	bra	gfx_pass

; bench_blit: an ABCD blit of 64 words x 1,024 lines on a 128-byte area (modulos -128), about
; 4.5 frames long
bench_blit:
	movem.l	d0/a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$0fca0000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	#TBLITBUF,BLTCPT(a6)
	move.l	#TBLITBUF,BLTBPT(a6)
	move.l	#TBLITBUF,BLTAPT(a6)
	move.l	#TBLITBUF,BLTDPT(a6)
	move.w	#-128,BLTCMOD(a6)
	move.w	#-128,BLTBMOD(a6)
	move.w	#-128,BLTAMOD(a6)
	move.w	#-128,BLTDMOD(a6)
	move.w	#1024,BLTSIZV(a6)
	move.w	#64,BLTSIZH(a6)		; starts the blit
	movem.l	(sp)+,d0/a6
	rts

	cnop	0,4
shown:		dc.w	0
		dc.w	0
tlast_end:	dc.l	0
tpf_c0:		ds.l	2		; per buffer: held c0.w, c1.w
tpf_cols:	dc.l	0
tpf_held:	ds.w	2
tpf_views:	ds.b	3*BV_SIZE
tpf_dirty:	ds.b	PD_ENTRY+PDE_SIZE*64

; ================================================================ modules under test
	cnop	0,4
	include	"src/hal/stub/blit.s"
	cnop	0,4
	include	"src/hal/spr.s"
	cnop	0,4
	include	"src/hal/gfx.s"
	cnop	0,4
payload_end:
	ifgt	payload_end-TD
	fail	"sprtest.s: the payload code reaches the data blob"
	endc
