"""Footage capture: bindings, the capture configuration and loop, and real emulator runs.

The emulator tests use no game ROM: a tiny NES program built here, and SameBoy's
boot ROM with a blank cartridge. They run when FCEUX_BIN, or SAMEBOY_LIB and
SAMEBOY_BOOT, select the emulators; otherwise they are skipped.
"""
import array
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from footage import binding, gb, nes
from footage.files import SetupError, load, sha256
from footage.project import Game
import fceux_process
from nes_target import header

TARGET = {'region': 'NTSC', 'mapper': 0, 'prg_bytes': 32768, 'chr_rom_bytes': 8192, 'chr_ram_bytes': 0,
          'cartridge_ram_bytes': 0, 'cartridge_ram_battery': False}
TICK, PAINT = 0x8021, 0x802E   # NMI entry; the store of the background colour
RED, GREEN = 0x16, 0x2A
CONFIG = {'schema': 1, 'interface': 'demo/0', 'nes_colors': [0x0F, RED, GREEN, 0x30],
          'events': {'tick': {'nes': 'count'}, 'paint': {'nes': 'replace_a', 'values': 'paints'}},
          'gameplay_start': {'event': 'tick', 'occurrence': 1, 'plus': 2},
          'compare': {'tick': 'all'}}
AFTER = 60


def program():
    """NROM program: each NMI counts (TICK), stores A as the background colour (PAINT, A replaceable)
    and shows the background; on the 30th NMI it starts a 440 Hz square wave."""
    code = bytes.fromhex(
        '78 d8 a2ff 9a a900 8d0020 8d0120 8500'      # 8000 reset: SEI CLD; stack; PPU off; $00 = 0
        '2c0220 10fb 2c0220 10fb'                    # 800F two vblank waits
        'a980 8d0020 4c1e80'                         # 8019 NMI on; 801E loop forever
        '48 a93f 8d0620 a900 8d0620 a90f'            # 8021 NMI: PHA; PPU address $3F00; A = $0F
        '8d0720'                                     # 802E STA $2007: the background colour
        'a900 8d0520 8d0520 a980 8d0020 a908 8d0120' # 8031 scroll 0,0; NMI on; show background
        'e600 a500 c91e d014'                        # 8043 count NMIs; skip unless the 30th
        'a901 8d1540 a9bf 8d0040 a9fd 8d0240 a900 8d0340'  # 804B pulse 1: volume 15, ~440 Hz
        '68 40 40')                                  # 805F PLA RTI; 8061 IRQ: RTI
    prg = bytearray(code.ljust(32768, b'\xea'))
    prg[0x7ffa:0x8000] = bytes([0x21, 0x80, 0x00, 0x80, 0x61, 0x80])   # NMI, RESET, IRQ
    return header(TARGET) + bytes(prg) + bytes(8192)


