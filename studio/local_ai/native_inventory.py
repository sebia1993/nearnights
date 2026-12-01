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


def native_inventory(archive, *, version_inspector=None):
    if not 0 < len(archive.toc) <= MAX_ENTRIES:
        raise ValueError('Invalid archive member count')
    selected = []
    seen = set()
    total = 0
    for raw_name, entry in archive.toc.items():
        _, stored, size, compression, kind = entry
        name = raw_name.replace('\\', '/')
        native_suffix = PurePosixPath(name).suffix.lower() in NATIVE_SUFFIXES
        if kind != 'b' and not native_suffix:
            continue
        if (len(name) > 1024 or any(not part or part in ('.', '..') or
                part.endswith((' ', '.')) for part in name.split('/')) or
                any(ord(char) < 32 or char in ':<>"|?*' for char in name) or
                name.casefold() in seen):
            raise ValueError('Unsafe or duplicate native archive member')
        # PyInstaller also uses 'b' for DATA with executable permission.
        # A zero-byte such member is evidence, not a native library.
        empty_data = kind == 'b' and not native_suffix and size == 0
        valid_empty = empty_data and ((compression == 0 and stored == 0) or
                                      (compression == 1 and 0 < stored <= MAX_MEMBER))
        if not (valid_empty or (0 < size <= MAX_MEMBER and 0 < stored <= MAX_MEMBER)):
            raise ValueError(f'Invalid native archive member size: {name!r} '
                             f'kind={kind!r} stored={stored} size={size} compression={compression}')
        total += size
        if total > MAX_TOTAL:
            raise ValueError('Native archive inventory exceeds size budget')
        seen.add(name.casefold())
        selected.append((name, raw_name, size, empty_data))
    if not any(size > 0 for _, _, size, _ in selected):
        raise ValueError('No nonempty native archive members found')
    result = []
    for name, raw_name, size, empty_data in sorted(selected, key=lambda item: item[0].casefold()):
        data = archive.extract(raw_name)
        if not isinstance(data, bytes) or len(data) != size:
            raise ValueError('Native archive member size mismatch')
        row = {'name': name, 'size_bytes': size, 'sha256': sha256(data).hexdigest()}
        if version_inspector is not None and PurePosixPath(name).suffix.lower() in {'.dll', '.pyd', '.exe', '.ocx'}:
            row['pe_version_resource'] = version_inspector(data)
        if empty_data:
            row.update(archive_kind='b', classification='empty_non_native_suffix_member')
        result.append(row)
    return result
