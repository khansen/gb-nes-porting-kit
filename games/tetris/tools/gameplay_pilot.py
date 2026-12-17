#!/usr/bin/env python3
"""Compare bounded controller replays with original-CPU pixels and piece events."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'core/tools'))
from hardware_interface import digest
from sameboy_input import library_path, boot_path
from rom_input import rom_path
from fceux_process import NTSC_VBLANK, REPLAY_GUARDS, run, verify_replay_guards
from gameplay_interface import PIECES, load_replay_binding
from original_gameplay import OriginalGameplay, record_case, CLEAR_PAUSES
from startup_pilot import compose


def pixel_failure(message):
    """Require a picture mismatch, even when event counts also diverge."""
    return (message == 'FAIL initial gameplay anchor differs' or
            re.fullmatch(r'FAIL replay differs: pixels=[1-9][0-9]* events=[0-9]+', message) is not None)


def cases(selected):
    result = []
    for name in selected:
        if name == 'movement':
            result.extend(('movement-'+piece, [index]) for index, piece in enumerate(PIECES))
        elif name == 'pause-lock-mixed':
            result.append((name, [0,2,1,6,3,5,4]))
        else:
            result.append((name, [PIECES.index('O')]))
    return result


def write_config(path, events, choices, tape, counts, updates, fault='none'):
    def array(values):
        return '{'+','.join(str(value) for value in values)+'}'
    path.write_text('return {event=%d,play_update=%d,pieces=%s,choices=%s,tape=%s,counts=%s,updates=%s,fault=%s}\n' %
                    (events['piece_choice'], events['play_update'], json.dumps(PIECES).replace('[','{').replace(']','}'),
                     array(choices), array(tape), array(counts), array(updates), json.dumps(fault)))


def execute(args):
    pack_path = ROOT/'games/tetris/pack.json'
    pack = json.loads(pack_path.read_text())
    rom, event = load_replay_binding(args.binding, pack)
    original = rom_path(args.gb_rom)
    if original.stat().st_size != pack['source']['bytes'] or digest(original) != pack['source']['sha256']:
        raise ValueError('unsupported original ROM SHA-256')
    library, boot = library_path(args.library), boot_path(args.boot)
    executable = shutil.which(args.fceux)
    if not executable:
        raise ValueError('FCEUX executable not found: '+args.fceux)
    for path in (library, boot):
        if not path.is_file():
            raise ValueError('SameBoy input is missing: '+str(path))
    args.output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix='gameplay-', dir=args.output)).resolve()
    bezel_path = ROOT/'assets/template/bezel.json'
    policy_path = ROOT/'games/tetris/startup.json'
    script = ROOT/'games/tetris/tests/gameplay.lua'
    files = [NTSC_VBLANK, REPLAY_GUARDS, args.binding.resolve(), rom, original, library, boot, Path(executable),
             pack_path, bezel_path, policy_path, script, ROOT/'games/tetris/replay-interface.json',
             *[Path(__file__).parent/name for name in
               ('gameplay_pilot.py', 'gameplay_interface.py', 'original_gameplay.py', 'startup_pilot.py')],
             *[ROOT/'core/tools'/name for name in
               ('check_sameboy.py', 'hardware_interface.py', 'nes_target.py', 'sameboy_input.py', 'sameboy_frames.py', 'rom_input.py', 'fceux_process.py')]]
    fingerprints = {str(path): digest(path) for path in files}
    report = {'schema': 1, 'suite': 'tetris-gameplay-pilot', 'status': 'failed',
              'acceptance': 'experimental bounded replay only', 'inputs_sha256': fingerprints,
              'started_unix': time.time(), 'directory': str(directory), 'cases': [], 'fault_controls': []}
    bezel = json.loads(bezel_path.read_text())
    colors = json.loads(policy_path.read_text())['nes_colors']
    render = lambda picture: compose(picture, bezel, pack['viewport'], colors)
    try:
        for name, choices in cases(args.cases):
            case = directory/name
            case.mkdir()
            source = OriginalGameplay(library, boot, original, choices)
            tape, counts, updates = [], [], []
            try:
                title, anchor = source.start()
                (case/'title.pal').write_bytes(render(title))
                (case/'anchor.pal').write_bytes(render(anchor))
                source_anchor = source.frame
                with (case/'frames.pal').open('wb') as output:
                    def emit(mask, picture, count, update):
                        tape.append(mask);counts.append(count);updates.append(update);output.write(render(picture))
                    record_case(source, name, emit)
                events = source.events
            finally:
                source.close()
            (case/'tape.json').write_text(json.dumps({'buttons':tape, 'choices':choices,
                                                     'choice_counts':counts, 'update_counts':updates, 'source_events':events}, indent=2)+'\n')
            entry = {'name':name, 'frames':len(tape), 'source_anchor_frame':source_anchor,
                     'source_piece_choices':len(events), 'expected_sha256':digest(case/'frames.pal'), 'cores':[]}
            report['cases'].append(entry)
            for core in args.cores:
                target = case/('ppu'+str(core));target.mkdir()
                for filename in ('title.pal', 'anchor.pal', 'frames.pal'):
                    shutil.copyfile(case/filename, target/filename)
                write_config(target/'config.lua', event, choices, tape, counts, updates)
                try:
                    result = run(executable, rom, script, target, core, args.timeout)
                    verify_replay_guards(result['trace'], core)
                    entry['cores'].append({'core':core, 'status':'passed', **result})
                except ValueError as error:
                    entry['cores'].append({'core':core, 'status':'failed', 'error':str(error),
                                          'trace':(target/'trace.log').read_text().splitlines() if (target/'trace.log').exists() else []})
                print(name+' PPU '+str(core)+': '+entry['cores'][-1]['status'], flush=True)
            # Faults run against a rotation-sensitive piece. They must fail on
            # observable pixels, not simply crash or time out. No ROM patch sites.
            if name == 'movement-T' and all(c['status']=='passed' for c in entry['cores']):
                for core in args.cores:
                    for fault in ('piece', 'input', 'presentation'):
                        target = case/('ppu%d-fault-%s' % (core,fault));target.mkdir()
                        for filename in ('title.pal', 'anchor.pal', 'frames.pal'):
                            shutil.copyfile(case/filename, target/filename)
                        if fault == 'presentation':
                            data = (target/'frames.pal').read_bytes()
                            (target/'frames.pal').write_bytes(data[:61440]+data[:-61440])
                        write_config(target/'config.lua', event, choices, tape, counts, updates, fault)
                        record = {'core':core, 'fault':fault, 'status':'failed'}
                        try:
                            run(executable, rom, script, target, core, args.timeout)
                            record['error'] = 'deliberate fault passed'
                        except ValueError as error:
                            record['observed'] = str(error)
                            if pixel_failure(str(error)):
                                record['status'] = 'caught'
                        report['fault_controls'].append(record)
        passing = all(c['status']=='passed' for case in report['cases'] for c in case['cores'])
        faults = report['fault_controls']
        if passing and all(f['status']=='caught' for f in faults) and ('movement' not in args.cases or len(faults)==3*len(args.cores)):
            report['status'] = 'passed'
    except Exception as error:
        report['error'] = str(error)
        raise
    finally:
        changed = [path for path, sha in fingerprints.items() if not Path(path).is_file() or digest(path)!=sha]
        if changed:
            report['status'] = 'failed';report['error'] = 'input changed during run: '+', '.join(changed)
        report['elapsed_seconds'] = round(time.time()-report['started_unix'], 3)
        (directory/'result.json').write_text(json.dumps(report, indent=2)+'\n')
        print('Gameplay pilot evidence: '+str(directory/'result.json'), flush=True)
        if changed:
            raise ValueError(report['error'])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binding', type=Path, required=True)
    parser.add_argument('--gb-rom');parser.add_argument('--library');parser.add_argument('--boot')
    parser.add_argument('--fceux', default='fceux')
    parser.add_argument('--cores', type=int, choices=(0,1), nargs='+', default=[0,1])
    parser.add_argument('--cases', choices=('movement','pause-lock','pause-lock-mixed',*CLEAR_PAUSES), nargs='+', default=['movement','pause-lock','pause-lock-mixed',*CLEAR_PAUSES])
    parser.add_argument('--timeout', type=float, default=180)
    parser.add_argument('--output', type=Path, default=ROOT/'build/public-pilot')
    args = parser.parse_args()
    if len(args.cores)!=len(set(args.cores)) or len(args.cases)!=len(set(args.cases)) or args.timeout<=0:
        parser.error('cores/cases must be unique and timeout positive')
    try:
        result = execute(args)
        if result['status'] != 'passed':
            parser.exit(1, 'Gameplay replay differs; inspect the per-case evidence.\n')
    except (OSError, ValueError, AttributeError) as error:
        parser.exit(1, str(error)+'\n')


if __name__ == '__main__':
    main()
