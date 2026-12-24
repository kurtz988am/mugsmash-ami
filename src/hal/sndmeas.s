; sndmeas.s (s5m2, M5 B7, docs/m5-design.md 13.4): the measuring flag's core. snd.s includes it under SND_MEAS
; (--define SND_MEAS; SND_BURN's code comes with it at 0 %). The run-time MODE word MS_BLK+MS_MODE ($140F04):
; 0 SOUND (as the SOUND page's rows), 1 TICK (the tick runs and returns at once: no engine, no burn, the voices
; silent), 2 OFF (CIA-B timer B stopped: no tick), 3 STORM (SOUND plus an effect every MS_SPER ticks, the set's
; effects in turn, through the drain's own path). The tick takes a change at its next run (OFF -> another: the
; VERTB hook restarts timer B first, so within a frame). Leaving SOUND / STORM: the song kept (MS_KS), the $00
; reset (snd_cmd0) and the DMA off at once (snd_doff). While TICK / OFF, snd_put keeps a song command (MS_KS; $00
; clears it) and drops the rest. Back to SOUND / STORM: the kept song from its start (MUSIC OFF: into SL_MS).

; s5m3: the histogram past the records ($140F90-$140FAB, the latch page): snd_mwin, every frame
MS_HC		= MS_SIZE		; .l EX_COMMITS last seen
MS_HF		= MS_SIZE+4		; .l ST_FRAMES at its last change
MS_HN		= MS_SIZE+8		; 4 .w the open window's renders that took 1, 2, 3, 4+ frames (cleared at .open)
MS_HK		= MS_SIZE+16		; .b the last record closed + 1 (0 none yet): MS_HL's
MS_HL		= MS_SIZE+20		; 4 .w MS_HN copied as that record closed (the page shows these)
MS_SZ3		= MS_SIZE+28
	ifgt	MS_BLK+MS_SZ3-(MAP_ARC_LATCH+$1000)
	fail	"sndmeas.s: the histogram runs past the latch page"
	endc
	ifd	CEIL
; c7b1 (M7 ceiling study, docs/m7-ceiling.md 2): the run-time CEIL word past the histogram ($140FAC):
; 0 OFF, 1 LOGIC (no render), 2 NOSPR, 3 NOBG, 4 NOBLIT (each round started at its tail); its window byte and
; its record byte (bit 7: changed inside)
MS_CEIL		= MS_SZ3		; .w run-time 0-4 (snd_reset: 0)
MS_WCEIL	= 35			; .b MS_CEIL at the window's start; bit 7: changed inside
MR_CEIL		= 27			; .b in each record: MS_WCEIL as it closed
MS_ECEIL	= MS_SZ3+2		; c7b4 (F1): .b the oracles' CEIL: MS_CEIL, 0 in the menu (snd_mwin, each VERTB)
; c7b3: the costs past MS_CEIL ($140FB0): live sums (cleared at a window's .open), copied per record at .close
MS_FES		= MS_SZ3+4		; .l the front end's CCK (ST_RFE), summed per render
MS_FEN		= MS_SZ3+8		; .l renders (the front end's count)
MS_BLS		= MS_SZ3+12		; .l the blitter phase's CCK (r_bltacct's RL_BLTCCK adds), summed
MS_LGS		= MS_SZ3+16		; .l the logic's busy CCK a tick (hal_last_busy), summed
MS_LGN		= MS_SZ3+20		; .l ticks
MS_CR		= MS_SZ3+24		; 3 records x MC_SIZE ($140FC4 demo, $140FD8 1P, $140FEC 2P): the 5 .l above
MC_SIZE		= 20
	ifgt	MS_BLK+MS_CR+3*MC_SIZE-(MAP_ARC_LATCH+$1000)
	fail	"sndmeas.s: CEIL runs past the latch page"
	endc
	endc

; snd_mrs (snd_reset): the block cleared, MODE SOUND; MS_ID last. Preserves all.
snd_mrs:
	movem.l	d0/a0,-(sp)
	lea	MS_BLK,a0
	moveq	#MS_SZ3/4-1,d0		; s5m3: the histogram too
.c:	clr.l	(a0)+
	dbf	d0,.c
	ifd	CEIL
	moveq	#(4+20+3*MC_SIZE)/4-1,d0	; c7b1: MS_CEIL (a0 = MS_BLK+MS_SZ3); c7b3: the costs
.c2:	clr.l	(a0)+
	dbf	d0,.c2
	endc
	move.b	#MS_SPER,MS_BLK+MS_SC
	move.b	#$5f,MS_BLK+MS_SX	; the first effect: $20 on
	move.l	#'MEAS',MS_BLK+MS_ID
	movem.l	(sp)+,d0/a0
	rts

; snd_mvb (hal_vertb, every frame): OFF left: timer B restarted (force load, start: r_init's $11); the
; tick takes the rest. Preserves all.
snd_mvb:
	cmp.l	#'MEAS',MS_BLK+MS_ID
	bne.s	.x
	bsr	snd_mwin		; s5m2b: the measuring windows
	cmp.b	#2,MS_BLK+MS_CUR
	bne.s	.x
	cmp.w	#2,MS_BLK+MS_MODE
	beq.s	.x
	move.b	#$11,CIAB_CRB
.x:	rts

; snd_mtk (snd_tick, IPL 4, before the engine; a5 = the player's state; d0-d2/a0-a1 free): the mode word
; taken. Returns Z clear: no engine (TICK, OFF).
snd_mtk:
	lea	SND_BLK,a0
	move.w	MS_BLK+MS_MODE,d0
	cmp.w	#3,d0
	bls.s	.v
	moveq	#0,d0			; not a mode: SOUND
.v:	move.b	MS_BLK+MS_CUR,d1
	cmp.b	d1,d0
	beq.s	.r
	subq.b	#1,d1
	cmp.b	#1,d1
	bls.s	.fq			; from TICK / OFF
	move.b	d0,d2
	subq.b	#1,d2
	cmp.b	#1,d2
	bhi.s	.set			; SOUND <-> STORM
	move.b	SND_PL+MP_SONG(a5),d2	; to TICK / OFF: the song kept, silent as a stop
	bne.s	.ks
	move.b	SND_LV+SL_MS,d2		; MUSIC OFF: its kept song
.ks:	move.b	d2,MS_BLK+MS_KS
	move.w	d0,-(sp)
	bsr	snd_cmd0		; the $00 reset: the music stopped, the channels free, VOL 0
	bsr	snd_doff		; their DMA off now (the engine does not run meanwhile)
	move.w	(sp)+,d0
	bra.s	.set
.fq:	move.b	d0,d2
	subq.b	#1,d2
	cmp.b	#1,d2
	bls.s	.set			; TICK <-> OFF
	move.b	MS_BLK+MS_KS,d2		; to SOUND / STORM: the kept song from its start
	beq.s	.set
	clr.b	MS_BLK+MS_KS
	tst.w	SND_LV+SL_ML
	bne.s	.so
	move.b	d2,SND_LV+SL_MS		; MUSIC OFF: kept for ON (snd_lvl)
	bra.s	.set
.so:	move.w	d0,-(sp)
	move.b	d2,d0
	bsr	snd_song
	move.w	(sp)+,d0
.set:	move.b	d0,MS_BLK+MS_CUR
	move.b	#MS_SPER,MS_BLK+MS_SC
	cmp.b	#2,d0
	bne.s	.r
	move.b	#$00,CIAB_CRB		; OFF: timer B stopped (continuous, E clock: r_init's mode)
.r:	move.b	MS_BLK+MS_CUR,d0
	subq.b	#1,d0
	cmp.b	#1,d0
	bhi.s	.z
	moveq	#1,d0			; Z clear: TICK / OFF
	rts
.z:	cmp.b	d0,d0			; Z set: SOUND / STORM
	rts

; snd_mput (snd_put's tail while TICK / OFF; d0.b the command): a song ($01-$1F) kept for the return, $00
; clears it (the reset: no song), the rest dropped.
snd_mput:
	cmp.b	#$1f,d0
	bhi.s	.x
	move.b	d0,MS_BLK+MS_KS
.x:	rts

; snd_mst (snd_engine at .fx, after the drain; a0 = SND_BLK; d0-d2/a1 free): STORM: every MS_SPER ticks the
; set's next effect ($20-$5F whose phrase map entry is not $ff), logged (snd_logc) and started (snd_cmd) as
; the drain takes a queued one (the sound test's path).
snd_mst:
	cmp.b	#3,MS_BLK+MS_CUR
	bne.s	.x
	subq.b	#1,MS_BLK+MS_SC
	bne.s	.x
	move.b	#MS_SPER,MS_BLK+MS_SC
	lea	SND_SET,a1
	move.b	MS_BLK+MS_SX,d0
	moveq	#64-1,d2
.n:	addq.b	#1,d0
	cmp.b	#$60,d0
	blo.s	.t
	moveq	#$20,d0
.t:	moveq	#0,d1
	move.b	d0,d1
	cmp.b	#$ff,96-$1f(a1,d1.w)	; the phrase map (snd_cmd)
	bne.s	.go
	dbf	d2,.n
.x:	rts				; (no effect in the set)
.go:	move.b	d0,MS_BLK+MS_SX
	addq.l	#1,MS_BLK+MS_SN
	bsr	snd_logc
	bra	snd_cmd

; snd_mt0 (snd_tick, IPL 6, past the busy test): timer B's count at the entry. Preserves all.
snd_mt0:
	movem.l	d0-d1,-(sp)
	bsr	snd_btb
	move.w	d0,MS_BLK+MS_T0
	movem.l	(sp)+,d0-d1
	rts

; snd_mt1 (snd_tick's end, IPL 4; d0-d1 free): the whole tick's E clocks since snd_mt0 (timer B counts
; down; a wrap adds SND_TB: a tick over one period reads short, SB_MISSED shows it): last, worst, sum, count.
snd_mt1:
	bsr	snd_btb
	move.w	MS_BLK+MS_T0,d1
	sub.w	d0,d1
	bpl.s	.p
	add.w	#SND_TB,d1
.p:	move.w	d1,MS_BLK+MS_TLAST
	cmp.w	MS_BLK+MS_TMAX,d1
	bls.s	.m
	move.w	d1,MS_BLK+MS_TMAX
.m:	cmp.w	MS_BLK+MS_WMAX,d1	; s5m2b: the window's worst
	bls.s	.w
	move.w	d1,MS_BLK+MS_WMAX
.w:	moveq	#0,d0
	move.w	d1,d0
	add.l	d0,MS_BLK+MS_TSUM
	addq.l	#1,MS_BLK+MS_TN
	rts

; snd_mcmd (snd_put, the game's command d0.b): the windows' signals for snd_mwin: MS_WSEEN bit 0 a song
; command ($01-$1F), bit 1 the $00. Preserves all but the flags.
snd_mcmd:
	tst.b	d0
	bne.s	.s
	bset	#1,MS_BLK+MS_WSEEN
	rts
.s:	cmp.b	#$1f,d0
	bhi.s	.x
	bset	#0,MS_BLK+MS_WSEEN
.x:	rts

; the players byte (m2play.py game_peek): a fast build with the game's work RAM moved reads the HAL's copy
; (hal.s ST_FPEEK, written later in the same VERTB: the previous frame's), the others the game's own
	ifd	FASTPROF
	ifne	FAST_MASK&FASTG
MS_PLB		= STATUS+ST_FPEEK+6
	endc
	endc
	ifnd	MS_PLB
MS_PLB		= MAP_GAME_WRAM+$1a9
	endc

; snd_mwin (snd_mvb, VERTB, every frame once MS_ID is set): the measuring windows. A game: opens when
; the players byte leaves 0 / $FF (not while paused), closes when it returns (end 1) or at the pause key
; (end 2; no reopen until the byte returns); into record 2 (2P) if bit 1 was seen, else 1 (1P). The demo:
; opens at a song command while no game runs, closes at the next $00 (end 3) into record 0; a game's start
; abandons it. Each record: the deltas of MS_WS, the window's worst, mode / burn, count, end. Preserves all.
snd_mwin:
	movem.l	d0-d3/a0-a2,-(sp)
	lea	MS_BLK,a0
	ifd	CEIL
	move.b	MS_WST(a0),d0		; c7b1: a window open (1, 2): CEIL changed inside -> MS_WCEIL bit 7;
	subq.b	#1,d0			; else MS_WCEIL := CEIL (a window opening below starts with it)
	cmp.b	#1,d0
	bls.s	.cw
	move.b	MS_CEIL+1(a0),MS_WCEIL(a0)
	bra.s	.ce
.cw:	move.b	MS_WCEIL(a0),d0
	and.b	#$7f,d0
	cmp.b	MS_CEIL+1(a0),d0
	beq.s	.ce
	bset	#7,MS_WCEIL(a0)
.ce:	move.b	MS_CEIL+1(a0),d0	; c7b4 (F1): the oracles act outside the menu only
	cmp.b	#FL_MENU,SET_BASE+FL_ST	; (the pages stay readable); a change redraws as a CEIL change
	bne.s	.ce2
	moveq	#0,d0
.ce2:	move.b	d0,MS_ECEIL(a0)
	endc
	move.l	MAP_R_EXPORT+EX_COMMITS,d0	; s5m3: a render seen: its frames (since the last) into the open
	cmp.l	MS_HC(a0),d0			; window's histogram (a game's or the demo's)
	beq.s	.h9
	move.l	d0,MS_HC(a0)
	move.l	STATUS+ST_FRAMES,d0
	move.l	d0,d1
	sub.l	MS_HF(a0),d1
	move.l	d0,MS_HF(a0)
	move.b	MS_WST(a0),d0
	beq.s	.h9
	cmp.b	#3,d0
	beq.s	.h9
	subq.l	#1,d1
	moveq	#3,d0
	cmp.l	d0,d1
	bls.s	.h1
	move.l	d0,d1
.h1:	add.w	d1,d1
	addq.w	#1,MS_HN(a0,d1.w)
.h9:	move.b	MS_PLB,d0
	moveq	#0,d3
	move.b	MS_WSEEN(a0),d3		; snd_put runs below VERTB: no write between these two
	clr.b	MS_WSEEN(a0)
	moveq	#0,d1			; d1: 1 = a game runs
	tst.b	d0
	beq.s	.g
	cmp.b	#$ff,d0
	beq.s	.g
	moveq	#1,d1
.g:	move.b	MS_WST(a0),d2
	beq	.idle
	subq.b	#2,d2
	bmi.s	.game
	beq.s	.demo
	tst.b	d1			; 3: closed by pause, until the byte returns
	bne	.x
	clr.b	MS_WST(a0)
	bra	.x
.demo:	tst.b	d1
	beq.s	.d2
	clr.b	MS_WST(a0)		; a game starts: the demo abandoned, the game's window opens
	bra	.idle
.d2:	bsr	.chg
	tst.b	hal_dstep(pc)		; the demo's step loop ran inside (hal.s:402-408): MS_WP := $ff
	beq.s	.d3
	st	MS_WP(a0)
.d3:	btst	#1,d3
	beq	.x
	clr.b	MS_WST(a0)
	tst.b	MS_WP(a0)
	beq	.x			; no step loop inside (a song and a $00 outside the demo): no record
	moveq	#0,d2			; record 0
	moveq	#3,d1			; end: the $00
	bra.s	.close
.game:	bsr	.chg
	tst.b	d1
	bne.s	.g2
	clr.b	MS_WST(a0)
	moveq	#1,d1			; end: the players byte 0 / $FF
	bra.s	.gc
.g2:	or.b	d0,MS_WP(a0)		; only a game's bytes (not the $FF at its end)
	tst.b	KEY_PAUSE
	beq	.x
	move.b	#3,MS_WST(a0)
	moveq	#2,d1			; end: the pause key
.gc:	moveq	#1,d2
	btst	#1,MS_WP(a0)
	beq.s	.close
	moveq	#2,d2
.close:	move.b	d2,MS_HK(a0)		; s5m3: the histogram's record + 1, its bins kept
	addq.b	#1,MS_HK(a0)
	move.l	MS_HN(a0),MS_HL(a0)
	move.l	MS_HN+4(a0),MS_HL+4(a0)
	mulu.w	#MR_SIZE,d2
	lea	MS_REC(a0,d2.w),a1
	ifd	CEIL
	bsr	.now			; c7b3: .now moved past the cost clears
	else
	bsr.s	.now
	endc
	lea	-20(a1),a1
	lea	MS_WS(a0),a2
	moveq	#4,d0
.s:	move.l	(a2)+,d2
	sub.l	d2,(a1)+
	dbf	d0,.s
	move.w	MS_WMAX(a0),(a1)+
	move.b	MS_WMODE(a0),(a1)+
	move.b	MS_WBURN(a0),(a1)+
	addq.w	#1,(a1)+
	move.b	d1,(a1)
	ifd	CEIL
	move.b	MS_WCEIL(a0),1(a1)	; c7b1: MR_CEIL (a1 = MR_END)
	moveq	#0,d2			; c7b3: the record (MS_HK = record + 1) x MC_SIZE
	move.b	MS_HK(a0),d2
	subq.w	#1,d2
	mulu.w	#MC_SIZE,d2
	lea	MS_CR(a0,d2.w),a1
	movem.l	MS_FES(a0),d0-d3/a2	; (d0-d3/a2 restored at .x)
	movem.l	d0-d3/a2,(a1)
	endc
	bra.s	.x
.idle:	tst.b	d1
	beq.s	.i2
	tst.b	KEY_PAUSE
	bne.s	.x
	move.b	#1,MS_WST(a0)
	bsr.s	.open
	move.b	d0,MS_WP(a0)
	bra.s	.x
.i2:	btst	#0,d3
	beq.s	.x
	move.b	#2,MS_WST(a0)
	bsr.s	.open
.x:	movem.l	(sp)+,d0-d3/a0-a2
	rts
.open:	lea	MS_WS(a0),a1
	bsr.s	.now
	clr.w	MS_WMAX(a0)
	clr.b	MS_WP(a0)
	clr.l	MS_HN(a0)		; s5m3: the histogram from 0
	clr.l	MS_HN+4(a0)
	move.b	MS_CUR(a0),MS_WMODE(a0)
	move.b	SND_BRN+BR_PCT+1,MS_WBURN(a0)
	ifd	CEIL
	clr.l	MS_FES(a0)		; c7b3: the costs from 0
	clr.l	MS_FEN(a0)
	clr.l	MS_BLS(a0)
	clr.l	MS_LGS(a0)
	clr.l	MS_LGN(a0)
	endc
	rts
.now:	move.l	STATUS+ST_FRAMES,(a1)+
	move.l	MAP_R_EXPORT+EX_COMMITS,(a1)+
	move.l	SND_BLK+SB_TICKS,(a1)+
	move.l	MS_TSUM(a0),(a1)+
	move.l	SND_BLK+SB_MISSED,(a1)+
	rts
.chg:	move.b	MS_WMODE(a0),d2		; mode / burn changed inside: bit 7
	and.b	#$7f,d2
	cmp.b	MS_CUR(a0),d2
	beq.s	.c1
	bset	#7,MS_WMODE(a0)
.c1:	move.b	MS_WBURN(a0),d2
	and.b	#$7f,d2
	cmp.b	SND_BRN+BR_PCT+1,d2
	beq.s	.c2
	bset	#7,MS_WBURN(a0)
.c2:	rts

; s5m3: the SOUND page's MEASURE / BURN rows (hal.s, measuring build): shadow bytes RD_BASE+RD_MM / RD_MB
; (opt_tb value lines). snd_mps (opt_draw): MS_MODE, BR_PCT -> the shadows (BURN: its index in snd_mbt, 0 if
; none); snd_mpw (.sv, after a change): the shadows -> MS_MODE .w, BR_PCT .w at once. Preserve all.
snd_mps:
	movem.l	d0-d1,-(sp)
	move.b	MS_BLK+MS_MODE+1,d0
	and.b	#3,d0
	move.b	d0,RD_BASE+RD_MM
	moveq	#3,d0
.l:	move.b	snd_mbt(pc,d0.w),d1
	cmp.b	SND_BRN+BR_PCT+1,d1
	dbeq	d0,.l
	beq.s	.s
	moveq	#0,d0
.s:	move.b	d0,RD_BASE+RD_MB
	ifd	CEIL
	move.b	MS_BLK+MS_CEIL+1,RD_BASE+RD_MC	; c7b1: CEIL's shadow
	endc
	movem.l	(sp)+,d0-d1
	rts
snd_mpw:
	move.l	d0,-(sp)
	moveq	#0,d0
	move.b	RD_BASE+RD_MM,d0
	move.w	d0,MS_BLK+MS_MODE
	move.b	RD_BASE+RD_MB,d0
	move.b	snd_mbt(pc,d0.w),d0
	move.w	d0,SND_BRN+BR_PCT
	ifd	CEIL
	move.b	RD_BASE+RD_MC,d0	; c7b1: CEIL's shadow -> MS_CEIL .w
	move.w	d0,MS_BLK+MS_CEIL	; (d0's high byte 0: BR_PCT's value <= 20)
	endc
	move.l	(sp)+,d0
	rts
snd_mbt:	dc.b	0,5,10,20		; BURN's values (%)

; s5m3: snd_mfg (hal.s opt_draw, RD_PG 3, after its clear; computed here, never in play): the FIGURES page,
; small font, colour 1, rows of 16 px from MF_Y: a header; DEMO / 1P / 2P: r/s (renders x 50 / frames), the mean
; tick as % of the time (E sum x 50 / 709,379 / frames: x 16 / frames x 3,125 / 70,938), the worst as % of a
; tick (SND_TB), the mode S T O X and the burn % (+ = changed inside), frames (all truncated); the histogram's
; header; the last record's renders that took 1 / 2 / 3 / 4+ frames (its name; NONE before one). a2 / a5 kept; d0-d7/a0-a1 free.
	ifd	CEIL
MF_X		= 32			; c7b4 (F2): the 38-column row fits (40 cut FRAMES); CEILING's labels show at x 32
	else
MF_X		= 40			; EST. the visible field starts near x 32 (the OPTIONS heading's centre $BE)
	endc
MF_Y		= $40
snd_mfg:
	move.l	a3,-(sp)
	lea	-44(sp),sp		; a row: 43 characters and the 0
	move.w	#OPT_ENT,d2
	moveq	#MF_Y,d7
	ifd	CEIL
	lea	snd_mfc(pc),a0		; c7b3: the header with C
	else
	lea	snd_mfh(pc),a0
	endc
	bsr	.tx
	moveq	#0,d6
	lea	MS_BLK+MS_REC,a3
.r:	lea	44(sp),a1
	clr.b	-(a1)
	move.l	MR_FRAMES(a3),d1
	beq	.nm			; none yet: the name only
	move.l	d1,d0
	ifd	CEIL
	moveq	#6,d4			; c7b3: 6 wide (the C column)
	else
	moveq	#7,d4
	endc
	moveq	#0,d5
	bsr	snd_mfd			; frames
	move.b	MR_BURN(a3),d0
	bsr	.fl
	moveq	#3,d4
	moveq	#0,d5
	bsr	snd_mfd			; burn %
	ifd	CEIL
	move.b	MR_CEIL(a3),d0		; c7b3: the CEIL value (digit 0-4), + changed inside
	bsr	.fl
	lea	snd_mcl(pc),a0
	move.b	(a0,d0.w),-(a1)
	endc
	move.b	MR_MODE(a3),d0
	bsr	.fl
	move.b	snd_mml(pc,d0.w),-(a1)	; mode
	move.b	#' ',-(a1)
	moveq	#0,d0
	move.w	MR_WORST(a3),d0
	mulu.l	#10000,d0
	divu.l	#SND_TB,d0
	moveq	#7,d4
	moveq	#2,d5
	bsr	snd_mfd			; worst, % of a tick
	move.l	MR_TSUM(a3),d0
	lsl.l	#4,d0
	divu.l	d1,d0
	mulu.l	#3125,d0
	divu.l	#70938,d0
	moveq	#6,d4
	moveq	#2,d5
	bsr	snd_mfd			; mean, % of the time
	move.l	MR_RENDERS(a3),d0
	mulu.l	#5000,d0
	divu.l	d1,d0
	moveq	#6,d4
	moveq	#2,d5
	bsr	snd_mfd			; r/s
.nm:	move.w	d6,d0
	lsl.w	#2,d0
	move.l	snd_mnm+4(pc,d0.w),-(a1)
	move.l	a1,a0
	bsr	.tx
	lea	MR_SIZE(a3),a3
	addq.w	#1,d6
	cmp.w	#3,d6
	bcs	.r
	lea	snd_mfi(pc),a0		; the histogram
	bsr	.tx
	lea	44(sp),a1
	clr.b	-(a1)
	lea	MS_BLK+MS_HL+8,a3
	moveq	#3,d6
.h:	moveq	#0,d0
	move.w	-(a3),d0
	moveq	#6,d4
	moveq	#0,d5
	bsr	snd_mfd
	dbf	d6,.h
	moveq	#0,d0
	move.b	MS_BLK+MS_HK,d0
	lsl.w	#2,d0
	move.l	snd_mnm(pc,d0.w),-(a1)
	move.l	a1,a0
	bsr	.tx
	lea	44(sp),sp
	move.l	(sp)+,a3
	rts
.fl:	moveq	#' ',d3			; d0.b: bit 7 -> '+' (the font has no '*' / '%'); d0.l := bits 0-6
	tst.b	d0
	bpl.s	.f1
	moveq	#'+',d3
.f1:	move.b	d3,-(a1)
	and.l	#$7f,d0
	rts
.tx:	moveq	#MF_X,d0
	move.w	d7,d1
	moveq	#1,d3
	add.w	#16,d7
	bra	opt_tx
	ifd	CEIL
; c7b3: snd_mcg (hal.s opt_draw, RD_PG 4, after its clear): the CEILING page, transposed: a column per record
; (DEMO 1P 2P, large font $2a step 16, 5 characters), a row per figure (small-font label): CEIL letter (+ changed
; inside), R/S (renders x 50 / frames), RNDS (MS_FEN), k CCK a render x.x: FE K, BL K (sum / MS_FEN / 100), LG K
; (a tick, sum / MS_LGN / 100), % of the time x.x: FE T, BL T, LG T (sum / frames x 1000 / CCK_FRAME). a2 / a5 kept.
MC_X		= 32			; labels (4 small characters)
MC_VX		= 68			; the first column; MC_VW apart
MC_VW		= 92
MC_Y		= $30
MC_DY		= 18
snd_mcg:
	move.l	a3,-(sp)
	lea	-12(sp),sp		; a value: 11 characters and the 0
	move.w	#OPT_ENT,d2
	moveq	#MC_Y,d7
	moveq	#0,d6			; the row
.row:	move.w	d6,d0
	mulu.w	#5,d0
	lea	snd_mcr(pc),a0
	add.w	d0,a0
	moveq	#MC_X,d0
	move.w	d7,d1
	moveq	#1,d3
	bsr	opt_tx
	lea	MS_BLK+MS_REC,a3
.col:	bsr	.val
	move.w	d7,d1
	moveq	#1,d3
	moveq	#16,d4
	moveq	#$2a,d5
	bsr	opt_tl
	lea	MR_SIZE(a3),a3
	cmp.l	#MS_BLK+MS_REC+3*MR_SIZE,a3
	bcs	.col
	add.w	#MC_DY,d7
	addq.w	#1,d6
	cmp.w	#10,d6
	bcs	.row
	lea	12(sp),sp
	move.l	(sp)+,a3
	rts
.cn:	move.l	a3,d0			; d0.w = the record's column
	sub.l	#MS_BLK+MS_REC,d0
	divu.w	#MR_SIZE,d0
	rts
.val:	lea	16(sp),a1		; (d6 the row, a3 the record) -> a0 the string, d0 its x; d1/d3-d5 changed
	clr.b	-(a1)
	bsr	.cn
	mulu.w	#MC_SIZE,d0
	lea	MS_BLK+MS_CR,a0
	add.w	d0,a0			; a0 = the costs' record
	move.l	MR_FRAMES(a3),d1
	move.w	d6,d4
	beq	.nm
	tst.l	d1
	bne	.v1
	move.b	#'-',-(a1)		; none yet
	bra	.end
.v1:	subq.w	#1,d4
	bne	.v2
	move.b	MR_CEIL(a3),d0		; CEIL
	moveq	#' ',d3
	bclr	#7,d0
	beq	.c1
	moveq	#'+',d3
.c1:	move.b	d3,-(a1)
	and.w	#7,d0
	lea	snd_mcl(pc),a0
	move.b	(a0,d0.w),-(a1)
	bra	.end
.v2:	subq.w	#1,d4
	bne	.v3
	move.l	MR_RENDERS(a3),d0	; R/S
	mulu.l	#5000,d0
	divu.l	d1,d0
	moveq	#2,d5
	bra	.out
.v3:	subq.w	#1,d4
	bne	.v4
	move.l	MS_FEN-MS_FES(a0),d0	; RNDS
	moveq	#0,d5
	bra	.out
.v4:	subq.w	#1,d4			; 0-5: FE C, BL C, LG C, FE T, BL T, LG T
	move.b	.tn(pc,d4.w),d3
	ext.w	d3
	move.l	(a0,d3.w),d0		; the sum
	moveq	#1,d5
	cmp.w	#3,d4
	bcc	.pc
	move.b	.td(pc,d4.w),d3
	ext.w	d3
	move.l	(a0,d3.w),d1		; the count
	tst.l	d1
	beq	.out			; (d0 = 0 then)
	divu.l	d1,d0
	divu.l	#100,d0			; k CCK x.x
	bra	.out
.pc:	divu.l	d1,d0			; % of the time x 10
	mulu.l	#1000,d0
	divu.l	#CCK_FRAME,d0
.out:	moveq	#5,d4
	bsr	snd_mfd
	bra	.end
.tn:	dc.b	0,8,12,0,8,12		; MS_FES MS_BLS MS_LGS - MS_FES
.td:	dc.b	4,4,16			; MS_FEN MS_FEN MS_LGN - MS_FES
	even
.nm:	bsr	.cn			; the record's name
	addq.w	#1,d0
	lsl.w	#2,d0
	lea	snd_mnm(pc),a0
	move.l	(a0,d0.w),-(a1)
.end:	move.l	a1,a0
	bsr	.cn
	mulu.w	#MC_VW,d0
	add.w	#MC_VX,d0
	rts
	ifd	CEIL_WT			; (m11h1: MS_BLS holds the wait W, r_main.s r_wtcl)
snd_mcr:	dc.b	"    ",0,"CEIL",0,"R/S ",0,"RNDS",0,"FE K",0,"WT K",0,"LG K",0,"FE T",0,"WT T",0,"LG T",0
	else
snd_mcr:	dc.b	"    ",0,"CEIL",0,"R/S ",0,"RNDS",0,"FE K",0,"BL K",0,"LG K",0,"FE T",0,"BL T",0,"LG T",0
	endc
	even
	endc
; snd_mfd: d0.l unsigned, d4.w the width, d5.w the decimals: right-aligned into the field ending at a1 (written
; backwards; a1 = its start after). d0 / d3-d5 changed.
snd_mfd:
.d:	divul.l	#10,d3:d0
	add.b	#'0',d3
	move.b	d3,-(a1)
	subq.w	#1,d4
	subq.w	#1,d5
	bne.s	.p
	move.b	#'.',-(a1)
	subq.w	#1,d4
.p:	tst.l	d0
	bne.s	.d
	tst.w	d5
	bpl.s	.d
.s:	subq.w	#1,d4
	bmi.s	.x
	move.b	#' ',-(a1)
	bra.s	.s
.x:	rts
snd_mml:	dc.b	"STOX"			; the modes' letters: SOUND TICK OFF STORM
snd_mnm:	dc.b	"NONEDEMO1P  2P  "
snd_mfh:	dc.b	"       R/S  MEAN  WORST M   B  FRAMES",0	; 37 columns
snd_mfi:	dc.b	"LAST    1F    2F    3F   4F+",0
	ifd	CEIL
snd_mfc:	dc.b	"       R/S  MEAN  WORST M C   B FRAMES",0	; c7b3: 38 columns
snd_mcl:	dc.b	"01234???"		; c7b3: CEIL's values (OFF LOGIC NOSPR NOBG NOBLIT): digits, the fonts' O = 0
	endc
	even
