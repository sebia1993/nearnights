"""Result access uses real PNG fixtures with an injected verified-store adapter."""
from dataclasses import dataclass, asdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import gc
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image
from studio.local_ai.results import preview_result, export_result, show_preview


@dataclass
class Request:
    model_id: str = 'base.safetensors'
    seed: int = 42
    width: int = 512
    height: int = 512


class ResultTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / 'image.png'
        self.image = Image.new('RGB', (512, 512), 'blue')
        self.image.save(self.path)
        self.raw = self.path.read_bytes()
        self.job = dict(id='job', batch_id='batch', prompt_id='prompt', status='completed',
                        created_at='time', request=Request(), output_path=str(self.path))
        self.manifest = dict(job_id='job', batch_id='batch', prompt_id='prompt', created_at='time',
                             request=asdict(self.job['request']), sha256=sha256(self.raw).hexdigest())
        self.store = SimpleNamespace(get=lambda _: self.job)
        self.outputs = SimpleNamespace(read=lambda _: (self.manifest, self.image.copy()), _check_root=lambda: None)

    def test_preview_is_bounded_and_retains_identity(self):
        result = preview_result(self.store, self.outputs, 'job')
        self.assertEqual((result.job_id, result.model_id, result.seed, result.width, result.height), ('job', 'base.safetensors', 42, 512, 512))
        with Image.open(BytesIO(result.png)) as image:
            self.assertEqual(image.size, (320, 320))
            image.load()
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_noncompleted_or_wrong_ledger_record_rejected(self):
        for status in ('queued', 'running', 'cancelled', 'unknown', 'failed'):
            self.job['status'] = status
            with self.assertRaises(ValueError):
                preview_result(self.store, self.outputs, 'job')
        self.job['status'] = 'completed'
        with self.assertRaises(ValueError):
            preview_result(self.store, self.outputs, 'foreign')
        self.manifest['prompt_id'] = 'foreign'
        with self.assertRaises(ValueError):
            export_result(self.store, self.outputs, 'job', self.root / 'new.png')
        self.assertFalse((self.root / 'new.png').exists())

    def test_png_export_is_exact_and_exclusive(self):
        dest = self.root / '한글 복사.png'
        self.assertEqual(export_result(self.store, self.outputs, 'job', dest), dest)
        self.assertEqual(dest.read_bytes(), self.raw)
        with self.assertRaises(FileExistsError):
            export_result(self.store, self.outputs, 'job', dest)
        self.assertEqual(dest.read_bytes(), self.raw)

    def test_jpeg_export_and_invalid_extension(self):
        dest = self.root / 'copy.jpg'
        export_result(self.store, self.outputs, 'job', dest)
        with Image.open(dest) as image:
            self.assertEqual((image.format, image.size), ('JPEG', (512, 512)))
        with self.assertRaises(ValueError):
            export_result(self.store, self.outputs, 'job', self.root / 'bad.exe')
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_changed_original_never_exports(self):
        self.path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            export_result(self.store, self.outputs, 'job', self.root / 'copy.png')
        self.assertFalse((self.root / 'copy.png').exists())

    def test_write_failure_does_not_delete_replacement(self):
        dest = self.root / 'copy.png'
        backup = self.root / 'old.png'
        def replace(stream, _):
            stream.close()
            dest.rename(backup)
            dest.write_bytes(b'other')
            raise OSError('write failure')
        with patch('studio.local_ai.results._write_payload', side_effect=replace):
            with self.assertRaises(OSError):
                export_result(self.store, self.outputs, 'job', dest)
        self.assertEqual(dest.read_bytes(), b'other')

    def test_preview_window_uses_in_memory_image(self):
        root = tk.Tk()
        # LIFO cleanup: destroy first, then collect on the Tk owner thread.
        self.addCleanup(gc.collect)
        self.addCleanup(root.destroy)
        root.withdraw()
        result = preview_result(self.store, self.outputs, 'job')
        window = show_preview(root, result)
        self.assertTrue(window.winfo_exists())
        self.assertIsNotNone(window._preview_image)
        self.assertIn('job', window.title())
        window.destroy()


if __name__ == '__main__':
    unittest.main()
