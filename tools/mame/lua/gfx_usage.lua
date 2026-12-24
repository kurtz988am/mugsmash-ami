-- gfx_usage.lua: per-frame scan of sprite RAM and both tilemaps -> used tiles.
--
-- Runs in attract mode, with the bot (MUG_GFX_BOT="players:seed") or during
-- .inp playback (leave MUG_GFX_BOT empty and pass --playback/--cfg-from to run.py).
--
-- Every frame (in the frame_done callback, i.e. the state MAME just rendered):
--   * sprites: all 1024 entries; a sprite counts if its 16x16 box intersects the
--     visible area (x -28 / y -16 rules of the driver); tile wrapped mod 24576.
--   * tilemaps: only the cells that intersect the visible 320x240 window at the
--     current effective scroll (tracked exactly like mugsmash_state::reg_w).
--     Every MUG_GFX_ALLCELLS frames (default 30) all 1024 cells are also scanned
--     (tiles that sit in VRAM, visible or not).
-- Output in $MUG_OUT:
--   windows.jsonl  one JSON object per window of MUG_GFX_WINDOW frames (default 60):
--       f0,f1           first/last frame of the window
--       spr, sprp       distinct visible sprite tiles / sprite palettes (0..15)
--       sprx, sprn      the subsets of spr drawn X-flipped / not flipped in the window
--       l0, l0p, l1, l1p  distinct visible tiles / palettes of layer 0 and layer 1
--       l0a, l1a        distinct tiles present anywhere in VRAM (sampled)
--       maxspr          max visible sprite entries in one frame of the window
--       palsum          checksum of palette RAM at the end of the window
--   frames.csv     frame, visible sprite entries (all / non-blank tile), distinct sprite/l0/l1
--                  palettes on screen, effective scroll x/y of both layers (mod 512)
--   pairs.json     at exit: tile -> bitmask, per kind (spr/l0/l1): bits 0-15 = palettes
--                  used, bits 16+ = flip states used (sprites: 16 normal, 17 X-flip;
--                  tilemaps: 16 + (attr>>6 & 3), i.e. 16 none, 17 X, 18 Y, 19 XY)
--   Optional $MUG_ROOT/build/gfx/blank_sprites.txt (written by tools/analysis/gfx_stats.py)
--   lets frames.csv also count visible sprites whose tile is not fully transparent.
--   palram/wNNNNN.bin  palette RAM ($100000, 0x600 bytes) at the end of every window

local out = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES")) or 0
local WIN = tonumber(os.getenv("MUG_GFX_WINDOW") or "60")
local ALLC = tonumber(os.getenv("MUG_GFX_ALLCELLS") or "30")

local bot = nil
local botspec = os.getenv("MUG_GFX_BOT") or ""
if botspec ~= "" then
  local pl, seed = botspec:match("(%d+):(%d+)")
  bot = dofile(os.getenv("MUG_ROOT") .. "/tools/mame/lua/bot.lua")
  bot.install{ players = tonumber(pl), seed = tonumber(seed) }
end

local cpu = manager.machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local screen = manager.machine.screens[":screen"]
os.execute('mkdir -p "' .. out .. '/palram"')

-- scroll tracking (see gfx_capture.lua); handle kept global so it is not GC'd
local regs = {0, 0, 0, 0}
local scr = { fg_x = 0, fg_y = 0, bg_x = 0, bg_y = 0 }
GFX_USAGE_TAPS = {}
GFX_USAGE_TAPS.regs = sp:install_write_tap(0x0c0000, 0x0c0007, "gfx_usage_regs", function(offset, data, mask)
  local o = (offset - 0x0c0000) // 2
  regs[o + 1] = data & 0xffff
  if o == 0 then scr.bg_x = regs[3] + 7
  elseif o == 1 then scr.bg_y = regs[4] + 4
  elseif o == 2 then scr.fg_x = regs[1] + 3
  elseif o == 3 then scr.fg_y = regs[2] + 4 end
end)

local NSPR, NBG = 24576, 16384
local blank = {}
do
  local fh = io.open(os.getenv("MUG_ROOT") .. "/build/gfx/blank_sprites.txt", "r")
  if fh then for l in fh:lines() do local n = tonumber(l); if n then blank[n] = true end end; fh:close() end
end
local function newwin()
  return { spr = {}, sprx = {}, sprn = {}, sprp = {}, l0 = {}, l0p = {}, l1 = {}, l1p = {}, l0a = {}, l1a = {}, maxspr = 0 }
end
local win = newwin()
local wf0 = nil
local pairs_spr, pairs_l0, pairs_l1 = {}, {}, {}
local flips = { spr_fx = 0, spr_n = 0, l0 = {0, 0, 0, 0}, l1 = {0, 0, 0, 0} }
local csv = io.open(out .. "/frames.csv", "w")
csv:write("frame,nspr,nspr_nonblank,nsprpal,nl0pal,nl1pal,fg_x,fg_y,bg_x,bg_y\n")
local wj = io.open(out .. "/windows.jsonl", "w")
local nwin = 0

