; Mug Smashers Amiga - CPU support module: detection, cache setup and cache flushing for
; the 68000, 68010, 68020/EC020, 68030/EC030, 68040/LC040/EC040 and 68060/LC060/EC060.
;
; Standalone include for programs that own the machine (the HAL) or that borrow it from the
; OS and give it back (src/hwtest/). Design and the integration notes for src/hal/hal.s:
; docs/hwtest.md section 6.
;
; Rules this module follows:
;   - MOVEC only on CPUs that have the register. The 68010/68020 split comes from AttnFlags
;     (Kickstart sets those bits itself from MOVEC probes). Everything finer (030, 040, 060,
;     FPU, MMU registers) is probed with a temporary illegal-instruction / line-F handler at
;     the VBR, which resumes after the 4-byte probe instruction and reports that it trapped.
;     The resume address is recorded before each probe (cpu_arm), not taken from the stacked
;     PC: a 68LC040/EC040 stacks the address of the next instruction for an FPU instruction
;     (format $4 frame), all other cases stack the address of the probe itself.
;   - The MMU translation control register (TC) is never written. On a 68040/68060 the
;     transparent-translation registers (TTRs) take precedence over the page tables, so the
;     program's address range gets a fixed, identity-mapped cache mode whatever the MMU state
;     left by Kickstart, the accelerator's ROM or a 68040/68060.library.
;   - Chip RAM, the custom chips, the CIAs, the ROM and Zorro II space ($00000000-$00FFFFFF)
;     are never data-cached on a 68040/68060 (DTT0: cache-inhibited, precise). Instruction
;     fetches from that range are cached (ITT0), so code must be flushed after it is written
;     (cpu_flush). On a 68030 the data cache stays off; on a 68020 there is none.
;   - Caches are pushed (CPUSHA) before any change on a 68040/68060, so no dirty copyback line
;     from the previous owner is lost.
;   - MMU presence is claimed only where it is certain (cpu_mmu, below). The EC parts answer
;     the MMU register probes like the full parts, and Motorola documents no safe way to tell
;     an MC68LC040 from an MC68EC040 (on the EC040, PTEST makes random bus cycles and MOVEC to
;     URP/SRP is undefined) or an MC68EC030 from an MC68030. Only the 68060 has one
;     (cpu_mmutest): PLPA, which the MC68EC060 executes as a no-operation.
;
; API (all routines: supervisor mode, any interrupt level; they raise the mask to 7 while
; they run and restore it):
;   cpu_detect   In:  d0.l = ExecBase->AttnFlags (from exec or the bootblock).
;                Out: d0.l = CPU type (0, 10, 20, 30, 40, 60); the cpu_info block is filled.
;                Preserves d1-d7/a0-a6.
;   cpu_mmutest  Optional, 68060 only (the HAL does not need it). In: a0 = CPU_MT_BUF bytes of
;                scratch RAM below $C0000000. Out: d0.l = cpu_mmu. Preserves d1-d7/a0-a6.
;   cpu_setup    In:  d0.l = option bits (CPUF_*), a0 = fast window base, d1.l = its size
;                     (d1 = 0: no fast window). Needs cpu_detect first. Preserves all.
;   cpu_flush    Push dirty data and invalidate the instruction cache (and the 68060 branch
;                cache) after code was written or modified. Preserves all.
;   cpu_restore  Put CACR, the TTRs and the 68060 PCR back to their values at cpu_detect
;                (for programs that return to the OS). Preserves all.
;   cpu_mmuon    68040/68060 with a paged MMU (hal.s fast_mmu): translation on (a0 = root table, d0 = TC),
;                ITT0/DTT0 off, the fast window kept. Not undone by cpu_restore. Preserves all.
;
; Assemble with vasm (mot syntax). The includer selects its base CPU: define CPU_HOST_68000
; for a 68000 program; otherwise the module ends in "machine 68020" like the HAL.

CPUF_DCACHE	= 1			; bit 0: data cache on for the fast window (040/060
					;        copyback through DTT1; ignored on 020/030)
CPUF_SUPER	= 2			; bit 1: 68060 superscalar dispatch on (PCR ESS)
CPUF_NOCACHE	= 4			; bit 2: all caches off (diagnostics, CPU type kept)
CPUF_FASTEXEC	= 8			; bit 3: also cache instructions from the fast window

