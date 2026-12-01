import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from studio.local_ai.export_io import write_exclusive
from studio.local_ai.storage_guard import DirectoryIdentity


class ExportIOTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'out'
        self.root.mkdir()
        self.guard = DirectoryIdentity(self.root)
        self.dest = self.root / '한글.png'

    def test_success_and_existing_file_are_exclusive(self):
        self.assertEqual(write_exclusive(self.guard, self.dest, b'first'), self.dest)
        with self.assertRaises(FileExistsError):
            write_exclusive(self.guard, self.dest, b'other')
        self.assertEqual(self.dest.read_bytes(), b'first')

    def test_failed_write_removes_only_owned_file(self):
        def fail(stream, payload):
            stream.write(payload[:1])
            raise OSError('disk full')
        with self.assertRaises(OSError):
            write_exclusive(self.guard, self.dest, b'first', writer=fail)
        self.assertFalse(self.dest.exists())

    def test_file_replaced_during_failure_is_preserved(self):
        backup = self.root / 'original.png'
        def replace(stream, payload):
            stream.close()
            self.dest.rename(backup)
            self.dest.write_bytes(b'unrelated')
            raise OSError('write failed')
        with self.assertRaises(OSError):
            write_exclusive(self.guard, self.dest, b'first', writer=replace)
        self.assertEqual(self.dest.read_bytes(), b'unrelated')
        self.assertTrue(backup.exists())

    def test_remounted_directory_is_never_cleaned(self):
        backup = self.root.with_name('old')
        def replace(stream, payload):
            stream.close()
            self.root.rename(backup)
            self.root.mkdir()
            self.dest.write_bytes(b'unrelated')
            raise OSError('write failed')
        with self.assertRaises(OSError):
            write_exclusive(self.guard, self.dest, b'first', writer=replace)
        self.assertEqual(self.dest.read_bytes(), b'unrelated')
        self.assertTrue((backup / self.dest.name).exists())

    def test_unavailable_handle_identity_never_deletes(self):
        with patch('studio.local_ai.export_io.os.fstat', side_effect=OSError('identity unavailable')):
            with self.assertRaises(OSError):
                write_exclusive(self.guard, self.dest, b'first')
        self.assertTrue(self.dest.exists())
        self.assertEqual(self.dest.read_bytes(), b'')

    def test_wrong_parent_is_rejected_before_create(self):
        outside = self.root.parent / 'outside.png'
        with self.assertRaises(ValueError):
            write_exclusive(self.guard, outside, b'first')
        self.assertFalse(outside.exists())
