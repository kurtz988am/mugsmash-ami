; Mug Smashers Amiga - M2 playfield renderer (T1): BG + FG layers on the 8-plane FMODE 3 display.
; Specification: docs/m2-design.md sections 3.2-3.5, 4.4, 6, 7 and 8; component doc:
; docs/pf-renderer.md. Interfaces: src/hal/m2api.i (pf_* calls, buffer view BV_*, dirty list PD_*,
; snapshot SN_*); blits through bq_* (T2, src/hal/blit.s), tile decoding through gfx_decode (T3).
; Holds no game data.
;
; What it does
; - Three window-sized interleaved bitmaps (display A, display B, clean background; MAP_BMA,
;   MAP_BMB, MAP_CLEAN), 384 bytes per line, 256 lines, scrolled by pointer shear: the word
;   holding bitmap x of line L, plane p is at BASE + 384 L + 48 p + 2 (x asr 4). All three share
;   one world origin ORGX (a multiple of 16): bitmap x = world X - ORGX.
; - World X = the BG scroll x unwrapped from its 9 bits (each render adds the signed step of
;   (BGX - previous BGX) mod 512). Window pixel 0 shows world X; tilemap column of world column
;   w is w & 31 (BG) and (w + FDX/16) & 31 (FG).
; - Rebase (section 3.2): when x = WX - ORGX leaves [MAP_BM_XMIN, MAP_BM_XMAX], ORGX = WX & -16
;   and everything is redrawn.
; - Vertical (C8, fixed Y): bitmap line 0 shows tilemap line R0 = (8 + BGY) & $1F0, the window
;   starts at bitmap line Y = (8 + BGY) & 15. The bitmap holds 16 cell rows. A change of R0
;   redraws everything (vertical scrolling is M7's C8V).
; - The clean background holds BG + FG as composite cells (section 4.4): one opaque 8-plane
;   16x16 cell per BG cell, from a 512-entry cell cache (MAP_CCACHE). Cells are composed on the
;   CPU: gfx_decode of the BG and FG tiles (TE format), FG over BG where the FG pen is not 0,
;   planes 4-7 = the bank bits (pal2bank of r_export, identity in M2). The cache keys carry the
;   bank; a render that finds pal2bank of FG or BG changed (M3) redraws everything, because the
;   clean background's diff compares raw VRAM, which a bank change leaves unchanged.
; - FG offsets (section 3.4): X by a multiple of 16 and any Y offset are exact (an FG Y offset
;   that is not a multiple of 16 composes each cell from two FG cells: SNF_FGYOFF). An X offset
;   that is not a multiple of 16 is a mode miss (SNF_MODEMISS): FG is drawn with its X offset
;   rounded down to the cell grid, i.e. at FG tilemap x = window x + BGX + ((FGX - BGX) & $1F0).
; - Column bookkeeping (section 3.2, mod-24 rule): per residue class r = c mod 24 of bitmap
;   column c, the clean background records the world column it holds and a version number
;   (new each time the clean background composes a column there). Each display buffer records
;   the version it copied per residue, its dirty cells (changed in the clean background since
;   its last render) and its last window [PCL, PCR]. A buffer is exact over the word columns of
;   its last window only; columns entering its window, columns with another version and cells
;   marked dirty are copied from the clean background (group 4) and reported in the dirty list.
; - Window diff: each render compares the window's cells (raw VRAM longs, both layers) of the
;   snapshot's VRAM shadow with the keys the clean background was composed from.
; - VRAM shadows (export): pf_snap copies both 4 KB VRAM pages into the snapshot's shadow set
;   (MAP_VSHADOW_0..2, FG at +0, BG at +$1000), unless PF_SHADOW = 0.
;
; Block order of a render (section 8.3): pf_prepare emits group 1 (cells into the clean
; background); pf_emit emits group 4 (copies from the clean background into the target buffer:
; exactly the entries of the dirty list). The clean background is only written in group 1, the
; cache entries a render reads are never re-composed inside the same render (pinned by the
; render serial until pf_commit of that render), so re-running any suffix of the blocks gives
; the same picture.
;
; Assembly switches (define before inclusion, or m2.py --define):
;   PF_SHADOW  1 (default): pf_snap copies both VRAM pages into the shadow set (8 KB);
;              2: only the tilemap rows a render can read (BG 16, FG 18 rows: 4.25 KB; the
;              other rows of the shadow are stale); 0: no copy, SN_FGVRAM / SN_BGVRAM = 0 and
;              pf_prepare reads live VRAM (valid only if it runs before the next tick starts).
;   M2_STRIPE  (m2api.i) test builds: pf_header ends with the frame-stripe restore.
;
; Calls (all preserve every register except the outputs named in m2api.i):
;   pf_init, pf_view, pf_snap, pf_prepare, pf_emit, pf_header, pf_commit (m2api.i), and
;   pf_palhdr  a0 = output, a1 = 256 words $0RGB: writes M3-style palette loads (8 bank
;              selects + 256 colour moves + BPLCON3 restore, 1,060 bytes). Out: a0 advanced.
;              Used by the header measurement (docs/pf-renderer.md); does not fit a 1 KB list.
; Internal entry points used by the standalone test (src/test/pftest.s), a5 = MAP_PFDATA:
;   pf_getcell (d0/d1/d4 = raw BG / FG / second FG VRAM long -> a0 = cell), pf_merge.

	include	"m2api.i"

	ifd	BENCH
	ifnd	PFT_PF
PF_NOC		= 1			; the bench (BENCH=1, not pftest's BENCH): deferred 255 (c) and lift5 off
	endc
	endc
	ifnd	L7LP
PF_NOLP		= 1			; lift7 (a), the lift path: off unless L7LP (deferred 255: it lost the glass lift's hits)
	else
	ifd	PF_NOC
PF_NOLP		= 1
	endc
	endc

	ifnd	PF_SHADOW
PF_SHADOW	= 1
	endc

PF_INVALID	= $80000000		; "no world column"
PF_COL0		= $000f			; debug colour of pixel value 0 ($RGF: bank 0, pen 0)
PF_HBUCKETS	= 512			; cell-cache hash buckets (lift5: 1024 -> 512, room for PFD_SHI)
PF_RBIAS	= 86*24			; makes any bitmap column (>= -2064) positive for mod 24
PD_MAXN		= 176			; dirty-list entries (21 columns x 8 row runs at most)

; ---------------------------------------------------------------- PFDATA layout (MAP_PFDATA)
; Explicit offsets (tools/amiga/pftest.py reads some of them through m2.parse_equates).
PFD_VIEWS	= 0			; 3 x BV_SIZE: views A, B, clean
PFV_SNAP	= PFD_VIEWS+3*BV_SIZE	; l r_snap of the render being planned
PFV_VIEW	= PFV_SNAP+4		; l target view
PFV_LOG		= PFV_VIEW+4		; l RL record (RT_CURLOG at pf_prepare), 0: none
PFV_SERIAL	= PFV_LOG+4		; l render serial (1, 2, ...)
PFV_RELSER	= PFV_SERIAL+4		; l renders up to this serial are complete (pf_commit)
PFV_VERCNT	= PFV_RELSER+4		; l column version counter
PFV_WX		= PFV_VERCNT+4		; l world X of window pixel 0 (this render)
PFV_ORGX	= PFV_WX+4		; l world X of bitmap x 0
PFV_OC		= PFV_ORGX+4		; l ORGX asr 4
PFV_CL		= PFV_OC+4		; l first window column (bitmap word column)
PFV_CR		= PFV_CL+4		; l last window column
PFV_CCK		= PFV_CR+4		; l CPU CCK composing cells (this render)
PFV_PFWORDS	= PFV_CCK+4		; l copy words into the target (this render)
PFV_BGV		= PFV_PFWORDS+4		; l BG VRAM read by this render (shadow or live)
PFV_FGV		= PFV_BGV+4		; l FG VRAM
PFV_T0		= PFV_FGV+4		; l timestamp scratch
PFV_RL		= PFV_T0+4		; w residue of PFV_CL
PFV_FIRST	= PFV_RL+2		; w 1 until the first render
PFV_LBGX	= PFV_FIRST+2		; w BGX of the previous render
PFV_R0		= PFV_LBGX+2		; w tilemap line of bitmap line 0 (-1: none)
PFV_Y		= PFV_R0+2		; w bitmap line of window line 0
PFV_FDX		= PFV_Y+2		; w (FGX - BGX) & $1F0 of the clean background
PFV_DYF		= PFV_FDX+2		; w (FGY - BGY) & 511 of the clean background
PFV_FC		= PFV_DYF+2		; w FDX / 16
PFV_INVAL	= PFV_FC+2		; w this render invalidates everything
PFV_FULL	= PFV_INVAL+2		; w the target is copied completely
PFV_OFF		= PFV_FULL+2		; w FG Y offset inside a cell (0: aligned)
PFV_BGROW	= PFV_OFF+2		; w byte offset of the BG tilemap row of bitmap cell row 0
PFV_FGROWA	= PFV_BGROW+2		; w same, FG (upper FG cell)
PFV_FGROWB	= PFV_FGROWA+2		; w same, lower FG cell (FG Y offset only)
PFV_RING	= PFV_FGROWB+2		; w cell-cache allocation pointer
PFV_BUF		= PFV_RING+2		; w target buffer 0 / 1, -1: none
PFV_NCLEAN	= PFV_BUF+2		; w cells blitted into the clean background (this render)
PFV_CACC	= PFV_NCLEAN+2		; w cell-cache accesses
PFV_CMISS	= PFV_CACC+2		; w cell-cache misses
PFV_NCOLS	= PFV_CMISS+2		; w full column copies into the target
PFV_NCCOPY	= PFV_NCOLS+2		; w cell copies into the target
PFV_LOK		= PFV_NCCOPY+2		; b lift7 (a): $FF: lift steps take the lift path (pf_prepare: hits rare)
PFV_LCNT	= PFV_LOK+1		; b lift7 (a): lift-path steps since the last measured one
PFV_P2B		= PFV_LOK+2		; 32 b pal2bank, FG [0..15], BG [16..31]
PFV_BK		= PFV_P2B+32		; 6 l bank planes 4-5 / 6-7 of BG, FG, second FG
PFS_RENDERS	= PFV_BK+24		; l cumulative statistics: renders
PFS_SNAPS	= PFS_RENDERS+4		; l snapshots
PFS_INVAL	= PFS_SNAPS+4		; l full invalidations
PFS_REBASE	= PFS_INVAL+4		; l rebases
PFS_ACC		= PFS_REBASE+4		; l cell-cache accesses
PFS_MISS	= PFS_ACC+4		; l cell-cache misses (= cells composed)
PFS_CELLS	= PFS_MISS+4		; l cells into the clean background
PFS_COPYW	= PFS_CELLS+4		; l copy words into display buffers
PFS_CCK		= PFS_COPYW+4		; l compose CCK (renders with a record only)
PFS_PINEVICT	= PFS_CCK+4		; l evictions of an entry of a render not yet committed
PFS_FORCED	= PFS_PINEVICT+4	; l evictions of an entry of the current render (never)
PFS_DECFAIL	= PFS_FORCED+4		; l gfx_decode answers "not in the store"
PFS_P2B		= PFS_DECFAIL+4		; l renders that found pal2bank (FG, BG) changed (first incl.)
PFV_LIFT	= PFS_P2B+4		; w lift mode (deferred 255): the FG is the grid layer, the BG the offset layer
PFV_LMOVE	= PFV_LIFT+2		; w this render's offset-layer Y differs from the clean background's (DYF)
PFV_LFGX	= PFV_LMOVE+2		; w FGX of the previous render (SN_FGX)
PFV_LFGY	= PFV_LFGX+2		; w FGY (SN_FGY; one long with PFV_LFGX)
PFV_LBGY	= PFV_LFGY+2		; w BGY (SN_BGY)
PFV_FGN		= PFV_LBGY+2		; b lift7 (b1): pf_cdiff .lc -> pf_compose: the FG unchanged, so known not opaque
PFV_LPA		= PFV_FGN+1		; b lift7 (a): pf_cdiff's lift branch in an LMOVE render: pf_getcell's lift path
PFS_TEDEC	= PFV_FGN+2		; l gfx_decode calls (deferred 255: TE-cache misses, uncached decodes)
PFV_TEC		= PFS_TEDEC+4		; l the TE cache (pf_decode; 0: none): PF_TEC long tags, then PF_TEC TEs
PFV_TEP		= PFV_TEC+4		; 3 l this compose's TEs (BG, FG, second tile): pf_decode's answers
PFS_SKIP	= PFV_TEP+12		; l lift mode (deferred 255 (c)): recomposed cells equal to the clean cell: no bq_cell, no dirty mark
PFV_LOFF	= PFS_SKIP+4		; w PFV_OFF of the previous render (the clean background's records)
PFV_SHOWN	= PFV_LOFF+2		; w lift mode: 1 + the entry that holds the clean cell's pixels (pf_shown -> pf_getcell), 0: none
PFV_SAME	= PFV_SHOWN+2		; w the new composite equals that entry (pf_getcell / pf_compose -> pf_putcell, pf_chg)
PFV_SHEP	= PFV_SAME+2		; w lift5: PFV_SERIAL >> 6 when PFD_SHI was last cleared (pf_shep)
PFS_SHFAST	= PFV_SHEP+2		; l pftest only (PFT_PF): pf_shown answers from PFD_SHI
PFS_SHSTALE	= PFS_SHFAST+4		; l pftest only: PFD_SHI's entry used since and no longer linked under the record's key
PFV_TEL		= PFS_SHSTALE+4		; l lift6: the TE cache's lines (PFV_TEC + sets x 4)
PFV_TEM		= PFV_TEL+4		; w lift6: its set mask (sets - 1: 255, or a larger cache from load.s ca_tec)
PFV_TES		= PFV_TEM+2		; w lift6: the flips' shift (pf_decode): 1 (256 / 512 sets), bits - 8 above
PFV_LK2		= PFV_TES+2		; l lift7 (b2): the last compose's second tile key & $00FFFFFF (-1: none, pf_prepare)
PFV_LTE		= PFV_LK2+4		; l lift7 (b2): its TE (a TE-cache line or a slot), PFV_BK+16 its bank planes
PFD_CLEAN	= PFV_LTE+4		; 24 x PCC: the clean background's columns
PCC_OWN		= 0			; l world column held (PF_INVALID: none)
PCC_VER		= 4			; l version
PCC_SIZE	= 8
PFD_BUFA	= PFD_CLEAN+24*PCC_SIZE	; buffer state of display A (PB_*)
PFD_BUFB	= PFD_BUFA+160		; display B
PB_VER		= 0			; 24 l version copied per residue
PB_DIRTY	= 96			; 24 w dirty cells per residue (bit i = cell row i)
PB_PCL		= 144			; l last window: first column
PB_PCR		= 148			; l last column
PB_VALID	= 152			; w last window known
PB_SER		= 156			; l serial of its last render
PB_SIZE		= 160
PFD_MASK	= PFD_BUFB+PB_SIZE	; 24 w copy mask per window column (pf_plan)
PFD_TE		= PFD_MASK+48		; 3 x MAP_TE_SIZE decode scratch: BG, FG, second FG
PFD_HASH	= PFD_TE+3*MAP_TE_SIZE	; PF_HBUCKETS w first entry per bucket ($FFFF: none)
PFD_SHI		= PFD_HASH+2*PF_HBUCKETS ; 24 x 16 w lift5: (1 + entry) << 6 | serial & 63 of the cell's last pf_putcell, 0: none
PFD_NEXT	= PFD_SHI+24*16*2	; MAP_CC_ENTRIES w next entry in the bucket
PFD_KEYS	= PFD_NEXT+2*MAP_CC_ENTRIES ; 24 x 16 x (l BG, l FG): raw VRAM longs composed
PFD_KEY2	= PFD_KEYS+24*16*8	; 24 x 16 l: second FG cell (FG Y offset), else 0
PFD_CENT	= PFD_KEY2+24*16*4	; MAP_CC_ENTRIES x CE: cell-cache entries
CE_K0		= 0			; l BG key: (flips | bank) << 16 | tile & $3FFF; -1: free
CE_K1		= 4			; l FG key, same form
CE_K2		= 8			; l second FG key | offset << 24 | $80000000; 0: aligned
CE_SER		= 12			; l serial of the last render that used it
CE_SIZE		= 16
PFD_DIRTY	= PFD_CENT+MAP_CC_ENTRIES*CE_SIZE ; the dirty list (PD_*) of the last render
PFD_OPQ		= PFD_DIRTY+PD_ENTRY+PD_MAXN*PDE_SIZE ; 24 w per residue: bit i = the clean cell's FG is opaque
PFD_OPQC	= PFD_OPQ+48		; 512 bits (bit field, entry e at bit e): the entry's FG tile (K1) is opaque
	ifnd	PF_XOFF
PFD_XL		= PFD_OPQC+64		; b deferred 256: the x-lock (the window takes the FG's fine X), 0: off
PFD_XC		= PFD_XL+1		; b BG X steps under a still FG since the FG last moved (0..2)
PFD_XS		= PFD_XL+2		; w the shift s added to PFV_WX in the last render (0..15)
	ifd	PF_XFG			; deferred 271: FG-grid mode also for X (pf_prepare)
PFD_LGX		= PFD_XS+2		; w the grid layer's X (9 bits) of the previous render
PFD_XGQ		= PFD_LGX+2		; w renders since the layers last moved against each other (saturates)
PFD_XGR		= PFD_XGQ+2		; b consecutive renders in which their X offset moved (saturates)
PFD_XGM		= PFD_XGR+1		; b $FF: the grid layer changed in this render (the X unwrap restarts)
PFD_XOF		= PFD_XGR+2		; w PF_XSUB: 16 + the BG's sub-cell X offset on the FG's grid (17..31), 0: none
	ifd	PF_XSUB
PFD_LXO		= PFD_XOF+2		; w PFD_XOF of the previous render (the records' offset: pf_shown); a spare word
PFD_SZ0	= PFD_LXO+4
	else
PFD_SZ0	= PFD_XOF+2
	endc
	else
	ifd	PF_XSUB
	fail	PF_XSUB needs PF_XFG
	endc
PFD_SZ0	= PFD_XS+2
	endc
	else
PFD_SZ0	= PFD_OPQC+64
	ifd	PF_XFG
	fail	PF_XFG needs the x-lock's variables: not with PF_XOFF
	endc
	endc
	ifd	PF_RING
	ifnd	PF_NOC
PFRG	= 1	; deferred 255, the lift ring (PF_RING; never in the bench's PF_NOC builds)
	ifd	CEIL_P6
	fail	"pf.s: PF_RING with CEIL_P6"
	endc
	endc
	endc
	ifd	PFRG
RG_CC	= 32	; cell-cache entries kept in ring mode (0 .. RG_CC - 1); the rest hold the ring (pf_rent)
RG_LINES	= 272	; ring lines: 16 tile rows, then row 0 again (a cell's 16 lines never wrap)
	ifnd	PF_RINGALL
PFRP2	= 1	; P2 (decision 116): the ring chosen by measurement (PF_RINGALL: the ring on every CPU)
	endc
RG_AREA0	= MAP_CCACHE+RG_CC*256
RG_AREA1	= MAP_CCACHE+MAP_CC_ENTRIES*256
RGE_MASK	= 0	; l compose list entry: the cell's see-through mask (A, 128 rows)
RGE_TOFF	= 4	; l the target cell's offset: 2 c + 16 x 384 i
RGE_K2	= 8	; w 2 (c - the ring's first column)
RGE_I	= 10	; w row i
RGE_R	= 12	; w residue r
RGE_SIZE	= 16
PFV_RCL	= PFD_SZ0	; l PFV_CL at the entry (then CR, OC, FC, Y): any change leaves ring mode
PFV_RCR	= PFV_RCL+4	; l
PFV_ROC	= PFV_RCR+4	; l
PFV_RC0	= PFV_ROC+4	; l the ring's first bitmap column
PFV_RSLK	= PFV_RC0+4	; l the ring slots' keys (16 rows x W l, chip)
PFV_RLST	= PFV_RSLK+4	; l the compose list (RGE_*)
PFV_RHSH	= PFV_RLST+4	; l the masks' hashes
PFV_RMSK	= PFV_RHSH+4	; l the masks (256 bytes: 16 lines x 8 plane rows)
PFV_RBUF	= PFV_RMSK+4	; l the ring (RG_LINES lines of PFV_RLB bytes, interleaved like the screen)
PFS_RENT	= PFV_RBUF+4	; l ring entries
PFS_RFAIL	= PFS_RENT+4	; l entry tries that did not fit
PFS_RREN	= PFS_RFAIL+4	; l renders in ring mode
PFS_RTILE	= PFS_RREN+4	; l ring tiles written
PFS_RWAIT	= PFS_RTILE+4	; l waits for a chain's end before a ring write
PFV_RM	= PFS_RWAIT+4	; w ring mode
PFV_RX	= PFV_RM+2	; w this render left ring mode: pf_shown answers none
PFV_RNX	= PFV_RX+2	; w leave at the next render (a window cell's FG changed)
PFV_RCOOL	= PFV_RNX+2	; w renders before the next entry try
PFV_CCM	= PFV_RCOOL+2	; w pf_alloc's entry mask (MAP_CC_ENTRIES - 1; RG_CC - 1 in ring mode)
PFV_RW	= PFV_CCM+2	; w the ring's width in words
PFV_RFC	= PFV_RW+2	; w PFV_FC at the entry
PFV_RY	= PFV_RFC+2	; w PFV_Y at the entry
PFV_RLB	= PFV_RY+2	; w a ring line's bytes (8 plane rows of 2 W)
PFV_RN	= PFV_RLB+2	; w window cells (the compose list's entries)
PFV_RI0	= PFV_RN+2	; w first window row
PFV_RI1	= PFV_RI0+2	; w last window row
PFV_RNM	= PFV_RI1+2	; w masks
PFV_RBAD	= PFV_RNM+2	; w pf_rmk: a decode failed
PFV_RYL	= PFV_RBAD+2	; w PF_XFG: lift mode entered by the Y lift's rule (the ring may enter; hw27 X2; a long for PFDATA's size)
PFD_RCH	= PFV_RYL+4	; 24 w per residue: bit i = the cell went through pf_chg in this render (no ring compose)
PFD_RROW	= PFD_RCH+48	; 16 w the tilemap row ring row q holds (-1: none)
PFD_RSER	= PFD_RROW+32	; 16 l the last render that composed from ring row q
PFD_RMB	= PFD_RSER+64	; 16 w a mask's words (pf_rmk), a tile's bank planes (pf_rtile)
PFV_PST	= PFD_RMB+32	; w P2: 0 no probe, 1 timing the choice, 2 timing the other mode
PFV_PCH	= PFV_PST+2	; w P2: the choice (1 ring mode, 0 not)
PFV_PN	= PFV_PCH+2	; w P2: renders into the probe's phase
PFV_PSTP	= PFV_PN+2	; w P2: this render a lift step (LMOVE before pf_rmode)
PFV_PT0	= PFV_PSTP+2	; l P2: r_now at the phase's first timed render
PFV_PTA	= PFV_PT0+4	; l P2: the choice's time for PRP_K renders (CCK)
PFV_PTB	= PFV_PTA+4	; l P2: the other mode's time (PRP_K renders, fewer on an early stop)
PFV_PDUE	= PFV_PTB+4	; l P2: ST_FRAMES when the next probe is due
PFV_PLST	= PFV_PDUE+4	; l P2: ST_FRAMES at the last lift render
PFS_RPRB	= PFV_PLST+4	; l P2: probes done
PFS_RSW	= PFS_RPRB+4	; l P2: choice changes
PFS_RABT	= PFS_RSW+4	; l P2: probes aborted
PFV_PIV	= PFS_RABT+4	; w P2: frames from this probe to the next
PFV_PPN	= PFV_PIV+2	; w P2: timed renders at the last decision
PFD_SIZE	= PFV_PPN+2
	else
PFD_SIZE	= PFD_SZ0
	endc
	ifeq	M3_DEBUGPAL		; M3 S3 (m3s3i2b): D6's copy of ARC_PALETTE as of the last snapshot (r_pal); pf_init leaves it
PFD_PPAL	=	PFD_SIZE
PFD_PDM		= PFD_PPAL+PAL2BANK_SIZE*32 ; 2 w dirty banks of BUF_A, BUF_B (bit b: bank b's colour words must be converted)
PFD_PCV		= PFD_PDM+4		; 2 x 16 b per buffer and bank: slot + 1 whose current colours the block holds, 0: none
PFD_PRG		= PFD_PCV+2*16		; m3s3i3: 16 b per bank: slot + 1 whose current colours the colour registers hold once the lists built so far have run, 0: none
PFD_PJE		= PFD_PRG+16		; 2 w per buffer: low word of its palette list's entry (first group to load), 0: no jump
	ifgt	PFD_PJE+4-MAP_PFDATA_SIZE
	fail	"pf.s: D6's palette copy and masks do not fit MAP_PFDATA"
	endc
	endc

	ifgt	PFD_SIZE-MAP_PFDATA_SIZE
	fail	"pf.s: PFDATA layout does not fit MAP_PFDATA"
	endc
	ifne	PFD_SIZE&3
	fail	"pf.s: PFDATA size must be a multiple of 4"
	endc
	ifne	MAP_CC_ENTRIES-512
	fail	"pf.s: the cell cache index assumes 512 entries"
	endc

; PF_NORM raw,p2boffset,scratch: raw VRAM long (attr << 16 | tile) -> cache key
; ((attr & $C0) | pal2bank[layer][attr & 15]) << 16 | tile & $3FFF. a5 = MAP_PFDATA.
PF_NORM	macro
	swap	\1
	moveq	#15,\3
	and.w	\1,\3
	move.b	PFV_P2B+\2(a5,\3.w),\3
	and.w	#$00c0,\1
	or.b	\3,\1
	swap	\1
	and.w	#$3fff,\1
	endm

; pf_alloc's entry mask (deferred 255, the lift ring: entries 0 .. RG_CC - 1 in ring mode)
PF_CCAND	macro
	ifd	PFRG
	and.w	PFV_CCM(a5),\1
	else
	and.w	#MAP_CC_ENTRIES-1,\1
	endc
	endm
PF_CCCNT	macro
	ifd	PFRG
	move.w	PFV_CCM(a5),\1
	else
	move.w	#MAP_CC_ENTRIES-1,\1
	endc
	endm
; PF_HASH k0,k1,k2,out,scratch: out.w = bucket (0 .. PF_HBUCKETS-1)
PF_HASH	macro
	move.l	\2,\4
	rol.l	#5,\4
	eor.l	\1,\4
	move.l	\3,\5
	rol.l	#7,\5
	eor.l	\5,\4
	move.l	\4,\5
	swap	\5
	eor.w	\5,\4
	move.w	\4,\5
	lsr.w	#7,\5
	eor.w	\5,\4
	and.w	#PF_HBUCKETS-1,\4
	endm

	cnop	0,4
; ================================================================ pf_init
; Once, from r_init (SR $2700). Clears PFDATA and the three bitmaps, sets up the views and the
; cell cache, and loads the M2 debug palette ($RGF, section 3.3) with the CPU.
pf_init:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	MAP_PFDATA,a5
	move.l	a5,a0
	move.w	#PFD_SIZE/4-1,d0
.cl:	clr.l	(a0)+
	dbf	d0,.cl
	ifd	PFRG
	move.w	#MAP_CC_ENTRIES-1,PFV_CCM(a5)
	endc
	lea	PFD_VIEWS(a5),a0
	move.l	#MAP_BMA_BASE,BV_BASE+PV_A*BV_SIZE(a0)
	move.w	#PV_A,BV_ID+PV_A*BV_SIZE(a0)
	move.l	#MAP_BMB_BASE,BV_BASE+PV_B*BV_SIZE(a0)
	move.w	#PV_B,BV_ID+PV_B*BV_SIZE(a0)
	move.l	#MAP_CLEAN_BASE,BV_BASE+PV_CLEAN*BV_SIZE(a0)
	move.w	#PV_CLEAN,BV_ID+PV_CLEAN*BV_SIZE(a0)
	ifnd	PF_SCN1OFF
	lea	pf_cst(pc),a1		; deferred 286: no lag
	clr.w	(a1)
	endc
	moveq	#3-1,d0
.vf:	move.w	#BVF_REBASED,BV_FLAGS(a0)
	lea	BV_SIZE(a0),a0
	dbf	d0,.vf
	move.w	#1,PFV_FIRST(a5)
	moveq	#-1,d0
	move.w	d0,PFV_R0(a5)
	move.w	d0,PFV_FDX(a5)
	move.w	d0,PFV_DYF(a5)
	move.l	#PF_INVALID,PFV_ORGX(a5)
	lea	PFD_CLEAN(a5),a0
	moveq	#24-1,d1
.cc:	move.l	#PF_INVALID,PCC_OWN(a0)
	addq.l	#PCC_SIZE,a0
	dbf	d1,.cc
	lea	PFD_HASH(a5),a0
	move.w	#PF_HBUCKETS-1,d1
.hb:	move.w	d0,(a0)+
	dbf	d1,.hb
	lea	PFD_CENT(a5),a0
	move.w	#MAP_CC_ENTRIES-1,d1
.ce:	move.l	d0,CE_K0(a0)		; free
	lea	CE_SIZE(a0),a0
	dbf	d1,.ce
	ifd	PF_TEC			; deferred 255: the TE cache, every tag free (-1)
	ifd	PF_TEC_BASE
	move.l	#PF_TEC_BASE,d1		; pftest
	move.l	#PF_TEC,d2
	else
	move.l	ca_tec(pc),d1		; lift6: a larger cache from the file cache's block (load.s ca_init)
	move.l	ca_tec+4(pc),d2
	bne.s	.tb
	move.l	#PF_TEC,d2		; else PF_TEC sets after the bank area (load.s BA_END = BANK_FAST; m2.py FAST_ALLOC)
	move.l	STATUS+ST_FBASE,d1
	beq.s	.tn
	add.l	#FAST_BLOCK-FAST_HAL+BANK_FAST,d1
.tb:
	endc
	move.l	d1,PFV_TEC(a5)
	move.l	d1,a0
	subq.w	#1,d2
	move.w	d2,PFV_TEM(a5)		; the set mask
	moveq	#1,d3			; the flips' shift: 1 up to 512 sets, bits - 8 above
	move.w	d2,d4
	lsr.w	#8,d4
	lsr.w	#1,d4
	bra.s	.te
.tf:	addq.w	#1,d3
	lsr.w	#1,d4
.te:	bne.s	.tf
	move.w	d3,PFV_TES(a5)
.tc:	move.l	d0,(a0)+
	dbf	d2,.tc
	move.l	a0,PFV_TEL(a5)		; the lines
.tn:
	endc
	lea	MAP_BMA_END,a0		; the three bitmaps, slack included
	bsr	pf_clear
	lea	MAP_BMB_END,a0
	bsr	pf_clear
	lea	MAP_CLEAN_END,a0
	bsr	pf_clear
	bsr	pf_setpal
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; a0 = end of a 104 KB bitmap region: clears it backwards
pf_clear:
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d2
	moveq	#0,d3
	moveq	#0,d4
	moveq	#0,d5
	moveq	#0,d6
	move.l	d0,a1
	move.w	#MAP_BMA_SIZE/32-1,d7
.c:	movem.l	d0-d6/a1,-(a0)
	dbf	d7,.c
	rts

; The M2 debug palette: colour register v = $RGF with R = v >> 4, G = v & 15, blue 15
; (BPLCON3 bank select, LOCT 0). Leaves BPLCON3 = DISP_BPLCON3.
pf_setpal:
	lea	CUSTOM,a6
	moveq	#0,d2			; v
	moveq	#8-1,d3
.bank:	move.w	d2,d0
	lsl.w	#8,d0			; bank (v >> 5) into bits 15-13
	and.w	#$e000,d0
	or.w	#DISP_BPLCON3&$1dff,d0
	move.w	d0,BPLCON3(a6)
	lea	COLOR00(a6),a0
	moveq	#32-1,d4
.c:	move.w	d2,d0
	lsr.w	#4,d0
	lsl.w	#8,d0			; R = v >> 4
	move.w	d2,d1
	and.w	#15,d1
	lsl.w	#4,d1			; G = v & 15
	or.w	d1,d0
	or.w	#$f,d0			; B = 15
	ifeq	M3_DEBUGPAL
	moveq	#0,d0			; M3 S3 (m3s3i3): black until the palette lists load
	endc
	move.w	d0,(a0)+
	addq.w	#1,d2
	dbf	d4,.c
	dbf	d3,.bank
	move.w	#DISP_BPLCON3,BPLCON3(a6)
	rts

; ================================================================ pf_view
; d0.w = PV_A / PV_B / PV_CLEAN. Out: a0 = view.
pf_view:
	move.l	d0,-(sp)
	and.l	#3,d0
	cmp.w	#PV_CLEAN,d0
	bls.s	.ok
	moveq	#PV_CLEAN,d0
.ok:	lsl.w	#5,d0			; x BV_SIZE (32)
	lea	MAP_PFDATA+PFD_VIEWS,a0
	add.l	d0,a0
	move.l	(sp)+,d0
	rts

; ================================================================ pf_snap
; a0 = r_snap (scroll, SN_LIST filled). Copies both VRAM pages into the shadow set SN_LIST and
; sets SN_FGVRAM / SN_BGVRAM; sets SNF_MODEMISS, SNF_FGYOFF and the scene hint SNF_SCENE (a full
; redraw is due: new vertical origin, FG offset or pal2bank of FG / BG). Other flags are kept.
pf_snap:
	movem.l	d0-d7/a1-a6,-(sp)
	lea	MAP_PFDATA,a5
	addq.l	#1,PFS_SNAPS(a5)
	ifne	PF_SHADOW
	moveq	#0,d0
	move.w	SN_LIST(a0),d0
	cmp.w	#MAP_PIECE_LISTS-1,d0
	bls.s	.set
	moveq	#0,d0
.set:	moveq	#13,d1
	lsl.l	d1,d0			; x MAP_VSHADOW_SET (8,192)
	add.l	#MAP_VSHADOW_0,d0
	move.l	d0,a1
	move.l	a1,SN_FGVRAM(a0)
	ifeq	PF_SHADOW-2
	move.w	SN_FGY(a0),d0		; FG: 18 rows from the row above the window's first FG row
	sub.w	#16,d0			; (pf composes FG rows from ((R0 + dy) >> 4) on, 17 rows)
	moveq	#18-1,d6
	lea	MAP_ARC_FGVRAM,a2
	bsr	pf_copyrows
	ifd	PF_BANDS
	bsr	pf_bands
	endc
	lea	$1000(a1),a1
	move.l	a1,SN_BGVRAM(a0)
	move.w	SN_BGY(a0),d0		; BG: 16 rows from the window's first BG row
	moveq	#16-1,d6
	lea	MAP_ARC_BGVRAM,a2
	bsr	pf_copyrows
	else
	lea	MAP_ARC_FGVRAM,a2
	bsr	pf_copy4k		; a1 += 4096
	move.l	a1,SN_BGVRAM(a0)
	lea	MAP_ARC_BGVRAM,a2
	bsr	pf_copy4k
	endc
	else
	clr.l	SN_FGVRAM(a0)
	clr.l	SN_BGVRAM(a0)
	endc
	ifd	C1RP
	move.l	d0,-(sp)	; (C1RP, r_c1xs) part 4 = the VRAM copies (r_main.s)
	moveq	#4,d0
	jsr	r_c1xs
	move.l	(sp)+,d0
	endc
	move.w	SN_FLAGS(a0),d2
	and.w	#~(SNF_MODEMISS|SNF_SCENE|SNF_FGYOFF),d2
	move.w	SN_FGX(a0),d0
	sub.w	SN_BGX(a0),d0
	moveq	#15,d1
	and.w	d0,d1
	beq.s	.f1
	or.w	#SNF_MODEMISS,d2
.f1:	and.w	#$1f0,d0
	ifd	PF_XFG
	tst.w	PFV_LIFT(a5)		; FG-grid mode: an X step of the offset recomposes some cells only
	bne.s	.f2
	endc
	cmp.w	PFV_FDX(a5),d0
	beq.s	.f2
	or.w	#SNF_SCENE,d2
.f2:	move.w	SN_FGY(a0),d0
	sub.w	SN_BGY(a0),d0
	and.w	#511,d0
	cmp.w	PFV_DYF(a5),d0
	beq.s	.f3
	or.w	#SNF_SCENE,d2
.f3:	and.w	#15,d0
	beq.s	.f4
	or.w	#SNF_FGYOFF,d2
.f4:	move.w	SN_BGY(a0),d0
	addq.w	#8,d0
	and.w	#$1f0,d0
	cmp.w	PFV_R0(a5),d0
	beq.s	.f5
	or.w	#SNF_SCENE,d2
.f5:	move.l	SN_P2B(a0),d0		; pal2bank (FG, BG) changed: pf_prepare redraws
	bne.s	.f5p			; M3 S1: the snapshot's table; 0: the export's
	move.l	#MAP_R_EXPORT+EX_PAL2BANK,d0
.f5p:	move.l	d0,a2
	lea	PFV_P2B(a5),a3
	moveq	#32/4-1,d0
.f6:	cmpm.l	(a2)+,(a3)+
	dbne	d0,.f6
	beq.s	.f7
	or.w	#SNF_SCENE,d2
.f7:	move.w	d2,SN_FLAGS(a0)
	movem.l	(sp)+,d0-d7/a1-a6
	rts

	ifeq	PF_SHADOW-2
; d0.w = layer scroll y, d6 = rows - 1, a2 = layer VRAM, a1 = its shadow: copies the tilemap rows
; from ((8 + d0) >> 4) & 31 on (128 bytes each, wrapping at row 31). a1, a2 unchanged.
pf_copyrows:
	movem.l	d0-d7/a0-a4,-(sp)
	addq.w	#8,d0
	lsr.w	#4,d0
	and.w	#31,d0
	move.w	d0,d7			; d7 = row
	move.l	a1,a4			; a4 = shadow base
.r:	move.w	d7,d0
	lsl.w	#7,d0
	lea	(a2,d0.w),a3
	lea	(a4,d0.w),a0
	movem.l	(a3)+,d0-d5/a1		; 7 longs (a1 reused as data)
	movem.l	d0-d5/a1,(a0)
	movem.l	(a3)+,d0-d5/a1
	movem.l	d0-d5/a1,28(a0)
	movem.l	(a3)+,d0-d5/a1
	movem.l	d0-d5/a1,56(a0)
	movem.l	(a3)+,d0-d5/a1
	movem.l	d0-d5/a1,84(a0)
	movem.l	(a3)+,d0-d3
	movem.l	d0-d3,112(a0)		; 4 x 28 + 16 = 128 bytes
	addq.w	#1,d7
	and.w	#31,d7
	dbf	d6,.r
	movem.l	(sp)+,d0-d7/a0-a4
	rts
	ifd	PF_BANDS
; The title logo's slide (deferred 124, hw23's X1 b; the attract's step 6, arcade $001EC8: A5+$1B0 = 6). The game
; shows the FG at -d and at +d in alternate frames (d = A5+$3E6 = $D0, $C8 .. 8; $001EE2 / $001EF0), so on the arcade
; the logo comes in from below and from above at once, each view 30 times a second. The port draws far fewer pictures
; than frames (one view a picture: the logo jumped between the two edges), so each picture carries BOTH WHOLE views
; (decisions 103, 106; a first form cut them into alternate 16-px columns), in faded colours as the eye gets them on the
; arcade (r_main.s r_fdq / r_fdb: the logo's palette mixed with the wall's colour): the views are 2d px = d/8 tile rows apart,
; and the logo's layer is empty (cells of 0) around the logo, so every empty cell of the snapshot's own view takes the
; other view's cell from the live tilemap, d/8 rows away. Where the two overlap (the last steps) the snapshot's own
; view lies on top. Outside the slide (A5+$1B0, cleared by $001A1C when the attract is left; FGY and A5+$3E6 must agree):
; nothing. a0 = the snapshot, a1 = its FG shadow, a2 = the live FG tilemap, d0 = SN_FGY - 16, d6 = rows - 1 (as
; pf_copyrows got them); every register is kept.
pf_bands:
	movem.l	d0-d2/d6/a3-a4,-(sp)
	bsr.s	pf_slq
	beq.s	.x
	lsl.w	#4,d1			; d/8 rows of 128 bytes = 16 d bytes (signed)
	addq.w	#8,d0
	lsr.w	#4,d0
	and.w	#31,d0
	lsl.w	#7,d0			; the first copied row's byte offset
.r:	move.w	d0,d2
	add.w	d1,d2
	and.w	#$f80,d2		; the other view's row
	lea	(a2,d2.w),a3
	lea	(a1,d0.w),a4
	moveq	#32-1,d2
.c:	tst.l	(a4)+			; a cell of this view: kept
	bne.s	.k
	move.l	(a3),-4(a4)		; an empty one: the other view's cell
.k:	addq.l	#4,a3
	dbf	d2,.c
	add.w	#128,d0
	and.w	#$f80,d0
	dbf	d6,.r
.x:	movem.l	(sp)+,d0-d2/d6/a3-a4
	rts

; pf_slq: does the title logo slide in this snapshot? In: d0 = the snapshot's SN_FGY - 16. Out: d1 = 0 and Z set: no;
; else d1 = the other view's distance, signed (+d: the snapshot holds the -d view). Uses d2, a3. (Also r_main.s r_fdq:
; the logo's faded colours while it slides.)
pf_slq:	lea	MAP_GAME_WRAM,a3
	cmp.w	#6,$1b0(a3)
	bne.s	.n
	move.w	d0,d1
	add.w	#16+8,d1
	and.w	#511,d1			; the game's FGY (9 bits)
	beq.s	.n
	move.w	$3e6(a3),d2
	cmp.w	#256,d1			; FGY = -d: the +d view is d/8 rows on
	bhs.s	.a
	subq.w	#8,d1			; FGY = +d (d - 8 in $3E6 by now): the -d view is d/8 rows back
	cmp.w	d1,d2
	bne.s	.n
	addq.w	#8,d1
	neg.w	d1
	rts
.a:	sub.w	#512,d1
	neg.w	d1			; d
	cmp.w	d1,d2
	beq.s	.y
.n:	moveq	#0,d1
.y:	tst.w	d1
	rts
	endc
	endc

; a2 = source, a1 = destination: copies 4,096 bytes, advances both
pf_copy4k:
	moveq	#4096/32-1,d7
.c:	movem.l	(a2)+,d0-d6/a3
	movem.l	d0-d6/a3,(a1)
	lea	32(a1),a1
	dbf	d7,.c
	rts

	ifnd	AL_XWOFF
; ================================================================ pf_xwin
; deferred 265: the windows the palette allocator counts (r_main.s r_alloc: al_pres, al_layer; al_r3g: al_cmk and its
; held masks) = the columns pf_prepare will show for this snapshot, which are not always the snapshot's own scroll: the
; offset layer is shown on the grid layer's cells. BG grid (PFV_LIFT 0): the BG from BGX, the FG from FGX - c,
; c = (FGX - BGX) & 15 (PFV_FC rounds down). FG grid (PF_XFG's mode for X): the FG from FGX, the BG from FGX + its
; offset to the nearest cell or to PF_XSUB's step. Without PF_XFG the x-lock shows both s = c px right while PFD_XL
; is set (XL changes only where c = 0; the first render has s = 0). r_alloc runs before pf_prepare: with PF_XFG this
; render's mode is asked from pf_prepare's own step (.xgm) and rounding (.xrn), and the step's counts are put back
; (PFV_RYL is not: the real step writes the same on the same path). PFV_INVAL, not final here, only decides a leave,
; which needs c = 0, where both modes show the same columns.
; a0 = r_snap, a1 = AL (MAP_TINDEX + AL_BASE). Sets AL_WIN: BG x.w y.w, FG x.w y.w. Trashes d0-d4/a2/a5.
pf_xwin:
	lea	MAP_PFDATA,a5
	move.l	SN_BGX(a0),AL_WIN(a1)
	move.l	SN_FGX(a0),AL_WIN+4(a1)
	ifd	PF_XFG
	move.l	PFD_XGQ(a5),-(sp)	; the step's counts: XGQ, XGR, XGM, and XC
	move.b	PFD_XC(a5),-(sp)
	move.w	PFV_LIFT(a5),d2
	bsr	pf_prepare\.xgm	; d2 = this render's mode (a dry run)
	move.w	SN_FGX(a0),d0
	sub.w	SN_BGX(a0),d0
	tst.w	d2
	bne.s	.fg
	and.w	#15,d0			; BG grid: the FG c px left of its scroll
	neg.w	d0
	lea	AL_WIN+4(a1),a2
	bra.s	.st
.fg:	neg.w	d0			; FG grid: the BG at its rounded offset from the FG
	ifd	PF_XSUB
	move.w	SN_BGY(a0),d3
	move.w	SN_FGY(a0),d4
	bsr	pf_prepare\.xrn	; d0 = the offset: the cells and PF_XSUB's px (the stepped PFD_XC read)
	else
	addq.w	#8,d0
	and.w	#$1f0,d0
	endc
	lea	AL_WIN(a1),a2
.st:	add.w	SN_FGX(a0),d0
	and.w	#511,d0
	move.w	d0,(a2)
	move.b	(sp)+,PFD_XC(a5)
	move.l	(sp)+,PFD_XGQ(a5)
	else
	move.w	SN_FGX(a0),d0
	sub.w	SN_BGX(a0),d0
	and.w	#15,d0			; c
	sub.w	d0,AL_WIN+4(a1)		; the FG c px left of its scroll
	ifnd	PF_XOFF
	tst.b	PFD_XL(a5)		; the x-lock: both s = c px right
	beq.s	.st
	tst.w	PFV_FIRST(a5)
	bne.s	.st
	add.w	d0,AL_WIN(a1)
	add.w	d0,AL_WIN+4(a1)
.st:
	endc
	and.w	#511,AL_WIN(a1)
	and.w	#511,AL_WIN+4(a1)
	endc
	rts
	endc
	ifd	AL_XWP
; pf_xwp (deferred 265, measuring builds only: --define AL_XWP): per render, the columns shown (pf_prepare's own state:
; the grid layer's X; the offset layer's = that + PFV_FC cells + PFD_XOF's px) against the columns the allocator
; counted (AL_WIN; AL_XWOFF: the snapshot's scroll). 8 words at MAP_R_STATS + 108: renders; with (FGX - BGX) & 15 <> 0;
; in FG-grid mode among them; BG, FG: a shown column not counted; BG, FG: a palette (al_pres over the snapshot's VRAM)
; in the shown window and not in the counted one; layer-renders whose shown and counted column sets differ.
pf_xwp:	movem.l	d0-d7/a0-a6,-(sp)
	lea	MAP_R_STATS+108,a3
	addq.w	#1,(a3)
	move.w	#$8000,d3		; v265b: this render's record (flags: 15 written, 0 c <> 0, 1 FG-grid)
	move.w	SN_FGX(a0),d0
	sub.w	SN_BGX(a0),d0
	and.w	#15,d0
	beq.s	.c0
	addq.w	#1,2(a3)
	addq.w	#1,d3
	tst.w	PFV_LIFT(a5)
	beq.s	.c0
	addq.w	#1,4(a3)
	addq.w	#2,d3
.c0:	move.l	PFV_LOG(a5),d0		; v265b: into the RL record's tail (+104..+125: zero outside R_PHASES builds)
	bne.s	.rp
	move.l	#MAP_R_STATS+64-104,d0	; no record: the stats block's free +64..+85
.rp:	move.l	d0,a1
	move.w	d3,120(a1)
	move.w	PFV_FC(a5),122(a1)
	ifd	PF_XSUB
	move.w	PFD_XOF(a5),124(a1)
	endc
	move.w	SN_BGY(a0),116(a1)
	move.w	SN_FGY(a0),118(a1)
	clr.l	112(a1)
	move.w	SN_BGX(a0),d6
	tst.w	PFV_LIFT(a5)
	beq.s	.g
	move.w	SN_FGX(a0),d6
.g:
	ifnd	PF_XOFF
	add.w	PFD_XS(a5),d6		; the x-lock's shift (0 with PF_XFG)
	endc
	move.w	PFV_FC(a5),d7
	lsl.w	#4,d7
	add.w	d6,d7
	ifd	PF_XSUB
	moveq	#15,d0
	and.w	PFD_XOF(a5),d0
	add.w	d0,d7
	endc
	and.w	#511,d6			; d6 = the grid layer's shown X, d7 = the offset layer's
	and.w	#511,d7
	tst.w	PFV_LIFT(a5)
	beq.s	.ns
	exg	d6,d7
.ns:	move.w	d7,-(sp)		; d6 = BG shown, (sp) = FG shown
	move.w	d6,104(a1)		; v265b: BG shown, FG shown
	move.w	d7,108(a1)
	ifnd	AL_XWOFF
	move.w	MAP_TINDEX+AL_BASE+AL_WIN,d5
	else
	move.w	SN_BGX(a0),d5
	endc
	move.w	d5,106(a1)		; v265b: BG counted
	move.w	SN_BGY(a0),d4
	move.l	PFV_BGV(a5),a2
	lea	6(a3),a4
	lea	10(a3),a6
	bsr.s	.ly
	move.w	(sp)+,d6
	ifnd	AL_XWOFF
	move.w	MAP_TINDEX+AL_BASE+AL_WIN+4,d5
	else
	move.w	SN_FGX(a0),d5
	endc
	move.w	d5,110(a1)		; v265b: FG counted
	move.w	SN_FGY(a0),d4
	move.l	PFV_FGV(a5),a2
	lea	8(a3),a4
	lea	12(a3),a6
	bsr.s	.ly
	movem.l	(sp)+,d0-d7/a0-a6
	rts
; one layer: d6 = shown X, d5 = counted X, d4 = scroll Y, a2 = VRAM page, a4 / a6 -> its two counters
.ly:	move.w	d6,d0
	move.w	d5,d1
	move.w	d0,d2
	add.w	#319,d2
	lsr.w	#4,d2			; shown last column
	lsr.w	#4,d0			; shown first
	move.w	d1,d3
	add.w	#319,d3
	lsr.w	#4,d3
	lsr.w	#4,d1			; counted first
	sub.w	d1,d3			; counted columns - 1
	sub.w	d1,d0
	and.w	#31,d0			; shown first, from the counted first
	sub.w	d1,d2
	and.w	#31,d2			; shown last, from the counted first
	cmp.w	d3,d0
	bhi.s	.lu
	cmp.w	d3,d2
	bhi.s	.lu
	tst.w	d0
	bne.s	.ld
	cmp.w	d3,d2
	beq.s	.lx
.ld:	addq.w	#1,14(a3)		; counted wider than shown
.lx:	rts
.lu:	addq.w	#1,14(a3)
	addq.w	#1,(a4)			; a shown column not counted
	movem.l	d4-d6/a3-a6,-(sp)
	move.w	d6,d3
	bsr	al_pres			; the shown window's palettes
	movem.l	(sp),d4-d6/a3-a6
	move.w	d2,d7
	move.w	d5,d3
	bsr	al_pres			; the counted window's
	movem.l	(sp)+,d4-d6/a3-a6
	not.w	d2
	and.w	d7,d2
	beq.s	.lx
	addq.w	#1,(a6)			; a palette only in the part not counted
	suba.l	a3,a6			; v265b: 10 (BG) / 12 (FG) -> the record's +112 / +114: the palettes' mask
	move.w	d2,102(a1,a6.l)
	rts
	endc

; ================================================================ pf_prepare
; a0 = r_snap, a1 = target view (PV_A or PV_B). Plans the render: world X, rebase, window diff,
; group 1 (cells into the clean background), the target's copies (group 4, emitted by pf_emit)
; and its dirty list. Out: a2 = dirty list (PD_*): the group-4 copies, PDF_ALL on a full redraw.
pf_prepare:
	movem.l	d0-d7/a0-a1/a3-a6,-(sp)
	lea	MAP_PFDATA,a5
	move.l	a0,PFV_SNAP(a5)
	move.l	a1,PFV_VIEW(a5)
	move.l	MAP_R_STATS+RT_CURLOG,PFV_LOG(a5)
	addq.l	#1,PFV_SERIAL(a5)
	addq.l	#1,PFS_RENDERS(a5)
	move.w	PFV_OFF(a5),PFV_LOFF(a5) ; deferred 255 (c): the records' OFF (pf_shown)
	ifd	PF_XSUB
	move.w	PFD_XOF(a5),PFD_LXO(a5)
	endc
	ifnd	PF_NOC			; lift8: the bench (level 1, no lifts): no pf_shep, no lift-path measure
	bsr	pf_shep			; lift5: PFD_SHI cleared when PFV_SERIAL >> 6 changes
	ifnd	PF_NOLP
	tst.w	PFV_LMOVE(a5)		; lift7 (a): the last render a lift step (its flags and counts still here)?
	beq.s	.l7k
	tst.w	PFV_INVAL(a5)
	bne.s	.l7k
	tst.w	PFV_LIFT(a5)
	beq.s	.l7k
	tst.b	PFV_LOK(a5)
	beq.s	.l7m
	addq.b	#1,PFV_LCNT(a5)		; on the lift path: one measured step after 16
	cmp.b	#16,PFV_LCNT(a5)
	blo.s	.l7k
	clr.w	PFV_LOK(a5)		; LOK, LCNT
	bra.s	.l7k
.l7m:	move.w	PFV_CMISS(a5),d0	; measured: the lift path while misses >= 15/16 of the accesses (a lost
	lsl.w	#4,d0			; hit costs a compose, a lift-path miss saves ~190 c)
	move.w	PFV_CACC(a5),d1
	move.w	d1,d2
	lsl.w	#4,d1
	sub.w	d2,d1
	cmp.w	d1,d0
	shs	PFV_LOK(a5)
	endc				; PF_NOLP
	endc				; PF_NOC (PFV_LOK stays 0)
.l7k:
	clr.l	PFV_CCK(a5)
	clr.l	PFV_PFWORDS(a5)
	clr.l	PFV_NCLEAN(a5)		; NCLEAN, CACC
	clr.l	PFV_CMISS(a5)		; CMISS, NCOLS
	clr.w	PFV_NCCOPY(a5)
	clr.l	PFV_INVAL(a5)		; INVAL, FULL
	moveq	#-1,d0
	move.l	d0,PFV_LK2(a5)		; lift7 (b2): no memo across renders
	move.w	BV_ID(a1),d1
	cmp.w	#PV_B,d1
	bhi.s	.nob
	move.w	d1,d0
.nob:	move.w	d0,PFV_BUF(a5)
	move.l	SN_P2B(a0),d0		; M3 S1: the snapshot's pal2bank; 0: the export's
	bne.s	.p2t
	move.l	#MAP_R_EXPORT+EX_PAL2BANK,d0
.p2t:	move.l	d0,a2			; pal2bank of the FG and BG layers. A change
	ifd	PF_P2BFULL		; (the path before deferred 274, for A/B measuring)
	lea	PFV_P2B(a5),a3		; redraws everything: the clean background has the banks
	moveq	#32/4-1,d0		; baked into its cells and keeps raw VRAM as its keys, so
	moveq	#0,d1			; its diff cannot see it (M3). Cache keys hold the bank:
.p2b:	move.l	(a2)+,d2		; cached cells stay valid.
	cmp.l	(a3),d2
	beq.s	.p2s
	move.l	d2,(a3)
	moveq	#1,d1
.p2s:	addq.l	#4,a3
	dbf	d0,.p2b
	tst.w	d1
	beq.s	.p2n
	move.w	#1,PFV_INVAL(a5)
	addq.l	#1,PFS_P2B(a5)
.p2n:
	else
	; Deferred 274: the clean background has the banks baked into its cells and keeps raw VRAM as its keys, so
	; its diff cannot see a change (M3); cache keys hold the bank: cached cells stay valid. In lift / FG-grid
	; mode a change redraws everything (the records' keys feed pf_shown). Else only the cells that use a moved
	; palette are composed again: d1 = the entries that changed (bit n: FG palette n, bit 16 + n: BG palette
	; n), kept on the stack for .pm (before pf_clean, once this render's window is known).
	lea	32(a2),a2
	lea	PFV_P2B+32(a5),a3
	moveq	#32-1,d0
	moveq	#0,d1
.p2b:	move.b	-(a2),d2
	cmp.b	-(a3),d2
	beq.s	.p2s
	move.b	d2,(a3)
	bset	d0,d1
.p2s:	dbf	d0,.p2b
	tst.l	d1
	beq.s	.p2n
	addq.l	#1,PFS_P2B(a5)
	tst.w	PFV_LIFT(a5)
	beq.s	.p2n
	move.w	#1,PFV_INVAL(a5)
.p2n:	move.l	d1,-(sp)
	endc
	move.l	SN_BGVRAM(a0),d0	; VRAM: the snapshot's shadow, else live VRAM
	bne.s	.bv
	move.l	#MAP_ARC_BGVRAM,d0
.bv:	move.l	d0,PFV_BGV(a5)
	move.l	SN_FGVRAM(a0),d0
	bne.s	.fv
	move.l	#MAP_ARC_FGVRAM,d0
.fv:	move.l	d0,PFV_FGV(a5)
	; ---- lift mode (deferred 255): FG scroll and BG X as in the last render, (FGX - BGX) & 15 = 0
	; and BG Y moved: the clean background takes the FG's grid (enter / stay); FG or BG X moved:
	; leave. Each change of mode redraws everything.
	clr.w	PFV_LMOVE(a5)
	move.w	PFV_LIFT(a5),d2
	ifd	PF_XFG
	; PF_XFG (deferred 271): FG-grid mode also for X. Entered by the Y lift's rule, by two BG X steps under a
	; still FG (an autoscroll: 4b's deck; the x-lock's count, the x-lock itself is off) and by a 16-px step of the
	; layers' X offset while they move against each other (a parallax scroll: 4a's pier; that render redraws
	; everything anyway). In it the window follows the FG's X (the FG exact, the BG on the FG's grid to the nearest
	; cell) and an X step of the BG shows in the cells' keys (pf_cdiff: the non-opaque cells whose BG tile differs;
	; no full redraw, no full copies). Left where a full redraw comes anyway (pal2bank) with the layers quiet for 16
	; renders and aligned in X; and by the first render.
	ifnd	AL_XWOFF
	bsr.s	.xgm			; deferred 265: the mode's step is a routine: pf_xwin (the palette allocator's windows)
	bra	.lset			; asks it first for this snapshot and puts its counts back. Out: d2 = the mode
.xgm:
	endc
	sf	PFD_XGM(a5)
	tst.w	PFV_FIRST(a5)
	beq.s	.xg1
	moveq	#0,d2
	clr.l	PFD_XGQ(a5)		; XGQ, XGR, XGM
	clr.b	PFD_XC(a5)
	bra	.xgx
.xg1:	move.w	SN_FGX(a0),d0		; the layers' motion against each other since the last render
	sub.w	SN_BGX(a0),d0
	move.w	PFV_LFGX(a5),d1
	sub.w	PFV_LBGX(a5),d1
	eor.w	d0,d1
	and.w	#511,d1
	beq.s	.xgy
	clr.w	PFD_XGQ(a5)		; in X: the streak counts up (to 255)
	addq.b	#1,PFD_XGR(a5)
	bne.s	.xgc
	subq.b	#1,PFD_XGR(a5)
	bra.s	.xgc
.xgy:	clr.b	PFD_XGR(a5)
	move.w	SN_FGY(a0),d0
	sub.w	SN_BGY(a0),d0
	move.w	PFV_LFGY(a5),d1
	sub.w	PFV_LBGY(a5),d1
	eor.w	d0,d1
	and.w	#511,d1
	beq.s	.xgs
	clr.w	PFD_XGQ(a5)		; in Y only
	bra.s	.xgc
.xgs:	addq.w	#1,PFD_XGQ(a5)		; a quiet render (the count saturates)
	bne.s	.xgc
	subq.w	#1,PFD_XGQ(a5)
.xgc:	move.w	SN_FGX(a0),d0		; the x-lock's count: BG X steps under a still FG (0..2)
	cmp.w	PFV_LFGX(a5),d0
	beq.s	.xg2
	clr.b	PFD_XC(a5)		; FG X moved
	bra.s	.xg3
.xg2:	move.w	SN_BGX(a0),d0
	and.w	#511,d0
	cmp.w	PFV_LBGX(a5),d0
	beq.s	.xg3
	cmp.b	#2,PFD_XC(a5)
	beq.s	.xg3
	addq.b	#1,PFD_XC(a5)
.xg3:	tst.w	d2
	beq.s	.xg5
	tst.w	PFV_INVAL(a5)		; in FG-grid mode: left only where this render redraws everything anyway
	beq	.xgx
	cmp.w	#16,PFD_XGQ(a5)
	blo	.xgx
	move.w	SN_FGX(a0),d0
	sub.w	SN_BGX(a0),d0
	and.w	#15,d0
	bne	.xgx
	moveq	#0,d2
	clr.b	PFD_XC(a5)
	bra	.xgx
.xg5:	cmp.b	#2,PFD_XC(a5)		; enter: an autoscroll under a still FG
	beq.s	.xgon
	cmp.b	#2,PFD_XGR(a5)		; enter: a 16-px step of the X offset in a parallax scroll
	blo.s	.xgl
	move.w	SN_FGX(a0),d0
	sub.w	SN_BGX(a0),d0
	and.w	#$1f0,d0
	cmp.w	PFV_FDX(a5),d0
	bne.s	.xgon
.xgl:	move.l	SN_FGX(a0),d0		; enter: the Y lift's rule (as without PF_XFG)
	cmp.l	PFV_LFGX(a5),d0
	bne.s	.xgx
	swap	d0
	sub.w	SN_BGX(a0),d0
	and.w	#15,d0
	bne.s	.xgx
	move.w	SN_BGX(a0),d0
	and.w	#511,d0
	cmp.w	PFV_LBGX(a5),d0
	bne.s	.xgx
	move.w	SN_BGY(a0),d0
	cmp.w	PFV_LBGY(a5),d0
	beq.s	.xgx
	ifd	PFRG
	move.w	#1,PFV_RYL(a5)	; the Y lift's rule: the ring may enter
	bra.s	.xgo
	endc
.xgon:
	ifd	PFRG
	clr.w	PFV_RYL(a5)	; an autoscroll or a parallax step (4's deck, pier): no ring (hw27 X2)
.xgo:
	endc
	moveq	#1,d2
.xgx:
	ifnd	AL_XWOFF
	rts
	endc
	else
	tst.w	PFV_FIRST(a5)
	bne.s	.lno
	move.l	SN_FGX(a0),d0		; FGX, FGY
	cmp.l	PFV_LFGX(a5),d0
	bne.s	.lno
	swap	d0
	sub.w	SN_BGX(a0),d0
	and.w	#15,d0
	bne.s	.lno
	move.w	SN_BGX(a0),d0
	and.w	#511,d0
	cmp.w	PFV_LBGX(a5),d0
	bne.s	.lno
	move.w	SN_BGY(a0),d0
	cmp.w	PFV_LBGY(a5),d0
	beq.s	.lset
	moveq	#1,d2
	bra.s	.lset
.lno:	moveq	#0,d2
	endc
.lset:	cmp.w	PFV_LIFT(a5),d2
	beq.s	.lsm
	move.w	d2,PFV_LIFT(a5)
	move.w	#1,PFV_INVAL(a5)
	ifd	PF_XFG
	st	PFD_XGM(a5)		; the grid layer changed: the X unwrap restarts
	endc
.lsm:
	ifnd	PF_XOFF
	ifnd	PF_XFG			; (PF_XFG: no x-lock; PFD_XS stays 0)
	; ---- deferred 256: x-lock. The window may sit s = (FGX - BGX) & 15 = c px right of the BG's
	; unwrapped X (FG exact, the BG c px off): s = 0 off, c on. XL changes only where c = 0 (no jump):
	; on after two BG X steps under a still FG (an autoscroll, 4b's ship deck; a camera stop's one-frame
	; BG lag is not one), off once the FG X has moved.
	moveq	#0,d0
	move.w	PFD_XS(a5),d0
	sub.l	d0,PFV_WX(a5)		; back to the BG's unwrapped X
	tst.w	PFV_FIRST(a5)
	beq.s	.x1
	clr.l	PFD_XL(a5)		; first render: XL, XC, XS = 0
	bra.s	.xe
.x1:	move.w	SN_FGX(a0),d0
	cmp.w	PFV_LFGX(a5),d0
	beq.s	.xf
	clr.b	PFD_XC(a5)		; FG X moved
	bra.s	.xc
.xf:	move.w	SN_BGX(a0),d0
	and.w	#511,d0
	cmp.w	PFV_LBGX(a5),d0
	beq.s	.xc
	cmp.b	#2,PFD_XC(a5)
	beq.s	.xc
	addq.b	#1,PFD_XC(a5)		; a BG X step under a still FG
.xc:	moveq	#0,d1
	move.w	SN_FGX(a0),d1
	sub.w	SN_BGX(a0),d1
	and.w	#15,d1			; c
	bne.s	.xn
	cmp.b	#2,PFD_XC(a5)		; aligned: decide
	seq	PFD_XL(a5)
	bra.s	.xs
.xn:	tst.b	PFD_XL(a5)
	bne.s	.xs
	moveq	#0,d1
.xs:	move.w	d1,PFD_XS(a5)
.xe:
	endc
	endc
	move.l	SN_FGX(a0),PFV_LFGX(a5)
	move.w	SN_BGY(a0),PFV_LBGY(a5)
	ifd	PF_XFG
	; ---- world X: unwrap the grid layer's 9-bit scroll (the BG's; FG-grid mode: the FG's)
	move.w	SN_BGX(a0),d0
	and.w	#511,d0
	move.w	d0,d3			; d3 = BGX (PFV_LBGX)
	tst.w	PFV_LIFT(a5)
	beq.s	.ug
	move.w	SN_FGX(a0),d0
	and.w	#511,d0
.ug:	tst.w	PFV_FIRST(a5)
	bne.s	.u0
	tst.b	PFD_XGM(a5)
	beq.s	.uw
.u0:	clr.w	PFV_FIRST(a5)		; the first render, or the grid layer changed: the unwrap starts here
	moveq	#0,d1
	move.w	d0,d1
	move.l	d1,PFV_WX(a5)
	bra.s	.uwd
.uw:	move.w	d0,d1
	sub.w	PFD_LGX(a5),d1
	and.w	#511,d1
	cmp.w	#256,d1
	blo.s	.uwp
	sub.w	#512,d1
.uwp:	ext.l	d1
	add.l	d1,PFV_WX(a5)
.uwd:	move.w	d0,PFD_LGX(a5)
	move.w	d3,PFV_LBGX(a5)
	else
	; ---- world X: unwrap the 9-bit BG scroll
	move.w	SN_BGX(a0),d0
	and.w	#511,d0
	tst.w	PFV_FIRST(a5)
	beq.s	.uw
	clr.w	PFV_FIRST(a5)
	moveq	#0,d1
	move.w	d0,d1
	move.l	d1,PFV_WX(a5)
	bra.s	.uwd
.uw:	move.w	d0,d1
	sub.w	PFV_LBGX(a5),d1
	and.w	#511,d1
	cmp.w	#256,d1
	blo.s	.uwp
	sub.w	#512,d1
.uwp:	ext.l	d1
	add.l	d1,PFV_WX(a5)
.uwd:	move.w	d0,PFV_LBGX(a5)
	endc
	ifnd	PF_XOFF
	moveq	#0,d1			; x-lock: the window s px right (FG exact)
	move.w	PFD_XS(a5),d1
	add.l	d1,PFV_WX(a5)
	endc
	; ---- vertical: R0 and Y of the grid layer (d4: BG, lift FG), d3 = the offset layer's Y
	move.w	SN_BGY(a0),d4
	move.w	SN_FGY(a0),d3
	tst.w	PFV_LIFT(a5)
	beq.s	.vn
	exg	d3,d4
.vn:	move.w	d4,d0
	addq.w	#8,d0
	and.w	#511,d0
	moveq	#15,d1
	and.w	d0,d1
	move.w	d1,PFV_Y(a5)
	and.w	#$1f0,d0
	cmp.w	PFV_R0(a5),d0
	beq.s	.r0
	move.w	d0,PFV_R0(a5)
	move.w	#1,PFV_INVAL(a5)
.r0:	; ---- FG offsets (a change recomposes everything)
	move.w	SN_FGX(a0),d0
	sub.w	SN_BGX(a0),d0
	ifd	PF_XFG
	tst.w	PFV_LIFT(a5)
	beq.s	.fxb
	move.w	d0,d1			; FG-grid mode: FDX kept for pf_snap's and the entry's compares (no redraw);
	and.w	#$1f0,d1		; FC = the BG's column offset on the FG's grid, to the nearest cell
	move.w	d1,PFV_FDX(a5)
	neg.w	d0
	ifd	PF_XSUB
	ifnd	AL_XWOFF
	bsr.s	.xrn			; deferred 265: the rounding is a routine (pf_xwin asks it too): d0 = BGX - FGX,
	bra.s	.fz			; d3 / d4 = the layers' Y. Out: d0 = the offset, d1 = PFD_XOF's value; trashes d2
.xrn:
	endc
	; PF_XSUB (the step in px): the BG scrolling by itself under a still FG (the x-lock's count: 4b's sea) with
	; the layers aligned in Y: to the nearest step, not the nearest cell; PFD_XOF = 16 + the offset in the cell.
	move.w	d3,d1
	sub.w	d4,d1
	and.w	#15,d1
	bne.s	.fq
	cmp.b	#2,PFD_XC(a5)
	bne.s	.fq
	ifeq	PF_XSUB-4		; the step at run time (session 32, decision 99: by machine): 4 << SET_CHECK's high byte
					; (0-2: 4 / 8 / 16 px), set at the takeover by the CPU (hal.s hal_setinit: 8 px on a
					; 68020, 4 px above) and, on the test disks, by F1 / F2 / F3 (hal.s key_scan)
	moveq	#-4,d1
	move.b	SET_BASE+SET_CHECK,d2	; (d2 is free here: PFV_LIFT is stored)
	lsl.w	d2,d1			; d1 = -step
	move.w	d1,d2
	asr.w	#1,d2
	sub.w	d2,d0			; + step / 2
	and.w	d1,d0			; (bits 9-15 are dropped by .fs's and the offset's masks)
	else				; any other PF_XSUB: that step, fixed
	add.w	#PF_XSUB/2,d0
	and.w	#$1ff&(-PF_XSUB),d0
	endc
	moveq	#15,d1
	and.w	d0,d1
	beq.s	.fzz
	or.w	#16,d1
	bra.s	.fzz
.fq:	addq.w	#8,d0
	moveq	#0,d1
	ifnd	AL_XWOFF
	and.w	#$1f0,d0		; (d0 = the whole offset on both paths, for pf_xwin; .fs masks again)
.fzz:	rts
	else
.fzz:
	endc
.fz:	cmp.w	PFD_XOF(a5),d1
	beq.s	.fs
	move.w	d1,PFD_XOF(a5)
	move.w	#1,PFV_LMOVE(a5)	; a new offset: pf_cdiff recomposes the non-opaque cells
.fs:	and.w	#$1f0,d0
	else
	addq.w	#8,d0
	and.w	#$1f0,d0
	endc
	bra.s	.fx
.fxb:
	ifd	PF_XSUB
	clr.w	PFD_XOF(a5)
	endc
	endc
	and.w	#$1f0,d0		; X offset on the cell grid (a mode miss rounds down)
	cmp.w	PFV_FDX(a5),d0
	beq.s	.fx
	move.w	d0,PFV_FDX(a5)
	move.w	#1,PFV_INVAL(a5)
.fx:	lsr.w	#4,d0
	move.w	d0,PFV_FC(a5)
	ifd	AL_XWP			; deferred 265's measuring probe
	bsr	pf_xwp
	endc
	move.w	d3,d0			; DYF = (offset layer Y - grid layer Y) & 511
	sub.w	d4,d0
	and.w	#511,d0
	cmp.w	PFV_DYF(a5),d0
	beq.s	.fy
	move.w	d0,PFV_DYF(a5)
	move.w	#1,PFV_LMOVE(a5)	; lift mode: no redraw, pf_cdiff recomposes the non-opaque cells
	tst.w	PFV_LIFT(a5)
	bne.s	.fy
	move.w	#1,PFV_INVAL(a5)
.fy:	moveq	#15,d1
	and.w	d0,d1
	move.w	d1,PFV_OFF(a5)
	move.w	PFV_R0(a5),d1		; tilemap row byte offsets (row x 128)
	lsl.w	#3,d1
	move.w	d1,PFV_BGROW(a5)
	add.w	PFV_R0(a5),d0		; FG tilemap line of bitmap line 0
	lsr.w	#4,d0
	lsl.w	#7,d0
	and.w	#$f80,d0
	move.w	d0,PFV_FGROWA(a5)
	add.w	#128,d0
	and.w	#$f80,d0
	move.w	d0,PFV_FGROWB(a5)
	; ---- rebase (section 3.2): origin = WX & -16 when x leaves the slack range
	move.l	PFV_WX(a5),d0
	move.l	d0,d1
	sub.l	PFV_ORGX(a5),d1
	bvs.s	.rb
	cmp.l	#MAP_BM_XMIN,d1
	blt.s	.rb
	cmp.l	#MAP_BM_XMAX,d1
	ble.s	.nrb
.rb:	and.l	#-16,d0
	move.l	d0,PFV_ORGX(a5)
	asr.l	#4,d0
	move.l	d0,PFV_OC(a5)
	addq.l	#1,PFS_REBASE(a5)
	move.w	#1,PFV_INVAL(a5)
.nrb:	lea	PFD_VIEWS+PV_CLEAN*BV_SIZE(a5),a2
	bclr	#0,BV_FLAGS+1(a2)	; the clean view's flag lasts one render
	ifd	CEIL
	move.b	MS_BLK+MS_ECEIL,d0	; c7b2: a CEIL change redraws everything (a switch back from NOBG
	cmp.b	pf_lceil,d0		; or NOBLIT leaves MAP_CLEAN and both buffers stale); d0 is free here
	beq.s	.cs
	move.b	d0,pf_lceil
	move.w	#1,PFV_INVAL(a5)
.cs:
	ifd	CEIL_P6			; c9b2 O9: entering OPTIONS (FL_MS = 2) redraws everything (cells and
	cmp.b	#2,P6_FLMS		; copies drawn cut before it)
	seq	d0
	cmp.b	pf_lp6,d0
	beq.s	.c9e
	move.b	d0,pf_lp6
	beq.s	.c9e			; leaving: no redraw
	move.w	#1,PFV_INVAL(a5)
.c9e:
	endc
	ifne	M3_DEBUGPAL		; c9b2 O8: the pages' palette (COLOR16-31) while FL_MS = 2
	cmp.b	#2,CL_FLMS
	seq	d0
	cmp.b	pf_lpal,d0
	beq.s	.cp
	move.b	d0,pf_lpal
	bsr	pf_cpal
.cp:
	endc
	endc
	tst.w	PFV_INVAL(a5)
	beq.s	.ni
	bsr	pf_invalidate
.ni:	btst	#0,BV_FLAGS+1(a1)	; target: full redraw pending (BVF_REBASED)
	beq.s	.nf
	move.w	#1,PFV_FULL(a5)
.nf:	; ---- views: one ORGX; target and clean take this render's WX and Y
	move.l	PFV_ORGX(a5),d0
	lea	PFD_VIEWS(a5),a2
	move.l	d0,BV_ORGX+PV_A*BV_SIZE(a2)
	move.l	d0,BV_ORGX+PV_B*BV_SIZE(a2)
	move.l	d0,BV_ORGX+PV_CLEAN*BV_SIZE(a2)
	move.l	PFV_WX(a5),d0
	move.w	PFV_Y(a5),d1
	move.l	d0,BV_WX(a1)
	move.w	d1,BV_Y(a1)
	move.l	d0,BV_WX+PV_CLEAN*BV_SIZE(a2)
	move.w	d1,BV_Y+PV_CLEAN*BV_SIZE(a2)
	; ---- window columns
	sub.l	PFV_ORGX(a5),d0		; x
	move.l	d0,d1
	asr.l	#4,d1
	move.l	d1,PFV_CL(a5)
	add.l	#WIN_W-1,d0
	asr.l	#4,d0
	move.l	d0,PFV_CR(a5)
	add.l	#PF_RBIAS,d1
	divu.w	#24,d1
	swap	d1
	move.w	d1,PFV_RL(a5)
	ifnd	PF_P2BFULL
	; ---- deferred 274: pal2bank entries changed and no full redraw is due: a held window column's cell whose
	; BG, FG or second FG key uses a moved palette gets its BG key complemented, so pf_cdiff (below, this render)
	; composes it again from VRAM, writes its three keys and marks it dirty in both buffers; a column held
	; outside the window is dropped (composed anew if it comes back: no complement outlives this render). A
	; second FG key is 0 with no FG Y offset: FG palette 0 moving then takes every cell (as a full redraw did).
	move.l	(sp)+,d1
	beq.s	.pmx
	tst.w	PFV_INVAL(a5)
	bne.s	.pmx
	move.l	d1,d3
	swap	d3			; d1.w = the FG palettes moved, d3.w = the BG palettes
	move.l	PFV_CL(a5),d6
	move.l	PFV_CR(a5),d7
	sub.l	d6,d7			; d7 = the window's columns - 1
	add.l	PFV_OC(a5),d6		; d6 = the first window column's world column (pf_clean's d4)
	lea	PFD_CLEAN(a5),a0
	lea	PFD_KEYS(a5),a3
	lea	PFD_KEY2(a5),a2
	moveq	#24-1,d4
.pmc:	move.l	PCC_OWN(a0),d2
	sub.l	d6,d2
	cmp.l	d7,d2
	bls.s	.pmw
	move.l	#PF_INVALID,PCC_OWN(a0)	; (its keys below: no longer read)
.pmw:	moveq	#16-1,d0
.pmk:	moveq	#15,d2
	and.w	(a3),d2			; the BG long's palette (attr & 15)
	btst	d2,d3
	bne.s	.pmp
	moveq	#15,d2
	and.w	4(a3),d2		; the FG long's
	btst	d2,d1
	bne.s	.pmp
	moveq	#15,d2
	and.w	(a2),d2			; the second FG long's
	btst	d2,d1
	beq.s	.pmq
	ifnd	PF_P2BBAD		; (the proof's negative control, p16/chk274.py: the cells are left stale)
.pmp:	not.l	(a3)
	else
.pmp:
	endc
.pmq:	addq.l	#8,a3
	addq.l	#4,a2
	dbf	d0,.pmk
	addq.l	#PCC_SIZE,a0
	dbf	d4,.pmc
.pmx:
	endc
	; ---- group 1, then the target's copy plan
	ifd	PFRG
	bsr	pf_rmode	; deferred 255: the lift ring's mode (before the cells)
	endc
	ifnd	PF_SCN1OFF
	bsr	pf_s1sel		; deferred 286: group 1's destination (the target on a direct scene render)
	endc
	bsr	pf_clean
	ifd	PFRG
	tst.w	PFV_RM(a5)
	beq.s	.rgf
	bsr	pf_rfill	; ring mode: its changed tiles written
.rgf:
	endc
	lea	PFD_DIRTY(a5),a2
	clr.l	PD_COUNT(a2)		; count, flags
	tst.w	PFV_BUF(a5)
	bmi.s	.nop
	bsr	pf_plan
.nop:	; ---- statistics
	move.l	PFV_SNAP(a5),a0
	move.w	PFV_INVAL(a5),d0
	or.w	PFV_FULL(a5),d0
	beq.s	.ns
	or.w	#SNF_SCENE,SN_FLAGS(a0)
.ns:	moveq	#0,d1
	move.w	PFV_CACC(a5),d1
	add.l	d1,PFS_ACC(a5)
	move.w	PFV_CMISS(a5),d1
	add.l	d1,PFS_MISS(a5)
	move.w	PFV_NCLEAN(a5),d1
	add.l	d1,PFS_CELLS(a5)
	move.l	PFV_PFWORDS(a5),d1
	add.l	d1,PFS_COPYW(a5)
	move.l	PFV_CCK(a5),d1
	add.l	d1,PFS_CCK(a5)
	move.l	PFV_LOG(a5),d1
	beq.s	.nl
	move.l	d1,a3
	move.w	PFV_CACC(a5),d1
	add.w	d1,RL_CACC(a3)
	move.w	PFV_CMISS(a5),d1
	add.w	d1,RL_CMISS(a3)
	move.w	PFV_NCLEAN(a5),d1
	add.w	d1,RL_NCLEAN(a3)
	move.w	PFV_NCOLS(a5),d1
	add.w	d1,RL_NCOLS(a3)
	move.w	PFV_NCCOPY(a5),d1
	add.w	d1,RL_NCCOPY(a3)
	move.l	PFV_CCK(a5),d1
	add.l	d1,RL_CELLCCK(a3)
	move.l	PFV_PFWORDS(a5),d1
	add.l	d1,RL_PFWORDS(a3)
	tst.w	d0
	beq.s	.nl
	or.w	#SNF_SCENE,RL_FLAGS(a3)
.nl:	movem.l	(sp)+,d0-d7/a0-a1/a3-a6
	lea	MAP_PFDATA+PFD_DIRTY,a2
	rts

; Everything is stale: the clean background holds no column, neither buffer a known window,
; and all three views are flagged BVF_REBASED. a5 = MAP_PFDATA.
pf_invalidate:
	movem.l	d1/a0,-(sp)
	addq.l	#1,PFS_INVAL(a5)
	ifnd	PF_SCN1OFF
	lea	pf_cst(pc),a0		; deferred 286: everything is composed again
	clr.w	(a0)
	endc
	ifd	PFRG
	clr.w	PFV_RCOOL(a5)
	tst.w	PFV_RM(a5)	; ring mode ends (everything is composed again)
	beq.s	.rg
	bsr	pf_rexit
.rg:
	endc
	lea	PFD_CLEAN(a5),a0
	moveq	#24-1,d1
.c:	move.l	#PF_INVALID,PCC_OWN(a0)
	addq.l	#PCC_SIZE,a0
	dbf	d1,.c
	clr.w	PFD_BUFA+PB_VALID(a5)
	clr.w	PFD_BUFB+PB_VALID(a5)
	lea	PFD_VIEWS(a5),a0
	bset	#0,BV_FLAGS+1+PV_A*BV_SIZE(a0)
	bset	#0,BV_FLAGS+1+PV_B*BV_SIZE(a0)
	bset	#0,BV_FLAGS+1+PV_CLEAN*BV_SIZE(a0)
	movem.l	(sp)+,d1/a0
	rts

; ---------------------------------------------------------------- group 1: the clean background
; For every window column: a column the clean background does not hold is composed completely
; (new version); otherwise its 16 cells are compared with the keys they were composed from, and
; each changed cell is re-blitted and marked dirty in both display buffers. a5 = MAP_PFDATA;
; trashes d0-d7/a0-a4/a6.
pf_clean:
	move.l	PFV_CL(a5),d6		; d6 = bitmap column c
	moveq	#0,d5
	move.w	PFV_RL(a5),d5		; d5 = residue r = c mod 24
.col:	move.l	d6,d4
	add.l	PFV_OC(a5),d4		; d4 = world column w
	moveq	#31,d0
	and.w	d4,d0
	lsl.w	#2,d0
	ifd	PF_XFG
	move.l	PFV_BGV(a5),a3		; a3 = the grid layer's VRAM, tilemap column w & 31; a4 = the offset layer's,
	move.l	PFV_FGV(a5),a4		; column (w + FC) & 31 (FG-grid mode: the grid is the FG's, FC the BG's offset)
	tst.w	PFV_LIFT(a5)
	beq.s	.lx
	exg	a3,a4
.lx:	add.w	d0,a3
	move.w	d4,d0
	add.w	PFV_FC(a5),d0
	and.w	#31,d0
	lsl.w	#2,d0
	add.w	d0,a4
	ifd	PF_XSUB
	lea	4(a4),a1		; a1 = the offset layer's next column (a sub-cell X offset's second cell)
	cmp.w	#31*4,d0
	bne.s	.lw
	lea	-128(a1),a1
.lw:
	endc
	else
	move.l	PFV_BGV(a5),a3
	add.w	d0,a3			; a3 = BG VRAM, tilemap column w & 31, row 0
	move.w	d4,d0
	add.w	PFV_FC(a5),d0
	and.w	#31,d0
	lsl.w	#2,d0
	move.l	PFV_FGV(a5),a4
	add.w	d0,a4			; a4 = FG VRAM column
	tst.w	PFV_LIFT(a5)
	beq.s	.lx
	exg	a3,a4			; lift mode: a3 = the grid layer (FG), a4 = the offset layer (BG)
.lx:
	endc
	move.w	d5,d0
	lsl.w	#7,d0
	lea	PFD_KEYS(a5,d0.w),a6	; a6 = keys of residue r (16 x 8 bytes)
	lsr.w	#1,d0
	lea	PFD_KEY2(a5,d0.w),a2	; a2 = second FG keys (16 x 4 bytes)
	lea	PFD_CLEAN(a5,d5.w*8),a0
	cmp.l	PCC_OWN(a0),d4
	beq.s	.same
	move.l	d4,PCC_OWN(a0)		; a new column in the clean background
	addq.l	#1,PFV_VERCNT(a5)
	move.l	PFV_VERCNT(a5),PCC_VER(a0)
	bsr	pf_cnew
	bra.s	.nx
.same:	bsr	pf_cdiff
.nx:	addq.l	#1,d6
	addq.w	#1,d5
	cmp.w	#24,d5
	blo.s	.nr
	moveq	#0,d5
.nr:	cmp.l	PFV_CR(a5),d6
	ble.s	.col
	ifnd	PF_SCN1OFF
	tst.w	pf_cst(pc)
	bne	pf_cdrop		; deferred 286: the catch-up's end (returns to the caller)
	endc
	rts

; Held column: compare its 16 cells. a3 / a4 = BG / FG VRAM column, a6 / a2 = its keys,
; d6 = c, d5 = r. Placed right after pf_clean: the column loop and the fast row loop then share
; the 68020's 256-byte instruction cache without evicting each other.
pf_cdiff:
	ifnd	PF_SCN1OFF
	tst.w	pf_cst(pc)		; deferred 286: the clean background's pixels lag its records:
	bne	pf_crep			; the catch-up instead (returns to pf_clean)
	endc
	movem.l	d2-d4/d7/a1/a3-a4/a6,-(sp)
	moveq	#0,d2
	move.w	PFV_BGROW(a5),d2
	moveq	#0,d3
	move.w	PFV_FGROWA(a5),d3
	moveq	#0,d7
	tst.w	PFV_LIFT(a5)
	bne	.lf
	tst.w	PFV_OFF(a5)
	bne	.yo
	cmp.w	#16*128,d2		; fast path: aligned FG, neither row range wraps at row 31
	bhi.s	.r
	cmp.w	#16*128,d3
	bhi.s	.r
	add.w	d2,a3
	add.w	d3,a4
	moveq	#16-1,d7		; counts down: row i = 15 - d7
.f:	move.l	(a3),d0
	cmp.l	(a6)+,d0
	bne.s	.f0
	move.l	(a4),d1
	cmp.l	(a6)+,d1
	bne.s	.f1
.fn:	lea	128(a3),a3
	lea	128(a4),a4
	dbf	d7,.f
	movem.l	(sp)+,d2-d4/d7/a1/a3-a4/a6
	rts
.f0:	move.l	(a4),d1
	addq.l	#4,a6
.f1:	move.l	d0,-8(a6)
	move.l	d1,-4(a6)
	move.w	d7,-(sp)
	neg.w	d7
	add.w	#15,d7
	moveq	#0,d4
	bsr	pf_chg
	move.w	(sp)+,d7
	bra.s	.fn
.r:	move.l	(a3,d2.w),d0		; aligned FG: two longs per cell
	move.l	(a4,d3.w),d1
	cmp.l	(a6)+,d0
	bne.s	.c0
	cmp.l	(a6)+,d1
	bne.s	.c1
.n:	add.w	#128,d2
	and.w	#$f80,d2
	add.w	#128,d3
	and.w	#$f80,d3
	addq.w	#1,d7
	cmp.w	#16,d7
	blo.s	.r
	movem.l	(sp)+,d2-d4/d7/a1/a3-a4/a6
	rts
.c0:	addq.l	#4,a6
.c1:	move.l	d0,-8(a6)
	move.l	d1,-4(a6)
	moveq	#0,d4
	bsr	pf_chg
	bra.s	.n
.yo:	move.l	(a3,d2.w),d0		; FG offset in Y: also the lower FG cell
	move.l	(a4,d3.w),d1
	move.w	d3,d4
	add.w	#128,d4
	and.w	#$f80,d4
	move.l	(a4,d4.w),d4
	cmp.l	(a6)+,d0
	bne.s	.y0
	cmp.l	(a6)+,d1
	bne.s	.y1
	cmp.l	(a2,d7.w*4),d4
	beq.s	.yn
	bra.s	.y2
.y0:	addq.l	#4,a6
.y1:	move.l	d0,-8(a6)
	move.l	d1,-4(a6)
.y2:	bsr	pf_chg
.yn:	add.w	#128,d2
	and.w	#$f80,d2
	add.w	#128,d3
	and.w	#$f80,d3
	addq.w	#1,d7
	cmp.w	#16,d7
	blo.s	.yo
	movem.l	(sp)+,d2-d4/d7/a1/a3-a4/a6
	rts
.lf:	move.l	(a3,d2.w),d0		; lift mode: d0 = FG (grid), d1 / d4 = BG upper / lower
	move.w	PFD_OPQ(a5,d5.w*2),d4
	btst	d7,d4
	beq.s	.lt
	cmp.l	(a6),d0			; an opaque FG cell: recomposed only if its FG changed
	beq.s	.ln
.lt:	move.l	(a4,d3.w),d1
	moveq	#0,d4
	tst.w	PFV_OFF(a5)
	ifd	PF_XSUB
	beq.s	.lxo
	else
	beq.s	.l0
	endc
	move.w	d3,d4
	add.w	#128,d4
	and.w	#$f80,d4
	move.l	(a4,d4.w),d4
	ifd	PF_XSUB
	bra.s	.l0
.lxo:	tst.w	PFD_XOF(a5)
	beq.s	.l0
	move.l	(a1,d3.w),d4		; a sub-cell X offset: the BG cell to the right
	endc
.l0:	tst.w	PFV_LMOVE(a5)		; the BG moved: every non-opaque cell
	bne.s	.lc
	cmp.l	(a6),d0
	bne.s	.lc
	cmp.l	4(a6),d1
	bne.s	.lc
	cmp.l	(a2,d7.w*4),d4
	beq.s	.ln
.lc:
	ifd	PFRG
	tst.w	PFV_RM(a5)
	beq.s	.rgc
	bsr	pf_rcell	; ring mode: Z = 1: the BG from the ring (records written, no compose)
	beq	.ln
.rgc:
	endc
	bsr	pf_shown		; deferred 255 (c): the entry the clean cell shows, before its record changes
	cmp.l	(a6),d0			; lift7 (b1): the FG unchanged (an opaque one never gets here: .ln)
	seq	PFV_FGN(a5)
	ifnd	PF_NOLP			; lift7 (a): the lift path only with L7LP (never in the bench)
	ifnd	L7NOLP			; (pftest A/B only)
	tst.w	PFV_LMOVE(a5)		; lift7 (a): a lift step: pf_getcell's lift path (after pf_shown's lookup)
	beq.s	.lnp
	ifd	L7LPALL			; (pftest: always)
	st	PFV_LPA(a5)
	else
	move.b	PFV_LOK(a5),PFV_LPA(a5)	; while hits are rare (pf_prepare)
	endc
.lnp:
	endc
	endc				; PF_NOC
	move.l	d0,(a6)
	move.l	d1,4(a6)
	bsr	pf_chg
	ifd	PFRG
	tst.w	PFV_RM(a5)
	beq.s	.rgq
	move.w	PFD_OPQ(a5,d5.w*2),d4	; a cell composed in ring mode and see-through now: the window changed, leave
	btst	d7,d4
	bne.s	.rgq
	st	PFV_RNX(a5)
.rgq:
	endc
	clr.w	PFV_FGN(a5)		; PFV_FGN, PFV_LPA
.ln:	addq.l	#8,a6
	add.w	#128,d2
	and.w	#$f80,d2
	add.w	#128,d3
	and.w	#$f80,d3
	addq.w	#1,d7
	cmp.w	#16,d7
	ifd	PFRG
	blo	.lf
	else
	blo.s	.lf
	endc
	movem.l	(sp)+,d2-d4/d7/a1/a3-a4/a6
	rts

; New column: same registers as pf_cdiff.
pf_cnew:
	movem.l	d2-d4/d7/a6,-(sp)
	moveq	#0,d2
	move.w	PFV_BGROW(a5),d2
	moveq	#0,d3
	move.w	PFV_FGROWA(a5),d3
	moveq	#0,d7			; d7 = cell row i
.r:	move.l	(a3,d2.w),d0
	move.l	(a4,d3.w),d1
	moveq	#0,d4
	tst.w	PFV_OFF(a5)
	ifd	PF_XSUB
	beq.s	.ax
	else
	beq.s	.a
	endc
	move.w	d3,d4
	add.w	#128,d4
	and.w	#$f80,d4
	move.l	(a4,d4.w),d4
	ifd	PF_XSUB
	bra.s	.a
.ax:	tst.w	PFD_XOF(a5)
	beq.s	.a
	move.l	(a1,d3.w),d4
	endc
.a:	move.l	d0,(a6)+
	move.l	d1,(a6)+
	move.l	d4,(a2,d7.w*4)
	bsr	pf_putcell
	add.w	#128,d2
	and.w	#$f80,d2
	add.w	#128,d3
	and.w	#$f80,d3
	addq.w	#1,d7
	cmp.w	#16,d7
	blo.s	.r
	movem.l	(sp)+,d2-d4/d7/a6
	rts

; A cell changed: d0 / d1 / d4 = raw BG / FG / second FG long, d7 = row i, d5 = r, d6 = c,
; a2 = second FG keys of the column. Marks it dirty in both buffers, then pf_putcell.
pf_chg:
	move.l	d4,(a2,d7.w*4)
	bsr	pf_putcell
	tst.w	PFV_SAME(a5)		; deferred 255 (c): the clean cell keeps its pixels: no dirty mark
	bne.s	.sk
	movem.l	d2/a0,-(sp)
	lea	PFD_BUFA+PB_DIRTY(a5,d5.w*2),a0
	move.w	(a0),d2
	bset	d7,d2
	move.w	d2,(a0)
	lea	PFD_BUFB+PB_DIRTY(a5,d5.w*2),a0
	move.w	(a0),d2
	bset	d7,d2
	move.w	d2,(a0)
	movem.l	(sp)+,d2/a0
	rts
.sk:	clr.w	PFV_SAME(a5)
	addq.l	#1,PFS_SKIP(a5)
	rts

; Lift mode (deferred 255 (c)), from pf_cdiff .lc before the record changes: PFV_SHOWN = 1 + the entry linked
; under the key of the clean cell's record ((a6), 4(a6), (a2,d7.w*4)) with the records' OFF (PFV_LOFF), 0: none.
; Such an entry holds the clean cell's pixels (an entry linked under K holds compose(K); after a skip the
; record's key composes to the same pixels; an opaque FG composes independently of the BG).
pf_shown:
	ifd	PF_NOC
	clr.w	PFV_SHOWN(a5)		; the bench (level 1, no lifts; its HAL room): (c) off, lift mode as hw14
	rts
	else
	ifd	PFRG
	tst.w	PFV_RX(a5)	; the lift ring's exit render: the clean's window cells are stale, no entry shows them
	beq.s	.rg
	clr.w	PFV_SHOWN(a5)
	rts
.rg:
	endc
	movem.l	d0-d1,-(sp)		; lift5 (option A): first the entry of the cell's last pf_putcell (PFD_SHI)
	move.w	d5,d0
	lsl.w	#4,d0
	or.w	d7,d0
	move.w	PFD_SHI(a5,d0.w*2),d0	; (1 + entry) << 6 | serial & 63, 0: none
	beq.s	.f
	move.w	PFD_OPQ(a5,d5.w*2),d1
	btst	d7,d1
	bne.s	.f			; an opaque clean cell: its record may carry an older OFF (lift3's key)
	move.w	d0,d1
	lsr.w	#6,d0			; 1 + entry
	lsl.w	#4,d0
	sub.b	PFD_CENT-CE_SIZE+CE_SER+3(a5,d0.w),d1
	and.b	#63,d1			; CE_SER == the put's serial (both within 63 renders): unused since, holds the pixels
	bne.s	.m
	lsr.w	#4,d0
	move.w	d0,PFV_SHOWN(a5)
	ifd	PFT_PF
	addq.l	#1,PFS_SHFAST(a5)
	endc
.x:	movem.l	(sp)+,d0-d1
	rts
.m:
	ifd	PFT_PF			; pftest: the stored entry reused (the lookup finds another or none)
	lsr.w	#4,d0
	move.w	d0,-(sp)
	bsr.s	.lk
	move.w	(sp)+,d0
	cmp.w	PFV_SHOWN(a5),d0
	beq.s	.x
	addq.l	#1,PFS_SHSTALE(a5)
	bra.s	.x
	endc
.f:	pea	.x(pc)			; lift3's lookup: the record's key with PFV_LOFF
.lk:	movem.l	d2-d5/a1-a2,-(sp)
	move.l	(a6),d0
	move.l	4(a6),d1
	move.l	(a2,d7.w*4),d4
	move.w	PFV_LOFF(a5),d3
	ifd	PF_XSUB
	or.w	PFD_LXO(a5),d3
	endc
	bsr	pf_key
	bsr	pf_find
	addq.w	#1,d4
	move.w	d4,PFV_SHOWN(a5)
	movem.l	(sp)+,d2-d5/a1-a2
	rts

; lift5: from pf_prepare after the serial's increment: PFD_SHI all 0 (none) when PFV_SERIAL >> 6 changed, so a
; stored serial is at most 63 renders old and its low 6 bits identify it.
pf_shep:
	movem.l	d0-d1/a0,-(sp)
	move.l	PFV_SERIAL(a5),d0
	lsr.l	#6,d0
	cmp.w	PFV_SHEP(a5),d0
	beq.s	.x
	move.w	d0,PFV_SHEP(a5)
	lea	PFD_SHI(a5),a0
	moveq	#0,d1
	move.w	#24*16/2-1,d0
.c:	move.l	d1,(a0)+
	dbf	d0,.c
.x:	movem.l	(sp)+,d0-d1/a0
	rts
	endc

; d0 / d1 / d4 = raw keys, d6 = c, d7 = row i: the cell into the clean background (bq_cell).
pf_putcell:
	movem.l	d0-d1/a0-a1,-(sp)
	bsr	pf_getcell		; a0 = composite cell
	move.l	a0,d0			; the cell's FG opacity (lift mode, deferred 255)
	sub.l	#MAP_CCACHE,d0
	lsr.l	#8,d0
	move.w	PFD_OPQ(a5,d5.w*2),d1
	bclr	d7,d1
	bftst	PFD_OPQC(a5){d0:1}
	beq.s	.tr
	bset	d7,d1
.tr:	move.w	d1,PFD_OPQ(a5,d5.w*2)
	ifnd	PF_NOC			; lift5: PFD_SHI = (1 + entry) << 6 | serial & 63 (pf_shown)
	addq.w	#1,d0
	lsl.w	#6,d0
	moveq	#63,d1
	and.w	PFV_SERIAL+2(a5),d1
	or.w	d1,d0
	move.w	d5,d1
	lsl.w	#4,d1
	or.w	d7,d1
	move.w	d0,PFD_SHI(a5,d1.w*2)
	endc
	tst.w	PFV_SAME(a5)		; deferred 255 (c): the clean cell already holds these pixels
	bne.s	.sk
	ifd	CEIL
	cmp.b	#3,MS_BLK+MS_ECEIL	; c7b2 O5 NOBG (docs/m7-ceiling.md): no cell into the clean
	beq.s	.cno			; background (no bq_cell); the lookup above still ran
	endc
	move.l	d6,d0
	add.l	d0,d0			; 2 c
	moveq	#0,d1
	move.w	d7,d1
	mulu.w	#16*MAP_BM_LINE,d1	; line 16 i
	add.l	d1,d0
	ifnd	PF_SCN1OFF
	move.l	pf_cdst(pc),a1		; deferred 286: the clean background, or the target on a direct render
	else
	lea	MAP_CLEAN_BASE,a1
	endc
	add.l	d0,a1
	bsr	bq_cell
	addq.w	#1,PFV_NCLEAN(a5)
	ifd	CEIL
.cno:
	endc
.sk:	movem.l	(sp)+,d0-d1/a0-a1
	rts
	ifnd	PF_SCN1OFF

; Deferred 286 (PF_SCN1, on by default; --define PF_SCN1OFF: the path before it). A scene render (PFV_INVAL) outside lift
; and ring mode is DIRECT: group 1 puts its cells into the target (pf_cdst) instead of the clean background, and pf_plan
; emits no copies (the target holds the whole window; PDF_ALL as before): one pass of window words instead of two. The
; clean background keeps the records it was composed for (owners, versions, keys) but not their pixels (pf_cst = 1). For
; that render the clean view's base names the target: spr.s's restores and its C source read the target, which holds the
; same pixels there (an iso object's rectangle holds only cells when it is drawn). The next render that is not a scene
; render puts every held window cell into the clean background again (pf_crep: keys that changed since mark the cell
; dirty in both buffers, as pf_chg) and drops the held columns outside the window (pf_cdrop): the target of the direct
; render keeps its records (versions, window), so it is updated by its dirty cells only. pf_invalidate clears pf_cst.
pf_cdst:	dc.l	MAP_CLEAN_BASE	; group 1's destination base this render
pf_cst:		dc.w	0		; 1: the clean background's pixels lag its records (since a direct render)

; From pf_prepare before pf_clean (a5 = MAP_PFDATA): pf_cdst and the clean view's base for this render.
pf_s1sel:
	movem.l	d0/a0,-(sp)
	move.l	#MAP_CLEAN_BASE,d0
	tst.w	PFV_INVAL(a5)
	beq.s	.c
	tst.w	PFV_LIFT(a5)
	bne.s	.c
	tst.w	PFV_BUF(a5)
	bmi.s	.c
	ifd	PFRG
	tst.w	PFV_RM(a5)
	bne.s	.c
	endc
	move.l	PFV_VIEW(a5),a0
	move.l	BV_BASE(a0),d0		; a direct render: the target's base
.c:	lea	pf_cdst(pc),a0
	move.l	d0,(a0)
	move.l	d0,PFD_VIEWS+PV_CLEAN*BV_SIZE+BV_BASE(a5)
	movem.l	(sp)+,d0/a0
	rts

; The catch-up of a held column (from pf_clean, pf_cst set): as pf_cnew (every cell into the clean background, the
; keys written), and a cell whose keys differ from its record is marked dirty in both buffers (as pf_chg).
pf_crep:
	movem.l	d2-d4/d7/a6,-(sp)
	moveq	#0,d2
	move.w	PFV_BGROW(a5),d2
	moveq	#0,d3
	move.w	PFV_FGROWA(a5),d3
	moveq	#0,d7			; d7 = cell row i
.r:	move.l	(a3,d2.w),d0
	move.l	(a4,d3.w),d1
	moveq	#0,d4
	tst.w	PFV_OFF(a5)
	ifd	PF_XSUB
	beq.s	.ax
	else
	beq.s	.a
	endc
	move.w	d3,d4
	add.w	#128,d4
	and.w	#$f80,d4
	move.l	(a4,d4.w),d4
	ifd	PF_XSUB
	bra.s	.a
.ax:	tst.w	PFD_XOF(a5)
	beq.s	.a
	move.l	(a1,d3.w),d4
	endc
.a:	cmp.l	(a6),d0
	bne.s	.d
	cmp.l	4(a6),d1
	bne.s	.d
	cmp.l	(a2,d7.w*4),d4
	beq.s	.k
.d:	movem.l	d2/a0,-(sp)
	lea	PFD_BUFA+PB_DIRTY(a5,d5.w*2),a0
	move.w	(a0),d2
	bset	d7,d2
	move.w	d2,(a0)
	lea	PFD_BUFB+PB_DIRTY(a5,d5.w*2),a0
	move.w	(a0),d2
	bset	d7,d2
	move.w	d2,(a0)
	movem.l	(sp)+,d2/a0
.k:	move.l	d0,(a6)+
	move.l	d1,(a6)+
	move.l	d4,(a2,d7.w*4)
	bsr	pf_putcell
	add.w	#128,d2
	and.w	#$f80,d2
	add.w	#128,d3
	and.w	#$f80,d3
	addq.w	#1,d7
	cmp.w	#16,d7
	blo.s	.r
	movem.l	(sp)+,d2-d4/d7/a6
	rts

; pf_clean's end after a catch-up: pf_cst cleared; a held column outside the window is dropped (its pixels in the
; clean background are stale; composed anew if it comes back). Returns to pf_clean's caller.
pf_cdrop:
	lea	pf_cst(pc),a0
	clr.w	(a0)
	move.l	PFV_CL(a5),d6
	move.l	PFV_CR(a5),d7
	sub.l	d6,d7			; d7 = the window's columns - 1
	add.l	PFV_OC(a5),d6		; d6 = the first window column's world column
	lea	PFD_CLEAN(a5),a0
	moveq	#24-1,d4
.c:	move.l	PCC_OWN(a0),d2
	sub.l	d6,d2
	cmp.l	d7,d2
	bls.s	.k
	move.l	#PF_INVALID,PCC_OWN(a0)
.k:	addq.l	#PCC_SIZE,a0
	dbf	d4,.c
	rts
	endc
	ifd	CEIL
pf_lceil:	dc.w	0		; c7b2: the CEIL byte the last pf_prepare saw (.b)
	ifd	CEIL_P6
pf_lp6:	dc.w	0		; c9b2 O9: $FF while FL_MS = 2 as the last pf_prepare saw (.b)
	endc
	ifne	M3_DEBUGPAL
pf_lpal:	dc.w	0		; c9b2 O8: $FF while the page palette is loaded (.b)
; pf_cpal: d0.b = $FF: COLOR16-31 (bank 0) := yellow, pen 3 black (the pages); 0: pf_setpal's debug $1GF.
pf_cpal:
	movem.l	d1-d2/a0-a1,-(sp)
	lea	CUSTOM,a1
	move.w	#DISP_BPLCON3,BPLCON3(a1)	; bank 0, LOCT 0 (as the copper's header)
	lea	COLOR00+32(a1),a0
	moveq	#0,d1			; pen
.c:	move.w	d1,d2
	lsl.w	#4,d2
	or.w	#$10f,d2		; debug: R 1, G pen, B 15
	tst.b	d0
	beq.s	.w
	move.w	#$ff0,d2
	cmp.w	#3,d1
	bne.s	.w
	moveq	#0,d2
.w:	move.w	d2,(a0)+
	addq.w	#1,d1
	cmp.w	#16,d1
	blo.s	.c
	movem.l	(sp)+,d1-d2/a0-a1
	rts
	endc
	endc

; ---------------------------------------------------------------- the cell cache (section 4.4)
; pf_getcell: d0 / d1 / d4 = raw BG / FG / second FG VRAM long (d4 used only with an FG Y
; offset), a5 = MAP_PFDATA with PFV_P2B, PFV_OFF, PFV_SERIAL, PFV_RELSER set. Out: a0 = the
; composite cell (MAP_CCACHE + 256 x entry). A miss composes it on the CPU into an entry not used
; by any render that may still run (serial <= PFV_RELSER), else by an entry not used by this
; render (counted in PFS_PINEVICT).
pf_getcell:
	movem.l	d0-d7/a1-a4,-(sp)
	addq.w	#1,PFV_CACC(a5)
	moveq	#0,d6
	move.w	PFV_SHOWN(a5),d6	; deferred 255 (c): 1 + the entry the clean cell shows, 0: none
	clr.w	PFV_SHOWN(a5)
	move.w	PFV_OFF(a5),d3
	ifd	PF_XSUB
	or.w	PFD_XOF(a5),d3		; (never both)
	endc
	bsr	pf_key			; d0-d2 = K0-K2, d3 = bucket
	ifnd	PF_NOLP			; lift7 (a): the lift path only with L7LP (never in the bench)
	tst.b	PFV_LPA(a5)		; lift7 (a): a lift step: no lookup, a miss into a lift entry
	bne.s	.miss
	endc
	lea	PFD_HASH(a5),a1
	bsr	pf_find			; d4 = entry, a2 = its record
	tst.w	d4
	bmi.s	.miss
.hit:	move.l	PFV_SERIAL(a5),CE_SER(a2)
	subq.w	#1,d6			; deferred 255 (c): the same entry or equal pixels -> PFV_SAME
	bmi.s	.adr
	cmp.w	d4,d6
	beq.s	.same
	moveq	#0,d5
	move.w	d4,d5
	lsl.l	#8,d5
	add.l	#MAP_CCACHE,d5
	move.l	d5,a3
	lsl.l	#8,d6
	add.l	#MAP_CCACHE,d6
	move.l	d6,a4
	moveq	#64-1,d5
.cm:	cmpm.l	(a3)+,(a4)+
	dbne	d5,.cm
	bne.s	.adr
.same:	move.w	#1,PFV_SAME(a5)
	bra.s	.adr
.miss:	addq.w	#1,PFV_CMISS(a5)
	ifd	CEIL
	cmp.b	#3,MS_BLK+MS_ECEIL	; c7b2 O5 NOBG: a miss is counted, then entry 0 (no alloc,
	bne.s	.cgo			; no link, no compose / decode); only read, so a pinned entry is harmless
	moveq	#0,d4
	bra.s	.adr
.cgo:
	endc
	bsr	pf_alloc		; d4 = entry, a2 = its index record (unlinked)
	movem.l	d0-d2,CE_K0(a2)
	move.l	PFV_SERIAL(a5),CE_SER(a2)
	ifnd	PF_NOLP			; lift7 (a): the lift path only with L7LP (never in the bench)
	tst.b	PFV_LPA(a5)		; lift7 (a): a lift entry: CE_K0 -1, never linked (no lookup finds it;
	beq.s	.lnk			; pf_alloc takes it back like a free entry once its render is done)
	moveq	#-1,d5
	move.l	d5,(a2)			; CE_K0
	bra.s	.cs
	endc
.lnk:	move.w	(a1,d3.w*2),PFD_NEXT(a5,d4.w*2)
	move.w	d4,(a1,d3.w*2)
.cs:
	sub.l	a3,a3			; deferred 255 (c): a3 = the shown entry (pf_compose compares), 0: none
	subq.w	#1,d6
	bmi.s	.cp
	lsl.l	#8,d6
	add.l	#MAP_CCACHE,d6
	move.l	d6,a3
.cp:	bsr	pf_compose
.adr:	moveq	#0,d5
	move.w	d4,d5
	lsl.l	#8,d5
	add.l	#MAP_CCACHE,d5
	move.l	d5,a0
	movem.l	(sp)+,d0-d7/a1-a4
	rts

; d0 / d1 / d4 = raw keys (pf_putcell's order), d3.w = OFF: d0 / d1 / d2 = K0 / K1 / K2, d3 = bucket. Trashes d5.
pf_key:
	tst.w	PFV_LIFT(a5)
	beq.s	.nl
	exg	d0,d1			; lift mode: d0 = BG upper, d1 = FG
.nl:	PF_NORM	d0,16,d5		; K0 (BG layer)
	PF_NORM	d1,0,d5			; K1 (FG layer)
	moveq	#0,d2
	ifd	PF_XSUB
	moveq	#31,d5			; bit 4 (K2 bit 28): a sub-cell X offset, K2 = the BG cell to the right
	else
	moveq	#15,d5
	endc
	and.l	d5,d3
	beq.s	.k2
	move.l	d4,d2
	tst.w	PFV_LIFT(a5)
	bne.s	.kl
	PF_NORM	d2,0,d5
	bra.s	.kn
.kl:	PF_NORM	d2,16,d5		; lift mode: K2 = the lower BG cell | bit 30
	bset	#30,d2
.kn:	ror.l	#8,d3			; offset << 24
	or.l	d3,d2
	bset	#31,d2			; K2
.k2:
	ifnd	PF_NOLP			; lift7 (a): the lift path only with L7LP (never in the bench)
	tst.b	PFV_LPA(a5)		; lift7 (a): no bucket in a lift step (pf_shown's lookup runs with it clear)
	bne.s	.kx
	endc
	PF_HASH	d0,d1,d2,d3,d5		; d3 = bucket
.kx:	rts

; d0-d2 = K0-K2, d3 = bucket: d4 = the entry linked under the key (a2 = its record), -1: none. Trashes d5.
pf_find:
	move.w	PFD_HASH(a5,d3.w*2),d4
.lk:	bmi.s	.x
	move.w	d4,d5
	lsl.w	#4,d5
	lea	PFD_CENT(a5,d5.w),a2
	cmp.l	CE_K0(a2),d0
	bne.s	.nx
	cmp.l	CE_K1(a2),d1
	bne.s	.nx
	cmp.l	CE_K2(a2),d2
	beq.s	.x
.nx:	move.w	PFD_NEXT(a5,d4.w*2),d4
	bra.s	.lk
.x:	rts

; Out: d4 = a free entry, a2 = its record, unlinked from its old bucket. Trashes nothing else.
pf_alloc:
	movem.l	d0-d3/d5-d7/a1,-(sp)
.a0:	move.l	PFV_RELSER(a5),d6
	move.w	PFV_RING(a5),d4
	ifd	PFRG
	and.w	PFV_CCM(a5),d4
	endc
	PF_CCCNT	d7
.a:	move.w	d4,d5
	lsl.w	#4,d5
	lea	PFD_CENT(a5,d5.w),a2
	cmp.l	CE_SER(a2),d6
	bhs.s	.take			; last used by a complete render
	addq.w	#1,d4
	PF_CCAND	d4
	dbf	d7,.a
	ifd	PFT_LAG
	move.l	pf_lagp(pc),d5		; (PFT_LAG, pftest only) the release pf_commit held back goes now (C1 S5 with the
	cmp.l	PFV_RELSER(a5),d5	; waiting render's chain ending at the latest point), then pass 1 again
	bls.s	.p2
	move.l	d5,PFV_RELSER(a5)
	bra.s	.a0
.p2:
	else
	ifd	r_c1e
	bsr	r_c1e			; C1 S5: the second pass could take the waiting render's pinned entries, which its
	dc.w	8			; running chain reads: that chain's end first (r_c1e's pf_crel releases them),
	cmp.l	PFV_RELSER(a5),d6	; then pass 1 again
	bne.s	.a0
	endc
	endc
	move.l	PFV_SERIAL(a5),d6	; second pass: not used by this render
	PF_CCCNT	d7
.b:	move.w	d4,d5
	lsl.w	#4,d5
	lea	PFD_CENT(a5,d5.w),a2
	cmp.l	CE_SER(a2),d6
	bhi.s	.pin
	addq.w	#1,d4
	PF_CCAND	d4
	dbf	d7,.b
	addq.l	#1,PFS_FORCED(a5)
	bra.s	.take
.pin:	addq.l	#1,PFS_PINEVICT(a5)
.take:	move.w	d4,d0
	addq.w	#1,d0
	PF_CCAND	d0
	move.w	d0,PFV_RING(a5)
	move.l	CE_K0(a2),d0
	bmi.s	.x			; never used
	move.l	CE_K1(a2),d1
	move.l	CE_K2(a2),d2
	PF_HASH	d0,d1,d2,d3,d5
	lea	PFD_HASH(a5,d3.w*2),a1	; a1 = the link that may point to the entry
.u:	move.w	(a1),d0
	bmi.s	.x
	cmp.w	d0,d4
	beq.s	.ul
	lea	PFD_NEXT(a5,d0.w*2),a1
	bra.s	.u
.ul:	move.w	PFD_NEXT(a5,d4.w*2),(a1)
.x:	movem.l	(sp)+,d0-d3/d5-d7/a1
	rts

; Composes entry d4 from the keys d0 / d1 / d2 (K0, K1, K2): gfx_decode of the BG tile, the FG
; tile (and the second FG tile), then pf_merge. Times itself into PFV_CCK when a record exists.
pf_compose:
	movem.l	d0-d7/a0-a4,-(sp)
	tst.l	PFV_LOG(a5)
	beq.s	.nt
	bsr	pf_now
	move.l	d0,PFV_T0(a5)
	movem.l	(sp),d0-d2
.nt:	move.l	d0,d5
	move.l	d1,d6
	move.l	d2,d7
	clr.l	PFV_TEP(a5)
	clr.l	PFV_TEP+4(a5)
	moveq	#0,d4			; lift7 (b2): d4 = 1: K0 = the last compose's second tile (PFV_LK2): its TE and
	ifd	L7MEMO			; lift7 (b2): off unless L7MEMO (deferred 255: no gain in the game)
	cmp.l	PFV_LK2(a5),d5		; bank planes stand (nothing writes TEs or PFV_BK between two composes)
	bne.s	.k0
	move.l	PFV_LTE(a5),a0
	lea	PFD_TE+2*MAP_TE_SIZE(a5),a1
	cmp.l	a1,a0			; the memo's TE in slot 2 (where K2 decodes): not used
	beq.s	.k0
	moveq	#1,d4
	bra.s	.k0t
	endc
.k0:	lea	PFD_TE(a5),a0
	bsr	pf_decode		; d5 key -> a0 = its TE
.k0t:	move.l	a0,PFV_TEP(a5)
	move.l	d6,d5
	lea	PFD_TE+MAP_TE_SIZE(a5),a0
	bsr	pf_decode
	move.l	a0,PFV_TEP+4(a5)
	move.l	d7,d5
	beq.s	.k2n			; no second tile: no memo
	lea	PFD_TE+2*MAP_TE_SIZE(a5),a0
	bsr	pf_decode
	bmi.s	.k2f			; the decode failed: no memo
	move.l	d7,PFV_LK2(a5)		; the memo: the key's flips, bank and tile, its TE
	clr.b	PFV_LK2(a5)
	move.l	a0,PFV_LTE(a5)
	move.l	a0,PFV_TEP+8(a5)
	bra.s	.n2
.k2f:	move.l	a0,PFV_TEP+8(a5)
.k2n:	moveq	#-1,d0
	move.l	d0,PFV_LK2(a5)
.n2:	moveq	#1,d0			; lift7 (b1): PFV_FGN: the FG tile known not opaque (pf_cdiff .lc), no loop
	tst.b	PFV_FGN(a5)
	bne.s	.oq
	move.l	PFV_TEP+4(a5),a0	; the FG tile (K1) opaque: PFD_OPQC bit of the entry
	lea	TE_MASK(a0),a0
	moveq	#-1,d0
	moveq	#16-1,d1
.op:	and.w	(a0),d0
	lea	TE_LINE(a0),a0
	dbf	d1,.op
.oq:	moveq	#0,d1
	move.w	16+2(sp),d1
	bfclr	PFD_OPQC(a5){d1:1}
	addq.w	#1,d0
	bne.s	.tr
	bfset	PFD_OPQC(a5){d1:1}
.tr:	lea	pf_banktab(pc),a3	; bank planes as long pairs (planes 4-5, 6-7)
	lea	PFV_BK(a5),a4
	movem.l	(sp),d0-d2
	tst.w	d4			; lift7 (b2): K0's bank planes = the last compose's K2's (PFV_BK+16)
	beq.s	.b0
	move.l	PFV_BK+16(a5),(a4)+
	move.l	PFV_BK+20(a5),(a4)+
	bra.s	.b1
.b0:	bsr	pf_bk
.b1:	move.l	d1,d0
	bsr	pf_bk
	move.l	d2,d0
	bsr	pf_bk
	ifd	PF_XSUB
	btst	#28,d2			; a sub-cell X offset xo (K2 bits 24-27): the BG TE = the left cell's shifted
	beq.s	.nxs			; left by xo with the right cell's coming in (into slot 0: K0's own slot or
	rol.l	#8,d2			; free, K2's is slot 2 or a cache line); the bank planes mixed the same way
	moveq	#15,d0
	and.w	d2,d0			; d0 = xo (1..15)
	moveq	#16,d1
	sub.w	d0,d1			; d1 = 16 - xo
	moveq	#-1,d2
	lsr.w	d1,d2
	move.w	d2,d3
	swap	d2
	move.w	d3,d2			; d2 = the right cell's pixels, in both words
	move.l	PFV_TEP(a5),a0
	move.l	PFV_TEP+8(a5),a1
	lea	PFD_TE(a5),a2
	move.l	a2,PFV_TEP(a5)
	moveq	#2*16-1,d7
.xsl:	move.l	(a0)+,d3
	lsl.l	d0,d3
	move.l	(a1)+,d4
	lsr.l	d1,d4
	eor.l	d3,d4
	and.l	d2,d4
	eor.l	d3,d4
	move.l	d4,(a2)+
	btst	#0,d7
	bne.s	.xsn
	addq.l	#2,a0			; a line's end: the mask words (a lower layer's is not read)
	addq.l	#2,a1
	addq.l	#2,a2
.xsn:	dbf	d7,.xsl
	lea	PFV_BK(a5),a0		; K0's bank planes: K2's where the right cell shows
	moveq	#2-1,d7
.xsb:	move.l	16(a0),d6
	move.l	(a0),d4
	eor.l	d4,d6
	and.l	d2,d6
	eor.l	d6,d4
	move.l	d4,(a0)+
	dbf	d7,.xsb
.nxs:
	endc
	moveq	#0,d0
	move.w	16+2(sp),d0		; entry index (saved d4, low word)
	lsl.l	#8,d0
	add.l	#MAP_CCACHE,d0
	move.l	d0,a2			; a2 = output cell
	move.l	44(sp),a3		; deferred 255 (c): the caller's a3 = the shown entry (pf_mcw compares), 0: none
	movem.l	PFV_BK(a5),d4-d5	; BG bank planes
	movem.l	PFV_BK+8(a5),d2-d3	; FG bank planes
	eor.l	d4,d2
	eor.l	d5,d3
	movem.l	PFV_TEP(a5),a0-a1	; the BG and FG TEs
	moveq	#0,d0
	move.w	PFV_OFF(a5),d0
	bne.s	.yo
	moveq	#16-1,d7
	bsr	pf_mrg
	bra.s	.done
.yo:	tst.w	PFV_LIFT(a5)
	bne.s	.ly
	mulu.w	#TE_LINE,d0
	add.l	d0,a1			; upper FG cell from line OFF
	moveq	#16-1,d7
	sub.w	PFV_OFF(a5),d7
	bsr	pf_mrg
	movem.l	PFV_BK+16(a5),d2-d3	; lower FG cell from line 0
	eor.l	d4,d2
	eor.l	d5,d3
	move.l	PFV_TEP+8(a5),a1
	move.w	PFV_OFF(a5),d7
	subq.w	#1,d7
	bsr	pf_mrg
	bra.s	.done
.ly:	mulu.w	#TE_LINE,d0		; lift mode: the FG (a1) from line 0 over the upper BG cell from
	add.l	d0,a0			; line OFF, then over the lower BG cell from line 0
	moveq	#16-1,d7
	sub.w	PFV_OFF(a5),d7
	bsr	pf_mrg
	movem.l	PFV_BK+16(a5),d4-d5	; the lower BG cell's bank planes
	movem.l	PFV_BK+8(a5),d2-d3
	eor.l	d4,d2
	eor.l	d5,d3
	move.l	PFV_TEP+8(a5),a0
	move.w	PFV_OFF(a5),d7
	subq.w	#1,d7
	bsr	pf_mrg
.done:	move.l	a3,d0			; deferred 255 (c): a3 <> 0: all 64 longs equal the shown entry
	beq.s	.dn
	move.w	#1,PFV_SAME(a5)
.dn:	tst.l	PFV_LOG(a5)
	beq.s	.x
	bsr	pf_now
	sub.l	PFV_T0(a5),d0
	add.l	d0,PFV_CCK(a5)
.x:	movem.l	(sp)+,d0-d7/a0-a4
	rts

; d0 = key; writes its bank planes 4-5 and 6-7 as two longs at (a4)+. a3 = pf_banktab.
pf_bk:
	move.l	d1,-(sp)
	swap	d0
	moveq	#3,d1
	and.w	d0,d1
	move.l	(a3,d1.w*4),(a4)+
	lsr.w	#2,d0
	and.w	#3,d0
	move.l	(a3,d0.w*4),(a4)+
	move.l	(sp)+,d1
	rts

; d5 = key, a0 = a TE slot. Out: a0 = the key's TE. Deferred 255, the TE cache (PFV_TEC set): a
; TE is a pure function of (tile, flips), so a hit returns the cached line (no decode); a miss
; decodes into the set's line (into the slot when the line holds one of this compose's earlier TEs,
; PFV_TEP); a tile not in the store leaves the line free (decoded again once its block is loaded).
; Direct-mapped, PFV_TEM + 1 sets: tag = key & $00C03FFF, set = (tile ^ flips << 6 << PFV_TES) & PFV_TEM (lift6:
; flip x at bit 7, y at 8 up to 512 sets, today's hash; above, the flips at the mask's top two bits).
; lift7 (b0): trashes d0-d3 / a1 (pf_compose, the only caller, holds nothing there); N set: the decode failed.
pf_decode:
	move.l	PFV_TEC(a5),d2
	beq.s	.dec
	ifd	PF_TEC
	move.l	d5,d3
	and.l	#$00c03fff,d3		; the tag: flips (bits 22-23), tile
	move.l	d3,d0
	swap	d0			; bits 6-7: flip x, y
	move.w	PFV_TES(a5),d1
	lsl.w	d1,d0
	eor.w	d3,d0
	and.w	PFV_TEM(a5),d0		; the set
	move.l	d2,a1
	lea	(a1,d0.w*4),a1		; a1 = its tag
	moveq	#0,d1
	move.w	d0,d1
	mulu.w	#MAP_TE_SIZE,d1
	add.l	PFV_TEL(a5),d1		; d1 = its line
	cmp.l	(a1),d3
	bne.s	.mis
	move.l	d1,a0			; a hit
	bra.s	.x
.mis:	cmp.l	PFV_TEP(a5),d1		; the line holds this compose's BG / FG TE: into the slot
	beq.s	.dec
	cmp.l	PFV_TEP+4(a5),d1
	beq.s	.dec
	move.l	d1,a0
	moveq	#-1,d0
	move.l	d0,(a1)			; free until the decode succeeds
	bsr.s	.dec1
	bmi.s	.x
	move.l	d3,(a1)
	bra.s	.x
	endc
.dec:	bsr.s	.dec1
.x:	rts
.dec1:	move.l	a0,-(sp)		; gfx_decode of the tile set into (a0): d0 >= 0, flags set
	move.l	d5,d1
	swap	d1
	lsr.w	#6,d1
	and.w	#GFX_FLIPX|GFX_FLIPY,d1	; attr bit 6 = flip x, bit 7 = flip y
	or.w	#GFX_SET_TILE,d1
	move.w	d5,d0
	and.w	#$3fff,d0
	bsr	gfx_decode
	addq.l	#1,PFS_TEDEC(a5)
	move.l	(sp)+,a0
	tst.l	d0
	bpl.s	.ok
	addq.l	#1,PFS_DECFAIL(a5)
.ok:	tst.l	d0
	rts

; pf_merge: d7 + 1 lines; a0 = BG tile entry line, a1 = FG tile entry line (TE: planes 0-3,
; mask), a2 = output cell line (planes 0-7); d4 / d5 = BG bank planes 4-5 / 6-7, d2 / d3 = the
; same XOR the FG bank planes. Output = BG where the FG mask is 0, else FG; planes 4-7 = bank
; bits. Advances a0, a1, a2; trashes d0, d1, d6, d7.
; deferred 255 (c): a3 = 0 -> pf_merge; else pf_mcw: pf_merge comparing each long with (a3)+ BEFORE writing it
; (exact when a3 = a2); at the first difference the line restarts in pf_merge with a3 = 0.
pf_mrg:
	ifnd	PF_NOC			; the bench: a3 = 0 always (pf_shown), no pf_mcw
	move.l	a3,d6
	beq.s	pf_merge
pf_mcw:
.l:	move.w	TE_MASK(a1),d1
	move.w	d1,d6
	swap	d1
	move.w	d6,d1			; d1 = mask:mask
	move.l	(a0)+,d0		; planes 0-1
	move.l	(a1)+,d6
	eor.l	d0,d6
	and.l	d1,d6
	eor.l	d0,d6
	cmp.l	(a3)+,d6
	bne.s	.d0
	move.l	d6,(a2)+
	move.l	(a0)+,d0		; planes 2-3
	move.l	(a1)+,d6
	eor.l	d0,d6
	and.l	d1,d6
	eor.l	d0,d6
	cmp.l	(a3)+,d6
	bne.s	.d1
	move.l	d6,(a2)+
	move.l	d2,d6			; planes 4-5
	and.l	d1,d6
	eor.l	d4,d6
	cmp.l	(a3)+,d6
	bne.s	.d2
	move.l	d6,(a2)+
	move.l	d3,d6			; planes 6-7
	and.l	d1,d6
	eor.l	d5,d6
	cmp.l	(a3)+,d6
	bne.s	.d3
	move.l	d6,(a2)+
	addq.l	#2,a0			; skip the mask word
	addq.l	#2,a1
	dbf	d7,.l
	rts
.d3:	subq.l	#4,a2			; back to the line's start
.d2:	subq.l	#4,a2
.d1:	subq.l	#4,a2
	subq.l	#4,a0
	subq.l	#4,a1
.d0:	subq.l	#4,a0
	subq.l	#4,a1
	sub.l	a3,a3
	; fall through: the line again, no compare
	endc
pf_merge:
.l:	move.w	TE_MASK(a1),d1
	move.w	d1,d6
	swap	d1
	move.w	d6,d1			; d1 = mask:mask
	move.l	(a0)+,d0		; planes 0-1
	move.l	(a1)+,d6
	eor.l	d0,d6
	and.l	d1,d6
	eor.l	d0,d6
	move.l	d6,(a2)+
	move.l	(a0)+,d0		; planes 2-3
	move.l	(a1)+,d6
	eor.l	d0,d6
	and.l	d1,d6
	eor.l	d0,d6
	move.l	d6,(a2)+
	move.l	d2,d6			; planes 4-5
	and.l	d1,d6
	eor.l	d4,d6
	move.l	d6,(a2)+
	move.l	d3,d6			; planes 6-7
	and.l	d1,d6
	eor.l	d5,d6
	move.l	d6,(a2)+
	addq.l	#2,a0			; skip the mask word
	addq.l	#2,a1
	dbf	d7,.l
	rts

	cnop	0,4
pf_banktab:	dc.l	$00000000,$ffff0000,$0000ffff,$ffffffff

; d0 = r_cpu (the render's CPU clock, m2api.i; T6: was r_now, which counted a tick that ran
; while the planning was suspended) with the interrupt mask raised to at least 3
pf_now:
	move.w	sr,-(sp)
	move.w	(sp),d0
	and.w	#$0700,d0
	cmp.w	#$0300,d0
	bhs.s	.ok
	move.w	(sp),d0
	and.w	#$f8ff,d0
	or.w	#$0300,d0
	move.w	d0,sr
.ok:	bsr	r_cpu
	move.w	(sp)+,sr
	rts

; ---------------------------------------------------------------- the target's copy plan
; For each window column of the target: copy it completely if the buffer's last window did not
; contain it, if its version differs from the clean background's, or on a full redraw; else
; copy its dirty cells. Equal masks of adjacent columns become one rectangle; each run of cell
; rows one dirty-list entry (= one bq_copy8 in pf_emit). a5 = MAP_PFDATA; trashes d0-d7/a0-a4.
pf_plan:
	lea	PFD_BUFA(a5),a4
	tst.w	PFV_BUF(a5)
	beq.s	.a
	lea	PFD_BUFB(a5),a4
.a:	move.l	PFV_SERIAL(a5),PB_SER(a4)
	move.l	PFV_CL(a5),d6
	moveq	#0,d5
	move.w	PFV_RL(a5),d5
	lea	PFD_MASK(a5),a3
	moveq	#0,d4			; d4 = the buffer's last window is usable
	tst.w	PFV_FULL(a5)
	bne.s	.c
	tst.w	PB_VALID(a4)
	beq.s	.c
	moveq	#1,d4
.c:	move.w	#$ffff,d0
	move.l	PFD_CLEAN+PCC_VER(a5,d5.w*8),d1
	tst.w	d4
	beq.s	.m
	cmp.l	PB_PCL(a4),d6
	blt.s	.m
	cmp.l	PB_PCR(a4),d6
	bgt.s	.m
	cmp.l	PB_VER(a4,d5.w*4),d1
	bne.s	.m
	move.w	PB_DIRTY(a4,d5.w*2),d0
.m:	move.w	d0,(a3)+
	move.l	d1,PB_VER(a4,d5.w*4)
	clr.w	PB_DIRTY(a4,d5.w*2)
	addq.l	#1,d6
	addq.w	#1,d5
	cmp.w	#24,d5
	blo.s	.nr
	moveq	#0,d5
.nr:	cmp.l	PFV_CR(a5),d6
	ble.s	.c
	move.l	PFV_CL(a5),PB_PCL(a4)
	move.l	PFV_CR(a5),PB_PCR(a4)
	move.w	#1,PB_VALID(a4)
	lea	PFD_DIRTY(a5),a2
	clr.w	PD_COUNT(a2)
	moveq	#0,d0
	tst.w	PFV_FULL(a5)
	beq.s	.fl
	moveq	#PDF_ALL,d0
.fl:	move.w	d0,PD_FLAGS(a2)
	ifnd	PF_SCN1OFF
	lea	pf_cst(pc),a1
	cmp.l	#MAP_CLEAN_BASE,pf_cdst-pf_cst(a1)
	beq.s	.s1
	move.w	#1,(a1)			; deferred 286: a direct render: no copies (the target holds the window); the
	rts				; clean background's pixels lag its records until the next render that is not a scene
.s1:
	endc
	lea	PD_ENTRY(a2),a1		; a1 = next entry
	lea	PFD_MASK(a5),a3
	move.l	PFV_CR(a5),d7
	sub.l	PFV_CL(a5),d7		; d7 = columns - 1
	moveq	#0,d6			; d6 = k (window column index)
.g:	move.w	(a3,d6.w*2),d0
	bne.s	.g1
	addq.w	#1,d6
	bra.s	.gn
.g1:	move.w	d6,d1			; d1 = j: first column with another mask
.g2:	addq.w	#1,d1
	cmp.w	d7,d1
	bgt.s	.g3
	cmp.w	(a3,d1.w*2),d0
	beq.s	.g2
.g3:	move.w	d1,d2
	sub.w	d6,d2			; d2 = width
	bsr	pf_runs
	move.w	d1,d6
.gn:	cmp.w	d7,d6
	ble.s	.g
	rts

; d0 = row mask, d6 = first window column index, d2 = width; a1 = next entry, a2 = dirty
; list. Appends one entry per run of rows; counts copies and words.
pf_runs:
	movem.l	d0-d5,-(sp)
	move.l	PFV_CL(a5),d4
	add.w	d6,d4			; d4 = bitmap word column
	moveq	#0,d3			; row
.r:	btst	d3,d0
	bne.s	.s
	addq.w	#1,d3
	cmp.w	#16,d3
	blo.s	.r
	bra.s	.x
.s:	move.w	d3,d5			; run start
.e:	addq.w	#1,d3
	cmp.w	#16,d3
	bhs.s	.w
	btst	d3,d0
	bne.s	.e
.w:	move.w	d4,(a1)+		; PDE_X
	move.w	d5,d1
	lsl.w	#4,d1
	move.w	d1,(a1)+		; PDE_Y
	move.w	d2,(a1)+		; PDE_W
	move.w	d3,d1
	sub.w	d5,d1			; rows
	cmp.w	#$ffff,d0
	bne.s	.cc
	add.w	d2,PFV_NCOLS(a5)	; whole columns
	bra.s	.cw
.cc:	move.w	d1,-(sp)
	mulu.w	d2,d1
	add.w	d1,PFV_NCCOPY(a5)	; cells
	move.w	(sp)+,d1
.cw:	lsl.w	#4,d1
	move.w	d1,(a1)+		; PDE_H
	addq.w	#1,PD_COUNT(a2)
	mulu.w	d2,d1
	lsl.l	#3,d1
	add.l	d1,PFV_PFWORDS(a5)	; w x h x 8 plane rows
	cmp.w	#16,d3
	blo.s	.r
.x:	movem.l	(sp)+,d0-d5
	rts

	ifd	PFRG
; ================================================================ the lift ring (deferred 255, PF_RING)
; In lift mode a lift step recomposes every see-through cell on the CPU (the FG over the moved BG) and copies it into
; the clean background and the target. Ring mode keeps the BG's tiles instead in a ring of 16 tile rows (8 planes,
; interleaved like the screen, the window's columns only), written when they change, and in group 4 blits every window
; cell's see-through pixels from it into the target: D = A B + ~A C, A = the cell's see-through mask (16 lines x 8
; plane rows), B = the ring at the cell's BG line, C = D = the target. The clean background's window cells stay as
; they were (stale under the window); restores (group 3) bring that into the target, the compose after them puts the
; BG right. The ring, the masks and the tables take the cell cache's entries RG_CC .. 511 (pf_alloc keeps to the
; rest). Leaving recomposes every see-through cell into the clean background (dirty in both buffers).

; From pf_prepare before pf_clean (this render's window, scroll and flags known). a5 = MAP_PFDATA.
pf_rmode:
	movem.l	d0-d1/a0,-(sp)
	ifd	PFRP2
	bsr	pf_rpre		; P2: d1.w = 1: this render wants ring mode (the measured choice or a probe's phase)
	else
	moveq	#1,d1
	endc
	clr.w	PFV_RX(a5)
	tst.w	PFV_RM(a5)
	beq.s	.off
	tst.w	PFV_RNX(a5)
	bne.s	.ex
	tst.w	d1		; P2: the choice leaves ring mode
	beq.s	.ev
	bsr	pf_rsame
	bne.s	.ex
	addq.l	#1,PFS_RREN(a5)
	lea	PFD_RCH(a5),a0
	moveq	#0,d0
	moveq	#24/2-1,d1
.c:	move.l	d0,(a0)+
	dbf	d1,.c
	bra.s	.x
.ev:	bsr	pf_rexit		; P2: a chosen exit (as any exit: the full recompose below), no cool-down
	clr.w	PFV_RCOOL(a5)
	bra.s	.ev2
.ex:	bsr	pf_rexit
	move.w	#8,PFV_RCOOL(a5)
.ev2:	tst.w	PFV_INVAL(a5)
	bne.s	.x
	move.w	#1,PFV_LMOVE(a5)	; every see-through cell composed again (pf_cdiff) into the clean background, and
	move.w	#1,PFV_RX(a5)	; none skipped (pf_shown: none; the clean's window cells are stale)
	bra.s	.x
.off:	tst.w	PFV_RCOOL(a5)
	beq.s	.t
	subq.w	#1,PFV_RCOOL(a5)
	bra.s	.x
.t:	tst.w	PFV_LMOVE(a5)	; entered on a lift step
	beq.s	.x
	tst.l	PFV_INVAL(a5)	; INVAL, FULL
	bne.s	.x
	tst.w	PFV_LIFT(a5)
	beq.s	.x
	ifd	PF_XFG
	tst.w	PFV_RYL(a5)	; hw27 X2: only a lift entered by the Y rule
	beq.s	.x
	endc
	tst.w	d1		; P2 (decision 116): the measured choice (was decision 114's gate: cpu_type < 40)
	beq.s	.x
	ifd	PF_XSUB
	tst.w	PFD_XOF(a5)
	bne.s	.x
	endc
	bsr	pf_rent
.x:
	ifd	PFRP2
	bsr	pf_rpost		; P2: the probe's phases (RM = this render's mode)
	ifd	P2_EXP		; (proof builds: P2's state into MAP_R_STATS +64 .. +95)
	lea	MAP_R_STATS+64,a0
	move.w	PFV_PST(a5),(a0)+
	move.w	PFV_PCH(a5),(a0)+
	move.l	PFS_RPRB(a5),(a0)+
	move.l	PFS_RSW(a5),(a0)+
	move.l	PFS_RABT(a5),(a0)+
	move.l	PFV_PTA(a5),(a0)+
	move.l	PFV_PTB(a5),(a0)+
	move.l	PFS_RENT(a5),(a0)+
	move.l	PFS_RREN(a5),(a0)+
	move.w	PFV_PIV(a5),(a0)+
	move.w	PFV_PPN(a5),(a0)+
	endc
	endc
	movem.l	(sp)+,d0-d1/a0
	rts

	ifd	PFRP2
; P2 (deferred 255, decision 116): the ring chosen by measurement. At a lift's start and every PRP_DUE frames a probe
; times PRP_K renders (wall time, r_now) of the current choice, then of the other mode (PRP_W renders first: the switch
; and the next), and keeps the faster (the other mode only if faster by 1/32; an early stop after 3 renders when it is
; slower by 1/8). Every timed render must be a lift step in the phase's mode, else the probe aborts (retry later).
; The switch itself is the ring's own entry (pf_rent: the fill) and exit (pf_rexit, the full recompose).
	ifd	PF_RPT
PRP_W	= 1	; pftest (PF_RPT): short phases, no wait, the choice changed at every probe
PRP_WN	= 1
PRP_K	= 2
PRP_KS	= 1
PRP_DUE	= 0
PRP_DUEX	= 0
PRP_RETRY	= 0
	else
PRP_W	= 2	; warm-up renders of a ring phase (the switch, then one)
PRP_WN	= 4	; of a phase without the ring (the exit's recompose, the cell cache refilled)
PRP_K	= 8	; timed renders of a phase
PRP_KS	= 3	; log2 PRP_K
PRP_DUE	= 500	; frames from a probe to the next (10 s)
PRP_DUEX	= 2000	; at most (40 s): the interval doubles after a probe the other mode lost clearly
PRP_RETRY	= 100	; frames from an aborted probe to the next try
	endc
PRP_NEW	= 100	; frames without a lift render: the next one starts a new lift (the prior choice, a probe at once)

; Before pf_rmode's choice. Out d1.w = 1: this render wants ring mode. Trashes d0.
pf_rpre:
	move.w	PFV_LMOVE(a5),PFV_PSTP(a5)
	tst.w	PFV_LIFT(a5)
	beq.s	.nl
	ifd	PF_XFG
	tst.w	PFV_RYL(a5)
	beq.s	.nl
	endc
	move.l	STATUS+ST_FRAMES,d0
	sub.l	PFV_PLST(a5),d0
	cmp.l	#PRP_NEW,d0
	blo.s	.ol
	move.l	STATUS+ST_FRAMES,PFV_PDUE(a5)	; a new lift: the prior, a probe at once
	clr.w	PFV_PST(a5)
	move.w	#PRP_DUE,PFV_PIV(a5)
	ifd	PFT_PF
	move.w	#1,PFV_PCH(a5)
	else
	moveq	#0,d0
	cmp.w	#40,cpu_type	; the prior: decision 114's gate (the ring on a 68020 / 68030)
	scs	d0
	and.w	#1,d0
	move.w	d0,PFV_PCH(a5)
	endc
.ol:	move.l	STATUS+ST_FRAMES,PFV_PLST(a5)
	tst.w	PFV_PST(a5)
	bne.s	.w
	tst.w	PFV_PSTP(a5)	; a probe starts at a lift step, when due, no cool-down
	beq.s	.w
	tst.w	PFV_RCOOL(a5)
	bne.s	.w
	move.l	STATUS+ST_FRAMES,d0
	sub.l	PFV_PDUE(a5),d0
	bmi.s	.w
	move.w	#1,PFV_PST(a5)
	clr.w	PFV_PN(a5)
	bra.s	.w
.nl:	tst.w	PFV_PST(a5)	; not a lift render: a probe aborts
	beq.s	.w
	bsr	pf_rabt
.w:	move.w	PFV_PCH(a5),d1
	cmp.w	#2,PFV_PST(a5)
	bne.s	.r
	eor.w	#1,d1
.r:	rts

; After pf_rmode's choice (PFV_RM = this render's mode): the probe's phases. Trashes d0-d1.
pf_rpost:
	movem.l	d2-d5,-(sp)
	move.w	PFV_PST(a5),d2
	beq	.x
	move.w	PFV_PCH(a5),d5	; d5 = the phase's mode
	cmp.w	#2,d2
	bne.s	.p1
	eor.w	#1,d5
.p1:	move.w	PFV_PN(a5),d3
	addq.w	#1,d3
	move.w	d3,PFV_PN(a5)
	sub.w	#PRP_W+1,d3	; n = timed renders before this one (< 0: warm-up)
	ifne	PRP_WN-PRP_W
	tst.w	d5
	bne.s	.p2
	subq.w	#PRP_WN-PRP_W,d3
.p2:
	endc
	tst.w	d3
	bmi	.x
	bsr	pf_rclk
	tst.w	d3
	bne.s	.m
	move.l	d0,PFV_PT0(a5)	; the timed span starts at this render
	bra.s	.chk
.m:	sub.l	PFV_PT0(a5),d0	; d0 = the time of n renders
	cmp.w	#PRP_K,d3
	beq.s	.done
	cmp.w	#2,d2
	bne.s	.chk
	cmp.w	#3,d3
	blo.s	.chk
	move.l	PFV_PTA(a5),d1	; the other mode: an early stop when TB K > TA n (1 + 1/8)
	mulu.l	d3,d1
	move.l	d1,d4
	lsr.l	#3,d4
	add.l	d4,d1
	move.l	d0,d4
	lsl.l	#PRP_KS,d4
	cmp.l	d1,d4
	bls.s	.chk
	move.l	d0,PFV_PTB(a5)
	moveq	#0,d1		; the choice kept
	moveq	#1,d5		; clearly: the interval doubles
	bra.s	.dec
.chk:	tst.w	PFV_PSTP(a5)	; a timed render: a lift step in the phase's mode
	beq.s	.ab
	cmp.w	PFV_RM(a5),d5
	beq	.x
.ab:	bsr	pf_rabt
	bra.s	.x
.done:	cmp.w	#2,d2
	beq.s	.d2
	move.l	d0,PFV_PTA(a5)	; the choice timed: the other mode next
	move.w	#2,PFV_PST(a5)
	clr.w	PFV_PN(a5)
	bra.s	.x
.d2:	move.l	d0,PFV_PTB(a5)
	move.l	PFV_PTA(a5),d1	; the other mode wins when TB < TA (1 - 1/32)
	move.l	d1,d4
	lsr.l	#5,d4
	sub.l	d4,d1
	cmp.l	d1,d0
	shs	d1		; $ff: kept
	ext.w	d1
	addq.w	#1,d1		; 1: changed
	moveq	#0,d5
.dec:	move.w	d3,PFV_PPN(a5)
	ifd	PF_RPT
	moveq	#1,d1		; pftest: the choice changed at every probe
	endc
	tst.w	d1
	beq.s	.kp
	eor.w	#1,PFV_PCH(a5)	; (phase 2 runs it already: no switch back)
	addq.l	#1,PFS_RSW(a5)
	moveq	#0,d5
.kp:	addq.l	#1,PFS_RPRB(a5)
	clr.w	PFV_PST(a5)
	moveq	#0,d0
	move.w	PFV_PIV(a5),d0
	tst.w	d5
	beq.s	.k0
	add.w	d0,d0
	cmp.w	#PRP_DUEX,d0
	bls.s	.k1
	move.w	#PRP_DUEX,d0
	bra.s	.k1
.k0:	move.w	#PRP_DUE,d0
.k1:	move.w	d0,PFV_PIV(a5)
	add.l	STATUS+ST_FRAMES,d0
	move.l	d0,PFV_PDUE(a5)
.x:	movem.l	(sp)+,d2-d5
	rts

pf_rabt:
	move.l	d0,-(sp)
	clr.w	PFV_PST(a5)
	addq.l	#1,PFS_RABT(a5)
	move.l	STATUS+ST_FRAMES,d0
	add.l	#PRP_RETRY,d0
	move.l	d0,PFV_PDUE(a5)
	move.l	(sp)+,d0
	rts

pf_rclk:				; d0 = r_now (wall time, CCK)
	move.w	sr,-(sp)
	ori.w	#$0300,sr
	bsr	r_now
	move.w	(sp)+,sr
	rts
	endc

; Z = 1: ring mode stays (no full redraw, lift mode, no sub-cell X offset, the window where it was). Trashes d0.
pf_rsame:
	tst.l	PFV_INVAL(a5)	; INVAL, FULL
	bne.s	.n
	tst.w	PFV_LIFT(a5)
	beq.s	.o
	ifd	PF_XSUB
	tst.w	PFD_XOF(a5)
	bne.s	.n
	endc
	move.l	PFV_CL(a5),d0
	cmp.l	PFV_RCL(a5),d0
	bne.s	.n
	move.l	PFV_CR(a5),d0
	cmp.l	PFV_RCR(a5),d0
	bne.s	.n
	move.l	PFV_OC(a5),d0
	cmp.l	PFV_ROC(a5),d0
	bne.s	.n
	move.w	PFV_FC(a5),d0
	cmp.w	PFV_RFC(a5),d0
	bne.s	.n
	move.w	PFV_Y(a5),d0
	cmp.w	PFV_RY(a5),d0
.n:	rts
.o:	moveq	#1,d0	; Z = 0
	rts

; Ring mode ends: the cache's entries RG_CC .. 511 free, last read by the previous render's chain (its serial), PFD_SHI
; none. a5 = MAP_PFDATA.
pf_rexit:
	movem.l	d0-d2/a0,-(sp)
	clr.l	PFV_RM(a5)	; RM, RX
	clr.w	PFV_RNX(a5)
	move.w	#MAP_CC_ENTRIES-1,PFV_CCM(a5)
	move.l	PFV_SERIAL(a5),d0
	subq.l	#1,d0
	moveq	#-1,d1
	lea	PFD_CENT+RG_CC*CE_SIZE(a5),a0
	move.w	#MAP_CC_ENTRIES-RG_CC-1,d2
.e:	move.l	d1,CE_K0(a0)
	move.l	d0,CE_SER(a0)
	lea	CE_SIZE(a0),a0
	dbf	d2,.e
	bsr	pf_rshi
	movem.l	(sp)+,d0-d2/a0
	rts

pf_rshi:
	movem.l	d0-d1/a0,-(sp)
	lea	PFD_SHI(a5),a0
	moveq	#0,d1
	move.w	#24*16/2-1,d0
.c:	move.l	d1,(a0)+
	dbf	d0,.c
	movem.l	(sp)+,d0-d1/a0
	rts

; The cell cache keeps entries 0 .. RG_CC - 1 (the hash rebuilt from them), the rest free; PFD_SHI none.
pf_rfence:
	movem.l	d0-d5/a0/a2,-(sp)
	lea	PFD_HASH(a5),a0
	moveq	#-1,d0
	move.w	#PF_HBUCKETS-1,d1
.h:	move.w	d0,(a0)+
	dbf	d1,.h
	moveq	#0,d4
.l:	move.w	d4,d5
	lsl.w	#4,d5
	lea	PFD_CENT(a5,d5.w),a2
	move.l	CE_K0(a2),d0
	bmi.s	.n
	move.l	CE_K1(a2),d1
	move.l	CE_K2(a2),d2
	PF_HASH	d0,d1,d2,d3,d5
	move.w	PFD_HASH(a5,d3.w*2),PFD_NEXT(a5,d4.w*2)
	move.w	d4,PFD_HASH(a5,d3.w*2)
.n:	addq.w	#1,d4
	cmp.w	#RG_CC,d4
	blo.s	.l
	moveq	#-1,d0
	moveq	#0,d1
	lea	PFD_CENT+RG_CC*CE_SIZE(a5),a2
	move.w	#MAP_CC_ENTRIES-RG_CC-1,d2
.f:	move.l	d0,CE_K0(a2)
	move.l	d1,CE_SER(a2)
	lea	CE_SIZE(a2),a2
	dbf	d2,.f
	move.w	#RG_CC-1,PFV_CCM(a5)
	clr.w	PFV_RING(a5)
	bsr	pf_rshi
	movem.l	(sp)+,d0-d5/a0/a2
	rts

; From pf_rmode: ring mode begins if the window fits (at most 14 rows, the masks beside the ring). a5 = MAP_PFDATA.
pf_rent:
	movem.l	d0-d7/a0-a4/a6,-(sp)
	ifd	r_c1e
	move.l	PFV_SERIAL(a5),d0	; the previous render's chain may still read entries >= RG_CC (bq_cell): its end
	subq.l	#1,d0	; first
	cmp.l	PFV_RELSER(a5),d0
	bls.s	.w
	bsr	r_c1e
	dc.w	8
	addq.l	#1,PFS_RWAIT(a5)
.w:
	endc
	bsr	pf_rfence
	clr.w	PFV_RBAD(a5)	; pass 1: the window cells (see-through, a see-through pixel on a shown line)
	moveq	#0,d3
	move.w	#16,PFV_RI0(a5)
	move.w	#-1,PFV_RI1(a5)
	move.l	#$7fffffff,PFV_RC0(a5)
	move.l	#$80000000,a3	; the last column
	move.l	PFV_CL(a5),d6
	moveq	#0,d5
	move.w	PFV_RL(a5),d5
.c1:	moveq	#0,d7
.i1:	move.w	PFD_OPQ(a5,d5.w*2),d0
	btst	d7,d0
	bne.s	.n1
	bsr	pf_rmk
	beq.s	.n1
	addq.w	#1,d3
	cmp.w	PFV_RI0(a5),d7
	bge.s	.a1
	move.w	d7,PFV_RI0(a5)
.a1:	cmp.w	PFV_RI1(a5),d7
	ble.s	.b1
	move.w	d7,PFV_RI1(a5)
.b1:	cmp.l	PFV_RC0(a5),d6
	bge.s	.d1
	move.l	d6,PFV_RC0(a5)
.d1:	cmp.l	a3,d6
	ble.s	.n1
	move.l	d6,a3
.n1:	addq.w	#1,d7
	cmp.w	#16,d7
	blo.s	.i1
	addq.l	#1,d6
	addq.w	#1,d5
	cmp.w	#24,d5
	blo.s	.r1
	moveq	#0,d5
.r1:	cmp.l	PFV_CR(a5),d6
	ble	.c1
	tst.w	PFV_RBAD(a5)
	bne	.fail
	tst.w	d3
	beq	.fail
	move.w	PFV_RI1(a5),d0
	sub.w	PFV_RI0(a5),d0
	cmp.w	#13,d0	; at most 14 rows: 15 BG rows a render, 16 with the next one's (the ring's rows)
	bhi	.fail
	move.l	a3,d0
	sub.l	PFV_RC0(a5),d0
	addq.l	#1,d0
	move.w	d0,PFV_RW(a5)
	lsl.w	#4,d0
	move.w	d0,PFV_RLB(a5)
	mulu.w	#RG_LINES,d0
	move.l	#RG_AREA1,d1
	sub.l	d0,d1
	move.l	d1,PFV_RBUF(a5)	; the ring at the room's end
	move.l	#RG_AREA0,d0
	move.l	d0,PFV_RSLK(a5)
	moveq	#0,d1
	move.w	PFV_RW(a5),d1
	lsl.l	#6,d1	; 16 rows x W x 4
	add.l	d1,d0
	move.l	d0,PFV_RLST(a5)
	moveq	#0,d1
	move.w	d3,d1
	lsl.l	#4,d1
	add.l	d1,d0
	move.l	d0,PFV_RHSH(a5)
	lsr.l	#2,d1
	add.l	d1,d0
	move.l	d0,PFV_RMSK(a5)
	move.w	d3,PFV_RN(a5)
	cmp.l	PFV_RBUF(a5),d0
	bhi	.fail
	clr.w	PFV_RNM(a5)	; pass 2: the masks and the compose list
	move.l	PFV_RLST(a5),a4
	move.l	PFV_CL(a5),d6
	moveq	#0,d5
	move.w	PFV_RL(a5),d5
.c2:	moveq	#0,d7
.i2:	move.w	PFD_OPQ(a5,d5.w*2),d0
	btst	d7,d0
	bne	.n2
	bsr	pf_rmk
	beq	.n2
	bsr	pf_rmput
	bmi	.fail
	move.l	a0,RGE_MASK(a4)
	move.l	d6,d0
	add.l	d0,d0
	move.w	d7,d1
	mulu.w	#16*MAP_BM_LINE,d1
	add.l	d1,d0
	move.l	d0,RGE_TOFF(a4)
	move.l	d6,d0
	sub.l	PFV_RC0(a5),d0
	add.w	d0,d0
	move.w	d0,RGE_K2(a4)
	move.w	d7,RGE_I(a4)
	move.w	d5,RGE_R(a4)
	lea	RGE_SIZE(a4),a4
.n2:	addq.w	#1,d7
	cmp.w	#16,d7
	blo	.i2
	addq.l	#1,d6
	addq.w	#1,d5
	cmp.w	#24,d5
	blo.s	.r2
	moveq	#0,d5
.r2:	cmp.l	PFV_CR(a5),d6
	ble	.c2
	lea	PFD_RROW(a5),a0	; every ring row empty
	moveq	#-1,d0
	moveq	#16/2-1,d1
.q:	move.l	d0,(a0)+
	dbf	d1,.q
	lea	PFD_RSER(a5),a0
	moveq	#0,d0
	moveq	#16-1,d1
.sq:	move.l	d0,(a0)+
	dbf	d1,.sq
	lea	PFD_RCH(a5),a0
	moveq	#24/2-1,d1
.hq:	move.l	d0,(a0)+
	dbf	d1,.hq
	move.l	PFV_CL(a5),PFV_RCL(a5)
	move.l	PFV_CR(a5),PFV_RCR(a5)
	move.l	PFV_OC(a5),PFV_ROC(a5)
	move.w	PFV_FC(a5),PFV_RFC(a5)
	move.w	PFV_Y(a5),PFV_RY(a5)
	move.w	#1,PFV_RM(a5)
	clr.w	PFV_RNX(a5)
	addq.l	#1,PFS_RENT(a5)
	addq.l	#1,PFS_RREN(a5)
	bra.s	.x
.fail:	bsr	pf_rexit
	addq.l	#1,PFS_RFAIL(a5)
	move.w	#256,PFV_RCOOL(a5)
.x:	movem.l	(sp)+,d0-d7/a0-a4/a6
	rts

; d5 = residue r, d7 = row i: the cell's FG's see-through mask on the shown lines (Y .. Y + WIN_H - 1) into PFD_RMB
; (16 w); d0 = their OR, Z = 1: none. A failed decode sets PFV_RBAD.
pf_rmk:
	movem.l	d1-d6/a0-a1,-(sp)
	move.w	d5,d0
	lsl.w	#7,d0
	move.w	d7,d1
	lsl.w	#3,d1
	add.w	d1,d0
	move.l	PFD_KEYS(a5,d0.w),d5	; the grid layer's (the FG's) raw long
	PF_NORM	d5,0,d1
	lea	PFD_TE(a5),a0
	bsr	pf_decode	; a0 = its TE (trashes d0-d3 / a1)
	bpl.s	.ok
	move.w	#1,PFV_RBAD(a5)
.ok:	move.w	d7,d2
	lsl.w	#4,d2
	move.w	PFV_Y(a5),d3
	sub.w	d2,d3	; the cell's first shown line (may be < 0)
	move.w	d3,d4
	add.w	#WIN_H-1,d4	; its last (may be > 15)
	lea	PFD_RMB(a5),a1
	moveq	#0,d0
	moveq	#0,d6
.l:	moveq	#0,d1
	cmp.w	d3,d6
	blt.s	.h
	cmp.w	d4,d6
	bgt.s	.h
	move.w	TE_MASK(a0),d1
	not.w	d1	; see-through: the FG's mask clear
.h:	move.w	d1,(a1)+
	or.w	d1,d0
	lea	TE_LINE(a0),a0
	addq.w	#1,d6
	cmp.w	#16,d6
	blo.s	.l
	tst.w	d0
	movem.l	(sp)+,d1-d6/a0-a1
	rts

; The mask in PFD_RMB: a0 = the same mask made before, else a new one (256 bytes: each line's word in its 8 plane rows).
; N = 1: no room left (the ring's start).
pf_rmput:
	movem.l	d0-d4/a1-a3,-(sp)
	lea	PFD_RMB(a5),a1
	moveq	#0,d0
	moveq	#16-1,d1
.hh:	moveq	#0,d2
	move.w	(a1)+,d2
	rol.l	#5,d0
	add.l	d2,d0
	dbf	d1,.hh
	move.l	PFV_RHSH(a5),a2
	move.l	PFV_RMSK(a5),a0
	move.w	PFV_RNM(a5),d1
	bra.s	.fn
.f:	cmp.l	(a2)+,d0
	bne.s	.fs
	lea	PFD_RMB(a5),a1
	moveq	#0,d3
	moveq	#16-1,d2
.fc:	move.w	(a1)+,d4
	cmp.w	(a0,d3.w),d4
	bne.s	.fs
	add.w	#16,d3
	dbf	d2,.fc
	moveq	#0,d1	; found: N = 0
	bra.s	.x
.fs:	lea	256(a0),a0
.fn:	dbf	d1,.f
	lea	256(a0),a1
	cmp.l	PFV_RBUF(a5),a1
	bhi.s	.no
	move.l	d0,(a2)
	addq.w	#1,PFV_RNM(a5)
	lea	PFD_RMB(a5),a1
	move.l	a0,a3
	moveq	#16-1,d2
.w:	move.w	(a1)+,d4
	move.w	d4,(a3)+
	move.w	d4,(a3)+
	move.w	d4,(a3)+
	move.w	d4,(a3)+
	move.w	d4,(a3)+
	move.w	d4,(a3)+
	move.w	d4,(a3)+
	move.w	d4,(a3)+
	dbf	d2,.w
	moveq	#0,d1	; N = 0
	bra.s	.x
.no:	moveq	#-1,d1	; N = 1
.x:	movem.l	(sp)+,d0-d4/a1-a3
	rts

; From pf_cdiff .lc in ring mode (d0 = FG, d1 / d4 = BG upper / lower, d5 = r, d7 = i, a6 = the records, a2 = the
; second keys): a see-through cell whose FG did not change takes its BG from the ring: its records take the keys
; (pf_cdiff's compares), PFD_SHI none, no compose (the clean cell stays as it was). Else (an FG change) the cell goes on
; to pf_chg, marked in PFD_RCH (no ring compose for it in this render); a see-through one ends ring mode at the next
; render. Out: Z = 1: done here.
pf_rcell:
	movem.l	d2/a0,-(sp)
	move.w	PFD_OPQ(a5,d5.w*2),d2
	btst	d7,d2
	bne.s	.chg	; an opaque cell whose FG changed
	cmp.l	(a6),d0
	bne.s	.win	; a window cell's FG changed
	move.l	d1,4(a6)
	move.l	d4,(a2,d7.w*4)
	move.w	d5,d2
	lsl.w	#4,d2
	or.w	d7,d2
	clr.w	PFD_SHI(a5,d2.w*2)
	moveq	#0,d2	; Z = 1
	movem.l	(sp)+,d2/a0
	rts
.win:	st	PFV_RNX(a5)
.chg:	lea	PFD_RCH(a5,d5.w*2),a0
	move.w	(a0),d2
	bset	d7,d2
	move.w	d2,(a0)
	moveq	#1,d2	; Z = 0
	movem.l	(sp)+,d2/a0
	rts

; Ring mode, from pf_prepare after pf_clean: the BG rows of window rows i0 .. i1 + 1 (RA = the offset layer's row of
; window row 0) into ring rows tr & 15: the tiles whose raw long changed, all of a row that held another tilemap row.
; A ring row the previous render's chain may still read (PFD_RSER > PFV_RELSER): that chain's end first.
pf_rfill:
	movem.l	d0-d7/a0-a4/a6,-(sp)
	clr.l	PFV_TEP(a5)
	clr.l	PFV_TEP+4(a5)
	clr.l	PFV_TEP+8(a5)
	moveq	#0,d6
	move.w	PFV_FGROWA(a5),d6
	lsr.w	#7,d6	; RA
	add.w	PFV_RI0(a5),d6	; t
	move.w	PFV_RI1(a5),d7
	sub.w	PFV_RI0(a5),d7
	addq.w	#1,d7	; rows - 1
.row:	moveq	#31,d4
	and.w	d6,d4	; tr
	moveq	#15,d3
	and.w	d4,d3	; q
	move.l	PFV_RSLK(a5),a2
	move.w	d3,d0
	mulu.w	PFV_RW(a5),d0
	lsl.l	#2,d0
	add.l	d0,a2	; the row's keys
	move.l	PFV_RBUF(a5),a1
	move.w	d3,d0
	lsl.w	#4,d0
	mulu.w	PFV_RLB(a5),d0
	add.l	d0,a1	; ring line 16 q
	moveq	#0,d2	; d2.b: the whole row; bit 8: waited
	cmp.w	PFD_RROW(a5,d3.w*2),d4
	beq.s	.same
	st	d2
.same:	move.l	PFV_BGV(a5),a3
	move.w	d4,d0
	lsl.w	#7,d0
	add.w	d0,a3	; the offset layer's tilemap row tr
	move.l	PFV_RC0(a5),d1
	add.l	PFV_OC(a5),d1
	ifd	PF_XFG	; the offset layer's column: w + FC with PF_XFG (pf_clean); else w (lift mode swaps the
	add.w	PFV_FC(a5),d1	; pointers after adding FC: the grid's column is w + FC)
	endc
	move.w	d7,-(sp)
	move.w	PFV_RW(a5),d7
	subq.w	#1,d7
.k:	moveq	#31,d0
	and.w	d1,d0
	move.l	(a3,d0.w*4),d5
	tst.b	d2
	bne.s	.wr
	cmp.l	(a2),d5
	beq.s	.nk
.wr:	btst	#8,d2
	bne.s	.wd
	bset	#8,d2
	move.l	PFD_RSER(a5,d3.w*4),d0
	cmp.l	PFV_RELSER(a5),d0
	bls.s	.wd
	bsr	pf_rwait
.wd:	bsr	pf_rtile
	bpl.s	.ok
	not.l	d5	; the decode failed: written again next render
.ok:	move.l	d5,(a2)
	addq.l	#1,PFS_RTILE(a5)
.nk:	addq.l	#4,a2
	addq.l	#2,a1
	addq.w	#1,d1
	dbf	d7,.k
	move.w	(sp)+,d7
	move.w	d4,PFD_RROW(a5,d3.w*2)
	move.l	PFV_SERIAL(a5),PFD_RSER(a5,d3.w*4)
	addq.w	#1,d6
	dbf	d7,.row
	movem.l	(sp)+,d0-d7/a0-a4/a6
	rts

pf_rwait:
	ifd	r_c1e
	movem.l	d0-d7/a0-a6,-(sp)
	bsr	r_c1e	; the waiting render's chain end (it reads the ring row)
	dc.w	8
	movem.l	(sp)+,d0-d7/a0-a6
	endc
	addq.l	#1,PFS_RWAIT(a5)
	rts

; d5 = a BG raw long, a1 = its ring slot (line 16 q, column k), d3 = q: the tile's 16 lines, planes 0-3 from its TE,
; 4-7 its bank's; for q = 0 lines 256-271 too. Out: N = 1: the decode failed. a5 = MAP_PFDATA.
pf_rtile:
	movem.l	d0-d7/a0-a4/a6,-(sp)
	move.w	d3,a6
	move.l	a1,a4
	PF_NORM	d5,16,d1	; the BG layer's key
	move.l	d5,d6
	lea	PFD_TE(a5),a0
	bsr	pf_decode	; a0 = its TE (trashes d0-d3 / a1)
	smi	d7
	move.l	a0,a2
	move.l	d6,d0
	movem.l	a3-a4,-(sp)
	lea	pf_banktab(pc),a3
	lea	PFD_RMB(a5),a4
	bsr	pf_bk
	movem.l	(sp)+,a3-a4
	movem.w	PFD_RMB(a5),d0-d1/d4-d5	; planes 4, 5, 6, 7
	move.w	PFV_RW(a5),d3
	add.w	d3,d3	; a plane row's bytes
	move.w	PFV_RLB(a5),d6
	move.l	a4,a1
.p:	move.l	a2,a0
	move.l	a1,a3
	moveq	#16-1,d2
.l:	move.l	a3,a4
	move.w	(a0)+,(a4)
	add.w	d3,a4
	move.w	(a0)+,(a4)
	add.w	d3,a4
	move.w	(a0)+,(a4)
	add.w	d3,a4
	move.w	(a0)+,(a4)
	add.w	d3,a4
	move.w	d0,(a4)
	add.w	d3,a4
	move.w	d1,(a4)
	add.w	d3,a4
	move.w	d4,(a4)
	add.w	d3,a4
	move.w	d5,(a4)
	addq.l	#2,a0	; the mask word
	add.w	d6,a3
	dbf	d2,.l
	move.w	a6,d2
	bne.s	.x
	move.w	#1,a6	; ring row 0: lines 256-271 too
	moveq	#0,d2
	move.w	d6,d2
	lsl.l	#8,d2
	add.l	d2,a1
	bra.s	.p
.x:	tst.b	d7
	movem.l	(sp)+,d0-d7/a0-a4/a6
	rts

; From pf_emit (group 4, after the dirty copies), d3 = the target's base: in ring mode every window cell not composed
; into the clean background in this render (PFD_RCH) gets its see-through pixels from the ring (bq_ring).
pf_rcomp:
	movem.l	d0-d7/a0-a6,-(sp)
	lea	MAP_PFDATA,a5
	tst.w	PFV_RM(a5)
	beq.s	.x
	tst.w	PFV_BUF(a5)
	bmi.s	.x
	moveq	#0,d6
	move.w	PFV_FGROWA(a5),d6
	lsr.w	#3,d6	; 16 RA
	add.w	PFV_OFF(a5),d6	; the ring line of window row 0's line 0 (mod 256)
	move.w	PFV_RN(a5),d7
	subq.w	#1,d7
	move.l	PFV_RLST(a5),a4
	move.w	PFV_RLB(a5),d5
	move.w	PFV_RW(a5),d1
	add.w	d1,d1
	subq.w	#2,d1	; B's modulo: 2 W - 2
.e:	move.w	RGE_R(a4),d0
	move.w	PFD_RCH(a5,d0.w*2),d0
	move.w	RGE_I(a4),d2
	btst	d2,d0
	bne.s	.n
	lsl.w	#4,d2
	add.w	d6,d2
	and.w	#255,d2
	mulu.w	d5,d2
	move.l	PFV_RBUF(a5),a0
	add.l	d2,a0
	add.w	RGE_K2(a4),a0
	move.l	d3,a1
	add.l	RGE_TOFF(a4),a1
	move.l	RGE_MASK(a4),d0
	bsr	bq_ring
.n:	lea	RGE_SIZE(a4),a4
	dbf	d7,.e
.x:	movem.l	(sp)+,d0-d7/a0-a6
	rts
	endc
; ================================================================ pf_emit
; a0 = r_snap, a1 = target view: group 4, one bq_copy8 per dirty-list entry from the clean
; background into the target. Afterwards the target is exact over every word column the window
; touches (playfield only; T3 then restores and draws the objects).
pf_emit:
	movem.l	d0-d4/a0-a2,-(sp)
	move.l	BV_BASE(a1),d3
	lea	MAP_PFDATA+PFD_DIRTY,a2
	move.w	PD_COUNT(a2),d2
	beq.s	.x
	subq.w	#1,d2
	addq.l	#PD_ENTRY,a2
.e:	move.w	PDE_X(a2),d0
	ext.l	d0
	add.l	d0,d0			; 2 x
	move.w	PDE_Y(a2),d1
	mulu.w	#MAP_BM_LINE,d1		; 384 y
	add.l	d1,d0
	lea	MAP_CLEAN_BASE,a0
	add.l	d0,a0
	move.l	d3,a1
	add.l	d0,a1
	move.w	PDE_W(a2),d0
	move.w	PDE_H(a2),d1
	bsr	bq_copy8
	addq.l	#PDE_SIZE,a2
	dbf	d2,.e
.x:
	ifd	PFRG
	bsr	pf_rcomp	; deferred 255: ring mode's compose (d3 = the target's base)
	endc
	movem.l	(sp)+,d0-d4/a0-a2
	rts

; ================================================================ pf_header
; a0 = output, a1 = view: the display header (section 3.2 registers, step-1 formulas):
;   plane p pointer = BASE + 8 ((x - 1) asr 6) + 384 Y + 48 p,  d = (-x) & 63,
;   BPLCON1 = (d & 15) x $11 + ((d >> 4) & 3) x $4400,  x = BV_WX - BV_ORGX.
; 28 moves (112 bytes); with M2_STRIPE 29 moves and a WAIT (120 bytes), as measured by the T1
; verifier (the earlier "23 moves, 92 bytes" was wrong; comment fixed by T6). Out: a0 advanced.
pf_header:
	movem.l	d0-d2,-(sp)
	ifd	CEIL_P6			; c9b1: 8 planes shown in OPTIONS (the pages), 6 elsewhere
	cmp.b	#2,P6_FLMS
	bne.s	.c9p6
	CMOVE	BPLCON0,DISP_BPLCON0_8,a0
	bra.s	.c9p8
.c9p6:	CMOVE	BPLCON0,DISP_BPLCON0,a0
.c9p8:
	else
	CMOVE	BPLCON0,DISP_BPLCON0,a0
	endc
	CMOVE	BPLCON2,DISP_BPLCON2,a0
	ifeq	M2_STRIPE
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	endc
	CMOVE	BPLCON4,DISP_BPLCON4,a0
	CMOVE	FMODE,DISP_FMODE,a0
	CMOVE	DIWSTRT,DISP_DIWSTRT,a0
	CMOVE	DIWSTOP,DISP_DIWSTOP,a0
	CMOVE	DDFSTRT,DISP_DDFSTRT,a0
	CMOVE	DDFSTOP,DISP_DDFSTOP,a0
	CMOVE	BPL1MOD,DISP_BPLMOD,a0
	CMOVE	BPL2MOD,DISP_BPLMOD,a0
	move.l	BV_WX(a1),d0
	sub.l	BV_ORGX(a1),d0		; x
	move.l	d0,d1
	neg.l	d1
	and.w	#63,d1			; d
	moveq	#15,d2
	and.w	d1,d2
	mulu.w	#$11,d2
	lsr.w	#4,d1
	mulu.w	#$4400,d1
	or.w	d2,d1
	move.w	#BPLCON1,(a0)+
	move.w	d1,(a0)+
	subq.l	#1,d0
	asr.l	#6,d0
	lsl.l	#3,d0
	add.l	BV_BASE(a1),d0
	moveq	#0,d1
	move.w	BV_Y(a1),d1
	mulu.w	#MAP_BM_LINE,d1
	add.l	d1,d0			; plane-0 pointer
	move.w	#BPL1PT,d1
	moveq	#MAP_BM_PLANES-1,d2
.p:	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	move.w	d1,(a0)+
	swap	d0
	move.w	d0,(a0)+
	addq.w	#2,d1
	add.l	#MAP_BM_ROW,d0
	dbf	d2,.p
	ifne	M2_STRIPE
	CWAIT	50,0,a0			; below the frame-number stripe (lines 0-49)
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	CMOVE	COLOR00,PF_COL0,a0
	endc
	movem.l	(sp)+,d0-d2
	rts

	ifnd	SND_SET			; (s4m2c) not in the sound-set builds: unreferenced there (pftest only)
; ================================================================ pf_palhdr
; a0 = output, a1 = 256 colour words ($0RGB, 12 bit): M3-style palette loads for a display
; header: per bank (0-7) MOVE BPLCON3 (bank select, LOCT 0), 32 x MOVE COLORxx; then BPLCON3
; back to bank 0 (with BRDRBLNK, or without it under M2_STRIPE). 265 moves, 1,060 bytes.
pf_palhdr:
	movem.l	d0-d3/a1,-(sp)
	moveq	#0,d1			; bank
.b:	move.w	#BPLCON3,(a0)+
	move.w	d1,d0
	ror.w	#3,d0			; bits 15-13
	ifne	M2_STRIPE
	or.w	#DISP_BPLCON3&$1ddf,d0
	else
	or.w	#DISP_BPLCON3&$1dff,d0
	endc
	move.w	d0,(a0)+
	move.w	#COLOR00,d2
	moveq	#32-1,d3
.c:	move.w	d2,(a0)+
	move.w	(a1)+,(a0)+
	addq.w	#2,d2
	dbf	d3,.c
	addq.w	#1,d1
	cmp.w	#8,d1
	blo.s	.b
	ifne	M2_STRIPE
	CMOVE	BPLCON3,DISP_BPLCON3&$ffdf,a0
	else
	CMOVE	BPLCON3,DISP_BPLCON3,a0
	endc
	movem.l	(sp)+,d0-d3/a1
	rts
	endc				; SND_SET

; ================================================================ pf_commit
; a1 = view of the buffer now shown (its render is complete): releases the cell-cache entries of
; renders up to it and clears its full-redraw flag.
pf_commit:
	movem.l	d0/a0/a5,-(sp)
	lea	MAP_PFDATA,a5
	move.w	BV_ID(a1),d0
	cmp.w	#PV_B,d0
	bhi.s	.x
	lea	PFD_BUFA(a5),a0
	tst.w	d0
	beq.s	.a
	lea	PFD_BUFB(a5),a0
.a:	move.l	PB_SER(a0),d0
	ifd	PFT_LAG
	move.l	pf_lagp(pc),-(sp)	; (PFT_LAG, pftest only: C1 S5's pinned-entry case) the previous commit's release
	lea	pf_lagp(pc),a0		; goes now, this one is held back (pf_alloc's second pass releases it)
	move.l	d0,(a0)
	move.l	(sp)+,d0
	endc
	cmp.l	PFV_RELSER(a5),d0
	bls.s	.r
	move.l	d0,PFV_RELSER(a5)
.r:	bclr	#0,BV_FLAGS+1(a1)
.x:	movem.l	(sp)+,d0/a0/a5
	rts
	ifd	PFT_LAG
pf_lagp:	dc.l	0			; (PFT_LAG) the release held back
	endc
	ifd	C1_S3
; pf_cflag / pf_crel (M7 C1 S3): pf_commit's two halves, a1 = the view. pf_cflag clears its full-redraw flag (at
; r_estart); pf_crel releases the cell-cache entries of renders up to its buffer's last render (at r_estart, or with
; S4 after that render's chain end: until then the chain's blits read them).
pf_cflag:
	cmp.w	#PV_B,BV_ID(a1)
	bhi.s	.x
	bclr	#0,BV_FLAGS+1(a1)
.x:	rts
pf_crel:
	btst	#0,BV_FLAGS+1(a1)	; the release = pf_commit with the flag kept (no address field of its own)
	beq	pf_commit
	bsr	pf_commit
	bset	#0,BV_FLAGS+1(a1)
	rts
	endc
