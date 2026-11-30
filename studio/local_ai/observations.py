"""Canonical pre-enqueue evidence; never proof of which model the engine loaded."""
from .provenance import SDXL_BASE_REFERENCE
from .runtime_evidence import runtime_evidence


def canonical_observation(value, model_id):
    if (not isinstance(value, dict) or set(value) != {'schema', 'stage', 'runtime', 'model'}
            or type(value['schema']) is not int or value['schema'] != 1
            or value['stage'] not in ('before_enqueue', 'before_batch_enqueue')):
        raise ValueError('Invalid pre-enqueue observation')
    runtime = value['runtime']
    if (not isinstance(runtime, dict) or type(runtime.get('schema')) is not int
            or not isinstance(runtime.get('devices'), list) or len(runtime['devices']) > 32):
        raise ValueError('Invalid runtime observation')
    normalized = runtime_evidence({'system': runtime, 'devices': runtime['devices']}, runtime.get('profile'))
    if normalized != runtime:
        raise ValueError('Unexpected runtime observation fields')
    ref = SDXL_BASE_REFERENCE
    model = {'status': 'local_file_matched', 'model_id': model_id,
             'sha256': ref.sha256, 'size_bytes': ref.size_bytes,
             'revision': ref.revision, 'license_id': ref.license_id}
    supplied = value['model']
    if (not isinstance(model_id, str) or not isinstance(supplied, dict)
            or type(supplied.get('size_bytes')) is not int or supplied != model):
        raise ValueError('Model observation does not match the job and official reference')
    return {'schema': 1, 'stage': value['stage'], 'runtime': normalized, 'model': model}
