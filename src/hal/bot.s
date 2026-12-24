; ---------------------------------------------------------------- bot.s (M7 s8, CEIL_BOT)
; The P2 helper bot: a 68k port of tools/mame/lua/p2_helper.lua's bot mode (duo1 parameters),
; for the stock-A1200 measuring disks (docs/m7-ceiling.md 5.1-5.2; design build/m7/b8/b8f_note.md).
; Included from hal.s under ifd CEIL_BOT only. bot_vbl is called from hal_vb_game right after
; hal_inputs: silent while paused (nothing steps) and outside a game (FL_ST <> FL_GAME: it steps its
; PRNG and P1 history only); in a game it replaces IN1's low byte (ARC_INPUTS+3, STATUS+ST_IN01+3).
; Work RAM through GAME_WRAM (a3). Preserves all registers. 68020 code (mulu.l / divul.l).
	ifnd	CEIL
	fail	"bot.s: CEIL_BOT needs CEIL (the measuring disks)"
	endc

; the Lua's parameters (duo1 = its defaults; delay / attack_every are shadow mode only)
BOT_JDLY	= 90			; join_delay
BOT_FOLLOW	= 56
BOT_LEASH	= 190
BOT_REACH	= 34
BOT_YTOL	= 6
BOT_SPEC	= 8			; special %
; bits inside the bot (active high): R L U D B1 B2 B3 Start
BR		= $01
BL		= $02
BU		= $04
BD		= $08
BB1		= $10
BB2		= $20
BB3		= $40
BST		= $80
; work RAM offsets (A5 = GAME_WRAM)
BW_PL		= $1A9			; byte: bit 0 P1, bit 1 P2 in the game
BW_CRED		= $1A4			; word
BW_CAM		= $194			; s16 camera x
BW_LIV2		= $1726			; word: P2 lives
BW_X		= $488			; s16 [slot]
BW_YG		= $548			; u16 [slot] ground y
BW_ACT		= $588			; word [slot]: 1 in play, players: 4 = continue countdown
BW_CLS		= $608			; word [slot]: 5 = enemy
BW_FACE		= $708			; word [slot]: bit 7 = left
BW_HP		= $848			; word [slot]

; the block (bot_cnt, fixed layout: the harness reads the counters by offset from payload.lst)
	rsreset
B_VBL		rs.l	1		; 0 the bot's vbl count (first step = 0)
B_STEPS		rs.l	1		; 4 steps in a game (IN1 written)
B_JOINS		rs.l	1		; 8 join episodes (Start pulses with P2 out)
B_CONTS		rs.l	1		; 12 continue episodes (P2 in, countdown or no lives)
B_STARTS	rs.l	1		; 16 vbls with Start pressed
B_ATTK		rs.l	1		; 20 attacks pushed (punch, jump attack, special, back attack)
B_ESC		rs.l	1		; 24 escapes
B_JUMPS		rs.l	1		; 28 random jumps
B_CUR		rs.b	1		; 32 the last output (active high)
B_OUT		rs.b	1		; 33 the last IN1 low byte written (active low)
B_D5		rs.w	1		; 34 main's D5 (phase) at the last tick (hal_tick_end)
B_D6		rs.w	1		; 36 main's D6 (scene), for the log
B_TGT		rs.b	1		; 38 target slot (0 = nil)
B_PLAN		rs.b	1		; 39 0 follow, 1 fight
B_RNG		rs.l	1		; 40 xorshift32
B_P1IN		rs.l	1		; 44 p1_in_since (-1 = nil)
B_ST0		rs.l	1		; 48 start_t0 (-1 = nil)
B_ESCU		rs.l	1		; 52 escape_until (-1)
B_TX		rs.w	1		; 56
B_TY		rs.w	1		; 58
B_SN		rs.w	1		; 60 stuck_n
B_SX		rs.w	1		; 62
B_SY		rs.w	1		; 64
B_ESCB		rs.b	1		; 66 escape_bits
B_SEQN		rs.b	1		; 67 queue length (0-4)
B_SEQ		rs.b	8		; 68 queue: (bits, count) x 4
B_INIT		rs.b	1		; 76 nonzero once initialised
B_NL		rs.b	1		; 77 enemy list length
B_LIST		rs.b	13*6		; 78 the list: slot.w, x.w, y.w
B_HIST		rs.b	256		; 156 P1's bits ring
B_TEP		rs.l	1		; 412 scratch: the current target's list entry
B_P1OK		rs.b	1		; 416 scratch: P1 in and act 1
B_PB		rs.b	1		; 417 scratch: P1 just behind P2
B_PAD		rs.b	2
B_SIZE		rs.b	0

