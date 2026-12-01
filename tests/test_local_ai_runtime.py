"""Test-first: local-only runtime launch contract. No external network or model needed."""
import json
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from studio.local_ai.config import RuntimeConfig, validate_runtime, runtime_command
from studio.local_ai.runtime import RuntimeController


class FixtureHandler(BaseHTTPRequestHandler):
    valid = True
    duplicate = False
    def do_GET(self):
        data = {"system": {"comfyui_version": "fixture"}, "devices": [{"type": "cpu", "name": "fixture"}]}
        if self.path == "/object_info":
            data = {key: {} for key in ("CheckpointLoaderSimple", "CLIPTextEncode", "EmptyLatentImage", "KSampler", "VAEDecode", "SaveImage")}
        elif self.path != "/system_stats":
            self.send_error(404)
            return
        if not self.valid:
            data = {"unrelated": "not a ComfyUI server"}
        body = (b'{"system":{},"system":{"comfyui_version":"fixture"},"devices":[{"type":"cpu"}]}'
                if self.duplicate else json.dumps(data).encode())
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "한글 portable folder"
        self.root.mkdir()
        self.output = Path(self.temp.name) / "생성 이미지"
        self.output.mkdir()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port

    def portable(self):
        python = self.root / "python_embeded" / "python.exe"
        main = self.root / "ComfyUI" / "main.py"
        for file in (python, main):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        return python, main

    def config(self, **changes):
        params = dict(root=self.root, port=self.port, profile="CPU", managed=True, output=self.output)
        return RuntimeConfig(**(params | changes))

    def test_missing_installation_rejected(self):
        with self.assertRaises(ValueError):
            validate_runtime(self.config())

    def test_portable_path_and_fixed_args(self):
        python, main = self.portable()
        config = validate_runtime(self.config())
        args = runtime_command(config)
        self.assertEqual(args[:3], [str(python.resolve()), "-s", str(main.resolve())])
        self.assertEqual(args[args.index("--listen")+1], "127.0.0.1")
        self.assertEqual(args[args.index("--port")+1], str(self.port))
        self.assertIn("--cpu", args)
        self.assertIn("--disable-all-custom-nodes", args)
        self.assertIn("--offline", args)
        self.assertIn("--disable-auto-launch", args)
        self.assertNotIn("--windows-standalone-build", args)

    def test_manual_venv_install(self):
        main = self.root / "main.py"
        main.touch()
        python = self.root / ".venv" / "Scripts" / "python.exe"
        python.parent.mkdir(parents=True)
        python.touch()
        self.assertEqual(runtime_command(validate_runtime(self.config()))[0], str(python.resolve()))

    def test_invalid_port_and_profile(self):
        self.portable()
        for change in ({"port": 0}, {"port": 65536}, {"port": True}, {"profile": "invalid"}, {"output": self.root / "absent"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_runtime(self.config(**change))

    def test_occupied_port_never_launches(self):
        self.portable()
        controller = RuntimeController(self.config())
        with patch("studio.local_ai.runtime.subprocess.Popen") as spawn:
            with self.assertRaises(RuntimeError):
                controller.start()
            spawn.assert_not_called()
        self.assertFalse(controller.owns_process())

    def test_attach_checks_identity_and_never_stops_external_process(self):
        controller = RuntimeController(self.config(managed=False))
        self.assertEqual(controller.probe()["system"]["comfyui_version"], "fixture")
        controller.start()
        self.assertFalse(controller.owns_process())
        with self.assertRaises(RuntimeError):
            controller.stop()
        self.assertEqual(controller.probe()["devices"][0]["type"], "cpu")

    def test_duplicate_runtime_identity_is_rejected(self):
        self.server.RequestHandlerClass = type("DuplicateHandler", (FixtureHandler,), {"duplicate": True})
        with self.assertRaises(RuntimeError):
            RuntimeController(self.config(managed=False)).probe()

    def test_wrong_service_is_rejected(self):
        self.server.RequestHandlerClass = type("BadHandler", (FixtureHandler,), {"valid": False})
        with self.assertRaises(RuntimeError):
            RuntimeController(self.config(managed=False)).probe()

    def test_managed_cancel_requires_reviewed_source_version_and_owned_listener(self):
        from unittest.mock import Mock
        self.portable()
        controller = RuntimeController(self.config())
        proc = Mock(pid=123)
        proc.poll.return_value = None
        controller._process = proc
        controller._cancel_source = self.root
        stats = {"system": {"comfyui_version": "0.46.0"}}
        with patch("studio.local_ai.runtime.owns_loopback_listener", return_value=True) as owner, patch("studio.local_ai.runtime.reviewed_sources_match", return_value=True) as source, patch.object(controller, "probe", return_value=stats) as probe:
            self.assertTrue(controller.can_cancel_running(self.port))
            owner.assert_called_with(self.port, 123)
            self.assertFalse(controller.can_cancel_running(self.port + 1))
            source.return_value = False
            self.assertFalse(controller.can_cancel_running(self.port))
            source.return_value = True
            probe.return_value = {"system": {"comfyui_version": "other"}}
            self.assertFalse(controller.can_cancel_running(self.port))
            probe.return_value = stats
            owner.side_effect = [True, False]
            self.assertFalse(controller.can_cancel_running(self.port))
        proc.poll.return_value = 1
        self.assertFalse(controller.owns_endpoint())
        self.assertFalse(RuntimeController(self.config(managed=False)).can_cancel_running(self.port))

    def test_owned_process_argv_and_restart(self):
        self.portable()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        controller = RuntimeController(self.config(port=port))
        with patch("studio.local_ai.runtime.subprocess.Popen") as spawn, patch.object(controller, "owns_endpoint", return_value=True), patch.object(controller, "probe", return_value={"system": {}, "devices": [{"type": "cpu"}]}):
            proc = spawn.return_value
            proc.poll.return_value = None
            controller.start()
            self.assertTrue(controller.owns_process())
            self.assertFalse(spawn.call_args.kwargs.get("shell", False))
            self.assertEqual(spawn.call_args.args[0], runtime_command(validate_runtime(self.config(port=port))))
            with self.assertRaises(RuntimeError):
                controller.start()
            controller.stop()
            proc.terminate.assert_called_once()
            self.assertFalse(controller.owns_process())
            controller.start()
            controller.stop()
            self.assertEqual(spawn.call_count, 2)


    def test_managed_start_passes_generated_checkpoint_config(self):
        self.portable()
        models = self.root / '외장 모델'
        models.mkdir()
        original = self.root / 'ComfyUI' / 'extra_model_paths.yaml'
        original.write_text('existing: keep', encoding='utf-8')
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        controller = RuntimeController(self.config(port=port, checkpoint_root=models),
                                       data_dir=self.root / 'app-data')
        with patch("studio.local_ai.runtime.subprocess.Popen") as spawn, patch.object(controller, "owns_endpoint", return_value=True), patch.object(controller, "probe", return_value={"system": {}, "devices": [{"type": "cpu"}]}):
            spawn.return_value.poll.return_value = None
            controller.start()
            try:
                args = spawn.call_args.args[0]
                path = Path(args[args.index('--extra-model-paths-config') + 1])
                self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'nearnights': {'checkpoints': str(models.resolve())}})
                self.assertEqual(original.read_text(encoding='utf-8'), 'existing: keep')
                self.assertFalse(spawn.call_args.kwargs['shell'])
            finally:
                controller.stop()


if __name__ == "__main__":
    unittest.main()
