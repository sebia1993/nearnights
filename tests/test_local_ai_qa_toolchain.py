import hashlib
import io
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest

from studio.local_ai.qa_toolchain import verify_and_extract, validate_versions


class ToolchainTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / 'python.tar.gz'
        self.dest = self.root / 'extract'
        self.dest.mkdir()

    def write_archive(self, name='python/python.exe'):
        with tarfile.open(self.archive, 'w:gz') as tf:
            data = b'fixture, not executable'
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            tf.addfile(entry, io.BytesIO(data))
        raw = self.archive.read_bytes()
        return len(raw), hashlib.sha256(raw).hexdigest()

    def test_verified_bytes_extract(self):
        size, digest = self.write_archive()
        verify_and_extract(self.archive, self.dest, size, digest)
        self.assertEqual((self.dest / 'python/python.exe').read_bytes(), b'fixture, not executable')

    def test_mismatch_never_extracts(self):
        size, digest = self.write_archive()
        for n, h in ((size+1, digest), (size, '0'*64)):
            with self.subTest(size=n, digest=h), self.assertRaises(ValueError):
                verify_and_extract(self.archive, self.dest, n, h)
            self.assertEqual(list(self.dest.iterdir()), [])

    def test_even_verified_archive_rejects_unsafe_path(self):
        for name in ('python/../../escape', 'C:/escape', 'python\\escape', '/escape'):
            size, digest = self.write_archive(name)
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify_and_extract(self.archive, self.dest, size, digest)
            self.assertEqual(list(self.dest.iterdir()), [])

    def test_pinned_runtime_and_mismatches(self):
        good = ((3, 12, 16), (3, 5, 10), '3.54.1', '8.6.15', 'win32', 'AMD64', 8)
        validate_versions(*good)
        for index, value in enumerate(((3,12,10), (3,0,16), '3.49.1', '9.0.4', 'linux', 'ARM64', 4)):
            bad = list(good)
            bad[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate_versions(*bad)

    def test_runtime_mismatch_reports_every_observed_field(self):
        with self.assertRaises(ValueError) as caught:
            validate_versions((3, 12, 16), (3, 0, 16), '3.54.1', '8.6.13', 'win32', 'AMD64', 8)
        message = str(caught.exception)
        self.assertIn('OpenSSL expected (3, 5, 10), observed (3, 0, 16)', message)
        self.assertIn("Tcl expected '8.6.15', observed '8.6.13'", message)
        self.assertNotIn('SQLite expected', message)
