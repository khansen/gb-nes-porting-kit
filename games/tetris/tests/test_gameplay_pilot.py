import ctypes as C
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'games/tetris/tools'))
from gameplay_interface import PIECES, load_replay_binding
from original_gameplay import OriginalGameplay, SOURCE_PIECES, ACCEPTED_PIECE_PC, PLAY_UPDATE_PC, record_case
from test_hardware_interface import synthetic_rom


class ReplayBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rom = self.root/'game.nes';self.rom.write_bytes(synthetic_rom())
        self.pack = json.loads((ROOT/'games/tetris/pack.json').read_text())
        self.binding = {'interface':'tetris-replay/0', 'pack':'tetris', 'rom':'game.nes',
                        'sha256':hashlib.sha256(self.rom.read_bytes()).hexdigest(),
                        'events':{'piece_choice':{'pc':0x8000},'play_update':{'pc':0x8001}}}

    def load(self):
        path = self.root/'binding.json';path.write_text(json.dumps(self.binding))
        return load_replay_binding(path, self.pack)

    def test_binding_contains_only_rom_identity_and_public_cpu_events(self):
        self.assertEqual(self.load(), (self.rom.resolve(), {'piece_choice':0x8000,'play_update':0x8001}))
        self.assertEqual(PIECES, ('I','O','T','J','L','S','Z'))
        contract=json.loads((ROOT/'games/tetris/replay-interface.json').read_text())
        self.assertEqual(contract['id'],self.binding['interface'])
        self.assertEqual(contract['binding_keys'],list(self.binding))
        self.assertEqual(contract['pieces'],list(PIECES))
        self.assertEqual(set(contract['events']),set(self.binding['events']))

    def test_missing_extra_ambiguous_and_invalid_boundaries_rejected(self):
        original = json.loads(json.dumps(self.binding))
        for events in ({}, {'piece_choice':{'pc':0x8000}},
                       {'piece_choice':{'pc':0x8000},'play_update':{'pc':0x8000}}):
            self.binding['events'] = events
            with self.assertRaises(ValueError):self.load()
        self.binding = original
        for pc in (False, None, '8000', 0x7fff, 0xfffa, 0x10000):
            self.binding['events']['piece_choice']['pc'] = pc
            with self.assertRaises(ValueError):self.load()
        self.binding['events']['piece_choice'] = {'pc':0x8000, 'ram':12}
        with self.assertRaises(ValueError):self.load()

    def test_hash_interface_and_header_remain_mandatory(self):
        for key, value in (('interface','tetris-replay/1'), ('sha256','0'*64), ('pack','other'), ('rom','')):
            old = self.binding[key];self.binding[key] = value
            with self.assertRaises(ValueError):self.load()
            self.binding[key] = old
        self.binding['ram_map'] = {}
        with self.assertRaises(ValueError):self.load()
        del self.binding['ram_map']
        self.rom.write_bytes(synthetic_rom()[:-1])
        self.binding['sha256'] = hashlib.sha256(self.rom.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):self.load()


class OriginalBoundaryTests(unittest.TestCase):
    def source(self, choice=0):
        source = OriginalGameplay.__new__(OriginalGameplay)
        source.registers = (C.c_uint16*6)(0x0c93, 0x1234, 0x5678, 0x9abc, 0xfffe, ACCEPTED_PIECE_PC+1)
        source.choices = [choice];source.frame = 10;source.events = [];source.updates = [];source.error = None
        return source

    def test_all_semantic_choices_modify_only_accumulator_preserving_instruction(self):
        for choice, native in enumerate(SOURCE_PIECES):
            source = self.source(choice);before = list(source.registers)
            self.assertEqual(source._read(None, ACCEPTED_PIECE_PC, 0xe0), 0xe0)
            self.assertEqual(source.registers[0], native*256+(before[0]&255))
            self.assertEqual(list(source.registers)[1:], before[1:])
            self.assertEqual(source.events, [{'frame':10, 'piece':choice}])
            self.assertIsNone(source.error)

    def test_same_address_data_read_does_not_force_a_piece(self):
        source = self.source();source.registers[5] = 0x4000;before = list(source.registers)
        source._read(None, ACCEPTED_PIECE_PC, 0xe0)
        self.assertEqual(list(source.registers), before);self.assertEqual(source.events, [])

    def test_bad_opcode_or_native_value_is_not_silently_accepted(self):
        for opcode, accumulator in ((0,12),(0xe0,255)):
            source = self.source();source.registers[0] = accumulator*256
            source._read(None, ACCEPTED_PIECE_PC, opcode)
            self.assertIsInstance(source.error, ValueError)
            self.assertEqual(source.events, [])

    def test_clock_is_observation_only(self):
        source = self.source();source.registers[5] = PLAY_UPDATE_PC+1;before = list(source.registers)
        self.assertEqual(source._read(None, PLAY_UPDATE_PC, 0xf0), 0xf0)
        self.assertEqual(list(source.registers), before);self.assertEqual(source.updates, [10])

    def test_line_clear_construction_is_bounded_when_source_never_spawns(self):
        class StalledSource:
            events = [None]*3
            updates = []
            def advance(self, mask):return b''
        emitted = []
        with self.assertRaisesRegex(ValueError, 'bounded drop'):
            record_case(StalledSource(), 'line-clear', lambda *args:emitted.append(args))
        self.assertLess(len(emitted), 300)

    def test_public_driver_never_reads_game_memory_or_symbols(self):
        script = (ROOT/'games/tetris/tests/gameplay.lua').read_text()
        self.assertNotIn('memory.read', script)
        self.assertNotIn('memory.write', script)
        self.assertNotIn('symbols', script.lower().replace('no game symbols',''))
        source = (ROOT/'games/tetris/tools/original_gameplay.py').read_text()
        self.assertNotIn('GB_read_memory', source)
        self.assertNotIn('GB_write_memory', source)


class ReplayCaseCoverageTests(unittest.TestCase):
    def test_mixed_case_changes_preview_instead_of_repeating_one_piece(self):
        from gameplay_pilot import cases
        name, choices = cases(['pause-lock-mixed'])[0]
        self.assertEqual(name, 'pause-lock-mixed')
        self.assertEqual(set(choices), set(range(7)))
        self.assertNotEqual(choices[2], choices[3])

    def test_pause_edge_cases_send_fresh_presses_on_the_source_tape(self):
        from original_gameplay import CLEAR_PAUSES
        class Source:
            def __init__(self):self.events=[];self.updates=[]
            def advance(self,mask):
                self.updates.append(None)
                if len(self.updates)%77==0:self.events.append(None)
                return b''
        recorded={}
        for name in CLEAR_PAUSES:
            tape=[]
            record_case(Source(),name,lambda mask,*args:tape.append(mask))
            recorded[name]=tape
            self.assertEqual(tuple(i for i,b in enumerate(tape,1) if b&128),CLEAR_PAUSES[name])
            for i,b in enumerate(tape):
                if b&128:self.assertFalse(tape[i-1]&128)
        for name,tape in recorded.items():
            self.assertEqual([b&127 for b in tape],recorded['line-clear'])
