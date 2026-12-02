import platform
import sqlite3
import ssl
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio.local_ai.qa_toolchain import check_runtime


class OpenSSLPreflightTests(unittest.TestCase):
    def check_candidate(self, patch_version, version_text=None, raw_number=None):
        info = (3, 5, 0, patch_version, 0)
        number = 0x30500000 | (patch_version << 4) if raw_number is None else raw_number
        version = f'OpenSSL 3.5.{patch_version} 1 Dec 2026' if version_text is None else version_text
        tk = SimpleNamespace(Tcl=lambda: SimpleNamespace(call=lambda *args: '8.6.15'))
        with patch.dict(sys.modules, {'tkinter': tk}), \
                patch.object(sys, 'version_info', (3, 12, 16)), \
                patch.object(sys, 'platform', 'win32'), \
                patch.object(platform, 'machine', return_value='AMD64'), \
                patch.object(struct, 'calcsize', return_value=8), \
                patch.object(sqlite3, 'sqlite_version', '3.54.1'), \
                patch.object(ssl, 'OPENSSL_VERSION_INFO', info), \
                patch.object(ssl, 'OPENSSL_VERSION_NUMBER', number), \
                patch.object(ssl, 'OPENSSL_VERSION', version):
            check_runtime()

    def test_pinned_patch_passes_real_preflight_path(self):
        self.check_candidate(10)

    def test_unpatched_and_wrong_patch_rejected(self):
        for version in (0, 9, 11):
            with self.subTest(version=version), self.assertRaises(ValueError):
                self.check_candidate(version)

    def test_disagreeing_runtime_reports_rejected(self):
        for text, number in (('OpenSSL 3.5.0 1 Dec 2026', None), (None, 0x30500000),
                             ('OpenSSL 3.5.10-dev 1 Dec 2026', None)):
            with self.subTest(text=text, number=number), self.assertRaises(ValueError):
                self.check_candidate(10, text, number)
