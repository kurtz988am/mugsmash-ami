; Mug Smashers Amiga - the bank fill (M6-5 part 2; decisions 71, 73; docs/m6-design.md 1.19, 1.20). Its spec and
; host model: tools/build/bankfill.py, whose CRC form the 68k proof reports (build/m7/opt/m28/bkt.s, bkt.py).
; A unit's bank from the product disk set (tools/build/diskset.py, layout gm8): its directory U_<u>.DIR, then per
; file in the directory's order: tl_file into the packed buffer, ShrinklerDecompress into the raw buffer, A8's
; packer (zq_pack) over each tile the unit takes (a bitmap file: the marked ones), each block at an even address (an
; odd one gets a 0 pad byte) at the cursor: the segments in address order (S4, S1 past the store directory's
; header, S2, S3, the fast bank), next fit (a block that does not fit a segment's tail opens the next one). Then
; each set's page table and pages from the directory's bitmaps and word deltas, and the store directory's header
; (MST1 v2: gfx.s unchanged; one block table serves both sets). Keep (decision 73): the files both units hold whole
; (no bitmap in either, the same tile count) keep their blocks: in their old address order each kept block moves
; down to the next fit (a forward copy: never upward), before the new files are read.
; The includer includes tl.s, shr.s and zq.s, and gives the control block (BK_*, long aligned) in a5 with its
; inputs set (the segments, the buffers, BK_NBMAX, BK_DRIVE; BK_NB = 0 and BK_CUR = 0 before the first fill).
;
; bk_fill  a5 = the control block, d0.l = the unit directory's file id, d1.w = 1: keep (the bank's unit's shared
;          files stay), 0: a fresh fill. The disk with the unit's files is mounted in drive BK_DRIVE. Out: d0 = 0,
;          or a TE_* / BKE_* code with BK_EFID = the file (then BK_NB = 0 and the store's magic is 0: the next
;          fill is a fresh one); flags set; d1-d7 / a0-a6 preserved. The store's magic is 0 during the fill. The
;          caller sets SM_ALL and flushes the tile caches after it (the SM_ALL rule, docs/perf2.md 7.4).
; Times (CIA-B TOD: lines of 64 us, interrupts or not): BK_LREAD tl_file, BK_LUNP Shrinkler, BK_LPACK the packer,
; BK_LMOVE keep's moves. 68020 code (bftst; zq_pack's bfffo).

	ifnd	SD_SIZE				; as src/hal/m2api.i
SD_MAGIC	= 0
SD_VERSION	= 4
SD_FLAGS	= 6
SD_SPR_PAGES	= 8
SD_SPR_BLOCKS	= 12
SD_TILE_PAGES	= 16
SD_TILE_BLOCKS	= 20
SD_BLANK	= 24
SD_SPR_NPAGES	= 28
SD_TILE_NPAGES	= 30
SD_SIZE		= 32
SD_MAGIC_V	= 'MST1'
SD_VERSION_V	= 2
	endc

