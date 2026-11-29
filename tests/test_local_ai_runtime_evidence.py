import unittest
from copy import deepcopy

from studio.local_ai.runtime_evidence import runtime_evidence


class RuntimeEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.stats = {'system': {'os': 'nt', 'comfyui_version': '0.3.99',
                                'python_version': '3.12.10 (build info)',
                                'pytorch_version': '2.8.0+cu128',
                                'ram_total': 32 * 1024**3, 'ram_free': 16 * 1024**3,
                                'argv': ['main.py', 'PRIVATE PATH']},
                      'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                                   'vram_total': 32 * 1024**3, 'vram_free': 16 * 1024**3}]}

    def test_cpu_observation_is_not_inference_or_version_lock(self):
        result = runtime_evidence(self.stats, 'CPU')
        self.assertEqual(result['status'], 'runtime_reported_only')
        self.assertEqual(result['python_version'], '3.12.10')
        self.assertEqual(result['pytorch_version'], '2.8.0+cu128')
        self.assertEqual(result['devices'][0]['type'], 'cpu')
        self.assertNotIn('argv', result)
        self.assertNotIn('PRIVATE PATH', repr(result))
        self.assertNotIn('windows_11_verified', result)

    def test_cuda_report_is_not_rtx_or_gpu_verification(self):
        self.stats['devices'][0].update(type='cuda', name='cuda:0 NVIDIA RTX test', index=0)
        result = runtime_evidence(self.stats, 'GPU')
        self.assertEqual(result['devices'][0]['type'], 'cuda')
        self.assertEqual(result['status'], 'runtime_reported_only')
        self.assertNotIn('gpu_verified', result)

    def test_mismatched_profile_rejected(self):
        with self.assertRaises(ValueError):
            runtime_evidence(self.stats, 'GPU')
        self.stats['devices'][0]['type'] = 'cuda'
        with self.assertRaises(ValueError):
            runtime_evidence(self.stats, 'CPU')

    def test_missing_and_malformed_values_rejected(self):
        for key, value in [('pytorch_version', ''), ('python_version', 'unknown'),
                           ('ram_total', True), ('ram_free', -1), ('ram_free', 99 * 1024**3)]:
            stats = deepcopy(self.stats)
            stats['system'][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                runtime_evidence(stats, 'CPU')
        for key, value in [('vram_total', 0), ('vram_free', -1), ('index', True), ('name', 'bad\nname')]:
            stats = deepcopy(self.stats)
            stats['devices'][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                runtime_evidence(stats, 'CPU')

    def test_unknown_extra_fields_are_not_copied(self):
        self.stats['devices'][0]['private'] = 'secret'
        self.stats['system']['private'] = 'secret'
        self.assertNotIn('secret', repr(runtime_evidence(self.stats, 'CPU')))

    def test_unsupported_profile_or_malformed_topology_rejected(self):
        with self.assertRaises(ValueError):
            runtime_evidence(self.stats, 'AUTO')
        for devices in ([], {}, [None]):
            stats = deepcopy(self.stats)
            stats['devices'] = devices
            with self.subTest(devices=devices), self.assertRaises(ValueError):
                runtime_evidence(stats, 'CPU')
