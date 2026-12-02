"""Real Tk widgets with an injected session, no model or engine launch."""
from concurrent.futures import Future
from queue import Queue
from types import SimpleNamespace
import gc
import tkinter as tk
import unittest
import weakref
from unittest.mock import patch

from studio.local_ai.panel import LocalAIPanel


class SessionFixture:
    def __init__(self):
        self.state = 'ready'
        self.error = None
        self.events = Queue()
        self.calls = []
        self.pending = {}

    def submit(self, action, *args):
        self.calls.append((action, args))
        future = Future()
        self.pending[action] = future
        return future

    def join(self, timeout=0):
        return self.state in ('closed', 'failed')


class PanelTests(unittest.TestCase):
    def setUp(self):
        # Collect prior Tk cycles on the Tk owner thread before starting workers.
        gc.collect()
        self.root = tk.Tk()
        self.addCleanup(self._dispose_tk)
        self.root.withdraw()
        self.session = SessionFixture()
        session = self.session
        self.panel = LocalAIPanel(self.root, factory=lambda: session, auto_poll=False)
        self.panel.session = self.session
        self.panel.poll_once()
        self.session.pending['models'].set_result(['base.safetensors'])
        self.session.pending['jobs'].set_result([])
        self.panel.poll_once()

    def _dispose_tk(self):
        try:
            self.root.destroy()
        finally:
            # Destroying Tcl widgets does not break all Python reference cycles.
            # Dispose them on this thread, not in a later worker's GC.
            self.panel = None
            self.root = None
            gc.collect()

    def test_first_use_never_connects_implicitly(self):
        panel = LocalAIPanel(self.root, factory=lambda: self.fail('Implicit launch'), auto_poll=False)
        panel.poll_once()
        self.assertIsNone(panel.session)
        self.assertEqual(str(panel.generate_button['state']), 'disabled')
        self.assertTrue(panel.can_exit())

    def test_explicit_connect_runs_factory_off_tk_thread(self):
        from threading import Event, get_ident
        entered, release = Event(), Event()
        worker_ids = []
        session = self.session
        def factory():
            worker_ids.append(get_ident())
            entered.set()
            release.wait(2)
            return session
        panel = LocalAIPanel(self.root, factory=factory, auto_poll=False)
        panel.connect()
        try:
            self.assertTrue(entered.wait(1))
            self.assertNotEqual(worker_ids, [get_ident()])
            self.assertFalse(panel.can_exit())
            panel.connect()
            self.assertEqual(len(worker_ids), 1)
        finally:
            release.set()
        panel.launch.result(timeout=2)
        panel.poll_once()
        self.assertIs(panel.session, self.session)

    def test_connect_target_does_not_capture_tk_panel(self):
        from inspect import getclosurevars
        self.session.state = 'failed'
        with patch('studio.local_ai.panel.Thread') as thread:
            self.panel.connect()
            target = thread.call_args.kwargs['target']
            self.assertFalse(any(value is self.panel for value in getclosurevars(target).nonlocals.values()))
        self.panel.launch = None

    def test_reconnect_discards_old_pending_commands(self):
        self.session.state = 'failed'
        old = Future()
        self.panel.pending['enqueue'] = old
        self.panel.connect()
        self.panel.launch.result(timeout=2)
        self.panel.poll_once()
        self.assertNotIn('enqueue', self.panel.pending)

    def test_model_selection_and_license_acknowledgment_required(self):
        self.panel.original.insert('1.0', '원문')
        with patch('studio.local_ai.panel.request_from_fields') as build:
            self.panel.generate()
            build.assert_not_called()
        self.assertFalse(any(a == 'enqueue' for a, _ in self.session.calls))

    def test_explicit_model_hash_does_not_approve_license_or_block_tk(self):
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
        self.panel.vars['model_id'].set('base.safetensors')
        self.panel.verify_model()
        self.assertIn(('verify_model', ('base.safetensors',)), self.session.calls)
        self.panel.verify_model()
        self.panel.generate()
        self.panel.disconnect()
        self.assertEqual(sum(a == 'verify_model' for a, _ in self.session.calls), 1)
        self.assertFalse(any(a in ('enqueue', 'close') for a, _ in self.session.calls))
        self.assertEqual(str(self.panel.generate_button['state']), 'disabled')
        self.session.pending['verify_model'].set_result(SimpleNamespace(
            model_id='base.safetensors', status='local_file_matched',
            sha256=ref.sha256, size_bytes=ref.size_bytes))
        self.panel.poll_once()
        self.assertIn('공식 파일 일치', self.panel.model_check.get())
        self.assertFalse(self.panel.confirm_model.get())

    def test_model_hash_result_for_changed_selection_is_not_displayed_as_match(self):
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
        self.panel.vars['model_id'].set('base.safetensors')
        self.panel.verify_model()
        self.panel.vars['model_id'].set('other.safetensors')
        self.panel._model_selected()
        self.session.pending['verify_model'].set_result(SimpleNamespace(
            model_id='base.safetensors', status='local_file_matched',
            sha256=ref.sha256, size_bytes=ref.size_bytes))
        self.panel.poll_once()
        self.assertNotIn('공식 파일 일치', self.panel.model_check.get())

    def test_generation_preserves_prompts_and_submits_once_until_future_done(self):
        self.panel.original.insert('1.0', ' 원문\n')
        self.panel.effective.insert('1.0', 'edited English')
        self.panel.vars['model_id'].set('base.safetensors')
        self.panel.confirm_model.set(True)
        request = object()
        with patch('studio.local_ai.panel.request_from_fields', return_value=request) as build:
            self.panel.generate()
            self.panel.generate()
        fields = build.call_args.args[0]
        self.assertEqual(fields['prompt_original'], ' 원문\n')
        self.assertEqual(fields['prompt_effective'], 'edited English')
        self.assertEqual([x for x in self.session.calls if x[0] == 'enqueue'], [('enqueue', (request,))])
        self.assertFalse(self.session.pending['enqueue'].done())

    def test_explicit_verified_generation_blocks_duplicate_and_close(self):
        self.panel.original.insert('1.0', 'test')
        self.panel.vars['model_id'].set('base.safetensors')
        self.panel.confirm_model.set(True)
        self.panel.generate(verified=True)
        self.panel.generate()
        self.panel.disconnect()
        self.assertEqual(sum(a == 'enqueue_verified' for a, _ in self.session.calls), 1)
        self.assertFalse(any(a in ('enqueue', 'close') for a, _ in self.session.calls))
        self.assertEqual(str(self.panel.generate_button['state']), 'disabled')
        self.session.pending['enqueue_verified'].set_exception(ValueError('bad model'))
        self.panel.poll_once()
        self.assertIn('자동 등록 없음', self.panel.status.get())

    def test_verified_generation_needs_idle_session_and_consent(self):
        self.panel.original.insert('1.0', 'test')
        self.panel.vars['model_id'].set('base.safetensors')
        self.panel.vars['count'].set('4')
        self.panel.generate(verified=True)
        self.assertFalse(any(a == 'enqueue_verified' for a, _ in self.session.calls))
        self.panel.confirm_model.set(True)
        self.panel.jobs['busy'] = {'status': 'queued'}
        self.panel.generate(verified=True)
        self.assertFalse(any(a == 'enqueue_verified' for a, _ in self.session.calls))
        self.assertIn('미완료 작업', self.panel.status.get())
        self.panel.jobs.clear()
        self.panel.generate(verified=True)
        self.panel.generate(verified=True)
        calls = [args for a, args in self.session.calls if a == 'enqueue_verified']
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0].count, 4)

    def test_presets_and_random_start_seed_flow_into_generation_request(self):
        self.panel.original.insert('1.0', 'test')
        self.panel.vars['model_id'].set('base.safetensors')
        self.panel.confirm_model.set(True)
        self.panel.vars['count'].set('4')
        self.panel.generation_options.preset.set('832 × 1216')
        self.panel.generation_options.apply_preset()
        with patch('studio.local_ai.options.randbelow', return_value=123):
            self.panel.generation_options.random_button.invoke()
        self.panel.generate()
        request = next(args[0] for action, args in self.session.calls if action == 'enqueue')
        self.assertEqual((request.width, request.height, request.seed, request.count), (832, 1216, 123, 4))

    def test_queue_and_event_progress_are_job_specific(self):
        job = dict(id='a', status='running', cancel_requested=False, request=SimpleNamespace(seed=7, steps=20))
        self.panel.show_jobs([job, dict(job, id='b', status='completed')])
        self.session.events.put(dict(job_id='foreign', step=20, steps=20))
        self.session.events.put(dict(job_id='a', step=4, steps=20))
        self.panel.poll_once()
        self.assertEqual(self.panel.tree.item('a', 'values')[-1], '4/20')
        self.assertEqual(self.panel.tree.item('b', 'values')[-1], '완료')
        self.assertIn('1/2', self.panel.summary.get())

    def test_selected_batch_summary_uses_persisted_job_store_and_retry_batch(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from studio.local_ai.jobs import JobStore
        from studio.local_ai.workflow import GenerationRequest

        with TemporaryDirectory() as folder:
            db = Path(folder) / 'jobs.db'
            store = JobStore(db)
            request = GenerationRequest(prompt_original='test', prompt_effective='test', negative='',
                                        model_id='base.safetensors', width=512, height=512,
                                        steps=1, cfg=7, seed=11, count=4)
            first, second, third, fourth = store.enqueue(request)
            store.request_cancel(second)
            retry = store.retry(second)
            self.assertEqual(store.claim_next()['id'], first)
            rows = JobStore(db).list_jobs()
            self.panel.show_jobs(rows)
            self.panel.tree.selection_set(first)
            self.panel._selection_changed()
            self.assertIn('완료 0/4 · 대기 2 · 실행 0 · 실패 0 · 취소 1 · 확인 필요 1',
                          self.panel.batch_summary.get())
            self.panel.tree.selection_set(retry)
            self.panel._selection_changed()
            self.assertIn('완료 0/1 · 대기 1', self.panel.batch_summary.get())
            self.assertIn('0/5', self.panel.summary.get())
            self.panel.show_jobs([])
            self.assertEqual(self.panel.batch_summary.get(), '작업 선택 시 배치별 진행률 표시')

    def test_unknown_recheck_selection_and_guidance(self):
        row = dict(id='a', status='unknown', cancel_requested=False,
                   error='Engine connection lost; awaiting reconciliation',
                   request=SimpleNamespace(seed=7, steps=20))
        self.panel.show_jobs([row, dict(row, id='b', status='failed')])
        self.panel.tree.selection_set('a')
        self.panel._selection_changed()
        self.assertIn('연결', self.panel.recovery_status.get())
        self.assertEqual(str(self.panel.recheck_button['state']), 'normal')
        self.panel.recheck_unknown()
        self.panel.recheck_unknown()
        self.assertEqual([x for x in self.session.calls if x[0] == 'recheck_unknown'],
                         [('recheck_unknown', ('a',))])
        self.assertEqual(str(self.panel.recheck_button['state']), 'disabled')
        self.session.pending['recheck_unknown'].set_result(row)
        self.panel.poll_once()
        self.assertFalse(any(a in ('retry', 'enqueue') for a, _ in self.session.calls))
        self.panel.tree.selection_set('b')
        self.panel._selection_changed()
        self.assertEqual(self.panel.recovery_status.get(), '')
        self.assertEqual(str(self.panel.recheck_button['state']), 'disabled')

    def test_queue_wait_snapshot_is_separate_and_clears_on_refresh_or_failure(self):
        row = dict(id='a', status='queued', cancel_requested=False,
                   request=SimpleNamespace(seed=7, steps=20))
        annotated = dict(row, queue_wait_reason='managed_listener_unconfirmed')
        status = self.panel.status.get()
        self.panel.show_jobs([annotated])
        self.assertIn('소유권 미확인', self.panel.queue_status.get())
        self.assertEqual(self.panel.status.get(), status)
        self.assertEqual(self.panel.jobs['a']['status'], 'queued')
        self.panel.show_jobs([row])
        self.assertEqual(self.panel.queue_status.get(), '')
        self.panel.show_jobs([annotated])
        self.panel.send('jobs')
        self.session.pending['jobs'].set_exception(RuntimeError('read error'))
        self.panel.poll_once()
        self.assertIn('조회 실패', self.panel.queue_status.get())
        self.assertNotIn('소유권 미확인', self.panel.queue_status.get())
        self.session.state = 'failed'
        self.panel.poll_once()
        self.assertEqual(self.panel.queue_status.get(), '')
        self.assertFalse(any(a in ('retry', 'enqueue') for a, _ in self.session.calls))

    def test_cancel_and_retry_only_allowed_states(self):
        job = dict(id='a', status='unknown', cancel_requested=False, request=SimpleNamespace(seed=7, steps=20))
        self.panel.show_jobs([job, dict(job, id='b', status='failed')])
        self.panel.tree.selection_set('a')
        self.panel.retry()
        self.assertFalse(any(a == 'retry' for a, _ in self.session.calls))
        self.panel.cancel()
        self.assertIn(('cancel', ('a',)), self.session.calls)
        self.panel.tree.selection_set('b')
        self.panel.retry()
        self.assertIn(('retry', ('b',)), self.session.calls)

    def test_close_waits_for_session_and_refusal_does_not_destroy(self):
        self.assertFalse(self.panel.can_exit())
        self.assertFalse(self.panel.can_exit())
        self.assertEqual(sum(a == 'close' for a, _ in self.session.calls), 1)
        self.session.pending['close'].set_exception(RuntimeError('unfinished'))
        self.panel.poll_once()
        self.assertIn('종료', self.panel.status.get())
        self.assertTrue(self.panel.winfo_exists())
        self.assertFalse(self.panel.can_exit())
        self.session.pending['close'].set_result(None)
        self.session.state = 'closed'
        self.panel.poll_once()
        self.assertTrue(self.panel.can_exit())

    def test_disconnect_offers_wait_or_cancel_without_forced_close(self):
        job = dict(id='a', status='running', cancel_requested=False, request=SimpleNamespace(seed=7, steps=20))
        self.panel.show_jobs([job])
        with patch('studio.local_ai.panel.messagebox.askyesno', return_value=False):
            self.panel.disconnect()
        self.assertFalse(any(a in ('cancel_all', 'close') for a, _ in self.session.calls))
        with patch('studio.local_ai.panel.messagebox.askyesno', return_value=True):
            self.panel.disconnect()
            self.panel.disconnect()
        self.assertEqual(sum(a == 'cancel_all' for a, _ in self.session.calls), 1)
        self.assertFalse(any(a == 'close' for a, _ in self.session.calls))
        self.assertEqual(str(self.panel.generate_button['state']), 'disabled')

    def test_unknown_disconnect_requires_confirmation_and_waits_for_worker(self):
        job = dict(id='u', status='unknown', cancel_requested=True,
                   request=SimpleNamespace(seed=7, steps=20))
        self.panel.show_jobs([job])
        with patch('studio.local_ai.panel.messagebox.askyesno', return_value=False):
            self.panel.disconnect()
        self.assertFalse(any(a in ('suspend_unknown', 'close') for a, _ in self.session.calls))
        with patch('studio.local_ai.panel.messagebox.askyesno', return_value=True):
            self.assertFalse(self.panel.can_exit())
            self.assertFalse(self.panel.can_exit())
        self.assertEqual([x for x in self.session.calls if x[0] == 'suspend_unknown'],
                         [('suspend_unknown', ('u',))])
        self.assertEqual(str(self.panel.generate_button['state']), 'disabled')
        self.session.pending['suspend_unknown'].set_result(None)
        self.session.state = 'closed'
        self.panel.poll_once()
        self.assertTrue(self.panel.can_exit())

    def test_generation_error_does_not_auto_retry(self):
        self.panel.original.insert('1.0', 'test')
        self.panel.vars['model_id'].set('base.safetensors')
        self.panel.confirm_model.set(True)
        with patch('studio.local_ai.panel.request_from_fields', return_value=object()):
            self.panel.generate()
        self.session.pending['enqueue'].set_exception(RuntimeError('uncertain'))
        self.panel.poll_once()
        self.assertEqual(sum(a == 'enqueue' for a, _ in self.session.calls), 1)
        self.assertIn('실패', self.panel.status.get())

    def test_completed_selection_controls_and_stale_preview(self):
        job = dict(id='a', status='completed', cancel_requested=False, request=SimpleNamespace(seed=7, steps=20))
        self.panel.show_jobs([job, dict(job, id='b', status='running')])
        self.panel.tree.selection_set('a')
        self.panel._buttons()
        self.assertEqual(str(self.panel.preview_button['state']), 'normal')
        self.panel.preview()
        self.assertIn(('preview', ('a',)), self.session.calls)
        self.panel.tree.selection_set('b')
        self.session.pending['preview'].set_result(SimpleNamespace(job_id='a'))
        with patch('studio.local_ai.results.show_preview') as show:
            self.panel.poll_once()
            show.assert_not_called()
        self.assertEqual(str(self.panel.export_button['state']), 'disabled')

    def test_export_requires_explicit_destination_and_does_not_retry(self):
        job = dict(id='a', status='completed', cancel_requested=False, request=SimpleNamespace(seed=7, steps=20))
        self.panel.show_jobs([job])
        self.panel.tree.selection_set('a')
        with patch('studio.local_ai.panel.filedialog.asksaveasfilename', return_value=''):
            self.panel.export()
        self.assertFalse(any(a == 'export' for a, _ in self.session.calls))
        with patch('studio.local_ai.panel.filedialog.asksaveasfilename', return_value='chosen.png'):
            self.panel.export()
            self.panel.export()
        self.assertEqual([x for x in self.session.calls if x[0] == 'export'], [('export', ('a', 'chosen.png'))])
        self.session.pending['export'].set_exception(FileExistsError('exists'))
        self.panel.poll_once()
        self.assertIn('실패', self.panel.status.get())
        self.assertEqual(sum(a == 'export' for a, _ in self.session.calls), 1)


class PanelLifecycleTests(unittest.TestCase):
    def test_fixture_releases_tk_objects_without_later_automatic_gc(self):
        enabled = gc.isenabled()
        gc.disable()
        fixture = PanelTests('test_first_use_never_connects_implicitly')
        try:
            fixture.setUp()
            refs = (weakref.ref(fixture.panel), weakref.ref(fixture.root),
                    weakref.ref(fixture.panel.status))
            fixture.doCleanups()
            del fixture
            for ref in refs:
                self.assertIsNone(ref())
        finally:
            gc.collect()
            if enabled:
                gc.enable()


if __name__ == '__main__':
    unittest.main()
