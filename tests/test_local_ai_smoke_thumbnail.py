"""CPU and RTX evidence review must validate the actual thumbnail, not just the original."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
from studio.local_ai.smoke_review import review_cpu_smoke, review_rtx_smoke


class SmokeThumbnailTests(unittest.TestCase):
    def bundle(self, rtx):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        kind, size, steps, profile = ('rtx', 1024, 20, 'GPU') if rtx else ('cpu', 512, 1, 'CPU')
        job, source_sha = 'a' * 32, 'b' * 40
        folder = root / 'images' / job
        folder.mkdir(parents=True)
        original = folder / 'image.png'
        thumbnail = folder / 'thumbnail.png'
        Image.new('RGB', (size, size), 'blue').save(original)
        Image.new('RGB', (320, 320), 'blue').save(thumbnail)
        request = dict(width=size, height=size, steps=steps, count=1, seed=0, cfg=7, model_id='base.safetensors')
        report = dict(schema=2, status=f'{kind}_smoke_observation', job_id=job,
                      prompt_id='12345678-1234-1234-1234-123456789abc', request=request,
                      source=dict(source_sha=source_sha, checkout_clean=True, evidence_kind='local_git_observation'),
                      runtime=dict(profile=profile, devices=[dict(type='cuda', name='NVIDIA RTX 4060')]),
                      model=dict(model_id='base.safetensors'),
                      output=dict(sha256=sha256(original.read_bytes()).hexdigest(), width=size, height=size),
                      gpu_verified=False, offline_verified=False)
        manifest = dict(schema=1, status='completed', job_id=job, prompt_id=report['prompt_id'],
                        request=request, sha256=report['output']['sha256'],
                        thumbnail_sha256=sha256(thumbnail.read_bytes()).hexdigest(),
                        observation=dict(schema=1, stage='before_enqueue', runtime=report['runtime'],
                                         model=dict(report['model'], status='local_file_matched')))
        (root / f'{kind}-smoke.json').write_text(json.dumps(report), encoding='utf-8')
        manifest_path = folder / 'manifest.json'
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        review = review_rtx_smoke if rtx else review_cpu_smoke
        return lambda: review(root, source_sha), thumbnail, manifest_path, manifest

    def test_valid_thumbnail_digest_is_reported_without_hardware_claim(self):
        for rtx in (False, True):
            with self.subTest(rtx=rtx):
                review, _, _, manifest = self.bundle(rtx)
                result = review()
                self.assertEqual(result['thumbnail_sha256'], manifest['thumbnail_sha256'])
                self.assertFalse(result['actual_inference_verified'])
                self.assertFalse(result['release_verified'])

    def test_missing_thumbnail_is_rejected(self):
        for rtx in (False, True):
            with self.subTest(rtx=rtx):
                review, thumbnail, _, _ = self.bundle(rtx)
                thumbnail.unlink()
                with self.assertRaises(ValueError):
                    review()

    def test_changed_thumbnail_is_rejected(self):
        for rtx in (False, True):
            with self.subTest(rtx=rtx):
                review, thumbnail, _, _ = self.bundle(rtx)
                Image.new('RGB', (320, 320), 'red').save(thumbnail)
                with self.assertRaises(ValueError):
                    review()

    def test_invalid_thumbnail_even_with_matching_hash_is_rejected(self):
        for rtx in (False, True):
            for mode in ('invalid', 'oversize', 'trailing'):
                with self.subTest(rtx=rtx, mode=mode):
                    review, thumbnail, manifest_path, manifest = self.bundle(rtx)
                    if mode == 'invalid':
                        thumbnail.write_bytes(b'not an image')
                    elif mode == 'oversize':
                        Image.new('RGB', (321, 320), 'blue').save(thumbnail)
                    else:
                        thumbnail.write_bytes(thumbnail.read_bytes() + b'trailing')
                    manifest['thumbnail_sha256'] = sha256(thumbnail.read_bytes()).hexdigest()
                    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        review()

    def test_missing_thumbnail_digest_is_rejected(self):
        for rtx in (False, True):
            with self.subTest(rtx=rtx):
                review, _, manifest_path, manifest = self.bundle(rtx)
                del manifest['thumbnail_sha256']
                manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
                with self.assertRaises(ValueError):
                    review()
