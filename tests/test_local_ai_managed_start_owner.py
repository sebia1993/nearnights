"""Managed startup must not mistake a foreign listener for its own engine."""
from contextlib import ExitStack
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from studio.local_ai.runtime import RuntimeController


class ManagedStartOwnerTests(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        self.runtime = object.__new__(RuntimeController)
        self.runtime.config = SimpleNamespace(managed=True, port=8188)
        self.runtime.data_dir = root
        self.runtime.startup_timeout = 5
        self.runtime._process = None
        self.runtime._cancel_source = None
        self.proc = Mock(pid=123)
        self.proc.poll.return_value = None
        stack.enter_context(patch.object(self.runtime, '_check_port'))
        stack.enter_context(patch('studio.local_ai.runtime.create_managed_model_paths', return_value=None))
        stack.enter_context(patch('studio.local_ai.runtime.runtime_command', return_value=['python.exe', '-s', str(root / 'main.py')]))
        stack.enter_context(patch('studio.local_ai.runtime.reviewed_sources_match', return_value=False))
        self.spawn = stack.enter_context(patch('studio.local_ai.runtime.subprocess.Popen', return_value=self.proc))
        self.probe = stack.enter_context(patch.object(self.runtime, 'probe', return_value={'devices': [{'type': 'cpu'}]}))
        stack.enter_context(patch.object(self.runtime, '_check_device'))
        self.owner = stack.enter_context(patch.object(self.runtime, 'owns_endpoint'))
        self.clock = stack.enter_context(patch('studio.local_ai.runtime.time.monotonic'))
        stack.enter_context(patch('studio.local_ai.runtime.time.sleep'))

    def test_foreign_or_unproven_listener_is_never_probed(self):
        self.owner.return_value = False
        self.clock.side_effect = [0, 1, 10]
        with self.assertRaises(RuntimeError):
            self.runtime.start()
        self.probe.assert_not_called()
        self.proc.terminate.assert_called_once()
        self.assertFalse(self.runtime.owns_process())

    def test_listener_lost_during_health_probe_fails_start(self):
        self.owner.side_effect = [True, False]
        self.clock.side_effect = [0, 1]
        with self.assertRaises(RuntimeError):
            self.runtime.start()
        self.probe.assert_called_once()
        self.proc.terminate.assert_called_once()
        self.assertFalse(self.runtime.owns_process())

    def test_owned_listener_can_appear_and_pass_health_probe(self):
        self.owner.side_effect = [False, True, True]
        self.clock.side_effect = [0, 1, 2]
        self.runtime.start()
        self.probe.assert_called_once()
        self.assertEqual(self.owner.call_count, 3)
        self.assertTrue(self.runtime.owns_process())
        self.proc.terminate.assert_not_called()
        self.runtime._stop_owned()

    def test_dll_restore_failure_terminates_only_just_spawned_child(self):
        from contextlib import contextmanager

        @contextmanager
        def restore_failure():
            yield
            raise OSError('restore failed')

        with patch('studio.local_ai.runtime.external_dll_scope', restore_failure):
            with self.assertRaises(OSError):
                self.runtime.start()
        self.probe.assert_not_called()
        self.proc.terminate.assert_called_once()
        self.assertFalse(self.runtime.owns_process())

    def test_dll_reset_failure_never_spawns(self):
        from contextlib import contextmanager

        @contextmanager
        def reset_failure():
            raise OSError('reset failed')
            yield

        with patch('studio.local_ai.runtime.external_dll_scope', reset_failure), patch('studio.local_ai.runtime.subprocess.Popen') as spawn:
            with self.assertRaises(OSError):
                self.runtime.start()
            spawn.assert_not_called()
        self.probe.assert_not_called()
        self.assertFalse(self.runtime.owns_process())

    def test_lifecycle_diagnostics_exclude_child_output_and_record_stop(self):
        self.owner.return_value = True
        self.clock.side_effect = [0, 1]
        self.runtime.start()
        path = self.runtime.log_path
        self.assertEqual(self.spawn.call_args.kwargs['stdout'], subprocess.DEVNULL)
        self.assertEqual(path.name, 'runtime-events.log')
        self.assertIn(' starting\n', path.read_text(encoding='ascii'))
        self.assertIn(' ready\n', path.read_text(encoding='ascii'))
        self.runtime.stop()
        self.assertIn(' stopped\n', path.read_text(encoding='ascii'))

    def test_diagnostic_failure_does_not_block_owned_process_cleanup(self):
        self.owner.return_value = False
        self.clock.side_effect = [0, 1, 10]
        with patch('studio.local_ai.runtime.RuntimeDiagnostics.record', return_value=False):
            with self.assertRaisesRegex(RuntimeError, '진단 로그 저장 불가'):
                self.runtime.start()
        self.proc.terminate.assert_called_once()
        self.assertFalse(self.runtime.owns_process())
