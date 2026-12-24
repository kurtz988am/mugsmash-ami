; Mug Smashers Amiga - hardware test: AGA FMODE 3 shear-scroll test, judged by eye.
; Included by src/hwtest/hwtest.s (shown after the last result page on AGA machines only).
;
; The screen is the M2 design's playfield: PAL lores, 8 bitplanes, FMODE 3, interleaved
; planes (8 rows of 48 bytes per line, modulos 336), a 384-pixel fetch (DDFSTRT $18,
; DDFSTOP $A0: six 64-pixel units, one of them left of the window) and horizontal scrolling
; by "pointer shear": the coarse position moves all 8 plane pointers by 8 bytes per 64 px, the
; fine position (0-63 px) is BPLCON1's AGA delay.
;
; Lines 50-241 are 64 bands of 3 lines. Band i is shown at fine delay i (0..63) by a copper
; write of BPLCON1 at the start of its first line, at the current coarse position c (0-15,
; one step every 1.5 s). Each band is drawn, through the same shear addressing the renderer
; will use, so that a correct display shows:
;   - four white bars 4 px wide at fixed screen columns (12, 108, 204, 300) running straight
;     down through all 64 bands;
;   - hardware sprite 0 (a fixed reference, not scrolled) drawing red 4-px bars directly left
;     and right of the leftmost white bar in bands 0-31 and of the rightmost one in bands
;     32-63: red-white-red, no gap, no overlap. Only sprite 0 is used: with an 8-plane
;     FMODE 3 fetch starting at $18 the bitplane DMA takes the slots of sprites 1-7 (emulated
;     A1200). Sprite position HSTART $80 is the first window pixel (DIWSTRT $81);
;   - every band evenly filled (alternating grey and blue) from the left edge to the right
;     edge of the window, with no other colours.
; Lines 0-47 hold the instructions (drawn at coarse 0, fine 0); lines 48-49 are blank.
;
; Two bitmaps and two copper lists are used, so a new coarse position appears complete.

SC_LINES	= 256
SC_BMSIZE	= SC_LINES*384+1024
SC_BAND0	= 50			; first band line (window-relative)
SC_NBANDS	= 64
SC_BANDH	= 3
SC_TOP		= $2c			; first window line (DIWSTRT)
SC_COLA		= 64			; band colours
SC_COLB		= 128
SC_WHITE	= 255
SC_SPRH		= SC_NBANDS*SC_BANDH

sc_markers:	dc.w	12,108,204,300

sc_text:					; 6 rows of at most 40 characters
	dc.b	'FMODE 3 SCROLL TEST: band n = fine n',0
	dc.b	'OK if: all 4 white bars are straight,',0
	dc.b	'red bars touch the white bar on both',0
	dc.b	'sides (top: left bar, bottom: right),',0
	dc.b	'every band evenly filled edge to edge.',0
	dc.b	'LMB/fire: back to results.  coarse ',0
	even

; allocate the scroll-test memory (OS phase, AGA only). Leaves sc_bm0 = 0 when not possible.
scroll_alloc:
	movem.l	d0-d1,-(sp)
	tst.b	is_aga
	beq.s	.x
	move.l	#SC_BMSIZE,d0
	bsr	chipalloc
	move.l	d0,sc_bm0
	beq.s	.x
	move.l	#SC_BMSIZE,d0
	bsr	chipalloc
	move.l	d0,sc_bm1
	bne.s	.b1
	clr.l	sc_bm0
	bra.s	.x
.b1:	move.l	#2*2048+16+SC_SPRH*4+32,d0
	bsr	chipalloc
	move.l	d0,sc_mem
	bne.s	.x
	clr.l	sc_bm0
.x:	movem.l	(sp)+,d0-d1
	rts

; BPLCON1 value for a fine delay d0.w (0-63) on both playfields -> d0.w
sc_bplcon1:
	movem.l	d1-d2,-(sp)
	move.w	d0,d1
	and.w	#15,d1			; PF1H5-2
	move.w	d1,d2
	lsl.w	#4,d2			; PF2H5-2
	or.w	d2,d1
	lsr.w	#4,d0
	and.w	#3,d0			; PF1H7-6 / PF2H7-6
	move.w	d0,d2
	lsl.w	#8,d2
	lsl.w	#2,d2			; bits 11-10
	or.w	d2,d1
	lsl.w	#4,d2			; bits 15-14
	or.w	d2,d1
	move.w	d1,d0
	movem.l	(sp)+,d1-d2
	rts

