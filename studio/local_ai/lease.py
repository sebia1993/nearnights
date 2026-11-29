"""Process-lifetime ownership for one local job ledger; never delete the lock file."""
import errno
import os
from pathlib import Path


class WorkerBusy(RuntimeError):
    """Another live worker owns the ledger; do not dispatch or reconcile."""


class WorkerLease:
    def __init__(self, db):
        db = Path(db).resolve()
        self.path = db.with_name(db.name + '.worker.lock')
        self._stream = None

    def __enter__(self):
        if self._stream is not None:
            raise WorkerBusy('Worker lease already held')
        if self.path.is_symlink() or self.path.resolve() != self.path:
            raise ValueError('Unsafe worker lock path')
        stream = self.path.open('a+b')
        try:
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                # Windows permits a byte-range lock beyond EOF.
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            stream.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise WorkerBusy('Another Local AI worker owns this job ledger') from exc
            raise
        except BaseException:
            stream.close()
            raise
        self._stream = stream
        return self

    def __exit__(self, exc_type, exc, tb):
        stream, self._stream = self._stream, None
        if stream is not None:
            # Closing releases the OS lock, including after a process crash.
            # Do not unlink: another process may have opened this same inode.
            stream.close()