def demo(root, config=CONFIG):
    (root / 'recipes/sessions').mkdir(parents=True)
    (root / 'pack.json').write_text(json.dumps({
        'id': 'demo', 'target': TARGET, 'viewport': {'x': 48, 'y': 32, 'width': 160, 'height': 144}}))
    (root / 'recipes/footage.json').write_text(json.dumps(config))
    (root / 'recipes/clips.json').write_text('[]')
    (root / 'recipes/sessions/play.json').write_text(json.dumps(
        {'name': 'play', 'kind': 'gameplay', 'menu_tape': '5:A,20:Ss:2', 'frames_after_start': AFTER,
         'paints': [RED, GREEN], 'masks': 'play.masks'}))
    (root / 'recipes/sessions/play.masks').write_text(''.join(f'{i % 4 * 16}\n' for i in range(AFTER)))
    (root / 'recipes/sessions/boot.json').write_text(json.dumps({'name': 'boot', 'kind': 'controller', 'frames': 240}))
    (root / 'demo.nes').write_bytes(program())
    (root / 'binding.json').write_text(json.dumps({
        'interface': 'demo/0', 'pack': 'demo', 'rom': 'demo.nes', 'sha256': sha256(root / 'demo.nes'),
        'events': {'tick': {'pc': TICK}, 'paint': {'pc': PAINT}}}))
    return Game('demo', root / 'recipes', root / 'out', pack=root / 'pack.json')


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name).resolve()
        self.game = demo(self.root)

    def tearDown(self):
        self.dir.cleanup()

    def test_valid_binding(self):
        rom, events = binding.load(self.game, self.root / 'binding.json')
        self.assertEqual((rom, events), (self.root / 'demo.nes', {'tick': TICK, 'paint': PAINT}))

    def test_invalid_bindings_are_rejected(self):
        good = json.loads((self.root / 'binding.json').read_text())
        for change in ({'interface': 'other/0'}, {'pack': 'other'}, {'sha256': '0' * 64},
                       {'events': {'tick': {'pc': TICK}}}, {'events': {'tick': {'pc': 0x10}, 'paint': {'pc': PAINT}}},
                       {'events': {'tick': {'pc': TICK}, 'paint': {'pc': TICK}}}, {'extra': 1}):
            with self.subTest(change=change):
                (self.root / 'bad.json').write_text(json.dumps({**good, **change}))
                with self.assertRaises(SetupError):
                    binding.load(self.game, self.root / 'bad.json')


    def test_controller_only_pack_accepts_a_binding_without_events(self):
        config = {k: v for k, v in CONFIG.items() if k not in ('events', 'gameplay_start', 'compare')}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            game = demo(root, {**config, 'interface': 'hardware/0'})
            good = json.loads((root / 'binding.json').read_text())
            del good['events']
            good['interface'] = 'hardware/0'
            for binding_value in (good, {**good, 'events': {}}):
                (root / 'b.json').write_text(json.dumps(binding_value))
                self.assertEqual(binding.load(game, root / 'b.json'), (root / 'demo.nes', {}))
            no_interface = demo(root / 'x', config)
            with self.assertRaises(SetupError):
                binding.load(no_interface, root / 'b.json')


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.game = demo(self.root)

    def tearDown(self):
        self.dir.cleanup()

    def test_lua_configuration(self):
        config = nes.capture_config(self.game, self.game.session('play'), {'tick': TICK, 'paint': PAINT}, '/w.wav')
        self.assertEqual(config['tape'], [[5, 16, 3], [20, 192, 2]])
        self.assertEqual(config['events'], [{'name': 'tick', 'pc': TICK, 'action': 'count'},
                                            {'name': 'paint', 'pc': PAINT, 'action': 'replace_a', 'values': [RED, GREEN]}])
        self.assertEqual(config['start'], {'event': 'tick', 'occurrence': 1, 'plus': 2})
        self.assertEqual(len(config['masks']), AFTER)
        self.assertEqual(nes.lua({'a': [1, 'x'], 'b': True}), '{["a"]={1,"x"},["b"]=true}')
        boot = nes.capture_config(self.game, self.game.session('boot'), {'tick': TICK, 'paint': PAINT}, '/w.wav')
        self.assertEqual((boot['frames'], boot['events'][1]['values']), (240, []))

    def test_tapes_must_count_from_power_on(self):
        path = self.root / 'recipes/sessions/play.json'
        session = json.loads(path.read_text())
        session['menu_tape'] = 'gameplay_start+5:A'
        path.write_text(json.dumps(session))
        with self.assertRaises(SetupError):
            nes.capture_config(self.game, self.game.session('play'), {'tick': TICK, 'paint': PAINT}, '/w.wav')

    def test_runner_enables_sound_and_writes_configuration(self):
        seen = {}

        def fake_popen(command, **kwargs):
            seen.update(command=command, env=kwargs['env'])
            raise OSError('not launched')
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / 'run'
            run.mkdir()
            with patch('fceux_process.shutil.which', return_value='/bin/fceux'), \
                    patch('fceux_process.subprocess.Popen', side_effect=fake_popen), self.assertRaises(OSError):
                fceux_process.run('fceux', self.root / 'demo.nes', self.root / 'demo.nes', run, sound_rate=48000,
                                  env={'EXTRA': '1'}, config_entries={'SDL.ShowGuiMessages': 0})
            cfg = (run / 'home/fceux/fceux.cfg').read_text()
        self.assertIn('--soundrate', seen['command'])
        self.assertEqual(seen['command'][seen['command'].index('--sound') + 1], '1')
        self.assertEqual((seen['env']['SDL_AUDIODRIVER'], seen['env']['EXTRA']), ('disk', '1'))
        self.assertEqual(cfg, 'SDL.ShowGuiMessages = 0\n')


