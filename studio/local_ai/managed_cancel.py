"""Reviewed upstream cancellation contract, not a validated runtime lock."""
from hashlib import sha1
from pathlib import Path

REVIEWED_VERSION = '0.46.0'
REVIEWED_COMMIT = 'a277b5bf213e8a44fa34817b7770b54f86ef4cea'
REVIEWED_BLOBS = {
    'server.py': '3eb75d925bbe2b50e03c75bf5a2035eb67675caa',
    'execution.py': '0f07adc2a844daf81e1e983a7c7d6a211cf4db09',
    'comfy_execution/jobs.py': '1a8dcf2e1a7a93339bddc69faf43e01b96f8d706',
    'nodes.py': '5ba3a32a9a3e2aaf71318c8764f5c08ebb0bef3c',
    'comfy/model_management.py': 'f0699b6723a2fa12a4df154915822a80891b68a2',
}
_MAX_SOURCE = 2 * 1024 * 1024


def reviewed_sources_match(root):
    """Match reviewed Git blobs (LF normalization only); not install attestation."""
    try:
        root = Path(root).resolve(strict=True)
        for relative, expected in REVIEWED_BLOBS.items():
            path = root / relative
            if path.resolve(strict=True) != path or not path.is_file():
                return False
            with path.open('rb') as stream:
                raw = stream.read(_MAX_SOURCE + 1)
            if len(raw) > _MAX_SOURCE:
                return False
            raw = raw.replace(b'\r\n', b'\n')
            identity = sha1(f'blob {len(raw)}\0'.encode('ascii') + raw, usedforsecurity=False).hexdigest()
            if identity != expected:
                return False
        return True
    except (OSError, ValueError):
        return False


def request_running_cancel(runtime, client, prompt_id, attempted):
    """One request only after capability proof; ACK is not terminal evidence."""
    if prompt_id in attempted:
        return False
    check = getattr(runtime, 'can_cancel_running', None)
    if not callable(check) or check(getattr(client, 'port', None)) is not True:
        return False
    attempted.add(prompt_id)
    client.cancel_managed(prompt_id)
    return True
