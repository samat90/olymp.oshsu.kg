"""How likely a written answer was generated, and what that does to its grade.

One scale for every place the site grades by AI (written work in courses, open answers of tests), for text and
code alike:

    0  no signs        the grade stays as it is
    1  slight          at most 70% of the maximum
    2  strong          at most 40% of the maximum
    3  almost certain  at most 20%, and the answer waits for the teacher

The level rests on how the answer was entered on the page; the model's opinion of the style only adds to that.
Style alone misjudges learners who simply write well, so without signals from the page it gives level 1 at most,
and only when the model is very sure. Signals alone (a learner may write code in an editor and paste it) also give
level 1 at most, and only when two of them agree.

The learner is never told: the grade is lowered silently, and only the teacher sees the level. The teacher's own
grade always stands.

Signals from the page (all optional, sent by the answer form): `pasted` characters, `typed` characters, `active`
milliseconds of typing with the page visible, `hidden` times the page was left, `spent` milliseconds from
the first touch of the field to its last change.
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

# The model's estimate of the style, 0–100: 2 very sure, 1 likely.
STYLE = ((85, 2), (60, 1))

MIN_LENGTH = 40          # a number, a word or a line is never suspicious
PASTE_SHARE = 0.8        # most of the answer came from the clipboard
PASTE_MIN = 80
FAST_MIN = 150           # characters, before typing speed means anything
FAST_CHARS_PER_SECOND = 8
HIDDEN_TIMES = 3         # a look at the lesson or the compiler is not leaving

SIGNAL_LIMIT = 10 ** 7


def style_of(probability):
    if probability is None:
        return 0
    for start, style in STYLE:
        if probability >= start:
            return style
    return 0


def clean_signals(raw):
    """The page's numbers, as non-negative integers; anything else is dropped."""
    if not isinstance(raw, dict):
        return {}
    signals = {}
    for name in ('pasted', 'typed', 'active', 'hidden', 'spent'):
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
    style = style_of(probability)
    hits = min(behaviour(signals, length), 2)
    if not hits:
        return SLIGHT if style == 2 else NONE
    if not style:
        return SLIGHT if hits == 2 else NONE
    return min(CERTAIN, style + hits - 1)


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


# For the grading prompts: how to judge the style without taking a learner's own work for generated.
CAREFUL = """Отдельно оцени по 0–100, насколько вероятно, что ответ сгенерирован, а не написан самим учеником (поле
"ai_probability"). Это мнение только о стиле, на оценку оно не влияет: оценивай ответ как обычно.
Высокое значение (от 85) — только при явных следах: обращение как в чате («Конечно! Вот решение…», «Надеюсь,
это поможет»), заголовки и оформление, которых задание не просит, развёрнутые пояснения к каждой строке кода,
приёмы и библиотеки явно не по уровню урока, текст про всё сразу вместо ответа на вопрос.
Обычная работа ученика — не выше 30, даже если она верная, аккуратная, грамотная и хорошо оформлена: так
пишут и сильные ученики. Простой учебный код, стандартные решения из урока, свои слова, ошибки и
неровности — признаки самостоятельной работы. Короткий ответ (число, слово, пара строк) — 0.
Сомневаешься — ставь ниже."""
