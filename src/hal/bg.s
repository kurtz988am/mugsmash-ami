; Mug Smashers Amiga - BG (layer 1) renderer for the A1200, milestone 1.
; Included by the HAL (and by src/test/bgtest.s) with vasm `include`; 68020 code.
; Design and measurements: docs/bg-renderer.md.
;
; API
;   bg_init   once, after unpacking, before the game starts, interrupts off. Draws the current
;             layer-1 VRAM into both display buffers, builds the first copper list, starts the
;             display (sets DMAEN|BPLEN|COPEN|BLTEN, touches no other DMA channel).
;   bg_frame  once per VERTB from the level-3 handler, after the game's vblank body. Commits
;             the state scheduled by the previous call (it is on screen in this frame), brings
;             the back buffer up to date with $082000 (stops drawing once BG_BUDGET colour
;             clocks have passed since its entry), and schedules the next frame (copper list
;             via COP1LC). A finished back buffer is shown from the next frame on.
;   Both preserve all registers and use the blitter (they wait for it as needed).
; Exports (absolute addresses in the renderer's display region):
;   bg_shadow  4096 bytes: layer-1 VRAM as shown since the latest commit ("current")
;   bg_scroll  export block: +0 w sx, +2 w sy (current), +4 l tag (bg_frame call count of the
;              commit), +8 w sx, +10 w sy, +12 l tag of the previous shown state, +16 l address
;              of its 4096-byte shadow (bg_shadow_prev). A chip-RAM dump can be taken before or
;              after the commit of its frame, so a checker tries both states.
;   bg_stats   cost counters (layout below)
;
; Display: PAL lores, 4 bitplanes, 320x240 window at lines $34-$123 (DIW $3481-$24C1),
; fetch from $30 (21 words) with BPLCON1 fine scroll; grey palette colour k = $kkk.
; Bitmap (x2, double buffered): interleaved, 53 words (848 px) x 4 planes x 512 lines.
; Bitmap word w shows tilemap column (w - 1) & 31, i.e. bitmap x = tilemap x + 16, with
; columns 0-19 also at words 33-52, so any 336-px fetch window is contiguous. Word 0 is only
; fetched (sx = 0) and hidden by the fine-scroll delay, never displayed, so it is not drawn. Tilemap row y = bitmap line y; vertical wrap = copper reload of the bitplane
; pointers at the display line that shows tilemap row 0.
; Tile store (tools/build/bgtiles.py): T at $083100 (16384 words), records at $08B100,
; 128-byte interleaved images; image address = $080000 + code * 16.

	ifnd	BG_BUDGET
BG_BUDGET	= 20000			; colour clocks per bg_frame after which drawing stops
	endc
; BG_NASTY (define to use): set BLTPRI while bg_update draws (measured option, off by default)

BG_VRAM		= $082000		; arcade layer-1 VRAM (32x32 cells, attr word + tile word)
BG_REG2		= $0C0004		; arcade scroll registers 2 and 3
BG_REG3		= $0C0006
BG_T		= $083100		; tile-number -> image code table
BG_R		= $08B100		; flip records (4 codes each)

BG_BPR		= 106			; bytes per plane row (53 words)
BG_LINE		= 4*BG_BPR		; interleaved line (4 planes)
BG_ROWB		= 16*BG_LINE		; one tile row
BG_SIZE		= 512*BG_LINE		; 217,088 bytes
BG_MOD		= BG_LINE-42		; fetch 21 words
BG_BLTSIZE	= (64<<6)|1		; 16 rows x 4 planes, 1 word
BG_DIWV		= $34			; first display line
BG_FRAMECC	= 313*227		; colour clocks per PAL frame

BG_BUF0		= $140008
BG_COP0		= BG_BUF0+BG_SIZE	; $175008, 256 bytes
BG_SHAD0	= BG_COP0+256		; $175108, 4096 bytes
bg_shadow	= BG_SHAD0+4096		; $176108
bg_shadow_prev	= bg_shadow+4096	; $177108
bg_scroll	= bg_shadow_prev+4096	; $178108, export block (BGX_SIZE)
BG_VARS		= bg_scroll+32		; $178128
bg_stats	= BG_VARS+64		; $178168
BG_DFLAG	= bg_stats+$98		; $178200, 1024 bytes: cell is in BG_DLIST
BG_DLIST	= BG_DFLAG+1024		; $178600, 1024 words: cells where the buffers may differ
BG_PLIST	= BG_DLIST+2048		; $178E00, 1024 words: cells where bg_shadow_prev is stale
BG_BUF1		= $180008
BG_COP1		= BG_BUF1+BG_SIZE	; $1B5008
BG_SHAD1	= BG_COP1+256		; $1B5108

; bg_scroll export block
BGX_SX		= 0			; w current sx (BGX_SY must follow)
BGX_SY		= 2
BGX_TAG		= 4			; l bg_frame call count of the current state's commit
BGX_PSX		= 8			; w previous sx, sy
BGX_PSY		= 10
BGX_PTAG	= 12			; l tag of the previous state
BGX_PSHAD	= 16			; l address of bg_shadow_prev
BGX_SIZE	= 20
; BG_VARS fields
BGV_DISP	= 0			; w buffer on screen now
BGV_DIRTY	= 2			; w[2] buffer holds content not yet shown
BGV_SVALID	= 6			; w a schedule is pending (shown from the next frame)
BGV_SBUF	= 8			; w scheduled buffer
BGV_SSWAP	= 10			; w scheduled buffer differs from the shown one
BGV_SSX		= 12			; w scheduled sx (BGV_SSY must follow)
BGV_SSY		= 14			; w scheduled sy
BGV_COPIDX	= 16			; w copper list to build next
BGV_T0		= 20			; l beam time at bg_frame entry
BGV_DCNT	= 24			; w entries in BG_DLIST
BGV_PCNT	= 26			; w entries in BG_PLIST
BGV_ODELTA	= 28			; l other buffer's shadow - this buffer's shadow (bg_update)
; bg_stats fields (colour clocks: 227 per line, 71,051 per frame)
BGS_CALLS	= 0			; l bg_frame calls
BGS_CELLS	= 4			; w cells drawn by the last call
BGS_BLITS	= 6			; w blits started by the last call
BGS_CPU		= 8			; l last call, entry -> return (CPU time incl. blitter waits)
BGS_CPUMAX	= 12			; l maximum of BGS_CPU
BGS_DRAIN	= 16			; l last call, entry -> blitter idle after its last blit
BGS_DRAINMAX	= 20			; l maximum of BGS_DRAIN
BGS_TCELLS	= 24			; l total cells drawn
BGS_SWAPS	= 28			; l buffer swaps shown
BGS_PARTIAL	= 32			; l calls that ran out of budget with cells left
BGS_CPUMAXC	= 36			; w cells of the call that set BGS_CPUMAX
BGS_SIZE	= 40

BG_WAITBLT	macro
	tst.b	$02(a6)			; DMACONR dummy read (early BBUSY)
.wb\@:	btst	#6,$02(a6)
	bne.s	.wb\@
	endm

; ------------------------------------------------------------------ bg_init
bg_init:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	$dff000,a6
	lea	BG_VARS,a5
	moveq	#(32+64+BGS_SIZE)/2-1,d0
	lea	bg_scroll,a0
.clr:	clr.w	(a0)+
	dbf	d0,.clr
	move.l	#bg_shadow_prev,bg_scroll+BGX_PSHAD
	move.w	#$8240,$96(a6)		; SET DMAEN|BLTEN
	; shadows := NOT VRAM, so every cell is drawn into both buffers
	lea	BG_VRAM,a0
	lea	BG_SHAD0,a1
	lea	BG_SHAD1,a2
	move.w	#1023,d0
.inv:	move.l	(a0)+,d1
	not.l	d1
	move.l	d1,(a1)+
	move.l	d1,(a2)+
	dbf	d0,.inv
	moveq	#0,d0
	move.l	#$7fffffff,d5		; no budget
	bsr	bg_update
	moveq	#1,d0
	move.l	#$7fffffff,d5
	bsr	bg_update
	lea	BG_SHAD0,a0
	lea	bg_shadow,a1
	bsr	bg_copyshadow
	lea	BG_SHAD0,a0
	lea	bg_shadow_prev,a1
	bsr	bg_copyshadow
	lea	BG_DFLAG,a0		; both buffers are equal now
	move.w	#1024/4-1,d0
.cf:	clr.l	(a0)+
	dbf	d0,.cf
	clr.w	BGV_DCNT(a5)
	clr.w	BGV_PCNT(a5)
	bsr	bg_getscroll
	move.l	BGV_SSX(a5),bg_scroll+BGX_SX
	move.l	BGV_SSX(a5),bg_scroll+BGX_PSX
	lea	BG_COP0,a0
	moveq	#0,d1
	bsr	bg_buildcop
	move.l	#BG_COP0,$80(a6)	; COP1LC
	move.w	#1,BGV_COPIDX(a5)
	BG_WAITBLT
	move.w	d0,$88(a6)		; COPJMP1
	move.w	#$8380,$96(a6)		; SET DMAEN|BPLEN|COPEN
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ------------------------------------------------------------------ bg_frame
bg_frame:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	$dff000,a6
	lea	BG_VARS,a5
	bsr	bg_beam
	move.l	d0,BGV_T0(a5)
	lea	bg_stats,a0
	addq.l	#1,BGS_CALLS(a0)
	; 1. The schedule of the previous call is on screen now: export it. bg_shadow_prev is
	;    made equal to bg_shadow before bg_shadow changes, so a dump taken at any moment
	;    holds the state shown in the frame before it, complete, in one of the two slots.
	tst.w	BGV_SVALID(a5)
	beq	.nocommit
	clr.w	BGV_SVALID(a5)
	lea	bg_shadow,a0
	lea	bg_shadow_prev,a1
	lea	BG_PLIST,a3
	move.w	BGV_PCNT(a5),d1		; prev := cur on the cells changed by the last swap
	bra.s	.p1
.p0:	move.w	(a3)+,d0
	move.l	(a0,d0.w*4),(a1,d0.w*4)
.p1:	dbf	d1,.p0
	clr.w	BGV_PCNT(a5)
	lea	bg_scroll,a2
	move.l	BGX_SX(a2),BGX_PSX(a2)
	move.l	BGX_TAG(a2),BGX_PTAG(a2)
	tst.w	BGV_SSWAP(a5)
	beq	.cdone
	; swap: cur := new buffer's shadow, on the cells where the buffers may differ
	move.w	BGV_SBUF(a5),d0
	move.w	d0,BGV_DISP(a5)
	clr.w	BGV_DIRTY(a5,d0.w*2)
	lea	bg_shadtab(pc),a2
	move.l	(a2,d0.w*4),a2		; new shown buffer's shadow
	lea	BG_DLIST,a3
	move.l	a3,a4			; kept entries
	lea	BG_PLIST,a1
	lea	BG_DFLAG,a6
	moveq	#0,d3			; PCNT
	move.w	BGV_DCNT(a5),d1
	bra.s	.s1
.s0:	move.w	(a3)+,d0
	move.l	(a2,d0.w*4),d2
	cmp.l	(a0,d0.w*4),d2
	beq.s	.seq
	move.l	d2,(a0,d0.w*4)		; buffers differ here: update cur, keep listed
	move.w	d0,(a1)+
	addq.w	#1,d3
	move.w	d0,(a4)+
	bra.s	.s1
.seq:	sf	(a6,d0.w)		; buffers equal: unlist
.s1:	dbf	d1,.s0
	move.l	a4,d0
	sub.l	#BG_DLIST,d0
	lsr.l	#1,d0
	move.w	d0,BGV_DCNT(a5)
	move.w	d3,BGV_PCNT(a5)
	lea	$dff000,a6
	addq.l	#1,bg_stats+BGS_SWAPS
.cdone:	lea	bg_scroll,a2
	move.l	BGV_SSX(a5),BGX_SX(a2)
	move.l	bg_stats+BGS_CALLS,BGX_TAG(a2)
.nocommit:
	; 2. effective scroll, 3. update the back buffer
	bsr	bg_getscroll
	moveq	#1,d0
	sub.w	BGV_DISP(a5),d0		; back buffer
	move.l	#BG_BUDGET,d5
	bsr	bg_update		; -> d0 = 1 if complete, d6 = cells, d4 = blits
	moveq	#1,d2
	sub.w	BGV_DISP(a5),d2		; back
	tst.w	d6
	beq.s	.nodirty
	move.w	#1,BGV_DIRTY(a5,d2.w*2)
.nodirty:
	lea	bg_stats,a0
	move.w	d6,BGS_CELLS(a0)
	move.w	d4,BGS_BLITS(a0)
	ext.l	d6
	add.l	d6,BGS_TCELLS(a0)
	; 4. schedule: show the back buffer once it is complete and holds something new
	move.w	BGV_DISP(a5),d1
	moveq	#0,d3
	tst.w	d0
	bne.s	.complete
	addq.l	#1,BGS_PARTIAL(a0)
	bra.s	.sched
.complete:
	tst.w	BGV_DIRTY(a5,d2.w*2)
	beq.s	.sched
	move.w	d2,d1
	moveq	#1,d3
.sched:	move.w	d1,BGV_SBUF(a5)
	move.w	d3,BGV_SSWAP(a5)
	; 5. copper list for the next frame
	move.w	BGV_COPIDX(a5),d0
	lea	bg_coptab(pc),a0
	move.l	(a0,d0.w*4),a0
	bsr	bg_buildcop
	move.l	a0,$80(a6)		; COP1LC, taken at the next vertical blank
	eor.w	#1,BGV_COPIDX(a5)
	move.w	#1,BGV_SVALID(a5)
	; costs
	lea	bg_stats,a0
	bsr	bg_beam
	sub.l	BGV_T0(a5),d0
	bpl.s	.c1
	add.l	#BG_FRAMECC,d0
.c1:	move.l	d0,BGS_CPU(a0)
	cmp.l	BGS_CPUMAX(a0),d0
	bls.s	.c2
	move.l	d0,BGS_CPUMAX(a0)
	move.w	BGS_CELLS(a0),BGS_CPUMAXC(a0)
.c2:	BG_WAITBLT
	bsr	bg_beam
	sub.l	BGV_T0(a5),d0
	bpl.s	.c3
	add.l	#BG_FRAMECC,d0
.c3:	move.l	d0,BGS_DRAIN(a0)
	cmp.l	BGS_DRAINMAX(a0),d0
	bls.s	.c4
	move.l	d0,BGS_DRAINMAX(a0)
.c4:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; d0.l = beam position in colour clocks since line 0 (line * 227 + h). Uses d1.
; The long read is two word reads, so V8 (VPOSR) and V7-V0 (VHPOSR) can come from different
; lines at the 255->256 and 312->0 changes (an error of 256 lines). Read until two reads agree
; on the line.
bg_beam:
.rd:	move.l	$dff004,d0		; VPOSR:VHPOSR
	move.l	$dff004,d1
	eor.l	d0,d1
	and.l	#$1ff00,d1		; V8-V0
	bne.s	.rd
	moveq	#0,d1
	move.b	d0,d1			; H8-H1
	lsr.l	#8,d0
	and.l	#$1ff,d0		; V8-V0
	mulu.w	#227,d0
	add.l	d1,d0
	rts

; Effective layer-1 scroll as MAME latches it: the vblank writes reg2, reg3, then reg0,
; reg1; writing reg0 sets scrollx = reg2 + 7 and writing reg1 sets scrolly = reg3 + 4.
; -> BGV_SSX/BGV_SSY. Uses d0.
bg_getscroll:
	move.w	BG_REG2,d0
	addq.w	#7,d0
	and.w	#511,d0
	move.w	d0,BGV_SSX(a5)
	move.w	BG_REG3,d0
	addq.w	#4,d0
	and.w	#511,d0
	move.w	d0,BGV_SSY(a5)
	rts

; a0 -> a1, 4096 bytes. Uses d0.
bg_copyshadow:
	move.w	#4096/16-1,d0
.cp:	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	dbf	d0,.cp
	rts

; Bring buffer d0 (0/1) up to date with BG_VRAM: diff against its shadow and draw changed
; cells until d5.l colour clocks have passed since BGV_T0. Out: d0 = 1 if no difference is
; left (0 if the budget ran out first), d6.w = cells drawn, d4.w = blits started.
; Uses d0-d7/a0-a4; a5 preserved.
bg_update:
	move.l	a5,-(sp)
	lea	bg_shadtab(pc),a0
	move.l	(a0,d0.w*4),a1
	lea	bg_buftab(pc),a0
	move.l	(a0,d0.w*4),a2
	move.l	#BG_SHAD1-BG_SHAD0,d1
	tst.w	d0
	beq.s	.od
	neg.l	d1
.od:	move.l	d1,BG_VARS+BGV_ODELTA
	lea	BG_VRAM,a0
	lea	BG_T,a3
	lea	BG_R,a4
	moveq	#0,d4
	moveq	#0,d6
	BG_WAITBLT
	move.l	#$09f00000,$40(a6)	; BLTCON0 A->D copy, BLTCON1 0
	move.l	#-1,$44(a6)		; AFWM, ALWM
	move.w	#0,$64(a6)		; BLTAMOD
	move.w	#BG_BPR-2,$66(a6)	; BLTDMOD
	ifd	BG_NASTY
	move.w	#$8400,$96(a6)		; SET BLTPRI
	endc
	move.w	#1023,d7
.scan:	cmpm.l	(a0)+,(a1)+
	dbne	d7,.scan
	beq	.done			; no difference left
	move.l	-4(a0),d0
	move.l	d0,-4(a1)
	addq.w	#1,d6
	; list the cell if the other buffer now holds a different value
	move.l	a1,d1
	add.l	BG_VARS+BGV_ODELTA,d1
	move.l	d1,a5
	cmp.l	-4(a5),d0
	beq.s	.nodiff
	move.w	#1023,d1
	sub.w	d7,d1
	lea	BG_DFLAG,a5
	tst.b	(a5,d1.w)
	bne.s	.nodiff
	st	(a5,d1.w)
	move.w	BG_VARS+BGV_DCNT,d2
	lea	BG_DLIST,a5
	move.w	d1,(a5,d2.w*2)
	addq.w	#1,BG_VARS+BGV_DCNT
.nodiff:
	; image address
	move.w	d0,d2
	and.w	#$3fff,d2
	move.w	(a3,d2.w*2),d2
	bpl.s	.plain
	and.l	#$7fff,d2
	lsl.l	#3,d2
	swap	d0
	lsr.w	#5,d0
	and.l	#6,d0			; flip * 2 (attr bit 6 = X, bit 7 = Y)
	add.l	d0,d2
	move.w	(a4,d2.l),d2
.plain:	moveq	#0,d3
	move.w	d2,d3
	lsl.l	#4,d3
	bset	#19,d3			; + $080000
	; destination: row (i >> 5), word (i & 31) + 1
	move.w	#1023,d1
	sub.w	d7,d1
	move.w	d1,d2
	lsr.w	#5,d2
	mulu.w	#BG_ROWB,d2
	and.w	#31,d1
	add.w	d1,d1
	lea	2(a2,d2.l),a5
	adda.w	d1,a5
	BG_WAITBLT
	move.l	d3,$50(a6)		; BLTAPT
	move.l	a5,$54(a6)		; BLTDPT
	move.w	#BG_BLTSIZE,$58(a6)
	addq.w	#1,d4
	cmp.w	#20*2,d1
	bcc.s	.next			; columns 0-19: copy at words 33-52
	lea	64(a5),a5
	BG_WAITBLT
	move.l	d3,$50(a6)
	move.l	a5,$54(a6)
	move.w	#BG_BLTSIZE,$58(a6)
	addq.w	#1,d4
.next:	bsr	bg_beam
	sub.l	BG_VARS+BGV_T0,d0
	bpl.s	.t1
	add.l	#BG_FRAMECC,d0
.t1:	cmp.l	d5,d0
	bcc.s	.budget
	dbf	d7,.scan
.done:	moveq	#1,d0
	bra.s	.out
.budget:
	moveq	#1,d0
	tst.w	d7
	beq.s	.out			; that was the last cell
	moveq	#0,d0
.out:
	ifd	BG_NASTY
	move.w	#$0400,$96(a6)		; CLR BLTPRI
	endc
	move.l	(sp)+,a5
	rts

; Build the copper list at a0 showing buffer d1.w at scroll BGV_SSX/BGV_SSY.
; Uses d0-d4/a1-a2; a0 preserved.
bg_buildcop:
	move.l	a0,a1
	lea	bg_cophdr(pc),a2
	moveq	#BG_COPHDR_N-1,d0
.hdr:	move.l	(a2)+,(a1)+
	dbf	d0,.hdr
	move.w	BGV_SSX(a5),d0
	neg.w	d0
	and.w	#15,d0			; delay = (16 - (sx & 15)) & 15
	move.w	d0,d2
	lsl.w	#4,d2
	or.w	d2,d0
	move.w	#$0102,(a1)+		; BPLCON1
	move.w	d0,(a1)+
	moveq	#0,d3
	move.w	BGV_SSX(a5),d3
	add.w	#15,d3
	lsr.w	#4,d3
	add.w	d3,d3			; fetch start (bytes) = 2 * ((sx + 15) >> 4)
	lea	bg_buftab(pc),a2
	add.l	(a2,d1.w*4),d3		; buffer + fetch start
	move.w	BGV_SSY(a5),d4
	addq.w	#8,d4
	and.w	#511,d4			; tilemap row on the first display line
	move.w	d4,d0
	mulu.w	#BG_LINE,d0
	add.l	d3,d0
	bsr.s	.ptrs
	move.w	#512,d0
	sub.w	d4,d0			; display line index that shows row 0
	cmp.w	#240,d0
	bcc.s	.end
	add.w	#BG_DIWV-1,d0		; wait at the end of the line before it
	cmp.w	#256,d0
	bcs.s	.w8
	move.l	#$ffdffffe,(a1)+
.w8:	and.w	#$ff,d0
	lsl.w	#8,d0
	or.w	#$e1,d0
	move.w	d0,(a1)+
	move.w	#$fffe,(a1)+
	move.l	d3,d0
	bsr.s	.ptrs
.end:	move.l	#$fffffffe,(a1)+
	rts
.ptrs:	move.w	#$00e0,d2		; BPL1PTH..BPL4PTL, plane p at d0 + p * BG_BPR
	moveq	#3,d1
.pl:	move.w	d2,(a1)+
	swap	d0
	move.w	d0,(a1)+
	swap	d0
	addq.w	#2,d2
	move.w	d2,(a1)+
	move.w	d0,(a1)+
	addq.w	#2,d2
	add.l	#BG_BPR,d0
	dbf	d1,.pl
	rts

	cnop	0,4
bg_buftab:	dc.l	BG_BUF0,BG_BUF1
bg_shadtab:	dc.l	BG_SHAD0,BG_SHAD1
bg_coptab:	dc.l	BG_COP0,BG_COP1
bg_cophdr:
	dc.w	$0100,$4200		; BPLCON0: 4 planes, colour
	dc.w	$0104,$0000		; BPLCON2
	dc.w	$0106,$0c00		; BPLCON3 (AGA defaults)
	dc.w	$010c,$0011		; BPLCON4
	dc.w	$01fc,$0000		; FMODE 0
	dc.w	$008e,(BG_DIWV<<8)|$81	; DIWSTRT
	dc.w	$0090,((BG_DIWV+240)&$ff)<<8|$c1	; DIWSTOP
	dc.w	$0092,$0030		; DDFSTRT (one word early, for fine scroll)
	dc.w	$0094,$00d0		; DDFSTOP
	dc.w	$0108,BG_MOD		; BPL1MOD
	dc.w	$010a,BG_MOD		; BPL2MOD
	dc.w	$0180,$0000,$0182,$0111,$0184,$0222,$0186,$0333	; M1 palette: pen k = grey $kkk
	dc.w	$0188,$0444,$018a,$0555,$018c,$0666,$018e,$0777
	dc.w	$0190,$0888,$0192,$0999,$0194,$0aaa,$0196,$0bbb
	dc.w	$0198,$0ccc,$019a,$0ddd,$019c,$0eee,$019e,$0fff
BG_COPHDR_N	= (*-bg_cophdr)/4
