"""Thread-safe command facade for a lease-owned Local AI session (no Tk access)."""
from concurrent.futures import Future
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread

from .binding import SessionBinding


class LocalAISession:
    """One session per explicit engine connection; callers poll futures on the UI thread.

    Construction does not connect, launch or dispatch. All runtime and ledger
    mutations occur on the worker thread under the ledger lease. The caller must
    keep the session alive until close has completed; there is no forced stop.
    """

    _ARITY = {'models': 0, 'runtime_info': 0, 'verify_model': 1, 'jobs': 0, 'enqueue': 1, 'enqueue_verified': 1, 'cancel': 1, 'cancel_all': 0, 'recheck_unknown': 1, 'retire_unknown': 1, 'retry': 1, 'preview': 1, 'export': 2, 'suspend_unknown': 1, 'close': 0}
    _TERMINAL = frozenset(('completed', 'failed', 'cancelled', 'retired_unknown'))

    def __init__(self, worker, runtime):
        self._worker = worker
        self._runtime = runtime
        self._binding = None
        self._controller = worker.controller
        self._lock = Lock()
        self._stop = Event()
        self._commands = Queue(maxsize=32)
        self._thread = None
        self._state = 'new'
        self._error = None

    @property
    def state(self):
        with self._lock:
            return self._state

    @property
    def error(self):
        with self._lock:
            return self._error

    @property
    def events(self):
        return self._controller.events

    def start(self):
        with self._lock:
            if self._state != 'new':
                raise RuntimeError('Create a new session to reconnect')
            self._state = 'starting'
            self._thread = Thread(target=self._run, name='NearNightsLocalAI', daemon=False)
            try:
                self._thread.start()
            except BaseException:
                self._state = 'failed'
                self._thread = None
                raise

    def submit(self, action, *args):
        """Enqueue a bounded, allowlisted command; never wait on the calling thread."""
        if action not in self._ARITY or len(args) != self._ARITY[action]:
            raise ValueError('Unsupported Local AI session command')
        with self._lock:
            if self._state != 'ready':
                raise RuntimeError('Local AI session is not ready')
            future = Future()
            try:
                self._commands.put_nowait((action, args, future))
            except Full as exc:
                raise RuntimeError('Local AI command queue is full') from exc
            return future

    def join(self, timeout=0):
        """Nonblocking by default; GUI should poll rather than wait on Tk."""
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout)
        return not thread.is_alive()

    def _initialize(self):
        # Real RuntimeController provides its validated config. Test adapters
        # without a runtime config do not create a production ledger binding.
        config = getattr(self._runtime, 'config', None)
        if config is not None:
            self._binding = SessionBinding(self._controller.store.db, config)
            self._binding.bind()
        self._runtime.start()
        if self._binding is not None:
            self._binding.check()
        with self._lock:
            self._state = 'ready'

    def _run(self):
        try:
            self._worker.run(self._stop, before_run=self._initialize, before_tick=self._before_tick)
        except Exception as exc:
            # Never terminate an engine in an uncertain state or retry its jobs here.
            with self._lock:
                self._state = 'failed'
                self._error = type(exc).__name__
        finally:
            with self._lock:
                if self._state != 'failed':
                    self._state = 'closed' if self._stop.is_set() else 'failed'
            while True:
                try:
                    _, _, future = self._commands.get_nowait()
                except Empty:
                    break
                if future.set_running_or_notify_cancel():
                    future.set_exception(RuntimeError('Local AI session ended before command execution'))

    def _before_tick(self):
        if self._binding is not None:
            self._binding.check()
        self._drain()
        if not self._stop.is_set() and self._binding is not None:
            self._binding.check()

    def _drain(self):
        # Limit command processing so HTTP reconciliation cannot be starved.
        for _ in range(8):
            # Recheck before dequeue so a mismatch leaves pending futures for
            # _run to fail without executing further commands.
            if self._binding is not None:
                self._binding.check()
            try:
                action, args, future = self._commands.get_nowait()
            except Empty:
                return
            if not future.set_running_or_notify_cancel():
                continue
            try:
                result = self._execute(action, args)
            except Exception as exc:
                future.set_exception(exc)
            else:
                future.set_result(result)
            if self._stop.is_set():
                return

    def _execute(self, action, args):
        controller = self._controller
        if action == 'models':
            return controller.client.available_models()
        if action == 'runtime_info':
            config = getattr(self._runtime, 'config', None)
            if config is None:
                raise ValueError('Runtime configuration is required')
            from .runtime_evidence import runtime_evidence
            result = runtime_evidence(self._runtime.probe(), config.profile)
            if self._binding is not None:
                self._binding.check()
            return result
        if action == 'verify_model':
            config = getattr(self._runtime, 'config', None)
            if config is None or not config.managed:
                raise ValueError('Use managed mode for local checkpoint verification')
            if any(row['status'] not in self._TERMINAL for row in controller.store.list_jobs()):
                raise RuntimeError('Finish or safely cancel unfinished jobs before hashing a checkpoint')
            from .models import inventory
            from .provenance import verify_official_sdxl
            from .preflight import verify_selection
            proof = verify_selection(args[0], inventory(controller.client, config), verify_official_sdxl)
            if self._binding is not None:
                self._binding.check()
            return proof
        if action == 'jobs':
            from .queue_status import queued_display_rows
            return queued_display_rows(controller.store.list_jobs(), self._runtime)
        if action == 'enqueue':
            # Production sessions have a validated RuntimeConfig. Legacy test
            # adapters without one keep their pre-observation contract.
            if getattr(self._runtime, 'config', None) is None:
                return controller.store.enqueue(*args)
            from .workflow import validate_request
            from .observations import ordinary_observation
            request = validate_request(args[0])
            observation = ordinary_observation(request, lambda: self._execute('runtime_info', ()))
            return controller.store.enqueue(request, observation=observation)
        if action == 'enqueue_verified':
            from .workflow import validate_request
            from .verified_enqueue import enqueue_verified, enqueue_verified_batch
            request = validate_request(args[0])
            verify = lambda model_id: self._execute('verify_model', (model_id,))
            observe = lambda: self._execute('runtime_info', ())
            if request.count == 1:
                return enqueue_verified(request, verify, observe, controller.store.enqueue)
            return enqueue_verified_batch(request, verify, observe, controller.store.enqueue_verified_batch)
        if action == 'cancel':
            return controller.cancel(*args)
        if action == 'cancel_all':
            # Worker owns ledger lease; no global interrupt or terminal assumption.
            return controller.store.request_cancel_all()
        if action == 'recheck_unknown':
            from .unknown_recovery import recheck_unknown
            return recheck_unknown(controller, *args)
        if action == 'retire_unknown':
            if self._binding is None:
                raise RuntimeError('Bound managed session required for recovery')
            self._worker.transport.close()
            return controller.retire_unknown(args[0], self._binding.check)
        if action == 'retry':
            row = controller.store.get(args[0])
            if row.get('observation', {}).get('model', {}).get('status') == 'local_file_matched':
                from .verified_enqueue import retry_verified
                return retry_verified(row,
                                      lambda model_id: self._execute('verify_model', (model_id,)),
                                      lambda: self._execute('runtime_info', ()),
                                      controller.retry)
            if getattr(self._runtime, 'config', None) is not None:
                if row['status'] not in ('failed', 'cancelled'):
                    raise ValueError('Only definite failed or cancelled jobs can be retried')
                from .observations import ordinary_observation
                observation = ordinary_observation(row['request'], lambda: self._execute('runtime_info', ()))
                return controller.retry(*args, observation=observation)
            return controller.retry(*args)
        if action == 'preview':
            from .results import preview_result
            return preview_result(controller.store, controller.output_store, *args)
        if action == 'export':
            from .results import export_result
            return export_result(controller.store, controller.output_store, *args)
        if action == 'suspend_unknown':
            from .suspend import suspend_unknown
            # The worker owns the lease and will not tick again after success.
            with self._lock:
                self._state = 'closing'
            try:
                suspend_unknown(controller.store, self._runtime, *args)
            except Exception:
                with self._lock:
                    self._state = 'ready'
                raise
            self._stop.set()
            return
        # No ordinary close if a queued, running or unknown job may still require recovery.
        if any(row['status'] not in self._TERMINAL for row in controller.store.list_jobs()):
            raise RuntimeError('Finish or safely cancel unfinished jobs before closing')
        with self._lock:
            self._state = 'closing'
        try:
            if self._runtime.owns_process():
                self._runtime.stop()
        except Exception as exc:
            with self._lock:
                self._state = 'failed'
                self._error = type(exc).__name__
            raise
        finally:
            self._stop.set()
