; Mug Smashers Amiga - bootblock (trackloader stage 0)
; Works on Kickstart 1.2/1.3 (68000, OCS) and 2.x/3.1 (68020, AGA).
;
; Build:  vasmm68k_mot -Fbin -m68000 -o build/amiga/boot.bin src/boot/boot.s
; The parameter block (offset 16) is filled in by tools/amiga/adf.py, which also
; computes the bootblock checksum. One boot.bin therefore serves every disk set.
;
;         (the M2 fast profile: plus -DFAST_ALLOC=<bytes>, m2.py passes it; see below)
; Sequence:
;   1. Kickstart calls offset 12 with A1 = trackdisk IOStdReq (DF0:, already open),
;      A6 = ExecBase, user mode.
;   2. AllocMem(p_length, MEMF_CHIP) (KS1.x trackdisk can only DMA into chip RAM),
;      CMD_READ p_length bytes from disk byte offset p_offset, then TD_MOTOR off.
;   3. Disable(); a copy of exec's memory list goes to BOOT_MEML ($000100, unused vectors
;      64-89): 'MEML', count.w (headers exec listed), 0.w, then up to 8 x (mh_Attributes.l,
;      mh_Lower.l, mh_Upper.l). The payload reads it before it overwrites low memory (the M2
;      HAL records the fast-RAM ranges in its status block; the fast profile checks its block
;      against them).
;   4. Supervisor(): all interrupts/DMA off, CIA interrupts off, VBR = 0 on 68010+.
;      Caches: 68020/68030: CACR = $0809 (I-cache on + cleared, D-cache off/clear);
;      68040/68060 (AttnFlags bit 3, or bit 7 from a 68060.library): CPUSHA BC (no dirty
;      copyback line is lost), then CACR = 0 (all caches off; the payload's cpu_setup turns on
;      what it needs).
;   5. A 64-byte "mover" is copied to $0000C0 (unused vectors 48-63) and run from there:
;      it memmove()s the payload to p_dest (overlap-safe) and jumps to p_entry.
;
;   Fast block (assembled with -DFAST_ALLOC=<bytes>, tools/build/m2.py --profile fast; chip builds
;   do not define it and are byte-identical): before Disable(), AllocMem(<bytes>, MEMF_FAST), so the
;   block holds nothing that is in use (an accelerator's MMU table, for example). The result goes to
;   BOOT_FBASE ($000168, after the memory list): its address, or 0 = AllocMem failed / no fast RAM (the
;   HAL then runs in chip RAM). 'MUGF' and <bytes> at the end of the code let m2.py check that the boot
;   source has this code.
;   FAST_ALLOC_MMU (m2.py --fast-mmu 1, with FAST_ALLOC): AllocMem(FAST_ALLOC_MMU) first (the block, the image
;   copy and the MMU tables of hal.s fast_mmu), else AllocMem(FAST_ALLOC); BOOT_FSIZE ($00016C) holds the
;   bytes got. Its marker: 'MUGM' and <bytes> after 'MUGF'.
;
;   Split read (assembled with -DSPLIT_READ, the benchmark disk of src/bench/, docs/bench.md):
;   the payload is a file on a Fast File System disk, whose data blocks are contiguous except
;   around the root and bitmap blocks. The magic is then 'DOS',1, and two more parameters
;   follow p_diskid: p_offset2, p_length2 (multiples of 512; p_length2 = 0: one read). The
;   second part is read to the end of the first, so the payload arrives in one piece.
;
; Payload entry contract (see also src/test/hello.s):
;   SR = $2700 (supervisor, all interrupts masked), all DMA and interrupts disabled,
;   VBR = 0, SSP = p_dest (stack grows down below the payload: keep p_dest >= $1000),
;   D0 = ExecBase->AttnFlags (bit0 68010+, bit1 68020+, ...), D1 = ExecBase->MaxLocMem
;   (top of chip RAM), D2 = exec.library version (33 = KS1.2, 40 = KS3.1), A0 = p_dest;
;   exec's memory list at BOOT_MEML ($000100-$000167; FAST_ALLOC builds: the fast block's address at
;   $000168). On a 68040/68060 all caches are off.
;   The OS is dead: no exec calls after this point.
;
;   Boot gate (assembled with -DGATE, m2.py / bench.py --gate 1, the fast profile only; M6-2, decisions 33, 47-48, 53;
;   docs/m6-design.md 1.8 section 3): before the payload's read, with the OS up: a 68020 or better (AttnFlags),
;   AGA (the Lisa id $F8 at $DFF07C, read 32 times alike), and a fast-RAM block of FAST_ALLOC bytes
;   (AvailMem(MEMF_FAST | MEMF_LARGEST)); else one recoverable alert (intuition DisplayAlert) and D0 = -1 back to
;   the strap: the payload is not read. And on a 68020 / 68030 (AttnFlags bits 3 and 7 clear) the bootblock asks for
;   FAST_ALLOC alone, not FAST_ALLOC_MMU: hal.s fast_mmu uses the image copy only from a 68040 on.

