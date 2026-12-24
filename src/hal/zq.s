; Mug Smashers Amiga - A8's packer (M6-5; decision 71; docs/m6-design.md 1.17, 1.19, 1.20): one 128-byte tile
; -> one ZX0 (v2.2) block with the offsets 8 and 16, byte-exact with tools/build/zq.py's pack (OFFS_A8).
; From build/m7/opt/m26/c/zqt.s (session 26 STEP A, proved byte-exact there on 2,030 store blocks); session 28:
; the offset table is read pc-relative (zq_offs), so the code runs from wherever it is copied with its table.
; 68020 code (bfffo). The largest A8 block of the game is under ZQ_MAXB bytes (tools/build/bankfill.py checks).
ZQ_MAXB		= 160

; ------------------------------------------------------------------------------------------ zq_pack
; One 128-byte block -> one ZX0 block, exactly as zq.py's pack: at each position the longest match among
; the offsets of the table (ascending bytes, 0 ends; the first offset of the longest wins; offsets past the
; position end the probe), a match at the last offset only right after literals (taken when it is at
; least the best new match less one), a new match from 2 bytes, else a literal; zx0 v2.2's bit order.
; In: a0 = the block, a1 = out, zq_tabp = the table. Out: a1 = past the block; d0-d7 / a2-a6 trashed.
; d2 / d3 the best offset / length, d4 the control byte's address, d5 the mask (bit 15: the next bit goes
; into bit 0 of the byte before a1), d6 the literal run, d7 the last offset, a3 the position, a6 the end.
WB0	macro
	tst.b	d5
	bne.s	.m\@
	move.l	a1,d4
	clr.b	(a1)+
	move.b	#$80,d5
.m\@:	lsr.b	#1,d5
	endm
WB1	macro
	tst.b	d5
	bne.s	.m\@
	move.l	a1,d4
	clr.b	(a1)+
	move.b	#$80,d5
.m\@:	move.l	d4,a2
	or.b	d5,(a2)
	lsr.b	#1,d5
	endm

zq_pack:
	lea	128(a0),a6
	move.l	a0,a3
	moveq	#-1,d7
	moveq	#0,d6
	moveq	#0,d5
.pos:	lea	zq_offs(pc),a5		; the table as negative words, the byte preloaded
	moveq	#0,d3
	moveq	#0,d2
	move.b	(a3),d1
.p:	move.w	(a5)+,d0
	beq.s	.pend
	cmp.b	(a3,d0.w),d1
	bne.s	.p
	lea	(a3,d0.w),a2		; a hit (the byte before the block's start may be read: harmless)
	cmp.l	a0,a2
	blo.s	.pend			; o > i: this offset and the rest are out
	tst.l	d3			; v3 (b): longer than d3 only if the byte at d3 matches too
	beq.s	.pe
	move.b	(a3,d3.l),d1
	cmp.b	(a2,d3.l),d1
	bne.s	.pr
.pe:	addq.l	#1,a2
	lea	1(a3),a4
	move.l	a6,d1
	sub.l	a4,d1
	beq.s	.p1
	subq.w	#1,d1
.pc:	cmpm.b	(a2)+,(a4)+
	dbne	d1,.pc
	beq.s	.pa
	subq.l	#1,a4
.pa:	move.l	a4,d1
	sub.l	a3,d1
	bra.s	.pb
.p1:	moveq	#1,d1
.pb:	cmp.l	d3,d1
	bls.s	.pr
	move.l	d1,d3
	move.w	d0,d2			; -o in the low word
	move.l	a6,d1			; v3 (a): a match to the block's end ends the probe
	sub.l	a3,d1
	cmp.l	d3,d1
	beq.s	.pend
.pr:	move.b	(a3),d1
	bra.s	.p
.pend:	move.b	(a3),d1
	tst.l	d6			; ---- a match at the last offset (d7 = -last; after literals only)
	beq.s	.nr
	cmp.b	(a3,d7.l),d1
	bne.s	.nr
	lea	(a3,d7.l),a2
	cmp.l	a0,a2
	blo.s	.nr
	addq.l	#1,a2
	lea	1(a3),a4
	move.l	a6,d1
	sub.l	a4,d1
	beq.s	.r1
	subq.w	#1,d1
.rc:	cmpm.b	(a2)+,(a4)+
	dbne	d1,.rc
	beq.s	.ra
	subq.l	#1,a4
.ra:	move.l	a4,d1
	sub.l	a3,d1
	bra.s	.rx
.r1:	moveq	#1,d1
.rx:	move.l	d3,d0
	subq.l	#1,d0
	cmp.l	d0,d1
	blt.s	.nr
	move.l	d1,d3			; ---- the match at the last offset, d3 bytes
	bsr	zq_flush
	WB0
	move.l	d3,d0
	bsr	zq_elias
	add.l	d3,a3
	bra	.next
.nr:	moveq	#2,d0
	cmp.l	d0,d3
	blo	.lit
	neg.w	d2			; o
	move.l	d2,d7
	neg.l	d7
	bsr	zq_flush		; ---- a new offset d2, d3 bytes
	WB1
	WB1
	move.w	#128,d0
	sub.w	d2,d0
	add.b	d0,d0
	move.b	d0,(a1)+
	move.l	d3,d0
	subq.l	#1,d0
	bsr	zq_eliasbt
	add.l	d3,a3
	bra.s	.next
.lit:	addq.l	#1,d6
	addq.l	#1,a3
.next:	cmp.l	a6,a3
	blo	.pos
	bsr	zq_flush
	WB1				; the end marker: zx0 v2.2's 17 bits
	moveq	#7,d3
.e:	WB0
	WB1
	dbf	d3,.e
	WB1
	rts

zq_flush:				; the literal run (d6 bytes before a3), if any; d0 d1 a2 a4 trashed
	tst.l	d6
	beq.s	.x
	move.l	a3,a4
	sub.l	d6,a4
	cmp.l	a0,a4
	beq.s	.f			; a run from the block's start is its first token: no leading bit
	WB0
.f:	move.l	d6,d0
	bsr	zq_elias
	subq.w	#1,d6
.c:	move.b	(a4)+,(a1)+
	dbf	d6,.c
	moveq	#0,d6
.x:	rts

zq_eliasbt:				; as zq_elias, its first bit into bit 0 of the byte before a1
	moveq	#1,d1
	cmp.l	d1,d0
	bne.s	.b
	or.b	#1,-1(a1)			; v = 1: the single bit 1
	rts
.b:	bfffo	d0{0:32},d1		; else the first bit is a 0 (bit 0 stays clear)
	lsl.l	d1,d0
	add.l	d0,d0
	neg.w	d1
	add.w	#30,d1
	bra	zq_elias\.e1b
zq_elias:				; d0.l = v >= 1: interlaced Elias gamma; d0 d1 a2 trashed
	bfffo	d0{0:32},d1
	lsl.l	d1,d0
	add.l	d0,d0
	neg.w	d1
	add.w	#31,d1
	bra.s	.e2
.e1:	WB0
.e1b:	add.l	d0,d0
	bcc.s	.e0
	WB1
	bra.s	.e2
.e0:	WB0
.e2:	dbf	d1,.e1
	WB1
	rts
zq_end:
	cnop	0,2
zq_offs:	dc.w	-8,-16,0		; A8: the offsets 8 and 16 as negative words, 0 ends
