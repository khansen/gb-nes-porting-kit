-- NTSC FCEUX frame and write hooks. The old PPU starts a line earlier.
local core = assert(tonumber(os.getenv("HARNESS_CORE")))
assert(core == 0 or core == 1)
local offset = core == 0 and 341/3 or 0
local start, dmaEnd
local delay = 0
local clock = {core=core}

function clock.beforeFrame()
    local now = debugger.getcyclescount()
    if now == dmaEnd then
        -- A transfer can defer the frame hook. Bound that delay from the
        -- previous hook, allowing eight cycles for instruction alignment.
        -- The shortest NTSC frame is (262*341-1)/3 CPU cycles.
        local shortest = (262*341-1)/3
        if start and now - start >= shortest - delay - 8 then
            delay = math.min(512, math.max(0, now - start - shortest + delay + 8))
        else
            delay = 512
        end
    else
        delay = 0
    end
    start, dmaEnd = now, nil
end

function clock.phase()
    return debugger.getcyclescount() - start - offset
end

function clock.dmaStart()
    -- The $4014 write hook runs after FCEUX charges 256 read/write pairs.
    dmaEnd = debugger.getcyclescount()
    return dmaEnd - 512 - start - offset
end

function clock.fits(cycle, cost)
    -- A delayed hook can only shorten the remaining time.
    return cycle >= 0 and cycle + cost + delay < 20*341/3 - 8
end

return clock
