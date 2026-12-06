"""Frame readers, timestamps and ffmpeg encoding shared by every footage step."""
import hashlib
import shutil
import subprocess

from footage.files import SetupError

RATE = 48000                      # audio sample rate and timestamp clock
NES_FPS = 60.0988                 # NTSC NES frames per second
GB_FPS = 4194304 / 70224          # DMG frames per second
NES_SIZE = (256, 240)
GB_SIZE = (160, 144)
GD_HEADER = 11                    # FCEUX gui.gdscreenshot(): truecolor gd header
GD_FRAME = GD_HEADER + 256 * 240 * 4
GB_FRAME = 160 * 144              # one shade index (0 lightest .. 3 darkest) per pixel
GB_GREYS = [[240, 240, 240], [160, 160, 160], [80, 80, 80], [0, 0, 0]]
TOOLS = ('ffmpeg', 'ffprobe', 'zstd')


def require_tools():
    """The external programs and Python packages every step after capture needs."""
    for command in TOOLS:
        if not shutil.which(command):
            raise SetupError(f'{command} is not on PATH')
    try:
        import numpy  # noqa: F401
    except ImportError:
        raise SetupError('NumPy is not installed for this Python') from None


def nes_frames(path, first=1, last=None):
    """Yield (frame number, 240x256x3 RGB array) from a zstd-compressed FCEUX gd frame stream."""
    import numpy as np
    proc = subprocess.Popen(['zstd', '-qdc', str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    complete = False
    try:
        frame = 0
        while True:
            raw = proc.stdout.read(GD_FRAME)
            if not raw:
                complete = True
                break
            if len(raw) != GD_FRAME or raw[:7] != b'\xff\xfe\x01\x00\x00\xf0\x01':
                raise ValueError(f'{path}: frame {frame + 1} is not a 256x240 truecolor gd image')
            frame += 1
            if last is not None and frame > last:
                break
            if frame >= first:
                yield frame, np.frombuffer(raw[GD_HEADER:], np.uint8).reshape(240, 256, 4)[:, :, 1:]
    finally:
        proc.stdout.close()
        if proc.poll() is None and not complete:
            proc.kill()
        # zstd complains when a reader stops early; only a full read must succeed.
        if proc.wait() and complete:
            raise ValueError(f'{path}: zstd could not decompress the frames')


def gb_shades(path):
    import numpy as np
    return np.memmap(path, dtype=np.uint8, mode='r').reshape(-1, 144, 160)


def write_png(path, rgb):
    """Save an RGB array as PNG with ffmpeg."""
    h, w = rgb.shape[:2]
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}',
                    '-i', '-', '-frames:v', '1', str(path)], input=rgb.tobytes(), check=True)


def timestamp_filter(pts, fps):
    """setpts expression placing frame N at pts[N] (48 kHz samples) to within 1.5 samples.

    A correction term is added wherever the running error would exceed one
    sample; the +0.5 rounds to the nearest sample.
    """
    ideal, correction, terms = RATE / fps, 0.0, []
    for i, t in enumerate(pts):
        error = t - (i * ideal + correction)
        if abs(error) > 1:
            terms.append(f'if(gte(N,{i}),{error:.9f},0)')
            correction += error
    return f"settb=expr=1/{RATE},setpts='N*{ideal:.12f}" + ''.join('+' + x for x in terms) + "+0.5'"


def encode(frames, size, rate, wav, master, preview, vf):
    """Feed RGB frames to a lossless master and a 4x preview at once; return the frame hashes.

    The master is FFV1 video with FLAC audio. The preview is H.264 with AAC from
    the long-standing "twoloop" coder: ffmpeg 9's default AAC coder can hang on
    audio that begins with digital silence.
    """
    head = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{size[0]}x{size[1]}',
            '-r', str(rate), '-i', '-', '-i', str(wav), '-map', '0:v', '-map', '1:a']
    timing = ['-fps_mode', 'passthrough', '-enc_time_base', f'1:{RATE}']
    encoders = [
        subprocess.Popen(head + ['-vf', vf] + timing + ['-c:v', 'ffv1', '-level', '3', '-pix_fmt', 'bgr0',
                                                        '-c:a', 'flac', str(master)], stdin=subprocess.PIPE),
        subprocess.Popen(head + ['-vf', vf + ',scale=iw*4:ih*4:flags=neighbor'] + timing +
                         ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-pix_fmt', 'yuv420p',
                          '-c:a', 'aac', '-aac_coder', 'twoloop', '-b:a', '192k', '-movflags', '+faststart',
                          str(preview)], stdin=subprocess.PIPE),
    ]
    hashes = []
    try:
        for rgb in frames:
            raw = rgb.tobytes()
            hashes.append(hashlib.sha256(raw).hexdigest())
            for e in encoders:
                e.stdin.write(raw)
        for e in encoders:
            e.stdin.close()
            if e.wait():
                raise RuntimeError('ffmpeg failed')
    finally:
        close = getattr(frames, 'close', None)
        if close:
            close()   # stops a frame reader's decompressor
        for e in encoders:
            if e.poll() is None:
                e.kill()
                e.wait()
    decoded = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(master), '-map', '0:v', '-pix_fmt', 'rgb24',
                                       '-fps_mode', 'passthrough', '-f', 'framehash', '-hash', 'sha256', '-'], text=True)
    if hashes != [line.split(',')[-1].strip() for line in decoded.splitlines() if not line.startswith('#')]:
        raise RuntimeError(f'{master}: the lossless master does not decode to the recorded frames')
    return hashes


def frame_times(path):
    """Presentation time of every video frame, in seconds."""
    import numpy as np
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'frame=pts_time',
                          '-of', 'csv=p=0', str(path)], capture_output=True, text=True, check=True).stdout
    return np.array([float(x) for x in out.split()])
