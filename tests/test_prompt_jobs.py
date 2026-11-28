"""Task 4 RED: real planning, image files and subprocess cancellation."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image
from studio.core import Batch, Settings, plan_jobs, plan_retry, command
from studio.prompt.schema import SceneSpec
from studio.rendering.variation import variant_spec
from studio.rendering.export import inspect_output
from studio.rendering.thumbnails import make_thumbnail


class PromptJobTests(unittest.TestCase):
    def spec(self, **changes):
        base = SceneSpec(template="abstract", object_kind="sphere", count=3,
                         seed=100, width=1024, height=768, samples=4,
                         emission_color="#FF00AA",
                         locked_fields=("emission_color",), save_blend=True,
                         image_format="JPEG")
        return replace(base, **changes)

    def settings(self, directory, spec=None):
        spec = spec or self.spec()
        return Settings(sys.executable, directory, count=spec.count, seed=spec.seed,
                        percent=spec.percent, samples=spec.samples, device="CPU",
                        scene_spec=spec.to_dict(), prompt_text="보라색 구체")

    def test_variations_deterministic_and_locked(self):
        spec = self.spec()
        first = [variant_spec(spec, i) for i in range(3)]
        self.assertEqual(first, [variant_spec(spec, i) for i in range(3)])
        self.assertEqual([s.seed for s in first], [100, 101, 102])
        self.assertTrue(all(s.emission_color == "#FF00AA" for s in first))
        self.assertTrue(all(s.width == 1024 and s.height == 768 for s in first))
        self.assertEqual(len({s.seed for s in first}), 3)
        self.assertGreater(len({(s.camera, s.lighting, s.rotation_deg, s.object_scale) for s in first}), 1)
        frozen = self.spec(vary=False)
        self.assertEqual(variant_spec(frozen, 1).rotation_deg, frozen.rotation_deg)
        for index in (-1, 3, True):
            with self.subTest(index=index), self.assertRaises(ValueError):
                variant_spec(spec, index)

    def test_manifest_paths_and_seed(self):
        with tempfile.TemporaryDirectory() as root:
            settings = self.settings(root)
            batch, jobs = plan_jobs(settings)
            other, repeated = plan_jobs(settings)
            self.assertNotEqual(batch, other)
            self.assertEqual(len(jobs), 3)
            self.assertEqual([j["seed"] for j in jobs], [100, 101, 102])
            self.assertEqual(json.loads((batch/"manifest.json").read_text(encoding="utf-8")), jobs)
            for job, repeat in zip(jobs, repeated):
                self.assertEqual(job["prompt_text"], "보라색 구체")
                self.assertEqual(job["resolved_spec"], repeat["resolved_spec"])
                self.assertEqual(SceneSpec.from_dict(job["resolved_spec"]).seed, job["seed"])
                self.assertEqual(Path(job["image"]).parent, batch)
                self.assertEqual(Path(job["image"]).suffix.lower(), ".jpg")
                self.assertEqual(Path(job["blend"]).parent, batch)
                self.assertEqual(Path(job["blend"]).suffix.lower(), ".blend")
                self.assertNotIn("source", job)
                self.assertEqual(command(settings, job)[-1], job["config"])

    def test_retry_preserves_resolved_scene_and_success(self):
        with tempfile.TemporaryDirectory() as root:
            settings = self.settings(root)
            batch, jobs = plan_jobs(settings)
            for job, state in zip(jobs, ("completed", "failed", "cancelled")):
                job["status"] = state
            original = Path(jobs[0]["image"])
            original.write_bytes(b"keep original")
            retry, new = plan_retry(settings, jobs)
            self.assertNotEqual(retry, batch)
            self.assertEqual([j["seed"] for j in new], [101, 102])
            self.assertEqual([j["resolved_spec"] for j in new], [j["resolved_spec"] for j in jobs[1:]])
            self.assertEqual(original.read_bytes(), b"keep original")
            self.assertTrue(all(j["status"] == "queued" for j in new))
            changed = dict(jobs[1], resolved_spec=dict(jobs[1]["resolved_spec"], emission_color="#000000"))
            with self.assertRaises(ValueError):
                plan_retry(settings, [changed])
            with self.assertRaises(ValueError):
                plan_retry(settings, [jobs[1], jobs[1]])

    def test_strict_json_and_safe_command(self):
        with tempfile.TemporaryDirectory() as root:
            settings = self.settings(root)
            for key in ("source", "script"):
                bad = replace(settings, scene_spec=dict(settings.scene_spec, **{key:"evil.py"}))
                with self.assertRaises(ValueError):
                    plan_jobs(bad)
            self.assertEqual(list(Path(root).iterdir()), [])
            batch, jobs = plan_jobs(settings)
            for key in ("source", "script"):
                with self.assertRaises(ValueError):
                    command(settings, dict(jobs[0], **{key:"evil.py"}))
            with self.assertRaises(ValueError):
                command(settings, dict(jobs[0], resolved_spec=dict(jobs[0]["resolved_spec"], source="evil.py")))

    def test_image_verification_rejects_partial_wrong_format_and_size(self):
        with tempfile.TemporaryDirectory() as root:
            for fmt, suffix in (("PNG", ".png"), ("JPEG", ".jpg")):
                path = Path(root)/("sample"+suffix)
                with Image.new("RGB", (256,192), "purple") as image:
                    image.save(path, format=fmt)
                inspect_output(path, 256, 192, fmt)
                with self.assertRaises(ValueError):
                    inspect_output(path, 255, 192, fmt)
                with self.assertRaises(ValueError):
                    inspect_output(path, 256, 192, "JPEG" if fmt=="PNG" else "PNG")
                data = path.read_bytes()
                path.write_bytes(data[:len(data)//2])
                with self.assertRaises(ValueError):
                    inspect_output(path, 256, 192, fmt)

    def test_high_resolution_thumbnail_preserves_source(self):
        with tempfile.TemporaryDirectory() as root:
            path, dest = Path(root)/"full.jpg", Path(root)/"thumb.png"
            with Image.new("RGB", (6000,4000), "orange") as image:
                image.save(path)
            original = path.read_bytes()
            self.assertEqual(make_thumbnail(path, dest), dest)
            with Image.open(dest) as thumbnail:
                self.assertEqual(thumbnail.size, (512,341))
            self.assertEqual(path.read_bytes(), original)
            with self.assertRaises(ValueError):
                make_thumbnail(path, path)

    def test_prompt_precancel_and_real_child_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            batch = Batch(self.settings(root))
            batch.cancel()
            batch._run()
            manifest = next(Path(root).glob("*/manifest.json"))
            jobs = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual([j["status"] for j in jobs], ["cancelled"]*3)
            active = Batch(self.settings(root))
            def slow_command(_settings, job):
                return [sys.executable, "-c",
                        "from pathlib import Path; import sys,time; Path(sys.argv[1]).write_bytes(b'partial'); Path(sys.argv[2]).write_bytes(b'partial'); time.sleep(60)",
                        job["image"], job["blend"]]
            with patch("studio.core.command", side_effect=slow_command):
                active.start()
                try:
                    deadline = time.monotonic()+10
                    while time.monotonic()<deadline and not list(Path(root).glob("*/*.blend")):
                        time.sleep(.05)
                    self.assertTrue(list(Path(root).glob("*/*.blend")))
                    active.cancel()
                    active.thread.join(10)
                    self.assertFalse(active.thread.is_alive())
                finally:
                    active.cancel()
                    active.thread.join(10)
            self.assertFalse(list(Path(root).glob("*/*.jpg")))
            self.assertFalse(list(Path(root).glob("*/*.blend")))

    def test_legacy_manual_job(self):
        with tempfile.TemporaryDirectory() as root:
            settings = Settings(sys.executable, root)
            _, jobs = plan_jobs(settings)
            self.assertEqual(jobs[0]["percent"], 25)
            self.assertEqual(Path(jobs[0]["image"]).suffix, ".png")
            self.assertTrue(jobs[0]["source"].endswith("blender_blue_neon_ai_chip_v3.py"))


if __name__ == "__main__":
    unittest.main()
