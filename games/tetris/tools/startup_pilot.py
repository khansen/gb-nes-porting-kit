#!/usr/bin/env python3
"""Hardware-only startup comparison with the original ROM running in SameBoy."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import shutil
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'core/tools'))
from hardware_interface import digest, load_binding
from sameboy_frames import DmgFrames
from sameboy_input import library_path, boot_path
from rom_input import rom_path
from fceux_process import NTSC_VBLANK, run


def compose(source, bezel, viewport, colors):
    if len(source) != viewport['width']*viewport['height'] or any(v>3 for v in source):
        raise ValueError('source capture must contain four DMG shades')
    if bezel['viewport'] != [viewport[k] for k in ('x','y','width','height')]:
        raise ValueError('bezel/pack viewport disagreement')
    palette=[int(v.lstrip('$'),16) for v in bezel['palette']]
    picture=bytearray([palette[bezel['body_index']]])*(256*240)
    for rectangle in bezel['rectangles']:
        x0,y0,x1,y1=rectangle['bounds']
        for y in range(y0,y1):
            picture[y*256+x0:y*256+x1]=bytes([palette[rectangle['index']]])*(x1-x0)
    for y in range(viewport['height']):
        row=bytes(colors[v] for v in source[y*viewport['width']:(y+1)*viewport['width']])
        start=(viewport['y']+y)*256+viewport['x']
        picture[start:start+len(row)]=row
    return bytes(picture)


def capture_source(library,boot,rom,policy):
    emulator=DmgFrames(library,boot,rom)
    captures={}
    frame_hashes=[]
    try:
        for frame in range(1,max(policy['source_frames'].values())+policy['source_stable_frames']+1):
            picture=emulator.advance()
            frame_hashes.append(hashlib.sha256(picture).digest())
            for name,start in policy['source_frames'].items():
                if frame==start:
                    if len(set(picture))<2:
                        raise ValueError('source checkpoint is blank/boot, not '+name)
                    captures[name]=picture
                elif start<frame<=start+policy['source_stable_frames'] and captures[name]!=picture:
                    raise ValueError('source checkpoint not stable: '+name)
    finally:
        emulator.close()
    if captures['copyright']==captures['title']:
        raise ValueError('source checkpoints did not advance to title')
    first={name:frame_hashes.index(hashlib.sha256(data).digest())+1 for name,data in captures.items()}
    gap=first['title']-first['copyright']
    if gap<=0:
        raise ValueError('source copyright/title order is invalid')
    return captures, {'first_frames':first, 'copyright_to_title_frames':gap}


def execute(args):
    pack_path=ROOT/'games/tetris/pack.json'
    pack=json.loads(pack_path.read_text())
    policy_path=ROOT/'games/tetris/startup.json'
    policy=json.loads(policy_path.read_text())
    rom=load_binding(args.binding,pack)  # all interface failures before emulation
    source=rom_path(args.gb_rom)
    if source.stat().st_size!=pack['source']['bytes'] or digest(source)!=pack['source']['sha256']:
        raise ValueError('unsupported original ROM SHA-256')
    library,boot=library_path(args.library),boot_path(args.boot)
    for path in (library,boot):
        if not path.is_file():
            raise ValueError('SameBoy input is missing: '+str(path))
    executable=shutil.which(args.fceux)
    if not executable:
        raise ValueError('FCEUX executable not found: '+args.fceux)
    args.output.mkdir(parents=True,exist_ok=True)
    directory=Path(tempfile.mkdtemp(prefix='startup-',dir=args.output)).resolve()
    files=[NTSC_VBLANK, args.binding.resolve(),rom,source,library,boot,Path(executable),pack_path,policy_path,
           ROOT/'games/tetris/tests/startup.lua',ROOT/'assets/template/bezel.json',
           Path(__file__),*[ROOT/'core/tools'/name for name in
                            ('check_sameboy.py','hardware_interface.py','nes_target.py','sameboy_frames.py','fceux_process.py','sameboy_input.py','rom_input.py')]]
    fingerprints={str(path):digest(path) for path in files}
    report={'schema':1,'suite':'tetris-startup-pilot','status':'failed',
            'acceptance':'partial: startup only','inputs_sha256':fingerprints,'cores':[],
            'started_unix':time.time(),'directory':str(directory)}
    try:
        captures,timing=capture_source(library,boot,source,policy)
        report['source_timing']=timing
        report['source_frames']={name:{'frame':policy['source_frames'][name],
                                      'sha256':hashlib.sha256(data).hexdigest()}
                                 for name,data in captures.items()}
        bezel=json.loads((ROOT/'assets/template/bezel.json').read_text())
        expected={name:compose(data,bezel,pack['viewport'],policy['nes_colors'])
                  for name,data in captures.items()}
        for core in args.cores:
            case=directory/('ppu'+str(core));case.mkdir()
            for name,picture in expected.items():
                (case/(name+'.pal')).write_bytes(picture)
            (case/'config.lua').write_text('return {core=%d,anchor_frames=%d,hold_frames=%d,copyright_gap=%d,gap_tolerance=%d}\n' %
                                          (core,policy['anchor_frames'],policy['hold_frames'],timing['copyright_to_title_frames'],policy['copyright_gap_tolerance_frames']))
            result=run(args.fceux,rom,ROOT/'games/tetris/tests/startup.lua',case,core,args.timeout)
            report['cores'].append({'core':core,'status':'passed',**result})
        report['status']='passed'
    except Exception as error:
        report['error']=str(error)
        raise
    finally:
        changed=[path for path,sha in fingerprints.items() if not Path(path).is_file() or digest(path)!=sha]
        if changed:
            report['status']='failed';report['error']='input changed during run: '+', '.join(changed)
        report['elapsed_seconds']=round(time.time()-report['started_unix'],3)
        (directory/'result.json').write_text(json.dumps(report,indent=2)+'\n')
        print('Startup pilot evidence: '+str(directory/'result.json'),flush=True)
        if changed:
            raise ValueError(report['error'])
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binding',type=Path,required=True)
    parser.add_argument('--gb-rom')
    parser.add_argument('--library');parser.add_argument('--boot')
    parser.add_argument('--fceux',default='fceux')
    parser.add_argument('--cores',type=int,choices=(0,1),nargs='+',default=[0,1])
    parser.add_argument('--timeout',type=float,default=180)
    parser.add_argument('--output',type=Path,default=ROOT/'build/public-pilot')
    args=parser.parse_args()
    if len(args.cores)!=len(set(args.cores)) or args.timeout<=0:
        parser.error('cores must be unique and timeout positive')
    try:
        execute(args)
    except (OSError,ValueError,AttributeError) as error:
        parser.exit(1,str(error)+'\n')


if __name__=='__main__':
    main()
