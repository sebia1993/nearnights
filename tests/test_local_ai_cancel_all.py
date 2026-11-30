import sqlite3
import unittest
from studio.local_ai.cancel_all import request_cancel_all

class CancelAllTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        self.conn.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, status TEXT, cancel_requested INTEGER, updated_at TEXT, output_path TEXT)')
        self.conn.executemany('INSERT INTO jobs VALUES (?,?,0,?,?)', [(s,s,'old','keep') for s in ('queued','unknown','submitted','running','completed','failed','cancelled')])
        self.conn.commit()
    def rows(self):
        return {r[0]:r[1:] for r in self.conn.execute('SELECT * FROM jobs')}
    def test_queued_cancelled_active_remain_uncertain(self):
        with self.conn:
            self.assertEqual(request_cancel_all(self.conn, 'new'), 4)
        rows=self.rows()
        self.assertEqual(rows['queued'], ('cancelled',1,'new','keep'))
        for status in ('unknown','submitted','running'):
            self.assertEqual(rows[status],(status,1,'new','keep'))
        for status in ('completed','failed','cancelled'):
            self.assertEqual(rows[status],(status,0,'old','keep'))
    def test_repeat_is_noop(self):
        with self.conn:
            request_cancel_all(self.conn, 'new')
            before=self.rows()
            self.assertEqual(request_cancel_all(self.conn, 'later'), 0)
        self.assertEqual(self.rows(),before)
    def test_transaction_rollback(self):
        before=self.rows()
        with self.assertRaises(RuntimeError):
            with self.conn:
                request_cancel_all(self.conn,'new')
                raise RuntimeError('injected failure')
        self.assertEqual(self.rows(),before)
