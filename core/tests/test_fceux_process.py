"""Emulator cleanup must preserve assertions without leaking the child."""
import subprocess
import unittest
from unittest.mock import Mock, patch
from fceux_process import stop


class EmulatorCleanupTests(unittest.TestCase):
    def test_group_permission_denial_still_stops_and_reaps_our_child(self):
        child=Mock(pid=123);child.poll.return_value=None
        with patch('fceux_process.os.killpg', side_effect=PermissionError):
            stop(child)
        child.terminate.assert_called_once_with()
        child.wait.assert_called_once_with(timeout=1)
        child.kill.assert_not_called()

    def test_child_exit_during_group_signal_is_harmless(self):
        child=Mock(pid=123);child.poll.side_effect=[None,0]
        with patch('fceux_process.os.killpg', side_effect=ProcessLookupError):
            stop(child)
        child.terminate.assert_not_called()
        child.wait.assert_called_once_with(timeout=1)

    def test_unresponsive_child_gets_bounded_kill_after_terminate(self):
        child=Mock(pid=123);child.poll.return_value=None
        child.wait.side_effect=[subprocess.TimeoutExpired('emulator',1),0]
        with patch('fceux_process.os.killpg', side_effect=PermissionError):
            stop(child)
        child.terminate.assert_called_once_with();child.kill.assert_called_once_with()
        self.assertEqual([c.kwargs for c in child.wait.call_args_list], [{'timeout':1},{'timeout':3}])

    def test_failure_to_signal_the_child_is_not_reported_as_success(self):
        child=Mock(pid=123);child.poll.return_value=None
        child.terminate.side_effect=PermissionError
        with patch('fceux_process.os.killpg', side_effect=PermissionError):
            with self.assertRaises(PermissionError):stop(child)
