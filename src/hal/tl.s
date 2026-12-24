; Mug Smashers Amiga - the trackloader (M6-3; docs/m6-design.md 1.8 section 4, 1.9 L1-L4, 1.12).
; DD AmigaDOS disks read by the hardware with the OS dead: DF0-DF3, disk DMA into a chip track
; buffer, MFM decode by the CPU, header and data checksums, retries, motor / step / side, the
; disk-change latch, a cache of the last decoded track, and a file table (the TOC) at block 2 that
; lays out the files of a DOS\1 disk (each file's FFS data blocks contiguous: FFS data blocks hold
; raw data, so a file is one byte run on the disk). Derived from src/bench/mfm.s (the bench's DF0
; reader, proved in PUAE and on the A1200), which stays as it is. Every wait polls the beam (one
; PAL line = 64 us), so the timing is the same on every CPU. 68000 code.
;
; The includer defines TL_RAW (chip RAM, word aligned, 2 + TL_RAWW * 2 = 14,082 bytes: a sync word
; the CPU writes, then the MFM track) and TL_TRK (any RAM, long aligned, 11 x 512 = 5,632 bytes: the decoded track). Runs with
; SR = $2700, or with interrupts that leave the disk registers and CIA-B port B alone.
; Test builds only: TL_FAULT = track, TL_FSEC = sector: the first read of that track gets the data
; of every copy of that sector in the MFM buffer damaged (one long flipped), so that try fails the
; sector's data checksum and the loader must try again (tools/amiga/tltest.py, the retry's proof).
;
; The file table (TOC), version 2: 1-TL_TOCBLKS blocks from block TL_TOCBLK, big-endian
; (tools/amiga/tltest.py make_toc; deferred 232: a disk of M6-4's layout gm8 holds up to ~50 files):
;   +0 'MUGT', +4 version.w (2), +6 files.w, +8 set id.l, +12 disk number.w (1-), +14 disks in the
;   set.w, +16 table blocks.w (1-TL_TOCBLKS), +18 10 bytes 0, +28 checksum.l (the table's longs,
;   all its blocks, sum to 0), +32 files x 16 bytes: id.l, first block.l, bytes.l, sum.l; files <=
;   (blocks x 512 - 32) / 16 (TL_TOCMAX with TL_TOCBLKS blocks). The id is the file's own (the builder's:
;   a file on several disks has the same id on each, as it has the same name and content: L4); sum:
;   the file's whole longs added, then each of its last 0-3 bytes added (tl_sum).
;
; API (d0 = 0 or a TE_* code, flags set; d2-d7/a2-a6 preserved unless noted):
;   tl_sel     d0.w = drive (0-3): select it with its motor on (the drive selected before: motor
;              off), wait for DSKRDY (at most 500 ms). The reads below call it themselves.
;   tl_stop    motor off on the selected drive, deselect.
;   tl_read    d0.w = drive, d1.l = first block (0-1759), d2.l = bytes, a0 = destination (even):
;              the bytes from that block on; d1 / a0 preserved. tl_tries = the tries that failed
;              (tl_flog: the first 8).
;   tl_mount   d0.w = drive: read and check its TOC; d1.l = set id, d2.w = disk number.
;   tl_file    d0.w = drive, d1.w = file index in the mounted TOC, a0 = destination (even): the
;              file, its sum checked (TE_SUM); d1.l = its bytes.
;   tl_find    d0.w = drive, d1.l = file id: d1.l = its index in the mounted TOC (TE_NOFILE: none).
;   tl_sum     a0 = data, d0.l = bytes: d0 = the TOC's sum of them.
; A mounted drive whose disk-change latch drops gives TE_CHANGED (the table is dropped: mount
; again); an unmounted drive steps to release the latch and gives TE_NODISK if it stays low.

TL_RAWW		= 7040			; words read per track (a revolution + a sector, as mfm.s)
TL_RAWS		= 6560			; the first try's words: a revolution + 3.6 % (a disk whose short read misses a
					; sector's header is read with TL_RAWW until it is mounted again or changed)
TL_TRIES	= 12			; tries per track; track 0 found again before every 4th (session 30; was 5)
TL_TOCBLK	= 2			; the file table's first block (blocks 0-1: the bootblock)
TL_TOCBLKS	= 4			; its most blocks (2-5: all on track 0, read in one go)
TL_TOCSZ	= TL_TOCBLKS*512
TL_TOCMAX	= (TL_TOCSZ-32)/16	; 126 files
TL_NBLK		= 1760

TE_TIMEOUT	= 1			; no DSKBLK within 1 s
TE_READ		= 2			; a sector wanted still bad after TL_TRIES tries
TE_NODISK	= 3
TE_TRK0		= 4			; no track 0 signal within 90 steps
TE_TOC		= 5			; no file table, or a bad one
TE_RANGE	= 6			; blocks past the disk, or a file index past the table
TE_SUM		= 7			; a file's sum differs from its table entry
TE_CHANGED	= 8			; the mounted disk has left the drive
TE_NOTMNT	= 9			; tl_file on a drive with no table read
TE_NOFILE	= 10			; tl_find: no file with that id in the table

