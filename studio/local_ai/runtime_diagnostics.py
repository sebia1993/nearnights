"""Bounded, local, application-owned lifecycle diagnostics; no child output."""
from datetime import datetime, timezone
import os
from pathlib import Path
import stat
import uuid

from .lease import WorkerBusy, WorkerLease
from .local_paths import resolve_local_path

MAX_BYTES = 16 * 1024
EVENTS = frozenset(('starting', 'ready', 'start_failed', 'process_exited',
                    'startup_timeout', 'device_mismatch', 'ownership_lost',
                    'stopped', 'stop_failed'))


class RuntimeDiagnostics:
    def __init__(self, data_dir):
        self.root = Path(data_dir)
        self.run_id = uuid.uuid4().hex
        self.path = self.root / 'logs' / 'runtime-events.log'

    def record(self, event):
        if event not in EVENTS:
            raise ValueError('Unrecognized runtime diagnostic event')
        line = f'{datetime.now(timezone.utc).isoformat()} {self.run_id} {event}\n'.encode('ascii')
        try:
            root = resolve_local_path(self.root)
            folder = root / 'logs'
            if resolve_local_path(folder) != folder:
                return False
            folder.mkdir(parents=True, exist_ok=True)
            if resolve_local_path(folder, strict=True) != folder:
                return False
            path = folder / self.path.name
            with WorkerLease(path):
                if resolve_local_path(path) != path:
                    return False
                with path.open('a+b') as stream:
                    info = os.fstat(stream.fileno())
                    actual = path.stat()
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                            not os.path.samestat(info, actual)):
                        return False
                    if info.st_size + len(line) > MAX_BYTES:
                        stream.seek(0)
                        stream.truncate()
                    stream.write(line)
                    stream.flush()
                self.path = path
            return True
        except (OSError, ValueError, WorkerBusy):
            # A diagnostic failure must not mutate job state or block cleanup.
            return False
