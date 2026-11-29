"""Validate the experimental semantic piece-choice binding, before emulation."""
import json
from pathlib import Path

from hardware_interface import digest, validate_rom

PIECES = ('I', 'O', 'T', 'J', 'L', 'S', 'Z')


def load_replay_binding(path, pack):
    path = Path(path).resolve()
    value = json.loads(path.read_text())
    keys = {'interface', 'pack', 'rom', 'sha256', 'events'}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError('replay binding requires exactly '+', '.join(sorted(keys)))
    if value['interface'] != 'tetris-replay/0' or value['pack'] != pack['id']:
        raise ValueError('unsupported replay interface or pack')
    if not isinstance(value['rom'], str) or not value['rom']:
        raise ValueError('binding ROM path must be a nonempty string')
    events = value['events']
    if not isinstance(events, dict) or set(events) != {'piece_choice', 'play_update'}:
        raise ValueError('piece_choice and play_update events are required')
    addresses = {}
    for name, event in events.items():
        if not isinstance(event, dict) or set(event) != {'pc'}:
            raise ValueError(name+' requires only a CPU pc')
        pc = event['pc']
        if type(pc) is not int or not 0x8000 <= pc < 0xfffa:
            raise ValueError(name+' pc must be in executable NROM PRG space')
        addresses[name] = pc
    if len(set(addresses.values())) != len(addresses):
        raise ValueError('event boundaries must be distinct')
    rom = (path.parent/value['rom']).resolve()
    if digest(rom) != value['sha256']:
        raise ValueError('binding ROM hash is stale or incorrect')
    validate_rom(rom, pack['target'])
    return rom, addresses
