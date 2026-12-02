import json
from pathlib import Path
import tempfile
import unittest
import uuid

from studio.local_ai.client import SubmissionUnknown, EngineError
from studio.local_ai.jobs import JobStore
from studio.local_ai.controller import JobController
from studio.local_ai.workflow import GenerationRequest, build_workflow
from studio.local_ai.events import parse_progress


class Engine:
    def __init__(self):
        self.posts = []
        self.pending = []
        self.running = []
        self.finished = {}
        self.deletes = []
        self.lose_response = False
        self.offline = False
        self.reject = False

    def submit(self, workflow, client_id):
        self.posts.append(workflow)
        if self.reject:
            raise EngineError('rejected')
        prompt = str(uuid.uuid4())
        self.pending.append([0, prompt, workflow, {'client_id': client_id}, ['7']])
        if self.lose_response:
            raise SubmissionUnknown('response lost')
        return prompt

    def queue(self):
        if self.offline:
            raise EngineError('offline')
        return {'queue_pending': list(self.pending), 'queue_running': list(self.running)}

    def history(self, prompt_id):
        return {prompt_id: self.finished[prompt_id]} if prompt_id in self.finished else {}

    def history_recent(self):
        return dict(self.finished)

    def delete_pending(self, prompt_id):
        self.deletes.append(prompt_id)
        self.pending = [p for p in self.pending if p[1] != prompt_id]

    def fetch_image(self, ref):
        return b'fixture-only image bytes'

    def finish(self, *, foreign_output=False, failed=False):
        entry = self.running.pop(0) if self.running else self.pending.pop(0)
        prefix = entry[2]['7']['inputs']['filename_prefix']
        folder = prefix.rsplit('/', 1)[0] if not foreign_output else 'nearnights/' + uuid.uuid4().hex
        self.finished[entry[1]] = {'prompt': entry, 'status': {'status_str': 'error' if failed else 'success', 'completed': not failed}, 'outputs': {'7': {'images': [{'filename': 'image_00001_.png', 'subfolder': folder, 'type': 'output'}]}}}