BK_SEGS		= 0			; 5 x (base.l, bytes.l): S4, S1 + 64, S2, S3, the fast bank (address order)
BK_FILL		= 40			; 5 x .l: the bytes each segment holds (out)
BK_TAB		= 60			; .l the block table (BK_NBMAX longs)
BK_LEN		= 64			; .l the length table (BK_NBMAX bytes: a block's even length / 2)
BK_PAGES	= 68			; .l the page tables, then the pages
BK_PGEND	= 72			; .l the page area's end
BK_DIR		= 76			; .l the unit's directory, unpacked
BK_FL		= 80			; .l the two file lists (2 x BK_FLMAX x BKF_SZ)
BK_PK		= 84			; .l the packed buffer (the largest packed file)
BK_RAW		= 88			; .l the raw buffer (the largest raw file; keep's scratch: 5 x BK_NBMAX)
BK_SD		= 92			; .l the store directory's header (MAP_STORE_DIR)
BK_BLANK	= 96			; .l the blank flags (SD_BLANK)
BK_NBMAX	= 100			; .w the tables' blocks
BK_DRIVE	= 102			; .w
BK_NB		= 104			; .w the bank's blocks (0: no unit)
BK_NF		= 106			; .w the bank unit's files
BK_CUR		= 108			; .w the bank unit's file list (0 / 1)
BK_KEPT		= 110			; .w files kept (out)
BK_CSEG		= 112			; .l the cursor's segment (8 x its index)
BK_COFF		= 116			; .l the cursor's offset in it
BK_MOVED	= 120			; .l bytes moved (out)
BK_NEWB		= 124			; .l blocks packed (out)
BK_EFID		= 128			; .l the file being read (the error's)
BK_LREAD	= 132			; .l lines (out)
BK_LUNP		= 136
BK_LPACK	= 140
BK_LMOVE	= 144
BK_SP		= 148			; .w the directory's sprite pages
BK_BP		= 150			; .w its tile pages
BK_DSETS	= 152			; .l the directory's set bitmaps
BK_TMP		= 156			; ZQ_MAXB bytes: a block packed near a segment's end
BK_PK2		= BK_TMP+ZQ_MAXB	; .l (BK_OVERLAP) the second packed buffer
BK_WSTK		= BK_PK2+4		; .l (BK_OVERLAP) the worker's stack top (8 KB: Shrinkler's contexts 3 KB)
BK_OLIST	= BK_PK2+8		; .l the new file list (the worker's)
BK_YNEXT	= BK_PK2+12		; .l Shrinkler's output count at the worker's next yield
BK_WERR		= BK_PK2+16		; .l the worker's error (BKE_FULL)
BK_ONF		= BK_PK2+20		; .w the list's files
BK_BF		= BK_PK2+22		; 2 bytes: each packed buffer read and not yet unpacked
BK_WDONE	= BK_PK2+24		; .w the worker has ended
BK_TOPACK	= BK_PK2+28		; .l blocks to pack (the new files': a progress bar's whole)
BK_SIZE		= BK_PK2+32
BK_YBYTES	= 128			; the worker yields every 128 bytes Shrinkler writes, and after each block
BKF_ID		= 0			; the file list: id.l
BKF_N		= 4			; .w tiles taken
BKF_FL		= 6			; .w flags (bit 0: a bitmap)
BKF_K		= 8			; .w its first block index
BKF_OLD		= 10			; .w kept: its first index in the old bank; $FFFF new; $FFFE kept and moved
BKF_BM		= 12			; .l its bitmap
BKF_SZ		= 16
BK_FLMAX	= 64
BK_NSEG		= 5
UD_VER		= 4			; U_<u>.DIR (diskset.py): 'UDIR', version.w 1, files.w, blocks.w, sprite
UD_NF		= 6			; pages.w, tile pages.w, 0.w; files x (id.l, tiles.w, flags.w); the bitmap
UD_NB		= 8			; files' bitmaps ((tiles + 15) / 16 words each); per set its bitmap (8 bytes
UD_SP		= 10			; a page) and its word deltas (one per number marked)
UD_BP		= 12
UD_SIZE		= 16
BKE_DIR		= 32			; a bad directory (magic, version, counts past the tables)
BKE_FULL	= 33			; the bank passes its last segment
BKE_PAGES	= 34			; the pages pass the page area

; ---------------------------------------------------------------------------------------------- bk_fill
bk_fill:
	movem.l	d1-d7/a0-a6,-(sp)
	move.l	d0,BK_EFID(a5)
	move.w	d1,d6			; d6 = keep
	move.l	BK_SD(a5),a0
	clr.l	SD_MAGIC(a0)		; no store while the bank changes
	lea	BK_KEPT(a5),a0
	clr.w	(a0)
	clr.l	BK_MOVED(a5)
	clr.l	BK_NEWB(a5)
	lea	BK_LREAD(a5),a0
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)
	move.l	d0,d1
	move.l	BK_DIR(a5),a1
	bsr	bk_get			; the directory
	bne	bk_fail
	move.l	BK_DIR(a5),a4		; a4 = the directory
	cmp.l	#'UDIR',(a4)
	bne	bk_bad
	cmp.w	#1,UD_VER(a4)
	bne	bk_bad
	cmp.w	#BK_FLMAX,UD_NF(a4)
	bhi	bk_bad
	move.w	UD_NB(a4),d0
	cmp.w	BK_NBMAX(a5),d0
	bhi	bk_bad
; the new file list (a3)
	move.w	BK_CUR(a5),d0
	eor.w	#1,d0
	mulu.w	#BK_FLMAX*BKF_SZ,d0
	move.l	BK_FL(a5),a3
	add.l	d0,a3
	move.w	UD_NF(a4),d7
	lea	UD_SIZE(a4),a0		; the entries
	move.w	d7,d0
	lsl.w	#3,d0
	lea	(a0,d0.w),a1		; the files' bitmaps
	moveq	#0,d5			; the first block index
	move.l	a3,a2
	bra.s	.le
.l:	move.l	(a0)+,BKF_ID(a2)
	move.w	(a0)+,d2		; tiles
	move.w	(a0)+,d3		; flags
	move.w	d3,BKF_FL(a2)
	move.w	d5,BKF_K(a2)
	move.w	#$ffff,BKF_OLD(a2)
	move.l	a1,BKF_BM(a2)
	move.w	d2,d1			; tiles taken
	btst	#0,d3
	beq.s	.whole
	moveq	#0,d1
	moveq	#0,d0
	bra.s	.pce
.pc:	bftst	(a1){d0:1}
	beq.s	.pz
	addq.w	#1,d1
.pz:	addq.w	#1,d0
.pce:	cmp.w	d2,d0
	blo.s	.pc
	add.w	#15,d2
	lsr.w	#4,d2
	add.w	d2,d2
	add.w	d2,a1
.whole:	move.w	d1,BKF_N(a2)
	add.w	d1,d5
	lea	BKF_SZ(a2),a2
.le:	dbf	d7,.l
	cmp.w	UD_NB(a4),d5
	bne	bk_bad
	move.l	a1,BK_DSETS(a5)
	move.w	UD_SP(a4),BK_SP(a5)
	move.w	UD_BP(a4),BK_BP(a5)
; the cursor at the bank's start
	clr.l	BK_CSEG(a5)
	clr.l	BK_COFF(a5)
	lea	BK_FILL(a5),a0
	moveq	#BK_NSEG-1,d0
.cf:	clr.l	(a0)+
	dbf	d0,.cf
	tst.w	d6
	beq	.new
	tst.w	BK_NB(a5)
	beq	.new
; keep: the files with the same id, no bitmap in either, the same count
	move.w	BK_CUR(a5),d0
	mulu.w	#BK_FLMAX*BKF_SZ,d0
	move.l	BK_FL(a5),a2
	add.l	d0,a2			; the old list
	move.l	a3,a0
	move.w	UD_NF(a4),d7
	bra.s	.ke
.k:	btst	#0,BKF_FL+1(a0)
	bne.s	.kn
	move.l	a2,a1
	move.w	BK_NF(a5),d2
	bra.s	.koe
.ko:	move.l	BKF_ID(a0),d0
	cmp.l	BKF_ID(a1),d0
	bne.s	.kon
	btst	#0,BKF_FL+1(a1)
	bne.s	.kn
	move.w	BKF_N(a0),d0
	cmp.w	BKF_N(a1),d0
	bne.s	.kn
	move.w	BKF_K(a1),BKF_OLD(a0)
	addq.w	#1,BK_KEPT(a5)
	bra.s	.kn
.kon:	lea	BKF_SZ(a1),a1
.koe:	dbf	d2,.ko
.kn:	lea	BKF_SZ(a0),a0
.ke:	dbf	d7,.k
	bsr	bk_tod
	move.l	d0,-(sp)
; the old block and length tables into the scratch (the raw buffer)
	move.l	BK_TAB(a5),a0
	move.l	BK_RAW(a5),a6		; a6 = the old block table
	move.l	a6,a1
	move.w	BK_NB(a5),d0
	bra.s	.c1e
.c1:	move.l	(a0)+,(a1)+
.c1e:	dbf	d0,.c1
	moveq	#0,d1
	move.w	BK_NBMAX(a5),d1
	lea	(a6,d1.l*4),a2		; a2 = the old length table
	move.l	BK_LEN(a5),a0
	move.l	a2,a1
	move.w	BK_NB(a5),d0
	bra.s	.c2e
.c2:	move.b	(a0)+,(a1)+
.c2e:	dbf	d0,.c2
; the moves: the kept file whose first block lies lowest, until none is left
.mv:	move.l	a3,a0
	move.w	UD_NF(a4),d7
	sub.l	a1,a1
	moveq	#-1,d3
	bra.s	.mpe
.mp:	move.w	BKF_OLD(a0),d0
	cmp.w	#$fffe,d0
	bhs.s	.mpn
	move.l	(a6,d0.w*4),d1
	cmp.l	d3,d1
	bhs.s	.mpn
	move.l	d1,d3
	move.l	a0,a1
.mpn:	lea	BKF_SZ(a0),a0
.mpe:	dbf	d7,.mp
	move.l	a1,d0
	beq.s	.mvx
	moveq	#0,d4
	move.w	BKF_OLD(a1),d4		; the old index
	moveq	#0,d5
	move.w	BKF_K(a1),d5		; the new index
	move.w	BKF_N(a1),d7
	move.w	#$fffe,BKF_OLD(a1)
	bra.s	.mbe
.mb:	move.l	(a6,d4.l*4),a0		; the block's old place
	moveq	#0,d0
	move.b	(a2,d4.l),d0
	add.w	d0,d0			; its bytes
	bsr	bk_place
	beq	bk_full0
	move.l	BK_TAB(a5),a1
	move.l	d1,(a1,d5.l*4)
	move.l	BK_LEN(a5),a1
	move.b	(a2,d4.l),(a1,d5.l)
	cmp.l	d1,a0
	beq.s	.mn
	add.l	d0,BK_MOVED(a5)
	move.l	d1,a1
	lsr.w	#1,d0
	subq.w	#1,d0
.cp:	move.w	(a0)+,(a1)+
	dbf	d0,.cp
.mn:	addq.l	#1,d4
	addq.l	#1,d5
.mbe:	dbf	d7,.mb
	bra	.mv
.mvx:	bsr	bk_tod
	sub.l	(sp)+,d0
	and.l	#$ffffff,d0
	move.l	d0,BK_LMOVE(a5)
; the new files, in the directory's order
.new:	moveq	#0,d0			; the blocks to pack
	move.l	a3,a0
	move.w	UD_NF(a4),d1
	bra.s	.tpe
.tp:	cmp.w	#$ffff,BKF_OLD(a0)
	bne.s	.tpn
	add.w	BKF_N(a0),d0
.tpn:	lea	BKF_SZ(a0),a0
.tpe:	dbf	d1,.tp
	move.l	d0,BK_TOPACK(a5)
	ifd	LD_BAR
	bsr	ld_bgs			; bar1: the includer's bar, its split (load.s)
	endc
	ifd	BK_OVERLAP
	bsr	bk_ovl			; the new files read and packed overlapped
	bne	bk_fail
	else				; (bar1: the serial reading assembled only without the overlap)
	move.l	a3,a2			; a2 = the entry
	move.w	UD_NF(a4),d7
	bra	.ne
.nf:	cmp.w	#$ffff,BKF_OLD(a2)
	bne	.nn
	move.l	BKF_ID(a2),d1
	move.l	d1,BK_EFID(a5)
	move.l	BK_RAW(a5),a1
	bsr	bk_get
	bne	bk_fail
	bsr	bk_tiles
	bne	bk_fail
.nn:	lea	BKF_SZ(a2),a2
.ne:	dbf	d7,.nf
	endc
.nfe:	move.l	BK_CSEG(a5),d0		; the last segment's fill
	cmp.w	#BK_NSEG*8,d0
	bhs.s	.pg
	lsr.w	#1,d0
	move.l	BK_COFF(a5),BK_FILL(a5,d0.l)
; the pages
.pg:	move.l	BK_PAGES(a5),a0
	move.w	BK_SP(a5),d0
	add.w	BK_BP(a5),d0
	move.l	a0,a1
	bra.s	.pte
.ptc:	clr.l	(a1)+
.pte:	dbf	d0,.ptc			; a1 = the first page's place
	move.l	BK_DSETS(a5),a2
	move.l	a0,a3
	move.w	BK_SP(a5),d7
	bsr	bk_pset
	bne	bk_fail
	moveq	#0,d0
	move.w	BK_SP(a5),d0
	move.l	BK_PAGES(a5),a3
	lea	(a3,d0.l*4),a3
	move.w	BK_BP(a5),d7
	bsr	bk_pset
	bne	bk_fail
; the store directory's header
	move.l	BK_SD(a5),a0
	move.w	#SD_VERSION_V,SD_VERSION(a0)
	clr.w	SD_FLAGS(a0)
	move.l	BK_PAGES(a5),d0
	move.l	d0,SD_SPR_PAGES(a0)
	moveq	#0,d1
	move.w	BK_SP(a5),d1
	lsl.l	#2,d1
	add.l	d1,d0
	move.l	d0,SD_TILE_PAGES(a0)
	move.l	BK_TAB(a5),SD_SPR_BLOCKS(a0)
	move.l	BK_TAB(a5),SD_TILE_BLOCKS(a0)
	move.l	BK_BLANK(a5),SD_BLANK(a0)
	move.w	BK_SP(a5),SD_SPR_NPAGES(a0)
	move.w	BK_BP(a5),SD_TILE_NPAGES(a0)
	move.w	UD_NB(a4),SD_SIZE(a0)	; the extension: +32 / +34 the blocks (one table for both sets)
	move.w	UD_NB(a4),SD_SIZE+2(a0)
	clr.l	SD_SIZE+4(a0)		; +36 content-set id: none
	lea	BK_FILL(a5),a1
	moveq	#0,d0
	moveq	#BK_NSEG-1,d1
.sb:	add.l	(a1)+,d0
	dbf	d1,.sb
	move.l	d0,SD_SIZE+8(a0)	; +40 the bank's bytes
	lea	SD_SIZE+12(a0),a1	; +44 directory end, +48 the set's name: 0
	moveq	#4,d1
.sz:	clr.l	(a1)+
	dbf	d1,.sz
	move.l	#SD_MAGIC_V,SD_MAGIC(a0)
	move.w	UD_NB(a4),BK_NB(a5)
	move.w	UD_NF(a4),BK_NF(a5)
	eor.w	#1,BK_CUR(a5)
	moveq	#0,d0
	bra.s	bk_out
bk_full0:
	addq.l	#4,sp			; the moves' time
bk_full:
	moveq	#BKE_FULL,d0
	bra.s	bk_fail
bk_bad:	moveq	#BKE_DIR,d0
bk_fail:
	clr.w	BK_NB(a5)
	move.l	BK_SD(a5),a0
	clr.l	SD_MAGIC(a0)
bk_out:	movem.l	(sp)+,d1-d7/a0-a6
	tst.l	d0
	rts

; bk_get: d1.l = a file id, a1 = the destination: the file read into BK_PK and unpacked there. Out: d0 = 0 or a
; TE_* code (flags set), d1 trashed (bar2: ShrinklerDecompress returns no size); d2-d7 / a2-a6 preserved.
bk_get:	movem.l	d2-d7/a2-a6,-(sp)
	move.l	a1,a3
	bsr	bk_tod
	move.l	d0,d6
	ifd	WHD
	bsr	bk_whd			; wbb: a converted install's 'MRR1' file read straight to a1 (no Shrinkler)
	bne	.x
	cmp.l	#'MRR1',d2
	beq	.wr
	endc
	move.w	BK_DRIVE(a5),d0
	move.l	BK_PK(a5),a0
	bsr	ca_file			; tl_find + tl_file, or the file cache (load.s, deferred 244)
	bne.s	.x
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LREAD(a5)
	bsr	bk_tod
	move.l	d0,d6
	move.l	BK_PK(a5),a0
	move.l	a3,a1
	ifd	LD_BAR
	move.l	ld_bcb(pc),a2		; bar1: the includer's progress callback (load.s: sn_load's files; 0: none)
	else
	sub.l	a2,a2			; no callback
	endc
	moveq	#1,d7			; parity context (packed without -b)
	bsr	ShrinklerDecompress
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LUNP(a5)
	moveq	#0,d0
