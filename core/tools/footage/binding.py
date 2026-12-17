"""A candidate's binding: its NES ROM, the ROM's SHA-256 and the CPU address of each replay event.

A pack whose footage.json declares no events (controller input only) accepts a
binding without events, such as the kit's ROM-only hardware/0 binding. Event
addresses are CPU addresses, so the code they mark must not be bank-switched.
"""
import json
from pathlib import Path

from footage.files import SetupError, sha256

KEYS = {'interface', 'pack', 'rom', 'sha256'}


def load(game, path):
    """Validate a binding against the game's footage.json and pack; return (rom path, {event: pc})."""
    from hardware_interface import validate_rom
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise SetupError(f'binding not found: {path}')
    try:
        value = json.loads(path.read_text())
    except ValueError as error:
        raise SetupError(f'{path}: not JSON ({error})') from None
    declared = set(game.config.get('events', {}))
    keys = KEYS | {'events'} if declared else KEYS
    if not isinstance(value, dict) or not keys <= set(value) <= KEYS | {'events'}:
        raise SetupError(f'{path}: a binding has exactly these keys: ' + ', '.join(sorted(keys)))
    wanted = game.config.get('interface')
    if not wanted:
        raise SetupError("footage.json must name the interface its bindings follow ('interface')")
    if value['interface'] != wanted or value['pack'] != game.pack['id']:
        raise SetupError(f"{path}: expected interface {wanted!r} for pack {game.pack['id']!r}")
    events = value.get('events', {})
    if not isinstance(events, dict) or set(events) != declared:
        raise SetupError(f'{path}: events must be exactly: ' + (', '.join(sorted(declared)) or 'none'))
    addresses = {}
    for name, event in events.items():
        pc = event.get('pc') if isinstance(event, dict) and set(event) == {'pc'} else None
        minimum = game.config['events'][name].get('min_pc', 0x8000)
        if type(minimum) is not int or not 0x8000 <= minimum < 0xfffa:
            raise SetupError(f'footage.json: invalid min_pc for {name}')
        if type(pc) is not int or not minimum <= pc < 0xfffa:
            raise SetupError(f'{path}: {name} needs only a CPU pc in PRG space (${minimum:04X}-$FFF9)')
        addresses[name] = pc
    if len(set(addresses.values())) != len(addresses):
        raise SetupError(f'{path}: event addresses must be distinct')
    if not isinstance(value['rom'], str) or not value['rom']:
        raise SetupError(f'{path}: rom must be a path')
    rom = (path.parent / value['rom']).resolve()
    if not rom.is_file() or sha256(rom) != value['sha256']:
        raise SetupError(f'{path}: the ROM is missing or its SHA-256 differs from the binding')
    try:
        validate_rom(rom, game.pack['target'])
    except ValueError as error:
        raise SetupError(f'{rom}: {error}') from None
    return rom, addresses
