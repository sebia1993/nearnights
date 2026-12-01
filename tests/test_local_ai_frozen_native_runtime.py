import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from studio.local_ai.build_native_runtime import (
    observe_build_native_runtime, write_frozen_native_report, review_frozen_native_report,
)


class FrozenNativeRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve() / 'native.json'
        self.sha = 'a' * 40
        self.host = {'scope': 'build_python_runtime_only', 'openssl': 'OpenSSL 3.0.16',
                     'sqlite': '3.49.1', 'zlib': '1.3.1', 'tcl_patchlevel': '8.6.15',
                     'pillow_features': {'jpg': '8.0', 'xcb': None}}

    def report(self, **changes):
        data = {'schema': 1, 'source_sha': self.sha,
                'runtime': dict(self.host, scope='frozen_app_runtime_only')}
        data.update(changes)
        self.path.write_text(json.dumps(data), encoding='utf-8')

    def test_source_process_cannot_write_frozen_observation(self):
        with self.assertRaises(ValueError):
            write_frozen_native_report(self.path, self.sha)
        self.assertFalse(self.path.exists())

    def test_frozen_writer_exclusive_and_scope(self):
        with patch('sys.frozen', True, create=True):
            write_frozen_native_report(self.path, self.sha)
            data = json.loads(self.path.read_text(encoding='utf-8'))
            self.assertEqual(data['source_sha'], self.sha)
            self.assertEqual(data['runtime']['scope'], 'frozen_app_runtime_only')
            with self.assertRaises(FileExistsError):
                write_frozen_native_report(self.path, self.sha)
        self.assertEqual(observe_build_native_runtime()['scope'], 'build_python_runtime_only')

    def test_review_core_match_and_explicit_optional_difference(self):
        self.report(runtime=dict(self.host, scope='frozen_app_runtime_only',
                                 pillow_features={'jpg': '8.0'}))
        review = review_frozen_native_report(self.path, self.sha, self.host)
        self.assertEqual(review['runtime']['sqlite'], '3.49.1')
        self.assertEqual(review['pillow_feature_differences'], ['xcb'])
        self.assertNotIn('security_verified', review)

    def test_wrong_source_or_core_version_rejected(self):
        self.report(source_sha='b' * 40)
        with self.assertRaises(ValueError):
            review_frozen_native_report(self.path, self.sha, self.host)
        self.report(runtime=dict(self.host, scope='frozen_app_runtime_only', sqlite='3.48.0'))
        with self.assertRaises(ValueError):
            review_frozen_native_report(self.path, self.sha, self.host)

    def test_bad_scope_schema_and_feature_inventory_rejected(self):
        for bad in (self.host, dict(self.host, scope='frozen_app_runtime_only', pillow_features={'bad\n': None}),
                    dict(self.host, scope='frozen_app_runtime_only', openssl=True)):
            self.report(runtime=bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review_frozen_native_report(self.path, self.sha, self.host)
        self.report(schema=True)
        with self.assertRaises(ValueError):
            review_frozen_native_report(self.path, self.sha, self.host)

    def test_duplicate_json_key_or_oversized_report_rejected(self):
        self.path.write_text('{"schema":1,"schema":1}', encoding='utf-8')
        with self.assertRaises(ValueError):
            review_frozen_native_report(self.path, self.sha, self.host)
        self.path.write_bytes(b'x' * 65537)
        with self.assertRaises(ValueError):
            review_frozen_native_report(self.path, self.sha, self.host)
