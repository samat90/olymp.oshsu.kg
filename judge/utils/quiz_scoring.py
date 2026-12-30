"""Checking quiz answers and counting points.

A question is checked against its "key": a small dict built once per game from the Question
and its options (see build_key), so answering does not read the database.

Answer values sent by players, by question type:
    single, truefalse, poll, code (with options)  -> option id (int)
    multi                                         -> list of option ids
    order                                         -> list of all option ids in the player's order
    word, text, code (typed), cloud, open         -> string
    slider                                        -> number
    pin                                           -> {"x": 0..100, "y": 0..100}, percent of the image
    match (tests)                                 -> list: for each left item, the index of the right item
    fill (tests)                                  -> list of strings, one per blank
    number (tests)                                -> number
"""
import math
import re

from judge.models.quiz import Question

BASE_POINTS = 1000
STREAK_STEP = 100
STREAK_MAX = 500
MAX_TEXT = {Question.CLOUD: 30, Question.OPEN: 300}
DEFAULT_MAX_TEXT = 100


def normalize_text(value):
    value = str(value).strip().casefold().replace('ё', 'е')
    value = re.sub(r'\s+', ' ', value)
    return value


def parse_number(value):
    try:
        number = float(str(value).strip().replace(',', '.').replace(' ', ''))
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def option_ids(question):
    return [o.id for o in question.options.all()]


def build_key(question):
    """Everything needed to check an answer to this question, without the database."""
    options = list(question.options.all())
    data = question.data or {}
    key = {'id': question.id, 'type': question.type, 'time': question.time_limit, 'weight': question.weight,
           'options': [o.id for o in options], 'correct': [o.id for o in options if o.is_correct]}
    t = question.type
    if t == Question.ORDER:
        key['correct'] = [o.id for o in options]
    elif t == Question.WORD:
        key['word'] = normalize_text(data.get('word', ''))
    elif t in (Question.TEXT, Question.CODE):
        key['answers'] = [normalize_text(a) for a in data.get('answers', []) if str(a).strip()]
        key['tolerance'] = abs(parse_number(data.get('tolerance', 0)) or 0)
        key['input'] = t == Question.TEXT or bool(data.get('input'))
    elif t == Question.SLIDER:
        lo, hi = parse_number(data.get('min', 0)) or 0, parse_number(data.get('max', 100))
        hi = 100 if hi is None else hi
        key.update({'min': lo, 'max': hi, 'answer': parse_number(data.get('answer', lo)) or 0,
                    'tolerance': abs(parse_number(data.get('tolerance', 0)) or 0)})
    elif t == Question.PIN:
        key.update({'x': parse_number(data.get('x', 50)) or 0, 'y': parse_number(data.get('y', 50)) or 0,
                    'r': max(parse_number(data.get('r', 10)) or 10, 1)})
    elif t == Question.MATCH:
        key['pairs'] = len(data.get('pairs') or [])
    elif t == Question.FILL:
        key['blanks'] = [[normalize_text(a) for a in alternatives] for alternatives in fill_blanks(data)]
    elif t == Question.NUMBER:
        key['answer'] = parse_number(data.get('answer', 0)) or 0
        key['tolerance'] = abs(parse_number(data.get('tolerance', 0)) or 0)
    elif t == Question.SCALE:
        key.update({'min': int(data.get('min', 1)), 'max': int(data.get('max', 5))})
    elif t == Question.GRID:
        key.update({'rows': len(data.get('rows') or []), 'cols': len(data.get('cols') or []),
                    'multi': bool(data.get('multi'))})
    return key


FILL_BLANK = re.compile(r'\[\[(.*?)\]\]', re.S)


def fill_parts(data):
    """The text of a "fill the gaps" question: [str or None for a blank, ...]."""
    template = str(data.get('template') or '')
    parts, last = [], 0
    for match in FILL_BLANK.finditer(template):
        parts.append(template[last:match.start()])
        parts.append(None)
        last = match.end()
    parts.append(template[last:])
    return parts


def fill_blanks(data):
    """The accepted answers of every blank: [[answer, other form], ...]."""
    result = []
    for match in FILL_BLANK.finditer(str(data.get('template') or '')):
        result.append([a.strip() for a in match.group(1).split('|') if a.strip()])
    return result