; sprite 0 (two uses: around the left bar for bands 0-31, around the right bar for bands
; 32-63, one line apart) and a null sprite, in sc_mem after the two copper lists
sc_build_sprites:
	movem.l	d0-d4/a0,-(sp)
	move.l	sc_mem,a0
	add.l	#2*2048,a0
	move.l	a0,sc_null
	clr.l	(a0)+
	clr.l	(a0)+
	move.l	a0,sc_spr
	move.w	sc_markers(pc),d1
	move.w	#SC_TOP+SC_BAND0,d2
	move.w	#SC_SPRH/2,d4
	bsr.s	.one
	move.w	sc_markers+6(pc),d1
	move.w	#SC_TOP+SC_BAND0+SC_SPRH/2+1,d2
	move.w	#SC_SPRH/2-1,d4
	bsr.s	.one
	clr.l	(a0)+
	movem.l	(sp)+,d0-d4/a0
	rts
; d1 = white bar x, d2 = VSTART, d4 = lines
.one:	add.w	#$80-4,d1		; HSTART: 4 px left of the white bar
	move.w	d2,d3
	add.w	d4,d3			; VSTOP
	move.w	d2,d0			; POS = VSTART7-0 : HSTART8-1
	lsl.w	#8,d0
	move.w	d1,-(sp)
	lsr.w	#1,d1
	move.b	d1,d0
	move.w	(sp)+,d1
	move.w	d0,(a0)+
	move.w	d3,d0			; CTL = VSTOP7-0 : VSTART8<<2 | VSTOP8<<1 | HSTART0
	lsl.w	#8,d0
	btst	#8,d2
	beq.s	.c1
	bset	#2,d0
.c1:	btst	#8,d3
	beq.s	.c2
	bset	#1,d0
.c2:	btst	#0,d1
	beq.s	.c3
	bset	#0,d0
.c3:	move.w	d0,(a0)+
	subq.w	#1,d4
.d:	move.l	#$f0f00000,(a0)+	; red at sprite pixels 0-3 and 8-11
	dbf	d4,.d
	rts

; a0 = list, a1 = bitmap, d7.w = coarse: build the copper list
sc_build_list:
	movem.l	d0-d6/a0-a3,-(sp)
	move.l	#$01000211,(a0)+	; 8 planes
	move.l	#$01020000,(a0)+	; fine 0 for the text
	move.l	#$01040024,(a0)+	; sprites in front
	move.l	#$01060c00,(a0)+
	move.l	#$010c0011,(a0)+
	move.l	#$01fc0003,(a0)+	; FMODE 3
	move.l	#$008e2c81,(a0)+
	move.l	#$00902cc1,(a0)+
	move.l	#$00920018,(a0)+	; DDFSTRT: one 64-px unit before the window
	move.l	#$009400a0,(a0)+	; DDFSTOP: six units in all
	move.l	#$01080150,(a0)+	; modulos 336
	move.l	#$010a0150,(a0)+
	move.l	a1,d0			; text area: coarse 0
	bsr	.ptrs
	; sprites: 0 = the ruler, 1-7 = null
	move.w	#$0120,d1
	moveq	#8-1,d2
.sp:	move.l	sc_null,d0
	cmp.w	#7,d2
	bne.s	.sn
	move.l	sc_spr,d0
.sn:	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	dbf	d2,.sp
	; palette
	move.l	#$01800000,(a0)+	; 0 black
	move.l	#$01a20f00,(a0)+	; 17 red (sprite 0)
	move.l	#$01064c00,(a0)+	; bank 2: colour 64
	move.l	#$01800444,(a0)+
	move.l	#$01068c00,(a0)+	; bank 4: colour 128
	move.l	#$01800227,(a0)+
	move.l	#$0106ec00,(a0)+	; bank 7: colour 255
	move.l	#$01be0fff,(a0)+
	move.l	#$01060c00,(a0)+
	; planes off for lines 48-49 while the pointers move to the band area at coarse d7
	move.w	#((SC_TOP+48)<<8)|$05,(a0)+
	move.w	#$fffe,(a0)+
	move.l	#$01000201,(a0)+
	move.l	a1,d0
	add.l	#SC_BAND0*384,d0
	moveq	#0,d1
	move.w	d7,d1
	lsl.w	#3,d1
	add.l	d1,d0
	bsr	.ptrs
	; bands: planes on, BPLCON1 = delay i at the start of each band
	moveq	#0,d5			; band
	sf	d6			; wrapped past line 255