.x:	movem.l	(sp)+,d2-d7/a2-a6
	tst.l	d0
	rts
	ifd	WHD
.wr:	move.l	d1,d3			; the bytes
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LREAD(a5)
	ifd	LD_BAR
	move.l	ld_bcb(pc),d0		; bar1: the includer's callback once, with the file's bytes
	beq.s	.wn
	move.l	d0,a2
	move.l	d3,d0
	move.l	a3,a0
	jsr	(a2)
.wn:
	endc
	moveq	#0,d0
	bra.s	.x

; bk_whd (wbb, session 35): a converted install (src/whd/conv.s, tools/build/whdconv.py) holds each data file in a
; tagged form: 'MRR1', the raw length.l, the raw bytes (U_<u>.DIR, SND_<u>.DAT, SI_*); 'MRW1', tiles.w, 0.w, a length
; byte a tile, the A8 blocks (graphics). Its head (8 bytes) read into bk_whb; 'MRR1': the body read straight to a1.
; In: d1.l the id, a1 the destination. Out: d0 = 0 or a TE_* code (flags set); d2.l = 'MRR1' (read: d1.l its bytes),
; 'MRW1' (not read: d1.w its index) or 0 (no tag, or not found: d1.l the id again: the packed path, ca_file's error).
bk_whd:	movem.l	d3-d4/a0,-(sp)
	move.l	d1,d3			; the id
	bsr	tl_find			; d1.l the index
	bne.s	.u
	move.w	d1,d4
	lea	bk_whb(pc),a0
	bsr	tl_whead
	bne.s	.x
	move.l	bk_whb(pc),d2
	move.w	d4,d1
	cmp.l	#'MRW1',d2
	beq.s	.ok
	cmp.l	#'MRR1',d2
	bne.s	.u
	move.l	bk_whb+4(pc),d4		; the raw length: the room
	move.l	a1,a0
	bsr	tl_wbody		; d1.l the bytes
	bra.s	.x
.u:	moveq	#0,d2			; the packed path
	move.l	d3,d1
.ok:	moveq	#0,d0
.x:	movem.l	(sp)+,d3-d4/a0
	tst.l	d0
	rts
	endc

; bk_tiles: a2 = a new file's entry, its tiles in BK_RAW: the tiles it takes packed (BK_OVERLAP: a yield after
; each block). Out: d0 = 0 or BKE_FULL (flags set); d1 trashed.
bk_tiles:
	ifd	SN_OVL
	btst	#1,BKF_FL+1(a2)		; deferred 240: a unit's sound file (bk_ovl): its items (load.s sn_items)
	bne	sn_items
	endc
	movem.l	d4-d6/a3/a6,-(sp)
	bsr	bk_tod
	move.l	d0,-(sp)
	move.w	BKF_N(a2),d6
	beq.s	.x
	moveq	#0,d5
	move.w	BKF_K(a2),d5		; the block index
	move.l	BK_RAW(a5),a6		; the tile
	moveq	#0,d4			; its number
	move.l	BKF_BM(a2),a3		; the bitmap
