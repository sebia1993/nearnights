import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image
from studio.local_ai.smoke_review import review_cpu_smoke


class SmokeReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.job = 'a' * 32
        self.sha = 'b' * 40
        self.folder = self.root / 'images' / self.job
        self.folder.mkdir(parents=True)
        self.png = self.folder / 'image.png'
        Image.new('RGB', (512, 512)).save(self.png)
        self.thumbnail = self.folder / 'thumbnail.png'
        Image.new('RGB', (320, 320)).save(self.thumbnail)
        self.request = dict(width=512, height=512, steps=1, count=1, seed=0, cfg=7.0, model_id='base.safetensors')
        self.report = dict(schema=2, status='cpu_smoke_observation', job_id=self.job,
                           prompt_id='12345678-1234-1234-1234-123456789abc', request=self.request,
                           source=dict(source_sha=self.sha, checkout_clean=True, evidence_kind='local_git_observation'),
                           runtime=dict(profile='CPU'), model=dict(model_id='base.safetensors'),
                           output=dict(sha256=sha256(self.png.read_bytes()).hexdigest(), width=512, height=512),
                           gpu_verified=False, offline_verified=False)
        self.manifest = dict(schema=1, status='completed', job_id=self.job, prompt_id=self.report['prompt_id'],
                             request=self.request, sha256=self.report['output']['sha256'],
                             thumbnail_sha256=sha256(self.thumbnail.read_bytes()).hexdigest(),
                             observation=dict(schema=1, stage='before_enqueue', runtime=self.report['runtime'],
                                              model=dict(self.report['model'], status='local_file_matched')))
        self.write()

    def write(self):
        (self.root / 'cpu-smoke.json').write_text(json.dumps(self.report), encoding='utf-8')
        (self.folder / 'manifest.json').write_text(json.dumps(self.manifest), encoding='utf-8')

    def test_consistency_is_not_actual_hardware_attestation(self):
        result = review_cpu_smoke(self.root, self.sha)
        self.assertEqual(result['status'], 'files_consistent_only')
        self.assertFalse(result['actual_inference_verified'])
        self.assertFalse(result['gpu_verified'])
        self.assertFalse(result['offline_verified'])

    def test_wrong_source_and_job_traversal_rejected(self):
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, 'c' * 40)
        self.report['job_id'] = '../outside'
        self.write()
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, self.sha)

    def test_changed_image_and_manifest_rejected(self):
        self.manifest['prompt_id'] = 'other'
        self.write()
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, self.sha)
        self.manifest['prompt_id'] = self.report['prompt_id']
        self.write()
        self.png.write_bytes(self.png.read_bytes() + b'changed')
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, self.sha)

    def test_forged_gpu_flag_rejected(self):
        self.report['gpu_verified'] = True
        self.write()
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, self.sha)

    def test_bad_image_even_with_matching_hash_rejected(self):
        self.png.write_bytes(b'not an image')
        digest = sha256(self.png.read_bytes()).hexdigest()
        self.report['output']['sha256'] = self.manifest['sha256'] = digest
        self.write()
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, self.sha)

    def test_wrong_observation_rejected(self):
        self.manifest['observation']['model']['model_id'] = 'other.safetensors'
        self.write()
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, self.sha)