CPU_AFB_68010	= 0			; ExecBase->AttnFlags bits
CPU_AFB_68020	= 1

; cpu_mmu values
CPU_MMU_NONE	= 0			; no MMU registers answered: none on chip (68000-68020;
					; a 68851 next to a 68020 is not probed), or an
					; MC68EC060 found by cpu_mmutest
CPU_MMU_YES	= 1			; paged MMU present: MC68040 (has an FPU), MC68060
					; (PCR ID $0430), or a translation seen by cpu_mmutest
CPU_MMU_UNKNOWN	= 2			; MMU registers answer, but the part may be an EC
					; version: 68030, 68LC040/EC040, 68LC060/EC060 ($0431)

; cpu_mmutest results (cpu_mmu_st)
CPU_MT_NOTRUN	= 0			; not run: not a 68060, or cpu_mmu already decided
CPU_MT_XLATE	= 1			; PLPA returned the test page: paged MMU works
CPU_MT_NOXLATE	= 2			; PLPA left the address unchanged: no working paged MMU
					; (MC68EC060, or the MMU disabled by the MDIS pin)
CPU_MT_OTHER	= 3			; PLPA returned another address: not determined
CPU_MT_TRAP	= 4			; the PLPA trapped: not determined
CPU_MT_BUSY	= 5			; TC E was set at entry (the MMU is in use): not run
CPU_MT_ADDR	= 6			; buffer, code, stack or vectors at $C0000000 or above
CPU_MT_LA	= $c3a5c123		; test logical address, in the range the test's TTRs
					; leave out ($C0000000-$FFFFFFFF); never accessed
CPU_MT_BUF	= 2048			; scratch bytes cpu_mmutest needs
CPU_MT_RI	= (CPU_MT_LA>>25)&$7f	; root index (address bits 31-25)
CPU_MT_PI	= (CPU_MT_LA>>18)&$7f	; pointer index (bits 24-18)
CPU_MT_GI	= (CPU_MT_LA>>12)&$3f	; page index (bits 17-12, 4 KB pages)

; MOVEC control-register values used below, for reference: CACR $002, VBR $801, TC $003,
; ITT0 $004, ITT1 $005, DTT0 $006, DTT1 $007, PCR $808 (68060 only).
CPU_TTR_CHIP_D	= $0000c040		; 040/060 DTT0: $00xxxxxx, any FC2, cache-inhibited precise
CPU_TTR_CHIP_I	= $0000c000		; 040/060 ITT0: $00xxxxxx, any FC2, cachable
CPU_CACR_020	= $00000009		; EI | CI
CPU_CACR_030	= $00000809		; EI | CI | CD (data cache off, no burst)
CPU_CACR_040	= $00008000		; IE        (+ DE $80000000 with CPUF_DCACHE)
CPU_CACR_060	= $00c08000		; EIC | EBC | CABC  (+ EDC|ESB $a0000000 with CPUF_DCACHE)

	cnop	0,4
; ---------------------------------------------------------------- cpu_info block
cpu_info:
cpu_type:	dc.w	0		; 0, 10, 20, 30, 40, 60
cpu_fpu:	dc.b	0		; 1: FPU present (and enabled)
cpu_mmu:	dc.b	0		; CPU_MMU_NONE / _YES / _UNKNOWN (0 / 1 / 2)
cpu_attn:	dc.l	0		; AttnFlags passed in
cpu_ent_vbr:	dc.l	0		; values found at cpu_detect (0 where the CPU has none)
cpu_ent_cacr:	dc.l	0
cpu_ent_tc:	dc.l	0		; 030: PMOVE TC; 040/060: MOVEC TC
cpu_ent_itt0:	dc.l	0		; 040/060 (030: TT0)
cpu_ent_itt1:	dc.l	0		; 040/060 (030: TT1)
cpu_ent_dtt0:	dc.l	0
cpu_ent_dtt1:	dc.l	0
cpu_ent_pcr:	dc.l	0		; 060
cpu_set_cacr:	dc.l	0		; values cpu_setup wrote last
cpu_set_dtt1:	dc.l	0
cpu_set_itt1:	dc.l	0
cpu_set_pcr:	dc.l	0
cpu_mmu_pa:	dc.l	0		; cpu_mmutest: the address register after PLPA
cpu_mmu_want:	dc.l	0		; cpu_mmutest: the test page's physical address
cpu_mmu_st:	dc.b	0		; cpu_mmutest: result (CPU_MT_*)
cpu_hasttr:	dc.b	0		; 040/060 TTRs answered
cpu_trapped:	dc.b	0		; probe handler: set when the probe instruction trapped
		even
