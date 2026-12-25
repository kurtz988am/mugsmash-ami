; Mug Smashers Amiga - M2 tile decoder (T3): gfx_init, gfx_decode (docs/spr-renderer.md 6).
; Shared by the sprite renderer (spr.s, sprite tiles) and the playfield (T1's pf.s, tilemap
; tiles). Interface: src/hal/m2api.i ("gfx_"); store directory: m2api.i SD_* (T5 owns it).
;
; gfx_decode a0 = destination (tile entry, MAP_TE_SIZE = 160 bytes: 16 lines x [plane 0, 1, 2,
;            3, mask] words), d0.w = tile number, d1.w = GFX_FLIPX | GFX_FLIPY | set
;            (GFX_SET_SPR, GFX_SET_TILE). Out: d0.l = 0 decoded, -1 tile not in the store
;            (the destination is then cleared: a transparent tile, and r_stats RT_DECMISS
;            counts it). Preserves every other register. Not re-entrant (one block buffer);
;            call it from one context at a time.
;
; Misses (T7): every "not in the store" answer adds 1 to RT_DECMISS (MAP_R_STATS), so a
; content set that lacks a tile the game shows is not silent; m2run.py m2check and
; tools/amiga/m2play.py fail on a nonzero count. A directory of another format version counts
; as "no store" (every tile a miss).
;
; Steps (store format MST1 version 2, tools/build/stores.py):
;  1. Directory lookup: page = tile >> 6 in the set's page table (long: page address, 0 =
;     absent), block index = page[tile & 63] (word, $FFFF = absent), block address = block
;     table[index] (long, 0 = not loaded).
;  2. ZX0 unpack of the block into a 128-byte buffer (gfx_unzx0): 16 lines of 8 bytes, one
;     byte per pair of pixels, left pair first. A byte holds the pair's four planes as bit
;     pairs (left pixel in the higher bit): bits 7-6 plane 2, 5-4 plane 0, 3-2 plane 3, 1-0
;     plane 1. Byte for byte this is a renaming of the 4 bpp chunky byte, so a block packs
;     exactly as the chunky tile did (true bitplane rows pack 16-24 % worse and do not fit).
;  3. Line conversion in registers (GFX_LINE): a line is two longs; with the index of a bit
;     in them written as (long ; b4 b3 b2 b1 b0), exchanging the index bits (long, b3), then
;     (long, b1), then (b4, b2) in both longs leaves planes (0, 1) in one long and (2, 3) in
;     the other, in output order: 4 delta swaps (the chunky form needed 7). Flip x first
;     exchanges the two longs, reverses the bytes of each and exchanges the two bits of every
;     bit pair. Flip y writes the lines bottom-up. The mask word is the OR of the four planes.
; Each loop (unpack, lines, flipped lines) is under 256 bytes, the 68020's instruction cache.
; Cost (emulated A1200, docs/spr-renderer.md 8): measured by tools/amiga/sprtest.py bench.

	include	"m2api.i"

	ifne	SD_MAGIC
	fail	"gfx.s: SD_MAGIC is expected at offset 0"
	endc
	ifne	(GFX_FLIPX-1)|(GFX_FLIPY-2)
	fail	"gfx.s: GFX_FLIPX and GFX_FLIPY are expected in bits 0 and 1"
	endc

GFX_REGS	reg	d1-d7/a0-a2
GFX_F_DST	= 7*4			; the saved a0 (the destination) in the frame of GFX_REGS

