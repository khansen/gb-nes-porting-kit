-- Hardware-only guard library. No implementation symbols or RAM layout.
-- The caller supplies policy limits, the pack target's cartridge_ram_bytes and
-- a predicate for intentional fixture suspension. Register hooks through
-- onExecute/onWrite to preserve observers. Read hooks are not chained: a caller
-- read hook on $4017 or on guarded $6000-$7FFF addresses replaces the guard.
local M={}
function M.install(check,options)
 local cartridgeRam=options.cartridge_ram_bytes
 check(cartridgeRam==0 or cartridgeRam==8192,'guard options need the target cartridge_ram_bytes (0 or 8192)')
 local g={samples=0,dmas=0,minSp=255}
 local control=0
 local nativeExecute,nativeWrite=memory.registerexecute,memory.registerwrite
 local executions,writes={},{ }
 local function enabled() return not options.enabled or options.enabled() end
 function g.stack()
  if not enabled() then return end
  local sp=memory.getregister('s')
  check(type(sp)=='number','runtime stack register unavailable')
  sp=sp%256;g.minSp=math.min(g.minSp,sp);g.samples=g.samples+1
  check(sp>=options.stack_min_sp,'runtime stack bound')
 end
 function g.onExecute(address,callback)
  executions[address]=callback;nativeExecute(address,callback)
 end
 function g.onWrite(address,callback)
  local previous=writes[address]
  if previous then writes[address]=function(...) previous(...);callback(...) end
  else writes[address]=callback end
  nativeWrite(address,writes[address])
 end
 memory.registerexecute=function(address,callback)
  local guard=executions[address]
  if guard then nativeExecute(address,function(...) guard(...);if callback then callback(...) end end)
  else nativeExecute(address,callback) end
 end
 memory.registerwrite=function(address,size,callback)
  if type(size)=='function' or size==nil then callback=size;size=nil end
  if size then nativeWrite(address,size,callback) else nativeWrite(address,callback) end
  for at,guard in pairs(writes) do
   if at>=address and at<address+(size or 1) then
    nativeWrite(at,function(...) guard(...);if callback then callback(...) end end)
   end
  end
 end
 g.onWrite(0x2000,function(_,_,value) control=value end)
 g.onWrite(0x4014,function(_,_,page)
  if not enabled() then return end
  g.stack();g.dmas=g.dmas+1
  check(page>=0 and page<=255 and (not options.dma_page or page==options.dma_page),'runtime OAM DMA page')
  local counts={};local lcd=options.viewport
  if not lcd then return end
  local height=AND(control,32)~=0 and 16 or 8
  for i=0,63 do
   local a=page*256+4*i
   local y=memory.readbyte(a)+1;local tile=memory.readbyte(a+1)
   local attr=memory.readbyte(a+2);local x=memory.readbyte(a+3)
   for dy=0,height-1 do
    local screenY=y+dy
    if screenY<240 then
     counts[screenY]=(counts[screenY] or 0)+1
     if counts[screenY]<=8 then
      local row=AND(attr,128)~=0 and height-1-dy or dy
      local bank=AND(control,8)~=0 and 0x1000 or 0
      local pattern=tile
      if height==16 then bank=AND(tile,1)*0x1000;pattern=AND(tile,254)+math.floor(row/8);row=row%8 end
      local bits=OR(ppu.readbyte(bank+pattern*16+row),ppu.readbyte(bank+pattern*16+row+8))
      for dx=0,7 do
       local bit=AND(attr,64)~=0 and dx or 7-dx
       if AND(bits,2^bit)~=0 and x+dx<256 then
        check(x+dx>=lcd[1] and x+dx<lcd[1]+lcd[3] and screenY>=lcd[2] and screenY<lcd[2]+lcd[4],
              'runtime sprite clipping')
       end
      end
     end
    end
   end
  end
 end)
 -- Catch deep transient stack use even when it unwinds between CPU samples.
 for at=0x100,0x100+options.stack_min_sp do
  g.onWrite(at,function() if enabled() then check(false,'runtime stack bound') end end)
 end
 memory.registerread(0x4017,function() check(false,'runtime controller-2 read') end)
 -- Unless 8 KiB is declared, $6000-$7FFF access fails even if the emulator maps RAM
 -- there. An invalid declaration also keeps the guard when check does not abort.
 if cartridgeRam~=8192 then
  memory.registerread(0x6000,8192,function() check(false,'runtime cartridge RAM read') end)
  for at=0x6000,0x7fff do
   g.onWrite(at,function() check(false,'runtime cartridge RAM write') end)
  end
 end
 return g
end
return M
