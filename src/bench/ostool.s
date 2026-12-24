; Mug Smashers Amiga - "mbtool", the AmigaDOS test tool of the benchmark disk's AmigaOS tests
; (tools/build/bench.py ostest, docs/bench.md 7). An AmigaDOS command (hunk executable, only
; dos.library and exec.library calls): AmigaOS 3.1 boots from the test disk in DF0 and runs it
; from S:Startup-Sequence, with the benchmark disk in DF1.
;
;   mbtool b NAME   list DF1:, Info (validated?), read DF1:RESULT01.TXT and copy it to
;                   DF0:RESULT01.TXT, try to delete DF1:MUGBENCH.BIN (must be refused), delete
;                   DF1:RESULT01.TXT, write DF1:FOREIGN.DAT (20,000 bytes) and DF1:NAME (1,000
;                   bytes; NAME hashes to RESULT01.TXT's slot), Info again
;   mbtool d NAME   list DF1:, Info, copy DF1:RESULT01.TXT to DF0:RESULT01B.TXT, check that
;                   DF1:FOREIGN.DAT and DF1:NAME are intact
;   mbtool v        wait until AmigaOS has validated DF1: (its bitmap flag was invalid), list
;
; Every step logs a line ("OK ..." / "FAIL ..."). The log is kept in a chip RAM buffer behind
; 'MBTL', state ('RUN ', 'DONE' or 'FAIL'), for the emulator harness, and written to
; DF0:TOOLLOG.TXT at the end. Formatting: src/hwtest/text.s.
;
; Build: vasmm68k_mot -Fhunkexe -m68000 -nosym -I . -o build/bench/os/mbtool src/bench/ostool.s

LVO_OpenLibrary	= -552
LVO_CloseLibrary = -414
LVO_AllocMem	= -198
LVO_Open	= -30
LVO_Close	= -36
LVO_Read	= -42
LVO_Write	= -48
LVO_Output	= -60
LVO_DeleteFile	= -72
LVO_Lock	= -84
LVO_UnLock	= -90
LVO_Examine	= -102
LVO_ExNext	= -108
LVO_Info	= -114
LVO_IoErr	= -132
LVO_Delay	= -198
LVO_Inhibit	= -726
MODE_OLDFILE	= 1005
MODE_NEWFILE	= 1006
ACCESS_READ	= -2
MEMF_CHIP	= 2
MEMF_CLEAR	= $10000
ID_VALIDATED	= 82
LOGSIZE		= 16384
BUFSIZE		= 40000

	section	code,code
start:
	move.l	sp,savesp
	lea	argbuf,a1		; the arguments: mode letter, optional name
	subq.l	#1,d0
	bmi	.ae
	cmp.l	#60,d0
	blo	.ac
	moveq	#59,d0
.ac:	move.b	(a0)+,(a1)+
	dbf	d0,.ac
.ae:	clr.b	(a1)
	move.l	4.w,a6
	lea	dosname(pc),a1
	moveq	#37,d0
	jsr	LVO_OpenLibrary(a6)
	move.l	d0,dosbase
	beq	.x
	move.l	#LOGSIZE,d0
	move.l	#MEMF_CHIP|MEMF_CLEAR,d1
	jsr	LVO_AllocMem(a6)
	move.l	d0,logmem
	beq	.cl
	move.l	d0,a0
	move.l	#'MBTL',(a0)
	move.l	#'RUN ',4(a0)
	addq.l	#8,d0
	move.l	d0,rpt_buf
	bsr	rpt_init
	move.l	#BUFSIZE,d0
	moveq	#0,d1
	jsr	LVO_AllocMem(a6)
	move.l	d0,databuf
	move.l	dosbase,a6
	bsr	parseargs
	bsr	rpt_si
	dc.b	'MBTOOL step ',0
	even
	move.b	mode,d0
	bsr	rpt_c
	bsr	rpt_sp
	lea	name,a0
	bsr	rpt_s
	bsr	rpt_nl
	move.b	mode,d0
	cmp.b	#'b',d0
	bne	.m1
	bsr	step_b
	bra	.end
.m1:	cmp.b	#'d',d0
	bne	.m2
	bsr	step_d
	bra	.end
.m2:	cmp.b	#'v',d0
	bne	.m3
	bsr	step_v
	bra	.end
.m3:	bsr	rpt_si
	dc.b	'FAIL unknown step',10,0
	even
	st	failed
.end:	bsr	flushdf1
	bsr	rpt_si
	dc.b	'END ',0
	even
	lea	s_ok(pc),a0
	tst.b	failed
	beq	.e1
	lea	s_fail(pc),a0
.e1:	bsr	rpt_s
	bsr	rpt_nl
	; the log to DF0:TOOLLOG.TXT and the console
	lea	n_log(pc),a0
	move.l	rpt_buf,a1
	move.l	4(a1),d0
	lea	RPT_HDR(a1),a1
	bsr	writefile
	jsr	LVO_Output(a6)
	move.l	d0,d1
	beq	.st
	move.l	rpt_buf,a1
	move.l	4(a1),d3
	lea	RPT_HDR(a1),a1
	move.l	a1,d2
	jsr	LVO_Write(a6)
.st:	move.l	logmem,a0
	move.l	#'DONE',4(a0)
	tst.b	failed
	beq	.cl
	move.l	#'FAIL',4(a0)
.cl:	move.l	4.w,a6
	move.l	dosbase,a1
	jsr	LVO_CloseLibrary(a6)
.x:	move.l	savesp,sp
	moveq	#0,d0
	rts

; ---------------------------------------------------------------- steps
step_b:
	bsr	info
	bsr	dirlist
	lea	n_res(pc),a0		; read RESULT01.TXT, copy it to DF0:
	bsr	readfile
	bmi	.f1
	move.l	d0,d7
	bsr	rpt_si
	dc.b	'OK read DF1:RESULT01.TXT, bytes ',0
	even
	move.l	d7,d0
	bsr	rpt_d
	bsr	rpt_si
	dc.b	' sum ',0
	even
	move.l	d7,d0
	bsr	bufsum
	bsr	rpt_d
	bsr	rpt_nl
	lea	n_copy(pc),a0
	move.l	databuf,a1
	move.l	d7,d0
	bsr	writefile
	bra	.c1
.f1:	bsr	rpt_si
	dc.b	'FAIL cannot read DF1:RESULT01.TXT',10,0
	even
	st	failed
.c1:	lea	n_prog(pc),a0		; MUGBENCH.BIN must refuse deletion
	move.l	a0,d1
	jsr	LVO_DeleteFile(a6)
	tst.l	d0
	bne	.del
	jsr	LVO_IoErr(a6)
	move.l	d0,d7
	cmp.l	#222,d7			; ERROR_DELETE_PROTECTED
	bne	.de
	bsr	rpt_si
	dc.b	'OK DF1:MUGBENCH.BIN is delete-protected (error 222)',10,0
	even
	bra	.c2
.de:	bsr	rpt_si
	dc.b	'FAIL deleting DF1:MUGBENCH.BIN gave error ',0
	even
	move.l	d7,d0
	bsr	rpt_d
	bsr	rpt_nl
	st	failed
	bra	.c2
.del:	bsr	rpt_si
	dc.b	'FAIL DF1:MUGBENCH.BIN was deleted',10,0
	even
	st	failed
.c2:	lea	n_res(pc),a0		; delete RESULT01.TXT
	move.l	a0,d1
	jsr	LVO_DeleteFile(a6)
	tst.l	d0
	beq	.f3
	bsr	rpt_si
	dc.b	'OK deleted DF1:RESULT01.TXT',10,0
	even
	bra	.c3
.f3:	bsr	rpt_si
	dc.b	'FAIL cannot delete DF1:RESULT01.TXT',10,0
	even
	st	failed
.c3:	move.l	#20000,d0		; foreign files
	lea	n_for(pc),a0
	bsr	writepat
	move.l	#1000,d0
	lea	name,a0
	bsr	writepat
	bsr	flushdf1
	bsr	info
	bra	dirlist

step_d:
	bsr	info
	bsr	dirlist
	lea	n_res(pc),a0
	bsr	readfile
	bmi	.f1
	move.l	d0,d7
	bsr	rpt_si
	dc.b	'OK read DF1:RESULT01.TXT (second session), bytes ',0
	even
	move.l	d7,d0
	bsr	rpt_d
	bsr	rpt_si
	dc.b	' sum ',0
	even
	move.l	d7,d0
	bsr	bufsum
	bsr	rpt_d
	bsr	rpt_nl
	lea	n_copy2(pc),a0
	move.l	databuf,a1
	move.l	d7,d0
	bsr	writefile
	bra	.c1
.f1:	bsr	rpt_si
	dc.b	'FAIL cannot read DF1:RESULT01.TXT (second session)',10,0
	even
	st	failed
.c1:	move.l	#20000,d0
	lea	n_for(pc),a0
	bsr	checkpat
	move.l	#1000,d0
	lea	name,a0
	bra	checkpat

step_v:
	moveq	#0,d7			; seconds waited
.w:	bsr	diskstate
	cmp.l	#ID_VALIDATED,d0
	beq	.ok
	moveq	#50,d1
	jsr	LVO_Delay(a6)
	addq.l	#1,d7
	cmp.l	#180,d7
	blo	.w
	bsr	rpt_si
	dc.b	'FAIL DF1: not validated after 180 s',10,0
	even
	st	failed
	bra	.l
.ok:	bsr	rpt_si
	dc.b	'OK DF1: validated after ',0
	even
	move.l	d7,d0
	bsr	rpt_d
	bsr	rpt_si
	dc.b	' s',10,0
	even
.l:	bsr	info
	bra	dirlist

; ---------------------------------------------------------------- DOS helpers
; d0 = id_DiskState of DF1: (-1: no lock)
diskstate:
	movem.l	d1-d3/a0-a1,-(sp)
	lea	n_df1(pc),a0
	move.l	a0,d1
	moveq	#ACCESS_READ,d2
	jsr	LVO_Lock(a6)
	move.l	d0,d3
	moveq	#-1,d0
	tst.l	d3
	beq	.x
	move.l	d3,d1
	move.l	#infodata,d2
	jsr	LVO_Info(a6)
	move.l	d3,d1
	jsr	LVO_UnLock(a6)
	move.l	infodata+8,d0
.x:	movem.l	(sp)+,d1-d3/a0-a1
	rts

info:
	bsr	diskstate
	move.l	d0,d7
	bsr	rpt_si
	dc.b	'INFO DF1: state ',0
	even
	move.l	d7,d0
	bsr	rpt_d
	bsr	rpt_si
	dc.b	' blocks ',0
	even
	move.l	infodata+12,d0
	bsr	rpt_d
	bsr	rpt_si
	dc.b	' used ',0
	even
	move.l	infodata+16,d0
	bsr	rpt_d
	bsr	rpt_nl
	cmp.l	#ID_VALIDATED,d7
	beq	.ok
	bsr	rpt_si
	dc.b	'FAIL DF1: is not validated',10,0
	even
	st	failed
	rts
.ok:	bsr	rpt_si
	dc.b	'OK DF1: validated',10,0
	even
	rts

dirlist:
	movem.l	d1-d7/a0-a1,-(sp)
	lea	n_df1(pc),a0
	move.l	a0,d1
	moveq	#ACCESS_READ,d2
	jsr	LVO_Lock(a6)
	move.l	d0,d7
	beq	.f
	move.l	d7,d1
	move.l	#fib,d2
	jsr	LVO_Examine(a6)
	tst.l	d0
	beq	.u
.n:	move.l	d7,d1
	move.l	#fib,d2
	jsr	LVO_ExNext(a6)
	tst.l	d0
	beq	.u
	bsr	rpt_si
	dc.b	'LIST ',0
	even
	lea	fib+8,a0		; fib_FileName
	bsr	rpt_s
	bsr	rpt_si
	dc.b	' size ',0
	even
	move.l	fib+124,d0		; fib_Size
	bsr	rpt_d
	bsr	rpt_si
	dc.b	' prot ',0
	even
	move.l	fib+116,d0		; fib_Protection
	bsr	rpt_d
	bsr	rpt_nl
	bra	.n
.u:	move.l	d7,d1
	jsr	LVO_UnLock(a6)
	bra	.x
.f:	bsr	rpt_si
	dc.b	'FAIL cannot lock DF1:',10,0
	even
	st	failed
.x:	movem.l	(sp)+,d1-d7/a0-a1
	rts

; a0 = name: read into databuf. d0 = bytes (N flag set: error)
readfile:
	movem.l	d1-d4,-(sp)
	move.l	a0,d1
	move.l	#MODE_OLDFILE,d2
	jsr	LVO_Open(a6)
	move.l	d0,d4
	beq	.f
	move.l	d4,d1
	move.l	databuf,d2
	move.l	#BUFSIZE,d3
	jsr	LVO_Read(a6)
	move.l	d0,d3
	move.l	d4,d1
	jsr	LVO_Close(a6)
	move.l	d3,d0
	bra	.x
.f:	moveq	#-1,d0
.x:	movem.l	(sp)+,d1-d4
	tst.l	d0
	rts

; a0 = name, a1 = data, d0 = bytes: write a file, log it
writefile:
	movem.l	d0-d5/a0-a2,-(sp)
	move.l	a0,a2			; (DOS calls change a0/a1)
	move.l	a1,d5
	move.l	d0,d4
	move.l	a2,d1
	move.l	#MODE_NEWFILE,d2
	jsr	LVO_Open(a6)
	move.l	d0,d3
	beq	.f
	move.l	d3,d1
	move.l	d5,d2
	move.l	d3,-(sp)
	move.l	d4,d3
	jsr	LVO_Write(a6)
	move.l	(sp)+,d1
	move.l	d0,d5
	jsr	LVO_Close(a6)
	cmp.l	d4,d5
	bne	.f
	bsr	rpt_si
	dc.b	'OK wrote ',0
	even
	move.l	a2,a0
	bsr	rpt_s
	bsr	rpt_si
	dc.b	', bytes ',0
	even
	move.l	d4,d0
	bsr	rpt_d
	bsr	rpt_nl
	bra	.x
.f:	bsr	rpt_si
	dc.b	'FAIL cannot write ',0
	even
	move.l	a2,a0
	bsr	rpt_s
	bsr	rpt_nl
	st	failed
.x:	movem.l	(sp)+,d0-d5/a0-a2
	rts

; a0 = name, d0 = bytes: a file of the test pattern (byte i = (i * 7 + 3) & 255)
writepat:
	movem.l	d0-d2/a0-a1,-(sp)
	move.l	databuf,a1
	moveq	#0,d1
.l:	move.l	d1,d2
	mulu	#7,d2
	addq.l	#3,d2
	move.b	d2,(a1)+
	addq.l	#1,d1
	cmp.l	d0,d1
	blo	.l
	move.l	databuf,a1
	bsr	writefile
	movem.l	(sp)+,d0-d2/a0-a1
	rts

; a0 = name, d0 = bytes: the file holds exactly the test pattern
checkpat:
	movem.l	d0-d3/a0-a1,-(sp)
	move.l	d0,d3
	move.l	a0,-(sp)
	bsr	readfile
	move.l	(sp)+,a0
	cmp.l	d3,d0
	bne	.f
	move.l	databuf,a1
	moveq	#0,d1
.l:	move.l	d1,d2
	mulu	#7,d2
	addq.l	#3,d2
	cmp.b	(a1)+,d2
	bne	.f
	addq.l	#1,d1
	cmp.l	d3,d1
	blo	.l
	bsr	rpt_si
	dc.b	'OK intact ',0
	even
	bsr	rpt_s
	bsr	rpt_nl
	bra	.x
.f:	bsr	rpt_si
	dc.b	'FAIL changed or missing ',0
	even
	bsr	rpt_s
	bsr	rpt_nl
	st	failed
.x:	movem.l	(sp)+,d0-d3/a0-a1
	rts

; let the file system write its buffers: wait, then inhibit DF1: and release it
flushdf1:
	movem.l	d0-d2/a0-a1,-(sp)
	moveq	#100,d1
	jsr	LVO_Delay(a6)
	lea	n_df1(pc),a0
	move.l	a0,d1
	moveq	#-1,d2
	jsr	LVO_Inhibit(a6)
	lea	n_df1(pc),a0
	move.l	a0,d1
	moveq	#0,d2
	jsr	LVO_Inhibit(a6)
	moveq	#100,d1
	jsr	LVO_Delay(a6)
	movem.l	(sp)+,d0-d2/a0-a1
	rts

; d0 = byte sum of the first d0 bytes of databuf
bufsum:
	movem.l	d1-d2/a0,-(sp)
	move.l	databuf,a0
	move.l	d0,d1
	moveq	#0,d0
	moveq	#0,d2
	bra	.t
.l:	move.b	(a0)+,d2
	add.l	d2,d0
.t:	subq.l	#1,d1
	bpl	.l
	movem.l	(sp)+,d1-d2/a0
	rts

rpt_d:
	move.l	d1,-(sp)
	moveq	#0,d1
	bsr	rpt_dec
	move.l	(sp)+,d1
	rts

; argbuf "x NAME..." -> mode, name = "DF1:NAME"
parseargs:
	lea	argbuf,a0
.s:	move.b	(a0)+,d0
	beq	.x
	cmp.b	#' ',d0
	beq	.s
	move.b	d0,mode
.t:	move.b	(a0)+,d0		; to the next blank
	beq	.x
	cmp.b	#' ',d0
	bne	.t
.b:	move.b	(a0)+,d0
	cmp.b	#' ',d0
	beq	.b
	subq.l	#1,a0
	lea	name,a1
	move.l	#'DF1:',(a1)+
.c:	move.b	(a0)+,d0
	cmp.b	#' ',d0
	bls	.e
	move.b	d0,(a1)+
	bra	.c
.e:	clr.b	(a1)
.x:	rts

dosname:	dc.b	'dos.library',0
n_df1:		dc.b	'DF1:',0
n_res:		dc.b	'DF1:RESULT01.TXT',0
n_prog:		dc.b	'DF1:MUGBENCH.BIN',0
n_for:		dc.b	'DF1:FOREIGN.DAT',0
n_copy:		dc.b	'DF0:RESULT01.TXT',0
n_copy2:	dc.b	'DF0:RESULT01B.TXT',0
n_log:		dc.b	'DF0:TOOLLOG.TXT',0
s_ok:		dc.b	'OK',0
s_fail:		dc.b	'FAIL',0
	even

	include	"src/hwtest/text.s"

	section	data,bss
	cnop	0,4
fib:		ds.b	260		; FileInfoBlock (longword aligned)
infodata:	ds.b	36		; InfoData
savesp:		ds.l	1
dosbase:	ds.l	1
logmem:		ds.l	1
databuf:	ds.l	1
rpt_buf:	ds.l	1
rpt_ptr:	ds.l	1
scr_base:	ds.l	1
font8:		ds.b	96*8
numbuf:		ds.b	12
argbuf:		ds.b	64
name:		ds.b	64
mode:		ds.b	1
failed:		ds.b	1
