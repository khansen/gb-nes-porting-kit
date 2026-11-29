from stub_fixture import STUB
import hashlib
import json
"""Real commit/push hooks reject private content regardless of ref spelling."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]

class ReferenceBoundaryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'work';self.root.mkdir()
  self.remote=Path(self.tmp.name)/'remote.git'
  self.env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
  self.env.update(GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',GIT_AUTHOR_NAME='Guard test',
    GIT_COMMITTER_NAME='Guard test',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_EMAIL='test@example.invalid')
  self.git('init','-qb','master')
  subprocess.run(['git','init','--bare','-q',str(self.remote)],env=self.env,check=True)
  shutil.copytree(ROOT/'.githooks',self.root/'.githooks')
  (self.root/'core/tools').mkdir(parents=True)
  for n in ('check_reference_boundary.py','check_publication.py','publication_policy.py','install_hooks.py'):
   shutil.copyfile(ROOT/'core/tools'/n,self.root/'core/tools'/n)
  (self.root/'example.asm').write_bytes(STUB)
  (self.root/'publication.json').write_text(json.dumps({'schema':1,'public_packs':{},'root_stubs':{'example.asm':hashlib.sha256(STUB).hexdigest()}}))
  self.git('config','core.hooksPath','.githooks')
  self.git('add','.');self.git('commit','-qm','Public stub')
  self.git('remote','add','origin',str(self.remote));self.git('push','-q','origin','master')
  self.public=self.git('rev-parse','HEAD').stdout.strip()
 def git(self,*args,ok=True,input=None):
  p=subprocess.run(['git','-c','commit.gpgsign=false','-C',str(self.root),*args],env=self.env,input=input,
                   capture_output=True,text=True,timeout=20)
  if ok:self.assertEqual(p.returncode,0,p.stdout+p.stderr)
  return p
 def write(self,p,text):
  path=self.root/p;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)
 def private(self,root_source=False):
  self.git('switch','-qc','implementation')
  self.write('example.asm' if root_source else 'reference/example.asm','; PRIVATE TEST IMPLEMENTATION\nRTS\n')
  self.git('add','-A');self.git('commit','-qm','Private reference')
  return self.git('rev-parse','HEAD').stdout.strip()
 def reject(self,*args):
  before=subprocess.check_output(['git','--git-dir',str(self.remote),'show-ref'],env=self.env)
  p=self.git('push',*args,ok=False)
  self.assertNotEqual(p.returncode,0,p.stdout+p.stderr)
  self.assertIn('Reference boundary rejected',p.stderr)
  self.assertEqual(subprocess.check_output(['git','--git-dir',str(self.remote),'show-ref'],env=self.env),before)
 def test_nonstub_and_reference_paths_rejected_on_public_and_detached_indexes(self):
  for name in ('example.asm','reference/private.asm','games/example/reference/private.asm','src/example.asm'):
   self.write(name,'RTS\n');self.git('add',name)
   p=self.git('commit','-qm','Must not publish',ok=False)
   self.assertNotEqual(p.returncode,0);self.assertIn('Reference boundary rejected',p.stderr)
   self.git('reset','--hard',self.public)
  self.private();self.git('switch','--detach')
  self.write('README.md','change\n');self.git('add','README.md')
  self.assertNotEqual(self.git('commit','-qm','Detached private index',ok=False).returncode,0)
 def test_implementation_ref_and_branch_created_from_it_are_blocked(self):
  self.private();self.reject('origin','implementation')
  self.git('branch','innocent-name');self.reject('origin','innocent-name')
 def test_head_refspec_is_content_checked(self):
  self.private();self.reject('origin','HEAD:refs/heads/feature')
 def test_merge_cannot_launder_private_content(self):
  self.private();self.git('switch','master')
  self.git('-c','core.hooksPath=/dev/null','merge','--no-ff','-m','Merge private','implementation')
  self.reject('origin','master')
 def test_lightweight_and_annotated_tags_are_content_checked(self):
  self.private();self.git('tag','light');self.git('tag','-a','annotated','-m','private tag')
  self.reject('origin','light');self.reject('origin','annotated');self.reject('origin','--tags')
 def test_all_and_mirror_do_not_bypass_per_ref_inspection(self):
  self.private();self.reject('origin','--all');self.reject('origin','--mirror')
 def test_clean_tip_does_not_hide_private_history_or_deleted_reference_paths(self):
  self.private();self.git('rm','reference/example.asm');self.git('commit','-qm','Remove private tip')
  self.git('branch','clean-looking');self.reject('origin','clean-looking')
 def test_restoring_stub_does_not_hide_nonstub_ancestor(self):
  self.private(root_source=True);(self.root/'example.asm').write_bytes(STUB)
  self.git('add','example.asm');self.git('commit','-qm','Restore stub')
  self.git('branch','clean-looking');self.reject('origin','clean-looking')
 def test_deletion_and_public_tag_are_allowed(self):
  self.git('tag','-a','public-tag','-m','public')
  self.git('push','-q','origin','public-tag');self.git('push','-q','origin',':refs/tags/public-tag')
 def test_unmerged_and_worktree_contents_cannot_hide_index_blob(self):
  self.write('example.asm','RTS\n');self.git('add','example.asm')
  (self.root/'example.asm').write_bytes(STUB)
  (self.root/'publication.json').write_text(json.dumps({'schema':1,'public_packs':{},'root_stubs':{'example.asm':hashlib.sha256(STUB).hexdigest()}}))
  p=self.git('commit','-qm','Staged nonstub',ok=False)
  self.assertNotEqual(p.returncode,0)
 def test_private_work_branch_can_commit_but_cannot_push_or_hide_content(self):
  self.git('switch','-qc','private/pilot')
  self.write('reference/adapter.asm','; synthetic private feature\nRTS\n')
  self.git('add','reference/adapter.asm');self.git('commit','-qm','Private pilot')
  self.reject('origin','private/pilot')
  self.reject('origin','HEAD:refs/heads/feature')
  self.git('tag','pilot-tag');self.reject('origin','pilot-tag')
