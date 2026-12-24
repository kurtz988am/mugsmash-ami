; Mug Smashers Amiga - HAL core (A1200: 68EC020-68060, AGA, 2 MB chip RAM).
; Boots the patched original 68000 program at its native addresses and drives it from the
; Amiga vertical blank. Design, memory map and status block: docs/hal.md.
;
; Two builds share this file:
; - M2 (tools/build/m2.py, which defines M2_BUILD in m1cfg.i): the game constants come from
;   the generated chip-RAM map m2map.i; the renderer is r_main (src/hal/r_main.s) with the
;   calls r_init (boot), r_vertb (every VERTB, after the body) and r_tickend (tick end, before
;   the STOP wait); a VERTB handler whose body releases the next tick while r_tickend plans
;   ends in r_yield (the planning is suspended, the tick starts); status block layout
;   version 3 (+$10 = r_export, +$E0-$FC renderer fields, +$FC0 the fast-RAM ranges exec
;   listed at boot, +$FF8/+$FFC overrun counters). docs/hal.md sections 4 and 10.
; - M1 (tools/build/m1.py): literal constants, bg_init / bg_frame, status layout version 2.
;
; Generated includes (build/m1/gen or the M2 build's work directory, gitignored):
;   m1cfg.i   configuration equates (input base words, scenario/BG/debug switches)
;   m1data.i  the renderer includes, the scripted-input table and the packed blobs
; Assemble: vasmm68k_mot -Fbin -m68020 -I <gen> -I src/hal -I <shrinkler decrunchers>
;
; Payload contract (docs/toolchain.md): loaded at LOADADDR by the bootblock, entered at
; LOADADDR+8 in supervisor mode, SR=$2700, all DMA and interrupts off, VBR=0, D0=AttnFlags;
; the bootblock leaves exec's memory list at BOOT_MEML (src/boot/boot.s).

	machine	68020
	include	"m1cfg.i"
	ifnd	M4_DIAG			; s8t1d: the blink recorder disk (1 = on; build/perf/m4b/s8t1d_note.md)
M4_DIAG	= 0
	endc
; M7 speed work, candidate C1 (the next render's snapshot beside the running blit chain; docs/m7-ceiling.md 9.21,
; build/m7/opt/c1_premise.md Q5): --define M7O_C1=n builds its stages S1..Sn. Decision 90: m2.py adds M7O_C1=5 to the playable build (--define M7O_C1OFF: off); a scenario build takes it by --define only.
; 1: r_wswap compares the waiting render's id, r_blten counts its running chain; 2: r_pal's conversion and links in
; a late step before r_list; 3: pf_commit split (the view's flag / the cell cache's release); 4: r_echk says yes at
; the chain's START: the snapshot and spr_prefetch run beside the chain, the planning waits for its end (r_c1b).
; (m2api.i sets C1_S1..C1_S4 from it, only where early planning is built: R_EP.)
; M7 speed work (build/m7/opt/plan.md F1): M7OPT = the renderer optimisations; every old path stays under its
; else. tools/build/m2.py defines it for the playable build (not with --define M7O_OFF=1); a bench, timing or
; scenario copy takes --define M7OPT=1 (the reference ADFs are built without it). Each step has its sub-switch,
; on under M7OPT unless its M7O_NO_<step> is defined (so that a step can be measured alone).
	ifd	M7OPT
	ifnd	M7O_NO_STATS
M7O_STATS	= 1			; C3a: no spr_stats where nothing reads its fields (spr.s)
	endc
	ifnd	M7O_NO_STAMPS
M7O_STAMPS	= 1			; C3b: no VERTB stamps that the build never reads (hal.s)
	endc
	ifnd	M7O_NO_DECJ
M7O_DECJ	= 1			; C6a: a render's sprite tile decode jobs in one call (gfx.s gfx_decjobs)
	endc
	ifnd	M7O_NO_FLIP
M7O_FLIP	= 1			; C5: a tile's x flip from its cached twin, no decode (spr.s .tw, gfx.s gfx_fliprows)
	endc
	ifnd	M7O_NO_BQE
	ifnd	CEIL_P6
M7O_BQE		= 1			; C8: a leaner bq_e_object, the same blocks (blit.s; not the 6-plane ceiling disk)
	endc
	endc
	ifnd	PF_SHADOW
PF_SHADOW	= 2			; deferred 221 (decision 35): pf_snap copies only the tilemap rows a render can read
	endc				; (pf.s; an explicit --define PF_SHADOW=1 keeps the old copy of both VRAM pages)
	ifnd	PF_BANDSOFF
	ifnd	BENCH			; (not in the measuring bench: it shows no title, and its chip build has no room for it)
PF_BANDS	= 1			; deferred 124 (hw23's X1 b): the title logo's two views in each picture, faded (pf.s pf_bands, r_main.s r_fdb;
	endc				; with PF_SHADOW = 2 only; --define PF_BANDSOFF: one view a picture, as before)
	endc
	endc
	ifd	KEEP_UNITS		; fk2 (K4): the SOUND TEST's songs from the kept units (load.s ka_kind / ka_tf /
	ifd	SND_SET			; ka_sb) where the page is (not SND_MEAS) and the room is (not the BANK_TEST chain
	ifnd	SND_MEAS		; set, not the LD_SUSPLOG diagnostics)
	ifnd	BANK_TEST
	ifnd	LD_SUSPLOG
KA_SNDT		= 1
	ifnd	KA_ATTOFF		; hw26 Q1 (the author's hybrid, session 33 continued): the attract's demo song from a
KA_ATT		= 1			; kept unit when unit A's set lacks it (load.s ka_atq / ka_atl); else silent as before
	endc
	endc
	endc
	endc
	endc
	endc

	ifd	M2_BUILD
	include	"m2map.i"
	include	"lpic.i"		; session 35: the loading picture's area (MUG.PIC, load.s er_on)
; game and HAL constants: build symbols of the chip-RAM map (fast-RAM readiness, m2-design 15)
LOADADDR	= MAP_LOADADDR		; payload load address (HAL code and data from here)
BOOT_STACK	= MAP_BOOT_STACK	; boot stack: top of the arcade work RAM, free until the
					; game's reset code runs (it sets its own SSP)
STATUS		= MAP_STATUS		; status block (read by the harness from chip-RAM dumps)
SPRBUF		= MAP_SPRBUF		; sprite RAM buffer (target of patch A1)
SPRBUF_SIZE	= MAP_SPRBUF_SIZE
GAME_RESET	= MAP_GAME_RESET	; reset entry (image base + $11A)
GAME_VBLANK	= MAP_GAME_VBLANK	; vblank body (image base + $102, ends with RTE)
GAME_WRAM	= MAP_GAME_WRAM		; A5 of the game
GAME_TICKFLAG	= MAP_GAME_TICKFLAG	; main-loop vblank flag, offset from A5
ARC_INPUTS	= MAP_ARC_INPUTS	; IN0..IN3, active low
ARC_VRAM	= MAP_VRAM		; VRAM 0, gap, VRAM 1 and the stray-write page
ARC_VRAM_SIZE	= MAP_VRAM_SIZE
ARC_SCROLL	= MAP_ARC_SCROLL
ARC_PALETTE	= MAP_ARC_PALETTE
ARC_LATCH	= MAP_ARC_LATCH
	else
LOADADDR	= $100800		; payload load address (HAL code and data from here)
BOOT_STACK	= $1D0000		; boot stack: top of the arcade work RAM, free until the
					; game's reset code runs (it sets its own SSP)
STATUS		= $1FF000		; status block (read by the harness from chip-RAM dumps)
SPRBUF		= $1D0000		; sprite RAM buffer (target of patch A1)
SPRBUF_SIZE	= $4000

; arcade program entry points (native addresses, docs/analysis/code-map.md section 7.1)
GAME_RESET	= $00011A		; reset entry
GAME_VBLANK	= $000102		; vblank body (ends with RTE)
GAME_WRAM	= $1C0000		; A5 of the game
GAME_TICKFLAG	= $17AC			; main-loop vblank flag, offset from A5
ARC_INPUTS	= $180000		; IN0..IN3, active low
ARC_VRAM	= $080000
ARC_VRAM_SIZE	= $4000
ARC_SCROLL	= $0C0000
ARC_PALETTE	= $100000
ARC_LATCH	= $140000
	endc
ARC_PALETTE_SIZE = $600
BOOT_MEML	= $000100		; bootblock's copy of exec's memory list (src/boot/boot.s):
					; 'MEML', count.w, 0.w, then count x (attributes.l, lower.l,
					; upper.l); read before the image is unpacked over it
BOOT_MEML_MAX	= 8
BOOT_FSIZE	= BOOT_MEML+$6C		; FAST_MMU: the bytes the bootblock got (boot.s; read by fast_boot only)
BOOT_FBASE	= BOOT_MEML+$68		; fast profile: address of the FAST_ALLOC bytes the bootblock got from
					; exec, AllocMem(MEMF_FAST) (src/boot/boot.s), 0: none

; custom chip registers (offsets from $dff000)
CUSTOM		= $dff000
DMACONR		= $002
VPOSR		= $004
JOY0DAT		= $00a
JOY1DAT		= $00c
POTINP		= $016
INTREQR		= $01e
POTGO		= $034
DMACON		= $096
INTENA		= $09a
INTREQ		= $09c
BPLCON0		= $100
BPLCON3		= $106
COLOR00		= $180
FMODE		= $1fc
CIAA_PRA	= $bfe001
CIAA_DDRA	= $bfe201		; c32a: pin 6 as the CD32 pad's clock
CIAA_TBLO	= $bfe601		; s4a (M4 S4, design 8.3): timer B = the keyboard handshake's 90 us
CIAA_TBHI	= $bfe701
CIAA_SDR	= $bfec01		; the keyboard's serial data
CIAA_ICR	= $bfed01
CIAA_CRA	= $bfee01		; bit 6: serial port output = the handshake (data line low)
CIAA_CRB	= $bfef01
KEY_HS		= 64			; timer B ticks of the handshake (E clock 709,379 Hz: 90 us; >= 85 us)

; M4 settings block (design 12.1, D10; playable build only): 64 bytes in the INPUT page, chip RAM in both
; profiles. +0..+39 the settings (defaults built in: m2.py --scheme, --port1; no saving: Q8), +40..+63 the
; input and flow state, cleared at the takeover. [p]: p = 0 player 1 (port 2), 1 player 2 (port 1).
SET_BASE	= ARC_INPUTS+8
SET_MAGIC	= 0			; long, the letters MSET
SET_VER		= 4			; byte, layout version 1
SET_FLAGS	= 5			; byte, reserved (0)
SET_SCHEME	= 6			; byte [p]: buttons 1, 2 or 3 (8.6; 3 = the pins as wired)
SET_DEV		= 8			; byte [p]: 0 auto (port 1: counted only while player 2 is in), 1 joystick
SET_DIPS	= 10			; 6 bytes: the DIP choices (S5, S6), 0
SET_KEYS	= 16			; 19 bytes: the key codes (S4, S7), 0
SET_CHECK	= 36			; word, 0 (no saving)
SET_HOLD	= 38			; byte: 1 button, fire held this many bodies = the fourth move (s3d), 20
SET_PAD		= 39			; byte, bit p: port p answered as a CD32 pad in its last protocol run (c32a)
SET_LATCH	= 40			; word [p]: Start rule latch: 0 none, else his state word + 1 at the press
SET_RAW		= 44			; byte [p]: this body's port: bits 0-3 R L U D, 4 fire, 5 pin 9, 6 pin 5 (1 = on); a CD32 pad: pad_cd32
SET_PREV	= 46			; byte [p]: the last body's SET_RAW
SET_SCH		= 48			; 4 bytes [p]: the scheme's state (s3c)
SET_FLOW	= 56			; 8 bytes: the flow state (S5)
SET_SIZE	= 64
SET_CRED	= SET_DIPS		; byte: s5a, the credits N written as the game leaves attract (10.1; 19 Q2: 1-6)
SET_LIVES	= SET_DIPS+1		; byte: s6a, the options' LIVES, 1-4 (MAME's Lives; s6b drives A5+$17D0)
SET_DIFF	= SET_DIPS+2		; byte: s6a, the options' DIFFICULTY, 0-3 = MAME's Very Easy, Easy, Hard, Very Hard
SET_MUS		= SET_DIPS+3		; byte: s4m1 (M5 B6), the SOUND page's MUSIC: 0 OFF, 1-4 (4 = the set's own balance)
SET_EFX		= SET_DIPS+4		; byte: s4m1, EFFECTS (the phrases): 0 OFF, 1-4
SET_DEMO	= SET_DIPS+5		; byte: s4m1, DEMO SOUND: 0 OFF, 1 ON (the arcade's switch, A5+$17D6)
SET_FILT	= SET_KEYS+19		; byte: s4m1, FILTER (CIA-A PRA bit 1, the power LED): 0 OFF, 1 ON
FL_ST		= SET_FLOW		; byte: s5a, the flow state (9.1): FL_ATTRACT, FL_MENU (the start screen), FL_GAME
FL_ANY		= SET_FLOW+1		; byte: s5a, the last body's buttons of both ports and keys of both sets (0 = none)
FL_ATTRACT	= 0
FL_MENU		= 1
FL_GAME		= 3
FL_MS		= SET_FLOW+2		; byte: s5b, the menu's state (hal_menu): 0 draw, 1 the menu, 2 options, 3 starting, 4 join (s5c), 5 redefine, 6 the start's hold (s10i2)
FL_CUR		= SET_FLOW+3		; byte: s5b, the menu's cursor: 0 START GAME, 1 OPTIONS
FL_PRV		= SET_FLOW+4		; byte [p]: s5b, his port | keys at the menu's last pass
FL_T0		= SET_FLOW+6		; word: s5b, ST_VBL's low word at the menu's last press (the idle time)
FL_HU		= FL_T0			; byte [p]: s5d, in a game (FL_T0 is the menu's): the continue countdown's hurry,
					; bit 7 = his tap set down in the last body, bits 0-6 = Button 1 bodies left
HURRY_T		= 25			; s5d: a tap = Button 1 held 25 bodies = one count (S1 C4; 19 decision 14)
; s4a: the raw key state, 128 bits after the settings block (INPUT page, chip RAM): bit (c & 7) of byte
; KEY_BASE + (c >> 3) = raw key code c is down. Written only by hal_lev2 (codes $00-$67; $F9 / $FA clear it).
KEY_BASE	= SET_BASE+SET_SIZE
KEY_SIZE	= 16
; s4b: the keyboard state and the inverse table after the bitmap (set by hal_keybuild).
KEY_CUR		= KEY_BASE+KEY_SIZE	; byte [p]: this body's keys, bits 0-7 R L U D, Buttons 1-3, Start (1 = down)
KEY_PRV		= KEY_CUR+2		; byte [p]: the last body's KEY_CUR
KEY_FIXP	= KEY_CUR+4		; byte: the last body's fixed keys down: bit 0 pause, bit 1 quit
KEY_PAUSE	= KEY_CUR+5		; byte: nonzero = paused (the vblank body withheld, C8)
KEY_INV		= KEY_CUR+6		; 104 bytes: raw code $00-$67 -> 8p + IN bit, $FF none
	ifnd	SET_D_SCHEME1		; built-in defaults: m2.py writes them (these for other builds)
SET_D_SCHEME1	= 1			; s3d2: 1 button (design 19 Q4)
	endif
	ifnd	SET_D_SCHEME2
SET_D_SCHEME2	= 1
	endif
	ifnd	SET_D_PORT1
SET_D_PORT1	= 1			; s9i: JOYSTICK (Lead state 48)
	endif
	ifnd	SET_D_CREDITS
SET_D_CREDITS	= 3			; s5a (19 Q2)
	endif
	ifnd	SET_D_HOLD
SET_D_HOLD	= 20			; s3d (lead default; s3a: 16-25)
	endif
SCH_W		= 3			; 2 buttons: a lone button is sent on its 3rd body (the pair window)
	ifnd	POT_K
POT_K		= 2			; pot pins count from this body on (POTGO hazard, design 7.1 a; S8 sets K)
	endif

IRQ_TIMEOUT	= 20000			; replay builds: frames owed while a breakpoint body is due
					; before the replay counts as out of sync (M1: 100; raised for
					; slowed replay builds and the emulated 68040/68060)
CCK_LINE	= 227			; PAL colour clocks per line
CCK_FRAME	= 313*227		; PAL colour clocks per (long, non-interlaced) frame

; ---- status block layout (offsets from STATUS) ----
ST_MAGIC	= $00			; 'MUG1'
ST_FRAMES	= $04			; VERTB count since the HAL enabled it (boot included)
ST_VBL		= $08			; game vblank bodies started since the game's reset entry
ST_TICKS	= $0C			; logic ticks completed (main-loop passes)
ST_BGSHADOW	= $10			; address of the renderer's layer-1 VRAM shadow (0: none)
ST_BGSCROLL	= $14			; address of the renderer's effective scroll (0: none)
ST_CRASH	= $18			; 'CRSH' after an error exception, else 0
ST_CR_VEC	= $1C			; exception vector number
ST_CR_PC	= $20			; stacked PC
ST_CR_SR	= $24			; stacked SR (low word)
ST_CR_ADDR	= $28			; fault address (format $A/$B) or instruction address
					; (format 2), else 0
ST_CR_FMT	= $2C			; stacked format/vector word (low word)
ST_CR_SP	= $30			; address of the exception frame
ST_CR_VBL	= $34			; ST_VBL at the time of the crash
ST_CR_FRAMES	= $38			; ST_FRAMES at the time of the crash
ST_CR_A0	= $3C			; A0 at the time of the crash
; measurement and debug area (+$40 onward)
ST_RCOUNT	= $40			; tick records written (record i at ring slot i mod RING_N)
ST_RN		= $44			; ring capacity (records)
ST_RADDR	= $48			; ring address
ST_RSIZE	= $4C			; record size (bytes)
ST_HALT_AT	= $50			; harness: halt before the vblank body when ST_VBL equals this
ST_HALTED	= $54			; HAL sets 1 while halted; the harness clears it to resume
					; (fast profile: first 2, while fast_mirror runs)
ST_ATTN		= $58			; AttnFlags from the bootblock
ST_UNEXP	= $5C			; unexpected interrupts (levels 1,2,4-7, spurious); and r_c1z's limit and r_wswap's (r_main.s, decisions 97, 98)
ST_HAL_SUM	= $60			; sum of whole-VERTB-handler cost (colour clocks)
ST_HAL_MAX	= $64			; maximum of it
ST_BODY_SUM	= $68			; sum of the game vblank body cost (inside the handler)
ST_BODY_MAX	= $6C			; maximum of it
ST_NMEAS	= $70			; number of game-mode VERTB handlers measured
ST_BGF_SUM	= $74			; sum of bg_frame cost
ST_BGF_MAX	= $78			; maximum of it
ST_OVERRUN	= $7C			; VERTBs that arrived while a logic tick was running
ST_BOOTFR	= $80			; ST_FRAMES at the jump to the game's reset entry
ST_IN01		= $84			; IN0:IN1 last written
ST_IN23		= $88			; IN2:IN3 last written
ST_FLAGS	= $8C			; build flags: bit0 scenario, bit1 BG renderer, bit2 debug halt,
					; bit3 forced first vblank (FORCE_VBL > 0), bit4 lockstep pacing,
					; bit5 interrupt points (IRQPTS, the exact replay; read by
					; tools/build/m1run.py speed). Bits 6-31 are 0
ST_T0		= $90			; timestamp (colour clocks) of the jump to the reset entry
ST_MAXV		= $94			; highest beam line seen by the timestamp routine
ST_OWN_MAX	= $98			; maximum HAL-own cost (handler minus body minus bg_frame)
ST_VERSION	= $9C			; status block layout version
ST_PACE_LATE	= $A0			; pacing builds: ticks the Amiga ended later than the arcade
ST_PACE_LATE1	= $A4			; pacing builds: first such tick index + 1 (0: none)
ST_FIRSTV	= $A8			; 3 longs: entry times of the first 3 game VERTB handlers,
					; colour clocks after the jump to the reset entry
ST_CAL_N	= $B4			; calibration: empty ticks measured
ST_CAL_MIN	= $B8			; calibration: minimum busy of an empty tick (colour clocks)
ST_CAL_MAX	= $BC			; calibration: maximum
ST_CAL_SUM	= $C0			; calibration: sum
ST_IRQ_FAIL	= $C4			; exact-lockstep builds: first vbl+1 at which the replay of the
					; arcade's interrupt points lost sync (0: none)
ST_IRQ_BP	= $C8			; bodies delivered at a breakpoint (busy arcade interrupt points)
ST_IRQ_MISS	= $CC			; breakpoint hits that did not match (stepped over)
ST_IRQ_N	= $D0			; interrupt-point table entries
ST_DEBT		= $D4			; Amiga frames minus bodies delivered (signed)
ST_CLKBACK	= $D8			; timestamps that came out lower than the previous one
ST_CLKBACKMAX	= $DC			; largest such backward step (colour clocks)
ST_RING		= $100			; tick ring: RING_N records of RREC bytes
RREC		= 16
	ifd	M2_BUILD
ST_FMEM		= $FC0			; v3: fast-RAM ranges exec listed at boot (64 bytes):
ST_FMEM_MAGIC	= ST_FMEM+0		;   'FMEM' (0: no list from the bootblock)
ST_FMEM_N	= ST_FMEM+4		;   w fast ranges recorded, w memory headers exec listed
ST_FMEM_R	= ST_FMEM+8		;   6 x (lower.l, upper.l): MEMF_FAST headers, exec order
ST_FMEM_MAX	= 6
	ifd	FASTPROF
ST_FBASE	= $14			; fast profile: fast-RAM address of the copy of LOADADDR (0: runs
					; in place). The long is ST_ZERO14 in chip builds
ST_FIMG		= $FA0			; fast profile, FAST_MMU: physical address of the image copy that the MMU maps
					; $000000-$07FFFF to (fast_mmu; 0: the image runs from chip RAM); after the ring
	ifnd	FAST_CACHE
FAST_CACHE	= 0			; m2.py defines it only when not 0
	endc
	ifd	FAST_MMU
FAST_CWIN	= 1			; fast_cwin: FAST_CACHE's windows, also with FAST_CACHE 0 (fast_mmu needs them)
	else
	ifne	FAST_CACHE
FAST_CWIN	= 1
	endc
	endc
ST_FC		= $FB0			; fast profile (fast_mirror); the tick ring ends at ST_FPEEK (234 records, chip 236):
ST_FC_MAGIC	= ST_FC+0		;   'FCK1' mirrored and checked against the poison (debug-halt
					;   builds), 'FCMR' mirrored only, 0 no mirror made yet
ST_FC_HITS	= ST_FC+4		;   longs of the old chip locations without the poison (sum)
ST_FC_FIRST	= ST_FC+8		;   address of the first of them (0: none)
ST_FC_MASK	= ST_FC+12		;   w regions mirrored (m2.py FAST_BITS), w mirrors made
ST_FPEEK	= $FA8			; fast profile, a game region moved: 'PEEK', w BG scroll X, b players byte, b 0
					;   of the game (hal_vb_game, each VBL; the harness reads chip RAM only)
	endc
ST_AOVR		= $FF8			; v3: replay builds: Amiga-only overruns, i.e. VERTBs whose body
					; the arcade ran while its main loop waited, owed because the
					; Amiga's main loop was still busy (0 in other builds)
ST_ROVR		= $FFC			; v3: VERTBs that found the next tick released but the main
					; thread still in the renderer's tick-end step (r_tickend)
	ifd	FASTPROF
RING_N		= (ST_FPEEK-ST_RING)/RREC	; 234
	else
RING_N		= (ST_FMEM-ST_RING)/RREC	; 236 (v3)
	endc
	else
RING_N		= ($1000-ST_RING)/RREC	; 240
	endc
; tick record: +0 tick index, +4 ST_VBL at the tick end, +8 busy colour clocks (tick
; start to tick end minus interrupt time inside), +12 bits 0-23 interrupt colour clocks
; inside the tick, bits 24-30 number of interrupts inside, bit 31 perturbed (halted).

; Every term is 0 or 1 before its shift. The assembler gives -1 for a true comparison: without
; the "&1", FORCE_VBL > 0 set bits 3 to 31 (the word read $FFFFFFFA on the playable disks; item 77).
; The other five are written as 0 or 1 by tools/build/m1.py and m2.py.
GAME_DSTEP	= $17B2			; s8f2: the attract demo's step flag (A5)
FLAGS		= (HAS_SCENARIO)|(HAS_BG<<1)|(DEBUG_HALT<<2)|(((FORCE_VBL>0)&1)<<3)|(PACE<<4)|(IRQPTS<<5)

; HAL_BEAM Dn,Dm,An: Dn.l = beam line, read twice until both reads agree on the line (a
; single move.l of VPOSR/VHPOSR tears across lines 255/256 and 312/0). An = CUSTOM.
HAL_BEAM	macro
.r\@:	move.l	VPOSR(\3),\1
	move.l	VPOSR(\3),\2
	eor.l	\1,\2
	and.l	#$0001ff00,\2
	bne.s	.r\@
	lsr.l	#8,\1
	and.l	#$1ff,\1
	endm

	ifd	M2_BUILD
	include	"m2api.i"		; renderer interfaces (r_*, status block v3)
	endc

	org	LOADADDR
	dc.b	'MUGP'
	dc.l	LOADADDR
hal_entry:				; LOADADDR+8
	bra.w	hal_boot

; ---------------------------------------------------------------- hal_tick_end
; Fixed address LOADADDR+12: the patched main loop calls it with `jsr abs.L` in place of its
; 6-byte "arm the vblank flag" store (patch H1). Performs that store and closes the tick.
hal_tick_end:
	move.w	sr,-(sp)
	move.w	#$2700,sr
	ifd	MARK_HOOKS
	bra.s	.te1
; the mark vector (patch kind mark of m2_patches.tsv): slot n at MAP_MARK_VEC + 6 n, called
; with "jsr abs.L" from the game's routines that write sprite RAM (the mark hooks below)
	jmp	(hal_mk_clr).l		; 0 clear routine: its blocks
	jmp	(hal_mk_meta).l	; 1 metasprite routine: its blocks
	jmp	(hal_mk_upl).l		; 2 upload: the entries it touches
	jmp	(hal_mk_txt).l		; 3 text routine, per entry: its block
	jmp	(hal_mk_a1).l		; 4 address to a1: everything
	jmp	(hal_mk_a3).l		; 5 address to a3: everything
	jmp	(hal_mk_fill).l	; 6 address pushed: everything
.te1:
	ifne	(.te1-hal_tick_end-8-6*7)|(MAP_MARK_VEC-LOADADDR-20)
	fail	"the mark vector must be 7 slots at LOADADDR+20 = MAP_MARK_VEC (patch kind mark)"
	endc
	endc
	ifd	CEIL_BOT
	move.w	d5,bot_cnt+B_D5		; M7 s8: main's phase (D5) and scene (D6) at the tick, for the bot
	move.w	d6,bot_cnt+B_D6
	endc
	movem.l	d0-d2/a0-a1,-(sp)
	lea	CUSTOM,a0
	bsr	hal_now			; d0 = tick end
	lea	STATUS,a1
	move.l	d0,d1
	sub.l	hal_tick_t0(pc),d1	; elapsed since the tick started
	move.l	hal_irq_acc(pc),d2
	sub.l	d2,d1			; minus interrupt time inside the tick
	move.l	d1,hal_last_busy	; (r_main: the overlap mode's tick prediction)
	ifd	CEIL
	add.l	d1,MS_BLK+MS_LGS	; c7b3: the logic's sum and ticks (CEILING page)
	addq.l	#1,MS_BLK+MS_LGN
	endc
	move.l	hal_ring_ptr(pc),a0
	move.l	ST_TICKS(a1),(a0)+
	move.l	ST_VBL(a1),(a0)+
	move.l	d1,(a0)+
	cmp.l	#$ffffff,d2
	bls.s	.clamp
	move.l	#$ffffff,d2
.clamp:	move.l	hal_irq_n(pc),d1
	cmp.l	#127,d1
	bls.s	.nok
	moveq	#127,d1
.nok:	ror.l	#8,d1			; bits 24-30
	or.l	d1,d2
	tst.b	hal_perturbed
	beq.s	.np
	bset	#31,d2
.np:	move.l	d2,(a0)+
	cmp.l	#STATUS+ST_RING+RING_N*RREC,a0
	blo.s	.nw
	lea	STATUS+ST_RING,a0
.nw:	move.l	a0,hal_ring_ptr
	addq.l	#1,ST_RCOUNT(a1)
	st	hal_idle		; the tick's work is done: the main loop now waits
	sf	hal_perturbed
	ifne	PACE
	tst.b	hal_calib
	bne.s	.arm
	; lockstep pacing (test builds): arm the flag only once as many vblank bodies have
	; started as on the arcade at the end of this tick (MAME reference ticks.csv)
	move.l	ST_TICKS(a1),d0
	cmp.l	#PACE_N,d0
	bhs.s	.arm
	lea	pace_table,a0
	move.l	(a0,d0.l*4),d1		; bodies started at the arcade's tick end
	cmp.l	ST_VBL(a1),d1
	bhs.s	.wait
	addq.l	#1,ST_PACE_LATE(a1)	; the Amiga finished this tick later than the arcade
	tst.l	ST_PACE_LATE1(a1)
	bne.s	.arm
	move.l	d0,ST_PACE_LATE1(a1)
	addq.l	#1,ST_PACE_LATE1(a1)	; tick index + 1
	bra.s	.arm
.wait:	move.w	20(sp),sr		; the caller's interrupt mask while waiting
.w:	cmp.l	ST_VBL(a1),d1
	bhi.s	.w
	move.w	#$2700,sr
	endif
.arm:
	ifne	M4_DIAG
	bsr	dg_key			; s8t1d: F10 / F9 -> save the ring (never returns)
	endc
	ifeq	HAS_SCENARIO
	tst.b	hal_dcall		; s8f2: called as the demo's step end (hal_step_end)?
	beq.s	.am
	sf	hal_dcall
	st	hal_dstep		; in a step loop: late bodies keep the script's timers
	move.w	#1,GAME_DSTEP(a5)	; the demo's instruction this hook replaces
	bra.s	.am2
.am:	sf	hal_dstep		; main's loop runs: no step loop
	addq.b	#1,hal_mtick		; s8t2x: main's tick ends (key_scan's P / Esc gate)
	endif
	move.w	#1,GAME_TICKFLAG(a5)	; the instruction this hook replaces
	ifeq	HAS_SCENARIO
.am2:
	endif
	addq.l	#1,ST_TICKS(a1)
	st	hal_armed
	ifne	IRQPTS
	tst.b	hal_irqpts_on
	beq.s	.ia
	move.l	hal_irq_ptr(pc),a0
	move.l	(a0),d0
	cmp.l	ST_VBL(a1),d0
	bne.s	.ia
	bsr	hal_irq_fail		; the arcade ran the due body inside this tick: lost sync
.ia:
	endif
	movem.l	(sp)+,d0-d2/a0-a1
	ifd	M2_BUILD
	; the renderer's tick-end step: snapshot, planning, BLTEN on (interrupts enabled; it
	; masks VERTB itself while it reads the game state). Before any owed body runs. A body
	; that releases the next tick meanwhile suspends the planning (r_yield): r_tickend then
	; returns at once.
	move.w	#$2300,sr
	st	hal_inrt
	bsr	r_tickend
	sf	hal_inrt
	move.w	#$2700,sr
	endc
	ifne	IRQPTS
	tst.b	hal_irqpts_on
	beq.s	.ib
	tst.l	hal_debt
	ble.s	.ib
	move.w	#$8004,CUSTOM+INTREQ	; a frame is owed: run the body now (SOFTINT)
.ib:
	endif
	; wait for the vblank body that releases the main loop: STOP keeps the CPU off the chip
	; bus meanwhile (the blitter runs at full speed). The test and the STOP are atomic: a
	; VERTB that arrives in between is taken by the STOP itself.
.slp:	ifeq	HAS_SCENARIO
	tst.b	hal_dstep		; s8f2: a demo step's wait: its flag
	beq.s	.s1m
	tst.w	GAME_DSTEP(a5)
	bra.s	.s1
.s1m:	tst.w	GAME_TICKFLAG(a5)
.s1:
	else
	tst.w	GAME_TICKFLAG(a5)
	endif
	beq.s	.rel
	ifd	M2_BUILD
	ifne	R_EP			; early planning built (m2api.i: R_EARLY and R_YIELD)
	; early planning (r_main.s): the tick has ended, or an interrupt ended the STOP, and the
	; tick is not released. If the pending render's chain has ended (its last copper
	; instruction raises the wake-up interrupt, which ends the STOP), the next render's
	; snapshot and planning start now, as at a tick end: a body that releases the tick
	; suspends the planning (r_yield) and r_early returns at once.
	move.w	#$2300,sr
	st	hal_inrt
	bsr	r_early
	sf	hal_inrt
	move.w	#$2700,sr
	ifeq	HAS_SCENARIO
	tst.b	hal_dstep		; s8f2: a demo step's wait: its flag
	beq.s	.s2m
	tst.w	GAME_DSTEP(a5)
	bra.s	.s2
.s2m:	tst.w	GAME_TICKFLAG(a5)
.s2:
	else
	tst.w	GAME_TICKFLAG(a5)
	endif
	beq.s	.rel
	endc
	endc
	stop	#$2000
	move.w	#$2700,sr
	bra.s	.slp
.rel:
	ifd	C1M
	jsr	c1m_rel			; C1M: the released tick starts here: its beam line
	endc
	move.w	(sp)+,sr
	rts
	ifeq	HAS_SCENARIO
; hal_step_end (s8f2): the attract demo's two step-loop arms ($01D9C6, $01DF12: `move.w #1,$17B2(a5)`
; then a spin) call it with `jsr abs.L` (hal_menupatch, playable build only). It closes the step as
; hal_tick_end closes a tick (tick record, r_tickend, early planning while it waits), arms the demo's
; flag instead of main's and returns once a vblank body has released it (the spin then falls through).
hal_step_end:
	st	hal_dcall
	bra	hal_tick_end
	endif
	ifne	hal_tick_end-(LOADADDR+12)
	fail	"hal_tick_end must be at LOADADDR+12 (patch H1 calls it there)"
	endif

	ifd	MARK_HOOKS
