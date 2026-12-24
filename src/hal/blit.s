; Mug Smashers Amiga - M2 blit engine: the blit queue bq_* (docs/m2-design.md section 5,
; interfaces in src/hal/m2api.i, component notes in docs/hal.md section 10).
;
; Two modes, chosen by bq_init:
; - BQ_CHAIN: every call appends copper blocks to a chain buffer in the copper page. Block =
;     WAIT blitter; MOVEs of the blitter registers that change, in a fixed order (BLTCON0,
;     BLTCON1, AFWM, ALWM, CMOD, BMOD, AMOD, DMOD, BDAT, ADAT, pointers C, B, A, D), so
;     BLTCON1 is always written before BLTBDAT; BLTSIZE (or BLTSIZV + BLTSIZH); MOVE COP2LCL =
;     the next block (checkpoint: a copper restart at the next vblank resumes there).
;     Every copper instruction is written as one ready-made long ("template long writes").
;   - Register tracking: the module keeps, per register, the value the chain leaves in it
;     (bq_st: template longs, 0 = unknown). A block writes a register only when its value
;     changes. The first block of a chain, and of every later segment, writes everything.
;   - Low-word pointer rule (step 1): a block writes only BLTxPTL when the register's high
;     word (the previous blit's end pointer, or the last value written) equals the new
;     start's high word and the blit does not leave its 64 KB page; otherwise the full
;     pointer. A re-run of the block after a restart then finds the same high word.
;   - Chain end (bq_end): WAIT blitter; a 1-word D-only "done" blit of the tag low word into
;     MAP_R_DONE; WAIT blitter; MOVE COP1LCL = the new display list (the self-swap at the next
;     vblank; this WAIT must be met by line 312 hpos $DC); MOVE COP2LCL = the idle block;
;     MOVE COPJMP2 (the copper then waits in the idle block, outside the chain buffers).
;     The second WAIT makes "shown-buffer bit swapped" imply "done tag written".
;     If R_WAKE_INS (m2api.i) is not 0, that copper instruction follows the COP1LCL move
;     (r_main's wake-up at the chain's end, early planning).
;   - Segments: a render that does not fit its chain buffer continues in the other one (a
;     jump block links them). If both are full, the round ends with a segment marker (a
;     D-only blit of a sequence number into BQ_SEGW) and the copper parks in the idle block;
;     the remaining calls go to an overflow queue in CPU memory. bq_poll (scheduler, at the
;     tick end or VERTB) writes the next round when the marker is there; r_main starts it.
;   - The chain buffers and display lists are all in one 64 KB page (map check), so only the
;     low words of COP1LC and COP2LC are ever written by the copper.
; - BQ_DIRECT: every call runs at once as a CPU-driven blit (waiting for the previous one and
;   setting BLTEN while it waits, because the display lists clear it every frame). Not
;   re-entrant. Same results as the chain (blittest.py checks both against one model).
;
; Counts every call's blits and words into the render record RT_CURLOG points to (RL_BLOCKS,
; RL_WORDS; RL_SEGS for the chain rounds). All entry points preserve every register except
; the outputs named in m2api.i. Scheduler entry points for r_main (T2): bq_start, bq_arm,
; bq_poll, bq_parked, bq_state.

	include	"m2api.i"

	ifd	C1_S4			; M7 C1 S5 (--define M7O_C1=5; D2, dk3): the planning runs beside the chain at once
	ifnd	C1_S5			; (r_main.s r_c1e: the wait points). Set here, in the payload's first module; pf.s and
	ifge	M7O_C1-5		; spr.s test r_c1e itself (their stub builds have no r_main.s)
C1_S5	= 1
	endc
	endc
	endc

	ifnd	BQ_QBYTES
	ifd	M7O_C1
BQ_QBYTES	= 7168			; (M7 C1, D1: the HAL room for S1-S4 / S5; 1 KB less, the game never queued: w_seg 0)
	else
BQ_QBYTES	= 8192			; overflow queue (calls of rounds that do not fit yet)
	endc
	endc
	ifnd	BQ_CHAINBYTES
BQ_CHAINBYTES	= MAP_COP_CHAIN_BYTES	; usable bytes per chain buffer (tests force segments
	endc				; with a smaller value)
BQ_RESERVE	= 512			; kept free at a buffer's end: the largest call (an object
					; with full pointers, 376 bytes) plus a segment or chain end
BQ_SEGW		= MAP_R_DONE+2		; segment marker word (copper page, COP_MISC +$82)
BQ_LIM0		= MAP_COP_CHAIN0+BQ_CHAINBYTES-BQ_RESERVE
BQ_LIM1		= MAP_COP_CHAIN1+BQ_CHAINBYTES-BQ_RESERVE

	ifgt	BQ_CHAINBYTES-MAP_COP_CHAIN_BYTES
	fail	"blit.s: BQ_CHAINBYTES larger than a chain buffer"
	endc
	ifd	BQ_LATE				; test switch (bq_end): every BQ_LATE-th swap one frame late
	ifne	BQ_LATE&(BQ_LATE-1)
	fail	"blit.s: BQ_LATE must be a power of 2"
	endc
	endc
	ifne	(MAP_COP_CHAIN0>>16)-(MAP_COP_IDLE>>16)
	fail	"blit.s: chain buffers and the idle block must share one 64 KB page"
	endc
	ifne	((MAP_COP_CHAIN1+MAP_COP_CHAIN_BYTES-1)>>16)-(MAP_COP_IDLE>>16)
	fail	"blit.s: chain buffer 1 leaves the copper page"
	endc

; register state (bq_st): the template long (register << 16 | value) each blitter register
; holds as the chain leaves it; 0 = unknown. Pointers: the high word (BLTxPTH << 16 | high).
BQS_CON0	= 0
BQS_CON1	= 4
BQS_AFWM	= 8
BQS_ALWM	= 12
BQS_CMOD	= 16
BQS_BMOD	= 20
BQS_AMOD	= 24
BQS_DMOD	= 28
BQS_HC		= 32
BQS_HB		= 36
BQS_HA		= 40
BQS_HD		= 44
BQS_SIZE	= 48

; queue op codes
BQO_COPY8	= 1
BQO_CELL	= 2
BQO_COMPOSE	= 3
BQO_FILL	= 4
BQO_OBJECT	= 5
BQO_END		= 6
BQO_RING	= 7			; PF_RING (deferred 255): the lift ring's compose
BQQ_HEAD	= 20			; op.w, size.w, then d0, d1, a0, a1 of the call (movem order),
					; + BO_SIZE for objects (a copy of the descriptor)

; ------------------------------------------------------------------------------ macros
; BQ_COUNT words,blits: add to the current render record (RT_CURLOG). Trashes d7, a5.
BQ_COUNT	macro
	move.l	MAP_R_STATS+RT_CURLOG,d7
	beq.s	.n\@
	move.l	d7,a5
	addq.w	#\2,RL_BLOCKS(a5)
	add.l	\1,RL_WORDS(a5)
.n\@:
	endm

; QSET Dn,STATE: write the template long Dn unless the register already holds it.
; a0 = output, a5 = bq_st.
QSET	macro
	cmp.l	\2(a5),\1
	beq.s	.s\@
	move.l	\1,\2(a5)
	move.l	\1,(a0)+
.s\@:
	endm

; QPTR start,end,BLTxPT,STATE,scratch: a blitter pointer by the low-word rule.
; start/end = data registers with the blit's start and end pointer (end = the value the
; register holds after the blit). Writes BLTxPTH when the high word differs from the state
; or the blit leaves its page (then the state becomes the end's high word), always BLTxPTL.
QPTR	macro
	move.l	\1,\5
	eor.l	\2,\5
	clr.w	\5
	tst.l	\5
	bne.s	.f\@			; the blit leaves its 64 KB page: full pointer
	move.l	\1,\5
	clr.w	\5
	swap	\5
	or.l	#(\3)<<16,\5		; BLTxPTH template
	cmp.l	\4(a5),\5
	beq.s	.l\@
	move.l	\5,\4(a5)
	move.l	\5,(a0)+		; MOVE BLTxPTH
.l\@:	move.w	#(\3)+2,(a0)+
	move.w	\1,(a0)+		; MOVE BLTxPTL
	bra.s	.e\@
.f\@:	move.l	\1,\5
	clr.w	\5
	swap	\5
	or.l	#(\3)<<16,\5
	move.l	\5,(a0)+		; MOVE BLTxPTH
	move.w	#(\3)+2,(a0)+
	move.w	\1,(a0)+		; MOVE BLTxPTL
	move.l	\2,\5
	clr.w	\5
	swap	\5
	or.l	#(\3)<<16,\5
	move.l	\5,\4(a5)		; the register ends in the next page
.e\@:
	endm

; QPTRF span,BLTxPT,state: QPTR for the loops of the list writers. d4 = the blit's start
; pointer (trashed), \1 = the span to its end pointer, \3 = the pointer's high-word state (a
; register or a bq_st field). Output and state as QPTR's. Trashes d0, d5.
QPTRF	macro
	move.l	d4,d5
	add.l	\1,d5
	swap	d4
	swap	d5
	move.l	#(\2)<<16,d0
	move.w	d4,d0			; BLTxPTH template
	cmp.w	d4,d5
	beq.s	.s\@
	move.l	d0,(a0)+		; the blit leaves its 64 KB page: full pointer
	move.w	d5,d0
	move.l	d0,\3			; the register ends in the next page
	bra.s	.l\@
.s\@:	cmp.l	\3,d0
	beq.s	.l\@
	move.l	d0,\3
	move.l	d0,(a0)+		; MOVE BLTxPTH
.l\@:	move.w	#(\2)+2,d4
	swap	d4
	move.l	d4,(a0)+		; MOVE BLTxPTL
	endm
; QCON1: BLTCON1 for a block that does not use B: written only while unknown (it must hold no
; line, descending or fill bits; BSH does not matter without B).
QCON1	macro
	tst.l	BQS_CON1(a5)
	bne.s	.k\@
	move.l	#BLTCON1<<16,BQS_CON1(a5)
	move.l	#BLTCON1<<16,(a0)+
.k\@:
	endm

; QSIZE rows,words,scratch: BLTSIZE (rows <= 1024, words <= 63) or BLTSIZV + BLTSIZH, then
; the checkpoint. rows/words = data registers (long / word).
QSIZE	macro
	cmp.l	#1024,\1
	bhi.s	.b\@
	cmp.w	#63,\2
	bhi.s	.b\@
	move.l	#BLTSIZE<<16,\3
	move.w	\1,\3
	lsl.w	#6,\3
	or.w	\2,\3
	move.l	\3,(a0)+
	bra.s	.c\@
.b\@:	move.w	#BLTSIZV,(a0)+
	move.w	\1,(a0)+
	move.w	#BLTSIZH,(a0)+
	move.w	\2,(a0)+
