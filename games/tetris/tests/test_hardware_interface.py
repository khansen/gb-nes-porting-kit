import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from hardware_interface import load_binding, validate_rom

ROOT=Path(__file__).resolve().parents[3]
PACK=json.loads((ROOT/'games/tetris/pack.json').read_text())


def synthetic_rom():
    data=bytearray(b'NES\x1a'+bytes([2,1])+bytes(10)+bytes(32768+8192))
    for offset in (0x7ffa,0x7ffc,0x7ffe):
        data[16+offset:18+offset]=b'\x00\x80'
    return data


class HardwareBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.directory=Path(self.tmp.name)
        self.rom=self.directory/'candidate.nes';self.rom.write_bytes(synthetic_rom())
        self.path=self.directory/'binding.json'
        self.binding={'interface':'hardware/0','pack':'tetris','rom':'candidate.nes',
                      'sha256':hashlib.sha256(self.rom.read_bytes()).hexdigest()}

    def load(self):
        self.path.write_text(json.dumps(self.binding))
        return load_binding(self.path,PACK)

    def test_published_interface_matches_supported_binding(self):
        interface=json.loads((ROOT/'games/tetris/interface.json').read_text())
        self.assertEqual(interface['id'],self.binding['interface'])
        self.assertEqual(set(interface['binding_keys']),set(self.binding))
        self.assertEqual(interface['implementation_symbols'],[])

    def test_rom_from_any_toolchain_needs_no_symbol_table(self):
        self.assertEqual(self.load(),self.rom.resolve())

    def test_malformed_and_stale_bindings_fail_before_emulation(self):
        for field,value in [('interface','hardware/9'),('pack','other'),('sha256','0'*64),
                            ('rom',''),('ram_map',{})]:
            with self.subTest(field=field):
                saved=self.binding.copy();self.binding[field]=value
                with self.assertRaises(ValueError):self.load()
                self.binding=saved
        for field in list(self.binding):
            saved=self.binding.copy();del self.binding[field]
            with self.assertRaises(ValueError):self.load()
            self.binding=saved

    def test_header_and_vectors_are_checked_not_just_hash(self):
        for address,value in [(0,0),(4,1),(5,0),(6,2),(6,4),(6,8),(6,16),
                              (7,8),(8,1),(9,1),(16+0x7ffd,0)]:
            with self.subTest(address=address,value=value):
                data=synthetic_rom();data[address]=value;self.rom.write_bytes(data)
                self.binding['sha256']=hashlib.sha256(data).hexdigest()
                with self.assertRaises(ValueError):self.load()
        for data in (synthetic_rom()[:-1],synthetic_rom()+b'\0',b''):
            self.rom.write_bytes(data)
            with self.assertRaises(ValueError):validate_rom(self.rom,PACK['target'])
