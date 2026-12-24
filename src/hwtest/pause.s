; Mug Smashers Amiga - hardware test: blitter pause and resume through DMACON BLTEN.
; Included by src/hwtest/hwtest.s. 68000 code, supervisor, a6 = $dff000.
;
; Each trial draws one random blit twice from the same start picture: once without a pause
; (reference) and once with pauses (DMACON BLTEN cleared, then set again), and compares the
; two results byte for byte, guard bytes included, plus the blitter-zero flag. Each of the
; two runs follows the same priming blit, so both start from the same shifter state.
;   cpu variant:    the CPU clears and sets BLTEN after random beam-timed delays, 1-3 pauses
;                   per blit; one pause in eight lasts one to two frames (spans a vblank).
;   copper variant: the copper clears BLTEN at a random beam position inside the blit (as the
;                   M2 display list does at line 0); the CPU sets it again 1-40 lines later,
;                   or in the next frame for one trial in eight.
; A pause "hit" is a pause during which BBUSY read 1 (the blit was really frozen). A "leak"
; is a hit whose blit finished while BLTEN was still off (it would count as a FAIL too).
; Modes: ABCD cookie-cut, ACD, AD, D only (all with random shifts, masks, sizes up to
; 40 words x 64 lines on a 96-byte row stride) and AD in descending mode.

P_STRIDE	= 96
P_GUARD		= 128
P_TRIALS	= 48

pmode_tab:				; BLTCON0 channel+minterm bits, descending, cost
	dc.w	$0fca,0,4
	dc.w	$0bca,0,3
	dc.w	$09f0,0,2
	dc.w	$01f0,0,2
	dc.w	$09f0,1,2
pmode_names:
	dc.b	'ABCD  ',0,0
	dc.b	'ACD   ',0,0
	dc.b	'AD    ',0,0
	dc.b	'D     ',0,0
	dc.b	'ADdesc',0,0
NPM		= 5

; ---------------------------------------------------------------- beam clock
; d0 = colour clocks since the start of this frame (line * 227 + hpos)
beam_now:
	move.l	d1,-(sp)
.r:	move.l	VPOSR(a6),d0
	move.l	VPOSR(a6),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0
	bne.s	.r
	move.l	d1,d0
	lsr.l	#8,d0
	and.l	#$1ff,d0
	mulu	#227,d0
	and.l	#$ff,d1
	add.l	d1,d0
	move.l	(sp)+,d1
	rts

; wait d0.l colour clocks (polling the beam; frame wraps handled)
wait_cck:
	movem.l	d0-d3,-(sp)
	move.l	d0,d3			; remaining
	bsr	beam_now
	move.l	d0,d2			; last
.l:	bsr	beam_now
	move.l	d0,d1
	sub.l	d2,d1
	bpl.s	.p
	add.l	frame_cck,d1		; wrapped into the next frame
.p:	move.l	d0,d2
	sub.l	d1,d3
	bgt.s	.l
	movem.l	(sp)+,d0-d3
	rts

; d0 = random number below d1 (d1 > 0)
rnd_below:
	move.l	d1,-(sp)
	bsr	rng_next
	and.l	#$7fffffff,d0
	bsr	udiv32
	move.l	d1,d0
	move.l	(sp)+,d1
	rts

; ---------------------------------------------------------------- trial setup
; Picks the random blit for mode d5 into p_* variables and fills nothing.
pick_blit:
	movem.l	d0-d2/a0,-(sp)
	moveq	#40,d1
	bsr	rnd_below
	addq.w	#1,d0
	move.w	d0,p_w
	moveq	#64,d1
	bsr	rnd_below
	addq.w	#1,d0
	move.w	d0,p_h
	bsr	rng_next
	move.l	d0,p_masks		; FWM:LWM
	bsr	rng_next
	move.w	d0,p_adat
	swap	d0
	move.w	d0,p_bdat
	bsr	rng_next
	and.w	#$f000,d0		; ASH
	move.w	d0,p_ash
	bsr	rng_next
	and.w	#$f000,d0		; BSH
	move.w	d0,p_bsh
	moveq	#8,d1
	bsr	rnd_below
	add.w	d0,d0
	move.w	d0,p_offa		; source offsets (bytes, even)
	moveq	#8,d1
	bsr	rnd_below
	add.w	d0,d0
	move.w	d0,p_offd
	lea	pmode_tab(pc),a0
	move.w	d5,d0
	mulu	#6,d0
	add.w	d0,a0
	move.w	(a0)+,d0
	or.w	p_ash,d0
	move.w	d0,p_con0
	move.w	(a0)+,d0		; descending
	move.w	d0,p_desc
	move.w	p_bsh,d1
	tst.w	d0
	beq.s	.asc
	or.w	#2,d1			; DESC