def clean_value(key, value):
    """The answer in its stored form, or None if it does not fit the question."""
    t = key['type']
    try:
        if t in (Question.SINGLE, Question.TRUEFALSE, Question.POLL, Question.DROPDOWN) or \
                (t == Question.CODE and not key.get('input')):
            value = int(value)
            return value if value in key['options'] else None
        if t == Question.MULTI:
            ids = sorted({int(v) for v in value})
            return ids if all(i in key['options'] for i in ids) else None
        if t == Question.ORDER:
            ids = [int(v) for v in value]
            return ids if sorted(ids) == sorted(key['options']) else None
        if t == Question.SLIDER:
            number = parse_number(value)
            return None if number is None else min(max(number, key['min']), key['max'])
        if t == Question.PIN:
            x, y = parse_number(value.get('x')), parse_number(value.get('y'))
            if x is None or y is None:
                return None
            return {'x': round(min(max(x, 0), 100), 2), 'y': round(min(max(y, 0), 100), 2)}
        if t == Question.MATCH:
            if not isinstance(value, list) or len(value) != key['pairs']:
                return None
            picks = [None if v is None or v == '' else int(v) for v in value]
            if any(p is not None and not 0 <= p < key['pairs'] for p in picks):
                return None
            return picks if any(p is not None for p in picks) else None
        if t == Question.FILL:
            if not isinstance(value, list) or len(value) != len(key['blanks']):
                return None
            texts = [str(v if v is not None else '').strip()[:DEFAULT_MAX_TEXT] for v in value]
            return texts if any(texts) else None
        if t == Question.NUMBER:
            return parse_number(value)
        if t == Question.SCALE:
            value = int(value)
            return value if key['min'] <= value <= key['max'] else None
        if t == Question.GRID:
            # One column for every row (None: not answered), or a list of columns when several may be ticked.
            if not isinstance(value, list) or len(value) != key['rows']:
                return None
            cells = []
            for cell in value:
                if cell is None or cell == '' or cell == []:
                    cells.append([] if key['multi'] else None)
                elif key['multi']:
                    picks = sorted({int(v) for v in cell})
                    if any(not 0 <= v < key['cols'] for v in picks):
                        return None
                    cells.append(picks)
                else:
                    cell = int(cell)
                    if not 0 <= cell < key['cols']:
                        return None
                    cells.append(cell)
            return cells if any(c not in (None, []) for c in cells) else None
        if t == Question.DATE:
            from datetime import date
            text = str(value).strip()
            date.fromisoformat(text)
            return text if len(text) == 10 else None
        if t == Question.TIME:
            text = str(value).strip()[:5]
            hours, minutes = text.split(':')
            if len(text) != 5 or not (0 <= int(hours) < 24 and 0 <= int(minutes) < 60):
                return None
            return text
        if t == Question.FILE:
            # Set only by the upload of the file (judge.utils.form_files), never typed.
            if not isinstance(value, dict) or not isinstance(value.get('file'), str):
                return None
            return {'file': value['file'][:80], 'name': str(value.get('name') or '')[:120],
                    'size': int(value.get('size') or 0)}
        if t == Question.SECTION:
            return None
        if isinstance(value, (list, dict)):
            return None
        text = str(value).strip()
        if not text:
            return None
        return text[:MAX_TEXT.get(t, DEFAULT_MAX_TEXT)]
    except (TypeError, ValueError, AttributeError):
        return None


def text_matches(answer, accepted, tolerance):
    norm = normalize_text(answer)
    number = parse_number(norm)
    for a in accepted:
        if norm == a:
            return True
        expected = parse_number(a)
        if number is not None and expected is not None and abs(number - expected) <= tolerance + 1e-9:
            return True
    return False


def check(key, value):
    """(fraction of the full answer, fully correct) for a cleaned answer value."""
    t = key['type']
    if t in (Question.POLL, Question.CLOUD, Question.OPEN):
        return 0.0, False
    if t in (Question.SINGLE, Question.TRUEFALSE, Question.DROPDOWN) or (t == Question.CODE and not key.get('input')):
        ok = value in key['correct']
        return float(ok), ok
    if t == Question.MULTI:
        correct = set(key['correct'])
        if not correct:
            return 0.0, False
        chosen = set(value)
        fraction = max(0.0, (len(chosen & correct) - len(chosen - correct)) / len(correct))
        return fraction, chosen == correct
    if t == Question.ORDER:
        ok = value == key['correct']
        return float(ok), ok
    if t == Question.WORD:
        ok = normalize_text(value) == key['word']
        return float(ok), ok
    if t in (Question.TEXT, Question.CODE):
        ok = text_matches(value, key['answers'], key['tolerance'])
        return float(ok), ok
    if t == Question.SLIDER:
        distance = abs(value - key['answer'])
        if distance <= key['tolerance'] + 1e-9:
            return 1.0, True
        # Partial points fade out over a fifth of the scale beyond the tolerance.
        spread = max((key['max'] - key['min']) * 0.2, 1e-9)
        return max(0.0, 1 - (distance - key['tolerance']) / spread), False
    if t == Question.PIN:
        ok = math.hypot(value['x'] - key['x'], value['y'] - key['y']) <= key['r']
        return float(ok), ok
    if t == Question.MATCH:
        # The right items are shown shuffled, but their indexes are the original ones: item i goes with i.
        if not key['pairs']:
            return 0.0, False
        right = sum(1 for i, pick in enumerate(value) if pick == i)
        return right / key['pairs'], right == key['pairs']
    if t == Question.FILL:
        if not key['blanks']:
            return 0.0, False
        right = sum(1 for text, accepted in zip(value, key['blanks']) if text and text_matches(text, accepted, 0))
        return right / len(key['blanks']), right == len(key['blanks'])
    if t == Question.NUMBER:
        ok = abs(value - key['answer']) <= key['tolerance'] + 1e-9 * max(1, abs(key['answer']))
        return float(ok), ok
    return 0.0, False


def scored(key):
    return key['type'] not in Question.UNSCORED and key['weight'] > 0


def points(key, fraction, correct, elapsed, streak):
    """Points for an answer given `elapsed` seconds after the question opened.

    `streak` is how many scored questions in a row the player answered right before this one.
    """
    if not scored(key) or fraction <= 0:
        return 0
    limit = max(key['time'], 1)
    elapsed = min(max(elapsed, 0), limit)
    base = BASE_POINTS * (1 - elapsed / (2 * limit)) * key['weight'] * fraction
    bonus = min(STREAK_STEP * streak, STREAK_MAX) if correct else 0
    return int(round(base)) + bonus
