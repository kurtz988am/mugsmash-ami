; Mug Smashers Amiga - M2 standalone renderer test payload (A1200, AGA).
; Build and run: tools/amiga/m2test.py (it generates the data, the configuration and the module
; list into build/m2/t4/m2test/, gitignored; the data is derived from the user's ROMs and MAME
; captures and never leaves build/). Design: docs/m2-design.md section 11; docs/m2-reference.md.
;
; What it is: a stand-in for the game and the HAL that drives the M2 renderer modules through
; their API only (src/hal/m2api.i). It plays a schedule of states - VRAM of both layers, the
; sprite buffer, the four scroll registers - as the game would leave them after a vblank body,
; and calls r_init once and r_vertb once per "tick". With the T0 stubs (src/hal/stub/) it runs
; and exports, but draws nothing; with the real modules it is the standalone test of section 11.
;
; Timing model ("tick" = one call of r_vertb, as after one game vblank body):
; - Level 3 (VERTB): ST_FRAMES + 1, COLOR00 = ST_FRAMES & $FFF (the frame stripe, beam lines 0-39),
;   then (M2T_NEST = 1) it requests SOFTINT; the tick runs at level 1 with SR = $2100, so a long
;   render never delays the next VERTB or its stripe. A VERTB that finds the tick still running
;   requests another tick as soon as it ends (so a commit is never a frame late). M2T_NEST = 0
;   runs the tick inside the VERTB handler, as the HAL does.
; - A tick: apply the schedule's current state, log (state, step) for the tick, ST_TICKS = tick,
;   ST_VBL = tick + 1 (the snapshot tag of a VERTB-fallback snapshot), call r_vertb; if a render
;   started (ST_RSTART changed), the schedule advances one step. So every step of every state is
;   snapshotted exactly once, whatever a render costs. After the tick: BLTEN on (the tick end).
; - The main loop sleeps (STOP).
;
; Tick-end mode (M2T_TE = 1, m2test.py --suite tickend; needs the real r_main.s): the renders
; start at the end of a logic tick, as in the game. The main loop plays the HAL's part: a tick
; (apply the schedule's state, write the game's scroll globals, spin until the state's tick
; length SE_TICK has passed: bits 15-9 frames, bits 8-0 beam line), then the tick end (hal_idle
; set, r_tickend at SR $2300), then STOP until a VERTB releases the next tick. Tick 0 starts at
; boot, so no VERTB finds the renderer free before the first state is written. The VERTB handler
; calls r_vertb, counts a busy main loop, releases a waiting one (hal_idle cleared) and ends in
; r_yield instead of its RTE when it interrupted the tick-end planning (r_pact), as hal.s does.
; The schedule advances at a tick start when the current step was snapshotted since the last
; one (at a tick end or by a VERTB fallback), so every step is snapshotted at least once and a
; tick that runs during a suspended planning writes the next state. Tick log in this mode at
; TLOG = $1C1000 (the game work RAM at $1C0000 holds the fields a tick-end snapshot reads):
; step word bits 0-10 step, bit 11 a VERTB found the tick running, bit 12 a VERTB fallback
; snapshot was taken while it was the last started tick, bits 13-15 the renderer at its tick
; end (1 a suspended planning, 2 a render whose blits run, 3 a render waiting for its swap,
; 4 free: a new render starts). M2T_TEFAULT = 1 plants a fault: a tick that starts while a
; planning is suspended also copies the VRAM it wrote into that planning's VRAM shadows, as if
; the planning read live game memory; the snapshot check must then fail.
;
; Painter (M2T_PAINT = 1): this file also provides pf_* and spr_* (and the module list then omits
; them): a test fixture, not a renderer. pf_snap copies both VRAM layers into the shadow set,
; spr_snap normalises the sprite buffer into the piece list (design 4.1, every field masked to 8
; bits; zero, off-window and blank pieces skipped; PC_Y = window line, see m2-reference.md). The
; picture is drawn in full every render through bq_*: 21 x 16 precomposed 8-plane cells (from
; the state's cell map, tools/amiga/m2test.py builds them) and one bq_object per piece (a
; precomposed tile entry looked up by tile and flip). The display list header follows design
; 3.2 and ends with the tag stripe: WAIT line 40, COLOR00 = shown render tag & $FFF, WAIT line
; 50, BPLCON3 with BRDRBLNK, COLOR00 = $00F. Planted faults (state field SE_FAULT): XOR one bit
; of the bitmap at a window pixel, header x + 1, two pieces drawn in swapped order, or the
; previous snapshot drawn instead (wrong tag).
;
; Status: the M2 status block v3 at $1FF000 ('MUG1', +$10 = MAP_R_EXPORT, +$9C = 3) plus the
; m2test block at STATUS+$100 (MT_*). Tick log at TLOG: per tick w state, w step.
;
; Data (DATA = $001000, unpacked from the payload's blob table, offsets from DATA):
;   +0 'M2TD'  +4 l states  +8 l offset of the state table (SE_SIZE bytes each)
;   +12 l offset of the VRAM images (4,096 bytes each)  +16 l offset of the sprite-list offset
;   table (l per list)  +20 l lists  +24 l offset of the painter cell maps (32 x 32 words of cell
;   index, 2,048 bytes each; 0: none)  +28 l offset of the cell address table (l per cell)
;   +32 l offset of the tile-entry table (sorted; per entry l key = tile x 2 + flip, l address)
;   +36 l tile entries
;   sprite list: w count, then per entry w sprite-buffer index, w words 0-4.

	machine	68020
	include	"m2tcfg.i"		; first: its M3_ALLOC = 1 beats m2api.i's chip default (m3s1g2)
	include	"m2api.i"

	ifnd	M2T_PAINT
M2T_PAINT	= 0
	endc
	ifnd	M2T_NEST
M2T_NEST	= 1
	endc
	ifnd	M2T_TE
M2T_TE		= 0
	endc
	ifnd	M2T_TEFAULT
M2T_TEFAULT	= 0
	endc

DATA		= $001000
	ifne	M2T_TE
TLOG		= $1C1000		; above the game work RAM fields a tick-end snapshot reads
TLOG_N		= 4096
	else
TLOG		= $1C0000		; free work RAM in this test: 8,192 ticks x 4 bytes (stack above)
TLOG_N		= 8192
	endc
M2T_STAT	= STATUS+$100
MT_MAGIC	= 0			; 'M2T1'
MT_PHASE	= 4			; 1 boot, 2 running, 3 schedule done
MT_TICK		= 8			; ticks run
MT_STATE	= 12			; current state
MT_STEP		= 16			; current step of it
MT_NSTATES	= 20
MT_TLOG		= 24
MT_DATA		= 28
MT_BUSYVB	= 32			; VERTBs that found the tick still running
MT_CRVEC	= 36			; exception: vector offset (format word & $FFF)
MT_CRPC		= 40			; exception: stacked PC
MT_SNAPS	= 44			; schedule steps taken (renders started)
MT_PAINT	= 48			; M2T_PAINT
MT_NEST		= 52			; M2T_NEST
MT_TEPATH	= 56			; 4 l tick-end mode: tick ends by renderer state 1-4 (see above)
MT_FBSNAP	= 72			; l tick-end mode: VERTB fallback snapshots
MT_TE		= 76			; M2T_TE
; game work RAM (MAP_GAME_WRAM): the scroll globals a tick-end snapshot reads (docs/hal.md 12.1)
TE_GBGX		= $192
TE_GFGX		= $194
TE_GBGY		= $196
TE_GFGY		= $198

DH_MAGIC	= 0
DH_NSTATES	= 4
DH_STATES	= 8
DH_VRAM		= 12
DH_LISTS	= 16
DH_NLISTS	= 20
DH_MAPS		= 24
DH_CELLS	= 28
DH_TETAB	= 32
DH_NTE		= 36

SE_FG		= 0			; w FG VRAM image
SE_BG		= 2			; w BG VRAM image
SE_SPL		= 4			; w sprite list
SE_HOLD		= 6			; w steps (snapshots) of this state, >= 1
SE_REGS		= 8			; 4 w scroll registers 0-3 at step 0
SE_DREGS	= 16			; 4 w added per step
SE_SDX		= 24			; w added to every sprite's 9-bit x per step
SE_FLAGS	= 26			; w bit 0: painter cells exist for it
SE_MAP		= 28			; w painter cell map
SE_FAULT	= 30			; w planted fault (FLT_*)
SE_FP0		= 32			; w fault parameter 0
SE_FP1		= 34			; w fault parameter 1
SE_FP2		= 36			; w fault parameter 2
SE_TICK		= 38			; w tick-end mode: tick length (bits 15-9 frames, 8-0 beam line)
SE_SIZE		= 40
FLT_NONE	= 0
FLT_XOR		= 1			; XOR bit FP2 (plane) of window pixel (FP0, FP1) after drawing
FLT_SCROLL	= 2			; header x + 1
FLT_ORDER	= 3			; pieces FP0 and FP1 drawn in swapped order
FLT_TAG		= 4			; the previous snapshot is drawn instead

	org	MAP_LOADADDR
	dc.b	'MUGP'
	dc.l	MAP_LOADADDR
m2t_entry:				; LOADADDR + 8
	move.w	#$2700,sr
	lea	MAP_BOOT_STACK,sp
	lea	CUSTOM,a6
	move.w	#$7fff,INTENA(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,DMACON(a6)
	moveq	#0,d0
	movec	d0,vbr
	lea	STATUS,a0		; status block
	move.w	#$1000/4-1,d1
.cs:	clr.l	(a0)+
	dbf	d1,.cs
	lea	STATUS,a4
	move.l	#'MUG1',ST_MAGIC(a4)
	move.l	#ST_VERSION_M2,ST_VERSION(a4)
	move.l	#MAP_R_EXPORT,ST_EXPORT(a4)
	move.l	#-1,ST_HALT_AT(a4)
	lea	M2T_STAT,a5
	move.l	#'M2T1',MT_MAGIC(a5)
	move.l	#1,MT_PHASE(a5)
	move.l	#TLOG,MT_TLOG(a5)
	move.l	#DATA,MT_DATA(a5)
	move.l	#M2T_PAINT,MT_PAINT(a5)
	move.l	#M2T_NEST,MT_NEST(a5)
	ifne	M2T_TE
	move.l	#M2T_TE,MT_TE(a5)
	endc
	lea	0.w,a0			; vectors: everything is an error by default
	lea	m2t_exc(pc),a1
	move.w	#256-1,d1
.v:	move.l	a1,(a0)+
	dbf	d1,.v
	move.l	#m2t_soft,25*4.w	; level 1: the tick (M2T_NEST)
	move.l	#m2t_vertb,27*4.w	; level 3
	; unpack the data blobs (Shrinkler)
	lea	m2t_blobs,a3
.bl:	move.l	(a3)+,d0
	beq.s	.bd
	move.l	d0,a0
	move.l	(a3)+,a1
	move.l	(a3)+,d7
	sub.l	a2,a2
	bsr	ShrinklerDecompress
	bra.s	.bl
.bd:	lea	DATA,a0
	cmp.l	#'M2TD',DH_MAGIC(a0)
	beq.s	.dok
	move.l	#'CRSH',ST_CRASH(a4)	; no data
.dead:	stop	#$2700
	bra.s	.dead
.dok:	move.l	DH_NSTATES(a0),MT_NSTATES(a5)
	; arcade memory the renderer reads: both VRAM layers, the scroll page, the sprite buffer
	lea	MAP_ARC_FGVRAM,a0
	move.w	#$1000/4-1,d1
.c0:	clr.l	(a0)+
	dbf	d1,.c0
	lea	MAP_ARC_BGVRAM,a0
	move.w	#$1000/4-1,d1
.c1:	clr.l	(a0)+
	dbf	d1,.c1
	clr.l	MAP_ARC_SCROLL
	clr.l	MAP_ARC_SCROLL+4
	lea	MAP_SPRBUF,a0
	move.w	#MAP_SPRBUF_SIZE/4-1,d1
.c2:	clr.l	(a0)+
	dbf	d1,.c2
	lea	TLOG,a0
	move.w	#TLOG_N-1,d1
.c3:	move.l	#-1,(a0)+
	dbf	d1,.c3
	ifne	M2T_TE
	lea	MAP_GAME_WRAM,a0	; the game work RAM a tick-end snapshot reads: list flag clear
	move.w	#$1000/4-1,d1
.c4:	clr.l	(a0)+
	dbf	d1,.c4
	endc
	move.l	#-1,m2t_loaded
	move.w	#-1,m2t_cfg
	move.w	#-1,m2t_cbg
	move.w	#-1,m2t_cspl
	; the renderer
	move.w	#DMAF_SETCLR|DMAF_DMAEN|DMAF_BLTEN,DMACON(a6)
	bsr	r_init
	move.l	#2,MT_PHASE(a5)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$c024,INTENA(a6)	; INTEN | VERTB | SOFT
	move.w	#$2000,sr
	ifne	M2T_TE
	bra	m2t_main
	endc
.idle:	stop	#$2000
	bra.s	.idle

; ---------------------------------------------------------------- interrupts
	ifeq	M2T_TE
m2t_vertb:
	movem.l	d0/a0,-(sp)
	lea	CUSTOM,a0
	move.l	STATUS+ST_FRAMES,d0
	addq.l	#1,d0
	move.l	d0,STATUS+ST_FRAMES
	and.w	#$0fff,d0
	ifne	M2_STRIPE
	move.w	#DISP_BPLCON3&~$20,BPLCON3(a0)	; border on until pf_header's WAIT line 50 (T6: as
	endc				; hal.s does; the real pf.s sets BRDRBLNK in its header)
	move.w	d0,COLOR00(a0)		; frame stripe
	move.w	#$0020,INTREQ(a0)
	move.w	#$0020,INTREQ(a0)
	ifne	M2T_NEST
	tst.b	m2t_busy
	beq.s	.go
	addq.l	#1,M2T_STAT+MT_BUSYVB
	st	m2t_again		; tick again as soon as this one ends
	bra.s	.out
