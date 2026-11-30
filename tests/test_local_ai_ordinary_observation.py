"""Ordinary generation metadata is not official model verification."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from studio.local_ai.observations import canonical_observation, ordinary_observation
from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
from studio.local_ai.runtime_evidence import runtime_evidence


class OrdinaryObservationTests(unittest.TestCase):
    def setUp(self):
        self.request = SimpleNamespace(model_id=ref.filename, count=1)
        self.runtime = runtime_evidence({'system': {'os': 'nt', 'comfyui_version': '0.46.0',
            'python_version': '3.12.10', 'pytorch_version': '2.8.0', 'ram_total': 32, 'ram_free': 16},
            'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                         'vram_total': 32, 'vram_free': 16}]}, 'CPU')
        self.observe = Mock(return_value=self.runtime)

    def test_official_filename_is_not_proof(self):
        value = ordinary_observation(self.request, self.observe)
        self.assertEqual(value['model'], dict(status='not_verified', model_id=ref.filename,
            sha256=None, size_bytes=None, revision=None, license_id=None))
        self.assertEqual(value['runtime'], self.runtime)
        self.assertEqual(value['stage'], 'before_enqueue')
        self.observe.assert_called_once_with()

    def test_batch_one_snapshot_and_copy(self):
        self.request.count = 4
        value = ordinary_observation(self.request, self.observe)
        self.assertEqual(value['stage'], 'before_batch_enqueue')
        self.observe.assert_called_once_with()
        self.runtime['devices'][0]['name'] = 'changed'
        self.assertNotEqual(value['runtime'], self.runtime)

    def test_no_unverified_hash_license_or_other_model(self):
        for key, bad in [('sha256', ref.sha256), ('size_bytes', ref.size_bytes),
                         ('license_id', ref.license_id), ('revision', ref.revision),
                         ('model_id', 'other.safetensors'), ('status', 'engine_loaded')]:
            value = ordinary_observation(self.request, self.observe)
            value['model'][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                canonical_observation(value, self.request.model_id)

    def test_probe_error_no_fabricated_observation(self):
        self.observe.side_effect = RuntimeError('probe failed')
        with self.assertRaises(RuntimeError):
            ordinary_observation(self.request, self.observe)

    def test_invalid_count_before_probe(self):
        for count in (True, 0, 101, 2.5):
            self.request.count = count
            with self.assertRaises(ValueError):
                ordinary_observation(self.request, self.observe)
        self.observe.assert_not_called()
