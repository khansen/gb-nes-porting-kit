#!/usr/bin/env python3
"""Read-only dependency checks; emulator execution belongs to game acceptance."""
import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from publication_policy import PACK_NAME
from rom_input import rom_path
from sameboy_input import library_path, boot_path

ROOT = Path(__file__).resolve().parents[2]
BUILD = 'Build and host tests'
ACCEPTANCE = 'Acceptance inputs'
SOURCE = 'Optional: building SameBoy from source'
FOOTAGE = 'Comparison footage (docs/FOOTAGE.md)'
SCOPES = ('tools', 'acceptance', 'footage')


@dataclass
class Check:
    group: str
    name: str
    status: str
    detail: str

    def required(self, scope):
        return (self.group == BUILD or (scope in ('acceptance', 'footage') and self.group == ACCEPTANCE)
                or (scope == 'footage' and self.group == FOOTAGE))


def tool(group, name, executable, hint, *, version=True, flag='--version'):
    path = shutil.which(str(Path(executable).expanduser()))
    if not path:
        return Check(group, name, 'MISSING', hint)
    if not version:
        return Check(group, name, 'OK', path+'; executable found, runtime capabilities unchecked')
    try:
        result = subprocess.run([path, flag], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, errors='replace', timeout=5)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(group, name, 'ERROR', path+'; version probe failed: '+str(error))
    if result.returncode:
        return Check(group, name, 'ERROR', path+'; '+flag+' failed; '+hint)
    lines = (result.stdout+result.stderr).strip().splitlines()
    return Check(group, name, 'OK', path+(' — '+lines[0] if lines else ''))


def library_check(path, *, execution=False):
    if not path.is_file():
        return Check(ACCEPTANCE, 'SameBoy library', 'MISSING',
                     str(path)+'; set SAMEBOY_LIB (docs/TESTING.md)')
    # Isolate library loading from doctor: a bad native library must fail this
    # check, not crash the whole command or hide subsequent diagnostics.
    try:
        result = subprocess.run([sys.executable, str(ROOT/'core/tools/check_sameboy.py'),
                                 '--library', str(path), *(['--execution'] if execution else [])], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, errors='replace', timeout=15)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(ACCEPTANCE, 'SameBoy library', 'ERROR', str(error))
    if result.returncode:
        message = (result.stderr or result.stdout).strip().splitlines()
        return Check(ACCEPTANCE, 'SameBoy library', 'ERROR',
                     message[-1] if message else 'library probe exited '+str(result.returncode))
    return Check(ACCEPTANCE, 'SameBoy library', 'OK',
                 str(path)+'; required exports available, runtime compatibility unchecked')


def footage_library_check(path):
    """The SameBoy library's audio-tap exports, probed in a separate process like library_check."""
    name = 'SameBoy audio tap'
    if not path.is_file():
        return Check(FOOTAGE, name, 'MISSING', str(path)+'; set SAMEBOY_LIB (docs/TESTING.md)')
    try:
        result = subprocess.run([sys.executable, str(ROOT/'core/tools/check_sameboy.py'), '--library', str(path),
                                 '--footage'], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                errors='replace', timeout=15)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(FOOTAGE, name, 'ERROR', str(error))
    if result.returncode:
        message = (result.stderr or result.stdout).strip().splitlines()
        return Check(FOOTAGE, name, 'ERROR', message[-1] if message else 'probe exited '+str(result.returncode))
    return Check(FOOTAGE, name, 'OK', 'sample-rate, sample-callback and debugger exports available')


def numpy_check():
    """NumPy for the footage tools, probed in this interpreter."""
    try:
        import numpy
    except ImportError:
        return Check(FOOTAGE, 'NumPy', 'MISSING', 'Install NumPy for '+sys.executable+'.')
    return Check(FOOTAGE, 'NumPy', 'OK', numpy.__version__)


def original_check(root, game):
    if not game:
        return Check(ACCEPTANCE, 'Original ROM', 'MISSING',
                     'Select GAME=<name> to validate GB_ROM against its pack.')
    if not PACK_NAME.fullmatch(game):
        raise ValueError('Invalid game name')
    pack_path = root/'games'/game/'pack.json'
    try:
        source = json.loads(pack_path.read_text())['source']
        size, digest = source['bytes'], source['sha256']
        if (type(size) is not int or size <= 0 or not isinstance(digest, str)
                or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest)):
            raise ValueError('invalid source identity')
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError('Cannot read game source identity from '+str(pack_path)+': '+str(error)) from error
    try:
        path = rom_path()
        if path.stat().st_size != size:
            raise ValueError('Original ROM size does not match the selected pack: '+str(path))
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('Original ROM SHA-256 does not match the selected pack: '+str(path))
    except (OSError, ValueError) as error:
        return Check(ACCEPTANCE, 'Original ROM', 'ERROR', str(error))
    return Check(ACCEPTANCE, 'Original ROM', 'OK', str(path)+'; size and SHA-256 verified')


