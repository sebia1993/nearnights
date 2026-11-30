"""Validate sampler progress; binary previews and foreign prompts are ignored."""
from .engine_json import decode_engine_object


def parse_progress(message, prompt_id):
    if not isinstance(message, str) or len(message) > 65536 or not prompt_id:
        return None
    try:
        event = decode_engine_object(message)
        data = event['data']
        if event['type'] != 'progress' or data['prompt_id'] != prompt_id or str(data['node']) != '5':
            return None
        value, maximum = data['value'], data['max']
        if type(value) is int and type(maximum) is int and 0 <= value <= maximum <= 50 and maximum > 0:
            return value, maximum
    except (ValueError, TypeError, KeyError):
        pass
    return None
