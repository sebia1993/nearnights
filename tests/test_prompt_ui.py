"""Task 5 RED: prompt form state, validation, confirmation and shared retry selection."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock

from studio.core import Settings
from studio.prompt.parser import parse_prompt
from studio.prompt.panel import PromptController, analysis_to_settings, select_retry_jobs


class PromptUiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.blender = self.root / "blender.exe"
        self.blender.touch()
        self.controller = PromptController()

    def ready(self, prompt="AI chip, blue neon, 4 images"):
        self.controller.set_prompt(prompt)
        self.assertTrue(self.controller.analyze().ready)

    def settings(self):
        return self.controller.build_settings(str(self.blender), str(self.root), "CPU")

    def test_analysis_requires_confirmation_and_prompt_change_invalidates(self):
        self.ready()
        self.assertFalse(self.controller.can_generate)
        with self.assertRaises(ValueError):
            self.settings()
        self.controller.confirm()
        self.assertTrue(self.controller.can_generate)
        self.assertEqual(self.settings().count, 4)
        self.controller.set_prompt("sphere")
        self.assertFalse(self.controller.can_generate)
        with self.assertRaises(ValueError):
            self.settings()

    def test_invalid_input_cannot_invoke_generation(self):
        callback = Mock()
        for prompt in ("", "AI chip and cat", "AI chip, left copy space, right copy space"):
            self.controller.set_prompt(prompt)
            self.assertFalse(self.controller.analyze().ready)
            self.assertFalse(self.controller.can_generate)
            with self.assertRaises(ValueError):
                self.controller.confirm()
            with self.assertRaises(ValueError):
                callback(self.settings())
        callback.assert_not_called()

    def test_edit_revalidates_and_updates_explicit_locks(self):
        self.ready()
        self.controller.confirm()
        self.controller.edit({"object_color": "#FF0000", "camera": "front"})
        self.assertFalse(self.controller.can_generate)
        self.controller.confirm()
        spec = self.settings().scene_spec
        self.assertEqual(spec["object_color"], "#FF0000")
        self.assertIn("object_color", spec["locked_fields"])
        self.assertIn("camera", spec["locked_fields"])
        self.assertEqual(spec["emission_color"], "#008CFF")
        self.assertEqual(spec["count"], 4)
        with self.assertRaises(ValueError):
            self.controller.edit({"script": "arbitrary.py"})
        self.assertFalse(self.controller.can_generate)

    def test_invalid_edit_cannot_reuse_old_confirmation(self):
        self.ready()
        self.controller.confirm()
        with self.assertRaises(ValueError):
            self.controller.edit({"width": 8192, "height": 8192})
        self.assertFalse(self.controller.can_generate)
        with self.assertRaises(ValueError):
            self.settings()

    def test_category_ratio_quality_export_selection(self):
        self.ready("sphere")
        self.controller.edit({"template": "product", "object_kind": "round_podium",
                              "width": 6000, "height": 3375, "percent": 50,
                              "samples": 64, "image_format": "JPEG", "save_blend": True})
        self.controller.confirm()
        result = self.settings()
        self.assertEqual((result.percent, result.samples), (50, 64))
        self.assertEqual(result.scene_spec["template"], "product")
        self.assertEqual((result.scene_spec["width"], result.scene_spec["height"]), (6000, 3375))
        self.assertEqual(result.scene_spec["image_format"], "JPEG")
        self.assertTrue(result.scene_spec["save_blend"])
        self.assertEqual(result.output, str(self.root))
        self.assertEqual(result.prompt_text, "sphere")
        result.validate()

    def test_settings_conversion_preserves_explicit_count_and_manual_contract(self):
        result = analysis_to_settings(parse_prompt("AI chip, blue neon, 4 images"),
                                      str(self.blender), str(self.root), "CPU")
        self.assertEqual(result.count, 4)
        self.assertEqual(result.scene_spec["count"], 4)
        result.validate()
        manual = Settings(str(self.blender), str(self.root), device="CPU")
        manual.validate()
        self.assertIsNone(manual.scene_spec)
        with self.assertRaises(ValueError):
            analysis_to_settings(parse_prompt("AI chip and cat"), str(self.blender), str(self.root), "CPU")

    def test_selected_retry_never_falls_back_to_all_or_includes_success(self):
        for mode in ("manual", "prompt"):
            jobs = {"1": {"status": "completed", "seed": 117, "mode": mode},
                    "2": {"status": "failed", "seed": 118, "mode": mode},
                    "3": {"status": "cancelled", "seed": 119, "mode": mode}}
            self.assertEqual(select_retry_jobs(jobs, ("1",)), [])
            self.assertEqual(select_retry_jobs(jobs, ("1", "3")), [jobs["3"]])
            self.assertEqual(select_retry_jobs(jobs, ()), [jobs["2"], jobs["3"]])
            self.assertEqual(select_retry_jobs(jobs, ("missing",)), [])


if __name__ == "__main__":
    unittest.main()
