; Mug Smashers Amiga - MugConv: the WHDLoad install's converter (session 35, item 2 part A; the author's option (b)).
; The hard-drive install runs it once, after its copies: every packed data file named in the list (inst/MugConv.lst,
; made at build time by tools/build/whdconv.py) is converted in place into its final form, so that a load under
; WHDLoad only copies (no ShrinklerDecompress, no zq_pack). The formats and the list: tools/build/whdconv.py's header.
;   graphics: Shrinkler-unpacked, then every 128-byte tile -> its A8 block (zq_pack, as the bank fill packs it)
;             -> 'MRW1'.l, tiles.w, 0.w, one byte a tile (even length / 2), word pad, the blocks (each padded to even)
;   raw:      Shrinkler-unpacked -> 'MRR1'.l, raw length.l, the raw bytes
; Each file is written to NAME.cv, checked (length and CRC-32 against the list) before it is written, then the packed
; file is deleted and NAME.cv renamed NAME: a stop at any point leaves every file whole, and a new run carries on
; (a converted file is checked and skipped; a lone NAME.cv after a stop between the delete and the rename is renamed).
;   MugConv DRAWER LIST      (68020; dos.library 37; its own 16 KB stack: Shrinkler takes 3 KB of it)
; Any error stops it with a message and return code 10 (the Install script's If WARN).
; Built by tools/build/mkwhd.sh: vasmm68k_mot -m68020 -Fhunkexe -nosym -Isrc/hal -o MugConv src/whd/conv.s

; exec.library
_AllocVec	= -684
_FreeVec	= -690
_OpenLib	= -552
_CloseLib	= -414
_StackSwap	= -732
; dos.library
_Open		= -30
_Close		= -36
_Read		= -42
_Write		= -48
_Seek		= -66
_DeleteFile	= -72
_Rename		= -78
_Lock		= -84
_UnLock		= -90
_CurrentDir	= -126
_IoErr		= -132
_DateStamp	= -192
_PrintFault	= -474
_CheckSignal	= -792
_ReadArgs	= -798
_FreeArgs	= -858
_VPrintf	= -954

CV_OLD		= 1005			; MODE_OLDFILE
CV_NEW		= 1006			; MODE_NEWFILE
CV_STK		= 16384			; the stack size
CV_SLACK	= 512			; past every buffer (Shrinkler reads a byte past its data; one A8 block's overshoot)
CV_REC		= 18			; a list record: kind.b nlen.b packed.l raw.l out.l crc.l, then the name
K_GFX		= 1
K_RAW		= 2

	section	conv,code

start:	move.l	4.w,a6
	lea	dosname(pc),a1
	moveq	#37,d0
	jsr	_OpenLib(a6)
	move.l	d0,dosb
	beq	.nodos
	btst	#1,297(a6)		; AttnFlags' AFB_68020: the code below needs one
	bne.s	.cpu
	move.l	d0,a6
	lea	m_cpu(pc),a0
	move.l	a0,d1
	moveq	#0,d2
	jsr	_VPrintf(a6)
	move.l	4.w,a6
	bra.s	.nostk
.cpu:	move.l	#CV_STK,d0
	moveq	#0,d1
	jsr	_AllocVec(a6)
	move.l	d0,stkmem
	beq.s	.nostk
	lea	sss,a0
	move.l	d0,(a0)			; stk_Lower
	add.l	#CV_STK,d0
	move.l	d0,4(a0)		; stk_Upper
	move.l	d0,8(a0)		; stk_Pointer
	jsr	_StackSwap(a6)
	bsr	main
	move.l	4.w,a6
	lea	sss,a0
	jsr	_StackSwap(a6)		; the caller's stack back
	move.l	stkmem,a1
	jsr	_FreeVec(a6)
.close:	move.l	dosb,a1
	jsr	_CloseLib(a6)
	move.l	rc,d0
	rts
.nostk:	move.l	#20,rc
	bra.s	.close
.nodos:	moveq	#20,d0
	rts

; ------------------------------------------------------------------------------------------ main
main:	move.l	sp,mainsp
	bsr	crcinit
	move.l	dosb,a6
	lea	templ(pc),a0
	move.l	a0,d1
	move.l	#argv,d2
	moveq	#0,d3
	jsr	_ReadArgs(a6)
	move.l	d0,rdargs
	bne.s	.args
	lea	m_usage(pc),a0
	move.l	a0,d1
	bra	diedos
.args:	move.l	argv+4,d1		; the list (read before the drawer becomes the current directory)
	move.l	#CV_OLD,d2
	jsr	_Open(a6)
	move.l	d0,fh
	bne.s	.lo
	move.l	argv+4,pargs
	lea	m_open(pc),a0
	move.l	a0,d1
	bra	diedos
.lo:	bsr	fsize			; d0 = its size
	move.l	d0,listlen
	cmp.l	#8,d0
	blt	badlist
	add.l	#CV_SLACK,d0
	bsr	alloc
	move.l	d0,listmem
	move.l	listlen,d0
	move.l	d0,d3
	move.l	d0,pargs+4
	move.l	argv+4,pargs
	move.l	listmem,d2
	bsr	readfh			; the whole list
	bsr	closefh
; the list's checks and the buffers' sizes
	move.l	listmem,a0
	cmp.l	#'MCL1',(a0)
	bne	badlist
	moveq	#0,d0
	move.w	4(a0),d0
	move.l	d0,nrec
	beq	badlist
	move.l	a0,a1
	add.l	listlen,a1		; the list's end
	addq.l	#8,a0
	moveq	#0,d2			; the largest packed / raw / converted length
	moveq	#0,d3
	moveq	#0,d4
	move.l	nrec,d5
.chk:	lea	CV_REC(a0),a2
	cmp.l	a1,a2
	bhi	badlist
	move.b	(a0),d0
	cmp.b	#K_GFX,d0
	beq.s	.kok
	cmp.b	#K_RAW,d0
	bne	badlist
.kok:	moveq	#0,d1
	move.b	1(a0),d1
	beq	badlist
	cmp.w	#26,d1
	bhi	badlist
	cmp.l	2(a0),d2
	bhs.s	.c1
	move.l	2(a0),d2
.c1:	cmp.l	6(a0),d3
	bhs.s	.c2
	move.l	6(a0),d3
.c2:	cmp.l	10(a0),d4
	bhs.s	.c3
	move.l	10(a0),d4
.c3:	addq.l	#1,d1
	and.w	#$fffe,d1		; the name, padded to even
	add.l	d1,a2
	cmp.l	a1,a2
	bhi	badlist
	move.l	a2,a0
	subq.l	#1,d5
	bne.s	.chk
	movem.l	d3-d4,-(sp)
	move.l	d2,d0
	add.l	#CV_SLACK,d0
	bsr	alloc
	move.l	d0,pkbuf
	move.l	(sp)+,d0
	add.l	#8+CV_SLACK,d0
	bsr	alloc
	move.l	d0,rawbuf
	move.l	(sp)+,d0
	add.l	#CV_SLACK,d0
	bsr	alloc
	move.l	d0,outbuf
; the drawer becomes the current directory
	move.l	dosb,a6
	move.l	argv,d1
	moveq	#-2,d2			; ACCESS_READ
	jsr	_Lock(a6)
	move.l	d0,dlock
	bne.s	.lk
	move.l	argv,pargs
	lea	m_drawer(pc),a0
	move.l	a0,d1
	bra	diedos
.lk:	move.l	d0,d1
	jsr	_CurrentDir(a6)
	move.l	d0,oldcd
	st	cded
	move.l	nrec,pargs
	move.l	argv,pargs+4
	lea	m_head(pc),a0
	bsr	say
	move.l	#ds0,d1
	jsr	_DateStamp(a6)
; every file of the list
	move.l	listmem,a0
	addq.l	#8,a0
	move.l	a0,rec
.file:	move.l	dosb,a6
	move.l	#$1000,d1		; SIGBREAKF_CTRL_C
	jsr	_CheckSignal(a6)
	tst.l	d0
	beq.s	.go
	lea	m_break(pc),a0
	move.l	a0,d1
	bra	die
.go:	bsr	onefile
	move.l	rec,a0
	moveq	#0,d0
	move.b	1(a0),d0
	addq.l	#1,d0
	and.w	#$fffe,d0
	lea	CV_REC(a0,d0.l),a0
	move.l	a0,rec
	subq.l	#1,nrec
	bne.s	.file
; the total and the time
	move.l	dosb,a6
	move.l	#ds1,d1
	jsr	_DateStamp(a6)
	move.l	ds1,d0
	sub.l	ds0,d0
	mulu.l	#1440,d0
	add.l	ds1+4,d0
	sub.l	ds0+4,d0
	mulu.l	#3000,d0
	add.l	ds1+8,d0
	sub.l	ds0+8,d0		; ticks (50 a second)
	divul.l	#50,d1:d0
	divu.w	#5,d1
	and.l	#$ffff,d1
	lea	pargs,a0
	move.l	nconv,(a0)+
	move.l	nskip,(a0)+
	move.l	sumin,(a0)+
	move.l	sumout,(a0)+
	move.l	d0,(a0)+
	move.l	d1,(a0)
	lea	m_total(pc),a0
	bsr	say
	clr.l	rc
	bra	cleanup

; ------------------------------------------------------------------------------------------ onefile
; rec = the record: NAME (namebuf) -> converted; or a converted NAME checked and skipped
onefile:
	move.l	rec,a4
	moveq	#0,d0
	move.b	1(a4),d0
	lea	CV_REC(a4),a0
	lea	namebuf,a1
	lea	tmpbuf,a2
	subq.w	#1,d0
.nm:	move.b	(a0),(a1)+
	move.b	(a0)+,(a2)+
	dbf	d0,.nm
	clr.b	(a1)
	move.b	#'.',(a2)+
	move.b	#'c',(a2)+
	move.b	#'v',(a2)+
	clr.b	(a2)
	move.l	#namebuf,pargs
	move.l	dosb,a6
	move.l	#namebuf,d1
	move.l	#CV_OLD,d2
	jsr	_Open(a6)
	move.l	d0,fh
	bne.s	.op
	move.l	#tmpbuf,d1		; a stop between the delete and the rename: NAME.cv is the converted file
	move.l	#namebuf,d2
	jsr	_Rename(a6)
	move.l	#namebuf,d1
	move.l	#CV_OLD,d2
	jsr	_Open(a6)
	move.l	d0,fh
	bne.s	.op
	lea	m_open(pc),a0
	move.l	a0,d1
	bra	diedos
.op:	bsr	fsize
	move.l	rec,a4
	cmp.l	10(a4),d0
	beq	.done			; the converted length: check it
	move.l	d0,pargs+4
	move.l	2(a4),pargs+8
	cmp.l	2(a4),d0
	beq.s	.rd
	lea	m_size(pc),a0
	move.l	a0,d1
	bra	die
.rd:	move.l	d0,d3
	move.l	pkbuf,d2
	bsr	readfh
	bsr	closefh
	move.l	rec,a4
	move.l	rawbuf,a1
	cmp.b	#K_RAW,(a4)
	bne.s	.un
	move.l	#'MRR1',(a1)+
	move.l	6(a4),(a1)+
.un:	move.l	pkbuf,a0
	sub.l	a2,a2			; no callback
	moveq	#1,d7			; the parity context (Shrinkler's default; -d -p -9)
	bsr	ShrinklerDecompress
	move.l	rec,a4
	move.l	rawbuf,a1
	move.l	6(a4),d0
	addq.l	#8,d0
	cmp.b	#K_RAW,(a4)
	beq.s	.out			; raw: the file is rawbuf's header + data
	bsr	packgfx			; a1 = outbuf, d0 = its length
.out:	move.l	a1,obuf
	move.l	d0,olen
	move.l	rec,a4
	move.l	d0,pargs+4
	move.l	10(a4),pargs+8
	cmp.l	10(a4),d0
	beq.s	.ln
	lea	m_clen(pc),a0
	move.l	a0,d1
	bra	die
.ln:	move.l	a1,a0
	bsr	crc32
	move.l	rec,a4
	cmp.l	14(a4),d1
	beq.s	.wr
	lea	m_crc(pc),a0
	move.l	a0,d1
	bra	die
.wr:	move.l	dosb,a6			; NAME.cv, then NAME deleted and NAME.cv renamed NAME
	move.l	#tmpbuf,d1
	move.l	#CV_NEW,d2
	jsr	_Open(a6)
	move.l	d0,fh
	bne.s	.wo
	move.l	#tmpbuf,pargs
	lea	m_open(pc),a0
	move.l	a0,d1
	bra	diedos
.wo:	st	tmpmade
	move.l	d0,d1
	move.l	obuf,d2
	move.l	olen,d3
	jsr	_Write(a6)
	cmp.l	olen,d0
	beq.s	.wok
	lea	m_write(pc),a0
	move.l	a0,d1
	bra	diedos
.wok:	move.l	fh,d1
	clr.l	fh
	jsr	_Close(a6)
	tst.l	d0
	bne.s	.cl
	lea	m_write(pc),a0
	move.l	a0,d1
	bra	diedos
.cl:	move.l	#namebuf,d1
	jsr	_DeleteFile(a6)
	tst.l	d0
	bne.s	.dl
	lea	m_del(pc),a0
	move.l	a0,d1
	bra	diedos
.dl:	sf	tmpmade
	move.l	#tmpbuf,d1
	move.l	#namebuf,d2
	jsr	_Rename(a6)
	tst.l	d0
	bne.s	.rn
	lea	m_ren(pc),a0
	move.l	a0,d1
	bra	diedos
.rn:	move.l	rec,a4
	addq.l	#1,nconv
	move.l	2(a4),d0
	add.l	d0,sumin
	move.l	olen,d1
	add.l	d1,sumout
	move.l	d0,pargs+4
	move.l	d1,pargs+8
	lea	m_file(pc),a0
	bra	say
; the file has the converted length: it must be the converted file (its tag and CRC)
.done:	move.l	d0,d3
	move.l	outbuf,d2
	bsr	readfh
	bsr	closefh
	move.l	rec,a4
	move.l	outbuf,a0
	move.l	#'MRW1',d0
	cmp.b	#K_GFX,(a4)
	beq.s	.tg
	move.l	#'MRR1',d0
.tg:	cmp.l	(a0),d0
	bne.s	.bad
	move.l	10(a4),d0
	bsr	crc32
	move.l	rec,a4
	cmp.l	14(a4),d1
	bne.s	.bad
	addq.l	#1,nskip
	lea	m_skip(pc),a0
	bra	say
.bad:	move.l	10(a4),pargs+4
	lea	m_other(pc),a0
	move.l	a0,d1
	bra	die

; ------------------------------------------------------------------------------------------ packgfx
; rawbuf = the unpacked graphics file (rec's raw length, 128-byte tiles) -> outbuf; out: a1 = outbuf, d0 = length
packgfx:
	move.l	rec,a4
	move.l	6(a4),d0
	lsr.l	#7,d0			; tiles
	move.l	d0,gleft
	move.l	outbuf,a1
	move.l	#'MRW1',(a1)+
	move.w	d0,(a1)+
	clr.w	(a1)+
	move.l	a1,glen
	add.l	d0,a1
	btst	#0,d0
	beq.s	.ev
	clr.b	(a1)+
.ev:	move.l	a1,gcur
	move.l	outbuf,a0
	add.l	10(a4),a0
	move.l	a0,gend			; past the list's length: stop there (a wrong input)
	move.l	rawbuf,gtile
	tst.l	gleft
	beq.s	.x
.t:	move.l	gtile,a0
	move.l	gcur,a1
	bsr	zq_pack			; d0-d7 / a2-a6 trashed
	move.l	a1,d0
	sub.l	gcur,d0
	btst	#0,d0
	beq.s	.e
	clr.b	(a1)+
	addq.l	#1,d0
.e:	lsr.l	#1,d0
	move.l	glen,a0
	move.b	d0,(a0)+
	move.l	a0,glen
	move.l	a1,gcur
	cmp.l	gend,a1
	bhi.s	.x
	add.l	#128,gtile
	subq.l	#1,gleft
	bne.s	.t
.x:	move.l	gcur,d0
	move.l	outbuf,a1
	sub.l	a1,d0
	rts

; ------------------------------------------------------------------------------------------ helpers
; d0 = bytes -> d0 = the memory (or the error stop)
alloc:	move.l	d0,-(sp)
	move.l	4.w,a6
	moveq	#0,d1			; MEMF_ANY
	jsr	_AllocVec(a6)
	move.l	(sp)+,d1
	lea	mems,a0
.f:	tst.l	(a0)+
	bne.s	.f
	move.l	d0,-4(a0)
	beq.s	.nm
	rts
.nm:	move.l	d1,pargs
	lea	m_mem(pc),a0
	move.l	a0,d1
	bra	die

; fh -> d0 = the file's size (Seek to the end and back)
fsize:	move.l	dosb,a6
	move.l	fh,d1
	moveq	#0,d2
	moveq	#1,d3			; OFFSET_END
	jsr	_Seek(a6)
	move.l	fh,d1
	moveq	#0,d2
	moveq	#-1,d3			; OFFSET_BEGINNING
	jsr	_Seek(a6)
	tst.l	d0
	bmi.s	.e
	rts
.e:	lea	m_read(pc),a0
	move.l	a0,d1
	bra	diedos

; fh, d2 = the buffer, d3 = bytes (all of them or the error stop)
readfh:	move.l	dosb,a6
	move.l	fh,d1
	move.l	d3,-(sp)
	jsr	_Read(a6)
	cmp.l	(sp)+,d0
	beq.s	.x
	lea	m_read(pc),a0
	move.l	a0,d1
	bra	diedos
.x:	rts

closefh:
	move.l	dosb,a6
	move.l	fh,d1
	clr.l	fh
	jmp	_Close(a6)

; a0 = the format, pargs its arguments
say:	move.l	dosb,a6
	move.l	a0,d1
	move.l	#pargs,d2
	jmp	_VPrintf(a6)

; the error stop: d1 = the format (pargs its arguments); diedos adds the DOS error's text
diedos:	st	dofault
die:	move.l	d1,-(sp)
	move.l	dosb,a6
	jsr	_IoErr(a6)
	move.l	d0,ioe
	lea	m_err(pc),a0
	bsr	say
	move.l	(sp)+,a0
	bsr	say
	tst.b	dofault
	beq.s	.x
	move.l	ioe,d1
	lea	m_hdr(pc),a0
	move.l	a0,d2
	jsr	_PrintFault(a6)
.x:	move.l	#10,rc
	move.l	mainsp,sp
	bra.s	cleanup

badlist:
	move.l	argv+4,pargs
	lea	m_list(pc),a0
	move.l	a0,d1
	bra.s	die

; everything given back; d0 = rc
cleanup:
	move.l	dosb,a6
	move.l	fh,d1
	beq.s	.c1
	jsr	_Close(a6)
.c1:	tst.b	tmpmade
	beq.s	.c2
	move.l	#tmpbuf,d1
	jsr	_DeleteFile(a6)
.c2:	tst.b	cded
	beq.s	.c3
	move.l	oldcd,d1
	jsr	_CurrentDir(a6)
	move.l	dlock,d1
	jsr	_UnLock(a6)
.c3:	move.l	4.w,a6
	lea	mems,a2
.fm:	move.l	(a2)+,d0
	beq.s	.c4
	move.l	d0,a1
	jsr	_FreeVec(a6)
	bra.s	.fm
.c4:	move.l	dosb,a6
	move.l	rdargs,d1
	beq.s	.c5
	jsr	_FreeArgs(a6)
.c5:	move.l	rc,d0
	rts

; CRC-32 (zlib's), table-driven: a0 = data, d0.l = bytes -> d1 = the CRC; d0 d2 a0 a1 trashed
crcinit:
	lea	crctab,a0
	moveq	#0,d0
.n:	move.l	d0,d1
	moveq	#7,d2
.b:	lsr.l	#1,d1
	bcc.s	.z
	eor.l	#$edb88320,d1
.z:	dbf	d2,.b
	move.l	d1,(a0)+
	addq.w	#1,d0
	cmp.w	#256,d0
	bne.s	.n
	rts
crc32:	moveq	#-1,d1
	lea	crctab,a1
	subq.l	#1,d0
	bmi.s	.x
.l:	moveq	#0,d2
	move.b	(a0)+,d2
	eor.b	d1,d2
	lsr.l	#8,d1
	move.l	(a1,d2.w*4),d2
	eor.l	d2,d1
	subq.l	#1,d0
	bpl.s	.l
.x:	not.l	d1
	rts

	include	"shr.s"			; ShrinklerDecompress (src/hal/shr.s, as the game's)
	include	"zq.s"			; zq_pack (src/hal/zq.s, as the game's; zq_offs read pc-relative)

dosname:	dc.b	'dos.library',0
templ:		dc.b	'DRAWER/A,LIST/A',0
m_hdr:		dc.b	'MugConv',0
m_err:		dc.b	'MugConv: ERROR: ',0
m_cpu:		dc.b	'MugConv: ERROR: it needs a 68020 or better',10,0
m_usage:	dc.b	'usage: MugConv DRAWER LIST',10,0
m_open:		dc.b	'cannot open %s',10,0
m_drawer:	dc.b	'cannot find the drawer %s',10,0
m_list:		dc.b	'%s is not a MugConv list',10,0
m_mem:		dc.b	'out of memory (%ld bytes wanted)',10,0
m_read:		dc.b	'%s: a read failed',10,0
m_size:		dc.b	'%s: %ld bytes, the list says %ld (copy the game disks again)',10,0
m_clen:		dc.b	'%s: converted to %ld bytes, the list says %ld',10,0
m_crc:		dc.b	'%s: the converted file is not the expected one (CRC)',10,0
m_other:	dc.b	'%s: %ld bytes but not the converted file',10,0
m_write:	dc.b	'%s.cv: a write failed (disk full?)',10,0
m_del:		dc.b	'%s: cannot delete it (protected?)',10,0
m_ren:		dc.b	'%s.cv: cannot rename it',10,0
m_break:	dc.b	'stopped (Ctrl-C): run it again to finish',10,0
m_head:		dc.b	'MugConv: converting %ld files in %s',10,0
m_file:		dc.b	'  %-26s %7ld -> %7ld',10,0
m_skip:		dc.b	'  %-26s already converted',10,0
m_total:	dc.b	'MugConv: %ld files converted, %ld already; %ld -> %ld bytes; %ld.%ld s',10,0
		dc.b	'$VER: MugConv 1.0 (20.12.2026)',0
	even

	section	convbss,bss
dosb:		ds.l	1
stkmem:		ds.l	1
sss:		ds.l	3		; StackSwapStruct
rc:		ds.l	1
mainsp:		ds.l	1
rdargs:		ds.l	1
argv:		ds.l	2
fh:		ds.l	1
ioe:		ds.l	1
dlock:		ds.l	1
oldcd:		ds.l	1
listmem:	ds.l	1
listlen:	ds.l	1
nrec:		ds.l	1
pkbuf:		ds.l	1
rawbuf:		ds.l	1
outbuf:		ds.l	1
mems:		ds.l	6		; every allocation (0 ends)
rec:		ds.l	1
obuf:		ds.l	1
olen:		ds.l	1
gleft:		ds.l	1
glen:		ds.l	1
gcur:		ds.l	1
gend:		ds.l	1
gtile:		ds.l	1
nconv:		ds.l	1
nskip:		ds.l	1
sumin:		ds.l	1
sumout:		ds.l	1
ds0:		ds.l	3
ds1:		ds.l	3
pargs:		ds.l	8
crctab:		ds.l	256
namebuf:	ds.b	32
tmpbuf:		ds.b	32
dofault:	ds.b	1
tmpmade:	ds.b	1
cded:		ds.b	1
