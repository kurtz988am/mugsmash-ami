-- m1_scenario.lua: milestone-1 reference driver. Applies a scripted-input scenario by
-- counting game vblank bodies ("vbl") and dumps the full game state at chosen vbls.
--
-- Normally started by tools/analysis/m1_ref.py, which compiles the scenario JSON
-- (format: docs/m1-reference.md) into $M1_INPUTS and post-processes the outputs.
--
-- vbl counting: every read of the level-6 autovector ($000078) is one IRQ entry, i.e. one
-- game vblank body starting. The body that starts when N bodies have already run is
-- "vbl N" (the first body after the reset entry is vbl 0). The inputs of vbl N are the
-- words IN0-IN3 the game reads from the IRQ entry of vbl N until the IRQ entry of vbl N+1;
-- before the first IRQ (boot, DIP reads) the words of vbl 0 apply. This is exactly what
-- the Amiga HAL does when it writes $180000-$180007 before it calls the vblank body.
--
-- Inputs are forced through a read tap on $180000-$180007 that replaces the value MAME
-- would return, so the result does not depend on MAME's ioport frame timing. MAME's own
-- Coinage DIP is also set from the base words; with no input held, the tap counts any difference
-- between MAME's port value and the compiled word (a check of the bit layout).
--
-- Environment (besides run.py's MUG_OUT / MUG_ROOT):
--   M1_INPUTS   compiled inputs file (lines: "base IN0 IN1 IN2 IN3",
--               "seg FROM TO IN0 IN1 IN2 IN3" (from <= vbl < to), "end VBL"; hex words)
--   M1_DUMP_AT  comma list of vbls to dump at the IRQ entry (default none)
--   M1_SNAP     "0" disables MAME snapshots at the dump vbls
--   M1_FILL     hex byte: pre-fill video/palette/sprite RAM at start (initialisation test)
--
-- Outputs in $MUG_OUT:
--   vbl.csv                 one row per IRQ entry: vbl, MAME frame, logic ticks completed
--                           so far (stores of 1 to $1C17AC), input words, main-loop
--                           flag $1C17AC, scene/area/player bytes $1C0171/$1C0173/$1C01A9,
--                           D6/D5/SP at the IRQ entry, effective scroll (as last written)
--   dumps/vNNNNNN.*         state at the IRQ entry of vbl NNNNNN (before the body runs):
--     .vram0.bin  $080000-$080FFF   .vram1.bin $082000-$082FFF   .pal.bin $100000-$1005FF
--     .spr.bin    $200000-$203FFF   .work.bin  $1C0000-$1CFFFF
--     .stray.bin  $083000-$0830CF as plain RAM would hold it (write shadow; unmapped on MAME)
--     .vram1_prev.bin  layer 1 at the IRQ entry of vbl N-1 (what the Amiga BG renderer
--                      shows at vbl N: it renders after the body of N-1)
--     .regs.json  scroll registers $0C0000-$0C0007 (write shadow), effective scroll values
--                 (as gfx_capture.lua / ref_render.py), $140000-$140007 shadow, inputs, D6/D5
--     .png        MAME's rendering of the frame shown just before this IRQ
--   strays.txt              writes outside the arcade's RAM/IO map (would hit Amiga chip RAM)
--   inputs_check.txt        tap statistics and port-layout mismatches
-- Per-tick CPU costs come from tools/mame/lua/cpu_frames.lua, loaded below (frames.csv,
-- ticks.csv; its frame index is the same vbl index).

local out = os.getenv("MUG_OUT")
local root = os.getenv("MUG_ROOT")
local machine = manager.machine
local cpu = machine.devices[":maincpu"]
local sp = cpu.spaces["program"]
local screen = machine.screens[":screen"]
local dosnap = (os.getenv("M1_SNAP") or "1") ~= "0"

-- ------------------------------------------------------------ inputs ---
local base = {0xffff, 0xffff, 0xffff, 0xffff}
local segs = {}
local endvbl = nil
do
  local path = os.getenv("M1_INPUTS")
  if not path then error("M1_INPUTS not set") end
  local fh = assert(io.open(path, "r"))
  for line in fh:lines() do
    local w = {}
    for t in line:gmatch("%S+") do w[#w + 1] = t end
    if w[1] == "base" then
      for i = 1, 4 do base[i] = tonumber(w[i + 1], 16) end
    elseif w[1] == "seg" then
      segs[#segs + 1] = {from = tonumber(w[2]), to = tonumber(w[3]),
                         v = {tonumber(w[4], 16), tonumber(w[5], 16), tonumber(w[6], 16), tonumber(w[7], 16)}}
    elseif w[1] == "end" then
      endvbl = tonumber(w[2])
    end
  end
  fh:close()
  table.sort(segs, function(a, b) return a.from < b.from end)
end

local want = {}
for n in string.gmatch(os.getenv("M1_DUMP_AT") or "", "%d+") do want[tonumber(n)] = true end

-- MAME's own DIPs: defaults (fresh cfg directory) except Coinage, taken from the base words
do
  local p = machine.ioport.ports[":IN1"]
  local f = p and p.fields["Coinage"]
  if f then f.user_value = base[2] & 0x0e00 end
end

local vbl = -1            -- index of the vblank body that started last (-1 = before the first)
local cur = {base[1], base[2], base[3], base[4]}
local held = false        -- an input segment is active
local segi = 1

local function inputs_for(n)
  while segi <= #segs and segs[segi].to <= n do segi = segi + 1 end
  local s = segs[segi]
  if s and s.from <= n and n < s.to then return s.v, true end
  return base, false
end

do
  local v, h = inputs_for(0)
  cur = {v[1], v[2], v[3], v[4]}; held = h
end

local nreads, nmismatch = 0, 0
local mism = {}
local tap_in = sp:install_read_tap(0x180000, 0x180007, "m1_inputs", function(off, data, mask)
  local i = ((off - 0x180000) >> 1) + 1
  local w = cur[i]
  nreads = nreads + 1
  if not held and ((data ~ w) & mask) ~= 0 then
    nmismatch = nmismatch + 1
    if #mism < 20 then
      mism[#mism + 1] = string.format("vbl %d IN%d mame %04x forced %04x mask %04x", vbl, i - 1, data & 0xffff, w, mask)
    end
  end
  return (w & mask) | (data & ~mask & 0xffff)
end)

-- ------------------------------------------------- write-only shadows ---
local function shadow(lo, hi)
  local t = {lo = lo, hi = hi, b = {}, seen = {}}
  for a = lo, hi do t.b[a] = 0 end
  return t
end
local function shadow_write(t, off, data, mask)
  if mask & 0xff00 ~= 0 and t.b[off] then t.b[off] = (data >> 8) & 0xff; t.seen[off] = true end
  if mask & 0x00ff ~= 0 and t.b[off + 1] then t.b[off + 1] = data & 0xff; t.seen[off + 1] = true end
end
local function shadow_bytes(t)
  local s = {}
  for a = t.lo, t.hi do s[#s + 1] = string.char(t.b[a]) end
  return table.concat(s)
end
local function shadow_word(t, a) return (t.b[a] << 8) | t.b[a + 1] end

local sh_scroll = shadow(0x0c0000, 0x0c0007)
local sh_regs2 = shadow(0x140000, 0x140007)
local sh_stray = shadow(0x083000, 0x0830cf)
local eff = {fg_x = 0, fg_y = 0, bg_x = 0, bg_y = 0}
local scroll_masks = {}

local tap_scroll = sp:install_write_tap(0x0c0000, 0x0c0007, "m1_scroll", function(off, data, mask)
  shadow_write(sh_scroll, off, data, mask)
  scroll_masks[mask] = true
  -- MAME's reg_w latches the effective tilemap scroll when a register is written
  local o = (off - 0x0c0000) >> 1
  local r = function(k) return shadow_word(sh_scroll, 0x0c0000 + 2 * k) end
  if o == 0 then eff.bg_x = r(2) + 7
  elseif o == 1 then eff.bg_y = r(3) + 4
  elseif o == 2 then eff.fg_x = r(0) + 3
  elseif o == 3 then eff.fg_y = r(1) + 4 end
end)
local tap_regs2 = sp:install_write_tap(0x140000, 0x140007, "m1_regs2", function(off, data, mask)
  shadow_write(sh_regs2, off, data, mask)
end)

-- writes outside the arcade RAM/IO map land in Amiga chip RAM (Plan A); log them
local strays = {}
local nstray = {}
local function stray_tap(name)
  return function(off, data, mask)
    if off >= 0x083000 and off <= 0x0830cf then shadow_write(sh_stray, off, data, mask) end
    nstray[name] = (nstray[name] or 0) + 1
    if #strays < 400 then
      strays[#strays + 1] = string.format("%s vbl %d addr %06x data %04x mask %04x pc %06x",
        name, vbl, off, data & 0xffff, mask, cpu.state["PC"].value)
    end
  end
end
local STRAY_RANGES = {
  {"rom", 0x000000, 0x07ffff}, {"vram_gap", 0x081000, 0x081fff}, {"vram_stray", 0x083000, 0x0bffff},
  {"io_c0", 0x0c0008, 0x0fffff}, {"pal_hi", 0x100600, 0x13ffff}, {"io_14", 0x140008, 0x17ffff},
  {"inputs", 0x180000, 0x1bffff}, {"ram_hi", 0x1d0000, 0x1fffff}, {"spr_hi", 0x204000, 0xffffff},
}
local tap_strays = {}
for _, r in ipairs(STRAY_RANGES) do
  tap_strays[#tap_strays + 1] = sp:install_write_tap(r[2], r[3], "m1_stray_" .. r[1], stray_tap(r[1]))
end

-- logic ticks completed: main() stores 1 to $1C17AC at $001A02 once per pass (the vblank
-- body only ever decrements it to 0)
local ticks = 0
local tap_tick = sp:install_write_tap(0x1c17ac, 0x1c17ad, "m1_tick", function(off, data, mask)
  if off == 0x1c17ac and data == 1 then ticks = ticks + 1 end
end)

-- M1_FILL=xx (hex byte): fill the arcade's video/palette/sprite RAM with xx at start, to find
-- out which bytes the game initialises itself (MAME's power-on content is zero)
do
  local fill = os.getenv("M1_FILL")
  if fill and fill ~= "" then
    local v = tonumber(fill, 16)
    for _, r in ipairs({{0x080000, 0x080fff}, {0x082000, 0x082fff}, {0x100000, 0x1005ff}, {0x200000, 0x203fff}}) do
      for a = r[1], r[2] do sp:write_u8(a, v) end
    end
  end
end

-- ------------------------------------------------------------- dumps ---
local dumpdir = out .. "/dumps"
os.execute("mkdir -p '" .. dumpdir .. "'")
local function wfile(path, data)
  local fh = assert(io.open(path, "wb")); fh:write(data); fh:close()
end

local function regs_json(n)
  local function d(t, a) return shadow_word(t, a) end
  local ms = {}
  for m in pairs(scroll_masks) do ms[#ms + 1] = string.format("%d", m) end
  return string.format(
    '{"vbl": %d, "mame_frame": %d, "regs": [%d, %d, %d, %d], "fg_scrollx": %d, "fg_scrolly": %d, ' ..
    '"bg_scrollx": %d, "bg_scrolly": %d, "write_masks": [%s], "regs2": [%d, %d, %d, %d], ' ..
    '"inputs": [%d, %d, %d, %d], "d6": %d, "d5": %d, "sp": %d, "flag_17ac": %d, "ticks": %d}\n',
    n, screen:frame_number(),
    d(sh_scroll, 0x0c0000), d(sh_scroll, 0x0c0002), d(sh_scroll, 0x0c0004), d(sh_scroll, 0x0c0006),
    eff.fg_x, eff.fg_y, eff.bg_x, eff.bg_y, table.concat(ms, ", "),
    d(sh_regs2, 0x140000), d(sh_regs2, 0x140002), d(sh_regs2, 0x140004), d(sh_regs2, 0x140006),
    cur[1], cur[2], cur[3], cur[4],
    cpu.state["D6"].value & 0xffffffff, cpu.state["D5"].value & 0xffffffff,
    cpu.state["SP"].value & 0xffffffff, sp:read_u16(0x1c17ac), ticks)
end

local function dump(n)
  local b = string.format("%s/v%06d", dumpdir, n)
  wfile(b .. ".vram0.bin", sp:read_range(0x080000, 0x080fff, 8))
  wfile(b .. ".vram1.bin", sp:read_range(0x082000, 0x082fff, 8))
  wfile(b .. ".pal.bin", sp:read_range(0x100000, 0x1005ff, 8))
  wfile(b .. ".spr.bin", sp:read_range(0x200000, 0x203fff, 8))
  wfile(b .. ".work.bin", sp:read_range(0x1c0000, 0x1cffff, 8))
  wfile(b .. ".stray.bin", shadow_bytes(sh_stray))
  wfile(b .. ".regs.json", regs_json(n))
  -- the screen bitmap still holds the frame rendered at the vblank that raised this IRQ
  if dosnap then screen:snapshot(b .. ".png") end
end

-- --------------------------------------------------------- vbl count ---
local vf = assert(io.open(out .. "/vbl.csv", "w"))
vf:write("vbl,mame_frame,ticks,in0,in1,in2,in3,flag_17ac,scene_171,area_173,players_1a9,d6,d5,sp,bg_x,bg_y,fg_x,fg_y\n")
local finished = false
local stop_now = false

local tap_vec = sp:install_read_tap(0x78, 0x7b, "m1_vec", function(off, data, mask)
  if off ~= 0x78 or finished then return end
  vbl = vbl + 1
  local v, h = inputs_for(vbl)
  cur = {v[1], v[2], v[3], v[4]}; held = h
  local d6 = cpu.state["D6"].value & 0xffffffff
  local d5 = cpu.state["D5"].value & 0xffffffff
  vf:write(string.format("%d,%d,%d,%04x,%04x,%04x,%04x,%d,%d,%d,%d,%x,%x,%x,%d,%d,%d,%d\n", vbl, screen:frame_number(),
    ticks, cur[1], cur[2], cur[3], cur[4], sp:read_u16(0x1c17ac), sp:read_u8(0x1c0171), sp:read_u8(0x1c0173),
    sp:read_u8(0x1c01a9), d6, d5, cpu.state["SP"].value & 0xffffffff, eff.bg_x, eff.bg_y, eff.fg_x, eff.fg_y))
  if want[vbl + 1] then
    wfile(string.format("%s/v%06d.vram1_prev.bin", dumpdir, vbl + 1), sp:read_range(0x082000, 0x082fff, 8))
  end
  if want[vbl] then dump(vbl) end
  if endvbl and vbl >= endvbl then stop_now = true end
end)

M1_SCENARIO_TAPS = {tap_in, tap_scroll, tap_regs2, tap_vec, tap_tick, tap_strays}

-- per-tick CPU accounting (same vbl index: cpu_frames' frame 0 = first IRQ entry)
dofile(root .. "/tools/mame/lua/cpu_frames.lua")

local function finish()
  if finished then return end
  finished = true
  vf:close()
  local fh = assert(io.open(out .. "/inputs_check.txt", "w"))
  fh:write(string.format("vbls %d\ninput_reads %d\nlayout_mismatches %d\n", vbl + 1, nreads, nmismatch))
  for _, m in ipairs(mism) do fh:write(m .. "\n") end
  fh:close()
  fh = assert(io.open(out .. "/strays.txt", "w"))
  for k, n in pairs(nstray) do fh:write(string.format("# %s %d writes\n", k, n)) end
  for _, s in ipairs(strays) do fh:write(s .. "\n") end
  fh:close()
end
M1_SCENARIO_STOP = emu.add_machine_stop_notifier(finish)

emu.register_frame_done(function()
  if stop_now and not finished then
    finish()
    machine:exit()
  end
end)
