"""Desktop application and CI smoke entry point."""
import argparse
from pathlib import Path
import sys
from studio.core import Batch, Settings, png_dimensions


def smoke_local_ai_resources(expected_source_sha=None):
    """Source/frozen app resources only; never start or contact an AI engine."""
    import json
    from io import BytesIO
    from PIL import Image
    from websockets.sync.client import connect
    from studio.core import SCRIPT, RUNNER
    from studio.local_ai.workflow import TEMPLATE, GenerationRequest, build_workflow, validate_workflow

    if getattr(sys, 'frozen', False):
        from studio.local_ai.build_identity import read_build_identity
        read_build_identity(TEMPLATE.parent.parent, expected_source_sha)
    elif expected_source_sha is not None:
        raise ValueError('Expected a frozen QA candidate for source identity check')

    if not SCRIPT.is_file() or not RUNNER.is_file() or not callable(connect):
        raise RuntimeError('Missing packaged application resource')
    lock = json.loads((TEMPLATE.parent.parent / 'runtime.lock.json').read_text(encoding='utf-8'))
    if lock.get('schema') != 1:
        raise RuntimeError('Invalid runtime lock resource')
    request = GenerationRequest('fixture', 'fixture', '', 'fixture.safetensors', width=512, height=512, steps=1)
    workflow = build_workflow(request, '0'*32, 0)
    if validate_workflow(workflow) != request.model_id:
        raise RuntimeError('Packaged SDXL template validation failed')
    stream = BytesIO()
    Image.new('RGB', (1, 1)).save(stream, format='PNG')
    stream.seek(0)
    with Image.open(stream) as image:
        image.load()
        if image.format != 'PNG' or image.size != (1, 1):
            raise RuntimeError('Packaged PNG codec validation failed')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-gui", action="store_true")
    parser.add_argument("--smoke-local-ai-resources", action="store_true")
    parser.add_argument("--expected-source-sha", help="Expected embedded SHA for frozen resource smoke")
    parser.add_argument("--native-runtime-report", type=Path, help="Fresh local frozen-runtime observation JSON")
    parser.add_argument("--smoke-render", action="store_true")
    parser.add_argument("--blender")
    parser.add_argument("--output")
    parser.add_argument("--percent", type=int, default=25)
    parser.add_argument("--palette", default="cyan")
    args = parser.parse_args()
    if args.expected_source_sha is not None and not args.smoke_local_ai_resources:
        parser.error('--expected-source-sha requires --smoke-local-ai-resources')
    if args.native_runtime_report is not None and (not args.smoke_local_ai_resources or args.expected_source_sha is None):
        parser.error('--native-runtime-report requires frozen resource smoke and expected source SHA')
    if args.smoke_local_ai_resources:
        from studio.local_ai.build_identity import CandidateSourceMismatch
        try:
            smoke_local_ai_resources(args.expected_source_sha)
            if args.native_runtime_report is not None:
                from studio.local_ai.build_native_runtime import write_frozen_native_report
                write_frozen_native_report(args.native_runtime_report, args.expected_source_sha)
        except Exception as exc:
            # The windowed PyInstaller bootloader can display an unhandled
            # exception dialog and block unattended CI. Exit explicitly.
            code = 3 if isinstance(exc, CandidateSourceMismatch) else 1
            try:
                if sys.stderr is not None:
                    print(f'Local AI resource smoke failed: {exc}', file=sys.stderr)
            finally:
                raise SystemExit(code) from None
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
        app.after(400, app.destroy)
    app.mainloop()


if __name__ == "__main__":
    main()