; ---------------------------------------------------------------- mark hooks (patch kind mark)
; Performance item 2 step 4: the game's routines that write sprite RAM note what they write,
; so that spr_snap parses only that (spr.s SPR_MARKS; the mark block: m2api.i SM_*, in
; MAP_TINDEX). Each hook stands for one 6-byte instruction of such a routine (m2_patches.tsv;
; called through the vector in hal_tick_end): it performs the instruction, with the sprite
; RAM address in the chip buffer, and sets its mark. Every register and the condition codes
; leave as the replaced instruction leaves them (the interrupt-point replay hashes the
; registers at the game's instructions); up to 22 bytes of the caller's stack are used below
; its stack pointer. A mark is set by one instruction (bfset, st), or, the upload's, inside
; a vblank body only; spr_snap takes the marks at a tick end with VERTB masked, where no
; game code runs. A range that leaves the buffer, or that the hook cannot follow, marks
; everything.
MKB		= MAP_TINDEX		; the mark block
MK_NENT		= SPRBUF_SIZE/16	; sprite entries (8 per block)
MKG_END		= $168			; game work RAM (a5): end pointer of the record list,
MKG_HW		= $c76			;   the upload's high-water pointer (into sprite RAM),
MKG_LIST	= $c7a			;   the records (5 bytes each)
MKG_LIST0	= 50			; the upload's first entry

; clear routine, "sprite RAM address to a0": its frame holds the first entry (8(a6)) and the
; number of entries (10(a6); none if <= 0)
hal_mk_clr:
	move.w	ccr,-(sp)
	move.l	#SPRBUF,a0
	movem.l	d0-d1,-(sp)
	move.w	8(a6),d0
	move.w	10(a6),d1
	bgt	hal_mk_rng
	bra	hal_mk_x

; metasprite routine, "sprite RAM address to a2": a0 = its rows (4 bytes each; the low nibble
; of the first byte is the row's number of entries), d7.w = rows - 1, 16(a6) = the first
; entry; the entries follow each other
hal_mk_meta:
	move.w	ccr,-(sp)
	move.l	#SPRBUF,a2
	movem.l	d0-d1,-(sp)
	movem.l	d2/a0,-(sp)
	moveq	#0,d1
	move.w	d7,d2
	cmp.w	#63,d2
	bhi.s	.all			; (or negative: the routine's row loop would wrap)
.r:	moveq	#$f,d0
	and.b	(a0),d0
	beq.s	.all			; a row of no entry: the routine's loop would wrap
	add.w	d0,d1
	addq.l	#4,a0
	dbf	d2,.r
	movem.l	(sp)+,d2/a0
	move.w	16(a6),d0
	bra.s	hal_mk_rng
.all:	movem.l	(sp)+,d2/a0
	bra.s	hal_mk_all

; entries d0.w .. d0 + d1 - 1 (d1.w >= 1): their blocks. On the stack: d0-d1, the CCR word,
; the return address.
hal_mk_rng:
	add.w	d0,d1
	subq.w	#1,d1			; the last entry
	cmp.w	#MK_NENT-1,d1
	bhi.s	hal_mk_all
	cmp.w	d1,d0
	bhi.s	hal_mk_all
	lsr.w	#3,d0
	lsr.w	#3,d1
	sub.w	d0,d1
	addq.w	#1,d1			; blocks
	cmp.w	#32,d1
	bhi.s	hal_mk_all
	ext.l	d0
	bfset	(MKB+SM_MAP).l{d0:d1}
hal_mk_x:
	movem.l	(sp)+,d0-d1
	rtr
hal_mk_all:
	st	MKB+SM_ALL
	bra.s	hal_mk_x

; upload (in the vblank body, a5 = work RAM), "sprite RAM address to a0" at its start. It
; writes the records to the entries from 50 on and, when the upload before it ended higher
; (the high-water pointer), clears tile words from the new end through that entry. Noted:
; the highest entry it touches, plus 1 (SM_UPMAX keeps the maximum of the uploads).
hal_mk_upl:
	move.w	ccr,-(sp)
	move.l	#SPRBUF,a0
	movem.l	d0-d1,-(sp)
	move.l	MKG_END(a5),d0
	sub.l	#GAME_WRAM+MKG_LIST,d0	; bytes of records (5 each, the last may be cut)
	ble.s	.n0
	cmp.l	#5*(MK_NENT-MKG_LIST0),d0
	bhi.s	.max
	addq.l	#4,d0
	divu.w	#5,d0
	ext.l	d0
	bra.s	.n1
.n0:	moveq	#0,d0
.n1:	add.w	#MKG_LIST0,d0		; d0 = the new end (entry)
	move.l	MKG_HW(a5),d1
	sub.l	#SPRBUF,d1
	lsl.l	#4,d0
	sub.l	d0,d1			; the old end - the new end (bytes)
	lsr.l	#4,d0
	tst.l	d1
	ble.s	.nc
	lsr.w	#4,d1			; the routine clears (low word of it / 16) + 1 entries
	addq.w	#1,d1
	add.w	d1,d0
.nc:	cmp.w	#MK_NENT,d0
	bls.s	.ok
.max:	move.w	#MK_NENT,d0
.ok:	cmp.w	MKB+SM_UPMAX,d0
	bls	hal_mk_x
	move.w	d0,MKB+SM_UPMAX
	bra	hal_mk_x

; text routine, "a1 + 6" after each entry it wrote (a1 = the entry + 10): the entry's block
hal_mk_txt:
	move.w	ccr,-(sp)
	addq.l	#6,a1
	move.l	d0,-(sp)
	move.l	a1,d0
	sub.l	#SPRBUF+16,d0
	lsr.l	#7,d0			; the block of the entry before a1
	cmp.l	#MK_NENT/8-1,d0
	bhi.s	.all
	bfset	(MKB+SM_MAP).l{d0:1}
.x:	move.l	(sp)+,d0
	rtr
.all:	st	MKB+SM_ALL
	bra.s	.x

; routines the hooks do not follow, "sprite RAM address to a1 / to a3 / pushed": everything
; (st and the address moves leave the condition codes; the pushed form ends with the codes
; of the replaced move: the return address moves down under the new long)
hal_mk_a1:
	st	MKB+SM_ALL
	move.l	#SPRBUF,a1
	rts
hal_mk_a3:
	st	MKB+SM_ALL
	move.l	#SPRBUF,a3
	rts
hal_mk_fill:
	st	MKB+SM_ALL
	move.l	(sp),-(sp)
	move.l	#SPRBUF,4(sp)
	rts
	endc

; ---------------------------------------------------------------- hal_now
; d0.l = timestamp in colour clocks = frames*CCK_FRAME + line*CCK_LINE + hpos.
; In: a0 = CUSTOM. Call with the VERTB interrupt masked (SR >= $2300). Trashes d1-d2.
; A pending, not yet serviced VERTB with the beam in the top half counts as a new frame.
; The line number changes at horizontal position 2: at positions 0 and 1 it still reads the
; previous line (measured on the emulated A1200), so the clock reads again there. At the
; start of line 0 the VERTB request may not be visible yet: it reads again there too.
hal_now:
.rd:	move.l	VPOSR(a0),d0
	move.l	VPOSR(a0),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0		; both reads on the same line (V8..V0)?
	bne.s	.rd
	moveq	#-2,d0
	and.b	d1,d0			; horizontal position 0 or 1?
	beq.s	.rd
	move.l	d1,d0
	and.l	#$0001fff0,d0		; line 0, horizontal position below 16?
	beq.s	.rd
	moveq	#0,d2
	move.b	d1,d2			; horizontal position (colour clocks)
	lsr.l	#8,d1
	and.l	#$1ff,d1		; line
	cmp.l	STATUS+ST_MAXV,d1
	bls.s	.mv
	move.l	d1,STATUS+ST_MAXV
.mv:	move.l	STATUS+ST_FRAMES,d0
	btst	#5,INTREQR+1(a0)	; VERTB pending?
	beq.s	.np
	cmp.w	#156,d1
	bhs.s	.np
	addq.l	#1,d0
.np:	mulu.l	#CCK_FRAME,d0
	mulu.w	#CCK_LINE,d1
	add.l	d1,d0
	add.l	d2,d0
	move.l	hal_clk_last(pc),d1	; monotonic? (counts the exceptions, keeps the value)
	cmp.l	d1,d0
	bhs.s	.mono
	sub.l	d0,d1
	addq.l	#1,STATUS+ST_CLKBACK
	cmp.l	STATUS+ST_CLKBACKMAX,d1
	bls.s	.mono
	move.l	d1,STATUS+ST_CLKBACKMAX
.mono:	move.l	d0,hal_clk_last
	rts

; ---------------------------------------------------------------- hal_boot
hal_boot:
	move.w	#$2700,sr
	ifd	BENCH
	; benchmark disk (src/bench/bench.s): read what the OS left in memory (font, machine) on
	; the bootblock's stack, before anything is written; preserves every register
	bsr	bench_preboot
	endc
	lea	BOOT_STACK,sp
	move.l	d0,d7			; AttnFlags (kept in d7 during boot)
	lea	CUSTOM,a6

	; status block
	lea	STATUS,a0
	move.w	#$1000/4-1,d1
.cst:	clr.l	(a0)+
	dbf	d1,.cst
	lea	STATUS,a4
	move.l	#'MUG1',ST_MAGIC(a4)
	move.l	d7,ST_ATTN(a4)
	move.l	#RING_N,ST_RN(a4)
	move.l	#STATUS+ST_RING,ST_RADDR(a4)
	move.l	#RREC,ST_RSIZE(a4)
	move.l	#-1,ST_HALT_AT(a4)
	move.l	#FLAGS,ST_FLAGS(a4)
	ifd	M2_BUILD
	move.l	#ST_VERSION_M2,ST_VERSION(a4)	; layout version 3
	move.l	#MAP_R_EXPORT,ST_EXPORT(a4)
	clr.l	ST_ZERO14(a4)
	; fast-RAM ranges exec listed (bootblock table at BOOT_MEML; the image unpacks over it)
	lea	BOOT_MEML,a0
	cmp.l	#'MEML',(a0)+
	bne.s	.nofm
	move.l	#'FMEM',ST_FMEM_MAGIC(a4)
	move.w	(a0),d1			; headers exec listed
	move.w	d1,ST_FMEM_N+2(a4)
	addq.l	#4,a0
	lea	ST_FMEM_R(a4),a1
	moveq	#0,d2			; fast ranges recorded
	bra.s	.fme
.fml:	move.l	(a0)+,d0		; attributes
	btst	#2,d0			; MEMF_FAST
	beq.s	.fms
	cmp.w	#ST_FMEM_MAX,d2
	bhs.s	.fms
	move.l	(a0),(a1)+		; lower
	move.l	4(a0),(a1)+		; upper
	addq.w	#1,d2
.fms:	addq.l	#8,a0
.fme:	cmp.w	#BOOT_MEML_MAX,d1
	bls.s	.fmc
	moveq	#BOOT_MEML_MAX,d1
.fmc:	subq.w	#1,d1
	bpl.s	.fml
	move.w	d2,ST_FMEM_N(a4)
.nofm:
	ifd	FASTPROF
	bsr	fast_boot		; the resident part runs from fast RAM from here on, if there is any
	ifd	FAST_POISON
	bsr	fast_poison		; diagnostic
	endc
	endc
	else
	move.l	#2,ST_VERSION(a4)
	move.l	#bg_shadow,ST_BGSHADOW(a4)
	move.l	#bg_scroll,ST_BGSCROLL(a4)
	endc

	; vector table (VBR): everything is an error by default
	lea	hal_vectors,a0
	lea	hal_exc,a1
	move.w	#256-1,d1
.vf:	move.l	a1,(a0)+
	dbf	d1,.vf
	lea	hal_vectors,a0
	move.l	#hal_spurious,24*4(a0)
	move.l	#hal_soft,25*4(a0)	; level 1 (SOFTINT: forced boot vblank bodies)
	ifeq	HAS_SCENARIO
	move.l	#hal_lev2,26*4(a0)	; level 2: the keyboard (s4a; enabled by hal_keyinit)
	else
	move.l	#hal_unexp,26*4(a0)	; level 2
	endif
	move.l	#hal_vertb,27*4(a0)	; level 3
	move.l	#hal_unexp,28*4(a0)	; level 4
	move.l	#hal_unexp,29*4(a0)	; level 5
	ifd	M2_BUILD
	move.l	#r_lev6,30*4(a0)	; level 6: CIA-B (the overlap mode's deadline timer)
	else
	move.l	#hal_unexp,30*4(a0)	; level 6
	endc
	move.l	#hal_unexp,31*4(a0)	; level 7
	ifne	IRQPTS
	move.l	#hal_illegal,4*4(a0)	; breakpoints of the interrupt-point replay
	move.l	#hal_trace,9*4(a0)	; stepping over a breakpoint
	endif
	ifnd	WHD			; w234: WHDLoad keeps its VBR (QuitKey); the autovectors go to $64-$7C at .blobs_done
	movec	a0,vbr
	endc

	; CPU (src/hal/cpu.s, docs/hwtest.md 6.3): detect, caches for a chip-RAM-only program
	; (instruction and 68060 branch caches on, no data cache, 060 superscalar dispatch). Set
	; before the unpacking, so that it runs with the instruction cache on: on a 68040/68060
	; the bootblock turned every cache off (68020/68030: its CACR $0809 already has the
	; instruction cache on). cpu.s keeps its state in the HAL's data and its probe handlers
	; in hal_vectors, none of which the unpacking writes; cpu_flush follows the unpacking.
	move.l	d7,d0			; AttnFlags
	ifd	WHD
	bsr	cpu_whd			; w234: the type from AttnFlags; no probes, no CACR / TTR / PCR (resload_SetCPU)
	else
	bsr	cpu_detect
	moveq	#CPUF_SUPER,d0		; chip RAM only: no data cache, no fast window
	sub.l	a0,a0
	moveq	#0,d1
	ifd	FASTPROF
	ifd	FAST_CWIN
	bsr	fast_cwin		; m2.py --fast-cache 1|2: the fast block as cpu_setup's window (040/060)
	endc
	endc
	bsr	cpu_setup
	endc
	ifd	BENCH
	bsr	bench_cpuregs		; src/bench/bench.s: the registers cpu_setup left, for the results file
	endc

	; arcade regions that the game only writes: start them at zero like MAME's RAM
	lea	ARC_VRAM,a0		; VRAM 0, gap, VRAM 1 and the stray-write area
	move.w	#ARC_VRAM_SIZE/4-1,d1
	bsr	hal_clear
	lea	ARC_SCROLL,a0		; scroll registers
	moveq	#8/4-1,d1
	bsr	hal_clear
	lea	ARC_PALETTE,a0		; palette
	move.w	#ARC_PALETTE_SIZE/4-1,d1
	bsr	hal_clear
	lea	SPRBUF,a0		; sprite RAM buffer
	move.w	#SPRBUF_SIZE/4-1,d1
	bsr	hal_clear

	; count frames during the unpacking (boot-mode VERTB handler)
	sf	hal_game
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$c024,INTENA(a6)	; INTEN|VERTB|SOFT
	ifnd	WHD			; w234: SR $2700 over the unpacking: the image's words land on $64-$7C
	move.w	#$2000,sr
	endc

	; unpack the program image and the other blobs
	ifd	BANK			; deferred 290 (hw32b B1 / W4): Shrinkler's 3 KB of contexts on the loader's stack in
	move.l	ST_FBASE(a4),d0		; fast RAM (load.s BA_LSTK, dead until bank_boot; 040 / 060: in cpu_setup's data-cache
	beq.s	.bstk			; window, under WHDLoad ExpMem copyback), not on BOOT_STACK in chip RAM, uncached:
	sub.l	#FAST_HAL,d0		; 11 s on a TF1260, 25 s under WHDLoad (BaseMem serialized), about 12 s in PUAE
	add.l	#FAST_BLOCK+BA_LSTK,d0
	move.l	d0,sp			; nothing above BOOT_STACK (hal_boot is entered by a bra): back on it after the loop
.bstk:
	endc
	lea	blob_table,a3
.blob:	move.l	(a3)+,d0
	beq.s	.blobs_done
	move.l	d0,a0			; packed data
	move.l	(a3)+,a1		; destination
	move.l	(a3)+,d7		; parity-context flag
	sub.l	a2,a2			; no progress callback
	bsr	ShrinklerDecompress	; preserves d2-d7/a2-a6
	bra.s	.blob
.blobs_done:
	ifd	BANK
	lea	BOOT_STACK,sp		; deferred 290: back on the boot stack
	endc
	ifd	WHD
	lea	hal_vectors+24*4,a0	; w234: WHDLoad's VBR forwards the autovectors (levels 1-7) to $64-$7C
	lea	$60.w,a1
	moveq	#8-1,d1
.wv:	move.l	(a0)+,(a1)+
	dbf	d1,.wv
	move.w	#$2000,sr
	endc
	ifd	R3C_TAIL
	bsr	hal_r3c			; pal9: R3c's routines from the payload's tail to PMC (bank_boot overwrites the tail)
	endc
	ifd	SND_SET
	ifnd	BANK			; deferred 239: a bank build loads its sets itself (load.s sn_load)
	bsr	snd_load		; M5 (b3e): the sound set's pieces (playable fast build, m2.py --snd-blob)
	endc
	endc
	ifd	FASTPROF
	ifne	FAST_MASK&FASTG
	bsr	fast_image		; the image's fields that name a moved game region
	endc
	ifd	FAST_MMU
	bsr	fast_mmu		; the image from a fast copy through the 040/060 MMU: after the last boot-time write into it
	endc
	ifd	FAST_IPOISON
	bsr	fast_ipoison		; diagnostic
	endc
	ifd	FAST_MMU
	ifd	BENCH
	bsr	bench_mmuregs		; src/bench/bench.s: TC, URP, SRP after fast_mmu
	endc
	endc
	endc
	ifd	BANK
	bsr	bank_boot		; M6-5: unit A's bank from disk 1 (load.s), before r_init
	ifd	BANK_TEST
	bsr	ld_test			; a measuring build: the game's unit chain from here
	endc
	endc
	ifd	BENCH
hal_restart:				; benchmark: the next run re-enters here (bench.s), with
	endc				; SR = $2700, sp = BOOT_STACK, a4 = STATUS, a6 = CUSTOM
	move.w	#$2700,sr
	move.l	ST_ATTN(a4),d7
	move.l	ST_FRAMES(a4),ST_BOOTFR(a4)
	; the packed blobs may lie over $140000-$1BFFFF: clear arcade registers there only now
	lea	ARC_LATCH,a0		; latch/acknowledge registers
	moveq	#8/4-1,d1
	bsr	hal_clear
	ifd	SND
	ifne	SND
	bsr	snd_reset		; M5: the engine's state, before r_init starts the tick (snd.s)
	endc
	endc

	ifeq	HAS_SCENARIO
	bsr	hal_menupatch		; s5b: the menu's call in scene 1 (playable build only)
	ifd	SND
	ifne	SND
	ifnd	SND_CAP_A3P
	bsr	hal_cappatch		; s4c1 (B5): the send sites -> the sound hooks (A3; before cpu_flush)
	endc
	endc
	endc
	endif
	; the image is code just written (cpu_detect and cpu_setup ran before the unpacking)
	bsr	cpu_flush

	; inputs and DIP switches: the game reads the DIPs during its start-up
	ifeq	HAS_SCENARIO
	bsr	hal_setinit		; M4: the settings block's built-in defaults
	bsr	hal_keyinit		; s4a: the keyboard (after the unpacking: blobs may lie over the INPUT page)
	bsr	hal_keybuild		; s4b: the inverse table from the default key sets
	endif
	move.w	#$ff00,POTGO(a6)	; joystick port pins 5 and 9 as inputs with pull-ups
	bsr	hal_inputs

	; display: master DMA on, then the renderer
	move.w	#$8200,DMACON(a6)
	ifd	M2_BUILD
	bsr	r_init
	ifd	R3C_TAIL
	move.l	#R3C_SIG,PMC		; pal9: r_init cleared it; hal_r3c's copy is the only one (al_r3k must not copy)
	endc
	ifd	FASTPROF
	ifd	FAST_POISON
	bsr	fast_poison2		; diagnostic
	endc
	endc
	else
	bsr	bg_init
	endc

	ifne	CAL_TICKS
	bsr	hal_calibrate
	endif

	ifne	DEBUG_HALT
	move.l	#1,ST_HALTED(a4)	; boot halt: the harness sets ST_HALT_AT, then clears this
.bh:	tst.l	ST_HALTED(a4)
	bne.s	.bh
	ifd	FASTPROF
	ifne	FAST_MASK&FASTG
	lea	GAME_WRAM+MAP_WRAM_SIZE,sp	; BOOT_STACK, in fast RAM if the work RAM is: nothing
	bsr	fast_mpoison		; writes the old locations from here on
	endc
	endc
	endif

	ifd	BENCH
	bsr	bench_go		; benchmark: this run's scenario, mode and sampler
	endc
	; game mode
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	st	hal_game
	sf	hal_idle
	sf	hal_armed
	sf	hal_perturbed
	clr.l	hal_irq_acc
	clr.l	hal_irq_n
	move.l	#STATUS+ST_RING,hal_ring_ptr
	lea	CUSTOM,a0
	ifge	BOOT_LINE
	; start the game at a fixed beam line, so the first real vblank comes at a fixed time
.bl:	HAL_BEAM d0,d1,a6
	cmp.w	#BOOT_LINE,d0
	bne.s	.bl
	endif
	bsr	hal_now
	move.l	d0,hal_tick_t0
	move.l	d0,ST_T0(a4)
	ifne	FORCE_VBL
	; the arcade has its vblank interrupt pending when the reset code lowers the mask: make
	; FORCE_VBL vblank bodies run back to back at that point
	move.b	#FORCE_VBL-1,hal_force
	move.w	#$8004,INTREQ(a6)	; SOFTINT (level 1, not a frame)
	endif
	ifne	IRQPTS
	ifd	BENCH
	move.l	bench_irqt,a0		; benchmark: the run's interrupt-point table
	move.l	a0,hal_irq_ptr
	move.l	bench_irqn,ST_IRQ_N(a4)
	st	hal_irqpts_on
	clr.l	hal_debt
	tst.l	(a0)
	else
	move.l	#irq_table,hal_irq_ptr
	move.l	#IRQ_N,ST_IRQ_N(a4)
	st	hal_irqpts_on
	clr.l	hal_debt
	tst.l	irq_table		; the arcade's first body interrupts at the unmask?
	endc
	bne.s	.noarm
	bsr	hal_bp_arm
.noarm:
	endif
	ifd	SCEN_START
	; ---- state start (m2.py --start-state): never in a playable build or a reference ADF ----
	; SCEN_START comes only from such a build's m1cfg.i. The blob loop has unpacked a state, taken at the IRQ
	; entry of vbl SS_VBL, into the game pages, and the renderer started from scratch after them (r_init): it
	; draws everything at its first tick end. The state's main thread is in its frame wait: enter there through
	; the tick hook at SS_PC (the patched `jsr hal_tick_end`), which arms the flag again, counts the tick that
	; ended before SS_VBL and runs the renderer's tick-end step. From beam line SS_LINE, so that no vblank
	; falls between the unmask and the hook: the first body is SS_VBL's. The code below this block is then dead.
	; The counters are absolute (the scenario, the interrupt table and the reference count vbl from power-on),
	; and set only here: the boot halt above must not look like the halt of vbl SS_VBL.
SS_LINE	= 100
	move.l	#SS_VBL,ST_VBL(a4)
	move.l	#SS_TICKS-1,ST_TICKS(a4)
	bsr	hal_now
	move.l	d0,hal_tick_t0
	st	hal_perturbed		; the hook's first record is no measured tick
	move.l	ss_scroll,ARC_SCROLL	; the scroll registers (their write shadow)
	move.l	ss_scroll+4,ARC_SCROLL+4
	lea	SS_SP,sp		; main's stack; no bsr from here on
	lea	GAME_WRAM+SS_WLEN,a0	; work RAM above the state's blob is zero in the state: the boot stack was there
	move.w	#(BOOT_STACK-GAME_WRAM-SS_WLEN)/4-1,d0
.ssz:	clr.l	(a0)+
	dbf	d0,.ssz
.ssl:	HAL_BEAM d0,d1,a6
	cmp.w	#SS_LINE,d0
	bne.s	.ssl
	move.w	#$0024,INTREQ(a6)	; VERTB and SOFT pending from the boot
	move.w	#$0024,INTREQ(a6)
	movem.l	ss_regs,d0-d7/a0-a6
	move.w	#SS_SR,sr
	jmp	SS_PC
	endc
	; the arcade CPU starts with every register zero: so does the game here
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d2
	moveq	#0,d3
	moveq	#0,d4
	moveq	#0,d5
	moveq	#0,d6
	moveq	#0,d7
	move.l	d0,a0
	move.l	d0,a1
	move.l	d0,a2
	move.l	d0,a3
	move.l	d0,a4
	move.l	d0,a5
	move.l	d0,a6
	jmp	GAME_RESET		; SR = $2700; the game sets its own stack

	ifd	FASTPROF
; ---------------------------------------------------------------- fast_boot
; Fast-RAM profile (tools/build/m2.py --profile fast): copy the resident part (LOADADDR up to
; hal_resident_end) into the block the bootblock got from exec (AllocMem(FAST_ALLOC, MEMF_FAST), its
; address at BOOT_FBASE: nothing that exec or an accelerator ROM has in use), relocate the copy's address fields
; (fast_reloc, written by the build; res1: in the chip payload's tail past hal_resident_end and S2, read only
; here, before the blob loop unpacks over it; not copied), clear the moved CPU-only map regions behind it, lead the fixed
; chip entry points (hal_tick_end, the mark vector) to the copy and return in the copy.
; Without a usable block it returns at once: the resident part runs in chip RAM, ST_FBASE stays 0 (else
; ST_FBASE = the copy's LOADADDR). The block is usable if: 68020 or better (abs.L fields at
; any word address); BOOT_FBASE is not 0 (AllocMem failed); it, its end (BOOT_FBASE + FAST_ALLOC) and the
; FAST_BLOCK bytes at the 4 KB boundary above it (the moved regions keep their offset within a 4 KB page;
; FAST_ALLOC is FAST_BLOCK + $1000) are inside one fast range exec listed (ST_FMEM_R: lower >= $200000, not
; in $C00000-$DFFFFF, slow RAM on the chip bus). No fallback to a range's bottom: that overwrote what exec
; had allocated there (item 24). Exec's data in the block is dead: no OS call follows.
; Runs in chip RAM with VBR = 0, the bootblock's cache state and SR = $2700. In: a4 = STATUS, d7 =
; AttnFlags. Preserves a4-a6/d5-d7. fast_reloc: per class dc.l K (chip address of the region - its
; offset in the block; 0 ends the table), dc.w fields - 1, dc.w offset from LOADADDR of each field;
; delta = block - K.
fast_boot:
	ifd	BANK
	lea	ca_bt(pc),a0		; deferred 244: the bootblock's file-cache block (boot.s BOOT_CBASE, BOOT_CSIZE) for
	move.l	BOOT_MEML+$70,(a0)+	; ca_init (load.s), kept before the image unpacks over it (this copy goes to fast RAM)
	move.l	BOOT_MEML+$74,(a0)
	ifd	WHD
	move.l	BOOT_MEML+$78,4(a0)	; w234: the slave's service table (load.s whd_svc, after ca_bt)
	endc
	lea	ld_pic(pc),a0		; session 35: the loading picture shown by MUG.PIC (boot.s / mug.s BOOT_PIC), its
	clr.l	(a0)			; list and its magic checked (lpic.i)
	cmp.l	#PIC_COP,BOOT_PIC
	bne.s	.npic
	cmp.l	#'LPIC',PIC_MAGIC
	bne.s	.npic
	move.l	#PIC_COP,(a0)
.npic:
	endc
	btst	#1,d7			; AFF_68020
	beq.s	.no
	move.l	BOOT_FBASE,d3		; the bootblock's AllocMem result
	beq.s	.no
	move.l	d3,d4
	ifd	FAST_MMU
	move.l	#FAST_ALLOC,d0		; the bytes the bootblock got (boot.s BOOT_FSIZE)
	cmp.l	#FAST_ALLOC_MMU,BOOT_FSIZE
	bne.s	.fsz
	move.l	#FAST_ALLOC_MMU,d0
.fsz:	move.l	d0,fast_asz		; for fast_mmu (BOOT_FSIZE lies in the image: unpacked over)
	add.l	d0,d4			; d4 = the allocation's end
	else
	add.l	#FAST_ALLOC,d4		; d4 = the allocation's end
	endc
	bcs.s	.no
	add.l	#$00000fff,d3
	and.l	#$fffff000,d3		; d3 = the block, at a 4 KB boundary
	move.l	d3,d0
	add.l	#FAST_BLOCK,d0
	cmp.l	d4,d0			; the block's end inside the allocation
	bhi.s	.no
	move.w	ST_FMEM_N(a4),d2
	lea	ST_FMEM_R(a4),a1
	bra.s	.nx
.lp:	move.l	(a1)+,d0		; lower
	move.l	(a1)+,d1		; upper
	cmp.l	#$00200000,d0
	blo.s	.nx
	cmp.l	#$00c00000,d0
	blo.s	.rng
	cmp.l	#$00e00000,d0
	blo.s	.nx
.rng:	cmp.l	BOOT_FBASE,d0		; lower <= the allocation, its end <= upper
	bhi.s	.nx
	cmp.l	d4,d1
	bhs.s	.got
.nx:	dbf	d2,.lp
.no:	rts
.got:	move.l	d3,a2			; d3 = the block
	add.l	#FAST_HAL,a2		; a2 = the copy's LOADADDR
	lea	hal_entry-8(pc),a0
	move.l	a0,d4			; d4 = LOADADDR in chip RAM
	move.l	a2,a1
	move.w	#(hal_resident_end-hal_entry+8+3)/4-1,d1
.cp:	move.l	(a0)+,(a1)+
	dbf	d1,.cp
	move.l	d3,d1			; clear the rest of the block (the moved map regions)
	add.l	#FAST_BLOCK,d1
	sub.l	a1,d1
	lsr.l	#2,d1
.cl:	clr.l	(a1)+
	subq.l	#1,d1
	bne.s	.cl
	lea	fast_reloc,a0
.cls:	move.l	(a0)+,d0		; K
	beq.s	.rd
	move.l	d3,d1
	sub.l	d0,d1			; d1 = delta
	move.w	(a0)+,d2
.fld:	moveq	#0,d0
	move.w	(a0)+,d0
	add.l	d1,(a2,d0.l)
	dbf	d2,.fld
	bra.s	.cls
.rd:	move.l	d4,a1			; the chip copy's entry points
	lea	12(a2),a0
	move.w	#$4ef9,12(a1)		; hal_tick_end's first 6 bytes: jmp (copy).l
	move.l	a0,14(a1)
	ifd	MARK_HOOKS
	lea	MAP_MARK_VEC-LOADADDR(a2),a0	; the copy's slots: jmp abs.l, relocated
	lea	MAP_MARK_VEC-LOADADDR(a1),a1
	moveq	#7*6/2-1,d1
.mk:	move.w	(a0)+,(a1)+
	dbf	d1,.mk
	endc
	move.l	a2,ST_FBASE(a4)
	move.l	a2,d1
	sub.l	d4,d1
	add.l	d1,(sp)			; return in the copy
	move.b	d7,d0			; code was written: as the bootblock does (src/boot/boot.s)
	and.b	#$88,d0			; AFF_68040 | AFF_68060
	bne.s	.c40
	ifd	WHD
	movec	cacr,d0			; w234: WHDLoad set the caches (resload_SetCPU): clear them, keep the enables
	or.w	#$0808,d0
	else
	move.l	#$0809,d0		; 020/030: CD|CI|EI
	endc
	movec	d0,cacr
	rts
	machine	68040
.c40:	cpusha	bc			; 040/060: push and invalidate (CACR is 0 here, kept)
	nop
	machine	68020
	rts

	ifd	FAST_CWIN
	ifgt	FAST_CACHE-2
	fail	"FAST_CACHE: 0, 1 or 2 (m2.py --fast-cache)"
	endc
; ---------------------------------------------------------------- fast_cwin
; FAST_CACHE 1 or 2 (m2.py --fast-cache; 0 or absent assembles none of this): cpu_setup's options for the
; fast block. In d0/a0/d1: the chip-RAM-only options (CPUF_SUPER, 0, 0), returned unchanged if the program
; runs in place (ST_FBASE 0), on a 68000-68030 (no TTRs: CACR only, as before), or if the block lies below
; $01000000 (inside ITT0/DTT0's $00xxxxxx, the chip bus: never cachable for data) or crosses a 16 MB
; boundary (a TTR compares address bits 31-24: cpu_ttr_cover would widen the window, at worst over
; $00xxxxxx). Else a0 = the block, d1 = FAST_BLOCK, d0 = CPUF_SUPER|CPUF_FASTEXEC: ITT1 cachable over the
; block's 16 MB (the whole block, nothing of the chip bus); FAST_CACHE 2 adds CPUF_DCACHE: DTT1 copyback
; over the same 16 MB, the data cache, the 68060 store buffer. The block holds CPU-only regions (the
; resident part with bench.s, PFDATA, R_VARS, TINDEX, work RAM, stack, sprite buffer): no DMA reaches
; fast RAM. Code written after cpu_setup is pushed by cpu_flush (CPUSHA BC: dirty lines first, then both
; caches invalidated): the unpacking and fast_image (hal_restart), the breakpoints (hal_icflush), the
; benchmark's restart (bn_quiesce, hal_restart). Preserves everything else.
fast_cwin:
	movem.l	d2-d3,-(sp)
	cmp.w	#40,cpu_type
	blo.s	.x			; 68000-68030
	move.l	STATUS+ST_FBASE,d2
	beq.s	.x			; in place
	sub.l	#FAST_HAL,d2		; the block
	cmp.l	#$01000000,d2
	blo.s	.x
	move.l	d2,d3
	add.l	#FAST_BLOCK-1,d3	; its last byte
	eor.l	d2,d3
	and.l	#$ff000000,d3
	bne.s	.x			; crosses a 16 MB boundary
	move.l	d2,a0
	move.l	#FAST_BLOCK,d1
	ifne	FAST_CACHE-2		; 1, or 0 with FAST_MMU (the windows, no data cache)
	moveq	#CPUF_SUPER|CPUF_FASTEXEC,d0
	else
	moveq	#CPUF_SUPER|CPUF_FASTEXEC|CPUF_DCACHE,d0
	endc
.x:	movem.l	(sp)+,d2-d3
	rts
	endc
	ifd	FAST_MMU
	ifne	MAP_IMAGE_BASE
	fail	"FAST_MMU: the image must start at $000000"
	endc
; ---------------------------------------------------------------- fast_mmu
; FAST_MMU (m2.py --fast-mmu 1, the fast profile's default; item 4 step 3, option b): the program image
; $000000-$07FFFF runs from a copy in fast RAM through the 68040/68060 MMU. Called once, at boot, after the
; last boot-time write into the image (the unpacking, fast_image), before hal_restart (the benchmark's
; restarts keep it). Only if: a 68040/68060 with a working paged MMU (cpu_mmu YES: MC68040, MC68060; a PCR
; $0431 060 or an FPU-less 040 by cpu_mmutest: PLPAR as the hardware test does, PTESTR on a 040); the
; program in fast RAM with cpu_setup's ITT1 window over it (fast_cwin: the block at $01000000 or above,
; inside one 16 MB); the bootblock's larger allocation (fast_asz = FAST_ALLOC_MMU); tables and copy inside
; the block's 16 MB. Else nothing changes: the image runs from chip RAM, ST_FIMG stays 0.
; After the block (FAST_BLOCK bytes, 4 KB-aligned): FM_TABS bytes of tables (root $200, pointer $200, 64
; page tables of 32 descriptors), then the copy at the next 8 KB boundary (FAST_ALLOC_MMU covers the worst
; alignment). 8 KB pages: the 64 ATC entries then cover the whole image (4 KB pages: half of it) and the
; tables are half the size. Descriptors (used and modified preset: the table walk only reads them):
; $000000-$07FFFF the copy, cachable write-through (FM_DIMG); $080000-$F7FFFF
; identity, noncachable serialized (chip RAM, CIAs, slow RAM, custom chips, autoconfig space);
; $F80000-$FFFFFF identity, cachable write-through (Kickstart ROM); $01000000 and above invalid (the fast
; block is reached through ITT1/DTT1, which come before the MMU: cpu_mmuon). Preserves all.
FM_PAGE		= $2000
FM_TABS		= $2400
FM_DIMG		= $19			; write-through, modified, used, resident; also with FAST_CACHE 2: the image is only
				; written for breakpoints, so copyback gains nothing, and in PUAE d366f77c a copyback
				; image page made chip writes copyback (cpummu.h:394-396, the write fast path takes the
				; cache mode of the read slot of the same index: page $000000's for $100000)
fast_mmu:
	movem.l	d0-d4/a0-a2,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	cmp.w	#40,cpu_type
	blo	.x			; 68000-68030
	cmp.l	#FAST_ALLOC_MMU,fast_asz
	bne	.x			; the bootblock got FAST_ALLOC only
	tst.l	cpu_set_itt1
	beq	.x			; no fast window (in place, below $01000000 or across 16 MB)
	move.l	STATUS+ST_FBASE,d3
	beq	.x
	sub.l	#FAST_HAL,d3		; d3 = the block
	move.l	d3,a2
	add.l	#FAST_BLOCK,a2		; a2 = the tables (4 KB-aligned)
	move.l	a2,d4
	add.l	#FM_TABS+FM_PAGE-1,d4
	and.w	#-FM_PAGE,d4		; d4 = the copy, 8 KB-aligned
	move.l	d4,d0
	add.l	#$80000-1,d0		; its last byte
	eor.l	d3,d0
	and.l	#$ff000000,d0
	bne	.x			; not in the block's 16 MB (ITT1/DTT1's window)
	cmp.b	#CPU_MMU_YES,cpu_mmu
	beq.s	.on
	move.l	a2,a0			; cpu_mmutest's scratch: the table area
	bsr	cpu_mmutest
	cmp.b	#CPU_MMU_YES,d0
	bne	.x			; MC68EC060, or not determined
.on:	sub.l	a0,a0			; the copy of $000000-$07FFFF
	move.l	d4,a1
	move.w	#$80000/16-1,d1
.cp:	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	dbf	d1,.cp
	move.l	a2,a0			; root table: entry 0 (0-32 MB) to the pointer table, the rest invalid
	lea	$200(a2),a1
	move.l	a1,d0
	or.w	#$000a,d0		; used, resident
	move.l	d0,(a0)+
	moveq	#127-1,d1
.rt:	clr.l	(a0)+
	dbf	d1,.rt
	lea	$400(a2),a1		; pointer table: 64 entries (0-16 MB) to the page tables, 64 invalid
	moveq	#64-1,d1
.pt:	move.l	a1,d0
	or.w	#$000a,d0
	move.l	d0,(a0)+
	lea	$80(a1),a1
	dbf	d1,.pt
	moveq	#64-1,d1
.pz:	clr.l	(a0)+
	dbf	d1,.pz
	moveq	#0,d2			; page tables: 2,048 descriptors, d2 = the logical page
.pg:	move.l	d2,d0
	cmp.l	#$80000,d2
	bhs.s	.pc
	add.l	d4,d0
	or.w	#FM_DIMG,d0		; the image: its copy
	bra.s	.ps
.pc:	cmp.l	#$f80000,d2
	bhs.s	.pr
	or.w	#$0059,d0		; noncachable serialized ($40), modified, used, resident
	bra.s	.ps
.pr:	or.w	#$0019,d0		; Kickstart ROM: cachable write-through
.ps:	move.l	d0,(a0)+
	add.l	#FM_PAGE,d2
	cmp.l	#$01000000,d2
	blo.s	.pg
	; CACR stays as cpu_setup set it (68060: EBC on): F5 ran clean on the TF1260 with the branch cache on (item 39).
	move.l	a2,a0
	move.l	#$c000,d0		; TC: E, 8 KB pages
	bsr	cpu_mmuon
	move.l	d4,STATUS+ST_FIMG
.x:	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d4/a0-a2
	rts
fast_asz:	dc.l	0		; fast_boot: the bytes the bootblock got (boot.s BOOT_FSIZE)
	endc
	ifd	FAST_IPOISON
; ---------------------------------------------------------------- fast_ipoison
; Diagnostic (m2.py --define FAST_IPOISON=1), right after fast_mmu: the PHYSICAL chip RAM of the image
; ($000000-$07FFFF) filled with ILLEGAL. With the MMU on (ST_FIMG not 0) nothing reads it again; with the
; image in chip RAM the game fails (the positive control). On a 040/060 with the MMU on the writes go
; through DTT0 over $00xxxxxx (a TTR comes before the MMU), cleared afterwards. Preserves all.
fast_ipoison:
	movem.l	d0-d1/a0,-(sp)
	move.w	sr,-(sp)
	or.w	#$0700,sr
	ifd	FAST_MMU
	tst.l	STATUS+ST_FIMG
	beq.s	.w
	machine	68040
	move.l	#CPU_TTR_CHIP_D,d0
	movec	d0,dtt0
	machine	68020
	endc
.w:	sub.l	a0,a0
	move.l	#$80000/4-1,d1
	move.l	#$4afc4afc,d0
.lp:	move.l	d0,(a0)+
	subq.l	#1,d1
	bpl.s	.lp
	ifd	FAST_MMU
	tst.l	STATUS+ST_FIMG
	beq.s	.x
	machine	68040
	moveq	#0,d0
	movec	d0,dtt0
	machine	68020
	endc
.x:	move.w	(sp)+,sr
	movem.l	(sp)+,d0-d1/a0
	rts
	endc

	ifne	FAST_MASK&FASTG
; ---------------------------------------------------------------- the moved game regions
; Work RAM with the stack (FASTG_W) and sprite buffer (FASTG_S) in the fast block. The image on disk is the
; chip image; fast_image (once, after the unpacking, before the image runs) adds each region's delta to the
; image's fields. fast_img (m2.py fast_image): per region dc.l K (chip address - offset in the block; 0 ends
; the table), dc.w fields - 1, dc.w field address / 2 each. Trashes d0-d3/a0-a1. In place (ST_FBASE = 0)
; the image stays as it is.
fast_image:
	move.l	STATUS+ST_FBASE,d3
	beq.s	.x
	sub.l	#FAST_HAL,d3		; the block
	lea	fast_img,a0
	lea	MAP_IMAGE_BASE,a1
.cls:	move.l	(a0)+,d0
	beq.s	.x
	move.l	d3,d1
	sub.l	d0,d1			; d1 = delta
	move.w	(a0)+,d2
.fld:	moveq	#0,d0
	move.w	(a0)+,d0
	add.l	d1,(a1,d0.l*2)
	dbf	d2,.fld
	bra.s	.cls
.x:	rts

	ifd	R3C_TAIL
; hal_r3c (pal9; m2.py r3c_pass0, bank builds with PAL_R3C): R3c's routines (r_main.s r3c_cbeg..r3c_cend, left out
; of the resident part: R3C_XBLK) from the payload's tail (r3c_tail, a tail field: its chip address) to PMC in chip
; RAM (the vacated VSHADOW chip copy, r_main.s PM); their vector: gfx_unzx0's run address, MAP_PFDATA; PM's state
; invalid (al_r3i at the first overflow). After the blob loop, before bank_boot (S2 and the sound pieces lie over
; the tail); the boot's cpu_flush follows. Nothing else holds the routines: r_init's clr.l PMC is undone after
; r_init, fast_mirror leaves PMC's PM_CODESZ bytes alone, no DEBUG_HALT (fast_mpoison). Trashes d0/a0-a1.
hal_r3c:
	move.l	#r3c_tail,a0
	lea	PMC,a1
	move.w	#(r3c_tail_end-r3c_tail)/4-1,d0
.c:	move.l	(a0)+,(a1)+
	dbf	d0,.c
	move.l	#gfx_unzx0,PMC+R3V_ZX0
	move.l	#MAP_PFDATA,PMC+R3V_PFD
	clr.l	PM+PM_MAGIC
	rts
	ifne	DEBUG_HALT
	fail	"hal.s: R3C_TAIL (pal9): fast_mpoison would poison R3c's only copy at PMC"
	endc
	endc

; pal12 (R3c measuring fix): FAST_R3K in DEBUG_HALT builds with r_main.s's R3C (PAL_R3C, FAST_MASK V and P), no
; bank. r_main.s keeps R3c's state, routines and block mask cache (PM) in the VSHADOW + PIECES chip copies, which
; fast_mirror overwrites at every harness halt and fast_mpoison then poisons: without this, every render after a
; dump started R3c again (cache empty, al_pmk's PM_DCAP: the later blocks all pens). fast_r3sv (fast_mirror, before
; that mirror): PM's PM_SIZE bytes to the fast RAM above the block (block + FAST_ALLOC; inside one ST_FMEM_R range,
; else no copy), fast_r3f = the block. fast_r3ld (after the halt's fast_mpoison): if fast_r3f, PM back, fast_r3f 0,
; caches flushed (PMC's routines). The harness reads the mirror during the halt as before. Both preserve all.
	ifne	DEBUG_HALT
	ifd	PAL_R3C
	ifnd	BANK
	ifne	FAST_MASK&FASTG_V
	ifne	FAST_MASK&FASTG_P
FAST_R3K	= 1
	endc
	endc
	endc
	endc
	endc
	ifd	FAST_R3K
fast_r3sv:
	movem.l	d0-d2/a0-a1,-(sp)
	lea	fast_r3f(pc),a0
	clr.l	(a0)
	move.l	STATUS+ST_FBASE,d0
	sub.l	#FAST_HAL,d0		; the block
	move.l	d0,a1
	add.l	#FAST_ALLOC,a1		; the copy, above the allocation
	ifd	FAST_MMU
	tst.l	STATUS+ST_FIMG		; r3cf (session 35): fast_mmu's tables and image copy follow the block
	beq.s	.al			; (FAST_ALLOC_MMU): block + FAST_ALLOC lay on the page tables ($C00000 up: the
	add.l	#FAST_ALLOC_MMU-FAST_ALLOC,a1	; custom chips' descriptors) and the image copy (68040 / 68060 crash)
.al:
	endc
	move.l	a1,d1
	add.l	#PM_SIZE,d1		; its end
	move.w	STATUS+ST_FMEM_N,d2
	lea	STATUS+ST_FMEM_R,a0
	bra.s	.nx
.lp:	cmp.l	(a0),d0			; lower <= the block
	blo.s	.nn
	cmp.l	4(a0),d1		; the copy's end <= upper
	bls.s	.ok
.nn:	addq.l	#8,a0
.nx:	dbf	d2,.lp
	bra.s	.x
.ok:	lea	PMCH,a0
	move.w	#PM_SIZE/4-1,d2
.c:	move.l	(a0)+,(a1)+
	dbf	d2,.c
	lea	fast_r3f(pc),a0
	move.l	d0,(a0)
.x:	movem.l	(sp)+,d0-d2/a0-a1
	rts
fast_r3ld:
	movem.l	d0-d2/a0-a1,-(sp)
	lea	fast_r3f(pc),a0
	move.l	(a0),d0
	beq.s	.x
	clr.l	(a0)
	move.l	d0,a0
	add.l	#FAST_ALLOC,a0
	ifd	FAST_MMU
	tst.l	STATUS+ST_FIMG		; r3cf: where fast_r3sv put it
	beq.s	.al
	add.l	#FAST_ALLOC_MMU-FAST_ALLOC,a0
.al:
	endc
	lea	PMCH,a1
	move.w	#PM_SIZE/4-1,d2
.c:	move.l	(a0)+,(a1)+
	dbf	d2,.c
	bsr	cpu_flush
.x:	movem.l	(sp)+,d0-d2/a0-a1
	rts
fast_r3f:	dc.l	0		; the block while fast_r3sv's copy is valid, else 0
	endc

; fast_mirror, at the harness halt: the game state at its chip addresses, for every reader of chip dumps
; (ST_FC). Debug-halt builds first count what no longer holds the poison there (a missed pointer wrote it);
; fast_mpoison, before the first tick and after each halt, poisons the old locations ($4AFC, ILLEGAL: a
; missed pointer that reads them gets wrong data). Both preserve every register.
fast_mirror:
	tst.l	STATUS+ST_FBASE
	beq	.x
	movem.l	d0-d1/a0-a2,-(sp)
	lea	STATUS,a2
	move.l	#2,ST_HALTED(a2)	; halted, mirroring: about 3 frames (the harness's screenshot is the
					; first frame's; the caller then sets 1)
	ifne	DEBUG_HALT
	move.l	#$4afc4afc,d0
	ifne	FAST_MASK&FASTG_W
	lea	FASTC_WRAM,a0
	move.w	#MAP_WRAM_SIZE/4-1,d1
	bsr	.scan
	endc
	ifne	FAST_MASK&FASTG_S
	lea	FASTC_SPRBUF,a0
	move.w	#MAP_SPRBUF_SIZE/4-1,d1
	bsr	.scan
	endc
	ifnd	PAL_R3C			; pal9 (pal7): R3c keeps its routines and state there (r_main.s PM): no scan
	ifne	FAST_MASK&FASTG_V		; M6-1: the front end's CPU-only data
	lea	FASTC_VSHADOW,a0
	move.w	#MAP_VSHADOW_SIZE/4-1,d1
	bsr	.scan
	endc
	ifne	FAST_MASK&FASTG_P		; M6-1: the front end's CPU-only data
	lea	FASTC_PIECES,a0
	move.w	#MAP_PIECES_SIZE/4-1,d1
	bsr	.scan
	endc
	endc
	ifne	FAST_MASK&FASTG_D		; M6-1: the front end's CPU-only data
	lea	FASTC_SPRD,a0
	move.w	#MAP_SPRD_SIZE/4-1,d1
	bsr	.scan
	endc
	move.l	#'FCK1',ST_FC_MAGIC(a2)
	else
	move.l	#'FCMR',ST_FC_MAGIC(a2)
	endc
	ifne	FAST_MASK&FASTG_W
	lea	GAME_WRAM,a0
	lea	FASTC_WRAM,a1
	move.w	#MAP_WRAM_SIZE/4-1,d1
.cw:	move.l	(a0)+,(a1)+
	dbf	d1,.cw
	endc
	ifne	FAST_MASK&FASTG_S
	lea	SPRBUF,a0
	lea	FASTC_SPRBUF,a1
	move.w	#MAP_SPRBUF_SIZE/4-1,d1
.cs:	move.l	(a0)+,(a1)+
	dbf	d1,.cs
	endc
	ifd	FAST_R3K
	bsr	fast_r3sv		; pal12: PM (R3c) kept, restored after the halt
	endc
	ifne	FAST_MASK&FASTG_V		; M6-1: the front end's CPU-only data, fast -> chip
	ifd	R3C_FAST
	ifnd	FAST_R3K		; lv2: PM's head is in fast RAM, out of this mirror's reach: R3c starts again after the
	clr.l	R3C_PMG			; halt as before (its chip mask cache is overwritten below, then poisoned)
	endc
	endc
	lea	MAP_VSHADOW,a0
	lea	FASTC_VSHADOW,a1
	ifd	R3C_TAIL		; pal9: PMC's PM_CODESZ bytes hold R3c's only copy of its routines: left alone
	move.w	#PM_CODE/4-1,d1
.cv:	move.l	(a0)+,(a1)+
	dbf	d1,.cv
	lea	PM_CODESZ(a0),a0
	lea	PM_CODESZ(a1),a1
	move.w	#(MAP_VSHADOW_SIZE-PM_CODE-PM_CODESZ)/4-1,d1
.cx:	move.l	(a0)+,(a1)+
	dbf	d1,.cx
	else
	move.w	#MAP_VSHADOW_SIZE/4-1,d1
.cv:	move.l	(a0)+,(a1)+
	dbf	d1,.cv
	endc
	endc
	ifne	FAST_MASK&FASTG_P		; M6-1: the front end's CPU-only data, fast -> chip
	lea	MAP_PIECES,a0
	lea	FASTC_PIECES,a1
	move.w	#MAP_PIECES_SIZE/4-1,d1
.cp:	move.l	(a0)+,(a1)+
	dbf	d1,.cp
	endc
	ifne	FAST_MASK&FASTG_D		; M6-1: the front end's CPU-only data, fast -> chip
	lea	MAP_SPRD,a0
	lea	FASTC_SPRD,a1
	move.w	#MAP_SPRD_SIZE/4-1,d1
.cd:	move.l	(a0)+,(a1)+
	dbf	d1,.cd
	endc
	move.w	#FAST_MASK&FASTG,ST_FC_MASK(a2)
	addq.w	#1,ST_FC_MASK+2(a2)
	movem.l	(sp)+,d0-d1/a0-a2
.x:	rts
	ifne	DEBUG_HALT
.scan:	cmp.l	(a0)+,d0
	beq.s	.sk
	addq.l	#1,ST_FC_HITS(a2)
	tst.l	ST_FC_FIRST(a2)
	bne.s	.sk
	move.l	a0,ST_FC_FIRST(a2)
	subq.l	#4,ST_FC_FIRST(a2)
.sk:	dbf	d1,.scan
	rts

fast_mpoison:
	tst.l	STATUS+ST_FBASE
	beq.s	.x
	movem.l	d0-d1/a0,-(sp)
	move.l	#$4afc4afc,d0
	ifne	FAST_MASK&FASTG_W
	lea	FASTC_WRAM,a0
	move.w	#MAP_WRAM_SIZE/4-1,d1
.w:	move.l	d0,(a0)+
	dbf	d1,.w
	endc
	ifne	FAST_MASK&FASTG_S
	lea	FASTC_SPRBUF,a0
	move.w	#MAP_SPRBUF_SIZE/4-1,d1
.s:	move.l	d0,(a0)+
	dbf	d1,.s
	endc
	ifne	FAST_MASK&FASTG_V
	lea	FASTC_VSHADOW,a0
	move.w	#MAP_VSHADOW_SIZE/4-1,d1
.pv:	move.l	d0,(a0)+
	dbf	d1,.pv
	endc
	ifne	FAST_MASK&FASTG_P
	lea	FASTC_PIECES,a0
	move.w	#MAP_PIECES_SIZE/4-1,d1
.pp:	move.l	d0,(a0)+
	dbf	d1,.pp
	endc
	ifne	FAST_MASK&FASTG_D
	lea	FASTC_SPRD,a0
	move.w	#MAP_SPRD_SIZE/4-1,d1
.pd:	move.l	d0,(a0)+
	dbf	d1,.pd
	endc
	movem.l	(sp)+,d0-d1/a0
.x:	rts
	endc
	endc

	ifd	FAST_POISON
; fast_poison, fast_poison2 (m2.py --define FAST_POISON=MASK, 15 = everything): diagnostic. After the
; relocation, fill the chip copies of the moved regions with $4AFC4AFC (ILLEGAL): whatever still runs, reads
; or writes one of them shows. MASK: 1 HAL but for its first 64 bytes (the fixed entry points), 2 PFDATA,
; 4 TINDEX, 8 R_VARS (fast_poison2, after r_init: at boot its chip address still holds packed payload, which
; the unpacker reads), 16 R_VARS at boot (that breaks a blob; kept to show it). Regions not moved are skipped.
; The work RAM and the sprite buffer have their own poison (fast_mpoison): no bit here.
; --define FAST_POISON_CTL=1: the same loops into the fast RAM above the block (a timing control).
; fast_poison: in a4 = STATUS, trashes d1/a0; fast_poison2 preserves everything. Run in the copy.
fast_poison:
	tst.l	ST_FBASE(a4)
	beq	.x
	ifd	FAST_POISON_CTL
	move.l	ST_FBASE(a4),a0
	add.l	#FAST_BLOCK-FAST_HAL,a0	; the block's end
	endc
	ifne	FAST_POISON&FAST_MASK&1
	ifnd	FAST_POISON_CTL
	lea	FASTC_HAL+64,a0
	endc
	move.w	#(hal_resident_end-hal_entry+8-64)/4-1,d1
	bsr	fast_fill
	endc
	ifne	FAST_POISON&FAST_MASK&2
	ifnd	FAST_POISON_CTL
	lea	FASTC_PFDATA,a0
	endc
	move.w	#MAP_PFDATA_SIZE/4-1,d1
	bsr	fast_fill
	endc
	ifne	FAST_POISON&FAST_MASK&4
	ifnd	FAST_POISON_CTL
	lea	FASTC_TINDEX,a0
	endc
	move.w	#MAP_TINDEX_SIZE/4-1,d1
	bsr	fast_fill
	endc
	ifne	FAST_POISON&16
	ifnd	FAST_POISON_CTL
	lea	FASTC_R_VARS,a0
	endc
	move.w	#MAP_R_VARS_SIZE/4-1,d1
	bsr	fast_fill
	endc
.x:	rts

fast_poison2:
	ifne	FAST_POISON&FAST_MASK&8
	tst.l	STATUS+ST_FBASE
	beq.s	.x
	movem.l	d1/a0,-(sp)
	ifd	FAST_POISON_CTL
	move.l	STATUS+ST_FBASE,a0
	add.l	#FAST_BLOCK-FAST_HAL,a0
	else
	lea	FASTC_R_VARS,a0
	endc
	move.w	#MAP_R_VARS_SIZE/4-1,d1
	bsr	fast_fill
	movem.l	(sp)+,d1/a0
	endc
.x:	rts

fast_fill:
	move.l	#$4afc4afc,(a0)+
	dbf	d1,fast_fill
	rts
	endc
	endc

	ifne	CAL_TICKS
; ---------------------------------------------------------------- hal_calibrate
; Runs CAL_TICKS+1 empty logic ticks through the real VERTB handler, bg_frame and tick hook
; (with a stand-in vblank body), so the busy time the measurement reports for a tick with no
; work is known: ST_CAL_* = min, max, sum of records 1..CAL_TICKS (record 0 has no start).
; Then resets the counters and the tick ring. Called with SR=$2700, a4 = STATUS, a6 = CUSTOM.
hal_calibrate:
	movem.l	d0-d4/a0-a1/a5,-(sp)
	move.l	#hal_calib_body,hal_body_vec
	st	hal_calib
	st	hal_game
	sf	hal_idle
	sf	hal_armed
	move.l	#STATUS+ST_RING,hal_ring_ptr
	lea	GAME_WRAM,a5
	clr.w	GAME_TICKFLAG(a5)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$7fff,INTREQ(a6)
	move.w	#$2000,sr
.cal:	jsr	hal_tick_end
.cw:	tst.w	GAME_TICKFLAG(a5)
	bne.s	.cw
	cmp.l	#CAL_TICKS+1,ST_TICKS(a4)
	blo.s	.cal
	move.w	#$2700,sr
	lea	STATUS+ST_RING+RREC+8,a0	; busy of record 1
	moveq	#CAL_TICKS-1,d0
	moveq	#-1,d1			; min
	moveq	#0,d2			; max
	moveq	#0,d3			; sum
.st:	move.l	(a0),d4
	cmp.l	d1,d4
	bhs.s	.s1
	move.l	d4,d1
.s1:	cmp.l	d2,d4
	bls.s	.s2
	move.l	d4,d2
.s2:	add.l	d4,d3
	lea	RREC(a0),a0
	dbf	d0,.st
	move.l	d1,ST_CAL_MIN(a4)
	move.l	d2,ST_CAL_MAX(a4)
	move.l	d3,ST_CAL_SUM(a4)
	move.l	#CAL_TICKS,ST_CAL_N(a4)
	; reset what the calibration counted
	move.l	#GAME_VBLANK,hal_body_vec
	sf	hal_calib
	sf	hal_game
	clr.l	ST_VBL(a4)
	clr.l	ST_TICKS(a4)
	clr.l	ST_RCOUNT(a4)
	lea	ST_HAL_SUM(a4),a0	; $60-$7F: costs, counts, overruns
	moveq	#8-1,d0
.cl:	clr.l	(a0)+
	dbf	d0,.cl
	clr.l	ST_OWN_MAX(a4)
	lea	STATUS+ST_RING,a0
	move.w	#RING_N*RREC/4-1,d0
.cr:	clr.l	(a0)+
	dbf	d0,.cr
	move.l	#STATUS+ST_RING,hal_ring_ptr
	move.l	#scen_table,hal_scen_ptr
	movem.l	(sp)+,d0-d4/a0-a1/a5
	rts
	endc

; a0 = start, d1.w = longs-1
hal_clear:
.c:	clr.l	(a0)+
	dbf	d1,.c
	rts

; ---------------------------------------------------------------- hal_inputs
; Writes IN0..IN3 ($180000-$180007) for vblank number ST_VBL. Preserves all registers.
; The input table (scen_table, generated from tools/analysis/m1_scenario.py) holds runs of
; constant words: dc.l from_vbl / dc.w IN0,IN1,IN2,IN3, ended by from = $FFFFFFFF. Builds
; without a scenario get a single run with the DIP preset and take IN0/IN1 from hal_pads.
hal_inputs:
	movem.l	d0-d2/a0-a1,-(sp)
	move.l	hal_scen_ptr(pc),a1
	move.l	STATUS+ST_VBL,d1
.adv:	cmp.l	12(a1),d1		; next run started?
	blo.s	.cur
	add.w	#12,a1
	bra.s	.adv
.cur:	move.l	a1,hal_scen_ptr
	move.w	4(a1),d0		; IN0
	ifeq	HAS_SCENARIO
	bsr	hal_pads		; M4 (D4): ports 2/1 -> IN0/IN1 (d0, d1)
	endif
	lea	ARC_INPUTS,a0
	move.w	d0,(a0)+		; IN0
	ifeq	HAS_SCENARIO
	move.w	d1,(a0)+		; IN1
	else
	move.w	6(a1),(a0)+		; IN1
	endif
	move.l	8(a1),(a0)+		; IN2, IN3
	move.w	d0,STATUS+ST_IN01
	ifeq	HAS_SCENARIO
	move.w	d1,STATUS+ST_IN01+2
	else
	move.w	6(a1),STATUS+ST_IN01+2
	endif
	move.l	8(a1),STATUS+ST_IN23
	movem.l	(sp)+,d0-d2/a0-a1
	rts

	ifeq	HAS_SCENARIO
; ---------------------------------------------------------------- hal_setinit (M4 S3, D10)
; The settings block at SET_BASE: the built-in defaults, the input and flow state cleared. Preserves all.
hal_setinit:
	movem.l	d0/a0-a1,-(sp)
	lea	set_dflt(pc),a0
	lea	SET_BASE,a1
	moveq	#36/4-1,d0		; s4b: up to SET_KEYS+19
.c:	move.l	(a0)+,(a1)+
	dbf	d0,.c
	moveq	#(SET_SIZE-36)/4-1,d0
.z:	clr.l	(a1)+
	dbf	d0,.z
	move.b	#SET_D_HOLD,SET_BASE+SET_HOLD
	ifd	PF_XSUB			; the sea's step by machine (session 32, decision 99; pf.s): SET_CHECK's high byte
	cmp.w	#20,cpu_type		; 1 = 8 px on a 68020, 0 = 4 px on a 68030 and above (the test disks' F1 / F2 / F3
	bhi.s	.s4			; change it: key_scan)
	addq.b	#1,SET_BASE+SET_CHECK
.s4:
	endc
	movem.l	(sp)+,d0/a0-a1
	rts
set_dflt:				; SET_MAGIC .. SET_DIPS+5
	dc.l	'MSET'
	dc.b	1,0,SET_D_SCHEME1,SET_D_SCHEME2,1,SET_D_PORT1,SET_D_CREDITS,2,1,4,4,1	; s6a: Lives 2, Easy; s4m1: MUSIC 4, EFFECTS 4, DEMO ON
	dc.b	$4e,$4f,$4c,$4d,$65,$61,$67,$44	; s4b SET_KEYS: player 1 (s10i2) the cursor keys = R L U D, RAlt RShift RAmiga, Return
	dc.b	$22,$20,$11,$32,$60,$64,$63,$42	; player 2 (s9j): D A W X = R L U D, LShift LAlt Ctrl, Tab
	dc.b	$19,$45,$ff,0			; P = pause, Esc = quit, no coin key; s4m1: SET_FILT 0 (OFF)

; ---------------------------------------------------------------- hal_pads (M4 S3, D4)
; Port 2 -> player 1 (IN0), port 1 -> player 2 (IN1): directions, fire / pin 9 / pin 5 = Buttons
; 1-3 (bits 4-6), the Start rule (bit 7, 8.2). POTINP counts from ST_VBL = POT_K on; POTGO $FF00
; is written in every body after the read. In d0 = IN0 preset, a1 = the run record (6(a1) = IN1
; preset); out d0 = IN0, d1 = IN1 (active low). Preserves the rest.
hal_pads:
	movem.l	d2-d6/a0/a2-a3,-(sp)
	lea	CUSTOM,a0
	lea	SET_BASE,a2
	lea	GAME_WRAM+$588,a3	; the players' state words (0 or 4: out)
	bsr	key_scan		; s4b: the keys -> KEY_CUR
	moveq	#0,d5
	moveq	#POT_K,d1
	cmp.l	STATUS+ST_VBL,d1
	bhi.s	.np			; ST_VBL < K: the pot pins not yet
	move.w	POTINP(a0),d5
	not.w	d5			; 1 = pressed
.np:	move.w	#$ff00,POTGO(a0)	; pins 5 and 9 of both ports driven high again
	move.b	CIAA_PRA,d4
	not.b	d4			; bit 7 = port 2 fire, bit 6 = port 1 fire
	move.w	JOY0DAT(a0),d2		; port 1 -> player 2
	move.b	d4,d6
	add.b	d6,d6
	bsr.s	pad_read
	moveq	#1,d2
	bsr	pad_cd32		; c32a: a CD32 pad in port 1?
	tst.b	SET_DEV+1(a2)
	bne.s	.p1			; "joystick": always counted
	move.w	2(a3),d1
	beq.s	.p0
	subq.w	#4,d1
	bne.s	.p1
.p0:	moveq	#0,d3			; auto: only while player 2 is in (Q6)
.p1:	move.b	d3,SET_RAW+1(a2)
	move.w	JOY1DAT(a0),d2		; port 2 -> player 1
	move.b	d4,d6
	lsr.w	#4,d5			; its pins (bits 14, 12) -> 10, 8
	bsr.s	pad_read
	moveq	#0,d2
	bsr	pad_cd32		; c32a: a CD32 pad in port 2?
	move.b	d3,SET_RAW(a2)
	move.w	d0,d6
	bsr.s	pad_player
	move.w	d6,d0			; IN0
	moveq	#1,d2
	move.b	SET_RAW+1(a2),d3
	move.w	6(a1),d6
	bsr.s	pad_player
	move.w	d6,d1			; IN1
	bsr	hal_flow		; s5a: after the Start rule, so the press that leaves attract is no Start
	movem.l	(sp)+,d2-d6/a0/a2-a3
	rts

; pad_read: d2 = JOYxDAT, d6 bit 7 = fire, d5 bits 10/8 = pin 9/5 (1 = on) -> d3 = raw: bits 0-3
; R L U D, 4 fire, 5 pin 9, 6 pin 5 (1 = on). Uses d1.
pad_read:
	moveq	#0,d3
	btst	#1,d2
	beq.s	.r
	bset	#0,d3			; right
.r:	btst	#9,d2
	beq.s	.l
	bset	#1,d3			; left
.l:	move.w	d2,d1
	lsr.w	#1,d1
	eor.w	d2,d1
	btst	#8,d1
	beq.s	.u
	bset	#2,d3			; up
.u:	btst	#0,d1
	beq.s	.d
	bset	#3,d3			; down
.d:	tst.b	d6
	bpl.s	.f
	bset	#4,d3			; fire -> Button 1
.f:	btst	#10,d5
	beq.s	.p9
	bset	#5,d3			; pin 9 -> Button 2
.p9:	btst	#8,d5
	beq.s	.p5
	bset	#6,d3			; pin 5 -> Button 3
.p5:	rts

; pad_player: d2 = p, d3 = his raw, d6 = his IN word preset -> d6 = his IN word. Uses d1, d4, d5.
; The Start rule (8.2): while his state word is 0 or 4, a new press of a button latches state+1,
; and Start (bit 7) holds while the latch equals state+1; once he is in, the latch is cleared.
pad_player:
	move.w	d2,d5
	add.w	d5,d5			; 2p
	move.w	0(a3,d5.w),d1		; his state word
	beq.s	.out
	cmp.w	#4,d1
	bne.s	.in
.out:	tst.w	$1a4-$588(a3)
	beq.s	.in			; s5a: no credit left: no Start and no latch (C1)
	addq.w	#1,d1			; the latch value
	move.b	KEY_PRV-SET_BASE(a2,d2.w),d5
	not.b	d5
	and.b	KEY_CUR-SET_BASE(a2,d2.w),d5	; s4b: a new press of his Button or Start keys
	move.b	SET_PREV(a2,d2.w),d4
	not.b	d4
	and.b	d3,d4
	or.b	d5,d4
	move.w	d2,d5
	add.w	d5,d5			; 2p again
	and.b	#$f0,d4			; a new press of Button 1, 2 or 3 (or a CD32 pad's Play)
	beq.s	.old
	cmp.b	#FL_MENU,FL_ST(a2)
	beq.s	.old			; s5b: on the menu a press selects (hal_menu sets the latch)
	move.b	STATUS+ST_VBL+3,d4	; s11i2 (S4): an in-game latch: high byte its vblank stamp (odd: not 0)
	or.b	#1,d4
	move.b	d4,SET_LATCH(a2,d5.w)
	move.b	d1,SET_LATCH+1(a2,d5.w)
.old:	cmp.b	SET_LATCH+1(a2,d5.w),d1
	bne.s	.sch
	tst.b	SET_LATCH(a2,d5.w)
	beq.s	.st			; 0: the join screen's latch (hal_menu .lt): held until he is in
	move.b	STATUS+ST_VBL+3,d4
	or.b	#1,d4
	sub.b	SET_LATCH(a2,d5.w),d4
	cmp.b	#50,d4
	bcs.s	.st			; s11i2: taken by the game within 50 vblanks, else lost (a fresh press joins)
	clr.w	SET_LATCH(a2,d5.w)
	bra.s	.sch
.st:	bset	#7,d3			; Start
	bra.s	.sch
.in:	clr.w	SET_LATCH(a2,d5.w)
.sch:	btst	d2,SET_PAD(a2)
	bne.s	.wired			; a CD32 pad: the 3-button reading (c32a; design 19 Q7)
	cmp.b	#3,SET_SCHEME(a2,d2.w)
	bcc.s	.wired			; 3 buttons: the pins as wired
	bsr	pad_sch			; 1 or 2 buttons (s3d)
.wired:	move.b	SET_RAW(a2,d2.w),SET_PREV(a2,d2.w)
	not.b	d3
	and.b	d3,d6			; active low
	move.b	KEY_CUR-SET_BASE(a2,d2.w),d3
	and.b	#$7f,d3			; s4b: his keys, 3 buttons (Start: the rule)
	not.b	d3
	and.b	d3,d6
	rts

; hal_flow (s5a; design 9.1, 9.2, 9.4, 19 Q3): the flow state FL_ST. In a2 = SET_BASE, a3 = the state words.
; Uses d2-d5, a0; d0 / d1 = IN0 / IN1 (s5d: the hurry). A game ($1A8 <> 0) -> FL_GAME; its end ($1A8 falls: game over or quit) clears the credit
; word, so the game goes to attract -> FL_ATTRACT; in attract a press (a button of a counted port or a
; key, after a body with none down) writes $1A4 := N, so the game leaves attract -> FL_MENU.
hal_flow:
	move.b	SET_RAW(a2),d3
	or.b	SET_RAW+1(a2),d3
	and.b	#$70,d3			; a button of either port
	or.b	KEY_CUR-SET_BASE(a2),d3
	or.b	KEY_CUR+1-SET_BASE(a2),d3	; or a key of either set
	move.b	FL_ANY(a2),d4
	move.b	d3,FL_ANY(a2)
	tst.w	$1a8-$588(a3)		; the players in the game
	beq	.no
	cmp.b	#FL_GAME,FL_ST(a2)
	beq.s	.g
	move.b	#FL_GAME,FL_ST(a2)
	clr.w	FL_HU(a2)		; s5d: no hurry at the game's start
; s5d (19 decision 14): a counting player (state 4, his countdown $1714 + 2p > 0): a new press of left or
; right on his port or keys (with no credit left also his buttons, Start key, Play) holds his Button 1
; (IN bit 4) for HURRY_T bodies, the arcade's hurry: one count per tap. The other player's never.
.g:	lea	GAME_WRAM+$1714,a0	; the countdowns
	moveq	#1,d2
.gh:	move.w	d2,d5
	add.w	d5,d5			; 2p
	moveq	#$03,d4			; R L
	tst.w	$1a4-$588(a3)
	bne.s	.gc
	move.b	#$f3,d4			; no credit left: his buttons too
.gc:	move.b	SET_RAW(a2,d2.w),d3
	or.b	KEY_CUR-SET_BASE(a2,d2.w),d3
	and.b	d4,d3			; his tap set down
	move.b	FL_HU(a2,d2.w),d4
	cmp.w	#4,0(a3,d5.w)
	bne.s	.gz			; not out
	tst.w	0(a0,d5.w)
	beq.s	.gz			; not counting
	bclr	#7,d4
	tst.b	d3
	beq.s	.gb			; none down
	tst.b	FL_HU(a2,d2.w)
	bmi.s	.gd			; down in the last body: no new tap
	cmp.b	#127-HURRY_T,d4
	bhi.s	.gd			; full
	add.b	#HURRY_T,d4		; a tap: HURRY_T bodies more
.gd:	bset	#7,d4
.gb:	move.b	d4,d3
	and.b	#$7f,d3
	beq.s	.gs
	subq.b	#1,d4
	tst.w	d2
	bne.s	.g1
	bclr	#4,d0			; IN0: player 1's Button 1 down
	bra.s	.gs
.g1:	bclr	#4,d1			; IN1
.gs:	move.b	d4,FL_HU(a2,d2.w)
	dbf	d2,.gh
	rts
.gz:	clr.b	FL_HU(a2,d2.w)
	dbf	d2,.gh
	rts
.no:	moveq	#0,d2			; s6c (10.2): every body outside a game drives the DIP words from the
	move.b	SET_LIVES(a2),d2	; settings (after the boot's DIP read $004E2A; on the options screen;
	move.w	d2,$17d0-$588(a3)	; DEFAULTS): Lives 1-4 -> $17D0 (READ $0047C0: field + 1)
	move.b	SET_DIFF(a2),d2
	move.w	d2,$17da-$588(a3)	; Difficulty 0-3 -> $17DA (READ $0047CC: the field, MAME's order)
	addq.w	#3,d2
	move.w	d2,$17e4-$588(a3)	; and $17E4 = $17DA + 3 (READ $004E4A), the word the hits read
	moveq	#1,d2			; s4m1: DEMO SOUND ON 1 -> $17D6 0, OFF 0 -> 1 (READ $0047B2: a DIP bit;
	sub.b	SET_DEMO(a2),d2		; $00031E: non-zero with no credit = the attract muted, $000326)
	move.w	d2,$17d6-$588(a3)
	cmp.b	#FL_GAME,FL_ST(a2)
	bne.s	.at
	clr.w	$1a4-$588(a3)		; the game ended: no credit left, so attract (9.4)
	clr.b	FL_ST(a2)		; FL_ATTRACT
	rts
.at:	tst.b	FL_ST(a2)
	beq.s	.a0
	tst.w	$1a4-$588(a3)
	bne.s	.jc			; the menu, with its credits
	clr.b	FL_ST(a2)		; s5b: the menu without credit (the game's RAM clear after the press): attract
	rts
.jc:	cmp.b	#4,FL_MS(a2)
	bne.s	.r			; s5c: the join screen's countdown FL_T0, in bodies
	move.w	FL_T0(a2),d2
	beq.s	.r
	moveq	#1,d4
.jh:	move.b	SET_RAW(a2,d4.w),d3
	or.b	KEY_CUR-SET_BASE(a2,d4.w),d3
	and.b	#$f0,d3			; his button, Start key or Play down
	beq.s	.jn
	btst	d4,FL_CUR(a2)
	bne.s	.j4			; a joined player's: 4 times as fast
.jn:	dbf	d4,.jh
	subq.w	#1,d2
	bra.s	.jw
.j4:	subq.w	#4,d2
	bcc.s	.jw
	moveq	#0,d2
.jw:	move.w	d2,FL_T0(a2)
	rts
.a0:	tst.b	d4
	bne.s	.r			; something was down in the last body
	tst.b	d3
	beq.s	.r
	moveq	#0,d2
	move.b	SET_CRED(a2),d2
	move.w	d2,$1a4-$588(a3)	; N credits: the game leaves attract (9.2)
	move.b	#FL_MENU,FL_ST(a2)
	clr.w	FL_MS(a2)		; s5b: the menu to draw, its cursor on START GAME
.r:	rts

; hal_menupatch (s5b; design 9.3, C6): the 16 bytes of scene 1's two Start tests at $000360 become
; jsr hal_menu / beq.w $000390 / 3 nops, falling into the start at $000370. At boot, before cpu_flush.
hal_menupatch:
	ifd	BANK
	move.w	#$4eb9,$200.w		; M6-5: main's loop top (tst.w $17B6(a5) / bne.w $00021A) -> jsr ld_scene (load.s:
	move.l	#ld_scene,$202.w	; the scene's unit, then the same tst.w) / bne.s $00021A
	move.w	#$6612,$206.w
	ifnd	LD_MAPOFF
	move.w	#$4eb9,$2df2.w		; gmap: the map timer's pass ($002DF2: adda.w #$a,a7 / subq.b #1,$1d4(a5)) ->
	move.l	#ld_map,$2df4.w		; jsr ld_map / nop (load.s: a map end's change over the frozen map)
	move.w	#$4e71,$2df8.w
	endc
	endc
	ifnd	XCC_OLD			; (XCC_OLD: a measuring control without it)
	move.w	#$f8,$331e.w		; the author, 2026-12-19 (deferred 282): level 3's cable car ($0032B2's set-up, $00331C
					; move.w #$f7,$50e(a5) = draw slot 3's y): the pavement block in front of the car (record
					; $6818, 8 x 7 tiles, a copy of the background one line up on the arcade too) one line lower
	endc
	lea	$360.w,a0
	move.w	#$4eb9,(a0)+		; jsr abs.l
	move.l	#hal_menu,(a0)+
	move.l	#$67000028,(a0)+	; beq.w $000390
	move.l	#$4e714e71,(a0)+
	move.w	#$4e71,(a0)
	move.w	#$4eb9,$1d9c6		; s8f2: the demo's two step-loop arms -> jsr hal_step_end
	move.l	#hal_step_end,$1d9c8
	move.w	#$4eb9,$1df12
	move.l	#hal_step_end,$1df14
	move.w	#$4eb9,$1d32		; s8t4x: the attract's coin picture ($1d32: tst/beq/draw) ->
	move.l	#hal_coinline,$1d34	; jsr hal_coinline / bra.w $0020d4 (the block's own exit)
	move.l	#$6000039a,$1d38
	lea	$1e685,a1		; s8t4x: the countdown's no-credit line, in place (12 chars, its
	lea	.nc(pc),a0		; one reader is $002762; its 0 stays)
	moveq	#12-1,d0
.nl:	move.b	(a0)+,(a1)+
	dbf	d0,.nl
	move.l	#hal_howto,$1def8	; s8t5x: the how-to demo's caption call ($01DEF6 jsr abs.l)
	move.l	#hal_howto_pan,$1d8f2	; s8t5x: the panel's 3 redraws ($01E04E) and 2 labels ($004170)
	move.l	#hal_howto_pan,$1df0a
	move.l	#hal_howto_pan,$1df44
	move.l	#hal_howto_lbl,$1d95c
	move.l	#hal_howto_lbl,$1d984
	move.w	#$4eb9,$1df76		; s8t5x: the demo's end clear ($01DF76, 16 bytes) -> jsr hal_howto_end
	move.l	#hal_howto_end,$1df78
	move.w	#$6008,$1df7c		; bra.s $01DF86
	lea	$4ca.w,a0		; s10i1 (S10 G1/G2): phase $50's step ($0004CA, 18 bytes) -> moveq #$20,d0 /
	move.l	#$70207220,(a0)+	; moveq #$20,d1 / lea $01B66A,a0 / jsr hal_bq / bra.s $0004E0
	move.w	#$41f9,(a0)+
	move.l	#$1b66a,(a0)+
	move.w	#$4eb9,(a0)+
	move.l	#hal_bq,(a0)+
	move.w	#$6004,(a0)
	ifnd	XBQ_OLD			; (XBQ_OLD: a measuring control without them)
	lea	$894.w,a0		; hw26 X1 (session 33 continued): P + Esc in stage 2's bonus round did not quit (only
	move.l	#$70307220,(a0)+	; $0004CA's round had hal_bq). Stage 2's phase $50 step ($000894, 26 bytes) ->
	move.w	#$41f9,(a0)+		; moveq #$30,d0 / moveq #$20,d1 / lea $01BB92,a0 / clr.w -(a7) / jsr hal_bq /
	move.l	#$1bb92,(a0)+		; addq.l #2,a7 / bra.s $0008AE
	move.l	#$42674eb9,(a0)+
	move.l	#hal_bq,(a0)+
	move.l	#$548f6004,(a0)
	lea	$b6c.w,a0		; stage 3's ($000B6C, 22 bytes) -> moveq #$40,d0 / moveq #$20,d1 / lea $01BFB2,a0 /
	move.l	#$70407220,(a0)+	; jsr hal_bq / bra.s $000B82
	move.w	#$41f9,(a0)+
	move.l	#$1bfb2,(a0)+
	move.w	#$4eb9,(a0)+
	move.l	#hal_bq,(a0)+
	move.w	#$6004,(a0)
	lea	$e3e.w,a0		; stage 4's ($000E3E, 28 bytes) -> moveq #$50,d0 / moveq #$20,d1 / lea $01BB92,a0 /
	move.l	#$70507220,(a0)+	; move.w #1,-(a7) / jsr hal_bq / addq.l #2,a7 / bra.s $000E5A
	move.w	#$41f9,(a0)+
	move.l	#$1bb92,(a0)+
	move.l	#$3f3c0001,(a0)+
	move.w	#$4eb9,(a0)+
	move.l	#hal_bq,(a0)+
	move.l	#$548f6004,(a0)
	endc
	ifd	CONTENT_S1
	move.l	#$4e714e71,$1cfa	; s3i2a (M5 Q5): the attract's stage counter ($1B2 += 1 at $001CFA, 4 bytes)
					; -> 2 nops: every cycle previews stage 1 with song $17
	move.w	#5,$1e36		; the short attract (A5+$1B0's chain, s3i2a note 4): state 2's exit 3 -> 5
	move.w	#$e,$1f48		; (no grey, no ranking), state 6's exit 7 -> $E (no story, no bios),
	clr.w	$204a			; state $E's exit $F -> 0 (no FBI): street, title, how-to, street ...
	endc
	lea	.sx(pc),a0		; s8t2x: 6 more step arms (s8t2g's list) -> jsr hal_step_end
.sl:	move.l	(a0)+,d0
	beq.s	.se
	move.l	d0,a1
	move.w	#$4eb9,(a1)+
	move.l	#hal_step_end,(a1)
	bra.s	.sl
.se:	rts
.sx:	dc.l	$30b0,$325a,$329c,$3380,$3b14,$1b63e,0
.nc:	dc.b	" NO CREDITS "		; 10 letters centred in the line's 12 slots
	even

; hal_bq (s10i1; S10 G1/G2): the bonus round's step (phase $50, from $0004CA; hw26 X1: $000894, $000B6C, $000E3E too). d0 = the scene word of the next
; stage, d1 = the phase word of a quit, a0 = the step while the round goes on. A quit ($1A8 = 0, Esc): scene 0
; with phase d1 (phase $20's quit: the attract), at once, $1D5 cleared; the round over ($1D5 = 0): scene d0, phase 0; else
; the step (it returns to the caller's bra).
hal_bq:
	tst.w	GAME_WRAM+$1a8
	beq.s	.q
	tst.b	GAME_WRAM+$1d5
	beq.s	.e
	jmp	(a0)
.q:	clr.w	d6
	move.w	d1,d5
	clr.b	GAME_WRAM+$1d5		; the round's flag: not left over into the next game
	rts
	ifd	CONTENT_S1
.e:	clr.w	GAME_WRAM+$1a8		; s3i2a (M5 Q5): the round over -> the quit's path to the attract (as Esc:
	clr.l	GAME_WRAM+$588		; no players, both state words), no stage 2, no ranking entry
	bra.s	.q
	else
.e:	move.l	d0,d6
	clr.w	d5
	rts
	endc

; hal_coinline (s8t4x): the attract's coin line as text, by the game's text routine $004170 (args as
; $002762's call: x, y, string, font $1e, first slot, x step 8, flags, attribute), steady, where the
; picture was (its centre x 190, slots $258-$26a: one per letter).
COIN_X		= 190-19*4
COIN_Y		= $f3
hal_coinline:				; through howto_tx (rg: not a copy of the game's call; keeps d2)
	move.l	d2,-(sp)
	move.w	#COIN_X,d0
	move.w	#COIN_Y,d1
	move.w	#$258,d2
	lea	.t(pc),a0
	bsr	howto_tx
	move.l	(sp)+,d2
	rts
.t:	dc.b	"PRESS 1P OR 2P FIRE",0
	even

; hal_howto (s8t5x; s8t5g "For the fix"): the attract's how-to demo. On each phase change ($01DEF6) the
; game's caption ($01E138: the move's name at y $70), then under it the input in the players' BUTTONS
; settings: one line when both texts agree, "1P ..." / "2P ..." when they differ, none when both are on
; 3 (the arcade's look) or in the stick-only phases. Phase 7 / 8 (one fighter): his line only.
; HOWTO_PANEL 1: the A/B/C panel (stick + buttons: $01E04E, the lit button in $01E138, the 2 labels)
; only when both players are on 3; 0: always (the arcade). Lines: slots $323-$348 (19 each), cleared on
; each phase change and at the demo's end. A5 = work RAM.
	ifnd	HOWTO_PANEL
HOWTO_PANEL	= 1
	endc
HOWTO_S		= $323
HOWTO_Y		= $80
HOWTO_CY	= $38			; s8t6x: the panel hidden: the caption and our lines up,
HOWTO_YH	= HOWTO_CY+16		; onto the dark band where the panel was
howto_pan:				; Z = 1: the panel shows. Keeps all.
	ifne	HOWTO_PANEL
	cmp.w	#$0303,SET_BASE+SET_SCHEME
	else
	cmp.w	d0,d0
	endc
	rts
hal_howto_pan:				; for jsr $01E04E
	bsr.s	howto_pan
	bne.s	.r
	jmp	$1e04e
.r:	rts
hal_howto_lbl:				; for the labels' jsr $004170 (the caller pops)
	bsr.s	howto_pan
	bne.s	.r
	jmp	$4170
.r:	rts
hal_howto_end:				; the original's clear, then ours
	move.w	#3,-(sp)
	move.w	#$320,-(sp)
	jsr	$40e0
	addq.l	#4,sp
howto_clr:
	move.w	#38,-(sp)
	move.w	#HOWTO_S,-(sp)
	jsr	$40e0
	addq.l	#4,sp
	rts
hal_howto:
	movem.l	d0-d5/a0-a2,-(sp)
	bsr.s	howto_clr
	move.w	(a5),d3			; the phase, A5+$0
	moveq	#-1,d2
	bsr.s	howto_pan
	beq.s	.o
	lea	$8a(a5),a1		; the phase's lit button (A5+$8A+phase): none for the call
	add.w	d3,a1
	moveq	#0,d2
	move.b	(a1),d2
	move.b	#4,(a1)
.o:	jsr	$1e138			; (keeps d2-d5, a1, a2: $004C4A, $004170, $0040E0 do)
	tst.l	d2
	bmi.s	.l
	move.b	d2,(a1)
	bsr	howto_cap		; s8t6x
.l:	cmp.w	#$0303,SET_BASE+SET_SCHEME
	beq	.r			; both on 3: the arcade's caption alone
	cmp.w	#$14,d3
	bcc	.r
	lea	SET_BASE+SET_SCHEME,a2
	moveq	#0,d0
	moveq	#0,d2
	move.b	(a2)+,d0		; player 1's scheme
	move.b	(a2),d2			; player 2's
	cmp.w	#7,d3
	bne.s	.p8
	move.b	d0,d2			; P1's special shot: his line
.p8:	cmp.w	#8,d3
	bne.s	.p
	move.b	d2,d0			; P2's
.p:	bsr	howto_str
	beq.s	.r			; a stick-only phase
	move.l	a0,a1
	move.w	d2,d0
	bsr	howto_str
	move.l	a0,a2
	bsr	howto_len
	move.w	d0,d4			; P2's length
	move.l	a1,a0
	bsr	howto_len		; P1's
	move.w	#HOWTO_Y,d3		; s8t6x: d3 = the first line's y (the phase is not needed past here)
	bsr	howto_pan
	beq.s	.y
	move.w	#HOWTO_YH,d3
.y:	move.w	d3,d1
	move.w	#HOWTO_S,d2
	cmp.l	a1,a2
	bne.s	.two
	lsl.w	#2,d0
	neg.w	d0
	add.w	#$c0,d0			; centred on the caption's centre
	bsr	howto_tx
	bra.s	.r
.two:	cmp.w	d4,d0
	bcc.s	.m
	move.w	d4,d0
.m:	lsl.w	#2,d0
	neg.w	d0
	add.w	#$c0-12,d0		; the longer line ("1P " + text) centred, both left-aligned
	move.w	d0,d5
	lea	ho_1p(pc),a0
	bsr	howto_tx
	add.w	#24,d0
	addq.w	#2,d2
	move.l	a1,a0
	bsr	howto_tx
	move.w	d3,d1
	add.w	#12,d1
	move.w	d5,d0
	move.w	#HOWTO_S+19,d2
	lea	ho_2p(pc),a0
	bsr	howto_tx
	add.w	#24,d0
	addq.w	#2,d2
	move.l	a2,a0
	bsr	howto_tx
.r:	movem.l	(sp)+,d0-d5/a0-a2
	rts
howto_cap:				; s8t6x: the caption ($01E138's, slot $2BC) redrawn at y HOWTO_CY
	move.w	#$1e,-(sp)
	move.w	#$2bc,-(sp)
	jsr	$40e0
	addq.l	#4,sp
	move.l	d2,-(sp)		; the caption's text (A5+$2A + phase*4) at x $80, y HOWTO_CY for $70,
	move.w	(a5),d0			; through howto_tx (rg: not a copy of the game's call; keeps d2-d5, a1, a2)
	add.w	d0,d0
	add.w	d0,d0
	lea	$2a(a5),a0
	move.l	(a0,d0.w),a0
	move.w	#$80,d0
	move.w	#HOWTO_CY,d1
	move.w	#$2bc,d2
	bsr	howto_tx
	move.l	(sp)+,d2
	rts
howto_str:				; d0 = scheme 1-3, d3 = phase: a0 = the text, Z = 1 none
	subq.w	#1,d0
	cmp.w	#2,d0
	bls.s	.k
	moveq	#2,d0
.k:	mulu	#20,d0
	add.w	d3,d0
	lea	ho_tab(pc),a0
	move.b	(a0,d0.w),d0
	beq.s	.r
	lea	ho_str(pc),a0
.n:	subq.b	#1,d0
	beq.s	.f
.z:	tst.b	(a0)+
	bne.s	.z
	bra.s	.n
.f:	move.l	a0,d0
.r:	rts
howto_len:				; a0 = text: d0 = its length
	moveq	#-1,d0
.c:	addq.w	#1,d0
	tst.b	(a0,d0.w)
	bne.s	.c
	rts
howto_tx:				; d0 = x, d1 = y, d2 = first slot, a0 = text (the caption's args). Keeps d0.
	move.w	d0,-(sp)
	clr.w	-(sp)
	clr.w	-(sp)
	move.w	#8,-(sp)
	move.w	d2,-(sp)
	move.w	#$1e,-(sp)
	move.l	a0,-(sp)
	move.w	d1,-(sp)
	move.w	d0,-(sp)
	jsr	$4170
	lea	$12(sp),sp
	move.w	(sp)+,d0
	rts
; the text per phase 0-$13 (0 none), schemes 1, 2, 3 (s8t5g 2)
ho_tab:	dc.b	0,0,1,2,6,9,12,15,15,18,26,21,22,1,1,1,1,1,0,2	; s9j: phase 10 (run) 26
	dc.b	0,0,1,3,7,10,13,16,16,19,26,21,23,1,1,1,1,1,0,3
	dc.b	0,0,4,5,8,11,14,17,17,20,26,24,25,4,4,4,4,4,0,5
ho_1p:	dc.b	"1P",0
ho_2p:	dc.b	"2P",0
ho_str:	dc.b	"FIRE",0,"UP AND FIRE",0,"BOTH BUTTONS",0,"BUTTON A",0,"BUTTON B",0
	dc.b	"JUMP THEN FIRE",0,"BOTH THEN FIRE",0,"B THEN A",0,"UP SIDE AND FIRE",0
	dc.b	"SIDE AND BOTH",0,"SIDE AND B",0,"DOWN AND FIRE",0,"BUTTON 2",0,"BUTTON C",0
	dc.b	"SIDE AND FIRE",0,"SIDE AND 2",0,"SIDE AND C",0,"HOLD FIRE",0,"DOWN AND BOTH",0
	dc.b	"B AND C",0,"RUN THEN FIRE",0,"RUN THEN UP FIRE",0,"RUN THEN 2",0,"RUN THEN A",0
	dc.b	"RUN THEN B",0,"TAP A SIDE TWICE TO RUN",0
	even

; hal_menu (s5b; design 9.3, 11.1, 19 Q1, Q3): the menu, by way A, called by main from the start
; screen's later passes (hal_menupatch), A5 = GAME_WRAM. A Start word set: Z = 0, the game's start at
; $000370 follows. Else it returns to $00039E (no prompt). FL_MS: 0 draw, 1 the menu, 2 options (a
; stub: S6), 3 starting (a fire / Return on START GAME set the Start rule's latch of each player who
; pressed: pad_player holds his Start). Idle MENU_IDLE bodies, or this screen outside the menu (9.4):
; attract (D6 := 0, $1A4, $1B0, $1C2 := 0; 9.3).
MENU_IDLE	= 1500			; 30 s at 50 Hz (19 Q3)
HOLD_T		= 50			; s10i2: the start's hold, 1 s in vblanks (the joined markers steady, input ignored)
JOIN_T		= 500			; s5c: the join screen's countdown, 10 s in vblank bodies (19 Q1)
MENU_ENT	= 650			; the prompt's entries (HUD range, spr.s:86): the cursor, then 17 letters
MENU_X		= $98
MENU_Y		= $20
hal_menu:
	movem.l	d0-d7/a0-a4/a6,-(sp)
	lea	SET_BASE,a2
	move.w	$1790(a5),d0
	or.w	$1792(a5),d0
	ifd	KA_SNDT
	bne	.g0			; fk2 (K4): ld_unit's own sound set back first
	else
	bne	.go			; a Start word: the game's own start
	endc
	cmp.b	#FL_MENU,FL_ST(a2)
	bne	.att			; the start screen outside the menu (9.4)
	moveq	#0,d3			; the new presses of both players
	moveq	#0,d4			; bit p: his select (a button, Start, Return)
	moveq	#1,d2
.rd:	move.b	SET_RAW(a2,d2.w),d0
	or.b	KEY_CUR-SET_BASE(a2,d2.w),d0
	move.b	FL_PRV(a2,d2.w),d1
	move.b	d0,FL_PRV(a2,d2.w)
	not.b	d1
	and.b	d0,d1
	or.b	d1,d3
	and.b	#$f0,d1
	beq.s	.ns
	bset	d2,d4
.ns:	dbf	d2,.rd
	move.w	STATUS+ST_VBL+2,d5
	move.b	FL_MS(a2),d0
	bne.s	.m1
	move.w	d5,FL_T0(a2)		; 0: draw the menu
	bsr	menu_draw
	move.b	#1,FL_MS(a2)
	bra	.stay
.m1:	cmp.b	#4,d0
	beq	.join			; s5c: the join screen
	cmp.b	#6,d0
	beq	.hold			; s10i2: the start's hold
	tst.b	d3
	beq.s	.id
	move.w	d5,FL_T0(a2)		; a press: not idle
.id:	sub.w	FL_T0(a2),d5
	cmp.w	#MENU_IDLE,d5
	bcc	.att			; left alone 30 s: attract (Q3)
	subq.b	#1,d0
	bne	.m2
	tst.b	d4			; 1: the menu
	bne.s	.sel
	moveq	#0,d0
	btst	#2,d3			; up
	bne.s	.cur
	moveq	#1,d0
	btst	#3,d3			; down
	beq	.stay
.cur:	cmp.b	FL_CUR(a2),d0		; s4m2c: a move sounds (opt_mc); up on the top line moves nothing
	beq.s	.cu1
	bsr	opt_mc
.cu1:	move.b	d0,FL_CUR(a2)
	bsr	menu_cur
	bra	.stay
.sel:	bsr	menu_clr
	tst.b	FL_CUR(a2)
	bne	.opt
	move.w	#JOIN_T,FL_T0(a2)	; s5c: START GAME: the join screen (FL_CUR 0: nobody in)
	st.b	RD_BASE+RD_SN		; s4m2c: no second sounded yet (RD_SN: the countdown's last, opt_mn)
	move.b	#4,FL_MS(a2)
	bra	.stay
.join:	moveq	#0,d5
	move.w	FL_T0(a2),d5
	bne	.jd
	bsr	menu_clr		; the countdown's end
	tst.b	FL_CUR(a2)
	beq.s	.jz			; nobody joined: no hold
	move.w	STATUS+ST_VBL+2,FL_T0(a2)	; s10i2: the hold (FL_MS 6) for HOLD_T vblanks: the joined markers
	move.b	#6,FL_MS(a2)		; steady, the others hidden (menu_mk), input ignored; then the start as before
	bra	.stay
.hold:	sub.w	FL_T0(a2),d5		; d5 = ST_VBL's low word
	cmp.w	#HOLD_T,d5
	bcs	.stay
.jz:	bsr	mk_clr			; s8t5jx, s9i: the join's end (both paths): no marker
	move.b	FL_CUR(a2),d4
	beq	.stay0			; nobody joined: the menu (FL_MS 0, the cursor on START GAME)
	clr.b	FL_CUR(a2)
	lea	$588(a5),a3		; the joined: the state words
	moveq	#1,d2
.lt:	btst	d2,d4
	beq.s	.l1
	move.w	d2,d1
	add.w	d1,d1
	move.w	0(a3,d1.w),d0
	addq.w	#1,d0
	move.w	d0,SET_LATCH(a2,d1.w)	; his Start held by pad_player until he is in
.l1:	dbf	d2,.lt
	move.b	#3,FL_MS(a2)
	bra	.stay
.jd:	move.b	FL_CUR(a2),d0		; joins: his new press, a credit left for him ($1A4 - joined)
	move.w	$1a4(a5),d1
	btst	#0,d0
	beq.s	.j0
	subq.w	#1,d1
.j0:	btst	#1,d0
	beq.s	.j1
	subq.w	#1,d1
.j1:	moveq	#1,d2
.jl:	btst	d2,d4
	beq.s	.jx
	btst	d2,d0
	bne.s	.jx			; in already (his presses hurry: hal_flow)
	tst.w	d1
	ble.s	.jx
	bset	d2,d0
	subq.w	#1,d1
.jx:	dbf	d2,.jl
	move.b	d0,FL_CUR(a2)
	cmp.b	#3,d0
	bne.s	.jq
	clr.w	FL_T0(a2)		; s9i: both in: the next pass ends the countdown (no withdrawal: s9d 3a)
.jq:	subq.w	#1,d5
	divu	#50,d5			; the seconds left, 9..0
	cmp.b	RD_BASE+RD_SN,d5	; s4m2c: a new second: the countdown sound (RD_SN is free outside OPTIONS)
	beq.s	.jw
	move.b	d5,RD_BASE+RD_SN
	bsr	opt_mn
.jw:
	lea	-16(sp),sp
	move.l	sp,a0
	lea	menu_s4(pc),a1
.jy:	move.b	(a1)+,(a0)+
	bne.s	.jy
	add.b	#'0',d5
	move.b	d5,9(sp)
	btst	#0,d0
	bne.s	.k1
	move.b	#' ',(sp)		; P1 not in: blank
	move.b	#' ',1(sp)
.k1:	btst	#1,d0
	bne.s	.k2
	move.b	#' ',12(sp)
	move.b	#' ',13(sp)
.k2:	move.l	sp,a0
	moveq	#MENU_Y,d1
	move.w	#MENU_ENT,d2		; entries 650-663 at x $88 (menu_tx), fixed length: no clear
	bsr	menu_tx
	lea	16(sp),sp
	bra	.stay
.opt:	move.b	#2,FL_MS(a2)		; s6a OPTIONS (19 Q9 (ii)): the test screen's frame $005AF8 redone,
	clr.b	FL_CUR(a2)		; then the lines (opt_draw); FL_CUR = the line, 0-10
	clr.b	RD_BASE+RD_PG		; s4m1: the OPTIONS page
	clr.b	RD_BASE+RD_SN		; s4m2: the SOUND TEST's number
	move.w	#OPT_KN,-(sp)		; s6b option 1 (decisions 16, 17): no clear; the wall stays, the cards go
	move.w	#OPT_K0,-(sp)		; (scene 1's metasprites at entries 700 / 800; the menu's text: opt_draw)
	jsr	$40e0.w
	addq.l	#4,sp
	lea	$4400(a5),a3		; the wall's palette (bank 2, palette 0, scene 1's first pass) x 0.35:
	moveq	#15,d2			; each 5-bit component c := (45 c + 64) >> 7
.dk:	move.w	(a3),d0
	moveq	#0,d1
	moveq	#10,d3
.dq:	move.w	d0,d4
	lsr.w	d3,d4
	and.w	#31,d4
	mulu	#45,d4
	add.w	#64,d4
	lsr.w	#7,d4
	lsl.w	d3,d4
	or.w	d4,d1
	subq.w	#5,d3
	bpl.s	.dq
	move.w	d1,(a3)+
	dbf	d2,.dk
	or.b	#4,$1b6(a5)		; bank 2 changed
	lea	SET_BASE,a2
	lea	$4000(a5),a3		; the sprite palettes' shadow
	moveq	#4,d2
.op:	move.w	d2,d0
	lsl.w	#5,d0
	pea	0(a3,d0.w)		; palette d2 := $021A62 + 32 (d2 & 3), as the frame
	and.l	#$60,d0		; s6a2: .l (d0's high word is not 0)
	add.l	#$21a62,d0
	move.l	d0,-(sp)
	jsr	$42d4.w
	addq.l	#8,sp
	dbf	d2,.op
	or.b	#1,$1b6(a5)		; the sprite palettes changed
	bsr	opt_draw
	bra	.stay
.m2:	subq.b	#1,d0
	beq.s	.o2
	subq.b	#3,d0
	bne	.stay			; 3: starting
	bsr	rd_body			; s7a 5: the redefine screen
	bra	.stay
.o2:	moveq	#0,d6			; 2: options (s6a3 opt_key): d6 = the line
	move.b	FL_CUR(a2),d6
	ifd	SND_MEAS
	cmp.b	#3,RD_BASE+RD_PG
	beq	.fp			; s5m3: the FIGURES page (the measuring build has no SOUND TEST page)
	ifd	CEIL
	cmp.b	#4,RD_BASE+RD_PG
	beq	.fp			; c7b3: the CEILING page, the same keys
	endc
	else
	cmp.b	#2,RD_BASE+RD_PG
	beq	.tp			; s4m2: the SOUND TEST page
	endc
	ifd	STAGESEL
	moveq	#12,d7			; sel1: OPTIONS 12 (6 STAGE)
	else
	moveq	#11,d7			; s4m1: d7 = the lines: OPTIONS 11, SOUND 6
	endc
	tst.b	RD_BASE+RD_PG
	beq.s	.o3
	ifd	SND_MEAS
	moveq	#SP_N,d7		; s5m3: the measuring build's SOUND page: 8 lines
	else
	moveq	#6,d7
	endc
.o3:	btst	#1,KEY_FIXP-SET_BASE(a2)
	bne	.bk0			; Esc (held; it quits in a game only, s4c): leaves OPTIONS from either page
	btst	#5,d3			; s11i (O1): a new press of a player's Button 2 (pin 9, a pad's blue, his
	bne	.bk			; Button 2 key; one held into the screen is no new press): BACK as Esc
	moveq	#-1,d1			; up: -1 mod d7
	btst	#2,d3
	bne.s	.mv
	moveq	#1,d1
	btst	#3,d3			; down
	beq.s	.lr
.mv:	add.b	d1,d6
	bpl.s	.mw
	add.b	d7,d6
.mw:	cmp.b	d7,d6
	bcs.s	.mc
	moveq	#0,d6
.mc:	move.b	d6,FL_CUR(a2)
	bsr	opt_cur			; the cursor only
	bsr	opt_mc			; s4m2c: the cursor sound
	bra	.stay
.lr:	moveq	#-1,d1
	btst	#1,d3			; left
	ifd	SND_MEAS
	bne	.sv			; s5m3: .f1's lines put .sv past a short branch
	else
	ifd	STAGESEL
	bne	.sv			; sel1: the STAGE lines too
	else
	bne.s	.sv
	endc
	endc
	moveq	#1,d1
	btst	#0,d3			; right
	bne.s	.sv
	tst.b	d4
	beq	.stay
	tst.b	RD_BASE+RD_PG
	bne.s	.f1
	ifd	STAGESEL
	cmp.b	#7,d6			; sel2: fire: lines 0-6 +1 (6 STAGE), KEYS 7-8, DEFAULTS 9, SOUND 10, BACK
	else
	cmp.b	#6,d6			; fire: lines 0-5 +1, KEYS (s7a), DEFAULTS, SOUND (s4m1), BACK
	endc
	bcs.s	.sv
	ifd	STAGESEL
	cmp.b	#9,d6
	else
	cmp.b	#8,d6
	endc
	bcs.s	.rk
	beq.s	.df
	ifd	STAGESEL
	cmp.b	#10,d6
	else
	cmp.b	#9,d6
	endc
	bne	.bk
	moveq	#1,d0			; s4m1: SOUND opens the SOUND page, the cursor on its first line
.pg:	move.b	d0,RD_BASE+RD_PG	; s4m2: d0 = 2 from .f1: the SOUND TEST page
	clr.b	FL_CUR(a2)
	bsr	opt_draw
	bra	.stay
	ifd	SND_MEAS
.f1:	cmp.b	#SP_V,d6		; s5m3: lines 0-5 +1, FIGURES (page 3), BACK
	bcs.s	.sv
	bne	.bk
	moveq	#3,d0
	bra.s	.pg
	else
.f1:	cmp.b	#4,d6			; s4m1, the SOUND page: lines 0-3 +1, SOUND TEST (B6's next agent; inert), BACK
	bcs.s	.sv
	bne	.bk
	moveq	#2,d0			; s4m2: SOUND TEST opens its page
	bra.s	.pg
	endc
.df:	lea	set_dflt(pc),a0		; DEFAULTS: set_dflt's 36 b (s4m1: the SOUND page's 4 settings too)
	move.l	a2,a1
	moveq	#SET_CHECK-1,d0
.dc:	move.b	(a0)+,(a1)+
	dbf	d0,.dc
	move.w	#SET_D_CREDITS,$1a4(a5)	; the game's credit line agrees
	bsr	hal_keybuild		; s7a: the default key sets' inverse table
	moveq	#5,d6
.dv:	bsr	opt_val
	dbf	d6,.dv
	bra	.stay
.rk:	bsr	rd_open			; s7a: KEYS: a key's select opens the redefine screen
	bra	.stay
	ifd	STAGESEL
.sv:	moveq	#7,d0			; sel2: OPTIONS 0-6 (6 STAGE)
	else
.sv:	moveq	#6,d0			; a value line (s4m1: OPTIONS 0-5, SOUND 0-3): step d1 within min..max, wrapping
	endc
	tst.b	RD_BASE+RD_PG
	beq.s	.s0
	ifd	SND_MEAS
	moveq	#SP_V,d0		; s5m3: SOUND 0-5 (MEASURE, BURN)
	else
	moveq	#4,d0
	endc
.s0:	cmp.b	d0,d6
	bcc	.stay
	bsr	opt_ix
	lea	opt_tb(pc),a0
	add.w	d0,a0
	moveq	#0,d0
	move.b	(a0),d0
	move.b	0(a2,d0.w),d2
	add.b	d1,d2
	cmp.b	1(a0),d2
	bge.s	.s1
	move.b	2(a0),d2		; below min: max
.s1:	cmp.b	2(a0),d2
	ble.s	.s2
	move.b	1(a0),d2		; above max: min
.s2:	move.b	d2,0(a2,d0.w)
	cmp.b	#SET_CRED,d0
	bne.s	.s3
	ext.w	d2
	move.w	d2,$1a4(a5)		; CREDITS: $1A4 := N at once (the game's credit line agrees)
.s3:	cmp.b	#SET_DEMO,d0		; s4m1: DEMO SOUND ON: the latch pointer back at once (m5-design 12, the
	bne.s	.s4			; trap: $00030A restores it only on a credit); $17D6 follows in hal_flow
	tst.b	d2
	beq.s	.s4
	move.l	#ARC_LATCH+2,$16c(a5)	; SND_CELL ($140002)
.s4:
	ifd	SND_MEAS
	bsr	snd_mpw			; s5m3: MEASURE / BURN's shadows -> MS_MODE, BR_PCT at once
	endc
	bsr	opt_val			; the changed value only
	bsr	opt_mc			; s4m2c: a value changed: the cursor sound (EFFECTS: at its new level)
	bra	.stay
.bk:	tst.b	RD_BASE+RD_PG		; s4m1: the SOUND page's BACK / Button 2: the OPTIONS page, the cursor on SOUND
	beq.s	.bk0
	clr.b	RD_BASE+RD_PG
	ifd	STAGESEL
	move.b	#10,FL_CUR(a2)		; sel2: SOUND is line 10
	else
	move.b	#9,FL_CUR(a2)
	endc
	bsr	opt_draw
	bsr	opt_mb			; s4m2c: the back sound
	bra	.stay
.bk0:
	ifd	KA_SNDT
	bsr	ka_sb			; fk2 (K4): OPTIONS left (Esc, BACK, Button 2): ld_unit's own sound set back
	endc
	bsr	opt_mb			; s4m2c: the back sound (Esc, Button 2, BACK; the SOUND TEST's Esc after its $00)
	clr.b	FL_CUR(a2)		; BACK: the cursor on START GAME (s10i2); scene 1's first pass rebuilds the start
	clr.w	$1c2(a5)		; screen (s6a), then the menu draws
.stay0:	clr.b	FL_MS(a2)		; BACK: the menu again, the cursor on START GAME (s10i2)
.stay:	bsr	menu_mk			; s8t5jx: the 1P / 2P markers
	movem.l	(sp)+,d0-d7/a0-a4/a6
	move.l	#$39e,(sp)		; to $00039E: past the prompt
	rts
	ifd	KA_SNDT
.g0:	bsr	ka_sb			; fk2 (K4): a Start word (not reachable from OPTIONS: hooked anyway)
	moveq	#1,d0			; Z = 0 again (d0 comes back from the stack)
	endc
.go:	movem.l	(sp)+,d0-d7/a0-a4/a6	; Z = 0 kept (movem sets no flag)
	rts
; s4m2 (B6, m5-design 12, Q9): the SOUND TEST page (RD_PG 2): the number RD_SN, left / right step it ($00-$5F,
; wrapping), fire sends it (opt_snd: snd_put, the ring's one writer; the menu runs in main(), code-map 7.1),
; Button 2 returns to the SOUND page (the cursor on SOUND TEST) and sends nothing: whatever plays goes on (s5h1,
; L2: the author, 2026-12-07: "keep playing the menu tune on BACK"); Esc sends $00 and leaves OPTIONS
; (as from either page). No idle timeout here (FL_T0 refreshed: a song may be listened to in full).
	ifnd	SND_MEAS		; s5m3: the measuring build leaves the SOUND TEST page out (room)
.tp:	move.w	STATUS+ST_VBL+2,FL_T0(a2)
	moveq	#0,d0
	btst	#1,KEY_FIXP-SET_BASE(a2)
	bne.s	.te
	btst	#5,d3
	bne.s	.tb
	move.b	RD_BASE+RD_SN,d0
	tst.b	d4
	bne.s	.tf			; fire: the number sent
	moveq	#1,d1
	btst	#0,d3			; right
	bne.s	.tn
	moveq	#-1,d1
	btst	#1,d3			; left
	beq	.stay
.tn:	add.b	d1,d0
	bpl.s	.t1
	moveq	#$5f,d0
.t1:	cmp.b	#$5f,d0
	bls.s	.t2
	moveq	#0,d0
.t2:	move.b	d0,RD_BASE+RD_SN
	bsr	opt_tsn
	bsr	opt_mc			; s4m2c: the number changed: the cursor sound
	bra	.stay
.te:	bsr	opt_snd			; Esc: $00, then OPTIONS left
	bra	.bk0
.tb:	bsr	opt_mb			; Button 2: the back sound, the SOUND page (s5h1, L2: no $00: what plays goes on)
	move.b	#1,RD_BASE+RD_PG
	move.b	#4,FL_CUR(a2)
	bsr	opt_draw
	bra	.stay
.tf:
	ifd	KA_SNDT
	bsr	ka_tf			; fk2 (K4): a kept unit's song or effect: that unit's sound set in first
	endc
	bsr	opt_snd
	bra	.stay
	endc
	ifd	SND_MEAS
.fp:	btst	#1,KEY_FIXP-SET_BASE(a2)	; s5m3, the FIGURES page: Esc leaves OPTIONS; fire / Button 2: the SOUND
	bne	.bk0			; page, the cursor on FIGURES
	tst.b	d4
	bne.s	.fq
	btst	#5,d3
	beq	.stay
.fq:
	ifd	CEIL
	cmp.b	#3,RD_BASE+RD_PG	; c7b3: fire / Button 2 on FIGURES: the CEILING page; on CEILING: SOUND
	bne.s	.fq1
	move.b	#4,RD_BASE+RD_PG
	bsr	opt_draw
	bra	.stay
.fq1:
	endc
	move.b	#1,RD_BASE+RD_PG
	move.b	#SP_V,FL_CUR(a2)
	bsr	opt_draw
	bsr	opt_mb
	bra	.stay
	endc
.att:
	ifd	KA_SNDT
	bsr	ka_sb			; fk2 (K4): the idle timeout, the start screen left: ld_unit's own sound set back
	endc
	moveq	#0,d0			; s4f1 (deferred 149, the author): $00 at once, the menu's song stops (DEMO ON or OFF;
	bsr	opt_snd			; opt_snd = snd_put, past the game's DEMO gate); d0 restored by the movem below
	bsr	menu_clr
	bsr	mk_clr			; s8t5jx
	move.w	#170,-(sp)		; session 32, decision 101 (hw23's X1 a): the start screen's two character plates
	move.w	#700,-(sp)		; (sprite entries 700-769, 800-869) off now: the attract's first wipe (entries
	jsr	$40e0.w			; 150-533, drawn before them) closed UNDER the plates until the arcade's scene 0
	addq.l	#4,sp			; cleared them some 20 frames later (the arcade never leaves this screen that way)
	clr.w	$1a4(a5)
	clr.w	$1b0(a5)		; attract from its first state
	clr.w	$1c2(a5)		; scene 1's first pass next time
	clr.b	FL_ST(a2)		; FL_ATTRACT
	movem.l	(sp)+,d0-d7/a0-a4/a6
	moveq	#0,d6			; scene 0
	move.l	#$39e,(sp)
	rts

; menu_draw / menu_cur / menu_cr1 / menu_txt / menu_clr: the game's text routines $004170 and
; $0040E0 (they keep all but d0 and a0; s1d C10: no work RAM), small font $1E, step 8, palette 0.
menu_draw:
	bsr.s	menu_cur
	moveq	#MENU_Y,d1
	move.w	#MENU_ENT+1,d2
	lea	menu_s1(pc),a0
	bsr.s	menu_tx
	moveq	#MENU_Y+16,d1
	move.w	#MENU_ENT+11,d2
	lea	menu_s2(pc),a0
	bra.s	menu_tx
menu_cur:
	moveq	#MENU_Y,d1
	tst.b	FL_CUR(a2)
	beq.s	menu_cr1
	moveq	#MENU_Y+16,d1
menu_cr1:				; the cursor at y = d1
	move.w	#MENU_ENT,d2
	lea	menu_s0(pc),a0
menu_tx:				; d1 = y, d2 = the first entry, a0 = the string
	move.w	#MENU_X,d0
	cmp.w	#MENU_ENT,d2
	bne.s	.c
	sub.w	#16,d0			; the cursor, 16 px left of the lines
.c:	clr.w	-(sp)			; colour: sprite palette 0 (the prompt's, s1c C6)
	clr.w	-(sp)
	move.w	#8,-(sp)
	move.w	d2,-(sp)
	move.w	#$1e,-(sp)
	move.l	a0,-(sp)
	move.w	d1,-(sp)
	move.w	d0,-(sp)
	jsr	$4170.w
	lea	18(sp),sp
	rts
; menu_mk (s8t5jx; s8t5jf 3): the arcade's 1P / 2P markers ($002166's metasprite half, its text half
; clashes with the menu): metasprite $14A by $004492 (variant p, y $30), 1P at entries 600-603, 2P at 604-607.
; FL_MS 4 and 6 (s9i: not in the menu or options; s10i2: 6 = the hold, joined steady, others hidden), on the arcade's redraw pass (A5+$1C0 <> 0): p shown on the arcade's phase (A5+$1BC: 1 = 1P,
; 0 = 2P) or, on the join screen, steadily once joined (FL_CUR bit p); else his 4 entries cleared. 1P at x $60,
; not the arcade's $70: its columns ($70-$8F) would cover the cursor and the join line's P1 (x $88), and the
; text cannot move right: the 14-letter join line would then run under the 2P marker (x $100). Keeps a5.
MK_ENT		= 600
menu_mk:
	lea	SET_BASE,a2
	move.b	FL_MS(a2),d3
	cmp.b	#6,d3
	beq.s	.k6			; s10i2: the hold: every pass (the unjoined marker hidden at once)
	cmp.b	#4,d3
	bne.s	.r
.k:	tst.w	$1c0(a5)
	beq.s	.r
.k6:	moveq	#1,d2			; p = 1, 0
.p:	move.w	d2,d4
	lsl.w	#2,d4
	add.w	#MK_ENT,d4		; his first entry
	move.b	FL_CUR(a2),d0
	btst	d2,d0
	bne.s	.on			; joined: steady
	cmp.b	#6,d3
	beq.s	.off			; s10i2: the hold: not joined, hidden
.b:	tst.w	$1bc(a5)
	seq	d0			; $FF on 2P's phase
	add.b	d2,d0			; 1P on phase 1 (d0 0), 2P on phase 0 (d0 0)
	beq.s	.on
.off:	move.w	#4,-(sp)
	move.w	d4,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	bra.s	.n
.on:	clr.w	-(sp)
	move.w	d4,-(sp)
	move.w	#$14a,-(sp)
	move.w	d2,-(sp)		; variant p: 0 = 1P, 1 = 2P
	move.w	#$30,-(sp)
	move.w	#$60,d0
	tst.w	d2
	beq.s	.x
	move.w	#$100,d0
.x:	move.w	d0,-(sp)
	jsr	$4492.w
	lea	12(sp),sp
.n:	dbf	d2,.p
.r:	rts
mk_clr:					; both markers off
	move.w	#8,-(sp)
	move.w	#MK_ENT,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	rts
menu_clr:
	move.w	#18,-(sp)
	move.w	#MENU_ENT,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	rts

; opt_draw (s6a; design 10.3, 11.3, 19 Q9 (ii)): the options screen by way A in the test screen's columns:
; the heading (large font) at x $78 y $18, rows y $30 + 16 i: the cursor at x $20 (colour 2), the label at x
; $50 (colour 0), the value at x $B0 (colour 1); entries chained from OPT_ENT (each call's d0 = the next).
; In a2 = SET_BASE, a5 = GAME_WRAM. Preserves all.
OPT_ENT		= 600			; s6a2: past the game's credit line (590-599, drawn every pass; MEASURED)
	ifd	SND_MEAS
OPT_N		= 270			; s5m3: 600-869 (FIGURES: 6 rows up to 38; the cards' 720-869 are clear in OPTIONS)
	else
OPT_N		= 120			; entries cleared before a redraw (EST. 108 at most)
	endc
	ifd	STAGESEL
OPT_CE		= OPT_ENT+91		; sel1: STAGE's 5 letters too
	else
OPT_CE		= OPT_ENT+86		; s6a3: the cursor's entry (the heading 7 + the labels 79 before it; s4m1 SOUND)
	endc
OPT_VE		= OPT_CE+1		; s6a3: the value slots, 26 entries (opt_tb: 687-712; the SOUND page 12)
OPT_K0		= 720			; s6b: the cards past opt_draw's clear (700-719): 720-869 (MEASURED, spr dumps)
OPT_KN		= 150
OPT_HX		= $86			; s6b: the block centred (heading x / y, the rows' y, the labels' x;
	ifd	STAGESEL
OPT_HY		= $28			; sel1: 12 rows (STAGE): the block 16 px up, BACK's row ends above y 248
OPT_RY		= $40
	else
OPT_HY		= $38			; the cursor 8 px left, the values 96 px right)
OPT_RY		= $50
	endc
OPT_LX		= $5a
opt_draw:
	movem.l	d0-d7/a0-a1,-(sp)
	ifd	SND_MEAS
	bsr	snd_mps			; s5m3: MS_MODE, BR_PCT -> MEASURE / BURN's shadows
	endc
	move.w	#OPT_N,-(sp)
	move.w	#OPT_ENT,-(sp)
	jsr	$40e0.w
	clr.w	(sp)			; (sp) = the digit's string
	ifd	SND_MEAS
	ifd	CEIL
	cmp.b	#4,RD_BASE+RD_PG	; c7b3: the CEILING page (snd_mcg, sndmeas.s)
	bne.s	.nc
	bsr	snd_mcg
	addq.l	#4,sp
	bra	.z
.nc:
	endc
	cmp.b	#3,RD_BASE+RD_PG	; s5m3: the FIGURES page (snd_mfg, sndmeas.s)
	bne.s	.nf
	bsr	snd_mfg
	addq.l	#4,sp
	bra.s	.z
.nf:
	endc
	lea	menu_s2(pc),a0		; OPTIONS
	move.w	#OPT_HX,d0
	lea	opt_ln(pc),a1
	ifd	STAGESEL
	moveq	#11,d6			; sel1: 12 lines (6 STAGE)
	else
	moveq	#10,d6			; s4m1: 11 lines, 6 values
	endc
	ifd	STAGESEL
	moveq	#6,d7			; sel2: 7 values (6 STAGE)
	else
	moveq	#5,d7
	endc
	tst.b	RD_BASE+RD_PG
	beq.s	.p0
	lea	opt_s5(pc),a0		; s4m1: the SOUND page (RD_PG 1): 6 lines, 4 values
	add.w	#16,d0
	lea	opt_ls(pc),a1
	ifd	SND_MEAS
	moveq	#SP_N-1,d6		; s5m3: 8 lines, 6 values
	moveq	#SP_V-1,d7
	else
	moveq	#5,d6
	moveq	#3,d7
	endc
	ifnd	SND_MEAS
	cmp.b	#2,RD_BASE+RD_PG
	bne.s	.p0
	lea	opt_st(pc),a0		; s4m2: the SOUND TEST page: its heading (10 letters), one line, no value lines
	sub.w	#40,d0
	lea	opt_tc(pc),a1
	moveq	#0,d6
	moveq	#-1,d7
	endc
.p0:	moveq	#OPT_HY,d1
	move.w	#OPT_ENT,d2
	moveq	#0,d3
	moveq	#16,d4
	moveq	#$2a,d5
	bsr	opt_tl
	moveq	#OPT_RY,d1		; s6a3: the labels chained (600-685), then the cursor and the values
.l:	moveq	#OPT_LX,d0			; at fixed entries (opt_cur, opt_val: redrawn alone)
	move.l	a1,a0
	bsr	opt_tx
.sk:	tst.b	(a1)+
	bne.s	.sk
	add.w	#16,d1
	dbf	d6,.l
	addq.l	#4,sp
	bsr.s	opt_cur
	move.w	d7,d6
	ifnd	SND_MEAS
	bmi.s	.t
	endc
.v:	bsr.s	opt_val
	dbf	d6,.v
	ifnd	SND_MEAS
	bra.s	.z
.t:	bsr	opt_tsn			; s4m2: the number and its kind
	endc
.z:	movem.l	(sp)+,d0-d7/a0-a1
	rts
opt_ix:	move.w	d6,d0			; s4m1: d0 = opt_tb's offset of line d6 (the SOUND page's lines: its 6-9)
	tst.b	RD_BASE+RD_PG
	beq.s	.x
	ifd	STAGESEL
	addq.w	#7,d0			; sel2: OPTIONS' 7 rows (6 STAGE) first
	else
	addq.w	#6,d0
	endc
.x:	mulu	#6,d0
	rts
opt_cur:				; s6a3: the cursor at FL_CUR's line, entry OPT_CE. Preserves all
	movem.l	d0-d6/a0-a1,-(sp)
	moveq	#0,d1
	move.b	FL_CUR(a2),d1
	lsl.w	#4,d1
	add.w	#OPT_RY,d1
	moveq	#OPT_LX-12,d0			; s6c: a 4 px gap before the labels
	lea	menu_s0(pc),a0
	move.w	#OPT_CE,d2
	moveq	#2,d3
	bsr.s	opt_tx
	movem.l	(sp)+,d0-d6/a0-a1
	rts
opt_val:				; s6a3: line d6's value (0-5; s4m1 SOUND 0-3) in its slot (cleared first). Preserves all
	movem.l	d0-d6/a0-a1,-(sp)
	clr.w	-(sp)			; (sp) = the digit's string
	bsr.s	opt_ix
	lea	opt_tb(pc),a1
	add.w	d0,a1
	moveq	#0,d2
	move.b	4(a1),d2
	add.w	#OPT_VE,d2		; the slot's first entry
	moveq	#0,d0
	move.b	5(a1),d0
	move.w	d0,-(sp)
	move.w	d2,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	moveq	#0,d3
	move.b	(a1),d3
	move.b	0(a2,d3.w),d3		; the value
	moveq	#0,d0
	move.b	3(a1),d0		; its names' first index + 1, 0 = a digit
	beq.s	.dg
	add.w	d3,d0
	subq.w	#1,d0
	lea	opt_nm(pc),a0
	bra.s	.nk
.nn:	tst.b	(a0)+
	bne.s	.nn
.nk:	dbf	d0,.nn
	bra.s	.vt
.dg:	add.b	#'0',d3
	move.b	d3,(sp)
	move.l	sp,a0
.vt:	move.w	d6,d1
	lsl.w	#4,d1
	add.w	#OPT_RY,d1
	move.w	#OPT_LX+96,d0
	moveq	#1,d3
	bsr.s	opt_tx
	addq.l	#2,sp
	movem.l	(sp)+,d0-d6/a0-a1
	rts
opt_tx:					; a0 = the string, d0 = x, d1 = y, d2 = the entry, d3 = the colour; small font
	moveq	#8,d4
	moveq	#$1e,d5
opt_tl:					; d4 = the step, d5 = the font. Out: d2 = the next entry. Keeps d1, d3-d6, a1
	move.w	d3,-(sp)
	clr.w	-(sp)
	move.w	d4,-(sp)
	move.w	d2,-(sp)
	move.w	d5,-(sp)
	move.l	a0,-(sp)
	move.w	d1,-(sp)
	move.w	d0,-(sp)
	jsr	$4170.w
	lea	18(sp),sp
	move.w	d0,d2
	rts
	ifnd	SND_MEAS		; s5m3: not in the measuring build
opt_tsn:				; s4m2: RD_SN as two hex digits and its kind (STOP, SONG, EFFECT, ABSENT: the set lacks it,
	movem.l	d0-d6/a0-a1,-(sp)	; by the engine's own lookups: snd_song's command map, snd_cmd's phrase map;
	move.w	#12,-(sp)		; $1F plays silence) in the first value slot (cleared first). Preserves all
	move.w	#OPT_VE,-(sp)
	jsr	$40e0.w
	moveq	#0,d0
	move.b	RD_BASE+RD_SN,d0
	ifd	KA_SNDT
	bsr	ka_kind			; fk2 (K4): the same lookups, then the kept units' images (ka_fk)
	else
	moveq	#0,d1
	tst.b	d0
	beq.s	.k
	moveq	#3,d1
	ifd	SND_SET
	lea	SND_SET,a0
	add.w	d0,a0
	cmp.b	#$1f,d0
	bhi.s	.e
	beq.s	.k
	cmp.b	#$ff,32(a0)
	beq.s	.k
	moveq	#1,d1
	bra.s	.k
.e:	cmp.b	#$ff,65(a0)		; 96 + (d0 - $1F)
	beq.s	.k
	moveq	#2,d1
	endc
	endc
.k:	subq.l	#8,sp			; 12 b with the clear's arguments: the string
	move.l	sp,a1
	move.w	d0,d2
	lsr.w	#4,d2
	bsr.s	.hx
	moveq	#15,d2
	and.w	d0,d2
	bsr.s	.hx
	move.b	#' ',(a1)+
	lea	opt_kn(pc),a0
	bra.s	.k1
.k0:	tst.b	(a0)+
	bne.s	.k0
.k1:	dbf	d1,.k0
.cp:	move.b	(a0)+,(a1)+
	bne.s	.cp
	move.l	sp,a0
	move.w	#OPT_LX+96,d0
	moveq	#OPT_RY,d1
	move.w	#OPT_VE,d2
	moveq	#1,d3
	bsr	opt_tx
	lea	12(sp),sp
	movem.l	(sp)+,d0-d6/a0-a1
	rts
.hx:	add.b	#'0',d2
	cmp.b	#'9',d2
	bls.s	.h1
	addq.b	#7,d2
.h1:	move.b	d2,(a1)+
	rts
	endc
opt_mb:	move.l	d0,-(sp)		; s4m2c (B6, m5-design 12): the menu's sounds: opt_mb back, opt_mc cursor, opt_mn
	move.b	opt_mt+1(pc),d0		; the countdown's second: opt_mt's command (0 = none) through opt_snd (the main
	bra.s	opt_m1			; loop only; the EFFECTS level applies at the tick; DEMO SOUND never: no game send).
opt_mn:	move.l	d0,-(sp)		; Preserve all registers, not the CCR. PC-relative only (fast_reloc is full)
	move.b	opt_mt+2(pc),d0
	bra.s	opt_m1
opt_mc:	move.l	d0,-(sp)
	move.b	opt_mt(pc),d0
opt_m1:	beq.s	.x
	bsr.s	opt_snd
.x:	move.l	(sp)+,d0
	rts
opt_mt:	dc.b	0,0,0,0			; s4m2c, the author 2026-12-06: silent until picked by ear. THE MENU SOUNDS, the one place to change: cursor, back, countdown (0 = none), pad
opt_snd:				; s4m2: d0.b into the sound queue (snd_put; the main loop only). Preserves all
	ifd	SND
	ifne	SND
	movem.l	d0-d2/a0,-(sp)
	lea	SND_BLK,a0
	bsr	snd_put
	movem.l	(sp)+,d0-d2/a0
	endc
	endc
	rts

; The redefine screen (s7a; design 8.5, 19 Q5; S7): FL_MS 5, opened from the options screen by a key's select
; on P1 KEYS / P2 KEYS (a port's fire there stays inert: the screen needs the keyboard). The options' look:
; the heading, the lines UP .. START with their keys' names, the cursor on the line asked, row 8 the message
; or (after the 8th key) the test line. Per prompt: all keys up, then the first key down (Caps Lock, a code
; >= $68, P refused; this player's earlier lines or the other set: IN USE); Esc cancels (all keys up first).
; The 8th key: SET_KEYS [p] := the new set, hal_keybuild. In a2 = SET_BASE, a5 = GAME_WRAM.
RD_BASE		= KEY_INV+104		; the state (INPUT page)
RD_P		= 0			; byte: the player
RD_I		= 1			; byte: the line asked 0-7, 8 the test line, 9 leaving (all keys up first)
RD_W		= 2			; byte: nonzero = waiting until no key is down
RD_CAP		= 3			; byte: Caps Lock's bit last seen (a toggle; its press is refused)
RD_TST		= 4			; byte: KEY_CUR [p] as the test line shows it
RD_CT		= 5			; byte: s9j, nonzero = a clash's message shown (the hint again ~2 s later)
RD_CV		= 6			; byte: s9j, ST_VBL's low byte at that refusal
RD_PG		= 7			; byte: s4m1, the options' page: 0 OPTIONS, 1 SOUND (the redefine screen keeps it)
RD_NEW		= 8			; 8 bytes: the codes in the lines' order
RD_SN		= 16			; byte: s4m2, the SOUND TEST's number $00-$5F ($00 as OPTIONS opens; RD_PG 2 = its page)
	ifd	SND_MEAS
RD_MM		= 17			; byte: s5m3, MEASURE: MS_MODE's shadow 0-3 (opt_draw syncs it, .sv writes it back)
RD_MB		= 18			; byte: s5m3, BURN: BR_PCT's index 0-3 in snd_mbt (0 / 5 / 10 / 20 %)
	ifd	CEIL
RD_MC		= 19			; byte: c7b1, CEIL: MS_CEIL's shadow 0-4 (OFF LOGIC NOSPR NOBG NOBLIT)
SP_V		= 7			; c7b1: MEASURE, BURN, CEIL
SP_N		= 9			; c7b1: 7 FIGURES, 8 BACK
	else
SP_V		= 6			; s5m3: the SOUND page's value lines (MUSIC .. FILTER, MEASURE, BURN)
SP_N		= 8			; s5m3: its lines (6 FIGURES = page 3, 7 BACK; no SOUND TEST)
	endc
	endc
RD_CE		= OPT_ENT+51		; the cursor's entry (the heading 7 + the labels 44 before it)
RD_VE		= RD_CE+1		; the names: 8 slots of 6 entries
RD_ME		= RD_VE+48		; row 8: 28 entries
RD_NC		= RD_ME+28-OPT_ENT	; entries cleared at the opening and the closing
rd_open:				; d6 = the line (6, 7)
	move.w	KEY_CUR-SET_BASE(a2),d0
	and.w	#$f0f0,d0
	beq	.x			; no key's button / Start down: a port's fire, inert
	move.b	#5,FL_MS(a2)
	lea	RD_BASE,a3
	ifd	STAGESEL
	moveq	#-7,d0			; sel2: KEYS on lines 7, 8 (6 STAGE)
	else
	moveq	#-6,d0
	endc
	add.w	d6,d0
	move.b	d0,(a3)			; RD_P
	clr.b	RD_I(a3)
	clr.b	RD_CT(a3)		; s9j: no clash message
	st	RD_W(a3)
	moveq	#4,d1
	and.b	KEY_BASE+12-RD_BASE(a3),d1
	move.b	d1,RD_CAP(a3)
	lsl.w	#3,d0
	lea	SET_KEYS(a2,d0.w),a1	; today's set into the lines' order
	lea	rd_ix(pc),a0
	moveq	#0,d1
.c:	moveq	#0,d2
	move.b	(a0)+,d2
	move.b	0(a1,d2.w),RD_NEW(a3,d1.w)
	addq.w	#1,d1
	cmp.w	#8,d1
	bne.s	.c
	move.w	#RD_NC,-(sp)
	move.w	#OPT_ENT,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	moveq	#6,d0			; the heading: opt_ln's P1 KEYS / P2 KEYS
	add.b	(a3),d0
	lea	opt_ln(pc),a0
.sk:	tst.b	(a0)+
	bne.s	.sk
	subq.b	#1,d0
	bne.s	.sk
	move.w	#OPT_HX,d0
	moveq	#OPT_HY,d1
	move.w	#OPT_ENT,d2
	moveq	#0,d3
	moveq	#16,d4
	moveq	#$2a,d5
	bsr	opt_tl
	lea	rd_ln(pc),a1
	moveq	#OPT_RY,d1
	moveq	#7,d6
.l:	moveq	#OPT_LX,d0
	move.l	a1,a0
	bsr	opt_tx
.s2:	tst.b	(a1)+
	bne.s	.s2
	add.w	#16,d1
	dbf	d6,.l
	moveq	#7,d6
.v:	bsr.s	rd_val
	dbf	d6,.v
	lea	rd_h1(pc),a0		; s7b: the hint
	moveq	#0,d3
	bsr	rd_msg
	bra.s	rd_cur
.x:	rts
rd_val:					; line d6's name (slot cleared first). Preserves all
	movem.l	d0-d6/a0-a1,-(sp)
	subq.l	#8,sp
	move.w	d6,d2
	mulu	#6,d2
	add.w	#RD_VE,d2
	move.w	#6,-(sp)
	move.w	d2,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	lea	RD_BASE+RD_NEW,a0
	move.b	0(a0,d6.w),d0
	move.l	sp,a0
	bsr	key_nm
	move.l	sp,a0
	move.w	d6,d1
	lsl.w	#4,d1
	add.w	#OPT_RY,d1
	move.w	#OPT_LX+96,d0
	moveq	#1,d3
	bsr	opt_tx
	addq.l	#8,sp
	movem.l	(sp)+,d0-d6/a0-a1
	rts
rd_cur:					; the cursor on row RD_I. Preserves all
	movem.l	d0-d6/a0-a1,-(sp)
	moveq	#0,d1
	move.b	RD_BASE+RD_I,d1
	lsl.w	#4,d1
	add.w	#OPT_RY,d1
	moveq	#OPT_LX-12,d0
	lea	menu_s0(pc),a0
	move.w	#RD_CE,d2
	moveq	#2,d3
	bsr	opt_tx
	movem.l	(sp)+,d0-d6/a0-a1
	rts
rd_msg:					; row 8 := a0's string (cleared first), d3 = the colour. Preserves all
	movem.l	d0-d6/a0-a1,-(sp)
	move.l	a0,a1
	move.w	#28,-(sp)
	move.w	#RD_ME,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	tst.b	(a1)
	beq.s	.x
	move.l	a1,a0
	move.w	#OPT_RY+128,d1
	moveq	#OPT_LX,d0
	move.w	#RD_ME,d2
	bsr	opt_tx
.x:	movem.l	(sp)+,d0-d6/a0-a1
	rts
key_nm:					; d0.b = a raw code: its name at a0, 0-terminated; out a0 = at the 0
	movem.l	d0-d1/a1,-(sp)
	moveq	#'?',d1
	cmp.b	#$68,d0
	bcc.s	.ch			; no key
	and.w	#$7f,d0
	lea	knm(pc),a1
	move.b	0(a1,d0.w),d1
	bmi.s	.kp			; $80 + c: KP c
	cmp.b	#$60,d1
	bcc.s	.fk			; $61-$69: F1-F9
	cmp.b	#$20,d1
	bcc.s	.ch			; the glyph
	lea	rd_kn(pc),a1		; 1-24: rd_kn's names
.sk:	subq.b	#1,d1
	beq.s	.cp
.s2:	tst.b	(a1)+
	bne.s	.s2
	bra.s	.sk
.cp:	move.b	(a1)+,(a0)+
	bne.s	.cp
	subq.l	#1,a0
	bra.s	.x
.kp:	move.b	#'K',(a0)+
	move.b	#'P',(a0)+
	and.b	#$7f,d1
	bra.s	.ch
.fk:	move.b	#'F',(a0)+
	sub.b	#$30,d1
.ch:	move.b	d1,(a0)+
	clr.b	(a0)
.x:	movem.l	(sp)+,d0-d1/a1
	rts
rd_body:				; once per pass in FL_MS 5 (hal_menu restores every register)
	lea	RD_BASE,a3
	lea	KEY_BASE,a0
	moveq	#0,d1			; d1 = the first key down, -1 none (Caps Lock left out: a toggle)
.s0:	move.b	(a0)+,d0
	cmp.w	#$60,d1
	bne.s	.s1
	and.b	#$fb,d0
.s1:	tst.b	d0
	bne.s	.s2
	addq.w	#8,d1
	cmp.w	#$68,d1
	bne.s	.s0
	moveq	#-1,d1
	bra.s	.s3
.s2:	lsr.b	#1,d0
	bcs.s	.s3
	addq.w	#1,d1
	bra.s	.s2
.s3:	moveq	#0,d2			; d2: a refused press (a code >= $68, Caps Lock)
	tst.b	KEY_BASE+13-RD_BASE(a3)
	beq.s	.h
	clr.b	KEY_BASE+13-RD_BASE(a3)
	moveq	#1,d2
.h:	moveq	#4,d0
	and.b	KEY_BASE+12-RD_BASE(a3),d0
	cmp.b	RD_CAP(a3),d0
	beq.s	.c
	move.b	d0,RD_CAP(a3)
	or.b	d0,d2
.c:	tst.w	d1
	bmi.s	.u
	move.w	STATUS+ST_VBL+2,FL_T0(a2)	; a key down: not idle
.u:	moveq	#0,d6
	move.b	RD_I(a3),d6
	cmp.b	#9,d6
	bne.s	.e
	tst.w	d1			; 9: leaving once no key is down
	bpl.s	.x
	move.w	#RD_NC,-(sp)
	move.w	#OPT_ENT,-(sp)
	jsr	$40e0.w
	addq.l	#4,sp
	move.b	#2,FL_MS(a2)		; the options screen, the cursor on this KEYS line (FL_CUR)
	bra	opt_draw
.e:	btst	#1,KEY_FIXP-SET_BASE(a2)
	bne.s	.cn			; Esc
	btst	#5,d3			; s11i (O1): a new Button 2 press (hal_menu's d3) as Esc; in a prompt
	beq.s	.t			; (0-7) a Button 2 key down is being captured: a plain key there
	cmp.b	#8,d6
	beq.s	.t			; s11i2: the test line: a plain key (a port's Button 2: nothing)
	move.b	KEY_CUR-SET_BASE(a2),d0
	or.b	KEY_CUR+1-SET_BASE(a2),d0
	btst	#5,d0
	bne.s	.t
.cn:	move.b	#9,RD_I(a3)		; Esc: cancel, or leave the test line
	bsr	opt_mb			; s4m2c: Esc / Button 2 leaving: the back sound
.x:	rts
.t:	cmp.b	#8,d6
	bne	.p
	moveq	#0,d0			; 8: the test line: the names of his mapped keys down now (m4h 3)
	move.b	(a3),d0
	move.b	KEY_CUR-SET_BASE(a2,d0.w),d2
	cmp.b	RD_TST(a3),d2
	beq.s	.x
	move.b	d2,RD_TST(a3)
	lsl.w	#3,d0
	lea	SET_KEYS(a2,d0.w),a1
	lea	-32(sp),sp
	move.l	sp,a0
	lea	rd_ix(pc),a3
	moveq	#0,d5			; s8t6x: every held key shown: n names -> d5 = the glyphs each
	moveq	#7,d4			; (.tlw), so n names and their spaces fit row 8's 28
.tc:	btst	d4,d2
	beq.s	.td
	addq.w	#1,d5
.td:	dbf	d4,.tc
	move.b	.tlw(pc,d5.w),d5
	moveq	#7,d3
.tl:	moveq	#0,d0
	move.b	(a3)+,d0
	btst	d0,d2
	beq.s	.tn
	move.b	0(a1,d0.w),d0
	move.l	a0,d6
	bsr	key_nm
	move.l	a0,d4
	sub.l	d6,d4
	cmp.w	d5,d4
	bls.s	.tk
	move.l	d6,a0			; the name cut to d5 glyphs
	add.w	d5,a0
.tk:	move.b	#' ',(a0)+
.tn:	dbf	d3,.tl
	clr.b	(a0)
	moveq	#1,d3
	cmp.l	sp,a0
	move.l	sp,a0
	bne.s	.tw
	lea	rd_h2(pc),a0		; s7b: none down: the hint
	moveq	#0,d3
.tw:	bsr	rd_msg
	lea	32(sp),sp
	rts
.tlw:	dc.b	6,6,6,6,6,4,3,3,2,0	; s8t6x: 0-8 names held -> the glyphs each (n x (w+1) <= 28)
.p:	tst.b	RD_CT(a3)		; s9j: a clash's message ~2 s (100 bodies), then the hint again
	beq.s	.p1
	move.b	STATUS+ST_VBL+3,d0
	sub.b	RD_CV(a3),d0
	cmp.b	#100,d0
	bcs.s	.p1
	clr.b	RD_CT(a3)
	lea	rd_h1(pc),a0
	moveq	#0,d3
	bsr	rd_msg
.p1:	tst.b	d2			; 0-7: the prompts
	bne	.na
	tst.b	RD_W(a3)
	beq.s	.k
	tst.w	d1
	bpl	.x			; waiting: a key is down
	clr.b	RD_W(a3)
	rts
.k:	tst.w	d1
	bmi	.x			; no key yet
	cmp.b	SET_KEYS+16(a2),d1
	beq	.na			; P (pause) (s9j: .w)
	cmp.b	SET_KEYS+17(a2),d1
	beq	.x			; s9n2: Esc (raw, before KEY_FIXP): nothing taken, the next pass's .e cancels
	moveq	#'1',d5			; s9n: in use: his lines before (d3 = the line, d5 = the owner's digit), then the
	add.b	(a3),d5			; other player's 8 (by rd_ix: the line -> his SET_KEYS index)
	moveq	#0,d3
	bra.s	.d1
.d0:	cmp.b	RD_NEW(a3,d3.w),d1
	beq	.iu
	addq.w	#1,d3
.d1:	cmp.w	d6,d3
	bne.s	.d0
	moveq	#'2',d5
	sub.b	(a3),d5
	moveq	#1,d0
	sub.b	(a3),d0
	lsl.w	#3,d0
	lea	SET_KEYS(a2,d0.w),a1
	lea	rd_ix(pc),a0
	moveq	#0,d3
.d2:	move.b	(a0)+,d0
	cmp.b	0(a1,d0.w),d1
	beq.s	.iu
	addq.w	#1,d3
	cmp.w	#8,d3
	bne.s	.d2
	clr.b	RD_CT(a3)			; s9j (s9n: before rd_clash, which sets it with its message)
	bsr	rd_clash			; s9j: a row-net clash with his lines refused (s9n: with the other's taken, a warning)
	bne	opt_mb			; s4m2c: refused: the back sound (a tail call; opt_mb's rts as .x's)
	move.b	d1,RD_NEW(a3,d6.w)	; taken
	bsr	rd_val
	addq.b	#1,d6
	move.b	d6,RD_I(a3)
	st	RD_W(a3)
	cmp.b	#8,d6
	beq.s	.n8
	tst.b	RD_CT(a3)			; s9n: a warning shown: kept ~2 s, then the hint (.p)
	bne.s	.hc
	lea	rd_h1(pc),a0			; s7b: the hint again (a refusal's message gone)
	moveq	#0,d3
	bsr	rd_msg
.hc:	bra	rd_cur
.n8:	moveq	#0,d0			; the 8th: SET_KEYS [p] := the new set, the inverse table rebuilt
	move.b	(a3),d0
	lsl.w	#3,d0
	lea	SET_KEYS(a2,d0.w),a1
	lea	rd_ix(pc),a0
	moveq	#0,d3
.cm:	moveq	#0,d2
	move.b	(a0)+,d2
	move.b	RD_NEW(a3,d3.w),0(a1,d2.w)
	addq.w	#1,d3
	cmp.w	#8,d3
	bne.s	.cm
	bsr	hal_keybuild
	st	RD_TST(a3)
	bra	rd_cur			; the cursor on row 8
.iu:	bsr	opt_mb			; s4m2c: refused (in use): the back sound (rd_say sets RD_W)
	clr.b	RD_CT(a3)			; s9n: "IN USE BY P<n> <role>"
	lea	rd_m1(pc),a1
	lea	rd_z(pc),a4
	bra	rd_say
.na:	bsr	opt_mb			; s4m2c: a refused key: the back sound (RD_W: once per press)
	lea	rd_m2(pc),a0		; NOT ALLOWED
.r:	st	RD_W(a3)		; the prompt kept; all keys up first
	clr.b	RD_CT(a3)		; s9j
	moveq	#2,d3
	bra	rd_msg
rd_clash:				; s9j: line d6's key d1 refused (NZ; the message ~2 s, all keys up first) when it
	move.l	a4,-(sp)		; shares a matrix row net (rd_row) with a key it can be held with (s9d rule R): his
	lea	rd_row(pc),a4		; lines but itself and its UP/DOWN, LEFT/RIGHT pair, then the other player's 0-6.
	moveq	#0,d5			; Start and a modifier (row 0) pass (Z). Uses d0, d2-d5, a0-a1. d5 = 1: the other's (s9n: Z, taken, the warning ~2 s)
	cmp.w	#7,d6
	beq.s	.ok
	move.w	d1,d0
	bsr.s	.rw
	move.b	d0,d2			; d2 = its row net
	beq.s	.ok
	moveq	#0,d3			; d3 = the line: his (RD_NEW: the new keys before d6, today's after)
.o:	cmp.w	d6,d3
	beq.s	.on
	move.w	d3,d0
	eor.w	d6,d0
	subq.w	#1,d0
	bne.s	.oc
	cmp.w	#4,d6
	bcs.s	.on			; UP/DOWN, LEFT/RIGHT: never held together
.oc:	move.b	RD_NEW(a3,d3.w),d0
	bsr.s	.rw
	cmp.b	d0,d2
	beq.s	.m
.on:	addq.w	#1,d3
	cmp.w	#7,d3
	bne.s	.o
	moveq	#1,d5			; the other player's lines 0-6
	moveq	#1,d4
	sub.b	(a3),d4
	lsl.w	#3,d4
	lea	SET_KEYS(a2,d4.w),a1
	lea	rd_ix(pc),a0
	moveq	#0,d3
.p:	move.b	(a0)+,d4
	move.b	0(a1,d4.w),d0
	bsr.s	.rw
	cmp.b	d0,d2
	beq.s	.m
	addq.w	#1,d3
	cmp.w	#7,d3
	bne.s	.p
.ok:	moveq	#0,d0			; Z: accepted
	move.l	(sp)+,a4
	rts
.rw:	and.w	#$ff,d0			; d0 := code d0's row net (0 beyond the table)
	cmp.w	#$68,d0
	bcc.s	.r0
	move.b	0(a4,d0.w),d0
	rts
.r0:	moveq	#0,d0
	rts
.m:	lea	rd_cw(pc),a1			; s9n: his line: refused, "CANNOT BE HELD WITH " + its name (28 glyphs at most);
	lea	rd_z(pc),a4			; the other's: "TAKEN  JAMS P<n> <role> IN 2P" (26 at most)
	tst.b	d5
	beq.s	.m1
	lea	rd_tk(pc),a1
	lea	rd_2p(pc),a4
	moveq	#'2',d5
	sub.b	(a3),d5
.m1:	bsr	rd_say
	st	RD_CT(a3)			; the message ~2 s
	move.b	STATUS+ST_VBL+3,RD_CV(a3)
	tst.b	d5
	bne.s	.ok			; the other's: Z, taken (the warning shown, RD_CT set)
	moveq	#1,d0			; NZ: refused
	move.l	(sp)+,a4
	rts
rd_say:					; s9n: row 8 := a1's string + line d3's name (d5 = 0) or "P" d5 " " + its role
	lea	-32(sp),sp		; (UP .. RIGHT, B1-B3, START) + a4's string, colour 2; RD_W set (all keys up first).
	move.l	sp,a0			; Uses d0, d3, a0-a1
	bsr.s	.cp
	lea	rd_ln(pc),a1
	tst.b	d5
	beq.s	.c3
	move.b	#'P',(a0)+
	move.b	d5,(a0)+
	move.b	#' ',(a0)+
	cmp.w	#4,d3
	bcs.s	.c3			; UP .. RIGHT
	cmp.w	#7,d3
	beq.s	.c3			; START
	move.b	#'B',(a0)+		; B1-B3
	moveq	#'1'-4,d0
	add.b	d3,d0
	move.b	d0,(a0)+
	bra.s	.c4
.c2:	tst.b	(a1)+
	bne.s	.c2
.c3:	dbf	d3,.c2
	bsr.s	.cp
.c4:	move.l	a4,a1
	bsr.s	.cp
	move.l	sp,a0
	moveq	#2,d3
	bsr	rd_msg
	lea	32(sp),sp
	st	RD_W(a3)
	rts
.cp:	move.b	(a1)+,(a0)+		; a1's string to a0 (a0 left at its 0)
	bne.s	.cp
	subq.l	#1,a0
	rts
opt_tb:	dc.b	SET_CRED,1,6,0,0,1	; per value line: the setting, min, max, the names' first index + 1,
	dc.b	SET_LIVES,1,4,0,1,1	; s6a3: the slot (from OPT_VE), its length
	dc.b	SET_DIFF,0,3,1,2,9
	dc.b	SET_SCHEME,1,3,0,11,1
	dc.b	SET_SCHEME+1,1,3,0,12,1
	dc.b	SET_DEV+1,0,1,5,13,13
	ifd	STAGESEL
	dc.b	SET_CHECK+1,0,6,10,26,1	; sel1: STAGE (sel2: opt_tb's row 6) (sel.s SEL_SG), 0-6 shown "1".."7" (names 9-15), slot 26
	endc
	dc.b	SET_MUS,0,4,9,0,3	; s4m1: the SOUND page's lines 0-3 (slots 0-11)
	dc.b	SET_EFX,0,4,9,3,3
	dc.b	SET_DEMO,0,1,7,6,3
	dc.b	SET_FILT,0,1,7,9,3
	ifd	SND_MEAS
	dc.b	RD_BASE+RD_MM-SET_BASE,0,3,14,12,5	; s5m3: MEASURE (names 13-16), BURN (17-20)
	dc.b	RD_BASE+RD_MB-SET_BASE,0,3,18,17,2
	ifd	CEIL
	dc.b	RD_BASE+RD_MC-SET_BASE,0,4,22,19,6	; c7b1: CEIL (names 21-25), slot 19 length 6
	endc
	endc
opt_ln:	dc.b	"CREDITS",0,"LIVES",0,"DIFFICULTY",0,"P1 BUTTONS",0,"P2 BUTTONS",0,"PORT 1",0
	ifd	STAGESEL
	dc.b	"STAGE",0		; sel2: OPTIONS' line 6
	endc
	dc.b	"P1 KEYS",0,"P2 KEYS",0,"DEFAULTS",0
opt_s5:	dc.b	"SOUND",0,"BACK",0		; s4m1: the SOUND line; the SOUND page's heading
opt_ls:	dc.b	"MUSIC",0,"EFFECTS",0,"DEMO SOUND",0,"FILTER",0
	ifd	SND_MEAS
	ifd	CEIL
	dc.b	"MEASURE",0,"BURN",0,"CEIL",0,"FIGURES",0,"BACK",0	; c7b1: lines 4-8
	else
	dc.b	"MEASURE",0,"BURN",0,"FIGURES",0,"BACK",0	; s5m3: the measuring build's lines 4-7
	endc
	endc
	ifnd	SND_MEAS
opt_st:	dc.b	"SOUND TEST",0,"BACK",0	; s4m2: opt_st = the SOUND TEST page's heading
opt_tc:	dc.b	"COMMAND",0		; s4m2: its line
opt_kn:	dc.b	"STOP",0,"SONG",0,"EFFECT",0,"ABSENT",0
	endc
opt_nm:	dc.b	"VERY EASY",0,"EASY",0,"HARD",0,"VERY HARD",0,"AFTER JOINING",0,"JOYSTICK",0
	dc.b	"OFF",0,"ON",0,"OFF",0,"1",0,"2",0,"3",0,"4",0	; s4m1: 6-7 DEMO / FILTER, 8-12 the levels
	ifd	STAGESEL
	dc.b	"5",0,"6",0,"7",0		; sel1: 13-15, STAGE's 5-7 (SND_MEAS refused: sel.s)
	endc
	ifd	SND_MEAS
	dc.b	"SOUND",0,"TICK",0,"OFF",0,"STORM",0,"0",0,"5",0,"10",0,"20",0	; s5m3: 13-16 MEASURE, 17-20 BURN
	ifd	CEIL
	dc.b	"OFF",0,"LOGIC",0,"NOSPR",0,"NOBG",0,"NOBLIT",0	; c7b1: 21-25 CEIL
	endc
	endc
menu_s0:	dc.b	">",0
menu_s1:	dc.b	"START GAME",0
menu_s2:	dc.b	"OPTIONS",0
menu_s4:	dc.b	"P1  JOIN 9  P2",0	; s5c: the join line (digit at 9, P1 at 0, P2 at 12)
rd_ix:	dc.b	2,3,1,0,4,5,6,7		; s7a: the lines UP DOWN LEFT RIGHT BUTTON 1-3 START -> SET_KEYS [p] index
rd_ln:	dc.b	"UP",0,"DOWN",0,"LEFT",0,"RIGHT",0,"BUTTON 1",0,"BUTTON 2",0,"BUTTON 3",0,"START",0
rd_m1:	dc.b	"IN USE BY ",0		; s9n: + P<n> and the owner's role
rd_m2:	dc.b	"NOT ALLOWED",0
rd_cw:	dc.b	"CANNOT BE HELD WITH ",0	; s9j, s9n: + his line's name
rd_tk:	dc.b	"TAKEN  JAMS ",0		; s9n: + P<n> and the other's role, rd_2p
rd_2p:	dc.b	" IN 2P"
rd_z:	dc.b	0			; s9n: an empty string
rd_h1:	dc.b	"PRESS A KEY  ESC CANCELS",0	; s7b: the hints (lead default)
rd_h2:	dc.b	"ESC TO LEAVE",0
rd_kn:	dc.b	"TILDE",0,"HASH",0,"<>",0,"SPACE",0,"BKSP",0,"TAB",0,"ENTER",0,"RETURN",0,"ESC",0,"DEL",0
	dc.b	"UP",0,"DOWN",0,"RIGHT",0,"LEFT",0,"F10",0,"HELP",0,"LSHIFT",0,"RSHIFT",0,"CAPS",0,"CTRL",0
	dc.b	"LALT",0,"RALT",0,"LAMIGA",0,"RAMIGA",0
knm:	dc.b	1,"1234567890-=",$5c,"?",$b0		; s7a: raw code $00-$67 -> the name: >= $20 the glyph,
	dc.b	"QWERTYUIOP[]?",$b1,$b2,$b3		; $80 + c "KP" c, $61-$69 F1-F9, 1-24 rd_kn's names
	dc.b	"ASDFGHJKL;",$27,2,"?",$b4,$b5,$b6
	dc.b	3,"ZXCVBNM,./?",$ae,$b7,$b8,$b9
	dc.b	4,5,6,7,8,9,10,"???",$ad,"?",11,12,13,14
	dc.b	$61,$62,$63,$64,$65,$66,$67,$68,$69,15,$a8,$a9,$af,$aa,$ab,16
	dc.b	17,18,19,20,21,22,23,24
; s9j: rd_row = raw $00-$67 -> its matrix row net 1-7 (s8t6f/matrix.tsv; 0 = an own line or none):
; s9j/clash.py gen, checked by clash.py check
rd_row:	dc.b	5,5,5,5,5,5,5,5,5,5,5,5,5,5,0,4
	dc.b	1,1,1,1,1,1,1,1,1,1,1,1,0,4,4,4
	dc.b	2,2,2,2,2,2,2,2,2,2,2,2,0,4,4,4
	dc.b	3,3,3,3,3,3,3,3,3,3,3,0,4,4,4,4
	dc.b	3,3,1,4,1,7,2,0,0,0,4,0,5,3,2,1
	dc.b	7,7,7,7,7,7,7,7,7,7,7,7,7,4,4,7
	dc.b	0,0,2,0,0,0,0,0
	even

; pad_sch (s3d): the 1- and 2-button schemes (design 19, "Added after S1"; s3a_note 4). In d2 = p,
; d5 = 2p, d3 = raw + Start (bit 7), a2 = SET_BASE, a3 = the state words; out d3: bits 4-6 = the
; Buttons 1-3 sent, the sides cleared for the down-kick; Start and the stick kept. Uses d1, d4.
; SET_SCH+4p: +0 the output (bits 4-6, bit 7 = sides masked), +1 its age in bodies, +2 fire's
; hold (1) or the lone button's bodies (2), +3 the press's move (1) or the pair flag (2). Every
; change of the output lasts >= 2 bodies (s3a 3: a press or release must reach one main pass).
pad_sch:
	movem.l	d0/d7/a4,-(sp)
	lea	$100(a3),a4
	move.w	0(a4,d5.w),d1		; D7: his move state (GAME_WRAM+$688+2p, s3a)
	move.w	d5,d0
	add.w	d0,d0
	lea	SET_SCH(a2,d0.w),a4	; his scheme state
	moveq	#0,d7			; d7 = the output wanted
	moveq	#$30,d4
	and.b	d3,d4			; fire, pin 9
	cmp.b	#2,SET_SCHEME(a2,d2.w)
	beq	.two
; 1 button: fire's move is chosen at its press; held SET_HOLD bodies: Buttons 2 + 3 (the fourth
; move) once he can act (D7 <= 2); pin 9 = Button 2, down + pin 9 = Buttons 2 + 3.
	btst	#4,d4
	bne.s	.f1
	clr.b	2(a4)			; fire up
	tst.b	d4
	beq	.set
	moveq	#$20,d7			; pin 9: Button 2
	btst	#3,d3
	beq	.set
.b23:	moveq	#$60,d7			; Buttons 2 + 3
	bra	.set
.f1:	addq.b	#1,2(a4)
	bcc.s	.f2
	subq.b	#1,2(a4)		; the hold saturates at 255
.f2:	btst	#4,SET_PREV(a2,d2.w)
	bne.s	.held
	moveq	#$10,d7			; the press: Button 1 (punch), and in the high jump (jumping attack)
	cmp.w	#$25,d1
	beq.s	.m
	cmp.w	#8,$400(a3,d5.w)	; s8t3x (A): holding (A5+$988+2p, 0..7): Button 1, the throw
	bcs.s	.m
	btst	#2,d3
	beq.s	.m1
	moveq	#$20,d7			; up (+ side): Button 2 (jumps, the side passed)
	bra.s	.m
.m1:	btst	#3,d3
	beq.s	.m2
	moveq	#-$40,d7		; down (+ side): Button 3, the sides masked (the kick)
	bra.s	.m
.m2:	moveq	#3,d0
	and.b	d3,d0
	beq.s	.m
	cmp.w	#5,d1
	beq.s	.m			; s8t3x (A): a side in a rush (D7 = 5): Button 1 (running attack 1)
	moveq	#$40,d7			; a side: Button 3 (the somersault toward it)
.m:	move.b	d7,3(a4)
	bra	.set
.held:	move.b	3(a4),d7		; the press's move while fire is held
	move.b	SET_HOLD(a2),d0
	cmp.b	2(a4),d0
	bhi	.set			; not held long enough
	moveq	#$70,d0
	and.b	(a4),d0			; the Buttons sent now
	cmp.b	#$60,d0
	beq.s	.b23			; the fourth move sent: kept while fire is held
	move.b	(a4),d7
	cmp.w	#2,d1
	bhi.s	.set			; he cannot act yet: wait
	tst.b	d0
	beq.s	.b23			; released >= 2 bodies: Buttons 2 + 3
	moveq	#0,d7			; release first (the game takes a button only after a release)
	bra.s	.set
; 2 buttons: fire = Button 1, pin 9 = Button 3; both = Button 2, down + both = Buttons 2 + 3; a lone
; button waits SCH_W-1 bodies for the other; after a pair nothing until both are up.
.two:	tst.b	d4
	bne.s	.t1
	move.w	2(a4),d0		; none: the lone count, the pair flag
	clr.w	2(a4)
	tst.b	d0
	bne.s	.set			; after a pair: nothing
	cmp.w	#$100,d0
	bcs.s	.set			; nothing before
	cmp.w	#SCH_W<<8,d0
	bcc.s	.set			; its move was sent
	moveq	#$10,d7			; a tap shorter than the window: its move now
	btst	#4,SET_PREV(a2,d2.w)
	bne.s	.set
	bra.s	.j
.t1:	cmp.b	#$30,d4
	bne.s	.t2
	st	3(a4)			; the pair
	moveq	#$20,d7			; Button 2 (jump)
	btst	#3,d3
	beq.s	.set
	bra	.b23			; down: Buttons 2 + 3
.t2:	tst.b	3(a4)
	bne.s	.set			; one of a pair still down
	addq.b	#1,2(a4)
	bcc.s	.t3
	subq.b	#1,2(a4)
.t3:	cmp.b	#SCH_W,2(a4)
	bcs.s	.set			; the pair window
	moveq	#$10,d7			; fire: Button 1
	cmp.b	d7,d4
	beq.s	.set
.j:	cmp.w	#8,$400(a3,d5.w)	; s8t3x (A): pin 9 holding: Button 1 (the throw)
	bcs.s	.set
	moveq	#$20,d7			; s8t3x (A): pin 9 in a rush (D7 = 5): Button 2 (running attack 2)
	cmp.w	#5,d1
	beq.s	.set
	moveq	#$40,d7			; pin 9: Button 3 (a side held: the somersault)
.set:	cmp.b	(a4),d7			; the output: a change only after >= 2 bodies
	beq.s	.age
	cmp.b	#2,1(a4)
	bcs.s	.age
	move.b	d7,(a4)
	clr.b	1(a4)
.age:	addq.b	#1,1(a4)
	bcc.s	.out
	subq.b	#1,1(a4)
.out:	move.b	(a4),d0
	bpl.s	.o1
	and.b	#$fc,d3			; the down-kick: no side
.o1:	and.b	#$8f,d3			; Start, the stick
	and.b	#$70,d0
	or.b	d0,d3
	movem.l	(sp)+,d0/d7/a4
	rts

; pad_cd32 (c32a; design 8.7, 19 Q7; m4h_note2 6): the CD32 pad's protocol on one port. In d2 = p
; (0 port 2, 1 port 1), d3 = his raw (pad_read), a0 = CUSTOM, a2 = SET_BASE. Runs in every body while
; SET_PAD bit p is set, else in every 8th (ST_VBL & 7 = 0). Pin 5 low = shift mode; a fire bit then
; low = a stick's button held: pin 6 is never driven. Pin 6 = the clock (CIA-A bit 7 - p, output),
; pin 9 = the data (POTINP bit 14 - 4p, low = 1): blue, red, yellow, green, right shoulder, left
; shoulder, Play, then 1 and 0: the pad's signature. A pad: d3 bits 4-7 := red B1, blue B2, yellow
; B3, green B2 + B3 (the fourth move), Play bit 7 (Start); the shoulders nothing. Uses d1.
pad_cd32:
	movem.l	d0/d4-d6/a1,-(sp)
	btst	d2,SET_PAD(a2)
	bne.s	.go
	moveq	#7,d1
	and.b	STATUS+ST_VBL+3,d1
	bne.w	.x
.go:	bclr	d2,SET_PAD(a2)
	lea	CIAA_PRA,a1
	moveq	#7,d4
	sub.b	d2,d4			; his pin 6's CIA-A bit
	moveq	#14,d5			; his pin 9's POTINP bit
	move.w	#$6f00,d1		; port 2: pin 5 out low, pin 9 in
	tst.b	d2
	beq.s	.p2
	moveq	#10,d5
	move.w	#$f600,d1		; port 1
.p2:	move.w	d1,POTGO(a0)
	moveq	#15,d0
.w1:	tst.b	(a1)			; pin 5 falls (EST. 16 CIA reads, 22 us)
	dbf	d0,.w1
	btst	d4,(a1)
	beq.s	.r			; fire low: a stick's button held
	bclr	d4,(a1)			; the clock low
	bset	d4,CIAA_DDRA-CIAA_PRA(a1)	; pin 6 = output
	moveq	#0,d6
	moveq	#8,d0			; 9 bits
.b:	moveq	#3,d1
.w2:	tst.b	(a1)			; the data line settles (EST.)
	dbf	d1,.w2
	move.w	POTINP(a0),d1
	bset	d4,(a1)
	bclr	d4,(a1)			; a clock pulse: the next bit
	add.w	d6,d6
	btst	d5,d1
	bne.s	.n
	addq.w	#1,d6			; low = 1
.n:	dbf	d0,.b
	bclr	d4,CIAA_DDRA-CIAA_PRA(a1)	; pin 6 = input
	moveq	#3,d1
	and.b	d6,d1
	subq.b	#1,d1			; the 8th bit high, the 9th low?
	bne.s	.r
	bset	d2,SET_PAD(a2)
	and.b	#$3f,d3			; the stick, fire and pin 9 kept (c32b: a pad's red, blue
					; in joystick mode; PUAE's false pad keeps a stick's two), the pad's buttons or-ed
	btst	#7,d6
	beq.s	.c1
	bset	#4,d3			; red: Button 1
.c1:	btst	#8,d6
	beq.s	.c2
	bset	#5,d3			; blue: Button 2
.c2:	btst	#6,d6
	beq.s	.c3
	bset	#6,d3			; yellow: Button 3
.c3:	btst	#5,d6
	beq.s	.c4
	or.b	#$60,d3			; green: Buttons 2 + 3, the fourth move
.c4:	btst	#2,d6
	beq.s	.r
	bset	#7,d3			; Play: Start
.r:	move.w	#$ff00,POTGO(a0)
.x:	movem.l	(sp)+,d0/d4-d6/a1
	rts
	endif

; ---------------------------------------------------------------- hal_vertb
; Level 3 (VERTB). Runs the game's vblank body exactly once per Amiga frame, then the BG
; renderer. Timing of the whole handler is charged to the running logic tick (if any).
hal_vertb:
	ifd	BANK_TEST2
	bsr	ld_test2		; M6-5 measuring build: a unit change in the attract (load.s)
	endc
	movem.l	d0-d2/a0-a1,-(sp)
	lea	CUSTOM,a0
	move.w	#$0020,INTREQ(a0)
	move.w	#$0020,INTREQ(a0)
	lea	STATUS,a1
	addq.l	#1,ST_FRAMES(a1)
	ifd	C1M
	moveq	#0,d1			; C1M (deferred 218's measuring build): this handler's entry line and state
	bsr	c1m_ent
	endc
	ifd	SND_MEAS
	bsr	snd_mvb			; s5m2 (B7): the measuring flag's frame hook (snd.s sndmeas.s)
	endc
	ifd	M2_BUILD
	tst.b	hal_inrt		; the next tick released, the main thread still in the
	beq.s	.nri			; renderer's tick-end step: the renderer delays a tick
	tst.b	hal_idle
	bne.s	.nri
	addq.l	#1,ST_ROVR(a1)
.nri:
	ifne	M2_STRIPE
	; test builds: frame-number stripe in the top border (pftest-style frame identification),
	; only when the handler starts by line 40: a later write would repaint colour 0 and the
	; border for the rest of the frame, after the header's line-50 tail (m2-reference 9)
	ifeq	M3_DEBUGPAL
	; M3 S3 (m3s3i3): while a display list jumps into its palette list the copper owns BPLCON3 and the colour
	; registers in the frame's first lines (above PL_ENDLINE): the stripe's writes wait for them
	tst.l	MAP_PFDATA+PFD_PJE
	beq.s	.npl
	ifne	M3_PLMEAS
	move.w	#$0010,INTREQ(a0)	; measurement: the list's return sets INTREQ COPER (r_ljmp)
	endc
.wpl:	HAL_BEAM d0,d2,a0
	ifne	M3_PLMEAS
	btst	#4,INTREQR+1(a0)
	beq.s	.wp2
	move.w	d0,MAP_COP_PAL_A+PL_EXIT+12	; the line at which the return was seen: last
	move.w	#$0010,INTREQ(a0)
	cmp.w	MAP_COP_PAL_B+PL_EXIT+12,d0
	bls.s	.npl
	move.w	d0,MAP_COP_PAL_B+PL_EXIT+12	; and the highest
	bra.s	.npl
.wp2:
	endc
	cmp.l	#PL_ENDLINE,d0
	blo.s	.wpl
.npl:
	endc
	HAL_BEAM d0,d2,a0
	cmp.l	#40,d0
	bhi.s	.nst
	move.w	#DISP_BPLCON3&~$0020,BPLCON3(a0)
	move.w	ST_FRAMES+2(a1),d0
	and.w	#$0fff,d0
	move.w	d0,COLOR00(a0)
.nst:
	endc
	endc
	tst.b	hal_game
	ifeq	IRQPTS
	bne.s	hal_vb_game
	else
	beq.s	.boot
	tst.b	hal_irqpts_on
	beq	hal_vb_game
	; interrupt-point replay: a frame delivers the next body only if the arcade ran it
	; while its main loop waited, and only once this main loop waits too
	addq.l	#1,hal_debt
	ble.s	.boot			; bodies already delivered ahead of the frames
	move.l	hal_irq_ptr(pc),d0
	move.l	d0,a0
	move.l	(a0),d0
	lea	CUSTOM,a0
	cmp.l	ST_VBL(a1),d0
	bne.s	.idl
	cmp.l	#IRQ_TIMEOUT,hal_debt	; the arcade ran this body inside a tick: breakpoint,
	blt.s	.boot			; unless it has not come for IRQ_TIMEOUT frames
	bsr	hal_irq_fail		; lost sync: deliver normally from now on
	bra	hal_vb_game
.idl:	tst.b	hal_idle
	bne	hal_vb_game
	ifd	M2_BUILD
	addq.l	#1,ST_AOVR(a1)		; the arcade's loop waited for this body, the Amiga's is busy
	ifd	C1M
	bsr	c1m_ovr			; C1M: the running tick's start record
	endc
	endc
	endif
.boot:	movem.l	(sp)+,d0-d2/a0-a1	; boot: count frames only
hal_rte:	rte
; Level 1 (SOFTINT): an extra vblank body that is not a new Amiga frame. At boot, the bodies
; run back to back (--force-vbl); in replay builds, a frame owed during a tick (tick hook).
hal_soft:
	ifd	M2_BUILD
	ifne	R_EP			; early planning built (m2api.i: R_EARLY and R_YIELD)
	; INTREQ bit R_WAKE_BIT (TBE; only the copper sets it, at a chain's end: blit.s bq_end) is
	; the renderer's wake-up (r_main.s r_wake): it notes the chain and returns; the interrupt
	; has ended hal_tick_end's STOP wait. SOFTINT goes first when both are pending. With neither, it returns.
	btst	#2,CUSTOM+INTREQR+1
	bne.s	.sf
	btst	#R_WAKE_BIT,CUSTOM+INTREQR+1
	beq.s	hal_rte		; neither pending: not a vblank body
	jmp	r_wake
.sf:
	endc
	endc
	move.w	#$2300,sr		; no VERTB inside this body
	movem.l	d0-d2/a0-a1,-(sp)
	lea	CUSTOM,a0
	move.w	#$0004,INTREQ(a0)
	move.w	#$0004,INTREQ(a0)
	lea	STATUS,a1
	ifd	C1M
	moveq	#1,d1			; C1M: a body by SOFTINT (source 1)
	bsr	c1m_ent
	endc
	ifne	IRQPTS
	tst.b	hal_irqpts_on		; replay: an owed body, still deliverable?
	beq.s	hal_vb_game
	tst.l	hal_debt
	ble.s	.skip
	tst.b	hal_idle
	beq.s	.skip
	move.l	hal_irq_ptr(pc),a0
	move.l	(a0),d0
	lea	CUSTOM,a0
	cmp.l	ST_VBL(a1),d0
	bne.s	hal_vb_game
.skip:	movem.l	(sp)+,d0-d2/a0-a1
	rte
	endif
; M7 C3b (M7OPT, sub-switch M7O_STAMPS): HAL_VST = 0 drops the handler's three inner timestamps (the body's
; start and end, r_vertb's end) and the costs they give: ST_BODY_SUM / MAX, ST_BGF_SUM / MAX, ST_HAL_SUM / MAX
; and ST_OWN_MAX stay 0 (tools and diagnostics read them, the game and the renderer do not). The entry and
; exit stamps stay: hal_irq_acc -> hal_last_busy (r_main's overlap tick prediction, the CEILING page's logic
; sum). All five stay where 68k code reads ST_HAL_SUM: the bench (bench.s) and the trace builds' clocks
; (r_ph_now with R_PHASES; spr.s with SPR_EXCL / SPR_TRACE), whose symbols come from the command line.
HAL_VST	set	1
	ifd	M7O_STAMPS
HAL_VST	set	0
	ifd	BENCH
HAL_VST	set	1
	endc
	ifd	R_PHASES
	ifne	R_PHASES
HAL_VST	set	1
	endc
	endc
	ifd	SPR_EXCL
	ifne	SPR_EXCL
HAL_VST	set	1
	endc
	endc
	ifd	SPR_TRACE
	ifne	SPR_TRACE
HAL_VST	set	1
	endc
	endc
	endc
hal_vb_game:
	ifne	IRQPTS
	subq.l	#1,hal_debt
	move.l	hal_debt(pc),ST_DEBT(a1)
	endif
	bsr	hal_now
	move.l	d0,hal_irq_t0
	tst.b	hal_idle
	bne.s	.idle
	addq.l	#1,ST_OVERRUN(a1)
	ifd	C1M
	ifeq	IRQPTS
	bsr	c1m_ovr			; C1M (no replay: the playable): this body runs inside a tick
	endc
	endc
.idle:
	ifd	C1M
	bsr	c1m_body		; C1M: the handler that delivers this body
	endc
	ifd	FASTPROF
	ifne	FAST_MASK&FASTG
	move.l	#'PEEK',ST_FPEEK(a1)	; players byte and BG scroll X for the harness (m2play.py game_peek)
	move.w	MAP_GAME_WRAM+$192,ST_FPEEK+4(a1)
	move.b	MAP_GAME_WRAM+$1a9,ST_FPEEK+6(a1)
	clr.b	ST_FPEEK+7(a1)
	endc
	endc
	; harness halt point: the state here is "start of vbl ST_VBL"
	tst.b	hal_calib
	bne	.nohalt
	move.l	ST_VBL(a1),d1
	cmp.l	ST_HALT_AT(a1),d1
	bne	.nohalt
	move.l	d0,-(sp)
	HAL_BEAM d2,d0,a0		; beam line of the halt
	move.l	(sp)+,d0
	ifd	M2_BUILD
	bsr	r_halt			; a swap that landed at this vblank: commit it now
	endc
	ifd	FASTPROF
	ifne	FAST_MASK&FASTG
	bsr	fast_mirror		; the harness reads the game state at its chip addresses
	endc
	endc
	move.l	#1,ST_HALTED(a1)
.spin:	tst.l	ST_HALTED(a1)
	bne.s	.spin
	ifd	FASTPROF
	ifne	FAST_MASK&FASTG
	ifne	DEBUG_HALT
	bsr	fast_mpoison
	ifd	FAST_R3K
	bsr	fast_r3ld		; pal12: R3c's PM as before the halt
	endc
	endc
	endc
	endc
	; resume at the same beam line of a later frame, so the game sees the same time to the
	; next vblank as without the halt (the vblanks during the halt are dropped)
	move.w	#$0020,INTREQ(a0)
.wv:	btst	#5,INTREQR+1(a0)
	beq.s	.wv
	move.w	#$0020,INTREQ(a0)
	move.w	#$0020,INTREQ(a0)
	addq.l	#1,ST_FRAMES(a1)
	move.l	d1,-(sp)
.wl:	HAL_BEAM d0,d1,a0
	cmp.l	d2,d0
	blo.s	.wl
	move.l	(sp)+,d1
	tst.b	hal_idle
	bne.s	.nohalt
	st	hal_perturbed		; a tick was running during the halt
.nohalt:
	bsr	hal_inputs
	ifd	CEIL_BOT
	bsr	bot_vbl			; M7 s8: the P2 bot replaces IN1's low byte in a game (bot.s)
	endc
	addq.l	#1,ST_VBL(a1)
	ifne	HAL_VST			; (M7 C3b)
	bsr	hal_now
	move.l	d0,hal_body_t0
	endc
	movem.l	(sp)+,d0-d2/a0-a1	; the body sees the interrupted registers
	ifd	M2_BUILD
	; ... except A5: the main thread may be in the renderer's tick-end step (r_tickend),
	; whose code may use A5. The game sets A5 = GAME_WRAM once at reset and never changes
	; it, so the body gets that; the interrupted A5 is restored after the body.
	move.l	a5,-(sp)
	lea	GAME_WRAM,a5
	endc
	ifeq	HAS_SCENARIO
	tst.b	KEY_PAUSE
	bne	hal_vertb_ret		; s4c: paused: the body withheld (C8)
	tst.b	hal_dstep		; s8f2: a demo step loop, the step still running (not re-armed):
	beq.s	.nlate			; a late body: it keeps the script's 16 timer words (A5+$17AC)
	tst.w	GAME_DSTEP(a5)
	bne.s	.nlate
	movem.l	d0/a0-a1,-(sp)		; s8f3: A5-based, pc-relative (no relocated fields)
	ifd	M2_BUILD
	move.l	18(sp),a0		; s9f: the interrupted PC (3 regs, A5, SR above it)
	else
	move.l	14(sp),a0
	endc
	cmp.w	#$66fa,(a0)		; s9f: main waits in a timer spin (`tst.w d16(a5)` with d16 in
	bne.s	.tsp			; $17AC-$17CA, then `bne.s` back to it; the PC at either) on a
	subq.l	#4,a0			; running timer: no step work runs, so not a late body: the
.tsp:	cmp.w	#$4a6d,(a0)+		; timers count as the arcade's IRQ counts them in that wait
	bne.s	.tlt			; (inside a step loop or after its exit before main's next
	cmp.w	#$66fa,2(a0)		; tick end, e.g. the 2P bonus scene's wait on $17BE)
	bne.s	.tlt
	move.w	(a0),d0
	sub.w	#$17ac,d0
	cmp.w	#$17ca-$17ac,d0
	bhi.s	.tlt
	move.w	(a0),d0
	tst.w	(a5,d0.w)
	bne.s	.tnl
.tlt:	lea	$17ac(a5),a0
	lea	hal_tsave(pc),a1
	moveq	#7,d0
.ts:	move.l	(a0)+,(a1)+
	dbf	d0,.ts
	st	hal_late
.tnl:	movem.l	(sp)+,d0/a0-a1
.nlate:
	endif
	move.w	#0,-(sp)		; format-0 frame: its RTE returns to hal_vertb_ret
	pea	hal_vertb_ret(pc)
	move.w	sr,-(sp)
	move.l	hal_body_vec(pc),-(sp)	; GAME_VBLANK (hal_calib_body during calibration)
	rts

hal_vertb_ret:
	ifeq	HAS_SCENARIO
	tst.b	hal_late		; s8f2: a late body: its timer words back
	beq.s	.nlr
	movem.l	d0/a0-a1,-(sp)		; s8f3: A5-based, pc-relative (no relocated fields)
	lea	hal_tsave(pc),a0
	lea	$17ac(a5),a1
	moveq	#7,d0
.tr:	move.l	(a0)+,(a1)+
	dbf	d0,.tr
	movem.l	(sp)+,d0/a0-a1
	sf	hal_late
.nlr:
	endif
	ifd	M2_BUILD
	move.l	(sp)+,a5		; the interrupted A5 (hal_vb_game)
	endc
	movem.l	d0-d3/a0-a1,-(sp)
	lea	CUSTOM,a0
	lea	STATUS,a1
	ifne	HAL_VST			; (M7 C3b)
	bsr	hal_now
	move.l	d0,d3
	sub.l	hal_body_t0(pc),d0	; body cost
	add.l	d0,ST_BODY_SUM(a1)
	cmp.l	ST_BODY_MAX(a1),d0
	ble.s	.b1
	move.l	d0,ST_BODY_MAX(a1)
.b1:	move.l	d0,hal_body_c
	endc
	ifd	M2_BUILD
	bsr	r_vertb			; commit, fallback snapshot, overlap start, long ticks
	else
	bsr	bg_frame
	endc
	ifne	HAL_VST			; (M7 C3b)
	bsr	hal_now
	move.l	d0,d1
	sub.l	d3,d1			; bg_frame cost
	add.l	d1,ST_BGF_SUM(a1)
	cmp.l	ST_BGF_MAX(a1),d1
	ble.s	.b2
	move.l	d1,ST_BGF_MAX(a1)
.b2:	sub.l	hal_irq_t0(pc),d0	; whole handler up to here
	add.l	d0,ST_HAL_SUM(a1)
	cmp.l	ST_HAL_MAX(a1),d0
	ble.s	.b3
	move.l	d0,ST_HAL_MAX(a1)
.b3:	addq.l	#1,ST_NMEAS(a1)
	move.l	d0,d3
	sub.l	hal_body_c(pc),d3
	sub.l	d1,d3			; HAL-own part
	cmp.l	ST_OWN_MAX(a1),d3
	ble.s	.b4
	move.l	d3,ST_OWN_MAX(a1)
	else				; M7 C3b: no inner stamps; the count stays (the first game vblanks'
	addq.l	#1,ST_NMEAS(a1)		; record below and the tools' means divide by it)
	endc
.b4:	tst.b	hal_force		; more vblank bodies to run back to back (boot)?
	beq.s	.nf
	subq.b	#1,hal_force
	move.w	#$8004,INTREQ(a0)	; SOFTINT: taken right after the RTE
.nf:	cmp.l	#3,ST_NMEAS(a1)		; record when the first game vblanks came
	bhi.s	.nr
	move.l	ST_NMEAS(a1),d0
	move.l	hal_irq_t0(pc),d1
	sub.l	ST_T0(a1),d1
	move.l	d1,ST_FIRSTV-4(a1,d0.l*4)
.nr:
	ifne	IRQPTS
	tst.b	hal_irqpts_on		; next body due at an arcade interrupt point inside a tick?
	beq.s	.na
	move.l	hal_irq_ptr(pc),a0
	move.l	(a0),d0
	cmp.l	ST_VBL(a1),d0
	bne.s	.na
	tst.l	hal_bp_addr
	bne.s	.na
	tst.l	hal_bp_step
	bne.s	.na
	move.l	4(a0),d0		; PC, bit 0: back to back on the arcade
	bclr	#0,d0
	bne.s	.arm			; no instruction between the two bodies: arm at once
	cmp.l	24+2(sp),d0		; does the main thread resume at that PC?
	bne.s	.arm
	move.l	d0,hal_bp_step		; the arcade ran instructions in between: step one
	bset	#7,24(sp)		; first (T1 in the SR this handler returns with)
	bra.s	.na
.arm:	bsr	hal_bp_arm
.na:	lea	CUSTOM,a0
	endif
	; tick accounting, timed as late as possible (exit time)
	bsr	hal_now
	tst.b	hal_idle
	beq.s	.busy
	tst.b	hal_armed		; still in a pacing wait: no tick yet
	beq.s	.done
	ifeq	HAS_SCENARIO
	tst.b	hal_dstep		; s8f2: a demo step's wait: its flag
	beq.s	.rlm
	tst.w	GAME_WRAM+GAME_DSTEP
	bra.s	.rlt
.rlm:	tst.w	GAME_WRAM+GAME_TICKFLAG
.rlt:
	else
	tst.w	GAME_WRAM+GAME_TICKFLAG	; released by this vblank?
	endif
	bne.s	.done
	sf	hal_idle		; next tick starts now
	sf	hal_armed
	move.l	d0,hal_tick_t0
	clr.l	hal_irq_acc
	clr.l	hal_irq_n
	movem.l	(sp)+,d0-d3/a0-a1
	ifd	M2_BUILD
	tst.w	r_pact			; this handler interrupted the renderer's tick-end planning:
	beq.s	.rte			; suspend it (r_main.s), so that the released tick starts now
	jmp	r_yield
.rte:
	endc
	rte
.busy:	sub.l	hal_irq_t0(pc),d0	; interrupt inside a running tick
	add.l	d0,hal_irq_acc
	addq.l	#1,hal_irq_n
.done:	movem.l	(sp)+,d0-d3/a0-a1
	rte

; Calibration build of the vblank body: decrements the main-loop flag only.
hal_calib_body:
	tst.w	GAME_WRAM+GAME_TICKFLAG
	beq.s	.z
	subq.w	#1,GAME_WRAM+GAME_TICKFLAG
.z:	rte

	ifne	IRQPTS
; ---------------------------------------------------------------- interrupt-point replay
; Exact-lockstep test builds (m1.py --irqpts). irq_table lists, for every arcade vblank body
; that interrupted the main thread anywhere but in its frame wait, the vbl, the interrupted
; PC and a hash of D0-D7/A0-A6 (records of 12 bytes, ended by vbl $FFFFFFFF; PC bit 0 set:
; the arcade ran no instruction since the previous body). When such a body is due, an
; ILLEGAL opcode at that PC stops the main thread there; if the registers hash the same,
; the body runs at exactly that point, else the original instruction is stepped (trace) and
; the breakpoint re-armed. If the main thread already stands at that PC after the previous
; body, it first steps one instruction (unless back to back), so a loop that comes back to
; the same PC and registers is not matched one pass early. Other bodies run only while the
; main loop waits. State hash: h = 0, then h = rol(h,5) + v for D0..D7, A0..A6 and the 8
; longs of the game's timer block $1C17AC-$1C17CB (the registers alone repeat in loops that
; keep their state in memory, such as the stage walk-in).

; arm the breakpoint of the due record (hal_irq_ptr). Preserves all registers.
hal_bp_arm:
	movem.l	d0/a0,-(sp)
	move.l	hal_irq_ptr(pc),a0
	move.l	4(a0),d0		; PC (bit 0 is a flag)
	bclr	#0,d0
	move.l	d0,a0
	move.w	(a0),hal_bp_save
	move.w	#$4afc,(a0)		; ILLEGAL
	move.l	a0,hal_bp_addr
	bsr.s	hal_icflush
	movem.l	(sp)+,d0/a0
	rts

; flush the caches after code was modified (cpu.s: CI on 020, CI+CD on 030, CPUSHA on
; 040/060). Preserves all registers.
hal_icflush:
	bra	cpu_flush

; lost sync: record the vbl, remove the breakpoint, continue with normal vblank delivery.
; In: a1 = STATUS. Preserves all registers.
hal_irq_fail:
	move.l	d0,-(sp)
	tst.l	ST_IRQ_FAIL(a1)
	bne.s	.f1
	move.l	ST_VBL(a1),d0
	addq.l	#1,d0
	move.l	d0,ST_IRQ_FAIL(a1)
.f1:	move.l	hal_bp_addr(pc),d0
	beq.s	.f2
	move.l	a0,-(sp)
	move.l	d0,a0
	move.w	hal_bp_save(pc),(a0)
	clr.l	hal_bp_addr
	bsr.s	hal_icflush
	move.l	(sp)+,a0
.f2:	sf	hal_irqpts_on
	move.l	(sp)+,d0
	rts

hal_illegal:
	move.w	#$2700,sr
	movem.l	d0-d7/a0-a6,-(sp)
	move.l	60+2(sp),d0		; stacked PC
	cmp.l	hal_bp_addr(pc),d0
	bne	.real
	move.l	d0,a0
	move.w	hal_bp_save(pc),(a0)	; remove the breakpoint
	clr.l	hal_bp_addr
	bsr.s	hal_icflush
	st	hal_perturbed		; this tick's time includes breakpoint handling
	move.w	60(sp),d1		; stacked SR: main thread (interrupt mask 0)?
	and.w	#$0700,d1
	ifd	FASTPROF
	bne.w	.miss
	else
	bne.s	.miss
	endc
	lea	(sp),a0
	moveq	#15-1,d1
	moveq	#0,d0
.h:	rol.l	#5,d0
	ifd	FASTPROF
	move.l	(a0)+,d2		; the table holds chip addresses: a register that points into a
	ifne	FAST_MASK&FASTG_W	; moved region counts with its chip address
	move.l	d2,d3
	sub.l	#GAME_WRAM,d3
	cmp.l	#MAP_WRAM_SIZE,d3
	bhs.s	.hw
	add.l	#FASTC_WRAM,d3
	move.l	d3,d2
	bra.s	.hs
.hw:
	endc
	ifne	FAST_MASK&FASTG_S
	move.l	d2,d3
	sub.l	#SPRBUF,d3
	cmp.l	#SPRBUF_SIZE,d3
	bhs.s	.hs
	add.l	#FASTC_SPRBUF,d3
	move.l	d3,d2
	endc
.hs:	add.l	d2,d0
	else
	add.l	(a0)+,d0
	endc
	dbf	d1,.h
	lea	GAME_WRAM+GAME_TICKFLAG,a0	; the 16 timer words of the game
	moveq	#8-1,d1
.ht:	rol.l	#5,d0
	add.l	(a0)+,d0
	dbf	d1,.ht
	move.l	hal_irq_ptr(pc),a0
	cmp.l	8(a0),d0
	bne.s	.miss
	; match: run the due body as an interrupt at this PC (the ILLEGAL frame, format 0,
	; is its interrupt frame; the handler's RTE returns to the restored instruction)
	lea	12(a0),a0
	move.l	a0,hal_irq_ptr
	addq.l	#1,STATUS+ST_IRQ_BP
	movem.l	(sp)+,d0-d7/a0-a6
	move.w	#$2300,sr
	movem.l	d0-d2/a0-a1,-(sp)
	lea	CUSTOM,a0
	lea	STATUS,a1
	bra	hal_vb_game
.miss:	addq.l	#1,STATUS+ST_IRQ_MISS
	move.l	60+2(sp),hal_bp_step
	bset	#7,60(sp)		; T1: trace the original instruction, then re-arm
	movem.l	(sp)+,d0-d7/a0-a6
	rte
.real:	movem.l	(sp)+,d0-d7/a0-a6
	bra	hal_exc

hal_trace:
	ori.w	#$0700,sr
	tst.l	hal_bp_step
	beq	hal_exc
	clr.l	hal_bp_step
	bclr	#7,(sp)			; T1 off in the stacked SR
	tst.b	hal_irqpts_on
	beq.s	.t1
	bsr	hal_bp_arm
.t1:	rte
	endif

; ---------------------------------------------------------------- other interrupts
hal_unexp:
	addq.l	#1,STATUS+ST_UNEXP
	ifd	M2_BUILD
	move.w	#$3fda&~R_SHOWN_CLR,CUSTOM+INTREQ	; clear every request except VERTB, SOFT, the wake-up (bit 0)
	else					; and (M2) the shown-buffer bit
	move.w	#$3fdb,CUSTOM+INTREQ	; clear every request except VERTB and SOFT
	endc
	rte
hal_spurious:
	addq.l	#1,STATUS+ST_UNEXP
	rte

	ifeq	HAS_SCENARIO
; ---------------------------------------------------------------- hal_lev2 (s4a, M4 S4, design 8.3)
; Level 2, vector 26: CIA-A TB = the end of the handshake (CRA bit 6 = 0); SP = a key code: read SDR,
; hold the data line (CRA bit 6 = 1), start timer B, decode (not, ror 1: bit 7 up), set or clear the
; code's bit of KEY_BASE; $F9 / $FA clear it, other codes >= $68 are no keys. No CIA-A flag: counts
; status +$5C (another level-2 source). Preserves all.
hal_lev2:
	movem.l	d0-d2/a0,-(sp)
	lea	CIAA_PRA,a0
	move.b	CIAA_ICR-CIAA_PRA(a0),d0	; the read clears the CIA-A flags
	moveq	#$0a,d1
	and.b	d0,d1
	bne.s	.tb
	addq.l	#1,STATUS+ST_UNEXP
	bra.s	.ack
.tb:	btst	#1,d0			; first TB (the last handshake ends), then SP
	beq.s	.sp
	bclr	#6,CIAA_CRA-CIAA_PRA(a0)
.sp:	btst	#3,d0
	beq.s	.ack
	move.b	CIAA_SDR-CIAA_PRA(a0),d1
	bset	#6,CIAA_CRA-CIAA_PRA(a0)	; data line low
	move.b	#KEY_HS,CIAA_TBLO-CIAA_PRA(a0)
	move.b	#0,CIAA_TBHI-CIAA_PRA(a0)	; one-shot: this write starts it
	lea	KEY_BASE,a0
	not.b	d1
	ror.b	#1,d1			; bit 7 = up, bits 6-0 = the raw code
	cmp.b	#$f9,d1
	beq.s	.clr
	cmp.b	#$fa,d1
	beq.s	.clr
	moveq	#$7f,d2
	and.b	d1,d2
	cmp.b	#$68,d2
	bhs.s	.hi
	move.w	d2,d0
	lsr.w	#3,d0
	add.w	d0,a0
	tst.b	d1
	bmi.s	.up
	bset	d2,(a0)
	bra.s	.ack
.up:	bclr	d2,(a0)
	bra.s	.ack
.hi:	tst.b	d1			; s7a: a code >= $68 down: KEY_BASE+13 set (the redefine screen refuses it)
	bmi.s	.ack
	st	13(a0)
	bra.s	.ack
.clr:	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)
.ack:	move.w	#$0008,CUSTOM+INTREQ	; PORTS (twice: fast CPUs, as the VERTB ack)
	move.w	#$0008,CUSTOM+INTREQ
	movem.l	(sp)+,d0-d2/a0
	rte

; ---------------------------------------------------------------- hal_keyinit (s4a)
; The keyboard's takeover, SR = $2700 after the unpacking: key state cleared; timer B one-shot; one ICR
; read and one handshake (polled: up to 65536 ICR reads); then ICR mask SP + TB, INTENA PORTS. Preserves all.
hal_keyinit:
	movem.l	d1/a0,-(sp)
	lea	KEY_BASE,a0
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)
	lea	CIAA_PRA,a0
	move.b	#$08,CIAA_CRB-CIAA_PRA(a0)	; timer B: one-shot, stopped, E clock
	tst.b	CIAA_ICR-CIAA_PRA(a0)
	bset	#6,CIAA_CRA-CIAA_PRA(a0)
	move.b	#KEY_HS,CIAA_TBLO-CIAA_PRA(a0)
	move.b	#0,CIAA_TBHI-CIAA_PRA(a0)
	move.w	#$ffff,d1
.w:	btst	#1,CIAA_ICR-CIAA_PRA(a0)
	dbne	d1,.w
	bclr	#6,CIAA_CRA-CIAA_PRA(a0)
	move.b	#$8a,CIAA_ICR-CIAA_PRA(a0)	; mask: TB, SP
	move.w	#$8008,CUSTOM+INTENA	; PORTS (level 2)
	movem.l	(sp)+,d1/a0
	rts

; ---------------------------------------------------------------- hal_keybuild (s4b, design 8.3-8.5)
; KEY_INV (raw code -> 8p + IN bit, $FF none) from the 16 codes at SET_KEYS (per player R L U D,
; Buttons 1-3, Start = IN bits 0-7); KEY_CUR .. KEY_PAUSE cleared. Boot; S7 again. Preserves all.
hal_keybuild:
	movem.l	d0-d1/a0-a1,-(sp)
	lea	KEY_CUR,a0
	clr.l	(a0)+			; KEY_CUR, KEY_PRV
	clr.w	(a0)+			; KEY_FIXP, KEY_PAUSE
	moveq	#-1,d1
	moveq	#104/4-1,d0
.f:	move.l	d1,(a0)+
	dbf	d0,.f
	lea	KEY_INV,a0
	lea	SET_BASE+SET_KEYS,a1
	moveq	#0,d0			; 8p + IN bit
.k:	moveq	#0,d1
	move.b	(a1)+,d1
	cmp.b	#$68,d1
	bhs.s	.n			; no key
	move.b	d0,0(a0,d1.w)
.n:	addq.b	#1,d0
	cmp.b	#16,d0
	bne.s	.k
	movem.l	(sp)+,d0-d1/a0-a1
	rts

; key_scan (s4b): the bitmap through KEY_INV -> KEY_CUR [p]; KEY_PRV [p] = the last body's. Preserves all.
key_scan:
	movem.l	d0-d4/a0-a1,-(sp)
	lea	KEY_INV,a1
	move.w	KEY_CUR-KEY_INV(a1),KEY_PRV-KEY_INV(a1)
	clr.w	KEY_CUR-KEY_INV(a1)
	lea	KEY_BASE,a0
	moveq	#0,d1			; the raw code
	moveq	#$68/8-1,d4
.b:	move.b	(a0)+,d2		; codes d1 .. d1+7
	bne.s	.s
	addq.w	#8,d1
	bra.s	.e
.s:	moveq	#7,d3
.c:	lsr.b	#1,d2
	bcc.s	.n
	move.b	0(a1,d1.w),d0		; 8p + IN bit
	bmi.s	.n
	cmp.b	#8,d0
	bhs.s	.p2
	bset	d0,KEY_CUR-KEY_INV(a1)
	bra.s	.n
.p2:	bset	d0,KEY_CUR+1-KEY_INV(a1)	; the bit number taken mod 8
.n:	addq.w	#1,d1
	dbf	d3,.c
.e:	dbf	d4,.b
	ifd	STAGESEL		; the test disks, with PF_XSUB (pf.s): the sea's step by F1 / F2 / F3 = 4 / 8 /
	ifd	PF_XSUB			; 16 px, any time: SET_CHECK's high byte 0-2 (0 at the takeover, DEFAULTS leaves it)
	moveq	#7,d0
	and.b	KEY_BASE+10-KEY_INV(a1),d0	; raw $50-$52 down
	beq.s	.nf
	lsr.b	#1,d0			; F1 0, F2 1, F3 2
	cmp.b	#3,d0
	bne.s	.f2
	subq.b	#1,d0			; F2 + F3: 16 px
.f2:	move.b	d0,SET_BASE+SET_CHECK-KEY_INV(a1)
.nf:
	endc
	endc
	; s4c (design 8.5, 19 Q5): P = pause (toggle), Esc = quit (C3's writes), on a new press, in a game only
	; ($1A8 <> 0: 0 on the start screen and in attract)
	lea	SET_BASE+SET_KEYS+18,a0
	moveq	#0,d2			; the fixed keys down: bit 0 P, bit 1 Esc
	moveq	#1,d3
.fx:	moveq	#0,d0
	move.b	-(a0),d0		; SET_KEYS+17 (Esc), then +16 (P)
	cmp.b	#$68,d0
	bhs.s	.fu			; no key
	move.w	d0,d1
	lsr.w	#3,d1
	btst	d0,KEY_BASE-KEY_INV(a1,d1.w)	; bit (code mod 8) of byte code/8
	beq.s	.fu
	bset	d3,d2
.fu:	dbf	d3,.fx
	move.b	KEY_FIXP-KEY_INV(a1),d0
	move.b	d2,KEY_FIXP-KEY_INV(a1)
	move.b	hal_mtick,d1		; s8t2x: main's loop reached a tick end since the last body?
	cmp.b	hal_fxt,d1
	sne	d3
	move.b	d1,hal_fxt
	not.b	d0
	and.b	d0,d2			; the new presses
	beq.s	.x
	tst.w	GAME_WRAM+$1a8
	beq.s	.x			; not in a game
	tst.b	KEY_PAUSE-KEY_INV(a1)
	bne.s	.ok			; paused (in play): main waits in its tick end
	tst.b	d3
	bne.s	.ok
	eor.b	d2,KEY_FIXP-KEY_INV(a1)	; s8t2x: no tick end (a stage start): refused, not seen (taken
	bra.s	.x			; at the first body after a tick end while still held)
.ok:	btst	#1,d2
	bne.s	.q
	not.b	KEY_PAUSE-KEY_INV(a1)	; P
	bra.s	.x
.q:	tst.b	KEY_PAUSE-KEY_INV(a1)
	beq.s	.x			; s8t2x (S8 C5): Esc quits only while paused
	clr.w	GAME_WRAM+$1a8		; Esc: the quit (C3)
	clr.l	GAME_WRAM+$588		; both players' state words
	clr.b	KEY_PAUSE-KEY_INV(a1)	; s4m2: last (the sound tick, level 6, reads $1A8 when the pause ends)
.x:	movem.l	(sp)+,d0-d4/a0-a1
	rts
	endif

; ---------------------------------------------------------------- hal_exc
; Every error exception: fill the crash record, then a red screen forever.
hal_exc:
	move.w	#$2700,sr
	move.l	a0,STATUS+ST_CR_A0
	move.l	sp,a0
	move.l	a0,STATUS+ST_CR_SP
	clr.l	STATUS+ST_CR_SR
	move.w	(a0),STATUS+ST_CR_SR+2
	move.l	2(a0),STATUS+ST_CR_PC
	clr.l	STATUS+ST_CR_FMT
	move.w	6(a0),STATUS+ST_CR_FMT+2
	clr.l	STATUS+ST_CR_VEC
	move.w	6(a0),STATUS+ST_CR_VEC+2
	and.l	#$0fff,STATUS+ST_CR_VEC
	lsr.w	STATUS+ST_CR_VEC+2	; offset / 4 = vector number
	lsr.w	STATUS+ST_CR_VEC+2
	clr.l	STATUS+ST_CR_ADDR
	move.b	6(a0),d0
	lsr.b	#4,d0			; frame format
	cmp.b	#$a,d0
	beq.s	.fa
	cmp.b	#$b,d0
	beq.s	.fa
	cmp.b	#7,d0
	beq.s	.f7
	cmp.b	#2,d0
	beq.s	.f2
	cmp.b	#4,d0
	bne.s	.rec
.f2:	move.l	8(a0),STATUS+ST_CR_ADDR	; format 2; 68060 format 4 (fault address)
	bra.s	.rec
.f7:	move.l	$14(a0),STATUS+ST_CR_ADDR	; 68040 format 7 (fault address)
	bra.s	.rec
.fa:	move.l	$10(a0),STATUS+ST_CR_ADDR
.rec:	move.l	STATUS+ST_VBL,STATUS+ST_CR_VBL
	move.l	STATUS+ST_FRAMES,STATUS+ST_CR_FRAMES
	move.l	#'CRSH',STATUS+ST_CRASH
	ifd	BENCH
	jmp	bench_crash		; benchmark: record it, save the results, next run
	endc
	lea	CUSTOM,a0
	move.w	#$7fff,INTENA(a0)
	move.w	#$7fff,DMACON(a0)
	move.w	#$0200,BPLCON0(a0)
	move.w	#$0c00,BPLCON3(a0)
	move.w	#0,FMODE(a0)
	ifd	BANK
	lea	er_in(pc),a1		; session 30: the crash record on the screen (load.s er_crash); a fault in it:
	tst.b	(a1)			; the plain red screen
	bne.s	.red
	st	(a1)
	lea	BOOT_STACK,sp		; a known stack (the record holds the fault's SP)
	bsr	er_crash
.hang:	bra.s	.hang
	endc
.red:	move.w	#$0f00,COLOR00(a0)
	bra.s	.red

	ifd	SND
	ifne	SND
	ifnd	SND_CAP_A3P
; hal_cappatch (s4c1, B5; m5-design 4 "A3 by a long call", 10.3 step 2): at boot (hal_restart, after
; hal_menupatch, before cpu_flush; playable build only) each snd_caps site whose words are the expected forms
; (.pat: my own opcode words) becomes `jsr <its form's hook>.L` (s4m2b); the immediate / the rest stays (the hook skips it).
; A site that does not match is left alone, counted (SND_CC+CC_MIS) and marked (CC_MAP bit = index); a site
; that already holds its jsr counts as patched. Position-independent (no fast_reloc entry). Preserves all.
hal_cappatch:
	movem.l	d0-d4/a0-a3,-(sp)
	lea	snd_caps(pc),a0
	lea	SND_CC,a3
	moveq	#0,d4			; the site's index
.l:	moveq	#0,d0
	move.w	(a0)+,d0
	add.l	d0,d0			; the site
	lea	.pat(pc),a2
.f:	move.w	(a2)+,d3		; the next form: its hook - .pat (0: none left)
	beq.s	.bad
	lea	.pat(pc),a1
	add.w	d3,a1
	move.l	a1,d1			; its hook
	move.l	d0,a1
	cmp.w	#$4eb9,(a1)
	bne.s	.m
	cmp.l	2(a1),d1
	beq.s	.done			; its jsr is there already
.m:	move.w	(a2)+,d2		; words to compare - 1
.c:	cmpm.w	(a2)+,(a1)+
	dbne	d2,.c
	beq.s	.ok
	add.w	d2,a2
	add.w	d2,a2			; past the form's other words
	bra.s	.f
.bad:	addq.w	#1,CC_MIS(a3)
	move.w	d4,d3
	lsr.w	#3,d3
	bset	d4,CC_MAP(a3,d3.w)	; (bit d4 mod 8)
	bra.s	.n
.ok:	move.l	d0,a1
	move.w	#$4eb9,(a1)+		; jsr abs.L
	move.l	d1,(a1)			; the form's hook
.done:	addq.w	#1,CC_PAT(a3)
.n:	addq.w	#1,d4
	cmp.w	#SND_NCAP,d4
	bcs.s	.l
	movem.l	(sp)+,d0-d4/a0-a3
	rts
; .pat (s4m2b): per form its hook - .pat, n - 1, then the n words a site must hold (the immediate of I4 / I0 is
; not compared); a site takes the first form it holds; dc.w 0 ends the list
.pat:	dc.w	snd_hkI4-.pat,2,$286d,$016c,$38bc		; movea.l $16c(a5),a4 / move.w #imm,(a4)
	dc.w	snd_hkI0-.pat,2,$206d,$016c,$30bc		; movea.l $16c(a5),a0 / move.w #imm,(a0)
	dc.w	snd_hkT0-.pat,3,$206d,$016c,$30b4,$1800	; movea.l $16c(a5),a0 / move.w 0(a4,d1.l),(a0)
	dc.w	snd_hkDT-.pat,3,$33ee,$fff4,SND_CELL>>16,SND_CELL&$ffff	; move.w -12(a6),cell.l ($0050C8)
	dc.w	0

; snd_caps (s4c1): the 84 send sites (build/perf/m5b/s4c1/sites.tsv: the 97 stores less the 12 first halves of
; the back-to-back pairs, m5-design 1.2, less $001CDC's direct $00: unpatched, s4m1 step 0 / s4p1 note 2-3),
; in address order. An entry (s4m2b, 2 b): the site / 2 (all sites < $20000); the form (I4 I0 T0 DT, as
; listed) is documentation only: hal_cappatch finds it; snd_cap finds the index by the site.
; Comment: x = executed in the listing, then its flags.
CAP	macro
	dc.w	\2>>1
	endm
	even
snd_caps:
	CAP	I4,$000354		; x XS
	CAP	I4,$0006FA		; x XS
	CAP	I4,$0009F0		; - S
	CAP	I4,$0011C8		; - S
	CAP	I4,$001550		; - S
	CAP	I4,$001942		; - S
	CAP	T0,$001CF2		; x XS
	CAP	T0,$002560		; x XS
	CAP	I4,$002922		; x XS
	CAP	I4,$002D6A		; x XS
	CAP	I4,$003458		; - S
	CAP	I4,$0034D8		; - S
	CAP	I4,$003780		; x XS
	CAP	I0,$003C64		; x XS
	CAP	DT,$0050C8		; - S
	CAP	I4,$006216		; x XS
	CAP	I4,$006234		; x XS
	CAP	I4,$006898		; x XS
	CAP	I4,$0069C2		; x XS
	CAP	I4,$006A32		; x XS
	CAP	I4,$006B5E		; x XS
	CAP	I4,$006B74		; x XS
	CAP	I4,$006BBC		; x XS
	CAP	I4,$006C76		; x XS
	CAP	I4,$006C92		; x XS
	CAP	I4,$006D1A		; x XS
	CAP	I4,$006D3A		; x XS
	CAP	I4,$006D4E		; x XS
	CAP	I4,$006DBC		; x XS
	CAP	I4,$006DDA		; x XS
	CAP	I4,$007394		; x XS
	CAP	I4,$007AA2		; - S
	CAP	I4,$007AC0		; - S
	CAP	I4,$00813C		; x XS
	CAP	I4,$008266		; x XS
	CAP	I4,$0082D6		; - S
	CAP	I4,$0083F8		; x XS
	CAP	I4,$00840E		; x XS
	CAP	I4,$008456		; x XS
	CAP	I4,$008510		; - S
	CAP	I4,$00852C		; x XS
	CAP	I4,$0085B6		; x XS
	CAP	I4,$0085E0		; x XS
	CAP	I4,$008648		; - S
	CAP	I4,$008666		; x XS
	CAP	I4,$008BC6		; - S
	CAP	I4,$00960A		; x XJ
	CAP	I4,$00A432		; x XJ
	CAP	I4,$00A4CE		; x XJ
	CAP	I4,$00B53C		; - J
	CAP	I4,$00EE3C		; x XJ
	CAP	I4,$0127AE		; x XJ
	CAP	I4,$012812		; x XJ
	CAP	I4,$012868		; x XJ
	CAP	I4,$012CC6		; x XJ
	CAP	I4,$012D2A		; x XJ
	CAP	I4,$012D80		; x XJ
	CAP	I4,$01325A		; - J
	CAP	I4,$0132BE		; - J
	CAP	I4,$013314		; - J
	CAP	I4,$013C9E		; - J
	CAP	I4,$013D02		; - J
	CAP	I4,$013D58		; - J
	CAP	I4,$01581A		; - J
	CAP	I4,$015BBC		; - J
	CAP	I4,$016414		; x XS
	CAP	I4,$016C2A		; - J
	CAP	I4,$01713E		; x XJ
	CAP	I4,$018032		; x XS
	CAP	I4,$0187A0		; x XJ
	CAP	I4,$0196F4		; x XS
	CAP	I4,$01B03C		; x XS
	CAP	I4,$01B086		; x XS
	CAP	I4,$01B0CA		; x XS
	CAP	I4,$01B710		; x XS
	CAP	I4,$01B922		; x XS
	CAP	I4,$01BC34		; - S
	CAP	I4,$01C15C		; - S
	CAP	I4,$01C302		; - S
	CAP	I4,$01C3B4		; - S
	CAP	I4,$01CA34		; - S
	CAP	I4,$01CA8E		; - S
	CAP	I4,$01CAB0		; - S
	CAP	I4,$01D744		; x XS
snd_caps_end:
SND_NCAP	= (snd_caps_end-snd_caps)/2
	ifne	snd_caps_end-snd_caps-2*84
	fail	"hal.s: snd_caps is not 84 entries of 2 bytes"
	endc
	endc
	endc
	endc

	ifd	CEIL_BOT
	cnop	0,4
	include	"bot.s"			; M7 s8: the P2 helper bot (the measuring disks only)
	endc
	ifd	SND
	ifne	SND
	cnop	0,4
	include	"snd.s"			; M5: the sound engine (playable build only, m2api.i)
	endc
	endc
	cnop	0,4
	include	"cpu.s"			; CPU detection and caches (ends with machine 68020)
	ifd	BANK
TL_RAW		= MAP_TCACHE		; M6-5 (load.s): tl.s's track buffers in the tile cache, dead during a load
TL_TRK		= MAP_TCACHE+$3800
TL_TOCS		= MAP_TCACHE+$5000	; the file tables (8 KB): mounted again at every load
	include	"tl.s"			; M6-5: the trackloader (TL_YIELD: its waits yield to the fill's worker)
	include	"zq.s"			; A8's packer
LD_BAR		= 1			; bank.s calls load.s's ld_bar after each block
	ifd	SND_SET
	ifnd	LD_SNDSEROFF
	ifnd	WHD
SN_OVL		= 1			; deferred 240 (session 37): a unit's sound files read and unpacked in bk_ovl's pipeline
	endc				; after its bank files (load.s sn_load, sn_items); --define LD_SNDSEROFF: the serial
	endc				; order (sn_load after bk_fill)
	endc
	include	"bank.s"		; the bank fill (BK_OVERLAP)
	include	"load.s"		; the loads: bank_boot
	ifd	STAGESEL
	include	"sel.s"			; sel1: the test disks' stage select (ld_scene's sel_go)
	endc
	endc

; ---------------------------------------------------------------- data
	cnop	0,4
hal_tick_t0:	dc.l	0		; start of the running tick (colour clocks)
hal_clk_last:	dc.l	0		; last value returned by hal_now
hal_irq_acc:	dc.l	0		; interrupt time inside the running tick
hal_irq_n:	dc.l	0		; interrupts inside the running tick
hal_irq_t0:	dc.l	0		; entry time of the current VERTB handler
hal_body_t0:	dc.l	0
hal_body_c:	dc.l	0
hal_last_busy:	dc.l	0		; busy CCK of the last tick (tick record +8)
hal_ring_ptr:	dc.l	STATUS+ST_RING
hal_scen_ptr:	dc.l	scen_table
hal_game:	dc.b	0		; 0 during boot, $ff once the game runs
hal_idle:	dc.b	0		; $ff while the main loop waits for the vblank
hal_perturbed:	dc.b	0		; $ff if the running tick was halted by the harness
hal_armed:	dc.b	0		; $ff once the hook has armed the main-loop flag
hal_force:	dc.b	0		; extra back-to-back vblank bodies still to run (boot)
hal_calib:	dc.b	0		; $ff while the boot calibration runs
	ifeq	HAS_SCENARIO
hal_dcall:	dc.b	0		; s8f2: $ff from hal_step_end's entry to its arm
hal_dstep:	dc.b	0		; s8f2: $ff from a demo step arm to main's next tick end
hal_late:	dc.b	0		; s8f2: $ff while a late body runs (timers saved)
hal_mtick:	dc.b	0		; s8t2x: main's tick ends, mod 256 (not the step ends)
hal_fxt:	dc.b	0		; s8t2x: hal_mtick at key_scan's last body
	endif
	ifeq	HAS_SCENARIO
	cnop	0,4
hal_tsave:	ds.l	8		; s8f2: the 16 timer words before a late body
	endif
	ifd	M2_BUILD
	ifd	C1M
; ---------------------------------------------------------------- C1M (M7 session 14, deferred 218)
; `--define C1M=1`: a MEASURING build, off by default, chip profile only (absolute references: the fast
; profile's relocation table has no room). It answers: when a vertical blank finds a game tick still running
; (replay builds: ST_AOVR; the playable: ST_OVERRUN), why did that tick start late? Per run (a slot per r_init
; call, C1M_NS slots; the reader build/m7/opt/m14/c1m.py finds the block by its tag in a chip dump):
;   +0 l VERTB handlers entered  +4 l such overruns  +8 l VERTBs taken at line >= 16  +12 l late records used
;   +16 l overrun ticks released by a SOFTINT body  +20 l ... by a VERTB taken at line >= 16
;   +24 l ... by a body on time, the tick started >= 32 lines after it or in a later frame  +28 l ... on time
;   +32 20 w histogram of the VERTB entry line / 16   +72 20 w of every tick's start line / 16
;   +112 20 w of the overrun ticks' start line / 16
;   +152 the snapshot's length (r_render's entry to .tp, VERTB masked; r_c1f clear): l count, l sum CCK, l max,
;        20 w histogram of CCK / 4,096   +204 the same for the snapshots at a chain's START (r_c1f set)
;   +256 C1M_K x 16: the first overruns: w vbl, w start line, w entry line, b source, b state, l PC, w entry
;        frame, w start frame   then C1M_K2 x 8: the first late VERTBs: l PC, w line, b state, b frame
; state (at the handler's entry): bit 0 hal_idle, 1 hal_inrt, 2 RV_PACT, 3 RV_PLAN, 4 r_c1f, 5 r_c1k,
; 6 RV_SUSP, 7 RV_WAIT. PC = the interrupted one (where the interrupt was let in).
	ifnd	C1M_K
C1M_K	= 24
	endc
	ifnd	C1M_K2
C1M_K2	= 16
	endc
	ifnd	C1M_NS
C1M_NS	= 6
	endc
C1M_SLOT	= 256+C1M_K*16+C1M_K2*8
	even
; c1m_ent: a handler's entry. d1.w = source (0 VERTB, 1 SOFTINT); a0 = CUSTOM, a1 = STATUS; above the return
; address the caller's five saved longs, then the exception frame. Trashes d0/d2.
c1m_ent:
	movem.l	d3/a2-a3,-(sp)
	move.l	c1m_p,a2
	lea	c1m_e,a3
	HAL_BEAM d0,d2,a0
	move.w	d0,(a3)
	move.b	d1,2(a3)
	moveq	#0,d3
	tst.b	hal_idle
	beq.s	.s0
	bset	#0,d3
.s0:	tst.b	hal_inrt
	beq.s	.s1
	bset	#1,d3
.s1:	tst.w	MAP_R_VARS+RV_PACT
	beq.s	.s2
	bset	#2,d3
.s2:	tst.w	MAP_R_VARS+RV_PLAN
	beq.s	.s3
	bset	#3,d3
.s3:
	ifd	C1_S4
	tst.b	r_c1f
	beq.s	.s4
	bset	#4,d3
.s4:	tst.b	r_c1k
	beq.s	.s5
	bset	#5,d3
.s5:
	endc
	tst.w	MAP_R_VARS+RV_SUSP
	beq.s	.s6
	bset	#6,d3
.s6:	tst.w	MAP_R_VARS+RV_WAIT
	beq.s	.s7
	bset	#7,d3
.s7:	move.b	d3,3(a3)
	move.l	12+4+20+2(sp),4(a3)	; the interrupted PC
	move.w	ST_FRAMES+2(a1),8(a3)
	tst.w	d1
	bne.s	.x
	addq.l	#1,(a2)
	move.l	d0,d2
	lsr.w	#4,d2
	cmp.w	#19,d2
	bls.s	.h
	moveq	#19,d2
.h:	addq.w	#1,32(a2,d2.w*2)
	cmp.w	#16,d0
	blo.s	.x
	addq.l	#1,8(a2)
	move.l	12(a2),d2
	cmp.l	#C1M_K2,d2
	bhs.s	.x
	addq.l	#1,12(a2)
	lea	256+C1M_K*16(a2,d2.l*8),a2
	move.l	4(a3),(a2)+
	move.w	d0,(a2)+
	move.b	d3,(a2)+
	move.b	9(a3),(a2)
.x:	movem.l	(sp)+,d3/a2-a3
	rts
; c1m_body: this handler delivers a body: it is the one that may release the next tick. Keeps all.
c1m_body:
	move.l	a2,-(sp)
	lea	c1m_e,a2
	move.l	(a2)+,c1m_b
	move.l	(a2)+,c1m_b+4
	move.w	(a2),c1m_b+8
	move.l	(sp)+,a2
	rts
; c1m_rel: hal_tick_end's exit: the released tick starts now. Keeps all.
c1m_rel:
	movem.l	d0/d2/a0/a2-a3,-(sp)
	lea	CUSTOM,a0
	HAL_BEAM d0,d2,a0
	lea	c1m_t,a3
	lea	c1m_b,a2
	move.w	d0,(a3)			; start line
	move.w	(a2),2(a3)		; its body's handler: entry line
	move.w	2(a2),4(a3)		; source, state
	move.l	4(a2),6(a3)		; PC
	move.w	8(a2),10(a3)		; frame
	move.w	STATUS+ST_FRAMES+2,12(a3)	; the start's frame
	move.l	c1m_p,a2
	lsr.w	#4,d0
	cmp.w	#19,d0
	bls.s	.h
	moveq	#19,d0
.h:	addq.w	#1,72(a2,d0.w*2)
	movem.l	(sp)+,d0/d2/a0/a2-a3
	rts
; c1m_ovr: a vertical blank finds the tick still running. a1 = STATUS. Keeps all.
c1m_ovr:
	movem.l	d0-d1/a2-a3,-(sp)
	move.l	c1m_p,a2
	lea	c1m_t,a3
	addq.l	#1,4(a2)
	moveq	#16,d1
	tst.b	4(a3)
	bne.s	.c			; released by a SOFTINT body
	moveq	#20,d1
	cmp.w	#16,2(a3)
	bhs.s	.c			; its VERTB was taken late
	moveq	#24,d1
	move.w	12(a3),d0
	cmp.w	10(a3),d0
	bne.s	.c			; started in a later frame than its body
	move.w	(a3),d0
	sub.w	2(a3),d0
	cmp.w	#32,d0
	bge.s	.c			; started >= 32 lines after its body's handler
	moveq	#28,d1			; started on time
.c:	addq.l	#1,(a2,d1.w)
	move.w	(a3),d0
	lsr.w	#4,d0
	cmp.w	#19,d0
	bls.s	.h
	moveq	#19,d0
.h:	addq.w	#1,112(a2,d0.w*2)
	move.l	4(a2),d0
	cmp.l	#C1M_K,d0
	bhi.s	.x
	subq.l	#1,d0
	lsl.l	#4,d0
	lea	256(a2,d0.l),a2
	move.w	ST_VBL+2(a1),(a2)+
	move.w	(a3),(a2)+
	move.w	2(a3),(a2)+
	move.w	4(a3),(a2)+
	move.l	6(a3),(a2)+
	move.w	10(a3),(a2)+
	move.w	12(a3),(a2)+
.x:	movem.l	(sp)+,d0-d1/a2-a3
	rts
; c1m_snap (r_render's .tp, SR = $2300): the snapshot's length, from r_render's entry (RV_T0). Keeps all.
c1m_snap:
	movem.l	d0-d2/a0/a2,-(sp)
	lea	CUSTOM,a0
	bsr	hal_now
	sub.l	MAP_R_VARS+RV_T0,d0
	bpl.s	.p
	moveq	#0,d0
.p:	move.l	c1m_p,a2
	lea	152(a2),a2
	ifd	C1_S4
	tst.b	r_c1f
	beq.s	.n
	lea	52(a2),a2
.n:
	endc
	addq.l	#1,(a2)
	add.l	d0,4(a2)
	cmp.l	8(a2),d0
	bls.s	.m
	move.l	d0,8(a2)
.m:	moveq	#12,d1
	lsr.l	d1,d0
	cmp.l	#19,d0
	bls.s	.h
	moveq	#19,d0
.h:	addq.w	#1,12(a2,d0.l*2)
	movem.l	(sp)+,d0-d2/a0/a2
	rts
; c1m_next (r_init): the next run's slot (the last one takes the rest). Keeps all.
c1m_next:
	move.l	a0,-(sp)
	move.l	c1m_p,a0
	cmp.l	#c1m_s+(C1M_NS-1)*C1M_SLOT,a0
	bhs.s	.x
	lea	C1M_SLOT(a0),a0
	move.l	a0,c1m_p
.x:	move.l	(sp)+,a0
	rts
c1m_blk:	dc.b	'C1M1'
	dc.l	c1m_blk,C1M_NS,C1M_SLOT,C1M_K,C1M_K2
c1m_p:	dc.l	c1m_s
c1m_e:	ds.b	10			; the last handler entry: w line, b source, b state, l PC, w frame
c1m_b:	ds.b	10			; the last one that delivered a body
c1m_t:	ds.b	14			; the running tick: w start line, then c1m_b's, w start frame
c1m_s:	ds.b	C1M_NS*C1M_SLOT
	endc
hal_inrt:	dc.b	0		; $ff while the main thread is in r_tickend (status +$FFC)
	endc
	cnop	0,4
hal_body_vec:	dc.l	GAME_VBLANK
	ifne	IRQPTS
hal_irq_ptr:	dc.l	0		; next record of irq_table
hal_bp_addr:	dc.l	0		; armed breakpoint (0: none)
hal_bp_step:	dc.l	0		; breakpoint being stepped over (0: none)
hal_debt:	dc.l	0		; Amiga frames minus bodies delivered
hal_bp_save:	dc.w	0		; the instruction word under the breakpoint
hal_irqpts_on:	dc.b	0		; $ff while the replay is in sync
	endif
	cnop	0,4
hal_vectors:	ds.l	256

	ifne	M4_DIAG
; ---------------------------------------------------------------- s8t1d: the blink recorder (M4_DIAG = 1 only)
; A ring of DG_N render records in the image fill (BN_RECADDR's area, $07BDA0-$07FFFF), behind a 96-byte
; header. dg_rec (r_plan, after spr_emit) records each render; dg_key (every tick end) saves header + ring
; with ffs_save (src/bench) as RESULTnn.TXT on a MUGBENCH disk in DF0 when F10 ($59) or F9 ($58) is down,
; then halts on a coloured screen. Layout: build/perf/m4b/s8t1d/dec.py.
DG_HDR		= $07bda0
DG_RING		= $07be00
DG_RSZ		= 128
DG_N		= ($80000-DG_RING)/DG_RSZ
DG_OMAX		= (DG_RSZ-32)/8
DG_LEN		= $80000-DG_HDR
; header: +0 l 'DG01', +4 w DG_RSZ, +6 w DG_N, +8 l renders recorded, +12 w next record, +14 w key,
; +16 l ST_FRAMES and +20 l ST_TICKS at the key, +24 w frozen, +26 w DG_OMAX
dg_rec:
	movem.l	d0-d7/a0-a4,-(sp)
	lea	DG_HDR,a3
	cmp.l	#'DG01',(a3)
	beq.s	.i
	move.l	a3,a0
	move.w	#DG_LEN/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	move.l	#'DG01',(a3)
	move.w	#DG_RSZ,4(a3)
	move.w	#DG_N,6(a3)
	move.w	#DG_OMAX,26(a3)
.i:	tst.w	24(a3)
	bne	.x
	addq.l	#1,8(a3)
	move.w	12(a3),d0
	mulu.w	#DG_RSZ,d0
	lea	DG_RING,a2
	add.l	d0,a2
	move.w	12(a3),d0
	addq.w	#1,d0
	cmp.w	#DG_N,d0
	blo.s	.nw
	moveq	#0,d0
.nw:	move.w	d0,12(a3)
	lea	MAP_R_SNAP,a0
	lea	SPR_DATA,a1
	lea	GAME_WRAM,a4
	move.l	8(a3),(a2)		; +0 l render number (1, 2, ...)
	move.l	SN_FRAME(a0),4(a2)	; +4 l ST_FRAMES at the snapshot
	move.w	SN_SRC(a0),8(a2)	; +8 w SNS_VERTB (1): a VERTB render (the long-tick fallback)
	move.w	SV_XL(a1),10(a2)	; +10 w window pixel 0 in u
	move.l	$4c8(a4),12(a2)		; +12 w x of actor 0 (P1), 1 (P2)
	move.l	$508(a4),16(a2)		; +16 w y of actor 0, 1
	move.w	$94a(a4),20(a2)		; +20 w P2's held object
	move.l	SV_CUR(a1),a0
	move.w	LH_N(a0),22(a2)		; +22 w objects in the list
	move.w	SV_FULL(a1),26(a2)	; +26 w full repaint
	move.w	SV_NAREA(a1),28(a2)	; +28 w areas
	move.w	SV_C_OOVF+2(a1),30(a2)	; +30 w composed overflows (lifetime, low word)
	lea	LH_OBJ(a0),a4
	move.w	LH_N(a0),d7
	lea	32(a2),a1
	moveq	#0,d6			; recorded
	moveq	#0,d5			; not recorded (over DG_OMAX)
	moveq	#0,d4			; index
	bra	.oe
.o:	tst.b	OB_KIND(a4)
	bne	.on			; HUD
	cmp.w	#DG_OMAX,d6
	blo.s	.rec
	addq.w	#1,d5
	bra	.on
.rec:	move.b	OB_FL(a4),(a1)		; +0 b OBF_*
	move.b	OB_MATCH+1(a4),1(a1)	; +1 b matched old object ($FF none)
	move.w	OB_WX(a4),2(a1)		; +2 w origin window x
	move.b	OB_Y0+1(a4),4(a1)	; +4 b clipped y0
	move.b	OB_W(a4),d0
	lsl.b	#4,d0
	or.b	OB_H(a4),d0
	move.b	d0,5(a1)		; +5 b W << 4 | H (16-px units)
	move.b	OB_PAL(a4),d0
	and.b	#15,d0
	cmp.w	#NIL,OB_ENT(a4)
	beq.s	.ne
	or.b	#$40,d0			; a composed-cache entry
	bsr	dg_mask
	bne.s	.ne
	or.b	#$20,d0			; its slot's mask is all clear
.ne:	move.b	d0,6(a1)		; +6 b palette | flags
	move.b	d4,7(a1)		; +7 b own index
	addq.w	#1,d6
	addq.l	#8,a1
.on:	lea	OB_SIZE(a4),a4
	addq.w	#1,d4
.oe:	dbf	d7,.o
	move.b	d6,24(a2)		; +24 b objects recorded, +25 b not recorded
	move.b	d5,25(a2)
.x:	movem.l	(sp)+,d0-d7/a0-a4
	rts

; dg_mask: object a4 (composed slot OB_SLOT, W x H units; a line = 10 W bytes, its mask row at +8 W):
; Z = every mask word is 0. Preserves all but CCR.
dg_mask:
	movem.l	d0-d4/a0-a1,-(sp)
	move.l	OB_SLOT(a4),a0
	moveq	#0,d1
	move.b	OB_W(a4),d1
	move.l	d1,d4
	mulu.w	#10,d4			; line stride
	move.l	d1,d0
	lsl.l	#3,d0
	add.l	d0,a0			; mask row of line 0
	moveq	#0,d2
	move.b	OB_H(a4),d2
	lsl.w	#4,d2
	subq.w	#1,d2
	bmi.s	.z
	moveq	#0,d0
.l:	move.l	a0,a1
	move.w	d1,d3
	subq.w	#1,d3
	bmi.s	.z
.w:	or.w	(a1)+,d0
	dbf	d3,.w
	add.l	d4,a0
	dbf	d2,.l
	tst.w	d0
	bra.s	.r
.z:	moveq	#1,d0			; nothing to test: NE
.r:	movem.l	(sp)+,d0-d4/a0-a1
	rts

dg_key:
	btst	#1,KEY_BASE+11		; F10 ($59): the blink
	bne.s	.k10
	btst	#0,KEY_BASE+11		; F9 ($58): the control
	bne.s	.k9
	rts
.k10:	move.w	#$59,d0
	bra.s	dg_save
.k9:	move.w	#$58,d0
; dg_save: d0 = the key. Freezes the ring, waits for the blitter, stops the display, writes, halts.
dg_save:
	move.w	#$2700,sr
	lea	DG_HDR,a3
	move.w	d0,14(a3)
	move.w	#1,24(a3)
	move.l	STATUS+ST_FRAMES,16(a3)
	move.l	STATUS+ST_TICKS,20(a3)
	lea	CUSTOM,a6
	moveq	#2,d0
	bsr	mfm_ms			; let the chain run on (copper-driven blits)
.wb:	btst	#6,DMACONR(a6)		; BBUSY
	bne.s	.wb
	move.w	#$01a0,DMACON(a6)	; bitplanes, copper, sprites off: colour 0 fills the screen
	move.w	#$000f,d0		; blue: writing
	bsr	dg_col
	move.l	#DG_LEN,d0
	lea	DG_HDR,a0
	bsr	ffs_save
	move.w	d0,d7
	move.w	#$00f0,d0		; green: saved
	tst.w	d7
	beq.s	.ok
	move.w	#$0f00,d0		; red: not saved (then d7 white flashes, again and again)
.ok:	move.w	d0,d6
	bsr	dg_col
	bsr	mfm_off
	tst.w	d7
	beq.s	.ok
.fl:	move.l	#1500,d0
	bsr	mfm_ms
	move.w	d7,d5
	subq.w	#1,d5
.f1:	move.w	#$0fff,d0
	bsr	dg_col
	move.l	#200,d0
	bsr	mfm_ms
	move.w	d6,d0
	bsr	dg_col
	move.l	#300,d0
	bsr	mfm_ms
	dbf	d5,.f1
	bra.s	.fl
dg_col:					; d0 = $0RGB -> colour 0 (bank 0, high and low nibbles)
	move.w	#$0c00,BPLCON3(a6)
	move.w	d0,COLOR00(a6)
	move.w	#$0e00,BPLCON3(a6)
	move.w	d0,COLOR00(a6)
	rts

; the bench's disk writer and its scratch (the clean background: the game does not run again)
BS_RAW		= MAP_CLEAN+$5200
BS_WBUF		= MAP_CLEAN+$8a00
BS_TRACK	= MAP_CLEAN+$c000
BS_VTRACK	= MAP_CLEAN+$d600
BS_ROOT		= MAP_CLEAN+$ec00
BS_BMAP		= MAP_CLEAN+$ee00
BS_HDR		= MAP_CLEAN+$f000
BS_LAST		= MAP_CLEAN+$f200
FE_WPROT	= 1
FE_NODISK	= 2
FE_READ		= 3
FE_NOTDOS	= 4
FE_NOTVAL	= 5
FE_FULL		= 6
FE_WRITE	= 7
FE_DIR		= 8
FE_NONUM	= 9
FE_TRK0		= 10
FE_TIMEOUT	= 11
FE_BMAP		= 12
FE_TOOBIG	= 13
FE_SKIP		= 14
FE_MAX		= 14
bn_tracks_w:	dc.l	0			; mfm.s counters
bn_wretry:	dc.l	0
	include	"src/bench/mfm.s"
	include	"src/bench/ffs.s"
	endc

; ---------------------------------------------------------------- includes
	cnop	0,4
	include	"ShrinklerDecompress.S"

	cnop	0,4
	include	"m1data.i"		; BG renderer, scripted inputs, blob table, packed blobs
