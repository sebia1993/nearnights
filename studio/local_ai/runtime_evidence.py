"""Allowlisted runtime self-report; not inference, installation or lock evidence."""
import re


def _label(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 256
            or not value.isprintable()):
        raise ValueError('Invalid runtime label')
    return value


def _version(value, *, python=False):
    value = _label(value)
    if python:
        value = value.split()[0]
    if not re.fullmatch(r'v?\d+\.\d+(?:\.\d+)?[A-Za-z0-9.+_-]*', value):
        raise ValueError('Invalid reported runtime version')
    return value


def _memory(row, prefix):
    total, free = row.get(prefix + '_total'), row.get(prefix + '_free')
    if type(total) is not int or type(free) is not int or not 0 <= free <= total or total <= 0:
        raise ValueError('Invalid reported memory counters')
    return {prefix + '_total': total, prefix + '_free': free}


def runtime_evidence(stats, profile):
    """Validate and copy selected fields from /system_stats, never raw argv."""
    if profile not in ('CPU', 'GPU', 'LOW_VRAM'):
        raise ValueError('Invalid runtime profile')
    if not isinstance(stats, dict):
        raise ValueError('Invalid runtime response')
    system, devices = stats.get('system'), stats.get('devices')
    if not isinstance(system, dict) or not isinstance(devices, list) or not devices:
        raise ValueError('Missing runtime system or devices')
    selected = []
    for device in devices:
        if not isinstance(device, dict):
            raise ValueError('Invalid runtime device')
        kind = _label(device.get('type')).lower()
        index = device.get('index')
        if index is not None and (type(index) is not int or index < 0):
            raise ValueError('Invalid device index')
        selected.append({'type': kind, 'name': _label(device.get('name')),
                         'index': index, **_memory(device, 'vram')})
    types = {device['type'] for device in selected}
    if (profile == 'CPU' and types != {'cpu'}) or (profile != 'CPU' and not types & {'cuda', 'xpu', 'directml', 'privateuseone'}):
        raise ValueError('Reported device does not match runtime profile')
    return {'schema': 1, 'status': 'runtime_reported_only', 'profile': profile,
            'os': _label(system.get('os')),
            'comfyui_version': _version(system.get('comfyui_version')),
            'python_version': _version(system.get('python_version'), python=True),
            'pytorch_version': _version(system.get('pytorch_version')),
            **_memory(system, 'ram'), 'devices': selected}
