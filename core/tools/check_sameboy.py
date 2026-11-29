#!/usr/bin/env python3
"""Check that the selected SameBoy shared library exposes the capture API."""
import argparse
import ctypes
from pathlib import Path
from sameboy_input import library_path

REQUIRED = ('alloc', 'init', 'dealloc', 'load_rom', 'load_boot_rom',
            'set_pixels_output', 'set_palette', 'set_rgb_encode_callback',
            'set_turbo_mode', 'set_emulate_joypad_bouncing', 'set_key_mask',
            'run_frame', 'random_seed', 'get_registers', 'set_read_memory_callback')


def check(library):
    try:
        loaded = ctypes.CDLL(str(Path(library).resolve()))
    except OSError as error:
        raise ValueError('Cannot load SameBoy library; see docs/TESTING.md: '+str(error)) from error
    missing = ['GB_'+name for name in REQUIRED if not hasattr(loaded, 'GB_'+name)]
    if missing:
        raise ValueError('SameBoy library is missing exports: '+', '.join(missing)+
                         '. On macOS relink libsameboy.a with -Wl,-all_load; see docs/TESTING.md.')
    return loaded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library')
    args = parser.parse_args()
    try:
        check(library_path(args.library))
    except ValueError as error:
        parser.exit(1, str(error)+'\n')
    print('SameBoy capture and CPU-observation exports are available.')


if __name__ == '__main__':
    main()
