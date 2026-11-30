"""Explicit single-job and batch observation paths; never silently fall back to unverified enqueue."""
from .observations import canonical_observation
from .provenance import match_official_sdxl


def _observe(request, verify, observe, stage):
    proof = verify(request.model_id)
    ref = match_official_sdxl(proof)
    if getattr(proof, 'model_id', None) != request.model_id:
        raise ValueError('Checkpoint observation belongs to another model')
    return canonical_observation({
        'schema': 1, 'stage': stage, 'runtime': observe(),
        'model': {'status': proof.status, 'model_id': proof.model_id,
                  'sha256': proof.sha256, 'size_bytes': proof.size_bytes,
                  'revision': ref.revision, 'license_id': ref.license_id},
    }, request.model_id)


def enqueue_verified(request, verify, observe, enqueue):
    if type(request.count) is not int or request.count != 1:
        raise ValueError('Verified enqueue requires exactly one image')
    return enqueue(request, observation=_observe(request, verify, observe, 'before_enqueue'))


def enqueue_verified_batch(request, verify, observe, enqueue):
    """One snapshot before atomic batch registration, not a fresh check per image."""
    if type(request.count) is not int or not 2 <= request.count <= 100:
        raise ValueError('Verified batch requires 2–100 images')
    return enqueue(request, observation=_observe(request, verify, observe, 'before_batch_enqueue'))


def retry_verified(row, verify, observe, retry):
    """Recheck the same checkpoint before a fresh retry; never reuse old proof."""
    if row['status'] not in ('failed', 'cancelled') or 'observation' not in row:
        raise ValueError('Verified retry requires a failed or cancelled observed job')
    return enqueue_verified(row['request'], verify, observe,
                            lambda request, *, observation: retry(row['id'], observation=observation))
