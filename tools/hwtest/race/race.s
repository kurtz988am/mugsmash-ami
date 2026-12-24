; Mug Smashers Amiga - benchmark disk: the blit race test (c3, build/perf/i4s3/c3_note.md).
; bench.py build --race N (BN_RACE = rounds): bench_go's first call branches to bn_race instead of
; preparing a game run. The blocks are the game's: bq_begin, bq_object per object, bq_end, bq_submit,
; bq_start (src/hal/blit.s), run by the copper under the game's display list A (r_init), with the
; vblank restart and the BLTEN clear at line 0; this loop sets BLTEN as r_blten does.
; Buffer A (MAP_BMA, the displayed bitmap) is filled with ones; the objects have data 0 and a solid
; mask, so every plane writes zeros under the shifted mask. Expected picture: MAP_CLEAN (CPU model).
RC_BLK		= MAP_BMB+$1000		; counter block (chip RAM: the harness reads it)
RC_SLOT		= MAP_BMB		; the objects' source slot (5 rows: 4 data, mask)
RC_E		= MAP_CLEAN		; expected picture, the layout of MAP_BMA
RC_ED		= MAP_CLEAN-MAP_BMA
RC_W		= 3			; the HUD timer's shape: 4-word blits x 32 lines, shift 4
RC_H		= 32
RC_SHIFT	= 4
RC_NC		= 3			; grid: columns (words RC_X0 + RC_PX c), rows (lines RC_Y0 + RC_PY r)
RC_NR		= 6
RC_X0		= 1
RC_PX		= 8
RC_Y0		= 8
RC_PY		= 40
RC_NOBJ		= RC_NC*RC_NR
RC_MAXOBJ	= 128			; objects at most (shape 1; two chain buffers hold about 140)
RB_MAGIC	= 0			; l 'RACE'
RB_STATE	= 4			; l 1 running, 2 finished, 3 a chain did not end
RB_ROUNDS	= 8
RB_BLOCKS	= 12
RB_DISP		= 16
RB_MISS		= 20
RB_OTHER	= 24
RB_PLANE	= 28			; 8 l: events by plane
RB_OFFS		= 60			; 8 x (l offset, l count)
RB_OREST	= 124			; l events with a ninth offset
RB_NEV		= 128			; l events
RB_TMO		= 132
RB_DMACON	= 136			; w DMACONR while a chain runs
RB_EV		= 160			; 32 x 16: l round, w object, w plane, l offset (0: none), w W, w H
RB_SIZE		= 160+32*16
RC_TSIZE	= RB_NEV-RB_ROUNDS	; a configuration's counters (120 bytes)
RC_NCFG		= 8			; configurations: the entries of rc_cfgs
RC_SCR		= MAP_BMB+$2000		; H1: the CPU's chip-RAM scratch area (64 bytes)
rc_obj		= MAP_BMB+$3000		; the objects' records (BO_SIZE x RC_MAXOBJ = 4 KB; the resident image has no room)
RC_SHOW		= 50			; frames of text screen after a configuration, after a pass
RC_SHOWP	= 200
	ifnd	BN_RPASS
BN_RPASS	= 8			; passes at most
	endc

bn_race:
	lea	BOOT_STACK,sp
	lea	CUSTOM,a6
	lea	STATUS,a4
	move.l	#bench_vertb,hal_vectors+27*4	; as bench_go; hal_game stays 0: frames counted only
	move.b	#1,bn_phase
	ifd	FASTPROF
	bsr	bn_mirror
	endc
	move.w	#R_WAKE_CLR,INTENA(a6)	; the chain's end keeps its wake-up move; nobody takes it
	lea	RC_BLK,a0
	move.w	#RB_SIZE/4-1,d0
.cb:	clr.l	(a0)+
	dbf	d0,.cb
	move.l	#'RACE',RC_BLK+RB_MAGIC
	move.l	#1,RC_BLK+RB_STATE
	move.w	#$2000,sr
	bsr	rc_setup
	moveq	#0,d7			; d7 = round (runs on over configurations and passes)
.pass:	clr.w	rc_ci
.cfg:	bsr	rc_cin			; the configuration's variant, H and counters
	move.l	ST_FRAMES(a4),d0
	add.l	#BN_RACE,d0		; BN_RACE = frames per configuration
	move.l	d0,rc_end