; d1 (first), d0 = the two longs of a stored line -> (a1): planes 0-3 and the mask, 10 bytes.
; d3 = 12 (as a shift count: bits 0-5), d4-d6 = the masks, a2 = destination step. Uses d2.
GFX_LINE	macro
	move.l	d0,d2			; index bits (long, 3): d1 bit i <-> d0 bit i + 8
	lsr.l	#8,d2
	eor.l	d1,d2
	and.l	d4,d2
	eor.l	d2,d1
	lsl.l	#8,d2
	eor.l	d2,d0
	move.l	d0,d2			; index bits (long, 1): d1 bit i <-> d0 bit i + 2
	lsr.l	#2,d2
	eor.l	d1,d2
	and.l	d5,d2
	eor.l	d2,d1
	lsl.l	#2,d2
	eor.l	d2,d0
	move.l	d0,d2			; index bits (4, 2) in both longs: bit i <-> bit i + 12
	lsr.l	d3,d2
	eor.l	d0,d2
	and.l	d6,d2
	eor.l	d2,d0
	lsl.l	d3,d2
	eor.l	d2,d0
	move.l	d1,d2
	lsr.l	d3,d2
	eor.l	d1,d2
	and.l	d6,d2
	eor.l	d2,d1
	lsl.l	d3,d2
	eor.l	d2,d1
	move.l	d0,(a1)+		; planes 0, 1
	move.l	d1,(a1)+		; planes 2, 3
	or.l	d1,d0			; mask = P0 | P1 | P2 | P3
	move.l	d0,d2
	swap	d2
	or.w	d2,d0
	move.w	d0,(a1)+
	add.l	a2,a1
	endm

	cnop	0,4
; ---------------------------------------------------------------- gfx_init
gfx_init:
	rts

; ---------------------------------------------------------------- gfx_miss
; No block (absent page, tile or block, wrong set, no store or another format version): count
; it, clear the destination and answer -1. Before the entry: in reach of the lookup's short
; branches and out of the code a decode runs through.
gfx_miss:
	ifd	GFX_MISSLOG
	bsr	gfx_mlg			; counts and logs (2 bytes shorter: the short branches here)
	else
	addq.l	#1,MAP_R_STATS+RT_DECMISS
	endc
	move.l	GFX_F_DST(sp),a0
	moveq	#MAP_TE_SIZE/4-1,d0
.cl:	clr.l	(a0)+
	dbf	d0,.cl
	moveq	#-1,d0
	movem.l	(sp)+,GFX_REGS
	rts

	cnop	0,4
; ---------------------------------------------------------------- gfx_decode
	ifd	GFX_MISSLOG
gfx_decode_r:				; measuring: gfx_decode is the log's wrapper (the file's end)
	else
gfx_decode:
	endc
	movem.l	GFX_REGS,-(sp)
	lea	MAP_STORE_DIR,a2
	cmp.l	#SD_MAGIC_V,(a2)	; SD_MAGIC = 0
	bne.s	gfx_miss
	cmp.w	#SD_VERSION_V,SD_VERSION(a2)
	bne.s	gfx_miss
	move.w	d1,d7			; d7 = flags (the unpack leaves d5 and d7 alone)
	moveq	#GFX_SET_MASK,d2
	and.w	d1,d2
	beq.s	.spr
	cmp.w	#GFX_SET_TILE,d2
	bne.s	gfx_miss
	move.l	SD_TILE_PAGES(a2),a0
	move.l	SD_TILE_BLOCKS(a2),a1
	move.w	SD_TILE_NPAGES(a2),d1
	bra.s	.look
.spr:	move.l	SD_SPR_PAGES(a2),a0
	move.l	SD_SPR_BLOCKS(a2),a1
	move.w	SD_SPR_NPAGES(a2),d1
.look:	moveq	#0,d2
	move.w	d0,d2
	lsr.w	#6,d2			; page number
	cmp.w	d1,d2
	bhs.s	gfx_miss
	move.l	(a0,d2.w*4),d1		; page address
	beq.s	gfx_miss
	move.l	d1,a0
	moveq	#63,d2
	and.w	d0,d2
	move.w	(a0,d2.w*2),d2		; block index (the high word of d2 stays 0)
	cmp.w	#$ffff,d2
	beq.s	gfx_miss
	move.l	(a1,d2.l*4),d1		; block address
	beq.w	gfx_miss
	move.l	d1,a0
	ifd	GFX_OVRLOG
	move.l	GFX_F_DST+4*3(sp),d3	; fx1 (measuring): the caller's return address, site 1
	moveq	#1,d4
	bsr	gfx_ovpre
	endc
	lea	gfx_tbuf(pc),a1
	bsr.w	gfx_unzx0
	ifd	GFX_OVRLOG
	bsr	gfx_ovchk
	endc
	; falls into gfx_pass

