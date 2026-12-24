-- Probe: how is the Service Mode DIP (SW1-1) bound, and what does the game do
-- with it?  Mode via env SVC: "boot" = service on from power-up,
-- "toggle" = turn it on at frame 600 without reset, "reset" = on at 600 + soft reset.
local out, frames = os.getenv("MUG_OUT"), tonumber(os.getenv("MUG_FRAMES"))
local mode = os.getenv("SVC") or "boot"
local ports = manager.machine.ioport.ports
local fh = io.open(out .. "/probe.txt", "w")
for tag, p in pairs(ports) do
  for name, f in pairs(p.fields) do
    local ok, seq = pcall(function() return manager.machine.input:seq_to_tokens(f:input_seq("standard")) end)
    fh:write(string.format("%s mask=%04x type=%s name=%s toggle=%s seq=%s def=%04x\n",
      tag, f.mask, tostring(f.type), name, tostring(f.toggle), ok and seq or "?", f.defvalue))
  end
end
local svc = ports[":IN1"].fields["Service Mode"]
if mode == "boot" then svc.user_value = 0 end
local scr = manager.machine.screens[":screen"]
local cpu = manager.machine.devices[":maincpu"]
emu.register_frame_done(function()
  local f = scr:frame_number()
  if mode ~= "boot" and f == 600 then svc.user_value = 0 end
  if mode == "reset" and f == 610 then manager.machine:soft_reset() end
  if f % 150 == 0 then
    scr:snapshot(string.format("%s/%s_f%05d.png", out, mode, f))
    fh:write(string.format("frame %d pc %06x in1=%04x\n", f, cpu.state["PC"].value, ports[":IN1"]:read()))
  end
  if f >= frames then fh:close(); manager.machine:exit() end
end)