.asc:	move.w	d1,p_con1
	move.w	(a0)+,d0
	mulu	p_w,d0
	mulu	p_h,d0
	move.l	d0,p_dur		; nominal colour clocks
	; bytes to copy and compare: guards + rows
	move.w	p_h,d0
	mulu	#P_STRIDE,d0
	add.l	#2*P_GUARD+16,d0
	move.l	d0,p_len
	movem.l	(sp)+,d0-d2/a0
	rts

; a1 = destination buffer (D_ref or D_test): load the blitter registers and start the blit
start_blit:
	movem.l	d0-d2/a0-a1,-(sp)
	bsr	blt_wait
	move.w	p_con0,BLTCON0(a6)
	move.w	p_con1,BLTCON1(a6)
	move.l	p_masks,BLTAFWM(a6)
	move.w	#P_STRIDE,d0
	sub.w	p_w,d0
	sub.w	p_w,d0
	move.w	d0,BLTAMOD(a6)
	move.w	d0,BLTBMOD(a6)
	move.w	d0,BLTCMOD(a6)
	move.w	d0,BLTDMOD(a6)
	move.w	p_adat,BLTADAT(a6)
	move.w	p_bdat,BLTBDAT(a6)
	move.w	#0,BLTCDAT(a6)
	moveq	#0,d1			; descending: offset of the last word
	tst.w	p_desc
	beq.s	.a
	move.w	p_h,d1
	subq.w	#1,d1
	mulu	#P_STRIDE,d1
	moveq	#0,d2
	move.w	p_w,d2
	subq.w	#1,d2
	add.l	d2,d1
	add.l	d2,d1
.a:	moveq	#0,d2
	move.w	p_offa,d2
	add.l	d1,d2
	move.l	bufA,d0
	add.l	#P_GUARD,d0
	add.l	d2,d0
	move.l	d0,BLTAPT(a6)
	move.l	bufB,d0
	add.l	#P_GUARD,d0
	add.l	d2,d0
	move.l	d0,BLTBPT(a6)
	moveq	#0,d2
	move.w	p_offd,d2
	add.l	d1,d2
	move.l	a1,d0
	add.l	#P_GUARD,d0
	add.l	d2,d0
	move.l	d0,BLTCPT(a6)		; C = D: in place, as on a screen
	move.l	d0,BLTDPT(a6)
	move.w	p_h,d0
	lsl.w	#6,d0
	or.w	p_w,d0
	move.w	d0,BLTSIZE(a6)		; go
	movem.l	(sp)+,d0-d2/a0-a1
	rts

; copy p_len bytes from D_init to a1
init_dest:
	movem.l	d0/a0-a1,-(sp)
	move.l	bufDinit,a0
	move.l	p_len,d0
	lsr.l	#2,d0
	subq.l	#1,d0
.c:	move.l	(a0)+,(a1)+
	subq.l	#1,d0
	bcc.s	.c
	movem.l	(sp)+,d0/a0-a1
	rts

; d0 = 0 if D_ref and D_test match over p_len bytes
cmp_dest:
	movem.l	d1/a0-a1,-(sp)
	move.l	bufDref,a0
	move.l	bufDtest,a1
	move.l	p_len,d1
	lsr.l	#2,d1
	subq.l	#1,d1
	moveq	#0,d0
.c:	cmpm.l	(a0)+,(a1)+
	bne.s	.diff
	subq.l	#1,d1
	bcc.s	.c
	bra.s	.x
.diff:	moveq	#1,d0
.x:	movem.l	(sp)+,d1/a0-a1
	rts

