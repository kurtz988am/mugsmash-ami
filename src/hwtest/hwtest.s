; Mug Smashers Amiga - real-hardware test program (bootable disk, all Amigas: OCS/ECS/AGA,
; 68000-68060, Kickstart 1.2-3.1, PAL; NTSC tolerated). Guide: docs/hwtest.md.
;
; What it does, in order:
;   1. With the OS running: reads exec, graphics.library, the memory list and the Kickstart
;      ROM header; copies the ROM's default font; allocates its buffers (chip RAM, and a block
;      in slow and in fast RAM when they exist).
;   2. Borrows the machine: Forbid, OwnBlitter, LoadView(NULL), Disable, SuperState, own stack,
;      own level-3 vector; detects the CPU and sets its caches (src/hal/cpu.s: chip RAM never
;      data-cached, instruction caches on, 68040/68060 fast RAM copyback).
;   3. Measures (measure.s): blitter alone; four CPU workloads alone and with the blitter
;      running in four channel modes, in chip, slow and fast RAM; cache variants.
;      Tests (pause.s) blitter pause/resume through DMACON BLTEN.
;   4. Gives the machine back (caches, vectors, DMA, interrupts, copper, view), writes the
;      report into RESULTS.TXT on this disk through trackdisk.device.
;   5. 68060 with PCR ID $0431 only (LC060 or EC060): borrows the machine once more for the
;      MMU translation test (cpu_mmutest), completes the report and saves it again. Should
;      that test hang, the file of step 4 holds everything else.
;   6. Shows the report in pages of 30 lines (left mouse button or joystick fire: next page;
;      right mouse button: reboot). On AGA the page after the last one is the FMODE 3 scroll
;      test (scroll.s). Then reboots.
; Hang markers: a purple screen = CPU detection or cache setup; during the measurements row 2
; names the step that runs; the MMU test shows its own screen.
;
; Build: tools/build/hwtest.py (assembles this file twice to find the relocations, adds the
; OFS filesystem and src/hwtest/boot.s). 68000 code; CPU-specific parts use "machine".

	machine	68000
CPU_HOST_68000	= 1

; ---- exec / graphics
LVO_Supervisor	= -30
LVO_Disable	= -120
LVO_Enable	= -126
LVO_Forbid	= -132
LVO_Permit	= -138
LVO_SuperState	= -150
LVO_UserState	= -156
LVO_AllocMem	= -198
LVO_AllocAbs	= -204
LVO_CloseLibrary = -414
LVO_DoIO	= -456
LVO_OpenLibrary	= -552
LVO_CacheClearU	= -636
LVO_ColdReboot	= -726
LVO_LoadView	= -222
LVO_WaitBlit	= -228
LVO_WaitTOF	= -270
LVO_OwnBlitter	= -456
LVO_DisownBlitter = -462
MEMF_CHIP	= 2
MEMF_CLEAR	= $10000
CMD_WRITE	= 3
CMD_UPDATE	= 4
TD_MOTOR	= 9

; ---- custom chips (offsets from $dff000)
DMACONR		= $002
VPOSR		= $004
ADKCONR		= $010
POTINP		= $016
INTENAR		= $01c
INTREQR		= $01e
COPCON		= $02e
POTGO		= $034
BLTCON0		= $040
BLTCON1		= $042
BLTAFWM		= $044
BLTCPT		= $048
BLTBPT		= $04c
BLTAPT		= $050
BLTDPT		= $054
BLTSIZE		= $058
BLTCMOD		= $060
BLTBMOD		= $062
BLTAMOD		= $064
BLTDMOD		= $066
BLTCDAT		= $070
BLTBDAT		= $072
BLTADAT		= $074
DENISEID	= $07c
COP1LC		= $080
COP2LC		= $084
COPJMP1		= $088
COPJMP2		= $08a
DMACON		= $096
INTENA		= $09a
INTREQ		= $09c
ADKCON		= $09e
BPLCON3		= $106
BPLCON4		= $10c
SPR0POS		= $140
COLOR00		= $180
FMODE		= $1fc

CHAIN_LEN	= KMAX*BLK_SIZE+32	; bytes per chain half (multiple of 8)
REG_BYTES	= CODE_SIZE+DATA_SIZE
STACK_SIZE	= 4096
FILE_BLOCKS	= 25			; header + up to 24 data blocks
VERSION		= 1

	ifnd	HW_ORG
HW_ORG		= 0
	endif
	org	HW_ORG
; ---------------------------------------------------------------- header + relocation
hw_base:
	bra.w	hw_pic			; +0
	dc.b	'MUGH'			; +4
hw_reloc:	dc.l	0		; +8: offset of the relocation table (hwtest.py)
hw_res_hdr:	dc.l	0		; +12: RESULTS.TXT header block
hw_res_n:	dc.l	0		; +16: its data blocks (contiguous after the header)
hw_build:	dc.l	0		; +20: build number
hw_tmpl:	ds.b	512		; +24: RESULTS.TXT header block template

; Entry from the bootblock: a0 = this program, a1 = IOStdReq, a6 = ExecBase, d0 = flags,
; user mode. Position-independent until the relocation is done.
hw_pic:
	lea	hw_base(pc),a2
	move.l	a2,d1
	move.l	hw_reloc(pc),d2
	lea	0(a2,d2.l),a3
	move.l	(a3)+,d3		; count
	bra.s	.rn
.rl:	move.l	(a3)+,d2
	add.l	d1,0(a2,d2.l)
.rn:	subq.l	#1,d3
	bcc.s	.rl
	cmp.w	#37,20(a6)
	blo.s	.old
	movem.l	d0/a1/a6,-(sp)
	jsr	LVO_CacheClearU(a6)
	movem.l	(sp)+,d0/a1/a6
	bra.s	.go
.old:	btst	#1,297(a6)		; AttnFlags: 68020 or better on Kickstart < 2.04
	beq.s	.go
	movem.l	d0/a1/a5-a6,-(sp)
	lea	.sup(pc),a5
	jsr	LVO_Supervisor(a6)
	movem.l	(sp)+,d0/a1/a5-a6
	bra.s	.go
.sup:	machine	68020
	movec	cacr,d0
	or.w	#$0808,d0
	movec	d0,cacr
	machine	68000
	rte
.go:	jmp	hw_main

; ---------------------------------------------------------------- main
hw_main:
	move.l	a6,execbase
	move.l	a1,ioreq
	move.l	d0,bootflags
	move.l	#$9e3779b9,rng_state
	bsr	os_info
	tst.w	alloc_fail
	bne	fatal
	bsr	takeover		; supervisor, own stack, SR $2000
	bsr	sys_hw
	bsr	report_header
	bsr	run_tests
	bsr	giveback		; user mode, OS running again
	bsr	save_results
	bsr	mmu_phase		; LC/EC060 only: MMU translation test, then saves again
	bsr	rpt_done		; report final (state 'DONE' for the emulator harness)
	bsr	ui			; never returns (reboots)
fatal:	lea	$dff000,a0		; not enough memory: flicker for a few seconds, reboot
	move.l	#400000,d1
