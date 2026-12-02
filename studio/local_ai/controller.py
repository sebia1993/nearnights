"""Drive one durable job per tick; reconcile engine evidence before any retry."""
from dataclasses import asdict
from queue import Queue
from threading import RLock

from .client import EngineError, SubmissionUnknown, prompt_uuid
from .events import parse_progress
from .execution_failure import execution_failure_reason
from .jobs import ACTIVE
from .reconciliation import collect_matches
from .managed_cancel import request_running_cancel
from .workflow import build_workflow, validate_workflow


def matching_prompt(entry, job):
    try:
        if not isinstance(entry, (list, tuple)) or len(entry) < 4:
            return None
        pid = prompt_uuid(entry[1])
        if job['prompt_id'] not in (None, pid):
            return None
        if entry[3]['client_id'] != job['client_id']:
            return None
        req = job['request']
        if entry[2] != build_workflow(req, job['id'], req.seed):
            return None
        # Python equality conflates booleans, integers and floats. The same
        # allowlisted graph contract used for submission must also hold here.
        validate_workflow(entry[2])
        return pid
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        return None


class JobController:
    def __init__(self, client, store, runtime, output_store):
        self.client = client
        self.store = store
        self.runtime = runtime
        self.output_store = output_store
        self.events = Queue(maxsize=512)
        self._lock = RLock()
        self._delete_requested = set()
        self._interrupt_requested = set()

    def _emit(self, job_id, **extra):
        from queue import Full, Empty
        job = self.store.get(job_id)
        event = {'job_id': job_id, 'status': job['status'], 'cancel_requested': job['cancel_requested'], **extra}
        try:
            self.events.put_nowait(event)
        except Full:
            try:
                self.events.get_nowait()
            except Empty:
                pass
            try:
                self.events.put_nowait(event)
            except Full:
                pass

    def _active(self):
        return next((j for j in self.store.list_jobs() if j['status'] in ACTIVE), None)

    def run_pending(self):
        """One non-UI-thread tick. Schedule additional ticks until queue drains."""
        with self._lock:
            if self._active() is not None:
                self.reconcile()
                return
            # Preserve queued work while the managed engine has no proven listener.
            if (getattr(getattr(self.runtime, 'config', None), 'managed', False) is True
                    and not self.runtime.owns_endpoint()):
                return
            job = self.store.claim_next()
            if job is None:
                return
            jid = job['id']
            if self.store.get(jid)['cancel_requested']:
                self.store.confirm_cancelled(jid)
            else:
                try:
                    req = job['request']
                    pid = self.client.submit(build_workflow(req, jid, req.seed), job['client_id'])
                except SubmissionUnknown:
                    self.store.mark_unknown(jid, 'Submission uncertain; reconcile before retry')
                except EngineError:
                    self.store.mark_failed(jid, 'Engine rejected request or preflight failed')
                else:
                    self._bind_or_hold(jid, pid)
            self._emit(jid)

    def _bind_or_hold(self, job_id, prompt_id):
        try:
            self.store.bind_prompt(job_id, prompt_id)
        except ValueError:
            # A conflicting identifier is not a definite rejection. Keep the
            # durable dispatch intent, do not adopt or retry another job.
            self.store.mark_unknown(job_id, 'Prompt binding conflict; reconcile before retry')
            return False
        return True

    def cancel(self, job_id):
        self.store.request_cancel(job_id)
        self._emit(job_id)

    def retire_unknown(self, job_id, check_binding):
        """Explicit operator recovery: preserve uncertain outcome; no same-job retry."""
        from .unknown_retirement import restart_for_recovery
        with self._lock:
            job = self._active()
            if job is None or job['id'] != job_id or job['status'] != 'unknown':
                raise ValueError('Select the current unknown job for recovery')

            def matches(queue):
                history = (self.client.history(job['prompt_id']) if job['prompt_id']
                           else self.client.history_recent())
                return collect_matches(queue, history, job, matching_prompt)

            restart_for_recovery(self.runtime, self.client, matches, check_binding)
            self.store.retire_unknown(job_id)
            self._emit(job_id)
            return self.store.get(job_id)

    def retry(self, job_id, *, observation=None):
        new_id = (self.store.retry(job_id) if observation is None
                  else self.store.retry(job_id, observation=observation))
        self._emit(new_id)
        return new_id

    def on_message(self, message):
        job = self._active()
        if not job or not job['prompt_id'] or job['status'] not in ('submitted', 'running'):
            return
        progress = parse_progress(message, job['prompt_id'])
        if progress and progress[1] == job['request'].steps:
            self._emit(job['id'], step=progress[0], steps=progress[1])

    def reconcile(self):
        with self._lock:
            job = self._active()
            if job is None:
                return
            jid = job['id']
            try:
                queue = self.client.queue()
                history = (self.client.history(job['prompt_id']) if job['prompt_id']
                           else self.client.history_recent())
            except EngineError:
                self.store.mark_unknown(jid, 'Engine connection lost; awaiting reconciliation')
                self._emit(jid)
                return
            found = collect_matches(queue, history, job, matching_prompt)
            if found is None or len(found) != 1:
                self.store.mark_unknown(jid, 'No unique matching engine record; do not resubmit')
                self._emit(jid)
                return
            pid, (state, record) = next(iter(found.items()))
            if job['status'] == 'unknown' and not self._bind_or_hold(jid, pid):
                self._emit(jid)
                return
            job = self.store.get(jid)
            if state == 'running':
                self.store.mark_running(jid)
                if job['cancel_requested']:
                    try:
                        request_running_cancel(self.runtime, self.client, pid, self._interrupt_requested)
                    except EngineError:
                        self.store.mark_unknown(jid, 'Managed cancellation outcome uncertain; reconcile history')
                # An ACK or no-op never proves terminal cancellation. No global interrupt.
            elif state == 'pending':
                if job['cancel_requested'] and pid not in self._delete_requested:
                    self._delete_requested.add(pid)
                    try:
                        self.client.delete_pending(pid)
                    except EngineError:
                        self.store.mark_unknown(jid, 'Queue deletion outcome uncertain')
            else:
                self._finish(job, record)
                if self.store.get(jid)['status'] not in ACTIVE:
                    self._delete_requested.discard(pid)
                    self._interrupt_requested.discard(pid)
            self._emit(jid)

    def _finish(self, job, record):
        jid = job['id']
        status = record.get('status')
        if not isinstance(status, dict):
            self.store.mark_unknown(jid, 'Missing terminal engine evidence')
            return
        success = status.get('status_str') == 'success' and status.get('completed') is True
        failed = status.get('status_str') == 'error' and status.get('completed') is False
        if not success and not failed:
            self.store.mark_unknown(jid, 'Missing terminal engine evidence')
            return
        if failed:
            self.store.mark_execution_failed(jid, execution_failure_reason(status, job['prompt_id']))
            return
        if self.store.get(jid)['cancel_requested']:
            self.store.confirm_cancelled(jid)
            return
        try:
            images = record['outputs']['7']['images']
            if not isinstance(images, list) or len(images) != 1:
                raise ValueError('Expected one image')
            ref = images[0]
            if ref['subfolder'].replace('\\', '/') != 'nearnights/' + jid or ref['type'] != 'output':
                raise ValueError('Wrong output namespace')
            png = self.client.fetch_image(ref)
            metadata = {'job_id': jid, 'batch_id': job['batch_id'], 'prompt_id': job['prompt_id'],
                        'request': asdict(job['request']), 'created_at': job['created_at']}
            if 'observation' in job:
                metadata['observation'] = job['observation']
            path = self.output_store.save(jid, png, metadata)
        except (KeyError, TypeError, ValueError, AttributeError):
            self.store.mark_failed(jid, 'Invalid or unexpected image output')
            return
        except (OSError, EngineError):
            self.store.mark_unknown(jid, 'Output retrieval or storage failed; recover without regeneration')
            return
        try:
            self.store.mark_completed(jid, str(path))
        except ValueError:
            if self.store.get(jid)['cancel_requested']:
                self.store.confirm_cancelled(jid)
            else:
                raise
