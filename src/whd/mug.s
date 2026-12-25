; src/whd/mug.s: the WHDLoad slave (deferred 234 = M6-7 part 1; w234 / w234c, session 34). A hard-drive install:
; the slave, its icon and the drawer data/ = every file of the three product disks + MUGW.PRG (the payload built
; with --define WHD: src/hal/hal.s, cpu.s, tl.s, load.s; build/m7/opt/m36/w234/mkwhd.sh builds all of it).
;   vasmm68k_mot -m68020 -Fhunkexe -nosym -DEXPMEM=<FAST_ALLOC> -o MugSmashers.slave src/whd/mug.s
; BaseMem = the whole 2 MB of chip RAM (the game's fixed addresses); ExpMem = the payload's FAST_ALLOC (its fast
; block: fast_boot rounds it to 4 KB itself). At start: the CPU flags (AttnFlags), Custom1, the switch call-back;
; the caches (resload_SetCPU: 020 / 030 the I-cache alone as the bootblock leaves it; 040 / 060: ExpMem copyback +
; I / D / branch caches, superscalar, store buffer; BaseMem non-cacheable serialized, or with Custom1=1 write-through,
; so the chip-resident code is in the I-cache); the names in data/ (resload_ListFiles) with their ids (the CRC-32 of
; the name: tools/amiga/tltest.py file_id); MUGW.PRG at $100800 (LOADADDR); then the bootblock's hand-over
; (src/boot/boot.s): $100 'MEML' with ExpMem as the one fast range, $168 the fast block, $170 / $174 no file cache,
; $178 the service table below; SR $2700, SSP = A0 = $100800, D0 AttnFlags, D1 $200000, D2 40; jmp $100808.
; The service table (tl.s tl_whd): +0 find (d1.l id -> d0 0 or TE_NOFILE, d1.l index), +4 load (d1.w index,
; a0 destination -> d0 0, d1.l bytes; a failed read: WHDLoad's requester, WHDLF_NoError), +8 / +12 COP1LC /
; COP2LC, written back by the switch call-back after each OS switch (0: left alone). QuitKey F10.
; wbb (session 35): +16 head (d1.w index, a0 destination -> the file's first 8 bytes; d0 0, d1 8), +20 body
; (d1.w index, a0 destination, d4.l the room -> the bytes from offset 8, at most d4: d0 0, d1.l their count);
; both resload_LoadFileOffset (a converted install's tags, src/whd/conv.s).
EXPMEM_D	= (EXPMEM+$fff)&$fffff000	; WHDLoad: a multiple of 4 KB (MEASURED: "Slave is illegal" else)
NMAX		= 256			; files in data/ (the product: 99 + MUGW.PRG + DISK.TOC)
NBUF		= 6144			; their names
LOADADDR	= $100800
	section	slave,code
base:	moveq	#-1,d0
	rts
	dc.b	'WHDLOADS'
	dc.w	17			; ws_Version (ws_config)
	dc.w	(1<<1)|(1<<4)|(1<<5)	; NoError, Req68020, ReqAGA
	dc.l	$200000			; ws_BaseMemSize: all the chip RAM
	dc.l	0			; ws_ExecInstall
	dc.w	start-base		; ws_GameLoader
	dc.w	dir-base		; ws_CurrentDir
	dc.w	0			; ws_DontCache
	dc.b	0			; ws_keydebug
	dc.b	$59			; ws_keyexit: F10
expmem:	dc.l	EXPMEM_D		; ws_ExpMem (WHDLoad writes the address here)
	dc.w	name-base		; ws_name
	dc.w	copy-base		; ws_copy
	dc.w	info-base		; ws_info
	dc.w	0			; ws_kickname
	dc.l	0			; ws_kicksize
	dc.w	0			; ws_kickcrc
	dc.w	config-base		; ws_config
name:	dc.b	'Mug Smashers AGA',0
copy:	dc.b	'2026',0
info:	dc.b	'Version 0.9.3 (beta)',10,'Installed from the three game disks',10,'Quit: WHDLoad''s QuitKey (default F10)',0
config:	dc.b	'C1:B:68040/68060 chip RAM cached write-through',0
dir:	dc.b	'data',0
prg:	dc.b	'MUGW.PRG',0
pic:	dc.b	'MUG.PIC',0
nodir:	dc.b	0
	even
resload:	dc.l	0
picw:	dc.l	0			; session 35: MUG.PIC's result (BOOT_PIC)
tags:	dc.l	$88000000		; WHDLTAG_ATTNFLAGS_GET
attn:	dc.l	0
	dc.l	$88000007		; WHDLTAG_CUSTOM1_GET
cust1:	dc.l	0
	dc.l	$8800000C		; WHDLTAG_CBSWITCH_SET
cbptr:	dc.l	0
	dc.l	0			; TAG_DONE
nids:	dc.w	0

; ---- the service table (its address at $178: hal.s fast_boot -> load.s whd_svc)
svctab:	bra.w	sfind			; +0
	bra.w	sload			; +4
cop1:	dc.l	0			; +8
cop2:	dc.l	0			; +12
	bra.w	shead			; +16 (wbb)
	bra.w	sbody			; +20 (wbb)

; WHDLTAG_CBSWITCH_SET: after each OS switch (DMA and interrupts off): the game's copper lists back (d0 only, no stack)
cbswitch:
	move.l	cop1(pc),d0
	beq.s	.n1
	move.l	d0,$dff080
	move.w	d0,$dff088		; COPJMP1 (w234d): the copper on in the game's list, not at the OS list's old address
.n1:	move.l	cop2(pc),d0
	beq.s	.n2
	move.l	d0,$dff084
.n2:	jmp	(a0)

sfind:	lea	ids(pc),a0
	move.w	nids(pc),d0
	bra.s	.n
.l:	cmp.l	(a0)+,d1
	beq.s	.f
.n:	dbf	d0,.l
	moveq	#10,d0			; TE_NOFILE
	rts
.f:	lea	ids+4(pc),a1
	sub.l	a1,a0
	move.l	a0,d1
	lsr.l	#2,d1
	moveq	#0,d0
	rts

sload:	move.l	a0,a1			; the destination
	moveq	#0,d0
	move.w	d1,d0
	lsl.l	#2,d0
	lea	nptr(pc),a0
	move.l	(a0,d0.l),a0		; the name
	move.l	resload(pc),a2
	jsr	8(a2)			; resload_LoadFile: d0 = the bytes
	move.l	d0,d1
	moveq	#0,d0
	rts

; wbb: d1.w an index -> a0 its name; d0 trashed
sname:	moveq	#0,d0
	move.w	d1,d0
	lsl.l	#2,d0
	lea	nptr(pc),a0
	move.l	(a0,d0.l),a0
	rts

shead:	move.l	a0,a1			; the destination (every data file >= 8 bytes: wbb_note.md)
	bsr.s	sname
	moveq	#8,d0			; the size
	moveq	#0,d1			; the offset
	move.l	resload(pc),a2
	jsr	76(a2)			; resload_LoadFileOffset
	moveq	#8,d1
	moveq	#0,d0
	rts

sbody:	move.l	a0,-(sp)		; the destination
	bsr.s	sname
	move.l	a0,-(sp)		; the name
	move.l	resload(pc),a2
	jsr	36(a2)			; resload_GetFileSize ($24): d0 = the bytes
	subq.l	#8,d0
	bhi.s	.p
	moveq	#0,d0
.p:	cmp.l	d4,d0
	bls.s	.s
	move.l	d4,d0			; at most the room
.s:	move.l	(sp)+,a0
	move.l	(sp)+,a1
	move.l	d0,-(sp)
	beq.s	.z
	moveq	#8,d1			; the offset
	move.l	resload(pc),a2
	jsr	76(a2)			; resload_LoadFileOffset ($4c)
.z:	move.l	(sp)+,d1
	moveq	#0,d0
	rts

; a0 = a name (0-terminated) -> d1.l its CRC-32 (zlib's), a0 past the 0; d2-d4 used
crc32:	moveq	#-1,d1
	move.l	#$edb88320,d3
.c:	move.b	(a0)+,d2
	beq.s	.e
	eor.b	d2,d1
	moveq	#7,d4
.b:	lsr.l	#1,d1
	bcc.s	.z
	eor.l	d3,d1
.z:	dbf	d4,.b
	bra.s	.c
.e:	not.l	d1
	rts

start:	lea	resload(pc),a1
	move.l	a0,(a1)
	move.l	a0,a2
	lea	cbswitch(pc),a1
	lea	cbptr(pc),a3
	move.l	a1,(a3)
	lea	tags(pc),a0
	jsr	52(a2)			; resload_Control
	move.l	attn(pc),d1
	move.l	#$100|2|8,d0		; 020 / 030: the I-cache (BaseMem, ExpMem write-through: no data cache)
	btst	#3,d1			; AFF_68040
	bne.s	.c46
	tst.b	d1			; AFF_68060
	bpl.s	.cpu
.c46:	move.l	#$100|$200|$800|$1000|$2000|12,d0	; IC DC SB BC SS, ExpMem copyback, BaseMem NCS
	tst.l	cust1(pc)
	beq.s	.cpu
	or.w	#2,d0			; Custom1: BaseMem write-through
.cpu:	move.l	#$7f0f,d1		; all but the slave's own mode
	jsr	96(a2)			; resload_SetCPU
	move.l	#NBUF,d0
	lea	nodir(pc),a0
	lea	nbuf(pc),a1
	jsr	20(a2)			; resload_ListFiles: d0 = the names
	cmp.l	#NMAX,d0
	bls.s	.nm
	move.l	#NMAX,d0
.nm:	lea	nids(pc),a0
	move.w	d0,(a0)
	lea	nbuf(pc),a0
	lea	ids(pc),a3
	lea	nptr(pc),a4
	bra.s	.ne
.nl:	move.l	a0,(a4)+
	bsr	crc32
	move.l	d1,(a3)+
.ne:	dbf	d0,.nl
	lea	pic(pc),a0		; session 35: MUG.PIC (disk 1's loading picture, src/boot/lpic.s), when there: loaded
	jsr	36(a2)			; at LOADADDR and called with A6 = 0 (no OS); resload_GetFileSize: d0 = 0: none
	tst.l	d0
	beq.s	.np
	lea	pic(pc),a0
	lea	LOADADDR,a1
	jsr	8(a2)			; resload_LoadFile
	move.l	a6,-(sp)
	sub.l	a6,a6
	jsr	LOADADDR		; d0 = PIC_COP (shown) or 0
	move.l	(sp)+,a6
.np:	lea	cop1(pc),a1		; the copper back on it after the next loads' OS switches (cbswitch)
	move.l	d0,(a1)
	lea	picw(pc),a1
	move.l	d0,(a1)
	lea	prg(pc),a0
	lea	LOADADDR,a1
	jsr	8(a2)			; resload_LoadFile: the payload
	lea	$100.w,a0		; boot.s's hand-over
	move.l	#'MEML',(a0)+
	move.l	#$00010000,(a0)+	; one range
	move.l	#5,(a0)+		; MEMF_PUBLIC | MEMF_FAST
	move.l	expmem(pc),d0
	move.l	d0,(a0)+
	move.l	d0,d1
	add.l	#EXPMEM_D,d1
	move.l	d1,(a0)+
	move.l	d0,$168.w		; BOOT_FBASE
	clr.l	$16c.w			; BOOT_FSIZE
	clr.l	$170.w			; BOOT_CBASE: no file cache
	clr.l	$174.w			; BOOT_CSIZE
	lea	svctab(pc),a1
	move.l	a1,$178.w		; the service table
	move.l	picw(pc),$17c.w		; session 35: BOOT_PIC (lpic.i): the picture's list or 0
	move.w	#$2700,sr
	move.l	attn(pc),d0
	move.l	#$200000,d1
	moveq	#40,d2
	lea	LOADADDR,a0
	move.l	a0,sp
	jmp	8(a0)

	cnop	0,4
ids:	ds.l	NMAX
nptr:	ds.l	NMAX
nbuf:	ds.b	NBUF
