"""Public Super Mario Land gates. One report retains every attempted case."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import startup
from startup import PACK, TOOLS  # also locates the shared host tools
from fceux_process import NTSC_VBLANK, REPLAY_GUARDS, run, verify_replay_guards
from hardware_interface import digest, load_binding, validate_rom
from rom_input import rom_path
from sameboy_input import boot_path, library_path
from sml_compare import Capture, boxes, challenge, check_no_jump, compare
from check_sameboy import check as check_sameboy
from sml_observer import record


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')


def replay_binding(path, pack):
    data = read(path)
    if isinstance(data, dict) and data.get('interface') == 'hardware/0':
        raise ValueError('This gate needs sml-replay/0 with play_update. '
                         'Use startup-pilot or attract-pilot for hardware/0.')
    if (not isinstance(data, dict) or set(data) != {'pack', 'interface', 'rom', 'sha256', 'events'}
            or data['pack'] != pack['id'] or data['interface'] != 'sml-replay/0'):
        raise ValueError('wrong replay binding keys, interface or pack')
    events = data['events']
    if not isinstance(events, dict) or set(events) != {'play_update'}:
        raise ValueError('declare only play_update')
    item = events['play_update']
    if not isinstance(item, dict) or set(item) != {'pc'}:
        raise ValueError('play_update needs a single pc')
    pc = item['pc']
    if type(pc) is not int or not 0xc000 <= pc < 0xfffa:
        raise ValueError('play_update must be in a fixed PRG window ($C000-$FFF9)')
    if not isinstance(data['rom'], str) or not data['rom']:
        raise ValueError('missing ROM path')
    rom = (path.resolve().parent / data['rom']).resolve()
    if digest(rom) != data['sha256']:
        raise ValueError('stale candidate digest')
    validate_rom(rom, pack['target'])
    return rom, pc


def selector_summary(path, pc):
    # Independent decoding of the recorded MMC3 bank-select writes.
    writes = [tuple(map(int, line.split())) for line in path.read_text().splitlines()]
    for frame, address, value in writes:
        if not 0x8000 <= address < 0xa000 or address % 2 or not 0 <= value <= 255:
            raise ValueError(f'invalid selector record at {frame}')
        if pc < 0xe000 and value & 64:
            raise ValueError(f'wrong execution window at {frame}')
    return {'selectors': len(writes), 'mode_one': sum(bool(v & 64) for _, _, v in writes)}


def capture(location, exe, rom, core, pc, case):
    def array(rows):
        return '{' + ','.join('{' + ','.join(map(str, row)) + '}' for row in rows) + '}'

    coords = [(x,y,w,h) for _, _, w, h, x, y in boxes(case,True).values()]
    (location / 'run.lua').write_text(
        'return {pc=%s,frames=%d,after=%d,buttons=%s,boxes=%s}\n' %
        (pc if 'after_entry' in case else 'nil', case.get('frames',452),
         case.get('after_entry',0), array(case['buttons']), array(coords)))
    result = run(exe, rom, PACK / 'tests/replay.lua', location, core=core)
    trace = result['trace']
    verify_replay_guards(trace, core)
    if len(trace) != 2 or trace[1] != 'COMPLETE' or digest(location/'candidate.nes') != digest(rom):
        raise ValueError('incomplete capture or candidate changed')
    save(location / 'closed.json', result)
    if 'after_entry' in case:
        save(location / 'ownership.json', selector_summary(location/'selector.tsv', pc))
    return Capture.load(case, location, True)


def inventory(manifest, scope):
    if manifest['id'] != 'sml-basic/1' or manifest['cores'] != [0, 1]:
        raise ValueError('wrong gate identity or cores')
    if manifest['binding'] != 'sml-replay/0':
        raise ValueError('wrong gate binding')
    required = {'attract-cycle','attract-start','opening-jump','pause-resume'}
    if set(manifest['cases']) != required:
        raise ValueError('missing or extra cases')
    groups = {'startup': ['startup'], 'attract': ['attract-cycle','attract-start'],
              'gameplay': ['opening-jump','pause-resume']}
    if manifest['suites'] != list(groups):
        raise ValueError('missing or duplicate suite')
    return [name for group in groups if scope in ('acceptance', group)
            for name in groups[group]]


def complete(records, names):
    expected = [(name, ppu) for name in names for ppu in (0,1)]
    return ([(item['case'],item['core']) for item in records] == expected
            and all(item['status'] == 'passed' for item in records)
            and all(item.get('without_a') == 'passed' for item in records if item['case'] == 'attract-start'))


def evaluate(options, directory, report):
    manifest = read(PACK/'acceptance.json')
    names = inventory(manifest, options.scope)
    if options.scope == 'acceptance':
        report['gate'] = manifest['id']
    pack = read(PACK/'pack.json')
    rules = read(PACK/pack['checkpoints'])
    if options.scope == 'attract':
        rom, pc = load_binding(options.binding, pack), None
    else:
        rom, pc = replay_binding(options.binding, pack)
    source = rom_path(options.gb_rom)
    if source.stat().st_size != pack['source']['bytes'] or digest(source) != pack['source']['sha256']:
        raise ValueError('wrong original image')
    lib, boot = library_path(), boot_path()
    check_sameboy(lib, execution=pc is not None)
    exe = shutil.which(options.fceux)
    if not exe:
        raise ValueError('FCEUX unavailable')
    paths = [NTSC_VBLANK, REPLAY_GUARDS, options.binding, rom, source, lib, boot, Path(exe), *PACK.glob('*.json'),
             *PACK.glob('tests/*.lua'), *PACK.glob('tools/*.py'), *TOOLS.glob('*.py')]
    hashes = {str(p.resolve()):digest(p) for p in paths}
    report.update(inputs_sha256=hashes, cases=names, play_update=pc)
    if 'startup' in names:
        hardware = directory/'hardware.json'
        save(hardware, dict(pack=pack['id'],interface='hardware/0',rom=str(rom),sha256=digest(rom)))
        if load_binding(hardware, pack) != rom:
            raise ValueError('startup image mismatch')
        report['hardware_binding_sha256'] = digest(hardware)
    for name in names:
        root = directory/name
        original = root/'original'
        original.mkdir(parents=True)
        if name == 'startup':
            expected = startup.compose(startup.title(lib,boot,source,rules), pack['viewport'], rules)
        else:
            case = manifest['cases'][name]
            metrics = record(original,lib,boot,source,case,boxes(case),rules['nes_colors'])
            save(original/'closed.json', metrics)
            gb = Capture.load(case, original, False)
            gb.audit(case)
            if name == 'attract-start':
                neutral = dict(case, buttons=[edge for edge in case['buttons'] if not edge[2] & 16])
                control = root/'without-a'/'original'
                control.mkdir(parents=True)
                save(control/'closed.json', record(control, lib, boot, source, neutral,
                                                   boxes(neutral), rules['nes_colors']))
                still = Capture.load(neutral, control, False)
                still.audit(neutral)
        for core in (0,1):
            entry = dict(case=name, core=core, status='failed')
            report['results'].append(entry)
            try:
                if name == 'startup':
                    entry.update(startup.exercise(root, exe, rom, core, rules, expected))
                else:
                    loc = root/f'ppu{core}'
                    loc.mkdir()
                    nes = capture(loc,exe,rom,core,pc,case)
                    entry['original'] = metrics
                    if 'after_entry' in case:
                        entry['ownership'] = read(loc/'ownership.json')
                    entry['comparison'] = compare(case,gb,nes)
                    entry['controls'] = challenge(case,gb,nes)
                    if name == 'attract-start':
                        control = root/'without-a'/f'ppu{core}'
                        control.mkdir()
                        no_a = capture(control, exe, rom, core, pc, neutral)
                        check_no_jump(neutral, still, no_a)
                        entry['without_a'] = 'passed'
                entry['status'] = 'passed'
            except (OSError, ValueError, IndexError) as error:
                entry['error'] = str(error)
            print(name, core, entry['status'], entry.get('error',''),flush=True)
            save(directory/'report.json',report)
    if any(digest(path) != sha for path,sha in hashes.items()):
        raise ValueError('input changed during capture')
    if complete(report['results'],names):
        report['status'] = 'passed'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scope', choices=('acceptance','gameplay','attract'))
    parser.add_argument('--binding', type=Path, required=True)
    parser.add_argument('--gb-rom')
    parser.add_argument('--fceux', default=os.environ.get('FCEUX_BIN','fceux'))
    parser.add_argument('--output', type=Path, default=PACK/'build/replay')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=args.output,prefix=args.scope+'-')).resolve()
    print(directory, flush=True)
    report = dict(scope=args.scope, status='failed', results=[], command=sys.argv,
                  pacing='maximum', cwd=str(Path.cwd()), pack='supermarioland')
    try:
        evaluate(args, directory, report)
    except (OSError, ValueError, AttributeError) as error:
        report['error'] = str(error)
        print(error, file=sys.stderr)
    finally:
        save(directory/'report.json', report)
    return int(report['status'] != 'passed')


if __name__ == '__main__':
    sys.exit(main())
