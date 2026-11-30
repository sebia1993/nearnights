"""Fresh evidence for a retry; fixtures are not model inference."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
from studio.local_ai.runtime_evidence import runtime_evidence
from studio.local_ai.verified_enqueue import retry_verified


class VerifiedRetryTests(unittest.TestCase):
    def setUp(self):
        self.request = SimpleNamespace(model_id='base.safetensors', count=1, seed=43)
        self.row = dict(id='original', status='failed', request=self.request,
                        observation={'old': True})
        self.calls = Mock()
        self.calls.verify.return_value = SimpleNamespace(model_id=self.request.model_id,
            status='local_file_matched', sha256=ref.sha256, size_bytes=ref.size_bytes)
        self.runtime = runtime_evidence({'system': {'os': 'nt', 'comfyui_version': '0.3.99',
            'python_version': '3.12.10', 'pytorch_version': '2.8.0', 'ram_total': 32, 'ram_free': 16},
            'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                         'vram_total': 32, 'vram_free': 16}]}, 'CPU')
        self.calls.observe.return_value = self.runtime
        self.calls.retry.return_value = 'new-job'

    def run_retry(self):
        return retry_verified(self.row, self.calls.verify, self.calls.observe, self.calls.retry)

    def test_retry_uses_fresh_evidence_and_original_identity(self):
        self.assertEqual(self.run_retry(), 'new-job')
        self.assertEqual([c[0] for c in self.calls.mock_calls], ['verify', 'observe', 'retry'])
        self.calls.verify.assert_called_once_with('base.safetensors')
        args, kwargs = self.calls.retry.call_args
        self.assertEqual(args, ('original',))
        self.assertEqual(kwargs['observation']['runtime'], self.runtime)
        self.assertEqual(kwargs['observation']['model']['sha256'], ref.sha256)
        self.assertEqual(self.row['observation'], {'old': True})
        self.assertEqual(self.request.seed, 43)

    def test_unknown_or_completed_cannot_be_retried(self):
        for status in ('unknown', 'completed', 'running', 'queued', 'submitted'):
            with self.subTest(status=status):
                self.row['status'] = status
                with self.assertRaises(ValueError):
                    self.run_retry()
        self.assertEqual(self.calls.mock_calls, [])

    def test_ordinary_job_is_not_relabelled(self):
        del self.row['observation']
        with self.assertRaises(ValueError):
            self.run_retry()
        self.assertEqual(self.calls.mock_calls, [])

    def test_model_mismatch_prevents_retry(self):
        self.calls.verify.return_value.sha256 = '0' * 64
        with self.assertRaises(ValueError):
            self.run_retry()
        self.calls.observe.assert_not_called()
        self.calls.retry.assert_not_called()

    def test_runtime_failure_never_retries_without_observation(self):
        self.calls.observe.side_effect = RuntimeError('probe failed')
        with self.assertRaises(RuntimeError):
            self.run_retry()
        self.calls.retry.assert_not_called()

    def test_cancelled_original_can_be_retried(self):
        self.row['status'] = 'cancelled'
        self.assertEqual(self.run_retry(), 'new-job')
