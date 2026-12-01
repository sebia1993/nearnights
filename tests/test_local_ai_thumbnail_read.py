"""Published thumbnails must be bounded, decodable PNGs, not just matching hashes."""
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
import uuid

from PIL import Image
from studio.local_ai.outputs import OutputStore
from studio.local_ai.workflow import GenerationRequest


def png(size):
    stream = BytesIO()
    Image.new('RGB', size, 'blue').save(stream, format='PNG')
    return stream.getvalue()


class ThumbnailReadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / '한글 output'
        self.root.mkdir()
        self.store = OutputStore(self.root)

    def publish(self, size=(512, 512)):
        job = uuid.uuid4().hex
        request = GenerationRequest('original', 'blue', '', 'base.safetensors', *size)
        metadata = dict(job_id=job, batch_id=uuid.uuid4().hex, prompt_id=str(uuid.uuid4()),
                        request=asdict(request), created_at='2026-11-29T03:00:00+00:00')
        original = png(size)
        return self.store.save(job, original, metadata), original, metadata

    def replace_thumbnail(self, path, content):
        thumb = path.with_name('thumbnail.png')
        thumb.write_bytes(content)
        manifest_path = path.with_name('manifest.json')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['thumbnail_sha256'] = sha256(content).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        return thumb

    def test_normal_square_landscape_and_portrait(self):
        for size, expected in (((512, 512), (320, 320)), ((1536, 1024), (320, 213)),
                               ((832, 1216), (219, 320))):
            with self.subTest(size=size):
                path, original, metadata = self.publish(size)
                _, image = self.store.read(path)
                self.assertEqual(image.size, size)
                with Image.open(self.store.thumbnail(path)) as thumb:
                    self.assertEqual(thumb.size, expected)
                self.assertEqual(self.store.save(metadata['job_id'], original, metadata), path)
                self.assertEqual(path.read_bytes(), original)

    def test_matching_hash_does_not_allow_malformed_png(self):
        normal = png((320, 320))
        for invalid in (b'not a PNG', normal[:-12], normal + b'extra',
                        normal[:40] + b'broken' + normal[46:]):
            with self.subTest(length=len(invalid)):
                path, original, metadata = self.publish()
                thumb = self.replace_thumbnail(path, invalid)
                with self.assertRaises(ValueError):
                    self.store.read(path)
                with self.assertRaises(ValueError):
                    self.store.save(metadata['job_id'], original, metadata)
                with self.assertRaises(ValueError):
                    self.store.export_jpeg(path, self.root / 'bad.jpg')
                self.assertFalse((self.root / 'bad.jpg').exists())
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(thumb.read_bytes(), invalid)

    def test_matching_hash_does_not_allow_wrong_aspect_or_size(self):
        for size, wrong in (((512, 512), (319, 320)), ((1536, 1024), (320, 320)),
                            ((832, 1216), (320, 219))):
            with self.subTest(size=size, wrong=wrong):
                path, _, _ = self.publish(size)
                self.replace_thumbnail(path, png(wrong))
                with self.assertRaises(ValueError):
                    self.store.thumbnail(path)

    def test_thumbnail_byte_limit_and_existing_hash_protection(self):
        path, _, _ = self.publish()
        thumb = self.replace_thumbnail(path, png((320, 320)) + b'x' * (2 * 1024 * 1024))
        with self.assertRaisesRegex(ValueError, 'exceeds limit'):
            self.store.read(path)
        self.replace_thumbnail(path, png((320, 320)))
        thumb.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            self.store.read(path)
        thumb.unlink()
        with self.assertRaises(ValueError):
            self.store.read(path)


if __name__ == '__main__':
    unittest.main()
