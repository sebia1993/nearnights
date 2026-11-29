"""Validated Windows runtime locations and fixed launch profiles."""
from dataclasses import dataclass, replace
from pathlib import Path
import os

HOST = "127.0.0.1"
PROFILES = ("CPU", "GPU", "LOW_VRAM")


@dataclass(frozen=True)
class RuntimeConfig:
    root: Path
    port: int
    profile: str
    managed: bool
    output: Path


def data_directory() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Local") / "NearNights" / "LocalAI"


def runtime_files(root: Path) -> tuple[Path, Path]:
    root = root.resolve()
    layouts = (
        (root / "python_embeded/python.exe", root / "ComfyUI/main.py"),
        (root / ".venv/Scripts/python.exe", root / "main.py"),
        (root / "venv/Scripts/python.exe", root / "main.py"),
    )
    for python, main in layouts:
        if python.is_file() and main.is_file():
            python, main = python.resolve(), main.resolve()
            if python.is_relative_to(root) and main.is_relative_to(root):
                return python, main
    raise ValueError("ComfyUI Portable 또는 Windows 가상환경 설치를 찾을 수 없습니다.")


def validate_runtime(config: RuntimeConfig) -> RuntimeConfig:
    if type(config.port) is not int or not 1 <= config.port <= 65535:
        raise ValueError("포트는 1~65535 범위의 정수여야 합니다.")
    if config.profile not in PROFILES or type(config.managed) is not bool:
        raise ValueError("지원하지 않는 실행 프로필 또는 실행 모드입니다.")
    root = Path(config.root).expanduser().resolve()
    output = Path(config.output).expanduser().resolve()
    if not output.is_dir():
        raise ValueError("출력 폴더가 없거나 저장장치가 연결되지 않았습니다.")
    if config.managed:
        runtime_files(root)
    return replace(config, root=root, output=output)


def runtime_command(config: RuntimeConfig) -> list[str]:
    config = validate_runtime(config)
    if not config.managed:
        raise ValueError("기존 서버 연결 모드에서는 실행 명령을 만들 수 없습니다.")
    python, main = runtime_files(config.root)
    args = [str(python), "-s", str(main), "--listen", HOST,
            "--port", str(config.port), "--disable-all-custom-nodes",
            "--offline", "--disable-auto-launch"]
    if config.profile == "CPU":
        args.append("--cpu")
    elif config.profile == "LOW_VRAM":
        args.append("--lowvram")
    return args


CONFIG_KEYS = frozenset(('schema', 'root', 'port', 'profile', 'managed', 'output'))
CONFIG_LIMIT = 65536


def load_runtime_config(path=None):
    """Return None on first use; never silently repair a broken configuration."""
    import json
    path = Path(path) if path is not None else data_directory() / 'runtime.json'
    try:
        with path.open('rb') as stream:
            raw = stream.read(CONFIG_LIMIT + 1)
    except FileNotFoundError:
        return None
    try:
        if len(raw) > CONFIG_LIMIT:
            raise ValueError('configuration too large')
        data = json.loads(raw)
        if not isinstance(data, dict) or data.keys() != CONFIG_KEYS:
            raise ValueError('invalid configuration fields')
        if type(data['schema']) is not int or data['schema'] != 1:
            raise ValueError('unsupported configuration schema')
        for field in ('root', 'output'):
            if not isinstance(data[field], str) or '\x00' in data[field] or not Path(data[field]).is_absolute():
                raise ValueError('invalid configuration path')
        config = RuntimeConfig(Path(data['root']), data['port'], data['profile'],
                               data['managed'], Path(data['output']))
        return validate_runtime(config)
    except (ValueError, TypeError, OSError) as exc:
        raise ValueError('저장된 Local AI 설정을 확인하세요. 설치 및 출력 드라이브가 연결되어 있어야 합니다.') from exc


def save_runtime_config(config: RuntimeConfig, path=None) -> Path:
    """Validate and atomically persist only the supported local settings."""
    import json
    import tempfile
    config = validate_runtime(config)
    path = Path(path) if path is not None else data_directory() / 'runtime.json'
    data = {'schema': 1, 'root': str(config.root), 'port': config.port,
            'profile': config.profile, 'managed': config.managed, 'output': str(config.output)}
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
    if len(raw) > CONFIG_LIMIT:
        raise ValueError('설정 파일 크기 제한을 초과했습니다.')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.runtime-', suffix='.tmp', dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path
