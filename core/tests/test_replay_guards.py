"""Exercise the bus callbacks on a small synthetic NROM program."""
import os
from pathlib import Path
import tempfile
import unittest

from fceux_process import run
from nes_target import header


DRIVER = """
local trace = assert(io.open(os.getenv("HARNESS_RUN").."/trace.log","w"))
local guard = dofile(assert(os.getenv("HARNESS_REPLAY_GUARDS")))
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


@unittest.skipUnless(os.environ.get('FCEUX_BIN'), 'set FCEUX_BIN to a kit-built FCEUX')
class ReplayGuardTests(unittest.TestCase):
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
