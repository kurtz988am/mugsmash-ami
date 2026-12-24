; Mug Smashers Amiga - standalone test payload for the BG renderer (src/hal/bg.s), A1200.
; Build and run: tools/amiga/bgtest.py (it generates the data file into build/m1/bgtest/;
; the data is derived from the user's ROMs and MAME captures and never leaves build/).
;   vasmm68k_mot -Fbin -m68020 -I src -I build/m1/bgtest -o build/m1/bgtest/bgtest.bin src/test/bgtest.s
;
; Plays a list of snapshots (layer-1 VRAM + raw scroll registers) like the game would:
; in each VERTB it writes the snapshot into $082000 / $0C0000-$0C0007 and then calls
; bg_frame, exactly where the HAL calls it after the game's vblank body. A snapshot stays
; for its hold time; a "sweep" snapshot adds (dx, dy) to registers 2 and 3 every frame
; from frame SWEEP0 on (moving fine scroll and wrap points).
;
; Status block at $1FF000 (same layout as the M1 HAL where it overlaps):
;   +$00 'MUG1'  +$04 VERTB count  +$10 address of bg_shadow  +$14 address of bg_scroll
;   +$40 snapshot index  +$44 frame within the snapshot (0 = loaded this frame)
;   +$48 1 when the last snapshot has finished its hold time
;   +$4C VPOSR:VHPOSR last read by the idle loop (where the emulator stopped)
;   +$50 copy of bg_stats (BGS_SIZE bytes) after each bg_frame
;   +$78 VERTB count of the last completed handler  +$7C VPOSR:VHPOSR at its end
; Cost log at LOG: per VERTB, w snapshot, w frame in snapshot, w cells, w blits, l bg_frame
; CPU colour clocks, l colour clocks until the blitter was idle (bg_stats of that call).
;
; Data file bgtest_data.bin (big endian, offsets from its start):
;   +0 'BGTD'  +4 l snapshots  +8 l VRAM images  +12 l offset of the snapshot table
;   +16 l offset of the VRAM images (4096 bytes each)  +20 l blobs  +24 l offset of the blob
;   table (per blob: l offset, l length (multiple of 4), l destination)
;   snapshot entry (16 bytes): w VRAM image, w reg0, w reg1, w reg2, w reg3, w dx, w dy, w hold

	machine	68020

LOADADDR	= $100800
STATUS		= $1FF000
LOG		= $1E0000		; 4096 x 16 bytes, indexed by VERTB count & 4095
SWEEP0		= 48

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
start:
	lea	$dff000,a6
	move.w	#$7fff,$9a(a6)
	move.w	#$7fff,$9c(a6)
	lea	STATUS,a5
	move.l	a5,a0
	move.w	#$100/4-1,d0
.cs:	clr.l	(a0)+
	dbf	d0,.cs
	move.l	#'MUG1',(a5)
	; tile store blobs to their places (all below the payload)
	lea	bgt_data,a4
	move.l	20(a4),d7
	move.l	24(a4),d0
	lea	(a4,d0.l),a3
	bra.s	.bnext
.blob:	move.l	(a3)+,d0
	move.l	(a3)+,d1
	move.l	(a3)+,a1
	lea	(a4,d0.l),a0
	lsr.l	#2,d1
	bra.s	.bc1
.bc:	move.l	(a0)+,(a1)+
.bc1:	subq.l	#1,d1
	bpl.s	.bc
.bnext:	subq.l	#1,d7
	bpl.s	.blob
	moveq	#0,d1
	bsr	load_snap
	bsr	bg_init
	move.l	#bg_shadow,$10(a5)
	move.l	#bg_scroll,$14(a5)
	move.l	#vbl,$6c.w
	move.w	#$7fff,$9c(a6)
	move.w	#$c020,$9a(a6)		; INTEN|VERTB
	move.w	#$2000,sr
.idle:	move.l	$dff004,$4c(a5)		; beam position (shows where a dump was taken)
	bra.s	.idle

vbl:	movem.l	d0-d7/a0-a6,-(sp)
	lea	$dff000,a6
	lea	STATUS,a5
	lea	bgt_data,a4
	addq.l	#1,4(a5)
	move.l	$40(a5),d1
	bsr	snap_entry
	move.l	$44(a5),d0
	addq.l	#1,d0
	cmp.w	14(a3),d0
	bcs.s	.same
	move.l	d1,d2
	addq.l	#1,d2
	cmp.l	4(a4),d2
	bcs.s	.next
	move.l	#1,$48(a5)		; finished: stay on the last snapshot
	bra.s	.same
.next:	move.l	d2,d1
	bsr	load_snap		; (keeps d1, a3 = entry)
	moveq	#0,d0
	move.l	d0,$44(a5)
	move.l	d1,$40(a5)
	bra.s	.sw
.same:	move.l	d0,$44(a5)
.sw:
	; sweep: move the raw scroll registers 2/3
	cmp.l	#SWEEP0,d0
	bcs.s	.nosw
	move.w	BG_REG2,d2
	add.w	10(a3),d2
	and.w	#$1ff,d2
	move.w	d2,BG_REG2
	move.w	BG_REG3,d2
	add.w	12(a3),d2
	and.w	#$1ff,d2
	move.w	d2,BG_REG3
.nosw:	bsr	bg_frame
	move.l	4(a5),d0
	and.l	#4095,d0
	lsl.l	#4,d0
	lea	LOG,a1
	add.l	d0,a1
	move.w	$42(a5),(a1)+
	move.w	$46(a5),(a1)+
	lea	bg_stats,a0
	move.w	BGS_CELLS(a0),(a1)+
	move.w	BGS_BLITS(a0),(a1)+
	move.l	BGS_CPU(a0),(a1)+
	move.l	BGS_DRAIN(a0),(a1)+
	lea	bg_stats,a0
	lea	$50(a5),a1
	moveq	#BGS_SIZE/2-1,d0
.st:	move.w	(a0)+,(a1)+
	dbf	d0,.st
	move.l	4(a5),$78(a5)		; handler finished for this VERTB count
	move.l	$dff004,$7c(a5)
	move.w	#$0020,$9c(a6)
	move.w	#$0020,$9c(a6)
	movem.l	(sp)+,d0-d7/a0-a6
	rte

; d1.l = snapshot index -> a3 = its table entry
snap_entry:
	move.l	12(a4),d0
	lea	(a4,d0.l),a3
	move.l	d1,d0
	lsl.l	#4,d0
	add.l	d0,a3
	rts

; d1.l = snapshot index: write its VRAM image and scroll registers (game order 2, 3, 0, 1)
load_snap:
	bsr.s	snap_entry
	moveq	#0,d0
	move.w	(a3),d0
	moveq	#12,d2
	lsl.l	d2,d0
	add.l	16(a4),d0
	lea	(a4,d0.l),a0
	lea	BG_VRAM,a1
	move.w	#4096/4-1,d0
.cp:	move.l	(a0)+,(a1)+
	dbf	d0,.cp
	move.w	6(a3),$0c0004
	move.w	8(a3),$0c0006
	move.w	2(a3),$0c0000
	move.w	4(a3),$0c0002
	rts

	include	"hal/bg.s"

	cnop	0,4
bgt_data:	incbin	"bgtest_data.bin"
