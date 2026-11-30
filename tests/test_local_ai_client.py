import json
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from studio.local_ai.client import ComfyClient, EngineError, SubmissionUnknown
from studio.local_ai.workflow import GenerationRequest, build_workflow


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, content_type='application/json'):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path)
        if path.path == '/system_stats':
            if self.server.mode == 'redirect':
                self.send_response(302)
                self.send_header('Location', 'http://example.invalid/')
                self.end_headers()
            elif self.server.mode == 'malformed':
                self.reply(200, b'{broken')
            else:
                self.reply(200, {'system': {'comfyui_version': 'fixture'}, 'devices': [{'type': 'cpu'}]})
        elif path.path == '/object_info':
            nodes = {n: {} for n in ('CheckpointLoaderSimple', 'CLIPTextEncode', 'EmptyLatentImage', 'KSampler', 'VAEDecode', 'SaveImage')}
            nodes['CheckpointLoaderSimple'] = {'input': {'required': {'ckpt_name': [['base.safetensors']]}}}
            if self.server.mode == 'missing_node':
                del nodes['KSampler']
            self.reply(200, nodes)
        elif path.path == '/history':
            self.server.history_query = parse_qs(path.query)
            self.reply(200, {})
        elif path.path.startswith('/history/'):
            self.reply(200, {})
        elif path.path == '/queue':
            if self.server.mode == 'duplicate_queue':
                self.reply(200, b'{"queue_running":[],"queue_pending":[1],"queue_pending":[]}')
            else:
                self.reply(200, {'queue_running': [], 'queue_pending': []})
        elif path.path == '/view':
            self.server.image_query = parse_qs(path.query)
            self.reply(200, b'\x89PNG\r\n\x1a\nfixture', 'image/png')
        else:
            self.reply(404, {})

    def do_POST(self):
        self.server.posts.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        if self.path == '/queue':
            self.reply(200, b'')
        elif self.path == '/api/jobs/' + self.server.prompt_id + '/cancel':
            if self.server.mode == 'bad_cancel':
                self.reply(200, {'cancelled': 1})
            elif self.server.mode == 'noop_cancel':
                self.reply(200, {'cancelled': False})
            else:
                self.reply(200, {'cancelled': True})
        elif self.server.mode == 'duplicate_submit':
            self.reply(200, ('{"prompt_id":"'+self.server.prompt_id+'","prompt_id":"'+str(uuid.uuid4())+'"}').encode())
        elif self.server.mode == 'reject':
            self.reply(400, {'error': {'message': 'invalid input'}})
        elif self.server.mode == 'ambiguous':
            self.reply(500, {'error': 'maybe accepted'})
        else:
            self.reply(200, {'prompt_id': self.server.prompt_id, 'number': 1, 'node_errors': {}})

    def log_message(self, *args):
        pass


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(self.server.server_close)
        self.server.mode = ''
        self.server.posts = []
        self.server.prompt_id = str(uuid.uuid4())
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.client = ComfyClient(self.server.server_port)
        self.job = uuid.uuid4().hex
        self.client_id = str(uuid.uuid4())
        self.workflow = build_workflow(GenerationRequest('원문', 'test', '', 'base.safetensors', 512, 512, 1, 7, 10, 1), self.job, 10)

    def test_local_contract_submit_history_queue_and_view(self):
        self.assertEqual(self.client.system_stats()['devices'][0]['type'], 'cpu')
        self.assertEqual(self.client.available_models(), ['base.safetensors'])
        self.assertEqual(self.client.submit(self.workflow, self.client_id), self.server.prompt_id)
        self.assertEqual(self.server.posts, [{'prompt': self.workflow, 'client_id': self.client_id}])
        self.assertEqual(self.client.history(self.server.prompt_id), {})
        self.assertEqual(self.client.queue()['queue_running'], [])
        ref = {'filename': 'image_00001_.png', 'subfolder': f'nearnights/{self.job}', 'type': 'output'}
        self.assertTrue(self.client.fetch_image(ref).startswith(b'\x89PNG'))
        self.assertEqual(self.server.image_query['subfolder'], [ref['subfolder']])

    def test_recent_history_and_prompt_specific_queue_delete(self):
        self.assertEqual(self.client.history_recent(), {})
        self.assertEqual(self.server.history_query, {'max_items': ['100']})
        self.client.delete_pending(self.server.prompt_id)
        self.assertEqual(self.server.posts, [{'delete': [self.server.prompt_id]}])
        with self.assertRaises(ValueError):
            self.client.delete_pending('../foreign')
        self.assertEqual(len(self.server.posts), 1)

    def test_atomic_single_job_cancel_route_and_response_contract(self):
        self.assertTrue(self.client.cancel_managed(self.server.prompt_id))
        self.server.mode = 'noop_cancel'
        self.assertFalse(self.client.cancel_managed(self.server.prompt_id))
        self.server.mode = 'bad_cancel'
        with self.assertRaises(EngineError):
            self.client.cancel_managed(self.server.prompt_id)
        with self.assertRaises(ValueError):
            self.client.cancel_managed('../foreign')
        self.assertEqual(self.server.posts, [{}, {}, {}])

    def test_never_follow_redirect_or_malformed_json(self):
        for mode in ('redirect', 'malformed'):
            self.server.mode = mode
            with self.subTest(mode=mode), self.assertRaises(EngineError):
                self.client.system_stats()

    def test_ambiguous_queue_json_rejected(self):
        self.server.mode = 'duplicate_queue'
        with self.assertRaises(EngineError):
            self.client.queue()

    def test_duplicate_submit_response_is_unknown_without_retry(self):
        self.server.mode = 'duplicate_submit'
        with self.assertRaises(SubmissionUnknown):
            self.client.submit(self.workflow, self.client_id)
        self.assertEqual(len(self.server.posts), 1)

    def test_invalid_address_and_file_reference(self):
        for port in ('https://example.com', 0, True, 65536):
            with self.subTest(port=port), self.assertRaises(ValueError):
                ComfyClient(port)
        for ref in ({'filename': '../a.png', 'subfolder': '', 'type': 'output'},
                    {'filename': 'a.png', 'subfolder': '..', 'type': 'output'},
                    {'filename': 'a.png', 'subfolder': '', 'type': 'input'}):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.client.fetch_image(ref)
        with self.assertRaises(ValueError):
            self.client.history('../outside')

    def test_missing_model_or_node_not_submitted(self):
        workflow = self.workflow
        workflow['1']['inputs']['ckpt_name'] = 'missing.safetensors'
        with self.assertRaises(EngineError):
            self.client.submit(workflow, self.client_id)
        workflow['1']['inputs']['ckpt_name'] = 'base.safetensors'
        self.server.mode = 'missing_node'
        with self.assertRaises(EngineError):
            self.client.submit(workflow, self.client_id)
        self.assertEqual(self.server.posts, [])

    def test_rejected_and_unknown_submission_never_retries(self):
        self.server.mode = 'reject'
        with self.assertRaises(EngineError) as ctx:
            self.client.submit(self.workflow, self.client_id)
        self.assertNotIsInstance(ctx.exception, SubmissionUnknown)
        self.server.mode = 'ambiguous'
        with self.assertRaises(SubmissionUnknown):
            self.client.submit(self.workflow, self.client_id)
        self.assertEqual(len(self.server.posts), 2)


if __name__ == '__main__':
    unittest.main()
