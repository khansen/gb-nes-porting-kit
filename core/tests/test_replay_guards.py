"""Exercise the bus callbacks on a small synthetic NROM program."""
import os
from pathlib import Path
import re
import tempfile
import unittest

from fceux_process import run, verify_replay_guards
from nes_target import header


DRIVER = """
local trace = assert(io.open(os.getenv("HARNESS_RUN").."/trace.log","w"))
local guard = dofile(assert(os.getenv("HARNESS_REPLAY_GUARDS")))
-- Other addresses and read hooks on write-only observations remain available.
memory.registerwrite(0x8000, 0x2000, function() end)
memory.registerread(0x2007, function() end)
memory.registerwrite(0x10000, -1, nil)
emu.speedmode("maximum")
for frame=1,8 do
    emu.frameadvance()
    guard(trace)
end
trace:write(guard(trace, true),"\\nCOMPLETE\\n")
trace:close()
emu.pause()
"""


def program(action):
    # Wait two VBlanks. Transfer once under forced blank, then enable sprites
    # through a PPUMASK mirror. Delay past VBlank before the test instruction.
    reset = bytes.fromhex('78 d8 a900 8d0120 2c0220 10fb 2c0220 10fb'
                          ' a900 8d0720 8d1440 a910 8df93f'
                          ' a003 a200 ca d0fd 88 d0f8')
    code = reset + bytes.fromhex(action)
    end = 0x8000 + len(code)
    code += b'\x4c' + end.to_bytes(2, 'little')
    target = dict(region='NTSC', mapper=0, prg_bytes=32768, chr_rom_bytes=8192,
                  chr_ram_bytes=0, cartridge_ram_bytes=0, cartridge_ram_battery=False)
    return header(target) + code.ljust(32762, b'\xea') + b'\x00\x80'*3 + bytes(8192)


class GuardReceiptTests(unittest.TestCase):
    def test_power_replay_requires_clock_and_video_activity(self):
        line = 'GUARDS core=0 frames=7 writes=1 dmas=0'
        verify_replay_guards([line], 0)
        for trace in ([], [line, line], [line.replace('writes=1', 'writes=0')],
                      [line.replace('frames=7', 'frames=0')], [line.replace('core=0', 'core=1')]):
            with self.subTest(trace=trace), self.assertRaisesRegex(ValueError, 'guard report'):
                verify_replay_guards(trace, 0)


@unittest.skipUnless(os.environ.get('FCEUX_BIN'), 'set FCEUX_BIN to a kit-built FCEUX')
class ReplayGuardTests(unittest.TestCase):
    def test_driver_cannot_replace_guard_callbacks(self):
        for core in (0, 1):
            for hook, reason in (
                    ('memory.registerwrite(0x4014, function() end)', 'conflicting write hook at $4014'),
                    ('memory.register(0x3fff, nil)', 'conflicting write hook at $3FFF'),
                    ('memory.registerwrite(0x2000, 2, nil)', 'conflicting write hook at $2001'),
                    ('memory.registerread(0x8000, -1, nil)', 'conflicting read hook at $7FFF'),
                    ('memory.registerwrite(0x5fff, 2, nil)', 'conflicting write hook at $6000'),
                    ('memory.register(0x4014 + 0.125, nil)', 'invalid CPU hook range'),
                    ('memory.registerwrite(0x4015, -1.125, nil)', 'invalid CPU hook range'),
                    ('memory.registerread(0x100006000, nil)', 'invalid CPU hook range'),
                    ('memory.registerwrite(0xffff, 2, nil)', 'invalid CPU hook range'),
                    ('memory.registerread(0, -1, nil)', 'invalid CPU hook range'),
                    ('emu.registerbefore(nil)', 'conflicting frame hook'),
                    ('FCEU.registerbefore(nil)', 'conflicting frame hook')):
                with self.subTest(core=core, hook=hook), tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    script, rom = root/'collision.lua', root/'bus.nes'
                    script.write_text(DRIVER.replace('    guard(trace)', '    '+hook+'\n    guard(trace)'))
                    rom.write_bytes(program('ea'))
                    with self.assertRaisesRegex(ValueError, 'FAIL replay guard at frame [0-9]+: '+re.escape(reason)):
                        run(os.environ['FCEUX_BIN'], rom, script, root, core, timeout=20)

    def check_dma_window(self, setup, counts, transfers):
        for core in (0, 1):
            for count, fits in counts:
                with self.subTest(core=core, count=count), tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    script, rom = root/'guard.lua', root/'bus.nes'
                    script.write_text(DRIVER)
                    rom.write_bytes(program(setup + f' a200 ca d0fd a2{count:02x} ca d0fd a900 8d1440'))
                    args = os.environ['FCEUX_BIN'], rom, script, root, core
                    if fits:
                        trace = run(*args, timeout=20)['trace']
                        self.assertRegex(trace[0], f'^GUARDS core={core} frames=[1-9][0-9]* writes=1 dmas={transfers}$')
                    else:
                        with self.assertRaisesRegex(ValueError, 'FAIL replay guard at frame [0-9]+: unsafe OAM DMA'):
                            run(*args, timeout=20)

    def test_dma_near_end_of_vblank(self):
        # Wait for VBlank with sprites enabled. Two DEX/BNE loops delay
        # the store by about 1,690 or 1,790 cycles. Only the first fits.
        self.check_dma_window('2c0220 10fb', ((80, True), (100, False)), 2)

    def test_dma_after_a_delayed_frame_callback(self):
        # Turn rendering off and wait 23 loops. A forced-blank DMA then
        # straddles the frame callback. Re-enable sprites and check that
        # the delayed clock cannot make a second, late transfer look safe.
        setup = '2c0220 10fb a900 8d0120 a017 a200 ca d0fd 88 d0f8 a900 8d1440 a910 8d0120'
        self.check_dma_window(setup, ((10, True), (80, False)), 3)

    def test_controls_and_violations_on_both_cores(self):
        for core in (0, 1):
            for instruction, reason in (('ea', None), ('ad0060', 'cartridge RAM read'),
                                        ('8dff7f', 'cartridge RAM write'),
                                        ('8dff3f', 'PPUDATA outside VBlank'),
                                        ('8d1440', 'unsafe OAM DMA')):
                with self.subTest(core=core, reason=reason), tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    script, rom = root/'guard.lua', root/'bus.nes'
                    script.write_text(DRIVER)
                    rom.write_bytes(program(instruction))
                    args = os.environ['FCEUX_BIN'], rom, script, root, core
                    if reason:
                        with self.assertRaisesRegex(ValueError, 'FAIL replay guard at frame [0-9]+: '+reason):
                            run(*args, timeout=20)
                    else:
                        trace = run(*args, timeout=20)['trace']
                        self.assertRegex(trace[0], f'^GUARDS core={core} frames=[1-9][0-9]* writes=1 dmas=1$')
