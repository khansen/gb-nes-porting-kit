"""Shared explicit/environment/default SameBoy paths for host reference tests."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def library_path(value=None):
    return Path(value or os.environ.get('SAMEBOY_LIB') or
                ROOT/'build/sameboy-src/build/lib/libsameboy-capture.dylib').expanduser().resolve()


def boot_path(value=None):
    return Path(value or os.environ.get('SAMEBOY_BOOT') or
                ROOT/'build/sameboy-src/build/bin/BootROMs/dmg_boot.bin').expanduser().resolve()
