import unittest
from unittest.mock import Mock

from studio.local_ai.build_native_runtime import observe_pillow, observe_build_native_runtime


class BuildNativeRuntimeTests(unittest.TestCase):
    def test_supported_features_sorted_and_missing_version_explicit(self):
        features = Mock()
        features.get_supported.return_value = ['webp', 'xcb', 'jpg']
        features.version.side_effect = {'webp': '1.6.0', 'xcb': None, 'jpg': '6.2'}.__getitem__
        self.assertEqual(list(observe_pillow(features)), ['jpg', 'webp', 'xcb'])
        self.assertEqual(observe_pillow(features)['xcb'], None)

    def test_duplicate_or_invalid_features_rejected(self):
        for values in (['jpg', 'jpg'], ['bad\nname'], ['x'] * 65, [None]):
            features = Mock()
            features.get_supported.return_value = values
            with self.subTest(values=values), self.assertRaises(ValueError):
                observe_pillow(features)
            features.version.assert_not_called()

    def test_invalid_version_not_silently_accepted(self):
        for value in ('', 'bad\nversion', 'x' * 129, 42):
            features = Mock()
            features.get_supported.return_value = ['jpg']
            features.version.return_value = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                observe_pillow(features)

    def test_probe_failure_propagates(self):
        features = Mock()
        features.get_supported.return_value = ['jpg']
        features.version.side_effect = RuntimeError('probe failed')
        with self.assertRaises(RuntimeError):
            observe_pillow(features)

    def test_real_host_observation_is_not_frozen_evidence(self):
        import ssl
        import sqlite3
        import zlib
        from PIL import features
        observed = observe_build_native_runtime()
        self.assertEqual(observed['scope'], 'build_python_runtime_only')
        self.assertEqual(observed['openssl'], ssl.OPENSSL_VERSION)
        self.assertEqual(observed['sqlite'], sqlite3.sqlite_version)
        self.assertEqual(observed['zlib'], zlib.ZLIB_RUNTIME_VERSION)
        self.assertEqual(observed['pillow_features'], observe_pillow(features))
        self.assertTrue(observed['tcl_patchlevel'])
        self.assertNotIn('security_verified', observed)


if __name__ == '__main__':
    unittest.main()
