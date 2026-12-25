"""Signs that written course work was copied: from a classmate, generated, or pasted in a hurry.

Each work gets the level of judge/utils/ai_suspicion.py (0 none, 1 slight, 2 strong, 3 almost certain), and nothing
waits for the teacher: the work is graded at once with the capped points. Copied work (pasted, or the same as another
learner's) is level 3 and gets nothing; work written by hand that only looks generated or was written too fast keeps
half the points (caps 50/50/0). The teacher sees the level and the reasons on the grading page and may put any grade
by hand.

What counts (all from what is stored, so old works are judged the same way as new ones):

    paste      most of the answer came from the clipboard (the answer form)
    typing     typed faster than a person types (the answer form)
    hidden     the page was left again and again while answering (the answer form)
    quick      the answer was written in less time than its length needs (the answer form)
    rush       handed in right after the previous work, sooner than its length can be written (server time)
    similar    most of it is in an earlier work of another learner for the same task
    style      the grading model says it reads as generated
    look       generated look: chat phrases, markdown, a comment on every line, type hints, long English names
    jump       far longer and more polished than the learner's own earlier works

Thresholds and caps live in the miscellaneous configuration of the admin (keys `cheat_*`).
"""
import re
import statistics
from collections import defaultdict

from django.utils.translation import gettext_lazy as _

from judge.utils import ai_suspicion as base

NONE, SLIGHT, STRONG, CERTAIN = base.NONE, base.SLIGHT, base.STRONG, base.CERTAIN

# Defaults; the admin may change them (MiscConfig).
DEFAULTS = {
    'cheat_caps': '50,50,0',        # percent of the maximum at levels 1, 2 (typed by hand), 3 (copied)
    'cheat_similar': '80',          # percent of a work found in another learner's earlier work
    'cheat_chars_per_second': '3',  # how fast a learner can write an answer, thinking included
    'cheat_time_min_length': '80',  # shorter answers are never judged by time
}

LABELS = {SLIGHT: _('Подозрение: слабое'), STRONG: _('Подозрение: сильное'), CERTAIN: _('Почти наверняка списано')}
REASONS = {
    'paste': _('Вставка'),
    'typing': _('Слишком быстрый набор'),
    'hidden': _('Уходил со страницы'),
    'quick': _('Написано слишком быстро'),
    'rush': _('Сразу после прошлой работы'),
    'similar': _('Совпадает с работой другого'),
    'style': _('Стиль ИИ'),
    'look': _('Признаки сгенерированного текста'),
    'jump': _('Резко лучше прежних работ'),
}
ORDER = list(REASONS)
# What the learner is told, one short line with no details (exact reasons would teach how to get round them).
LEARNER = {
    'pasted': _('Код вставлен, а не набран'),
    'similar': _('Совпадает с работой другого студента'),
    'generated': _('Похоже на сгенерированный код'),
    'quick': _('Сдано слишком быстро для такого объёма'),
}
QUICK = ('quick', 'rush', 'typing')


def learner_key(level, why):
    """Which LEARNER line fits a verdict; None when nothing was taken off."""
    if not level:
        return None
    why = set(why or ())
    if level >= CERTAIN:
        if 'similar' in why and 'paste' not in why and 'editor' not in why:
            return 'similar'
        return 'pasted'
    return 'quick' if why & set(QUICK) else 'generated'


def learner_label(work):
    """The line shown to the learner under a graded work whose points the checks lowered."""
    if work.status != 'graded' or work.graded_by_id or not work.ai_level:
        return None
    key = learner_key(work.ai_level, (work.signals or {}).get('why'))
    return LEARNER[key] if key else None


SIMILAR_MIN_SHINGLES = 15
SIMILAR_LOOK_BACK = 300
SHINGLE = 3
JUMP_MIN_LENGTH = 200
JUMP_TIMES = 3