cpu_sv_ill:	dc.l	0		; saved vectors 4 and 11 during the probes
cpu_sv_linef:	dc.l	0
cpu_scratch:	dc.l	0
cpu_resume:	dc.l	0		; probe handler: address after the armed probe

; ---------------------------------------------------------------- probe trap handler
; Illegal instruction (vector 4) and line F (vector 11) while probing: flag the trap and
; resume at the address cpu_arm recorded. The stacked PC is not used: the 68000-68060 stack
; the probe's own address (format $0), except a 68LC040/EC040 executing an FPU instruction,
; which stacks the address of the next instruction (format $4). Every frame format keeps the
; PC at 2(sp), and RTE pops the frame by its format.
cpu_probe_trap:
	st	cpu_trapped
	move.l	cpu_resume(pc),2(sp)
	rte

; Arm a probe: "bsr cpu_arm" directly before a 4-byte probe instruction clears the flag and
; records the address after the probe. Preserves all registers.
cpu_arm:
	sf	cpu_trapped
	move.l	(sp),cpu_resume		; return address = the probe instruction
	addq.l	#4,cpu_resume
	rts

; ---------------------------------------------------------------- cpu_detect
cpu_detect:
	movem.l	d1-d3/a0-a2,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	lea	cpu_info(pc),a0
	moveq	#(cpu_trapped-cpu_info)/2-1,d1
.clr:	clr.w	(a0)+
	dbf	d1,.clr
	move.l	d0,cpu_attn
	btst	#CPU_AFB_68010,d0
	beq	.done			; 68000: no MOVEC at all, nothing to probe
	machine	68010
	movec	vbr,a2
	move.l	a2,cpu_ent_vbr
	move.l	4*4(a2),cpu_sv_ill
	move.l	11*4(a2),cpu_sv_linef
	lea	cpu_probe_trap(pc),a1
	move.l	a1,4*4(a2)
	move.l	a1,11*4(a2)
	move.w	#10,cpu_type
	btst	#CPU_AFB_68020,d0
	beq	.vecs			; 68010: VBR only
	machine	68020
	bsr	cpu_arm
	movec	cacr,d1
	move.l	d1,cpu_ent_cacr
	move.w	#20,cpu_type

	; 68040/68060: the TTRs answer MOVEC (also on the EC parts, where they are the ACRs)
	machine	68040
	bsr	cpu_arm
	movec	dtt0,d1
	tst.b	cpu_trapped
	bne	.not040
	st	cpu_hasttr
	move.w	#40,cpu_type
	move.l	d1,cpu_ent_dtt0
	bsr	cpu_arm
	movec	dtt1,d1
	move.l	d1,cpu_ent_dtt1
	bsr	cpu_arm
	movec	itt0,d1
	move.l	d1,cpu_ent_itt0
	bsr	cpu_arm
	movec	itt1,d1
	move.l	d1,cpu_ent_itt1
	bsr	cpu_arm
	movec	tc,d1
	tst.b	cpu_trapped
	bne.s	.notc
	move.l	d1,cpu_ent_tc
	move.b	#CPU_MMU_UNKNOWN,cpu_mmu	; the EC parts answer too: decided below if possible
.notc:	machine	68060
	bsr	cpu_arm
	movec	pcr,d1
	tst.b	cpu_trapped
	bne.s	.is040
	move.w	#60,cpu_type
	move.l	d1,cpu_ent_pcr
	; PCR ID $0430 = MC68060: FPU and MMU on chip. $0431 = MC68LC060 (MMU, no FPU) or
	; MC68EC060 (neither): the same ID, so the MMU stays "not determined" (cpu_mmutest).
	; DFP = FPU disabled.
	swap	d1
	cmp.w	#$0430,d1
	bne	.vecs
	tst.b	cpu_mmu
	beq.s	.fp60
	move.b	#CPU_MMU_YES,cpu_mmu