; ---------------------------------------------------------------- gfx_pass
; The block in gfx_tbuf -> the tile entry. In: d7.w = GFX_FLIPX | GFX_FLIPY (other bits
; ignored), the frame of GFX_REGS on the stack with the destination as its saved a0. Leaves
; like gfx_decode: d0 = 0, the frame popped. (An entry of its own for the benchmark.)
gfx_pass:
	move.l	GFX_F_DST(sp),a1
	lea	gfx_tbuf(pc),a0
	sub.l	a2,a2			; added to the destination after each line
	ror.w	#2,d7			; C = GFX_FLIPY (bit 1); GFX_FLIPX (bit 0) is now bit 14
	bcc.s	.ny
	lea	15*TE_LINE(a1),a1
	move.w	#-2*TE_LINE,a2		; bottom-up
.ny:	movem.l	gfx_masks(pc),d3-d6	; 12 and the three masks
	lsl.w	#2,d7			; C = GFX_FLIPX
	bcs.w	gfx_flipx
	moveq	#16-1,d7
.ln:	move.l	(a0)+,d1		; pixels 0-7
	move.l	(a0)+,d0		; pixels 8-15
	bne.s	.cv
	tst.l	d1
	beq.s	.zr			; a blank row
.cv:	GFX_LINE
	dbf	d7,.ln
.end:	moveq	#0,d0
	movem.l	(sp)+,GFX_REGS
	rts
.zr:	clr.l	(a1)+
	clr.l	(a1)+
	clr.w	(a1)+
	add.l	a2,a1
	dbf	d7,.ln
	bra.s	.end

