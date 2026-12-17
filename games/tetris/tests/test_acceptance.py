import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'games/tetris/tools'))
import acceptance
from test_hardware_interface import synthetic_rom


class BasicAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.policy=json.loads((ROOT/'games/tetris/acceptance.json').read_text())
        self.rom=self.root/'candidate.nes';self.rom.write_bytes(synthetic_rom())
        self.binding=self.root/'binding.json'
        self.binding.write_text(json.dumps(dict(interface='tetris-replay/0',pack='tetris',
            rom=str(self.rom),sha256=acceptance.digest(self.rom),
            events=dict(piece_choice=dict(pc=0x8000),play_update=dict(pc=0x8001)))))
        self.args=SimpleNamespace(binding=self.binding,output=self.root/'runs',
            gb_rom=None,library=None,boot=None,fceux='fceux',timeout=1)

    def evidence(self,args,suite):
        directory=args.output/'fresh';directory.mkdir(parents=True)
        result=dict(status='passed',directory=str(directory),inputs_sha256={str(self.rom):acceptance.digest(self.rom)})
        cores=[dict(core=n,status='passed') for n in (0,1)]
        if suite=='startup':result['cores']=cores
        else:
            for row in cores:
                row['trace'] = [f"GUARDS core={row['core']} frames=12 writes=32 dmas=6", 'COMPLETE']
            names=['movement-'+p for p in acceptance.PIECES]+self.policy['replay_cases'][1:]
            result['cases']=[dict(name=n,cores=copy.deepcopy(cores)) for n in names]
            result['fault_controls']=[dict(core=c,fault=f,status='caught',observed='FAIL replay differs: pixels=1 events=0') for c in (0,1) for f in ('piece','input','presentation')]
        self.write(result)
        return result

    def write(self,result):
        (Path(result['directory'])/'result.json').write_text(json.dumps(result))

    def execute(self,startup=None,gameplay=None):
        with patch.object(acceptance.startup_pilot,'execute',startup or (lambda a:self.evidence(a,'startup'))), \
             patch.object(acceptance.gameplay_pilot,'execute',gameplay or (lambda a:self.evidence(a,'gameplay'))):
            return acceptance.execute(self.args)

    def test_fresh_complete_pair_and_no_latest_pointer_reuse(self):
        first=self.execute();second=self.execute()
        self.assertEqual(first['status'],'passed');self.assertEqual(second['status'],'passed')
        self.assertNotEqual(first['directory'],second['directory'])
        self.assertEqual([e['suite'] for e in first['evidence']],['startup','gameplay'])
        self.assertEqual(first['gate'],'tetris-basic/1')
        def old(a):return json.loads(Path(first['evidence'][0]['path']).read_text())
        self.assertEqual(self.execute(startup=old)['status'],'failed')

    def test_missing_duplicate_failed_cases_and_mutations_fail_closed(self):
        changes=[lambda r:r['cases'][0]['cores'][0].pop('trace'),
            lambda r:r['cases'][0]['cores'][1].update(trace=['GUARDS core=0 frames=1 writes=1 dmas=1']),
            lambda r:r['cases'][0]['cores'][0].update(trace=['GUARDS core=0 frames=1 writes=0 dmas=0']),
            lambda r:r['cases'].pop(),lambda r:r['cases'].append(r['cases'][0]),
            lambda r:r['cases'][0]['cores'].pop(),lambda r:r['cases'][0]['cores'][0].update(status='skipped'),
            lambda r:r['fault_controls'].pop(),lambda r:r['fault_controls'][0].update(status='missed')]
        for change in changes:
            def altered(a):
                r=self.evidence(a,'gameplay');change(r);self.write(r);return r
            with self.subTest(change=change):self.assertEqual(self.execute(gameplay=altered)['status'],'failed')

    def test_failure_stops_gate_and_is_recorded(self):
        def fail(a):raise ValueError('stub never reached copyright')
        result=self.execute(startup=fail)
        self.assertEqual(result['status'],'failed');self.assertIn('copyright',result['error'])
        self.assertEqual(result['evidence'],[])
        self.assertTrue((Path(result['directory'])/'result.json').is_file())

    def test_input_change_during_later_suite_invalidates_earlier_evidence(self):
        def change(a):
            r=self.evidence(a,'gameplay');self.rom.write_bytes(self.rom.read_bytes()+b'x');return r
        self.assertEqual(self.execute(gameplay=change)['status'],'failed')

    def test_event_only_failure_does_not_prove_pixel_detection(self):
        def change(args):
            r=self.evidence(args,'gameplay')
            r['fault_controls'][0]['observed']='FAIL replay differs: pixels=0 events=4'
            self.write(r)
            return r
        self.assertEqual(self.execute(gameplay=change)['status'],'failed')
        self.assertTrue(acceptance.gameplay_pilot.pixel_failure('FAIL initial gameplay anchor differs'))
        self.assertTrue(acceptance.gameplay_pilot.pixel_failure('FAIL replay differs: pixels=3 events=2'))
        self.assertFalse(acceptance.gameplay_pilot.pixel_failure('FAIL replay differs: pixels=15'))

    def test_on_disk_evidence_cannot_disagree_with_returned_result(self):
        def change(a):
            r=self.evidence(a,'startup');r['cores'][0]['status']='failed';return r
        self.assertEqual(self.execute(startup=change)['status'],'failed')

    def test_visible_frame_diagnostic_stays_strict_outside_basic_scope(self):
        self.assertNotIn('unpause-lock', self.policy['replay_cases'])
        self.assertIn('unpause-lock', self.policy['diagnostic_cases'])
        self.assertEqual(acceptance.gameplay_pilot.cases(['unpause-lock'])[0][0], 'unpause-lock')
