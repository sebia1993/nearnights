"""Output persistence tests use real, fully decoded PNG fixtures, never a GPU."""
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from PIL import Image
from studio.local_ai.outputs import OutputStore
from studio.local_ai.gallery import gallery_entries
from studio.local_ai.jobs import JobStore
from studio.local_ai.workflow import GenerationRequest


def png_bytes(size=(512, 512), color='blue'):
    stream = BytesIO()
    Image.new('RGB', size, color).save(stream, format='PNG')
    return stream.getvalue()


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / '한글 output'
        self.root.mkdir()
        self.store = OutputStore(self.root)
        self.job = uuid.uuid4().hex
        self.request = GenerationRequest('원문', 'blue chip', '', 'base.safetensors', 512, 512, 1, 7, 42, 1)
        self.metadata = {'job_id': self.job, 'batch_id': uuid.uuid4().hex,
                         'prompt_id': str(uuid.uuid4()), 'request': asdict(self.request),
                         'created_at': '2026-11-29T03:00:00+00:00'}
        self.png = png_bytes()

    def test_save_original_manifest_and_thumbnail(self):
        path = self.store.save(self.job, self.png, self.metadata)
        self.assertEqual(path, self.root.resolve() / self.job / 'image.png')
        self.assertEqual(path.read_bytes(), self.png)
        manifest = json.loads(path.with_name('manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['sha256'], sha256(self.png).hexdigest())
        self.assertEqual(manifest['request'], self.metadata['request'])
        self.assertEqual(manifest['sampler'], 'euler')
        self.assertEqual(manifest['status'], 'completed')
        with Image.open(self.store.thumbnail(path)) as img:
            self.assertEqual(img.size, (320, 320))
            img.load()

    def test_high_resolution_thumbnail_and_jpeg_preserve_original(self):
        meta = dict(self.metadata, request=dict(self.metadata['request'], width=1536, height=1024))
        png = png_bytes((1536, 1024))
        path = self.store.save(self.job, png, meta)
        with Image.open(self.store.thumbnail(path)) as image:
            self.assertEqual(image.size, (320, 213))
        export = self.root / 'export.jpg'
        self.assertEqual(self.store.export_jpeg(path, export), export.resolve())
        with Image.open(export) as image:
            self.assertEqual((image.format, image.size), ('JPEG', (1536, 1024)))
        with self.assertRaises(FileExistsError):
            self.store.export_jpeg(path, export)
        self.assertEqual(path.read_bytes(), png)

    def test_direct_jpeg_export_failed_sync_cleans_owned_file(self):
        path = self.store.save(self.job, self.png, self.metadata)
        dest = self.root / 'copy.jpg'
        with patch('studio.local_ai.export_io.os.fsync', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.export_jpeg(path, dest)
        self.assertFalse(dest.exists())
        self.assertEqual(path.read_bytes(), self.png)
        self.assertEqual(self.store.export_jpeg(path, dest), dest.resolve())

    def test_bad_png_or_wrong_dimensions_never_publish(self):
        for invalid in (b'\x89PNG\r\n\x1a\n', self.png[:-12], self.png + b'trailing', png_bytes((64, 64)), self.png[:40]+b'broken'+self.png[46:]):
            with self.subTest(length=len(invalid)), self.assertRaises(ValueError):
                self.store.save(self.job, invalid, self.metadata)
            self.assertEqual(list(self.root.iterdir()), [])

    def test_repeated_save_is_idempotent_and_never_overwrites(self):
        first = self.store.save(self.job, self.png, self.metadata)
        manifest = first.with_name('manifest.json').read_bytes()
        self.assertEqual(self.store.save(self.job, self.png, self.metadata), first)
        with self.assertRaises(FileExistsError):
            self.store.save(self.job, png_bytes(color='red'), self.metadata)
        with self.assertRaises(FileExistsError):
            self.store.save(self.job, self.png, dict(self.metadata, created_at='different'))
        self.assertEqual(first.read_bytes(), self.png)
        self.assertEqual(first.with_name('manifest.json').read_bytes(), manifest)

    def test_bad_job_id_or_metadata_never_writes(self):
        for jid, metadata in (('../outside', self.metadata), (self.job, dict(self.metadata, job_id=uuid.uuid4().hex)), (self.job, dict(self.metadata, request={})), (self.job, dict(self.metadata, filename='../outside'))):
            with self.subTest(jid=jid), self.assertRaises(ValueError):
                self.store.save(jid, self.png, metadata)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_storage_failure_cleans_staging_and_keeps_existing_folder(self):
        with patch('studio.local_ai.outputs.os.rename', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.store.save(self.job, self.png, self.metadata)
        self.assertEqual(list(self.root.iterdir()), [])
        self.root.rmdir()
        with self.assertRaises(OSError):
            self.store.save(self.job, self.png, self.metadata)
        self.assertFalse(self.root.exists())

    def test_low_disk_space_refuses_output(self):
        with patch('studio.local_ai.outputs.shutil.disk_usage') as usage:
            usage.return_value.free = 1
            with self.assertRaises(OSError):
                self.store.save(self.job, self.png, self.metadata)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_same_path_replacement_is_not_used_for_save_or_read(self):
        path = self.store.save(self.job, self.png, self.metadata)
        original = self.root.with_name('original output')
        self.root.rename(original)
        self.root.mkdir()
        with self.assertRaises(OSError):
            self.store.read(path)
        with self.assertRaises(OSError):
            self.store.save(self.job, self.png, self.metadata)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual((original / self.job / 'image.png').read_bytes(), self.png)

    def test_existing_output_tampering_is_detected(self):
        path = self.store.save(self.job, self.png, self.metadata)
        path.write_bytes(png_bytes(color='red'))
        with self.assertRaises(ValueError):
            self.store.thumbnail(path)
        with self.assertRaises(ValueError):
            self.store.export_jpeg(path, self.root / 'bad.jpg')
        self.assertFalse((self.root / 'bad.jpg').exists())

    def test_invalid_published_manifest_blocks_preview_export_and_recovery(self):
        path = self.store.save(self.job, self.png, self.metadata)
        manifest_path = path.with_name('manifest.json')
        original = manifest_path.read_bytes()
        value = json.loads(original)
        for raw in (json.dumps(dict(value, schema=True)),
                    json.dumps(dict(value, sampler='other')),
                    json.dumps(dict(value, saved_at='bad')),
                    json.dumps(value)[:-1] + ',"schema":1}'):
            with self.subTest(raw=raw):
                manifest_path.write_text(raw, encoding='utf-8')
                with self.assertRaises(ValueError):
                    self.store.thumbnail(path)
                with self.assertRaises(ValueError):
                    self.store.export_jpeg(path, self.root / 'bad.jpg')
                with self.assertRaises(ValueError):
                    self.store.save(self.job, self.png, self.metadata)
                self.assertFalse((self.root / 'bad.jpg').exists())
                self.assertEqual(path.read_bytes(), self.png)
        manifest_path.write_bytes(original)
        self.assertEqual(self.store.save(self.job, self.png, self.metadata), path)

    def test_gallery_only_reads_verified_completed_ledger_entries(self):
        ledger = JobStore(Path(self.temp.name) / 'jobs.db')
        job = ledger.enqueue(self.request)[0]
        row = ledger.claim_next()
        prompt_id = str(uuid.uuid4())
        ledger.bind_prompt(job, prompt_id)
        meta = dict(self.metadata, job_id=job, batch_id=row['batch_id'], prompt_id=prompt_id,
                    created_at=row['created_at'])
        path = self.store.save(job, self.png, meta)
        self.assertEqual(gallery_entries(ledger, self.store), [])
        ledger.mark_completed(job, str(path))
        entries = gallery_entries(ledger, self.store)
        self.assertEqual((entries[0].job_id, entries[0].image, entries[0].error), (job, path, None))
        manifest_path = path.with_name('manifest.json')
        original = manifest_path.read_bytes()
        changed = json.loads(original)
        changed['created_at'] = 'different'
        manifest_path.write_text(json.dumps(changed), encoding='utf-8')
        entries = gallery_entries(ledger, self.store)
        self.assertIsNone(entries[0].image)
        self.assertIsNone(entries[0].thumbnail)
        self.assertIsNotNone(entries[0].error)
        self.assertEqual(ledger.get(job)['status'], 'completed')
        self.assertEqual(path.read_bytes(), self.png)
        manifest_path.write_bytes(original)
        self.assertEqual(gallery_entries(ledger, self.store)[0].image, path)
        path.unlink()
        entries = gallery_entries(ledger, self.store)
        self.assertIsNotNone(entries[0].error)
        self.assertIsNone(entries[0].image)


if __name__ == '__main__':
    unittest.main()
