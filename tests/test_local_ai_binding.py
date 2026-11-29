"""Configuration binding is local-only; no real engine/model inference in these tests."""
from pathlib import Path
from queue import Queue
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest

from studio.local_ai.binding import ConfigurationMismatch, SessionBinding
from studio.local_ai.lease import WorkerLease
from studio.local_ai.session import LocalAISession
from studio.local_ai.transport import JobWorker


class BindingTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = self.root / 'jobs.db'
        self.output = self.root / '한글 output'
        self.output.mkdir()
        self.install = self.root / 'runtime'
        self.install.mkdir()
        self.config = SimpleNamespace(root=self.install, output=self.output,
                                      port=8188, profile='CPU', managed=False)
        self.write('CREATE TABLE jobs (id TEXT PRIMARY KEY, status TEXT NOT NULL)')

    def write(self, sql):
        with sqlite3.connect(self.db) as conn:
            conn.execute(sql)
        conn.close()

    def bind(self):
        with WorkerLease(self.db):
            binding = SessionBinding(self.db, self.config)
            binding.bind()
            return binding

    def test_reopen_same_configuration_with_unfinished_job(self):
        self.bind()
        self.write("INSERT INTO jobs VALUES ('job', 'unknown')")
        self.bind().check()

    def test_changed_config_refused_with_existing_jobs(self):
        self.bind()
        self.write("INSERT INTO jobs VALUES ('job', 'queued')")
        for key, changed in [('port', 8189), ('profile', 'GPU'), ('managed', True), ('output', self.root)]:
            original = getattr(self.config, key)
            setattr(self.config, key, changed)
            try:
                with self.subTest(key=key), self.assertRaises(ConfigurationMismatch):
                    self.bind()
            finally:
                setattr(self.config, key, original)
        self.bind().check()

    def test_unbound_existing_jobs_are_not_adopted(self):
        self.write("INSERT INTO jobs VALUES ('old', 'unknown')")
        with self.assertRaises(ConfigurationMismatch):
            self.bind()
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute('SELECT * FROM jobs').fetchall(), [('old', 'unknown')])
        conn.close()

    def test_empty_ledger_can_be_reconfigured(self):
        self.bind()
        self.config.port = 8189
        self.bind().check()
        self.write("INSERT INTO jobs VALUES ('new', 'completed')")
        self.config.port = 8188
        with self.assertRaises(ConfigurationMismatch):
            self.bind()

    def test_output_replaced_at_same_path_blocks_current_and_reopened_session(self):
        binding = self.bind()
        self.write("INSERT INTO jobs VALUES ('job', 'queued')")
        self.output.rename(self.root / 'original')
        self.output.mkdir()
        with self.assertRaises(ConfigurationMismatch):
            binding.check()
        with self.assertRaises(ConfigurationMismatch):
            self.bind()

    def test_missing_output_is_never_recreated(self):
        binding = self.bind()
        self.output.rmdir()
        with self.assertRaises(ConfigurationMismatch):
            binding.check()
        self.assertFalse(self.output.exists())

    def test_missing_ledger_is_never_recreated(self):
        self.db.unlink()
        with self.assertRaises((OSError, sqlite3.Error, ConfigurationMismatch)):
            self.bind()
        self.assertFalse(self.db.exists())

    def test_session_refuses_mismatch_before_runtime_start_or_tick(self):
        self.bind()
        self.write("INSERT INTO jobs VALUES ('job', 'unknown')")
        self.config.port = 8189
        started, dispatched = Event(), Event()
        store = SimpleNamespace(db=self.db, list_jobs=lambda: [])
        runtime = SimpleNamespace(config=self.config, start=started.set)
        controller = SimpleNamespace(store=store, events=Queue(), run_pending=dispatched.set)
        worker = JobWorker(controller, SimpleNamespace(close=lambda: None))
        session = LocalAISession(worker, runtime)
        session.start()
        self.assertTrue(session.join(5))
        self.assertEqual(session.state, 'failed')
        self.assertEqual(session.error, 'ConfigurationMismatch')
        self.assertFalse(started.is_set())
        self.assertFalse(dispatched.is_set())

    def test_output_replacement_during_start_prevents_first_tick(self):
        started, dispatched = Event(), Event()
        def start():
            self.output.rename(self.root / 'original')
            self.output.mkdir()
            started.set()
        store = SimpleNamespace(db=self.db, list_jobs=lambda: [])
        runtime = SimpleNamespace(config=self.config, start=start)
        controller = SimpleNamespace(store=store, events=Queue(), run_pending=dispatched.set)
        worker = JobWorker(controller, SimpleNamespace(close=lambda: None))
        session = LocalAISession(worker, runtime)
        session.start()
        self.assertTrue(session.join(5))
        self.assertTrue(started.is_set())
        self.assertFalse(dispatched.is_set())
        self.assertEqual(session.error, 'ConfigurationMismatch')

    def test_checkpoint_folder_identity_is_bound_and_cannot_be_switched(self):
        self.config.managed = True
        models = self.root / 'models'
        models.mkdir()
        self.config.checkpoint_root = models
        binding = self.bind()
        self.write("INSERT INTO jobs VALUES ('job', 'queued')")
        self.bind().check()
        models.rename(self.root / 'old-models')
        models.mkdir()
        with self.assertRaises(ConfigurationMismatch):
            binding.check()
        with self.assertRaises(ConfigurationMismatch):
            self.bind()

    def test_legacy_binding_without_optional_model_folder_is_unchanged(self):
        self.bind()
        self.write("INSERT INTO jobs VALUES ('job', 'queued')")
        self.config.checkpoint_root = None
        self.bind().check()

    def test_checkpoint_replacement_between_commands_prevents_enqueue(self):
        self.config.managed = True
        models = self.root / 'models'
        models.mkdir()
        self.config.checkpoint_root = models
        first_tick, lookup_entered, release_lookup = Event(), Event(), Event()

        def lookup():
            lookup_entered.set()
            if not release_lookup.wait(5):
                raise RuntimeError('Test timed out')
            models.rename(self.root / 'original-models')
            models.mkdir()
            return ['base.safetensors']

        def enqueue(_request):
            self.write("INSERT INTO jobs VALUES ('unexpected', 'queued')")
            return ['unexpected']

        store = SimpleNamespace(db=self.db, list_jobs=lambda: [], enqueue=enqueue)
        runtime = SimpleNamespace(config=self.config, start=lambda: None,
                                  owns_process=lambda: False)
        controller = SimpleNamespace(store=store, events=Queue(), run_pending=first_tick.set,
                                     client=SimpleNamespace(available_models=lookup))
        worker = JobWorker(controller, SimpleNamespace(close=lambda: None))
        session = LocalAISession(worker, runtime)
        session.start()
        try:
            self.assertTrue(first_tick.wait(5))
            refresh = session.submit('models')
            self.assertTrue(lookup_entered.wait(5))
            late = session.submit('enqueue', object())
        finally:
            release_lookup.set()
        self.assertEqual(refresh.result(timeout=5), ['base.safetensors'])
        self.assertTrue(session.join(5))
        self.assertEqual(session.error, 'ConfigurationMismatch')
        with self.assertRaises(RuntimeError):
            late.result(timeout=5)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute('SELECT * FROM jobs').fetchall(), [])
        conn.close()


if __name__ == '__main__':
    unittest.main()
