"""Durable queue contract; no model or GPU required."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
import uuid

from studio.local_ai.jobs import JobStore
from studio.local_ai.workflow import GenerationRequest


class JobStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'jobs.db'
        self.store = JobStore(self.path)
        self.request = GenerationRequest('원문', 'blue chip', 'blur', 'base.safetensors', 512, 512, 1, 7, 41, 4)

    def test_serial_queue_persisted_seed_and_identity(self):
        ids = self.store.enqueue(self.request)
        self.assertEqual(len(set(ids)), 4)
        reopened = JobStore(self.path)
        rows = reopened.list_jobs()
        self.assertEqual([r['id'] for r in rows], ids)
        self.assertEqual([r['request'].seed for r in rows], [41, 42, 43, 44])
        self.assertEqual({r['request'].count for r in rows}, {1})
        self.assertEqual(len({r['batch_id'] for r in rows}), 1)
        self.assertEqual(len({r['client_id'] for r in rows}), 4)
        self.assertTrue(all(r['request'].prompt_original == '원문' for r in rows))
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('PRAGMA journal_mode').fetchone()[0], 'wal')

    def test_claim_is_durable_and_unknown_blocks_duplicate_submission(self):
        first, second, *_ = self.store.enqueue(self.request)
        claimed = self.store.claim_next()
        self.assertEqual(claimed['id'], first)
        self.assertEqual(claimed['status'], 'unknown')
        self.assertIsNone(claimed['prompt_id'])
        reopened = JobStore(self.path)
        self.assertIsNone(reopened.claim_next())
        with self.assertRaises(ValueError):
            reopened.retry(first)
        prompt = str(uuid.uuid4())
        reopened.bind_prompt(first, prompt)
        reopened.mark_running(first)
        self.assertIsNone(self.store.claim_next())
        reopened.mark_completed(first, 'image.png')
        self.assertEqual(self.store.get(first)['output_path'], 'image.png')
        self.assertEqual(self.store.claim_next()['id'], second)

    def test_concurrent_claims_from_two_connections_admit_one_job(self):
        ids = self.store.enqueue(self.request)
        other = JobStore(self.path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(lambda store: store.claim_next(), (self.store, other)))
        claimed = [row for row in claims if row is not None]
        self.assertEqual([row['id'] for row in claimed], [ids[0]])
        self.assertEqual([row['status'] for row in self.store.list_jobs()], ['unknown', 'queued', 'queued', 'queued'])

    def test_unknown_retains_prompt_id_and_requires_reconciliation(self):
        first = self.store.enqueue(replace(self.request, count=1))[0]
        self.store.claim_next()
        prompt = str(uuid.uuid4())
        self.store.bind_prompt(first, prompt)
        self.store.mark_running(first)
        self.store.mark_unknown(first, 'connection lost')
        row = JobStore(self.path).get(first)
        self.assertEqual((row['status'], row['prompt_id']), ('unknown', prompt))
        self.assertIsNone(self.store.claim_next())
        with self.assertRaises(ValueError):
            self.store.bind_prompt(first, str(uuid.uuid4()))
        self.store.bind_prompt(first, prompt)
        self.store.mark_running(first)
        self.store.mark_completed(first, 'verified.png')
        self.assertEqual(self.store.get(first)['status'], 'completed')

    def test_cancel_queued_locally_and_request_active_cancel(self):
        first, second, *_ = self.store.enqueue(self.request)
        self.store.claim_next()
        self.store.bind_prompt(first, str(uuid.uuid4()))
        self.store.mark_running(first)
        self.store.request_cancel(second)
        self.assertEqual(self.store.get(second)['status'], 'cancelled')
        self.store.request_cancel(first)
        self.assertEqual(self.store.get(first)['status'], 'running')
        self.assertTrue(self.store.get(first)['cancel_requested'])
        with self.assertRaises(ValueError):
            self.store.mark_completed(first, 'image.png')
        self.store.confirm_cancelled(first)
        self.assertEqual(self.store.get(first)['status'], 'cancelled')

    def test_shutdown_cancel_all_persists_and_blocks_new_dispatch(self):
        first, second, third, fourth = self.store.enqueue(self.request)
        self.store.claim_next()
        self.store.bind_prompt(first, str(uuid.uuid4()))
        self.store.mark_running(first)
        self.store.mark_completed(first, 'keep.png')
        self.store.claim_next()
        self.assertEqual(self.store.request_cancel_all(), 3)
        reopened = JobStore(self.path)
        self.assertEqual(reopened.get(first)['output_path'], 'keep.png')
        self.assertEqual(reopened.get(second)['status'], 'unknown')
        self.assertTrue(reopened.get(second)['cancel_requested'])
        self.assertEqual(reopened.get(third)['status'], 'cancelled')
        self.assertEqual(reopened.get(fourth)['status'], 'cancelled')
        self.assertIsNone(reopened.claim_next())
        self.assertEqual(reopened.request_cancel_all(), 0)
        with self.assertRaises(ValueError):
            reopened.retry(second)

    def test_retry_new_identity_preserves_seed_and_source(self):
        first = self.store.enqueue(replace(self.request, count=1))[0]
        self.store.claim_next()
        self.store.mark_failed(first, 'model unavailable')
        retry = self.store.retry(first)
        self.assertNotEqual(first, retry)
        self.assertEqual(self.store.get(retry)['request'], self.store.get(first)['request'])
        self.assertEqual(self.store.get(retry)['retry_of'], first)
        self.assertEqual(self.store.get(first)['status'], 'failed')
        self.assertNotEqual(self.store.get(retry)['client_id'], self.store.get(first)['client_id'])
        with self.assertRaises(ValueError):
            self.store.retry(retry)

    def test_invalid_transitions_and_duplicate_prompt_id(self):
        first, second, *_ = self.store.enqueue(self.request)
        with self.assertRaises(ValueError):
            self.store.mark_completed(first, 'image.png')
        self.store.claim_next()
        with self.assertRaises(ValueError):
            self.store.confirm_cancelled(first)
        prompt = str(uuid.uuid4())
        self.store.bind_prompt(first, prompt)
        with self.assertRaises(ValueError):
            self.store.mark_completed(first, '')
        self.store.mark_completed(first, 'image.png')
        self.store.claim_next()
        with self.assertRaises(ValueError):
            self.store.bind_prompt(second, prompt)
        self.assertEqual(self.store.get(second)['status'], 'unknown')

    def test_quiescent_ledger_backup_and_restore(self):
        first, second = self.store.enqueue(replace(self.request, count=2))
        output = self.path.parent / 'existing-output.png'
        output.write_bytes(b'unchanged synthetic output')
        self.assertEqual(self.store.claim_next()['id'], first)
        self.store.bind_prompt(first, str(uuid.uuid4()))
        self.store.mark_running(first)
        self.store.mark_completed(first, str(output))
        self.store.request_cancel(second)
        expected = self.store.list_jobs()
        self.assertIsNone(self.store.claim_next())
        # All JobStore connections are closed between calls; never copy a live WAL.
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0], 0)
        for suffix in ('-wal', '-shm', '-journal'):
            self.assertFalse(Path(str(self.path) + suffix).exists())
        backup = self.path.parent / 'backup' / 'jobs.db'
        backup.parent.mkdir()
        shutil.copy2(self.path, backup)
        backup_bytes = backup.read_bytes()

        # Keep the newer ledger intact and restore into a separate location.
        newer = self.store.enqueue(replace(self.request, count=1))[0]
        restored_path = self.path.parent / 'restored' / 'jobs.db'
        restored_path.parent.mkdir()
        shutil.copy2(backup, restored_path)
        restored = JobStore(restored_path)
        self.assertEqual(restored.list_jobs(), expected)
        self.assertIsNone(restored.claim_next())
        with closing(sqlite3.connect(restored_path)) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(self.store.get(newer)['status'], 'queued')
        self.assertEqual(backup.read_bytes(), backup_bytes)
        self.assertEqual(output.read_bytes(), b'unchanged synthetic output')

    def test_invalid_request_and_unknown_job_never_mutate(self):
        with self.assertRaises(ValueError):
            self.store.enqueue(replace(self.request, seed=2**64-1))
        self.assertEqual(self.store.list_jobs(), [])
        with self.assertRaises(ValueError):
            self.store.request_cancel(uuid.uuid4().hex)


if __name__ == '__main__':
    unittest.main()
