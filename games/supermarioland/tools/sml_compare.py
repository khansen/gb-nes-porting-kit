"""Compare two closed observations. Coordinates are absolute on each machine."""
from dataclasses import dataclass
from sml_observer import advance_mask

# DMG x, y, width, height, NES x, y
DEMO = {'title': (48, 32, 16, 8, 96, 80),
        'level': (96, 8, 24, 8, 144, 56),
        'terrain': (0, 112, 32, 24, 0, 160),
        'air': (28, 96, 32, 16, 28, 144)}
PLAY = {'hud': (0, 0, 160, 16, 48, 48),
        'world': (24, 96, 56, 40, 24, 144),
        'banner': (89, 133, 71, 11, 176, 168)}
# The NES banner search spans the lower-right 80 by 24 pixels.
NES_BANNER = (89, 133, 80, 24, 176, 168)


class Difference(ValueError):
    def __init__(self, field, frame, detail):
        self.field, self.frame = field, frame
        super().__init__(f'{field} at sample {frame}: {detail}')


def require(test, field, frame, detail):
    if not test:
        raise Difference(field, frame, detail)


def boxes(case, nes=False):
    if 'frames' in case:
        return DEMO
    return dict(PLAY, banner=NES_BANNER) if nes else PLAY


@dataclass
class Capture:
    rows: list
    images: dict
    first: int

    @classmethod
    def load(cls, case, folder, nes):
        rows = [tuple(map(int, line.split())) for line in
                (folder / 'samples.tsv').read_text().splitlines()]
        if any(len(row) != 4 for row in rows):
            raise ValueError('invalid sample columns')
        first = next((f for f, _, n, _ in rows if n), 1)
        rects = boxes(case, nes)
        raw = (folder / 'pixels.bin').read_bytes()
        stride = sum(w*h for _, _, w, h, _, _ in rects.values())
        images = {}
        offset = 0
        for key, (_, _, w, h, _, _) in rects.items():
            images[key] = [raw[i:i+w*h] for i in range(offset, len(raw), stride)]
            offset += w*h
        if len(raw) % stride:
            raise ValueError('partial video record')
        return cls(rows, images, first)

    def audit(self, case):
        play = 'after_entry' in case
        for frame, (number, mask, hits, bad) in enumerate(self.rows, 1):
            require(frame == number, 'video', frame, f'got sample {number}')
            require(not bad, 'owner', frame, 'mapper changed fixed window')
            if play and hits and frame == self.first:
                require(420 < frame <= 452, 'entry', frame, 'outside start window')
            expected = int(play and frame >= self.first)
            require(hits == expected, 'events', frame, f'{hits} instead of {expected}')
            want = advance_mask(case['buttons'], frame-self.first if play else frame)
            # Both drivers latch the pad before learning that this sample entered play.
            if play and frame <= self.first:
                want = 128 if 420 <= frame <= 422 else 0
            require(mask == want, 'input', frame, f'{mask} instead of {want}')
        end = self.first + case.get('after_entry', 0) if play else case['frames']
        require(len(self.rows) == end, 'length', len(self.rows), f'expected {end}')
        for key, images in self.images.items():
            require(len(images) == end-self.first+1, 'images', end, key)


def match(key, frame, expected, actual):
    if expected != actual:
        k = next(i for i in range(min(len(expected), len(actual)))
                 if expected[i] != actual[i])
        rect = (PLAY if key in PLAY else DEMO)[key]
        x, y = rect[4] + k % rect[2], rect[5] + k // rect[2]
        raise Difference(key, frame, f'NES ({x},{y}) expected {expected[k]}, saw {actual[k]}')


def intervals(images, pattern):
    start = None
    for frame, value in enumerate([*images, None], 1):
        if value == pattern and start is None:
            start = frame
        if value != pattern and start is not None:
            yield start, frame-start
            start = None


RESTART_SAMPLES = (940, 950, 958, 964, 978)


def check_no_jump(case, gb, nes):
    # Replay the same Start edges and withhold A on both machines.
    compare(case, gb, nes)
    for frame in RESTART_SAMPLES:
        require(gb.images['air'][frame-1] == gb.images['air'][939],
                'restart-control', frame, 'original moved without A')


