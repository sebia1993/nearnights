"""Build-host license evidence only, not redistribution clearance."""
import hashlib
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from studio.local_ai.build_dependencies import BUILD_DEPENDENCY_PINS, inspect_build_dependencies


class Distribution:
    def __init__(self, root, version, files):
        self.root = root
        self.version = version
        self.files = files
        self.metadata = {'License-Expression': 'MIT'}

    def locate_file(self, path):
        return self.root / path


class BuildLicenseTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.relative = 'example-1.dist-info/licenses/vendor/LICENSE.txt'
        p = self.root / self.relative
        p.parent.mkdir(parents=True)
        p.write_bytes(b'example license text\n')

    def inspect(self, files):
        def lookup(name):
            return Distribution(self.root, BUILD_DEPENDENCY_PINS[name], files if name == 'Pillow' else None)
        with patch('studio.local_ai.build_dependencies.distribution', side_effect=lookup):
            return inspect_build_dependencies()['Pillow']['license_files']

    def test_records_actual_bytes_and_relative_names_only(self):
        result = self.inspect([PurePosixPath(self.relative), PurePosixPath('example-1.dist-info/METADATA')])
        self.assertEqual(result, {'status': 'observed', 'files': [{'path': self.relative,
            'size_bytes': 21, 'sha256': hashlib.sha256(b'example license text\n').hexdigest()}]})

    def test_absent_file_inventory_is_not_clearance(self):
        self.assertEqual(self.inspect(None), {'status': 'inventory_unavailable', 'files': []})
        self.assertEqual(self.inspect([PurePosixPath('example-1.dist-info/METADATA')]),
                         {'status': 'no_matching_files', 'files': []})

    def test_missing_or_oversized_matching_file_blocks(self):
        p = self.root / self.relative
        p.unlink()
        with self.assertRaises(ValueError):
            self.inspect([PurePosixPath(self.relative)])
        p.write_bytes(b'x' * (2 * 1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            self.inspect([PurePosixPath(self.relative)])

    def test_traversal_and_duplicate_matching_paths_block(self):
        for paths in ([PurePosixPath('example-1.dist-info/licenses/../LICENSE')],
                      [PurePosixPath(self.relative)] * 2):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                self.inspect(paths)

    def test_legacy_notice_and_nonstandard_license_name(self):
        paths = ['example-1.dist-info/NOTICE', 'example-1.dist-info/licenses/third-party.txt']
        for name in paths:
            (self.root / name).write_text('notice', encoding='utf-8')
        self.assertEqual([f['path'] for f in self.inspect(list(map(PurePosixPath, paths)))['files']], sorted(paths))
