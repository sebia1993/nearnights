"""Synthetic SQLite smoke ledgers; no actual engine or hardware evidence."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from studio.local_ai.ledger_review import review_smoke_ledger


class SmokeLedgerReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.db = self.root / 'jobs.db'
        self.job = 'a' * 32
        self.batch = 'b' * 32
        self.prompt = '12345678-1234-1234-1234-123456789abc'
        self.req = dict(model_id='fixture.safetensors', count=1, seed=0)
        self.observation = dict(schema=1, stage='before_enqueue', runtime={'profile': 'CPU'}, model={})
        self.manifest = dict(job_id=self.job, batch_id=self.batch, prompt_id=self.prompt,
                             request=self.req, created_at='2026-11-30T00:00:00+00:00',
                             observation=self.observation)
        self.conn = sqlite3.connect(self.db)
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.executescript('''PRAGMA user_version=1;
            CREATE TABLE jobs (id TEXT PRIMARY KEY, batch_id TEXT, prompt_id TEXT,
                request_json TEXT, ordinal INTEGER, status TEXT, cancel_requested INTEGER,
                retry_of TEXT, output_path TEXT, error TEXT, created_at TEXT);
            CREATE TABLE job_observations (job_id TEXT PRIMARY KEY, observation_json TEXT);''')
        self.conn.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)',
            (self.job, self.batch, self.prompt, json.dumps(self.req), 1, 'completed', 0,
             None, f'C:/old/run/images/{self.job}/image.png', None, self.manifest['created_at']))
        self.conn.execute('INSERT INTO job_observations VALUES (?,?)', (self.job, json.dumps(self.observation)))
        self.conn.commit()
        self.conn.close()

    def change(self, sql, params=()):
        with sqlite3.connect(self.db) as conn:
            conn.execute(sql, params)
        conn.close()

    def test_closed_wal_database_is_reviewed_without_original_changes(self):
        before = self.db.read_bytes()
        self.assertEqual(review_smoke_ledger(self.root, self.manifest), {'ledger_consistent': True})
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual({p.name for p in self.root.iterdir()}, {'jobs.db'})

    def test_wrong_job_state_or_path_rejected(self):
        self.change('UPDATE jobs SET status=?', ('unknown',))
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)
        self.change('UPDATE jobs SET status=?, output_path=?', ('completed', 'C:/other/image.png'))
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)

    def test_observation_mismatch_and_duplicate_key_rejected(self):
        for raw in ('{}', '{"schema":2,"schema":1}'):
            self.change('UPDATE job_observations SET observation_json=?', (raw,))
            with self.assertRaises(ValueError):
                review_smoke_ledger(self.root, self.manifest)

    def test_additional_job_rejected(self):
        self.change('INSERT INTO jobs SELECT ?,batch_id,prompt_id,request_json,ordinal,status,cancel_requested,retry_of,output_path,error,created_at FROM jobs', ('c'*32,))
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)

    def test_active_wal_sidecar_refused_without_removal(self):
        sidecar = self.root / 'jobs.db-wal'
        sidecar.write_bytes(b'fixture')
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)
        self.assertEqual(sidecar.read_bytes(), b'fixture')

    def test_missing_corrupt_and_wrong_schema_rejected(self):
        self.change('PRAGMA user_version=2')
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)
        self.db.write_bytes(b'not sqlite')
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)
        self.db.unlink()
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)

    def test_json_type_mismatch_rejected(self):
        for key, value in (('count', True), ('seed', False), ('seed', 0.0)):
            with self.subTest(key=key, value=value):
                self.change('UPDATE jobs SET request_json=?', (json.dumps(dict(self.req, **{key: value})),))
                with self.assertRaises(ValueError):
                    review_smoke_ledger(self.root, self.manifest)
        self.change('UPDATE jobs SET request_json=?', (json.dumps(self.req),))
        self.change('UPDATE job_observations SET observation_json=?', (json.dumps(dict(self.observation, schema=True)),))
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)

    def test_nonfinite_json_rejected_even_when_both_records_match(self):
        self.req['cfg'] = float('inf')
        self.change('UPDATE jobs SET request_json=?', (json.dumps(self.req),))
        with self.assertRaises(ValueError):
            review_smoke_ledger(self.root, self.manifest)

    def test_ledger_change_after_snapshot_rejected(self):
        from unittest.mock import patch
        from studio.local_ai import ledger_review
        original = ledger_review._snapshot
        with patch.object(ledger_review, '_snapshot', side_effect=changed_once(original, self)):
            with self.assertRaisesRegex(ValueError, 'Ledger changed during review'):
                review_smoke_ledger(self.root, self.manifest)
        conn = sqlite3.connect(self.db)
        try:
            self.assertEqual(conn.execute('SELECT status FROM jobs').fetchone(), ('unknown',))
        finally:
            conn.close()


def changed_once(original, case):
    first = True
    def snapshot(root):
        nonlocal first
        raw = original(root)
        if first:
            first = False
            case.change('UPDATE jobs SET status=?', ('unknown',))
        return raw
    return snapshot
