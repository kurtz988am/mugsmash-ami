; lpic.i (session 35): the loading picture's area, shared by src/boot/lpic.s (MUG.PIC's stage), src/boot/boot.s,
; src/hal/load.s (er_on's bar over it) and tools/build/lpic.py (which builds the area's first PIC_RAW bytes).
; The area lies in display B's bitmap (MAP_BMB; load.s checks it): chip RAM nothing writes from the boot until
; r_init (pf.s), so the picture stays up from the bootblock to er_off.
PIC_AREA	= $15B000		; 8-byte aligned
PIC_COP		= PIC_AREA		; its copper list (lpic.py): the set-up, the 256 colours, planes, sprites off
PIC_BSLOT	= $800			; the bar's slot in the list: an END until er_on writes the bar (load.s er_pb)
PIC_BSLOTN	= 64			; longs
PIC_INT		= PIC_AREA+$900		; the stage's VERTB server (exec Interrupt, 22 bytes; the OS up only)
PIC_SRV		= PIC_AREA+$920		; its code (copied by the stage): COP1LC = PIC_COP
PIC_MASK	= PIC_AREA+$A00		; the bar's dark ring (the 8th plane): PIC_MROWS rows x 40 bytes (lpic.py)
PIC_MROWS	= 10			; the bar's 8 lines and one above, one under
PIC_ZERO	= PIC_AREA+$BF0		; zero longs: the sprites' data
PIC_MAGIC	= PIC_AREA+$BFC		; 'LPIC' (the packed data's last long before the planes)
PIC_PLANES	= PIC_AREA+$C00		; 6 planes, 40 x 256 bytes each, one after the other
PIC_PLSZ	= 40*256
PIC_RAW		= $C00+6*PIC_PLSZ	; the unpacked bytes (61,440 + $C00)
PIC_STACK	= PIC_AREA+PIC_RAW+$1000	; the stage's own stack top (ZX0 needs a few bytes; it was 3 KB for Shrinkler's contexts)
PIC_SIZE	= PIC_RAW+$1000		; the bytes the stage takes (AllocAbs)
PIC_BARY	= 244			; the bar's first line in the picture (its frame: 8 lines; the ring one more each side)
PIC_BX		= 8			; the bar's first byte and bytes (load.s LD_BX, LD_BW: checked there)
PIC_BW		= 24
BOOT_PIC	= $17C			; the bootblock's / the slave's word for the HAL (BOOT_MEML+$7C): PIC_COP or 0