; ---------------------------------------------------------------- one trial
; d5 = mode, d4 = variant (0 cpu, 1 copper). Updates p_pass/p_fail/p_hit/p_leak.
pause_trial:
	movem.l	d0-d7/a0-a2,-(sp)
	bsr	pick_blit
	; The shifters keep the previous A and B data word across blits, and the first word of
	; a shifted blit uses it: both runs start right after the same priming blit (the same
	; blit into a scratch buffer), so they start from the same blitter state.
	move.l	bufD,a1
	bsr	start_blit
	bsr	blt_wait
	; reference
	move.l	bufDref,a1
	bsr	init_dest
	bsr	start_blit
	bsr	blt_wait
	move.w	DMACONR(a6),d0
	and.w	#$2000,d0		; BZERO
	move.w	d0,p_zref
	move.l	bufD,a1
	bsr	start_blit
	bsr	blt_wait
	; paused run
	move.l	bufDtest,a1
	bsr	init_dest
	sf	p_leaked
	tst.w	d4
	bne	.cop
	; ---- cpu variant
	moveq	#3,d1
	bsr	rnd_below
	move.w	d0,d6			; pauses - 1
	bsr	start_blit
.pl:	move.l	p_dur,d1
	moveq	#0,d0
	move.w	d6,d0
	addq.w	#1,d0
	move.l	d0,d2
	move.l	d1,d0
	move.l	d2,d1
	bsr	udiv32
	addq.l	#1,d0
	move.l	d0,d1
	bsr	rnd_below
	bsr	wait_cck
	move.w	#$0040,DMACON(a6)	; BLTEN off: pause
	tst.w	DMACONR(a6)
	move.w	DMACONR(a6),d7		; BBUSY at the pause
	moveq	#8,d1
	bsr	rnd_below
	tst.w	d0
	bne.s	.short
	move.l	frame_cck,d1
	bsr	rnd_below
	add.l	frame_cck,d0
	bra.s	.wt
.short:	move.l	#1024,d1
	bsr	rnd_below
.wt:	bsr	wait_cck
	btst	#14,d7
	beq.s	.nb
	addq.l	#1,p_hit
	move.w	DMACONR(a6),d0		; still busy after the pause?
	btst	#14,d0
	bne.s	.nb
	st	p_leaked
.nb:	move.w	#$8040,DMACON(a6)	; resume
	dbf	d6,.pl
	bra	.fin
	; ---- copper variant
.cop:	moveq	#120,d1
	bsr	rnd_below
	add.w	#40,d0
	move.w	d0,d6			; start line L0
	move.l	p_dur,d0
	divu	#227,d0
	and.l	#$ffff,d0
	addq.l	#2,d0
	move.l	d0,d1
	bsr	rnd_below
	add.w	d6,d0
	cmp.w	#250,d0
	bls.s	.y1
	move.w	#250,d0
.y1:	move.w	d0,d7			; pause line y1
	moveq	#100,d1
	bsr	rnd_below
	add.w	d0,d0
	add.w	#$20,d0			; pause hpos
	; patch the pause list: WAIT (y1, x1), MOVE DMACON = $0040
	move.l	plist_pause,a0
	move.w	d7,d1
	lsl.w	#8,d1
	move.b	d0,d1
	or.w	#1,d1
	move.w	d1,(a0)
	move.w	#$fffe,2(a0)
	move.w	#$0096,4(a0)
	move.w	#$0040,6(a0)
	; show the pause list from the next frame on, then start the blit at line L0
	bsr	wait_safe
	move.l	plist,COP1LC(a6)
.vb:	move.l	VPOSR(a6),d0		; wait for the next frame (copper restart), line < 20
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	#20,d0
	bhs.s	.vb
.l0:	move.l	VPOSR(a6),d0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	d6,d0
	bne.s	.l0
	bsr	start_blit
	; wait until the copper has paused (beam past y1 + 1 line)
	addq.w	#1,d7
