"""Loopback-only discovery and ownership-limited ComfyUI process lifecycle."""
from http.client import HTTPConnection, HTTPException
from pathlib import Path
import os
import socket
import subprocess
import sys
import time
import uuid

from .config import (HOST, RuntimeConfig, create_managed_model_paths, data_directory,
                     runtime_command, validate_runtime)

from .engine_json import decode_engine_object
from .external_launch import child_environment, external_dll_scope
from .endpoint_owner import owns_loopback_listener
from .managed_cancel import REVIEWED_VERSION, reviewed_sources_match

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
        log_dir = self.data_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = log_dir / f"comfyui-{uuid.uuid4().hex}.log"
        env = child_environment(os.environ)
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
        env["PYTHONNOUSERSITE"] = "1"
        kwargs = {"cwd": str(Path(args[2]).parent), "env": env, "shell": False,
                  "stdin": subprocess.DEVNULL, "stderr": subprocess.STDOUT}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            with self.log_path.open("xb") as log:
                with external_dll_scope():
                    self._process = subprocess.Popen(args, stdout=log, **kwargs)
            deadline = time.monotonic() + self.startup_timeout
            while time.monotonic() < deadline:
                if not self.owns_process():
                    raise RuntimeError(f"ComfyUI 실행 종료. 로그: {self.log_path}")
                # A running child is not proof it owns the selected port.
                if not self.owns_endpoint():
                    time.sleep(0.25)
                    continue
                try:
                    stats = self.probe()
                except RuntimeError:
                    time.sleep(0.25)
                    continue
                self._check_device(stats)
                if not self.owns_process():
                    raise RuntimeError("ComfyUI 실행 프로세스가 종료되었습니다.")
                if not self.owns_endpoint():
                    raise RuntimeError("ComfyUI 로컬 포트 소유권을 확인할 수 없습니다.")
                return
            raise RuntimeError(f"ComfyUI 시작 또는 포트 소유권 확인 시간 초과. 로그: {self.log_path}")
        except BaseException:
            self._stop_owned()
            raise

    def _stop_owned(self):
        self._cancel_source = None
        process = self._process
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        self._process = None

    def stop(self) -> None:
        if not self.config.managed:
            raise RuntimeError("외부 ComfyUI 프로세스는 종료할 수 없습니다.")
        self._stop_owned()