def config(values=None):
    """The thresholds as numbers: from `values` (key -> text), else from the admin; broken values fall back."""
    if values is None:
        from judge.models import MiscConfig
        values = dict(MiscConfig.objects.filter(key__in=DEFAULTS).values_list('key', 'value'))
    raw = dict(DEFAULTS)
    raw.update({k: v for k, v in values.items() if k in DEFAULTS and str(v).strip()})
    try:
        caps = [max(0, min(100, int(x))) for x in str(raw['cheat_caps']).split(',')]
        caps = (caps + [0, 0, 0])[:3]
    except ValueError:
        caps = [int(x) for x in DEFAULTS['cheat_caps'].split(',')]

    def number(key, low, high):
        try:
            return max(low, min(high, float(raw[key])))
        except (TypeError, ValueError):
            return float(DEFAULTS[key])

    return {
        'caps': {SLIGHT: caps[0], STRONG: caps[1], CERTAIN: caps[2]},
        'similar': number('cheat_similar', 30, 100),
        'cps': number('cheat_chars_per_second', 0.5, 50),
        'time_min': number('cheat_time_min_length', 10, 5000),
    }


# ---------------------------------------------------------------- generated look

CHAT_RE = re.compile(
    r'(конечно[,!]|вот (решение|пример|код|программа|ответ)|надеюсь,? это помо|давайте (разбер|рассмотр|напиш)|'
    r'рад помочь|обратите внимание|данн(ый|ая) (код|программа)|этот код (делает|выполняет)|как это работает|'
    r'пояснени[ея]:|объяснение кода|\bsure[,!]|here is|here\'s|i hope this helps|let\'s break|'
    r'албетте[,!])', re.IGNORECASE)
MARKDOWN_RE = re.compile(r'(```|^\s*#{2,}\s+\S|\*\*[^*\n]{2,}\*\*)', re.MULTILINE)
EMOJI_RE = re.compile('[\u2705\u2714\u274c\u2728\U0001F300-\U0001FAFF]')
CODE_LINE_RE = re.compile(r'(^\s*(def|for|while|if|elif|else|return|print|import|from|int|cin|cout|using|#include|'
                          r'public|class|var|let|const|function)\b)|([=;{}()\[\]]\s*$)|(\w\s*=\s*\S)')
COMMENT_RE = re.compile(r'^\s*(#(?!include|!)|//)')
INLINE_COMMENT_RE = re.compile(r'\S\s+(#|//)\s*\S')
TYPES_RE = re.compile(r'(def \w+\([^)]*\w\s*:\s*[A-Za-z]|\)\s*->\s*[A-Za-z])')
EXCEPT_RE = re.compile(r'except\s*\(?\s*\w*Error')
NAME_RE = re.compile(r'\b[a-z]+(?:_[a-z]+)+\b|\b[a-z]+(?:[A-Z][a-z]+){2,}\b')
WEIGHTS = {'chat': 2, 'markdown': 2, 'emoji': 1, 'comments': 1, 'docstring': 1, 'types': 1, 'main': 1, 'except': 1,
           'names': 1}


CODE_TASK_STYLE = ('docstring', 'types', 'except', 'main', 'names')


def looks(text):
    """The signs of a generated answer found in the text, sorted."""
    text = str(text or '')
    found = set()
    if CHAT_RE.search(text):
        found.add('chat')
    if MARKDOWN_RE.search(text):
        found.add('markdown')
    if EMOJI_RE.search(text):
        found.add('emoji')
    lines = [line for line in text.splitlines() if line.strip()]
    code = [line for line in lines if CODE_LINE_RE.search(line)]
    if len(code) >= 3:
        comments = sum(1 for line in lines if COMMENT_RE.match(line) or INLINE_COMMENT_RE.search(line))
        if comments >= 3 and comments >= 0.3 * len(code):
            found.add('comments')
        if '"""' in text or "'''" in text:
            found.add('docstring')
        if TYPES_RE.search(text):
            found.add('types')
        if '__name__' in text:
            found.add('main')
        if EXCEPT_RE.search(text):
            found.add('except')
        long_names = {name for name in NAME_RE.findall(text) if len(name) >= 12}
        if len(long_names) >= 3:
            found.add('names')
    return sorted(found)


def look_score(found):
    return sum(WEIGHTS.get(name, 1) for name in found)


def look_style(found):
    """Generated look as the model's style scale: 2 very likely, 1 likely, 0 nothing."""
    score = look_score(found)
    return 2 if score >= 4 else 1 if score >= 2 else 0


# ---------------------------------------------------------------- similarity

def shingles(text):
    words = re.findall(r'\w+', str(text or '').lower())
    return {tuple(words[i:i + SHINGLE]) for i in range(max(0, len(words) - SHINGLE + 1))}


