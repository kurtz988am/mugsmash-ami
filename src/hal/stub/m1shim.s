; Mug Smashers Amiga - M2 shim for the M1 HAL (src/hal/hal.s as of milestone 1).
; The M1 HAL calls bg_init at boot and bg_frame at every VERTB, and stores bg_shadow and
; bg_scroll into status block +$10 and +$14. This shim maps them to the M2 renderer API
; (src/hal/m2api.i) without editing hal.s:
;   bg_init   -> r_init, then status block layout version 3
;   bg_frame  -> r_vertb
;   bg_shadow =  address of r_export   (status +$10, layout v3)
;   bg_scroll =  0                     (status +$14, layout v3)
; The M1 HAL has no call to r_tickend: with this shim every snapshot is a VERTB fallback.
; Layout v3 holds only partly: the M1 HAL's tick ring keeps 240 records (count at +$44), so
; +$FC0-$FFF are ring records 236-239, not T2's v3 additions ST_FMEM, ST_AOVR and ST_ROVR;
; readers must ignore those three fields when +$44 says 240.
; tools/build/m2.py includes this file only when the HAL source still calls bg_init
; (--shim auto); a HAL that calls r_init / r_vertb / r_tickend itself needs no shim.

	include	"m2api.i"

bg_shadow	= MAP_R_EXPORT
bg_scroll	= 0

	cnop	0,4
bg_init:
	bsr	r_init
	move.l	#ST_VERSION_M2,STATUS+ST_VERSION
	rts

bg_frame:
	bra	r_vertb
