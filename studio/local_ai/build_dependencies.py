"""Exact observed Windows QA build dependency versions; metadata is not license clearance."""
from importlib.metadata import PackageNotFoundError, distribution

# Hosted baseline 46329703911; PyInstaller security update to 6.22.1 pending QA.
BUILD_DEPENDENCY_PINS = {
    'Pillow': '12.3.0',
    'websockets': '16.0',
    'PyInstaller': '6.22.1',
    'altgraph': '0.17.5',
    'packaging': '26.4',
    'pefile': '2023.2.7',
    'pyinstaller-hooks-contrib': '2026.10',
    'pywin32-ctypes': '0.2.3',
    'setuptools': '84.2.1',
}


def inspect_build_dependencies():
    """Fail on missing/version-drifted packages; report bounded declared metadata only."""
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
            'license_expression': str(expression)[:2048] if expression else None,
            'license_metadata': str(license_text)[:2048] if license_text else None,
            'license_metadata_truncated': bool(license_text and len(str(license_text)) > 2048),
        }
    return evidence
