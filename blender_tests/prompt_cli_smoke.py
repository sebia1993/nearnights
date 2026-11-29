"""External CLI integration contract; supports source and later frozen EXE."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from PIL import Image


def main():
    blender = str(Path(sys.argv[1]).resolve())
    executable = [str(Path(sys.argv[2]).resolve())] if len(sys.argv) > 2 else [sys.executable, "-m", "studio"]
    reopen = Path(__file__).with_name("reopen_smoke.py").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        try:
            result = subprocess.run(executable + ["--smoke-prompt", "--blender", blender,
                                    "--output", str(root)], capture_output=True, text=True, timeout=1200)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
        except (RuntimeError, subprocess.TimeoutExpired):
            # Capture actual Blender/bootloader diagnostics before temp cleanup.
            for path in sorted(root.rglob("*")):
                if path.is_file() and (path.name in ("smoke-error.txt", "manifest.json") or path.suffix == ".log"):
                    print("Diagnostic:", path.name, flush=True)
                    print(path.read_text(encoding="utf-8", errors="replace")[-12000:], flush=True)
            raise
        jobs = [j for p in root.glob("nearnights_*/manifest.json")
                for j in json.loads(p.read_text(encoding="utf-8"))]
        assert len(jobs) == 3, jobs
        templates = set()
        formats = set()
        for job in jobs:
            spec = job["resolved_spec"]
            templates.add(spec["template"])
            assert job["status"] == "completed", job
            assert job["device"] == "CPU"
            assert job["prompt_text"]
            expected = (256, 192)
            assert (spec["width"] * spec["percent"] // 100,
                    spec["height"] * spec["percent"] // 100) == expected
            with Image.open(job["image"]) as img:
                img.load()
                assert img.size == expected
                assert img.format == spec["image_format"]
                formats.add(img.format)
                thumb = img.convert("RGB")
                thumb.thumbnail((64, 64))
                assert any(lo != hi for lo, hi in thumb.getextrema())
            with Image.open(job["thumbnail"]) as thumb:
                assert max(thumb.size) <= 512
            log = Path(job["log"]).read_text(encoding="utf-8", errors="replace")
            assert "RENDER_DEVICE=CPU" in log and "RENDER_COMPLETE=" in log
            assert spec["save_blend"] and Path(job["blend"]).is_file()
            reopened = subprocess.run([blender, "--background", job["blend"],
                "--python-exit-code", "1", "--python", str(reopen), "--",
                str(spec["width"]), str(spec["height"]), str(spec["percent"]), spec["image_format"]],
                capture_output=True, text=True, timeout=120)
            assert reopened.returncode == 0 and "REOPEN_OK" in reopened.stdout, reopened.stdout + reopened.stderr
            print("CLI_OUTPUT", spec["template"], spec["image_format"], expected, flush=True)
        assert templates == {"technology", "abstract", "product"}, templates
        assert formats == {"PNG", "JPEG"}, formats


if __name__ == "__main__":
    main()
