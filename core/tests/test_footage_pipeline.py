"""The footage steps after capture, end to end on small synthetic takes.

Needs NumPy, ffmpeg, ffprobe and zstd; skipped otherwise.
"""
import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

from footage.files import SetupError, dump, load, sha256
from footage.media import GB_FPS, NES_FPS, RATE
from footage.project import Game

TOOLS = all(shutil.which(t) for t in ('ffmpeg', 'ffprobe', 'zstd'))
NES_RGB = {57: (227, 255, 162), 39: (255, 154, 56), 28: (0, 130, 138), 15: (0, 0, 0), 0: (84, 84, 84)}
CONFIG = {'schema': 1, 'interface': 'demo-replay/0', 'nes_colors': [57, 39, 28, 15],
          'events': {'choice': {'nes': 'replace_a', 'values': 'choices'}, 'update': {'nes': 'count'}},
          'gameplay_start': {'event': 'update', 'occurrence': 1, 'plus': 6},
          'compare': {'choice': 'all', 'update': 'until_original_stops'}}
AFTER = 20                     # frames recorded from gameplay start
START = {'nes': 18, 'gb': 20}  # each machine reaches gameplay start on its own frame
CALIBRATION = 10               # first NES frame with sound


def picture(logical):
    y, x = np.mgrid[0:144, 0:160]
    return (((x + 2 * y) // 16 + logical) % 4).astype(np.uint8)


def tone(n, channels, offset):
    t = (np.arange(n) + offset) / RATE
    wave_ = 0.2 * (np.sin(2 * np.pi * 220 * t) + np.sin(2 * np.pi * 331 * t) + np.sin(2 * np.pi * 517 * t))
    return np.repeat((wave_ * 32767 / 3 * 2).astype('<i2')[:, None], channels, axis=1)


def write_wav(path, samples):
    with wave.open(str(path), 'wb') as w:
        w.setparams((samples.shape[1], 2, RATE, 0, 'NONE', 'not compressed'))
        w.writeframes(samples.tobytes())


def counts(frames, start, stop=None):
    """Cumulative per-frame counts: one per frame from six frames before gameplay start, until stop."""
    out, n = [], 0
    for f in range(1, frames + 1):
        if f >= start - 6 and (stop is None or f <= stop):
            n += 1
        out.append(n)
    return out


def seal(take, capture):
    """Record the take's media hashes in its capture record, as capture does."""
    names = ('frames.gd.zst', 'audio.wav', 'apu.csv', 'palette.json') if (take / 'apu.csv').exists() else ('shades', 'audio.wav')
    capture['files_sha256'] = {n: sha256(take / n) for n in names}
    dump(take / 'capture.json', capture)


def build(root):
    (root / 'recipes/sessions').mkdir(parents=True)
    (root / 'pack.json').write_text(json.dumps({'id': 'demo', 'viewport': {'x': 48, 'y': 32, 'width': 160, 'height': 144}}))
    (root / 'recipes/footage.json').write_text(json.dumps(CONFIG))
    (root / 'recipes/sessions/play.json').write_text(json.dumps(
        {'name': 'play', 'kind': 'gameplay', 'menu_tape': '3:S', 'frames_after_start': AFTER,
         'choices': [1, 2], 'masks': 'play.masks'}))
    (root / 'recipes/sessions/play.masks').write_text('\n'.join(str(i % 3 * 8) for i in range(AFTER)) + '\n')
    (root / 'recipes/clips.json').write_text(json.dumps([
        {'clip': 'opening', 'title': 'Opening', 'setup': 'none', 'session': 'play',
         'cut': {'nes': {'from': ['power_on', 1], 'to': ['gameplay_start', 4]},
                 'gb': {'from': ['power_on', 1], 'to': ['gameplay_start', 4]}}},
        {'clip': 'game', 'title': 'Game', 'setup': 'chosen pieces', 'session': 'play',
         'cut': {'from': ['gameplay_start', 0], 'to': ['gameplay_start', 12]}}]))
    game = Game('demo', root / 'recipes', root / 'out', pack=root / 'pack.json')
    from footage.checks import expected_input
    s = game.session('play')
    for machine in ('nes', 'gb'):
        start, d = START[machine], game.take_dir('play', machine)
        d.mkdir(parents=True)
        frames = start + AFTER
        anchors = {'power_on': 0, 'gameplay_start': start}
        pics = [picture(f - start) for f in range(1, frames + 1)]
        capture = {'status': 'recorded', 'frames': frames, 'anchors': anchors,
                   'input': expected_input(game, s, anchors, frames),
                   'events': {'choice': counts(frames, start, start - 4),
                              'update': counts(frames, start, None if machine == 'nes' else start + 10)},
                   'provenance': {'synthetic': True}}
        if machine == 'gb':
            spans = [803 + i % 2 for i in range(frames)]
            spans[3] = 400   # a short LCD frame
            write_wav(d / 'audio.wav', tone(sum(spans), 2, 0))
            capture['samples_per_frame'] = spans
            np.concatenate(pics).tofile(d / 'shades')
        else:
            pics[START['nes'] + 5 - 1] = picture(6)   # one frame shows the next picture early
            gd = bytearray()
            for p in pics:
                rgb = np.zeros((240, 256, 4), np.uint8)
                rgb[..., 1:] = NES_RGB[0]
                rgb[32:176, 48:208, 1:] = np.array([NES_RGB[c] for c in CONFIG['nes_colors']], np.uint8)[p]
                gd += b'\xff\xfe\x01\x00\x00\xf0\x01\xff\xff\xff\xff' + rgb.tobytes()
            subprocess.run(['zstd', '-q', '-o', str(d / 'frames.gd.zst')], input=bytes(gd), check=True)
            total = round((frames + 1) * RATE / NES_FPS)
            onset = round(((CALIBRATION - 1) - 0.92) / NES_FPS * RATE)
            pcm = np.zeros((total, 1), '<i2')
            pcm[onset:] = tone(total - onset, 1, 0)
            write_wav(d / 'audio.wav', pcm)
            (d / 'apu.csv').write_text(''.join(f'{f},{0.5 if f >= CALIBRATION else 0},0,0,0\n'
                                               for f in range(1, frames + 1)))
            dump(d / 'palette.json', {'index_rgb': {str(k): list(v) for k, v in NES_RGB.items()}})
        seal(d, capture)
    return game


@unittest.skipUnless(np is not None and TOOLS, 'needs NumPy, ffmpeg, ffprobe and zstd')
class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.game = build(self.root)
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        self.dir.cleanup()

    def test_check_deliver_audit_pages_and_side_by_side(self):
        from footage import checks, deliver, library, side_by_side
        game = self.game
        self.assertTrue(checks.check(game, 'play'))
        result = load(game.output / 'takes/play/check.json')
        self.assertAlmostEqual(result['audio']['wav_start_frames'], 0.92, delta=0.05)
        game_clip = result['pictures']['game']
        self.assertEqual((game_clip['differing_frames'], game_clip['matches_gb_frames_later']), (1, {'1': [[5, 5]]}))
        self.assertEqual(result['pictures']['opening']['unpaired_frames'], {'nes': 0, 'gb': 2})
        self.assertEqual(result['inputs']['events']['update']['after_original_stopped'], {'nes': 10, 'gb': 0})
        for clip in ('opening', 'game'):
            deliver.deliver(game, clip)
        gb_clip = load(game.output / 'library-gb/opening/clip.json')
        self.assertEqual((gb_clip['frames'], gb_clip['fps']), (START['gb'] + 4, GB_FPS))
        nes_clip = load(game.output / 'library/opening/clip.json')
        self.assertGreater(nes_clip['leading_silence_samples'], 0)
        library.audit(game)
        library.pages(game)
        self.assertTrue((game.output / 'library/contact-1.png').stat().st_size > 0)
        self.assertIn('"name": "game"', (game.output / 'WATCH.html').read_text())
        side_by_side.make(game, 'game')
        report = load(game.output / 'side-by-side/game/side-by-side.json')
        self.assertEqual(set(report['versions']), {'nes', 'gb'})
        self.assertEqual(report['canvas'], [1920, 864])
        self.assertIsNone(report['inputs']['layout']['labels'])
        # Nothing is redone while inputs are unchanged.
        before = (game.output / 'library/game/clip.json').read_bytes()
        checks.check(game, 'play')
        deliver.deliver(game, 'game')
        self.assertEqual((game.output / 'library/game/clip.json').read_bytes(), before)

    def test_wide_video_keeps_the_extra_pixels_outside_the_comparison(self):
        from footage import checks, deliver, side_by_side
        panel = {'x': 0, 'y': 24, 'width': 256, 'height': 160}
        labels = {'gb': 'GAME BOY', 'nes': 'NES - WIDE'}
        layout = {'nes': panel, 'labels': labels}
        recipes = self.game.recipes
        session = load(recipes / 'sessions/play.json')
        session['anchors'] = {'scene': {'screen': {'gb_frame': START['gb'] + 5}, 'after': 'gameplay_start'}}
        dump(recipes / 'sessions/play.json', session)

        def configured(options):
            dump(recipes / 'footage.json', {**CONFIG, 'layout': options})
            return Game('demo', recipes, self.game.output, pack=self.root / 'pack.json')

        game = configured(layout)
        self.assertTrue(checks.check(game, 'play'))
        check_path = game.output / 'takes/play/check.json'
        result = load(check_path)
        self.assertEqual(result['anchors']['nes']['scene'], START['nes'] + 1)
        self.assertEqual(result['pictures']['game']['differing_frames'], 1)
        self.assertEqual(result['pictures']['game']['pixels_in_no_game_shade'], 0)
        deliver.deliver(game, 'game')
        side_by_side.make(game, 'game')
        out = game.output / 'side-by-side/game'
        report = load(out / 'side-by-side.json')
        self.assertEqual(report['canvas'], [2496, 1032])
        self.assertEqual(report['inputs']['layout'],
                         {'nes': [0, 24, 256, 160], 'gb_window': [48, 32, 160, 144], 'labels': labels})
        for version in report['versions'].values():
            self.assertTrue(version['verification']['master_pictures_equal_sources'])
            self.assertTrue(version['verification']['master_audio_identical_to_wav'])
            master = out / version['outputs']['master']['path']
            size = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                            '-show_entries', 'stream=width,height', '-of', 'csv=p=0', master])
            self.assertEqual(size.strip(), b'2496,1032')
        # Shift only the comparison window. The extra grey column now prevents
        # a match, even though the wide presentation crop did not change.
        shifted = configured({**layout, 'gb_window': {'x': 47, 'y': 32}})
        with self.assertRaisesRegex(SetupError, 'check it again'):
            deliver.deliver(shifted, 'game')
        with self.assertRaisesRegex(SetupError, 'scene'):
            checks.check(shifted, 'play')

    def test_changed_cut_makes_the_check_and_delivery_out_of_date(self):
        from footage import checks, deliver, library
        game = self.game
        checks.check(game, 'play')
        for clip in ('opening', 'game'):
            deliver.deliver(game, clip)
        clips = json.loads((game.recipes / 'clips.json').read_text())
        clips[1]['cut']['to'] = ['gameplay_start', 8]
        (game.recipes / 'clips.json').write_text(json.dumps(clips))
        with self.assertRaises(SetupError):
            library.audit(game)
        with self.assertRaises(SetupError):
            deliver.deliver(game, 'game')
        checks.check(game, 'play')
        deliver.deliver(game, 'game')
        self.assertEqual(load(game.output / 'library/game/clip.json')['frames'], 9)

    def test_failures_are_reported_not_delivered(self):
        from footage import checks, deliver
        game = self.game
        nes, gb = game.take_dir('play', 'nes'), game.take_dir('play', 'gb')
        capture = load(nes / 'capture.json')
        capture['input'][-1] ^= 1
        dump(nes / 'capture.json', capture)
        self.assertFalse(checks.check(game, 'play'))
        with self.assertRaises(SetupError):
            deliver.deliver(game, 'game')
        capture['input'][-1] ^= 1
        dump(nes / 'capture.json', capture)
        for take in (gb, nes):   # either machine's take can be marked not deliverable
            with self.subTest(take=take.name):
                marked = load(take / 'capture.json')
                marked['deliverable'] = False
                dump(take / 'capture.json', marked)
                self.assertTrue(checks.check(game, 'play'))
                with self.assertRaises(SetupError):
                    deliver.deliver(game, 'game')
                del marked['deliverable']
                dump(take / 'capture.json', marked)

    def test_a_take_must_cover_the_whole_session(self):
        from footage import checks
        gb = self.game.take_dir('play', 'gb')
        capture = load(gb / 'capture.json')
        capture['frames'] -= 1
        capture['input'].pop()
        dump(gb / 'capture.json', capture)
        self.assertFalse(checks.check(self.game, 'play'))
        result = load(self.game.output / 'takes/play/check.json')['inputs']
        self.assertFalse(result['gb_frames_match_recipe'])

    def test_short_event_series_fail_without_crashing(self):
        from footage import checks
        game = self.game
        nes, gb = (load(game.take_dir('play', m) / 'capture.json') for m in ('nes', 'gb'))
        nes['events']['update'] = nes['events']['update'][:START['nes'] + 3]
        result = checks.inputs(game, game.session('play'), nes, gb)
        self.assertFalse(result['events']['update']['match'])
        self.assertIsNone(result['events']['update']['after_original_stopped'])

    def test_rerecorded_take_is_checked_and_delivered_again(self):
        from footage import checks, deliver, library
        game = self.game
        checks.check(game, 'play')
        deliver.deliver(game, 'game')
        old = (game.output / 'library/game/game.wav').read_bytes()
        nes = game.take_dir('play', 'nes')
        with wave.open(str(nes / 'audio.wav')) as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), '<i2')
        write_wav(nes / 'audio.wav', (pcm // 2)[:, None])   # a quieter re-recording
        with self.assertRaises(SetupError):                  # media changed behind the capture record
            checks.check(game, 'play', redo=True)
        with self.assertRaises(SetupError):
            library.audit(game)
        seal(nes, load(nes / 'capture.json'))                 # what capture writes for a new take
        self.assertTrue(checks.check(game, 'play'))
        deliver.deliver(game, 'game')
        self.assertNotEqual((game.output / 'library/game/game.wav').read_bytes(), old)
        deliver.deliver(game, 'opening')
        library.audit(game)

    def test_viewport_change_makes_the_check_out_of_date(self):
        from footage import checks, deliver
        checks.check(self.game, 'play')
        self.game.viewport = (40, 32, 160, 144)
        with self.assertRaises(SetupError):
            deliver.deliver(self.game, 'game')

    def test_unsampled_colours_are_reported_not_counted_as_differences(self):
        from footage import checks
        nes = self.game.take_dir('play', 'nes')
        dump(nes / 'palette.json', {'index_rgb': {str(k): list(v) for k, v in NES_RGB.items() if k != 28}})
        seal(nes, load(nes / 'capture.json'))
        checks.check(self.game, 'play')
        result = load(self.game.output / 'takes/play/check.json')['pictures']['game']
        self.assertEqual(result['differing_frames'], 1)
        self.assertGreater(result['pixels_in_unsampled_colours'], 0)
        self.assertEqual(result['shades_never_seen_on_nes'], [2])

    def test_an_unsampled_colour_over_a_known_shade_is_a_difference(self):
        from footage import checks
        nes = self.game.take_dir('play', 'nes')
        frames = subprocess.run(['zstd', '-qdc', str(nes / 'frames.gd.zst')], capture_output=True, check=True).stdout
        size = 11 + 256 * 240 * 4
        frame = bytearray(frames[(START['nes'] + 1) * size:(START['nes'] + 2) * size])
        for y in range(32, 176):
            for x in range(48, 208):
                frame[11 + (y * 256 + x) * 4:11 + (y * 256 + x + 1) * 4] = b'\x00\xff\x00\xff'   # magenta
        frames = frames[:(START['nes'] + 1) * size] + bytes(frame) + frames[(START['nes'] + 2) * size:]
        subprocess.run(['zstd', '-q', '-f', '-o', str(nes / 'frames.gd.zst')], input=frames, check=True)
        seal(nes, load(nes / 'capture.json'))
        checks.check(self.game, 'play')
        result = load(self.game.output / 'takes/play/check.json')['pictures']['game']
        self.assertEqual(result['differing_frames'], 2)
        self.assertEqual(result['pixels_in_unsampled_colours'], 160 * 144)

    def test_quiet_take_needs_opt_in_and_uses_nominal_cut_timing(self):
        from footage import checks, deliver, library, side_by_side
        game = self.game
        take = game.take_dir('play', 'nes')
        capture = load(take / 'capture.json')
        frames = capture['frames']
        (take / 'apu.csv').write_text(''.join(f'{f},0,0,0,0\n' for f in range(1, frames + 1)))
        pcm = np.zeros((round((frames + 1) * RATE / NES_FPS), 1), '<i2')
        pcm[:1000, 0] = np.arange(1000, 0, -1)
        write_wav(take / 'audio.wav', pcm)
        seal(take, capture)
        clips = game.clips()
        clips[0]['cut']['gb']['from'] = ['power_on', 5]  # Start the other clock after its short LCD frame.
        dump(game.recipes / 'clips.json', clips)
        self.assertFalse(checks.check(game, 'play'))
        path = game.recipes / 'sessions/play.json'
        dump(path, {**load(path), 'allow_silent': True})
        self.assertTrue(checks.check(game, 'play'))
        audio = load(take.parent / 'check.json')['audio']
        self.assertTrue(audio['silent_session'])
        self.assertNotIn('first_onset_seconds', audio)
        self.assertEqual(audio['wav_start_frames'], 0.92)
        for label, first in (('opening', 1), ('game', START['nes'])):
            deliver.deliver(game, label)
            clip = load(game.output / 'library' / label / 'clip.json')
            start = round((first - 1 - 0.92) * RATE / NES_FPS)
            self.assertEqual(clip['audio_start_sample'], start)
            self.assertEqual(clip['quiet_audio']['from_sample'], max(0, round(16 * RATE / NES_FPS) - start))
        library.audit(game)
        side_by_side.make(game, 'opening')
        versions = load(game.output / 'side-by-side/opening/side-by-side.json')['versions']
        self.assertIn('mp4_peak_after_settling', versions['nes']['verification'])
        self.assertNotIn('mp4_audio_best_shifted_error', versions['nes']['verification'])
        self.assertIn('mp4_audio_best_shifted_error', versions['gb']['verification'])
        dump(path, {**load(path), 'allow_silent': False})
        with self.assertRaisesRegex(SetupError, 'changed since'):
            deliver.deliver(game, 'opening')
        self.assertFalse(checks.check(game, 'play'))

    def test_active_apu_always_uses_onset_checks(self):
        from footage import checks
        take = self.game.take_dir('play', 'nes')
        frames = load(take / 'capture.json')['frames']
        strict = checks.nes_audio(take, frames)
        self.assertTrue(strict['passed'])
        self.assertEqual(checks.nes_audio(take, frames, allow_silent=True), strict)
        with wave.open(str(take / 'audio.wav')) as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), '<i2')
        for name, changed in (('late', np.r_[np.zeros(1600, '<i2'), pcm[:-1600]]), ('silent', np.zeros_like(pcm))):
            with self.subTest(name=name):
                write_wav(take / 'audio.wav', changed[:, None])
                strict = checks.nes_audio(take, frames)
                self.assertFalse(strict['passed'])
                self.assertEqual(checks.nes_audio(take, frames, allow_silent=True), strict)

    def test_screen_anchor_finds_the_first_matching_frame_on_each_machine(self):
        from footage import checks, deliver
        game = self.game
        path = game.recipes / 'sessions/play.json'
        session = json.loads(path.read_text())
        # Pictures repeat every four frames, so Game Boy frame 25 (picture 5) first
        # reappears one frame after gameplay start on each machine.
        session['anchors'] = {'scene': {'screen': {'gb_frame': START['gb'] + 5}, 'after': 'gameplay_start'}}
        path.write_text(json.dumps(session))
        clips = json.loads((game.recipes / 'clips.json').read_text())
        clips.append({'clip': 'scene', 'title': 'Scene', 'setup': 'none', 'session': 'play',
                      'cut': {'from': ['scene', 0], 'to': ['scene', 3]}})
        (game.recipes / 'clips.json').write_text(json.dumps(clips))
        self.assertTrue(checks.check(game, 'play'))
        result = load(game.output / 'takes/play/check.json')
        self.assertEqual((result['anchors']['nes']['scene'], result['anchors']['gb']['scene']),
                         (START['nes'] + 1, START['gb'] + 1))
        self.assertEqual(result['pictures']['scene']['differing_frames'], 0)
        deliver.deliver(game, 'scene')
        self.assertEqual(load(game.output / 'library-gb/scene/clip.json')['first_frame'], START['gb'] + 1)

    def test_pixel_comparison_raises_no_deprecation_warnings(self):
        import warnings
        from footage.checks import UNMAPPED, differing_pixels
        a, b = np.zeros((2, 2), np.uint8), np.array([[0, 1], [UNMAPPED, 3]], np.uint8)
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            self.assertEqual(differing_pixels(b, a, []), 3)
            self.assertEqual(differing_pixels(b, a, [0]), 2)   # the unsampled colour may be shade 0

    def test_marking_a_session_unavailable_stops_delivery_of_existing_takes(self):
        from footage import checks, deliver, library
        game = self.game
        checks.check(game, 'play')
        deliver.deliver(game, 'game')
        deliver.deliver(game, 'opening')
        path = game.recipes / 'sessions/play.json'
        session = json.loads(path.read_text())
        session['unavailable'] = 'now known to be wrong'
        path.write_text(json.dumps(session))
        checks.check(game, 'play')
        self.assertFalse(load(game.output / 'takes/play/check.json')['deliverable'])
        with self.assertRaises(SetupError):
            deliver.deliver(game, 'game', redo=True)
        with self.assertRaises(SetupError):
            library.audit(game)

    def test_cut_outside_a_take_is_an_error(self):
        from footage import checks
        clips = json.loads((self.game.recipes / 'clips.json').read_text())
        clips[1]['cut']['to'] = ['gameplay_start', 500]
        (self.game.recipes / 'clips.json').write_text(json.dumps(clips))
        with self.assertRaises(SetupError):
            checks.check(self.game, 'play')