.nt:	btst	#0,BKF_FL+1(a2)
	beq.s	.take
	bftst	(a3){d4:1}
	bne.s	.take
	addq.l	#1,d4
	lea	128(a6),a6
	bra.s	.nt
.take:	bsr	bk_pack
	beq.s	.full
	ifd	LD_BAR
	bsr	ld_bar			; the includer's progress (load.s): all registers kept
	endc
	ifd	BK_OVERLAP
	bsr	tl_yield
	endc
	addq.l	#1,d4
	lea	128(a6),a6
	addq.l	#1,d5
	subq.w	#1,d6
	bne.s	.nt
.x:	bsr	bk_tod
	sub.l	(sp)+,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LPACK(a5)
	moveq	#0,d0
	movem.l	(sp)+,d4-d6/a3/a6
	rts
.full:	addq.l	#4,sp
	moveq	#BKE_FULL,d0
	movem.l	(sp)+,d4-d6/a3/a6
	rts

	ifd	WHD
; bk_tilesc (wbb, session 35): bk_tiles for a converted ('MRW1') file: BK_RAW +0 its tiles.w, +4 a length byte a tile
; (BK_LEN's value), a 0 byte if the count is odd, then the A8 blocks in tile order, each even: the blocks the entry
; takes copied (bk_copy; no packer). Out: d0 = 0 or BKE_FULL (flags set); d1 trashed.
bk_tilesc:
	movem.l	d4-d6/a3-a4/a6,-(sp)
	bsr	bk_tod
	move.l	d0,-(sp)
	move.w	BKF_N(a2),d6
	beq.s	.x
	moveq	#0,d5
	move.w	BKF_K(a2),d5		; the block index
	move.l	BK_RAW(a5),a4
	moveq	#0,d0
	move.w	(a4),d0			; the tiles
	addq.l	#4,a4			; their lengths
	lea	1(a4,d0.l),a6
	move.l	a6,d0
	bclr	#0,d0
	move.l	d0,a6			; the first block
	moveq	#0,d4			; the tile
	move.l	BKF_BM(a2),a3		; the bitmap
.nt:	moveq	#0,d0
	move.b	(a4,d4.l),d0
	add.w	d0,d0			; the block's bytes
	btst	#0,BKF_FL+1(a2)
	beq.s	.take
	bftst	(a3){d4:1}
	bne.s	.take
	addq.l	#1,d4
	add.l	d0,a6
	bra.s	.nt
.take:	bsr	bk_copy
	beq.s	.full
	ifd	LD_BAR
	bsr	ld_bar			; the includer's progress (load.s): all registers kept
	endc
	ifd	BK_OVERLAP
	bsr	tl_yield
	endc
	moveq	#0,d0
	move.b	(a4,d4.l),d0
	add.w	d0,d0
	add.l	d0,a6
	addq.l	#1,d4
	addq.l	#1,d5
	subq.w	#1,d6
	bne.s	.nt
.x:	bsr	bk_tod
	sub.l	(sp)+,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LPACK(a5)
	moveq	#0,d0
	movem.l	(sp)+,d4-d6/a3-a4/a6
	rts
.full:	addq.l	#4,sp
	moveq	#BKE_FULL,d0
	movem.l	(sp)+,d4-d6/a3-a4/a6
	rts

; bk_copy (wbb): a6 = a block, d0.l its bytes (even), d5.l its index: placed (bk_place) and copied, its address and
; length into the tables as bk_pack's. Out: Z clear, or Z set: the bank is full. Registers preserved but d0 / d1.
bk_copy:
	movem.l	d2/a0-a1,-(sp)
	bsr	bk_place
	beq.s	.f
	move.l	a6,a0
	move.l	d1,a1
	move.w	d0,d2
	lsr.w	#1,d2
	subq.w	#1,d2
.c:	move.w	(a0)+,(a1)+
	dbf	d2,.c
	move.l	BK_TAB(a5),a0
	move.l	d1,(a0,d5.l*4)
	move.l	BK_LEN(a5),a0
	lsr.w	#1,d0
	move.b	d0,(a0,d5.l)
	addq.l	#1,BK_NEWB(a5)
	moveq	#1,d0			; Z clear
.f:	movem.l	(sp)+,d2/a0-a1
	rts
	endc

; bk_place: d0.l = bytes (even): d1.l = their address at the cursor's next fit, the cursor past them; d1 = 0
; (Z set): the bank is full. Other registers preserved.
bk_place:
	movem.l	d2/a0,-(sp)
.t:	move.l	BK_CSEG(a5),d2
	cmp.w	#BK_NSEG*8,d2
	bhs.s	.full
	lea	BK_SEGS(a5,d2.l),a0
	move.l	BK_COFF(a5),d1
	add.l	d0,d1
	cmp.l	4(a0),d1
	bls.s	.fit
	lsr.w	#1,d2
	move.l	BK_COFF(a5),BK_FILL(a5,d2.l)
	addq.l	#8,BK_CSEG(a5)
	clr.l	BK_COFF(a5)
	bra.s	.t
.fit:	move.l	d1,BK_COFF(a5)
	sub.l	d0,d1
	add.l	(a0),d1
	movem.l	(sp)+,d2/a0
	tst.l	d1
	rts
.full:	moveq	#0,d1
	movem.l	(sp)+,d2/a0
	tst.l	d1
	rts

; bk_pack: a6 = a tile, d5.l = its block index: the tile packed at the cursor's next fit, its address and length
; into the tables. Out: Z clear, or Z set: the bank is full. Registers preserved but d0 / d1.
bk_pack:
	movem.l	d2-d7/a0-a6,-(sp)
	move.l	BK_CSEG(a5),d2
	cmp.w	#BK_NSEG*8,d2
	bhs	.full
	lea	BK_SEGS(a5,d2.l),a0
	move.l	4(a0),d0
	sub.l	BK_COFF(a5),d0
	cmp.l	#ZQ_MAXB,d0
	blo.s	.tmp
	move.l	(a0),a1			; straight into the segment
	add.l	BK_COFF(a5),a1
	move.l	a1,-(sp)
	move.l	a6,a0
	movem.l	d5/a5,-(sp)		; zq_pack trashes d0-d7 / a2-a6
	bsr	zq_pack
	movem.l	(sp)+,d5/a5
	move.l	(sp)+,d1		; the block's address
	move.l	a1,d0
	sub.l	d1,d0
	btst	#0,d0
	beq.s	.ev
	clr.b	(a1)+
	addq.l	#1,d0
.ev:	add.l	d0,BK_COFF(a5)
	bra.s	.rec
.tmp:	lea	BK_TMP(a5),a1		; near the segment's end: packed aside, then placed
	move.l	a6,a0
	movem.l	d5/a5,-(sp)		; zq_pack trashes d0-d7 / a2-a6
	bsr	zq_pack
	movem.l	(sp)+,d5/a5
	lea	BK_TMP(a5),a0
	move.l	a1,d0
	sub.l	a0,d0
	btst	#0,d0
	beq.s	.ev2
	clr.b	(a1)+
	addq.l	#1,d0
.ev2:	bsr	bk_place
	beq.s	.full
	move.l	d1,a1
	move.w	d0,d2
	lsr.w	#1,d2
	subq.w	#1,d2
.c:	move.w	(a0)+,(a1)+
	dbf	d2,.c
.rec:	move.l	BK_TAB(a5),a0
	move.l	d1,(a0,d5.l*4)
	move.l	BK_LEN(a5),a0
	lsr.w	#1,d0
	move.b	d0,(a0,d5.l)
	addq.l	#1,BK_NEWB(a5)
	moveq	#1,d0			; Z clear
	movem.l	(sp)+,d2-d7/a0-a6
	rts
.full:	movem.l	(sp)+,d2-d7/a0-a6
	moveq	#0,d0			; Z set
	rts

; bk_pset: one set's pages. a2 = its bitmap (8 bytes a page), its word deltas after it; a3 = its page table (d7.w
; longs, cleared); a1 = the next free page. Out: a2 past the deltas, a1 past the new pages; d0 = 0 or BKE_PAGES
; (flags set). d1 / a0 trashed.
bk_pset:
	movem.l	d2-d7/a4,-(sp)
	moveq	#0,d4
	move.w	d7,d4
	lsl.l	#3,d4			; the bitmap's bytes
	lea	(a2,d4.l),a0		; the deltas
	moveq	#0,d2			; the block index (the running sum)
	moveq	#0,d3			; the byte