.round:	bsr	rc_fill
	bsr	rc_emit
	bsr	rc_run
	tst.l	d0
	bne	.tmo
	bsr	rc_check
	addq.l	#1,d7
	addq.l	#1,RC_BLK+RB_ROUNDS
	moveq	#0,d0
	move.w	rc_nobj,d0
	lsl.l	#3,d0
	mulu	rc_k,d0
	add.l	d0,RC_BLK+RB_BLOCKS
	move.l	ST_FRAMES(a4),d0
	cmp.l	rc_end,d0
	blo	.round
	bsr	rc_cout
	addq.w	#1,rc_ci
	cmp.w	#RC_NCFG,rc_ci
	bhs	.pe
	moveq	#RC_SHOW,d0		; the totals on the text screen, then the test display again
	bsr	rc_status
	bra	.cfg
.pe:	addq.w	#1,rc_pass
	cmp.w	#BN_RPASS,rc_pass
	bhs	.fin
	move.l	#RC_SHOWP,d0
	bsr	rc_status
	tst.b	rc_lmb			; the left mouse button held at the end of a pass's screen: finish
	beq	.pass
.fin:	move.l	#2,RC_BLK+RB_STATE
	bra	.end
.tmo:	addq.l	#1,RC_BLK+RB_TMO
	move.l	#3,RC_BLK+RB_STATE
	bsr	rc_cout
.end:
	ifd	FASTPROF
	bsr	bn_mirror
	endc
	bsr	bn_quiesce		; as bn_endrun: all quiet, the text screen, the results file
	lea	STATUS,a4
	bsr	bn_scr_on
	bsr	bn_save
	bra	bn_final

; the configuration rc_ci: variant, H, its counters into the counter block
rc_cin:	movem.l	d0-d1/a0-a1,-(sp)
	moveq	#0,d0
	move.w	rc_ci,d0
	lea	rc_cfgs,a0
	move.b	0(a0,d0.w*2),rc_var
	move.b	1(a0,d0.w*2),rc_h
	lea	rc_cshp,a0		; the configuration's shape: its 8 values, the object count, the pictures
	moveq	#0,d1
	move.b	0(a0,d0.w),d1
	move.w	d1,rc_shp
	lsl.w	#4,d1
	lea	rc_shapes,a0
	add.w	d1,a0
	lea	rc_w,a1
	moveq	#8-1,d1
.sh:	move.w	(a0)+,(a1)+
	dbf	d1,.sh
	move.w	rc_nc,d1
	mulu	rc_nr,d1
	move.w	d1,rc_nobj
	lea	rc_creps,a0		; the object list's repetitions per chain
	moveq	#0,d1
	move.b	0(a0,d0.w),d1
	move.w	d1,rc_k
	bsr	rc_setup
	bsr	rc_tail			; a1 = the list's last instruction
.bl:	move.l	CUSTOM+VPOSR,d1		; the list is patched while the copper is far from it
	lsr.l	#8,d1
	and.w	#$1ff,d1
	cmp.w	#30,d1
	blo.s	.bl
	cmp.w	#250,d1
	bhs.s	.bl
	move.w	#DMAF_SETCLR|DMAF_BLTEN,CUSTOM+DMACON	; (the status screen may have left it off)
	move.w	#DMAF_BLTEN,MAP_COP_LIST_A+2	; V0: the OLD list: BLTEN clear at line 0 ...
	move.l	#COPJMP2<<16,(a1)	; ... and COPJMP2 into the chain at its end
	cmp.b	#7,rc_var
	blo.s	.n7
	clr.w	MAP_COP_LIST_A+2	; V7, V9: the first move clears nothing (blitter DMA stays on). This is the
					; fixed product's own list (2026-11-25); the hold design is gone: V9's list = V7's
.n7:	mulu	#RC_TSIZE,d0
	lea	rc_tot,a0
	add.l	d0,a0
	lea	RC_BLK+RB_ROUNDS,a1
	moveq	#RC_TSIZE/4-1,d0
.c:	move.l	(a0)+,(a1)+
	dbf	d0,.c
	movem.l	(sp)+,d0-d1/a0-a1
	rts
