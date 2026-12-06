"""Audit the delivered library and write its index pages."""
import json
import subprocess
import wave

from footage.checks import verify_take
from footage.deliver import LIBRARY, current_check, delivery_inputs
from footage.files import SetupError, dump, load, sha256
from footage.media import NES_FPS, RATE, frame_times, write_png


def delivered(game):
    return {m: {f.parent.name for f in (game.output / root).glob('*/clip.json')} for m, root in LIBRARY.items()}


def audit(game):
    """Every delivered clip is present for both machines, up to date and intact."""
    import numpy as np
    have = delivered(game)
    if not have['nes'] | have['gb']:
        raise SetupError('nothing has been delivered yet')
    for label in sorted(have['nes'] ^ have['gb']):
        raise SetupError(f'{label}: delivered for only one machine; deliver it again')
    recipes = {c['clip']: c for c in game.clips()}
    results, verified = [], set()
    for machine, root in LIBRARY.items():
        for label in sorted(have[machine]):
            d = game.output / root / label
            r = load(d / 'clip.json')
            if label not in recipes:
                raise SetupError(f'{root}/{label}: not a clip in clips.json')
            c = recipes[label]
            check = current_check(game, c)
            if not check.get('deliverable', True):
                raise SetupError(f"{root}/{label}: session {c['session']} is not deliverable")
            if c['session'] not in verified:
                for m in LIBRARY:
                    take = game.take_dir(c['session'], m)
                    verify_take(take, load(take / 'capture.json'), m)
                verified.add(c['session'])
            if r.get('inputs') != delivery_inputs(game, c, check):
                raise SetupError(f'{root}/{label}: out of date; deliver it again')
            for name, h in r['files_sha256'].items():
                if sha256(d / name) != h:
                    raise RuntimeError(f'{root}/{label}/{name} changed since delivery')
            with wave.open(str(d / f'{label}.wav')) as w:
                pcm, samples = w.readframes(w.getnframes()), w.getnframes()
            decoded = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(d / f'{label}_master.mkv'),
                                               '-map', '0:a', '-f', 's16le', '-'])
            if decoded != pcm:
                raise RuntimeError(f'{root}/{label}: the master audio differs from the WAV')
            if machine == 'gb':
                spans = load(game.take_dir(r['session'], 'gb') / 'capture.json')['samples_per_frame']
                spans = spans[r['first_frame'] - 1:r['last_frame']]
                expected = np.r_[0, np.cumsum(spans[:-1])] / RATE
                if samples != sum(spans):
                    raise RuntimeError(f'{root}/{label}: the audio length differs from the frames')
            else:
                expected = np.arange(r['frames']) / NES_FPS
                if abs(samples / RATE - r['frames'] / NES_FPS) >= 1 / RATE:
                    raise RuntimeError(f'{root}/{label}: the audio length differs from the frames')
            video = []
            for name in (f'{label}_master.mkv', f'{label}_4x.mp4'):
                pts = frame_times(d / name)
                if len(pts) != r['frames'] or not np.all(np.diff(pts) > 0):
                    raise RuntimeError(f'{root}/{label}/{name}: wrong frame count or order')
                error = float(np.max(np.abs(pts - expected)))
                if error >= 1 / 60:
                    raise RuntimeError(f'{root}/{label}/{name}: timestamps drift by {error:.4f} s')
                video.append({'file': name, 'frames': len(pts), 'max_timestamp_error_seconds': error})
            results.append({'platform': machine, 'clip': label, 'frames': r['frames'],
                            'duration_seconds': samples / RATE, 'video_checks': video})
    dump(game.output / 'library-audit.json', {'status': 'passed', 'clips': results,
                                               'listening': 'Not performed. These checks do not replace listening.'})
    print('audit passed:', len(results), 'delivered files', flush=True)


