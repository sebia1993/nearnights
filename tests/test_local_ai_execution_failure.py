import sqlite3
import unittest

from studio.local_ai.execution_failure import (
    execution_failure_reason, record_execution_failure, OOM, DEVICE, GENERIC, HALTED,
)


class ExecutionFailureTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute('''CREATE TABLE jobs(id TEXT PRIMARY KEY, batch_id TEXT,
            status TEXT, cancel_requested INTEGER, prompt_id TEXT, error TEXT,
            output_path TEXT, updated_at TEXT)''')
        self.db.executemany('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?)', [
            ('active', 'a', 'running', 0, 'pid', None, None, 'old'),
            ('next', 'a', 'queued', 0, None, None, None, 'old'),
            ('done', 'a', 'completed', 0, 'prior', None, 'image.png', 'old'),
            ('other', 'b', 'queued', 0, None, None, None, 'old'),
        ])
        self.db.commit()

    def row(self, key):
        return self.db.execute('SELECT * FROM jobs WHERE id=?', (key,)).fetchone()

    def status(self, exception='torch.OutOfMemoryError', prompt='pid'):
        return {'status_str': 'error', 'completed': False, 'messages': [
            ['execution_error', {'prompt_id': prompt, 'exception_type': exception,
                                 'exception_message': 'private prompt/path'}]]}

    def test_exact_torch_error_type_and_prompt(self):
        for name in ('torch.OutOfMemoryError', 'torch.cuda.OutOfMemoryError'):
            self.assertEqual(execution_failure_reason(self.status(name), 'pid'), OOM)
        self.assertEqual(execution_failure_reason(self.status('torch.AcceleratorError'), 'pid'), DEVICE)
        self.assertEqual(execution_failure_reason(self.status('RuntimeError'), 'pid'), GENERIC)
        self.assertEqual(execution_failure_reason(self.status(prompt='other'), 'pid'), GENERIC)

    def test_ambiguous_or_malformed_evidence_generic(self):
        status = self.status()
        status['messages'].append(['execution_error', {'prompt_id': 'pid', 'exception_type': 'RuntimeError'}])
        self.assertEqual(execution_failure_reason(status, 'pid'), GENERIC)
        for messages in (None, {}, [['execution_error']], [['execution_error', None]]):
            self.assertEqual(execution_failure_reason(dict(self.status(), messages=messages), 'pid'), GENERIC)
        self.assertEqual(execution_failure_reason(dict(self.status(), completed=True), 'pid'), GENERIC)

    def test_batch_halted_atomically_only_queued_siblings(self):
        with self.db:
            record_execution_failure(self.db, 'active', OOM, 'new')
        self.assertEqual((self.row('active')['status'], self.row('active')['error']), ('failed', OOM))
        self.assertEqual((self.row('next')['status'], self.row('next')['error'], self.row('next')['cancel_requested']), ('cancelled', HALTED, 1))
        self.assertEqual(self.row('done')['output_path'], 'image.png')
        self.assertEqual(self.row('other')['status'], 'queued')

    def test_generic_failure_preserves_queue_and_cancellation_wins(self):
        with self.db:
            record_execution_failure(self.db, 'active', GENERIC, 'new')
        self.assertEqual(self.row('next')['status'], 'queued')
        with self.db:
            self.db.execute("UPDATE jobs SET status='running', cancel_requested=1 WHERE id='active'")
            record_execution_failure(self.db, 'active', DEVICE, 'new')
        self.assertEqual(self.row('active')['status'], 'cancelled')
        self.assertEqual(self.row('next')['status'], 'cancelled')

    def test_rollback_on_sibling_write_failure(self):
        self.db.execute("CREATE TRIGGER reject_sibling BEFORE UPDATE ON jobs WHEN NEW.id='next' BEGIN SELECT RAISE(ABORT,'injected failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db:
                record_execution_failure(self.db, 'active', OOM, 'new')
        self.assertEqual(self.row('active')['status'], 'running')
        self.assertEqual(self.row('next')['status'], 'queued')

    def test_no_invalid_transition_or_arbitrary_error_text(self):
        for key, reason in (('done', OOM), ('active', 'private message')):
            with self.assertRaises(ValueError):
                with self.db:
                    record_execution_failure(self.db, key, reason, 'new')
        self.assertEqual(self.row('active')['status'], 'running')


if __name__ == '__main__':
    unittest.main()
