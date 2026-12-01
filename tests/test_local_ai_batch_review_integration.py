"""Synthetic four-job integration evidence; no real inference or hardware."""
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import uuid

from PIL import Image
from studio.local_ai.batch_review import review_batch
from studio.local_ai.jobs import JobStore
from studio.local_ai.outputs import OutputStore
from studio.local_ai.provenance import SDXL_BASE_REFERENCE as ref
from studio.local_ai.runtime_evidence import runtime_evidence
from studio.local_ai.workflow import GenerationRequest


class BatchReviewIntegrationTests(unittest.TestCase):
    def test_real_ledger_and_png_review_and_tamper_detection(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            images = root / 'images'
            images.mkdir()
            db = root / 'jobs.db'
            store, outputs = JobStore(db), OutputStore(images)
            request = GenerationRequest('fixture', 'fixture', '', 'base.safetensors', seed=42, count=4)
            runtime = runtime_evidence({'system': {'os': 'nt', 'comfyui_version': '0.3.99',
                'python_version': '3.12.10', 'pytorch_version': '2.8.0', 'ram_total': 32, 'ram_free': 16},
                'devices': [{'type': 'cpu', 'name': 'cpu', 'index': None,
                             'vram_total': 32, 'vram_free': 16}]}, 'CPU')
            observation = dict(schema=1, stage='before_batch_enqueue', runtime=runtime,
                model=dict(status='local_file_matched', model_id=request.model_id, sha256=ref.sha256,
                           size_bytes=ref.size_bytes, revision=ref.revision, license_id=ref.license_id))
            ids = store.enqueue_verified_batch(request, observation=observation)
            png = BytesIO()
            Image.new('RGB', (1024, 1024)).save(png, format='PNG')
            for job in ids:
                self.assertEqual(store.claim_next()['id'], job)
                prompt = str(uuid.uuid4())
                store.bind_prompt(job, prompt)
                row = store.get(job)
                path = outputs.save(job, png.getvalue(), dict(job_id=job, batch_id=row['batch_id'],
                    prompt_id=prompt, request=asdict(row['request']), created_at=row['created_at'],
                    observation=row['observation']))
                store.mark_completed(job, str(path))
            before = db.read_bytes()
            result = review_batch(root, images, first_seed=42)
            self.assertEqual(result['status'], 'batch_files_consistent_only')
            self.assertEqual([j['job_id'] for j in result['jobs']], ids)
            self.assertEqual(db.read_bytes(), before)
            self.assertFalse(result['serial_execution_verified'])
            sidecar = root / 'jobs.db-wal'
            sidecar.write_bytes(b'fixture')
            with self.assertRaises(ValueError):
                review_batch(root, images, first_seed=42)
            self.assertEqual(sidecar.read_bytes(), b'fixture')
            sidecar.unlink()
            thumb = images / ids[0] / 'thumbnail.png'
            thumb.write_bytes(b'corrupted fixture')
            with self.assertRaises(ValueError):
                review_batch(root, images, first_seed=42)
            self.assertEqual(db.read_bytes(), before)
            self.assertEqual(thumb.read_bytes(), b'corrupted fixture')
