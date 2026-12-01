import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from studio.local_ai.native_versions import read_pe_versions


class FormatError(Exception):
    pass


def fixed(file_ms=0x0003000c, file_ls=0x000a0000, product_ms=0x0003000c,
          product_ls=0x000a0001, signature=0xFEEF04BD):
    return SimpleNamespace(Signature=signature, FileVersionMS=file_ms,
                           FileVersionLS=file_ls, ProductVersionMS=product_ms,
                           ProductVersionLS=product_ls)


def parser(*entries):
    pe = Mock()
    pe.VS_FIXEDFILEINFO = list(entries)
    module = SimpleNamespace(PE=Mock(return_value=pe), PEFormatError=FormatError,
                             DIRECTORY_ENTRY={'IMAGE_DIRECTORY_ENTRY_RESOURCE': 2})
    return module, pe


class NativeVersionsTests(unittest.TestCase):
    def test_fixed_resource_observation(self):
        module, pe = parser(fixed(), fixed())
        result = read_pe_versions(b'fixture', module)
        self.assertEqual(result, {'status': 'observed', 'file_version': '3.12.10.0',
                                  'product_version': '3.12.10.1'})
        module.PE.assert_called_once_with(data=b'fixture', fast_load=True)
        pe.parse_data_directories.assert_called_once_with(directories=[2])
        pe.close.assert_called_once()

    def test_missing_and_zero_are_not_versions(self):
        for entries in ((), (fixed(0, 0, 0, 0),)):
            with self.subTest(entries=entries):
                module, pe = parser(*entries)
                self.assertEqual(read_pe_versions(b'fixture', module),
                                 {'status': 'missing', 'file_version': None, 'product_version': None})
                pe.close.assert_called_once()

    def test_conflicting_resources_not_selected_arbitrarily(self):
        module, pe = parser(fixed(), fixed(file_ls=0x000b0000))
        self.assertEqual(read_pe_versions(b'fixture', module)['status'], 'conflicting')
        pe.close.assert_called_once()

    def test_invalid_signature_and_integer(self):
        for entry in (fixed(signature=0), fixed(file_ms=-1), fixed(file_ms=True)):
            with self.subTest(entry=entry):
                module, pe = parser(entry)
                self.assertEqual(read_pe_versions(b'fixture', module)['status'], 'invalid')
                pe.close.assert_called_once()

    def test_format_error_and_unexpected_error(self):
        module, pe = parser()
        pe.parse_data_directories.side_effect = FormatError('bad resource')
        self.assertEqual(read_pe_versions(b'fixture', module)['status'], 'unparseable')
        pe.close.assert_called_once()
        module, pe = parser()
        pe.parse_data_directories.side_effect = RuntimeError('unexpected')
        with self.assertRaises(RuntimeError):
            read_pe_versions(b'fixture', module)
        pe.close.assert_called_once()

    def test_constructor_format_error(self):
        module, _ = parser()
        module.PE.side_effect = FormatError('bad header')
        self.assertEqual(read_pe_versions(b'fixture', module)['status'], 'unparseable')


class ArchiveVersionTests(unittest.TestCase):
    def test_hash_and_version_bind_same_bytes_only_for_pe_suffix(self):
        from hashlib import sha256
        from studio.local_ai.native_inventory import native_inventory
        files = {'a.DLL': b'dll', 'b.txt': b'data', 'c.pyd': b'extension'}
        archive = SimpleNamespace(toc={name: (0, len(data), len(data), 0, 'b')
                                       for name, data in files.items()}, extract=files.__getitem__)
        inspector = Mock(return_value={'status': 'missing', 'file_version': None,
                                      'product_version': None})
        rows = native_inventory(archive, version_inspector=inspector)
        self.assertEqual([call.args[0] for call in inspector.call_args_list],
                         [files['a.DLL'], files['c.pyd']])
        self.assertEqual(rows[0]['sha256'], sha256(files['a.DLL']).hexdigest())
        self.assertEqual(rows[0]['pe_version_resource']['status'], 'missing')
        self.assertNotIn('pe_version_resource', rows[1])
        self.assertEqual(rows[2]['sha256'], sha256(files['c.pyd']).hexdigest())


if __name__ == '__main__':
    unittest.main()
