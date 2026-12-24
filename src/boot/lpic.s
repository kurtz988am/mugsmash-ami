; Mug Smashers Amiga - MUG.PIC: the loading picture's stage (session 35). Built by tools/build/lpic.py:
;   vasmm68k_mot -Fbin -m68000 -I src/hal -I tools/src-ext/unzx0_68000 -I <the packed data's dir> -o MUG.PIC src/boot/lpic.s
; Disk 1's bootblock (boot.s LPIC) reads this file into its chip buffer before MUG.PRG and calls its first byte with
; the OS up (A6 = ExecBase); the WHDLoad slave (src/whd/mug.s) calls it with A6 = 0 (no OS). Position-independent.
; It unpacks the area's PIC_RAW bytes (src/hal/lpic.i: the copper list, 'LPIC', 6 planes) to PIC_AREA and shows them:
; the copper on the list, bitplanes on, sprites off. With the OS: AllocAbs(PIC_SIZE, PIC_AREA) first (taken: no
; picture), Forbid over the unpacking (its own stack in the area), and a VERTB server (priority -60, after graphics')
; that puts COP1LC back on the list every frame, so the OS's own display cannot come back while the bootblock reads
; MUG.PRG; the OS stops with it (boot.s: Disable, Supervisor) and the list runs on (boot.s keeps DMAEN, BPLEN, COPEN)
; until er_off (src/hal/load.s) before r_init.
; Out: D0 = PIC_COP (shown) or 0 (not). All other registers kept.
	include	"lpic.i"
LVO_Forbid	= -132
LVO_Permit	= -138
LVO_AddIntServer = -168
LVO_AllocAbs	= -204
LVO_CacheClearU	= -636
LIB_VERSION	= 20
INTB_VERTB	= 5
NT_INTERRUPT	= 2

lpic:	movem.l	d1-d7/a0-a6,-(sp)
	move.l	a6,d0
	beq.s	.unp
	move.l	#PIC_SIZE,d0
	lea	PIC_AREA,a1
	jsr	LVO_AllocAbs(a6)
	tst.l	d0
	beq	.none
	jsr	LVO_Forbid(a6)
.unp:	move.l	sp,a5
	lea	PIC_STACK,sp
	lea	data(pc),a0
	lea	PIC_AREA,a1
	bsr	zx0_decompress		; ZX0 (session 36, deferred 289: Shrinkler took 2-4 s here, about 18 s on a TF1260);
					; trashes d0-d1/a0-a1 only
	move.l	a5,sp
	lea	$dff000,a4
	move.l	a6,d0
	beq.s	.show
	lea	PIC_INT,a1		; the VERTB server: its node and code in the area (the bootblock reads over this file)
	clr.l	(a1)+			; LN_SUCC
	clr.l	(a1)+			; LN_PRED
	move.w	#(NT_INTERRUPT<<8)|(-60&$ff),(a1)+	; LN_TYPE, LN_PRI
	clr.l	(a1)+			; LN_NAME
	clr.l	(a1)+			; IS_DATA
	move.l	#PIC_SRV,(a1)		; IS_CODE
	lea	srv(pc),a0
	lea	PIC_SRV,a1
	moveq	#(srve-srv)/2-1,d0
.c:	move.w	(a0)+,(a1)+
	dbf	d0,.c
	cmp.w	#37,LIB_VERSION(a6)
	blo.s	.show
	jsr	LVO_CacheClearU(a6)	; the planes and the list in memory (040 / 060 copyback), the server's code
.show:	move.w	#$0020,$96(a4)		; sprites off
	move.l	#PIC_COP,$80(a4)	; COP1LC
	move.w	d0,$88(a4)		; COPJMP1
	move.w	#$8380,$96(a4)		; DMAEN, BPLEN, COPEN
	move.l	a6,d0
	beq.s	.ok
	moveq	#INTB_VERTB,d0
	lea	PIC_INT,a1
	jsr	LVO_AddIntServer(a6)
	jsr	LVO_Permit(a6)
.ok:	move.l	#PIC_COP,d0
.out:	movem.l	(sp)+,d1-d7/a0-a6
	rts
.none:	moveq	#0,d0
	bra.s	.out

; the VERTB server (copied to PIC_SRV): COP1LC back on the picture's list (the copper starts there at each frame's
; top), whatever the OS wrote; no COPJMP1 (a late server would restart the list mid-screen)
srv:	move.l	#PIC_COP,$dff080	; COP1LC
	moveq	#0,d0			; Z set: the chain goes on
	rts
srve:

	include	"unzx0_68000.S"		; tools/src-ext/unzx0_68000 (Emmanuel Marty, zlib licence), unmodified
	cnop	0,2
data:	incbin	"lpic.zx0"		; tools/bin/zx0 (format v2)
	even
