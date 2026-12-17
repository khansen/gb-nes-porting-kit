-- Experimental CPU-event/controller replay. No game symbols or RAM layout.
local directory=assert(os.getenv('HARNESS_RUN'))
local config=dofile(directory..'/config.lua')
local trace=assert(io.open(directory..'/trace.log','w'))
local mismatches=assert(io.open(directory..'/mismatches.jsonl','w'))
local expected=assert(io.open(directory..'/frames.pal','rb'))
local function log(message) trace:write(message..'\n');trace:flush() end
local function check(ok,message) if not ok then log('FAIL '..message);error(message) end end
local guard = dofile(assert(os.getenv("HARNESS_REPLAY_GUARDS")))
local keys={'right','left','up','down','A','B','select','start'}
local choices,updates,frame,hookFailure=0,0,0,nil
memory.registerexec(config.play_update,function() updates=updates+1 end)
memory.registerexec(config.event,function()
 local a=memory.getregister('a')
 if a<0 or a>=#config.pieces or a~=math.floor(a) then hookFailure='invalid canonical piece' end
 local choice=config.choices[choices%#config.choices+1]
 if config.fault=='piece' then choice=(choice+1)%#config.pieces end
 memory.setregister('a',choice)
 choices=choices+1
end)
local function step(mask)
 local buttons={}
 for bit,key in ipairs(keys) do buttons[key]=AND(mask,2^(bit-1))~=0 end
 joypad.set(1,buttons);emu.frameadvance()
 guard(trace);frame=frame+1
 check(not hookFailure,hookFailure or '')
end
local function compare(data)
 check(data and #data==256*240,'expected frame stream truncated')
 local count,first=0,-1
 for y=0,239 do for x=0,255 do
  local _,_,_,pixel=emu.getscreenpixel(x,y,true)
  local p=y*256+x
  if pixel~=data:byte(p+1) then count=count+1;if first<0 then first=p end end
 end end
 return count,first
end
local function saveFrame(name)
 local file=assert(io.open(directory..'/'..name,'wb'))
 for y=0,239 do
  local row={}
  for x=0,255 do local _,_,_,pixel=emu.getscreenpixel(x,y,true);row[#row+1]=string.char(pixel) end
  file:write(table.concat(row))
 end
 file:close()
end
local function readFrame(name)
 local file=assert(io.open(directory..'/'..name..'.pal','rb'))
 local data=file:read('*all');file:close();return data
end
emu.speedmode('maximum');emu.setrenderplanes(true,true)
local title=readFrame('title')
local found=false
for i=1,650 do step(0);if compare(title)==0 then found=true;break end end
check(found,'title anchor not reached')
for i=1,130 do step((i==50 or i==90 or i==130) and 128 or 0) end
for i=1,40 do if updates>=1 then break end;step(0) end
check(choices==3 and updates==1,'gameplay initialization must make exactly three piece choices')
for i=1,6 do step(0) end
check(compare(readFrame('anchor'))==0,'initial gameplay anchor differs')
log('ANCHOR '..frame)
local bad,totalPixels,eventErrors=0,0,0
for i,mask in ipairs(config.tape) do
 if config.fault=='input' and mask==16 then mask=0 end
 step(mask)
 local pixels,first=compare(expected:read(256*240))
 if pixels>0 then
  bad=bad+1;totalPixels=totalPixels+pixels
  saveFrame("actual-"..i..".pal")
  mismatches:write(string.format('{"tick":%d,"pixels":%d,"first_x":%d,"first_y":%d}\n',i,pixels,first%256,math.floor(first/256)))
 end
 if choices~=config.counts[i] or updates~=config.updates[i] then eventErrors=eventErrors+1 end
end
check(expected:read(1)==nil,'unused expected frames')
expected:close();mismatches:close()
log(guard(trace, true))
log('RESULT frames='..#config.tape..' pixel_failures='..bad..' wrong_pixels='..totalPixels..' event_failures='..eventErrors)
check(bad==0 and eventErrors==0,'replay differs: pixels='..bad..' events='..eventErrors)
log('COMPLETE');trace:close();emu.pause()