MEMF_CHIP	= 2
MEMF_FAST	= 4
CMD_READ	= 2
TD_MOTOR	= 9
IO_COMMAND	= 28
IO_ERROR	= 31
IO_LENGTH	= 36
IO_DATA		= 40
IO_OFFSET	= 44
LVO_Supervisor	= -30
LVO_Disable	= -120
LVO_AllocMem	= -198
LVO_DoIO	= -456
LVO_AvailMem	= -216			; GATE
LVO_CloseLibrary = -414
LVO_OpenLibrary	= -552
LVO_DisplayAlert = -90			; intuition.library
MEMF_LARGEST	= $20000
ALERT_H		= 40			; the alert's height (pixels)
EB_AttnFlags	= 296
EB_MaxLocMem	= 62
EB_MemList	= 322			; struct List: lh_Head at +0
MH_Attributes	= 14
MH_Lower	= 20
MH_Upper	= 24
BOOT_MEML	= $100
BOOT_MEML_MAX	= 8
BOOT_FBASE	= BOOT_MEML+$68		; FAST_ALLOC: the block's address (0: none)
BOOT_CBASE	= BOOT_MEML+$70		; FAST_CACHE (deferred 244): the file cache's block (0: none)
BOOT_CSIZE	= BOOT_MEML+$74		; FAST_CACHE: its bytes
BOOT_FSIZE	= BOOT_MEML+$6C		; FAST_ALLOC_MMU: the bytes got (FAST_ALLOC_MMU or FAST_ALLOC)
LIB_VERSION	= 20
LVO_CacheClearU	= -636			; LPIC
BOOT_PIC	= BOOT_MEML+$7C		; LPIC (src/hal/lpic.i): the shown picture's list for the HAL, or 0
MOVER_ADDR	= $c0

	org	0
	ifd	SPLIT_READ
	dc.b	'DOS',1			; 0: magic (FFS: the benchmark disk)
	else
	dc.b	'DOS',0			; 0: magic (OFS flags 0)
	endc
	dc.l	0			; 4: checksum (adf.py)
	dc.l	880			; 8: root block (unused, kept standard)
boot_entry:				; 12: Kickstart jumps here
	bra.w	start
params:					; 16: parameter block, filled by adf.py
	dc.b	'MUGB'			; 16: magic, lets adf.py find/verify the block
p_offset:	dc.l	1024		; 20: disk byte offset of payload (multiple of 512)
p_length:	dc.l	0		; 24: bytes to load (multiple of 512, > 0)
p_dest:		dc.l	0		; 28: final load address of the payload
p_entry:	dc.l	0		; 32: entry point (absolute)
p_diskid:	dc.l	0		; 36: disk-set id (adf.py), for later disk-swap checks
	ifd	SPLIT_READ
p_offset2:	dc.l	0		; 40: disk byte offset of the second part
p_length2:	dc.l	0		; 44: its length (0: none)
	endc
	ifd	LPIC
p_poff:	dc.l	0		; 48: MUG.PIC's disk byte offset (diskset.py, after placing it; session 35)
p_plen:	dc.l	0		; 52: its bytes, a multiple of 512 (0: no picture)
	endc

