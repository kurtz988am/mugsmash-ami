; snd.s: M5's sound engine (docs/m5-design.md 10; phase B, B3). Playable build only (SND = 1,
; m2api.i): hal.s includes it; r_lev6 (r_main.s) enters snd_tick on CIA-B timer B (SND_TB counts,
; 99.88 Hz, started by r_init).
;
; State: a chip-RAM block in both profiles (the latch page, free past its registers at +0..+7), not
; HAL data: the fast profile's relocation table (fast_reloc, 640 b fixed by m2.py, 628 used by M4)
; has no room for absolute references to the HAL, and a dump shows the block. SND_BLK the counters,
; the flags and the queue; SND_LOG the command log.

	ifnd	SND_BLK
SND_BLK		= MAP_ARC_LATCH+$10
	endc
SB_TICKS	= 0			; .l ticks served (the engine ran)
SB_MISSED	= 4			; .l ticks that found the engine busy (counted only)
SB_F0		= 8			; .l ST_FRAMES at the first tick (the rate: SB_TICKS / frames since)
SB_QDROP	= 12			; .l bytes the full queue dropped (never expected)
SB_BUSY		= 16			; .b $ff while the engine runs
SB_ICR		= 17			; .b r_lev6: the CIAB_ICR byte it read (bit 1: timer B)
SB_QW		= 18			; .b the queue's next slot to write
SB_QR		= 19			; .b next slot to read (empty: QR = QW)
SB_Q		= 20			; SND_QN bytes: the command queue (one writer, one reader)
SND_QN		= 16			; (m5-design 10.4)
SB_NSIL		= SB_Q+SND_QN		; .w snd_silence runs (the reset's, then every command $00)
SB_DMAR		= SB_NSIL+2		; .w DMACONR after the last silence (bits 0-3 must read 0)
SB_ADKR		= SB_NSIL+4		; .w ADKCONR after it (bits 0-7 must read 0)
SB_CH		= SB_NSIL+8		; b3e: 2 channel records, AUD2 then AUD3 (CH_*)
SB_ZERO		= SB_CH+2*CH_SIZE	; .l 0: the 2-byte silent loop (chip RAM)
	ifd	SND_SET
SB_DOFF		= SB_ZERO+4		; .b B4: channels whose DMA goes off at the next tick (a stop: VOL 0 now)
SB_D00		= SB_ZERO+5		; .b $ff: they are $00's: DMACONR into SB_DMAR then
	ifd	SND_DIAG
SB_DT0		= SB_ZERO+8		; .w SND_DIAG: CIA-B timer B's count at the engine's start
SB_DMAX		= SB_ZERO+10		; .w the engine's worst E clocks per tick
SB_DSUM		= SB_ZERO+12		; .l the E clocks summed (mean = SB_DSUM / SB_DN)
SB_DN		= SB_ZERO+16		; .l the ticks measured
SB_SIZE		= SB_ZERO+20
	else
SB_SIZE		= SB_ZERO+8
	endc
	else
SB_SIZE		= SB_ZERO+4
	endc
CH_OWN		= 0			; .b the command that owns the channel (0 = free)
CH_ST		= 1			; .b 0 idle, 1 start pending (DMA went off), 2 started (silent loop due), 3 playing
CH_LEFT		= 2			; .w ticks left (the countdown)
CH_PTR		= 4			; .l the phrase
CH_LEN		= 8			; .w its words
CH_PER		= 10			; .w its period
CH_DMA		= 12			; .b $ff: the channel's DMA is on (a phrase or the silent loop)
CH_SIZE		= 16
SND_PPT		= 35510			; Paula clocks per tick: 3,546,895 x SND_TB / 709,379 (PAL)
	ifnd	SND_LOG
SND_LOG		= MAP_ARC_LATCH+$100	; the command log (formats.md "command log"): 8 + 4 SND_LOG_N bytes
	endc
	ifnd	SND_LOG_N
SND_LOG_N	= 256			; entries, a power of two (at most 512 in the latch page)
	endc
	ifgt	SND_LOG+8+4*SND_LOG_N-(MAP_ARC_LATCH+$1000)
	fail	"snd.s: the command log runs past the latch page"
	endc
; s4c1 (B5): the capture's counters (formats.md "capture counters", proposal), past the note log's end (+$E08):
; +0 'CC', +2 .w sites in the table (0 under A3'), +4 .w patched, +6 .w mismatched (left alone), +8 .l captured
; (into the queue), +12 .l muted (stored through the pointer), +16 .l captured words with a non-zero high byte,
; +20 .w the most commands drained in one tick, +22 .w this tick's (scratch), +24 .w 1 = A3 (hooks), 0 = A3',
; +26 .w 0, +28 12 b the mismatched sites' bitmap (bit i of byte i/8), +40 .w per site (saturating), table order.
	ifnd	SND_CC
SND_CC		= MAP_ARC_LATCH+$e08
	endc
CC_NS		= 2
CC_PAT		= 4
CC_MIS		= 6
CC_CAP		= 8
CC_MUTE		= 12
CC_HI		= 16
CC_DMAX		= 20
CC_DCUR		= 22
CC_MODE		= 24
CC_MAP		= 28
CC_SITE		= 40
CC_SIZE		= CC_SITE+2*96
	ifgt	SND_CC+CC_SIZE-(MAP_ARC_LATCH+$1000)
	fail	"snd.s: the capture counters run past the latch page"
	endc
; s4m1 (B6): the SOUND page's settings as the engine took them (snd_lvl), past the counters
SND_LV		= SND_CC+CC_SIZE
SL_ML		= 0			; .w MUSIC's level taken (0 OFF, 1-4; snd_keyon: PVOL x L / 4)
SL_EV		= 2			; .w the phrases' VOL: 16 x EFFECTS (0 = OFF; 64 = the set's own)
SL_MS		= 4			; .b the song kept while MUSIC is OFF (0 none)
SL_FL		= 5			; .b FILTER as last written to CIA-A PRA bit 1: $ff OFF, $fe ON (0 = not yet)
SL_PZ		= 6			; .b s4m2: $ff = the HAL's pause seen (AUDxVOL 0 written, the tick held)
SL_SIZE		= 8
	ifgt	SND_LV+SL_SIZE-(MAP_ARC_LATCH+$1000)
	fail	"snd.s: SND_LV runs past the latch page"
	endc
	ifd	SND_MEAS
	ifnd	SND_BURN
SND_BURN	= 0			; s5m2 (B7): the measuring flag carries the burn, off until the run-time word
	endc
	endc
	ifd	SND_BURN
; s5m1 (B7, T4 (i)): the burn's block (sndburn.s), past SND_LV
SND_BRN		= SND_LV+SL_SIZE
BR_PCT		= 0			; .w run-time: the burn in percent of a frame (snd_reset: SND_BURN; 0 off)
BR_LAST		= 2			; .w the last tick's burned E clocks (measured on timer B)
BR_SUM		= 4			; .l E clocks burned, summed
BR_N		= 8			; .l ticks that burned
BR_SIZE		= 12
BR_E1		= 71			; E clocks a tick per 1 % of a frame (7,102 / 100)
	ifgt	SND_BRN+BR_SIZE-(MAP_ARC_LATCH+$1000)
	fail	"snd.s: SND_BRN runs past the latch page"
	endc
	endc
	ifd	SND_MEAS
; s5m2 (B7, m5-design 13.4): the measuring block (sndmeas.s), past SND_BRN (the latch page's free rest)
MS_BLK		= SND_BRN+BR_SIZE	; $140F04
MS_MODE		= 0			; .w run-time: 0 SOUND, 1 TICK, 2 OFF, 3 STORM (snd_reset: 0)
MS_CUR		= 2			; .b the mode in force (the tick's)
MS_KS		= 3			; .b the song kept while TICK / OFF (0 none)
MS_SC		= 4			; .b STORM: ticks to the next effect
MS_SX		= 5			; .b STORM: the last effect sent
MS_T0		= 6			; .w timer B at snd_tick's entry
MS_SN		= 8			; .l STORM: effects sent
MS_ID		= 12			; .l 'MEAS' once snd_reset ran (the VERTB hook waits for it)
MS_TSUM		= 16			; .l the whole tick's E clocks (snd_tick's entry to exit, burn included), summed
MS_TN		= 20			; .l the ticks measured (TICK's included; OFF has none)
MS_TMAX		= 24			; .w the worst
MS_TLAST	= 26			; .w the last
; s5m2b: the measuring windows (sndmeas.s snd_mwin, every frame): the open one's state, its start
; snapshot, and three records (demo, 1P, 2P: the last window of each kind) at MS_REC
MS_WMAX		= 28			; .w the worst tick since the window opened (snd_mt1)
MS_WST		= 30			; .b 0 none (armed), 1 a game's open, 2 the demo's open, 3 closed by pause
MS_WSEEN	= 31			; .b snd_put: bit 0 a song command ($01-$1F), bit 1 the $00 (cleared each frame)
MS_WP		= 32			; .b the players bytes OR-ed while a game's window is open (bit 1: 2P)
MS_WMODE	= 33			; .b MS_CUR at the start; bit 7: changed inside
MS_WBURN	= 34			; .b BR_PCT at the start; bit 7: changed inside
MS_WS		= 36			; 5 .l at the start: ST_FRAMES, EX_COMMITS, SB_TICKS, MS_TSUM, SB_MISSED
MS_REC		= 56			; 3 records of MR_SIZE: 0 demo ($140F3C), 1 1P ($140F58), 2 2P ($140F74)
MR_FRAMES	= 0			; .l frames (ST_FRAMES delta)
MR_RENDERS	= 4			; .l renders (EX_COMMITS delta)
MR_TICKS	= 8			; .l ticks (SB_TICKS delta)
MR_TSUM		= 12			; .l the whole ticks' E clocks (MS_TSUM delta)
MR_MISSED	= 16			; .l missed ticks (SB_MISSED delta)
MR_WORST	= 20			; .w the worst tick (E)
MR_MODE		= 22			; .b mode at the start (bit 7: changed inside)
MR_BURN		= 23			; .b burn % at the start (bit 7: changed inside)
MR_COUNT	= 24			; .w windows closed into this record
MR_END		= 26			; .b what closed it: 1 players byte 0 / $FF, 2 the pause key, 3 the demo's $00
MR_SIZE		= 28
MS_SIZE		= MS_REC+3*MR_SIZE	; 140
MS_SPER		= 31			; STORM: an effect every 31 ticks (99.88 / 31 = 3.22 a second)
	ifgt	MS_BLK+MS_SIZE-(MAP_ARC_LATCH+$1000)
	fail	"snd.s: MS_BLK runs past the latch page"
	endc
	ifnd	SND_SET
	fail	"snd.s: SND_MEAS needs SND_SET"
	endc
	endc
	ifd	SND_PROF
; s3d6 SND_PROF (a diagnosis build; needs SND_SET and SND_DIAG): the engine's E clocks per section and
; tick (CIA-B timer B) in a ring of 4 tick records: +0 SB_TICKS.w, +2 MP_T.w (at the tick's end),
; +4 10 sections .w (E clocks), +24 10 charge counts .b, +34 MP_SONG, +35 MP_NL. Sections: 0 the
; null probe pair (calibration), 1 drain, 2 lines, 3 alloc, 4 vregs, 5 vfx, 6 nlog, 7 fx, 8 gates,
; 9 rest (s3o7d: snd_keyon's work charged to 9 too: the alloc split; 3 = snd_place's). PF_ST: the state, 16 bytes before the note log (s3o7c: the globals left for snd_ps).
	ifnd	SND_DIAG
	fail	"snd.s: SND_PROF needs SND_DIAG"
	endc
PF_REC		= MAP_ARC_LATCH+$70
PF_RSZ		= 36
	ifgt	SND_BLK+SB_SIZE-PF_REC
	fail	"snd.s: SND_PROF's records overlap SND_BLK"
	endc
	ifgt	PF_REC+4*PF_RSZ-SND_LOG
	fail	"snd.s: SND_PROF's records overlap the command log"
	endc
PF_ST		= MAP_ARC_LATCH+$5f0
PF_LAST		= PF_ST			; .w the last stamp
PF_CUR		= PF_ST+2		; .b the section the time goes to
PF_SP		= PF_ST+3		; .b the section stack's depth
PF_IDX		= PF_ST+4		; .b the ring's record
PF_ON		= PF_ST+5		; .b $ff inside a tick
PF_STK		= PF_ST+6		; 6 .b the section stack
PF_PTR		= PF_ST+12		; .l the record
PFIN	macro				; PFIN n: section n from here (preserves all, the CCR too)
	pea	(\1).w
	bsr	snd_pfin
	addq.l	#4,sp
	endm
PFOUT	macro				; PFOUT: back to the section before
	bsr	snd_pfout
	endm
	endc
SND_CELL	= ARC_LATCH+2		; the latch cell ($140002): A5+$16C points here unless muted (code-map 7.6)
SND_MARK	= $ff00			; "nothing new": every latch write has high byte 0 (m5f1 6)
	M2_EQU	ADKCON,$09e
	M2_EQU	ADKCONR,$010
	M2_EQU	AUD0VOL,$0a8		; AUDnVOL = AUD0VOL + $10 n
	M2_EQU	AUD0LC,$0a0		; AUDnLC, +4 LEN, +6 PER, +8 VOL

; snd_reset: hal_restart (hal.s, after the latch registers' clear; r_init starts timer B after it):
; Paula silent, the cell's marker, the block (queue empty, counters, flags), the log's header and
; entries. Preserves all.
snd_reset:
	movem.l	d0/a0/a5,-(sp)
	move.w	#SND_MARK,SND_CELL	; the clear left $0000 there: command $00
	lea	SND_BLK,a0
	moveq	#SB_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	clr.l	SND_LV			; s4m1: the levels taken at the first tick (snd_lvl)
	clr.l	SND_LV+4
	ifd	SND_BURN
	move.w	#SND_BURN,SND_BRN+BR_PCT	; s5m1: the burn (sndburn.s)
	clr.w	SND_BRN+BR_LAST
	clr.l	SND_BRN+BR_SUM
	clr.l	SND_BRN+BR_N
	endc
	ifd	SND_MEAS
	bsr	snd_mrs			; s5m2: the measuring block (sndmeas.s)
	endc
	ifd	SND_PROF
	lea	PF_REC,a0		; s3d6: the records and the state (the latch page held garbage)
	moveq	#PF_RSZ-1,d0		; 4 x PF_RSZ bytes
.pc:	clr.l	(a0)+
	dbf	d0,.pc
	lea	PF_ST,a0
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	endc
	bsr	snd_silence
	bset	#1,$bfe001		; CIA-A PRA bit 1: the LED filter off (HRM)
	ifd	SND_SET
	ifd	BANK
	move.l	STATUS+ST_FBASE,a5	; deferred 239: a bank build's player state in the bank area (load.s BA_PST)
	add.l	#FAST_BLOCK-FAST_HAL+BA_PST,a5
	else
	lea	snd_pse(pc),a5		; s3o7c: the player's state (snd_preset; sndplay.s snd_pse)
	add.l	#hal_resident_end-snd_pse,a5
	endc
	lea	SND_SET,a0
	cmp.w	#2,4(a0)
	bne.s	.led			; set v2: the extension's flags, bit 0 = the LED filter's default on
	add.w	30(a0),a0
	btst	#0,5(a0)
	beq.s	.led
	bclr	#1,$bfe001
.led:	bsr	snd_preset		; B4: the player stopped, the note log's header (sndplay.s)
	endc
	lea	SND_CC,a0		; s4c1: the capture counters (hal_cappatch fills +4, +6, +28 after)
	moveq	#CC_SIZE/4-1,d0
.cc:	clr.l	(a0)+
	dbf	d0,.cc
	move.w	#'CC',SND_CC
	ifnd	SND_CAP_A3P
	move.w	#SND_NCAP,SND_CC+CC_NS
	move.w	#1,SND_CC+CC_MODE
	endc
	lea	SND_LOG,a0
	move.l	#('CL'<<16)|SND_LOG_N,(a0)+
	clr.l	(a0)+			; write index, count
	move.w	#SND_LOG_N-1,d0
.l:	clr.l	(a0)+
	dbf	d0,.l
	movem.l	(sp)+,d0/a0/a5
	rts

; snd_silence: AUDxVOL 0, the audio DMA bits off, ADKCON's modulation bits off (m5-design 10.4).
; Command $00 (sound.md 3.2: the full reset) and snd_reset. Preserves all.
snd_cmd0:
	ifd	SND_SET
	clr.b	SND_LV+SL_MS		; s4m1: no song kept for MUSIC ON
	bsr	snd_mstop		; B4: the music stops (sndplay.s)
	movem.l	d0/a0,-(sp)		; b3e: the channel records free (the silence turns their DMA off)
	lea	SND_BLK+SB_CH,a0
	moveq	#2*CH_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	CUSTOM,a0		; B4 (s3p1 1c): VOL 0 now, DMA off at the next tick (snd_doff)
	clr.w	AUD0VOL(a0)
	clr.w	AUD0VOL+$10(a0)
	clr.w	AUD0VOL+$20(a0)
	clr.w	AUD0VOL+$30(a0)
	move.w	#$00ff,ADKCON(a0)
	move.w	ADKCONR(a0),SND_BLK+SB_ADKR
	or.b	#$0f,SND_BLK+SB_DOFF
	st	SND_BLK+SB_D00		; SB_DMAR then
	addq.w	#1,SND_BLK+SB_NSIL
	movem.l	(sp)+,d0/a0
	rts
	endc
snd_silence:
	move.l	a0,-(sp)
	lea	CUSTOM,a0
	move.w	#0,AUD0VOL(a0)		; s3: the volumes first: DMA off holds the last
	move.w	#0,AUD0VOL+$10(a0)	; sample's level (p3e: a DC level after $00)
	move.w	#0,AUD0VOL+$20(a0)
	move.w	#0,AUD0VOL+$30(a0)
	move.w	#$000f,DMACON(a0)
	move.w	#$00ff,ADKCON(a0)
	addq.w	#1,SND_BLK+SB_NSIL
	move.w	DMACONR(a0),SND_BLK+SB_DMAR
	move.w	ADKCONR(a0),SND_BLK+SB_ADKR
	move.l	(sp)+,a0
	rts

; snd_tick: r_lev6 jumps here at IPL 6, every register as interrupted, the exception frame on the
; stack (it nests on the interrupted stack: frame + 24 bytes). A tick that finds SB_BUSY set only
; counts itself. Otherwise: SB_BUSY set, the mask lowered to level 4 (the deadline at level 6 may
; interrupt the engine; VERTB waits), the tick counted, the engine, SB_BUSY cleared.
snd_tick:
	tst.b	SND_BLK+SB_BUSY
	bne	.miss			; s3o7c: .w (the a5 set-up)
	ifd	SND_MEAS
	bsr	snd_mt0			; s5m2: timer B at the entry (sndmeas.s)
	endc
	st	SND_BLK+SB_BUSY
	move.w	#$2400,sr
	tst.l	SND_BLK+SB_TICKS
	bne.s	.n1
	move.l	STATUS+ST_FRAMES,SND_BLK+SB_F0
.n1:	addq.l	#1,SND_BLK+SB_TICKS
	movem.l	d0-d2/a0-a1/a5,-(sp)
	ifd	SND_SET
	ifd	BANK
	move.l	STATUS+ST_FBASE,a5	; deferred 239: a bank build's player state in the bank area (load.s BA_PST)
	add.l	#FAST_BLOCK-FAST_HAL+BA_PST,a5
	else
	lea	snd_pse(pc),a5		; s3o7c: the player's state, past the resident part (sndplay.s snd_pse)
	add.l	#hal_resident_end-snd_pse,a5
	endc
	endc
	ifd	SND_MEAS
	bsr	snd_mtk			; s5m2: the mode (sndmeas.s): Z clear = TICK / OFF: no engine, no burn
	bne	.me
	endc
	ifd	SND_DIAG
	bsr	snd_dg			; B4 T4 (ii): the engine's E clocks (CIA-B timer B counts down)
	move.w	d0,SND_BLK+SB_DT0
	ifd	SND_PROF
	bsr	snd_pfs
	endc
	bsr	snd_engine
	ifd	SND_PROF
	bsr	snd_pfe
	endc
	bsr	snd_dg
	move.w	SND_BLK+SB_DT0,d1
	sub.w	d0,d1
	bpl.s	.d0
	add.w	#SND_TB,d1		; it reloaded meanwhile
.d0:	addq.l	#1,SND_BLK+SB_DN
	moveq	#0,d2
	move.w	d1,d2
	add.l	d2,SND_BLK+SB_DSUM
	cmp.w	SND_BLK+SB_DMAX,d1
	bls.s	.d1
	move.w	d1,SND_BLK+SB_DMAX
.d1:
	else
	bsr.s	snd_engine
	endc
	ifd	SND_BURN
	bsr	snd_brn			; s5m1 B7 T4 (i): the burn, after the engine (sndburn.s)
	endc
	ifd	SND_MEAS
.me:	bsr	snd_mt1			; s5m2: the whole tick's E clocks (sndmeas.s)
	endc
	movem.l	(sp)+,d0-d2/a0-a1/a5
	sf	SND_BLK+SB_BUSY
	rte
.miss:	addq.l	#1,SND_BLK+SB_MISSED
	rte

; snd_engine: one tick (IPL 4; d0-d2/a0-a1 free). A3' (m5-design 10.3): the cell's last write since
; the previous tick, then the marker (the game cannot write meanwhile: it runs below level 4); the
; queue drained into the command log; $00 = the full reset; the effects (B3 part 2) at .fx.
snd_engine:
	lea	SND_BLK,a0
	ifd	SND_SET
	bsr	snd_pause		; s4m2 (B6): the HAL's pause: Z clear = held (nothing stepped, the queue kept)
	bne	.held
	bsr	snd_doff		; B4: the DMA a stop turned off a tick ago (sndplay.s)
	bsr	snd_lvl			; s4m1 (B6): the SOUND page's settings
	ifd	SND_PROF
	PFIN	7
	endc
	bsr	snd_chan		; b3e: the channels' tick (pending starts, silent loops, countdowns)
	ifd	SND_PROF
	PFOUT
	PFIN	8
	endc
	tst.w	SND_LV+SL_ML
	beq.s	.g0			; s4m1: MUSIC OFF: the player not stepped
	bsr	snd_gates		; B4: the music's gates (sndplay.s)
.g0:
	ifd	SND_PROF
	PFOUT
	endc
	endc
	ifd	SND_PROF
	PFIN	1
	endc
	ifd	SND_CAP_A3P
	move.w	SND_CELL,d0		; A3' (a comparison build): the cell's last write
	cmp.w	#$00ff,d0
	bhi.s	.d1			; the marker: nothing new
	move.w	#SND_MARK,SND_CELL
	bsr	snd_put
.d1:
	endc				; A3 (s4c1, the default): the hooks fill the queue; the cell is not read
	clr.w	SND_CC+CC_DCUR
.drain:	moveq	#0,d1
	move.b	SB_QR(a0),d1
	cmp.b	SB_QW(a0),d1
	beq.s	.fx
	move.b	SB_Q(a0,d1.w),d0
	addq.b	#1,d1
	and.b	#SND_QN-1,d1
	move.b	d1,SB_QR(a0)
	addq.w	#1,SND_CC+CC_DCUR	; s4c1: the commands drained this tick
	move.w	SND_CC+CC_DCUR,d1
	cmp.w	SND_CC+CC_DMAX,d1
	bls.s	.dm
	move.w	d1,SND_CC+CC_DMAX
.dm:	bsr.s	snd_logc
	tst.b	d0
	beq.s	.c0
	ifd	SND_SET
	cmp.b	#$20,d0
	bhs.s	.cmd
	tst.w	SND_LV+SL_ML
	beq.s	.mk
	bsr	snd_song		; B4: songs $01-$1F (sndplay.s)
	bra.s	.drain
.mk:	move.b	d0,SND_LV+SL_MS		; s4m1: MUSIC OFF: the song kept (from its start at ON), no channel written
	bra.s	.drain
.cmd:	bsr	snd_cmd			; b3e: effects $20-$5F, stops $80 | n
	endc
	bra.s	.drain
.c0:	bsr	snd_cmd0
	bra.s	.drain
.fx:
	ifd	SND_MEAS
	bsr	snd_mst			; s5m2: STORM's effect, as the drain takes a queued one (sndmeas.s)
	endc
	ifd	SND_PROF
	PFOUT
	PFIN	2
	endc
	ifd	SND_SET
	tst.w	SND_LV+SL_ML
	bne	snd_lines		; B4: the lines' clocks and key-ons (sndplay.s); s4m1: not while MUSIC is OFF
	ifd	SND_PROF
	PFOUT
	endc
	endc
.held:	rts

; snd_put: d0.b into the queue, a0 = SND_BLK (the one writer: A3' here, A3's hook later). A full
; queue drops the new byte and counts it. Uses d1-d2.
snd_put:
	ifd	SND_MEAS
	bsr	snd_mcmd		; s5m2b: the windows' signals (sndmeas.s)
	move.b	MS_BLK+MS_CUR,d1	; s5m2: TICK / OFF: a song kept, the rest dropped (sndmeas.s)
	subq.b	#1,d1
	cmp.b	#1,d1
	bls	snd_mput
	endc
	moveq	#0,d1
	move.b	SB_QW(a0),d1
	move.b	d1,d2
	addq.b	#1,d2
	and.b	#SND_QN-1,d2
	cmp.b	SB_QR(a0),d2
	beq.s	.full
	move.b	d0,SB_Q(a0,d1.w)
	move.b	d2,SB_QW(a0)		; after the byte
	rts
.full:	addq.l	#1,SB_QDROP(a0)
	rts

; snd_logc: d0.b into the command log (formats.md): the entry (tick, command, flags 0), then the
; write index, then the count (saturating). Uses d1/a1, keeps a0.
snd_logc:
	move.l	a0,-(sp)
	lea	SND_LOG,a1
	move.w	4(a1),d1
	lea	8(a1,d1.w*4),a0
	move.w	SND_BLK+SB_TICKS+2,(a0)+
	move.b	d0,(a0)+
	clr.b	(a0)
	addq.w	#1,d1
	and.w	#SND_LOG_N-1,d1
	move.w	d1,4(a1)
	addq.w	#1,6(a1)
	bne.s	.x
	subq.w	#1,6(a1)
.x:	move.l	(sp)+,a0
	rts

	ifd	SND_SET
; snd_pause (s4m2, B6; snd_engine first; m5-design 12, 13.2 A8): the HAL's pause (hal.s KEY_PAUSE: P in a
; game). On: the four AUDxVOL 0 at the first paused tick (as a stop writes them), then every tick held: the
; player, the effects' countdowns, snd_doff and the queue untouched (a command waits in it); the song's start S
; (SND_NLOG+4) +1 per held tick, as SB_TICKS counts it (s5h1, L7: else every line is overdue). Off: the volumes
; the state gives, at once (snd_pvol); after a quit (Esc in pause: $1A8 = 0; hal.s clears KEY_PAUSE last)
; the $00 reset instead (snd_cmd0: silent, the player stopped; that tick held). Z set = the tick runs.
; Uses d0-d2/a1.
snd_pause:
	lea	SND_LV+SL_PZ,a1
	tst.b	KEY_PAUSE
	bne.s	.on
	tst.b	(a1)
	bne.s	.of
	rts				; Z set
.on:	tst.b	(a1)
	bne.s	.h
	st	(a1)
	lea	CUSTOM+AUD0VOL,a1
	clr.w	(a1)
	clr.w	$10(a1)
	clr.w	$20(a1)
	clr.w	$30(a1)
.h:	addq.l	#1,SND_NLOG+4		; s5h1 (L7): S follows the held tick: the song tick (SB_TICKS - S) stands still
	moveq	#1,d0			; Z clear: held
	rts
.of:	clr.b	(a1)
	tst.w	GAME_WRAM+$1a8
	beq	snd_cmd0		; the quit (returns Z clear: SB_NSIL counted)
; snd_pvol (the pause's end): each AUDxVOL as the state last wrote it: AUD2/3 with an effect (CH_OWN) started
; (CH_ST >= 2): SL_EV; else a music voice started (VC_ST >= 2): VC_VOL; else 0 (a pending start writes its own
; VOL; a stop's channel was freed; a keyed-off tail: 0). a5 = the player's state. Returns Z set; uses d0-d2/a1.
snd_pvol:
	movem.l	d3/a2-a3,-(sp)
	lea	CUSTOM+AUD0VOL,a2
	lea	SND_PL+MP_VC(a5),a3
	lea	SND_BLK+SB_CH-2*CH_SIZE,a1
	moveq	#0,d1
.c:	moveq	#0,d3
	cmp.w	#2,d1
	blo.s	.m
	tst.b	CH_OWN(a1)
	beq.s	.m
	cmp.b	#2,CH_ST(a1)
	blo.s	.w
	move.w	SND_LV+SL_EV,d3
	bra.s	.w
.m:	cmp.b	#2,VC_ST(a3)
	blo.s	.w
	move.w	VC_VOL(a3),d3
.w:	move.w	d3,(a2)
	lea	$10(a2),a2
	lea	VC_SIZE(a3),a3
	lea	CH_SIZE(a1),a1
	addq.w	#1,d1
	cmp.w	#4,d1
	blo.s	.c
	movem.l	(sp)+,d3/a2-a3
	rts
	endc

	ifnd	SND_CAP_A3P
; snd_hk* (s4c1, B5; m5-design 4 "A3 by a long call", 10.3 step 2): the send hooks. A patched site's jsr lands
; here (hal.s hal_cappatch, s4m2b: the form's hook directly): (sp) = the site + 6. Each takes the word, returns past the site's store, leaves A4 / A0 = A5+$16C as the load did, every other
; register as it was and the CCR as the store sets it (snd_cap's last instruction: N, Z of the word, V = C = 0,
; X kept; movem to registers, movea and addq to An keep it). Main loop only (IPL 0 since patch A2; no site in the vblank body).
snd_hkI4:				; load into a4 + move.w #imm,(a4): the immediate at the site + 6
	movem.l	d0-d2/a0-a1,-(sp)
	move.l	20(sp),a1
	move.w	(a1)+,d0
	move.l	a1,20(sp)
	move.l	$16c(a5),a0
	bsr.s	snd_cap
	movem.l	(sp)+,d0-d2/a0-a1
	move.l	$16c(a5),a4
	rts
snd_hkI0:				; the same into a0
	movem.l	d0-d2/a0-a1,-(sp)
	move.l	20(sp),a1
	move.w	(a1)+,d0
	move.l	a1,20(sp)
	move.l	$16c(a5),a0
	bsr.s	snd_cap
	movem.l	(sp)+,d0-d2/a0-a1
	move.l	$16c(a5),a0
	rts
snd_hkT0:				; load into a0 + move.w 0(a4,d1.l),(a0) (the scene's music, $001CF2, $002560)
	movem.l	d0-d2/a0-a1,-(sp)
	move.w	0(a4,d1.l),d0
	addq.l	#2,20(sp)		; past the store's extension word
	move.l	$16c(a5),a0
	bsr.s	snd_cap
	movem.l	(sp)+,d0-d2/a0-a1
	move.l	$16c(a5),a0
	rts
snd_hkDT:				; $0050C8 move.w -12(a6),cell.l (the test mode's Sound Test)
	movem.l	d0-d2/a0-a1,-(sp)
	move.w	-12(a6),d0
snd_hkd:
	addq.l	#2,20(sp)		; past the cell address's low word
	lea	SND_CELL,a0
	bsr.s	snd_cap
	movem.l	(sp)+,d0-d2/a0-a1
	rts
; snd_cap: d0.w the word, a0 = where the game stores it (A5+$16C, or the cell), 24(sp) = the site + 8 (s4m2b). The
; site's count; a0 not the cell: the store through it (the mute, as the game did); else the low byte into the
; queue (snd_put; the one writer under A3). Ends setting the CCR as move.w d0 would. Uses d1-d2/a0-a1.
snd_cap:
	move.l	24(sp),d1
	subq.l	#8,d1
	lsr.l	#1,d1			; the site / 2: its snd_caps word
	lea	snd_caps(pc),a1
.f:	cmp.w	(a1)+,d1
	bne.s	.f			; (every patched site is listed)
	move.l	a1,d1
	lea	snd_caps+2(pc),a1
	sub.l	a1,d1			; 2 x the site's index
	lea	SND_CC+CC_SITE,a1
	addq.w	#1,(a1,d1.w)
	bne.s	.s
	subq.w	#1,(a1,d1.w)		; saturating
.s:	cmp.l	#SND_CELL,a0
	bne.s	.mute
	lea	SND_CC,a1
	addq.l	#1,CC_CAP(a1)
	cmp.w	#$00ff,d0
	bls.s	.p
	addq.l	#1,CC_HI(a1)
.p:
	ifd	KA_ATT
	bsr	ka_atq			; hw26 Q1: an attract song held for the loop top (ne: not queued here)
	bne.s	.k
	endc
	lea	SND_BLK,a0
	bsr	snd_put
.k:	tst.w	d0
	rts
.mute:	addq.l	#1,SND_CC+CC_MUTE
	move.w	d0,(a0)
	rts
	endc

	ifd	SND_SET
	ifnd	BANK			; deferred 239: a bank build loads its sets itself (load.s sn_load)
; snd_load (b3e): hal.s after the blob loop, playable fast build or --content s1 on both profiles (s3i2b;
; chip: the boot stack in place, as hal.s's blob loop) (m2.py --snd-blob defines SND_SET,
; the set's base = its first piece): the set's pieces in snd_blob_table's order, with the stack in fast
; work RAM (the boot stack $1D0000 lies in piece B; hal.s moves it there later anyway). The pieces lie in
; the chip ranges the fast build vacates; their packed sources are dead after. Trashes d0-d1/a0-a1.
snd_load:
	movem.l	d6-d7/a2-a3,-(sp)
	ifd	FASTPROF
	move.l	sp,d6
	lea	GAME_WRAM+MAP_WRAM_SIZE,sp
	endc				; s3i2b: chip (--content s1): GAME_WRAM's top IS the boot stack (this frame): stay
	lea	snd_blob_table,a3
.l:	move.l	(a3)+,d0
	beq.s	.d
	move.l	d0,a0			; packed source
	move.l	(a3)+,a1		; destination
	move.l	(a3)+,d7		; parity-context flag
	sub.l	a2,a2
	bsr	ShrinklerDecompress	; preserves d2-d7/a2-a6
	bra.s	.l
.d:
	ifd	FASTPROF
	move.l	d6,sp
	endc
	movem.l	(sp)+,d6-d7/a2-a3
	rts
	endc
	endc

	ifd	SND_SET
; snd_cmd (b3e; m5-design 8 as changed by 18): d0.b a command, a0 = SND_BLK; keeps d0/a0, uses d1-d2/a1.
; $20-$5F = OKI phrase (command - $1F) through the set's phrase map (phrase 15, $2E, plays: the set maps
; it to phrase 4's data, its ROM alias); a phrase not in the set: nothing. The channel (AUD2, AUD3): a free one first (AUD2 first), else the one the same
; command owns (retrigger), else the one with the least time left (cut). A channel with its DMA off
; starts now (registers, DMA on); one on its silent loop takes the phrase at the loop's end (registers
; only); a sounding one: DMA off now, the start at the next tick (snd_chan); a pending one: next tick.
snd_cmd:
	movem.l	d3-d4/a2-a3,-(sp)
	ifd	SND_PROF
	PFIN	7
	endc
	lea	CUSTOM,a3
	tst.b	d0
	bmi	.stop
	cmp.b	#$20,d0
	blo	.x
	cmp.b	#$60,d0
	bhs	.x
	tst.w	SND_LV+SL_EV
	beq	.x			; s4m1: EFFECTS OFF: drained, no phrase starts
	moveq	#0,d1
	move.b	d0,d1
	sub.w	#$1f,d1
	lea	SND_SET,a1
	move.b	96(a1,d1.w),d1		; the phrase map (header 32 + command map 64)
	cmp.b	#$ff,d1
	beq	.x			; not in the set: silence
	move.w	d1,-(sp)		; B4: the phrase entry index (the note log)
	mulu.w	#12,d1
	move.w	12(a1),d3		; nids
	add.w	6(a1),d3		; + nstreams: 8 b each
	lsl.w	#3,d3
	move.w	8(a1),d4		; nsamples: 16 b each
	lsl.w	#4,d4
	add.w	d4,d3
	add.w	d1,d3
	lea	224(a1,d3.w),a1		; the phrase entry: offset.l, words.w, period.w
	lea	SB_CH(a0),a2
	moveq	#2,d2
	tst.b	CH_OWN(a2)		; B4: no effect and no music first
	bne.s	.c3
	cmp.b	#$ff,SND_PL+MP_VC+2*VC_SIZE+VC_LINE(a5)
	beq.s	.got
.c3:	tst.b	CH_OWN+CH_SIZE(a2)
	bne.s	.c4
	cmp.b	#$ff,SND_PL+MP_VC+3*VC_SIZE+VC_LINE(a5)
	beq.s	.got3
.c4:	tst.b	CH_OWN(a2)		; s3b4b: music on both: pack's order (snd_fxmus)
	bne.s	.c5
	tst.b	CH_OWN+CH_SIZE(a2)
	bne.s	.got
	bsr	snd_fxmus
	beq.s	.got
	bra.s	.got3
.c5:	tst.b	CH_OWN+CH_SIZE(a2)	; then B3's rule
	beq.s	.got3
	cmp.b	CH_OWN(a2),d0
	beq.s	.got
	cmp.b	CH_OWN+CH_SIZE(a2),d0
	beq.s	.got3
	move.w	CH_LEFT(a2),d1
	cmp.w	CH_LEFT+CH_SIZE(a2),d1
	bls.s	.got			; AUD2 has the least time left (a tie: AUD2)
.got3:	lea	CH_SIZE(a2),a2
	moveq	#3,d2
.got:	move.w	(sp)+,d4
	bsr	snd_fxtake		; B4: what holds the channel is cut (log 5)
	move.b	d4,13(a2)		; the phrase entry index
	move.b	d0,CH_OWN(a2)
	move.l	(a1)+,d1
	add.l	#SND_SET,d1
	move.l	d1,CH_PTR(a2)
	move.w	(a1)+,CH_LEN(a2)
	move.w	(a1),CH_PER(a2)
	moveq	#0,d1
	move.w	CH_LEN(a2),d1
	mulu.w	CH_PER(a2),d1		; words x period
	add.l	d1,d1
	divu.w	#SND_PPT,d1		; ticks (the phrase lasts < 65,536 ticks)
	addq.w	#2,d1			; rounded up, and the start's tick
	move.w	d1,CH_LEFT(a2)
	moveq	#1,d1
	bsr	snd_fxlog		; B4: log 1
	move.b	CH_ST(a2),d1
	cmp.b	#1,d1
	beq.s	.x			; pending: snd_chan starts the new phrase at the next tick
	tst.b	CH_DMA(a2)
	beq.s	.now
	tst.b	d1
	beq.s	.queue
	moveq	#0,d1			; sounding: DMA off now, the start at the next tick
	bset	d2,d1
	move.w	d1,DMACON(a3)
	sf	CH_DMA(a2)
	move.b	#1,CH_ST(a2)
	bra.s	.x
.queue:	bsr.s	snd_regs		; the silent loop's next pointer: Paula takes it at the loop's end
	move.b	#2,CH_ST(a2)
	bra.s	.x
.now:	bsr.s	snd_regs
	moveq	#0,d1
	bset	d2,d1
	bset	#15,d1
	move.w	d1,DMACON(a3)		; DMA on: Paula loads the pointer
	st	CH_DMA(a2)
	move.b	#2,CH_ST(a2)
.x:	movem.l	(sp)+,d3-d4/a2-a3
	ifd	SND_PROF
	PFOUT
	endc
	rts
.stop:	moveq	#$7f,d1			; $80 | n: the channels command n owns
	and.b	d0,d1
	beq.s	.x
	lea	SB_CH(a0),a2
	moveq	#2,d2
.so:	cmp.b	CH_OWN(a2),d1
	bne.s	.sn
	move.w	d2,d3
	lsl.w	#4,d3
	lea	AUD0VOL(a3),a1
	clr.w	(a1,d3.w)		; VOL 0 now (s3: DMA off holds the last level)
	bset	d2,SB_DOFF(a0)		; B4 (s3p1 1c): DMA off at the next tick (PUAE takes VOL at a fetch)
	clr.l	(a2)			; owner, state, countdown
.sn:	lea	CH_SIZE(a2),a2
	addq.w	#1,d2
	cmp.w	#4,d2
	bne.s	.so
	bra.s	.x

; snd_regs: channel d2 (2, 3), record a2, a3 = CUSTOM: AUDxLC, LEN, PER, VOL 64. Uses d1/a1.
snd_regs:
	move.w	d2,d1
	lsl.w	#4,d1
	lea	AUD0LC(a3),a1
	add.w	d1,a1
	move.l	CH_PTR(a2),(a1)
	move.w	CH_LEN(a2),4(a1)
	move.w	CH_PER(a2),6(a1)
	move.w	SND_LV+SL_EV,8(a1)	; s4m1: 64 x EFFECTS / 4 (was 64)
	rts

; snd_lvl (s4m1, B6; snd_engine after snd_doff): the SOUND page's settings (hal.s SET_MUS / SET_EFX /
; SET_FILT; the menu writes them, never a game) taken at the tick, the channels' one writer. EFFECTS E ->
; the phrases' VOL 16 E (snd_regs: the next phrase); ON -> OFF: the channels effects hold stopped as by
; $80 | n (VOL 0 now, DMA off at the next tick). MUSIC L -> SL_ML (snd_keyon: PVOL x L / 4 from the next
; key-on); ON -> OFF: the song kept (SL_MS), the music stopped (snd_mstop); OFF -> ON: the kept song from
; its start. FILTER: CIA-A PRA bit 1 at a change (HRM: set = the LED dim = the filter off). a0 = SND_BLK,
; a5 = the player's state; uses d0-d2/a1.
snd_lvl:
	moveq	#0,d0
	move.b	SET_BASE+SET_EFX,d0
	ifd	SND_EFX0		; snd2 (diag builds only): EFFECTS OFF, the music alone (the game's own WAVs)
	moveq	#0,d0
	endc
	cmp.b	#4,d0
	bls.s	.e1
	moveq	#4,d0			; (the settings before hal_setinit: garbage)
.e1:	lsl.w	#4,d0
	cmp.w	SND_LV+SL_EV,d0
	beq.s	.m
	move.w	d0,SND_LV+SL_EV
	bne.s	.m
	move.b	SB_CH+CH_OWN(a0),d0	; EFFECTS OFF: the phrases sounding stopped
	beq.s	.e3
	bset	#7,d0
	bsr	snd_cmd
.e3:	move.b	SB_CH+CH_SIZE+CH_OWN(a0),d0
	beq.s	.m
	bset	#7,d0
	bsr	snd_cmd
.m:	moveq	#0,d0
	move.b	SET_BASE+SET_MUS,d0
	cmp.b	#4,d0
	bls.s	.m1
	moveq	#4,d0
.m1:	move.w	SND_LV+SL_ML,d1
	cmp.w	d1,d0
	beq.s	.f
	move.w	d0,SND_LV+SL_ML
	tst.w	d1
	beq.s	.on
	tst.w	d0
	bne.s	.f			; a new level: the notes keyed from now on
	move.b	SND_PL+MP_SONG(a5),SND_LV+SL_MS	; MUSIC OFF: the song kept, the music stopped
	bsr	snd_mstop
	bra.s	.f
.on:	move.b	SND_LV+SL_MS,d0		; MUSIC ON: the kept song from its start
	beq.s	.f
	clr.b	SND_LV+SL_MS
	bsr	snd_song
.f:	move.b	SET_BASE+SET_FILT,d0
	sne	d0
	subq.b	#1,d0			; OFF -> $ff, ON -> $fe
	cmp.b	SND_LV+SL_FL,d0
	beq.s	.x
	move.b	d0,SND_LV+SL_FL
	bset	#1,$bfe001		; FILTER OFF: the LED dim (HRM)
	addq.b	#1,d0
	beq.s	.x
	bclr	#1,$bfe001		; FILTER ON
.x:	rts

; snd_chan: the channels' tick, before the new commands. a0 = SND_BLK; uses d0-d2/a1. State 1 (its
; DMA went off at the previous tick): registers, DMA on. State 2 (started at the previous tick): the
; 2-byte silent loop as the next pointer (Paula takes it at the phrase's end), then state 3. States 2
; and 3 count down; at 0 the channel is free (owner 0; its DMA stays on, on the silent loop).
snd_chan:
	movem.l	a2-a3,-(sp)
	lea	CUSTOM,a3
	lea	SB_CH(a0),a2
	moveq	#2,d2
.c:	move.b	CH_ST(a2),d0
	beq.s	.n
	subq.b	#1,d0
	bne.s	.s2
	bsr	snd_regs		; state 1: the start (s4m1: .w, snd_lvl between)
	moveq	#0,d1
	bset	d2,d1
	bset	#15,d1
	move.w	d1,DMACON(a3)
	st	CH_DMA(a2)
	move.b	#2,CH_ST(a2)
	bra.s	.n
.s2:	subq.b	#1,d0
	bne.s	.s3
	move.w	d2,d1			; state 2: the silent loop
	lsl.w	#4,d1
	lea	AUD0LC(a3),a1
	add.w	d1,a1
	move.l	#SND_BLK+SB_ZERO,(a1)
	move.w	#1,4(a1)
	move.b	#3,CH_ST(a2)
.s3:	subq.w	#1,CH_LEFT(a2)
	bhi.s	.n
	ifd	SND_SET
	moveq	#4,d1
	bsr	snd_fxlog		; B4: log 4
	endc
	clr.w	CH_LEFT(a2)		; the phrase has ended: the channel is free
	clr.b	CH_OWN(a2)
	clr.b	CH_ST(a2)
.n:	lea	CH_SIZE(a2),a2
	addq.w	#1,d2
	cmp.w	#4,d2
	bne.s	.c
	movem.l	(sp)+,a2-a3
	rts

	include	"sndplay.s"		; B4: the music player
	endc
	ifd	SND_BURN
	include	"sndburn.s"		; s5m1 B7: T4 (i)'s burn
	endc
	ifd	SND_MEAS
	include	"sndmeas.s"		; s5m2 B7: the measuring flag's core
	endc