rc_cout:
	movem.l	d0/a0-a1,-(sp)
	move.w	rc_ci,d0
	mulu	#RC_TSIZE,d0
	lea	rc_tot,a0
	add.l	d0,a0
	lea	RC_BLK+RB_ROUNDS,a1
	moveq	#RC_TSIZE/4-1,d0
.c:	move.l	(a1)+,(a0)+
	dbf	d0,.c
	movem.l	(sp)+,d0/a0-a1
	rts

; the text screen with the totals for d0 frames; then the game's display list and the pictures again
; (the text screen and the report buffers lie in MAP_CLEAN and MAP_BMA: bench.s BS_*)
rc_status:
	movem.l	d0-d2/a0-a1,-(sp)
	move.l	d0,d2
	bsr	bn_scr_on
	moveq	#2,d0
	bsr	bn_screen
	add.l	ST_FRAMES(a4),d2
.h:	cmp.l	ST_FRAMES(a4),d2
	bhi	.h
	btst	#6,$bfe001
	seq	rc_lmb
	move.l	#MAP_COP_LIST_A,COP1LC(a6)
	move.l	ST_FRAMES(a4),d2
	addq.l	#2,d2
.b:	cmp.l	ST_FRAMES(a4),d2
	bhi	.b
	bsr	rc_setup
	movem.l	(sp)+,d0-d2/a0-a1
	rts

; the slot, the expected picture, the descriptors on the grid
rc_setup:
	movem.l	d0-d5/a0-a2,-(sp)
	lea	RC_SLOT,a0
	move.w	rc_hh,d0
	subq.w	#1,d0
.sl:	move.w	rc_w,d1
	lsl.w	#2,d1
	subq.w	#1,d1
.sd:	clr.w	(a0)+
	dbf	d1,.sd
	move.w	rc_w,d1
	subq.w	#1,d1
.sm:	move.w	#$ffff,(a0)+
	dbf	d1,.sm
	dbf	d0,.sl
	lea	RC_E,a0
	move.l	#MAP_BMA_SIZE/4-1,d0
.e1:	move.l	#-1,(a0)+
	subq.l	#1,d0
	bpl	.e1
	lea	rc_obj,a2
	moveq	#0,d5			; row
.gr:	moveq	#0,d4			; column
.gc:	move.w	d5,d0
	mulu	rc_py,d0
	add.w	rc_y0,d0
	mulu	#384,d0
	move.w	d4,d1
	mulu	rc_px,d1
	add.w	rc_x0,d1
	add.l	d1,d1
	add.l	d1,d0
	add.l	#MAP_BMA_BASE,d0
	moveq	#BO_SIZE/4-1,d1
	move.l	a2,a0
.cz:	clr.l	(a0)+
	dbf	d1,.cz
	move.l	#RC_SLOT,BO_SLOT(a2)
	move.l	d0,BO_DST(a2)
	move.l	d0,BO_CSRC(a2)
	move.w	rc_w,BO_W(a2)
	move.w	rc_hh,BO_H(a2)
	move.w	#RC_SHIFT,BO_SHIFT(a2)
	bsr	rc_model
	lea	BO_SIZE(a2),a2
	addq.w	#1,d4
	cmp.w	rc_nc,d4
	blo	.gc
	addq.w	#1,d5
	cmp.w	rc_nr,d5
	blo	.gr
	movem.l	(sp)+,d0-d5/a0-a2
	rts

; d0 = an object's BO_DST: its 8 planes' zeros into the expected picture
rc_model:
	movem.l	d0-d5/a0-a1/a3,-(sp)
	move.l	d0,a1
	add.l	#RC_ED,a1
	moveq	#RC_SHIFT,d0
	move.w	#$ffff,d3
	lsr.w	d0,d3			; d3 = the first word's mask bits = the bits kept in the last word
	move.w	d3,d4
	not.w	d4
	move.w	rc_hh,d2
	subq.w	#1,d2
.l:	move.l	a1,a0
	moveq	#8-1,d1
.p:	move.l	a0,a3
	and.w	d4,(a3)+
	move.w	rc_w,d5
	subq.w	#2,d5
	bmi.s	.nm
.m:	clr.w	(a3)+
	dbf	d5,.m
.nm:	and.w	d3,(a3)
	lea	48(a0),a0
	dbf	d1,.p
	lea	384(a1),a1
	dbf	d2,.l
	movem.l	(sp)+,d0-d5/a0-a1/a3
	rts

