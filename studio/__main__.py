"""Desktop application and CI smoke entry point."""
import argparse
import json
from pathlib import Path
import sys
from studio import __version__
from studio.core import Batch, Settings, png_dimensions


def smoke_prompt(blender, output):
    """Run fixed bilingual fixtures via the same validated controller and queue as the GUI."""
    from studio.prompt.panel import PromptController

    fixtures = (
        ("AI chip, blue neon", "technology", "PNG"),
        ("sphere, matte", "abstract", "JPEG"),
        ("원형 제품 전시대, 스튜디오 조명", "product", "PNG"),
    )
    for prompt, template, image_format in fixtures:
        controller = PromptController()
        controller.set_prompt(prompt)
        analysis = controller.analyze()
        if not analysis.ready or analysis.spec.template != template:
            raise RuntimeError(f"Prompt smoke analysis failed: {template}")
        controller.edit({"width": 1024, "height": 768, "percent": 25,
                         "samples": 4, "count": 1, "vary": False,
                         "image_format": image_format, "save_blend": True})
        controller.confirm()
        batch = Batch(controller.build_settings(blender, output, "CPU"))
        batch._run()
        completed = []
        errors = []
        while not batch.events.empty():
            kind, value = batch.events.get_nowait()
            if kind == "done":
                completed.append(value)
            elif kind == "error":
                errors.append(value)
        if errors or len(completed) != 1:
            raise RuntimeError(f"Prompt smoke batch failed: {template}: {errors}")
        result = completed[0]
        jobs = result["jobs"]
        if not result["batch"] or len(jobs) != 1 or jobs[0]["status"] != "completed":
            raise RuntimeError(f"Prompt smoke render failed: {template}: {jobs}")
        manifest = Path(result["batch"]) / "manifest.json"
        if json.loads(manifest.read_text(encoding="utf-8")) != jobs:
            raise RuntimeError(f"Prompt smoke manifest mismatch: {template}")
        job = jobs[0]
        if any(not Path(job[key]).is_file() for key in ("image", "blend", "thumbnail", "log")):
            raise RuntimeError(f"Prompt smoke missing output: {template}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", action="version", version=f"NearNights Stock Image Studio {__version__}")
    parser.add_argument("--smoke-gui", action="store_true")
    parser.add_argument("--smoke-render", action="store_true")
    parser.add_argument("--smoke-prompt", action="store_true")
    parser.add_argument("--blender")
    parser.add_argument("--output")
    parser.add_argument("--percent", type=int, default=25)
    parser.add_argument("--palette", default="cyan")
    args = parser.parse_args()
    if args.smoke_prompt:
        if not args.blender or not args.output:
            parser.error("--blender and --output required")
        smoke_prompt(args.blender, args.output)
        return
    if args.smoke_render:
        if not args.blender or not args.output:
            parser.error("--blender and --output required")
        batch = Batch(Settings(args.blender, args.output, count=1, samples=4,
                               percent=args.percent, palette=args.palette, device="CPU"))
        batch._run()
        result = None
        while not batch.events.empty():
            kind, value = batch.events.get_nowait()
            if kind == "done":
                result = value
        jobs = result["jobs"] if result else []
        if len(jobs) != 1 or jobs[0]["status"] != "completed":
            raise RuntimeError(f"Smoke render failed: {jobs}")
        image = Path(jobs[0]["image"])
        expected = (6000 * args.percent // 100, 4000 * args.percent // 100)
        if png_dimensions(image) != expected:
            raise RuntimeError("Smoke output dimensions incorrect")
        (Path(args.output) / "smoke-ok.txt").write_text(str(image), encoding="utf-8")
        return
    from studio.gui import Studio
    app = Studio()
    if args.smoke_gui:
        # Exercise the real Tk widgets; no external render in this GUI-only gate.
        app.update_idletasks()
        app.modes.select(1)
        app.update()
        assert str(app.start_btn.cget("state")) == "disabled"
        panel = app.prompt_panel
        panel.prompt_input.insert("1.0", "AI chip, blue neon, 4 images")
        panel.analyze()
        assert panel.controller.result.ready and not panel.controller.can_generate
        panel.confirm()
        assert panel.controller.can_generate
        assert str(app.start_btn.cget("state")) == "normal"
        panel.prompt_input.delete("1.0", "end")
        panel.prompt_input.insert("1.0", "AI chip and cat")
        panel.analyze()
        assert not panel.controller.can_generate
        assert str(app.start_btn.cget("state")) == "disabled"
        app.modes.select(0)
        app.update()
        assert str(app.start_btn.cget("state")) == "normal"
        app.after(400, app.destroy)
    app.mainloop()


def run_entrypoint():
    # A windowed PyInstaller executable has no console; an uncaught exception
    # can open a blocking bootloader dialog instead of failing CI promptly.
    # Only fixed diagnostic smoke modes get this non-interactive error path.
    if not getattr(sys, "frozen", False) or not any(
            flag in sys.argv[1:] for flag in ("--smoke-render", "--smoke-prompt")):
        main()
        return
    try:
        main()
    except Exception:
        import traceback
        detail = traceback.format_exc()
        try:
            index = sys.argv.index("--output")
            output = Path(sys.argv[index + 1])
            output.mkdir(parents=True, exist_ok=True)
            (output / "smoke-error.txt").write_text(detail, encoding="utf-8")
        except (OSError, ValueError, IndexError):
            pass
        if sys.stderr is not None:
            sys.stderr.write(detail)
        raise SystemExit(1)


if __name__ == "__main__":
    run_entrypoint()
