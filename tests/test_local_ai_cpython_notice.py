import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from studio.local_ai.cpython_notice import observe_cpython_notice, stage_cpython_notice


class CPythonNoticeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / 'python'
        self.base.mkdir()
        self.run = self.root / 'run'
        (self.run / 'notice-stage').mkdir(parents=True)
        self.notice = self.base / 'LICENSE.txt'
        self.data = b'fixture CPython notice\r\n'
        self.notice.write_bytes(self.data)

    def test_exact_installed_bytes_and_archive_path(self):
        observed = observe_cpython_notice(self.base)
        self.assertEqual(observed, self.data)
        args, expected = stage_cpython_notice(self.run, observed)
        target = self.run / 'notice-stage' / 'cpython' / 'LICENSE.txt'
        self.assertEqual(target.read_bytes(), self.data)
        self.assertEqual(args, ['--add-data', f'{target}:third_party_notices/cpython'])
        self.assertEqual(expected, {'third_party_notices/cpython/LICENSE.txt': hashlib.sha256(self.data).hexdigest()})
        self.assertEqual(observe_cpython_notice(self.base), observed)

    def test_missing_empty_or_oversized_notice_rejected(self):
        self.notice.unlink()
        with self.assertRaises(ValueError):
            observe_cpython_notice(self.base)
        for data in (b'', b'x' * (2 * 1024 * 1024 + 1)):
            self.notice.write_bytes(data)
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                observe_cpython_notice(self.base)

    def test_redirected_notice_rejected(self):
        with patch.object(Path, 'is_symlink', return_value=True):
            with self.assertRaises(ValueError):
                observe_cpython_notice(self.base)

    def test_changed_notice_detectable_and_duplicate_staging_rejected(self):
        observed = observe_cpython_notice(self.base)
        stage_cpython_notice(self.run, observed)
        self.notice.write_bytes(b'changed')
        self.assertNotEqual(observe_cpython_notice(self.base), observed)
        with self.assertRaises(FileExistsError):
            stage_cpython_notice(self.run, observed)
        for data in (b'', b'x' * (2 * 1024 * 1024 + 1), 'not bytes'):
            with self.subTest(data_type=type(data)), self.assertRaises(ValueError):
                stage_cpython_notice(self.run, data)
