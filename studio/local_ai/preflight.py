"""Explicit selected-model check; local file evidence only, never load approval."""
from .provenance import match_official_sdxl


def verify_selection(model_id, candidates, verifier):
    matches = [row for row in candidates if row.model_id == model_id]
    if len(matches) != 1 or matches[0].status != 'local_candidate':
        raise ValueError('Select a unique local checkpoint candidate')
    proof = verifier(matches[0])
    if getattr(proof, 'model_id', None) != model_id:
        raise ValueError('Verification result belongs to another checkpoint')
    match_official_sdxl(proof)
    return proof
