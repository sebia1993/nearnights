import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from studio.local_ai.native_notices import observe_native_notices, stage_native_notices


class NativeNoticeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'notices'
        self.root.mkdir()
        self.run = Path(self.temp.name) / 'run'
        self.run.mkdir()
        (self.run / 'notice-stage').mkdir()
        self.data = {'LICENSE.openssl-3.txt': b'Apache fixture\n', 'LICENSE.sqlite.txt': b'SQLite fixture\n'}
        self.pins = {name: (len(data), hashlib.sha1(b'blob %d\0' % len(data) + data, usedforsecurity=False).hexdigest())
                     for name, data in self.data.items()}
        patcher = patch('studio.local_ai.native_notices.PINS', self.pins)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, data in self.data.items():
            (self.root / name).write_bytes(data)

    def test_exact_bytes_staged_and_hashes_returned(self):
        observed = observe_native_notices(self.root)
        self.assertEqual(observed, self.data)
        args, expected = stage_native_notices(self.run, observed)
        self.assertEqual(len(args), 4)
        for name, data in self.data.items():
            path = self.run / 'notice-stage' / 'native-python' / name
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(expected['third_party_notices/native-python/' + name], hashlib.sha256(data).hexdigest())
        with self.assertRaises(FileExistsError):
            stage_native_notices(self.run, observed)

    def test_missing_and_modified_rejected(self):
        path = self.root / 'LICENSE.openssl-3.txt'
        path.unlink()
        with self.assertRaises((OSError, ValueError)):
            observe_native_notices(self.root)
        path.write_bytes(b'X' * len(self.data[path.name]))
        with self.assertRaises(ValueError):
            observe_native_notices(self.root)

    def test_redirected_notice_rejected(self):
        path = self.root / 'LICENSE.openssl-3.txt'
        outside = self.root.parent / 'replacement.txt'
        outside.write_bytes(self.data[path.name])
        path.unlink()
        try:
            path.symlink_to(outside)
        except OSError:
            self.skipTest('symlinks unavailable')
        with self.assertRaises(ValueError):
            observe_native_notices(self.root)

    def test_incomplete_or_changed_snapshot_rejected_before_staging(self):
        for snapshot in ({}, {**self.data, 'LICENSE.other.txt': b'x'},
                         {**self.data, 'LICENSE.sqlite.txt': b'wrong'}):
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                stage_native_notices(self.run, snapshot)
        self.assertFalse((self.run / 'notice-stage' / 'native-python').exists())
