"""Check a recorded session: NES audio, identical input and events, and picture differences.

Audio and input checks must pass. Picture differences are reported, not
failed: a port may legitimately differ, and the report shows where.
"""
import wave
from pathlib import Path

from footage import anchors as screen_anchors
from footage.files import SetupError, code_sha256, digest, dump, load, sha256
from footage.media import GB_GREYS, NES_FPS, RATE, gb_shades, nes_frames, write_png
from footage.project import cut_frames, parse_tape, tape_mask

MARKER_SILENCE = 16       # frames of silence before a sound counts as a timing marker
POWER_ON_SETTLING = 16    # frames of WAV output allowed for FCEUX to settle at power-on
LOUD = 400                # |2 x sample| above this is sound
# FCEUX's WAV writer, started before frame 1 by the capture script, begins this
# many frames after power-on; the first sound must land there to within the tolerance.
WAV_START_FRAMES = 0.92
WAV_START_TOLERANCE = 0.5
OTHER = 8                 # a known NES colour that is none of the four game shades
UNMAPPED = 9              # a colour never sampled during capture
TAKE_FILES = {'nes': ('frames.gd.zst', 'audio.wav', 'apu.csv', 'palette.json'), 'gb': ('shades', 'audio.wav')}
SHIFT_SEARCH = 12         # frames searched for a matching Game Boy picture


def nes_audio(take, frames, *, allow_silent=False):
    """Check sound onsets against the APU, or verify quiet output if the session allows it."""
    import numpy as np
    with wave.open(str(take / 'audio.wav')) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise SetupError(f'{take / "audio.wav"}: expected 48 kHz 16-bit mono')
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').astype(np.int32)
    activity = np.loadtxt(take / 'apu.csv', delimiter=',', ndmin=2)
    active = np.any(activity[:, 1:] > 0, axis=1)
    duration_frames = len(pcm) / RATE * NES_FPS
    clipped = int(np.count_nonzero(np.abs(pcm) >= 32767))
    intact = not clipped and abs(duration_frames - (frames + 1)) < .1
    if not active.any():
        if not allow_silent:
            return {'passed': False, 'error': 'the sound hardware never sounded', 'video_frames': frames}
        if (activity.shape != (frames, 5) or not np.array_equal(activity[:, 0], np.arange(1, frames + 1))
                or np.any(activity[:, 1:] != 0)):
            return {'passed': False, 'error': 'expected four zero APU volumes for every frame', 'video_frames': frames}
        skip = round(POWER_ON_SETTLING * RATE / NES_FPS)
        if skip >= len(pcm):
            skip = 0  # Never exempt the entire WAV.
        peak = int(np.max(np.abs(pcm[skip:]), initial=0))
        return {
            'passed': intact and 2 * peak <= LOUD, 'silent_session': True,
            'startup_skip_frames': POWER_ON_SETTLING if skip else 0, 'max_abs_after_startup': peak,
            'peak_limit': LOUD / 2,
            'clipped_samples': clipped, 'audio_frames': duration_frames, 'video_frames': frames,
            'wav_start_frames': WAV_START_FRAMES,
            'limits': 'No sound onset to measure synchronization. Cuts assume the nominal FCEUX WAV start.'}
    loud = np.flatnonzero(2 * np.abs(pcm) > LOUD)
    onsets = loud[np.r_[True, np.diff(loud) > RATE * .2]] / RATE if len(loud) else np.array([])
    calibration = int(activity[np.argmax(active), 0])   # first frame with any channel sounding
    # Look for the first sound from two frames before it is due; earlier signal
    # (such as a power-on click) cannot be the first sound.
    due = (calibration - 1 - WAV_START_FRAMES) / NES_FPS
    later = [float(t) for t in onsets if t >= due - 2 / NES_FPS]
    if not later:
        return {'passed': False, 'error': 'the WAV is silent where the first sound is due', 'video_frames': frames}
    first_onset = later[0]
    wav_start = (calibration - 1) - first_onset * NES_FPS
    to_frame = lambda t: calibration + (t - first_onset) * NES_FPS  # noqa: E731
    # Timing markers: sounds after a silence long enough to show in the WAV too.
    events, silent = [], 0
    for i, v in enumerate(active):
        if v:
            if silent >= MARKER_SILENCE and i > calibration + 17:
                events.append(i + 1)
            silent = 0
        else:
            silent += 1
    markers = []
    for press in events:
        expected = next(int(activity[i, 0]) for i in range(press - 1, min(press + 8, len(active))) if active[i])
        near = [float(t) for t in onsets if abs(to_frame(t) - expected) < 8]
        found = min(near, key=lambda t: abs(to_frame(t) - expected)) if near else None
        markers.append({'hardware_onset_frame': expected,
                        'recorded_onset_frame': round(to_frame(found), 4) if found else None,
                        'drift_frames': round(to_frame(found) - expected, 4) if found else None})
    zeros = pcm == 0
    edges = np.diff(np.r_[False, zeros, False].astype(np.int8))
    dropouts, last = [], int(activity[-1, 0])
    for begin, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if end - begin < RATE * .020:
            continue
        left = max(calibration + 1, int(np.ceil(to_frame(begin / RATE))))
        right = min(last - 1, int(np.floor(to_frame(end / RATE))))
        if right > left and np.any(active[left - 1:right - 1] & active[left:right]):
            dropouts.append({'from_frame': round(to_frame(begin / RATE), 3), 'to_frame': round(to_frame(end / RATE), 3)})
    unexpected, silence = [], 0
    for i, is_active in enumerate(active):
        silence = 0 if is_active else silence + 1
        f = i + 1
        if f < calibration + 17 or silence < 15 or np.any(active[i + 1:i + 3]):
            continue
        begin = round((first_onset + (f - calibration) / NES_FPS) * RATE)
        end = round(begin + RATE / NES_FPS)
        if begin >= 0 and end <= len(pcm) and np.max(2 * np.abs(pcm[begin:end])) > LOUD:
            unexpected.append(f)
    result = {
        'calibration_frame': calibration, 'first_onset_seconds': first_onset,
        'wav_start_frames': round(wav_start, 4), 'markers': markers,
        'dropouts': dropouts, 'unexpected_signal_in_silent_frames': unexpected,
        'clipped_samples': clipped,
        'audio_frames': duration_frames, 'video_frames': frames,
        'limits': 'No retiming. Markers must drift by at most one frame. Listening is still required.'}
    result['passed'] = bool(abs(wav_start - WAV_START_FRAMES) <= WAV_START_TOLERANCE
                            and all(m['drift_frames'] is not None and abs(m['drift_frames']) <= 1 for m in markers)
                            and not dropouts and not unexpected and intact)
    return result


