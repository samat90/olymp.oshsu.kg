import json
from math import isfinite

from django.utils.safestring import mark_safe


def safe_int_or_none(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def safe_float_or_none(value, force_finite=True):
    try:
        num = float(value)
    except (ValueError, TypeError):
        return None

    if force_finite and not isfinite(num):
        return None

    return num


def script_json(value):
    """JSON for a <script> block: no '</script>' or '<!--' can end it early."""
    return mark_safe(json.dumps(value).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026'))
