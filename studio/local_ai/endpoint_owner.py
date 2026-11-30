"""Conservative Windows loopback listener ownership evidence, never a cancel itself."""
import ctypes
import socket
import struct
import sys

_TABLE4 = struct.Struct('<6I')
_TABLE6 = struct.Struct('<16sII16sIIII')
_LOOPBACK = int.from_bytes(socket.inet_aton('127.0.0.1'), 'little')
_MAX_TABLE = 8 * 1024 * 1024


def _rows(raw, layout):
    if not isinstance(raw, bytes) or not 4 <= len(raw) <= _MAX_TABLE:
        raise ValueError('Invalid TCP table')
    count = struct.unpack_from('<I', raw)[0]
    if count > (len(raw) - 4) // layout.size:
        raise ValueError('Truncated TCP table')
    return (layout.unpack_from(raw, 4 + i * layout.size) for i in range(count))


def listener_matches(ipv4, ipv6, port, pid):
    """Require one exact IPv4 listener, and no competing row on either family."""
    if type(port) is not int or not 1 <= port <= 65535 or type(pid) is not int or not 1 <= pid <= 0xffffffff:
        return False
    try:
        matches = [row for row in _rows(ipv4, _TABLE4) if socket.ntohs(row[2] & 0xffff) == port]
        if any(socket.ntohs(row[2] & 0xffff) == port for row in _rows(ipv6, _TABLE6)):
            return False
        return len(matches) == 1 and (matches[0][0], matches[0][1], matches[0][5]) == (2, _LOOPBACK, pid)
    except (ValueError, struct.error):
        return False


def _windows_table(family):
    from ctypes import wintypes
    api = ctypes.WinDLL('iphlpapi.dll', winmode=0x800).GetExtendedTcpTable
    api.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                    wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
    api.restype = wintypes.DWORD
    size = wintypes.DWORD(0)
    # TCP_TABLE_OWNER_PID_LISTENER = 3. Bound buffer growth and retry races.
    if api(None, ctypes.byref(size), False, family, 3, 0) != 122:
        raise OSError('Cannot size TCP listener table')
    for _ in range(3):
        if not 4 <= size.value <= _MAX_TABLE:
            raise OSError('TCP listener table exceeds bound')
        buf = ctypes.create_string_buffer(size.value)
        result = api(buf, ctypes.byref(size), False, family, 3, 0)
        if result == 0 and 4 <= size.value <= len(buf):
            return bytes(buf.raw[:size.value])
        if result != 122:
            break
    raise OSError('Cannot read TCP listener table')


def owns_loopback_listener(port, pid):
    """A point-in-time observation only; unavailable or ambiguous means false."""
    if sys.platform != 'win32':
        return False
    try:
        return listener_matches(_windows_table(socket.AF_INET), _windows_table(socket.AF_INET6), port, pid)
    except (OSError, ValueError, AttributeError):
        return False
