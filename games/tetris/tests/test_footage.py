"""Tetris comparison-footage recipes and the original-ROM driver."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from footage.project import Game, cut_frames
import footage_driver

PACK = Path(__file__).resolve().parents[1]


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.game = Game('tetris')

    def test_configuration_follows_the_pack(self):
        replay = json.loads((PACK / 'replay-interface.json').read_text())
        startup = json.loads((PACK / 'startup.json').read_text())
        config = self.game.config
        self.assertEqual(config['interface'], replay['id'])
        self.assertEqual(set(config['events']), set(replay['events']))
        self.assertEqual(config['nes_colors'], startup['nes_colors'])
        self.assertEqual(config['gb_driver'], 'footage_driver:TetrisDriver')

    def test_every_session_and_clip_is_valid(self):
        names = self.game.session_names()
        for name in names:
            s = self.game.session(name)
            if s['kind'] == 'gameplay':
                self.assertEqual(len(self.game.masks(s)), s['frames_after_start'])
                self.assertTrue(s['choices'] and all(0 <= p < 7 for p in s['choices']), name)
        clips = self.game.clips()
        self.assertEqual(len(clips), 14)
        used = set()
        for c in clips:
            self.assertIn(c['session'], names)
            used.add(c['session'])
            anchors = {name: 1000 for name in self.game.anchors(self.game.session(c['session']))}
            for machine in ('nes', 'gb'):
                first, last = cut_frames(c, machine, anchors)
                self.assertLessEqual(first, last, c['clip'])
            self.assertTrue(c['setup'] and c['title'], c['clip'])
        self.assertEqual(used, set(names))

    def test_public_clips_use_no_per_machine_frame_numbers(self):
        for c in self.game.clips():
            self.assertNotIn('nes', c['cut'], c['clip'])
            self.assertNotIn('gb', c['cut'], c['clip'])


class DriverTests(unittest.TestCase):
    def test_gameplay_sessions_report_both_replay_events(self):
        class Original:
            def __init__(self, library, boot, rom, choices):
                self.choices, self.cpu, self.events, self.updates = choices, object(), [{}, {}], [1]
        with patch('footage_driver.original_gameplay.OriginalGameplay', Original):
            driver = footage_driver.TetrisDriver('lib', 'boot', 'rom', {'kind': 'gameplay', 'choices': [1, 2]})
        self.assertEqual(driver.game.choices, [1, 2])
        self.assertEqual(driver.counts(), {'piece_choice': 2, 'play_update': 1})

    def test_controller_sessions_inject_nothing(self):
        with patch('footage_driver.sameboy_frames.DmgFrames') as frames:
            driver = footage_driver.TetrisDriver('lib', 'boot', 'rom', {'kind': 'controller'})
        self.assertIsNone(driver.game)
        self.assertIs(driver.cpu, frames.return_value)
        self.assertEqual(driver.counts(), {})

    def test_sources_cover_the_original_cpu_adapter(self):
        names = {Path(p).name for p in footage_driver.TetrisDriver.sources}
        self.assertEqual(names, {'footage_driver.py', 'original_gameplay.py'})


if __name__ == '__main__':
    unittest.main()
