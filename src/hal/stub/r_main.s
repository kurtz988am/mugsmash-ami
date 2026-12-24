; Mug Smashers Amiga - M2 stub of the render loop (T2's src/hal/r_main.s).
; A minimal stand-in for T2's scheduler, so that a payload with any mix of real and stub
; modules links and runs:
; - r_init sets up r_export, r_stats and the render ring, calls bq_init, gfx_init, pf_init and
;   spr_init, builds both display lists (format of m2-design section 5, header from pf_header)
;   and starts the copper with list A.
; - r_vertb commits the pending render once the shown-buffer bit (INTREQ R_SHOWN_BIT) says
;   its buffer is on screen, then takes a VERTB-fallback snapshot and renders it into the other
;   buffer, sequentially and in bq direct mode, inside the VERTB handler (snapshot: spr_snap,
;   pf_snap; render: pf_prepare, spr_prepare, pf_emit, spr_emit, display list, bq_end). With
;   the stub modules this draws nothing and alternates the two (empty) display lists every
;   frame.
; - r_tickend does nothing: every snapshot is a VERTB fallback (T2 brings the tick-end one).
; - r_now returns the HAL's timestamp (hal_now) or, without it, its own beam clock.
; - The HAL-facing symbols of T2's hal.s (m2api.i, "HAL hooks"): r_halt commits at a harness
;   halt as r_vertb would; r_pact is a word that stays 0 (the stub never plans on the main
;   thread), so the HAL never jumps to r_yield, which is a plain RTE; r_lev6 only acknowledges
;   a CIA-B request (the stub never enables EXTER).
; It never touches game memory: it reads the status block and the scroll registers only.
; Status block: ST_RMODE = RMODE_SEQ | RMODE_DIRECT; counts include the HAL's boot
; calibration ticks (the HAL calls r_vertb there too).

	include	"m2api.i"

; stub-internal variables at MAP_R_VARS (cleared by r_init)
RSV_PEND	= 0			; w buffer of the render waiting for its swap, -1 none
RSV_SET		= 2			; w next snapshot set (0-2)
RSV_SNAPN	= 4			; l snapshots taken
RSV_PLOG	= 8			; l ring record of the pending render
RSV_T0		= 12			; l timestamp at the snapshot
RSV_SLOT	= 16			; ES_SIZE bytes: export slot image of the pending render
RSV_PACT	= RSV_SLOT+ES_SIZE	; w r_pact: always 0
RSV_SIZE	= RSV_PACT+4

r_pact		= MAP_R_VARS+RSV_PACT	; hal.s: at a tick release, jump to r_yield if set

	cnop	0,4
; ---------------------------------------------------------------- r_init
r_init:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	lea	MAP_RSTATE,a0		; export, snapshot, stats, variables, ring
	move.w	#MAP_RSTATE_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	clr.l	MAP_R_DONE
	lea	MAP_R_EXPORT,a0
	move.l	#EX_MAGIC_V,EX_MAGIC(a0)
	move.w	#EX_VERSION_V,EX_VERSION(a0)
	move.w	#ES_SIZE,EX_SLOTSIZE(a0)
	lea	EX_PAL2BANK(a0),a1	; pal2bank: identity, bank = palette & 15
	moveq	#PAL2BANK_SIZE-1,d0
	moveq	#0,d1
.p:	move.b	d1,(a1)+
	addq.b	#1,d1
	and.b	#15,d1
	dbf	d0,.p
	lea	EX_PAL2BANK(a0),a1	; m3s1x: EX_P2BPREV = identity too (export v3)
	moveq	#PAL2BANK_SIZE/4-1,d0
.pv:	move.l	(a1),EX_P2BPREV-EX_PAL2BANK(a1)
	addq.l	#4,a1
	dbf	d0,.pv
	move.l	#MAP_R_STATS,EX_STATS(a0)
	move.l	#MAP_PIECE_MAX,EX_PIECEMAX(a0)
	move.l	#MAP_COP_LIST_A,EX_CUR+ES_LIST(a0)	; list A is shown first
	lea	MAP_R_STATS,a0
	move.l	#MAP_R_LOG,RT_LOG(a0)
	move.l	#MAP_RLOG_N,RT_LOGN(a0)
	move.l	#RL_SIZE,RT_LOGSIZE(a0)
	lea	STATUS+ST_RSTART,a0	; +$E0-$FC
	moveq	#8-1,d0
.s:	clr.l	(a0)+
	dbf	d0,.s
	move.l	#RMODE_SEQ|RMODE_DIRECT,STATUS+ST_RMODE
	lea	MAP_R_VARS,a5
	move.w	#-1,RSV_PEND(a5)
	moveq	#BQ_DIRECT,d0
	bsr	bq_init
	bsr	gfx_init
	bsr	pf_init
	bsr	spr_init
	lea	MAP_COP_IDLE,a0		; idle end block: COP2LC = itself, wait forever
	CMOVE	COP2LC+2,MAP_COP_IDLE&$ffff,a0
	move.l	#COP_END,(a0)+
	moveq	#BUF_A,d0
	bsr	r_stub_list
	moveq	#BUF_B,d0
	bsr	r_stub_list
	move.l	#MAP_COP_IDLE,COP2LC(a6)
	move.l	#MAP_COP_LIST_A,COP1LC(a6)
	move.w	d0,COPJMP1(a6)
	move.w	#DMAF_SETCLR|DMAF_DMAEN|DMAF_COPEN|DMAF_BPLEN,DMACON(a6)
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ---------------------------------------------------------------- r_stub_list
; Builds the display list of buffer d0.w: BLTEN clear, shown-buffer bit, pf_header, COPJMP2.
r_stub_list:
	movem.l	d0-d1/a0-a1,-(sp)
	move.w	d0,d1
	bsr	pf_view
	move.l	a0,a1			; a1 = the buffer's view
	lea	MAP_COP_LIST_A,a0
	move.l	#(INTREQ<<16)|R_SHOWN_CLR,d0
	tst.w	d1
	beq.s	.a
	lea	MAP_COP_LIST_B,a0
	move.l	#(INTREQ<<16)|R_SHOWN_SET,d0
.a:	CMOVE	DMACON,DMAF_BLTEN,a0	; the CPU phase starts: blits pause
	move.l	d0,(a0)+		; shown-buffer bit, among the first two instructions
	bsr	pf_header
	CMOVE	COPJMP2,0,a0		; into the chain at COP2LC (the idle block here)
	movem.l	(sp)+,d0-d1/a0-a1
	rts

; ---------------------------------------------------------------- r_vertb
r_vertb:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	lea	STATUS,a4
	lea	MAP_R_VARS,a5
	moveq	#BUF_A,d1		; d1 = the buffer on screen this frame
	btst	#R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a6)	; any bit (T6)
	beq.s	.sa
	moveq	#BUF_B,d1
.sa:	move.w	RSV_PEND(a5),d0
	bmi.s	.free
	cmp.w	d0,d1
	bne.s	.out			; the pending render is not on screen yet
	bsr	r_stub_commit
.free:	bsr	r_stub_render
.out:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ---------------------------------------------------------------- r_stub_commit
; The pending render (buffer d1) is on screen: export prev <- cur <- it. a4 = STATUS, a5 = vars.
r_stub_commit:
	movem.l	d0-d1/a0-a2,-(sp)
	lea	MAP_R_EXPORT,a0
	lea	EX_CUR(a0),a1
	lea	EX_PREV(a0),a2
	moveq	#ES_SIZE/4-1,d0
.p:	move.l	(a1)+,(a2)+
	dbf	d0,.p
	lea	RSV_SLOT(a5),a1
	lea	EX_CUR(a0),a2
	moveq	#ES_SIZE/4-1,d0
.c:	move.l	(a1)+,(a2)+
	dbf	d0,.c
	move.l	ST_FRAMES(a4),EX_CUR+ES_FRAME(a0)
	addq.l	#1,EX_COMMITS(a0)
	move.l	EX_CUR+ES_TAG(a0),ST_RSHOWN(a4)
	move.l	RSV_PLOG(a5),a1
	move.l	ST_FRAMES(a4),RL_FSHOWN(a1)
	move.w	#-1,RSV_PEND(a5)
	move.w	d1,d0
	bsr	pf_view
	move.l	a0,a1
	bsr	pf_commit
	bsr	spr_commit
	movem.l	(sp)+,d0-d1/a0-a2
	rts

; ---------------------------------------------------------------- r_stub_render
; VERTB-fallback snapshot, then a direct-mode render into the buffer not on screen (d1 = the
; buffer on screen). a4 = STATUS, a5 = vars, a6 = CUSTOM.
r_stub_render:
	movem.l	d0-d7/a0-a3,-(sp)
	bsr	r_now
	move.l	d0,RSV_T0(a5)
	moveq	#1,d6
	sub.w	d1,d6			; d6 = target buffer
	lea	MAP_R_SNAP,a0
	move.l	RSV_SNAPN(a5),SN_INDEX(a0)
	addq.l	#1,RSV_SNAPN(a5)
	moveq	#0,d2
	move.w	RSV_SET(a5),d2		; set = snapshot number mod 3
	move.w	d2,SN_LIST(a0)
	move.w	d2,d3
	addq.w	#1,d3
	cmp.w	#MAP_PIECE_LISTS,d3
	blo.s	.ns
	moveq	#0,d3
.ns:	move.w	d3,RSV_SET(a5)
	moveq	#13,d3
	lsl.l	d3,d2			; x 8,192 (MAP_PIECE_MAX x PC_SIZE)
	add.l	#MAP_PIECES,d2
	move.l	d2,SN_PIECES(a0)
	move.l	ST_VBL(a4),d7		; d7 = tag
	move.l	d7,SN_TAG(a0)
	move.l	ST_TICKS(a4),SN_TICK(a0)
	move.w	#SNS_VERTB,SN_SRC(a0)
	move.l	ST_FRAMES(a4),SN_FRAME(a0)
	clr.w	SN_NPIECES(a0)
	clr.w	SN_FLAGS(a0)
	clr.l	SN_FGVRAM(a0)
	clr.l	SN_BGVRAM(a0)
	lea	MAP_ARC_SCROLL,a1	; scroll registers, MAME's latch offsets, one X timing
	move.w	4(a1),d2
	addq.w	#7,d2
	and.w	#511,d2
	move.w	d2,SN_BGX(a0)
	move.w	6(a1),d2
	addq.w	#4,d2
	and.w	#511,d2
	move.w	d2,SN_BGY(a0)
	move.w	(a1),d2
	addq.w	#3,d2
	and.w	#511,d2
	move.w	d2,SN_FGX(a0)
	move.w	2(a1),d2
	addq.w	#4,d2
	and.w	#511,d2
	move.w	d2,SN_FGY(a0)
	lea	MAP_R_STATS,a2		; ring record of this render
	move.l	RT_LOGCOUNT(a2),d2
	and.l	#MAP_RLOG_N-1,d2
	mulu.w	#RL_SIZE,d2
	add.l	#MAP_R_LOG,d2
	move.l	d2,a3			; a3 = record
	moveq	#RL_SIZE/4-1,d3
.cr:	clr.l	(a3)+
	dbf	d3,.cr
	move.l	d2,a3
	addq.l	#1,RT_LOGCOUNT(a2)
	addq.l	#1,RT_SNAPVB(a2)
	move.l	a3,SN_LOG(a0)
	move.l	a3,RT_CURLOG(a2)
	move.l	a3,RSV_PLOG(a5)
	move.l	d7,RL_TAG(a3)
	move.l	SN_TICK(a0),RL_TICK(a3)
	move.l	SN_FRAME(a0),RL_FSNAP(a3)
	move.w	#SNS_VERTB,RL_SRC(a3)
	move.w	d6,RL_BUF(a3)
	addq.l	#1,ST_RSTART(a4)
	bsr	spr_snap
	bsr	pf_snap
	move.w	SN_NPIECES(a0),RL_NPIECES(a3)
	move.w	SN_FLAGS(a0),RL_FLAGS(a3)
	btst	#1,SN_FLAGS+1(a0)	; SNF_MODEMISS
	beq.s	.nm
	addq.l	#1,ST_RMISS(a4)
	addq.l	#1,RT_MODEMISS(a2)
.nm:	move.l	a0,a2			; the render
	move.w	d6,d0
	bsr	pf_view
	move.l	a0,a1			; a1 = target view
	move.l	a2,a0			; a0 = r_snap
	bsr	bq_begin		; d0 = chain buffer = target
	bsr	pf_prepare		; group 1; a2 = dirty list
	bsr	spr_prepare		; groups 2, 3
	bsr	pf_emit			; group 4
	bsr	spr_emit		; group 5
	move.l	d7,BV_TAG(a1)
	move.w	d6,d0
	bsr	r_stub_list		; display list of the target buffer
	lea	RSV_SLOT(a5),a2		; export slot image of this render
	move.l	d7,ES_TAG(a2)
	move.l	SN_TICK(a0),ES_TICK(a2)
	move.l	SN_BGX(a0),ES_BGX(a2)	; BGX, BGY
	move.l	SN_FGX(a0),ES_FGX(a2)	; FGX, FGY
	move.l	SN_FGVRAM(a0),ES_FGVRAM(a2)
	move.l	SN_BGVRAM(a0),ES_BGVRAM(a2)
	move.w	SN_NPIECES(a0),ES_NPIECES(a2)
	move.w	SN_FLAGS(a0),ES_FLAGS(a2)
	move.l	SN_PIECES(a0),ES_PIECES(a2)
	move.w	d6,ES_BUF(a2)
	move.w	SN_SRC(a0),ES_SRC(a2)
	clr.l	ES_FRAME(a2)
	move.l	SN_FRAME(a0),ES_SNAPFRAME(a2)
	lea	MAP_COP_LIST_A,a0
	tst.w	d6
	beq.s	.la
	lea	MAP_COP_LIST_B,a0
.la:	move.l	a0,ES_LIST(a2)
	move.l	d7,d0
	bsr	bq_end			; group 6: done tag, swap from the next frame
	bsr	bq_submit
	move.w	d6,RSV_PEND(a5)
	addq.l	#1,ST_RDONE(a4)		; direct mode: done at once
	moveq	#0,d0
	move.w	RL_BLOCKS(a3),d0
	add.l	d0,ST_RBLOCKS(a4)
	move.l	ST_FRAMES(a4),RL_FDONE(a3)
	bsr	r_now
	sub.l	RSV_T0(a5),d0		; front-end incl. the direct-mode blits
	move.l	d0,RL_FECCK(a3)
	move.l	d0,ST_RFE(a4)
	lea	MAP_R_STATS,a2
	cmp.l	RT_FEMAX(a2),d0
	bls.s	.fm
	move.l	d0,RT_FEMAX(a2)
.fm:	clr.l	RT_CURLOG(a2)
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; ---------------------------------------------------------------- r_halt
; The harness halt point (hal.s, before the body of the halted vbl; SR = $2300): commit the
; pending render if its buffer is on screen now, so that a dump's export matches the frame
; shown during the halt. The next r_vertb then finds the renderer free and renders.
r_halt:
	movem.l	d0-d1/a4-a6,-(sp)
	lea	CUSTOM,a6
	lea	STATUS,a4
	lea	MAP_R_VARS,a5
	move.w	RSV_PEND(a5),d0
	bmi.s	.x
	moveq	#BUF_A,d1
	btst	#R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a6)
	beq.s	.sa
	moveq	#BUF_B,d1
.sa:	cmp.w	d0,d1
	bne.s	.x
	bsr	r_stub_commit
.x:	movem.l	(sp)+,d0-d1/a4-a6
	rts

; ---------------------------------------------------------------- r_yield
; Never reached with the stub (r_pact stays 0). If it were: the stack holds the VERTB
; handler's exception frame, so an RTE is the HAL's own normal exit.
r_yield:
	rte

; ---------------------------------------------------------------- r_lev6
; Level 6 (CIA-B). The stub never enables EXTER; acknowledge a stray request and return.
r_lev6:
	tst.b	CIAB_BASE+$d00		; reading the ICR clears the CIA's request
	move.w	#$2000,CUSTOM+INTREQ
	move.w	#$2000,CUSTOM+INTREQ
	rte

; ---------------------------------------------------------------- r_tickend
r_tickend:
	rts

; ---------------------------------------------------------------- r_now, r_cpu
; out d0.l = timestamp in CCK; call with SR >= $2300. r_cpu (the render's CPU clock, m2api.i)
; equals r_now here: the stub never suspends a planning (T6).
r_cpu:
r_now:
	ifd	hal_now
	movem.l	d1-d2/a0,-(sp)
	lea	CUSTOM,a0
	bsr	hal_now
	movem.l	(sp)+,d1-d2/a0
	rts
	else
	movem.l	d1-d2/a0,-(sp)
	lea	CUSTOM,a0
.rd:	move.l	VPOSR(a0),d0
	move.l	VPOSR(a0),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0
	bne.s	.rd
	moveq	#0,d2
	move.b	d1,d2			; hpos
	lsr.l	#8,d1
	and.l	#$1ff,d1		; line
	move.l	STATUS+ST_FRAMES,d0
	btst	#5,INTREQR+1(a0)	; a VERTB not yet counted?
	beq.s	.np
	cmp.w	#156,d1
	bhs.s	.np
	addq.l	#1,d0
.np:	mulu.l	#CCK_FRAME,d0
	mulu.w	#CCK_LINE,d1
	add.l	d1,d0
	add.l	d2,d0
	movem.l	(sp)+,d1-d2/a0
	rts
	endc

	ifgt	RSV_SIZE-MAP_R_VARS_SIZE
	fail	"r_main stub: variables do not fit MAP_R_VARS"
	endc

; early planning (m2api.i R_EARLY): hal.s calls these two; the stub never asks for the wake-up
	cnop	0,2
r_early:
	rts
r_wake:	move.w	#$0001,$dff09c
	move.w	#$0001,$dff09c
	rte
