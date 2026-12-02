"""Pinned, build-only Windows Python candidate. Never installed on user PCs."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
from tempfile import mkdtemp
from urllib.request import urlopen

RELEASE = '20261201'
PUBLISHER_COMMIT = 'f629dd15aab2fc16cfaf0ac089b620702e08d379'
URL = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16%2B20261201-x86_64-pc-windows-msvc-install_only.tar.gz'
SIZE = 47528372
SHA256 = '67d952ecde2c1e0b8d1ccc2912944e44399a7b6d67e5d23184d63c8ae6e8f4fa'
MAX_UNPACKED = 1024 * 1024 * 1024


def verify_and_extract(archive, dest, size=SIZE, digest=SHA256):
    """Verify bytes before parsing, and permit only ordinary Python tree members."""
    archive, dest = Path(archive), Path(dest)
    if any(dest.iterdir()):
        raise ValueError('Expected fresh extraction directory')
    with archive.open('rb') as stream:
        if archive.stat().st_size != size or hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError('Python candidate archive size or SHA-256 mismatch')
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode='r:gz') as tf:
            total = 0
            members = tf.getmembers()
            for member in members:
                parts = PurePosixPath(member.name).parts
                if (not parts or parts[0] != 'python' or '..' in parts
                        or '\\' in member.name or ':' in member.name
                        or not (member.isfile() or member.isdir())):
                    raise ValueError('Unsafe Python candidate archive member')
                total += member.size
                if total > MAX_UNPACKED:
                    raise ValueError('Python candidate archive too large')
            tf.extractall(dest, members=members, filter='data')


def validate_versions(python, openssl, sqlite, tcl, os_name, machine, pointer_bytes):
    checks = (
        ('Python', (3, 12, 16), tuple(python)),
        ('OpenSSL', (3, 5, 10), tuple(openssl)),
        ('SQLite', '3.54.1', sqlite),
        ('Tcl', '8.6.15', tcl),
        ('OS', 'win32', os_name),
        ('pointer bytes', 8, pointer_bytes),
    )
    mismatches = [f'{name} expected {expected!r}, observed {actual!r}'
                  for name, expected, actual in checks if actual != expected]
    if machine.upper() not in ('AMD64', 'X86_64'):
        mismatches.append(f'architecture expected AMD64 or X86_64, observed {machine!r}')
    if mismatches:
        raise ValueError('Unexpected native runtime; pinned Windows QA candidate required: '
                         + '; '.join(mismatches))


def openssl_release(info, number, text):
    """Decode OpenSSL 3's 0xMNN00PP0 and cross-check loaded runtime reports."""
    if (type(number) is not int or not 0 <= number <= 0xffffffff
            or number >> 28 != 3 or number & 0x000ff00f):
        raise ValueError('Expected a released OpenSSL 3 runtime')
    major, minor, patch = number >> 28, (number >> 20) & 0xff, (number >> 4) & 0xff
    expected_info = (major, minor, 0, patch, 0)
    expected_text = f'OpenSSL {major}.{minor}.{patch}'
    if tuple(info) != expected_info or not (text == expected_text or text.startswith(expected_text + ' ')):
        raise ValueError('Inconsistent OpenSSL runtime version reports')
    return major, minor, patch


def check_runtime():
    import platform
    import sqlite3
    import ssl
    import struct
    import sys
    import tkinter

    openssl = openssl_release(ssl.OPENSSL_VERSION_INFO, ssl.OPENSSL_VERSION_NUMBER, ssl.OPENSSL_VERSION)
    validate_versions(sys.version_info[:3], openssl, sqlite3.sqlite_version,
                      tkinter.Tcl().call('info', 'patchlevel'), sys.platform,
                      platform.machine(), struct.calcsize('P'))


def prepare(output_parent):
    """Fresh hosted-runner download; no fallback to the old builder on failure."""
    import sys
    if sys.platform != 'win32':
        raise ValueError('Windows build host required')
    parent = Path(output_parent).resolve(strict=True)
    run = Path(mkdtemp(prefix='nearnights-local-ai-python-', dir=parent))
    archive = run / 'python.tar.gz'
    with urlopen(URL, timeout=120) as response, archive.open('xb') as stream:
        total = 0
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            if total > SIZE:
                raise ValueError('Python candidate download exceeds pinned size')
            stream.write(chunk)
    dest = run / 'extract'
    dest.mkdir()
    verify_and_extract(archive, dest)
    python = (dest / 'python/python.exe').resolve(strict=True)
    subprocess.run([str(python), '-m', 'studio.local_ai.qa_toolchain', '--check-runtime'],
                   check=True, timeout=60)
    return python


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output-parent', type=Path)
    mode.add_argument('--check-runtime', action='store_true')
    args = parser.parse_args()
    if args.check_runtime:
        check_runtime()
    else:
        print(prepare(args.output_parent))


if __name__ == '__main__':
    main()
