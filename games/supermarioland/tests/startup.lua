-- Observe the video output and hardware bus. No reads of game-owned memory.
local dir = assert(os.getenv("HARNESS_RUN"))
local core, search, hold, seedA, seedB = dofile(dir.."/settings.lua")
local trace = assert(io.open(dir.."/trace.log", "w"))
local function log(line)
    trace:write(line.."\n")
    trace:flush()
end
local function requireTrue(ok, message)
    if not ok then
        log("FAIL "..message)
        error(message)
    end
end
local file = assert(io.open(dir.."/expected.bin", "rb"))
local expected = file:read("*all")
file:close()
requireTrue(#expected == 256*240, "invalid title picture")

-- The old PPU's frame callback precedes the reference interval by one line.
local origin = 0
emu.registerbefore(function() origin = debugger.getcyclescount() end)
local function phase()
    return debugger.getcyclescount() - origin - (core == 0 and 341/3 or 0)
end
local function inBlank(cycle, cost)
    return cycle >= 0 and cycle + cost < 20*341/3 - 8
end

local watch
local function fault(reason)
    watch.error = watch.error or reason
end
local function setMask(_, _, value)
    local on = AND(value, 0x18) ~= 0
    if on and not watch.on and not inBlank(phase(), 0) then fault("render enable outside VBlank") end
    watch.on = on
end
local function writeData(cycle)
    if watch.writes == 0 and watch.on ~= false then
        fault("missing rendering disable before VRAM")
    elseif not watch.on and watch.irq ~= false then
        fault("missing MMC3 IRQ disable before VRAM")
    elseif watch.on and not inBlank(cycle, 0) then
        fault("visible VRAM write")
    end
    watch.writes = watch.writes + 1
end
local function dma(cycle)
    if watch.on ~= false and not inBlank(cycle, 514) then fault("unsafe OAM DMA") end
    watch.dma = watch.dma + 1
end
local function cartRead() fault("cartridge RAM read") end
local function cartWrite() fault("cartridge RAM write") end
for base = 0x2000, 0x3ff8, 8 do
    memory.registerwrite(base+1, setMask)
    memory.registerwrite(base+7, function() writeData(phase()) end)
end
memory.registerwrite(0xe000, 0x2000, function(address)
    watch.irq = address % 2 == 1
end)
memory.registerwrite(0x4014, function() dma(phase()) end)
memory.registerread(0x6000, 0x2000, cartRead)
memory.registerwrite(0x6000, 0x2000, cartWrite)

-- Exercise the guard predicates separately from the observed bus activity.
local function guardControls()
    local function reject(callback, cycle, reason)
        requireTrue(watch.error == nil, "guard control already failed")
        callback(cycle)
        requireTrue(watch.error == reason, "guard missed "..reason)
        log("REJECT "..reason)
        watch.error = nil
    end
    watch = {writes=0, dma=0}
    reject(writeData, 0, "missing rendering disable before VRAM")
    watch = {writes=0, dma=0, on=false}
    reject(writeData, 0, "missing MMC3 IRQ disable before VRAM")
    watch = {writes=1, dma=0, on=true}
    writeData(100)
    dma(100)
    reject(writeData, 2300, "visible VRAM write")
    reject(dma, 2000, "unsafe OAM DMA")
    reject(cartRead, 0, "cartridge RAM read")
    reject(cartWrite, 0, "cartridge RAM write")
end

local function step()
    joypad.set(1, {})
    emu.frameadvance()
    requireTrue(not watch.error, watch.error or "")
end
local function pixel(x, y)
    local _, _, _, index = emu.getscreenpixel(x, y, true)
    return index
end
local function mismatch(flip)
    for y = 0, 239 do
        for x = 0, 255 do
            local i = 256*y + x + 1
            local value = pixel(x, y)
            if i == flip then value = XOR(value, 1) end
            if value ~= expected:byte(i) then return x, y end
        end
    end
end

local function checkFaults()
    for _, point in ipairs({
        {"center", 128, 96}, {"left", 47, 122}, {"right", 208, 122},
        {"top", 73, 42}, {"bottom", 160, 198}
    }) do
        local name, x, y = unpack(point)
        local i = 256*y + x + 1
        requireTrue(pixel(x, y) == expected:byte(i), name.." control precondition")
        local dx, dy = mismatch(i)
        requireTrue(dx == x and dy == y, name.." one-pixel mutation escaped")
        log("REJECT "..name.." "..x..","..y)
    end
end

local function boot(label, seed)
    -- Require fresh writes and rendering even if Reset preserves the last frame.
    watch = {writes=0, dma=0}
    if seed then
        emu.poweron()
        for i = 0, 2047 do memory.writebyte(i, (37*i + seed) % 256) end
    else
        emu.softreset()
    end
    local last = "no completed initialization"
    for t = 1, search do
        step()
        if watch.writes > 0 and watch.on then
            local x, y = mismatch()
            if not x then
                for n = 1, hold do
                    step()
                    local u, v = mismatch()
                    requireTrue(not u, label.." hold "..n.." pixel "..tostring(u)..","..tostring(v))
                end
                log(string.format("PASS %s anchor=%d hold=%d writes=%d dma=%d",
                                  label, t, hold, watch.writes, watch.dma))
                return
            end
            last = "pixel "..x..","..y
        end
    end
    requireTrue(false, label.." missing stable title within "..search.." frames ("..last..")")
end

local function corruptVideo()
    -- Snapshot all four nametable addresses first so aliasing cannot undo the fault.
    local addresses = {0x2146, 0x2546, 0x2946, 0x2d46, 0x3f01, 0x3f09}
    local before = {}
    for _, address in ipairs(addresses) do before[address] = ppu.readbyte(address) end
    memory.readbyte(0x2002)
    for _, address in ipairs(addresses) do
        memory.writebyte(0x2006, math.floor(address/256))
        memory.writebyte(0x2006, address%256)
        memory.writebyte(0x2007, XOR(before[address], 1))
    end
    for _, address in ipairs(addresses) do
        local value = ppu.readbyte(address)
        requireTrue(value == XOR(before[address], 1), "video corruption ineffective")
        log(string.format("POISON %04x %02x -> %02x", address, before[address], value))
    end
end

emu.speedmode("maximum")
emu.setrenderplanes(true, true)
guardControls()
boot("power-"..seedA, seedA)
checkFaults()
boot("power-"..seedB, seedB)
corruptVideo()
boot("reset", nil)
log("COMPLETE")
trace:close()
emu.pause()