rc_fill:
	movem.l	d0/a0,-(sp)
	lea	MAP_BMA,a0
	move.l	#MAP_BMA_SIZE/4-1,d0
.f:	move.l	#-1,(a0)+
	subq.l	#1,d0
	bpl	.f
	movem.l	(sp)+,d0/a0
	rts

; the round's chain, by the game's emitters (d7 = round)
rc_emit:
	movem.l	d0-d1/a0-a1,-(sp)
	moveq	#0,d0
	bsr	bq_begin
	move.w	rc_k,rc_kc
.k:	lea	rc_obj,a1
	move.w	rc_nobj,d1
	subq.w	#1,d1
.o:	move.l	a1,a0
	bsr	bq_object
	lea	BO_SIZE(a1),a1
	dbf	d1,.o
	subq.w	#1,rc_kc
	bne	.k
	move.w	d7,d0
	and.w	#$3fff,d0
	addq.w	#1,d0			; the done tag: never 0
	move.w	d0,rc_tag
	sub.l	a0,a0			; no display list swap
	bsr	bq_end
	bsr	bq_submit
	ifd	BN_RFAULT
	bsr	rc_fault
	endc
	movem.l	(sp)+,d0-d1/a0-a1
	rts

; start the chain and wait for its done tag. Out d0 = 0, or 1: not ended after 200 frames
rc_run:
	movem.l	d1-d4,-(sp)
	clr.w	MAP_R_DONE
	move.w	#R_WAKE_CLR,INTREQ(a6)
	move.w	d7,d3			; start line: R_STROBE_LINE + (7 x round) mod 240
	mulu	#7,d3
	divu	#240,d3
	swap	d3
	add.w	#R_STROBE_LINE,d3
	move.l	ST_FRAMES(a4),d2
.v:	cmp.l	ST_FRAMES(a4),d2	; a fresh frame: the display list has cleared BLTEN
	beq	.v
	bsr	rc_line
	bsr	bq_start		; as r_strobe: COP2LC, COPJMP2
	bsr	rc_blton		; the game's r_blten
	move.w	DMACONR(a6),RC_BLK+RB_DMACON
	move.w	#200,d4
.w:	move.l	ST_FRAMES(a4),d2
.w1:	tst.b	rc_h
	beq.s	.h0
	lea	RC_SCR,a0		; H1: the CPU writes chip RAM while the chain runs
	moveq	#16-1,d0
.h1:	move.l	d2,(a0)+
	dbf	d0,.h1
.h0:	move.w	MAP_R_DONE,d0
	cmp.w	rc_tag,d0
	beq	.ok
	cmp.l	ST_FRAMES(a4),d2
	beq	.w1
	move.w	d3,-(sp)		; the next frame: BLTEN on again where the game's tick end would
	move.w	d7,d3			; be (r_go -> r_blten): line 2 + (11 x round) mod 96, in the display
	mulu	#11,d3			; header (to line R_STROBE_LINE) or below it
	divu	#96,d3
	swap	d3
	addq.w	#2,d3
	bsr	rc_line
	move.w	(sp)+,d3
	move.w	rc_ci,d0		; per configuration: vblanks crossed by a chain, and those after
	lea	rc_cross,a0		; which BLTEN was found off here (V7: none)
	addq.l	#1,0(a0,d0.w*8)
	btst	#6,DMACONR+1(a6)
	bne.s	.on
	addq.l	#1,4(a0,d0.w*8)
.on:	bsr	rc_blton
	dbf	d4,.w
	moveq	#1,d0
	bra	.x
.ok:	btst	#6,DMACONR(a6)
	bne	.ok
	moveq	#0,d0
.x:	movem.l	(sp)+,d1-d4
	rts

; wait until the beam is at line d3 or below it, then (round & 63) short loops
rc_line:
	move.l	VPOSR(a6),d0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	d3,d0
	blo	rc_line
	move.w	d7,d0
	mulu	#37,d0
	and.w	#1023,d0		; 0-1023 loops: about a line on the 68060, more on slower CPUs
.d:	dbf	d0,.d
	rts

; BLTEN on by the game's own routine (r_main.s r_blten: DMACON = SET | BLTEN, RV_BLTONF, RV_BLTON)
rc_blton:
	cmp.b	#9,rc_var
	beq.s	.v9
	move.w	#DMAF_SETCLR|DMAF_BLTEN,DMACON(a6)	; V0, V7: the old r_blten's write
	rts