start:
	ifd	GATE
	ifnd	FAST_ALLOC
	fail	"GATE needs FAST_ALLOC (the fast profile)"
	endc
	movem.l	d2-d7/a1-a6,-(sp)
	move.l	a6,a5			; a5 = ExecBase
	btst	#1,EB_AttnFlags+1(a6)	; AFB_68020
	beq.s	.nogo
	lea	$dff07c,a1		; AGA: the Lisa id (DENISEID) reads $F8, 32 times alike (OCS: no stable id;
	move.w	(a1),d0			; ECS Denise $FC). graphics' AA bits are not set yet at boot (PUAE KS 3.1:
	moveq	#31,d1			; ChipRevBits0 $13, session 24)
.id:	cmp.w	(a1),d0
	bne.s	.nogo
	dbf	d1,.id
	cmp.b	#$f8,d0
	bne.s	.nogo
	move.l	#MEMF_FAST|MEMF_LARGEST,d1
	jsr	LVO_AvailMem(a6)
	cmp.l	#FAST_ALLOC,d0
	bhs.s	.go
.nogo:	lea	intname(pc),a1
	moveq	#0,d0
	jsr	LVO_OpenLibrary(a6)
	tst.l	d0
	beq.s	.ret
	move.l	d0,a6
	moveq	#0,d0			; a recoverable alert (AT_DeadEnd clear)
	lea	alerttxt(pc),a0
	moveq	#ALERT_H,d1
	jsr	LVO_DisplayAlert(a6)
	move.l	a6,a1
	move.l	a5,a6
	jsr	LVO_CloseLibrary(a6)
.ret:	movem.l	(sp)+,d2-d7/a1-a6
	moveq	#-1,d0			; the boot failed: back to the strap, nothing read
	rts
.go:	movem.l	(sp)+,d2-d7/a1-a6
	endc
	move.l	a1,a3			; a3 = IOStdReq
	move.l	p_length(pc),d0
	ifd	SPLIT_READ
	add.l	p_length2(pc),d0
	endc
	moveq	#MEMF_CHIP,d1
	jsr	LVO_AllocMem(a6)
	tst.l	d0
	beq	bootfail
	move.l	d0,a4			; a4 = chip buffer
	ifd	LPIC
	clr.l	BOOT_PIC.w		; session 35: MUG.PIC (src/boot/lpic.s) read into the buffer first and called: it
	move.l	p_plen(pc),d0		; unpacks the loading picture and shows it (d0 = its list or 0); MUG.PRG is read over
	beq.s	.nopic			; it next, under the picture
	move.l	a3,a1
	move.w	#CMD_READ,IO_COMMAND(a1)
	move.l	a4,IO_DATA(a1)
	move.l	d0,IO_LENGTH(a1)
	move.l	p_poff(pc),IO_OFFSET(a1)
	jsr	LVO_DoIO(a6)
	tst.b	IO_ERROR(a3)
	bne.s	.nopic
	cmp.w	#37,LIB_VERSION(a6)
	blo.s	.nocc
	jsr	LVO_CacheClearU(a6)
.nocc:	jsr	(a4)
	move.l	d0,BOOT_PIC.w
.nopic:
	endc
	move.l	a3,a1
	move.w	#CMD_READ,IO_COMMAND(a1)
	move.l	a4,IO_DATA(a1)
	move.l	p_length(pc),IO_LENGTH(a1)
	move.l	p_offset(pc),IO_OFFSET(a1)
	jsr	LVO_DoIO(a6)
	tst.b	IO_ERROR(a3)
	bne	bootfail
	ifd	SPLIT_READ
	move.l	p_length2(pc),d0
	beq.s	.one
	move.l	a3,a1
	move.w	#CMD_READ,IO_COMMAND(a1)
	move.l	a4,d1
	add.l	p_length(pc),d1
	move.l	d1,IO_DATA(a1)
	move.l	d0,IO_LENGTH(a1)
	move.l	p_offset2(pc),IO_OFFSET(a1)
	jsr	LVO_DoIO(a6)
	tst.b	IO_ERROR(a3)
	bne	bootfail
