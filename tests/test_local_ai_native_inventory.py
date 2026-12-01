import hashlib
import unittest

from studio.local_ai.native_inventory import native_inventory


class FakeArchive:
    def __init__(self, entries):
        self.entries = entries
        self.toc = {name: (0, len(data), len(data), 0, kind)
                    for name, (kind, data) in entries.items()}
        self.extracted = []

    def extract(self, name):
        self.extracted.append(name)
        return self.entries[name][1]


class NativeInventoryTests(unittest.TestCase):
    def test_native_bytes_and_relative_names_only(self):
        archive = FakeArchive({'PIL\\_imaging.pyd': ('b', b'extension'),
                               'zlib.dll': ('x', b'dll'),
                               'other_binary': ('b', b'other'),
                               'PYZ.pyz': ('z', b'code'),
                               'runtime.lock.json': ('x', b'json')})
        result = native_inventory(archive)
        self.assertEqual(result, [
            {'name': 'other_binary', 'size_bytes': 5, 'sha256': hashlib.sha256(b'other').hexdigest()},
            {'name': 'PIL/_imaging.pyd', 'size_bytes': 9, 'sha256': hashlib.sha256(b'extension').hexdigest()},
            {'name': 'zlib.dll', 'size_bytes': 3, 'sha256': hashlib.sha256(b'dll').hexdigest()},
        ])
        self.assertNotIn('PYZ.pyz', archive.extracted)
        self.assertNotIn('runtime.lock.json', archive.extracted)

    def test_unsafe_and_case_collision_rejected(self):
        for entries in ({'../bad.dll': ('b', b'1')}, {'C:\\bad.dll': ('b', b'1')},
                        {'A.dll': ('b', b'1'), 'a.DLL': ('b', b'2')}):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                native_inventory(FakeArchive(entries))

    def test_declared_size_mismatch_and_empty_rejected(self):
        archive = FakeArchive({'a.dll': ('b', b'abc')})
        archive.toc['a.dll'] = (0, 3, 4, 0, 'b')
        with self.assertRaises(ValueError):
            native_inventory(archive)
        with self.assertRaises(ValueError):
            native_inventory(FakeArchive({'main': ('s', b'code')}))

    def test_size_bound_before_extraction(self):
        archive = FakeArchive({'a.dll': ('b', b'abc')})
        archive.toc['a.dll'] = (0, 3, 256 * 1024 * 1024, 1, 'b')
        with self.assertRaises(ValueError):
            native_inventory(archive)
        self.assertEqual(archive.extracted, [])