def containment(mine, other):
    """Percent of `mine` found in `other` (sets of shingles)."""
    if not mine:
        return 0
    return round(100 * len(mine & other) / len(mine))


class History:
    """The works the checks compare with. Alone it asks the database for each work; the recount fills it once for
    a whole course (`add`) so that thousands of old works do not cost thousands of queries each."""

    def __init__(self, preloaded=False):
        self.preloaded = preloaded
        self.by_block = defaultdict(list)        # block id -> [(submitted, id, enrollment id, shingles)]
        self.by_enrollment = defaultdict(list)   # enrollment id -> [(submitted, id, block id, text)]

    def add(self, work_id, enrollment_id, block_id, submitted, text):
        self.by_block[block_id].append((submitted, work_id, enrollment_id, shingles(text) if text else frozenset()))
        self.by_enrollment[enrollment_id].append((submitted, work_id, block_id, text or ''))

    def others(self, work):
        """(id, shingles) of earlier works of other learners for the same task, newest first."""
        if self.preloaded:
            rows = [(when, i, s) for when, i, e, s in self.by_block[work.block_id]
                    if when < work.submitted and e != work.enrollment_id and s]
            rows.sort(key=lambda row: row[0], reverse=True)
            return [(i, s) for _when, i, s in rows[:SIMILAR_LOOK_BACK]]
        from judge.models import CourseWork
        rows = CourseWork.objects.filter(block_id=work.block_id, submitted__lt=work.submitted) \
            .exclude(enrollment_id=work.enrollment_id).exclude(text='') \
            .order_by('-submitted').values_list('id', 'text')[:SIMILAR_LOOK_BACK]
        return [(i, shingles(text)) for i, text in rows]

    def own(self, work):
        """(submitted, block id, text) of the learner's earlier works for other tasks, newest first."""
        if self.preloaded:
            rows = [(when, b, t) for when, i, b, t in self.by_enrollment[work.enrollment_id]
                    if when < work.submitted and b != work.block_id]
            rows.sort(key=lambda row: row[0], reverse=True)
            return rows
        from judge.models import CourseWork
        return list(CourseWork.objects.filter(enrollment_id=work.enrollment_id, submitted__lt=work.submitted)
                    .exclude(block_id=work.block_id).order_by('-submitted')
                    .values_list('submitted', 'block_id', 'text')[:50])


def most_similar(work, text, given=frozenset(), history=None):
    """(percent, id of the other work): the earlier work of another learner for the same task that holds most of
    this one; (0, None) when the answer is too short to tell. Words of the task itself do not count."""
    mine = shingles(text) - given
    if len(mine) < SIMILAR_MIN_SHINGLES:
        return 0, None
    best, best_id = 0, None
    for other_id, other in (history or History()).others(work):
        share = containment(mine, other)
        if share > best:
            best, best_id = share, other_id
    return best, best_id


# ---------------------------------------------------------------- time and the learner's own earlier works

def gap_seconds(work, history=None):
    """Seconds since the learner's previous work in the course (another task); None for the first one."""
    own = (history or History()).own(work)
    if not own:
        return None
    return max(0, int((work.submitted - own[0][0]).total_seconds()))


def jumped(work, length, found, history=None):
    """True when the answer is far longer than the learner's own earlier works and looks generated."""
    if length < JUMP_MIN_LENGTH or look_score(found) < 2:
        return False
    texts = [text for _when, _block, text in (history or History()).own(work) if text][:20]
    lengths = [base.text_length(t) for t in texts if base.text_length(t) >= base.MIN_LENGTH]
    if len(lengths) < 2:
        return False
    if any(look_score(looks(t)) >= 2 for t in texts):
        return False   # writes like this always
    return length >= JUMP_TIMES * statistics.median(lengths)


# ---------------------------------------------------------------- the verdict

def level_from(hits, style, similar, length, cfg, copied=False):
    """Copied (pasted, or found in another learner's work) is level 3 and counts nothing; anything else is at most
    level 2: written by hand, even if it looks generated, keeps part of the points."""
    if length < base.MIN_LENGTH:
        return NONE
    if copied or similar >= cfg['similar']:
        return CERTAIN
    if not hits:
        return SLIGHT if style == 2 else NONE
    by_page = (NONE, NONE, SLIGHT, STRONG)[min(hits, 3)]
    if not style:
        return by_page
    return max(by_page, min(STRONG, style + hits - 1))