.fp60:	move.l	cpu_ent_pcr,d1
	btst	#1,d1			; DFP
	bne	.vecs
	move.b	#1,cpu_fpu
	bra	.vecs
	; 68040: only the MC68040 has an FPU, and it also has the MMU. Without an FPU it is an
	; MC68LC040 (MMU) or an MC68EC040 (none), which no safe probe tells apart.
.is040:	bsr	.fpuprobe
	tst.b	cpu_fpu
	beq	.vecs
	tst.b	cpu_mmu
	beq	.vecs
	move.b	#CPU_MMU_YES,cpu_mmu
	bra	.vecs

.not040:
	machine	68020
	; 68020 or 68030: CACR bit 8 (ED, data cache enable) exists on the 68030 only
	move.l	cpu_ent_cacr,d1
	move.l	d1,d2
	or.w	#$0100,d2
	movec	d2,cacr
	movec	cacr,d2
	or.w	#$0800,d1		; restore, clearing the data cache in case ED was set
	movec	d1,cacr
	btst	#8,d2
	beq.s	.is020
	move.w	#30,cpu_type
	machine	68030
	lea	cpu_scratch(pc),a0
	bsr	cpu_arm
	pmove	tc,(a0)
	tst.b	cpu_trapped
	bne.s	.no030mmu
	move.l	(a0),cpu_ent_tc
	move.b	#CPU_MMU_UNKNOWN,cpu_mmu	; an MC68EC030 is not ruled out
.no030mmu:
	bsr	cpu_arm
	pmove	tt0,(a0)		; also answers on the EC030 (AC0)
	tst.b	cpu_trapped
	bne.s	.is020
	move.l	(a0),cpu_ent_itt0
	bsr	cpu_arm
	pmove	tt1,(a0)
	move.l	(a0),cpu_ent_itt1
.is020:	bsr.s	.fpuprobe
	bra.s	.vecs

; FPU probe on 020/030/040: FMOVE.L FPCR,D1 takes the line-F exception without an FPU
.fpuprobe:
	fpu	1
	bsr	cpu_arm
	fmove.l	fpcr,d1
	tst.b	cpu_trapped
	bne.s	.nofpu
	move.b	#1,cpu_fpu
.nofpu:	rts

.vecs:	machine	68010
	move.l	cpu_ent_vbr(pc),a2
	move.l	cpu_sv_ill(pc),4*4(a2)
	move.l	cpu_sv_linef(pc),11*4(a2)
.done:	machine	68000
	move.w	(sp)+,sr
	moveq	#0,d0
	move.w	cpu_type(pc),d0
	movem.l	(sp)+,d1-d3/a0-a2
	rts

; ---------------------------------------------------------------- cpu_setup
cpu_setup:
	movem.l	d0-d4/a0,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	move.l	d0,d3			; options
	move.w	cpu_type(pc),d2
	cmp.w	#20,d2
	blo	.x			; 68000/68010: no caches
	cmp.w	#40,d2
	bhs.s	.c40
	machine	68020
	move.l	#CPU_CACR_020,d0
	cmp.w	#30,d2
	bne.s	.c2
	move.l	#CPU_CACR_030,d0
.c2:	btst	#2,d3			; CPUF_NOCACHE: keep only the clear bits
	beq.s	.c2w
	and.w	#$0808,d0
.c2w:	movec	d0,cacr
	move.l	d0,cpu_set_cacr
	bra	.x

	; 68040 / 68060
.c40:	machine	68040
	cpusha	bc			; write back every dirty line, invalidate
	moveq	#0,d0
	movec	d0,cacr			; caches off while the TTRs change
	nop
	move.l	#CPU_TTR_CHIP_D,d0
	movec	d0,dtt0
	move.l	#CPU_TTR_CHIP_I,d0
	movec	d0,itt0
	; fast window: DTT1 (copyback) and ITT1 (cachable) if it lies above $00FFFFFF
	moveq	#0,d0			; DTT1
	moveq	#0,d4			; ITT1
	tst.l	d1
	beq.s	.nowin
	move.l	a0,d2
	cmp.l	#$01000000,d2
	blo.s	.nowin
	bsr	cpu_ttr_cover		; d2 = base, d1 = size -> d0 = TTR address/mask part
	move.l	d0,d4
	or.w	#$c000,d4		; ITT1: enabled, any FC2, cachable
	or.w	#$c020,d0		; DTT1: enabled, any FC2, copyback
	btst	#0,d3			; CPUF_DCACHE?
	bne.s	.dw
	moveq	#0,d0
