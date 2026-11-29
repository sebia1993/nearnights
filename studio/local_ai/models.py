"""Filter engine model identifiers without touching or trusting model files."""
import re


def relative_name(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise ValueError('Invalid relative identifier')
    parts = value.replace('\\', '/').split('/')
    if any(not part or part in ('.', '..') or part.endswith((' ', '.')) or
           re.search(r'[\x00-\x1f<>:"|?*]', part) or
           part.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
           for part in parts):
        raise ValueError('Unsafe relative identifier')
    return value


def checkpoint_name(value: str) -> str:
    value = relative_name(value)
    if not value.lower().endswith('.safetensors'):
        raise ValueError('Only safetensors checkpoints are accepted')
    return value


def checkpoint_names(info: dict) -> list[str]:
    try:
        names = info['CheckpointLoaderSimple']['input']['required']['ckpt_name'][0]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError('Checkpoint inventory unavailable') from exc
    if not isinstance(names, list):
        raise ValueError('Invalid checkpoint inventory')
    result = []
    seen = set()
    for name in names:
        try:
            name = checkpoint_name(name)
        except ValueError:
            continue
        if name not in seen:
            seen.add(name)
            result.append(name)
    return result