def verify_take(take, capture, machine):
    """The take's media files must be the ones its capture record lists."""
    recorded = capture.get('files_sha256') or {}
    for name in TAKE_FILES[machine]:
        if name not in recorded:
            raise SetupError(f'{take / "capture.json"}: files_sha256 does not list {name}')
        if not (take / name).exists() or sha256(take / name) != recorded[name]:
            raise SetupError(f'{take / name} changed since capture; record the take again')


def required_frames(s, anchors):
    """How many frames a take of this session must hold."""
    if s['kind'] == 'controller':
        return s['frames']
    return anchors['gameplay_start'] + s['frames_after_start']


def expected_input(game, s, anchors, frames):
    """The controller mask the recipe asks for on every frame from 1 to frames."""
    items = parse_tape(s.get('menu_tape', ''))
    masks = game.masks(s) if s['kind'] == 'gameplay' else []
    start = anchors.get('gameplay_start')
    return [masks[f - start - 1] if start is not None and f > start else tape_mask(items, anchors, f)
            for f in range(1, frames + 1)]


def events_from_start(series, start):
    """Per-frame counts from the gameplay start to the end of the take."""
    return series[start - 1:]


def inputs(game, s, nes, gb):
    """Both machines recorded the whole session, applied its input and agree on every compared event."""
    result = {}
    for machine, capture in (('nes', nes), ('gb', gb)):
        frames = required_frames(s, capture['anchors'])
        result[f'{machine}_frames_match_recipe'] = capture['frames'] == frames
        result[f'{machine}_input_matches_recipe'] = capture['input'] == expected_input(game, s, capture['anchors'], frames)
    if s['kind'] == 'gameplay':
        events = {}
        for name, rule in game.config.get('compare', {}).items():
            a = events_from_start(nes['events'][name], nes['anchors']['gameplay_start'])
            b = events_from_start(gb['events'][name], gb['anchors']['gameplay_start'])
            if rule == 'all':
                events[name] = {'rule': rule, 'match': a == b}
            else:
                end = max([0] + [i for i in range(1, len(b)) if b[i] != b[i - 1]])
                complete = len(a) > end and len(b) > end
                events[name] = {'rule': rule, 'match': complete and a[:end + 1] == b[:end + 1],
                                'compared_frames': end + 1,
                                'after_original_stopped': {'nes': a[-1] - a[end], 'gb': b[-1] - b[end]}
                                if complete else None}
        result['events'] = events
    if nes.get('notes') or gb.get('notes'):
        # Facts the recipes' extensions report, such as a prepared state being applied.
        result['notes_match'] = nes.get('notes', {}) == gb.get('notes', {})
        result['notes'] = {'nes': nes.get('notes', {}), 'gb': gb.get('notes', {})}
    result['passed'] = all(v for k, v in result.items() if isinstance(v, bool)) and \
        all(e['match'] for e in result.get('events', {}).values())
    return result


