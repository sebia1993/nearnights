"""Inventory native members of our freshly built, trusted PyInstaller archive.

Never use this on an untrusted EXE; the pinned archive reader decompresses
members in memory. This is byte evidence, not a vulnerability or license audit.
"""
from hashlib import sha256
from pathlib import PurePosixPath

MAX_MEMBER = 128 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024
MAX_ENTRIES = 10000
NATIVE_SUFFIXES = {'.dll', '.pyd', '.exe', '.ocx', '.so', '.dylib'}


def native_inventory(archive):
    if not 0 < len(archive.toc) <= MAX_ENTRIES:
        raise ValueError('Invalid archive member count')
    selected = []
    seen = set()
    total = 0
    for raw_name, entry in archive.toc.items():
        _, stored, size, _, kind = entry
        name = raw_name.replace('\\', '/')
        if kind != 'b' and PurePosixPath(name).suffix.lower() not in NATIVE_SUFFIXES:
            continue
        if (len(name) > 1024 or any(not part or part in ('.', '..') or
                part.endswith((' ', '.')) for part in name.split('/')) or
                any(ord(char) < 32 or char in ':<>"|?*' for char in name) or
                name.casefold() in seen):
            raise ValueError('Unsafe or duplicate native archive member')
        if not 0 < size <= MAX_MEMBER or not 0 < stored <= MAX_MEMBER:
            raise ValueError('Invalid native archive member size')
        total += size
        if total > MAX_TOTAL:
            raise ValueError('Native archive inventory exceeds size budget')
        seen.add(name.casefold())
        selected.append((name, raw_name, size))
    if not selected:
        raise ValueError('No native archive members found')
    result = []
    for name, raw_name, size in sorted(selected, key=lambda item: item[0].casefold()):
        data = archive.extract(raw_name)
        if not isinstance(data, bytes) or len(data) != size:
            raise ValueError('Native archive member size mismatch')
        result.append({'name': name, 'size_bytes': size,
                       'sha256': sha256(data).hexdigest()})
    return result
