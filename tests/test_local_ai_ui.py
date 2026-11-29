"""Setup wizard tests: no model downloads or engine launch."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
import gc
import tkinter as tk

from studio.local_ai.config import load_runtime_config
from studio.local_ai.setup_wizard import SetupWizard, config_from_fields, check_connection


class SetupTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.output = self.root / '한글 output'
        self.output.mkdir()
        self.path = self.root / 'settings.json'
        self.fields = dict(root='', output=str(self.output), port='8188', profile='CPU', managed=False)

    def test_shared_config_needs_output_but_not_install(self):
        config = config_from_fields(self.fields)
        self.assertFalse(config.managed)
        self.assertEqual(config.output, self.output)
        self.assertEqual(config.port, 8188)
        for invalid in ('0', '65536', '127.0.0.1', '8.5'):
            with self.subTest(port=invalid), self.assertRaises(ValueError):
                config_from_fields(dict(self.fields, port=invalid))
        with self.assertRaises(ValueError):
            config_from_fields(dict(self.fields, output=''))

    def test_managed_setup_requires_install(self):
        with self.assertRaises(ValueError):
            config_from_fields(dict(self.fields, managed=True, root=str(self.root)))
        for relative in ('python_embeded/python.exe', 'ComfyUI/main.py'):
            file = self.root / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        self.assertTrue(config_from_fields(dict(self.fields, managed=True, root=str(self.root))).managed)

    def test_connection_check_is_read_only_even_for_managed(self):
        config = config_from_fields(self.fields)
        with patch('studio.local_ai.setup_wizard.RuntimeController') as runtime:
            runtime.return_value.probe.return_value = {'system': {'comfyui_version': 'fixture'}, 'devices': [{'type': 'cpu'}]}
            self.assertIn('fixture', check_connection(config))
            runtime.return_value.start.assert_not_called()
            runtime.return_value.stop.assert_not_called()
            runtime.return_value._check_device.assert_called_once()

    def test_first_use_save_and_reload_widget(self):
        root = tk.Tk()
        # LIFO cleanup: destroy first, then collect on the Tk owner thread.
        self.addCleanup(gc.collect)
        self.addCleanup(root.destroy)
        root.withdraw()
        wizard = SetupWizard(root, config_path=self.path)
        self.assertFalse(self.path.exists())
        for key, value in self.fields.items():
            wizard.vars[key].set(value)
        wizard.save()
        self.assertEqual(load_runtime_config(self.path).output, self.output)
        second = SetupWizard(root, config_path=self.path)
        self.assertEqual(second.vars['output'].get(), str(self.output))
        self.assertEqual(second.vars['port'].get(), '8188')

    def test_invalid_saved_config_never_overwritten_on_open(self):
        self.path.write_text('broken', encoding='utf-8')
        root = tk.Tk()
        # LIFO cleanup: destroy first, then collect on the Tk owner thread.
        self.addCleanup(gc.collect)
        self.addCleanup(root.destroy)
        root.withdraw()
        wizard = SetupWizard(root, config_path=self.path)
        self.assertIn('설정', wizard.status.get())
        self.assertEqual(self.path.read_text(encoding='utf-8'), 'broken')


    def test_optional_model_folder_is_explicit_managed_setup(self):
        for relative in ('python_embeded/python.exe', 'ComfyUI/main.py'):
            file = self.root / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        models = self.root / '외장 모델'
        models.mkdir()
        fields = dict(self.fields, managed=True, root=str(self.root), checkpoint_root=str(models))
        self.assertEqual(config_from_fields(fields).checkpoint_root, models)
        with self.assertRaises(ValueError):
            config_from_fields(dict(fields, managed=False))
        root = tk.Tk()
        self.addCleanup(gc.collect)
        self.addCleanup(root.destroy)
        root.withdraw()
        wizard = SetupWizard(root, config_path=self.path)
        for key, value in fields.items():
            wizard.vars[key].set(value)
        wizard.save()
        self.assertEqual(load_runtime_config(self.path).checkpoint_root, models)
        second = SetupWizard(root, config_path=self.path)
        self.assertEqual(second.vars['checkpoint_root'].get(), str(models))


if __name__ == '__main__':
    main()