class ShadeMap:
    """NES RGB pixels to game shades, from the palette learned during capture and the pack's colours.

    A colour the capture never sampled is UNMAPPED. Where the Game Boy shows a
    shade whose NES colour was never sampled, it may be that shade, so the
    pixel is reported rather than counted as a difference. Against a shade
    whose colour is known, an unsampled colour is a difference.
    """

    def __init__(self, palette, nes_colors):
        import numpy as np
        index_rgb = {int(k): tuple(v) for k, v in palette['index_rgb'].items()}
        known = {i: index_rgb.get(c) for i, c in enumerate(nes_colors)}
        rgbs = [rgb for rgb in known.values() if rgb is not None]
        if len(set(rgbs)) != len(rgbs):
            raise SetupError('two game shades share one RGB colour in this FCEUX palette')
        self.missing = [i for i, rgb in known.items() if rgb is None]
        key = lambda c: (c[0] << 16) | (c[1] << 8) | c[2]  # noqa: E731
        self.shades = [(key(rgb), i) for i, rgb in known.items() if rgb is not None]
        self.seen = np.array(sorted({key(rgb) for rgb in index_rgb.values()}), np.int32)

    def __call__(self, rgb):
        import numpy as np
        key = (rgb[..., 0].astype(np.int32) << 16) | (rgb[..., 1].astype(np.int32) << 8) | rgb[..., 2]
        out = np.where(np.isin(key, self.seen), OTHER, UNMAPPED).astype(np.uint8)
        for k, v in self.shades:
            out[key == k] = v
        return out


def differing_pixels(nes, gb, missing):
    """Pixels that differ, except unsampled NES colours where the Game Boy shows a shade never sampled."""
    import numpy as np
    if not missing:
        return int((nes != gb).sum())
    unknown = (nes == UNMAPPED) & np.isin(gb, missing)
    return int(((nes != gb) & ~unknown).sum())


def runs(frames):
    out = []
    for i in frames:
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def pictures(game, s, nes_take, gb_take, nes, gb, anchors, shade):
    """Compare each clip's frames at equal clip positions, as game shades; report differences."""
    import numpy as np
    gb_pics = gb_shades(gb_take / 'shades')
    rows, cols = game.lcd
    results, samples = {}, []
    for c in game.session_clips(s['name']):
        nes_cut, gb_cut = cut_frames(c, 'nes', anchors['nes']), cut_frames(c, 'gb', anchors['gb'])
        for machine, (first, last), count in (('NES', nes_cut, nes['frames']), ('Game Boy', gb_cut, len(gb_pics))):
            if not 1 <= first <= last <= count:
                raise SetupError(f"{c['clip']}: cut {first}-{last} lies outside the {machine} take (1-{count})")
        paired = min(nes_cut[1] - nes_cut[0], gb_cut[1] - gb_cut[0]) + 1
        nes_pics = {f: shade(rgb[rows, cols]) for f, rgb in nes_frames(nes_take / 'frames.gd.zst', nes_cut[0],
                                                                         nes_cut[0] + paired - 1)}
        differ, shift, other, unmapped = [], {}, [], []
        for i in range(paired):
            nf, gf = nes_cut[0] + i, gb_cut[0] + i
            if (nes_pics[nf] == UNMAPPED).any():
                unmapped.append(i)
            if not differing_pixels(nes_pics[nf], gb_pics[gf - 1], shade.missing):
                continue
            differ.append(i)
            best = None
            for k in range(-SHIFT_SEARCH, SHIFT_SEARCH + 1):
                if 1 <= gf + k <= len(gb_pics):
                    wrong = differing_pixels(nes_pics[nf], gb_pics[gf + k - 1], shade.missing)
                    if best is None or wrong < best[1] or (wrong == best[1] and abs(k) < abs(best[0])):
                        best = (k, wrong)
            if best[1] == 0:
                shift.setdefault(best[0], []).append(i)
            else:
                other.append({'clip_frame': i, 'pixels': best[1],
                              'nes_shades': sorted(np.unique(nes_pics[nf]).tolist()),
                              'gb_shades': sorted(np.unique(gb_pics[gf - 1]).tolist())})
        results[c['clip']] = {
            'nes_frames': list(nes_cut), 'gb_frames': list(gb_cut), 'paired_frames': paired,
            'unpaired_frames': {'nes': nes_cut[1] - nes_cut[0] + 1 - paired, 'gb': gb_cut[1] - gb_cut[0] + 1 - paired},
            'differing_frames': len(differ), 'differing_runs': runs(differ),
            'matches_gb_frames_later': {str(k): runs(v) for k, v in sorted(shift.items())},
            'unexplained': other[:200],
            'pixels_in_no_game_shade': int(sum(int((p == OTHER).sum()) for p in nes_pics.values())),
            'pixels_in_unsampled_colours': int(sum(int((p == UNMAPPED).sum()) for p in nes_pics.values())),
            'frames_with_unsampled_colours': runs(unmapped)}
        samples += [(nes_cut[0] + i, gb_cut[0] + i) for i in np.linspace(0, paired - 1, 3).astype(int)]
    if shade.missing:
        for r in results.values():
            r['shades_never_seen_on_nes'] = shade.missing
    return results, samples