.go:	move.w	#$8004,INTREQ(a0)	; SOFTINT: the tick runs at level 1
.out:	movem.l	(sp)+,d0/a0
	rte
	else
	movem.l	(sp)+,d0/a0
	movem.l	d0-d7/a0-a6,-(sp)
	bsr	m2t_tick
	move.w	#DMAF_SETCLR|DMAF_BLTEN,CUSTOM+DMACON
	movem.l	(sp)+,d0-d7/a0-a6
	rte
	endc
	else
; Tick-end mode: frame count and stripe, r_vertb, then the HAL's tick accounting.
m2t_vertb:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	lea	STATUS,a4
	lea	M2T_STAT,a5
	move.l	ST_FRAMES(a4),d0
	addq.l	#1,d0
	move.l	d0,ST_FRAMES(a4)
	and.w	#$0fff,d0
	ifne	M2_STRIPE
	move.w	#DISP_BPLCON3&~$20,BPLCON3(a6)
	endc
	move.w	d0,COLOR00(a6)		; frame stripe
	move.w	#$0020,INTREQ(a6)
	move.w	#$0020,INTREQ(a6)
	move.l	ST_RSTART(a4),d6
	bsr	r_vertb
	cmp.l	ST_RSTART(a4),d6
	beq.s	.nf
	st	m2t_snapped		; a fallback snapshot of the state in arcade memory
	addq.l	#1,MT_FBSNAP(a5)
	move.w	#$1000,d1
	bsr	m2t_teflag
