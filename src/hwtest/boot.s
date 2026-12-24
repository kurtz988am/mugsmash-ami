; Mug Smashers Amiga - real-hardware test disk: bootblock (Kickstart 1.2 to 3.1, 68000-68060).
;
; Unlike src/boot/boot.s this bootblock keeps the operating system alive: the test program
; borrows the machine, gives it back to save its results through trackdisk.device, and
; reboots at the end. The disk is a valid OFS disk (DOS\0); tools/build/hwtest.py writes the
; filesystem, this bootblock, the program and the parameter block below.
;
; Build: vasmm68k_mot -Fbin -m68000 -o boot.bin src/hwtest/boot.s
;
; 1. Kickstart calls offset 12 with A1 = trackdisk IOStdReq (DF0:, open), A6 = ExecBase.
; 2. AllocMem(p_length, MEMF_CHIP|MEMF_CLEAR) (Kickstart 1.x trackdisk reads into chip RAM
;    only), CMD_READ of p_length bytes from disk byte offset p_offset, motor off.
; 3. Instruction caches cleared (CacheClearU on exec 37+), then a jump to the program's first
;    byte (position-independent relocation stub) with A0 = program, A1 = IOStdReq,
;    A6 = ExecBase, D0 = p_flags, user mode, OS running. The program never returns.
; On a load failure the screen turns red.

MEMF_CHIP	= 2
MEMF_CLEAR	= $10000
CMD_READ	= 2
TD_MOTOR	= 9
IO_COMMAND	= 28
IO_ERROR	= 31
IO_LENGTH	= 36
IO_DATA		= 40
IO_OFFSET	= 44
LVO_AllocMem	= -198
LVO_DoIO	= -456
LVO_CacheClearU	= -636
LIB_VERSION	= 20

	org	0
	dc.b	'DOS',0			; 0: OFS disk
	dc.l	0			; 4: checksum (hwtest.py)
	dc.l	880			; 8: root block
	bra.w	start			; 12: Kickstart enters here
	dc.b	'MUGH'			; 16: parameter block magic
p_offset:	dc.l	1024		; 20: disk byte offset of the program (multiple of 512)
p_length:	dc.l	0		; 24: bytes to load (multiple of 512)
p_flags:	dc.l	0		; 28: passed to the program in D0

start:
	move.l	a1,a3			; a3 = IOStdReq
	move.l	p_length(pc),d0
	move.l	#MEMF_CHIP|MEMF_CLEAR,d1
	jsr	LVO_AllocMem(a6)
	tst.l	d0
	beq.s	fail
	move.l	d0,a4			; a4 = program buffer
	move.l	a3,a1
	move.w	#CMD_READ,IO_COMMAND(a1)
	move.l	a4,IO_DATA(a1)
	move.l	p_length(pc),IO_LENGTH(a1)
	move.l	p_offset(pc),IO_OFFSET(a1)
	jsr	LVO_DoIO(a6)
	tst.b	IO_ERROR(a3)
	bne.s	fail
	move.l	a3,a1
	move.w	#TD_MOTOR,IO_COMMAND(a1)
	clr.l	IO_LENGTH(a1)		; motor off
	jsr	LVO_DoIO(a6)
	cmp.w	#37,LIB_VERSION(a6)
	blo.s	.go
	jsr	LVO_CacheClearU(a6)	; the program was just written to RAM
.go:	move.l	a3,a1
	move.l	a4,a0
	move.l	p_flags(pc),d0
	jmp	(a4)

fail:	lea	$dff000,a0
	move.w	#$7fff,$9a(a0)
	move.w	#$7fff,$96(a0)
.red:	move.w	#$0f00,$180(a0)
	bra.s	.red

	dcb.b	1024-*,0