; ---------------------------------------------------------------- bot_vbl
bot_vbl:
	tst.b	KEY_PAUSE
	bne	.r0			; paused: the game does not run, nothing steps
	movem.l	d0-d7/a0-a6,-(sp)
	lea	bot_cnt(pc),a4
	lea	GAME_WRAM,a3
	tst.b	B_INIT(a4)
	bne.s	.i1
	st	B_INIT(a4)
	move.l	#$2545F490,B_RNG(a4)	; seed 1 XOR $2545F491
	moveq	#-1,d0
	move.l	d0,B_P1IN(a4)
	move.l	d0,B_ST0(a4)
	move.l	d0,B_ESCU(a4)
.i1:	move.l	B_RNG(a4),d0		; 1 rng step: x ^= x<<13, x>>17, x<<5
	move.l	d0,d1
	lsl.l	#8,d1
	lsl.l	#5,d1
	eor.l	d1,d0
	move.l	d0,d1
	clr.w	d1
	swap	d1			; x >> 16
	lsr.l	#1,d1			; x >> 17 (logical)
	eor.l	d1,d0
	move.l	d0,d1
	lsl.l	#5,d1
	eor.l	d1,d0
	move.l	d0,B_RNG(a4)
	move.l	B_VBL(a4),d7		; d7 = vbl
	move.b	ARC_INPUTS+1,d0		; IN0 low byte (active low)
	not.b	d0
	and.w	#$7F,d0
	moveq	#0,d1
	move.b	d7,d1
	move.b	d0,B_HIST(a4,d1.w)
	lea	SET_BASE,a0
	cmp.b	#FL_GAME,FL_ST(a0)
	bne	.idle			; attract, menu: no output
	move.b	BW_PL(a3),d6		; 2 d6 = players
	btst	#0,d6			; 3 p1_in_since
	bne.s	.p1
	moveq	#-1,d0
	move.l	d0,B_P1IN(a4)
	bra.s	.p1d
.p1:	moveq	#-1,d0
	cmp.l	B_P1IN(a4),d0
	bne.s	.p1d
	move.l	d7,B_P1IN(a4)
.p1d:	moveq	#0,d4			; 4 d4 = need_start: 0, 1 join, 2 continue
	move.w	BW_CRED(a3),d0
	btst	#1,d6
	bne.s	.in
	tst.w	d0			; join: credits > 0 (G1), play phase, P1 in >= 90 vbls
	beq.s	.nd
	cmp.w	#$20,B_D5(a4)
	bne.s	.nd
	move.l	B_P1IN(a4),d1
	moveq	#-1,d2
	cmp.l	d2,d1
	beq.s	.nd
	move.l	d7,d2
	sub.l	d1,d2
	cmp.l	#BOT_JDLY,d2
	blo.s	.nd
	moveq	#1,d4
	bra.s	.nd
.in:	cmp.w	#1,d0			; continue: credits > 1 (G1: one kept for P1)
	bls.s	.nd
	cmp.w	#4,BW_ACT+2(a3)
	beq.s	.ct
	tst.w	BW_LIV2(a3)
	bne.s	.nd
