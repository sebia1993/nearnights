import io
import sys
import tempfile
import unittest
from unittest.mock import patch

from studio import __main__ as entry
from studio.local_ai.build_identity import read_build_identity, write_build_identity


class SmokeExitTests(unittest.TestCase):
    def run_smoke(self, callback, stderr):
        with patch.object(sys, 'argv', ['studio', '--smoke-local-ai-resources',
                                       '--expected-source-sha', 'b' * 40]), \
                patch.object(sys, 'stderr', stderr), \
                patch.object(entry, 'smoke_local_ai_resources', side_effect=callback):
            return entry.main()

    def test_success_returns_normally(self):
        self.assertIsNone(self.run_smoke(lambda expected: None, None))

    def test_wrong_sha_exits_three_without_stderr(self):
        with tempfile.TemporaryDirectory() as root:
            write_build_identity(root, 'a' * 40)
            with self.assertRaises(SystemExit) as exit:
                self.run_smoke(lambda expected: read_build_identity(root, expected), None)
            self.assertEqual(exit.exception.code, 3)

    def test_missing_identity_is_not_expected_mismatch(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(SystemExit) as exit:
                self.run_smoke(lambda expected: read_build_identity(root, expected), None)
            self.assertEqual(exit.exception.code, 1)

    def test_native_report_only_after_successful_identity_smoke(self):
        with tempfile.TemporaryDirectory() as root:
            from pathlib import Path
            from studio.local_ai import build_native_runtime
            target = Path(root) / 'native.json'
            with patch.object(sys, 'argv', ['studio', '--smoke-local-ai-resources',
                                           '--expected-source-sha', 'a' * 40,
                                           '--native-runtime-report', str(target)]), \
                    patch.object(entry, 'smoke_local_ai_resources') as check, \
                    patch.object(build_native_runtime, 'write_frozen_native_report') as writer:
                entry.main()
                check.assert_called_once_with('a' * 40)
                writer.assert_called_once_with(target, 'a' * 40)
                writer.reset_mock()
                check.side_effect = RuntimeError('identity failed')
                with self.assertRaises(SystemExit) as exit:
                    entry.main()
                self.assertEqual(exit.exception.code, 1)
                writer.assert_not_called()

    def test_native_report_requires_expected_sha_and_smoke(self):
        with patch.object(sys, 'argv', ['studio', '--native-runtime-report', 'native.json']), \
                self.assertRaises(SystemExit) as exit:
            entry.main()
        self.assertEqual(exit.exception.code, 2)

    def test_other_failure_has_diagnostic_and_distinct_exit(self):
        def broken(expected):
            raise RuntimeError('resource failure')
        stream = io.StringIO()
        with self.assertRaises(SystemExit) as exit:
            self.run_smoke(broken, stream)
        self.assertEqual(exit.exception.code, 1)
        self.assertIn('resource failure', stream.getvalue())


if __name__ == '__main__':
    unittest.main()
