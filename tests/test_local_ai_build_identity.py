import tempfile
import unittest
from pathlib import Path

from studio.local_ai.build_identity import (
    IDENTITY_FILE, write_build_identity, read_build_identity,
)


class BuildIdentityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sha = 'a' * 40

    def test_exact_round_trip(self):
        path = write_build_identity(self.root, self.sha)
        self.assertEqual(path, self.root / IDENTITY_FILE)
        self.assertEqual(path.read_bytes(), (self.sha + '\n').encode('ascii'))
        self.assertEqual(read_build_identity(self.root, self.sha), self.sha)
        self.assertEqual(read_build_identity(self.root), self.sha)

    def test_wrong_expected_sha_rejected(self):
        write_build_identity(self.root, self.sha)
        for wrong in ('b' * 40, 'A' * 40, 'a' * 39, ''):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                read_build_identity(self.root, wrong)

    def test_missing_or_malformed_resource_rejected(self):
        with self.assertRaises(ValueError):
            read_build_identity(self.root)
        path = self.root / IDENTITY_FILE
        for raw in (b'', b'a' * 40, b'A' * 40 + b'\n', b'a' * 40 + b'\nextra', b'\xff' * 41, b'a' * 100000):
            path.write_bytes(raw)
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                read_build_identity(self.root)

    def test_no_overwrite_or_invalid_write(self):
        for wrong in (None, 'x' * 40, 'a' * 39, 'a' * 40 + '\n'):
            with self.assertRaises(ValueError):
                write_build_identity(self.root, wrong)
        self.assertFalse((self.root / IDENTITY_FILE).exists())
        path = write_build_identity(self.root, self.sha)
        with self.assertRaises(FileExistsError):
            write_build_identity(self.root, 'b' * 40)
        self.assertEqual(read_build_identity(self.root), self.sha)
