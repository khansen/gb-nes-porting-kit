import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('startup_pilot',ROOT/'games/tetris/tools/startup_pilot.py')
pilot=importlib.util.module_from_spec(spec);spec.loader.exec_module(pilot)


class StartupPilotTests(unittest.TestCase):
    def test_composition_keeps_all_source_pixels_and_authored_frame(self):
        pack=json.loads((ROOT/'games/tetris/pack.json').read_text())
        bezel=json.loads((ROOT/'assets/template/bezel.json').read_text())
        viewport=pack['viewport'];colors=[57,39,28,15]
        source=bytes((x//3+y//7)%4 for y in range(144) for x in range(160))
        picture=pilot.compose(source,bezel,viewport,colors)
        self.assertEqual(len(picture),256*240)
        for y in range(144):
            self.assertEqual(picture[(y+32)*256+48:(y+32)*256+208],
                             bytes(colors[v] for v in source[y*160:(y+1)*160]))
        self.assertEqual(picture[0],int(bezel['palette'][bezel['body_index']].lstrip('$'),16))
        with self.assertRaises(ValueError):pilot.compose(source[:-1],bezel,viewport,colors)
        with self.assertRaises(ValueError):pilot.compose(bytes([4])*len(source),bezel,viewport,colors)

    def test_source_capture_rejects_blank_identical_and_unstable_checkpoints(self):
        class Fake:
            pictures=[]
            closed=False
            def __init__(self,*args):self.index=0
            def advance(self):
                result=self.pictures[self.index];self.index+=1;return result
            def close(self):Fake.closed=True
        policy={'source_frames':{'copyright':1,'title':4},'source_stable_frames':1}
        a=bytes([0,3])*11520;b=bytes([1,2])*11520
        for pictures,passed in [([a,a,a,b,b],True),([a,a,a,a,a],False),
                                ([a,b,a,b,b],False),([bytes(23040)]*5,False)]:
            Fake.pictures=pictures;Fake.closed=False
            with patch.object(pilot,'DmgFrames',Fake):
                if passed:
                    images,timing=pilot.capture_source(None,None,None,policy)
                    self.assertEqual(images,{'copyright':a,'title':b})
                    self.assertEqual(timing,{'first_frames':{'copyright':1,'title':4},'copyright_to_title_frames':3})
                else:
                    with self.assertRaises(ValueError):pilot.capture_source(None,None,None,policy)
            self.assertTrue(Fake.closed)
