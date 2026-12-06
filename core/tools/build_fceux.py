#!/usr/bin/env python3
"""Build the tested FCEUX: upstream 2.8.0 at a pinned commit plus the patches in core/fceux/.

See docs/TESTING.md#fceux-for-automation. The script clones upstream into build/fceux/source
(or --source). It accepts the checkout only at the pinned commit, either unmodified or with
exactly the kit patches applied, then builds with CMake and prints the executable's path and
SHA-256.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = 'https://github.com/TASEmulators/fceux.git'
COMMIT = 'c40fcf6319cf5e03cf39e4295e553045e695c22c'   # tag v2.8.0; build the commit, since tags have moved
PATCH_DIR = ROOT / 'core/fceux'
CMAKE_OPTIONS = ['-DQT6=ON', '-DPUBLIC_RELEASE=1', '-DCMAKE_BUILD_TYPE=Release',
                 '-DCMAKE_DISABLE_FIND_PACKAGE_Qt6Qml=TRUE', '-DCMAKE_DISABLE_FIND_PACKAGE_Qt6UiTools=TRUE']


class BuildError(RuntimeError):
    pass


def patches():
    return sorted(PATCH_DIR.glob('*.patch'))


def patched_files(patch):
    """Source paths a patch changes, read from file headers only (never from hunk lines)."""
    files, in_header = [], False
    for line in patch.read_bytes().decode().splitlines():
        line = line.rstrip('\r')
        if line.startswith('diff --git '):
            in_header = True
        elif line.startswith('@@'):
            in_header = False
        elif in_header and line.startswith('+++ b/'):
            files.append(line[6:])
    return files


# Upstream stores some files with CRLF line endings. Line-ending conversion from
# the operator's Git configuration would change them, so it is always off here.
GIT = ['git', '-c', 'core.autocrlf=false', '-c', 'core.safecrlf=false']


def git(source, *args, check=True, env=None):
    result = subprocess.run([*GIT, '-C', str(source), *args], capture_output=True, text=True, env=env)
    if check and result.returncode:
        raise BuildError(f'git {" ".join(args)} failed: {result.stderr.strip()}')
    return result


def patched_tree(source):
    """The tree of the pinned commit with every kit patch applied, built in a scratch index."""
    with tempfile.TemporaryDirectory() as scratch:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(scratch) / 'index'))
        git(source, 'read-tree', COMMIT, env=env)
        for patch in patches():
            if git(source, 'apply', '--cached', str(patch), check=False, env=env).returncode:
                raise BuildError(f'{patch.name} does not apply to the pinned commit')
        return git(source, 'write-tree', env=env).stdout.strip()


def prepare_source(source):
    """Accept the pinned commit, unmodified or with exactly the kit patches, and apply them if needed."""
    if not source.exists():
        subprocess.run([*GIT, 'clone', '--filter=blob:none', '--no-checkout', REPOSITORY, str(source)], check=True)
        git(source, 'checkout', '--quiet', '--detach', COMMIT)
    head = git(source, 'rev-parse', 'HEAD').stdout.strip()
    if head != COMMIT:
        raise BuildError(f'{source} is at {head}, not the pinned {COMMIT}; use a fresh --source')
    untracked = git(source, 'ls-files', '--others', '--exclude-standard').stdout.split()
    if untracked:
        raise BuildError(f'{source} has untracked files: ' + ', '.join(untracked[:5]) + '; use a fresh --source')
    if git(source, 'diff', '--cached', '--quiet', check=False).returncode:
        raise BuildError(f'{source} has staged changes; use a fresh --source')
    expected = patched_tree(source)
    if git(source, 'diff', '--quiet', 'HEAD', check=False).returncode == 0:
        for patch in patches():
            git(source, 'apply', str(patch))
        state = 'applied'
    elif git(source, 'diff', '--quiet', expected, check=False).returncode == 0:
        state = 'already applied'
    else:
        raise BuildError(f'{source} has local changes other than exactly the kit patches; use a fresh --source')
    if git(source, 'diff', '--quiet', expected, check=False).returncode:
        raise BuildError(f'{source} does not match the pinned commit with the kit patches')
    return [(patch.name, state) for patch in patches()]


def default_prefix():
    """Homebrew's prefix on macOS, where the tested Qt and SDL come from."""
    if platform.system() == 'Darwin' and shutil.which('brew'):
        return subprocess.run(['brew', '--prefix'], capture_output=True, text=True, check=True).stdout.strip()
    return None


def configure_command(cmake, source, build, prefix):
    command = [cmake, '-S', str(source), '-B', str(build), *CMAKE_OPTIONS]
    if prefix:
        command.append(f'-DCMAKE_PREFIX_PATH={prefix}')
    return command


def executable(build):
    bundle = build / 'src/fceux.app/Contents/MacOS/fceux'
    return bundle if bundle.exists() else build / 'src/fceux'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--source', type=Path, default=ROOT / 'build/fceux/source', help='upstream checkout')
    p.add_argument('--build', type=Path, default=ROOT / 'build/fceux/build', help='CMake build directory')
    p.add_argument('--cmake', default=os.environ.get('CMAKE', 'cmake'), help='CMake executable')
    p.add_argument('--prefix-path', default=None, help='CMAKE_PREFIX_PATH (default: Homebrew prefix on macOS)')
    p.add_argument('--jobs', type=int, default=os.cpu_count() or 2)
    a = p.parse_args(argv)
    try:
        if not shutil.which('git'):
            raise BuildError('Git is not on PATH')
        if not shutil.which(a.cmake):
            raise BuildError(f'CMake not found ({a.cmake}); install it or pass --cmake')
        source, build = a.source.resolve(), a.build.resolve()
        for name, state in prepare_source(source):
            print(f'{name}: {state}')
        prefix = a.prefix_path if a.prefix_path is not None else default_prefix()
        subprocess.run(configure_command(a.cmake, source, build, prefix), check=True)
        subprocess.run([a.cmake, '--build', str(build), '--parallel', str(a.jobs)], check=True)
        exe = executable(build)
        if not exe.is_file():
            raise BuildError(f'the build produced no executable at {exe}')
        info = {'repository': REPOSITORY, 'commit': COMMIT,
                'patches_sha256': {patch.name: sha256(patch) for patch in patches()},
                'executable': str(exe), 'executable_sha256': sha256(exe)}
        (build / 'kit-build.json').write_text(json.dumps(info, indent=1) + '\n')
        print(f'FCEUX_BIN={exe}')
        print(f'SHA-256 {info["executable_sha256"]}')
    except (BuildError, subprocess.CalledProcessError, OSError) as error:
        print('error:', error, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
