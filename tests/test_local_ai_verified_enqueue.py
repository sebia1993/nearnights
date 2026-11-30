"""Explicit single-job pre-enqueue evidence; no actual model inference."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
from studio.local_ai.runtime_evidence import runtime_evidence
from studio.local_ai.verified_enqueue import enqueue_verified


class VerifiedEnqueueTests(unittest.TestCase):
    def setUp(self):
        self.request = SimpleNamespace(model_id='base.safetensors', count=1)
        self.proof = SimpleNamespace(model_id=self.request.model_id, status='local_file_matched',
                                     sha256=ref.sha256, size_bytes=ref.size_bytes)
        self.runtime = runtime_evidence({'system': {'os': 'nt', 'comfyui_version': '0.3.99',
            'python_version': '3.12.10', 'pytorch_version': '2.8.0', 'ram_total': 32, 'ram_free': 16},
            'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                         'vram_total': 32, 'vram_free': 16}]}, 'CPU')
        self.calls = Mock()
        self.calls.verify.return_value = self.proof
        self.calls.observe.return_value = self.runtime
        self.calls.enqueue.return_value = ['job']

    def run_request(self):
        return enqueue_verified(self.request, self.calls.verify, self.calls.observe, self.calls.enqueue)

    def test_fresh_model_and_runtime_observations_precede_atomic_enqueue(self):
        self.assertEqual(self.run_request(), ['job'])
        self.assertEqual([c[0] for c in self.calls.mock_calls], ['verify', 'observe', 'enqueue'])
        self.calls.verify.assert_called_once_with(self.request.model_id)
        evidence = self.calls.enqueue.call_args.kwargs['observation']
        self.assertEqual(evidence['model']['sha256'], ref.sha256)
        self.assertEqual(evidence['runtime'], self.runtime)
        self.assertEqual(evidence['stage'], 'before_enqueue')

    def test_wrong_model_cannot_be_relabelled(self):
        self.proof.model_id = 'other.safetensors'
        with self.assertRaises(ValueError):
            self.run_request()
        self.calls.observe.assert_not_called()
        self.calls.enqueue.assert_not_called()

    def test_multi_image_request_rejected_before_hashing(self):
        self.request.count = 4
        with self.assertRaises(ValueError):
            self.run_request()
        self.calls.verify.assert_not_called()
        self.calls.enqueue.assert_not_called()

    def test_runtime_failure_never_falls_back_to_unobserved_enqueue(self):
        self.calls.observe.side_effect = RuntimeError('probe failed')
        with self.assertRaises(RuntimeError):
            self.run_request()
        self.calls.enqueue.assert_not_called()

    def test_bad_model_hash_never_enqueues(self):
        self.proof.sha256 = '0' * 64
        with self.assertRaises(ValueError):
            self.run_request()
        self.calls.enqueue.assert_not_called()

    def test_unexpected_runtime_fields_rejected(self):
        self.runtime['argv'] = ['private']
        with self.assertRaises(ValueError):
            self.run_request()
        self.calls.enqueue.assert_not_called()
