"""Explicit batch observations are snapshots, not per-image inference evidence."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
from studio.local_ai.runtime_evidence import runtime_evidence
from studio.local_ai.verified_enqueue import enqueue_verified, enqueue_verified_batch


class VerifiedBatchTests(unittest.TestCase):
    def setUp(self):
        self.request = SimpleNamespace(model_id=ref.filename, count=4, seed=42)
        self.calls = Mock()
        self.calls.verify.return_value = SimpleNamespace(model_id=ref.filename,
            status='local_file_matched', sha256=ref.sha256, size_bytes=ref.size_bytes)
        self.calls.observe.return_value = runtime_evidence({'system': {'os': 'nt',
            'comfyui_version': '0.3.99', 'python_version': '3.12.10',
            'pytorch_version': '2.8.0', 'ram_total': 32, 'ram_free': 16},
            'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                         'vram_total': 32, 'vram_free': 16}]}, 'CPU')
        self.calls.enqueue.return_value = ['a', 'b', 'c', 'd']

    def run_batch(self):
        return enqueue_verified_batch(self.request, self.calls.verify,
                                      self.calls.observe, self.calls.enqueue)

    def test_batch_uses_one_explicit_snapshot_and_one_atomic_enqueue(self):
        self.assertEqual(self.run_batch(), ['a', 'b', 'c', 'd'])
        self.assertEqual([c[0] for c in self.calls.mock_calls], ['verify', 'observe', 'enqueue'])
        args, kwargs = self.calls.enqueue.call_args
        self.assertIs(args[0], self.request)
        self.assertEqual(kwargs['observation']['stage'], 'before_batch_enqueue')
        self.assertEqual(kwargs['observation']['model']['sha256'], ref.sha256)
        self.assertEqual(kwargs['observation']['runtime'], self.calls.observe.return_value)

    def test_invalid_count_and_single_job_contract(self):
        for count in (True, 0, 1, 101, 2.5):
            self.request.count = count
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.run_batch()
        self.request.count = 4
        with self.assertRaises(ValueError):
            enqueue_verified(self.request, self.calls.verify, self.calls.observe, self.calls.enqueue)
        self.assertEqual(self.calls.mock_calls, [])

    def test_wrong_model_and_bad_digest_never_enqueue(self):
        self.calls.verify.return_value.model_id = 'other.safetensors'
        with self.assertRaises(ValueError):
            self.run_batch()
        self.calls.verify.return_value.model_id = ref.filename
        self.calls.verify.return_value.sha256 = '0' * 64
        with self.assertRaises(ValueError):
            self.run_batch()
        self.calls.observe.assert_not_called()
        self.calls.enqueue.assert_not_called()

    def test_runtime_failure_has_no_fallback(self):
        self.calls.observe.side_effect = RuntimeError('probe failed')
        with self.assertRaises(RuntimeError):
            self.run_batch()
        self.calls.enqueue.assert_not_called()

    def test_invalid_runtime_observation_has_no_fallback(self):
        self.calls.observe.return_value['argv'] = ['private']
        with self.assertRaises(ValueError):
            self.run_batch()
        self.calls.enqueue.assert_not_called()
