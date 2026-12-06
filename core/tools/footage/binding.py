"""A candidate's binding: its NES ROM, the ROM's SHA-256 and the CPU address of each replay event."""
import json
from pathlib import Path

from footage.files import SetupError, sha256

KEYS = {'interface', 'pack', 'rom', 'sha256', 'events'}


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
    if not isinstance(value, dict) or set(value) != KEYS:
        raise SetupError(f'{path}: a binding has exactly these keys: ' + ', '.join(sorted(KEYS)))
    wanted = game.config.get('interface')
    if value['interface'] != wanted or value['pack'] != game.pack['id']:
        raise SetupError(f"{path}: expected interface {wanted!r} for pack {game.pack['id']!r}")
    events = value['events']
    declared = set(game.config.get('events', {}))
    if not isinstance(events, dict) or set(events) != declared:
        raise SetupError(f'{path}: events must be exactly: ' + ', '.join(sorted(declared)))
    addresses = {}
    for name, event in events.items():
        pc = event.get('pc') if isinstance(event, dict) and set(event) == {'pc'} else None
        if type(pc) is not int or not 0x8000 <= pc < 0xfffa:
            raise SetupError(f'{path}: {name} needs only a CPU pc in PRG space ($8000-$FFF9)')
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
