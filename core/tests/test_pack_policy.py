from stub_fixture import STUB
"""Game approval and source-archive boundaries."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from check_reference_boundary import check_archive
from publication_policy import PolicyError, load_policy
import test_reference_boundary as fixture
ROOT = fixture.ROOT


class PackPolicyTests(unittest.TestCase):
    def setUp(self):
        self.case = fixture.ReferenceBoundaryTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()

    def approve(self, name='sample'):
        policy = json.loads((self.case.root/'publication.json').read_text())
        policy['public_packs'][name] = {'stubs': {}}
        self.case.write('publication.json', json.dumps(policy))
        self.case.git('add', 'publication.json')

    def test_unapproved_pack_source_docs_and_recordings_are_rejected(self):
        for path in ('games/unapproved/main.asm', 'games/unapproved/oracle.py',
                     'games/unapproved/docs/readme.md', 'games/unapproved/inputs.json',
                     'Games/unapproved/hidden.py'):
            self.case.write(path, 'harmless fixture\n')
            self.case.git('add', path)
            result = self.case.git('commit', '-qm', 'Unapproved', ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('unapproved game pack', result.stderr)
            self.case.git('reset', '--hard', self.case.public)

    def test_approved_pack_and_exact_nested_stub_can_be_committed(self):
        self.approve()
        content = STUB
        policy = json.loads((self.case.root/'publication.json').read_text())
        policy['public_packs']['sample']['stubs']['games/sample/example.asm'] = hashlib.sha256(content).hexdigest()
        self.case.write('publication.json', json.dumps(policy))
        self.case.write('games/sample/example.asm', content.decode())
        self.case.git('add', '.')
        self.case.git('commit', '-qm', 'Reviewed sample pack')
        self.case.git('push', '-q', 'origin', 'master')
        self.case.write('games/sample/reference/main.asm', 'RTS\n')
        self.case.git('add', '.')
        self.assertNotEqual(self.case.git('commit', '-qm', 'Private nested path', ok=False).returncode, 0)

    def test_policy_is_read_from_index_not_unstaged_worktree(self):
        self.case.write('games/sample/oracle.py', '# fixture\n')
        self.case.git('add', 'games/sample/oracle.py')
        self.approve()
        self.case.git('reset', 'HEAD', '--', 'publication.json')
        self.assertNotEqual(self.case.git('commit', '-qm', 'Unstaged approval', ok=False).returncode, 0)
        self.case.git('add', 'publication.json')
        self.case.write('publication.json', 'malformed unstaged data')
        self.case.git('commit', '-qm', 'Index approval')

    def test_history_does_not_launder_deleted_or_renamed_unapproved_pack(self):
        self.case.git('switch', '-qc', 'implementation')
        self.case.write('games/unapproved/oracle.py', '# fixture\n')
        self.case.git('add', '.')
        self.case.git('commit', '-qm', 'Private pack')
        self.case.git('mv', 'games/unapproved/oracle.py', 'renamed.py')
        self.case.git('commit', '-qam', 'Rename pack out of tree')
        self.case.git('branch', 'innocent')
        self.case.reject('origin', 'innocent')
        self.case.git('tag', 'pack-tag')
        self.case.reject('origin', 'pack-tag')

    def test_archive_checks_private_and_pack_paths_without_git(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'publication.json').write_text(json.dumps({'schema':1,'public_packs':{},'root_stubs':{'example.asm':hashlib.sha256(STUB).hexdigest()}}))
            (root/'example.asm').write_bytes(STUB)
            (root/'build').mkdir()
            (root/'build/output.nes').write_bytes(b'local build output')
            check_archive(root)
            for path in ('reference', 'games/unapproved', 'nested/reference'):
                target = root/path
                target.mkdir(parents=True)
                with self.assertRaises(PolicyError):
                    check_archive(root)
                target.rmdir()
            (root/'example.asm').write_text('RTS\n')
            with self.assertRaisesRegex(PolicyError, 'non-stub'):
                check_archive(root)

    def test_invalid_policy_and_pack_stub_escape_are_rejected(self):
        good = json.loads((ROOT/'publication.json').read_text())
        for declaration in ({'public_packs': []}, {'schema': 2}, {'unknown': 1}):
            with self.assertRaises(PolicyError):
                load_policy(json.dumps(dict(good, **declaration)))
        good['public_packs']['sample'] = {'stubs': {'other.asm': '0'*64}}
        with self.assertRaises(PolicyError):
            load_policy(json.dumps(good))


    def test_pack_and_approval_can_be_retired_in_one_commit(self):
        self.approve()
        self.case.write('games/sample/requirements.md', 'reviewed public fixture\n')
        self.case.git('add', '.')
        self.case.git('commit', '-qm', 'Approve public pack')
        self.case.git('push', '-q', 'origin', 'master')
        self.case.git('rm', '-r', 'games/sample')
        policy = json.loads((self.case.root/'publication.json').read_text())
        del policy['public_packs']['sample']
        self.case.write('publication.json', json.dumps(policy))
        self.case.git('commit', '-qam', 'Retire pack and approval together')
        self.case.git('push', '-q', 'origin', 'master')


if __name__ == '__main__':
    unittest.main()