def pages(game):
    """INDEX.md, WATCH.html and contact sheets for the clips delivered on both machines."""
    import numpy as np
    out = game.output
    have = delivered(game)
    clips = [c for c in game.clips() if c['clip'] in have['nes'] & have['gb']]
    rows = ['| Scene | Set-up | NES | Game Boy | NES / Game Boy seconds |', '| --- | --- | --- | --- | ---: |']
    for c in clips:
        n, g = (load(out / LIBRARY[m] / c['clip'] / 'clip.json') for m in ('nes', 'gb'))
        rows.append(f"| {c['title']} | {c['setup']} | [MP4](library/{c['clip']}/{c['clip']}_4x.mp4), "
                    f"[master](library/{c['clip']}/{c['clip']}_master.mkv) | "
                    f"[MP4](library-gb/{c['clip']}/{c['clip']}_4x.mp4), "
                    f"[master](library-gb/{c['clip']}/{c['clip']}_master.mkv) | "
                    f"{n['duration_seconds']:.1f} / {g['duration_seconds']:.1f} |")
    sheets = (len(clips) + 11) // 12
    (out / 'INDEX.md').write_text(
        f'# {game.name} footage library\n\nEach scene has an NES clip and its Game Boy counterpart: a lossless '
        'master (FFV1/FLAC), a 4x H.264/AAC preview and a WAV. Play the two machines\' audio separately; their '
        'clocks differ.\n\n' + '\n'.join(rows) + '\n\n'
        f'Contact sheets `library/contact-N.png` and `library-gb/contact-N.png` show one frame per scene, '
        f'12 per sheet, four across, in the order above ({sheets} sheet{"s" * (sheets != 1)} each).\n')
    listing = json.dumps([{'name': c['clip'], 'title': c['title']} for c in clips])
    (out / 'WATCH.html').write_text(
        f'<!doctype html><meta charset="utf-8"><title>{game.name} footage</title><style>body{{font:17px system-ui;'
        'background:#181818;color:#eee;max-width:1100px;margin:2rem auto;padding:0 1rem}select,button{font:inherit;'
        'padding:.5rem;margin:.25rem}video{width:100%;max-height:72vh;background:#000;image-rendering:pixelated}a{color:#aee}'
        '</style><h1>Footage library</h1><p>Select one machine at a time for audio. See <a href="INDEX.md">the index</a>.</p>'
        '<select id="scene"></select><select id="platform"><option value="library">NES</option>'
        '<option value="library-gb">Game Boy</option></select><button id="prev">Previous</button><button id="next">Next'
        '</button><video id="player" controls preload="metadata"></video><p><a id="master">Lossless master</a> · '
        '<a id="wav">WAV</a> · <a id="meta">Clip record</a></p><script>const clips=' + listing + ';const scene='
        'document.querySelector("#scene"),platform=document.querySelector("#platform"),player=document.querySelector('
        '"#player");clips.forEach((c,i)=>scene.add(new Option(c.title,i)));function load(){if(!clips.length)return;'
        'const c=clips[+scene.value],base=platform.value+"/"+c.name+"/"+c.name;player.src=base+"_4x.mp4";'
        'document.querySelector("#master").href=base+"_master.mkv";document.querySelector("#wav").href=base+".wav";'
        'document.querySelector("#meta").href=platform.value+"/"+c.name+"/clip.json";}scene.onchange=platform.onchange='
        'load;document.querySelector("#prev").onclick=()=>{scene.value=(+scene.value+clips.length-1)%clips.length;load()};'
        'document.querySelector("#next").onclick=()=>{scene.value=(+scene.value+1)%clips.length;load()};load();</script>\n')
    for machine, size in (('nes', (240, 256)), ('gb', (144, 160))):
        root = out / LIBRARY[machine]
        for page in range(sheets):
            tiles = np.full((3 * 264, 4 * 264, 3), 35, np.uint8)
            for k, c in enumerate(clips[page * 12:page * 12 + 12]):
                r = load(root / c['clip'] / 'clip.json')
                raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', f"{r['duration_seconds'] * .4:.3f}", '-i',
                                               str(root / c['clip'] / f"{c['clip']}_master.mkv"), '-frames:v', '1',
                                               '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
                im = np.frombuffer(raw, np.uint8).reshape(size[0], size[1], 3)
                if machine == 'gb':
                    im = im.repeat(3, 0).repeat(3, 1)[::2, ::2]   # nearest-neighbour 1.5x
                h, w = im.shape[:2]
                y, x = k // 4 * 264 + (264 - h) // 2, k % 4 * 264 + (264 - w) // 2
                tiles[y:y + h, x:x + w] = im
            write_png(root / f'contact-{page + 1}.png', tiles)
    print('pages written for', len(clips), 'scenes', flush=True)