.nf:	tst.b	hal_idle
	bne.s	.rel
	addq.l	#1,MT_BUSYVB(a5)	; the tick is still running
	move.w	#$0800,d1
	bsr	m2t_teflag
	movem.l	(sp)+,d0-d7/a0-a6
	rte
.rel:	sf	hal_idle		; the main loop waits: this VERTB releases the next tick
	movem.l	(sp)+,d0-d7/a0-a6
	tst.w	r_pact			; it interrupted the tick-end planning: suspend it
	beq.s	.rte
	jmp	r_yield
.rte:	rte

; d1.w is ORed into the step word of the last started tick. a5 = M2T_STAT.
m2t_teflag:
	move.l	MT_TICK(a5),d0
	beq.s	.x
	subq.l	#1,d0
	and.l	#TLOG_N-1,d0
	lea	TLOG+2,a0
	or.w	d1,(a0,d0.l*4)
.x:	rts

; The main loop: a tick, its tick end, then wait for the release.
m2t_main:
.wait:	move.w	#$2700,sr
	tst.b	hal_idle
	beq.s	.run
	stop	#$2000			; a VERTB between the test and the STOP is taken by the STOP
	bra.s	.wait
.run:	bsr	m2t_tetick
	bra.s	.wait

m2t_tetick:
	lea	STATUS,a4
	lea	M2T_STAT,a5
	lea	CUSTOM,a6
	move.w	#$2700,sr		; the state is written whole (a VERTB fallback may read it)
	tst.b	m2t_snapped
	beq.s	.na
	sf	m2t_snapped
	bsr	m2t_advance
.na:	bsr	m2t_apply
	bsr	m2t_globals
	ifne	M2T_TEFAULT
	tst.w	MAP_R_VARS+RV_SUSP
	beq.s	.nl
	bsr	m2t_live
.nl:
	endc
	move.l	MT_TICK(a5),d0
	move.l	d0,d1
	and.l	#TLOG_N-1,d1
	lea	TLOG,a0
	move.w	MT_STATE+2(a5),(a0,d1.l*4)
	move.w	MT_STEP+2(a5),2(a0,d1.l*4)
	move.l	d0,ST_TICKS(a4)
	addq.l	#1,d0
	move.l	d0,ST_VBL(a4)		; the snapshot tag of this tick: its log entry + 1
	move.l	d0,MT_TICK(a5)		; ticks below MT_TICK have their log entry
	move.l	MT_STATE(a5),d0
	bsr	m2t_stent
	moveq	#0,d3
	move.w	SE_TICK(a0),d3
	move.w	d3,d2
	and.w	#$1ff,d2		; d2 = end line
	lsr.w	#8,d3
	lsr.w	#1,d3
	add.l	ST_FRAMES(a4),d3	; d3 = end frame
	move.w	#$2000,sr		; the tick runs with interrupts enabled
.spin:	move.l	ST_FRAMES(a4),d0
	cmp.l	d3,d0
	bhi.s	.end
	blo.s	.spin
	BEAM_LINE d0,d1,a6
	cmp.w	d2,d0
	blo.s	.spin
