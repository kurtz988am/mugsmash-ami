#!/usr/bin/env python3
# c4 p3: the race test with the fix: V0 / V7 keep the OLD list (BLTEN clear or not at line 0, COPJMP2 at its end,
# BLTEN set by an inline write as the old r_blten); V9 = the product's list (hold) and r_blten (release).
# 8 configurations: V0H0 V7H0 V9H0 V9H1, then the same with the small shape. usage: p3.py TREE
import sys, re, pathlib
p = pathlib.Path(sys.argv[1]) / "src/bench/race.s"
s = p.read_text()
def sub(name, pat, new, flags=0):
    global s
    s, n = re.subn(pat, lambda m: new, s, flags=flags)
    if n != 1:
        sys.exit(f"p3: edit {name}: {n} matches")
sub("ncfg", r"RC_NCFG\t\t= 6\b", "RC_NCFG\t\t= 8")
sub("cfgs", r"rc_cfgs:\tdc\.b\t0,0, 0,1, 7,0, 0,0, 0,1, 7,0", "rc_cfgs:\tdc.b\t0,0, 7,0, 9,0, 9,1, 0,0, 7,0, 9,0, 9,1")
sub("cshp", r"rc_cshp:\tdc\.b\t0,0,0,1,1,1", "rc_cshp:\tdc.b\t0,0,0,0,1,1,1,1")
sub("creps", r"rc_creps:\tdc\.b\t7,7,7,1,1,1", "rc_creps:\tdc.b\t7,7,7,7,1,1,1,1")
sub("cin", r"\tmove\.w\t#DMAF_BLTEN,MAP_COP_LIST_A\+2[^\n]*\n\tcmp\.b\t#7,rc_var\n\tbne\.s\t\.n7\n\tclr\.w\tMAP_COP_LIST_A\+2[^\n]*\n",
"""	bsr	rc_tail			; a1 = the list's last instruction
.bl:	move.l	CUSTOM+VPOSR,d1		; the list is patched while the copper is far from it
	lsr.l	#8,d1
	and.w	#$1ff,d1
	cmp.w	#30,d1
	blo.s	.bl
	cmp.w	#250,d1
	bhs.s	.bl
	move.w	#DMAF_SETCLR|DMAF_BLTEN,CUSTOM+DMACON	; (the status screen may have left it off)
	move.w	#DMAF_BLTEN,MAP_COP_LIST_A+2	; V0: the OLD list: BLTEN clear at line 0 ...
	move.l	#COPJMP2<<16,(a1)	; ... and COPJMP2 into the chain at its end
	cmp.b	#7,rc_var
	blo.s	.n7
	clr.w	MAP_COP_LIST_A+2	; V7, V9: the first move clears nothing (blitter DMA stays on)
	cmp.b	#9,rc_var
	bne.s	.n7
	move.l	#COP_END,(a1)		; V9: the fix: the list ends in the hold, r_blten releases the chain
""")
sub("start", r"(\tbsr\tbq_start\t+; as r_strobe: COP2LC, COPJMP2\n)",
"\tbsr\tbq_start\t\t; as r_strobe: COP2LC, COPJMP2\n\tmove.l\tST_FRAMES(a4),MAP_R_VARS+RV_RELF\t; (V9: = this frame's release)\n")
sub("blton", r"rc_blton:\n.*?\n\trts\n",
"""rc_blton:
	cmp.b	#9,rc_var
	beq.s	.v9
	move.w	#DMAF_SETCLR|DMAF_BLTEN,DMACON(a6)	; V0, V7: the old r_blten's write
	rts
.v9:	move.l	a5,-(sp)		; V9: the product's release (r_main.s r_blten: one COPJMP2 strobe a frame)
	lea	MAP_R_VARS,a5
	clr.w	RV_WAIT(a5)
	bsr	r_blten
	move.l	(sp)+,a5
	rts

rc_tail:	lea	MAP_COP_LIST_A,a1	; a1 = list A's last instruction: the hold or the old MOVE COPJMP2
.t:	cmp.l	#COP_END,(a1)
	beq.s	.f
	cmp.l	#COPJMP2<<16,(a1)
	beq.s	.f
	addq.l	#4,a1
	bra.s	.t
.f:	rts
""", re.S)
p.write_text(s); print("p3 ok")
