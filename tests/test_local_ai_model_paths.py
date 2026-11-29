"""Managed checkpoint path tests use directories and fixture launch files only."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from studio.local_ai.config import RuntimeConfig, load_runtime_config, save_runtime_config, validate_runtime, runtime_command


class ManagedModelPathsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.install = self.root / 'portable'
        for name in ('python_embeded/python.exe', 'ComfyUI/main.py'):
            path = self.install / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.output = self.root / 'output'
        self.output.mkdir()
        self.models = self.root / '외장 모델 $HOME %TEMP%'
        self.models.mkdir()
        self.base = RuntimeConfig(self.install, 8188, 'CPU', True, self.output)
        self.settings = self.root / 'runtime.json'

    def configured(self):
        return replace(self.base, checkpoint_root=self.models)

    def test_round_trip_and_legacy_shape(self):
        save_runtime_config(self.base, self.settings)
        self.assertNotIn('checkpoint_root', json.loads(self.settings.read_text(encoding='utf-8')))
        self.assertIsNone(load_runtime_config(self.settings).checkpoint_root)
        save_runtime_config(self.configured(), self.settings)
        self.assertEqual(load_runtime_config(self.settings), self.configured())

    def test_requires_existing_absolute_local_folder_and_managed_mode(self):
        for bad in (replace(self.base, checkpoint_root=Path('relative')),
                    replace(self.base, checkpoint_root=self.root / 'absent'),
                    replace(self.configured(), managed=False),
                    replace(self.base, checkpoint_root=self.settings)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_runtime(bad)
        self.assertFalse((self.root / 'absent').exists())

    def test_missing_drive_does_not_recreate(self):
        save_runtime_config(self.configured(), self.settings)
        self.models.rmdir()
        with self.assertRaises(ValueError):
            load_runtime_config(self.settings)
        self.assertFalse(self.models.exists())

    def test_generated_file_is_separate_and_fixed_argv(self):
        from studio.local_ai.config import create_managed_model_paths
        original = self.install / 'ComfyUI' / 'extra_model_paths.yaml'
        original.write_text('keep original', encoding='utf-8')
        config = self.configured()
        first = create_managed_model_paths(config, self.root / 'app data')
        second = create_managed_model_paths(config, self.root / 'app data')
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, self.root / 'app data' / 'model-paths')
        self.assertEqual(json.loads(first.read_text(encoding='utf-8')), {'nearnights': {'checkpoints': str(self.models)}})
        args = runtime_command(config, model_paths_file=first)
        self.assertEqual(args[args.index('--extra-model-paths-config') + 1], str(first))
        self.assertIn('--disable-all-custom-nodes', args)
        self.assertIn('--offline', args)
        self.assertEqual(original.read_text(encoding='utf-8'), 'keep original')
        self.assertEqual(list(self.models.iterdir()), [])
        self.assertIsNone(create_managed_model_paths(self.base, self.root / 'unused'))
        self.assertFalse((self.root / 'unused').exists())

    def test_missing_or_modified_config_refused(self):
        from studio.local_ai.config import create_managed_model_paths
        config = self.configured()
        with self.assertRaises(ValueError):
            runtime_command(config)
        file = create_managed_model_paths(config, self.root)
        with self.assertRaises(ValueError):
            runtime_command(self.base, model_paths_file=file)
        file.write_text('{"nearnights": {"custom_nodes": "bad"}}', encoding='utf-8')
        with self.assertRaises(ValueError):
            runtime_command(config, model_paths_file=file)

    def test_unexpected_persisted_type_is_refused(self):
        save_runtime_config(self.base, self.settings)
        data = json.loads(self.settings.read_text(encoding='utf-8'))
        for bad in (None, True, [], 'relative'):
            self.settings.write_text(json.dumps(dict(data, checkpoint_root=bad)), encoding='utf-8')
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                load_runtime_config(self.settings)


if __name__ == '__main__':
    unittest.main()
