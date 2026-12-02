"""Loopback-only discovery and ownership-limited ComfyUI process lifecycle."""
from http.client import HTTPConnection, HTTPException
from pathlib import Path
import os
import socket
import subprocess
import sys
import time

from .config import (HOST, RuntimeConfig, create_managed_model_paths, data_directory,
                     runtime_command, validate_runtime)

from .engine_json import decode_engine_object
from .external_launch import child_environment, external_dll_scope
from .endpoint_owner import owns_loopback_listener
from .managed_cancel import REVIEWED_VERSION, reviewed_sources_match
from .runtime_diagnostics import RuntimeDiagnostics

REQUIRED_NODES = frozenset(("CheckpointLoaderSimple", "CLIPTextEncode",
                            "EmptyLatentImage", "KSampler", "VAEDecode", "SaveImage"))
MAX_RESPONSE = 16 * 1024 * 1024


class RuntimeController:
    def __init__(self, config: RuntimeConfig, *, startup_timeout=90.0, data_dir=None):
        self.config = validate_runtime(config)
        self.startup_timeout = startup_timeout
        self.data_dir = Path(data_dir) if data_dir is not None else data_directory()
        self._process = None
        self.log_path = None
        self._cancel_source = None

    def _get_json(self, path):
        if self.config.managed and not self.owns_endpoint():
            raise RuntimeError("ComfyUI 로컬 포트 소유권을 확인할 수 없습니다.")
        conn = HTTPConnection(HOST, self.config.port, timeout=3)
        try:
            conn.request("GET", path, headers={"Accept": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"로컬 엔진 HTTP {response.status}")
            raw = response.read(MAX_RESPONSE + 1)
            if self.config.managed and not self.owns_endpoint():
                raise RuntimeError("ComfyUI 로컬 포트 소유권을 확인할 수 없습니다.")
            if len(raw) > MAX_RESPONSE:
                raise RuntimeError("로컬 엔진 응답 크기 초과")
            return decode_engine_object(raw)
        except (OSError, HTTPException, ValueError) as exc:
            raise RuntimeError("로컬 ComfyUI 연결 또는 응답 실패") from exc
        finally:
            conn.close()

    def probe(self) -> dict:
        stats = self._get_json("/system_stats")
        system = stats.get("system")
        devices = stats.get("devices")
        if not isinstance(system, dict) or not system.get("comfyui_version") or not isinstance(devices, list) or not devices:
            raise RuntimeError("ComfyUI 엔진 식별 실패")
        if any(not isinstance(d, dict) or not isinstance(d.get("type"), str) for d in devices):
            raise RuntimeError("ComfyUI 장치 응답 오류")
        if not REQUIRED_NODES.issubset(self._get_json("/object_info")):
            raise RuntimeError("SDXL 기본 노드를 찾을 수 없습니다.")
        return stats

    def _check_device(self, stats):
        types = {d["type"].lower() for d in stats["devices"]}
        if self.config.profile != "CPU" and not (types & {"cuda", "xpu", "directml", "privateuseone"}):
            raise RuntimeError("GPU를 확인할 수 없습니다. CPU 모드는 명시적으로 선택하세요.")
        if self.config.profile == "CPU" and types != {"cpu"}:
            raise RuntimeError("선택한 CPU 프로필과 엔진 장치가 다릅니다.")

    def owns_process(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def owns_endpoint(self) -> bool:
        process = self._process
        if not self.config.managed or process is None or process.poll() is not None:
            return False
        if not owns_loopback_listener(self.config.port, process.pid):
            return False
        return self._process is process and process.poll() is None

    def can_cancel_running(self, client_port) -> bool:
        # Only a reviewed candidate in the directly owned dedicated instance.
        # This is a conservative QA capability, not runtime.lock verification.
        source = self._cancel_source
        if (type(client_port) is not int or client_port != self.config.port or
                source is None or not self.owns_endpoint()):
            return False
        if not reviewed_sources_match(source):
            return False
        try:
            stats = self.probe()
            version = stats.get('system', {}).get('comfyui_version')
        except (RuntimeError, AttributeError):
            return False
        return (version == REVIEWED_VERSION and self._cancel_source == source and
                self.owns_endpoint())

    def _check_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sys.platform == "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind((HOST, self.config.port))
            except OSError as exc:
                raise RuntimeError("로컬 포트가 이미 사용 중입니다. 다른 포트를 선택하세요.") from exc

    def _record(self, event):
        diagnostics = getattr(self, '_diagnostics', None)
        if diagnostics is not None:
            self.log_path = diagnostics.path if diagnostics.record(event) else None

    def _log_hint(self):
        return f"로그: {self.log_path}" if self.log_path else "진단 로그 저장 불가"

    def start(self) -> None:
        if not self.config.managed:
            self._check_device(self.probe())
            return
        if self.owns_process():
            raise RuntimeError("이미 관리형 엔진이 실행 중입니다.")
        self._check_port()
        model_paths_file = create_managed_model_paths(self.config, self.data_dir)
        args = runtime_command(self.config, model_paths_file=model_paths_file)
        source = Path(args[2]).parent
        self._cancel_source = source if reviewed_sources_match(source) else None
        self._diagnostics = RuntimeDiagnostics(self.data_dir)
        self._record('starting')
        env = child_environment(os.environ)
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
        env["PYTHONNOUSERSITE"] = "1"
        kwargs = {"cwd": str(Path(args[2]).parent), "env": env, "shell": False,
                  "stdin": subprocess.DEVNULL, "stderr": subprocess.STDOUT}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        failure = 'start_failed'
        try:
            # Child output is unbounded and may contain user prompts or paths.
            with external_dll_scope():
                self._process = subprocess.Popen(args, stdout=subprocess.DEVNULL, **kwargs)
            failure = 'startup_timeout'
            deadline = time.monotonic() + self.startup_timeout
            while time.monotonic() < deadline:
                if not self.owns_process():
                    failure = 'process_exited'
                    raise RuntimeError(f"ComfyUI 실행 종료. {self._log_hint()}")
                # A running child is not proof it owns the selected port.
                if not self.owns_endpoint():
                    time.sleep(0.25)
                    continue
                try:
                    stats = self.probe()
                except RuntimeError:
                    time.sleep(0.25)
                    continue
                failure = 'device_mismatch'
                self._check_device(stats)
                if not self.owns_process():
                    failure = 'process_exited'
                    raise RuntimeError("ComfyUI 실행 프로세스가 종료되었습니다.")
                if not self.owns_endpoint():
                    failure = 'ownership_lost'
                    raise RuntimeError("ComfyUI 로컬 포트 소유권을 확인할 수 없습니다.")
                self._record('ready')
                return
            failure = 'startup_timeout'
            raise RuntimeError(f"ComfyUI 시작 또는 포트 소유권 확인 시간 초과. {self._log_hint()}")
        except BaseException:
            self._record(failure)
            self._stop_owned()
            raise

    def _stop_owned(self):
        self._cancel_source = None
        process = self._process
        if process is None:
            return
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
        except BaseException:
            self._record('stop_failed')
            raise
        self._process = None
        self._record('stopped')

    def stop(self) -> None:
        if not self.config.managed:
            raise RuntimeError("외부 ComfyUI 프로세스는 종료할 수 없습니다.")
        self._stop_owned()
