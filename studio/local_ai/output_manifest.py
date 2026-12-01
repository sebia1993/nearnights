"""Strict envelope for app-owned, published SDXL output metadata."""
from datetime import datetime
import re

from .engine_json import decode_engine_object

SOURCE_FIELDS = {'job_id', 'batch_id', 'prompt_id', 'request', 'created_at'}
PUBLISHED_FIELDS = SOURCE_FIELDS | {'schema', 'status', 'sampler', 'scheduler',
                                    'sha256', 'thumbnail_sha256', 'saved_at'}


def decode_output_manifest(raw):
    """Validate the envelope; OutputStore separately validates job data and PNGs."""
    value = decode_engine_object(raw)
    if (set(value) not in (PUBLISHED_FIELDS, PUBLISHED_FIELDS | {'observation'})
            or type(value['schema']) is not int or value['schema'] != 1
            or value['status'] != 'completed' or value['sampler'] != 'euler'
            or value['scheduler'] != 'normal'):
        raise ValueError('Invalid published output manifest')
    for key in ('sha256', 'thumbnail_sha256'):
        if not isinstance(value[key], str) or re.fullmatch(r'[0-9a-f]{64}', value[key]) is None:
            raise ValueError('Invalid output digest')
    saved = value['saved_at']
    if not isinstance(saved, str) or not 1 <= len(saved) <= 100:
        raise ValueError('Invalid output save timestamp')
    if datetime.fromisoformat(saved).utcoffset() is None:
        raise ValueError('Output save timestamp must include timezone')
    return value