.one:
	endc
	move.l	a3,a1
	move.w	#TD_MOTOR,IO_COMMAND(a1)
	clr.l	IO_LENGTH(a1)		; 0 = motor off
	jsr	LVO_DoIO(a6)

	moveq	#0,d5
	move.w	EB_AttnFlags(a6),d5	; d5 = AttnFlags
	move.l	EB_MaxLocMem(a6),d6	; d6 = chip RAM top
	moveq	#0,d7
	move.w	LIB_VERSION(a6),d7	; d7 = exec version
	ifd	FAST_ALLOC
	ifd	FAST_ALLOC_MMU
	ifd	GATE
	move.b	d5,d0
	and.b	#$88,d0			; AFF_68040 | AFF_68060
	beq.s	.fone			; 020 / 030: the block alone (decision 53; fast_mmu needs a 68040)
	endc
	move.l	#FAST_ALLOC_MMU,d0	; FAST_MMU: first the block, the image copy and the MMU tables (hal.s fast_mmu)
	moveq	#MEMF_FAST,d1
	jsr	LVO_AllocMem(a6)
	move.l	#FAST_ALLOC_MMU,d4	; d4 = the bytes got, for BOOT_FSIZE
	tst.l	d0
	bne.s	.fmmu
.fone:	move.l	#FAST_ALLOC,d4		; else the block alone, as without FAST_MMU
	endc
	move.l	#FAST_ALLOC,d0		; the block for the fast profile's resident part, before Disable()
	moveq	#MEMF_FAST,d1
	jsr	LVO_AllocMem(a6)
	ifd	FAST_ALLOC_MMU
.fmmu:
	endc
	move.l	d0,a2			; a2 = the block, 0: none (kept to the end of the list)
	endc
	jsr	LVO_Disable(a6)
	lea	BOOT_MEML.w,a0		; exec's memory list for the payload
	move.l	#'MEML',(a0)+
	clr.l	(a0)+
	moveq	#0,d3
	move.l	EB_MemList(a6),a1
.ml:	tst.l	(a1)			; ln_Succ = 0: the list's tail
	beq.s	.mld
	cmp.w	#BOOT_MEML_MAX,d3
	bhs.s	.mln
	moveq	#0,d0
	move.w	MH_Attributes(a1),d0
	move.l	d0,(a0)+
	move.l	MH_Lower(a1),(a0)+
	move.l	MH_Upper(a1),(a0)+
.mln:	addq.w	#1,d3
	move.l	(a1),a1
	bra.s	.ml
.mld:	move.w	d3,BOOT_MEML+4.w
	ifd	FAST_ALLOC
	move.l	a2,BOOT_FBASE.w
	endc
	ifd	FAST_ALLOC_MMU
	move.l	d4,BOOT_FSIZE.w
	endc
	ifd	FAST_CACHE
	clr.l	BOOT_CBASE.w		; deferred 244: the largest fast block left, less 64 KB for the OS: the file cache
	move.l	#$20004,d1		; MEMF_LARGEST | MEMF_FAST
	jsr	LVO_AvailMem(a6)
	sub.l	#$10000,d0
	bls.s	.cnone
	move.l	d0,BOOT_CSIZE.w
	moveq	#4,d1			; MEMF_FAST
	jsr	LVO_AllocMem(a6)
	move.l	d0,BOOT_CBASE.w
.cnone:
	endc
	lea	super(pc),a5
	jsr	LVO_Supervisor(a6)	; never returns
bootfail:					; red screen forever
	lea	$dff000,a0
	move.w	#$7fff,$9a(a0)
	move.w	#$7fff,$96(a0)
.red:	move.w	#$0f00,$180(a0)
	bra.s	.red

super:
	move.w	#$2700,sr
	lea	$dff000,a0
	move.w	#$7fff,$9a(a0)		; INTENA: all off
	move.w	#$7fff,$9c(a0)		; INTREQ: clear (twice: A4000/040 quirk)
	move.w	#$7fff,$9c(a0)
	ifd	LPIC
	move.w	#$7fff,d0		; DMACON: all off; the picture shown (BOOT_PIC): DMAEN, BPLEN, COPEN kept on
	tst.l	BOOT_PIC.w
	beq.s	.dmp
	move.w	#$7c7f,d0
