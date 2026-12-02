import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from studio.local_ai.config import RuntimeConfig, load_runtime_config, save_runtime_config, validate_runtime


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / '한글 output'
        self.output.mkdir()
        self.config_path = self.root / 'settings' / 'runtime.json'
        self.config = RuntimeConfig(self.root, 8188, 'CPU', False, self.output)

    def test_missing_config_returns_none(self):
        self.assertIsNone(load_runtime_config(self.config_path))

    def test_round_trip_and_localappdata_default(self):
        with patch.dict('os.environ', {'LOCALAPPDATA': str(self.root)}):
            path = save_runtime_config(self.config)
            expected = self.root / 'NearNights' / 'LocalAI' / 'runtime.json'
            self.assertEqual(path, expected.resolve())
            self.assertTrue(path.samefile(expected))
            self.assertEqual(load_runtime_config(), validate_runtime(self.config))
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(Path(saved["root"]), self.root.resolve())
            self.assertEqual(Path(saved["output"]), self.output.resolve())
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['schema'], 1)

    def test_rejects_invalid_or_unexpected_fields(self):
        save_runtime_config(self.config, self.config_path)
        data = json.loads(self.config_path.read_text(encoding='utf-8'))
        for change in ({'port': True}, {'managed': 'false'}, {'schema': 2}, {'root': 'relative'}, {'extra': 'unexpected'}):
            with self.subTest(change=change):
                self.config_path.write_text(json.dumps(data | change), encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_runtime_config(self.config_path)
        self.config_path.write_text('{broken', encoding='utf-8')
        with self.assertRaises(ValueError):
            load_runtime_config(self.config_path)

    def test_missing_output_drive_not_silently_recreated(self):
        save_runtime_config(self.config, self.config_path)
        self.output.rmdir()
        with self.assertRaises(ValueError):
            load_runtime_config(self.config_path)
        self.assertFalse(self.output.exists())

    def test_failed_save_preserves_previous_file(self):
        save_runtime_config(self.config, self.config_path)
        old = self.config_path.read_bytes()
        with patch('os.replace', side_effect=OSError('disk write failed')):
            with self.assertRaises(OSError):
                save_runtime_config(RuntimeConfig(self.root, 8189, 'CPU', False, self.output), self.config_path)
        self.assertEqual(self.config_path.read_bytes(), old)
        self.assertEqual(list(self.config_path.parent.iterdir()), [self.config_path])

    def test_mapped_output_rejected_before_config_write(self):
        with patch('studio.local_ai.local_paths.sys.platform', 'win32'), patch('studio.local_ai.local_paths._windows_drive_type', side_effect=[3, 3, 4]):
            with self.assertRaises(ValueError):
                save_runtime_config(self.config, self.config_path)
        self.assertFalse(self.config_path.exists())

    def test_explicit_mapped_config_read_rejected_before_open(self):
        with patch('studio.local_ai.local_paths.sys.platform', 'win32'), patch('studio.local_ai.local_paths._windows_drive_type', return_value=4), patch('pathlib.Path.open') as opened:
            with self.assertRaises(ValueError):
                load_runtime_config(self.config_path)
            opened.assert_not_called()

    def test_explicit_mapped_config_write_rejected_before_mkdir(self):
        with patch('studio.local_ai.local_paths.sys.platform', 'win32'), patch('studio.local_ai.local_paths._windows_drive_type', side_effect=[3, 3, 3, 3, 4]), patch('pathlib.Path.mkdir') as mkdir:
            with self.assertRaises(ValueError):
                save_runtime_config(self.config, self.config_path)
            mkdir.assert_not_called()
        self.assertFalse(self.config_path.parent.exists())

    def test_guard_detects_drive_type_change(self):
        from studio.local_ai.storage_guard import DirectoryIdentity
        guard = DirectoryIdentity(self.output.resolve())
        with patch('studio.local_ai.local_paths.sys.platform', 'win32'), patch('studio.local_ai.local_paths._windows_drive_type', return_value=4):
            with self.assertRaises(OSError):
                guard.check()


if __name__ == '__main__':
    unittest.main()
