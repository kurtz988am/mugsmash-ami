; Mug Smashers Amiga - M2 render loop and scheduler (r_*): docs/m2-design.md sections 2, 5
; and 8, interfaces in src/hal/m2api.i, component notes in docs/hal.md section 10.
;
; Calls (the HAL, src/hal/hal.s): r_init at boot, r_vertb in every VERTB after the game's body,
; r_tickend in hal_tick_end before the STOP wait, r_now for timestamps; r_lev6 is the level-6
; (CIA-B) handler of the overlap mode.
;
; Frame schedule (sequential mode, the M2 baseline):
; - Blitter DMA stays on from r_init: the display list's first move (DMACON, data 0) clears
;   nothing, and a chain in progress runs on beside the VERTB handler and the logic tick; only
;   a round's start waits for the tick end (next point). Until 2026-11-24 the list cleared
;   BLTEN at line 0 and paused the chain (docs/perf4.md 11.9).
; - Tick end (r_tickend): if the renderer is free, take the snapshot (VERTB masked while the
;   game state is read), plan the render into the back buffer (interrupts enabled; a VERTB
;   meanwhile only does its bookkeeping), end and submit the chain; start it (r_strobe: COPJMP2
;   only between line R_STROBE_LINE and R_STROBE_END, below the display header); r_blten
;   notes the start for the accounting (its BLTEN set changes nothing). The HAL then STOPs
;   until the next VERTB.
; - Suspended planning (R_YIELD, the design's "the renderer never delays a tick"): when a body
;   releases the next tick while the tick-end planning still runs, the HAL's VERTB handler
;   ends in r_yield instead of its RTE. The planning's context stays on the renderer stack,
;   the main thread returns from r_tickend and the released tick starts at once. The next
;   r_tickend resumes the planning (r_resume); in a long tick (R_LONGTICK bodies in a row with
;   the main loop busy) r_vertb resumes it inside the handler and completes it there. Only
;   when the snapshot is self-contained: pf_snap gave VRAM shadows (SN_FGVRAM and SN_BGVRAM
;   not 0), so the planning reads nothing the next tick writes.
; - VERTB (r_vertb, after the body, so INTREQR is read late): the commit is keyed on the
;   shown-buffer bit (INTREQ R_SHOWN_BIT, set by display list B, cleared by A): when it shows
;   the pending render's buffer and r_done holds the render's id, export prev <- cur <- render.
;   A done id seen while the bit still shows the old buffer is a late swap (it missed the
;   line-312 deadline and lands a frame later). Fallback snapshot when the renderer has been
;   free for a whole frame without a tick end (with the main loop busy: only in a long tick).
;   Long ticks: when the main loop is still busy at the R_LONGTICK-th body in a row (a scripted
;   wait; the arcade's own CPU-bound overruns are shorter), a ready round starts here. Overlap
;   mode: it starts here too, with a CIA-B deadline that only records a tick not ended by then
;   (r_lev6; until 2026-11-24 it cleared BLTEN, docs/perf4.md 11.9).
; - Harness halts (dumps): r_halt commits at the halt point, before the body, so that a dump's
;   export matches the frame shown during the halt.
; - r_done holds the render's sequence number (SN_INDEX + 1, low 16 bits, never 0), not its
;   ST_VBL tag: replay builds can take two snapshots in one vbl.
; - A new render's chain starts only when the previous one is committed (its planning may start
;   earlier: R_EARLY, below): r_done = its id and the bit
;   confirm the swap (both are required, section 5).
; - Early planning (R_EARLY, performance item 3 step 1): the chain's end (bq_end) raises INTREQ
;   bit R_WAKE_BIT after its COP1LC move. With the HAL its level-1 interrupt (hal_soft ->
;   r_wake) notes the ended chain's id in RV_CEID and ends the main thread's STOP wait, and
;   hal_tick_end then calls r_early. When the pending render's chain has ended like that
;   (RV_CEID = RV_PID), a tick has ended since its snapshot and no body has run since that
;   tick end, the next render's snapshot and planning start at once (r_estart) instead of at
;   the first tick end after the commit. The pending render becomes the waiting one (RV_WAIT,
;   RV_W*): r_wswap commits it at the vblank that shows it, also while the next planning runs
;   or is suspended. The new render draws into the buffer still shown (r_target); its chain
;   does not start before that commit (r_strobe's RV_WAIT gate; r_blten, the start's
;   bookkeeping, waits with it). A chain that
;   ended inside a tick starts the next render when hal_tick_end reaches its wait (r_early is
;   called before every STOP). The planning is suspended at a tick release like every
;   tick-end planning.
;
; Stack: the render (snapshot and planning: every pf/spr/gfx and bq_* call) runs on the
; renderer's own stack at the end of MAP_R_VARS (at least 1 KB); a VERTB that arrives
; meanwhile, the game's body included, nests on it, and a suspended planning keeps its frames
; and registers there. The game's stack carries r_tickend / r_vertb themselves (under 200
; bytes; about 265 when r_vertb's bq_poll writes a queued round, docs/hal.md 12.1).
;
; Build switches (m2.py --define): R_DIRECT=1 bq direct mode (renders run at once, as the
; stub); R_OVERLAP=0/1 (default: on only in playable builds, i.e. without scenario, replay,
; pacing or debug halt); R_PROFILE=0/1/2 the overlap factors (0 chip only: CPU 0.43, blitter
; 0.79; 1 work RAM in fast RAM: 0.505 / 0.82; 2 everything in fast RAM: 0.98 / 0.99);
; R_YIELD=1/0 suspended planning (default 1); R_STROBE_LINE (20; 52 under M2_STRIPE, whose
; header waits for line 50) and R_STROBE_END (310); R_LONGTICK (6) the bodies in a row with the
; main loop busy before the renderer acts inside a VERTB handler (T2's first rule: 2).

	include	"m2api.i"

	ifnd	R_DIRECT
R_DIRECT	= 0
	endc
	ifnd	R_OVERLAP
	ifd	IRQPTS
	ifeq	IRQPTS|PACE|DEBUG_HALT|HAS_SCENARIO
R_OVERLAP	= 1			; playable build
	else
R_OVERLAP	= 0			; test builds (lockstep, replay timing)
	endc
	else
R_OVERLAP	= 0
	endc
	endc
	ifnd	R_PROFILE
R_PROFILE	= 0
	endc
; R_YIELD (suspended planning, default 1) and R_EP (early planning built: R_EARLY and R_YIELD):
; m2api.i, so that hal.s builds its early-planning parts on the same switch
; R_PHASES = 1 (diagnostic builds with the M2 HAL): the time of each call of a render goes
; into the record's RL_PH* fields (m2api.i), on the clock spr.s uses under SPR_EXCL: r_now
; minus the HAL's running sum of VERTB-handler time, so the handlers that nested inside a
; call are left out. A call during which a logic tick ended (suspended planning) is flagged.
; Off by default: the default build does not change.
	ifnd	R_PHASES
R_PHASES	= 0
	endc
R_ST_HALSUM	= $60			; hal.s status block: sum of VERTB-handler cost (CCK)
R_PH0	macro				; restart the phase clock
	ifne	R_PHASES
	bsr	r_ph_start
	endc
	endm
R_PH	macro				; RL field \1 = the time since the last mark
	ifne	R_PHASES
	move.l	d0,-(sp)
	moveq	#\1,d0
	bsr	r_ph_mark
	move.l	(sp)+,d0
	endc
	endm
; Chain start (r_strobe). A CPU strobe of COPJMP2 sends the copper to COP2LC at once, so it
; must never come while the copper still runs this frame's display list: the header would be
; cut short (the M2_STRIPE tail missed: border and colour 0 wrong for the frame) or skipped.
; - The header's last WAIT (pf_header, m2api.i): line 50 under M2_STRIPE (WAIT 50,0, then
;   BPLCON3, COLOR00, and the list's COPJMP2, done by about hpos 20 of line 50); none
;   otherwise (at most 1,000 bytes of moves from line 0: done by line 5, est.).
; - R_STROBE_LINE: the first line for a strobe; at least the header's last WAIT line + 1.
; - R_STROBE_END: from this line on the vblank restart (line 0) is too close for a strobe; the
;   round is only armed (COP2LC), and the next frame's display list enters it by its own
;   COPJMP2 (the copper is parked in the idle block, whose COP2LC move ran long before).
	ifne	M2_STRIPE
R_HDR_WAIT	= 50			; pf_header's WAIT under M2_STRIPE (m2api.i)
	else
R_HDR_WAIT	= 0			; no WAIT in the header
	endc
	ifnd	R_STROBE_LINE
	ifne	M2_STRIPE
R_STROBE_LINE	= R_HDR_WAIT+2		; 52: below the stripe tail
	else
R_STROBE_LINE	= 20			; COPJMP2 only from this line on (outside the header)
	endc
	endc
	ifnd	R_STROBE_END
R_STROBE_END	= 310			; at or past this line: arm for the next frame instead
	endc
	iflt	R_STROBE_LINE-(R_HDR_WAIT+1)
	fail	"r_main: R_STROBE_LINE inside the display header (M2_STRIPE: line 51 or later)"
	endc
	ifge	R_STROBE_LINE-R_STROBE_END
	fail	"r_main: R_STROBE_LINE must be below R_STROBE_END"
	endc
	ifgt	R_STROBE_END-311
	fail	"r_main: R_STROBE_END later than line 311 leaves no margin before the vblank restart"
	endc
	ifnd	R_DL_PCT
R_DL_PCT	= 95			; overlap: the tick must end by this share of the frame
	endc
; Long ticks. The renderer acts inside a VERTB handler while the main loop is busy (a fallback
; snapshot planned there, a suspended planning completed there, a round started) only from the
; R_LONGTICK-th body in a row that finds the main loop busy. Any of them takes CPU time or chip
; bus from the running tick, which is harmless only while the tick spins in one of the game's
; scripted waits. MAME, whole game (full2, 193,123 ticks): ticks without a scripted wait span at
; most 5 bodies (4 inside the tick), ticks with one at least 34. At 2 (T2's first rule) the
; renderer planned fallbacks and completed plannings inside the arcade's own 3-5 body overruns at
; screen changes, which then ended frames late: Amiga-only overruns (m2.md 8).
	ifnd	R_LONGTICK
R_LONGTICK	= 6
	endc
	iflt	R_LONGTICK-2
	fail	"r_main: R_LONGTICK below 2"
	endc

; overlap factors x 256 (profile values, m2-design 15.3)
	ifeq	R_PROFILE
R_FCPU		= 110			; CPU speed while the blitter runs: 0.43
R_FBLT		= 202			; blitter speed while the CPU runs: 0.79
	endc
	ifeq	R_PROFILE-1
R_FCPU		= 129			; 0.505
R_FBLT		= 210			; 0.82
	endc
	ifeq	R_PROFILE-2
R_FCPU		= 251			; 0.98
R_FBLT		= 253			; 0.99
	endc

; game state the tick-end snapshot reads (offsets from A5 = MAP_GAME_WRAM): the scroll
; globals of the body's register writes. Effective scroll with MAME's latch offsets:
; BG X = W[$192], BG Y = W[$196] - 8, FG X = W[$194], FG Y = W[$198] - 8 (all & 511).
R_G_BGX		= $192
R_G_FGX		= $194
R_G_BGY		= $196
R_G_FGY		= $198
	ifd	M4_DIAG			; s12x5: hal.s builds only (the m2test builds have no hal.s),
	ifeq	HAS_SCENARIO		; the playable build only: scenario, timing, bench disks unchanged
	ifnd	BENCH
R_SCUT		= 1			; r_scut: no tick-end snapshot of a scene cut
R_SCUTMAX	= 64			; px per axis (normal play's largest tick step: 18, s12x5)
R_SCUTN		= 4			; ticks: a longer run of cuts is snapshotted anyway
R_SCUTV		= 8			; r_vcut: VERTBs; a longer run of skips is snapshotted anyway
R_SCUTREC	= 0			; s12x5 diagnostic record, snapshot bytes 52-63 (proof only; 1 = on)
R_SNDG		= 52
	endc
	endc
	endc

CIAB_TALO	= CIAB_BASE+$400
CIAB_TAHI	= CIAB_BASE+$500
CIAB_ICR	= CIAB_BASE+$d00
CIAB_CRA	= CIAB_BASE+$e00
CIAB_TBLO	= CIAB_BASE+$600	; M5: timer B = the sound tick (SND, snd.s)
CIAB_TBHI	= CIAB_BASE+$700
CIAB_CRB	= CIAB_BASE+$f00

; scheduler variables at MAP_R_VARS
RV_STATE	= 0			; w RS_FREE / RS_RUN
RV_PLAN		= 2			; w 1 while r_tickend plans with interrupts enabled
RV_PBUF		= 4			; w target buffer of the pending render
RV_SHOWN	= 6			; w buffer shown (last commit)
RV_PID		= 8			; w the pending render's r_done id
RV_DONE		= 10			; w 1: its done id was seen
RV_LATE		= 12			; w 1: its late swap was counted
RV_STRB		= 14			; w 1: a chain round is ready and not started yet
RV_TESEEN	= 16			; w tick ends since the renderer became free
RV_BUSYVB	= 18			; w consecutive VERTBs with the main loop busy
RV_SET		= 20			; w next snapshot set (0-2)
RV_OVL		= 22			; w overlap: 1 deadline armed, 2 deadline passed, 0 off
RV_MODE		= 24			; w RMODE_* in use
RV_HPOS		= 26			; w overlap: next slot of RV_HIST
RV_PTAG		= 28			; l pending render's tag
RV_PLOG		= 32			; l pending render's ring record
RV_SNAPN	= 36			; l snapshots taken
RV_FREEF	= 40			; l ST_FRAMES when the renderer became free
RV_BLTON	= 44			; l timestamp of r_blten's call in this frame (0: none)
RV_T0		= 48			; l timestamp of the snapshot
RV_OVL0		= 52			; l overlap: timestamp the overlap started
RV_OVLT		= 56			; l overlap: CCK the running tick overlapped the blitter
RV_ANOM		= 60			; l shown bit without the done id (should never happen)
RV_OVFR		= 64			; l frames with the overlap chosen at VERTB
RV_OVSKIP	= 68			; l overlap: frames without overlap (no time or no chain)
RV_DLT		= 72			; l overlap: timestamp of the last deadline interrupt
RV_CIAX		= 76			; l level-6 interrupts that were not the deadline
RV_LASTF	= 112			; l ST_FRAMES of the last blitter-phase accounting
RV_DONEF	= 116			; l ST_FRAMES when the pending render's done id was seen
RV_HIST		= 80			; 8 l: unloaded busy CCK of the last 8 ticks
RV_PACT		= 120			; w 1: the planning runs on the main thread and may be suspended
RV_SUSP		= 122			; w 1: a planning is suspended (its context at RV_PSP)
RV_MSP		= 124			; l stack of the context the planning returns to (r_render, r_resume)
RV_PSP		= 128			; l suspended planning: its stack (registers, then its exception frame)
RV_FEACC	= 132			; l front-end CCK of the planning's earlier segments
RV_TS		= 136			; l timestamp the planning's current segment started
RV_YIELDS	= 140			; l suspensions (r_yield)
RV_RESVB	= 144			; l plannings completed inside a VERTB handler (long tick)
RV_STRLATE	= 148			; l rounds armed for the next frame (strobe past R_STROBE_END)
RV_STRWAIT	= 152			; l strobes that waited for R_STROBE_LINE
RV_OVLF		= 156			; l overlap: ST_FRAMES when the running tick's overlap started (0: none)
RV_BLTONF	= 160			; l ST_FRAMES when r_blten was last called (bookkeeping only)
RV_SLOT		= 164			; ES_SIZE: export slot image of the pending render
RV_WAIT	= RV_SLOT+ES_SIZE+4		; w early planning: 1 while a render whose chain has ended
	;   waits for its swap and the next one is planned. Of that render:
RV_WBUF	= RV_WAIT+2			; w   its buffer
RV_WDONE	= RV_WAIT+4		; w   1: its done id was seen (as RV_DONE)
RV_WLATE	= RV_WAIT+6		; w   1: its late swap was counted
RV_CEID	= RV_WAIT+8			; w r_done of the last chain whose end ran through (r_wake, r_cend)
RV_WLOG	= RV_WAIT+12			; l   its ring record
RV_WDONEF	= RV_WAIT+16		; l   ST_FRAMES when its done id was seen
RV_TEVBL	= RV_WAIT+20		; l ST_VBL at the last tick end (r_early: no body since)
RV_WSLOT	= RV_WAIT+24		; ES_SIZE:   its export slot image
RV_P2BS	= RV_WSLOT+ES_SIZE+4		; 3 x 48 b: pal2bank per snapshot set (SN_P2B), M3 S1
RV_P2BG	= RV_P2BS+3*PAL2BANK_SIZE	; 48 b: the snapshots' source table (identity; M3_P2BPERM rotates it)
RV_XP2B	= RV_P2BG+PAL2BANK_SIZE	; l r_export: the table of the render being committed (slot image + ES_SIZE)
RV_P2BN	= RV_XP2B+4		; w M3_P2BPERM countdown
RV_SIZE	= RV_P2BN+4
	ifne	M3_ALLOC
	ifgt	SG_END-AL_BASE
	fail	"r_main.s: allocator state overlaps the kept blocks (SG_END)"
	endc
	ifgt	AL_BASE+AL_SIZE-MAP_TINDEX_SIZE
	fail	"r_main.s: allocator state does not fit MAP_TINDEX"
	endc
	ifgt	AR_SIZE-PAL2BANK_SIZE
	fail	"r_main.s: the allocator record (AR_SIZE) exceeds its stride (PAL2BANK_SIZE)"
	endc
	endc
RS_FREE		= 0
RS_RUN		= 1

R_STACK_TOP	= MAP_R_VARS+MAP_R_VARS_SIZE	; the planning's own stack: the rest of R_VARS
R_STACK_SIZE	= MAP_R_VARS_SIZE-RV_SIZE
r_pact		= MAP_R_VARS+RV_PACT	; hal.s: at a tick release, suspend the planning if set
	ifgt	1024-R_STACK_SIZE
	fail	"r_main: less than 1 KB left for the planning stack in MAP_R_VARS"
	endc

; ---- pal5 (deferred 257, hw16 F9): R3c, the union-merge palette rule (pal1 step 4, pal2 design), in builds that
; define PAL_R3C, of the fast profile whose VSHADOW and PIECES chip copies are vacated (fast_mirror's only).
	ifd	PAL_R3C
	ifd	FASTPROF
	ifne	FAST_MASK&FASTG_V
	ifne	FAST_MASK&FASTG_P
R3C		= 1
	endc
	endc
	endc
	endc
	ifd	R3C
; PM: R3c's state and the block pen-mask cache in the two chip copies. hal.s fast_mirror writes them at a harness
; halt (DEBUG_HALT builds: then poisons them): the magic fails and al_r3i starts again.
	ifd	R3C_FAST		; lv2 (session 35, lever 2): the head (PM_CODE bytes, every per-render loop's state) in the fast
PM		= MAP_PIECES+MAP_PIECES_SIZE	; block's page after PIECES (m2.py FAST_TAIL: relocated with that class), cached
	else			; on the 68060 where the chip copy was not; the block mask cache (PMT) stays in the chip copies
PM		= FASTC_VSHADOW
	endc
PMCH		= FASTC_VSHADOW	; the chip copies' base (hal.s FAST_R3K saves PM_SIZE bytes from here)
PM_SIZE		= MAP_VSHADOW_SIZE+MAP_PIECES_SIZE
	ifne	FASTC_PIECES-FASTC_VSHADOW-MAP_VSHADOW_SIZE
	fail	"r_main.s: R3C needs the VSHADOW and PIECES chip copies side by side"
	endc
PM_MAGIC	= 0	; 2 l PM_MAGIC_V, ~PM_MAGIC_V: the state is valid
PM_NDEC		= 8	; w masks worked out in this snapshot (at most PM_DCAP)
PM_NPG		= 10	; w the set's pages (al_pmk)
PM_LIM		= 12	; w the set's first block index without a cache entry (al_pmk)
PM_MRG		= 14	; w the last full snapshot's banks with riders (al_r3j: 0 = no row to undo)
PM_BLK		= 16	; l the set's block table (al_pmk)
PM_RB		= 20	; w bit b: bank b's colours are PM_CW's row (riders' pens in it)
PM_MASK		= 24	; 48 w pen mask per slot (overflow snapshots: SPR pieces, FG/BG window cells; FG, SPR without pen 0)
PM_PMIN		= 120	; 48 w least conflict count against another on-screen slot
PM_KEY		= 216	; 48 l give-way key m0 << 10 | min(uses, 511) << 1 | holder; -1: not in the running
PM_RIDE		= 408	; 48 b bank + 1 a left-out slot is drawn in (rule 9), 0: none; $FF: gone (inside r_alloc)
PM_CDEF		= 456	; 16 w the bank's content mask (the holder's mask, the riders' pens)
PM_SRC		= 488	; 16 x 16 b the pen's rider + 1, 0: the holder's colour
PM_OSRC		= 744	; 16 x 16 b PM_SRC at the last row compare ($FE after al_r3i: every row differs)
PM_CW		= 1000	; 16 x 16 w the bank's colour words (the holder's, the riders' pens)
PM_TBUF		= 1512	; 128 + 8 b the unpacked block (gfx_unzx0 overshoots up to 4 bytes)
PM_INV		= 1648	; 256 w stored byte -> pen bits of its two pixels (stores.py: bits 7-6 plane 2 ... left pixel high)
PM_ORIDE	= 2160	; 48 b lv3: RIDE after the last snapshot above 16 (bank + 1, 0: none): the bank a rider keeps
PM_OOWN		= 2208	; 16 b lv3: AL_OWN then (holder + 1 per bank): a kept bank needs the same holder
PM_CODE		= 2224	; PM_CODESZ b R3c's routines (pal7: r3c_cbeg..r3c_cend, copied by al_r3k, run from chip RAM)
PM_CODESZ	= 1984	; lv3: 2048 - 64 (PM_ORIDE, PM_OOWN): PM_TAB and the block mask cache unchanged
	ifnd	R3C_HYST
R3C_HYST	= 2	; lv3: a rider keeps its bank while its conflicts <= the best fresh bank's + R3C_HYST (2: measured)
	endc
	ifnd	R3C_FAST		; lv5 (session 36): the held give-way result needs R3C_FAST: its state lies past the fast head; in the
	ifnd	R3G_EVERY		; chip-copy builds PM_CODESZ holds the routines (108 B to spare, too few for lever 5's code)
R3G_EVERY	= 1
	endc
	endc
	ifnd	R3G_EVERY		; lv5: al_r3g holds its last give-way result while the on-screen slot set stands (--define R3G_EVERY: off)
PM_G5		= PM_CODE	; 24 b in the fast page after the head (PM_CODE's room: unused, R3C_FAST runs the routines in place)
PM_G5N		= PM_G5		; l SN_INDEX + 1 of the last snapshot through al_r3g (a held result needs the very next one)
PM_G5S		= PM_G5+4	; 2 l its on-screen slot set (bit s = slot s; 0: none, al_r3i)
PM_G5W		= PM_G5+12	; 2 l its windows: BG x, y, FG x, y (the FG / BG masks' scroll: AL_WIN; AL_XWOFF: the snapshot's)
PM_G5C		= PM_G5+20	; w renders left with the held result (R3G_K - 1 after a full rule)
PM_G5F		= PM_G5+22	; b $FF: this snapshot holds the result, 0: works it out
PM_G5M		= PM_G5+23	; b $FF: it holds the FG / BG masks too (both windows stand), 0: works them out
	ifnd	R3G_K
R3G_K		= 8	; lv5: a give-way result serves at most R3G_K renders (1 full + R3G_K - 1 held)
	endc
	endc
PM_TAB		= PM_CODE+PM_CODESZ	; PM_NTAB w block key -> its pen mask, 0: not yet known
PMT		= PMCH+PM_TAB	; lv2: the block mask cache, in chip (PM_NTAB words: no fast room for 44.9 KB)
	ifd	R3C_FAST
	ifgt	PM_CODE-FASTT_PIECES
	fail	"r_main.s: R3C_FAST: PM's head is larger than the fast page after PIECES (m2.py FAST_TAIL)"
	endc
	endc
	ifnd	R3G_EVERY
	ifgt	PM_G5+24-FASTT_PIECES
	fail	"r_main.s: lv5: PM_G5 past the fast page after PIECES (m2.py FAST_TAIL)"
	endc
	endc
	ifd	R3C_FAST		; hw26 C1 (session 33 continued): the routines run in place in the resident part (fast
PMC		= r3c_cbeg		; RAM, cached on a 68020+) instead of a copy in chip RAM (uncached on the 68060: every
	else			; instruction fetch a chip bus access); PM's state and block mask cache stay in chip
PMC		= PM+PM_CODE	; the routines' head: signature, vector, entries
	endc
R3V_ZX0		= 4	; l gfx_unzx0 (resident: its run address, relocated in the copy al_r3k copies from)
R3V_PFD		= 8	; l MAP_PFDATA (a fast class)
R3E_G		= 12	; bra al_r3g (r_alloc's overflow path)
R3E_J		= 16	; bra al_r3j (r_alloc's .d9)
R3E_D		= 20	; bra al_r3d (r_pal's D6)
R3E_W		= 24	; bra al_r3w (r_pal2's source row)
R3C_SIG		= 'R3C1'	; at PMC: the routines are there
PM_NTAB		= (PM_SIZE-PM_TAB)/2
PM_DCAP		= 24	; masks worked out per snapshot (later new blocks count as all pens in that snapshot)
PM_MAGIC_V	= 'PMK1'
	endc
	ifd	R3C_FAST		; lv2: load.s's unit start and hal.s fast_mirror start R3c's state again here
	ifd	R3C
R3C_PMG		= PM+PM_MAGIC
	else
R3C_PMG		= FASTC_VSHADOW	; (no R3c: the chip copy, as before)
	endc
	endc
	cnop	0,4
; ============================================================================== r_init
; Boot, once, after unpacking: SR = $2700, DMAEN on.
r_init:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	ifd	C1_S4
	lea	r_c1f(pc),a0		; M7 C1 S4: a restart (the bench's next run, hal_restart) must not inherit a render
	sf	(a0)			; started at a chain's START or its parked planning: r_c1b would wait for an id
	lea	r_c1k(pc),a0		; that never comes, and no render would ever end (session 13, the default bench's
	sf	(a0)			; runs 3 and 4 at 0 renders)
	lea	r_c1q(pc),a0		; (session 14) r_c1d's predictions start again too
	move.l	#C1_Q1,(a0)+
	move.l	#CCK_FRAME,(a0)
	ifd	C1R
	lea	r_c1ri(pc),a0		; (C1R) the measuring block's next slot
	addq.w	#1,(a0)
	cmp.w	#C1R_NS-1,(a0)
	ble.s	.c1rk
	move.w	#C1R_NS-1,(a0)
.c1rk:
	endc
	endc
	ifd	C1M
	jsr	c1m_next		; C1M (hal.s, deferred 218's measuring build): the next run's slot
	endc
	lea	MAP_RSTATE,a0		; export, snapshot, stats, variables, ring
	move.w	#MAP_RSTATE_SIZE/4-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	lea	MAP_R_EXPORT,a0
	move.l	#EX_MAGIC_V,EX_MAGIC(a0)
	move.w	#EX_VERSION_V,EX_VERSION(a0)
	move.w	#ES_SIZE,EX_SLOTSIZE(a0)
	lea	EX_PAL2BANK(a0),a1	; pal2bank: identity, bank = palette & 15
	moveq	#PAL2BANK_SIZE-1,d0
	moveq	#0,d1
.p:	move.b	d1,(a1)+
	addq.b	#1,d1
	and.b	#15,d1
	dbf	d0,.p
	movem.l	a1-a2,-(sp)		; M3 S1: RV_P2BG = identity, nothing to export yet
	lea	EX_PAL2BANK(a0),a1
	lea	MAP_R_VARS+RV_P2BG,a2
	moveq	#PAL2BANK_SIZE/4-1,d0
.pg:	move.l	(a1)+,(a2)+
	dbf	d0,.pg
	lea	EX_PAL2BANK(a0),a1	; m3s1x: EX_P2BPREV = identity too
	lea	EX_P2BPREV(a0),a2
	moveq	#PAL2BANK_SIZE/4-1,d0
.pv:	move.l	(a1)+,(a2)+
	dbf	d0,.pv
	clr.l	MAP_R_VARS+RV_XP2B
	clr.w	MAP_R_VARS+RV_P2BN
	ifne	M3_ALLOC		; m3s1g G3: no allocator state without r_alloc
	lea	MAP_TINDEX+AL_BASE,a1	; M3 S1: allocator state = 0 (no bank held, homes = identity)
	move.w	#AL_SIZE/4-1,d0
.al:	clr.l	(a1)+
	dbf	d0,.al
	endc
	ifd	R3C
	ifd	R3C_FAST
	clr.l	PM+PM_MAGIC	; R3C_FAST: the routines stay; the state starts again
	else
	clr.l	PMC	; pal5 / pal7: R3c's routines are copied again at the first r_alloc, the state starts again
	endc
	endc
	ifeq	M3_DEBUGPAL		; M3 S3 (m3s3i2a): both buffers' colour words = 0 (black) until their first render
	lea	MAP_COP_PAL_A,a1
	move.w	#(MAP_COP_PAL_B_END-MAP_COP_PAL_A)/4-1,d0
.plc:	clr.l	(a1)+
	dbf	d0,.plc
	lea	MAP_COP_PAL_A,a1		; m3s3i3: the lists' instructions (colour words 0)
	bsr	r_plinit
	lea	MAP_COP_PAL_B,a1
	bsr	r_plinit
	lea	MAP_PFDATA+PFD_PDM,a1		; m3s3i2b: the first render of each buffer converts all; no block holds a slot's colours
	moveq	#-1,d0
	move.l	d0,(a1)+
	moveq	#(2*16+16+4)/4-1,d0	; m3s3i3: + PFD_PRG, PFD_PJE
.pcv:	clr.l	(a1)+
	dbf	d0,.pcv
	endc
	movem.l	(sp)+,a1-a2
	move.l	#MAP_R_STATS,EX_STATS(a0)
	move.l	#MAP_PIECE_MAX,EX_PIECEMAX(a0)
	move.l	#MAP_COP_LIST_A,EX_CUR+ES_LIST(a0)	; list A is shown first
	lea	MAP_R_STATS,a0
	move.l	#MAP_R_LOG,RT_LOG(a0)
	move.l	#MAP_RLOG_N,RT_LOGN(a0)
	move.l	#RL_SIZE,RT_LOGSIZE(a0)
	lea	STATUS,a4
	lea	ST_RSTART(a4),a0	; +$E0-$FC
	moveq	#8-1,d0
.s:	clr.l	(a0)+
	dbf	d0,.s
	move.l	#ST_VERSION_M2,ST_VERSION(a4)
	move.l	#MAP_R_EXPORT,ST_EXPORT(a4)
	ifnd	FASTPROF
	clr.l	ST_ZERO14(a4)
	endc				; fast profile: ST_FBASE (hal.s)
	lea	MAP_R_VARS,a5
	moveq	#RMODE_SEQ,d0
	ifne	R_OVERLAP
	moveq	#RMODE_OVERLAP,d0
	endc
	move.w	d0,RV_MODE(a5)
	move.w	#BUF_A,RV_SHOWN(a5)
	move.l	ST_FRAMES(a4),RV_FREEF(a5)
	moveq	#BQ_CHAIN,d0
	ifne	R_DIRECT
	moveq	#BQ_DIRECT,d0
	endc
	bsr	bq_init
	tst.w	d0
	bne.s	.ch
	or.w	#RMODE_DIRECT,RV_MODE(a5)
	clr.w	RV_OVL(a5)
.ch:	moveq	#0,d0
	move.w	RV_MODE(a5),d0
	move.l	d0,ST_RMODE(a4)
	ifne	R_EP
	tst.b	d0			; chain mode (RMODE_DIRECT clear): the chain's end raises the
	bmi.s	.nwk			; wake-up bit (bq_end appends this instruction)
	move.l	#(INTREQ<<16)|R_WAKE_SET,R_WAKE_INS
.nwk:
	endc
	bsr	gfx_init
	bsr	pf_init
	bsr	spr_init
	lea	MAP_COP_IDLE,a0		; idle block: COP2LC = itself, wait forever
	CMOVE	COP2LC+2,MAP_COP_IDLE&$ffff,a0
	move.l	#COP_END,(a0)+
	moveq	#BUF_A,d0
	bsr	r_list
	moveq	#BUF_B,d0
	bsr	r_list
	move.w	#$0002,COPCON(a6)	; CDANG: copper writes to the blitter registers (once)
	move.l	#MAP_COP_IDLE,COP2LC(a6)
	move.l	#MAP_COP_LIST_A,COP1LC(a6)
	move.w	d0,COPJMP1(a6)
	move.w	#DMAF_SETCLR|DMAF_DMAEN|DMAF_COPEN|DMAF_BPLEN|DMAF_BLTEN,DMACON(a6)	; M2: BLTEN on from here
	ifne	R_OVERLAP
	move.b	#$7f,CIAB_ICR		; CIA-B: only timer A interrupts (the deadline)
	tst.b	CIAB_ICR
	move.b	#$08,CIAB_CRA		; timer A stopped, one-shot
	move.b	#$81,CIAB_ICR
	move.w	#$2000,INTREQ(a6)
	move.w	#$2000,INTREQ(a6)
	move.w	#$a000,INTENA(a6)	; EXTER (level 6)
	endc
	ifne	SND
	ifeq	R_OVERLAP
	move.b	#$7f,CIAB_ICR		; CIA-B: no other source
	tst.b	CIAB_ICR
	endc
	move.b	#$00,CIAB_CRB		; M5: timer B stopped, continuous, counts the E clock
	move.b	#SND_TB&$ff,CIAB_TBLO
	move.b	#SND_TB>>8,CIAB_TBHI
	move.b	#$11,CIAB_CRB		; force load, continuous, start: the sound tick (snd.s)
	move.b	#$82,CIAB_ICR		; timer B interrupts
	ifeq	R_OVERLAP
	move.w	#$2000,INTREQ(a6)
	move.w	#$a000,INTENA(a6)	; EXTER (level 6)
	endc
	endc
	ifne	R_EP
	move.w	#R_WAKE_CLR,INTREQ(a6)
	ifd	hal_soft
	move.w	#$8000|R_WAKE_CLR,INTENA(a6)	; hal.s: level 1, hal_soft -> r_wake
	endc
	endc
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ============================================================================== r_list
; Display list of buffer d0.w (section 5): MOVE DMACON, data 0 (clears nothing: M1 below; it
; cleared BLTEN until 2026-11-24, docs/perf4.md 11.9); MOVE INTREQ = the shown-buffer bit
; (second instruction: R9); pf_header; MOVE COPJMP2.
r_list:
	movem.l	d0-d1/a0-a1,-(sp)
	move.w	d0,d1
	bsr	pf_view
	move.l	a0,a1			; a1 = the buffer's view
	lea	MAP_COP_LIST_A,a0
	move.l	#(INTREQ<<16)|R_SHOWN_CLR,d0
	tst.w	d1
	beq.s	.a
	lea	MAP_COP_LIST_B,a0
	move.l	#(INTREQ<<16)|R_SHOWN_SET,d0
.a:	CMOVE	DMACON,0,a0		; M1: BLTEN is never cleared (a clear while a chain's blit
	move.l	d0,(a0)+		; runs corrupts blits on the TF1260); the move keeps its place
	bsr	pf_header
	ifeq	M3_DEBUGPAL
	bsr	r_ljmp			; M3 S3 (m3s3i3): the jump into the buffer's palette list (d1 = buffer)
	endc
	CMOVE	COPJMP2,0,a0		; into the chain at COP2LC
	movem.l	(sp)+,d0-d1/a0-a1
	rts

; ============================================================================== r_vertb
; Every VERTB, after the game's body (SR = $2300).
r_vertb:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	lea	STATUS,a4
	lea	MAP_R_VARS,a5
	ifd	hal_calib
	tst.b	hal_calib		; boot calibration: the renderer does not run
	bne	.x
	endc
	ifd	CEIL_WT
	move.l	hal_irq_t0(pc),d0	; the wait W: an open interval ends at this handler's entry
	bsr	r_wtcl
	endc
	bsr	r_bltacct		; the blitter phase of the frame that ended
	; overlap: the frame ended, the deadline is off (a tick still running was overlapped:
	; r_tickend counts it as an overrun when it ends)
	tst.w	RV_OVL(a5)
	beq.s	.no
	bsr	r_ovl_stop
.no:
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; early planning: the render that waits for its swap; committed
	beq.s	.nw			; here whatever the next one's planning does (running on the
	bsr	r_wswap			; main thread, suspended or complete)
.nw:
	endc
	tst.w	RV_SUSP(a5)
	bne	.susp			; a planning is suspended: the tick it yielded to runs
	tst.w	RV_PLAN(a5)
	bne	.x			; r_tickend is planning (main thread): nothing else now
	ifd	hal_idle
	tst.b	hal_idle		; RV_BUSYVB: bodies in a row that found the main loop busy
	beq.s	.bz
	clr.w	RV_BUSYVB(a5)
	bra.s	.bc
.bz:	addq.w	#1,RV_BUSYVB(a5)
.bc:
	endc
	; the shown buffer, read late in the VERTB path (after the body)
	moveq	#BUF_A,d1
	btst	#R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a6)
	beq.s	.sa
	moveq	#BUF_B,d1
.sa:	cmp.w	#RS_RUN,RV_STATE(a5)
	bne.s	.free
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; planned early and the previous swap still due: its chain
	bne	.lt			; has not started
	endc
	bsr	r_chkdone
	cmp.w	RV_PBUF(a5),d1
	bne.s	.old
	tst.w	RV_DONE(a5)
	bne.s	.cm
	addq.l	#1,RV_ANOM(a5)		; the bit flipped without the done id: wait
	bra.s	.poll
.cm:	bsr	r_commit
	bra.s	.free
.old:	; the done id is there but the bit still shows the old buffer: the chain's COP1LC move
	; did not run before this frame's line 0. If the id was written before that line 0, the
	; swap was due at this vblank and missed its deadline (line 312, hpos $DC): it lands next
	; frame (RT_LATESEEN). Written before line 0 = seen in an earlier frame (RV_DONEF, the
	; frame of r_chkdone's read), or (M2_STRIPE builds) read here while the copper is still in
	; this frame's display header, before line R_HDR_WAIT: no blit is issued between line 0
	; and the list's COPJMP2. Otherwise the chain may have ended in this frame (BLTEN stays on
	; since 2026-11-24, docs/perf4.md 11.9: a chain in progress runs on from the list's
	; COPJMP2, and r_vertb comes after the game's body, or again later in the frame in replay
	; builds): the swap is due at the next vblank, and the next frame's test counts it if it
	; does not come. (Without the header WAIT a late swap whose id is first read in the frame
	; of its COP1LC move cannot be told from that and is not counted.)
	tst.w	RV_DONE(a5)
	beq.s	.poll
	tst.w	RV_LATE(a5)
	bne.s	.poll
	move.l	ST_FRAMES(a4),d0
	cmp.l	RV_DONEF(a5),d0
	bhi.s	.late
	ifne	R_HDR_WAIT
	BEAM_LINE d0,d2,a6
	cmp.w	#R_HDR_WAIT,d0
	blo.s	.late
	endc
	bra.s	.poll
.late:	move.w	#1,RV_LATE(a5)
	ifd	BN_DUMP
	bsr	bn_rgl1			; bench dump disk K4: the render history's late-swap flag
	endc
	addq.l	#1,MAP_R_STATS+RT_LATESEEN
.poll:	bsr	bq_poll			; segments: the next round when the last one parked
	tst.l	d0
	beq.s	.lt
	move.w	#1,RV_STRB(a5)
	bra.s	.lt
.free:	; free: fallback snapshot when no tick end came for a whole frame; with the main loop
	; busy only in a long tick (R_LONGTICK), never inside the arcade's own short overruns
	tst.w	RV_TESEEN(a5)
	bne.s	.lt
	move.l	ST_FRAMES(a4),d0
	cmp.l	RV_FREEF(a5),d0
	bls.s	.lt
	ifd	hal_idle
	tst.b	hal_idle
	bne.s	.fb
	cmp.w	#R_LONGTICK,RV_BUSYVB(a5)
	blo.s	.lt
.fb:
	endc
	ifd	R_SCUT
	bsr	r_vcut			; the running tick switches the scene: no fallback snapshot
	bne.s	.lt
	endc
	moveq	#SNS_VERTB,d0
	bsr	r_render
.lt:	; long ticks: main loop still busy at the R_LONGTICK-th body in a row -> start a round
	moveq	#0,d2			; d2 = 1: the round starts at the end of this handler
	ifd	hal_idle
	tst.b	hal_idle
	beq.s	.busy
	ifne	R_OVERLAP
	cmp.w	#RMODE_OVERLAP,RV_MODE(a5)	; overlap mode: a new tick starts after this
	bne.s	.on
	bsr	r_ovl_start		; handler; d2 = 1 if the blitter overlaps it
	ifd	BN_DUMP
	bsr	bn_rgo			; bench dump disk K4: the render history's overlap flag (keeps d0, CCR)
	endc
	move.l	d0,d2
	endc
	bra.s	.on
.busy:	cmp.w	#R_LONGTICK,RV_BUSYVB(a5)
	blo.s	.on
	addq.l	#1,MAP_R_STATS+RT_LONGTICK
	moveq	#1,d2
	else
	moveq	#1,d2			; no HAL (standalone tests): no tick end starts the chain (T6)
	endc
.on:	tst.l	d2
	beq.s	.x
	btst	#5,INTREQR+1(a6)	; VERTB pending: this call ran past the frame end (a planning in
	bne.s	.x			; here ended just before line 0). As r_go: the pending VERTB's call
					; starts the round, so r_strobe never holds a VERTB while it waits
					; for R_STROBE_LINE (M2_STRIPE: the stripe came after the header's
					; restore at line 50 and the border stayed lit for the frame)
	bsr	r_strobe		; a ready round starts now (line >= R_STROBE_LINE)
	bne.s	.x			; NE: a VERTB came after the test (round kept), or RV_WAIT
	bsr	r_blten
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts
.susp:	; the tick the planning yielded to is still busy at the R_LONGTICK-th body in a row (a
	; long tick: a scripted wait, no tick end soon): complete the planning here, as a fallback
	; render would run (interrupts enabled: a VERTB meanwhile nests on it), then start its
	; chain (the long-tick rule). Earlier, the tick may be one of the arcade's short overruns
	; (CPU-bound): the planning waits for its tick end.
	ifd	hal_idle
	tst.b	hal_idle
	beq.s	.sb
	clr.w	RV_BUSYVB(a5)
	bra.s	.x
.sb:	addq.w	#1,RV_BUSYVB(a5)
	cmp.w	#R_LONGTICK,RV_BUSYVB(a5)
	blo.s	.x
	moveq	#1,d0
	bsr	r_resume		; returns when the planning completed
	addq.l	#1,RV_RESVB(a5)
	addq.l	#1,MAP_R_STATS+RT_LONGTICK
	moveq	#1,d2
	bra.s	.on
	else
	bra.s	.x
	endc

; ============================================================================== r_halt
; The harness halt point (hal.s, before the body of the halted vbl): commit now if the pending
; render's swap landed at this vblank, so that the dump's export matches the frame the copper
; shows while the HAL is halted (the commit would otherwise wait for r_vertb after the body).
; Commit only; the next r_vertb does the rest. SR = $2300.
r_halt:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	lea	STATUS,a4
	lea	MAP_R_VARS,a5
	ifd	hal_calib
	tst.b	hal_calib
	bne.s	.x
	endc
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; early planning: only the waiting render can have come on
	beq.s	.nw			; screen (the next one may be in planning: RV_PLAN, RV_SUSP)
	moveq	#BUF_A,d1
	btst	#R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a6)
	beq.s	.wa
	moveq	#BUF_B,d1
.wa:	cmp.w	RV_WBUF(a5),d1
	bne.s	.x
	bsr	r_bltacct		; its last blitter frame, before the commit
	bsr	r_wswap
	bra.s	.x
.nw:
	endc
	tst.w	RV_PLAN(a5)
	bne.s	.x
	cmp.w	#RS_RUN,RV_STATE(a5)
	bne.s	.x
	moveq	#BUF_A,d1
	btst	#R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a6)
	beq.s	.sa
	moveq	#BUF_B,d1
.sa:	cmp.w	RV_PBUF(a5),d1
	bne.s	.x
	bsr	r_chkdone
	tst.w	RV_DONE(a5)
	beq.s	.x
	bsr	r_commit
	addq.l	#1,RV_FREEF(a5)		; the resume after the halt counts one more frame
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ============================================================================== r_tickend
; hal_tick_end, after the tick record and the flag store, before the STOP wait. Entered with
; VERTB masked (SR = $2300): the snapshot reads the game state first; the planning then runs
; with interrupts enabled. A suspended planning is resumed here first (it may be suspended
; again); a new render starts only when the renderer is free.
r_tickend:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	lea	STATUS,a4
	lea	MAP_R_VARS,a5
	ifd	hal_calib
	tst.b	hal_calib
	bne	.x
	endc
	addq.w	#1,RV_TESEEN(a5)
	ifd	C1_S4
	ifd	C1_SLACK
	bsr	r_c1v			; C1 S4's sub-switch: the longest recent tick
	endc
	endc
	ifd	R_SCUT
	lea	r_s170(pc),a0		; r_vcut: the scene phase at this tick end, no skips yet
	move.w	MAP_GAME_WRAM+$170,(a0)+
	clr.w	(a0)			; (r_vcnt)
	endc
	ifne	R_EP
	move.l	ST_VBL(a4),RV_TEVBL(a5)	; (r_early: has a body run since this tick end?)
	endc
	tst.l	RV_OVLF(a5)		; overlap: an overlapped tick that ends in a later frame than
	beq.s	.nof			; its overlap started is an overrun (RT_OVERRUN; in replay
	move.l	ST_FRAMES(a4),d0	; builds r_vertb does not run while the Amiga tick overruns)
	cmp.l	RV_OVLF(a5),d0
	bls.s	.nor
	addq.l	#1,MAP_R_STATS+RT_OVERRUN
.nor:	clr.l	RV_OVLF(a5)
.nof:	tst.w	RV_OVL(a5)		; overlap: the tick ended; the deadline is off
	beq.s	.nov
	bsr	r_ovl_stop
.nov:	bsr	r_ovl_hist		; overlap: its unloaded busy time, for the prediction
	tst.w	RV_SUSP(a5)
	beq.s	.ns
	moveq	#0,d0			; the suspended planning continues (interrupts enabled; it
	bsr	r_resume		; may be suspended again at the next release)
	bra.s	.go
.ns:	cmp.w	#RS_RUN,RV_STATE(a5)
	bne.s	.free
	bsr	r_chkdone
	bsr	bq_poll
	tst.l	d0
	beq.s	.go
	move.w	#1,RV_STRB(a5)
	bra.s	.go
.free:
	ifd	R_SCUT
	bsr	r_scut			; a scene cut: no snapshot (the shown frame stays up, the
	bne.s	.go			; next tick end takes the state after the cut)
	endc
	moveq	#SNS_TICKEND,d0
	bsr	r_render
.go:	bsr	r_go			; start a ready round, the blitter phase starts
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

	ifd	R_SCUT
; r_scut (s12x5, a4 = STATUS): out d0.l = 1, Z = 0: a scene cut. The scroll the next body will
; write (globals, r_render's tick-end conversion) is more than R_SCUTMAX px off on some axis
; from the registers (MAP_ARC_SCROLL, the VERTB conversion): the game changed the scroll in a
; tick before its VRAM / sprites (2P results -> map: FG Y cleared at $0004F2, VRAM one tick
; later), a snapshot now would pair them. At most R_SCUTN ticks in a row.
r_scut:	movem.l	d1-d2/a0-a2,-(sp)
	lea	MAP_GAME_WRAM,a0
	lea	MAP_ARC_SCROLL,a1
	lea	.tab(pc),a2
	moveq	#3,d2
.ax:	move.w	(a2)+,d0
	move.w	(a0,d0.w),d0
	move.w	(a2)+,d1
	sub.w	(a1,d1.w),d0
	sub.w	(a2)+,d0
	and.w	#511,d0
	cmp.w	#R_SCUTMAX,d0
	bls.s	.nx
	cmp.w	#512-R_SCUTMAX,d0
	blo.s	.cut
.nx:	dbf	d2,.ax
.no:	moveq	#0,d0
	bra.s	.x
.cut:	move.l	ST_TICKS(a4),d1
	move.l	d1,d0
	sub.l	r_scut1(pc),d0
	move.l	d1,r_scut1
	subq.l	#1,d0
	bls.s	.run			; same or next tick: the run goes on
	move.l	d1,r_scut0
.run:	sub.l	r_scut0(pc),d1
	cmp.l	#R_SCUTN,d1
	bhs.s	.no
	ifne	R_SCUTREC
	lea	MAP_R_SNAP,a2
	addq.b	#1,R_SNDG+7(a2)
	move.w	ST_FRAMES+2(a4),R_SNDG+8(a2)
	move.w	MAP_GAME_WRAM+$170,R_SNDG+10(a2)
	endc
	moveq	#1,d0
.x:	movem.l	(sp)+,d1-d2/a0-a2	; (keeps the CCR of the moveq)
	rts
.tab:	dc.w	R_G_BGX,4,7,R_G_BGY,6,12,R_G_FGX,0,3,R_G_FGY,2,12	; global, register, offset
r_scut0:	dc.l	0			; first tick of the current run of cuts
r_scut1:	dc.l	-2			; last cut tick

; r_vcut (deferred 186, a4 = STATUS, r_vertb's fallback): out d0.l = 1, Z = 0: no snapshot.
; The game's $170 (scene phase) differs from its value at the last tick end: the running long
; tick switches the scene, its VRAM and scroll are not paired yet (2P bonus start: the new VRAM
; with the scroll zeroed = the 1P tester's FG (0, 504)). At most R_SCUTV VERTBs per tick.
; PC-relative only (the fast profile's relocation table is full).
r_vcut:	move.l	a0,-(sp)
	lea	r_vcnt(pc),a0
	cmp.w	#R_SCUTV,(a0)
	bhs.s	.no			; the cap: snapshot anyway
	move.w	MAP_GAME_WRAM+$170,d0
	cmp.w	r_s170(pc),d0
	beq.s	.no
	addq.w	#1,(a0)		; one more skip
	moveq	#1,d0
	bra.s	.x
.no:	moveq	#0,d0
.x:	move.l	(sp)+,a0		; (keeps the CCR of the moveq)
	rts
r_s170:	dc.w	0			; the game's $170 at the last tick end
r_vcnt:	dc.w	0			; r_vcut skips since then
	endc

; ============================================================================== r_now
; out d0.l = timestamp in CCK (frames x 71,051 + line x 227 + hpos); call with SR >= $2300
r_now:
	ifd	hal_now
	movem.l	d1-d2/a0,-(sp)
	lea	CUSTOM,a0
	bsr	hal_now
	movem.l	(sp)+,d1-d2/a0
	rts
	else
	movem.l	d1-d2/a0,-(sp)
	lea	CUSTOM,a0
.rd:	move.l	VPOSR(a0),d0
	move.l	VPOSR(a0),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0
	bne.s	.rd
	moveq	#0,d2
	move.b	d1,d2			; hpos
	lsr.l	#8,d1
	and.l	#$1ff,d1		; line
	move.l	STATUS+ST_FRAMES,d0
	btst	#5,INTREQR+1(a0)	; a VERTB not yet counted?
	beq.s	.np
	cmp.w	#156,d1
	bhs.s	.np
	addq.l	#1,d0
.np:	mulu.l	#CCK_FRAME,d0
	mulu.w	#CCK_LINE,d1
	add.l	d1,d0
	add.l	d2,d0
	movem.l	(sp)+,d1-d2/a0
	rts
	endc

	ifne	R_PHASES
; ============================================================================== phase clock
; R_PHASES = 1. r_ph_start restarts the clock. r_ph_mark (d0.w = an RL_PH* offset, a5 = vars)
; stores the time since the last mark in that field of the planned render's record (RV_PLOG),
; with bit 31 set if a logic tick ended meanwhile; RL_PHTAIL is a word (at most $7fff, the
; flag in bit 15). All registers are kept.
r_ph_now:				; d0 = r_now minus the VERTB handlers so far, VERTB masked meanwhile
	move.w	sr,-(sp)
	ori.w	#$0300,sr
	bsr	r_now
	sub.l	STATUS+R_ST_HALSUM,d0
	move.w	(sp)+,sr
	rts
r_ph_start:
	move.l	d0,-(sp)
	bsr	r_ph_now
	move.l	d0,r_ph_ts
	move.l	STATUS+ST_TICKS,r_ph_ts+4
	move.l	(sp)+,d0
	rts
r_ph_mark:
	movem.l	d1-d2/a0,-(sp)
	move.w	d0,d2
	bsr	r_ph_now
	move.l	d0,d1
	sub.l	r_ph_ts,d0
	bpl.s	.p
	moveq	#0,d0
.p:	move.l	d1,r_ph_ts
	move.l	RV_PLOG(a5),a0
	cmp.w	#RL_PHTAIL,d2
	bne.s	.t
	cmp.l	#$7fff,d0
	bls.s	.t
	move.l	#$7fff,d0
.t:	move.l	STATUS+ST_TICKS,d1
	cmp.l	r_ph_ts+4,d1
	beq.s	.w
	move.l	d1,r_ph_ts+4
	bset	#31,d0
.w:	cmp.w	#RL_PHTAIL,d2
	bne.s	.l
	tst.l	d0
	bpl.s	.s
	or.w	#$8000,d0
.s:	move.w	d0,(a0,d2.w)
	bra.s	.x
.l:	move.l	d0,(a0,d2.w)
.x:	movem.l	(sp)+,d1-d2/a0
	rts
	cnop	0,4
r_ph_ts:	dc.l	0,0			; the clock and ST_TICKS at the last mark
	endc

; ============================================================================== r_cpu
; out d0.l = the render's CPU clock (m2api.i): RV_FEACC + (r_now - RV_TS), i.e. r_now without
; the suspended segments. r_render clears RV_FEACC and sets RV_TS at its start, r_yield adds a
; segment to RV_FEACC, r_resume sets RV_TS again, so the clock runs only while the render's
; snapshot or planning runs (nested interrupts included). Call with SR >= $2300: no VERTB (and
; so no r_yield or r_resume) between the reads. T6, on T3's request: the modules' RL_DECCCK and
; RL_CELLCCK used r_now, so an interval that spanned a suspension counted the tick that ran.
r_cpu:
	bsr	r_now
	move.l	a0,-(sp)
	lea	MAP_R_VARS,a0
	sub.l	RV_TS(a0),d0
	add.l	RV_FEACC(a0),d0
	move.l	(sp)+,a0
	rts

; ============================================================================== r_render
; Snapshot (d0.w = SNS_TICKEND / SNS_VERTB) and render it into the buffer not on screen:
; the render order of section 8.3, then the chain is ended and submitted (r_strobe starts
; it). a4 = STATUS, a5 = vars, a6 = CUSTOM. Called from r_tickend (SR $2300 at entry) or
; r_vertb (inside the VERTB handler).
r_render:
	ifd	BN_FORCE
	move.l	d6,-(sp)		; bench forced schedule (debug, bench.s bn_fchk): this
	bsr	r_target		; render waits for its tag (the renderer stays free)
	bsr	bn_fchk
	movem.l	(sp)+,d6
	beq.s	.fgo
	rts
.fgo:
	endc
	ifd	BN_DUMP
	move.l	d0,-(sp)		; bench dump disk (debug, bench.s bn_bbc): BBUSY and beam
	moveq	#1,d0			; at the planning's start
	bsr	bn_bbc
	move.l	(sp)+,d0
	endc
	ifd	BN_WTEST
	bsr	bn_wtst			; bench K4 TEST build (bench.s): no render start in run 4 from a tag on
	beq.s	.wgo
	rts
.wgo:
	endc
	ifd	CEIL
	cmp.b	#1,MS_BLK+MS_ECEIL	; c7b1 O3 LOGIC (docs/m7-ceiling.md 2): no render started, the
	bne.s	.cgo			; renderer stays free (ticks, VERTB body, timer B run as before)
	rts
.cgo:
	endc
	movem.l	d0-d7/a0-a3,-(sp)
	move.w	d0,d5			; d5 = source
	; the render (snapshot and planning) runs on the renderer's own stack (R_STACK_TOP), so
	; the depth of T1's, T3's and the blit queue's code, and a VERTB nested on it, never touch
	; the game's stack window. RV_MSP: the context it returns to (r_resume replaces it).
	move.l	sp,RV_MSP(a5)
	lea	R_STACK_TOP,sp
	bsr	r_now
	move.l	d0,RV_T0(a5)
	move.l	d0,RV_TS(a5)
	clr.l	RV_FEACC(a5)
	bsr	r_target		; d6 = target buffer
	lea	MAP_R_SNAP,a0
	move.l	RV_SNAPN(a5),d0
	move.l	d0,SN_INDEX(a0)
	addq.l	#1,d0
	move.l	d0,RV_SNAPN(a5)
	tst.w	d0
	bne.s	.id
	moveq	#127,d0			; r_done id: never 0; here 127: not its neighbours' ids ($FFFF, 1)
.id:	move.w	d0,RV_PID(a5)
	moveq	#0,d2
	move.w	RV_SET(a5),d2		; set = snapshot number mod 3
	move.w	d2,SN_LIST(a0)
	movem.l	d0/a1-a2,-(sp)		; M3 S1: the set's own pal2bank (cur and prev keep theirs)
	move.w	d2,d0
	mulu.w	#PAL2BANK_SIZE,d0
	lea	RV_P2BS(a5),a1
	add.l	d0,a1
	move.l	a1,SN_P2B(a0)
	ifne	M3_P2BPERM
	ifne	M3_ALLOC
	fail	"r_main.s: M3_P2BPERM needs M3_ALLOC = 0"
	endc
	subq.w	#1,RV_P2BN(a5)		; test: every M3_P2BPERM snapshots rotate the sprite row by one
	bpl.s	.p2n
	move.w	#M3_P2BPERM-1,RV_P2BN(a5)
	lea	RV_P2BG+16*PAL_SPR(a5),a2
	move.b	(a2),d0
	rept	15
	move.b	1(a2),(a2)+
	endr
	move.b	d0,(a2)
.p2n:
	endc
	ifeq	M3_ALLOC		; with r_alloc: it writes the table before pf_snap reads it
	lea	RV_P2BG(a5),a2		; source: the global table (identity unless M3_P2BPERM)
	moveq	#PAL2BANK_SIZE/4-1,d0
.p2c:	move.l	(a2)+,(a1)+
	dbf	d0,.p2c
	endc
	movem.l	(sp)+,d0/a1-a2
	move.w	d2,d3
	addq.w	#1,d3
	cmp.w	#MAP_PIECE_LISTS,d3
	blo.s	.ns
	moveq	#0,d3
.ns:	move.w	d3,RV_SET(a5)
	mulu.w	#MAP_PIECES_1-MAP_PIECES_0,d2
	add.l	#MAP_PIECES_0,d2
	move.l	d2,SN_PIECES(a0)
	move.l	ST_VBL(a4),d7		; d7 = tag
	move.l	d7,SN_TAG(a0)
	move.l	ST_TICKS(a4),SN_TICK(a0)
	move.w	d5,SN_SRC(a0)
	move.l	ST_FRAMES(a4),SN_FRAME(a0)
	ifd	R_SCUTREC
	ifne	R_SCUTREC
	clr.b	R_SNDG(a0)		; s12x5 diagnostic (s12x/r.py's record): b 0, b hal_idle,
	move.b	hal_idle,R_SNDG+1(a0)	; w $170, w $1A2, b $1D5; r_scut: +7 b cuts, +8 w frame,
	move.w	MAP_GAME_WRAM+$170,R_SNDG+2(a0)	; +10 w $170 at the last cut
	move.w	MAP_GAME_WRAM+$1a2,R_SNDG+4(a0)
	move.b	MAP_GAME_WRAM+$1d5,R_SNDG+6(a0)
	endc
	endc
	clr.w	SN_NPIECES(a0)
	clr.w	SN_FLAGS(a0)
	clr.l	SN_FGVRAM(a0)
	clr.l	SN_BGVRAM(a0)
	tst.w	d5
	bne.s	.vb
	; tick end: the scroll the next body will write, from the game's globals
	lea	MAP_GAME_WRAM,a1
	move.w	R_G_BGX(a1),d2
	and.w	#511,d2
	move.w	d2,SN_BGX(a0)
	move.w	R_G_BGY(a1),d2
	subq.w	#8,d2
	and.w	#511,d2
	move.w	d2,SN_BGY(a0)
	move.w	R_G_FGX(a1),d2
	and.w	#511,d2
	move.w	d2,SN_FGX(a0)
	move.w	R_G_FGY(a1),d2
	subq.w	#8,d2
	and.w	#511,d2
	move.w	d2,SN_FGY(a0)
	bra.s	.sc
.vb:	lea	MAP_ARC_SCROLL,a1	; VERTB: the registers, MAME's latch offsets, one X
	move.w	4(a1),d2
	addq.w	#7,d2
	and.w	#511,d2
	move.w	d2,SN_BGX(a0)
	move.w	6(a1),d2
	addq.w	#4,d2
	and.w	#511,d2
	move.w	d2,SN_BGY(a0)
	move.w	(a1),d2
	addq.w	#3,d2
	and.w	#511,d2
	move.w	d2,SN_FGX(a0)
	move.w	2(a1),d2
	addq.w	#4,d2
	and.w	#511,d2
	move.w	d2,SN_FGY(a0)
.sc:	lea	MAP_R_STATS,a2		; ring record of this render
	move.l	RT_LOGCOUNT(a2),d2
	and.l	#MAP_RLOG_N-1,d2
	mulu.w	#RL_SIZE,d2
	add.l	#MAP_R_LOG,d2
	move.l	d2,a3			; a3 = record
	moveq	#RL_SIZE/4-1,d3
.cr:	clr.l	(a3)+
	dbf	d3,.cr
	move.l	d2,a3
	addq.l	#1,RT_LOGCOUNT(a2)
	tst.w	d5
	beq.s	.te
	addq.l	#1,RT_SNAPVB(a2)
	bra.s	.lg
.te:	addq.l	#1,RT_SNAPTE(a2)
.lg:	move.l	a3,SN_LOG(a0)
	move.l	a3,RT_CURLOG(a2)
	move.l	a3,RV_PLOG(a5)
	move.l	d7,RL_TAG(a3)
	move.l	SN_TICK(a0),RL_TICK(a3)
	move.l	SN_FRAME(a0),RL_FSNAP(a3)
	move.w	d5,RL_SRC(a3)
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; early: told apart in the record only (the snapshot and
	beq.s	.ne			; the export keep SNS_TICKEND)
	move.w	#SNS_EARLY,RL_SRC(a3)
.ne:
	endc
	move.w	d6,RL_BUF(a3)
	addq.l	#1,ST_RSTART(a4)
	ifd	C1RP
	bsr	r_c1x0			; (C1RP, session 17's R0) the snapshot's parts: the head ends here (from RV_T0)
	endc
	R_PH0
	bsr	spr_snap
	R_PH	RL_PHSSNAP
	ifd	C1RP
	move.l	d0,-(sp)	; (C1RP, r_c1xs) part 1 = spr_snap
	moveq	#1,d0
	bsr	r_c1xs
	move.l	(sp)+,d0
	endc
	ifne	M3_ALLOC
	bsr	r_alloc			; M3 S1: this snapshot's pal2bank (pf_snap's .f5 compares it)
	endc
	ifd	C1RP
	move.l	d0,-(sp)	; (C1RP, r_c1xs) part 2 = r_alloc
	moveq	#2,d0
	bsr	r_c1xs
	move.l	(sp)+,d0
	endc
	ifeq	M3_DEBUGPAL
	ifeq	M3_ALLOC
	fail	"r_main.s: M3_DEBUGPAL = 0 needs M3_ALLOC = 1 (r_pal converts the palettes that hold a bank)"
	endc
	bsr	r_pal			; M3 S3: this snapshot's colours for the target buffer (ARC_PALETTE as of now)
	endc
	ifd	C1RP
	move.l	d0,-(sp)	; (C1RP, r_c1xs) part 3 = r_pal (with C1_S2: the compare; the conversion is r_pal2)
	moveq	#3,d0
	bsr	r_c1xs
	move.l	(sp)+,d0
	endc
	bsr	pf_snap
	ifd	C1RP
	move.l	d0,-(sp)	; (C1RP, r_c1xs) part 5 = pf_snap's rest (part 4, its copies: pf.s)
	moveq	#5,d0
	bsr	r_c1xs
	move.l	(sp)+,d0
	endc
	R_PH	RL_PHPSNAP
	move.w	SN_NPIECES(a0),RL_NPIECES(a3)
	move.w	SN_FLAGS(a0),RL_FLAGS(a3)
	btst	#1,SN_FLAGS+1(a0)	; SNF_MODEMISS
	beq.s	.nm
	addq.l	#1,ST_RMISS(a4)
	addq.l	#1,RT_MODEMISS(a2)
.nm:	; planning: from the tick end with interrupts enabled (a VERTB meanwhile only does its
	; bookkeeping, RV_PLAN; one that releases the next tick suspends it, RV_PACT). From VERTB
	; (fallback) in the handler: with interrupts enabled too when the main loop is busy (a
	; long tick), so a VERTB meanwhile is taken on time (it nests here and its body runs
	; inside the tick, as it would); VERTB masked when the main loop waits (a nested body
	; would then run before the released tick)
	tst.w	d5
	beq.s	.tp
	ifd	hal_idle
	tst.b	hal_idle
	bne.s	.pl
	endc
	; (no HAL - the standalone tests, src/test/m2test.s - plan with interrupts enabled too, as
	; in a long tick: their next state is written by a level-1 tick that may then run during
	; the planning, which reads only the snapshot. T6: VERTB masked for a whole planning made
	; their next VERTB late. Game builds define hal_idle, so they assemble as before.)
	move.w	#1,RV_PLAN(a5)
	move.w	sr,-(sp)
	and.w	#$f8ff,sr
	bsr	r_plan
	move.w	(sp)+,sr
	clr.w	RV_PLAN(a5)
	bra.s	.pd
.tp:
	ifd	C1M
	jsr	c1m_snap		; C1M (hal.s): the snapshot's length, VERTB masked since r_render's entry
	endc
	ifd	C1_S4
	bsr	r_c1u			; C1 S4: a chain-START snapshot's length, for r_c1d's prediction
	endc
	move.w	#1,RV_PLAN(a5)
	ifne	R_YIELD
	tst.l	SN_FGVRAM(a0)		; self-contained snapshot (VRAM shadows): the planning may
	beq.s	.ny			; run on after the next tick has started
	tst.l	SN_BGVRAM(a0)
	beq.s	.ny
	move.w	#1,RV_PACT(a5)
.ny:
	endc
	move.w	sr,-(sp)
	and.w	#$f8ff,sr
	ifd	C1_S4
	ifnd	C1_S5			; (S5: r_plan at once; its wait points call r_c1e)
	bsr	r_c1b			; C1 S4: beside the chain: the prefetch, then the wait for the chain's end
	endc
	endc
	bsr	r_plan
	move.w	(sp)+,sr
	clr.w	RV_PACT(a5)
	clr.w	RV_PLAN(a5)
	bra.s	.pd
.pl:	bsr	r_plan
.pd:	bsr	r_now
	sub.l	RV_TS(a5),d0		; this segment (r_resume set RV_TS when it was resumed)
	bpl.s	.fp
	moveq	#0,d0			; (a long masked planning: a pending VERTB dates a read a
.fp:	add.l	RV_FEACC(a5),d0		; frame early) front-end: snapshot + planning + chain
	move.l	RV_PLOG(a5),a3		; writing, CPU time of all segments
	move.l	d0,RL_FECCK(a3)
	move.l	d0,ST_RFE(a4)
	ifd	CEIL
	add.l	d0,MS_BLK+MS_FES	; c7b3: the front end's sum and count (CEILING page)
	addq.l	#1,MS_BLK+MS_FEN
	endc
	lea	MAP_R_STATS,a2
	cmp.l	RT_FEMAX(a2),d0
	bls.s	.fm
	move.l	d0,RT_FEMAX(a2)
.fm:	clr.l	RT_CURLOG(a2)
	move.l	RV_MSP(a5),sp		; back on the stack of the context that started or resumed it
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; ============================================================================== r_resume
; Resume the suspended planning (interrupts enabled, as when it was suspended). d0.w = 0: at
; the tick end (main thread; it may be suspended again); 1: inside a VERTB handler during a
; long tick (to completion; a VERTB meanwhile nests on it). Returns when the planning
; completed or was suspended again. a4/a5/a6 = STATUS, vars, CUSTOM; SR = $2300.
r_resume:
	movem.l	d0-d7/a0-a3,-(sp)	; the same frame as r_render's: its exit returns from here
	move.l	sp,RV_MSP(a5)
	move.w	d0,d1
	bsr	r_now
	move.l	d0,RV_TS(a5)
	clr.w	RV_SUSP(a5)
	move.l	RV_PSP(a5),a0
	tst.w	d1
	bne.s	.go			; in the handler: not suspended again (no release can come)
	move.w	#1,RV_PACT(a5)
.go:	move.l	a0,sp
	movem.l	(sp)+,d0-d7/a0-a6	; the planning's registers, then its exception frame
	rte

; ============================================================================== r_yield
; From hal.s (hal_vertb_ret), instead of the RTE of a VERTB handler whose body released the
; next tick while the tick-end planning ran (r_pact set). Every register is the planning's;
; the stack holds the handler's exception frame back into it. Keep that context on the
; renderer stack, and return to the main thread where r_render or r_resume was called
; (r_tickend), which ends the step: the released tick starts now.
r_yield:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	MAP_R_VARS,a5
	lea	STATUS,a4
	lea	CUSTOM,a6
	move.l	sp,RV_PSP(a5)
	clr.w	RV_PACT(a5)
	move.w	#1,RV_SUSP(a5)
	addq.l	#1,RV_YIELDS(a5)
	bsr	r_now
	sub.l	RV_TS(a5),d0
	bpl.s	.p
	moveq	#0,d0
.p:	add.l	d0,RV_FEACC(a5)
	move.l	RV_MSP(a5),sp
	move.w	#$2300,sr		; the main thread's level in r_tickend
	movem.l	(sp)+,d0-d7/a0-a3
	rts

	ifne	M3_ALLOC
; deferred 265: the allocator's windows. ALW <op>,<the snapshot's operand>,<AL_WIN's operand>,<destination>: the X (or
; x.w y.w) of a layer's counted window = AL_WIN, the columns pf_prepare will show (pf.s pf_xwin, called first in r_alloc);
; --define AL_XWOFF: the snapshot's own scroll (the old code: with the layers' X offset off the cell grid, or the BG
; moving alone under the FG, the shown window's edge column was not counted and its palettes fell back to their home banks)
ALW	macro
	ifnd	AL_XWOFF
	\1	\3,\4
	else
	\1	\2,\4
	endc
	endm
; r_alloc (M3 S1, design 1.2; rule spec build/perf/i4s3/m3s1c_note.md section 1): the P1 bank allocator,
; global, once per snapshot, between spr_snap and pf_snap. a0 = r_snap (piece list final), a3 = its
; record. FG/BG uses read live VRAM: r_render runs from its entry to pf_snap's copy at SR >= $2300 (its
; callers: r_vertb, r_tickend, r_estart; no SR write before the planning's) with the game halted or
; interrupted; levels 4, 5, 7 are hal_unexp, 6 is r_lev6 (no VRAM write): VRAM here = pf_snap's copy, so
; pf_snap's .f5 compare sees this table. Writes the snapshot set's pal2bank at SN_P2B(a0). Rules 1, 2,
; 4-10 (rule 6 over every on-screen slot only when more than 16 are on screen; with 16 or fewer it
; equals ranking the newcomers alone). Preserves all registers.
r_alloc:
	movem.l	d0-d7/a1-a6,-(sp)
	ifd	R3C
	bsr	al_r3k	; pal7: R3c's routines in chip RAM (copied again after r_init or a halt's fast_mirror)
	endc
	lea	MAP_TINDEX+AL_BASE,a1
	move.l	RL_TAG(a3),AL_TAG(a1)	; the snapshot's tag (for the proof: m3s1i/p4count.py)
	ifnd	AL_XWOFF
	bsr	pf_xwin	; deferred 265: AL_WIN = this snapshot's windows as pf_prepare will show them (trashes d0-d4/a2/a5)
	endc
	lea	MAP_ARC_FGVRAM,a2	; fix 1 (m3s1o2): presence pass (al_pres). FG, BG, SPR as in the last snapshot,
	ALW	move.w,SN_FGX(a0),AL_WIN+4(a1),d3	; which had <= 16 on screen (AL_LP2B): a fixed point (rule 5 frees nobody: every
	move.w	SN_FGY(a0),d4	; holder is on screen; no newcomer: every on-screen slot holds a bank), so its table
	bsr	al_pres	; and record stand: copy them. Else the full path (exact uses)
	swap	d2
	move.l	d2,a3	; FG (high word)
	lea	MAP_ARC_BGVRAM,a2
	ALW	move.w,SN_BGX(a0),AL_WIN(a1),d3
	move.w	SN_BGY(a0),d4
	bsr	al_pres
	move.l	a3,d7
	move.w	d2,d7	; d7 = FG.w BG.w
	moveq	#0,d2
	move.w	SN_NPIECES(a0),d1
	beq.s	.q9
	move.l	SN_PIECES(a0),a2
	subq.w	#1,d1
.q1:	move.b	PC_ATTR(a2),d0
	addq.l	#PC_SIZE,a2
	bset	d0,d2	; bit (attr mod 32): palette; bit 4 folded below
	dbf	d1,.q1
	move.l	d2,d0
	swap	d0
	or.w	d0,d2	; d2.w = SPR
.q9:	tst.l	AL_LP2B(a1)
	beq	.q8
	cmp.l	AL_LPRES(a1),d7
	bne	.q8
	cmp.w	AL_LPRES+4(a1),d2
	bne	.q8
	move.l	AL_LP2B(a1),a2	; fast path: the last table -> this set's
	move.l	SN_P2B(a0),a4
	move.l	a4,AL_LP2B(a1)
	rept	12
	move.l	(a2)+,(a4)+
	endr
	move.l	SN_P2B(a0),d0	; the set's record (as .d9)
	sub.l	#MAP_R_VARS+RV_P2BS,d0
	lea	AL_REC(a1),a6
	add.l	d0,a6
	move.l	d7,d0
	ror.w	#8,d0
	swap	d0
	ror.w	#8,d0
	swap	d0
	move.l	d0,AR_SCR(a6)	; AR_SCR = the on-screen set (every one held), AR_OUT = 0
	ror.w	#8,d2
	move.w	d2,AR_SCR+4(a6)
	clr.w	AR_OUT(a6)
	clr.l	AR_OUT+2(a6)
	move.w	AL_NSCR(a1),d6
	bra	.t2
.q8:	move.l	d7,AL_LPRES(a1)
	move.w	d2,AL_LPRES+4(a1)
	lea	AL_USES(a1),a3
	moveq	#0,d0
	moveq	#PAL2BANK_SIZE/2-1,d1
.z:	move.l	d0,(a3)+
	dbf	d1,.z
	move.w	SN_NPIECES(a0),d1	; rule 2, uses. SPR: pieces of the finished list
	beq.s	.s9
	move.l	SN_PIECES(a0),a2
	lea	AL_USES+2*16*PAL_SPR(a1),a3
	subq.w	#1,d1
.s1:	moveq	#15,d0
	and.b	PC_ATTR(a2),d0
	addq.l	#PC_SIZE,a2
	add.w	d0,d0
	addq.w	#1,(a3,d0.w)
	dbf	d1,.s1
.s9:	lea	MAP_ARC_FGVRAM,a2	; FG, BG: the window's cells (FG: every cell, see m3s1i_note part 3)
	lea	AL_USES+2*16*PAL_FG(a1),a3
	ALW	move.w,SN_FGX(a0),AL_WIN+4(a1),d3
	move.w	SN_FGY(a0),d4
	bsr	al_layer
	lea	MAP_ARC_BGVRAM,a2
	lea	AL_USES+2*16*PAL_BG(a1),a3
	ALW	move.w,SN_BGX(a0),AL_WIN(a1),d3
	move.w	SN_BGY(a0),d4
	bsr	al_layer
	move.l	SN_INDEX(a0),d7		; n (the LRU clock)
	lea	AL_USES(a1),a2		; rule 5 (A): a holder without uses frees its bank at once (ft = n);
	lea	AL_NEW(a1),a4		; on-screen slots without a bank = newcomers (ascending)
	moveq	#0,d1
	moveq	#0,d6			; slots on screen
.a1:	moveq	#0,d0
	move.b	AL_HELD(a1,d1.w),d0
	tst.w	(a2)+
	beq.s	.a3
	addq.w	#1,d6
	tst.b	d0
	bne.s	.a4
	move.b	d1,(a4)+
	bra.s	.a4
.a3:	tst.b	d0
	beq.s	.a4
	clr.b	AL_HELD(a1,d1.w)
	clr.b	AL_OWN-1(a1,d0.w)
	move.l	d7,AL_FT-4(a1,d0.w*4)
.a4:	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.a1
	cmp.w	#16,d6	; more than 16 on screen: the overflow rule (rules 6, 7 here; 9 in .e1)
	bls	.b9
	addq.l	#1,AL_NOVF(a1)
	ifd	R3C
	jsr	PMC+R3E_G	; pal7 (R3c): the slots that conflict least give way; a4 = the kept newcomers' end
	else
	lea	AL_NEW(a1),a3	; rule 6 (B): rank every on-screen slot by key = 2 x uses + (holds a bank):
	moveq	#0,d1	; uses descending, equal: the holder first; inserting in ascending s keeps
	moveq	#0,d5	; equal keys in slot order (equal: the lower slot)
.k1:	move.w	AL_USES(a1,d1.w*2),d3
	beq.s	.k5
	add.w	d3,d3
	tst.b	AL_HELD(a1,d1.w)
	beq.s	.k2
	addq.w	#1,d3
.k2:	move.w	d5,d4
.k3:	subq.w	#1,d4
	bmi.s	.k4
	moveq	#0,d0
	move.b	(a3,d4.w),d0
	move.w	AL_USES(a1,d0.w*2),d2
	add.w	d2,d2
	tst.b	AL_HELD(a1,d0.w)
	beq.s	.k6
	addq.w	#1,d2
.k6:	cmp.w	d2,d3
	bls.s	.k4
	move.b	d0,1(a3,d4.w)
	bra.s	.k3
.k4:	move.b	d1,1(a3,d4.w)
	addq.w	#1,d5
.k5:	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.k1
	move.l	a3,a4	; the first 16 keep or get a bank: AL_NEW <- the kept newcomers in rank order
	moveq	#0,d1	; (written behind the read index: in place)
.g1:	moveq	#0,d0
	move.b	(a3,d1.w),d0
	moveq	#0,d2
	move.b	AL_HELD(a1,d0.w),d2
	cmp.w	#16,d1
	bhs.s	.g3
	tst.b	d2
	bne.s	.g4
	move.b	d0,(a4)+
	bra.s	.g4
.g3:	addq.l	#1,AL_NOUT(a1)	; left out (rule 9 maps it in .e1)
	tst.b	d2	; rule 7 (C): a holder that gives way frees its bank (ft = n)
	beq.s	.g4
	clr.b	AL_HELD(a1,d0.w)
	clr.b	AL_OWN-1(a1,d2.w)
	move.l	d7,AL_FT-4(a1,d2.w*4)
.g4:	addq.w	#1,d1
	cmp.w	d5,d1
	blo.s	.g1
	endc
.b9:	move.l	a4,d5
	lea	AL_NEW(a1),a3
	sub.l	a3,d5			; newcomers
	beq	.d9
	moveq	#1,d1			; rule 6 order among newcomers: uses descending, equal: lower slot
.r1:	cmp.w	d5,d1			; (stable insertion sort of the ascending list)
	bhs.s	.r5
	moveq	#0,d2
	move.b	(a3,d1.w),d2
	move.w	AL_USES(a1,d2.w*2),d3
	move.w	d1,d4
.r2:	subq.w	#1,d4
	bmi.s	.r4
	moveq	#0,d0
	move.b	(a3,d4.w),d0
	cmp.w	AL_USES(a1,d0.w*2),d3
	bls.s	.r4
	move.b	d0,1(a3,d4.w)
	bra.s	.r2
.r4:	move.b	d2,1(a3,d4.w)
	addq.w	#1,d1
	bra.s	.r1
.r5:	subq.w	#1,d5			; rule 8 (D): place them in rank order
.d1:	moveq	#0,d1
	move.b	(a3)+,d1		; s
	moveq	#15,d4
	and.w	d1,d4			; palette
	moveq	#15,d2
	and.b	AL_HOME(a1,d1.w),d2
	eor.w	d4,d2			; home[s]
	tst.b	AL_OWN(a1,d2.w)
	beq.s	.d4			; free: take it
	moveq	#-1,d2			; else the free bank with the lowest ft (equal: the lower bank)
	moveq	#-1,d3
	moveq	#0,d0
	lea	AL_FT(a1),a2
.d2:	tst.b	AL_OWN(a1,d0.w)
	bne.s	.d3
	cmp.l	(a2),d3
	bls.s	.d3
	move.l	(a2),d3
	move.w	d0,d2
.d3:	addq.l	#4,a2
	addq.w	#1,d0
	cmp.w	#16,d0
	blo.s	.d2
	tst.w	d2
	bmi.s	.d8			; none free (more than 16 on screen: part 4)
.d4:	move.b	d2,d0
	eor.b	d4,d0
	or.b	#$80,d0			; the new home code
	move.b	AL_HOME(a1,d1.w),d3
	bmi.s	.d5
	addq.l	#1,AL_NFIRST(a1)	; first placement ever: a first load
	bra.s	.d6
.d5:	cmp.b	d0,d3
	beq.s	.d6
	addq.l	#1,AL_NMOVE(a1)		; a later placement in a bank != home[s]: a move
.d6:	move.b	d0,AL_HOME(a1,d1.w)	; home[s] = the bank
	addq.b	#1,d2
	move.b	d2,AL_HELD(a1,d1.w)
	addq.b	#1,d1
	move.b	d1,AL_OWN-1(a1,d2.w)
.d8:	dbf	d5,.d1
.d9:
	ifd	R3C
	jsr	PMC+R3E_J	; pal7 (R3c): the left-out slots' banks (union merge), the rows
	endc
	move.l	SN_P2B(a0),a2		; rule 10: held -> its bank; left out -> rule 9's bank; else home[s]
	move.l	a2,d0			; part 5: the set's record (AR_*) = AL_REC + (table - RV_P2BS)
	sub.l	#MAP_R_VARS+RV_P2BS,d0
	lea	AL_REC(a1),a6
	add.l	d0,a6
	clr.l	AR_SCR(a6)		; AR_SCR, AR_OUT = 0 (12 b)
	clr.l	AR_SCR+4(a6)
	clr.l	AR_SCR+8(a6)
	moveq	#0,d1
.e1:	moveq	#0,d0
	move.b	AL_HELD(a1,d1.w),d0
	beq.s	.e2
	subq.b	#1,d0
	move.w	d1,d3			; part 5: held => on screen (rule A frees a holder without uses)
	lsr.w	#3,d3
	bset	d1,AR_SCR(a6,d3.w)
	bra.s	.e3
.e2:	tst.w	AL_USES(a1,d1.w*2)	; on screen without a bank = left out (more than 16 on screen)
	beq.s	.e4
	ifd	R3C
	lea	PM+PM_RIDE,a3	; pal7 (R3c): rule 9 = al_r3j's bank
	moveq	#0,d0
	move.b	(a3,d1.w),d0
	subq.b	#1,d0
	else
	bsr	al_near	; rule 9 (E): the drawn-in bank
	endc
	move.w	d1,d3			; part 5: left out (on screen, no bank held)
	lsr.w	#3,d3
	bset	d1,AR_SCR(a6,d3.w)
	bset	d1,AR_OUT(a6,d3.w)
	bra.s	.e3
.e4:	moveq	#15,d0
	and.b	AL_HOME(a1,d1.w),d0
	moveq	#15,d2
	and.w	d1,d2
	eor.b	d2,d0
.e3:	move.b	d0,(a2)+
	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.e1
	move.w	d6,AL_NSCR(a1)
	moveq	#0,d0	; fix 1: <= 16 on screen: this table serves the next snapshot's fast path
	cmp.w	#16,d6
	bhi.s	.t1
	move.l	SN_P2B(a0),d0
.t1:	move.l	d0,AL_LP2B(a1)
.t2:	move.l	AL_TAG(a1),AR_TAG(a6)	; part 5: this snapshot's record (r_export copies cur's to EX_ALLOC)
	move.l	AL_NFIRST(a1),AR_NFIRST(a6)
	move.l	AL_NMOVE(a1),AR_NMOVE(a6)
	move.l	AL_NOVF(a1),AR_NOVF(a6)
	move.l	AL_NOUT(a1),AR_NOUT(a6)
	move.w	d6,AR_NSCR(a6)
	clr.w	AR_FLAGS(a6)
	movem.l	(sp)+,d0-d7/a1-a6
	rts

	ifnd	R3C
; al_near (rule 9, E): d1 = a left-out slot s, a1 = AL state. d0 <- the bank held by the slot t of s's
; layer with the least D(s, t); none in that layer: of any holder; equal D: the lower t. D = sum over
; pens k of abs(dr)+abs(dg)+abs(db) on the 5-bit channels of ARC_PALETTE's words at the snapshot (rule 3),
; k = 0..15 when s is BG, 1..15 otherwise. Preserves all registers but d0.
al_near:
	movem.l	d1-d7/a3-a4,-(sp)
	move.w	d1,d0
	bsr	al_blk
	move.l	a4,a3	; s's colours
	moveq	#14,d7	; pens 1-15 (FG, SPR)
	move.w	d1,d2
	lsr.w	#4,d2	; s's layer
	cmp.w	#PAL_BG,d2
	bne.s	.l0
	moveq	#15,d7	; BG: pens 0-15 (pen 0 opaque)
.l0:	moveq	#0,d3	; pass 0: holders of s's layer; pass 1: any holder
.l1:	moveq	#-1,d4	; best t
	moveq	#-1,d5	; its D
	moveq	#0,d6	; t
.l2:	tst.b	AL_HELD(a1,d6.w)
	beq.s	.l4
	tst.w	d3
	bne.s	.l3
	move.w	d6,d0
	lsr.w	#4,d0
	cmp.w	d0,d2
	bne.s	.l4
.l3:	move.w	d6,d0
	bsr	al_blk
	bsr	al_dist
	cmp.l	d5,d0
	bhs.s	.l4	; equal D: the lower t stays
	move.l	d0,d5
	move.w	d6,d4
.l4:	addq.w	#1,d6
	cmp.w	#PAL2BANK_SIZE,d6
	blo.s	.l2
	tst.w	d4
	bpl.s	.l5
	addq.w	#1,d3
	cmp.w	#2,d3
	blo.s	.l1
	moveq	#15,d0	; no holder at all (not reached with 16 holders): home[s]
	and.b	AL_HOME(a1,d1.w),d0
	moveq	#15,d2
	and.w	d1,d2
	eor.b	d2,d0
	bra.s	.l6
.l5:	moveq	#0,d0
	move.b	AL_HELD(a1,d4.w),d0
	subq.b	#1,d0
.l6:	movem.l	(sp)+,d1-d7/a3-a4
	rts

; al_blk: a4 <- the end (pen 16) of slot d0's 16 colour words in ARC_PALETTE: block (d0 + 16) mod 48
; (colour RAM: sprites, FG, BG; m3_palsim SLOT2C). Trashes d0.
al_blk:
	add.w	#16,d0
	cmp.w	#PAL2BANK_SIZE,d0
	blo.s	.b1
	sub.w	#PAL2BANK_SIZE,d0
.b1:	lsl.w	#5,d0
	lea	MAP_ARC_PALETTE+32,a4
	add.w	d0,a4
	rts
	endc

	ifeq	M3_DEBUGPAL
	ifd	PF_BANDS
; ============================================================================== r_fdq, r_fdb
; Decision 106 (deferred 124): the arcade shows the title logo's two views in alternate frames, so the eye gets two
; faded logos that drift together. pf.s pf_bands puts both views into each picture; here their colours are faded while
; the logo slides (pf_slq, pf_bands' own test): r_pal's copy of the logo's palette (FG palette 0 = group 16) is spoilt
; before the compare, so the compare takes the game's colours again and marks the bank in every picture of the slide;
; r_fdb then mixes the copy's 16 colours half and half with the wall's main colour (BG palette 0 = group 32, pen 11).
; The conversion reads the copy. At the slide's end the compare finds the copy changed and the game's colours come back.
; r_fdq: a0 = the snapshot. Out: Z set: no slide; a1 = the logo's group in the copy. Uses d0-d2.
r_fdq:	move.l	a3,-(sp)
	move.w	SN_FGY(a0),d0
	sub.w	#16,d0
	bsr	pf_slq
	move.l	(sp)+,a3		; (no flags)
	lea	MAP_PFDATA+PFD_PPAL+16*32,a1
	rts
r_fdb:	movem.l	d0-d2/a0-a1,-(sp)	; called at r_pal's .dx: all registers kept
	move.l	20+4+32(sp),a0		; r_pal's a0: the snapshot
	bsr.s	r_fdq
	beq.s	.x
	move.w	16*32+2*11(a1),d1	; the wall
	lsr.w	#1,d1
	and.w	#$3def,d1		; xRGB 555: each channel halved
	moveq	#16-1,d2
.l:	move.w	(a1),d0
	lsr.w	#1,d0
	and.w	#$3def,d0
	add.w	d1,d0
	move.w	d0,(a1)+
	dbf	d2,.l
.x:	movem.l	(sp)+,d0-d2/a0-a1
	rts
	endc
; ============================================================================== r_pal
; M3 S3 (m3s3i2a; M3_DEBUGPAL = 0 only): the snapshot's colours for the buffer it is rendered into. Called by
; r_render right after r_alloc (the allocator's state is this snapshot's). a3 = the render's record (RL_BUF =
; the target buffer). Every slot s = 16 * layer + palette that holds a bank (AL_HELD; = the snapshot's
; pal2bank[s]; a slot left out or off screen holds none): its 16 words of ARC_PALETTE (xRGB 555 as of the
; snapshot, state V like the VRAM copies; block (s + 16) mod 48 as al_blk) -> per channel pal5bit
; (v << 3) | (v >> 2) -> the high nibbles' word $0RGB and the low nibbles' word, written at colour
; bank * 16 + pen of the buffer's palette-list block (m2api.i PL_*). Banks nobody holds keep their words.
; D6 (m3s3i2b): first the source against its copy of the previous snapshot (PFD_PPAL, 48 groups of 8 longs,
; cmpm.l; the copy is updated). A changed slot s: no block holds its current colours any more (PFD_PCV entries
; s + 1 -> 0), and if it holds a bank, that bank's bit is set in both buffers' dirty masks (PFD_PDM). Then, for
; the target buffer: a held bank whose block words are another slot's or none (PFD_PCV) is dirty too (a bank
; move; a slot that got a bank); only dirty banks are converted, from the copy. The target's mask is cleared.
; m3s3i3: a held bank whose registers (PFD_PRG) do not hold its slot's current colours is loaded: its group's
; link is set and the list's entry goes to PFD_PJE (r_ljmp); PFD_PRG <- PFD_PCV for the loaded groups. All registers
; preserved.
r_pal:	movem.l	d0-d7/a0-a6,-(sp)
	ifd	PF_BANDS
	bsr	r_fdq			; the logo slides (a0 = the snapshot): its palette's copy is spoilt, so the compare
	beq.s	.nfa			; below takes it as changed in every picture of the slide (r_fdb fades it after)
	not.w	(a1)
.nfa:
	endc
	ifd	C1_S2
	bsr	r_palh
	else
	lea	MAP_PFDATA+PFD_PDM,a5
	move.w	(a5),d5		; BUF_A's dirty banks
	move.w	2(a5),d6		; BUF_B's
	lea	MAP_TINDEX+AL_BASE+AL_HELD,a0
	endc
	lea	MAP_ARC_PALETTE,a6
	lea	MAP_PFDATA+PFD_PPAL,a4
	move.w	#PAL2BANK_SIZE*8-1,d3
.dc:	cmpm.l	(a6)+,(a4)+
	dbne	d3,.dc
	beq	.dx		; no (further) difference
	move.l	a6,d0		; the group g of the long that differs
	sub.l	#MAP_ARC_PALETTE+4,d0
	lsr.w	#5,d0
	move.w	d0,d1
	lsl.w	#5,d1
	lea	MAP_ARC_PALETTE,a6
	add.w	d1,a6
	lea	MAP_PFDATA+PFD_PPAL,a4
	add.w	d1,a4
	moveq	#8-1,d2
.du:	move.l	(a6)+,(a4)+		; update the copy
	dbf	d2,.du
	add.w	#32+1,d0		; slot + 1: s = (g + 32) mod 48
	cmp.w	#PAL2BANK_SIZE,d0
	bls.s	.ds
	sub.w	#PAL2BANK_SIZE,d0
.ds:	lea	4(a5),a1		; PFD_PCV, both buffers
	moveq	#3*16-1,d2		; m3s3i3: PFD_PRG follows PFD_PCV
.di:	cmp.b	(a1)+,d0
	bne.s	.dn
	clr.b	-1(a1)		; this bank's words are s's old colours
.dn:	dbf	d2,.di
	moveq	#0,d1
	move.b	-1(a0,d0.w),d1		; bank + 1 s holds
	ifd	R3C
	beq.s	.r3	; none: no bit (converted when it gets one); R3c: a rider?
	else
	beq.s	.dm	; none: no bit (converted when it gets one)
	endc
	subq.w	#1,d1
	bset	d1,d5
	bset	d1,d6
	ifd	R3C
	bra.s	.dm
.r3:	jsr	PMC+R3E_D	; pal7 (R3c): s rides in a merged bank: that bank is converted and loaded again
	endc
.dm:	move.l	#MAP_ARC_PALETTE+PAL2BANK_SIZE*32,d3
	sub.l	a6,d3		; bytes left
	beq.s	.dx
	lsr.w	#2,d3
	subq.w	#1,d3
	bra	.dc
.dx:
	ifd	PF_BANDS
	bsr	r_fdb
	endc
	ifd	C1_S2
	move.w	d5,(a5)			; C1 S2: r_pal ends with the compare (the masks as of this snapshot). The conversion,
	move.w	d6,2(a5)		; the links and PFD_PJE are r_pal2, the late step (r_plan, before r_list): with S4
	movem.l	(sp)+,d0-d7/a0-a6	; the snapshot is taken while the target buffer's lists are still the active ones
	rts
r_palh:	lea	MAP_PFDATA+PFD_PDM,a5	; r_pal's and r_pal2's head (one copy: no further address fields for the
	move.w	(a5),d5			; fast profile's relocation table): the masks, the allocator's held table
	move.w	2(a5),d6
	lea	MAP_TINDEX+AL_BASE+AL_HELD,a0
	rts
r_pal2:	movem.l	d0-d7/a0-a6,-(sp)	; a3 = the render's record, as r_pal
	bsr	r_palh
	endc
	lea	MAP_COP_PAL_A+PL_COL,a2
	lea	4(a5),a5		; PFD_PCV: BUF_A's converted-slot table
	move.w	d5,d7		; the target's dirty banks
	cmp.w	#BUF_B,RL_BUF(a3)
	bne.s	.pa
	lea	MAP_COP_PAL_B+PL_COL,a2
	lea	16(a5),a5
	move.w	d6,d7
	moveq	#0,d6
	bra.s	.pm
.pa:	moveq	#0,d5
.pm:	move.w	d5,MAP_PFDATA+PFD_PDM	; the target's mask ends here (its held dirty banks are converted below)
	move.w	d6,MAP_PFDATA+PFD_PDM+2
	lea	MAP_PFDATA+PFD_PRG,a3	; m3s3i3: the registers' table (a3 is restored on return)
	moveq	#0,d6			; banks to load
	lea	r_p5t(pc),a1
	moveq	#1,d4		; s + 1
.ps:	moveq	#0,d0
	move.b	(a0)+,d0		; bank + 1, 0: none
	beq	.pn
	subq.w	#1,d0
	cmp.b	(a3,d0.w),d4
	beq.s	.pq
	bset	d0,d6		; the registers hold another slot's colours, old ones or none: load the bank
.pq:
	cmp.b	(a5,d0.w),d4
	beq.s	.pk
	bset	d0,d7		; the block holds another slot's colours or none
.pk:	btst	d0,d7
	beq	.pn		; clean
	move.b	d4,(a5,d0.w)
	move.w	d0,d1
	lsr.w	#1,d1			; AGA bank 0-7
	mulu.w	#PL_GRP,d1
	beq.s	.pg
	subq.w	#PL_GRP-PL_LINK,d1	; groups 1-7 (group 0 has no link)
.pg:
	and.w	#1,d0
	lsl.w	#6,d0			; its upper 16 colours: 16 moves further
	add.w	d0,d1
	lea	(a2,d1.w),a4		; pen 0's hi word
	move.w	d4,d0		; source block (s + 16) mod 48
	add.w	#16-1,d0
	cmp.w	#PAL2BANK_SIZE,d0
	blo.s	.pb
	sub.w	#PAL2BANK_SIZE,d0
.pb:	lsl.w	#5,d0
	lea	MAP_PFDATA+PFD_PPAL,a6		; D6's copy = the source as of this snapshot
	add.w	d0,a6
	ifd	R3C
	bsr	r_r3s	; pal7 (R3c): a bank with riders: its merged row (PM_CW)
	endc
	moveq	#16-1,d3
.pc:	move.w	(a6)+,d0		; xRGB 555
	moveq	#31,d1
	and.w	d0,d1			; B
	move.l	(a1,d1.w*4),d2		; hi << 16 | lo
	lsr.w	#5,d0
	moveq	#31,d1
	and.w	d0,d1			; G
	move.l	(a1,d1.w*4),d1
	lsl.l	#4,d1
	or.l	d1,d2
	lsr.w	#5,d0
	and.w	#31,d0			; R (bit 15 is unused)
	move.l	(a1,d0.w*4),d1
	lsl.l	#8,d1
	or.l	d1,d2
	move.w	d2,PL_PASS(a4)		; low nibbles: the LOCT = 1 pass
	swap	d2
	move.w	d2,(a4)			; high nibbles: the LOCT = 0 pass
	addq.l	#4,a4
	dbf	d3,.pc
.pn:	addq.w	#1,d4
	cmp.w	#PAL2BANK_SIZE,d4
	bls	.ps
	; m3s3i3: the list. d6 = the held banks whose registers do not hold their slot's current colours.
	moveq	#3,d0
	and.w	d6,d0
	beq.s	.l0
	bset	#2,d6			; group 0 has no link: group 1 is loaded with it
.l0:	lea	-PL_COL(a2),a2		; the block
	move.l	a2,d2
	add.w	#PL_EXIT,d2		; low word of what runs after the group at hand: the exit
	lea	7*PL_GRP-(PL_GRP-PL_LINK)(a2),a4	; group 7
	moveq	#7,d1
.lg:	move.w	d1,d3
	add.w	d3,d3			; the group's first bank
	move.w	d6,d0
	lsr.w	d3,d0
	and.w	#3,d0
	beq.s	.ln			; no bank to load in this group
	move.w	(a5,d3.w),(a3,d3.w)	; the registers will hold the block's words (both banks; PFD_PCV names them)
	cmp.w	#7,d1
	beq.s	.le			; group 7 runs on into the exit
	move.w	d2,PL_LINK+2(a4)	; the link's COP1LCL: the next loaded group, or the exit
.le:	move.w	a4,d2
.ln:	lea	-PL_GRP(a4),a4
	subq.w	#1,d1
	bne.s	.lg			; groups 7-1
	moveq	#3,d0
	and.w	d6,d0
	beq.s	.lz
	move.w	(a5),(a3)		; group 0 (runs on into group 1)
	move.w	a2,d2
.lz:	lea	MAP_PFDATA+PFD_PJE,a1
	cmp.l	#MAP_COP_PAL_B,a2
	bne.s	.lw
	addq.l	#2,a1
.lw:	tst.w	d6
	bne.s	.lx
	moveq	#0,d2			; nothing to load: no jump (r_ljmp)
.lx:	move.w	d2,(a1)
	movem.l	(sp)+,d0-d7/a0-a6
	rts
; r_plinit (m3s3i3): a1 = a palette-list block (m2api.i PL_*): writes its instructions; the colour words stay 0.
; M2_STRIPE: group 0 does not load colour 0 (the frame stripe's register until line 50; the display list's tail
; loads it, r_ljmp). Keeps all registers.
r_plinit:
	movem.l	d0-d3/a0-a1,-(sp)
	move.l	a1,a0
	moveq	#0,d0			; group
.g:	move.w	d0,d1
	ror.w	#3,d1			; BPLCON3 bits 15-13
	or.w	#DISP_BPLCON3&$1dff,d1
	moveq	#2-1,d3
.h:	move.w	#BPLCON3,(a1)+
	move.w	d1,(a1)+
	move.w	#COLOR00,d2
.c:	move.w	d2,(a1)+
	clr.w	(a1)+
	addq.w	#2,d2
	cmp.w	#COLOR00+64,d2
	blo.s	.c
	or.w	#$0200,d1		; LOCT: the low nibbles
	dbf	d3,.h
	tst.w	d0
	beq.s	.n			; group 0: no link
	cmp.w	#7,d0
	beq.s	.n
	move.l	#(COP1LC+2)<<16,(a1)+	; link: COP1LCL (r_pal), COPJMP1
	move.l	#COPJMP1<<16,(a1)+
.n:	addq.w	#1,d0
	cmp.w	#8,d0
	blo.s	.g
	move.l	#(COP1LC<<16)|(MAP_COP_LIST_A>>16),(a1)+	; the exit: back into the display list (low word: r_ljmp)
	move.l	#(COP1LC+2)<<16,(a1)+
	move.l	#COPJMP1<<16,(a1)+
	ifne	M2_STRIPE
	move.w	#$01fe,4(a0)		; NOOP in place of COLOR00, both passes
	move.w	#$01fe,4+PL_PASS(a0)
	endc
	movem.l	(sp)+,d0-d3/a0-a1
	rts
	ifne	(MAP_COP_PAL_A>>16)-((MAP_COP_PAL_B_END-1)>>16)
	fail	"r_main.s: the palette lists must lie in one 64 KB page (their links write COP1LCL alone)"
	endc
	ifne	(MAP_COP_LIST_A>>16)-(MAP_COP_LIST_B>>16)
	fail	"r_main.s: the display lists must lie in one 64 KB page"
	endc
	ifgt	PL_ENDLINE-R_STROBE_LINE
	fail	"r_main.s: a CPU strobe (R_STROBE_LINE) could cut the palette loads (PL_ENDLINE)"
	endc

; r_ljmp (m3s3i3): a0 = the end of pf_header's output in the display list of buffer d1.w. When r_pal found a group
; to load (PFD_PJE): MOVE COP1LCH = the palette lists' page, MOVE COP1LCL = the first group, MOVE COPJMP1; the
; list's exit returns to the next instruction (its low word goes into the exit here): MOVE COP1LCL = this display
; list (the chain's swap writes COP1LCL alone; the copper restarts from COP1LC at each vblank), MOVE BPLCON3 = bank
; 0, LOCT 0. M2_STRIPE: pf_header's line-50 tail is rewritten with the buffer's own colour 0 (both nibbles) in
; place of PF_COL0. Out: a0 advanced. Keeps all other registers.
r_ljmp:	movem.l	d0/d2/a1-a2,-(sp)
	ifne	M2_STRIPE
	lea	-12(a0),a0		; WAIT 50, BPLCON3, COLOR00 = PF_COL0: rewritten below
	endc
	lea	MAP_COP_PAL_A,a1
	lea	MAP_PFDATA+PFD_PJE,a2
	move.w	#MAP_COP_LIST_A&$ffff,d2
	tst.w	d1
	beq.s	.a
	lea	MAP_COP_PAL_B,a1
	addq.l	#2,a2
	move.w	#MAP_COP_LIST_B&$ffff,d2
.a:	move.w	(a2),d0
	beq.s	.nj			; no group to load
	CMOVE	COP1LC,MAP_COP_PAL_A>>16,a0
	move.w	#COP1LC+2,(a0)+
	move.w	d0,(a0)+
	CMOVE	COPJMP1,0,a0
	move.w	a0,PL_EXIT+6(a1)	; the exit's COP1LCL: back here
	move.w	#COP1LC+2,(a0)+
	move.w	d2,(a0)+
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	ifne	M3_PLMEAS
	CMOVE	INTREQ,$8010,a0		; measurement: COPER request (not enabled: hal.s polls it)
	endc
.nj:
	ifne	M2_STRIPE
	CWAIT	50,0,a0
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	move.w	#COLOR00,(a0)+
	move.w	PL_COL(a1),(a0)+	; colour 0 of the buffer: high nibbles
	CMOVE	BPLCON3,DISP_BPLCON3|$0200,a0
	move.w	#COLOR00,(a0)+
	move.w	PL_COL+PL_PASS(a1),(a0)+	; low nibbles (LOCT)
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	endc
	movem.l	(sp)+,d0/d2/a1-a2
	rts
; pal5bit, 32 entries, one per 5-bit channel value v: c = (v << 3) | (v >> 2); the long = (c >> 4) << 16 | (c & 15)
; (blue's place; green = << 4, red = << 8).
r_p5t:
	dc.l	$00000000,$00000008,$00010000,$00010008,$00020001,$00020009,$00030001,$00030009
	dc.l	$00040002,$0004000A,$00050002,$0005000A,$00060003,$0006000B,$00070003,$0007000B
	dc.l	$00080004,$0008000C,$00090004,$0009000C,$000A0005,$000A000D,$000B0005,$000B000D
	dc.l	$000C0006,$000C000E,$000D0006,$000D000E,$000E0007,$000E000F,$000F0007,$000F000F
	endc

	ifnd	R3C
; al_dist: d0.l <- D over pens 15 down to 15-d7: a3, a4 = ends of the two slots' colour words.
al_dist:
	movem.l	d1-d7/a2/a5,-(sp)
	move.l	a3,a2
	move.l	a4,a5
	move.w	d7,d6
	moveq	#0,d0
	moveq	#31,d5
.p1:	move.w	-(a2),d1
	move.w	-(a5),d2
	cmp.w	d1,d2
	beq.s	.p4	; same word: 0
	moveq	#2,d4	; B, G, R (bit 15 drops out of the last mask)
.p2:	move.w	d1,d3
	and.w	d5,d3
	move.w	d2,d7
	and.w	d5,d7
	sub.w	d7,d3
	bpl.s	.p3
	neg.w	d3
.p3:	add.w	d3,d0
	lsr.w	#5,d1
	lsr.w	#5,d2
	dbf	d4,.p2
.p4:	dbf	d6,.p1
	movem.l	(sp)+,d1-d7/a2/a5
	rts
	endc

; al_pres (fix 1, m3s1o2): which palettes occur in one layer's window (al_layer's cells). a2 = VRAM page,
; d3 = scroll x, d4 = scroll y. d2.w <- bit p: a cell of palette p (bset takes the attr byte mod 32: bits 0-3
; the palette, bit 4 folded, bits 5-7 drop out). Per row one jump into .blk (21 cells) per side of the
; wrap, each with its own base. Trashes d0-d1, d3-d6, a4-a6.
al_pres:
	move.l	a0,-(sp)
	move.w	d4,d5
	addq.w	#8,d4
	lsr.w	#4,d4	; first row (unwrapped)
	add.w	#8+240-1,d5
	lsr.w	#4,d5
	sub.w	d4,d5	; rows - 1
	move.w	d3,d6
	add.w	#320-1,d6
	lsr.w	#4,d6
	lsr.w	#4,d3
	sub.w	d3,d6	; columns - 1
	and.w	#31,d3	; first column
	moveq	#31,d1
	sub.w	d3,d1	; columns before the wrap - 1
	cmp.w	d6,d1
	bls.s	.w
	move.w	d6,d1
.w:	sub.w	d1,d6
	subq.w	#1,d6	; columns after the wrap - 1 (-1: none)
	moveq	#20,d0
	sub.w	d1,d0	; .blk cells skipped left of the wrap
	sub.w	d0,d3
	lsl.w	#2,d3	; that side's base offset in a row
	move.w	d0,d1
	add.w	d0,d0
	add.w	d1,d0
	add.w	d0,d0
	lea	.blk(pc),a6
	adda.w	d0,a6	; its entry
	moveq	#20,d0
	sub.w	d6,d0	; right of the wrap (d6 < 0: unused)
	move.w	d0,d1
	add.w	d0,d0
	add.w	d1,d0
	add.w	d0,d0
	lea	.blk(pc),a0
	adda.w	d0,a0
	neg.w	d1
	lsl.w	#2,d1	; its base offset (column 0)
	moveq	#0,d2
.row:	moveq	#31,d0
	and.w	d4,d0
	lsl.w	#7,d0
	lea	(a2,d0.w),a4
	lea	(a4,d3.w),a5
	jsr	(a6)
	tst.w	d6
	bmi.s	.rn
	lea	(a4,d1.w),a5
	jsr	(a0)
.rn:	addq.w	#1,d4
	dbf	d5,.row
	move.l	d2,d0
	swap	d0
	or.w	d0,d2
	move.l	(sp)+,a0
	rts
.blk:
AL_K	set	1
	rept	21
	move.b	AL_K(a5),d0
	bset	d0,d2
AL_K	set	AL_K+4
	endr
.blke:	rts
	ifne	.blke-.blk-126
	fail	"r_main.s: al_pres .blk is not 21 x 6 bytes"
	endc

; al_layer: per-palette window cell counts of one layer (rule 2; window = MAME lines 8-247, 320 pixels, as
; m3_palsim's objs_per_palette). a2 = VRAM page (32 x 32 longs: attr.w, tile.w), a3 = 16 w counters,
; d3 = scroll x, d4 = scroll y (effective, 9 bits). Trashes d0-d1, d3-d7, a4-a5.
al_layer:
	move.w	d4,d5
	addq.w	#8,d4
	lsr.w	#4,d4			; first row (unwrapped)
	add.w	#8+240-1,d5
	lsr.w	#4,d5
	sub.w	d4,d5			; rows - 1
	move.w	d3,d6
	add.w	#320-1,d6
	lsr.w	#4,d6
	lsr.w	#4,d3
	sub.w	d3,d6			; columns - 1
	and.w	#31,d3			; first column
	moveq	#31,d1
	sub.w	d3,d1			; columns before the wrap - 1
	cmp.w	d6,d1
	bls.s	.w
	move.w	d6,d1
.w:	sub.w	d1,d6
	subq.w	#1,d6			; columns after the wrap - 1 (-1: none)
	lsl.w	#2,d3
	addq.w	#1,d3			; + 1: the attr word's low byte
.row:	moveq	#31,d0
	and.w	d4,d0
	lsl.w	#7,d0
	lea	(a2,d0.w),a4
	lea	(a4,d3.w),a5
	move.w	d1,d7
.c1:	moveq	#15,d0
	and.b	(a5),d0
	addq.l	#4,a5
	add.w	d0,d0
	addq.w	#1,(a3,d0.w)
	dbf	d7,.c1
	move.w	d6,d7
	bmi.s	.rn
	lea	1(a4),a5
.c2:	moveq	#15,d0
	and.b	(a5),d0
	addq.l	#4,a5
	add.w	d0,d0
	addq.w	#1,(a3,d0.w)
	dbf	d7,.c2
.rn:	addq.w	#1,d4
	dbf	d5,.row
	rts
	ifd	R3C
; al_r3k (pal7, resident): R3c's routines at PMC in chip RAM: copied from r3c_cbeg (the resident's run copy, its
; vector fields relocated) when PMC lacks the signature (after r_init; after a harness halt's fast_mirror / poison),
; then the instruction caches flushed; PM's state starts again with them (al_r3i). Preserves all registers.
; pal11: R3C_XBLK (the product's tail form, m2.py R3C_TAIL) has no copy here (r3c_cbeg = r3c_cend: the dbf would
; copy 64 K longs over chip RAM): hal.s hal_r3c's copy at PMC is the only one, al_r3k is a bare rts.
al_r3k:
	ifnd	R3C_XBLK
	ifnd	R3C_FAST		; R3C_FAST: in place, no copy
	cmp.l	#R3C_SIG,PMC
	beq.s	.x
	movem.l	d0/a0-a1,-(sp)
	lea	r3c_cbeg(pc),a0
	lea	PMC,a1
	move.w	#(r3c_cend-r3c_cbeg)/4-1,d0
.c:	move.l	(a0)+,(a1)+
	dbf	d0,.c
	clr.l	PM+PM_MAGIC
	bsr	cpu_flush
	movem.l	(sp)+,d0/a0-a1
	endc
	endc
.x:	rts
	ifeq	M3_DEBUGPAL
; r_r3s (pal7, resident): r_pal2's hook (r_plan may follow a halt: the routines checked first).
r_r3s:	bsr.s	al_r3k
	jmp	PMC+R3E_W
	endc
; ---- R3c's routines (pal7): copied to PMC and run there only. Position-independent: only pc-relative
; references inside, constant addresses (PM, MAP_STORE_DIR, MAP_ARC_*) or the head's vector outside.
	cnop	0,4
	ifd	R3C_XBLK		; (pal8; pal9: the product's tail form, m2.py) the block outside the resident
r3c_cbeg:
r3c_cend:
	else
r3c_cbeg:	dc.l	R3C_SIG
	dc.l	gfx_unzx0	; R3V_ZX0
	dc.l	MAP_PFDATA	; R3V_PFD
	bra.w	al_r3g	; R3E_G
	bra.w	al_r3j	; R3E_J
	ifeq	M3_DEBUGPAL	; (pal8) r_pal's and r_pal2's hooks: M3_DEBUGPAL = 0 only
	bra.w	al_r3d	; R3E_D
	bra.w	al_r3w	; R3E_W
	endc
; al_r3c (R3c): PM's state valid, else al_r3i. Preserves all registers.
al_r3c:
	cmp.l	#PM_MAGIC_V,PM+PM_MAGIC
	bne.s	al_r3i
	cmp.l	#~PM_MAGIC_V,PM+PM_MAGIC+4
	bne.s	al_r3i
	rts
; al_r3i: every cache entry unknown, the byte -> pen-bits table, no rider, every row unknown (the next row compare
; has every bank converted and loaded again), the magic. Preserves all registers.
al_r3i:
	movem.l	d0-d3/a0,-(sp)
	lea	PMT,a0
	move.w	#PM_NTAB/2-1,d0
.t:	clr.l	(a0)+
	dbf	d0,.t
	lea	PM+PM_INV,a0
	moveq	#0,d1
.i:	moveq	#0,d3
	move.w	d1,d2
	bsr.s	.pp	; the right pixel: bits 6, 4, 2, 0
	move.w	d1,d2
	lsr.w	#1,d2
	bsr.s	.pp	; the left pixel: bits 7, 5, 3, 1
	move.w	d3,(a0)+
	addq.b	#1,d1
	bne.s	.i
	lea	PM+PM_RIDE,a0
	moveq	#PAL2BANK_SIZE/4-1,d0
.r:	clr.l	(a0)+
	dbf	d0,.r
	ifnd	R3C_KEEPOFF
	lea	PM+PM_ORIDE,a0	; lv3: no kept bank (PM_ORIDE, PM_OOWN: 64 b)
	moveq	#64/4-1,d0
.q:	clr.l	(a0)+
	dbf	d0,.q
	endc
	ifnd	R3G_EVERY
	clr.l	PM+PM_G5S	; lv5: no held give-way result
	clr.l	PM+PM_G5S+4
	endc
	lea	PM+PM_OSRC,a0
	move.l	#$fefefefe,d1
	moveq	#256/4-1,d0
.o:	move.l	d1,(a0)+
	dbf	d0,.o
	move.w	#1,PM+PM_MRG
	clr.w	PM+PM_RB
	move.l	#PM_MAGIC_V,PM+PM_MAGIC
	move.l	#~PM_MAGIC_V,PM+PM_MAGIC+4
	movem.l	(sp)+,d0-d3/a0
	rts
.pp:	moveq	#0,d0	; the pen: planes 2, 0, 3, 1 at bits 6, 4, 2, 0
	btst	#6,d2
	beq.s	.p1
	addq.w	#4,d0
.p1:	btst	#4,d2
	beq.s	.p2
	addq.w	#1,d0
.p2:	btst	#2,d2
	beq.s	.p3
	addq.w	#8,d0
.p3:	btst	#0,d2
	beq.s	.p4
	addq.w	#2,d0
.p4:	bset	d0,d3
	rts

; al_pmk (R3c): d0.w = a tile number of the set at hand (a0 = its page table, a1 = its cache base; PM_NPG, PM_LIM,
; PM_BLK) -> d0.w = its block's pen mask (bit p: pen p in the tile): absent or not loaded 1 (gfx_miss draws
; pen 0), a new block past PM_DCAP $FFFF. A new mask is worked out from the unpacked block (PM_INV) and kept.
; Trashes a6; preserves the rest.
al_pmk:
	and.l	#$ffff,d0
	ror.l	#6,d0	; d0.w = the page, bits 26-31 = tile & 63
	cmp.w	PM+PM_NPG,d0
	bhs.w	.ms
	move.l	(a0,d0.w*4),a6	; the page, 0: absent
	cmpa.w	#0,a6
	beq.w	.ms
	clr.w	d0
	rol.l	#6,d0
	move.w	(a6,d0.w*2),d0	; the block index ($FFFF: absent)
	cmp.w	PM+PM_LIM,d0
	bhs.s	.nc
	lea	(a1,d0.w*2),a6
	tst.w	(a6)
	beq.s	.dc
	move.w	(a6),d0
	rts
.nc:	cmp.w	#$ffff,d0
	beq.s	.ms
	sub.l	a6,a6	; no cache entry
.dc:	cmp.w	#PM_DCAP,PM+PM_NDEC
	bhs.s	.al
	movem.l	d1-d4/d6/a0-a2,-(sp)
	move.l	PM+PM_BLK,a0
	move.l	(a0,d0.l*4),d0	; the block, 0: not loaded
	beq.s	.nl
	addq.w	#1,PM+PM_NDEC
	move.l	d0,a0
	lea	PM+PM_TBUF,a1
	move.l	a6,-(sp)
	move.l	PMC+R3V_ZX0,a2	; pal7: the resident's gfx_unzx0 (a2 is trashed by it, restored below)
	jsr	(a2)
	move.l	(sp)+,a6
	lea	PM+PM_TBUF,a0
	lea	PM+PM_INV,a1
	moveq	#0,d0
	moveq	#0,d1
	moveq	#128-1,d2
.u:	move.b	(a0)+,d1
	or.w	(a1,d1.w*2),d0
	dbf	d2,.u
	movem.l	(sp)+,d1-d4/d6/a0-a2
	cmpa.w	#0,a6
	beq.s	.x
	move.w	d0,(a6)
.x:	rts
.nl:	movem.l	(sp)+,d1-d4/d6/a0-a2
.ms:	moveq	#1,d0
	rts
.al:	moveq	#-1,d0
	rts

; al_cmk (R3c): the window cells of one layer as al_layer counts them: each cell's tile mask (al_pmk, tile & $3FFF)
; ORed into its palette's mask. a2 = VRAM page, a3 = the layer's 16 masks, d3 = scroll x, d4 = scroll y; al_pmk's
; a0, a1 and memory set. Trashes d0-d7, a4-a6.
al_cmk:
	move.w	d4,d5
	addq.w	#8,d4
	lsr.w	#4,d4	; first row (unwrapped)
	add.w	#8+240-1,d5
	lsr.w	#4,d5
	sub.w	d4,d5	; rows - 1
	move.w	d3,d6
	add.w	#320-1,d6
	lsr.w	#4,d6
	lsr.w	#4,d3
	sub.w	d3,d6	; columns - 1
	and.w	#31,d3	; first column
	moveq	#31,d1
	sub.w	d3,d1	; columns before the wrap - 1
	cmp.w	d6,d1
	bls.s	.w
	move.w	d6,d1
.w:	sub.w	d1,d6
	subq.w	#1,d6	; columns after the wrap - 1 (-1: none)
	lsl.w	#2,d3
.row:	moveq	#31,d0
	and.w	d4,d0
	lsl.w	#7,d0
	lea	(a2,d0.w),a4
	lea	(a4,d3.w),a5
	move.w	d1,d7
	bsr.s	.cs
	move.w	d6,d7
	bmi.s	.rn
	move.l	a4,a5
	bsr.s	.cs
.rn:	addq.w	#1,d4
	dbf	d5,.row
	rts
.cs:	move.w	2(a5),d0
	and.w	#$3fff,d0
	bsr	al_pmk
	moveq	#15,d2
	and.b	1(a5),d2
	add.w	d2,d2
	or.w	d0,(a3,d2.w)
	addq.l	#4,a5
	dbf	d7,.cs
	rts
; al_r3g (R3c, pal1 rule R3u_h4_g0_c1; r_alloc's overflow path, more than 16 on screen): the masks (SPR pieces,
; FG / BG window cells; FG and SPR without pen 0), the least conflict count PMIN per on-screen slot, the key, the
; n - 16 least keys give way (RIDE $FF, AL_NOUT; rule 7 C: a holder frees its bank, ft = n). a0 = snapshot,
; a1 = AL, d6 = slots on screen, d7 = n. Out: a4 = the end of AL_NEW's kept newcomers (ascending). Preserves
; d6-d7/a0-a1; trashes d0-d5, a2-a3, a5-a6.
al_r3g:	movem.l	d6-d7/a0-a1,-(sp)
	bsr	al_r3c
	ifnd	R3G_EVERY		; lv5: the on-screen set (d1:d0, bit s = slot s) and 16 + the newcomers (on screen, no bank)
	moveq	#0,d0
	moveq	#0,d1
	moveq	#16,d2
	moveq	#PAL2BANK_SIZE-1,d3
.v1:	add.l	d0,d0
	addx.l	d1,d1
	tst.w	AL_USES(a1,d3.w*2)
	beq.s	.v2
	addq.l	#1,d0
	tst.b	AL_HELD(a1,d3.w)
	bne.s	.v2
	addq.w	#1,d2
.v2:	dbf	d3,.v1
	lea	PM+PM_G5,a2	; held: the snapshot right after the last one through here, the same set, its 16 kept
	sf	PM_G5F-PM_G5(a2)	; slots all holding (newcomers = n - 16: the last givers), renders left
	sf	PM_G5M-PM_G5(a2)
	cmp.l	(a2),d7
	bne.s	.vf
	cmp.w	d6,d2
	bne.s	.vf
	cmp.l	PM_G5S-PM_G5(a2),d0
	bne.s	.vf
	cmp.l	PM_G5S+4-PM_G5(a2),d1
	bne.s	.vf
	subq.w	#1,PM_G5C-PM_G5(a2)
	bcs.s	.vf
	st	PM_G5F-PM_G5(a2)
	ALW	move.l,SN_BGX(a0),MAP_TINDEX+AL_BASE+AL_WIN,d3	; the FG / BG masks held too when both windows stand (the same cells; a
	cmp.l	PM_G5W-PM_G5(a2),d3	; tilemap write inside them waits for the next full rule: R3G_K)
	bne.s	.vs
	ALW	move.l,SN_FGX(a0),MAP_TINDEX+AL_BASE+AL_WIN+4,d3
	cmp.l	PM_G5W+4-PM_G5(a2),d3
	bne.s	.vs
	st	PM_G5M-PM_G5(a2)
	bra.s	.vs
.vf:	move.w	#R3G_K-1,PM_G5C-PM_G5(a2)
.vs:	move.l	d7,(a2)
	addq.l	#1,(a2)+
	move.l	d0,(a2)+
	move.l	d1,(a2)+
	ALW	move.l,SN_BGX(a0),MAP_TINDEX+AL_BASE+AL_WIN,(a2)+
	ALW	move.l,SN_FGX(a0),MAP_TINDEX+AL_BASE+AL_WIN+4,(a2)
	ifd	R3G_MHOLD		; lv5 measuring only: the masks held too (al_r3j then works on the last ones)
	tst.b	PM+PM_G5F
	bne	.vg
	endc
	endc
	lea	PM+PM_MASK,a2
	moveq	#PAL2BANK_SIZE/2-1,d0
	ifnd	R3G_EVERY
	tst.b	PM+PM_G5M
	beq.s	.z
	lea	2*16*PAL_SPR(a2),a2	; lv5: the FG / BG masks held: SPR's only
	moveq	#16/2-1,d0
	endc
.z:	clr.l	(a2)+
	dbf	d0,.z
	clr.w	PM+PM_NDEC
	move.l	a0,a5
	lea	MAP_STORE_DIR,a2
	moveq	#0,d1	; no store: every tile counts as pen 0 only
	cmp.l	#SD_MAGIC_V,SD_MAGIC(a2)
	bne.s	.n0
	cmp.w	#SD_VERSION_V,SD_VERSION(a2)
	bne.s	.n0
	move.w	SD_SPR_NPAGES(a2),d1
.n0:	move.w	d1,PM+PM_NPG
	move.w	#PM_NTAB,PM+PM_LIM
	move.l	SD_SPR_BLOCKS(a2),PM+PM_BLK
	move.l	SD_SPR_PAGES(a2),a0
	lea	PMT,a1
	move.w	SN_NPIECES(a5),d5
	beq.s	.s9
	move.l	SN_PIECES(a5),a3
	lea	PM+PM_MASK+2*16*PAL_SPR,a4
	subq.w	#1,d5
.s1:	move.w	PC_TILE(a3),d0
	bsr	al_pmk
	moveq	#15,d2
	and.b	PC_ATTR(a3),d2
	add.w	d2,d2
	or.w	d0,(a4,d2.w)
	addq.l	#PC_SIZE,a3
	dbf	d5,.s1
.s9:
	ifnd	R3G_EVERY
	tst.b	PM+PM_G5M	; lv5: the FG / BG masks held (their windows stand)
	bne	.vm
	endc
	moveq	#0,d1
	tst.w	PM+PM_NPG
	beq.s	.t0
	move.w	SD_TILE_NPAGES(a2),d1
.t0:	move.w	d1,PM+PM_NPG
	move.l	SD_TILE_BLOCKS(a2),d0
	move.l	d0,PM+PM_BLK
	sub.l	SD_SPR_BLOCKS(a2),d0
	asr.l	#2,d0	; key offset of the tile set (static stores: its table follows the sprites'; bank: 0)
	moveq	#0,d1
	lea	PMT,a1
	cmp.l	#PM_NTAB,d0
	bhs.s	.t1	; negative or past the table: no cache entry
	move.w	#PM_NTAB,d1
	sub.w	d0,d1
	add.l	d0,a1
	add.l	d0,a1
.t1:	move.w	d1,PM+PM_LIM
	move.l	SD_TILE_PAGES(a2),a0
	ALW	move.l,SN_BGX(a5),MAP_TINDEX+AL_BASE+AL_WIN,-(sp)	; BG x.w, y.w (al_cmk trashes a5)
	lea	MAP_ARC_FGVRAM,a2
	lea	PM+PM_MASK+2*16*PAL_FG,a3
	ALW	move.w,SN_FGX(a5),MAP_TINDEX+AL_BASE+AL_WIN+4,d3
	move.w	SN_FGY(a5),d4
	bsr	al_cmk
	move.l	(sp)+,d4
	move.l	d4,d3
	swap	d3
	lea	MAP_ARC_BGVRAM,a2
	lea	PM+PM_MASK+2*16*PAL_BG,a3
	bsr	al_cmk
.vm:	movem.l	(sp),d6-d7/a0-a1
	lea	PM+PM_MASK,a2
	moveq	#16-1,d0
.p0:	and.w	#$fffe,2*16*PAL_FG(a2)
	and.w	#$fffe,2*16*PAL_SPR(a2)
	addq.l	#2,a2
	dbf	d0,.p0
	ifnd	R3G_EVERY
	tst.b	PM+PM_G5F	; lv5: the last result held: every newcomer (the last givers) gives way again,
	beq.s	.vn		; no holder frees its bank, no newcomer is kept (the masks above stay fresh for al_r3j)
.vg:	lea	PM+PM_RIDE,a2
	moveq	#PAL2BANK_SIZE-1,d1
.v5:	tst.w	AL_USES(a1,d1.w*2)
	beq.s	.v6
	tst.b	AL_HELD(a1,d1.w)
	bne.s	.v6
	st	(a2,d1.w)
	addq.l	#1,AL_NOUT(a1)
.v6:	dbf	d1,.v5
	lea	AL_NEW(a1),a4
	movem.l	(sp)+,d6-d7/a0-a1
	rts
.vn:
	endc
	lea	PM+PM_PMIN,a2	; PMIN[a] = least over on-screen b != a of C(a, b) (pairs once; both 0: skipped)
	moveq	#PAL2BANK_SIZE-1,d0
.pi:	move.w	#$ff,(a2)+
	dbf	d0,.pi
	lea	PM+PM_PMIN,a2
	lea	PM+PM_MASK,a3
	moveq	#0,d1	; a
.pa:	tst.w	AL_USES(a1,d1.w*2)
	beq.s	.pn
	move.w	d1,d0
	bsr	al_cb
	move.l	a6,a4	; a's colours
	move.w	d1,d2	; b
.pb:	addq.w	#1,d2
	cmp.w	#PAL2BANK_SIZE,d2
	bhs.s	.pn
	tst.w	AL_USES(a1,d2.w*2)
	beq.s	.pb
	move.w	(a2,d1.w*2),d3
	or.w	(a2,d2.w*2),d3
	beq.s	.pb
	move.w	(a3,d1.w*2),d3
	and.w	(a3,d2.w*2),d3
	move.w	d2,d0
	bsr	al_cb
	bsr	al_cnt
	cmp.w	(a2,d1.w*2),d5
	bhs.s	.q1
	move.w	d5,(a2,d1.w*2)
.q1:	cmp.w	(a2,d2.w*2),d5
	bhs.s	.pb
	move.w	d5,(a2,d2.w*2)
	bra.s	.pb
.pn:	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.pa
	lea	PM+PM_KEY,a4	; KEY = (w x PMIN (x4 held)) << 10 | min(uses, 511) << 1 | held; off screen -1
	moveq	#0,d1
.k1:	moveq	#-1,d0
	move.w	AL_USES(a1,d1.w*2),d2
	beq.s	.k9
	cmp.w	#511,d2
	bls.s	.k2
	move.w	#511,d2
.k2:	moveq	#0,d4
	move.w	(a3,d1.w*2),d3
	beq.s	.k5
.k4:	addq.w	#1,d4
	move.w	d3,d0
	subq.w	#1,d0
	and.w	d0,d3
	bne.s	.k4
.k5:	tst.w	d4
	bne.s	.k6
	moveq	#1,d4
.k6:	moveq	#0,d0
	move.w	d2,d0
	lsl.l	#7,d0
	divu.w	d4,d0	; w = (uses << 7) / pens (quotient)
	mulu.w	(a2,d1.w*2),d0
	tst.b	AL_HELD(a1,d1.w)
	beq.s	.k7
	lsl.l	#2,d0
.k7:	lsl.l	#8,d0
	lsl.l	#2,d0
	add.w	d2,d2
	or.w	d2,d0
	tst.b	AL_HELD(a1,d1.w)
	beq.s	.k9
	addq.l	#1,d0
.k9:	move.l	d0,(a4,d1.w*4)
	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.k1
	lea	PM+PM_RIDE,a2	; the n - 16 least keys give way (strict <: equal keys, the lower slot)
	move.w	d6,d5
	sub.w	#16+1,d5
.g1:	moveq	#-1,d3
	moveq	#-1,d4
	moveq	#0,d1
.g2:	move.l	(a4,d1.w*4),d0
	cmp.l	d3,d0
	bhs.s	.g3
	move.l	d0,d3
	move.w	d1,d4
.g3:	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.g2
	tst.w	d4
	bmi.s	.g9
	moveq	#-1,d0
	move.l	d0,(a4,d4.w*4)
	st	(a2,d4.w)
	addq.l	#1,AL_NOUT(a1)
	moveq	#0,d2
	move.b	AL_HELD(a1,d4.w),d2
	beq.s	.g4
	clr.b	AL_HELD(a1,d4.w)	; rule 7 (C): a holder that gives way frees its bank (ft = n)
	clr.b	AL_OWN-1(a1,d2.w)
	move.l	d7,AL_FT-4(a1,d2.w*4)
.g4:	dbf	d5,.g1
.g9:	lea	AL_NEW(a1),a4	; kept newcomers: on screen, no bank, not given way (ascending)
	moveq	#0,d1
.n1:	tst.w	AL_USES(a1,d1.w*2)
	beq.s	.n2
	tst.b	AL_HELD(a1,d1.w)
	bne.s	.n2
	cmp.b	#$ff,(a2,d1.w)
	beq.s	.n2
	move.b	d1,(a4)+
.n2:	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.n1
	movem.l	(sp)+,d6-d7/a0-a1
	rts

; al_r3j (R3c; r_alloc's .d9, every full-path snapshot): the slots that gave way (RIDE $FF), by uses descending,
; each ride in the holder's bank whose content (CW, CDEF) differs least on its pens; its pens not yet in the content
; are added (CW, SRC; RB). Then the rows: a bank whose SRC row changed is converted and loaded again (PFD_PCV_A/B,
; PFD_PRG cleared). <= 16 on screen: only undoes the last merge (MRG). a1 = AL, d6 = slots on screen. Preserves all.
al_r3j:	movem.l	d0-d7/a0-a6,-(sp)
	cmp.w	#16,d6
	bhi.s	.j1
	bsr	al_r3c
	tst.w	PM+PM_MRG
	beq	.jx
.j1:	lea	PM+PM_RIDE,a2
	moveq	#PAL2BANK_SIZE-1,d0
.j2:	cmp.b	#$ff,(a2)
	beq.s	.j3
	clr.b	(a2)
.j3:	addq.l	#1,a2
	dbf	d0,.j2
	lea	PM+PM_SRC,a2
	moveq	#256/4-1,d0
.j4:	clr.l	(a2)+
	dbf	d0,.j4
	clr.w	PM+PM_RB
	cmp.w	#16,d6
	bls	.rw
	lea	PM+PM_MASK,a4	; per bank: CDEF = its holder's mask, CW = its holder's colours
	lea	PM+PM_CDEF,a5
	lea	PM+PM_CW,a3
	moveq	#0,d1
.m1:	moveq	#0,d2
	moveq	#0,d0
	move.b	AL_OWN(a1,d1.w),d0
	beq.s	.m3
	subq.w	#1,d0
	move.w	(a4,d0.w*2),d2
	bsr	al_cb
	move.l	d1,d0
	lsl.w	#5,d0
	lea	(a3,d0.w),a2
	moveq	#8-1,d0
.m2:	move.l	(a6)+,(a2)+
	dbf	d0,.m2
.m3:	move.w	d2,(a5,d1.w*2)
	addq.w	#1,d1
	cmp.w	#16,d1
	blo.s	.m1
.l1:	moveq	#-1,d4	; the slot that gave way with the most uses (strict >: equal, the lower slot)
	moveq	#0,d3
	lea	PM+PM_RIDE,a2
	moveq	#0,d1
.l2:	cmp.b	#$ff,(a2,d1.w)
	bne.s	.l3
	move.w	AL_USES(a1,d1.w*2),d0
	cmp.w	d3,d0
	bls.s	.l3
	move.w	d0,d3
	move.w	d1,d4
.l3:	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.l2
	tst.w	d4
	ifnd	R3C_KEEPOFF
	bmi	.sv
	else
	bmi	.rw
	endc
	move.w	d4,d0
	bsr	al_cb
	move.l	a6,a4	; s's colours
	lea	PM+PM_MASK,a2
	move.w	(a2,d4.w*2),d7	; mask[s]
	moveq	#-1,d6	; the bank
	moveq	#17,d2	; its count
	moveq	#0,d1	; holders by slot
.h1:	moveq	#0,d0
	move.b	AL_HELD(a1,d1.w),d0
	beq.s	.h3
	subq.w	#1,d0
	move.w	d7,d3
	and.w	(a5,d0.w*2),d3
	move.w	d0,d5
	lsl.w	#5,d5
	lea	(a3,d5.w),a6
	bsr	al_cnt
	cmp.w	d2,d5
	bhs.s	.h3	; strict <: equal, the lower holder
	move.w	d5,d2
	move.w	d0,d6
	tst.w	d5
	beq.s	.h4
.h3:	addq.w	#1,d1
	cmp.w	#PAL2BANK_SIZE,d1
	blo.s	.h1
.h4:	tst.w	d6
	bpl.s	.h5
	moveq	#0,d6	; no holder (not reached: 16 hold a bank)
.h5:
	ifnd	R3C_KEEPOFF		; lv3 (stable rider banks): s keeps the bank it rode in the last snapshot above 16 (PM_ORIDE) when
	moveq	#0,d0		; that bank has the same holder (PM_OOWN) and s's pens conflict there no more than in the fresh pick d6
	lea	PM+PM_ORIDE,a2	; (d2) + R3C_HYST; else the fresh pick (as before)
	move.b	(a2,d4.w),d0
	subq.w	#1,d0
	cmp.w	#16,d0
	bhs.s	.h7	; none
	cmp.w	d0,d6
	beq.s	.h7	; the fresh pick itself
	moveq	#0,d1
	move.b	AL_OWN(a1,d0.w),d1
	beq.s	.h7	; the bank is free
	lea	PM+PM_OOWN,a2
	cmp.b	(a2,d0.w),d1
	bne.s	.h7	; another holder
	move.w	d7,d3
	and.w	(a5,d0.w*2),d3
	move.w	d0,d5
	lsl.w	#5,d5
	lea	(a3,d5.w),a6
	bsr	al_cnt
	ifne	R3C_HYST
	sub.w	#R3C_HYST,d5
	endc
	cmp.w	d2,d5
	bgt.s	.h7	; a better bank: re-picked
	move.w	d0,d6
.h7:
	endc
	move.w	(a5,d6.w*2),d0
	not.w	d0
	and.w	d7,d0	; s's pens not in the content yet
	beq.s	.f9
	or.w	d0,(a5,d6.w*2)
	move.w	PM+PM_RB,d1
	bset	d6,d1
	move.w	d1,PM+PM_RB
	move.w	d6,d1
	lsl.w	#5,d1
	lea	(a3,d1.w),a6
	lea	PM+PM_SRC,a2
	move.w	d6,d1
	lsl.w	#4,d1
	add.w	d1,a2
	move.w	d4,d1
	addq.w	#1,d1
	move.l	a4,a0
.f1:	lsr.w	#1,d0
	bcc.s	.f2
	move.w	(a0),(a6)
	move.b	d1,(a2)
.f2:	addq.l	#2,a0
	addq.l	#2,a6
	addq.l	#1,a2
	tst.w	d0
	bne.s	.f1
.f9:	lea	PM+PM_RIDE,a2
	move.w	d6,d0
	addq.w	#1,d0
	move.b	d0,(a2,d4.w)
	bra	.l1
	ifnd	R3C_KEEPOFF
.sv:	lea	PM+PM_RIDE,a2	; lv3: this snapshot's riders (RIDE) and holders (AL_OWN), for the next keep test
	lea	PM+PM_ORIDE,a3
	moveq	#PAL2BANK_SIZE-1,d0
.s1:	move.b	(a2)+,(a3)+
	dbf	d0,.s1
	lea	AL_OWN(a1),a2	; PM_OOWN follows PM_ORIDE
	moveq	#16-1,d0
.s2:	move.b	(a2)+,(a3)+
	dbf	d0,.s2
	endc
.rw:
	ifeq	M3_DEBUGPAL
	lea	PM+PM_SRC,a2
	lea	PM+PM_OSRC,a3
	move.l	PMC+R3V_PFD,a4
	lea	PFD_PCV(a4),a4	; PFD_PCV_A, PFD_PCV_B, PFD_PRG: 3 x 16 b
	moveq	#0,d1
.w1:	moveq	#4-1,d0
	move.l	a2,a5
	move.l	a3,a6
.w2:	cmpm.l	(a5)+,(a6)+
	dbne	d0,.w2
	beq.s	.w4
	move.l	(a2),(a3)
	move.l	4(a2),4(a3)
	move.l	8(a2),8(a3)
	move.l	12(a2),12(a3)
	clr.b	(a4,d1.w)
	clr.b	16(a4,d1.w)
	clr.b	32(a4,d1.w)
.w4:	lea	16(a2),a2
	lea	16(a3),a3
	addq.w	#1,d1
	cmp.w	#16,d1
	blo.s	.w1
	endc
	move.w	PM+PM_RB,PM+PM_MRG
.jx:	movem.l	(sp)+,d0-d7/a0-a6
	rts

	ifeq	M3_DEBUGPAL		; (pal8) al_r3d, al_r3w: M3_DEBUGPAL = 0 only (PFD_PCV is defined there only)
; al_r3d (R3c; r_pal's D6): d0 = s + 1 of a slot whose colours changed and that holds no bank. If it rides in a
; merged bank (RIDE, RB), that bank is converted and loaded again (its PFD_PCV_A/B, PFD_PRG bytes cleared).
; Preserves all registers.
al_r3d:	cmp.l	#PM_MAGIC_V,PM+PM_MAGIC
	bne.s	.x
	movem.l	d1-d2/a0,-(sp)
	lea	PM+PM_RIDE-1,a0
	moveq	#0,d1
	move.b	(a0,d0.w),d1
	beq.s	.y
	cmp.b	#$ff,d1
	beq.s	.y
	subq.w	#1,d1
	move.w	PM+PM_RB,d2
	btst	d1,d2
	beq.s	.y
	move.l	PMC+R3V_PFD,a0
	lea	PFD_PCV(a0,d1.w),a0
	clr.b	(a0)
	clr.b	16(a0)
	clr.b	32(a0)
.y:	movem.l	(sp)+,d1-d2/a0
.x:	rts

; al_r3w (R3c; r_pal2's conversion): -1(a0) = bank + 1, a6 = its source row (PFD_PPAL). A bank with riders (RB):
; a6 = its merged row PM_CW. Preserves all registers but a6.
al_r3w:	cmp.l	#PM_MAGIC_V,PM+PM_MAGIC
	bne.s	.x
	movem.l	d0-d1,-(sp)
	moveq	#0,d0
	move.b	-1(a0),d0
	subq.w	#1,d0
	move.w	PM+PM_RB,d1
	btst	d0,d1
	beq.s	.y
	lsl.w	#5,d0
	lea	PM+PM_CW,a6
	add.w	d0,a6
.y:	movem.l	(sp)+,d0-d1
.x:	rts
	endc

; al_cb: d0.w = slot -> a6 = its 16 colour words in ARC_PALETTE (block (d0 + 16) mod 48, as al_blk). Trashes d0.
al_cb:	add.w	#16,d0
	cmp.w	#PAL2BANK_SIZE,d0
	blo.s	.b1
	sub.w	#PAL2BANK_SIZE,d0
.b1:	lsl.w	#5,d0
	lea	MAP_ARC_PALETTE,a6
	add.w	d0,a6
	rts

; al_cnt: d3.w = pens, a4 / a6 = two rows of 16 colour words -> d5.w = the pens of d3 whose words differ.
; Trashes d3.
al_cnt:	moveq	#0,d5
	move.l	a4,-(sp)
	move.l	a6,-(sp)
.c1:	lsr.w	#1,d3
	bcc.s	.c2
	cmpm.w	(a4)+,(a6)+
	beq.s	.c3
	addq.w	#1,d5
	bra.s	.c3
.c2:	addq.l	#2,a4
	addq.l	#2,a6
.c3:	tst.w	d3
	bne.s	.c1
	move.l	(sp)+,a6
	move.l	(sp)+,a4
	rts
	cnop	0,4
r3c_cend:
	ifnd	R3C_FAST		; lv5: R3C_FAST runs them in place (no copy at PMC): no bound
	ifgt	r3c_cend-r3c_cbeg-PM_CODESZ
	fail	"r_main.s: R3c's routines do not fit PM_CODESZ"
	endc
	endc
	endc
	endc
	endc

; r_plan: the render of r_snap into buffer d6, tag d7 (section 8.3 order). a4/a5/a6 as above.
r_plan:
	movem.l	d0-d7/a0-a3,-(sp)
	ifd	BN_DUMP
	bsr	bn_rgs			; bench dump disk K4 (debug, bench.s): the render history
	endc
	lea	MAP_R_SNAP,a2
	move.w	d6,d0
	bsr	pf_view
	move.l	a0,a1			; a1 = target view
	move.l	a2,a0			; a0 = r_snap
	move.w	d6,d0
	bsr	bq_begin		; chain buffer = target buffer
	R_PH0
	bsr	pf_prepare		; group 1; a2 = dirty list
	R_PH	RL_PHPPREP
	bsr	spr_prepare		; groups 2, 3
	R_PH	RL_PHSPREP
	bsr	pf_emit			; group 4
	R_PH	RL_PHPEMIT
	bsr	spr_emit		; group 5
	R_PH	RL_PHSEMIT
	ifd	M4_DIAG			; s8r: defined by hal.s only; the m2test builds have no hal.s
	ifne	M4_DIAG
	bsr	dg_rec			; s8t1d: the blink recorder (hal.s)
	endc
	endc
	move.l	d7,BV_TAG(a1)
	ifd	C1_S5
	bsr	r_c1e			; C1 S5: the late step (Y's palette and display list: the copper reads them until
	dc.w	12			; the waiting render's chain moves COP1LC) after that chain's end
	endc
	ifd	C1_S2
	ifeq	M3_DEBUGPAL
	move.l	RV_PLOG(a5),a3		; C1 S2: the palette's late step (conversion, links, PFD_PJE), before the list
	ifd	C1RP
	bsr	r_c1xa			; (C1RP) r_pal2's length, unmasked
	endc
	bsr	r_pal2
	ifd	C1RP
	bsr	r_c1xb
	endc
	endc
	endc
	move.w	d6,d0
	bsr	r_list			; display list of the target buffer
	lea	RV_SLOT(a5),a2		; export slot image of this render
	move.l	d7,ES_TAG(a2)
	move.l	SN_TICK(a0),ES_TICK(a2)
	move.l	SN_BGX(a0),ES_BGX(a2)	; BGX, BGY
	move.l	SN_FGX(a0),ES_FGX(a2)	; FGX, FGY
	move.l	SN_FGVRAM(a0),ES_FGVRAM(a2)
	move.l	SN_P2B(a0),ES_SIZE(a2)	; M3 S1: its pal2bank travels with the image (RV_WSLOT, r_export)
	move.l	SN_BGVRAM(a0),ES_BGVRAM(a2)
	move.w	SN_NPIECES(a0),ES_NPIECES(a2)
	move.w	SN_FLAGS(a0),ES_FLAGS(a2)
	move.l	SN_PIECES(a0),ES_PIECES(a2)
	move.w	d6,ES_BUF(a2)
	move.w	SN_SRC(a0),ES_SRC(a2)
	clr.l	ES_FRAME(a2)
	move.l	SN_FRAME(a0),ES_SNAPFRAME(a2)
	lea	MAP_COP_LIST_A,a0
	tst.w	d6
	beq.s	.la
	lea	MAP_COP_LIST_B,a0
.la:	move.l	a0,ES_LIST(a2)
	move.w	RV_PID(a5),d0
	bsr	bq_end			; group 6: done id, the self-swap
	ifd	C1_S5
	move.w	bq_used(pc),d0		; C1 S5 (counter): a chain in two buffers (no start beside it: r_echk)
	subq.w	#1,d0
	beq.s	.c1l
	lea	r_c1n+4(pc),a3
	addq.l	#1,(a3)
.c1l:
	endc
	bsr	bq_submit
	R_PH	RL_PHTAIL
	move.w	d6,RV_PBUF(a5)
	move.l	d7,RV_PTAG(a5)
	clr.w	RV_DONE(a5)
	clr.w	RV_LATE(a5)
	move.w	#RS_RUN,RV_STATE(a5)
	move.w	#1,RV_STRB(a5)
	ifne	R_DIRECT
	clr.w	RV_STRB(a5)		; direct mode: the blits ran already
	endc
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; planned before the previous render's commit: the chain
	beq.s	.nw			; start waits for it (r_strobe)
	addq.l	#1,MAP_R_STATS+RT_EWAIT
	move.l	RV_PLOG(a5),a2
	or.w	#SNS_EWAIT,RL_SRC(a2)
.nw:
	endc
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; ============================================================================== r_chkdone
; The pending render's done id in r_done (only the final round writes it)?
r_chkdone:
	tst.w	RV_DONE(a5)
	bne.s	.x
	move.l	d0,-(sp)
	move.w	MAP_R_DONE,d0
	cmp.w	RV_PID(a5),d0
	bne.s	.n
	move.w	#1,RV_DONE(a5)
	move.l	ST_FRAMES(a4),d0	; RV_DONEF: the frame of this read. A VERTB pending (r_tickend
	btst	#5,INTREQR+1(a6)	; reads with VERTB masked) means the next frame, whose handler
	beq.s	.df			; has not counted it (as r_blten's RV_BLTONF)
	addq.l	#1,d0
.df:	move.l	d0,RV_DONEF(a5)
	addq.l	#1,ST_RDONE(a4)
	move.l	a3,-(sp)
	move.l	RV_PLOG(a5),a3
	moveq	#0,d0
	move.w	RL_BLOCKS(a3),d0
	add.l	d0,ST_RBLOCKS(a4)
	move.l	ST_FRAMES(a4),RL_FDONE(a3)
	move.l	(sp)+,a3
.n:	move.l	(sp)+,d0
.x:	rts

; ============================================================================== r_commit
; The pending render (buffer d1.w) is on screen: export prev <- cur <- it, then pf_commit,
; spr_commit with the view now shown.
r_commit:
	movem.l	d0-d1/a0-a2,-(sp)
	lea	RV_SLOT(a5),a1
	move.l	RV_PLOG(a5),a2
	bsr	r_export
	move.w	#RS_FREE,RV_STATE(a5)
	clr.w	RV_STRB(a5)
	clr.w	RV_TESEEN(a5)
	move.l	ST_FRAMES(a4),RV_FREEF(a5)
	move.w	d1,d0
	bsr	pf_view
	move.l	a0,a1
	bsr	pf_commit
	bsr	spr_commit
	movem.l	(sp)+,d0-d1/a0-a2
	rts

; r_export: the render with the slot image a1 and the ring record a2 is on screen in buffer d1.w:
; export prev <- cur <- it, RL_FSHOWN, RV_SHOWN. Trashes a1.
r_export:
	ifd	BN_DIAG
	bsr	bn_dgrec		; bench diagnostic disk (src/bench/bench.s): sums of the buffer shown
	endc
	ifd	BN_DUMP
	bsr	bn_dexp			; bench dump disk (debug, bench.s): mouse / --dump-at dumps
	endc
	movem.l	d0/a0/a3,-(sp)
	move.l	ES_SIZE(a1),MAP_R_VARS+RV_XP2B	; M3 S1: a1 = slot image + its pal2bank
	lea	MAP_R_EXPORT+EX_CUR,a0
	lea	MAP_R_EXPORT+EX_PREV,a3
	moveq	#ES_SIZE/4-1,d0
.p:	move.l	(a0)+,(a3)+
	dbf	d0,.p
	lea	MAP_R_EXPORT+EX_PAL2BANK,a0	; m3s1x: prev's table = the one cur had,
	lea	MAP_R_EXPORT+EX_P2BPREV,a3	; copied before cur changes (cut-reader order)
	moveq	#PAL2BANK_SIZE/4-1,d0
.pp:	move.l	(a0)+,(a3)+
	dbf	d0,.pp
	; cur <- the render, in an order that an outside reader may cut at any instruction (m2check
	; reads the export at the emulator's frame end, a few lines after line 0: about where a
	; VERTB handler's commit is). The commit frame first: until then cur is the old render,
	; whole; from then on cur's commit frame is this frame, later than the frame that reader
	; has on screen, so its rule (the slot whose commit frame <= the frame shown) takes prev,
	; the old render, whole since the loop above.
	ifne	ES_SIZE-(ES_FRAME+8)
	fail	"r_export: ES_FRAME must be the slot's last long but one"
	endc
	lea	MAP_R_EXPORT,a0
	move.l	ST_FRAMES(a4),d0
	move.l	d0,EX_CUR+ES_FRAME(a0)
	move.l	d0,RL_FSHOWN(a2)
	lea	EX_CUR(a0),a3
	moveq	#ES_FRAME/4-1,d0
.c:	move.l	(a1)+,(a3)+
	dbf	d0,.c
	addq.l	#4,a1			; ES_FRAME: written above
	addq.l	#4,a3
	move.l	(a1)+,(a3)+		; ES_SNAPFRAME
	addq.l	#1,EX_COMMITS(a0)
	move.l	EX_CUR+ES_TAG(a0),ST_RSHOWN(a4)
	move.w	d1,RV_SHOWN(a5)
	move.l	MAP_R_VARS+RV_XP2B,d0	; M3 S1: the committed render's pal2bank -> EX_PAL2BANK
	beq.s	.xp			; (cur's table; prev's: EX_P2BPREV, copied above)
	move.l	d0,a0
	lea	MAP_R_EXPORT+EX_PAL2BANK,a3
	moveq	#PAL2BANK_SIZE/4-1,d0
.xq:	move.l	(a0)+,(a3)+
	dbf	d0,.xq
	ifne	M3_ALLOC
	suba.l	#MAP_R_VARS+RV_P2BS+PAL2BANK_SIZE,a0 ; part 5: table end -> the set's record (two address
	adda.l	#MAP_TINDEX+AL_BASE+AL_REC,a0	; fields: the fast profile relocates each)
	lea	MAP_R_EXPORT+EX_ALLOC,a3
	moveq	#AR_SIZE/4-1,d0
.xr:	move.l	(a0)+,(a3)+
	dbf	d0,.xr
	endc
.xp:
	movem.l	(sp)+,d0/a0/a3
	rts

; r_target: out d6.l = the buffer a new render draws into; the one place that chooses it: the
; buffer that does not hold the newest complete render. That render is the waiting one when one
; waits for its swap (early planning: the target is then the buffer still shown), else the one
; shown.
r_target:
	moveq	#1,d6
	ifne	R_EP
	tst.w	RV_WAIT(a5)
	beq.s	.s
	sub.w	RV_WBUF(a5),d6
	rts
.s:
	endc
	sub.w	RV_SHOWN(a5),d6
	rts

; ============================================================================== early planning
; r_wake: level 1 (hal.s hal_soft; INTREQ bit R_WAKE_BIT, raised by the copper): a chain's end
; ran through, after its done blit and its COP1LC move. Notes that chain's id (r_done: no later
; chain has started, r_strobe starts one only after this one's commit) and returns; the
; interrupt itself has ended the main thread's STOP wait (hal_tick_end then calls r_early).
r_wake:	move.w	MAP_R_DONE,MAP_R_VARS+RV_CEID
	ifd	BN_DUMP
	move.l	d0,-(sp)		; bench dump disk (debug, bench.s bn_bbc): BBUSY and beam
	moveq	#0,d0			; at the chain-end wake
	bsr	bn_bbc
	move.l	(sp)+,d0
	endc
	move.w	#R_WAKE_CLR,CUSTOM+INTREQ
	move.w	#R_WAKE_CLR,CUSTOM+INTREQ
	rte

; r_early: hal_tick_end's wait, before every STOP (after the tick end, then after each interrupt
; that did not release the tick; SR = $2300, as r_tickend; every register is kept). If the
; pending render's chain has ended and no
; body has run since the tick end (the game state is still the tick end's), the next render
; starts now: snapshot with VERTB masked, planning with interrupts enabled, suspended by the
; body that releases the tick (r_yield returns from here).
r_early:
	ifne	R_EP
	movem.l	d0-d7/a0-a6,-(sp)
	lea	CUSTOM,a6
	lea	STATUS,a4
	lea	MAP_R_VARS,a5
	ifd	CEIL_WT
	bsr	r_now			; the wait W: the STOP ended, an open interval ends now
	bsr	r_wtcl
	endc
	ifd	hal_calib
	tst.b	hal_calib
	bne.s	.x
	endc
	btst	#2,INTREQR+1(a6)	; an owed body (SOFTINT, replay builds) goes first
	bne.s	.x
	ifd	C1_S4
	move.b	r_c1k(pc),d0		; C1 S4: a planning parked until the waiting render's chain end (r_c1b): resumed
	beq.s	.c1n			; here when the chain has ended (its wake-up ended the STOP), as r_tickend resumes
	tst.w	RV_SUSP(a5)		; a suspended one; its snapshot is taken, so a body since the tick end is no matter
	beq.s	.c1n
	bsr	r_cend
	move.w	r_c1w(pc),d0
	cmp.w	RV_CEID(a5),d0
	bne.s	.x
	moveq	#0,d0
	bsr	r_resume
	bsr	r_go
	bra.s	.x
.c1n:
	endc
	move.l	ST_VBL(a4),d0		; a body ran since the tick end and did not release the
	cmp.l	RV_TEVBL(a5),d0		; tick: the game state is no longer the tick end's
	bne.s	.x
	ifd	R_SCUT
	bsr	r_scut			; no early snapshot of a scene cut either
	bne.s	.x
	endc
	bsr	r_echk
	beq.s	.x
	bsr	r_estart
	bsr	r_go
.x:
	ifd	CEIL_WT
	bsr	r_wtop			; the wait W: the STOP that follows, if a started chain is pending
	endc
	movem.l	(sp)+,d0-d7/a0-a6
	endc
	rts

	ifd	CEIL_WT
; CEIL_WT (M7 speed work, C1's premise; the CEIL measuring build only): W = the main thread's STOP time while
; a started chain is pending and a tick has ended since its snapshot (the time a planning started at the
; chain's START could use). Summed into MS_BLS in place of r_bltacct's blitter phase: the CEILING page's rows
; BL K / BL T become WT K / WT T (sndmeas.s snd_mcr). a4-a6 set, SR >= $2300.
; r_wtop (r_early's exit): opens an interval. Trashes d0/a0.
r_wtop:	cmp.w	#RS_RUN,RV_STATE(a5)	; a render is pending, no planning runs or is suspended
	bne.s	.n
	tst.w	RV_STRB(a5)		; its round has started
	bne.s	.n
	tst.w	RV_WAIT(a5)		; no render waits for its swap
	bne.s	.n
	move.w	RV_PID(a5),d0		; its chain has not ended
	cmp.w	RV_CEID(a5),d0
	beq.s	.n
	move.l	ST_TICKS(a4),d0		; a tick ended since its snapshot (as r_echk)
	cmp.l	MAP_R_SNAP+SN_TICK,d0
	beq.s	.n
	bsr	r_now
	lea	r_wt0(pc),a0
	move.l	d0,(a0)
.n:	rts
; r_wtcl (r_early's entry: d0 = r_now; r_vertb: d0 = the handler's entry stamp, hal_irq_t0, so that the
; handler's head and body are not counted): closes the open interval. Trashes d0/a0.
r_wtcl:	lea	r_wt0(pc),a0
	tst.l	(a0)
	beq.s	.n
	sub.l	(a0),d0
	clr.l	(a0)
	add.l	d0,MS_BLK+MS_BLS
.n:	rts
r_wt0:	dc.l	0			; the open interval's start (r_now), 0: none
	endc

	ifne	R_EP
; r_cend: the wake-up bit, polled (a4-a6 set, SR >= $2100: no r_wake meanwhile): pending where
; level 1 is masked or has no handler (standalone tests). As r_wake.
r_cend:	btst	#R_WAKE_BIT,INTREQR+1(a6)
	beq.s	.x
	move.w	MAP_R_DONE,RV_CEID(a5)
	ifd	BN_DUMP
	move.l	d0,-(sp)		; bench dump disk (debug): as r_wake
	moveq	#0,d0
	bsr	bn_bbc
	move.l	(sp)+,d0
	endc
	move.w	#R_WAKE_CLR,INTREQ(a6)
.x:	rts

; r_echk: may the next render start early, now? Out d0.l = 1, Z = 0: yes. The pending render's
; chain has ended and set COP1LC (RV_CEID = RV_PID: its buffer is shown from the next vblank
; on, and the list shown until now, the next target's, is no longer the active one); chain
; mode; a tick has ended since its snapshot (else the same state would be rendered again); its
; snapshot was self-contained, so the next one is (pf.s PF_SHADOW) and its planning can be
; suspended at any tick release. RS_RUN means that no planning runs or is suspended.
; a4-a6 set, SR >= $2300. Trashes d0-d1/a0.
r_echk:
	bsr	r_cend
	cmp.w	#RS_RUN,RV_STATE(a5)
	bne.s	.n
	tst.w	RV_WAIT(a5)
	bne.s	.n
	tst.b	RV_MODE+1(a5)		; RMODE_DIRECT: the blits of a planning run at once
	bmi.s	.n
	move.w	RV_PID(a5),d0
	cmp.w	RV_CEID(a5),d0
	ifd	C1_S4
	beq.s	.ce
	tst.w	RV_STRB(a5)		; C1 S4: the chain has not ended: yes all the same when its round is started or
	bne.s	.n			; armed and is its last one (no call queued: nobody polls a waiting render's
	move.w	bq_qmode(pc),d0		; rounds). The snapshot and the prefetch then run beside it (r_c1y, r_c1b)
	bne.s	.n
	ifd	C1_S5
	move.w	bq_used(pc),d0		; C1 S5: and its chain stayed in its buffer: the next planning writes the other
	subq.w	#1,d0			; one at once (bq_begin), and a link into it would run its blocks
	bne.s	.n
	endc
.ce:
	else
	bne.s	.n
	endc
	move.l	ST_TICKS(a4),d0
	cmp.l	MAP_R_SNAP+SN_TICK,d0
	beq.s	.n
	tst.l	MAP_R_SNAP+SN_FGVRAM
	beq.s	.n
	tst.l	MAP_R_SNAP+SN_BGVRAM
	beq.s	.n
	move.l	RV_PLOG(a5),a0		; not for a render whose planning and chain together took
	tst.l	RL_BLTCCK(a0)		; less than a frame (the chain inside this frame's blitter
	bne.s	.y			; phase): the tick-end schedule shows one such render per
	move.l	RV_BLTON(a5),d1		; frame, and an early snapshot would only be a tick older
	beq.s	.y			; at the same vblank
	bsr	r_now
	sub.l	d1,d0
	add.l	RL_FECCK(a0),d0
	cmp.l	#CCK_FRAME,d0
	blo.s	.n
.y:
	ifd	C1_S4
	bsr	r_c1d			; C1 S4 (session 14, deferred 218): at the chain's START only when the snapshot,
	beq.s	.n			; VERTB masked beside the chain, ends before the vertical blank
	endc
	ifd	BN_FORCE
	move.l	d6,-(sp)		; bench forced schedule (debug, bench.s bn_fdec): the
	moveq	#1,d6			; render r_estart would start (target: not RV_PBUF)
	sub.w	RV_PBUF(a5),d6		; waits for its tag
	bsr	bn_fdec
	movem.l	(sp)+,d6
	bmi.s	.n
	endc
	ifd	C1_S4
	bsr	r_c1y			; C1 S4: r_c1f = this yes is for the chain's START
	endc
	moveq	#1,d0
	rts
.n:	moveq	#0,d0
	rts

; r_estart: start the next render early (r_echk said yes; SR = $2300). The pending render's
; chain is complete and its swap comes by itself at the next vblank: it becomes the waiting
; render (RV_W*; r_wswap commits it), and the scheduler variables are free for the next one.
; What the modules do at a commit for the plannings that follow (pf_commit: the cell cache's
; release serial, the view's rebase flag; spr_commit) is done now, once: the next planning
; must find it done, and the waiting render's commit must not clear a rebase flag which that
; planning has set.
r_estart:
	movem.l	d0/a0-a1,-(sp)
	ifd	BN_DUMP
	moveq	#2,d0			; bench dump disk (debug, bench.s bn_bbc): BBUSY and beam
	bsr	bn_bbc			; at the early start
	endc
	move.w	RV_PBUF(a5),RV_WBUF(a5)
	move.w	RV_DONE(a5),RV_WDONE(a5)
	move.w	RV_LATE(a5),RV_WLATE(a5)
	move.l	RV_DONEF(a5),RV_WDONEF(a5)
	move.l	RV_PLOG(a5),RV_WLOG(a5)
	lea	RV_SLOT(a5),a0
	lea	RV_WSLOT(a5),a1
	moveq	#ES_SIZE/4,d0		; + the long after it: its pal2bank (M3 S1)
.c:	move.l	(a0)+,(a1)+
	dbf	d0,.c
	move.w	#1,RV_WAIT(a5)
	move.w	#RS_FREE,RV_STATE(a5)
	addq.l	#1,MAP_R_STATS+RT_EARLY
	ifd	C1_S1
	lea	r_c1w(pc),a0		; C1 S1: the waiting render's done id (r_wswap, r_blten, r_c1b)
	move.w	RV_PID(a5),(a0)+
	sf	(a0)			; r_c1v: r_wswap's count of vertical blanks without its wake-up (decision 98)
	endc
	move.w	RV_WBUF(a5),d0
	bsr	pf_view
	move.l	a0,a1
	ifd	C1_S3
	bsr	pf_cflag		; C1 S3: the view's flag now; the cell cache's release now too, unless (S4) the
	ifd	C1_S4
	move.b	r_c1f(pc),d0		; chain still runs: then r_c1b releases, after its end
	bne.s	.c1
	endc
	bsr	pf_crel
.c1:
	else
	bsr	pf_commit
	endc
	bsr	spr_commit
	moveq	#SNS_TICKEND,d0
	bsr	r_render
	movem.l	(sp)+,d0/a0-a1
	rts

; r_wswap: the waiting render (RV_WAIT set), from r_vertb and r_halt: its done bookkeeping if
; not made yet (as r_chkdone; the id is there: RV_CEID), then its commit when the shown-buffer
; bit shows its buffer (export only: r_estart made the modules' commit), else the late-swap
; test of r_vertb. The next render's variables (RV_STATE, RV_STRB, ...) are not touched.
r_wswap:
	movem.l	d0-d1/a0-a2,-(sp)
	tst.w	RV_WDONE(a5)
	bne.s	.d
	ifd	C1_S1
	bsr	r_cend			; C1 S1: its chain's end ran through (RV_CEID; r_estart found it so before S4): with
	move.w	r_c1w(pc),d0		; S4 a waiting render's chain may still run (no bookkeeping, no commit and no
	cmp.w	RV_CEID(a5),d0		; late test before its end)
	beq.s	.ce
	; The lost wake-up (session 32, decision 98; deferred 273's last open point): the chain's done blit has written
	; its id, yet no wake-up came (r_cend has just polled the bit) at C1V_LIM vertical blanks in a row. The copper
	; raises it right after the COP1LC move that follows the done blit, one frame later at most (a block run again
	; after line 312): so the request was cleared by somebody else. Without it the render never commits here and a
	; planning started beside its chain stays parked (r_c1e): a frozen picture with the game running on, until the
	; next unit change (r_c1z). The end is noted as r_wake would note it and counted in STATUS + ST_UNEXP; the
	; commit below still waits for the shown-buffer bit, and r_early / r_tickend resume the parked planning.
	cmp.w	MAP_R_DONE,d0
	bne	.x
	lea	r_c1v(pc),a0
	addq.b	#1,(a0)
	cmp.b	#C1V_LIM,(a0)
	bcs	.x
	move.w	d0,RV_CEID(a5)
	addq.l	#1,ST_UNEXP(a4)
.ce:
	endc
	move.w	#1,RV_WDONE(a5)
	move.l	ST_FRAMES(a4),d0
	move.l	d0,RV_WDONEF(a5)
	addq.l	#1,ST_RDONE(a4)
	move.l	RV_WLOG(a5),a0
	move.l	d0,RL_FDONE(a0)
	moveq	#0,d0
	move.w	RL_BLOCKS(a0),d0
	add.l	d0,ST_RBLOCKS(a4)
.d:	moveq	#BUF_A,d1
	btst	#R_SHOWN_BIT&7,INTREQR+1-(R_SHOWN_BIT>>3)(a6)
	beq.s	.sa
	moveq	#BUF_B,d1
.sa:	cmp.w	RV_WBUF(a5),d1
	bne.s	.old
	lea	RV_WSLOT(a5),a1
	move.l	RV_WLOG(a5),a2
	bsr	r_export
	clr.w	RV_WAIT(a5)
	bra.s	.x
.old:	tst.w	RV_WLATE(a5)		; late: the id was seen in an earlier frame (r_vertb's rule;
	bne.s	.x			; a waiting render's chain end ran through before r_estart,
	move.l	ST_FRAMES(a4),d0	; so an id first seen in this frame is this frame's)
	cmp.l	RV_WDONEF(a5),d0
	bls.s	.x
	move.w	#1,RV_WLATE(a5)
	ifd	BN_DUMP
	bsr	bn_rgl2			; bench dump disk K4: the render history's late-swap flag
	endc
	addq.l	#1,MAP_R_STATS+RT_LATESEEN
.x:	movem.l	(sp)+,d0-d1/a0-a2
	rts
	ifd	C1_S4
; r_c1y (M7 C1 S4; r_echk's yes): r_c1f = 1 when the pending render's chain has not ended. Trashes d0/a0.
r_c1y:	move.w	RV_PID(a5),d0
	cmp.w	RV_CEID(a5),d0
	sne	d0
	lea	r_c1f(pc),a0
	move.b	d0,(a0)
	ifd	C1_S5
	beq.s	.n			; C1 S5 (counter): a start beside a chain
	lea	r_c1n(pc),a0
	addq.l	#1,(a0)
.n:
	endc
	rts
; r_c1d (M7 C1 S4, session 14, deferred 218; r_echk's yes): the deadline of a start at the chain's START. Its
; snapshot runs with VERTB masked from r_early's entry to r_render's .tp, and beside the running chain it is
; slow (MEASURED PUAE a1200, build/m7/opt/m14: 41-49k CCK against 20k alone). Started late in a frame it held
; the vertical blank off; the body and the tick it releases came late and the tick crossed the next vertical
; blank: a lost game frame in the playable (the slow motion of the hw7 run on the stock A1200). So: yes only
; when the predicted length (r_c1q: the decaying maximum of the measured ones, r_c1u) plus an eighth plus
; C1_DMARG (the path before r_render, a margin) fits before line 312: the renderer never delays a tick.
; C1_SLACK (a sub-switch, off by default; NOT the rule): the snapshot may run past line 0 by the time a tick
; can start late and still end in its frame (the frame less the longest recent tick, r_c1v, less C1_SMARG).
; A start at the chain's END is not tested: that is the schedule without S4 (it holds VERTB off too, for less:
; deferred 219). Out Z = 1: no. Trashes d0-d1/a0.
C1_DMARG	= 4096			; CCK
C1_Q1	= 30000			; the prediction before the first measured one: with its eighth and C1_DMARG it
				; fits after a 1P tick's end (line 120, 43.6k CCK left), so the first try there
				; measures the machine's own length (48,000 was PUAE's length: it hardly ever fitted)
C1_QMAX	= 56000			; and its ceiling (a longer one would never be tried again)
	ifd	C1R
C1R_NS	= 6			; (C1R, the measuring bench) slots of r_c1r: one per r_init call
C1R_NB	= 32			; histogram bins of 2,048 CCK (the last: 63,488 and more)
C1R_K0	= 16			; a slot: chances, VERTB pending, strict yes, fit (longs); then the two kinds
C1R_KS	= 12+2*C1R_NB		; a kind (beside the chain; alone): n, total, max (longs), the histogram (words)
C1R_K1	= C1R_K0+C1R_KS
C1R_SZ	= C1R_K1+C1R_KS
	endc
C1_SMARG	= 16000			; C1_SLACK: the handler before the tick, the interrupts inside it, a margin
	ifd	C1R
; (C1R, `--define C1R=1`: the measuring bench, chip only, off by default) r_c1d counts each chance of a start at
; a chain's START in the run's slot of r_c1r (chances, VERTB pending, the strict test's yes) and keeps its room
; (r_c1rm: the CCK left before line 312; 0 with a VERTB pending) for r_c1u's "fit" count. With C1R_ALL it then
; says yes all the same (hw7's schedule), so that EVERY snapshot beside the chain is measured: NOT the rule, a
; measuring disk only. Out as r_c1d0. Trashes d0-d1/a0.
r_c1d:	bsr	r_c1d0
	movem.l	d2-d3/a1,-(sp)
	move.l	d0,d3			; the strict answer
	move.w	RV_PID(a5),d0
	cmp.w	RV_CEID(a5),d0
	beq.s	.out			; no chain runs: not a chance
	bsr	r_c1rs
	addq.l	#1,(a0)
	BEAM_LINE d0,d2,a6
	move.l	#312,d1
	sub.l	d0,d1
	bhi.s	.l1
	moveq	#0,d1
.l1:	mulu.w	#227,d1
	btst	#5,INTREQR+1(a6)
	beq.s	.np
	addq.l	#1,4(a0)
	moveq	#0,d1
.np:	lea	r_c1rm(pc),a1
	move.l	d1,(a1)
	tst.l	d3
	beq.s	.ny
	addq.l	#1,8(a0)
.ny:
	ifd	C1R_ALL
	moveq	#1,d3
	endc
.out:	move.l	d3,d0
	movem.l	(sp)+,d2-d3/a1
	tst.l	d0
	rts
; r_c1rs: a0 = the current slot of r_c1r. Keeps the rest.
r_c1rs:	move.l	d0,-(sp)
	moveq	#0,d0
	move.w	r_c1ri(pc),d0
	bpl.s	.ok
	moveq	#0,d0
.ok:	mulu.w	#C1R_SZ,d0
	lea	r_c1r(pc),a0
	add.l	d0,a0
	move.l	(sp)+,d0
	rts
r_c1d0:
	else
r_c1d:
	endc
	move.w	RV_PID(a5),d0
	cmp.w	RV_CEID(a5),d0
	beq.s	.yes
	move.l	d2,-(sp)
	BEAM_LINE d0,d2,a6
	move.l	(sp)+,d2
	move.l	#312,d1
	sub.l	d0,d1			; lines left
	bls.s	.no
	btst	#5,INTREQR+1(a6)	; a VERTB already pending (it came while this step ran masked: the beam is at
	bne.s	.no			; the frame's top and the whole frame looks free): it goes first
	mulu.w	#227,d1			; CCK left before the vertical blank
	ifd	C1_SLACK
	move.l	#CCK_FRAME-C1_SMARG,d0
	sub.l	r_c1q+4(pc),d0
	bls.s	.ns
	add.l	d0,d1
.ns:
	endc
	move.l	r_c1q(pc),d0
	move.l	d0,a0
	lsr.l	#3,d0
	add.l	a0,d0
	add.l	#C1_DMARG,d0
	cmp.l	d0,d1
	bhs.s	.yes
.no:	moveq	#0,d0
	rts
.yes:	moveq	#1,d0
	rts
	ifd	C1RP
; (C1RP, `--define C1RP=1` with C1R: session 17's R0, measuring only, off by default) the snapshot's parts. r_c1x0
; (r_render, before spr_snap) opens a snapshot: the head = the time since RV_T0. r_c1xs (d0 = the part that ends) adds
; the time since the last stamp to the part: 0 head, 1 spr_snap, 2 r_alloc, 3 r_pal (with C1_S2 the compare only),
; 4 pf_snap's VRAM copies, 5 pf_snap's rest. r_c1xu (r_c1u, d2 = the snapshot's length) adds them to the slot's kind
; in r_c1x (0 beside the chain and C1X_BUSY or longer, 1 beside and shorter, 2 alone) with the blocks spr_snap parsed
; (SK_PARSED's bits; sum, max) and SM_UPMAX as it was before the snapshot (sum, max). r_c1xa / r_c1xb: r_pal2 (the
; conversion, in r_plan, NOT masked: an interrupt inside counts) per slot in r_c1xv (n, total, max, min).
C1X_NP	= 6
C1X_NV	= 2+C1X_NP+4
C1X_KS	= 4*C1X_NV
C1X_SZ	= 3*C1X_KS
C1X_BUSY	= 34816
r_c1x0:	movem.l	d0/a0,-(sp)
	lea	r_c1xt(pc),a0
	move.l	RV_T0(a5),(a0)+
	st	(a0)
	ifd	MARK_HOOKS
	move.w	MAP_TINDEX+SM_UPMAX,2(a0)
	endc
	addq.l	#4,a0
	moveq	#C1X_NP-1,d0
.c:	clr.l	(a0)+
	dbf	d0,.c
	moveq	#0,d0
	bsr.s	r_c1xs
	movem.l	(sp)+,d0/a0
	rts
r_c1xs:	movem.l	d1-d2/a0,-(sp)	; trashes d0 (the caller restores it) and the CCR
	lea	r_c1xt(pc),a0
	tst.b	4(a0)
	beq.s	.x
	move.l	d0,d2
	bsr	r_now
	move.l	d0,d1
	sub.l	(a0),d1
	bpl.s	.p
	add.l	#CCK_FRAME,d1
.p:	move.l	d0,(a0)
	lsl.w	#2,d2
	add.l	d1,8(a0,d2.w)
.x:	movem.l	(sp)+,d1-d2/a0
	rts
r_c1xu:	movem.l	d2-d4/a2,-(sp)	; trashes d0-d1/a0-a1
	lea	r_c1xt(pc),a2
	sf	4(a2)
	moveq	#0,d0
	move.w	r_c1ri(pc),d0
	bpl.s	.ok
	moveq	#0,d0
.ok:	mulu.w	#C1X_SZ,d0
	lea	r_c1x(pc),a0
	add.l	d0,a0
	move.b	r_c1f(pc),d1
	beq.s	.al
	cmp.l	#C1X_BUSY,d2
	bhs.s	.k
	lea	C1X_KS(a0),a0
	bra.s	.k
.al:	lea	2*C1X_KS(a0),a0
.k:	addq.l	#1,(a0)+
	add.l	d2,(a0)+
	lea	8(a2),a1
	moveq	#C1X_NP-1,d3
.l:	move.l	(a1),d0
	clr.l	(a1)+
	add.l	d0,(a0)+
	dbf	d3,.l
	ifd	MARK_HOOKS
	lea	MAP_TINDEX+SK_PARSED,a1
	moveq	#0,d1
	moveq	#3,d3
.pl:	move.l	(a1)+,d0
	beq.s	.pz
.pb:	addq.l	#1,d1
	move.l	d0,d4
	subq.l	#1,d4
	and.l	d4,d0
	bne.s	.pb
.pz:	dbf	d3,.pl
	else
	move.l	#128,d1
	endc
	add.l	d1,(a0)+
	cmp.l	(a0),d1
	bls.s	.m1
	move.l	d1,(a0)
.m1:	addq.l	#4,a0
	moveq	#0,d1
	move.w	6(a2),d1
	add.l	d1,(a0)+
	cmp.l	(a0),d1
	bls.s	.m2
	move.l	d1,(a0)
.m2:	movem.l	(sp)+,d2-d4/a2
	rts
r_c1xa:	movem.l	d0/a0,-(sp)
	bsr	r_now
	lea	r_c1xc(pc),a0
	move.l	d0,(a0)
	movem.l	(sp)+,d0/a0
	rts
r_c1xb:	movem.l	d0-d1/a0,-(sp)
	bsr	r_now
	sub.l	r_c1xc(pc),d0
	bpl.s	.p
	add.l	#CCK_FRAME,d0
.p:	moveq	#0,d1
	move.w	r_c1ri(pc),d1
	bpl.s	.ok
	moveq	#0,d1
.ok:	lsl.w	#4,d1
	lea	r_c1xv(pc),a0
	add.l	d1,a0
	addq.l	#1,(a0)+
	add.l	d0,(a0)+
	cmp.l	(a0),d0
	bls.s	.nm
	move.l	d0,(a0)
.nm:	addq.l	#4,a0
	tst.l	(a0)
	beq.s	.st
	cmp.l	(a0),d0
	bhs.s	.x
.st:	move.l	d0,(a0)
.x:	movem.l	(sp)+,d0-d1/a0
	rts
	endc
; r_c1u (r_render's .tp, SR = $2300): the length of a snapshot taken beside the chain (r_c1f), from r_render's
; entry, into r_c1q: the larger of it and the old value less a sixteenth, at most C1_QMAX. Keeps all.
	ifd	C1R
; (C1R) r_c1u measures EVERY snapshot (r_render's entry to .tp) into the slot, beside the chain (r_c1f) or alone:
; n, total, max and a histogram of CCK/2048; beside the chain also "fit": its length plus C1_DMARG was within the
; room kept by r_c1d. Keeps all; falls into r_c1u0.
r_c1u:	movem.l	d0-d2/a0-a1,-(sp)
	bsr	r_now
	sub.l	RV_T0(a5),d0
	bpl.s	.p
	add.l	#CCK_FRAME,d0
.p:	move.l	d0,d2
	ifd	C1RP
	bsr	r_c1xu			; (C1RP) the parts into the slot's kind
	endc
	bsr	r_c1rs
	lea	C1R_K1(a0),a1		; alone
	move.b	r_c1f(pc),d1
	beq.s	.acc
	lea	C1R_K0(a0),a1		; beside the chain
	move.l	r_c1rm(pc),d1
	sub.l	#C1_DMARG,d1
	bls.s	.acc			; no room
	cmp.l	d2,d1
	blo.s	.acc
	addq.l	#1,12(a0)		; it fitted
.acc:	addq.l	#1,(a1)+
	add.l	d2,(a1)+
	cmp.l	(a1),d2
	bls.s	.nm
	move.l	d2,(a1)
.nm:	addq.l	#4,a1
	moveq	#11,d1
	lsr.l	d1,d2
	cmp.l	#C1R_NB-1,d2
	bls.s	.b
	moveq	#C1R_NB-1,d2
.b:	add.l	d2,d2
	addq.w	#1,(a1,d2.l)
	movem.l	(sp)+,d0-d2/a0-a1
r_c1u0:
	else
r_c1u:
	endc
	movem.l	d0-d1/a0,-(sp)
	move.b	r_c1f(pc),d0
	beq.s	.x
	bsr	r_now
	sub.l	RV_T0(a5),d0
	bpl.s	.p
	add.l	#CCK_FRAME,d0		; (a pending VERTB past line 156 dates the read a frame early)
.p:	lea	r_c1q(pc),a0
	move.l	(a0),d1
	lsr.l	#4,d1
	neg.l	d1
	add.l	(a0),d1
	cmp.l	d1,d0
	bhs.s	.m
	move.l	d1,d0
.m:	cmp.l	#C1_QMAX,d0
	bls.s	.s
	move.l	#C1_QMAX,d0
.s:	move.l	d0,(a0)
.x:	movem.l	(sp)+,d0-d1/a0
	rts
	ifd	C1_SLACK
; r_c1v (r_tickend; C1_SLACK): the longest recent tick (hal_last_busy: its time less the interrupts inside it),
; less a 32nd a tick. Trashes d0-d1/a0.
r_c1v:	lea	r_c1q+4(pc),a0
	move.l	(a0),d0
	move.l	d0,d1
	lsr.l	#5,d1
	sub.l	d1,d0
	move.l	hal_last_busy,d1
	cmp.l	d0,d1
	bls.s	.k
	move.l	d1,d0
.k:	move.l	d0,(a0)
	rts
	endc
	ifnd	C1_S5			; (S5: no r_c1b; r_c1e below)
; r_c1b (M7 C1 S4): in the planning's context (interrupts on, the renderer's stack), before r_plan; a0 = r_snap.
; For a render started at the chain's START (r_c1f): spr_prefetch, then the wait for the waiting render's chain
; end. The planning parks as a suspended one (an exception frame back to .r, then r_yield); r_tickend (each tick
; end), r_early (r_c1k, when the wake-up ends the STOP) or a long tick's r_vertb resume it, and it tests again.
; Then the cell cache's release (pf_crel, S3), and on into r_plan. Keeps all registers.
r_c1b:	movem.l	d0-d1/a0-a1,-(sp)
	move.b	r_c1f(pc),d0
	beq.s	.x
	lea	RV_CEID(a5),a1		; (for spr_prefetch's chain-end test: no address field of its own)
	lea	r_c1p(pc),a0
	move.l	a1,(a0)
	move.l	8(sp),a0		; r_snap
	bsr	spr_prefetch
.w:	move.w	sr,d1
	move.w	#$2300,sr		; no wake-up and no VERTB between the test and the park
	bsr	r_cend
	move.w	r_c1w(pc),d0
	cmp.w	RV_CEID(a5),d0
	beq.s	.e
	lea	r_c1k(pc),a0
	st	(a0)
	clr.w	-(sp)			; format 0
	pea	.r(pc)
	move.w	d1,-(sp)
	bra	r_yield
.r:	lea	r_c1k(pc),a0
	sf	(a0)
	bra.s	.w
.e:	move.w	d1,sr
	lea	r_c1f(pc),a0
	sf	(a0)
	move.w	RV_WBUF(a5),d0
	bsr	pf_view
	move.l	a0,a1
	bsr	pf_crel
.x:	movem.l	(sp)+,d0-d1/a0-a1
	rts
	else
; r_c1e (M7 C1 S5, dk3): a wait point of a planning started at the waiting render's chain START (r_c1f), which runs
; beside that chain at once (no r_c1b, no spr_prefetch). Call: `bsr r_c1e` + `dc.w k` (k = the site's counter in
; r_c1n; the return skips the word). Sites: pf.s pf_alloc's second pass (8: it would take the chain's pinned cell
; entries); r_plan's late step (12: r_pal2 and r_list write Y's lists, which the copper reads until the chain's
; COP1LC move); blit.s bq_room's link (16: the next blocks go into the chain's buffer); spr.s a big render's ring reset
; and .terr (20: the chain draws from them). In the planning's context (interrupts on, the renderer's stack, any
; a4-a6). r_c1f = 0: returns at once. Else, while the chain runs, the site is counted once and the planning parks as
; r_c1b's did (r_c1k; resumed by r_tickend, r_early on the wake-up, a long tick's r_vertb, ld_change after r_c1z) and
; tests again. At the first test that sees the end: r_c1f = 0 and the waiting render's cell-cache release (pf_crel).
; Keeps all registers.
r_c1e:	tst.b	r_c1f(pc)
	beq.s	.x
	movem.l	d0-d1/a0-a1/a5-a6,-(sp)
	lea	MAP_R_VARS,a5
	lea	CUSTOM,a6
	bsr.s	.t
	beq.s	.e
	move.l	24(sp),a0		; the site's counter
	move.w	(a0),d0
	lea	r_c1n(pc),a0
	addq.l	#1,(a0,d0.w)
.p:	lea	r_c1k(pc),a0		; (SR $2300: no wake-up and no VERTB between the test and the park)
	st	(a0)
	clr.w	-(sp)			; format 0
	pea	.r(pc)
	move.w	d1,-(sp)
	bra	r_yield
.r:	lea	r_c1k(pc),a0
	sf	(a0)
	bsr.s	.t
	bne.s	.p
.e:	move.w	d1,sr
	lea	r_c1f(pc),a0
	sf	(a0)
	move.w	RV_WBUF(a5),d0
	bsr	pf_view
	move.l	a0,a1
	bsr	pf_crel
	movem.l	(sp)+,d0-d1/a0-a1/a5-a6
.x:	addq.l	#2,(sp)
	rts
.t:	move.w	sr,d1			; d1 = the planning's SR; SR $2300; Z = 1: the waiting render's chain has ended
	move.w	#$2300,sr
	bsr	r_cend
	move.w	RV_CEID(a5),d0
	cmp.w	r_c1w(pc),d0
	rts
	endc
; r_c1z (M7 C1 S4, dk1; load.s ld_change, SR $2700, a5 = vars, the planning suspended): a planning parked in r_c1b
; (r_c1k) waits there for the waiting render's chain end. ld_change's resume (fx2) would only park it again and the
; unit change would come before its r_plan (resumed after the fill, against the new unit, with spr_prefetch's decodes
; of the old one). So the chain's end first, polled: the round is started or armed (r_echk: RV_STRB = 0), the copper
; runs it with interrupts masked, and r_cend reads its wake-up bit. Keeps all registers.
; The wait is bounded (session 32, decision 97; deferred 273's open point): after C1Z_LIM vertical blanks (about a
; second; a chain's end is a few frames away at most) the chain is taken as ended: RV_CEID = its id, as r_wake would
; note it, and the event is counted in STATUS + ST_UNEXP. A wake-up lost some other way then costs a pause, not a hang
; with interrupts masked. VERTB's request is polled and cleared here: no handler runs inside ld_change (SR >= $2300)
; and its exit drops the requests anyway.
C1Z_LIM		= 50
r_c1z:	tst.b	r_c1k(pc)
	beq.s	.x
	movem.l	d0-d1/a6,-(sp)
	lea	CUSTOM,a6
	moveq	#C1Z_LIM-1,d1
.w:	bsr	r_cend
	move.w	r_c1w(pc),d0
	cmp.w	RV_CEID(a5),d0
	beq.s	.e
	btst	#5,INTREQR+1(a6)	; VERTB
	beq.s	.w
	move.w	#$0020,INTREQ(a6)
	dbf	d1,.w
	move.w	d0,RV_CEID(a5)		; the limit
	addq.l	#1,STATUS+ST_UNEXP
.e:	movem.l	(sp)+,d0-d1/a6
.x:	rts
r_c1f:	dc.b	0			; 1: the render in hand was started at the chain's START
r_c1k:	dc.b	0			; 1: its planning is parked until the chain's end
	endc
	ifd	C1_S1
r_c1w:	dc.w	0			; the waiting render's done id (r_estart)
r_c1v:	dc.b	0,0			; r_wswap: vertical blanks with its done id written and no wake-up (r_estart clears); a pad
C1V_LIM		= 8			; r_wswap notes the chain's end itself after that many (decision 98)
	ifd	C1_S4
r_c1p:	dc.l	0			; RV_CEID's address (r_c1b, for spr_prefetch)
r_c1q:	dc.l	C1_Q1,CCK_FRAME		; r_c1d: the predicted chain-START snapshot (CCK); C1_SLACK: the longest recent tick
	ifd	C1_S5
r_c1n:	dcb.l	6,0			; (C1 S5) starts beside a chain, chains in two buffers; parks: pf_alloc, late, link, spr
	endc
	ifd	C1R
r_c1rm:	dc.l	0			; (C1R) the room of the last chance (r_c1d), CCK
r_c1ri:	dc.w	-1,0			; the current slot (r_init counts up); a pad
r_c1r:	dcb.b	C1R_NS*C1R_SZ,0		; the slots (the bench's report prints them: bench.s bn_c1r)
	ifd	C1RP
r_c1xt:	dcb.b	8+4*C1X_NP,0	; (C1RP) the open snapshot: last stamp (l), open (b), a pad, SM_UPMAX (w), the parts (l)
r_c1xc:	dc.l	0			; r_pal2's start
r_c1xv:	dcb.b	C1R_NS*16,0		; r_pal2 per slot: n, total, max, min
r_c1x:	dcb.b	C1R_NS*C1X_SZ,0	; the slots' kinds (the bench's report prints them: bench.s bn_c1x)
	endc
	endc
	endc
	endc
	endc

; ============================================================================== r_strobe
; Start a ready chain round; the copper waits in the idle block (the previous render or round
; ended). COPJMP2 only from beam line R_STROBE_LINE (below the display header; the beam is
; waited for) to R_STROBE_END; later in the frame the round is only armed (COP2LC), and the
; next frame's display list enters it by its own COPJMP2 (a strobe there could land after the
; vblank restart, inside the next header).
; Returns NE when the caller must not call r_blten: a VERTB is pending while the beam is
; above R_STROBE_LINE (checked where the wait would start, and on each wait step), or (R_EP)
; RV_WAIT holds the round (r_blten would do nothing). EQ otherwise.
r_strobe:
	tst.w	RV_STRB(a5)
	beq.s	.x
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; early planning's gate: this chain blits into the buffer
	bne.s	.x			; shown until the waiting render's commit; the round stays ready
	move.w	#R_WAKE_CLR,INTREQ(a6)	; (a wake-up bit nobody took is an earlier chain's)
	endc
	movem.l	d0-d1,-(sp)
	BEAM_LINE d0,d1,a6
	cmp.w	#R_STROBE_LINE,d0
	bhs.s	.ln
	addq.l	#1,RV_STRWAIT(a5)
.w:	btst	#5,INTREQR+1(a6)	; a VERTB pending (it came after the caller's test): return
	bne.s	.v			; NE, round kept (the next tick end or long-tick r_vertb)
	BEAM_LINE d0,d1,a6
	cmp.w	#R_STROBE_LINE,d0
	blo.s	.w
.ln:	cmp.w	#R_STROBE_END,d0
	bhs.s	.late
	bsr	bq_start		; COP2LC, COPJMP2
	bra.s	.c
.late:	bsr	bq_arm			; COP2LC only
	addq.l	#1,RV_STRLATE(a5)
.c:	clr.w	RV_STRB(a5)		; EQ: started or armed
.v:	movem.l	(sp)+,d0-d1		; (keeps the CCR)
.x:	rts

; ============================================================================== r_go
; End of the tick-end step: start a ready round (r_strobe) and note the frame's start of the
; blitter accounting (r_blten), unless the step ran past the frame end (VERTB pending: the
; next frame's handler and tick come first) or a body released the next tick meanwhile (the
; planning was suspended, or ran on into the released tick). Then the next tick end, or a
; long-tick VERTB, does it: in sequential mode no round STARTS into a tick (a chain in
; progress runs on through it: BLTEN stays on since 2026-11-24, docs/perf4.md 11.9), and
; r_strobe never holds a pending VERTB while it waits for R_STROBE_LINE.
r_go:
	btst	#5,INTREQR+1(a6)	; VERTB pending?
	bne.s	.x
	ifd	hal_idle
	tst.b	hal_idle		; the next tick released?
	beq.s	.x
	endc
	bsr	r_strobe
	bne.s	.x			; NE: a VERTB came after the test (round kept), or RV_WAIT
	bsr	r_blten
.x:	rts

; ============================================================================== r_blten
; The blitter phase of this frame starts, for the accounting (RV_BLTON once per frame,
; RV_BLTONF). The BLTEN set changes nothing: BLTEN stays on from r_init.
r_blten:
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; early planning: no chain runs before the waiting render's
	ifd	C1_S1
	beq.s	.c1			; commit; C1 S1: but a waiting render's chain that still runs (S4) is counted
	tst.w	RV_WDONE(a5)
	bne.s	.x
	move.l	d0,-(sp)
	move.w	r_c1w(pc),d0
	cmp.w	RV_CEID(a5),d0
	movem.l	(sp)+,d0		; (keeps the CCR)
	beq.s	.x
.c1:
	else
	bne.s	.x			; commit
	endc
	endc
	move.w	#DMAF_SETCLR|DMAF_BLTEN,DMACON(a6)
	move.l	d0,-(sp)
	move.l	ST_FRAMES(a4),d0	; RV_BLTONF: the frame of this call. A VERTB pending here
	btst	#5,INTREQR+1(a6)	; means the next frame, whose handler has not counted it. Both
	beq.s	.bf			; callers test VERTB first and r_strobe tests it where it would
	addq.l	#1,d0			; wait, so only a VERTB that came a few instructions before this
					; test gets here: no round ready, or r_strobe's beam read was
					; at or below R_STROBE_LINE (started, or armed late at 310-312)
.bf:	move.l	d0,RV_BLTONF(a5)
	move.l	(sp)+,d0
	tst.l	RV_BLTON(a5)
	bne.s	.x
	move.l	d0,-(sp)
	bsr	r_now
	move.l	d0,RV_BLTON(a5)
	move.l	(sp)+,d0
.x:	rts

; ============================================================================== r_bltacct
; At VERTB: the blitter phase of the frame that just ended, counted from r_blten's call to
; line 0: status +$EC, RT_BLTMAX, and the running render's RL_BLTCCK. A chain in progress also
; runs before r_blten's call (BLTEN stays on, docs/perf4.md 11.9): that time is not counted.
r_bltacct:
	move.l	ST_FRAMES(a4),d0
	cmp.l	RV_LASTF(a5),d0		; owed bodies (replay builds) call r_vertb again in the
	beq.s	.x			; same frame: account each frame once
	move.l	d0,RV_LASTF(a5)
	move.l	RV_BLTON(a5),d0
	beq.s	.x
	movem.l	d1/a0,-(sp)
	move.l	ST_FRAMES(a4),d1
	mulu.l	#CCK_FRAME,d1		; start of this frame
	sub.l	d0,d1
	bpl.s	.p
	moveq	#0,d1
.p:	cmp.l	#CCK_FRAME,d1
	bls.s	.c
	move.l	#CCK_FRAME,d1
.c:	move.l	d1,ST_RBLT(a4)
	cmp.l	MAP_R_STATS+RT_BLTMAX,d1
	bls.s	.m
	move.l	d1,MAP_R_STATS+RT_BLTMAX
.m:
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; early planning: the waiting render's chain ended in that
	beq.s	.m1			; frame (counted as before: unless its done id was seen
	tst.w	RV_WDONE(a5)		; earlier); the next render's chain has not started
	bne.s	.n
	move.l	RV_WLOG(a5),a0
	bra.s	.ad
.m1:
	endc
	cmp.w	#RS_RUN,RV_STATE(a5)
	bne.s	.n
	tst.w	RV_DONE(a5)
	bne.s	.n
	move.l	RV_PLOG(a5),a0
.ad:	add.l	d1,RL_BLTCCK(a0)
	ifd	CEIL
	ifnd	CEIL_WT			; (CEIL_WT: the cell holds the wait W, r_wtcl)
	add.l	d1,MS_BLK+MS_BLS	; c7b3: the blitter phase's sum (CEILING page)
	endc
	endc
.n:	clr.l	RV_BLTON(a5)
	movem.l	(sp)+,d1/a0
.x:	rts

; ============================================================================== overlap mode
	ifne	R_OVERLAP
; r_ovl_start: at VERTB, a new tick starts after this handler. If a chain can run, arm the
; CIA-B deadline so that the rest of the tick, run alone, still ends by R_DL_PCT % of the
; frame: deadline D after now with  P + (1 - f) D = end - now,  P = the largest unloaded
; busy time of the last 8 ticks + 15 %, f = R_FCPU / 256. Out: d0.l = 1: a ready
; round starts at this VERTB (0: at the tick end). The tick no longer runs alone after the
; deadline (r_lev6 only records it since 2026-11-24, docs/perf4.md 11.9): a chain in progress
; runs on in both cases.
r_ovl_start:
	movem.l	d1-d3/a0,-(sp)
	moveq	#0,d0
	cmp.w	#RS_RUN,RV_STATE(a5)
	bne	.no			; nothing to run
	tst.w	RV_DONE(a5)
	bne	.no
	ifne	R_EP
	tst.w	RV_WAIT(a5)		; planned early: its chain starts after the waiting render's
	bne	.no			; commit
	endc
	lea	RV_HIST(a5),a0		; prediction
	moveq	#0,d1
	moveq	#8-1,d2
.h:	cmp.l	(a0)+,d1
	bhs.s	.hn
	move.l	-4(a0),d1
.hn:	dbf	d2,.h
	move.l	d1,d2
	mulu.l	#15,d2
	divu.l	#100,d2
	add.l	d2,d1			; d1 = P = largest + 15 %
	move.l	ST_FRAMES(a4),d2
	mulu.l	#CCK_FRAME,d2
	add.l	#CCK_FRAME*R_DL_PCT/100,d2	; tick must end by here
	bsr	r_now
	move.l	d0,RV_OVL0(a5)
	sub.l	d0,d2			; time left in the frame
	sub.l	d1,d2			; minus the predicted tick
	ble.s	.skip
	mulu.l	#256,d2
	divu.l	#256-R_FCPU,d2		; deadline D after now (CCK)
	divu.l	#5,d2			; E clock = CCK / 5
	cmp.l	#$ffff,d2
	bls.s	.ok
	move.l	#$ffff,d2
.ok:	tst.l	d2
	beq.s	.skip
	move.b	#$08,CIAB_CRA		; stop, one-shot
	move.b	d2,CIAB_TALO
	lsr.w	#8,d2
	move.b	d2,CIAB_TAHI
	move.b	#$19,CIAB_CRA		; force load, one-shot, start
	move.w	#1,RV_OVL(a5)
	move.l	ST_FRAMES(a4),RV_OVLF(a5)
	addq.l	#1,RV_OVFR(a5)
	moveq	#1,d0
	bra.s	.no
.skip:	addq.l	#1,RV_OVSKIP(a5)
.no:	movem.l	(sp)+,d1-d3/a0
	rts

; r_ovl_stop: the overlapped tick ended (or the frame did): timer off, overlap time kept
r_ovl_stop:
	movem.l	d0-d1,-(sp)
	move.b	#$08,CIAB_CRA		; stop
	cmp.w	#1,RV_OVL(a5)
	bne.s	.dl
	bsr	r_now			; overlapped until now
	bra.s	.t
.dl:	move.l	RV_DLT(a5),d0		; until the deadline
.t:	sub.l	RV_OVL0(a5),d0
	bpl.s	.p
	moveq	#0,d0
.p:	move.l	d0,RV_OVLT(a5)
	clr.w	RV_OVL(a5)
	movem.l	(sp)+,d0-d1
	rts

; r_ovl_hist: the tick that just ended, unloaded busy = busy - overlapped x (1 - f)
r_ovl_hist:
	cmp.w	#RMODE_OVERLAP,RV_MODE(a5)
	bne.s	.x
	movem.l	d0-d2/a0,-(sp)
	ifd	hal_last_busy
	move.l	hal_last_busy,d0
	else
	moveq	#0,d0
	endc
	move.l	RV_OVLT(a5),d1
	mulu.l	#256-R_FCPU,d1
	lsr.l	#8,d1
	sub.l	d1,d0
	bpl.s	.p
	moveq	#0,d0
.p:	move.w	RV_HPOS(a5),d2
	lea	RV_HIST(a5),a0
	move.l	d0,(a0,d2.w*4)
	addq.w	#1,d2
	and.w	#7,d2
	move.w	d2,RV_HPOS(a5)
	clr.l	RV_OVLT(a5)
	movem.l	(sp)+,d0-d2/a0
.x:	rts
	else
r_ovl_stop:
r_ovl_hist:
	rts
	endc

; ============================================================================== r_lev6
; Level 6 (CIA-B): the overlap deadline. Records a tick that has not ended yet (RV_OVL = 2,
; RT_DEADLINE, RV_DLT); it no longer clears BLTEN (M3 below).
r_lev6:
	move.l	d0,-(sp)
	move.b	CIAB_ICR,d0		; reading clears the CIA's request
	move.w	#$2000,CUSTOM+INTREQ
	move.w	#$2000,CUSTOM+INTREQ
	ifne	SND
	move.b	d0,SND_BLK+SB_ICR		; M5: bit 1 (timer B) -> snd_tick at the exit
	endc
	btst	#0,d0
	beq.s	.other
	cmp.w	#1,MAP_R_VARS+RV_OVL
	bne.s	.x
	ifd	hal_idle
	tst.b	hal_idle
	bne.s	.x			; the tick ended meanwhile
	endc
	; M3: the deadline no longer clears BLTEN (the chain runs on beside the rest of the tick);
	; RV_OVL = 2, RT_DEADLINE and RV_DLT still record that the tick passed its deadline
	move.w	#2,MAP_R_VARS+RV_OVL
	addq.l	#1,MAP_R_STATS+RT_DEADLINE
	movem.l	d1-d2/a0,-(sp)		; timestamp (own beam read: hal_now's monotonic check
	lea	CUSTOM,a0		; is not re-entrant)
.rd:	move.l	VPOSR(a0),d0
	move.l	VPOSR(a0),d1
	eor.l	d1,d0
	and.l	#$0001ff00,d0
	bne.s	.rd
	moveq	#0,d2
	move.b	d1,d2
	lsr.l	#8,d1
	and.l	#$1ff,d1
	move.l	STATUS+ST_FRAMES,d0
	mulu.l	#CCK_FRAME,d0
	mulu.w	#CCK_LINE,d1
	add.l	d1,d0
	add.l	d2,d0
	move.l	d0,MAP_R_VARS+RV_DLT
	movem.l	(sp)+,d1-d2/a0
	bra.s	.x
.other:
	ifne	SND
	btst	#1,d0
	bne.s	.x			; the tick
	endc
	addq.l	#1,MAP_R_VARS+RV_CIAX
.x:	move.l	(sp)+,d0
	ifne	SND
	btst	#1,SND_BLK+SB_ICR
	bne	snd_tick		; after the deadline's record: the tick (snd.s: its own rte)
	endc
	rte
