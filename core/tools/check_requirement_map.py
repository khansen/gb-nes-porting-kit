"""Validate requirement-map structure and evidence links, not semantic coverage."""
import argparse
import json
from pathlib import Path, PurePosixPath
import re

ROOT = Path(__file__).resolve().parents[2]
CATEGORIES = {'build','hardware','behavior','evidence','source-review','manual'}
NEEDS = {'asset_manifest','logical_update','audio_tick','piece_choice',
         'garbage_choice','audio_choice','scenario_candidate'}


def validate(data, root=ROOT):
    if data.get('schema') != 1 or not re.fullmatch(r'[a-z][a-z0-9_-]*', data.get('game','')):
        raise ValueError('invalid requirement-map identity')
    if not isinstance(data.get('requirements'), list) or not data['requirements']:
        raise ValueError('empty requirement map')
    seen = set()
    for row in data['requirements']:
        key = row.get('id','')
        if not re.fullmatch(r'[A-Z][0-9]{2}', key) or key in seen:
            raise ValueError('invalid or duplicate requirement ID')
        seen.add(key)
        if row.get('category') not in CATEGORIES:
            raise ValueError('unknown requirement category')
        for field in ('requirement','observation','setup'):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError('requirement lacks ' + field)
        if not isinstance(row.get('interface_needs'), list) or set(row['interface_needs']) - NEEDS:
            raise ValueError('unknown interface candidate')
        if row.get('status') not in {'not-covered','partial','covered','manual'}:
            raise ValueError('unknown coverage status')
        checks = row.get('public_checks')
        if not isinstance(checks, list) or (row['status'] in {'covered','partial'} and not checks):
            raise ValueError('coverage claim has no public evidence link')
        if row['status'] == 'manual' and row['category'] != 'manual':
            raise ValueError('manual status requires a manual category')
        for name in checks:
            path = PurePosixPath(name)
            if (path.is_absolute() or str(path) != name or '..' in path.parts
                    or 'reference' in path.parts
                    or not (name.startswith('core/tests/') or name.startswith('games/'+data['game']+'/tests/'))
                    or not (root/name).is_file()):
                raise ValueError('invalid public evidence path')
    return seen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    args = parser.parse_args()
    try:
        ids = validate(json.loads(args.path.read_text()))
    except (OSError, ValueError, TypeError) as error:
        parser.exit(1, str(error)+'\n')
    print(f'Requirement map structure valid: {len(ids)} obligations; coverage still requires review.')


if __name__ == '__main__':
    main()