; ---------------------------------------------------------------- gfx_unzx0
; ZX0 (v2) unpack of a block of at most 128 bytes: a0 = packed block, a1 = output. Trashes
; d0-d4, d6, a0-a2. May write up to 3 bytes past the output's end (gfx_tbuf has 4 spare bytes).
; Derived from tools/src-ext/unzx0_68000/unzx0_68000.S (Emmanuel Marty, zlib licence; the
; unmodified file stays there): the same bit queue in d1, the same stream. Altered:
;  - the Elias reader is written out at its call sites instead of being called (no stack
;    traffic in the loop), with a short path for the value 1 (one literal, a one-byte match);
;  - a match of 4 bytes or more from at least 4 bytes back is copied long by long, rounded up
;    to whole longs (what that writes past the match's end, the following data overwrites);
;  - an offset's Elias high part is 1 for every offset up to 128, so in a block of 128 bytes
;    anything else is the end marker: the first control bit decides, the rest is not read;
;  - d2 / a2 are not preserved.
; tools/build/stores.py models the routine (unzx0_68k) and checks every block of a store
; through it; a block it could not read (an offset above 128) fails the store's check.
;
; This routine is an altered version of that file. The original's notice:
;
;  unzx0_68000.s - ZX0 decompressor for 68000 - 88 bytes
;
;  Copyright (C) 2021 Emmanuel Marty
;  ZX0 compression (c) 2021 Einar Saukas, https://github.com/einar-saukas/ZX0
;
;  This software is provided 'as-is', without any express or implied
;  warranty.  In no event will the authors be held liable for any damages
;  arising from the use of this software.
;
;  Permission is granted to anyone to use this software for any purpose,
;  including commercial applications, and to alter it and redistribute it
;  freely, subject to the following restrictions:
;
;  1. The origin of this software must not be misrepresented; you must not
;     claim that you wrote the original software. If you use this software
;     in a product, an acknowledgment in the product documentation would be
;     appreciated but is not required.
;  2. Altered source versions must be plainly marked as such, and must not be
;     misrepresented as being the original software.
;  3. This notice may not be removed or altered from any source distribution.
;
	cnop	0,4
gfx_unzx0:
	moveq	#-128,d1		; empty bit queue
	moveq	#-1,d2			; last offset: 1
	moveq	#-4,d3			; long by long: from at least 4 bytes back,
	moveq	#2,d6			; more than 3 bytes
.lits:	add.b	d1,d1			; ---- literals: Elias count
	bne.s	.l1
	move.b	(a0)+,d1		; 8 new bits
	addx.b	d1,d1
.l1:	bcc.s	.lm
	move.b	(a0)+,(a1)+		; one literal
.lx:	add.b	d1,d1			; 0: match at the last offset, 1: new offset
	bcs.s	.offs
	add.b	d1,d1			; ---- match at the last offset: Elias length
	bne.s	.r1
	move.b	(a0)+,d1
	addx.b	d1,d1
.r1:	bcc.s	.rm
	move.b	(a1,d2.l),(a1)+		; one byte
	add.b	d1,d1			; 0: literals, 1: new offset
	bcc.s	.lits
.offs:	add.b	d1,d1			; ---- new offset: Elias high part: 1, or the end marker
	bne.s	.o1
	move.b	(a0)+,d1
	addx.b	d1,d1
.o1:	bcc.s	.done
	moveq	#-1,d2
	moveq	#1,d0
	move.b	(a0)+,d2		; low 7 bits of the offset and the length's first Elias bit
	asr.l	#1,d2
	bcs.s	.copy			; length 2
.n0:	add.b	d1,d1			; the rest of the Elias length (length - 1): data bit,
	addx.l	d0,d0
	add.b	d1,d1			; control bit
	bne.s	.n1
	move.b	(a0)+,d1
	addx.b	d1,d1
.n1:	bcc.s	.n0
.copy:	lea	(a1,d2.l),a2		; ---- copy d0.w + 1 bytes from the (negative) offset d2
	cmp.w	d6,d0
	bls.s	.mc			; up to 3 bytes
	cmp.l	d3,d2
	bgt.s	.mc			; from 1-3 bytes back (a run)
	moveq	#3,d4			; long by long: (d0 >> 2) + 1 longs, 3 - (d0 & 3) bytes too many
	and.w	d0,d4
	lsr.w	#2,d0
.ml:	move.l	(a2)+,(a1)+
	dbf	d0,.ml
	lea	-3(a1,d4.w),a1		; back to the match's end
	add.b	d1,d1			; 0: literals, 1: new offset
	bcc.s	.lits
	bra.s	.offs
.mc:	move.b	(a2)+,(a1)+
	dbf	d0,.mc
	add.b	d1,d1			; 0: literals, 1: new offset
	bcc.s	.lits
	bra.s	.offs
.lm:	moveq	#1,d0			; several literals: the rest of the Elias count
.l0:	add.b	d1,d1
	addx.l	d0,d0
	add.b	d1,d1
	bne.s	.l3
	move.b	(a0)+,d1
	addx.b	d1,d1
.l3:	bcc.s	.l0
	subq.l	#1,d0
.lc:	move.b	(a0)+,(a1)+
	dbf	d0,.lc
	bra.s	.lx
.rm:	moveq	#1,d0			; a longer match at the last offset: the rest of the length
.r0:	add.b	d1,d1
	addx.l	d0,d0
	add.b	d1,d1
	bne.s	.r3
	move.b	(a0)+,d1
	addx.b	d1,d1
.r3:	bcc.s	.r0
	subq.l	#1,d0
	bra.s	.copy
.done:	rts

	cnop	0,4
; Flip x. All data registers are taken, so the line count sits above the shift count in d3
; (a register shift uses bits 0-5 only): 15 * 64 + 12, minus 64 per line until it borrows.
gfx_flipx:
	move.l	#$55555555,d7
	move.w	#15*64+12,d3
.ln:	move.l	(a0)+,d0		; the halves change places,
	move.l	(a0)+,d1
	bne.s	.cv
	tst.l	d0
	beq.s	.zr			; a blank row
.cv:	rol.w	#8,d0			; so do the four pairs of a half (byte reverse)
	swap	d0
	rol.w	#8,d0
	rol.w	#8,d1
	swap	d1
	rol.w	#8,d1
	move.l	d0,d2			; and the two pixels of a pair (the bits of each bit pair)
	lsr.l	#1,d2
	and.l	d7,d2
	and.l	d7,d0
	add.l	d0,d0
	or.l	d2,d0
	move.l	d1,d2
	lsr.l	#1,d2
	and.l	d7,d2
	and.l	d7,d1
	add.l	d1,d1
	or.l	d2,d1
	GFX_LINE
	sub.w	#64,d3
	bcc.s	.ln
.end:	moveq	#0,d0
	movem.l	(sp)+,GFX_REGS
	rts
.zr:	clr.l	(a1)+
	clr.l	(a1)+
	clr.w	(a1)+
	add.l	a2,a1
	sub.w	#64,d3
	bcc.w	.ln
	bra.s	.end

	ifd	M7O_DECJ
; ---------------------------------------------------------------- gfx_decjobs (M7O_DECJ, C6a)
; A render's sprite tile decode jobs in one call. In: a2 = the jobs (entry.w, key.w: bit 15 =
; flip x, bits 14-0 = the tile; the destination is MAP_TCACHE + MAP_TE_SIZE x entry), d7.w =
; jobs - 1. Out: d0 = 0 (Z) all decoded; d0 = -1 (no store or another format version) nothing
; done, d7 and a2 as they came: the caller then runs its job-by-job loop, which counts the
; misses. Trashes d0, d1, d7, a0-a2 (what spr_decode's loop trashes). What gfx_decode repeats
; for every tile is done once: the register frame, the directory's two checks and its three
; sprite-set fields. An absent tile goes through gfx_decode (counted and cleared as before).
; The two line loops are copies of gfx_pass's and gfx_flipx's without flip y (a sprite key
; has none) that end in the job loop instead of popping a frame.
	cnop	0,4
gfx_decjobs:
	lea	MAP_STORE_DIR,a0
	cmp.l	#SD_MAGIC_V,(a0)
	bne	.no
	cmp.w	#SD_VERSION_V,SD_VERSION(a0)
	bne	.no
	movem.l	d2-d6/a3-a5,-(sp)
	move.l	a2,a3			; a3 = the jobs
	move.l	SD_SPR_PAGES(a0),a4
	move.l	SD_SPR_BLOCKS(a0),a5
	move.w	SD_SPR_NPAGES(a0),-(sp)	; 2(sp) = the set's pages
	move.w	d7,-(sp)		; (sp) = jobs left - 1
.j:	moveq	#0,d5
	move.w	(a3)+,d5		; entry
	ifd	M7O_FLIP
	bmi	.tw			; C5: a flip job
	endc
	lsl.l	#5,d5			; x 160 = x 32 x 5
	move.l	d5,d0
	lsl.l	#2,d5
	add.l	d0,d5
	add.l	#MAP_TCACHE,d5		; d5 = the destination (the unpack leaves d5 and d7 alone)
	move.w	(a3)+,d1		; key
	moveq	#0,d7
	add.w	d1,d1			; X = flip x, d1 = 2 x tile
	addx.w	d7,d7			; d7 = GFX_FLIPX or 0
	move.w	d1,d2
	lsr.w	#7,d2			; page number
	cmp.w	2(sp),d2
	bhs	.miss
	move.l	(a4,d2.w*4),d0		; page address
	beq	.miss
	move.l	d0,a0
	moveq	#126,d2
	and.w	d1,d2
	move.w	(a0,d2.w),d2		; block index (the high word of d2 stays 0)
	cmp.w	#$ffff,d2
	beq	.miss
	move.l	(a5,d2.l*4),d0		; block address
	beq	.miss
	move.l	d0,a0
	ifd	GFX_OVRLOG
	move.l	36(sp),d3		; fx1 (measuring): gfx_decjobs's caller's return address, site 2 (d1 = 2 x tile)
	moveq	#2,d4
	move.w	d1,d0
	bsr	gfx_ovpre
	endc
	lea	gfx_tbuf(pc),a1
	bsr	gfx_unzx0
	ifd	GFX_OVRLOG
	bsr	gfx_ovchk
	endc
	move.l	d5,a1
	lea	gfx_tbuf(pc),a0
	sub.l	a2,a2			; GFX_LINE's step: top-down
	movem.l	gfx_masks(pc),d3-d6
	tst.w	d7
	bne	.fx
	moveq	#16-1,d7
.ln:	move.l	(a0)+,d1		; pixels 0-7
	move.l	(a0)+,d0		; pixels 8-15
	bne.s	.cv
	tst.l	d1
	beq.s	.zr			; a blank row
.cv:	GFX_LINE
	dbf	d7,.ln
.nx:	subq.w	#1,(sp)
	bcc	.j
	addq.l	#4,sp
	movem.l	(sp)+,d2-d6/a3-a5
	moveq	#0,d0
	rts
.zr:	clr.l	(a1)+
	clr.l	(a1)+
	clr.w	(a1)+
	dbf	d7,.ln
	bra.s	.nx
.no:	moveq	#-1,d0
	rts
.miss:	lsr.w	#1,d1			; absent: the one-tile entry counts it and clears the entry
	move.w	d1,d0
	move.w	d7,d1			; GFX_SET_SPR | flip x
	move.l	d5,a0
	bsr	gfx_decode
	bra.s	.nx
.fx:	move.l	#$55555555,d7		; flip x: as gfx_flipx
	move.w	#15*64+12,d3
.fl:	move.l	(a0)+,d0
	move.l	(a0)+,d1
	bne.s	.fc
	tst.l	d0
	beq.s	.fz			; a blank row
.fc:	rol.w	#8,d0
	swap	d0
	rol.w	#8,d0
	rol.w	#8,d1
	swap	d1
	rol.w	#8,d1
	move.l	d0,d2
	lsr.l	#1,d2
	and.l	d7,d2
	and.l	d7,d0
	add.l	d0,d0
	or.l	d2,d0
	move.l	d1,d2
	lsr.l	#1,d2
	and.l	d7,d2
	and.l	d7,d1
	add.l	d1,d1
	or.l	d2,d1
	GFX_LINE
	sub.w	#64,d3
	bcc.s	.fl
	bra	.nx
.fz:	clr.l	(a1)+
	clr.l	(a1)+
	clr.w	(a1)+
	sub.w	#64,d3
	bcc.w	.fl
	bra	.nx
	ifd	M7O_FLIP
.tw:	bclr	#15,d5			; C5, a flip job (entry | $8000, the twin's entry): no unpack
	lsl.l	#5,d5			; x 160, both entries
	move.l	d5,d0
	lsl.l	#2,d5
	add.l	d0,d5
	add.l	#MAP_TCACHE,d5
	move.l	d5,a1			; a1 = the entry to build
	moveq	#0,d0
	move.w	(a3)+,d0
	lsl.l	#5,d0
	move.l	d0,d1
	lsl.l	#2,d0
	add.l	d1,d0
	add.l	#MAP_TCACHE,d0
	move.l	d0,a0			; a0 = the twin's entry
	bsr	gfx_fliprows
	bra	.nx
	endc
	endc

	ifd	M7O_FLIP
; ---------------------------------------------------------------- gfx_fliprows (M7O_FLIP, C5)
; A tile entry from its cached x-flip twin: a0 = the twin's entry, a1 = the entry to build (two
; different entries; 16 rows of planes 0-3 and the mask). Every plane word is bit-reversed (two
; words a long: bits, bit pairs, nibbles, then the bytes of each word), the mask is rebuilt and
; a blank row is cleared: the bytes the flipped decode writes. Trashes d0-d4, d6, d7, a0, a1.
	cnop	0,4
