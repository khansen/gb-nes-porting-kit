-- NTSC replay checks for targets without cartridge RAM. Observe only the bus.
-- PPUMASK transitions and scroll writes may intentionally split a frame.
local core = assert(tonumber(os.getenv("HARNESS_CORE")))
assert(core == 0 or core == 1)
local start, rendering, failure = 0, false, nil
local frames, writes, dmas = 0, 0, 0

local function phase()
    return debugger.getcyclescount() - start - (core == 0 and 341/3 or 0)
end
local function window(on, cycle, cost)
    return not on or (cycle >= 0 and cycle + cost < 20*341/3 - 8)
end
local function fault(reason)
    failure = failure or reason
end
local function mask(_, _, value)
    rendering = AND(value, 0x18) ~= 0
end
local function data(cycle)
    writes = writes + 1
    if not window(rendering, cycle, 0) then fault("PPUDATA outside VBlank") end
end
local function dma(cycle)
    dmas = dmas + 1
    if not window(rendering, cycle, 514) then fault("unsafe OAM DMA") end
end
local function readCart() fault("cartridge RAM read") end
local function writeCart() fault("cartridge RAM write") end

-- Exercise the same predicates as the callbacks without touching the machine.
local function reject(fn, cycle, expected)
    fn(cycle)
    assert(failure == expected, "ineffective replay guard: "..expected)
    failure = nil
end
data(5000)
dma(5000)
mask(nil, nil, 8)
data(2200)
dma(1700)
assert(not failure)
reject(dma, 1800, "unsafe OAM DMA")
mask(nil, nil, 16)
reject(data, -1, "PPUDATA outside VBlank")
reject(data, 2300, "PPUDATA outside VBlank")
reject(readCart, 0, "cartridge RAM read")
reject(writeCart, 0, "cartridge RAM write")
rendering, writes, dmas = false, 0, 0

emu.registerbefore(function()
    start = debugger.getcyclescount()
    frames = frames + 1
end)
for base = 0x2000, 0x3ff8, 8 do
    memory.registerwrite(base+1, mask)
    memory.registerwrite(base+7, function() data(phase()) end)
end
memory.registerwrite(0x4014, function() dma(phase()) end)
memory.registerread(0x6000, 8192, readCart)
memory.registerwrite(0x6000, 8192, writeCart)

-- FCEUX keeps one callback per address and access type. Protect our
-- registrations against later driver hooks, including clears and ranges.
local function protect(register, write)
    return function(address, sizeOrCallback, ...)
        local first, size = tonumber(address), tonumber(sizeOrCallback) or 1
        -- Validate before FCEUX converts the arguments to native integers.
        -- Negative sizes describe the bytes immediately below the address.
        if not first or first % 1 ~= 0 or size % 1 ~= 0 or first < 0 or first > 0x10000
                or first + size < 0 or first + size > 0x10000 then
            fault("invalid CPU hook range")
            return
        end
        if size < 0 then first, size = first + size, -size end
        for addr = first, first + size - 1 do
            local ppu = addr >= 0x2000 and addr < 0x4000 and (addr % 8 == 1 or addr % 8 == 7)
            if (addr >= 0x6000 and addr < 0x8000) or (write and (ppu or addr == 0x4014)) then
                fault(string.format("conflicting %s hook at $%04X", write and "write" or "read", addr))
                return
            end
        end
        return register(address, sizeOrCallback, ...)
    end
end
memory.registerread = protect(memory.registerread, false)
memory.registerwrite = protect(memory.registerwrite, true)
memory.register = memory.registerwrite
emu.registerbefore = function() fault("conflicting frame hook") end
FCEU.registerbefore = emu.registerbefore

return function(trace, finish)
    if failure then
        trace:write("FAIL replay guard at frame ",frames,": ",failure,"\n")
        trace:flush()
        error(failure)
    end
    if not finish then return end
    if frames == 0 then error("missing replay clock") end
    return string.format("GUARDS core=%d frames=%d writes=%d dmas=%d",core,frames,writes,dmas)
end