def needs_execution(root, game):
    if not game or not PACK_NAME.fullmatch(game):
        return False
    path = root/'games'/game/'acceptance.json'
    if not path.is_file():
        return False
    try:
        manifest = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ValueError(f'Cannot read {path}: {error}') from error
    if not isinstance(manifest, dict) or type(manifest.get('requires_execution_callback', False)) is not bool:
        raise ValueError(f'{path}: requires_execution_callback must be a boolean')
    return manifest.get('requires_execution_callback', False)


def collect(root=ROOT, game=None, xasm='xasm'):
    checks = [Check(BUILD, 'Python', 'OK', sys.executable+' — '+platform.python_version())]
    for name, executable, hint in (
            ('Make', 'make', 'Install Make; see the selected game build instructions.'),
            ('Git', 'git', 'Install Git for hooks and host tests, including archive-based tests.'),
            ('XORcyst', xasm, 'Install xasm from https://github.com/khansen/xorcyst or set XASM.')):
        checks.append(tool(BUILD, name, executable, hint))
    checks.append(tool(ACCEPTANCE, 'FCEUX', os.environ.get('FCEUX_BIN') or 'fceux',
                       'Set FCEUX_BIN to the tested Lua-enabled build; see docs/TESTING.md.', version=False))
    checks.append(library_check(library_path(), execution=needs_execution(root, game)))
    boot = boot_path()
    try:
        valid_boot = boot.is_file() and boot.stat().st_size > 0
    except OSError:
        valid_boot = False
    checks.append(Check(ACCEPTANCE, 'DMG boot ROM', 'OK' if valid_boot else 'MISSING',
                        str(boot)+('; nonempty file, execution unchecked' if valid_boot
                                  else '; set SAMEBOY_BOOT (docs/TESTING.md)')))
    checks.append(original_check(root, game))
    for name, executable, hint, version in (
            ('Clang', 'clang', 'macOS build/relink recipe: install Xcode Command Line Tools.', True),
            ('RGBDS assembler', 'rgbasm', 'Boot ROM build: install RGBDS.', True),
            ('RGBDS linker', 'rgblink', 'Boot ROM build: install RGBDS.', True),
            ('RGBDS graphics', 'rgbgfx', 'Boot ROM build: install RGBDS.', True),
            ('cppp', 'cppp', 'Library headers: install https://github.com/LIJI32/cppp.', False)):
        checks.append(tool(SOURCE, name, executable, hint, version=version))
    checks.append(numpy_check())
    checks.append(footage_library_check(library_path()))
    for name, executable, flag in (('ffmpeg', 'ffmpeg', '-version'), ('ffprobe', 'ffprobe', '-version'),
                                   ('zstd', 'zstd', '--version')):
        checks.append(tool(FOOTAGE, name, executable, 'Install '+name+' and put it on PATH.', flag=flag))
    return checks


def report(checks, scope):
    for group in (BUILD, ACCEPTANCE, FOOTAGE, SOURCE):
        print('\n'+group+':')
        for check in checks:
            if check.group == group:
                required = 'required' if check.required(scope) else 'optional'
                print(f'  {check.status:7} {check.name} [{required}]: {check.detail}')
    failures = [c for c in checks if c.required(scope) and c.status != 'OK']
    print(f'\nDoctor {scope}: '+(f'{len(failures)} required check(s) failed.'
                                 if failures else 'required checks passed.'))
    print('No emulators were launched. This is not a game-acceptance result.')
    return int(bool(failures))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game')
    parser.add_argument('--xasm', default=os.environ.get('XASM') or 'xasm')
    parser.add_argument('--scope', choices=SCOPES, default='tools')
    args = parser.parse_args(argv)
    if args.scope != 'tools' and not args.game:
        parser.error(args.scope.capitalize()+' checks require GAME=<name> (or --game).')
    try:
        checks = collect(game=args.game, xasm=args.xasm)
    except ValueError as error:
        parser.exit(2, 'doctor: '+str(error)+'\n')
    return report(checks, args.scope)


if __name__ == '__main__':
    sys.exit(main())
