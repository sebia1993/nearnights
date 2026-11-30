"""Exercise the CPU smoke entry point with real local persistence, no engine/model.

Only runtime, engine protocol, model verification and source observation are
fixtures. A generated Pillow PNG is not an SDXL inference result.
"""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from studio.local_ai.config import RuntimeConfig
from studio.local_ai.cpu_smoke import run_cpu_smoke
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

    def execute(self, *, png=None, source_after=None, proof=None):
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
            return run_cpu_smoke(self.config, self.parent, self.model_id,
                                 source_sha=self.source_sha, consent=True, timeout=10)

    def run_directory(self):
        dirs = list(self.parent.glob('nearnights-cpu-smoke-*'))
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
        retry_id = store.retry(job_id)
        self.assertNotIn('observation', store.get(retry_id))
        self.assertEqual(store.get(job_id)['observation'], observation)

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
