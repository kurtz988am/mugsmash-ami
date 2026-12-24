; Mug Smashers Amiga - M2 sprite renderer (T3): spr_init, spr_snap, spr_prepare, spr_emit,
; spr_commit (src/hal/m2api.i "spr_"), plus spr_prefetch (optional, docs/spr-renderer.md 6).
; Design: docs/m2-design.md 2.3, 3.5, 4; this module: docs/spr-renderer.md.
;
; Pipeline of one render (passes over the object list; each pass's loop is small enough for
; the 68020's 256-byte instruction cache):
;   spr_snap      game state -> normalised piece list (PC_*) in draw order; fields masked to
;                 8 bits; zero, off-window and blank-tile pieces skipped.
;   spr_prepare   1 group   pieces -> objects: world grid rule, HUD strips (hudstrip32)
;                 2 match   against the target buffer's list (identity, palette, position)
;                 3 dirty   stale areas, dirty-list areas, order changes, propagation (4.5)
;                 4 iso     combined restore and draw where the blit rectangle is alone
;                 5 raster  restore raster = stale words minus covered words
;                 6 cache   tile cache (LRU) and composed cache (ring), in draw order
;                 7 decode  tile misses: gfx_decode into the tile cache
;                 8 compose CPU: hole masks of grid objects, masked HUD strips
;                 9 emit    group 2 (bq_compose), group 3 (restores, bq_copy8)
;   spr_emit      group 5: bq_object per drawn object, in draw order (HUD last by sprite order).
;
; Coordinates. A piece is at window x = PC_X (= MAME screen x) and window line PC_Y (m2api.i:
; Y + 256 Ymsb - 24; the window starts at MAME screen line 8). SPR_WIN_Y0 = the PC_Y of window
; line 0 (0 since T6 integration; T3 wrote screen lines with SPR_YOFF 16 / SPR_WIN_Y0 8, and every
; conversion inside this file goes through these two equates, so only they changed).
; Inside a render, x is measured from the left edge of word column c0, the first bitmap word
; column the window touches: u = window x + xl, xl = (BV_WX - BV_ORGX) & 15. A buffer is exact
; over word columns c0 .. c0 + nwc - 1. Object lists keep the world X of their word 0
; (LH_ORG), so lists of different renders compare by world position.
;
; Memory (docs/spr-renderer.md 7). Three parts: the tile cache (TC_N entries of 160 bytes, exact
; LRU), the composed cache (OC_CAP units of 160 bytes, ring allocator with pins, as
; m2_cachesim.Ring) and SPR_DATA, the module's CPU-only data (indexes, object lists, rasters).
; Placement, chosen at build time:
;   default   (SPR_DATA not defined): everything inside T3's own regions TCACHE + OCACHE
;             ($0C1000-MAP_OC_END, contiguous): 768 tile entries from MAP_TCACHE, the ring right
;             after them (what is left: ~335 units, 357 before M3 S3), SPR_DATA (map region SPRD) up to MAP_OC_END. Nothing outside T3's
;             regions is written, so no store region can be overwritten.
;   --define SPR_DATA=ADDR (a CPU-only area of SPR_DATA_SIZE bytes that the map gives T3): the
;             caches keep their map sizes (TCACHE: 1,024 entries, OCACHE: 536 units before COP_PAL_A/B).
; SPR_TC_N and SPR_OC_CAP override the sizes. A render with more pieces than tile entries (a
; "big render", never seen in the game: at most 551 pieces and 268 distinct tiles) empties the
; ring and uses its units as extra tile entries (spr_tile_run's .none), so TC_N + OC_CAP >= MAP_PIECE_MAX
; keeps every render exact. SPR_DATA, or the trace ring, inside a store region (S1, S2, S3) is
; refused unless SPR_IN_STORE = 1 says the build keeps that part of the region free (test
; builds with a small store, --store none).

	include	"m2api.i"

	ifnd	SPR_TIMING
SPR_TIMING	= 1			; per-phase timestamps (r_now) into the SV_T_* fields
	endc
	ifnd	SPR_TRACE
SPR_TRACE	= 0			; 1: a per-render record ring for measurements (test builds)
	endc				; 2: the in-game diagnostic record (128 bytes, spr_trace)
	ifnd	SPR_TRACE_BASE
SPR_TRACE_BASE	= MAP_S3		; l records written, then SPR_TRACE_N records
	endc
	ifnd	SPR_TRACE_N
SPR_TRACE_N	= 1024			; a power of two (m2phases.py run --ring-n)
	endc
	ifeq	SPR_TRACE-2
SPR_TRACE_REC	= 128
	else
SPR_TRACE_REC	= 48
	endc
; SPR_EXCL = 1 (diagnostic game builds with the M2 HAL only): every timestamp is r_now minus
; the HAL's running sum of VERTB-handler time (status +$60, ST_HAL_SUM), so a phase's time
; leaves out the handlers (game body, r_vertb) that nested inside it; a phase during which a
; logic tick ended (status +$0C, ST_TICKS: the planning was suspended and the tick ran) is
; flagged in SV_TYM. Off by default: the default build does not change.
	ifnd	SPR_EXCL
SPR_EXCL	= 0
	endc
SPR_ST_TICKS	= $0c			; hal.s status block: logic ticks completed
SPR_ST_HALSUM	= $60			; hal.s status block: sum of VERTB-handler cost (CCK)
	ifnd	SPR_IN_STORE
SPR_IN_STORE	= 0
	endc
	ifd	SPR_DATA
SPR_EXT		= 1			; SPR_DATA given by the build
	else
SPR_EXT		= 0			; SPR_DATA inside TCACHE + OCACHE (default)
	endc

; ---------------------------------------------------------------- game and format constants
SPR_YOFF	= 24			; PC_Y = Y + 256 Ymsb - SPR_YOFF (m2api.i PC_Y: window line)
SPR_WIN_Y0	= 0			; PC_Y of window line 0
SPR_NSPR	= 24576			; sprite tiles; MAME wraps tile numbers modulo this
SPR_HUD_LO	= 550			; HUD entries (masked-strip grouping)
SPR_HUD_HI	= 867
; SPR_SNAPCHK = 1 (diagnostic builds): spr_snap makes its piece list a second time with a
; parse of the whole buffer (spr_snap_full) and stops the machine with a crash record when
; the two differ (spr_snap_chk). 2: the same with a planted difference (the check must fire).
	ifnd	SPR_SNAPCHK
SPR_SNAPCHK	=	0
	endc
; SPR_MARKS = 1 (game builds whose image has the mark patches: m2.py defines MARK_HOOKS):
; spr_snap parses only the 8-entry blocks of the sprite buffer that the game's routines have
; marked as written (hal.s mark hooks, m2api.i SM_*) and copies the pieces of the other
; blocks from the list it made before (spr_snap_inc). 0: every snapshot parses the whole
; buffer (spr_snap_full): the test builds, which write the buffer themselves; a game build
; can be given SPR_MARKS=0 for a comparison.
	ifnd	SPR_MARKS
	ifd	MARK_HOOKS
SPR_MARKS	=	1
	else
SPR_MARKS	=	0
	endc
	endc
; SPR_GRPKEEP = 1 (the default with SPR_MARKS; it needs spr_snap_inc's SK_NSNAP and SK_LIST):
; spr_group_only takes over the groups of the last grouping whose pieces are unchanged.
; --define SPR_GRPKEEP=0 gives the plain grouping for a comparison.
	ifnd	SPR_GRPKEEP
SPR_GRPKEEP	=	SPR_MARKS
	endc
	ifne	SPR_GRPKEEP
	ifeq	SPR_MARKS
	fail	SPR_GRPKEEP needs SPR_MARKS
	endc
	endc
; SPR_GRPCHK = 1 (diagnostic builds): spr_group_only makes every object list a second time
; with the plain grouping, behind the piece list, and compares the two; a difference stops
; the machine with a crash record. 2: the same with a planted difference (tests the check).
	ifnd	SPR_GRPCHK
SPR_GRPCHK	=	0
	endc
SPR_LIST0	= 50			; first entry of the record list
SPR_NENT	= MAP_SPRBUF_SIZE/16	; 1,024 entries
GW_HW		= $c76			; game work RAM (A5 = MAP_GAME_WRAM): upload high-water pointer
GW_LIST		= $c7a			;   5-byte records (X, attr, tile hi, tile lo, Y)
GW_END		= $168			;   end pointer of the records
GW_FLAG		= $19e			;   bit 0: a new list is ready (the next body uploads it)
SPR_GRP_MAX	= 128			; union box limit of a group (px)
SPR_STRIP_H	= 32			; masked HUD strip height limit (px)
	ifd	SPR_TC_N
TC_N		= SPR_TC_N
	else
	ifne	SPR_EXT
TC_N		= MAP_TC_ENTRIES	; 1,024 (the map's size)
	else
TC_N		= 768			; default placement: 768 entries, the rest for the ring
	endc
	endc
TC_SENT		= TC_N			; LRU sentinel
TC_HB		= 1024			; tile-cache hash buckets (a power of 2)
OC_HB		= 512			; composed-cache hash buckets (a power of 2)
OC_UNIT		= MAP_TE_SIZE		; 160 bytes per 16x16 unit
OBJ_MAX		= 128			; objects per list (the last one takes all remaining pieces)
AREA_MAX	= 384			; stale + covered areas per render
PF_N		= 32			; staging: tiles decoded ahead by spr_prefetch
NIL		= -1

; ---------------------------------------------------------------- object record (OB_*)
OB_HASH		= 0			; l identity hash (pieces, count, size, masked)
OB_SLOT		= 4			; l source: composed slot or tile entry; REST: first piece
OB_U		= 8			; w origin x (u coordinates of the list's render), unclipped
OB_Y		= 10			; w origin window line, unclipped
OB_U0		= 12			; w clipped pixel box u0, y0, u1, y1 (exclusive)
OB_Y0		= 14
OB_U1		= 16
OB_Y1		= 18
OB_N		= 20			; w pieces
OB_P		= 22			; w first piece (index into the list's piece array)
OB_WPX		= 24			; w box width, height (px)
OB_HPX		= 26
OB_MATCH	= 28			; w matched object of the old list (current list), NIL
OB_BW0		= 30			; w blit rectangle: first window word, end word (exclusive)
OB_BW1		= 32
OB_ENT		= 34			; w composed-cache entry (current render), NIL
OB_PAL		= 36			; b palette (bits 0-3)
OB_KIND		= 37			; b 1 = HUD
OB_FL		= 38			; b OBF_*
OB_W		= 39			; b width, height in 16-px units (slot W words x 16 H lines)
OB_H		= 40			; b
OB_WX		= 42			; w origin window x (the view adds xl: OB_U)
OB_SIZE		= 44
OB_L1		= 41			; b SPR_L1: spr_dirty $FF = drawn whole; spr_l1: its region's index + 1 (a clipped draw), 0
	ifnd	SPR_L1
	ifd	SPR_L1OFF
SPR_L1		= 0			; --define SPR_L1OFF: every matched object redrawn whole (as before session 34)
	else
SPR_L1		= 1			; 1: matched objects redrawn only over what changed under them (op1's L1, session 34; on by default)
	endc
	endc
	ifnd	SPR_L1AB
SPR_L1AB	= 0			; 1 (with SPR_L1): L1 only while SV_L1AB is set (a measuring build's A/B toggle)
	endc
OBF_MASKED	= $01			; masked HUD strip (overlaps, any offsets): CPU composition
OBF_VALID	= $02			; clipped box not empty
OBF_DIRTY	= $04			; drawn in this render
OBF_ISO		= $08			; combined restore and draw (C = clean background)
OBF_MATCHED	= $10			; old list: matched by a new object
OBF_COMPOSE	= $20			; composed-cache miss with a slot: compose this render
OBF_PIECES	= $40			; composed-cache overflow: draw piece by piece
OBF_REST	= $80			; the rest of an overflowing list: pieces with own palettes
OBB_MASKED	= 0
OBB_VALID	= 1
OBB_DIRTY	= 2
OBB_ISO		= 3
OBB_MATCHED	= 4
OBB_COMPOSE	= 5
OBB_PIECES	= 6
OBB_REST	= 7
; list header (LH_*), then OBJ_MAX objects, then 1,024 piece longs (PL)
LH_N		= 0			; w objects
LH_NP		= 2			; w pieces
LH_ORG		= 4			; l world X of the left edge of word c0 of the list's render
LH_SNAP		= 8			; l SN_INDEX + 1 the list was grouped from (0 = none)
LH_NWC		= 12			; w word columns of the render
LH_BVY		= 14			; w BV_Y of the render
LH_OVER		= 16			; w object overflow: the list cannot be matched against
LH_SIZE		= 32
LH_OBJ		= LH_SIZE
LH_PL		= LH_OBJ+OBJ_MAX*OB_SIZE
LIST_SIZE	= LH_PL+4*MAP_PIECE_MAX
; piece long PL = dy << 24 | dx << 16 | flip << 15 | tile (dx, dy from the group origin)

; ---------------------------------------------------------------- composed-cache entry (OE_*)
OE_HASH		= 0			; l
OE_UOFF		= 4			; w ring offset (units)
OE_UNITS	= 6			; w
OE_N		= 8			; w pieces
OE_W		= 10			; b
OE_H		= 11			; b
OE_NEXT		= 12			; w address order (sentinel OC_SENT)
OE_PREV		= 14			; w
OE_HNEXT	= 16			; w hash chain, NIL; free list link
OE_PIN		= 18			; w render stamp of the last access (pinned in that render)
OE_PRES		= 20			; w render stamp of the last render in which it was present
OE_FL		= 22			; w OBF_MASKED
OE_SIZE		= 24

; ---------------------------------------------------------------- SPR_DATA layout
SV_RENDER	= $00			; w render stamp (starts at 2)
SV_GID		= $02			; w group stamp (cell occupancy)
SV_ORG		= $04			; l world X of word c0
SV_C0		= $08			; l bitmap word column c0
SV_NWC		= $0c			; w word columns
SV_BVY		= $0e			; w
SV_XL		= $10			; w window pixel 0 in u coordinates
SV_FULL		= $12			; w full repaint
SV_BASE		= $14			; l target bitmap base
SV_CBASE	= $18			; l clean background base
SV_CUR		= $1c			; l current list
SV_OLD		= $20			; l old list of the target buffer (0: none)
SV_BL		= $24			; 2 w: list index held by buffer A, B (NIL)
SV_SCR		= $28			; w scratch list index
SV_SNAP		= $2c			; l r_snap
SV_VIEW		= $30			; l target view
SV_DIRTY	= $34			; l dirty list
SV_LOG		= $38			; l render record (RL_*), 0: none
SV_RHEAD	= $3c			; w ring head (units)
SV_RCUR		= $3e			; w first entry whose end lies after the head
SV_RN		= $40			; w entries in the ring
SV_EFREE	= $42			; w free entry list
SV_NDEC		= $44			; w decode jobs
SV_NAREA	= $46			; w areas
SV_PAL		= $48			; l pal2bank of the sprite layer (16 bytes)
SV_YMIN		= $4c			; w restore raster line range
SV_YMAX		= $4e			; w
SV_DEL		= $50			; l old list origin - new origin (multiple of 16)
SV_PROT		= $54			; w tile entries of the previous render are protected (1)
SV_NODRAW	= $56			; w test hook: plan only (no bq calls), 0 normally
SV_TLAST	= $58			; l last timestamp
SV_FREST	= $5c			; w own full restore (a full repaint pf did not rebuild)
SV_DRAWC	= $5e			; b spr_draw: C = clean background
; lifetime counters (l)
SV_C_REND	= $60
SV_C_TACC	= $64
SV_C_TMISS	= $68
SV_C_OACC	= $6c
SV_C_OMISS	= $70
SV_C_OOVF	= $74			; composed overflow (drawn piece by piece)
SV_C_TSKIP	= $78			; LRU victims skipped (used by the previous render)
SV_C_VFAIL	= $7c			; hash equal, pieces different (lookups and matches)
SV_C_LOVER	= $80			; object lists over OBJ_MAX
SV_C_AOVER	= $84			; area list overflows (all objects redrawn)
SV_C_TERR	= $88			; tile cache could not protect (all victims recent)
SV_C_FREST	= $8c			; own full restores
; per-render results for tests
SV_R_TACC	= $90			; w
SV_R_TMISS	= $92			; w
SV_R_OACC	= $94			; w
SV_R_OMISS	= $96			; w
SV_R_DRAWN	= $98			; w
SV_R_NOBJ	= $9a			; w
SV_R_ISO	= $9c			; w
SV_R_HDRAWN	= $9e			; w HUD strips drawn
SV_R_REST	= $a0			; l restored words (word columns x lines)
SV_R_RSUM	= $a4			; l checksum of the restore raster
SV_R_DSUM	= $a8			; l checksum of the drawn / iso flags
SV_R_NCOMP	= $ac			; w pieces composed (blits) + CPU-composed pieces
SV_R_NBLIT	= $ae			; w restore blits
; timing: pairs (l last render, l sum)
SV_T_SNAP	= $b0
SV_T_PLAN	= $b8
SV_T_CACHE	= $c0
SV_T_DEC	= $c8
SV_T_MCOMP	= $d0
SV_T_EM23	= $d8
SV_T_EM5	= $e0
SV_T_GROUP	= $e8
SV_R_HREST	= $f0			; l restored HUD words (word columns x lines)
SV_R_WDRAW	= $f4			; l drawn world words (blit words x lines, one plane)
SV_R_HDRAW	= $f8			; l drawn HUD words
SV_T_MATCH	= $100			; plan sub-phases (pairs, as above)
SV_T_DIRTY	= $108
SV_T_ISO	= $110
SV_T_RAST	= $118
SV_T_HUD	= $120			; HUD draws inside spr_emit (pair)
SV_T_PF		= $128			; spr_prefetch (pair)
SV_PFN		= $130			; w staged tiles
SV_PFSNAP	= $134			; l SN_INDEX + 1 that spr_prefetch grouped (0 = none)
SV_C_PFUSE	= $138			; l staged tiles used by decode jobs
SV_BO	= $140				; 3 l: spr_emit's object list (BO_SIZE each, on the stack): write pointer, start, end
SPR_BOL_N	= 6			; objects per bq_objects call
SPR_CMP_N	= 16			; pieces per bq_composen call
SPR_RL_N	= 8			; restore rectangles per bq_copy8n call
SV_BIG		= $180			; w big render (more pieces than tile entries): 1, 2 = no victim left
SV_SPILL	= $182			; w big render: spill entries used (ring units as tile entries)
SV_C_BIG	= $184			; l big renders
; diagnostic builds (SPR_TRACE = 2, SPR_EXCL)
SV_T_EM2	= $188			; pair: the composition blocks (group 2) inside SV_T_EM23
SV_TTICK	= $190			; l ST_TICKS at the last timestamp (SPR_EXCL)
SV_TYM		= $194			; l phases of this render during which a tick ended (bit (field - SV_T_SNAP) / 8)
SV_TYF		= $198			; b a tick ended since the last timestamp
SV_R_NOBJC	= $19a			; w bq_object calls in spr_emit (pieces of piece-by-piece objects included)
SV_W0		= $19c			; l clock at spr_snap
SV_H0		= $1a0			; l ST_HAL_SUM at spr_snap
SV_TBB		= $1a4			; w timestamps of this render that found the blitter busy (SPR_EXCL)
SV_LCACHE	= $1a6			; w beam line at the start of the cache pass (SPR_TRACE = 2)
SV_SP2B		= $1a8			; 2 x 16 b: sprite row of pal2bank each buffer was last drawn with (M3 S1)
	ifne	SPR_L1
SV_L1A		= $1c8			; b spr_draw's clip while SV_L1ON: first word, end word (exclusive),
SV_L1E		= $1c9			;   first line, end line (exclusive): the object's L1RG region
SV_L1V0		= $1ca
SV_L1V1		= $1cb
SV_L1ON		= $1cc			; b spr_draw clips to SV_L1A .. SV_L1V1
SV_L1AB		= $1cd			; b SPR_L1AB: L1 on (the host's toggle)
SV_L1ACC	= $1ce			; 4 b spr_l1: first word, end word, first line, end line of the parts
SV_SIZE		= $1d4
	else
SV_SIZE		= $1c8
	endc
	ifgt	SV_SIZE-$200
	fail	"spr: SV area over $200"
	endc

; Sizes of the parts that do not depend on the ring (FX_SIZE) and per ring unit (40 bytes:
; entry pool OE_SIZE x (OC_CAP + 14) and verification lists 16 x (OC_CAP + 1)); they mirror
; the layout below, which the SPR_DATA_USED check confirms.
FX_SIZE		= $200+2*TC_HB+10*TC_N+48+2*OC_HB+12*WIN_H+2*256+8*AREA_MAX+6*MAP_PIECE_MAX+2*256+2*OBJ_MAX+2*PF_N+PF_N*MAP_TE_SIZE+32+3*LIST_SIZE
TC_BASE		= MAP_TCACHE		; tile entry i at TC_BASE + 160 i
	ifne	SPR_EXT
OC_BASE		= TC_BASE+TC_N*MAP_TE_SIZE	; the ring right after the tile entries for any TC_N (MAP_OCACHE at 1,024):
	ifd	SPR_OC_CAP			; spill entry TC_N+k = ring unit k; ring unit u at OC_BASE + 160 u
OC_CAP		= SPR_OC_CAP
	else
OC_CAP		= (MAP_OC_END-OC_BASE)/OC_UNIT	; 536 units at TC_N = 1,024 (OCACHE less COP_PAL_A/B, M3 S3)
	endc
OC_END		= MAP_OC_END
TC_END		= OC_BASE
	else
OC_BASE		= TC_BASE+TC_N*MAP_TE_SIZE	; the ring right after the tile entries
	ifd	SPR_OC_CAP
OC_CAP		= SPR_OC_CAP
	else
OC_CAP		= (MAP_OC_END-OC_BASE-FX_SIZE-352)/(OC_UNIT+40)
	endc
OC_END		= (OC_BASE+OC_CAP*OC_UNIT+15)&-16	; then SPR_DATA, up to MAP_OC_END (COP_PAL_A/B follow)
	ifd	FASTC_SPRD
SPRD_CHIP	= FASTC_SPRD		; fast profile: region SPRD's chip address (MAP_SPRD is shifted there)
	else
SPRD_CHIP	= MAP_SPRD
	endc
	ifeq	OC_END-SPRD_CHIP
SPR_DATA	= MAP_SPRD		; map region SPRD: the fast profile moves it (m2.py FAST_CLASSES; M6-1)
SPR_DATA_SIZE	= MAP_SPRD_END-MAP_SPRD
	else
SPR_DATA	= OC_END			; SPR_TC_N / SPR_OC_CAP measuring sizes: where the ring ends, in chip RAM
SPR_DATA_SIZE	= MAP_OC_END-SPR_DATA
	endc
TC_END		= OC_BASE
	endc
OC_NE		= OC_CAP+13		; entry pool (each entry holds >= 1 unit)
OC_SENT		= OC_NE			; address-order sentinel

TC_HEAD		= $0200			; TC_HB w hash buckets (entry, NIL)
TC_KEY		= TC_HEAD+2*TC_HB	; TC_N + 1 w key (tile | flip << 15), $FFFF free
TC_HNEXT	= TC_KEY+2*TC_N+16	; TC_N w
TC_PREV		= TC_HNEXT+2*TC_N	; TC_N + 1 w LRU list (sentinel TC_SENT: next = LRU-most)
TC_NEXT		= TC_PREV+2*TC_N+16	; TC_N + 1 w
TC_STAMP	= TC_NEXT+2*TC_N+16	; TC_N w render stamp of the last use
OC_E		= TC_STAMP+2*TC_N	; (OC_NE + 1) entries
OC_HEAD		= OC_E+(OC_NE+1)*OE_SIZE	; OC_HB w hash buckets
OC_VER		= OC_HEAD+2*OC_HB	; 16 bytes per ring unit: the entry's piece longs
RAST_NEED	= OC_VER+16*(OC_CAP+1)	; 240 l: stale words per line (bit w = window word w)
RAST_COV	= RAST_NEED+4*WIN_H	; 240 l: words rewritten anyway (columns, cells, iso)
RAST_HUD	= RAST_COV+4*WIN_H	; 240 l: stale HUD words (accounting)
CELLS		= RAST_HUD+4*WIN_H	; 16 x 16 w: group stamps of occupied cells
AREAS		= CELLS+2*256		; AREA_MAX x (u0, y0, u1, y1) w
AREA_RA		= AREAS+8*AREA_MAX	; w the first ring area in AREAS (ring mode; -1: none / overflow; hw27 L2)
DECJ		= AREA_RA+8	; 1,024 x (entry, key) w
PE		= DECJ+4*MAP_PIECE_MAX	; 1,024 w: tile entry of each piece of the current list
OHASH		= PE+2*MAP_PIECE_MAX	; 256 w: old-list buckets
OCHAIN		= OHASH+2*256		; OBJ_MAX w
L1RG		= OHASH			; SPR_L1: spr_l1's drawn regions, 4 b each (spr_match's buckets: free after it)
PF_KEY		= OCHAIN+2*OBJ_MAX	; PF_N w keys
PF_BUF		= (PF_KEY+2*PF_N+15)&-16	; PF_N x 160 bytes
LISTS		= (PF_BUF+PF_N*MAP_TE_SIZE+15)&-16	; 3 x LIST_SIZE
SPR_DATA_USED	= LISTS+3*LIST_SIZE
	ifnd	SPR_DATA_SIZE
SPR_DATA_SIZE	= SPR_DATA_USED
	endc
SPR_DATA_END	= SPR_DATA+SPR_DATA_USED
; ---- placement checks
	ifgt	4*OBJ_MAX-2*256
	fail	"spr.s: L1RG (4 * OBJ_MAX) does not fit in OHASH"
	endc
	ifgt	SPR_DATA_USED-SPR_DATA_SIZE
	fail	"spr.s: SPR_DATA_SIZE too small"
	endc
	ifgt	SPR_DATA_USED-(FX_SIZE+40*OC_CAP+352)
	fail	"spr.s: FX_SIZE does not cover the layout"
	endc
	ifgt	TC_BASE+TC_N*MAP_TE_SIZE-TC_END
	fail	"spr.s: the tile cache does not fit"
	endc
	ifgt	OC_BASE+OC_CAP*OC_UNIT-OC_END
	fail	"spr.s: the composed ring does not fit"
	endc
	iflt	OC_CAP-64
	fail	"spr.s: composed ring below 64 units"
	endc
	iflt	TC_N+OC_CAP-MAP_PIECE_MAX	; big renders: spill entries for every piece
	fail	"spr.s: TC_N + OC_CAP below MAP_PIECE_MAX"
	endc
	ifgt	OC_NE+1-32767/OE_SIZE
	fail	"spr.s: composed entry pool too large"
	endc
	ifeq	SPR_EXT
	ifgt	OC_END+SPR_DATA_USED-MAP_OC_END	; OC_END: SPR_DATA's chip address
	fail	"spr.s: SPR_DATA does not fit in TCACHE + OCACHE before COP_PAL_A"
	endc
	endc
; SPR_DISJ a0,a1,b0,b1,"text": fail when [a0, a1) and [b0, b1) overlap.
SPR_DISJ	macro
	iflt	(\1)-(\4)
	iflt	(\3)-(\2)
	fail	\5
	endc
	endc
	endm
	SPR_DISJ SPR_DATA,SPR_DATA_END,TC_BASE,TC_BASE+TC_N*MAP_TE_SIZE,"spr.s: SPR_DATA overlaps the tile cache"
	SPR_DISJ SPR_DATA,SPR_DATA_END,OC_BASE,OC_BASE+OC_CAP*OC_UNIT,"spr.s: SPR_DATA overlaps the composed ring"
; SPR_DATA or the trace ring inside a store region (S1, S2, S3) only with SPR_IN_STORE = 1.
SPR_OVL		macro			; \1 = start, \2 = end (exclusive), \3 = region
	ifeq	SPR_IN_STORE
	SPR_DISJ \1,\2,MAP_\3,MAP_\3_END,"spr.s: SPR_DATA or the trace ring lies in a store region (SPR_IN_STORE=1 only if the build keeps it free)"
	endc
	endm
	SPR_OVL	SPR_DATA,SPR_DATA_END,S1
	SPR_OVL	SPR_DATA,SPR_DATA_END,S2
	SPR_OVL	SPR_DATA,SPR_DATA_END,S3
	ifne	SPR_TRACE
	SPR_OVL	SPR_TRACE_BASE,SPR_TRACE_BASE+4+SPR_TRACE_REC*SPR_TRACE_N,S1
	SPR_OVL	SPR_TRACE_BASE,SPR_TRACE_BASE+4+SPR_TRACE_REC*SPR_TRACE_N,S2
	SPR_OVL	SPR_TRACE_BASE,SPR_TRACE_BASE+4+SPR_TRACE_REC*SPR_TRACE_N,S3
	SPR_DISJ SPR_DATA,SPR_DATA_END,SPR_TRACE_BASE,SPR_TRACE_BASE+4+SPR_TRACE_REC*SPR_TRACE_N,"spr.s: SPR_DATA overlaps the trace ring"
	endc

; SPR_T0: start the clock. SPR_T field: field = elapsed since the previous timestamp,
; field + 4 += elapsed. SPR_TP field: the same without moving the clock (a part of the next
; SPR_T interval).
SPR_T0	macro
	ifne	SPR_TIMING
	move.l	d0,-(sp)
	bsr	spr_now
	move.l	d0,SV_TLAST(a6)
	ifne	SPR_EXCL
	sf	SV_TYF(a6)
	endc
	move.l	(sp)+,d0
	endc
	endm
SPR_T	macro
	ifne	SPR_TIMING
	movem.l	d0-d1,-(sp)
	bsr	spr_now
	move.l	d0,d1
	sub.l	SV_TLAST(a6),d0
	move.l	d1,SV_TLAST(a6)
	move.l	d0,\1(a6)
	add.l	d0,\1+4(a6)
	ifne	SPR_EXCL
	move.b	SV_TYF(a6),d1		; a tick ended inside this phase: flag it
	extb.l	d1
	and.l	#1<<((\1-SV_T_SNAP)/8),d1
	or.l	d1,SV_TYM(a6)
	sf	SV_TYF(a6)
	endc
	movem.l	(sp)+,d0-d1
	endc
	endm
SPR_TP	macro
	ifne	SPR_TIMING
	movem.l	d0-d1,-(sp)
	bsr	spr_now
	sub.l	SV_TLAST(a6),d0
	move.l	d0,\1(a6)
	add.l	d0,\1+4(a6)
	movem.l	(sp)+,d0-d1
	endc
	endm

	cnop	0,4
; ================================================================ spr_init
spr_init:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	SPR_DATA,a6
	move.l	a6,a0
	move.l	#SPR_DATA_USED/4-1,d0
.cl:	clr.l	(a0)+
	subq.l	#1,d0
	bpl	.cl
	ifne	SPR_MARKS
	lea	MAP_TINDEX,a0		; no marks, no kept list: the first snapshot parses everything
	moveq	#SG_END/4-1,d0
.ck:	clr.l	(a0)+
	dbf	d0,.ck
	endc
	ifeq	SPR_TRACE-2
	clr.l	SPR_TRACE_BASE		; no records yet
	endc
	move.w	#2,SV_RENDER(a6)
	move.w	#1,SV_PROT(a6)
	move.w	#NIL,SV_BL(a6)
	move.w	#NIL,SV_BL+2(a6)
	clr.w	SV_SCR(a6)
	bsr	spr_tc_reset
	bsr	spr_oc_reset
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; spr_tc_reset: the tile cache empty: all entries free, in LRU order 0 .. TC_N - 1; empty hash buckets (a6 = SPR_DATA).
; spr_init's; and load.s ld_change's after a unit change (M6-5 part 4, deferred 241): the loader's buffers (tl.s's
; TL_RAW / TL_TRK / TL_TOCS, the band's LD_BUF) lie in the entries at MAP_TCACHE's start, so a cached key would
; show their bytes. The decoded tiles of the other entries stay right (a tile's pixels are the same in every unit),
; but the cache is emptied whole. The composed cache (the ring from entry TC_N on) is not touched.
spr_tc_reset:
	movem.l	d0-d1/a0-a3,-(sp)
	lea	TC_HEAD(a6),a0
	move.w	#TC_HB-1,d0
.tb:	move.w	#NIL,(a0)+
	dbf	d0,.tb
	lea	TC_KEY(a6),a1
	lea	TC_PREV(a6),a2
	lea	TC_NEXT(a6),a3
	moveq	#0,d0
.tc:	move.w	#$ffff,(a1)+
	move.w	d0,d1
	subq.w	#1,d1
	move.w	d1,(a2)+		; prev = i - 1
	move.w	d0,d1
	addq.w	#1,d1
	move.w	d1,(a3)+		; next = i + 1 (TC_N - 1 -> the sentinel)
	addq.w	#1,d0
	cmp.w	#TC_N,d0
	blo	.tc
	move.w	#TC_SENT,TC_PREV(a6)
	move.w	#0,TC_NEXT+2*TC_SENT(a6)
	move.w	#TC_N-1,TC_PREV+2*TC_SENT(a6)
	movem.l	(sp)+,d0-d1/a0-a3
	rts

; spr_oc_reset: the composed cache empty: every entry cleared and on the free list, no bucket
; used, the ring head at 0 (a6 = SPR_DATA).
spr_oc_reset:
	movem.l	d0-d1/a0,-(sp)
	lea	OC_HEAD(a6),a0
	move.w	#OC_HB-1,d0
.oh:	move.w	#NIL,(a0)+
	dbf	d0,.oh
	lea	OC_E(a6),a0
	move.w	#(OC_NE+1)*OE_SIZE/4-1,d0
.oc:	clr.l	(a0)+
	dbf	d0,.oc
	lea	OC_E(a6),a0
	moveq	#0,d0
.oe:	move.w	d0,d1
	addq.w	#1,d1
	cmp.w	#OC_NE,d1
	blo	.oe1
	moveq	#NIL,d1
.oe1:	move.w	d1,OE_HNEXT(a0)
	lea	OE_SIZE(a0),a0
	addq.w	#1,d0
	cmp.w	#OC_NE,d0
	blo	.oe
	clr.w	SV_EFREE(a6)
	lea	OC_E+OC_SENT*OE_SIZE(a6),a0
	move.w	#OC_SENT,OE_NEXT(a0)
	move.w	#OC_SENT,OE_PREV(a0)
	move.w	#OC_CAP,OE_UOFF(a0)
	clr.w	SV_RHEAD(a6)
	move.w	#OC_SENT,SV_RCUR(a6)
	clr.w	SV_RN(a6)
	movem.l	(sp)+,d0-d1/a0
	rts
	ifd	CEIL
spr_lceil:	dc.w	0		; c7b2: the CEIL byte the last spr_cache saw (.b)
	ifd	CEIL_P6
spr_lp6:	dc.w	0		; c9b2 O9: $FF while FL_MS = 2 as the last spr_cache saw (.b)
	endc
	endc

; ================================================================ timestamps
spr_now:				; d0 = r_cpu (r_now under SPR_EXCL), VERTB masked meanwhile
	move.w	sr,-(sp)
	ori.w	#$0300,sr
	ifeq	SPR_EXCL
	bsr	r_cpu			; T6: the render's CPU clock (no suspended ticks)
	else
	bsr	r_now
	endc
	ifne	SPR_EXCL
	sub.l	MAP_STATUS+SPR_ST_HALSUM,d0	; minus the handlers so far (a6 = SPR_DATA)
	move.l	d1,-(sp)
	move.l	MAP_STATUS+SPR_ST_TICKS,d1
	cmp.l	SV_TTICK(a6),d1
	beq.s	.nt
	move.l	d1,SV_TTICK(a6)
	st	SV_TYF(a6)
.nt:	btst	#DMAB_BBUSY-8,CUSTOM+DMACONR	; the blitter busy at this timestamp: counted
	beq.s	.nb
	addq.w	#1,SV_TBB(a6)
.nb:	move.l	(sp)+,d1
	endc
	move.w	(sp)+,sr
	rts

; ================================================================ spr_snap
; a0 = r_snap. Tick end (SN_SRC = SNS_TICKEND) with the list flag set: MAP_SPRBUF as the next
; body leaves it: the records at entries 50.., the tile words of the retired entries
; [50 + n, high water] cleared (tile 0, blank: skipped), everything else as it is. With the
; flag clear the body uploads nothing: MAP_SPRBUF as it is (SNF_KEPT). VERTB: MAP_SPRBUF.
; The list is made by spr_snap_inc (SPR_MARKS = 1) or by spr_snap_full: the same list.
spr_snap:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	SPR_DATA,a6
	SPR_T0
	ifeq	SPR_TRACE-2
	move.l	SV_TLAST(a6),SV_W0(a6)	; the render's interval: spr_snap .. the end of spr_emit
	move.l	MAP_STATUS+SPR_ST_HALSUM,SV_H0(a6)
	clr.l	SV_TYM(a6)
	clr.w	SV_TBB(a6)
	endc
	move.l	a0,a5			; a5 = r_snap
	move.l	SN_PIECES(a0),a1	; a1 = output
	and.w	#~SNF_KEPT,SN_FLAGS(a0)
	ifne	SPR_MARKS
	bsr	spr_snap_inc
	else
	bsr	spr_snap_full
	endc
	ifne	SPR_SNAPCHK
	bsr	spr_snap_chk
	endc
	move.l	a1,d0
	sub.l	SN_PIECES(a5),d0
	lsr.l	#3,d0
	move.w	d0,SN_NPIECES(a5)
	ifd	CEIL
	cmp.b	#2,MS_BLK+MS_ECEIL	; c7b2 O4 NOSPR (docs/m7-ceiling.md): the list taken as empty; the
	bne.s	.cgo			; snap (and the mark state) still ran; spr_prepare erases the old objects once
	clr.w	SN_NPIECES(a5)
.cgo:
	endc
	SPR_T	SV_T_SNAP
	movem.l	(sp)+,d0-d7/a0-a6
	rts

	ifne	SPR_MARKS
SPR_FULL	=	SPR_SNAPCHK		; spr_snap_full: only as the check's reference
	else
SPR_FULL	=	1
	endc
	ifne	SPR_FULL
; spr_snap_full: the list by a parse of the whole buffer. a5 = r_snap, a1 = output
; (advanced). Sets SNF_KEPT. Trashes d0-d7, a0, a2-a4.
spr_snap_full:
	lea	MAP_SPRBUF,a2
	tst.w	SN_SRC(a5)
	bne	.all			; VERTB fallback: the whole buffer
	lea	MAP_GAME_WRAM,a3
	btst	#0,GW_FLAG(a3)
	bne	.rec
	or.w	#SNF_KEPT,SN_FLAGS(a5)
.all:	move.w	#SPR_NENT,d7
	bra	spr_parse_buf
.rec:	moveq	#SPR_LIST0,d7		; entries 0-49
	bsr	spr_parse_buf
	bsr	spr_snap_rec		; the records; d6 = the first entry after the list part
	move.w	#SPR_NENT,d7
	sub.w	d6,d7
	ble	.x
	move.w	d6,d0
	lsl.w	#4,d0
	lea	MAP_SPRBUF,a2
	add.w	d0,a2
	bra	spr_parse_buf
.x:	rts
	endc

; spr_snap_rec: the record list as pieces (tick end, list flag set). a1 = output (advanced).
; Out: d6.l = the first entry after the list part, 50 .. 1,024: after the records and after
; the entries whose tile words the body will clear (through the high-water entry). Trashes
; d0-d5, d7, a0, a3, a4.
spr_snap_rec:
	lea	MAP_GAME_WRAM,a3
	move.l	GW_END(a3),d0		; n = ceil((end - start) / 5), 0 if end <= start
	sub.l	#MAP_GAME_WRAM+GW_LIST,d0
	ble	.nrec
	addq.l	#4,d0
	divu.w	#5,d0
	and.l	#$ffff,d0
	cmp.w	#SPR_NENT-SPR_LIST0,d0
	bls	.nok
	move.w	#SPR_NENT-SPR_LIST0,d0
	bra	.nok
.nrec:	moveq	#0,d0
.nok:	move.w	d0,d5			; d5 = n
	beq	.r0
	lea	GW_LIST(a3),a4
	move.w	d5,d7
	moveq	#SPR_LIST0,d6
	bsr	spr_parse_rec
.r0:	moveq	#SPR_LIST0,d6
	add.w	d5,d6			; d6 = first entry after the records
	move.l	GW_HW(a3),d0		; the body clears entries d6 .. high water if above d6
	sub.l	#MAP_SPRBUF,d0
	asr.l	#4,d0
	cmp.l	#SPR_NENT-1,d0
	ble	.h1
	move.l	#SPR_NENT-1,d0
.h1:	cmp.w	d6,d0
	ble	.h2
	addq.w	#1,d0
	move.w	d0,d6
.h2:	rts

	ifne	SPR_MARKS
; spr_snap_inc: the list of spr_snap_full, parsing only what was written. a5 = r_snap, a1 =
; output (advanced). Sets SNF_KEPT. Trashes d0-d7, a0, a2-a4; 40 bytes of stack more than
; spr_snap_full.
; The buffer is taken in blocks of 8 entries (m2api.i SM_*, SK_*). The list made here stays
; as the kept list (SK_LIST; r_main gives each snapshot another list than the one before):
; it holds the pieces of blocks 0-5 at its start and those of blocks SK_B0 .. 127 from SK_P2
; on (SK_B0 = 6 when the whole buffer was taken, else the first whole block after the list
; part), SK_CNT pieces for each block of SK_NE. The next snapshot copies the pieces of every
; block that is valid and parses the others from the buffer. Not valid (SK_INV): blocks the
; mark hooks named since the last tick-end snapshot (SM_MAP; SM_UPMAX: the uploads; SM_ALL:
; everything), and blocks 6 .. SK_B0 - 1, which the list part hid. Entries 48-49 and the
; entries from the end of the list part to the next block are parsed every time. Nothing is
; kept (every block parsed) for the first snapshot and for SM_ALL; a VERTB snapshot parses
; everything too and leaves the marks to the next tick end, because it may see a game
; routine half-way (the hooks mark before or after the routine writes). A tick-end snapshot
; runs with VERTB masked, between two ticks: no routine is half-way and none can run.
spr_snap_inc:
	move.l	a5,-(sp)
	move.l	a5,a0
	lea	MAP_TINDEX,a5		; a5 = marks and kept blocks
	addq.l	#1,SK_NSNAP(a5)
	tst.w	SN_SRC(a0)
	bne	.full			; VERTB: the marks stay
	lea	SM_MAP(a5),a2		; take the marks
	lea	SK_INV(a5),a3
	moveq	#3,d0
.tk:	move.l	(a2),d1
	clr.l	(a2)+
	or.l	d1,(a3)+
	dbf	d0,.tk
	moveq	#0,d1
	move.w	SM_UPMAX(a5),d1		; the uploads touched entries 50 .. d1 - 1
	beq	.nu
	clr.w	SM_UPMAX(a5)
	addq.w	#7,d1
	lsr.w	#3,d1
	moveq	#SPR_LIST0/8,d0
	bsr	spr_sk_inv
.nu:	tst.b	SM_ALL(a5)
	beq	.na
	sf	SM_ALL(a5)
	bra	.full
.na:	move.l	SK_LIST(a5),d0
	beq	.full			; no list yet
	cmp.l	a1,d0
	bne	.go			; (the same list again: nothing to copy from)
.full:	moveq	#-1,d0			; nothing is kept: every block is parsed
	lea	SK_INV(a5),a3
	move.l	d0,(a3)+
	move.l	d0,(a3)+
	move.l	d0,(a3)+
	move.l	d0,(a3)+
	move.w	#SPR_NENT/8,SK_B0(a5)
	addq.l	#1,SK_NFULL(a5)
.go:	lea	SK_INV(a5),a3		; SK_PARSED = SK_INV, SK_U = SK_INV | SK_NE
	moveq	#3,d0
.u:	move.l	(a3)+,d1
	move.l	d1,SK_PARSED-SK_INV-4(a3)
	or.l	SK_NE-SK_INV-4(a3),d1
	move.l	d1,SK_U-SK_INV-4(a3)
	dbf	d0,.u
	moveq	#0,d5			; blocks 0-5: entries 0-47
	moveq	#0,d4
	moveq	#SPR_LIST0/8,d6
	move.l	SK_LIST(a5),a3
	bsr	spr_sk_run
	moveq	#SPR_LIST0/8,d6		; d6 = first block of the second run
	move.l	(sp),a0
	tst.w	SN_SRC(a0)
	bne	.p2
	lea	MAP_GAME_WRAM,a3
	btst	#0,GW_FLAG(a3)
	bne	.rec
	or.w	#SNF_KEPT,SN_FLAGS(a0)
	bra	.p2
.rec:	lea	MAP_SPRBUF+(SPR_LIST0&-8)*16,a2	; entries 48 and 49
	moveq	#SPR_LIST0&7,d7
	bsr	spr_parse_buf
	bsr	spr_snap_rec		; the records; d6 = the first entry after the list part
	moveq	#7,d7
	add.w	d6,d7
	lsr.w	#3,d7			; its block, rounded up: the second run starts there
	move.w	d7,-(sp)
	move.w	d6,d0
	neg.w	d6
	and.w	#7,d6
	beq	.al
	move.w	d6,d7			; the entries before that block, as they are
	lsl.w	#4,d0
	lea	MAP_SPRBUF,a2
	add.w	d0,a2
	bsr	spr_parse_buf
.al:	moveq	#0,d6
	move.w	(sp)+,d6
.p2:	move.l	d6,-(sp)			; d6 = first block of the second run
	move.l	a1,-(sp)			; its pieces start here
	move.l	d6,d4
	moveq	#0,d5
	move.w	SK_B0(a5),d5		; the kept list has blocks SK_B0 .. 127 at SK_P2: start at
	cmp.l	d6,d5			; the lower of the two (kept blocks below d6 are passed
	bls	.s1			; over, blocks below SK_B0 are not valid)
	move.l	d6,d5
.s1:	move.l	SK_P2(a5),a3
	moveq	#SPR_NENT/16,d6
	add.l	d6,d6
	bsr	spr_sk_run
	move.l	(sp)+,SK_P2(a5)
	move.l	(sp)+,d1
	move.w	d1,SK_B0(a5)
	moveq	#SPR_LIST0/8,d0		; the blocks of the list part are not kept
	bsr	spr_sk_inv
	move.l	a5,a0
	move.l	(sp)+,a5			; r_snap
	move.l	SN_PIECES(a5),SK_LIST(a0)
	rts

; spr_sk_inv: blocks d0 .. d1 - 1 (longs) are not valid. a5 = MAP_TINDEX. Trashes d0, d2, d3.
spr_sk_inv:
	moveq	#32,d3
.l:	move.l	d1,d2
	sub.l	d0,d2
	ble	.x
	cmp.l	d3,d2
	bls	.w
	move.l	d3,d2
.w:	bfset	SK_INV(a5){d0:d2}
	add.l	d2,d0
	bra	.l
.x:	rts

; spr_sk_run: the blocks d5 .. d6 - 1 (longs). a5 = MAP_TINDEX, a1 = output (advanced), a3 =
; the kept pieces of the first of them that the kept list holds, d4.w = first block wanted:
; the blocks below it are only passed over in the kept list (the list part hides them now).
; A valid block's pieces are copied; any other block is parsed from the buffer, and SK_CNT
; and SK_NE are set from it. Only the blocks of SK_U (kept pieces, or not valid) are
; visited. Trashes d0-d7, a0, a2-a4. The loop lies within 256 bytes.
	cnop	0,4
spr_sk_run:
.l:	move.l	d6,d1
	sub.l	d5,d1
	ble	.x
	moveq	#32,d0
	cmp.l	d0,d1
	bls	.w
	move.l	d0,d1
.w:	bfffo	SK_U(a5){d5:d1},d0
	bne	.f
	move.l	d0,d5			; none in this field: d0 = its end
	bra	.l
.x:	rts
.f:	move.l	d0,d5
	addq.l	#1,d5
	moveq	#0,d2
	move.b	SK_CNT(a5,d0.w),d2
	lsl.w	#3,d2			; d2 = bytes of its kept pieces, if SK_NE
	cmp.w	d4,d0
	blo	.sk
	bfclr	SK_INV(a5){d0:1}
	beq	.cp			; valid
	cmp.w	#SPR_LIST0/8,d0		; not valid: the pieces the kept list has of it are passed over
	blo	.in
	cmp.w	SK_B0(a5),d0
	blo	.ps
.in:	bftst	SK_NE(a5){d0:1}
	beq	.ps
	add.w	d2,a3
.ps:	addq.l	#1,SK_NPARSE(a5)
	movem.l	d0/d4-d6/a1/a3,-(sp)
	lsl.l	#7,d0
	lea	MAP_SPRBUF,a2
	add.l	d0,a2
	moveq	#8,d7
	bsr	spr_parse_buf
	movem.l	(sp)+,d0/d4-d6/a0/a3	; a0 = the output before
	move.l	a1,d2
	sub.l	a0,d2
	lsr.l	#3,d2
	move.b	d2,SK_CNT(a5,d0.w)
	beq	.e0
	bfset	SK_NE(a5){d0:1}
	bra	.l
.e0:	bfclr	SK_NE(a5){d0:1}
	bra	.l
.sk:	bftst	SK_NE(a5){d0:1}
	beq	.l
	add.w	d2,a3
	bra	.l
.cp:	lsr.w	#3,d2
	subq.w	#1,d2
.c:	move.l	(a3)+,(a1)+
	move.l	(a3)+,(a1)+
	dbf	d2,.c
	bra	.l
	endc

; spr_parse_buf: a2 = first entry (16 bytes each, MAP_SPRBUF), d7.w = count (0 .. SPR_NENT),
; a1 = output (advanced). Trashes d0-d7, a0, a2-a4. Never-written entries (X | attr = 0:
; x = -28), the common case, are skipped eight at a time: one OR chain over the eight longs,
; one read per entry. A block that holds a written entry goes entry by entry from its start,
; and so does the run of written entries that follows, to its first empty entry; then blocks
; again. A written entry takes the window test in Y first (most that show nothing are parked
; above or below the window), then X, then the tile and its blank flag (.pc). Same list as
; the entry-by-entry parse. The loops (.blk to .r) lie within 256 bytes, the 68EC020's
; instruction cache.
	cnop	0,4
spr_parse_buf:
	move.l	MAP_STORE_DIR+SD_BLANK,a4
	cmp.l	#SD_MAGIC_V,MAP_STORE_DIR+SD_MAGIC
	beq	.b
	sub.l	a4,a4			; no store directory: no tile counts as blank
.b:	move.w	#$ff,d5
	move.w	#WIN_W+15,d4
	move.w	#WIN_H+15,d6
	ext.l	d7
	lsl.l	#4,d7
	lea	(a2,d7.l),a3		; a3 = end
	lea	-128(a3),a0		; a0 = end - 8 entries: the last start of a whole block
	bra	.chk
	cnop	0,4
.blk:	move.l	(a2),d0
	or.l	16(a2),d0
	or.l	32(a2),d0
	or.l	48(a2),d0
	or.l	64(a2),d0
	or.l	80(a2),d0
	or.l	96(a2),d0
	or.l	112(a2),d0
	bne	.e
	lea	128(a2),a2
.chk:	cmp.l	a0,a2
	bls	.blk
.e:	cmp.l	a3,a2			; entry by entry (a block with a written entry, or the last few)
	bhs	.x
	move.l	(a2),d0			; X | attr
	bne	.w
	lea	16(a2),a2		; never written
	bra	.e
.w:	move.w	8(a2),d2
	and.w	d5,d2			; Y
	moveq	#$10,d1
	and.w	d0,d1
	lsl.w	#4,d1			; 256 Ymsb
	add.w	d1,d2
	sub.w	#SPR_YOFF-15+SPR_WIN_Y0,d2	; y + 15 (y = Y + 256 Ymsb - 24): lines [y, y + 16) meet [0, 240)
	cmp.w	d6,d2
	bhs	.n
	move.w	d0,d3			; attr
	moveq	#$20,d1
	and.w	d0,d1
	lsl.w	#3,d1			; 256 Xmsb
	swap	d0
	and.w	d5,d0
	add.w	d1,d0
	sub.w	#28-15,d0		; x + 15: x = X + 256 Xmsb - 28 in [-15, 319]
	cmp.w	d4,d0
	bhs	.n
	bsr	.pc
.n:	lea	16(a2),a2
	cmp.l	a3,a2
	bhs	.x
	move.l	(a2),d0			; the run of written entries goes on,
	bne	.w
	lea	16(a2),a2		; or ends at an empty one: blocks again
	bra	.chk
.x:	rts
; the rest of an entry inside the window: d0 = x + 15, d2 = y + 15 - SPR_WIN_Y0, d3 = attr
.pc:	move.w	4(a2),d1		; tile = hi << 8 | lo, modulo 24,576
	lsl.w	#8,d1
	move.b	7(a2),d1
.m:	cmp.w	#SPR_NSPR,d1
	blo	.t
	sub.w	#SPR_NSPR,d1
	bra	.m
.t:	move.l	a4,d7
	beq	.nb
	move.w	d1,d7
	lsr.w	#3,d7
	btst	d1,(a4,d7.w)		; bit (tile & 7) of byte tile >> 3: 1 = blank
	bne	.r
.nb:	sub.w	#15,d0
	swap	d0
	sub.w	#15-SPR_WIN_Y0,d2
	move.w	d2,d0
	move.l	d0,(a1)+		; PC_X, PC_Y
	swap	d1			; PC_TILE in the high word
	and.w	#$8f,d3
	lsl.w	#8,d3			; PC_ATTR
	move.b	#PCF_FIXED,d3		; PC_FLAGS
	cmp.l	#MAP_SPRBUF+SPR_HUD_LO*16,a2
	blo	.f
	cmp.l	#MAP_SPRBUF+SPR_HUD_HI*16,a2
	bhi	.f
	move.b	#PCF_FIXED|PCF_HUD,d3
.f:	move.w	d3,d1
	move.l	d1,(a1)+		; PC_TILE, PC_ATTR, PC_FLAGS
.r:	rts

; spr_parse_rec: a4 = first record (5 bytes: X, attr, tile hi, tile lo, Y), d7.w = count
; (>= 1), d6.w = entry number of the first, a1 = output (advanced). Trashes d0-d4, d6, d7, a0,
; a4.
	cnop	0,4
spr_parse_rec:
	move.l	MAP_STORE_DIR+SD_BLANK,a0
	cmp.l	#SD_MAGIC_V,MAP_STORE_DIR+SD_MAGIC
	beq	.b
	sub.l	a0,a0
.b:	subq.w	#1,d7
.e:	move.l	(a4),d3			; X, attr, tile hi, tile lo in one read (any alignment): d3.w = tile
	move.l	d3,d0
	swap	d0
	move.b	d0,d4			; attr
	lsr.w	#8,d0			; X
	moveq	#$20,d1
	and.b	d4,d1
	lsl.w	#3,d1
	add.w	d1,d0
	sub.w	#28-15,d0		; x + 15
	cmp.w	#WIN_W+15,d0
	bhs	.n
	moveq	#0,d2
	move.b	4(a4),d2		; Y
	moveq	#$10,d1
	and.b	d4,d1
	lsl.w	#4,d1
	add.w	d1,d2
	sub.w	#SPR_YOFF,d2
	move.w	d2,d1
	add.w	#15-SPR_WIN_Y0,d1
	cmp.w	#WIN_H+15,d1
	bhs	.n
.m:	cmp.w	#SPR_NSPR,d3
	blo	.t
	sub.w	#SPR_NSPR,d3
	bra	.m
.t:	cmp.w	#0,a0
	beq	.nb
	move.w	d3,d1
	lsr.w	#3,d1
	btst	d3,(a0,d1.w)
	bne	.n
.nb:	sub.w	#15,d0
	swap	d0
	move.w	d2,d0
	move.l	d0,(a1)+		; PC_X, PC_Y
	swap	d3			; PC_TILE in the high word
	and.w	#$8f,d4
	lsl.w	#8,d4			; PC_ATTR
	move.b	#PCF_REC,d4		; PC_FLAGS (an over-long list can reach the HUD entries)
	cmp.w	#SPR_HUD_LO,d6
	blo	.f
	cmp.w	#SPR_HUD_HI,d6
	bhi	.f
	move.b	#PCF_REC|PCF_HUD,d4
.f:	move.w	d4,d3
	move.l	d3,(a1)+		; PC_TILE, PC_ATTR, PC_FLAGS
.n:	addq.l	#5,a4
	addq.w	#1,d6
	dbf	d7,.e
	rts

	ifne	SPR_SNAPCHK
; ================================================================ spr_snap_chk (SPR_SNAPCHK)
; a5 = r_snap, a1 = the end of the list spr_snap made. Makes the list again behind it with
; spr_snap_full, the parse of the whole buffer, and compares the two. A difference writes a
; crash record into the status block ('CRSH', vector $5350, PC = spr_snap_chk) and stops the
; machine. A list over half of MAP_PIECE_MAX is not checked (no room behind it). Trashes
; d0-d7, a0, a2-a4.
spr_snap_chk:
	move.l	a1,d0
	sub.l	SN_PIECES(a5),d0
	cmp.l	#MAP_PIECE_MAX*4,d0	; room for the second list behind the first
	bhi	.sk
	move.l	a1,-(sp)
	bsr	spr_snap_full
	ifeq	SPR_SNAPCHK-2
	cmp.l	(sp),a1			; the planted difference: the second list loses its last piece
	beq	.pl
	subq.l	#8,a1
.pl:
	endc
	move.l	(sp)+,a2		; a2 = the first list's end, the second's start
	move.l	SN_PIECES(a5),a0
	move.l	a1,d0
	sub.l	a2,d0
	move.l	a2,d1
	sub.l	a0,d1
	move.l	a2,a1			; the list ends where it did
	cmp.l	d0,d1
	bne	.bad
	move.l	a2,a3
	lsr.l	#2,d0
	beq	.sk
.c:	cmpm.l	(a0)+,(a3)+
	bne	.bad
	subq.l	#1,d0
	bne	.c
.sk:	rts
.bad:	move.l	#'CRSH',MAP_STATUS+$18
	move.l	#$5350,MAP_STATUS+$1c
	lea	spr_snap_chk(pc),a0
	move.l	a0,MAP_STATUS+$20
.h:	stop	#$2700
	bra	.h

	endc

	ifne	SPR_GRPCHK
; ================================================================ spr_group_chk (SPR_GRPCHK)
; After spr_group_do made the current list (a6 = SPR_DATA): makes the object list a second
; time with the plain grouping (SG_PLAIN: nothing taken over), as a list behind the
; snapshot's pieces, and compares what a grouping writes: the counts of the header, the
; piece longs, and of every record the hash, origin, size, count, first piece, palette, kind
; and flags. A difference writes a crash record into the status block ('CRSH', vector
; $5351, PC = spr_group_chk) and stops the machine. A snapshot of more than 210 pieces
; leaves no room behind its pieces and is not checked (SG_NUNCHK counts those, SG_NCHK the
; others). Trashes d0-d7, a0-a5.
spr_group_chk:
	move.l	SV_SNAP(a6),a1
	lea	MAP_TINDEX,a2
	moveq	#0,d0
	move.w	SN_NPIECES(a1),d0
	move.l	d0,d1
	lsl.l	#3,d0			; the pieces
	lsl.l	#2,d1
	add.l	d0,d1			; and their longs in the second list
	cmp.l	#MAP_PIECE_MAX*PC_SIZE-LH_PL,d1
	bhi	.sk
	addq.l	#1,SG_NCHK(a2)
	move.l	SN_PIECES(a1),a5
	add.l	d0,a5			; a5 = the second list
	move.l	a5,-(sp)
	st	SG_PLAIN(a2)
	bsr	spr_group_do
	sf	MAP_TINDEX+SG_PLAIN
	move.l	(sp)+,a1		; a1 = the second list, a5 = the first
	move.l	SV_CUR(a6),a5
	ifeq	SPR_GRPCHK-2
	tst.w	LH_N(a1)			; the planted difference: the hash of the second list's first object
	beq	.pl
	addq.l	#1,LH_OBJ+OB_HASH(a1)
.pl:
	endc
	move.l	LH_N(a5),d0		; LH_N, LH_NP
	cmp.l	LH_N(a1),d0
	bne	.bad
	move.w	LH_OVER(a5),d1
	cmp.w	LH_OVER(a1),d1
	bne	.bad
	lea	LH_PL(a5),a2
	lea	LH_PL(a1),a3
	move.w	d0,d1
	beq	.o0
.l:	cmpm.l	(a2)+,(a3)+
	bne	.bad
	subq.w	#1,d1
	bne	.l
.o0:	swap	d0
	tst.w	d0
	beq	.x
	lea	LH_OBJ(a5),a2
	lea	LH_OBJ(a1),a3
.o:	move.l	(a2),d1			; OB_HASH
	cmp.l	(a3),d1
	bne	.bad
	move.w	OB_Y(a2),d1
	cmp.w	OB_Y(a3),d1
	bne	.bad
	move.l	OB_N(a2),d1		; OB_N, OB_P
	cmp.l	OB_N(a3),d1
	bne	.bad
	move.l	OB_WPX(a2),d1		; OB_WPX, OB_HPX
	cmp.l	OB_WPX(a3),d1
	bne	.bad
	move.l	OB_PAL(a2),d1		; OB_PAL, OB_KIND, OB_FL, OB_W
	cmp.l	OB_PAL(a3),d1
	bne	.bad
	move.b	OB_H(a2),d1
	cmp.b	OB_H(a3),d1
	bne	.bad
	move.w	OB_WX(a2),d1
	cmp.w	OB_WX(a3),d1
	bne	.bad
	lea	OB_SIZE(a2),a2
	lea	OB_SIZE(a3),a3
	subq.w	#1,d0
	bne	.o
.x:	rts
.sk:	addq.l	#1,SG_NUNCHK(a2)
	rts
.bad:	move.l	#'CRSH',MAP_STATUS+$18
	move.l	#$5351,MAP_STATUS+$1c
	lea	spr_group_chk(pc),a0
	move.l	a0,MAP_STATUS+$20
.h:	stop	#$2700
	bra	.h

	endc

; ================================================================ spr_prepare
; a0 = r_snap, a1 = target view, a2 = dirty list (pf_prepare). Plans the render, emits
; group 2 (composition) and group 3 (restores).
spr_prepare:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	SPR_DATA,a6
	move.l	a0,SV_SNAP(a6)
	move.l	a1,SV_VIEW(a6)
	move.l	a2,SV_DIRTY(a6)
	SPR_T0
	bsr	spr_setup
	bsr	spr_group
	SPR_T	SV_T_GROUP
	bsr	spr_match
	SPR_T	SV_T_MATCH
	bsr	spr_dirty
	SPR_T	SV_T_DIRTY
	bsr	spr_iso
	ifne	SPR_L1
	bsr	spr_l1			; (its time counts as the iso pass's)
	endc
	SPR_T	SV_T_ISO
	bsr	spr_raster
	SPR_T	SV_T_RAST
	ifne	SPR_TIMING
	move.l	SV_T_MATCH(a6),d0	; plan = match + dirty + iso + raster
	add.l	SV_T_DIRTY(a6),d0
	add.l	SV_T_ISO(a6),d0
	add.l	SV_T_RAST(a6),d0
	move.l	d0,SV_T_PLAN(a6)
	add.l	d0,SV_T_PLAN+4(a6)
	endc
	ifeq	SPR_TRACE-2
	move.l	d0,-(sp)
	move.l	CUSTOM+VPOSR,d0
	lsr.l	#8,d0
	and.w	#$1ff,d0
	move.w	d0,SV_LCACHE(a6)
	move.l	(sp)+,d0
	endc
	bsr	spr_cache
	SPR_T	SV_T_CACHE
	bsr	spr_decode
	SPR_T	SV_T_DEC
	bsr	spr_mcompose
	SPR_T	SV_T_MCOMP
	ifeq	SPR_TRACE-2
	clr.l	SV_T_EM2(a6)
	endc
	tst.w	SV_NODRAW(a6)
	bne	.nd
	bsr	spr_emit_comp
	ifeq	SPR_TRACE-2
	SPR_TP	SV_T_EM2
	endc
	bsr	spr_emit_rest
.nd:	SPR_T	SV_T_EM23
	ifd	M7O_STATS		; M7 C3a: no statistics in the product (nothing reads them there);
	ifne	HAS_SCENARIO		; replay builds (scenario, timing, bench, trace): the record's cache counts
	bsr	spr_stats
	endc
	else
	bsr	spr_stats
	endc
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ---------------------------------------------------------------- setup
; Geometry of the target view, list selection, the full-repaint decision.
spr_setup:
	move.l	SV_VIEW(a6),a1
	addq.w	#1,SV_RENDER(a6)
	addq.l	#1,SV_C_REND(a6)
	move.l	BV_WX(a1),d0
	sub.l	BV_ORGX(a1),d0		; bitmap x of window pixel 0
	move.l	d0,d1
	asr.l	#4,d1
	move.l	d1,SV_C0(a6)
	moveq	#15,d2
	and.l	d0,d2
	move.w	d2,SV_XL(a6)
	move.l	BV_WX(a1),d3
	sub.l	d2,d3
	move.l	d3,SV_ORG(a6)
	add.l	#WIN_W-1,d0
	asr.l	#4,d0
	sub.l	d1,d0
	addq.w	#1,d0
	move.w	d0,SV_NWC(a6)
	move.w	BV_Y(a1),SV_BVY(a6)
	move.l	BV_BASE(a1),SV_BASE(a6)
	move.l	a1,-(sp)
	moveq	#PV_CLEAN,d0
	bsr	pf_view
	move.l	BV_BASE(a0),SV_CBASE(a6)
	move.l	(sp)+,a1
	move.l	SV_SNAP(a6),a0		; M3 S1: this render's snapshot (spr_prepare's a0)
	move.l	SN_P2B(a0),d0		; its pal2bank (per set); 0: the export's
	bne.s	.svp
	move.l	#MAP_R_EXPORT+EX_PAL2BANK,d0
.svp:	add.l	#16*PAL_SPR,d0
	move.l	d0,SV_PAL(a6)
	move.l	MAP_R_STATS+RT_CURLOG,SV_LOG(a6)
	; full repaint: pf rebuilt the buffer (PDF_ALL, rebase), or the old list does not fit
	clr.w	SV_FREST(a6)
	moveq	#0,d4			; d4 != 0: pf rebuilds the whole buffer
	btst	#0,BV_FLAGS+1(a1)	; BVF_REBASED
	sne	d4
	move.l	SV_DIRTY(a6),a2
	btst	#0,PD_FLAGS+1(a2)	; PDF_ALL
	beq	.pa
	moveq	#1,d4
.pa:	moveq	#1,d0
	and.w	BV_ID(a1),d0
	add.w	d0,d0
	move.w	SV_BL(a6,d0.w),d1
	clr.l	SV_OLD(a6)
	moveq	#1,d2			; d2 = full
	tst.b	d4
	bne	.nold
	tst.w	d1
	bmi	.own
	mulu.w	#LIST_SIZE,d1
	lea	LISTS(a6),a0
	add.l	d1,a0
	tst.w	LH_OVER(a0)
	bne	.own
	move.w	LH_BVY(a0),d3
	cmp.w	SV_BVY(a6),d3
	bne	.own
	move.l	a0,SV_OLD(a6)
	move.l	LH_ORG(a0),d3
	sub.l	SV_ORG(a6),d3
	move.l	d3,SV_DEL(a6)
	moveq	#0,d2
	bra	.nold
.own:	move.w	#1,SV_FREST(a6)		; the buffer's content is unknown: restore it all
.nold:	move.w	d2,SV_FULL(a6)
	ifne	M3_ALLOC+M3_P2BPERM	; m3s1g G2: the sprite row only changes with r_alloc or the test rotation
	movem.l	d0-d1/d3/a0/a2,-(sp)	; M3 S1 (D3): a sprite row change since this buffer's last
	move.l	SV_PAL(a6),a0		; draw repaints it all (spr_clip's overflow path)
	lea	SV_SP2B(a6),a2
	lsl.w	#3,d0			; d0 = 2 * (BV_ID & 1) -> 16 b per buffer
	add.w	d0,a2
	moveq	#0,d1
	moveq	#16/4-1,d3
.sp2:	move.l	(a0)+,d0
	cmp.l	(a2),d0
	beq.s	.sp3
	moveq	#1,d1
	move.l	d0,(a2)
.sp3:	addq.l	#4,a2
	dbf	d3,.sp2
	tst.w	d1
	beq.s	.sp4
	tst.w	SV_FULL(a6)
	bne.s	.sp4
	move.w	#1,SV_FULL(a6)
	move.w	#1,SV_FREST(a6)
.sp4:	movem.l	(sp)+,d0-d1/d3/a0/a2
	endc
	move.w	SV_SCR(a6),d1
	mulu.w	#LIST_SIZE,d1
	lea	LISTS(a6),a0
	add.l	d1,a0
	move.l	a0,SV_CUR(a6)
	rts

; ---------------------------------------------------------------- 1 group
; Pieces -> objects of the current list (m2_workload.group_strips, masked_h 32): runs of
; consecutive pieces with the same attribute byte; outside the HUD on a common 16-px grid
; without a repeated cell; HUD strips at any offsets (masked once off the grid, then at most
; 32 px tall); union box within 128 x 128 px.
spr_group:
	move.l	SV_SNAP(a6),a1
	move.l	SV_CUR(a6),a5
	move.l	SN_INDEX(a1),d0
	addq.l	#1,d0
	cmp.l	SV_PFSNAP(a6),d0	; grouped already by spr_prefetch, into this list?
	bne	.new
	cmp.l	LH_SNAP(a5),d0
	beq	spr_clip
.new:	clr.l	SV_PFSNAP(a6)
	bsr	spr_group_only
	bra	spr_clip

; spr_group_only: the grouping proper (into SV_CUR, from SV_SNAP); no view needed.
; SPR_GRPKEEP = 1: a group of the last grouping (SG_*, m2api.i) is taken over instead of
; made again when the new list has, at the same distance from its end, the same pieces,
; ended by the same piece (x, y, attribute, flags) or by the end of both lists: then
; spr_group_run would stop at the same piece with the same result and spr_group_obj would
; write the same record. Taken from the old record: hash, origin, size, palette, kind, the
; masked flag, and the piece longs; OB_P is this list's own. The old object list is never
; the one written here; the old pieces are compared where they lie, in the piece list of
; the snapshot grouped last, which must not have been written since (no spr_snap call
; since, or one, into another list). Otherwise, and after a list over OBJ_MAX, every group
; is made afresh. Nothing is carried over that depends on the render (spr_clip follows).
spr_group_only:
	move.l	SV_SNAP(a6),a1
	move.l	SV_CUR(a6),a5
	ifne	SPR_GRPCHK
	bsr	spr_group_do
	bra	spr_group_chk
spr_group_do:				; a1 = r_snap, a5 = the list to make
	endc
	move.l	SN_INDEX(a1),d0
	addq.l	#1,d0
	move.l	d0,LH_SNAP(a5)
	clr.w	LH_N(a5)
	clr.w	LH_NP(a5)
	clr.w	LH_OVER(a5)
	move.l	SN_PIECES(a1),a0	; a0 = next piece
	move.w	SN_NPIECES(a1),d7
	lsl.w	#3,d7
	lea	(a0,d7.w),a1		; a1 = end of the pieces
	lea	LH_OBJ(a5),a4		; a4 = next object record
	ifne	SPR_GRPKEEP
	; the last grouping: a2 = its next group (object record); d1 + a piece's address = the
	; offset, in its piece list, of the piece at the same distance from the end (negative:
	; none); d2 + a piece's address = that piece. Nothing to take over: d1 = - end.
	lea	MAP_TINDEX,a3
	move.l	a1,d1
	neg.l	d1
	ifne	SPR_GRPCHK
	tst.b	SG_PLAIN(a3)		; the check's second grouping: plain
	bne	.grp
	endc
	move.l	SG_LH(a3),d0
	move.l	a5,SG_LH(a3)		; this grouping is the next one's last
	move.l	SG_PCS(a3),d2
	move.l	a0,SG_PCS(a3)
	move.l	SK_NSNAP(a3),d3
	move.l	SG_NSNAP(a3),d4
	move.l	d3,SG_NSNAP(a3)
	tst.l	d0
	beq	.grp			; none yet
	cmp.l	a5,d0
	beq	.grp			; it is the list written now
	move.l	d0,a2
	tst.w	LH_OVER(a2)
	bne	.grp
	sub.l	d4,d3			; snapshots made since
	beq	.old			; none: its pieces are as they were
	subq.l	#1,d3
	bne	.grp			; more than one: its piece list may have been written
	cmp.l	SK_LIST(a3),d2		; one: into another list?
	beq	.grp
.old:	moveq	#0,d3
	move.w	LH_NP(a2),d3
	lsl.l	#3,d3
	add.l	d3,d1
	add.l	d1,d2
	lea	LH_PL(a2),a2
	move.l	a2,SG_OPL(a3)
	lea	LH_OBJ-LH_PL(a2),a2
	endc
.grp:	cmp.l	a1,a0
	ifne	SPR_GRPKEEP
	bhs	.endk
	else
	bhs	.end
	endc
	cmp.w	#OBJ_MAX-1,LH_N(a5)
	bhs	.over
	move.l	a0,a3			; first piece of the group
	ifne	SPR_GRPKEEP
	move.l	a0,d0
	add.l	d1,d0			; d0 = the old piece at the same distance from the end
	bmi	.new
.cur:	moveq	#0,d3			; the old group that starts at it (or the first after it)
	move.w	OB_P(a2),d3
	lsl.l	#3,d3
	cmp.l	d0,d3
	bhs	.fnd
	lea	OB_SIZE(a2),a2
	bra	.cur
.fnd:	bne	.new			; (the record after the last has OB_P = $ffff)
	lea	(a0,d2.l),a3
	move.w	OB_N(a2),d5
	move.w	d5,d6
	subq.w	#1,d6
.kc:	cmpm.l	(a3)+,(a0)+		; the same pieces?
	bne	.kf
	cmpm.l	(a3)+,(a0)+
	dbne	d6,.kc
	bne	.kf
	cmp.l	a1,a0			; ended by the same piece, or both lists end here?
	bhs	.kt
	move.l	(a0),d3
	cmp.l	(a3),d3
	bne	.kf
	move.w	PC_ATTR(a0),d3
	cmp.w	PC_ATTR(a3),d3
	bne	.kf
.kt:	move.l	(a2),(a4)		; OB_HASH
	move.w	OB_Y(a2),OB_Y(a4)
	move.w	d5,OB_N(a4)
	move.w	LH_NP(a5),d3
	move.w	d3,OB_P(a4)		; its piece longs in this list
	add.w	d5,LH_NP(a5)
	move.l	OB_WPX(a2),OB_WPX(a4)	; and OB_HPX
	move.l	OB_PAL(a2),d4		; OB_PAL, OB_KIND, OB_FL, OB_W
	and.l	#$ffff00ff+(OBF_MASKED<<8),d4	; of the flags only the grouping's own
	move.l	d4,OB_PAL(a4)
	move.l	OB_H(a2),OB_H(a4)	; OB_H, a free byte, OB_WX
	move.l	MAP_TINDEX+SG_OPL,a3
	lsr.l	#1,d0
	add.l	d0,a3			; its piece longs in the old list
	move.l	a1,d7
	lea	LH_PL(a5),a1
	lea	(a1,d3.w*4),a1
	subq.w	#1,d5
.kp:	move.l	(a3)+,(a1)+
	dbf	d5,.kp
	move.l	d7,a1
	lea	OB_SIZE(a2),a2
	addq.l	#1,MAP_TINDEX+SG_NKEPT
	bra	.nxt
.kf:	sub.l	d1,d0			; not the same: the group is made afresh
	move.l	d0,a3
.new:
	endc
	bsr	spr_group_run		; a0 = end of the group; d0 key, d3-d6 union, d7 grid
	bsr	spr_group_obj
.nxt:	lea	OB_SIZE(a4),a4
	addq.w	#1,LH_N(a5)
	bra	.grp
	ifne	SPR_GRPKEEP
.endk:	move.w	#-1,OB_P(a4)		; record LH_N (free: the list is not over) stops the next grouping's search
	moveq	#0,d0
	move.w	LH_N(a5),d0
	add.l	d0,MAP_TINDEX+SG_NGRP
	rts
	endc
.over:	; too many objects: the remaining pieces become one object drawn piece by piece (any
	; partition into consecutive runs draws exactly); the list cannot be matched against
	move.l	a1,a3
	move.w	#1,LH_OVER(a5)
	addq.l	#1,SV_C_LOVER(a6)
	bsr	spr_group_rest
	addq.w	#1,LH_N(a5)
.end:	rts

; spr_group_run: a3 = first piece, a1 = end of the pieces. Out: a0 = first piece after the
; group, d0.w = key (attribute byte << 8 | HUD), d3/d4 = union x0/x1, d5/d6 = union y0/y1
; (window lines), d7 = 1 on the grid, 0 masked strip. The union is kept as the range each
; next piece may lie in: x in [xlo, xhi] with xlo = x1 - 128, xhi = x0 + 112 (same in y), so
; the 128-px test is two compares. Cells: stamps in a 16-wide grid around the first piece.
	cnop	0,4
spr_group_run:
	movem.l	d1-d2/a2/a4-a5,-(sp)
	addq.w	#1,SV_GID(a6)
	bne	.g0
	bsr	spr_cells_reset
.g0:	lea	CELLS+2*128(a6),a2	; cell of the first piece
	move.w	SV_GID(a6),(a2)
	moveq	#0,d0
	move.w	PC_ATTR(a3),d0
	and.w	#$ff00|PCF_HUD,d0
	move.l	PC_X(a3),d1		; gx : gy (screen line)
	move.w	d1,d5
	move.w	d1,d6
	add.w	#16-SPR_GRP_MAX,d5	; ylo
	add.w	#SPR_GRP_MAX-16,d6	; yhi
	swap	d1
	move.w	d1,d3
	move.w	d1,d4
	add.w	#16-SPR_GRP_MAX,d3	; xlo
	add.w	#SPR_GRP_MAX-16,d4	; xhi
	swap	d1
	lea	PC_SIZE(a3),a0
.nx:	cmp.l	a1,a0
	bhs	.x
	move.w	PC_ATTR(a0),d7
	and.w	#$ff00|PCF_HUD,d7
	cmp.w	d0,d7
	bne	.x
	move.w	PC_X(a0),a4		; xj
	move.w	PC_Y(a0),a5		; yj
	cmp.w	a4,d3
	bgt	.x			; xj < xlo
	cmp.w	a4,d4
	blt	.x			; xj > xhi
	cmp.w	a5,d5
	bgt	.x
	cmp.w	a5,d6
	blt	.x
	btst	#16,d0
	bne	.hoff			; masked strip already: only the height counts
	move.w	a4,d7			; on the first piece's grid, in a new cell?
	swap	d1
	sub.w	d1,d7			; dx
	swap	d1
	moveq	#15,d2
	and.w	d7,d2
	bne	.offg
	asr.w	#4,d7			; dx / 16
	move.w	a5,d2
	sub.w	d1,d2			; dy
	ror.w	#4,d2
	cmp.w	#$1000,d2
	bhs	.offg			; dy not a multiple of 16
	rol.w	#4,d2
	add.w	d7,d2			; cell = 16 (dy / 16) + dx / 16
	add.w	d2,d2
	move.w	SV_GID(a6),d7
	cmp.w	(a2,d2.w),d7
	beq	.offg			; repeated cell
	move.w	d7,(a2,d2.w)
	bra	.take
.offg:	btst	#0,d0			; leaving the grid: world groups end, HUD strips get masked
	beq	.x
.hoff:	move.w	d6,d7			; height <= 32: yhi - ylo >= 208 and yj in [ylo + 96,
	sub.w	d5,d7			; yhi - 96]
	cmp.w	#2*SPR_GRP_MAX-16-SPR_STRIP_H,d7
	blt	.x
	move.w	d5,d7
	add.w	#SPR_GRP_MAX-SPR_STRIP_H,d7
	cmp.w	a5,d7
	bgt	.x
	move.w	d6,d7
	sub.w	#SPR_GRP_MAX-SPR_STRIP_H,d7
	cmp.w	a5,d7
	blt	.x
	bset	#16,d0
.take:	move.w	a4,d7			; xlo = max(xlo, xj - 112), xhi = min(xhi, xj + 112)
	sub.w	#SPR_GRP_MAX-16,d7
	cmp.w	d3,d7
	ble	.t1
	move.w	d7,d3
.t1:	add.w	#2*(SPR_GRP_MAX-16),d7
	cmp.w	d4,d7
	bge	.t2
	move.w	d7,d4
.t2:	move.w	a5,d7
	sub.w	#SPR_GRP_MAX-16,d7
	cmp.w	d5,d7
	ble	.t3
	move.w	d7,d5
.t3:	add.w	#2*(SPR_GRP_MAX-16),d7
	cmp.w	d6,d7
	bge	.t4
	move.w	d7,d6
.t4:	lea	PC_SIZE(a0),a0
	bra	.nx
.x:	exg	d3,d4			; union: x0 = xhi - 112, x1 = xlo + 128 (y the same, then
	sub.w	#SPR_GRP_MAX-16,d3	; window lines)
	add.w	#SPR_GRP_MAX,d4
	exg	d5,d6
	sub.w	#SPR_GRP_MAX-16+SPR_WIN_Y0,d5
	add.w	#SPR_GRP_MAX-SPR_WIN_Y0,d6
	moveq	#1,d7
	bclr	#16,d0
	beq	.g
	moveq	#0,d7
.g:	movem.l	(sp)+,d1-d2/a2/a4-a5
	rts

spr_cells_reset:			; the group stamp wrapped: clear the cell stamps
	movem.l	d0/a0,-(sp)
	lea	CELLS(a6),a0
	move.w	#256-1,d0
.c:	clr.w	(a0)+
	dbf	d0,.c
	move.w	#1,SV_GID(a6)
	movem.l	(sp)+,d0/a0
	rts

; spr_group_obj: pieces a3 .. a0 (exclusive) form one object; d0 = key (attr | HUD), d3-d6 =
; union (window x / window line), d7 = on the grid. a4 = object record, a5 = current list.
; Writes the record (clipping follows in spr_clip), the piece longs and the identity hash.
	cnop	0,4
spr_group_obj:
	movem.l	d0-d7/a0-a3,-(sp)
	move.w	d0,d1
	lsr.w	#8,d1
	and.w	#15,d1
	move.b	d1,OB_PAL(a4)
	moveq	#1,d1
	and.w	d0,d1
	move.b	d1,OB_KIND(a4)		; 1 = HUD
	moveq	#0,d1
	tst.w	d7
	bne	.grid
	moveq	#OBF_MASKED,d1
.grid:	move.b	d1,OB_FL(a4)
	move.w	d3,OB_WX(a4)
	move.w	d5,OB_Y(a4)
	move.w	d4,d1
	sub.w	d3,d1
	move.w	d1,OB_WPX(a4)
	add.w	#15,d1
	lsr.w	#4,d1
	move.b	d1,OB_W(a4)
	move.w	d6,d1
	sub.w	d5,d1
	move.w	d1,OB_HPX(a4)
	add.w	#15,d1
	lsr.w	#4,d1
	move.b	d1,OB_H(a4)
	move.l	a0,d1
	sub.l	a3,d1
	lsr.l	#3,d1
	move.w	d1,OB_N(a4)
	move.w	LH_NP(a5),d2
	move.w	d2,OB_P(a4)
	add.w	d1,LH_NP(a5)
	lea	LH_PL(a5),a2
	lea	(a2,d2.w*4),a2		; a2 = piece longs
	move.w	d5,d6			; d6 = screen line of y0 (d3 = x0)
	add.w	#SPR_WIN_Y0,d6
	moveq	#0,d7			; d7 = hash
	move.b	OB_FL(a4),d5		; bit 0: masked
	subq.w	#1,d1
.p:	move.l	(a3)+,d0		; x : y
	sub.w	d6,d0			; dy (word operations: no borrow between the two)
	swap	d0
	sub.w	d3,d0			; dx
	lsl.w	#8,d0
	lsl.l	#8,d0			; dy << 24 | dx << 16
	move.l	(a3)+,d2		; tile : attr : flags
	move.w	d2,d4
	and.w	#$8000,d4		; flip
	swap	d2
	or.w	d4,d2
	move.w	d2,d0			; PL = dy << 24 | dx << 16 | flip << 15 | tile
	move.l	d0,(a2)+
	move.l	d0,d2			; f = PL + (PL rol 7) ^ (PL >> 13)
	rol.l	#7,d2
	move.l	d0,d4
	lsr.l	#8,d4
	lsr.l	#5,d4
	eor.l	d4,d2
	add.l	d0,d2
	btst	#0,d5
	bne	.ord
	add.l	d2,d7			; unordered: a sum
	dbf	d1,.p
	bra	.e
.ord:	rol.l	#5,d7			; ordered (masked strip): a mix
	eor.l	d2,d7
	dbf	d1,.p
.e:	moveq	#0,d0
	move.w	OB_N(a4),d0
	swap	d0
	add.l	d0,d7			; + n << 16
	moveq	#0,d0
	move.b	OB_W(a4),d0
	lsl.w	#4,d0
	or.b	OB_H(a4),d0
	lsl.w	#4,d0
	add.l	d0,d7
	btst	#0,d5
	beq	.h
	bchg	#31,d7
.h:	move.l	d7,OB_HASH(a4)
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; spr_group_rest: the pieces a0 .. a3 become one REST object (a4): drawn piece by piece with
; their own palettes; PL holds only the tile keys.
spr_group_rest:
	movem.l	d0-d7/a0-a2,-(sp)
	move.l	a0,OB_SLOT(a4)
	move.w	#$7fff,d3		; union
	move.w	#-$7fff,d4
	move.w	#$7fff,d5
	move.w	#-$7fff,d6
	move.w	LH_NP(a5),d2
	move.w	d2,OB_P(a4)
	lea	LH_PL(a5),a2
	lea	(a2,d2.w*4),a2
	moveq	#0,d7
.p:	cmp.l	a3,a0
	bhs	.e
	move.w	PC_X(a0),d0
	cmp.w	d0,d3
	ble	.a
	move.w	d0,d3
.a:	add.w	#16,d0
	cmp.w	d0,d4
	bge	.b
	move.w	d0,d4
.b:	move.w	PC_Y(a0),d0
	sub.w	#SPR_WIN_Y0,d0
	cmp.w	d0,d5
	ble	.c
	move.w	d0,d5
.c:	add.w	#16,d0
	cmp.w	d0,d6
	bge	.d
	move.w	d0,d6
.d:	moveq	#0,d0
	move.w	PC_TILE(a0),d0
	tst.b	PC_ATTR(a0)
	bpl	.nf
	bset	#15,d0
.nf:	move.l	d0,(a2)+
	addq.w	#1,d7
	addq.l	#PC_SIZE,a0
	bra	.p
.e:	move.w	d7,OB_N(a4)
	add.w	d7,LH_NP(a5)
	move.w	d3,OB_WX(a4)
	move.w	d5,OB_Y(a4)
	sub.w	d3,d4
	move.w	d4,OB_WPX(a4)
	sub.w	d5,d6
	move.w	d6,OB_HPX(a4)
	add.w	#15,d4
	lsr.w	#4,d4
	move.b	d4,OB_W(a4)
	add.w	#15,d6
	lsr.w	#4,d6
	move.b	d6,OB_H(a4)
	clr.b	OB_PAL(a4)
	clr.b	OB_KIND(a4)
	move.b	#OBF_REST,OB_FL(a4)
	clr.l	OB_HASH(a4)
	movem.l	(sp)+,d0-d7/a0-a2
	rts

; spr_clip: every object of the current list: the clipped pixel box (to word columns
; 0 .. nwc - 1 and lines 0 .. 239), the blit rectangle (the window words its draw blit writes:
; max(w0, 0) .. min(w0 + W, nwc - 1)), the valid flag. Clears the per-render flags.
	cnop	0,4
spr_clip:
	move.l	SV_CUR(a6),a5
	tst.w	LH_OVER(a5)
	beq	.no
	tst.w	SV_FULL(a6)
	bne	.no
	move.w	#1,SV_FULL(a6)		; overflow: no matching, everything redrawn over a clean window
	move.w	#1,SV_FREST(a6)
.no:	move.l	SV_ORG(a6),LH_ORG(a5)
	move.w	SV_NWC(a6),LH_NWC(a5)
	move.w	SV_BVY(a6),LH_BVY(a5)
	move.w	SV_NWC(a6),d6
	move.w	d6,d5
	lsl.w	#4,d5			; d5 = 16 nwc
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
.o:	and.b	#OBF_MASKED|OBF_REST,OB_FL(a4)
	move.w	#NIL,OB_MATCH(a4)
	move.w	#NIL,OB_ENT(a4)
	move.w	OB_WX(a4),d0
	add.w	SV_XL(a6),d0
	move.w	d0,OB_U(a4)
	move.w	d0,d1
	add.w	OB_WPX(a4),d1
	tst.w	d0
	bpl	.a
	moveq	#0,d0
.a:	cmp.w	d5,d1
	ble	.b
	move.w	d5,d1
.b:	move.w	d0,OB_U0(a4)
	move.w	d1,OB_U1(a4)
	move.w	OB_Y(a4),d2
	move.w	d2,d3
	add.w	OB_HPX(a4),d3
	tst.w	d2
	bpl	.c
	moveq	#0,d2
.c:	cmp.w	#WIN_H,d3
	ble	.d
	move.w	#WIN_H,d3
.d:	move.w	d2,OB_Y0(a4)
	move.w	d3,OB_Y1(a4)
	cmp.w	d0,d1
	ble	.nv
	cmp.w	d2,d3
	ble	.nv
	bset	#OBB_VALID,OB_FL(a4)
.nv:	move.w	OB_U(a4),d0
	asr.w	#4,d0			; w0
	moveq	#0,d1
	move.b	OB_W(a4),d1
	add.w	d0,d1			; w0 + W
	tst.w	d0
	bpl	.e
	moveq	#0,d0
.e:	cmp.w	d6,d1
	blt	.f
	move.w	d6,d1
	subq.w	#1,d1
.f:	addq.w	#1,d1
	move.w	d0,OB_BW0(a4)
	move.w	d1,OB_BW1(a4)
	lea	OB_SIZE(a4),a4
	dbf	d7,.o
.x:	rts

; ---------------------------------------------------------------- 2 match
; Current objects against the target buffer's old list by (identity, palette, world
; position); the first unmatched old object with the same key wins (as the model). Then the
; order-change rule: matched objects whose old order is inverted and whose boxes overlap
; become dirty.

; SPR_OKEY: a2 = object, d1.l = its world x: d0.w = bucket (0-255) of (hash, palette, x, y).
; Trashes d2. Inline in spr_match's two loops (it was the routine spr_okey).
SPR_OKEY	macro
	move.l	OB_HASH(a2),d0
	eor.l	d1,d0
	move.w	OB_Y(a2),d2
	lsl.w	#5,d2
	eor.w	d2,d0
	moveq	#0,d2
	move.b	OB_PAL(a2),d2
	lsl.w	#4,d2
	add.w	d2,d0
	move.l	d0,d2
	swap	d2
	eor.w	d2,d0
	move.w	d0,d2
	lsr.w	#8,d2
	eor.w	d2,d0
	and.w	#255,d0
	endm

; SPR_OEA: \2 = the address of composed-cache entry \1 (a data register, word) plus offset \3,
; with no multiply and no scratch register (OE_SIZE = 24 = 3 x 8).
SPR_OEA	macro
	lea	OC_E+\3(a6,\1.w*8),\2
	lea	(\2,\1.w*8),\2
	lea	(\2,\1.w*8),\2
	endm
	ifne	OE_SIZE-24
	fail	spr.s: SPR_OEA assumes OE_SIZE = 24
	endc
	ifne	OB_SIZE-44
	fail	spr.s: spr_match assumes OB_SIZE = 44
	endc

; Step 5: the bucket clear stores 8 longs per instruction, the key is inline, the old objects
; are reached by a running pointer (insertion) or by shifts (candidates: 44 = 4 x 11), and the
; in-order piece compare is inline (spr_same_pieces only for the set compare of grid objects).
	cnop	0,4
spr_match:
	move.l	SV_CUR(a6),a5
	tst.w	SV_FULL(a6)
	bne	.x
	move.l	SV_OLD(a6),a3
	moveq	#-1,d0			; the 256 buckets: 16 x 8 longs
	moveq	#-1,d1
	moveq	#-1,d2
	moveq	#-1,d3
	moveq	#-1,d4
	moveq	#-1,d5
	moveq	#-1,d6
	move.l	d0,a1
	lea	OHASH+2*256(a6),a0
	moveq	#2*256/32-1,d7
.c:	movem.l	d0-d6/a1,-(a0)
	dbf	d7,.c
	lea	OCHAIN(a6),a1		; a0 = OHASH
	move.w	LH_N(a3),d7
	subq.w	#1,d7
	bmi	.cur0
	move.l	LH_ORG(a3),d6		; old origin
	move.w	d7,d0
	mulu.w	#OB_SIZE,d0
	lea	LH_OBJ(a3,d0.l),a2	; last to first: chains in increasing index order
.ins:	and.b	#~(OBF_MATCHED|OBF_DIRTY|OBF_ISO|OBF_COMPOSE|OBF_PIECES),OB_FL(a2)
	move.w	OB_U(a2),d1
	ext.l	d1
	add.l	d6,d1			; world x
	SPR_OKEY			; d0 = bucket
	move.w	(a0,d0.w*2),(a1,d7.w*2)
	move.w	d7,(a0,d0.w*2)
	lea	-OB_SIZE(a2),a2
	dbf	d7,.ins
.cur0:	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.ord
	move.l	SV_ORG(a6),d5
	move.l	SV_DEL(a6),d6
.cur:	move.w	OB_U(a4),d1
	ext.l	d1
	add.l	d5,d1
	move.l	a4,a2
	SPR_OKEY
	move.w	OHASH(a6,d0.w*2),d4	; candidates
	bmi	.nom
.cand:	move.w	d4,d0			; a2 = old object d4 (OB_SIZE = 44 = 4 x 11)
	lsl.w	#2,d0
	add.w	d4,d0
	add.w	d0,d0
	add.w	d4,d0
	lea	LH_OBJ(a3,d0.w*4),a2
	btst	#OBB_MATCHED,OB_FL(a2)
	bne.s	.nc
	move.l	OB_HASH(a2),d0
	cmp.l	OB_HASH(a4),d0
	bne.s	.nc
	move.b	OB_PAL(a2),d0
	cmp.b	OB_PAL(a4),d0
	bne.s	.nc
	move.b	OB_FL(a2),d0
	move.b	OB_FL(a4),d2
	eor.b	d2,d0
	and.b	#OBF_MASKED|OBF_REST,d0
	bne.s	.nc
	move.w	OB_Y(a2),d0
	cmp.w	OB_Y(a4),d0
	bne.s	.nc
	move.w	OB_N(a2),d0
	cmp.w	OB_N(a4),d0
	bne.s	.nc
	move.w	OB_U(a2),d0
	ext.l	d0
	add.l	d6,d0			; + SV_DEL
	move.w	OB_U(a4),d2
	ext.l	d2
	cmp.l	d2,d0
	bne.s	.nc
	move.w	OB_P(a2),d0		; the pieces in order
	lea	LH_PL(a3,d0.w*4),a0
	move.w	OB_P(a4),d0
	lea	LH_PL(a5,d0.w*4),a1
	move.w	OB_N(a4),d2
	subq.w	#1,d2
.pc:	cmpm.l	(a0)+,(a1)+
	dbne	d2,.pc
	beq.s	.hit
	btst	#OBB_MASKED,OB_FL(a4)	; masked strips: in order only
	bne.s	.vf
	bsr	spr_same_pieces		; as a set (grid objects): d0 = 0 same
	tst.w	d0
	beq.s	.hit
.vf:	addq.l	#1,SV_C_VFAIL(a6)
.nc:	move.w	OCHAIN(a6,d4.w*2),d4
	bpl	.cand
.nom:	bset	#OBB_DIRTY,OB_FL(a4)	; new (no match)
	bra.s	.nx
.hit:	bset	#OBB_MATCHED,OB_FL(a2)
	move.w	d4,OB_MATCH(a4)
.nx:	lea	OB_SIZE(a4),a4
	dbf	d7,.cur
.ord:	; order changes: a matched object whose old index lies below that of an earlier
	; matched object
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
	moveq	#NIL,d6			; highest old index so far
	moveq	#0,d5			; current index
.o:	move.w	OB_MATCH(a4),d0
	bmi	.on
	cmp.w	d6,d0
	bgt	.om
	bsr	spr_order_fix
	bra	.on
.om:	move.w	d0,d6
.on:	lea	OB_SIZE(a4),a4
	addq.w	#1,d5
	dbf	d7,.o
.x:	rts

; spr_order_fix: object a4 (index d5, old index d0) follows a matched object with a higher old
; index: every earlier matched object with a higher old index whose box overlaps it, and it,
; become dirty.
spr_order_fix:
	movem.l	d1-d7/a0-a3,-(sp)
	move.w	d0,d6
	lea	LH_OBJ(a5),a1
	move.w	d5,d7
	subq.w	#1,d7
	bmi	.x
.e:	move.w	OB_MATCH(a1),d0
	bmi	.n
	cmp.w	d6,d0
	ble	.n
	move.l	a4,a0
	bsr	spr_overlap_box
	beq	.n
	bset	#OBB_DIRTY,OB_FL(a1)
	bset	#OBB_DIRTY,OB_FL(a4)
.n:	lea	OB_SIZE(a1),a1
	dbf	d7,.e
.x:	movem.l	(sp)+,d1-d7/a0-a3
	rts

; spr_overlap_box: Z clear (ne) if the clipped boxes of objects a0 and a1 overlap.
spr_overlap_box:
	move.l	d0,-(sp)
	move.w	OB_U0(a0),d0
	cmp.w	OB_U1(a1),d0
	bge	.no
	move.w	OB_U0(a1),d0
	cmp.w	OB_U1(a0),d0
	bge	.no
	move.w	OB_Y0(a0),d0
	cmp.w	OB_Y1(a1),d0
	bge	.no
	move.w	OB_Y0(a1),d0
	cmp.w	OB_Y1(a0),d0
	bge	.no
	move.l	(sp)+,d0
	andi.b	#$fb,ccr
	rts
.no:	move.l	(sp)+,d0
	ori.b	#$04,ccr
	rts

; spr_same_pieces: object a2 of list a3 and object a4 of list a5 (same count): d0.w = 0 if
; their pieces are the same (ordered for masked strips, as a set otherwise), else 1.
spr_same_pieces:
	movem.l	d1/d3/a0-a1,-(sp)
	lea	LH_PL(a3),a0
	move.w	OB_P(a2),d0
	lea	(a0,d0.w*4),a0
	lea	LH_PL(a5),a1
	move.w	OB_P(a4),d0
	lea	(a1,d0.w*4),a1
	move.w	OB_N(a4),d1
	move.b	OB_FL(a4),d3
	bsr	spr_cmp_pl
	movem.l	(sp)+,d1/d3/a0-a1
	rts

; spr_cmp_pl: a0, a1 = piece longs that differ in order (both callers, spr_match and
; spr_oc_find, have compared them inline), d1.w = count, d3 bit 0 = masked (ordered:
; different). d0.w = 0 the same as a set.
spr_cmp_pl:
	movem.l	d1-d5/a0-a3,-(sp)
	move.l	a0,a2
	move.l	a1,a3
	btst	#0,d3
	bne	.diff
	move.w	d1,d2			; as sets: each piece of a3 is in a2 (unique cells)
	subq.w	#1,d2
.o:	move.l	(a3)+,d4
	move.l	a2,a0
	move.w	d1,d5
	subq.w	#1,d5
.i:	cmp.l	(a0)+,d4
	beq	.f
	dbf	d5,.i
	bra	.diff
.f:	dbf	d2,.o
	moveq	#0,d0
	bra	.x
.diff:	moveq	#1,d0
.x:	movem.l	(sp)+,d1-d5/a0-a3
	rts

; ---------------------------------------------------------------- 3 dirty
; Areas = stale (old boxes of vanished objects, whole words) + covered (the dirty list). An
; object whose box meets an area is dirty; then, in draw order, every object whose box meets
; an earlier dirty object's box.
	cnop	0,4
spr_dirty:
	move.l	SV_CUR(a6),a5
	ifne	SPR_L1
	lea	LH_OBJ(a5),a4		; L1: an object dirty already (unmatched, order change) is drawn whole
	move.w	LH_N(a5),d7
	bra.s	.w1
.w0:	btst	#OBB_DIRTY,OB_FL(a4)
	sne	OB_L1(a4)
	lea	OB_SIZE(a4),a4
.w1:	dbf	d7,.w0
	endc
	tst.w	SV_FULL(a6)
	bne	.all
	bsr	spr_areas		; d0 = 0 ok, else overflow: redraw everything
	tst.w	d0
	bne	.all
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
.o:	move.b	OB_FL(a4),d0
	and.b	#OBF_VALID|OBF_DIRTY,d0
	cmp.b	#OBF_VALID,d0
	bne	.on
	move.w	OB_U0(a4),d0
	move.w	OB_Y0(a4),d1
	move.w	OB_U1(a4),d2
	move.w	OB_Y1(a4),d3
	lea	AREAS(a6),a0
	move.w	SV_NAREA(a6),d6
	subq.w	#1,d6
	bmi	.on
.a:	cmp.w	4(a0),d0		; u0 < a.u1
	bge	.an
	cmp.w	(a0),d2			; a.u0 < u1
	ble	.an
	cmp.w	6(a0),d1		; y0 < a.y1
	bge	.an
	cmp.w	2(a0),d3		; a.y0 < y1
	ble	.an
	bset	#OBB_DIRTY,OB_FL(a4)
	bra	.on
.an:	addq.l	#8,a0
	dbf	d6,.a
.on:	lea	OB_SIZE(a4),a4
	dbf	d7,.o
	lea	LH_OBJ(a5),a4		; propagation in draw order
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	moveq	#0,d5
.p:	move.b	OB_FL(a4),d0
	and.b	#OBF_VALID|OBF_DIRTY,d0
	cmp.b	#OBF_VALID,d0
	bne	.pn
	lea	LH_OBJ(a5),a1
	move.w	d5,d6
	subq.w	#1,d6
	bmi	.pn
.q:	move.b	OB_FL(a1),d0
	and.b	#OBF_VALID|OBF_DIRTY,d0
	cmp.b	#OBF_VALID|OBF_DIRTY,d0
	bne	.qn
	move.l	a4,a0
	bsr	spr_overlap_box
	beq	.qn
	bset	#OBB_DIRTY,OB_FL(a4)
	bra	.pn
.qn:	lea	OB_SIZE(a1),a1
	dbf	d6,.q
.pn:	lea	OB_SIZE(a4),a4
	addq.w	#1,d5
	dbf	d7,.p
.x:	rts
.all:	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
.al:	bset	#OBB_DIRTY,OB_FL(a4)
	ifne	SPR_L1
	st	OB_L1(a4)		; everything redrawn whole
	endc
	lea	OB_SIZE(a4),a4
	dbf	d7,.al
	rts

	ifne	SPR_L1
; spr_l1 (SPR_L1; op1's lever L1, build/m7/opt/m36/op1_note.md, op2_note.md): after spr_iso, in draw order.
; An object dirty before the areas (OB_L1 = $FF: unmatched, order change, full repaint), an iso object or a
; HUD strip is drawn whole when dirty (its region: the blit rectangle). Any other valid object is drawn only
; over box & bbox(the areas meeting its box, the earlier drawn regions meeting its box), in whole words
; (DIRTY set, OB_L1 = its region's index + 1), or not at all (DIRTY cleared). L1RG: the drawn regions in
; draw order (b: first word, end word, first line, end line; ends exclusive). The model: m2_cachesim.py l1.
	cnop	0,4
spr_l1:
	move.l	SV_CUR(a6),a5
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	mulu.w	#OB_SIZE,d7
	lea	(a4,d7.l),a5		; the end of the objects
	lea	L1RG(a6),a3		; the next region
	ifne	SPR_L1AB
	tst.b	SV_L1AB(a6)
	beq	.qt
	endc
	bra	.ot
.o:	move.b	OB_L1(a4),d4		; $FF: whole
	clr.b	OB_L1(a4)
	move.b	OB_FL(a4),d5
	btst	#OBB_VALID,d5
	beq	.n
	tst.b	d4
	bne	.wh
	btst	#OBB_ISO,d5
	bne	.wh
	tst.b	OB_KIND(a4)
	beq	.m
.wh:	btst	#OBB_DIRTY,d5
	beq	.n
	move.b	OB_BW0+1(a4),(a3)+	; drawn whole: the blit rectangle
	move.b	OB_BW1+1(a4),(a3)+
	move.b	OB_Y0+1(a4),(a3)+
	move.b	OB_Y1+1(a4),(a3)+
	bra	.n
.m:	move.l	#$7f80ff00,SV_L1ACC(a6)	; no part yet
	move.w	OB_U0(a4),d0
	move.w	OB_Y0(a4),d1
	move.w	OB_U1(a4),d2
	move.w	OB_Y1(a4),d3
	lea	AREAS(a6),a0
	move.w	SV_NAREA(a6),d6
	bra	.at
.a:	cmp.w	4(a0),d0		; u0 < a.u1
	bge	.an
	cmp.w	(a0),d2			; a.u0 < u1
	ble	.an
	cmp.w	6(a0),d1		; y0 < a.y1
	bge	.an
	cmp.w	2(a0),d3		; a.y0 < y1
	ble	.an
	move.w	(a0),d4
	asr.w	#4,d4			; the area's first word
	cmp.b	SV_L1ACC(a6),d4
	bge	.a1
	move.b	d4,SV_L1ACC(a6)
.a1:	move.w	4(a0),d4
	add.w	#15,d4
	asr.w	#4,d4			; its end word
	cmp.b	SV_L1ACC+1(a6),d4
	ble	.a2
	move.b	d4,SV_L1ACC+1(a6)
.a2:	move.b	3(a0),d4		; its lines
	cmp.b	SV_L1ACC+2(a6),d4
	bhs	.a3
	move.b	d4,SV_L1ACC+2(a6)
.a3:	move.b	7(a0),d4
	cmp.b	SV_L1ACC+3(a6),d4
	bls	.an
	move.b	d4,SV_L1ACC+3(a6)
.an:	addq.l	#8,a0
.at:	dbf	d6,.a
	move.w	d0,d6
	asr.w	#4,d6			; the box's first word
	move.w	d2,d7
	subq.w	#1,d7
	asr.w	#4,d7			; its last word
	lea	L1RG(a6),a0
	bra	.rt
.r:	cmp.b	(a0),d7			; r.first <= last
	blt	.rn
	cmp.b	1(a0),d6		; first < r.end
	bge	.rn
	cmp.b	2(a0),d3		; r.y0 < y1 (lines unsigned)
	bls	.rn
	cmp.b	3(a0),d1		; y0 < r.y1
	bhs	.rn
	move.b	(a0),d4
	cmp.b	SV_L1ACC(a6),d4
	bge	.r1
	move.b	d4,SV_L1ACC(a6)
.r1:	move.b	1(a0),d4
	cmp.b	SV_L1ACC+1(a6),d4
	ble	.r2
	move.b	d4,SV_L1ACC+1(a6)
.r2:	move.b	2(a0),d4
	cmp.b	SV_L1ACC+2(a6),d4
	bhs	.r3
	move.b	d4,SV_L1ACC+2(a6)
.r3:	move.b	3(a0),d4
	cmp.b	SV_L1ACC+3(a6),d4
	bls	.rn
	move.b	d4,SV_L1ACC+3(a6)
.rn:	addq.l	#4,a0
.rt:	cmp.l	a3,a0
	blo	.r
	cmp.b	#$80,SV_L1ACC+1(a6)
	bne	.f
	bclr	#OBB_DIRTY,OB_FL(a4)	; nothing changed under it: not drawn
	bra	.n
.f:	move.b	SV_L1ACC(a6),d4		; the region: the parts' box inside the object's box
	cmp.b	d6,d4
	bge	.f1
	move.b	d6,d4
.f1:	move.b	d4,(a3)
	addq.w	#1,d7
	move.b	SV_L1ACC+1(a6),d4
	cmp.b	d7,d4
	ble	.f2
	move.b	d7,d4
.f2:	move.b	d4,1(a3)
	move.b	SV_L1ACC+2(a6),d4
	cmp.b	d1,d4
	bhs	.f3
	move.b	d1,d4
.f3:	move.b	d4,2(a3)
	move.b	SV_L1ACC+3(a6),d4
	cmp.b	d3,d4
	bls	.f4
	move.b	d3,d4
.f4:	move.b	d4,3(a3)
	bset	#OBB_DIRTY,OB_FL(a4)
	move.l	a3,d4
	lea	L1RG-4(a6),a0
	sub.l	a0,d4
	lsr.w	#2,d4
	move.b	d4,OB_L1(a4)		; a clipped draw
	addq.l	#4,a3
.n:	lea	OB_SIZE(a4),a4
.ot:	cmp.l	a5,a4
	blo	.o
	rts
	ifne	SPR_L1AB
.q:	clr.b	OB_L1(a4)		; L1 off: every draw whole, as without SPR_L1
	lea	OB_SIZE(a4),a4
.qt:	cmp.l	a5,a4
	blo	.q
	rts
	endc
	endc

; spr_areas: stale and covered areas into AREAS (u0, y0, u1, y1; clipped, not empty).
; d0.w = 0 ok, 1 overflow.
spr_areas:
	movem.l	d1-d7/a0-a5,-(sp)
	ifd	PFRG
	move.w	#-1,AREA_RA(a6)
	endc
	lea	AREAS(a6),a0
	moveq	#0,d7			; count
	move.w	SV_NWC(a6),d6
	lsl.w	#4,d6			; 16 nwc
	move.l	SV_OLD(a6),a3		; stale: vanished old objects
	lea	LH_OBJ(a3),a2
	move.w	LH_N(a3),d5
	subq.w	#1,d5
	bmi	.cov
	move.l	SV_DEL(a6),d4
.v:	move.b	OB_FL(a2),d0
	and.b	#OBF_VALID|OBF_MATCHED,d0
	cmp.b	#OBF_VALID,d0
	bne	.vn
	bsr	spr_stale_rect		; d0-d3 = word-aligned box in the new frame; Z: empty
	beq	.vn
	cmp.w	#AREA_MAX,d7
	bhs	.ovf
	movem.w	d0-d3,(a0)
	addq.l	#8,a0
	addq.w	#1,d7
.vn:	lea	OB_SIZE(a2),a2
	dbf	d5,.v
.cov:	move.l	SV_DIRTY(a6),a2		; covered: the dirty list (bitmap columns, lines)
	move.w	PD_COUNT(a2),d5
	lea	PD_ENTRY(a2),a2
	subq.w	#1,d5
	bmi	.rga
.d:	bsr	spr_pd_rect		; d0-d3; Z: empty
	beq	.dn
	cmp.w	#AREA_MAX,d7
	bhs	.ovf
	movem.w	d0-d3,(a0)
	addq.l	#8,a0
	addq.w	#1,d7
.dn:	addq.l	#PDE_SIZE,a2
	dbf	d5,.d
.rga:
	ifd	PFRG
	lea	MAP_PFDATA,a3		; one address (the fast profile relocates PFDATA)
	tst.w	PFV_RM(a3)	; hw27 L2 / X2: the ring's window cells (composed after the restores) as areas:
	beq	.ok			; objects over them dirty, the cells not covered. Per window column k the rows
	move.w	d7,AREA_RA(a6)
	link	a4,#-56			; from its first to its last window cell (-56: 24 x min.b, max.b; -8: an entry)
	lea	-56(a4),a1
	move.l	#$ff00ff00,d0
	moveq	#12-1,d1
.ri:	move.l	d0,(a1)+
	dbf	d1,.ri
	lea	-56(a4),a1
	move.l	PFV_RLST(a3),a2
	move.w	PFV_RN(a3),d5
	subq.w	#1,d5
	bmi.s	.rw
.re:	move.w	RGE_R(a2),d0		; residue r -> k = (r - RL) mod 24
	sub.w	PFV_RL(a3),d0
	bpl.s	.rk
	add.w	#24,d0
.rk:	add.w	d0,d0
	move.w	RGE_I(a2),d1
	cmp.b	(a1,d0.w),d1
	bhs.s	.r1
	move.b	d1,(a1,d0.w)
.r1:	cmp.b	1(a1,d0.w),d1
	bls.s	.r2
	move.b	d1,1(a1,d0.w)
.r2:	lea	RGE_SIZE(a2),a2
	dbf	d5,.re
.rw:	moveq	#0,d5
.rc:	move.b	(a1,d5.w*2),d1
	cmp.b	1(a1,d5.w*2),d1
	bhi.s	.rn			; no window cell in column k
	move.w	d5,d4			; columns with the same rows merged
.rm:	addq.w	#1,d4
	cmp.w	#24,d4
	bhs.s	.rq
	move.w	(a1,d4.w*2),d0
	cmp.w	(a1,d5.w*2),d0
	beq.s	.rm
.rq:	lea	-8(a4),a2
	move.l	PFV_CL(a3),d0
	add.w	d5,d0
	move.w	d0,PDE_X(a2)
	moveq	#0,d0
	move.b	d1,d0
	lsl.w	#4,d0
	move.w	d0,PDE_Y(a2)
	move.w	d4,d0
	sub.w	d5,d0
	move.w	d0,PDE_W(a2)
	moveq	#0,d0
	move.b	1(a1,d5.w*2),d0
	sub.b	d1,d0
	addq.w	#1,d0
	lsl.w	#4,d0
	move.w	d0,PDE_H(a2)
	move.w	d4,d5			; the next column group
	bsr	spr_pd_rect		; d0-d3; Z: empty
	beq.s	.rc2
	cmp.w	#AREA_MAX,d7
	bhs.s	.rov
	movem.w	d0-d3,(a0)
	addq.l	#8,a0
	addq.w	#1,d7
	bra.s	.rc2
.rn:	addq.w	#1,d5
.rc2:	cmp.w	#24,d5
	blo.s	.rc
	unlk	a4
	bra	.ok
.rov:	unlk	a4
	move.w	#-1,AREA_RA(a6)
	bra	.ovf
	endc
.ok:	move.w	d7,SV_NAREA(a6)
	moveq	#0,d0
	movem.l	(sp)+,d1-d7/a0-a5
	rts
.ovf:	addq.l	#1,SV_C_AOVER(a6)
	move.w	d7,SV_NAREA(a6)
	moveq	#1,d0
	movem.l	(sp)+,d1-d7/a0-a5
	rts

; spr_pd_rect: dirty-list entry a2 -> d0.l/d2.l = u0/u1, d1/d3 = y0/y1 in the window, clipped
; (d6 = 16 nwc); Z set if empty.
spr_pd_rect:
	move.w	PDE_X(a2),d0
	ext.l	d0
	sub.l	SV_C0(a6),d0
	lsl.l	#4,d0
	move.w	PDE_W(a2),d2
	ext.l	d2
	lsl.l	#4,d2
	add.l	d0,d2
	move.w	PDE_Y(a2),d1
	sub.w	SV_BVY(a6),d1
	move.w	d1,d3
	add.w	PDE_H(a2),d3
	bra	spr_clip_area

; spr_stale_rect: old object a2, d4.l = old origin - new origin, d6 = 16 nwc. Out d0-d3 = its
; clipped box in the new frame, widened to whole words, clipped again; Z set if empty.
spr_stale_rect:
	move.w	OB_U0(a2),d0
	ext.l	d0
	add.l	d4,d0
	and.l	#-16,d0			; floor to a word
	move.w	OB_U1(a2),d2
	ext.l	d2
	add.l	d4,d2
	add.l	#15,d2
	and.l	#-16,d2			; ceil to a word
	move.w	OB_Y0(a2),d1
	move.w	OB_Y1(a2),d3
; spr_clip_area: d0.l/d2.l = u0/u1, d1/d3 = y0/y1 -> clipped to [0, 16 nwc) x [0, 240);
; Z set if empty. d6.w = 16 nwc.
spr_clip_area:
	tst.l	d0
	bpl	.a
	moveq	#0,d0
.a:	move.l	d6,-(sp)
	ext.l	d6
	cmp.l	d6,d2
	ble	.b
	move.l	d6,d2
.b:	move.l	(sp)+,d6
	tst.w	d1
	bpl	.c
	moveq	#0,d1
.c:	cmp.w	#WIN_H,d3
	ble	.d
	move.w	#WIN_H,d3
.d:	cmp.l	d0,d2
	ble	.e
	cmp.w	d1,d3
	ble	.e
	andi.b	#$fb,ccr
	rts
.e:	ori.b	#$04,ccr
	rts

; ---------------------------------------------------------------- 4 iso
; A dirty object whose blit rectangle meets no other valid object's blit rectangle is drawn
; with the combined restore and draw (C = clean background).
	cnop	0,4
spr_iso:
	ifd	PFRG
	move.l	a3,-(sp)
	suba.l	a3,a3			; a3 = the first ring area (ring mode), else 0
	tst.w	MAP_PFDATA+PFV_RM	; hw27 L2: in ring mode an object meeting a ring area is not iso (its C, the
	beq.s	.r0			; clean background, is stale under the windows); none on a full pass or an overflow
	tst.w	SV_FULL(a6)
	bne	.x
	move.w	AREA_RA(a6),d0
	bmi	.x
	lea	AREAS(a6),a3
	lsl.w	#3,d0
	adda.w	d0,a3
.r0:
	endc
	move.l	SV_CUR(a6),a5
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
	moveq	#0,d5
.o:	move.b	OB_FL(a4),d0
	and.b	#OBF_VALID|OBF_DIRTY,d0
	cmp.b	#OBF_VALID|OBF_DIRTY,d0
	bne	.n
	move.w	OB_BW0(a4),d0
	move.w	OB_Y0(a4),d1
	move.w	OB_BW1(a4),d2
	move.w	OB_Y1(a4),d3
	lea	LH_OBJ(a5),a0
	move.w	LH_N(a5),d6
	subq.w	#1,d6
	moveq	#0,d4
.j:	cmp.w	d4,d5
	beq	.jn
	btst	#OBB_VALID,OB_FL(a0)
	beq	.jn
	cmp.w	OB_BW1(a0),d0
	bge	.jn
	cmp.w	OB_BW0(a0),d2
	ble	.jn
	cmp.w	OB_Y1(a0),d1
	bge	.jn
	cmp.w	OB_Y0(a0),d3
	ble	.jn
	bra	.n			; meets another blit rectangle
.jn:	lea	OB_SIZE(a0),a0
	addq.w	#1,d4
	dbf	d6,.j
	ifd	PFRG
	move.l	a3,d6
	beq.s	.ri
	move.l	a3,a0
	move.w	SV_NAREA(a6),d6
	sub.w	AREA_RA(a6),d6
	subq.w	#1,d6
	bmi.s	.ri
	lsl.w	#4,d0			; the blit rectangle in pixels
	lsl.w	#4,d2
.rt:	cmp.w	4(a0),d0
	bge.s	.rn
	cmp.w	(a0),d2
	ble.s	.rn
	cmp.w	6(a0),d1
	bge.s	.rn
	cmp.w	2(a0),d3
	ble.s	.rn
	bra	.n			; meets a ring area
.rn:	addq.l	#8,a0
	dbf	d6,.rt
.ri:
	endc
	bset	#OBB_ISO,OB_FL(a4)
.n:	lea	OB_SIZE(a4),a4
	addq.w	#1,d5
	dbf	d7,.o
.x:
	ifd	PFRG
	move.l	(sp)+,a3
	endc
	rts

; ---------------------------------------------------------------- 5 restore raster
; NEED = stale areas (words), COV = dirty-list areas + blit rectangles of iso objects; the
; render restores NEED & ~COV (spr_emit_rest). Only the lines of the stale areas matter.
	cnop	0,4
spr_raster:
	move.w	#WIN_H,SV_YMIN(a6)
	clr.w	SV_YMAX(a6)
	tst.w	SV_FULL(a6)
	bne	.x
	move.l	SV_OLD(a6),a3
	tst.w	LH_N(a3)
	beq	.x
	move.w	#WIN_H,d4		; line range of the vanished objects
	moveq	#0,d5
	lea	LH_OBJ(a3),a2
	move.w	LH_N(a3),d7
	subq.w	#1,d7
.r:	move.b	OB_FL(a2),d0
	and.b	#OBF_VALID|OBF_MATCHED,d0
	cmp.b	#OBF_VALID,d0
	bne	.rn
	cmp.w	OB_Y0(a2),d4
	ble	.r1
	move.w	OB_Y0(a2),d4
.r1:	cmp.w	OB_Y1(a2),d5
	bge	.rn
	move.w	OB_Y1(a2),d5
.rn:	lea	OB_SIZE(a2),a2
	dbf	d7,.r
	cmp.w	d4,d5
	ble	.x
	move.w	d4,SV_YMIN(a6)
	move.w	d5,SV_YMAX(a6)
	lea	RAST_NEED(a6,d4.w*4),a0	; clear NEED, COV, HUD over [ymin, ymax)
	lea	RAST_COV(a6,d4.w*4),a1
	lea	RAST_HUD(a6,d4.w*4),a2
	move.w	d5,d7
	sub.w	d4,d7
	subq.w	#1,d7
.cl:	clr.l	(a0)+
	clr.l	(a1)+
	clr.l	(a2)+
	dbf	d7,.cl
	move.w	SV_NWC(a6),d6
	lsl.w	#4,d6
	move.l	SV_DEL(a6),d4		; NEED (and HUD) from the vanished objects
	lea	LH_OBJ(a3),a2
	move.w	LH_N(a3),d7
	subq.w	#1,d7
.v:	move.b	OB_FL(a2),d0
	and.b	#OBF_VALID|OBF_MATCHED,d0
	cmp.b	#OBF_VALID,d0
	bne	.vn
	bsr	spr_stale_rect
	beq	.vn
	lsr.w	#4,d0
	lsr.w	#4,d2
	lea	RAST_NEED(a6),a0
	bsr	spr_paint
	tst.b	OB_KIND(a2)
	beq	.vn
	lea	RAST_HUD(a6),a0
	bsr	spr_paint
.vn:	lea	OB_SIZE(a2),a2
	dbf	d7,.v
	lea	RAST_COV(a6),a0		; COV: the dirty list ...
	move.l	SV_DIRTY(a6),a2
	move.w	PD_COUNT(a2),d7
	lea	PD_ENTRY(a2),a2
	subq.w	#1,d7
	bmi	.iso
.d:	bsr	spr_pd_rect
	beq	.dn
	lsr.w	#4,d0
	lsr.w	#4,d2
	bsr	spr_paint
.dn:	addq.l	#PDE_SIZE,a2
	dbf	d7,.d
.iso:	move.l	SV_CUR(a6),a5		; ... and the blit rectangles of iso objects
	lea	LH_OBJ(a5),a2
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
.i:	btst	#OBB_ISO,OB_FL(a2)
	beq	.in
	move.w	OB_BW0(a2),d0
	move.w	OB_Y0(a2),d1
	move.w	OB_BW1(a2),d2
	move.w	OB_Y1(a2),d3
	bsr	spr_paint
.in:	lea	OB_SIZE(a2),a2
	dbf	d7,.i
.x:	rts

; spr_paint: OR words [d0, d2) into raster a0 over lines [d1, d3), limited to [ymin, ymax).
spr_paint:
	movem.l	d0-d5/a1,-(sp)
	cmp.w	d2,d0
	bge	.x
	cmp.w	SV_YMIN(a6),d1
	bge	.a
	move.w	SV_YMIN(a6),d1
.a:	cmp.w	SV_YMAX(a6),d3
	ble	.b
	move.w	SV_YMAX(a6),d3
.b:	cmp.w	d1,d3
	ble	.x
	sub.w	d0,d2			; width
	moveq	#-1,d4
	moveq	#32,d5
	sub.w	d2,d5
	lsr.l	d5,d4			; width ones
	lsl.l	d0,d4			; at word d0
	lea	(a0,d1.w*4),a1
	sub.w	d1,d3
	subq.w	#1,d3
.l:	or.l	d4,(a1)+
	dbf	d3,.l
.x:	movem.l	(sp)+,d0-d5/a1
	rts

; ---------------------------------------------------------------- 6 cache
; In draw order, every drawn object: one piece -> tile cache; several -> composed cache, and
; on a miss the tile cache for each piece (decode jobs for tile misses). Then every multi-piece
; object is stamped present (the ring keeps it during the next render).
	cnop	0,4
spr_cache:
	clr.w	SV_NDEC(a6)
	clr.l	SV_R_TACC(a6)		; TACC, TMISS
	clr.l	SV_R_OACC(a6)		; OACC, OMISS
	move.l	SV_CUR(a6),a5
	ifd	CEIL
	move.l	d0,-(sp)		; c7b2: a CEIL change empties the composed cache (NOBLIT left its
	move.b	MS_BLK+MS_ECEIL,d0	; entries unblitted; as a big render does, below)
	cmp.b	spr_lceil,d0
	beq.s	.cs
	move.b	d0,spr_lceil
	ifd	r_c1e
	bsr	r_c1e			; C1 S5: the waiting render's chain may draw from the ring: its end first
	dc.w	20
	endc
	bsr	spr_oc_reset
.cs:
	ifd	CEIL_P6			; c9b2 O9: entering OPTIONS (FL_MS = 2) empties the composed cache
	cmp.b	#2,P6_FLMS
	seq	d0
	cmp.b	spr_lp6,d0
	beq.s	.c9e
	move.b	d0,spr_lp6
	beq.s	.c9e			; leaving: nothing
	ifd	r_c1e
	bsr	r_c1e			; C1 S5: as above
	dc.w	20
	endc
	bsr	spr_oc_reset
.c9e:
	endc
	move.l	(sp)+,d0
	endc
	clr.l	SV_BIG(a6)		; BIG, SPILL
	cmp.w	#TC_N,LH_NP(a5)		; more pieces than tile entries: a big render (7 of
	bls	.nbig			;   docs/spr-renderer.md 5.1): the ring is emptied and
	ifd	r_c1e
	bsr	r_c1e			; (C1 S5: the waiting render's chain may draw from the ring: its end first)
	dc.w	20
	endc
	move.w	#1,SV_BIG(a6)		;   serves as spill tile entries, every object is drawn
	addq.l	#1,SV_C_BIG(a6)		;   piece by piece
	bsr	spr_oc_reset
.nbig:	lea	LH_OBJ(a5),a4		; (spr_tile_run, spr_oc_find, spr_oc_insert keep d7, a4, a5)
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.pres
.o:	move.b	OB_FL(a4),d0
	and.b	#OBF_VALID|OBF_DIRTY,d0
	cmp.b	#OBF_VALID|OBF_DIRTY,d0
	bne	.n
	btst	#OBB_REST,OB_FL(a4)
	bne	.tiles
	cmp.w	#1,OB_N(a4)
	bne	.multi
	move.w	OB_P(a4),d6
	moveq	#0,d5
	bsr	spr_tile_run		; d1 = its entry
	mulu.w	#MAP_TE_SIZE,d1
	add.l	#TC_BASE,d1
	move.l	d1,OB_SLOT(a4)
	bra	.n
.multi:	tst.w	SV_BIG(a6)
	bne	.ovf
	addq.w	#1,SV_R_OACC(a6)
	addq.l	#1,SV_C_OACC(a6)
	bsr	spr_oc_find		; d0 = entry or NIL, a2 = the entry
	tst.w	d0
	bmi	.miss
	move.w	d0,OB_ENT(a4)
	move.w	SV_RENDER(a6),OE_PIN(a2)
	move.w	OE_UOFF(a2),d1		; OB_SLOT = the entry's slot
	mulu.w	#OC_UNIT,d1
	add.l	#OC_BASE,d1
	move.l	d1,OB_SLOT(a4)
	bra	.n
.miss:	addq.w	#1,SV_R_OMISS(a6)
	addq.l	#1,SV_C_OMISS(a6)
	bsr	spr_oc_insert		; d0 = entry, or NIL (overflow); a2 = the entry
	tst.w	d0
	bmi	.ovf
	move.w	d0,OB_ENT(a4)
	move.w	OE_UOFF(a2),d1
	mulu.w	#OC_UNIT,d1
	add.l	#OC_BASE,d1
	move.l	d1,OB_SLOT(a4)
	bset	#OBB_COMPOSE,OB_FL(a4)
	bra	.tiles
.ovf:	bset	#OBB_PIECES,OB_FL(a4)
	addq.l	#1,SV_C_OOVF(a6)
.tiles:	move.w	OB_P(a4),d6
	move.w	OB_N(a4),d5
	subq.w	#1,d5
	bsr	spr_tile_run
.n:	lea	OB_SIZE(a4),a4
	dbf	d7,.o
.pres:	lea	LH_OBJ(a5),a4		; present stamps, after all accesses of this render
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
	move.l	SV_OLD(a6),a3		; (dereferenced only for matched objects: an old list)
	move.w	SV_RENDER(a6),d4
.p:	cmp.w	#1,OB_N(a4)
	beq	.pn
	btst	#OBB_REST,OB_FL(a4)
	bne	.pn
	move.w	OB_ENT(a4),d0
	bpl	.ps
	move.w	OB_MATCH(a4),d0		; matched: the old object's entry, if it still holds it
	bmi	.pr
	mulu.w	#OB_SIZE,d0
	move.w	LH_OBJ+OB_ENT(a3,d0.l),d0
	bmi	.pr
	move.w	d0,d1
	mulu.w	#OE_SIZE,d1
	lea	OC_E(a6,d1.l),a2
	move.l	OE_HASH(a2),d1		; spr_oc_same_head inline (this loop calls nothing on
	cmp.l	OB_HASH(a4),d1		;   its common path: static objects of a static screen)
	bne	.pr
	move.w	OE_N(a2),d1
	cmp.w	OB_N(a4),d1
	bne	.pr
	move.b	OE_W(a2),d1
	cmp.b	OB_W(a4),d1
	bne	.pr
	move.b	OE_H(a2),d1
	cmp.b	OB_H(a4),d1
	bne	.pr
	move.b	OE_FL+1(a2),d1
	move.b	OB_FL(a4),d2
	eor.b	d2,d1
	and.b	#OBF_MASKED,d1
	bne	.pr
	move.w	d0,OB_ENT(a4)
	bra	.ps
.pr:	bsr	spr_oc_probe		; hash, count and size (no piece compare needed)
	tst.w	d0
	bmi	.pn
	move.w	d0,OB_ENT(a4)
.ps:	mulu.w	#OE_SIZE,d0
	move.w	d4,OC_E+OE_PRES(a6,d0.l)
.pn:	lea	OB_SIZE(a4),a4
	dbf	d7,.p
.x:	rts

; spr_tile_run: pieces d6 .. d6 + d5 (d5.w = count - 1, >= 0) of the current list (a5): one
; tile-cache access each, in piece order: PE[piece] = its entry; a miss queues a decode job.
; Out d1.w = the entry of the last piece. Trashes d0-d6, a0-a3; keeps d7, a4-a6.
; Tile cache: exact LRU over TC_N entries (m2_cachesim.LRU); the victim is the least recently
; used entry, skipping entries this render used and, with SV_PROT, those the previous render
; used (its chain may still read them). In a big render (SV_BIG) a miss with no victim gets a
; spill entry TC_N + k instead, ring unit k (entry i is at TC_BASE + 160 i in both placements),
; outside the hash and the LRU list; TC_N + OC_CAP >= MAP_PIECE_MAX, so they never run out.
; The hit path (lookup, move to the most recently used end, stamp) stays in registers, with
; no call, no stack traffic and no memory counter per access (m2-design 4.1 code rules;
; docs/spr-renderer.md 8.6). Step 5: the miss path is inline too: it continues from the failed
; lookup (the former spr_tc_get repeated it), takes the victim and counts the misses in the
; upper word of d5 (added once per call). The spill and no-victim cases stay after the rts.
TC_NX		= TC_NEXT-TC_PREV
TC_ST		= TC_STAMP-TC_PREV
	cnop	0,4
spr_tile_run:
	move.l	a4,-(sp)
	ext.l	d5			; upper word: misses of this call
	move.w	d5,d0			; accesses, counted once per call
	addq.w	#1,d0
	add.w	d0,SV_R_TACC(a6)
	ext.l	d0
	add.l	d0,SV_C_TACC(a6)
	lea	LH_PL+2(a5),a4
	lea	(a4,d6.w*4),a4		; a4 = key word of piece d6 (piece longs: 4 bytes each)
	lea	TC_KEY(a6),a0
	lea	TC_HNEXT(a6),a1
	lea	TC_HEAD(a6),a2
	lea	TC_PREV(a6),a3		; TC_NEXT = a3 + TC_NX, TC_STAMP = a3 + TC_ST
	move.w	SV_RENDER(a6),d4
.p:	move.w	(a4),d0			; key = flip << 15 | tile
	addq.l	#4,a4
	move.w	d0,d3
	lsr.w	#6,d3
	eor.w	d0,d3
	and.w	#TC_HB-1,d3		; bucket
	move.w	(a2,d3.w*2),d1
.h:	bmi.s	.miss
	cmp.w	(a0,d1.w*2),d0
	beq.s	.hit
	move.w	(a1,d1.w*2),d1
	bra.s	.h
.hit:	move.w	(a3,d1.w*2),d2		; p = prev[e]
	move.w	TC_NX(a3,d1.w*2),d3	; n = next[e]
	move.w	d3,TC_NX(a3,d2.w*2)	; next[p] = n
	move.w	d2,(a3,d3.w*2)		; prev[n] = p
	move.w	2*TC_SENT(a3),d2	; last = prev[sentinel]
	move.w	d1,TC_NX(a3,d2.w*2)	; next[last] = e
	move.w	d2,(a3,d1.w*2)		; prev[e] = last
	move.w	#TC_SENT,TC_NX(a3,d1.w*2)	; next[e] = sentinel
	move.w	d1,2*TC_SENT(a3)	; prev[sentinel] = e
	move.w	d4,TC_ST(a3,d1.w*2)	; stamp[e] = this render
.pe:	move.w	d1,PE(a6,d6.w*2)
	addq.w	#1,d6
	dbf	d5,.p
	swap	d5			; the misses
	tst.w	d5
	beq.s	.nm
	add.w	d5,SV_R_TMISS(a6)
	ext.l	d5
	add.l	d5,SV_C_TMISS(a6)
.nm:	move.l	(sp)+,a4
	rts
.miss:	cmp.w	#2,SV_BIG(a6)		; d0 = key, d3 = its bucket; big render without a free
	beq	.none			;   victim: none will appear
	move.w	TC_NX+2*TC_SENT(a3),d1	; LRU-most
.v:	cmp.w	#TC_SENT,d1
	beq	.none
	move.w	TC_ST(a3,d1.w*2),d2
	cmp.w	d4,d2
	beq.s	.skip			; used by this render
	addq.w	#1,d2
	cmp.w	d4,d2
	bne.s	.take
	tst.w	SV_PROT(a6)		; used by the previous render: protected?
	beq.s	.take
.skip:	addq.l	#1,SV_C_TSKIP(a6)
	move.w	TC_NX(a3,d1.w*2),d1
	bra.s	.v
.take:	move.w	(a0,d1.w*2),d2		; unlink the victim from its hash chain
	cmp.w	#$ffff,d2
	beq.s	.ins			; (a free entry)
	move.w	d2,d4
	lsr.w	#6,d4
	eor.w	d2,d4
	and.w	#TC_HB-1,d4		; its bucket (d4 is reloaded below)
	move.w	(a2,d4.w*2),d2
	cmp.w	d1,d2
	beq.s	.uh
.u:	move.w	d2,d4			; d4 = the entry that links to it
	move.w	(a1,d2.w*2),d2
	cmp.w	d1,d2
	bne.s	.u
	move.w	(a1,d1.w*2),(a1,d4.w*2)
	bra.s	.ud
.uh:	move.w	(a1,d1.w*2),(a2,d4.w*2)
.ud:	move.w	SV_RENDER(a6),d4
.ins:	move.w	d0,(a0,d1.w*2)		; the key, at the head of its chain
	move.w	(a2,d3.w*2),(a1,d1.w*2)
	move.w	d1,(a2,d3.w*2)
	add.l	#$10000,d5		; a miss
	ifd	M7O_FLIP
	eor.w	#$200,d3		; C5: is the twin (the other x flip: key ^ $8000, bucket ^ $200)
	bchg	#15,d0			;   cached? The victim is out of the hash, the LRU order untouched
	move.w	(a2,d3.w*2),d2
	bmi.s	.nt
.tl:	cmp.w	(a0,d2.w*2),d0
	beq.s	.tw
	move.w	(a1,d2.w*2),d2
	bpl.s	.tl
.nt:	bchg	#15,d0
	endc
	move.w	SV_NDEC(a6),d2		; its decode job
	move.w	d1,DECJ(a6,d2.w*4)
	move.w	d0,DECJ+2(a6,d2.w*4)
	addq.w	#1,SV_NDEC(a6)
	bra	.hit			; the most recently used end, the stamp
	ifd	M7O_FLIP
.tw:	move.w	SV_NDEC(a6),d3		; a flip job (entry | $8000, the twin's entry): the twin was decoded
	move.w	d2,DECJ+2(a6,d3.w*4)	;   by an earlier render or is an earlier job; a later miss that
	move.w	d1,d2			;   takes it queues a later job (jobs run in order)
	bset	#15,d2
	move.w	d2,DECJ(a6,d3.w*4)
	addq.w	#1,SV_NDEC(a6)
	bra	.hit
	endc
.none:	tst.w	SV_BIG(a6)		; no victim left
	beq.s	.terr
	move.w	#2,SV_BIG(a6)
	move.w	SV_SPILL(a6),d1
	cmp.w	#OC_CAP,d1
	bhs.s	.terr
	addq.w	#1,SV_SPILL(a6)		; spill entry
	add.w	#TC_N,d1
	add.l	#$10000,d5
	move.w	SV_NDEC(a6),d2
	move.w	d1,DECJ(a6,d2.w*4)
	move.w	d0,DECJ+2(a6,d2.w*4)
	addq.w	#1,SV_NDEC(a6)
	bra	.pe
.terr:
	ifd	r_c1e
	bsr	r_c1e			; C1 S5: the LRU-most may be the waiting render's, its chain's: that end first
	dc.w	20
	endc
	addq.l	#1,SV_C_TERR(a6)	; every entry is recent: take the LRU-most anyway (the
	move.w	TC_NX+2*TC_SENT(a3),d1	;   previous render's: entries are in use order)
	bra	.take

; ---------------------------------------------------------------- composed cache (ring)
; spr_oc_find: object a4 (list a5): d0.w = its verified entry, NIL if none; a2 = the entry.
; Candidates share the hash, count, size and kind; their stored pieces are compared in order
; inline, as a set out of line (spr_oc_vset). Step 5: no call, no stack and no multiply on the
; common path. Trashes d1-d3, a0-a2 (spr_cache and spr_prefetch keep nothing there).
	cnop	0,4
spr_oc_find:
	move.l	OB_HASH(a4),d1		; d1 = hash; bucket as spr_oc_bucket
	move.l	d1,d3
	swap	d3
	eor.w	d1,d3
	move.w	d3,d0
	lsr.w	#7,d0
	eor.w	d0,d3
	and.w	#OC_HB-1,d3
	move.w	OC_HEAD(a6,d3.w*2),d0
	bmi.s	.x
.c:	move.w	d0,d2			; a2 = entry d0 (OE_SIZE = 24 = 3 x 8)
	add.w	d2,d2
	add.w	d0,d2
	lea	OC_E(a6,d2.w*8),a2
	cmp.l	OE_HASH(a2),d1		; spr_oc_same_head inline
	bne.s	.n
	move.w	OE_N(a2),d2
	cmp.w	OB_N(a4),d2
	bne.s	.n
	move.b	OE_W(a2),d2
	cmp.b	OB_W(a4),d2
	bne.s	.n
	move.b	OE_H(a2),d2
	cmp.b	OB_H(a4),d2
	bne.s	.n
	move.b	OE_FL+1(a2),d2
	move.b	OB_FL(a4),d3
	eor.b	d3,d2
	btst	#OBB_MASKED,d2
	bne.s	.n
	moveq	#0,d2			; the stored pieces, in order
	move.w	OE_UOFF(a2),d2
	lsl.l	#4,d2
	lea	OC_VER(a6,d2.l),a0
	move.w	OB_P(a4),d2
	lea	LH_PL(a5,d2.w*4),a1
	move.w	OB_N(a4),d2
	subq.w	#1,d2
.v:	cmpm.l	(a0)+,(a1)+
	dbne	d2,.v
	beq.s	.x
	bsr	spr_oc_vset		; as a set (grid objects): Z set if the same
	beq.s	.x
	addq.l	#1,SV_C_VFAIL(a6)
.n:	move.w	OE_HNEXT(a2),d0
	bpl.s	.c
.x:	rts

; spr_oc_vset: entry a2 and object a4 (list a5), whose pieces differ in order: Z set if they
; are the same as a set (spr_cmp_pl; masked strips: never). Keeps d0-d1 and a2.
spr_oc_vset:
	movem.l	d0-d1,-(sp)
	moveq	#0,d0
	move.w	OE_UOFF(a2),d0
	lsl.l	#4,d0
	lea	OC_VER(a6,d0.l),a0
	move.w	OB_P(a4),d0
	lea	LH_PL(a5,d0.w*4),a1
	move.w	OB_N(a4),d1
	move.b	OB_FL(a4),d3
	bsr	spr_cmp_pl
	tst.w	d0
	movem.l	(sp)+,d0-d1		; (movem keeps the condition codes)
	rts

; spr_oc_probe: as spr_oc_find without the piece compare (present stamps only).
spr_oc_probe:
	movem.l	d1-d3/a0-a2,-(sp)
	bsr	spr_oc_bucket
	lea	OC_HEAD(a6),a0
	move.w	(a0,d1.w*2),d0
.c:	bmi	.x
	move.w	d0,d2
	mulu.w	#OE_SIZE,d2
	lea	OC_E(a6,d2.l),a2
	bsr	spr_oc_same_head
	beq	.x
	move.w	OE_HNEXT(a2),d0
	bra	.c
.x:	movem.l	(sp)+,d1-d3/a0-a2
	rts

spr_oc_bucket:				; d1.w = bucket of object a4 (d2 preserved)
	move.l	d2,-(sp)
	move.l	OB_HASH(a4),d1
	move.l	d1,d2
	swap	d2
	eor.w	d2,d1
	move.w	d1,d2
	lsr.w	#7,d2
	eor.w	d2,d1
	and.w	#OC_HB-1,d1
	move.l	(sp)+,d2
	rts

spr_oc_same_head:			; Z set if entry a2 has object a4's hash, count, size, kind
	movem.l	d1-d2,-(sp)
	move.l	OE_HASH(a2),d1
	cmp.l	OB_HASH(a4),d1
	bne	.x
	move.w	OE_N(a2),d1
	cmp.w	OB_N(a4),d1
	bne	.x
	move.b	OE_W(a2),d1
	cmp.b	OB_W(a4),d1
	bne	.x
	move.b	OE_H(a2),d1
	cmp.b	OB_H(a4),d1
	bne	.x
	move.b	OE_FL+1(a2),d1
	move.b	OB_FL(a4),d2
	eor.b	d2,d1
	and.b	#OBF_MASKED,d1
.x:	movem.l	(sp)+,d1-d2		; (movem keeps the condition codes)
	rts

; spr_oc_insert: object a4 (list a5) missed. Allocates W x H units at the ring head
; (m2_cachesim.Ring.get): wraps when it does not fit before the end; entries in the way are
; evicted unless pinned (used by this render) or kept (present in the previous render), in
; which case the head skips past them; too many skips = overflow. Out d0.w = entry or NIL,
; a2 = the entry. Trashes d1-d6, a0-a3; keeps d7 (spr_cache's count), a4-a6. Step 5: no stack
; use, no multiply per entry (SPR_OEA), the eviction (the former spr_oc_remove) inline.
	cnop	0,4
spr_oc_insert:
	moveq	#0,d6
	move.b	OB_W(a4),d6
	moveq	#0,d0
	move.b	OB_H(a4),d0
	mulu.w	d0,d6			; d6 = units
	cmp.w	#OC_CAP,d6
	bhi	.ovf
	move.w	d6,d0
	lsl.w	#2,d0			; verification room: 4 pieces per unit
	cmp.w	OB_N(a4),d0
	blo	.ovf
	move.w	SV_RN(a6),d5
	lsl.w	#2,d5
	addq.w	#4,d5			; d5 = skips allowed
	move.w	SV_RENDER(a6),d4	; pinned stamp
	move.w	d4,d3
	subq.w	#1,d3
	movea.w	d3,a3			; kept stamp (cmpa.w: both sides sign-extended)
	move.w	SV_RHEAD(a6),d1		; d1 = head
	move.w	SV_RCUR(a6),d2		; d2 = cursor
.loop:	move.w	d1,d0
	add.w	d6,d0
	cmp.w	#OC_CAP,d0
	bls.s	.nw
	moveq	#0,d1			; wrap
	move.w	OC_E+OC_SENT*OE_SIZE+OE_NEXT(a6),d2
	move.w	d6,d0
.nw:	move.w	d2,d3			; d0 = end; scan the entries that start before it
.s:	cmp.w	#OC_SENT,d3
	beq.s	.free
	SPR_OEA	d3,a1,0
	cmp.w	OE_UOFF(a1),d0
	bls.s	.free
	cmp.w	OE_PIN(a1),d4
	beq.s	.blk
	cmpa.w	OE_PRES(a1),a3
	beq.s	.blk
	move.w	OE_NEXT(a1),d3
	bra.s	.s
.blk:	move.w	OE_UOFF(a1),d1
	add.w	OE_UNITS(a1),d1		; head = end of the blocking entry
	move.w	OE_NEXT(a1),d2
	subq.w	#1,d5
	bpl.s	.loop
	move.w	d1,SV_RHEAD(a6)		; overflow: the head stays at the last skip (as
	move.w	d2,SV_RCUR(a6)		;   m2_cachesim.Ring.get), the cursor with it
	bra	.ovf
.free:	move.w	d2,d3			; evict the entries from the cursor that start before d0
.ev:	cmp.w	#OC_SENT,d3
	beq	.new
	SPR_OEA	d3,a1,0
	cmp.w	OE_UOFF(a1),d0
	bls.s	.new
	move.w	OE_PREV(a1),d2		; entry d3 (a1) out of the address list
	move.w	OE_NEXT(a1),d5
	movea.w	d5,a3			; (the next one to look at)
	SPR_OEA	d2,a0,OE_NEXT
	move.w	d5,(a0)
	SPR_OEA	d5,a0,OE_PREV
	move.w	d2,(a0)
	move.l	OE_HASH(a1),d2		; out of its hash chain (bucket as spr_oc_bucket)
	move.l	d2,d5
	swap	d5
	eor.w	d5,d2
	move.w	d2,d5
	lsr.w	#7,d5
	eor.w	d5,d2
	and.w	#OC_HB-1,d2
	lea	OC_HEAD(a6,d2.w*2),a0	; a0 = the link that points to it
.u:	move.w	(a0),d2
	bmi.s	.f
	cmp.w	d3,d2
	beq.s	.uf
	SPR_OEA	d2,a0,OE_HNEXT
	bra.s	.u
.uf:	move.w	OE_HNEXT(a1),(a0)
.f:	move.w	SV_EFREE(a6),OE_HNEXT(a1)	; onto the free list
	move.w	d3,SV_EFREE(a6)
	subq.w	#1,SV_RN(a6)
	move.w	a3,d3
	bra	.ev
.new:	move.w	SV_EFREE(a6),d2		; d3 = successor (or the sentinel): insert before it
	bmi	.ovf
	SPR_OEA	d2,a2,0
	move.w	OE_HNEXT(a2),SV_EFREE(a6)
	move.w	d1,OE_UOFF(a2)
	move.w	d6,OE_UNITS(a2)
	move.l	OB_HASH(a4),OE_HASH(a2)
	move.w	OB_N(a4),OE_N(a2)
	move.b	OB_W(a4),OE_W(a2)
	move.b	OB_H(a4),OE_H(a2)
	moveq	#OBF_MASKED,d0
	and.b	OB_FL(a4),d0
	move.w	d0,OE_FL(a2)
	move.w	d4,OE_PIN(a2)
	clr.w	OE_PRES(a2)
	add.w	d6,d1
	move.w	d1,SV_RHEAD(a6)		; head = end of the new entry
	move.w	d3,SV_RCUR(a6)
	SPR_OEA	d3,a1,0			; address list: between prev(successor) and successor
	move.w	OE_PREV(a1),d0
	move.w	d0,OE_PREV(a2)
	move.w	d3,OE_NEXT(a2)
	move.w	d2,OE_PREV(a1)
	SPR_OEA	d0,a0,OE_NEXT
	move.w	d2,(a0)
	move.l	OB_HASH(a4),d0		; hash chain (bucket as spr_oc_bucket)
	move.l	d0,d1
	swap	d1
	eor.w	d1,d0
	move.w	d0,d1
	lsr.w	#7,d1
	eor.w	d1,d0
	and.w	#OC_HB-1,d0
	lea	OC_HEAD(a6,d0.w*2),a0
	move.w	(a0),OE_HNEXT(a2)
	move.w	d2,(a0)
	addq.w	#1,SV_RN(a6)
	moveq	#0,d0			; verification pieces
	move.w	OE_UOFF(a2),d0
	lsl.l	#4,d0
	lea	OC_VER(a6,d0.l),a0
	move.w	OB_P(a4),d0
	lea	LH_PL(a5,d0.w*4),a1
	move.w	OB_N(a4),d0
	subq.w	#1,d0
.cp:	move.l	(a1)+,(a0)+
	dbf	d0,.cp
	move.w	d2,d0
	rts
.ovf:	moveq	#NIL,d0
	rts

; ---------------------------------------------------------------- 7 decode
	cnop	0,4
spr_decode:
	move.w	SV_NDEC(a6),d7
	subq.w	#1,d7
	bmi	.x
	lea	DECJ(a6),a2
	ifd	M7O_DECJ
	tst.w	SV_PFN(a6)		; C6a: no staged tile (spr_prefetch has no caller): the whole
	bne.s	.j			; batch in one call; without a store the loop below counts the
	bsr	gfx_decjobs		; misses
	beq	.x
	endc
.j:	moveq	#0,d0
	move.w	(a2)+,d0		; entry
	ifd	M7O_FLIP
	bmi	.tw			; C5: a flip job
	endc
	mulu.w	#MAP_TE_SIZE,d0
	add.l	#TC_BASE,d0
	move.l	d0,a0
	move.w	(a2)+,d0		; key
	move.w	SV_PFN(a6),d1		; staged by spr_prefetch?
	beq	.dec
	lea	PF_KEY(a6),a1
	subq.w	#1,d1
.s:	cmp.w	(a1)+,d0
	dbeq	d1,.s
	bne	.dec
	sub.l	a6,a1			; slot = (a1 - PF_KEY - 2) / 2
	sub.l	#PF_KEY+2,a1
	move.w	a1,d1
	mulu.w	#MAP_TE_SIZE/2,d1
	lea	PF_BUF(a6,d1.l),a1
	moveq	#MAP_TE_SIZE/4-1,d1
.cp:	move.l	(a1)+,(a0)+
	dbf	d1,.cp
	addq.l	#1,SV_C_PFUSE(a6)
	dbf	d7,.j
	bra	.x
.dec:	moveq	#GFX_SET_SPR,d1
	bclr	#15,d0
	beq	.nf
	moveq	#GFX_SET_SPR|GFX_FLIPX,d1
.nf:	bsr	gfx_decode
	dbf	d7,.j
.x:	clr.w	SV_PFN(a6)		; the staging is used once
	rts
	ifd	M7O_FLIP
.tw:	bclr	#15,d0			; C5, a flip job in the job-by-job loop (staged tiles, no store,
	mulu.w	#MAP_TE_SIZE,d0		;   or M7O_DECJ off): (entry | $8000, the twin's entry)
	add.l	#TC_BASE,d0
	move.l	d0,a1			; a1 = the entry to build
	moveq	#0,d0
	move.w	(a2)+,d0
	mulu.w	#MAP_TE_SIZE,d0
	add.l	#TC_BASE,d0
	move.l	d0,a0			; a0 = the twin's entry
	movem.l	d2-d4/d6-d7,-(sp)
	bsr	gfx_fliprows
	movem.l	(sp)+,d2-d4/d6-d7
	dbf	d7,.j
	bra	.x
	endc

; ---------------------------------------------------------------- 8 CPU composition
; Composed-cache misses: grid objects get the mask rows of their empty cells cleared (the
; pieces are copied by bq_compose in group 2); masked HUD strips are composed here entirely.
	cnop	0,4
spr_mcompose:
	clr.w	SV_R_NCOMP(a6)
	move.l	SV_CUR(a6),a5
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
.o:	btst	#OBB_COMPOSE,OB_FL(a4)
	beq	.n
	btst	#OBB_MASKED,OB_FL(a4)
	bne	.m
	bsr	spr_holes
	bra	.n
.m:	bsr	spr_strip
.n:	lea	OB_SIZE(a4),a4
	dbf	d7,.o
.x:	rts

; spr_holes: object a4 (grid, slot OB_SLOT, W x H units): clear the mask rows of every cell no
; piece covers.
spr_holes:
	movem.l	d0-d7/a0-a2,-(sp)
	moveq	#0,d5
	move.b	OB_W(a4),d5		; W
	moveq	#0,d4
	move.b	OB_H(a4),d4		; H
	moveq	#0,d2			; occupancy: bit cy * 8 + cx of d2:d3 (64 bits)
	moveq	#0,d3
	lea	LH_PL(a5),a0
	move.w	OB_P(a4),d0
	lea	(a0,d0.w*4),a0
	move.w	OB_N(a4),d6
	subq.w	#1,d6
.p:	move.l	(a0)+,d0
	swap	d0
	moveq	#0,d1
	move.b	d0,d1			; dx
	lsr.w	#4,d1
	lsr.w	#8,d0			; dy
	lsr.w	#4,d0
	lsl.w	#3,d0
	add.w	d0,d1
	cmp.w	#32,d1
	bhs	.hi
	bset	d1,d3
	bra	.pn
.hi:	bset	d1,d2			; (bit numbers modulo 32)
.pn:	dbf	d6,.p
	move.l	OB_SLOT(a4),a1
	move.w	d5,d0
	mulu.w	#10,d0
	move.l	d0,a2			; a2 = line stride 10 W
	moveq	#0,d6			; cy
.cy:	cmp.w	d4,d6
	bhs	.x
	moveq	#0,d7			; cx
.cx:	cmp.w	d5,d7
	bhs	.ny
	move.w	d6,d1
	lsl.w	#3,d1
	add.w	d7,d1
	cmp.w	#32,d1
	bhs	.th
	btst	d1,d3
	bra	.tt
.th:	btst	d1,d2
.tt:	bne	.nx
	move.w	d6,d0			; clear the 16 mask words of cell (cx, cy)
	lsl.w	#4,d0
	mulu.w	d5,d0
	mulu.w	#10,d0			; 10 W x 16 cy
	move.w	d5,d1
	lsl.w	#3,d1			; mask row at 8 W
	add.l	d1,d0
	add.w	d7,d0
	add.w	d7,d0
	lea	(a1,d0.l),a0
	moveq	#16-1,d1
.cl:	clr.w	(a0)
	add.l	a2,a0
	dbf	d1,.cl
.nx:	addq.w	#1,d7
	bra	.cx
.ny:	addq.w	#1,d6
	bra	.cy
.x:	movem.l	(sp)+,d0-d7/a0-a2
	rts

; spr_strip: object a4 (masked strip): clear the slot's mask rows, then "over" every piece in
; order: planes = (planes & ~m) | piece, mask |= m, shifted right by dx & 15.
spr_strip:
	movem.l	d0-d7/a0-a3,-(sp)
	move.l	OB_SLOT(a4),a1
	moveq	#0,d5
	move.b	OB_W(a4),d5		; W
	move.w	d5,d6
	mulu.w	#10,d6			; d6 = line stride
	moveq	#0,d4
	move.b	OB_H(a4),d4
	lsl.w	#4,d4			; lines
	move.w	d5,d0
	lsl.w	#3,d0
	lea	(a1,d0.w),a0		; mask row of line 0
	subq.w	#1,d4
.cl:	move.l	a0,a2
	move.w	d5,d0
	subq.w	#1,d0
.cw:	clr.w	(a2)+
	dbf	d0,.cw
	add.w	d6,a0
	dbf	d4,.cl
	lea	LH_PL(a5),a3
	move.w	OB_P(a4),d0
	lea	(a3,d0.w*4),a3		; a3 = piece longs
	lea	PE(a6),a2
	lea	(a2,d0.w*2),a2		; a2 = tile entries
	move.w	OB_N(a4),d7
	subq.w	#1,d7
.pc:	move.l	(a3)+,d0
	moveq	#0,d1
	move.w	(a2)+,d1
	mulu.w	#MAP_TE_SIZE,d1
	add.l	#TC_BASE,d1
	move.l	d1,a0			; a0 = tile entry
	swap	d0
	moveq	#0,d1
	move.b	d0,d1			; dx
	lsr.w	#8,d0			; dy
	mulu.w	d6,d0
	move.l	a1,d2
	add.l	d0,d2
	move.w	d1,d0
	lsr.w	#4,d0
	add.w	d0,d0
	ext.l	d0
	add.l	d0,d2			; + 2 (dx >> 4)
	and.w	#15,d1			; shift
	movem.l	d5-d7/a1-a3,-(sp)
	move.l	d2,a1
	bsr	spr_strip_piece
	movem.l	(sp)+,d5-d7/a1-a3
	addq.w	#1,SV_R_NCOMP(a6)
	dbf	d7,.pc
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; spr_strip_piece: a0 = tile entry, a1 = destination (row 0 of the piece's first line), d1 =
; shift, d5 = W (row stride 2 W), d6 = line stride. Trashes d0-d4, d7, a0, a1, a3.
	cnop	0,4
spr_strip_piece:
	move.w	d5,d3
	add.w	d3,d3			; row stride
	moveq	#16-1,d7
	tst.w	d1
	bne	.sh
.l0:	move.l	a1,a3			; shift 0: word operations
	move.w	8(a0),d4		; mask
	move.w	d4,d2
	not.w	d2
	moveq	#4-1,d0
.r0:	and.w	d2,(a3)
	move.w	(a0)+,d1
	or.w	d1,(a3)
	add.w	d3,a3
	dbf	d0,.r0
	or.w	d4,(a3)
	addq.l	#2,a0
	add.w	d6,a1
	dbf	d7,.l0
	rts
.sh:	moveq	#16,d2
	sub.w	d1,d2			; 16 - shift
.l1:	move.l	a1,a3
	moveq	#0,d4
	move.w	8(a0),d4
	lsl.l	d2,d4			; mask over two words
	moveq	#4-1,d0
.r1:	moveq	#0,d1
	move.w	(a0)+,d1
	lsl.l	d2,d1
	not.l	d4
	and.l	d4,(a3)
	not.l	d4
	or.l	d1,(a3)
	add.w	d3,a3
	dbf	d0,.r1
	or.l	d4,(a3)
	addq.l	#2,a0
	add.w	d6,a1
	dbf	d7,.l1
	rts

; ---------------------------------------------------------------- 9 emit groups 2 and 3
; Group 2: one bq_compose per piece of every grid object composed in this render.
	cnop	0,4
spr_emit_comp:
	move.l	SV_CUR(a6),a5
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
	lea	-8*SPR_CMP_N(sp),sp	; the list of one bq_composen call
.o:	move.b	OB_FL(a4),d0
	and.b	#OBF_COMPOSE|OBF_MASKED,d0
	cmp.b	#OBF_COMPOSE,d0
	bne	.n
	moveq	#0,d5
	move.b	OB_W(a4),d5
	move.w	d5,d4
	mulu.w	#10,d4			; line stride
	lea	LH_PL(a5),a2
	move.w	OB_P(a4),d0
	lea	(a2,d0.w*4),a2
	lea	PE(a6),a3
	lea	(a3,d0.w*2),a3
	move.l	OB_SLOT(a4),d3
	move.w	OB_N(a4),d6		; pieces left
	beq	.n
	add.w	d6,SV_R_NCOMP(a6)
.c:	move.l	sp,a0
	moveq	#SPR_CMP_N,d2
	cmp.w	d2,d6
	bhs.s	.c1
	move.w	d6,d2
.c1:	sub.w	d2,d6
	subq.w	#1,d2
.p:	moveq	#0,d0
	move.w	(a3)+,d0
	mulu.w	#MAP_TE_SIZE,d0
	add.l	#TC_BASE,d0
	move.l	d0,(a0)+		; tile entry
	move.l	(a2)+,d0
	swap	d0
	moveq	#0,d1
	move.b	d0,d1			; dx (multiple of 16)
	lsr.w	#3,d1			; 2 (dx >> 4)
	lsr.w	#8,d0			; dy
	mulu.w	d4,d0
	add.l	d1,d0
	add.l	d3,d0
	move.l	d0,(a0)+		; slot destination
	dbf	d2,.p
	move.l	a0,d1
	sub.l	sp,d1
	lsr.w	#3,d1			; pieces of this call
	move.l	sp,a0
	move.w	d5,d0
	bsr	bq_composen
	tst.w	d6
	bne.s	.c
.n:	lea	OB_SIZE(a4),a4
	dbf	d7,.o
	lea	8*SPR_CMP_N(sp),sp
.x:	rts

; Group 3: restores. A full repaint that pf did not rebuild restores the whole window;
; otherwise NEED & ~COV, as rectangles: runs of lines with the same word mask, then runs of
; words inside the mask.
	cnop	0,4
spr_emit_rest:
	clr.w	SV_R_NBLIT(a6)
	tst.w	SV_FREST(a6)
	beq	.part
	addq.l	#1,SV_C_FREST(a6)
	moveq	#0,d3
	move.w	SV_BVY(a6),d3
	mulu.w	#MAP_BM_LINE,d3
	move.l	SV_C0(a6),d0
	add.l	d0,d0
	add.l	d0,d3
	move.l	SV_CBASE(a6),a0
	add.l	d3,a0
	move.l	SV_BASE(a6),a1
	add.l	d3,a1
	move.w	SV_NWC(a6),d0
	move.w	#WIN_H,d1
	bsr	bq_copy8
	addq.w	#1,SV_R_NBLIT(a6)
	rts
.part:	move.w	SV_YMIN(a6),d6		; y
	move.w	SV_YMAX(a6),d5
	cmp.w	d6,d5
	ble	.x
	lea	RAST_NEED(a6),a2
	lea	RAST_COV(a6),a3
	lea	-12*SPR_RL_N(sp),sp	; the rectangle list of one bq_copy8n call
	move.l	sp,a4
.y:	cmp.w	d5,d6
	bge	.fl
	move.l	(a2,d6.w*4),d0
	move.l	(a3,d6.w*4),d1
	not.l	d1
	and.l	d1,d0			; mask of line y
	bne.s	.run
	addq.w	#1,d6
	bra.s	.y
.run:	move.w	d6,d4			; first line
.r:	addq.w	#1,d6
	cmp.w	d5,d6
	bge.s	.re
	move.l	(a2,d6.w*4),d1
	move.l	(a3,d6.w*4),d2
	not.l	d2
	and.l	d2,d1
	cmp.l	d0,d1
	beq.s	.r
.re:	move.w	d6,d7			; lines [d4, d6) with mask d0: one rectangle per run of words
	sub.w	d4,d7
	moveq	#0,d3
	move.w	d4,d3
	add.w	SV_BVY(a6),d3
	mulu.w	#MAP_BM_LINE,d3
	move.l	SV_C0(a6),d1
	add.l	d1,d1
	add.l	d1,d3			; offset of window word 0 on the first line
.w:	move.l	d0,d1
	neg.l	d1
	and.l	d0,d1			; the lowest set bit: the run's first word
	bfffo	d1{0:32},d2		; d2 = 31 - first word
	add.l	d0,d1			; the carry clears the run and sets the bit after it
	and.l	d1,d0			; d0 = the mask without this run
	eor.l	d0,d1			; d1 = the bit after the run (0: the run ends at word 31)
	bfffo	d1{0:32},d4		; d4 = 31 - (last word + 1)
	bne.s	.w1
	moveq	#-1,d4
.w1:	neg.w	d4
	add.w	d2,d4			; d4 = words
	moveq	#31,d1
	sub.w	d2,d1			; d1 = first word
	add.l	d1,d1
	add.l	d3,d1			; offset
	move.l	SV_CBASE(a6),a0
	add.l	d1,a0
	move.l	a0,(a4)+		; source: the clean background
	move.l	SV_BASE(a6),a0
	add.l	d1,a0
	move.l	a0,(a4)+		; destination
	move.w	d4,(a4)+		; words
	move.w	d7,(a4)+		; lines
	addq.w	#1,SV_R_NBLIT(a6)
	lea	12*SPR_RL_N(sp),a0
	cmp.l	a0,a4
	blo.s	.w2
	bsr	spr_rest_fl		; the list is full
.w2:	tst.l	d0
	bne.s	.w
	bra	.y
.fl:	cmp.l	sp,a4			; an empty list (0, 8, 16 ... rectangles): no call
	beq.s	.fe
	bsr	spr_rest_fl
.fe:	lea	12*SPR_RL_N(sp),sp
.x:	rts

; spr_rest_fl: a4 = the end of the rectangle list that starts at the caller's sp: its blocks
; (bq_copy8n); a4 = the list's start again. Keeps the other registers.
spr_rest_fl:
	movem.l	a0-a1,-(sp)
	lea	12(sp),a0		; the caller's sp
	move.l	a4,a1
	move.l	a0,a4
	bsr	bq_copy8n
	movem.l	(sp)+,a0-a1
	rts

; ================================================================ spr_emit
; a0 = r_snap, a1 = target view: group 5, the drawn objects in draw order. Then the render's
; list becomes the target buffer's list.
spr_emit:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	SPR_DATA,a6
	SPR_T0
	clr.l	SV_R_WDRAW(a6)
	clr.l	SV_R_HDRAW(a6)
	clr.l	SV_T_HUD(a6)
	ifne	SPR_L1
	clr.b	SV_L1ON(a6)
	endc
	ifeq	SPR_TRACE-2
	clr.w	SV_R_NOBJC(a6)
	endc
	tst.w	SV_NODRAW(a6)
	bne	.nd
	move.l	SV_CUR(a6),a5
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.nd
	lea	-SPR_BOL_N*BO_SIZE(sp),sp	; the object list (spr_draw fills it, spr_bo_flush writes it)
	move.l	sp,SV_BO(a6)
	move.l	sp,SV_BO+4(a6)
	lea	SPR_BOL_N*BO_SIZE(sp),a0
	move.l	a0,SV_BO+8(a6)
	ifne	SPR_TIMING
	moveq	#0,d5			; $ff inside a stretch of HUD strips
	endc
.o:	move.b	OB_FL(a4),d0
	and.b	#OBF_VALID|OBF_DIRTY,d0
	cmp.b	#OBF_VALID|OBF_DIRTY,d0
	bne	.n
	ifne	SPR_TIMING
	tst.b	OB_KIND(a4)
	sne	d0
	cmp.b	d5,d0
	beq.s	.nh			; neither the first HUD strip of a stretch nor the first object after one
	bsr	spr_bo_flush		; the objects listed so far belong to the other kind
	not.b	d5
	bsr	spr_now
	tst.b	d5
	bne.s	.hs
	sub.l	d6,d0			; a HUD stretch ended
	add.l	d0,SV_T_HUD(a6)
	add.l	d0,SV_T_HUD+4(a6)
	bra.s	.nh
.hs:	move.l	d0,d6			; a HUD stretch starts: time its draws
.nh:
	endc
	ifne	SPR_L1
	moveq	#0,d0
	move.b	OB_L1(a4),d0		; a clipped draw: spr_draw clips to its region
	beq.s	.l1n
	move.l	L1RG-4(a6,d0.w*4),SV_L1A(a6)
	st	SV_L1ON(a6)
.l1n:
	endc
	move.b	OB_FL(a4),d0
	and.b	#OBF_PIECES|OBF_REST,d0
	bne	.pc
	move.w	OB_U(a4),d0
	move.w	OB_Y(a4),d1
	moveq	#0,d2
	move.b	OB_W(a4),d2
	move.w	OB_HPX(a4),d3
	move.l	OB_SLOT(a4),a0
	moveq	#0,d4
	move.b	OB_PAL(a4),d4
	lsl.w	#8,d4
	btst	#OBB_ISO,OB_FL(a4)
	beq	.c
	addq.w	#1,d4			; C = clean
.c:	bsr	spr_draw
	bra	.dn
.pc:	bsr	spr_draw_pieces
.dn:
	ifne	SPR_L1
	clr.b	SV_L1ON(a6)
	endc
.n:	lea	OB_SIZE(a4),a4
	dbf	d7,.o
	bsr	spr_bo_flush
	ifne	SPR_TIMING
	tst.b	d5
	beq.s	.he
	bsr	spr_now
	sub.l	d6,d0			; the list ended inside a HUD stretch
	add.l	d0,SV_T_HUD(a6)
	add.l	d0,SV_T_HUD+4(a6)
.he:
	endc
	lea	SPR_BOL_N*BO_SIZE(sp),sp
.nd:	SPR_T	SV_T_EM5
	move.l	SV_VIEW(a6),a1		; lists: the render's list now belongs to the buffer
	moveq	#1,d0
	and.w	BV_ID(a1),d0
	add.w	d0,d0
	move.w	SV_BL(a6,d0.w),d1
	move.w	SV_SCR(a6),SV_BL(a6,d0.w)
	tst.w	d1
	bpl	.s
	moveq	#0,d1			; no list before: the scratch is the one neither holds
.f:	cmp.w	SV_BL(a6),d1
	beq	.fn
	cmp.w	SV_BL+2(a6),d1
	bne	.s
.fn:	addq.w	#1,d1
	bra	.f
.s:	move.w	d1,SV_SCR(a6)
	ifne	SPR_TRACE
	bsr	spr_trace
	endc
	move.l	SV_LOG(a6),d0
	beq	.x
	move.l	d0,a0
	move.l	SV_R_WDRAW(a6),d0
	lsl.l	#3,d0			; plane-words
	move.l	d0,RL_WDRAW(a0)
	move.l	SV_R_HDRAW(a6),d0
	lsl.l	#3,d0
	move.l	d0,RL_HDRAW(a0)
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts

	ifeq	SPR_TRACE-2
; spr_trace (SPR_TRACE = 2, the in-game diagnostic): one 128-byte record per render.
;   0 l tag, 4 l snapshot index; timings (CCK; with SPR_EXCL without nested VERTB handlers):
;   8 snap, 12 group, 16 match, 20 dirty, 24 iso, 28 raster, 32 cache, 36 decode, 40 CPU
;   compose, 44 composition blocks (group 2), 48 groups 2 + 3, 52 group 5, 56 HUD draws (in
;   group 5), 60 spr_snap .. end of spr_emit (pf calls included), 64 VERTB-handler CCK inside
;   that interval (ST_HAL_SUM), 68 l phases during which a tick ended (SV_TYM); 72 l restored
;   words, 76 l world draw words, 80 l HUD draw words; w at 84: pieces, objects, drawn, iso,
;   HUD drawn, tile accesses, tile misses, composed accesses, composed misses, pieces composed,
;   restore blits, bq_object calls, snapshot source, snapshot flags, full repaint, the low
;   word of BV_WX (the window's world X: a render whose value differs from the one of the
;   last render into the same buffer scrolls); 116 l HUD
;   restored words, 120 l SN_FRAME, 124 w timestamps that found the blitter busy, 126 w beam
;   line at the start of the cache pass.
spr_trace:
	movem.l	d0/a0-a1,-(sp)
	lea	SPR_TRACE_BASE,a1
	move.l	(a1),d0
	addq.l	#1,(a1)+
	and.l	#SPR_TRACE_N-1,d0
	lsl.l	#7,d0
	add.l	d0,a1
	move.l	SV_SNAP(a6),a0
	move.l	SN_TAG(a0),(a1)+
	move.l	SN_INDEX(a0),(a1)+
	move.l	SV_T_SNAP(a6),(a1)+
	move.l	SV_T_GROUP(a6),(a1)+
	move.l	SV_T_MATCH(a6),(a1)+
	move.l	SV_T_DIRTY(a6),(a1)+
	move.l	SV_T_ISO(a6),(a1)+
	move.l	SV_T_RAST(a6),(a1)+
	move.l	SV_T_CACHE(a6),(a1)+
	move.l	SV_T_DEC(a6),(a1)+
	move.l	SV_T_MCOMP(a6),(a1)+
	move.l	SV_T_EM2(a6),(a1)+
	move.l	SV_T_EM23(a6),(a1)+
	move.l	SV_T_EM5(a6),(a1)+
	move.l	SV_T_HUD(a6),(a1)+
	move.l	SV_TLAST(a6),d0		; = the end of spr_emit (its last SPR_T)
	sub.l	SV_W0(a6),d0
	move.l	d0,(a1)+
	move.l	MAP_STATUS+SPR_ST_HALSUM,d0
	sub.l	SV_H0(a6),d0
	move.l	d0,(a1)+
	move.l	SV_TYM(a6),(a1)+
	move.l	SV_R_REST(a6),(a1)+
	move.l	SV_R_WDRAW(a6),(a1)+
	move.l	SV_R_HDRAW(a6),(a1)+
	move.w	SN_NPIECES(a0),(a1)+
	move.w	SV_R_NOBJ(a6),(a1)+
	move.w	SV_R_DRAWN(a6),(a1)+
	move.w	SV_R_ISO(a6),(a1)+
	move.w	SV_R_HDRAWN(a6),(a1)+
	move.l	SV_R_TACC(a6),(a1)+	; TACC, TMISS
	move.l	SV_R_OACC(a6),(a1)+	; OACC, OMISS
	move.w	SV_R_NCOMP(a6),(a1)+
	move.w	SV_R_NBLIT(a6),(a1)+
	move.w	SV_R_NOBJC(a6),(a1)+
	move.w	SN_SRC(a0),(a1)+
	move.w	SN_FLAGS(a0),(a1)+
	move.w	SV_FULL(a6),(a1)+
	move.l	a0,-(sp)
	move.l	SV_VIEW(a6),a0
	move.w	BV_WX+2(a0),(a1)+
	move.l	(sp)+,a0
	move.l	SV_R_HREST(a6),(a1)+
	move.l	SN_FRAME(a0),(a1)+
	move.w	SV_TBB(a6),(a1)+
	move.w	SV_LCACHE(a6),(a1)+
	movem.l	(sp)+,d0/a0-a1
	rts
	endc

	ifeq	SPR_TRACE-1
; spr_trace: one record per render: l timings snap, group, plan, cache, decode, CPU compose,
; emit 2-3, emit 5; w pieces, objects, drawn, tile accesses, tile misses, composed accesses,
; composed misses, HUD strips drawn.
spr_trace:
	movem.l	d0/a0-a1,-(sp)
	lea	SPR_TRACE_BASE,a1
	move.l	(a1),d0
	addq.l	#1,(a1)+
	and.l	#SPR_TRACE_N-1,d0
	mulu.w	#48,d0
	add.l	d0,a1
	move.l	SV_T_SNAP(a6),(a1)+
	move.l	SV_T_GROUP(a6),(a1)+
	move.l	SV_T_PLAN(a6),(a1)+
	move.l	SV_T_CACHE(a6),(a1)+
	move.l	SV_T_DEC(a6),(a1)+
	move.l	SV_T_MCOMP(a6),(a1)+
	move.l	SV_T_EM23(a6),(a1)+
	move.l	SV_T_EM5(a6),(a1)+
	move.l	SV_SNAP(a6),a0
	move.w	SN_NPIECES(a0),(a1)+
	move.w	SV_R_NOBJ(a6),(a1)+
	move.w	SV_R_DRAWN(a6),(a1)+
	move.l	SV_R_TACC(a6),(a1)+	; TACC, TMISS
	move.l	SV_R_OACC(a6),(a1)+	; OACC, OMISS
	move.w	SV_R_HDRAWN(a6),(a1)+
	movem.l	(sp)+,d0/a0-a1
	rts
	endc

; spr_draw_pieces: object a4 drawn piece by piece from the tile entries, in order, C = screen
; (composed-cache overflow: the object's palette; REST: each piece's own palette and
; position); an iso object first restores its blit rectangle.
spr_draw_pieces:
	movem.l	d0-d7/a0-a3,-(sp)
	btst	#OBB_ISO,OB_FL(a4)
	beq	.p
	moveq	#0,d3
	move.w	OB_Y0(a4),d3
	add.w	SV_BVY(a6),d3
	mulu.w	#MAP_BM_LINE,d3
	moveq	#0,d0
	move.w	OB_BW0(a4),d0
	add.l	SV_C0(a6),d0
	add.l	d0,d0
	add.l	d0,d3
	move.l	SV_CBASE(a6),a0
	add.l	d3,a0
	move.l	SV_BASE(a6),a1
	add.l	d3,a1
	move.w	OB_BW1(a4),d0
	sub.w	OB_BW0(a4),d0
	move.w	OB_Y1(a4),d1
	sub.w	OB_Y0(a4),d1
	bsr	spr_bo_flush		; the restore comes after the objects listed so far
	bsr	bq_copy8
.p:	lea	LH_PL(a5),a2
	move.w	OB_P(a4),d0
	lea	(a2,d0.w*4),a2
	lea	PE(a6),a3
	lea	(a3,d0.w*2),a3
	move.l	OB_SLOT(a4),a1		; REST: the first piece (PC entries)
	move.w	OB_N(a4),d7
	subq.w	#1,d7
.l:	move.l	(a2)+,d5
	moveq	#0,d4
	btst	#OBB_REST,OB_FL(a4)
	bne	.rest
	swap	d5
	moveq	#0,d0
	move.b	d5,d0
	add.w	OB_U(a4),d0		; piece u
	lsr.w	#8,d5
	move.w	d5,d1
	add.w	OB_Y(a4),d1		; piece line
	move.b	OB_PAL(a4),d4
	bra	.dr
.rest:	move.w	PC_X(a1),d0
	add.w	SV_XL(a6),d0
	move.w	PC_Y(a1),d1
	sub.w	#SPR_WIN_Y0,d1
	move.b	PC_ATTR(a1),d4
	and.b	#PCA_PAL,d4
	addq.l	#PC_SIZE,a1
.dr:	lsl.w	#8,d4			; C = screen
	moveq	#1,d2
	moveq	#16,d3
	moveq	#0,d6
	move.w	(a3)+,d6
	mulu.w	#MAP_TE_SIZE,d6
	add.l	#TC_BASE,d6
	move.l	d6,a0
	bsr	spr_draw
	dbf	d7,.l
	movem.l	(sp)+,d0-d7/a0-a3
	rts

; spr_draw: one source (slot a0, W = d2 words, lines from its top) at u = d0.w, window line
; d1.w, d3.w lines high; d4.w = palette << 8 | (1: C = clean background); a4 = the object
; (accounting). Clips to word columns 0 .. nwc - 1 and lines 0 .. 239 (docs/spr-renderer.md
; 4.4) and calls bq_object.
	cnop	0,4
spr_draw:
	movem.l	d0-d7/a0-a3,-(sp)
	move.l	SV_BO(a6),a2		; the next descriptor of the list
	move.b	d4,SV_DRAWC(a6)
	clr.w	BO_FLAGS(a2)
	move.w	d2,BO_STRIDE(a2)
	move.w	d1,d5			; y0
	move.w	d1,d6
	add.w	d3,d6			; y1
	tst.w	d5
	bpl	.v1
	moveq	#0,d5
.v1:	cmp.w	#WIN_H,d6
	ble	.v2
	move.w	#WIN_H,d6
.v2:
	ifne	SPR_L1
	tst.b	SV_L1ON(a6)
	beq.s	.v3
	moveq	#0,d4
	move.b	SV_L1V0(a6),d4		; L1: the region's lines too
	cmp.w	d4,d5
	bge.s	.v4
	move.w	d4,d5
.v4:	move.b	SV_L1V1(a6),d4
	cmp.w	d4,d6
	ble.s	.v3
	move.w	d4,d6
.v3:
	endc
	cmp.w	d5,d6
	ble	.x
	move.w	d6,d3
	sub.w	d5,d3
	move.w	d3,BO_H(a2)
	move.w	d5,d3
	sub.w	d1,d3			; top lines skipped
	mulu.w	d2,d3
	mulu.w	#10,d3
	add.l	d3,a0
	moveq	#15,d7			; shift s, first word w0, last word w0 + W
	and.w	d0,d7
	move.w	d7,BO_SHIFT(a2)
	asr.w	#4,d0			; w0
	move.w	d0,d1
	add.w	d2,d1			; last = w0 + W
	move.w	#$ffff,d3		; FWM
	moveq	#0,d6			; LWM
	ifne	SPR_L1
	tst.b	SV_L1ON(a6)
	beq.s	.l1x
	moveq	#0,d4
	move.b	SV_L1A(a6),d4		; L1: the left clip at the region's first word (as at word 0 below)
	cmp.w	d4,d0
	bge.s	.l1r
	move.w	d4,d3
	sub.w	d0,d3
	subq.w	#1,d3			; i0 = a - w0 - 1
	add.w	d3,d3
	add.w	d3,a0
	moveq	#1,d3
	lsl.w	d7,d3
	subq.w	#1,d3			; FWM
	move.w	d4,d0
	subq.w	#1,d0			; first destination word a - 1
	bset	#0,BO_FLAGS+1(a2)
.l1r:	moveq	#0,d4
	move.b	SV_L1E(a6),d4
	subq.w	#1,d4			; the right clip at the region's last word
	bra.s	.h1c
.l1x:
	endc
	tst.w	d0
	bpl	.h1
	; left clip: start one word before word 0 so that the spill of the last cut word lands
	; in word 0; its own bits are masked (FWM = (1 << s) - 1)
	move.w	d0,d3
	neg.w	d3
	subq.w	#1,d3			; i0 = -w0 - 1
	add.w	d3,d3
	add.w	d3,a0
	moveq	#1,d3
	lsl.w	d7,d3
	subq.w	#1,d3			; FWM
	moveq	#-1,d0			; first destination word -1
	bset	#0,BO_FLAGS+1(a2)
.h1:	move.w	SV_NWC(a6),d4
	subq.w	#1,d4
.h1c:	cmp.w	d4,d1
	ble	.h2
	move.w	d4,d1			; right clip at the last window word
	moveq	#-1,d6
	lsl.w	d7,d6			; LWM = ~((1 << s) - 1): nothing carries into the next line
	bset	#0,BO_FLAGS+1(a2)
.h2:	cmp.w	d0,d1
	blt	.x
	move.w	d3,BO_FWM(a2)
	move.w	d6,BO_LWM(a2)
	move.w	d1,d3
	sub.w	d0,d3
	move.w	d3,BO_W(a2)		; the blit is BO_W + 1 words wide
	move.l	a0,BO_SLOT(a2)
	addq.w	#1,d3			; accounting: blit words x lines
	mulu.w	BO_H(a2),d3
	tst.b	OB_KIND(a4)
	beq	.wa
	add.l	d3,SV_R_HDRAW(a6)
	bra	.wb
.wa:	add.l	d3,SV_R_WDRAW(a6)
.wb:	moveq	#0,d3
	move.w	d5,d3
	add.w	SV_BVY(a6),d3
	mulu.w	#MAP_BM_LINE,d3
	move.w	d0,d1
	ext.l	d1
	add.l	SV_C0(a6),d1
	add.l	d1,d1
	add.l	d1,d3			; destination offset
	move.l	SV_BASE(a6),a0
	add.l	d3,a0
	move.l	a0,BO_DST(a2)
	move.l	a0,BO_CSRC(a2)
	btst	#0,SV_DRAWC(a6)
	beq	.c
	move.l	SV_CBASE(a6),a0
	add.l	d3,a0
	move.l	a0,BO_CSRC(a2)
.c:	moveq	#0,d0
	move.b	4*4+2(sp),d0		; saved d4: the palette (high byte of its low word)
	and.w	#15,d0
	move.l	SV_PAL(a6),a0
	move.b	(a0,d0.w),d0
	and.w	#15,d0
	move.w	d0,BO_BANK(a2)
	lea	BO_SIZE(a2),a2		; listed: spr_bo_flush writes the blocks
	move.l	a2,SV_BO(a6)
	ifeq	SPR_TRACE-2
	addq.w	#1,SV_R_NOBJC(a6)
	endc
	cmp.l	SV_BO+8(a6),a2
	blo.s	.x
	bsr	spr_bo_flush		; the list is full
.x:	movem.l	(sp)+,d0-d7/a0-a3
	rts

; spr_bo_flush: the listed object descriptors go to the blit module in one call (bq_objects,
; in list order); the list is empty again. Keeps every register.
	ifne	BO_SIZE-32
	fail	"spr.s: spr_bo_flush shifts by BO_SIZE = 32"
	endc
spr_bo_flush:
	movem.l	d0/a0,-(sp)
	move.l	SV_BO+4(a6),a0
	move.l	SV_BO(a6),d0
	sub.l	a0,d0
	beq.s	.x
	lsr.w	#5,d0			; descriptors
	move.l	a0,SV_BO(a6)
	bsr	bq_objects
.x:	movem.l	(sp)+,d0/a0
	rts

; ================================================================ statistics
; Per-render counts into the RL record (if any) and the SV_R_* fields; checksums of the plan
; for the tests.
	ifd	M7O_STATS
; M7 C3a (M7OPT, sub-switch M7O_STATS): the two counting loops below (the object list; the restore raster,
; bit by bit: 8.9k CCK a render on stage 1 with two players) are not assembled. SV_R_DRAWN / ISO / DSUM /
; HDRAWN / NOBJ / REST / HREST / RSUM are never written (spr_trace's copies of them read 0) and the record's
; RL_NOBJ / NOBJDRAWN / NHUDDRAWN / WREST / HREST stay 0. The playable build has no routine and no call; a
; replay build keeps the record's counts that need no loop (bench.s reads RL_TACC / RL_TMISS, the tools the rest).
	ifne	HAS_SCENARIO
spr_stats:
	movem.l	d0/a0,-(sp)
	move.l	SV_LOG(a6),d0
	beq.s	.x
	move.l	d0,a0
	move.w	SV_R_TACC(a6),RL_TACC(a0)
	move.w	SV_R_TMISS(a6),RL_TMISS(a0)
	move.w	SV_R_OACC(a6),RL_OACC(a0)
	move.w	SV_R_OMISS(a6),RL_OMISS(a0)
	move.w	SV_R_NCOMP(a6),RL_NCOMP(a0)
	moveq	#0,d0
	move.w	SV_R_NCOMP(a6),d0
	mulu.w	#TE_ROWS,d0
	move.l	d0,RL_COMPWORDS(a0)
	move.l	SV_T_DEC(a6),RL_DECCCK(a0)
.x:	movem.l	(sp)+,d0/a0
	rts
	endc
	else
spr_stats:
	movem.l	d0-d7/a0-a5,-(sp)
	move.l	SV_CUR(a6),a5
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	moveq	#0,d6			; drawn
	moveq	#0,d5			; iso
	moveq	#0,d4			; checksum
	moveq	#0,d3			; world objects
	moveq	#0,d2			; world objects drawn << 16 | HUD drawn
	subq.w	#1,d7
	bmi	.e
	moveq	#0,d1			; index
.o:	tst.b	OB_KIND(a4)
	bne	.h
	addq.w	#1,d3
.h:	move.b	OB_FL(a4),d0
	and.b	#OBF_VALID|OBF_DIRTY,d0
	cmp.b	#OBF_VALID|OBF_DIRTY,d0
	bne	.n
	addq.w	#1,d6
	moveq	#1,d0
	btst	#OBB_ISO,OB_FL(a4)
	beq	.ni
	addq.w	#1,d5
	moveq	#3,d0
.ni:	rol.l	#5,d4
	swap	d0
	move.w	d1,d0
	add.l	d0,d4			; + index + flags << 16
	tst.b	OB_KIND(a4)
	bne	.hd
	add.l	#$10000,d2
	bra	.n
.hd:	addq.w	#1,d2
.n:	lea	OB_SIZE(a4),a4
	addq.w	#1,d1
	dbf	d7,.o
.e:	move.w	d6,SV_R_DRAWN(a6)
	move.w	d5,SV_R_ISO(a6)
	move.l	d4,SV_R_DSUM(a6)
	move.w	d2,SV_R_HDRAWN(a6)
	move.w	LH_N(a5),SV_R_NOBJ(a6)
	moveq	#0,d4			; restore raster: words and checksum of NEED & ~COV
	moveq	#0,d5
	moveq	#0,d1			; HUD words
	move.w	SV_YMIN(a6),d6
	lea	RAST_NEED(a6),a0
	lea	RAST_COV(a6),a1
	lea	RAST_HUD(a6),a2
.y:	cmp.w	SV_YMAX(a6),d6
	bge	.ye
	move.l	(a0,d6.w*4),d0
	move.l	(a1,d6.w*4),d7
	not.l	d7
	and.l	d7,d0
	beq	.yn
	move.l	d0,d7
	add.l	d6,d7
	rol.l	#3,d5
	eor.l	d7,d5
	move.l	(a2,d6.w*4),d7
	and.l	d0,d7
.bh:	tst.l	d7			; popcount of the HUD part
	beq	.bc
	move.l	d7,-(sp)
	subq.l	#1,d7
	and.l	(sp)+,d7
	addq.l	#1,d1
	bra	.bh
.bc:	tst.l	d0
	beq	.yn
	move.l	d0,d7
	subq.l	#1,d7
	and.l	d7,d0
	addq.l	#1,d4
	bra	.bc
.yn:	addq.w	#1,d6
	bra	.y
.ye:	move.l	d4,SV_R_REST(a6)
	move.l	d1,SV_R_HREST(a6)
	move.l	d5,SV_R_RSUM(a6)
	move.l	SV_LOG(a6),d0
	beq	.x
	move.l	d0,a0
	move.w	d3,RL_NOBJ(a0)
	swap	d2
	move.w	d2,RL_NOBJDRAWN(a0)
	move.w	SV_R_HDRAWN(a6),RL_NHUDDRAWN(a0)
	move.w	SV_R_TACC(a6),RL_TACC(a0)
	move.w	SV_R_TMISS(a6),RL_TMISS(a0)
	move.w	SV_R_OACC(a6),RL_OACC(a0)
	move.w	SV_R_OMISS(a6),RL_OMISS(a0)
	move.w	SV_R_NCOMP(a6),RL_NCOMP(a0)
	moveq	#0,d0
	move.w	SV_R_NCOMP(a6),d0
	mulu.w	#TE_ROWS,d0
	move.l	d0,RL_COMPWORDS(a0)
	move.l	SV_R_REST(a6),d0
	sub.l	d1,d0
	lsl.l	#3,d0			; plane-words
	move.l	d0,RL_WREST(a0)
	move.l	d1,d0
	lsl.l	#3,d0
	move.l	d0,RL_HREST(a0)
	move.l	SV_T_DEC(a6),RL_DECCCK(a0)
.x:	movem.l	(sp)+,d0-d7/a0-a5
	rts
	endc				; M7O_STATS

	ifnd	SND_SET			; (s4m2c) not in the sound-set builds: unreferenced there (sprtest only)
SPR_PFON	= 1
	endc
	ifd	C1_S4			; M7 C1 S4: r_main's r_c1b calls it beside the running chain
	ifnd	C1_S5			; (S5: no r_c1b; the planning itself runs beside the chain)
	ifnd	SPR_PFON
SPR_PFON	= 1
	endc
	endc
	endc
	ifd	SPR_PFON
; ================================================================ spr_prefetch
; a0 = r_snap, after spr_snap and before spr_prepare of the same snapshot (no other spr_ call in
; between). Groups the snapshot (spr_prepare reuses the grouping) and decodes into the staging
; area the tiles its objects would miss if drawn: those of one-piece objects, and of objects
; of several pieces that the composed cache does not hold, when the tile cache does not hold
; them; at most PF_N tiles. It only probes the caches, so their state and the plan stay as
; without it. CPU only, no bq_ call: meant to run while the blitter executes the previous
; render's chain (docs/spr-renderer.md 6).
spr_prefetch:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	SPR_DATA,a6
	SPR_T0
	move.l	a0,SV_SNAP(a6)
	move.w	SV_SCR(a6),d1		; the list spr_prepare will use
	mulu.w	#LIST_SIZE,d1
	lea	LISTS(a6),a0
	add.l	d1,a0
	move.l	a0,SV_CUR(a6)
	bsr	spr_group_only
	move.l	SV_SNAP(a6),a0
	move.l	SN_INDEX(a0),d0
	addq.l	#1,d0
	move.l	d0,SV_PFSNAP(a6)
	clr.w	SV_PFN(a6)
	move.l	SV_CUR(a6),a5
	lea	LH_OBJ(a5),a4
	move.w	LH_N(a5),d7
	subq.w	#1,d7
	bmi	.x
.o:
	ifd	C1_S4
	move.l	r_c1p(pc),a0		; M7 C1 S4: staging only beside the chain: it stops when the waiting render's
	move.w	(a0),d0			; chain has ended (RV_CEID = its id; the planning decodes the rest as always)
	cmp.w	r_c1w(pc),d0
	beq	.x
	endc
	btst	#OBB_REST,OB_FL(a4)
	bne	.n
	move.w	OB_P(a4),d6
	move.w	OB_N(a4),d5
	cmp.w	#1,d5
	beq	.t
	bsr	spr_oc_find
	tst.w	d0
	bpl	.n			; composed: no tile needed
.t:	subq.w	#1,d5
.p:	bsr	spr_pf_tile
	addq.w	#1,d6
	dbf	d5,.p
.n:	lea	OB_SIZE(a4),a4
	dbf	d7,.o
.x:	SPR_T	SV_T_PF
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; spr_pf_tile: piece d6 of list a5: stage its tile if neither the tile cache nor the staging
; holds it and there is room.
spr_pf_tile:
	movem.l	d0-d3/a0-a1,-(sp)
	move.w	SV_PFN(a6),d2
	cmp.w	#PF_N,d2
	bhs	.x
	lea	LH_PL(a5),a0
	move.w	2(a0,d6.w*4),d0		; key
	move.w	d0,d3			; tile cache probe (no LRU change)
	lsr.w	#6,d3
	eor.w	d0,d3
	and.w	#TC_HB-1,d3
	lea	TC_HEAD(a6),a0
	move.w	(a0,d3.w*2),d1
	lea	TC_KEY(a6),a0
	lea	TC_HNEXT(a6),a1
.h:	bmi	.st
	cmp.w	(a0,d1.w*2),d0
	beq	.x			; in the tile cache
	move.w	(a1,d1.w*2),d1
	bra	.h
.st:	lea	PF_KEY(a6),a0		; staged already?
	move.w	d2,d1
	subq.w	#1,d1
	bmi	.dec
.k:	cmp.w	(a0)+,d0
	dbeq	d1,.k
	beq	.x
.dec:	lea	PF_KEY(a6),a0
	move.w	d0,(a0,d2.w*2)
	move.w	d2,d1
	mulu.w	#MAP_TE_SIZE,d1
	lea	PF_BUF(a6,d1.l),a0
	moveq	#GFX_SET_SPR,d1
	bclr	#15,d0
	beq	.nf
	moveq	#GFX_SET_SPR|GFX_FLIPX,d1
.nf:	bsr	gfx_decode
	addq.w	#1,SV_PFN(a6)
.x:	movem.l	(sp)+,d0-d3/a0-a1
	rts
	endc				; SND_SET

; ================================================================ spr_commit
; a1 = view of the buffer now shown. Nothing to do: lists follow the renders, and the caches
; pin by render stamps.
spr_commit:
	rts
