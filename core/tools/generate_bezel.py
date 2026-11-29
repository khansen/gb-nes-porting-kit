#!/usr/bin/env python3
"""Build project-authored bezel tiles/packets from geometric source data.

No ROM, screenshot, font, previous tile atlas or external artwork is an input.
The viewport is clipped out of every rectangle and never appears in a packet.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAMES = ('bezel_tiles.bin', 'bezel_tilemap.bin')
MAX_TILES = 74


def generate(spec):
    if (spec['schema'] != 1 or spec['canvas'] != [256, 240]
            or spec['viewport'] != [48, 32, 160, 144] or spec['body_index'] != 3):
        raise ValueError('bezel canvas/viewport/body contract changed')
    palette = [int(c.removeprefix('$'), 16) for c in spec['palette']]
    if len(palette) != 4 or palette[0] != 0x0f or any(c not in range(64) for c in palette):
        raise ValueError('bezel needs four NES colors with universal black at index zero')
    pixels = bytearray([3]) * (256*240)
    for rectangle in spec['rectangles']:
        left, top, right, bottom = rectangle['bounds']
        color = rectangle['index']
        if not (0 <= left < right <= 256 and 0 <= top < bottom <= 240 and color in range(4)):
            raise ValueError('invalid bezel rectangle')
        for y in range(top, bottom):
            for x in range(left, right):
                if not (48 <= x < 208 and 32 <= y < 176):
                    pixels[y*256+x] = color
    patterns = [bytes([255])*16]
    cells = []
    for ty in range(30):
        for tx in range(32):
            pattern = bytes(sum(((pixels[(ty*8+y)*256+tx*8+x] >> plane) & 1) << (7-x)
                                for x in range(8)) for plane in range(2) for y in range(8))
            if pattern not in patterns:
                patterns.append(pattern)
            cells.append(patterns.index(pattern))
    if len(patterns) > MAX_TILES:
        raise ValueError(f'bezel exceeds {MAX_TILES}-tile replacement budget: {len(patterns)}')
    packets = bytearray()
    for row in range(30):
        column = 0
        while column < 32:
            if cells[row*32+column] == 0:
                column += 1
                continue
            start = column
            while column < 32 and cells[row*32+column] != 0:
                column += 1
            values = bytes(cells[row*32+start:row*32+column])
            address = 0x2000+row*32+start
            repeat = len(set(values)) == 1
            packets.extend((address >> 8, address & 255, len(values) | (64 if repeat else 0)))
            packets.extend(values[:1] if repeat else values)
    return dict(zip(NAMES, (b''.join(patterns), bytes(packets))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT/'assets/template/bezel.json')
    parser.add_argument('--output', type=Path, default=ROOT/'assets/template')
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    files = generate(json.loads(args.source.read_text()))
    if args.verify:
        for name, data in files.items():
            if (args.output/name).read_bytes() != data:
                raise ValueError('stale bezel asset '+name+'; run make bezel')
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (args.output/name).write_bytes(data)
    print(f'Bezel: {len(files[NAMES[0]])//16}/{MAX_TILES} tiles, {len(files[NAMES[1]])} packet bytes')
    for name, data in files.items():
        print(name, hashlib.sha256(data).hexdigest())


if __name__ == '__main__':
    main()