.end:	move.w	#$2700,sr		; the tick end, as hal_tick_end
	moveq	#1,d1			; 1: a suspended planning
	tst.w	MAP_R_VARS+RV_SUSP
	bne.s	.pc
	moveq	#4,d1			; 4: free
	cmp.w	#RS_RUN,MAP_R_VARS+RV_STATE
	bne.s	.pc
	moveq	#2,d1			; 2: the render's blits run
	move.w	MAP_R_DONE,d0
	cmp.w	MAP_R_VARS+RV_PID,d0
	bne.s	.pc
	moveq	#3,d1			; 3: its blits are done, its swap is pending
.pc:	addq.l	#1,MT_TEPATH-4(a5,d1.w*4)
	ror.w	#3,d1			; bits 13-15
	bsr	m2t_teflag
	st	hal_idle		; from now on the main loop waits
	move.l	ST_RSTART(a4),d6
	move.w	#$2300,sr
	bsr	r_tickend
	move.w	#$2700,sr
	cmp.l	ST_RSTART(a4),d6
	beq.s	.x
	st	m2t_snapped		; this tick's state was snapshotted
.x:	rts

; The game's scroll globals for the scroll registers just written: the tick-end snapshot reads
; them (BG X = G+$192, BG Y = G+$196 - 8, FG X = G+$194, FG Y = G+$198 - 8), a VERTB fallback
; reads the registers with MAME's latch offsets (+7, +4, +3, +4); both give the same scroll.
m2t_globals:
	movem.l	d0/a1-a2,-(sp)
	lea	MAP_ARC_SCROLL,a1
	lea	MAP_GAME_WRAM,a2
	move.w	4(a1),d0
	addq.w	#7,d0
	move.w	d0,TE_GBGX(a2)
	move.w	6(a1),d0
	add.w	#12,d0
	move.w	d0,TE_GBGY(a2)
	move.w	(a1),d0
	addq.w	#3,d0
	move.w	d0,TE_GFGX(a2)
	move.w	2(a1),d0
	add.w	#12,d0
	move.w	d0,TE_GFGY(a2)
	movem.l	(sp)+,d0/a1-a2
	rts

	ifne	M2T_TEFAULT
; Planted fault: the VRAM just written is copied into the VRAM shadows of the suspended
; planning's snapshot.
m2t_live:
	movem.l	d1/a1-a3,-(sp)
	lea	MAP_R_SNAP,a3
	move.l	SN_FGVRAM(a3),d1
	beq.s	.b
	move.l	d1,a2
	lea	MAP_ARC_FGVRAM,a1
	move.w	#$1000/4-1,d1
.f:	move.l	(a1)+,(a2)+
	dbf	d1,.f
.b:	move.l	SN_BGVRAM(a3),d1
	beq.s	.x
	move.l	d1,a2
	lea	MAP_ARC_BGVRAM,a1
	move.w	#$1000/4-1,d1
.g:	move.l	(a1)+,(a2)+
	dbf	d1,.g
.x:	movem.l	(sp)+,d1/a1-a3
	rts
	endc
	endc

m2t_soft:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	move.w	#$0004,INTREQ(a6)
	move.w	#$0004,INTREQ(a6)
	st	m2t_busy
	sf	m2t_again
	move.w	#$2100,sr		; VERTB may interrupt the tick
	bsr	m2t_tick
	move.w	#$2700,sr
	sf	m2t_busy
	tst.b	m2t_again
	beq.s	.n
	move.w	#$8004,INTREQ(a6)	; a VERTB came while busy: tick again at once
.n:	move.w	#DMAF_SETCLR|DMAF_BLTEN,DMACON(a6)	; the tick end: blitter phase
	movem.l	(sp)+,d0-d7/a0-a6
	rte

m2t_exc:
	move.w	#$2700,sr
	move.l	#'CRSH',STATUS+ST_CRASH
	move.w	6(sp),d0
	and.l	#$fff,d0
	move.l	d0,M2T_STAT+MT_CRVEC
	move.l	2(sp),M2T_STAT+MT_CRPC
.h:	stop	#$2700
	bra.s	.h

; ---------------------------------------------------------------- the tick
m2t_tick:
	lea	STATUS,a4
	lea	M2T_STAT,a5
	cmp.l	#2,MT_PHASE(a5)
	blo.s	.x
	bsr	m2t_apply
	move.l	MT_TICK(a5),d0
	move.l	d0,d1
	and.l	#TLOG_N-1,d1
	lsl.l	#2,d1
	lea	TLOG,a0
	add.l	d1,a0
	move.w	MT_STATE+2(a5),(a0)+
	move.w	MT_STEP+2(a5),(a0)
	move.l	d0,ST_TICKS(a4)
	addq.l	#1,d0
	move.l	d0,ST_VBL(a4)		; as after body ST_TICKS: the snapshot tag
	move.l	ST_RSTART(a4),d6
	bsr	r_vertb
	cmp.l	ST_RSTART(a4),d6
	beq.s	.same
	addq.l	#1,MT_SNAPS(a5)
	bsr	m2t_advance
.same:	addq.l	#1,MT_TICK(a5)
.x:	rts

; a0 = state entry of d0.l
m2t_stent:
	move.l	d0,-(sp)
	mulu.w	#SE_SIZE,d0
	add.l	DATA+DH_STATES,d0
	lea	DATA,a0
	add.l	d0,a0
	move.l	(sp)+,d0
	rts

m2t_advance:
	move.l	MT_STATE(a5),d0
	bsr	m2t_stent
	move.l	MT_STEP(a5),d1
	addq.l	#1,d1
	moveq	#0,d2
	move.w	SE_HOLD(a0),d2
	cmp.l	d2,d1
	blo.s	.st
	addq.l	#1,d0
	cmp.l	MT_NSTATES(a5),d0
	blo.s	.ns
	move.l	#3,MT_PHASE(a5)		; done: stay on the last step
	rts
.ns:	moveq	#0,d1
	move.l	d0,MT_STATE(a5)
.st:	move.l	d1,MT_STEP(a5)
	rts

