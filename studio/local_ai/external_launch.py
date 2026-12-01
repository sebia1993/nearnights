"""Keep a frozen Windows app's DLL paths out of the external ComfyUI child."""
from contextlib import contextmanager
import ntpath
import sys
from threading import RLock

_LOCK = RLock()


def _bundle_root():
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        return None
    root = getattr(sys, '_MEIPASS', None)
    if not isinstance(root, str) or not ntpath.isabs(root) or not ntpath.splitdrive(root)[0]:
        raise RuntimeError('Missing frozen Windows bundle directory')
    return root


def _inside(path, root):
    path = ntpath.normcase(ntpath.normpath(path.strip('"')))
    root = ntpath.normcase(ntpath.normpath(root))
    if not ntpath.isabs(path):
        return False
    try:
        return ntpath.commonpath((path, root)) == root
    except ValueError:
        return False


def child_environment(env):
    """Return a copy; remove only PATH entries rooted in the frozen bundle."""
    result = dict(env)
    root = _bundle_root()
    if root is not None:
        for key in result:
            if key.upper() == 'PATH':
                result[key] = ';'.join(p for p in result[key].split(';') if not _inside(p, root))
    return result


def _dll_api():
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32.dll', use_last_error=True, winmode=0x800)
    get = kernel.GetDllDirectoryW
    get.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
    get.restype = wintypes.DWORD
    set_dir = kernel.SetDllDirectoryW
    set_dir.argtypes = [wintypes.LPCWSTR]
    set_dir.restype = wintypes.BOOL

    def current():
        buf = ctypes.create_unicode_buffer(32768)
        ctypes.set_last_error(0)
        size = get(len(buf), buf)
        if size >= len(buf) or (size == 0 and ctypes.get_last_error()):
            raise OSError('Cannot inspect Windows DLL directory')
        return buf.value

    def change(value):
        if not set_dir(value):
            raise OSError('Cannot change Windows DLL directory')

    return current, change


@contextmanager
def external_dll_scope():
    """Reset only a bundle-owned DLL directory around spawn, then restore it.

    The Windows setting is process-wide. Serialize this launch path and keep
    the reset window limited to child creation, not startup polling.
    """
    root = _bundle_root()
    if root is None:
        yield
        return
    with _LOCK:
        get, set_directory = _dll_api()
        original = get()
        if not original or not _inside(original, root):
            yield
            return
        set_directory(None)
        try:
            yield
        finally:
            set_directory(original)
