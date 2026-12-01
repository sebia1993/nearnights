"""Build-host native library observations, never frozen-app or security proof."""
import re


def _version(value, *, optional=False):
    if value is None and optional:
        return None
    if (not isinstance(value, str) or not 1 <= len(value) <= 128
            or not value.isascii() or not value.isprintable() or not value.strip()):
        raise ValueError('Invalid native runtime version observation')
    return value


def observe_pillow(features):
    names = features.get_supported()
    if (not isinstance(names, (list, tuple)) or not 1 <= len(names) <= 64
            or any(not isinstance(n, str) or not re.fullmatch(r'[a-zA-Z0-9_]{1,64}', n)
                   for n in names) or len(set(names)) != len(names)):
        raise ValueError('Invalid Pillow feature inventory')
    return {name: _version(features.version(name), optional=True)
            for name in sorted(names)}


def observe_build_native_runtime():
    import ssl
    import sqlite3
    import tkinter
    import zlib
    from PIL import features

    tcl = tkinter.Tcl()
    return {
        'scope': 'build_python_runtime_only',
        'openssl': _version(ssl.OPENSSL_VERSION),
        'sqlite': _version(sqlite3.sqlite_version),
        'zlib': _version(zlib.ZLIB_RUNTIME_VERSION),
        'tcl_patchlevel': _version(tcl.call('info', 'patchlevel')),
        'pillow_features': observe_pillow(features),
    }