@unittest.skipUnless(np is not None, 'needs NumPy')
class LayoutTests(unittest.TestCase):
    def test_off_centre_window_and_master_faults(self):
        from footage import side_by_side
        from footage.layout import Layout
        layout = Layout.read((8, 10, 240, 180), {'gb_window': {'x': 25, 'y': 43},
                                               'labels': {'gb': 'GB', 'nes': 'NES'}})
        gb = np.full((144, 160, 3), 90, np.uint8)
        nes = np.full((240, 256, 3), 30, np.uint8)
        nes[10:190, 8:248] = 100
        nes[43:187, 25:185] = gb
        nes[10, 8], nes[189, 247] = 40, 55
        image = layout.compose(gb, nes)
        self.assertEqual(image.shape, (192, 400, 3))
        np.testing.assert_array_equal(image[45:189, :160], gb)
        np.testing.assert_array_equal(image[12:, 160:], nes[10:190, 8:248])
        self.assertTrue(np.all(image[12:45, :160] == 24))
        self.assertTrue(np.all(image[189:, :160] == 24))
        self.assertEqual(np.count_nonzero(image[11, :, 0] == 90), 320)
        self.assertTrue(np.all(image[11, 177:337, 0] == 90))
        for label in (image[:11, :160], image[:11, 160:]):
            self.assertTrue(np.any(label == 244))
        frame = image.repeat(6, 0).repeat(6, 1)
        side_by_side.verify_frame(frame, gb, nes, layout, 'fixture')
        for y, x, value, reason in ((12, 160, 40, 'NES picture'), (191, 399, 55, 'NES picture'),
                                    (45, 0, 90, 'GB picture'), (189, 0, 24, 'GB padding'),
                                    (11, 177, 90, 'label 1'), (2, 75, 244, 'label 0')):
            self.assertEqual(frame[y * 6, x * 6, 0], value)
            broken = frame.copy()
            broken[y * 6, x * 6, 0] ^= 1
            with self.assertRaisesRegex(RuntimeError, reason):
                side_by_side.verify_frame(broken, gb, nes, layout, 'fixture')
        self.assertEqual(frame[-1, -1, 0], 55)
        frame[-1, -1, 0] ^= 1
        with self.assertRaisesRegex(RuntimeError, 'uniform'):
            side_by_side.verify_frame(frame, gb, nes, layout, 'fixture')

    def test_unlabelled_default_is_the_original_pair(self):
        from footage.layout import Layout
        layout = Layout.read((50, 48, 160, 144), {})
        gb = np.zeros((144, 160, 3), np.uint8)
        nes = np.arange(240 * 256 * 3, dtype=np.uint8).reshape(240, 256, 3)
        np.testing.assert_array_equal(layout.compose(gb, nes), np.concatenate([gb, nes[48:192, 50:210]], axis=1))


