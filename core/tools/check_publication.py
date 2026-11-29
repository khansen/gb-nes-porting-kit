#!/usr/bin/env python3
"""Reject local/generated artifacts in the current Git index, including staging.

Read-only: neither ignored working files nor earlier commits are changed.
This path/mode policy is not a content, secrets, licensing or history audit.
"""
import argparse
from dataclasses import dataclass
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
LOCAL_TREES = ('build', 'references', 'assets/generated')
PRIVATE_NAMES = {'review.md', 'report.md', 'followup.md'}
REVIEW_NAME = re.compile(r'(?:^|[_-])reviews?(?:[_-].*)?\.(?:md|txt|rst|html|json)$')
GENERATED_SUFFIXES = {
    '.gb', '.gbc', '.nes', '.chr', '.sav', '.bin',
    '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ppm',
    '.pal', '.rgb', '.rgba', '.wav', '.flac', '.mp3', '.ogg',
    '.o', '.obj', '.pyc', '.nl', '.fcs', '.state',
}
# These two generated files contain only the project's authored geometric bezel.
AUTHORED_BINARIES = {'assets/template/bezel_tiles.bin', 'assets/template/bezel_tilemap.bin'}


@dataclass(frozen=True)
class Entry:
    path: str
    mode: str
    stage: int


def forbidden_reason(path):
    """Reusable path policy for the index and the separate publication audit."""
    parts = PurePosixPath(path).parts
    if len(parts) >= 3 and parts[0] == 'games':
        path = '/'.join(parts[2:])
    if path.startswith('reference/'):
        path = path[len('reference')+1:]
    normalized = path.lower()
    parts = PurePosixPath(normalized).parts
    for prefix in LOCAL_TREES:
        if normalized == prefix or normalized.startswith(prefix + '/'):
            return 'local/generated directory'
    if any(part in PRIVATE_NAMES or REVIEW_NAME.search(part) for part in parts):
        return 'local review artifact'
    if PurePosixPath(normalized).suffix in GENERATED_SUFFIXES and path not in AUTHORED_BINARIES:
        return 'ROM, extracted binary, capture or build output'
    return None


def violations(entries):
    result = []
    for entry in entries:
        if entry.stage:
            reason = 'unresolved index conflict'
        elif entry.mode not in ('100644', '100755'):
            reason = 'symlink, submodule or other unsupported index mode'
        else:
            reason = forbidden_reason(entry.path)
        if reason:
            result.append((entry.path, reason))
    return sorted(set(result))


def read_index(repository, env=None):
    """Honor GIT_INDEX_FILE for disposable-index tests, never walk the worktree."""
    repository = Path(repository).resolve()
    def git(*args):
        try:
            return subprocess.run(['git', '-C', str(repository), *args], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  check=True).stdout
        except (OSError, subprocess.CalledProcessError) as error:
            detail = (error.stderr.decode(errors='replace').strip()
                      if isinstance(error, subprocess.CalledProcessError) else str(error))
            raise ValueError('cannot inspect Git index: ' + detail) from error
    # Do not silently inspect an enclosing checkout when run from an export.
    top = Path(os.fsdecode(git('rev-parse', '--show-toplevel').rstrip(b'\n'))).resolve()
    if top != repository:
        raise ValueError('expected a Git working-tree root; refusing to inspect its parent')
    entries = []
    for record in git('ls-files', '--full-name', '--stage', '-z').split(b'\0'):
        if not record:
            continue
        try:
            metadata, path = record.split(b'\t', 1)
            mode, _oid, stage = metadata.split()
            entries.append(Entry(os.fsdecode(path), mode.decode('ascii'), int(stage)))
        except (ValueError, UnicodeError) as error:
            raise ValueError('malformed Git index listing') from error
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=ROOT, help='Git working-tree root (default: this project)')
    parser.add_argument('--allow-source-archive', action='store_true',
                        help='skip only when no checkout metadata is present (host checks only)')
    args = parser.parse_args()
    if not args.repo.is_dir():
        print(f'Publication index check failed: directory does not exist: {args.repo}', file=sys.stderr)
        return 1
    marker = args.repo / '.git'
    if (args.allow_source_archive and not marker.exists() and not marker.is_symlink()
            and not os.environ.get('GIT_DIR') and not os.environ.get('GIT_WORK_TREE')):
        # An archive may live inside another checkout. Never inspect that parent.
        # A broken .git file/symlink or explicit Git configuration must fail closed.
        print('Publication index check skipped: source archive has no Git checkout. '
              'Standalone check-publication and commit hooks still require Git.')
        return 0
    try:
        entries = read_index(args.repo)
        rejected = violations(entries)
    except ValueError as error:
        print(f'Publication index check failed: {error}', file=sys.stderr)
        return 1
    if rejected:
        print('Publication index check failed:', file=sys.stderr)
        for path, reason in rejected:
            print(f'  {path!r}: {reason}', file=sys.stderr)
        print('Remove these paths from staging/tracking; local ignored copies may remain.', file=sys.stderr)
        return 1
    print(f'Publication index check passed: {len(entries)} paths; history and untracked files not inspected.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
