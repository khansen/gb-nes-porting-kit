import types
import unittest
from unittest.mock import patch
from check_sameboy import REQUIRED, check


class SameBoyLibraryTests(unittest.TestCase):
    def test_complete_export_set_loads(self):
        library = types.SimpleNamespace(**{'GB_'+name:object() for name in REQUIRED})
        with patch('check_sameboy.ctypes.CDLL', return_value=library):
            self.assertIs(check('fixture-library'), library)

    def test_missing_allocator_or_cpu_api_has_actionable_failure(self):
        for missing in ('alloc','get_registers','set_read_memory_callback'):
            library = types.SimpleNamespace(**{'GB_'+name:object() for name in REQUIRED if name!=missing})
            with patch('check_sameboy.ctypes.CDLL', return_value=library):
                with self.assertRaisesRegex(ValueError, 'GB_'+missing+'.*all_load'):
                    check('fixture-library')

    def test_wrong_binary_type_reports_setup_instructions(self):
        with patch('check_sameboy.ctypes.CDLL', side_effect=OSError('bad binary')):
            with self.assertRaisesRegex(ValueError, 'docs/TESTING.md'):
                check('fixture-library')
