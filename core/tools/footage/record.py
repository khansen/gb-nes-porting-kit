#!/usr/bin/env python3
"""Game Boy / NES comparison footage for one game pack. See docs/FOOTAGE.md.

Commands (each skips work that is complete and up to date unless --redo is given):
  tools                    check every input and print where output goes
  nes [SESSION ...]        record sessions on the NES candidate in FCEUX (needs --binding)
  gb [SESSION ...]         record sessions on the original game in SameBoy
  check [SESSION ...]      check audio, input, events and pictures of recorded sessions
  deliver [CLIP ...]       cut, encode and verify clips into the library
  audit                    re-verify every delivered clip
  pages                    write the library index, browser page and contact sheets
  side-by-side [CLIP ...]  render and verify frame-paired comparison videos
  after-capture            check, deliver, audit, pages and side-by-side, in order
  all                      nes and gb, then after-capture
Without names, a command applies to every session or clip. Inputs come from
FCEUX_BIN, GB_ROM, SAMEBOY_LIB and SAMEBOY_BOOT. Output goes to
build/footage/<game>/ unless FOOTAGE_DIR is set.
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from footage.files import SetupError, sha256  # noqa: E402
from footage.media import require_tools  # noqa: E402
from footage.project import Game  # noqa: E402

COMMANDS = ('tools', 'nes', 'gb', 'check', 'deliver', 'audit', 'pages', 'side-by-side', 'after-capture', 'all')
NO_NAMES = ('tools', 'audit', 'pages', 'after-capture', 'all')
CAPTURE = ('tools', 'nes', 'gb', 'all')


def capture_inputs(game, binding, need_nes, need_gb):
    """Resolve and check the inputs a capture command uses, before any capture starts."""
    found = {}
    if need_gb:
        from rom_input import rom_path
        from sameboy_input import boot_path, library_path
        from check_sameboy import check as check_sameboy
        from footage.gb import check_library
        try:
            gb_rom = rom_path()
        except ValueError as error:
            raise SetupError(str(error)) from None
        source = game.pack['source']
        if gb_rom.stat().st_size != source['bytes'] or sha256(gb_rom) != source['sha256']:
            raise SetupError(f'GB_ROM is not the original ROM this pack is pinned to ({game.name})')
        found['gb_rom'] = gb_rom
        found['sameboy_lib'], found['sameboy_boot'] = library_path(), boot_path()
        try:
            check_sameboy(found['sameboy_lib'], execution=game.config.get('requires_execution_callback', False))
        except ValueError as error:
            raise SetupError(str(error)) from None
        check_library(found['sameboy_lib'])
        if not found['sameboy_boot'].is_file():
            raise SetupError(f"SameBoy boot ROM not found: {found['sameboy_boot']}; set SAMEBOY_BOOT")
    if need_nes:
        fceux = shutil.which(os.environ.get('FCEUX_BIN') or 'fceux')
        if not fceux:
            raise SetupError('FCEUX not found; build it with core/tools/build_fceux.py and set FCEUX_BIN')
        found['fceux'] = Path(fceux).resolve()
        if not binding:
            raise SetupError('NES capture needs --binding (or FOOTAGE_BINDING) naming the candidate binding')
        from footage import binding as bindings
        found['rom'], found['events'] = bindings.load(game, binding)
    return found


def plan(game, command, names):
    """The sessions and clips a command covers, all validated before any work starts.

    Without names, unavailable sessions and their clips are skipped.
    """
    session_command = command in ('nes', 'gb', 'check')
    clip_command = command in ('deliver', 'side-by-side')
    named = session_command and names
    sessions = [n for n in ((names if session_command else []) or game.session_names())
                if named or not game.session(n).get('unavailable')]
    for n in sessions:
        game.session(n)
    clips = []
    if clip_command or command in ('after-capture', 'all', 'tools'):
        named = clip_command and names
        clips = [c for c in ((names if clip_command else []) or [c['clip'] for c in game.clips()])
                 if named or not game.session(game.clip(c)['session']).get('unavailable')]
    return sessions, clips


def skipped(game):
    """Unavailable sessions and their reasons."""
    return {n: game.session(n)['unavailable'] for n in game.session_names() if game.session(n).get('unavailable')}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--game', required=True, help='game pack under games/')
    p.add_argument('--recipes', help="recipe folder (default: the pack's footage/ folder)")
    p.add_argument('--binding', default=os.environ.get('FOOTAGE_BINDING'), help='candidate binding JSON')
    p.add_argument('command', choices=COMMANDS)
    p.add_argument('names', nargs='*')
    p.add_argument('--redo', action='store_true', help='replace existing output for the named items')
    a = p.parse_args(argv)
    try:
        if a.command in NO_NAMES and a.names:
            raise SetupError(f'{a.command} takes no names')
        game = Game(a.game, a.recipes)
        require_tools()
        sessions, clips = plan(game, a.command, a.names)
        found = {}
        if a.command in CAPTURE:
            found = capture_inputs(game, a.binding, a.command != 'gb', a.command != 'nes')
        if a.command == 'tools':
            for key, value in found.items():
                print(f'{key:13s} {value}')
            print(f'{"output":13s} {game.output}')
            return 0
        if a.command in ('nes', 'all'):
            from footage import nes
            for n in sessions:
                nes.record(game, n, found['rom'], found['events'], found['fceux'], a.redo)
        if a.command in ('gb', 'all'):
            from footage import gb
            for n in sessions:
                gb.record(game, n, found['gb_rom'], found['sameboy_lib'], found['sameboy_boot'], a.redo)
        every = a.command in ('after-capture', 'all')
        if a.command == 'check' or every:
            from footage import checks
            failed = [n for n in sessions if not checks.check(game, n, a.redo)]
            if failed:
                raise SetupError('checks failed: ' + ', '.join(failed))
        if a.command == 'deliver' or every:
            from footage import deliver
            for c in clips:
                deliver.deliver(game, c, a.redo)
        if a.command in ('audit', 'pages') or every:
            from footage import library
            if a.command == 'audit' or every:
                library.audit(game)
            if a.command == 'pages' or every:
                library.pages(game)
        if a.command == 'side-by-side' or every:
            from footage import side_by_side
            for c in clips:
                side_by_side.make(game, c, a.redo)
        unavailable = skipped(game) if not a.names and a.command != 'tools' else {}
        if unavailable:
            print(f'Skipped {len(unavailable)} unavailable session(s):', file=sys.stderr)
            for n, why in unavailable.items():
                print(f'  {n}: {why}', file=sys.stderr)
    except SetupError as error:
        print('error:', error, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