.c\@:	move.l	#(COP2LC+2)<<16,\3
	move.w	a0,\3
	addq.w	#4,\3
	move.l	\3,(a0)+		; checkpoint: COP2LCL = the next block
	endm

	cnop	0,4
; ============================================================================== bq_init
; d0.w = requested mode (BQ_DIRECT, BQ_CHAIN); out d0.w = mode in use
bq_init:
	movem.l	d1/a0,-(sp)
	lea	bq_vars,a0
	move.w	#(bq_vars_end-bq_vars)/2-1,d1
.c:	clr.w	(a0)+
	dbf	d1,.c
	and.w	#1,d0
	move.w	d0,bq_mode
	clr.l	MAP_R_DONE		; r_done and the segment marker
	clr.l	R_WAKE_INS		; no wake-up at the chain's end unless r_main asks (r_init)
	movem.l	(sp)+,d1/a0
	rts

; ============================================================================== bq_begin
; d0.w = chain buffer (0, 1): start a render's block list
bq_begin:
	tst.w	bq_mode
	beq.s	.x
	movem.l	d0-d1/a0,-(sp)
	and.w	#1,d0
	move.w	d0,bq_rbuf
	clr.w	bq_qmode
	move.l	#bq_queue,bq_qwp
	move.l	#bq_queue,bq_qrp
	move.w	#1,bq_rounds
	clr.l	bq_ready
	move.l	MAP_R_STATS+RT_CURLOG,bq_rlog
	bsr	bq_round0		; write pointer, limit, register state
	move.l	bq_wp,bq_first
	movem.l	(sp)+,d0-d1/a0
.x:	rts

; bq_round0: start a round in buffer d0.w (0/1): wp, lim, cur, used = 1, state unknown
bq_round0:
	move.w	d0,bq_cur
	move.w	#1,bq_used
	lea	MAP_COP_CHAIN0,a0
	move.l	#BQ_LIM0,d1
	tst.w	d0
	beq.s	.b0
	lea	MAP_COP_CHAIN1,a0
	move.l	#BQ_LIM1,d1
.b0:	move.l	a0,bq_wp
	move.l	d1,bq_lim
	clr.l	bq_okey
	lea	bq_st,a0
	moveq	#BQS_SIZE/4-1,d1
.s:	clr.l	(a0)+
	dbf	d1,.s
	ifd	CEIL
	clr.l	bq_tail			; c7b1 NOBLIT: no tail written in this round yet
	endc
	rts

; ============================================================================== bq_room
; Before a call's blocks are written: in a0 = write pointer, a5 = bq_st. If the buffer is
; full, link to the other buffer (first time in this round) or park the round (marker,
; idle) and switch to queue mode. Out: d0.l = 0 and Z = 1: write here (a0 = write pointer,
; maybe new); d0.l = 1 and Z = 0: queue mode (queue the call). Trashes d1 only.
bq_room:
	cmp.l	bq_lim,a0
	bls	.ok
	cmp.w	#1,bq_used
	bne.s	.park
	ifd	C1_S5
	bsr	r_c1e			; C1 S5: the other buffer is the waiting render's chain's: its end first
	dc.w	16
	endc
	move.w	bq_cur,d0		; link: MOVE COP2LCL = other buffer; MOVE COPJMP2
	eor.w	#1,d0
	move.l	#(COP2LC+2)<<16|(MAP_COP_CHAIN0&$ffff),d1
	tst.w	d0
	beq.s	.l0
	move.l	#(COP2LC+2)<<16|(MAP_COP_CHAIN1&$ffff),d1
