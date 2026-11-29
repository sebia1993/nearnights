"""Desktop application and CI smoke entry point."""
import argparse
from pathlib import Path
import sys
from studio.core import Batch, Settings, png_dimensions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-gui", action="store_true")
    parser.add_argument("--smoke-render", action="store_true")
    parser.add_argument("--blender")
    parser.add_argument("--output")
    parser.add_argument("--percent", type=int, default=25)
    parser.add_argument("--palette", default="cyan")
    args = parser.parse_args()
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


if __name__ == "__main__":
    main()
