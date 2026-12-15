"""Frame-paired Game Boy / NES comparison videos made from delivered clips.

Place the Game Boy picture on the left and the NES presentation crop on
the right. Scale both by 6 with nearest neighbour, including optional labels.

Each clip gets two versions, each with one machine's unaltered audio, timed to
that machine's clock:
  nes-audio: the NES's constant 60.0988 frames/s; the Game Boy picture runs 0.6% fast.
  gb-audio:  the Game Boy's sample-clock timing, short LCD frames included; the NES runs 0.6% slow.
Frame i of each half is frame i of that machine's clip. The audible machine's
clip sets the length; a shorter other clip holds its last frame, a longer one
loses its final frames. Soundtracks are never mixed or resampled.
"""
import hashlib
import shutil
import subprocess
import wave
from pathlib import Path

from footage.deliver import LIBRARY
from footage.files import SetupError, code_sha256, digest, dump, load, sha256
from footage.media import GB_SIZE, NES_SIZE, RATE, frame_times, timestamp_filter, write_png

HERE = Path(__file__).parent
SCALE = 6
GB_W, GB_H = GB_SIZE


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Delivered:
    """One machine's delivered clip, read back with every frame checked against delivery."""

    def __init__(self, game, machine, label):
        self.game, self.platform = game, machine
        self.dir = game.output / LIBRARY[machine] / label
        self.meta = load(self.dir / 'clip.json')
        self.master = self.dir / f'{label}_master.mkv'
        self.wav = self.dir / f'{label}.wav'
        self.frames, self.fps = self.meta['frames'], float(self.meta['fps'])
        self.size = NES_SIZE if machine == 'nes' else GB_SIZE
        for f in (self.master, self.wav):
            require(sha256(f) == self.meta['files_sha256'][f.name], f'{f} changed since delivery')

    def frames_rgb(self):
        import numpy as np
        w, h = self.size
        proc = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', str(self.master), '-map', '0:v', '-fps_mode',
                                 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        complete = False
        try:
            for i in range(self.frames):
                raw = proc.stdout.read(w * h * 3)
                require(len(raw) == w * h * 3, f'{self.master}: short at frame {i}')
                require(hashlib.sha256(raw).hexdigest() == self.meta['rgb_frames_sha256'][i],
                        f'{self.master}: frame {i} differs from delivery')
                yield np.frombuffer(raw, np.uint8).reshape(h, w, 3)
            require(proc.stdout.read(1) == b'', f'{self.master}: extra frames')
            complete = True
        finally:
            proc.stdout.close()
            if proc.poll() is None and not complete:
                proc.kill()
            if proc.wait() and complete:
                raise RuntimeError(f'{self.master}: decoding failed')

    def pts_samples(self):
        """Frame start times in 48 kHz samples on this machine's clock."""
        import numpy as np
        if self.platform == 'nes':
            return [i * RATE / self.fps for i in range(self.frames)]
        spans = load(self.game.take_dir(self.meta['session'], 'gb') / 'capture.json')['samples_per_frame']
        spans = spans[self.meta['first_frame'] - 1:self.meta['last_frame']]
        require(sum(spans) == self.meta['audio_samples'], f'{self.dir}: timing and audio disagree')
        return np.r_[0, np.cumsum(spans[:-1])].tolist()


def paired(c, count):
    """Frames 0..count-1; past the clip's end its last frame is held."""
    gen = c.frames_rgb()
    try:
        last = None
        for i in range(count):
            if i < c.frames:
                last = next(gen)
            yield last
        if count >= c.frames:
            require(next(gen, None) is None, 'decoder did not end cleanly')
    finally:
        gen.close()


def pairing(c, count):
    if c.frames == count:
        return 'all frames'
    if c.frames < count:
        return f'all {c.frames} frames, last frame held for {count - c.frames} more'
    return f'first {count} of {c.frames} frames (last {c.frames - count} not shown)'


