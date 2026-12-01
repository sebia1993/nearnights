"""Stage exact installed package notices and verify the trusted QA archive.

Not a complete license audit, grant of rights, or native dependency inventory.
"""
from hashlib import sha256
from importlib.metadata import distribution
from pathlib import Path, PurePosixPath

PREFIX = 'third_party_notices/'
MAX_NOTICE = 2 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024


def stage_notices(run, evidence, *, lookup=distribution):
    """Copy only previously observed notices, not package code or binaries."""
    staged = Path(run) / 'notice-stage'
    pending = []
    seen = set()
    total = 0
    for package, metadata in evidence.items():
        inventory = metadata['license_files']
        if inventory['status'] != 'observed' or not inventory['files']:
            raise ValueError('Installed package notices unavailable: ' + package)
        root = Path(lookup(package).locate_file('')).resolve(strict=True)
        for row in inventory['files']:
            name = row['path']
            parts = name.split('/')
            if (len(parts) < 2 or not parts[0].lower().endswith('.dist-info')
                    or not name.isascii() or not name.isprintable() or len(name) > 512
                    or any(not p or p in ('.', '..') or p.endswith((' ', '.'))
                           or any(c in p for c in '\\:<>"|?*') for p in parts)
                    or name.casefold() in seen or not 0 < row['size_bytes'] <= MAX_NOTICE):
                raise ValueError('Unsafe, duplicate or oversized notice path')
            if not (parts[1].lower() == 'licenses' or
                    (len(parts) == 2 and parts[1].upper().startswith(('LICENSE', 'COPYING', 'NOTICE')))):
                raise ValueError('Unexpected notice path')
            seen.add(name.casefold())
            total += row['size_bytes']
            if total > MAX_TOTAL or len(seen) > 1024:
                raise ValueError('Notice staging budget exceeded')
            source = root.joinpath(*parts)
            if source.resolve(strict=True) != source or not source.is_file():
                raise ValueError('Missing or redirected notice')
            with source.open('rb') as stream:
                data = stream.read(MAX_NOTICE + 1)
            if len(data) != row['size_bytes'] or sha256(data).hexdigest() != row['sha256']:
                raise ValueError('Installed notice changed after observation')
            pending.append((name, data, row['sha256']))
    if not pending:
        raise ValueError('No installed package notices')
    staged.mkdir()
    argv, expected = [], {}
    for name, data, digest in pending:
        path = staged / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
        dest = PREFIX + PurePosixPath(name).parent.as_posix()
        argv.extend(('--add-data', f'{path}:{dest}'))
        expected[PREFIX + name] = digest
    return argv, expected


def verify_notices(archive, expected):
    """Compare exact notice paths and bytes in the freshly built archive."""
    observed = {}
    total = 0
    for raw, entry in archive.toc.items():
        name = raw.replace('\\', '/')
        if not name.casefold().startswith(PREFIX.casefold()):
            continue
        _, stored, size, _, _ = entry
        if (name not in expected or name in observed or not 0 < size <= MAX_NOTICE
                or not 0 < stored <= MAX_NOTICE):
            raise ValueError('Unexpected or invalid frozen notice')
        total += size
        if total > MAX_TOTAL:
            raise ValueError('Frozen notice budget exceeded')
        data = archive.extract(raw)
        if not isinstance(data, bytes) or len(data) != size or sha256(data).hexdigest() != expected[name]:
            raise ValueError('Frozen notice bytes mismatch')
        observed[name] = expected[name]
    if not expected or observed != expected:
        raise ValueError('Missing frozen package notice')
    return observed
