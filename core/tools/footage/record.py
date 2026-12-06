#!/usr/bin/env python3
"""Game Boy / NES comparison footage for one game pack. See docs/FOOTAGE.md.

Commands (each skips work that is complete and up to date unless --redo is given):
  check [SESSION ...]      check audio, input, events and pictures of recorded sessions
  deliver [CLIP ...]       cut, encode and verify clips into the library
  audit                    re-verify every delivered clip
  pages                    write the library index, browser page and contact sheets
  side-by-side [CLIP ...]  render and verify frame-paired comparison videos
  after-capture            every step above, in order
Without names, a command applies to every session or clip. Output goes to
build/footage/<game>/ unless FOOTAGE_DIR is set.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from footage.files import SetupError  # noqa: E402
from footage.media import require_tools  # noqa: E402
from footage.project import Game  # noqa: E402

COMMANDS = ('check', 'deliver', 'audit', 'pages', 'side-by-side', 'after-capture')
NO_NAMES = ('audit', 'pages', 'after-capture')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--game', required=True, help='game pack under games/')
    p.add_argument('--recipes', help="recipe folder (default: the pack's footage/ folder)")
    p.add_argument('command', choices=COMMANDS)
    p.add_argument('names', nargs='*')
    p.add_argument('--redo', action='store_true', help='replace existing output for the named items')
    a = p.parse_args(argv)
    try:
        if a.command in NO_NAMES and a.names:
            raise SetupError(f'{a.command} takes no names')
        game = Game(a.game, a.recipes)
        require_tools()
        every = a.command == 'after-capture'
        if a.command in ('check', 'after-capture'):
            from footage import checks
            names = a.names or game.session_names()
            for n in names:
                game.session(n)   # unknown names fail before any work starts
            failed = [n for n in names if not checks.check(game, n, a.redo)]
            if failed:
                raise SetupError('checks failed: ' + ', '.join(failed))
        clips = [] if a.command in ('check', 'audit', 'pages') else (a.names or [c['clip'] for c in game.clips()])
        for c in clips:
            game.clip(c)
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
    except SetupError as error:
        print('error:', error, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