def attract(case, gb, nes):
    cycle = not case['buttons']
    entries = [755, 2709, 4661, 6615] if cycle else [755, 916]
    title = gb.images['title'][399]
    titles = list(intervals(nes.images['title'], title))
    require(len(titles) == len(entries), 'title-count', len(nes.rows), str(titles))
    require(1 <= titles[0][0] <= 180, 'title', titles[0][0], 'boot')
    patterns = [gb.images['level'][i+7] for i in entries]
    require(len(set(patterns)) == (3 if cycle else 1), 'oracle', 0, 'level identity')
    runs = sorted((start, size, label) for label in set(patterns)
                  for start, size in intervals(nes.images['level'], label))
    require(len(runs) == len(entries), 'level-count', len(nes.rows), str(len(runs)))
    result = []
    for i, ((start, size), (visible, duration, label)) in enumerate(zip(titles, runs)):
        if cycle or i == 0:
            require(size in (640, 641), 'title-dwell', start, str(size))
        else:
            require(820 <= start <= 836 and 900 <= start+size <= 904,
                    'interrupt', start, 'Start failed to return and restart')
        gap = visible-start-size
        require(0 <= gap <= 24, 'load', visible, f'{gap} samples')
        match('level', visible, patterns[i], label)
        match('terrain', visible+8, gb.images['terrain'][entries[i]+7],
              nes.images['terrain'][visible+7])
        if i+1 < len(entries):
            require(0 <= titles[i+1][0]-visible-duration <= 16,
                    'return', visible+duration, 'missing return')
            if cycle:
                require(1280 <= duration <= 1312, 'demo-length', visible, str(duration))
            else:
                require(visible < 820 <= visible+duration <= 824, 'interrupt', 820, 'demo exit')
        else:
            require(visible+duration == len(nes.rows)+1 and duration >= 40,
                    'terminal', visible, 'last scene incomplete')
        result.append(dict(title=start, dwell=size, level=visible, duration=duration))
    if not cycle:
        air = gb.images['air']
        if any(mask & 16 for _, _, mask in case['buttons']):
            require(air[939] != air[957], 'oracle', 958, 'no original jump after Start')
        for frame in RESTART_SAMPLES:
            require(nes.images['air'][frame-1] == air[frame-1],
                    'restart-jump', frame, 'original jump patch differs')
    return {'scenes': result}


def count_words(area, glyph):
    # Match the exact five-letter shape anywhere inside the allowed margin.
    n = 0
    for y in range(17):
        for x in range(41):
            start = y*80+x
            if area[start:start+40] == glyph[:40] and all(
                    area[start+j*80:start+j*80+40] == glyph[j*40:(j+1)*40]
                    for j in range(1, 8)):
                n += 1
    return n


def gameplay(case, gb, nes):
    edges = case['buttons']
    jump, = (a for a, _, mask in edges if mask & 16)
    pause = [a for a, _, mask in edges if mask & 128]
    checks = [6, jump-4, jump+6, jump+9, jump+17, jump+37, case['after_entry']]
    # Compare the player, floor and sky, independent of the centered HUD split.
    frames = set(checks)
    if pause:
        on, off = pause
        frames.update(range(on+2, off))
        source = gb.images['banner'][on+3]
        glyph = b''.join(source[y*71+16:y*71+56] for y in range(8))
        require(len(set(glyph)) > 1, 'oracle', on, 'empty pause word')
    require(gb.images['world'][jump+9] != gb.images['world'][jump-4],
            'oracle', jump, 'no jump')
    require(gb.images['world'][jump+37] == gb.images['world'][jump-4],
            'oracle', jump+37, 'no landing')
    for k in sorted(frames):
        for field in ('hud', 'world'):
            match(field, nes.first+k, gb.images[field][k], nes.images[field][k])
        if pause:
            expected = int(on+2 <= k < off)
            actual = count_words(nes.images['banner'][k], glyph)
            require(expected == actual, 'banner', nes.first+k,
                    f'{actual} PAUSE words instead of {expected}')
    return dict(first=nes.first, polls=len(nes.rows)-nes.first+1, checkpoints=checks,
                sampled=len(frames),
                differing_offsets={key: [i for i, (left, right) in enumerate(
                    zip(gb.images[key], nes.images[key])) if left != right] for key in ('hud', 'world')})


