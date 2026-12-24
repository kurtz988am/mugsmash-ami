; Mug Smashers Amiga - the trackloader's test payload (M6-3; src/hal/tl.s, docs/m6-design.md 1.12).
; Built and run by tools/amiga/tltest.py: boot disk tl1 in DF0, tl2 in DF1, tl3 swapped into DF0
; after phase 2. The harness compares the buffers with the ADFs' bytes from chip-RAM dumps.
;   phase 1: every block of DF0 (tl1) into BUF_A by one tl_read (TL_FAULT: one retry planted)
;   phase 2: every block of DF1 (tl2) into BUF_B
;   phase 3: tl_mount DF0 until disk 3 of the set is in (the harness swaps it), then every block
;            of it into BUF_A
;   phase 4: every file of disk 3's table (DF0) by tl_file, one after the other (4-aligned) from
;            BUF_B; then tl_mount DF1 and its file 0 after them
; Each phase ends with a pause of 2 s (the harness dumps the buffer before the next phase).
; Results at RES (layout in tltest.py RES_FIELDS); COLOR00 at the end: green all rc 0, red not.
; Build: vasmm68k_mot -Fbin -m68000 -DTL_FAULT=41 -DTL_FSEC=5 -o tlt.bin src/test/tlt.s (cwd: repo)

LOADADDR	= $8000			; the bootblock's p_dest; the stack grows down from here
RES		= $c000			; results (1 KB)
TL_RAW		= $10000		; MFM track buffer (14,080 bytes)
TL_TRK		= $14000		; the decoded track (5,632 bytes)
BUF_A		= $20000		; a whole disk: 901,120 bytes, to $FC000
BUF_B		= $100000		; a whole disk, to $1DC000
DISKB		= 1760*512

R_MAGIC		= 0			; 'TLT1'
R_PHASE		= 4			; .w the last phase done (1-4)
R_FHIT		= 6			; .w sector copies the planted fault damaged
R_T0		= 8			; .l CIA-A TOD (frames) at phase 1's start, then after each step:
R_T1		= 12			;    phase 1's read done
R_T2		= 16			;    phase 2's start (after the pause)
R_T3		= 20			;    phase 2's read done
R_T4		= 24			;    phase 3: disk 3 mounted
R_T5		= 28			;    phase 3's read done
R_T6		= 32			;    phase 4's files done
R_P1RC		= 36			; .l phase 1 tl_read's d0, .w tl_tries, .w tl_rlast
R_P2RC		= 44
R_P3MRC		= 52			; .l the last tl_mount's d0 in phase 3, .w mounts tried, .w 0
R_P3SET		= 60			; .l set id, .w disk number, .w 0
R_P3RC		= 68			; .l, .w tries, .w rlast
R_NF		= 76			; .w files in disk 3's table, .w 0
R_P4MRC		= 80			; .l tl_mount DF1's d0
R_P4X		= 84			; DF1 file 0: .l offset in BUF_B, .l rc, .l bytes, .w tries, .w 0
R_NOFILE	= 100			; .l tl_find(DF0, id 0)'s d0: TE_NOFILE
R_FILES		= $400			; up to 80 x (offset.l, rc.l, bytes.l, tries.w, tl_find's index.w)
RES_SZ		= R_FILES+80*16

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
start:
	move.w	#$2700,sr
	lea	$dff000,a6
	move.w	#$7fff,$9a(a6)		; INTENA
	move.w	#$7fff,$96(a6)		; DMACON
	move.w	#$7fff,$9c(a6)		; INTREQ
	move.w	#$0444,$180(a6)		; grey: working
	lea	RES,a4
	move.l	a4,a0
	move.w	#RES_SZ/4-1,d0
.cl:	clr.l	(a0)+
	dbf	d0,.cl
	move.l	#'TLT1',R_MAGIC(a4)

	; phase 1: DF0, every block
	bsr	tod
	move.l	d0,R_T0(a4)
	moveq	#0,d0
	moveq	#0,d1
	move.l	#DISKB,d2
	lea	BUF_A,a0
	bsr	tl_read
	lea	R_P1RC(a4),a0
	bsr	rec
	move.w	tl_fhit,R_FHIT(a4)
	bsr	tod
	move.l	d0,R_T1(a4)
	bsr	tl_stop
	move.w	#1,R_PHASE(a4)
	bsr	pause

	; phase 2: DF1, every block
	bsr	tod
	move.l	d0,R_T2(a4)
	moveq	#1,d0
	moveq	#0,d1
	move.l	#DISKB,d2
	lea	BUF_B,a0
	bsr	tl_read
	lea	R_P2RC(a4),a0
	bsr	rec
	bsr	tod
	move.l	d0,R_T3(a4)
	bsr	tl_stop
	move.w	#2,R_PHASE(a4)
	bsr	pause

	; phase 3: wait for disk 3 in DF0 (at most 240 mounts, 0.5 s apart), then every block
	move.w	#240,d7
.w3:	addq.w	#1,R_P3MRC+4(a4)
	moveq	#0,d0
	bsr	tl_mount
	move.l	d0,R_P3MRC(a4)
	bne	.n3
	cmp.w	#3,d2
	beq	.g3
.n3:	bsr	tl_stop
	move.l	#500,d0
	bsr	tl_ms
	subq.w	#1,d7
	bne	.w3
	bra	.end
.g3:	move.l	d1,R_P3SET(a4)
	move.w	d2,R_P3SET+4(a4)
	bsr	tod
	move.l	d0,R_T4(a4)
	moveq	#0,d0
	moveq	#0,d1
	move.l	#DISKB,d2
	lea	BUF_A,a0
	bsr	tl_read
	lea	R_P3RC(a4),a0
	bsr	rec
	bsr	tod
	move.l	d0,R_T5(a4)
	move.w	#3,R_PHASE(a4)
	bsr	pause

	; phase 4: every file of disk 3's table (DF0's), from BUF_B on
	lea	tl_tocs,a3		; drive 0's table
	move.w	6(a3),d7
	move.w	d7,R_NF(a4)
	lea	BUF_B,a2
	lea	R_FILES(a4),a5
	moveq	#0,d6
