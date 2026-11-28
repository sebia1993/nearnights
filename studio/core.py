"""Pure Python job planning and subprocess execution (no Blender dependency)."""
from dataclasses import dataclass, asdict
from pathlib import Path
import json
import os
import queue
import shutil
import subprocess
import sys
import struct
import threading
import time
import uuid

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
SCRIPT = ROOT / "blender" / "ai-chip" / "blender_blue_neon_ai_chip_v3.py"
RUNNER = ROOT / "studio" / "blender_runner.py"
PALETTES = ("cyan", "violet", "amber")
DEVICES = ("AUTO", "CPU", "CUDA", "OPTIX", "HIP", "METAL", "ONEAPI")


def find_blender():
    override = os.environ.get("BLENDER_EXECUTABLE")
    if override and Path(override).is_file():
        return override
    found = shutil.which("blender")
    if found:
        return found
    candidates = [Path("/Applications/Blender.app/Contents/MacOS/Blender")]
    for key in ("ProgramFiles", "ProgramW6432"):
        root = os.environ.get(key)
        if root:
            candidates.extend(sorted(
                (Path(root) / "Blender Foundation").glob("Blender */blender.exe"),
                reverse=True))
    return next((str(p) for p in candidates if p.is_file()), "")


@dataclass(frozen=True)
class Settings:
    blender: str
    output: str
    palette: str = "cyan"
    seed: int = 117
    count: int = 1
    percent: int = 25
    samples: int = 32
    device: str = "AUTO"
    vary_camera: bool = True

    def validate(self):
        executable = Path(self.blender).expanduser()
        if not self.blender or not executable.is_file():
            raise ValueError("Blender 실행 파일을 선택하세요.")
        if not self.output.strip():
            raise ValueError("출력 폴더를 선택하세요.")
        if self.palette not in PALETTES or self.device not in DEVICES:
            raise ValueError("지원하지 않는 프리셋 또는 장치입니다.")
        if not (1 <= self.count <= 100 and 1 <= self.samples <= 4096):
            raise ValueError("생성 수량 1~100, Samples 1~4096 범위입니다.")
        if self.percent not in (25, 50, 100):
            raise ValueError("해상도는 25, 50, 100% 중 선택하세요.")
        if not 0 <= self.seed <= 2147483647 - self.count:
            raise ValueError("Seed 범위를 확인하세요.")
        if not SCRIPT.is_file() or not RUNNER.is_file():
            raise ValueError("필수 Blender 스크립트를 찾을 수 없습니다.")


def write_json(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def plan_jobs(settings, retry_jobs=None):
    settings.validate()
    seeds = list(range(settings.seed, settings.seed + settings.count))
    if retry_jobs is not None:
        chosen = []
        for job in retry_jobs:
            if job.get("status") not in ("failed", "cancelled"):
                continue
            seed = job.get("seed")
            if type(seed) is not int or seed not in seeds:
                raise ValueError("재시도 작업의 Seed가 원래 배치 범위를 벗어났습니다.")
            for key, value in asdict(settings).items():
                if key != "seed" and job.get(key) != value:
                    raise ValueError("재시도 작업의 설정이 원래 배치와 일치하지 않습니다.")
            if seed in chosen:
                raise ValueError("중복 재시도 Seed입니다.")
            chosen.append(seed)
        seeds = chosen
        if not seeds:
            raise ValueError("재시도할 실패 또는 취소 작업이 없습니다.")
    directory = Path(settings.output).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    batch = directory / (time.strftime("nearnights_%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8])
    batch.mkdir(exist_ok=False)
    jobs = []
    for index, seed in enumerate(seeds):
        name = f"ai_chip_{settings.palette}_{seed}_{index+1:03d}"
        job = dict(asdict(settings), seed=seed, index=index+1,
                   source=str(SCRIPT), image=str(batch / (name + ".png")),
                   status="queued", log=str(batch / (name + ".log")),
                   config=str(batch / (name + ".json")))
        write_json(Path(job["config"]), job)
        jobs.append(job)
    write_json(batch / "manifest.json", jobs)
    return batch, jobs


def command(settings, job):
    return [str(Path(settings.blender).expanduser().resolve()), "--background",
            "--factory-startup", "--python-exit-code", "1", "--python", str(RUNNER),
            "--", job["config"]]


def png_dimensions(path):
    """Check PNG header, IHDR dimensions and final IEND chunk."""
    with Path(path).open("rb") as stream:
        header = stream.read(24)
        if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[8:16] != b"\x00\x00\x00\rIHDR":
            raise ValueError("Invalid PNG header")
        stream.seek(-12, os.SEEK_END)
        if stream.read(12) != b"\x00\x00\x00\x00IEND\xaeB\x60\x82":
            raise ValueError("Incomplete PNG")
    return struct.unpack(">II", header[16:24])


def launch_blender(args, log):
    kwargs = dict(stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        if getattr(sys, "frozen", False):
            # Prevent PyInstaller DLL search path from leaking into Blender.
            import ctypes
            kernel = ctypes.windll.kernel32
            kernel.SetDllDirectoryW(None)
            try:
                return subprocess.Popen(args, **kwargs)
            finally:
                kernel.SetDllDirectoryW(str(sys._MEIPASS))
    return subprocess.Popen(args, **kwargs)


class Batch:
    def __init__(self, settings, retry_jobs=None):
        self.settings = settings
        self.retry_jobs = None if retry_jobs is None else [dict(job) for job in retry_jobs]
        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.thread = None

    def start(self):
        if self.thread and self.thread.is_alive():
            raise RuntimeError("이미 실행 중입니다.")
        self.cancel_event.clear()
        self.thread = threading.Thread(target=self._run, daemon=False)
        self.thread.start()

    def cancel(self):
        self.cancel_event.set()

    def emit(self, kind, value):
        self.events.put((kind, value))

    def _render(self, job):
        with open(job["log"], "wb") as log:
            with launch_blender(command(self.settings, job), log) as process:
                while process.poll() is None:
                    if self.cancel_event.wait(.25):
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                        return "cancelled"
                if process.returncode != 0:
                    job["error"] = f"Blender exited with code {process.returncode}"
                    return "failed"
        image = Path(job["image"])
        try:
            expected = (6000 * job["percent"] // 100, 4000 * job["percent"] // 100)
            if png_dimensions(image) != expected:
                job["error"] = "PNG resolution mismatch"
                return "failed"
        except (OSError, ValueError) as exc:
            job["error"] = str(exc)
            return "failed"
        return "completed"

    def _run(self):
        jobs = []
        batch = None
        try:
            batch, jobs = plan_jobs(self.settings, self.retry_jobs)
            self.emit("batch", str(batch))
            for job in jobs:
                self.emit("job", dict(job))
            for job in jobs:
                if self.cancel_event.is_set():
                    job["status"] = "cancelled"
                else:
                    job["status"] = "running"
                    write_json(batch / "manifest.json", jobs)
                    self.emit("job", dict(job))
                    try:
                        job["status"] = self._render(job)
                    except (OSError, subprocess.SubprocessError) as exc:
                        job["status"] = "failed"
                        job["error"] = str(exc)
                # Never present partial output as a completed stock image.
                if job["status"] != "completed":
                    Path(job["image"]).unlink(missing_ok=True)
                write_json(batch / "manifest.json", jobs)
                self.emit("job", dict(job))
        except Exception as exc:
            self.emit("error", str(exc))
        finally:
            self.emit("done", {"batch": str(batch) if batch else "",
                               "jobs": [dict(job) for job in jobs]})
