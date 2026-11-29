"""Validate the experimental hardware-only binding before starting an emulator."""
import hashlib
import json
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_rom(path, target):
    if target != {'region':'NTSC','mapper':0,'prg_bytes':32768,'chr_rom_bytes':8192,'cartridge_ram_bytes':0}:
        raise ValueError('hardware/0 currently supports only NTSC NROM-32 with CHR-ROM')
    data = Path(path).read_bytes()
    if len(data) < 16 or data[:4] != b'NES\x1a':
        raise ValueError('candidate is not an iNES ROM')
    if data[6] & 0x0e or data[7] or any(data[8:16]):
        raise ValueError('candidate needs plain iNES: no trainer, battery, four-screen mode or extensions')
    if data[6] >> 4 != target['mapper']:
        raise ValueError('candidate mapper does not match the pack')
    if data[4]*16384 != target['prg_bytes'] or data[5]*8192 != target['chr_rom_bytes']:
        raise ValueError('candidate PRG/CHR size does not match the pack')
    if len(data) != 16+target['prg_bytes']+target['chr_rom_bytes']:
        raise ValueError('candidate has truncated or extra ROM bytes')
    for offset in (0x7ffa, 0x7ffc, 0x7ffe):
        vector = int.from_bytes(data[16+offset:18+offset], 'little')
        if vector < 0x8000:
            raise ValueError('candidate interrupt/reset vector is outside PRG-ROM')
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