.ly:	move.l	VPOSR(a6),d0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	d7,d0
	blo.s	.ly
	move.l	plist_pause,a0		; disarm: the pause must not repeat next frame
	move.w	#$01fe,4(a0)		; MOVE to the no-op register
	tst.w	DMACONR(a6)
	move.w	DMACONR(a6),d2
	moveq	#8,d1
	bsr	rnd_below
	tst.w	d0
	bne.s	.cs
	move.l	frame_cck,d0		; next frame
	bra.s	.cw
.cs:	moveq	#40,d1
	bsr	rnd_below
	addq.w	#1,d0
	mulu	#227,d0
.cw:	bsr	wait_cck
	btst	#14,d2
	beq.s	.cnb
	addq.l	#1,p_hit
	move.w	DMACONR(a6),d0
	btst	#14,d0
	bne.s	.cnb
	st	p_leaked
.cnb:	move.w	#$8040,DMACON(a6)
.fin:	bsr	blt_wait
	move.w	DMACONR(a6),d0
	and.w	#$2000,d0
	move.w	#$8040,DMACON(a6)
	cmp.w	p_zref,d0
	bne.s	.fail
	bsr	cmp_dest
	tst.l	d0
	bne.s	.fail
	tst.b	p_leaked
	bne.s	.fail
	addq.l	#1,p_pass
	bra.s	.x
.fail:	addq.l	#1,p_fail
	tst.b	p_leaked
	beq.s	.x
	addq.l	#1,p_leak
.x:	tst.w	d4			; copper variant: back to the normal display list
	beq.s	.x2
	bsr	wait_safe
	move.l	disp_list,COP1LC(a6)
.x2:	movem.l	(sp)+,d0-d7/a0-a2
	rts

; ---------------------------------------------------------------- the test
pause_test:
	movem.l	d0-d7/a0-a1,-(sp)
	lea	msg_pau(pc),a0
	bsr	scr_status
	; random sources and start picture
	move.l	bufA,a0
	move.w	#8192/4-1,d1
.fa:	bsr	rng_next
	move.l	d0,(a0)+
	dbf	d1,.fa
	move.l	bufB,a0
	move.w	#8192/4-1,d1
.fb:	bsr	rng_next
	move.l	d0,(a0)+
	dbf	d1,.fb
	move.l	bufDinit,a0
	move.w	#8192/4-1,d1
.fd:	bsr	rng_next
	move.l	d0,(a0)+
	dbf	d1,.fd
	bsr	rpt_si
	dc.b	'PAU how    mode    trials  pass  fail   hits  leaks',10,0
	even
	moveq	#0,d4			; variant
.v:	moveq	#0,d5			; mode
.m:	clr.l	p_pass
	clr.l	p_fail
	clr.l	p_hit
	clr.l	p_leak
	move.w	#P_TRIALS-1,d3
.t:	bsr	pause_trial
	dbf	d3,.t
	bsr	rpt_si
	dc.b	'PAU ',0
	even
	lea	how_cpu(pc),a0
	tst.w	d4
	beq.s	.h
	lea	how_cop(pc),a0
.h:	bsr	rpt_s
	lea	pmode_names(pc),a0
	move.w	d5,d0
	lsl.w	#3,d0
	add.w	d0,a0
	bsr	rpt_s
	move.l	#P_TRIALS,d0
	moveq	#8,d1
	bsr	rpt_dec
	move.l	p_pass,d0
	moveq	#6,d1
	bsr	rpt_dec
	move.l	p_fail,d0
	moveq	#6,d1
	bsr	rpt_dec
	move.l	p_hit,d0
	moveq	#7,d1
	bsr	rpt_dec
	move.l	p_leak,d0
	moveq	#7,d1
	bsr	rpt_dec
	bsr	rpt_nl
	move.l	p_fail,d0
	add.l	d0,pau_fail_total
	move.l	p_pass,d0
	add.l	d0,pau_pass_total
	addq.w	#1,d5
	cmp.w	#NPM,d5
	blo	.m
	addq.w	#1,d4
	cmp.w	#2,d4
	blo	.v
	movem.l	(sp)+,d0-d7/a0-a1
	rts

