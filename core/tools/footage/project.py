"""A game's footage set-up: pack data, recipes, anchors, cuts and output folders.

A recipe folder holds `footage.json`, `clips.json` and `sessions/`. See
docs/FOOTAGE.md for the formats.
"""
import os
import re
import subprocess
from pathlib import Path

from footage.files import SetupError, load, sha256
from footage.layout import Layout, rectangle

KIT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT = KIT / 'build/footage'
KEY_BITS = {'R': 1, 'L': 2, 'U': 4, 'D': 8, 'A': 16, 'B': 32, 's': 64, 'S': 128}
EVENT_ACTIONS = ('count', 'replace_a')
COMPARE_RULES = ('all', 'until_original_stops')
TAPE_ITEM = re.compile(r'(?:([a-z_][a-z0-9_]*)\+)?(\d+):([RLUDABsS]+)(?::(\d+))?\Z')


def require(condition, message):
    if not condition:
        raise SetupError(message)


class Game:
    """One game pack's recipes and outputs."""

    def __init__(self, name, recipes=None, output=None, pack=None):
        self.name, self.root = name, KIT / 'games' / name
        pack = Path(pack) if pack else self.root / 'pack.json'
        require(pack.is_file(), f'unknown game {name!r}; see games/')
        self.pack = load(pack)
        self.recipes = Path(recipes).resolve() if recipes else self.root / 'footage'
        require((self.recipes / 'footage.json').is_file(), f'{self.recipes} has no footage.json')
        self.config = load(self.recipes / 'footage.json')
        self._validate_config()
        self.viewport = rectangle(self.pack.get('viewport'))
        self.layout = Layout.read(self.viewport, self.config.get('layout', {}))
        self.output = Path(output or os.environ.get('FOOTAGE_DIR') or DEFAULT_OUTPUT / name).resolve()

    def _validate_config(self):
        c = self.config
        require(c.get('schema') == 1, 'footage.json: unsupported schema')
        require(type(c.get('requires_execution_callback', False)) is bool,
                'footage.json: requires_execution_callback must be a boolean')
        colors = c.get('nes_colors')
        require(isinstance(colors, list) and len(colors) == 4 and len(set(colors)) == 4
                and all(type(x) is int and 0 <= x < 64 for x in colors),
                'footage.json: nes_colors must give four distinct NES palette indices, lightest shade first')
        events = c.get('events', {})
        require(isinstance(events, dict) and all(e.get('nes') in EVENT_ACTIONS for e in events.values()),
                'footage.json: each event needs an NES action: ' + ', '.join(EVENT_ACTIONS))
        for name, e in events.items():
            require(e['nes'] != 'replace_a' or isinstance(e.get('values'), str),
                    f'footage.json: event {name} must name the session list it takes values from')
        rules = c.get('compare', {})
        require(set(rules) <= set(events) and all(r in COMPARE_RULES for r in rules.values()),
                'footage.json: compare rules must name declared events and be one of ' + ', '.join(COMPARE_RULES))
        start = c.get('gameplay_start')
        if start is not None:
            check_event_anchor(start, events, 'footage.json: gameplay_start')
        require(events == {} or isinstance(c.get('interface'), str),
                'footage.json: interface must name the replay interface that bindings follow')
        extensions = c.get('extensions', {})
        require(isinstance(extensions, dict) and set(extensions) <= {'nes'}
                and isinstance(extensions.get('nes', []), list),
                'footage.json: extensions may name only a list of nes scripts')
        for ext in extensions.get('nes', []):
            script = ext.get('script') if isinstance(ext, dict) else None
            inside = (isinstance(script, str) and not Path(script).is_absolute()
                      and (self.recipes / script).resolve().is_relative_to(self.recipes.resolve()))
            require(inside and (self.recipes / script).is_file() and isinstance(ext.get('settings', {}), dict),
                    'footage.json: each nes extension needs a script in the recipe folder and optional settings')
        driver = c.get('gb_driver')
        require(driver is None or (isinstance(driver, str) and re.fullmatch(r'[A-Za-z_]\w*:[A-Za-z_]\w*', driver)),
                'footage.json: gb_driver must be module:Class, from the recipe folder or the pack\'s tools/ folder')

    @property
    def nes_colors(self):
        return self.config['nes_colors']

    @property
    def lcd(self):
        """NES picture rows and columns that hold the Game Boy picture."""
        return self.layout.lcd

    def session_names(self):
        return sorted(p.stem for p in (self.recipes / 'sessions').glob('*.json'))

    def session(self, name):
        path = self.recipes / 'sessions' / (name + '.json')
        require(path.is_file(), f'unknown session {name!r}; see {self.recipes / "sessions"}')
        s = load(path)
        require(s.get('name') == name, f'{path}: name must be {name!r}')
        require(s.get('kind') in ('controller', 'gameplay'), f'{path}: kind must be controller or gameplay')
        require(isinstance(s.get('allow_silent', False), bool), f'{path}: allow_silent must be true or false')
        parse_tape(s.get('menu_tape', ''))
        require(s.get('unavailable') is None or (isinstance(s['unavailable'], str) and s['unavailable']),
                f'{path}: unavailable must give the reason')
        if s['kind'] == 'controller':
            require(type(s.get('frames')) is int and s['frames'] > 0, f'{path}: frames must be a positive count')
        else:
            require('gameplay_start' in self.config, f'{name}: gameplay sessions need gameplay_start in footage.json')
            require(type(s.get('frames_after_start')) is int and s['frames_after_start'] > 0,
                    f'{path}: frames_after_start must be a positive count')
            require(isinstance(s.get('masks'), str) and s['masks'], f'{path}: masks must name the mask tape file')
            for event, spec in self.config['events'].items():
                if spec['nes'] == 'replace_a':
                    values = s.get(spec['values'])
                    require(isinstance(values, list) and all(type(v) is int and 0 <= v < 256 for v in values),
                            f"{path}: {spec['values']} must list the byte values for event {event}, "
                            '(an empty list means the event must not occur)')
            s['masks_path'] = self.recipes / 'sessions' / s['masks']
            require(s['masks_path'].is_file(), f'{path}: mask tape {s["masks"]} is missing')
        known = ['power_on'] + (['gameplay_start'] if s['kind'] == 'gameplay' else [])
        definitions = s.get('anchors', {})
        require(isinstance(definitions, dict), f'{path}: anchors must map names to screen anchors')
        for name, spec in definitions.items():
            require(re.fullmatch(r'[a-z_][a-z0-9_]*', name) and name not in known,
                    f'{path}: anchor name {name!r} is invalid or already defined')
            screen = spec.get('screen') if isinstance(spec, dict) and set(spec) == {'screen', 'after'} else None
            require(isinstance(screen, dict) and set(screen) == {'gb_frame'} and type(screen['gb_frame']) is int
                    and screen['gb_frame'] >= 1 and spec['after'] in known,
                    f'{path}: anchor {name} needs {{"screen": {{"gb_frame": N}}, "after": an earlier anchor}}')
            known.append(name)
        return s

    def nes_extensions(self):
        """The NES extension scripts (absolute paths) and their settings."""
        return [(self.recipes / ext['script'], ext.get('settings', {}))
                for ext in self.config.get('extensions', {}).get('nes', [])]

    def extension_files(self):
        """Files the extension settings name, relative to the recipe folder; takes depend on them."""
        out = {}
        for _, settings in self.nes_extensions():
            for key, value in settings.items():
                if isinstance(value, str) and (self.recipes / value).is_file():
                    out[f'{key}={value}'] = sha256(self.recipes / value)
        return out

    def masks(self, s):
        values = [int(x) for x in s['masks_path'].read_text().split()]
        require(len(values) >= s['frames_after_start'], f"{s['name']}: the mask tape is shorter than the session")
        require(all(0 <= v < 256 for v in values), f"{s['name']}: mask values must be 0-255")
        return values[:s['frames_after_start']]

    def recipe_sha256(self, s):
        files = [self.recipes / 'sessions' / (s['name'] + '.json')]
        if s['kind'] == 'gameplay':
            files.append(s['masks_path'])
        return {p.name: sha256(p) for p in files}

    def anchors(self, s):
        """The anchors a session defines: name -> definition.

        `power_on` is frame 0, so an offset from it is a frame number counted
        from 1 at power-on.
        """
        out = {'power_on': {'frame': 0}}
        if s['kind'] == 'gameplay':
            out['gameplay_start'] = self.config['gameplay_start']
        out.update(s.get('anchors', {}))
        return out

    def clips(self):
        require((self.recipes / 'clips.json').is_file(), f'{self.recipes} has no clips.json')
        out = load(self.recipes / 'clips.json')
        names = [c['clip'] for c in out]
        require(len(names) == len(set(names)), 'clips.json: clip names must be unique')
        return out

    def clip(self, name):
        for c in self.clips():
            if c['clip'] == name:
                return c
        raise SetupError(f'unknown clip {name!r}; see {self.recipes / "clips.json"}')

    def session_clips(self, session):
        return [c for c in self.clips() if c['session'] == session]

    def take_dir(self, session, machine):
        return self.output / 'takes' / session / machine


