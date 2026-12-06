"""Record one session on an NES candidate in FCEUX: frames, FCEUX's own WAV, APU activity and events.

Only the candidate's binding is used: its ROM and the CPU address of each replay
event. FCEUX must provide sound.recordwav(); see core/tools/build_fceux.py.
"""
import hashlib
import shutil
import subprocess
import time
from pathlib import Path

from footage.files import SetupError, changed, code_sha256, digest, dump, load, sha256
from footage.media import GD_FRAME, RATE
from footage.project import KEY_BITS, allow_unavailable, parse_tape, require_power_on_tape

HERE = Path(__file__).parent
SCRIPT = HERE / 'nes_capture.lua'
START_LIMIT = 6000   # frames allowed before gameplay must have started
# FCEUX draws messages and counters into the displayed picture unless they are off.
QUIET = {'SDL.ShowGuiMessages': 0, 'SDL.ShowFPS': 0, 'SDL.ShowFrameCount': 0, 'SDL.ShowLagCount': 0}


def lua_string(text):
    """A Lua 5.1 string literal: UTF-8 bytes, with backslash and decimal escapes only."""
    out = []
    for byte in str(text).encode():
        out.append(chr(byte) if 32 <= byte < 127 and byte not in (34, 92) else f'\\{byte:03d}')
    return '"' + ''.join(out) + '"'


def lua(value):
    """A Lua literal for a JSON-like value."""
    if value is None:
        return 'nil'
    if isinstance(value, dict):
        return '{' + ','.join(f'[{lua_string(k)}]={lua(v)}' for k, v in value.items()) + '}'
    if isinstance(value, (list, tuple)):
        return '{' + ','.join(lua(v) for v in value) + '}'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, str):
        return lua_string(value)
    if isinstance(value, float):
        return repr(value)
    return str(int(value))


def capture_config(game, s, addresses, wav):
    """The Lua configuration for one session."""
    items = parse_tape(s.get('menu_tape', ''))
    require_power_on_tape(s['name'], items)
    tape = [[frame, sum(KEY_BITS[k] for k in set(keys)), hold] for _, frame, keys, hold in items]
    events = []
    for name, spec in game.config.get('events', {}).items():
        event = {'name': name, 'pc': addresses[name], 'action': spec['nes']}
        if spec['nes'] == 'replace_a':
            event['values'] = s.get(spec['values'], []) if s['kind'] == 'gameplay' else []
        events.append(event)
    config = {'wav': str(wav), 'tape': tape, 'events': events, 'colors': game.nes_colors,
              'session': {k: v for k, v in s.items() if k != 'masks_path'},
              'extensions': [{'script': str(script), 'settings': settings, 'recipes': str(game.recipes)}
                             for script, settings in game.nes_extensions()]}
    if s['kind'] == 'controller':
        config['frames'] = s['frames']
    else:
        config.update(start=game.config['gameplay_start'], after=s['frames_after_start'],
                      masks=game.masks(s), limit=START_LIMIT)
        config['start'] = {'event': config['start']['event'], 'occurrence': config['start'].get('occurrence', 1),
                           'plus': config['start'].get('plus', 0)}
    return config


def take_inputs(game, s, rom, addresses, fceux):
    """Everything that determines an NES take; a change makes the take out of date."""
    from fceux_process import __file__ as runner
    return {'files': {'rom': sha256(rom), 'fceux': sha256(fceux), **game.extension_files()}, 'events': addresses,
            'recipe': game.recipe_sha256(s),
            'config': digest({k: game.config.get(k) for k in ('events', 'gameplay_start', 'nes_colors', 'extensions')}),
            'code': code_sha256(HERE / 'nes.py', SCRIPT, HERE / 'project.py', runner,
                                *[script for script, _ in game.nes_extensions()])}


def compress(raw, packed):
    """Compress the raw frames, prove the round trip, then delete the raw file; return its SHA-256."""
    before = sha256(raw)
    subprocess.run(['zstd', '-q', '-3', str(raw), '-o', str(packed)], check=True)
    proc = subprocess.Popen(['zstd', '-qdc', str(packed)], stdout=subprocess.PIPE)
    try:
        h = hashlib.sha256()
        for block in iter(lambda: proc.stdout.read(1 << 20), b''):
            h.update(block)
        status = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
    if status or h.hexdigest() != before:
        raise RuntimeError(f'{packed}: the compressed copy does not decompress to the recording')
    raw.unlink()
    return before


