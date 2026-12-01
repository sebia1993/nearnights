"""Exact observed Windows QA build dependency versions; metadata is not license clearance."""
import hashlib
from pathlib import Path
from importlib.metadata import PackageNotFoundError, distribution

# Hosted baseline 46329703911; PyInstaller security update to 6.22.1 pending QA.
BUILD_DEPENDENCY_PINS = {
    'Pillow': '13.0.0',
    'websockets': '16.0',
    'PyInstaller': '6.22.1',
    'altgraph': '0.17.5',
    'packaging': '26.4',
    'pefile': '2023.2.7',
    'pyinstaller-hooks-contrib': '2026.10',
    'pywin32-ctypes': '0.2.3',
    'setuptools': '84.2.1',
}


def inspect_license_files(dist):
    """Hash installed dist-info notices, not arbitrary package or frozen files."""
    inventory = getattr(dist, 'files', None)
    if inventory is None:
        return {'status': 'inventory_unavailable', 'files': []}
    candidates = []
    seen = set()
    for item in inventory:
        parts = item.parts
        if len(parts) < 2 or not parts[0].lower().endswith('.dist-info'):
            continue
        if not (parts[1].lower() == 'licenses' or
                (len(parts) == 2 and parts[1].upper().startswith(('LICENSE', 'COPYING', 'NOTICE')))):
            continue
        name = item.as_posix()
        if (any(p in ('', '.', '..') or ':' in p or '\\' in p for p in parts)
                or not name.isascii() or not name.isprintable() or len(name) > 512
                or name.casefold() in seen or len(candidates) >= 128):
            raise ValueError('Invalid or excessive license file inventory')
        seen.add(name.casefold())
        candidates.append((name, item))
    files = []
    if candidates:
        root = Path(dist.locate_file('')).resolve(strict=True)
        for name, item in sorted(candidates):
            path = root.joinpath(*item.parts)
            try:
                if path.resolve(strict=True) != path or not path.is_file():
                    raise ValueError('Missing or redirected license file')
                before = path.stat()
                with path.open('rb') as stream:
                    data = stream.read(2 * 1024 * 1024 + 1)
                after = path.stat()
                fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
                if (not 0 < len(data) <= 2 * 1024 * 1024 or len(data) != before.st_size
                        or any(getattr(before, key) != getattr(after, key) for key in fields)):
                    raise ValueError('Empty, oversized or changed license file')
            except OSError as exc:
                raise ValueError('Unable to inspect installed license file') from exc
            files.append({'path': name, 'size_bytes': len(data),
                          'sha256': hashlib.sha256(data).hexdigest()})
    return {'status': 'observed' if files else 'no_matching_files', 'files': files}


def inspect_build_dependencies():
    """Fail on missing/version-drifted packages; report bounded metadata and installed notice evidence."""
    evidence = {}
    for name, expected in BUILD_DEPENDENCY_PINS.items():
        try:
            dist = distribution(name)
        except PackageNotFoundError as exc:
            raise ValueError(f'Missing build dependency: {name}') from exc
        if dist.version != expected:
            raise ValueError(f'Wrong build dependency version: {name} (expected {expected})')
        expression = dist.metadata.get('License-Expression')
        license_text = dist.metadata.get('License')
        evidence[name] = {
            'version': dist.version,
            'license_files': inspect_license_files(dist),
            'license_expression': str(expression)[:2048] if expression else None,
            'license_metadata': str(license_text)[:2048] if license_text else None,
            'license_metadata_truncated': bool(license_text and len(str(license_text)) > 2048),
        }
    return evidence
