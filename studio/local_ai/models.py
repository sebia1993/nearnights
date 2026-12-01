"""Filter engine model identifiers without touching or trusting model files."""
import re

from .local_paths import resolve_local_path


def relative_name(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise ValueError('Invalid relative identifier')
    parts = value.replace('\\', '/').split('/')
    if any(not part or part in ('.', '..') or part.endswith((' ', '.')) or
           re.search(r'[\x00-\x1f<>:"|?*]', part) or
           part.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
           for part in parts):
        raise ValueError('Unsafe relative identifier')
    return value


def checkpoint_name(value: str) -> str:
    value = relative_name(value)
    if not value.lower().endswith('.safetensors'):
        raise ValueError('Only safetensors checkpoints are accepted')
    return value


def checkpoint_names(info: dict) -> list[str]:
    try:
        names = info['CheckpointLoaderSimple']['input']['required']['ckpt_name'][0]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError('Checkpoint inventory unavailable') from exc
    if not isinstance(names, list):
        raise ValueError('Invalid checkpoint inventory')
    result = []
    seen = set()
    for name in names:
        try:
            name = checkpoint_name(name)
        except ValueError:
            continue
        if name not in seen:
            seen.add(name)
            result.append(name)
    return result


# File inventory is advisory: ComfyUI exposes checkpoint names, not proof of
# which file it loaded. A checksum match is local-file evidence only.
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from .config import runtime_files

MAX_HEADER = 16 * 1024 * 1024


@dataclass(frozen=True)
class ModelInfo:
    model_id: str
    status: str
    path: Path | None = None
    size_bytes: int | None = None
    fingerprint: tuple | None = None


@dataclass(frozen=True)
class ModelVerification:
    model_id: str
    sha256: str
    size_bytes: int
    status: str = 'local_file_matched'


def _local_root(value):
    path = resolve_local_path(value)
    if str(path.anchor).startswith(('\\\\', '//')) or not path.is_dir():
        raise ValueError('Select an existing local checkpoint folder')
    return path


def _fingerprint(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _safe_file(path):
    if path.resolve(strict=True) != path or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise ValueError('Unsafe checkpoint path')
    st = path.stat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError('Checkpoint is not a regular file')
    return st


def _descriptor_stat(stream):
    st = os.fstat(stream.fileno())
    if not stat.S_ISREG(st.st_mode):
        raise ValueError('Checkpoint is not a regular file')
    return st


def _snapshot(path):
    # Windows path and descriptor stat results can use different representations.
    # Retain both full fingerprints and compare like with like, without relaxing
    # the expected digest or the path identity and before/after checks.
    path_stat = _safe_file(path)
    path_fp = _fingerprint(path_stat)
    with path.open('rb') as stream:
        descriptor = _descriptor_stat(stream)
        handle_fp = _fingerprint(descriptor)
        if descriptor.st_size != path_stat.st_size or (os.name != 'nt' and
                handle_fp[:2] != path_fp[:2]):
            raise ValueError('Checkpoint changed during inventory')
        if _fingerprint(_safe_file(path)) != path_fp:
            raise ValueError('Checkpoint changed during inventory')
    if _fingerprint(_safe_file(path)) != path_fp:
        raise ValueError('Checkpoint changed during inventory')
    return path_stat.st_size, (path_fp, handle_fp)


def inventory(client, runtime_config, *, extra_roots=()) -> list[ModelInfo]:
    """List local file candidates for engine-advertised safe identifiers only."""
    roots = []
    if runtime_config.managed:
        _, main = runtime_files(Path(runtime_config.root))
        default = main.parent / 'models' / 'checkpoints'
        if default.exists():
            roots.append(_local_root(default))
    configured_root = getattr(runtime_config, 'checkpoint_root', None)
    if configured_root is not None:
        if not runtime_config.managed:
            raise ValueError('Configured checkpoint folder requires managed mode')
        roots.append(_local_root(configured_root))
    roots.extend(_local_root(p) for p in extra_roots)
    roots = list(dict.fromkeys(roots))
    rows = []
    for name in checkpoint_names(client.object_info()):
        parts = name.replace('\\', '/').split('/')
        candidates, unsafe = {}, False
        for root in roots:
            path = root.joinpath(*parts)
            try:
                snapshot = _snapshot(path)
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                unsafe = True
                continue
            candidates[path] = snapshot
        if unsafe:
            rows.append(ModelInfo(name, 'unsafe'))
        elif len(candidates) > 1:
            rows.append(ModelInfo(name, 'ambiguous'))
        elif not candidates:
            rows.append(ModelInfo(name, 'missing'))
        else:
            path, (size, fingerprint) = next(iter(candidates.items()))
            rows.append(ModelInfo(name, 'local_candidate', path, size, fingerprint))
    return rows


def _header_fields(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate safetensors header field')
        result[key] = value
    return result


def _check_header(header, payload_size):
    try:
        data = json.loads(header, object_pairs_hook=_header_fields)
    except (UnicodeError, ValueError) as exc:
        raise ValueError('Invalid safetensors header') from exc
    if not isinstance(data, dict):
        raise ValueError('Invalid safetensors header')
    ranges = []
    for name, info in data.items():
        if name == '__metadata__':
            if not isinstance(info, dict) or any(not isinstance(v, str) for v in info.values()):
                raise ValueError('Invalid safetensors metadata')
            continue
        if not isinstance(info, dict) or not isinstance(info.get('dtype'), str):
            raise ValueError('Invalid tensor descriptor')
        shape, offsets = info.get('shape'), info.get('data_offsets')
        if not isinstance(shape, list) or any(type(v) is not int or v < 0 for v in shape):
            raise ValueError('Invalid tensor shape')
        if not isinstance(offsets, list) or len(offsets) != 2 or any(type(v) is not int for v in offsets):
            raise ValueError('Invalid tensor offsets')
        start, end = offsets
        if not 0 <= start <= end <= payload_size:
            raise ValueError('Invalid tensor offsets')
        ranges.append((start, end))
    if not ranges:
        raise ValueError('Missing tensor descriptors')
    end = 0
    for start, stop in sorted(ranges):
        if start != end:
            raise ValueError('Non-contiguous safetensors payload')
        end = stop
    if end != payload_size:
        raise ValueError('Unexpected safetensors payload size')


def verify_checkpoint(info: ModelInfo, expected_sha256: str) -> ModelVerification:
    """Explicit, read-only file digest check; not architecture or license approval."""
    if info.status != 'local_candidate' or info.path is None or info.fingerprint is None:
        raise ValueError('A unique local checkpoint candidate is required')
    checkpoint_name(info.model_id)
    if not isinstance(expected_sha256, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', expected_sha256):
        raise ValueError('An expected SHA-256 from a trusted source is required')
    path = info.path
    path_fp, handle_fp = info.fingerprint
    if _fingerprint(_safe_file(path)) != path_fp:
        raise ValueError('Checkpoint changed; refresh inventory')
    digest = sha256()
    with path.open('rb') as stream:
        before = _descriptor_stat(stream)
        if (_fingerprint(before) != handle_fp or
                _fingerprint(_safe_file(path)) != path_fp):
            raise ValueError('Checkpoint changed; refresh inventory')
        prefix = stream.read(8)
        length = int.from_bytes(prefix, 'little')
        if len(prefix) != 8 or not 2 <= length <= min(MAX_HEADER, before.st_size - 8):
            raise ValueError('Invalid safetensors header size')
        header = stream.read(length)
        if len(header) != length:
            raise ValueError('Truncated safetensors header')
        _check_header(header, before.st_size - 8 - length)
        digest.update(prefix)
        digest.update(header)
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
        if (_fingerprint(_descriptor_stat(stream)) != handle_fp or
                _fingerprint(_safe_file(path)) != path_fp):
            raise ValueError('Checkpoint changed during verification')
    if _fingerprint(_safe_file(path)) != path_fp:
        raise ValueError('Checkpoint changed during verification')
    actual = digest.hexdigest()
    if actual != expected_sha256.lower():
        raise ValueError('Checkpoint SHA-256 mismatch')
    return ModelVerification(info.model_id, actual, before.st_size)


def write_extra_model_paths(dest: Path, checkpoint_root: Path) -> Path:
    """Create a separate, explicitly requested ComfyUI-compatible config only."""
    root = _local_root(checkpoint_root)
    dest = Path(dest).expanduser().absolute()
    if dest.suffix.lower() not in ('.yaml', '.yml'):
        raise ValueError('Select a separate YAML config filename')
    dest = _local_root(dest.parent) / dest.name
    payload = json.dumps({'nearnights': {'base_path': str(root), 'checkpoints': '.'}}, ensure_ascii=False, indent=2).encode('utf-8')
    with dest.open('xb') as stream:
        try:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            dest.unlink(missing_ok=True)
            raise
    return dest