def sheet(game, path, samples, nes_take, gb_take):
    """Sample frames, Game Boy left and NES game area right, one pair per row (no text)."""
    import numpy as np
    if not samples:
        return
    greys = np.array(GB_GREYS, np.uint8)
    gb_pics = gb_shades(gb_take / 'shades')
    rows, cols = game.lcd
    wanted = {nf for nf, _ in samples}
    nes_pics = {f: rgb[rows, cols].copy() for f, rgb in nes_frames(nes_take / 'frames.gd.zst', min(wanted), max(wanted))
                if f in wanted}
    gap = np.full((144, 8, 3), 24, np.uint8)
    write_png(path, np.concatenate([np.concatenate([greys[gb_pics[gf - 1]], gap, nes_pics[nf]], axis=1)
                                    for nf, gf in samples], axis=0))


def fingerprint(game, name):
    """Everything a session's check depends on: both takes, its recipe, its clips' cuts and this code."""
    s = game.session(name)
    captures = {}
    for machine in ('nes', 'gb'):
        path = game.take_dir(name, machine) / 'capture.json'
        if not path.exists():
            raise SetupError(f'{name} has no {machine.upper()} take; record it first')
        captures[machine] = sha256(path)
    here = Path(__file__).parent
    return {**captures, 'recipe': game.recipe_sha256(s), 'cuts': digest([[c['clip'], c['cut']] for c in game.session_clips(name)]),
            'config': digest(game.config), 'viewport': list(game.viewport),
            'code': code_sha256(here / 'checks.py', here / 'anchors.py', here / 'project.py', here / 'media.py')}


def check(game, name, redo=False):
    s = game.session(name)
    nes_take, gb_take = game.take_dir(name, 'nes'), game.take_dir(name, 'gb')
    out = nes_take.parent / 'check.json'
    inputs_now = fingerprint(game, name)
    if out.exists() and not redo and load(out).get('fingerprint') == inputs_now:
        result = load(out)
        print(name, 'already checked:', 'passed' if result['passed'] else 'FAILED', flush=True)
        return result['passed']
    nes, gb = load(nes_take / 'capture.json'), load(gb_take / 'capture.json')
    for machine, take, capture in (('nes', nes_take, nes), ('gb', gb_take, gb)):
        if capture.get('status') != 'recorded':
            raise SetupError(f'{name}: the {machine.upper()} take is {capture.get("status")}; record it again')
        verify_take(take, capture, machine)
    result = {'session': name, 'fingerprint': inputs_now,
              'deliverable': bool(nes.get('deliverable', True) and gb.get('deliverable', True)
                                  and not s.get('unavailable')),
              'audio': nes_audio(nes_take, nes['frames'], allow_silent=s.get('allow_silent', False)),
              'inputs': inputs(game, s, nes, gb)}
    shade = ShadeMap(load(nes_take / 'palette.json'), game.nes_colors)
    result['anchors'] = screen_anchors.resolve(game, s, nes_take, gb_take, nes, gb, shade)
    if 'gameplay_start' in nes['anchors']:
        result['gameplay_start'] = {'nes': nes['anchors']['gameplay_start'], 'gb': gb['anchors']['gameplay_start']}
    result['pictures'], samples = pictures(game, s, nes_take, gb_take, nes, gb, result['anchors'], shade)
    sheet(game, nes_take.parent / 'check-sheet.png', samples, nes_take, gb_take)
    result['passed'] = result['audio']['passed'] and result['inputs']['passed']
    dump(out, result)
    summary = ', '.join(f'{c} {p["differing_frames"]}/{p["paired_frames"]}' for c, p in result['pictures'].items())
    print(name, 'checked:', 'passed' if result['passed'] else 'FAILED', '| differing frames:', summary, flush=True)
    return result['passed']