; Writes the current state and step into the arcade memory. a5 = M2T_STAT.
m2t_apply:
	movem.l	d0-d7/a0-a3,-(sp)
	move.l	MT_STATE(a5),d0
	bsr	m2t_stent
	cmp.l	m2t_loaded,d0
	beq.s	.same
	move.l	d0,m2t_loaded
	move.w	SE_FG(a0),d1
	cmp.w	m2t_cfg,d1
	beq.s	.nf
	move.w	d1,m2t_cfg
	lea	MAP_ARC_FGVRAM,a2
	bsr	m2t_vram
.nf:	move.w	SE_BG(a0),d1
	cmp.w	m2t_cbg,d1
	beq.s	.nb
	move.w	d1,m2t_cbg
	lea	MAP_ARC_BGVRAM,a2
	bsr	m2t_vram
.nb:	bsr	m2t_sprites
	bra.s	.regs
.same:	tst.w	SE_SDX(a0)
	beq.s	.regs
	bsr	m2t_sprites		; sprites move every step
.regs:	move.l	MT_STEP(a5),d2
	lea	MAP_ARC_SCROLL,a1
	moveq	#2,d3			; the game's order: 2, 3, 0, 1
	bsr.s	.reg
	moveq	#3,d3
	bsr.s	.reg
	moveq	#0,d3
	bsr.s	.reg
	moveq	#1,d3
	bsr.s	.reg
	movem.l	(sp)+,d0-d7/a0-a3
	rts
.reg:	move.w	SE_DREGS(a0,d3.w*2),d1
	muls.w	d2,d1
	add.w	SE_REGS(a0,d3.w*2),d1
	move.w	d1,(a1,d3.w*2)
	rts

; d1.w = VRAM image -> copied to (a2)
m2t_vram:
	movem.l	d0-d1/a1-a2,-(sp)
	moveq	#0,d0
	move.w	d1,d0
	moveq	#12,d1
	lsl.l	d1,d0
	add.l	DATA+DH_VRAM,d0
	lea	DATA,a1
	add.l	d0,a1
	move.w	#$1000/4-1,d1
.c:	move.l	(a1)+,(a2)+
	dbf	d1,.c
	movem.l	(sp)+,d0-d1/a1-a2
	rts

; a1 = sprite list d1.w
m2t_list:
	move.l	d1,-(sp)
	and.l	#$ffff,d1
	lsl.l	#2,d1
	add.l	DATA+DH_LISTS,d1
	lea	DATA,a1
	move.l	(a1,d1.l),d1
	add.l	d1,a1
	move.l	(sp)+,d1
	rts

; Clears the entries of the list written last, writes the state's list (a0 = state entry) with
; every 9-bit x moved by step x SE_SDX.
m2t_sprites:
	lea	MAP_SPRBUF,a2
	move.w	m2t_cspl,d1
	bmi.s	.nc
	bsr.s	m2t_list
	move.w	(a1)+,d3
	bra.s	.c1
.c0:	move.w	(a1),d5
	lsl.w	#4,d5
	clr.l	(a2,d5.w)
	clr.l	4(a2,d5.w)
	clr.l	8(a2,d5.w)
	clr.l	12(a2,d5.w)
	lea	12(a1),a1
.c1:	dbf	d3,.c0
.nc:	move.w	SE_SPL(a0),d1
	move.w	d1,m2t_cspl
	bsr.s	m2t_list
	move.l	MT_STEP(a5),d4
	muls.w	SE_SDX(a0),d4		; d4 = x offset of this step
	move.w	(a1)+,d3
	bra.s	.w1
.w0:	move.w	(a1)+,d5
	lsl.w	#4,d5
	lea	(a2,d5.w),a3
	move.w	(a1)+,d6		; word 0
	move.w	(a1)+,d7		; word 1
	tst.w	d4
	beq.s	.nx
	moveq	#0,d5			; 9-bit x = word 0 low byte + 256 x word 1 bit 5
	move.b	d6,d5
	btst	#5,d7
	beq.s	.x8
	add.w	#256,d5
.x8:	add.w	d4,d5
	and.w	#$1ff,d5
	move.b	d5,d6
	bclr	#5,d7
	btst	#8,d5
	beq.s	.nx
	bset	#5,d7
.nx:	move.w	d6,(a3)+
	move.w	d7,(a3)+
	move.w	(a1)+,(a3)+		; word 2
	move.w	(a1)+,(a3)+		; word 3
	move.w	(a1)+,(a3)+		; word 4
	clr.w	(a3)+
	clr.l	(a3)
.w1:	dbf	d3,.w0
	rts

	cnop	0,4
m2t_loaded:	dc.l	-1
m2t_cfg:	dc.w	-1
m2t_cbg:	dc.w	-1
m2t_cspl:	dc.w	-1
m2t_busy:	dc.b	0
m2t_again:	dc.b	0
	ifne	M2T_TE
hal_idle:	dc.b	0		; $ff while the main loop waits for the release (as hal.s; r_main.s
m2t_snapped:	dc.b	0		; reads it); 0 at boot: tick 0 runs at once, as the game's first
					; tick after reset. m2t_snapped: the current step was snapshotted
	endc

	ifne	M2T_PAINT
; ================================================================ painter (test fixture)
BVP_DX		= 24			; w painter-private view field: header x adjustment (fault)
PS_STATE	= 0			; side table per snapshot set: w state, w step, scroll, pieces
PS_STEP		= 2
PS_BGX		= 4
PS_BGY		= 6
PS_FGX		= 8
PS_FGY		= 10
PS_NPC		= 12
PS_PIECES	= 16			; l the set's piece list (SN_PIECES)
PS_SIZE		= 20

	cnop	0,4
pf_init:
	movem.l	d0-d3/a0-a1/a6,-(sp)
	lea	CUSTOM,a6
	lea	pt_views,a0
	moveq	#3*BV_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	pt_views,a0
	move.l	#MAP_BMA_BASE,BV_BASE(a0)
	move.w	#PV_A,BV_ID(a0)
	move.l	#MAP_BMB_BASE,BV_BASE+BV_SIZE(a0)
	move.w	#PV_B,BV_ID+BV_SIZE(a0)
	move.l	#MAP_CLEAN_BASE,BV_BASE+2*BV_SIZE(a0)
	move.w	#PV_CLEAN,BV_ID+2*BV_SIZE(a0)
	move.w	#PDF_ALL,pt_dirty+PD_FLAGS
	clr.w	pt_dirty+PD_COUNT
	move.w	#-1,pt_last
	move.w	#-1,pt_prev
	; debug palette $RGF: 8 banks of 32 registers, LOCT = 0
	moveq	#0,d0			; pixel value
	moveq	#0,d2			; bank
