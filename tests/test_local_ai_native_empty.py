import hashlib
import unittest
import zlib
from studio.local_ai.native_inventory import native_inventory

class Archive:
    def __init__(self, name, data, compress=False, kind='b'):
        self.data = data
        self.toc = {'python312.dll': (0, 3, 3, 0, 'b'), name: (3, len(zlib.compress(data) if compress else data), len(data), int(compress), kind)}
        self.extracted = []
    def extract(self, name):
        self.extracted.append(name)
        return b'dll' if name == 'python312.dll' else self.data

class EmptyArchiveTests(unittest.TestCase):
    def test_empty_executable_bit_data_is_recorded_not_dropped(self):
        for compress in (False, True):
            with self.subTest(compress=compress):
                a = Archive('_tcl_data/empty', b'', compress)
                row = native_inventory(a)[0]
                self.assertEqual(row, {'name': '_tcl_data/empty', 'size_bytes': 0, 'sha256': hashlib.sha256(b'').hexdigest(), 'archive_kind': 'b', 'classification': 'empty_non_native_suffix_member'})
                self.assertIn('_tcl_data/empty', a.extracted)
    def test_empty_native_suffix_still_fails_with_diagnostic(self):
        for kind in ('b', 'x'):
            with self.subTest(kind=kind):
                a = Archive('empty.dll', b'', True, kind)
                with self.assertRaisesRegex(ValueError, 'empty\\.dll.*stored=8.*size=0'):
                    native_inventory(a)
                self.assertEqual(a.extracted, [])
    def test_empty_only_inventory_is_not_native_evidence(self):
        a = Archive('empty', b'')
        del a.toc['python312.dll']
        with self.assertRaisesRegex(ValueError, 'No nonempty native archive members'):
            native_inventory(a)
    def test_zero_stored_positive_size_and_mismatch_still_fail(self):
        a = Archive('bad', b'abc')
        a.toc['bad'] = (3, 0, 3, 0, 'b')
        with self.assertRaises(ValueError):
            native_inventory(a)
        a = Archive('empty', b'abc')
        a.toc['empty'] = (3, 0, 0, 0, 'b')
        with self.assertRaises(ValueError):
            native_inventory(a)
    def test_empty_metadata_inconsistent_compression_rejected(self):
        for stored, compression in ((0,1),(8,0),(0,2)):
            a = Archive('empty', b'')
            a.toc['empty'] = (3,stored,0,compression,'b')
            with self.assertRaises(ValueError):
                native_inventory(a)
