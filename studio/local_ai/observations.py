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
    if not isinstance(model_id, str) or not model_id or not isinstance(supplied, dict):
        raise ValueError('Invalid model observation')
    if supplied.get('status') == 'not_verified':
        model = _unverified_model(model_id)
    elif type(supplied.get('size_bytes')) is not int:
        raise ValueError('Invalid official file size')
    if supplied != model:
        raise ValueError('Model observation does not match the job and evidence status')
    return {'schema': 1, 'stage': value['stage'], 'runtime': normalized, 'model': model}


def _unverified_model(model_id):
    return {'status': 'not_verified', 'model_id': model_id, 'sha256': None,
            'size_bytes': None, 'revision': None, 'license_id': None}


def ordinary_observation(request, observe):
    """One fresh runtime snapshot; model name alone never establishes a digest or license."""
    if type(request.count) is not int or not 1 <= request.count <= 100:
        raise ValueError('Invalid generation count')
    stage = 'before_enqueue' if request.count == 1 else 'before_batch_enqueue'
    return canonical_observation({'schema': 1, 'stage': stage, 'runtime': observe(),
                                  'model': _unverified_model(request.model_id)}, request.model_id)
