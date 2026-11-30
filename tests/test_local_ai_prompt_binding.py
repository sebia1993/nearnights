from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import uuid

from studio.local_ai.controller import JobController


class PromptBindingTests(unittest.TestCase):
    def setUp(self):
        self.pid = str(uuid.uuid4())
        self.job = {'id': 'job', 'status': 'unknown', 'prompt_id': None,
                    'client_id': str(uuid.uuid4()), 'cancel_requested': False,
                    'request': SimpleNamespace(seed=0)}
        self.store = Mock()
        self.store.list_jobs.return_value = []
        self.store.claim_next.return_value = self.job
        self.store.get.return_value = self.job
        self.store.bind_prompt.side_effect = ValueError('Prompt already belongs to a different job')
        self.client = Mock()
        self.client.submit.return_value = self.pid
        self.output = Mock()
        self.ctrl = JobController(self.client, self.store, None, self.output)

    def assert_held(self):
        self.store.mark_unknown.assert_called_once()
        self.assertEqual(self.store.mark_unknown.call_args.args[0], 'job')
        self.assertEqual(self.ctrl.events.get_nowait()['status'], 'unknown')
        self.store.mark_failed.assert_not_called()
        self.store.mark_completed.assert_not_called()
        self.client.delete_pending.assert_not_called()
        self.output.save.assert_not_called()

    def test_conflicting_post_response_remains_unknown(self):
        with patch('studio.local_ai.controller.build_workflow', return_value={}):
            self.ctrl.run_pending()
        self.assert_held()
        self.client.submit.assert_called_once()

    def test_conflicting_recovered_pending_id_does_not_delete(self):
        self.job['cancel_requested'] = True
        self.store.list_jobs.return_value = [self.job]
        with patch('studio.local_ai.controller.collect_matches', return_value={self.pid: ('pending', None)}):
            self.ctrl.reconcile()
        self.assert_held()
        self.client.submit.assert_not_called()

    def test_conflicting_recovered_history_does_not_finish(self):
        self.store.list_jobs.return_value = [self.job]
        with patch('studio.local_ai.controller.collect_matches', return_value={self.pid: ('history', {})}):
            self.ctrl.reconcile()
        self.assert_held()
        self.client.submit.assert_not_called()

    def test_unexpected_storage_error_is_not_suppressed(self):
        self.store.bind_prompt.side_effect = OSError('disk failure')
        with patch('studio.local_ai.controller.build_workflow', return_value={}):
            with self.assertRaises(OSError):
                self.ctrl.run_pending()
        self.store.mark_unknown.assert_not_called()


if __name__ == '__main__':
    unittest.main()
