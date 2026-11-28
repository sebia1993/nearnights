import unittest
from studio.prompt.parser import parse_prompt
from studio.prompt.schema import SceneSpec
from studio.prompt.validator import validate_spec


class PromptTests(unittest.TestCase):
    def ready(self, text):
        result = parse_prompt(text)
        self.assertTrue(result.ready, (result.errors, result.unsupported))
        self.assertIsNotNone(result.spec)
        return result.spec

    def test_bilingual_technology(self):
        ko = self.ready("검은색 배경에 금속 AI 반도체 칩, 파란색 네온, 오른쪽 여백, 6000×4000, 4장")
        en = self.ready("black background, metal AI chip, blue neon, right copy space, 6000x4000, 4 images")
        self.assertEqual(ko.to_dict(), en.to_dict())
        self.assertEqual((ko.template, ko.background_color, ko.emission_color, ko.material),
                         ("technology", "#000000", "#008CFF", "metal"))
        self.assertEqual((ko.subject_position, ko.copy_space), ("left", "right"))
        self.assertEqual((ko.width, ko.height, ko.count), (6000, 4000, 4))
        self.assertIn("emission_color", ko.locked_fields)

    def test_object_count_not_render_count(self):
        spec = self.ready("구체 3개, 무광, 보라색, 4장")
        self.assertEqual((spec.template, spec.object_kind, spec.object_count, spec.count),
                         ("abstract", "sphere", 3, 4))
        self.assertEqual(spec.material, "matte")
        self.assertEqual(spec.object_color, "#8000FF")

    def test_product_and_defaults(self):
        spec = self.ready("원형 제품 전시대, 스튜디오 조명")
        self.assertEqual((spec.template, spec.object_kind, spec.lighting), ("product", "round_podium", "studio"))
        self.assertEqual((spec.width, spec.height, spec.percent, spec.samples, spec.count, spec.seed),
                         (6000, 4000, 25, 32, 1, 117))

    def test_color_roles_and_hex(self):
        spec = self.ready("AI chip, black background, gold object, #FF00AA emission")
        self.assertEqual((spec.background_color, spec.object_color, spec.emission_color),
                         ("#000000", "#FFD700", "#FF00AA"))
        self.assertTrue({"background_color", "object_color", "emission_color"}.issubset(spec.locked_fields))

    def test_normalized_case_punctuation(self):
        self.assertEqual(self.ready("ＡＩ ＣＨＩＰ； BLUE NEON").to_dict(),
                         self.ready("AI chip, blue neon").to_dict())

    def test_ratio_quality_and_explicit_resolution(self):
        spec = self.ready("sphere, 9:16, final quality, JPEG, save blend")
        self.assertEqual((spec.width, spec.height, spec.percent, spec.samples, spec.image_format, spec.save_blend),
                         (3375, 6000, 100, 96, "JPEG", True))
        self.assertFalse(parse_prompt("sphere, 1:1, 6000x4000").ready)

    def test_other_properties(self):
        spec = self.ready("cube, 2 objects, size 1.5, rotation 45 degrees, glass, top view, gradient background, minimal")
        self.assertEqual((spec.object_kind, spec.object_count, spec.object_scale, spec.rotation_deg),
                         ("cube", 2, 1.5, 45.0))
        self.assertEqual((spec.material, spec.camera, spec.background_style, spec.style),
                         ("glass", "top", "gradient", "minimal"))

    def test_unsupported_and_conflicting_input(self):
        for text in ("", "   ", "고양이", "AI 칩과 고양이", "AI chip, flying dog",
                     "파랑 말고 빨강 AI 칩", "AI chip, not blue",
                     "AI 칩, 왼쪽 여백, 오른쪽 여백", "AI 칩, 중앙 배치, 오른쪽 여백",
                     "AI 칩 10000장", "AI 칩 8192x8192", "AI 칩, 255x256",
                     "AI chip, 4 images, 5 images", "sphere and cube", "AI chip; import os",
                     "sphere " + "x"*4096):
            with self.subTest(text=text[:80]):
                result = parse_prompt(text)
                self.assertFalse(result.ready)
                self.assertTrue(result.errors or result.unsupported)

    def test_schema_roundtrip_and_strict_types(self):
        spec = self.ready("AI chip")
        raw = spec.to_dict()
        self.assertEqual(SceneSpec.from_dict(raw), spec)
        validate_spec(spec)
        for invalid in ({"source": "evil.py"}, {"script": "evil.py"}, {"schema_version": 2},
                        {"template": "unknown"}, {"object_kind": "sphere"}, {"count": True},
                        {"width": 8192, "height": 8192}, {"object_scale": float("nan")},
                        {"locked_fields": ["source"]}, {"background_color": "black"},
                        {"copy_space": "right", "subject_position": "right"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                SceneSpec.from_dict(dict(raw, **invalid))


if __name__ == "__main__":
    unittest.main()