.f:	move.w	d1,COLOR00(a0)
	subq.l	#1,d1
	bne.s	.f
	bra	reboot

; ---------------------------------------------------------------- OS phase
os_info:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	execbase,a6
	move.w	20(a6),exec_ver
	move.w	22(a6),exec_rev
	moveq	#0,d0
	move.w	296(a6),d0
	move.l	d0,attn
	move.l	62(a6),maxlocmem
	move.b	530(a6),vbfreq
	move.l	$00ffffec,d0		; Kickstart ROM size (long at end - $14)
	move.l	d0,rom_size
	lea	$01000000,a0
	sub.l	d0,a0
	move.l	a0,rom_base
	move.w	12(a0),kick_ver
	move.w	14(a0),kick_rev
	; graphics.library: version, font, display flags, chip revision bits
	lea	gfxname(pc),a1
	moveq	#0,d0
	jsr	LVO_OpenLibrary(a6)
	move.l	d0,gfxbase
	beq.s	.nogfx
	move.l	d0,a1
	move.w	20(a1),gfx_ver
	move.w	206(a1),gfx_dflags
	cmp.w	#39,20(a1)
	blo.s	.nocr
	move.b	236(a1),gfx_chiprev
	st	gfx_hascr
.nocr:	move.l	154(a1),a0		; DefaultFont
	bsr	font_init
.nogfx:
	movem.l	a6,-(sp)		; chipset class now: the AGA scroll test needs memory
	lea	$dff000,a6
	bsr	sys_chips
	movem.l	(sp)+,a6
	; memory list
	jsr	LVO_Forbid(a6)
	lea	322(a6),a0
	move.l	(a0),a2			; first MemHeader
	lea	memtab,a3
	moveq	#0,d7			; entries
.mh:	tst.l	(a2)
	beq	.mhe
	cmp.w	#8,d7
	bhs	.mnext
	move.w	14(a2),d0		; attributes
	move.w	d0,(a3)
	move.l	20(a2),4(a3)		; lower
	move.l	24(a2),8(a3)		; upper
	move.l	28(a2),12(a3)		; free
	; kind: 0 chip, 1 slow ($C00000-$DBFFFF, not chip), 2 fast
	moveq	#0,d1
	btst	#1,d0
	bne.s	.k
	moveq	#2,d1
	move.l	20(a2),d2
	cmp.l	#$00c00000,d2
	blo.s	.k
	cmp.l	#$00dc0000,d2
	bhs.s	.k
	moveq	#1,d1
.k:	move.w	d1,2(a3)
	; slow / fast: keep the header with the most free memory for the test block
	tst.w	d1
	beq.s	.mn2
	lea	slow_mh,a0
	cmp.w	#1,d1
	beq.s	.sl
	lea	fast_mh,a0
.sl:	move.l	(a0),d2
	beq.s	.take
	move.l	d2,a1
	move.l	28(a1),d2
	cmp.l	28(a2),d2
	bhs.s	.mn2
.take:	move.l	a2,(a0)
.mn2:	lea	16(a3),a3
	addq.w	#1,d7
.mnext:	move.l	(a2),a2
	bra	.mh