.dw:	btst	#3,d3			; CPUF_FASTEXEC?
	bne.s	.nowin
	moveq	#0,d4
.nowin:	movec	d0,dtt1
	move.l	d0,cpu_set_dtt1
	movec	d4,itt1
	move.l	d4,cpu_set_itt1
	cinva	bc
	move.w	cpu_type(pc),d2
	cmp.w	#60,d2
	beq.s	.c60
	move.l	#CPU_CACR_040,d0
	btst	#0,d3
	beq.s	.c4w
	bset	#31,d0			; DE
.c4w:	btst	#2,d3
	beq.s	.c4x
	moveq	#0,d0
.c4x:	movec	d0,cacr
	move.l	d0,cpu_set_cacr
	bra.s	.x
.c60:	machine	68060
	move.l	#CPU_CACR_060,d0
	btst	#0,d3
	beq.s	.c6w
	or.l	#$a0000000,d0		; EDC | ESB
.c6w:	btst	#2,d3
	beq.s	.c6x
	moveq	#0,d0
.c6x:	movec	d0,cacr
	move.l	d0,cpu_set_cacr
	movec	pcr,d0
	bclr	#0,d0			; ESS
	btst	#1,d3			; CPUF_SUPER?
	beq.s	.c6p
	bset	#0,d0
.c6p:	movec	d0,pcr
	move.l	d0,cpu_set_pcr
.x:	machine	68000
	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d4/a0
	rts

; d2 = window base (>= $01000000), d1 = size -> d0 = base<<24 | mask<<16, the smallest TTR
; address/mask pair that covers the window (TTRs compare address bits 31-24; a mask bit of 1
; means "don't care"). Trashes d1, d2.
cpu_ttr_cover:
	add.l	d2,d1
	subq.l	#1,d1			; last address
	rol.l	#8,d2
	and.l	#$ff,d2			; first 16 MB block
	rol.l	#8,d1
	and.l	#$ff,d1			; last 16 MB block
	moveq	#0,d0			; k: number of low "don't care" bits
.m:	cmp.w	d1,d2
	beq.s	.ok
	lsr.w	#1,d1
	lsr.w	#1,d2
	addq.w	#1,d0
	bra.s	.m
.ok:	lsl.w	d0,d2			; base = (first >> k) << k
	moveq	#1,d1
	lsl.w	d0,d1
	subq.w	#1,d1			; mask = 2^k - 1
	moveq	#0,d0
	move.b	d2,d0
	lsl.w	#8,d0
	move.b	d1,d0
	swap	d0			; base << 24 | mask << 16
	clr.w	d0
	rts

; ---------------------------------------------------------------- cpu_flush
cpu_flush:
	move.l	d0,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	move.w	cpu_type(pc),d0
	cmp.w	#20,d0
	blo.s	.x
	cmp.w	#40,d0
	bhs.s	.f40
	machine	68020
	movec	cacr,d0
	or.w	#$0808,d0		; CI (and CD on the 68030; unused bit on the 68020)
	movec	d0,cacr
	bra.s	.x
.f40:	machine	68040
	cpusha	bc
	cmp.w	#60,d0
	bne.s	.x
	machine	68060
	movec	cacr,d0
	bset	#22,d0			; CABC: clear the branch cache too
	movec	d0,cacr
.x:	machine	68000
	move.w	(sp)+,sr
	move.l	(sp)+,d0
	rts

	ifd	WHD
; ---------------------------------------------------------------- cpu_whd (w234)
; Under WHDLoad: d0.l = AttnFlags; cpu_info from them only (WHDLoad owns the VBR, the CACR and the MMU:
; no exception probes, nothing written). Preserves all.
cpu_whd:
	movem.l	d1/a0,-(sp)
	lea	cpu_info(pc),a0
	moveq	#(cpu_trapped-cpu_info)/2-1,d1
