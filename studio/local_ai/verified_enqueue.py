"""Explicit single-job observation path; never silently fall back to unverified enqueue."""
from .observations import canonical_observation
from .provenance import match_official_sdxl


def enqueue_verified(request, verify, observe, enqueue):
    if type(request.count) is not int or request.count != 1:
        raise ValueError('Verified enqueue requires exactly one image')
    proof = verify(request.model_id)
    ref = match_official_sdxl(proof)
    if getattr(proof, 'model_id', None) != request.model_id:
        raise ValueError('Checkpoint observation belongs to another model')
    observation = canonical_observation({
        'schema': 1, 'stage': 'before_enqueue', 'runtime': observe(),
        'model': {'status': proof.status, 'model_id': proof.model_id,
                  'sha256': proof.sha256, 'size_bytes': proof.size_bytes,
                  'revision': ref.revision, 'license_id': ref.license_id},
    }, request.model_id)
    return enqueue(request, observation=observation)


def retry_verified(row, verify, observe, retry):
    """Recheck the same checkpoint before a fresh retry; never reuse old proof."""
    if row['status'] not in ('failed', 'cancelled') or 'observation' not in row:
        raise ValueError('Verified retry requires a failed or cancelled observed job')
    return enqueue_verified(row['request'], verify, observe,
                            lambda request, *, observation: retry(row['id'], observation=observation))
