-- Experimental hardware-only startup pilot: no symbols or game RAM reads.
local directory=assert(os.getenv('HARNESS_RUN'))
local config=dofile(directory..'/config.lua')
local trace=assert(io.open(directory..'/trace.log','w'))
local function log(message) trace:write(message..'\n');trace:flush() end
local function check(ok,message)
 if not ok then log('FAIL '..message);error(message) end
end
local function read(name)
 local file=assert(io.open(directory..'/'..name..'.pal','rb'))
 local data=file:read('*all');file:close();check(#data==256*240,'expected frame size');return data
end
local copyright,title=read('copyright'),read('title')
local frameStart,rendering,failure=0,false,nil
local resetGuard=false
local function safeWindow(extra)
 local phase=debugger.getcyclescount()-frameStart-(config.core==0 and 341/3 or 0)
 return phase>=0 and phase+extra<20*341/3-8
end
emu.registerbefore(function() frameStart=debugger.getcyclescount() end)
for base=0x2000,0x3ff8,8 do
 memory.registerwrite(base+1,function(_,_,value)
  local nextRendering=AND(value,0x18)~=0
  if nextRendering and not rendering and not safeWindow(0) then failure='rendering enabled outside vblank' end
  rendering=nextRendering
  if not nextRendering then resetGuard=false end
 end)
 memory.registerwrite(base+7,function()
  if resetGuard then failure='reset initialization did not disable rendering before VRAM write'
  elseif rendering and not safeWindow(0) then failure='visible VRAM write outside vblank' end
 end)
end
memory.registerwrite(0x4014,function()
 if rendering and not safeWindow(514) then failure='visible OAM DMA outside vblank' end
end)
memory.registerread(0x6000,8192,function() failure='cartridge RAM read' end)
memory.registerwrite(0x6000,8192,function() failure='cartridge RAM write' end)
local function frame()
 joypad.set(1,{})
 emu.frameadvance();check(not failure,failure or '')
end
local function matches(expected)
 for y=0,239 do for x=0,255 do
  local _,_,_,index=emu.getscreenpixel(x,y,true)
  if index~=expected:byte(y*256+x+1) then return false,x..','..y end
 end end
 return true
end
local function seek(expected,name)
 for elapsed=1,config.anchor_frames do
  frame()
  if matches(expected) then log('ANCHOR '..name..' '..elapsed);return elapsed end
 end
 check(false,'did not reach original '..name)
end
local function poison(seed)
 for address=0,2047 do memory.writebyte(address,(address*37+seed)%256) end
end
local function verifyBoot(name,seed,power)
 failure=nil
 if power then emu.poweron();rendering=false;resetGuard=false
 else resetGuard=rendering;emu.softreset() end
 poison(seed)
 seek(copyright,name..'-copyright')
 local gap=seek(title,name..'-title')
 check(math.abs(gap-config.copyright_gap)<=config.gap_tolerance,'copyright-to-title timing differs: '..gap..' source '..config.copyright_gap)
 for i=1,config.hold_frames do
  frame();local equal,where=matches(title)
  check(equal,'title stability frame '..i..' pixel '..tostring(where))
 end
 log('PASS '..name)
end
emu.speedmode('maximum');emu.setrenderplanes(true,true)
verifyBoot('cold-55',0x55,true)
verifyBoot('cold-a3',0xa3,true)
-- Corrupt hardware nametable/palette storage before console Reset. No game RAM
-- ownership assumptions or injection after the CPU has started its reset path.
local addresses={0x2086,0x2486,0x2886,0x2c86,0x3f09}
local original={}
-- Snapshot before any writes: aliases receive the same replacement, not a
-- second XOR that restores the first physical write under either mirroring.
for _,address in ipairs(addresses) do original[address]=ppu.readbyte(address) end
for _,address in ipairs(addresses) do
 local value=XOR(original[address],1)
 memory.writebyte(0x2006,math.floor(address/256));memory.writebyte(0x2006,address%256)
 memory.writebyte(0x2007,value)
end
for _,address in ipairs(addresses) do
 check(ppu.readbyte(address)~=original[address],'VRAM poisoning ineffective after alias writes')
end
log('POISON all nametable aliases and palette differ')
verifyBoot('console-reset',0x37,false)
log('COMPLETE');trace:close();emu.pause()
