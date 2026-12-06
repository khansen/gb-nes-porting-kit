-- Footage capture on any NES candidate: every frame from power-on, FCEUX's own
-- WAV output, the APU channel volumes, per-frame replay event counts, the input
-- applied and the colours seen. It uses only the binding's event addresses.
-- Run through footage/nes.py, which writes config.lua next to this script.
local dir = assert(os.getenv('HARNESS_RUN'))
local config = dofile(dir..'/config.lua')
local trace = assert(io.open(dir..'/trace.log', 'w'))
local function log(message) trace:write(message, '\n'); trace:flush() end
-- FCEUX cannot yield across pcall, so every failure is logged before it is raised.
local function die(message) log('FAIL '..message); error(message) end
local failure = nil

if not (sound and sound.recordwav and sound.stopwav) then
  die('this FCEUX lacks sound.recordwav; build it with core/tools/build_fceux.py')
end

local out = assert(io.open(dir..'/frames.gd', 'wb'))
local apu = assert(io.open(dir..'/apu.csv', 'w'))
local eventlog = assert(io.open(dir..'/events.csv', 'w'))
local inputlog = assert(io.open(dir..'/input.txt', 'w'))
local keys = {'right', 'left', 'up', 'down', 'A', 'B', 'select', 'start'}   -- mask bits 1, 2, 4 ... 128

-- Replay events at the binding's CPU addresses.
local counts, names = {}, {}
for i, e in ipairs(config.events) do
  names[i] = e.name
  counts[e.name] = 0
  if e.action == 'count' then
    memory.registerexec(e.pc, function() counts[e.name] = counts[e.name] + 1 end)
  else   -- replace_a: CPU A takes the session's next value, cycling through its list
    memory.registerexec(e.pc, function()
      local n = #e.values
      if n == 0 then
        failure = failure or (e.name..' occurred, but the session lists no values for it')
        return
      end
      memory.setregister('a', e.values[counts[e.name] % n + 1])
      counts[e.name] = counts[e.name] + 1
    end)
  end
end
eventlog:write('frame', #names > 0 and ',' or '', table.concat(names, ','), '\n')

-- Learn the RGB colour FCEUX shows for each palette index, from the displayed
-- picture the capture records (FCEUX's raw buffer is still black on frame 1).
-- Sample densely until every game shade has been seen, then now and then. The
-- grid shifts every frame, so small details are reached too.
local palette, missing, remaining = {}, {}, 0
for _, c in ipairs(config.colors) do missing[c] = true; remaining = remaining + 1 end
local function learn(step, frame)
  for y = math.floor(frame / step) % step, 239, step do   -- with x below: every offset in step^2 frames
    for x = frame % step, 255, step do
      local r, g, b, p = emu.getscreenpixel(x, y, false)
      if p ~= nil and palette[p] == nil then
        palette[p] = string.format('%d %d %d', r, g, b)
        if missing[p] then missing[p] = nil; remaining = remaining - 1 end
      end
    end
  end
end

-- Input for a frame: the menu tape (frames from power-on) until gameplay
-- starts, then one mask per frame.
local function input_for(f, start)
  if start and f > start then
    return config.masks[f - start] or die('mask tape exhausted at frame '..f)
  end
  local mask = 0
  for _, p in ipairs(config.tape) do
    if f >= p[1] and f < p[1] + p[3] then mask = OR(mask, p[2]) end
  end
  return mask
end

-- Extensions (named in footage.json): each script returns a function that gets
-- the session, its settings and these hooks. Notes go into the capture record;
-- the check requires both machines' notes to agree.
local frame_hooks, finish_hooks, notes = {}, {}, {}
for _, ext in ipairs(config.extensions) do
  local setup = dofile(ext.script)
  setup({
    session = config.session, settings = ext.settings, recipes = ext.recipes,
    fail = function(message) failure = failure or message end,
    note = function(key, value) notes[key] = tostring(value) end,
    on_frame = function(fn) frame_hooks[#frame_hooks + 1] = fn end,      -- fn(frame, gameplay_start or nil)
    on_finish = function(fn) finish_hooks[#finish_hooks + 1] = fn end,   -- fn() returns an error or nil
  })
  if failure then die(failure) end
end

-- The WAV starts before frame 1, as the audio check assumes.
sound.recordwav(config.wav)
emu.speedmode('maximum')
emu.setrenderplanes(true, true)

local frame, start, last = 0, nil, config.frames
while true do
  local f = frame + 1
  local mask = input_for(f, start)
  local pad = {}
  for bit, key in ipairs(keys) do
    if AND(mask, 2 ^ (bit - 1)) ~= 0 then pad[key] = true end
  end
  joypad.set(1, pad)
  emu.frameadvance()
  frame = f
  if failure then die(failure) end
  inputlog:write(mask, '\n')
  out:write(gui.gdscreenshot())   -- the displayed picture; nes.py turns FCEUX's messages off
  local a = sound.get().rp2a03
  apu:write(string.format('%d,%.4f,%.4f,%.4f,%.4f\n', frame, a.square1.volume, a.square2.volume,
                          a.triangle.volume, a.noise.volume))
  local row = {frame}
  for i, name in ipairs(names) do row[i + 1] = counts[name] end
  eventlog:write(table.concat(row, ','), '\n')
  if remaining > 0 then learn(16, frame) elseif frame % 30 == 0 then learn(8, frame) end
  if config.start and not start then
    if counts[config.start.event] >= config.start.occurrence then
      start = frame + config.start.plus
      last = start + config.after
    elseif frame >= config.limit then
      die('gameplay did not start within '..config.limit..' frames')
    end
  end
  for _, hook in ipairs(frame_hooks) do hook(frame, start) end
  if failure then die(failure) end
  if last and frame >= last then break end
end
for _, hook in ipairs(finish_hooks) do
  local problem = hook()
  if problem then die(problem) end
  if failure then die(failure) end
end

-- Two more frames flush the WAV writer before it is closed.
joypad.set(1, {})
emu.frameadvance()
emu.frameadvance()
sound.stopwav()
out:close(); apu:close(); eventlog:close(); inputlog:close()
local info = assert(io.open(dir..'/capture.txt', 'w'))
info:write('frames ', frame, '\n')
if start then info:write('gameplay_start ', start, '\n') end
for p, rgb in pairs(palette) do info:write('palette ', p, ' ', rgb, '\n') end
local function hex(text) return (text:gsub('.', function(c) return string.format('%02x', c:byte()) end)) end
for key, value in pairs(notes) do info:write('note ', hex(key), ' ', hex(value), '\n') end
info:close()
log('COMPLETE')
trace:close()
emu.pause()
