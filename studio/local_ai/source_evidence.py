"""Observe a clean local Git checkout; not a signed build attestation."""
from pathlib import Path
import platform
import re
import subprocess


def source_evidence(root, expected_sha):
    if not isinstance(expected_sha, str) or not re.fullmatch(r'[0-9a-f]{40}', expected_sha):
        raise ValueError('Supply the full expected source commit SHA')
    root = Path(root).resolve(strict=True)

    def git(*args):
        try:
            return subprocess.check_output(
                ['git', '-C', str(root), '-c', 'core.fsmonitor=false', *args],
                stderr=subprocess.PIPE, text=True, encoding='utf-8', timeout=30,
            ).strip()
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise ValueError('Cannot observe the local Git checkout') from exc

    if Path(git('rev-parse', '--show-toplevel')).resolve() != root:
        raise ValueError('Expected the source repository root')
    actual = git('rev-parse', 'HEAD')
    if actual != expected_sha or git('status', '--porcelain', '--untracked-files=normal'):
        raise ValueError('Source checkout differs from the expected clean commit')
    if git('rev-parse', 'HEAD') != actual:
        raise ValueError('Source checkout changed during observation')
    return {'source_sha': actual, 'checkout_clean': True,
            'evidence_kind': 'local_git_observation',
            'host': {'system': platform.system(), 'release': platform.release(),
                     'version': platform.version(), 'machine': platform.machine(),
                     'app_python': platform.python_version()}}
