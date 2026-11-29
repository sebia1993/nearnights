import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from studio.local_ai.source_evidence import source_evidence


class SourceEvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.git('init', '-q')
        self.git('config', 'user.name', 'QA')
        self.git('config', 'user.email', 'qa@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        (self.root / 'app.py').write_text('original\n', encoding='utf-8')
        self.git('add', 'app.py')
        self.git('commit', '-qm', 'fixture')
        self.sha = self.git('rev-parse', 'HEAD').strip()

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], text=True)

    def test_clean_exact_checkout(self):
        proof = source_evidence(self.root, self.sha)
        self.assertEqual(proof['source_sha'], self.sha)
        self.assertIs(proof['checkout_clean'], True)
        self.assertIn('app_python', proof['host'])
        self.assertNotIn('hostname', proof['host'])

    def test_wrong_or_abbreviated_sha_rejected(self):
        for sha in ('a' * 40, self.sha[:8], None):
            with self.subTest(sha=sha), self.assertRaises(ValueError):
                source_evidence(self.root, sha)

    def test_modified_tracked_file_rejected(self):
        (self.root / 'app.py').write_text('modified\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            source_evidence(self.root, self.sha)

    def test_untracked_file_rejected(self):
        (self.root / 'extra.py').write_text('extra\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            source_evidence(self.root, self.sha)

    def test_nested_directory_not_repository_root(self):
        nested = self.root / 'nested'
        nested.mkdir()
        with self.assertRaises(ValueError):
            source_evidence(nested, self.sha)
