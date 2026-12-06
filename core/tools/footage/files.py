"""Hashing, atomic JSON records and input fingerprints for the footage recorder."""
import hashlib
import json
import os
from pathlib import Path


class SetupError(RuntimeError):
    """An input the operator must supply, record or redo before a step can run."""


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def digest(value):
    """SHA-256 of a JSON-serialisable value, independent of key order."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def dump(path, value):
    """Write JSON atomically, so an interrupted step never leaves a truncated record."""
    path = Path(path)
    temporary = path.with_name(path.name + '.partial')
    temporary.write_text(json.dumps(value, indent=1) + '\n')
    os.replace(temporary, path)


def load(path):
    return json.loads(Path(path).read_text())


def code_sha256(*paths):
    return {Path(p).name: sha256(p) for p in paths}


def changed(old, new):
    """Names of the inputs that differ between two input records, one level deep."""
    old = old or {}
    out = []
    for key in sorted(set(old) | set(new)):
        a, b = old.get(key), new.get(key)
        if isinstance(a, dict) and isinstance(b, dict):
            out += [f'{key}/{k}' for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
        elif a != b:
            out.append(key)
    return out