@unittest.skipUnless(np is not None, 'needs NumPy')
class QuietAudioTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.take = Path(directory.name)
        self.frames = 32
        self.pcm = np.zeros(round((self.frames + 1) * RATE / NES_FPS), '<i2')
        self.apu = self.take / 'apu.csv'
        self.apu.write_text(''.join(f'{f},0,0,0,0\n' for f in range(1, self.frames + 1)))

    def check_audio(self):
        from footage.checks import nes_audio
        write_wav(self.take / 'audio.wav', self.pcm[:, None])
        return nes_audio(self.take, self.frames, allow_silent=True)

    def test_signal_after_settling_fails(self):
        boundary = round(16 * RATE / NES_FPS)
        self.pcm[boundary - 1] = 300
        self.pcm[boundary] = 200
        self.assertTrue(self.check_audio()['passed'])
        self.pcm[boundary] = -201
        result = self.check_audio()
        self.assertEqual(result['max_abs_after_startup'], 201)
        self.assertFalse(result['passed'])

    def test_clipping_even_during_settling_fails(self):
        self.pcm[:2] = [32767, -32768]
        result = self.check_audio()
        self.assertEqual(result['clipped_samples'], 2)
        self.assertFalse(result['passed'])

    def test_bad_duration_fails(self):
        self.pcm = self.pcm[:-800]
        result = self.check_audio()
        self.assertAlmostEqual(result['audio_frames'], self.frames, delta=0.01)
        self.assertFalse(result['passed'])

    def test_incomplete_apu_log_cannot_establish_silence(self):
        self.apu.write_text('1,0,0,0,0\n')
        self.assertFalse(self.check_audio()['passed'])

    def test_quiet_aac_must_preserve_the_transient_and_stay_quiet_afterwards(self):
        from footage import deliver, side_by_side
        limits = deliver.nes_quiet_limits(self.check_audio(), round(16 * RATE / NES_FPS) - 100)
        ref = np.zeros(1000)
        ref[:100] = np.linspace(0.2, 0, 100)
        with self.assertRaisesRegex(RuntimeError, 'RMS error'):
            side_by_side.verify_quiet_audio('clip.mp4', ref, np.zeros_like(ref), limits)
        decoded = ref.copy()
        decoded[100] = 0.01
        with self.assertRaisesRegex(RuntimeError, 'after settling'):
            side_by_side.verify_quiet_audio('clip.mp4', ref, decoded, limits)

    def test_short_recording_does_not_exempt_the_entire_wav(self):
        self.frames = 1
        self.apu.write_text('1,0,0,0,0\n')
        self.pcm = self.pcm[:round(2 * RATE / NES_FPS)]
        self.assertTrue(self.check_audio()['passed'])
        self.pcm[-1] = 1000
        self.assertFalse(self.check_audio()['passed'])


if __name__ == '__main__':
    unittest.main()