def compare(case, gb, nes):
    gb.audit(case)
    nes.audit(case)
    if 'frames' in case:
        return attract(case, gb, nes)
    return gameplay(case, gb, nes)


def challenge(case, gb, nes):
    """Mutate a copy of a passing observation. Require the intended first failure."""
    passed = []
    compare(case, gb, nes)

    def reject(label, changed, field, frame):
        try:
            compare(case, gb, changed)
        except Difference as error:
            if (error.field, error.frame) != (field, frame):
                raise
            passed.append({'control': label, 'failure': str(error)})
        else:
            raise ValueError(f'{label} escaped comparison')

    def alter(key, index, new, label, field=None):
        data = nes.images[key].copy()
        if data[index] == new:
            raise ValueError(f'ineffective {label} mutation')
        data[index] = new
        changed = Capture(nes.rows, dict(nes.images, **{key: data}), nes.first)
        reject(label, changed, field or key, nes.first+index)

    if 'frames' in case:
        scenes = attract(case, gb, nes)['scenes']
        first = scenes[0]['level']
        index = first+7
        terrain = nes.images['terrain'][index]
        alter('terrain', index, bytes([terrain[0] ^ 1])+terrain[1:], 'terrain pixel')
        if case['buttons']:
            i = case['buttons'][0][0]-1
            rows = nes.rows.copy()
            f, mask, n, owner = rows[i]
            require(mask == 128, 'setup', f, 'missing Start')
            rows[i] = f, 0, n, owner
            reject('lost Start', Capture(rows, nes.images, 1), 'input', f)
            still = nes.images['air'][939]
            alter('air', 957, still, 'unresponsive restart', 'restart-jump')
            alter('air', 957, bytes([still[0] ^ 1])+still[1:], 'single changed pixel', 'restart-jump')
        else:
            # Replace a whole label run, preserving boundaries and number of runs.
            labels = nes.images['level'].copy()
            start, size = scenes[1]['level'], scenes[1]['duration']
            require(labels[first-1] != labels[start-1], 'setup', start, 'same level')
            labels[start-1:start-1+size] = [labels[first-1]] * size
            reject('wrong demo', Capture(nes.rows, dict(nes.images, level=labels), 1),
                   'level', start)
    else:
        f = nes.first+6
        i = f-1
        require(nes.rows[i] == (f, 0, 1, 0), 'setup', f, 'expected one neutral step')
        for label, count, owner, field in [('wrong owner', 1, 1, 'owner'),
                                           ('runs twice', 2, 0, 'events'),
                                           ('missed entry', 0, 0, 'events')]:
            rows = nes.rows.copy()
            rows[i] = f, 0, count, owner
            reject(label, Capture(rows, nes.images, nes.first), field, f)
        hud = nes.images['hud'][6]
        alter('hud', 6, b''.join(hud[k+1:k+160]+hud[k:k+1] for k in range(0,len(hud),160)),
              'shift HUD')
        jump = next(a for a, _, m in case['buttons'] if m == 16)
        air = nes.images['world'][jump+9]
        k = next(i for i, (u,v) in enumerate(zip(air, nes.images['world'][jump-4])) if u != v)
        alter('world', jump+9, air[:k]+bytes([air[k]^1])+air[k+1:], 'jump pixel')
        if case['buttons'][0][2] == 128:
            on, off = [a for a, _, m in case['buttons'] if m == 128]
            alter('banner', jump-4, nes.images['banner'][on+3], 'stale PAUSE')
            k = next(k for k in range(on+3, off-1) if all(
                frames[k-1] == frames[k] for frames in nes.images.values()))
            i = nes.first+k-1
            reject('lost repeated frame', Capture(nes.rows[:i]+nes.rows[i+1:],
                   nes.images, nes.first), 'video', i+1)
    return passed