.ct:	moveq	#2,d4
.nd:	moveq	#0,d5			; d5 = bits
	tst.b	d4			; 5
	beq.s	.ns
	clr.b	B_SEQN(a4)
	move.l	B_ST0(a4),d1
	moveq	#-1,d2
	cmp.l	d2,d1
	bne.s	.s1
	move.l	d7,d1			; a new episode
	move.l	d1,B_ST0(a4)
	addq.l	#1,B_JOINS(a4)
	cmp.b	#1,d4
	beq.s	.s1
	subq.l	#1,B_JOINS(a4)
	addq.l	#1,B_CONTS(a4)
.s1:	move.l	d7,d0
	sub.l	d1,d0
	divul.l	#30,d1:d0		; d1 = (vbl - start_t0) mod 30
	cmp.l	#4,d1
	bhs.s	.out
	move.b	#BST,d5
	addq.l	#1,B_STARTS(a4)
	bra.s	.out
.ns:	moveq	#-1,d0
	move.l	d0,B_ST0(a4)
	btst	#1,d6
	beq.s	.off
	cmp.w	#1,BW_ACT+2(a3)
	bne.s	.off
	bsr	bot_play		; d5 = bits
	bra.s	.out
.off:	bsr	bot_clr			; P2 not in play: bits 0, the queue, target, stuck, escape cleared
.out:	move.b	d5,B_CUR(a4)		; 6
	not.b	d5
	move.b	d5,B_OUT(a4)
	move.b	d5,ARC_INPUTS+3		; IN1 low byte
	move.b	d5,STATUS+ST_IN01+3
	addq.l	#1,B_STEPS(a4)
	bra.s	.v
.idle:	moveq	#-1,d0			; outside a game: as the Lua with nobody in (no output)
	move.l	d0,B_P1IN(a4)
	move.l	d0,B_ST0(a4)
	bsr	bot_clr
.v:	addq.l	#1,B_VBL(a4)
	movem.l	(sp)+,d0-d7/a0-a6
.r0:	rts

; bot_clr: the queue, target, stuck count and escape cleared (plan, tx, ty kept); d5 = 0
bot_clr:
	moveq	#0,d5
	clr.b	B_SEQN(a4)
	clr.b	B_TGT(a4)
	clr.w	B_SN(a4)
	moveq	#-1,d0
	move.l	d0,B_ESCU(a4)
	rts

; ---------------------------------------------------------------- bot_play
; P2 in play (act 1): d7 = vbl, a3 = work RAM, a4 = the block; out d5 = bits. May use d0-d4/d6/a0-a2.
bot_play:
	lea	B_LIST(a4),a0		; the enemy scan: slots 11-23, CLASS 5, ACT 1, HP > 0, -8 < x-cam < 300
	movea.w	BW_CAM(a3),a5		; a5 = cam (sign-extended)
	moveq	#0,d0			; count
	moveq	#11*2,d1		; slot * 2
.sc:	cmp.w	#5,BW_CLS(a3,d1.w)
	bne.s	.sn
	cmp.w	#1,BW_ACT(a3,d1.w)
	bne.s	.sn
	tst.w	BW_HP(a3,d1.w)
	beq.s	.sn
	move.w	BW_X(a3,d1.w),d2
	ext.l	d2
	move.l	d2,d3
	sub.l	a5,d3			; rel
	moveq	#-8,d4
	cmp.l	d4,d3
	ble.s	.sn
	cmp.l	#300,d3
	bge.s	.sn
	move.w	d1,d3
	lsr.w	#1,d3
	move.w	d3,(a0)+		; slot
	move.w	d2,(a0)+		; x
	move.w	BW_YG(a3,d1.w),(a0)+	; y
	addq.w	#1,d0
