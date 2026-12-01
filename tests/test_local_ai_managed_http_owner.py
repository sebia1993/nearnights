"""Point-in-time managed endpoint checks must not turn uncertain POSTs into retries."""
from unittest import TestCase
from unittest.mock import Mock, patch

from studio.local_ai.client import ComfyClient, EngineError, SubmissionUnknown


class ManagedHttpOwnerTests(TestCase):
    def setUp(self):
        self.owner = Mock(return_value=True)
        self.connection = Mock()
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = b'{"ok": true}'
        factory = patch('studio.local_ai.client.HTTPConnection', return_value=self.connection)
        self.factory = factory.start()
        self.addCleanup(factory.stop)

    def client(self):
        return ComfyClient(8188, endpoint_owner=self.owner)

    def test_unowned_endpoint_never_sends_prompt(self):
        self.owner.return_value = False
        with self.assertRaises(EngineError) as error:
            self.client()._request('POST', '/prompt', {}, submitting=True)
        self.assertNotIsInstance(error.exception, SubmissionUnknown)
        self.factory.assert_not_called()

    def test_lost_after_prompt_send_is_unknown_even_on_rejection(self):
        self.owner.side_effect = [True, False]
        self.response.status = 400
        with self.assertRaises(SubmissionUnknown):
            self.client()._request('POST', '/prompt', {}, submitting=True)
        self.connection.request.assert_called_once()
        self.connection.close.assert_called_once()

    def test_lost_while_reading_prompt_response_is_unknown(self):
        self.owner.side_effect = [True, True, False]
        with self.assertRaises(SubmissionUnknown):
            self.client()._request('POST', '/prompt', {}, submitting=True)
        self.connection.close.assert_called_once()

    def test_lost_while_reading_history_is_not_evidence(self):
        self.owner.side_effect = [True, True, False]
        with self.assertRaises(EngineError) as error:
            self.client()._request('GET', '/history')
        self.assertNotIsInstance(error.exception, SubmissionUnknown)
        self.connection.close.assert_called_once()

    def test_owned_and_shared_request_compatibility(self):
        self.assertEqual(self.client()._request('GET', '/queue'), {'ok': True})
        self.assertEqual(self.owner.call_count, 3)
        self.owner.reset_mock()
        self.assertEqual(ComfyClient(8188)._request('GET', '/queue'), {'ok': True})
        self.owner.assert_not_called()


class ManagedDispatchAndProbeTests(TestCase):
    def test_unowned_managed_endpoint_keeps_queued_jobs_unclaimed(self):
        from threading import RLock
        from types import SimpleNamespace
        from studio.local_ai.controller import JobController
        controller = object.__new__(JobController)
        controller._lock = RLock()
        controller._active = Mock(return_value=None)
        controller.reconcile = Mock()
        controller.store = Mock()
        controller.store.claim_next.return_value = None
        controller.runtime = SimpleNamespace(config=SimpleNamespace(managed=True),
                                             owns_endpoint=Mock(return_value=False))
        controller.run_pending()
        controller.store.claim_next.assert_not_called()
        controller._active.return_value = {'id': 'active'}
        controller.run_pending()
        controller.reconcile.assert_called_once()
        controller.store.claim_next.assert_not_called()
        controller._active.return_value = None
        controller.runtime.owns_endpoint.return_value = True
        controller.run_pending()
        controller.store.claim_next.assert_called_once()

    def test_managed_probe_rejects_foreign_listener_and_lost_ownership(self):
        from types import SimpleNamespace
        from studio.local_ai.runtime import RuntimeController
        runtime = object.__new__(RuntimeController)
        runtime.config = SimpleNamespace(managed=True, port=8188)
        runtime.owns_endpoint = Mock(return_value=False)
        connection = Mock()
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"ok": true}'
        with patch('studio.local_ai.runtime.HTTPConnection', return_value=connection) as factory:
            with self.assertRaises(RuntimeError):
                runtime._get_json('/system_stats')
            factory.assert_not_called()
            runtime.owns_endpoint.side_effect = [True, False]
            with self.assertRaises(RuntimeError):
                runtime._get_json('/system_stats')
            connection.close.assert_called_once()
            runtime.owns_endpoint.side_effect = None
            runtime.owns_endpoint.return_value = True
            self.assertEqual(runtime._get_json('/system_stats'), {'ok': True})
            runtime.config.managed = False
            runtime.owns_endpoint.reset_mock()
            self.assertEqual(runtime._get_json('/system_stats'), {'ok': True})
            runtime.owns_endpoint.assert_not_called()
