"""Resolve explicit original-ROM input; consumers verify game identity."""

import argparse
import os
from pathlib import Path


def rom_path(value=None):
    """Use an explicit argument, otherwise GB_ROM; never guess a location."""
    value = os.environ.get("GB_ROM") if value is None else value
    if value is None or not str(value).strip():
        raise ValueError("Original ROM required: set GB_ROM=/path/to/original.gb "
                         "or supply --rom/--gb-rom.")
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Original ROM is not a file: {path}. "
                         "Set GB_ROM or supply --rom/--gb-rom with a valid file path.")
    return path


def cli_rom_path(parser, value=None):
    """Report a missing/invalid input as a CLI usage error."""
    try:
        return rom_path(value)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", help="Original ROM; otherwise use GB_ROM")
    cli_rom_path(parser, parser.parse_args().rom)