class FailureTests(unittest.TestCase):
    def test_lua_errors_stop_the_run_at_once(self):
        class Idle:
            pid = 0

            def poll(self):
                return None

        def popen(command, stdout, **kwargs):
            stdout.write(b'driver.lua:12: attempt to index a nil value\n')
            stdout.flush()
            return Idle()
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / 'run'
            run.mkdir()
            rom = Path(d) / 'c.nes'
            rom.write_bytes(b'NES')
            with patch('fceux_process.shutil.which', return_value='/bin/fceux'), \
                    patch('fceux_process.subprocess.Popen', side_effect=popen), patch('fceux_process.stop'):
                with self.assertRaisesRegex(ValueError, 'Lua error: driver.lua:12'):
                    fceux_process.run('fceux', rom, rom, run, timeout=30)

    def test_sameboy_library_without_the_audio_exports_is_refused(self):
        import ctypes.util
        libc = ctypes.util.find_library('c')
        with self.assertRaises(SetupError):
            gb.check_library(libc)

    def test_an_unloadable_driver_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as d:
            game = demo(Path(d), {**CONFIG, 'gb_driver': 'no_such_module:Driver'})
            with self.assertRaises(SetupError):
                gb.record(game, 'play', Path(d) / 'gb.gb', Path(d) / 'lib', Path(d) / 'boot')

    def test_plans_validate_clips_before_capture(self):
        from footage import record
        with tempfile.TemporaryDirectory() as d:
            game = demo(Path(d))
            (Path(d) / 'recipes/clips.json').unlink()
            self.assertEqual(record.plan(game, 'nes', [])[0], ['boot', 'play'])   # capture alone needs no clips
            for command in ('all', 'tools', 'deliver'):
                with self.subTest(command=command), self.assertRaises(SetupError):
                    record.plan(game, command, [])


class FakeDriver:
    """Counts one event per frame from frame 10; returns the frame number as its picture."""

    def __init__(self):
        self.frame, self.cpu = 0, None

    def advance(self, mask=0):
        self.frame += 1
        return bytes([self.frame % 256]) * (160 * 144)

    def counts(self):
        return {'tick': max(0, self.frame - 9), 'paint': 0}


class FakeTap:
    def __init__(self, driver):
        self.driver = driver

    def take(self):
        return array.array('h', [self.driver.frame] * (2 * (803 + self.driver.frame % 2)))


class CaptureLoopTests(unittest.TestCase):
    def test_gameplay_start_input_and_audio_per_frame(self):
        with tempfile.TemporaryDirectory() as d:
            game = demo(Path(d))
            driver = FakeDriver()
            out = Path(d) / 'take'
            out.mkdir()
            result = gb.capture(game, game.session('play'), driver, FakeTap(driver), out / 'shades', out / 'audio.wav')
            start = 10 + 2   # first tick on frame 10, plus two frames
            self.assertEqual(result['anchors'], {'power_on': 0, 'gameplay_start': start})
            self.assertEqual(result['frames'], start + AFTER)
            self.assertEqual(result['input'][4:7], [16, 16, 16])            # 5:A held 3 frames
            self.assertEqual(result['input'][start:start + 4], [0, 16, 32, 48])   # mask tape after start
            self.assertEqual(result['events']['tick'][9:12], [1, 2, 3])
            self.assertEqual(len(result['samples_per_frame']), result['frames'])
            self.assertEqual((out / 'shades').stat().st_size, result['frames'] * 160 * 144)
            self.assertEqual(driver.frame, result['frames'] + 2)              # two trailing audio frames


def emulator(*names):
    return all(os.environ.get(n) for n in names)


