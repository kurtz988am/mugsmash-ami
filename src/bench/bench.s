; Mug Smashers Amiga - M2 benchmark disk (docs/bench.md): runs the M2 game in timing mode
; (scripted inputs, interrupt-point replay, no halts) through up to four runs in one boot,
; aggregates the measurements on the target, and after each run writes them to RESULTnn.TXT
; on the disk (src/bench/ffs.s, src/bench/mfm.s) and shows them on screen.
;
; Built by tools/build/bench.py: tools/build/m2.py with --include src/bench/bench.s and
; --define BENCH=1 (the hooks in src/hal/hal.s), R_OVERLAP=1 (the scheduler mode is switched
; at run time through RV_MODE), a one-run dummy scenario and an empty interrupt-point table
; (the real tables of both scenarios lie in the program image's $FF fill, written there with
; m2.py --image-data, like the run records below them).
;
; Run sequence (one boot): hal_boot as usual -> bench_go (this run's tables and mode, the
; sampler on level 3) -> the game -> bench_vertb sees the window end -> bn_endrun: machine
; quiet, the run's figures completed, text screen, results file written -> bn_restart: a fresh
; status block, arcade pages and HAL variables, then hal_restart in hal.s (r_init, the boot
; calibration, bench_go, the game's reset entry). The OS is dead throughout; the program
; image is only checked (a checksum), never reloaded.
;
; Measurement points match tools/build/m2run.py (rate, budget): a frame sample is the state
; just before the VERTB handler (the harness reads after each emulator frame, which is the
; same point); a window frame is a sample with from <= vbl <= to; renders count by their tag,
; ticks by the vbl at their end. The sampler's own time inside a running tick is added to the
; tick's interrupt time, so the tick busy times stay the HAL's.

BN_VERSION	= 1
	ifnd	FASTPROF			; record 3 (item 69, bn_ikal): chip profile only, and not with BN_NOIK (bench.py build
	ifnd	BN_NOIK				; --define BN_NOIK=1: a chip disk whose resident part has no room for it: M3_DEBUGPAL = 0)
BN_IK	= 1
	endc
	endc
	ifnd	BN_BUILD
BN_BUILD	= 0
	endc
	ifnd	BN_S0SCEN			; scenario tables (bench.py: in the image's fill)
BN_S0SCEN	= scen_table
BN_S0IRQ	= irq_table
BN_S0IRQN	= 0
BN_S1SCEN	= scen_table
BN_S1IRQ	= irq_table
BN_S1IRQN	= 0
	endc
	ifnd	BN_RECADDR
BN_RECADDR	= $07bda0			; run records (image fill $07BD9C-$07FFFF)
	endc
BN_IMGEND	= $07bd9c			; image checksum range: $000000 up to here

; save results (ffs_save, mfm_*)
FE_WPROT	= 1
FE_NODISK	= 2
FE_READ		= 3
FE_NOTDOS	= 4
FE_NOTVAL	= 5
FE_FULL		= 6
FE_WRITE	= 7
FE_DIR		= 8
FE_NONUM	= 9
FE_TRK0		= 10
FE_TIMEOUT	= 11
FE_BMAP		= 12
FE_TOOBIG	= 13
FE_SKIP		= 14
FE_MAX		= 14

; scratch between runs (renderer regions: r_init initialises them again at the restart)
	ifd	FAST_CACHE
BN_FCACHE	= FAST_CACHE			; m2.py --fast-cache (hal.s fast_cwin): first line, SYS mmu, M fcache
	else
BN_FCACHE	= 0
	endc
BS_SCREEN	= MAP_CLEAN			; 640 x 256 x 1
BS_COPPER	= MAP_CLEAN+$5000
BS_RAW		= MAP_CLEAN+$5200		; 2 + 14,080 bytes (mfm.s: a sync word, then the words read)
BS_WBUF		= MAP_CLEAN+$8a00		; 13,632 bytes
BS_TRACK	= MAP_CLEAN+$c000		; 11 x 512
BS_VTRACK	= MAP_CLEAN+$d600
BS_ROOT		= MAP_CLEAN+$ec00
BS_BMAP		= MAP_CLEAN+$ee00
BS_HDR		= MAP_CLEAN+$f000
BS_LAST		= MAP_CLEAN+$f200
BS_RPTA		= MAP_BMA			; text part of the file (rpt buffer: 16-byte header)
BS_RPTB		= MAP_BMA+$3000			; data part
BS_FILE		= MAP_BMA+$6000			; the file: text + data (up to 24 KB)
BS_RPTS		= MAP_BMA+$c000			; screen lines
	ifd	BN_DATA2			; bench.py build --define BN_DATA2=1: the data part in two buffers (rpt_c cuts
BS_RPTC		= MAP_BMA+$10000		; one at 12,271 characters): runs 3 on; the file stays below BS_RPTS
	endc
	ifgt	BS_LAST+512-MAP_CLEAN_END
	fail	"bench: scratch beyond CLEAN"
	endc

; run record (BN_RECADDR + run * BR_SIZE)
BR_STATUS	= 0				; w BRS_*
BR_SCEN		= 2				; w scenario 0/1
BR_MODE		= 4				; w RMODE_SEQ / RMODE_OVERLAP
BR_FLAGS	= 6				; w BRF_*
BR_L		= 8				; 80 longs (names: bn_keys)
BR_FROM		= BR_L+0*4
BR_TO		= BR_L+1*4
BR_FRAMES	= BR_L+2*4			; window frames
BR_COMMITS	= BR_L+3*4			; display changes in the window
BR_NCPU		= BR_L+4*4
BR_CPUSUM	= BR_L+5*4			; CCK: VERTB handler + ticks, per frame
BR_BLTFSUM	= BR_L+6*4			; CCK: blitter phase per frame (status +$EC)
BR_NREND	= BR_L+7*4			; renders with the tag in the window
BR_FESUM	= BR_L+8*4
BR_FEMAX	= BR_L+9*4
BR_BLTSUM	= BR_L+10*4
BR_BLTMAX	= BR_L+11*4
BR_BLKSUM	= BR_L+12*4
BR_BLKMAX	= BR_L+13*4
BR_NLAT		= BR_L+14*4
BR_LATSUM	= BR_L+15*4
BR_TACC		= BR_L+16*4
BR_TMISS	= BR_L+17*4
BR_NTICK	= BR_L+18*4			; ticks ending in the window
BR_TSUM		= BR_L+19*4
BR_TMAX		= BR_L+20*4
BR_NTPERT	= BR_L+21*4			; of them perturbed (a breakpoint inside)
BR_TSUMP	= BR_L+22*4
BR_TFIRST	= BR_L+23*4			; first and last tick index
BR_TLAST	= BR_L+24*4
BR_RUNFR	= BR_L+25*4			; frames since the run started
BR_W		= BR_L+26*4			; 20 window counters (end - start, bn_ctab)
BN_NW		= 20
BR_E		= BR_L+46*4			; 26 values at the end (bn_etab)
BN_NE		= 26
BR_CR		= BR_L+72*4			; crash: vector, PC, SR, address, vbl, format
BR_WF0		= BR_L+78*4			; ST_FRAMES at the window start
BR_REASON	= BR_L+79*4			; why the run ended (BNR_*)
BR_W2		= BR_L+80*4			; item 69: 10 more window counters (bn_ctab2), the renderer's phase sums
BN_NW2		= 10
BR_DC		= BR_L+90*4			; item 69: the display calibration (bn_dcal), 15 longs
BN_NL		= 105
	ifd	BN_IK			; item 69, record 3 (bn_ikal): chip profile only, the fast disk has no room for it
BR_IK		= BR_L+BN_NL*4			; behind the named longs, not printed per run: repetitions, void bits,
IK_N		= 23				; then minimum and sum of each of the IK_N kinds (bn_ikline: once per file)
IK_K		= 4				; repetitions (one frame per kind and repetition)
BR_IKS		= BR_IK+(2+2*IK_N)*4		; 3 longs: the kinds' two chip-RAM data longs, bn_dc1's void byte
BR_H		= BR_IKS+3*4			; histograms (words, saturating)
IK_CHK	macro				; a kind loop and its length: as built, at most 120 bytes, at a multiple of 256
	ifne	(\1_end-\1)-(\2)
	fail	"bench: a kind loop has not its expected length"
	endc
	ifgt	(\2)-120
	fail	"bench: a kind loop is over 120 bytes"
	endc
	ifne	(\1-bn_dc_mem)&255
	fail	"bench: a kind loop is not at a multiple of 256"
	endc
	endm
	else
BR_H		= BR_L+BN_NL*4			; histograms (words, saturating)
	endc
BR_H_PER	= BR_H				; 128: frames between display changes
BR_H_LAT	= BR_H_PER+128*2		; 64: snapshot to screen, frames
BR_H_FE		= BR_H_LAT+64*2			; 256: front end per render, 4,096 CCK
BR_H_BLT	= BR_H_FE+256*2			; 256: blitter phase per render, 4,096 CCK
BR_H_BLK	= BR_H_BLT+256*2		; 256: chain blocks per render, 2 blocks
BR_H_TICK	= BR_H_BLK+256*2		; 128: logic busy per tick, 2,048 CCK
BR_H_CPU	= BR_H_TICK+128*2		; 128: CPU per frame, 1 %
BR_SIZE		= BR_H_CPU+128*2		; 2,760; chip profile 2,964
BRS_NONE	= 0
BRS_RUN		= 1
BRS_DONE	= 2
BRS_CRASH	= 3
BRS_STALL	= 4
BRS_TIME	= 5
BRF_IMG		= 1				; the program image changed before this run
BRF_RLAP	= 2				; renders lost (ring lapped)
BRF_TLAP	= 4				; tick records lost (ring lapped)
BRF_SYNC	= 8				; the interrupt-point replay lost sync
BNR_END		= 1
BNR_CRASH	= 2
BNR_STALL	= 3
BNR_TIME	= 4
BN_STALL	= 6000				; frames without a vblank body: stop the run
BN_TAIL		= 30				; after the window: vblank bodies more (the window's
BN_TAILF	= 150				; renders complete), at most this many frames
	ifgt	BN_RECADDR+4*BR_SIZE-$080000
	fail	"bench: run records beyond the program image"
	endc

BN_HINC	macro					; saturating word increment at (\1)
	cmp.w	#$ffff,(\1)
	beq	.h\@
	addq.w	#1,(\1)
.h\@:
	endm

; ============================================================================ configuration
; Patched by tools/build/bench.py for test variants (found through the payload listing).
	cnop	0,4
bench_cfg:
	dc.l	'MBCF'
	dc.w	1				; layout version
bn_nruns:	dc.w	4			; runs to do (1-4)
bn_cflags:	dc.w	0			; bit 0: do not write to the disk, bit 1: no
						; sampling (tests: only the run's end is detected)
	dc.w	0
bn_runs:					; w scenario, w mode, l from vbl, l to vbl
	dc.w	0,RMODE_SEQ
	dc.l	760,4360
	dc.w	0,RMODE_OVERLAP
	dc.l	760,4360
	dc.w	1,RMODE_SEQ
	dc.l	4400,12900
	dc.w	1,RMODE_OVERLAP
	dc.l	4400,12900

bn_scen:					; scenario tables, interrupt-point table, entries
	dc.l	BN_S0SCEN,BN_S0IRQ,BN_S0IRQN
	dc.l	BN_S1SCEN,BN_S1IRQ,BN_S1IRQN

; ============================================================================ state
; For the harness (tools/build/bench.py reads it through the listing): 'MBST', phase.
	cnop	0,4
bn_state:	dc.l	'MBST'
bn_phase:	dc.b	0			; 0 boot, 1 run, 2 between runs, 3 finished, 4 fatal
bn_started:	dc.b	0			; set at the first bench_go
bn_done:	dc.w	0			; runs completed
bn_saveres:	dc.l	-1			; last save: FE_* (0 = saved), -1 = none yet
bn_savenn:	dc.w	0			; RESULTnn.TXT of the last good save
bn_saves:	dc.w	0			; good saves
bn_tracks_w:	dc.l	0			; track writes (mfm.s)
bn_wretry:	dc.l	0			; track writes that failed their read-back
bn_flen:	dc.l	0			; length of the last file text
bench_irqt:	dc.l	irq_table		; hal.s (game mode): the run's tables
bench_irqn:	dc.l	0
bn_run:		dc.l	0			; index of the running run
bn_rec:		dc.l	BN_RECADDR		; its record
bn_reason:	dc.l	0
bn_rc:		dc.l	0			; tick records consumed
bn_rptr:	dc.l	STATUS+ST_RING		; the ring slot of record bn_rc
bn_lg:		dc.l	0			; render records consumed
bn_t0:		dc.l	0
bn_fno:		dc.l	0			; window frame number
bn_lcf:		dc.l	-1			; window frame of the last display change
bn_pcom:	dc.l	0			; previous sample: commits, handlers measured, handler sum
bn_pnm:		dc.l	0
bn_phal:	dc.l	0
bn_lastv:	dc.l	0
bn_stall:	dc.l	0
bn_wdog:	dc.l	0
bn_tail0:	dc.l	0
bn_inwin:	dc.b	0
bn_wdone:	dc.b	0			; window closed (counters taken)
bn_fsrc:	dc.b	0			; font: 0 none, 1 graphics.library, 2 ROM scan
; machine (bench_preboot, bench_go)
	cnop	0,4
bn_attn:	dc.l	0
bn_maxloc:	dc.l	0
bn_execver:	dc.l	0			; version << 16 | revision
bn_kick:	dc.l	0			; ROM version << 16 | revision
bn_imgsum:	dc.l	0
bn_agnus:	dc.w	0
bn_denise:	dc.w	0
bn_lstart:	dc.l	0			; report: start of the current line
bn_cstart:	ds.l	BN_NW			; window counters at the window start
	ifd	FASTPROF
bn_oklo:	dc.l	0
bn_okhi:	dc.l	0
bn_chipst:	dc.l	0			; fast profile: chip address of bn_state (bench_preboot, bn_mirror)
	endc
bn_fmem:	ds.b	64			; status block +$FC0 (fast RAM ranges), first boot
bn_meml:	ds.b	8+8*12			; the bootblock's copy of exec's memory list
font8:		ds.b	96*8			; text.s: glyphs 32-127
	even
bn_hcacr:	dc.l	0			; bench_cpuregs: CACR (FAST_MMU: after fast_mmu), ITT1, DTT1, PCR after cpu_setup;
bn_hitt1:	dc.l	0			; URP, SRP (040/060, probed)
bn_hdtt1:	dc.l	0
bn_hpcr:	dc.l	0
bn_urp:		dc.l	0
bn_srp:		dc.l	0
bn_mmuok:	dc.b	0			; bit 0: URP read, bit 1: SRP read
bn_fcache:	dc.b	BN_FCACHE
numbuf:		ds.b	12
	cnop	0,4
scr_base:	dc.l	BS_SCREEN		; text.s variables
rpt_buf:	dc.l	BS_RPTA
rpt_ptr:	dc.l	BS_RPTA+16

; absolute addresses of the window counters (BR_W) and of the end values (BR_E)
bn_ctab:
	dc.l	STATUS+ST_OVERRUN,STATUS+ST_AOVR,STATUS+ST_ROVR
	dc.l	MAP_R_STATS+RT_DEADLINE,MAP_R_STATS+RT_LATESEEN,MAP_R_STATS+RT_OVERRUN
	dc.l	MAP_R_STATS+RT_LONGTICK,MAP_R_STATS+RT_SEGMENTS,MAP_R_STATS+RT_BQERR
	dc.l	MAP_R_STATS+RT_DECMISS,MAP_R_STATS+RT_MODEMISS,STATUS+ST_UNEXP
	dc.l	STATUS+ST_RSTART,STATUS+ST_RDONE,STATUS+ST_TICKS,STATUS+ST_FRAMES
	dc.l	MAP_R_STATS+RT_SNAPVB,MAP_R_STATS+RT_SNAPTE,STATUS+ST_IRQ_BP,STATUS+ST_IRQ_MISS
bn_etab:
	dc.l	STATUS+ST_IRQ_FAIL,STATUS+ST_IRQ_N,STATUS+ST_CLKBACK,STATUS+ST_CLKBACKMAX
	dc.l	STATUS+ST_BOOTFR,STATUS+ST_FRAMES,STATUS+ST_VBL,STATUS+ST_TICKS
	dc.l	STATUS+ST_CAL_N,STATUS+ST_CAL_MIN,STATUS+ST_CAL_MAX,STATUS+ST_CAL_SUM
	dc.l	STATUS+ST_HAL_MAX,STATUS+ST_BODY_MAX,STATUS+ST_OWN_MAX
	dc.l	MAP_R_STATS+RT_FEMAX,MAP_R_STATS+RT_BLTMAX,STATUS+ST_RMODE,STATUS+ST_DEBT
	dc.l	STATUS+ST_UNEXP,STATUS+ST_OVERRUN,STATUS+ST_AOVR,STATUS+ST_ROVR
	dc.l	MAP_R_STATS+RT_DECMISS,STATUS+ST_IRQ_BP,STATUS+ST_IRQ_MISS
; item 69: more window counters (BR_W2): the tile-miss and composed-miss counters and the running sums of
; the renderer's phase clock (spr.s SPR_T: field + 4, CCK of the render's CPU clock; SPR_TIMING = 1, the
; default of every build). Sampled at the same two instants as bn_ctab: no code is added to a render.
bn_ctab2:
	dc.l	SPR_DATA+SV_C_TMISS,SPR_DATA+SV_T_DEC+4,SPR_DATA+SV_T_SNAP+4,SPR_DATA+SV_T_GROUP+4
	dc.l	SPR_DATA+SV_T_PLAN+4,SPR_DATA+SV_T_CACHE+4,SPR_DATA+SV_T_MCOMP+4,SPR_DATA+SV_T_EM23+4
	dc.l	SPR_DATA+SV_T_EM5+4,SPR_DATA+SV_C_OMISS
bn_cstart2:	ds.l	BN_NW2			; their values at the window start

; ============================================================================ CPU registers
; From hal_boot, directly after the HAL's cpu_setup (BENCH builds): the cache and MMU registers it left,
; for the results file (bn_mmul). 68020/68030: CACR. 68040/68060: also ITT1, DTT1, the 68060's PCR, and URP
; and SRP (probed with cpu.s's handler: an EC part may trap; the program never writes them, so they are
; what the ROM left). The values before cpu_setup are cpu.s's cpu_ent_* (cpu_detect; the bootblock and
; fast_boot change none of them but CACR). Preserves all registers.
bench_cpuregs:
	movem.l	d0-d1/a1-a2,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	move.w	cpu_type,d0
	cmp.w	#20,d0
	blo	.x
	movec	cacr,d1
	move.l	d1,bn_hcacr
	cmp.w	#40,d0
	blo	.x
	machine	68040
	movec	itt1,d1
	move.l	d1,bn_hitt1
	movec	dtt1,d1
	move.l	d1,bn_hdtt1
	movec	vbr,a2
	move.l	4*4(a2),-(sp)		; illegal instruction and line F: cpu.s's probe handler
	move.l	11*4(a2),-(sp)
	lea	cpu_probe_trap,a1
	move.l	a1,4*4(a2)
	move.l	a1,11*4(a2)
	bsr	cpu_arm
	movec	urp,d1
	tst.b	cpu_trapped
	bne.s	.nu
	move.l	d1,bn_urp
	bset	#0,bn_mmuok
.nu:	bsr	cpu_arm
	movec	srp,d1
	tst.b	cpu_trapped
	bne.s	.ns
	move.l	d1,bn_srp
	bset	#1,bn_mmuok
.ns:	move.l	(sp)+,11*4(a2)
	move.l	(sp)+,4*4(a2)
	cmp.w	#60,d0
	bne.s	.x
	machine	68060
	movec	pcr,d1
	move.l	d1,bn_hpcr
.x:	machine	68020
	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d1/a1-a2
	rts

	ifd	FAST_MMU
; FAST_MMU: the registers after hal.s fast_mmu, for the results file (line SYS fmmu; line SYS mmu's ITT1 and
; DTT1 updated). Read only with the MMU on (ST_FIMG not 0: a 68040/68060 with a paged MMU), else left 0.
bench_mmuregs:
	movem.l	d0-d1,-(sp)
	cmp.w	#20,cpu_type
	blo.s	.nc
	movec	cacr,d1			; item 40: CACR as it runs (fast_mmu's cpu_mmuon rewrites it), line SYS mmu hal
	move.l	d1,bn_hcacr
.nc:	move.l	STATUS+ST_FIMG,d0
	move.l	d0,bn_fimg
	beq.s	.x
	machine	68040
	movec	tc,d1
	move.l	d1,bn_htc
	movec	urp,d1
	move.l	d1,bn_hurp
	movec	srp,d1
	move.l	d1,bn_hsrp
	movec	itt1,d1
	move.l	d1,bn_hitt1
	movec	dtt1,d1
	move.l	d1,bn_hdtt1
	machine	68020
.x:	movem.l	(sp)+,d0-d1
	rts
bn_fimg:	dc.l	0
bn_htc:		dc.l	0
bn_hurp:	dc.l	0
bn_hsrp:	dc.l	0
	endc
; ============================================================================ preboot
; First instruction of hal_boot: the OS is dead but its memory is intact. Copies the default
; font (GfxBase->DefaultFont, else a ROM scan for topaz 8), exec's memory list and versions.
; Runs on the bootblock's stack (below the payload). Preserves all registers.
bench_preboot:
	ifd	BN_DIAG
	move.l	d0,-(sp)		; the diagnostic records: the last BN_DIAG bytes of the
	clr.l	bn_dgbase		; bootblock's FAST_ALLOC_MMU allocation (bench.py --diag)
	cmp.l	#FAST_ALLOC_MMU,BOOT_FSIZE
	bne.s	.dgn
	move.l	BOOT_FBASE,d0
	beq.s	.dgn
	add.l	#FAST_ALLOC_MMU-BN_DIAG,d0
	move.l	d0,bn_dgbase
.dgn:	move.l	(sp)+,d0
	endc
	ifd	BN_DUMP
	move.l	d0,-(sp)		; the dump slots (bench.py --dump): BN_DOFF into the
	clr.l	bn_dbase		; bootblock's FAST_ALLOC_MMU allocation
	cmp.l	#FAST_ALLOC_MMU,BOOT_FSIZE
	bne.s	.dpn
	move.l	BOOT_FBASE,d0
	beq.s	.dpn
	add.l	#BN_DOFF,d0
	move.l	d0,bn_dbase
.dpn:	move.l	(sp)+,d0
	endc
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	d0,bn_attn
	move.l	d1,bn_maxloc
	ifd	FASTPROF
	lea	bn_state(pc),a0		; this runs in chip RAM, before fast_boot copies it
	move.l	a0,bn_chipst
	lea	hal_entry-8-$800(pc),a0	; bn_okptr's bounds: LOADADDR-$800 and payload_end+$400 in chip RAM
	move.l	a0,bn_oklo
	move.l	#payload_end,a0
	lea	$400(a0),a0
	move.l	a0,bn_okhi
	endc
	swap	d2
	clr.w	d2
	move.l	d2,bn_execver
	lea	BOOT_MEML,a0		; exec's memory list (the image unpacks over it)
	lea	bn_meml,a1
	moveq	#(8+8*12)/4-1,d0
.ml:	move.l	(a0)+,(a1)+
	dbf	d0,.ml
	; Kickstart ROM header: version and revision
	moveq	#0,d0
	cmp.l	#$11144ef9,$f80000
	bne	.k2
	move.l	$f8000c,d0
	bra	.k3
.k2:	cmp.w	#$1111,$fc0000
	bne	.k3
	move.l	$fc000c,d0
.k3:	move.l	d0,bn_kick
	; exec: revision; graphics.library's default font
	move.l	$4.w,a6
	move.l	a6,d0
	bsr	bn_okptr
	bne	.rom
	move.l	a6,d0
	not.l	d0
	cmp.l	38(a6),d0		; ChkBase
	bne	.rom
	move.w	22(a6),bn_execver+2	; LIB_REVISION
	move.l	378(a6),a5		; LibList.lh_Head
	moveq	#64-1,d7
.lib:	move.l	a5,d0
	bsr	bn_okptr
	bne	.rom
	tst.l	(a5)			; tail node
	beq	.rom
	move.l	10(a5),d0		; ln_Name
	bsr	bn_okptr
	bne	.nxl
	move.l	d0,a0
	lea	bn_gfxname(pc),a1
.cmp:	move.b	(a0)+,d0
	cmp.b	(a1)+,d0
	bne	.nxl
	tst.b	d0
	bne	.cmp
	move.l	154(a5),d0		; GfxBase->DefaultFont
	bsr	bn_okfont
	bne	.rom
	move.l	d0,a0
	bsr	font_init
	move.b	#1,bn_fsrc
	bra	.x
.nxl:	move.l	(a5),a5
	dbf	d7,.lib
.rom:	bsr	bn_romfont
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts
bn_gfxname:	dc.b	'graphics.library',0
bn_topaz:	dc.b	'topaz.font',0
	even

; d0 = address: Z set if it may hold intact OS data (even; chip RAM below MaxLocMem outside
; the vectors and the payload's destination, the ROM, or 32-bit RAM)
bn_okptr:
	movem.l	d0-d1,-(sp)
	btst	#0,d0
	bne	.no
	cmp.l	#$01000000,d0
	bhs	.ok
	cmp.l	#$f80000,d0
	bhs	.ok
	cmp.l	#$400,d0
	blo	.no
	cmp.l	bn_maxloc,d0
	bhs	.no
	ifd	FASTPROF
	cmp.l	bn_oklo,d0		; (fast: m2.py relocates no such field)
	else
	cmp.l	#LOADADDR-$800,d0	; the payload and the bootblock's stack below it
	endc
	blo	.ok
	ifd	FASTPROF
	cmp.l	bn_okhi,d0
	else
	cmp.l	#payload_end+$400,d0
	endc
	blo	.no
.ok:	moveq	#0,d1
	bra	.x
.no:	moveq	#1,d1
.x:	movem.l	(sp)+,d0-d1
	rts

; d0 = TextFont: Z set if it is a plausible 8-line font with intact pointers
bn_okfont:
	movem.l	d0/a0,-(sp)
	bsr	bn_okptr
	bne	.x
	move.l	d0,a0
	cmp.w	#8,20(a0)		; tf_YSize
	bne	.x
	cmp.b	#32,32(a0)		; tf_LoChar
	bhi	.n
	cmp.b	#126,33(a0)		; tf_HiChar
	blo	.n
	move.l	34(a0),d0		; tf_CharData
	bclr	#0,d0
	bsr	bn_okptr
	bne	.x
	move.l	40(a0),d0		; tf_CharLoc
	bsr	bn_okptr
	bra	.x
.n:	moveq	#1,d0			; Z clear
.x:	movem.l	(sp)+,d0/a0
	rts

; fallback: find topaz 8 in the Kickstart ROM ($F80000-$FFFFFF): its name, then a TextFont
; whose ln_Name points at it
bn_romfont:
	lea	$f80000,a0
	lea	$fffff0,a2
.s:	cmp.l	a2,a0
	bhs	.none
	move.b	(a0)+,d0
	cmp.b	#'t',d0
	bne	.s
	lea	-1(a0),a3		; candidate name
	move.l	a3,a1
	lea	bn_topaz(pc),a4
.c:	move.b	(a4)+,d0
	beq	.name
	cmp.b	(a1)+,d0
	beq	.c
	bra	.s
.name:	tst.b	(a1)			; the terminating zero
	bne	.s
	lea	$f80000+10,a1		; a long equal to the name's address, at ln_Name (+10)
.p:	cmp.l	a2,a1
	bhs	.s
	cmp.l	(a1),a3
	beq	.cand
	addq.l	#2,a1
	bra	.p
.cand:	lea	-10(a1),a5
	move.l	a5,d0
	bsr	bn_okfont
	bne	.pn
	cmp.w	#8,24(a5)		; tf_XSize
	bne	.pn
	move.l	a5,a0
	bsr	font_init
	move.b	#2,bn_fsrc
	rts
.pn:	addq.l	#2,a1
	bra	.p
.none:	sub.l	a0,a0
	bra	font_init		; blank glyphs

; ============================================================================ bench_go
; hal.s, after the boot calibration, before the game mode: SR = $2700, a4 = STATUS,
; a6 = CUSTOM. Selects this run's scenario and mode and arms the sampler.
bench_go:
	ifd	BN_DIAG
	clr.l	bn_dgn			; this run's diagnostic records
	clr.w	bn_dgk
	ifd	BN_FORCE
	clr.l	bn_fj			; forced schedule: from its first render
	move.l	bn_ftab+8,bn_ftag
	clr.l	bn_flt
	clr.l	bn_flmax
	clr.w	bn_flate
	endc
	endc
	movem.l	d0-d7/a0-a6,-(sp)
	tst.b	bn_started
	bne	.again
	st	bn_started
	move.l	#BN_RECADDR,a0		; clear the run records
	move.w	#4*BR_SIZE/4-1,d0
.cr:	clr.l	(a0)+
	dbf	d0,.cr
	lea	STATUS+ST_FMEM,a0	; fast RAM ranges, for the restarts
	lea	bn_fmem,a1
	moveq	#64/4-1,d0
.fm:	move.l	(a0)+,(a1)+
	dbf	d0,.fm
	bsr	bn_imgsum0
	move.l	d0,bn_imgsum
	move.w	VPOSR(a6),d0		; Agnus/Alice id
	lsr.w	#8,d0
	and.w	#$7f,d0
	move.w	d0,bn_agnus
	move.w	$07c(a6),d0		; DENISEID (Lisa: $F8)
	and.w	#$ff,d0
	move.w	d0,bn_denise
	clr.l	bn_run
	moveq	#0,d7			; (image checked from the second run on)
	bra	.run
.again:	bsr	bn_imgsum0
	cmp.l	bn_imgsum,d0
	sne	d7
.run:	move.l	bn_run,d0
	mulu	#BR_SIZE,d0
	add.l	#BN_RECADDR,d0
	move.l	d0,a5
	move.l	a5,bn_rec
	move.l	bn_run,d0		; this run's configuration (12 bytes each)
	mulu	#12,d0
	lea	bn_runs,a0
	add.l	d0,a0
	move.w	(a0)+,d1		; scenario
	and.w	#1,d1
	move.w	d1,BR_SCEN(a5)
	move.w	(a0)+,d2		; mode
	move.w	d2,BR_MODE(a5)
	move.l	(a0)+,BR_FROM(a5)
	move.l	(a0)+,BR_TO(a5)
	move.w	#BRS_RUN,BR_STATUS(a5)
	tst.b	d7
	beq	.ni
	or.w	#BRF_IMG,BR_FLAGS(a5)
.ni:	; scenario tables
	mulu	#12,d1
	lea	bn_scen,a0
	add.l	d1,a0
	move.l	(a0)+,hal_scen_ptr
	move.l	(a0)+,bench_irqt
	move.l	(a0)+,bench_irqn
	bsr	hal_inputs		; the inputs (DIP switches) for vbl 0
	; scheduler mode (r_init set RMODE_OVERLAP; the direct-mode flag stays)
	lea	MAP_R_VARS,a0
	move.w	RV_MODE(a0),d0
	and.w	#RMODE_DIRECT,d0
	or.w	d2,d0
	move.w	d0,RV_MODE(a0)
	and.l	#$ffff,d0
	move.l	d0,ST_RMODE(a4)
	; sampler
	move.l	ST_RCOUNT(a4),bn_rc
	move.l	hal_ring_ptr,bn_rptr
	move.l	MAP_R_STATS+RT_LOGCOUNT,bn_lg
	sf	bn_inwin
	sf	bn_wdone
	clr.l	bn_lastv
	clr.l	bn_stall
	move.l	BR_TO(a5),d0
	lsl.l	#2,d0
	add.l	#20000,d0
	move.l	d0,bn_wdog
	move.l	#bench_vertb,hal_vectors+27*4
	move.b	#1,bn_phase
	ifd	FASTPROF
	bsr	bn_mirror
	endc
	movem.l	(sp)+,d0-d7/a0-a6
	rts

	ifd	FASTPROF
; fast profile: the program runs from its copy in fast RAM, which bench.py emu cannot read. bn_state up to
; bn_run (what it polls: phase, runs done, saves, track writes, the running run) is copied to the chip
; copy's place at every phase change; nothing while a run is measured. In place (ST_FBASE 0): nothing.
bn_mirror:
	tst.l	STATUS+ST_FBASE
	beq	.x
	movem.l	d0/a0-a1,-(sp)
	lea	bn_state,a0
	move.l	bn_chipst,a1
	moveq	#bn_run+4-bn_state-1,d0
.l:	move.b	(a0)+,(a1)+
	dbf	d0,.l
	movem.l	(sp)+,d0/a0-a1
.x:	rts
	endc
; d0 = sum of the longs of the program image up to BN_IMGEND
bn_imgsum0:
	movem.l	d1/a0,-(sp)
	sub.l	a0,a0
	moveq	#0,d0
	move.l	#BN_IMGEND/4-1,d1
.l:	add.l	(a0)+,d0
	subq.l	#1,d1
	bpl	.l
	movem.l	(sp)+,d1/a0
	rts

; ============================================================================ sampler
; Level 3: before the HAL's VERTB handler.
bench_vertb:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a0
	bsr	hal_now
	move.l	d0,bn_t0
	tst.b	hal_game
	beq	.x
	btst	#1,bn_cflags+1
	bne	.light
	bsr	bn_sample
	tst.l	d0
	bne	bn_stop_irq
	tst.b	hal_idle		; inside a running tick: charge this time to the
	bne	.x			; tick's interrupt time, as the HAL does for its own
	lea	CUSTOM,a0
	bsr	hal_now
	sub.l	bn_t0,d0
	add.l	d0,hal_irq_acc
.x:	movem.l	(sp)+,d0-d7/a0-a6
	jmp	hal_vertb
.light:	move.l	bn_rec,a5		; test builds without sampling: the end only
	move.l	BR_TO(a5),d0
	add.l	#BN_TAIL,d0
	cmp.l	STATUS+ST_VBL,d0
	bhs	.x
	moveq	#BNR_END,d0
	bra	bn_stop_irq

; d0 = 0 (go on) or BNR_* (stop the run)
bn_sample:
	lea	STATUS,a4
	move.l	bn_rec,a5
	; progress: a vblank body within BN_STALL frames, and the time limit
	move.l	ST_VBL(a4),d0
	cmp.l	bn_lastv,d0
	beq	.same
	move.l	d0,bn_lastv
	clr.l	bn_stall
	bra	.prog
.same:	addq.l	#1,bn_stall
	cmp.l	#BN_STALL,bn_stall
	bls	.prog
	moveq	#BNR_STALL,d0
	rts
.prog:	addq.l	#1,BR_RUNFR(a5)
	move.l	BR_RUNFR(a5),d0
	cmp.l	bn_wdog,d0
	bls	.pre
	moveq	#BNR_TIME,d0
	rts
.pre:	move.l	ST_VBL(a4),d0		; before the window: only keep up with the rings
	cmp.l	BR_FROM(a5),d0		; (their records so far all lie before the window)
	bhs	.tk
	move.l	ST_RCOUNT(a4),bn_rc
	move.l	hal_ring_ptr,bn_rptr
	move.l	MAP_R_STATS+RT_LOGCOUNT,bn_lg
	moveq	#0,d0
	rts
.tk:	; tick records since the last sample (bn_rptr: the slot of record bn_rc)
	move.l	ST_RCOUNT(a4),d5
	move.l	bn_rc,d4
	move.l	bn_rptr,a0
	move.l	d5,d0
	sub.l	d4,d0
	cmp.l	#RING_N,d0
	bls	.t0
	move.l	d5,d4			; lapped: the oldest record kept
	sub.l	#RING_N,d4
	move.l	hal_ring_ptr,a0
	or.w	#BRF_TLAP,BR_FLAGS(a5)
.t0:	moveq	#0,d6			; busy of the ticks recorded in this frame
.tl:	cmp.l	d5,d4
	bhs	.td
	move.l	8(a0),d2		; busy
	add.l	d2,d6
	move.l	4(a0),d0		; vbl at the tick end
	cmp.l	BR_FROM(a5),d0
	blo	.tn
	cmp.l	BR_TO(a5),d0
	bhi	.tn
	tst.l	BR_NTICK(a5)
	bne	.t1
	move.l	(a0),BR_TFIRST(a5)
.t1:	move.l	(a0),BR_TLAST(a5)
	addq.l	#1,BR_NTICK(a5)
	add.l	d2,BR_TSUM(a5)
	cmp.l	BR_TMAX(a5),d2
	bls	.t2
	move.l	d2,BR_TMAX(a5)
.t2:	btst	#7,12(a0)		; perturbed (breakpoint handling inside)
	beq	.t3
	addq.l	#1,BR_NTPERT(a5)
	add.l	d2,BR_TSUMP(a5)
.t3:	move.l	d2,d0
	lsr.l	#8,d0
	lsr.l	#3,d0			; 2,048 CCK bins
	cmp.l	#127,d0
	bls	.t4
	moveq	#127,d0
.t4:	lea	BR_H_TICK(a5,d0.l*2),a1
	BN_HINC	a1
.tn:	addq.l	#1,d4
	lea	RREC(a0),a0
	cmp.l	#STATUS+ST_RING+RING_N*RREC,a0
	blo	.tl
	lea	STATUS+ST_RING,a0
	bra	.tl
.td:	move.l	d4,bn_rc
	move.l	a0,bn_rptr
	moveq	#0,d7
	bsr	bn_renders
	; the frame
	move.l	ST_VBL(a4),d0
	cmp.l	BR_TO(a5),d0
	bls	.in
	tst.b	bn_wdone		; past the window: close it once, then a short tail
	bne	.tail
	bsr	bn_wclose
	move.l	ST_FRAMES(a4),bn_tail0
.tail:	move.l	BR_TO(a5),d1
	add.l	#BN_TAIL,d1
	cmp.l	d1,d0
	bhi	.stop
	move.l	ST_FRAMES(a4),d1
	sub.l	bn_tail0,d1
	cmp.l	#BN_TAILF,d1
	bhs	.stop
	moveq	#0,d0
	rts
.stop:	moveq	#BNR_END,d0
	rts
.in:	cmp.l	BR_FROM(a5),d0
	blo	.cont
	move.l	MAP_R_EXPORT+EX_COMMITS,d1
	move.l	ST_NMEAS(a4),d2
	move.l	ST_HAL_SUM(a4),d3
	move.l	ST_RBLT(a4),d0
	add.l	d0,BR_BLTFSUM(a5)
	addq.l	#1,BR_FRAMES(a5)
	ifd	BN_DUMP
	bsr	bn_wdog4		; K4 dump disk: the stall watchdog (a window frame)
	endc
	tst.b	bn_inwin
	bne	.nx
	st	bn_inwin		; the window's first frame
	move.l	ST_FRAMES(a4),BR_WF0(a5)
	lea	bn_ctab,a0
	lea	bn_cstart,a1
	moveq	#BN_NW-1,d0
.cs:	move.l	(a0)+,a2
	move.l	(a2),(a1)+
	dbf	d0,.cs
	lea	bn_ctab2,a0		; item 69
	lea	bn_cstart2,a1
	moveq	#BN_NW2-1,d0
.cs2:	move.l	(a0)+,a2
	move.l	(a2),(a1)+
	dbf	d0,.cs2
	moveq	#-1,d0
	move.l	d0,bn_lcf
	clr.l	bn_fno
	bra	.prev
.nx:	addq.l	#1,bn_fno
	cmp.l	bn_pcom,d1
	beq	.nc
	addq.l	#1,BR_COMMITS(a5)	; the display changed
	move.l	bn_lcf,d0
	bmi	.nf
	move.l	bn_fno,d0
	sub.l	bn_lcf,d0		; frames since the last change
	cmp.l	#127,d0
	bls	.p1
	moveq	#127,d0
.p1:	lea	BR_H_PER(a5,d0.l*2),a1
	BN_HINC	a1
.nf:	move.l	bn_fno,bn_lcf
.nc:	move.l	d2,d0
	sub.l	bn_pnm,d0
	cmp.l	#1,d0
	bne	.prev
	move.l	d3,d0			; VERTB handler + ticks recorded in this frame
	sub.l	bn_phal,d0
	add.l	d6,d0
	addq.l	#1,BR_NCPU(a5)
	add.l	d0,BR_CPUSUM(a5)
	mulu.l	#369,d0			; x 100 / 71,051 (369 / 2^18; cpu < 11.6M CCK)
	moveq	#18,d7
	lsr.l	d7,d0
	cmp.l	#127,d0
	bls	.c1
	moveq	#127,d0
.c1:	lea	BR_H_CPU(a5,d0.l*2),a1
	BN_HINC	a1
.prev:	move.l	d1,bn_pcom
	move.l	d2,bn_pnm
	move.l	d3,bn_phal
.cont:	moveq	#0,d0
	rts

; render records: those two renders behind the newest (final, d7 = 1: all completed ones)
bn_renders:
	movem.l	d0-d5/a0-a3,-(sp)
	lea	MAP_R_STATS,a3
	move.l	RT_LOGCOUNT(a3),d5
	move.l	bn_lg,d4
	move.l	d5,d0
	sub.l	d4,d0
	cmp.l	#MAP_RLOG_N-2,d0
	bls	.l
	move.l	d5,d4
	sub.l	#MAP_RLOG_N-2,d4
	or.w	#BRF_RLAP,BR_FLAGS(a5)
.l:	move.l	d4,d0
	tst.b	d7
	bne	.f
	addq.l	#2,d0
.f:	cmp.l	d5,d0
	bhs	.x
	move.l	d4,d0
	and.l	#MAP_RLOG_N-1,d0
	lsl.l	#7,d0			; RL_SIZE 128
	lea	MAP_R_LOG,a0
	add.l	d0,a0
	tst.b	d7
	beq	.one
	tst.l	RL_FDONE(a0)		; final pass: completed renders only
	beq	.nx
.one:	bsr	bn_render1
.nx:	addq.l	#1,d4
	bra	.l
.x:	move.l	d4,bn_lg
	movem.l	(sp)+,d0-d5/a0-a3
	rts

; a0 = render record, a5 = run record
bn_render1:
	move.l	RL_TAG(a0),d0
	cmp.l	BR_FROM(a5),d0
	blo	.x
	cmp.l	BR_TO(a5),d0
	bhi	.x
	addq.l	#1,BR_NREND(a5)
	move.l	RL_FECCK(a0),d0
	add.l	d0,BR_FESUM(a5)
	cmp.l	BR_FEMAX(a5),d0
	bls	.f1
	move.l	d0,BR_FEMAX(a5)
.f1:	lsr.l	#8,d0
	lsr.l	#4,d0
	cmp.l	#255,d0
	bls	.f2
	move.l	#255,d0
.f2:	lea	BR_H_FE(a5,d0.l*2),a1
	BN_HINC	a1
	move.l	RL_BLTCCK(a0),d0
	add.l	d0,BR_BLTSUM(a5)
	cmp.l	BR_BLTMAX(a5),d0
	bls	.b1
	move.l	d0,BR_BLTMAX(a5)
.b1:	lsr.l	#8,d0
	lsr.l	#4,d0
	cmp.l	#255,d0
	bls	.b2
	move.l	#255,d0
.b2:	lea	BR_H_BLT(a5,d0.l*2),a1
	BN_HINC	a1
	moveq	#0,d0
	move.w	RL_BLOCKS(a0),d0
	add.l	d0,BR_BLKSUM(a5)
	cmp.l	BR_BLKMAX(a5),d0
	bls	.k1
	move.l	d0,BR_BLKMAX(a5)
.k1:	lsr.l	#1,d0
	cmp.l	#255,d0
	bls	.k2
	move.l	#255,d0
.k2:	lea	BR_H_BLK(a5,d0.l*2),a1
	BN_HINC	a1
	moveq	#0,d0
	move.w	RL_TACC(a0),d0
	add.l	d0,BR_TACC(a5)
	move.w	RL_TMISS(a0),d0
	add.l	d0,BR_TMISS(a5)
	move.l	RL_FSHOWN(a0),d0
	beq	.x
	move.l	RL_FSNAP(a0),d1
	beq	.x
	sub.l	d1,d0
	addq.l	#1,BR_NLAT(a5)
	add.l	d0,BR_LATSUM(a5)
	cmp.l	#63,d0
	bls	.l1
	moveq	#63,d0
.l1:	lea	BR_H_LAT(a5,d0.l*2),a1
	BN_HINC	a1
.x:	rts

; ============================================================================ end of a run
bn_stop_irq:				; from bench_vertb (d0 = BNR_*), inside the interrupt
	move.w	#$2700,sr
	lea	BOOT_STACK,sp
	bra	bn_endrun

; hal_exc (BENCH): the crash record is in the status block
bench_crash:
	move.w	#$2700,sr
	lea	BOOT_STACK,sp
	cmp.b	#1,bn_phase
	bne	bn_fatal		; not in a game run: the benchmark itself crashed
	moveq	#BNR_CRASH,d0

bn_endrun:
	move.l	d0,bn_reason
	move.b	#2,bn_phase
	ifd	FASTPROF
	bsr	bn_mirror
	endc
	bsr	bn_quiesce
	ifd	BN_DUMP
	clr.b	bn_dpt			; a pair not completed in this run stays one dump
	move.l	#-1000,bn_dlast	; K4: the press dead time starts again with the next run's ST_VBL
	endc
	lea	STATUS,a4
	move.l	bn_rec,a5
	moveq	#1,d7
	bsr	bn_renders		; the renders completed by now
	tst.b	bn_wdone
	bne	.nw
	bsr	bn_wclose		; (a run that ended early)
.nw:	lea	bn_etab,a0		; values at the end
	lea	BR_E(a5),a2
	moveq	#BN_NE-1,d0
.ec:	move.l	(a0)+,a3
	move.l	(a3),(a2)+
	dbf	d0,.ec
	tst.l	ST_IRQ_FAIL(a4)
	beq	.sy
	or.w	#BRF_SYNC,BR_FLAGS(a5)
.sy:	move.l	bn_reason,d0
	move.l	d0,BR_REASON(a5)
	moveq	#BRS_DONE,d1
	cmp.l	#BNR_CRASH,d0
	bne	.s1
	moveq	#BRS_CRASH,d1
	lea	BR_CR(a5),a2
	move.l	ST_CR_VEC(a4),(a2)+
	move.l	ST_CR_PC(a4),(a2)+
	move.l	ST_CR_SR(a4),(a2)+
	move.l	ST_CR_ADDR(a4),(a2)+
	move.l	ST_CR_VBL(a4),(a2)+
	move.l	ST_CR_FMT(a4),(a2)+
.s1:	cmp.l	#BNR_STALL,d0
	bne	.s2
	moveq	#BRS_STALL,d1
.s2:	cmp.l	#BNR_TIME,d0
	bne	.s3
	moveq	#BRS_TIME,d1
.s3:	move.w	d1,BR_STATUS(a5)
	addq.w	#1,bn_done
	addq.l	#1,bn_run
	bsr	bn_scr_on
	bsr	bn_save			; results file and screen
	ifd	BN_DIAG
	bsr	bn_dgsave		; this run's diagnostic records: more RESULTnn.TXT files
	endc
	ifd	BN_DUMP
	bsr	bn_dsave		; the dumps taken so far: more RESULTnn.TXT files
	endc
	ifd	FASTPROF
	bsr	bn_mirror
	endc
	move.w	bn_done,d0
	cmp.w	bn_nruns,d0
	bhs	bn_final
	bra	bn_restart

; the window's counters: now - window start (a4 = STATUS, a5 = run record)
bn_wclose:
	movem.l	d0-d1/a0-a3,-(sp)
	st	bn_wdone
	tst.b	bn_inwin
	beq	.x
	lea	bn_ctab,a0
	lea	bn_cstart,a1
	lea	BR_W(a5),a2
	moveq	#BN_NW-1,d0
.wc:	move.l	(a0)+,a3
	move.l	(a3),d1
	sub.l	(a1)+,d1
	move.l	d1,(a2)+
	dbf	d0,.wc
	lea	bn_ctab2,a0		; item 69
	lea	bn_cstart2,a1
	lea	BR_W2(a5),a2
	moveq	#BN_NW2-1,d0
.wc2:	move.l	(a0)+,a3
	move.l	(a3),d1
	sub.l	(a1)+,d1
	move.l	d1,(a2)+
	dbf	d0,.wc2
.x:	movem.l	(sp)+,d0-d1/a0-a3
	rts

; machine quiet: copper stopped, the blit in progress finished, DMA and interrupts off, the
; replay's breakpoint removed
bn_quiesce:
	lea	CUSTOM,a6
	move.w	#$7fff,INTENA(a6)
	move.w	#$0080,DMACON(a6)	; copper off: no new blit starts
	move.w	#$8240,DMACON(a6)	; DMAEN | BLTEN: a paused blit completes
	tst.w	DMACONR(a6)
	move.l	#31250,d1		; 2 s
.bw:	btst	#6,DMACONR(a6)		; BBUSY
	beq	.bd
	moveq	#1,d0
	bsr	mfm_lines
	subq.l	#1,d1
	bne	.bw
.bd:	bsr	bn_dcal			; item 69: the display calibration, while the game's bitplane DMA is on
	move.w	#$7fff,DMACON(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$4000,$024(a6)		; DSKLEN
	move.b	#$7f,$bfdd00		; CIA-B: no interrupts, timers stopped
	clr.b	$bfde00
	clr.b	$bfdf00
	tst.b	$bfdd00
	move.b	#$7f,$bfed01
	tst.b	$bfed01
	move.l	hal_bp_addr,d0
	beq	.nb
	move.l	d0,a0
	move.w	hal_bp_save,(a0)
	clr.l	hal_bp_addr
.nb:	clr.l	hal_bp_step
	sf	hal_irqpts_on
	bsr	cpu_flush
	lea	$140(a6),a0		; sprites: position, control, data
	moveq	#8*4-1,d0
.sp:	clr.w	(a0)+
	dbf	d0,.sp
	rts

; ---------------------------------------------------------------- item 69: the display calibration
; From bn_quiesce at the end of a run: interrupts off, copper off, blitter idle, the game's bitplane DMA
; still on (no DMACON write here). Three fixed loops of DC_N bodies, each timed with the beam clock (line x
; 227 + hpos, CCK) in the blank lines (from line DC_LB, to end before the first displayed line) and inside
; the displayed lines (from line DC_LD, to end before the last one), DC_K times each:
;   reg  registers only, 8 bodies and a dbf: inside the 68020's instruction cache, no bus access
;   mem  the same, and one long read and one long write of chip RAM per body (the run record, in place)
;   big  the same bodies unrolled over 1,280 bytes: every instruction word is fetched from the image
; The display registers are set to the game's (the top of pf.s's copper list), so the fetch is 8 planes at
; FMODE 3 whatever the copper did last; the bitplane pointers run free (a garbage picture for a second).
; BR_DC: l repetitions, l bodies, l flags (bit n: measure n left its lines at least once, its figures are
; void), then minimum and sum of regB, regD, memB, memD, bigB, bigD. A crashed run, or a blitter that
; never stopped: nothing (the record stays 0). a6 = CUSTOM. Keeps all registers.
DC_K		= 16				; repetitions (3 frames each)
DC_N		= 512				; bodies per measure (a multiple of 128)
DC_LB		= 2				; blank lines from here ...
DC_VSTART	= DISP_DIWSTRT>>8		; ... to before the first displayed line (52)
DC_LD		= DC_VSTART+8			; displayed lines from here ...
DC_VSTOP	= (DISP_DIWSTOP>>8)+256		; ... to before the last one (292)
DC_BODY	macro
	add.l	d0,d1
	rol.l	#5,d1
	eor.l	d1,d4
	lsr.l	#1,d4
	add.l	d4,d0
	endm

bn_dcal:
	movem.l	d0-d7/a0-a5,-(sp)
	cmp.l	#BNR_CRASH,bn_reason
	beq	.x
	btst	#6,DMACONR(a6)
	bne	.x
	move.l	bn_rec,a5
	lea	BR_DC(a5),a5
	move.w	#DISP_BPLCON0,$100(a6)
	move.w	#DISP_FMODE,$1fc(a6)
	move.w	#DISP_DIWSTRT,$08e(a6)
	move.w	#DISP_DIWSTOP,$090(a6)
	move.w	#DISP_DDFSTRT,$092(a6)
	move.w	#DISP_DDFSTOP,$094(a6)
	clr.l	(a5)			; repetitions
	move.l	#DC_N,4(a5)
	clr.l	8(a5)			; flags
	lea	12(a5),a0
	moveq	#6-1,d0
.in:	move.l	#-1,(a0)+		; minimum
	clr.l	(a0)+			; sum
	dbf	d0,.in
.rep:	lea	bn_dctab,a4
	lea	12(a5),a3
	moveq	#0,d5			; measure number
.var:	move.l	(a4)+,a2		; the loop
	move.l	(a4)+,d6		; its passes - 1
	move.l	#DC_LB*227,d2		; blank lines
	move.l	#DC_VSTART*227,d3
	bsr	bn_dc1
	move.l	#DC_LD*227,d2		; displayed lines
	move.l	#(DC_VSTOP-1)*227,d3
	bsr	bn_dc1
	cmp.w	#6,d5
	blo	.var
	addq.l	#1,(a5)
	cmp.l	#DC_K,(a5)
	blo	.rep
	ifd	BN_IK
	jsr	bn_ikal			; record 3: the instruction kinds (at the end of this file)
	endc
.x:	movem.l	(sp)+,d0-d7/a0-a5
	rts
bn_dctab:
	dc.l	bn_dc_reg,DC_N/8-1,bn_dc_mem,DC_N/8-1,bn_dc_big,DC_N/128-1

; The loops (d7 = passes - 1; trash d0, d1, d4, d7, a1) and the code that runs between the clock's two
; reads. A 68020 caches instruction longs by address bits 7-2: mem and reg start at a multiple of 256 and
; bn_dcnow, bn_dc1 lie behind mem in the same 256 bytes, so the timed code never evicts the loop it times.
	cnop	0,256
bn_dc_mem:
.l:	rept	8
	DC_BODY
	move.l	(a5),a1
	move.l	a1,(a5)
	endr
	dbf	d7,.l
	rts
	cnop	0,4
; d0 = line x 227 + hpos (CCK since the frame's start); trashes d1
bn_dcnow:
.r:	move.l	VPOSR(a6),d1
	move.l	VPOSR(a6),d0
	eor.l	d1,d0
	and.l	#$0001ff00,d0
	bne.s	.r
	moveq	#0,d0
	move.b	d1,d0			; hpos
	lsr.l	#8,d1
	and.w	#$1ff,d1		; line
	mulu.w	#227,d1
	add.l	d1,d0
	rts
; one measure: a2 = loop, d6 = passes - 1, d2 = start (CCK in the frame), d3 = end of its lines,
; a3 -> minimum, sum (advanced), d5 = measure number (advanced), a5 = BR_DC
bn_dc1:
	moveq	#0,d7			; one pass untimed: the cache holds the loop (reg, mem)
	jsr	(a2)
.w:	bsr	bn_dcnow		; wait for the first 100 CCK of the start line
	sub.l	d2,d0
	cmp.l	#100,d0
	bhs.s	.w
	move.l	d6,d7
	bsr	bn_dcnow
	move.l	d0,-(sp)
	jsr	(a2)
	bsr	bn_dcnow
	move.l	(sp)+,d1
	cmp.l	d3,d0			; ended behind its lines: void
	bhs.s	.bad
	sub.l	d1,d0			; (or in the next frame)
	bcs.s	.bad
	cmp.l	(a3),d0
	bhs.s	.nm
	move.l	d0,(a3)
.nm:	add.l	d0,4(a3)
	bra.s	.nx
.bad:	bset	d5,11(a5)
.nx:	addq.l	#8,a3
	addq.w	#1,d5
	rts
bn_dc1end:
	ifgt	bn_dc1end-bn_dc_mem-256
	fail	"bench: bn_dc_mem, bn_dcnow and bn_dc1 must fit 256 bytes"
	endc
	cnop	0,256
bn_dc_reg:
.l:	rept	8
	DC_BODY
	endr
	dbf	d7,.l
	rts
bn_dc_big:
.l:	rept	128
	DC_BODY
	endr
	dbf	d7,.l
	rts
	cnop	0,4

; the next run: state as hal_boot leaves it after the unpacking, then hal_restart
bn_restart:
	move.l	#31250*2,d0		; 4 s to read the screen
	bsr	mfm_lines
	move.w	#$2700,sr
	lea	BOOT_STACK,sp
	lea	CUSTOM,a6
	lea	STATUS,a4
	ifd	FASTPROF
	move.l	ST_FBASE(a4),d2		; where the program runs (fast_boot, first boot only): kept
	endc
	ifd	FAST_MMU
	move.l	ST_FIMG(a4),-(sp)	; fast_mmu's (first boot only): kept
	endc
	move.w	#$7fff,DMACON(a6)
	move.l	a4,a0
	move.w	#$1000/4-1,d1
.cs:	clr.l	(a0)+
	dbf	d1,.cs
	ifd	FASTPROF
	move.l	d2,ST_FBASE(a4)
	endc
	ifd	FAST_MMU
	move.l	(sp)+,ST_FIMG(a4)
	endc
	move.l	#'MUG1',ST_MAGIC(a4)
	move.l	bn_attn,ST_ATTN(a4)
	move.l	#RING_N,ST_RN(a4)
	move.l	#STATUS+ST_RING,ST_RADDR(a4)
	move.l	#RREC,ST_RSIZE(a4)
	move.l	#-1,ST_HALT_AT(a4)
	move.l	#FLAGS,ST_FLAGS(a4)
	move.l	#ST_VERSION_M2,ST_VERSION(a4)
	move.l	#MAP_R_EXPORT,ST_EXPORT(a4)
	lea	bn_fmem,a0
	lea	ST_FMEM(a4),a1
	moveq	#64/4-1,d1
.fm:	move.l	(a0)+,(a1)+
	dbf	d1,.fm
	move.l	#hal_vertb,hal_vectors+27*4
	lea	ARC_VRAM,a0		; arcade pages the game only writes (as hal_boot)
	move.w	#ARC_VRAM_SIZE/4-1,d1
	bsr	hal_clear
	lea	ARC_SCROLL,a0
	moveq	#8/4-1,d1
	bsr	hal_clear
	lea	ARC_PALETTE,a0
	move.w	#ARC_PALETTE_SIZE/4-1,d1
	bsr	hal_clear
	lea	SPRBUF,a0
	move.w	#SPRBUF_SIZE/4-1,d1
	bsr	hal_clear
	ifd	FASTPROF
	lea	MAP_R_VARS,a0		; the renderer's variables: in fast RAM they lie outside MAP_RSTATE, all that
	move.w	#MAP_R_VARS_SIZE/4-1,d1	; r_init clears (in chip RAM they lie inside it), so run 1's scheduler
	bsr	hal_clear		; state stayed (RV_STATE ...): cleared, as fast_boot leaves them
	endc
	moveq	#0,d0			; HAL variables (their values at load time)
	move.l	d0,hal_tick_t0
	move.l	d0,hal_clk_last
	move.l	d0,hal_irq_acc
	move.l	d0,hal_irq_n
	move.l	d0,hal_irq_t0
	move.l	d0,hal_body_t0
	move.l	d0,hal_body_c
	move.l	d0,hal_last_busy
	move.l	#STATUS+ST_RING,hal_ring_ptr
	move.l	#scen_table,hal_scen_ptr
	sf	hal_game
	sf	hal_idle
	sf	hal_perturbed
	sf	hal_armed
	sf	hal_force
	sf	hal_calib
	sf	hal_inrt
	move.l	#GAME_VBLANK,hal_body_vec
	move.l	d0,hal_irq_ptr
	move.l	d0,hal_bp_addr
	move.l	d0,hal_bp_step
	move.l	d0,hal_debt
	move.w	d0,hal_bp_save
	sf	hal_irqpts_on
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$c024,INTENA(a6)	; INTEN | VERTB | SOFT (boot mode)
	move.b	#0,bn_phase
	ifd	FASTPROF
	bsr	bn_mirror
	endc
	jmp	hal_restart

bn_final:
	move.b	#3,bn_phase
	ifd	FASTPROF
	bsr	bn_mirror
	endc
.l:	stop	#$2700
	bra	.l

; the benchmark's own code crashed: red border, the text screen if it is up
bn_fatal:
	move.b	#4,bn_phase
	ifd	FASTPROF
	bsr	bn_mirror
	endc
	lea	CUSTOM,a6
	move.w	#$7fff,INTENA(a6)
.l:	move.w	#$0f00,COLOR00(a6)
	bra	.l

; ============================================================================ screen
bn_scr_on:
	movem.l	d0/a0/a6,-(sp)
	lea	CUSTOM,a6
	lea	BS_COPPER,a0
	move.l	#$01009200,(a0)+	; hires, 1 plane
	move.l	#$01020000,(a0)+
	move.l	#$01040024,(a0)+
	move.l	#$01060c00,(a0)+
	move.l	#$010c0011,(a0)+
	move.l	#$01fc0000,(a0)+	; FMODE
	move.l	#$008e2c81,(a0)+
	move.l	#$00902cc1,(a0)+
	move.l	#$0092003c,(a0)+
	move.l	#$009400d4,(a0)+
	move.l	#$01080000,(a0)+
	move.l	#$010a0000,(a0)+
	move.l	#BS_SCREEN,d0
	move.w	#$00e0,(a0)+
	swap	d0
	move.w	d0,(a0)+
	move.w	#$00e2,(a0)+
	swap	d0
	move.w	d0,(a0)+
	move.l	#$01800013,(a0)+	; dark blue
	move.l	#$01820fff,(a0)+	; white
	move.l	#$fffffffe,(a0)+
	move.l	#BS_SCREEN,scr_base
	bsr	scr_clear
	move.l	#BS_COPPER,$080(a6)	; COP1LC
	move.w	d0,$088(a6)		; COPJMP1
	move.w	#$8380,DMACON(a6)	; DMAEN | BPLEN | COPEN
	movem.l	(sp)+,d0/a0/a6
	rts

; draw the screen text (BS_RPTS) from row 0
bn_scr_draw:
	movem.l	d0-d2/a0-a1,-(sp)
	bsr	scr_clear
	lea	BS_RPTS+16,a0
	move.l	rpt_ptr,a1
	moveq	#0,d2
.l:	cmp.l	a1,a0
	bhs	.x
	cmp.w	#32,d2
	bhs	.x
	moveq	#0,d1
	bsr	scr_puts
	addq.w	#1,d2
	bra	.l
.x:	movem.l	(sp)+,d0-d2/a0-a1
	rts

; ============================================================================ saving
bn_save:
	bsr	bn_file			; BS_FILE, bn_flen
	moveq	#0,d0			; "saving ..."
	bsr	bn_screen
	moveq	#FE_SKIP,d0
	btst	#0,bn_cflags+1
	bne	.r
	lea	BS_FILE,a0
	move.l	bn_flen,d0
	bsr	ffs_save
.r:	move.l	d0,bn_saveres
	bne	.e
	move.w	ff_nn,bn_savenn
	addq.w	#1,bn_saves
.e:	moveq	#1,d0
	bra	bn_screen

	ifd	BN_DIAG
; ============================================================================ diagnostic records
; bench.py build --diag (docs/bench.md 9.6). At each render's export (r_main.s r_export: the
; render is on screen in buffer d1.w; inside the interrupt), in the runs bn_dgcfg selects, for
; every K-th render whose tag lies in the run's window: the tag, the buffer, the snapshot source
; (ES_SRC), the bitmap x and line of window pixel (0, 0) (BV_WX - BV_ORGX, BV_Y), and for the 21
; 16-pixel word columns from x >> 4 (the first and last masked to the window's pixels) the 16-bit
; sum (mod $10000) of their words over the 8 planes and 240 lines: 21,120 long reads per record.
; The records lie in fast RAM, the last BN_DIAG bytes of the bootblock's FAST_ALLOC_MMU allocation
; (bench.py adds BN_DIAG to it); without that allocation nothing is recorded. After the run's
; results file, bn_dgsave writes them as further RESULTnn.TXT files of at most 72 blocks each:
; 32-byte header ('MBDG', w version 1, w run, w part, w parts, l build, w scenario, w mode,
; l records of the run, w first record, w records here, w record bytes, w K), then the records
; (l tag, b buffer, b source, w x, w line, 21 w sums). bench.py diag reads and checks them.
BN_DGRS		= 52			; record bytes
BN_DGPF		= (72*512-32)/BN_DGRS	; records per file (708)
	cnop	0,4
bn_dgcfg:				; per run: w every K-th render (0: none), w capacity, l byte offset
	dc.w	3,1000			; run 1 (m1_stage1 sequential): every 3rd render (both buffers)
	dc.l	0
	dc.w	0,0
	dc.l	0
	dc.w	3,1000			; run 3 (duo1_stage1 sequential): every 3rd (both buffers)
	dc.l	1000*BN_DGRS
	dc.w	0,0
	dc.l	0
	ifgt	(1000+1000)*BN_DGRS-BN_DIAG
	fail	"bench: BN_DIAG too small for bn_dgcfg"
	endc
bn_dgbase:	dc.l	0			; the records (0: none)
bn_dgn:		dc.l	0			; records of this run
bn_dgres:	dc.l	-1			; last diagnostic save: FE_* (0 = saved)
bn_dgk:		dc.w	0			; renders to skip before the next record
bn_dgfiles:	dc.w	0			; diagnostic files saved
bn_dgm:		ds.w	22			; masks of the 22 words from the even word column
bn_dgs:		ds.w	22			; their sums

BN_DGL	macro					; one plane's long of the pair: d6 += high word, d7 += low
	move.l	\1(a0),d0
	and.l	d5,d0
	add.w	d0,d7
	swap	d0
	add.w	d0,d6
	endm

	ifd	BN_FORCE
; ============================================================================ forced schedule
; Debug only: bench.py build --diag --force TABLE.s (build/perf/i4s3/z_note.md). TABLE (made by
; build/perf/i4s3/z/force_table.py from a real machine's records) holds bn_ftab: w run index,
; w buffer of the first forced render, l n, l tag 0, then n bytes: tag j+1 - tag j (the image
; has no room for longs; the last byte 0). In that run, forced render j (from
; the first one on) starts no earlier than vbl tag j: r_render and r_echk hold while ST_VBL is
; below it (the renderer stays free; the next tick end or chain end tries again). From BN_FPRE
; vbl before tag 0, renders are held too, except one into the other buffer (the parity). Late
; renders (ST_VBL above their tag) are counted: bn_flt, bn_flmax, and bn_flate (bn_dgrec puts
; it, at most 7, into bits 4-6 of the record's source byte).
BN_FPRE		= 24
bn_fj:		dc.l	0			; next forced render
bn_ftag:	dc.l	0			; its tag
bn_flt:		dc.l	0			; late forced renders of this run
bn_flmax:	dc.l	0			; their largest lateness (vbl)
bn_flate:	dc.w	0			; late forced renders since the last record

; d6.w = target buffer, a4 = STATUS. Out d0.l: -1 hold, 0 go (not forced), 1 go (forced render
; bn_fj, its tag reached), with the CCR of tst.l d0. Trashes d0 only.
bn_fdec:
	movem.l	d1/a0,-(sp)
	moveq	#0,d0
	lea	bn_ftab,a0
	move.l	bn_run,d1
	cmp.w	(a0),d1
	bne.s	.x			; not the forced run
	move.l	bn_fj,d1
	cmp.l	4(a0),d1
	bhs.s	.x			; past the table
	move.l	bn_ftag,d1		; tag j
	cmp.l	ST_VBL(a4),d1
	bls.s	.c			; reached
	tst.l	bn_fj
	bne.s	.h
	sub.l	#BN_FPRE,d1		; before the first forced render
	cmp.l	ST_VBL(a4),d1
	bhi.s	.x			; not yet in the hold zone
	cmp.w	2(a0),d6
	bne.s	.x			; the other buffer: one more render (parity)
.h:	moveq	#-1,d0
	bra.s	.x
.c:	moveq	#1,d0
.x:	movem.l	(sp)+,d1/a0
	tst.l	d0
	rts

; r_render: d6.w = target buffer, a4 = STATUS. Out Z: go (a forced render is counted: bn_fj
; and its lateness), NZ: hold. Preserves all.
bn_fchk:
	movem.l	d0-d1/a0,-(sp)
	bsr	bn_fdec
	bmi.s	.x			; hold (NE)
	beq.s	.x			; not forced (EQ)
	lea	bn_ftab,a0
	move.l	bn_fj,d1
	addq.l	#1,bn_fj
	move.l	ST_VBL(a4),d0
	sub.l	bn_ftag,d0		; lateness
	add.l	d1,a0
	moveq	#0,d1
	move.b	12(a0),d1
	add.l	d1,bn_ftag		; tag j+1
	tst.l	d0
	beq.s	.x
	addq.l	#1,bn_flt
	addq.w	#1,bn_flate
	cmp.l	bn_flmax,d0
	bls.s	.z
	move.l	d0,bn_flmax
.z:	moveq	#0,d0			; go (EQ)
.x:	movem.l	(sp)+,d0-d1/a0
	rts
	endc

; from r_export: a1 = slot image, a2 = ring record, d1.w = buffer on screen. Preserves all.
bn_dgrec:
	movem.l	d0-d7/a0-a4,-(sp)
	move.l	bn_dgbase,d0
	beq	.x
	move.l	bn_run,d2
	cmp.l	#4,d2
	bhs	.x
	lea	bn_dgcfg,a3
	lsl.l	#3,d2
	add.l	d2,a3			; a3 = K, capacity, offset
	move.w	(a3),d3
	beq	.x
	move.l	bn_rec,a4
	move.l	RL_TAG(a2),d4
	cmp.l	BR_FROM(a4),d4
	blo	.x
	cmp.l	BR_TO(a4),d4
	bhi	.x
	subq.w	#1,bn_dgk
	bpl	.x
	subq.w	#1,d3
	move.w	d3,bn_dgk
	move.l	bn_dgn,d5
	moveq	#0,d6
	move.w	2(a3),d6
	cmp.l	d6,d5
	bhs	.x			; full
	addq.l	#1,bn_dgn
	mulu.w	#BN_DGRS,d5
	add.l	4(a3),d5
	add.l	d5,d0
	move.l	d0,a4			; a4 = the record
	move.l	d4,(a4)
	move.b	d1,4(a4)
	move.b	ES_SRC+1(a1),5(a4)
	ifd	BN_FORCE
	move.w	bn_flate,d0		; forced schedule: late renders since the last record
	cmp.w	#7,d0			; (at most 7) in bits 4-6 of the source byte
	bls.s	.fl7
	moveq	#7,d0
.fl7:	lsl.b	#4,d0
	or.b	d0,5(a4)
	clr.w	bn_flate
	endc
	move.w	d1,d0
	bsr	pf_view			; a0 = the buffer's view
	move.l	BV_WX(a0),d6
	sub.l	BV_ORGX(a0),d6		; d6 = bitmap x of window pixel 0
	move.w	d6,6(a4)
	moveq	#0,d7
	move.w	BV_Y(a0),d7
	move.w	d7,8(a4)
	move.l	BV_BASE(a0),a1
	mulu.w	#384,d7
	add.l	d7,a1			; line of window line 0, plane 0, bitmap x 0
	move.l	d6,d5
	asr.l	#4,d5			; word column of window pixel 0
	moveq	#1,d3
	and.l	d5,d3			; d3 = 1: odd, the pair's first word is outside
	sub.l	d3,d5
	add.l	d5,d5
	add.l	d5,a1			; a1 = the first long (even word column)
	lea	bn_dgm,a2
	moveq	#22-1,d0
.m0:	move.w	#$ffff,(a2)+
	dbf	d0,.m0
	lea	bn_dgm,a2
	moveq	#15,d2
	and.l	d6,d2			; fine scroll
	move.l	#$ffff,d0
	lsr.l	d2,d0
	move.w	d0,(a2,d3.l*2)		; column 0: its pixels from the fine scroll on
	not.w	d0
	move.w	d0,40(a2,d3.l*2)	; column 20: its pixels before it (none at 0)
	tst.w	d3
	bne.s	.m1
	clr.w	42(a2)			; even: word 21 outside
	bra.s	.m2
.m1:	clr.w	(a2)			; odd: word 0 outside
.m2:	lea	bn_dgs,a3
	moveq	#11-1,d2		; 11 pairs of words
.pr:	move.l	(a2)+,d5		; the pair's mask
	move.l	a1,a0
	moveq	#0,d6
	moveq	#0,d7
	move.w	#240-1,d4
.ln:	BN_DGL	0
	BN_DGL	48
	BN_DGL	96
	BN_DGL	144
	BN_DGL	192
	BN_DGL	240
	BN_DGL	288
	BN_DGL	336
	lea	384(a0),a0
	dbf	d4,.ln
	move.w	d6,(a3)+
	move.w	d7,(a3)+
	addq.l	#4,a1
	dbf	d2,.pr
	lea	bn_dgs,a3
	add.l	d3,a3
	add.l	d3,a3
	lea	10(a4),a0
	moveq	#21-1,d0
.cp:	move.w	(a3)+,(a0)+
	dbf	d0,.cp
.x:	movem.l	(sp)+,d0-d7/a0-a4
	rts

; after the run's results file: its records as new RESULTnn.TXT files (staged in MAP_BMB, scratch
; between runs); the session's own results file (ff_nn, ff_hdr) is kept for the next save.
bn_dgsave:
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	bn_dgbase,d0
	beq	.x
	btst	#0,bn_cflags+1
	bne	.x
	move.l	bn_rec,d1		; the run just ended (bn_run counts the next one already)
	sub.l	#BN_RECADDR,d1
	divu.w	#BR_SIZE,d1
	and.l	#$ffff,d1
	cmp.l	#4,d1
	bhs	.x
	lea	bn_dgcfg,a3
	move.l	d1,d2
	lsl.l	#3,d2
	add.l	d2,a3
	tst.w	(a3)
	beq	.x
	move.l	d0,a2
	add.l	4(a3),a2		; a2 = the run's first record
	move.l	bn_dgn,d6		; records
	moveq	#1,d7			; parts
	move.l	d6,d0
	beq.s	.np
	subq.l	#1,d0
	divu.w	#BN_DGPF,d0
	move.w	d0,d7
	addq.w	#1,d7
.np:	move.w	ff_nn,-(sp)
	move.l	ff_hdr,-(sp)
	moveq	#0,d5			; part
	moveq	#0,d4			; its first record
.p:	move.l	d6,d3
	sub.l	d4,d3
	cmp.l	#BN_DGPF,d3
	bls.s	.p1
	move.l	#BN_DGPF,d3		; d3 = records in this part
.p1:	lea	MAP_BMB,a1
	move.l	#'MBDG',(a1)
	move.w	#1,4(a1)
	move.w	d1,6(a1)
	move.w	d5,8(a1)
	move.w	d7,10(a1)
	move.l	#BN_BUILD,12(a1)
	move.l	bn_rec,a0
	move.w	BR_SCEN(a0),16(a1)
	move.w	BR_MODE(a0),18(a1)
	move.l	d6,20(a1)
	move.w	d4,24(a1)
	move.w	d3,26(a1)
	move.w	#BN_DGRS,28(a1)
	move.w	(a3),30(a1)
	lea	32(a1),a0
	move.l	d3,d0
	mulu.w	#BN_DGRS/2,d0
	bra.s	.ct
.cl:	move.w	(a2)+,(a0)+
.ct:	subq.l	#1,d0
	bpl.s	.cl
	move.l	d3,d0
	mulu.w	#BN_DGRS,d0
	add.l	#32,d0
	lea	MAP_BMB,a0
	clr.w	ff_nn			; a new file
	clr.l	ff_hdr
	bsr	ffs_save
	move.l	d0,bn_dgres
	bne.s	.e
	addq.w	#1,bn_dgfiles
	add.l	d3,d4
	addq.w	#1,d5
	cmp.w	d7,d5
	blo	.p
.e:	move.l	(sp)+,ff_hdr
	move.w	(sp)+,ff_nn
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts
	endc

	ifd	BN_DUMP
; =================================================================== dump disk (debug, --dump)
; bench.py build --profile fast --dump [--dump-at RUN:TAG,...] (build/perf/i4s3/z2_note.md).
; (1) Blitter-busy counters, bn_bbc d0 = point: 0 the chain-end wake (r_main.s r_wake, r_cend:
; where RV_CEID is set), 1 r_render's planning start, 2 r_estart's start: DMACONR read twice
; (BBUSY, bit 14, in either read counts) and the beam (VPOSR/VHPOSR as V << 8 | H). Per run
; (bn_bbt, BN_BBRS bytes): per point l calls, l busy, l max beam (all calls), l max beam (the
; busy ones); +48 l busy events, +52 8 x (l tag, l point << 24 | beam) for the first 8; +116
; CACR, +120 PCR, +124 TC, read at the run's first call. Results file: DBB, DBE, DBS lines.
; (2) Dumps (bn_dcap) into a fast-RAM slot: a header, the shown buffer's 240 lines on screen
; (8 plane rows of BN_DROW bytes from the window's first word), then the regions of bn_dreg
; (the renderer state; the copper chain buffers cut after their end, bn_dchl), each clipped to
; the slot's room. Each trigger takes a pair: this export and the next export of the other
; buffer (bn_dpt), two slots; the pair's second slot (bn_dsec) holds its header, its pixels
; and its own buffer's state only (bn_dreg2: spr variables, that buffer's object list, its
; chain buffer), the state both share is the first slot's (bench.py dump puts them together);
; every slot holds its own buffer's chain buffer only (A: chain buffer 0, B: 1).
; Triggers: at r_export (bn_dexp) a new press of the left mouse button (CIA-A PRA bit 6 low,
; read directly; 50 vbl dead time), the --dump-at table (bn_dat: w run 1-4, w done, l tag:
; the first export with tag >= it; run | $8000: the automatic pair, trigger 4, bench.py
; --dump-auto, default run 1 tag 2180: the TIME 94 moment). BN_DNS = 2 slots (the first
; trigger takes the only pair) of BN_DSLOT bytes, then a pack area, before the diagnostic
; records (BN_DOFF). After each run bn_dsave writes the new slots, zero-run packed
; (bn_dpack), each only if it leaves BN_DRES blocks free, as further RESULTnn.TXT files:
; 32-byte header ('MBDM', w version 1, w slot, w part, w parts, l build, l raw bytes, l packed
; bytes, l offset, l bytes here), at most BN_DPF bytes each, until a save fails (disk full).
; Slot header: 'MBDS', w version 2, w run index, w slot, w trigger (1 mouse, 2 --dump-at, 4
; automatic; 3 was z3's end of run 1), l tag, w buffer, w source, w x, w line, l ST_VBL,
; l ST_FRAMES, l bitmap base, l build, l raw bytes, w regions, w header bytes, l pixel bytes,
; +52 w the pair's first slot (in a pair's second slot; -1: a full slot); +64 per region
; l address, l bytes, l bytes stored.
BN_DNS		= BN_DUMP		; slots
BN_DSLOT	= $40000		; bytes per slot (bn_dcap, bn_dsave: x by lsl 18)
BN_DHDR		= 256			; slot header bytes
BN_DROW		= 42			; bytes per plane row stored: the window's 21 words
BN_DPIX		= 240*8*BN_DROW		; the window's lines
; K4 (build/perf/i4s3/k4_note.md): (a) a press of the left button at any export of any run
; takes a new pair that replaces what is held (the automatic pair and --dump-at entries only
; while nothing is held); the triggers taken are listed (bn_dpl; results file: DBH, DBP).
; (b) No dump is written between the runs: bn_dsave works after the last run only (the pair,
; the watchdog dumps, then the index). (c) bn_rg: a ring of the last BN_RGN render starts
; (r_main.s r_plan), a copy in a pair's second slot and in each watchdog dump. (d) bn_wdog4
; (each window frame, bn_sample): BN_WTK ticks without a render start: once per run a state
; dump without pixels (bn_wcap, 'MBDW') into the area after the slots (results file: DBW).
BN_DRES		= 4			; blocks the dump saves leave free (the index 2, + 2): they follow the last results file
BN_WSZ		= $10000		; bytes per watchdog dump (4 in the area after the slots; bn_wcap: x by swap)
BN_WHDR		= 320			; its header: 64 bytes, then 12 per region
BN_WPR		= 384			; a probe record (P4)
BN_WRES		= 8*12+4*BN_WPR		; its reserved regions: 8 register samples, 4 probe records
BN_WTL		= 1024			; bytes of a chain buffer's tail
BN_WTK		= 150			; ticks without a render start
BN_RGN		= 256			; ring: render starts kept
BN_RGB		= 8+BN_RGN*16		; its bytes
BN_DPLN		= 8			; triggers listed
BN_RGO		= (BN_DNS+2)*BN_DSLOT-$2000	; the ring block: the last $2000 bytes of the pack area (bn_rgb)
BN_DPF		= 72*512-32		; packed bytes per file
BN_BBRS		= 128			; counter bytes per run
	ifd	BN_DIAG
BN_DOFF		= FAST_ALLOC_MMU-BN_DIAG-(BN_DNS+2)*BN_DSLOT	; K4: + the watchdog area
	else
BN_DOFF		= FAST_ALLOC_MMU-(BN_DNS+2)*BN_DSLOT	; K4: + the watchdog area
	endc
	cnop	0,4
bn_dbase:	dc.l	0			; the slots (0: none)
bn_dix:						; K4: the index file is this block (to bn_dixe)
bn_dn:		dc.l	0			; +0 slots used (the pair held)
bn_dsv:		dc.l	0			; +4 slots saved (or tried)
bn_dres:	dc.l	-1			; +8 last dump save: FE_* (0 = saved), -1 none
bn_dok:		dc.l	0			; +12 slots saved
bn_dpn:		dc.l	0			; +16 triggers taken (all runs)
bn_wn:		dc.l	0			; +20 watchdog dumps taken (one per run)
bn_wok:		dc.l	0			; +24 watchdog dumps saved
bn_dfiles:	dc.w	0			; +28 dump files saved
		dc.w	0
bn_wsz:		ds.l	2*4			; +32 per watchdog dump: packed bytes, bytes saved
bn_dpl:		ds.b	12*BN_DPLN		; +64 per trigger taken: w run, w trigger, l tag, l ST_VBL (the 16th and later: the last entry)
bn_dixe:
bn_wrun:	dc.l	-1			; watchdog: the run it last saw
bn_wlrs:	dc.l	0			; ST_RSTART at its last change
bn_wlt:		dc.l	0			; ST_TICKS then
bn_wst:		dc.w	0			; this run: 1 = its dump is taken
bn_rgf:		dc.w	0			; ring: 2 r_estart ran, 3 and the planning it started: an early start
bn_dlast:	dc.l	-1000			; ST_VBL of the last press taken
bn_dmb:		dc.b	-1			; button at the last export (-1: a release comes first)
bn_dpt:		dc.b	0			; a pair's second dump pending: its trigger (0: none)
bn_dpb:		dc.b	0			; ... at the next export of this buffer
bn_dsec:	dc.b	0			; bn_dcap: a pair's second slot (its own buffer's state only)
bn_dsf:		ds.b	BN_DNS			; per slot: saved or tried (bn_dsave)
	even
bn_dreg:					; l address (1, 2: the view of buffer A, B; 3, 4: chain (5, 6: bn_dreg2;
						; buffer 0, 1, cut after its end), l bytes; 0 ends
	dc.l	MAP_R_VARS,MAP_R_VARS_SIZE
	dc.l	MAP_R_EXPORT,MAP_R_EXPORT_SIZE
	dc.l	1,BV_SIZE
	dc.l	2,BV_SIZE
	dc.l	SPR_DATA,$100
	dc.l	SPR_DATA+LISTS,3*LIST_SIZE
	dc.l	MAP_COP_LIST_A,MAP_COP_LIST_A_SIZE+MAP_COP_LIST_B_SIZE
	dc.l	6,0			; its own buffer's chain buffer (the other's: the pair's other slot)
	dc.l	MAP_R_LOG,MAP_R_LOG_SIZE
	dc.l	MAP_PFDATA,MAP_PFDATA_SIZE
	dc.l	0
	cnop	0,4
bn_dreg2:					; a pair's second slot: 5 = that buffer's object list (SV_BL;
						; NIL: none), 6 = its chain buffer (A 0, B 1), cut after its end
	dc.l	SPR_DATA,$100
	dc.l	5,LIST_SIZE
	dc.l	6,0
	dc.l	10,BN_RGB		; K4: the render history, as at this second export
	dc.l	0
	cnop	0,4
bn_bbt:		ds.b	4*BN_BBRS
; K4 render history. Entry (16 bytes): l snapshot tag, l ST_VBL at the planning's start, w the
; chain's end: ST_VBL - that + 1 (0: not ended yet), w r_done id, b run << 4 | target buffer,
; b flags (bit 0 overlap start: r_ovl_start said yes, 1 early start: r_estart, 2 late swap,
; 3 big render: its chain in more than one segment, 4 a second wake-up with its id), w chain
; blocks (at the chain's end).
	cnop	0,4
bn_rgv:		dc.l	0			; ST_VBL at the last planning start (bn_bbc point 1)
bn_rgi:		dc.w	0			; 1: the ring block's count is cleared
		dc.w	0
bn_wreg:					; the watchdog dump's regions (as bn_dreg): 3, 4: chain buffer 0, 1 up to
						; its end; 7, 8: its last BN_WTL bytes; 9: reserved (bn_wcap writes it)
	dc.l	9,8*12			; the register samples
	dc.l	9,4*BN_WPR		; the probe records
	dc.l	MAP_R_VARS,MAP_R_VARS_SIZE
	dc.l	MAP_R_DONE,16		; the done id, the segment marker
	dc.l	bq_vars,bq_noq+2-bq_vars
	dc.l	SPR_DATA,$100
	dc.l	MAP_R_EXPORT,MAP_R_EXPORT_SIZE
	dc.l	1,BV_SIZE
	dc.l	2,BV_SIZE
	dc.l	7,0
	dc.l	8,0
	dc.l	10,BN_RGB
	dc.l	MAP_COP_LIST_A,MAP_COP_LIST_A_SIZE+MAP_COP_LIST_B_SIZE
	dc.l	MAP_R_LOG,MAP_R_LOG_SIZE
	dc.l	3,0
	dc.l	4,0
	dc.l	SPR_DATA+LISTS,3*LIST_SIZE
	dc.l	0
	cnop	0,4

; d0 = point (0-2). Any context; preserves all.
bn_bbc:
	movem.l	d0-d3/a0,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	move.w	CUSTOM+$002,d1		; DMACONR twice: BBUSY in either read
	or.w	CUSTOM+$002,d1
	move.l	CUSTOM+$004,d2		; VPOSR, VHPOSR
	and.l	#$1ffff,d2		; V << 8 | H
	cmp.w	#1,d0			; K4 ring: 0 the chain's end, 1 the planning's start, 2 r_estart
	bhi.s	.k2
	beq.s	.k1
	bsr	bn_rgc
	bra.s	.k0
.k1:	move.l	STATUS+ST_VBL,bn_rgv
	cmp.w	#2,bn_rgf		; r_estart came just before: an early start
	seq	d3
	and.w	#3,d3
	move.w	d3,bn_rgf
	bra.s	.k0
.k2:	move.w	#2,bn_rgf
.k0:
	move.l	bn_run,d3
	cmp.l	#4,d3
	bhs	.x
	lsl.l	#7,d3
	lea	bn_bbt,a0
	add.l	d3,a0			; a0 = the run's counters
	move.l	(a0),d3
	or.l	16(a0),d3
	or.l	32(a0),d3
	bne.s	.c
	bsr	bn_bbcpu		; the run's first call
.c:	and.l	#3,d0
	move.l	d0,d3
	lsl.l	#4,d3
	addq.l	#1,(a0,d3.l)
	cmp.l	8(a0,d3.l),d2
	bls.s	.m
	move.l	d2,8(a0,d3.l)
.m:	btst	#14,d1
	beq	.x
	addq.l	#1,4(a0,d3.l)
	cmp.l	12(a0,d3.l),d2
	bls.s	.mb
	move.l	d2,12(a0,d3.l)
.mb:	move.l	48(a0),d3
	addq.l	#1,48(a0)
	cmp.l	#8,d3
	bhs	.x
	lsl.l	#3,d3
	lea	52(a0,d3.l),a0
	move.l	STATUS+ST_VBL,(a0)+
	ror.l	#8,d0			; point << 24
	or.l	d2,d0
	move.l	d0,(a0)
.x:	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d3/a0
	rts

bn_bbcpu:				; a0 = the run's counters: CACR, PCR, TC now
	movem.l	d0-d1,-(sp)
	move.w	cpu_type,d0
	cmp.w	#20,d0
	blo	.x
	movec	cacr,d1
	move.l	d1,116(a0)
	cmp.w	#40,d0
	blo	.x
	machine	68060
	movec	tc,d1
	move.l	d1,124(a0)
	cmp.w	#60,d0
	blo	.x
	movec	pcr,d1
	move.l	d1,120(a0)
.x:	machine	68020
	movem.l	(sp)+,d0-d1
	rts

; from r_export: a1 = slot image, a2 = ring record, d1.w = buffer on screen. Preserves all.
bn_dexp:
	movem.l	d0-d4/a0,-(sp)
	tst.l	bn_dbase
	beq	.x
	btst	#6,$bfe001		; left button (CIA-A PRA bit 6): 0 = pressed
	seq	d0
	move.b	bn_dmb,d2
	move.b	d0,bn_dmb
	tst.b	d0			; K4: a new press comes first: it replaces what is held
	beq.s	.np			; (a pair still waiting for its second dump too)
	tst.b	d2
	bne.s	.np			; still held
	move.l	STATUS+ST_VBL,d0
	sub.l	bn_dlast,d0
	cmp.l	#50,d0
	blt.s	.np			; dead time (bounces)
	move.l	STATUS+ST_VBL,bn_dlast
	moveq	#1,d3
	bra	.go
.np:	moveq	#0,d3
	move.b	bn_dpt,d3		; a pair's second dump pending:
	beq.s	.at
	cmp.b	bn_dpb,d1
	bne	.x			; at the next export of the other buffer
	clr.b	bn_dpt
	move.l	RL_TAG(a2),d4
	st	bn_dsec			; the pair's second slot: its own buffer's state only
	bsr	bn_dcap
	clr.b	bn_dsec
	bra	.x
.at:
	ifd	BN_DAT
	lea	bn_dat,a0
.al:	move.w	(a0),d0
	beq	.x
	tst.w	2(a0)
	bne.s	.an
	moveq	#2,d3
	bclr	#15,d0			; bit 15: the automatic pair (bench.py --dump-auto)
	beq.s	.a1
	moveq	#4,d3
.a1:	bclr	#14,d0			; bit 14: an emulated press (test builds, bench.py --dump-press)
	beq.s	.a2
	moveq	#1,d3
.a2:	subq.w	#1,d0
	ext.l	d0
	cmp.l	bn_run,d0
	bne.s	.an
	move.l	4(a0),d0
	cmp.l	RL_TAG(a2),d0
	bhi.s	.an
	move.w	#1,2(a0)
	cmp.w	#1,d3
	beq.s	.go			; a press: the last one wins
	tst.l	bn_dn
	beq.s	.go			; the automatic pair, --dump-at: only while nothing is held
.an:	addq.l	#8,a0
	bra.s	.al
	endc
	bra	.x
.go:	move.l	RL_TAG(a2),d4
	clr.b	bn_dpt
	clr.l	bn_dn			; the new pair replaces what is held
	bsr	bn_dlst
	bchg	#1,$bfe001		; the power LED changes: a trigger is taken
	bsr	bn_dcap
	tst.l	bn_dn
	beq	.x			; no slot: no pair
	move.b	d3,bn_dpt		; the pair: the next export of the other buffer too
	move.w	d1,d0
	eor.w	#1,d0
	move.b	d0,bn_dpb
.x:	movem.l	(sp)+,d0-d4/a0
	rts

; K4: the list of the triggers taken. d3 = trigger, d4 = tag. Preserves all.
bn_dlst:
	movem.l	d0/a0,-(sp)
	move.l	bn_dpn,d0
	addq.l	#1,bn_dpn
	cmp.l	#BN_DPLN-1,d0
	bls.s	.i
	moveq	#BN_DPLN-1,d0
.i:	mulu.w	#12,d0
	lea	bn_dpl,a0
	add.l	d0,a0
	move.w	bn_run+2,(a0)+
	move.w	d3,(a0)+
	move.l	d4,(a0)+
	move.l	STATUS+ST_VBL,(a0)
	movem.l	(sp)+,d0/a0
	rts

; d1.w = buffer, a1 = slot image (ES_*), d3.w = trigger, d4.l = tag. Preserves all.
bn_dcap:
	movem.l	d0-d7/a0-a4,-(sp)
	move.l	bn_dbase,d0
	beq	.x
	move.l	bn_dn,d7
	cmp.l	#BN_DNS,d7
	bhs	.x
	addq.l	#1,bn_dn
	move.l	d7,d2
	moveq	#18,d5
	lsl.l	d5,d2
	add.l	d2,d0
	move.l	d0,a3			; a3 = the slot
	move.l	#'MBDS',(a3)
	move.w	#2,4(a3)		; version 2: +52 the pair's first slot
	move.w	bn_run+2,6(a3)
	move.w	d7,8(a3)
	moveq	#-1,d0			; +52: the pair's first slot (in its second slot), else -1
	tst.b	bn_dsec
	beq.s	.h1
	move.w	d7,d0
	subq.w	#1,d0
.h1:	move.w	d0,52(a3)
	move.w	d3,10(a3)
	move.l	d4,12(a3)
	move.w	d1,16(a3)
	move.w	ES_SRC(a1),18(a3)
	move.l	STATUS+ST_VBL,24(a3)
	move.l	STATUS+ST_FRAMES,28(a3)
	move.l	#BN_BUILD,36(a3)
	move.w	#BN_DHDR,46(a3)
	move.l	#BN_DPIX,48(a3)
	move.w	d1,d0
	bsr	pf_view			; a0 = the buffer's view
	move.l	BV_WX(a0),d6
	sub.l	BV_ORGX(a0),d6
	move.w	d6,20(a3)		; bitmap x of window pixel 0
	moveq	#0,d7
	move.w	BV_Y(a0),d7
	move.w	d7,22(a3)
	move.l	BV_BASE(a0),d0
	move.l	d0,32(a3)
	mulu.w	#384,d7
	add.l	d7,d0
	asr.l	#4,d6			; the window's first word: the rows run on past 48 bytes
	add.l	d6,d0			; (pf.s: the plane pointer moves along the bitmap with x)
	add.l	d6,d0
	move.l	d0,a0
	lea	BN_DHDR(a3),a2
	move.w	#240*8-1,d0		; plane rows: BN_DROW bytes from the window's first word
.px:	moveq	#BN_DROW/4-1,d2
.pl:	move.l	(a0)+,(a2)+
	dbf	d2,.pl
	move.w	(a0)+,(a2)+
	lea	48-BN_DROW(a0),a0
	dbf	d0,.px
	lea	bn_dreg,a4
	tst.b	bn_dsec
	beq.s	.rt
	lea	bn_dreg2,a4		; a pair's second slot: its own buffer's state
.rt:	lea	64(a3),a1		; region table
	moveq	#0,d5
.rg:	move.l	(a4)+,d0
	beq	.re
	move.l	(a4)+,d2
	cmp.l	#2,d0
	bhi.s	.r3
	subq.l	#1,d0
	bsr	pf_view
	move.l	a0,d0
	bra	.ra
.r3:	cmp.l	#10,d0
	bne.s	.r3b
	bsr	bn_rgb
	move.l	a0,d0
	bra	.ra
.r3b:	cmp.l	#6,d0
	bhi	.ra
	cmp.l	#5,d0
	bne.s	.r6
	move.w	16(a3),d0		; 5: the buffer's object list (SV_BL), NIL: none
	add.w	d0,d0
	lea	SPR_DATA,a0
	move.w	SV_BL(a0,d0.w),d0
	cmp.w	#3,d0
	bhs.s	.r5n
	mulu.w	#LIST_SIZE,d0
	add.l	#SPR_DATA+LISTS,d0
	bra	.ra
.r5n:	move.l	#SPR_DATA+LISTS,d0
	moveq	#0,d2
	bra	.ra
.r6:	blo.s	.r34			; 3, 4: chain buffer 0, 1
	moveq	#3,d0			; 6: the buffer's chain buffer (A 0, B 1)
	move.l	#MAP_COP_CHAIN0_SIZE,d2
	tst.w	16(a3)
	beq.s	.r34
	moveq	#4,d0
	move.l	#MAP_COP_CHAIN1_SIZE,d2
.r34:	cmp.l	#4,d0
	beq.s	.r4
	move.l	#MAP_COP_CHAIN0,d0
	bra.s	.rc
.r4:	move.l	#MAP_COP_CHAIN1,d0
.rc:	bsr	bn_dchl			; d2 = the bytes up to the chain's end
.ra:	move.l	d0,(a1)+
	move.l	d2,(a1)+
	addq.l	#3,d2
	and.w	#$fffc,d2
	move.l	a3,d6
	add.l	#BN_DSLOT,d6
	sub.l	a2,d6			; room left
	cmp.l	d6,d2
	bls.s	.rl
	move.l	d6,d2
.rl:	move.l	d2,(a1)+
	move.l	d0,a0
	lsr.l	#2,d2
	bra.s	.cc
.cl:	move.l	(a0)+,(a2)+
.cc:	subq.l	#1,d2
	bpl.s	.cl
	addq.w	#1,d5
	bra	.rg
.re:	move.w	d5,44(a3)
	move.l	a2,d0
	sub.l	a3,d0
	move.l	d0,40(a3)
.x:	movem.l	(sp)+,d0-d7/a0-a4
	rts

; d0 = a copper chain buffer, d2.l = its bytes. Out d2 = the bytes up to its end: a COP_END
; (included), or the first long that is no copper instruction (a MOVE to $200 or more: the
; garbage past the furthest chain so far). Preserves the rest.
bn_dchl:
	movem.l	d0-d1/d3/a0,-(sp)
	move.l	d0,a0
	move.l	d2,d3
	lsr.l	#2,d3			; longs
	moveq	#0,d2
.w:	cmp.l	d3,d2
	bhs.s	.e
	move.l	(a0)+,d1
	cmp.l	#COP_END,d1
	beq.s	.i
	swap	d1
	btst	#0,d1
	bne.s	.i			; WAIT, SKIP
	cmp.w	#$200,d1
	bhs.s	.e			; no MOVE
.i:	addq.l	#1,d2
	cmp.l	#COP_END,-4(a0)
	bne.s	.w
.e:	lsl.l	#2,d2
	movem.l	(sp)+,d0-d1/d3/a0
	rts

; a0 = words, d0.l = their number, a1 = out: zero-run packing. Out a1 = end. Control word c:
; bit 15 set: c & $7fff zero words; else c literal words follow (a literal ends before two
; zero words). Trashes d0-d2/a0.
bn_dpack:
.n:	tst.l	d0
	beq.s	.x
	moveq	#0,d1
.zc:	cmp.l	d1,d0
	beq.s	.zd
	cmp.w	#$7fff,d1
	beq.s	.zd
	tst.w	(a0,d1.l*2)
	bne.s	.zd
	addq.l	#1,d1
	bra.s	.zc
.zd:	cmp.l	#2,d1
	blo.s	.lit
	move.w	d1,d2
	or.w	#$8000,d2
	move.w	d2,(a1)+
	add.l	d1,a0
	add.l	d1,a0
	sub.l	d1,d0
	bra.s	.n
.lit:	moveq	#0,d1
.lc:	cmp.l	d1,d0
	beq.s	.ld
	cmp.w	#$7fff,d1
	beq.s	.ld
	tst.w	(a0,d1.l*2)
	bne.s	.l1
	move.l	d1,d2
	addq.l	#1,d2
	cmp.l	d2,d0
	beq.s	.l1			; a last single zero
	tst.w	(a0,d2.l*2)
	beq.s	.ld			; two zeros: the literal ends
.l1:	addq.l	#1,d1
	bra.s	.lc
.ld:	move.w	d1,(a1)+
	sub.l	d1,d0
	bra.s	.lw
.lp:	move.w	(a0)+,(a1)+
.lw:	subq.l	#1,d1
	bpl.s	.lp
	bra.s	.n
.x:	rts

; after the run's results file (and records): the slots not saved yet, packed, as new files.
; K4: after the LAST run's results file only (nothing is written to the disk for a dump
; before that): the pair held (each slot packed, saved only if it leaves BN_DRES blocks and 8
; per watchdog dump), then each watchdog dump as ONE file (slot $100 + n; its packed stream
; cut to the room: the blocks left, shared between the dumps still to save, at most 72 data
; blocks), then the index (slot $7fff: the block bn_dix, not packed).
bn_dsave:
	movem.l	d0-d7/a0-a6,-(sp)
	tst.l	bn_dbase
	beq	.x
	btst	#0,bn_cflags+1
	bne	.x
	move.w	bn_done,d0
	cmp.w	bn_nruns,d0
	blo	.x
	move.w	ff_nn,-(sp)
	move.l	ff_hdr,-(sp)
	moveq	#-1,d7
.sl:	addq.l	#1,d7			; slot d7
	cmp.l	bn_dn,d7
	bhs	.wd
	move.l	bn_dres,d0
	beq.s	.ok
	addq.l	#1,d0
	bne	.e			; a save failed: no more
.ok:	lea	bn_dsf,a0
	tst.b	(a0,d7.l)
	bne.s	.sl			; saved or tried
	move.l	d7,d0
	moveq	#18,d1
	lsl.l	d1,d0
	add.l	bn_dbase,d0
	move.l	d0,a0			; the slot
	lea	bn_dsf,a1
	st	(a1,d7.l)
	addq.l	#1,bn_dsv
	move.l	40(a0),d5		; raw bytes
	move.l	d5,d0
	lsr.l	#1,d0
	move.l	bn_dbase,a1
	add.l	#(BN_DNS+1)*BN_DSLOT,a1
	move.l	a1,a4			; a4 = packed
	bsr	bn_dpack
	move.l	a1,d6
	sub.l	a4,d6			; packed bytes
	move.l	d6,d2
	add.l	#BN_DPF-1,d2
	divu.w	#BN_DPF,d2
	and.l	#$ffff,d2		; parts
	move.l	d2,d0			; room: header and data blocks + BN_DRES + 8 per watchdog dump
	lsl.l	#5,d0
	add.l	d6,d0
	add.l	#511,d0
	moveq	#9,d1
	lsr.l	d1,d0
	add.l	d2,d0
	add.l	#BN_DRES,d0
	move.l	bn_wn,d1
	lsl.l	#3,d1
	add.l	d1,d0
	move.l	d0,d1
	movem.l	d1-d7/a0-a6,-(sp)
	bsr	ff_nfree		; d0 = free blocks (the bitmap of the last save)
	movem.l	(sp)+,d1-d7/a0-a6
	cmp.l	d1,d0
	blo	.sl			; does not fit: skipped (tried)
	moveq	#0,d4			; offset
	moveq	#0,d3			; part
.pt:	move.l	d6,d1
	sub.l	d4,d1
	cmp.l	#BN_DPF,d1
	bls.s	.p1
	move.l	#BN_DPF,d1		; d1 = bytes in this part
.p1:	lea	MAP_BMB,a1
	move.l	#'MBDM',(a1)
	move.w	#1,4(a1)
	move.w	d7,6(a1)
	move.w	d3,8(a1)
	move.w	d2,10(a1)
	move.l	#BN_BUILD,12(a1)
	move.l	d5,16(a1)
	move.l	d6,20(a1)
	move.l	d4,24(a1)
	move.l	d1,28(a1)
	lea	32(a1),a1
	lea	(a4,d4.l),a0
	move.l	d1,d0
	lsr.l	#1,d0
	bra.s	.ct
.cw:	move.w	(a0)+,(a1)+
.ct:	subq.l	#1,d0
	bpl.s	.cw
	lea	MAP_BMB,a0
	move.l	d1,d0
	add.l	#32,d0
	clr.w	ff_nn			; a new file
	clr.l	ff_hdr
	movem.l	d1-d7/a4,-(sp)
	bsr	ffs_save
	movem.l	(sp)+,d1-d7/a4
	move.l	d0,bn_dres
	bne	.e
	addq.w	#1,bn_dfiles
	add.l	d1,d4
	addq.w	#1,d3
	cmp.w	d2,d3
	blo	.pt
	addq.l	#1,bn_dok
	bra	.sl
.wd:	moveq	#0,d7			; watchdog dump d7
.wl:	cmp.l	bn_wn,d7
	bhs	.ix
	move.l	bn_dres,d0
	beq.s	.wk
	addq.l	#1,d0
	bne	.e
.wk:	move.l	d7,d0
	swap	d0			; x BN_WSZ
	add.l	bn_dbase,d0
	add.l	#BN_DNS*BN_DSLOT,d0
	move.l	d0,a0			; the dump
	move.l	40(a0),d5		; raw bytes
	move.l	d5,d0
	lsr.l	#1,d0
	move.l	bn_dbase,a1
	add.l	#(BN_DNS+1)*BN_DSLOT,a1
	move.l	a1,a4			; a4 = packed
	bsr	bn_dpack
	move.l	a1,d6
	sub.l	a4,d6			; packed bytes
	lea	bn_wsz,a0
	move.l	d6,(a0,d7.l*8)
	movem.l	d1-d7/a0-a6,-(sp)
	bsr	ff_nfree
	movem.l	(sp)+,d1-d7/a0-a6
	sub.l	#BN_DRES,d0		; the blocks left, shared between the dumps still to save
	ble	.wn
	move.l	bn_wn,d1
	sub.l	d7,d1
	divu.w	d1,d0
	and.l	#$ffff,d0
	subq.l	#1,d0			; its file header block
	cmp.l	#2,d0
	blt	.wn			; no room: skipped
	cmp.l	#72,d0
	bls.s	.w1
	moveq	#72,d0
.w1:	moveq	#9,d1
	lsl.l	d1,d0
	sub.l	#32,d0			; the bytes after the part header
	move.l	d6,d1
	cmp.l	d0,d1
	bls.s	.w2
	move.l	d0,d1			; cut: what fits
.w2:	and.w	#$fffe,d1		; d1 = bytes saved
	lea	MAP_BMB,a1
	move.l	#'MBDM',(a1)
	move.w	#1,4(a1)
	move.w	d7,d0
	add.w	#$100,d0
	move.w	d0,6(a1)
	clr.w	8(a1)
	move.w	#1,10(a1)
	move.l	#BN_BUILD,12(a1)
	move.l	d5,16(a1)
	move.l	d6,20(a1)
	clr.l	24(a1)
	move.l	d1,28(a1)
	lea	32(a1),a1
	move.l	a4,a0
	move.l	d1,d0
	lsr.l	#1,d0
	bra.s	.wt
.ww:	move.w	(a0)+,(a1)+
.wt:	subq.l	#1,d0
	bpl.s	.ww
	lea	MAP_BMB,a0
	move.l	d1,d0
	add.l	#32,d0
	clr.w	ff_nn
	clr.l	ff_hdr
	movem.l	d1-d7/a4,-(sp)
	bsr	ffs_save
	movem.l	(sp)+,d1-d7/a4
	move.l	d0,bn_dres
	bne	.e
	addq.w	#1,bn_dfiles
	addq.l	#1,bn_wok
	lea	bn_wsz,a0
	move.l	d1,4(a0,d7.l*8)
.wn:	addq.l	#1,d7
	bra	.wl
.ix:	move.l	bn_dres,d0
	beq.s	.i1
	addq.l	#1,d0
	bne	.e
.i1:	lea	MAP_BMB,a1		; the index: what was held and saved
	move.l	#'MBDM',(a1)+
	move.w	#1,(a1)+
	move.w	#$7fff,(a1)+
	clr.w	(a1)+
	move.w	#1,(a1)+
	move.l	#BN_BUILD,(a1)+
	move.l	#bn_dixe-bn_dix,d0
	move.l	d0,(a1)+
	move.l	d0,(a1)+
	clr.l	(a1)+
	move.l	d0,(a1)+
	lea	bn_dix,a0
	lsr.l	#1,d0
	bra.s	.it
.iw:	move.w	(a0)+,(a1)+
.it:	subq.l	#1,d0
	bpl.s	.iw
	lea	MAP_BMB,a0
	move.l	#bn_dixe-bn_dix+32,d0
	clr.w	ff_nn
	clr.l	ff_hdr
	bsr	ffs_save
	tst.l	d0
	bne.s	.e
	addq.w	#1,bn_dfiles
.e:	move.l	(sp)+,ff_hdr
	move.w	(sp)+,ff_nn
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; K4 results file lines: DBH (what is held), DBP per trigger taken (the last one is the pair
; held), DBW per watchdog dump.
bn_dtx4:
	movem.l	d0-d7/a0-a2,-(sp)
	bsr	rpt_si
	dc.b	'DBH held=',0
	even
	move.l	bn_dn,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' triggers=',0
	even
	move.l	bn_dpn,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' wdumps=',0
	even
	move.l	bn_wn,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' ring=',0
	even
	bsr	bn_rgb
	move.l	a0,d0
	beq.s	.h0
	move.l	(a0),d0
.h0:
	bsr	bn_d
	bsr	bn_nl
	move.l	bn_dpn,d6
	cmp.l	#BN_DPLN,d6
	bls.s	.p0
	moveq	#BN_DPLN,d6
.p0:	lea	bn_dpl,a2
	moveq	#0,d7
.p:	cmp.l	d6,d7
	bhs	.w
	bsr	rpt_si
	dc.b	'DBP r=',0
	even
	moveq	#0,d0
	move.w	(a2),d0
	addq.l	#1,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' trig=',0
	even
	moveq	#0,d0
	move.w	2(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' tag=',0
	even
	move.l	4(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' vbl=',0
	even
	move.l	8(a2),d0
	bsr	bn_d
	move.l	d7,d0
	addq.l	#1,d0
	cmp.l	d6,d0
	bne.s	.pr
	bsr	rpt_si
	dc.b	' HELD',0
	even
	bra.s	.pe
.pr:	bsr	rpt_si
	dc.b	' replaced',0
	even
.pe:	bsr	bn_nl
	lea	12(a2),a2
	addq.l	#1,d7
	bra	.p
.w:	moveq	#0,d7
.wl:	cmp.l	bn_wn,d7
	bhs	.x
	move.l	d7,d0
	swap	d0
	add.l	bn_dbase,d0
	add.l	#BN_DNS*BN_DSLOT,d0
	move.l	d0,a2
	bsr	rpt_si
	dc.b	'DBW r=',0
	even
	moveq	#0,d0
	move.w	6(a2),d0
	addq.l	#1,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' vbl=',0
	even
	move.l	12(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' ticks=',0
	even
	move.l	16(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' laststart=',0
	even
	move.l	28(a2),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' rstart=',0
	even
	move.l	20(a2),d0
	bsr	bn_d
	bsr	bn_nl
	addq.l	#1,d7
	bra	.wl
.x:	movem.l	(sp)+,d0-d7/a0-a2
	rts

; K4 stall watchdog: each frame of a run window (bn_sample). No render start (ST_RSTART) for
; BN_WTK ticks: once per run bn_wcap. Preserves all.
bn_wdog4:
	move.l	d0,-(sp)
	tst.l	bn_dbase
	beq	.x
	move.l	bn_run,d0
	cmp.l	bn_wrun,d0
	beq.s	.r
	move.l	d0,bn_wrun		; a new run
	clr.w	bn_wst
	bra.s	.new
.r:	move.l	STATUS+ST_RSTART,d0
	cmp.l	bn_wlrs,d0
	beq.s	.same
.new:	move.l	STATUS+ST_RSTART,bn_wlrs
	move.l	STATUS+ST_TICKS,bn_wlt
	bra.s	.x
.same:	tst.w	bn_wst
	bne.s	.x
	move.l	STATUS+ST_TICKS,d0
	sub.l	bn_wlt,d0
	cmp.l	#BN_WTK,d0
	blt.s	.x
	move.w	#1,bn_wst
	bsr	bn_wcap
.x:	move.l	(sp)+,d0
	rts

; The watchdog's state dump (no pixels): 'MBDW', w version 1, w run index, w dump, w 0,
; l ST_VBL, l ST_TICKS, l ST_RSTART, l ST_RDONE, l ST_TICKS at the last render start seen,
; l ST_FRAMES, l build, +40 l raw bytes, w regions, w header bytes, w RV_WAIT, w RV_SIZE,
; w probe record bytes, w probe records; +64 per region l address, l bytes, l bytes stored;
; then the regions of bn_wreg, each clipped to the room. The 8 register samples (bn_wsmp):
; one at once, 7 more 36 lines apart after the copy (most of a frame, in this VERTB).
bn_wcap:
	movem.l	d0-d7/a0-a4,-(sp)
	move.l	bn_wn,d7
	cmp.l	#4,d7
	bhs	.x
	bchg	#1,$bfe001		; the power LED changes: the watchdog fired
	move.l	d7,d0
	swap	d0			; x BN_WSZ
	add.l	bn_dbase,d0
	add.l	#BN_DNS*BN_DSLOT,d0
	move.l	d0,a3			; a3 = the dump
	move.l	#'MBDW',(a3)
	move.w	#1,4(a3)
	move.w	bn_run+2,6(a3)
	move.w	d7,8(a3)
	clr.w	10(a3)
	move.l	STATUS+ST_VBL,12(a3)
	move.l	STATUS+ST_TICKS,16(a3)
	move.l	STATUS+ST_RSTART,20(a3)
	move.l	STATUS+ST_RDONE,24(a3)
	move.l	bn_wlt,28(a3)
	move.l	STATUS+ST_FRAMES,32(a3)
	move.l	#BN_BUILD,36(a3)
	move.w	#BN_WHDR,46(a3)
	move.w	#RV_WAIT,48(a3)
	move.w	#RV_SIZE,50(a3)
	move.w	#BN_WPR,52(a3)
	clr.w	54(a3)
	lea	BN_WHDR(a3),a2
	move.l	a2,a0
	move.w	#BN_WRES/4-1,d0
.cz:	clr.l	(a0)+
	dbf	d0,.cz
	move.l	a2,a0
	bsr	bn_wsmp			; the first register sample: now
	lea	bn_wreg,a4
	lea	64(a3),a1		; region table
	moveq	#0,d5
.rg:	move.l	(a4)+,d0
	beq	.re
	move.l	(a4)+,d2
	cmp.l	#10,d0
	bhi	.ra
	bne.s	.r0
	bsr	bn_rgb
	move.l	a0,d0
	bra	.ra
.r0:	cmp.l	#9,d0
	bne.s	.r1
	clr.l	(a1)+			; 9: reserved, written here (register samples, probe records)
	move.l	d2,(a1)+
	move.l	d2,(a1)+
	add.l	d2,a2
	addq.w	#1,d5
	bra	.rg
.r1:	cmp.l	#2,d0
	bhi.s	.r3
	subq.l	#1,d0
	bsr	pf_view			; 1, 2: the view of buffer A, B
	move.l	a0,d0
	bra	.ra
.r3:	moveq	#0,d6			; 3, 4: chain buffer 0, 1 up to its end; 7, 8: its last BN_WTL bytes
	cmp.l	#7,d0
	blo.s	.r34
	moveq	#1,d6
	subq.l	#4,d0
.r34:	cmp.l	#4,d0
	beq.s	.r4
	move.l	#MAP_COP_CHAIN0,d0
	move.l	#MAP_COP_CHAIN0_SIZE,d2
	bra.s	.rc
.r4:	move.l	#MAP_COP_CHAIN1,d0
	move.l	#MAP_COP_CHAIN1_SIZE,d2
.rc:	bsr	bn_dchl			; d2 = the bytes up to the chain's end
	tst.l	d6
	beq.s	.ra
	cmp.l	#BN_WTL,d2
	bls.s	.ra
	add.l	d2,d0
	sub.l	#BN_WTL,d0
	move.l	#BN_WTL,d2
.ra:	move.l	d0,(a1)+
	move.l	d2,(a1)+
	addq.l	#3,d2
	and.w	#$fffc,d2
	move.l	a3,d6
	add.l	#BN_WSZ,d6
	sub.l	a2,d6			; room left
	cmp.l	d6,d2
	bls.s	.rl
	move.l	d6,d2
.rl:	move.l	d2,(a1)+
	move.l	d0,a0
	lsr.l	#2,d2
	bra.s	.cc
.cl:	move.l	(a0)+,(a2)+
.cc:	subq.l	#1,d2
	bpl.s	.cl
	addq.w	#1,d5
	bra	.rg
.re:	move.w	d5,44(a3)
	move.l	a2,d0
	sub.l	a3,d0
	move.l	d0,40(a3)
	lea	BN_WHDR+12(a3),a0	; 7 more register samples, 36 lines apart
	moveq	#7-1,d3
.s1:	moveq	#36-1,d1
.s2:	move.b	CUSTOM+$006,d0
.s3:	cmp.b	CUSTOM+$006,d0
	beq.s	.s3
	dbf	d1,.s2
	bsr	bn_wsmp
	dbf	d3,.s1
	addq.l	#1,bn_wn
.x:	movem.l	(sp)+,d0-d7/a0-a4
	rts

; a0 = a register sample (12 bytes): w DMACONR, w INTREQR, w INTENAR, w DMACONR again, l beam
; (V << 8 | H). Out a0 = the next one.
bn_wsmp:
	move.l	d0,-(sp)
	move.w	CUSTOM+$002,(a0)+
	move.w	CUSTOM+$01e,(a0)+
	move.w	CUSTOM+$01c,(a0)+
	move.w	CUSTOM+$002,(a0)+
	move.l	CUSTOM+$004,d0
	and.l	#$1ffff,d0
	move.l	d0,(a0)+
	move.l	(sp)+,d0
	rts

; K4 ring: a render starts (r_main.s r_plan: d6.w = target buffer, d7.l = tag). Preserves all.
bn_rgs:
	movem.l	d0-d1/a0-a1,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	bsr	bn_rgb
	move.l	a0,d0
	beq.s	.x
	move.l	(a0),d0
	addq.l	#1,(a0)
	and.l	#BN_RGN-1,d0
	lsl.l	#4,d0
	lea	8(a0,d0.l),a1
	move.l	d7,(a1)+
	move.l	bn_rgv,(a1)+
	clr.w	(a1)+
	move.w	MAP_R_VARS+RV_PID,(a1)+
	move.w	bn_run+2,d0
	lsl.w	#4,d0
	btst	#0,d6
	beq.s	.b
	addq.w	#1,d0
.b:	move.b	d0,(a1)+
	moveq	#0,d1
	cmp.w	#3,bn_rgf
	bne.s	.f
	moveq	#2,d1
.f:	move.b	d1,(a1)+
	clr.w	(a1)
.x:	clr.w	bn_rgf
	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d1/a0-a1
	rts

; K4 ring: a chain's end ran through (bn_bbc point 0, interrupts off): the entry with the id
; MAP_R_DONE among the last 4. Preserves all.
bn_rgc:
	movem.l	d0-d3/a0-a2,-(sp)
	bsr	bn_rgb
	move.l	a0,d0
	beq.s	.x
	move.l	a0,a2
	move.w	MAP_R_DONE,d1
	move.l	(a2),d0
	moveq	#4-1,d2
.l:	subq.l	#1,d0
	bmi.s	.x
	move.l	d0,d3
	and.l	#BN_RGN-1,d3
	lsl.l	#4,d3
	lea	8(a2,d3.l),a0
	cmp.w	10(a0),d1
	beq.s	.f
	dbf	d2,.l
	bra.s	.x
.f:	tst.w	8(a0)
	beq.s	.n
	bset	#4,13(a0)
	bra.s	.x
.n:	move.l	STATUS+ST_VBL,d3
	sub.l	4(a0),d3
	addq.l	#1,d3
	cmp.l	#$ffff,d3
	bls.s	.s
	move.l	#$ffff,d3
.s:	move.w	d3,8(a0)
	cmp.w	MAP_R_VARS+RV_PID,d1
	bne.s	.x
	move.l	MAP_R_VARS+RV_PLOG,d3
	beq.s	.x
	move.l	d3,a1
	move.w	RL_BLOCKS(a1),14(a0)
	cmp.w	#1,RL_SEGS(a1)
	bls.s	.x
	bset	#3,13(a0)
.x:	movem.l	(sp)+,d0-d3/a0-a2
	rts

; K4 ring flags, from r_main.s: all preserve everything, the condition codes too.
bn_rgl1:				; the pending render's late swap
	move.w	sr,-(sp)
	movem.l	d0-d1,-(sp)
	moveq	#4,d0
	move.l	MAP_R_VARS+RV_PTAG,d1
	bsr	bn_rgfl
	movem.l	(sp)+,d0-d1
	move.w	(sp)+,sr
	rts
bn_rgl2:				; the waiting render's late swap
	move.w	sr,-(sp)
	movem.l	d0-d1/a0,-(sp)
	move.l	MAP_R_VARS+RV_WLOG,d0
	beq.s	.x
	move.l	d0,a0
	move.l	RL_TAG(a0),d1
	moveq	#4,d0
	bsr	bn_rgfl
.x:	movem.l	(sp)+,d0-d1/a0
	move.w	(sp)+,sr
	rts
bn_rgo:					; after r_ovl_start: d0 <> 0: the pending chain started in the tick
	move.w	sr,-(sp)
	tst.w	d0
	beq.s	.x
	movem.l	d0-d1,-(sp)
	moveq	#1,d0
	move.l	MAP_R_VARS+RV_PTAG,d1
	bsr	bn_rgfl
	movem.l	(sp)+,d0-d1
.x:	move.w	(sp)+,sr
	rts
bn_rgfl:
	movem.l	d2-d4/a0-a1,-(sp)
	bsr	bn_rgb
	move.l	a0,d2
	beq.s	.x
	move.l	a0,a1
	move.l	(a1),d2
	moveq	#4-1,d3
.l:	subq.l	#1,d2
	bmi.s	.x
	move.l	d2,d4
	and.l	#BN_RGN-1,d4
	lsl.l	#4,d4
	lea	8(a1,d4.l),a0
	cmp.l	(a0),d1
	bne.s	.n
	or.b	d0,13(a0)
	bra.s	.x
.n:	dbf	d3,.l
.x:	movem.l	(sp)+,d2-d4/a0-a1
	rts

; a0 = the ring block in fast RAM (0: no dump area): l entries written, l free, the entries.
; Its count is cleared at the first call. Changes a0 and the flags only.
bn_rgb:	tst.l	bn_dbase
	beq.s	.n
	move.l	bn_dbase,a0
	add.l	#BN_RGO,a0
	tst.w	bn_rgi
	bne.s	.x
	move.w	#1,bn_rgi
	clr.l	(a0)
.x:	rts
.n:	sub.l	a0,a0
	rts

	ifd	BN_WTEST
; K4 test build (bench.py --dump-wtest TAG; never in a disk for the real machine): no render
; start in run 4 once a render with tag BN_WTEST or more has been planned. Out Z = 1: render.
bn_wtst:
	cmp.l	#3,bn_run
	bne.s	.go
	cmp.l	#BN_WTEST,MAP_R_VARS+RV_PTAG
	bhs.s	.no
.go:	cmp.w	d0,d0			; Z = 1
	rts
.no:	addq.l	#1,bn_wtc		; renders refused (never 0 after this: Z = 0)
	rts
bn_wtc:	dc.l	0
	endc

; results file (text part): per completed run DBB (CPU registers, busy events, per point
; calls,busy,max beam V.H,max busy beam V.H) and DBE (the first busy events tag:point:V.H),
; then DBS (dump slots used/available, saved, files, last save result).
bn_dtxt:
	movem.l	d0-d7/a0-a2,-(sp)
	lea	bn_bbt,a2
	moveq	#0,d7
.r:	cmp.w	bn_done,d7
	bhs	.s
	bsr	rpt_si
	dc.b	'DBB r=',0
	even
	move.l	d7,d0
	addq.l	#1,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' cacr=',0
	even
	move.l	116(a2),d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' pcr=',0
	even
	move.l	120(a2),d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' tc=',0
	even
	move.l	124(a2),d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' busyev=',0
	even
	move.l	48(a2),d0
	bsr	bn_d
	moveq	#0,d6
.p:	bsr	rpt_si
	dc.b	' p',0
	even
	move.l	d6,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'=',0
	even
	move.l	d6,d5
	lsl.l	#4,d5
	move.l	(a2,d5.l),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	',',0
	even
	move.l	4(a2,d5.l),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	',',0
	even
	move.l	8(a2,d5.l),d0
	bsr	bn_dbeam
	bsr	rpt_si
	dc.b	',',0
	even
	move.l	12(a2,d5.l),d0
	bsr	bn_dbeam
	addq.l	#1,d6
	cmp.l	#3,d6
	blo	.p
	bsr	bn_nl
	move.l	48(a2),d5
	cmp.l	#8,d5
	bls.s	.e0
	moveq	#8,d5
.e0:	tst.l	d5
	beq	.en
	bsr	rpt_si
	dc.b	'DBE r=',0
	even
	move.l	d7,d0
	addq.l	#1,d0
	bsr	bn_d
	moveq	#0,d6
.e:	bsr	rpt_si
	dc.b	' ',0
	even
	move.l	d6,d4
	lsl.l	#3,d4
	move.l	52(a2,d4.l),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	':',0
	even
	move.l	56(a2,d4.l),d0
	rol.l	#8,d0
	and.l	#$ff,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	':',0
	even
	move.l	56(a2,d4.l),d0
	and.l	#$1ffff,d0
	bsr	bn_dbeam
	addq.l	#1,d6
	cmp.l	d5,d6
	blo	.e
	bsr	bn_nl
.en:	lea	BN_BBRS(a2),a2
	addq.l	#1,d7
	bra	.r
.s:	bsr	rpt_si
	dc.b	'DBS slots=',0
	even
	move.l	bn_dn,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'/',0
	even
	moveq	#BN_DNS,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' saved=',0
	even
	move.l	bn_dsv,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' files=',0
	even
	moveq	#0,d0
	move.w	bn_dfiles,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' res=',0
	even
	move.l	bn_dres,d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	bn_nl
	movem.l	(sp)+,d0-d7/a0-a2
	rts

bn_dbeam:				; d0 = V << 8 | H: "V.H"
	move.l	d0,-(sp)
	lsr.l	#8,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'.',0
	even
	move.l	(sp),d0
	and.l	#$ff,d0
	bsr	bn_d
	move.l	(sp)+,d0
	rts
	endc

; ---------------------------------------------------------------- report helpers
bn_rinit:				; a0 = buffer: rpt to it
	move.l	a0,rpt_buf
	bsr	rpt_init
	move.l	rpt_ptr,bn_lstart
	rts
bn_nl:
	bsr	rpt_nl
	move.l	rpt_ptr,bn_lstart
	rts
bn_col:					; d0.w = column: spaces up to it
	movem.l	d0-d1,-(sp)
.l:	move.l	rpt_ptr,d1
	sub.l	bn_lstart,d1
	cmp.w	d0,d1
	bhs	.x
	bsr	rpt_sp
	bra	.l
.x:	movem.l	(sp)+,d0-d1
	rts
bn_d:					; d0 decimal, no padding
	move.l	d1,-(sp)
	moveq	#0,d1
	bsr	rpt_dec
	move.l	(sp)+,d1
	rts
bn_k:					; d0 CCK as "123k" (rounded)
	movem.l	d0-d1,-(sp)
	add.l	#500,d0
	divu.l	#1000,d0
	bsr	bn_d
	moveq	#'k',d0
	bsr	rpt_c
	movem.l	(sp)+,d0-d1
	rts
bn_vv:					; d0 = ver << 16 | rev: "40.68"
	move.l	d0,-(sp)
	swap	d0
	and.l	#$ffff,d0
	bsr	bn_d
	moveq	#'.',d0
	bsr	rpt_c
	move.l	(sp),d0
	and.l	#$ffff,d0
	bsr	bn_d
	move.l	(sp)+,d0
	rts
bn_div:					; d0 / d1 (0 if d1 = 0)
	tst.l	d1
	bne	.d
	moveq	#0,d0
	rts
.d:	divu.l	d1,d0
	rts
bn_mul100div:				; d0 * 100 / d1, rounded (0 if d1 = 0)
	movem.l	d1-d2,-(sp)
	tst.l	d1
	bne	.d
	moveq	#0,d0
	bra	.x
.d:	move.l	d1,d2
	moveq	#100,d1
	bsr	muldiv
.x:	movem.l	(sp)+,d1-d2
	rts

; a0 = histogram (words), d0.w = bins, d1.l = per mille -> d0.l = the bin at that rank
; (cumulative count >= ceil(n * p / 1000)), -1 if empty
bn_hpct:
	movem.l	d1-d5/a0,-(sp)
	move.w	d0,d5
	moveq	#0,d2			; n
	moveq	#0,d3
	move.l	a0,-(sp)
.n:	move.w	(a0)+,d3
	add.l	d3,d2
	subq.w	#1,d0
	bne	.n
	move.l	(sp)+,a0
	tst.l	d2
	bne	.ne
	moveq	#-1,d0
	bra	.x
.ne:	move.l	d2,d0
	mulu.l	d1,d0			; rank = max(1, ceil(n * p / 1000))
	add.l	#999,d0
	divu.l	#1000,d0
	bne	.r1
	moveq	#1,d0
.r1:	move.l	d0,d4
	moveq	#0,d2
	moveq	#0,d0
.c:	move.w	(a0)+,d3
	add.l	d3,d2
	cmp.l	d4,d2
	bhs	.x
	addq.l	#1,d0
	cmp.w	d5,d0
	blo	.c
	subq.l	#1,d0
.x:	movem.l	(sp)+,d1-d5/a0
	rts

; d0 = BRS_* -> a0 = name
bn_stname:
	lea	bn_st0(pc),a0
	tst.w	d0
	beq	.x
.l:	tst.b	(a0)+
	bne	.l
	subq.w	#1,d0
	bne	.l
.x:	rts
bn_st0:	dc.b	'-',0,'running',0,'done',0,'CRASHED',0,'STALLED',0,'TIME LIMIT',0
	even

; a5 = run record: scenario and mode names
bn_scname:
	lea	bn_sn0(pc),a0
	tst.w	BR_SCEN(a5)
	beq	.x
	lea	bn_sn1(pc),a0
.x:	rts
bn_sn0:	dc.b	'm1_stage1',0
bn_sn1:	dc.b	'duo1_stage1',0
bn_md0:	dc.b	'sequential',0
bn_md1:	dc.b	'overlap',0
	even
bn_mdname:
	lea	bn_md0(pc),a0
	cmp.w	#RMODE_OVERLAP,BR_MODE(a5)
	bne	.x
	lea	bn_md1(pc),a0
.x:	rts

; d0 = FE_* -> a0 = message
bn_fename:
	lea	bn_fe0(pc),a0
	cmp.l	#FE_MAX,d0
	bhi	.x
	tst.w	d0
	beq	.x
.l:	tst.b	(a0)+
	bne	.l
	subq.w	#1,d0
	bne	.l
.x:	rts
bn_fe0:	dc.b	'saved',0
	dc.b	'the disk is write-protected',0
	dc.b	'no disk in DF0',0
	dc.b	'a track of the disk could not be read',0
	dc.b	'this is not the benchmark disk',0
	dc.b	'the disk is not validated (insert it once in AmigaOS)',0
	dc.b	'the disk is full',0
	dc.b	'a track write failed its read-back check',0
	dc.b	'the root directory looks damaged',0
	dc.b	'RESULT99.TXT exists (delete some result files)',0
	dc.b	'the drive did not find track 0',0
	dc.b	'the drive did not answer (disk DMA timeout)',0
	dc.b	'the bitmap block is damaged',0
	dc.b	'the results are too large',0
	dc.b	'saving is turned off in this test build',0
	even

; ---------------------------------------------------------------- the file
; text part (BS_RPTA) + data part (BS_RPTB) -> BS_FILE, bn_flen
bn_file:
	movem.l	d0-d7/a0-a5,-(sp)
	lea	BS_RPTA,a0
	bsr	bn_rinit
	bsr	bn_text
	ifd	BN_DATA2
	lea	BS_RPTC,a0		; empty until run 3's lines
	bsr	bn_rinit
	endc
	lea	BS_RPTB,a0
	bsr	bn_rinit
	bsr	bn_data
	lea	BS_FILE,a1
	lea	BS_RPTA,a0
	bsr	.cat
	lea	BS_RPTB,a0
	bsr	.cat
	ifd	BN_DATA2
	lea	BS_RPTC,a0
	bsr	.cat
	endc
	sub.l	#BS_FILE,a1
	move.l	a1,bn_flen
	movem.l	(sp)+,d0-d7/a0-a5
	rts
.cat:	move.l	4(a0),d0
	lea	16(a0),a0
	bra	.ct
.cl:	move.b	(a0)+,(a1)+
.ct:	subq.l	#1,d0
	bpl	.cl
	rts

; machine lines (text and screen)
bn_sys:
	bsr	rpt_si
	dc.b	'SYS cpu 680',0
	even
	moveq	#0,d0
	move.w	cpu_type,d0
	moveq	#2,d1
	bsr	rpt_dec
	bsr	rpt_si
	dc.b	' fpu ',0
	even
	moveq	#0,d0
	move.b	cpu_fpu,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' mmu ',0
	even
	moveq	#0,d0
	move.b	cpu_mmu,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' pcr ',0
	even
	move.l	cpu_ent_pcr,d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' attn ',0
	even
	move.l	bn_attn,d0
	moveq	#4,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' exec ',0
	even
	move.l	bn_execver,d0
	bsr	bn_vv
	bsr	rpt_si
	dc.b	' kick ',0
	even
	move.l	bn_kick,d0
	bsr	bn_vv
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'SYS agnus ',0
	even
	moveq	#0,d0
	move.w	bn_agnus,d0
	moveq	#2,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' denise ',0
	even
	moveq	#0,d0
	move.w	bn_denise,d0
	moveq	#2,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' chip ',0
	even
	move.l	bn_maxloc,d0
	moveq	#10,d1
	lsr.l	d1,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'K fast ',0
	even
	bsr	bn_fastk
	bsr	bn_d
	bsr	rpt_si
	dc.b	'K font ',0
	even
	moveq	#0,d0
	move.b	bn_fsrc,d0
	bsr	bn_d
	bra	bn_nl

; CPU cache and MMU registers, text part only (bn_screen keeps bn_sys alone): "rom" = at cpu_detect,
; before cpu_setup (what the ROM left; the bootblock and fast_boot change only CACR: "boot cacr"), "hal" =
; after the HAL's cpu_setup (bench_cpuregs; FAST_MMU builds: its CACR read again after fast_mmu, the running
; value, bench_mmuregs). 68020/68030: CACR only; 68000/68010: nothing.
bn_mmul:
	move.w	cpu_type,d0
	cmp.w	#20,d0
	blo	.x
	cmp.w	#40,d0
	bhs	.m40
	bsr	rpt_si
	dc.b	'SYS cache boot cacr ',0
	even
	move.l	cpu_ent_cacr,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' hal cacr ',0
	even
	move.l	bn_hcacr,d0
	bsr	bn_h8
	bra	bn_nl
.m40:
	bsr	rpt_si
	dc.b	'SYS mmu rom tc ',0
	even
	move.l	cpu_ent_tc,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' itt0 ',0
	even
	move.l	cpu_ent_itt0,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' itt1 ',0
	even
	move.l	cpu_ent_itt1,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' dtt0 ',0
	even
	move.l	cpu_ent_dtt0,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' dtt1 ',0
	even
	move.l	cpu_ent_dtt1,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' urp ',0
	even
	move.l	bn_urp,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' srp ',0
	even
	move.l	bn_srp,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' boot cacr ',0
	even
	move.l	cpu_ent_cacr,d0
	bsr	bn_h8
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'SYS mmu hal cacr ',0
	even
	move.l	bn_hcacr,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' itt1 ',0
	even
	move.l	bn_hitt1,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' dtt1 ',0
	even
	move.l	bn_hdtt1,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' pcr ',0
	even
	move.l	bn_hpcr,d0
	bsr	bn_h8
	ifd	FASTPROF
	bsr	rpt_si
	dc.b	' fast cache ',$30+BN_FCACHE,0
	even
	endc
	ifd	FAST_MMU
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'SYS fmmu fimg ',0
	even
	move.l	bn_fimg,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' tc ',0
	even
	move.l	bn_htc,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' urp ',0
	even
	move.l	bn_hurp,d0
	bsr	bn_h8
	bsr	rpt_si
	dc.b	' srp ',0
	even
	move.l	bn_hsrp,d0
	bsr	bn_h8
	endc
	bra	bn_nl
.x:	rts
bn_h8:	moveq	#8,d1				; d0 as $ and 8 hex digits
	bra	rpt_hex

; d0 = fast RAM in KB (MEMF_FAST headers of exec's list)
bn_fastk:
	movem.l	d1-d2/a0,-(sp)
	moveq	#0,d0
	lea	bn_meml,a0
	cmp.l	#'MEML',(a0)
	bne	.x
	move.w	4(a0),d2
	cmp.w	#8,d2
	bls	.n
	moveq	#8,d2
.n:	addq.l	#8,a0
	bra	.t
.l:	btst	#2,3(a0)		; MEMF_FAST
	beq	.s
	move.l	8(a0),d1
	sub.l	4(a0),d1
	add.l	d1,d0
.s:	lea	12(a0),a0
.t:	dbf	d2,.l
	moveq	#10,d1
	lsr.l	d1,d0
.x:	movem.l	(sp)+,d1-d2/a0
	rts

; the text part
bn_text:
	bsr	rpt_si
	dc.b	'MUG SMASHERS AMIGA PORT - M2 BENCHMARK v',0
	even
	moveq	#BN_VERSION,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'  build ',0
	even
	move.l	#BN_BUILD,d0
	bsr	bn_d
	ifd	FASTPROF
	bsr	rpt_si
	dc.b	'  fast RAM profile, fast cache ',$30+BN_FCACHE,0
	even
	tst.l	STATUS+ST_FBASE
	bne	.bnfp
	bsr	rpt_si
	dc.b	', in chip RAM (no fast block)',0
	even
.bnfp:
	endc
	bsr	rpt_si
	dc.b	'  (docs/bench.md)',0
	even
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'Written after run ',0
	even
	moveq	#0,d0
	move.w	bn_done,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' of ',0
	even
	move.w	bn_nruns,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'. All figures measured on this machine; CCK = colour clocks (3.546895 MHz).',0
	even
	bsr	bn_nl
	bsr	bn_sys
	bsr	bn_mmul			; cache and MMU registers (text part only)
	ifd	BN_DUMP
	bsr	bn_dtxt			; dump disk: DBB, DBE, DBS lines
	bsr	bn_dtx4			; K4: DBH, DBP, DBW lines
	endc
	lea	bn_meml,a0		; exec's memory list
	cmp.l	#'MEML',(a0)
	bne	.nm
	move.w	4(a0),d2
	cmp.w	#8,d2
	bls	.m0
	moveq	#8,d2
.m0:	addq.l	#8,a0
	bra	.mt
.ml:	bsr	rpt_si
	dc.b	'MEM attr ',0
	even
	move.l	(a0)+,d0
	moveq	#4,d1
	bsr	rpt_hex
	bsr	rpt_sp
	move.l	(a0)+,d0
	moveq	#8,d1
	bsr	rpt_hex
	moveq	#'-',d0
	bsr	rpt_c
	move.l	(a0)+,d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	bn_nl
.mt:	dbf	d2,.ml
.nm:	moveq	#0,d6			; run
.run:	cmp.w	bn_nruns,d6
	bhs	.x
	move.l	d6,d0
	mulu	#BR_SIZE,d0
	add.l	#BN_RECADDR,d0
	move.l	d0,a5
	bsr	bn_nl
	bsr	bn_runtext
	addq.l	#1,d6
	bra	.run
.x:
	ifd	C1R
	bsr	bn_nl
	bsr	bn_c1r
	ifd	C1RP
	bsr	bn_c1x
	endc
	endc
	rts
	ifd	C1RP
; (C1RP, session 17's R0) the blocks r_c1x and r_c1xv of r_main.s. A line per used kind (line = 3 x slot + kind; kinds:
; 0 beside the chain and 34,816 CCK or longer, 1 beside and shorter, 2 alone): n, total CCK, the six parts (head,
; spr_snap, r_alloc, r_pal, pf_snap's copies, pf_snap's rest), blocks parsed (sum, max), SM_UPMAX (sum, max). Then
; r_pal2 per used slot: n, total, max, min.
bn_c1x:	movem.l	d6/a5,-(sp)
	lea	r_c1x,a5
	moveq	#0,d6
.ln:	tst.l	(a5)
	bne.s	.pr
	lea	C1X_KS(a5),a5
	bra.s	.nx
.pr:	bsr	rpt_si
	dc.b	'C1X line ',0
	even
	move.l	d6,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	':',0
	even
	move.l	d6,-(sp)
	move.w	#C1X_NV-1,d6
.v:	bsr	rpt_sp
	move.l	(a5)+,d0
	bsr	bn_d
	dbra	d6,.v
	move.l	(sp)+,d6
	bsr	bn_nl
.nx:	addq.l	#1,d6
	cmp.w	#3*C1R_NS,d6
	blo	.ln
	lea	r_c1xv,a5
	moveq	#0,d6
.sv:	tst.l	(a5)
	bne.s	.pv
	lea	16(a5),a5
	bra.s	.nv
.pv:	bsr	rpt_si
	dc.b	'C1V slot ',0
	even
	move.l	d6,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	':',0
	even
	move.l	d6,-(sp)
	move.w	#4-1,d6
.w:	bsr	rpt_sp
	move.l	(a5)+,d0
	bsr	bn_d
	dbra	d6,.w
	move.l	(sp)+,d6
	bsr	bn_nl
.nv:	addq.l	#1,d6
	cmp.w	#C1R_NS,d6
	blo	.sv
	movem.l	(sp)+,d6/a5
	rts
	endc
	ifd	C1R
; (C1R, the measuring bench) the block r_c1r of r_main.s: per slot (one per r_init call) the chances of a start
; at a chain's START, then the snapshots beside the chain and alone: n, total CCK, max, a histogram of CCK/2048.
bn_c1r:	movem.l	d6/a5,-(sp)
	lea	r_c1r,a5
	moveq	#0,d6
.sl:	bsr	rpt_si
	dc.b	'C1R slot ',0
	even
	move.l	d6,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	': chances ',0
	even
	move.l	(a5)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', vertb pending ',0
	even
	move.l	(a5)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', strict yes ',0
	even
	move.l	(a5)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', fit ',0
	even
	move.l	(a5)+,d0
	bsr	bn_d
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'  beside',0
	even
	bsr	.kind
	bsr	rpt_si
	dc.b	'  alone ',0
	even
	bsr	.kind
	addq.l	#1,d6
	cmp.w	#C1R_NS,d6
	blo	.sl
	movem.l	(sp)+,d6/a5
	rts
.kind:	bsr	rpt_si
	dc.b	' n ',0
	even
	move.l	(a5)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' total ',0
	even
	move.l	(a5)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' max ',0
	even
	move.l	(a5)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' /2048:',0
	even
	move.l	d6,-(sp)
	move.w	#C1R_NB-1,d6
.kb:	bsr	rpt_sp
	moveq	#0,d0
	move.w	(a5)+,d0
	bsr	bn_d
	dbra	d6,.kb
	move.l	(sp)+,d6
	bra	bn_nl
	endc

; a5 = run record, d6 = index
bn_runtext:
	bsr	rpt_si
	dc.b	'RUN ',0
	even
	move.l	d6,d0
	addq.l	#1,d0
	bsr	bn_d
	bsr	rpt_sp
	bsr	bn_scname
	bsr	rpt_s
	bsr	rpt_si
	dc.b	', ',0
	even
	bsr	bn_mdname
	bsr	rpt_s
	bsr	rpt_si
	dc.b	', window vbl ',0
	even
	move.l	BR_FROM(a5),d0
	bsr	bn_d
	moveq	#'-',d0
	bsr	rpt_c
	move.l	BR_TO(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	': ',0
	even
	move.w	BR_STATUS(a5),d0
	bsr	bn_stname
	bsr	rpt_s
	bsr	bn_nl
	cmp.w	#BRS_RUN,BR_STATUS(a5)
	bls	.x
	; display
	bsr	rpt_si
	dc.b	'  display    ',0
	even
	move.l	BR_COMMITS(a5),d0
	mulu.l	#5000,d0
	move.l	BR_FRAMES(a5),d1
	bsr	bn_div
	moveq	#0,d1
	bsr	rpt_fix2
	bsr	rpt_si
	dc.b	' renders/s (p50 ',0
	even
	lea	BR_H_PER(a5),a0
	move.w	#128,d0
	move.l	#500,d1
	bsr	bn_hpct
	bsr	bn_rate
	bsr	rpt_si
	dc.b	', p5 ',0
	even
	lea	BR_H_PER(a5),a0
	move.w	#128,d0
	move.l	#950,d1
	bsr	bn_hpct
	bsr	bn_rate
	bsr	rpt_si
	dc.b	'), ',0
	even
	move.l	BR_FRAMES(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' frames, ',0
	even
	move.l	BR_COMMITS(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' changes',0
	even
	bsr	bn_nl
	; latency
	bsr	rpt_si
	dc.b	'  latency    snapshot to screen p50 ',0
	even
	lea	BR_H_LAT(a5),a0
	moveq	#64,d0
	move.l	#500,d1
	bsr	bn_hpct
	bsr	bn_d
	bsr	rpt_si
	dc.b	' frames, mean ',0
	even
	move.l	BR_LATSUM(a5),d0
	move.l	BR_NLAT(a5),d1
	bsr	bn_mul100div
	moveq	#0,d1
	bsr	rpt_fix2
	bsr	rpt_si
	dc.b	' (',0
	even
	move.l	BR_NLAT(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' renders)',0
	even
	bsr	bn_nl
	; front end
	bsr	rpt_si
	dc.b	'  front end  per render mean ',0
	even
	move.l	BR_FESUM(a5),d0
	move.l	BR_NREND(a5),d1
	bsr	bn_div
	bsr	bn_k
	lea	BR_H_FE(a5),a2
	moveq	#12,d3
	bsr	bn_p50p95
	bsr	rpt_si
	dc.b	' max ',0
	even
	move.l	BR_FEMAX(a5),d0
	bsr	bn_k
	bsr	rpt_si
	dc.b	' CCK (',0
	even
	move.l	BR_NREND(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' renders)',0
	even
	bsr	bn_nl
	; blitter, blocks
	bsr	rpt_si
	dc.b	'  blitter    per render mean ',0
	even
	move.l	BR_BLTSUM(a5),d0
	move.l	BR_NREND(a5),d1
	bsr	bn_div
	bsr	bn_k
	bsr	rpt_si
	dc.b	' max ',0
	even
	move.l	BR_BLTMAX(a5),d0
	bsr	bn_k
	bsr	rpt_si
	dc.b	' CCK; blocks mean ',0
	even
	move.l	BR_BLKSUM(a5),d0
	move.l	BR_NREND(a5),d1
	bsr	bn_div
	bsr	bn_d
	bsr	rpt_si
	dc.b	' max ',0
	even
	move.l	BR_BLKMAX(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'; per frame ',0
	even
	move.l	BR_BLTFSUM(a5),d0
	move.l	BR_FRAMES(a5),d1
	mulu.l	#CCK_FRAME,d1
	bsr	bn_mul100div
	bsr	bn_d
	bsr	rpt_si
	dc.b	' %',0
	even
	bsr	bn_nl
	; cpu per frame
	bsr	rpt_si
	dc.b	'  cpu        VERTB handler + ticks per frame p50 ',0
	even
	lea	BR_H_CPU(a5),a0
	move.w	#128,d0
	move.l	#500,d1
	bsr	bn_hpct
	bsr	bn_d
	bsr	rpt_si
	dc.b	' %, mean ',0
	even
	move.l	BR_CPUSUM(a5),d0
	move.l	BR_NCPU(a5),d1
	mulu.l	#CCK_FRAME,d1
	bsr	bn_mul100div
	bsr	bn_d
	bsr	rpt_si
	dc.b	' %',0
	even
	bsr	bn_nl
	; logic
	bsr	rpt_si
	dc.b	'  logic      per tick mean ',0
	even
	move.l	BR_TSUM(a5),d0
	move.l	BR_NTICK(a5),d1
	bsr	bn_div
	bsr	bn_k
	lea	BR_H_TICK(a5),a2
	moveq	#11,d3
	bsr	bn_p50p95
	bsr	rpt_si
	dc.b	' max ',0
	even
	move.l	BR_TMAX(a5),d0
	bsr	bn_k
	bsr	rpt_si
	dc.b	' CCK, ',0
	even
	move.l	BR_NTICK(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' ticks, total ',0
	even
	move.l	BR_TSUM(a5),d0
	bsr	bn_d
	bsr	bn_nl
	; counters
	bsr	rpt_si
	dc.b	'  counters   overruns ',0
	even
	move.l	BR_W+0*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', amiga-only ',0
	even
	move.l	BR_W+1*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', renderer ',0
	even
	move.l	BR_W+2*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', deadline ',0
	even
	move.l	BR_W+3*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', late swaps ',0
	even
	move.l	BR_W+4*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', decmiss ',0
	even
	move.l	BR_W+9*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', unexpected irq ',0
	even
	move.l	BR_E+19*4(a5),d0
	bsr	bn_d
	bsr	bn_nl
	; replay, boot
	bsr	rpt_si
	dc.b	'  replay     breakpoints ',0
	even
	move.l	BR_E+24*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', misses ',0
	even
	move.l	BR_E+25*4(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	', sync lost ',0
	even
	move.l	BR_E+0*4(a5),d0
	bne	.sl
	bsr	rpt_si
	dc.b	'never',0
	even
	bra	.sd
.sl:	bsr	rpt_si
	dc.b	'at vbl ',0
	even
	subq.l	#1,d0
	bsr	bn_d
.sd:	bsr	rpt_si
	dc.b	'; start ',0
	even
	move.l	BR_WF0(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' frames to the window; image ',0
	even
	btst	#0,BR_FLAGS+1(a5)
	bne	.ic
	bsr	rpt_si
	dc.b	'unchanged',0
	even
	bra	.id
.ic:	bsr	rpt_si
	dc.b	'CHANGED',0
	even
.id:	bsr	bn_nl
	cmp.w	#BRS_CRASH,BR_STATUS(a5)
	bne	.x
	bsr	rpt_si
	dc.b	'  crash      vector ',0
	even
	move.l	BR_CR(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' pc ',0
	even
	move.l	BR_CR+4(a5),d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' sr ',0
	even
	move.l	BR_CR+8(a5),d0
	moveq	#4,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' address ',0
	even
	move.l	BR_CR+12(a5),d0
	moveq	#8,d1
	bsr	rpt_hex
	bsr	rpt_si
	dc.b	' vbl ',0
	even
	move.l	BR_CR+16(a5),d0
	bsr	bn_d
	bsr	bn_nl
.x:	rts

; d0 = period bin (frames) -> "x.xx" renders per second (50 / period), "-" if none
bn_rate:
	tst.l	d0
	bgt	.r
	moveq	#'-',d0
	bra	rpt_c
.r:	move.l	d0,d1
	move.l	#5000,d0
	bsr	bn_div
	moveq	#0,d1
	bra	rpt_fix2

; a2 = histogram (256 or 128 bins, from its offset), d3 = bin shift: " p50 x p95 y"
bn_p50p95:
	moveq	#0,d4
	move.w	#256,d4
	cmp.w	#11,d3
	bne	.n
	move.w	#128,d4
.n:	bsr	rpt_si
	dc.b	' p50 ',0
	even
	move.l	a2,a0
	move.w	d4,d0
	move.l	#500,d1
	bsr	bn_hpct
	bsr	.v
	bsr	rpt_si
	dc.b	' p95 ',0
	even
	move.l	a2,a0
	move.w	d4,d0
	move.l	#950,d1
	bsr	bn_hpct
.v:	tst.l	d0
	bpl	.k
	moveq	#'-',d0
	bra	rpt_c
.k:	lsl.l	d3,d0			; bin centre
	moveq	#1,d1
	lsl.l	d3,d1
	lsr.l	#1,d1
	add.l	d1,d0
	bra	bn_k

; ---------------------------------------------------------------- the data part
; Lines tools/build/bench.py parses: '#MUGBENCH-DATA 1', 'M key=value...', 'MEM...',
; 'R<n> key=value...' (all 80 longs of the run record, names bn_keys), 'H<n> name w=<bin
; width> at=<first bin> c=<counts...>', '#END n=<bytes before #END> sum=<their byte sum>'.
; Chip profile, once per file behind the last run: 'IK n=<kinds> v=<void bits> c=<CCK per kind>' (bn_ikline).
bn_data:
	bsr	rpt_si
	dc.b	'#MUGBENCH-DATA 1 build=',0
	even
	move.l	#BN_BUILD,d0
	bsr	bn_d
	ifd	FASTPROF
	bsr	rpt_si
	dc.b	' fbase=',0
	even
	move.l	STATUS+ST_FBASE,d0
	bsr	bn_d
	endc
	bsr	rpt_si
	dc.b	' version=',0
	even
	moveq	#BN_VERSION,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' runs=',0
	even
	moveq	#0,d0
	move.w	bn_nruns,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' done=',0
	even
	move.w	bn_done,d0
	bsr	bn_d
	bsr	bn_nl
	; machine
	lea	bn_mkeys(pc),a2
	lea	bn_mvals(pc),a3
	moveq	#'M',d0
	bsr	rpt_c
.mk:	tst.b	(a2)
	beq	.mkd
	move.l	(a3)+,a0
	moveq	#0,d0
	move.w	(a3)+,d1		; size 1, 2, 4
	cmp.w	#1,d1
	bne	.m2
	move.b	(a0),d0
	bra	.m4
.m2:	cmp.w	#2,d1
	bne	.m3
	move.w	(a0),d0
	bra	.m4
.m3:	move.l	(a0),d0
.m4:	bsr	bn_kv
	bra	.mk
.mkd:	bsr	rpt_si
	dc.b	' fastk=',0
	even
	bsr	bn_fastk
	bsr	bn_d
	bsr	bn_nl
	lea	bn_meml,a3		; memory list
	cmp.l	#'MEML',(a3)
	bne	.mmd
	move.w	4(a3),d2
	cmp.w	#8,d2
	bls	.mm0
	moveq	#8,d2
.mm0:	addq.l	#8,a3
	bra	.mmt
.mm:	bsr	rpt_si
	dc.b	'MEM attr=',0
	even
	move.l	(a3)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' lower=',0
	even
	move.l	(a3)+,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' upper=',0
	even
	move.l	(a3)+,d0
	bsr	bn_d
	bsr	bn_nl
.mmt:	dbf	d2,.mm
.mmd:	; runs
	moveq	#0,d6
.run:	cmp.w	bn_nruns,d6
	bhs	.end
	ifd	BN_DATA2
	cmp.w	#2,d6			; run 3: the second data buffer
	bne.s	.b2
	move.l	a0,-(sp)
	lea	BS_RPTC,a0
	bsr	bn_rinit
	move.l	(sp)+,a0
.b2:
	endc
	move.l	d6,d0
	mulu	#BR_SIZE,d0
	add.l	#BN_RECADDR,d0
	move.l	d0,a5
	bsr	.rn
	bsr	rpt_si
	dc.b	' status=',0
	even
	moveq	#0,d0
	move.w	BR_STATUS(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' scen=',0
	even
	move.w	BR_SCEN(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' mode=',0
	even
	move.w	BR_MODE(a5),d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' flags=',0
	even
	move.w	BR_FLAGS(a5),d0
	bsr	bn_d
	bsr	bn_nl
	lea	bn_keys(pc),a2		; the 80 longs, 8 per line
	lea	BR_L(a5),a3
	moveq	#0,d5
.kl:	cmp.w	#BN_NL,d5
	bhs	.kd
	move.w	d5,d0
	and.w	#7,d0
	bne	.k1
	tst.w	d5
	beq	.k0
	bsr	bn_nl
.k0:	bsr	.rn
.k1:	move.l	(a3)+,d0
	bsr	bn_kv
	addq.w	#1,d5
	bra	.kl
.kd:	bsr	bn_nl
	lea	bn_hdesc(pc),a4		; histograms
.hl:	move.w	(a4)+,d0
	bmi	.hd
	lea	(a5,d0.w),a3		; bins
	move.w	(a4)+,d4		; count
	move.w	(a4)+,d3		; shift
	moveq	#'H',d0
	bsr	rpt_c
	move.l	d6,d0
	addq.l	#1,d0
	bsr	bn_d
	bsr	rpt_sp
	move.l	a4,a0
	bsr	rpt_s
	addq.l	#6,a4			; 6-byte name field
	bsr	rpt_si
	dc.b	' w=',0
	even
	moveq	#1,d0
	lsl.l	d3,d0
	bsr	bn_d
	moveq	#0,d1			; first and last nonzero bin
	moveq	#-1,d2
	moveq	#0,d0
.h1:	tst.w	(a3,d0.w*2)
	beq	.h2
	tst.l	d2
	bpl	.h3
	move.l	d0,d1
.h3:	move.l	d0,d2
.h2:	addq.w	#1,d0
	cmp.w	d4,d0
	blo	.h1
	bsr	rpt_si
	dc.b	' at=',0
	even
	move.l	d1,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' c=',0
	even
	tst.l	d2
	bmi	.h6
.h4:	moveq	#0,d0
	move.w	(a3,d1.w*2),d0
	bsr	bn_d
	cmp.l	d2,d1
	beq	.h6
	moveq	#',',d0
	bsr	rpt_c
	addq.l	#1,d1
	bra	.h4
.h6:	bsr	bn_nl
	bra	.hl
.hd:	addq.l	#1,d6
	bra	.run
.end:
	ifd	BN_IK
	bsr	bn_ikline		; record 3, one line
	endc
	; '#END' with the byte count and sum of everything before it
	move.l	rpt_buf,a0
	move.l	4(a0),d1		; bytes so far
	lea	16(a0),a0
	moveq	#0,d2
	moveq	#0,d0
	move.l	d1,d3
	bra	.st
.sl:	move.b	(a0)+,d0
	add.l	d0,d2
.st:	subq.l	#1,d3
	bpl	.sl
	ifd	BN_DATA2			; in BS_RPTC: BS_RPTB's bytes as well
	move.l	rpt_buf,a0
	cmp.l	#BS_RPTB,a0
	beq.s	.c2x
	lea	BS_RPTB,a0
	move.l	4(a0),d3
	add.l	d3,d1
	lea	16(a0),a0
	bra.s	.c2t
.c2l:	move.b	(a0)+,d0
	add.l	d0,d2
.c2t:	subq.l	#1,d3
	bpl.s	.c2l
.c2x:
	endc
	bsr	rpt_si
	dc.b	'#END n=',0
	even
	move.l	d1,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' sum=',0
	even
	move.l	d2,d0
	bsr	bn_d
	bra	bn_nl
.rn:	moveq	#'R',d0			; "R<n>"
	bsr	rpt_c
	move.l	d6,d0
	addq.l	#1,d0
	bra	bn_d

; a2 = key list (advanced past one name), d0 = value: " key=value"
bn_kv:
	move.l	d0,-(sp)
	bsr	rpt_sp
	move.l	a2,a0
	bsr	rpt_s
.e:	tst.b	(a2)+
	bne	.e
	moveq	#'=',d0
	bsr	rpt_c
	move.l	(sp)+,d0
	bra	bn_d

bn_mkeys:	dc.b	'attn',0,'maxchip',0,'exec',0,'kick',0,'cpu',0,'fpu',0,'mmu',0,'pcr',0
	dc.b	'cacr',0,'agnus',0,'denise',0,'font',0,'imgsum',0,'saves',0,'tracks_w',0
	dc.b	'wretry',0,'lastsave',0
	dc.b	'fcache',0,'tc',0,'itt0',0,'itt1',0,'dtt0',0,'dtt1',0,'urp',0,'srp',0,'mmuok',0
	dc.b	'bcacr',0,'hcacr',0,'hitt1',0,'hdtt1',0,'hpcr',0,0
	even
bn_mvals:	; address.l, size.w
	dc.l	bn_attn
	dc.w	4
	dc.l	bn_maxloc
	dc.w	4
	dc.l	bn_execver
	dc.w	4
	dc.l	bn_kick
	dc.w	4
	dc.l	cpu_type
	dc.w	2
	dc.l	cpu_fpu
	dc.w	1
	dc.l	cpu_mmu
	dc.w	1
	dc.l	cpu_ent_pcr
	dc.w	4
	dc.l	cpu_set_cacr
	dc.w	4
	dc.l	bn_agnus
	dc.w	2
	dc.l	bn_denise
	dc.w	2
	dc.l	bn_fsrc
	dc.w	1
	dc.l	bn_imgsum
	dc.w	4
	dc.l	bn_saves
	dc.w	2
	dc.l	bn_tracks_w
	dc.w	4
	dc.l	bn_wretry
	dc.w	4
	dc.l	bn_saveres
	dc.w	4
	dc.l	bn_fcache
	dc.w	1
	dc.l	cpu_ent_tc
	dc.w	4
	dc.l	cpu_ent_itt0
	dc.w	4
	dc.l	cpu_ent_itt1
	dc.w	4
	dc.l	cpu_ent_dtt0
	dc.w	4
	dc.l	cpu_ent_dtt1
	dc.w	4
	dc.l	bn_urp
	dc.w	4
	dc.l	bn_srp
	dc.w	4
	dc.l	bn_mmuok
	dc.w	1
	dc.l	cpu_ent_cacr
	dc.w	4
	dc.l	bn_hcacr
	dc.w	4
	dc.l	bn_hitt1
	dc.w	4
	dc.l	bn_hdtt1
	dc.w	4
	dc.l	bn_hpcr
	dc.w	4

bn_keys:	; names of the 80 longs of a run record (BR_L), in order
	dc.b	'from',0,'to',0,'frames',0,'commits',0,'ncpu',0,'cpusum',0,'bltfsum',0,'nrend',0
	dc.b	'fesum',0,'femax',0,'bltsum',0,'bltmax',0,'blksum',0,'blkmax',0,'nlat',0,'latsum',0
	dc.b	'tacc',0,'tmiss',0,'nticks',0,'tsum',0,'tmax',0,'ntpert',0,'tsump',0,'tfirst',0
	dc.b	'tlast',0,'runframes',0
	dc.b	'w_ovr',0,'w_aovr',0,'w_rovr',0,'w_dead',0,'w_late',0,'w_rovl',0,'w_long',0
	dc.b	'w_seg',0,'w_bqerr',0,'w_decmiss',0,'w_modemiss',0,'w_unexp',0,'w_rstart',0
	dc.b	'w_rdone',0,'w_ticks',0,'w_frames',0,'w_snapvb',0,'w_snapte',0,'w_irqbp',0
	dc.b	'w_irqmiss',0
	dc.b	'irqfail',0,'irqn',0,'clkback',0,'clkbackmax',0,'bootfr',0,'e_frames',0,'e_vbl',0
	dc.b	'e_ticks',0,'caln',0,'calmin',0,'calmax',0,'calsum',0,'halmax',0,'bodymax',0
	dc.b	'ownmax',0,'rt_femax',0,'rt_bltmax',0,'rmode',0,'debt',0,'e_unexp',0,'e_ovr',0
	dc.b	'e_aovr',0,'e_rovr',0,'e_decmiss',0,'e_irqbp',0,'e_irqmiss',0
	dc.b	'cr_vec',0,'cr_pc',0,'cr_sr',0,'cr_addr',0,'cr_vbl',0,'cr_fmt',0,'wframe0',0
	dc.b	'reason',0
	dc.b	'w_tmissc',0,'w_tdec',0,'w_tsnap',0,'w_tgroup',0,'w_tplan',0,'w_tcache',0,'w_tmcomp',0
	dc.b	'w_tem23',0,'w_tem5',0,'w_omissc',0
	dc.b	'dc_reps',0,'dc_bodies',0,'dc_flags',0,'dc_regb_min',0,'dc_regb_sum',0,'dc_regd_min',0
	dc.b	'dc_regd_sum',0,'dc_memb_min',0,'dc_memb_sum',0,'dc_memd_min',0,'dc_memd_sum',0
	dc.b	'dc_bigb_min',0,'dc_bigb_sum',0,'dc_bigd_min',0,'dc_bigd_sum',0
	even
bn_hdesc:	; offset, bins, shift, name (6 bytes); -1 ends
	dc.w	BR_H_PER,128,0
	dc.b	'per',0,0,0
	dc.w	BR_H_LAT,64,0
	dc.b	'lat',0,0,0
	dc.w	BR_H_FE,256,12
	dc.b	'fe',0,0,0,0
	dc.w	BR_H_BLT,256,12
	dc.b	'blt',0,0,0
	dc.w	BR_H_BLK,256,1
	dc.b	'blk',0,0,0
	dc.w	BR_H_TICK,128,11
	dc.b	'tick',0,0
	dc.w	BR_H_CPU,128,0
	dc.b	'cpu',0,0,0
	dc.w	-1

; ---------------------------------------------------------------- the screen
; d0 = 0: before saving, 1: after
bn_screen:
	movem.l	d0-d7/a0-a5,-(sp)
	move.l	d0,d7
	lea	BS_RPTS,a0
	bsr	bn_rinit
	bsr	rpt_si
	dc.b	'MUG SMASHERS AMIGA PORT - M2 BENCHMARK v',0
	even
	moveq	#BN_VERSION,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	'   build ',0
	even
	move.l	#BN_BUILD,d0
	bsr	bn_d
	bsr	bn_nl
	; the profile, on a line of its own (the title line has no room for the fast text; the
	; text part has it on its first line, bn_text: that line is unchanged)
	ifd	FASTPROF
	bsr	rpt_si
	dc.b	'  fast RAM profile, fast cache ',$30+BN_FCACHE,0
	even
	tst.l	STATUS+ST_FBASE
	bne	.prf
	bsr	rpt_si
	dc.b	', in chip RAM (no fast block)',0
	even
.prf:
	else
	bsr	rpt_si
	dc.b	'  chip RAM profile',0
	even
	endc
	bsr	bn_nl
	bsr	bn_sys
	bsr	bn_nl
	bsr	rpt_si
	dc.b	'RUN SCENARIO     MODE        STATUS      RENDERS/S    P50    P5  FRONT END  TICK',0
	even
	bsr	bn_nl
	moveq	#0,d6
.run:	cmp.w	bn_nruns,d6
	bhs	.re
	move.l	d6,d0
	mulu	#BR_SIZE,d0
	add.l	#BN_RECADDR,d0
	move.l	d0,a5
	moveq	#' ',d0
	bsr	rpt_c
	move.l	d6,d0
	addq.l	#1,d0
	bsr	bn_d
	moveq	#4,d0
	bsr	bn_col
	bsr	bn_scname
	bsr	rpt_s
	moveq	#17,d0
	bsr	bn_col
	bsr	bn_mdname
	bsr	rpt_s
	moveq	#29,d0
	bsr	bn_col
	move.w	BR_STATUS(a5),d0
	bsr	bn_stname
	bsr	rpt_s
	cmp.w	#BRS_RUN,BR_STATUS(a5)
	bls	.rn
	moveq	#42,d0
	bsr	bn_col
	move.l	BR_COMMITS(a5),d0
	mulu.l	#5000,d0
	move.l	BR_FRAMES(a5),d1
	bsr	bn_div
	moveq	#8,d1
	bsr	rpt_fix2
	moveq	#54,d0
	bsr	bn_col
	lea	BR_H_PER(a5),a0
	move.w	#128,d0
	move.l	#500,d1
	bsr	bn_hpct
	bsr	bn_rate
	moveq	#61,d0
	bsr	bn_col
	lea	BR_H_PER(a5),a0
	move.w	#128,d0
	move.l	#950,d1
	bsr	bn_hpct
	bsr	bn_rate
	moveq	#68,d0
	bsr	bn_col
	move.l	BR_FESUM(a5),d0
	move.l	BR_NREND(a5),d1
	bsr	bn_div
	bsr	bn_k
	moveq	#75,d0
	bsr	bn_col
	move.l	BR_TSUM(a5),d0
	move.l	BR_NTICK(a5),d1
	bsr	bn_div
	bsr	bn_k
.rn:	bsr	bn_nl
	addq.l	#1,d6
	bra	.run
.re:	bsr	bn_nl
	tst.l	d7
	bne	.after
	bsr	rpt_si
	dc.b	'Saving the results on this disk (DF0). Do not remove it.',0
	even
	bsr	bn_nl
	bra	.draw
.after:	move.l	bn_saveres,d0
	bne	.err
	bsr	rpt_si
	dc.b	'Saved: RESULT',0
	even
	moveq	#0,d0
	move.w	bn_savenn,d0
	divu	#10,d0
	add.b	#'0',d0
	bsr	rpt_c
	swap	d0
	add.b	#'0',d0
	bsr	rpt_c
	bsr	rpt_si
	dc.b	'.TXT on this disk now holds the runs so far.',0
	even
	bra	.nx
.err:	move.l	d0,-(sp)
	bsr	rpt_si
	dc.b	'NOT SAVED: ',0
	even
	move.l	(sp)+,d0
	move.l	d0,-(sp)
	bsr	bn_fename
	bsr	rpt_s
	move.l	(sp)+,d0
	cmp.l	#FE_READ,d0
	beq	.trk
	cmp.l	#FE_WRITE,d0
	bne	.nx
.trk:	bsr	rpt_si
	dc.b	' (track ',0
	even
	moveq	#0,d0
	move.w	ff_errtrk,d0
	bsr	bn_d
	moveq	#')',d0
	bsr	rpt_c
.nx:	bsr	bn_nl
	move.w	bn_done,d0
	cmp.w	bn_nruns,d0
	bhs	.fin
	bsr	rpt_si
	dc.b	'The next run starts in a few seconds.',0
	even
	bsr	bn_nl
	bra	.draw
.fin:	bsr	rpt_si
	dc.b	'All runs done. You can switch off now.',0
	even
	bsr	bn_nl
	tst.l	bn_saveres
	bne	.fin2
	bsr	rpt_si
	dc.b	'Copy the RESULTnn.TXT file off this disk with AmigaOS (docs/bench.md).',0
	even
	bsr	bn_nl
	bra	.draw
.fin2:	bsr	rpt_si
	dc.b	'The results are not on the disk: please photograph this screen.',0
	even
	bsr	bn_nl
.draw:	bsr	bn_scr_draw
	movem.l	(sp)+,d0-d7/a0-a5
	rts

; ============================================================================ includes
	cnop	0,4
	include	"src/bench/mfm.s"
	cnop	0,4
	include	"src/bench/ffs.s"
	cnop	0,4
	include	"src/hwtest/text.s"
	cnop	0,4

	ifd	BN_IK
; ============================================================================ item 69, record 3: the instruction kinds
; From bn_dcal, behind record 2 (the same state: interrupts off, copper off, blitter idle, no DMACON write).
; One instruction kind per loop: 8 bodies of k times the kind's instruction and a dbf, 64 passes (DC_N = 512
; bodies), timed by bn_dc1 in the blank lines only, IK_K times (one measure per frame). BR_IK: l repetitions,
; l void bits (bit n: kind n left the blank lines at least once), then minimum and sum (CCK) per kind, in the
; order of bn_iktab. The record has no names and is not printed per run (the report buffer has no room: rpt_c
; cuts silently at RPT_MAX): bn_ikline prints one positional line per file; k per kind and the order are
; tools/build/bench.py IK_KINDS. Chip profile only (FASTPROF: nothing of record 3 is assembled).
; A 68020 caches instruction longs by address bits 7-2. Every loop starts at a multiple of 256 and is at most
; 120 bytes long, and bn_dcnow, bn_dc1 lie at offsets 120-255 of their block: the timed code never evicts the
; loop it times. The driver's loop lies in the first 120 bytes of a block too: it can only evict a kind loop,
; which bn_dc1's first, untimed pass loads again. k is the most that 120 bytes hold, lowered until the kind's
; time in PUAE x 4 (kinds PUAE charges 2.1-3.2 clocks an instruction: a real 68020 takes 2 to 8) or x 2 (the
; others) stays under 10,500 CCK of the blank lines' 11,350 (mulu 1, rdl wrl rdw 4, mm 2; the figures are
; in build/perf/i4s3/f2_note.md). The loops trash d0, d1, d4, d7, a1; a5 -> a data long in the run record
; (chip RAM in both profiles), a0 -> a second one.
	cnop	0,256
bn_ikal:
	bsr	bn_ikinit
.rep:	lea	bn_iktab(pc),a4
	lea	BR_IK+8-BR_IKS(a5),a3
	moveq	#0,d5			; kind number
.kind:	move.l	(a4)+,a2		; the loop
	moveq	#DC_N/8-1,d6		; its passes - 1
	lea	4(a5),a0		; the second data long
	move.l	#DC_LB*227,d2		; the blank lines only
	move.l	#DC_VSTART*227,d3
	clr.b	11(a5)
	jsr	bn_dc1			; (advances a3 and d5; a void measure sets a bit of 11(a5))
	tst.b	11(a5)
	beq.s	.ok
	move.l	BR_IK+4-BR_IKS(a5),d0	; void: the kind's bit
	subq.w	#1,d5
	bset	d5,d0
	addq.w	#1,d5
	move.l	d0,BR_IK+4-BR_IKS(a5)
.ok:	cmp.w	#IK_N,d5
	blo.s	.kind
	addq.l	#1,BR_IK-BR_IKS(a5)
	cmp.l	#IK_K,BR_IK-BR_IKS(a5)
	blo.s	.rep
	rts
bn_ikal_end:
	ifgt	bn_ikal_end-bn_ikal-120
	fail	"bench: bn_ikal's loop must fit 120 bytes"
	endc
	ifne	(bn_ikal-bn_dc_mem)&255
	fail	"bench: bn_ikal is not at a multiple of 256"
	endc
; a5 = the data longs (BR_IKS); the record cleared
bn_ikinit:
	move.l	bn_rec,a5
	lea	BR_IKS(a5),a5
	clr.l	(a5)
	clr.l	4(a5)
	clr.l	8(a5)
	lea	BR_IK-BR_IKS(a5),a0
	clr.l	(a0)+			; repetitions
	clr.l	(a0)+			; void bits
	moveq	#IK_N-1,d0
.in:	move.l	#-1,(a0)+		; minimum
	clr.l	(a0)+			; sum
	dbf	d0,.in
	rts
	cnop	0,4
bn_iktab:
	dc.l	bn_dc_reg,bn_ik_empty,bn_ik_add,bn_ik_lsr1,bn_ik_lsrw4,bn_ik_rol5
	dc.l	bn_ik_lsld,bn_ik_swap,bn_ik_mvq,bn_ik_andi,bn_ik_mulu,bn_ik_bra
	dc.l	bn_ik_bnent,bn_ik_lea,bn_ik_rdl,bn_ik_wrl,bn_ik_rdw,bn_ik_rdbx
	dc.l	bn_ik_mm,bn_ik_btst,bn_ik_eor,bn_ik_addx,bn_ik_rdbp
bn_iktab_end:
	ifne	(bn_iktab_end-bn_iktab)-4*IK_N
	fail	"bench: bn_iktab must have IK_N entries"
	endc
	cnop	0,256
bn_ik_empty:			; the dbf alone
.l:	dbf	d7,.l
	rts
bn_ik_empty_end:
	IK_CHK	bn_ik_empty,6
	cnop	0,256
bn_ik_add:			; add.l d0,d1, 7 per body
.l:	rept	8*7
	add.l	d0,d1
	endr
	dbf	d7,.l
	rts
bn_ik_add_end:
	IK_CHK	bn_ik_add,118
	cnop	0,256
bn_ik_lsr1:			; lsr.l #1,d4, 7 per body
.l:	rept	8*7
	lsr.l	#1,d4
	endr
	dbf	d7,.l
	rts
bn_ik_lsr1_end:
	IK_CHK	bn_ik_lsr1,118
	cnop	0,256
bn_ik_lsrw4:			; lsr.w #4,d1, 7 per body
.l:	rept	8*7
	lsr.w	#4,d1
	endr
	dbf	d7,.l
	rts
bn_ik_lsrw4_end:
	IK_CHK	bn_ik_lsrw4,118
	cnop	0,256
bn_ik_rol5:			; rol.l #5,d1, 7 per body
.l:	rept	8*7
	rol.l	#5,d1
	endr
	dbf	d7,.l
	rts
bn_ik_rol5_end:
	IK_CHK	bn_ik_rol5,118
	cnop	0,256
bn_ik_lsld:			; lsl.l d4,d1 with d4 = 8, 7 per body
	moveq	#8,d4
.l:	rept	8*7
	lsl.l	d4,d1
	endr
	dbf	d7,.l
	rts
bn_ik_lsld_end:
	IK_CHK	bn_ik_lsld,120
	cnop	0,256
bn_ik_swap:			; swap d0, 7 per body
.l:	rept	8*7
	swap	d0
	endr
	dbf	d7,.l
	rts
bn_ik_swap_end:
	IK_CHK	bn_ik_swap,118
	cnop	0,256
bn_ik_mvq:			; moveq #$55,d0 + move.l d0,d1 (mean of the two), 6 per body
.l:	rept	8*3
	moveq	#$55,d0
	move.l	d0,d1
	endr
	dbf	d7,.l
	rts
bn_ik_mvq_end:
	IK_CHK	bn_ik_mvq,102
	cnop	0,256
bn_ik_andi:			; and.l #$0f0f0f0f,d0, 2 per body
.l:	rept	8*2
	and.l	#$0f0f0f0f,d0
	endr
	dbf	d7,.l
	rts
bn_ik_andi_end:
	IK_CHK	bn_ik_andi,102
	cnop	0,256
bn_ik_mulu:			; mulu.w d4,d1 with d4 = $9e37 (odd: the product's low word never becomes 0), 1 per body
	move.l	#$00009e37,d4
	moveq	#1,d1
.l:	rept	8*1
	mulu.w	d4,d1
	endr
	dbf	d7,.l
	rts
bn_ik_mulu_end:
	IK_CHK	bn_ik_mulu,30
	cnop	0,256
bn_ik_bra:			; bra.s taken, over one word, 3 per body
.l:	rept	8*3
	bra.s	*+4
	dc.w	$4e71
	endr
	dbf	d7,.l
	rts
bn_ik_bra_end:
	IK_CHK	bn_ik_bra,102
	cnop	0,256
bn_ik_bnent:			; bne.s not taken (Z set), 7 per body
	moveq	#0,d0
.l:	rept	8*7
	bne.s	.l
	endr
	dbf	d7,.l
	rts
bn_ik_bnent_end:
	IK_CHK	bn_ik_bnent,120
	cnop	0,256
bn_ik_lea:			; lea 4(a1),a1 + addq.l #4,a1 (mean of the two), 4 per body
.l:	rept	8*2
	dc.w	$43e9,4
	addq.l	#4,a1
	endr
	dbf	d7,.l
	rts
bn_ik_lea_end:
	IK_CHK	bn_ik_lea,102
	cnop	0,256
bn_ik_rdl:			; move.l (a5),d0, chip RAM, 4 per body
.l:	rept	8*4
	move.l	(a5),d0
	endr
	dbf	d7,.l
	rts
bn_ik_rdl_end:
	IK_CHK	bn_ik_rdl,70
	cnop	0,256
bn_ik_wrl:			; move.l d0,(a5), chip RAM, 4 per body
.l:	rept	8*4
	move.l	d0,(a5)
	endr
	dbf	d7,.l
	rts
bn_ik_wrl_end:
	IK_CHK	bn_ik_wrl,70
	cnop	0,256
bn_ik_rdw:			; move.w (a5),d0, chip RAM, 4 per body
.l:	rept	8*4
	move.w	(a5),d0
	endr
	dbf	d7,.l
	rts
bn_ik_rdw_end:
	IK_CHK	bn_ik_rdw,70
	cnop	0,256
bn_ik_rdbx:			; move.b (a5,d1.w),d0 with d1 = 3, chip RAM, 3 per body
	moveq	#3,d1
.l:	rept	8*3
	move.b	(a5,d1.w),d0
	endr
	dbf	d7,.l
	rts
bn_ik_rdbx_end:
	IK_CHK	bn_ik_rdbx,104
	cnop	0,256
bn_ik_mm:			; move.l (a5),(a0), chip RAM to chip RAM, 2 per body
.l:	rept	8*2
	move.l	(a5),(a0)
	endr
	dbf	d7,.l
	rts
bn_ik_mm_end:
	IK_CHK	bn_ik_mm,38
	cnop	0,256
bn_ik_btst:			; btst #1,(a5), chip RAM, 3 per body
.l:	rept	8*3
	btst	#1,(a5)
	endr
	dbf	d7,.l
	rts
bn_ik_btst_end:
	IK_CHK	bn_ik_btst,102
	cnop	0,256
bn_ik_eor:			; eor.l d1,d0 (gfx_decode: GFX_LINE's most frequent), 7 per body
.l:	rept	8*7
	eor.l	d1,d0
	endr
	dbf	d7,.l
	rts
bn_ik_eor_end:
	IK_CHK	bn_ik_eor,118
	cnop	0,256
bn_ik_addx:			; add.b d1,d1 + addx.l d0,d0 (gfx_unzx0's bit reader; mean), 6 per body
.l:	rept	8*3
	add.b	d1,d1
	addx.l	d0,d0
	endr
	dbf	d7,.l
	rts
bn_ik_addx_end:
	IK_CHK	bn_ik_addx,102
	cnop	0,256
bn_ik_rdbp:			; move.b (a0)+,d1 + subq.l #1,a0, chip RAM (gfx_unzx0's byte fetch; mean), 6 per body
.l:	rept	8*3
	move.b	(a0)+,d1
	subq.l	#1,a0
	endr
	dbf	d7,.l
	rts
bn_ik_rdbp_end:
	IK_CHK	bn_ik_rdbp,102
	cnop	0,4

; Record 3's line of the data part, once per file behind the last run (the parser: bench.py parse_text, IK_KINDS):
; 'IK n=<IK_N> v=<void bits, all runs or-ed> c=<per kind, bn_iktab's order: the minimum over the runs, CCK for
; DC_N bodies; 0 = never measured>'. A run without record 3 (ik_reps 0) is left out. At most 160 bytes.
bn_ikline:
	bsr	rpt_si
	dc.b	'IK n=',0
	even
	moveq	#IK_N,d0
	bsr	bn_d
	bsr	rpt_si
	dc.b	' v=',0
	even
	moveq	#0,d0
	moveq	#0,d6
	lea	BN_RECADDR+BR_IK+4,a3
.v:	cmp.w	bn_nruns,d6
	bhs.s	.v1
	or.l	(a3),d0
	lea	BR_SIZE(a3),a3
	addq.w	#1,d6
	bra.s	.v
.v1:	bsr	bn_d
	bsr	rpt_si
	dc.b	' c=',0
	even
	moveq	#0,d5			; kind
.k:	moveq	#-1,d2			; its minimum over the runs
	moveq	#0,d6
	lea	BN_RECADDR+BR_IK+8,a3
.r:	cmp.w	bn_nruns,d6
	bhs.s	.r1
	tst.l	-8(a3)			; a run without record 3
	beq.s	.r2
	move.l	(a3,d5.w*8),d0
	cmp.l	d2,d0
	bhs.s	.r2
	move.l	d0,d2
.r2:	lea	BR_SIZE(a3),a3
	addq.w	#1,d6
	bra.s	.r
.r1:	move.l	d2,d0
	addq.l	#1,d2			; never measured: 0
	bne.s	.k1
	moveq	#0,d0
.k1:	bsr	bn_d
	addq.w	#1,d5
	cmp.w	#IK_N,d5
	bhs.s	.x
	moveq	#',',d0
	bsr	rpt_c
	bra.s	.k
.x:	bra	bn_nl
	cnop	0,4
	endc
