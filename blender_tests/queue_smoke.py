"""Real external Blender queue integration; run with host Python, not bpy."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio import core
from studio.core import Batch, Settings
from studio.prompt.parser import parse_prompt
from studio.prompt.schema import SceneSpec

BLENDER = str(Path(sys.argv.pop(1)).resolve())
REOPEN = Path(__file__).with_name("reopen_smoke.py").resolve()


class QueueSmoke(unittest.TestCase):
    def settings(self, root, prompt, **overrides):
        result = parse_prompt(prompt)
        self.assertTrue(result.ready, (result.errors, result.unsupported))
        spec = replace(result.spec, **overrides)
        SceneSpec.from_dict(spec.to_dict())
        return Settings(BLENDER, str(root), seed=spec.seed, count=spec.count,
                        samples=spec.samples, percent=spec.percent, device="CPU",
                        scene_spec=spec.to_dict(), prompt_text=prompt)

    def run_batch(self, settings, retry=None):
        batch = Batch(settings, retry)
        batch.start()
        try:
            batch.thread.join(900)
            self.assertFalse(batch.thread.is_alive(), "Batch timed out")
        finally:
            batch.cancel()
            batch.thread.join(15)
        done = self.result(batch)
        for job in done["jobs"]:
            self.assertEqual(job["status"], "completed", self.diagnostic(job))
            self.assert_image(job)
        return done

    def result(self, batch):
        events = []
        while not batch.events.empty():
            events.append(batch.events.get_nowait())
        self.assertFalse([value for kind, value in events if kind == "error"], events)
        done = [value for kind, value in events if kind == "done"]
        self.assertEqual(len(done), 1)
        result = done[0]
        self.assertTrue(result["batch"])
        self.assertEqual(json.loads((Path(result["batch"])/"manifest.json").read_text(encoding="utf-8")), result["jobs"])
        return result

    def diagnostic(self, job):
        path = Path(job["log"])
        return str(job.get("error", "")) + "\n" + (path.read_text(encoding="utf-8", errors="replace")[-4000:] if path.exists() else "")

    def assert_image(self, job):
        spec = SceneSpec.from_dict(job["resolved_spec"]) if job.get("resolved_spec") else None
        width, height = (spec.width, spec.height) if spec else (6000, 4000)
        expected = (width*job["percent"]//100, height*job["percent"]//100)
        with Image.open(job["image"]) as img:
            self.assertEqual(img.size, expected)
            self.assertEqual(img.format, spec.image_format if spec else "PNG")
            small = img.convert("RGB")
            small.thumbnail((64,64))
            self.assertTrue(any(lo != hi for lo,hi in small.getextrema()), "Blank render")
        with Image.open(job["thumbnail"]) as thumb:
            self.assertLessEqual(max(thumb.size),512)
        log = Path(job["log"]).read_text(encoding="utf-8",errors="replace")
        self.assertIn("RENDER_DEVICE=CPU", log)
        self.assertIn("RENDER_COMPLETE=", log)
        if spec and spec.save_blend:
            completed = subprocess.run([BLENDER, "--background", job["blend"],
                         "--python-exit-code", "1", "--python", str(REOPEN), "--",
                         str(spec.width), str(spec.height), str(spec.percent), spec.image_format],
                         capture_output=True, text=True, timeout=90)
            self.assertEqual(completed.returncode, 0, completed.stdout+completed.stderr)
            self.assertIn("REOPEN_OK", completed.stdout)
        print("QUEUE_OUTPUT", Path(job["image"]).name, expected, flush=True)

    def test_three_templates_and_manual(self):
        with tempfile.TemporaryDirectory() as root:
            for prompt, fmt, blend in (("AI chip, blue neon","PNG",False),
                                      ("sphere, matte","JPEG",True),
                                      ("round podium, studio lighting","PNG",True)):
                with self.subTest(prompt=prompt):
                    settings = self.settings(root, prompt, width=1024, height=768,
                                             percent=25, samples=4, count=1,
                                             image_format=fmt, save_blend=blend)
                    self.run_batch(settings)
            self.run_batch(Settings(BLENDER, root, device="CPU",samples=4,percent=25))

    def test_full_resolution(self):
        with tempfile.TemporaryDirectory() as root:
            settings = self.settings(root, "sphere, matte", width=6000,height=4000,
                                     percent=100,samples=1,count=1,image_format="PNG")
            self.run_batch(settings)

    def test_real_blender_cancel_and_selected_retry(self):
        with tempfile.TemporaryDirectory() as root:
            settings = self.settings(root,"sphere, matte",width=2048,height=1536,
                                     percent=100,samples=32,count=2,save_blend=True)
            # Preserve an actual previously rendered asset. No fake child command:
            # wrap the real launcher only to observe its process object.
            original = self.run_batch(self.settings(root,"sphere",width=1024,height=768,
                                   percent=25,samples=4,count=1))["jobs"][0]
            original_path = Path(original["image"])
            before = hashlib.sha256(original_path.read_bytes()).hexdigest()
            launched = []
            launch = core.launch_blender
            def observe(args, log):
                process = launch(args, log)
                launched.append((process, Path(log.name)))
                return process
            batch = Batch(settings)
            with patch("studio.core.launch_blender", side_effect=observe):
                batch.start()
                try:
                    deadline = time.monotonic()+90
                    while time.monotonic()<deadline:
                        if launched:
                            proc, log = launched[0]
                            if proc.poll() is not None:
                                self.fail("Blender exited before cancellation")
                            if "RENDER_DEVICE=CPU" in log.read_text(encoding="utf-8",errors="replace"):
                                break
                        time.sleep(.02)
                    else:
                        self.fail("Actual Blender did not reach render setup")
                    batch.cancel()
                    batch.thread.join(20)
                    self.assertFalse(batch.thread.is_alive())
                finally:
                    batch.cancel()
                    batch.thread.join(20)
            self.assertEqual(len(launched),1)
            self.assertIsNotNone(launched[0][0].poll(), "Blender child still alive")
            done = self.result(batch)
            self.assertEqual([j["status"] for j in done["jobs"]],["cancelled","cancelled"])
            for job in done["jobs"]:
                for key in ("image","blend","thumbnail"):
                    self.assertFalse(Path(job[key]).exists())
            retry = self.run_batch(settings,[done["jobs"][0]])
            self.assertEqual(len(retry["jobs"]),1)
            self.assertEqual(retry["jobs"][0]["seed"],done["jobs"][0]["seed"])
            self.assertEqual(retry["jobs"][0]["resolved_spec"],done["jobs"][0]["resolved_spec"])
            self.assertNotEqual(retry["batch"],done["batch"])
            self.assertEqual(hashlib.sha256(original_path.read_bytes()).hexdigest(),before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