.bk:	move.w	d2,d3
	ror.w	#3,d3
	or.w	#DISP_BPLCON3&~$20,d3
	move.w	d3,BPLCON3(a6)
	lea	COLOR00(a6),a1
	moveq	#32-1,d1
.col:	move.w	d0,d3
	lsl.w	#4,d3			; (v >> 4) << 8 | (v & 15) << 4
	or.w	#$000f,d3
	move.w	d3,(a1)+
	addq.w	#1,d0
	dbf	d1,.col
	addq.w	#1,d2
	cmp.w	#8,d2
	blo.s	.bk
	move.w	#DISP_BPLCON3,BPLCON3(a6)
	lea	MAP_BMA,a0		; both display bitmaps, slack included
	move.l	#(MAP_BMA_SIZE+MAP_BMB_SIZE)/4-1,d1
.z:	clr.l	(a0)+
	subq.l	#1,d1
	bpl.s	.z
	movem.l	(sp)+,d0-d3/a0-a1/a6
	rts

pf_view:
	move.l	d0,-(sp)
	and.w	#3,d0
	cmp.w	#PV_CLEAN,d0
	bls.s	.ok
	moveq	#PV_CLEAN,d0
.ok:	mulu.w	#BV_SIZE,d0
	lea	pt_views,a0
	add.l	d0,a0
	move.l	(sp)+,d0
	rts

; a0 = r_snap: both VRAM layers into shadow set SN_LIST; flags; the painter's side entry
pf_snap:
	movem.l	d0-d2/a1-a2,-(sp)
	moveq	#0,d0
	move.w	SN_LIST(a0),d0
	move.l	d0,d1
	mulu.w	#MAP_VSHADOW_SET,d1
	add.l	#MAP_VSHADOW_0,d1
	move.l	d1,a1
	move.l	a1,SN_FGVRAM(a0)
	lea	MAP_ARC_FGVRAM,a2
	move.w	#$1000/4-1,d2
.f:	move.l	(a2)+,(a1)+
	dbf	d2,.f
	move.l	a1,SN_BGVRAM(a0)	; FG at +0, BG at +$1000
	lea	MAP_ARC_BGVRAM,a2
	move.w	#$1000/4-1,d2
.b:	move.l	(a2)+,(a1)+
	dbf	d2,.b
	move.w	SN_FGX(a0),d1
	sub.w	SN_BGX(a0),d1
	and.w	#15,d1
	beq.s	.nx
	or.w	#SNF_MODEMISS,SN_FLAGS(a0)
.nx:	move.w	SN_FGY(a0),d1
	sub.w	SN_BGY(a0),d1
	and.w	#15,d1
	beq.s	.ny
	or.w	#SNF_FGYOFF,SN_FLAGS(a0)
.ny:	lea	pt_side,a1
	move.w	d0,d1
	mulu.w	#PS_SIZE,d1
	add.l	d1,a1
	move.w	M2T_STAT+MT_STATE+2,PS_STATE(a1)
	move.w	M2T_STAT+MT_STEP+2,PS_STEP(a1)
	move.l	SN_BGX(a0),PS_BGX(a1)	; BGX, BGY
	move.l	SN_FGX(a0),PS_FGX(a1)	; FGX, FGY
	move.w	pt_last,pt_prev
	move.w	d0,pt_last
	movem.l	(sp)+,d0-d2/a1-a2
	rts

pf_prepare:
	lea	pt_dirty,a2
	rts

pf_commit:
spr_init:
spr_prepare:
spr_commit:
	rts