; ---------------------------------------------------------------- blitter state across blits
; One-word blits that show which blitter state survives from one blit into the next:
;   a_carry    A DMA on: blit $FFFF, then blit $0000 with ASH 8 (D = A). $FF00 if the old A
;              word survives into the next blit, $0000 if the blit start clears it.
;   b_carry    the same with B DMA on (D = B).
;   bdat_shift B DMA on with last word $FFFF; then BLTCON1 = BSH 8 and BLTBDAT = $0000 written
;              once, B DMA off (D = B). $FF00 if the write is shifted with the previous blit's
;              B word (the M2 bank-bit fill of planes 4-7 depends on this).
;   bdat_twice the same with BLTBDAT written twice ($0000 expected either way).
blt_state_test:
	movem.l	d0-d4/a0-a2,-(sp)
	move.l	bufA,a0
	move.l	#$ffff0000,(a0)
	move.l	bufB,a1
	move.l	#$ffff0000,(a1)
	move.l	bufD,a2
	clr.l	(a2)
	clr.l	4(a2)
	clr.l	8(a2)
	clr.l	12(a2)
	bsr	blt_wait
	move.l	#$ffffffff,BLTAFWM(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	#0,BLTBMOD(a6)
	move.w	#0,BLTDMOD(a6)
	; a_carry
	move.w	#$09f0,d0
	moveq	#0,d1
	move.l	a0,d2
	move.l	a2,d3
	bsr	.blit1a
	move.w	#$89f0,d0
	addq.l	#2,d2
	addq.l	#2,d3
	bsr	.blit1a
	; b_carry
	move.w	#$05cc,d0
	moveq	#0,d1
	move.l	a1,d2
	lea	4(a2),a0
	move.l	a0,d3
	bsr	.blit1b
	move.w	#$8000,d1
	addq.l	#2,d2
	addq.l	#2,d3
	bsr	.blit1b
	; bdat_shift / bdat_twice
	moveq	#2-1,d4
.bd:	move.w	#$05cc,d0
	moveq	#0,d1
	move.l	a1,d2
	move.l	a2,d3
	add.l	#16,d3			; scratch word
	bsr	.blit1b
	bsr	blt_wait
	move.w	#$01cc,BLTCON0(a6)	; D = B, B DMA off
	move.w	#$8000,BLTCON1(a6)	; BSH 8, written before BLTBDAT
	move.w	#$0000,BLTBDAT(a6)
	tst.w	d4
	bne.s	.once
	move.w	#$0000,BLTBDAT(a6)	; second write
.once:	lea	8(a2),a0
	tst.w	d4
	bne.s	.o2
	addq.l	#2,a0
.o2:	move.l	a0,BLTDPT(a6)
	move.w	#(1<<6)|1,BLTSIZE(a6)
	bsr	blt_wait
	dbf	d4,.bd
	bsr	rpt_si
	dc.b	'BST a_carry ',0
	even
	moveq	#4,d1
	moveq	#0,d0
	move.w	2(a2),d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' b_carry ',0
	even
	move.w	6(a2),d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' bdat_shift ',0
	even
	move.w	8(a2),d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' bdat_twice ',0
	even
	move.w	10(a2),d0
	bsr	rpt_hex
	bsr	rpt_nl
	movem.l	(sp)+,d0-d4/a0-a2
	rts
; d0 = BLTCON0, d1 = BLTCON1, d2 = A source, d3 = D: one-word blit
.blit1a:
	bsr	blt_wait
	move.w	d0,BLTCON0(a6)
	move.w	d1,BLTCON1(a6)
	move.l	d2,BLTAPT(a6)
	move.l	d3,BLTDPT(a6)
	move.w	#(1<<6)|1,BLTSIZE(a6)
	bra	blt_wait
; the same with d2 = B source
.blit1b:
	bsr	blt_wait
	move.w	d0,BLTCON0(a6)
	move.w	d1,BLTCON1(a6)
	move.l	d2,BLTBPT(a6)
	move.l	d3,BLTDPT(a6)
	move.w	#(1<<6)|1,BLTSIZE(a6)
	bra	blt_wait

how_cpu:	dc.b	'cpu    ',0
how_cop:	dc.b	'copper ',0
msg_pau:	dc.b	'Testing: blitter pause/resume',0
		even
