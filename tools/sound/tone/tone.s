; M5 T1 known tone (synthetic): a bootable payload that takes over and plays two square waves.
; Build: tools/sound/tone/build.sh -> build/m5/tone/tone.adf (src/boot/boot.s bootblock + this payload).
;   AUD0 (left):  32-byte square (16 x +127, 16 x -128), period 254, volume 64
;   AUD1 (right): the same wave, period 320, volume 32
;   AUD2 / AUD3: volume 0, DMA off. Audio filter: CIA-A PRA bit 1 cleared (LED on = filter on).
;   Expected (PAL clock 3546895 Hz): f = 3546895 / (period * 32) -> 436.38 Hz left, 346.38 Hz right.
; Status at $000100 after start: 'TONE', then a main-loop counter (long) at $000104.
; Payload header (read by adf.py): 'MUGP', load address; entry follows the header.

LOADADDR	= $2000
STATUS		= $100

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
start:
	lea	$dff000,a6
	move.w	#$7fff,$9a(a6)		; INTENA: all off
	move.w	#$7fff,$9c(a6)		; INTREQ: clear
	move.w	#$7fff,$96(a6)		; DMACON: all off
	move.w	#$00ff,$9e(a6)		; ADKCON: no audio modulation
	bclr	#1,$bfe001		; LED on: audio filter on (a known state)
	move.w	#$000,$180(a6)		; COLOR00 black

	lea	wave,a0
	move.l	a0,$a0(a6)		; AUD0LC
	move.w	#16,$a4(a6)		; AUD0LEN (words)
	move.w	#254,$a6(a6)		; AUD0PER
	move.w	#64,$a8(a6)		; AUD0VOL
	move.l	a0,$b0(a6)		; AUD1LC
	move.w	#16,$b4(a6)		; AUD1LEN
	move.w	#320,$b6(a6)		; AUD1PER
	move.w	#32,$b8(a6)		; AUD1VOL
	clr.w	$c8(a6)			; AUD2VOL
	clr.w	$d8(a6)			; AUD3VOL
	move.w	#$8203,$96(a6)		; DMACON: SET | DMAEN | AUD1 | AUD0

	lea	STATUS.w,a5
	move.l	#'TONE',(a5)
	clr.l	4(a5)
.loop:	addq.l	#1,4(a5)
	bra.s	.loop

	cnop	0,4
wave:	dcb.b	16,$7f
	dcb.b	16,$80
