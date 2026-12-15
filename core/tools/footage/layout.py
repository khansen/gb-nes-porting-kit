"""Fixed comparison window inside a possibly wider NES presentation panel."""
from dataclasses import dataclass

from footage.files import SetupError
from footage.media import GB_SIZE, NES_SIZE

GB_W, GB_H = GB_SIZE
# Five columns per glyph, top pixel in bit 0. No host font or text filter needed.
FONT = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789- ', (
    '7e1111117e', '7f49494936', '3e41414122', '7f4141221c', '7f49494941', '7f09090901',
    '3e4149497a', '7f0808087f', '00417f4100', '204040403f', '7f08142241', '7f40404040',
    '7f020c027f', '7f0408107f', '3e4141413e', '7f09090906', '3e4151215e', '7f09192946',
    '2649494932', '01017f0101', '3f4040403f', '1f2040201f', '7f2018207f', '6314081463',
    '0304780403', '6151494543', '3e4549513e', '00427f4000', '6251494946', '2241494936',
    '1814127f10', '2745454539', '3e49494932', '0161190503', '3649494936', '264949493e',
    '0808080808', '0000000000'), strict=True))


def rectangle(rect):
    keys = ('x', 'y', 'width', 'height')
    if not isinstance(rect, dict) or set(rect) != set(keys) or any(type(v) is not int for v in rect.values()):
        raise SetupError('NES rectangle requires integer x, y, width and height')
    x, y, w, h = (rect[k] for k in keys)
    if not (x >= 0 and y >= 0 and GB_W <= w <= NES_SIZE[0] - x and GB_H <= h <= NES_SIZE[1] - y):
        raise SetupError('NES rectangle must fit the frame and contain at least 160x144 pixels')
    return x, y, w, h


@dataclass(frozen=True)
class Layout:
    nes: tuple[int, int, int, int]
    window: tuple[int, int]
    labels: tuple[str, str] | None

    @classmethod
    def read(cls, viewport, options):
        if not isinstance(options, dict) or options.keys() - {'nes', 'gb_window', 'labels'}:
            raise SetupError('layout accepts nes, gb_window and labels')
        panel = rectangle(options['nes']) if 'nes' in options else viewport
        x, y, w, h = panel
        if 'gb_window' in options:
            point = options['gb_window']
            if not isinstance(point, dict) or set(point) != {'x', 'y'} or any(type(v) is not int for v in point.values()):
                raise SetupError('gb_window requires integer x and y')
            left, top = point['x'], point['y']
        elif viewport[2:] == GB_SIZE:
            left, top = viewport[:2]
        else:
            raise SetupError('a wide pack viewport requires layout.gb_window')
        if not (x <= left <= x + w - GB_W and y <= top <= y + h - GB_H):
            raise SetupError('gb_window must fit completely inside the NES panel')
        labels = None
        if 'labels' in options:
            pair = options['labels']
            if not isinstance(pair, dict) or set(pair) != {'gb', 'nes'}:
                raise SetupError('labels requires gb and nes')
            labels = pair['gb'], pair['nes']
            for label, width in zip(labels, (GB_W, w)):
                if (not isinstance(label, str) or not label.strip() or len(label) * 6 - 1 > width
                        or any(char not in FONT for char in label)):
                    raise SetupError('labels must fit their panels and use A-Z, 0-9, spaces and hyphens')
        return cls(panel, (left, top), labels)

    def record(self):
        return {'nes': list(self.nes), 'gb_window': [*self.window, GB_W, GB_H],
                'labels': dict(zip(('gb', 'nes'), self.labels)) if self.labels else None}

    @property
    def lcd(self):
        x, y = self.window
        return slice(y, y + GB_H), slice(x, x + GB_W)

    @property
    def panel(self):
        x, y, w, h = self.nes
        return slice(y, y + h), slice(x, x + w)

    @property
    def header(self):
        return 12 if self.labels else 0

    @property
    def gb_top(self):
        return self.header + self.window[1] - self.nes[1]

    def size(self, scale):
        return (GB_W + self.nes[2]) * scale, (self.header + self.nes[3]) * scale

    def caption(self, width, name, offset):
        import numpy as np
        band = np.full((self.header, width, 3), 24, np.uint8)
        x = (width - (len(name) * 6 - 1)) // 2
        for char in name:
            for col, bits in enumerate(bytes.fromhex(FONT[char])):
                for row in range(7):
                    if bits & (1 << row):
                        band[2 + row, x + col] = 244
            x += 6
        band[-1, offset:offset + GB_W] = (90, 205, 222)
        return band

    def compose(self, gb, nes, gap=0):
        """One source pixel per output pixel. Align the GB rows with their NES counterparts."""
        import numpy as np
        width, height = self.size(1)
        right = GB_W + gap
        image = np.full((height, width + gap, 3), 24, np.uint8)
        image[self.gb_top:self.gb_top + GB_H, :GB_W] = gb
        image[self.header:, right:] = nes[self.panel]
        if self.labels:
            image[:self.header, :GB_W] = self.caption(GB_W, self.labels[0], 0)
            image[:self.header, right:] = self.caption(self.nes[2], self.labels[1], self.window[0] - self.nes[0])
        return image
