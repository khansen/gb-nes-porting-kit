"""The public stub build validates packaging, not game behavior."""
import json
from pathlib import Path
import tempfile
from publish_build import publish
import struct
import unittest
from build_stub import package

TARGET=json.loads((Path(__file__).resolve().parents[1]/'pack.json').read_text())['target']

class StubTests(unittest.TestCase):
    def payload(self):
        data=bytearray(40960)
        struct.pack_into('<HHH',data,32762,0x8010,0x8000,0x8011)
        return bytes(data)
    def test_header_and_payload(self):
        payload=self.payload();rom=package(payload,TARGET)
        self.assertEqual(rom[:16],bytes.fromhex('4e45531a020100000000000000000000'))
        self.assertEqual(rom[16:],payload)
    def test_wrong_image_size_is_rejected(self):
        with self.assertRaises(ValueError): package(self.payload()[:-1],TARGET)
    def test_each_invalid_interrupt_vector_is_rejected(self):
        for index in range(3):
            data=bytearray(self.payload());struct.pack_into('<H',data,32762+index*2,0x7000)
            with self.subTest(vector=index),self.assertRaises(ValueError):package(data,TARGET)

    def test_build_selection_preserves_the_public_output_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);stub=root/'build/stub/tetris.nes'
            stub.parent.mkdir(parents=True);stub.write_bytes(b'stub')
            self.assertEqual(publish(root).read_bytes(),b'stub')
            private=root/'games/tetris/reference/build/tetris.nes';private.parent.mkdir(parents=True)
            private.write_bytes(b'private fixture');(root/'games/tetris/reference/tetris.asm').write_text('; fixture')
            self.assertEqual(publish(root).read_bytes(),b'private fixture')
    def test_selected_build_must_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):publish(Path(directory))
    def test_shared_build_directory_is_not_copied_onto_itself(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'build').mkdir(parents=True);(root/'games/tetris/reference').mkdir(parents=True)
            (root/'games/tetris/reference/tetris.asm').write_text('; fixture')
            (root/'games/tetris/reference/build').symlink_to('../../../build',target_is_directory=True)
            (root/'build/tetris.nes').write_bytes(b'private fixture')
            self.assertEqual(publish(root).read_bytes(),b'private fixture')
