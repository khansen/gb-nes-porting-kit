from stub_fixture import STUB
import hashlib
import json
"""Real Git commits exercise the installed pre-commit hook and alternate indexes."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class PublicationHookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'checkout with spaces'
        self.root.mkdir()
        self.env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
                        GIT_AUTHOR_NAME='Hook test', GIT_COMMITTER_NAME='Hook test',
                        GIT_AUTHOR_EMAIL='test@example.invalid', GIT_COMMITTER_EMAIL='test@example.invalid')
        self.git('init', '-q')
        shutil.copytree(ROOT/'.githooks', self.root/'.githooks')
        (self.root/'core/tools').mkdir(parents=True)
        for name in ('check_publication.py','check_reference_boundary.py','publication_policy.py','install_hooks.py'):
            shutil.copyfile(ROOT/'core/tools'/name, self.root/'core/tools'/name)
        shutil.copyfile(ROOT/'.gitignore', self.root/'.gitignore')
        (self.root/'example.asm').write_bytes(STUB)
        (self.root/'publication.json').write_text(json.dumps({'schema':1,'public_packs':{},'root_stubs':{'example.asm':hashlib.sha256(STUB).hexdigest()}}))
        self.write('README.md','Initial documentation\n')

    def git(self, *args, check=True):
        return subprocess.run(['git', '-c', 'commit.gpgsign=false', '-C', str(self.root), *args],
                              env=self.env, capture_output=True, text=True, check=check, timeout=10)

    def write(self, path, data):
        target = self.root/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data)

    def installer(self):
        return subprocess.run([sys.executable, str(self.root/'core/tools/install_hooks.py')],
                              env=self.env, capture_output=True, text=True, timeout=10)

    def initial_commit(self):
        result = self.installer()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.git('add', '.')
        result = self.git('commit', '-qm', 'Clean source')
        self.assertIn('Publication index check passed', result.stdout+result.stderr)

    def test_installed_hook_allows_source_and_blocks_force_added_rom_and_report(self):
        self.initial_commit()
        self.assertEqual(self.git('config','--local','--get','core.hooksPath').stdout.strip(), '.githooks')
        self.assertEqual(self.installer().returncode, 0)  # Idempotent.
        old = self.git('rev-parse','HEAD').stdout
        for path in ('build/game.nes','DESIGN_REVIEW.md'):
            self.write(path,'test fixture')
            self.git('add','-f',path)
            (self.root/path).unlink()  # Deletion from disk must not hide staging.
            result = self.git('commit','-qm','Must be rejected',check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(repr(path), result.stderr)
            self.assertEqual(self.git('rev-parse','HEAD').stdout, old)
            self.git('rm','--cached','--',path)
        self.write('README.md','Allowed documentation change\n')
        self.git('add','README.md')
        self.git('commit','-qm','Allowed change')

    def test_commit_only_checks_gits_temporary_index(self):
        self.initial_commit()
        self.write('game.nes','pending test fixture')
        self.git('add','game.nes')
        self.write('README.md','Partial documentation commit\n')
        result = self.git('commit','--only','-qm','Source only','--','README.md')
        self.assertIn('Publication index check passed',result.stdout+result.stderr)
        self.assertNotIn('game.nes',self.git('ls-tree','-r','--name-only','HEAD').stdout)
        self.assertIn('game.nes',self.git('ls-files').stdout)
        result = self.git('commit','-qm','Pending ROM',check=False)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("'game.nes'",result.stderr)

    def test_installer_preserves_existing_custom_and_default_hooks(self):
        self.git('config','--local','core.hooksPath','other-hooks')
        result = self.installer()
        self.assertNotEqual(result.returncode,0)
        self.assertIn('already selects another directory',result.stderr)
        self.assertEqual(self.git('config','--local','--get','core.hooksPath').stdout.strip(),'other-hooks')
        self.git('config','--local','--unset','core.hooksPath')
        hook = self.root/'.git/hooks/pre-push'
        hook.write_text('#!/bin/sh\nexit 0\n');hook.chmod(0o755)
        result = self.installer()
        self.assertNotEqual(result.returncode,0)
        self.assertIn('pre-push',result.stderr)
        self.assertEqual(hook.read_text(),'#!/bin/sh\nexit 0\n')
        self.assertEqual(self.git('config','--local','--get','core.hooksPath',check=False).returncode,1)

    def test_missing_checker_aborts_commit(self):
        self.initial_commit()
        (self.root/'core/tools/check_publication.py').unlink()
        self.write('README.md','Pending documentation\n')
        self.git('add','README.md')
        before = self.git('rev-parse','HEAD').stdout
        result = self.git('commit','-qm','Must fail without checker',check=False)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(self.git('rev-parse','HEAD').stdout,before)


if __name__ == '__main__':
    unittest.main()