.b:	move.w	d5,d0
	mulu	#SC_BANDH,d0
	add.w	#SC_TOP+SC_BAND0,d0	; beam line
	cmp.w	#256,d0
	blo.s	.nw
	tst.b	d6
	bne.s	.nw
	st	d6
	move.l	#$ffdffffe,(a0)+
.nw:	lsl.w	#8,d0
	move.b	#$05,d0
	move.w	d0,(a0)+
	move.w	#$fffe,(a0)+
	tst.w	d5
	bne.s	.nb
	move.l	#$01000211,(a0)+
.nb:	move.w	#$0102,(a0)+
	move.w	d5,d0
	bsr	sc_bplcon1
	move.w	d0,(a0)+
	addq.w	#1,d5
	cmp.w	#SC_NBANDS,d5
	blo.s	.b
	move.w	#(((SC_TOP+SC_BAND0+SC_NBANDS*SC_BANDH)&$ff)<<8)|$05,(a0)+
	move.w	#$fffe,(a0)+
	move.l	#$01000201,(a0)+	; planes off below the bands
	move.l	#$fffffffe,(a0)+
	movem.l	(sp)+,d0-d6/a0-a3
	rts
.ptrs:	move.w	#$00e0,d1		; d0 = plane 0 address; planes 48 bytes apart
	moveq	#8-1,d2
.p:	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	add.l	#48,d0
	dbf	d2,.p
	rts

; a1 = bitmap: the instruction text (lines 0-47, coarse 0, fine 0: screen x = fetched - 64)
sc_draw_text:
	movem.l	d0-d7/a0-a3,-(sp)
	move.l	a1,a0
	move.w	#48*384/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	sc_text(pc),a2
	moveq	#0,d5			; text row
.row:	moveq	#0,d6			; column
.ch:	moveq	#0,d0
	move.b	(a2)+,d0
	beq.s	.eol
	sub.w	#32,d0
	bpl.s	.ok
	moveq	#0,d0
.ok:	lsl.w	#3,d0
	lea	font8,a3
	add.w	d0,a3
	moveq	#0,d7			; glyph line
.gl:	move.w	d5,d0
	lsl.w	#3,d0
	add.w	d7,d0			; bitmap line
	mulu	#384,d0
	add.w	d6,d0
	addq.w	#8,d0			; byte = column + 8 (64 px left of the window)
	move.b	(a3)+,d1
	moveq	#8-1,d2
.pl:	move.b	d1,0(a1,d0.l)
	add.l	#48,d0
	dbf	d2,.pl
	addq.w	#1,d7
	cmp.w	#8,d7
	blo.s	.gl
	addq.w	#1,d6
	bra.s	.ch
.eol:	addq.w	#1,d5
	cmp.w	#6,d5
	blo.s	.row
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; a1 = bitmap, d7.w = coarse: draw the 64 bands through the shear addressing
sc_draw_bands:
	movem.l	d0-d7/a0-a4,-(sp)
	moveq	#0,d5			; band = fine delay
.band:	moveq	#SC_COLA,d4
	btst	#0,d5
	beq.s	.col
	move.w	#SC_COLB,d4
.col:	moveq	#0,d6			; line in band
.line:	move.w	d5,d0
	mulu	#SC_BANDH,d0
	add.w	d6,d0
	add.w	#SC_BAND0,d0		; bitmap line L
	mulu	#384,d0
	moveq	#0,d1
	move.w	d7,d1
	lsl.w	#3,d1
	add.l	d1,d0			; + 8c: start of plane 0's window
	lea	0(a1,d0.l),a2		; a2 = window of plane 0 (planes follow, 48 bytes apart)
	moveq	#0,d3			; plane
.plane:	moveq	#0,d0			; background byte
	btst	d3,d4
	beq.s	.bg
	moveq	#-1,d0
.bg:	move.l	a2,a0
	moveq	#48-1,d1
