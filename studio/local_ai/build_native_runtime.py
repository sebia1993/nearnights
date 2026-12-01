"""Build-host and frozen-app native version observations, not security proof."""
import json
from pathlib import Path
import re
import sys

CORE = ('openssl', 'sqlite', 'zlib', 'tcl_patchlevel')
MAX_REPORT = 65536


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


def _observe(scope):
    import ssl
    import sqlite3
    import tkinter
    import zlib
    from PIL import features

    tcl = tkinter.Tcl()
    return {
        'scope': scope,
        'openssl': _version(ssl.OPENSSL_VERSION),
        'sqlite': _version(sqlite3.sqlite_version),
        'zlib': _version(zlib.ZLIB_RUNTIME_VERSION),
        'tcl_patchlevel': _version(tcl.call('info', 'patchlevel')),
        'pillow_features': observe_pillow(features),
    }


def observe_build_native_runtime():
    return _observe('build_python_runtime_only')


def _valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{40}', value) is not None


def write_frozen_native_report(path, source_sha):
    """Write a fresh observation only after the caller's frozen identity smoke."""
    path = Path(path)
    if getattr(sys, 'frozen', False) is not True or not _valid_sha(source_sha):
        raise ValueError('Expected frozen candidate and exact source SHA')
    if not path.is_absolute() or str(path.anchor).startswith(('\\\\', '//')) or path.parent.resolve(strict=True) != path.parent:
        raise ValueError('Expected an absolute local report path')
    data = {'schema': 1, 'source_sha': source_sha, 'runtime': _observe('frozen_app_runtime_only')}
    raw = (json.dumps(data, allow_nan=False, indent=2) + '\n').encode('utf-8')
    if len(raw) > MAX_REPORT:
        raise ValueError('Native report exceeds size bound')
    with path.open('xb') as stream:
        stream.write(raw)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate native report key')
        result[key] = value
    return result


def _validate_observation(data, scope):
    if not isinstance(data, dict) or set(data) != {'scope', 'pillow_features', *CORE} or data['scope'] != scope:
        raise ValueError('Invalid native runtime observation scope or keys')
    for name in CORE:
        _version(data[name])
    features = data['pillow_features']
    if not isinstance(features, dict) or not 1 <= len(features) <= 64:
        raise ValueError('Invalid Pillow feature inventory')
    for name, value in features.items():
        if not re.fullmatch(r'[a-zA-Z0-9_]{1,64}', name):
            raise ValueError('Invalid Pillow feature name')
        _version(value, optional=True)


def review_frozen_native_report(path, source_sha, host):
    """Check a fresh report from our launched EXE; not an attestation."""
    path = Path(path)
    if not _valid_sha(source_sha) or path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_REPORT:
        raise ValueError('Missing or invalid frozen native report')
    with path.open('rb') as stream:
        raw = stream.read(MAX_REPORT + 1)
    if len(raw) > MAX_REPORT:
        raise ValueError('Native report exceeds size bound')
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_pairs)
    if (not isinstance(data, dict) or set(data) != {'schema', 'source_sha', 'runtime'}
            or type(data['schema']) is not int or data['schema'] != 1 or data['source_sha'] != source_sha):
        raise ValueError('Wrong frozen native report identity')
    runtime = data['runtime']
    _validate_observation(host, 'build_python_runtime_only')
    _validate_observation(runtime, 'frozen_app_runtime_only')
    for name in CORE:
        if runtime[name] != host[name]:
            raise ValueError('Frozen core version differs from build host: ' + name)
    host_features, actual = host['pillow_features'], runtime['pillow_features']
    differences = sorted(name for name in host_features.keys() | actual.keys()
                         if name not in host_features or name not in actual or host_features[name] != actual[name])
    return {'runtime': runtime, 'pillow_feature_differences': differences}