.f:	cmp.w	d7,d6
	bhs	.fd
	moveq	#0,d0
	move.w	d6,d1
	move.l	a2,a0
	bsr	file
	move.w	d6,d0			; found again by its id: the record's last word = tl_find's index
	lsl.w	#4,d0
	move.l	32(a3,d0.w),d1
	moveq	#0,d0
	bsr	tl_find
	beq.s	.fi
	moveq	#-1,d1
.fi:	move.w	d1,-2(a5)
	move.w	d6,d0
	lsl.w	#4,d0
	move.l	32+8(a3,d0.w),d0	; its bytes in the table, 4-aligned
	addq.l	#3,d0
	and.l	#-4,d0
	add.l	d0,a2
	addq.w	#1,d6
	bra	.f
.fd:	moveq	#0,d0			; an id no file has: TE_NOFILE
	moveq	#0,d1
	bsr	tl_find
	move.l	d0,R_NOFILE(a4)
	moveq	#1,d0			; DF1: its table, then its file 0
	bsr	tl_mount
	move.l	d0,R_P4MRC(a4)
	lea	R_P4X(a4),a5
	moveq	#1,d0
	moveq	#0,d1
	move.l	a2,a0
	bsr	file
	bsr	tod
	move.l	d0,R_T6(a4)
	bsr	tl_stop
	move.w	#4,R_PHASE(a4)

.end:	move.w	#$0080,d1		; green, or red if any rc is not 0
	lea	RES,a4
	cmp.l	#TE_NOFILE,R_NOFILE(a4)
	bne	.red
	tst.l	R_P1RC(a4)
	bne	.red
	tst.l	R_P2RC(a4)
	bne	.red
	tst.l	R_P3RC(a4)
	bne	.red
	tst.l	R_P4MRC(a4)
	bne	.red
	tst.l	R_P4X+4(a4)
	bne	.red
	cmp.w	#4,R_PHASE(a4)
	bne	.red
	lea	R_FILES+4(a4),a0
	move.w	R_NF(a4),d0
	bra	.fe
.fl:	tst.l	(a0)
	bne	.red
	lea	16(a0),a0
.fe:	dbf	d0,.fl
	bra	.col
.red:	move.w	#$0800,d1
.col:	move.w	d1,$dff180
.hold:	bra	.hold

; a5 = its record (advanced 16): tl_file(d0 drive, d1 index, a0 destination) with the offset
file:
	move.l	a0,d2
	sub.l	#BUF_B,d2
	move.l	d2,(a5)+
	bsr	tl_file
	move.l	d0,(a5)+
	move.l	d1,(a5)+
	move.w	tl_tries,(a5)+
	clr.w	(a5)+
	rts

; a0 = record: d0.l, tl_tries.w, tl_rlast.w
rec:	move.l	tl_lng,RES+$200		; the drives' long-read flags (tl_lng)
	movem.l	d0/a0-a1,-(sp)
	lea	tl_flog,a0
	move.w	R_PHASE(a4),d0		; phase p's log at $220 + 64 p
	lsl.w	#6,d0
	lea	RES+$220,a1
	add.w	d0,a1
	moveq	#16-1,d0
.lg:	move.l	(a0)+,(a1)+
	dbf	d0,.lg
	movem.l	(sp)+,d0/a0-a1
	move.l	d0,(a0)+
	move.w	tl_tries,(a0)+
	move.w	tl_rlast,(a0)+
	rts

tod:	moveq	#0,d0			; CIA-A TOD: counts the vertical syncs (50 Hz PAL)
	move.b	$bfea01,d0		; reading the high byte latches the count until the low
	lsl.l	#8,d0
	move.b	$bfe901,d0
	lsl.l	#8,d0
	move.b	$bfe801,d0
	rts

pause:	move.l	#2000,d0
	bra	tl_ms

	include	"src/hal/tl.s"
