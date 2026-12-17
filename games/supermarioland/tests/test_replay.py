"""Host-only checks with synthetic observations and a cartridge-shaped byte array."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hardware_interface import digest
from nes_target import header
from footage.project import Game
from footage import binding
from footage.files import SetupError
from sml_observer import PlayClock, advance_mask
from sml_compare import Capture, Difference, boxes, challenge, check_no_jump, compare
import replay


PACK = replay.PACK
MANIFEST = replay.read(PACK/'acceptance.json')


def fake_play(case, nes):
    first = 425 if nes else 436
    length = case['after_entry'] + 1
    rows = []
    for f in range(1, first + length):
        mask = advance_mask(case['buttons'], f-first) if f >= first else 128 * (420 <= f <= 422)
        rows.append((f, mask, int(f >= first), 0))
    pictures = {key: [bytes(w*h)] * length
                for key, (_, _, w, h, _, _) in boxes(case, nes).items()}
    jump = next(a for a, _, m in case['buttons'] if m == 16)
    on, off = [a for a, _, m in case['buttons'] if m == 128]
    for f in range(length):
        pictures['hud'][f] = bytes(range(160)) * 16
        if jump < f < jump+30:
            pictures['world'][f] = bytes([1]) * (56*40)
        if on <= f < off:
            w, h = (80, 24) if nes else (71, 11)
            banner = bytearray(w*h)
            for y in range(8):
                start = (y+12)*w+24 if nes else y*w+16
                banner[start:start+40] = bytes(range(1, 41))
            pictures['banner'][f] = bytes(banner)
    return Capture(rows, pictures, first)


def fake_demos(case):
    n = case['frames']
    images = {k: [bytes(w*h)]*n for k, (_, _, w, h, _, _) in boxes(case).items()}
    for start, level, name in zip([100,2054,4008,5960], [755,2709,4661,6615], [1,2,3,1]):
        for i in range(start-1, start+639):
            images['title'][i] = bytes([2])*128
        for i in range(level-1, min(n, level+1292)):
            images['level'][i] = bytes([name])*192
            images['terrain'][i] = bytes([name])*768
    return Capture([(i+1,0,0,0) for i in range(n)], images, 1)


class ReplayTests(unittest.TestCase):
    def test_binding(self):
        pack = replay.read(PACK/'pack.json')
        target = pack['target']
        with TemporaryDirectory() as temp:
            path = Path(temp)/'binding.json'
            rom = path.with_name('image.nes')
            rom.write_bytes(header(target) + bytes(target['prg_bytes']-6)
                            + (0xe000).to_bytes(2, 'little')*3 + bytes(target['chr_rom_bytes']))
            data = dict(pack=pack['id'], rom=rom.name, sha256=digest(rom),
                        interface='sml-replay/0', events={'play_update': {'pc': 0xe000}})
            replay.save(path, data)
            self.assertEqual(replay.replay_binding(path, pack), (rom.resolve(), 0xe000))
            for patch in [dict(interface='hardware/0'), dict(pack='other'), dict(sha256='0'*64),
                          dict(events={}), dict(extra='forbidden'),
                          dict(events=dict(data['events'], spare={'pc': 0xe001})),
                          *(dict(events={'play_update': {'pc': pc}})
                            for pc in (True, 0x8000, 0xbfff, 0xfffa, '57344'))]:
                replay.save(path, dict(data, **patch))
                with self.subTest(patch=patch), self.assertRaises(ValueError):
                    replay.replay_binding(path, pack)

    def test_opening_footage_window(self):
        game = Game('supermarioland', recipes=PACK/'footage/opening')
        with TemporaryDirectory() as temp:
            root = Path(temp)
            rom = root/'image.nes'
            target = game.pack['target']
            rom.write_bytes(header(target) + bytes(target['prg_bytes']-6)
                            + (0xe000).to_bytes(2, 'little')*3 + bytes(target['chr_rom_bytes']))
            path = root/'binding.json'
            for pc in (0x8000, 0xbfff, 0xc000, 0xdfff, 0xe000, 0xfff9, 0xfffa):
                replay.save(path, dict(pack=game.name, rom=rom.name, sha256=digest(rom),
                                       interface='sml-replay/0', events={'play_update': {'pc': pc}}))
                if 0xc000 <= pc < 0xfffa:
                    self.assertEqual(binding.load(game, path)[1]['play_update'], pc)
                else:
                    with self.assertRaises(SetupError):
                        binding.load(game, path)

    def test_entry_mask_precedes_first_dispatch(self):
        case = MANIFEST['cases']['pause-resume']
        for first in (420, 421, 422, 423, 452, 453):
            sample = fake_play(case, False)
            sample.first = first
            sample.rows = [(f, 128 * (420 <= f <= 422) if f <= first else
                            advance_mask(case['buttons'], f-first), int(f >= first), 0)
                           for f in range(1, first + case['after_entry'] + 1)]
            if first in (420, 453):
                with self.assertRaisesRegex(Difference, 'entry'):
                    sample.audit(case)
            else:
                sample.audit(case)
                sample.rows[first-1] = (first, 1, 1, 0)
                with self.assertRaisesRegex(Difference, 'input'):
                    sample.audit(case)

    def test_pause_and_repeated_wait(self):
        clock = PlayClock()
        # Original CPU observations. A skipped dispatch after a poll can be pause.
        for pc in (0x0226,0x0293,0x0296,0x0226,0x07da,0x0293,0x0627,0x0296,
                   0x0226,0x07da,0x0296,0x0296,0x0226,0x07da,0x0293,0x0627,0x0296):
            clock.fetch(pc)
        self.assertEqual((clock.steps, clock.pauses), (3,1))

    def test_ownership_and_pixels(self):
        case = MANIFEST['cases']['pause-resume']
        source, candidate = fake_play(case, False), fake_play(case, True)
        result = challenge(case, source, candidate)
        self.assertEqual({x['control'] for x in result},
                         {'wrong owner','runs twice','missed entry','shift HUD','jump pixel',
                          'stale PAUSE','lost repeated frame'})
        candidate.rows.pop()
        with self.assertRaisesRegex(Difference, 'length'):
            compare(case, source, candidate)

    def test_rotation(self):
        case = MANIFEST['cases']['attract-cycle']
        a, b = fake_demos(case), fake_demos(case)
        self.assertEqual(len(challenge(case, a, b)), 2)
        b.images["level"][800] = bytes(192)
        with self.assertRaisesRegex(Difference,'level-count|terrain|return|demo-length'):
            compare(case, a, b)

    def test_mapper_ownership(self):
        with TemporaryDirectory() as temp:
            log = Path(temp)/'selector.tsv'
            log.write_text('5 32768 7\n')
            self.assertEqual(replay.selector_summary(log, 0xc000)['mode_one'], 0)
            log.write_text('5 32768 7\n6 40958 71\n7 32768 7\n')
            with self.assertRaisesRegex(ValueError, 'wrong execution window at 6'):
                replay.selector_summary(log, 0xc000)
            self.assertEqual(replay.selector_summary(log, 0xe000)['mode_one'], 1)

    def test_exact_inventory(self):
        names = replay.inventory(MANIFEST, 'acceptance')
        rows = [dict(case=n,core=c,status='passed') for n in names for c in (0,1)]
        self.assertFalse(replay.complete(rows,names))
        for row in rows:
            if row['case'] == 'attract-start':
                row['without_a'] = 'passed'
        self.assertTrue(replay.complete(rows,names))
        for broken in [rows[:-1], rows + rows[-1:], rows[:-1]+rows[:1],
                       rows[:-1]+[dict(rows[-1],status='failed')]]:
            self.assertFalse(replay.complete(broken,names))
        with self.assertRaises(ValueError):
            replay.inventory(dict(MANIFEST, cores=[0,0]),'acceptance')

    def test_recipes(self):
        title = Game('supermarioland')
        self.assertEqual(set(c['clip'] for c in title.clips()), {'boot','title','attract'})
        self.assertEqual(title.session('idle')['kind'], 'controller')
        game = Game('supermarioland', recipes=PACK/'footage/opening')
        case = MANIFEST['cases']['opening-jump']
        self.assertEqual(game.masks(game.session('jump')),
                         [advance_mask(case['buttons'], f) for f in range(1,case['after_entry']+1)])
        self.assertEqual(game.layout.window[:2], (0,48))
        self.assertEqual(title.layout.window[:2], (48,48))

    def test_interrupt_and_negative_control(self):
        case = MANIFEST['cases']['attract-start']
        images = {k: [bytes(w*h)]*case['frames'] for k, (_, _, w, h, _, _) in boxes(case).items()}
        for i in [*range(99,739), *range(825,900)]:
            images['title'][i] = bytes([1])*128
        for i in [*range(754,819), *range(915,980)]:
            images['level'][i] = bytes([2])*192
        images['air'][957] = bytes([3])*512
        rows = [(f,advance_mask(case['buttons'],f),0,0) for f in range(1,981)]
        sample = Capture(rows,images,1)
        self.assertEqual(len(challenge(case, sample, sample)), 4)
        no_a = dict(case, buttons=case['buttons'][:-1])
        rows = [(f,advance_mask(no_a['buttons'],f),0,0) for f in range(1,981)]
        neutral = Capture(rows, dict(images, air=[bytes(512)]*980), 1)
        check_no_jump(no_a, neutral, neutral)
        with self.assertRaisesRegex(Difference, 'restart-jump'):
            check_no_jump(no_a, neutral, Capture(rows,images,1))