@unittest.skipUnless(emulator('FCEUX_BIN') and shutil.which('zstd'), 'set FCEUX_BIN to a kit-built FCEUX')
class FceuxCaptureTests(unittest.TestCase):
    def test_quiet_power_on_before_the_first_tone(self):
        from footage import checks
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root = Path(d)
            game = demo(root, {'schema': 1, 'interface': 'hardware/0', 'nes_colors': CONFIG['nes_colors']})
            # Stop before the synthetic cartridge enables the pulse channel on NMI 30.
            (game.recipes / 'sessions/boot.json').write_text(json.dumps(
                {'name': 'boot', 'kind': 'controller', 'frames': 26, 'allow_silent': True}))
            s = game.session('boot')
            nes.record(game, 'boot', root / 'demo.nes', {}, Path(shutil.which(os.environ['FCEUX_BIN'])).resolve())
            take = game.take_dir('boot', 'nes')
            self.assertFalse(checks.nes_audio(take, s['frames'])['passed'])
            audio = checks.nes_audio(take, s['frames'], allow_silent=s['allow_silent'])
            self.assertTrue(audio['passed'], audio)
            self.assertTrue(audio['silent_session'])

    def test_synthetic_program_end_to_end(self):
        from footage import checks
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root = Path(d)
            game = demo(root)
            rom, events = binding.load(game, root / 'binding.json')
            fceux = Path(shutil.which(os.environ['FCEUX_BIN'])).resolve()
            nes.record(game, 'play', rom, events, fceux)
            take = game.take_dir('play', 'nes')
            capture = load(take / 'capture.json')
            start = capture['anchors']['gameplay_start']
            self.assertEqual(capture['frames'], start + AFTER)
            tick = capture['events']['tick']
            self.assertEqual(tick[start - 1:start + 3], [tick[start - 1] + i for i in range(4)])
            self.assertEqual(capture['events']['paint'], tick)
            palette = load(take / 'palette.json')['index_rgb']
            self.assertTrue({str(RED), str(GREEN)} <= set(palette))
            frames = __import__('subprocess').run(['zstd', '-qdc', str(take / 'frames.gd.zst')],
                                                  capture_output=True, check=True).stdout
            size = 11 + 256 * 240 * 4
            colours = [tuple(frames[f * size + 11 + 1:f * size + 11 + 4]) for f in range(start, capture['frames'])]
            self.assertEqual(set(colours), {tuple(palette[str(RED)]), tuple(palette[str(GREEN)])})
            self.assertTrue(all(a != b for a, b in zip(colours, colours[1:])))   # one replacement per frame
            audio = checks.nes_audio(take, capture['frames'])
            self.assertTrue(audio['passed'], audio)
            self.assertAlmostEqual(audio['wav_start_frames'], checks.WAV_START_FRAMES, delta=checks.WAV_START_TOLERANCE)


    def test_palette_matches_the_recorded_frames_including_grey_zero(self):
        # Shades that include NES colour $00, which FCEUX's raw buffer shows as black on frame 1.
        from footage.checks import ShadeMap
        config = {**CONFIG, 'nes_colors': [0x30, 0x10, 0x00, 0x0F]}
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root = Path(d)
            game = demo(root, config)
            path = root / 'recipes/sessions/play.json'
            session = json.loads(path.read_text())
            session['paints'] = [0x00, 0x0F]
            path.write_text(json.dumps(session))
            rom, events = binding.load(game, root / 'binding.json')
            nes.record(game, 'play', rom, events, Path(shutil.which(os.environ['FCEUX_BIN'])).resolve())
            take = game.take_dir('play', 'nes')
            palette = load(take / 'palette.json')['index_rgb']
            frames = __import__('subprocess').run(['zstd', '-qdc', str(take / 'frames.gd.zst')],
                                                  capture_output=True, check=True).stdout
            size = 11 + 256 * 240 * 4
            start = load(take / 'capture.json')['anchors']['gameplay_start']
            shown = {tuple(frames[f * size + 12:f * size + 15]) for f in range(start, start + 4)}
            self.assertEqual(shown, {tuple(palette['0']), tuple(palette['15'])})
            self.assertNotEqual(palette['0'], palette['15'])
            ShadeMap(load(take / 'palette.json'), config['nes_colors'])   # four distinct shades


