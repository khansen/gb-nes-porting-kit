-- The candidate receives only button masks. No observer ever edits CPU state.
local dir = assert(os.getenv("HARNESS_RUN")).."/"
local cfg = dofile(dir.."run.lua")
local trace = assert(io.open(dir.."trace.log","w"))
local samples = assert(io.open(dir.."samples.tsv","w"))
local pixels = assert(io.open(dir.."pixels.bin","wb"))
local mapper = assert(io.open(dir.."selector.tsv","w"))
local guard = dofile(assert(os.getenv("HARNESS_REPLAY_GUARDS")))
local keys = {"right","left","up","down","A","B","select","start"}
local frame, hits, first = 0, 0, nil
local invalid = false
local function displaced(pc, address, value)
    return pc < 0xE000 and address % 2 == 0 and AND(value, 64) ~= 0
end
if cfg.pc then
    -- MMC3 PRG mode 1 displaces the penultimate fixed window. Watch mirrors too.
    memory.registerwrite(0x8000, 0x2000, function(address, size, value)
        if address % 2 == 0 then
            mapper:write(frame,"\t",address,"\t",value,"\n")
            if displaced(cfg.pc, address, value) then invalid = true end
        end
    end)
    -- Synthetic bus control. No mapper writes or CPU injection.
    assert(not displaced(0xC000, 0x8000, 0))
    assert(displaced(0xC000, 0x8000, 64))
    assert(displaced(0xDFFF, 0x9FFE, 64))
    assert(not displaced(0xC000, 0x8001, 64))
    assert(not displaced(0xE000, 0x8000, 64))
    memory.registerexec(cfg.pc, function() hits = hits + 1 end)
end
local function snapshot()
    local line = {}
    for _,box in ipairs(cfg.boxes) do
        local x, y, w, h = unpack(box)
        for row = y, y+h-1 do
            for col = 0, w-1 do
                local _,_,_,index = emu.getscreenpixel(x+col,row,true)
                line[col+1] = string.char(index)
            end
            pixels:write(table.concat(line,"",1,w))
        end
    end
end
emu.speedmode("maximum")
local last = cfg.frames
while frame < last do
    frame = frame+1
    local mask = 0
    if cfg.pc and not first then
        if frame >= 420 and frame <= 422 then mask = 128 end
    else
        local at = frame-(first or 0)
        for _,edge in ipairs(cfg.buttons) do
            if at >= edge[1] and at < edge[1]+edge[2] then mask = edge[3] end
        end
    end
    local pad = {}
    for i,key in ipairs(keys) do pad[key] = AND(mask,2^(i-1)) ~= 0 end
    hits = 0
    joypad.set(1, pad)
    emu.frameadvance()
    guard(trace)
    if hits > 0 and not first then
        first = frame
        last = first + cfg.after
    end
    samples:write(frame,"\t",mask,"\t",hits,"\t",invalid and 1 or 0,"\n")
    if not cfg.pc or first then snapshot() end
end
mapper:close()
samples:close()
pixels:close()
trace:write(guard(trace, true),"\n")
trace:write("COMPLETE\n")
trace:close()
