import gc
import tkinter as tk
import unittest
from unittest.mock import patch

from studio.local_ai.options import GenerationOptions, PRESETS, random_start_seed


class OptionsTests(unittest.TestCase):
    def test_approved_presets(self):
        self.assertEqual(tuple(PRESETS.values()), ((512, 512), (1024, 1024), (1216, 832), (832, 1216), (1344, 768), (768, 1344)))

    def test_random_start_reserves_space_for_sequential_batch(self):
        for count in (1, 4, 100):
            limit = 2**64 - count + 1
            with patch('studio.local_ai.options.randbelow', return_value=limit - 1) as random:
                self.assertEqual(random_start_seed(str(count)) + count - 1, 2**64 - 1)
                random.assert_called_once_with(limit)

    def test_invalid_count_never_draws_random_seed(self):
        for count in ('', '0', '101', '1.5', '-1'):
            with self.subTest(count=count), patch('studio.local_ai.options.randbelow') as random:
                with self.assertRaises(ValueError):
                    random_start_seed(count)
                random.assert_not_called()

    def test_real_widget_changes_only_explicitly_selected_fields(self):
        root = tk.Tk()
        root.withdraw()
        try:
            fields = {k: tk.StringVar(root, v) for k, v in dict(width='1024', height='1024', seed='7', count='4').items()}
            status = tk.StringVar(root, '')
            controls = GenerationOptions(root, fields, status)
            self.assertEqual(fields['seed'].get(), '7')
            controls.preset.set('1216 × 832')
            controls.apply_preset()
            self.assertEqual((fields['width'].get(), fields['height'].get()), ('1216', '832'))
            self.assertEqual(controls.preset.get(), '')
            fields['width'].set('1280')
            controls.apply_preset()
            self.assertEqual(fields['width'].get(), '1280')
            with patch('studio.local_ai.options.randbelow', return_value=42):
                controls.random_button.invoke()
            self.assertEqual(fields['seed'].get(), '42')
            fields['count'].set('101')
            controls.random_button.invoke()
            self.assertEqual(fields['seed'].get(), '42')
            self.assertIn('수량', status.get())
        finally:
            root.destroy()
            gc.collect()


if __name__ == '__main__':
    unittest.main()
