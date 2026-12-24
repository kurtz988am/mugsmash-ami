; Mug Smashers Amiga - M6-5's loads (the product profile: tools/build/m2.py --bank 1; docs/m6-design.md 1.19-1.21).
; The bank's control block, tables and buffers in fast RAM after the front end's block (the bootblock asks for
; FAST_ALLOC = FAST_BLOCK + BANK_FAST + $1000: m2.py); tl.s's track buffers (TL_RAW, TL_TRK: hal.s) in the
; renderer's tile cache, dead during a load (SM_ALL and the caches flushed after it); bank_boot fills unit A from
; disk 1 in DF0 before r_init (bank.s, overlapped: BK_OVERLAP, TL_YIELD). Its figures go into the store
; directory's extension (chip RAM, MAP_STORE_DIR + 44: lines in all, 'LDA ', lines reading, unpacking, packing;
; a failure: the code, 'LDE!', COLOR00 red and a halt). Next (part 3): the unit changes at the load points, the
; frozen frame with LOADING and the disk prompts.

BA_BK		= $0			; the control block
BA_TAB		= $200			; the block table (BA_NBMAX longs)
BA_LEN		= $E200			; the length table
BA_PAGES	= $11A00			; the page tables and pages (40 KB)
BA_DIR		= $1BA00		; the unit's directory, unpacked (48 KB)
BA_FL		= $27A00		; the two file lists
BA_PK		= $28200		; the packed buffers (60 KB each: the largest packed file 60,200 B; 52 KB before
					; session 30, deferred 247: files over it ran into the next buffer / the fast bank;
					; diskset.py PKMAX checks every file)
BA_PK2		= $37200
BA_FBANK	= $46200		; the fast bank (192 KB: 96 + 64 for the player objects, deferred 243, session 29; + 32 for
					; the stages' whole objects and fonts, deferred 253, session 30)
BA_FBSZ		= $30000+SND_TOP	; + S3's top (deferred 239: the sound area's third piece; m2.py SND_TOP)
BA_WSTK		= BA_FBANK+BA_FBSZ+$2000	; the worker's stack top (8 KB under it)
BA_LSTK		= BA_WSTK+$2600	; ld_change's own stack top (9.5 KB under it: Shrinkler's 3 KB of contexts, a caller's
					; VERTB frame; session 28: 1 KB of R_VARS overflowed)
BA_PST		= BA_LSTK		; the sound player's state (snd.s, SND_PSZ bytes; deferred 239: a bank build's resident
					; part leaves too little past its end, where the PFDATA class follows)
BA_END		= BA_PST+$C00		; m2.py BANK_FAST
	ifd	SND_SET
	ifgt	SND_PSZ-$C00
	fail	"load.s: the player's state passes BA_PST's $C00"
	endc
	endc
; the raw buffer (a file unpacked) in the renderer's chip caches, dead during a load (decision 76, session 28 part 4):
; after tl.s's buffers (MAP_TCACHE+0..$5FFF) and the band's LD_BUF (+$7000..+$7B3F), to OCACHE's end; diskset.py's
; MAXRAW caps a file's raw bytes. ld_change empties the tile and composed caches after the fill.
LD_RAW		= MAP_TCACHE+$8000
LD_RAWMAX	= 196608
	ifgt	LD_RAW+LD_RAWMAX-(MAP_OCACHE+MAP_OCACHE_SIZE)
	fail	"load.s: the raw buffer passes MAP_OCACHE's end"
	endc
BA_NBMAX	= $3800			; S6 12,686 blocks with the player objects (session 29; $3000 before)
	ifne	BA_END-BANK_FAST
	fail	"load.s: BA_END is not m2.py's BANK_FAST"
	endc
	ifgt	BK_SIZE-BA_TAB
	fail	"load.s: the control block passes BA_TAB"
	endc

; bank_boot: unit A's bank from disk 1 in DF0 (hal_boot, after the unpacking, before r_init). All registers kept.
bank_boot:
	bsr	ca_init			; deferred 244: the file cache
	movem.l	d0-d7/a0-a6,-(sp)
	move.w	#ER_BOOT,d0		; session 30: the boot's own screen (the band's buffer alone): LOADING, the bar
	bsr	er_on
	moveq	#0,d0			; bar1: LOADING, the bar's weights
	bsr	ld_t0
	lea	ld_eboot(pc),a0
	clr.w	(a0)
.again:	move.l	STATUS+ST_FBASE,d0
	beq	.nofast
	sub.l	#FAST_HAL,d0
	add.l	#FAST_BLOCK,d0
	move.l	d0,a1			; the bank area
	move.l	a1,a5			; the control block
	lea	ld_bk(pc),a0
	move.l	a5,(a0)
	move.l	a5,a0
	move.w	#BA_TAB/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	BK_SEGS(a5),a0		; S4, S1 past the store directory's header, S2, S3, the fast bank
	move.l	#MAP_S4,(a0)+
	move.l	#MAP_S4_SIZE,(a0)+
	move.l	#MAP_STORE_DIR+64,(a0)+
	move.l	#MAP_S1_SIZE-64,(a0)+
	move.l	#MAP_S2,(a0)+
	move.l	#MAP_S2_SIZE,(a0)+
	move.l	#MAP_S3,(a0)+
	move.l	#MAP_S3_SIZE-SND_TOP,(a0)+	; its top: the sound area (deferred 239)
	lea	BA_FBANK(a1),a2
	move.l	a2,(a0)+
	move.l	#BA_FBSZ,(a0)
	lea	BA_TAB(a1),a0
	move.l	a0,BK_TAB(a5)
	lea	BA_LEN(a1),a0
	move.l	a0,BK_LEN(a5)
	lea	BA_PAGES(a1),a0
	move.l	a0,BK_PAGES(a5)
	lea	BA_DIR(a1),a0
	move.l	a0,BK_PGEND(a5)
	move.l	a0,BK_DIR(a5)
	lea	BA_FL(a1),a0
	move.l	a0,BK_FL(a5)
	lea	BA_PK(a1),a0
	move.l	a0,BK_PK(a5)
	lea	BA_PK2(a1),a0
	move.l	a0,BK_PK2(a5)
	move.l	#LD_RAW,BK_RAW(a5)	; chip RAM (decision 76)
	lea	BA_WSTK(a1),a0
	move.l	a0,BK_WSTK(a5)
	move.l	#MAP_STORE_DIR,BK_SD(a5)
	move.l	#MAP_BLANK,BK_BLANK(a5)
	move.w	#BA_NBMAX,BK_NBMAX(a5)
	bsr	bk_tod
	move.l	d0,d6
	moveq	#0,d0
	bsr	tl_mount		; DF0: the set's disk 1
	bne	.rerr
	ifd	LD_EFAULT
	lea	ld_eboot(pc),a0		; test builds: the first LD_EFAULT tries fail
	cmp.w	#LD_EFAULT,(a0)
	bhs.s	.nef
	moveq	#2,d0			; TE_READ
	bra	.rerr
.nef:
	endc
	cmp.l	#BK_SET,d1
	bne.s	.fset
	cmp.w	#1,d2
	bne.s	.fset
	ifd	SN_OVL
	move.l	sp,a0			; deferred 240: A's SND_A.DAT first, its files then in the fill's pipeline; the fill
	lea	BA_LSTK-BA_BK(a5),sp	; on the loader's stack too (the sound area's second piece lies 1 KB under the boot
	move.l	a0,-(sp)		; stack; the items land there while the reader runs)
	moveq	#0,d0
	bsr	sn_load
	bne.s	.snx
	ifd	LD_TSN
	lea	ld_tsn(pc),a0
	move.l	#$ff,(a0)		; unit A, the boot ($FF)
	endc
	move.l	#BK_U_A,d0
	moveq	#0,d1			; a fresh fill
	bsr	bk_fill