def assess(work, probability, answer, cfg=None, task_text=None, history=None):
    """(level, facts) for a work: facts go into work.signals for the teacher."""
    cfg = cfg or config()
    length = base.text_length(answer)
    signals = base.clean_signals(work.signals)
    why = []
    pasted = signals.get('pasted', 0)
    if length >= base.PASTE_MIN and pasted >= base.PASTE_SHARE * length:
        why.append('paste')
    typed, active = signals.get('typed', 0), signals.get('active', 0)
    if typed >= base.FAST_MIN and active > 0 and typed / (active / 1000) > base.FAST_CHARS_PER_SECOND:
        why.append('typing')
    if signals.get('hidden', 0) >= base.HIDDEN_TIMES:
        why.append('hidden')
    need = int(length / cfg['cps']) if length >= cfg['time_min'] else 0
    spent = signals.get('spent')
    if need and spent is not None and 'paste' not in why and spent / 1000 < need:
        why.append('quick')
    history = history or History()
    gap = gap_seconds(work, history) if need else None
    typed_long_enough = spent is not None and 'paste' not in why and spent / 1000 >= need
    # Without the page's numbers (old works) the answer may have been written long before it was handed in.
    if need and gap is not None and gap < need and spent is not None and not typed_long_enough:
        why.append('rush')
    if task_text is None:
        task_text = work.block.text or ''
    similar, similar_to = most_similar(work, work.text, shingles(task_text), history)
    if similar >= cfg['similar']:
        why.append('similar')
    model = base.style_of(probability)
    if model:
        why.append('style')
    found = looks(answer)
    if (getattr(work.block, 'data', None) or {}).get('mode') == 'code':
        # A task of writing classes asks for docstrings, type hints, exceptions and clear names.
        found = [name for name in found if name not in CODE_TASK_STYLE]
    style = max(model, look_style(found))
    if look_style(found):
        why.append('look')
    if jumped(work, length, found, history):
        why.append('jump')
    counted = ('typing', 'hidden', 'quick', 'rush', 'jump')
    hits = sum(2 if name == 'rush' else 1 for name in why if name in counted)
    level = level_from(hits, style, similar, length, cfg, copied='paste' in why)
    if not level:
        return level, {}
    facts = {'why': why}
    if need:
        facts['need'] = need
    if gap is not None:
        facts['gap'] = gap
    if similar_to is not None and similar >= cfg['similar']:
        facts.update(similar=similar, similar_to=similar_to)
    if found:
        facts['look'] = found
    return level, facts


def capped(points, maximum, level, cfg):
    cap = cfg['caps'].get(level)
    if cap is None or maximum <= 0 or points is None:
        return points
    return min(points, int(maximum * cap / 10 + 1e-9) / 10)


FACTS = ('why', 'need', 'gap', 'similar', 'similar_to', 'look')


def stored_signals(signals, facts):
    """The page's numbers kept, the verdict's facts replaced."""
    kept = base.clean_signals(signals)
    for key in FACTS:
        kept.pop(key, None)
    kept.update(facts)
    return kept


def judge(work, probability, answer, grade, maximum, cfg=None, task_text=None, history=None):
    """(grade after the cap, grade before it or None, level, signals to store)."""
    cfg = cfg or config()
    level, facts = assess(work, probability, answer, cfg, task_text, history)
    lower = capped(grade, maximum, level, cfg)
    original = grade if lower is not None and grade is not None and lower < grade else None
    return lower, original, level, stored_signals(work.signals, facts)


def reasons(work, names=None):
    """Short reasons for the teacher, in a fixed order."""
    signals = work.signals or {}
    out = []
    for key in ORDER:
        if key not in (signals.get('why') or ()):
            continue
        label = str(REASONS[key])
        if key == 'similar' and signals.get('similar'):
            who = (names or {}).get(signals.get('similar_to'))
            label = '%s%s: %s%%' % (label, ' (%s)' % who if who else '', signals['similar'])
        elif key == 'style' and work.ai_probability is not None:
            label = '%s: %s%%' % (label, work.ai_probability)
        elif key in ('quick', 'rush') and signals.get('need'):
            label = '%s (%s)' % (label, _('нужно от %(n)s с') % {'n': signals['need']})
        out.append(label)
    return out
