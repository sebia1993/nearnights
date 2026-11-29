"""Real loopback WebSocket transport tests; no ComfyUI or model weights."""
from http import HTTPStatus
import json
import os
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import patch
import uuid

from websockets.sync.server import serve
from websockets.exceptions import ConnectionClosed
from studio.local_ai.events import parse_progress
from studio.local_ai.transport import ProgressTransport, JobWorker


def progress(prompt, value=1):
    return json.dumps({'type': 'progress', 'data': {'prompt_id': prompt,
                       'node': '5', 'value': value, 'max': 20}})


class LoopbackTests(unittest.TestCase):
    def server(self, handler, **kwargs):
        server = serve(handler, '127.0.0.1', 0, **kwargs)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        return server.socket.getsockname()[1]

    def test_real_frames_filter_foreign_progress_and_ignore_binary(self):
        client_id, prompt_id = str(uuid.uuid4()), str(uuid.uuid4())
        paths, received = [], []
        def handler(ws):
            paths.append(ws.request.path)
            ws.send(b'preview')
            ws.send(progress(str(uuid.uuid4())))
            ws.send('invalid JSON')
            ws.send(progress(prompt_id, 7))
            try:
                ws.recv(timeout=3)
            except ConnectionClosed:
                pass
        port = self.server(handler)
        transport = ProgressTransport(port)
        self.addCleanup(transport.close)
        def consume(message):
            result = parse_progress(message, prompt_id)
            if result:
                received.append(result)
        with patch.dict(os.environ, {'http_proxy': 'http://127.0.0.1:1', 'no_proxy': ''}):
            deadline = monotonic() + 3
            while not received and monotonic() < deadline:
                transport.poll(client_id, consume)
        self.assertEqual(received, [(7, 20)])
        self.assertEqual(paths, ['/ws?clientId=' + client_id])

    def test_disconnect_reconnect_uses_same_persisted_client_id(self):
        client_id = str(uuid.uuid4())
        paths, received = [], []
        def handler(ws):
            paths.append(ws.request.path)
            ws.send(str(len(paths)))
        transport = ProgressTransport(self.server(handler))
        self.addCleanup(transport.close)
        deadline = monotonic() + 3
        while len(received) < 2 and monotonic() < deadline:
            transport.poll(client_id, received.append)
        self.assertEqual(received[:2], ['1', '2'])
        self.assertEqual(paths[:2], ['/ws?clientId=' + client_id] * 2)

    def test_http_redirect_is_not_followed(self):
        contacted = []
        other = self.server(lambda ws: contacted.append(ws.request.path))
        def redirect(conn, request):
            reply = conn.respond(HTTPStatus.FOUND, 'redirect')
            reply.headers['Location'] = 'ws://127.0.0.1:' + str(other) + '/forbidden'
            return reply
        transport = ProgressTransport(self.server(lambda ws: None, process_request=redirect))
        self.addCleanup(transport.close)
        self.assertFalse(transport.poll(str(uuid.uuid4()), lambda msg: self.fail('unexpected frame')))
        self.assertEqual(contacted, [])

    def test_invalid_port_and_client_id_are_rejected(self):
        for port in (0, 65536, True, '8188'):
            with self.assertRaises(ValueError):
                ProgressTransport(port)
        transport = ProgressTransport(8188)
        with self.assertRaises(ValueError):
            transport.poll('../bad?x=1', lambda msg: None)


class WorkerTests(unittest.TestCase):
    def test_http_tick_is_authoritative_even_when_ws_unavailable(self):
        calls = []
        client_id = str(uuid.uuid4())
        class Store:
            def list_jobs(self):
                return [{'status': 'running', 'client_id': client_id, 'prompt_id': 'present'}]
        class Controller:
            store = Store()
            def run_pending(self): calls.append('http')
            def on_message(self, message): calls.append(message)
        class Transport:
            def poll(self, cid, callback):
                calls.append(cid)
                return False
            def close(self): calls.append('close')
        worker = JobWorker(Controller(), Transport())
        worker.tick()
        worker.tick()
        self.assertEqual(calls, ['http', client_id, 'http', client_id])
        worker.controller.store.list_jobs = lambda: [{'status': 'unknown', 'client_id': client_id, 'prompt_id': None}]
        worker.tick()
        self.assertEqual(calls[-2:], ['http', 'close'])
        stop = Event()
        stop.set()
        worker.run(stop)
        self.assertEqual(calls[-1], 'close')


if __name__ == '__main__':
    unittest.main()
