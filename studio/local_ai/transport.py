"""Bounded loopback WebSocket progress; HTTP/ledger remain authoritative."""
from threading import Lock
from urllib.parse import urlencode
import uuid

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from .lease import WorkerLease


class ProgressTransport:
    """Owned by one worker thread, never by Tk. No external URL or proxy."""
    def __init__(self, port: int, *, endpoint_owner=None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Invalid local port')
        if endpoint_owner is not None and not callable(endpoint_owner):
            raise ValueError('Invalid endpoint ownership check')
        self._endpoint_owner = endpoint_owner
        self.port = port
        self._connection = None
        self._client_id = None

    def close(self):
        connection, self._connection = self._connection, None
        self._client_id = None
        if connection is not None:
            try:
                connection.close()
            except (OSError, WebSocketException, TimeoutError):
                pass

    def _check_owner(self):
        if self._endpoint_owner is None or self._endpoint_owner() is True:
            return True
        self.close()
        return False

    def poll(self, client_id: str, consume) -> bool:
        """Read at most eight messages per tick. A loss never changes a job state."""
        if not isinstance(client_id, str) or str(uuid.UUID(client_id)) != client_id:
            raise ValueError('Invalid client identifier')
        if self._client_id != client_id:
            self.close()
        if not self._check_owner():
            return False
        if self._connection is None:
            try:
                self._connection = connect(
                    'ws://127.0.0.1:' + str(self.port) + '/ws?' + urlencode({'clientId': client_id}),
                    proxy=None, compression=None, open_timeout=2, close_timeout=1,
                    max_size=2 * 1024 * 1024, max_queue=8)
                self._client_id = client_id
            except (OSError, WebSocketException, TimeoutError):
                return False
        for _ in range(8):
            if not self._check_owner():
                return False
            try:
                message = self._connection.recv(timeout=0.05)
            except TimeoutError:
                return self._check_owner()
            except (OSError, WebSocketException):
                self.close()
                return False
            if not self._check_owner():
                return False
            if isinstance(message, str) and len(message) <= 65536:
                consume(message)
        return True


class JobWorker:
    """Serial worker service; HTTP always reconciles, even without WebSocket."""
    def __init__(self, controller, transport):
        self.controller = controller
        self.transport = transport
        self._lock = Lock()

    def tick(self):
        with self._lock:
            self.controller.run_pending()
            active = next((job for job in self.controller.store.list_jobs()
                           if job['status'] in ('submitted', 'running') and job['prompt_id']), None)
            if active is None:
                self.transport.close()
                return
            self.transport.poll(active['client_id'], self.controller.on_message)

    def run(self, stop, *, before_run=None, before_tick=None):
        """Run on a background thread with a threading.Event; no Tk access."""
        if stop.is_set():
            return
        with WorkerLease(self.controller.store.db):
            try:
                if before_run is not None:
                    before_run()
                while not stop.is_set():
                    if before_tick is not None:
                        before_tick()
                    if stop.is_set():
                        break
                    self.tick()
                    stop.wait(1)
            finally:
                self.transport.close()