gfx_fliprows:
	move.l	#$55555555,d3
	move.l	#$33333333,d4
	move.l	#$0f0f0f0f,d6
	moveq	#16-1,d7
.r:	move.l	(a0)+,d0		; planes 0, 1
	move.l	(a0)+,d1		; planes 2, 3
	bne.s	.cv
	tst.l	d0
	beq.s	.z			; a blank row
.cv:	addq.l	#2,a0			; (the twin's mask is not read)
	move.l	d0,d2
	lsr.l	#1,d2
	and.l	d3,d2
	and.l	d3,d0
	add.l	d0,d0
	or.l	d2,d0
	move.l	d0,d2
	lsr.l	#2,d2
	and.l	d4,d2
	and.l	d4,d0
	lsl.l	#2,d0
	or.l	d2,d0
	move.l	d0,d2
	lsr.l	#4,d2
	and.l	d6,d2
	and.l	d6,d0
	lsl.l	#4,d0
	or.l	d2,d0
	rol.w	#8,d0
	swap	d0
	rol.w	#8,d0
	swap	d0
	move.l	d1,d2
	lsr.l	#1,d2
	and.l	d3,d2
	and.l	d3,d1
	add.l	d1,d1
	or.l	d2,d1
	move.l	d1,d2
	lsr.l	#2,d2
	and.l	d4,d2
	and.l	d4,d1
	lsl.l	#2,d1
	or.l	d2,d1
	move.l	d1,d2
	lsr.l	#4,d2
	and.l	d6,d2
	and.l	d6,d1
	lsl.l	#4,d1
	or.l	d2,d1
	rol.w	#8,d1
	swap	d1
	rol.w	#8,d1
	swap	d1
	move.l	d0,(a1)+		; planes 0, 1
	move.l	d1,(a1)+		; planes 2, 3
	or.l	d1,d0			; mask = P0 | P1 | P2 | P3
	move.l	d0,d2
	swap	d2
	or.w	d2,d0
	move.w	d0,(a1)+
	dbf	d7,.r
	rts