tl_CIAA_PRA	= $bfe001		; in:  5 /DSKRDY, 4 /DSKTRACK0, 3 /DSKPROT, 2 /DSKCHANGE
tl_CIAB_PRB	= $bfd100		; out: 7 /MTR, 6-3 /SEL3-0, 2 /SIDE, 1 DIR, 0 /STEP
tl_CIAB_DDRB	= $bfd300
tl_CUST		= $dff000
tl_VHPOSR	= $006
tl_INTREQR	= $01e
tl_DSKPTH	= $020
tl_DSKLEN	= $024
tl_DSKSYNC	= $07e
tl_DMACON	= $096
tl_INTREQ	= $09c
tl_ADKCON	= $09e

; ---------------------------------------------------------------- waits (beam lines)
tl_lines:				; d0.l = lines (64 us each); preserves all but d0
	ifd	TL_YIELD		; (M6-5, bank.s's overlap) the wait yields to the includer's tl_yield, timed by
	movem.l	d1-d2,-(sp)		; CIA-B's TOD (lines counted), which a long yield cannot make miss
	move.l	d0,d2
	bsr.s	tl_tod
	move.l	d0,d1
.y:	bsr	tl_yield
	bsr.s	tl_tod
	sub.l	d1,d0
	and.l	#$ffffff,d0
	cmp.l	#$800000,d0		; session 30: a count before the start (a bad read): not elapsed
	bhs.s	.y
	cmp.l	d2,d0
	blo.s	.y
	movem.l	(sp)+,d1-d2
	rts
; tl_tod: d0.l = CIA-B's TOD (24 bits). Session 30: read twice until the second read is 0 .. TL_TODJ-1 lines after
; the first (the 8520's TODMED counter reads $1000 low for a couple of cycles at a carry out of its low nibble; one
; such read ended a wait at once: the drive's steps, settle and motor waits). All but d0 kept.
TL_TODJ		= 16
tl_tod:	movem.l	d1-d2,-(sp)
.r:	bsr.s	tl_tod1
	move.l	d0,d1
	bsr.s	tl_tod1
	move.l	d0,d2
	sub.l	d1,d2
	and.l	#$ffffff,d2
	cmp.l	#TL_TODJ,d2
	blo.s	.ok
	ifd	TL_TODLOG
	bsr.s	tl_todlg
	endc
	bra.s	.r
.ok:	movem.l	(sp)+,d1-d2
	rts
tl_tod1:
	moveq	#0,d0
	move.b	$bfda00,d0		; the high byte latches the three, the low byte frees them
	lsl.w	#8,d0
	move.b	$bfd900,d0
	lsl.l	#8,d0
	move.b	$bfd800,d0
	rts
	ifd	TL_TODLOG
; a test build: each rejected pair (d1 the first read, d0 the second) at TL_TLOG+4 (32 x 8 bytes), the count at
; TL_TLOG (.w), 'TODL' at TL_TLOG-4 (the log's first use clears the count).
TL_TLOG		= $083DFC
tl_todlg:
	movem.l	d2/a0,-(sp)
	lea	TL_TLOG,a0
	cmp.l	#'TODL',-4(a0)
	beq.s	.c
	move.l	#'TODL',-4(a0)
	clr.w	(a0)
.c:	move.w	(a0),d2
	addq.w	#1,(a0)
	cmp.w	#32,d2
	bhs.s	.x
	lsl.w	#3,d2
	lea	4(a0,d2.w),a0
	move.l	d1,(a0)+
	move.l	d0,(a0)
.x:	movem.l	(sp)+,d2/a0
	rts
	endc
	endc
	movem.l	d1/a0,-(sp)
	lea	tl_CUST+tl_VHPOSR,a0
.l:	move.b	(a0),d1
.w:	cmp.b	(a0),d1
	beq	.w
	subq.l	#1,d0
	bgt	.l
	movem.l	(sp)+,d1/a0
	rts
tl_ms:					; d0.l = ms (16 lines each)
	lsl.l	#4,d0
	bra	tl_lines

; ---------------------------------------------------------------- drive
tl_prbw:
	move.b	tl_prb,tl_CIAB_PRB
	rts

tl_sel:
	cmp.w	tl_drv,d0
	beq	.same
	movem.l	d1-d2/a0,-(sp)
	move.w	d0,d2
	move.b	#$ff,tl_CIAB_DDRB
	move.b	#$ff,tl_CIAB_PRB	; nothing selected
	move.w	tl_drv,d1
	bmi	.on
	moveq	#8,d0			; the drive selected before: /MTR high latched by its /SEL low
	lsl.b	d1,d0
	not.b	d0
	move.b	d0,tl_CIAB_PRB
	move.b	#$ff,tl_CIAB_PRB
.on:	move.b	#$7f,tl_CIAB_PRB	; /MTR low ...
	moveq	#8,d0
	lsl.b	d2,d0
	eor.b	#$7f,d0			; ... latched by this drive's /SEL low; side 0, /STEP high
	lea	tl_dirs,a0
	tst.b	(a0,d2.w)
	bne	.d
	bclr	#1,d0			; DIR as this drive last stepped (in)
.d:	move.b	d0,tl_CIAB_PRB
	move.b	d0,tl_prb
	move.w	d2,tl_drv
	move.l	#500*16,d1		; DSKRDY, at most 500 ms
.r:	btst	#5,tl_CIAA_PRA
	beq	.rd
	moveq	#1,d0
	bsr	tl_lines
	subq.l	#1,d1
	bne	.r
.rd:	moveq	#20,d0			; a little more after DSKRDY
	bsr	tl_ms
	movem.l	(sp)+,d1-d2/a0
.same:	moveq	#0,d0
	rts

tl_stop:
	ifd	WHD
	rts				; w234: no drives under WHDLoad
	endc
	move.l	d1,-(sp)
	move.w	#$4000,tl_CUST+tl_DSKLEN
	move.w	tl_drv,d1
	bmi	.x
	move.b	#$ff,tl_CIAB_PRB
	moveq	#8,d0
	lsl.b	d1,d0
	not.b	d0
	move.b	d0,tl_CIAB_PRB		; /MTR high latched by its /SEL low: motor off
	move.b	#$ff,tl_CIAB_PRB
	move.b	#$ff,tl_prb
	move.w	#-1,tl_drv
.x:	move.l	(sp)+,d1
	moveq	#0,d0
	rts

; d0.b = 0: inward (higher cylinders), $ff: outward. 18 ms after a change. Preserves all but d0.
	ifnd	WHD			; s36 whdfit: the floppy's routines (WHDLoad reads the files: tl_whd)
tl_setdir:
	movem.l	d1/a0,-(sp)
	bclr	#1,tl_prb
	tst.b	d0
	beq	.b
	bset	#1,tl_prb
.b:	bsr	tl_prbw
	lea	tl_dirs,a0
	move.w	tl_drv,d1
	cmp.b	(a0,d1.w),d0
	beq	.x
	move.b	d0,(a0,d1.w)
	moveq	#18,d0
	bsr	tl_ms
.x:	movem.l	(sp)+,d1/a0
	rts

; one step pulse, then d0.l ms. Preserves all but d0.
tl_step:
	bclr	#0,tl_prb
	bsr	tl_prbw
	bset	#0,tl_prb
	bsr	tl_prbw
	bra	tl_ms

; the selected drive to track 0: d0 = 0 or TE_TRK0 (flags set)
tl_home:
	movem.l	d1/a0,-(sp)
	moveq	#0,d0			; one step in: releases the disk-change latch if a disk is in
	bsr	tl_setdir
	moveq	#4,d0
	bsr	tl_step
	moveq	#-1,d0
	bsr	tl_setdir
	moveq	#90,d1			; at most 90 steps out to track 0
.l:	btst	#4,tl_CIAA_PRA		; /DSKTRACK0
	beq	.t0
	moveq	#4,d0
	bsr	tl_step
	dbf	d1,.l
	moveq	#TE_TRK0,d0
	bra	.x
.t0:	moveq	#15,d0			; settle
	bsr	tl_ms
	lea	tl_cyls,a0
	move.w	tl_drv,d1
	add.w	d1,d1
	clr.w	(a0,d1.w)
	moveq	#0,d0
.x:	movem.l	(sp)+,d1/a0
	tst.l	d0
	rts

; d0.w = track: seek its cylinder on the selected drive, select its head. d0 = 0 or TE_TRK0.
tl_seek:
	movem.l	d1-d3/a0,-(sp)
	move.w	d0,d3			; the track
	lea	tl_cyls,a0
	move.w	tl_drv,d1
	add.w	d1,d1
	add.w	d1,a0			; this drive's cylinder (-1: unknown)
	move.w	d3,d2
	lsr.w	#1,d2			; the cylinder wanted
	move.w	(a0),d1
	bpl	.k
	bsr	tl_home
	bne	.x
	moveq	#0,d1
.k:	cmp.w	d1,d2
	beq	.side
	blo	.out
	moveq	#0,d0
	bsr	tl_setdir
	sub.w	d1,d2			; steps in
	bra	.st
.out:	moveq	#-1,d0
	bsr	tl_setdir
	exg	d1,d2
	sub.w	d1,d2			; steps out
.st:	move.w	#-1,(a0)		; unknown until every step is done
	subq.w	#1,d2
.sl:	moveq	#3,d0
	bsr	tl_step
	dbf	d2,.sl
	moveq	#15,d0			; settle
	bsr	tl_ms
	move.w	d3,d0
	lsr.w	#1,d0
	move.w	d0,(a0)
.side:	bset	#2,tl_prb		; /SIDE high: lower head (side 0)
	btst	#0,d3
	beq	.s0
	bclr	#2,tl_prb		; upper head (side 1)
.s0:	bsr	tl_prbw
	moveq	#1,d0
	bsr	tl_ms
	moveq	#0,d0
.x:	movem.l	(sp)+,d1-d3/a0
	tst.l	d0
	rts

; the selected drive's disk-change latch. d0 = 0 (the disk stayed in, or an unmounted drive
; has a disk once a step released the latch), TE_CHANGED (a mounted disk left: its table is
; dropped) or TE_NODISK / TE_TRK0. A low latch also drops the track cache.
tl_chk:
	btst	#2,tl_CIAA_PRA		; /DSKCHANGE high: the disk has stayed in
	bne	.ok
	movem.l	d1/a0,-(sp)
	move.w	#-1,tl_ckey
	move.w	tl_drv,d1
	lea	tl_lng,a0
	clr.b	(a0,d1.w)
	lea	tl_mnt,a0
	tst.b	(a0,d1.w)
	beq	.h
	clr.b	(a0,d1.w)
	moveq	#TE_CHANGED,d0
	bra	.x
.h:	bsr	tl_home			; the step in releases the latch if a disk is in
	bne	.x
	moveq	#0,d0
	btst	#2,tl_CIAA_PRA
	bne	.x
	moveq	#TE_NODISK,d0
.x:	movem.l	(sp)+,d1/a0
	tst.l	d0
	rts
.ok:	moveq	#0,d0
	rts

; ---------------------------------------------------------------- DMA
; d0.w = DSKLEN ($8000 | words): waits for DSKBLK, at most 1 s. d0 = 0 or TE_TIMEOUT.
tl_dma:
	movem.l	d1/a0,-(sp)
	lea	tl_CUST,a0
	move.w	#$8210,tl_DMACON(a0)	; DMAEN | DSKEN
	move.w	#$0002,tl_INTREQ(a0)
	move.w	#$0002,tl_INTREQ(a0)
	move.w	d0,tl_DSKLEN(a0)
	move.w	d0,tl_DSKLEN(a0)	; the second write starts the transfer
	move.l	#15625+2000,d1		; 1 s (+ margin) in lines
.w:	btst	#1,tl_INTREQR+1(a0)	; DSKBLK
	bne	.ok
	moveq	#1,d0
	bsr	tl_lines
	subq.l	#1,d1
	bne	.w
	moveq	#TE_TIMEOUT,d1
	bra	.off
.ok:	moveq	#0,d1
.off:	move.w	#$4000,tl_DSKLEN(a0)
	move.w	#$0002,tl_INTREQ(a0)
	move.l	d1,d0
	movem.l	(sp)+,d1/a0
	tst.l	d0
	rts

; ---------------------------------------------------------------- one track
; d6.w = track, d5.w = the sectors wanted (mask); the drive is selected. Reads until TL_TRK holds
; them all (tl_cmask), at most TL_TRIES tries. d0 = 0 or TE_*. Preserves all but d0.
tl_rtrk:
	movem.l	d1-d7/a0-a5,-(sp)
	bsr	tl_chk			; first: a low latch drops the cache
	bne	.x
	move.w	tl_drv,d0
	lsl.w	#8,d0
	or.w	d6,d0			; the cache key: drive, track
	cmp.w	tl_ckey,d0
	beq	.hit
	move.w	d0,tl_ckey
	clr.w	tl_cmask
.hit:	move.w	tl_cmask,d0
	and.w	d5,d0
	cmp.w	d5,d0
	beq	.ok			; all there already
	move.w	d6,d0
	bsr	tl_seek
	bne	.x
	moveq	#TL_TRIES-1,d7
.try:	bsr	tl_chk
	bne	.x
	lea	tl_CUST,a0
	move.w	#$4000,tl_DSKLEN(a0)
	move.w	#$7f00,tl_ADKCON(a0)	; precompensation, MFMPREC, UARTBRK, WORDSYNC, MSBSYNC, FAST
	move.w	#$9500,tl_ADKCON(a0)	; MFMPREC, WORDSYNC, FAST
	move.w	#$4489,tl_DSKSYNC(a0)
	move.w	#$4489,TL_RAW		; a sync word in front: when DSKLEN is written between a
	move.l	#TL_RAW+2,tl_DSKPTH(a0)	; sector's two sync words the DMA starts at its info long
	move.w	#TL_RAWW,d0
	cmp.w	#TL_TRIES-1,d7		; the first try: TL_RAWS, unless this disk needs more
	bne	.len
	lea	tl_lng,a1
	move.w	tl_drv,d1
	tst.b	(a1,d1.w)
	bne	.len
	move.w	#TL_RAWS,d0
.len:	move.w	d0,tl_rlen
	or.w	#$8000,d0
	bsr	tl_dma
	moveq	#TE_TIMEOUT,d4		; (the result if this was the last try)
	tst.l	d0
	bne	.again
	ifd	TL_FAULT
	bsr	tl_fault
	endc
	move.w	d6,d0
	bsr	tl_decode		; ors the good sectors into tl_cmask
	move.w	tl_cmask,d0
	and.w	d5,d0
	cmp.w	d5,d0
	beq	.ok
	moveq	#TE_READ,d4
	cmp.w	#TL_RAWS,tl_rlen		; a short read that missed a sector's header: this
	bne	.again			; disk's tracks are longer (a slow writer): read long from now on
	move.w	tl_seen,d0
	or.w	tl_cmask,d0
	cmp.w	#$7ff,d0
	beq	.again
	lea	tl_lng,a1
	move.w	tl_drv,d1
	st	(a1,d1.w)
.again:	move.w	tl_tries,d0		; the log: the first 8 failed tries of this tl_read
	cmp.w	#8,d0
	bhs	.nolog
	lea	tl_flog,a1
	lsl.w	#3,d0
	add.w	d0,a1
	move.w	d6,(a1)+
	move.w	tl_rlen,(a1)+
	move.w	tl_seen,(a1)+
	move.w	tl_cmask,(a1)+
.nolog:	addq.w	#1,tl_tries
	move.w	d6,tl_rlast
	subq.w	#1,d7
	bmi	.out			; that was the last try
	move.w	d7,d0			; every 4th try (8, 4, 0 left; session 30): if a step was lost the head is
	and.w	#3,d0			; on another cylinder; find track 0 and seek again
	bne	.try
	lea	tl_cyls,a0
	move.w	tl_drv,d0
	add.w	d0,d0
	move.w	#-1,(a0,d0.w)
	move.w	d6,d0
	bsr	tl_seek
	beq	.try
	bra	.x
.out:	move.l	d4,d0
	bra	.x
.ok:	moveq	#0,d0
.x:	movem.l	(sp)+,d1-d7/a0-a5
	tst.l	d0
	rts

; d0.w = track: decode every good sector of TL_RAW not yet in tl_cmask into TL_TRK and or its
; bit into tl_cmask. Preserves all but d0.
tl_decode:
	movem.l	d1-d7/a0-a4,-(sp)
	move.w	d0,d4			; the track expected
	lea	TL_RAW,a0
	moveq	#0,d1
	move.w	tl_rlen,d1
	add.l	d1,d1
	lea	2(a0,d1.l),a1
	lea	-1080(a1),a1		; the last start a whole sector fits after
	lea	TL_TRK,a2
	move.w	tl_cmask,d7
	clr.w	tl_seen
	move.l	#$55555555,d5
.find:	cmp.l	a1,a0
	bhi	.x
	cmp.w	#$4489,(a0)+
	bne	.find
.sk:	cmp.l	a1,a0
	bhi	.x
	cmp.w	#$4489,(a0)
	bne	.hdr
	addq.l	#2,a0
	bra	.sk
.hdr:	move.l	(a0),d0			; the info long: $FF, track, sector, sectors to the gap
	and.l	d5,d0
	add.l	d0,d0
	move.l	4(a0),d1
	and.l	d5,d1
	or.l	d1,d0
	move.l	d0,d1
	rol.l	#8,d1
	cmp.b	#$ff,d1			; format
	bne	.find
	move.l	d0,d1
	swap	d1
	cmp.b	d4,d1			; track
	bne	.find
	move.w	d0,d3
	lsr.w	#8,d3			; sector
	cmp.w	#11,d3
	bhs	.find
	btst	d3,d7
	bne	.next			; decoded by an earlier try
	move.l	a0,a3
	moveq	#0,d1			; header checksum: XOR of the 10 longs (info, label), masked
	moveq	#10-1,d2
	move.l	a3,a4
.hc:	move.l	(a4)+,d0
	eor.l	d0,d1
	dbf	d2,.hc
	and.l	d5,d1
	move.l	(a4)+,d0		; the stored header checksum (odd, even)
	and.l	d5,d0
	add.l	d0,d0
	move.l	(a4)+,d2
	and.l	d5,d2
	or.l	d2,d0
	cmp.l	d0,d1
	bne	.find
	move.w	tl_seen,d0		; a good header
	bset	d3,d0
	move.w	d0,tl_seen
	move.l	(a4)+,d6		; the stored data checksum
	and.l	d5,d6
	add.l	d6,d6
	move.l	(a4)+,d2
	and.l	d5,d2
	or.l	d2,d6
	moveq	#0,d1			; the data checksum over the 256 data longs
	move.w	#256-1,d2
.dc:	move.l	(a4)+,d0
	eor.l	d0,d1
	dbf	d2,.dc
	and.l	d5,d1
	cmp.l	d6,d1
	bne	.find
	lea	56(a3),a4		; odd longs; the even longs follow 512 bytes later
	move.w	d3,d0
	mulu	#512,d0
	lea	(a2,d0.l),a3
	moveq	#128-1,d2
.dd:	move.l	(a4),d0
	and.l	d5,d0
	add.l	d0,d0
	move.l	512(a4),d1
	and.l	d5,d1
	or.l	d1,d0
	move.l	d0,(a3)+
	addq.l	#4,a4
	dbf	d2,.dd
	bset	d3,d7
.next:	lea	1080(a0),a0		; past this sector (the next sync search goes on from here)
	bra	.find
.x:	move.w	d7,tl_cmask
	movem.l	(sp)+,d1-d7/a0-a4
	rts

	ifd	TL_FAULT
; test builds: the first read of track TL_FAULT gets the data of every copy of sector TL_FSEC in
; TL_RAW damaged (one long of its odd data bits flipped): that try fails the sector's checksum.
tl_fault:
	cmp.w	#TL_FAULT,d6
	bne	.x
	tst.b	tl_flt
	bne	.x
	st	tl_flt
	movem.l	d0-d2/a0-a1,-(sp)
	lea	TL_RAW,a0
	moveq	#0,d1
	move.w	tl_rlen,d1
	add.l	d1,d1
	lea	2(a0,d1.l),a1
	lea	-1080(a1),a1
	move.l	#$55555555,d2
.f:	cmp.l	a1,a0
	bhi	.d
	cmp.w	#$4489,(a0)+
	bne	.f
	cmp.w	#$4489,(a0)
	beq	.f			; the second sync word: the next pass steps over it
	move.l	(a0),d0			; the info long
	and.l	d2,d0
	add.l	d0,d0
	move.l	4(a0),d1
	and.l	d2,d1
	or.l	d1,d0
	lsr.w	#8,d0
	cmp.b	#TL_FSEC,d0
	bne	.f
	eor.l	d2,56+64(a0)		; a long of this copy's odd data bits
	addq.w	#1,tl_fhit
	bra	.f
.d:	movem.l	(sp)+,d0-d2/a0-a1
.x:	rts
	endc

; ---------------------------------------------------------------- reads
tl_read:
	movem.l	d1-d7/a0-a5,-(sp)
	clr.w	tl_tries
	move.l	a0,a2			; the destination cursor
	move.l	d2,d4			; bytes left
	beq	.ok
	move.l	d2,d3
	add.l	#511,d3
	lsr.l	#8,d3
	lsr.l	#1,d3
	add.l	d1,d3			; the block after the last
	cmp.l	#TL_NBLK,d3
	bhi	.range
	bsr	tl_sel
	move.l	d1,d7			; the next block
.trk:	move.l	d7,d0
	divu	#11,d0
	move.w	d0,d6			; the track
	swap	d0
	move.w	d0,d3			; its first sector wanted
	move.l	d4,d0
	add.l	#511,d0
	lsr.l	#8,d0
	lsr.l	#1,d0			; blocks left
	moveq	#11,d1
	sub.w	d3,d1			; sectors to the track's end
	cmp.l	d1,d0
	bhs	.n
	move.l	d0,d1
.n:	moveq	#1,d5			; the mask: d1 sectors from d3 on
	lsl.w	d1,d5
	subq.w	#1,d5
	lsl.w	d3,d5
	bsr	tl_rtrk
	bne	.x
	move.w	d3,d0
	mulu	#512,d0
	lea	TL_TRK,a1
	add.l	d0,a1
	move.w	d1,d0
	mulu	#512,d0
	cmp.l	d4,d0
	bls	.c
	move.l	d4,d0
.c:	sub.l	d0,d4
	bsr	tl_copy
	add.l	d1,d7
	tst.l	d4
	bne	.trk
.ok:	moveq	#0,d0
	bra	.x
.range:	moveq	#TE_RANGE,d0
.x:	movem.l	(sp)+,d1-d7/a0-a5
	tst.l	d0
	rts

; d0.l bytes from a1 (long aligned) to a2 (even); a1 / a2 advanced. Preserves d0.
tl_copy:
	move.l	d0,-(sp)
	lsr.l	#2,d0
	bra	.le
.l:	move.l	(a1)+,(a2)+
.le:	dbf	d0,.l
	move.l	(sp),d0
	and.w	#3,d0
	bra	.be
.b:	move.b	(a1)+,(a2)+
.be:	dbf	d0,.b
	move.l	(sp)+,d0
	rts

	endc				; s36 whdfit: ifnd WHD
tl_mount:
	ifd	WHD
	moveq	#0,d2			; w234: WHDLoad: every file in one drawer, 'mounted' as the disk the loader wants
	move.w	tl_wdisk,d2
	move.l	#BK_SET,d1
	moveq	#0,d0
	rts
	else				; s36 whdfit: the floppy's body (dead under WHD)
	movem.l	d3/a0-a1,-(sp)
	move.w	d0,d3
	lea	tl_mnt,a0
	clr.b	(a0,d3.w)
	lea	tl_lng,a0
	clr.b	(a0,d3.w)
	move.w	#-1,tl_ckey		; read it again: the disk may be another
	lea	tl_tocs,a0
	move.w	d3,d1
	mulu	#TL_TOCSZ,d1
	add.l	d1,a0
	move.l	#TL_TOCBLK,d1
	move.l	#TL_TOCSZ,d2		; its most blocks (what follows a shorter table is file data)
	bsr	tl_read
	bne	.x
	cmp.l	#'MUGT',(a0)
	bne	.bad
	cmp.w	#2,4(a0)
	bne	.bad
	move.w	16(a0),d1		; its blocks: 1-TL_TOCBLKS
	beq	.bad
	cmp.w	#TL_TOCBLKS,d1
	bhi	.bad
	lsl.w	#5,d1			; blocks x 32 - 2 = its most files
	subq.w	#2,d1
	cmp.w	6(a0),d1
	blo	.bad
	moveq	#0,d0
	move.l	a0,a1
	move.w	16(a0),d1
	lsl.w	#7,d1			; blocks x 128 longs
	subq.w	#1,d1
.s:	add.l	(a1)+,d0
	dbf	d1,.s
	tst.l	d0
	bne	.bad
	lea	tl_mnt,a1
	st	(a1,d3.w)
	move.l	8(a0),d1
	moveq	#0,d2
	move.w	12(a0),d2
	moveq	#0,d0
	bra	.x
.bad:	moveq	#TE_TOC,d0
.x:	movem.l	(sp)+,d3/a0-a1
	tst.l	d0
	rts

	endc
tl_file:
	ifd	WHD
	moveq	#4,d0
	bra	tl_whd
	else				; s36 whdfit: the floppy's body (dead under WHD)
	movem.l	d2-d3/a0-a1,-(sp)
	move.w	d0,d3
	lea	tl_mnt,a1
	tst.b	(a1,d3.w)
	beq	.nm
	lea	tl_tocs,a1
	move.w	d3,d0
	mulu	#TL_TOCSZ,d0
	add.l	d0,a1
	cmp.w	6(a1),d1
	bhs	.rg
	lsl.w	#4,d1
	lea	32(a1,d1.w),a1		; the entry
	move.w	d3,d0
	move.l	4(a1),d1
	move.l	8(a1),d2
	bsr	tl_read
	bne	.x
	move.l	d2,d0
	bsr	tl_sum
	cmp.l	12(a1),d0
	bne	.sum
	move.l	d2,d1
	moveq	#0,d0
	bra	.x
.nm:	moveq	#TE_NOTMNT,d0
	bra	.x
.rg:	moveq	#TE_RANGE,d0
	bra	.x
.sum:	moveq	#TE_SUM,d0
.x:	movem.l	(sp)+,d2-d3/a0-a1
	tst.l	d0
	rts

	endc
	ifd	WHD
; wbb (session 35): a converted install's head / body (src/whd/mug.s +16 / +20): tl_whead: d1.w the index, a0 the
; destination -> its first 8 bytes; tl_wbody: d1.w the index, a0 the destination, d4.l the room -> the bytes from
; offset 8 (at most d4), d1.l their count. d0 = 0 (flags set); all but d0 / d1 kept.
tl_whead:
	moveq	#16,d0
	bra.s	tl_whd
tl_wbody:
	moveq	#20,d0			; (into tl_whd)
; w234: the slave's service table (load.s whd_svc; src/whd/mug.s): +0 find: d1.l id -> d0 0 / TE_NOFILE,
; d1.l index; +4 load: d1.w index, a0 destination -> d0 0, d1.l bytes (a failed read: WHDLoad's requester,
; WHDLF_NoError); +8 / +12: COP1LC / COP2LC as the slave's switch call-back writes them back (an OS switch
; leaves WHDLoad's copper list; the HAL's copper writes only the low words). All but d0 / d1 kept.
tl_whd:	movem.l	d2-d7/a0-a6,-(sp)
	move.l	whd_svc,a5
	tst.w	d0
	beq.s	.c
	move.l	ld_pic,d2		; session 35: the loading picture's list while it shows (load.s er_on)
	bne.s	.s
	move.l	MAP_R_EXPORT+EX_CUR+ES_LIST,d2	; the shown display list (A or B), the boot screen (er_on), else none
	tst.b	ld_bpatch
	beq.s	.l
	move.l	ld_band-LD_BANDN*4,d3	; w234d: ld_bpatch is also the band's (ld_band_on): its first instruction in
	cmp.l	MAP_COP_IDLE+4,d3	; the idle block = the game's own list under it; else er_on's (boot, crash)
	beq.s	.l
	move.l	#LD_COP,d2
	bra.s	.s
.l:	cmp.l	#MAP_COP_LIST_A,d2
	beq.s	.s
	cmp.l	#MAP_COP_LIST_B,d2
	beq.s	.s
	moveq	#0,d2
.s:	move.l	d2,8(a5)
	move.l	#MAP_COP_IDLE,12(a5)
.c:
	ifnd	WHDKEYOFF
	move.w	d0,d7			; deferred 292: the service called
	endc
	jsr	(a5,d0.w)
	ifnd	WHDKEYOFF		; deferred 292 (hw34 W3): a key released while WHDLoad had switched to the
	tst.w	d7			; system is never seen up (its event went to the system): the keys' bitmap
	beq.s	.k			; cleared after every call but find (no switch); a key still held reads up
	lea	KEY_BASE,a0		; until pressed again. --define WHDKEYOFF: the old code
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)
.k:
	endc
	movem.l	(sp)+,d2-d7/a0-a6
	tst.l	d0
	rts
	endc
