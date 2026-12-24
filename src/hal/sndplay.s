; sndplay.s: M5's music player (phase B, B4; docs/m5-design.md 18; formats build/perf/m5b/formats.md
; "stream v2", "set v2", "note log"). snd.s includes it under SND_SET. State in the latch page (chip
; RAM): SND_PL the globals and the voices, SND_LN the lines, SND_NLOG the note log.

SND_PL		= 0			; s3o7c: offsets from a5 (the state past the resident part's end, snd_pse; was $140508)
MP_SONG		= 0			; .b the song command playing (0 = none)
MP_NL		= 1			; .b its lines
MP_MULTI	= 2			; .b $ff: a lead set of more than one line (pack: multi)
MP_OWN		= 3			; .b bit 0: AUD0 has an owner (lead set), bit 1: AUD1 (bass / tune)
MP_STR		= 4			; .l the stream
MP_LREC		= 8			; .l its first line record (set v2 extension)
MP_SMP		= 12			; .l the set's sample entry 0
MP_T		= 16			; .w the song tick (part B)
MP_GAP		= 18			; .w x 2: ticks to the owner's next NOTE on AUD0, AUD1 ($ffff none)
MP_NN		= 22			; .b x 2: AUD0's, AUD1's owner lines with a note not yet placed (pass 2)
MP_VC		= 24			; 4 voice records (AUD0-3, VC_*)
VC_LINE		= 0			; .b the line it plays ($ff = none)
VC_ST		= 1			; .b 0 idle, 1 start pending (DMA went off), 2 started (loop due), 3 playing
VC_DMA		= 2			; .b $ff: DMA on (AUD0/1; AUD2/3 use the effect record's CH_DMA)
VC_SMP		= 3			; .b the sample entry
VC_PTR		= 4			; .l the sample
VC_LEN		= 8			; .w words
VC_PER		= 10			; .w the key-on period
VC_LPTR		= 12			; .l the loop (or the silent loop)
VC_LLEN		= 16			; .w
VC_VOL		= 18			; .w
VC_AEND		= 20			; .w the song tick of the audible end
VC_LOOP		= 22			; .b $ff: a looped sample
VC_OWNR		= 23			; .b $ff: the channel's owner plays it
VC_TAIL		= 24			; .b $ff: a keyed-off voice may still sound (an effect starts with DMA off)
VC_BVOL		= 25			; .b s3b4b2: the Paula volume before the envelope / tremolo (LN_PVOL)
VC_FX		= 26			; .b bit 0 env_vol, 1 tremolo, 2 porta, 3 changes (0: none)
VC_TW		= 27			; .b the tremolo's wave (1 tri, 2 square)
VC_ON		= 28			; .w the tick of k = 0 (key-on; a resume: the note's key-on)
VC_TON		= 30			; .w the tick of the tremolo's phase 0 (a resume restarts it)
VC_PI		= 32			; .w the tremolo's phase step per tick (1/65536)
VC_TD		= 34			; .w its depth (0.25 dB)
VC_ENV		= 36			; .l the env_vol entries (pool)
VC_ENN		= 40			; .w their ticks
VC_P64		= 42			; .w the pitch now (1/64 semitone)
VC_NOTE		= 44			; .l the NOTE's porta / changes bytes
VC_BP		= 48			; .w the NOTE's pitch x 64 + kf
VC_OMSK		= 50			; .w AUD0's, AUD1's record: its owner lines (song start: ROLE & $11 = 1:
				; AUD0, a lead-set member, not harmony; else ROLE bit 1: AUD1, the bass / tune)
VC_CP		= 52			; .l s3o7c: the next change not yet applied (snd_fxpit; k only grows)
VC_PP		= 56			; .l the porta in force (0 = none)
VC_CN		= 60			; .w the changes left
VC_PB		= 62			; .w the pitch x 64 + kf the applied changes left
VC_PT0		= 64			; .w the porta's start (k)
VC_PH		= 66			; .w s3o7c: the tremolo's phase at tick VC_TT (1/65536)
VC_TT		= 68			; .w
VC_W		= 70			; .w the last w x 256 ($ffff none)
VC_TV		= 72			; .w its volume (VC_BVOL after the tremolo)
VC_TK		= 74			; .w s3o7d: the gain cache's key (VC_BVOL << 8 | depth)
VC_TCP		= 76			; .l the voice's gain cache (SND_TC, set by snd_preset)
VC_TG		= 80			; .b its generation (0: none yet)
VC_SIZE		= 82
MP_SIZE		= MP_VC+4*VC_SIZE
MP_RF		= MP_VC+2*VC_SIZE+VC_OMSK	; .b s3o7b: $ff: snd_rsm has work (AUD2's spare VC_OMSK)
MP_AM		= MP_VC+3*VC_SIZE+VC_OMSK	; .b s3o7b: bit n: voice n has work in snd_voices (AUD3's spare)
	ifnd	SND_NLOG
SND_NLOG	= MAP_ARC_LATCH+$600	; header W, N, S; then SND_NLOG_N entries of 8 b
	endc
SND_NLOG_N	= 256
SND_LN		= SND_PL+MP_SIZE		; s3o7c: a5 + (was $140E08)
LN_PC		= 0			; .l the pending op (0 = the line has stopped)
LN_LOOP		= 4			; .l the op after LOOP (0 = none)
LN_DUE		= 8			; .w the song tick of the pending op (s3o7b: absolute, was a countdown)
LN_PASS		= 10			; .w ENDs passed
LN_ROLE		= 12			; .b ROLE (stream v2)
LN_SIDE		= 13			; .b 1 = right
LN_LEVEL	= 14			; .w the line level (set v2)
LN_GATE		= 16			; .w the song tick of the keyed note's gate end (s3o7b: absolute)
LN_AUD		= 18			; .w its audible ticks (stream v2 aud, else the gate or the next NOTE)
LN_INSTR	= 20			; .b the NOTE's instrument, pitch, volume, kf
LN_PITCH	= 21
LN_VOL		= 22
LN_KF		= 23
LN_KEY		= 24			; .b $ff: a note is keyed (its end not yet logged)
LN_CH		= 25			; .b its channel ($ff = none)
LN_SMP		= 26			; .b the sample entry ($ff = none)
LN_LAST		= 27			; .b the line's last channel ($ff = none)
LN_PER		= 28			; .w the key-on period
LN_NEW		= 30			; .b $ff: a note to place in this tick (part B)
LN_PVOL		= 31			; .b the Paula volume
LN_PRI		= 32			; .l vol x scale x audible ticks
LN_SE		= 36			; .l the sample entry
LN_P64		= 40			; .w the key-on pitch, 1/64 semitone (kf, a porta's start)
LN_AEND		= 42			; .w the song tick of its audible end (a resume's VC_AEND)
LN_SUS		= 44			; .b a3: 1 + the line this hit suspended (0 = none)
LN_SUSP		= 45			; .b a3: 1 + the hit line that suspended this note (0 = none)
LN_RSM		= 46			; .b a3: 1 + the channel it resumes on in this tick (0 = none)
LN_FR		= 47			; .b bit 0: LN_AUD is the stream's aud (a fractional end's ceil); 2 porta, 3 changes
LN_FXO		= 48			; .w the NOTE's porta / changes bytes - MP_STR
LN_MKI		= 50			; s3o7d: the period / sample memo (snd_keyon): .w its LN_INSTR, LN_PITCH,
LN_MKP		= 52			; .w its LN_P64, LN_MPER .w the period, LN_MSMP .b the sample ($ff = no
LN_MPER		= 54			; memo; snd_preset). Exact: the sample is a function of the set's map, the
LN_MSMP		= 56			; instrument and the pitch, snd_per of the sample entry and P64 (the set is
LN_SIZE		= 58			; fixed: the memo outlives a song; snd_song keeps it)
SND_LN_N	= 10			; lines at most (sound.md: 8 tracks)
SND_PX		= SND_LN+SND_LN_N*LN_SIZE	; s3o7b: the tick's globals (MP is full: SND_PROF's PF_ST)
PX_LDUE		= 0			; .w the song tick of the next due op of any line (pass 1 runs then only)
PX_GDUE		= 2			; .w the song tick of the next gate end (the gates run then only)
PX_T		= 4			; .w s3o7d: T, the note log's tick (snd_gates, for snd_vfx; S changes in the drain only)
PX_SIZE		= 8
SND_TC		= SND_PX+PX_SIZE		; s3o7d: 4 gain caches, 257 words each (generation.b, volume.b) by w
TC_SIZE		= 257*2
SND_PSZ		= SND_TC+4*TC_SIZE		; s3o7c: the state's bytes (a5)
	ifne	(TC_SIZE-514)|(VC_TV-72)
	fail	"sndplay.s: the gain cache: 257 words a voice (w 0-256), cleared as 128 longs + a word"
	endc
	ifne	SND_PSZ&3
	fail	"sndplay.s: the state is cleared in longs"
	endc
	ifgt	SND_NLOG+8+8*SND_NLOG_N-(MAP_ARC_LATCH+$1000)
	fail	"sndplay.s: the note log runs past the latch page"
	endc

	ifne	(LN_LOOP-4)|(LN_DUE-8)|(LN_PASS-10)|(LN_ROLE-12)|(LN_SIDE-13)|(LN_LEVEL-14)|(LN_KEY-24)|(LN_CH-25)|(LN_SMP-26)|(LN_LAST-27)|(LN_FXO-48)|(LN_PITCH-LN_INSTR-1)|(LN_MKI&1)
	fail	"sndplay.s: snd_song writes the line record by its layout (s3o7a)"
	endc

; snd_preset: snd_reset's part: the player stopped, the note log's header (W 0, N, S 0). Uses d0/a0.
snd_preset:
	lea	SND_PL(a5),a0		; s3o7c: the state (a5), all of it
	move.w	#SND_PSZ/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	move.l	#SND_NLOG_N,SND_NLOG	; W 0, N
	clr.l	SND_NLOG+4		; S
	moveq	#-1,d0
	move.b	d0,SND_PL+MP_VC+VC_LINE(a5)	; no voice plays
	move.b	d0,SND_PL+MP_VC+VC_SIZE+VC_LINE(a5)
	move.b	d0,SND_PL+MP_VC+2*VC_SIZE+VC_LINE(a5)
	move.b	d0,SND_PL+MP_VC+3*VC_SIZE+VC_LINE(a5)
	lea	SND_TC(a5),a0		; s3o7d: the voices' gain caches (cleared: generation 0)
	move.l	a0,SND_PL+MP_VC+VC_TCP(a5)
	lea	TC_SIZE(a0),a0
	move.l	a0,SND_PL+MP_VC+VC_SIZE+VC_TCP(a5)
	lea	TC_SIZE(a0),a0
	move.l	a0,SND_PL+MP_VC+2*VC_SIZE+VC_TCP(a5)
	lea	TC_SIZE(a0),a0
	move.l	a0,SND_PL+MP_VC+3*VC_SIZE+VC_TCP(a5)
	lea	SND_LN+LN_MSMP(a5),a0	; s3o7d: no period / sample memo
	moveq	#SND_LN_N-1,d0
.m:	st	(a0)
	lea	LN_SIZE(a0),a0
	dbf	d0,.m
	rts

; snd_dmaf: d1.w a channel 0-3 -> a1 = its DMA flag (AUD0/1: the voice's VC_DMA; AUD2/3: the effect
; record's CH_DMA, the one flag both use). Keeps d1.
snd_dmaf:
	cmp.w	#2,d1
	bhs.s	.e
	lea	SND_PL+MP_VC+VC_DMA(a5),a1
	tst.w	d1
	beq.s	.x
	lea	VC_SIZE(a1),a1
.x:	rts
.e:	lea	SND_BLK+SB_CH+CH_DMA,a1
	cmp.w	#2,d1
	beq.s	.x
	lea	CH_SIZE(a1),a1
	rts

; snd_nlog: one note-log entry: d0.l = line << 24 | channel << 16 | event << 8 | sample, d1.w = the
; period; the tick = SB_TICKS - S. The entry, then W. Preserves all. snd_nlog1: the tick one less
; (s3b4b3, a3: a hit's fractional end, pack's int(on + aud), and its resume, one tick before the ceil).
snd_nlog1:
	movem.l	d2-d3/a1,-(sp)
	moveq	#1,d3
	bra.s	snd_nlg
snd_nlog:
	movem.l	d2-d3/a1,-(sp)
	moveq	#0,d3
snd_nlg:
	ifd	SND_PROF
	PFIN	6
	endc
	lea	SND_NLOG,a1
	move.w	(a1),d2
	and.w	#SND_NLOG_N-1,d2
	lea	8(a1,d2.w*8),a1
	move.w	SND_BLK+SB_TICKS+2,d2
	sub.w	SND_NLOG+6,d2
	sub.w	d3,d2
	move.w	d2,(a1)+
	move.l	d0,(a1)+
	move.w	d1,(a1)
	addq.w	#1,SND_NLOG
	ifd	SND_PROF
	PFOUT
	endc
	movem.l	(sp)+,d2-d3/a1
	rts

; snd_mstop: the music stops: the song, its lines, its voices; every channel no effect holds: VOL 0,
; DMA off. Preserves all.
snd_mstop:
	movem.l	d0-d1/a1-a3,-(sp)
	clr.w	SND_PL+MP_SONG(a5)		; song, lines
	lea	SND_LN(a5),a1
	moveq	#SND_LN_N-1,d0
.l:	clr.l	LN_PC(a1)
	lea	LN_SIZE(a1),a1
	dbf	d0,.l
	lea	SND_PL+MP_VC(a5),a2
	lea	CUSTOM,a3
	moveq	#0,d1
.v:	bsr.w	snd_dmaf
	cmp.w	#2,d1
	blo.s	.s
	tst.b	CH_OWN-CH_DMA(a1)
	bne.s	.n			; an effect's channel
.s:	move.w	d1,d0
	lsl.w	#4,d0
	clr.w	AUD0VOL(a3,d0.w)	; VOL 0 now, DMA off at the next tick (snd_doff, s3p1 1c)
	bset	d1,SND_BLK+SB_DOFF
.n:	move.b	#$ff,VC_LINE(a2)
	clr.b	VC_ST(a2)
	lea	VC_SIZE(a2),a2
	addq.w	#1,d1
	cmp.w	#4,d1
	blo.s	.v
	movem.l	(sp)+,d0-d1/a1-a3
	rts

; snd_song: d0.b a command $01-$1F, a0 = SND_BLK; keeps d0/a0, uses d1-d2/a1. The music stops; a
; command the set's command map gives a stream starts its lines (PC, ROLE, level, side; clocks 0) and
; the note log's song start (S = SB_TICKS, event 0). $1F and a song not in the set: silence (Q7).
snd_song:
	movem.l	d3-d7/a2-a4/a6,-(sp)
	bsr	snd_mstop
	cmp.b	#$1f,d0
	beq	.x
	lea	SND_SET,a1
	moveq	#0,d1
	move.b	d0,d1
	move.b	32(a1,d1.w),d1		; the command map
	cmp.b	#$ff,d1
	beq	.x
	move.w	12(a1),d2		; nids: the stream entries follow the instrument map
	lsl.w	#3,d2
	lea	224(a1,d2.w),a2
	moveq	#0,d3			; the line records of the streams before this one
	bra.s	.s1
.s0:	moveq	#0,d4
	move.b	1(a2),d4
	add.w	d4,d3
	addq.l	#8,a2
.s1:	subq.w	#1,d1
	bpl.s	.s0
	move.l	4(a2),d1
	lea	(a1,d1.l),a3		; the stream
	moveq	#0,d1
	move.w	30(a1),d1		; xo: the extension
	move.w	8(a1,d1.l),d1		; its line records
	lsl.w	#2,d3
	add.l	d3,d1
	lea	(a1,d1.l),a2
	move.l	a3,SND_PL+MP_STR(a5)
	move.l	a2,SND_PL+MP_LREC(a5)
	moveq	#0,d4
	move.b	3(a3),d4		; N
	moveq	#SND_LN_N,d2
	cmp.w	d2,d4
	bhs.s	.n
	move.w	d4,d2
.n:	move.b	d2,SND_PL+MP_NL(a5)
	move.b	d0,SND_PL+MP_SONG(a5)
	lea	4(a3,d4.w*2),a1		; ROLE: one byte per line after the N line offsets
	move.l	a0,-(sp)
	lea	SND_LN(a5),a0
	moveq	#0,d4			; MP_MULTI (bits 0-7), MP_OWN (8-15)
	moveq	#0,d5			; i
	moveq	#0,d6			; AUD0's owner lines, AUD1's (d7): VC_OMSK
	moveq	#0,d7
	bra	.l1
.l0:	moveq	#0,d1			; s3o7a: one pass: the first fetch (snd_fetch's), then the record
	move.w	4(a3,d5.w*2),d1
	lea	(a3,d1.l),a4		; the line's first op
	moveq	#0,d3			; LN_DUE
	sub.l	a6,a6			; LN_LOOP
.q:	move.b	(a4),d1
	bmi.s	.qd			; NOTE
	cmp.b	#2,d1
	bhi.s	.qd			; END
	beq.s	.ql
	add.w	1(a4),d3		; WAIT
	addq.l	#3,a4
	bra.s	.q
.ql:	addq.l	#1,a4			; LOOP
	move.l	a4,a6
	bra.s	.q
.qd:	moveq	#0,d1
	move.b	1(a4),d1
	add.w	d1,d3
	move.l	a4,(a0)+		; LN_PC: the pending op
	move.l	a6,(a0)+		; LN_LOOP
	swap	d3
	clr.w	d3
	move.l	d3,(a0)+		; LN_DUE, LN_PASS 0
	move.b	(a1,d5.w),d1		; ROLE
	btst	#4,d1
	beq.s	.r0
	move.b	#-128,d4		; a harmony line: no multi lead set (pack.harm)
.r0:	moveq	#$11,d3
	and.b	d1,d3
	subq.b	#1,d3
	bne.s	.r1			; AUD0's owners: lead-set members, not harmony
	addq.b	#1,d4
	bset	#8,d4
	bset	d5,d6
.r1:	btst	#1,d1
	beq.s	.r2
	bset	#9,d4			; AUD1's: the bass / tune
	btst	d5,d6
	bne.s	.r2
	bset	d5,d7			; (not AUD0's)
.r2:	move.b	d1,d3
	lsl.w	#8,d3
	move.b	2(a2),d3		; side
	swap	d3
	move.w	(a2),d3			; level
	addq.l	#4,a2
	move.l	d3,(a0)+		; LN_ROLE, LN_SIDE, LN_LEVEL
	moveq	#0,d3
	move.l	d3,(a0)+		; LN_GATE, LN_AUD
	move.l	d3,(a0)+		; LN_INSTR .. LN_KF
	move.l	#$00ffffff,(a0)+	; LN_KEY 0; LN_CH, LN_SMP, LN_LAST $ff
	move.l	d3,(a0)+		; LN_PER, LN_NEW, LN_PVOL
	move.l	d3,(a0)+		; LN_PRI
	move.l	d3,(a0)+		; LN_SE
	move.l	d3,(a0)+		; LN_P64, LN_AEND
	move.l	d3,(a0)+		; LN_SUS, LN_SUSP, LN_RSM, LN_FR
	lea	LN_SIZE-48(a0),a0	; LN_FXO: not cleared (as before); s3o7d: nor the memo
	addq.w	#1,d5
.l1:	subq.w	#1,d2
	bpl	.l0
	cmp.b	#2,d4
	sge	d4			; two lead-set lines or more, no harmony (pack: multi)
	ror.w	#8,d4
	move.w	d4,SND_PL+MP_MULTI(a5)	; and MP_OWN
	move.w	d6,SND_PL+MP_VC+VC_OMSK(a5)
	move.w	d7,SND_PL+MP_VC+VC_SIZE+VC_OMSK(a5)
	move.l	(sp)+,a0
	move.l	SND_BLK+SB_TICKS,SND_NLOG+4	; S
	clr.w	SND_PX+PX_LDUE(a5)		; s3o7b: pass 1 in this tick (song tick 0)
	moveq	#0,d1
	move.b	d0,d1
	ror.l	#8,d1
	or.l	#$00ff0000,d1		; line = the command, channel $FF, event 0, sample 0
	move.l	d0,-(sp)
	move.l	d1,d0
	moveq	#0,d1
	bsr	snd_nlog
	move.l	(sp)+,d0
.x:	movem.l	(sp)+,d3-d7/a2-a4/a6
	rts

; snd_fetch: a1 = an op of the line a2: WAITs and LOOP (its pointer) passed, the NOTE's or END's dt
; added to LN_DUE; a1 = that pending op. Uses d1. (68020: the stream's words may be odd.)
snd_fetch:
.f:	move.b	(a1),d1
	bmi.s	.dt			; NOTE
	cmp.b	#2,d1
	bhi.s	.dt			; END
	beq.s	.lp
	move.w	1(a1),d1		; WAIT
	add.w	d1,LN_DUE(a2)
	addq.l	#3,a1
	bra.s	.f
.lp:	addq.l	#1,a1			; LOOP
	move.l	a1,LN_LOOP(a2)
	bra.s	.f
.dt:	moveq	#0,d1
	move.b	1(a1),d1
	add.w	d1,LN_DUE(a2)
	rts

; snd_note: a1 = a NOTE op of the line a2: its fields into the record (instrument, pitch, volume,
; gate, aud or 0, kf); a1 past it (porta and changes skipped: B4b). Uses d0-d1.
snd_note:
	move.b	(a1)+,d0		; $80 | f
	addq.l	#1,a1			; dt (counted by snd_fetch)
	move.b	(a1)+,LN_INSTR(a2)
	move.b	(a1)+,LN_PITCH(a2)
	move.b	(a1)+,LN_VOL(a2)
	moveq	#0,d1
	btst	#0,d0
	beq.s	.g8
	move.w	(a1)+,d1
	bra.s	.g
.g8:	move.b	(a1)+,d1
.g:	add.w	SND_PL+MP_T(a5),d1		; s3o7b: the gate's end (song tick)
	move.w	d1,LN_GATE(a2)
	moveq	#0,d1
	btst	#4,d0
	beq.s	.a
	btst	#0,d0
	beq.s	.a8
	move.w	(a1)+,d1
	bra.s	.a
.a8:	move.b	(a1)+,d1
.a:	move.w	d1,LN_AUD(a2)
	clr.b	LN_KF(a2)
	btst	#1,d0
	beq.s	.k
	move.b	(a1)+,LN_KF(a2)
.k:	move.l	a1,d1			; s3b4b2: the porta / changes bytes (snd_vfx0)
	sub.l	SND_PL+MP_STR(a5),d1
	move.w	d1,LN_FXO(a2)
	moveq	#$0c,d1
	and.b	d0,d1
	move.b	d1,LN_FR(a2)		; f bits 2-3 (bit 0: snd_keyon)
	moveq	#0,d1
	move.b	LN_PITCH(a2),d1
	lsl.w	#6,d1
	add.b	LN_KF(a2),d1		; kf < 64: no carry
	btst	#2,d0
	beq.s	.k0
	move.w	2(a1),d1		; porta (refplay.pitch_at at 0): 'to', or 'from' if it slides
	tst.w	4(a1)
	beq.s	.k1
	cmp.w	(a1),d1
	beq.s	.k1
	move.w	(a1),d1
.k1:	addq.l	#6,a1			; porta: from, to, per_tick
.k0:	move.w	d1,LN_P64(a2)
.p:	btst	#3,d0
	beq.s	.x
	moveq	#0,d1
	move.b	(a1)+,d1		; changes: dt.w, note, kf, has_porta [, porta 6]
	bra.s	.c1
.c0:	tst.b	4(a1)
	beq.s	.c2
	addq.l	#6,a1
.c2:	addq.l	#5,a1
.c1:	dbf	d1,.c0
.x:	rts

; snd_gates (player part A, before the commands): a keyed note whose gate has come ends (log 4).
; s3o7b: only when PX_GDUE is this tick (snd_gend); snd_rsm only when MP_RF is set.
; a0 = SND_BLK; uses d0-d2/a1.
snd_gates:
	move.l	a2,-(sp)
	move.w	SND_BLK+SB_TICKS+2,d0	; the song tick (S changes in the drain only)
	sub.w	SND_NLOG+6,d0
	move.w	d0,SND_PX+PX_T(a5)		; s3o7d: for snd_vfx (snd_voices)
	cmp.w	SND_PX+PX_GDUE(a5),d0
	bne.s	.r			; no gate ends in this tick
	bsr	snd_gend
.r:
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	tst.b	SND_PL+MP_RF(a5)
	beq.s	.v
	sf	SND_PL+MP_RF(a5)
	bsr	snd_rsm			; a3: the resumes in this tick
	endc
.v:

	tst.b	SND_PL+MP_AM(a5)
	beq.s	.x			; s3o7b: no voice has work
	ifd	SND_PROF
	PFIN	4
	endc
	bsr	snd_voices		; then the voices' pending starts and loops
	ifd	SND_PROF
	PFOUT
	endc
.x:	move.l	(sp)+,a2
	rts

; snd_gend (s3o7b; snd_gates when PX_GDUE = d0 = the song tick): a keyed note whose gate ends now ends
; (snd_end); a suspended one's end is flagged (LN_FR bit 1, MP_RF: snd_rsm decides, its hit's end in
; this tick may still resume it first); PX_GDUE = the next gate end of the keyed or suspended notes
; (none, or only those that ended now: this tick, back after 65,536 ticks as the old countdown's
; wrap). Uses d0-d2/a1/a2.
snd_gend:
	movem.l	d3-d4,-(sp)
	move.w	d0,d3			; now
	moveq	#-1,d4			; the least LN_GATE - (now + 1), unsigned
	lea	SND_LN(a5),a2
	moveq	#0,d2
	bra.s	.l1
.l0:	move.b	LN_KEY(a2),d0
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	or.b	LN_SUSP(a2),d0
	endc
	beq.s	.n			; neither keyed nor suspended: no gate runs
	move.w	LN_GATE(a2),d1
	cmp.w	d3,d1
	beq.s	.e
	sub.w	d3,d1
	subq.w	#1,d1
	cmp.w	d4,d1
	bhs.s	.n
	move.w	d1,d4
	bra.s	.n
.e:
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	tst.b	LN_KEY(a2)
	beq.s	.s
	endc
	bsr	snd_end
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	bra.s	.n
.s:	bset	#1,LN_FR(a2)		; s3b4b3: it ends while suspended
	st	SND_PL+MP_RF(a5)
	endc
.n:	lea	LN_SIZE(a2),a2
	addq.w	#1,d2
.l1:	cmp.b	SND_PL+MP_NL(a5),d2
	blo.s	.l0
	add.w	d3,d4
	addq.w	#1,d4
	move.w	d4,SND_PX+PX_GDUE(a5)
	movem.l	(sp)+,d3-d4
	rts

	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
; snd_rsm (snd_gates, a3): a note whose hit ended in this tick (LN_RSM) and whose own end is not in this
; tick (its gate ran on in the gates; its next NOTE not due: pack's off > the hit's end) takes the
; hit's channel back: snd_vstart from its loop start at its level, its audible end kept; log 3. s3b4b3:
; a hit's fractional end holds its channel through int(on + aud) (pack's expiry at the ceil); the
; resume logs int(on + aud), and a note whose own end is this tick then logs 3 and 4. Uses d0-d2/a1.
snd_rsm:
	movem.l	a2-a3,-(sp)
	lea	SND_LN(a5),a2
	moveq	#0,d2
	bra.s	.l1
.l0:	moveq	#0,d1
	move.b	LN_RSM(a2),d1
	bclr	#1,LN_FR(a2)		; s3b4b3: its own end in this tick (snd_gates)
	bne.s	.e
	tst.b	d1
	beq.s	.n
	clr.b	LN_SUSP(a2)
	move.w	SND_BLK+SB_TICKS+2,d0	; s3o7b: its next op due in this tick
	sub.w	SND_NLOG+6,d0
	cmp.w	LN_DUE(a2),d0
	bne.s	.r
	move.l	LN_PC(a2),d0
	beq.s	.r
	move.l	d0,a1
	tst.b	(a1)
	bmi.s	.e			; its next NOTE in this tick: it ends there
.r:	and.w	#$7f,d1
	subq.w	#1,d1
	bsr	snd_voice
	cmp.b	#$ff,VC_LINE(a3)
	bne.s	.z
	bsr	snd_vstart
	bsr.s	.l3
.z:	clr.b	LN_RSM(a2)
.n:	lea	LN_SIZE(a2),a2
	addq.w	#1,d2
.l1:	cmp.b	SND_PL+MP_NL(a5),d2
	blo.s	.l0
	movem.l	(sp)+,a2-a3
	rts
.e:	clr.b	LN_SUSP(a2)		; s3b4b3: it ends in this tick: after its hit's fractional end in this
	tst.b	d1			; tick (LN_RSM bit 7; pack: the hit's end < its off) log 3, then 4 (its
	bpl.s	.z			; end, this tick); else nothing (pack: no resume)
	and.w	#$7f,d1
	subq.w	#1,d1
	bsr.s	.l3
	add.w	#$0100,d0
	bsr	snd_nlog
	bra.s	.z
.l3:	move.b	d2,d0			; log 3: line, channel d1, event 3, sample; the period; after a hit's
	lsl.w	#8,d0			; fractional end (LN_RSM bit 7) one tick back (pack's int(on + aud))
	move.b	d1,d0
	swap	d0
	move.w	#$0300,d0
	move.b	LN_SMP(a2),d0
	move.w	LN_PER(a2),d1
	tst.b	LN_RSM(a2)
	bpl	snd_nlog
	bra	snd_nlog1
	endc

; snd_end: the keyed note of line d2 (record a2) ends: log 4 (its channel, sample, period), unkeyed.
; Uses d0-d1.
snd_end:
	sf	LN_KEY(a2)
	move.b	d2,d0
	lsl.w	#8,d0
	move.b	LN_CH(a2),d0
	swap	d0
	move.w	#$0400,d0		; event 4
	move.b	LN_SMP(a2),d0
	move.w	LN_PER(a2),d1
	tst.b	LN_SUS(a2)		; s3b4b3: an a3 hit with a fractional end (LN_FR bit 0) logs pack's
	beq.s	.lg			; int(on + aud), one tick before its gate's ceil
	btst	#0,LN_FR(a2)
	beq.s	.lg
	bsr	snd_nlog1
	bra.s	.lgd
.lg:	bsr	snd_nlog
.lgd:
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	tst.b	LN_SUS(a2)
	beq	snd_koff
	move.l	a1,-(sp)		; a3: the hit ends; the note it suspended, if still its, resumes
	moveq	#0,d0
	move.b	LN_SUS(a2),d0
	clr.b	LN_SUS(a2)
	subq.w	#1,d0
	mulu.w	#LN_SIZE,d0
	lea	SND_LN(a5),a1
	add.l	d0,a1
	move.b	d2,d0
	addq.b	#1,d0
	cmp.b	LN_SUSP(a1),d0
	bne.s	.x
	move.b	LN_CH(a2),d0
	addq.b	#1,d0
	btst	#0,LN_FR(a2)
	beq.s	.i
	bset	#7,d0			; s3b4b3: the hit's end is fractional (snd_rsm)
.i:	move.b	d0,LN_RSM(a1)		; on the hit's channel, in this tick (snd_rsm)
	st	SND_PL+MP_RF(a5)		; s3o7b: snd_rsm has work
.x:	move.l	(sp)+,a1
	endc
	ifnd	SND_RSM
	clr.b	LN_SUS(a2)		; s4r1 e0: the note this hit cut stays cut
	endc
	bra	snd_koff

; snd_lines (player part B, after the commands): each line's clock. While its pending op is due
; (LN_DUE = the song tick, s3o7b): a NOTE keys on (pack.notes: none if its gate is 0 or the line's next NOTE is due in
; the same tick), an END logs 6 and jumps to LOOP or stops the line; then the next op is fetched.
; The song tick (MP_T) first. Then, if a note was keyed, pass 2 (snd_place). a0 =
; SND_BLK; uses d0-d2/a1.
snd_lines:
	movem.l	d3-d4/a2,-(sp)
	move.l	SB_TICKS(a0),d0		; s3o7b: the song tick first (pass 1 compares LN_DUE with it;
	sub.l	SND_NLOG+4,d0		; nothing in pass 1 read the old MP_T)
	move.w	d0,SND_PL+MP_T(a5)
	cmp.w	SND_PX+PX_LDUE(a5),d0
	bne	.np			; s3o7b: no line due: no pass
	moveq	#0,d4			; s3o7a: a note keyed in this tick
	lea	SND_LN(a5),a2
	moveq	#0,d2
	bra	.l1
.l0:	move.l	LN_PC(a2),d0
	beq	.n
	move.w	LN_DUE(a2),d1		; s3o7b: only a due line is touched
	cmp.w	SND_PL+MP_T(a5),d1
	bne	.n
	move.l	d0,a1
	moveq	#63,d3			; ops per line and tick at most (a zero-length loop)
.op:	subq.w	#1,d3
	bmi.s	.stop
	tst.b	(a1)
	bpl.s	.end
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	clr.b	LN_SUSP(a2)		; a3: a suspended note ends at the line's next NOTE
	clr.b	LN_RSM(a2)
	endc
	bsr	snd_note
	bsr	snd_fetch
	move.w	LN_GATE(a2),d0
	cmp.w	SND_PL+MP_T(a5),d0
	beq.s	.due			; gate 0 (its end now): no note (pack.notes)
	move.w	LN_DUE(a2),d0
	cmp.w	SND_PL+MP_T(a5),d0
	bne.s	.on
	tst.b	(a1)
	bmi.s	.due			; the next NOTE in this tick: no note
.on:	bsr	snd_keyon
	st	d4
.due:	move.w	LN_DUE(a2),d0
	cmp.w	SND_PL+MP_T(a5),d0
	beq.s	.op
	move.l	a1,LN_PC(a2)
	bra.s	.n
.end:	move.b	d2,d0			; END: log 6 (sample = jumps, period = the pass)
	lsl.w	#8,d0
	st	d0
	swap	d0
	move.w	#$0600,d0
	tst.l	LN_LOOP(a2)
	sne	d0
	and.b	#1,d0
	move.w	LN_PASS(a2),d1
	bsr	snd_nlog
	tst.b	d0
	beq.s	.stop
	addq.w	#1,LN_PASS(a2)
	move.l	LN_LOOP(a2),a1
	bsr	snd_fetch
	bra.s	.due
.stop:	clr.l	LN_PC(a2)
.n:	lea	LN_SIZE(a2),a2
	addq.w	#1,d2
.l1:	cmp.b	SND_PL+MP_NL(a5),d2
	blo	.l0
	tst.b	d4
	beq.s	.nx			; no new note (snd_keyon sets LN_NEW): no pass 2
	ifd	SND_PROF
	PFIN	3
	endc
	bsr	snd_place		; pass 2: the new notes take their channels
	ifd	SND_PROF
	PFOUT
	endc
.nx:	bsr.s	snd_next		; s3o7b: the next due tick
.np:	movem.l	(sp)+,d3-d4/a2
	rts

; snd_next (s3o7b, after a pass 1 and its pass 2): PX_LDUE = the song tick of the next due op of the
; lines not stopped, PX_GDUE of the next gate end of the keyed or suspended notes (none: MP_T, back
; after 65,536 ticks: a pass without work). Uses d0-d1/a1.
snd_next:
	movem.l	d2-d4,-(sp)
	move.w	SND_PL+MP_T(a5),d2
	addq.w	#1,d2			; from the next tick
	moveq	#-1,d0			; the least LN_DUE - that (unsigned)
	moveq	#-1,d4			; the least LN_GATE - that
	lea	SND_LN(a5),a1
	moveq	#0,d1
	move.b	SND_PL+MP_NL(a5),d1
	bra.s	.l1
.l0:	tst.l	LN_PC(a1)
	beq.s	.g
	move.w	LN_DUE(a1),d3
	sub.w	d2,d3
	cmp.w	d0,d3
	bhs.s	.g
	move.w	d3,d0
.g:	move.b	LN_KEY(a1),d3
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	or.b	LN_SUSP(a1),d3
	endc
	beq.s	.n
	move.w	LN_GATE(a1),d3
	sub.w	d2,d3
	cmp.w	d4,d3
	bhs.s	.n
	move.w	d3,d4
.n:	lea	LN_SIZE(a1),a1
.l1:	dbf	d1,.l0
	add.w	d2,d0
	move.w	d0,SND_PX+PX_LDUE(a5)
	add.w	d2,d4
	move.w	d4,SND_PX+PX_GDUE(a5)
	movem.l	(sp)+,d2-d4
	rts

; snd_keyon (pass 1): line d2 (record a2) has a note to key: its previous one ends (log 4); the audible
; ticks (aud or the gate, at most the next NOTE's distance); the sample (refplay.pick on the set's
; instrument map), the key-on period, the Paula volume (vol x scale x level, rounded), the priority
; (vol x scale x audible ticks; a multi lead set's notes first, in its order); LN_NEW for snd_place.
; Keeps a1 (the pending op); uses d0-d1.
snd_keyon:
	ifd	SND_PROF
	PFIN	9			; s3o7d: the alloc split (snd_keyon -> 9, snd_place stays 3)
	endc
	tst.b	LN_KEY(a2)
	beq.s	.k
	bsr	snd_end			; the line's next NOTE ends its note
.k:	bset	#0,LN_FR(a2)
	move.w	LN_AUD(a2),d0
	bne.s	.g			; the stream's aud: ceil(pack's fractional aud)
	bclr	#0,LN_FR(a2)
	move.w	LN_GATE(a2),d0
	sub.w	SND_PL+MP_T(a5),d0		; s3o7b: the gate's ticks
.g:	tst.b	(a1)
	bpl.s	.w			; END pending: aud or the gate (pack.load: the line's last note)
	move.w	LN_DUE(a2),d1		; s3o7b: the next NOTE's ticks
	sub.w	SND_PL+MP_T(a5),d1
	cmp.w	d1,d0
	bls.s	.w
	move.w	d1,d0			; the next NOTE ends it
	bclr	#0,LN_FR(a2)
.w:	move.w	d0,LN_AUD(a2)
	movem.l	d2-d3/a1/a3,-(sp)
	st	LN_SMP(a2)
	clr.l	LN_PER(a2)		; period, NEW, PVOL
	clr.l	LN_PRI(a2)
	lea	SND_SET,a3
	moveq	#0,d0
	move.b	LN_INSTR(a2),d0
	cmp.w	12(a3),d0
	bhs	.nk			; not in the map: no sample
	move.w	LN_INSTR(a2),d1		; s3o7d: the memo (LN_MKI): instrument, pitch, P64
	cmp.w	LN_MKI(a2),d1
	bne.s	.m0
	move.w	LN_P64(a2),d1
	cmp.w	LN_MKP(a2),d1
	bne.s	.m0
	move.b	LN_MSMP(a2),d0
	cmp.b	#$ff,d0
	beq.s	.m0
	moveq	#-1,d2			; a hit: its sample, its period
	bra.s	.s
.m0:	lea	224(a3,d0.w*8),a1	; its octave row
	moveq	#0,d1
	move.b	LN_PITCH(a2),d1
	divu.w	#12,d1			; the octave; else the nearest, the lower first
	moveq	#0,d2
.o:	move.w	d1,d3
	sub.w	d2,d3
	bmi.s	.o1
	cmp.w	#8,d3
	bhs.s	.o1
	move.b	(a1,d3.w),d0
	cmp.b	#$ff,d0
	bne.s	.s
.o1:	move.w	d1,d3
	add.w	d2,d3
	cmp.w	#8,d3
	bhs.s	.o2
	move.b	(a1,d3.w),d0
	cmp.b	#$ff,d0
	bne.s	.s
.o2:	addq.w	#1,d2
	cmp.w	#22,d2
	blo.s	.o
	bra	.nk
.s:	move.b	d0,LN_SMP(a2)
	move.w	12(a3),d1
	add.w	6(a3),d1
	lsl.w	#3,d1			; past the instrument map and the stream entries
	and.w	#$ff,d0
	lsl.w	#4,d0
	add.w	d0,d1
	lea	224(a3,d1.w),a3		; the sample entry
	move.l	a3,LN_SE(a2)
	tst.w	d2
	bpl.s	.m1
	move.w	LN_MPER(a2),d0		; s3o7d: the memo's period
	bra.s	.m2
.m1:	moveq	#0,d1
	move.b	12(a3),d1
	lsl.w	#6,d1
	sub.w	LN_P64(a2),d1
	move.w	10(a3),d0
	bsr	snd_per
	move.w	d0,LN_MPER(a2)		; s3o7d: the memo
	move.w	LN_INSTR(a2),LN_MKI(a2)
	move.w	LN_P64(a2),LN_MKP(a2)
	move.b	LN_SMP(a2),LN_MSMP(a2)
.m2:	move.w	d0,LN_PER(a2)
	moveq	#0,d0
	move.b	LN_VOL(a2),d0
	moveq	#0,d1
	move.b	13(a3),d1
	mulu.w	d1,d0			; vol x scale
	move.l	d0,d1
	mulu.w	LN_LEVEL(a2),d1
	add.l	#$8000,d1
	swap	d1			; the Paula volume, rounded (set v2)
	cmp.w	#64,d1
	bls.s	.v
	moveq	#64,d1
.v:	mulu.w	SND_LV+SL_ML,d1		; s4m1 (B6): x MUSIC's level / 4 (4 = the set's own balance)
	lsr.w	#2,d1
	move.b	d1,LN_PVOL(a2)
	mulu.w	LN_AUD(a2),d0		; the priority
	tst.b	SND_PL+MP_MULTI(a5)
	beq.s	.p
	moveq	#$11,d1
	and.b	LN_ROLE(a2),d1
	subq.b	#1,d1
	bne.s	.p
	move.b	LN_ROLE(a2),d1
	lsr.b	#5,d1
	and.l	#7,d1
	eor.w	#15,d1
	ror.l	#5,d1			; a multi lead set: above every priority, in its order
	move.l	d1,d0
.p:	move.l	d0,LN_PRI(a2)
.nk:	st	LN_NEW(a2)
	movem.l	(sp)+,d2-d3/a1/a3
	ifd	SND_PROF
	PFOUT
	endc
	rts

; snd_place (part B, pass 2): the new notes in key order (the priority, a multi lead set first; a tie:
; the lower line) take their channels (snd_alloc). s3o7a: ONE scan sorts them (a stable insertion into
; a list on the stack, 6 b each: LN_PRI.l, the channel the line owns.b ($ff none), the line.b) and
; gives snd_pool the owners' figures once per tick (VC_OMSK; MP_NN: notes to place, MP_GAP: the least
; next op's ticks + 1 of the lines not stopped, a pending END counts: B4a's). a0 = SND_BLK; uses
; d0-d2/a1.
snd_place:
	movem.l	d3-d7/a2-a4,-(sp)
	lea	-6*SND_LN_N(sp),sp
	move.l	sp,a3			; the list's end
	move.w	SND_PL+MP_VC+VC_OMSK(a5),d3	; AUD0's owner lines, AUD1's (d4)
	move.w	SND_PL+MP_VC+VC_SIZE+VC_OMSK(a5),d4
	moveq	#-1,d5			; AUD0's gap ($ffff none), AUD1's (d6)
	moveq	#-1,d6
	moveq	#0,d7			; their notes to place: AUD0's bits 8-15, AUD1's 0-7 (MP_NN)
	lea	SND_LN(a5),a2
	moveq	#0,d2
	bra.s	.l1
.l0:	move.w	d2,d1			; the entry's word: no owned channel
	btst	d2,d3
	beq.s	.o1
	tst.b	LN_NEW(a2)		; AUD0's owner
	beq.s	.g0
	add.w	#$100,d7
.g0:	tst.l	LN_PC(a2)
	beq.s	.nw
	move.w	LN_DUE(a2),d0		; the next op's ticks (s3o7b: LN_DUE - MP_T), the least
	sub.w	SND_PL+MP_T(a5),d0
	cmp.w	d5,d0
	bhs.s	.nw
	move.w	d0,d5
	bra.s	.nw
.o1:	or.w	#$ff00,d1
	btst	d2,d4
	beq.s	.nw
	sub.w	#$fe00,d1		; AUD1's owner: the word's high byte 1
	tst.b	LN_NEW(a2)
	beq.s	.g1
	addq.b	#1,d7
.g1:	tst.l	LN_PC(a2)
	beq.s	.nw
	move.w	LN_DUE(a2),d0
	sub.w	SND_PL+MP_T(a5),d0
	cmp.w	d6,d0
	bhs.s	.nw
	move.w	d0,d6
.nw:	tst.b	LN_NEW(a2)
	beq.s	.n
	move.l	LN_PRI(a2),d0		; after the entries of a priority not below it (a tie: the lower line)
	move.l	a3,a1
.i0:	cmp.l	sp,a1
	beq.s	.i1
	cmp.l	-6(a1),d0
	bls.s	.i1
	move.l	-6(a1),(a1)
	move.w	-2(a1),4(a1)
	subq.l	#6,a1
	bra.s	.i0
.i1:	move.l	d0,(a1)+
	move.w	d1,(a1)
	addq.l	#6,a3
.n:	lea	LN_SIZE(a2),a2
	addq.w	#1,d2
.l1:	cmp.b	SND_PL+MP_NL(a5),d2
	blo	.l0
	move.w	d5,SND_PL+MP_GAP(a5)
	move.w	d6,SND_PL+MP_GAP+2(a5)
	move.w	d7,SND_PL+MP_NN(a5)
	move.l	a3,d7			; the list's end (snd_alloc keeps d7 / a4)
	move.l	sp,a4
	bra.s	.p1
.p0:	moveq	#0,d2
	move.b	5(a4),d2		; the line
	move.b	4(a4),d4		; the channel it owns
	ext.w	d4
	bmi.s	.p2
	lea	SND_PL+MP_NN(a5),a1
	subq.b	#1,(a1,d4.w)		; its note is placed
.p2:	move.w	d2,d0
	mulu.w	#LN_SIZE,d0
	lea	SND_LN(a5),a2
	add.l	d0,a2
	sf	LN_NEW(a2)
	addq.l	#6,a4
	bsr.s	snd_alloc
.p1:	cmp.l	a4,d7
	bne.s	.p0
	lea	6*SND_LN_N(sp),sp
	movem.l	(sp)+,d3-d7/a2-a4
	rts

; snd_alloc: line d2 (record a2; d4.w the channel it owns or -1: VC_OMSK) places its
; new note (B4a's subset of m5-design 18.1): an owner on its
; channel (AUD0 the lead set, AUD1 the bass / tune; a borrower there is cut: log 2); the others: the pool
; (snd_pool); none: dropped (channel $FF). Then log 1. Uses d0-d1/d3-d6/a1/a3.
snd_alloc:
	clr.b	LN_SUS(a2)		; a3: set again below
	move.w	d4,d1			; the channel it owns, or -1
	bmi.s	.pool
	bne.s	.own			; AUD1's owner
	tst.b	SND_PL+MP_MULTI(a5)
	beq.s	.own
	bsr	snd_lead		; snd2: a multi lead set's note: AUD0, a satellite or dropped
	tst.w	d1
	bmi.s	.log			; dropped
	bne.s	.sat
.own:	bsr	snd_voice
	moveq	#2,d0
	bsr	snd_cut			; a borrower (or another owner) there: cut
	bsr	snd_vstart
	st	VC_OWNR(a3)
	bra.s	.log
.sat:	bsr	snd_voice		; a satellite: as the pool's (a tail, a keyed note there: cut)
	bra.s	.c
.pool:	bsr	snd_pool
	tst.w	d1
	bmi.s	.log			; none: dropped
	bsr	snd_voice
	cmp.w	#$200,d6
	bne.s	.c
	moveq	#0,d4			; a3: the hit suspends the keyed note there
	move.b	VC_LINE(a3),d4
	move.b	d4,d0
	addq.b	#1,d0
	move.b	d0,LN_SUS(a2)
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	mulu.w	#LN_SIZE,d4
	lea	SND_LN(a5),a1
	move.b	d2,d0
	addq.b	#1,d0
	move.b	d0,LN_SUSP(a1,d4.l)
	endc
	move.w	LN_AUD(a2),d0		; s3o7b: as the song tick
	add.w	SND_PL+MP_T(a5),d0
	move.w	d0,LN_GATE(a2)		; the hit ends at its audible end (a fractional one's ceil: pack's
					; expiry; s3b4b3: snd_end / snd_rsm log int(on + aud))
.c:	moveq	#2,d0
	bsr	snd_cut			; a tail, a keyed note, an owner's tail there: cut
	bsr	snd_vstart

.log:	move.b	d2,d0
	lsl.w	#8,d0
	move.b	d1,d0
	swap	d0
	move.w	#$0100,d0
	move.b	LN_SMP(a2),d0
	move.w	LN_PER(a2),d1
	bra	snd_nlog

; snd_lead (snd_alloc, snd2): a multi lead set's line d2 (record a2, AUD0's owner) -> d1.w its channel,
; pack's allocate_pinned (b1k9 + LEADMIN): AUD0 free, a borrower or the owner's tail there: 0. Else (a
; keyed set note o there) a satellite (channels 1-3 not owned, no effect, no set note, keyed or a tail):
; free (AUD3, AUD1, AUD2: the left first), else a tail, else a keyed note, the least priority (a tie: the
; lower channel). None: o keyed in this tick or equal losses: the author's order (the new note listed
; first: 0, o cut; else -1); else the lesser loss: 0 (o cut) iff o's audible ticks left < the new note's
; audible ticks, else -1 (dropped). Uses d0/d3-d6/a1/a3.
snd_lead:
	movem.l	d7/a4,-(sp)
	moveq	#0,d1
	lea	SND_PL+MP_VC(a5),a4	; AUD0's voice
	cmp.b	#$ff,VC_LINE(a4)
	beq	.x			; free
	tst.b	VC_OWNR(a4)
	beq	.x			; a borrower
	move.w	VC_AEND(a4),d0
	sub.w	SND_PL+MP_T(a5),d0
	ble	.x			; the owner's tail
	moveq	#-1,d7			; the best satellite (none), its class (d5), its key (d6)
	moveq	#-1,d5
	moveq	#1,d1
	lea	SND_PL+MP_VC+VC_SIZE(a5),a3
.a:	btst	d1,SND_PL+MP_OWN(a5)
	bne.s	.nx			; owned
	moveq	#0,d4
	move.b	VC_LINE(a3),d4
	cmp.b	#$ff,d4
	bne.s	.mu
	cmp.w	#2,d1
	blo.s	.f
	bsr	snd_dmaf
	tst.b	CH_OWN-CH_DMA(a1)
	bne.s	.nx			; an effect holds it
.f:	moveq	#0,d3			; free: the key AUD3 0, AUD1 1, AUD2 2
	moveq	#0,d4
	cmp.w	#3,d1
	beq.s	.cmp
	move.w	d1,d4
	bra.s	.cmp
.mu:	mulu.w	#LN_SIZE,d4
	lea	SND_LN(a5),a1
	add.l	d4,a1
	moveq	#$11,d0
	and.b	LN_ROLE(a1),d0
	subq.b	#1,d0
	beq.s	.nx			; a set note there
	move.l	LN_PRI(a1),d4
	moveq	#1,d3			; a tail
	move.w	VC_AEND(a3),d0
	sub.w	SND_PL+MP_T(a5),d0
	ble.s	.cmp
	moveq	#2,d3			; keyed
.cmp:	cmp.w	d5,d3
	bhi.s	.nx
	blo.s	.bt
	cmp.l	d6,d4
	bhs.s	.nx
.bt:	move.w	d3,d5
	move.l	d4,d6
	move.w	d1,d7
.nx:	lea	VC_SIZE(a3),a3
	addq.w	#1,d1
	cmp.w	#4,d1
	blo.s	.a
	move.w	d7,d1
	bpl.s	.x			; a satellite
	move.w	VC_AEND(a4),d0
	sub.w	SND_PL+MP_T(a5),d0	; o's audible ticks left (its loss if cut)
	moveq	#0,d3
	move.b	VC_LINE(a4),d3
	mulu.w	#LN_SIZE,d3
	lea	SND_LN(a5),a1
	add.l	d3,a1			; o's line
	cmp.w	LN_AUD(a1),d0
	beq.s	.or			; o keyed in this tick (a chord): the order
	cmp.w	LN_AUD(a2),d0
	beq.s	.or			; equal losses: the order
	blo.s	.ok			; o loses less: o cut
	bra.s	.dr
.or:	moveq	#-$20,d3		; the order (role bits 5-7): the lower wins
	and.b	LN_ROLE(a2),d3
	moveq	#-$20,d0
	and.b	LN_ROLE(a1),d0
	cmp.b	d0,d3
	blo.s	.ok
.dr:	moveq	#-1,d1			; dropped
	bra.s	.x
.ok:	moveq	#0,d1			; AUD0: o cut
.x:	movem.l	(sp)+,d7/a4
	rts

; snd_pool: line d2 (record a2), no owner -> d1.w = its channel or -1, d6.w = the class << 8 (0 free,
; 1 a tail, 2 an a3 cut, 3 a priority cut). pack's allocate_pinned for the non-owners (s3b4b): the pool =
; unowned channels no effect holds, owned ones in their rest (the owner's next note not in this tick,
; its note not audible); free (no music; an owner's tail counts) by the least key (the owner's next
; note before this note's audible end, the side differs, not the line's last channel, owned, the
; number); else a tail (past its audible end) by (the owner first, the side, its priority, the number);
; else the keyed note of least priority if below the new one's; a keyed hit only for a hit; else -1.
; Uses d0/d3-d6/a1/a3.
snd_pool:
	movem.l	d7/a4,-(sp)
	moveq	#-1,d5			; the best channel, its key, its priority
	move.w	#$7fff,d6
	moveq	#0,d7
	moveq	#0,d1
	lea	SND_PL+MP_VC(a5),a3	; s3o7d: channel d1's voice record, stepped (was snd_voice per channel)
.a:	moveq	#-1,d0			; no owner: no gap
	moveq	#0,d3
	btst	d1,SND_PL+MP_OWN(a5)
	beq.s	.un
	lea	SND_PL+MP_NN(a5),a1		; s3o7a: the owners' gap (snd_place): 0 while one's note waits
	tst.b	(a1,d1.w)
	bne	.nx			; the owner's note in this tick
	move.w	MP_GAP-MP_NN(a1,d1.w*2),d0
	beq	.nx
	cmp.b	#$ff,VC_LINE(a3)
	beq.s	.of
	tst.b	VC_OWNR(a3)
	beq.s	.mu			; a borrower holds it
	move.w	VC_AEND(a3),d4
	sub.w	SND_PL+MP_T(a5),d4
	bgt	.nx			; the owner's note is audible
.of:	moveq	#4,d3			; owned
	cmp.w	LN_AUD(a2),d0
	bhs.s	.k
	moveq	#36,d3			; the owner returns before this note's audible end
	bra.s	.k
.un:	cmp.b	#$ff,VC_LINE(a3)
	bne.s	.mu			; music holds it
	cmp.w	#2,d1
	blo.s	.k
	bsr	snd_dmaf
	tst.b	CH_OWN-CH_DMA(a1)
	bne	.nx			; an effect holds it
.k:	bsr	.sd
	cmp.b	LN_LAST(a2),d1
	beq.s	.ls
	addq.w	#8,d3
.ls:	add.w	d1,d3
	moveq	#0,d4
	bra.s	.cmp
.mu:	moveq	#0,d4			; music: its line's priority
	move.b	VC_LINE(a3),d4
	mulu.w	#LN_SIZE,d4
	lea	SND_LN(a5),a4
	add.l	d4,a4
	move.l	LN_PRI(a4),d4
	move.w	VC_AEND(a3),d3
	sub.w	SND_PL+MP_T(a5),d3
	bgt.s	.ky
	move.w	#$100,d3		; a tail
	cmp.w	LN_AUD(a2),d0
	bhs.s	.t
	add.w	#32,d3
.t:	bsr	.sd
	bra.s	.cmp
.ky:	tst.b	SND_PL+MP_MULTI(a5)	; snd2: a keyed lead-set note (a satellite): no music
	beq.s	.k3			; takes it (pack: prot)
	moveq	#$11,d3
	and.b	LN_ROLE(a4),d3
	subq.b	#1,d3
	beq.s	.nx
.k3:	move.w	#$300,d3		; keyed: a priority cut
	btst	#3,LN_ROLE(a4)
	bne.s	.kh
	btst	#3,LN_ROLE(a2)
	beq.s	.cmp
	move.w	#$200,d3		; a hit over a keyed non-hit: a3 (any priority)
	bra.s	.cmp
.kh:	btst	#3,LN_ROLE(a2)
	beq.s	.nx			; a keyed hit: only a hit takes it
.cmp:	cmp.w	d6,d3
	bhi.s	.nx
	blo.s	.bt
	cmp.l	d7,d4
	bhs.s	.nx
.bt:	move.w	d3,d6
	move.l	d4,d7
	move.w	d1,d5
.nx:	lea	VC_SIZE(a3),a3
	addq.w	#1,d1
	cmp.w	#4,d1
	blo	.a
	move.w	d5,d1
	bmi.s	.x
	cmp.w	#$300,d6
	blo.s	.x
	cmp.l	LN_PRI(a2),d7
	blo.s	.x			; below the new note's priority: cut
	moveq	#-1,d1			; else dropped
.x:	and.w	#$ff00,d6
	movem.l	(sp)+,d7/a4
	rts
.sd:	move.w	d1,d0			; + 16: the side differs (1: a right channel, AUD1 / AUD2)
	lsr.w	#1,d0
	eor.w	d1,d0
	and.b	#1,d0
	cmp.b	LN_SIDE(a2),d0
	beq.s	.s1
	add.w	#16,d3
.s1:	rts

; snd_voice: d1.w a channel -> a3 = its voice record. Uses d0.
snd_voice:
	move.w	d1,d0
	mulu.w	#VC_SIZE,d0
	lea	SND_PL+MP_VC(a5),a3
	add.w	d0,a3
	rts

; snd_cut: the music voice a3 (channel d1), if any, loses its channel; d0.b = the event (2: to music,
; 5: to an effect): logged (its line, sample, period); its line's note unkeyed; the voice free
; (VC_TAIL if it sounded). Preserves all.
snd_cut:
	cmp.b	#$ff,VC_LINE(a3)
	beq.s	.x
	movem.l	d0-d1/a1,-(sp)
	lsl.w	#8,d0
	move.b	VC_SMP(a3),d0
	swap	d0
	move.b	VC_LINE(a3),d0
	lsl.w	#8,d0
	move.b	d1,d0
	swap	d0
	moveq	#0,d1
	move.b	VC_LINE(a3),d1
	mulu.w	#LN_SIZE,d1
	lea	SND_LN(a5),a1
	sf	LN_KEY(a1,d1.l)
	st	LN_CH(a1,d1.l)
	move.w	VC_PER(a3),d1
	bsr	snd_nlog
	st	VC_LINE(a3)
	cmp.b	#2,VC_ST(a3)
	blo.s	.s
	st	VC_TAIL(a3)
.s:	clr.b	VC_ST(a3)
	movem.l	(sp)+,d0-d1/a1
.x:	rts

; snd_vstart: line d2 (record a2) starts its note on channel d1 (voice a3): the voice record, then the
; two-tick start as B3: DMA off: registers and DMA on now; DMA on: DMA off now, the start at the next
; tick (snd_voices). No sample: VOL 0. Preserves all.
snd_vstart:
	movem.l	d0-d1/a1/a4,-(sp)
	ifd	SND_PROF
	PFIN	4
	endc
	move.b	d1,LN_CH(a2)
	move.b	d1,LN_LAST(a2)
	st	LN_KEY(a2)
	bset	d1,SND_PL+MP_AM(a5)		; s3o7b: the voice has work
	move.b	d2,VC_LINE(a3)
	sf	VC_OWNR(a3)
	sf	VC_TAIL(a3)
	sf	VC_LOOP(a3)
	clr.b	VC_FX(a3)
	move.w	SND_PL+MP_T(a5),d0
	add.w	LN_AUD(a2),d0
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	tst.b	LN_RSM(a2)
	beq.s	.ae
	move.w	LN_AEND(a2),d0		; a3's resume: its audible end
	endc
.ae:	move.w	d0,LN_AEND(a2)
	move.w	d0,VC_AEND(a3)
	move.b	LN_SMP(a2),VC_SMP(a3)
	move.w	LN_PER(a2),VC_PER(a3)
	moveq	#0,d0
	move.b	LN_PVOL(a2),d0
	move.w	d0,VC_VOL(a3)
	move.l	#SND_BLK+SB_ZERO,VC_LPTR(a3)
	move.w	#1,VC_LLEN(a3)
	lea	CUSTOM,a4
	cmp.b	#$ff,LN_SMP(a2)
	beq.s	.mute
	move.l	LN_SE(a2),a1
	move.l	(a1),d0
	add.l	#SND_SET,d0
	move.l	d0,VC_PTR(a3)
	move.w	4(a1),VC_LEN(a3)
	tst.w	8(a1)
	beq.s	.os			; a one-shot: then the silent loop
	moveq	#0,d0
	move.w	6(a1),d0
	add.l	d0,d0
	add.l	VC_PTR(a3),d0
	move.l	d0,VC_LPTR(a3)
	move.w	8(a1),VC_LLEN(a3)
	st	VC_LOOP(a3)
.os:
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	tst.b	LN_RSM(a2)
	beq.s	.o2
	move.l	VC_LPTR(a3),VC_PTR(a3)	; a3's resume: from the loop start (a one-shot: silent)
	move.w	VC_LLEN(a3),VC_LEN(a3)
	endc
.o2:	bsr	snd_vfx0		; s3b4b2: env_vol, tremolo, pitch at this tick
	bsr	snd_dmaf		; a1 = the channel's DMA flag
	btst	d1,SND_BLK+SB_DOFF
	bne.s	.off			; a stop's DMA still on: as a sounding one
	tst.b	(a1)
	beq.s	.now
.off:
	moveq	#0,d0
	bset	d1,d0
	move.w	d0,DMACON(a4)		; it sounds: DMA off now, the start at the next tick
	sf	(a1)
	move.b	#1,VC_ST(a3)
	bra.s	.x
.now:	bsr.s	snd_vregs
	bra.s	.x
.mute:	clr.b	VC_ST(a3)
	move.w	d1,d0
	lsl.w	#4,d0
	clr.w	AUD0VOL(a4,d0.w)
.x:	movem.l	(sp)+,d0-d1/a1/a4
	ifd	SND_PROF
	PFOUT
	endc
	rts

; snd_vregs: channel d1, voice a3, a4 = CUSTOM, a1 = its DMA flag: AUDxLC, LEN, PER, VOL, DMA on;
; state 2. Uses d0.
snd_vregs:
	move.l	a1,-(sp)
	move.w	d1,d0
	lsl.w	#4,d0
	lea	AUD0LC(a4,d0.w),a1
	move.l	VC_PTR(a3),(a1)
	move.w	VC_LEN(a3),4(a1)
	move.w	VC_PER(a3),6(a1)
	move.w	VC_VOL(a3),8(a1)
	move.l	(sp)+,a1
	moveq	#0,d0
	bset	d1,d0
	bset	#15,d0
	move.w	d0,DMACON(a4)
	st	(a1)
	move.b	#2,VC_ST(a3)
	rts

; snd_voices (part A, after the gates): a pending start (state 1): registers and DMA on; a started
; voice (state 2): its loop (or the silent loop) as Paula's next pointer. s3o7b: only the voices in
; MP_AM; an idle one (state 0 / 3; no effects or no line) leaves it until snd_vstart. Uses d0-d1/a1.
snd_voices:
	movem.l	a3-a4,-(sp)
	lea	CUSTOM,a4
	lea	SND_PL+MP_VC(a5),a3
	moveq	#0,d1
.v:	btst	d1,SND_PL+MP_AM(a5)
	beq.s	.n
	bsr	snd_vfx			; s3b4b2: env_vol, tremolo, pitch
	move.b	VC_ST(a3),d0
	subq.b	#1,d0
	bne.s	.s2
	bsr	snd_dmaf
	bsr.s	snd_vregs
	bra.s	.n
.s2:	subq.b	#1,d0
	bne.s	.i
	move.w	d1,d0
	lsl.w	#4,d0
	lea	AUD0LC(a4,d0.w),a1
	move.l	VC_LPTR(a3),(a1)
	move.w	VC_LLEN(a3),4(a1)
	move.b	#3,VC_ST(a3)
.i:	tst.b	VC_FX(a3)
	beq.s	.c
	cmp.b	#$ff,VC_LINE(a3)
	bne.s	.n
.c:	bclr	d1,SND_PL+MP_AM(a5)		; idle: nothing to do until snd_vstart
.n:	lea	VC_SIZE(a3),a3
	addq.w	#1,d1
	cmp.w	#4,d1
	blo.s	.v
	movem.l	(sp)+,a3-a4
	rts

; snd_koff: line d2's (record a2) keyed note leaves its channel: a looped sample goes to the silent loop
; at VOL 0, a one-shot plays out onto it; a pending start is dropped. Preserves all.
snd_koff:
	movem.l	d0-d1/a1/a3,-(sp)
	moveq	#0,d1
	move.b	LN_CH(a2),d1
	st	LN_CH(a2)
	cmp.b	#4,d1
	bhs.s	.x
	move.w	d1,d0
	mulu.w	#VC_SIZE,d0
	lea	SND_PL+MP_VC(a5),a3
	add.w	d0,a3
	cmp.b	VC_LINE(a3),d2
	bne.s	.x			; not its voice (cut)
	st	VC_LINE(a3)
	move.b	VC_ST(a3),d0
	clr.b	VC_ST(a3)
	subq.b	#2,d0
	bmi.s	.x			; idle, or a start pending: nothing sounds
	st	VC_TAIL(a3)
	lsl.w	#4,d1
	lea	CUSTOM+AUD0LC,a1
	add.w	d1,a1
	move.l	#SND_BLK+SB_ZERO,(a1)	; the silent loop as Paula's next pointer
	move.w	#1,4(a1)
	tst.b	VC_LOOP(a3)
	beq.s	.x
	clr.w	8(a1)			; a looped sample: VOL 0
.x:	movem.l	(sp)+,d0-d1/a1/a3
	rts

; snd_fxmus (snd_cmd): AUD2 and AUD3 both hold music, no effect -> Z set: AUD2, clear: AUD3 (pack's
; allocate_pinned: a tail before a keyed note, then the lower priority; a tie: AUD2). a0 = SND_BLK;
; uses d1/d3-d4.
snd_fxmus:
	movem.l	d0/d2/a1/a3,-(sp)
	move.l	SB_TICKS(a0),d1
	sub.l	SND_NLOG+4,d1		; this tick's song tick
	lea	SND_PL+MP_VC+2*VC_SIZE(a5),a3
	bsr.s	.k
	move.w	d3,d2
	move.l	d4,d0			; AUD2's
	lea	VC_SIZE(a3),a3
	bsr.s	.k
	cmp.w	d3,d2
	blo.s	.a2
	bhi.s	.a3
	cmp.l	d4,d0
	bls.s	.a2			; a tie: AUD2
.a3:	moveq	#1,d1			; Z clear: AUD3
	bra.s	.x
.a2:	moveq	#0,d1			; Z set: AUD2
.x:	movem.l	(sp)+,d0/d2/a1/a3	; (movem keeps the flags)
	rts
.k:	moveq	#0,d4			; a3 a voice -> d3.w 1: keyed (audible), d4.l its line's priority
	move.b	VC_LINE(a3),d4
	mulu.w	#LN_SIZE,d4
	lea	SND_LN(a5),a1
	move.l	LN_PRI(a1,d4.l),d4
	move.w	VC_AEND(a3),d3
	sub.w	d1,d3
	sgt	d3
	and.w	#1,d3
	rts

; snd_fxlog: the effect of record a2 (channel d2): note-log event d1.b (1 start, 4 end, 5 cut by an
; effect), line $FF, sample = its phrase entry index (byte 13), its period. Preserves all.
snd_fxlog:
	movem.l	d0-d1,-(sp)
	move.w	#$ff00,d0
	move.b	d2,d0
	swap	d0
	move.b	d1,d0
	lsl.w	#8,d0
	move.b	13(a2),d0
	move.w	CH_PER(a2),d1
	bsr	snd_nlog
	movem.l	(sp)+,d0-d1
	rts

; snd_fxtake (snd_cmd): an effect starts on channel d2 (record a2): an effect there is cut (log 5), a
; music voice too (log 5, its line unkeyed); a channel that may still sound music starts with DMA off
; (B3's sounding path, CH_ST 3). Preserves all.
snd_fxtake:
	movem.l	d0-d1/a3,-(sp)
	btst	d2,SND_BLK+SB_DOFF
	beq.s	.f
	st	CH_DMA(a2)		; a stop's DMA still on: B3's sounding path
	move.b	#3,CH_ST(a2)
.f:	tst.b	CH_OWN(a2)
	beq.s	.m
	moveq	#5,d1
	bsr	snd_fxlog
.m:	move.w	d2,d1
	bsr	snd_voice
	moveq	#5,d0
	bsr	snd_cut
	tst.b	VC_TAIL(a3)
	beq.s	.x
	sf	VC_TAIL(a3)
	tst.b	CH_ST(a2)
	bne.s	.x
	move.b	#3,CH_ST(a2)
.x:	movem.l	(sp)+,d0-d1/a3
	rts

; snd_doff (snd_engine, first): a0 = SND_BLK. The channels a stop gave VOL 0 last tick (SB_DOFF):
; DMA off now, their DMA flags cleared; after a $00 (SB_D00) DMACONR into SB_DMAR. Uses d0-d2/a1.
snd_doff:
	moveq	#0,d0
	move.b	SB_DOFF(a0),d0
	beq.s	.x
	clr.b	SB_DOFF(a0)
	move.w	d0,CUSTOM+DMACON	; bit 15 clear: these channels' DMA off
	move.w	d0,d2
	moveq	#0,d1
.c:	btst	d1,d2
	beq.s	.n
	bsr	snd_dmaf
	sf	(a1)
.n:	addq.w	#1,d1
	cmp.w	#4,d1
	blo.s	.c
	tst.b	SB_D00(a0)
	beq.s	.x
	sf	SB_D00(a0)
	move.w	CUSTOM+DMACONR,SB_DMAR(a0)
.x:	rts

	ifd	SND_DIAG
; snd_dg (snd_tick): d0.w = CIA-B timer B's count (high, low, high again until the highs agree).
; Uses d1.
snd_dg:
.r:	move.b	CIAB_TBHI,d1
	move.b	CIAB_TBLO,d0
	cmp.b	CIAB_TBHI,d1
	bne.s	.r
	lsl.w	#8,d1
	and.w	#$ff,d0
	or.w	d1,d0
	rts
	endc
	ifd	SND_PROF
	ifgt	PF_ST+16-SND_NLOG
	fail	"sndplay.s: SND_PROF's state overlaps the note log"
	endc
; s3d6 SND_PROF (snd.s): snd_pfs (snd_tick, before the engine): the next record cleared, section 9,
; the null pair (section 0), the stamp. snd_pfe (after it): the time left to the current section;
; the record's song tick, song, lines. snd_pfin (PFIN n: n on the stack as a long): the time so far
; to the current section, n over it. snd_pfout (PFOUT): the same, the one before back. Each
; preserves every register and the CCR. snd_pfc: the charge (uses d0-d1/a0); snd_pft: the stamp.
snd_pfs:
	movem.l	d0-d1/a0,-(sp)
	moveq	#3,d0
	addq.b	#1,PF_IDX
	and.b	PF_IDX,d0
	move.b	d0,PF_IDX
	mulu.w	#PF_RSZ,d0
	lea	PF_REC,a0
	add.l	d0,a0
	move.l	a0,PF_PTR
	moveq	#PF_RSZ/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	move.l	PF_PTR,a0
	move.w	SND_BLK+SB_TICKS+2,(a0)
	move.b	#9,PF_CUR
	clr.b	PF_SP
	st	PF_ON
	bsr	snd_pft
	movem.l	(sp)+,d0-d1/a0
	PFIN	0
	PFOUT
	rts
snd_pfe:
	move.w	sr,-(sp)
	movem.l	d0-d1/a0,-(sp)
	bsr	snd_pfc
	sf	PF_ON
	move.l	PF_PTR,a0
	move.w	SND_PL+MP_T(a5),2(a0)
	move.b	SND_PL+MP_SONG(a5),34(a0)
	move.b	SND_PL+MP_NL(a5),35(a0)
	movem.l	(sp)+,d0-d1/a0
	move.w	(sp)+,sr
	rts
snd_pfin:
	move.w	sr,-(sp)
	movem.l	d0-d1/a0,-(sp)
	tst.b	PF_ON
	beq.s	.x
	bsr	snd_pfc
	moveq	#0,d0
	move.b	PF_SP,d0
	cmp.b	#6,d0
	bhs.s	.f			; the stack full: never expected
	lea	PF_STK,a0
	move.b	PF_CUR,(a0,d0.w)
	addq.b	#1,PF_SP
.f:	move.b	21(sp),PF_CUR		; n: 12 (regs) + 2 (sr) + 4 (return) + 3
	bsr	snd_pft
.x:	movem.l	(sp)+,d0-d1/a0
	move.w	(sp)+,sr
	rts
snd_pfout:
	move.w	sr,-(sp)
	movem.l	d0-d1/a0,-(sp)
	tst.b	PF_ON
	beq.s	.x
	bsr	snd_pfc
	moveq	#0,d0
	move.b	PF_SP,d0
	beq.s	.e			; the stack empty: never expected
	subq.b	#1,d0
	move.b	d0,PF_SP
	lea	PF_STK,a0
	move.b	(a0,d0.w),PF_CUR
.e:	bsr.s	snd_pft
.x:	movem.l	(sp)+,d0-d1/a0
	move.w	(sp)+,sr
	rts
snd_pfc:
.r:	move.b	CIAB_TBHI,d1
	move.b	CIAB_TBLO,d0
	cmp.b	CIAB_TBHI,d1
	bne.s	.r
	lsl.w	#8,d1
	and.w	#$ff,d0
	or.w	d1,d0
	move.w	PF_LAST,d1
	sub.w	d0,d1
	bpl.s	.p
	add.w	#SND_TB,d1		; it reloaded meanwhile
.p:	move.l	PF_PTR,a0
	moveq	#0,d0
	move.b	PF_CUR,d0
	add.w	d1,4(a0,d0.w*2)
	addq.b	#1,24(a0,d0.w)
	rts
snd_pft:
.r:	move.b	CIAB_TBHI,d1
	move.b	CIAB_TBLO,d0
	cmp.b	CIAB_TBHI,d1
	bne.s	.r
	lsl.w	#8,d1
	and.w	#$ff,d0
	or.w	d1,d0
	move.w	d0,PF_LAST
	rts
	endc

; snd_vfx0 (snd_vstart, s3b4b2): voice a3's effects from line a2's note: env_vol (set v2 sampx, the
; pool), the tremolo (lag, depth, wave), the pitch (the NOTE's porta / changes: LN_FR bits 2-3, LN_FXO);
; k = 0 at the key-on (a3's resume: the note's key-on; the tremolo's phase restarts, refplay.loop_part);
; VC_VOL / VC_PER at this tick. Preserves all.
snd_vfx0:
	movem.l	d0-d5/a0-a1,-(sp)
	ifd	SND_PROF
	PFIN	5
	endc
	move.b	LN_PVOL(a2),VC_BVOL(a3)
	move.w	SND_BLK+SB_TICKS+2,d5
	sub.w	SND_NLOG+6,d5		; T: this tick (the note log's)
	move.w	d5,VC_TON(a3)
	move.w	d5,d0
	ifd	SND_RSM		; s4r1 e0: the old a3 resume only with SND_RSM
	tst.b	LN_RSM(a2)
	beq.s	.on
	move.w	LN_AEND(a2),d0		; a3's resume: the note's key-on tick
	sub.w	LN_AUD(a2),d0
	endc
.on:	move.w	d0,VC_ON(a3)
	lea	SND_SET,a0
	moveq	#0,d0
	move.w	30(a0),d0		; xo: the extension
	moveq	#0,d1
	move.w	6(a0,d0.l),d1		; sampx
	moveq	#0,d2
	move.b	LN_SMP(a2),d2
	lsl.w	#3,d2
	add.l	d2,d1
	lea	(a0,d1.l),a1		; the sample's sampx entry
	moveq	#0,d1
	move.w	(a1),d1			; env offset ($ffff none)
	cmp.w	#$ffff,d1
	beq.s	.t
	moveq	#0,d2
	move.w	10(a0,d0.l),d2		; the pool
	add.l	d2,d1
	add.l	a0,d1
	move.l	d1,VC_ENV(a3)
	move.w	2(a1),VC_ENN(a3)
	beq.s	.t
	bset	#0,VC_FX(a3)
.t:	moveq	#0,d1
	move.b	4(a1),d1		; tremolo lag (1/100 s)
	beq.s	.p
	move.b	6(a1),VC_TW(a3)		; wave
	beq.s	.p
	move.l	#131235,d2		; 2 x 65536 x 100 / TICK_HZ
	divu.l	d1,d2
	addq.l	#1,d2
	lsr.l	#1,d2
	move.w	d2,VC_PI(a3)		; the phase step per tick
	move.b	5(a1),d1
	move.w	d1,VC_TD(a3)		; depth (0.25 dB)
	move.b	VC_BVOL(a3),d2		; s3o7d: the gain cache's key: BVOL, depth
	lsl.w	#8,d2
	move.b	d1,d2
	cmp.w	VC_TK(a3),d2
	bne.s	.tg
	tst.b	VC_TG(a3)
	bne.s	.tk			; the same key: the cache holds
.tg:	move.w	d2,VC_TK(a3)
	addq.b	#1,VC_TG(a3)		; a new generation
	bne.s	.tk
	move.l	VC_TCP(a3),a0		; it wrapped: the cache cleared, generation 1
	moveq	#TC_SIZE/4-1,d2
.tc:	clr.l	(a0)+
	dbf	d2,.tc
	clr.w	(a0)
	move.b	#1,VC_TG(a3)
.tk:	bset	#1,VC_FX(a3)
	clr.w	VC_PH(a3)		; s3o7c: the phase 0 at VC_TON (d5)
	move.w	d5,VC_TT(a3)
	move.w	#$ffff,VC_W(a3)		; no w yet
.p:	moveq	#$0c,d0
	and.b	LN_FR(a2),d0
	beq.s	.v
	or.b	d0,VC_FX(a3)		; porta / changes
	moveq	#0,d0
	move.w	LN_FXO(a2),d0
	add.l	SND_PL+MP_STR(a5),d0
	move.l	d0,VC_NOTE(a3)
	moveq	#0,d1
	move.b	LN_PITCH(a2),d1
	lsl.w	#6,d1
	add.b	LN_KF(a2),d1		; kf < 64: no carry
	move.w	d1,VC_BP(a3)
	move.w	d1,VC_PB(a3)		; s3o7c: snd_fxpit's state: no change applied yet
	clr.w	VC_PT0(a3)
	move.l	d0,a1			; VC_NOTE
	moveq	#0,d2
	btst	#2,VC_FX(a3)
	beq.s	.p1
	move.l	a1,d2			; the NOTE's porta
	addq.l	#6,a1
.p1:	move.l	d2,VC_PP(a3)
	moveq	#0,d2
	btst	#3,VC_FX(a3)
	beq.s	.p2
	move.b	(a1)+,d2		; the changes' count
.p2:	move.w	d2,VC_CN(a3)
	move.l	a1,VC_CP(a3)
	bsr	snd_fxpit
	move.w	d1,VC_P64(a3)
	cmp.w	LN_P64(a2),d1
	beq.s	.v			; the key-on period stands
	neg.w	d1
	move.l	LN_SE(a2),a1
	moveq	#0,d0
	move.b	12(a1),d0
	lsl.w	#6,d0
	add.w	d0,d1			; ref x 64 - p
	move.w	10(a1),d0
	bsr	snd_per
	move.w	d0,VC_PER(a3)
.v:	moveq	#3,d0
	and.b	VC_FX(a3),d0
	beq.s	.x
	bsr	snd_fxvol
	move.w	d0,VC_VOL(a3)
.x:	movem.l	(sp)+,d0-d5/a0-a1
	ifd	SND_PROF
	PFOUT
	endc
	rts

; snd_vfx (snd_voices, s3b4b2): voice a3 on channel d1 (a4 = CUSTOM) with effects: VOL (env_vol,
; tremolo) and PER (porta, changes) at this tick; the registers when it plays (state 2-3; state 1:
; snd_vregs writes them). s3o7d: T from PX_T (snd_gates); uses d0/d2/a1 (the engine's), keeps the rest.
snd_vfx:
	tst.b	VC_FX(a3)
	beq	.r
	cmp.b	#$ff,VC_LINE(a3)
	beq	.r
	ifd	SND_PROF
	PFIN	5
	endc
	movem.l	d1/d3-d5,-(sp)		; s3o7d: d1 first (the channel at 2(sp))
	move.w	SND_PX+PX_T(a5),d5	; T (s3o7d: snd_gates')
	moveq	#3,d0
	and.b	VC_FX(a3),d0
	beq.s	.p
	bsr	snd_fxvol
	cmp.w	VC_VOL(a3),d0
	beq.s	.p
	move.w	d0,VC_VOL(a3)
	cmp.b	#2,VC_ST(a3)
	blo.s	.p
	move.w	2(sp),d1		; the channel (the saved d1)
	lsl.w	#4,d1
	move.w	d0,AUD0VOL(a4,d1.w)
.p:	moveq	#$0c,d0
	and.b	VC_FX(a3),d0
	beq.s	.x
	bsr	snd_fxpit
	cmp.w	VC_P64(a3),d1
	beq.s	.x
	move.w	d1,VC_P64(a3)
	neg.w	d1
	moveq	#0,d0
	move.b	VC_LINE(a3),d0
	mulu.w	#LN_SIZE,d0
	lea	SND_LN(a5),a1
	move.l	LN_SE(a1,d0.l),a1	; the sample entry
	moveq	#0,d0
	move.b	12(a1),d0
	lsl.w	#6,d0
	add.w	d0,d1			; ref x 64 - p
	move.w	10(a1),d0
	bsr	snd_per
	move.w	d0,VC_PER(a3)
	cmp.b	#2,VC_ST(a3)
	blo.s	.x
	move.w	2(sp),d1
	lsl.w	#4,d1
	move.w	d0,AUD0LC+6(a4,d1.w)	; AUDxPER
.x:	movem.l	(sp)+,d1/d3-d5
	ifd	SND_PROF
	PFOUT
	endc
.r:	rts

; snd_fxpit: voice a3's pitch (1/64 semitone) at tick d5 as refplay.pitch_at: the NOTE's pitch and
; porta, then each change due (dt <= k): its note, kf, porta; a porta slides from 'from' toward 'to'
; by per_tick (x 16 in the stream) a tick since its start, int(). -> d1.w; uses d0/d2-d4/a1.
snd_fxpit:
	move.w	d5,d2
	sub.w	VC_ON(a3),d2		; k
	move.w	VC_CN(a3),d4		; s3o7c: from the next change not yet applied (k only grows)
	beq.s	.s
	move.l	VC_CP(a3),a1		; changes: dt.w, note, kf, has_porta [, porta 6]
.c0:	cmp.w	(a1),d2
	blo.s	.st			; not due yet (in dt order)
	move.w	(a1),VC_PT0(a3)
	moveq	#0,d1
	move.b	2(a1),d1
	lsl.w	#6,d1
	add.b	3(a1),d1
	move.w	d1,VC_PB(a3)
	moveq	#0,d0
	tst.b	4(a1)
	beq.s	.c2
	move.l	a1,d0
	addq.l	#5,d0
	addq.l	#6,a1
.c2:	move.l	d0,VC_PP(a3)
	addq.l	#5,a1
	subq.w	#1,d4
	bne.s	.c0
.st:	move.l	a1,VC_CP(a3)
	move.w	d4,VC_CN(a3)
.s:	move.w	VC_PB(a3),d1
	move.l	VC_PP(a3),d0
	beq.s	.x
	move.l	d0,a1
	sub.w	VC_PT0(a3),d2		; ticks since the porta's start
	move.w	2(a1),d1		; to
	move.w	4(a1),d4		; per_tick x 16
	beq.s	.x
	move.w	(a1),d0			; from
	cmp.w	d0,d1
	beq.s	.x
	mulu.w	d2,d4
	ext.l	d0
	asl.l	#4,d0
	ext.l	d1
	asl.l	#4,d1
	cmp.l	d0,d1
	blt.s	.dn
	add.l	d4,d0			; up: min(to, from + n d)
	cmp.l	d1,d0
	ble.s	.f
	move.l	d1,d0
	bra.s	.f
.dn:	sub.l	d4,d0			; down: max(to, from - n d)
	cmp.l	d1,d0
	bge.s	.f
	move.l	d1,d0
.f:	asr.l	#4,d0			; int() (pitches > 0)
	move.w	d0,d1
.x:	rts

; snd_fxvol: voice a3's Paula volume at tick d5 as refplay.Channel.play: VC_BVOL, then the tremolo
; round(v x 10^(-depth x w / 20)) (w: tri 1 - |1 - 2 ph|, square ph >= 1/2; ph = (T - VC_TON) x VC_PI),
; then the envelope round(v x env[min(k, n - 1)] / 64) (half to even, np.round). -> d0.w; uses d1-d4/a1.
snd_fxvol:
	moveq	#0,d0
	move.b	VC_BVOL(a3),d0
	btst	#1,VC_FX(a3)
	beq	.e
	move.w	d5,d2			; s3o7c: the phase kept: VC_PH at tick VC_TT, + VC_PI a tick
	sub.w	VC_TT(a3),d2
	beq.s	.ph			; this tick's again
	move.w	d5,VC_TT(a3)
	subq.w	#1,d2
	bne.s	.pm
	move.w	VC_PI(a3),d2
	add.w	d2,VC_PH(a3)
	bra.s	.ph
.pm:	move.w	d5,d2			; another step: (T - VC_TON) x VC_PI
	sub.w	VC_TON(a3),d2
	mulu.w	VC_PI(a3),d2
	move.w	d2,VC_PH(a3)
.ph:	move.w	VC_PH(a3),d2		; the phase (low word)
	cmp.b	#2,VC_TW(a3)
	bne.s	.tri
	and.w	#$8000,d2
	lsr.w	#7,d2			; square: w x 256 = 0 or 256
	bra.s	.w
.tri:	lsr.w	#7,d2			; ph x 512
	cmp.w	#256,d2
	bls.s	.w
	neg.w	d2
	add.w	#512,d2			; (1 - |1 - 2 ph|) x 256
.w:	cmp.w	VC_W(a3),d2		; s3o7c: the last tick's w: its volume
	bne.s	.wn
	move.w	VC_TV(a3),d0
	bra.w	.e			; s3o7d: .w (the gain cache's code between)
.wn:	move.w	d2,VC_W(a3)
	move.l	VC_TCP(a3),a1		; s3o7d: the gain cache: this w's volume in this generation
	move.b	(a1,d2.w*2),d3
	cmp.b	VC_TG(a3),d3
	bne.s	.cm
	moveq	#0,d0
	move.b	1(a1,d2.w*2),d0
	bra.s	.tv
.cm:	mulu.w	VC_TD(a3),d2
	mulu.w	#8164,d2		; dB/4 x 256 -> 1/768 octave at 2^16 (768 / 6.0206 / 1024)
	add.l	#$8000,d2
	clr.w	d2
	swap	d2			; u: the attenuation, 1/768 octave
	divu.w	#768,d2
	move.l	d2,d3
	swap	d3			; r
	moveq	#15,d4
	add.w	d2,d4			; the shift: 15 + q
	tst.w	d3
	beq.s	.g
	addq.w	#1,d4			; 2^(-r/768) = 2^((768 - r) / 768) / 2
	neg.w	d3
	add.w	#768,d3
.g:	moveq	#63,d2
	and.w	d3,d2
	lsr.w	#6,d3
	lea	snd_t12(pc),a1
	move.w	(a1,d3.w*2),d3
	lea	snd_t64(pc),a1
	mulu.w	(a1,d2.w*2),d3		; at 2^30
	add.l	#$4000,d3
	moveq	#15,d2
	lsr.l	d2,d3			; at 2^15
	mulu.w	d3,d0
	cmp.w	#23,d4
	bhs.s	.z
	moveq	#1,d2
	lsl.l	d4,d2
	lsr.l	#1,d2
	add.l	d2,d0			; rounded
	lsr.l	d4,d0
	bra.s	.ts
.z:	moveq	#0,d0
.ts:	move.w	VC_W(a3),d2		; s3o7d: into the gain cache
	move.b	VC_TG(a3),d3
	lsl.w	#8,d3
	move.b	d0,d3
	move.l	VC_TCP(a3),a1
	move.w	d3,(a1,d2.w*2)
.tv:	move.w	d0,VC_TV(a3)		; s3o7c: for the same w
.e:	btst	#0,VC_FX(a3)
	beq.s	.x
	move.w	d5,d2
	sub.w	VC_ON(a3),d2		; k
	cmp.w	VC_ENN(a3),d2
	blo.s	.k
	move.w	VC_ENN(a3),d2
	subq.w	#1,d2			; the last value holds
.k:	move.l	VC_ENV(a3),a1
	moveq	#0,d3
	move.b	(a1,d2.w),d3
	mulu.w	d3,d0			; v x env
	move.w	d0,d2
	add.w	#32,d0
	lsr.w	#6,d0
	and.w	#127,d2
	cmp.w	#32,d2
	bne.s	.x
	subq.w	#1,d0			; a tie with an even floor: half to even
.x:	rts

; snd_per: d0.w the sample's period at its ref pitch, d1.w = ref x 64 - p64 (1/64 semitone) -> d0.l the
; key-on period, round(period x 2^(d1 / 768)), at least 124 (refplay PMIN). Uses d1-d2/a1.
snd_per:
	move.l	d3,-(sp)
	ext.l	d1
	divs.w	#768,d1
	move.l	d1,d2
	swap	d2			; the remainder
	tst.w	d2
	bpl.s	.r
	add.w	#768,d2
	subq.w	#1,d1			; q = floor(d1 / 768)
.r:	moveq	#63,d3
	and.w	d2,d3			; k
	lsr.w	#6,d2			; s
	lea	snd_t12(pc),a1
	move.w	(a1,d2.w*2),d2
	lea	snd_t64(pc),a1
	mulu.w	(a1,d3.w*2),d2		; 2^((64 s + k) / 768) at 2^30
	add.l	#$4000,d2
	moveq	#15,d3
	lsr.l	d3,d2			; at 2^15
	and.l	#$ffff,d0
	mulu.l	d2,d0
	sub.w	d1,d3			; the shift: 15 - q
	ble.s	.big
	cmp.w	#31,d3
	bhs.s	.min
	moveq	#1,d2
	lsl.l	d3,d2
	lsr.l	#1,d2
	add.l	d2,d0			; rounded
	lsr.l	d3,d0
	cmp.l	#$ffff,d0
	bls.s	.c
.big:	move.l	#$ffff,d0
.c:	cmp.w	#124,d0
	bhs.s	.x
.min:	moveq	#124,d0
.x:	move.l	(sp)+,d3
	rts
snd_t12:
	dc.w	32768,34716,36781,38968,41285,43740,46341,49097
	dc.w	52016,55109,58386,61858
snd_t64:
	dc.w	32768,32798,32827,32857,32887,32916,32946,32976
	dc.w	33005,33035,33065,33095,33125,33155,33185,33215
	dc.w	33245,33275,33305,33335,33365,33395,33425,33455
	dc.w	33486,33516,33546,33576,33607,33637,33667,33698
	dc.w	33728,33759,33789,33820,33850,33881,33911,33942
	dc.w	33973,34003,34034,34065,34095,34126,34157,34188
	dc.w	34219,34250,34281,34312,34343,34374,34405,34436
	dc.w	34467,34498,34529,34560,34591,34623,34654,34685

; s3o7c: snd_pse anchors a5: snd_tick and snd_reset set a5 = snd_pse(pc) + (hal_resident_end - snd_pse) = the
; resident part's end where the HAL runs: the player's state (SND_PSZ bytes: SND_PL, SND_LN, SND_PX), no payload
; bytes. Fast profile: the copy's end in the fast block (fast_boot clears it); chip: the packed blobs' gap, dead
; after the blob loop (m2.py layout; snd_reset runs after it). Needs m2.py's resident free bytes >= SND_PSZ.
snd_pse:
