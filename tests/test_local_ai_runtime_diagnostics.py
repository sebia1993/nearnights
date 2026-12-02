import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.local_ai.runtime_diagnostics import RuntimeDiagnostics, MAX_BYTES


class RuntimeDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.log = RuntimeDiagnostics(self.root)

    def test_bounded_fixed_events_and_retention(self):
        for _ in range(700):
            self.assertTrue(self.log.record('starting'))
        self.assertTrue(self.log.record('ready'))
        raw = self.log.path.read_bytes()
        self.assertLessEqual(len(raw), MAX_BYTES)
        self.assertIn(b' ready\n', raw)
        self.assertNotIn(b'private prompt', raw)
        with self.assertRaises(ValueError):
            self.log.record('private prompt')
        self.assertEqual(list(self.log.path.parent.glob('*.log')), [self.log.path])

    def test_unrelated_legacy_log_preserved(self):
        self.log.path.parent.mkdir(parents=True)
        legacy = self.log.path.parent / 'comfyui-existing.log'
        legacy.write_text('legacy')
        self.assertTrue(self.log.record('starting'))
        self.assertEqual(legacy.read_text(), 'legacy')

    def test_write_failure_does_not_escape_or_claim_success(self):
        with patch('studio.local_ai.runtime_diagnostics.WorkerLease.__enter__', side_effect=OSError('disk full')):
            self.assertFalse(self.log.record('start_failed'))
        self.assertFalse(self.log.path.exists())
        self.assertTrue(self.log.record('stopped'))

    def test_linked_destination_is_not_written(self):
        self.log.path.parent.mkdir(parents=True)
        original = self.root / 'unrelated.txt'
        original.write_text('preserve')
        try:
            self.log.path.hardlink_to(original)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertFalse(self.log.record('starting'))
        self.assertEqual(original.read_text(), 'preserve')


if __name__ == '__main__':
    unittest.main()
