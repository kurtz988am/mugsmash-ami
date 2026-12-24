; Mug Smashers Amiga - benchmark disk: DF0 track read and write by the hardware (MFM, DD).
; Included by src/bench/bench.s. The OS is dead when this runs: no trackdisk.device. Runs
; with SR = $2700 and no interrupts; every wait polls the beam (one PAL line = 64 us), so the
; timing is the same on every CPU, the 68060 included.
;
; Sources for the timing and the register settings (docs/bench.md 6):
;   - Amiga Hardware Reference Manual, chapters "Disk Controller" (DSKLEN written twice to
;     start DMA, DSKSYNC, ADKCON, DSKBLK) and "CIA" (8520 port bits of the drive);
;   - AROS's open re-implementation of trackdisk.device (arch/m68k-amiga/devs/trackdisk):
;     step delay 3 ms, settle delay 15 ms, 18 ms after a change of step direction, motor-on
;     wait 500 ms, DMA timeout 1 s for DD, 2 ms after a write, ADKCON $9500 for reading
;     (MFMPREC, WORDSYNC, FAST) and $9100 for writing (MFMPREC, FAST, no sync wait), a track
;     written as a $AAAA gap followed by the 11 sectors, 13,630 bytes in all. We step 4 ms
;     while seeking track 0 (AROS: 3 ms), retry 3 times.
;   - Write precompensation as trackdisk.device's defaults have it: none below cylinder 40,
;     140 ns (ADKCON PRECOMP0) from cylinder 40 on.
;   - The AmigaDOS sector format: 2 words $AAAA, 2 sync words $4489, the info long ($FF,
;     track, sector, sectors to the gap), 16 label bytes, header and data checksums (XOR of
;     the odd/even longs, masked $55555555), 512 data bytes split into odd and even bits.
;
; API (all preserve d2-d7/a2-a6 unless noted; d0 = 0 or an FE_* code):
;   mfm_on        select DF0, motor on, wait for the drive (DSKRDY or 500 ms)
;   mfm_off       motor off, deselect
;   mfm_home      step in once (clears the disk-change latch), then out to track 0
;   mfm_present   d0 = 1 if a disk is in the drive (disk-change latch released). From then on
;                 (until mfm_on) a low latch means that this disk has left the drive: no step
;                 pulse is sent any more, so the latch stays low whatever is put in, and every
;                 seek, read and write gives FE_NODISK (mfm_chk)
;   mfm_wprot     d0 = 1 if the disk is write-protected
;   mfm_read      d0.w = track (0-159), a0 = 11 x 512 bytes (preserves a0-a6 too): decode every sector that reads
;                 correctly; d1.w = mask of the sectors read (bit n = sector n), d0 = 0 when
;                 all 11 are there, else FE_READ (or FE_TIMEOUT, FE_NODISK, FE_TRK0). 3 tries;
;                 before the last one the head goes back to track 0 and seeks again
;   mfm_write     d0.w = track, a0 = 11 x 512 bytes: encode, write, read back and compare;
;                 3 tries; d0 = 0 or FE_WRITE / FE_WPROT / FE_NODISK / FE_TRK0. The caller has
;                 just read this track (ffs.s), so no try of a write ever steps the head
;
; The track as written (MFM_TRKL longs, 13,632 bytes; a revolution is 12,668 bytes at 300 rpm
; with PAL's 1.97 us cells): 1,632 gap bytes, 11 x 1,088 sector bytes, 32 pad bytes, and the
; write gate then stays on for at most 21 more byte times (mfm_dma). The end of the write
; lands in its own gap. Sector 0 survives while sectors + pad + tail + 32 gap bytes in front
; of sector 0 (12,053 bytes) fit in a revolution: a drive up to 5.1 % fast. Nothing older
; survives while the 13,632 bytes cover a revolution: a drive up to 7.6 % slow.

MFM_RAWW	= 7040			; words read per track (14,080 bytes: a revolution + a sector);
					; BS_RAW holds a sync word in front of them (2 + 14,080 bytes)
MFM_GAPL	= 408			; gap longs ($AAAAAAAA) before sector 0 (1,632 bytes)
MFM_SECL	= 272			; longs per sector (1,088 bytes)
MFM_PADL	= 8			; zero-data longs after sector 10 (32 bytes)
MFM_TRKL	= MFM_GAPL+11*MFM_SECL+MFM_PADL	; 3,408 longs = 13,632 bytes written
MFM_TAIL	= 4			; lines the write gate stays on after DSKBLK (mfm_dma)
MFM_WRW		= MFM_TRKL*2		; 6,816 words
MFM_TRIES	= 3

CIAA_PRA_	= $bfe001		; in:  5 /DSKRDY, 4 /DSKTRACK0, 3 /DSKPROT, 2 /DSKCHANGE
CIAB_PRB_	= $bfd100		; out: 7 /MTR, 6-3 /SEL3-0, 2 /SIDE, 1 DIR, 0 /STEP
CIAB_DDRB_	= $bfd300
DSKPTH_		= $020
DSKLEN_		= $024
DSKSYNC_	= $07e
ADKCON_		= $09e
VHPOSR_		= $006

; ---------------------------------------------------------------- waits (beam lines)
; d0.l = lines to wait (64 us each). Preserves all but d0.
mfm_lines:
	movem.l	d1/a0,-(sp)
	lea	CUSTOM+VHPOSR_,a0
.l:	move.b	(a0),d1
.w:	cmp.b	(a0),d1
	beq	.w
	subq.l	#1,d0
	bgt	.l
	movem.l	(sp)+,d1/a0
	rts

; d0.l = milliseconds (16 lines = 1.024 ms each)
mfm_ms:
	lsl.l	#4,d0
	bra	mfm_lines

; ---------------------------------------------------------------- drive
mfm_prbw:				; write the shadow of CIA-B port B
	move.b	mfm_prb(pc),CIAB_PRB_
	rts

mfm_on:
	move.l	d1,-(sp)
	move.b	#$ff,CIAB_DDRB_
	move.b	#$ff,CIAB_PRB_		; nothing selected
	move.b	#$7f,CIAB_PRB_		; /MTR low ...
	move.b	#$77,CIAB_PRB_		; ... latched by /SEL0 low: DF0 selected, motor on
	move.b	#$77,mfm_prb		; lower head (side 0), direction out, /STEP high
	move.w	#-1,mfm_cyl
	st	mfm_dir			; last direction: out
	sf	mfm_arm
	move.l	#500*16,d1		; DSKRDY, at most 500 ms
.r:	btst	#5,CIAA_PRA_
	beq	.rd
	moveq	#1,d0
	bsr	mfm_lines
	subq.l	#1,d1
	bne	.r
.rd:	moveq	#20,d0			; a little more after DSKRDY
	bsr	mfm_ms
	move.l	(sp)+,d1
	moveq	#0,d0
	rts

mfm_off:
	move.w	#$4000,CUSTOM+DSKLEN_
	move.b	#$ff,CIAB_PRB_		; deselect
	move.b	#$f7,CIAB_PRB_		; /MTR high latched by /SEL0 low: motor off
	move.b	#$ff,CIAB_PRB_
	move.b	#$ff,mfm_prb
	rts

; d0.b = 0: inward (higher cylinders), $ff: outward
mfm_setdir:
	cmp.b	mfm_dir(pc),d0
	beq	.x
	move.b	d0,mfm_dir
	bclr	#1,mfm_prb
	tst.b	d0
	beq	.w
	bset	#1,mfm_prb
.w:	bsr	mfm_prbw
	moveq	#18,d0			; direction change
	bsr	mfm_ms
.x:	rts

; d0 = 0, or FE_NODISK (flags set): a disk was in at mfm_present and /DSKCHANGE is low now.
; The drive releases the latch only on a step pulse with a disk in, and mfm_step sends none
; while it is low: once the disk has left, a disk put in later is never read or written.
mfm_chk:
	moveq	#0,d0
	tst.b	mfm_arm
	beq	.x
	btst	#2,CIAA_PRA_
	bne	.x
	moveq	#FE_NODISK,d0
.x:	tst.l	d0
	rts

; one step pulse, then d0.l ms; d0 = 0, or FE_NODISK and no pulse (mfm_chk). Flags set.
mfm_step:
	move.l	d0,-(sp)
	bsr	mfm_chk
	bne	.gone
	bclr	#0,mfm_prb
	bsr	mfm_prbw
	bset	#0,mfm_prb
	bsr	mfm_prbw
	move.l	(sp)+,d0
	bsr	mfm_ms
	moveq	#0,d0
	rts
.gone:	addq.l	#4,sp
	tst.l	d0
	rts

; d0 = 0 or FE_TRK0 / FE_NODISK (flags set)
mfm_home:
	move.l	d1,-(sp)
	moveq	#0,d0			; one step in: releases the disk-change latch
	bsr	mfm_setdir
	moveq	#4,d0
	bsr	mfm_step
	bne	.x
	moveq	#-1,d0
	bsr	mfm_setdir
	moveq	#90,d1			; at most 90 steps out to track 0
.l:	btst	#4,CIAA_PRA_		; /DSKTRACK0
	beq	.t0
	moveq	#4,d0
	bsr	mfm_step
	bne	.x
	dbf	d1,.l
	moveq	#FE_TRK0,d0
	bra	.x
.t0:	moveq	#15,d0			; settle
	bsr	mfm_ms
	clr.w	mfm_cyl
	moveq	#0,d0
.x:	move.l	(sp)+,d1
	tst.l	d0
	rts

mfm_present:
	moveq	#0,d0
	sf	mfm_arm
	btst	#2,CIAA_PRA_		; /DSKCHANGE high: a disk is in
	beq	.x
	st	mfm_arm			; from here on a low latch means it has left (mfm_chk)
	moveq	#1,d0
.x:	rts

mfm_wprot:
	moveq	#0,d0
	btst	#3,CIAA_PRA_		; /DSKPROT low: protected
	bne	.x
	moveq	#1,d0
.x:	rts

; d0.w = track: seek its cylinder, select its head; d0 = 0 or FE_TRK0 / FE_NODISK (flags set)
mfm_seek:
	movem.l	d1-d3,-(sp)
	move.w	d0,d3			; the track
	move.w	d0,d2
	lsr.w	#1,d2			; cylinder
	move.w	mfm_cyl(pc),d1
	bpl	.k
	bsr	mfm_home		; position unknown
	bne	.x
	moveq	#0,d1
.k:	cmp.w	d1,d2
	beq	.side
	blo	.out
	moveq	#0,d0
	bsr	mfm_setdir
	sub.w	d1,d2			; steps in
	bra	.st
.out:	moveq	#-1,d0
	bsr	mfm_setdir
	exg	d1,d2
	sub.w	d1,d2			; steps out
.st:	subq.w	#1,d2
	move.w	#-1,mfm_cyl		; (unknown until every step is done)
.sl:	moveq	#3,d0
	bsr	mfm_step
	bne	.x
	dbf	d2,.sl
	moveq	#15,d0			; settle
	bsr	mfm_ms
	move.w	d3,d0
	lsr.w	#1,d0
	move.w	d0,mfm_cyl
.side:	bset	#2,mfm_prb		; /SIDE high: lower head (side 0)
	btst	#0,d3
	beq	.s0
	bclr	#2,mfm_prb		; upper head (side 1)
.s0:	bsr	mfm_prbw
	moveq	#1,d0
	bsr	mfm_ms
	moveq	#0,d0
.x:	movem.l	(sp)+,d1-d3
	tst.l	d0
	rts

; ---------------------------------------------------------------- DMA
; d0 = DSKLEN value (length | $8000 [| $4000 write]); waits for DSKBLK, at most 1 s.
; d0 = 0 or FE_TIMEOUT.
; A write: DSKBLK comes when the last word has been fetched, while Paula still holds words to
; send, and the hardware loses the last 3 bits sent (Hardware Reference Manual). So the track
; ends in MFM_PADL pad longs that may be cut, and DSKLEN (the write gate) stays on for
; MFM_TAIL lines after DSKBLK is seen: 0.19-0.32 ms after DSKBLK with the 1-line poll, 12 to
; 21 byte times; four words still inside Paula would take 8.
mfm_dma:
	move.l	a0,-(sp)
	move.w	d0,-(sp)		; (the DSKLEN value: bit 14 = write)
	lea	CUSTOM,a0
	move.w	#$8210,DMACON(a0)	; DMAEN | DSKEN
	move.w	#$0002,INTREQ(a0)
	move.w	#$0002,INTREQ(a0)
	move.w	d0,DSKLEN_(a0)
	move.w	d0,DSKLEN_(a0)		; the second write starts the transfer
	move.l	#15625+2000,d0		; 1 s (+ margin) in lines
.w:	btst	#1,INTREQR+1(a0)	; DSKBLK
	bne	.ok
	move.l	d0,-(sp)
	moveq	#1,d0
	bsr	mfm_lines
	move.l	(sp)+,d0
	subq.l	#1,d0
	bne	.w
	move.w	#$4000,DSKLEN_(a0)
	addq.l	#2,sp
	move.l	(sp)+,a0
	moveq	#FE_TIMEOUT,d0
	rts
.ok:	btst	#6,(sp)			; a write?
	beq	.off
	moveq	#MFM_TAIL,d0
	bsr	mfm_lines
.off:	move.w	#$4000,DSKLEN_(a0)
	move.w	#$0002,INTREQ(a0)
	addq.l	#2,sp
	move.l	(sp)+,a0
	moveq	#0,d0
	rts

; ---------------------------------------------------------------- read
mfm_read:
	st	mfm_rh			; before the last try: back to track 0 and seek again
mfm_rdv:				; (mfm_write's read-back: mfm_rh clear, it never steps)
	movem.l	d2-d7/a0-a5,-(sp)
	move.w	d0,d6			; track
	move.l	a0,a5			; destination
	moveq	#0,d7			; sectors decoded
	bsr	mfm_seek
	bne	.x
	moveq	#MFM_TRIES-1,d5
.try:	bsr	mfm_chk			; the disk has left the drive
	bne	.x
	lea	CUSTOM,a0
	move.w	#$4000,DSKLEN_(a0)
	move.w	#$7f00,ADKCON_(a0)	; precompensation, MFMPREC, UARTBRK, WORDSYNC, MSBSYNC, FAST
	move.w	#$9500,ADKCON_(a0)	; MFMPREC, WORDSYNC, FAST
	lea	BS_RAW,a1
	move.w	#$4489,(a1)		; a sync word in front: when DSKLEN is written between a
	move.w	(a1)+,DSKSYNC_(a0)	; sector's two sync words the DMA starts at its info long
	move.l	a1,DSKPTH_(a0)		; (BS_RAW+2. Through a1, kept over mfm_dma: mfm.s keeps its size)
	move.w	#$8000+MFM_RAWW,d0
	bsr	mfm_dma
	moveq	#FE_TIMEOUT,d4		; (the result if this was the last try)
	tst.l	d0
	bne	.again
	ifd	MFM_T229
	bsr	mfm_t229
	endc
	lea	-2(a1),a0		; BS_RAW: the decoder starts at the sync word
	lea	MFM_RAWW*2-1080(a1),a1	; last start a whole sector fits after
	move.l	a5,a2
	move.w	d6,d0
	move.w	d5,-(sp)		; mfm_decode trashes d5, the tries left
	bsr	mfm_decode		; ors the sectors into d7
	move.w	(sp)+,d5
	ifd	MFM_T229
	move.w	d7,mfm_t229m
	cmp.w	#$7ff,d7
	beq	.t229
	addq.w	#1,mfm_t229b
	move.w	d7,mfm_t229s
	move.w	mfm_t229f,mfm_t229g
.t229:
	endc
	cmp.w	#$7ff,d7
	beq	.ok
	moveq	#FE_READ,d4
.again:	subq.w	#1,d5
	bmi	.out			; that was the last try
	bne	.try
	tst.b	mfm_rh			; one try left: if a step was lost, the head is on another
	beq	.try			; cylinder; find track 0 and seek again
	move.w	#-1,mfm_cyl
	move.w	d6,d0
	bsr	mfm_seek
	beq	.try
	bra	.x			; no track 0, or the disk has left
.out:	move.l	d4,d0
	bra	.x
.ok:	moveq	#0,d0
.x:	move.w	d7,d1
	movem.l	(sp)+,d2-d7/a0-a5
	rts

; a0 = raw start, a1 = last start, a2 = 11 x 512 destination, d0.w = track, d7.w = mask
; (updated). Trashes d0-d5/a0-a4.
mfm_decode:
	move.l	#$55555555,d5
	move.w	d0,d4			; expected track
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
.hdr:	move.l	a0,a3			; info odd long
	move.l	(a3),d0
	and.l	d5,d0
	add.l	d0,d0
	move.l	4(a3),d1
	and.l	d5,d1
	or.l	d1,d0			; info
	move.l	d0,d1
	rol.l	#8,d1
	cmp.b	#$ff,d1			; format
	bne	.find
	move.l	d0,d1
	swap	d1
	cmp.b	d4,d1			; track
	bne	.find
	move.l	d0,d3
	lsr.w	#8,d3
	and.w	#$ff,d3			; sector
	cmp.w	#11,d3
	bhs	.find
	; header checksum: XOR of the 10 longs (info, label), masked
	moveq	#0,d1
	moveq	#10-1,d2
	move.l	a3,a4
.hc:	move.l	(a4)+,d0
	eor.l	d0,d1
	dbf	d2,.hc
	and.l	d5,d1
	move.l	(a4)+,d0		; stored header checksum (odd, even)
	and.l	d5,d0
	add.l	d0,d0
	move.l	(a4)+,d2
	and.l	d5,d2
	or.l	d2,d0
	cmp.l	d0,d1
	bne	.find
	move.l	(a4)+,d0		; stored data checksum
	and.l	d5,d0
	add.l	d0,d0
	move.l	(a4)+,d2
	and.l	d5,d2
	or.l	d2,d0
	move.l	d0,-(sp)
	moveq	#0,d1			; data checksum over the 256 data longs
	move.w	#256-1,d2
.dc:	move.l	(a4)+,d0
	eor.l	d0,d1
	dbf	d2,.dc
	and.l	d5,d1
	cmp.l	(sp)+,d1
	bne	.find
	; decode the data into sector d3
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
	lea	1080(a0),a0		; past this sector (the next sync search goes on from here)
	bra	.find
.x:	rts

	ifd	MFM_T229
; test builds (deferred 229): the words of every read are moved down so that they start at the
; first sector's info long, as when DSKLEN is written between that sector's two sync words, and
; the sector's second copy (a read is a revolution + a sector) is wiped: the buffer holds every
; sector once. mfm_t229n counts the reads changed so, mfm_t229k the second copies wiped.
MFM_T229B	= BS_RAW+2			; where the DMA starts
mfm_t229:
	movem.l	d0-d3/a0-a2,-(sp)
	lea	MFM_T229B,a0
	lea	MFM_T229B+MFM_RAWW*2,a2		; the end of the words read
	move.l	a0,a1
.f:	cmp.l	a2,a1
	bhs	.x			; no sync word: left as read
	cmp.w	#$4489,(a1)+
	bne	.f
.s:	cmp.l	a2,a1
	bhs	.x
	cmp.w	#$4489,(a1)
	bne	.m
	addq.l	#2,a1
	bra	.s
.m:	move.l	#$55555555,d2
	move.l	(a1),d0			; this sector's info long (odd bits, even bits)
	and.l	d2,d0
	move.l	4(a1),d1
	and.l	d2,d1
	move.l	d0,d3
	add.l	d3,d3
	or.l	d1,d3			; $ff, track, sector, sectors to the gap
	lsr.w	#8,d3
	and.w	#$ff,d3
	move.w	d3,mfm_t229f
.c:	move.w	(a1)+,(a0)+		; down to the DMA's start
	cmp.l	a2,a1
	blo	.c
.p:	cmp.l	a2,a0
	bhs	.w
	move.w	#$aaaa,(a0)+
	bra	.p
.w:	lea	MFM_T229B+8,a0		; the same info long again: wiped from there on
.w1:	lea	8(a0),a1
	cmp.l	a2,a1
	bhi	.n			; (no second copy)
	move.l	(a0),d3
	and.l	d2,d3
	cmp.l	d0,d3
	bne	.w2
	move.l	4(a0),d3
	and.l	d2,d3
	cmp.l	d1,d3
	beq	.w3
.w2:	addq.l	#2,a0
	bra	.w1
.w3:	move.w	#$aaaa,(a0)+
	cmp.l	a2,a0
	blo	.w3
	addq.w	#1,mfm_t229k
.n:	addq.w	#1,mfm_t229n
.x:	movem.l	(sp)+,d0-d3/a0-a2
	rts
	endc

; ---------------------------------------------------------------- write
mfm_write:
	movem.l	d1-d7/a0-a5,-(sp)
	move.w	d0,d6			; track
	move.l	a0,a5			; source
	bsr	mfm_wprot
	tst.l	d0
	beq	.wp
	moveq	#FE_WPROT,d0
	bra	.x
.wp:	move.w	d6,d0
	move.l	a5,a0
	bsr	mfm_encode
	moveq	#MFM_TRIES-1,d5
.try:	move.w	d6,d0
	bsr	mfm_seek		; (the head select; no step, see the API note)
	bne	.x
	bsr	mfm_chk			; the disk has left the drive: nothing more is written
	bne	.x
	lea	CUSTOM,a0
	move.w	#$4000,DSKLEN_(a0)
	move.w	#$7f00,ADKCON_(a0)	; (both precompensation bits off with the rest)
	move.w	#$9100,d0		; MFMPREC, FAST; no WORDSYNC
	cmp.w	#80,d6			; precompensation: none below cylinder 40, 140 ns
	blo	.np			; (PRECOMP0) from cylinder 40 on
	or.w	#$2000,d0
.np:	move.w	d0,ADKCON_(a0)
	move.l	#BS_WBUF,DSKPTH_(a0)
	move.w	#$c000+MFM_WRW,d0
	bsr	mfm_dma
	move.l	d0,d4
	move.w	#$7f00,ADKCON_(a0)	; the reader's setting again (no precompensation)
	move.w	#$9500,ADKCON_(a0)
	moveq	#2,d0			; after the write
	bsr	mfm_ms
	addq.l	#1,bn_tracks_w
	tst.l	d4
	bne	.next
	move.w	d6,d0			; read back and compare
	lea	BS_VTRACK,a0
	sf	mfm_rh
	bsr	mfm_rdv
	cmp.l	#FE_NODISK,d0
	beq	.x
	tst.l	d0
	bne	.next
	lea	BS_VTRACK,a0
	move.l	a5,a1
	move.w	#11*512/4-1,d0
.cmp:	cmpm.l	(a0)+,(a1)+
	bne	.next
	dbf	d0,.cmp
	moveq	#0,d0
	bra	.x
.next:	addq.l	#1,bn_wretry
	dbf	d5,.try
	moveq	#FE_WRITE,d0
.x:	movem.l	(sp)+,d1-d7/a0-a5
	rts

; d0.w = track, a0 = 11 x 512 bytes -> BS_WBUF (MFM_TRKL longs)
mfm_encode:
	movem.l	d0-d7/a0-a4,-(sp)
	move.l	#$55555555,d5
	move.w	d0,d4
	move.l	a0,a2			; data
	lea	BS_WBUF,a1
	move.w	#MFM_GAPL-1,d0
.g:	move.l	#$aaaaaaaa,(a1)+
	dbf	d0,.g
	moveq	#0,d3			; sector
.sec:	move.l	a1,a4			; pre-sync long of this sector
	clr.l	(a1)+			; (data 0; clocks below)
	move.l	#$44894489,(a1)+
	move.l	a1,a3			; info odd
	moveq	#-1,d0			; info: $FF, track, sector, sectors to the gap
	move.b	d4,d0
	lsl.w	#8,d0
	move.b	d3,d0
	lsl.l	#8,d0
	moveq	#11,d1
	sub.b	d3,d1
	move.b	d1,d0
	move.l	d0,d1
	lsr.l	#1,d0
	and.l	d5,d0
	move.l	d0,(a1)+
	and.l	d5,d1
	move.l	d1,(a1)+
	moveq	#8-1,d0			; label: 16 zero bytes
.lb:	clr.l	(a1)+
	dbf	d0,.lb
	moveq	#0,d1			; header checksum
	moveq	#10-1,d2
	move.l	a3,a0
.hc:	move.l	(a0)+,d0
	eor.l	d0,d1
	dbf	d2,.hc
	and.l	d5,d1
	clr.l	(a1)+			; odd part: 0
	move.l	d1,(a1)+
	addq.l	#8,a1			; data checksum: below
	; data: odd bits, then even bits
	move.l	a2,a0
	moveq	#128-1,d2
.od:	move.l	(a0)+,d0
	lsr.l	#1,d0
	and.l	d5,d0
	move.l	d0,(a1)+
	dbf	d2,.od
	move.l	a2,a0
	moveq	#128-1,d2
.ev:	move.l	(a0)+,d0
	and.l	d5,d0
	move.l	d0,(a1)+
	dbf	d2,.ev
	lea	512(a2),a2
	moveq	#0,d1			; data checksum
	lea	56(a3),a0
	move.w	#256-1,d2
.dc:	move.l	(a0)+,d0
	eor.l	d0,d1
	dbf	d2,.dc
	and.l	d5,d1
	clr.l	48(a3)
	move.l	d1,52(a3)
	; clock bits: the pre-sync long, then info .. data end (270 longs)
	move.l	a4,a0
	moveq	#1-1,d0
	bsr	mfm_clock
	move.l	a3,a0
	move.w	#270-1,d0
	bsr	mfm_clock
	addq.w	#1,d3
	cmp.w	#11,d3
	blo	.sec
	move.l	a1,a0			; the pad after sector 10: zero data, clocked
	moveq	#MFM_PADL-1,d0
.pd:	clr.l	(a1)+
	dbf	d0,.pd
	moveq	#MFM_PADL-1,d0
	bsr	mfm_clock
	movem.l	(sp)+,d0-d7/a0-a4
	rts

; a0 = first long, d0.w = longs - 1: add MFM clock bits to data-only longs, in place (the
; long before a0 is already final). Trashes d0-d2/d6-d7, a0.
mfm_clock:
	move.l	-4(a0),d7		; previous long: its bit 0 is the last data bit
.l:	move.l	(a0),d1
	and.l	#$55555555,d1
	move.l	d1,d2
	add.l	d2,d2			; x << 1
	move.l	d1,d6
	lsr.l	#1,d6			; x >> 1
	or.l	d6,d2
	ror.l	#1,d7			; previous bit 0 -> bit 31
	and.l	#$80000000,d7
	or.l	d7,d2
	not.l	d2
	and.l	#$aaaaaaaa,d2
	or.l	d2,d1
	move.l	d1,(a0)+
	move.l	d1,d7
	dbf	d0,.l
	rts

	cnop	0,2
mfm_cyl:	dc.w	-1		; cylinder under the heads (-1: unknown)
mfm_prb:	dc.b	$ff		; shadow of CIA-B port B
mfm_dir:	dc.b	$ff		; last step direction ($ff out, 0 in)
mfm_arm:	dc.b	0		; a disk was in at mfm_present (mfm_chk)
mfm_rh:		dc.b	0		; mfm_read may go back to track 0 before its last try
	cnop	0,4
	ifd	MFM_T229
mfm_t229n:	dc.w	0		; (MFM_T229) reads made to start at an info long
mfm_t229k:	dc.w	0		; (MFM_T229) second copies wiped
mfm_t229m:	dc.w	0		; (MFM_T229) the last read's sector mask
mfm_t229b:	dc.w	0		; (MFM_T229) tries that ended without all 11 sectors
mfm_t229f:	dc.w	-1		; (MFM_T229) the sector the last buffer started with
mfm_t229s:	dc.w	0		; (MFM_T229) the last such try: its mask
mfm_t229g:	dc.w	-1		; (MFM_T229) and the sector its buffer started with
	endc
