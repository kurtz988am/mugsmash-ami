; Mug Smashers Amiga - bootblock of the AmigaOS test disk (tools/build/bench.py ostest,
; docs/bench.md 7): boots AmigaDOS from this disk, as an installed floppy does on Kickstart
; 2.0 and later. Kickstart calls offset 12 with A6 = ExecBase; returning D0 = 0 and A0 = the
; dos.library resident's init routine lets the boot strap start AmigaDOS, which then runs
; S:Startup-Sequence. bench.py computes the checksum.
;
; Build: vasmm68k_mot -Fbin -m68000 -o build/bench/os/osboot.bin src/bench/osboot.s

LVO_FindResident = -96
RT_INIT		= 22

	org	0
	dc.b	'DOS',1			; Fast File System disk
	dc.l	0			; checksum (bench.py)
	dc.l	880			; root block
	lea	dosname(pc),a1
	jsr	LVO_FindResident(a6)
	tst.l	d0
	beq.s	.fail
	move.l	d0,a0
	move.l	RT_INIT(a0),a0
	moveq	#0,d0
	rts
.fail:	moveq	#-1,d0
	rts
dosname:	dc.b	'dos.library',0
	even
