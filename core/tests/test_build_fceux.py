"""The FCEUX build script pins upstream, applies each kit patch once and refuses other changes."""
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import build_fceux
import fceux_process

GIT = ['git', '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false',
       '-c', 'core.autocrlf=false']


class PatchSetTests(unittest.TestCase):
    def test_upstream_commit_is_pinned_exactly(self):
        self.assertRegex(build_fceux.COMMIT, r'^[0-9a-f]{40}$')

    def test_patches_are_ordered_and_touch_only_upstream_sources(self):
        names = [p.name for p in build_fceux.patches()]
        self.assertEqual(names, sorted(names))
        self.assertTrue(names and all(re.match(r'^\d{4}-[a-z0-9-]+\.patch$', n) for n in names))
        for p in build_fceux.patches():
            files = build_fceux.patched_files(p)
            self.assertTrue(files and all(f.startswith('src/') for f in files), p.name)

    def test_file_names_come_from_headers_not_hunk_lines(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / 'x.patch'
            fake.write_text('diff --git a/src/a.cpp b/src/a.cpp\n--- a/src/a.cpp\n+++ b/src/a.cpp\n'
                            '@@ -1,1 +1,2 @@\n int a;\n+++ b/not_a_file.cpp\n')
            self.assertEqual(build_fceux.patched_files(fake), ['src/a.cpp'])

    def test_missing_git_is_a_clear_error(self):
        with patch('build_fceux.shutil.which', return_value=None), \
                patch('sys.stderr', new_callable=io.StringIO) as stderr:
            self.assertEqual(build_fceux.main([]), 2)
            self.assertIn('Git is not on PATH', stderr.getvalue())

    def test_configure_command_carries_the_tested_options(self):
        command = build_fceux.configure_command('cmake', Path('/s'), Path('/b'), '/opt/homebrew')
        for option in ('-DQT6=ON', '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_PREFIX_PATH=/opt/homebrew'):
            self.assertIn(option, command)
        self.assertNotIn('-DCMAKE_PREFIX_PATH=None', build_fceux.configure_command('cmake', Path('/s'), Path('/b'), None))

    @unittest.skipUnless(os.environ.get('FCEUX_SOURCE'), 'set FCEUX_SOURCE to an unmodified upstream checkout')
    def test_patches_apply_to_the_pinned_upstream_commit(self):
        source = Path(os.environ['FCEUX_SOURCE'])
        self.assertEqual(subprocess.run(['git', '-C', str(source), 'rev-parse', 'HEAD'], capture_output=True,
                                        text=True).stdout.strip(), build_fceux.COMMIT)
        for p in build_fceux.patches():
            subprocess.run(['git', '-C', str(source), 'apply', '--check', str(p)], check=True)


class PrepareSourceTests(unittest.TestCase):
    """prepare_source on a small local repository standing in for upstream."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        root = Path(self.dir.name)
        self.source, patches = root / 'source', root / 'patches'
        (self.source / 'src').mkdir(parents=True)
        patches.mkdir()
        (self.source / 'src/engine.cpp').write_bytes(b'int a;\r\nint b;\r\n')   # CRLF, like upstream files
        (self.source / 'src/other.cpp').write_text('int c;\n')
        subprocess.run(['git', 'init', '-q', str(self.source)], check=True)
        subprocess.run(GIT + ['-C', str(self.source), 'add', '.'], check=True)
        subprocess.run(GIT + ['-C', str(self.source), 'commit', '-q', '-m', 'base'], check=True)
        (self.source / 'src/engine.cpp').write_bytes(b'int a;\r\nint added;\r\nint b;\r\n')
        diff = subprocess.run(['git', '-C', str(self.source), 'diff'], capture_output=True, check=True).stdout
        (patches / '0001-add.patch').write_bytes(diff)
        subprocess.run(['git', '-C', str(self.source), 'checkout', '-q', '--', '.'], check=True)
        head = subprocess.run(['git', '-C', str(self.source), 'rev-parse', 'HEAD'], capture_output=True,
                              text=True, check=True).stdout.strip()
        self.patches = [patch.object(build_fceux, 'COMMIT', head), patch.object(build_fceux, 'PATCH_DIR', patches)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.dir.cleanup()

    def test_applies_once_then_recognises_the_applied_patch(self):
        self.assertEqual(build_fceux.prepare_source(self.source), [('0001-add.patch', 'applied')])
        self.assertIn(b'int added;\r\n', (self.source / 'src/engine.cpp').read_bytes())
        self.assertEqual(build_fceux.prepare_source(self.source), [('0001-add.patch', 'already applied')])

    def refused(self):
        with self.assertRaises(build_fceux.BuildError):
            build_fceux.prepare_source(self.source)

    def reset(self):
        subprocess.run(['git', '-C', str(self.source), 'reset', '-q', '--hard'], check=True)
        subprocess.run(['git', '-C', str(self.source), 'clean', '-q', '-fd'], check=True)

    def test_refuses_unrelated_changes_and_other_commits(self):
        (self.source / 'src/other.cpp').write_text('int changed;\n')
        self.refused()
        self.reset()
        with patch.object(build_fceux, 'COMMIT', '0' * 40), self.assertRaises(build_fceux.BuildError):
            build_fceux.prepare_source(self.source)

    def test_refuses_extra_edits_inside_a_patched_file(self):
        engine = self.source / 'src/engine.cpp'
        engine.write_bytes(b'int rogue;\r\n' + engine.read_bytes())          # before patching
        self.refused()
        self.reset()
        build_fceux.prepare_source(self.source)
        engine.write_bytes(engine.read_bytes() + b'int rogue;\r\n')          # after patching, unstaged
        self.refused()
        subprocess.run(['git', '-C', str(self.source), 'add', 'src/engine.cpp'], check=True)   # and staged
        self.refused()

    def test_refuses_untracked_and_staged_files(self):
        (self.source / 'src/extra.h').write_text('int extra;\n')
        self.refused()
        subprocess.run(['git', '-C', str(self.source), 'add', 'src/extra.h'], check=True)
        self.refused()


class IsolatedSettingsTests(unittest.TestCase):
    def test_runner_presets_language_and_skips_settings_migration(self):
        with tempfile.TemporaryDirectory() as d:
            rom, script = Path(d) / 'c.nes', Path(d) / 'c.lua'
            rom.write_bytes(b'NES')
            script.write_text('')
            run = Path(d) / 'run'
            run.mkdir()
            with patch('fceux_process.shutil.which', return_value='/bin/fceux'), \
                    patch('fceux_process.subprocess.Popen', side_effect=OSError('not launched')):
                with self.assertRaises(OSError):
                    fceux_process.run('fceux', rom, script, run)
            settings = (run / 'home/.config/TasEmulators.org/fceux.ini').read_text()
            self.assertIn('NativeSettingsMigrated=true', settings)
            self.assertIn('Language=en', settings)


if __name__ == '__main__':
    unittest.main()
