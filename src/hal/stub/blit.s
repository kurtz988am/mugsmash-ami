; Mug Smashers Amiga - M2 stub of the blit queue (T2's src/hal/blit.s): direct mode only.
; Every bq_* call of src/hal/m2api.i runs at once as a CPU-driven blit: it waits for the
; previous blit (setting BLTEN while it waits, because the display lists clear BLTEN every
; frame), writes the registers in the fixed order of section 5 (BLTCON0, BLTCON1, masks,
; pointers C, B, A, D, modulos, BLTBDAT/BLTADAT, size last) and starts the blit. It does not
; wait for the blit to end; the next call, bq_wait or bq_end does. Chain mode is not built:
; bq_init always answers BQ_DIRECT. Not re-entrant: use it from one context at a time.
; Counts blits and words into the render record RT_CURLOG points to (RL_BLOCKS, RL_WORDS).
; All calls preserve every register except the outputs named in m2api.i.

	include	"m2api.i"

; BQ_COUNT words,blits: add `blits` blocks and `words` (a data register or #imm) to the
; current record. Trashes d7 and a5 (callers save them).
BQ_COUNT	macro
	move.l	MAP_R_STATS+RT_CURLOG,d7
	beq.s	.n\@
	exg	d7,a5
	addq.w	#\2,RL_BLOCKS(a5)
	add.l	\1,RL_WORDS(a5)
	exg	d7,a5
.n\@:
	endm

	cnop	0,4
; ---------------------------------------------------------------- bq_init
; d0.w = requested mode; out d0.w = BQ_DIRECT (the only mode of this stub)
bq_init:
	moveq	#BQ_DIRECT,d0
	rts

; ---------------------------------------------------------------- bq_begin / bq_submit
bq_begin:
bq_submit:
	rts

; ---------------------------------------------------------------- scheduler entry points
; Those T2's r_main.s takes from blit.s (m2api.i, "scheduler entry points"). Direct mode has
; no chain rounds: nothing is ever ready, parked or started.
; bq_poll, bq_state, bq_parked: out d0.l = 0. bq_start, bq_arm: no-ops.
bq_poll:
bq_state:
bq_parked:
	moveq	#0,d0
	rts
bq_start:
bq_arm:
	rts

; ---------------------------------------------------------------- bq_wait
bq_wait:
	move.l	a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	(sp)+,a6
	rts

; ---------------------------------------------------------------- bq_copy8
; a0 = source, a1 = destination, d0.w = width in words (1-24), d1.w = lines (1-256)
bq_copy8:
	movem.l	d2/d7/a5-a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$09f00000,BLTCON0(a6)	; BLTCON0 = A, D, minterm D = A; BLTCON1 = 0
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	moveq	#MAP_BM_ROW,d2
	sub.w	d0,d2
	sub.w	d0,d2			; modulo = 48 - 2 w
	move.w	d2,BLTAMOD(a6)
	move.w	d2,BLTDMOD(a6)
	move.w	d1,d2
	lsl.w	#3,d2			; 8 plane rows per line
	move.w	d2,BLTSIZV(a6)
	move.w	d0,BLTSIZH(a6)		; starts the blit
	mulu.w	d0,d2
	BQ_COUNT d2,1
	movem.l	(sp)+,d2/d7/a5-a6
	rts

; ---------------------------------------------------------------- bq_cell
; a0 = cell (16 lines x 8 plane rows x 1 word), a1 = destination word
bq_cell:
	movem.l	d7/a5-a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$09f00000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	#MAP_BM_ROW-2,BLTDMOD(a6)
	move.w	#(CELL_ROWS<<6)|1,BLTSIZE(a6)
	BQ_COUNT #CELL_ROWS,1
	movem.l	(sp)+,d7/a5-a6
	rts

	ifd	PF_RING
; ---------------------------------------------------------------- bq_ring
; a0 = the ring (B), a1 = the target cell (C = D), d0.l = the see-through mask (A, 128 words), d1.w = B's modulo:
; D = A B + ~A C over 128 rows of 1 word (PF_RING, deferred 255)
bq_ring:
	movem.l	d7/a5-a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$0fca0000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a1,BLTCPT(a6)
	move.l	a0,BLTBPT(a6)
	move.l	d0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#MAP_BM_ROW-2,BLTCMOD(a6)
	move.w	d1,BLTBMOD(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	#MAP_BM_ROW-2,BLTDMOD(a6)
	move.w	#(CELL_ROWS<<6)|1,BLTSIZE(a6)
	BQ_COUNT #CELL_ROWS,1
	movem.l	(sp)+,d7/a5-a6
	rts
	endc
; ---------------------------------------------------------------- bq_compose
; a0 = tile entry (16 lines x 5 rows), a1 = slot destination, d0.w = slot width in words
bq_compose:
	movem.l	d2/d7/a5-a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$09f00000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	d0,d2
	add.w	d2,d2
	subq.w	#2,d2			; destination modulo = 2 x width - 2
	move.w	d2,BLTDMOD(a6)
	move.w	#(TE_ROWS<<6)|1,BLTSIZE(a6)
	BQ_COUNT #TE_ROWS,1
	movem.l	(sp)+,d2/d7/a5-a6
	rts

; ---------------------------------------------------------------- list calls
; bq_composen (a0 = list of d1.w pairs l tile entry, l destination; d0.w = slot width),
; bq_copy8n (a0 = list, a1 = its end; l source, l destination, w words, w lines) and
; bq_objects (a0 = list of d0.w descriptors): one call of the plain entry point per element.
bq_composen:
	movem.l	d0-d2/a0-a2,-(sp)
	move.l	a0,a2
	move.w	d0,d2
	subq.w	#1,d1
	bmi.s	.x
.l:	move.l	(a2)+,a0
	move.l	(a2)+,a1
	move.w	d2,d0
	bsr	bq_compose
	dbf	d1,.l
.x:	movem.l	(sp)+,d0-d2/a0-a2
	rts

bq_copy8n:
	movem.l	d0-d1/a0-a3,-(sp)
	move.l	a0,a2
	move.l	a1,a3
.l:	cmp.l	a3,a2
	bhs.s	.x
	move.l	(a2)+,a0
	move.l	(a2)+,a1
	move.w	(a2)+,d0
	move.w	(a2)+,d1
	bsr	bq_copy8
	bra.s	.l
.x:	movem.l	(sp)+,d0-d1/a0-a3
	rts

bq_objects:
	movem.l	d0/a0/a2,-(sp)
	move.l	a0,a2
	subq.w	#1,d0
	bmi.s	.x
.l:	move.l	a2,a0
	bsr	bq_object
	lea	BO_SIZE(a2),a2
	dbf	d0,.l
.x:	movem.l	(sp)+,d0/a0/a2
	rts
; ---------------------------------------------------------------- bq_fill
; a1 = destination, d0.w = value, d1.w = words (1-1024)
bq_fill:
	movem.l	d1/d7/a5-a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$01f00000,BLTCON0(a6)	; D only, minterm D = A (A from BLTADAT), no shift
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#0,BLTDMOD(a6)
	move.w	d0,BLTADAT(a6)
	move.w	#1,BLTSIZV(a6)
	move.w	d1,BLTSIZH(a6)
	and.l	#$ffff,d1
	BQ_COUNT d1,1
	movem.l	(sp)+,d1/d7/a5-a6
	rts

; ---------------------------------------------------------------- bq_object
; a0 = object descriptor (BO_*). Planes 0-3: ABCD, A = mask row, B = plane row, minterm $CA;
; planes 4-7: ACD with BLTBDAT = the bank bit (BLTCON1 with B shift 0 first).
bq_object:
	movem.l	d0-d7/a1-a6,-(sp)
	lea	CUSTOM,a6
	move.l	BO_SLOT(a0),a2		; plane-0 row of the first source line
	move.l	BO_DST(a0),a3
	move.l	BO_CSRC(a0),a4
	moveq	#0,d0
	move.w	BO_W(a0),d0		; W
	move.w	BO_STRIDE(a0),d4
	bne.s	.st
	move.w	d0,d4			; stride = W
.st:	move.w	d4,d1
	mulu.w	#10,d1
	sub.w	d0,d1
	sub.w	d0,d1
	subq.w	#2,d1			; d1 = source modulo = 10 stride - 2 (W + 1)
	move.w	#MAP_BM_LINE-2,d2
	sub.w	d0,d2
	sub.w	d0,d2			; d2 = screen modulo = 384 - 2 (W + 1)
	lsl.w	#3,d4			; 8 x stride = offset of the mask row
	lea	(a2,d4.w),a5		; A: mask row
	lsr.w	#2,d4			; 2 x stride = offset between plane rows
	move.w	BO_H(a0),d3
	lsl.w	#6,d3
	add.w	d0,d3
	addq.w	#1,d3			; d3 = BLTSIZE: H lines x (W + 1) words
	move.w	BO_SHIFT(a0),d5
	and.w	#15,d5
	ror.w	#4,d5			; d5 = shift in bits 12-15 (ASH, BSH)
	move.l	#$ffff0000,d6		; AFWM $FFFF, ALWM $0000
	btst	#0,BO_FLAGS+1(a0)	; BOF_MASKS
	beq.s	.nm
	move.w	BO_FWM(a0),d6
	swap	d6
	move.w	BO_LWM(a0),d6
.nm:	move.w	d5,d0
	or.w	#$0fca,d0		; d0 = BLTCON0 of planes 0-3: A B C D, D = A ? B : C
	moveq	#4-1,d7
.pl:	BQ_WAITBLT a6			; planes 0-3: ABCD (custom registers are write-only:
	move.w	d0,BLTCON0(a6)		; every value is computed in a register)
	move.w	d5,BLTCON1(a6)
	move.l	d6,BLTAFWM(a6)
	move.l	a4,BLTCPT(a6)
	move.l	a2,BLTBPT(a6)
	move.l	a5,BLTAPT(a6)
	move.l	a3,BLTDPT(a6)
	move.w	d2,BLTCMOD(a6)
	move.w	d1,BLTBMOD(a6)
	move.w	d1,BLTAMOD(a6)
	move.w	d2,BLTDMOD(a6)
	move.w	d3,BLTSIZE(a6)
	add.w	d4,a2			; next plane row of the slot
	lea	MAP_BM_ROW(a3),a3
	lea	MAP_BM_ROW(a4),a4
	dbf	d7,.pl
	move.w	d5,d4
	or.w	#$0bca,d4		; d4 = BLTCON0 of planes 4-7: A C D, B from BLTBDAT
	move.w	BO_BANK(a0),d0
	moveq	#4-1,d7
.pb:	BQ_WAITBLT a6			; planes 4-7: ACD, B = constant bank bit
	move.w	d4,BLTCON0(a6)
	move.w	#0,BLTCON1(a6)		; B shift 0 before BLTBDAT (section 4.3)
	move.l	d6,BLTAFWM(a6)
	move.l	a4,BLTCPT(a6)
	move.l	a5,BLTAPT(a6)
	move.l	a3,BLTDPT(a6)
	move.w	d2,BLTCMOD(a6)
	move.w	d1,BLTAMOD(a6)
	move.w	d2,BLTDMOD(a6)
	lsr.w	#1,d0
	scs	d5
	ext.w	d5			; $FFFF or $0000
	move.w	d5,BLTBDAT(a6)
	move.w	d3,BLTSIZE(a6)
	lea	MAP_BM_ROW(a3),a3
	lea	MAP_BM_ROW(a4),a4
	dbf	d7,.pb
	move.w	d3,d0			; words: 8 x H x (W + 1)
	and.l	#63,d0
	lsr.w	#6,d3
	mulu.w	d3,d0
	lsl.l	#3,d0
	BQ_COUNT d0,8
	movem.l	(sp)+,d0-d7/a1-a6
	rts

; ---------------------------------------------------------------- bq_end
; a0 = display list to show from the next frame (0: none), d0.w = render tag
bq_end:
	move.l	a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6			; the last blit has finished
	move.w	d0,MAP_R_DONE
	cmpa.w	#0,a0
	beq.s	.ns
	move.l	a0,COP1LC(a6)		; the copper starts it at the next vertical blank
.ns:	move.l	(sp)+,a6
	rts