def render(out, label, audio, gb, nes, layout):
    width, height = layout.size(SCALE)
    clock = nes if audio == 'nes' else gb
    stem = out / f'{label}_sbs_{audio}-audio'
    files = {'master': stem.with_name(stem.name + '_master.mkv'), 'mp4': stem.with_suffix('.mp4'),
             'still': stem.with_name(stem.name + '_still.png')}
    vf = timestamp_filter(clock.pts_samples(), clock.fps)
    head = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}',
            '-r', f'{clock.fps}', '-i', '-', '-i', str(clock.wav), '-map', '0:v', '-map', '1:a',
            '-vf', vf, '-fps_mode', 'passthrough', '-enc_time_base', f'1:{RATE}']
    encoders = [
        subprocess.Popen(head + ['-c:v', 'ffv1', '-level', '3', '-threads', '4', '-pix_fmt', 'bgr0',
                                 '-c:a', 'flac', str(files['master'])], stdin=subprocess.PIPE),
        subprocess.Popen(head + ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-pix_fmt', 'yuv420p',
                                 '-c:a', 'aac', '-aac_coder', 'twoloop', '-b:a', '192k', '-movflags', '+faststart',
                                 str(files['mp4'])], stdin=subprocess.PIPE)]
    still_at = int(clock.frames * 0.45)
    sources = [paired(gb, clock.frames), paired(nes, clock.frames)]
    try:
        for i, (g, n) in enumerate(zip(*sources)):
            frame = layout.compose(g, n).repeat(SCALE, 0).repeat(SCALE, 1)
            for e in encoders:
                e.stdin.write(frame.tobytes())
            if i == still_at:
                write_png(files['still'], frame)
        require(i == clock.frames - 1, 'wrong frame count')
        for source in sources:
            require(next(source, None) is None, 'source did not end cleanly')
        for e in encoders:
            e.stdin.close()
            require(e.wait() == 0, 'ffmpeg failed')
    finally:
        for source in sources:
            source.close()   # stops any decoder still running
        for e in encoders:
            if e.poll() is None:
                e.kill()
                e.wait()
    return {'audio': audio, 'frames': clock.frames, 'clock_fps': clock.fps, 'still_frame': still_at,
            'pairing': {c.platform: pairing(c, clock.frames) for c in (gb, nes)},
            'outputs': {k: {'path': f.name, 'sha256': sha256(f)} for k, f in files.items()}}


def decode(path, layout):
    import numpy as np
    width, height = layout.size(SCALE)
    proc = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', str(path), '-map', '0:v', '-fps_mode', 'passthrough',
                             '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    try:
        while raw := proc.stdout.read(width * height * 3):
            require(len(raw) == width * height * 3, f'{path}: partial frame')
            yield np.frombuffer(raw, np.uint8).reshape(height, width, 3)
        proc.stdout.close()
        require(proc.wait() == 0, f'{path}: decode failed')
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def pcm(path, fmt):
    return subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-map', '0:a', '-f', fmt, '-'],
                          capture_output=True, check=True).stdout


def verify_quiet_audio(mp4, ref, dec, limits):
    """Check the decoded level and power-on transient without using either as a timing marker."""
    import numpy as np
    error = float(np.sqrt(np.mean((dec - ref) ** 2)))
    require(error < 0.01, f'{mp4}: quiet NES audio differs from the WAV (RMS error {error:.4f})')
    result = {'audio': 'quiet NES output, synchronization unmeasured', 'mp4_rms_error': error}
    tail = dec[limits['from_sample']:]
    if len(tail):
        peak = float(np.max(np.abs(tail)))
        require(peak <= limits['peak_limit'], f'{mp4}: unexpected NES audio after settling (peak {peak:.4f})')
        result['mp4_peak_after_settling'] = peak
    return result


def verify_frame(frame, gb, nes, layout, where):
    """Check each source rectangle, including the NES margins, independently of composition."""
    import numpy as np
    small = frame[::SCALE, ::SCALE]
    left, right = small[:, :GB_W], small[:, GB_W:]
    top = layout.gb_top
    require(np.array_equal(left[top:top + GB_H], gb), f'{where}: GB picture differs')
    require(np.all(left[layout.header:top] == 24) and np.all(left[top + GB_H:] == 24),
            f'{where}: GB padding differs')
    require(np.array_equal(right[layout.header:], nes[layout.panel]), f'{where}: NES picture differs')
    if layout.labels:
        for i, (panel, offset) in enumerate(((left, 0), (right, layout.window[0] - layout.nes[0]))):
            caption = layout.caption(panel.shape[1], layout.labels[i], offset)
            require(np.array_equal(panel[:layout.header], caption), f'{where}: label {i} differs')
    require(np.array_equal(frame, small.repeat(SCALE, 0).repeat(SCALE, 1)), f'{where}: blocks not uniform')


