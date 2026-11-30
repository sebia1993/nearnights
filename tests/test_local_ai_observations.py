import copy
import unittest

from studio.local_ai.observations import canonical_observation
from studio.local_ai.provenance import SDXL_BASE_REFERENCE
from studio.local_ai.runtime_evidence import runtime_evidence


def example_observation():
    ref = SDXL_BASE_REFERENCE
    runtime = runtime_evidence({
        'system': {'os': 'fixture', 'comfyui_version': '0.1.0',
                   'python_version': '3.12.0', 'pytorch_version': '2.8.0',
                   'ram_total': 1024, 'ram_free': 512},
        'devices': [{'type': 'cpu', 'name': 'fixture CPU', 'index': None,
                     'vram_total': 1024, 'vram_free': 512}],
    }, 'CPU')
    return {'schema': 1, 'stage': 'before_enqueue', 'runtime': runtime,
            'model': {'status': 'local_file_matched', 'model_id': ref.filename,
                      'sha256': ref.sha256, 'size_bytes': ref.size_bytes,
                      'revision': ref.revision, 'license_id': ref.license_id}}


class ObservationTests(unittest.TestCase):
    def test_round_trip_does_not_alias_input(self):
        value = example_observation()
        result = canonical_observation(value, SDXL_BASE_REFERENCE.filename)
        self.assertEqual(result, value)
        value['runtime']['devices'][0]['name'] = 'changed'
        self.assertNotEqual(result, value)

    def test_model_must_match_request_and_reference(self):
        value = example_observation()
        with self.assertRaises(ValueError):
            canonical_observation(value, 'different.safetensors')
        for key, bad in [('sha256', 'f'*64), ('size_bytes', 1), ('revision', 'bad'),
                         ('license_id', 'unknown'), ('status', 'engine_loaded')]:
            altered = copy.deepcopy(value)
            altered['model'][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                canonical_observation(altered, SDXL_BASE_REFERENCE.filename)

    def test_extra_fields_and_overclaims_rejected(self):
        for parent, key, bad in [('runtime', 'argv', ['private']),
                                 ('runtime', 'status', 'gpu_verified'),
                                 ('runtime', 'profile', 'GPU'),
                                 ('model', 'path', '/private/file')]:
            value = example_observation()
            value[parent][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                canonical_observation(value, SDXL_BASE_REFERENCE.filename)
        value = example_observation()
        value['offline_verified'] = True
        with self.assertRaises(ValueError):
            canonical_observation(value, SDXL_BASE_REFERENCE.filename)

    def test_invalid_shape_or_schema_rejected(self):
        for value in (None, [], {}, dict(example_observation(), schema=True),
                      dict(example_observation(), stage='engine_loaded')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                canonical_observation(value, SDXL_BASE_REFERENCE.filename)


if __name__ == '__main__':
    unittest.main()
