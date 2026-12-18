"""Solutions of course problems that count less toward the course, or not at all.

A solution keeps its result on the problem itself; only the course counts it less (course_logic.problem_ratios) until
a teacher clears it on the grading page. Code not typed in the site's editor (pasted, uploaded, the same as another
learner's) is level 3 and counts nothing; code typed by hand that was too quick or looks generated is level 1 or 2
and counts up to the cap of work_checks (half by default). What counts against a solution:

    paste      most of the code came from the clipboard (the editor records it)
    editor     the code was not typed in the site's editor: an uploaded file, or far fewer characters typed than sent
    quick      accepted sooner after the problem was opened than its code can be typed
    rush       sent right after a solution of another problem, sooner than its code can be typed
    similar    nearly the same code as an earlier solution of another learner
    look       generated look: a comment on every line, docstrings, type hints, long English names

Solutions sent before the editor recorded typing (signals None) are judged by time, similarity and look only.
"""
import re

from django.core.exceptions import ObjectDoesNotExist
from django.utils.translation import gettext_lazy as _

from judge.utils import work_checks
from judge.utils.languages import FILE_LANGUAGES

NONE, SLIGHT, STRONG, CERTAIN = work_checks.NONE, work_checks.SLIGHT, work_checks.STRONG, work_checks.CERTAIN

DEFAULTS = {
    'cheat_code_chars_per_second': '2',   # characters (no spaces) a learner can type per second, thinking included
    'cheat_code_similar': '90',           # percent of the code found in an earlier solution of another learner
}
REASONS = {
    'paste': _('Код вставлен'),
    'editor': _('Набран не в редакторе сайта'),
    'quick': _('Решено слишком быстро'),
    'rush': _('Сразу после другой задачи'),
    'similar': _('Совпадает с решением другого'),
    'look': _('Признаки сгенерированного кода'),
}
ORDER = list(REASONS)

MIN_LENGTH = 40          # shorter code is never judged
TIME_MIN_LENGTH = 60     # shorter code is never judged by time
PASTE_SHARE = 0.5
TYPED_SHARE = 0.4
SIMILAR_MIN_SHINGLES = 40
SHINGLE = 4
LOOK_BACK = 300
TOKEN_RE = re.compile(r'\w+|[^\w\s]')


def config(values=None):
    if values is None:
        from judge.models import MiscConfig
        values = dict(MiscConfig.objects.filter(key__in=DEFAULTS).values_list('key', 'value'))
    raw = dict(DEFAULTS)
    raw.update({k: v for k, v in values.items() if k in DEFAULTS and str(v).strip()})

    def number(key, low, high):
        try:
            return max(low, min(high, float(raw[key])))
        except (TypeError, ValueError):
            return float(DEFAULTS[key])

    return {'cps': number('cheat_code_chars_per_second', 0.2, 50), 'similar': number('cheat_code_similar', 50, 100)}


def length(code):
    """Characters of the code without spaces: indentation put in by the editor is not typing."""
    return len(re.sub(r'\s', '', str(code or '')))


def shingles(code):
    tokens = TOKEN_RE.findall(str(code or '').lower())
    return {tuple(tokens[i:i + SHINGLE]) for i in range(max(0, len(tokens) - SHINGLE + 1))}