tl_find:
	ifd	WHD
	moveq	#0,d0
	bra.s	tl_whd
	endc
	movem.l	d2/a0,-(sp)
	lea	tl_mnt,a0
	tst.b	(a0,d0.w)
	beq	.nm
	lea	tl_tocs,a0
	move.w	d0,d2
	mulu	#TL_TOCSZ,d2
	add.l	d2,a0
	move.w	6(a0),d2		; files
	lea	32(a0),a0
	moveq	#0,d0			; index
	bra	.e
.l:	cmp.l	(a0),d1
	beq	.f
	lea	16(a0),a0
	addq.w	#1,d0
.e:	cmp.w	d2,d0
	blo	.l
	moveq	#TE_NOFILE,d0
	bra	.x
.f:	move.l	d0,d1
	moveq	#0,d0
	bra	.x
.nm:	moveq	#TE_NOTMNT,d0
.x:	movem.l	(sp)+,d2/a0
	tst.l	d0
	rts

tl_sum:
	movem.l	d1-d3/a0,-(sp)
	move.l	d0,d3
	moveq	#0,d1
	move.l	d3,d2
	lsr.l	#2,d2
	bra	.le
.l:	add.l	(a0)+,d1
.le:	subq.l	#1,d2
	bpl	.l
	and.w	#3,d3
	bra	.be
