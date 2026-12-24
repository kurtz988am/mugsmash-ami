; sel.s (session 30 part 10, sel1; sel2): the test disks' stage select (m2.py --define STAGESEL; never in the product).
; OPTIONS' STAGE line (hal.s, line 6) keeps the stage 0-6 (= STAGE 1-7) in SEL_SG, an unused byte of the settings
; block (SET_CHECK's low byte: 0 at the takeover, DEFAULTS leaves it). sel_go, from ld_scene (load.s) before its unit
; check (d0 = 0 there, ld_scene restores it): a game's first pass (d6 = $10, d5 = 0: the start screen's $000388 has
; just set it) with STAGE n > 1 goes to stage n the arcade's own way: d6 = n << 4 with phase 0, as main does at every
; stage's end ($0004DC: moveq #$20,d6 / clr.w d5), and stage 1's phase-0 game-start work that later stages' phase 0
; lacks ($0003B0: L019C68, $1861 and $1652 cleared); that stage's phase 0 sets its own variables ($174 ... $1B8);
; ld_scene's check then loads its unit. L019C68 (C, saves d7/a2/a3) calls C routines (they save d2-d7) and $0031BC
; ($01A3AC, $0047EC: a4 too): every register but a5 / a7 is kept around it. Returns d0 = 0 when it changes nothing.
; sel2: the scripted-input table must stay in the resident (an S2 table is overwritten in a bank build: the boot hang
; of sel1): mkset_sel.sh builds with --tables hal, so a STAGESEL build that does not fit fails instead.
; The sea's step (session 32, deferred 271; builds with PF_XSUB): SET_CHECK's high byte 0-2 = 4 / 8 / 16 px, set by
; F1 / F2 / F3 in hal.s key_scan, read by pf.s pf_prepare; 0 at the takeover (the product's 4 px).
SEL_SG		= SET_CHECK+1
sel_go:
	cmp.w	#$10,d6
	bne.s	.x
	tst.w	d5
	bne.s	.x
	or.b	SET_BASE+SEL_SG,d0
	beq.s	.x
	lsl.b	#4,d0
	add.b	d0,d6			; $10 + (n - 1) << 4 (d6.w = $10 here)
	movem.l	d0-d7/a0-a4/a6,-(sp)
	jsr	$19c68			; stage 1's phase 0 ($0003B0): the game's arrays (players, score, actors)
	movem.l	(sp)+,d0-d7/a0-a4/a6
	clr.b	$1861(a5)
	clr.b	$1652(a5)
.x:	rts
	ifd	SND_MEAS
	fail	"sel.s: STAGESEL with SND_MEAS (opt_nm's indices)"
	endc
