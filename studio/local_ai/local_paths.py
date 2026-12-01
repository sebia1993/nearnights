"""Reject nonlocal Windows paths at configuration and storage boundaries."""
import ctypes
from pathlib import Path
import sys


def _windows_drive_type(root):
    api = ctypes.WinDLL('kernel32.dll', use_last_error=True).GetDriveTypeW
    api.argtypes = [ctypes.c_wchar_p]
    api.restype = ctypes.c_uint
    return api(root)


def _check_local(path):
    value = str(path)
    if value.replace('\\', '/').startswith('//') or any(c in value for c in ('\x00', '\r', '\n')):
        raise ValueError('Select a local drive path, not a network or device path')
    if not path.is_absolute():
        raise ValueError('Select an absolute local path')
    if sys.platform == 'win32' and _windows_drive_type(path.anchor) not in (2, 3, 5, 6):
        raise ValueError('Local drive is unavailable or is a mapped network drive')


def resolve_local_path(value, *, strict=False):
    """Check drive type before and after resolving; not an OS egress sandbox."""
    raw = str(value)
    if raw.replace('\\', '/').startswith('//') or any(c in raw for c in ('\x00', '\r', '\n')):
        raise ValueError('Select a local drive path, not a network or device path')
    path = Path(value).expanduser()
    _check_local(path)
    resolved = path.resolve(strict=strict)
    _check_local(resolved)
    return resolved
