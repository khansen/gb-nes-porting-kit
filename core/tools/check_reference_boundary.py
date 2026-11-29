#!/usr/bin/env python3
"""Check publication boundaries; private scan data stays on a private branch."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from publication_policy import (POLICY_PATH, PolicyError, check_file, check_path,
                                load_policy, private_path)
from check_publication import forbidden_reason

ROOT = Path(__file__).resolve().parents[2]
PRIVATE_BRANCH = 'implementation'
PRIVATE_WORK_PREFIX = 'private/'
ZERO = re.compile(r'0+')
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')


class BoundaryError(PolicyError):
    pass


def git(repo, *args, missing=False):
    result = subprocess.run(['git', '-C', str(repo), *args], capture_output=True)
    if result.returncode and not missing:
        raise BoundaryError(result.stderr.decode(errors='replace').strip() or 'Git inspection failed')
    return result.stdout if result.returncode == 0 else None


def policy_at(repo, revision, historical=False):
    return load_policy(git(repo, 'show', revision + ':' + POLICY_PATH, missing=True), historical=historical)


def private_branch(name):
    return name == PRIVATE_BRANCH or name.startswith(PRIVATE_WORK_PREFIX)


def check_index(repo):
    branch = git(repo, 'symbolic-ref', '--quiet', '--short', 'HEAD', missing=True)
    if branch and private_branch(branch.decode().strip()):
        return
    policy = policy_at(repo, '')
    for item in filter(None, git(repo, 'ls-files', '--stage', '-z').split(b'\0')):
        meta, path = item.split(b'\t', 1)
        mode, oid, stage = meta.split()
        name = path.decode('utf-8', errors='surrogateescape')
        if stage != b'0':
            raise BoundaryError('unmerged index entry: ' + repr(name))
        check_file(name, mode.decode(), lambda: git(repo, 'cat-file', 'blob', oid.decode()), policy)


def check_commit(repo, oid):
    policy = policy_at(repo, oid, historical=True)
    present = set()
    for item in filter(None, git(repo, 'ls-tree', '-r', '-z', oid).split(b'\0')):
        meta, path = item.split(b'\t', 1)
        mode, kind, blob = meta.split()
        name = path.decode('utf-8', errors='surrogateescape')
        present.add(name)
        check_file(name, mode.decode(), lambda: git(repo, 'cat-file', 'blob', blob.decode()), policy)
        reason = forbidden_reason(name)
        if reason:
            raise BoundaryError(f'{oid}: {reason}: {name!r}')
    # Check touched paths too: deleting private content doesn't erase its history.
    touched = git(repo, 'diff-tree', '--root', '-m', '--no-commit-id', '--name-only', '-r', '-z', oid)
    parents = git(repo, 'rev-list', '--parents', '-n', '1', oid).decode().split()[1:]
    for path in filter(None, touched.split(b'\0')):
        name = path.decode('utf-8', errors='surrogateescape')
        if name in present:
            check_path(name, policy)
        else:
            # A removed pack is governed by the policy that owned its bytes.
            # Private-path checks still apply, and ancestors are scanned too.
            owners = [parent for parent in parents
                      if git(repo, 'ls-tree', '-z', parent, '--', name)]
            for parent in owners:
                check_path(name, policy_at(repo, parent, historical=True))
            if not owners:
                check_path(name, policy)



def check_push(repo, remote_name, remote_url, lines):
    inspected = set()
    for line in lines.splitlines():
        parts = line.split()
        if len(parts) != 4:
            raise BoundaryError('malformed pre-push ref record')
        local_ref, new, remote_ref, old = parts
        if not OID.fullmatch(new) or not OID.fullmatch(old):
            raise BoundaryError('malformed object identity')
        if ZERO.fullmatch(new):
            continue
        if any(ref.startswith('refs/heads/'+PRIVATE_WORK_PREFIX) for ref in (local_ref,remote_ref)):
            raise BoundaryError('private work branches cannot be pushed; integrate into implementation locally')
        if local_ref == f'refs/heads/{PRIVATE_BRANCH}' or remote_ref == f'refs/heads/{PRIVATE_BRANCH}':
            raise BoundaryError('implementation is private and cannot be pushed')
        commit = git(repo, 'rev-parse', '--verify', new + '^{commit}', missing=True)
        if commit is None:
            raise BoundaryError('only commit-bearing refs may be pushed (including tags)')
        tip = commit.decode().strip()
        if tip not in inspected:
            check_commit(repo, tip)
            inspected.add(tip)
        args = ['rev-list', tip]
        if not ZERO.fullmatch(old):
            old_commit = git(repo, 'rev-parse', '--verify', old + '^{commit}', missing=True)
            if old_commit:
                args += ['--not', old_commit.decode().strip()]
        for oid in git(repo, *args).decode().splitlines():
            if oid not in inspected:
                check_commit(repo, oid)
                inspected.add(oid)
    return len(inspected)


def check_archive(repo):
    """Check source boundaries without following links or an enclosing index."""
    policy = load_policy((repo / POLICY_PATH).read_bytes())
    excluded = {'build', 'references', '.venv', '__pycache__'}
    for directory, dirs, files in os.walk(repo, followlinks=False):
        relative = Path(directory).relative_to(repo)
        for name in list(dirs):
            path = relative / name
            if name == '__pycache__' or (relative == Path('.') and name in excluded):
                dirs.remove(name)
                continue
            check_path(path.as_posix(), policy)
            if (repo / path).is_symlink():
                raise BoundaryError('source archive directory symlink: ' + str(path))
        for name in files:
            path = relative / name
            target = repo / path
            mode = ('120000' if target.is_symlink()
                    else '100755' if target.stat().st_mode & 0o111 else '100644')
            check_file(path.as_posix(), mode, target.read_bytes, policy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=ROOT)
    parser.add_argument('--allow-source-archive', action='store_true')
    parser.add_argument('--push', nargs=2, metavar=('REMOTE', 'URL'))
    args = parser.parse_args()
    try:
        metadata = args.repo / '.git'
        top = git(args.repo, 'rev-parse', '--show-toplevel', missing=True)
        if (not metadata.exists() and not metadata.is_symlink()
                and not os.environ.get('GIT_DIR') and not os.environ.get('GIT_WORK_TREE')
                and (top is None or Path(top.decode().strip()).resolve() != args.repo.resolve())):
            if args.allow_source_archive and not args.push:
                check_archive(args.repo)
                print('Source archive boundary passed (no Git history available).')
                return 0
            raise BoundaryError('expected a Git working-tree root')
        if top is None or Path(top.decode().strip()).resolve() != args.repo.resolve():
            raise BoundaryError('cannot inspect checkout metadata')
        if args.push:
            count = check_push(args.repo, *args.push, sys.stdin.read())
            print(f'Public reference-boundary check passed ({count} commits inspected).')
        else:
            check_index(args.repo)
            print('Reference index boundary passed.')
    except (PolicyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print('Reference boundary rejected: ' + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