.by:	cmp.l	d4,d3
	bhs.s	.done
	move.b	(a2,d3.l),d5
	bne.s	.bits
	addq.l	#1,d3
	bra.s	.by
.bits:	moveq	#7,d6
.bi:	btst	d6,d5
	beq.s	.bn
	add.w	(a0)+,d2
	move.l	d3,d0
	lsl.l	#3,d0
	moveq	#7,d1
	sub.w	d6,d1
	add.l	d1,d0			; the number
	move.l	d0,d1
	lsr.l	#6,d1			; its page
	move.l	(a3,d1.l*4),d7
	bne.s	.has
	move.l	a1,d7			; a new page: 64 x $FFFF
	add.l	#128,d7
	cmp.l	BK_PGEND(a5),d7
	bhi.s	.full
	move.l	a1,d7
	move.l	d7,(a3,d1.l*4)
	moveq	#31,d1
.fp:	move.l	#-1,(a1)+
	dbf	d1,.fp
.has:	move.l	d7,a4
	and.w	#63,d0
	move.w	d2,(a4,d0.w*2)
.bn:	dbf	d6,.bi
	addq.l	#1,d3
	bra.s	.by
.done:	move.l	a0,a2
	moveq	#0,d0
	movem.l	(sp)+,d2-d7/a4
	rts
