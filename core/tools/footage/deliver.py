"""Cut, encode and verify library clips from checked takes."""
import shutil
import sys
import wave
from array import array
from pathlib import Path

from footage import checks
from footage.files import SetupError, code_sha256, digest, dump, load, sha256
from footage.media import GB_FPS, GB_FRAME, GB_GREYS, GB_SIZE, NES_FPS, NES_SIZE, RATE, encode, nes_frames, \
    timestamp_filter
from footage.project import cut_frames

HERE = Path(__file__).parent
LIBRARY = {'nes': 'library', 'gb': 'library-gb'}


def check_results(check):
    """A check's results without its fingerprint: re-checking with equal results changes nothing downstream."""
    return digest({k: v for k, v in check.items() if k != 'fingerprint'})


def current_check(game, c):
    """The clip's session check, which must exist and be up to date with the takes, recipe and cuts."""
    path = game.take_dir(c['session'], 'nes').parent / 'check.json'
    if not path.exists():
        raise SetupError(f"{c['clip']}: session {c['session']} has not been checked")
    check = load(path)
    if check.get('fingerprint') != checks.fingerprint(game, c['session']):
        raise SetupError(f"{c['clip']}: session {c['session']} changed since it was checked; check it again")
    return check


def delivery_inputs(game, c, check):
    """Everything a delivered clip depends on: both takes, its check's results, its recipe entry and this code."""
    return {'takes': {m: check['fingerprint'][m] for m in ('nes', 'gb')}, 'check': check_results(check),
            'clip': digest(c),
            'code': code_sha256(HERE / 'deliver.py', HERE / 'media.py', HERE / 'project.py')}


def write_wav(source, start, samples, target):
    """Copy samples [start, start+samples); a negative start is padded with leading silence.

    Returns the number of clipped (full-scale) samples.
    """
    with wave.open(str(source)) as w:
        lead = max(0, -start)
        if lead > samples or start + samples > w.getnframes():
            raise RuntimeError(f'{source}: the clip needs audio outside the recording')
        w.setpos(max(0, start))
        data = bytes(lead * 2 * w.getnchannels()) + w.readframes(samples - lead)
        with wave.open(str(target), 'wb') as o:
            o.setparams((w.getnchannels(), 2, RATE, samples, 'NONE', 'not compressed'))
            o.writeframes(data)
    values = array('h', data)
    if sys.byteorder != 'little':
        values.byteswap()
    return sum(1 for v in values if v >= 32767 or v <= -32767)


def nes_start_sample(audio, first):
    """Locate the first frame in the WAV, using the nominal offset only for a silent take."""
    if audio.get('silent_session'):
        return round((first - 1 - audio['wav_start_frames']) * RATE / NES_FPS)
    return round((audio['first_onset_seconds'] + (first - audio['calibration_frame']) / NES_FPS) * RATE)


def nes_quiet_limits(audio, start):
    """Translate a quiet take's WAV limits to clip samples and normalized amplitude."""
    settled = round(audio['startup_skip_frames'] * RATE / NES_FPS)
    return {'from_sample': max(0, settled - start), 'peak_limit': audio['peak_limit'] / 32768}


def deliver_one(game, c, machine, check, redo):
    import numpy as np
    label = c['clip']
    dest = game.output / LIBRARY[machine] / label
    src = game.take_dir(c['session'], machine)
    inputs = delivery_inputs(game, c, check)
    if (dest / 'clip.json').exists() and not redo and load(dest / 'clip.json').get('inputs') == inputs:
        print(label, machine, 'already delivered; pass --redo to replace it', flush=True)
        return
    if not check.get('deliverable', True):
        raise SetupError(f"{c['session']}: this take is marked as not deliverable")
    if not check['passed']:
        raise SetupError(f"{c['session']}: checks failed; see {src.parent / 'check.json'}")
    capture = load(src / 'capture.json')
    checks.verify_take(src, capture, machine)
    first, last = cut_frames(c, machine, check['anchors'][machine])   # anchors as the check resolved them
    if not 1 <= first <= last <= capture['frames']:
        raise SetupError(f"{label}: {machine} cut {first}-{last} lies outside the take (1-{capture['frames']})")
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    n = last - first + 1
    wav, master, preview = dest / f'{label}.wav', dest / f'{label}_master.mkv', dest / f'{label}_4x.mp4'
    extra = {}
    if machine == 'nes':
        audio = check['audio']
        start = nes_start_sample(audio, first)
        if audio.get('silent_session'):
            extra['quiet_audio'] = nes_quiet_limits(audio, start)
        samples = round(n * RATE / NES_FPS)
        if start < 0:
            # The WAV begins just after power-on. Pad with silence only if the
            # sound hardware was silent on every frame the WAV does not cover.
            covered = first + int(np.ceil(-start * NES_FPS / RATE))
            activity = np.loadtxt(src / 'apu.csv', delimiter=',', ndmin=2)
            rows = activity[(activity[:, 0] >= first) & (activity[:, 0] <= covered)]
            if np.any(rows[:, 1:] > 0):
                raise RuntimeError(f'{label}: sound before the NES recording began; cannot pad with silence')
        clipped = write_wav(src / 'audio.wav', start, samples, wav)
        frames = (rgb for _, rgb in nes_frames(src / 'frames.gd.zst', first, last))
        hashes = encode(frames, NES_SIZE, NES_FPS, wav, master, preview,
                        timestamp_filter([i * RATE / NES_FPS for i in range(n)], NES_FPS))
        timing, fps = 'constant NES frame rate', NES_FPS
    else:
        spans = capture['samples_per_frame'][first - 1:last]
        start, samples = sum(capture['samples_per_frame'][:first - 1]), sum(spans)
        clipped = write_wav(src / 'audio.wav', start, samples, wav)
        greys = np.array(GB_GREYS, np.uint8)

        def frames():
            with (src / 'shades').open('rb') as f:
                f.seek((first - 1) * GB_FRAME)
                for _ in range(n):
                    yield greys[np.frombuffer(f.read(GB_FRAME), np.uint8).reshape(144, 160)]
        hashes = encode(frames(), GB_SIZE, GB_FPS, wav, master, preview,
                        timestamp_filter(np.r_[0, np.cumsum(spans[:-1])].tolist(), GB_FPS))
        timing, fps = 'original sample-clock timing (variable; short LCD frames kept)', GB_FPS
    if len(hashes) != n:
        raise RuntimeError(f'{label} {machine}: expected {n} frames, encoded {len(hashes)}')
    dump(dest / 'clip.json', {
        'label': label, 'title': c['title'], 'setup': c['setup'], 'platform': machine,
        'status': 'encoded-and-verified', 'session': c['session'], 'inputs': inputs,
        'first_frame': first, 'last_frame': last, 'frames': n, 'fps': fps, 'timestamp_mode': timing,
        'duration_seconds': samples / RATE, 'sample_rate': RATE, 'audio_samples': samples,
        'audio_start_sample': start, 'leading_silence_samples': max(0, -start), 'clipped_audio_samples': clipped, **extra,
        'lossless_master_verified': True, 'rgb_frames_sha256': hashes, 'provenance': capture.get('provenance'),
        'listening_review': 'not performed', 'files_sha256': {f.name: sha256(f) for f in (master, preview, wav)}})
    print(label, machine, n, 'frames delivered', flush=True)


def deliver(game, label, redo=False):
    c = game.clip(label)
    game.session(c['session'])
    check = current_check(game, c)   # an out-of-date check is redone before anything is delivered or skipped
    for machine in ('nes', 'gb'):
        deliver_one(game, c, machine, check, redo)