def verify(out, v, gb, nes, layout):
    """Every master pixel equals its source; MP4 frames and audio line up with the master."""
    import numpy as np
    clock = nes if v['audio'] == 'nes' else gb
    master, mp4 = out / v['outputs']['master']['path'], out / v['outputs']['mp4']['path']
    expected = np.array(clock.pts_samples())
    times = {}
    for k, f, tol in (('master', master, 0.5 * RATE / 1000 + 2.5), ('mp4', mp4, 2.6)):
        t = frame_times(f) * RATE
        require(len(t) == clock.frames, f'{f}: {len(t)} frames')
        times[k] = float(np.abs(t - expected).max())
        require(times[k] <= tol, f'{f}: frame times off by {times[k]:.2f} samples')
    buf, misplaced, mae = [], [], 0.0

    def judge(k):
        nonlocal mae
        i, own, m4 = buf[k]
        m4 = m4.astype(np.int16)
        err = int(np.abs(m4 - own).sum())
        mae = max(mae, err / m4.size)
        for j, other, _ in buf:
            if j != i and not np.array_equal(other, own) and int(np.abs(m4 - other).sum()) <= err:
                misplaced.append(i)
    streams = [decode(master, layout), decode(mp4, layout), paired(gb, clock.frames), paired(nes, clock.frames)]
    n = 0
    try:
        for i, (m, m4, g, ne) in enumerate(zip(*streams)):
            verify_frame(m, g, ne, layout, f'{master}: frame {i}')
            buf.append((i, m, m4))
            if i == 1:
                judge(0)
            if len(buf) == 3:
                judge(1)
                buf.pop(0)
            n = i + 1
        require(n == clock.frames, f'{master}: {n} frames')
        for stream in streams:
            require(next(stream, None) is None, 'stream did not end cleanly')
    finally:
        for stream in streams:
            stream.close()
    judge(len(buf) - 1)
    require(not misplaced, f'{mp4}: frames closer to a neighbour: {misplaced[:10]}')
    with wave.open(str(clock.wav)) as w:
        wav, channels = w.readframes(w.getnframes()), w.getnchannels()
    require(pcm(master, 's16le') == wav, f'{master}: audio differs from the WAV')
    ref = np.frombuffer(wav, '<i2').reshape(-1, channels).astype(np.float64) / 32768
    dec = np.frombuffer(pcm(mp4, 'f32le'), '<f4').reshape(-1, channels).astype(np.float64)
    require(len(dec) == len(ref), f'{mp4}: audio length differs')
    result = {'frame_time_max_error_samples': times, 'master_pictures_equal_sources': True,
              'master_audio_identical_to_wav': True, 'mp4_max_frame_mean_abs_error': mae}
    constant = ref.std() < 1e-4
    if constant:
        # The Game Boy can idle at a fixed offset. The MP4 must keep that level.
        require(abs(dec.mean() - ref.mean()) < 1e-3 and dec.std() < 1e-3, f'{mp4}: silent clip has audible MP4 audio')
    if clock.platform == 'nes' and 'quiet_audio' in clock.meta:
        result.update(verify_quiet_audio(mp4, ref, dec, clock.meta['quiet_audio']))
        return result
    if constant:
        result['audio'] = 'silent: constant level kept'
        return result

    def rel_error(k):
        a, b = (ref[:len(ref) - k], dec[k:]) if k >= 0 else (ref[-k:], dec[:len(dec) + k])
        return float(np.sqrt(np.mean((b - a) ** 2)) / max(1e-12, np.sqrt(np.mean(a ** 2))))
    at_zero = rel_error(0)
    shifted = min(rel_error(k) for k in (-2048, -512, -64, -8, -2, -1, 1, 2, 8, 64, 512, 2048))
    require(at_zero < 0.1 and at_zero < shifted, f'{mp4}: AAC audio is not aligned (error {at_zero:.3f})')
    result.update(mp4_audio_relative_error=at_zero, mp4_audio_best_shifted_error=shifted)
    return result


def make(game, label, redo=False):
    game.clip(label)
    out = game.output / 'side-by-side' / label
    sources = {}
    for machine, root in LIBRARY.items():
        path = game.output / root / label / 'clip.json'
        if not path.exists():
            raise SetupError(f'{label} has not been delivered')
        meta = load(path)
        sources[machine] = digest({k: v for k, v in meta.items() if k != 'inputs'})
    layout = game.layout
    inputs = {'clips': sources, 'layout': layout.record(),
              'code': code_sha256(HERE / 'side_by_side.py', HERE / 'media.py', HERE / 'layout.py')}
    if (out / 'side-by-side.json').exists() and not redo and load(out / 'side-by-side.json').get('inputs') == inputs:
        print(label, 'side-by-side already made; pass --redo to replace it', flush=True)
        return
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    gb, nes = Delivered(game, 'gb', label), Delivered(game, 'nes', label)
    report = {'clip': label, 'inputs': inputs, 'canvas': list(layout.size(SCALE)), 'scale': SCALE, 'left': 'Game Boy',
              'right': 'NES game area', 'versions': {}}
    for audio in ('nes', 'gb'):
        v = render(out, label, audio, gb, nes, layout)
        v['verification'] = verify(out, v, gb, nes, layout)
        report['versions'][audio] = v
    dump(out / 'side-by-side.json', report)
    print(label, 'side-by-side made and verified', flush=True)