.v9:	move.l	a5,-(sp)		; V9: the product's own r_blten (fixed tree: the same write and its bookkeeping)
	lea	MAP_R_VARS,a5
	clr.w	RV_WAIT(a5)
	bsr	r_blten
	move.l	(sp)+,a5
	rts

rc_tail:	lea	MAP_COP_LIST_A,a1	; a1 = list A's last instruction: COP_END or the old MOVE COPJMP2
.t:	cmp.l	#COP_END,(a1)
	beq.s	.f
	cmp.l	#COPJMP2<<16,(a1)
	beq.s	.f
	addq.l	#4,a1
	bra.s	.t
.f:	rts

; compare buffer A with the expected picture
rc_check:
	movem.l	d0-d1/a0-a1,-(sp)
	lea	MAP_BMA,a0
	lea	RC_E,a1
	move.l	#MAP_BMA_SIZE/4-1,d0
.c:	cmpm.l	(a0)+,(a1)+
	bne	.bad
	subq.l	#1,d0
	bpl	.c
	bra	.x
.bad:	bsr	rc_class
.x:	movem.l	(sp)+,d0-d1/a0-a1
	rts

; a mismatch (d7 = round): per object and plane a box with ones under the mask = an event. Its displaced
; copy = the first word of the buffer with zeros outside the expected ones; the byte offset is verified
; word by word over the box; both places are repaired from the expected picture. What is left: other.
rc_class:
	movem.l	d0-d6/a0-a5,-(sp)
	lea	rc_obj,a2
	moveq	#0,d6
.o:	moveq	#0,d5
.p:	move.l	BO_DST(a2),d0
	move.w	d5,d1
	mulu	#48,d1
	add.l	d1,d0
	move.l	d0,a3			; a3 = the plane's box
	bsr	rc_boxm
	move.l	a0,d0
	beq	.np
	move.l	a3,a5			; the offset counts from the box's first word
	bsr	rc_first
	move.l	a0,d4
	beq.s	.miss
	sub.l	a5,d4			; d4 = byte offset of the copy
	bsr	rc_verify
	bne.s	.miss
	move.l	d4,d3
	bsr	rc_rep
	addq.l	#1,RC_BLK+RB_DISP
	bsr	rc_hist
	bra.s	.ev
.miss:	moveq	#0,d4
	addq.l	#1,RC_BLK+RB_MISS
.ev:	bsr	rc_event
	moveq	#0,d3
	bsr	rc_rep			; the planned box
.np:	addq.w	#1,d5
	cmp.w	#8,d5
	blo	.p
	lea	BO_SIZE(a2),a2
	addq.w	#1,d6
	cmp.w	rc_nobj,d6
	blo	.o
	lea	MAP_BMA,a0
	lea	RC_E,a1
	move.l	#MAP_BMA_SIZE/4-1,d0
.c:	cmpm.l	(a0)+,(a1)+
	bne.s	.oth
	subq.l	#1,d0
	bpl	.c
	bra.s	.x
.oth:	addq.l	#1,RC_BLK+RB_OTHER
	bsr	rc_first		; its event line: object -1, offset = the first stray zeros' place in the
	move.l	a0,d4			; buffer (from MAP_BMA_BASE; 0: only ones are left over), its plane
	beq.s	.oe
	sub.l	#MAP_BMA_BASE,d4
.oe:	move.l	d4,d0
	divu	#384,d0
	clr.w	d0
	swap	d0
	divu	#48,d0
	move.w	d0,d5
	and.w	#7,d5
	moveq	#-1,d6
	bsr	rc_event
.x:	movem.l	(sp)+,d0-d6/a0-a5
	rts
; a3 = box: a0 = its first word with ones where zeros are expected (0: none). Trashes d0-d2/a1/a4.
rc_boxm:
	move.l	a3,a1
	move.w	rc_hh,d0
	subq.w	#1,d0
.l:	move.l	a1,a0
	move.w	rc_w,d1
.w:	move.l	a0,a4
	add.l	#RC_ED,a4
	move.w	(a4),d2
	not.w	d2
	and.w	(a0),d2
	bne.s	.f
	addq.l	#2,a0
	dbf	d1,.w
	lea	384(a1),a1
	dbf	d0,.l
	sub.l	a0,a0