.l0:	move.l	d1,(a0)+
	move.l	#COPJMP2<<16,(a0)+
	move.l	a0,bq_wp
	bsr	bq_round0		; (register state stays valid across the jump, but a
	move.w	#2,bq_used		; restart cannot tell: keep it simple and write all)
	move.l	bq_wp,a0
	lea	bq_st,a5
	moveq	#0,d0			; Z = 1
	rts
.park:	movem.l	d2-d6/a1,-(sp)		; (the call's arguments)
	addq.w	#1,bq_segseq		; segment marker blit, then park in the idle block
	move.w	bq_segseq,d0
	move.l	#BQ_SEGW,a1
	bsr	bq_e_done
	move.l	#COP_WAITBLT,(a0)+
	move.l	#(COP2LC+2)<<16|(MAP_COP_IDLE&$ffff),(a0)+
	move.l	#COPJMP2<<16,(a0)+
	move.l	a0,bq_wp
	move.w	#1,bq_qmode
	move.w	bq_cur,bq_pbuf		; the round parks in this buffer
	movem.l	(sp)+,d2-d6/a1
	moveq	#1,d0			; Z = 0
	rts
.ok:	moveq	#0,d0			; Z = 1
	rts

; ============================================================================== queue
; bq_qput: append a queue entry. In: d0.w = op; the call's arguments in d2 (its d0), d3
; (its d1), a4 (its a0), a1; a2 = BO (objects: copied). Space for one end entry is always
; kept, so a render's end is never lost; a call that does not fit is dropped and counted
; (RT_BQERR). Trashes d0-d1/a3.
bq_qput:
	move.l	bq_qwp,a3
	moveq	#BQQ_HEAD,d1
	cmp.w	#BQO_OBJECT,d0
	bne.s	.s
	moveq	#BQQ_HEAD+BO_SIZE,d1
.s:	add.l	a3,d1			; end of this entry
	cmp.w	#BQO_END,d0
	beq.s	.e
	add.l	#BQQ_HEAD,d1		; room left for the end entry
.e:	cmp.l	#bq_queue+BQ_QBYTES,d1
	bhi.s	.full
	move.w	d0,(a3)+
	moveq	#BQQ_HEAD,d1
	cmp.w	#BQO_OBJECT,d0
	bne.s	.z
	moveq	#BQQ_HEAD+BO_SIZE,d1
.z:	move.w	d1,(a3)+
	move.l	d2,(a3)+
	move.l	d3,(a3)+
	move.l	a4,(a3)+
	move.l	a1,(a3)+
	cmp.w	#BQO_OBJECT,d0
	bne.s	.d
	movem.l	a2,-(sp)
	moveq	#BO_SIZE/4-1,d0
.o:	move.l	(a2)+,(a3)+
	dbf	d0,.o
	movem.l	(sp)+,a2
.d:	move.l	a3,bq_qwp
	rts
.full:	addq.l	#1,MAP_R_STATS+RT_BQERR	; the render loses this call (counted)
	rts

; ============================================================================== bq_poll
; Scheduler: if a round is parked (its marker is in BQ_SEGW) and calls are queued, write the
; next round, starting in the buffer the parked round did not end in. Out: d0.l = 1 if a new
; round is ready to start (bq_ready), else 0. Call with VERTB masked or from the main thread
; while no other bq_* call runs.
bq_poll:
	movem.l	d1-d7/a0-a6,-(sp)
	moveq	#0,d0
	tst.w	bq_mode
	beq	.x
	tst.w	bq_qmode
	beq	.x
	move.w	BQ_SEGW,d1
	cmp.w	bq_segseq,d1
	bne	.x			; still running
	move.w	bq_pbuf,d0
	eor.w	#1,d0
	bsr	bq_round0
	move.l	bq_wp,bq_ready		; the next round starts here
	addq.w	#1,bq_rounds
	addq.l	#1,MAP_R_STATS+RT_SEGMENTS
	move.l	MAP_R_STATS+RT_CURLOG,-(sp)
	move.l	bq_rlog,MAP_R_STATS+RT_CURLOG	; counts go to the render's record
	clr.w	bq_qmode
	move.l	bq_qrp,a4
.op:	cmp.l	bq_qwp,a4
	bhs.s	.empty
	tst.w	bq_qmode
	bne.s	.more			; parked again: the rest waits for the next round
	move.l	a4,bq_qrp
	movem.l	4(a4),d0-d1/a0-a1	; d0, d1, a0, a1 of the call
	lea	BQQ_HEAD(a4),a2		; BO copy (objects)
	move.w	(a4),d7
	move.l	a4,-(sp)
	bsr	bq_replay		; d7 = op
	move.l	(sp)+,a4
	tst.w	bq_qmode
	bne.s	.more			; the round is full: this call stays at bq_qrp
	add.w	2(a4),a4
	bra.s	.op
.empty:	move.l	#bq_queue,bq_qwp
	move.l	#bq_queue,bq_qrp
.more:	move.l	(sp)+,MAP_R_STATS+RT_CURLOG
	ifd	CEIL
	tst.l	bq_tail			; c7b1 NOBLIT: this round from its tail if written (else from bq_wp)
	beq.s	.cm
	move.l	bq_tail,bq_ready
.cm:
	endc
	moveq	#1,d0
.x:	movem.l	(sp)+,d1-d7/a0-a6
	rts

; bq_replay: d7 = op, a0/a1/d0/d1 = the call's registers, a2 = BO copy. Writes it through
; the chain writers with queueing suppressed: if the round fills up (park), bq_qmode becomes
; 1 and the call stays at qrp (bq_qrp is not advanced), so nothing is lost or duplicated.
bq_replay:
	move.w	#1,bq_noq
	cmp.w	#BQO_COPY8,d7
	bne.s	.1
	bsr	bq_copy8
	bra.s	.x
.1:	cmp.w	#BQO_CELL,d7
	bne.s	.2
	bsr	bq_cell
	bra.s	.x
.2:	cmp.w	#BQO_COMPOSE,d7
	bne.s	.3
	bsr	bq_compose
	bra.s	.x
.3:	cmp.w	#BQO_FILL,d7
	bne.s	.4
	bsr	bq_fill
	bra.s	.x
.4:	cmp.w	#BQO_OBJECT,d7
	bne.s	.5
	move.l	a2,a0
	bsr	bq_object
	bra.s	.x
.5:
	ifd	PF_RING
	cmp.w	#BQO_RING,d7
	bne.s	.6
	bsr	bq_ring
	bra.s	.x
.6:
	endc
	bsr	bq_end
.x:	clr.w	bq_noq
	rts

; BQ_GATE op: common prologue of the chain-mode calls, after the caller's registers are
; saved and the call's arguments copied: d2 = its d0, d3 = its d1, a4 = its a0, a1, a2 = BO.
; Falls through with a0 = write pointer, a5 = bq_st when the call is to be written now;
; otherwise queues it (unless replaying the queue, where it stays queued) and branches to
; the function's .done. Trashes d0-d1, a3, a5.
BQ_GATE	macro
	tst.w	bq_qmode
	bne.s	.q\@
	move.l	bq_wp,a0
	lea	bq_st,a5
	bsr	bq_room
	beq.s	.w\@
.q\@:	tst.w	bq_noq
	bne.s	.z\@			; replay: leave it in the queue
	moveq	#\1,d0
	bsr	bq_qput
.z\@:	bra	.done
.w\@:
	endm

; ============================================================================== bq_copy8
; a0 = source, a1 = destination (plane-0 row of the first line, 384-byte lines),
; d0.w = width in words (1-24), d1.w = lines (1-256). AD copy over 8 plane rows.
bq_copy8:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.w	bq_mode
	beq	bq_d_copy8
	move.l	a0,a4			; a4 = source
	moveq	#0,d2
	move.w	d0,d2			; d2 = words
	moveq	#0,d3
	move.w	d1,d3			; d3 = lines
	BQ_GATE	BQO_COPY8
	clr.l	bq_okey			; masks and modulos change
	move.l	#COP_WAITBLT,(a0)+
	move.l	#BLTCON0<<16|$09f0,d0
	QSET	d0,BQS_CON0
	QCON1
	move.l	#BLTAFWM<<16|$ffff,d0
	QSET	d0,BQS_AFWM
	move.l	#BLTALWM<<16|$ffff,d0
	QSET	d0,BQS_ALWM
	moveq	#MAP_BM_ROW,d4
	sub.w	d2,d4
	sub.w	d2,d4			; modulo 48 - 2 w
	move.l	#BLTAMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_AMOD
	move.l	#BLTDMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_DMOD
	move.l	d3,d6
	ifd	CEIL_P6			; c9b1: the registers' end = k rows a line (state tracker)
	moveq	#6,d7			; c9b2: k = 6, 8 in OPTIONS (FL_MS = 2): ONE read drives span and rows
	cmp.b	#2,P6_FLMS
	bne.s	.c9k
	moveq	#8,d7
.c9k:	mulu.w	d7,d6
	mulu.w	#MAP_BM_ROW,d6
	else
	mulu.w	#MAP_BM_LINE,d6		; span: 384 per line
	endc
	move.l	a4,d4			; A
	move.l	d4,d5
	add.l	d6,d5
	QPTR	d4,d5,BLTAPT,BQS_HA,d0
	move.l	a1,d4			; D
	move.l	d4,d5
	add.l	d6,d5
	QPTR	d4,d5,BLTDPT,BQS_HD,d0
	move.l	d3,d6
	ifd	CEIL_P6			; c9b1: k of the 8 plane rows a line (oracle; c9b2: d7 = k)
	mulu.w	d7,d6
	else
	lsl.l	#3,d6			; rows = 8 x lines
	endc
	QSIZE	d6,d2,d0
	move.l	a0,bq_wp
	mulu.w	d2,d6
.cnt:	BQ_COUNT d6,1
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ============================================================================== bq_copy8n
; a0 = list of rectangles, a1 = its end; each l source, l destination, w width in words,
; w lines (bq_copy8's arguments). The blocks of one bq_copy8 call per rectangle, in list
; order, written by one loop (under 256 bytes, the state compares aside all in registers).
; A rectangle that finds no room goes through bq_copy8 with all after it, as do all in
; direct mode and while calls are queued.
bq_copy8n:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	a0,a2			; a2 = list
	move.l	a1,a4			; a4 = its end
	cmp.l	a4,a2
	bhs	.done
	tst.w	bq_mode
	beq	.slow
	tst.w	bq_qmode
	bne	.slow
	move.l	bq_wp,a0
	move.l	bq_lim,a3
	cmp.l	a3,a0
	bhi	.slow			; no room: bq_copy8 links or parks
	lea	bq_st,a5
	clr.l	bq_okey			; masks and modulos change
	move.l	#COP_WAITBLT,a1
	move.l	a1,(a0)+
	move.l	#BLTCON0<<16|$09f0,d0
	QSET	d0,BQS_CON0
	QCON1
	move.l	#BLTAFWM<<16|$ffff,d0
	QSET	d0,BQS_AFWM
	move.l	#BLTALWM<<16|$ffff,d0
	QSET	d0,BQS_ALWM
	moveq	#0,d1			; d1 = rectangles written
	ifd	CEIL_P6			; c9b2: d1 high word = k: 6, 8 in OPTIONS (ONE read for the call)
	move.w	#6,d1
	cmp.b	#2,P6_FLMS
	bne.s	.c9k
	moveq	#8,d1
.c9k:	swap	d1
	endc
	sub.l	a6,a6			; a6 = their blit words
	bra.s	.e
.p:	cmp.l	a3,a0
	bhi	.wr			; no room for this rectangle
	move.l	a1,(a0)+
.e:	move.l	(a2)+,d4		; A
	move.l	(a2)+,d3		; D
	moveq	#0,d2
	move.w	(a2)+,d2		; d2 = words
	moveq	#0,d6
	move.w	(a2)+,d6		; d6 = lines
	moveq	#MAP_BM_ROW,d5
	sub.w	d2,d5
	sub.w	d2,d5			; modulo 48 - 2 w
	move.l	#BLTAMOD<<16,d0
	move.w	d5,d0
	QSET	d0,BQS_AMOD
	move.l	#BLTDMOD<<16,d0
	move.w	d5,d0
	QSET	d0,BQS_DMOD
	move.l	d6,d7
	ifd	CEIL_P6			; c9b1: the registers' end = k rows a line (state tracker)
	swap	d1
	mulu.w	d1,d7
	swap	d1
	mulu.w	#MAP_BM_ROW,d7
	else
	mulu.w	#MAP_BM_LINE,d7		; span: 384 per line
	endc
	QPTRF	d7,BLTAPT,BQS_HA(a5)
	move.l	d3,d4
	QPTRF	d7,BLTDPT,BQS_HD(a5)
	ifd	CEIL_P6			; c9b1: k of the 8 plane rows a line (oracle; c9b2: d1 high = k)
	swap	d1
	mulu.w	d1,d6
	swap	d1
	else
	lsl.l	#3,d6			; rows = 8 x lines
	endc
	QSIZE	d6,d2,d0
	mulu.w	d2,d6
	add.l	d6,a6
	addq.w	#1,d1
	cmp.l	a4,a2
	blo	.p
.wr:	move.l	a0,bq_wp
	move.l	MAP_R_STATS+RT_CURLOG,d7
	beq.s	.nc
	move.l	d7,a5
	add.w	d1,RL_BLOCKS(a5)
	move.l	a6,d0
	add.l	d0,RL_WORDS(a5)
.nc:	cmp.l	a4,a2
	bhs.s	.done
.slow:	move.l	(a2)+,a0		; the rectangles left: through bq_copy8
	move.l	(a2)+,a1
	move.w	(a2)+,d0
	move.w	(a2)+,d1
	bsr	bq_copy8
	cmp.l	a4,a2
	blo.s	.slow
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts
; ============================================================================== bq_cell
; a0 = cell (16 lines x 8 plane rows x 1 word), a1 = destination word
bq_cell:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.w	bq_mode
	beq	bq_d_cell
	move.l	a0,a4
	moveq	#0,d2
	moveq	#0,d3
	BQ_GATE	BQO_CELL
	clr.l	bq_okey
	move.l	#COP_WAITBLT,(a0)+
	move.l	#BLTCON0<<16|$09f0,d0
	QSET	d0,BQS_CON0
	QCON1
	move.l	#BLTAFWM<<16|$ffff,d0
	QSET	d0,BQS_AFWM
	move.l	#BLTALWM<<16|$ffff,d0
	QSET	d0,BQS_ALWM
	move.l	#BLTAMOD<<16|0,d0
	QSET	d0,BQS_AMOD
	move.l	#BLTDMOD<<16|(MAP_BM_ROW-2),d0
	QSET	d0,BQS_DMOD
	ifd	CEIL_P6			; c9b1: d6 = rows: 96 (12 of 16 lines), 128 in OPTIONS (the pages)
	moveq	#CELL_ROWS*6/8,d6
	cmp.b	#2,P6_FLMS
	bne.s	.c9r
	move.l	#CELL_ROWS,d6
.c9r:	endc
	move.l	a4,d4
	move.l	d4,d5
	ifd	CEIL_P6			; the registers' end (state tracker): 2 x rows
	add.l	d6,d5
	add.l	d6,d5
	else
	add.l	#2*CELL_ROWS,d5
	endc
	QPTR	d4,d5,BLTAPT,BQS_HA,d0
	move.l	a1,d4
	move.l	d4,d5
	ifd	CEIL_P6			; 48 x rows
	move.l	d6,d1
	mulu.w	#MAP_BM_ROW,d1
	add.l	d1,d5
	else
	add.l	#CELL_ROWS*MAP_BM_ROW,d5
	endc
	QPTR	d4,d5,BLTDPT,BQS_HD,d0
	ifd	CEIL_P6
	move.w	#BLTSIZE,(a0)+
	move.w	d6,d1
	lsl.w	#6,d1
	addq.w	#1,d1
	move.w	d1,(a0)+
	else
	move.l	#BLTSIZE<<16|(CELL_ROWS<<6)|1,(a0)+
	endc
	move.l	#(COP2LC+2)<<16,d0
	move.w	a0,d0
	addq.w	#4,d0
	move.l	d0,(a0)+
	move.l	a0,bq_wp
	ifd	CEIL_P6
.cnt:	BQ_COUNT d6,1
	else
.cnt:	BQ_COUNT #CELL_ROWS,1
	endc
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts

	ifd	PF_RING
; ============================================================================== bq_ring
; PF_RING (deferred 255, the lift ring): a0 = the ring (B), a1 = the target cell (C = D, 384-byte lines), d0.l = the
; see-through mask (A, 128 words), d1.w = B's modulo. D = A B + ~A C over 128 rows of 1 word.
bq_ring:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.w	bq_mode
	beq	bq_d_ring
	move.l	a0,a4	; a4 = B
	move.l	d0,d2	; d2 = A
	moveq	#0,d3
	move.w	d1,d3	; d3 = B's modulo
	BQ_GATE	BQO_RING
	clr.l	bq_okey
	move.l	#COP_WAITBLT,(a0)+
	move.l	#BLTCON0<<16|$0fca,d0
	QSET	d0,BQS_CON0
	QCON1
	move.l	#BLTAFWM<<16|$ffff,d0
	QSET	d0,BQS_AFWM
	move.l	#BLTALWM<<16|$ffff,d0
	QSET	d0,BQS_ALWM
	move.l	#BLTAMOD<<16|0,d0
	QSET	d0,BQS_AMOD
	move.l	#BLTBMOD<<16,d0
	move.w	d3,d0
	QSET	d0,BQS_BMOD
	move.l	#BLTCMOD<<16|(MAP_BM_ROW-2),d0
	QSET	d0,BQS_CMOD
	move.l	#BLTDMOD<<16|(MAP_BM_ROW-2),d0
	QSET	d0,BQS_DMOD
	move.l	d2,d4	; A
	move.l	d4,d5
	add.l	#2*CELL_ROWS,d5
	QPTR	d4,d5,BLTAPT,BQS_HA,d0
	addq.w	#2,d3	; B: 128 rows of 2 + modulo
	mulu.w	#CELL_ROWS,d3
	move.l	a4,d4
	move.l	d4,d5
	add.l	d3,d5
	QPTR	d4,d5,BLTBPT,BQS_HB,d0
	move.l	a1,d4	; C
	move.l	d4,d5
	add.l	#CELL_ROWS*MAP_BM_ROW,d5
	QPTR	d4,d5,BLTCPT,BQS_HC,d0
	move.l	a1,d4	; D
	move.l	d4,d5
	add.l	#CELL_ROWS*MAP_BM_ROW,d5
	QPTR	d4,d5,BLTDPT,BQS_HD,d0
	move.l	#BLTSIZE<<16|(CELL_ROWS<<6)|1,(a0)+
	move.l	#(COP2LC+2)<<16,d0
	move.w	a0,d0
	addq.w	#4,d0
	move.l	d0,(a0)+
	move.l	a0,bq_wp
.cnt:	BQ_COUNT #CELL_ROWS,1
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts
	endc
; ============================================================================== bq_compose
; a0 = tile entry (16 lines x 5 rows), a1 = slot destination, d0.w = slot width in words
bq_compose:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.w	bq_mode
	beq	bq_d_compose
	move.l	a0,a4
	moveq	#0,d2
	move.w	d0,d2			; slot width
	BQ_GATE	BQO_COMPOSE
	clr.l	bq_okey
	move.l	#COP_WAITBLT,(a0)+
	move.l	#BLTCON0<<16|$09f0,d0
	QSET	d0,BQS_CON0
	QCON1
	move.l	#BLTAFWM<<16|$ffff,d0
	QSET	d0,BQS_AFWM
	move.l	#BLTALWM<<16|$ffff,d0
	QSET	d0,BQS_ALWM
	move.l	#BLTAMOD<<16|0,d0
	QSET	d0,BQS_AMOD
	move.l	d2,d4
	add.w	d4,d4
	subq.w	#2,d4			; destination modulo 2 x width - 2
	move.l	#BLTDMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_DMOD
	move.l	a4,d4
	move.l	d4,d5
	add.l	#2*TE_ROWS,d5
	QPTR	d4,d5,BLTAPT,BQS_HA,d0
	move.l	d2,d6
	mulu.w	#2*TE_ROWS,d6		; D span: 80 rows x 2 x width
	move.l	a1,d4
	move.l	d4,d5
	add.l	d6,d5
	QPTR	d4,d5,BLTDPT,BQS_HD,d0
	move.l	#BLTSIZE<<16|(TE_ROWS<<6)|1,(a0)+
	move.l	#(COP2LC+2)<<16,d0
	move.w	a0,d0
	addq.w	#4,d0
	move.l	d0,(a0)+
	move.l	a0,bq_wp
.cnt:	BQ_COUNT #TE_ROWS,1
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ============================================================================== bq_composen
; a0 = list of d1.w pieces, each l tile entry, l slot destination (bq_compose's a0 and a1);
; d0.w = slot width in words. The blocks of one bq_compose call per piece, in list order,
; written by one loop (112 bytes, everything in registers). A piece that finds no room goes
; through bq_compose with all after it, as do all in direct mode and while calls are queued.
bq_composen:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	a0,a2			; a2 = list
	moveq	#0,d2
	move.w	d0,d2			; d2 = slot width
	subq.w	#1,d1
	bmi	.done
	tst.w	bq_mode
	beq	.slow
	tst.w	bq_qmode
	bne	.slow
	move.l	bq_wp,a0
	move.l	bq_lim,a3
	cmp.l	a3,a0
	bhi	.slow			; no room: bq_compose links or parks
	lea	bq_st,a5
	clr.l	bq_okey			; masks and modulos change
	move.l	#COP_WAITBLT,d3
	move.l	d3,(a0)+
	move.l	#BLTCON0<<16|$09f0,d0
	QSET	d0,BQS_CON0
	QCON1
	move.l	#BLTAFWM<<16|$ffff,d0
	QSET	d0,BQS_AFWM
	move.l	#BLTALWM<<16|$ffff,d0
	QSET	d0,BQS_ALWM
	move.l	#BLTAMOD<<16|0,d0
	QSET	d0,BQS_AMOD
	move.l	d2,d4
	add.w	d4,d4
	subq.w	#2,d4			; destination modulo 2 x width - 2
	move.l	#BLTDMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_DMOD
	mulu.w	#2*TE_ROWS,d2		; d2 = D span: 80 rows x 2 x width
	move.l	BQS_HA(a5),d6		; the pointer states live in d6, d7
	move.l	BQS_HD(a5),d7
	move.l	#BLTSIZE<<16|(TE_ROWS<<6)|1,a1
	move.l	#(COP2LC+2)<<16,a4
	move.w	#2*TE_ROWS,a6		; A span
	move.w	d1,d0
	swap	d1
	move.w	d0,d1			; d1 = pieces - 1 << 16 | pieces left - 1
	bra.s	.e
.p:	cmp.l	a3,a0
	bhi.s	.wr			; no room for this piece
	move.l	d3,(a0)+
.e:	move.l	(a2)+,d4
	QPTRF	a6,BLTAPT,d6
	move.l	(a2)+,d4
	QPTRF	d2,BLTDPT,d7
	move.l	a1,(a0)+		; BLTSIZE
	move.l	a4,d0
	move.w	a0,d0
	addq.w	#4,d0
	move.l	d0,(a0)+		; checkpoint: COP2LCL = the next block
	dbf	d1,.p
.wr:	move.l	d6,BQS_HA(a5)
	move.l	d7,BQS_HD(a5)
	move.l	a0,bq_wp
	move.l	d1,d0
	swap	d0
	sub.w	d1,d0			; pieces written
	move.l	MAP_R_STATS+RT_CURLOG,d7
	beq.s	.nc
	move.l	d7,a5
	add.w	d0,RL_BLOCKS(a5)
	mulu.w	#TE_ROWS,d0
	add.l	d0,RL_WORDS(a5)
.nc:	tst.w	d1
	bmi.s	.done
	move.w	2(sp),d2		; the pieces left: through bq_compose
.slow:	move.l	(a2)+,a0
	move.l	(a2)+,a1
	move.w	d2,d0
	bsr	bq_compose
	dbf	d1,.slow
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts
; ============================================================================== bq_fill
; a1 = destination, d0.w = value, d1.w = words (1-1024, contiguous). D-only.
bq_fill:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.w	bq_mode
	beq	bq_d_fill
	moveq	#0,d2
	move.w	d0,d2			; value
	moveq	#0,d3
	move.w	d1,d3			; words
	move.l	a0,a4
	BQ_GATE	BQO_FILL
	move.w	d2,d0
	bsr	bq_e_fill
	move.l	a0,bq_wp
.cnt:	BQ_COUNT d3,1
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; bq_e_fill: one D-only block, D = BLTADAT. In: a0 = output, a5 = bq_st, a1 = destination,
; d0.w = value, d3.l = words (1-2047). Out: a0 advanced. Trashes d0/d4-d6.
bq_e_fill:
	clr.l	bq_okey
	move.l	#COP_WAITBLT,(a0)+
	move.w	d0,d6
	move.l	#BLTCON0<<16|$01f0,d0	; D only, D = A (from BLTADAT), no shift
	QSET	d0,BQS_CON0
	QCON1
	move.l	#BLTAFWM<<16|$ffff,d0
	QSET	d0,BQS_AFWM
	move.l	#BLTALWM<<16|$ffff,d0
	QSET	d0,BQS_ALWM
	move.l	#BLTDMOD<<16|0,d0
	QSET	d0,BQS_DMOD
	move.w	#BLTADAT,(a0)+
	move.w	d6,(a0)+
	move.l	a1,d4
	move.l	d3,d5
	add.l	d5,d5
	add.l	d4,d5
	QPTR	d4,d5,BLTDPT,BQS_HD,d0
	moveq	#1,d6
	QSIZE	d6,d3,d0
	rts

; bq_e_done: a 1-word D-only blit of d0.w to a1 (done tag, segment marker). a0 = output,
; a5 = bq_st. Trashes d0/d3-d6.
bq_e_done:
	ifd	CEIL
	cmp.b	#4,MS_BLK+MS_ECEIL	; c7b1 O6 NOBLIT: this tail is where the round starts (bq_submit,
	bne.s	.cn			; bq_poll); state unknown: the fill writes every register (a skipped
	move.l	a0,bq_tail		; block's AFWM / BLTCON1 cannot garble the tag)
	moveq	#BQS_SIZE-4,d3
.cc:	clr.l	0(a5,d3.w)
	subq.w	#4,d3
	bpl.s	.cc
.cn:
	endc
	moveq	#1,d3
	bra	bq_e_fill

; ============================================================================== bq_object
; a0 = object descriptor (BO_*): the 8 per-plane blits of m2-design 4.3.
; planes 0-3: ABCD, BLTCON0 = shift | $0FCA (D = A ? B : C), BLTCON1 = shift (BSH);
; planes 4-7: ACD, BLTCON0 = shift | $0BCA, BLTCON1 = 0 before BLTBDAT = the bank bit.
; A = mask row (slot + 8 S), B = slot + 2 S k, C = CSRC + 48 k, D = DST + 48 k; W + 1 words
; wide, H lines; source modulo 10 S - 2 (W + 1), screen modulo 384 - 2 (W + 1).
	ifd	CEIL_P6
P6K	macro				; c9b2: ONE P6_FLMS read for the call: bq_p6k = k (6, 8 in OPTIONS),
	moveq	#6,d7			; bq_p6e = 48 (k - 1) (plane k-1's offset); trashes d7
	cmp.b	#2,P6_FLMS
	bne.s	.k\@
	moveq	#8,d7
.k\@:	move.w	d7,bq_p6k
	subq.w	#1,d7
	mulu.w	#MAP_BM_ROW,d7
	move.l	d7,bq_p6e
	endm
	endc
bq_object:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.w	bq_mode
	beq	bq_d_object
	move.l	a0,a2			; a2 = BO
	move.l	a0,a4
	BQ_GATE	BQO_OBJECT
	ifd	CEIL_P6
	P6K
	endc
	bsr	bq_e_object
	move.l	a0,bq_wp
	move.l	d3,d0			; words: 8 x H x (W + 1)
	ifd	CEIL_P6			; c9b1: k blits per object (c9b2: bq_p6k)
.cnt:	move.l	MAP_R_STATS+RT_CURLOG,d7
	beq.s	.cn
	move.l	d7,a5
	move.w	bq_p6k,d7
	add.w	d7,RL_BLOCKS(a5)
	add.l	d0,RL_WORDS(a5)
.cn:
	else
.cnt:	BQ_COUNT d0,8
	endc
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ============================================================================== bq_objects
; a0 = list of d0.w object descriptors (BO_*, BO_SIZE apart). The blocks of one bq_object
; call per descriptor, in list order: one register save, gate and count for the list. An
; object that finds no room goes through bq_object with all after it, as do all in direct
; mode and while calls are queued.
bq_objects:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	a0,a2			; a2 = BO
	subq.w	#1,d0
	bmi	.done
	subq.l	#8,sp			; (sp) l blit words, 4 w objects left - 1, 6 w objects written
	clr.l	(sp)
	move.w	d0,4(sp)
	clr.w	6(sp)
	tst.w	bq_mode
	beq.s	.slow
	tst.w	bq_qmode
	bne.s	.slow
	move.l	bq_wp,a0
	lea	bq_st,a5
	ifd	CEIL_P6
	P6K
	endc
.o:	cmp.l	bq_lim,a0
	bhi.s	.wr			; no room for this object
	bsr	bq_e_object
	add.l	d3,(sp)
	addq.w	#1,6(sp)
	lea	BO_SIZE(a2),a2
	subq.w	#1,4(sp)
	bpl.s	.o
.wr:	move.l	a0,bq_wp
	move.l	MAP_R_STATS+RT_CURLOG,d7
	beq.s	.nc
	move.l	d7,a5
	move.w	6(sp),d0
	ifd	CEIL_P6			; c9b1: k blits per object (c9b2: bq_p6k)
	mulu.w	bq_p6k,d0
	else
	lsl.w	#3,d0			; 8 blits per object
	endc
	add.w	d0,RL_BLOCKS(a5)
	move.l	(sp),d0
	add.l	d0,RL_WORDS(a5)
.nc:	tst.w	4(sp)
	bmi.s	.dn
.slow:	move.l	a2,a0			; the objects left: through bq_object
	bsr	bq_object
	lea	BO_SIZE(a2),a2
	subq.w	#1,4(sp)
	bpl.s	.slow
.dn:	addq.l	#8,sp
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts
; bq_e_object: In a0 = output, a5 = bq_st, a2 = BO. Out a0 advanced, d3.l = blit words.
; Trashes d0-d7/a1/a3/a4/a6. Fast path (no pointer leaves its page): registers only, blocks
; of planes 1-7 written with movem.l (tw2_obj's scheme); the mask and modulo checks are
; skipped when W and the stride equal the last object's and no other block changed those
; registers since (bq_okey, cleared by every other writer and by a new round).
PHI	macro				; \1 = pointer register -> its low-word template
	move.l	\1,d0
	clr.w	d0
	swap	d0
	or.l	#(\2)<<16,d0		; BLTxPTH template
	cmp.l	\3(a5),d0
	beq.s	.l\@
	move.l	d0,\3(a5)
	move.l	d0,(a0)+		; a high word the register does not hold yet
.l\@:	swap	\1
	move.w	#(\2)+2,\1
	swap	\1
	move.l	\1,(a0)+		; BLTxPTL
	endm

	ifd	M7O_BQE
; M7 C8 (M7OPT, sub-switch M7O_BQE): the blocks of the writer under the else, byte for byte, from fewer
; instructions: the descriptor in two movem, each plane's checkpoint template in a4 inside its movem.l, C
; and D's page test as a compare against -(384 H + 336), and `.full` with a high and a low template a
; pointer (long writes, one movem.l a plane). Equal for S < 32768; d3 for W + 1 < 64 (BLTSIZE's limit).
	ifne	BO_SLOT|(BO_DST-4)|(BO_CSRC-8)|(BO_H-BO_W-2)|(BO_SHIFT-BO_W-4)|(BO_BANK-BO_W-6)|(BO_STRIDE-BO_W-8)
	fail	"blit.s: bq_e_object's movem need the BO_* order"
	endc
PHL	macro				; \1 = pointer, \2 = BLTxPT, \3 = its state: [the high word,] the low word
	swap	\1
	move.l	#(\2)<<16,d0
	move.w	\1,d0			; BLTxPTH template
	cmp.l	\3(a5),d0
	beq.s	.l\@
	move.l	d0,\3(a5)
	move.l	d0,(a0)+		; a high word the register does not hold yet
.l\@:	move.w	#(\2)+2,\1
	swap	\1
	move.l	\1,(a0)+		; BLTxPTL
	endm
PT2	macro				; \1 = pointer -> its low template, \2 = its high template, \3 = BLTxPT
	move.l	#(\3)<<16,\2
	swap	\1
	move.w	\1,\2
	move.w	#(\3)+2,\1
	swap	\1
	endm
PINC	macro				; low template \1 + the word \3; a carry goes into the high template \2
	add.w	\3,\1
	bcc.s	.c\@
	addq.w	#1,\2
.c\@:
	endm
bq_e_object:
	movem.w	BO_W(a2),d1/d3/d6/d7/a1	; d1 = W, d3 = H, d6 = shift, d7 = bank bits, a1 = stride (0: W)
	move.l	a1,d2
	bne.s	.st
	move.l	d1,d2			; d2 = S
.st:	move.l	#BLTSIZE<<16,d0
	move.w	d3,d0
	lsl.w	#6,d0
	add.w	d1,d0
	addq.w	#1,d0			; H << 6 | (W + 1)
	move.l	d0,a3			; a3 = MOVE BLTSIZE
	and.w	#15,d6
	ror.w	#4,d6			; d6 = shift << 12
	move.l	#COP_WAITBLT,(a0)+
	move.l	#BLTCON0<<16|$0fca,d0
	or.w	d6,d0
	QSET	d0,BQS_CON0
	bclr	#10,d0			; $0fca -> $0bca
	move.l	d0,a6			; a6 = MOVE BLTCON0 of planes 4-7 (ACD)
	move.l	#BLTCON1<<16,d0
	move.w	d6,d0
	QSET	d0,BQS_CON1
	; masks and modulos (as the old path)
	move.l	d2,d0
	swap	d0
	move.w	d1,d0			; geometry key: S << 16 | W
	btst	#0,BO_FLAGS+1(a2)
	bne.s	.gm
	cmp.l	bq_okey-bq_st(a5),d0
	beq	.gs			; unchanged since the last object
	move.l	d0,bq_okey-bq_st(a5)
	move.l	#BLTAFWM<<16|$ffff,d0
	move.l	#BLTALWM<<16|$0000,d6
	bra.s	.gq
.gm:	clr.l	bq_okey-bq_st(a5)	; own masks (clipping)
	move.l	#BLTAFWM<<16,d0
	move.w	BO_FWM(a2),d0
	move.l	#BLTALWM<<16,d6
	move.w	BO_LWM(a2),d6
.gq:	QSET	d0,BQS_AFWM
	QSET	d6,BQS_ALWM
	move.w	d2,d4
	add.w	d4,d4
	move.w	d4,d5
	lsl.w	#2,d5
	add.w	d5,d4			; 10 S
	sub.w	d1,d4
	sub.w	d1,d4
	subq.w	#2,d4			; d4 = source modulo 10 S - 2 (W + 1)
	move.w	#MAP_BM_LINE-2,d5
	sub.w	d1,d5
	sub.w	d1,d5			; d5 = screen modulo 384 - 2 (W + 1)
	move.l	#BLTCMOD<<16,d0
	move.w	d5,d0
	QSET	d0,BQS_CMOD
	move.l	#BLTBMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_BMOD
	move.l	#BLTAMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_AMOD
	move.l	#BLTDMOD<<16,d0
	move.w	d5,d0
	QSET	d0,BQS_DMOD
.gs:	; page test: slot [SLOT, SLOT + 8 S + 10 S H], C and D [X, X + 336 + 384 H]
	movem.l	(a2),d4/d6/a4		; d4 = B of plane 0 (the slot), d6 = D, a4 = C
	move.l	d2,d5
	lsl.l	#3,d5
	add.l	d4,d5			; d5 = A (mask row)
	move.l	d2,d0
	mulu.w	#10,d0
	mulu.w	d3,d0			; 10 S H: A and B advance per blit
	add.l	d5,d0			; end of A
	eor.l	d4,d0
	swap	d0
	tst.w	d0
	bne	.full
	cmp.w	#(65535-7*MAP_BM_ROW)/MAP_BM_LINE,d3
	bhi	.full			; 384 H + 336 > 65535: C and D leave their page wherever they start
	move.w	d3,d0
	mulu.w	#MAP_BM_LINE,d0
	add.w	#7*MAP_BM_ROW,d0	; plane 7's end - plane 0's start (C, D)
	neg.w	d0			; a low word from this one up leaves the page
	move.l	a4,d1
	cmp.w	d0,d1
	bhs	.full
	cmp.w	d0,d6
	bhs	.full
	move.l	d1,d3			; d3 = C
	; plane 0: C, B, A, D (a high word where the register holds another), BLTSIZE, checkpoint
	PHL	d3,BLTCPT,BQS_HC
	PHL	d4,BLTBPT,BQS_HB
	PHL	d5,BLTAPT,BQS_HA
	PHL	d6,BLTDPT,BQS_HD
	move.l	#(COP2LC+2)<<16,d0
	move.w	a0,d0
	addq.w	#8,d0
	move.l	d0,a4			; a4 = the checkpoint: MOVE COP2LC+2 = the next block's low word
	move.l	a3,(a0)+
	move.l	a4,(a0)+
	; planes 1-3: WAIT, C, B, A, D, BLTSIZE, checkpoint (one movem.l)
	add.w	d2,d2
	move.w	d2,a1			; a1 = 2 S
	moveq	#1,d2
	swap	d2			; d2 = WAIT blitter
	moveq	#MAP_BM_ROW,d0
	moveq	#3-1,d1
.p13:	add.w	d0,d3
	add.w	a1,d4
	add.w	d0,d6
	lea	28(a4),a4
	movem.l	d2-d6/a3/a4,(a0)
	lea	28(a0),a0
	dbf	d1,.p13
	; plane 4: WAIT, BLTCON0 (ACD), [BLTCON1 = 0], BDAT, C, A, D, BLTSIZE, checkpoint
	move.l	d2,(a0)+
	move.l	a6,BQS_CON0(a5)
	move.l	a6,(a0)+
	lea	32(a4),a4
	move.l	#BLTCON1<<16,d1
	cmp.l	BQS_CON1(a5),d1
	beq.s	.c1z
	move.l	d1,BQS_CON1(a5)
	move.l	d1,(a0)+		; BSH 0 before BLTBDAT is written
	addq.l	#4,a4
.c1z:	move.l	d3,d4			; d4 = C (B is not used from here on)
	move.l	#BLTBDAT<<16,d3
	add.w	d0,d4
	add.w	d0,d6
	lsr.w	#1,d7
	subx.w	d3,d3			; bank bit -> $FFFF or $0000
	movem.l	d3-d6/a3/a4,(a0)
	lea	24(a0),a0
	moveq	#3-1,d1
.p57:	add.w	d0,d4			; planes 5-7: WAIT, BDAT, C, A, D, BLTSIZE, checkpoint
	add.w	d0,d6
	lsr.w	#1,d7
	subx.w	d3,d3
	lea	28(a4),a4
	movem.l	d2-d6/a3/a4,(a0)
	lea	28(a0),a0
	dbf	d1,.p57
	move.w	a3,d3			; blit words: 8 x H x (W + 1), from BLTSIZE (H <= 169 here)
	moveq	#63,d0
	and.w	d3,d0
	lsr.w	#6,d3
	mulu.w	d0,d3
	lsl.l	#3,d3
	rts

	; every pointer in full (a pointer leaves its page): 8 blocks, a high and a low MOVE a pointer.
	; d2 = S, d3 = H, d4 = B, d5 = A, d6 = D, a4 = C, d7 = bank bits, a3 = BLTSIZE, a6 = BLTCON0 (ACD)
.full:	move.w	d7,bq_ob_s-bq_st(a5)	; the bank bits (shifted out of there plane by plane)
	move.l	a6,BQS_CON0(a5)		; the state after plane 4
	move.l	d2,d0
	mulu.w	#10,d0
	mulu.w	d3,d0			; d0 = 10 S H
	mulu.w	#MAP_BM_LINE,d3
	add.l	#7*MAP_BM_ROW,d3	; d3 = 384 H + 336 (C, D: plane 0's start to plane 7's end)
	; the registers' high words after the last blits: those of the end pointers
	move.l	d5,d1
	add.l	d0,d1			; A end
	clr.w	d1
	swap	d1
	or.l	#BLTAPT<<16,d1
	move.l	d1,BQS_HA(a5)
	add.l	d2,d2
	move.w	d2,a1			; a1 = 2 S
	move.l	d2,d1
	add.l	d1,d1
	add.l	d2,d1			; 6 S
	add.l	d4,d1
	add.l	d0,d1			; B end of plane 3
	clr.w	d1
	swap	d1
	or.l	#BLTBPT<<16,d1
	move.l	d1,BQS_HB(a5)
	move.l	a4,d1
	add.l	d3,d1			; C end of plane 7
	clr.w	d1
	swap	d1
	or.l	#BLTCPT<<16,d1
	move.l	d1,BQS_HC(a5)
	add.l	d6,d3			; D end of plane 7
	clr.w	d3
	swap	d3
	or.l	#BLTDPT<<16,d3
	move.l	d3,BQS_HD(a5)
	; templates: d0 / d1 = C (high, low), d2 / d3 = B, d4 / d5 = A, d6 / d7 = D, a4 = checkpoint
	move.l	d6,d7
	PT2	d7,d6,BLTDPT
	move.l	d4,d3
	PT2	d3,d2,BLTBPT
	PT2	d5,d4,BLTAPT
	move.l	a4,d1
	move.l	#(COP2LC+2)<<16,d0
	move.w	a0,d0
	add.w	#40,d0
	move.l	d0,a4
	PT2	d1,d0,BLTCPT
	movem.l	d0-d7/a3/a4,(a0)	; plane 0: C, B, A, D, BLTSIZE, checkpoint
	lea	40(a0),a0
	lea	3*44(a0),a6
.fl:	move.l	#COP_WAITBLT,(a0)+	; planes 1-3: WAIT and the same
	PINC	d1,d0,#MAP_BM_ROW
	PINC	d3,d2,a1
	PINC	d7,d6,#MAP_BM_ROW
	lea	44(a4),a4
	movem.l	d0-d7/a3/a4,(a0)
	lea	40(a0),a0
	cmp.l	a6,a0
	bne.s	.fl
	move.l	d0,d2
	move.l	d1,d3			; d2 / d3 = C (B is not used from here on)
	move.l	#COP_WAITBLT,d0
	move.l	#BLTBDAT<<16,d1
	move.l	d0,(a0)+		; plane 4: WAIT, BLTCON0 (ACD), [BLTCON1 = 0]
	move.l	BQS_CON0(a5),(a0)+
	lea	44(a4),a4
	move.l	#BLTCON1<<16,a1
	cmp.l	BQS_CON1(a5),a1
	beq.s	.f4
	move.l	a1,BQS_CON1(a5)
	move.l	a1,(a0)+		; BSH 0 before BLTBDAT is written
	addq.l	#4,a4
.f4:	PINC	d3,d2,#MAP_BM_ROW
	PINC	d7,d6,#MAP_BM_ROW
	lsr.w	bq_ob_s-bq_st(a5)
	subx.w	d1,d1			; bank bit -> $FFFF or $0000
	movem.l	d1-d7/a3/a4,(a0)	; BDAT, C, A, D, BLTSIZE, checkpoint
	lea	36(a0),a0
	lea	3*40(a0),a6
.fm:	PINC	d3,d2,#MAP_BM_ROW	; planes 5-7: WAIT, BDAT, C, A, D, BLTSIZE, checkpoint
	PINC	d7,d6,#MAP_BM_ROW
	lsr.w	bq_ob_s-bq_st(a5)
	subx.w	d1,d1
	lea	40(a4),a4
	movem.l	d0-d7/a3/a4,(a0)
	lea	40(a0),a0
	cmp.l	a6,a0
	bne.s	.fm
	moveq	#0,d3			; blit words: 8 x H x (W + 1)
	move.w	BO_H(a2),d3
	moveq	#0,d0
	move.w	BO_W(a2),d0
	addq.w	#1,d0
	mulu.w	d0,d3
	lsl.l	#3,d3
	rts
	else
bq_e_object:
	moveq	#0,d1
	move.w	BO_W(a2),d1		; d1 = W
	moveq	#0,d2
	move.w	BO_STRIDE(a2),d2
	bne.s	.st
	move.w	d1,d2			; d2 = S
.st:	move.w	BO_H(a2),d0
	lsl.w	#6,d0
	add.w	d1,d0
	addq.w	#1,d0			; H << 6 | (W + 1)
	and.l	#$ffff,d0
	or.l	#BLTSIZE<<16,d0
	move.l	d0,a3			; a3 = MOVE BLTSIZE
	move.w	BO_SHIFT(a2),d7
	and.w	#15,d7
	ror.w	#4,d7			; d7 = shift << 12
	move.l	#COP_WAITBLT,(a0)+
	move.l	#BLTCON0<<16|$0fca,d0
	or.w	d7,d0
	QSET	d0,BQS_CON0
	move.l	#BLTCON1<<16,d0
	move.w	d7,d0
	QSET	d0,BQS_CON1
	move.l	#BLTCON0<<16|$0bca,d0
	or.w	d7,d0
	move.l	d0,a6			; a6 = MOVE BLTCON0 of planes 4-7 (ACD)
	; masks and modulos
	move.l	d2,d0
	swap	d0
	move.w	d1,d0			; geometry key: S << 16 | W
	btst	#0,BO_FLAGS+1(a2)
	bne.s	.gm
	cmp.l	bq_okey,d0
	beq	.gs			; unchanged since the last object
	move.l	d0,bq_okey
	move.l	#BLTAFWM<<16|$ffff,d0
	move.l	#BLTALWM<<16|$0000,d6
	bra.s	.gq
.gm:	clr.l	bq_okey			; own masks (clipping)
	move.l	#BLTAFWM<<16,d0
	move.w	BO_FWM(a2),d0
	move.l	#BLTALWM<<16,d6
	move.w	BO_LWM(a2),d6
.gq:	QSET	d0,BQS_AFWM
	QSET	d6,BQS_ALWM
	move.w	d2,d4
	add.w	d4,d4
	move.w	d4,d5
	lsl.w	#2,d5
	add.w	d5,d4			; 10 S
	sub.w	d1,d4
	sub.w	d1,d4
	subq.w	#2,d4			; d4 = source modulo 10 S - 2 (W + 1)
	move.w	#MAP_BM_LINE-2,d5
	sub.w	d1,d5
	sub.w	d1,d5			; d5 = screen modulo 384 - 2 (W + 1)
	move.l	#BLTCMOD<<16,d0
	move.w	d5,d0
	QSET	d0,BQS_CMOD
	move.l	#BLTBMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_BMOD
	move.l	#BLTAMOD<<16,d0
	move.w	d4,d0
	QSET	d0,BQS_AMOD
	move.l	#BLTDMOD<<16,d0
	move.w	d5,d0
	QSET	d0,BQS_DMOD
.gs:	; page test: slot [SLOT, SLOT + 8 S + 10 S H], C and D [X, X + 336 + 384 H]
	move.l	BO_SLOT(a2),d4		; d4 = B of plane 0
	move.l	d2,d5
	lsl.l	#3,d5
	add.l	d4,d5			; d5 = A (mask row)
	moveq	#0,d0
	move.w	BO_H(a2),d0
	move.l	d2,d6
	mulu.w	#10,d6
	mulu.w	d0,d6			; 10 S H: A and B advance per blit
	add.l	d5,d6			; end of A
	eor.l	d4,d6
	clr.w	d6
	tst.l	d6
	bne	.full
	mulu.w	#MAP_BM_LINE,d0
	add.l	#7*MAP_BM_ROW,d0	; plane 7's end - plane 0's start (C, D)
	move.l	BO_CSRC(a2),d3		; d3 = C
	move.l	d3,d6
	add.l	d0,d6
	eor.l	d3,d6
	clr.w	d6
	tst.l	d6
	bne	.full
	move.l	BO_DST(a2),d6		; d6 = D
	move.l	d6,d1
	add.l	d0,d1
	eor.l	d6,d1
	clr.w	d1
	tst.l	d1
	bne	.full
	; plane 0: C, B, A, D (a high word where the register holds another), BLTSIZE, checkpoint
	PHI	d3,BLTCPT,BQS_HC
	PHI	d4,BLTBPT,BQS_HB
	PHI	d5,BLTAPT,BQS_HA
	PHI	d6,BLTDPT,BQS_HD
	move.l	a3,(a0)+
	move.l	#(COP2LC+2)<<16,a4	; checkpoint template
	move.l	a4,d0
	move.w	a0,d0
	addq.w	#4,d0
	move.l	d0,(a0)+
	; planes 1-3: WAIT, C, B, A, D, BLTSIZE (one movem.l), checkpoint
	move.w	d2,d7
	add.w	d7,d7			; d7 = 2 S
	moveq	#1,d2
	swap	d2			; d2 = WAIT blitter
	moveq	#3-1,d1
.p13:	add.w	#MAP_BM_ROW,d3
	add.w	d7,d4
	add.w	#MAP_BM_ROW,d6
	movem.l	d2-d6/a3,(a0)
	lea	24(a0),a0
	move.l	a4,d0
	move.w	a0,d0
	addq.w	#4,d0
	move.l	d0,(a0)+
	dbf	d1,.p13
	; plane 4: WAIT, BLTCON0 (ACD), [BLTCON1 = 0], then as planes 5-7
	move.l	d2,(a0)+
	move.l	a6,d0
	move.l	d0,BQS_CON0(a5)
	move.l	d0,(a0)+
	move.l	#BLTCON1<<16,d0
	cmp.l	BQS_CON1(a5),d0
	beq.s	.c1z
	move.l	d0,BQS_CON1(a5)
	move.l	d0,(a0)+		; BSH 0 before BLTBDAT is written
.c1z:	move.l	d3,d4			; d4 = C (B is not used from here on)
	move.w	BO_BANK(a2),d7
	ifd	CEIL_P6			; c9b1: bank planes 4 to k-1 (c9b2: bq_p6k)
	move.w	bq_p6k,d1
	subq.w	#5,d1
	else
	moveq	#4-1,d1
	endc
	bra.s	.pb
.p57:	add.w	#MAP_BM_ROW,d4		; planes 5-7: WAIT, BDAT, C, A, D, BLTSIZE
	add.w	#MAP_BM_ROW,d6
	move.l	#BLTBDAT<<16,d3
	lsr.w	#1,d7
	subx.w	d3,d3			; bank bit -> $FFFF or $0000
	movem.l	d2-d6/a3,(a0)
	lea	24(a0),a0
	bra.s	.ck
.pb:	add.w	#MAP_BM_ROW,d4		; plane 4: BDAT, C, A, D, BLTSIZE
	add.w	#MAP_BM_ROW,d6
	move.l	#BLTBDAT<<16,d3
	lsr.w	#1,d7
	subx.w	d3,d3
	movem.l	d3-d6/a3,(a0)
	lea	20(a0),a0
.ck:	move.l	a4,d0
	move.w	a0,d0
	addq.w	#4,d0
	move.l	d0,(a0)+		; checkpoint
	dbf	d1,.p57
	bra	.words

	; every pointer in full (a pointer leaves its page): 8 blocks, high and low words
.full:	moveq	#0,d1
	move.w	BO_W(a2),d1
	addq.w	#1,d1
	move.l	d1,bq_ob_n		; W + 1
	moveq	#0,d3
	move.w	BO_H(a2),d3
	move.l	d3,bq_ob_h
	moveq	#0,d2
	move.w	BO_STRIDE(a2),d2
	bne.s	.fs
	move.w	BO_W(a2),d2
.fs:	move.w	d2,bq_ob_s
	move.l	d2,d6
	mulu.w	#10,d6
	mulu.w	d3,d6
	move.l	d6,bq_ob_sspan		; 10 S H
	move.l	d2,d7
	lsl.l	#3,d7
	add.l	BO_SLOT(a2),d7
	move.l	d7,bq_ob_a		; A
	move.l	a6,d7
	and.w	#$f000,d7
	move.w	d7,bq_ob_sh		; shift << 12
	move.l	d3,d6
	mulu.w	#MAP_BM_LINE,d6
	move.l	d6,bq_ob_cspan
	move.l	BO_SLOT(a2),d0		; B
	move.l	BO_CSRC(a2),d1		; C
	move.l	BO_DST(a2),d4		; D
	move.l	bq_ob_a,d7		; A
	move.w	BO_BANK(a2),d6
	moveq	#0,d3			; plane
.fk:	tst.w	d3
	beq.s	.fp
	move.l	#COP_WAITBLT,(a0)+
	cmp.w	#4,d3
	bne.s	.fp
	move.l	a6,d5
	move.l	d5,BQS_CON0(a5)
	move.l	d5,(a0)+
	move.l	#BLTCON1<<16,d5
	cmp.l	BQS_CON1(a5),d5
	beq.s	.fp
	move.l	d5,BQS_CON1(a5)
	move.l	d5,(a0)+
.fp:	cmp.w	#4,d3
	blo.s	.fnb
	move.l	#BLTBDAT<<16,d5
	lsr.w	#1,d6
	subx.w	d5,d5
	move.l	d5,(a0)+
.fnb:	move.w	#BLTCPT,(a0)+		; C
	swap	d1
	move.w	d1,(a0)+
	swap	d1
	move.w	#BLTCPT+2,(a0)+
	move.w	d1,(a0)+
	cmp.w	#4,d3
	bhs.s	.fnob
	move.w	#BLTBPT,(a0)+		; B (planes 0-3)
	swap	d0
	move.w	d0,(a0)+
	swap	d0
	move.w	#BLTBPT+2,(a0)+
	move.w	d0,(a0)+
.fnob:	move.w	#BLTAPT,(a0)+		; A
	swap	d7
	move.w	d7,(a0)+
	swap	d7
	move.w	#BLTAPT+2,(a0)+
	move.w	d7,(a0)+
	move.w	#BLTDPT,(a0)+		; D
	swap	d4
	move.w	d4,(a0)+
	swap	d4
	move.w	#BLTDPT+2,(a0)+
	move.w	d4,(a0)+
	move.l	a3,(a0)+		; BLTSIZE
	move.l	#(COP2LC+2)<<16,d5
	move.w	a0,d5
	addq.w	#4,d5
	move.l	d5,(a0)+		; checkpoint
	moveq	#MAP_BM_ROW,d5
	add.l	d5,d1
	add.l	d5,d4
	cmp.w	#4,d3
	bhs.s	.fn
	moveq	#0,d5
	move.w	bq_ob_s,d5
	add.l	d5,d0
	add.l	d5,d0			; B + 2 S
.fn:	addq.w	#1,d3
	ifd	CEIL_P6			; c9b1: planes 0 to k-1 (the state below: plane k-1's end)
	cmp.w	bq_p6k,d3
	else
	cmp.w	#8,d3
	endc
	blo	.fk
	; the registers' high words now: those of the last blits' end pointers
	move.l	bq_ob_a,d7
	add.l	bq_ob_sspan,d7		; A end
	clr.w	d7
	swap	d7
	or.l	#BLTAPT<<16,d7
	move.l	d7,BQS_HA(a5)
	move.l	BO_SLOT(a2),d0
	moveq	#0,d5
	move.w	bq_ob_s,d5
	mulu.w	#6,d5
	add.l	d5,d0
	add.l	bq_ob_sspan,d0		; B end of plane 3
	clr.w	d0
	swap	d0
	or.l	#BLTBPT<<16,d0
	move.l	d0,BQS_HB(a5)
	move.l	BO_CSRC(a2),d1
	ifd	CEIL_P6
	add.l	bq_p6e,d1		; c9b1: C end of plane k-1 (c9b2)
	else
	add.l	#7*MAP_BM_ROW,d1
	endc
	add.l	bq_ob_cspan,d1		; C end of plane 7
	clr.w	d1
	swap	d1
	or.l	#BLTCPT<<16,d1
	move.l	d1,BQS_HC(a5)
	move.l	BO_DST(a2),d4
	ifd	CEIL_P6
	add.l	bq_p6e,d4		; c9b1: D end of plane k-1 (c9b2)
	else
	add.l	#7*MAP_BM_ROW,d4
	endc
	add.l	bq_ob_cspan,d4
	clr.w	d4
	swap	d4
	or.l	#BLTDPT<<16,d4
	move.l	d4,BQS_HD(a5)
.words:	moveq	#0,d3			; blit words: 8 x H x (W + 1)
	move.w	BO_H(a2),d3
	moveq	#0,d0
	move.w	BO_W(a2),d0
	addq.w	#1,d0
	mulu.w	d0,d3
	ifd	CEIL_P6			; c9b1: k x H x (W + 1) (c9b2: bq_p6k)
	mulu.w	bq_p6k,d3
	else
	lsl.l	#3,d3
	endc
	rts
	endc				; M7O_BQE

; ============================================================================== bq_end
; a0 = display list to show after this render (0: none), d0.w = render tag (low 16 bits)
bq_end:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.w	bq_mode
	beq	bq_d_end
	move.w	d0,bq_tag
	move.l	a0,bq_list
	tst.w	bq_qmode
	beq.s	.w
	tst.w	bq_noq
	bne	.done			; replay of a queued end that does not fit yet
	move.l	a0,a4
	moveq	#BQO_END,d0
	sub.l	a1,a1
	moveq	#0,d2
	move.w	bq_tag,d2
	moveq	#0,d3
	bsr	bq_qput
	bra	.done
.w:	move.l	a0,a4			; the list
	move.l	bq_wp,a0
	lea	bq_st,a5
	bsr	bq_room
	bne.s	.q			; became full right now: queue the end
	move.w	bq_tag,d0
	lea	MAP_R_DONE,a1
	bsr	bq_e_done		; the done blit
	move.l	#COP_WAITBLT,(a0)+	; done tag written before the swap
	ifd	BQ_LATE
	; test builds (BQ_LATE = a power of 2): the swap of every BQ_LATE-th render misses its
	; frame, as one whose end WAIT is met after line 312 hpos $DC: MOVE COP2LCL = the swap
	; below, then WAIT for the vblank restart; the next display list's COPJMP2 then runs the
	; swap, so it lands one frame after the done id (r_main's late-swap path, RT_LATESEEN)
	move.w	bq_tag,d0
	and.w	#BQ_LATE-1,d0
	bne.s	.nl
	move.w	#COP2LC+2,(a0)+
	move.w	a0,d0
	addq.w	#6,d0			; the address after this move and the WAIT
	move.w	d0,(a0)+
	move.l	#COP_END,(a0)+
.nl:
	endc
	move.l	a4,d0
	beq.s	.ns
	move.w	#COP1LC+2,(a0)+		; the self-swap at the next vblank
	move.w	d0,(a0)+
.ns:	move.l	R_WAKE_INS,d0		; r_main's wake-up (R_EARLY): MOVE INTREQ after the COP1LC
	beq.s	.nk			; move, so the list shown until now is no longer the active
	move.l	d0,(a0)+		; one when the scheduler hears of the chain's end
.nk:	move.l	#(COP2LC+2)<<16|(MAP_COP_IDLE&$ffff),(a0)+
	move.l	#COPJMP2<<16,(a0)+	; wait in the idle block
	move.l	a0,bq_wp
	move.w	bq_rounds,d0
	move.l	MAP_R_STATS+RT_CURLOG,d1
	beq.s	.done
	move.l	d1,a5
	move.w	d0,RL_SEGS(a5)
	bra.s	.done
.q:	tst.w	bq_noq
	bne.s	.done
	moveq	#BQO_END,d0
	sub.l	a1,a1
	moveq	#0,d2
	move.w	bq_tag,d2
	moveq	#0,d3
	bsr	bq_qput
.done:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ============================================================================== bq_submit
; Chain mode: the ended list is ready; r_main starts it (bq_start) when the rules allow.
bq_submit:
	tst.w	bq_mode
	beq.s	.x
	move.l	bq_first,bq_ready
	ifd	CEIL
	tst.l	bq_tail			; c7b1 NOBLIT: the first round from its tail (end or park marker)
	beq.s	.x
	move.l	bq_tail,bq_ready
	endc
.x:	rts

; ============================================================================== bq_wait
bq_wait:
	tst.w	bq_mode
	bne.s	.x
	move.l	a6,-(sp)
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	(sp)+,a6
.x:	rts

; ============================================================================== scheduler
; bq_state: out d0.l = the chain round ready to start (0: none). Preserves all others.
bq_state:
	move.l	bq_ready,d0
	rts

; bq_start: start the ready round: COP2LC = its first block, strobe COPJMP2. The caller
; (r_main, r_strobe) guarantees the copper waits in the idle block (previous chain or round
; ended) and the beam is between R_STROBE_LINE and R_STROBE_END (below the display header,
; not close to the vblank restart). Preserves all.
bq_start:
	move.l	a6,-(sp)
	lea	CUSTOM,a6
	tst.l	bq_ready
	beq.s	.x
	move.l	bq_ready,COP2LC(a6)
	move.w	d0,COPJMP2(a6)
	clr.l	bq_ready
.x:	move.l	(sp)+,a6
	rts

; bq_arm: arm the ready round without a strobe: COP2LC = its first block. The copper must be
; parked in the idle block (its own COP2LC move long done); the next display list's COPJMP2
; then enters the round. r_strobe uses it late in the frame. Preserves all.
bq_arm:
	move.l	a6,-(sp)
	lea	CUSTOM,a6
	tst.l	bq_ready
	beq.s	.x
	move.l	bq_ready,COP2LC(a6)
	clr.l	bq_ready
.x:	move.l	(sp)+,a6
	rts

; bq_parked: out d0.l = 1 if the current render's chain is parked at a segment end with calls
; still queued (bq_poll will write the next round), else 0. Preserves all others.
bq_parked:
	moveq	#0,d0
	tst.w	bq_qmode
	beq.s	.x
	move.l	d1,-(sp)
	move.w	BQ_SEGW,d1
	cmp.w	bq_segseq,d1
	bne.s	.n
	moveq	#1,d0
.n:	move.l	(sp)+,d1
.x:	rts

; ============================================================================== direct mode
; CPU-driven blits (the T0 stub's implementation): each waits for the previous blit with
; BLTEN set, writes the registers in the fixed order and starts. Entered with the caller's
; d0-d7/a0-a6 on the stack (movem order), registers as at the call.
bq_d_copy8:
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$09f00000,BLTCON0(a6)	; BLTCON0 = A, D, D = A; BLTCON1 = 0
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	moveq	#MAP_BM_ROW,d2
	sub.w	d0,d2
	sub.w	d0,d2
	move.w	d2,BLTAMOD(a6)
	move.w	d2,BLTDMOD(a6)
	move.w	d1,d2
	lsl.w	#3,d2
	move.w	d2,BLTSIZV(a6)
	move.w	d0,BLTSIZH(a6)
	and.l	#$ffff,d2
	mulu.w	d0,d2
	BQ_COUNT d2,1
	bra	bq_d_x

bq_d_cell:
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$09f00000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	#MAP_BM_ROW-2,BLTDMOD(a6)
	move.w	#(CELL_ROWS<<6)|1,BLTSIZE(a6)
	BQ_COUNT #CELL_ROWS,1
	bra	bq_d_x

	ifd	PF_RING
bq_d_ring:
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$0fca0000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a1,BLTCPT(a6)
	move.l	a0,BLTBPT(a6)
	move.l	d0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#MAP_BM_ROW-2,BLTCMOD(a6)
	move.w	d1,BLTBMOD(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	#MAP_BM_ROW-2,BLTDMOD(a6)
	move.w	#(CELL_ROWS<<6)|1,BLTSIZE(a6)
	BQ_COUNT #CELL_ROWS,1
	bra	bq_d_x
	endc
bq_d_compose:
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$09f00000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a0,BLTAPT(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	d0,d2
	add.w	d2,d2
	subq.w	#2,d2
	move.w	d2,BLTDMOD(a6)
	move.w	#(TE_ROWS<<6)|1,BLTSIZE(a6)
	BQ_COUNT #TE_ROWS,1
	bra	bq_d_x

bq_d_fill:
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.l	#$01f00000,BLTCON0(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.l	a1,BLTDPT(a6)
	move.w	#0,BLTDMOD(a6)
	move.w	d0,BLTADAT(a6)
	move.w	#1,BLTSIZV(a6)
	move.w	d1,BLTSIZH(a6)
	and.l	#$ffff,d1
	BQ_COUNT d1,1
	bra	bq_d_x

bq_d_object:
	lea	CUSTOM,a6
	move.l	BO_SLOT(a0),a2
	move.l	BO_DST(a0),a3
	move.l	BO_CSRC(a0),a4
	moveq	#0,d0
	move.w	BO_W(a0),d0
	move.w	BO_STRIDE(a0),d4
	bne.s	.st
	move.w	d0,d4
.st:	move.w	d4,d1
	mulu.w	#10,d1
	sub.w	d0,d1
	sub.w	d0,d1
	subq.w	#2,d1			; source modulo
	move.w	#MAP_BM_LINE-2,d2
	sub.w	d0,d2
	sub.w	d0,d2			; screen modulo
	lsl.w	#3,d4
	lea	(a2,d4.w),a5		; A: mask row
	lsr.w	#2,d4			; 2 S
	move.w	BO_H(a0),d3
	lsl.w	#6,d3
	add.w	d0,d3
	addq.w	#1,d3			; BLTSIZE
	move.w	BO_SHIFT(a0),d5
	and.w	#15,d5
	ror.w	#4,d5
	move.l	#$ffff0000,d6
	btst	#0,BO_FLAGS+1(a0)
	beq.s	.nm
	move.w	BO_FWM(a0),d6
	swap	d6
	move.w	BO_LWM(a0),d6
.nm:	move.w	d5,d0
	or.w	#$0fca,d0
	moveq	#4-1,d7
.pl:	BQ_WAITBLT a6
	move.w	d0,BLTCON0(a6)
	move.w	d5,BLTCON1(a6)
	move.l	d6,BLTAFWM(a6)
	move.l	a4,BLTCPT(a6)
	move.l	a2,BLTBPT(a6)
	move.l	a5,BLTAPT(a6)
	move.l	a3,BLTDPT(a6)
	move.w	d2,BLTCMOD(a6)
	move.w	d1,BLTBMOD(a6)
	move.w	d1,BLTAMOD(a6)
	move.w	d2,BLTDMOD(a6)
	move.w	d3,BLTSIZE(a6)
	add.w	d4,a2
	lea	MAP_BM_ROW(a3),a3
	lea	MAP_BM_ROW(a4),a4
	dbf	d7,.pl
	move.w	d5,d4
	or.w	#$0bca,d4
	move.w	BO_BANK(a0),d0
	moveq	#4-1,d7
.pb:	BQ_WAITBLT a6
	move.w	d4,BLTCON0(a6)
	move.w	#0,BLTCON1(a6)
	move.l	d6,BLTAFWM(a6)
	move.l	a4,BLTCPT(a6)
	move.l	a5,BLTAPT(a6)
	move.l	a3,BLTDPT(a6)
	move.w	d2,BLTCMOD(a6)
	move.w	d1,BLTAMOD(a6)
	move.w	d2,BLTDMOD(a6)
	lsr.w	#1,d0
	scs	d5
	ext.w	d5
	move.w	d5,BLTBDAT(a6)
	move.w	d3,BLTSIZE(a6)
	lea	MAP_BM_ROW(a3),a3
	lea	MAP_BM_ROW(a4),a4
	dbf	d7,.pb
	move.w	d3,d0
	and.l	#63,d0
	lsr.w	#6,d3
	mulu.w	d3,d0
	lsl.l	#3,d0
	BQ_COUNT d0,8
	bra	bq_d_x

bq_d_end:
	lea	CUSTOM,a6
	BQ_WAITBLT a6
	move.w	d0,MAP_R_DONE
	cmpa.w	#0,a0
	beq.s	bq_d_x
	move.l	a0,COP1LC(a6)		; the copper starts it at the next vertical blank
bq_d_x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ============================================================================== data
	cnop	0,4
bq_vars:
bq_wp:		dc.l	0		; chain write pointer
bq_lim:		dc.l	0		; last start address for a call in this buffer
bq_first:	dc.l	0		; first block of the render's chain
bq_ready:	dc.l	0		; round ready to start (0: none)
bq_list:	dc.l	0		; display list of bq_end
bq_qwp:		dc.l	0		; overflow queue: write and read pointers
bq_qrp:		dc.l	0
bq_rlog:	dc.l	0		; the render's record (RT_CURLOG at bq_begin)
bq_okey:	dc.l	0		; geometry key of the last object (0: masks/modulos unknown)
bq_ob_n:	dc.l	0		; object writer scratch: W + 1, H, spans, A
bq_ob_h:	dc.l	0
bq_ob_sspan:	dc.l	0
bq_ob_cspan:	dc.l	0
bq_ob_a:	dc.l	0
bq_st:		ds.b	BQS_SIZE	; register state
bq_mode:	dc.w	0		; BQ_DIRECT / BQ_CHAIN
bq_rbuf:	dc.w	0		; first buffer of the render
bq_cur:		dc.w	0		; buffer being written
bq_used:	dc.w	0		; buffers used in this round (1, 2)
bq_pbuf:	dc.w	0		; buffer the parked round ends in
bq_qmode:	dc.w	0		; 1: calls go to the queue
bq_noq:		dc.w	0		; 1: replaying the queue (do not queue again)
bq_rounds:	dc.w	0		; rounds of the current render
bq_segseq:	dc.w	0		; last segment marker written
bq_tag:		dc.w	0
bq_ob_s:	dc.w	0
	ifd	CEIL_P6
bq_p6k:	dc.w	6		; c9b2: k of the current object call (P6K)
bq_p6e:	dc.l	5*MAP_BM_ROW	; c9b2: 48 (k - 1)
	endc
bq_ob_sh:	dc.w	0
	ifd	CEIL
bq_tail:	dc.l	0		; c7b1 NOBLIT: this round's tail block (0: none, or not NOBLIT)
	endc
		cnop	0,4
bq_vars_end:
	ifd	BQ_INRES
bq_queue:	ds.b	BQ_QBYTES
	else
; Session 33 (deferred 276 (a)): the queue lives in the game's work RAM tail, not in the resident part. The game
; clears $1C4602-$1CFFFF at its reset (PC $14A, before the first render) and never reads or writes it again (MAME
; watches over full1, full2, duo1 and a game over: build/m7/opt/m33/ww_*). The WRAM class relocates it in the
; fast profile; the lockstep ignores it (tools/analysis/m1_lockstep.py BQ_WINDOW).
bq_queue	= MAP_WRAM+$8000
	ifgt	BQ_QBYTES-$2000
	fail	"blit.s: bq_queue past m1_lockstep.py's BQ_WINDOW"
	endc
	endc