def record(game, name, rom, addresses, fceux, redo=False):
    from fceux_process import run
    s = game.session(name)
    deliverable = allow_unavailable(s)
    take = game.take_dir(name, 'nes')
    wanted = take_inputs(game, s, rom, addresses, fceux)
    if (take / 'capture.json').exists() and not redo:
        old = load(take / 'capture.json')
        stale = changed(old.get('inputs'), wanted)
        if old.get('status') == 'recorded' and not stale:
            print(name, 'NES already recorded; pass --redo to replace it', flush=True)
            return
        if old.get('status') == 'recorded':
            print(name, 'NES take is out of date (changed: ' + ', '.join(stale) + '); recording it again', flush=True)
    if take.exists():
        shutil.rmtree(take)
    work = take / 'run'
    work.mkdir(parents=True)
    config = capture_config(game, s, addresses, take / 'audio.wav')
    (work / 'config.lua').write_text('return ' + lua(config) + '\n')
    started = time.monotonic()
    longest = config.get('frames') or START_LIMIT + config['after']
    try:
        run(fceux, rom, SCRIPT, work, timeout=60 + longest / 100, sound_rate=RATE, config_entries=QUIET)
    except ValueError as error:
        raise SetupError(f'{name}: NES capture failed: {error}') from None
    info, palette, notes = {}, {}, {}
    for line in (work / 'capture.txt').read_text().splitlines():
        key, *rest = line.split()
        if key == 'note':   # key and value hex-encoded, so any text survives
            notes[bytes.fromhex(rest[0]).decode(errors='replace')] = bytes.fromhex(rest[1] if len(rest) > 1 else '').decode(errors='replace')
        elif key == 'palette':
            palette[str(int(rest[0]))] = [int(v) for v in rest[1:4]]
        else:
            info[key] = int(rest[0])
    frames = info['frames']
    raw = work / 'frames.gd'
    if raw.stat().st_size != frames * GD_FRAME:
        raise RuntimeError(f'{raw}: expected {frames} frames')
    for f in ('apu.csv',):
        shutil.move(str(work / f), str(take / f))
    dump(take / 'palette.json', {'index_rgb': dict(sorted(palette.items(), key=lambda kv: int(kv[0])))})
    raw_sha = compress(raw, take / 'frames.gd.zst')
    rows = [line.split(',') for line in (work / 'events.csv').read_text().splitlines()]
    events = {n: [int(r[i]) for r in rows[1:]] for i, n in enumerate(rows[0]) if i}
    anchors = {'power_on': 0}
    if 'gameplay_start' in info:
        anchors['gameplay_start'] = info['gameplay_start']
    capture = {'session': name, 'status': 'recorded', 'machine': 'nes', 'frames': frames, 'anchors': anchors,
               'input': [int(x) for x in (work / 'input.txt').read_text().split()], 'events': events,
               'raw_frames_sha256': raw_sha, 'notes': notes, 'deliverable': deliverable,
               'inputs': wanted, 'elapsed_seconds': round(time.monotonic() - started, 1),
               'provenance': provenance(rom, fceux, addresses)}
    capture['files_sha256'] = {f: sha256(take / f) for f in ('frames.gd.zst', 'audio.wav', 'apu.csv', 'palette.json')}
    if take_inputs(game, s, rom, addresses, fceux) != wanted:
        raise RuntimeError('an input changed during the recording')
    dump(take / 'capture.json', capture)
    for leftover in ('candidate.nes', 'driver.lua', 'frames.gd', 'events.csv', 'input.txt', 'capture.txt'):
        (work / leftover).unlink(missing_ok=True)
    shutil.rmtree(work / 'home', ignore_errors=True)
    print(name, 'NES recorded:', frames, 'frames in', capture['elapsed_seconds'], 's', flush=True)


def provenance(rom, fceux, addresses):
    from footage.project import kit_state
    return {**kit_state(), 'rom': str(rom), 'rom_sha256': sha256(rom), 'fceux': str(fceux), 'fceux_sha256': sha256(fceux),
            'events': addresses}