.f:	rts
; a0 = the buffer's first word with zeros where ones are expected (0: none). Trashes d0/d2/a4.
rc_first:
	lea	MAP_BMA,a0
	lea	RC_E,a4
	move.l	#MAP_BMA_SIZE/2-1,d0
.l:	move.w	(a0)+,d2
	not.w	d2
	and.w	(a4)+,d2
	bne.s	.f
	subq.l	#1,d0
	bpl	.l
	sub.l	a0,a0
	rts
.f:	subq.l	#2,a0
	rts
; a3 = box, d4 = offset: Z = 1 if every expected word of the box is found at box + offset
rc_verify:
	move.l	a3,a1
	move.w	rc_hh,d0
	subq.w	#1,d0
.l:	move.l	a1,a0
	move.w	rc_w,d1
.w:	move.l	a0,a4
	add.l	#RC_ED,a4
	move.w	(a4),d2
	cmp.w	0(a0,d4.l),d2
	bne.s	.x
	addq.l	#2,a0
	dbf	d1,.w
	lea	384(a1),a1
	dbf	d0,.l
	moveq	#0,d2
.x:	rts
; a3 = box, d3 = offset: the words at box + offset from the expected picture
rc_rep:
	move.l	a3,a1
	move.w	rc_hh,d0
	subq.w	#1,d0
.l:	lea	0(a1,d3.l),a0
	move.w	rc_w,d1
.w:	move.l	a0,a4
	add.l	#RC_ED,a4
	move.w	(a4),(a0)+
	dbf	d1,.w
	lea	384(a1),a1
	dbf	d0,.l
	rts
rc_hist:
	lea	RC_BLK+RB_OFFS,a0
	moveq	#8-1,d0
.l:	tst.l	4(a0)
	beq.s	.new
	cmp.l	(a0),d4
	beq.s	.inc
	addq.l	#8,a0
	dbf	d0,.l
	addq.l	#1,RC_BLK+RB_OREST
	rts
.new:	move.l	d4,(a0)
.inc:	addq.l	#1,4(a0)
	rts
rc_event:
	lea	RC_BLK+RB_PLANE,a0
	move.w	d5,d0
	lsl.w	#2,d0
	addq.l	#1,0(a0,d0.w)
	move.l	RC_BLK+RB_NEV,d0
	addq.l	#1,RC_BLK+RB_NEV
	cmp.l	#32,d0
	bhs.s	.x
	lsl.l	#4,d0
	lea	RC_BLK+RB_EV,a0
	add.l	d0,a0
	move.l	d7,(a0)+
	move.b	rc_ci+1,-4(a0)		; the round's top byte: the configuration
	move.w	d6,(a0)+
	move.w	d5,(a0)+
	move.l	d4,(a0)+
	move.w	rc_w,(a0)+
	move.w	rc_hh,(a0)+
.x:	rts
	ifd	BN_RFAULT
; TEST builds, round 3 only: the 48th block of the chain (object 5, plane 7): BN_RFAULT 1 = its DPTL + 378,
; 2 = its blit not started (BLTSIZE / BLTSIZH -> a copper NO-OP move)
rc_fault:
	ifeq	BN_RFAULT-3
	tst.w	rc_shp			; fault 3: the first round of shape 1
	beq	.x
	tst.b	rc_fdone
	bne	.x
	st	rc_fdone
	else
	cmp.l	#3,d7
	bne	.x
	endc
	lea	MAP_COP_CHAIN0,a0
	ifeq	BN_RFAULT-4
	move.w	#6*144+5*8+7,d0	; fault 4: the same block of the 7th repetition
	else
	moveq	#5*8+7,d0
	endc
.f:	cmp.w	#$0056,(a0)
	beq.s	.h
.n:	addq.l	#4,a0
	bra.s	.f
.h:	dbf	d0,.n
	ifeq	BN_RFAULT-1
	add.w	#378,2(a0)
	endc
	ifeq	BN_RFAULT-4
	add.w	#378,2(a0)
	endc
	ifeq	BN_RFAULT-3
	add.w	#382,2(a0)
	endc
	ifeq	BN_RFAULT-2