def allow_unavailable(s):
    """An unavailable session is captured only on request, and never delivered."""
    if s.get('unavailable') and os.environ.get('FOOTAGE_ALLOW_UNAVAILABLE') != '1':
        raise SetupError(f"{s['name']} is unavailable: {s['unavailable']} "
                         '(FOOTAGE_ALLOW_UNAVAILABLE=1 records it as a take that is never delivered)')
    return not s.get('unavailable')


def kit_state():
    """The kit commit a take was made with, and whether tracked files had changes."""
    def git(*args):
        result = subprocess.run(['git', '-C', str(KIT), *args], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None
    return {'kit_commit': git('rev-parse', 'HEAD'),
            'kit_tracked_changes': bool(git('status', '--porcelain', '--untracked-files=no'))}


def check_event_anchor(spec, events, where):
    require(isinstance(spec, dict) and spec.get('event') in events
            and type(spec.get('occurrence', 1)) is int and spec.get('occurrence', 1) >= 1
            and type(spec.get('plus', 0)) is int and spec.get('plus', 0) >= 0,
            f'{where} must name a declared event, an occurrence (from 1) and a non-negative offset')


def parse_tape(text):
    """Parse '[anchor+]frame:keys[:hold]' items; hold defaults to 3 frames."""
    items = []
    for item in filter(None, text.split(',')):
        m = TAPE_ITEM.match(item.strip())
        require(m, f'bad tape item {item!r}; expected [anchor+]frame:keys[:hold] with keys from {"".join(KEY_BITS)}')
        anchor, frame, keys, hold = m.groups()
        require(hold is None or int(hold) >= 1, f'bad tape item {item!r}: hold must be at least one frame')
        items.append((anchor or 'power_on', int(frame), keys, int(hold) if hold else 3))
    return items


def require_power_on_tape(session, items):
    """Input is applied during capture, where only power-on is known before gameplay starts."""
    others = sorted({anchor for anchor, *_ in items if anchor != 'power_on'})
    require(not others, f'{session}: tape items must count from power-on; not from ' + ', '.join(others))


def tape_mask(items, anchors, frame):
    """Controller mask on an absolute frame; each press starts its offset after its anchor."""
    mask = 0
    for anchor, start, keys, hold in items:
        require(anchor in anchors, f'tape anchor {anchor!r} is not resolved in this take')
        begin = anchors[anchor] + start
        if begin <= frame < begin + hold:
            for k in keys:
                mask |= KEY_BITS[k]
    return mask


def cut_frames(clip, machine, anchors):
    """First and last frame of a clip in one machine's take (frame 1 is power-on).

    A cut that would start before power-on starts at frame 1: an offset before an
    early screen cannot reach frames a machine never had.
    """
    cut = clip['cut'].get(machine, clip['cut'])
    points = []
    for end in ('from', 'to'):
        point = cut.get(end)
        require(isinstance(point, list) and len(point) == 2 and type(point[1]) is int,
                f"{clip['clip']}: cut needs from/to as [anchor, offset]")
        require(point[0] in anchors, f"{clip['clip']}: anchor {point[0]!r} is not resolved in the {machine} take")
        points.append(anchors[point[0]] + point[1])
    return max(1, points[0]), points[1]
