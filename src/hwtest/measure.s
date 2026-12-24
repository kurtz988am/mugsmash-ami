; Mug Smashers Amiga - hardware test: CPU-versus-blitter contention measurements.
; Included by src/hwtest/hwtest.s. 68000 code; runs in supervisor mode with a6 = $dff000,
; SR = $2000 between runs, only our level-3 handler enabled.
;
; Time base: colour clocks (CCK, 1/3,546,895 s on PAL) = vertical-blank count x CCK per frame
; + beam line x 227 + beam position, read like the M1 HAL's hal_now. The VERTB interrupt
; stays on during the measurements (about 0.1 % of a frame). The CIA-B time-of-day counter
; (one count per raster line, from HSYNC) is only reported, as a cross-check: SYS tod50 is
; its count over 50 frames (15,650 = 50 x 313 lines on PAL in the emulator).
;
; Blitter load: a copper chain of K identical blits (64 words x 64 lines = 4,096 words each),
; started by the copper (COPCON CDANG) after a copper wait for blitter-finished, exactly as
; the M2 design runs its blits. Each block ends with a checkpoint (MOVE COP2LCL = next
; block), and the display list ends with COPJMP2, so a vertical-blank restart of the copper
; resumes the chain. The end block raises a copper interrupt; its handler time-stamps the end.
; The blitter runs at normal priority (DMACON BLTPRI off).
;
; Workloads (generated at run time into the region under test, then cpu_flush):
;   loop  register-only loop, 30 bytes: fits every instruction cache, no data accesses
;   strt  24 KB of straight-line register code: no cache holds it, every fetch goes to RAM
;   data  MOVEM copy loop: 8 KB read + 8 KB written per unit, the loop itself is cached
;   mix   24 KB of straight-line code with 7 memory operands per 16 instructions, spread
;         over a 32 KB window (a synthetic stand-in for 68000 game code)

TARGET_CPU	= 709379		; CCK (0.2 s PAL) for one CPU-alone run
TARGET_CHAIN	= 2270000		; CCK (0.64 s PAL) for one chain alone
KMAX		= 700			; chain blocks that fit the chain buffer
BLK_SIZE	= 44			; bytes per chain block
BLT_SIZE	= $1000			; BLTSIZE: 64 lines x 64 words
BLT_WORDS	= 4096
CODE_SIZE	= 24576+64		; workload code area per region
DATA_SIZE	= 32768+64		; workload data area per region (a5 = middle)
NWL		= 4			; workloads
NBM		= 4			; blitter modes
RES_SIZE	= 64			; per (region, workload) result record

; result record offsets
R_N		= 0			; units of the alone run
R_TALONE	= 4			; CCK, best of two
R_TCPU		= 8			; 4 x CCK (CPU, blitter mode m running)
R_NCPU		= 24			; 4 x units of that run
R_TBLIT		= 40			; 4 x CCK (chain with this CPU load)
R_OK		= 56			; 4 x byte: 1 valid

; ---------------------------------------------------------------- time base
; d0.l = CIA-B TOD (24-bit; one count per line on real hardware). Diagnostics only.
tod_now:
	move.w	sr,-(sp)
	or.w	#$0700,sr
	moveq	#0,d0
	move.b	$bfda00,d0		; high byte (latches the counter)
	lsl.l	#8,d0
	move.b	$bfd900,d0
	lsl.l	#8,d0
	move.b	$bfd800,d0		; low byte (releases the latch)
	move.w	(sp)+,sr
	rts

