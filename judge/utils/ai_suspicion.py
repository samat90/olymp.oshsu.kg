"""How likely a written answer was generated, and what that does to its grade.

One scale for every place the site grades by AI (written work in courses, open answers of tests), for text and
code alike. The level comes from the model's own estimate and from how the answer was entered on the page:

    0  no signs        the grade stays as it is
    1  slight          at most 70% of the maximum
    2  strong          at most 40% of the maximum
    3  almost certain  at most 20%, and the answer waits for the teacher

The learner is never told: the grade is lowered silently, and only the teacher sees the level. The teacher's own
grade always stands.

Signals from the page (all optional, sent by the answer form): `pasted` characters, `typed` characters, `active`
milliseconds of typing with the page visible, `hidden` times the page was left. Behaviour alone is weak evidence (a
student may write code in an editor and paste it), so without the model's suspicion it gives level 1 at most, and
only when two signals agree.
"""
import json
import math

from django.utils.translation import gettext_lazy as _

NONE, SLIGHT, STRONG, CERTAIN = 0, 1, 2, 3
LEVELS = (NONE, SLIGHT, STRONG, CERTAIN)
CAPS = {SLIGHT: 70, STRONG: 40, CERTAIN: 20}    # percent of the maximum
# For the teacher only.
LABELS = {SLIGHT: _('Подозрение на ИИ: слабое'), STRONG: _('Подозрение на ИИ: сильное'),
          CERTAIN: _('Подозрение на ИИ: почти наверняка')}

# The model's estimate, 0–100, from which each level starts.
PROBABILITY = ((85, CERTAIN), (65, STRONG), (40, SLIGHT))

MIN_LENGTH = 40          # a number, a word or a line is never suspicious
PASTE_SHARE = 0.6        # most of the answer came from the clipboard
PASTE_MIN = 80
FAST_MIN = 150           # characters, before typing speed means anything
FAST_CHARS_PER_SECOND = 8
HIDDEN_TIMES = 2

SIGNAL_LIMIT = 10 ** 7


def from_probability(probability):
    if probability is None:
        return NONE
    for start, level in PROBABILITY:
        if probability >= start:
            return level
    return NONE


def clean_signals(raw):
    """The page's numbers, as non-negative integers; anything else is dropped."""
    if not isinstance(raw, dict):
        return {}
    signals = {}
    for name in ('pasted', 'typed', 'active', 'hidden'):
        value = raw.get(name)
        if isinstance(value, bool):
            continue
        try:
            value = int(value)
        except (TypeError, ValueError):
            continue
        signals[name] = max(0, min(value, SIGNAL_LIMIT))
    return signals


def signals_from_post(raw):
    """The signals the answer form sent as JSON; {} when there are none or they are broken."""
    if not raw or len(raw) > 500:
        return {}
    try:
        return clean_signals(json.loads(raw))
    except ValueError:
        return {}


def merged(stored, sent):
    """What the page sent now over what was stored: a reload starts the page's counting from zero again."""
    result = clean_signals(stored)
    for name, value in clean_signals(sent).items():
        result[name] = max(result.get(name, 0), value)
    return result


def behaviour(signals, length):
    """How many signals of the page point to a copied answer."""
    signals = clean_signals(signals)
    hits = 0
    pasted = signals.get('pasted', 0)
    if length >= PASTE_MIN and pasted >= PASTE_SHARE * length:
        hits += 1
    active = signals.get('active', 0)
    typed = signals.get('typed', 0)
    # Typing speed counts only for what was typed: pasting has its own signal.
    if typed >= FAST_MIN and active > 0 and typed / (active / 1000) > FAST_CHARS_PER_SECOND:
        hits += 1
    if signals.get('hidden', 0) >= HIDDEN_TIMES:
        hits += 1
    return hits


def level_of(probability, signals, length):
    if length < MIN_LENGTH:
        return NONE
    base = from_probability(probability)
    hits = behaviour(signals, length)
    if base == NONE:
        return SLIGHT if hits >= 2 else NONE
    return min(CERTAIN, base + (1 if hits else 0))


def capped(points, maximum, level):
    """The points after the cap of the level, rounded down to 0.1; never more than given."""
    cap = CAPS.get(level)
    if cap is None or maximum <= 0 or points is None:
        return points
    return min(points, math.floor(maximum * cap / 10 + 1e-9) / 10)


def needs_teacher(level):
    return level >= CERTAIN


def text_length(text):
    """Characters that count: spaces and line breaks squeezed."""
    return len(' '.join(str(text or '').split()))


STRICT = """Если ответ похож на сгенерированный, проверяй особенно строго: баллы только за то, что верно и
по делу, общие слова и лишние рассуждения не засчитывай."""