; pt_info: a0 = r_snap -> a2 = state entry to draw, a3 = its side entry (FLT_TAG: the previous
; snapshot's), d0.l = its snapshot set
pt_info:
	moveq	#0,d0
	move.w	SN_LIST(a0),d0
	bsr.s	.side
	movem.l	d0/a0,-(sp)
	moveq	#0,d0
	move.w	PS_STATE(a3),d0
	bsr	m2t_stent
	move.l	a0,a2
	movem.l	(sp)+,d0/a0
	cmp.w	#FLT_TAG,SE_FAULT(a2)
	bne.s	.x
	tst.w	pt_prev
	bmi.s	.x
	moveq	#0,d0
	move.w	pt_prev,d0
	bsr.s	.side
	movem.l	d0/a0,-(sp)
	moveq	#0,d0
	move.w	PS_STATE(a3),d0
	bsr	m2t_stent
	move.l	a0,a2
	movem.l	(sp)+,d0/a0
.x:	rts
.side:	move.l	d0,-(sp)
	mulu.w	#PS_SIZE,d0
	lea	pt_side,a3
	add.l	d0,a3
	move.l	(sp)+,d0
	rts

; a0 = r_snap, a1 = target view: the window's cells from the state's cell map
pf_emit:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	a1,a6			; a6 = view
	bsr	pt_info
	move.w	PS_BGX(a3),d4		; bgx
	move.w	PS_BGY(a3),d5
	addq.w	#8,d5
	and.w	#511,d5			; tilemap line of window line 0
	moveq	#0,d0
	move.w	d4,d0
	and.w	#15,d0
	move.l	d0,BV_WX(a6)		; bitmap x of window pixel 0
	move.w	d5,d0
	and.w	#15,d0
	move.w	d0,BV_Y(a6)		; bitmap line of window line 0
	clr.w	BVP_DX(a6)
	cmp.w	#FLT_SCROLL,SE_FAULT(a2)
	bne.s	.nd
	move.w	#1,BVP_DX(a6)
.nd:	lsr.w	#4,d4			; d4 = first tilemap column
	lsr.w	#4,d5			; d5 = first tilemap row
	moveq	#0,d0
	move.w	SE_MAP(a2),d0
	moveq	#11,d1
	lsl.l	d1,d0			; x 2,048
	add.l	DATA+DH_MAPS,d0
	lea	DATA,a4
	add.l	d0,a4			; a4 = cell map
	lea	DATA,a5
	add.l	DATA+DH_CELLS,a5	; a5 = cell addresses
	move.l	BV_BASE(a6),a3		; a3 = row start
	moveq	#0,d6			; cell row
.row:	move.w	d5,d2
	add.w	d6,d2
	and.w	#31,d2
	lsl.w	#5,d2			; map row x 32
	moveq	#0,d7			; cell column
	move.l	a3,a1
.col:	move.w	d4,d3
	add.w	d7,d3
	and.w	#31,d3
	add.w	d2,d3
	moveq	#0,d1
	move.w	(a4,d3.w*2),d1		; cell index
	move.l	(a5,d1.l*4),a0
	bsr	bq_cell
	addq.l	#2,a1
	addq.w	#1,d7
	cmp.w	#21,d7
	blo.s	.col
	lea	16*MAP_BM_LINE(a3),a3
	addq.w	#1,d6
	cmp.w	#16,d6
	blo.s	.row
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; a0 = r_snap: the normalised piece list from all 1,024 sprite-buffer entries (VERTB snapshot)
spr_snap:
	movem.l	d0-d7/a1-a4,-(sp)
	move.l	SN_PIECES(a0),a1
	lea	MAP_SPRBUF,a2
	lea	MAP_BLANK,a3
	moveq	#0,d7			; pieces
	moveq	#0,d6			; entry
.e:	movem.w	(a2),d0-d4		; words 0-4 (sign-extended; only low bytes are used)
	move.b	d0,d5
	or.b	d1,d5
	or.b	d2,d5
	or.b	d3,d5
	or.b	d4,d5
	beq	.next			; zero entry
	and.w	#$ff,d0			; x = X + 256 Xmsb - 28
	btst	#5,d1
	beq.s	.x0
	add.w	#256,d0
.x0:	sub.w	#28,d0
	cmp.w	#-16,d0
	ble.s	.next
	cmp.w	#WIN_W,d0
	bge.s	.next
	and.w	#$ff,d4			; window y = Y + 256 Ymsb - 16 - 8
	btst	#4,d1
	beq.s	.y0
	add.w	#256,d4
.y0:	sub.w	#24,d4
	cmp.w	#-16,d4
	ble.s	.next
	cmp.w	#WIN_H,d4
	bge.s	.next
	and.w	#$ff,d2			; tile = hi << 8 | lo, modulo 24,576
	lsl.w	#8,d2
	and.w	#$ff,d3
	or.w	d3,d2
.tm:	cmp.w	#24576,d2
	blo.s	.tok
	sub.w	#24576,d2
	bra.s	.tm
.tok:	move.w	d2,d5			; blank flag: bit (tile & 7) of byte tile >> 3 (the store's
	lsr.w	#3,d5			;   format, tools/build/stores.py)
	move.b	(a3,d5.w),d5
	move.w	d2,d3
	and.w	#7,d3
	btst	d3,d5
	bne.s	.next
	move.w	d0,(a1)+
	move.w	d4,(a1)+
	move.w	d2,(a1)+
	and.b	#$8f,d1
	move.b	d1,(a1)+
	moveq	#PCF_FIXED,d5
	cmp.w	#550,d6
	blo.s	.nh
	cmp.w	#867,d6
	bhi.s	.nh
	or.b	#PCF_HUD,d5
.nh:	move.b	d5,(a1)+
	addq.w	#1,d7
.next:	lea	16(a2),a2
	addq.w	#1,d6
	cmp.w	#1024,d6
	blo	.e
	move.w	d7,SN_NPIECES(a0)
	and.w	#~SNF_KEPT,SN_FLAGS(a0)
	moveq	#0,d0
	move.w	SN_LIST(a0),d0
	mulu.w	#PS_SIZE,d0
	lea	pt_side,a4
	move.w	d7,PS_NPC(a4,d0.l)
	move.l	SN_PIECES(a0),PS_PIECES(a4,d0.l)
	movem.l	(sp)+,d0-d7/a1-a4
	rts

; a0 = r_snap, a1 = target view: every piece of the drawn snapshot, in draw order
spr_emit:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	a1,a6			; a6 = view
	bsr	pt_info			; a2 = state, a3 = side entry, d0 = set
	move.l	PS_PIECES(a3),a4	; a4 = piece list of that snapshot
	moveq	#0,d7
	move.w	PS_NPC(a3),d7		; pieces
	moveq	#-1,d5			; swap pair (FLT_ORDER)
	moveq	#-1,d6
	cmp.w	#FLT_ORDER,SE_FAULT(a2)
	bne.s	.no
	move.w	SE_FP0(a2),d5
	move.w	SE_FP1(a2),d6
.no:	lea	pt_bo,a5
	moveq	#0,d4			; piece index
	bra	.next
.pc:	move.w	d4,d0			; draw-order slot -> list index
	cmp.w	d5,d0
	bne.s	.s1
	move.w	d6,d0
	bra.s	.s2
.s1:	cmp.w	d6,d0
	bne.s	.s2
	move.w	d5,d0
.s2:	lea	(a4,d0.w*8),a1		; a1 = piece
	moveq	#0,d0
	move.w	PC_TILE(a1),d0
	add.l	d0,d0
	btst	#7,PC_ATTR(a1)
	beq.s	.nf
	addq.l	#1,d0
.nf:	bsr	pt_te			; a0 = tile entry or 0
	cmp.w	#0,a0
	beq	.skip
	move.l	BV_WX(a6),d0		; bitmap x = ox + x
	add.w	PC_X(a1),d0
	move.w	BV_Y(a6),d1		; bitmap line = oy + y
	add.w	PC_Y(a1),d1
	move.w	d1,d2			; y0 = max(line, 0), y1 = min(line + 16, 256)
	bpl.s	.t0
	moveq	#0,d2
.t0:	move.w	d1,d3
	add.w	#16,d3
	cmp.w	#MAP_BM_LINES,d3
	ble.s	.t1
	move.w	#MAP_BM_LINES,d3
.t1:	sub.w	d2,d3			; lines
	ble	.skip
	clr.l	BO_FWM(a5)
	clr.l	BO_FLAGS(a5)		; FLAGS (and the padding)
	move.w	d2,d1			; skip = y0 - line
	sub.w	PC_Y(a1),d1
	sub.w	BV_Y(a6),d1
	mulu.w	#TE_LINE,d1
	add.l	a0,d1
	move.l	d1,BO_SLOT(a5)
	move.w	d2,d1			; destination = base + 384 y0 + 2 (x asr 4)
	mulu.w	#MAP_BM_LINE,d1
	add.l	BV_BASE(a6),d1
	move.w	d0,d2
	asr.w	#4,d2
	ext.l	d2
	add.l	d2,d2
	add.l	d2,d1
	move.l	d1,BO_DST(a5)
	move.l	d1,BO_CSRC(a5)
	move.w	#1,BO_W(a5)
	move.w	d3,BO_H(a5)
	and.w	#15,d0
	move.w	d0,BO_SHIFT(a5)
	moveq	#15,d0
	and.b	PC_ATTR(a1),d0
	lea	MAP_R_EXPORT+EX_PAL2BANK+16*PAL_SPR,a0
	moveq	#15,d1
	and.b	(a0,d0.w),d1
	move.w	d1,BO_BANK(a5)
	move.w	#1,BO_STRIDE(a5)
	move.l	a5,a0
	bsr	bq_object
.skip:	addq.w	#1,d4
.next:	cmp.w	d7,d4
	blo	.pc
	cmp.w	#FLT_XOR,SE_FAULT(a2)
	bne.s	.x
	bsr	bq_wait			; direct mode: every blit has ended
	move.l	BV_WX(a6),d0		; window (FP0, FP1), plane FP2
	add.w	SE_FP0(a2),d0
	move.w	BV_Y(a6),d1
	add.w	SE_FP1(a2),d1
	mulu.w	#MAP_BM_LINE,d1
	move.w	SE_FP2(a2),d2
	mulu.w	#MAP_BM_ROW,d2
	add.l	d2,d1
	move.w	d0,d2
	lsr.w	#4,d2
	add.w	d2,d2
	add.l	d2,d1
	add.l	BV_BASE(a6),d1
	move.l	d1,a0
	and.w	#15,d0
	move.w	#$8000,d1
	lsr.w	d0,d1
	eor.w	d1,(a0)
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; d0.l = key (tile x 2 + flip) -> a0 = tile entry, 0 if none (binary search)
pt_te:
	movem.l	d1-d4/a1,-(sp)
	lea	DATA,a1
	add.l	DATA+DH_TETAB,a1
	moveq	#0,d1			; lo
	move.l	DATA+DH_NTE,d2		; hi
.l:	cmp.l	d2,d1
	bhs.s	.nf
	move.l	d1,d3
	add.l	d2,d3
	lsr.l	#1,d3			; mid
	move.l	(a1,d3.l*8),d4
	cmp.l	d0,d4
	beq.s	.f
	bhi.s	.lo
	move.l	d3,d1
	addq.l	#1,d1
	bra.s	.l
.lo:	move.l	d3,d2
	bra.s	.l
.f:	move.l	4(a1,d3.l*8),a0
	movem.l	(sp)+,d1-d4/a1
	rts
.nf:	sub.l	a0,a0
	movem.l	(sp)+,d1-d4/a1
	rts

; a0 = output, a1 = view: design 3.2 registers, then the tag stripe and the border
pf_header:
	movem.l	d0-d3,-(sp)
	CMOVE	BPLCON0,DISP_BPLCON0,a0
	CMOVE	BPLCON2,DISP_BPLCON2,a0
	CMOVE	BPLCON3,DISP_BPLCON3&~$20,a0	; border on: the stripes show until line 50
	CMOVE	BPLCON4,DISP_BPLCON4,a0
	CMOVE	FMODE,DISP_FMODE,a0
	CMOVE	DIWSTRT,DISP_DIWSTRT,a0
	CMOVE	DIWSTOP,DISP_DIWSTOP,a0
	CMOVE	DDFSTRT,DISP_DDFSTRT,a0
	CMOVE	DDFSTOP,DISP_DDFSTOP,a0
	CMOVE	BPL1MOD,DISP_BPLMOD,a0
	CMOVE	BPL2MOD,DISP_BPLMOD,a0
	move.l	BV_WX(a1),d0
	add.w	BVP_DX(a1),d0		; x = bitmap x of window pixel 0
	move.l	d0,d1
	neg.l	d1
	and.w	#63,d1			; d = (-x) & 63
	move.w	d1,d2
	and.w	#15,d2
	mulu.w	#$11,d2
	lsr.w	#4,d1
	and.w	#3,d1
	mulu.w	#$4400,d1
	add.w	d1,d2
	move.w	#BPLCON1,(a0)+
	move.w	d2,(a0)+
	subq.l	#1,d0			; plane p = base + 8 ((x - 1) asr 6) + 384 Y + 48 p
	asr.l	#6,d0
	lsl.l	#3,d0
	add.l	BV_BASE(a1),d0
	move.w	BV_Y(a1),d1
	mulu.w	#MAP_BM_LINE,d1
	add.l	d1,d0
	move.w	#BPL1PT,d2
	moveq	#8-1,d3
.p:	swap	d0
	move.w	d2,(a0)+
	move.w	d0,(a0)+
	swap	d0
	addq.w	#2,d2
	move.w	d2,(a0)+
	move.w	d0,(a0)+
	addq.w	#2,d2
	add.l	#MAP_BM_ROW,d0
	dbf	d3,.p
	CWAIT	40,0,a0
	move.w	#COLOR00,(a0)+
	move.l	BV_TAG(a1),d0
	and.w	#$0fff,d0
	move.w	d0,(a0)+		; tag stripe
	CWAIT	50,0,a0
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	CMOVE	COLOR00,$000f,a0	; pixel value 0
	movem.l	(sp)+,d0-d3
	rts

	cnop	0,4
pt_views:	ds.b	3*BV_SIZE
pt_dirty:	ds.b	PD_ENTRY
pt_side:	ds.b	MAP_PIECE_LISTS*PS_SIZE
pt_bo:		ds.b	BO_SIZE
pt_last:	dc.w	-1
pt_prev:	dc.w	-1
	endc	; M2T_PAINT

	cnop	0,4
	include	"ShrinklerDecompress.S"
	cnop	0,4
	include	"m2tdata.i"		; generated: the modules, the blob table, the packed blobs
