-- Smoke test: run MUG_FRAMES frames, write the final PC to $MUG_OUT/smoke.txt
local out, frames = os.getenv("MUG_OUT"), tonumber(os.getenv("MUG_FRAMES"))
local cpu = manager.machine.devices[":maincpu"]
emu.register_frame_done(function()
  local f = manager.machine.screens[":screen"]:frame_number()
  if f >= frames then
    local fh = io.open(out .. "/smoke.txt", "w")
    fh:write(string.format("frame %d pc %06x\n", f, cpu.state["PC"].value)); fh:close()
    manager.machine:exit()
  end
end)
