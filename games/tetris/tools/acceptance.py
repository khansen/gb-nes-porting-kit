#!/usr/bin/env python3
"""Run the versioned basic public gate, with fresh evidence from both PPU cores."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'core/tools'))
from hardware_interface import digest
from gameplay_interface import load_replay_binding, PIECES
from fceux_process import verify_replay_guards
import startup_pilot
import gameplay_pilot


def verify_evidence(report, parent, suite, policy):
    directory = Path(report['directory']).resolve()
    if not directory.is_relative_to(parent.resolve()):
        raise ValueError(suite+': evidence is outside this invocation')
    path = directory/'result.json'
    if json.loads(path.read_text()) != report or report.get('status') != 'passed':
        raise ValueError(suite+': missing, failed or inconsistent evidence')
    if not report.get('inputs_sha256'):
        raise ValueError(suite+': missing input fingerprints')
    for name, expected in report['inputs_sha256'].items():
        if not Path(name).is_file() or digest(name) != expected:
            raise ValueError(suite+': stale input '+name)
    def cores(rows):
        if sorted(r['core'] for r in rows) != policy['cores'] or any(r['status']!='passed' for r in rows):
            raise ValueError(suite+': missing, duplicate or failed PPU core')
    if suite == 'startup':
        cores(report['cores'])
    else:
        cases = ['movement-'+piece for piece in PIECES]+policy['replay_cases'][1:]
        if sorted(row['name'] for row in report['cases']) != sorted(cases):
            raise ValueError('gameplay: incomplete or duplicate replay cases')
        for case in report['cases']:
            cores(case['cores'])
            for row in case['cores']:
                verify_replay_guards(row.get('trace', []), row['core'])
        faults = report['fault_controls']
        expected = [(core, fault) for core in policy['cores'] for fault in ('piece','input','presentation')]
        if (sorted((f['core'],f['fault']) for f in faults) != sorted(expected)
                or any(f['status']!='caught' or not gameplay_pilot.pixel_failure(f.get('observed',''))
                       for f in faults)):
            raise ValueError('gameplay: incomplete or missed fault controls')
    return {'suite':suite, 'path':str(path), 'sha256':digest(path)}


def execute(args):
    policy_path = ROOT/'games/tetris/acceptance.json'
    policy = json.loads(policy_path.read_text())
    pack = json.loads((ROOT/'games/tetris/pack.json').read_text())
    rom, _ = load_replay_binding(args.binding, pack)
    args.output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix='basic-', dir=args.output)).resolve()
    # Derive a ROM-only binding; startup never sees or relies on gameplay hooks.
    hardware = directory/'hardware.json'
    hardware.write_text(json.dumps(dict(interface='hardware/0',pack='tetris',rom=str(rom),sha256=digest(rom)))+'\n')
    files = [args.binding.resolve(), rom, policy_path]
    files += sorted((ROOT/'core/tools').glob('*.py'))
    for folder in ('tools','tests'):
        files += sorted(p for p in (ROOT/'games/tetris'/folder).glob('*') if p.is_file())
    inputs = {str(path):digest(path) for path in files}
    report = dict(schema=1,command=[sys.executable, *sys.argv],cwd=str(Path.cwd()),
                  timeout=args.timeout,gate=policy['id'],scope=policy['scope'],status='failed',
                  directory=str(directory),inputs_sha256=inputs,evidence=[],started_unix=time.time())
    children = []
    try:
        for suite in policy['suites']:
            parent = directory/suite
            stage = SimpleNamespace(binding=hardware if suite=='startup' else args.binding,
                gb_rom=args.gb_rom,library=args.library,boot=args.boot,fceux=args.fceux,
                cores=policy['cores'],cases=policy['replay_cases'],timeout=args.timeout,output=parent)
            result = (startup_pilot if suite=='startup' else gameplay_pilot).execute(stage)
            report['evidence'].append(verify_evidence(result,parent,suite,policy))
            children.append((result,parent,suite))
        # Recheck every child's external inputs: changes during a later suite
        # invalidate the earlier result as well. Never consume latest pointers.
        for result,parent,suite in children:
            verify_evidence(result,parent,suite,policy)
        report['status'] = 'passed'
    except Exception as error:
        report['error'] = str(error)
    finally:
        changed = [name for name,expected in inputs.items() if not Path(name).is_file() or digest(name)!=expected]
        if changed:
            report['status']='failed';report['error']='inputs changed during acceptance: '+', '.join(changed)
        report['elapsed_seconds'] = round(time.time()-report['started_unix'],3)
        (directory/'result.json').write_text(json.dumps(report,indent=2)+'\n')
        print('Basic public acceptance: '+report['status']+'; '+str(directory/'result.json'),flush=True)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binding',type=Path,required=True)
    parser.add_argument('--gb-rom');parser.add_argument('--library');parser.add_argument('--boot')
    parser.add_argument('--fceux',default='fceux')
    parser.add_argument('--timeout',type=float,default=180)
    parser.add_argument('--output',type=Path,default=ROOT/'build/acceptance')
    args=parser.parse_args()
    if args.timeout<=0:parser.error('timeout must be positive')
    try:
        result=execute(args)
        if result['status']!='passed':parser.exit(1,result.get('error','gate failed')+'\n')
    except (OSError,ValueError,KeyError,AttributeError) as error:
        parser.exit(1,str(error)+'\n')


if __name__=='__main__':
    main()
