"""Session lifecycle tests use a real worker lease and simulated engine/ledger."""
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
import unittest

from studio.local_ai.lease import WorkerLease
from studio.local_ai.session import LocalAISession
from studio.local_ai.transport import JobWorker


class Fixture:
    def __init__(self, db, managed=True):
        self.rows = []
        self.calls = []
        self.started = Event()
        self.release_start = Event()
        self.release_start.set()
        self.fail = False
        self.managed = managed
        self.store = SimpleNamespace(db=db, list_jobs=lambda: list(self.rows), enqueue=self.enqueue,
                                     get=lambda jid: next(row for row in self.rows if row['id'] == jid))
        self.runtime = SimpleNamespace(start=self.start, stop=self.stop,
                                       owns_process=lambda: self.managed and self.started.is_set())
        self.controller = SimpleNamespace(store=self.store, client=SimpleNamespace(available_models=self.models),
                                           events=Queue(), cancel=self.cancel, retry=self.retry,
                                           run_pending=self.tick)
        self.worker = JobWorker(self.controller, SimpleNamespace(close=lambda: None))

    def record(self, name):
        self.calls.append((name, get_ident()))

    def start(self):
        self.record('start')
        if not self.release_start.wait(5) or self.fail:
            raise RuntimeError('preflight failed')
        self.started.set()

    def stop(self):
        self.record('stop')
        self.started.clear()

    def tick(self):
        self.record('tick')

    def models(self):
        self.record('models')
        return ['base.safetensors']

    def enqueue(self, request):
        self.record('enqueue')
        self.rows.append({'id': 'job', 'status': 'queued'})
        return ['job']

    def cancel(self, job):
        self.record('cancel')
        self.rows[0]['status'] = 'cancelled'

    def retry(self, job):
        self.record('retry')
        return 'retry'


class SessionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'jobs.db'

    def wait_state(self, session, expected):
        deadline = monotonic() + 5
        while session.state != expected and monotonic() < deadline:
            sleep(.01)
        self.assertEqual(session.state, expected)

    def make_session(self, fixture):
        session = LocalAISession(fixture.worker, fixture.runtime)
        self.addCleanup(self.cleanup_session, session, fixture)
        return session

    def cleanup_session(self, session, fixture):
        fixture.release_start.set()
        fixture.rows.clear()
        if session.state == 'starting':
            deadline = monotonic() + 5
            while session.state == 'starting' and monotonic() < deadline:
                sleep(.01)
        if session.state == 'ready':
            session.submit('close').result(timeout=5)
        session.join(5)

    def test_commands_are_serial_and_off_calling_thread(self):
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        session.start()
        self.wait_state(session, 'ready')
        self.assertEqual(session.submit('models').result(timeout=5), ['base.safetensors'])
        self.assertEqual(session.submit('enqueue', object()).result(timeout=5), ['job'])
        self.assertEqual(session.submit('jobs').result(timeout=5)[0]['status'], 'queued')
        session.submit('cancel', 'job').result(timeout=5)
        self.assertEqual(session.submit('retry', 'job').result(timeout=5), 'retry')
        session.submit('close').result(timeout=5)
        self.assertTrue(session.join(5))
        self.assertEqual(session.state, 'closed')
        self.assertEqual(fixture.calls[0][0], 'start')
        self.assertEqual(fixture.calls[-1][0], 'stop')
        self.assertEqual(len({tid for _, tid in fixture.calls}), 1)
        self.assertNotEqual(fixture.calls[0][1], get_ident())

    def test_unknown_recheck_runs_on_lease_owned_worker(self):
        fixture = Fixture(self.db)
        fixture.rows.append({'id': 'uncertain', 'status': 'unknown'})
        fixture.controller._active = lambda: fixture.rows[0]
        def reconcile():
            fixture.record('reconcile')
            fixture.rows[0]['status'] = 'completed'
        fixture.controller.reconcile = reconcile
        session = self.make_session(fixture)
        session.start()
        self.wait_state(session, 'ready')
        self.assertEqual(session.submit('recheck_unknown', 'uncertain').result(timeout=5)['status'], 'completed')
        calls = [tid for name, tid in fixture.calls if name == 'reconcile']
        self.assertEqual(len(calls), 1)
        self.assertNotEqual(calls[0], get_ident())
        session.submit('close').result(timeout=5)

    def test_close_refuses_unfinished_work_and_does_not_stop_shared_engine(self):
        fixture = Fixture(self.db, managed=False)
        session = self.make_session(fixture)
        session.start()
        self.wait_state(session, 'ready')
        session.submit('enqueue', object()).result(timeout=5)
        with self.assertRaises(RuntimeError):
            session.submit('close').result(timeout=5)
        self.assertEqual(session.state, 'ready')
        session.submit('cancel', 'job').result(timeout=5)
        session.submit('close').result(timeout=5)
        self.assertTrue(session.join(5))
        self.assertNotIn('stop', [name for name, _ in fixture.calls])

    def test_lease_contention_prevents_engine_start(self):
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        with WorkerLease(self.db):
            session.start()
            self.assertTrue(session.join(5))
            self.assertEqual(session.state, 'failed')
            self.assertIn('WorkerBusy', session.error)
            self.assertEqual(fixture.calls, [])

    def test_failed_runtime_preflight_prevents_dispatch(self):
        fixture = Fixture(self.db)
        fixture.fail = True
        session = self.make_session(fixture)
        session.start()
        self.assertTrue(session.join(5))
        self.assertEqual(session.state, 'failed')
        self.assertEqual([name for name, _ in fixture.calls], ['start'])
        with self.assertRaises(RuntimeError):
            session.submit('enqueue', object())
        with WorkerLease(self.db):
            pass

    def test_start_is_nonblocking_and_commands_require_readiness(self):
        fixture = Fixture(self.db)
        fixture.release_start.clear()
        session = self.make_session(fixture)
        session.start()
        self.assertEqual(session.state, 'starting')
        with self.assertRaises(RuntimeError):
            session.submit('models')
        with self.assertRaises(RuntimeError):
            session.start()
        fixture.release_start.set()
        self.wait_state(session, 'ready')
        with self.assertRaises(ValueError):
            session.submit('interrupt')
        session.submit('close').result(timeout=5)
        self.assertTrue(session.join(5))

    def test_pending_command_after_close_is_not_executed(self):
        fixture = Fixture(self.db)
        entered, release = Event(), Event()
        self.addCleanup(release.set)
        def blocking_models():
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test timeout')
            return []
        fixture.controller.client.available_models = blocking_models
        session = self.make_session(fixture)
        session.start()
        self.wait_state(session, 'ready')
        lookup = session.submit('models')
        try:
            self.assertTrue(entered.wait(5))
            close = session.submit('close')
            late = session.submit('enqueue', object())
        finally:
            release.set()
        self.assertEqual(lookup.result(timeout=5), [])
        close.result(timeout=5)
        with self.assertRaises(RuntimeError):
            late.result(timeout=5)
        self.assertTrue(session.join(5))
        self.assertEqual(fixture.rows, [])
        self.assertNotIn('enqueue', [name for name, _ in fixture.calls])

    def test_model_hash_refuses_shared_and_unfinished_sessions(self):
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        fixture.runtime.config = SimpleNamespace(managed=False)
        with self.assertRaisesRegex(ValueError, 'managed mode'):
            session._execute('verify_model', ('base.safetensors',))
        fixture.runtime.config.managed = True
        fixture.rows.append({'id': 'uncertain', 'status': 'unknown'})
        with self.assertRaisesRegex(RuntimeError, 'unfinished jobs'):
            session._execute('verify_model', ('base.safetensors',))

    def test_selected_model_hash_uses_fresh_inventory(self):
        from unittest.mock import patch
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        fixture.runtime.config = SimpleNamespace(managed=True)
        row = SimpleNamespace(model_id='base.safetensors', status='local_candidate')
        proof = SimpleNamespace(model_id=row.model_id, status='local_file_matched',
                                sha256=ref.sha256, size_bytes=ref.size_bytes)
        with patch('studio.local_ai.models.inventory', return_value=[row]) as inv, \
                patch('studio.local_ai.provenance.verify_official_sdxl', return_value=proof) as verify:
            self.assertIs(session._execute('verify_model', (row.model_id,)), proof)
        inv.assert_called_once_with(fixture.controller.client, fixture.runtime.config)
        verify.assert_called_once_with(row)

    def test_runtime_info_uses_fresh_probe_and_omits_raw_arguments(self):
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        fixture.runtime.config = SimpleNamespace(profile='CPU')
        from unittest.mock import Mock
        fixture.runtime.probe = Mock(return_value={
            'system': {'os': 'nt', 'comfyui_version': '0.3.99',
                       'python_version': '3.12.10 (build info)',
                       'pytorch_version': '2.8.0', 'ram_total': 32, 'ram_free': 16,
                       'argv': ['PRIVATE PATH']},
            'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                         'vram_total': 32, 'vram_free': 16}],
        })
        session._binding = Mock()
        self.assertEqual(session._ARITY['runtime_info'], 0)
        result = session._execute('runtime_info', ())
        self.assertEqual(result['status'], 'runtime_reported_only')
        self.assertNotIn('PRIVATE PATH', repr(result))
        fixture.runtime.probe.assert_called_once_with()
        session._binding.check.assert_called_once_with()

    def test_runtime_info_rejects_missing_configuration(self):
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        with self.assertRaisesRegex(ValueError, 'configuration'):
            session._execute('runtime_info', ())

    def test_verified_enqueue_uses_fresh_managed_proof_and_runtime(self):
        from unittest.mock import Mock, patch
        from studio.local_ai.workflow import GenerationRequest
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        fixture.runtime.config = SimpleNamespace(managed=True, profile='CPU')
        fixture.runtime.probe = Mock(return_value={
            'system': {'os': 'nt', 'comfyui_version': '0.3.99', 'python_version': '3.12.10',
                       'pytorch_version': '2.8.0', 'ram_total': 32, 'ram_free': 16},
            'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                         'vram_total': 32, 'vram_free': 16}],
        })
        req = GenerationRequest(prompt_original='test', prompt_effective='test', negative='',
                                model_id='base.safetensors', width=512, height=512,
                                steps=1, cfg=7, seed=0, count=1)
        row = SimpleNamespace(model_id=req.model_id, status='local_candidate')
        proof = SimpleNamespace(model_id=req.model_id, status='local_file_matched',
                                sha256=ref.sha256, size_bytes=ref.size_bytes)
        fixture.store.enqueue = Mock(return_value=['job'])
        with patch('studio.local_ai.models.inventory', return_value=[row]), \
                patch('studio.local_ai.provenance.verify_official_sdxl', return_value=proof) as verify:
            self.assertEqual(session._execute('enqueue_verified', (req,)), ['job'])
        verify.assert_called_once_with(row)
        fixture.runtime.probe.assert_called_once_with()
        self.assertEqual(fixture.store.enqueue.call_args.kwargs['observation']['model']['sha256'], ref.sha256)
        fixture.store.enqueue.reset_mock()
        fixture.runtime.config.managed = False
        with self.assertRaisesRegex(ValueError, 'managed mode'):
            session._execute('enqueue_verified', (req,))
        fixture.store.enqueue.assert_not_called()

    def test_verified_batch_uses_explicit_atomic_store_and_one_snapshot(self):
        from unittest.mock import Mock, patch
        from studio.local_ai.workflow import GenerationRequest
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
        from test_local_ai_observations import example_observation

        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        request = GenerationRequest('test', 'test', '', ref.filename, count=4, seed=42)
        fixture.store.enqueue_verified_batch = Mock(return_value=['a', 'b', 'c', 'd'])
        fixture.store.enqueue = Mock()
        proof = SimpleNamespace(model_id=ref.filename, status='local_file_matched',
                                sha256=ref.sha256, size_bytes=ref.size_bytes)
        execute = session._execute

        def dispatch(action, args):
            if action == 'verify_model':
                return proof
            if action == 'runtime_info':
                return example_observation()['runtime']
            return execute(action, args)

        with patch.object(session, '_execute', side_effect=dispatch) as calls:
            self.assertEqual(session._execute('enqueue_verified', (request,)), ['a', 'b', 'c', 'd'])
            self.assertEqual(sum(c.args[0] == 'verify_model' for c in calls.call_args_list), 1)
            self.assertEqual(sum(c.args[0] == 'runtime_info' for c in calls.call_args_list), 1)
        fixture.store.enqueue.assert_not_called()
        self.assertEqual(fixture.store.enqueue_verified_batch.call_args.kwargs['observation']['stage'],
                         'before_batch_enqueue')

    def test_observed_retry_rechecks_model_and_runtime_without_fallback(self):
        from unittest.mock import Mock, patch
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
        from studio.local_ai.workflow import GenerationRequest
        from test_local_ai_observations import example_observation

        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        request = GenerationRequest('test', 'test', '', ref.filename, width=512,
                                    height=512, steps=1, cfg=7, seed=43, count=1)
        old = example_observation()
        fixture.rows.append(dict(id='original', status='failed', request=request, observation=old))
        fixture.controller.retry = Mock(return_value='new')
        fresh = example_observation()['runtime']
        fresh['ram_free'] = 256
        proof = SimpleNamespace(model_id=ref.filename, status='local_file_matched',
                                sha256=ref.sha256, size_bytes=ref.size_bytes)
        execute = session._execute

        def dispatch(action, args):
            if action == 'verify_model':
                return proof
            if action == 'runtime_info':
                return fresh
            return execute(action, args)

        with patch.object(session, '_execute', side_effect=dispatch) as calls:
            self.assertEqual(session._execute('retry', ('original',)), 'new')
            self.assertIn(('verify_model', (ref.filename,)), [call.args for call in calls.call_args_list])
        new_observation = fixture.controller.retry.call_args.kwargs['observation']
        self.assertEqual(new_observation['runtime'], fresh)
        self.assertNotEqual(new_observation, old)
        self.assertEqual(fixture.controller.retry.call_args.args, ('original',))
        fixture.controller.retry.reset_mock()
        proof.sha256 = '0' * 64
        with patch.object(session, '_execute', side_effect=dispatch):
            with self.assertRaises(ValueError):
                session._execute('retry', ('original',))
        fixture.controller.retry.assert_not_called()

    def test_job_list_annotates_unowned_listener_without_ledger_mutation(self):
        from unittest.mock import Mock
        fixture = Fixture(self.db)
        session = self.make_session(fixture)
        fixture.rows.append({'id': 'queued', 'status': 'queued'})
        fixture.runtime.config = SimpleNamespace(managed=True)
        fixture.runtime.owns_endpoint = Mock(return_value=False)
        result = session._execute('jobs', ())
        self.assertEqual(result[0]['queue_wait_reason'], 'managed_listener_unconfirmed')
        self.assertEqual(fixture.rows, [{'id': 'queued', 'status': 'queued'}])
        fixture.runtime.owns_endpoint.return_value = True
        self.assertEqual(session._execute('jobs', ()), fixture.rows)
        self.assertEqual(fixture.calls, [])

    def test_unknown_job_blocks_close(self):
        fixture = Fixture(self.db)
        fixture.rows.append({'id': 'uncertain', 'status': 'unknown'})
        session = self.make_session(fixture)
        session.start()
        self.wait_state(session, 'ready')
        with self.assertRaises(RuntimeError):
            session.submit('close').result(timeout=5)
        self.assertTrue(fixture.started.is_set())
        self.assertNotIn('stop', [name for name, _ in fixture.calls])

    def test_explicit_suspension_releases_lease_and_preserves_unknown_and_queue(self):
        for managed in (False, True):
            with self.subTest(managed=managed):
                fixture = Fixture(self.db, managed=managed)
                rows = [dict(id='uncertain', status='unknown'),
                        dict(id='next', status='queued')]
                fixture.rows.extend(rows)
                session = self.make_session(fixture)
                session.start()
                self.wait_state(session, 'ready')
                session.submit('suspend_unknown', 'uncertain').result(timeout=5)
                self.assertTrue(session.join(5))
                self.assertEqual(session.state, 'closed')
                self.assertEqual(fixture.rows, rows)
                self.assertEqual('stop' in [name for name, _ in fixture.calls], managed)
                with WorkerLease(self.db):
                    pass

    def test_suspension_rechecks_stale_selection_and_keeps_session_ready(self):
        from unittest.mock import Mock
        fixture = Fixture(self.db)
        # The real worker polls active rows; a running row must carry both
        # persisted identifiers and the simulated transport must implement poll.
        row = dict(id='uncertain', status='running',
                   prompt_id='00000000-0000-4000-8000-000000000001',
                   client_id='00000000-0000-4000-8000-000000000002')
        fixture.rows.append(row.copy())
        polled = Event()
        fixture.controller.on_message = Mock()
        fixture.worker.transport.poll = Mock(side_effect=lambda *_: polled.set() or True)
        session = self.make_session(fixture)
        session.start()
        self.wait_state(session, 'ready')
        self.assertTrue(polled.wait(5))
        fixture.worker.transport.poll.assert_called_with(row['client_id'], fixture.controller.on_message)
        with self.assertRaisesRegex(RuntimeError, 'Unresolved job changed'):
            session.submit('suspend_unknown', 'uncertain').result(timeout=5)
        self.assertEqual(session.state, 'ready')
        self.assertEqual(fixture.rows, [row])
        self.assertNotIn('stop', [name for name, _ in fixture.calls])


if __name__ == '__main__':
    unittest.main()