@unittest.skipUnless(emulator('SAMEBOY_LIB', 'SAMEBOY_BOOT'), 'set SAMEBOY_LIB and SAMEBOY_BOOT')
class SameBoyCaptureTests(unittest.TestCase):
    def test_boot_rom_with_blank_cartridge(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root = Path(d)
            game = demo(root)
            (root / 'blank.gb').write_bytes(bytes(32768))
            driver = gb.ControllerDriver(os.environ['SAMEBOY_LIB'], os.environ['SAMEBOY_BOOT'], root / 'blank.gb', None)
            tap = gb.PcmTap(driver.cpu)
            try:
                result = gb.capture(game, game.session('boot'), driver, tap, root / 'shades', root / 'audio.wav')
            finally:
                tap.close()
                driver.close()
            spans = result['samples_per_frame']
            self.assertEqual(len(spans), 240)
            # About 803.7 samples per full frame; frames are shorter while the LCD is switched off and on.
            self.assertTrue(all(0 < n <= 805 for n in spans) and spans.count(803) + spans.count(804) > 200, spans[:10])
            import wave
            with wave.open(str(root / 'audio.wav')) as w:
                self.assertEqual((w.getnchannels(), w.getframerate()), (2, 48000))
                pcm = array.array('h', w.readframes(w.getnframes()))
            self.assertGreaterEqual(len(pcm) // 2, sum(spans))   # plus two trailing frames
            self.assertGreater(max(abs(v) for v in pcm), 1000)   # the boot chime



EXTENSION = '''return function(api)
  local seen = nil
  api.on_frame(function(frame, start)
    if start and frame == start then seen = frame; api.note('start_frame', frame) end
  end)
  api.on_finish(function()
    api.note('label', api.settings.label .. ' ' .. api.session.name)
    api.note('a key', 'two words\\nand a second line')
    if api.settings.fail then return 'asked to fail' end
    if api.settings.fail_quietly then api.fail('failed through api.fail') end
    if not seen then return 'gameplay start not seen' end
  end)
end
'''


def with_extension(root, settings):
    (root / 'recipes').mkdir(parents=True)
    (root / 'recipes/ext.lua').write_text(EXTENSION)
    return demo(root, {**CONFIG, 'extensions': {'nes': [{'script': 'ext.lua', 'settings': settings}]}})


class ExtensionTests(unittest.TestCase):
    def test_lua_configuration_carries_session_and_extensions(self):
        self.assertEqual(nes.lua({'x y': None, 'n': [1]}), '{["x y"]=nil,["n"]={1}}')
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            game = with_extension(root, {'label': 'demo'})
            config = nes.capture_config(game, game.session('play'), {'tick': TICK, 'paint': PAINT}, '/w.wav')
            self.assertEqual(config['session']['paints'], [RED, GREEN])
            self.assertNotIn('masks_path', config['session'])
            self.assertEqual(config['extensions'], [{'script': str(root / 'recipes/ext.lua'), 'settings': {'label': 'demo'},
                                                     'recipes': str(root / 'recipes')}])

    def test_extensions_must_exist_in_the_recipe_folder(self):
        for extensions in ({'nes': [{'script': 'missing.lua'}]}, {'nes': None}, {'nes': [{'script': '../outside.lua'}]},
                           {'nes': [{'script': '/etc/hosts'}]}):
            with self.subTest(extensions=extensions), tempfile.TemporaryDirectory() as d:
                (Path(d) / 'outside.lua').write_text('return function() end')
                with self.assertRaises(SetupError):
                    demo(Path(d), {**CONFIG, 'extensions': extensions})

    def test_lua_strings_survive_any_text(self):
        self.assertEqual(nes.lua('a"b\\c\nd—'), '"a\\034b\\092c\\010d\\226\\128\\148"')
        self.assertEqual(nes.lua(1.5), '1.5')

    def test_files_named_by_extension_settings_are_part_of_the_take(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            (root / 'recipes').mkdir(parents=True)
            (root / 'recipes/ext.lua').write_text(EXTENSION)
            (root / 'recipes/symbols.lua').write_text('return {}')
            game = demo(root, {**CONFIG, 'extensions': {'nes': [{'script': 'ext.lua', 'settings': {'symbols': 'symbols.lua', 'label': 'x'}}]}})
            files = game.extension_files()
            self.assertEqual(list(files), ['symbols=symbols.lua'])
            (root / 'recipes/symbols.lua').write_text('return {changed = 1}')
            self.assertNotEqual(game.extension_files(), files)

    def test_notes_must_agree_between_machines(self):
        from footage import checks
        with tempfile.TemporaryDirectory() as d:
            game = demo(Path(d))
            s = game.session('boot')
            capture = {'frames': 240, 'anchors': {'power_on': 0}, 'input': [0] * 240, 'events': {}}
            same = checks.inputs(game, s, {**capture, 'notes': {'a': '1'}}, {**capture, 'notes': {'a': '1'}})
            differ = checks.inputs(game, s, {**capture, 'notes': {'a': '1'}}, {**capture, 'notes': {'a': '2'}})
            self.assertEqual((same['passed'], differ['passed']), (True, False))
            self.assertNotIn('notes_match', checks.inputs(game, s, capture, capture))


class DriverHookTests(unittest.TestCase):
    def test_driver_hooks_run_and_notes_are_kept(self):
        class Hooked(FakeDriver):
            def __init__(self):
                super().__init__()
                self.calls = []

            def on_frame(self, frame, start):
                self.calls.append((frame, start))

            def finish(self):
                self.finished = True

            def notes(self):
                return {'count': len(self.calls)}
        with tempfile.TemporaryDirectory() as d:
            game = demo(Path(d))
            driver = Hooked()
            out = Path(d) / 'take'
            out.mkdir()
            result = gb.capture(game, game.session('play'), driver, FakeTap(driver), out / 'shades', out / 'audio.wav')
            self.assertTrue(driver.finished)
            self.assertEqual(result['notes'], {'count': str(result['frames'])})
            self.assertEqual(driver.calls[9], (10, 12))   # gameplay start known once the first tick happened

    def test_driver_is_found_in_the_recipe_folder_first(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            game = demo(root, {**CONFIG, 'gb_driver': 'recipe_driver:Driver'})
            (root / 'recipes/recipe_driver.py').write_text('class Driver:\n    sources = []\n')
            self.assertEqual(gb.driver_class(game).__module__, 'recipe_driver')


class UnavailableTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.game = demo(self.root)
        path = self.root / 'recipes/sessions/play.json'
        session = json.loads(path.read_text())
        session['unavailable'] = 'needs a hook this candidate lacks'
        path.write_text(json.dumps(session))
        (self.root / 'recipes/clips.json').write_text(json.dumps([
            {'clip': 'b', 'title': 'B', 'setup': 'none', 'session': 'boot', 'cut': {'from': ['power_on', 1], 'to': ['power_on', 9]}},
            {'clip': 'p', 'title': 'P', 'setup': 'none', 'session': 'play', 'cut': {'from': ['power_on', 1], 'to': ['power_on', 9]}}]))

    def tearDown(self):
        self.dir.cleanup()

    def test_commands_without_names_skip_unavailable_sessions_and_clips(self):
        from footage import record
        self.assertEqual(record.plan(self.game, 'all', []), (['boot'], ['b']))
        self.assertEqual(record.plan(self.game, 'nes', ['play'])[0], ['play'])
        self.assertEqual(record.skipped(self.game), {'play': 'needs a hook this candidate lacks'})

    def test_unavailable_sessions_are_recorded_only_on_request_and_never_delivered(self):
        from footage.project import allow_unavailable
        s = self.game.session('play')
        with patch.dict(os.environ, {'FOOTAGE_ALLOW_UNAVAILABLE': ''}), self.assertRaisesRegex(SetupError, 'unavailable'):
            allow_unavailable(s)
        with patch.dict(os.environ, {'FOOTAGE_ALLOW_UNAVAILABLE': '1'}):
            self.assertFalse(allow_unavailable(s))
        self.assertTrue(allow_unavailable(self.game.session('boot')))
        with patch.dict(os.environ, {'FOOTAGE_ALLOW_UNAVAILABLE': ''}), self.assertRaises(SetupError):
            gb.record(self.game, 'play', self.root / 'gb.gb', self.root / 'lib', self.root / 'boot')


@unittest.skipUnless(emulator('FCEUX_BIN') and shutil.which('zstd'), 'set FCEUX_BIN to a kit-built FCEUX')
class FceuxExtensionTests(unittest.TestCase):
    def test_extension_hooks_and_notes_in_a_real_capture(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root = Path(d)
            game = with_extension(root, {'label': 'demo'})
            rom, events = binding.load(game, root / 'binding.json')
            fceux = Path(shutil.which(os.environ['FCEUX_BIN'])).resolve()
            nes.record(game, 'play', rom, events, fceux)
            capture = load(game.take_dir('play', 'nes') / 'capture.json')
            self.assertEqual(capture['notes'], {'start_frame': str(capture['anchors']['gameplay_start']),
                                                'label': 'demo play', 'a key': 'two words\nand a second line'})
            failing = with_extension(root / 'again', {'label': 'demo', 'fail': True})
            rom, events = binding.load(failing, root / 'again/binding.json')
            with self.assertRaisesRegex(SetupError, 'asked to fail'):
                nes.record(failing, 'play', rom, events, fceux)
            quiet = with_extension(root / 'third', {'label': 'demo', 'fail_quietly': True})
            rom, events = binding.load(quiet, root / 'third/binding.json')
            with self.assertRaisesRegex(SetupError, 'failed through api.fail'):
                nes.record(quiet, 'play', rom, events, fceux)


if __name__ == '__main__':
    unittest.main()
