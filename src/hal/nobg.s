; Mug Smashers Amiga - stand-in for the BG renderer (src/hal/bg.s), same API.
; Used by `tools/build/m1.py --no-bg`. It draws nothing and leaves the display off;
; bg_shadow = bg_scroll = 0 tell the harness (status block +$10/+$14) that no renderer runs.

bg_shadow	= 0
bg_scroll	= 0

bg_init:
	move.l	a0,-(sp)
	lea	$dff000,a0
	move.w	#$0200,$100(a0)		; BPLCON0: no bitplanes
	move.w	#$0c00,$106(a0)		; BPLCON3: OCS-compatible defaults
	move.w	#$0000,$1fc(a0)		; FMODE
	move.w	#$0000,$180(a0)		; COLOR00: black
	move.l	(sp)+,a0
	rts

bg_frame:
	rts
