-- m1_irqpts.lua: records where the arcade's vblank interrupt lands in the main thread, for
-- the HAL's exact-lockstep test builds (tools/build/m1.py --irqpts, docs/hal.md section 6).
--
-- Runs tools/mame/lua/m1_scenario.lua (scripted inputs, vbl counting, reference outputs) and
-- adds one more read tap on the level-6 autovector ($000078). At every IRQ entry it writes
-- one row to $MUG_OUT/irqpts.csv:
--   vbl, stacked PC, stacked SR, main-loop flag $1C17AC, gap, D0-D7, A0-A6, and the 16 timer
--   words $1C17AC-$1C17CB as 8 longs t0-t7 (hex)
-- gap (decimal) = 68000 cycles from the previous body's acknowledge write ($140004, its
-- last write before RTE) to this vector fetch; -1 for the first body. A gap that is no
-- longer than RTE + interrupt entry means that the main thread ran no instruction between
-- the two bodies (back to back).
-- The exception frame is already stacked when the vector is fetched, so the interrupted PC
-- is the long at SSP+2. The registers are the main thread's (an IRQ entry changes only SR,
-- SP and PC).
-- Optional: M1_WATCH=hexaddr logs every write to that work-RAM word to $MUG_OUT/watch.csv
-- (vbl, PC, value), used to diagnose lockstep differences.
--
-- Started by tools/build/m1run.py irqpts (through tools/mame/run.py: headless, no window).

local out = os.getenv("MUG_OUT")
local root = os.getenv("MUG_ROOT")
dofile(root .. "/tools/mame/lua/m1_scenario.lua")

local machine = manager.machine
local cpu = machine.devices[":maincpu"]
local sp = cpu.spaces["program"]

local function reg(n)
  local s = cpu.state[n]
  return s and (s.value & 0xffffffff) or 0
end

local f = assert(io.open(out .. "/irqpts.csv", "w"))
f:write("vbl,pc,sr,flag,gap,d0,d1,d2,d3,d4,d5,d6,d7,a0,a1,a2,a3,a4,a5,a6,t0,t1,t2,t3,t4,t5,t6,t7\n")
local n = -1
local CLK = 12000000.0
local t_ack = nil
local function now() return machine.time:as_double() * CLK end
M1_IRQPTS_ACK = sp:install_write_tap(0x140004, 0x140005, "m1_irqpts_ack", function(off, data, mask)
  t_ack = now()
end)
M1_IRQPTS_TAP = sp:install_read_tap(0x78, 0x7b, "m1_irqpts", function(off, data, mask)
  if off ~= 0x78 then return end
  n = n + 1
  local ssp = reg("SP")
  local gap = t_ack and math.floor(now() - t_ack + 0.5) or -1
  local t = {string.format("%d,%x,%x,%x,%d", n, sp:read_u32(ssp + 2), sp:read_u16(ssp), sp:read_u16(0x1c17ac), gap)}
  for i = 0, 7 do t[#t + 1] = string.format("%x", reg("D" .. i)) end
  for i = 0, 6 do t[#t + 1] = string.format("%x", reg("A" .. i)) end
  for i = 0, 7 do t[#t + 1] = string.format("%x", sp:read_u32(0x1c17ac + 4 * i)) end
  f:write(table.concat(t, ",") .. "\n")
end)

local watch = os.getenv("M1_WATCH")
if watch and watch ~= "" then
  local a = tonumber(watch, 16)
  local wf = assert(io.open(out .. "/watch.csv", "w"))
  wf:write("vbl,pc,value\n")
  M1_WATCH_TAP = sp:install_write_tap(a, a + 1, "m1_watch", function(off, data, mask)
    wf:write(string.format("%d,%x,%x\n", n, reg("PC"), data & 0xffff))
  end)
  M1_WATCH_STOP = emu.add_machine_stop_notifier(function() wf:close() end)
end
M1_IRQPTS_STOP = emu.add_machine_stop_notifier(function() f:close() end)
