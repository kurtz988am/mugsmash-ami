; Mug Smashers Amiga - hardware test: text screen, report buffer and number formatting.
; Included by src/hwtest/hwtest.s. 68000 code.
;
; Screen: 640x256 hires, 1 bitplane, 80 x 32 characters of 8x8. The glyphs are copied at
; start-up from the Kickstart's own default font (graphics.library), so the disk carries no
; font data.
; Report: plain ASCII lines ending in LF, in a chip RAM buffer behind a 16-byte header
; ('HWTR', length, state 'RUN '/'DONE', reserved) that the emulator harness finds in a
; chip RAM dump.

SCR_W		= 80			; bytes per line = characters per row
SCR_H		= 256
SCR_SIZE	= SCR_W*SCR_H
RPT_HDR		= 16
RPT_MAX		= 12288-RPT_HDR

; ---------------------------------------------------------------- font
; a0 = TextFont (or 0). Copies characters 32-127 into font8 (8 bytes each).
font_init:
	movem.l	d0-d7/a0-a3,-(sp)
	lea	font8,a1
	move.w	#96*8/4-1,d0
.c:	clr.l	(a1)+
	dbf	d0,.c
	move.l	a0,d0
	beq	.x
	move.w	20(a0),d6		; tf_YSize
	cmp.w	#8,d6
	bls.s	.ys
	moveq	#8,d6
.ys:	subq.w	#1,d6
	bmi	.x
	moveq	#0,d4
	move.b	32(a0),d4		; tf_LoChar
	moveq	#0,d5
	move.b	33(a0),d5		; tf_HiChar
	move.l	34(a0),a2		; tf_CharData
	move.w	38(a0),d3		; tf_Modulo
	move.l	40(a0),a3		; tf_CharLoc
	moveq	#32,d7			; character
	lea	font8,a1
.ch:	cmp.w	d4,d7
	blo.s	.next
	cmp.w	d5,d7
	bhi.s	.next
	move.w	d7,d0
	sub.w	d4,d0
	lsl.w	#2,d0
	move.w	0(a3,d0.w),d1		; bit offset
	move.w	2(a3,d0.w),d2		; width
	beq.s	.next
	movem.l	d3-d7/a1-a2,-(sp)
	moveq	#0,d0
	move.w	d1,d0
	lsr.w	#3,d0
	add.l	d0,a2			; first byte of the glyph in row 0
	and.w	#7,d1			; bit shift
	moveq	#0,d7			; row
.row:	moveq	#0,d0
	move.b	(a2),d0
	lsl.w	#8,d0
	move.b	1(a2),d0
	lsl.w	d1,d0
	lsr.w	#8,d0
	move.b	d0,(a1)+
	add.w	d3,a2
	addq.w	#1,d7
	cmp.w	d6,d7
	bls.s	.row
	movem.l	(sp)+,d3-d7/a1-a2
.next:	addq.w	#8,a1
	addq.w	#1,d7
	cmp.w	#128,d7
	blo.s	.ch
.x:	movem.l	(sp)+,d0-d7/a0-a3
	rts

; ---------------------------------------------------------------- screen
scr_clear:
	movem.l	d0/a0,-(sp)
	move.l	scr_base,a0
	move.w	#SCR_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	movem.l	(sp)+,d0/a0
	rts

; clear row d2 (0-31)
scr_clrrow:
	movem.l	d0/a0,-(sp)
	move.l	scr_base,a0
	move.w	d2,d0
	mulu	#SCR_W*8,d0
	add.l	d0,a0
	move.w	#SCR_W*8/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	movem.l	(sp)+,d0/a0
	rts

; d0 = character, d1 = column, d2 = row
scr_putc:
	movem.l	d0-d2/a0-a1,-(sp)
	cmp.w	#SCR_W,d1
	bhs.s	.x
	and.w	#$7f,d0
	sub.w	#32,d0
	bpl.s	.ok
	moveq	#0,d0
.ok:	lsl.w	#3,d0
	lea	font8,a1
	add.w	d0,a1
	move.l	scr_base,a0
	mulu	#SCR_W*8,d2
	add.l	d2,a0
	add.w	d1,a0
	moveq	#8-1,d0
.l:	move.b	(a1)+,(a0)
	add.w	#SCR_W,a0
	dbf	d0,.l
.x:	movem.l	(sp)+,d0-d2/a0-a1
	rts

; a0 = string (ends with 0 or LF), d1 = column, d2 = row. Returns a0 after the terminator.
scr_puts:
	movem.l	d0-d1,-(sp)
.l:	moveq	#0,d0
	move.b	(a0)+,d0
	beq.s	.x
	cmp.b	#10,d0
	beq.s	.x
	bsr	scr_putc
	addq.w	#1,d1
	bra.s	.l
.x:	movem.l	(sp)+,d0-d1
	rts

