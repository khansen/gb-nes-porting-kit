"""NES target declarations, the headers they imply and candidate image checks."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from build_stub import package
from hardware_interface import validate_rom
from nes_target import check_image, header, validate_target

ROOT = Path(__file__).resolve().parents[2]
KIB = 1024


def target(mapper=0, prg=32, chr_rom=8, chr_ram=0, ram=0, battery=False):
    return {'region': 'NTSC', 'mapper': mapper, 'prg_bytes': prg*KIB,
            'chr_rom_bytes': chr_rom*KIB, 'chr_ram_bytes': chr_ram*KIB,
            'cartridge_ram_bytes': ram*KIB, 'cartridge_ram_battery': battery}


# Fixtures named after boards with the same configuration.
NROM = target()
SNROM = target(1, prg=256, chr_rom=0, chr_ram=8, ram=8, battery=True)
SLROM = target(1, prg=128, chr_rom=128)
TSROM = target(4, prg=512, chr_rom=256, ram=8)
TGROM = target(4, prg=128, chr_rom=0, chr_ram=8)
SUPPORTED = {'NROM-128': target(prg=16), 'NROM-256': NROM, 'SNROM': SNROM,
             'SLROM': SLROM, 'TSROM': TSROM, 'TGROM': TGROM}


def image(declared, nmi=0xe000, reset=0xe000, irq=0xe000):
    data = bytearray(header(declared)+bytes(declared['prg_bytes']+declared['chr_rom_bytes']))
    struct.pack_into('<HHH', data, 16+declared['prg_bytes']-6, nmi, reset, irq)
    return data


class TargetDeclarationTests(unittest.TestCase):
    def test_supported_boards_validate(self):
        for name, declared in SUPPORTED.items():
            with self.subTest(board=name):
                validate_target(declared)

    def test_size_bounds_are_enforced_for_each_mapper(self):
        cases = {
            'NROM 8 KiB PRG': target(prg=8), 'NROM 64 KiB PRG': target(prg=64),
            'NROM 4 KiB CHR': target(chr_rom=4), 'NROM 16 KiB CHR': target(chr_rom=16),
            'MMC1 16 KiB PRG': target(1, prg=16, chr_rom=8),
            'MMC1 512 KiB PRG': target(1, prg=512, chr_rom=0, chr_ram=8),
            'MMC1 4 KiB CHR': target(1, prg=128, chr_rom=4),
            'MMC1 256 KiB CHR': target(1, prg=128, chr_rom=256),
            'MMC3 16 KiB PRG': target(4, prg=16),
            'MMC3 1024 KiB PRG': target(4, prg=1024, chr_rom=8),
            'MMC3 4 KiB CHR': target(4, prg=64, chr_rom=4),
            'MMC3 512 KiB CHR': target(4, prg=64, chr_rom=512),
            'non-power-of-two PRG': target(4, prg=96, chr_rom=8),
            'non-power-of-two CHR': target(4, prg=64, chr_rom=24),
        }
        for name, declared in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                validate_target(declared)

    def test_unsupported_or_ambiguous_declarations_are_rejected(self):
        cases = {
            'PAL': dict(NROM, region='PAL'),
            'unsupported mapper': target(2, prg=128, chr_rom=0, chr_ram=8),
            'boolean mapper': dict(SLROM, mapper=True),
            'string size': dict(NROM, prg_bytes='32768'),
            'NROM CHR-RAM': target(chr_rom=0, chr_ram=8),
            'NROM cartridge RAM': target(ram=8),
            'CHR-ROM and CHR-RAM': target(4, prg=64, chr_rom=8, chr_ram=8),
            'no CHR': target(4, prg=64, chr_rom=0),
            '16 KiB CHR-RAM': target(4, prg=64, chr_rom=0, chr_ram=16),
            '1 KiB cartridge RAM': target(4, prg=64, chr_rom=8, ram=1),
            '16 KiB cartridge RAM': target(1, prg=128, chr_rom=8, ram=16),
            'battery without RAM': target(1, prg=128, chr_rom=8, battery=True),
            'integer battery': dict(SNROM, cartridge_ram_battery=1),
            'missing key': {k: v for k, v in NROM.items() if k != 'chr_ram_bytes'},
            'extra key': dict(NROM, submapper=0),
            'not an object': [NROM],
        }
        for name, declared in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                validate_target(declared)


class HeaderTests(unittest.TestCase):
    def test_nrom_keeps_the_plain_ines_header(self):
        self.assertEqual(header(NROM), bytes.fromhex('4e45531a020100000000000000000000'))
        self.assertEqual(header(target(prg=16), mirroring=1),
                         bytes.fromhex('4e45531a010101000000000000000000'))

    def test_banked_targets_use_nes2_ram_fields(self):
        # Bytes 10/11: RAM shift counts (7 = 8 KiB); battery RAM in the high nibble.
        self.assertEqual(header(SNROM), bytes.fromhex('4e45531a 10001208 00007007 00000001'))
        self.assertEqual(header(TSROM), bytes.fromhex('4e45531a 20204008 00000700 00000001'))
        self.assertEqual(header(TGROM, mirroring=1), bytes.fromhex('4e45531a 08004108 00000007 00000001'))

    def test_mirroring_argument_must_be_bit_zero_or_one(self):
        for mirroring in (2, -1, True, 1.0, None):
            with self.subTest(mirroring=mirroring), self.assertRaises(ValueError):
                header(NROM, mirroring=mirroring)


class CandidateImageTests(unittest.TestCase):
    def test_matching_images_pass_with_either_mirroring_bit(self):
        for name, declared in SUPPORTED.items():
            for mirroring in (0, 1):
                with self.subTest(board=name, mirroring=mirroring):
                    data = image(declared);data[6] |= mirroring
                    check_image(data, declared)

    def test_every_other_header_bit_is_checked(self):
        for name in ('NROM-256', 'SNROM', 'TSROM'):
            declared = SUPPORTED[name]
            nes2 = declared['mapper'] != 0
            for index in range(16):
                for bit in range(8):
                    if (index, bit) == (6, 0) or (nes2 and (index, bit) == (15, 0)):
                        continue
                    with self.subTest(board=name, byte=index, bit=bit):
                        data = image(declared);data[index] ^= 1 << bit
                        with self.assertRaises(ValueError):
                            check_image(data, declared)

    def test_nes2_expansion_device_may_be_unspecified_or_standard(self):
        for value in range(256):
            with self.subTest(byte15=value):
                data = image(TSROM);data[15] = value
                if value in (0, 1):
                    check_image(data, TSROM)
                else:
                    with self.assertRaisesRegex(ValueError, r'header byte 15 .* requires \$00 or \$01 '):
                        check_image(data, TSROM)

    def test_header_format_must_match_the_mapper(self):
        nes2_nrom = image(NROM);nes2_nrom[7] = 0x08;nes2_nrom[15] = 0x01
        ines_mmc1 = image(SLROM);ines_mmc1[7] = 0;ines_mmc1[15] = 0
        for data, declared in ((nes2_nrom, NROM), (ines_mmc1, SLROM)):
            with self.assertRaisesRegex(ValueError, 'header byte 7'):
                check_image(data, declared)

    def test_size_and_magic_are_checked(self):
        for data in (image(TSROM)[:-1], image(TSROM)+b'\0', b'', b'NES\x1a', b'UNIF'+bytes(12)):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                check_image(data, TSROM)

    def test_vectors_come_from_the_final_prg_bank(self):
        data = image(SLROM)
        struct.pack_into('<HHH', data, 16+0x7ffa, 0, 0, 0)  # End of the first 32 KiB: unused.
        check_image(data, SLROM)
        for index in range(3):
            for value in (0x7fff, 0xfffa):
                with self.subTest(vector=index, value=value):
                    bad = bytearray(data);struct.pack_into('<H', bad, 16+SLROM['prg_bytes']-6+2*index, value)
                    with self.assertRaisesRegex(ValueError, 'vector'):
                        check_image(bad, SLROM)

    def test_reset_vector_must_be_in_the_last_bank_window(self):
        for declared, floor in ((NROM, 0x8000), (SLROM, 0xc000), (TSROM, 0xe000)):
            with self.subTest(mapper=declared['mapper']):
                check_image(image(declared, reset=floor), declared)
                check_image(image(declared, nmi=0x8000, reset=0xfff9, irq=0x8000), declared)
                if floor > 0x8000:
                    with self.assertRaisesRegex(ValueError, 'reset vector'):
                        check_image(image(declared, reset=floor-1), declared)

    def test_rom_file_validation_uses_the_declared_target(self):
        with tempfile.TemporaryDirectory() as directory:
            rom = Path(directory)/'candidate.nes'
            rom.write_bytes(image(TGROM))
            self.assertEqual(validate_rom(rom, TGROM), rom.read_bytes())
            with self.assertRaises(ValueError):
                validate_rom(rom, TSROM)


class StubPackageTests(unittest.TestCase):
    def payload(self, declared, **vectors):
        return bytes(image(declared, **vectors)[16:])

    def test_stub_header_follows_the_target(self):
        for name, declared in SUPPORTED.items():
            with self.subTest(board=name):
                rom = package(self.payload(declared), declared)
                self.assertEqual(rom[:16], header(declared))
                check_image(rom, declared)

    def test_stub_size_vectors_and_target_are_checked(self):
        for payload, declared in ((self.payload(TSROM)[:-1], TSROM),
                                  (self.payload(TSROM, nmi=0xfffa), TSROM),
                                  (self.payload(TSROM, reset=0xc000), TSROM),
                                  (self.payload(TSROM), dict(TSROM, mapper=5))):
            with self.assertRaises(ValueError):
                package(payload, declared)

    def test_command_reads_the_target_from_the_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/'pack.json').write_text(json.dumps({'target': SNROM}))
            (folder/'stub.payload').write_bytes(self.payload(SNROM))
            command = [sys.executable, str(ROOT/'core/tools/build_stub.py'),
                       '--pack', str(folder/'pack.json'), str(folder/'stub.payload'), str(folder/'stub.nes')]
            result = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((folder/'stub.nes').read_bytes(), header(SNROM)+self.payload(SNROM))
            missing = command[:2]+command[4:]
            self.assertNotEqual(subprocess.run(missing, capture_output=True, timeout=30).returncode, 0)


if __name__ == '__main__':
    unittest.main()