.b:	moveq	#0,d0
	move.b	(a0)+,d0
	add.l	d0,d1
.be:	dbf	d3,.b
	move.l	d1,d0
	movem.l	(sp)+,d1-d3/a0
	rts

; ---------------------------------------------------------------- state
tl_drv:		dc.w	-1		; the drive selected (-1: none)
tl_cyls:	dc.w	-1,-1,-1,-1	; each drive's cylinder under the heads (-1: unknown)
tl_ckey:	dc.w	-1		; the track in TL_TRK: drive << 8 | track (-1: none)
tl_cmask:	dc.w	0		; its sectors decoded
tl_tries:	dc.w	0		; tries that failed in the last tl_read
tl_rlast:	dc.w	-1		; the track of the last failed try
tl_fhit:	dc.w	0		; (TL_FAULT) sector copies damaged
tl_rlen:	dc.w	TL_RAWW		; the words of the last DMA
tl_seen:	dc.w	0		; sectors with a good header in the last buffer decoded
tl_prb:		dc.b	$ff		; shadow of CIA-B port B
tl_flt:		dc.b	0		; (TL_FAULT) the fault was planted
tl_dirs:	dc.b	-1,-1,-1,-1	; each drive's last step direction ($ff out, 0 in)
tl_mnt:		dc.b	0,0,0,0		; each drive's table read and not changed since
tl_lng:		dc.b	0,0,0,0		; each drive's disk needs TL_RAWW reads (its tracks are long)
	even
tl_flog:	ds.w	4*8		; the first 8 failed tries of the last tl_read: track, words read,
					; sectors with a good header, sectors decoded (tl_tries counts them all)
	ifd	TL_TOCS			; (M6-5) the includer's buffer, 4 x TL_TOCSZ bytes in any RAM: one it may reuse between
tl_tocs	= TL_TOCS		; loads if it mounts again (tl_mount) before the next tl_find / tl_file
	else
tl_tocs:	ds.b	4*TL_TOCSZ	; each drive's file table
	endc
