import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

from studio.local_ai.frozen_notices import stage_notices, verify_notices


class FrozenNoticesTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.run = self.root / 'run'
        self.run.mkdir()
        self.name = 'pillow-13.0.0.dist-info/licenses/LICENSE'
        self.data = b'fixture notice\n'
        self.source = self.root / self.name
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(self.data)
        self.evidence = {'Pillow': {'license_files': {'status': 'observed', 'files': [
            {'path': self.name, 'size_bytes': len(self.data),
             'sha256': hashlib.sha256(self.data).hexdigest()}]}}}
        self.lookup = lambda _: SimpleNamespace(locate_file=lambda _: self.root)

    def stage(self):
        return stage_notices(self.run, self.evidence, lookup=self.lookup)

    def archive(self, members):
        return SimpleNamespace(toc={n: (0, len(b), len(b), 0, 'x') for n, b in members.items()},
                               extract=members.__getitem__)

    def test_exact_bytes_staged_and_verified(self):
        args, expected = self.stage()
        name = 'third_party_notices/' + self.name
        self.assertEqual(expected[name], self.evidence['Pillow']['license_files']['files'][0]['sha256'])
        staged = self.run / 'notice-stage' / self.name
        self.assertEqual(staged.read_bytes(), self.data)
        self.assertEqual(args, ['--add-data', f'{staged}:third_party_notices/{Path(self.name).parent.as_posix()}'])
        self.assertEqual(verify_notices(self.archive({name: self.data}), expected), expected)

    def test_changed_source_rejected(self):
        self.source.write_bytes(b'changed notice')
        with self.assertRaises(ValueError):
            self.stage()

    def test_missing_inventory_rejected(self):
        self.evidence['Pillow']['license_files'] = {'status': 'inventory_unavailable', 'files': []}
        with self.assertRaises(ValueError):
            self.stage()

    def test_unsafe_or_duplicate_path_rejected(self):
        row = self.evidence['Pillow']['license_files']['files'][0]
        for bad in ('../LICENSE', 'x.dist-info/licenses/../LICENSE', 'x.dist-info/licenses/C:bad'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                row['path'] = bad
                self.stage()
        row['path'] = self.name
        self.evidence['Other'] = self.evidence['Pillow']
        with self.assertRaises(ValueError):
            self.stage()

    def test_missing_changed_or_extra_archive_notice_rejected(self):
        _, expected = self.stage()
        name = next(iter(expected))
        for members in ({}, {name: b'corrupt'}, {name: self.data, name.upper(): self.data},
                        {name: self.data, 'third_party_notices/unexpected': b'x'}):
            with self.subTest(members=members), self.assertRaises(ValueError):
                verify_notices(self.archive(members), expected)