.f:	move.b	d0,(a0)+
	dbf	d1,.f
	; white bars: fetched pixel f = x + 64 - delay; all planes set (colour 255)
	lea	sc_markers(pc),a3
	moveq	#4-1,d2
.m:	move.w	(a3)+,d0
	add.w	#64,d0
	sub.w	d5,d0			; f of the bar's first pixel
	bsr.s	.set4
	dbf	d2,.m
	lea	48(a2),a2
	addq.w	#1,d3
	cmp.w	#8,d3
	blo.s	.plane
	addq.w	#1,d6
	cmp.w	#SC_BANDH,d6
	blo.s	.line
	addq.w	#1,d5
	cmp.w	#SC_NBANDS,d5
	blo	.band
	movem.l	(sp)+,d0-d7/a0-a4
	rts
; set fetched pixels d0..d0+3 in the plane row at a2 (trashes d0/d1)
.set4:	moveq	#4-1,d1
.s4:	move.w	d1,-(sp)
	move.w	d0,d1
	lsr.w	#3,d1			; byte
	move.w	d0,-(sp)
	not.w	d0
	and.w	#7,d0			; bit = 7 - (f & 7)
	bset	d0,0(a2,d1.w)
	move.w	(sp)+,d0
	addq.w	#1,d0
	move.w	(sp)+,d1
	dbf	d1,.s4
	rts

; ---------------------------------------------------------------- the test (UI phase)
; Runs until LMB or fire; returns. a6 = $dff000. Uses the font8 glyphs and read_input.
scroll_test:
	movem.l	d0-d7/a0-a3,-(sp)
	tst.l	sc_bm0
	beq	.x
	bsr	sc_build_sprites
	moveq	#0,d7			; coarse
	moveq	#0,d4			; buffer
.step:	move.l	sc_bm0,a1
	move.l	sc_mem,a0
	tst.w	d4
	beq.s	.b0
	move.l	sc_bm1,a1
	add.l	#2048,a0
.b0:	bsr	sc_draw_text
	bsr	sc_coarse_text
	bsr	sc_draw_bands
	bsr	sc_build_list
	move.l	a0,COP1LC(a6)		; shown from the next frame on
	move.w	#$83a0,DMACON(a6)	; + sprite DMA
	eor.w	#1,d4
	move.w	#75-1,d5		; 1.5 s
.w:	bsr	read_input
	tst.w	d0
	bne.s	.done
	bsr	sc_frame
	dbf	d5,.w
	addq.w	#1,d7
	and.w	#15,d7
	bra.s	.step
.done:	move.w	#$0020,DMACON(a6)	; sprite DMA off
	move.l	text_list,COP1LC(a6)
.x:	movem.l	(sp)+,d0-d7/a0-a3
	rts

; "coarse NN" after the last text row (a1 = bitmap, d7 = coarse)
sc_coarse_text:
	movem.l	d0-d6/a3,-(sp)
	moveq	#0,d0
	move.w	d7,d0
	divu	#10,d0
	moveq	#35,d1			; column of the tens digit
	bsr.s	.dig
	swap	d0			; units
	moveq	#36,d1
	bsr.s	.dig
	movem.l	(sp)+,d0-d6/a3
	rts
; d0.w = digit, d1 = column (d0 preserved)
.dig:	move.w	d0,d4
	add.w	#'0'-32,d4
	lsl.w	#3,d4
	lea	font8,a3
	add.w	d4,a3
	moveq	#0,d2			; glyph line
.g:	move.w	#5*8,d4
	add.w	d2,d4
	mulu	#384,d4
	add.w	d1,d4
	addq.w	#8,d4
	move.b	(a3)+,d3
	moveq	#8-1,d6
.p:	move.b	d3,0(a1,d4.l)
	add.l	#48,d4
	dbf	d6,.p
	addq.w	#1,d2
	cmp.w	#8,d2
	blo.s	.g
	rts

sc_frame:
	move.l	d0,-(sp)
.f1:	move.l	VPOSR(a6),d0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	#300,d0
	bne.s	.f1
.f2:	move.l	VPOSR(a6),d0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	#300,d0
	beq.s	.f2
	move.l	(sp)+,d0
	rts

	cnop	0,4
sc_bm0:		dc.l	0
sc_bm1:		dc.l	0
sc_mem:		dc.l	0
sc_null:	dc.l	0
sc_spr:		dc.l	0