local function keys(t)
  local a = {}
  for k in pairs(t) do a[#a + 1] = k end
  table.sort(a)
  return "[" .. table.concat(a, ",") .. "]"
end
local function count(t) local n = 0 for _ in pairs(t) do n = n + 1 end return n end

local function scan_layer(raw, sx, sy, tiles, pals, pairmap, flipcnt)
  -- visible window: x 0..319, bitmap y 8..247 -> tilemap pixel (x+sx, y+sy) & 511
  local x0 = sx & 511
  local y0 = (8 + sy) & 511
  local c0, r0 = x0 // 16, y0 // 16
  local ncol = ((x0 % 16) + 319) // 16 + 1
  local nrow = ((y0 % 16) + 239) // 16 + 1
  local fp = {}
  for r = 0, nrow - 1 do
    local row = (r0 + r) & 31
    for c = 0, ncol - 1 do
      local col = (c0 + c) & 31
      local i = row * 32 + col
      local attr, tile = string.unpack(">I2I2", raw, i * 4 + 1)
      tile = tile % NBG
      local pal = attr & 15
      tiles[tile] = true
      pals[pal] = true
      fp[pal] = true
      local fl = (attr >> 6) & 3
      pairmap[tile] = (pairmap[tile] or 0) | (1 << pal) | (1 << (16 + fl))
      flipcnt[fl + 1] = flipcnt[fl + 1] + 1
    end
  end
  return count(fp)
end

local function scan_all(raw, tiles)
  for i = 0, 1023 do
    local _, tile = string.unpack(">I2I2", raw, i * 4 + 1)
    tiles[tile % NBG] = true
  end
end

local function palsum(raw)
  local s = 0
  for i = 1, #raw, 2 do s = (s * 31 + string.unpack(">I2", raw, i)) % 2147483647 end
  return s
end

local function flush(f)
  local pal = sp:read_range(0x100000, 0x1005ff, 8)
  local fh = io.open(string.format("%s/palram/w%05d.bin", out, nwin), "wb"); fh:write(pal); fh:close()
  wj:write(string.format(
    '{"w":%d,"f0":%d,"f1":%d,"maxspr":%d,"palsum":%d,"spr":%s,"sprx":%s,"sprn":%s,"sprp":%s,"l0":%s,"l0p":%s,"l1":%s,"l1p":%s,"l0a":%s,"l1a":%s}\n',
    nwin, wf0, f, win.maxspr, palsum(pal), keys(win.spr), keys(win.sprx), keys(win.sprn), keys(win.sprp), keys(win.l0), keys(win.l0p),
    keys(win.l1), keys(win.l1p), keys(win.l0a), keys(win.l1a)))
  wj:flush()
  nwin = nwin + 1
  win = newwin()
  wf0 = nil
end

local function dump_pairs()
  local function ser(m)
    local a = {}
    for k, v in pairs(m) do a[#a + 1] = string.format('"%d":%d', k, v) end
    return "{" .. table.concat(a, ",") .. "}"
  end
  local fh = io.open(out .. "/pairs.json", "w")
  fh:write(string.format('{"spr":%s,"l0":%s,"l1":%s,"flips":{"spr_fx":%d,"spr_n":%d,"l0":[%d,%d,%d,%d],"l1":[%d,%d,%d,%d]},"windows":%d}\n',
    ser(pairs_spr), ser(pairs_l0), ser(pairs_l1), flips.spr_fx, flips.spr_n,
    flips.l0[1], flips.l0[2], flips.l0[3], flips.l0[4], flips.l1[1], flips.l1[2], flips.l1[3], flips.l1[4], nwin))
  fh:close()
end

emu.register_frame_done(function()
  local f = screen:frame_number()
  if bot then bot.tick(f) end
  if f > 0 then
    if not wf0 then wf0 = f end
    -- sprites
    local s = sp:read_range(0x200000, 0x203fff, 8)
    local nvis, nnb, fp = 0, 0, {}
    for i = 0, 1023 do
      local w0, w1, w2, w3, w4 = string.unpack(">I2I2I2I2I2", s, i * 16 + 1)
      local x = (w0 & 0xff) + ((w1 >> 5) & 1) * 256 - 28
      local y = (w4 & 0xff) + ((w1 >> 4) & 1) * 256 - 16
      if x > -16 and x < 320 and y > -8 and y <= 247 then
        local tile = (((w2 & 0xff) << 8) | (w3 & 0xff)) % NSPR
        local pal = w1 & 15
        nvis = nvis + 1
        if not blank[tile] then nnb = nnb + 1 end
        win.spr[tile] = true
        if (w1 & 0x80) ~= 0 then win.sprx[tile] = true else win.sprn[tile] = true end
        win.sprp[pal] = true
        fp[pal] = true
        pairs_spr[tile] = (pairs_spr[tile] or 0) | (1 << pal) | (1 << (16 + ((w1 >> 7) & 1)))
        if (w1 & 0x80) ~= 0 then flips.spr_fx = flips.spr_fx + 1 else flips.spr_n = flips.spr_n + 1 end
      end
    end
    if nvis > win.maxspr then win.maxspr = nvis end
    -- tilemaps
    local v0 = sp:read_range(0x080000, 0x080fff, 8)
    local v1 = sp:read_range(0x082000, 0x082fff, 8)
    local n0 = scan_layer(v0, scr.fg_x, scr.fg_y, win.l0, win.l0p, pairs_l0, flips.l0)
    local n1 = scan_layer(v1, scr.bg_x, scr.bg_y, win.l1, win.l1p, pairs_l1, flips.l1)
    if f % ALLC == 0 then scan_all(v0, win.l0a); scan_all(v1, win.l1a) end
    csv:write(string.format("%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\n", f, nvis, nnb, count(fp), n0, n1,
      scr.fg_x & 511, scr.fg_y & 511, scr.bg_x & 511, scr.bg_y & 511))
    if f % WIN == 0 then flush(f) end
  end
  if frames > 0 and f >= frames then
    if wf0 then flush(f) end
    dump_pairs()
    csv:close(); wj:close()
    manager.machine:exit()
  end
end)
