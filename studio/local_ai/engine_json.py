"""Fail closed on ambiguous JSON from local engine HTTP or progress events."""
import json
import math


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate engine JSON key')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError('Nonfinite engine JSON number')


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('Nonfinite engine JSON number')
    return number


def decode_engine_object(raw):
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant, parse_float=_finite_float)
    except RecursionError as exc:
        raise ValueError('Engine JSON nesting exceeds decoder capacity') from exc
    if not isinstance(value, dict):
        raise ValueError('Expected engine JSON object')
    return value
