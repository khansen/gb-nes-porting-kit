"""Synthetic pulse tones and independent NSF/GBS v1 readers. No game or player required."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import listening

# 6502 init at $8000. Enable pulse 1, set constant volume, index a period
# table at $8020 with the song number and start the note. Play just returns.
NES = bytes.fromhex('AA A9 01 8D 15 40 A9 BF 8D 00 40 A9 08 8D 01 40 '
                    'BD 20 80 8D 02 40 A9 01 8D 03 40 60').ljust(32, b'\0') + b'\x20\xd0'
# SM83 init. Select the period at $4000+A, power the APU, route pulse 2
# to both outputs, set its duty and volume and trigger. Play at $4020 returns.
GB = bytes.fromhex('06 00 4F 21 00 40 09 3E 80 E0 26 3E 22 E0 25 3E 77 E0 24 '
                   '3E 80 E0 16 3E F0 E0 17 7E E0 18 3E 86 E0 19 C9')
PAGE = b'\x50\xe0' + bytes(30) + b'\xc9'


def word(data, pos):
    return data[pos] | data[pos + 1] << 8


def parse(data):
    if data.startswith(b'NESM\x1a\x01'):
        base, length = 6, 128
        more = {'period_us': word(data, 110), 'banks': list(data[112:120])}
    elif data.startswith(b'GBS\x01'):
        base, length = 4, 112
        more = {'stack': word(data, 12), 'tma': data[14], 'tac': data[15]}
    else:
        raise ValueError('bad signature')
    if len(data) <= length or not 1 <= data[base + 1] <= data[base]:
        raise ValueError('bad track or length')
    entry = {key: word(data, base + pos) for key, pos in [('load', 2), ('init', 4), ('play', 6)]}
    return data[base], data[length:], {**entry, **more}


class ListeningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.config, self.original = root / 'layout.json', root / 'original.gb'
        self.output = root / 'local'
        # A non-program prefix and suffix test source slicing.
        rom = b'prefix' + PAGE + b'trailer'
        self.original.write_bytes(rom)
        self.pack = {'id': 'demo', 'source': {'bytes': len(rom), 'sha256': hashlib.sha256(rom).hexdigest()}}
        (root / 'pulse.bin').write_bytes(NES + b'\x60')
        (root / 'init.bin').write_bytes(GB)
        self.layout = {
            'pack': 'demo', 'title': 'Tone', 'artist': 'Test', 'tracks': ['First', 'Second'],
            'nsf': {'load': 0x8000, 'init': 0x8000, 'play': 0x8000 + len(NES),
                    'parts': [{'file': 'pulse.bin', 'at': 0}]},
            'gbs': {'load': 0x1000, 'init': 0x1000, 'play': 0x4020, 'tac': 7,
                    'parts': [{'file': 'init.bin', 'at': 0},
                              {'file': 'GB_ROM', 'offset': 6, 'size': len(PAGE), 'at': 0x3000}]}}

    def pair(self):
        self.config.write_text(json.dumps(self.layout))
        return listening.build(self.config, self.pack, self.original)

    def test_parse_pair_and_round_trip(self):
        files = self.pair()
        info = b'Tone'.ljust(32, b'\0') + b'Test'.ljust(64, b'\0')
        self.assertEqual(files['tracks.txt'], b'1\tFirst\n2\tSecond\n')
        for ext, writer, expected, start, first in (
                ('nsf', listening.nsf, NES + b'\x60', 14, 7),
                ('gbs', listening.gbs, GB.ljust(0x3000, b'\0') + PAGE, 16, 5)):
            data = files['driver.' + ext]
            self.assertEqual(data[start:start + 96], info)
            self.assertEqual(data[first], 1)
            count, program, spec = parse(data)
            self.assertEqual(count, 2)
            self.assertEqual(program, expected)
            for key in ('load', 'init', 'play'):
                self.assertEqual(spec[key], self.layout[ext][key])
            if ext == 'nsf':
                self.assertEqual((spec['period_us'], spec['banks']), (16639, [0] * 8))
                self.assertEqual(data[120:128], b'\x1d\x4e' + bytes(6))
            else:
                self.assertEqual((spec['stack'], spec['tma'], spec['tac']), (0xfffe, 0, 7))
            spec['parts'] = [{'file': 'parsed', 'at': 0}]
            self.assertEqual(writer(spec, lambda _: program, count, info), data)

    def test_banked_nsf_uses_initial_windows(self):
        self.layout['nsf'].update(
            banks=[1, 0, 0, 0, 0, 0, 0, 0], play=0x9000, period_us=16000,
            parts=[{'file': 'pulse.bin', 'size': len(NES), 'at': 4096},
                   {'file': 'pulse.bin', 'offset': len(NES), 'at': 0}])
        data = self.pair()['driver.nsf']
        _, program, spec = parse(data)
        self.assertEqual(spec['period_us'], 16000)
        self.assertEqual(spec['banks'], [1] + [0] * 7)
        self.assertEqual(program, b'\x60'.ljust(4096, b'\0') + NES.ljust(4096, b'\0'))
        self.layout['nsf']['banks'][0] = 2
        with self.assertRaisesRegex(ValueError, 'init'):
            self.pair()

    def test_gbs_extra_bank_and_timer(self):
        spec = self.layout['gbs']
        spec.update(stack=0xdffe, tma=0xf8, tac=4)
        spec['parts'].append({'file': 'GB_ROM', 'offset': 6, 'size': 2, 'at': 0x7000})
        _, program, header = parse(self.pair()['driver.gbs'])
        self.assertEqual(program[0x8000 - header['load']:], PAGE[:2])
        self.assertEqual((header['stack'], header['tma'], header['tac']), (0xdffe, 248, 4))

    def test_wrong_source_and_pack(self):
        self.original.write_bytes(b'x' * self.pack['source']['bytes'])
        with self.assertRaisesRegex(ValueError, 'original ROM'):
            self.pair()
        self.layout['pack'] = 'other'
        with self.assertRaisesRegex(ValueError, 'different pack'):
            self.pair()

    def test_boundary_faults(self):
        spec = self.layout['gbs']
        for obj, key, value in (
                (self.layout, 'tracks', []), (self.layout, 'tracks', ['Tone'] * 256),
                (self.layout, 'tracks', ['two\nlines']), (self.layout, 'title', 'x' * 32),
                (spec, 'play', 0x2000), (spec, 'tac', 8), (spec, 'init', 0x8000),
                (spec['parts'][1], 'at', 1), (spec['parts'][1], 'size', 400),
                (spec['parts'][1], 'offset', -1), (spec['parts'][1], 'file', 'original.gb'),
                (self.layout['nsf'], 'load', True), (self.layout['nsf'], 'play', 0x10000)):
            with self.subTest(key=key, value=value):
                old = obj[key]
                obj[key] = value
                with self.assertRaises(ValueError):
                    self.pair()
                obj[key] = old

    def test_command(self):
        expected = self.pair()
        pack_path = self.config.with_name('pack.json')
        pack_path.write_text(json.dumps(self.pack))
        cmd = [sys.executable, listening.__file__, '--config', self.config, '--pack', pack_path,
               '--gb-rom', self.original, '--out', self.output]
        run = subprocess.run(cmd, capture_output=True, text=True, check=True)
        for name, data in expected.items():
            self.assertEqual((self.output / name).read_bytes(), data)
            self.assertIn(hashlib.sha256(data).hexdigest(), run.stdout)
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
