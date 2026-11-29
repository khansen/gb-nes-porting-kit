from stub_fixture import STUB
import hashlib
import json
"""Publication policy exercised against real, disposable Git indexes."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'core/tools'))
import check_publication as guard


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'repository with spaces'
        self.root.mkdir()
        self.env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
        self.git('init', '-q')
        self.git('read-tree', '--empty')
        self.original_index = (self.root/'.git/index').read_bytes()
        self.index = Path(self.temp.name)/'disposable.index'
        shutil.copyfile(self.root/'.git/index', self.index)
        self.env['GIT_INDEX_FILE'] = str(self.index)
        self.oid = self.git('hash-object', '-w', '--stdin', data=b'authored test fixture\n').decode().strip()

    def git(self, *args, data=None):
        return subprocess.run(['git', '-C', str(self.root), *args], input=data,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=self.env, check=True).stdout

    def stage(self, path, mode='100644'):
        # No corresponding file is created: the guard must read the index.
        self.git('update-index', '--add', '--cacheinfo', f'{mode},{self.oid},{path}')

    def run_guard(self, repo=None, *args):
        return subprocess.run([sys.executable, str(ROOT/'core/tools/check_publication.py'),
                               '--repo', str(repo or self.root), *args], env=self.env,
                              capture_output=True, text=True, timeout=10)

    def tearDown(self):
        self.assertEqual((self.root/'.git/index').read_bytes(), self.original_index)

    def test_authored_sources_and_bezel_pass_without_touching_local_files(self):
        for path in ('example.asm','tools/generator.py','tests/data/hashes.json',
                     'docs/ASSET_PROVENANCE.md',*guard.AUTHORED_BINARIES):
            self.stage(path)
        for path in ('build/test.nes','references/another/source.asm','LOCAL_NOTES.md'):
            file = self.root/path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b'local only')
        before = self.index.read_bytes()
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('6 paths', result.stdout)
        self.assertEqual(self.index.read_bytes(), before)
        self.assertEqual((self.root/'build/test.nes').read_bytes(), b'local only')

    def test_forbidden_staged_paths_are_rejected_even_when_absent_on_disk(self):
        paths = ('build/output.inc','references/new-source/main.asm',
                 'games/example/assets/generated/title.inc',
                 'DESIGN_REVIEW.md','docs/design-review.md','docs/REPORT.md',
                 'docs/FOLLOWUP.md','original.GB','game.gbc','game.nes','tiles.chr',
                 'copied.bin','capture.png','audio.wav','save.sav','capture.rgb',
                 'build/odd name\twith newline\n.asm','References/hidden.asm')
        for path in paths: self.stage(path)
        before = self.index.read_bytes()
        actual = dict(guard.violations(guard.read_index(self.root, self.env)))
        self.assertEqual(set(actual), set(paths))
        result = self.run_guard()
        self.assertNotEqual(result.returncode, 0)
        for path in paths: self.assertIn(repr(path), result.stderr)
        self.assertEqual(self.index.read_bytes(), before)

    def test_staged_removal_and_rename_follow_the_proposed_tree(self):
        self.stage('plan.md')
        self.assertEqual(self.run_guard().returncode, 0)
        self.git('update-index', '--force-remove', 'plan.md')
        self.stage('DESIGN_REVIEW.md')
        self.assertNotEqual(self.run_guard().returncode, 0)
        self.git('update-index', '--force-remove', 'DESIGN_REVIEW.md')
        self.stage('docs/plan.md')
        self.assertEqual(self.run_guard().returncode, 0)

    def test_symlinks_submodules_and_conflicts_require_resolution(self):
        self.stage('external', '160000')
        self.stage('linked', '120000')
        records = ''.join(f'100644 {self.oid} {stage}\tconflicted.asm\n' for stage in (1,2,3))
        self.git('update-index', '--index-info', data=records.encode())
        actual = dict(guard.violations(guard.read_index(self.root, self.env)))
        self.assertEqual(set(actual), {'external','linked','conflicted.asm'})
        self.assertIn('conflict', actual['conflicted.asm'])
        self.assertNotEqual(self.run_guard().returncode, 0)

    def test_git_failures_and_wrong_repository_are_not_successes(self):
        directory = Path(self.temp.name)/'no-git'
        directory.mkdir()
        result = self.run_guard(directory)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('cannot inspect Git index', result.stderr)
        child = self.root/'export'
        child.mkdir()
        self.assertNotEqual(self.run_guard(child).returncode, 0)
        with mock.patch.object(guard.subprocess, 'run', side_effect=OSError('git unavailable')):
            with self.assertRaisesRegex(ValueError, 'cannot inspect Git index'):
                guard.read_index(self.root)

    def test_host_check_allows_archives_but_standalone_guard_remains_strict(self):
        # Test both a standalone archive and one nested in a checkout whose
        # index must not be consulted. Use the actual Makefile entry points.
        self.stage('forbidden.nes')
        for root in (Path(self.temp.name)/'archive', self.root/'nested-archive'):
            root.mkdir()
            (root/'core/tools').mkdir(parents=True)
            shutil.copyfile(ROOT/'Makefile', root/'Makefile')
            shutil.copyfile(ROOT/'core/tools/check_publication.py', root/'core/tools/check_publication.py')
            shutil.copyfile(ROOT/'core/tools/check_reference_boundary.py', root/'core/tools/check_reference_boundary.py')
            shutil.copyfile(ROOT/'core/tools/publication_policy.py', root/'core/tools/publication_policy.py')
            (root/'publication.json').write_text(json.dumps({'schema':1,'public_packs':{},'root_stubs':{'example.asm':hashlib.sha256(STUB).hexdigest()}}))
            (root/'example.asm').write_bytes(STUB)
            env = {k:v for k,v in self.env.items()
                   if k not in ('MAKEFLAGS', 'MAKEOVERRIDES', 'MFLAGS', 'GAME')}
            for target, success in (('check-checkout-publication', True), ('check-publication', False)):
                result = subprocess.run(['make', '-C', str(root), target, f'PYTHON={sys.executable}'],
                                        env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
                if success:
                    self.assertIn('source archive has no Git checkout', result.stdout)
            dry_run = subprocess.run(['make', '-C', str(root), '-n', 'check',
                                      '-o', 'build/example.nes', '-o', 'check-style'],
                                     env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(dry_run.returncode, 0, dry_run.stderr)
            self.assertLess(dry_run.stdout.index('--allow-source-archive'),
                            dry_run.stdout.index('-m unittest'))

    def test_archive_option_does_not_bypass_checkout_or_broken_metadata(self):
        self.assertEqual(self.run_guard(None, '--allow-source-archive').returncode, 0)
        self.stage('forbidden.nes')
        self.assertNotEqual(self.run_guard(None, '--allow-source-archive').returncode, 0)
        root = Path(self.temp.name)/'broken-checkout'
        self.assertNotEqual(self.run_guard(root, '--allow-source-archive').returncode, 0)
        root.mkdir()
        for kind in ('file', 'directory', 'symlink'):
            marker = root/'.git'
            if kind == 'file': marker.write_text('gitdir: nonexistent\n')
            elif kind == 'directory': marker.mkdir()
            else: marker.symlink_to(root/'missing-metadata')
            result = self.run_guard(root, '--allow-source-archive')
            self.assertNotEqual(result.returncode, 0, kind)
            self.assertNotIn('skipped', result.stdout)
            if kind == 'directory': marker.rmdir()
            else: marker.unlink()
        with mock.patch.dict(self.env, {'GIT_DIR': str(root/'missing-metadata')}):
            self.assertNotEqual(self.run_guard(root, '--allow-source-archive').returncode, 0)

    def test_project_ignore_rules_cover_all_references_and_generated_trees(self):
        (self.root/'.gitignore').write_bytes((ROOT/'.gitignore').read_bytes())
        paths = ('references/upstream/source.asm','games/example/assets/generated/test.inc',
                 'games/example/reference/source.asm','games/example/build/test.inc',
                 'DESIGN_REVIEW.md','docs/design-review.md','build/rom.nes')
        result = self.git('check-ignore', '--stdin', '-z', data=b'\0'.join(p.encode() for p in paths)+b'\0')
        self.assertEqual(set(result.rstrip(b'\0').split(b'\0')), {p.encode() for p in paths})
        # Local excludes, unlike the checked-in .gitignore, do not travel.
        with (self.root/'.git/info/exclude').open('a') as output:
            output.write('\n/LOCAL_NOTES.md\n')
        self.assertEqual(self.git('check-ignore', 'LOCAL_NOTES.md').strip(), b'LOCAL_NOTES.md')


if __name__ == '__main__':
    unittest.main()
