-- cpu_vidwrites.lua - who feeds the arcade video/sound hardware, and how much.
-- Counts main-CPU writes per frame to each hardware region, and (optionally only
-- inside frame windows, because reading the PC from Lua is slow) per writing PC.
-- Used by docs/analysis/cpu-budget.md to identify routines that only exist to feed
-- the arcade video hardware (candidates for replacement by the Amiga HAL).
--
-- Outputs ($MUG_OUT):
--   vw_frames.csv : frame, then accesses and bytes per region
--   vw_pcs.txt    : region pc count bytes (inside the PC windows)
-- Env:
--   CPU_BOT=0|1|2, CPU_SEED=n  bot players (0 = none / .inp playback)
--   CPU_VW_WINDOWS="a-b,c-d"   MAME frame windows with per-PC attribution
--                              ("all" = every frame; default: none)
local out    = os.getenv("MUG_OUT")
local frames = tonumber(os.getenv("MUG_FRAMES") or "0")
local root   = os.getenv("MUG_ROOT")
local nbot   = tonumber(os.getenv("CPU_BOT") or "0")
local machine = manager.machine
local cpu   = machine.devices[":maincpu"]
local space = cpu.spaces["program"]
local scr   = machine.screens[":screen"]
local bot = nil
if nbot > 0 then
  bot = dofile(root .. "/tools/mame/lua/bot.lua")
  bot.install{ players = nbot, seed = tonumber(os.getenv("CPU_SEED") or "1") }
end

local wins, allwin = {}, false
local ws = os.getenv("CPU_VW_WINDOWS") or ""
if ws == "all" then allwin = true end
for a, b in string.gmatch(ws, "(%d+)-(%d+)") do wins[#wins + 1] = { tonumber(a), tonumber(b) } end
local inwin = allwin
local function update_win(f)
  if allwin then inwin = true; return end
  inwin = false
  for _, w in ipairs(wins) do if f >= w[1] and f <= w[2] then inwin = true end end
end

local REG = {
  { "vram_fg", 0x080000, 0x080fff },
  { "vram_bg", 0x082000, 0x082fff },
  { "scroll",  0x0c0000, 0x0c0007 },
  { "palette", 0x100000, 0x1005ff },
  { "regs2",   0x140000, 0x140007 },
  { "spriteram", 0x200000, 0x203fff },
  { "pal_shadow", 0x1c4000, 0x1c45ff },  -- work-RAM palette copy uploaded by the IRQ
}
local nacc, nbyte = {}, {}
local pcs = {}
local function bytes_of(mask)
  local n = 0
  if mask & 0xff00 ~= 0 then n = n + 1 end
  if mask & 0x00ff ~= 0 then n = n + 1 end
  return n
end
local taps = {}
for i, r in ipairs(REG) do
  nacc[i], nbyte[i] = 0, 0
  taps[#taps + 1] = space:install_write_tap(r[2], r[3], "vw_" .. r[1], function(off, data, mask)
    local b = bytes_of(mask)
    nacc[i] = nacc[i] + 1
    nbyte[i] = nbyte[i] + b
    if inwin then
      local k = (cpu.state["PC"].value << 4) | i
      local e = pcs[k]
      if e then e[1] = e[1] + 1; e[2] = e[2] + b else pcs[k] = { 1, b } end
    end
  end)
end
CPU_VW_TAPS = taps

local ff = io.open(out .. "/vw_frames.csv", "w")
local hdr = { "frame" }
for _, r in ipairs(REG) do hdr[#hdr + 1] = r[1] .. "_acc"; hdr[#hdr + 1] = r[1] .. "_bytes" end
ff:write(table.concat(hdr, ",") .. "\n")

local finished = false
local function finish()
  if finished then return end
  finished = true
  ff:close()
  local pf = io.open(out .. "/vw_pcs.txt", "w")
  pf:write("# region pc accesses bytes (PC as reported inside the tap; may point past the writing instruction)\n")
  local keys = {}
  for k, _ in pairs(pcs) do keys[#keys + 1] = k end
  table.sort(keys, function(a, b) return pcs[a][2] > pcs[b][2] end)
  for _, k in ipairs(keys) do
    pf:write(string.format("%s %06x %d %d\n", REG[k & 15][1], k >> 4, pcs[k][1], pcs[k][2]))
  end
  pf:close()
end
CPU_VW_STOP = emu.add_machine_stop_notifier(finish)

emu.register_frame_done(function()
  if finished then return end
  local f = scr:frame_number()
  if bot then bot.tick(f) end
  local row = { tostring(f) }
  for i = 1, #REG do
    row[#row + 1] = tostring(nacc[i]); row[#row + 1] = tostring(nbyte[i])
    nacc[i], nbyte[i] = 0, 0
  end
  ff:write(table.concat(row, ",") .. "\n")
  update_win(f + 1)
  if frames > 0 and f >= frames then
    finish()
    machine:exit()
  end
end)
