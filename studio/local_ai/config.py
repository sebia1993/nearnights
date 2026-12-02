"""Validated Windows runtime locations and fixed launch profiles."""
from dataclasses import dataclass, replace
from pathlib import Path
import os

from .local_paths import resolve_local_path

HOST = "127.0.0.1"
PROFILES = ("CPU", "GPU", "LOW_VRAM")


@dataclass(frozen=True)
class RuntimeConfig:
    root: Path
    port: int
    profile: str
    managed: bool
    output: Path
    checkpoint_root: Path | None = None


def data_directory() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return resolve_local_path((Path(base) if base else Path.home() / "AppData" / "Local") / "NearNights" / "LocalAI")


def runtime_files(root: Path) -> tuple[Path, Path]:
    root = resolve_local_path(root)
    layouts = (
        (root / "python_embeded/python.exe", root / "ComfyUI/main.py"),
        (root / ".venv/Scripts/python.exe", root / "main.py"),
        (root / "venv/Scripts/python.exe", root / "main.py"),
    )
    for python, main in layouts:
        if python.is_file() and main.is_file():
            python, main = resolve_local_path(python), resolve_local_path(main)
            if python.is_relative_to(root) and main.is_relative_to(root):
                return python, main
    raise ValueError("ComfyUI Portable 또는 Windows 가상환경 설치를 찾을 수 없습니다.")


def validate_runtime(config: RuntimeConfig) -> RuntimeConfig:
    if type(config.port) is not int or not 1 <= config.port <= 65535:
        raise ValueError("포트는 1~65535 범위의 정수여야 합니다.")
    if config.profile not in PROFILES or type(config.managed) is not bool:
        raise ValueError("지원하지 않는 실행 프로필 또는 실행 모드입니다.")
    root = resolve_local_path(config.root)
    output = resolve_local_path(config.output)
    if not output.is_dir():
        raise ValueError("출력 폴더가 없거나 저장장치가 연결되지 않았습니다.")
    if config.managed:
        runtime_files(root)
    checkpoint_root = None
    if config.checkpoint_root is not None:
        if not config.managed:
            raise ValueError('추가 모델 폴더는 관리형 엔진에서만 지정할 수 있습니다.')
        checkpoint_root = Path(config.checkpoint_root)
        if not checkpoint_root.is_absolute() or any(c in str(checkpoint_root) for c in ('\x00', '\r', '\n')):
            raise ValueError('기존 로컬 모델 폴더의 절대 경로를 선택하세요.')
        checkpoint_root = resolve_local_path(checkpoint_root)
        if str(checkpoint_root.anchor).startswith(('\\\\', '//')) or not checkpoint_root.is_dir() or any(c in str(checkpoint_root) for c in ('\r', '\n')):
            raise ValueError('모델 폴더가 없거나 로컬 저장장치가 연결되지 않았습니다.')
    return replace(config, root=root, output=output, checkpoint_root=checkpoint_root)


def _model_paths_payload(root: Path) -> bytes:
    import json
    # Absolute checkpoint value, not base_path (ComfyUI expands variables in base_path).
    return json.dumps({'nearnights': {'checkpoints': str(root)}}, ensure_ascii=False, indent=2).encode('utf-8')


def create_managed_model_paths(config: RuntimeConfig, data_dir: Path) -> Path | None:
    """Create a new app-owned config; never edit ComfyUI's existing YAML or models."""
    import uuid
    config = validate_runtime(config)
    if config.checkpoint_root is None:
        return None
    folder = resolve_local_path(data_dir) / 'model-paths'
    if resolve_local_path(folder) != folder:
        raise ValueError('Invalid local model configuration directory')
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder or str(folder.anchor).startswith(('\\\\', '//')):
        raise ValueError('Invalid local model configuration directory')
    dest = folder / (uuid.uuid4().hex + '.yaml')
    with dest.open('xb') as stream:
        stream.write(_model_paths_payload(config.checkpoint_root))
        stream.flush()
        os.fsync(stream.fileno())
    return dest


def runtime_command(config: RuntimeConfig, *, model_paths_file: Path | None = None) -> list[str]:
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
    if config.checkpoint_root is not None:
        if model_paths_file is None:
            raise ValueError('Missing managed model configuration')
        path = Path(model_paths_file)
        if not path.is_absolute() or resolve_local_path(path) != path or path.suffix != '.yaml' or not path.is_file() or path.is_symlink():
            raise ValueError('Invalid managed model configuration')
        expected = _model_paths_payload(config.checkpoint_root)
        with path.open('rb') as stream:
            if stream.read(len(expected) + 1) != expected:
                raise ValueError('Managed model configuration differs from selected folder')
        args.extend(['--extra-model-paths-config', str(path)])
    elif model_paths_file is not None:
        raise ValueError('Unexpected managed model configuration')
    return args


CONFIG_KEYS = frozenset(('schema', 'root', 'port', 'profile', 'managed', 'output'))
CONFIG_LIMIT = 65536


def _config_file_path(path):
    raw = Path(path) if path is not None else data_directory() / 'runtime.json'
    resolved = resolve_local_path(raw)
    parent = resolve_local_path(raw.parent)
    if resolved != parent / raw.name or raw.is_symlink():
        raise ValueError('Invalid local configuration file path')
    return resolved


def load_runtime_config(path=None):
    """Return None on first use; never silently repair a broken configuration."""
    import json
    path = _config_file_path(path)
    try:
        with path.open('rb') as stream:
            raw = stream.read(CONFIG_LIMIT + 1)
    except FileNotFoundError:
        return None
    try:
        if len(raw) > CONFIG_LIMIT:
            raise ValueError('configuration too large')
        data = json.loads(raw)
        if not isinstance(data, dict) or data.keys() not in (CONFIG_KEYS, CONFIG_KEYS | {'checkpoint_root'}):
            raise ValueError('invalid configuration fields')
        if type(data['schema']) is not int or data['schema'] != 1:
            raise ValueError('unsupported configuration schema')
        for field in ('root', 'output'):
            if not isinstance(data[field], str) or '\x00' in data[field] or not Path(data[field]).is_absolute():
                raise ValueError('invalid configuration path')
        checkpoint_root = None
        if 'checkpoint_root' in data:
            value = data['checkpoint_root']
            if not isinstance(value, str) or not Path(value).is_absolute():
                raise ValueError('invalid checkpoint path')
            checkpoint_root = Path(value)
        config = RuntimeConfig(Path(data['root']), data['port'], data['profile'],
                               data['managed'], Path(data['output']), checkpoint_root)
        return validate_runtime(config)
    except (ValueError, TypeError, OSError) as exc:
        raise ValueError('저장된 Local AI 설정을 확인하세요. 설치 및 출력 드라이브가 연결되어 있어야 합니다.') from exc


def save_runtime_config(config: RuntimeConfig, path=None) -> Path:
    """Validate and atomically persist only the supported local settings."""
    import json
    import tempfile
    config = validate_runtime(config)
    path = _config_file_path(path)
    data = {'schema': 1, 'root': str(config.root), 'port': config.port,
            'profile': config.profile, 'managed': config.managed, 'output': str(config.output)}
    if config.checkpoint_root is not None:
        data['checkpoint_root'] = str(config.checkpoint_root)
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
