"""Read-only queued-work diagnostics; never a dispatch or ledger mutation."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from studio.local_ai.queue_status import queued_display_rows, queue_wait_guidance


class QueueWaitTests(TestCase):
    def setUp(self):
        self.rows = [{'id': 'a', 'status': 'queued'}, {'id': 'b', 'status': 'completed'}]
        self.runtime = SimpleNamespace(config=SimpleNamespace(managed=True), owns_endpoint=Mock(return_value=False))

    def test_unowned_listener_preserves_queue_and_original_rows(self):
        result = queued_display_rows(self.rows, self.runtime)
        self.assertEqual(result[0]['status'], 'queued')
        self.assertEqual(result[0]['queue_wait_reason'], 'managed_listener_unconfirmed')
        self.assertNotIn('queue_wait_reason', self.rows[0])
        self.assertEqual(result[1], self.rows[1])
        self.runtime.owns_endpoint.assert_called_once_with()
        self.assertIn('자동 재전송 금지', queue_wait_guidance(result))

    def test_fresh_owned_snapshot_clears_warning(self):
        self.assertTrue(queue_wait_guidance(queued_display_rows(self.rows, self.runtime)))
        self.runtime.owns_endpoint.return_value = True
        self.assertEqual(queued_display_rows(self.rows, self.runtime), self.rows)
        self.assertEqual(queue_wait_guidance(queued_display_rows(self.rows, self.runtime)), '')

    def test_shared_or_legacy_sessions_do_not_probe_ownership(self):
        self.runtime.config.managed = False
        self.assertEqual(queued_display_rows(self.rows, self.runtime), self.rows)
        self.assertEqual(queued_display_rows(self.rows, SimpleNamespace()), self.rows)
        self.runtime.owns_endpoint.assert_not_called()

    def test_active_or_empty_queue_does_not_report_listener_wait(self):
        for status in ('unknown', 'submitted', 'running'):
            rows = self.rows + [{'id': 'c', 'status': status}]
            self.assertEqual(queued_display_rows(rows, self.runtime), rows)
        self.assertEqual(queued_display_rows([self.rows[1]], self.runtime), [self.rows[1]])
        self.runtime.owns_endpoint.assert_not_called()

    def test_nonboolean_ownership_is_unconfirmed(self):
        self.runtime.owns_endpoint.return_value = 1
        self.assertTrue(queue_wait_guidance(queued_display_rows(self.rows, self.runtime)))
        self.assertEqual(queue_wait_guidance([{'status': 'completed', 'queue_wait_reason': 'managed_listener_unconfirmed'}]), '')
        self.assertEqual(queue_wait_guidance([{'status': 'queued', 'queue_wait_reason': 'unexpected'}]), '')
