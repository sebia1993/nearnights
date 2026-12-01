from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from studio.local_ai.local_paths import resolve_local_path


class LocalPathTests(unittest.TestCase):
    def test_unc_and_device_prefix_rejected_before_resolution(self):
        for value in (r'\\server\share\models', '//server/share/models', r'\\?\UNC\server\share', r'\\.\PhysicalDrive0'):
            with self.subTest(value=value), patch('pathlib.Path.resolve') as resolve:
                with self.assertRaises(ValueError):
                    resolve_local_path(value)
                resolve.assert_not_called()

    def test_relative_and_control_characters_rejected(self):
        for value in ('relative/folder', 'C:\x00bad', 'C:\nfolder', 'C:\rfolder'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                resolve_local_path(value)

    def test_local_unicode_and_spaces_preserved(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / '한글 folder'
            path.mkdir()
            self.assertEqual(resolve_local_path(path), path.resolve())

    def test_mapped_network_drive_rejected_before_resolution(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            with patch('studio.local_ai.local_paths.sys.platform', 'win32'), patch('studio.local_ai.local_paths._windows_drive_type', return_value=4), patch('pathlib.Path.resolve') as resolve:
                with self.assertRaises(ValueError):
                    resolve_local_path(path)
                resolve.assert_not_called()

    def test_resolved_remote_target_rejected(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            with patch('studio.local_ai.local_paths.sys.platform', 'win32'), patch('studio.local_ai.local_paths._windows_drive_type', side_effect=[3, 4]):
                with self.assertRaises(ValueError):
                    resolve_local_path(path)

    def test_local_removable_and_fixed_allowed_unavailable_denied(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            expected = path.resolve()
            with patch('studio.local_ai.local_paths.sys.platform', 'win32'):
                for kind in (2, 3, 5, 6):
                    with self.subTest(kind=kind), patch('studio.local_ai.local_paths._windows_drive_type', return_value=kind):
                        self.assertEqual(resolve_local_path(path), expected)
                for kind in (0, 1, 4):
                    with self.subTest(kind=kind), patch('studio.local_ai.local_paths._windows_drive_type', return_value=kind), self.assertRaises(ValueError):
                        resolve_local_path(path)
