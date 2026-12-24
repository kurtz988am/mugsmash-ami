; Mug Smashers Amiga - the trackloader on a real drive (M6-3, decision 62): the stock A1200's loader
; floppies (no fast RAM, no accelerator). Disks 1-3 of the test set in DF0 (the screen asks for each),
; then DF1 if a drive answers with a disk of the set. For each disk: every block read by one tl_read
; (failed tries, the long-read flag, CIA-A TOD frames -> KB/s), then every file of its table by
; tl_file (each file's sum). A text screen to photograph; the background turns green when disks 1-3
; are all good, red when not. Results also at RES for the PUAE proof (tools/amiga/tltest.py hwrun).
; Built by tools/amiga/tltest.py hwbuild (font.bin from PIL's default bitmap font, -I OUT).

LOADADDR	= $8000
RES		= $c000
TL_RAW		= $10000
TL_TRK		= $14000
COP		= $15800
SCR		= $16000		; 320 x 256, one plane: 10,240 bytes
BUF		= $20000
DISKB		= 1760*512
CH		= 12			; text cell height (lines); 21 rows

H_STATE		= 4			; .w 0 working, 10 + n: waiting for disk n in DF0, 99: done
H_OK		= 6			; .w 1: disks 1-3 and DF1 (when present) all good
H_REC		= 32			; 4 x 32 bytes: disk 1, 2, 3 (DF0), DF1:
; +0 rc.l (the mount's, else the read's), +4 tries.w, +6 long.w, +8 TOD frames.l, +12 files good.w,
; +14 files.w, +16 the first bad file's rc.l, +20 the first failed try (track, words, seen, decoded),
; +28 disk number.w, +30 mounts tried.w

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
start:
	move.w	#$2700,sr
	lea	$dff000,a6
	move.w	#$7fff,$9a(a6)
	move.w	#$7fff,$96(a6)
	move.w	#$7fff,$9c(a6)
	lea	RES,a0
	move.w	#1024/4-1,d0
.c1:	clr.l	(a0)+
	dbf	d0,.c1
	lea	SCR,a0
	move.w	#10240/4-1,d0
.c2:	clr.l	(a0)+
	dbf	d0,.c2
	move.l	#'TLH1',RES
	lea	COP,a0			; the copper sets the plane pointer every frame
	move.l	#$00e00000+(SCR>>16),(a0)+
	move.l	#$00e20000+(SCR&$ffff),(a0)+
	move.l	#$fffffffe,(a0)+
	move.w	#$1200,$100(a6)		; BPLCON0: one plane, colour
	clr.w	$102(a6)
	clr.w	$104(a6)
	move.w	#$0c00,$106(a6)		; BPLCON3 (AGA)
	clr.w	$108(a6)
	clr.w	$10a(a6)
	clr.w	$1fc(a6)		; FMODE (AGA)
	move.w	#$2c81,$8e(a6)
	move.w	#$2cc1,$90(a6)
	move.w	#$0038,$92(a6)
	move.w	#$00d0,$94(a6)
	move.w	#$0223,$180(a6)
	move.w	#$0fff,$182(a6)
	move.l	#COP,$80(a6)
	move.w	d0,$88(a6)		; COPJMP1
	move.w	#$8380,$96(a6)		; DMAEN, BPLEN, COPEN
	moveq	#0,d0
	moveq	#0,d1
	bsr	at
	lea	s_title,a0
	bsr	pstr
	moveq	#0,d0
	moveq	#1,d1
	bsr	at
	lea	s_sub,a0
	bsr	pstr

	moveq	#1,d7			; the disk wanted
	moveq	#3,d5			; its text row
	moveq	#0,d6			; DF0
	lea	RES+H_REC,a5
.dk:	bsr	want
	bsr	scan
	bsr	show
	lea	32(a5),a5
	addq.w	#3,d5
	addq.w	#1,d7
	cmp.w	#4,d7
	bne	.dk
	bsr	tl_stop
	moveq	#1,d6			; DF1: one mount; no drive or no disk of the set is no error
	move.w	#1,30(a5)
	moveq	#1,d0
	bsr	tl_mount
	move.l	d0,(a5)
	bne	.n1
	move.w	d2,28(a5)
	bsr	scan
	bsr	show
	bra	.v
.n1:	moveq	#0,d0
	move.w	d5,d1
	bsr	at
	lea	s_df1,a0
	bsr	pstr
	lea	s_rc,a0
	bsr	pstr
	move.l	(a5),d0
	bsr	pdec
	lea	s_nodf1,a0
	bsr	pstr
.v:	bsr	tl_stop
	lea	RES+H_REC,a0		; the verdict over disks 1-3
	moveq	#3-1,d1
	moveq	#1,d2
.vl:	tst.l	(a0)
	bne	.bad
	move.w	14(a0),d0
	beq	.bad
	cmp.w	12(a0),d0
	beq	.nx
.bad:	moveq	#0,d2
.nx:	lea	32(a0),a0
	dbf	d1,.vl
	move.l	(a0),d0			; DF1: no drive, no disk or a foreign disk is not an error
	cmp.l	#TE_NODISK,d0
	beq	.vd
	cmp.l	#TE_TRK0,d0
	beq	.vd
	cmp.l	#TE_TOC,d0
	beq	.vd
	tst.l	d0
	bne	.b1
	move.w	14(a0),d0
	beq	.b1
	cmp.w	12(a0),d0
	beq	.vd
.b1:	moveq	#0,d2
.vd:
	move.w	d2,RES+H_OK
	moveq	#0,d0
	moveq	#18,d1
	bsr	at
	lea	s_ok,a0
	move.w	#$0050,d3
	tst.w	d2
	bne	.o
	lea	s_err,a0
	move.w	#$0600,d3
.o:	bsr	pstr
	move.w	d3,$dff180
	moveq	#0,d0
	moveq	#20,d1
	bsr	at
	lea	s_photo,a0
	bsr	pstr
	move.w	#99,RES+H_STATE
.hold:	bra	.hold

; d7 = the disk wanted in DF0: mount until it is in, asking for it on row 16
want:	clr.w	30(a5)
.m:	addq.w	#1,30(a5)
	moveq	#0,d0
	bsr	tl_mount
	bne	.no
	cmp.w	d7,d2
	beq	.got
.no:	move.w	d7,d0
	add.w	#10,d0
	move.w	d0,RES+H_STATE
	moveq	#0,d0
	moveq	#16,d1
	bsr	at
	lea	s_ins,a0
	bsr	pstr
	moveq	#0,d0
	move.w	d7,d0
	bsr	pdec
	lea	s_indf0,a0
	bsr	pstr
	bsr	tl_stop
	move.l	#1000,d0
	bsr	tl_ms
	bra	.m
.got:	move.w	d2,28(a5)
	clr.w	RES+H_STATE
	moveq	#0,d0
	moveq	#16,d1
	bsr	at
	lea	s_blank,a0
	bra	pstr

; d6 = the drive (its table mounted), a5 = the record: every block, then every file
scan:	bsr	tod
	move.l	d0,d4
	move.w	d6,d0
	moveq	#0,d1
	move.l	#DISKB,d2
	lea	BUF,a0
	bsr	tl_read
	move.l	d0,(a5)
	move.w	tl_tries,4(a5)
	lea	tl_lng,a0
	moveq	#0,d0
	move.b	(a0,d6.w),d0
	move.w	d0,6(a5)
	move.l	tl_flog,20(a5)
	move.l	tl_flog+4,24(a5)
	bsr	tod
	sub.l	d4,d0
	and.l	#$ffffff,d0
	move.l	d0,8(a5)
	lea	tl_tocs,a3
	move.w	d6,d0
	mulu	#TL_TOCSZ,d0
	add.l	d0,a3
	move.w	6(a3),d3
	move.w	d3,14(a5)
	moveq	#0,d4
.f:	cmp.w	d3,d4
	bhs	.x
	move.w	d6,d0
	move.w	d4,d1
	lea	BUF,a0
	bsr	tl_file
	bne	.bad
	addq.w	#1,12(a5)
	bra	.n
.bad:	tst.l	16(a5)
	bne	.n
	move.l	d0,16(a5)
.n:	addq.w	#1,d4
	bra	.f
.x:	rts

; a5 = the record, d5 = its first row, d6 = its drive
show:	moveq	#0,d0
	move.w	d5,d1
	bsr	at
	lea	s_disk,a0
	tst.w	d6
	beq	.l
	lea	s_df1d,a0
.l:	bsr	pstr
	moveq	#0,d0
	move.w	28(a5),d0
	bsr	pdec
	lea	s_rc,a0
	bsr	pstr
	move.l	(a5),d0
	bsr	pdec
	lea	s_tries,a0
	bsr	pstr
	moveq	#0,d0
	move.w	4(a5),d0
	bsr	pdec
	lea	s_long,a0
	bsr	pstr
	moveq	#0,d0
	tst.w	6(a5)
	beq	.s
	moveq	#1,d0
.s:	bsr	pdec
	moveq	#2,d0
	move.w	d5,d1
	addq.w	#1,d1
	bsr	at
	lea	s_kbs,a0
	bsr	pstr
	tst.l	(a5)			; KB/S only for a whole disk read (RC 0)
	bne	.nk
	move.l	8(a5),d0
	bsr	pkbs
	bra	.k
.nk:	lea	s_nokbs,a0
	bsr	pstr
.k:
	lea	s_files,a0
	bsr	pstr
	moveq	#0,d0
	move.w	12(a5),d0
	bsr	pdec
	lea	s_slash,a0
	bsr	pstr
	moveq	#0,d0
	move.w	14(a5),d0
	bsr	pdec
	lea	s_frc,a0
	bsr	pstr
	move.l	16(a5),d0
	bsr	pdec
	tst.w	4(a5)
	beq	.x
	moveq	#2,d0
	move.w	d5,d1
	addq.w	#2,d1
	bsr	at
	lea	s_fail,a0
	bsr	pstr
	moveq	#0,d0
	move.w	20(a5),d0
	bsr	pdec
	lea	s_w,a0
	bsr	pstr
	moveq	#0,d0
	move.w	22(a5),d0
	bsr	pdec
	lea	s_s,a0
	bsr	pstr
	move.w	24(a5),d0
	bsr	phex
	lea	s_d,a0
	bsr	pstr
	move.w	26(a5),d0
	bsr	phex
.x:	rts

; ---------------------------------------------------------------- text
at:	move.w	d0,cur_c		; d0.w = column, d1.w = row
	move.w	d1,cur_r
	rts
pstr:	movem.l	d0-d1/a0-a2,-(sp)	; a0 = 0-terminated string at the cursor
	move.w	cur_r,d0
	mulu	#CH*40,d0
	moveq	#0,d1
	move.w	cur_c,d1
	add.l	d1,d0
	lea	SCR,a1
	add.l	d0,a1
.c:	moveq	#0,d0
	move.b	(a0)+,d0
	beq	.x
	cmp.w	#40,cur_c
	bhs	.c
	sub.w	#32,d0
	bcc	.g
	moveq	#0,d0
.g:	mulu	#CH,d0
	lea	font,a2
	add.l	d0,a2
	moveq	#CH-1,d1
.r:	move.b	(a2)+,(a1)
	lea	40(a1),a1
	dbf	d1,.r
	lea	-CH*40+1(a1),a1
	addq.w	#1,cur_c
	bra	.c
.x:	movem.l	(sp)+,d0-d1/a0-a2
	rts
pdec:	movem.l	d0/a0,-(sp)		; d0.l (< 655,360) in decimal
	lea	nbuf+12,a0
	clr.b	-(a0)
.d:	divu	#10,d0
	swap	d0
	add.b	#'0',d0
	move.b	d0,-(a0)
	clr.w	d0
	swap	d0
	tst.l	d0
	bne	.d
	bsr	pstr
	movem.l	(sp)+,d0/a0
	rts
phex:	movem.l	d0-d2/a0,-(sp)		; d0.w in 4 hex digits
	lea	nbuf+12,a0
	clr.b	-(a0)
	moveq	#4-1,d2
.h:	move.w	d0,d1
	and.w	#15,d1
	move.b	hexd(pc,d1.w),-(a0)
	lsr.w	#4,d0
	dbf	d2,.h
	bsr	pstr
	movem.l	(sp)+,d0-d2/a0
	rts
hexd:	dc.b	'0123456789ABCDEF'
pkbs:	movem.l	d0-d2/a0,-(sp)		; d0.l = TOD frames for a whole disk: KB/s, 2 decimals
	cmp.l	#68,d0
	blo	.na
	cmp.l	#65535,d0
	bhi	.na
	move.l	d0,d1
	move.l	#880*5000,d0		; 901,120 bytes / 1,024 x 50 Hz x 100
	divu	d1,d0
	and.l	#$ffff,d0
	divu	#100,d0
	move.l	d0,d2
	and.l	#$ffff,d0
	bsr	pdec
	lea	s_dot,a0
	bsr	pstr
	swap	d2
	and.l	#$ffff,d2
	cmp.w	#10,d2
	bhs	.t
	lea	s_zero,a0
	bsr	pstr
.t:	move.l	d2,d0
	bsr	pdec
	bra	.x
.na:	lea	s_na,a0
	bsr	pstr
.x:	movem.l	(sp)+,d0-d2/a0
	rts

tod:	moveq	#0,d0			; CIA-A TOD: the vertical syncs (50 Hz PAL)
	move.b	$bfea01,d0
	lsl.l	#8,d0
	move.b	$bfe901,d0
	lsl.l	#8,d0
	move.b	$bfe801,d0
	rts

cur_c:		dc.w	0
cur_r:		dc.w	0
nbuf:		ds.b	12
s_title:	dc.b	'MUG SMASHERS  M6-3 LOADER TEST  HW-A',0
s_sub:		dc.b	'STOCK A1200: DISKS 1-3 IN DF0, THEN DF1',0
s_disk:		dc.b	'DISK ',0
s_df1d:		dc.b	'DF1 DISK ',0
s_df1:		dc.b	'DF1',0
s_rc:		dc.b	'  RC ',0
s_tries:	dc.b	'  TRIES ',0
s_long:		dc.b	'  LONG ',0
s_kbs:		dc.b	'KB/S ',0
s_nokbs:	dc.b	'--   ',0
s_files:	dc.b	'  FILES ',0
s_slash:	dc.b	'/',0
s_frc:		dc.b	'  FRC ',0
s_fail:		dc.b	'FAIL T',0
s_w:		dc.b	' W',0
s_s:		dc.b	' S',0
s_d:		dc.b	' D',0
s_dot:		dc.b	'.',0
s_zero:		dc.b	'0',0
s_na:		dc.b	'--',0
s_ins:		dc.b	'INSERT DISK ',0
s_indf0:	dc.b	' IN DF0',0
s_nodf1:	dc.b	'  (NO DRIVE / NO DISK)',0
s_blank:	dc.b	'                                        ',0
s_ok:		dc.b	'RESULT: ALL GOOD',0
s_err:		dc.b	'RESULT: ERRORS',0
s_photo:	dc.b	'PLEASE PHOTOGRAPH THIS SCREEN',0
	even
font:		incbin	"font.bin"
	even

	include	"src/hal/tl.s"
