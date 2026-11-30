"""Exercise the CPU smoke entry point with real local persistence, no engine/model.

Only runtime, engine protocol, model verification and source observation are
fixtures. A generated Pillow PNG is not an SDXL inference result.
"""
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from studio.local_ai.config import RuntimeConfig
from studio.local_ai.cpu_smoke import run_cpu_smoke, run_rtx_smoke
from studio.local_ai.jobs import JobStore
from studio.local_ai.models import ModelInfo, ModelVerification
from studio.local_ai.outputs import OutputStore
from studio.local_ai.provenance import SDXL_BASE_REFERENCE
from test_local_ai_controller import Engine


class CpuSmokeEntryPointTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        runtime_root = root / 'runtime'
        (runtime_root / 'python_embeded').mkdir(parents=True)
        (runtime_root / 'ComfyUI').mkdir()
        (runtime_root / 'python_embeded/python.exe').touch()
        (runtime_root / 'ComfyUI/main.py').touch()
        self.parent = root / '한글 evidence'
        self.parent.mkdir()
        self.config = RuntimeConfig(runtime_root, 8189, 'CPU', True, self.parent)
        self.source_sha = 'a' * 40
        self.source = {'source_sha': self.source_sha, 'checkout_clean': True,
                       'evidence_kind': 'fixture_only'}
        self.model_id = SDXL_BASE_REFERENCE.filename
        self.proof = ModelVerification(self.model_id, SDXL_BASE_REFERENCE.sha256,
                                       SDXL_BASE_REFERENCE.size_bytes)
        self.runtime = Mock()
        self.runtime.config = self.config
        self.runtime.owns_process.return_value = False
        self.runtime.start.side_effect = lambda: setattr(self.runtime.owns_process, 'return_value', True)
        self.runtime.stop.side_effect = lambda: setattr(self.runtime.owns_process, 'return_value', False)
        self.runtime.probe.return_value = {
            'system': {'os': 'fixture', 'comfyui_version': '0.1.0',
                       'python_version': '3.12.0', 'pytorch_version': '2.8.0',
                       'ram_total': 1024, 'ram_free': 512},
            'devices': [{'type': 'cpu', 'name': 'fixture CPU', 'index': None,
                         'vram_total': 1024, 'vram_free': 512}],
        }
        self.engine = Engine()
        image = BytesIO()
        Image.new('RGB', (512, 512), 'red').save(image, format='PNG')
        self.png = image.getvalue()

    def execute(self, *, png=None, source_after=None, proof=None, rtx=False):
        submit = self.engine.submit

        def complete(workflow, client_id):
            pid = submit(workflow, client_id)
            self.engine.finish()
            return pid

        with ExitStack() as stack:
            stack.enter_context(patch('studio.local_ai.runtime.RuntimeController', return_value=self.runtime))
            stack.enter_context(patch('studio.local_ai.client.ComfyClient', return_value=self.engine))
            stack.enter_context(patch('studio.local_ai.models.inventory',
                                      return_value=[ModelInfo(self.model_id, 'local_candidate')]))
            stack.enter_context(patch('studio.local_ai.provenance.verify_official_sdxl',
                                      return_value=self.proof if proof is None else proof))
            stack.enter_context(patch('studio.local_ai.source_evidence.source_evidence',
                                      side_effect=[self.source, self.source if source_after is None else source_after]))
            stack.enter_context(patch.object(self.engine, 'submit', side_effect=complete))
            stack.enter_context(patch.object(self.engine, 'fetch_image',
                                             return_value=self.png if png is None else png))
            stack.enter_context(patch('studio.local_ai.cpu_smoke.time.sleep', return_value=None))
            run = run_rtx_smoke if rtx else run_cpu_smoke
            return run(self.config, self.parent, self.model_id,
                       source_sha=self.source_sha, consent=True, timeout=10)

    def run_directory(self, kind='cpu'):
        dirs = list(self.parent.glob(f'nearnights-{kind}-smoke-*'))
        self.assertEqual(len(dirs), 1)
        return dirs[0]

    def test_real_ledger_output_and_evidence_are_linked(self):
        report = self.execute()
        run = self.run_directory()
        self.assertEqual(report, run / 'cpu-smoke.json')
        evidence = json.loads(report.read_text(encoding='utf-8'))
        store = JobStore(run / 'jobs.db')
        rows = store.list_jobs()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(evidence['job_id'], row['id'])
        self.assertEqual(evidence['prompt_id'], row['prompt_id'])
        self.assertEqual(evidence['source'], self.source)
        self.assertEqual(evidence['schema'], 2)
        self.assertEqual(evidence['runtime']['status'], 'runtime_reported_only')
        self.assertFalse(evidence['offline_verified'])
        self.assertFalse(evidence['gpu_verified'])
        path = Path(row['output_path'])
        self.assertEqual(path.read_bytes(), self.png)
        manifest, decoded = OutputStore(run / 'images').read(path)
        self.assertEqual(decoded.size, (512, 512))
        digest = sha256(self.png).hexdigest()
        self.assertEqual(evidence['output']['sha256'], digest)
        self.assertEqual(manifest['sha256'], digest)
        self.assertEqual(manifest['job_id'], row['id'])
        self.assertEqual(manifest['request']['seed'], 0)
        self.assertEqual(row['observation'], manifest['observation'])
        self.assertEqual(manifest['observation']['stage'], 'before_enqueue')
        self.assertEqual(manifest['observation']['runtime'], evidence['runtime'])
        self.assertEqual(manifest['observation']['model'], dict(evidence['model'], status='local_file_matched'))
        self.assertEqual(JobStore(run / 'jobs.db').get(row['id'])['observation'], row['observation'])
        self.assertEqual(len(self.engine.posts), 1)
        self.runtime.stop.assert_called_once()

    def test_cpu_review_cross_checks_real_closed_ledger_and_rejects_mismatch(self):
        import sqlite3
        from studio.local_ai.smoke_review import review_cpu_smoke

        self.source['evidence_kind'] = 'local_git_observation'
        self.execute()
        run = self.run_directory()
        db = run / 'jobs.db'
        before = db.read_bytes()
        result = review_cpu_smoke(run, self.source_sha, ledger=True)
        self.assertTrue(result['ledger_consistent'])
        self.assertFalse(result['actual_inference_verified'])
        self.assertEqual(db.read_bytes(), before)
        conn = sqlite3.connect(db)
        try:
            conn.execute("UPDATE jobs SET status='unknown'")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(ValueError):
            review_cpu_smoke(run, self.source_sha, ledger=True)
        self.assertEqual(review_cpu_smoke(run, self.source_sha)['status'], 'files_consistent_only')

    def test_missing_manifest_observation_is_not_a_verified_result(self):
        from studio.local_ai.results import preview_result
        from studio.local_ai.gallery import gallery_entries

        self.execute()
        run = self.run_directory()
        store = JobStore(run / 'jobs.db')
        row = store.list_jobs()[0]
        outputs = OutputStore(run / 'images')
        manifest_path = Path(row['output_path']).with_name('manifest.json')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        del manifest['observation']
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'does not match ledger'):
            preview_result(store, outputs, row['id'])
        self.assertIsNotNone(gallery_entries(store, outputs)[0].error)

    def test_invalid_observation_and_retry_do_not_reuse_evidence(self):
        from test_local_ai_observations import example_observation
        from studio.local_ai.workflow import GenerationRequest

        store = JobStore(self.parent / 'ledger.db')
        req = GenerationRequest('test', 'test', '', self.model_id, width=512, height=512)
        observation = example_observation()
        invalid = dict(observation, stage='engine_loaded')
        with self.assertRaises(ValueError):
            store.enqueue(req, observation=invalid)
        self.assertEqual(store.list_jobs(), [])
        (job_id,) = store.enqueue(req, observation=observation)
        self.assertEqual(store.claim_next()['observation'], observation)
        store.mark_failed(job_id, 'fixture')
        # An observed job must never silently downgrade to an unobserved retry.
        with self.assertRaisesRegex(ValueError, 'Observed retry requires fresh evidence'):
            store.retry(job_id)
        from studio.local_ai.observations import ordinary_observation
        unverified = ordinary_observation(req, lambda: observation['runtime'])
        with self.assertRaisesRegex(ValueError, 'cannot change the model evidence class'):
            store.retry(job_id, observation=unverified)
        self.assertEqual(len(store.list_jobs()), 1)
        self.assertEqual(store.get(job_id)['observation'], observation)
        fresh = example_observation()
        fresh['runtime']['ram_free'] = 128
        retry_id = store.retry(job_id, observation=fresh)
        reopened = JobStore(store.db)
        retried = reopened.get(retry_id)
        self.assertEqual(retried['observation'], fresh)
        self.assertNotEqual(retried['observation'], observation)
        self.assertEqual(retried['request'], reopened.get(job_id)['request'])
        self.assertEqual(retried['retry_of'], job_id)
        self.assertEqual(reopened.get(job_id)['observation'], observation)
        self.assertEqual(reopened.get(job_id)['status'], 'failed')

    def test_verified_retry_atomic_new_observation_and_preserved_original(self):
        from test_local_ai_observations import example_observation
        from studio.local_ai.workflow import GenerationRequest

        store = JobStore(self.parent / 'retry.db')
        req = GenerationRequest('test', 'test', '', self.model_id, width=512, height=512, seed=43)
        old = example_observation()
        (job_id,) = store.enqueue(req, observation=old)
        store.claim_next()
        store.mark_failed(job_id, 'fixture')
        fresh = example_observation()
        fresh['runtime']['ram_free'] = 256
        bad = example_observation()
        bad['model']['sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            store.retry(job_id, observation=bad)
        self.assertEqual(len(store.list_jobs()), 1)
        new_id = store.retry(job_id, observation=fresh)
        reopened = JobStore(self.parent / 'retry.db')
        original, new = reopened.get(job_id), reopened.get(new_id)
        self.assertEqual(original['observation'], old)
        self.assertEqual(original['status'], 'failed')
        self.assertEqual(new['observation'], fresh)
        self.assertEqual(new['request'], original['request'])
        self.assertEqual(new['retry_of'], job_id)
        self.assertNotEqual(new['client_id'], original['client_id'])
        self.assertEqual(reopened.claim_next()['id'], new_id)

    def test_verified_batch_persists_snapshot_and_serial_identity(self):
        from test_local_ai_observations import example_observation
        from studio.local_ai.workflow import GenerationRequest

        store = JobStore(self.parent / 'batch.db')
        req = GenerationRequest('test', 'test', '', self.model_id, count=4, seed=42)
        observation = dict(example_observation(), stage='before_batch_enqueue')
        with self.assertRaises(ValueError):
            store.enqueue(req, observation=observation)
        with self.assertRaises(ValueError):
            store.enqueue_verified_batch(req, observation=example_observation())
        self.assertEqual(store.list_jobs(), [])
        ids = store.enqueue_verified_batch(req, observation=observation)
        reopened = JobStore(store.db)
        rows = reopened.list_jobs()
        self.assertEqual([r['id'] for r in rows], ids)
        self.assertEqual([r['request'].seed for r in rows], [42, 43, 44, 45])
        self.assertEqual(len({r['batch_id'] for r in rows}), 1)
        self.assertEqual(len({r['client_id'] for r in rows}), 4)
        self.assertTrue(all(r['request'].count == 1 and r['observation'] == observation for r in rows))
        with self.assertRaises(ValueError):
            reopened.enqueue_verified_batch(req, observation=observation)
        for jid in ids:
            self.assertEqual(reopened.claim_next()['id'], jid)
            self.assertIsNone(reopened.claim_next())
            reopened.mark_failed(jid, 'fixture')
        with self.assertRaises(ValueError):
            reopened.retry(ids[0], observation=observation)
        retry = reopened.retry(ids[0], observation=example_observation())
        self.assertEqual(reopened.get(retry)['request'].seed, 42)
        self.assertEqual(reopened.get(retry)['observation']['stage'], 'before_enqueue')
        self.assertEqual(reopened.get(ids[0])['observation'], observation)

    def test_verified_batch_rolls_back_on_observation_insert_failure(self):
        import sqlite3
        from test_local_ai_observations import example_observation
        from studio.local_ai.workflow import GenerationRequest

        store = JobStore(self.parent / 'atomic-batch.db')
        req = GenerationRequest('test', 'test', '', self.model_id, count=4, seed=42)
        observation = dict(example_observation(), stage='before_batch_enqueue')
        conn = sqlite3.connect(store.db)
        try:
            conn.execute("""CREATE TRIGGER reject_second_observation BEFORE INSERT ON job_observations
                          WHEN (SELECT COUNT(*) FROM job_observations) = 1
                          BEGIN SELECT RAISE(ABORT, 'fixture failure'); END""")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(sqlite3.IntegrityError):
            store.enqueue_verified_batch(req, observation=observation)
        self.assertEqual(JobStore(store.db).list_jobs(), [])

    def test_rtx_entry_point_links_real_ledger_png_and_review(self):
        from studio.local_ai.smoke_review import review_rtx_smoke

        self.config = replace(self.config, profile='GPU')
        self.runtime.config = self.config
        self.runtime.probe.return_value['devices'] = [
            {'type': 'cuda', 'name': 'NVIDIA GeForce RTX 4060', 'index': 0,
             'vram_total': 1024, 'vram_free': 512}]
        # Fixture mimics source observation schema, not real attestation.
        self.source['evidence_kind'] = 'local_git_observation'
        image = BytesIO()
        Image.new('RGB', (1024, 1024), 'red').save(image, format='PNG')
        report = self.execute(png=image.getvalue(), rtx=True)
        run = self.run_directory('rtx')
        self.assertEqual(report, run / 'rtx-smoke.json')
        evidence = json.loads(report.read_text(encoding='utf-8'))
        row, = JobStore(run / 'jobs.db').list_jobs()
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['id'], evidence['job_id'])
        self.assertEqual(row['request'].steps, 20)
        self.assertEqual(row['request'].width, 1024)
        self.assertEqual(row['observation']['runtime'], evidence['runtime'])
        reviewed = review_rtx_smoke(run, self.source_sha)
        self.assertTrue(review_rtx_smoke(run, self.source_sha, ledger=True)['ledger_consistent'])
        self.assertEqual(reviewed['status'], 'files_consistent_only')
        self.assertFalse(reviewed['gpu_verified'])
        self.assertFalse(reviewed['actual_inference_verified'])
        self.assertEqual(len(self.engine.posts), 1)
        self.runtime.stop.assert_called_once()

    def test_rtx_entry_point_wrong_device_does_not_submit(self):
        self.config = replace(self.config, profile='GPU')
        self.runtime.config = self.config
        self.runtime.probe.return_value['devices'] = [
            {'type': 'cuda', 'name': 'NVIDIA GeForce GTX 1660', 'index': 0,
             'vram_total': 1024, 'vram_free': 512}]
        with self.assertRaisesRegex(ValueError, 'NVIDIA RTX CUDA'):
            self.execute(rtx=True)
        run = self.run_directory('rtx')
        self.assertFalse((run / 'rtx-smoke.json').exists())
        self.assertEqual(JobStore(run / 'jobs.db').list_jobs(), [])
        self.assertEqual(self.engine.posts, [])
        self.runtime.stop.assert_called_once()

    def test_corrupt_png_cannot_publish_success_evidence(self):
        with self.assertRaisesRegex(RuntimeError, 'did not complete'):
            self.execute(png=b'not a PNG')
        run = self.run_directory()
        self.assertFalse((run / 'cpu-smoke.json').exists())
        rows = JobStore(run / 'jobs.db').list_jobs()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'failed')
        self.assertEqual(list((run / 'images').iterdir()), [])
        self.assertEqual(len(self.engine.posts), 1)
        self.runtime.stop.assert_called_once()

    def test_source_change_retains_output_without_success_evidence(self):
        with self.assertRaisesRegex(ValueError, 'Source or host observation changed'):
            self.execute(source_after=dict(self.source, source_sha='b' * 40))
        run = self.run_directory()
        self.assertFalse((run / 'cpu-smoke.json').exists())
        rows = JobStore(run / 'jobs.db').list_jobs()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'completed')
        self.assertEqual(Path(rows[0]['output_path']).read_bytes(), self.png)
        self.assertEqual(len(self.engine.posts), 1)
        self.runtime.stop.assert_called_once()

    def test_model_mismatch_leaves_empty_ledger_and_no_submission(self):
        proof = ModelVerification(self.model_id, 'f' * 64, SDXL_BASE_REFERENCE.size_bytes)
        with self.assertRaises(ValueError):
            self.execute(proof=proof)
        run = self.run_directory()
        self.assertFalse((run / 'cpu-smoke.json').exists())
        self.assertEqual(JobStore(run / 'jobs.db').list_jobs(), [])
        self.assertEqual(self.engine.posts, [])
        self.runtime.stop.assert_called_once()


if __name__ == '__main__':
    unittest.main()