; d0.l = colour clocks since the VERTB counter started (needs a6 = $dff000 and the VERTB
; interrupt on). Line numbers change at horizontal position 2 and the VERTB request can be
; invisible at the very start of line 0: the clock reads again there (as M1's hal_now).
time_now:
	movem.l	d1-d2,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
.rd:	move.l	VPOSR(a6),d0
	move.l	VPOSR(a6),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0		; both reads on the same line?
	bne.s	.rd
	moveq	#-2,d0
	and.b	d1,d0			; horizontal position 0 or 1?
	beq.s	.rd
	move.l	d1,d0
	and.l	#$0001fff0,d0		; line 0, horizontal position below 16?
	beq.s	.rd
	moveq	#0,d2
	move.b	d1,d2			; horizontal position (CCK)
	lsr.l	#8,d1
	and.l	#$1ff,d1		; line
	move.l	vbl_cnt,d0
	btst	#5,INTREQR+1(a6)	; VERTB pending, not yet counted?
	beq.s	.np
	cmp.w	#156,d1
	bhs.s	.np
	addq.l	#1,d0
.np:	move.l	d1,-(sp)
	move.l	frame_cck,d1
	bsr	umul32
	move.l	(sp)+,d1
	mulu	#227,d1
	add.l	d1,d0
	add.l	d2,d0
	move.w	(sp)+,sr
	movem.l	(sp)+,d1-d2
	rts

; d0 = time_now - d0
time_since:
	move.l	d1,-(sp)
	move.l	d0,d1
	bsr	time_now
	sub.l	d1,d0
	move.l	(sp)+,d1
	rts

; wait until the beam is between lines 32 and 240 (copper restart far away)
wait_safe:
	move.l	d0,-(sp)
.w:	move.l	VPOSR(a6),d0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	#32,d0
	blo.s	.w
	cmp.w	#240,d0
	bhi.s	.w
	move.l	(sp)+,d0
	rts

blt_wait:
	tst.b	DMACONR(a6)		; dummy read (early BBUSY)
.w:	btst	#6,DMACONR(a6)
	bne.s	.w
	rts

; ---------------------------------------------------------------- level-3 handler
hw_l3:
	movem.l	d0-d1/a6,-(sp)
	lea	$dff000,a6
	move.w	INTREQR(a6),d1
	btst	#4,d1			; COPER: end of a chain
	beq.s	.nc
	move.w	#$0010,$dff09c
	move.w	#$0010,$dff09c
	tst.b	chain_done
	bne.s	.nc
	bsr	time_now
	move.l	d0,chain_t1
	st	chain_done
.nc:	btst	#5,d1			; VERTB
	beq.s	.nv
	move.w	#$0020,$dff09c
	move.w	#$0020,$dff09c
	addq.l	#1,vbl_cnt
.nv:	btst	#6,d1			; BLIT (never enabled; cleared if it shows up)
	beq.s	.x
	move.w	#$0040,$dff09c
	move.w	#$0040,$dff09c
.x:	movem.l	(sp)+,d0-d1/a6
	rte

; ---------------------------------------------------------------- blitter modes
; con0, con1, adat, bdat, cost (CCK per word, nominal)
bmode_tab:
	dc.w	$0fca,$1000,$0000,$0000,4	; ABCD cookie-cut, B shifted by 1
	dc.w	$0bca,$1000,$0000,$5555,3	; ACD, B from BLTBDAT
	dc.w	$09f0,$0000,$0000,$0000,2	; AD copy
	dc.w	$01f0,$0000,$aaaa,$0000,2	; D only (fill from BLTADAT)
bmode_names:
	dc.b	'ABCD',0,0,0,0
	dc.b	'ACD ',0,0,0,0
	dc.b	'AD  ',0,0,0,0
	dc.b	'D   ',0,0,0,0
	even

; d0.w = mode: set the constant blitter registers (blitter idle)
set_bmode:
	movem.l	d0/a0,-(sp)
	bsr	blt_wait
	lea	bmode_tab(pc),a0
	mulu	#10,d0
	add.w	d0,a0
	move.w	(a0)+,BLTCON0(a6)
	move.w	(a0)+,BLTCON1(a6)
	move.w	(a0)+,BLTADAT(a6)
	move.w	(a0)+,BLTBDAT(a6)
	move.l	#$ffffffff,BLTAFWM(a6)
	move.w	#0,BLTAMOD(a6)
	move.w	#0,BLTBMOD(a6)
	move.w	#0,BLTCMOD(a6)
	move.w	#0,BLTDMOD(a6)
	move.w	#0,BLTCDAT(a6)
	movem.l	(sp)+,d0/a0
	rts

; ---------------------------------------------------------------- chain
; d0.w = K: K blit blocks + the end block at chain_base
build_chain:
	movem.l	d0-d4/a0-a1,-(sp)
	move.w	d0,chain_k
	move.l	chain_base,a0
	move.w	d0,d4
	subq.w	#1,d4
	move.l	bufA,d1
	move.l	bufB,d2
	move.l	bufD,d3
.b:	move.l	#$00010000,(a0)+	; WAIT blitter finished
	move.w	#$0050,(a0)+		; BLTAPT
	swap	d1
	move.w	d1,(a0)+
	move.w	#$0052,(a0)+
	swap	d1
	move.w	d1,(a0)+
	move.w	#$004c,(a0)+		; BLTBPT
	swap	d2
	move.w	d2,(a0)+
	move.w	#$004e,(a0)+
	swap	d2
	move.w	d2,(a0)+
	move.w	#$0048,(a0)+		; BLTCPT = D buffer (in place, as a screen)
	swap	d3
	move.w	d3,(a0)+
	move.w	#$004a,(a0)+
	swap	d3
	move.w	d3,(a0)+
	move.w	#$0054,(a0)+		; BLTDPT
	swap	d3
	move.w	d3,(a0)+
	move.w	#$0056,(a0)+
	swap	d3
	move.w	d3,(a0)+
	move.w	#$0058,(a0)+		; BLTSIZE
	move.w	#BLT_SIZE,(a0)+
	move.w	#$0086,(a0)+		; COP2LCL = next block (checkpoint)
	lea	2(a0),a1
	move.w	a1,(a0)+
	dbf	d4,.b
	move.l	a0,a1			; end block
	move.l	#$00010000,(a0)+	; WAIT blitter finished
	move.l	#$009c8010,(a0)+	; INTREQ = SET | COPER
	move.w	#$0086,(a0)+		; a restart lands on this block again
	move.w	a1,(a0)+
	move.l	#$fffffffe,(a0)+
	movem.l	(sp)+,d0-d4/a0-a1
	rts

; start the chain at chain_base; run_t0 = start time
chain_go:
	move.l	d0,-(sp)
	bsr	wait_safe
	sf	chain_done
	move.w	#$0010,INTREQ(a6)
	move.w	#$0010,INTREQ(a6)
	move.w	#$c010,INTENA(a6)	; INTEN | COPER (VERTB is on already)
	bsr	time_now
	move.l	d0,run_t0
	move.l	chain_base,COP2LC(a6)
	move.w	d0,COPJMP2(a6)
	move.l	(sp)+,d0
	rts

chain_idle:
	move.w	#$0010,INTENA(a6)
	bsr	blt_wait
	bsr	wait_safe
	move.l	idle_blk,COP2LC(a6)
	rts

; d0 = chain time in CCK, CPU asleep (STOP; the VERTB interrupt wakes it once a frame)
blit_stop:
	bsr	chain_go
.w:	stop	#$2000
	tst.b	chain_done
	beq.s	.w
	move.l	chain_t1,d0
	sub.l	run_t0,d0
	bra	chain_idle

; d0 = chain time in CCK, CPU polling a chip RAM flag
blit_spin:
	bsr	chain_go
.w:	tst.b	chain_done
	beq.s	.w
	move.l	chain_t1,d0
	sub.l	run_t0,d0
	bra	chain_idle

; ---------------------------------------------------------------- workloads
; Templates: copied to the region, never run in place. Calling convention: d7.l = units
; (>= 1), a5 = middle of the 32 KB data window; trashes d0-d7/a0-a4.
wt1:
.u:	moveq	#63,d6
.i:	add.l	d1,d0
	eor.l	d0,d2
	add.l	d2,d3
	sub.l	d3,d1
	ror.l	#1,d4
	addx.l	d4,d5
	dbf	d6,.i
	subq.l	#1,d7
	bne.s	.u
	rts
wt1_end:

wt2b:					; 32 bytes, 13 register instructions
	add.l	d1,d0
	eor.l	d0,d2
	addi.w	#$1357,d3
	lsl.l	#2,d4
	move.l	d5,d6
	swap	d1
	addq.w	#3,d2
	sub.l	d4,d1
	andi.l	#$0f0f0f0f,d5
	or.w	d3,d4
	not.l	d6
	exg	d0,d3
	ext.l	d4
wt2b_end:

wt3:
.u:	lea	-8192(a5),a0
	move.l	a5,a1
	move.w	#8192/32-1,d6
.i:	movem.l	(a0)+,d0-d5/a2-a3
	add.l	d0,d1
	movem.l	d0-d5/a2-a3,(a1)
	lea	32(a1),a1
	dbf	d6,.i
	subq.l	#1,d7
	bne.s	.u
	rts
wt3_end:

wt4b:					; 48 bytes, 16 instructions, 7 memory operands
	move.w	$0124(a5),d0		; disp at +2
	add.w	d0,d1
	move.w	d1,$0346(a5)		; +8
	lea	$1000(a5),a0		; +12
	move.l	(a0)+,d2
	cmp.w	d2,d3
	beq.s	.s
	addq.w	#1,d4
.s:	move.b	$1234(a5),d5		; +24
	andi.w	#$00ff,d5
	lsl.w	#2,d5
	move.w	d5,$0780(a5)		; +34
	add.l	d4,d6
	sub.w	$2468(a5),d6		; +40
	eor.l	d6,d0
	move.l	d0,$0abc(a5)		; +46
wt4b_end:
wt4_disp:
	dc.w	2,8,12,24,34,40,46,-1

	ifne	(wt2b_end-wt2b)-32
	fail	"wt2b must be 32 bytes"
	endif
	ifne	(wt4b_end-wt4b)-48
	fail	"wt4b must be 48 bytes"
	endif

wl_names:
	dc.b	'loop',0,0,0,0
	dc.b	'strt',0,0,0,0
	dc.b	'data',0,0,0,0
	dc.b	'mix ',0,0,0,0
reg_names:
	dc.b	'chip',0,0,0,0
	dc.b	'slow',0,0,0,0
	dc.b	'fast',0,0,0,0
	even

; a0 = source, a1 = destination, d0.w = bytes (even): copy words, a1 advanced
copyw:
	move.l	d0,-(sp)
	lsr.w	#1,d0
	subq.w	#1,d0
	bmi.s	.x
.c:	move.w	(a0)+,(a1)+
	dbf	d0,.c
.x:	move.l	(sp)+,d0
	rts

; a1 = top of the generated block, a0 = write position: subq.l #1,d7 / bne.w top / rts
gen_tail:
	move.l	d0,-(sp)
	move.w	#$5387,(a0)+
	move.w	#$6600,(a0)+
	move.l	a1,d0
	sub.l	a0,d0
	move.w	d0,(a0)+
	move.w	#$4e75,(a0)+
	move.l	(sp)+,d0
	rts

; d0.w = workload, a2 = code area: generate the workload code, then flush the caches
gen_wl:
	movem.l	d0-d4/a0-a2,-(sp)
	move.l	a2,a1
	tst.w	d0
	bne.s	.n1
	lea	wt1(pc),a0
	move.w	#wt1_end-wt1,d0
	bsr	copyw
	bra	.f
.n1:	cmp.w	#1,d0
	bne.s	.n2
	move.w	#768-1,d4
.r2:	lea	wt2b(pc),a0
	moveq	#32,d0
	bsr	copyw
	dbf	d4,.r2
	move.l	a1,a0
	move.l	a2,a1
	bsr	gen_tail
	bra.s	.f
.n2:	cmp.w	#2,d0
	bne.s	.n3
	lea	wt3(pc),a0
	move.w	#wt3_end-wt3,d0
	bsr	copyw
	bra.s	.f
.n3:	move.w	#512-1,d4
.r4:	move.l	a1,d3			; start of this copy
	lea	wt4b(pc),a0
	moveq	#48,d0
	bsr	copyw
	lea	wt4_disp(pc),a0
.dp:	move.w	(a0)+,d1
	bmi.s	.dn
	bsr	rng_next
	and.w	#$7ffe,d0
	sub.w	#$4000,d0
	move.l	d3,a3
	move.w	d0,0(a3,d1.w)
	bra.s	.dp
.dn:	dbf	d4,.r4
	move.l	a1,a0
	move.l	a2,a1
	bsr	gen_tail
.f:	bsr	cpu_flush
	movem.l	(sp)+,d0-d4/a0-a2
	rts

; xorshift32 -> d0.l
rng_next:
	move.l	d1,-(sp)
	move.l	rng_state,d0
	move.l	d0,d1
	lsl.l	#8,d1
	lsl.l	#5,d1
	eor.l	d1,d0
	move.l	d0,d1
	swap	d1
	and.l	#$ffff,d1
	lsr.l	#1,d1
	eor.l	d1,d0
	move.l	d0,d1
	lsl.l	#5,d1
	eor.l	d1,d0
	move.l	d0,rng_state
	move.l	(sp)+,d1
	rts

; ---------------------------------------------------------------- runs
; a0 = code, a5 = data, d7 = units -> d0 = CCK. Preserves everything else.
cpu_run:
	movem.l	d1-d7/a0-a6,-(sp)
	move.l	a0,wl_ptr
	bsr	time_now
	move.l	d0,wl_t0
	move.l	wl_ptr,a0
	jsr	(a0)
	move.l	wl_t0,d0
	bsr	time_since
	movem.l	(sp)+,d1-d7/a0-a6
	rts

; a0 = code, a5 = data -> d7 = units for about TARGET_CPU CCK, d0 = CCK of that run
calib:
	moveq	#1,d7
.l:	bsr	cpu_run
	cmp.l	#TARGET_CPU/8,d0
	bhs.s	.sc
	cmp.l	#$00100000,d7
	bhs.s	.sc
	lsl.l	#3,d7
	bra.s	.l
.sc:	move.l	d0,d1			; t
	bne.s	.nz
	moveq	#1,d1
.nz:	move.l	#TARGET_CPU*256,d0
	bsr	udiv32			; factor x 256
	move.l	d0,d1
	move.l	d7,d0
	cmp.l	#$00100000,d0
	blo.s	.small
	lsr.l	#8,d0
	bsr	umul32
	bra.s	.set
.small:	bsr	umul32
	lsr.l	#8,d0
.set:	tst.l	d0
	bne.s	.ok
	moveq	#1,d0
.ok:	move.l	d0,d7
	bra	cpu_run

; a0 = code, a5 = data, d7 = units, chain built and blitter mode set ->
; d0 = CPU CCK, d1 = chain CCK, d2 = 1 if the CPU run ended before the chain
comb_run:
	movem.l	d3-d7/a0-a6,-(sp)
	move.l	a0,wl_ptr
	move.l	d7,wl_n
	bsr	chain_go
	move.l	wl_ptr,a0
	jsr	(a0)
	move.l	run_t0,d0
	bsr	time_since
	move.l	d0,wl_tcpu
	moveq	#0,d0
	tst.b	chain_done
	bne.s	.late
	moveq	#1,d0
.late:	move.l	d0,wl_ok
	move.l	wl_n,d0			; keep the CPU busy until the chain ends
	lsr.l	#3,d0
	addq.l	#1,d0
	move.l	d0,wl_chunk
.k:	tst.b	chain_done
	bne.s	.kd
	move.l	wl_chunk,d7
	move.l	wl_ptr,a0
	jsr	(a0)
	bra.s	.k
.kd:	bsr	chain_idle
	move.l	chain_t1,d1
	sub.l	run_t0,d1
	move.l	wl_tcpu,d0
	move.l	wl_ok,d2
	movem.l	(sp)+,d3-d7/a0-a6
	rts

; ---------------------------------------------------------------- blitter alone
measure_blt:
	movem.l	d0-d7/a0-a1,-(sp)
	bsr	rpt_si
	dc.b	'BLT mode   K  cck/w_stop  cck/w_spin  spin/stop   (blitter alone, 4096-word blits)',10,0
	even
	moveq	#0,d5			; mode
.m:	move.w	d5,d0
	bsr	set_bmode
	lea	msg_blt(pc),a0
	bsr	scr_status
	moveq	#32,d0
	bsr	build_chain
	bsr	blit_stop
	move.l	d0,d1			; t(32)
	bne.s	.nz
	moveq	#1,d1
.nz:	move.l	#TARGET_CHAIN*32,d0
	bsr	udiv32
	cmp.l	#8,d0
	bhs.s	.k1
	moveq	#8,d0
.k1:	cmp.l	#KMAX,d0
	bls.s	.k2
	move.l	#KMAX,d0
.k2:	move.w	d5,d1
	add.w	d1,d1
	lea	k_tab,a0
	move.w	d0,0(a0,d1.w)
	bsr	build_chain
	bsr	blit_stop
	move.w	d5,d1
	lsl.w	#2,d1
	lea	t_bstop,a0
	move.l	d0,0(a0,d1.w)
	bsr	blit_spin
	lea	t_bspin,a0
	move.l	d0,0(a0,d1.w)
	; report: BLT name K stop spin ratio
	bsr	rpt_si
	dc.b	'BLT ',0
	even
	lea	bmode_names(pc),a0
	move.w	d5,d0
	lsl.w	#3,d0
	add.w	d0,a0
	bsr	rpt_s
	moveq	#0,d0
	move.w	chain_k,d0
	moveq	#5,d1
	bsr	rpt_dec
	move.w	d5,d1
	lsl.w	#2,d1
	lea	t_bstop,a0
	move.l	0(a0,d1.w),d0
	bsr	cckw100
	moveq	#12,d1
	bsr	rpt_fix2
	lea	t_bspin,a0
	move.w	d5,d1
	lsl.w	#2,d1
	move.l	0(a0,d1.w),d0
	bsr	cckw100
	moveq	#12,d1
	bsr	rpt_fix2
	move.w	d5,d1
	lsl.w	#2,d1
	lea	t_bstop,a0
	move.l	0(a0,d1.w),d0
	lea	t_bspin,a0
	move.l	0(a0,d1.w),d1
	bsr	ratio1000
	moveq	#11,d1
	bsr	rpt_fix3
	bsr	rpt_nl
	addq.w	#1,d5
	cmp.w	#NBM,d5
	blo	.m
	movem.l	(sp)+,d0-d7/a0-a1
	rts

; d0 = chain CCK (chain of chain_k blocks) -> d0 = CCK per word x 100
cckw100:
	movem.l	d1-d2,-(sp)
	moveq	#0,d2
	move.w	chain_k,d2
	moveq	#12,d1
	lsl.l	d1,d2			; x 4096 words
	moveq	#100,d1
	bsr	muldiv
	movem.l	(sp)+,d1-d2
	rts

; d0 = a, d1 = b -> d0 = a * 1000 / b (b = 0: 0)
ratio1000:
	move.l	d2,-(sp)
	tst.l	d1
	beq.s	.z
	move.l	d1,d2
	move.l	#1000,d1
	bsr	muldiv
	move.l	(sp)+,d2
	rts
.z:	moveq	#0,d0
	move.l	(sp)+,d2
	rts

msg_blt:	dc.b	'Measuring: blitter alone',0
msg_reg:	dc.b	'Measuring: CPU against blitter',0
		even

; ---------------------------------------------------------------- one region
; d6.w = region index (into reg_kind/reg_code/reg_data)
measure_region:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	msg_reg(pc),a0
	bsr	scr_status
	move.w	d6,d0
	lsl.w	#2,d0
	lea	reg_code,a0
	move.l	0(a0,d0.w),a2		; code
	lea	reg_data,a0
	move.l	0(a0,d0.w),a5		; data middle
	moveq	#0,d5			; workload
.w:	move.w	d5,d0
	bsr	gen_wl
	; result record
	move.w	d6,d0
	mulu	#NWL,d0
	add.w	d5,d0
	mulu	#RES_SIZE,d0
	lea	results,a4
	add.l	d0,a4
	move.l	a2,a0
	bsr	calib
	move.l	d7,R_N(a4)
	move.l	d0,d1
	bsr	cpu_run
	cmp.l	d1,d0
	bls.s	.mn
	move.l	d1,d0
.mn:	move.l	d0,R_TALONE(a4)
	moveq	#0,d4			; blitter mode
.m:	move.w	d4,d0
	bsr	set_bmode
	move.w	d4,d1
	add.w	d1,d1
	lea	k_tab,a0
	move.w	0(a0,d1.w),d0
	bsr	build_chain
	move.l	R_N(a4),d7
	moveq	#3-1,d3			; tries
.t:	move.l	a2,a0
	bsr	comb_run
	tst.l	d2
	bne.s	.ok
	lsr.l	#1,d7
	bne.s	.t1
	moveq	#1,d7
.t1:	dbf	d3,.t
.ok:	move.w	d4,d3
	lsl.w	#2,d3
	move.l	d0,R_TCPU(a4,d3.w)
	move.l	d7,R_NCPU(a4,d3.w)
	move.l	d1,R_TBLIT(a4,d3.w)
	move.b	d2,R_OK(a4,d4.w)
	addq.w	#1,d4
	cmp.w	#NBM,d4
	blo.s	.m
	addq.w	#1,d5
	cmp.w	#NWL,d5
	blo	.w
	bsr	report_region
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; d6.w = region: CPU and BLR lines for its four workloads
report_region:
	movem.l	d0-d7/a0-a4,-(sp)
	moveq	#0,d5
.w:	move.w	d6,d0
	mulu	#NWL,d0
	add.w	d5,d0
	mulu	#RES_SIZE,d0
	lea	results,a4
	add.l	d0,a4
	bsr	rpt_si
	dc.b	'CPU ',0
	even
	bsr	rpt_regwl
	move.l	R_N(a4),d0
	moveq	#8,d1
	bsr	rpt_dec
	move.l	R_TALONE(a4),d0		; CCK per unit
	move.l	R_N(a4),d1
	bsr	udiv32
	moveq	#10,d1
	bsr	rpt_dec
	moveq	#0,d4
.c:	move.w	d4,d3
	lsl.w	#2,d3
	tst.b	R_OK(a4,d4.w)
	beq.s	.cx
	move.l	R_TALONE(a4),d0		; speed ratio = (talone/N) / (tcpu/Ncpu)
	move.l	R_TCPU(a4,d3.w),d1
	bsr	ratio1000
	move.l	R_NCPU(a4,d3.w),d1
	move.l	R_N(a4),d2
	bsr	muldiv
	moveq	#7,d1
	bsr	rpt_fix3
	bra.s	.cn
.cx:	bsr	rpt_si
	dc.b	'    ---',0
	even
.cn:	addq.w	#1,d4
	cmp.w	#NBM,d4
	blo.s	.c
	bsr	rpt_nl
	bsr	rpt_si
	dc.b	'BLR ',0
	even
	bsr	rpt_regwl
	bsr	rpt_si
	dc.b	'                  ',0
	even
	moveq	#0,d4
.b:	move.w	d4,d3
	lsl.w	#2,d3
	lea	t_bstop,a0
	move.l	0(a0,d3.w),d0		; blitter speed ratio = alone / with this CPU load
	move.l	R_TBLIT(a4,d3.w),d1
	bsr	ratio1000
	moveq	#7,d1
	bsr	rpt_fix3
	addq.w	#1,d4
	cmp.w	#NBM,d4
	blo.s	.b
	bsr	rpt_nl
	addq.w	#1,d5
	cmp.w	#NWL,d5
	blo	.w
	movem.l	(sp)+,d0-d7/a0-a4
	rts

; "reg wl" for region d6, workload d5
rpt_regwl:
	movem.l	d0/a0,-(sp)
	move.w	d6,d0
	lsl.w	#2,d0
	lea	reg_kind,a0
	move.l	0(a0,d0.w),d0
	lsl.w	#3,d0
	lea	reg_names(pc),a0
	add.w	d0,a0
	bsr	rpt_s
	bsr	rpt_sp
	lea	wl_names(pc),a0
	move.w	d5,d0
	lsl.w	#3,d0
	add.w	d0,a0
	bsr	rpt_s
	movem.l	(sp)+,d0/a0
	rts

; ---------------------------------------------------------------- cache variants
; On 68020+: loop and strt alone, caches off (as the M1 bootblock leaves a 68040/68060),
; and on a 68060 also with superscalar dispatch off. Lines: CAC reg wl cfg cck/unit ratio.
measure_cache:
	movem.l	d0-d7/a0-a6,-(sp)
	cmp.w	#20,cpu_type
	blo	.x
	lea	msg_cac(pc),a0
	bsr	scr_status
	bsr	rpt_si
	dc.b	'CAC reg  wl   cfg     cck/unit  time_ratio_vs_default (1.000 = no change)',10,0
	even
	moveq	#0,d6
.r:	cmp.w	nreg,d6
	bhs	.done
	move.w	d6,d0
	lsl.w	#2,d0
	lea	reg_code,a0
	move.l	0(a0,d0.w),a2
	lea	reg_data,a0
	move.l	0(a0,d0.w),a5
	moveq	#0,d5
.w:	move.w	d5,d0
	bsr	gen_wl
	move.w	d6,d0
	mulu	#NWL,d0
	add.w	d5,d0
	mulu	#RES_SIZE,d0
	lea	results,a4
	add.l	d0,a4
	; caches off
	move.l	cpu_opts,d0
	or.w	#CPUF_NOCACHE,d0
	move.l	fast_lo,a0
	move.l	fast_len,d1
	bsr	cpu_setup
	bsr	cpu_flush
	move.l	a2,a0
	move.l	R_N(a4),d7
	bsr	cpu_run
	move.l	d0,d3
	lea	cfg_off(pc),a1
	bsr	.line
	; 68060: superscalar off
	cmp.w	#60,cpu_type
	bne.s	.no60
	move.l	cpu_opts,d0
	and.w	#$ffff-CPUF_SUPER,d0
	move.l	fast_lo,a0
	move.l	fast_len,d1
	bsr	cpu_setup
	bsr	cpu_flush
	move.l	a2,a0
	move.l	R_N(a4),d7
	bsr	cpu_run
	move.l	d0,d3
	lea	cfg_noss(pc),a1
	bsr	.line
.no60:	move.l	cpu_opts,d0		; back to the default configuration
	move.l	fast_lo,a0
	move.l	fast_len,d1
	bsr	cpu_setup
	bsr	cpu_flush
	addq.w	#1,d5
	cmp.w	#2,d5			; loop and strt
	blo	.w
	addq.w	#1,d6
	bra	.r
.done:
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts
; d3 = lines of the variant run, a1 = config name, a4 = record (N, talone)
.line:	bsr	rpt_si
	dc.b	'CAC ',0
	even
	bsr	rpt_regwl
	bsr	rpt_sp
	move.l	a1,a0
	bsr	rpt_s
	move.l	d3,d0
	move.l	R_N(a4),d1
	bsr	udiv32
	moveq	#10,d1
	bsr	rpt_dec
	move.l	d3,d0
	move.l	R_TALONE(a4),d1
	bsr	ratio1000
	moveq	#8,d1
	bsr	rpt_fix3
	bra	rpt_nl

cfg_off:	dc.b	'nocache',0
cfg_noss:	dc.b	'noss   ',0
msg_cac:	dc.b	'Measuring: cache variants',0
		even
