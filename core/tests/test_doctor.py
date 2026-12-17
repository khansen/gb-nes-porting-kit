"""Dependency diagnostics must fail clearly without launching emulators."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import check_sameboy
import doctor


class DoctorTests(unittest.TestCase):
    def test_optional_dependencies_do_not_block_tools_but_block_acceptance(self):
        checks = [doctor.Check(doctor.BUILD, 'assembler', 'OK', '/tools/xasm'),
                  doctor.Check(doctor.ACCEPTANCE, 'emulator', 'MISSING', 'set its path'),
                  doctor.Check(doctor.SOURCE, 'compiler', 'MISSING', 'optional build')]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(doctor.report(checks, 'tools'), 0)
            self.assertEqual(doctor.report(checks, 'acceptance'), 1)
            checks[0].status = 'MISSING'
            self.assertEqual(doctor.report(checks, 'tools'), 1)
            checks[0].status = checks[1].status = 'OK'
            self.assertEqual(doctor.report(checks, 'acceptance'), 0)

    def test_footage_scope_requires_footage_tools_and_emulator_inputs(self):
        checks = [doctor.Check(doctor.BUILD, 'assembler', 'OK', '/tools/xasm'),
                  doctor.Check(doctor.ACCEPTANCE, 'emulator', 'OK', '/fceux'),
                  doctor.Check(doctor.FOOTAGE, 'ffmpeg', 'MISSING', 'install it')]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(doctor.report(checks, 'tools'), 0)
            self.assertEqual(doctor.report(checks, 'acceptance'), 0)
            self.assertEqual(doctor.report(checks, 'footage'), 1)
            checks[2].status = 'OK'
            checks[1].status = 'MISSING'
            self.assertEqual(doctor.report(checks, 'footage'), 1)

    def test_execution_export_is_opt_in(self):
        api = SimpleNamespace(**{'GB_'+name: object() for name in check_sameboy.REQUIRED})
        with patch('check_sameboy.ctypes.CDLL', return_value=api):
            check_sameboy.check('test-library')
            with self.assertRaisesRegex(ValueError, 'GB_set_execution_callback'):
                check_sameboy.check('test-library', execution=True)
            api.GB_set_execution_callback = object()
            check_sameboy.check('test-library', execution=True)

    def test_execution_probe_follows_the_selected_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root/'games'/'sample'/'acceptance.json'
            manifest.parent.mkdir(parents=True)
            self.assertFalse(doctor.needs_execution(root, 'sample'))
            manifest.write_text('{"requires_execution_callback":true}')
            with patch('doctor.subprocess.run') as probe:
                probe.return_value.returncode = 0
                probe.return_value.stdout = 'OK'
                doctor.library_check(manifest, execution=doctor.needs_execution(root, 'sample'))
                self.assertIn('--execution', probe.call_args.args[0])
            manifest.write_text('{"requires_execution_callback":"false"}')
            with self.assertRaisesRegex(ValueError, 'boolean'):
                doctor.needs_execution(root, 'sample')

    def test_footage_library_probe_requires_the_audio_tap_exports(self):
        with tempfile.TemporaryDirectory() as d:
            library = Path(d) / 'libsameboy.dylib'
            library.write_bytes(b'not a library')
            with patch('doctor.subprocess.run') as run:
                run.return_value.returncode, run.return_value.stdout = 1, ''
                run.return_value.stderr = 'SameBoy library is missing exports: GB_set_sample_rate'
                result = doctor.footage_library_check(library)
            self.assertIn('--footage', run.call_args.args[0])
            self.assertEqual((result.group, result.status), (doctor.FOOTAGE, 'ERROR'))
            self.assertIn('GB_set_sample_rate', result.detail)
            self.assertEqual(doctor.footage_library_check(Path(d) / 'absent').status, 'MISSING')

    def test_ffmpeg_version_probe_uses_its_own_flag(self):
        with patch('doctor.shutil.which', return_value='/bin/ffmpeg'), \
                patch('doctor.subprocess.run') as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = 0, 'ffmpeg version 9.1', ''
            result = doctor.tool(doctor.FOOTAGE, 'ffmpeg', 'ffmpeg', 'hint', flag='-version')
        self.assertEqual(run.call_args.args[0], ['/bin/ffmpeg', '-version'])
        self.assertEqual(result.status, 'OK')

    def test_fceux_presence_check_never_launches_it_or_falls_back_from_override(self):
        with patch('doctor.shutil.which', return_value='/custom/fceux') as which, \
                patch('doctor.subprocess.run') as run:
            result = doctor.tool(doctor.ACCEPTANCE, 'FCEUX', '/custom/fceux', 'hint', version=False)
            self.assertEqual(result.status, 'OK')
            which.assert_called_once_with('/custom/fceux')
            run.assert_not_called()
        with patch('doctor.shutil.which', return_value=None) as which:
            result = doctor.tool(doctor.ACCEPTANCE, 'FCEUX', '/missing/fceux', 'hint', version=False)
            self.assertEqual(result.status, 'MISSING')
            which.assert_called_once_with('/missing/fceux')

    def test_version_probe_has_a_deadline_and_does_not_report_errors_as_versions(self):
        for response in (subprocess.CompletedProcess([], 1, '', 'bad option'),
                         subprocess.TimeoutExpired('tool', 5), OSError('cannot execute')):
            kwargs = {'side_effect': response} if isinstance(response, Exception) else {'return_value': response}
            with patch('doctor.shutil.which', return_value='/tools/xasm'), \
                    patch('doctor.subprocess.run', **kwargs) as run:
                result = doctor.tool(doctor.BUILD, 'assembler', 'custom-xasm', 'install xasm')
                self.assertEqual(result.status, 'ERROR')
                self.assertEqual(run.call_args.kwargs['timeout'], 5)
                self.assertEqual(run.call_args.args[0], ['/tools/xasm', '--version'])

    def test_library_probe_is_bounded_and_propagates_missing_exports(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'library.so'
            self.assertEqual(doctor.library_check(path).status, 'MISSING')
            path.write_bytes(b'fixture')
            for response, expected in (
                    (subprocess.CompletedProcess([], 0, 'exports available', ''), 'OK'),
                    (subprocess.CompletedProcess([], 1, '', 'missing GB_alloc'), 'ERROR'),
                    (subprocess.TimeoutExpired('library', 15), 'ERROR')):
                kwargs = {'side_effect': response} if isinstance(response, Exception) else {'return_value': response}
                with patch('doctor.subprocess.run', **kwargs) as run:
                    result = doctor.library_check(path)
                    self.assertEqual(result.status, expected)
                    self.assertEqual(run.call_args.kwargs['timeout'], 15)
                    self.assertIn(str(path), run.call_args.args[0])
                    if expected == 'OK':
                        self.assertIn('runtime compatibility unchecked', result.detail)

    def test_selected_pack_controls_rom_identity_without_a_git_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game = root/'games/example'
            game.mkdir(parents=True)
            good = b'original-input'
            (game/'pack.json').write_text(json.dumps({'source': {
                'bytes': len(good), 'sha256': hashlib.sha256(good).hexdigest()}}))
            rom = root/'original.gb'
            with patch.dict(os.environ, {'GB_ROM': str(rom)}):
                for data, expected in ((good, 'OK'), (b'short', 'ERROR'), (b'x'*len(good), 'ERROR')):
                    rom.write_bytes(data)
                    self.assertEqual(doctor.original_check(root, 'example').status, expected)
                rom.unlink()
                self.assertEqual(doctor.original_check(root, 'example').status, 'ERROR')
            with self.assertRaises(ValueError):
                doctor.original_check(root, '../example')
            with self.assertRaises(ValueError):
                doctor.original_check(root, 'absent')
            self.assertEqual(doctor.original_check(root, None).status, 'MISSING')

    def test_collect_uses_custom_paths_and_marks_compilers_optional(self):
        with tempfile.TemporaryDirectory() as temp:
            boot = Path(temp)/'dmg.bin'; boot.write_bytes(b'boot')
            library = Path(temp)/'lib.so'
            def found(group, name, executable, hint, **kwargs):
                return doctor.Check(group, name, 'OK', executable)
            with patch.dict(os.environ, {'FCEUX_BIN': '/custom/emulator', 'SAMEBOY_LIB': str(library),
                                         'SAMEBOY_BOOT': str(boot)}), \
                    patch('doctor.tool', side_effect=found) as tool, \
                    patch('doctor.library_check', return_value=doctor.Check(doctor.ACCEPTANCE, 'library', 'OK', 'exports')) as lib:
                checks = doctor.collect(game=None, xasm='/custom/assembler')
                lib.assert_called_once_with(library.resolve(), execution=False)
                self.assertIn('/custom/assembler', [c.detail for c in checks])
                self.assertIn('/custom/emulator', [c.detail for c in checks])
                self.assertEqual(next(c for c in checks if c.name == 'DMG boot ROM').status, 'OK')
                self.assertTrue(all(not c.required('acceptance') for c in checks if c.group == doctor.SOURCE))
                fceux = next(c for c in tool.call_args_list if c.args[1] == 'FCEUX')
                self.assertFalse(fceux.kwargs['version'])

    def test_acceptance_requires_explicit_game_without_running_probes(self):
        with patch('doctor.collect') as collect, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                doctor.main(['--scope', 'acceptance'])
            self.assertEqual(error.exception.code, 2)
            collect.assert_not_called()


if __name__ == '__main__':
    unittest.main()
