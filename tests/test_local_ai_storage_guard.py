"""Real filesystem fixtures; no physical drive or engine is assumed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from studio.local_ai.storage_guard import DirectoryIdentity, StagedOutput


class StorageGuardTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / '한글 output'
        self.root.mkdir()
        self.guard = DirectoryIdentity(self.root)

    def replace_root(self):
        old = self.base / 'old output'
        self.root.rename(old)
        self.root.mkdir()
        return old

    def test_identity_survives_normal_writes(self):
        (self.root / 'file').write_bytes(b'data')
        self.guard.check()

    def test_root_replacement_detected(self):
        self.replace_root()
        with self.assertRaises(OSError):
            self.guard.check()
        with self.assertRaises(OSError):
            with StagedOutput(self.guard):
                self.fail('Must not enter replacement root')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_missing_root_not_recreated(self):
        self.root.rmdir()
        with self.assertRaises(OSError):
            self.guard.check()
        self.assertFalse(self.root.exists())

    def test_publish_and_preserve_files(self):
        with StagedOutput(self.guard) as stage:
            stage.write('image.png', b'original')
            stage.write('manifest.json', b'metadata')
            self.assertTrue(stage.publish(self.root / 'job'))
        self.assertEqual((self.root / 'job' / 'image.png').read_bytes(), b'original')
        self.assertEqual([p.name for p in self.root.iterdir()], ['job'])

    def test_collision_preserves_existing_and_cleans_owned_stage(self):
        target = self.root / 'job'
        target.mkdir()
        with StagedOutput(self.guard) as stage:
            stage.write('image.png', b'new')
            self.assertFalse(stage.publish(target))
        self.assertEqual(list(target.iterdir()), [])
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_rename_failure_cleans_owned_stage(self):
        with self.assertRaises(OSError):
            with StagedOutput(self.guard) as stage:
                stage.write('image.png', b'data')
                with patch('studio.local_ai.storage_guard.os.rename', side_effect=OSError('disk disconnected')):
                    stage.publish(self.root / 'job')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_root_replaced_during_write_refuses_publish_and_cleanup(self):
        with self.assertRaises(OSError):
            with StagedOutput(self.guard) as stage:
                stage.write('image.png', b'original')
                old = self.replace_root()
                replacement = self.root / stage.path.name
                replacement.mkdir()
                (replacement / 'keep').write_bytes(b'foreign')
                stage.write('manifest.json', b'no')
        self.assertEqual((replacement / 'keep').read_bytes(), b'foreign')
        self.assertEqual((old / stage.path.name / 'image.png').read_bytes(), b'original')
        self.assertFalse((self.root / 'job').exists())

    def test_stage_replaced_refuses_publish_and_cleanup(self):
        with self.assertRaises(OSError):
            with StagedOutput(self.guard) as stage:
                stage.write('image.png', b'original')
                moved = self.root / 'moved'
                stage.path.rename(moved)
                stage.path.mkdir()
                (stage.path / 'keep').write_bytes(b'foreign')
                stage.publish(self.root / 'job')
        self.assertEqual((stage.path / 'keep').read_bytes(), b'foreign')
        self.assertEqual((moved / 'image.png').read_bytes(), b'original')
        self.assertFalse((self.root / 'job').exists())

    def test_invalid_names_and_destination_refused(self):
        with StagedOutput(self.guard) as stage:
            with self.assertRaises(ValueError):
                stage.write('../outside', b'no')
            with self.assertRaises(ValueError):
                stage.publish(self.base / 'outside')
        self.assertFalse((self.base / 'outside').exists())
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
