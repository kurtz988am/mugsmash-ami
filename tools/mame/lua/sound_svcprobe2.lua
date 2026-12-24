-- Probe 2: boot with Service Mode ON (as in rec/cfg), turn it OFF at frame 600
-- without reset; optional soft reset at 700 (env SVCRESET=1).
local out, frames = os.getenv("MUG_OUT"), tonumber(os.getenv("MUG_FRAMES"))
local ports = manager.machine.ioport.ports
local svc = ports[":IN1"].fields["Service Mode"]
svc.user_value = 0
local scr = manager.machine.screens[":screen"]
local cpu = manager.machine.devices[":maincpu"]
local fh = io.open(out .. "/probe.txt", "w")
emu.register_frame_done(function()
  local f = scr:frame_number()
  if f == 600 then svc.user_value = 0x100 end
  if f == 700 and os.getenv("SVCRESET") == "1" then manager.machine:soft_reset() end
  if f % 150 == 0 or f == 690 then
    scr:snapshot(string.format("%s/f%05d.png", out, f))
    fh:write(string.format("frame %d pc %06x in1=%04x\n", f, cpu.state["PC"].value, ports[":IN1"]:read()))
  end
  if f >= frames then fh:close(); manager.machine:exit() end
end)
