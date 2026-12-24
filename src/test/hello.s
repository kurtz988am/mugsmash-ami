; Mug Smashers Amiga - "hello" test payload for the boot/emulator harness.
; Build: vasmm68k_mot -Fbin -m68000 -o build/amiga/hello.bin src/test/hello.s
;
; Shows an unmistakable, static picture (OCS-compatible, also correct on AGA):
;   PAL lores 320x256, DIW $2c81-$2cc1, 4 bitplanes.
;   Lines   0..127: 8 copper colour bars (COLOR00 changed every 16 lines), bitplanes empty.
;   Lines 128..255: 16 vertical bands of 20 px, band k = colour register k (bitplane pattern).
; Writes a status block at $000100 (checked from a chip-RAM dump by tools/amiga/emu.py):
;   $100 'HELO'  $104 vblank counter (level-3 interrupt)  $108 AttnFlags  $10C MaxLocMem
;   $110 exec version  $114 DENISEID/LISAID word ($dff07c)  $118 VPOSR ($dff004)
;   $11C main-loop counter
;
; Payload header (read by adf.py): 'MUGP', load address; entry follows the header.

LOADADDR	= $2000
PLANES		= 4
BPR		= 40			; bytes per row
ROWS		= 256
PLANESIZE	= BPR*ROWS
STATUS		= $100

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
start:
	lea	$dff000,a6
	lea	stack_top,sp
	lea	STATUS.w,a5
	move.l	#'HELO',(a5)
	clr.l	4(a5)
	move.l	d0,8(a5)
	move.l	d1,12(a5)
	move.l	d2,16(a5)
	moveq	#0,d3
	move.w	$7c(a6),d3
	move.l	d3,20(a5)
	move.l	4(a6),24(a5)		; VPOSR + VHPOSR
	clr.l	28(a5)

	; clear bitplanes (BSS is not part of the loaded file)
	lea	planes,a0
	move.l	#PLANES*PLANESIZE/4-1,d0
.clr:	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.clr

	; build row 128 of every plane: pixel x has colour x/20
	lea	planes+128*BPR,a1
	moveq	#0,d1			; x
.px:	move.l	d1,d2
	divu	#20,d2			; d2.w = colour
	move.w	d1,d3
	lsr.w	#3,d3			; byte
	move.w	d1,d4
	not.w	d4
	and.w	#7,d4			; bit
	move.l	a1,a0
	moveq	#PLANES-1,d5
.pl:	lsr.w	#1,d2
	bcc.s	.nb
	bset	d4,(a0,d3.w)
.nb:	add.l	#PLANESIZE,a0
	dbf	d5,.pl
	addq.w	#1,d1
	cmp.w	#320,d1
	bne.s	.px
	; replicate row 128 to rows 129..255 in each plane
	moveq	#PLANES-1,d5
	lea	planes+128*BPR,a1
.rp:	move.l	a1,a0
	lea	BPR(a1),a2
	move.w	#127*BPR/4-1,d0
.cp:	move.l	(a0)+,(a2)+
	dbf	d0,.cp
	add.l	#PLANESIZE,a1
	dbf	d5,.rp

	; bitplane pointers into the copper list
	lea	cop_bpl+2,a0
	move.l	#planes,d0
	moveq	#PLANES-1,d5
.bp:	swap	d0
	move.w	d0,(a0)
	swap	d0
	move.w	d0,4(a0)
	addq.l	#8,a0
	add.l	#PLANESIZE,d0
	dbf	d5,.bp

	; vblank interrupt (VBR = 0 guaranteed by the bootblock)
	move.l	#vbl,$6c.w
	move.l	#copper,$80(a6)		; COP1LC
	move.w	d0,$88(a6)		; COPJMP1
	move.w	#$8380,$96(a6)		; DMAEN|BPLEN|COPEN
	move.w	#$7fff,$9c(a6)
	move.w	#$c020,$9a(a6)		; INTEN|VERTB
	move.w	#$2000,sr
.main:	addq.l	#1,28(a5)
	bra.s	.main

vbl:	addq.l	#1,STATUS+4.w
	move.w	#$0020,$dff09c
	move.w	#$0020,$dff09c
	rte

	cnop	0,4
copper:
	dc.w	$0100,$4200		; BPLCON0: 4 planes, COLOR
	dc.w	$0102,$0000,$0104,$0000
	dc.w	$0106,$0c00,$010c,$0011,$01fc,$0000	; AGA: BPLCON3/4, FMODE = OCS defaults
	dc.w	$008e,$2c81,$0090,$2cc1	; DIWSTRT/DIWSTOP 320x256
	dc.w	$0092,$0038,$0094,$00d0	; DDFSTRT/DDFSTOP
	dc.w	$0108,$0000,$010a,$0000	; modulos
cop_bpl:
	dc.w	$00e0,0,$00e2,0,$00e4,0,$00e6,0
	dc.w	$00e8,0,$00ea,0,$00ec,0,$00ee,0
	dc.w	$0180,$0000
	dc.w	$0182,$0f00,$0184,$00f0,$0186,$000f,$0188,$0ff0
	dc.w	$018a,$00ff,$018c,$0f0f,$018e,$0fff,$0190,$0888
	dc.w	$0192,$0f80,$0194,$008f,$0196,$08f0,$0198,$0f08
	dc.w	$019a,$00f8,$019c,$080f,$019e,$0444
BAR	macro
	dc.w	((($2c+\1*16)&$ff)<<8)|$07,$fffe,$0180,\2
	endm
	BAR	0,$0f00
	BAR	1,$00f0
	BAR	2,$000f
	BAR	3,$0ff0
	BAR	4,$00ff
	BAR	5,$0f0f
	BAR	6,$0fff
	BAR	7,$0f80
	BAR	8,$0000
	dc.w	$ffff,$fffe
end_of_file:
	cnop	0,8
; ---- BSS (not part of the file; cleared at run time) ----
planes		= *
stack_top	= planes+PLANES*PLANESIZE+4096
