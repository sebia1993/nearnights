"""Ordinary observations across the session and real SQLite/output store."""
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock
import unittest
import uuid

from studio.local_ai.jobs import JobStore
from studio.local_ai.outputs import OutputStore
from studio.local_ai.session import LocalAISession
from studio.local_ai.workflow import GenerationRequest
from studio.local_ai.observations import ordinary_observation
from test_local_ai_observations import example_observation
from test_local_ai_outputs import png_bytes


class OrdinaryIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = JobStore(self.root / 'jobs.db')
        self.request = GenerationRequest('test', 'test', '', 'base.safetensors', width=512,
                                         height=512, steps=1, cfg=7, seed=42, count=4)
        self.runtime_info = example_observation()['runtime']
        self.probe = Mock(side_effect=lambda: {'system': self.runtime_info,
                                              'devices': self.runtime_info['devices']})
        runtime = SimpleNamespace(config=SimpleNamespace(profile='CPU'), probe=self.probe)
        controller = SimpleNamespace(store=self.store, retry=self.store.retry)
        self.session = LocalAISession(SimpleNamespace(controller=controller), runtime)

    def test_batch_persists_observation_and_fresh_retry(self):
        ids = self.session._execute('enqueue', (self.request,))
        self.assertEqual(len(ids), 4)
        self.probe.assert_called_once_with()
        rows = JobStore(self.store.db).list_jobs()
        self.assertEqual([row['request'].seed for row in rows], [42, 43, 44, 45])
        original = rows[0]['observation']
        self.assertEqual(original['stage'], 'before_batch_enqueue')
        self.assertTrue(all(row['observation'] == original for row in rows))
        self.assertEqual(original['model']['status'], 'not_verified')
        self.store.request_cancel(ids[0])
        self.runtime_info['ram_free'] = 128
        retry = self.session._execute('retry', (ids[0],))
        new = self.store.get(retry)
        self.assertEqual(new['observation']['runtime']['ram_free'], 128)
        self.assertEqual(new['observation']['stage'], 'before_enqueue')
        self.assertEqual(new['retry_of'], ids[0])
        self.assertEqual(self.store.get(ids[0])['observation'], original)
        self.assertEqual(new['request'], rows[0]['request'])

    def test_failed_probe_never_creates_job(self):
        self.probe.side_effect = RuntimeError('probe unavailable')
        with self.assertRaises(RuntimeError):
            self.session._execute('enqueue', (self.request,))
        self.assertEqual(self.store.list_jobs(), [])

    def test_retry_cannot_downgrade_verified_evidence(self):
        proof = example_observation()
        req = replace(self.request, model_id=proof['model']['model_id'], count=1)
        job, = self.store.enqueue(req, observation=proof)
        self.store.request_cancel(job)
        with self.assertRaises(ValueError):
            self.store.retry(job)
        with self.assertRaises(ValueError):
            self.store.retry(job, observation=ordinary_observation(req, lambda: self.runtime_info))
        self.assertEqual(len(self.store.list_jobs()), 1)

    def test_ordinary_observation_preserved_in_png_manifest(self):
        job, = self.session._execute('enqueue', (replace(self.request, count=1),))
        row = self.store.claim_next()
        prompt = str(uuid.uuid4())
        self.store.bind_prompt(job, prompt)
        root = self.root / 'images'
        root.mkdir()
        output = OutputStore(root)
        meta = dict(job_id=job, batch_id=row['batch_id'], prompt_id=prompt,
                    request=asdict(row['request']), created_at=row['created_at'],
                    observation=row['observation'])
        path = output.save(job, png_bytes(), meta)
        manifest, _ = output.read(path)
        self.assertEqual(manifest['observation'], self.store.get(job)['observation'])
        self.assertIsNone(manifest['observation']['model']['sha256'])
