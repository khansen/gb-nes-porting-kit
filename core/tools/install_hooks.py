#!/usr/bin/env python3
"""Enable the versioned hooks locally without replacing another hook setup."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def install(repository):
    repository = Path(repository).resolve()
    def git(*args, missing=False):
        result = subprocess.run(['git', '-C', str(repository), *args],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode and not (missing and result.returncode == 1):
            raise ValueError(result.stderr.decode(errors='replace').strip() or 'Git command failed')
        return os.fsdecode(result.stdout).rstrip('\n')

    if Path(git('rev-parse', '--show-toplevel')).resolve() != repository:
        raise ValueError('run the installer from this project, not an unversioned export')
    configured = git('config', '--get', 'core.hooksPath', missing=True)
    if configured:
        current = Path(configured).expanduser()
        if not current.is_absolute():
            current = repository/current
        if current.resolve() != repository/'.githooks':
            raise ValueError('core.hooksPath already selects another directory; integrate the publication check there instead')
    else:
        hooks = Path(git('rev-parse', '--git-path', 'hooks'))
        if not hooks.is_absolute():
            hooks = repository/hooks
        active = sorted(p.name for p in hooks.iterdir()
                        if p.is_file() and not p.name.endswith('.sample') and os.access(p, os.X_OK)) if hooks.exists() else []
        if active:
            raise ValueError('existing executable Git hooks would be disabled: '+', '.join(active))
    for name in ('pre-commit','pre-push'):
        hook = repository/'.githooks'/name
        if not hook.is_file() or not os.access(hook, os.X_OK):
            raise ValueError('missing or non-executable .githooks/'+name)
    for name in ('check_publication.py','check_reference_boundary.py'):
        if not (repository/'core/tools'/name).is_file():
            raise ValueError('missing tools/'+name)
    git('config', '--local', 'core.hooksPath', '.githooks')


def main():
    try:
        install(ROOT)
    except (OSError, ValueError) as error:
        print(f'Hook installation failed: {error}', file=sys.stderr)
        return 1
    print('Enabled versioned pre-commit and pre-push boundaries in this checkout. Re-run make install-hooks in each new clone.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
