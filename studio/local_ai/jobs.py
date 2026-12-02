"""Persistent local AI job ledger. A claim is durable before any engine POST."""
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from datetime import datetime, timezone
import json
import sqlite3
import uuid

from .client import prompt_uuid
from .cancel_all import request_cancel_all
from .execution_failure import record_execution_failure
from .observations import canonical_observation
from .unknown_retirement import ensure_retirement_table, retire_unknown_row
from .workflow import GenerationRequest, validate_request

ACTIVE = ('unknown', 'submitted', 'running')
TERMINAL = ('completed', 'failed', 'cancelled', 'retired_unknown')


def now():
    return datetime.now(timezone.utc).isoformat()


class JobStore:
    """One transaction per mutation; never automatically requeue an uncertain job."""
    def __init__(self, db: Path):
        self.db = Path(db).resolve()
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            with conn:
                version = conn.execute('PRAGMA user_version').fetchone()[0]
                if version not in (0, 1):
                    raise ValueError('Unsupported Local AI job database schema')
                conn.execute('''CREATE TABLE IF NOT EXISTS jobs (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE, batch_id TEXT NOT NULL,
                    client_id TEXT NOT NULL UNIQUE, prompt_id TEXT UNIQUE,
                    request_json TEXT NOT NULL, ordinal INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('queued','unknown','submitted','running','completed','failed','cancelled')),
                    cancel_requested INTEGER NOT NULL DEFAULT 0,
                    retry_of TEXT REFERENCES jobs(id), output_path TEXT,
                    error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                )''')
                # Additive optional table: old schema-1 ledgers remain readable.
                conn.execute('''CREATE TABLE IF NOT EXISTS job_observations (
                    job_id TEXT PRIMARY KEY REFERENCES jobs(id), observation_json TEXT NOT NULL
                )''')
                ensure_retirement_table(conn)
                conn.execute('PRAGMA user_version=1')

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.db, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('PRAGMA foreign_keys=ON')
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _write(self):
        with self._connection() as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise

    @staticmethod
    def _read(conn, job_id):
        row = conn.execute('''SELECT jobs.*, job_observations.observation_json, job_retirements.retired_at FROM jobs
                              LEFT JOIN job_observations ON job_observations.job_id=jobs.id
                              LEFT JOIN job_retirements ON job_retirements.job_id=jobs.id
                              WHERE jobs.id=?''', (job_id,)).fetchone()
        if row is None:
            raise ValueError('Unknown Local AI job')
        return row

    @staticmethod
    def _decode(row):
        result = dict(row)
        result['request'] = validate_request(GenerationRequest(**json.loads(result.pop('request_json'))))
        result['cancel_requested'] = bool(result['cancel_requested'])
        retired_at = result.pop('retired_at', None)
        if retired_at is not None:
            result['status'] = 'retired_unknown'
            result['retired_at'] = retired_at
        observation = result.pop('observation_json')
        if observation is not None:
            result['observation'] = canonical_observation(json.loads(observation), result['request'].model_id)
        return result

    @staticmethod
    def _insert(conn, request, batch_id, ordinal, retry_of=None):
        job_id, stamp = uuid.uuid4().hex, now()
        conn.execute('''INSERT INTO jobs (id,batch_id,client_id,request_json,ordinal,status,retry_of,created_at,updated_at)
                        VALUES (?,?,?,?,?,'queued',?,?,?)''',
                     (job_id, batch_id, str(uuid.uuid4()), json.dumps(asdict(request), ensure_ascii=False, allow_nan=False),
                      ordinal, retry_of, stamp, stamp))
        return job_id

    def enqueue(self, request: GenerationRequest, *, observation=None) -> list[str]:
        request = validate_request(request)
        if observation is not None:
            observation = canonical_observation(observation, request.model_id)
            stage = 'before_enqueue' if request.count == 1 else 'before_batch_enqueue'
            if observation['stage'] != stage:
                raise ValueError('Observation stage does not match generation count')
            if request.count != 1 and observation['model']['status'] != 'not_verified':
                raise ValueError('Use the explicit verified batch registration path')
        return self._enqueue(request, observation)

    def enqueue_verified_batch(self, request: GenerationRequest, *, observation) -> list[str]:
        """Save a single pre-batch snapshot for each job in one transaction."""
        request = validate_request(request)
        if request.count < 2:
            raise ValueError('Verified batch requires 2–100 images')
        observation = canonical_observation(observation, request.model_id)
        if (observation['stage'] != 'before_batch_enqueue' or
                observation['model']['status'] != 'local_file_matched'):
            raise ValueError('Verified batch requires a matched local file observation')
        return self._enqueue(request, observation, require_idle=True)

    def _enqueue(self, request, observation, *, require_idle=False):
        batch = uuid.uuid4().hex
        with self._write() as conn:
            if require_idle and conn.execute(
                    "SELECT 1 FROM jobs WHERE status IN ('queued','unknown','submitted','running') AND NOT EXISTS (SELECT 1 FROM job_retirements WHERE job_id=jobs.id) LIMIT 1").fetchone():
                raise ValueError('Finish or cancel unfinished jobs before verified batch registration')
            ids = [self._insert(conn, replace(request, count=1, seed=request.seed+i), batch, i+1)
                   for i in range(request.count)]
            if observation is not None:
                encoded = json.dumps(observation, ensure_ascii=False, allow_nan=False)
                conn.executemany('INSERT INTO job_observations (job_id,observation_json) VALUES (?,?)',
                                 [(job_id, encoded) for job_id in ids])
            return ids

    def get(self, job_id: str) -> dict:
        with self._connection() as conn:
            return self._decode(self._read(conn, job_id))

    def list_jobs(self) -> list[dict]:
        with self._connection() as conn:
            return [self._decode(row) for row in conn.execute('''SELECT jobs.*, job_observations.observation_json, job_retirements.retired_at FROM jobs
                      LEFT JOIN job_observations ON job_observations.job_id=jobs.id
                      LEFT JOIN job_retirements ON job_retirements.job_id=jobs.id ORDER BY jobs.seq''')]

    def claim_next(self):
        """Record dispatch intent before network I/O. Unknown blocks subsequent claims."""
        with self._write() as conn:
            if conn.execute("SELECT 1 FROM jobs WHERE status IN ('unknown','submitted','running') AND NOT EXISTS (SELECT 1 FROM job_retirements WHERE job_id=jobs.id) LIMIT 1").fetchone():
                return None
            row = conn.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY seq LIMIT 1").fetchone()
            if row is None:
                return None
            conn.execute("UPDATE jobs SET status='unknown', updated_at=? WHERE id=?", (now(), row['id']))
            return self._decode(self._read(conn, row['id']))

    def bind_prompt(self, job_id: str, prompt_id: str):
        prompt_id = prompt_uuid(prompt_id)
        with self._write() as conn:
            row = self._read(conn, job_id)
            if row['retired_at'] is not None or row['status'] != 'unknown' or row['prompt_id'] not in (None, prompt_id):
                raise ValueError('Cannot bind a different prompt to this job')
            try:
                conn.execute("UPDATE jobs SET prompt_id=?,status='submitted',error=NULL,updated_at=? WHERE id=?",
                             (prompt_id, now(), job_id))
            except sqlite3.IntegrityError as exc:
                raise ValueError('Prompt already belongs to a different job') from exc

    def _transition(self, job_id, allowed, target, *, error=None, path=None, require_prompt=False, cancel=None):
        with self._write() as conn:
            row = self._read(conn, job_id)
            if row['retired_at'] is not None or row['status'] not in allowed or (require_prompt and not row['prompt_id']):
                raise ValueError('Invalid job state transition')
            if cancel is not None and bool(row['cancel_requested']) != cancel:
                raise ValueError('Unexpected cancellation state')
            conn.execute('UPDATE jobs SET status=?,error=?,output_path=?,updated_at=? WHERE id=?',
                         (target, error, path, now(), job_id))

    def mark_running(self, job_id: str):
        self._transition(job_id, ('submitted', 'running'), 'running', require_prompt=True)

    def mark_unknown(self, job_id: str, error: str):
        self._transition(job_id, ACTIVE, 'unknown', error=str(error)[:500])

    def mark_failed(self, job_id: str, error: str):
        """Call only on a definite rejection or definite failed execution."""
        self._transition(job_id, ACTIVE, 'failed', error=str(error)[:500])

    def mark_execution_failed(self, job_id: str, reason: str):
        """Commit the confirmed failure and any same-batch halt atomically."""
        with self._write() as conn:
            record_execution_failure(conn, job_id, reason, now())

    def mark_completed(self, job_id: str, output_path: str):
        """Controller must validate and persist the output before calling this."""
        if not isinstance(output_path, str) or not output_path.strip():
            raise ValueError('Missing verified output path')
        self._transition(job_id, ('submitted', 'running'), 'completed', path=output_path,
                         require_prompt=True, cancel=False)

    def request_cancel(self, job_id: str):
        """Only queued local jobs are cancelled immediately; active requests need evidence."""
        with self._write() as conn:
            row = self._read(conn, job_id)
            if row['retired_at'] is not None or row['status'] in TERMINAL:
                raise ValueError('Job already finished')
            status = 'cancelled' if row['status'] == 'queued' else row['status']
            conn.execute('UPDATE jobs SET status=?,cancel_requested=1,updated_at=? WHERE id=?',
                         (status, now(), job_id))

    def request_cancel_all(self):
        """Cancel local queued work atomically; active work still needs engine evidence."""
        with self._write() as conn:
            return request_cancel_all(conn, now(), exclude_retired=True)

    def confirm_cancelled(self, job_id: str):
        """Call only after controller confirms safe cancellation or terminal engine state."""
        self._transition(job_id, ACTIVE, 'cancelled', cancel=True)

    def retire_unknown(self, job_id: str):
        """Only after explicit verified managed reset; never change raw outcome."""
        with self._write() as conn:
            retire_unknown_row(conn, job_id, now())

    def retry(self, job_id: str, *, observation=None) -> str:
        with self._write() as conn:
            row = self._read(conn, job_id)
            if row['status'] not in ('failed', 'cancelled'):
                raise ValueError('Only definite failed or cancelled jobs can be retried')
            original = self._decode(row)
            request = original['request']
            previous = original.get('observation')
            if previous is not None and observation is None:
                raise ValueError('Observed retry requires fresh evidence')
            if observation is not None:
                observation = canonical_observation(observation, request.model_id)
                if observation['stage'] != 'before_enqueue':
                    raise ValueError('Retry requires a fresh single-job observation')
                previous_status = previous['model']['status'] if previous else 'not_verified'
                if observation['model']['status'] != previous_status:
                    raise ValueError('Retry cannot change the model evidence class')
            new_id = self._insert(conn, request, uuid.uuid4().hex, 1, retry_of=job_id)
            if observation is not None:
                conn.execute('INSERT INTO job_observations (job_id,observation_json) VALUES (?,?)',
                             (new_id, json.dumps(observation, ensure_ascii=False, allow_nan=False)))
            return new_id