.z:	addq.l	#2,a0
	clr.l	(a1)+
	clr.l	(a1)+
	clr.w	(a1)+
	dbf	d7,.r
	rts
	endc

	ifd	GFX_OVRLOG
; ---------------------------------------------------------------- the overrun log (m2.py --define GFX_OVRLOG; measuring, fx1)
; fx1 (2026-12-13): every unpack into gfx_tbuf whose output is longer than 128 bytes (an overrun) is logged, without
; stopping (fx2: and every unpack whose ld_unit changed meanwhile), in front of gfx_tbuf: gfx_ovlog = count.w, pad.w, then GFX_OVN records
; of GFX_OVR bytes: +0 the caller's return address, +4 the block address, +8 the block index, +10 the tile (site 1:
; d0; site 2: 2 x tile, gfx_decjobs's d1), +12 the site (1 gfx_decode, 2 gfx_decjobs),
; +14 ld_unit, +16 STATUS's vbl, +20 RV_YIELDS, +24 the block's first long (all at the unpack's start), +28 the
; output's length, +30 ld_unit, +32 vbl, +36 RV_YIELDS, +40 the block's first long (at its end). Bank builds only
; (ld_unit). In: d3 = the caller's return address, d4 = the site, d0 = the tile, d2 = the block index, a0 = the block
; (gfx_ovpre: keeps all but a1); gfx_ovchk: a1 = the output's end; trashes d0-d1, a0-a1 (free after gfx_unzx0).
GFX_OVN		= 2			; fx2: 4 -> 2 (the g set's room: the diagnostic build ended 44 bytes past the HAL region)
GFX_OVR		= 44
gfx_ovpre:
	lea	gfx_ovcur(pc),a1
	move.l	d3,(a1)+
	move.l	a0,(a1)+
	move.w	d2,(a1)+
	move.w	d0,(a1)+
	move.w	d4,(a1)+
	move.w	ld_unit(pc),(a1)+
	move.l	STATUS+8,(a1)+
	move.l	MAP_R_VARS+RV_YIELDS,(a1)+
	move.l	(a0),(a1)
	rts
gfx_ovchk:
	move.l	a1,d0
	lea	gfx_tbuf(pc),a1
	sub.l	a1,d0
	move.w	ld_unit(pc),d1
	cmp.w	gfx_ovcur+14(pc),d1
	bne.s	.lg			; fx2: an unpack across a unit change, whatever its length
	cmp.l	#128,d0
	bls.s	.x
.lg:	lea	gfx_ovlog(pc),a1
	move.w	(a1),d1
	addq.w	#1,(a1)
	cmp.w	#GFX_OVN,d1
	bhs.s	.x
	mulu	#GFX_OVR,d1
	lea	4(a1,d1.l),a1
	lea	gfx_ovcur(pc),a0
	moveq	#28/4-1,d1
.c:	move.l	(a0)+,(a1)+
	dbf	d1,.c
	move.w	d0,(a1)+
	move.w	ld_unit(pc),(a1)+
	move.l	STATUS+8,(a1)+
	move.l	MAP_R_VARS+RV_YIELDS,(a1)+
	move.l	gfx_ovcur+4(pc),a0
	move.l	(a0),(a1)
.x:	rts
	cnop	0,4
gfx_ovcur:	ds.b	28		; the unpack under way
gfx_ovlog:	dc.w	0,0
	ds.b	GFX_OVN*GFX_OVR
	endc

	cnop	0,4
gfx_masks:	dc.l	12,$00ff00ff,$33333333,$0000f0f0	; d3-d6 of GFX_LINE
gfx_tbuf:	ds.b	128+4		; the unpacked block, and room for a long-by-long match's overshoot

	ifd	GFX_MISSLOG
; ---------------------------------------------------------------- the miss log (m2.py --define GFX_MISSLOG; measuring)
; M6-5 part 4 (deferred 243): every miss's tile number (d0), flags (d1) and STATUS's VBL low word, the first GFX_MLN
; of them (gfx_mlog: the entries logged; the 6-byte entries at GFX_MLE, their address in gfx_mle). The harness reads it in the fast block.
	ifd	GFX_OVRLOG
GFX_MLN		= 40			; fx2 (measuring): the overrun log's room (harness: LP_MLN=40)
	else
GFX_MLN		= 60			; session 30: 340 -> 240 (the loader fix), 240 -> 140 (the lift mode), 140 -> 100 (the lift skip, deferred 255): the HAL region 100 -> 60 (lift6, the larger TE cache)
	endc
; Session 47 (deferred 262): the entries live in the game work RAM's tail after blit.s's bq_queue ($1C8000 +
; BQ_QBYTES), not in the resident part (360 bytes of the g set's room); bq_queue's comment says why the tail is
; free. Inside m1_lockstep.py's BQ_WINDOW; the WRAM class relocates it in the fast profile.
GFX_MLE		= MAP_WRAM+$9C00
	ifnd	BQ_INRES
	ifgt	BQ_QBYTES-$1C00
	fail	"gfx.s: the miss log's entries overlap blit.s's bq_queue"
	endc
	endc
	ifgt	GFX_MLN*6-$400
	fail	"gfx.s: the miss log's entries past m1_lockstep.py's BQ_WINDOW"
	endc
gfx_decode:
	move.l	a0,-(sp)
	lea	gfx_mk(pc),a0
	move.w	d0,(a0)+
	move.w	d1,(a0)
	move.l	(sp)+,a0
	bra	gfx_decode_r
gfx_mlg:				; d0, a0 free (gfx_miss's start: both set after it)
	addq.l	#1,MAP_R_STATS+RT_DECMISS
	lea	gfx_mlog(pc),a0
	move.w	(a0),d0
	cmp.w	#GFX_MLN,d0
	bhs.s	.x
	addq.w	#1,(a0)
	mulu	#6,d0
	lea	GFX_MLE,a0
	adda.l	d0,a0
	move.l	gfx_mk(pc),(a0)+
	move.w	STATUS+$A,(a0)
.x:	rts
	cnop	0,4
gfx_mlog:
	dc.w	0,0			; entries logged, a pad
gfx_mk:
	dc.w	0,0			; the last call's d0, d1
gfx_mle:
	dc.l	GFX_MLE			; the entries' address (harness: build/m7/opt/m49/lead/lp9.py)
	endc