.s:	addq.l	#4,a0
	cmp.w	#$0058,(a0)
	beq.s	.k
	cmp.w	#$005e,(a0)
	bne.s	.s
.k:	move.w	#$01fe,(a0)
	endc
.x:	rts
	endc

; ---------------------------------------------------------------------------- results text
; one line per configuration. d5 = 0: the file's line ('RT cfg=...', with the plane list), 1: the screen's
rc_lines:
	movem.l	d0-d6/a0-a2,-(sp)
	moveq	#0,d6
	lea	rc_tot,a2
.c:	tst.l	d5
	bne.s	.s1
	bsr	rpt_si
	dc.b	'RT cfg=',0
	even
.s1:	bsr	rc_cname
	bsr	rpt_si
	dc.b	' rounds=',0
	even
	move.l	(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' blocks=',0
	even
	move.l	4(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' displaced=',0
	even
	move.l	8(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' missing=',0
	even
	move.l	12(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' other=',0
	even
	move.l	16(a2),d0
	bsr	bn_d
	tst.l	d5
	bne.s	.s2
	lea	rc_cross,a0
	bsr	rpt_si
	dc.b	' cross=',0
	even
	move.l	0(a0,d6.w*8),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' boff=',0
	even
	move.l	4(a0,d6.w*8),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' plane=',0
	even
	lea	20(a2),a0
	moveq	#8-1,d2
.p:	move.l	(a0)+,d0
	bsr	bn_d
	tst.w	d2
	beq.s	.p1
	moveq	#',',d0
	bsr	rpt_c
.p1:	dbf	d2,.p
.s2:	bsr	rpt_si
	dc.b	' offs=',0
	even
	lea	52(a2),a0
	moveq	#8-1,d2
	moveq	#0,d3
.o:	tst.l	4(a0)
	beq.s	.o1
	tst.l	d3
	beq.s	.o0
	moveq	#',',d0
	bsr	rpt_c
.o0:	moveq	#1,d3
	move.l	(a0),d0
	bsr	rc_sd
	moveq	#':',d0
	bsr	rpt_c
	move.l	4(a0),d0
	bsr	bn_d
.o1:	addq.l	#8,a0
	dbf	d2,.o
	move.l	116(a2),d0
	beq.s	.o2
	bsr	rpt_si
	dc.b	',rest:',0
	even
	bsr	bn_d
.o2:	bsr	bn_nl
	lea	RC_TSIZE(a2),a2
	addq.w	#1,d6
	cmp.w	#RC_NCFG,d6
	blo	.c
	movem.l	(sp)+,d0-d6/a0-a2
	rts
; the file's lines (bn_text): the state, RT per configuration, EV per event (the first 32)
rc_text:
	movem.l	d0-d6/a0-a2,-(sp)
	bsr	rpt_si
	dc.b	'RACE state=',0
	even
	move.l	RC_BLK+RB_STATE,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' passes=',0
	even
	moveq	#0,d0
	move.w	rc_pass,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' cfg_frames=',0
	even
	move.l	#BN_RACE,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' events=',0
	even
	move.l	RC_BLK+RB_NEV,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' timeouts=',0
	even
	move.l	RC_BLK+RB_TMO,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' dmaconr=',0
	even
	moveq	#0,d0
	move.w	RC_BLK+RB_DMACON,d0
	moveq	#4,d1
	bsr	rpt_hex
	bsr	bn_nl
	moveq	#0,d5
	bsr	rc_lines
	move.l	RC_BLK+RB_NEV,d2
	cmp.l	#32,d2
	bls.s	.n
	moveq	#32,d2
.n:	lea	RC_BLK+RB_EV,a2
	bra	.et
.e:	bsr	rpt_si
	dc.b	'EV cfg=',0
	even
	moveq	#0,d6
	move.b	(a2),d6
	bsr	rc_cname
	bsr	rpt_si
	dc.b	' round=',0
	even
	move.l	(a2),d0
	and.l	#$00ffffff,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' obj=',0
	even
	moveq	#0,d0
	move.w	4(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' plane=',0
	even
	move.w	6(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' offs=',0
	even
	move.l	8(a2),d0
	bsr	rc_sd
	bsr	rpt_si
	dc.b	' w=',0
	even
	moveq	#0,d0
	move.w	12(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' h=',0
	even
	move.w	14(a2),d0
	bsr	bn_d
	bsr	bn_nl
	lea	16(a2),a2
.et:	dbf	d2,.e
	movem.l	(sp)+,d0-d6/a0-a2
	rts
; the screen's lines (bn_screen)
rc_scr:	movem.l	d0-d6/a0-a2,-(sp)
	bsr	rpt_si
	dc.b	'BLIT RACE TEST   passes done ',0
	even
	moveq	#0,d0
	move.w	rc_pass,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' of ',0
	even
	moveq	#BN_RPASS,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'   configurations done in this pass ',0
	even
	move.w	rc_ci,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' of ',0
	even
	moveq	#RC_NCFG,d0
	bsr	bn_d
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'A round = about 1000 blits. displaced / missing / other = blits gone wrong (0 = none).',0
	even
	bsr	bn_nl
	moveq	#1,d5
	bsr	rc_lines
	bsr	rpt_si
	dc.b	'events ',0
	even
	move.l	RC_BLK+RB_NEV,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'  chains not ended ',0
	even
	move.l	RC_BLK+RB_TMO,d0
	bsr	bn_d
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'To end: hold the left mouse button while this screen shows after a pass.',0
	even
	bsr	bn_nl
	movem.l	(sp)+,d0-d6/a0-a2
	rts
rc_sd:	move.l	d0,-(sp)		; d0 signed decimal
	bpl.s	.p
	moveq	#'-',d0
	bsr	rpt_c
	move.l	(sp),d0
	neg.l	d0
.p:	bsr	bn_d
	move.l	(sp)+,d0
	rts
rc_cname:				; d6 = configuration: 'V7H0'
	movem.l	d0/a0,-(sp)
	lea	rc_cfgs,a0
	moveq	#'V',d0
	bsr	rpt_c
	moveq	#'0',d0
	add.b	0(a0,d6.w*2),d0
	bsr	rpt_c
	moveq	#'H',d0
	bsr	rpt_c
	moveq	#'0',d0
	add.b	1(a0,d6.w*2),d0
	bsr	rpt_c
	lea	rc_cshp,a0
	tst.b	0(a0,d6.w)
	beq.s	.ns
	moveq	#'s',d0
	bsr	rpt_c
.ns:	movem.l	(sp)+,d0/a0
	rts

	cnop	0,4
rc_tag:		dc.w	0
rc_ci:		dc.w	0		; configuration running (index into rc_cfgs)
rc_pass:	dc.w	0		; passes completed
rc_var:		dc.b	0		; the running configuration's variant and H
rc_h:		dc.b	0
rc_lmb:		dc.b	0		; the left mouse button was down at the end of the last status screen
		dc.b	0
rc_end:		dc.l	0		; ST_FRAMES at which the running configuration ends
rc_cfgs:	dc.b	0,0, 7,0, 9,0, 9,1, 0,0, 7,0, 9,0, 9,1	; variant, H
rc_cfge:
		cnop	0,4
rc_cross:	ds.l	2*RC_NCFG	; per configuration: vblanks crossed by a chain, of those with BLTEN off
rc_tot:		ds.b	RC_TSIZE*RC_NCFG	; per configuration: the counter block's bytes RB_ROUNDS .. RB_NEV - 1
		dc.w	0
	even
rc_cshp:	dc.b	0,0,0,0,1,1,1,1	; the configurations' shapes
rc_creps:	dc.b	7,7,7,7,1,1,1,1	; and repetitions of the object list per chain
rc_fdone:	dc.b	0
	even
rc_shp:		dc.w	0
rc_k:		dc.w	1
rc_kc:		dc.w	0
; shapes: W (data words: the blits are W + 1 words), H, columns, rows, X0, X pitch (words), Y0, Y pitch (lines)
rc_shapes:	dc.w	3,32,3,6,1,8,8,40	; 0: the HUD timer's, 4-word blits x 32 lines, 18 objects
		dc.w	1,8,8,16,1,3,8,14	; 1: 2-word blits x 8 lines, 128 objects
rc_w:		dc.w	3		; the running shape's values (rc_cin)
rc_hh:		dc.w	32
rc_nc:		dc.w	3
rc_nr:		dc.w	6
rc_x0:		dc.w	1
rc_px:		dc.w	8
rc_y0:		dc.w	8
rc_py:		dc.w	40
rc_nobj:	dc.w	18