; progress line: a0 = string, shown on row 2 (and the run state on row 0)
scr_status:
	movem.l	d1-d2/a0,-(sp)
	moveq	#2,d2
	bsr	scr_clrrow
	moveq	#0,d1
	bsr	scr_puts
	movem.l	(sp)+,d1-d2/a0
	rts

; ---------------------------------------------------------------- report buffer
rpt_init:
	move.l	a0,-(sp)
	move.l	rpt_buf,a0
	move.l	#'HWTR',(a0)
	clr.l	4(a0)
	move.l	#'RUN ',8(a0)
	clr.l	12(a0)
	lea	RPT_HDR(a0),a0
	move.l	a0,rpt_ptr
	move.l	(sp)+,a0
	rts

rpt_done:
	move.l	a0,-(sp)
	move.l	rpt_ptr,a0
	clr.b	(a0)
	move.l	rpt_buf,a0
	move.l	#'DONE',8(a0)
	move.l	(sp)+,a0
	rts

; d0 = character
rpt_c:
	movem.l	d1/a0,-(sp)
	move.l	rpt_ptr,a0
	move.l	a0,d1
	sub.l	rpt_buf,d1
	cmp.l	#RPT_HDR+RPT_MAX-1,d1
	bhs.s	.full
	move.b	d0,(a0)+
	move.l	a0,rpt_ptr
	move.l	rpt_buf,a0
	addq.l	#1,4(a0)
.full:	movem.l	(sp)+,d1/a0
	rts

rpt_nl:
	move.l	d0,-(sp)
	moveq	#10,d0
	bsr	rpt_c
	move.l	(sp)+,d0
	rts

rpt_sp:
	move.l	d0,-(sp)
	moveq	#' ',d0
	bsr	rpt_c
	move.l	(sp)+,d0
	rts

; a0 = zero-terminated string (a0 preserved)
rpt_s:
	movem.l	d0/a0,-(sp)
.l:	move.b	(a0)+,d0
	beq.s	.x
	bsr	rpt_c
	bra.s	.l
.x:	movem.l	(sp)+,d0/a0
	rts

; inline string: bsr rpt_si / dc.b "text",0 / even. Preserves all registers.
rpt_si:
	movem.l	d0/a0,-(sp)
	move.l	8(sp),a0
	bsr	rpt_s
.e:	tst.b	(a0)+
	bne.s	.e
	move.l	a0,d0
	addq.l	#1,d0
	and.b	#$fe,d0
	move.l	d0,8(sp)
	movem.l	(sp)+,d0/a0
	rts

; d0.l unsigned, d1.w field width (right-aligned, 0 = as needed)
rpt_dec:
	movem.l	d0-d4/a0,-(sp)
	lea	numbuf+12,a0
	clr.b	-(a0)
	moveq	#0,d3			; digits
	move.w	d1,d4
.d:	moveq	#10,d1
	bsr	udiv32
	add.b	#'0',d1
	move.b	d1,-(a0)
	addq.w	#1,d3
	tst.l	d0
	bne.s	.d
.pad:	cmp.w	d4,d3
	bhs.s	.out
	bsr	rpt_sp
	addq.w	#1,d3
	bra.s	.pad
.out:	bsr	rpt_s
	movem.l	(sp)+,d0-d4/a0
	rts

; d0.l, d1.w = number of hex digits; writes "$" + digits
rpt_hex:
	movem.l	d0-d3,-(sp)
	move.l	d0,d2
	move.w	d1,d3
	moveq	#'$',d0
	bsr	rpt_c
	subq.w	#1,d3
	bmi.s	.x
.dg:	move.w	d3,d1
	lsl.w	#2,d1
	move.l	d2,d0
	lsr.l	d1,d0
	and.w	#15,d0
	move.b	hexdig(pc,d0.w),d0
	bsr	rpt_c
	dbf	d3,.dg
.x:	movem.l	(sp)+,d0-d3
	rts
hexdig:	dc.b	'0123456789ABCDEF'

; d0.l = value x 1000, d1.w = width: "x.xxx"
rpt_fix3:
	movem.l	d0-d3,-(sp)
	move.w	d1,d3
	move.l	#1000,d1
	bsr	udiv32
	move.l	d1,d2			; fraction
	move.w	d3,d1
	subq.w	#4,d1
	bpl.s	.w
	moveq	#0,d1
.w:	bsr	rpt_dec
	moveq	#'.',d0
	bsr	rpt_c
	move.l	d2,d0
	moveq	#100,d1
	bsr	udiv32
	add.b	#'0',d0
	bsr	rpt_c
	move.l	d1,d0
	moveq	#10,d1
	bsr	udiv32
	add.b	#'0',d0
	bsr	rpt_c
	move.l	d1,d0
	add.b	#'0',d0
	bsr	rpt_c
	movem.l	(sp)+,d0-d3
	rts

