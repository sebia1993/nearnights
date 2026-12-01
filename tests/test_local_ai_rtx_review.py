import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image
from studio.local_ai.smoke_review import review_rtx_smoke, review_cpu_smoke


class RtxReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sha = 'b' * 40
        self.job = 'a' * 32
        self.folder = self.root / 'images' / self.job
        self.folder.mkdir(parents=True)
        self.png = self.folder / 'image.png'
        Image.new('RGB', (1024, 1024)).save(self.png)
        self.thumbnail = self.folder / 'thumbnail.png'
        Image.new('RGB', (320, 320)).save(self.thumbnail)
        self.report = dict(schema=2, status='rtx_smoke_observation', job_id=self.job,
                           prompt_id='12345678-1234-1234-1234-123456789abc',
                           request=dict(width=1024, height=1024, steps=20, count=1, seed=0, cfg=7.0, model_id='base.safetensors'),
                           source=dict(source_sha=self.sha, checkout_clean=True, evidence_kind='local_git_observation'),
                           runtime=dict(profile='GPU', devices=[dict(type='cuda', name='NVIDIA GeForce RTX 4060')]),
                           model=dict(model_id='base.safetensors'),
                           output=dict(sha256=sha256(self.png.read_bytes()).hexdigest(), width=1024, height=1024),
                           gpu_verified=False, offline_verified=False)
        self.write()

    def write(self):
        report = self.report
        manifest = dict(schema=1, status='completed', job_id=self.job, prompt_id=report['prompt_id'],
                        request=report['request'], sha256=report['output']['sha256'],
                        thumbnail_sha256=sha256(self.thumbnail.read_bytes()).hexdigest(),
                        observation=dict(schema=1, stage='before_enqueue', runtime=report['runtime'],
                                         model=dict(report['model'], status='local_file_matched')))
        (self.root / 'rtx-smoke.json').write_text(json.dumps(report), encoding='utf-8')
        (self.folder / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

    def test_consistent_bundle_is_not_hardware_proof(self):
        result = review_rtx_smoke(self.root, self.sha)
        self.assertEqual(result['status'], 'files_consistent_only')
        for field in ('actual_inference_verified', 'gpu_verified', 'offline_verified', 'release_verified'):
            self.assertIs(result[field], False)

    def test_wrong_device_even_when_manifest_matches(self):
        for device in (dict(type='cuda', name='NVIDIA GTX 1660'), dict(type='xpu', name='NVIDIA RTX'), None):
            with self.subTest(device=device):
                self.report['runtime']['devices'] = [device]
                self.write()
                with self.assertRaises(ValueError):
                    review_rtx_smoke(self.root, self.sha)

    def test_cpu_mode_cannot_accept_rtx_report(self):
        (self.root / 'rtx-smoke.json').rename(self.root / 'cpu-smoke.json')
        with self.assertRaises(ValueError):
            review_cpu_smoke(self.root, self.sha)

    def test_wrong_settings_rejected(self):
        self.report['request']['steps'] = 1
        self.write()
        with self.assertRaises(ValueError):
            review_rtx_smoke(self.root, self.sha)

    def test_wrong_png_dimensions_even_with_matching_digest(self):
        Image.new('RGB', (512, 512)).save(self.png)
        self.report['output']['sha256'] = sha256(self.png.read_bytes()).hexdigest()
        self.write()
        with self.assertRaises(ValueError):
            review_rtx_smoke(self.root, self.sha)

    def test_forged_pass_flag_rejected(self):
        self.report['gpu_verified'] = True
        self.write()
        with self.assertRaises(ValueError):
            review_rtx_smoke(self.root, self.sha)
