; sndburn.s (s5m1, M5 B7, docs/m5-design.md 13.1 T4 (i)): a diagnosis build's burn. snd.s includes it under
; SND_BURN (--define SND_BURN=N, N = percent of a frame): every served tick ends by waiting 71 x N E clocks on
; CIA-B timer B (the clock SND_DIAG reads), not a loop count: the same time on every CPU. 2.0009 ticks a frame
; (313 lines x 227 CCK / 5 / SND_TB, HRM) -> 142 x N E = 710 x N CCK a frame. The run-time word SND_BRN+BR_PCT
; (snd_reset: N) sets it without a rebuild (0 = off); the block (snd.s) records what each tick burned.

; snd_brn (snd_tick, IPL 4, after the engine; d0-d2/a0 free): wait until timer B has counted BR_E1 x BR_PCT
; E clocks since the call. Records BR_LAST, BR_SUM, BR_N.
snd_brn:
	move.w	SND_BRN+BR_PCT,d2
	beq.s	.x
	ifd	SND_MEAS
	cmp.w	#50,d2
	bls.s	.k
	moveq	#50,d2			; s5m2: at most 50 % (s5p1: N >= 101 never ends the wait)
.k:
	endc
	mulu.w	#BR_E1,d2		; the E clocks to burn
	bsr.s	snd_btb
	move.w	d0,a0			; the start's count
.w:	bsr.s	snd_btb
	move.w	a0,d1
	sub.w	d0,d1			; E clocks since the start (timer B counts down)
	bpl.s	.p
	add.w	#SND_TB,d1		; it reloaded meanwhile
.p:	cmp.w	d2,d1
	blo.s	.w
	move.w	d1,SND_BRN+BR_LAST
	moveq	#0,d0
	move.w	d1,d0
	add.l	d0,SND_BRN+BR_SUM
	addq.l	#1,SND_BRN+BR_N
.x:	rts

; snd_btb: d0.w = CIA-B timer B's count (high, low, high again until the highs agree; as snd_dg). Uses d1.
snd_btb:
.r:	move.b	CIAB_TBHI,d1
	move.b	CIAB_TBLO,d0
	cmp.b	CIAB_TBHI,d1
	bne.s	.r
	lsl.w	#8,d1
	and.w	#$ff,d0
	or.w	d1,d0
	rts
