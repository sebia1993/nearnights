"""Cross-check a closed smoke ledger using a private read-only snapshot.

Consistency is not evidence of actual inference, hardware, or report authenticity.
"""
from contextlib import closing
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import sqlite3
from tempfile import TemporaryDirectory

MAX_DB = 16 * 1024 * 1024


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _json_object(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, 'Duplicate ledger JSON key')
            result[key] = value
        return result
    _require(isinstance(raw, str) and len(raw) <= 256 * 1024, 'Invalid ledger JSON size')
    value = json.loads(raw, object_pairs_hook=pairs)
    _require(isinstance(value, dict), 'Expected ledger JSON object')
    json.dumps(value, allow_nan=False)  # Reject non-finite values, including exponent overflow.
    return value


def _same_json(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def _snapshot(root):
    db = root / 'jobs.db'
    sidecars = [root / ('jobs.db' + suffix) for suffix in ('-wal', '-shm', '-journal')]

    def check_closed():
        _require(not any(p.exists() or p.is_symlink() for p in sidecars),
                 'Close the smoke ledger normally and preserve all sidecars; do not delete them')

    check_closed()
    _require(not db.is_symlink() and db.resolve(strict=True) == db and db.is_file(), 'Unsafe ledger path')
    before = db.stat()
    _require(0 < before.st_size <= MAX_DB, 'Invalid ledger size')
    with db.open('rb') as stream:
        raw = stream.read(MAX_DB + 1)
    after = db.stat()
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    _require(len(raw) == before.st_size and all(getattr(before, k) == getattr(after, k) for k in fields),
             'Ledger changed while being read')
    check_closed()
    _require(raw.startswith(b'SQLite format 3\x00'), 'Invalid SQLite header')
    return raw


def review_smoke_ledger(directory, manifest):
    """Require exactly one completed smoke job matching the already-checked manifest.

    The original path may be relocated: compare the stored output suffix, not
    its former drive letter. Never open the original database with SQLite.
    """
    try:
        root = Path(directory).resolve(strict=True)
        raw = _snapshot(root)
        with TemporaryDirectory(prefix='nearnights-ledger-review-') as temp:
            copy = Path(temp) / 'jobs.db'
            copy.write_bytes(raw)
            with closing(sqlite3.connect(copy.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as conn:
                conn.execute('PRAGMA trusted_schema=OFF')
                conn.execute('PRAGMA query_only=ON')
                # Bound the SQLite VM work even for an invalid supplied ledger.
                budget = 2000
                def progress():
                    nonlocal budget
                    budget -= 1
                    return int(budget <= 0)
                conn.set_progress_handler(progress, 1000)
                _require(conn.execute('PRAGMA user_version').fetchone() == (1,), 'Wrong ledger schema version')
                tables = conn.execute("SELECT name,type,sql FROM sqlite_master WHERE name IN ('jobs','job_observations')").fetchall()
                _require(len(tables) == 2 and all(t[1] == 'table' and isinstance(t[2], str)
                    and t[2].upper().startswith('CREATE TABLE ') for t in tables), 'Missing ordinary ledger tables')
                _require(conn.execute('PRAGMA quick_check(1)').fetchall() == [('ok',)], 'Ledger integrity check failed')
                rows = conn.execute('SELECT id,batch_id,prompt_id,request_json,ordinal,status,cancel_requested,retry_of,output_path,error,created_at FROM jobs LIMIT 2').fetchall()
                observations = conn.execute('SELECT job_id,observation_json FROM job_observations LIMIT 2').fetchall()
                _require(len(rows) == len(observations) == 1, 'Expected one isolated smoke job and observation')
                job, batch, prompt, request, ordinal, status, cancel, retry, output, error, created = rows[0]
                _require((job, batch, prompt, created) == (manifest['job_id'], manifest['batch_id'], manifest['prompt_id'], manifest['created_at']), 'Ledger identity mismatch')
                _require(type(ordinal) is int and type(cancel) is int and (ordinal, status, cancel, retry, error) == (1, 'completed', 0, None, None), 'Ledger is not a completed smoke job')
                _require(_same_json(_json_object(request), manifest['request']), 'Ledger request mismatch')
                _require(observations[0][0] == job and _same_json(_json_object(observations[0][1]), manifest['observation']), 'Ledger observation mismatch')
                _require(isinstance(output, str) and any(p.is_absolute() and '..' not in p.parts and p.parts[-3:] == ('images', job, 'image.png') for p in (PureWindowsPath(output), PurePosixPath(output))), 'Ledger output identity mismatch')
        _require(_snapshot(root) == raw, 'Ledger changed during review')
    except (OSError, sqlite3.Error, KeyError, TypeError) as exc:
        raise ValueError('Invalid or incomplete closed smoke ledger') from exc
    return {'ledger_consistent': True}