.full:	moveq	#BKE_PAGES,d0
	movem.l	(sp)+,d2-d7/a4
	rts

; bk_tod: d0.l = CIA-B's TOD (the lines counted; 24 bits): tl.s's tl_tod (session 30: its reads checked)
bk_tod:	bra	tl_tod

	ifd	BK_OVERLAP
; ---------------------------------------------------------------------------------------------- the overlap
; (docs/m6-design.md 1.19, 1.20) bk_ovl, the reader: in the caller's context it reads the new files in order into
; BK_PK / BK_PK2 (tl.s's waits yield: tl.s with TL_YIELD); the worker (bk_worker, on its own stack BK_WSTK) unpacks
; each into BK_RAW and packs its tiles, yielding every BK_YBYTES bytes out and after each block; a buffer is read
; again once the worker has unpacked it. In: a3 = the new list, a4 = the directory. Out: d0 = 0, a TE_* code
; (the reader's) or BKE_FULL (the worker's), flags set; d1 / a0 / a1 trashed.
bk_ovl:	movem.l	d2-d7/a2-a4/a6,-(sp)
	move.l	a3,BK_OLIST(a5)
	ifd	SN_OVL
	ifne	BKF_SZ-16
	fail	"bank.s: bk_ovl's sound entries assume BKF_SZ 16"
	endc
	move.w	UD_NF(a4),d7		; deferred 240 (load.s sn_load): the unit's sound files after its own files, read
	move.w	d7,d0			; and unpacked in the same pipeline (BKF_FL bit 1: bk_tiles hands them to sn_items)
	lsl.w	#4,d0
	lea	(a3,d0.w),a1
	lea	SN_DAT,a0
	add.l	20(a0),a0		; SND_<u>.DAT's item list (setbuild's header: the tables' bytes)
	move.w	(a0)+,d0
	add.w	d0,d7
	moveq	#-1,d2
	bra.s	.se
.sl:	move.l	(a0)+,(a1)+		; BKF_ID
	move.w	(a0)+,d1
	move.w	d1,(a1)+		; BKF_N: its items
	move.w	#2,(a1)+		; BKF_FL: a sound file
	move.l	d2,(a1)+		; BKF_K, BKF_OLD $FFFF: new
	move.l	a0,(a1)+		; BKF_BM: its item records
	mulu.w	#12,d1
	add.l	d1,a0
.se:	dbf	d0,.sl
	move.w	d7,BK_ONF(a5)
	else
	move.w	UD_NF(a4),BK_ONF(a5)
	endc
	clr.w	BK_BF(a5)
	clr.w	BK_WDONE(a5)
	clr.l	BK_WERR(a5)
	ifd	WHD
	lea	bk_wbusy(pc),a0
	sf	(a0)
	endc
	move.l	BK_WSTK(a5),a0		; the worker's first frame: co_yield's registers, then bk_worker
	lea	bk_worker(pc),a1
	move.l	a1,-(a0)
	moveq	#14,d0
.fz:	clr.l	-(a0)
	dbf	d0,.fz
	move.l	a5,13*4(a0)		; its a5
	lea	co_vars(pc),a1
	move.l	a0,4(a1)
	clr.w	8(a1)			; the reader runs
	move.w	#1,10(a1)		; the yields on
	move.l	a3,a2
	ifnd	SN_OVL
	move.w	UD_NF(a4),d7
	endc
	moveq	#0,d3			; the buffer
	bra.s	.re
.rf:	cmp.w	#$ffff,BKF_OLD(a2)
	bne.s	.rn
.rw:	tst.b	BK_BF(a5,d3.w)		; the buffer still to unpack?
	beq.s	.rg
	tst.w	BK_WDONE(a5)
	bne.s	.wait
	bsr	tl_yield
	bra.s	.rw
.rg:	move.l	BKF_ID(a2),d1
	move.l	d1,BK_EFID(a5)
	bsr	bk_tod
	move.l	d0,d6
	ifd	WHD
	move.l	BK_RAW(a5),a1		; wbb: (an 'MRR1' graphics file: none, whdconv.py's kinds)
	bsr	bk_whd
	bne	.x
	tst.l	d2
	bne	.rw1			; 'MRW1': its body read into BK_RAW once the worker is idle
	endc
	move.w	BK_DRIVE(a5),d0
	move.l	BK_PK(a5),a0
	tst.w	d3
	beq.s	.r0
	move.l	BK_PK2(a5),a0
.r0:	bsr	ca_file			; tl_find + tl_file, or the file cache (load.s, deferred 244)
	bne.s	.x
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LREAD(a5)
	st	BK_BF(a5,d3.w)
	eor.w	#1,d3
.rn:	lea	BKF_SZ(a2),a2
.re:	dbf	d7,.rf
	ifd	SN_OVL
	lea	ld_bph(pc),a0		; deferred 240: every file read: UNPACKING (load.s; ld_bph $FF: shown already)
	tst.b	(a0)
	bne.s	.wait
	st	(a0)
	lea	ld_t_unp(pc),a0
	bsr	ld_text
	endc
.wait:	tst.w	BK_WDONE(a5)		; the worker's last files
	bne.s	.done
	bsr	tl_yield
	bra.s	.wait
.done:	move.l	BK_WERR(a5),d0
.x:	lea	co_vars(pc),a1
	clr.w	10(a1)			; the yields off (the worker's stack is dropped)
	movem.l	(sp)+,d2-d7/a2-a4/a6
	tst.l	d0
	rts
	ifd	WHD
.rw1:	move.w	d1,d4			; wbb: the index ('MRW1')
	bsr	bk_tod			; the head's read
	sub.l	d6,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LREAD(a5)
.rwb:	tst.w	BK_WDONE(a5)
	bne	.wait
	tst.w	BK_BF(a5)		; both buffers taken by the worker
	bne.s	.rwy
	tst.b	bk_wbusy(pc)		; and its last file's blocks placed
	beq.s	.rwr
.rwy:	bsr	tl_yield
	bra.s	.rwb
.rwr:	bsr	bk_tod
	move.l	d0,d6
	move.l	BK_RAW(a5),a0
	move.w	bk_whb+4(pc),(a0)+	; +0 the tiles, +2 0, +4 the body (bk_tilesc)
	clr.w	(a0)+
	move.w	d4,d1
	move.l	#LD_RAWMAX-4,d4		; the room (whdconv.py: every file fits)
	bsr	tl_wbody
	bne	.x
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LREAD(a5)
	move.b	#1,BK_BF(a5,d3.w)	; 1: the body in BK_RAW ('MRW1'); $FF: packed in BK_PK / BK_PK2
	eor.w	#1,d3
	bra	.rn
	endc

bk_worker:				; a5 = the control block
	move.l	BK_OLIST(a5),a2
	move.w	BK_ONF(a5),d7
	moveq	#0,d3
	ifd	WHD
	bra	.we			; wbb: the loop grew
	else
	bra.s	.we
	endc
.wf:	cmp.w	#$ffff,BKF_OLD(a2)
	bne.s	.wn
.ww:	tst.b	BK_BF(a5,d3.w)
	bne.s	.wg
	bsr	tl_yield
	bra.s	.ww
.wg:
	ifd	WHD
	lea	bk_wbusy(pc),a0		; wbb: BK_RAW held until the blocks are placed
	st	(a0)
	cmp.b	#1,BK_BF(a5,d3.w)
	beq.s	.wr1
	endc
	bsr	bk_tod
	move.l	d0,d6
	move.l	BK_PK(a5),a0
	tst.w	d3
	beq.s	.w0
	move.l	BK_PK2(a5),a0
.w0:	move.l	BK_RAW(a5),a1
	movem.l	d3/d6-d7/a2,-(sp)
	move.l	#BK_YBYTES,BK_YNEXT(a5)
	lea	bk_ycb(pc),a2
	move.l	a5,a3			; the callback's a0
	moveq	#1,d7			; parity context
	bsr	ShrinklerDecompress
	movem.l	(sp)+,d3/d6-d7/a2
	clr.b	BK_BF(a5,d3.w)		; the buffer may be read again
	eor.w	#1,d3
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	add.l	d0,BK_LUNP(a5)
	bsr	bk_tiles
	ifd	WHD
.wt:	lea	bk_wbusy(pc),a0		; wbb: BK_RAW free (lea / sf keep the flags)
	sf	(a0)
	endc
	beq.s	.wn
	move.l	d0,BK_WERR(a5)
	bra.s	.end
.wn:	lea	BKF_SZ(a2),a2
.we:	dbf	d7,.wf
.end:	move.w	#1,BK_WDONE(a5)
.idle:	bsr	tl_yield
	bra.s	.idle
	ifd	WHD
.wr1:	clr.b	BK_BF(a5,d3.w)		; wbb: a converted file's body in BK_RAW (the reader's)
	eor.w	#1,d3
	bsr	bk_tilesc
	bra.s	.wt
	endc

bk_ycb:	cmp.l	BK_YNEXT(a0),d0		; Shrinkler's progress: a0 = the control block, d0 = its bytes out
	blo.s	.r
	add.l	#BK_YBYTES,d0
	move.l	d0,BK_YNEXT(a0)
	ifd	WHD
	ifd	LD_BAR
	bsr	ld_bchk			; wbb: the armed band shown during a long unpack too
	endc
	endc
	bsr	tl_yield
.r:	rts

; tl_yield (tl.s's waits with TL_YIELD, the worker): the other coroutine runs until it yields; no-op while off.
; All registers preserved.
tl_yield:
	tst.w	co_vars+10(pc)
	beq.s	.r
	movem.l	d0-d7/a0-a6,-(sp)
	lea	co_vars(pc),a0
	tst.w	8(a0)
	bne.s	.w
	move.l	sp,(a0)			; the reader's
	move.l	4(a0),sp
	move.w	#1,8(a0)
	bra.s	.x
.w:	move.l	sp,4(a0)		; the worker's
	move.l	(a0),sp
	clr.w	8(a0)
.x:	movem.l	(sp)+,d0-d7/a0-a6
.r:	rts
	cnop	0,4
co_vars:	dc.l	0,0			; the reader's sp, the worker's sp
	dc.w	0,0			; the running (0 reader, 1 worker), the yields on
	endc
	ifd	WHD
bk_whb:	dc.l	0,0			; wbb: a file's head (bk_whd)
bk_wbusy:	dc.b	0,0		; wbb: the worker holds BK_RAW (a buffer taken, its blocks not yet placed)
	endc