.clr:	clr.w	(a0)+
	dbf	d1,.clr
	move.l	d0,cpu_attn
	moveq	#60,d1
	tst.b	d0			; AFF_68060 (bit 7)
	bmi.s	.t
	moveq	#40,d1
	btst	#3,d0
	bne.s	.t
	moveq	#30,d1
	btst	#2,d0
	bne.s	.t
	moveq	#20,d1
	btst	#1,d0
	bne.s	.t
	moveq	#0,d1
.t:	move.w	d1,cpu_type
	moveq	#$70,d1			; AFF_68881 | AFF_68882 | AFF_FPU40
	and.b	d0,d1
	beq.s	.x
	move.b	#1,cpu_fpu
.x:	movem.l	(sp)+,d1/a0
	rts
	endc

	ifnd	SND_SET			; (s4m2c) not in the sound-set builds: unreferenced there (hwtest only)
; ---------------------------------------------------------------- cpu_restore
cpu_restore:
	movem.l	d0-d1,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	move.w	cpu_type(pc),d1
	cmp.w	#20,d1
	blo.s	.x
	cmp.w	#40,d1
	bhs.s	.r40
	machine	68020
	move.l	cpu_ent_cacr(pc),d0
	or.w	#$0808,d0
	movec	d0,cacr
	bra.s	.x
.r40:	machine	68040
	cpusha	bc
	moveq	#0,d0
	movec	d0,cacr
	nop
	move.l	cpu_ent_dtt0(pc),d0
	movec	d0,dtt0
	move.l	cpu_ent_dtt1(pc),d0
	movec	d0,dtt1
	move.l	cpu_ent_itt0(pc),d0
	movec	d0,itt0
	move.l	cpu_ent_itt1(pc),d0
	movec	d0,itt1
	cinva	bc
	cmp.w	#60,d1
	bne.s	.r4c
	machine	68060
	move.l	cpu_ent_pcr(pc),d0
	movec	d0,pcr
.r4c:	machine	68040
	move.l	cpu_ent_cacr(pc),d0
	movec	d0,cacr