.dmp:	move.w	d0,$96(a0)
	else
	move.w	#$7fff,$96(a0)		; DMACON: all off
	endc
	move.b	#$7f,$bfed01		; CIA-A ICR: all sources off
	move.b	#$7f,$bfdd00		; CIA-B ICR: all sources off
	tst.b	$bfed01			; acknowledge pending
	tst.b	$bfdd00

	lea	mover(pc),a0		; copy mover to $c0 BEFORE touching the caches
	lea	MOVER_ADDR.w,a1
	moveq	#(mover_end-mover)/2-1,d0
.cm:	move.w	(a0)+,(a1)+
	dbf	d0,.cm

	moveq	#0,d3			; d3 = 1: the mover clears the I-cache (020/030)
	btst	#0,d5			; 68010+ ?
	beq.s	.no010
	machine	68020
	moveq	#0,d0
	movec	d0,vbr
	btst	#1,d5			; 68020+ ?
	beq.s	.no010
	move.b	d5,d0
	and.b	#$88,d0			; AFF_68040 | AFF_68060
	bne.s	.c40
	move.l	#$0809,d0		; 020/030: CD|CI|EI: clear both caches, I-cache on,
	movec	d0,cacr			; D-cache off
	moveq	#1,d3
	bra.s	.c2x
.c40:	machine	68040
	cpusha	bc			; 040/060: push dirty lines, invalidate both caches,
	moveq	#0,d0
	movec	d0,cacr			; then all caches off
.c2x:	machine	68000
.no010:
	move.l	a4,a0			; src
	move.l	p_dest(pc),a1		; dst
	move.l	a1,a3			; a3 = dest (new SSP)
	move.l	p_length(pc),d4
	ifd	SPLIT_READ
	add.l	p_length2(pc),d4
	endc
	lsr.l	#2,d4			; long count
	move.l	p_entry(pc),a2
	jmp	MOVER_ADDR.w

; position-independent; runs at $c0. a0 src, a1 dst, d4 longs, a2 entry, a3 SSP.
	cnop	0,2
mover:
	cmp.l	a0,a1
	beq.s	.go
	bhi.s	.back			; dst > src: copy downwards
.fwd:	move.l	(a0)+,(a1)+
	subq.l	#1,d4
	bne.s	.fwd
	bra.s	.go
.back:	move.l	d4,d0
	lsl.l	#2,d0
	add.l	d0,a0
	add.l	d0,a1
.bk:	move.l	-(a0),-(a1)
	subq.l	#1,d4
	bne.s	.bk
.go:	tst.b	d3			; 020/030: invalidate I-cache (code was just copied)
	beq.s	.jmp
	machine	68020
	movec	cacr,d0
	or.w	#8,d0
	movec	d0,cacr
	machine	68000
.jmp:	move.l	a3,sp
	move.l	a3,a0
	move.l	d5,d0
	move.l	d6,d1
	move.l	d7,d2
	jmp	(a2)
mover_end:
	if	(mover_end-mover)>64
	fail	"mover too large for $c0-$ff"
	endif

	ifd	GATE
intname:	dc.b	'intuition.library',0
	even
alerttxt:				; x (2 bytes), y, the text, 0, more (each text's length odd: every x on an even byte)
	dc.b	0,100,15,'Mug Smashers needs an A1200 (AGA) with 1 MB of fast RAM',0,1
	dc.b	0,188,30,'Click a mouse button to continue.',0,0
	even
	endc
	ifd	FAST_ALLOC
	dc.b	'MUGF'			; m2.py checks this marker (boot source has the code above)
	dc.l	FAST_ALLOC
	ifd	FAST_ALLOC_MMU
	dc.b	'MUGM'			; FAST_MMU: the larger allocation (m2.py and bench.py check it)
	dc.l	FAST_ALLOC_MMU
	endc
	endc
	dcb.b	1024-*,0
