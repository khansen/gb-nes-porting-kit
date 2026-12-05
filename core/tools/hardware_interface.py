"""Validate the experimental hardware-only binding before starting an emulator."""
import hashlib
import json
from pathlib import Path

from nes_target import check_image


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_rom(path, target):
    data = Path(path).read_bytes()
    check_image(data, target)
    return data


def load_binding(path, pack):
    path = Path(path).resolve()
    binding = json.loads(path.read_text())
    if not isinstance(binding,dict) or set(binding) != {'interface','pack','rom','sha256'}:
        raise ValueError('binding requires exactly interface, pack, rom, sha256')
    if binding['interface'] != 'hardware/0' or binding['pack'] != pack['id']:
        raise ValueError('unsupported interface version or pack')
    if not isinstance(binding['rom'], str) or not binding['rom']:
        raise ValueError('binding ROM path must be a nonempty string')
    rom = (path.parent/binding['rom']).resolve()
    if digest(rom) != binding['sha256']:
        raise ValueError('binding ROM hash is stale or incorrect')
    validate_rom(rom, pack['target'])
    return rom
