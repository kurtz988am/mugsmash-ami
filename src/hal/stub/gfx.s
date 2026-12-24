; Mug Smashers Amiga - M2 stub of the tile decoder (T3's src/hal/gfx.s): no tile store.
; gfx_decode answers "tile not in the store" for every tile and clears the destination, which
; is the defined result for a missing tile (a transparent tile entry).

	include	"m2api.i"

	cnop	0,4
gfx_init:
	rts

; a0 = destination (tile entry, MAP_TE_SIZE bytes), d0.w = tile, d1.w = GFX_* flags
; out d0.l = -1 (not in the store); the destination is cleared
gfx_decode:
	move.l	a0,-(sp)
	moveq	#MAP_TE_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	move.l	(sp)+,a0
	moveq	#-1,d0
	rts
