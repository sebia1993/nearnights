"""Suspension is not a terminal engine outcome and never edits the ledger."""
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

from studio.local_ai.suspend import suspend_unknown


class SuspensionTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(id='u', status='unknown', cancel_requested=True),
                     dict(id='q', status='queued', cancel_requested=False),
                     dict(id='c', status='completed', output_path='original.png')]
        self.before = deepcopy(self.rows)
        self.store = SimpleNamespace(list_jobs=lambda: self.rows)
        self.runtime = Mock()

    def test_shared_suspension_preserves_all_rows_and_does_not_stop_engine(self):
        self.runtime.owns_process.return_value = False
        suspend_unknown(self.store, self.runtime, 'u')
        self.runtime.stop.assert_not_called()
        self.assertEqual(self.rows, self.before)

    def test_explicit_managed_suspension_stops_only_owned_process_and_preserves_rows(self):
        self.runtime.owns_process.return_value = True
        suspend_unknown(self.store, self.runtime, 'u')
        self.runtime.stop.assert_called_once_with()
        self.assertEqual(self.rows, self.before)

    def test_stale_unknown_or_other_active_job_refuses_before_engine_action(self):
        for rows in ([dict(id='u', status='running')],
                     [dict(id='other', status='unknown')],
                     [dict(id='u', status='unknown'), dict(id='r', status='submitted')],
                     [dict(id='u', status='unknown'), dict(id='r', status='unknown')]):
            with self.subTest(rows=rows):
                self.store.list_jobs = lambda: rows
                with self.assertRaises(RuntimeError):
                    suspend_unknown(self.store, self.runtime, 'u')
        self.runtime.owns_process.assert_not_called()
        self.runtime.stop.assert_not_called()

    def test_stop_failure_is_not_success_and_preserves_rows(self):
        self.runtime.owns_process.return_value = True
        self.runtime.stop.side_effect = OSError('stop failed')
        with self.assertRaises(OSError):
            suspend_unknown(self.store, self.runtime, 'u')
        self.assertEqual(self.rows, self.before)
