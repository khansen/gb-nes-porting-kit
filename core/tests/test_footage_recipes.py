"""Footage recipes, anchors, records and timing helpers; standard library only."""
import contextlib
import io
import json
import re
import tempfile
import unittest
import wave
from pathlib import Path

from footage.deliver import write_wav
from footage.files import SetupError, changed, dump, load
from footage.media import GB_FPS, NES_FPS, RATE, timestamp_filter
from footage.project import Game, cut_frames, parse_tape, tape_mask
from footage import record

CONFIG = {'schema': 1, 'interface': 'demo-replay/0', 'nes_colors': [57, 39, 28, 15],
          'events': {'choice': {'nes': 'replace_a', 'values': 'choices'}, 'update': {'nes': 'count'}},
          'gameplay_start': {'event': 'update', 'occurrence': 1, 'plus': 6},
          'compare': {'choice': 'all', 'update': 'until_original_stops'}}
PACK = {'id': 'demo', 'viewport': {'x': 48, 'y': 32, 'width': 160, 'height': 144}}


def write_recipes(root, config=CONFIG):
    (root / 'sessions').mkdir(parents=True)
    (root / 'footage.json').write_text(json.dumps(config))
    (root / 'pack.json').write_text(json.dumps(PACK))
    (root / 'clips.json').write_text(json.dumps([
        {'clip': 'boot', 'title': 'Boot', 'setup': 'none', 'session': 'menus',
         'cut': {'from': ['power_on', 1], 'to': ['power_on', 30]}}]))
    (root / 'sessions/menus.json').write_text(json.dumps(
        {'name': 'menus', 'kind': 'controller', 'menu_tape': '10:S,title+5:AB:2', 'frames': 40}))
    (root / 'sessions/play.json').write_text(json.dumps(
        {'name': 'play', 'kind': 'gameplay', 'menu_tape': '10:S', 'frames_after_start': 4,
         'choices': [1, 2], 'masks': 'play.masks'}))
    (root / 'sessions/play.masks').write_text('0\n8\n8\n16\n99\n')


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        write_recipes(self.root)
        self.game = Game('demo', self.root, self.root / 'out', pack=self.root / 'pack.json')

    def tearDown(self):
        self.dir.cleanup()

    def test_sessions_masks_and_anchors(self):
        self.assertEqual(self.game.session_names(), ['menus', 'play'])
        play = self.game.session('play')
        self.assertEqual(self.game.masks(play), [0, 8, 8, 16])
        self.assertEqual(set(self.game.anchors(play)), {'power_on', 'gameplay_start'})
        play['anchors'] = {'title': {'screen': {'gb_frame': 9}, 'after': 'power_on'}}
        self.assertEqual(list(self.game.anchors(play)), ['power_on', 'gameplay_start', 'title'])
        self.assertEqual(set(self.game.recipe_sha256(play)), {'play.json', 'play.masks'})
        self.assertEqual(self.game.lcd, (slice(32, 176), slice(48, 208)))

    def test_wide_pack_needs_an_explicit_window(self):
        pack = self.root / 'pack.json'
        dump(pack, {**PACK, 'viewport': {'x': 0, 'y': 24, 'width': 256, 'height': 168}})
        with self.assertRaisesRegex(SetupError, 'gb_window'):
            Game('demo', self.root, pack=pack)
        for x in (0, 23, 96):
            dump(self.root / 'footage.json', {**CONFIG, 'layout': {'gb_window': {'x': x, 'y': 48}}})
            game = Game('demo', self.root, pack=pack)
            self.assertEqual(game.lcd, (slice(48, 192), slice(x, x + 160)))
            self.assertEqual(game.layout.size(6), (2496, 1008))

    def test_layout_rejects_clipping_and_invalid_labels(self):
        panel = {'x': 0, 'y': 32, 'width': 256, 'height': 144}
        for bad in ({'nes': {**panel, 'width': 159}}, {'nes': {**panel, 'x': 1}},
                    {'nes': {**panel, 'y': -1}}, {'nes': {**panel, 'height': 209}},
                    {'nes': {**panel, 'width': 190}}, {'nes': {**panel, 'x': False}},
                    {'gb_window': {'x': 49, 'y': 32}}, {'gb_window': {'x': 48, 'y': 31}},
                    {'gb_window': {'x': 47, 'y': 32}}, {'gb_window': {'x': 48, 'y': 33}},
                    {'gb_window': {'x': 48.0, 'y': 32}}, {'window': [0, 0]},
                    {'labels': {'gb': 'GB'}}, {'labels': {'gb': 'X' * 27, 'nes': 'NES'}},
                    {'labels': {'gb': 'GB', 'nes': '   '}}, {'labels': {'gb': 'GB', 'nes': '?'}}):
            with self.subTest(bad=bad):
                dump(self.root / 'footage.json', {**CONFIG, 'layout': bad})
                with self.assertRaises(SetupError):
                    Game('demo', self.root, pack=self.root / 'pack.json')

    def test_allow_silent_requires_a_boolean(self):
        path = self.root / 'sessions/menus.json'
        session = load(path)
        for value in (True, False):
            dump(path, {**session, 'allow_silent': value})
            self.assertIs(self.game.session('menus')['allow_silent'], value)
        for value in ('false', 1, None):
            dump(path, {**session, 'allow_silent': value})
            with self.subTest(value=value), self.assertRaisesRegex(SetupError, 'allow_silent'):
                self.game.session('menus')

    def test_tape_offsets_count_from_their_anchor(self):
        items = parse_tape('10:S,title+5:AB:2')
        self.assertEqual(items, [('power_on', 10, 'S', 3), ('title', 5, 'AB', 2)])
        anchors = {'power_on': 0, 'title': 100}
        masks = [tape_mask(items, anchors, f) for f in range(1, 111)]
        self.assertEqual([f for f, m in enumerate(masks, 1) if m == 128], [10, 11, 12])
        self.assertEqual([f for f, m in enumerate(masks, 1) if m == 48], [105, 106])

    def test_bad_tape_items_are_rejected(self):
        for bad in ('10', 'x:S', '10:Q', 'Title+1:A', '10:S:0'):
            with self.subTest(bad=bad), self.assertRaises(SetupError):
                parse_tape(bad)
        with self.assertRaises(SetupError):
            tape_mask(parse_tape('title+5:S'), {'power_on': 0}, 5)

    def test_screen_anchor_definitions_are_validated(self):
        path = self.root / 'sessions/play.json'
        base = json.loads(path.read_text())
        good = {'title': {'screen': {'gb_frame': 600}, 'after': 'power_on'},
                'demo': {'screen': {'gb_frame': 900}, 'after': 'title'}}
        path.write_text(json.dumps({**base, 'anchors': good}))
        self.assertEqual(list(self.game.session('play')['anchors']), ['title', 'demo'])
        for bad in ({'power_on': {'screen': {'gb_frame': 1}, 'after': 'power_on'}},
                    {'Title': {'screen': {'gb_frame': 1}, 'after': 'power_on'}},
                    {'x': {'screen': {'gb_frame': 0}, 'after': 'power_on'}},
                    {'x': {'screen': {'gb_frame': 5}, 'after': 'later'}},
                    {'x': {'screen': {'gb_frame': 5}}}):
            with self.subTest(bad=bad):
                path.write_text(json.dumps({**base, 'anchors': bad}))
                with self.assertRaises(SetupError):
                    self.game.session('play')
        path.write_text(json.dumps(base))

    def test_an_empty_value_list_is_allowed(self):
        path = self.root / 'sessions/play.json'
        session = json.loads(path.read_text())
        session['choices'] = []
        path.write_text(json.dumps(session))
        self.assertEqual(self.game.session('play')['choices'], [])

    def test_gameplay_sessions_need_masks_and_event_values(self):
        for key in ('masks', 'choices'):
            with self.subTest(key=key):
                path = self.root / 'sessions/play.json'
                session = json.loads(path.read_text())
                del session[key]
                path.write_text(json.dumps(session))
                with self.assertRaises(SetupError):
                    self.game.session('play')
                write_recipes(self.root / key)
                path.write_text((self.root / key / 'sessions/play.json').read_text())

    def test_cuts_resolve_per_machine(self):
        shared = {'clip': 'c', 'cut': {'from': ['gameplay_start', 0], 'to': ['gameplay_start', 9]}}
        self.assertEqual(cut_frames(shared, 'nes', {'gameplay_start': 100}), (100, 109))
        split = {'clip': 'c', 'cut': {'nes': {'from': ['power_on', 1], 'to': ['power_on', 600]},
                                      'gb': {'from': ['power_on', 1], 'to': ['power_on', 601]}}}
        self.assertEqual(cut_frames(split, 'gb', {'power_on': 0}), (1, 601))
        with self.assertRaises(SetupError):
            cut_frames(shared, 'nes', {'power_on': 0})
        early = {'clip': 'c', 'cut': {'from': ['copyright', -5], 'to': ['copyright', 90]}}
        self.assertEqual(cut_frames(early, 'nes', {'copyright': 3}), (1, 93))   # starts at power-on at the earliest
        self.assertEqual(cut_frames(early, 'gb', {'copyright': 99}), (94, 189))

    def test_execution_callback_requires_a_boolean_when_present(self):
        for flag in (True, False, None, 0, 1, 'false', [], {}):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as other:
                root = Path(other)
                write_recipes(root, dict(CONFIG, requires_execution_callback=flag))
                if type(flag) is bool:
                    game = Game('demo', root, pack=root / 'pack.json')
                    self.assertIs(game.config['requires_execution_callback'], flag)
                else:
                    with self.assertRaisesRegex(SetupError, 'requires_execution_callback must be a boolean'):
                        Game('demo', root, pack=root / 'pack.json')

    def test_invalid_configuration_is_rejected(self):
        for change in ({'nes_colors': [1, 1, 2, 3]}, {'events': {'x': {'nes': 'poke'}}},
                       {'compare': {'missing': 'all'}}, {'gameplay_start': {'event': 'nope'}}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as other:
                write_recipes(Path(other), {**CONFIG, **change})
                with self.assertRaises(SetupError):
                    Game('demo', other, pack=Path(other) / 'pack.json')

    def test_short_mask_tape_is_rejected(self):
        (self.root / 'sessions/play.masks').write_text('0\n1\n')
        with self.assertRaises(SetupError):
            self.game.masks(self.game.session('play'))


class RecordTests(unittest.TestCase):
    def test_atomic_records_and_changed_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'r.json'
            dump(path, {'a': 1})
            self.assertEqual(load(path), {'a': 1})
            self.assertEqual(list(Path(d).iterdir()), [path])
        old = {'files': {'rom': 'x', 'emu': 'y'}, 'recipe': 'r'}
        self.assertEqual(changed(old, {'files': {'rom': 'z', 'emu': 'y'}, 'recipe': 'r'}), ['files/rom'])
        self.assertEqual(changed(None, {'recipe': 'r'}), ['recipe'])

    def test_commands_without_names_reject_names(self):
        for command in ('audit', 'pages', 'after-capture'):
            with self.subTest(command=command):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(record.main(['--game', 'tetris', command, 'extra']), 2)
                self.assertIn('takes no names', err.getvalue())


class TimingTests(unittest.TestCase):
    def test_timestamps_stay_within_one_and_a_half_samples(self):
        ideal = RATE / GB_FPS
        spans, total = [], 0.0
        for _ in range(400):
            total += ideal
            spans.append(int(total) - sum(spans))
        spans[100] -= 5      # a few samples short: must still be corrected
        spans[250] -= 300    # a short LCD frame
        pts = [sum(spans[:i]) for i in range(len(spans))]
        expr = timestamp_filter(pts, GB_FPS)
        terms = [(int(i), float(e)) for i, e in re.findall(r'if\(gte\(N,(\d+)\),([-\d.]+),0\)', expr)]
        for n, t in enumerate(pts):
            placed = int(n * ideal + sum(e for i, e in terms if n >= i) + 0.5)
            self.assertLessEqual(abs(placed - t), 1.5, n)

    def test_constant_rate_needs_no_corrections(self):
        self.assertNotIn('if(', timestamp_filter([i * RATE / NES_FPS for i in range(1000)], NES_FPS))


class WavTests(unittest.TestCase):
    def test_cut_pads_leading_silence_and_counts_clipping(self):
        with tempfile.TemporaryDirectory() as d:
            source, target = Path(d) / 's.wav', Path(d) / 't.wav'
            with wave.open(str(source), 'wb') as w:
                w.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                w.writeframes(b''.join(v.to_bytes(2, 'little', signed=True) for v in (1, 2, 32767, 4, -32768, 6)))
            self.assertEqual(write_wav(source, -2, 5, target), 1)
            with wave.open(str(target)) as w:
                data = w.readframes(w.getnframes())
            self.assertEqual([int.from_bytes(data[i:i + 2], 'little', signed=True) for i in range(0, 10, 2)],
                             [0, 0, 1, 2, 32767])
            self.assertEqual(write_wav(source, 2, 4, target), 2)
            with self.assertRaises(RuntimeError):
                write_wav(source, 3, 4, target)


if __name__ == '__main__':
    unittest.main()
