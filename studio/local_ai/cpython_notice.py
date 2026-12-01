"""Preserve the build interpreter's installed notice, not legal clearance."""
from hashlib import sha256
from pathlib import Path

MAX_NOTICE = 2 * 1024 * 1024
DEST = 'third_party_notices/cpython'


def observe_cpython_notice(base_prefix):
    """Read exact bounded bytes from the official Windows install layout."""
    base = Path(base_prefix).resolve(strict=True)
    path = base / 'LICENSE.txt'
    if path.is_symlink() or not path.is_file() or path.resolve(strict=True) != path:
        raise ValueError('Installed CPython LICENSE.txt missing or redirected')
    before = path.stat()
    if not 0 < before.st_size <= MAX_NOTICE:
        raise ValueError('Invalid installed CPython notice size')
    with path.open('rb') as stream:
        data = stream.read(MAX_NOTICE + 1)
    after = path.stat()
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    if (len(data) != before.st_size or path.is_symlink()
            or path.resolve(strict=True) != path
            or any(getattr(before, k) != getattr(after, k) for k in fields)):
        raise ValueError('Installed CPython notice changed during observation')
    return data


def stage_cpython_notice(run, data):
    """Use a distinct archive path; never overwrite staged package notices."""
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_NOTICE:
        raise ValueError('Invalid CPython notice bytes')
    parent = Path(run) / 'notice-stage' / 'cpython'
    parent.mkdir()
    target = parent / 'LICENSE.txt'
    with target.open('xb') as stream:
        stream.write(data)
    return ['--add-data', f'{target}:{DEST}'], {f'{DEST}/LICENSE.txt': sha256(data).hexdigest()}
