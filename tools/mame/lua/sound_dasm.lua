-- Dump MAME's reference disassembly of the Z80 sound program (needs run.py --debug).
-- Output: $MUG_OUT/z80_mame.asm  (ROM-derived: build/ only)
local out = os.getenv("MUG_OUT")
local done = false
emu.register_frame_done(function()
  if done then return end
  done = true
  local dbg = manager.machine.debugger
  dbg:command("dasm " .. out .. "/z80_mame.asm,0,8000,1,audiocpu")
  dbg:command("go")
  manager.machine:exit()
end)
