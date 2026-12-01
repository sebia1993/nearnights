"""Gallery adapter must match the immutable completed ledger identity."""
from dataclasses import asdict, dataclass
from pathlib import Path
from types import SimpleNamespace
import unittest

from studio.local_ai.gallery import gallery_entries


@dataclass
class Request:
    seed: int = 42


class GalleryIdentityTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(id='job', batch_id='batch', prompt_id='prompt', status='completed',
                        created_at='2026-11-29T03:00:00+00:00', request=Request(),
                        output_path=str(Path('images') / 'job' / 'image.png'))
        self.manifest = dict(job_id='job', batch_id='batch', prompt_id='prompt',
                             created_at=self.row['created_at'], request=asdict(self.row['request']))
        self.store = SimpleNamespace(list_jobs=lambda: [self.row])
        self.outputs = SimpleNamespace(read=lambda _: (self.manifest, None))

    def entries(self):
        return gallery_entries(self.store, self.outputs)

    def test_matching_completed_record_is_visible(self):
        entry, = self.entries()
        self.assertEqual(entry.image, Path(self.row['output_path']))
        self.assertIsNone(entry.error)

    def test_changed_or_missing_timestamp_is_not_visible(self):
        original = self.manifest.copy()
        for changed in (dict(original, created_at='other'),
                        {k: v for k, v in original.items() if k != 'created_at'}):
            with self.subTest(changed=changed):
                self.manifest = changed
                entry, = self.entries()
                self.assertIsNone(entry.image)
                self.assertIsNone(entry.thumbnail)
                self.assertIsNotNone(entry.error)
                self.assertEqual(self.row['created_at'], original['created_at'])

    def test_noncompleted_record_remains_hidden(self):
        self.row['status'] = 'unknown'
        self.assertEqual(self.entries(), [])


if __name__ == '__main__':
    unittest.main()