.mhe:	move.w	d7,nmem
	; test blocks in slow and fast RAM (AllocAbs inside the chosen header's free list)
	move.l	slow_mh,a2
	bsr	alloc_in
	move.l	d0,slow_blk
	move.l	fast_mh,a2
	bsr	alloc_in
	move.l	d0,fast_blk
	jsr	LVO_Permit(a6)
	; chip buffers
	move.l	#SCR_SIZE,d0
	bsr	chipalloc
	move.l	d0,scr_base
	beq	.fail
	move.l	#4096,d0
	bsr	chipalloc
	move.l	d0,cop_mem
	beq	.fail
	move.l	#6*8192,d0
	bsr	chipalloc
	move.l	d0,bufA
	beq	.fail
	add.l	#8192,d0
	move.l	d0,bufB
	add.l	#8192,d0
	move.l	d0,bufD
	add.l	#8192,d0
	move.l	d0,bufDinit
	add.l	#8192,d0
	move.l	d0,bufDref
	add.l	#8192,d0
	move.l	d0,bufDtest
	move.l	#2*CHAIN_LEN,d0
	bsr	chipalloc
	tst.l	d0
	beq	.fail
	move.l	d0,d1			; use the half that does not cross a 64 KB page
	add.l	#CHAIN_LEN-1,d1
	swap	d1
	move.l	d0,d2
	swap	d2
	cmp.w	d1,d2
	beq.s	.ch1
	add.l	#CHAIN_LEN,d0
.ch1:	move.l	d0,chain_base
	move.l	#RPT_HDR+RPT_MAX+16,d0
	bsr	chipalloc
	move.l	d0,rpt_buf
	beq	.fail
	move.l	#FILE_BLOCKS*512,d0
	bsr	chipalloc
	move.l	d0,file_buf
	beq	.fail
	move.l	#STACK_SIZE,d0
	bsr	chipalloc
	tst.l	d0
	beq	.fail
	add.l	#STACK_SIZE,d0
	move.l	d0,stack_top
	move.l	#REG_BYTES,d0
	bsr	chipalloc
	move.l	d0,chip_blk
	beq	.fail
	move.l	#CPU_MT_BUF,d0		; MMU test table (68060 only, mmu_phase)
	bsr	chipalloc
	move.l	d0,mmu_buf
	beq	.fail
	bsr	scroll_alloc
	bsr	rpt_init
	movem.l	(sp)+,d0-d7/a0-a6
	rts
.fail:	st	alloc_fail
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; d0 = bytes -> d0 = chip RAM (cleared) or 0
chipalloc:
	movem.l	d1/a0-a1/a6,-(sp)
	move.l	#MEMF_CHIP|MEMF_CLEAR,d1
	move.l	execbase,a6
	jsr	LVO_AllocMem(a6)
	movem.l	(sp)+,d1/a0-a1/a6
	rts

; a2 = MemHeader (or 0) -> d0 = REG_BYTES allocated from its first chunk that is big enough
alloc_in:
	movem.l	d1/a0-a2/a6,-(sp)
	moveq	#0,d0
	move.l	a2,d1
	beq.s	.x
	move.l	16(a2),a0		; mh_First
.c:	move.l	a0,d1
	beq.s	.x
	cmp.l	#REG_BYTES+64,4(a0)
	bhs.s	.ok
	move.l	(a0),a0
	bra.s	.c
.ok:	move.l	a0,a1
	move.l	#REG_BYTES,d0
	move.l	execbase,a6
	jsr	LVO_AllocAbs(a6)
.x:	movem.l	(sp)+,d1/a0-a2/a6
	rts

gfxname:	dc.b	'graphics.library',0
		even

; ---------------------------------------------------------------- takeover / giveback
; Called with bsr; switches to the program's own stack (the return address moves with it).
takeover:
	move.l	(sp)+,ret_addr
	move.l	execbase,a6
	jsr	LVO_Forbid(a6)
	move.l	gfxbase,d0
	beq.s	.ng
	move.l	d0,a6
	jsr	LVO_OwnBlitter(a6)
	jsr	LVO_WaitBlit(a6)
	move.l	34(a6),old_view
	sub.l	a1,a1
	jsr	LVO_LoadView(a6)
	jsr	LVO_WaitTOF(a6)
	jsr	LVO_WaitTOF(a6)
.ng:	lea	$dff000,a5
	move.w	DMACONR(a5),old_dmacon
	move.w	INTENAR(a5),old_intena
	move.w	ADKCONR(a5),old_adkcon
	move.l	execbase,a6
	jsr	LVO_Disable(a6)
	jsr	LVO_SuperState(a6)
	move.l	d0,old_ssp
	move.l	sp,old_sp
	move.l	stack_top,sp
	move.w	#$2700,sr
	lea	$dff000,a6
	move.w	#$7fff,INTENA(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	bsr	blt_wait
	move.w	#$07ff,DMACON(a6)	; all DMA off, master included
	; level-3 vector at the vector base
	sub.l	a0,a0
	btst	#0,attn+3
	beq.s	.v0
	machine	68010
	movec	vbr,a0
	machine	68000
.v0:	move.l	a0,vec_base
	move.l	$6c(a0),old_l3
	lea	hw_l3,a1
	move.l	a1,$6c(a0)
	; CPU. All DMA is off, so the screen shows COLOR00: purple until the display list starts
	; means a hang in CPU detection or cache setup.
	move.w	#$0606,COLOR00(a6)
	move.l	attn,d0
	bsr	cpu_detect
	moveq	#CPUF_DCACHE|CPUF_SUPER|CPUF_FASTEXEC,d0
	move.l	d0,cpu_opts
	clr.l	fast_lo
	clr.l	fast_len
	move.l	fast_blk,d1
	beq.s	.nf
	move.l	d1,fast_lo
	move.l	#REG_BYTES,fast_len
.nf:	move.l	fast_lo,a0
	move.l	fast_len,d1
	bsr	cpu_setup
	bsr	cpu_flush
	; sprites off, copper may write the blitter registers
	lea	SPR0POS(a6),a0
	moveq	#16-1,d0
.sp:	clr.l	(a0)+
	dbf	d0,.sp
	move.w	#$0002,COPCON(a6)
	bsr	sys_chips		; AGA flag first: the display lists depend on it
	bsr	build_lists
	move.l	idle_blk,COP2LC(a6)
	move.l	disp_list,COP1LC(a6)
	move.w	d0,COPJMP1(a6)
	move.w	#$83c0,DMACON(a6)	; DMAEN | BPLEN | COPEN | BLTEN
	clr.l	vbl_cnt
	move.w	#$0020,INTREQ(a6)
	move.w	#$c020,INTENA(a6)	; INTEN | VERTB: the time base
	move.w	#$2000,sr
	bsr	scr_clear
	lea	msg_run(pc),a0
	moveq	#0,d1
	moveq	#0,d2
	bsr	scr_puts
	move.l	ret_addr,a0
	jmp	(a0)

giveback:
	move.l	(sp)+,ret_addr
	move.w	#$2700,sr
	lea	$dff000,a6
	move.w	#$7fff,INTENA(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	bsr	blt_wait
	move.w	#$07ff,DMACON(a6)
	move.w	#0,COPCON(a6)
	bsr	cpu_restore
	move.l	vec_base,a0
	move.l	old_l3,$6c(a0)
	move.w	#$0000,FMODE(a6)	; AGA registers back to their OCS-compatible values
	move.w	#$0c00,BPLCON3(a6)
	move.w	#$0011,BPLCON4(a6)
	move.l	gfxbase,d0
	beq.s	.ng
	move.l	d0,a0
	move.l	38(a0),COP1LC(a6)	; the system's copper list (gb_copinit)
	move.w	d0,COPJMP1(a6)
.ng:	move.w	#$7fff,ADKCON(a6)
	move.w	old_adkcon,d0
	or.w	#$8000,d0
	move.w	d0,ADKCON(a6)
	move.w	old_dmacon,d0
	or.w	#$8000,d0
	move.w	d0,DMACON(a6)
	move.w	old_intena,d0
	and.w	#$3fff,d0		; INTEN comes back with Enable()
	or.w	#$8000,d0
	move.w	d0,INTENA(a6)
	move.l	old_sp,sp
	move.l	execbase,a6
	move.l	old_ssp,d0
	jsr	LVO_UserState(a6)
	jsr	LVO_Enable(a6)
	move.l	gfxbase,d0
	beq.s	.ng2
	move.l	d0,a6
	move.l	old_view,a1
	jsr	LVO_LoadView(a6)
	jsr	LVO_WaitTOF(a6)
	jsr	LVO_WaitTOF(a6)
	jsr	LVO_DisownBlitter(a6)
.ng2:	move.l	execbase,a6
	jsr	LVO_Permit(a6)
	move.l	ret_addr,a0
	jmp	(a0)

msg_run:	dc.b	'MUG HW TEST: running, 1-3 minutes',0
		even

; ---------------------------------------------------------------- display lists
; disp_list: the measurement display (AGA: 8 planes FMODE 3 lores, 48-byte fetch as in the
; M2 design; OCS/ECS: 4 planes lores), all planes showing the text screen; ends with COPJMP2.
; text_list: hires 1-plane text screen for the result pages. plist: disp_list plus a pause
; slot (pause.s). idle_blk: WAIT $FFFF,$FFFE.
build_lists:
	movem.l	d0-d3/a0-a1,-(sp)
	move.l	cop_mem,a0
	move.l	a0,idle_blk
	move.l	#$fffffffe,(a0)+
	move.l	#$fffffffe,(a0)+
	; measurement display
	move.l	a0,disp_list
	bsr	.disp
	move.l	#$008a0000,(a0)+	; COPJMP2
	move.l	#$fffffffe,(a0)+
	; pause list
	move.l	a0,plist
	bsr	.disp
	move.l	a0,plist_pause
	move.l	#$01fe0000,(a0)+	; slot: two no-op moves until a trial patches them
	move.l	#$01fe0000,(a0)+
	move.l	#$008a0000,(a0)+
	move.l	#$fffffffe,(a0)+
	; text list
	move.l	a0,text_list
	move.l	#$01009200,(a0)+	; hires, 1 plane
	move.l	#$01020000,(a0)+
	move.l	#$01040024,(a0)+
	move.l	#$01060c00,(a0)+
	move.l	#$010c0011,(a0)+
	move.l	#$01fc0000,(a0)+
	move.l	#$008e2c81,(a0)+
	move.l	#$00902cc1,(a0)+
	move.l	#$0092003c,(a0)+
	move.l	#$009400d4,(a0)+
	move.l	#$01080000,(a0)+
	move.l	#$010a0000,(a0)+
	move.l	scr_base,d0
	move.w	#$00e0,(a0)+
	swap	d0
	move.w	d0,(a0)+
	move.w	#$00e2,(a0)+
	swap	d0
	move.w	d0,(a0)+
	move.l	#$01800013,(a0)+	; dark blue background
	move.l	#$01820fff,(a0)+	; white text
	move.l	#$fffffffe,(a0)+
	move.l	a0,cop_free
	movem.l	(sp)+,d0-d3/a0-a1
	rts
.disp:	tst.b	is_aga
	beq.s	.ocs
	move.l	#$01000211,(a0)+	; 8 planes, ECSENA
	move.l	#$01020000,(a0)+
	move.l	#$01040024,(a0)+
	move.l	#$01060c00,(a0)+
	move.l	#$010c0011,(a0)+
	move.l	#$01fc0003,(a0)+	; FMODE 3
	move.l	#$008e2c81,(a0)+
	move.l	#$00902cc1,(a0)+
	move.l	#$00920038,(a0)+
	move.l	#$009400d0,(a0)+
	move.l	#$01080000+SCR_W-48,(a0)+	; 48 of the 80 bytes of each text line
	move.l	#$010a0000+SCR_W-48,(a0)+
	moveq	#8-1,d2
	bra.s	.ptr
.ocs:	move.l	#$01004200,(a0)+	; 4 planes lores
	move.l	#$01020000,(a0)+
	move.l	#$01040024,(a0)+
	move.l	#$01060c00,(a0)+
	move.l	#$010c0011,(a0)+
	move.l	#$01fc0000,(a0)+
	move.l	#$008e2c81,(a0)+
	move.l	#$00902cc1,(a0)+
	move.l	#$00920038,(a0)+
	move.l	#$009400d0,(a0)+
	move.l	#$01080000+SCR_W-40,(a0)+
	move.l	#$010a0000+SCR_W-40,(a0)+
	moveq	#4-1,d2
.ptr:	move.l	scr_base,d0
	move.w	#$00e0,d1
.p:	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	dbf	d2,.p
	move.l	#$01800000,(a0)+	; colour 0 black
	move.l	#$019e0fff,(a0)+	; colour 15 white (OCS: text pixels)
	tst.b	is_aga
	beq.s	.c
	move.l	#$0106ec00,(a0)+	; AGA: bank 7, colour 31 of it = colour 255 white
	move.l	#$01be0fff,(a0)+
	move.l	#$01060c00,(a0)+
.c:	rts

; ---------------------------------------------------------------- system information
; chipset class (needed before the display lists)
sys_chips:
	movem.l	d0-d2,-(sp)
	move.w	VPOSR(a6),d0
	lsr.w	#8,d0
	and.w	#$7f,d0
	move.w	d0,agnus_id
	move.w	DENISEID(a6),d0
	moveq	#16-1,d2
	st	denise_ok
.d:	move.w	DENISEID(a6),d1
	cmp.w	d0,d1
	beq.s	.de
	sf	denise_ok
.de:	dbf	d2,.d
	move.w	d0,denise_id
	sf	is_aga
	tst.b	denise_ok
	beq.s	.x
	cmp.b	#$f8,d0
	bne.s	.x
	st	is_aga
.x:	movem.l	(sp)+,d0-d2
	rts

; lines per frame, PAL/NTSC, and the CIA-B TOD count over 50 frames (diagnostic)
sys_hw:
	movem.l	d0-d4,-(sp)
	moveq	#0,d2			; highest line over two frames
	moveq	#0,d3			; frame wraps seen
	moveq	#0,d4			; last line
.l:	move.l	VPOSR(a6),d0
	lsr.l	#8,d0
	and.l	#$1ff,d0
	cmp.l	d2,d0
	bls.s	.l1
	move.l	d0,d2
.l1:	cmp.l	d4,d0
	bhs.s	.l2
	addq.w	#1,d3
.l2:	move.l	d0,d4
	cmp.w	#3,d3
	blo.s	.l
	addq.l	#1,d2
	move.l	d2,lines_frame
	move.l	d2,d0
	mulu	#227,d0
	move.l	d0,frame_cck
	cmp.l	#300,d2
	bhs.s	.pal
	st	is_ntsc
.pal:	move.l	vbl_cnt,d4
.v1:	cmp.l	vbl_cnt,d4
	beq.s	.v1
	bsr	tod_now
	move.l	d0,d3
	move.l	vbl_cnt,d4
	add.l	#50,d4
.v2:	cmp.l	vbl_cnt,d4
	bhi.s	.v2
	bsr	tod_now
	sub.l	d3,d0
	and.l	#$ffffff,d0
	move.l	d0,tod_50
	clr.l	vbl_cnt			; time base epoch
	movem.l	(sp)+,d0-d4
	rts

report_header:
	movem.l	d0-d7/a0-a3,-(sp)
	bsr	rpt_si
	dc.b	'MUG SMASHERS AMIGA PORT - HARDWARE TEST v',0
	even
	moveq	#VERSION,d0
	moveq	#0,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' build ',0
	even
	move.l	hw_build,d0
	moveq	#0,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	'   (docs/hwtest.md)',10,0
	even
	; SYS cpu ...
	bsr	rpt_si
	dc.b	'SYS cpu 680',0
	even
	moveq	#0,d0
	move.w	cpu_type,d0
	moveq	#2,d1
	bsr	rpt_dec0
	bsr	rpt_si
	dc.b	' fpu ',0
	even
	moveq	#0,d0
	move.b	cpu_fpu,d0
	moveq	#0,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' mmu ',0
	even
	move.l	rpt_ptr,mmu_chr		; mmu_phase may decide it later
	bsr	mmu_char
	bsr	rpt_c
	bsr	rpt_si
	dc.b	' attn ',0
	even
	move.l	attn,d0
	moveq	#4,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' exec ',0
	even
	moveq	#0,d0
	move.w	exec_ver,d0
	moveq	#0,d1
	bsr	rpt_dec
	moveq	#'.',d0
	bsr	rpt_c
	moveq	#0,d0
	move.w	exec_rev,d0
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' kick ',0
	even
	moveq	#0,d0
	move.w	kick_ver,d0
	bsr	rpt_dec
	moveq	#'.',d0
	bsr	rpt_c
	moveq	#0,d0
	move.w	kick_rev,d0
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' rom ',0
	even
	move.l	rom_base,d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_sp
	move.l	rom_size,d0
	moveq	#10,d1
	lsr.l	d1,d0
	moveq	#0,d1
	bsr	rpt_dec
	moveq	#'K',d0
	bsr	rpt_c
	bsr	rpt_nl
	; SYS agnus ...
	bsr	rpt_si
	dc.b	'SYS agnus ',0
	even
	moveq	#0,d0
	move.w	agnus_id,d0
	moveq	#2,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' denise ',0
	even
	moveq	#0,d0
	move.w	denise_id,d0
	moveq	#4,d1
	tst.b	denise_ok
	bne.s	.dok
	bsr	rpt_si
	dc.b	'none',0
	even
	bra.s	.dn
.dok:	bsr	rpt_hex
.dn:	bsr	rpt_si
	dc.b	' chiprev ',0
	even
	tst.b	gfx_hascr
	bne.s	.cr
	bsr	rpt_si
	dc.b	'-',0
	even
	bra.s	.cr2
.cr:	moveq	#0,d0
	move.b	gfx_chiprev,d0
	moveq	#2,d1
	bsr	rpt_hex
.cr2:	bsr	rpt_si
	dc.b	' chips ',0
	even
	lea	s_ocs(pc),a0
	tst.b	is_aga
	beq.s	.c1
	lea	s_aga(pc),a0
	bra.s	.c2
.c1:	move.w	agnus_id,d0
	and.w	#$20,d0
	beq.s	.c2
	lea	s_ecs(pc),a0
.c2:	bsr	rpt_s
	bsr	rpt_si
	dc.b	' video ',0
	even
	lea	s_pal(pc),a0
	tst.b	is_ntsc
	beq.s	.v
	lea	s_ntsc(pc),a0
.v:	bsr	rpt_s
	bsr	rpt_si
	dc.b	' lines ',0
	even
	move.l	lines_frame,d0
	moveq	#0,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' tod50 ',0
	even
	move.l	tod_50,d0
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' vbfreq ',0
	even
	moveq	#0,d0
	move.b	vbfreq,d0
	bsr	rpt_dec
	bsr	rpt_nl
	; MEM lines
	lea	memtab,a3
	move.w	nmem,d7
	subq.w	#1,d7
	bmi	.nomem
.mem:	bsr	rpt_si
	dc.b	'MEM ',0
	even
	lea	reg_names(pc),a0
	move.w	2(a3),d0
	lsl.w	#3,d0
	add.w	d0,a0
	bsr	rpt_s
	bsr	rpt_sp
	move.l	4(a3),d0
	moveq	#8,d1
	bsr	rpt_hex
	moveq	#'-',d0
	bsr	rpt_c
	move.l	8(a3),d0
	moveq	#8,d1
	bsr	rpt_hex
	move.l	8(a3),d0
	sub.l	4(a3),d0
	add.l	#512,d0
	moveq	#10,d1
	lsr.l	d1,d0
	moveq	#7,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	'K free',0
	even
	move.l	12(a3),d0
	moveq	#10,d1
	lsr.l	d1,d0
	moveq	#6,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	'K attr ',0
	even
	moveq	#0,d0
	move.w	(a3),d0
	moveq	#4,d1
	bsr	rpt_hex
	bsr	rpt_nl
	lea	16(a3),a3
	dbf	d7,.mem
.nomem:	; test blocks
	bsr	rpt_si
	dc.b	'MEM test blocks: chip ',0
	even
	move.l	chip_blk,d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' slow ',0
	even
	move.l	slow_blk,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' fast ',0
	even
	move.l	fast_blk,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' code+data ',0
	even
	move.l	#REG_BYTES,d0
	moveq	#0,d1
	bsr	rpt_dec
	bsr	rpt_nl
	; CPU registers at entry and as set
	bsr	rpt_si
	dc.b	'CPC entry cacr ',0
	even
	move.l	cpu_ent_cacr,d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' vbr ',0
	even
	move.l	cpu_ent_vbr,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' tc ',0
	even
	move.l	cpu_ent_tc,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' pcr ',0
	even
	move.l	cpu_ent_pcr,d0
	bsr	rpt_hex
	bsr	rpt_nl
	bsr	rpt_si
	dc.b	'CPC entry itt0 ',0
	even
	move.l	cpu_ent_itt0,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' itt1 ',0
	even
	move.l	cpu_ent_itt1,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' dtt0 ',0
	even
	move.l	cpu_ent_dtt0,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' dtt1 ',0
	even
	move.l	cpu_ent_dtt1,d0
	bsr	rpt_hex
	bsr	rpt_nl
	bsr	rpt_si
	dc.b	'CPC test  cacr ',0
	even
	move.l	cpu_set_cacr,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' itt1 ',0
	even
	move.l	cpu_set_itt1,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' dtt1 ',0
	even
	move.l	cpu_set_dtt1,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' pcr ',0
	even
	move.l	cpu_set_pcr,d0
	bsr	rpt_hex
	bsr	rpt_nl
	; display used for the measurements
	tst.b	is_aga
	beq.s	.docs
	bsr	rpt_si
	dc.b	'DSP aga8: 8 planes lores FMODE 3, 48 bytes/plane/line, DDF $38-$D0, 256 lines',10,0
	even
	bra.s	.dx
.docs:	bsr	rpt_si
	dc.b	'DSP ocs4: 4 planes lores, 40 bytes/plane/line, DDF $38-$D0, 256 lines',10,0
	even
.dx:	movem.l	(sp)+,d0-d7/a0-a3
	rts

; d0 = value, d1 = digits: decimal with leading zeros
rpt_dec0:
	movem.l	d0-d3/a0,-(sp)
	move.w	d1,d3
	lea	numbuf+12,a0
	clr.b	-(a0)
.d:	moveq	#10,d1
	bsr	udiv32
	add.b	#'0',d1
	move.b	d1,-(a0)
	subq.w	#1,d3
	bgt.s	.d
	tst.l	d0
	bne.s	.d
	bsr	rpt_s
	movem.l	(sp)+,d0-d3/a0
	rts

s_ocs:	dc.b	'OCS',0
s_ecs:	dc.b	'ECS',0
s_aga:	dc.b	'AGA',0
s_pal:	dc.b	'PAL',0
s_ntsc:	dc.b	'NTSC',0
	even

; ---------------------------------------------------------------- the tests
run_tests:
	movem.l	d0-d7/a0-a6,-(sp)
	; regions: chip always, slow and fast when their block was allocated
	clr.w	nreg
	move.l	chip_blk,d0
	moveq	#0,d1
	bsr	add_region
	move.l	slow_blk,d0
	beq.s	.ns
	moveq	#1,d1
	bsr	add_region
.ns:	move.l	fast_blk,d0
	beq.s	.nf
	moveq	#2,d1
	bsr	add_region
.nf:	bsr	measure_blt
	bsr	rpt_si
	dc.b	'CPU reg  wl         N  cck/unit   ABCD    ACD     AD      D  (CPU speed vs alone)',10,0
	even
	moveq	#0,d6
.r:	cmp.w	nreg,d6
	bhs.s	.rd
	bsr	measure_region
	addq.w	#1,d6
	bra.s	.r
.rd:	bsr	rpt_si
	dc.b	'(BLR lines: blitter speed with that CPU workload running, vs blitter alone)',10,0
	even
	bsr	measure_cache
	bsr	pause_test
	bsr	blt_state_test
	cmp.w	#60,cpu_type		; LC060/EC060: the MMU test runs after the first save
	bne.s	.nm
	cmp.b	#CPU_MMU_UNKNOWN,cpu_mmu
	bne.s	.nm
	st	mmu_pend
.nm:	bsr	mmu_line
	bsr	rpt_end
	movem.l	(sp)+,d0-d7/a0-a6
	rts

rpt_end:
	movem.l	d0-d1,-(sp)
	bsr	rpt_si
	dc.b	'END pause_fail ',0
	even
	move.l	pau_fail_total,d0
	moveq	#0,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' pause_pass ',0
	even
	move.l	pau_pass_total,d0
	bsr	rpt_dec
	bsr	rpt_nl
	movem.l	(sp)+,d0-d1
	rts

; ---------------------------------------------------------------- MMU (cpu_mmutest)
; d0 = the SYS line's mmu character: '0' none, '1' present, '?' not determined
mmu_char:
	moveq	#'?',d0
	cmp.b	#CPU_MMU_UNKNOWN,cpu_mmu
	beq.s	.x
	moveq	#'0',d0
	add.b	cpu_mmu,d0
.x:	rts

; "CPC mmutest result <word> [la .. pa .. want ..]": how the MMU answer was found. Records
; where the line starts, so that mmu_phase can rewrite it.
mmu_line:
	movem.l	d0-d1/a0,-(sp)
	move.l	rpt_ptr,mmu_line_at
	move.l	rpt_buf,a0
	move.l	4(a0),mmu_line_len
	bsr	rpt_si
	dc.b	'CPC mmutest result ',0
	even
	lea	mt_pending(pc),a0
	tst.b	mmu_pend
	bne.s	.w
	moveq	#0,d0
	move.b	cpu_mmu_st,d0
	bne.s	.run
	move.b	cpu_mmu,d0		; not run: none / known / unsafe
	lsl.w	#4,d0
	lea	mt_notrun(pc),a0
	add.w	d0,a0
	bra.s	.w
.run:	lsl.w	#4,d0
	lea	mt_names-16(pc),a0
	add.w	d0,a0
.w:	bsr	rpt_s
	moveq	#0,d0
	move.b	cpu_mmu_st,d0
	beq.s	.nl
	cmp.b	#CPU_MT_TRAP,d0
	bhi.s	.nl
	bsr	rpt_si
	dc.b	' la ',0
	even
	move.l	#CPU_MT_LA,d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' pa ',0
	even
	move.l	cpu_mmu_pa,d0
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' want ',0
	even
	move.l	cpu_mmu_want,d0
	bsr	rpt_hex
.nl:	bsr	rpt_nl
	movem.l	(sp)+,d0-d1/a0
	rts

; 16 bytes per entry
mt_notrun:	dc.b	'none',0,0,0,0,0,0,0,0,0,0,0,0		; cpu_mmu 0: 68000-68020
		dc.b	'known',0,0,0,0,0,0,0,0,0,0,0		; 1: MC68040, MC68060 ($0430)
		dc.b	'unsafe',0,0,0,0,0,0,0,0,0,0		; 2: 68030, 68LC040/EC040
mt_names:	dc.b	'translated',0,0,0,0,0,0		; CPU_MT_XLATE
		dc.b	'untranslated',0,0,0,0			; CPU_MT_NOXLATE
		dc.b	'other',0,0,0,0,0,0,0,0,0,0,0		; CPU_MT_OTHER
		dc.b	'trapped',0,0,0,0,0,0,0,0,0		; CPU_MT_TRAP
		dc.b	'mmu-on',0,0,0,0,0,0,0,0,0,0		; CPU_MT_BUSY
		dc.b	'address',0,0,0,0,0,0,0,0,0		; CPU_MT_ADDR
mt_pending:	dc.b	'pending',0
		even

; After the first save, with the OS running: on a 68060 with PCR ID $0431, borrow the
; machine again for cpu_mmutest, then rewrite the CPC mmutest and END lines, fix the SYS
; line's mmu character and save again. Should the test hang, RESULTS.TXT already holds all
; other results and says "CPC mmutest result pending". The screen meanwhile says so.
mmu_phase:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.b	mmu_pend
	beq	.x
	move.l	execbase,a6
	jsr	LVO_Forbid(a6)
	jsr	LVO_Disable(a6)
	jsr	LVO_SuperState(a6)
	move.l	d0,old_ssp
	move.l	sp,old_sp
	move.l	stack_top,sp
	move.w	#$2700,sr
	lea	$dff000,a6
	move.w	DMACONR(a6),d7
	bsr	scr_clear
	lea	msg_mmu(pc),a0
	moveq	#0,d1
	moveq	#0,d2
.ml:	bsr	scr_puts		; one row per line of msg_mmu
	addq.w	#2,d2
	tst.b	-1(a0)			; LF: another line follows; 0: the end
	bne.s	.ml
	move.l	text_list,COP1LC(a6)
	move.w	d0,COPJMP1(a6)
	move.w	#$8380,DMACON(a6)	; DMAEN | BPLEN | COPEN
	bsr	wait_frame
	bsr	wait_frame		; the message is on the screen before the test starts
	move.l	mmu_buf,a0
	bsr	cpu_mmutest
	move.l	gfxbase,d0		; the system's display again
	beq.s	.ng
	move.l	d0,a0
	move.l	38(a0),COP1LC(a6)
	move.w	d0,COPJMP1(a6)
.ng:	not.w	d7			; turn off what was off before
	and.w	#$0380,d7
	move.w	d7,DMACON(a6)
	move.l	old_sp,sp
	move.l	execbase,a6
	move.l	old_ssp,d0
	jsr	LVO_UserState(a6)
	jsr	LVO_Enable(a6)
	jsr	LVO_Permit(a6)
	; the report: SYS mmu character, CPC mmutest and END lines
	sf	mmu_pend
	move.l	mmu_chr,a0
	bsr	mmu_char
	move.b	d0,(a0)
	move.l	mmu_line_at,rpt_ptr
	move.l	rpt_buf,a0
	move.l	mmu_line_len,4(a0)
	bsr	mmu_line
	bsr	rpt_end
	bsr	save_results
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; wait for the start of the next frame (beam at line 0)
wait_frame:
	move.l	d0,-(sp)
.a:	move.l	VPOSR(a6),d0
	and.l	#$1ff00,d0
	beq.s	.a
.b:	move.l	VPOSR(a6),d0
	and.l	#$1ff00,d0
	bne.s	.b
	move.l	(sp)+,d0
	rts

msg_mmu:	dc.b	'MUG HW TEST: 68060 MMU test. All other results are already saved.',10
		dc.b	'If this screen stays for more than 30 seconds, the MMU test hung:',10
		dc.b	'note "MMU test hung", then switch off. RESULTS.TXT then holds all',10
		dc.b	'other results, and its line "CPC mmutest result" says "pending".',0
		even

; d0 = block, d1.w = kind
add_region:
	movem.l	d0-d3/a0,-(sp)
	moveq	#0,d3
	move.w	d1,d3
	move.w	nreg,d2
	lsl.w	#2,d2
	lea	reg_kind,a0
	move.l	d3,0(a0,d2.w)
	lea	reg_code,a0
	move.l	d0,0(a0,d2.w)
	lea	reg_data,a0
	add.l	#CODE_SIZE+16384,d0
	move.l	d0,0(a0,d2.w)
	addq.w	#1,nreg
	movem.l	(sp)+,d0-d3/a0
	rts

; ---------------------------------------------------------------- results file
; RESULTS.TXT: header block hw_res_hdr, data blocks hw_res_hdr+1 .. +hw_res_n (OFS).
save_results:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	hw_res_n,d6
	beq	.x
	cmp.l	#FILE_BLOCKS-1,d6
	bls.s	.n
	moveq	#FILE_BLOCKS-1,d6
.n:	move.l	rpt_buf,a2
	move.l	4(a2),d5		; length
	move.l	d6,d0
	mulu	#488,d0
	cmp.l	d0,d5
	bls.s	.l
	move.l	d0,d5
.l:	lea	RPT_HDR(a2),a2		; text
	move.l	file_buf,a3
	; header block from the template
	lea	hw_tmpl,a0
	move.l	a3,a1
	move.w	#512/4-1,d0
.ht:	move.l	(a0)+,(a1)+
	dbf	d0,.ht
	move.l	d5,324(a3)		; byte size
	clr.l	20(a3)
	move.l	a3,a0
	bsr	ofs_sum
	neg.l	d0
	move.l	d0,20(a3)
	; data blocks
	move.l	hw_res_hdr,d4
	moveq	#0,d3			; block index
	move.l	d5,d2			; bytes left
.db:	lea	512(a3),a3
	move.l	a3,a1
	move.w	#512/4-1,d0
.dc:	clr.l	(a1)+
	dbf	d0,.dc
	move.l	#8,(a3)			; T_DATA
	move.l	d4,4(a3)		; header key
	move.l	d3,d0
	addq.l	#1,d0
	move.l	d0,8(a3)		; sequence number
	move.l	d2,d0
	cmp.l	#488,d0
	bls.s	.ds
	move.l	#488,d0
.ds:	move.l	d0,12(a3)		; data size
	sub.l	d0,d2
	move.l	d3,d1
	addq.l	#1,d1
	cmp.l	d6,d1
	bhs.s	.last
	move.l	d4,d1
	add.l	d3,d1
	addq.l	#2,d1
	move.l	d1,16(a3)		; next data block
.last:	lea	24(a3),a1
	subq.w	#1,d0
	bmi.s	.nd
.cp:	move.b	(a2)+,(a1)+
	dbf	d0,.cp
.nd:	move.l	a3,a0
	bsr	ofs_sum
	neg.l	d0
	move.l	d0,20(a3)
	addq.l	#1,d3
	cmp.l	d6,d3
	blo	.db
	; write header + data blocks in one request
	move.l	execbase,a6
	move.l	ioreq,a1
	move.w	#CMD_WRITE,28(a1)
	move.l	file_buf,40(a1)
	move.l	d6,d0
	addq.l	#1,d0
	moveq	#9,d1
	lsl.l	d1,d0
	move.l	d0,36(a1)
	move.l	d4,d0
	lsl.l	d1,d0
	move.l	d0,44(a1)
	jsr	LVO_DoIO(a6)
	move.l	ioreq,a1
	moveq	#0,d0
	move.b	31(a1),d0
	move.l	d0,save_err
	bne.s	.mo
	move.w	#CMD_UPDATE,28(a1)
	jsr	LVO_DoIO(a6)
	move.l	ioreq,a1
	moveq	#0,d0
	move.b	31(a1),d0
	move.l	d0,save_err
.mo:	move.l	ioreq,a1
	move.w	#TD_MOTOR,28(a1)
	clr.l	36(a1)
	jsr	LVO_DoIO(a6)
	st	save_tried
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; a0 = block -> d0 = sum of its 128 longs
ofs_sum:
	movem.l	d1/a0,-(sp)
	moveq	#0,d0
	moveq	#128-1,d1
.s:	add.l	(a0)+,d0
	dbf	d1,.s
	movem.l	(sp)+,d1/a0
	rts

; ---------------------------------------------------------------- result pages
PAGE_LINES	= 30

ui:
	move.l	execbase,a6
	jsr	LVO_Forbid(a6)
	move.l	gfxbase,d0
	beq.s	.ng
	move.l	d0,a6
	sub.l	a1,a1
	jsr	LVO_LoadView(a6)
	jsr	LVO_WaitTOF(a6)
	jsr	LVO_WaitTOF(a6)
.ng:	move.l	execbase,a6
	jsr	LVO_Disable(a6)
	lea	$dff000,a6
	move.w	#$7fff,INTENA(a6)
	move.w	#$07ff,DMACON(a6)
	move.w	#$ff00,POTGO(a6)
	move.l	text_list,COP1LC(a6)
	move.w	d0,COPJMP1(a6)
	move.w	#$8380,DMACON(a6)	; DMAEN | BPLEN | COPEN
	; number of pages
	move.l	rpt_buf,a0
	lea	RPT_HDR(a0),a0
	moveq	#0,d1			; lines
.cl:	move.b	(a0)+,d0
	beq.s	.cle
	cmp.b	#10,d0
	bne.s	.cl
	addq.l	#1,d1
	bra.s	.cl
.cle:	move.l	d1,d0
	add.l	#PAGE_LINES-1,d0
	divu	#PAGE_LINES,d0
	move.w	d0,npages
	moveq	#0,d7			; page
.pg:	cmp.w	npages,d7
	blo.s	.rp
	tst.b	is_aga
	beq.s	.wrap
	bsr	scroll_test		; returns after the next-page input
	moveq	#0,d7
	bra.s	.pg
.wrap:	moveq	#0,d7
.rp:	bsr	draw_page
.in:	bsr	read_input		; d0: 1 next, 2 reboot
	tst.w	d0
	beq.s	.in
	cmp.w	#2,d0
	beq	reboot
	addq.w	#1,d7
	bra.s	.pg

; d7 = page
draw_page:
	movem.l	d0-d7/a0-a1,-(sp)
	move.l	text_list,COP1LC(a6)
	bsr	scr_clear
	move.l	rpt_buf,a0
	lea	RPT_HDR(a0),a0
	move.w	d7,d0
	mulu	#PAGE_LINES,d0		; lines to skip
	bra.s	.sk2
.sk:	move.b	(a0)+,d1
	beq.s	.sk3
	cmp.b	#10,d1
	bne.s	.sk
.sk2:	subq.l	#1,d0
	bcc.s	.sk
	bra.s	.dr
.sk3:	subq.l	#1,a0
.dr:	moveq	#0,d2
.row:	tst.b	(a0)
	beq.s	.foot
	moveq	#0,d1
	bsr	scr_puts
	addq.w	#1,d2
	cmp.w	#PAGE_LINES,d2
	blo.s	.row
.foot:	; footer: page n/m, inputs, save state
	lea	footbuf,a1
	move.l	a1,a0
	move.b	#'P',(a1)+
	move.b	#'a',(a1)+
	move.b	#'g',(a1)+
	move.b	#'e',(a1)+
	move.b	#' ',(a1)+
	move.w	d7,d0
	addq.w	#1,d0
	add.b	#'0',d0
	move.b	d0,(a1)+
	move.b	#'/',(a1)+
	move.w	npages,d0
	add.b	#'0',d0
	move.b	d0,(a1)+
	clr.b	(a1)
	moveq	#0,d1
	moveq	#31,d2
	bsr	scr_puts
	lea	foot_keys(pc),a0
	moveq	#10,d1
	bsr	scr_puts
	lea	foot_saved(pc),a0
	tst.b	save_tried
	beq.s	.nsv
	tst.l	save_err
	beq.s	.sv
	lea	foot_nosave(pc),a0
	moveq	#56,d1
	bsr	scr_puts
	lea	footbuf,a1
	move.l	save_err,d0
	divu	#10,d0
	add.b	#'0',d0
	move.b	d0,(a1)+
	swap	d0
	add.b	#'0',d0
	move.b	d0,(a1)+
	clr.b	(a1)
	lea	footbuf,a0
	moveq	#77,d1
	bsr	scr_puts
	bra.s	.fx
.nsv:	lea	foot_nosave2(pc),a0
.sv:	moveq	#56,d1
	bsr	scr_puts
.fx:	movem.l	(sp)+,d0-d7/a0-a1
	rts

foot_keys:	dc.b	'LMB/fire: next page  RMB: reboot',0
foot_saved:	dc.b	'saved to RESULTS.TXT',0
foot_nosave:	dc.b	'NOT saved, error',0
foot_nosave2:	dc.b	'not saved',0
		even

; d0 = 0 none, 1 next page (LMB or joystick fire), 2 reboot (RMB). Waits for the release.
read_input:
	moveq	#0,d0
	btst	#6,$bfe001		; port 1 left button
	beq.s	.next
	btst	#7,$bfe001		; port 2 fire
	beq.s	.next
	btst	#2,POTINP(a6)		; port 1 right button (POTINP bit 10)
	beq.s	.boot
	rts
.next:	moveq	#1,d0
	bra.s	.rel
.boot:	moveq	#2,d0
.rel:	move.l	d0,-(sp)
.w:	bsr	.frame
	btst	#6,$bfe001
	beq.s	.w
	btst	#7,$bfe001
	beq.s	.w
	btst	#2,POTINP(a6)
	beq.s	.w
	bsr	.frame
	move.l	(sp)+,d0
	rts
.frame:	move.l	d1,-(sp)		; wait about one frame (debounce)
.f1:	move.l	VPOSR(a6),d1
	lsr.l	#8,d1
	and.w	#$1ff,d1
	cmp.w	#200,d1
	bne.s	.f1
.f2:	move.l	VPOSR(a6),d1
	lsr.l	#8,d1
	and.w	#$1ff,d1
	cmp.w	#200,d1
	beq.s	.f2
	move.l	(sp)+,d1
	rts

; ---------------------------------------------------------------- reboot
reboot:
	move.l	execbase,a6
	cmp.w	#36,20(a6)
	blo.s	.old
	jsr	LVO_ColdReboot(a6)
.old:	lea	.sup(pc),a5		; Kickstart 1.x: the documented RESET sequence
	jsr	LVO_Supervisor(a6)
	cnop	0,4
.sup:	lea	2.w,a0
	reset
	jmp	(a0)

; ---------------------------------------------------------------- modules
	include	"cpu.s"
	machine	68000
	include	"text.s"
	include	"measure.s"
	include	"pause.s"
	include	"scroll.s"

; ---------------------------------------------------------------- data
	cnop	0,4
execbase:	dc.l	0
gfxbase:	dc.l	0
ioreq:		dc.l	0
bootflags:	dc.l	0
ret_addr:	dc.l	0
attn:		dc.l	0
maxlocmem:	dc.l	0
rom_base:	dc.l	0
rom_size:	dc.l	0
old_view:	dc.l	0
old_ssp:	dc.l	0
old_sp:		dc.l	0
vec_base:	dc.l	0
old_l3:		dc.l	0
stack_top:	dc.l	0
scr_base:	dc.l	0
cop_mem:	dc.l	0
cop_free:	dc.l	0
disp_list:	dc.l	0
text_list:	dc.l	0
plist:		dc.l	0
plist_pause:	dc.l	0
idle_blk:	dc.l	0
chain_base:	dc.l	0
chain_t1:	dc.l	0
run_t0:		dc.l	0
vbl_cnt:	dc.l	0
rpt_buf:	dc.l	0
rpt_ptr:	dc.l	0
file_buf:	dc.l	0
save_err:	dc.l	0
bufA:		dc.l	0
bufB:		dc.l	0
bufD:		dc.l	0
bufDinit:	dc.l	0
bufDref:	dc.l	0
bufDtest:	dc.l	0
chip_blk:	dc.l	0
slow_blk:	dc.l	0
fast_blk:	dc.l	0
slow_mh:	dc.l	0
fast_mh:	dc.l	0
cpu_opts:	dc.l	0
fast_lo:	dc.l	0
fast_len:	dc.l	0
mmu_buf:	dc.l	0		; CPU_MT_BUF bytes of chip RAM for cpu_mmutest
mmu_chr:	dc.l	0		; the SYS line's mmu character in the report
mmu_line_at:	dc.l	0		; the CPC mmutest line: report position and length
mmu_line_len:	dc.l	0
lines_frame:	dc.l	0
frame_cck:	dc.l	71051
tod_50:		dc.l	0
rng_state:	dc.l	0
wl_ptr:		dc.l	0
wl_t0:		dc.l	0
wl_n:		dc.l	0
wl_tcpu:	dc.l	0
wl_ok:		dc.l	0
wl_chunk:	dc.l	0
t_bstop:	ds.l	NBM
t_bspin:	ds.l	NBM
reg_kind:	ds.l	3
reg_code:	ds.l	3
reg_data:	ds.l	3
p_masks:	dc.l	0
p_dur:		dc.l	0
p_len:		dc.l	0
p_pass:		dc.l	0
p_fail:		dc.l	0
p_hit:		dc.l	0
p_leak:		dc.l	0
pau_fail_total:	dc.l	0
pau_pass_total:	dc.l	0
k_tab:		ds.w	NBM
chain_k:	dc.w	0
nreg:		dc.w	0
nmem:		dc.w	0
npages:		dc.w	0
exec_ver:	dc.w	0
exec_rev:	dc.w	0
kick_ver:	dc.w	0
kick_rev:	dc.w	0
gfx_ver:	dc.w	0
gfx_dflags:	dc.w	0
agnus_id:	dc.w	0
denise_id:	dc.w	0
old_dmacon:	dc.w	0
old_intena:	dc.w	0
old_adkcon:	dc.w	0
alloc_fail:	dc.w	0
p_w:		dc.w	0
p_h:		dc.w	0
p_adat:		dc.w	0
p_bdat:		dc.w	0
p_ash:		dc.w	0
p_bsh:		dc.w	0
p_offa:		dc.w	0
p_offd:		dc.w	0
p_con0:		dc.w	0
p_con1:		dc.w	0
p_desc:		dc.w	0
p_zref:		dc.w	0
chain_done:	dc.b	0
is_aga:		dc.b	0
is_ntsc:	dc.b	0
denise_ok:	dc.b	0
gfx_chiprev:	dc.b	0
gfx_hascr:	dc.b	0
vbfreq:		dc.b	0
save_tried:	dc.b	0
p_leaked:	dc.b	0
mmu_pend:	dc.b	0		; the MMU test is still to run (mmu_phase)
		even
memtab:		ds.b	8*16		; attr.w, kind.w, lower.l, upper.l, free.l
results:	ds.b	3*NWL*RES_SIZE
numbuf:		ds.b	16
footbuf:	ds.b	32
font8:		ds.b	96*8
hw_end:
