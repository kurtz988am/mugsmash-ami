; Mug Smashers Amiga - blitter BOB throughput micro-benchmark (test payload).
; Build: vasmm68k_mot -Fbin -m68000 -o build/amiga/bobbench.bin src/test/bobbench.s
;
; Measures how many 16x16 masked (cookie-cut) blitter objects can be drawn per 50 Hz frame,
; each with a background restore, with the CPU doing nothing but feeding the blitter.
; Per object:  1) restore: A->D copy (minterm $F0) of a 32x16xP area from a pristine
;                 background buffer to the screen,
;              2) draw: A=mask B=data C=D=screen, minterm $CA, shift = x & 15,
;                 32 px wide (1-word source + ALWM=0 trick), 16 lines x P planes.
; Screen: PAL lores 320x256, P interleaved bitplanes, displayed (bitplane DMA on).
; The CPU waits for the blitter before each blit (BBUSY polling), so per-blit CPU setup
; time is included, like in a simple game engine.
;
; Each configuration runs 2 settle frames then counts objects over NFRAMES frames
; (VBL-to-VBL, level 3 interrupt). Results at $000200 (read from a chip-RAM dump):
;   $200 'BNCH'  $204 number of configs done  $208 NFRAMES  $20C AttnFlags
;   $210 + 16*i: config word (P | fmode<<8 | nasty<<16 | mode<<24), objects, frames, 0
; mode 0 = restore+draw, 1 = draw only, 2 = restore only.
; OCS machines run the P<=5 configs; AGA machines (LISAID $F8) also run 8-plane configs.

LOADADDR	= $2000
SCREEN		= $20000		; up to 81920 bytes (8 planes)
BACKGND		= $40000		; pristine background, same size
BOBDATA		= $60000		; 1 word x 16 lines x 8 planes
BOBMASK		= $60200
COPPER		= $60400
POSTAB		= $60800		; NPOS x 8 bytes
NPOS		= 64
NFRAMES		= 50
RES		= $200

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
start:
	lea	$dff000,a6
	lea	$1ff0.w,sp		; stack below the payload
	move.l	d0,attn
	lea	RES.w,a0
	moveq	#(16+16*16)/4-1,d1
.clr:	clr.l	(a0)+
	dbf	d1,.clr
	move.l	#'BNCH',RES.w
	move.l	#NFRAMES,RES+8.w
	move.l	d0,RES+12.w

	; AGA? (LISAID low byte $F8)
	moveq	#0,d1
	move.w	$7c(a6),d0
	cmp.b	#$f8,d0
	bne.s	.ocs
	moveq	#1,d1
.ocs:	move.b	d1,is_aga

	; BOB data/mask (8 planes worth): data = $5AA5 pattern, mask = a 12-px wide blob
	lea	BOBDATA,a0
	lea	BOBMASK,a1
	move.w	#16*8-1,d0
.bd:	move.w	#$5aa5,(a0)+
	move.w	#$3ffc,(a1)+
	dbf	d0,.bd
	; background pattern, 128 KB (covers 8 planes)
	lea	BACKGND,a0
	move.l	#$f0f0f0f0,d1
	move.w	#81920/4-1,d0
.bg:	move.l	d1,(a0)+
	ror.l	#1,d1
	dbf	d0,.bg

	move.l	#vbl,$6c.w
	move.w	#$7fff,$9c(a6)
	move.w	#$c020,$9a(a6)		; VERTB
	move.w	#$2000,sr

	lea	configs(pc),a5
.next:	move.l	(a5)+,d7
	beq.s	.done
	btst	#3,d7			; P = 8 needs AGA
	beq.s	.run
	tst.b	is_aga
	beq.s	.next
.run:	bsr	run_config
	bra.s	.next
.done:	move.l	#'DONE',RES+4+256.w	; marker after the table area
.idle:	bra.s	.idle

; d7 = config word
run_config:
	movem.l	d0-d6/a0-a5,-(sp)
	move.w	#$07ff,$96(a6)		; all DMA off except master
	moveq	#0,d6
	move.b	d7,d6			; d6 = P (planes)
	; rowbytes = 40*P ; BLTSIZE = (16*P)<<6 | 2
	move.w	d6,d0
	mulu	#40,d0
	move.w	d0,rowbytes
	move.w	d6,d0
	lsl.w	#4,d0
	lsl.w	#6,d0
	addq.w	#2,d0
	move.w	d0,bltsize
	; position table: offset.l, con0.w, con1.w
	lea	POSTAB,a0
	moveq	#0,d1			; i
.pt:	move.w	d1,d2
	mulu	#53,d2
	addq.l	#7,d2
	divu	#288,d2
	swap	d2			; x = (i*53+7) mod 288
	move.w	d1,d3
	mulu	#29,d3
	addq.l	#3,d3
	divu	#240,d3
	swap	d3			; y = (i*29+3) mod 240
	mulu	rowbytes(pc),d3		; y*rowbytes
	move.w	d2,d4
	lsr.w	#4,d4
	add.w	d4,d4
	ext.l	d4
	add.l	d4,d3
	move.l	d3,(a0)+
	and.w	#15,d2
	ror.w	#4,d2			; shift << 12
	move.w	d2,d4
	or.w	#$0fca,d4
	move.w	d4,(a0)+		; BLTCON0 (cookie)
	move.w	d2,(a0)+		; BLTCON1 (B shift)
	addq.w	#1,d1
	cmp.w	#NPOS,d1
	bne.s	.pt
	; screen = background
	lea	BACKGND,a0
	lea	SCREEN,a1
	move.w	#81920/4-1,d0
