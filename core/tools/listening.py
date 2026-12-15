"""Build a local NSF/GBS listening pair from a private driver layout. See docs/LISTENING.md."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from rom_input import rom_path


def number(name, value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{name} must be an integer in {minimum}..{maximum}')
    return value


def fields(obj, required, optional=()):
    if not isinstance(obj, dict):
        raise ValueError('expected a JSON object')
    missing, extra = set(required) - obj.keys(), obj.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f'missing keys {sorted(missing)}, unexpected keys {sorted(extra)}')


def metadata(title, artist, copyright):
    result = bytearray()
    for value in (title, artist, copyright):
        if not isinstance(value, str) or not value.isascii() or not value.isprintable() or len(value) > 31:
            raise ValueError('header strings must be at most 31 printable ASCII characters')
        result.extend(value.encode('ascii').ljust(32, b'\0'))
    return bytes(result)


def payload(spec, read, limit, entries):
    """Place file slices at payload offsets. Entry points must land on supplied bytes."""
    parts = spec['parts']
    if not isinstance(parts, list) or not parts:
        raise ValueError('parts must be a nonempty list')
    ranges = []
    for part in parts:
        fields(part, ('file', 'at'), ('offset', 'size'))
        name = part['file']
        if not isinstance(name, str) or not name:
            raise ValueError('part needs a file name')
        source = read(name)
        start = number('offset', part.get('offset', 0), 0, len(source) - 1)
        size = number('size', part.get('size', len(source) - start), 1, len(source) - start)
        at = number('at', part['at'], 0, limit - size)
        ranges.append((at, source[start:start + size]))
    data = bytearray()
    for at, block in sorted(ranges, key=lambda pair: pair[0]):
        if at < len(data):
            raise ValueError('overlapping parts')
        data.extend(bytes(at - len(data)))
        data.extend(block)
    for key, pos in entries.items():
        if not any(at <= pos < at + len(block) for at, block in ranges):
            raise ValueError(f'{key} points outside supplied data')
    return bytes(data)


def nsf(spec, read, count, info):
    """NTSC NSF v1, linear or eight initial 4 KiB page selectors."""
    fields(spec, ('load', 'init', 'play', 'parts'), ('period_us', 'banks'))
    load = number('NSF load', spec['load'], 0x8000, 0xffff)
    period = number('NSF period_us', spec.get('period_us', 16639), 1, 65535)
    banks = spec.get('banks', [0] * 8)
    if not isinstance(banks, list) or len(banks) != 8:
        raise ValueError('NSF banks must list eight pages')
    pages = bytes(number('NSF page', page, 0, 255) for page in banks)
    banked = any(pages)
    if banked and load != 0x8000:
        raise ValueError('banked NSF requires load 32768')
    entries = {}
    for key in ('init', 'play'):
        pos = number('NSF ' + key, spec[key], load, 0xffff) - load
        entries[key] = pages[pos >> 12] * 4096 + (pos & 4095) if banked else pos
    data = payload(spec, read, 256 * 4096 if banked else 65536 - load, entries)
    if banked:
        if max(pages) * 4096 >= len(data):
            raise ValueError('NSF selects a page beyond the payload')
        data += bytes(-len(data) % 4096)
    header = struct.pack('<5sBBBHHH96sH8sH6x', b'NESM\x1a', 1, count, 1, load,
                         spec['init'], spec['play'], info, period, pages, 19997)
    return header + data


def gbs(spec, read, count, info):
    """GBS v1. Bank 0 and the initial switchable bank occupy the first 32 KiB."""
    fields(spec, ('load', 'init', 'play', 'parts'), ('stack', 'tma', 'tac'))
    load = number('GBS load', spec['load'], 0x400, 0x7fff)
    stack = number('GBS stack', spec.get('stack', 0xfffe), 2, 0xffff)
    tma = number('GBS tma', spec.get('tma', 0), 0, 255)
    tac = number('GBS tac', spec.get('tac', 0), 0, 7)
    entries = {key: number('GBS ' + key, spec[key], load, 0x7fff) - load for key in ('init', 'play')}
    data = payload(spec, read, 256 * 16384 - load, entries)
    header = struct.pack('<3sBBBHHHHBB96s', b'GBS', 1, count, 1, load, spec['init'],
                         spec['play'], stack, tma, tac, info)
    return header + data


def build(config, pack, original):
    """Validate both sides before creating any output. Resolve parts beside the config."""
    recipe = json.loads(config.read_text(encoding='utf-8'))
    fields(recipe, ('pack', 'title', 'tracks', 'nsf', 'gbs'), ('artist', 'copyright'))
    if recipe['pack'] != pack['id']:
        raise ValueError('configuration names a different pack')
    source = pack['source']
    rom = original.read_bytes()
    if len(rom) != source['bytes'] or hashlib.sha256(rom).hexdigest() != source['sha256']:
        raise ValueError('original ROM differs from the pack')
    tracks = recipe['tracks']
    if not isinstance(tracks, list) or not 1 <= len(tracks) <= 255:
        raise ValueError('provide 1 to 255 tracks')
    if any(not isinstance(t, str) or not t.strip() or not t.isprintable() for t in tracks):
        raise ValueError('each track needs a printable name')
    names = ''.join(f'{i}\t{name}\n' for i, name in enumerate(tracks, 1))
    info = metadata(recipe['title'], recipe.get('artist', ''), recipe.get('copyright', ''))

    def local(name):
        return (config.parent / name).read_bytes()

    def gb_input(name):
        return rom if name == 'GB_ROM' else local(name)

    nes = nsf(recipe['nsf'], local, len(tracks), info)
    gb = gbs(recipe['gbs'], gb_input, len(tracks), info)
    if not any(p['file'] == 'GB_ROM' for p in recipe['gbs']['parts']):
        raise ValueError('GBS must include a part from GB_ROM')
    return {'driver.nsf': nes, 'driver.gbs': gb, 'tracks.txt': names.encode('utf-8')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pack', type=Path, required=True, help='public pack.json')
    parser.add_argument('--config', type=Path, required=True, help='private driver layout JSON')
    parser.add_argument('--gb-rom', help='original cartridge image, otherwise GB_ROM')
    parser.add_argument('--out', type=Path, required=True, help='new local output directory')
    args = parser.parse_args()
    try:
        files = build(args.config, json.loads(args.pack.read_text()), rom_path(args.gb_rom))
        args.out.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            path = args.out / name
            path.write_bytes(data)
            print(hashlib.sha256(data).hexdigest(), path)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
