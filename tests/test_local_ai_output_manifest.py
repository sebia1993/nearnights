"""Validate the published output envelope before the gallery or export trusts it."""
import json
import unittest

from studio.local_ai.output_manifest import decode_output_manifest


class OutputManifestTests(unittest.TestCase):
    def setUp(self):
        self.value = dict(job_id='job', batch_id='batch', prompt_id='prompt',
                          request={'seed': 42}, created_at='created', schema=1,
                          status='completed', sampler='euler', scheduler='normal',
                          sha256='a'*64, thumbnail_sha256='b'*64,
                          saved_at='2026-12-02T00:00:00+00:00')

    def decode(self, value):
        return decode_output_manifest(json.dumps(value).encode('utf-8'))

    def test_legacy_and_observed_envelopes(self):
        self.assertEqual(self.decode(self.value), self.value)
        observed = dict(self.value, observation={'schema': 1})
        self.assertEqual(self.decode(observed), observed)

    def test_schema_and_algorithm_are_exact(self):
        for updates in ({'schema': True}, {'schema': 1.0}, {'schema': 2},
                        {'status': 'running'}, {'sampler': 'other'}, {'scheduler': 'other'}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.decode(dict(self.value, **updates))

    def test_missing_and_unexpected_fields_rejected(self):
        for key in self.value:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.decode({k: v for k, v in self.value.items() if k != key})
        with self.assertRaises(ValueError):
            self.decode(dict(self.value, arbitrary='extra'))

    def test_invalid_digest_and_timestamp_rejected(self):
        for updates in ({'sha256': 'A'*64}, {'thumbnail_sha256': 'x'},
                        {'saved_at': 'not-a-date'}, {'saved_at': '2026-12-02T00:00:00'},
                        {'saved_at': None}, {'saved_at': '2026-12-02'}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.decode(dict(self.value, **updates))

    def test_ambiguous_json_rejected(self):
        raw = json.dumps(self.value)
        for altered in (raw[:-1] + ',"schema":1}', raw.replace('42', 'NaN'),
                        raw.replace('42', '1e400')):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                decode_output_manifest(altered.encode('utf-8'))
