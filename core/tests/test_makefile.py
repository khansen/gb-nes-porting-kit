"""Project selection must be explicit without coupling shared tools to a game."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class GameSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copyfile(ROOT/'Makefile', self.root/'Makefile')
        game = self.root/'games/example'
        game.mkdir(parents=True)
        (game/'build.mk').write_text('.PHONY: game-build acceptance\ngame-build acceptance:\n\t@touch selected\n')
        self.env = {key: value for key, value in os.environ.items()
                    if key not in ('GAME','MAKEFLAGS','MAKEOVERRIDES','MFLAGS')}

    def make(self, *args):
        return subprocess.run(['make', *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True, timeout=10)

    def test_default_and_game_targets_require_selection(self):
        for args in ((), ('all',), ('acceptance',), ('stub',), ('GAME=',)):
            with self.subTest(args=args):
                result = self.make(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Select a game with GAME=<name>', result.stderr)
                self.assertFalse((self.root/'selected').exists())
                self.assertFalse((self.root/'build').exists())

    def test_explicit_game_build_and_acceptance_dispatch(self):
        for args in (('GAME=example',), ('acceptance','GAME=example')):
            with self.subTest(args=args):
                result = self.make(*args)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                self.assertTrue((self.root/'selected').exists())
                (self.root/'selected').unlink()

    def test_doctor_forwards_explicit_paths_scope_and_game(self):
        import shlex
        result = self.make('-n', 'doctor', 'GAME=example',
                           'XASM=/custom tools/xasm', 'DOCTOR_SCOPE=acceptance')
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        command = next(line for line in result.stdout.splitlines() if 'core/tools/doctor.py' in line)
        args = shlex.split(command)
        self.assertEqual(args[args.index('--game')+1], 'example')
        self.assertEqual(args[args.index('--xasm')+1], '/custom tools/xasm')
        self.assertEqual(args[args.index('--scope')+1], 'acceptance')
        self.assertFalse((self.root/'selected').exists())

    def test_footage_requires_a_game_and_forwards_inputs(self):
        import shlex
        self.assertIn('Select a game with GAME=<name>', self.make('footage').stderr)
        def command(*args):
            # Exercise the directory messages that recursive GNU Make can emit.
            result = self.make('-n', '--print-directory', 'footage', 'GAME=example', *args)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            output = result.stdout.replace('\\\n', ' ')
            recipes = [line for line in output.splitlines() if 'core/tools/footage/record.py' in line]
            self.assertEqual(len(recipes), 1, result.stdout)
            return shlex.split(recipes[0])
        args = command('BINDING=build/candidate.json', 'GB_ROM=/roms/original game.gb', 'FOOTAGE=check boot')
        self.assertIn('GB_ROM=/roms/original game.gb', args)
        self.assertEqual(args[args.index('--game')+1], 'example')
        self.assertEqual(args[args.index('--binding')+1], 'build/candidate.json')
        self.assertEqual(args[-2:], ['check', 'boot'])
        self.assertEqual(command()[-1], 'all')

    def test_unknown_multiple_and_pattern_selections_are_rejected(self):
        for game in ('absent','../example','%','example absent'):
            with self.subTest(game=game):
                result = self.make('GAME='+game)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Unknown GAME', result.stderr)
                self.assertFalse((self.root/'selected').exists())

    def test_shared_targets_need_no_game_even_without_any_packs(self):
        shutil.rmtree(self.root/'games')
        for target in ('doctor','check','install-hooks','check-publication',
                       'check-checkout-publication','bezel','verify-bezel'):
            with self.subTest(target=target):
                result = self.make('-n',target)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                self.assertNotIn('selected',result.stdout)
