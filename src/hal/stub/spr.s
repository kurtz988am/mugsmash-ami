; Mug Smashers Amiga - M2 stub of the sprite renderer (T3's src/hal/spr.s): draws nothing.
; Implements every spr_* call of src/hal/m2api.i trivially: the snapshot gets an empty piece
; list, nothing is planned or drawn. It reads no game memory.

	include	"m2api.i"

	cnop	0,4
spr_init:
	rts

; a0 = r_snap: empty piece list
spr_snap:
	clr.w	SN_NPIECES(a0)
	rts

; a0 = r_snap, a1 = target view, a2 = dirty list
spr_prepare:
spr_emit:
spr_commit:
	rts