.cs:	move.l	(a0)+,(a1)+
	dbf	d0,.cs
	; copper list
	lea	COPPER,a0
	move.l	#$01000000,d0
	cmp.w	#8,d6
	bne.s	.p
	move.w	#$0210,d0		; 8 planes: BPU3
	bra.s	.p2
.p:	move.w	d6,d0
	ror.w	#4,d0			; P << 12
	or.w	#$0200,d0
.p2:	move.l	d0,(a0)+		; BPLCON0
	move.l	#$01020000,(a0)+
	move.l	#$01040000,(a0)+
	tst.b	is_aga
	beq.s	.noaga
	move.l	#$01060c00,(a0)+
	move.l	#$010c0011,(a0)+
	move.l	d7,d0
	lsr.l	#8,d0
	and.w	#3,d0
	or.l	#$01fc0000,d0		; FMODE
	move.l	d0,(a0)+
.noaga:	move.l	#$008e2c81,(a0)+
	move.l	#$00902cc1,(a0)+
	move.l	#$00920038,(a0)+
	move.l	#$009400d0,(a0)+
	moveq	#0,d0			; modulo = 40*(P-1) [- 8 for FMODE 3]
	move.w	rowbytes(pc),d0
	sub.w	#40,d0
	btst	#9,d7
	beq.s	.m1
	subq.w	#8,d0
.m1:	move.w	#$0108,(a0)+
	move.w	d0,(a0)+
	move.w	#$010a,(a0)+
	move.w	d0,(a0)+
	move.l	#SCREEN,d0		; bitplane pointers
	move.w	#$00e0,d1
	move.w	d6,d2
	subq.w	#1,d2
.bp:	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	add.l	#40,d0
	dbf	d2,.bp
	move.l	#$fffffffe,(a0)+
	move.l	#COPPER,$80(a6)
	move.w	d0,$88(a6)
	move.w	#$8000+$0200+$0100+$0080+$0040,d0	; DMAEN BPLEN COPEN BLTEN
	btst	#16,d7
	beq.s	.nn
	or.w	#$0400,d0		; BLTPRI ("blitter nasty")
.nn:	move.w	d0,$96(a6)

	; settle 2 frames, then sync to a VBL
	move.l	frames(pc),d0
	addq.l	#3,d0
.s:	cmp.l	frames(pc),d0
	bne.s	.s
	move.l	d0,d5
	add.l	#NFRAMES,d5		; stop when frames == d5
	; constant registers
	lea	SCREEN,a2
	lea	BACKGND,a4
	moveq	#0,d4			; object counter
	move.w	bltsize(pc),d3
	move.l	d7,d2
	swap	d2
	lsr.w	#8,d2			; d2 = mode
	lea	POSTAB,a0
	moveq	#NPOS-1,d6
.obj:	move.l	(a0)+,d0		; dst offset
	lea	(a2,d0.l),a3
	cmp.b	#1,d2
	beq.s	.draw
	; ---- restore: background -> screen
	lea	(a4,d0.l),a1
	tst.w	$02(a6)
.w1:	btst	#6,$02(a6)
	bne.s	.w1
	move.l	#$09f00000,$40(a6)
	move.l	#$ffffffff,$44(a6)
	move.l	a1,$50(a6)
	move.l	a3,$54(a6)
	move.l	#$00240024,$64(a6)	; AMOD, DMOD = 36
	move.w	d3,$58(a6)
	cmp.b	#2,d2
	beq.s	.skipd
.draw:	; ---- cookie-cut: A=mask B=data C=D=screen
	tst.w	$02(a6)
.w2:	btst	#6,$02(a6)
	bne.s	.w2
	move.l	(a0),$40(a6)		; BLTCON0/1
	move.l	#$ffff0000,$44(a6)	; AFWM, ALWM=0
	move.l	a3,$48(a6)		; C
	move.l	#BOBDATA,$4c(a6)	; B
	move.l	#BOBMASK,$50(a6)	; A
	move.l	a3,$54(a6)		; D
	move.l	#$0024fffe,$60(a6)	; CMOD=36, BMOD=-2
	move.l	#$fffe0024,$64(a6)	; AMOD=-2, DMOD=36
	move.w	d3,$58(a6)
.skipd:	addq.l	#4,a0
	addq.l	#1,d4
	dbf	d6,.nopos
	lea	POSTAB,a0
	moveq	#NPOS-1,d6
.nopos:	cmp.l	frames(pc),d5
	bne.w	.obj
	tst.w	$02(a6)
.w3:	btst	#6,$02(a6)
	bne.s	.w3
	; store result
	move.l	RES+4.w,d0
	lsl.l	#4,d0
	lea	RES+16.w,a1
	add.l	d0,a1
	move.l	d7,(a1)+
	move.l	d4,(a1)+
	move.l	#NFRAMES,(a1)+
	addq.l	#1,RES+4.w
	movem.l	(sp)+,d0-d6/a0-a5
	rts

vbl:	addq.l	#1,frames
	move.w	#$0020,$dff09c
	move.w	#$0020,$dff09c
	rte

	cnop	0,4
frames:		dc.l	0
attn:		dc.l	0
rowbytes:	dc.w	0
bltsize:	dc.w	0
is_aga:		dc.b	0
	even
; config word: P | fmode<<8 | nasty<<16 | mode<<24 ; 0 terminates
configs:
	dc.l	4, 4+$10000, 5, 5+$10000
	dc.l	4+$1000000, 4+$2000000, 5+$1000000, 5+$2000000
	dc.l	8, 8+$300, 8+$300+$10000, 8+$300+$1000000, 8+$300+$2000000
	dc.l	0
