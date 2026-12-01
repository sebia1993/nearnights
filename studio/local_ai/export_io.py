"""Exclusive export with handle-based ownership and remount checks."""
import os
from pathlib import Path
import stat


def _identity(info):
    if not stat.S_ISREG(info.st_mode) or not info.st_ino:
        raise OSError('Export file identity unavailable')
    return info.st_dev, info.st_ino


def _path_identity(path):
    if path.is_symlink() or path.resolve(strict=True) != path:
        raise OSError('Export path changed')
    return _identity(path.stat())


def _write_payload(stream, payload):
    stream.write(payload)
    stream.flush()
    os.fsync(stream.fileno())


def write_exclusive(guard, dest, payload, *, writer=_write_payload):
    """Never overwrite or clean up a file whose ownership cannot be confirmed.

    Directory and file identities detect accidental remounts/replacements; they
    do not provide a guarantee against a hostile concurrent filesystem actor.
    """
    dest = Path(dest)
    if dest.parent != guard.path or not dest.is_absolute():
        raise ValueError('Export destination outside guarded directory')
    identity = None
    guard.check()
    try:
        with dest.open('xb') as stream:
            identity = _identity(os.fstat(stream.fileno()))
            guard.check()
            if _path_identity(dest) != identity:
                raise OSError('Export file replaced before write')
            writer(stream, payload)
        guard.check()
        if _path_identity(dest) != identity:
            raise OSError('Export file replaced')
    except BaseException:
        if identity is not None:
            try:
                guard.check()
                if _path_identity(dest) == identity:
                    dest.unlink()
            except OSError:
                pass
        raise
    return dest
