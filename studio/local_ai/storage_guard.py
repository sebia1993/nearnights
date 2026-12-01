"""Guard staged output against accidental directory replacement or remount."""
import os
from pathlib import Path
import shutil
import stat
import tempfile

from .local_paths import resolve_local_path


def _identity(path):
    path = Path(path)
    try:
        resolved = resolve_local_path(path, strict=True)
    except ValueError as exc:
        raise OSError('Output drive is not local or available') from exc
    if resolved != path:
        raise OSError('Output path is no longer canonical')
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise OSError('Output directory identity unavailable')
    return info.st_dev, info.st_ino


class DirectoryIdentity:
    def __init__(self, path):
        self.path = Path(path)
        self.identity = _identity(self.path)

    def check(self):
        if _identity(self.path) != self.identity:
            raise OSError('Output directory identity changed; reconnect original storage')


class StagedOutput:
    """Publish only the staging directory we created, not a replacement path.

    This is an accidental-change guard, not protection against hostile TOCTOU.
    Leave uncertain directories untouched for manual recovery.
    """
    def __init__(self, root):
        self.root = root
        self.path = None
        self.guard = None
        self.published = False

    def __enter__(self):
        self.root.check()
        self.path = Path(tempfile.mkdtemp(prefix='.stage-', dir=self.root.path))
        self.root.check()
        self.guard = DirectoryIdentity(self.path)
        return self

    def _check(self):
        if self.guard is None or self.published:
            raise RuntimeError('Staging directory is not active')
        self.root.check()
        self.guard.check()

    def write(self, name, raw):
        if name not in ('image.png', 'thumbnail.png', 'manifest.json'):
            raise ValueError('Unexpected output filename')
        self._check()
        with (self.path / name).open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        self._check()

    def publish(self, target):
        target = Path(target)
        if target.parent != self.root.path or target == self.path or target.name.startswith('.'):
            raise ValueError('Unexpected output destination')
        self._check()
        if target.exists() or target.is_symlink():
            return False
        try:
            os.rename(self.path, target)
        except OSError:
            self._check()
            if target.exists() or target.is_symlink():
                return False
            raise
        self.published = True
        self.root.check()
        if _identity(target) != self.guard.identity:
            raise OSError('Published directory identity changed')
        return True

    def __exit__(self, exc_type, exc, tb):
        if self.published:
            return False
        try:
            self._check()
            shutil.rmtree(self.path)
        except OSError:
            if exc_type is None:
                raise
        return False
