import copy
import json
from pathlib import Path
import unittest
from check_requirement_map import validate

ROOT = Path(__file__).resolve().parents[3]


class RequirementMapTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT/'games/tetris/requirements.json').read_text())

    def test_pack_map_is_valid_and_does_not_claim_unimplemented_acceptance(self):
        validate(self.data)
        self.assertNotIn('covered', {row['status'] for row in self.data['requirements']})
        for row in self.data['requirements']:
            if row['status']=='partial':
                self.assertTrue(row.get('coverage_limit'))

    def test_duplicate_id_missing_observation_and_unknown_hook_fail(self):
        for change in ('duplicate','observation','hook'):
            data = copy.deepcopy(self.data)
            if change == 'duplicate': data['requirements'].append(data['requirements'][0])
            elif change == 'observation': data['requirements'][0]['observation'] = ''
            else: data['requirements'][0]['interface_needs'] = ['private_state_address']
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(data)

    def test_coverage_claim_requires_existing_public_evidence(self):
        for links in ([], ['games/tetris/reference/tests/check.py'],
                      ['core/tests/../../reference/check.py'], ['core/tests/missing.py']):
            data = copy.deepcopy(self.data)
            data['requirements'][0].update(status='covered',public_checks=links)
            with self.subTest(links=links), self.assertRaises(ValueError):
                validate(data)
        data['requirements'][0]['public_checks'] = ['games/tetris/tests/test_stub.py']
        validate(data)
