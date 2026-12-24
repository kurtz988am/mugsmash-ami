; Mug Smashers Amiga - benchmark disk: a minimal Fast File System writer (DOS\1, DD, root
; directory only). Included by src/bench/bench.s; uses src/bench/mfm.s for the tracks.
;
; ffs_save  a0 = text, d0.l = length (at most 72 x 512 bytes). Writes RESULTnn.TXT on the disk
;           in DF0: the session's own file again if it is still there (same header block, the
;           same data blocks first, more blocks when it grew), else a new file with nn = one
;           more than the highest RESULTnn.TXT in the root directory (01 if none). d0 = 0 or
;           an FE_* code; ff_nn = the number used. Preserves d1-d7/a0-a6.
;
; Only the benchmark disk is written to: the boot block must say DOS\1 and the root block's
; volume name must be MUGBENCH, else FE_NOTDOS before anything is written.
;
; What it touches: only blocks the bitmap marks free (they become the new file's), the
; session's own header and data blocks, the bitmap block and the root block. A track write
; rewrites the whole track, so the other sectors of that track are written back as they were
; read (every sector of the track must read correctly first, else nothing is written; each
; write is read back and compared). Headers of other files are only read: a new header goes
; at the head of its hash chain (the root's hash slot).
;
; Order, so that a power cut leaves a disk AmigaOS repairs by itself: (1) the root with the
; bitmap marked invalid (bm_flag = 0: AmigaOS validates such a disk when it is inserted),
; (2) the data blocks and the file header, (3) the bitmap, then the root with the new hash
; slot, the dates and bm_flag valid. Without a clock, the date is the root's latest date plus
; one minute.

ROOT_BLK	= 880
NBLK		= 1760
FB_TYPE		= 0
FB_KEY		= 4
FB_HSEQ		= 8
FB_FIRST	= 16
FB_CSUM		= 20
FB_TABLE	= 24			; 72 longs, the first data block at the end (+308)
RB_BMFLAG	= 312
RB_BMPAGES	= 316
RB_BMEXT	= 416
RB_RDAYS	= 420
RB_NAME		= 432
RB_VDAYS	= 472
RB_CDAYS	= 484
FB_SECTYPE	= 508
FH_PROTECT	= 320
FH_SIZE		= 324
FH_DAYS		= 420
FH_NAME		= 432
FH_CHAIN	= 496
FH_PARENT	= 500
FH_EXT		= 504
ST_FILE_	= -3
T_HEADER_	= 2

ffs_save:
	movem.l	d1-d7/a0-a6,-(sp)
	move.l	a0,ff_data
	move.l	d0,ff_len
	move.w	#-1,ff_tc
	sf	ff_dirty
	clr.w	ff_errtrk
	bsr	mfm_on
	bsr	mfm_home
	tst.l	d0
	bne	.fail
	bsr	mfm_present
	tst.l	d0
	bne	.disk
	moveq	#FE_NODISK,d0
	bra	.fail
.disk:	bsr	mfm_wprot
	tst.l	d0
	beq	.wr
	moveq	#FE_WPROT,d0
	bra	.fail
.wr:	; ---- root block
	move.l	#ROOT_BLK,d0
	bsr	ff_get
	bne	.fail
	lea	BS_ROOT,a1
	bsr	ff_copy
	lea	BS_ROOT,a0
	bsr	ff_sumok
	bne	.nd
	cmp.l	#T_HEADER_,FB_TYPE(a0)
	bne	.nd
	cmp.l	#72,12(a0)		; hash table size
	bne	.nd
	cmp.l	#1,FB_SECTYPE(a0)	; ST_ROOT
	bne	.nd
	tst.l	RB_BMEXT(a0)
	bne	.nd
	lea	RB_NAME(a0),a1		; the volume name: only the benchmark disk is written to
	lea	ff_vol(pc),a2
	moveq	#9-1,d1
.vn:	cmpm.b	(a1)+,(a2)+
	bne	.nd
	dbf	d1,.vn
	move.l	RB_BMPAGES(a0),d0	; one bitmap block on a DD disk
	cmp.l	#2,d0
	blo	.nd
	cmp.l	#NBLK,d0
	bhs	.nd
	move.l	d0,ff_bmblk
	lea	RB_BMPAGES+4(a0),a1
	moveq	#24-1,d1
.bp:	tst.l	(a1)+
	bne	.nd
	dbf	d1,.bp
	cmp.l	#-1,RB_BMFLAG(a0)
	beq	.val
	moveq	#FE_NOTVAL,d0
	bra	.fail
.nd:	moveq	#FE_NOTDOS,d0
	bra	.fail
.val:	; ---- bitmap block
	move.l	ff_bmblk,d0
	bsr	ff_get
	bne	.fail
	lea	BS_BMAP,a1
	bsr	ff_copy
	lea	BS_BMAP,a0
	moveq	#0,d1
	moveq	#128-1,d2
.bs:	add.l	(a0)+,d1
	dbf	d2,.bs
	tst.l	d1
	beq	.bok
	moveq	#FE_BMAP,d0
	bra	.fail
.bok:	; ---- boot block: the benchmark disk is a Fast File System disk (DOS\1). Read after the
	; root and the bitmap, so the first read after the motor start stays the root track's.
	moveq	#0,d0
	bsr	ff_get
	bne	.fail
	cmp.l	#$444f5301,(a0)
	bne	.nd
	; ---- the same disk as the session's earlier saves? (creation date)
	lea	BS_ROOT+RB_CDAYS,a0
	lea	ff_did,a1
	moveq	#0,d1
	move.l	(a0)+,d0
	cmp.l	(a1),d0
	sne	d1
	move.l	d0,(a1)+
	move.l	(a0)+,d0
	cmp.l	(a1),d0
	beq	.i1
	st	d1
.i1:	move.l	d0,(a1)+
	move.l	(a0)+,d0
	cmp.l	(a1),d0
	beq	.i2
	st	d1
.i2:	move.l	d0,(a1)+
	tst.b	d1
	beq	.same
	clr.w	ff_nn			; another disk: a new file
	clr.l	ff_hdr
.same:	; ---- directory
	bsr	ff_scan
	bne	.fail
	; ---- plan: n data blocks
	move.l	ff_len,d0
	add.l	#511,d0
	lsr.l	#8,d0
	lsr.l	#1,d0
	move.l	d0,d7			; d7 = n
	cmp.l	#72,d7
	bls	.n1
	moveq	#FE_TOOBIG,d0
	bra	.fail
.n1:	moveq	#0,d6			; d6 = k (old data blocks)
	lea	ff_old,a2
	tst.b	ff_ours
	beq	.new
	lea	BS_HDR,a0
	move.l	FB_HSEQ(a0),d6
	cmp.l	#72,d6
	bhi	.bad
	lea	FB_TABLE+71*4(a0),a1	; old table, first block last
	move.l	d6,d0
	bra	.ot
.ol:	move.l	(a1),d1
	subq.l	#4,a1
	cmp.l	#2,d1
	blo	.bad
	cmp.l	#NBLK,d1
	bhs	.bad
	move.l	d1,(a2)+
.ot:	dbf	d0,.ol
	move.w	ff_nn,d5
	bra	.cnt
.new:	move.w	ff_maxnn,d5
	addq.w	#1,d5
	cmp.w	#99,d5
	bls	.nn
	moveq	#FE_NONUM,d0
	bra	.fail
.nn:	clr.l	ff_hdr
.cnt:	move.w	d5,ff_newnn
	; blocks needed: max(0, n - k) data blocks, plus the header for a new file
	move.l	d7,d4
	sub.l	d6,d4
	bpl	.c1
	moveq	#0,d4
.c1:	tst.l	ff_hdr
	bne	.c2
	addq.l	#1,d4
.c2:	bsr	ff_nfree
	cmp.l	d4,d0
	bhs	.room
.full:	moveq	#FE_FULL,d0
	bra	.fail
.room:	; ---- allocate (in the bitmap copy only, until step 3)
	move.l	#ROOT_BLK,ff_next
	move.l	ff_hdr,d0
	bne	.hk
	bsr	ff_alloc
	move.l	d0,ff_hdr
	beq	.full			; none (the bitmap marks the root or itself free): never block 0
.hk:	lea	ff_list,a3		; data blocks D[0..n-1]
	lea	ff_old,a2
	moveq	#0,d3
.al:	cmp.l	d7,d3
	bhs	.ald
	cmp.l	d6,d3
	bhs	.aln
	move.l	(a2,d3.l*4),(a3,d3.l*4)	; reuse an old block
	bra	.alx
.aln:	bsr	ff_alloc
	move.l	d0,(a3,d3.l*4)
	beq	.full
.alx:	addq.l	#1,d3
	bra	.al
.ald:	move.l	d7,d3			; old blocks beyond n (the text got shorter): free them
.fr:	cmp.l	d6,d3
	bhs	.frd
	move.l	(a2,d3.l*4),d0
	bsr	ff_free
	addq.l	#1,d3
	bra	.fr
.frd:	; ---- the file header
	bsr	ff_date
	lea	BS_HDR,a0
	tst.b	ff_ours
	bne	.hold
	move.w	#512/4-1,d0
	move.l	a0,a1
.hc:	clr.l	(a1)+
	dbf	d0,.hc
	move.l	ff_hash,d0		; prepend to the hash chain
	lea	BS_ROOT+FB_TABLE,a1
	move.l	(a1,d0.l*4),FH_CHAIN(a0)
	bra	.hset
.hold:	lea	FB_TABLE(a0),a1		; keep the hash chain, rebuild the rest
	moveq	#72-1,d0
.hz:	clr.l	(a1)+
	dbf	d0,.hz
.hset:	move.l	#T_HEADER_,FB_TYPE(a0)
	move.l	ff_hdr,FB_KEY(a0)
	move.l	d7,FB_HSEQ(a0)
	clr.l	12(a0)
	clr.l	FB_FIRST(a0)
	tst.l	d7
	beq	.h0
	move.l	ff_list,FB_FIRST(a0)
.h0:	lea	FB_TABLE+71*4(a0),a1
	lea	ff_list,a2
	move.l	d7,d0
	bra	.ht
.hl:	move.l	(a2)+,(a1)
	subq.l	#4,a1
.ht:	dbf	d0,.hl
	clr.l	FH_PROTECT(a0)		; rwed
	move.l	ff_len,FH_SIZE(a0)
	clr.b	328(a0)			; no comment
	lea	FH_DAYS(a0),a1
	lea	ff_dt,a2
	move.l	(a2)+,(a1)+
	move.l	(a2)+,(a1)+
	move.l	(a2)+,(a1)+
	lea	FH_NAME(a0),a1
	lea	ff_name,a2
	moveq	#13-1,d0
.nm:	move.b	(a2)+,(a1)+
	dbf	d0,.nm
	move.l	#ROOT_BLK,FH_PARENT(a0)
	clr.l	FH_EXT(a0)
	move.l	#ST_FILE_,FB_SECTYPE(a0)
	bsr	ff_csum
	; ---- step 1: the root with the bitmap marked invalid
	lea	BS_ROOT,a0
	clr.l	RB_BMFLAG(a0)
	bsr	ff_csum
	move.l	#ROOT_BLK,d0
	bsr	ff_put
	bne	.fail
	bsr	ff_flush
	bne	.fail
	; ---- step 2: the data blocks and the header, track by track (ascending blocks)
	bsr	ff_wlist		; ff_wl: (block, source) pairs, sorted
	lea	ff_wl,a4
	move.l	ff_wn,d3
	bra	.w2t
.w2:	move.l	(a4)+,d0
	move.l	(a4)+,a0
	bsr	ff_put
	bne	.fail
.w2t:	dbf	d3,.w2
	bsr	ff_flush
	bne	.fail
	; ---- step 3: the bitmap, then the root (hash slot, dates, bitmap valid)
	lea	BS_BMAP,a0
	clr.l	(a0)
	moveq	#0,d1
	moveq	#128-1,d2
.bm:	add.l	(a0)+,d1
	dbf	d2,.bm
	neg.l	d1
	move.l	d1,BS_BMAP
	move.l	ff_bmblk,d0
	lea	BS_BMAP,a0
	bsr	ff_put
	bne	.fail
	lea	BS_ROOT,a0
	tst.b	ff_ours
	bne	.r1
	move.l	ff_hash,d0
	move.l	ff_hdr,FB_TABLE(a0,d0.l*4)
.r1:	lea	ff_dt,a2
	movem.l	(a2),d0-d2
	movem.l	d0-d2,RB_RDAYS(a0)
	movem.l	d0-d2,RB_VDAYS(a0)
	move.l	#-1,RB_BMFLAG(a0)
	bsr	ff_csum
	move.l	#ROOT_BLK,d0
	bsr	ff_put
	bne	.fail
	bsr	ff_flush
	bne	.fail
	move.w	ff_newnn,ff_nn
	bsr	mfm_off
	moveq	#0,d0
	bra	.x
.bad:	moveq	#FE_DIR,d0
.fail:	move.l	d0,-(sp)
	bsr	mfm_off
	move.l	(sp)+,d0
.x:	movem.l	(sp)+,d1-d7/a0-a6
	tst.l	d0
	rts

; ---------------------------------------------------------------- directory scan
; Every entry of the root's hash table and chains: highest RESULTnn.TXT number (ff_maxnn),
; the session's own file (ff_ours, its header copied to BS_HDR), the new name and its hash
; slot (ff_name, ff_hash). d0 = 0 or FE_*.
ff_scan:
	movem.l	d1-d7/a0-a3,-(sp)
	clr.w	ff_maxnn
	sf	ff_ours
	moveq	#0,d6			; entries visited
	moveq	#0,d5			; slot
.slot:	lea	BS_ROOT+FB_TABLE,a0
	move.l	(a0,d5.w*4),d4
.ent:	tst.l	d4
	beq	.nexts
	addq.l	#1,d6
	cmp.l	#NBLK,d6
	bhi	.bad
	cmp.l	#2,d4
	blo	.bad
	cmp.l	#NBLK,d4
	bhs	.bad
	move.l	d4,d0
	bsr	ff_get
	bne	.x
	bsr	ff_sumok
	bne	.bad
	cmp.l	#T_HEADER_,FB_TYPE(a0)
	bne	.bad
	cmp.l	FB_KEY(a0),d4
	bne	.bad
	cmp.l	#ROOT_BLK,FH_PARENT(a0)
	bne	.bad
	cmp.l	#ST_FILE_,FB_SECTYPE(a0)
	bne	.nx
	bsr	ff_isres		; d0.w = nn or 0
	beq	.nx
	cmp.w	ff_maxnn,d0
	bls	.m
	move.w	d0,ff_maxnn
.m:	tst.w	ff_nn
	beq	.nx
	cmp.w	ff_nn,d0
	bne	.nx
	cmp.l	ff_hdr,d4
	bne	.nx
	st	ff_ours			; the session's own file
	lea	BS_HDR,a1
	bsr	ff_copy
.nx:	move.l	FH_CHAIN(a0),d4
	bra	.ent
.nexts:	addq.w	#1,d5
	cmp.w	#72,d5
	blo	.slot
	; the name of the file to write, and its hash slot
	moveq	#0,d0
	move.w	ff_maxnn,d0
	addq.w	#1,d0
	tst.b	ff_ours
	beq	.nn
	move.w	ff_nn,d0
.nn:	lea	ff_name,a0
	move.b	#12,(a0)+
	move.l	#'RESU',(a0)+
	move.w	#'LT',(a0)+
	divu	#10,d0
	add.b	#'0',d0
	move.b	d0,(a0)+
	swap	d0
	add.b	#'0',d0
	move.b	d0,(a0)+
	move.l	#'.TXT',(a0)+
	lea	ff_name,a0
	bsr	ff_hashof
	move.l	d0,ff_hash
	moveq	#0,d0
.x:	movem.l	(sp)+,d1-d7/a0-a3
	tst.l	d0
	rts
.bad:	moveq	#FE_DIR,d0
	bra	.x

; a0 = header block: d0.w = nn if its name is RESULTnn.TXT (any case), else 0 (flags set)
ff_isres:
	movem.l	d1/a1-a2,-(sp)
	lea	FH_NAME(a0),a1
	moveq	#0,d0
	cmp.b	#12,(a1)+
	bne	.x
	lea	ff_pat(pc),a2
	moveq	#12-1,d1
.c:	move.b	(a1)+,d0
	cmp.b	#'a',d0
	blo	.u
	cmp.b	#'z',d0
	bhi	.u
	sub.b	#32,d0
.u:	cmp.b	#'#',(a2)
	bne	.lit
	cmp.b	#'0',d0
	blo	.no
	cmp.b	#'9',d0
	bhi	.no
	addq.l	#1,a2
	bra	.nc
.lit:	cmp.b	(a2)+,d0
	bne	.no
.nc:	dbf	d1,.c
	lea	FH_NAME+7(a0),a1	; the two digits
	moveq	#0,d0
	move.b	(a1)+,d0
	sub.b	#'0',d0
	mulu	#10,d0
	moveq	#0,d1
	move.b	(a1),d1
	sub.b	#'0',d1
	add.w	d1,d0
	bra	.x
.no:	moveq	#0,d0
.x:	movem.l	(sp)+,d1/a1-a2
	tst.w	d0
	rts
ff_pat:	dc.b	'RESULT##.TXT'
ff_vol:	dc.b	8,'MUGBENCH'		; BCPL name of the benchmark disk
	even

; a0 = BCPL name: d0.l = hash slot (the non-international hash of DOS\0 and DOS\1)
ff_hashof:
	movem.l	d1-d2/a0,-(sp)
	moveq	#0,d0
	move.b	(a0)+,d0		; length
	move.w	d0,d2
	subq.w	#1,d2
	bmi	.m
.l:	mulu	#13,d0
	moveq	#0,d1
	move.b	(a0)+,d1
	cmp.b	#'a',d1
	blo	.u
	cmp.b	#'z',d1
	bhi	.u
	sub.b	#32,d1
.u:	add.l	d1,d0
	and.l	#$7ff,d0
	dbf	d2,.l
.m:	divu	#72,d0
	clr.w	d0
	swap	d0
	movem.l	(sp)+,d1-d2/a0
	rts

; ---------------------------------------------------------------- bitmap
; d0.l = block -> d1.l = long offset in BS_BMAP, d0.l = bit
ff_bmpos:
	subq.l	#2,d0
	move.l	d0,d1
	lsr.l	#5,d1
	addq.l	#1,d1
	lsl.l	#2,d1
	and.l	#31,d0
	rts

; d0.l = free blocks (2-1759)
ff_nfree:
	movem.l	d1-d3/a0,-(sp)
	lea	BS_BMAP,a0
	moveq	#0,d3
	moveq	#2,d2
.l:	move.l	d2,d0
	bsr	ff_bmpos
	move.l	(a0,d1.l),d1
	btst	d0,d1
	beq	.n
	addq.l	#1,d3
.n:	addq.l	#1,d2
	cmp.l	#NBLK,d2
	blo	.l
	move.l	d3,d0
	movem.l	(sp)+,d1-d3/a0
	rts

; d0.l = a free block, marked used (search from ff_next upwards, wrapping), 0 if none
ff_alloc:
	movem.l	d1-d4/a0,-(sp)
	lea	BS_BMAP,a0
	move.w	#NBLK-2-1,d3
.l:	move.l	ff_next,d2
	cmp.l	#NBLK,d2
	blo	.k
	moveq	#2,d2
.k:	move.l	d2,d4
	addq.l	#1,d4
	move.l	d4,ff_next
	cmp.l	#ROOT_BLK,d2
	beq	.n
	cmp.l	ff_bmblk,d2
	beq	.n
	move.l	d2,d0
	bsr	ff_bmpos		; d1 = long offset, d0 = bit
	move.l	(a0,d1.l),d4
	btst	d0,d4
	beq	.n			; used
	bclr	d0,d4
	move.l	d4,(a0,d1.l)
	move.l	d2,d0
	bra	.x
.n:	dbf	d3,.l
	moveq	#0,d0
.x:	movem.l	(sp)+,d1-d4/a0
	rts

; d0.l = block: mark it free
ff_free:
	movem.l	d0-d1/a0,-(sp)
	lea	BS_BMAP,a0
	bsr	ff_bmpos
	add.l	d1,a0
	move.l	(a0),d1
	bset	d0,d1
	move.l	d1,(a0)
	movem.l	(sp)+,d0-d1/a0
	rts

; ---------------------------------------------------------------- block cache (one track)
; d0.l = block -> a0 = its 512 bytes in BS_TRACK; d0 = 0 or FE_READ (flags set)
ff_get:
	movem.l	d1-d2,-(sp)
	divu	#11,d0
	move.l	d0,d2
	swap	d2			; sector
	cmp.w	ff_tc,d0
	beq	.hit
	move.w	d0,-(sp)
	bsr	ff_flush
	move.w	(sp)+,d1
	tst.l	d0
	bne	.x
	move.w	d1,d0
	move.w	d0,ff_tc
	move.w	d0,ff_errtrk
	lea	BS_TRACK,a0
	bsr	mfm_read
	move.w	d1,ff_ok
	cmp.l	#FE_NODISK,d0		; the disk has left the drive, or no track 0: say so
	beq	.x			; (a sector that did not read is FE_READ, below)
	cmp.l	#FE_TRK0,d0
	beq	.x
.hit:	move.w	ff_ok,d1
	btst	d2,d1
	beq	.err
	lea	BS_TRACK,a0
	mulu	#512,d2
	add.l	d2,a0
	moveq	#0,d0
	bra	.x
.err:	move.w	ff_tc,ff_errtrk
	moveq	#FE_READ,d0
.x:	movem.l	(sp)+,d1-d2
	tst.l	d0
	rts

; d0.l = block, a0 = 512 bytes: into the cached track, which must have read completely
ff_put:
	move.l	a1,-(sp)
	move.l	a0,a1
	bsr	ff_get
	bne	.x
	cmp.w	#$7ff,ff_ok
	beq	.ok
	moveq	#FE_READ,d0
	bra	.x
.ok:	exg	a0,a1
	bsr	ff_copy
	st	ff_dirty
	moveq	#0,d0
.x:	move.l	(sp)+,a1
	tst.l	d0
	rts

; write the cached track if it changed; d0 = 0 or FE_*
ff_flush:
	moveq	#0,d0
	tst.b	ff_dirty
	beq	.x
	move.l	a0,-(sp)
	move.w	ff_tc,d0
	move.w	d0,ff_errtrk
	lea	BS_TRACK,a0
	bsr	mfm_write
	move.l	(sp)+,a0
	sf	ff_dirty
.x:	tst.l	d0
	rts

; ---------------------------------------------------------------- helpers
; a0 -> a1, 512 bytes (a0, a1 preserved)
ff_copy:
	movem.l	d0/a0-a1,-(sp)
	moveq	#128-1,d0
.l:	move.l	(a0)+,(a1)+
	dbf	d0,.l
	movem.l	(sp)+,d0/a0-a1
	rts

; a0 = block: checksum at +20 so that the longs sum to 0
ff_csum:
	movem.l	d0-d1/a0-a1,-(sp)
	clr.l	FB_CSUM(a0)
	move.l	a0,a1
	moveq	#0,d1
	moveq	#128-1,d0
.l:	add.l	(a1)+,d1
	dbf	d0,.l
	neg.l	d1
	move.l	d1,FB_CSUM(a0)
	movem.l	(sp)+,d0-d1/a0-a1
	rts

; a0 = block: Z set if its longs sum to 0
ff_sumok:
	movem.l	d0-d1/a1,-(sp)
	move.l	a0,a1
	moveq	#0,d1
	moveq	#128-1,d0
.l:	add.l	(a1)+,d1
	dbf	d0,.l
	tst.l	d1
	movem.l	(sp)+,d0-d1/a1
	rts

; ff_dt = the root's latest date (alteration or disk change) plus one minute
ff_date:
	movem.l	d0-d2/a0,-(sp)
	lea	BS_ROOT,a0
	movem.l	RB_RDAYS(a0),d0-d1	; days, minutes
	move.l	RB_VDAYS(a0),d2
	cmp.l	d0,d2
	bhi	.v
	bne	.r
	cmp.l	RB_VDAYS+4(a0),d1
	bhs	.r
.v:	movem.l	RB_VDAYS(a0),d0-d1
.r:	addq.l	#1,d1
	cmp.l	#24*60,d1
	blo	.s
	sub.l	#24*60,d1
	addq.l	#1,d0
.s:	movem.l	d0-d1,ff_dt
	clr.l	ff_dt+8
	movem.l	(sp)+,d0-d2/a0
	rts

; ff_wl / ff_wn: the (block, source) pairs of step 2, header and data blocks, sorted by
; block number; the last data block is padded with zeros in BS_LAST
ff_wlist:
	movem.l	d0-d4/a0-a3,-(sp)
	lea	ff_wl,a0
	move.l	ff_hdr,(a0)+
	move.l	#BS_HDR,(a0)+
	moveq	#1,d4
	lea	ff_list,a1
	move.l	ff_data,a2
	moveq	#0,d3
.l:	cmp.l	ff_len,d3
	bhs	.d
	move.l	ff_len,d0
	sub.l	d3,d0
	cmp.l	#512,d0
	bhs	.full
	lea	BS_LAST,a3		; partial last block
	moveq	#128-1,d1
.z:	clr.l	(a3)+
	dbf	d1,.z
	lea	BS_LAST,a3
	subq.w	#1,d0
.cp:	move.b	(a2,d0.w),(a3,d0.w)
	dbf	d0,.cp
	move.l	(a1)+,(a0)+
	move.l	#BS_LAST,(a0)+
	bra	.nx
.full:	move.l	(a1)+,(a0)+
	move.l	a2,(a0)+
.nx:	addq.l	#1,d4
	add.l	#512,d3
	lea	512(a2),a2
	bra	.l
.d:	move.l	d4,ff_wn
	; insertion sort by block
	moveq	#1,d0
.s1:	cmp.l	d4,d0
	bhs	.sd
	lea	ff_wl,a0
	movem.l	(a0,d0.l*8),d1-d2	; key, source
	move.l	d0,d3
.s2:	tst.l	d3
	beq	.s3
	cmp.l	-8(a0,d3.l*8),d1
	bhs	.s3
	move.l	-8(a0,d3.l*8),(a0,d3.l*8)
	move.l	-4(a0,d3.l*8),4(a0,d3.l*8)
	subq.l	#1,d3
	bra	.s2
.s3:	movem.l	d1-d2,(a0,d3.l*8)
	addq.l	#1,d0
	bra	.s1
.sd:	movem.l	(sp)+,d0-d4/a0-a3
	rts

; ---------------------------------------------------------------- data
	cnop	0,4
ff_data:	dc.l	0		; text to write
ff_len:		dc.l	0
ff_bmblk:	dc.l	0		; bitmap block
ff_hdr:		dc.l	0		; the session's header block (0: none yet)
ff_hash:	dc.l	0
ff_next:	dc.l	0		; allocation cursor
ff_wn:		dc.l	0
ff_did:		ds.l	3		; creation date of the disk the session writes to
ff_dt:		ds.l	3		; the date written
ff_nn:		dc.w	0		; the session's file number (0: none yet)
ff_newnn:	dc.w	0
ff_maxnn:	dc.w	0
ff_tc:		dc.w	-1		; cached track (-1: none)
ff_ok:		dc.w	0		; its sectors read
ff_errtrk:	dc.w	0		; track of the last access (error reports)
ff_ours:	dc.b	0
ff_dirty:	dc.b	0
ff_name:	ds.b	14		; BCPL name of the file written
	cnop	0,4
ff_list:	ds.l	72		; its data blocks
ff_old:		ds.l	72		; the data blocks it had
ff_wl:		ds.l	2*73		; step 2 writes
