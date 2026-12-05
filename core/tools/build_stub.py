#!/usr/bin/env python3
"""Package an empty build stub for its pack's NES target; this does not certify game behavior."""
import argparse
import json
from pathlib import Path

from nes_target import check_vectors, header


def package(payload, target):
    rom = header(target)+payload
    if len(payload) != target['prg_bytes']+target['chr_rom_bytes']:
        raise ValueError('stub must emit exactly the PRG-ROM and CHR-ROM of its pack target')
    check_vectors(rom, target)
    return rom


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--pack', type=Path, required=True, help='pack.json declaring the target')
    p.add_argument('payload', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    a.output.write_bytes(package(a.payload.read_bytes(), json.loads(a.pack.read_text())['target']))
    print('Built empty hardware stub; behavioral acceptance is still required.')