; d0.l = value x 100, d1.w = width: "x.xx"
rpt_fix2:
	movem.l	d0-d3,-(sp)
	move.w	d1,d3
	moveq	#100,d1
	bsr	udiv32
	move.l	d1,d2
	move.w	d3,d1
	subq.w	#3,d1
	bpl.s	.w
	moveq	#0,d1
.w:	bsr	rpt_dec
	moveq	#'.',d0
	bsr	rpt_c
	move.l	d2,d0
	moveq	#10,d1
	bsr	udiv32
	add.b	#'0',d0
	bsr	rpt_c
	move.l	d1,d0
	add.b	#'0',d0
	bsr	rpt_c
	movem.l	(sp)+,d0-d3
	rts

; ---------------------------------------------------------------- arithmetic (68000)
; d0.l / d1.l -> d0.l quotient, d1.l remainder (d1 = 0: quotient $FFFFFFFF)
udiv32:
	movem.l	d2-d3,-(sp)
	tst.l	d1
	bne.s	.nz
	moveq	#-1,d0
	moveq	#0,d1
	bra.s	.x
.nz:	cmp.l	#$ffff,d1
	bhi.s	.long
	move.l	d0,d2			; 32/16 in two DIVU steps
	clr.w	d2
	swap	d2			; high word of the dividend
	divu	d1,d2			; d2 = rem1:q_hi
	move.w	d2,d3			; q_hi
	move.w	d0,d2			; d2 = rem1:low word
	divu	d1,d2			; d2 = rem:q_lo
	move.l	d2,d1
	clr.w	d1
	swap	d1			; remainder
	move.w	d3,d0
	swap	d0
	move.w	d2,d0			; q_hi:q_lo
	bra.s	.x
.long:	move.l	d1,d3			; shift-subtract for 32-bit divisors
	moveq	#0,d1
	moveq	#32-1,d2
.b:	add.l	d0,d0
	addx.l	d1,d1
	bcs.s	.s			; remainder passed 32 bits (divisors of 2^31 and up)
	cmp.l	d3,d1
	blo.s	.n
.s:	sub.l	d3,d1
	addq.l	#1,d0
.n:	dbf	d2,.b
.x:	movem.l	(sp)+,d2-d3
	rts

; d0.l * d1.l -> d0.l (low 32 bits)
umul32:
	movem.l	d1-d3,-(sp)
	move.l	d0,d2
	move.l	d0,d3
	swap	d3
	mulu	d1,d3			; a_hi * b_lo
	mulu	d1,d0			; a_lo * b_lo
	swap	d1
	mulu	d1,d2			; a_lo * b_hi
	add.w	d2,d3
	swap	d3
	clr.w	d3
	add.l	d3,d0
	movem.l	(sp)+,d1-d3
	rts

; d0.l = a, d1.l = b, d2.l = c -> d0.l = a * b / c (unsigned, rounded down). The product is
; kept to 64 bits, so any a and b work; a quotient of 2^32 or more, and c = 0, give
; $FFFFFFFF. Preserves d1-d7.
muldiv:
	movem.l	d1-d5,-(sp)
	; 64-bit product d1:d0 (high:low) from four 16 x 16 MULUs
	move.l	d0,d3
	swap	d3			; d3.w = a_hi
	move.l	d1,d4
	swap	d4			; d4.w = b_hi
	move.w	d3,d5
	mulu	d4,d5			; d5 = a_hi * b_hi
	mulu	d1,d3			; d3 = a_hi * b_lo
	mulu	d0,d4			; d4 = a_lo * b_hi
	mulu	d1,d0			; d0 = a_lo * b_lo
	move.l	d5,d1			; high word pair
	moveq	#0,d5
	add.l	d4,d3			; middle sum, its 33rd bit in X
	addx.w	d5,d5			; d5 = that bit
	swap	d5			; weight 2^48: bit 16 of the high long
	move.l	d3,d4
	clr.w	d4
	swap	d4			; middle >> 16
	add.l	d4,d5
	swap	d3
	clr.w	d3			; middle << 16
	add.l	d3,d0			; low long
	addx.l	d5,d1			; high long, with the carry out of the low long
	; 64 / 32 shift-subtract division
	tst.l	d2
	beq.s	.sat
	cmp.l	d2,d1
	bhs.s	.sat			; quotient would not fit 32 bits
	moveq	#32-1,d3
.b:	add.l	d0,d0
	addx.l	d1,d1
	bcs.s	.s			; remainder passed 32 bits: certainly >= c
	cmp.l	d2,d1
	blo.s	.n
.s:	sub.l	d2,d1
	addq.l	#1,d0
.n:	dbf	d3,.b
	bra.s	.x
.sat:	moveq	#-1,d0
.x:	movem.l	(sp)+,d1-d5
	rts
