"""Record one session on the original Game Boy game in SameBoy: shades, stereo PCM and samples per frame.

A game's original-ROM driver (footage.json "gb_driver", "module:Class" in the
pack's tools/) plays its replay events. Without one, the controller-only
driver plays controller input alone. A driver provides cpu (a DmgFrames),
advance(mask) -> shades, counts() -> {event: occurrences so far} and close().
An optional class attribute `sources` lists the files that determine its
behaviour (default: its own module), so takes are re-recorded when they change.
Optional methods: on_frame(frame, gameplay_start or None) after every frame;
finish(), which raises if the session was not played as recorded; and notes(),
which returns facts that must agree with the NES capture's notes.
A driver is looked up in the recipe folder first, then in the pack's tools/.
"""
import array
import ctypes as C
import importlib
import shutil
import sys
import time
import wave
from pathlib import Path

from footage.files import SetupError, changed, code_sha256, digest, dump, load, sha256
from footage.media import RATE
from footage.project import allow_unavailable, kit_state, parse_tape, require_power_on_tape, tape_mask

HERE = Path(__file__).parent
START_LIMIT = 6000
TAP_EXPORTS = ('GB_set_sample_rate', 'GB_apu_set_sample_callback', 'GB_debugger_set_disabled')


def check_library(library):
    """The SameBoy library must export the capture API and what the audio tap uses."""
    from check_sameboy import check
    try:
        check(library, footage=True)
    except ValueError as error:
        raise SetupError(str(error)) from None


class Sample(C.Structure):
    _fields_ = [('left', C.c_int16), ('right', C.c_int16)]


class PcmTap:
    """SameBoy's stereo output at 48 kHz, collected frame by frame."""

    def __init__(self, cpu):
        lib = cpu.library
        missing = [name for name in TAP_EXPORTS if not hasattr(lib, name)]
        if missing:
            raise SetupError('SAMEBOY_LIB lacks ' + ', '.join(missing) + '; relink it as docs/TESTING.md describes')
        self.cpu, self.pcm = cpu, array.array('h')
        lib.GB_debugger_set_disabled.argtypes = [C.c_void_p, C.c_bool]
        lib.GB_set_sample_rate.argtypes = [C.c_void_p, C.c_uint]
        lib.GB_apu_set_sample_callback.argtypes = [C.c_void_p, C.c_void_p]
        lib.GB_debugger_set_disabled(cpu.instance, True)

        def sample(_, value):
            self.pcm.extend((value.contents.left, value.contents.right))
        self.callback = C.CFUNCTYPE(None, C.c_void_p, C.POINTER(Sample))(sample)
        lib.GB_set_sample_rate(cpu.instance, RATE)
        lib.GB_apu_set_sample_callback(cpu.instance, self.callback)

    def take(self):
        data, self.pcm = self.pcm, array.array('h')
        return data

    def close(self):
        if self.cpu.instance:
            self.cpu.library.GB_apu_set_sample_callback(self.cpu.instance, None)


class ControllerDriver:
    """The original game with controller input only; it reports no events."""

    def __init__(self, library, boot, rom, session):
        from sameboy_frames import DmgFrames
        self.cpu = DmgFrames(library, boot, rom)

    def advance(self, mask=0):
        return self.cpu.advance(mask)

    def counts(self):
        return {}

    def close(self):
        self.cpu.close()


def driver_class(game):
    spec = game.config.get('gb_driver')
    if not spec:
        return ControllerDriver
    module, _, name = spec.partition(':')
    folders = (str(game.root / 'tools'), str(game.recipes))
    for folder in folders:   # the recipe folder ends up first
        if folder in sys.path:
            sys.path.remove(folder)
        sys.path.insert(0, folder)
    loaded = sys.modules.get(module)
    if loaded is not None and str(Path(getattr(loaded, '__file__', '') or '').parent) not in folders:
        del sys.modules[module]   # a same-named driver from another recipe folder
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError) as error:
        raise SetupError(f'footage.json: gb_driver {spec!r} cannot be loaded: {error}') from None


