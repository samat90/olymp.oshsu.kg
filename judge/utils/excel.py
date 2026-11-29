"""Text written by users, made safe for Excel exports."""
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE


def safe_cell(value):
    """Excel must show text as text: a value starting with "=" would otherwise run as a formula, and a
    control character would make the whole export fail."""
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub('', value)
        if value[:1] in ('=', '+', '-', '@', '\t', '\r'):
            return "'" + value
    return value