.sn:	addq.w	#2,d1
	cmp.w	#23*2,d1
	bls.s	.sc
	move.b	d0,B_NL(a4)
	move.w	BW_X+2(a3),d1		; d1 = x2, d2 = y2, d3 = x1, d4 = y1 (sign-extended)
	ext.l	d1
	move.w	BW_YG+2(a3),d2
	ext.l	d2
	move.w	BW_X(a3),d3
	ext.l	d3
	move.w	BW_YG(a3),d4
	ext.l	d4
	sf	B_P1OK(a4)		; p1ok = P1 in and act 1
	btst	#0,d6
	beq.s	.p0
	cmp.w	#1,BW_ACT(a3)
	bne.s	.p0
	st	B_P1OK(a4)
.p0:	move.b	d7,d0			; T: re-plan every 4 vbls (think)
	and.b	#3,d0
	bne	.tdone
	lea	B_LIST(a4),a0		; choose_target: a1 = best, a2 = bestc, a6 = curc (-1 nil)
	suba.l	a1,a1
	movea.l	#$7FFFFFFF,a2
	movea.l	#-1,a6
	moveq	#0,d0
	move.b	B_NL(a4),d0
	bra.s	.ce
.cl:	move.w	2(a0),d5
	ext.l	d5
	sub.l	d3,d5
	bpl.s	.c1
	neg.l	d5
.c1:	cmp.l	#BOT_LEASH,d5		; only |e.x-x1| <= leash
	bgt.s	.cn
	lsr.l	#1,d5			; |e.x-x1| // 2
	move.w	2(a0),d6
	ext.l	d6
	sub.l	d1,d6
	bpl.s	.c2
	neg.l	d6
.c2:	add.l	d6,d5
	move.w	4(a0),d6
	ext.l	d6
	sub.l	d2,d6
	bpl.s	.c3
	neg.l	d6
.c3:	add.l	d6,d6
	add.l	d6,d5			; c
	cmp.l	a2,d5
	bge.s	.c4			; the first strict minimum
	movea.l	a0,a1
	movea.l	d5,a2