def clean_signals(raw):
    """Editor numbers from the form; {} when the form sent nothing usable (the code was not typed on the page)."""
    if isinstance(raw, str):
        import json
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except ValueError:
            raw = {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key in ('typed', 'pasted', 'base', 'spent'):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 10 ** 9:
            out[key] = int(value)
    if raw.get('file'):
        out['file'] = 1
    if 'typed' not in out and not out.get('file'):
        return {}
    return out


def course_problem(problem_id):
    from judge.models import CourseBlock
    return CourseBlock.objects.filter(type=CourseBlock.PROBLEM, problem_id=problem_id).exists()


class Facts:
    """What the checks need about one solution. Built from the database for a new solution, or filled in bulk by
    the recount for old ones."""

    def __init__(self, submitted, code, language, signals=None, opened=None, previous=None, others=()):
        self.submitted = submitted
        self.code = code or ''
        self.language = language
        self.signals = signals       # None: sent before the editor recorded typing
        self.opened = opened         # when the learner first opened the problem
        self.previous = previous     # the learner's previous solution of another problem
        self.others = others         # [(submission id, code)] earlier solutions of other learners, newest first


def assess(facts, cfg=None):
    """(level, why) for one solution."""
    cfg = cfg or config()
    size = length(facts.code)
    why = {}
    if size < MIN_LENGTH or facts.language in FILE_LANGUAGES:
        return NONE, why
    reasons = []
    signals = facts.signals
    typed_long_enough = False
    need = int(size / cfg['cps']) if size >= TIME_MIN_LENGTH else 0
    if signals is not None:
        if signals.get('file') or 'typed' not in signals:
            reasons.append('editor')
        else:
            pasted, typed = signals.get('pasted', 0), signals.get('typed', 0) + signals.get('base', 0)
            if pasted >= PASTE_SHARE * size:
                reasons.append('paste')
            elif typed < TYPED_SHARE * size:
                reasons.append('editor')
            spent = signals.get('spent')
            typed_long_enough = not reasons and spent is not None and spent / 1000 >= need
    if need:
        why['need'] = need
        if facts.opened is not None and not typed_long_enough:
            took = (facts.submitted - facts.opened).total_seconds()
            if 0 <= took < need:
                reasons.append('quick')
        # Without the editor's numbers (old solutions) the code may have been typed long before it was sent.
        if facts.previous is not None and signals is not None and not typed_long_enough:
            gap = (facts.submitted - facts.previous).total_seconds()
            if 0 <= gap < need:
                reasons.append('rush')
                why['gap'] = int(gap)
    mine = shingles(facts.code)
    if len(mine) >= SIMILAR_MIN_SHINGLES:
        best, best_id = 0, None
        for other_id, other in facts.others:
            other = other if isinstance(other, (set, frozenset)) else shingles(other)
            share = work_checks.containment(mine, other)
            if share > best:
                best, best_id = share, other_id
        if best >= cfg['similar']:
            reasons.append('similar')
            why.update(similar=best, similar_to=best_id)
    found = work_checks.looks(facts.code)
    style = work_checks.look_style(found)
    if style:
        why['look'] = found
    if style == 2:
        reasons.append('look')
    hits = sum(1 for name in reasons if name in ('quick', 'rush', 'look'))
    if any(name in reasons for name in ('paste', 'editor', 'similar')):
        level = CERTAIN
    elif hits >= 2:
        level = STRONG
    else:
        level = SLIGHT if hits else NONE
    why['why'] = reasons if level else []
    return level, why


def facts_for(submission, code, signals):
    """Facts of a new solution, from the database."""
    from judge.models import ProblemOpen, Submission, SubmissionSource
    opened = ProblemOpen.objects.filter(profile_id=submission.user_id, problem_id=submission.problem_id) \
        .values_list('opened', flat=True).first()
    previous = Submission.objects.filter(user_id=submission.user_id, date__lt=submission.date) \
        .exclude(problem_id=submission.problem_id).order_by('-date').values_list('date', flat=True).first()
    others = SubmissionSource.objects.filter(submission__problem_id=submission.problem_id,
                                             submission__date__lt=submission.date) \
        .exclude(submission__user_id=submission.user_id).order_by('-submission__date') \
        .values_list('submission_id', 'source')[:LOOK_BACK]
    language = submission.language.key if submission.language_id else ''
    return Facts(submission.date, code, language, signals, opened, previous, list(others))


def own_code_length(submission):
    """The longest earlier solution of the learner for the problem that was not held back as pasted: code the editor
    may start with (a draft, or an earlier solution opened again) without it being typed anew."""
    from judge.models import SubmissionSource
    rows = SubmissionSource.objects.filter(submission__user_id=submission.user_id,
                                           submission__problem_id=submission.problem_id,
                                           submission__date__lt=submission.date) \
        .exclude(submission_id=submission.id).select_related('submission__cheat_check')
    best = 0
    for row in rows.order_by('-submission__date')[:100]:
        try:
            check = row.submission.cheat_check
        except ObjectDoesNotExist:
            check = None
        if check is not None and check.level and not check.cleared and \
                {'paste', 'editor', 'similar'} & set((check.why or {}).get('why') or ()):
            continue
        best = max(best, length(row.source))
    return best


def record(submission, code, raw_signals):
    """Checks a solution just sent to a course problem. Never stops the submission."""
    from judge.models import SolutionCheck
    if not course_problem(submission.problem_id):
        return None
    signals = clean_signals(raw_signals)
    if signals.get('base'):
        signals['base'] = min(signals['base'], own_code_length(submission))
    level, why = assess(facts_for(submission, code, signals))
    return SolutionCheck.objects.update_or_create(submission=submission, defaults={
        'signals': signals, 'level': level, 'why': why})[0]


def opened(profile, problem):
    """Remembers when the learner first opened a course problem."""
    from django.core.cache import cache
    from judge.models import ProblemOpen
    key = 'problem-open:%d:%d' % (profile.id, problem.id)
    if cache.get(key):
        return
    if course_problem(problem.id):
        ProblemOpen.objects.get_or_create(profile=profile, problem=problem)
    cache.set(key, 1, 86400)


def reasons(check, names=None):
    why = check.why or {}
    out = []
    for key in ORDER:
        if key not in (why.get('why') or ()):
            continue
        label = str(REASONS[key])
        if key == 'similar' and why.get('similar'):
            who = (names or {}).get(why.get('similar_to'))
            label = '%s%s: %s%%' % (label, ' (%s)' % who if who else '', why['similar'])
        elif key in ('quick', 'rush') and why.get('need'):
            label = '%s (%s)' % (label, _('нужно от %(n)s с') % {'n': why['need']})
        out.append(label)
    return out


def learner_label(profile_id, problem_id):
    """The line shown to the learner under a course problem when the course counts the best result less than the
    problem itself; None otherwise."""
    from judge.models import Submission
    rows = Submission.objects.filter(user_id=profile_id, problem_id=problem_id, status='D', case_total__gt=0) \
        .values_list('case_points', 'case_total', 'cheat_check__level', 'cheat_check__cleared', 'cheat_check__why')
    best_clean, best_held = 0.0, None
    for points, total, level, cleared, why in rows:
        ratio = (points or 0) / total
        if not level or cleared:
            best_clean = max(best_clean, ratio)
        elif best_held is None or ratio > best_held[0] or (ratio == best_held[0] and level < best_held[1]):
            best_held = (ratio, level, (why or {}).get('why'))
    if best_held is None or best_held[0] <= best_clean:
        return None
    key = work_checks.learner_key(best_held[1], best_held[2])
    return work_checks.LEARNER[key] if key else None