.snx:	move.l	(sp),sp			; (movea: the flags stay)
	bne	.rerr
	ifd	LD_TSN
	bsr	ld_tsf
	endc
	else
	move.l	#BK_U_A,d0
	moveq	#0,d1			; a fresh fill
	ifd	LD_TSN
	lea	ld_tsn(pc),a0
	move.l	#$ff,(a0)		; unit A, the boot ($FF)
	endc
	bsr	bk_fill
	bne	.rerr
	ifd	LD_TSN
	bsr	ld_tsf
	endc
	endc
	ifd	SND_SET
	ifnd	SN_OVL
	move.l	sp,a0			; deferred 239: A's sound set, on the loader's stack (the area's second piece
	lea	BA_LSTK-BA_BK(a5),sp	; lies 1 KB under the boot stack; Shrinkler's contexts take 3 KB)
	move.l	a0,-(sp)
	moveq	#0,d0
	bsr	sn_load
	move.l	(sp),sp			; (movea: the flags stay sn_load's)
	bne	.rerr
	endc
	endc
	ifd	LD_TSN
	bsr	ld_tss
	endc
	bsr	tl_stop
	move.l	#'LDA ',d1
	bsr	ld_rec
	moveq	#0,d0
	bsr	ca_mark
	lea	ld_unit(pc),a0
	clr.w	(a0)			; unit A in the bank
	ifd	ER_TEST
	illegal				; test builds: the crash screen (er_crash)
	endc
	bsr	er_off
	movem.l	(sp)+,d0-d7/a0-a6
	rts
.fset:	bsr	tl_stop			; another disk in DF0 (session 30): PLEASE INSERT DISK 1, then the next disk change
	bsr	er_pcl			; session 35: on the classic band, not over the picture
	lea	ld_t_ins(pc),a0
	move.b	#'1',19(a0)
	bsr	ld_text
	bsr	ld_wchg
	bra.s	.rld
.rerr:	move.l	d0,d7			; a read error (session 30; a red halt before): posted, shown with its codes,
	bsr	tl_stop			; tried again at once LD_AUTO times (1 s apart), then after each disk change
	lea	MAP_STORE_DIR+44,a0
	move.l	d7,(a0)+
	move.l	#'LDE!',(a0)
	move.l	d7,d0
	ifnd	WHD
	ifnd	LD_INSOFF
	bsr	ld_out			; deferred 230 (b) (session 38): DF0 empty or its disk taken out: PLEASE INSERT DISK 1
	beq	.fset			; at once (the wrong disk's prompt and wait), not the read-error text
	endc
	endc
	moveq	#1,d1
	bsr	er_load
	lea	ld_eboot(pc),a0
	addq.w	#1,(a0)
	cmp.w	#LD_AUTO,(a0)
	bhi.s	.rchg
	move.l	#1000,d0
	bsr	tl_ms
	bra.s	.rld
.rchg:	bsr	ld_wchg
.rld:	moveq	#0,d0			; the bar emptied, LOADING again (the codes stay: a retry happened)
	bsr	ld_t0
	bra	.again
.nofast:
	moveq	#-2,d0			; no fast block (the bootblock's gate stops before): red, as before
	move.l	d0,d7
	lea	MAP_STORE_DIR+44,a0
	move.l	d7,(a0)+
	move.l	#'LDE!',(a0)
	move.w	#$0180,$dff096		; er_on's copper off
	move.w	#$0200,$dff100		; BPLCON0: no planes
.h:	move.w	#$0f00,$dff180
	bra.s	.h

; ld_change: d0.w = a unit (0 A, 1-7 S1-S7, 8 E): the bank changed to it with keep (decision 73), from its disk
; found in DF0 or DF1 (L2, decision 46). The game is stopped meanwhile (interrupts masked, Paula's DMA off): the frozen
; last frame stays shown (decision 75; the overlay with LOADING, the bar and the prompts: next). The disk wanted, a
; read error and each change's figures are posted at MAP_STORE_DIR + 44 (chip): 'LDW ' disk, 'LDR ' code, 'LDC' +
; unit with the lines in all, reading, unpacking, packing. A read error waits for a disk change, then tries again (a
; fresh fill). SM_ALL after the fill. All registers kept.
; fx2 (2026-12-13, run 26's line F at gfx_decode): a tick-end planning SUSPENDED (r_main.s r_yield, RV_SUSP) is first
; completed here, against the bank it began with. Resumed after the fill (the next r_tickend), an unpack under way
; (gfx_unzx0) went on in the new unit's bytes at the old stream address and overran gfx_tbuf (494 bytes: the code after
; it). Completed as r_vertb's long-tick path does (r_resume d0 = 1: RV_PACT stays 0, not suspended again; interrupts as
; in the planning); its render stays pending (RS_RUN), the next r_tickend starts its chain. The test with interrupts
; masked (r_vertb's long-tick path cannot complete it between the test and the resume; $2300 masks VERTB too).
; r_resume itself reads a5 only (r_now: its own CUSTOM); the planning comes back at $2300 with its own a4-a6 and
; d0-d7/a0-a3 as at the call.
ld_change:
	movem.l	d0-d7/a0-a6,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	ifd	LD_SUSPLOG
	move.w	d0,d7
	bsr	ld_susp			; fx1 (measuring): a change entered with the planning suspended (fx2: before the fix)
	endc
	lea	MAP_R_VARS,a5
	tst.w	RV_SUSP(a5)
	beq.s	.nsp
	ifd	C1_S4
.rs:	bsr	r_c1z			; C1 S4 (dk1): a planning parked in r_c1b: its chain's end first
	endc
	move.w	#$2300,sr		; r_resume's level (the tick end's)
	moveq	#1,d0			; to completion
	bsr	r_resume
	or.w	#$0700,sr
	ifd	C1_S4
	tst.w	RV_SUSP(a5)		; C1 S4 (dk1): parked (again) in r_c1b (only it parks a d0 = 1 resume): once more
	ifd	LD_SUSPLOG
	beq.s	.c1d
	lea	ld_c1lg+4(pc),a0	; (measuring) the extra resumes
	addq.w	#1,(a0)
	bra.s	.rs
.c1d:
	else
	bne.s	.rs
	endc
	endc
	move.l	2(sp),d0		; the unit: the entry's d0, under the saved SR
.nsp:
	move.w	$dff01c,-(sp)		; INTENAR
	move.w	#$7fff,$dff09a
	move.w	#$000f,$dff096		; Paula's DMA off (the unit's sound: part 3)
	move.l	ld_bk(pc),a5
	move.l	sp,a0
	lea	BA_LSTK-BA_BK(a5),sp	; the loader's stack (BA_LSTK)
	move.l	a0,-(sp)		; the caller's
	move.w	d0,d7
	ifd	KEEP_UNITS
	bsr	bk_tod			; fk1: a kept unit (ka_save) copied back: no band, no drive, no fill; 'LDK' + unit
	move.l	d0,d6			; with the copy's lines (BK_L*: the kept fill's), then the tail as after a fill
	move.w	d7,d0
	moveq	#-1,d2			; fk3: every entry (ka_load's dbf)
	bsr	ka_load
	bne.s	.kn
	move.l	#'LDK'<<8,d1
	bra	.kr
.kn:
	endc
	ifd	LD_TSN
	lea	ld_tsn(pc),a0
	move.w	d7,(a0)+
	lea	ca_v+16(pc),a1
	clr.w	(a0)
	move.b	(a1,d7.w),1(a0)		; whole in the cache at the start
	endc
	bsr	ld_band_on
	lea	ld_eboot(pc),a0		; session 30: this load's errors (LD_AUTO tries at once)
	clr.w	(a0)
	move.w	d7,d0			; bar1: LOADING or UNPACKING (the unit whole in the file cache), the bar's weights
	bsr	ld_t0
	bsr	bk_tod
	move.l	d0,d6
	lea	ld_disk(pc),a0
	moveq	#0,d5
	move.b	(a0,d7.w),d5
.try:	lea	ca_v+16(pc),a0
	tst.b	(a0,d7.w)
	bne.s	.cch			; every file in the cache (deferred 244): no drive, no prompt
	bsr	ld_find
.cch:
	ifd	SN_OVL
	move.w	d7,d0			; deferred 240: SND_<u>.DAT first; its files then read and unpacked after the bank's
	bsr	sn_load			; in bk_ovl's pipeline
	bne.s	.er
	endc
	lea	ld_ids(pc),a0
	move.l	(a0,d7.w*4),d0
	moveq	#1,d1			; keep
	bsr	bk_fill
	bne.s	.er
	ifd	LD_TSN
	bsr	ld_tsf
	endc
	ifd	SND_SET
	ifd	SN_OVL
	bra.s	.ok
	else
	move.w	d7,d0
	bsr	sn_load			; deferred 239: the unit's sound set
	beq.s	.ok
	endc
	else
	bra.s	.ok
	endc
.er:	lea	ca_v+16(pc),a1
	clr.b	(a1,d7.w)		; not whole any more: the drive again
	lea	MAP_STORE_DIR+44,a0	; a read error: posted; the next disk change, then again
	move.l	d0,(a0)+
	move.l	#'LDR ',(a0)
	ifnd	WHD
	ifnd	LD_INSOFF
	bsr	ld_out			; deferred 230 (c) (session 38): the disk taken out: PLEASE INSERT DISK n at once, not
	beq	.eins			; the read-error text for about 3 s (--define LD_INSOFF: the old code)
	endc
	endc
	move.w	d5,d1			; session 30: DISK n READ ERROR with the codes (er_load); tried again at once
	bsr	er_load			; LD_AUTO times (1 s apart, the motor off), then after the next disk change
	bsr	tl_stop
	lea	ld_eboot(pc),a0
	addq.w	#1,(a0)
	cmp.w	#LD_AUTO,(a0)
	bhi.s	.wc
	move.l	#1000,d0
	bsr	tl_ms
	move.w	d7,d0			; (not whole any more: LOADING)
	bsr	ld_t0
	bra	.try
.wc:	move.l	#500,d0
	bsr	tl_ms
	move.w	BK_DRIVE(a5),d0
	bsr	tl_mount
	beq.s	.wc
	bra	.try			; (session 38: unsized, .eins's test above put .try past a short branch's reach)
.ok:
	ifd	LD_TSN
	bsr	ld_tss
	endc
	bsr	tl_stop
	bsr	ld_band_off
	move.l	#'LDC'<<8,d1
	ifd	KEEP_UNITS
.kr:
	endc
	move.b	d7,d1
	bsr	ld_rec
	move.w	d7,d0
	bsr	ca_mark
	lea	ld_unit(pc),a0
	move.w	d7,(a0)
	ifd	KA_SNDT
	lea	ka_snd(pc),a0		; hw26 Q1: the live sound set is the new unit's own (a kept unit's restore or the
	st	(a0)			; load wrote it)
	ifd	KA_ATT
	lea	ka_att(pc),a0		; a held attract song dropped
	st	(a0)
	endc
	endc
	st	MKB+SM_ALL		; the SM_ALL rule (docs/perf2.md 7.4)
	ifd	R3C_TAIL
	clr.l	FASTC_VSHADOW		; pal11: R3c's PM_MAGIC: its mask cache is keyed by block index (al_r3i again)
	endc
	ifd	R3C_FAST
	clr.l	R3C_PMG			; hw26 C1: R3C_FAST the same (the routines in the resident); lv2: PM's head in fast
	endc
	ifd	SND_SET
	bsr	snd_reset		; deferred 239: the player restarts on the unit's set (snd.s)
	endc
	move.l	a6,-(sp)
	lea	SPR_DATA,a6		; the tile cache emptied: the loader's buffers lie in it (spr.s spr_tc_reset)
	bsr	spr_tc_reset
	bsr	spr_oc_reset		; the raw buffer covers the composed cache's ring too
	move.l	(sp)+,a6
	move.l	(sp),sp			; the caller's stack again
	tst.b	$bfdd00			; CIA-B's ICR: flags raised meanwhile dropped
	; deferred 273 (session 32): every request but the renderer's wake-up (bit 0, r_main.s R_WAKE_BIT). A chain that ended
	; during the change raised it with interrupts off; r_wake takes it once INTENA is back (RV_CEID = its done id). Cleared
	; with the rest ($7fff until then), a planning started beside that chain (C1 S5: r_echk, r_c1e) waited for its end for
	; ever: no render completed any more and the next change hung in r_c1z. (r_strobe clears a stale bit before a round.)
	move.w	#$7ffe,$dff09c
	move.w	#$7ffe,$dff09c
	move.w	(sp)+,d0
	or.w	#$8000,d0
	move.w	d0,$dff09a		; INTENA as it was
	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d7/a0-a6
	rts
	ifnd	WHD
	ifnd	LD_INSOFF
.eins:	bsr	tl_stop			; deferred 230 (c): the bar emptied (LOADING), the prompt over it at once; ld_find
	move.w	d7,d0			; scans DF0 / DF1 as after any prompt (LOADING again when it finds the disk; the
	bsr	ld_t0			; error not counted against LD_AUTO)
	lea	ld_t_ins(pc),a0
	move.b	d5,d0
	add.b	#'0',d0
	move.b	d0,19(a0)
	bsr	ld_text
	bra	.try
	endc
	endc

; ld_rec (bar2): a load's figures at MAP_STORE_DIR + 44: the lines since d6 (bk_tod), the tag d1.l, BK_LREAD, BK_LUNP,
; BK_LPACK (a5 = the control block). d0 / a0 trashed.
ld_rec:	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	lea	MAP_STORE_DIR+44,a0
	move.l	d0,(a0)+
	move.l	d1,(a0)+
	move.l	BK_LREAD(a5),(a0)+
	move.l	BK_LUNP(a5),(a0)+
	move.l	BK_LPACK(a5),(a0)
	rts

; ld_find: d5.w = a disk of the set: mounted in DF0 or DF1 (BK_DRIVE; d0 = 0); while neither holds it, 'LDW ' and
; the disk are posted and the drives tried every 0.5 s. a5 = the control block; d1-d4 / a0 kept.
; ------------------------------------------------------------------ the file cache (deferred 244, stage 1, session 30)
; The bootblock's second fast block (boot.s FAST_CACHE: the largest left after FAST_ALLOC, less 64 KB for the OS;
; BOOT_CBASE / BOOT_CSIZE): every file read is kept there packed, as read, while it fits (no eviction); its first
; CA_TABB bytes are the table (CA_MAXF x id.l, place.l, bytes.l). A unit filled while no file has been refused is
; marked whole (ca_mark): its next change takes every file from the cache and skips ld_find (no drive, no prompt).
; No block or under CA_MIN (a chip build; a fast block left too small): everything as before. No read-ahead.
	ifd	SND_SET
; sn_load (deferred 239, tools/sound/sndlay.py): d0.w = a unit: its sound set into the sound area (bankfill.py
; snd_pieces; SND_SET = the first piece). SND_<u>.DAT unpacked at LD_RAW: its placed tables copied to SND_SET, its item
; list read in place; each listed file unpacked at LD_RAW+SN_TABMAX, its items copied to SND_SET + their offsets, the
; byte deltas undone (bit 31 of an item's bytes). The caller: a5 = the bank's control block, the loader's stack
; (Shrinkler's contexts; the area's second piece lies 1 KB under the boot stack), Paula stopped; snd_reset after.
; Out: d0 = 0 or a TE_* code, flags set; d1-d7 / a0-a6 kept.
SN_TABMAX	= $4000			; sndlay.py TABMAX
	ifd	SN_OVL
; deferred 240 (SN_OVL, session 37): sn_load runs before bk_fill and reads SND_<u>.DAT only, unpacked at SN_DAT; its
; tables copied, the bar's sound total set; bk_ovl appends its item files to the fill's new files (the reader reads them
; while the worker still unpacks the bank's last files), the worker unpacks each into BK_RAW and sn_items copies its
; items. SN_DAT: the region SPRD's chip address range past the raw buffer, unused in the fast profile (SPR_DATA in fast
; RAM) and dead during a load like the raw buffer; COP_PAL_A follows.
SN_DAT		= LD_RAW+LD_RAWMAX
	ifnd	FASTC_SPRD
	fail	"load.s: SN_DAT needs the fast profile's SPR_DATA in fast RAM (FASTC_SPRD)"
	endc
	ifgt	SN_DAT+SN_TABMAX-MAP_COP_PAL_A
	fail	"load.s: SN_DAT passes MAP_COP_PAL_A"
	endc
	endc
sn_load:
	movem.l	d1-d7/a0-a4,-(sp)
	lea	sn_ids(pc),a0
	move.l	(a0,d0.w*4),d1
	ifd	SN_OVL
	lea	SN_DAT,a1
	bsr	bk_get
	bne	.x
	lea	SN_DAT,a3
	else
	lea	LD_RAW,a1
	bsr	bk_get
	bne	.x
	lea	LD_RAW,a3
	endc
	move.l	20(a3),d3		; the tables' bytes (setbuild's header)
	lea	SND_SET,a1
	move.l	a3,a0
	move.l	d3,d2
	bra.s	.te
.tl:	move.b	(a0)+,(a1)+
.te:	subq.l	#1,d2
	bpl.s	.tl
	add.l	d3,a3			; the item list
	move.w	(a3)+,d4		; files
	move.l	a3,a0			; bar1: the items' bytes in all, the bar's sound part (bit 31, the delta
	moveq	#0,d6			; flag, cleared after the sum)
	move.w	d4,d2
	bra.s	.se
.sf:	addq.l	#4,a0
	move.w	(a0)+,d5
	bra.s	.si
.sl:	add.l	8(a0),d6
	lea	12(a0),a0
.si:	dbf	d5,.sl
.se:	dbf	d2,.sf
	bclr	#31,d6
	lea	ld_bst(pc),a0
	move.l	d6,(a0)+
	ifd	SN_OVL
	clr.l	(a0)			; ld_bsd (sn_items adds each item's bytes)
	else
	clr.l	(a0)+			; ld_bsd
	addq.l	#4,a0
	lea	ld_bcbk(pc),a1
	move.l	a1,(a0)			; ld_bcb: bk_get's callback on
	lea	ld_bsd(pc),a2		; bar2: the items' bytes done (a file's raw bytes = its items': diskset)
	bra.s	.fe
.fl:	move.l	(a3)+,d1		; a file's id
	move.w	(a3)+,d5		; its items
	lea	ld_bnx(pc),a0		; bar1: the callback's first call updates
	clr.l	(a0)
	tst.w	d4
	bne.s	.nl
	lea	ld_bph(pc),a0		; the last file armed: UNPACKING at its first callback (0 -> 1; $FF stays)
	bset	#0,(a0)
.nl:	lea	LD_RAW+SN_TABMAX,a1
	bsr	bk_get
	bne.s	.x
	bra.s	.ie
.il:	lea	SND_SET,a1
	add.l	(a3)+,a1		; the destination
	lea	LD_RAW+SN_TABMAX,a0
	add.l	(a3)+,a0		; the source
	move.l	(a3)+,d2		; bytes; bit 31: delta coded
	bclr	#31,d2
	sne	d6
	add.l	d2,(a2)			; bar2: ld_bsd (bk_get's d1 was Shrinkler's last number, not the bytes)
	tst.b	d6
	bne.s	.dd
	bra.s	.ce
.cp:	move.b	(a0)+,(a1)+
.ce:	subq.l	#1,d2
	bpl.s	.cp
	bra.s	.ie
.dd:	moveq	#0,d6			; the running sum: the first byte as is
	bra.s	.de
.dp:	add.b	(a0)+,d6
	move.b	d6,(a1)+
.de:	subq.l	#1,d2
	bpl.s	.dp
.ie:	dbf	d5,.il
.fe:	dbf	d4,.fl
	move.l	ld_bst(pc),d0		; bar1: the bar full
	bsr	ld_bsn
	endc
	moveq	#0,d0
.x:
	ifnd	SN_OVL
	lea	ld_bcb(pc),a0		; bar1: bk_get's callback off
	clr.l	(a0)
	endc
	movem.l	(sp)+,d1-d7/a0-a4
	tst.l	d0
	rts
	ifd	SN_OVL
; sn_items (deferred 240, SN_OVL): bank.s bk_tiles for a sound entry of bk_ovl's list (the fill's worker): a2 = the
; entry (BKF_BM its item records at SN_DAT, BKF_N its items), the file unpacked at BK_RAW(a5). Its items copied (or
; delta-summed) into the sound area, the bar's sound part. Out: d0 = 0, flags set; the other registers kept.
sn_items:
	movem.l	d1-d6/a0-a3,-(sp)
	move.l	BKF_BM(a2),a3
	move.w	BKF_N(a2),d5
	lea	ld_bsd(pc),a2
	bra.s	.ie
.il:	lea	SND_SET,a1
	add.l	(a3)+,a1		; the destination
	move.l	BK_RAW(a5),a0
	add.l	(a3)+,a0		; the source
	move.l	(a3)+,d2		; bytes; bit 31: delta coded
	bclr	#31,d2
	sne	d6
	add.l	d2,(a2)			; bar1: ld_bsd
	tst.b	d6
	bne.s	.dd
	bra.s	.ce
.cp:	move.b	(a0)+,(a1)+
.ce:	subq.l	#1,d2
	bpl.s	.cp
	bra.s	.ie
.dd:	moveq	#0,d6			; the running sum: the first byte as is
	bra.s	.de
.dp:	add.b	(a0)+,d6
	move.b	d6,(a1)+
.de:	subq.l	#1,d2
	bpl.s	.dp
.ie:	dbf	d5,.il
	move.l	(a2),d0			; bar1: the sound part
	bsr	ld_bsn
	movem.l	(sp)+,d1-d6/a0-a3
	moveq	#0,d0
	rts
	endc
sn_ids:	dc.l	SN_U_A,SN_U_S1,SN_U_S2,SN_U_S3,SN_U_S4,SN_U_S5,SN_U_S6,SN_U_S7,SN_U_E
sn_w2:	dc.b	118,131,136,132,109,107,60,47,16	; bar1: each unit's sound set, raw KB / 2 (pset_p54; h17a 2026-12-13: today's files the same; m30/h17/sndw17.py)
	even
	endc
CA_MAXF		= 160
CA_TABB		= CA_MAXF*12
CA_MIN		= $10000
PF_TECMAX	= 2048			; lift6: the largest TE cache (sets; 336 KB)
CA_SET		= 2400*1024		; lift6: the file cache's need, the whole set's files packed (pset_c31: 2,388,131 B)
CA_RTRY		= 2			; session 30: a failed file read again this many times (its tracks read again)
	ifd	KEEP_UNITS
KA_NU		= 9			; fk1: the kept units' slots (ld_ids)
	endc
ca_init:				; bank_boot, once: the bootblock's block taken
	movem.l	d0-d3/a0-a1,-(sp)
	lea	ca_v(pc),a0
	ifd	KEEP_UNITS
	moveq	#(32+12)/4-1,d0		; fk1: ka_v too
	else
	moveq	#7,d0
	endc
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	ca_v(pc),a0
	move.l	ca_bt(pc),d0		; boot.s BOOT_CBASE, kept by fast_boot (hal.s): the image unpacks over $170
	beq.s	.x
	move.l	ca_bt+4(pc),d1		; BOOT_CSIZE
	cmp.l	#CA_MIN,d1
	blo.s	.x
	add.l	d0,d1
	bcs.s	.x			; (no 24-bit check: a 24-bit CPU's exec lists no fast range above 16 MB)
	lea	STATUS+ST_FMEM_N,a1	; inside one fast range exec listed (fast_boot's test; a bootblock without
	move.w	(a1),d2			; FAST_CACHE leaves Kickstart's vectors at $170: ROM addresses)
	addq.l	#ST_FMEM_R-ST_FMEM_N,a1
	bra.s	.rn
.rl:	cmp.l	(a1)+,d0		; lower <= the block
	blo.s	.rs
	cmp.l	(a1),d1			; its end <= upper
	bls.s	.ok
.rs:	addq.l	#4,a1
.rn:	dbf	d2,.rl
	bra.s	.x
.ok:
	ifd	PF_TEC			; lift6 (deferred 255, option B): a larger TE cache (pf.s pf_init) from the block's start
	move.l	#PF_TECMAX,d2		; when the rest still holds the whole set (CA_SET): 2,048, 1,024 or 512 sets
.tt:	move.l	d2,d3
	mulu.w	#4+MAP_TE_SIZE,d3
	add.l	#CA_SET,d3
	add.l	d0,d3
	bcs.s	.tn
	cmp.l	d1,d3
	bls.s	.ty
.tn:	lsr.l	#1,d2
	cmp.w	#PF_TEC,d2
	bhi.s	.tt
	bra.s	.t0
.ty:	lea	ca_tec(pc),a1
	move.l	d0,(a1)+		; its base
	move.l	d2,(a1)			; its sets
	mulu.w	#4+MAP_TE_SIZE,d2
	add.l	d2,d0			; the file cache after it
.t0:
	endc
	ifd	KEEP_UNITS
	bsr	ka_init			; fk1: the kept units' area above the file cache (d1: the cache's end)
	endc
	move.l	d0,(a0)			; +0 the table (0: no cache)
	move.l	d1,4(a0)		; +4 the end
	add.l	#CA_TABB,d0
	move.l	d0,8(a0)		; +8 the first free byte
.x:	movem.l	(sp)+,d0-d3/a0-a1
	rts
; ca_file: d0.w = the drive, d1.l = a file id, a0 = the destination (even): the file from the cache, else tl_find +
; tl_file and the file kept when it fits. Out: d0 = 0 or a TE_* code (flags set), d1.l = its bytes; d2-d7 / a0-a6 kept.
ca_file:
	movem.l	d2-d4/a0-a3,-(sp)
	lea	ca_v(pc),a2
	move.l	(a2),d2
	beq.s	.rd
	move.l	d2,a3
	move.w	12(a2),d3
	bra.s	.le
.lf:	cmp.l	(a3),d1
	beq	.hit			; (session 30: past the retries)
	lea	12(a3),a3
.le:	dbf	d3,.lf
.rd:	move.l	d1,d2			; the id
	move.w	d0,d4			; the drive
	lea	ca_lid(pc),a1		; session 30: the id shown if it fails (er_load)
	move.l	d1,(a1)
	bsr	tl_find
	bne	.x
	move.w	d1,-(sp)		; its index
	moveq	#CA_RTRY,d3		; session 30: a failed read again, its tracks read again (the decoded track dropped)
.rf:	move.w	d4,d0
	move.w	(sp),d1
	bsr	tl_file
	beq.s	.rok
	cmp.w	#TE_NODISK,d0
	beq.s	.rno
	cmp.w	#TE_CHANGED,d0
	beq.s	.rno
	cmp.w	#TE_NOTMNT,d0
	beq.s	.rno
	move.w	#-1,tl_ckey
	dbf	d3,.rf
.rno:	addq.l	#2,sp
	tst.l	d0
	bra	.x
.rok:	addq.l	#2,sp
	tst.l	(a2)
	beq.s	.ok			; no cache
	cmp.w	#CA_MAXF,12(a2)
	bhs.s	.ref
	move.l	d1,d3
	addq.l	#3,d3
	and.l	#-4,d3
	move.l	8(a2),a1
	move.l	a1,d4
	add.l	d3,d4
	cmp.l	4(a2),d4
	bhi.s	.ref
	move.l	d4,8(a2)
	move.w	12(a2),d4
	addq.w	#1,12(a2)
	mulu.w	#12,d4
	move.l	(a2),a3
	add.l	d4,a3
	move.l	d2,(a3)+
	move.l	a1,(a3)+
	move.l	d1,(a3)
	move.l	a0,a3
	lsr.l	#2,d3
	bra.s	.ce
.cl:	move.l	(a3)+,(a1)+
.ce:	subq.l	#1,d3
	bpl.s	.cl
	bra.s	.ok
.ref:	move.w	#1,14(a2)		; a file refused: no unit marked whole from now on
	bra.s	.ok
.hit:	move.l	8(a3),d1
	move.l	4(a3),a1
	move.l	d1,d3
	addq.l	#3,d3
	lsr.l	#2,d3
	bra.s	.he
.hl:	move.l	(a1)+,(a0)+
.he:	subq.l	#1,d3
	bpl.s	.hl
.ok:	moveq	#0,d0
.x:	movem.l	(sp)+,d2-d4/a0-a3
	tst.l	d0
	rts
	ifd	KEEP_UNITS
; ---------------------------------------------------------------- kept units (fk1: f1's design 2.1-2.4, K1 + K2)
; Above the file cache in the bootblock's block (ca_init: ka_v; none on the 1 MB minimum): a unit's first completed
; fill (ca_mark: bank_boot, ld_change) is copied there whole as entries (address.l, bytes.l, the bytes) ended by an
; address 0 (ka_save: first come, no eviction, the slot written last); a later change to it copies them back (ka_load,
; ld_change) instead of read + unpack + fill. Every place is fixed in a boot: no relocation.
	ifne	SND_SET-(FASTC_HAL+64)
	fail	"load.s: SND_SET is not the HAL's chip copy + 64 (bankfill.py snd_pieces)"
	endc
; ka_init (ca_init): d0 = the file cache's table, d1 = the block's end: when the block holds the cache's whole set
; (CA_SET) and more, the slots (cleared) and the area above it (ka_v), d1 = the cache's end there. d2 / d3 / a1 trashed.
ka_init:
	move.l	d0,d3
	add.l	#CA_TABB+CA_SET,d3	; the slots
	bcs.s	.x
	moveq	#KA_NU*4,d2
	add.l	d3,d2			; the first free byte
	cmp.l	d1,d2
	bhs.s	.x
	lea	ka_v(pc),a1
	move.l	d3,(a1)+		; the slots (0: no area)
	move.l	d2,(a1)+
	move.l	d1,(a1)			; the end
	move.l	d3,d1			; the file cache's end
	move.l	d3,a1
	moveq	#KA_NU-1,d2
.c:	clr.l	(a1)+
	dbf	d2,.c
.x:	rts
; ka_walk: a5 = the control block, a6 = an entry routine (a0 = a place, d1 = its bytes, a multiple of 4; it may trash
; d0 / d1 / a0): the sound area's 3 pieces FIRST (fk2: a kept image's song / effect maps at image + 8 + 32 / + 96, as
; opt_tsn asks them), the control block, the block and length tables, the pages (one range), the file lists, the
; store directory's header, the 5 segments' fills; then a0 = 0, d1 = 0. d2 trashed.
ka_walk:
	ifd	SND_SET
	lea	SND_SET,a0		; bankfill.py snd_pieces, whole
	move.l	#MAP_HAL_SIZE-64,d1
	jsr	(a6)
	lea	FASTC_PFDATA,a0		; (FASTC_*: the chip addresses, not moved)
	move.l	#MAP_BOOT_STACK-1024-FASTC_PFDATA,d1
	jsr	(a6)
	lea	MAP_S3+MAP_S3_SIZE-SND_TOP,a0
	move.l	#SND_TOP,d1
	jsr	(a6)
	endc
	move.l	a5,a0			; BA_BK .. BA_DIR whole: the control block, the tables (BA_NBMAX), the pages
	move.l	#BA_DIR-BA_BK,d1
	jsr	(a6)
	move.l	BK_FL(a5),a0
	move.l	#BA_PK-BA_FL,d1
	jsr	(a6)
	lea	MAP_STORE_DIR,a0
	moveq	#44,d1			; (+44 on: ld_rec's figures)
	jsr	(a6)
	moveq	#BK_NSEG-1,d2
.s:	move.l	BK_SEGS(a5,d2.w*8),a0
	moveq	#3,d1
	add.l	BK_FILL(a5,d2.w*4),d1
	and.b	#$fc,d1
	jsr	(a6)
	dbf	d2,.s
	sub.l	a0,a0
	moveq	#0,d1
	jmp	(a6)
; ka_put (ka_save's entry routine): (a0, d1, the d1 bytes) at a1 when they end at a2 at most, else a1 = a2 (the save
; dropped). ka_cp: d1 bytes (a multiple of 4) copied a0 -> a1. d0 / d1 trashed, a0 / a1 past the bytes.
ka_put:	move.l	a1,d0
	add.l	d1,d0
	addq.l	#8,d0
	cmp.l	a2,d0
	bls.s	.p
	move.l	a2,a1
	rts
.p:	move.l	a0,(a1)+
	move.l	d1,(a1)+
ka_cp:	lsr.l	#2,d1
	bra.s	.n
.l:	move.l	(a0)+,(a1)+
.n:	subq.l	#1,d1
	bpl.s	.l
	rts
; ka_save: d0.w = the unit just filled, a5 = the control block: its image kept when the area has the room and it is
; not kept yet. All registers kept.
ka_save:
	movem.l	d0-d3/a0-a4/a6,-(sp)
	lea	ka_v(pc),a3
	move.l	(a3)+,d1		; the slots (0: no area)
	beq.s	.x
	move.l	d1,a4
	lea	(a4,d0.w*4),a4
	tst.l	(a4)
	bne.s	.x			; kept already
	move.l	(a3)+,a1		; the first free byte
	move.l	(a3),a2			; the end
	move.l	a1,d3
	lea	ka_put(pc),a6
	bsr	ka_walk
	cmp.l	a2,a1
	bhs.s	.x			; no room: not kept
	move.l	a1,-(a3)		; the first free byte past it
	move.l	d3,(a4)			; the slot last
.x:	movem.l	(sp)+,d0-d3/a0-a4/a6
	rts
; ka_load: d0.w = a unit: kept -> its image copied back to its places, eq; else ne. d2.w = entries - 1 (fk2 K4: -1
; all; 2: the 3 sound pieces only, then ne). d0 / d1 / d2 / a0 / a1 trashed.
ka_load:
	move.l	ka_v(pc),d1
	beq.s	.n
	move.l	d1,a0
	move.l	(a0,d0.w*4),d1
	beq.s	.n
	move.l	d1,a0
.e:	move.l	(a0)+,d1		; a place (0: the end)
	beq.s	.x
	move.l	d1,a1
	move.l	(a0)+,d1
	bsr.s	ka_cp
	dbf	d2,.e
.n:	moveq	#-1,d1
.x:	rts
	ifd	KA_SNDT
; fk2 (K4): the SOUND TEST's songs from the kept units. ka_kind: d0.w = n -> d1 = kind (0 STOP, 1 SONG, 2 EFFECT,
; 3 ABSENT) by the live set's maps (SND_SET+32+n, SND_SET+65+n; $1F ABSENT), then when ABSENT the kept images in unit
; order (slot 0, A, kept first); the first holding it -> ka_fk.w = that unit (else -1). d2-d4 / a0 / a1 trashed.
ka_kind:
	lea	ka_fk(pc),a1
	st	(a1)
	moveq	#0,d1
	tst.b	d0
	beq.s	.x
	moveq	#8+32,d3
	moveq	#1,d1
	cmp.b	#$1f,d0
	bcs.s	.o
	beq.s	.a
	moveq	#8+65,d3
	moveq	#2,d1
.o:	add.w	d0,d3
	lea	SND_SET-8,a0
	cmp.b	#$ff,(a0,d3.w)
	bne.s	.x
	move.l	ka_v(pc),d2
	beq.s	.a
	move.l	d2,a0
	tst.l	(a0)
	beq.s	.a
	moveq	#0,d2
.u:	move.l	(a0)+,d4
	beq.s	.n
	move.l	d4,a1
	cmp.b	#$ff,(a1,d3.w)
	bne.s	.f
.n:	addq.b	#1,d2
	cmp.b	#KA_NU,d2
	bcs.s	.u
.a:	moveq	#3,d1
.x:	rts
.f:	lea	ka_fk(pc),a1
	move.w	d2,(a1)
	rts
; ka_tf: ka_fk >= 0 (opt_tsn found the shown song in a kept unit) -> that unit's sound pieces in. d1 trashed.
ka_tf:
	move.w	ka_fk(pc),d1
	bpl.s	ka_s1
	rts
; ka_sb: the live sound set back to ld_unit's own (ka_snd -1; copied from slot 0, A, when another was put in). ka_s1:
; d1.b = a unit (or -1): unless live already, Paula silent, its image's first 3 entries copied back, snd_reset, at
; $2700. d1 trashed.
ka_sb:
	moveq	#-1,d1
	bra.s	ka_s1
	ifd	KA_ATT
; ka_atq (hw26 Q1, the author's hybrid; snd.s snd_cap, the game's sound write): d0.w a song command ($01-$1E) in unit
; A (the attract and the start screen) that A's live set lacks and a kept unit holds (ka_kind) -> held in ka_att for
; the loop top (ka_atl), ne; else eq (queued as before). d1 / d2 / a0 / a1 trashed, d0 kept.
ka_atq:
	movem.l	d0/d3-d4,-(sp)
	moveq	#0,d1
	cmp.w	#$1e,d0
	bhi.s	.x
	tst.b	d0
	beq.s	.x
	tst.w	ld_unit(pc)
	bne.s	.x			; a stage or E: its own set only (as before)
	bsr	ka_kind
	moveq	#0,d1
	move.w	ka_fk(pc),d2
	bmi.s	.x
	lea	ka_att(pc),a0
	move.b	d2,(a0)+
	move.b	d0,(a0)
	moveq	#1,d1
.x:	movem.l	(sp)+,d0/d3-d4
	tst.l	d1
	rts
; ka_atl (hw26 Q1; ld_scene, main's loop top): a held attract song -> its unit's sound set in (ka_s1; unit 0 = A:
; ka_sb, ld_unit's own back), then the command queued (snd_put). All registers kept.
ka_atl:
	movem.l	d0-d2/a0,-(sp)
	lea	ka_att(pc),a0
	move.b	(a0),d1
	bmi.s	.x
	st	(a0)
	move.b	1(a0),d0
	tst.b	d1
	bne.s	.s
	bsr	ka_sb
	bra.s	.p
.s:	bsr	ka_s1
.p:	lea	SND_BLK,a0
	bsr	snd_put
.x:	movem.l	(sp)+,d0-d2/a0
	rts
	endc
ka_s1:
	movem.l	d0/d2/a0-a1,-(sp)
	lea	ka_snd(pc),a0
	cmp.b	(a0),d1
	beq.s	.x
	move.b	d1,(a0)
	bpl.s	.s
	moveq	#0,d1
.s:	move.w	d1,d0
	move.w	sr,-(sp)
	or.w	#$0700,sr
	bsr	snd_silence
	moveq	#2,d2
	bsr	ka_load
	bsr	snd_reset
	move.w	(sp)+,sr
.x:	movem.l	(sp)+,d0/d2/a0-a1
	rts
	endc
	endc
ca_mark:				; d0.w = a unit filled: marked whole if the cache has refused no file
	ifd	KEEP_UNITS
	bsr	ka_save			; fk1: its filled image kept (once)
	endc
	movem.l	d0/a0,-(sp)
	lea	ca_v(pc),a0
	tst.l	(a0)
	beq.s	.x
	tst.w	14(a0)
	bne.s	.x
	st	16(a0,d0.w)
.x:	movem.l	(sp)+,d0/a0
	rts
	cnop	0,4
ca_v:	dcb.b	32,0			; +0 table, +4 end, +8 free, +12 files, +14 refused, +16 a byte per unit: whole
	ifd	KEEP_UNITS
ka_v:	dc.l	0,0,0			; fk1 (ca_init): the slots (KA_NU longs; 0: no area), the first free byte, the end
	ifd	KA_SNDT
ka_fk:	dc.w	-1			; fk2 (K4): ka_kind's kept unit for the shown song (-1: none)
ka_snd:	dc.b	-1,0			; fk2 (K4): the live sound set's unit (-1: ld_unit's own)
	ifd	KA_ATT
ka_att:	dc.b	-1,0			; hw26 Q1: the held attract song's unit (-1: none) and command
	endc
	endc
	endc
ca_tec:	dc.l	0,0		; lift6: ca_init's TE cache for pf_init: base, sets (0: PF_TEC sets in the fixed area)
ca_bt:	dc.l	0,0		; fast_boot (hal.s): the bootblock's BOOT_CBASE, BOOT_CSIZE (ca_init checks them)
	ifd	WHD
whd_svc:	dc.l	0		; w234: the slave's service table ($178; fast_boot copies it with ca_bt)
tl_wdisk:	dc.w	1		; w234: the disk the loader wants (tl.s tl_mount answers it)
	endc

LD_NDRV		= 2
ld_find:
	movem.l	d1-d4/a0,-(sp)
	ifd	WHD
	move.w	d5,tl_wdisk		; w234: the wanted disk is always 'in' (tl_mount)
	endc
.scan:	moveq	#0,d4
.d:	move.w	d4,d0
	bsr	tl_mount
	bne.s	.no
	cmp.l	#BK_SET,d1
	bne.s	.no
	cmp.w	d5,d2
	bne.s	.no
	move.w	d4,BK_DRIVE(a5)
	lea	ld_t_load(pc),a0
	bsr	ld_text
	moveq	#0,d0
	movem.l	(sp)+,d1-d4/a0
	rts
.no:	bsr	tl_stop
	addq.w	#1,d4
	cmp.w	#LD_NDRV,d4
	blo.s	.d
	lea	MAP_STORE_DIR+44,a0
	moveq	#0,d0
	move.w	d5,d0
	move.l	d0,(a0)+
	move.l	#'LDW ',(a0)
	lea	ld_t_ins(pc),a0		; PLEASE INSERT DISK n
	move.b	d5,d0
	add.b	#'0',d0
	move.b	d0,19(a0)
	bsr	ld_text
	move.l	#500,d0
	bsr	tl_ms
	bra.s	.scan

; ld_scene (M6-5 part 3): main's loop top ($000200, every pass: hal.s hal_menupatch's jsr), d6 = the scene (m4-design 4):
; 0 the attract and 1 the start screen: A; $10-$7F stage d6>>4 (its areas $x0-$x2): S1-S7; $100 the ending: E; any other
; scene: no change. A unit other than the bank's: ld_change. Then the loop top's own test (tst.w $17B6(a5)): its flags
; reach the bne.s after the patch (rts keeps them). The load points of docs/m6-design.md 1.19 in one place: the game's
; start, the stage ends (hal_bq's d0), stage 7's end, a game over and the ending's end (16 + 1 sites clear d6).
ld_scene:
	ifd	KA_ATT
	bsr	ka_atl			; hw26 Q1: a held attract song's set in, the song queued
	endc
	ifd	BANK_SKIP
	bsr	ld_skip
	endc
	ifd	LD_MAPCH
	ifnd	BANK_SKIP
	bsr	ld_mch			; gmap (measuring): one game through every map end
	endc
	endc
	move.l	d0,-(sp)
	moveq	#0,d0
	ifd	STAGESEL
	bsr	sel_go			; sel1 (sel.s): OPTIONS' STAGE at a game's first pass, before the unit check (d0 = 0)
	endc
	cmp.w	#$10,d6
	blo.s	.u
	moveq	#8,d0
	cmp.w	#$100,d6
	beq.s	.u
	move.w	d6,d0
	lsr.w	#4,d0
	cmp.w	#7,d0
	bhi.s	.x
.u:	cmp.w	ld_unit(pc),d0
	beq.s	.x
	ifnd	LD_MAPOFF
	bsr.s	ld_mdef			; gmap: a map end's change waits for the map (ld_map)
	bne.s	.x
	endc
	bsr	ld_change
.x:	move.l	(sp)+,d0
	tst.w	$17b6(a5)
	rts

	ifnd	LD_MAPOFF
; gmap (ON by default since gmap2, 2026-12-14; m2.py --define LD_MAPOFF: the flow before; the author: "the loading on
; the map screen, just before the diamond wipe"; g1's form F): the map
; ends S1->S2 ... S5->S6 load over the frozen MAP (its tiles are in the outgoing and the incoming unit's sets, g1).
; ld_mdef (ld_scene; d0 = the unit wanted, not the bank's): the next stage's unit (the bank's S1-S5 + 1), the stage's
; first area ($x0), phase 0 or the map's phase ($10): ld_mpu = the unit, ne (deferred; phase 0 clears the passes ld_mpc).
; Anything else (the game's start, a stage select, 6 -> 7, a game over, E): ld_mpu = 0, eq: ld_change now, as before.
; Should no map run, phase $20 ends the deferral (the loop top loads). Registers kept.
ld_mdef:
	movem.l	d0/a0,-(sp)
	lea	ld_mpu(pc),a0
	subq.w	#1,d0
	cmp.w	ld_unit(pc),d0
	bne.s	.n
	ifd	LD_MAPEARLY
	subq.w	#1,d0
	cmp.w	#4,d0
	else
	cmp.w	#5,d0			; deferred 270: the bank's A too (a game's start: A holds the route map)
	endc
	bhi.s	.n
	moveq	#$f,d0
	and.w	d6,d0
	bne.s	.n
	cmp.w	#$10,d5
	bhi.s	.n
	beq.s	.d
	clr.b	1(a0)			; phase 0: ld_mpc counts from the map's draw
.d:	move.l	(sp),d0
	move.b	d0,(a0)			; ne
	bra.s	.x
.n:	clr.b	(a0)			; eq
.x:	movem.l	(sp)+,d0/a0		; (the flags stay)
	rts

; ld_map: the map timer's pass in the arcade's map routine $002D18 (its phase $10 every pass: the map drawn by L00295C,
; $1D4(a5) = $32, $04; then every 4th frame: L004C4A's blinking marker, $1D4 - 1, the diamond when 0). hal.s
; hal_menupatch: $002DF2 (adda.w #$a,a7 / subq.b #1,$1d4(a5): 8 bytes) -> jsr ld_map / nop. The two instructions,
; then a deferred unit (ld_mpu): its change over the frozen map at the LD_MPK-th pass (the first is one frame after
; the draw, then every 4: the map's render on screen on every model) or at the timer's end (fire on the map), then
; the timer cleared: $002DFA returns 0, the diamond at once (its tiles: the new unit's). d0/d1 dead there; a0 kept.
; Deferred 270 (session 32; the author after hw18: the load cut the map's jingle): the change now waits for the map's
; END (the timer at 0: its 50 passes, or the arcade's own skip, a held button halving it each pass), and A -> S1 (a
; game's start) is deferred too: unit A holds the route map and song 04 (build/m7/opt/m32/amap.py). m2.py --define
; LD_MAPEARLY: decision 85's flow (the change at the LD_MPK-th pass, the map's rest skipped; S1-S5 -> S2-S6 only).
LD_MPK		= 4
	ifnd	LD_MPX
LD_MPX		= 15			; decision 100: the hold after an untouched map, in passes (4 frames each)
	endc
ld_map:
	move.l	(sp)+,d1
	lea	10(sp),sp		; adda.w #$a,a7: L004C4A's 5 arguments, under the return
	move.l	d1,-(sp)
	subq.b	#1,$1d4(a5)
	move.l	a0,-(sp)
	lea	ld_mpu(pc),a0
	moveq	#0,d0
	move.b	(a0)+,d0
	beq.s	.x			; none deferred (a stage select's map, the attract's)
	ifd	LD_MAPEARLY
	addq.b	#1,(a0)
	tst.b	$1d4(a5)
	beq.s	.go
	cmp.b	#LD_MPK,(a0)
	blo.s	.x
	else
	; deferred 270: only at the map's end (the timer, or a held button's halving). Session 32, decision 100 (hw23's
	; M1: the load still cut the jingle's tail): a map that ran its 50 passes untouched holds for LD_MPX more (the
	; timer kept at 1: the marker blinks on) so that song 04 ends before the load mutes it. A button ends the map as
	; before: fewer than 50 passes at the timer's 0 = the arcade's halving shortened it; in the hold the halving
	; leaves $FF (1 >> 1, - 1).
	addq.b	#1,(a0)			; ld_mpc
	tst.b	$1d4(a5)
	beq.s	.e
	cmp.b	#50,(a0)
	bls.s	.x
	bra.s	.go			; the hold, and a button
.e:	cmp.b	#50,(a0)
	blo.s	.go			; a button shortened the map
	cmp.b	#50+LD_MPX,(a0)
	bhs.s	.go
	addq.b	#1,$1d4(a5)		; the hold: one more pass
	bra.s	.x
	endc
.go:	clr.b	(a0)
	clr.b	-(a0)
	bsr	ld_change
	clr.b	$1d4(a5)		; (LD_MAPEARLY: the map's rest skipped; else 0 already)
.x:	move.l	(sp)+,a0
	rts
	endc

	ifd	LD_MAPCH
	ifnd	BANK_SKIP
; ld_mch (m2.py --define LD_MAPCH, measuring; gmap's proof): at the first play pass (d5 $20) of the next stage's first
; area (d6 = $10 * (LD_MCLOG+2 + 1): stages 1-7 in turn, once a boot; the map, the diamond and the walk-in done) the
; count + 1 and ST_FRAMES' low word (+4); stages 1-6 then go to the next stage's phase 0 (d6 + $10, d5 0: as hal_bq at a
; bonus end), stage 7 plays (P1 idle: a game over, A). One game through every map end S1->S2 ... S5->S6 and 6->7.
LD_MCLOG	= MAP_COP_IDLE+$70	; BANK_SKIP's LD_TRACE bytes (+$70-$77: free; +2 w the count, 0 at boot; +4 w)
ld_mch:
	cmp.w	#$20,d5
	bne.s	.r
	movem.l	d0/a0,-(sp)
	lea	LD_MCLOG+2,a0
	move.w	(a0),d0
	addq.w	#1,d0
	lsl.w	#4,d0
	cmp.w	d0,d6
	bne.s	.x
	addq.w	#1,(a0)+
	move.w	STATUS+ST_FRAMES+2,(a0)
	cmp.w	#$70,d6
	bhs.s	.x
	add.w	#$10,d6
	clr.w	d5
.x:	movem.l	(sp)+,d0/a0
.r:	rts
	endc
	endc

	ifd	BANK_SKIP
; ld_skip (m2.py --define BANK_SKIP, a measuring build; M6-5 part 4, deferred 241): every unit's load inside a game.
; A game's first pass (d6 $10, phase 0: main $000388 has just set it) goes to the first area of the next stage in
; ld_skto ($20 ... $70, then the ending $100) instead of stage 1, once per game; after the list, stage 1 as built. A
; play phase's forced end hangs the game (session 28: the clear routine L003076 loops on vblanks for the walk-off that
; L019692's clear sets up), so the game runs as the game runs it: P1 idle, a game over, A, the next game. d6 is main's
; own register: the loop top's dispatch follows. The trace (chip, LD_TRACE): d6, d5, the passes.
LD_TRACE	= MAP_COP_IDLE+$70	; free bytes of the idle block (the band ends at +$34, R_DONE at +$80)
	ifd	LD_AREAS			; session 30 part 9 (deferred 255, measuring): the redirect walks M2's area list,
	ifeq	LD_AREAS-1			; the lifts first (1: $21 $30 $20 $22 $31 $40 $41; 2: $50 $51 $52 $60 $61 $70)
LD_SKN		= 7
	else
LD_SKN		= 6
	endc
	else
LD_SKN		= 7
	endc
ld_skip:
	movem.l	d0/a0,-(sp)
	move.w	d6,LD_TRACE
	move.w	d5,LD_TRACE+2
	addq.l	#1,LD_TRACE+4
	cmp.w	#$10,d6
	bne.s	.x
	tst.w	d5
	bne.s	.x
	lea	ld_skix(pc),a0
	move.w	(a0),d0
	cmp.w	#LD_SKN,d0
	bhs.s	.x
	addq.w	#1,(a0)
	add.w	d0,d0
	move.w	ld_skto(pc,d0.w),d6
.x:	movem.l	(sp)+,d0/a0
	rts
ld_skto:
	ifd	LD_AREAS
	ifeq	LD_AREAS-1
	dc.w	$21,$30,$20,$22,$31,$40,$41
	else
	dc.w	$50,$51,$52,$60,$61,$70
	endc
	else
	dc.w	$20,$30,$40,$50,$60,$70,$100
	endc
ld_skix:
	ifd	LD_SKI0
	dc.w	LD_SKI0			; fx1 (measuring): the redirect starts at entry LD_SKI0 (6: the first game -> E)
	else
	dc.w	0			; the games redirected
	endc
	endc

	ifd	LD_SUSPLOG
; ld_susp (m2.py --define LD_SUSPLOG; measuring, fx1 2026-12-13): ld_change's entry (d7 = the unit) with the renderer's
; tick-end planning suspended (r_main.s r_yield: RV_SUSP set, its context at RV_PSP: d0-d7/a0-a6, then the VERTB
; frame: SR, PC): ld_slog = changes entered.w, of them suspended.w, then LD_SLN records of 12 bytes: the unit.w,
; RV_STATE.w, STATUS's vbl.l, the planning's parked PC.l. All registers kept.
LD_SLN		= 8
ld_susp:
	movem.l	d0/a0-a1,-(sp)
	lea	ld_slog(pc),a1
	addq.w	#1,(a1)
	ifd	C1_S4
	lea	ld_c1lg(pc),a0		; (C1 S4, dk1) entered with a chain-START render's planning (r_c1f), parked (r_c1k)
	tst.b	r_c1f(pc)
	beq.s	.c1
	addq.w	#1,(a0)
.c1:	tst.b	r_c1k(pc)
	beq.s	.c2
	addq.w	#1,2(a0)
.c2:
	endc
	tst.w	MAP_R_VARS+RV_SUSP
	beq.s	.x
	move.w	2(a1),d0
	addq.w	#1,2(a1)
	cmp.w	#LD_SLN,d0
	bhs.s	.x
	mulu	#12,d0
	lea	4(a1,d0.l),a1
	move.w	d7,(a1)+
	move.w	MAP_R_VARS+RV_STATE,(a1)+
	move.l	STATUS+8,(a1)+
	move.l	MAP_R_VARS+RV_PSP,a0
	move.l	62(a0),(a1)
.x:	movem.l	(sp)+,d0/a0-a1
	rts
	cnop	0,4
ld_slog:	dc.w	0,0
	ds.b	LD_SLN*12
	ifd	C1_S4
ld_c1lg:	dc.w	0,0,0,0			; (C1 S4, dk1) changes entered with r_c1f, with r_c1k; ld_change's extra resumes; a pad
	endc
	endc

	ifd	BANK_TEST
; ld_test (m2.py --define BANK_TEST, a measuring build): from the boot, the game's chain S1 ... S7, E, A with keep,
; a second between changes (the harness's CRC reads).
ld_test:
	movem.l	d0/a0,-(sp)
	ifd	KEEP_UNITS
	bsr	ka_tsum			; fk1: the boot's sum
	endc
	lea	.u(pc),a0
.l:	moveq	#0,d0
	move.b	(a0)+,d0
	bmi.s	.x
	bsr	ld_change
	ifd	KEEP_UNITS
	bsr	ka_tsum			; fk1: each change's sum
	endc
	move.l	#1000,d0
	bsr	tl_ms
	bra.s	.l
.x:	movem.l	(sp)+,d0/a0
	rts
.u:	dc.b	1,2,3,4,5,6,7,8,0
	ifd	LD_TSN
	dc.b	1,2,3,4,5,6,7,8,0	; bar1 (measuring): a second round (the file cache's)
	else
	ifd	KEEP_UNITS
	dc.b	1,2,3,4,5,6,7,8,0	; fk1 (measuring): a second round (the kept units' restores)
	endc
	endc
	dc.b	-1
	even
	ifd	KEEP_UNITS
; ka_tsum (fk1, measuring): a sum over ka_walk's places as they are, at KA_TSUM + 4 x n (n: the calls before): after
; the boot and after each change; a restore's sum equals its unit's first. All registers kept.
KA_TSUM		= $083F00		; the stray page, past TL_TODLOG's log
ka_tsum:
	movem.l	d0-d3/a0-a1/a5-a6,-(sp)
	move.l	ld_bk(pc),a5
	moveq	#0,d3
	lea	ka_add(pc),a6
	bsr	ka_walk
	lea	ka_tn(pc),a0
	move.w	(a0),d0
	addq.w	#1,(a0)
	lea	KA_TSUM,a0
	move.l	d3,(a0,d0.w*4)
	movem.l	(sp)+,d0-d3/a0-a1/a5-a6
	rts
ka_add:	add.l	a0,d3
	add.l	d1,d3
	lsr.l	#2,d1
	bra.s	.n
.l:	rol.l	#5,d3
	add.l	(a0)+,d3
.n:	subq.l	#1,d1
	bpl.s	.l
	rts
ka_tn:	dc.w	0
	endc
	endc

; ---------------------------------------------------------------- the overlay (decision 75; its look: the author's)
; The frozen frame keeps its display list (the renderer is stopped): ld_band_on appends to the shown list (r_export's
; EX_CUR + ES_LIST, when it is list A or B and its end marker leaves the room) a band from line LD_Y to the window's end:
; one plane of LD_BUF (chip, in the tile cache) in two colours of its own (the palette lists set all colours again
; every frame). ld_text: a line of text centred on the band's text row; ld_bar: the bar (BK_NEWB of BK_TOPACK).
; ld_band_off puts the end marker back. All registers kept.
LD_BUF		= MAP_TCACHE+$7000	; 60 lines x 48 bytes, 8-byte aligned
LD_W		= 48			; bytes a line (DDF $18-$A0, FMODE 3, BPLCON1 0): bytes 0-39 in the window (PUAE, s28)
LD_LINES	= 60
LD_Y		= $e8			; line 232 (under the PAL wrap's wait)
LD_TROW		= 10			; the text's first line in the band
LD_BROW		= 28			; the bar's first line (8 lines: a frame, 6 of fill)
LD_BX		= 8			; the bar's first byte; 24 bytes (192 pixels), centred
LD_BW		= 24
LD_CROW		= 44			; session 30: the codes' row (er_load, er_crash)
LD_COP		= LD_BUF+LD_W*LD_LINES	; session 30: er_on's copper list (chip, under LD_RAW)
LD_COPSZ	= $100
	ifgt	LD_COP+LD_COPSZ-LD_RAW
	fail	"load.s: er_on's copper list reaches LD_RAW"
	endc
LD_AUTO		= 3			; session 30: a failed load tried again at once this many times, then after a disk change
ER_BOOT		= $0124			; session 30: the boot screen's colour (the band's)
ld_band_on:
	movem.l	d0-d1/a0-a2,-(sp)
	bsr	ld_bclr
	ifd	WHD
	lea	ld_bpatch(pc),a0	; wbb (session 35): armed (byte 1; LD_BUF drawn unseen), shown by ld_bchk / ld_bshow
	st	1(a0)
	bsr	tl_tod
	lea	ld_bt0(pc),a0
	move.l	d0,(a0)
	movem.l	(sp)+,d0-d1/a0-a2
	rts
	endc
	; the band in the idle block (every frame's copper ends there, after a chain or at once): written from its end
	; back, its first instruction (the idle block's COP_END until then) last, so the copper never runs half of it
	ifnd	WHD
	bra.s	ld_bon2
	endc
; ld_bclr (session 30, from ld_band_on): the band's buffer cleared, the bar's empty frame drawn. All registers kept.
ld_bclr:
	movem.l	d0/a0,-(sp)
	lea	LD_BUF,a0
	move.w	#LD_W*LD_LINES/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	LD_BUF+(LD_BROW*LD_W)+LD_BX+1,a0	; the bar's frame: around the fill's bytes 1 .. LD_BW-2 (the author,
	moveq	#LD_BW-3,d0			; hw12: the frame's end bytes looked like chips never filled)
.fr:	st	(a0)
	st	7*LD_W(a0)
	addq.l	#1,a0
	dbf	d0,.fr
	lea	LD_BUF+LD_BROW*LD_W+LD_BX,a0	; its sides: the pixel before and the pixel after the fill, 8 lines
	moveq	#7,d0
.fs:	or.b	#$01,(a0)
	or.b	#$80,LD_BW-1(a0)
	lea	LD_W(a0),a0
	dbf	d0,.fs
	lea	ld_barw(pc),a0
	clr.w	(a0)
	movem.l	(sp)+,d0/a0
	rts
	ifd	WHD
; wbb (session 35, item 3): the band only when a load is slow. ld_band_on arms it (ld_bpatch+1; ld_tx / ld_bar / ld_bsn
; draw into LD_BUF unseen); ld_bchk (from ld_bar / ld_bsn: every block placed, every KB of sound) shows it (ld_bon2)
; once LD_BDLY TOD lines have passed since; ld_bshow (er_load) at once; ld_band_off clears both. A load that ends
; before LD_BDLY shows nothing. All registers kept.
LD_BDLY		= 25*313		; 0.5 s (TOD lines: 313 a PAL frame)
ld_bchk:
	movem.l	d0-d1/a0-a2,-(sp)
	cmp.w	#$00ff,ld_bpatch(pc)	; armed, not shown
	bne.s	ld_bnx2
	bsr	tl_tod
	sub.l	ld_bt0(pc),d0
	and.l	#$ffffff,d0
	cmp.l	#LD_BDLY,d0
	bhs.s	ld_bon2
ld_bnx2:
	movem.l	(sp)+,d0-d1/a0-a2
	rts
ld_bshow:
	movem.l	d0-d1/a0-a2,-(sp)
	cmp.w	#$00ff,ld_bpatch(pc)
	bne.s	ld_bnx2
	endc
ld_bon2:
	lea	ld_band(pc),a0
	lea	MAP_COP_IDLE+4+LD_BANDN*4,a1
	moveq	#LD_BANDN-1,d0
.w:	move.l	-(a0),-(a1)
	dbf	d0,.w
	lea	ld_bpatch(pc),a2
	st	(a2)
	movem.l	(sp)+,d0-d1/a0-a2
	rts
	cnop	0,4
	dc.l	(LD_Y<<24)|$07fffe
	dc.l	$01001201		; BPLCON0: 1 plane, COLOR, ECSENA
	dc.l	$01020000		; BPLCON1
	dc.l	$01080000		; BPL1MOD
	dc.l	$010a0000		; BPL2MOD
	dc.l	$010c0011		; BPLCON4
	dc.l	$01060c20		; BPLCON3: colour bank 0, BRDRBLNK (the border black as in the game's lists; the author, 2026-12-19)
	dc.l	$01800124		; COLOR00
	dc.l	$01820fff		; COLOR01
	dc.l	$00e00000|(LD_BUF>>16)
	dc.l	$00e20000|(LD_BUF&$ffff)
	dc.l	$fffffffe
ld_band:
LD_BANDN	= 12
	ifgt	MAP_COP_IDLE+4+LD_BANDN*4-MAP_R_DONE
	fail	"load.s: the band does not fit in the idle block"
	endc
ld_band_off:
	move.l	a0,-(sp)
	lea	ld_bpatch(pc),a0
	ifd	WHD
	clr.w	(a0)			; wbb: shown and armed
	else
	clr.b	(a0)
	endc
	move.l	#$fffffffe,MAP_COP_IDLE+4	; the idle block again (the copper reads it from the next frame on)
	move.l	(sp)+,a0
	rts
; er_on (session 30): d0.w = COLOR00: the band's buffer shown alone, by its own copper list at LD_COP (the boot
; before r_init; the crash screen), lines $8C-$C7; copper and bitplane DMA on; ld_text, ld_textat and ld_bar draw on
; it (the bar's frame drawn, ld_bclr). er_off: copper and bitplane DMA off (r_init's lists after it). All kept.
; Session 35: the boot's screen (ER_BOOT) with the loading picture up (ld_pic: fast_boot) is the picture with the
; band's bar only, over its bottom lines (er_pb); er_pcl (an error, the wrong-disk prompt) goes to the classic band.
er_on:	movem.l	d0-d1/a0-a1,-(sp)
	bsr	ld_bclr
	lea	ld_bpatch(pc),a0
	st	(a0)
	lea	ld_pic(pc),a0		; session 35: the boot's screen over the loading picture: the bar alone (er_pbar)
	tst.l	(a0)
	beq.s	.cl
	cmp.w	#ER_BOOT,d0
	beq.s	er_pbar
	clr.l	(a0)			; another screen (the crash): the classic band
.cl:	bsr.s	er_list
er_onx:	movem.l	(sp)+,d0-d1/a0-a1
	rts
; er_pbar (session 35, from er_on): er_pb into the picture's list (lpic.i PIC_BSLOT), from its end back (its first
; instruction last: the copper never runs half of it); the copper on the list (from the next frame), DMA on.
er_pbar:
	lea	er_pbe(pc),a0
	lea	PIC_COP+PIC_BSLOT+(er_pbe-er_pb),a1
	moveq	#(er_pbe-er_pb)/4-1,d1
.w:	move.l	-(a0),-(a1)
	dbf	d1,.w
	lea	$dff000,a0
	move.l	#PIC_COP,$80(a0)	; COP1LC
	move.w	#$8380,$96(a0)		; DMAEN, BPLEN, COPEN
	bra.s	er_onx
; er_list: d0.w = COLOR00: er_on's list (the band alone) at LD_COP, the copper on it, DMA on. d1 / a0 / a1 changed.
er_list:
	lea	er_cop(pc),a0
	lea	LD_COP,a1
	moveq	#(er_cope-er_cop)/2-1,d1
.c:	move.w	(a0)+,(a1)+
	dbf	d1,.c
	move.w	d0,LD_COP+er_col-er_cop
	lea	$dff000,a0
	move.l	#LD_COP,$80(a0)		; COP1LC
	move.w	d0,$88(a0)		; COPJMP1
	move.w	#$8380,$96(a0)		; DMAEN, BPLEN, COPEN
	rts
; er_pcl (session 35; er_load, bank_boot's wrong-disk prompt): from the picture's bar to the classic band (ER_BOOT),
; LD_BUF kept (the text drawn next shows). All registers kept.
er_pcl:	movem.l	d0-d1/a0-a1,-(sp)
	lea	ld_pic(pc),a0
	tst.l	(a0)
	beq.s	er_onx
	clr.l	(a0)
	move.w	#ER_BOOT,d0
	bsr.s	er_list
	bra.s	er_onx
er_off:	move.l	a0,-(sp)
	lea	ld_pic(pc),a0		; session 35: over the picture, off in the blank (lines 300-312, 0-39), never
	tst.l	(a0)			; mid-frame (a 68060 tore the picture's last frame: its top shown, black under it)
	beq.s	.nw
	move.l	d0,-(sp)
.w:	move.l	$dff004,d0		; VPOSR / VHPOSR: bit 16 = V8, bits 15-8 = V7-V0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	cmp.w	#300,d0
	bhs.s	.b
	cmp.w	#40,d0
	bhs.s	.w
.b:	move.l	(sp)+,d0
.nw:	move.w	#$0180,$dff096		; BPLEN, COPEN off
	lea	ld_bpatch(pc),a0
	clr.b	(a0)
	lea	ld_pic(pc),a0		; session 35: the picture goes with it
	clr.l	(a0)
	move.l	(sp)+,a0
	rts
; er_pb (session 35): the bar's slot in the picture's list: LD_BUF's bar rows (LD_BROW-1 .. LD_BROW+8: the frame and
; the fill, an empty row each side) as the 7th plane over the picture's lines PIC_BARY-1 .. PIC_BARY+8, one BPL7PT a
; line (LD_BUF's rows lie LD_W apart, BPL1MOD is the picture's 0); the dark ring (PIC_MASK, 40-byte rows) as the 8th.
; Colours 64-255 (lpic.py): the bar $FFF over the ring $000 over the picture. 8 planes on those 10 lines only.
PB_L0		= $2c+PIC_BARY-1	; the ring's first line (past the PAL wrap)
	ifne	(LD_BX-PIC_BX)|(LD_BW-PIC_BW)
	fail	"load.s: lpic.i's PIC_BX / PIC_BW are not LD_BX / LD_BW"
	endc
	iflt	PB_L0-$100
	fail	"load.s: er_pb's lines start before the PAL wrap"
	endc
	ifgt	PB_L0+PIC_MROWS-$12b
	fail	"load.s: er_pb's lines pass the picture's last line"
	endc
	iflt	PIC_AREA-MAP_BMB
	fail	"load.s: the picture's area is not in display B's bitmap"
	endc
	ifgt	PIC_AREA+PIC_SIZE-MAP_BMB_END
	fail	"load.s: the picture's area passes display B's bitmap"
	endc
	cnop	0,4
er_pb:	dc.l	$ffdffffe		; the PAL wrap
	dc.w	((PB_L0&$ff)<<8)|$07,$fffe
	dc.w	$0100,$0211		; BPLCON0: 8 planes, COLOR, ECSENA
	dc.w	$00fc,PIC_MASK>>16,$00fe,PIC_MASK&$ffff	; BPL8PT: the ring
PB_N	set	0
	rept	PIC_MROWS
	ifne	PB_N
	dc.w	(((PB_L0+PB_N)&$ff)<<8)|$07,$fffe
	endc
	dc.w	$00f8,(LD_BUF+(LD_BROW-1+PB_N)*LD_W)>>16,$00fa,(LD_BUF+(LD_BROW-1+PB_N)*LD_W)&$ffff	; BPL7PT
PB_N	set	PB_N+1
	endr
	dc.w	(((PB_L0+PIC_MROWS)&$ff)<<8)|$07,$fffe
	dc.w	$0100,$6201		; BPLCON0: the picture's 6 planes
	dc.l	$fffffffe
er_pbe:
	ifgt	er_pbe-er_pb-4*PIC_BSLOTN
	fail	"load.s: er_pb is longer than PIC_BSLOTN"
	endc
er_cop:	dc.w	$008e,$2c81,$0090,$2cc1,$0092,$0038,$0094,$00d0,$01fc,$0000
	dc.w	$0100,$0201,$0102,$0000,$0104,$0000,$0106,$0c00,$010c,$0011
	dc.w	$0108,LD_W-40,$010a,LD_W-40,$0182,$0fff
	dc.w	$00e0,LD_BUF>>16,$00e2,LD_BUF&$ffff
	dc.w	$0180
er_col:	dc.w	0
	dc.w	$8c07,$fffe,$0100,$1201
	dc.w	$8c07+(LD_LINES<<8),$fffe,$0100,$0201
	dc.w	$ffff,$fffe
er_cope:
	ifgt	er_cope-er_cop-LD_COPSZ
	fail	"load.s: er_cop longer than LD_COPSZ"
	endc
	ifnd	WHD
	ifnd	LD_INSOFF
; ld_out (session 38, deferred 230 (b) / (c)): Z set when d0.w is a missing disk's code (TE_NODISK, TE_CHANGED,
; TE_NOTMNT): the insert prompt at once instead of the read-error text. Only the flags change.
ld_out:	cmp.w	#TE_NODISK,d0
	beq.s	.x
	cmp.w	#TE_CHANGED,d0
	beq.s	.x
	cmp.w	#TE_NOTMNT,d0
.x:	rts
	endc
	endc
; ld_wchg (session 30): DF0's disk out, then a disk in (tl_mount every 0.5 s): bank_boot's wait for a disk change.
ld_wchg:
	movem.l	d0-d2,-(sp)
.o:	move.l	#500,d0
	bsr	tl_ms
	moveq	#0,d0
	bsr	tl_mount
	beq.s	.o
.i:	move.l	#500,d0
	bsr	tl_ms
	moveq	#0,d0
	bsr	tl_mount
	bne.s	.i
	bsr	tl_stop
	movem.l	(sp)+,d0-d2
	rts
; er_load (session 30): d0.l = an error code, d1.w = the disk: DISK n READ ERROR on the text row and the codes on
; LD_CROW: E the code, F the file id (ca_lid), T the last failed track, N the failed tries of the last read, S / D
; the sectors seen / decoded in the last logged try (tl_flog). All registers kept.
er_load:
	movem.l	d0-d3/a0-a1,-(sp)
	bsr	er_pcl			; session 35: the boot's errors on the classic band, not over the picture
	ifd	WHD
	bsr	ld_bshow		; wbb: an error shows the armed band at once
	endc
	move.l	d0,d2
	lea	ld_t_err(pc),a0
	add.b	#'0',d1
	move.b	d1,5(a0)
	bsr	ld_text
	lea	er_buf(pc),a0
	move.b	#'E',(a0)+
	move.l	d2,d0
	moveq	#4,d1
	bsr	er_hex
	lea	er_sf(pc),a1
	bsr	er_put
	move.l	ca_lid(pc),d0
	moveq	#8,d1
	bsr	er_hex
	lea	er_st(pc),a1
	bsr	er_put
	moveq	#0,d0
	move.w	tl_rlast,d0
	moveq	#2,d1
	bsr	er_hex
	lea	er_sn(pc),a1
	bsr	er_put
	moveq	#0,d0
	move.w	tl_tries,d0
	moveq	#2,d1
	bsr	er_hex
	move.w	tl_tries,d3
	beq.s	.e
	cmp.w	#8,d3
	bls.s	.l
	moveq	#8,d3
.l:	subq.w	#1,d3
	lsl.w	#3,d3
	lea	tl_flog,a1
	add.w	d3,a1
	move.l	a1,d3
	lea	er_ss(pc),a1
	bsr	er_put
	move.l	d3,a1
	moveq	#0,d0
	move.w	4(a1),d0		; the sectors seen
	moveq	#3,d1
	bsr	er_hex
	lea	er_sd(pc),a1
	bsr	er_put
	move.l	d3,a1
	moveq	#0,d0
	move.w	6(a1),d0		; the sectors decoded
	moveq	#3,d1
	bsr	er_hex
.e:	clr.b	(a0)
	lea	er_buf(pc),a0
	lea	LD_BUF+LD_CROW*LD_W,a1
	bsr	ld_textat
	movem.l	(sp)+,d0-d3/a0-a1
	rts
; er_crash (session 30; hal_exc in a bank build): the crash record on the band's buffer alone, on red: TRAP vv PC
; pppppppp; SR ssss A aaaaaaaa Ff (A: the frame's fault / access address where its format has one); SP, A0.
er_crash:
	move.w	#$0f00,d0
	bsr	er_on
	lea	er_buf(pc),a0
	lea	er_s1(pc),a1
	bsr	er_put
	move.l	STATUS+ST_CR_VEC,d0
	moveq	#2,d1
	bsr	er_hex
	lea	er_s2(pc),a1
	bsr	er_put
	move.l	STATUS+ST_CR_PC,d0
	moveq	#8,d1
	bsr	er_hex
	clr.b	(a0)
	lea	er_buf(pc),a0
	bsr	ld_text
	lea	er_s3(pc),a1
	bsr	er_put
	move.l	STATUS+ST_CR_SR,d0
	moveq	#4,d1
	bsr	er_hex
	lea	er_s4(pc),a1
	bsr	er_put
	move.l	STATUS+ST_CR_ADDR,d0
	moveq	#8,d1
	bsr	er_hex
	lea	er_s5(pc),a1
	bsr	er_put
	move.l	STATUS+ST_CR_FMT,d0
	rol.w	#4,d0
	moveq	#1,d1
	bsr	er_hex
	clr.b	(a0)
	lea	er_buf(pc),a0
	lea	LD_BUF+LD_BROW*LD_W,a1
	bsr	ld_textat
	lea	er_s6(pc),a1
	bsr	er_put
	move.l	STATUS+ST_CR_SP,d0
	moveq	#8,d1
	bsr	er_hex
	lea	er_s7(pc),a1
	bsr	er_put
	move.l	STATUS+ST_CR_A0,d0
	moveq	#8,d1
	bsr	er_hex
	clr.b	(a0)
	lea	er_buf(pc),a0
	lea	LD_BUF+LD_CROW*LD_W,a1
	bsr	ld_textat
	rts
; er_put: a1 = a text (0-ended) copied to a0, a0 past it (the 0 not kept). er_hex: d0.l = a value, d1.w = digits
; (1-8): its last d1 hex digits at a0, a0 past them; d0-d1 trashed.
er_put:	move.b	(a1)+,(a0)+
	bne.s	er_put
	subq.l	#1,a0
	rts
er_hex:	movem.l	d2-d3,-(sp)
	subq.w	#1,d1
.l:	move.w	d1,d3
	lsl.w	#2,d3
	move.l	d0,d2
	lsr.l	d3,d2
	and.w	#$f,d2
	move.b	er_hx(pc,d2.w),(a0)+
	dbf	d1,.l
	movem.l	(sp)+,d2-d3
	rts
er_hx:	dc.b	"0123456789ABCDEF"
er_sf:	dc.b	" F",0
er_st:	dc.b	" T",0
er_sn:	dc.b	" N",0
er_ss:	dc.b	" S",0
er_sd:	dc.b	" D",0
er_s1:	dc.b	"TRAP ",0
er_s2:	dc.b	" PC ",0
er_s3:	dc.b	"SR ",0
er_s4:	dc.b	" A ",0
er_s5:	dc.b	" F",0
er_s6:	dc.b	"SP ",0
er_s7:	dc.b	" A0 ",0
	even
; ld_text: a0 = a text (0-ended; the letters of ld_chr): centred on the text row (the row cleared first).
; ld_textat (session 30): the same on the row whose first byte a1 is.
ld_text:
	movem.l	d0-d3/a0-a3,-(sp)
	lea	LD_BUF+LD_TROW*LD_W,a1
	bra.s	ld_tx
ld_textat:
	movem.l	d0-d3/a0-a3,-(sp)
ld_tx:
	ifd	WHD
	tst.w	ld_bpatch(pc)		; wbb: shown (byte 0) or armed (byte 1)
	else
	tst.b	ld_bpatch(pc)
	endc
	beq.s	.x
	moveq	#7,d0			; the row's 8 lines, the window's 40 bytes: cleared
	move.l	a1,a2
.c:	moveq	#9,d1			; bar2: a loop (12 B less)
.c4:	clr.l	(a2)+
	dbf	d1,.c4
	lea	LD_W-40(a2),a2
	dbf	d0,.c
	move.l	a0,a2			; centred: (40 - length) / 2
	moveq	#-1,d0
.n:	addq.w	#1,d0
	tst.b	(a2)+
	bne.s	.n
	moveq	#40,d1
	sub.w	d0,d1
	lsr.w	#1,d1
	add.w	d1,a1
.ch:	move.b	(a0)+,d1
	beq.s	.x
	lea	ld_chr(pc),a2		; the glyph
	moveq	#0,d2
.g:	move.b	(a2)+,d3
	beq.s	.sp			; not in the font: a space
	cmp.b	d3,d1
	beq.s	.gf
	addq.w	#7,d2
	bra.s	.g
.gf:	lea	ld_font(pc),a3
	add.w	d2,a3
	move.l	a1,a2
	moveq	#6,d3			; bar1: 7 rows (the 8th, empty, cleared with the row)
.r:	move.b	(a3)+,(a2)
	lea	LD_W(a2),a2
	dbf	d3,.r
.sp:	addq.l	#1,a1
	bra.s	.ch
.x:	movem.l	(sp)+,d0-d3/a0-a3
	rts
; ld_bar0 (session 30): the bar's fill cleared (its frame kept), ld_barw 0. All registers kept.
ld_bar0:
	movem.l	d0-d1/a0,-(sp)
	lea	ld_barw(pc),a0
	clr.w	(a0)
	lea	LD_BUF+(LD_BROW+1)*LD_W+LD_BX+1,a0
	moveq	#5,d0
.r:	moveq	#LD_BW-3,d1
.b:	clr.b	(a0,d1.w)
	dbf	d1,.b
	lea	LD_W(a0),a0
	dbf	d0,.r
	movem.l	(sp)+,d0-d1/a0
	rts
; ld_bar (bank.s, after each block): the bar's graphics part, BK_NEWB / BK_TOPACK of [0, ld_bge] (ld_bgs); a5 = the
; control block. ld_bsn (bar1): its sound part, d0.l = the sound's bytes done: ld_bge + d0 x (22 - ld_bge) / ld_bst
; (sn_load). Both fill whole bytes up to their target, never back. All registers kept.
ld_bar:	movem.l	d0-d2/a0,-(sp)
	ifd	WHD
	tst.w	ld_bpatch(pc)		; wbb: shown or armed
	beq	ld_barx
	bsr	ld_bchk
	else
	tst.b	ld_bpatch(pc)
	beq.s	ld_barx
	endc
	move.l	BK_TOPACK(a5),d1
	beq.s	ld_barx
	move.l	BK_NEWB(a5),d0
	mulu.w	ld_bge(pc),d0
	divu.l	d1,d0			; the bytes to fill
	bra.s	ld_bto
ld_bsn:	movem.l	d0-d2/a0,-(sp)
	ifd	WHD
	tst.w	ld_bpatch(pc)		; wbb: shown or armed
	beq	ld_barx
	bsr	ld_bchk
	else
	tst.b	ld_bpatch(pc)
	beq.s	ld_barx
	endc
	moveq	#LD_BW-2,d2
	move.l	ld_bst(pc),d1
	beq.s	.f
	sub.w	ld_bge(pc),d2
	mulu.l	d2,d0
	divu.l	d1,d0
	add.w	ld_bge(pc),d0
	cmp.w	#LD_BW-2,d0
	bls.s	ld_bto
.f:	moveq	#LD_BW-2,d0
ld_bto:	lea	ld_barw(pc),a0
	move.w	(a0),d2
	cmp.w	d2,d0
	bls.s	ld_barx
	move.w	d0,(a0)
	lea	LD_BUF+(LD_BROW+1)*LD_W+LD_BX+1,a0
	add.w	d2,a0
	sub.w	d2,d0
	subq.w	#1,d0
.f:	st	(a0)
	st	LD_W(a0)
	st	2*LD_W(a0)
	st	3*LD_W(a0)
	st	4*LD_W(a0)
	st	5*LD_W(a0)
	addq.l	#1,a0
	dbf	d0,.f
ld_barx:
	movem.l	(sp)+,d0-d2/a0
	rts
; ld_bgs (bar1; bank.s once BK_TOPACK is set): ld_bge, the bytes the graphics part ends at, = 22 x T / (T + ld_bsw),
; T = BK_TOPACK (a5). All registers kept.
ld_bgs:	movem.l	d0-d1/a0,-(sp)
	move.l	BK_TOPACK(a5),d0
	move.l	d0,d1
	add.l	ld_bsw(pc),d1
	beq.s	.s
	mulu.l	#LD_BW-2,d0
	divu.l	d1,d0
.s:	lea	ld_bge(pc),a0
	move.w	d0,(a0)
	movem.l	(sp)+,d0-d1/a0
	rts
; ld_bcbk (bar1): Shrinkler's callback for sn_load's item files (bk_get, ld_bcb): d0 = the file's bytes out. Every
; 1 KB the bar's sound part; at the first call of the armed last file (ld_bph 1: its read done, every file of the load
; in memory) UNPACKING. d0 / d1 / a0 trashed.
	ifnd	SN_OVL
ld_bcbk:
	lea	ld_bnx(pc),a0
	cmp.l	(a0),d0
	blo.s	.r
	move.l	d0,(a0)
	add.l	#1024,(a0)
	add.l	-4(a0),d0		; + ld_bsd
	bsr	ld_bsn
	cmp.b	#1,ld_bph(pc)
	bne.s	.r
	lea	ld_bph(pc),a0
	st	(a0)
	lea	ld_t_unp(pc),a0
	bsr	ld_text
.r:	rts
	endc
; ld_t0 (bar1): a load's start and each retry: the bar emptied; the text UNPACKING when the unit is whole in the file
; cache (no drive; ld_bph $FF), else LOADING (ld_bph 0: UNPACKING once sn_load's last file is read); the sound's
; weight in the bar ld_bsw = sn_w2[unit] x LD_W2C (whole) or LD_W2D (step 1's fits: tiles per 2 KB of sound).
; d0.w = the unit. All registers kept.
LD_W2D		= 37
LD_W2C		= 21
ld_t0:	movem.l	d0-d2/a0,-(sp)
	bsr	ld_bar0
	moveq	#0,d1
	ifd	SND_SET
	lea	sn_w2(pc),a0
	move.b	(a0,d0.w),d1
	endc
	lea	ca_v+16(pc),a0
	move.b	(a0,d0.w),d2		; whole in the file cache ($FF) or not (0)
	lea	ld_bph(pc),a0
	move.b	d2,(a0)
	lea	ld_t_load(pc),a0
	moveq	#LD_W2D,d0
	tst.b	d2
	beq.s	.l
	lea	ld_t_unp(pc),a0
	moveq	#LD_W2C,d0
.l:	mulu.w	d0,d1
	bsr	ld_text
	lea	ld_bsw(pc),a0
	move.l	d1,(a0)
	movem.l	(sp)+,d0-d2/a0
	rts

	ifd	LD_TSN
; ld_tsf / ld_tss (bar1, a measuring build): the record ld_tsn at bk_fill's end / at sn_load's end (d6 = the load's
; start TOD, a5 = the control block): +0 unit.w, +2 whole.w (the cache; $FF the boot), +4 fill lines, +8 all lines,
; +12 BK_LREAD, +16 BK_LUNP, +20 BK_TOPACK, +24 BK_LMOVE (after bk_fill), +28 ld_barw (fill end), +30 ld_barw
; (sound end), +32 the records written. All registers kept.
ld_tsf:	movem.l	d0/a0,-(sp)
	lea	ld_tsn(pc),a0
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	move.l	d0,4(a0)
	move.l	BK_LREAD(a5),12(a0)
	move.l	BK_LUNP(a5),16(a0)
	move.l	BK_TOPACK(a5),20(a0)
	move.l	BK_LMOVE(a5),24(a0)
	move.w	ld_barw(pc),28(a0)
	movem.l	(sp)+,d0/a0
	rts
ld_tss:	movem.l	d0/a0,-(sp)
	lea	ld_tsn(pc),a0
	bsr	bk_tod
	sub.l	d6,d0
	and.l	#$ffffff,d0
	move.l	d0,8(a0)
	move.w	ld_barw(pc),30(a0)
	addq.w	#1,32(a0)
	movem.l	(sp)+,d0/a0
	rts
	cnop	0,4
ld_tsn:	dcb.b	36,0
	endc

	ifd	BANK_TEST2
; ld_test2 (m2.py --define BANK_TEST2; hal_vertb): 500 frames into the game, once: A -> S2 -> A (two prompts, two loads).
ld_test2:
	tst.w	ld_unit(pc)		; counted from the boot's fill on
	bmi.s	ld_t2r
	move.l	a0,-(sp)
	lea	ld_t2n(pc),a0
	addq.w	#1,(a0)
	cmp.w	#500,(a0)
	bne.s	.x
	move.l	d0,-(sp)
	moveq	#2,d0
	bsr	ld_change
	moveq	#0,d0
	bsr	ld_change
	move.l	(sp)+,d0
.x:	move.l	(sp)+,a0
ld_t2r:	rts
ld_t2n:	dc.w	0
	endc

ld_t_load:
	dc.b	"LOADING",0
ld_t_unp:
	dc.b	"UNPACKING",0		; bar1: every file of the load in memory
ld_t_ins:
	dc.b	"PLEASE INSERT DISK 1",0
ld_t_err:
	dc.b	"DISK 1 READ ERROR",0
ld_chr:	dc.b	"LOADINGSERTKP1230456789BCFU",0	; the font's letters, 7 bytes each in ld_font (8x8: the 8th row empty)
	even
ld_font:
	dc.b	$60,$60,$60,$60,$60,$60,$7e	; L
	dc.b	$3c,$66,$66,$66,$66,$66,$3c	; O
	dc.b	$18,$3c,$66,$66,$7e,$66,$66	; A
	dc.b	$78,$6c,$66,$66,$66,$6c,$78	; D
	dc.b	$3c,$18,$18,$18,$18,$18,$3c	; I
	dc.b	$66,$76,$7e,$7e,$6e,$66,$66	; N
	dc.b	$3c,$66,$60,$6e,$66,$66,$3c	; G
	dc.b	$3c,$66,$60,$3c,$06,$66,$3c	; S
	dc.b	$7e,$60,$60,$7c,$60,$60,$7e	; E
	dc.b	$7c,$66,$66,$7c,$6c,$66,$66	; R
	dc.b	$7e,$18,$18,$18,$18,$18,$18	; T
	dc.b	$66,$6c,$78,$70,$78,$6c,$66	; K
	dc.b	$7c,$66,$66,$7c,$60,$60,$60	; P
	dc.b	$18,$38,$18,$18,$18,$18,$7e	; 1
	dc.b	$3c,$66,$06,$0c,$30,$60,$7e	; 2
	dc.b	$3c,$66,$06,$1c,$06,$66,$3c	; 3
	dc.b	$3c,$66,$6e,$76,$66,$66,$3c	; 0 (session 30: the codes' digits)
	dc.b	$0c,$1c,$3c,$6c,$7e,$0c,$0c	; 4
	dc.b	$7e,$60,$7c,$06,$06,$66,$3c	; 5
	dc.b	$3c,$60,$60,$7c,$66,$66,$3c	; 6
	dc.b	$7e,$06,$0c,$18,$30,$30,$30	; 7
	dc.b	$3c,$66,$66,$3c,$66,$66,$3c	; 8
	dc.b	$3c,$66,$66,$3e,$06,$0c,$38	; 9
	dc.b	$7c,$66,$66,$7c,$66,$66,$7c	; B
	dc.b	$3c,$66,$60,$60,$60,$66,$3c	; C
	dc.b	$7e,$60,$60,$78,$60,$60,$60	; F
	dc.b	$66,$66,$66,$66,$66,$66,$3c	; U (bar1)
	cnop	0,4
ld_bpatch:
	dc.l	0			; the patched end marker (0: no band); WHD: byte 1 = armed (wbb)
	ifd	WHD
ld_bt0:	dc.l	0			; wbb: the armed band's start (TOD lines)
	endc
ld_pic:	dc.l	0			; session 35: PIC_COP while the loading picture shows (fast_boot; er_off, er_pcl clear it)
ld_barw:
	dc.w	0			; the bar's bytes filled
ld_bge:	dc.w	0			; bar1: the bytes its graphics part ends at (ld_bgs)
ld_eboot:
	dc.w	0			; session 30: this load's read errors (bank_boot, ld_change)
er_in:	dc.b	0			; session 30: the crash screen entered (hal_exc: a fault in it gives the plain red)
ld_bph:	dc.b	0			; bar1: the text's phase: 0 LOADING, 1 the last file armed, $FF UNPACKING shown
	even
	cnop	0,4
ld_bk:	dc.l	0			; the control block (bank_boot)
ca_lid:	dc.l	0			; session 30: the file id read last (er_load)
ld_bsw:	dc.l	0			; bar1: the sound's weight in tiles this load (ld_t0)
ld_bst:	dc.l	0			; bar1: the sound's bytes in all (sn_load's item list); then in this order
ld_bsd:	dc.l	0			;   its bytes done (the files ended),
	ifnd	SN_OVL
ld_bnx:	dc.l	0			;   the callback's next bar update (bytes out),
	endc
ld_bcb:	dc.l	0			;   bk_get's Shrinkler callback (0: none)
ld_ids:	dc.l	BK_U_A,BK_U_S1,BK_U_S2,BK_U_S3,BK_U_S4,BK_U_S5,BK_U_S6,BK_U_S7,BK_U_E
ld_unit:
	dc.w	-1			; the bank's unit (-1: none)
ld_disk:
	dc.b	1,1,2,2,2,3,3,3,1	; each unit's disk (diskset.py DISK_OF; decision 82: E on disk 1)
	ifnd	LD_MAPOFF
ld_mpu:	dc.b	0			; gmap: the unit deferred to the map (0: none)
ld_mpc:	dc.b	0			;   the map timer's passes since
	endc
	even
er_buf:	ds.b	48			; session 30: er_load's / er_crash's lines
