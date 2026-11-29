"""Portable publication policy. No private fingerprints or symbol vocabulary."""
import hashlib
import json
from pathlib import PurePosixPath
import re

POLICY_PATH = 'publication.json'
PACK_NAME = re.compile(r'[a-z][a-z0-9_-]*\Z')
SHA256 = re.compile(r'[0-9a-f]{64}\Z')


class PolicyError(ValueError):
    pass


def private_path(path):
    return 'reference' in path.lower().split('/')


def canonical(path):
    if (not isinstance(path, str) or not path or '\\' in path
            or path.startswith('/') or str(PurePosixPath(path)) != path
            or any(part in ('.', '..') for part in path.split('/'))):
        raise PolicyError('invalid policy path')
    return path


def load_policy(data, *, historical=False):
    if data is None:
        raise PolicyError('missing publication.json')
    try:
        policy = json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise PolicyError('malformed publication.json') from error
    if (not isinstance(policy, dict) or set(policy) != {'schema', 'public_packs', 'root_stubs'}
            or type(policy['schema']) is not int or policy['schema'] != 1
            or not isinstance(policy['public_packs'], dict)
            or not isinstance(policy['root_stubs'], dict)):
        raise PolicyError('unsupported publication policy schema')
    groups = [(None, policy['root_stubs'])]
    for pack, declaration in policy['public_packs'].items():
        if not PACK_NAME.fullmatch(pack) or not isinstance(declaration, dict) or set(declaration) != {'stubs'}:
            raise PolicyError('invalid approved pack declaration')
        groups.append((pack, declaration['stubs']))
    for pack, stubs in groups:
        if not isinstance(stubs, dict):
            raise PolicyError('stub declarations must be a path-to-SHA256 object')
        for path, digest in stubs.items():
            canonical(path)
            if private_path(path) or not isinstance(digest, str) or not SHA256.fullmatch(digest):
                raise PolicyError('invalid stub path or identity')
            if pack is None:
                if '/' in path:
                    raise PolicyError('root stub must be at repository root')
            elif not path.startswith('games/' + pack + '/'):
                raise PolicyError('pack stub must belong to its pack')
    return policy


def approved_stubs(policy):
    stubs = dict(policy['root_stubs'])
    for declaration in policy['public_packs'].values():
        stubs.update(declaration['stubs'])
    return stubs


def check_path(path, policy):
    if private_path(path):
        raise PolicyError('private reference path: ' + repr(path))
    parts = path.split('/')
    if path == 'games':
        return
    if parts[0].lower() == 'games':
        if (parts[0] != 'games' or len(parts) < 2
                or parts[1] not in policy['public_packs']):
            raise PolicyError('unapproved game pack: ' + repr(path))


def check_file(path, mode, read, policy):
    check_path(path, policy)
    if mode not in ('100644', '100755'):
        raise PolicyError('unsupported source mode: ' + repr(path))
    stubs = approved_stubs(policy)
    if path in stubs:
        if mode != '100644' or hashlib.sha256(read()).hexdigest() != stubs[path]:
            raise PolicyError('non-stub source: ' + repr(path))
    elif path.lower().split('/')[-1] in {name.lower().split('/')[-1] for name in stubs}:
        raise PolicyError('only a declared public stub is permitted: ' + repr(path))
