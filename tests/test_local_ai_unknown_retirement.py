import sqlite3
import unittest
from unittest.mock import Mock

from studio.local_ai.unknown_retirement import (
    ensure_retirement_table, retire_unknown_row, restart_for_recovery,
)


class RetirementTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        self.conn.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, status TEXT)')
        self.conn.executemany('INSERT INTO jobs VALUES (?,?)', [('old', 'unknown'), ('next', 'queued')])
        ensure_retirement_table(self.conn)
        self.conn.commit()

    def test_retirement_preserves_raw_unknown_and_queued_work(self):
        with self.conn:
            retire_unknown_row(self.conn, 'old', 'stamp')
        self.assertEqual(self.conn.execute('SELECT * FROM jobs ORDER BY id').fetchall(),
                         [('next', 'queued'), ('old', 'unknown')])
        self.assertEqual(self.conn.execute('SELECT job_id, retired_at FROM job_retirements').fetchall(),
                         [('old', 'stamp')])
        with self.assertRaises(ValueError):
            retire_unknown_row(self.conn, 'old', 'later')

    def test_stale_or_other_active_rows_rejected(self):
        for job in ('next', 'missing'):
            with self.assertRaises(ValueError):
                retire_unknown_row(self.conn, job, 'stamp')
        self.conn.execute("INSERT INTO jobs VALUES ('other','running')")
        with self.assertRaises(ValueError):
            retire_unknown_row(self.conn, 'old', 'stamp')
        self.assertEqual(self.conn.execute('SELECT * FROM job_retirements').fetchall(), [])

    def test_rollback_preserves_blocking_unknown(self):
        with self.assertRaises(RuntimeError):
            with self.conn:
                retire_unknown_row(self.conn, 'old', 'stamp')
                raise RuntimeError('write failed')
        self.assertEqual(self.conn.execute('SELECT * FROM job_retirements').fetchall(), [])


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.runtime = Mock()
        self.runtime.config.managed = True
        self.runtime.owns_endpoint.return_value = True
        self.runtime.owns_process.return_value = False
        self.client = Mock()
        self.empty = {'queue_pending': [], 'queue_running': []}
        self.client.queue.return_value = self.empty
        self.client.history_recent.return_value = {}
        self.check = Mock()
        self.no_match = Mock(return_value={})

    def call(self):
        restart_for_recovery(self.runtime, self.client, self.no_match, self.check)

    def test_owned_reset_and_recheck_before_retirement(self):
        self.call()
        self.runtime.stop.assert_called_once_with()
        self.runtime.start.assert_called_once_with()
        self.assertEqual(self.client.queue.call_count, 2)
        self.assertEqual(self.check.call_count, 3)

    def test_shared_or_unowned_never_stopped(self):
        self.runtime.config.managed = False
        with self.assertRaises(RuntimeError):
            self.call()
        self.runtime.config.managed = True
        self.runtime.owns_endpoint.return_value = False
        with self.assertRaises(RuntimeError):
            self.call()
        self.runtime.stop.assert_not_called()

    def test_existing_queue_or_history_blocks_reset(self):
        self.client.queue.return_value = {'queue_pending': [['foreign']], 'queue_running': []}
        with self.assertRaises(RuntimeError):
            self.call()
        self.client.queue.return_value = self.empty
        for evidence in (None, {'existing': ('history', {})}):
            self.no_match.return_value = evidence
            with self.assertRaises(RuntimeError):
                self.call()
        self.runtime.stop.assert_not_called()

    def test_failed_stop_or_restart_never_returns_success(self):
        self.runtime.owns_process.return_value = True
        with self.assertRaises(RuntimeError):
            self.call()
        self.runtime.start.assert_not_called()
        self.runtime.owns_process.return_value = False
        self.runtime.start.side_effect = RuntimeError('failed start')
        with self.assertRaises(RuntimeError):
            self.call()

    def test_new_engine_not_empty_or_binding_changed_rejected(self):
        self.client.queue.side_effect = [self.empty, {'queue_pending': [], 'queue_running': [['foreign']]}]
        with self.assertRaises(RuntimeError):
            self.call()
        self.client.queue.side_effect = None
        self.check.side_effect = [None, None, RuntimeError('binding changed')]
        with self.assertRaises(RuntimeError):
            self.call()


if __name__ == '__main__':
    unittest.main()
