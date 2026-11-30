import os
import socket
import struct
import sys
import unittest

from studio.local_ai.endpoint_owner import listener_matches, owns_loopback_listener


def table4(*rows):
    return struct.pack('<I', len(rows)) + b''.join(struct.pack('<6I', state, int.from_bytes(socket.inet_aton(addr), 'little'), socket.htons(port), 0, 0, pid) for state, addr, port, pid in rows)


def table6(*rows):
    return struct.pack('<I', len(rows)) + b''.join(struct.pack('<16sII16sIIII', socket.inet_pton(socket.AF_INET6, addr), 0, socket.htons(port), bytes(16), 0, 0, state, pid) for state, addr, port, pid in rows)


class ListenerOwnerTests(unittest.TestCase):
    def test_exact_listener_only(self):
        self.assertTrue(listener_matches(table4((2, '127.0.0.1', 8188, 42), (2, '0.0.0.0', 8189, 99)), table6(), 8188, 42))

    def test_foreign_wildcard_duplicate_and_non_listening(self):
        own = (2, '127.0.0.1', 8188, 42)
        for rows in [(), ((2, '127.0.0.1', 8188, 99),), ((2, '0.0.0.0', 8188, 42),), (own, own), (own, (2, '0.0.0.0', 8188, 99)), ((5, '127.0.0.1', 8188, 42),)]:
            with self.subTest(rows=rows):
                self.assertFalse(listener_matches(table4(*rows), table6(), 8188, 42))

    def test_ipv6_competing_listener(self):
        own = table4((2, '127.0.0.1', 8188, 42))
        self.assertFalse(listener_matches(own, table6((2, '::', 8188, 99)), 8188, 42))
        self.assertTrue(listener_matches(own, table6((2, '::', 8189, 99)), 8188, 42))

    def test_malformed_tables_and_invalid_identity(self):
        own = table4((2, '127.0.0.1', 8188, 42))
        for bad in [b'', b'\x01\x00\x00\x00', b'\xff\xff\xff\xff', own[:-1]]:
            self.assertFalse(listener_matches(bad, table6(), 8188, 42))
            self.assertFalse(listener_matches(own, bad, 8188, 42))
        for port, pid in [(True, 42), (8188, True), (0, 42), (8188, 0)]:
            self.assertFalse(listener_matches(own, table6(), port, pid))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows TCP ownership API requires Windows')
    def test_real_windows_listener(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            port = listener.getsockname()[1]
            self.assertTrue(owns_loopback_listener(port, os.getpid()))
            self.assertFalse(owns_loopback_listener(port, os.getpid() + 1))
        self.assertFalse(owns_loopback_listener(port, os.getpid()))


if __name__ == '__main__':
    unittest.main()
