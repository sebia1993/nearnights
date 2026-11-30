"""Embed and check the QA candidate commit; not a signed attestation."""
from pathlib import Path
import re

IDENTITY_FILE = 'candidate-source.sha'


class CandidateSourceMismatch(ValueError):
    """A valid embedded SHA differs from the valid expected SHA."""


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{40}', value):
        raise ValueError('Expected a full lowercase source SHA')
    return value


def write_build_identity(directory, source_sha):
    raw = (_sha(source_sha) + '\n').encode('ascii')
    path = Path(directory) / IDENTITY_FILE
    with path.open('xb') as stream:
        stream.write(raw)
    return path


def read_build_identity(directory, expected_sha=None):
    path = Path(directory) / IDENTITY_FILE
    try:
        with path.open('rb') as stream:
            raw = stream.read(42)
        if not re.fullmatch(rb'[0-9a-f]{40}\n', raw):
            raise ValueError('Malformed candidate identity resource')
        actual = raw[:-1].decode('ascii')
    except OSError as exc:
        raise ValueError('Missing candidate identity resource') from exc
    if expected_sha is not None and actual != _sha(expected_sha):
        raise CandidateSourceMismatch('Candidate source SHA mismatch')
    return actual
