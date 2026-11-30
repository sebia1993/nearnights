import unittest
from importlib.metadata import PackageNotFoundError
from unittest.mock import patch

from studio.local_ai.build_dependencies import BUILD_DEPENDENCY_PINS, inspect_build_dependencies


class FakeDistribution:
    def __init__(self, version, metadata=None):
        self.version = version
        self.metadata = metadata or {}


class BuildDependencyTests(unittest.TestCase):
    def test_inventory_includes_transitive_versions_and_license_metadata(self):
        def lookup(name):
            return FakeDistribution(BUILD_DEPENDENCY_PINS[name], {
                'License-Expression': 'MIT', 'License': 'legacy text',
            })
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lookup):
            evidence = inspect_build_dependencies()
        self.assertEqual(set(evidence), set(BUILD_DEPENDENCY_PINS))
        self.assertEqual(evidence['packaging']['version'], '26.4')
        self.assertEqual(evidence['altgraph']['license_expression'], 'MIT')
        self.assertIn('pyinstaller-hooks-contrib', evidence)
        self.assertEqual(evidence['PyInstaller']['license_metadata'], 'legacy text')

    def test_missing_dependency_blocks_build(self):
        def lookup(name):
            if name == 'pefile':
                raise PackageNotFoundError(name)
            return FakeDistribution(BUILD_DEPENDENCY_PINS[name])
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lookup):
            with self.assertRaisesRegex(ValueError, 'pefile'):
                inspect_build_dependencies()

    def test_transitive_version_drift_blocks_build(self):
        def lookup(name):
            return FakeDistribution('0.0' if name == 'altgraph' else BUILD_DEPENDENCY_PINS[name])
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lookup):
            with self.assertRaisesRegex(ValueError, 'altgraph'):
                inspect_build_dependencies()

    def test_unknown_license_metadata_not_fabricated(self):
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lambda n: FakeDistribution(BUILD_DEPENDENCY_PINS[n])):
            evidence = inspect_build_dependencies()
        self.assertIsNone(evidence['Pillow']['license_expression'])
        self.assertIsNone(evidence['Pillow']['license_metadata'])

    def test_license_metadata_is_bounded(self):
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lambda n: FakeDistribution(BUILD_DEPENDENCY_PINS[n], {'License': 'x' * 10000})):
            evidence = inspect_build_dependencies()
        self.assertLessEqual(len(evidence['Pillow']['license_metadata']), 2048)
        self.assertTrue(evidence['Pillow']['license_metadata_truncated'])


if __name__ == '__main__':
    unittest.main()
