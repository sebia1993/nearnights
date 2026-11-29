"""Cross-process worker ownership; no engine or model weights required."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from threading import Event, Thread
from types import SimpleNamespace

from studio.local_ai.lease import WorkerLease, WorkerBusy
from studio.local_ai.transport import JobWorker


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / '한글 jobs.db'

    def test_same_ledger_exclusive_and_reusable(self):
        with WorkerLease(self.db):
            with self.assertRaises(WorkerBusy):
                with WorkerLease(self.db):
                    self.fail('second owner')
            with WorkerLease(self.db.with_name('other.db')):
                pass
        with WorkerLease(self.db):
            pass

    def test_release_on_exception(self):
        with self.assertRaisesRegex(RuntimeError, 'simulated'):
            with WorkerLease(self.db):
                raise RuntimeError('simulated')
        with WorkerLease(self.db):
            pass

    def test_process_contention_and_crash_release(self):
        code = ('from studio.local_ai.lease import WorkerLease; '
                'import sys,time; '
                'lease=WorkerLease(sys.argv[1]); lease.__enter__(); '
                'print("locked",flush=True); time.sleep(60)')
        proc = subprocess.Popen([sys.executable, '-c', code, str(self.db)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            # Poll a bounded sentinel handshake, not a fixed startup delay.
            from queue import Queue
            lines = Queue()
            reader = Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True)
            reader.start()
            self.assertEqual(lines.get(timeout=10).strip(), 'locked')
            with self.assertRaises(WorkerBusy):
                with WorkerLease(self.db):
                    self.fail('second process owns the lease')
        finally:
            proc.kill()
            proc.communicate(timeout=10)
        with WorkerLease(self.db):
            pass

    def test_contending_worker_does_not_dispatch_or_poll(self):
        calls = []
        store = SimpleNamespace(db=self.db, list_jobs=lambda: [])
        controller = SimpleNamespace(store=store, run_pending=lambda: calls.append('http'))
        transport = SimpleNamespace(close=lambda: calls.append('close'))
        worker = JobWorker(controller, transport)
        with WorkerLease(self.db):
            with self.assertRaises(WorkerBusy):
                worker.run(Event())
        self.assertNotIn('http', calls)
        stop = Event()
        controller.run_pending = lambda: (calls.append('http'), stop.set())
        worker.run(stop)
        self.assertEqual(calls.count('http'), 1)
        with WorkerLease(self.db):
            pass

    def test_worker_exception_releases_lease(self):
        def fail():
            raise RuntimeError('engine error')
        worker = JobWorker(SimpleNamespace(store=SimpleNamespace(db=self.db), run_pending=fail),
                           SimpleNamespace(close=lambda: None))
        with self.assertRaisesRegex(RuntimeError, 'engine error'):
            worker.run(Event())
        with WorkerLease(self.db):
            pass


if __name__ == '__main__':
    unittest.main()
