"""Synthetic startup fixtures. No ROMs or emulators required."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hardware_interface import digest, load_binding
from nes_target import check_image, header
import startup


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.pack = json.loads((startup.PACK / "pack.json").read_text())
        self.rules = json.loads((startup.PACK / "startup.json").read_text())

    def test_title_geometry(self):
        # Use different outer tiles and distinguish each special extension tile.
        colors = [57, 39, 28, 15]
        source = bytes((x // 8 + y // 2 + (x // 8 == 5) * 2) % 4
                       for y in range(144) for x in range(160))
        screen = startup.compose(source, self.pack["viewport"], self.rules)
        self.assertEqual(len(screen), 256 * 240)
        for y in range(144):
            row = screen[(48+y)*256:(49+y)*256]
            self.assertEqual(row[48:208], bytes(colors[i] for i in source[y*160:y*160+160]))
            left, right = (0,)*6, (19,)*6
            if 72 <= y < 80:
                left, right = (5, 5, 5, 5, 5, 2), (1, 5, 5, 5, 5, 5)
            for offset, columns in ((0, left), (208, right)):
                for i, tile in enumerate(columns):
                    start = offset + i * 8
                    self.assertEqual(row[start:start+8], bytes([colors[source[160*y + 8*tile]]]) * 8)
        for y in range(48):
            color = 16 if y < 40 else 0 if y < 42 else 32 if y < 44 else 15
            for line in (y, 239-y):
                self.assertEqual(screen[line*256:(line+1)*256], bytes([color]) * 256)

    def test_invalid_frames(self):
        for image in (bytes(160 * 144 - 1), bytes(160 * 144 - 1) + b"\x04"):
            with self.assertRaisesRegex(ValueError, "invalid DMG frame"):
                startup.compose(image, self.pack["viewport"], self.rules)

    def test_missing_checkpoint(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            startup.check_receipts(["COMPLETE"], self.rules)

    def test_unstable_source(self):
        with patch.object(startup, "DmgFrames") as emulator:
            frame = bytes(range(4)) * (160 * 144 // 4)
            emulator.return_value.advance.side_effect = [frame, frame[::-1]]
            with self.assertRaisesRegex(ValueError, "changed at frame 2"):
                startup.title(None, None, None, dict(source_frame=1, stable_frames=1))
            emulator.return_value.close.assert_called_once()

    def test_binding_rejected_before_capture(self):
        target = self.pack["target"]
        data = bytearray(header(target)) + bytearray(target["prg_bytes"] + target["chr_rom_bytes"])
        end = 16 + target["prg_bytes"]
        data[end-6:end] = b"\x00\xe0" * 3
        check_image(data, target)
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "fixture.nes"
            binding = candidate.with_suffix(".json")
            candidate.write_bytes(data)
            spec = dict(interface="hardware/0", pack=self.pack["id"],
                        rom=candidate.name, sha256=digest(candidate))
            binding.write_text(json.dumps(spec))
            self.assertEqual(load_binding(binding, self.pack), candidate.resolve())
            self.assertEqual(data[6], 0x40)
            data[6] = 0x10
            candidate.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "stale"):
                load_binding(binding, self.pack)
            binding.write_text(json.dumps(dict(spec, sha256=digest(candidate))))
            with self.assertRaisesRegex(ValueError, "header byte 6"):
                load_binding(binding, self.pack)