.x:	machine	68000
	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d1
	rts
	endc				; SND_SET

	ifd	FAST_MMU			; (the HAL's m2.py --fast-mmu 1 only)
; ---------------------------------------------------------------- cpu_mmuon
; 68040/68060 with a working paged MMU only (the caller decides: hal.s fast_mmu). In: a0 = the root table
; (512-byte aligned; descriptors preset used and modified, so the table walk only reads them), d0 = TC (E
; set). Translation then applies to every access that no TTR matches: ITT0/DTT0 off (a TTR bypasses the
; MMU; the descriptors give the cache modes of $00xxxxxx); ITT1/DTT1 as cpu_setup set them, except that
; DTT1 takes ITT1's window (cachable; data cached only with CACR DE) where cpu_setup left it off, so that
; the program's fast window stays reachable. URP = SRP = a0. Caches pushed and off during the change, the
; ATCs flushed before and after, then CACR as cpu_setup set it. Preserves all.
cpu_mmuon:
	movem.l	d0-d1,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	machine	68040
	move.l	d0,d1
	cpusha	bc			; the tables and the copy to memory: the table walk reads memory
	moveq	#0,d0
	movec	d0,cacr
	nop
	pflusha
	movec	a0,urp
	movec	a0,srp
	move.l	cpu_set_dtt1,d0
	bne.s	.dw
	move.l	cpu_set_itt1,d0
	clr.w	d0
	or.w	#$c000,d0		; enabled, any FC2, cachable (write-through)
	movec	d0,dtt1
	move.l	d0,cpu_set_dtt1
.dw:	moveq	#0,d0
	movec	d0,itt0
	movec	d0,dtt0
	movec	d1,tc
	pflusha
	cinva	bc
	move.l	cpu_set_cacr,d0
	movec	d0,cacr
	nop
	machine	68000
	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d1
	rts
	endc
; ---------------------------------------------------------------- cpu_mmutest
; Decides cpu_mmu on a 68060 with PCR ID $0431 (MC68LC060 or MC68EC060): asks the MMU to
; translate CPU_MT_LA with PLPAR through a three-level table (4 KB pages) built in the
; caller's buffer, which maps that one page to a page of the buffer.
;
; Why it is safe on every 68060 variant (M68060 User's Manual, sections 1.1.2 and D):
;   - For the test, the four TTRs cover $00000000-$BFFFFFFF, which holds everything the CPU
;     really accesses meanwhile (this code, the stack, the vectors, the buffer; checked
;     first). TTRs work the same on all variants and take precedence over the MMU, so setting
;     TC E changes no real access. Caches are off during the test.
;   - CPU_MT_LA is never accessed: PLPA only translates it. On the MC68EC060 PLPA and PFLUSH
;     are no-operations, and MOVEC to URP, SRP and TC E report no exception.
;   - The descriptors are preset "used", so the table walk only reads them.
;   - An exception during the walk (access error, or an unexpected illegal/line-F trap) is
;     caught by the armed probe handler, which resumes after the probe.
; Not run (cpu_mmu kept) if the CPU is not a 68060, cpu_mmu is already decided, TC E is set
; at entry (the MMU is in use: left alone), or anything above lies at $C0000000 or higher.
; In:  a0 = CPU_MT_BUF bytes of scratch RAM (any alignment). Supervisor. Needs cpu_detect.
; Out: d0.l = cpu_mmu; cpu_mmu_st, cpu_mmu_pa, cpu_mmu_want filled. Preserves d1-d7/a0-a6.
;      CACR, TC, URP, SRP, DFC, the TTRs and the vectors are left as found.
	ifd	SND_SET			; (session 32) not in the sound-set builds without FAST_MMU: unreferenced there
	ifnd	FAST_MMU			; (hal.s fast_mmu is the HAL's only caller; hwtest has no SND_SET): 504 b of
CPU_NOMT	= 1			; the resident
	endc
	endc
	ifnd	CPU_NOMT
cpu_mmutest:
	movem.l	d1-d7/a0-a5,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	moveq	#CPU_MT_NOTRUN,d7
	ifd	FAST_MMU
	cmp.w	#40,cpu_type		; FAST_MMU builds (hal.s fast_mmu): also a 68040 without FPU, by PTESTR
	blo	.st
	else
	cmp.w	#60,cpu_type
	bne	.st
	endc
	cmp.b	#CPU_MMU_UNKNOWN,cpu_mmu
	bne	.st
	; everything accessed during the test must lie below $C0000000
	moveq	#CPU_MT_ADDR,d7
	move.l	#$c0000000-CPU_MT_BUF,d2
	cmp.l	d2,a0
	bhs	.st
	lea	cpu_probe_trap(pc),a1
	cmp.l	d2,a1
	bhs	.st
	lea	cpu_mt_end(pc),a1
	cmp.l	d2,a1
	bhs	.st
	cmp.l	d2,sp
	bhs	.st
	machine	68060
	movec	vbr,a5
	cmp.l	d2,a5
	bhs	.st
	moveq	#CPU_MT_BUSY,d7
	movec	tc,d6			; TC at entry
	btst	#15,d6			; E: the MMU is in use
	bne	.st
	; the table: root (512-byte aligned), pointer table (+512), page table (+1024)
	move.l	a0,d0
	add.l	#511,d0
	and.w	#$fe00,d0
	move.l	d0,a2
	move.l	a2,a1
	move.w	#1280/4-1,d0
.cl:	clr.l	(a1)+			; every other descriptor invalid
	dbf	d0,.cl
	lea	512(a2),a3
	lea	1024(a2),a4
	move.l	a3,d0
	or.w	#$000a,d0		; U | resident
	move.l	d0,CPU_MT_RI*4(a2)
	move.l	a4,d0
	or.w	#$000a,d0
	move.l	d0,CPU_MT_PI*4(a3)
	move.l	a2,d5
	and.w	#$f000,d5		; target: the buffer's own 4 KB page (never accessed)
	move.l	d5,d0
	or.w	#$0009,d0		; U | resident; any privilege, writable, cachable
	move.l	d0,CPU_MT_GI*4(a4)
	add.l	#CPU_MT_LA&$fff,d5
	move.l	d5,cpu_mmu_want
	; caches clean and off
	cpusha	bc
	movec	cacr,d4			; CACR at entry
	moveq	#0,d0
	movec	d0,cacr
	nop
	movec	dtt0,d0			; save the registers the test changes
	move.l	d0,-(sp)
	movec	dtt1,d0
	move.l	d0,-(sp)
	movec	itt0,d0
	move.l	d0,-(sp)
	movec	itt1,d0
	move.l	d0,-(sp)
	movec	urp,d0
	move.l	d0,-(sp)
	movec	srp,d0
	move.l	d0,-(sp)
	movec	dfc,d0
	move.l	d0,-(sp)
	move.l	2*4(a5),-(sp)
	move.l	4*4(a5),-(sp)
	move.l	11*4(a5),-(sp)
	lea	cpu_probe_trap(pc),a1
	move.l	a1,2*4(a5)		; access error
	move.l	a1,4*4(a5)		; illegal instruction
	move.l	a1,11*4(a5)		; line F
	move.l	#$007fc040,d0		; $00-$7F xxxxxx, any FC2, data cache-inhibited precise
	movec	d0,dtt0
	move.l	#$803fc040,d0		; $80-$BF xxxxxx
	movec	d0,dtt1
	move.l	#$007fc000,d0		; the same for instructions (cachable; caches are off)
	movec	d0,itt0
	move.l	#$803fc000,d0
	movec	d0,itt1
	movec	a2,urp
	movec	a2,srp
	moveq	#5,d0			; supervisor data space for PLPA
	movec	d0,dfc
	pflusha				; no stale translation left in the ATCs
	move.l	#$8000,d0		; E, 4 KB pages
	movec	d0,tc
	nop
	move.l	#CPU_MT_LA,a1
	ifd	FAST_MMU
	cmp.w	#60,cpu_type
	bne.s	.pt40
	endc
	bsr	cpu_arm
	plpar	(a1)
	nop				; probe + NOP = the 4 bytes cpu_arm skips on a trap
	ifd	FAST_MMU
	bra.s	.ptx
.pt40:	machine	68040			; 68040: PTESTR (DFC 5, SRP), then MMUSR: R and the physical page
	bsr	cpu_arm
	ptestr	(a1)
	nop
	tst.b	cpu_trapped
	bne.s	.ptx
	bsr	cpu_arm
	movec	mmusr,d0		; 4 bytes, as cpu_arm skips
	tst.b	cpu_trapped
	bne.s	.ptx
	btst	#0,d0			; R: resident
	beq.s	.ptx			; no translation: a1 stays CPU_MT_LA
	and.w	#$f000,d0
	or.w	#CPU_MT_LA&$fff,d0
	move.l	d0,a1
.ptx:	machine	68060
	endc
	moveq	#0,d0
	movec	d0,tc
	nop
	pflusha				; drop the test entry
	move.l	a1,cpu_mmu_pa
	moveq	#CPU_MT_TRAP,d7
	tst.b	cpu_trapped
	bne.s	.res
	moveq	#CPU_MT_NOXLATE,d7
	cmp.l	#CPU_MT_LA,a1
	beq.s	.res
	moveq	#CPU_MT_OTHER,d7
	cmp.l	cpu_mmu_want(pc),a1
	bne.s	.res
	moveq	#CPU_MT_XLATE,d7
.res:	move.l	(sp)+,11*4(a5)
	move.l	(sp)+,4*4(a5)
	move.l	(sp)+,2*4(a5)
	move.l	(sp)+,d0
	movec	d0,dfc
	move.l	(sp)+,d0
	movec	d0,srp
	move.l	(sp)+,d0
	movec	d0,urp
	move.l	(sp)+,d0
	movec	d0,itt1
	move.l	(sp)+,d0
	movec	d0,itt0
	move.l	(sp)+,d0
	movec	d0,dtt1
	move.l	(sp)+,d0
	movec	d0,dtt0
	movec	d6,tc			; as found (E clear)
	cinva	bc
	movec	d4,cacr
	nop
	cmp.b	#CPU_MT_XLATE,d7
	bne.s	.r1
	move.b	#CPU_MMU_YES,cpu_mmu
.r1:	cmp.b	#CPU_MT_NOXLATE,d7
	bne.s	.st
	move.b	#CPU_MMU_NONE,cpu_mmu
.st:	machine	68000
	move.b	d7,cpu_mmu_st
	move.w	(sp)+,sr
	moveq	#0,d0
	move.b	cpu_mmu(pc),d0
	movem.l	(sp)+,d1-d7/a0-a5
	rts
cpu_mt_end:
	endc				; CPU_NOMT


	ifd	CPU_HOST_68000
	machine	68000
	else
	machine	68020
	endif