class OutputFixture:
    def __init__(self):
        self.saved = []

    def save(self, job_id, png, metadata):
        self.saved.append((job_id, png, metadata))
        return Path(job_id) / 'image.png'


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'jobs.db'
        self.store = JobStore(self.db)
        self.engine = Engine()
        self.output = OutputFixture()
        self.ctrl = JobController(self.engine, self.store, None, self.output)
        self.request = GenerationRequest('원문', 'chip', '', 'base.safetensors', 512, 512, 1, 7, 10, 4)

    def test_four_serial_jobs_never_overlap(self):
        ids = self.store.enqueue(self.request)
        for index, job in enumerate(ids):
            self.ctrl.run_pending()
            self.ctrl.run_pending()
            self.assertEqual(len(self.engine.posts), index + 1)
            self.assertEqual(len(self.engine.pending), 1)
            self.engine.running.append(self.engine.pending.pop())
            self.ctrl.reconcile()
            self.assertEqual(self.store.get(job)['status'], 'running')
            self.engine.finish()
            self.ctrl.reconcile()
            self.assertEqual(self.store.get(job)['status'], 'completed')
        self.assertEqual([x['5']['inputs']['seed'] for x in self.engine.posts], [10, 11, 12, 13])
        self.assertEqual([x[0] for x in self.output.saved], ids)
        self.assertEqual(self.output.saved[0][2]['request']['prompt_original'], '원문')

    def test_lost_response_reconciles_after_restart_without_duplicate(self):
        job = self.store.enqueue(self.request)[0]
        self.engine.lose_response = True
        self.ctrl.run_pending()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.engine.finish()
        reopened = JobController(self.engine, JobStore(self.db), None, self.output)
        reopened.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'completed')
        self.assertEqual(len(self.engine.posts), 1)

    def test_foreign_identity_not_adopted_or_deleted(self):
        job = self.store.enqueue(self.request)[0]
        self.engine.lose_response = True
        self.ctrl.run_pending()
        self.engine.pending[0][3]['client_id'] = str(uuid.uuid4())
        self.ctrl.cancel(job)
        self.ctrl.run_pending()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.assertEqual(self.engine.deletes, [])
        self.assertEqual(len(self.engine.posts), 1)

    def test_shared_running_cancel_waits_for_terminal_without_interrupt(self):
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        self.engine.running.append(self.engine.pending.pop())
        self.ctrl.cancel(job)
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'running')
        self.assertEqual(self.engine.deletes, [])
        self.engine.finish()
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'cancelled')
        self.assertEqual(self.output.saved, [])

    def test_managed_running_cancel_ack_requires_terminal_history(self):
        from unittest.mock import Mock
        runtime = Mock(can_cancel_running=Mock(return_value=True))
        self.engine.port = 8188
        self.engine.cancel_managed = Mock(return_value=True)
        self.ctrl.runtime = runtime
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        pid = self.store.get(job)['prompt_id']
        self.engine.running.append(self.engine.pending.pop())
        self.ctrl.cancel(job)
        self.ctrl.reconcile()
        self.ctrl.reconcile()
        self.engine.cancel_managed.assert_called_once_with(pid)
        self.assertEqual(self.store.get(job)['status'], 'running')
        self.assertEqual(len(self.engine.posts), 1)
        self.engine.finish(failed=True)
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'cancelled')
        self.assertEqual(self.output.saved, [])

    def test_managed_cancel_lost_ack_keeps_unknown_and_no_second_request(self):
        from unittest.mock import Mock
        self.ctrl.runtime = Mock(can_cancel_running=Mock(return_value=True))
        self.engine.port = 8188
        self.engine.cancel_managed = Mock(side_effect=EngineError('lost ACK'))
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        self.engine.running.append(self.engine.pending.pop())
        self.ctrl.cancel(job)
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.ctrl.reconcile()
        self.engine.cancel_managed.assert_called_once()
        self.assertEqual(len(self.engine.posts), 1)
        self.engine.finish(failed=True)
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'cancelled')

    def test_pending_delete_is_prompt_specific_but_absence_not_proof(self):
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        prompt = self.store.get(job)['prompt_id']
        foreign = [1, str(uuid.uuid4()), {}, {'client_id': 'foreign'}, ['7']]
        self.engine.pending.append(foreign)
        self.ctrl.cancel(job)
        self.ctrl.reconcile()
        self.ctrl.reconcile()
        self.assertEqual(self.engine.deletes, [prompt])
        self.assertEqual(self.engine.pending, [foreign])
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        with self.assertRaises(ValueError):
            self.ctrl.retry(job)

    def test_explicit_managed_retirement_preserves_job_and_resumes_next(self):
        from unittest.mock import Mock
        runtime = Mock()
        runtime.config.managed = True
        runtime.owns_endpoint.return_value = True
        runtime.owns_process.return_value = False
        ids = self.store.enqueue(self.request)
        self.ctrl.runtime = runtime
        self.ctrl.run_pending()
        self.engine.pending.clear()
        self.ctrl.reconcile()
        prior = self.store.get(ids[0])
        self.assertEqual(prior['status'], 'unknown')
        self.ctrl.retire_unknown(ids[0], Mock())
        runtime.stop.assert_called_once_with()
        runtime.start.assert_called_once_with()
        reopened = JobStore(self.db)
        row = reopened.get(ids[0])
        self.assertEqual(row['status'], 'retired_unknown')
        self.assertEqual(row['prompt_id'], prior['prompt_id'])
        self.assertEqual(row['request'], prior['request'])
        self.assertEqual(row['error'], prior['error'])
        for mutate in (reopened.retry, reopened.request_cancel, reopened.confirm_cancelled):
            with self.assertRaises(ValueError):
                mutate(ids[0])
        self.assertEqual(len(self.engine.posts), 1)
        self.ctrl.run_pending()
        self.assertEqual(len(self.engine.posts), 2)
        self.assertEqual(self.engine.posts[-1]['5']['inputs']['seed'], 11)
        self.assertEqual(reopened.get(ids[0]), row)

    def test_retired_unknown_excluded_from_cancel_all(self):
        ids = self.store.enqueue(self.request)
        self.ctrl.run_pending()
        self.store.mark_unknown(ids[0], 'uncertain')
        self.store.retire_unknown(ids[0])
        prior = self.store.get(ids[0])
        self.assertEqual(self.store.request_cancel_all(), 3)
        self.assertEqual(self.store.get(ids[0]), prior)
        self.assertTrue(all(self.store.get(job)['status'] == 'cancelled' for job in ids[1:]))

    def test_manual_unknown_recheck_recovers_existing_job_without_post(self):
        from studio.local_ai.unknown_recovery import recheck_unknown
        job = self.store.enqueue(self.request)[0]
        self.engine.lose_response = True
        self.ctrl.run_pending()
        self.engine.offline = True
        self.assertEqual(recheck_unknown(self.ctrl, job)['status'], 'unknown')
        self.assertEqual(len(self.engine.posts), 1)
        self.engine.offline = False
        self.engine.finish()
        self.assertEqual(recheck_unknown(self.ctrl, job)['status'], 'completed')
        self.assertEqual(len(self.engine.posts), 1)
        with self.assertRaises(ValueError):
            recheck_unknown(self.ctrl, job)

    def test_lost_connection_keeps_known_prompt_and_recovers(self):
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        prompt = self.store.get(job)['prompt_id']
        self.engine.offline = True
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.assertEqual(self.store.get(job)['prompt_id'], prompt)
        self.engine.offline = False
        self.engine.finish()
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'completed')
        self.assertEqual(len(self.engine.posts), 1)

    def test_output_namespace_and_definite_rejection(self):
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        self.engine.finish(foreign_output=True)
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'failed')
        self.assertEqual(self.output.saved, [])
        retry = self.ctrl.retry(job)
        self.assertNotEqual(job, retry)
        self.assertEqual(self.store.get(retry)['request'], self.store.get(job)['request'])
        self.engine.reject = True
        self.ctrl.run_pending()
        self.assertEqual(self.store.list_jobs()[1]['status'], 'failed')

    def test_real_output_store_recovers_after_transient_write_failure(self):
        from io import BytesIO
        from unittest.mock import patch
        from PIL import Image
        from studio.local_ai.outputs import OutputStore
        from studio.local_ai.gallery import gallery_entries

        folder = Path(self.temp.name) / '한글 image output'
        folder.mkdir()
        output = OutputStore(folder)
        controller = JobController(self.engine, self.store, None, output)
        image = BytesIO()
        Image.new('RGB', (512, 512), 'blue').save(image, format='PNG')
        png = image.getvalue()
        job = self.store.enqueue(self.request)[0]
        controller.run_pending()
        self.engine.finish()
        with patch.object(self.engine, 'fetch_image', return_value=png), patch.object(output, 'save', side_effect=OSError('storage disconnected')):
            controller.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.assertEqual(list(folder.iterdir()), [])
        self.assertEqual(len(self.engine.posts), 1)
        reopened = JobController(self.engine, JobStore(self.db), None, OutputStore(folder))
        with patch.object(self.engine, 'fetch_image', return_value=png):
            reopened.reconcile()
        row = self.store.get(job)
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(len(self.engine.posts), 1)
        path = Path(row['output_path'])
        self.assertEqual(path.read_bytes(), png)
        manifest, decoded = output.read(path)
        self.assertEqual(decoded.size, (512, 512))
        self.assertEqual(manifest['request']['model_id'], self.request.model_id)
        self.assertEqual(manifest['request']['seed'], 10)
        self.assertEqual(gallery_entries(self.store, output)[0].image, path)

    def test_real_output_store_rejects_corrupt_engine_image(self):
        from unittest.mock import patch
        from studio.local_ai.outputs import OutputStore
        from studio.local_ai.gallery import gallery_entries

        folder = Path(self.temp.name) / 'output'
        folder.mkdir()
        output = OutputStore(folder)
        controller = JobController(self.engine, self.store, None, output)
        job = self.store.enqueue(self.request)[0]
        controller.run_pending()
        self.engine.finish()
        with patch.object(self.engine, 'fetch_image', return_value=b'not a PNG'):
            controller.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'failed')
        self.assertEqual(gallery_entries(self.store, output), [])
        self.assertEqual(list(folder.iterdir()), [])

    def test_conflicting_prompt_identity_blocks_delete_and_dispatch(self):
        from copy import deepcopy
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        conflicting = deepcopy(self.engine.pending[0])
        conflicting[3]['client_id'] = str(uuid.uuid4())
        self.engine.pending.append(conflicting)
        self.ctrl.cancel(job)
        self.ctrl.reconcile()
        self.ctrl.run_pending()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.assertEqual(self.engine.deletes, [])
        self.assertEqual(len(self.engine.posts), 1)
        self.assertEqual(self.output.saved, [])

    def test_conflicting_queue_history_identity_blocks_completion(self):
        from copy import deepcopy
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        foreign = deepcopy(self.engine.pending[0])
        foreign[3]['client_id'] = str(uuid.uuid4())
        self.engine.finish()
        self.engine.pending.append(foreign)
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.assertEqual(self.output.saved, [])
        self.engine.pending.clear()
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'completed')
        self.assertEqual(len(self.engine.posts), 1)
        self.assertEqual(len(self.output.saved), 1)

    def test_matching_queue_history_overlap_recovers_without_repost(self):
        from copy import deepcopy
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        previous = deepcopy(self.engine.pending[0])
        self.engine.finish()
        self.engine.running.append(previous)
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'completed')
        self.assertEqual(len(self.engine.posts), 1)
        self.assertEqual(len(self.output.saved), 1)

    def test_prompt_binding_conflict_preserves_old_job_and_blocks_new_dispatch(self):
        from unittest.mock import patch
        first, second, third, _ = self.store.enqueue(self.request)
        self.ctrl.run_pending()
        pid = self.store.get(first)['prompt_id']
        self.engine.finish()
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(first)['status'], 'completed')
        # An inconsistent engine response reuses an already-bound prompt ID.
        with patch.object(self.engine, 'submit', return_value=pid) as submit:
            self.ctrl.run_pending()
            self.assertEqual(self.store.get(second)['status'], 'unknown')
            row = self.store.get(second)
            self.assertIsNone(row['prompt_id'])
            self.assertIn('binding conflict', row['error'])
            self.engine.finished.clear()
            workflow = build_workflow(row['request'], second, row['request'].seed)
            self.engine.pending.append([0, pid, workflow, {'client_id': row['client_id']}, ['7']])
            self.ctrl.cancel(second)
            self.ctrl.run_pending()
            self.assertEqual(self.store.get(second)['status'], 'unknown')
            self.assertEqual(self.store.get(third)['status'], 'queued')
            self.assertEqual(self.engine.deletes, [])
            self.assertEqual(len(self.output.saved), 1)
            submit.assert_called_once()
        # Simulate corrected unique terminal engine evidence, not a forced reset.
        self.engine.pending[0][1] = str(uuid.uuid4())
        self.engine.finish()
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(second)['status'], 'cancelled')
        self.assertEqual(self.store.get(first)['status'], 'completed')
        self.assertEqual(self.store.get(first)['prompt_id'], pid)
        self.assertEqual(len(self.output.saved), 1)
        self.assertEqual(self.engine.deletes, [])

    def test_duplicate_or_deep_progress_json_is_ignored(self):
        pid = str(uuid.uuid4())
        raw = '{"type":"progress","data":{"prompt_id":"'+pid+'","node":"5","value":1,"value":4,"max":20}}'
        self.assertIsNone(parse_progress(raw, pid))
        self.assertIsNone(parse_progress('{"data":'+'['*10000+'0'+']'*10000+'}', pid))

    def test_progress_events_filter_prompt_and_validate_counts(self):
        pid = str(uuid.uuid4())
        data = {'type': 'progress', 'data': {'prompt_id': pid, 'node': '5', 'value': 4, 'max': 20}}
        self.assertEqual(parse_progress(json.dumps(data), pid), (4, 20))
        self.assertIsNone(parse_progress(json.dumps(data), str(uuid.uuid4())))
        data['data']['value'] = 21
        self.assertIsNone(parse_progress(json.dumps(data), pid))
        self.assertIsNone(parse_progress('bad json', pid))
        self.assertIsNone(parse_progress(b'preview bytes', pid))



    def test_unidentifiable_queue_row_blocks_cancellation_until_corrected(self):
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        pid = self.store.get(job)['prompt_id']
        self.engine.pending.append([0, None])
        self.ctrl.cancel(job)
        self.ctrl.reconcile()
        self.ctrl.run_pending()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.assertEqual(self.engine.deletes, [])
        self.assertEqual(len(self.engine.posts), 1)
        self.engine.pending.pop()
        self.ctrl.reconcile()
        self.assertEqual(self.engine.deletes, [pid])

    def test_unidentifiable_queue_row_blocks_history_until_corrected(self):
        job = self.store.enqueue(self.request)[0]
        self.ctrl.run_pending()
        self.engine.finish()
        self.engine.running.append({})
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'unknown')
        self.assertEqual(self.output.saved, [])
        self.engine.running.clear()
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(job)['status'], 'completed')
        self.assertEqual(len(self.engine.posts), 1)
        self.assertEqual(len(self.output.saved), 1)

    def test_memory_failure_stops_only_same_batch_and_preserves_completed_output(self):
        from dataclasses import replace
        from studio.local_ai.execution_failure import OOM, HALTED
        ids = self.store.enqueue(self.request)
        other = self.store.enqueue(replace(self.request, count=1))[0]
        self.ctrl.run_pending()
        self.engine.finish()
        self.ctrl.reconcile()
        self.ctrl.run_pending()
        pid = self.store.get(ids[1])['prompt_id']
        self.engine.finish(failed=True)
        self.engine.finished[pid]['status']['messages'] = [
            ['execution_error', {'prompt_id': pid, 'exception_type': 'torch.OutOfMemoryError',
                                 'exception_message': 'private engine message'}]]
        self.ctrl.reconcile()
        reopened = JobStore(self.db)
        self.assertEqual(reopened.get(ids[0])['status'], 'completed')
        self.assertEqual(reopened.get(ids[1])['error'], OOM)
        self.assertEqual(reopened.get(ids[1])['status'], 'failed')
        for jid in ids[2:]:
            self.assertEqual(reopened.get(jid)['status'], 'cancelled')
            self.assertEqual(reopened.get(jid)['error'], HALTED)
        self.assertEqual(reopened.get(other)['status'], 'queued')
        self.assertEqual(len(self.engine.posts), 2)
        self.assertEqual(len(self.output.saved), 1)
        self.ctrl.run_pending()
        self.assertEqual(self.store.get(other)['status'], 'submitted')
        self.assertEqual(len(self.engine.posts), 3)

    def test_foreign_memory_error_does_not_halt_batch(self):
        from studio.local_ai.execution_failure import GENERIC
        ids = self.store.enqueue(self.request)
        self.ctrl.run_pending()
        pid = self.store.get(ids[0])['prompt_id']
        self.engine.finish(failed=True)
        self.engine.finished[pid]['status']['messages'] = [
            ['execution_error', {'prompt_id': str(uuid.uuid4()), 'exception_type': 'torch.OutOfMemoryError'}]]
        self.ctrl.reconcile()
        self.assertEqual(self.store.get(ids[0])['error'], GENERIC)
        self.assertEqual(self.store.get(ids[1])['status'], 'queued')

if __name__ == '__main__':
    unittest.main()
