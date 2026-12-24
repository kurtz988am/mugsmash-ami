; Mug Smashers Amiga - M2 stub of the playfield (T1's src/hal/pf.s): draws nothing.
; Implements every pf_* call of src/hal/m2api.i trivially: static views of the three bitmaps
; (origin 0, window at bitmap x 0, line 0), no VRAM shadows, an empty dirty list, and a display
; header that turns the bitplanes off (black screen). It never writes to a bitmap, so the stub
; payload leaves chip RAM outside the renderer's own blocks untouched.

	include	"m2api.i"

	cnop	0,4
; ---------------------------------------------------------------- pf_init
pf_init:
	movem.l	d0/a0-a1,-(sp)
	lea	pf_views,a0
	moveq	#3*BV_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	pf_views,a0
	move.l	#MAP_BMA_BASE,BV_BASE+0*BV_SIZE(a0)
	move.w	#PV_A,BV_ID+0*BV_SIZE(a0)
	move.l	#MAP_BMB_BASE,BV_BASE+1*BV_SIZE(a0)
	move.w	#PV_B,BV_ID+1*BV_SIZE(a0)
	move.l	#MAP_CLEAN_BASE,BV_BASE+2*BV_SIZE(a0)
	move.w	#PV_CLEAN,BV_ID+2*BV_SIZE(a0)
	clr.l	pf_dirty		; PD_COUNT = 0, PD_FLAGS = 0
	movem.l	(sp)+,d0/a0-a1
	rts

; ---------------------------------------------------------------- pf_view
; d0.w = PV_A / PV_B / PV_CLEAN; out a0 = view
pf_view:
	move.l	d0,-(sp)
	and.w	#3,d0
	cmp.w	#PV_CLEAN,d0
	bls.s	.ok
	moveq	#PV_CLEAN,d0
.ok:	mulu.w	#BV_SIZE,d0
	lea	pf_views,a0
	add.l	d0,a0
	move.l	(sp)+,d0
	rts

; ---------------------------------------------------------------- pf_snap
; a0 = r_snap: no VRAM shadows in the stub (SN_FGVRAM = SN_BGVRAM = 0)
pf_snap:
	clr.l	SN_FGVRAM(a0)
	clr.l	SN_BGVRAM(a0)
	rts

; ---------------------------------------------------------------- pf_prepare
; a0 = r_snap, a1 = target view; out a2 = dirty list (always empty)
pf_prepare:
	lea	pf_dirty,a2
	rts

; ---------------------------------------------------------------- pf_emit / pf_commit
pf_emit:
pf_commit:
	rts

; ---------------------------------------------------------------- pf_header
; a0 = output, a1 = target view; out a0 advanced. Bitplanes off, black screen.
pf_header:
	CMOVE	BPLCON0,$0200,a0	; no bitplanes, COLOR
	CMOVE	BPLCON3,$0c00,a0
	CMOVE	FMODE,$0000,a0
	CMOVE	COLOR00,$0000,a0
	rts

	cnop	0,4
pf_views:	ds.b	3*BV_SIZE
pf_dirty:	ds.b	PD_ENTRY