def capture(game, s, driver, tap, shades, wav):
    """Play a session from power-on; write shades and PCM; return the per-frame record."""
    items = parse_tape(s.get('menu_tape', ''))
    require_power_on_tape(s['name'], items)
    gameplay = s['kind'] == 'gameplay'
    masks = game.masks(s) if gameplay else []
    rule = game.config.get('gameplay_start') if gameplay else None
    frame, start, last = 0, None, None if gameplay else s['frames']
    applied, samples, events = [], [], {name: [] for name in game.config.get('events', {})}
    with open(shades, 'wb') as raw, wave.open(str(wav), 'wb') as out:
        out.setparams((2, 2, RATE, 0, 'NONE', 'not compressed'))
        while True:
            f = frame + 1
            mask = masks[f - start - 1] if start is not None and f > start else tape_mask(items, {'power_on': 0}, f)
            raw.write(driver.advance(mask))
            frame = f
            pcm = tap.take()
            out.writeframesraw(pcm.tobytes())
            applied.append(mask)
            samples.append(len(pcm) // 2)
            counts = driver.counts()
            for name in events:
                events[name].append(counts.get(name, 0))
            if rule and start is None:
                if counts.get(rule['event'], 0) >= rule.get('occurrence', 1):
                    start = frame + rule.get('plus', 0)
                    last = start + s['frames_after_start']
                elif frame >= START_LIMIT:
                    raise SetupError(f"{s['name']}: gameplay did not start within {START_LIMIT} frames on the Game Boy")
            if hasattr(driver, 'on_frame'):
                driver.on_frame(frame, start)
            if last is not None and frame >= last:
                break
        for _ in range(2):   # trailing audio, as on the NES
            driver.advance(0)
            out.writeframesraw(tap.take().tobytes())
    if hasattr(driver, 'finish'):
        driver.finish()
    anchors = {'power_on': 0}
    if start is not None:
        anchors['gameplay_start'] = start
    notes = {str(k): str(v) for k, v in driver.notes().items()} if hasattr(driver, 'notes') else {}
    return {'frames': frame, 'anchors': anchors, 'input': applied, 'events': events, 'samples_per_frame': samples,
            'notes': notes}


def driver_sources(driver):
    """The files that determine a driver's behaviour."""
    sources = getattr(driver, 'sources', None)
    if sources is None:
        sources = [sys.modules[driver.__module__].__file__]
    return [Path(p) for p in sources]


def take_inputs(game, s, gb_rom, library, boot, driver):
    """Everything that determines a Game Boy take; a change makes the take out of date."""
    from sameboy_frames import __file__ as frames
    code = [HERE / 'gb.py', HERE / 'project.py', frames, *driver_sources(driver)]
    return {'files': {'gb_rom': sha256(gb_rom), 'sameboy_lib': sha256(library), 'sameboy_boot': sha256(boot)},
            'recipe': game.recipe_sha256(s),
            'config': digest({k: game.config.get(k) for k in ('events', 'gameplay_start', 'gb_driver')}),
            'code': code_sha256(*code)}


def record(game, name, gb_rom, library, boot, redo=False):
    s = game.session(name)
    deliverable = allow_unavailable(s)
    take = game.take_dir(name, 'gb')
    driver = driver_class(game)
    check_library(library)
    wanted = take_inputs(game, s, gb_rom, library, boot, driver)
    if (take / 'capture.json').exists() and not redo:
        stale = changed(load(take / 'capture.json').get('inputs'), wanted)
        if not stale:
            print(name, 'GB already recorded; pass --redo to replace it', flush=True)
            return
        print(name, 'GB take is out of date (changed: ' + ', '.join(stale) + '); recording it again', flush=True)
    if take.exists():
        shutil.rmtree(take)
    take.mkdir(parents=True)
    started = time.monotonic()
    machine = driver(library, boot, gb_rom, s)
    tap = None
    try:
        tap = PcmTap(machine.cpu)
        result = capture(game, s, machine, tap, take / 'shades', take / 'audio.wav')
    finally:
        if tap:
            tap.close()
        machine.close()
    if take_inputs(game, s, gb_rom, library, boot, driver) != wanted:
        raise RuntimeError('an input changed during the recording')
    capture_record = {'session': name, 'status': 'recorded', 'machine': 'gb', **result, 'deliverable': deliverable,
                      'inputs': wanted,
                      'elapsed_seconds': round(time.monotonic() - started, 1),
                      'files_sha256': {f: sha256(take / f) for f in ('shades', 'audio.wav')},
                      'provenance': {**kit_state(), 'gb_rom_sha256': wanted['files']['gb_rom'],
                                     'sameboy_lib': str(library), 'sameboy_lib_sha256': wanted['files']['sameboy_lib'],
                                     'sameboy_boot': str(boot), 'sameboy_boot_sha256': wanted['files']['sameboy_boot'],
                                     'driver': f'{driver.__module__}.{driver.__name__}'}}
    dump(take / 'capture.json', capture_record)
    print(name, 'GB recorded:', result['frames'], 'frames', flush=True)