.c4:	move.b	B_TGT(a4),d6
	beq.s	.cn
	cmp.b	1(a0),d6
	bne.s	.cn
	movea.l	d5,a6			; curc (0 counts: Lua's 0 is true)
	move.l	a0,B_TEP(a4)
.cn:	addq.l	#6,a0
.ce:	dbf	d0,.cl
	move.l	a1,d0
	beq	.tn
	move.l	a6,d6			; keep the current target unless best is clearly closer
	bmi.s	.te
	lsl.l	#2,d6			; curc * 4
	move.l	a2,d5
	mulu.l	#5,d5			; bestc * 5
	cmp.l	d6,d5
	bls.s	.te
	movea.l	B_TEP(a4),a1
.te:	move.b	1(a1),B_TGT(a4)		; fight
	move.b	#1,B_PLAN(a4)
	move.w	2(a1),d5
	ext.l	d5			; e.x
	moveq	#BOT_REACH,d6		; d6 = side * reach
	tst.b	B_P1OK(a4)
	beq.s	.t2
	move.l	d5,d0
	sub.l	d3,d0			; e.x - x1
	bpl.s	.t1
	neg.l	d6
	neg.l	d0
.t1:	cmp.l	#96,d0
	blo.s	.t3			; pincer: the far side from P1
	moveq	#BOT_REACH,d6
.t2:	cmp.l	d5,d1			; the side P2 is on: x2 <= e.x: -1
	bgt.s	.t3
	neg.l	d6
.t3:	move.l	d5,d0
	add.l	d6,d0
	sub.l	a5,d0			; px - cam
	bmi.s	.t4
	cmp.l	#264,d0
	ble.s	.t5
.t4:	move.l	d5,d0
	sub.l	d6,d0
	bra.s	.t6
.t5:	add.l	a5,d0
.t6:	move.w	4(a1),B_TY(a4)
	bra.s	.tc
.tn:	clr.b	B_TGT(a4)		; follow
	clr.b	B_PLAN(a4)
	moveq	#BOT_FOLLOW,d6
	cmp.l	d3,d1			; x2 <= x1: -1
	bgt.s	.w1
	neg.l	d6
.w1:	move.l	d3,d0
	add.l	d6,d0
	sub.l	a5,d0			; tx - cam
	moveq	#4,d5
	cmp.l	d5,d0
	blt.s	.w2
	cmp.l	#260,d0
	ble.s	.w3
.w2:	move.l	d3,d0
	sub.l	d6,d0
	bra.s	.w4
.w3:	add.l	a5,d0
.w4:	moveq	#14,d5
	cmp.l	d4,d2			; y2 >= y1: +14
	bge.s	.w5
	moveq	#-14,d5
.w5:	add.l	d4,d5
	move.w	d5,B_TY(a4)
.tc:	move.l	a5,d5			; tx = clamp(tx, cam+2, cam+262)
	addq.l	#2,d5
	cmp.l	d5,d0
	bge.s	.k1
	move.l	d5,d0
.k1:	add.l	#260,d5
	cmp.l	d5,d0
	ble.s	.k2
	move.l	d5,d0
.k2:	move.w	d0,B_TX(a4)
.tdone:
	move.l	d7,d0			; E: escaping (vbl < escape_until, signed)
	cmp.l	B_ESCU(a4),d0
	bge.s	.ne
	bsr	bot_seq
	or.b	B_ESCB(a4),d0
	move.l	d0,d5
	rts
.ne:	moveq	#0,d5			; d5 = bits
	move.b	B_TGT(a4),d0		; F: e = the target's entry (none: walk)
	beq	.mv
	lea	B_LIST(a4),a1
	moveq	#0,d6
	move.b	B_NL(a4),d6
	bra.s	.fe
.fl:	cmp.b	1(a1),d0
	beq.s	.fy
	addq.l	#6,a1
.fe:	dbf	d6,.fl
	bra	.mv
.fy:	move.w	2(a1),d0
	ext.l	d0
	sub.l	d1,d0			; dx
	movea.l	d0,a2			; a2 = dx
	move.l	d0,d6
	bpl.s	.f1
	neg.l	d6			; d6 = adx
.f1:	cmp.l	#BOT_REACH+10,d6	; in_range: adx <= 44 and |dy| <= ytol
	bgt	.mv
	move.w	4(a1),d0
	ext.l	d0
	sub.l	d2,d0
	bpl.s	.f2
	neg.l	d0
.f2:	cmp.l	#BOT_YTOL,d0
	bgt	.mv
	tst.b	B_SEQN(a4)		; an attack in progress
	beq.s	.f3
	bsr	bot_seq
	move.l	d0,d5
	rts
.f3:	sf	B_PB(a4)		; P1 in P2's row: in front (hold fire) or just behind
	tst.b	B_P1OK(a4)
	beq.s	.f6
	move.l	d4,d0
	sub.l	d2,d0
	bpl.s	.f4
	neg.l	d0
.f4:	cmp.l	#BOT_YTOL+8,d0
	bgt.s	.f6
	move.l	d3,d0
	sub.l	d1,d0			; f1 = (x1 - x2) * (dx >= 0 ? 1 : -1)
	tst.l	a2
	bpl.s	.f5
	neg.l	d0
.f5:	tst.l	d0
	ble.s	.fb
	sub.l	#24,d0			; 0 < f1 <= adx + 24: P1 in front, walk (plan) instead
	cmp.l	d6,d0
	ble	.mv
	bra.s	.f6
.fb:	cmp.l	#-40,d0			; -40 <= f1 <= 0: P1 just behind
	blt.s	.f6
	st	B_PB(a4)
.f6:	btst	#7,BW_FACE+3(a3)	; facing_ok = (dx >= 0) == not face_left
	sne	d0
	tst.l	a2
	smi	d5
	cmp.b	d0,d5
	beq.s	.fok
	moveq	#0,d5
	cmp.l	#14,d6			; not facing: back attack (40 %) close up, else turn round
	bhs.s	.ftr
	moveq	#1,d0
	bsr	bot_rnd
	cmp.l	#40,d0
	bhs.s	.ftr
	lea	sq_back(pc),a0
	addq.l	#1,B_ATTK(a4)
	bra.s	.fk4
.ftr:	moveq	#BR,d5
	tst.l	a2
	bpl.s	.fx
	moveq	#BL,d5
	bra.s	.fx
.fok:	moveq	#0,d5
	moveq	#2,d0
	bsr	bot_rnd
	addq.l	#1,B_ATTK(a4)
	cmp.l	#BOT_SPEC,d0
	bhs.s	.fk2
	tst.b	B_PB(a4)
	bne.s	.fk2
	lea	sq_spec(pc),a0		; special (hits both sides)
	bra.s	.fk4
.fk2:	cmp.l	#BOT_SPEC+6,d0
	bhs.s	.fk3
	lea	sq_jatk(pc),a0		; jump attack
	bra.s	.fk4
.fk3:	lea	sq_pun(pc),a0		; punch: (B1,3), (0, 4 + rnd(3,4))
	bsr	bot_seqset
	moveq	#3,d0
	bsr	bot_rnd
	add.b	d0,B_SEQ+3(a4)
	bra.s	.fx
.fk4:	bsr	bot_seqset
.fx:	bsr	bot_seq
	or.l	d0,d5
	rts
.mv:	moveq	#18,d0			; M: towards (tx, ty); dead zones fight 6,3 / follow 18,8
	moveq	#8,d6
	tst.b	B_PLAN(a4)
	beq.s	.m1
	moveq	#6,d0
	moveq	#3,d6
.m1:	movea.w	B_TX(a4),a0
	suba.l	d0,a0			; tx - xdead
	cmpa.l	d1,a0
	ble.s	.m2
	moveq	#BR,d5
	bra.s	.m3
.m2:	adda.l	d0,a0
	adda.l	d0,a0			; tx + xdead
	cmpa.l	d1,a0
	bge.s	.m3
	moveq	#BL,d5
.m3:	movea.w	B_TY(a4),a0
	suba.l	d6,a0
	cmpa.l	d2,a0
	ble.s	.m4
	or.b	#BD,d5
	bra.s	.m5
.m4:	adda.l	d6,a0
	adda.l	d6,a0
	cmpa.l	d2,a0
	bge.s	.m5
	or.b	#BU,d5
.m5:	tst.b	B_PLAN(a4)		; C: follow, queue empty: P1's buttons 6 vbls late
	bne.s	.j
	tst.b	B_SEQN(a4)
	bne.s	.j
	move.l	d7,d0
	subq.l	#6,d0
	and.l	#255,d0
	move.b	B_HIST(a4,d0.l),d0
	and.b	#BB1|BB2|BB3,d0
	beq.s	.j
	move.l	d1,d6
	sub.l	d3,d6
	bpl.s	.h1
	neg.l	d6			; |x2 - x1|
.h1:	cmp.l	#140,d6
	bge.s	.j
	tst.b	B_P1OK(a4)		; not when P1 is near (p1_near)
	beq.s	.h3
	cmp.l	#BOT_REACH+30,d6
	bge.s	.h3
	move.l	d4,d6
	sub.l	d2,d6
	bpl.s	.h2
	neg.l	d6
.h2:	cmp.l	#BOT_YTOL+8,d6
	ble.s	.j
.h3:	or.b	d0,d5
.j:	moveq	#BR|BL,d0		; J: an occasional jump while walking
	and.b	d5,d0
	beq.s	.u
	tst.b	B_SEQN(a4)
	bne.s	.u
	moveq	#4,d0
	bsr	bot_rnd
	cmp.l	#5,d0
	bhs.s	.u
	lea	sq_jmp(pc),a0
	bsr	bot_seqset
	addq.l	#1,B_JUMPS(a4)
.u:	moveq	#$0F,d0			; S: pressing a direction 45 vbls without moving
	and.b	d5,d0
	beq.s	.u0
	cmp.w	B_SX(a4),d1
	bne.s	.u0
	cmp.w	B_SY(a4),d2
	bne.s	.u0
	addq.w	#1,B_SN(a4)
	bra.s	.u1
.u0:	clr.w	B_SN(a4)
.u1:	move.w	d1,B_SX(a4)
	move.w	d2,B_SY(a4)
	cmp.w	#45,B_SN(a4)
	blt.s	.ux
	clr.w	B_SN(a4)		; escape: 30 vbls away, a jump
	move.l	d7,d0
	add.l	#30,d0
	move.l	d0,B_ESCU(a4)
	moveq	#BL,d6
	btst	#0,d5
	bne.s	.e1
	moveq	#BR,d6
.e1:	moveq	#5,d0
	bsr	bot_rnd
	tst.l	d0
	bne.s	.e2
	or.b	#BU,d6
	bra.s	.e3
.e2:	or.b	#BD,d6
.e3:	move.b	d6,B_ESCB(a4)
	lea	sq_jmp(pc),a0
	bsr	bot_seqset
	addq.l	#1,B_ESC(a4)
	bsr	bot_seq
	or.b	d6,d0
	move.l	d0,d5
	rts
.ux:	bsr	bot_seq
	or.l	d0,d5
	rts

; bot_rnd: in d0 = k (1-5); out d0 = the Lua's rnd(k, n) (pure in rng and k). Preserves the rest.
bot_rnd:
	movem.l	d1-d2/a0,-(sp)
	lea	bot_rk-8(pc),a0
	lsl.w	#3,d0
	move.l	4(a0,d0.w),d1		; n
	move.l	(a0,d0.w),d0		; k * $9E3779B9
	move.l	B_RNG(a4),d2
	eor.l	d2,d0
	move.l	d0,d2
	clr.w	d2
	swap	d2
	eor.l	d2,d0
	mulu.l	#$045D9F3B,d0
	move.l	d0,d2
	clr.w	d2
	swap	d2
	eor.l	d2,d0
	mulu.l	#$045D9F3B,d0
	move.l	d0,d2
	clr.w	d2
	swap	d2
	eor.l	d2,d0
	divul.l	d1,d2:d0
	move.l	d2,d0			; h mod n
	movem.l	(sp)+,d1-d2/a0
	rts

; bot_seq: the queue's step: out d0.l = the head's bits (0 if empty). Preserves the rest.
bot_seq:
	moveq	#0,d0
	tst.b	B_SEQN(a4)
	beq.s	.r
	move.b	B_SEQ(a4),d0
	subq.b	#1,B_SEQ+1(a4)
	bgt.s	.r
	move.l	B_SEQ+2(a4),B_SEQ(a4)	; drop the head
	move.w	B_SEQ+6(a4),B_SEQ+4(a4)
	subq.b	#1,B_SEQN(a4)
.r:	rts

; bot_seqset: in a0 = a sequence (n, 0, then 4 (bits, count) pairs); the queue := it (pushes happen
; only on an empty queue). Uses a0.
bot_seqset:
	move.b	(a0)+,B_SEQN(a4)
	addq.l	#1,a0
	move.l	(a0)+,B_SEQ(a4)
	move.l	(a0),B_SEQ+4(a4)
	rts

	cnop	0,4
bot_rk:	dc.l	$9E3779B9,100,$3C6EF372,100,$DAA66D2B,4,$78DDE6E4,1000,$1715609D,2
sq_back:	dc.b	2,0,BB3,3,0,8,0,0,0,0
sq_spec:	dc.b	2,0,BB1|BB2,3,0,12,0,0,0,0
sq_jatk:	dc.b	4,0,BB2,3,0,7,BB1,3,0,10
sq_pun:		dc.b	2,0,BB1,3,0,4,0,0,0,0
sq_jmp:		dc.b	2,0,BB2,3,0,4,0,0,0,0

	cnop	0,4
bot_cnt:
	ds.b	B_SIZE
	cnop	0,4
