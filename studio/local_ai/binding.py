"""Bind a persistent job ledger to its selected local configuration.

Call bind and check only while the worker holds the ledger lease. This guards
accidental configuration changes, not hostile filesystem or engine identity.
"""
import json
import os
from pathlib import Path
import sqlite3
import stat


class ConfigurationMismatch(RuntimeError):
    """Existing work or storage identity is incompatible with this session."""


def _identity(value, *, directory):
    path = Path(value)
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path:
            raise ValueError('Noncanonical local path')
        if str(path.anchor).startswith(('\\\\', '//')):
            raise ValueError('Network path is not supported')
        info = path.stat()
        if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
            raise ValueError('Unexpected path type')
        if not info.st_ino:
            raise ValueError('File identity unavailable')
        return [os.path.normcase(str(path)), info.st_dev, info.st_ino]
    except (OSError, ValueError) as exc:
        raise ConfigurationMismatch('Local path unavailable or identity cannot be established') from exc


class SessionBinding:
    def __init__(self, db, config):
        self.db = Path(db)
        self.config = config
        self._db_identity = _identity(self.db, directory=False)
        self._expected = self._snapshot()
        self._bound = False

    def _snapshot(self):
        config = self.config
        snapshot = {
            'schema': 1, 'port': config.port, 'profile': config.profile,
            'managed': config.managed,
            'runtime': _identity(config.root, directory=True) if config.managed else None,
            'output': _identity(config.output, directory=True),
        }
        checkpoint_root = getattr(config, 'checkpoint_root', None)
        if checkpoint_root is not None:
            snapshot['checkpoint_root'] = _identity(checkpoint_root, directory=True)
        return json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)

    def _check_paths(self):
        if (_identity(self.db, directory=False) != self._db_identity or
                self._snapshot() != self._expected):
            raise ConfigurationMismatch('Selected configuration or local storage identity changed')

    def bind(self):
        """Atomically record the configuration; never adopt an unbound nonempty ledger."""
        self._check_paths()
        conn = sqlite3.connect(self.db.as_uri() + '?mode=rw', uri=True, timeout=10)
        try:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute('CREATE TABLE IF NOT EXISTS session_binding ('
                         'id INTEGER PRIMARY KEY CHECK(id=1), config_json TEXT NOT NULL)')
            row = conn.execute('SELECT config_json FROM session_binding WHERE id=1').fetchone()
            has_jobs = conn.execute('SELECT 1 FROM jobs LIMIT 1').fetchone() is not None
            if row is None or row[0] != self._expected:
                if has_jobs:
                    raise ConfigurationMismatch('Existing job ledger requires its original bound configuration')
                conn.execute('INSERT OR REPLACE INTO session_binding VALUES (1, ?)', (self._expected,))
            self._check_paths()
            conn.commit()
            self._bound = True
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def check(self):
        if not self._bound:
            raise ConfigurationMismatch('Job ledger has not been bound')
        self._check_paths()
