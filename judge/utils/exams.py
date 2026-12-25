"""Tests: settings, variants, attempts, checking and grades (models in judge.models.exam).

The life of an attempt:
    start()        the variant is built and frozen in the attempt (questions, shuffled options, numbers)
    save_answer()  one answer, checked at once when the type allows it; open answers wait for the teacher or AI
    submit()       the work is handed in (by the student, by the timer, or by the teacher ending a live test)
    grade_answer() the teacher's points for one answer; recount() keeps the totals and the grade

Suspicious events (leaving the tab, copying, PrintScreen, another device...) are only recorded: the teacher looks
at them and decides (decide()). Nothing here takes points off by itself.
"""
import difflib
import hashlib
import logging
import math
import random
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, F, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy

from judge.jinja2.markdown import markdown
from judge.models import (Exam, ExamAnswer, ExamAppeal, ExamAttempt, ExamDecision, ExamEvent, ExamSimilarity,
                          GroupMember, Notification, Quiz, QuizQuestion as Question)
from judge.utils import ai_suspicion, exam_params, quiz_scoring as scoring, youtube
from judge.utils.gradebook import THRESHOLDS
from judge.utils.notifications import notify

logger = logging.getLogger('judge.exams')

MERGE_SECONDS = 4          # the same event again within this time is kept but counts as one
GRACE_SECONDS = 20         # answers that arrive this late after the deadline (network) still count
MAX_EVENTS = 500           # events kept for one attempt: a broken page cannot fill the table
MAX_ATTEMPTS = 20
MAX_DURATION = 600         # minutes
MAX_QUESTIONS = 200        # questions in one variant
SIMILAR_RATIO = 0.85
SIMILAR_MIN_LENGTH = 40
FAST_TYPES = (Question.SINGLE, Question.MULTI, Question.TRUEFALSE, Question.ORDER, Question.TEXT, Question.WORD,
              Question.CODE, Question.SLIDER, Question.MATCH, Question.FILL, Question.NUMBER)

KINDS = (
    ('form', gettext_lazy('Форма')),
    ('control', gettext_lazy('Контрольная')),
    ('practice', gettext_lazy('Самопроверка')),
    ('homework', gettext_lazy('Домашняя работа')),
    ('entrance', gettext_lazy('Входной тест')),
    ('survey', gettext_lazy('Опрос')),
    ('final', gettext_lazy('Итоговый тест')),
    ('adaptive', gettext_lazy('Адаптивный')),
    ('material', gettext_lazy('По материалу')),
)
KIND_NAMES = dict(KINDS)
PLAIN_KINDS = ('form', 'survey')    # forms that collect answers, with no test behind them
DEFAULT_KIND = 'form'
SCALES = ('five', 'hundred', 'points')
SHOW_RESULT = ('none', 'score', 'answers', 'full')
SHOW_WHEN = ('submit', 'close', 'checked')
POLICIES = ('best', 'last', 'first')
ACCESS = ('link', 'group', 'list')
PROTECTION = ('off', 'soft', 'strict')
AI_MODES = ('off', 'hint', 'score')
NAVIGATION = ('free', 'forward')
THEMES = ('plain', 'steppe', 'lake', 'night', 'felt')
PROTECTION_ITEMS = ('fullscreen', 'watermark', 'no_copy', 'track_leave', 'printscreen', 'fast_answers',
                    'similarity', 'blur')
LANGUAGES = ('', 'ru', 'ky', 'en')     # '': the language the student chose on the site
MAX_QUESTION_SECONDS = 600
MAX_REMIND_HOURS = 72
MAX_VARIANTS = 30          # fixed variants (tickets) of one test
MAX_MATERIAL = 20000
MAX_ASSISTANTS = 10       # characters of the text to read before the questions
LEVELS = (Question.EASY, Question.MEDIUM, Question.HARD)
MANY_VARIANTS = 10 ** 6    # more different sets than this are shown as "more than"

BASE = {
    # general
    'guests': False, 'access': 'link', 'allowed': [], 'assistants': [], 'password': '', 'attempts': 1, 'policy': 'best',
    'duration': 0, 'closed_text': '', 'required_all': False, 'require_name': False, 'question_seconds': 0,
    'variants': 0, 'baseline': '', 'material': '', 'material_video': '', 'anonymous': False,
    # presentation
    'shuffle_questions': True, 'shuffle_options': True, 'one_per_page': True, 'navigation': 'free',
    'progress': True, 'theme': 'plain', 'after_message': '', 'language': '', 'instant_feedback': False,
    'adaptive': False, 'show_chart': False,
    # grading
    'graded': True, 'scale': 'five', 'thresholds': dict(THRESHOLDS), 'partial': True, 'ai_check': 'off',
    'show_result': 'score', 'show_when': 'submit', 'appeals': False, 'appeal_days': 3, 'journal': 'button',
    'ai_overflow': 'manual',
    # protection
    'protection': 'soft', 'fullscreen': False, 'watermark': True, 'no_copy': True, 'track_leave': True,
    'printscreen': True, 'fast_answers': True, 'similarity': True, 'blur': True, 'fast_seconds': 3,
    'show_violations': False, 'leave_limit': 0,
    # notifications
    'notify_open': True, 'notify_graded': True, 'remind_hours': 1, 'notify_done': True,
}
FLAGS = ('guests', 'required_all', 'require_name', 'shuffle_questions', 'shuffle_options', 'one_per_page', 'progress',
         'graded', 'partial', 'appeals', 'show_violations', 'notify_open', 'notify_graded', 'notify_done',
         'instant_feedback', 'adaptive', 'anonymous', 'show_chart') + \
    PROTECTION_ITEMS

PRESETS = {
    # A form that collects answers, as Google Forms does by default: no marks, no protection, everything on one page,
    # anyone with the link, no name asked (the form asks what it needs), as many answers as people send.
    'form': {'attempts': 0, 'duration': 0, 'graded': False, 'show_result': 'none', 'protection': 'off',
             'shuffle_questions': False, 'shuffle_options': False, 'one_per_page': False, 'guests': True,
             'anonymous': True, 'require_name': False, 'appeals': False, 'notify_open': False, 'notify_graded': False,
             'remind_hours': 0, 'ai_check': 'off'},
    'control': {'attempts': 1, 'duration': 40, 'show_result': 'score', 'show_when': 'checked', 'protection': 'strict',
                'fullscreen': True, 'navigation': 'free', 'appeals': True, 'require_name': True},
    'practice': {'attempts': 0, 'duration': 0, 'show_result': 'full', 'show_when': 'submit', 'protection': 'off',
                 'policy': 'best', 'graded': False, 'scale': 'hundred', 'instant_feedback': True},
    'homework': {'attempts': 2, 'duration': 0, 'show_result': 'answers', 'show_when': 'close', 'protection': 'soft',
                 'policy': 'best'},
    'entrance': {'attempts': 1, 'duration': 30, 'show_result': 'score', 'show_when': 'submit', 'protection': 'soft',
                 'scale': 'hundred'},
    'survey': {'attempts': 1, 'duration': 0, 'graded': False, 'show_result': 'none', 'protection': 'off',
               'shuffle_questions': False, 'shuffle_options': False, 'guests': True, 'anonymous': True,
               'show_chart': True},
    'final': {'attempts': 1, 'duration': 30, 'show_result': 'score', 'show_when': 'submit', 'protection': 'soft',
              'scale': 'hundred'},
    'adaptive': {'attempts': 1, 'duration': 0, 'show_result': 'score', 'show_when': 'submit', 'protection': 'soft',
                 'scale': 'hundred', 'adaptive': True},
    'material': {'attempts': 2, 'duration': 0, 'show_result': 'answers', 'show_when': 'submit', 'protection': 'soft',
                 'policy': 'best'},
}


class ExamError(Exception):
    pass


# ---------------------------------------------------------------- settings

def preset(kind):
    cfg = dict(BASE, thresholds=dict(THRESHOLDS), allowed=[], assistants=[])
    cfg.update(PRESETS.get(kind, {}))
    if cfg['protection'] == 'off':
        for item in PROTECTION_ITEMS:
            cfg[item] = False
    if not cfg['track_leave']:
        cfg['leave_limit'] = 0
    return cfg


def _flag(value):
    return value in (True, 1, '1', 'on', 'true', 'yes')


def _int(value, low, high, default):
    try:
        value = int(float(str(value).replace(',', '.')))
    except (TypeError, ValueError):
        return default
    return min(max(value, low), high)


def _choice(value, choices, default):
    return value if value in choices else default


def clean_usernames(raw):
    if isinstance(raw, str):
        raw = raw.replace(',', '\n').split()
    if not isinstance(raw, (list, tuple)):
        return []
    names = []
    for name in raw:
        name = str(name).strip().lstrip('@')[:100]
        if name and name.lower() not in {n.lower() for n in names}:
            names.append(name)
    return names[:500]


def clean_settings(raw, kind='control', base=None):
    """Settings from the database or the form; a broken or missing value takes the default of the kind."""
    cfg = dict(base) if base else preset(kind)
    for key, value in BASE.items():
        cfg.setdefault(key, value)
    raw = raw if isinstance(raw, dict) else {}
    for key in FLAGS:
        if key in raw:
            cfg[key] = _flag(raw[key])
    choices = {'access': ACCESS, 'policy': POLICIES, 'navigation': NAVIGATION, 'theme': THEMES, 'scale': SCALES,
               'ai_check': AI_MODES, 'show_result': SHOW_RESULT, 'show_when': SHOW_WHEN,
               'journal': ('auto', 'button'), 'ai_overflow': ('manual', 'tomorrow'), 'protection': PROTECTION,
               'language': LANGUAGES}
    for key, allowed in choices.items():
        if key in raw:
            cfg[key] = _choice(raw[key], allowed, cfg[key])
    numbers = {'attempts': (0, MAX_ATTEMPTS), 'duration': (0, MAX_DURATION), 'appeal_days': (1, 30),
               'fast_seconds': (1, 30), 'question_seconds': (0, MAX_QUESTION_SECONDS), 'leave_limit': (0, 10),
               'remind_hours': (0, MAX_REMIND_HOURS), 'variants': (0, MAX_VARIANTS)}
    for key, (low, high) in numbers.items():
        if key in raw:
            cfg[key] = _int(raw[key], low, high, cfg[key])
    for key, limit in (('password', 60), ('closed_text', 500), ('after_message', 1000), ('baseline', 12)):
        if key in raw:
            cfg[key] = str(raw[key] or '').strip()[:limit]
    if 'material' in raw:
        cfg['material'] = str(raw['material'] or '').replace('\r\n', '\n').strip()[:MAX_MATERIAL]
    if 'material_video' in raw:
        link = str(raw['material_video'] or '').strip()[:300]
        cfg['material_video'] = link if link and youtube.parse(link) else ''
    if 'allowed' in raw:
        cfg['allowed'] = clean_usernames(raw['allowed'])
    if 'assistants' in raw:
        cfg['assistants'] = clean_usernames(raw['assistants'])[:MAX_ASSISTANTS]
    thresholds = raw.get('thresholds')
    if isinstance(thresholds, dict):
        five = _int(thresholds.get('5'), 1, 100, cfg['thresholds']['5'])
        four = _int(thresholds.get('4'), 1, 100, cfg['thresholds']['4'])
        three = _int(thresholds.get('3'), 1, 100, cfg['thresholds']['3'])
        if five > four > three:
            cfg['thresholds'] = {'5': five, '4': four, '3': three}
    if cfg['protection'] == 'off':
        for item in PROTECTION_ITEMS:
            cfg[item] = False
    if not cfg['track_leave']:
        cfg['leave_limit'] = 0
    if not cfg['graded']:
        cfg['ai_check'] = 'off'
        cfg['appeals'] = False
    if cfg['access'] == 'group':
        cfg['guests'] = False
    if cfg['question_seconds'] or cfg['adaptive']:
        # A time for every question, or the next question chosen by the last answer: one question on the screen,
        # and no way back.
        cfg['one_per_page'] = True
        cfg['navigation'] = 'forward'
    if cfg['adaptive']:
        cfg['variants'] = 0
    return cfg


def settings_of(exam):
    return clean_settings(exam.settings, exam.kind, base=preset(exam.kind))


# ---------------------------------------------------------------- the variant

def pool_questions(quiz):
    return list(quiz.questions.order_by('order', 'id').prefetch_related('options'))


def bank_of(profile, create=True):
    """The teacher's question bank: a hidden quiz of their own."""
    bank = Quiz.objects.filter(author=profile, purpose=Quiz.BANK, is_deleted=False).first()
    if bank is None and create:
        from judge.views.quiz_editor import new_key
        bank = Quiz.objects.create(author=profile, title=_('Банк вопросов'), purpose=Quiz.BANK, key=new_key(),
                                   access=Quiz.LINK)
    return bank


def chosen_questions(exam, seed):
    """[(question, points or None)] of one variant, in the order before shuffling."""
    blocks = list(exam.blocks.all())
    if not blocks:
        return [(q, None) for q in pool_questions(exam.pool)]
    rng = random.Random(seed)
    used, result = set(), []
    bank = None
    for block in blocks:
        if block.source == block.BANK:
            bank = bank or bank_of(exam.author, create=False)
            source = bank
        else:
            source = exam.pool
        if source is None:
            continue
        queryset = source.questions.exclude(type=Question.SECTION).prefetch_related('options')
        if block.topic:
            queryset = queryset.filter(topic__iexact=block.topic)
        if block.difficulty:
            queryset = queryset.filter(difficulty=block.difficulty)
        found = [q for q in queryset.order_by('order', 'id') if q.id not in used]
        picked = rng.sample(found, min(block.count, len(found)))
        picked.sort(key=lambda q: (q.order, q.id))
        for question in picked:
            used.add(question.id)
            result.append((question, block.points))
    return result


def block_counts(exam):
    """[(block, questions that fit)] so the teacher sees when a block asks for more than there is."""
    bank = None
    result = []
    for block in exam.blocks.all():
        if block.source == block.BANK:
            bank = bank or bank_of(exam.author, create=False)
            source = bank
        else:
            source = exam.pool
        if source is None:
            result.append((block, 0))
            continue
        queryset = source.questions.exclude(type=Question.SECTION)
        if block.topic:
            queryset = queryset.filter(topic__iexact=block.topic)
        if block.difficulty:
            queryset = queryset.filter(difficulty=block.difficulty)
        result.append((block, queryset.count()))
    return result


def variant_count(rows):
    """How many different sets of questions the blocks give ([(block, found)]); None without blocks."""
    if not rows:
        return None
    total = 1
    for block, found in rows:
        total *= math.comb(found, min(block.count, found)) if found else 1
        if total > MANY_VARIANTS:
            return MANY_VARIANTS + 1
    return total


def same_for_all(rows):
    """Numbers of the blocks that take every question that fits (every student gets the same ones)."""
    return [n for n, (block, found) in enumerate(rows, 1) if found and block.count >= found]


def fixed_seed(exam, number):
    return '%s:v%d' % (exam.key, number)


def print_variants(exam, cfg, numbers):
    """The variants for paper: [(number, [entry])]; the same tickets the students get online."""
    letters = 'АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЩЭЮЯ'
    result = []
    for number in numbers:
        entries = build_variant(exam, fixed_seed(exam, number), cfg)
        for entry in entries:
            entry['marks'] = [letters[n] if n < len(letters) else str(n + 1) for n in range(len(entry['options']))]
        result.append((number, entries))
    return result


def next_variant_no(exam, cfg):
    """The ticket for a new student: the variants go round in turn, so neighbours get different ones."""
    count = cfg.get('variants') or 0
    if not count:
        return 0
    taken = exam.attempts.filter(number=1).count()
    return taken % count + 1


def level_of(question):
    return question.difficulty or Question.MEDIUM


def adaptive_candidates(exam):
    """(questions to choose from, how many to ask) for an adaptive test: the blocks give the topics and the count,
    the difficulty of a block is left out (the test chooses it)."""
    blocks = list(exam.blocks.all())
    if not blocks:
        questions = [q for q in pool_questions(exam.pool) if q.type != Question.SECTION]
        return questions, len(questions)
    found, total, bank = {}, 0, None
    for block in blocks:
        if block.source == block.BANK:
            bank = bank or bank_of(exam.author, create=False)
            source = bank
        else:
            source = exam.pool
        if source is None:
            continue
        queryset = source.questions.exclude(type=Question.SECTION).prefetch_related('options')
        if block.topic:
            queryset = queryset.filter(topic__iexact=block.topic)
        for question in queryset.order_by('order', 'id'):
            found.setdefault(question.id, question)
        total += block.count
    return list(found.values()), min(total, len(found))


def adaptive_pick(candidates, used, level, rng):
    """A question of this level not asked yet, else of the nearest level."""
    at = LEVELS.index(level) if level in LEVELS else 1
    for step in sorted(range(len(LEVELS)), key=lambda n: (abs(n - at), -n if level == Question.HARD else n)):
        left = [q for q in candidates if q.id not in used and level_of(q) == LEVELS[step]]
        if left:
            return rng.choice(left)
    return None


def adaptive_next(attempt, answer, entry, cfg):
    """After the answer to the last question: the next one, harder after full points, easier otherwise.
    Returns the new entry or None."""
    with transaction.atomic():
        attempt = ExamAttempt.objects.select_for_update().get(id=attempt.id)
        plan = attempt.plan or {}
        if answer.index != len(attempt.variant) - 1 or len(attempt.variant) >= plan.get('total', 0):
            return None
        level = plan.get('level', Question.MEDIUM)
        at = LEVELS.index(level) if level in LEVELS else 1
        if entry['scored'] and not answer.needs_review:
            full = answer.value is not None and (answer.auto_points or 0) >= entry['points'] - 1e-9
            at = min(at + 1, len(LEVELS) - 1) if full else max(at - 1, 0)
        candidates, _total = adaptive_candidates(attempt.exam)
        rng = random.Random('%s:%d' % (attempt.id, len(attempt.variant)))
        question = adaptive_pick(candidates, {e['qid'] for e in attempt.variant}, LEVELS[at], rng)
        if question is None:
            attempt.plan = dict(plan, total=len(attempt.variant))
            attempt.save(update_fields=['plan'])
            return None
        new = entry_of(question, '%s:%d' % (attempt.id, question.id), cfg)
        attempt.variant = attempt.variant + [new]
        attempt.plan = dict(plan, level=level_of(question))
        attempt.max_score = round(sum(e['points'] for e in attempt.variant if e['scored']), 2)
        attempt.save(update_fields=['variant', 'plan', 'max_score'])
    return new


def feedback_of(answer, entry):
    """What a practice test shows right after an answer: right or not, the right answer and the explanation."""
    if not entry['scored'] or answer.value is None or answer.auto_points is None or answer.needs_review:
        return None
    points = answer.auto_points or 0
    return {'right': points >= entry['points'] - 1e-9, 'partial': 0 < points < entry['points'] - 1e-9,
            'points': points, 'max': entry['points'], 'correct': entry.get('correct') or '',
            'explanation': entry.get('explanation') or ''}


def has_material(cfg):
    return bool(cfg['material'] or cfg['material_video'])


def material_of(cfg):
    """The text (as html) and the video to study before the questions; None without them."""
    if not has_material(cfg):
        return None
    video = youtube.parse(cfg['material_video']) if cfg['material_video'] else None
    return {'html': html(cfg['material']) if cfg['material'] else '',
            'video': {'id': video[0], 'start': video[1]} if video else None}


def shuffled(items, seed):
    items = list(items)
    random.Random(seed).shuffle(items)
    return items


def image_url(field):
    return field.url if field else ''


def html(text):
    return str(markdown(text, 'comment')) if text else ''


def option_label(option, n):
    return option.text or (_('Картинка %d') % (n + 1))


def entry_of(question, seed, cfg, points=None):
    """Everything about one question of a variant. The fields `key`, `correct`, `explanation`, `rubric` are for
    checking and the result page: public_entry() leaves them out of what the student's page gets."""
    data = question.data or {}
    t = question.type
    options = list(question.options.all())
    key = scoring.build_key(question)
    values = {}
    text = question.text
    if t == Question.NUMBER and data.get('params'):
        params = exam_params.clean_params(data.get('params'))
        values = exam_params.pick(params, seed)
        text = exam_params.substitute(text, values)
        if data.get('formula'):
            try:
                key['answer'] = exam_params.evaluate(data['formula'], values)
            except exam_params.FormulaError:
                pass
    scored = t not in Question.EXAM_UNSCORED and question.weight != 0
    entry = {
        'qid': question.id, 'type': t, 'type_name': str(question.get_type_display()), 'text': html(text),
        'code': question.code, 'lang': question.code_language, 'image': image_url(question.image),
        'points': float(points if points is not None else question.points) if scored else 0.0,
        'scored': scored, 'required': bool(question.required), 'topic': question.topic, 'values': values,
        'key': key, 'explanation': html(question.explanation), 'rubric': question.rubric or {},
        'source_text': text[:2000],
    }
    if question.youtube_id:
        entry['video'] = {'id': question.youtube_id, 'start': question.youtube_start}
    labels = {o.id: option_label(o, n) for n, o in enumerate(options)}
    if t == Question.ORDER or (cfg.get('shuffle_options') and t in (Question.SINGLE, Question.MULTI, Question.CODE)):
        mixed = shuffled(options, seed)
        if t == Question.ORDER and len(mixed) > 1 and [o.id for o in mixed] == [o.id for o in options]:
            mixed = mixed[1:] + mixed[:1]
        options = mixed
    entry['options'] = [{'id': o.id, 'text': o.text, 'image': image_url(o.image)} for o in options]
    entry['labels'] = {str(k): v for k, v in labels.items()}
    if t == Question.WORD:
        letters = list(scoring.normalize_text(data.get('word', '')).replace(' ', '').upper())
        mixed = shuffled(letters, seed)
        if len(letters) > 1 and mixed == letters:
            mixed = mixed[1:] + mixed[:1]
        entry['letters'] = mixed
        entry['options'] = []
    elif t in (Question.TEXT, Question.CLOUD, Question.OPEN) or (t == Question.CODE and data.get('input')):
        entry['input'] = True
        entry['options'] = []
        entry['multiline'] = t == Question.OPEN
    elif t == Question.SLIDER:
        entry['slider'] = {'min': data.get('min', 0), 'max': data.get('max', 100), 'step': data.get('step', 1),
                           'unit': data.get('unit', '')}
        entry['options'] = []
    elif t == Question.PIN:
        entry['options'] = []
    elif t == Question.MATCH:
        pairs = data.get('pairs') or []
        right = shuffled(list(enumerate(pairs)), seed)
        if len(right) > 1 and [i for i, _p in right] == list(range(len(pairs))):
            right = right[1:] + right[:1]
        entry['match'] = {'left': [p[0] for p in pairs], 'right': [{'i': i, 'text': p[1]} for i, p in right]}
        entry['options'] = []
    elif t == Question.FILL:
        entry['fill'] = scoring.fill_parts(data)
        entry['options'] = []
    elif t == Question.NUMBER:
        entry['unit'] = str(data.get('unit') or '')
        entry['options'] = []
    elif t == Question.SCALE:
        entry['scale'] = {'min': int(data.get('min', 1)), 'max': int(data.get('max', 5)),
                          'left': str(data.get('left') or ''), 'right': str(data.get('right') or '')}
        entry['options'] = []
    elif t == Question.GRID:
        entry['grid'] = {'rows': list(data.get('rows') or []), 'cols': list(data.get('cols') or []),
                         'multi': bool(data.get('multi'))}
        entry['options'] = []
    elif t in (Question.DATE, Question.TIME):
        entry['field'] = t
        entry['options'] = []
    elif t == Question.FILE:
        from judge.utils import form_files
        kind = data.get('kind') or 'any'
        entry['file'] = {'kind': kind, 'size': int(data.get('size') or 10), 'accept': form_files.accept(kind)}
        entry['options'] = []
    elif t == Question.SECTION:
        entry['section'] = True
        entry['title'] = str(data.get('title') or '')
        entry['options'] = []
    entry['correct'] = correct_text(question, entry)
    return entry


def correct_text(question, entry):
    data = question.data or {}
    t = question.type
    options = list(question.options.all())
    if t == Question.ORDER:
        return ' → '.join(option_label(o, n) for n, o in enumerate(options))
    if t == Question.WORD:
        return str(data.get('word', '')).upper()
    if t == Question.TEXT or (t == Question.CODE and data.get('input')):
        return ' / '.join(str(a) for a in data.get('answers', []))
    if t == Question.SLIDER:
        return ('%s %s' % (data.get('answer', ''), data.get('unit', ''))).strip()
    if t == Question.PIN:
        return _('отмеченная область на картинке')
    if t == Question.MATCH:
        return '; '.join('%s → %s' % (left, right) for left, right in data.get('pairs') or [])
    if t == Question.FILL:
        return '; '.join(' / '.join(alts) for alts in scoring.fill_blanks(data))
    if t == Question.NUMBER:
        answer = entry['key'].get('answer', 0)
        text = ('%.6g' % answer) if isinstance(answer, float) else str(answer)
        unit = str(data.get('unit') or '')
        return ('%s %s' % (text, unit)).strip()
    if t == Question.OPEN:
        return str((question.rubric or {}).get('reference') or '')
    if t in Question.EXAM_UNSCORED:
        return ''
    return ', '.join(option_label(o, n) for n, o in enumerate(options) if o.is_correct)


PRIVATE_FIELDS = ('key', 'correct', 'explanation', 'rubric', 'labels', 'source_text', 'values')


def public_entry(entry, index, total, number=None):
    """What the student's page gets of one question; `number` is its number among the questions (sections are
    not counted)."""
    data = {k: v for k, v in entry.items() if k not in PRIVATE_FIELDS}
    if entry.get('match'):
        # The right parts are numbered by their place in the mixed list: their own numbers would give the pairs away.
        data['match'] = {'left': entry['match']['left'],
                         'right': [{'i': n, 'text': r['text']} for n, r in enumerate(entry['match']['right'])]}
    data.update({'i': index, 'n': total})
    if number is not None:
        data['num'] = number
    return data


def answerable(entry):
    return entry['type'] not in Question.NO_ANSWER


def public_entries(variant, total=None):
    """public_entry() of every question, numbered without the sections; `total` the questions in all."""
    result, number = [], 0
    for index, entry in enumerate(variant):
        if answerable(entry):
            number += 1
        result.append(public_entry(entry, index, total if total is not None else len(variant),
                                   number if answerable(entry) else 0))
    return result


def match_from_page(entry, raw):
    """Places in the mixed list (what the page sends) -> numbers of the right parts (what is stored)."""
    if not entry.get('match') or not isinstance(raw, list):
        return raw
    right = entry['match']['right']
    result = []
    for value in raw:
        try:
            place = int(value)
        except (TypeError, ValueError):
            result.append(None)
            continue
        result.append(right[place]['i'] if 0 <= place < len(right) else -1)
    return result


def match_to_page(entry, value):
    """A stored answer back to places in the mixed list, for the page."""
    if not entry.get('match') or not isinstance(value, list):
        return value
    places = {r['i']: n for n, r in enumerate(entry['match']['right'])}
    return [places.get(v) for v in value]


def build_variant(exam, seed, cfg, live=False):
    picked = chosen_questions(exam, seed)[:MAX_QUESTIONS]
    # A form with sections keeps its order: the questions belong to their sections.
    has_sections = any(question.type == Question.SECTION for question, _points in picked)
    if cfg.get('shuffle_questions') and not live and not has_sections:
        picked = shuffled(picked, seed)
    return [entry_of(question, '%s:%d' % (seed, question.id), cfg, points) for question, points in picked]


# ---------------------------------------------------------------- access

def attempts_of(exam, profile=None, token=''):
    queryset = exam.attempts.all()
    if profile is not None:
        return queryset.filter(profile=profile)
    if token:
        return queryset.filter(profile=None, guest_token=token)
    return queryset.none()


def is_member(exam, profile):
    if exam.group_id is None:
        return False
    return GroupMember.objects.filter(group_id=exam.group_id, profile=profile, is_removed=False).exists()


def entry_problem(exam, user, cfg=None, token='', password_ok=False):
    """Why this person cannot start an attempt now (a message), or '' when they can."""
    cfg = cfg or settings_of(exam)
    if exam.is_deleted or exam.is_hidden:
        return _('Форма недоступна.')
    if not exam.accepting():
        if exam.opens_at and timezone.now() < exam.opens_at and exam.is_open:
            return _('Форма откроется %s.') % timezone.localtime(exam.opens_at).strftime('%d.%m.%Y %H:%M')
        return cfg['closed_text'] or _('Форма закрыта.')
    if not exam.pool.questions.exists() and not exam.blocks.exists():
        return _('В форме нет вопросов.')
    authenticated = user.is_authenticated
    if not authenticated and not cfg['guests']:
        return _('Чтобы заполнить форму, войдите на сайт.')
    if authenticated and not exam.can_edit(user):
        profile = user.profile
        if cfg['access'] == 'group' and not is_member(exam, profile):
            return _('Форма только для учеников класса.')
        if cfg['access'] == 'list' and user.username.lower() not in {n.lower() for n in cfg['allowed']}:
            return _('Вас нет в списке участников.')
    elif not authenticated and cfg['access'] != 'link':
        return _('Чтобы заполнить форму, войдите на сайт.')
    if cfg['password'] and not password_ok and not (authenticated and exam.can_edit(user)):
        return 'password'
    return ''


def attempts_left(exam, cfg, profile=None, token=''):
    """How many more attempts this person may start (None: unlimited)."""
    done = attempts_of(exam, profile, token).exclude(status=ExamAttempt.ACTIVE)
    retakes = done.filter(may_retake=True).count()
    if cfg['attempts'] == 0:
        return None
    return max(cfg['attempts'] + retakes - done.count(), 0)


def device_of(request):
    agent = request.META.get('HTTP_USER_AGENT', '')[:400]
    return hashlib.sha1(agent.encode()).hexdigest()[:16]


def ip_of(request):
    return request.META.get('REMOTE_ADDR') or None


# ---------------------------------------------------------------- attempts

def active_attempt(exam, profile=None, token=''):
    attempt = attempts_of(exam, profile, token).filter(status=ExamAttempt.ACTIVE).order_by('-started').first()
    if attempt is not None and overdue(attempt):
        submit(attempt, by_timer=True)
        return None
    return attempt


def overdue(attempt, now=None):
    now = now or timezone.now()
    if attempt.status != ExamAttempt.ACTIVE:
        return False
    if attempt.deadline and now > attempt.deadline + timedelta(seconds=GRACE_SECONDS):
        return True
    exam = attempt.exam
    if exam.closes_at and now > exam.closes_at + timedelta(seconds=GRACE_SECONDS):
        return True
    return False


def start(exam, request, profile=None, guest_name='', guest_group='', token=''):
    """A new attempt (the caller has checked entry_problem and attempts_left)."""
    cfg = settings_of(exam)
    now = timezone.now()
    with transaction.atomic():
        Exam.objects.select_for_update().filter(id=exam.id).first()   # two quick presses make one attempt
        current = attempts_of(exam, profile, token).filter(status=ExamAttempt.ACTIVE).first()
        if current is not None:
            return current
        number = attempts_of(exam, profile, token).count() + 1
        live = exam.mode == Exam.LIVE
        variant_no = 0 if cfg['adaptive'] and not live else next_variant_no(exam, cfg)
        seed = fixed_seed(exam, variant_no) if variant_no else secrets.token_hex(8)
        plan = {}
        if cfg['adaptive'] and not live:
            candidates, total = adaptive_candidates(exam)
            first = adaptive_pick(candidates, set(), Question.MEDIUM, random.Random(seed))
            variant = [entry_of(first, '%s:%d' % (seed, first.id), cfg)] if first and total else []
            plan = {'total': total, 'level': level_of(first) if first else Question.MEDIUM}
        else:
            variant = build_variant(exam, seed, cfg, live=live)
        if not variant:
            raise ExamError(_('В форме нет вопросов.'))
        deadline = None
        if cfg['duration'] and not live:
            deadline = now + timedelta(minutes=cfg['duration'])
        if exam.closes_at and (deadline is None or exam.closes_at < deadline):
            deadline = exam.closes_at
        attempt = ExamAttempt.objects.create(
            exam=exam, profile=profile, guest_name=guest_name[:120], guest_group=guest_group[:60],
            guest_token=token if profile is None else '', number=number, variant=variant, variant_no=variant_no,
            plan=plan, deadline=deadline,
            started=now, device=device_of(request), ip=ip_of(request),
            max_score=round(sum(e['points'] for e in variant if e['scored']), 2))
    return attempt


def check_presence(attempt, request):
    """Another device or IP during the attempt is recorded (once per change)."""
    device, ip = device_of(request), ip_of(request)
    if attempt.device and device != attempt.device:
        record_event(attempt, ExamEvent.DEVICE, ip=ip)
        attempt.device = device
        ExamAttempt.objects.filter(id=attempt.id).update(device=device)
    if attempt.ip and ip and ip != attempt.ip:
        record_event(attempt, ExamEvent.IP, detail=ip, ip=ip)
        attempt.ip = ip
        ExamAttempt.objects.filter(id=attempt.id).update(ip=ip)


def record_event(attempt, kind, detail='', ip=None):
    if attempt.status != ExamAttempt.ACTIVE or kind not in dict(ExamEvent.KINDS):
        return None
    now = timezone.now()
    if attempt.event_log.count() >= MAX_EVENTS:
        return None
    counted = not attempt.event_log.filter(kind=kind, time__gte=now - timedelta(seconds=MERGE_SECONDS)).exists()
    event = ExamEvent.objects.create(attempt=attempt, kind=kind, time=now, counted=counted, detail=detail[:200],
                                     ip=ip)
    if counted:
        ExamAttempt.objects.filter(id=attempt.id).update(events=F('events') + 1)
        attempt.events += 1
        if kind in LEAVES:
            limit = settings_of(attempt.exam)['leave_limit']
            if limit and leaves_of(attempt) >= limit:
                submit(attempt)   # what is answered counts
    return event


LEAVES = ('hidden', 'blur')


def leaves_of(attempt):
    """Times the student left the test page (one leave can be seen as both a hidden tab and a lost focus)."""
    return attempt.event_log.filter(kind__in=LEAVES, counted=True).count()


def live_index(exam):
    live = exam.live or {}
    if live.get('status') != 'question':
        return None
    return live.get('index', 0)


def save_answer(attempt, index, raw, time_ms=0, signals=None, uploaded=False):
    """Checks and stores one answer; returns the ExamAnswer. Raises ExamError when it cannot be accepted.
    `uploaded`: the value of a question «Файл», made by the upload itself (the page can only clear it)."""
    if attempt.status != ExamAttempt.ACTIVE:
        raise ExamError(_('Работа уже сдана.'))
    if overdue(attempt):
        submit(attempt, by_timer=True)
        raise ExamError(_('Время вышло, работа сдана.'))
    variant = attempt.variant
    if not isinstance(index, int) or not 0 <= index < len(variant):
        raise ExamError(_('Нет такого вопроса.'))
    exam = attempt.exam
    cfg = settings_of(exam)
    if exam.mode == Exam.LIVE:
        current = live_index(exam)
        if current is None or current != index or live_question_left(exam, cfg) == 0:
            raise ExamError(_('Этот вопрос сейчас закрыт.'))
    elif cfg['navigation'] == 'forward' and index < attempt.position:
        raise ExamError(_('К прошлым вопросам вернуться нельзя.'))
    elif cfg['question_seconds'] and question_left(attempt, index, cfg) == 0:
        move_on(attempt, index + 1)
        raise ExamError(_('Время на вопрос вышло.'))
    if has_material(cfg) and 'm' not in (attempt.timing or {}):
        raise ExamError(_('Сначала изучите материал.'))
    entry = variant[index]
    if entry['type'] in Question.NO_ANSWER:
        raise ExamError(_('Нет такого вопроса.'))
    if entry['type'] == Question.FILE and raw not in (None, '') and not uploaded:
        raise ExamError(_('Неверный формат ответа.'))
    key = entry['key']
    raw = match_from_page(entry, raw)
    value = None if raw is None or raw == '' else scoring.clean_value(key, raw)
    if raw not in (None, '', []) and value is None:
        raise ExamError(_('Неверный формат ответа.'))
    try:
        time_ms = max(0, min(int(time_ms or 0), 24 * 3600 * 1000))
    except (TypeError, ValueError):
        time_ms = 0
    answer, created = ExamAnswer.objects.get_or_create(attempt=attempt, index=index,
                                                       defaults={'question_key': entry['qid']})
    if cfg['instant_feedback'] and not created and answer.value is not None and exam.mode != Exam.LIVE:
        raise ExamError(_('Ответ уже принят.'))
    if entry['type'] == Question.FILE and answer.value and answer.value != value:
        from judge.utils import form_files
        form_files.remove(answer.value)
    answer.value = value
    answer.time_ms = time_ms
    if entry['type'] == Question.OPEN:
        answer.signals = ai_suspicion.merged(answer.signals, signals)
    grade_automatically(answer, entry, cfg)
    is_fast = bool(cfg['fast_answers'] and value is not None and entry['type'] in FAST_TYPES and
                   time_ms and time_ms < cfg['fast_seconds'] * 1000 and len(entry.get('source_text') or '') > 40)
    if is_fast and not answer.is_fast:
        record_event(attempt, ExamEvent.FAST, detail=str(index + 1))
    answer.is_fast = answer.is_fast or is_fast
    answer.save()
    position = index + 1 if cfg['navigation'] == 'forward' else index
    if cfg['adaptive'] and exam.mode != Exam.LIVE:
        new = adaptive_next(attempt, answer, entry, cfg)
        if new is not None:
            attempt.variant = attempt.variant + [new]
            answer.next_entry = public_entry(new, len(attempt.variant) - 1, (attempt.plan or {}).get('total', 0))
    move_on(attempt, position)
    if cfg['instant_feedback'] and exam.mode != Exam.LIVE:
        answer.feedback = feedback_of(answer, entry)
    return answer


def mark_read(attempt):
    """The student has studied the material: the questions open."""
    if 'm' not in (attempt.timing or {}):
        attempt.timing = dict(attempt.timing or {}, m=int(timezone.now().timestamp()))
        ExamAttempt.objects.filter(id=attempt.id).update(timing=attempt.timing)


def move_on(attempt, position):
    if position > attempt.position:
        ExamAttempt.objects.filter(id=attempt.id, position__lt=position).update(position=position)
        attempt.position = position
    if settings_of(attempt.exam)['question_seconds'] and attempt.exam.mode != Exam.LIVE:
        open_question(attempt, attempt.position)


# ---------------------------------------------------------------- time for one question

def open_question(attempt, index):
    """Remembers when the question was first shown: its time counts from then, a reload does not restart it."""
    if not 0 <= index < len(attempt.variant):
        return
    timing = dict(attempt.timing or {})
    if str(index) in timing:
        return
    timing[str(index)] = timezone.now().timestamp()
    attempt.timing = timing
    ExamAttempt.objects.filter(id=attempt.id).update(timing=timing)


def question_left(attempt, index, cfg):
    """Seconds left for one question of a self-paced attempt (None: no limit or not shown yet)."""
    limit = cfg['question_seconds']
    opened = (attempt.timing or {}).get(str(index))
    if not limit or opened is None:
        return None
    left = opened + limit + GRACE_SECONDS - timezone.now().timestamp()
    return max(math.ceil(left), 0)


def live_question_left(exam, cfg=None):
    """Seconds left for the question open in a live test (None: no limit)."""
    cfg = cfg or settings_of(exam)
    live = exam.live or {}
    if not cfg['question_seconds'] or live.get('status') != 'question' or not live.get('opened'):
        return None
    left = live['opened'] + cfg['question_seconds'] + GRACE_SECONDS - timezone.now().timestamp()
    return max(math.ceil(left), 0)


def shown_left(left):
    """What the page counts down: the grace for the network is not shown."""
    return None if left is None else max(left - GRACE_SECONDS, 0)


def reviews_open(cfg):
    """Open answers wait for checking only where the work is marked or its result is shown: a form that only
    collects answers (as in Google Forms) never leaves the person at «проверка»."""
    return bool(cfg['graded']) or cfg['show_result'] != 'none'


def grade_automatically(answer, entry, cfg):
    """Points of an answer that can be checked without a person; open answers are left for checking."""
    value = answer.value
    if entry['type'] == Question.OPEN:
        answer.auto_points = None
        answer.needs_review = bool(value) and entry['scored'] and reviews_open(cfg)
        if answer.final_points is None and not value:
            answer.auto_points = 0
        return
    answer.needs_review = False
    if value is None or not entry['scored']:
        answer.auto_points = 0
        return
    fraction, correct = scoring.check(entry['key'], value)
    if not cfg['partial'] and not correct:
        fraction = 0
    answer.auto_points = round(entry['points'] * fraction, 2)


def submit(attempt, by_timer=False):
    """Hands the work in. Answers are checked already; open ones wait for the teacher (and AI, if on)."""
    with transaction.atomic():
        attempt = ExamAttempt.objects.select_for_update().get(id=attempt.id)
        if attempt.status != ExamAttempt.ACTIVE:
            return attempt
        attempt.submitted = timezone.now()
        if by_timer and attempt.deadline and attempt.submitted > attempt.deadline:
            attempt.submitted = attempt.deadline
        attempt.status = ExamAttempt.SUBMITTED
        attempt.save(update_fields=['submitted', 'status'])
    recount(attempt)
    exam = attempt.exam
    cfg = settings_of(exam)
    pending = attempt.answers.filter(needs_review=True)
    missed = [a.id for a in attempt.answers.filter(final_points=None, value__isnull=False)
              if a.index < len(attempt.variant) and attempt.variant[a.index]['type'] == Question.TEXT and
              attempt.variant[a.index]['scored'] and (a.auto_points or 0) < attempt.variant[a.index]['points']]
    if (pending.exists() or missed) and cfg['ai_check'] != 'off':
        from judge.utils import exam_ai
        try:
            exam_ai.schedule(exam, list(pending.values_list('id', flat=True)), missed)
        except Exception:
            # The work is already handed in; answers the AI didn't check stay for the teacher.
            logger.exception('test AI check of exam %s could not start', exam.id)
            pending.filter(ai_status='queued').update(ai_status='error')
    if cfg['similarity']:
        find_similar(attempt)
    check_all_done(exam, cfg)
    return attempt


def recount(attempt):
    """Totals, percent, grade and status of an attempt from its answers."""
    answers = list(attempt.answers.all())
    score = sum(a.points for a in answers)
    attempt.auto_score = round(sum(a.auto_points or 0 for a in answers), 2)
    attempt.score = round(max(score - attempt.penalty, 0), 2)
    attempt.max_score = round(sum(e['points'] for e in attempt.variant if e['scored']), 2)
    attempt.percent = round(100 * attempt.score / attempt.max_score, 1) if attempt.max_score else 0
    cfg = settings_of(attempt.exam)
    attempt.grade = grade_of(attempt.percent, attempt.score, cfg)
    if attempt.status in (ExamAttempt.SUBMITTED, ExamAttempt.CHECKING, ExamAttempt.CHECKED):
        waiting = any(a.needs_review for a in answers)
        attempt.status = ExamAttempt.CHECKING if waiting else ExamAttempt.CHECKED
    ExamAttempt.objects.filter(id=attempt.id).update(
        auto_score=attempt.auto_score, score=attempt.score, max_score=attempt.max_score, percent=attempt.percent,
        grade=attempt.grade, status=attempt.status)
    if attempt.status in ExamAttempt.DONE:
        course_exams_changed(attempt)
    return attempt


def course_exams_changed(attempt):
    from judge.utils.course_exams import attempt_changed
    attempt_changed(attempt)


def grade_of(percent, score, cfg):
    if not cfg['graded']:
        return ''
    if cfg['scale'] == 'hundred':
        return str(int(round(percent)))
    if cfg['scale'] == 'points':
        return ('%.2f' % score).rstrip('0').rstrip('.')
    for mark in ('5', '4', '3'):
        if percent >= cfg['thresholds'][mark] - 1e-9:
            return mark
    return '2'


def grade_answer(answer, teacher, points, comment=''):
    """The teacher's points for one answer (any type: the teacher has the last word)."""
    entry = answer.attempt.variant[answer.index]
    try:
        points = float(str(points).replace(',', '.'))
    except (TypeError, ValueError):
        raise ExamError(_('Баллы должны быть числом.'))
    if not math.isfinite(points):
        raise ExamError(_('Баллы должны быть числом.'))
    answer.final_points = round(min(max(points, 0), entry['points']), 2)
    answer.teacher_comment = str(comment or '').strip()[:500]
    answer.needs_review = False
    answer.graded_by = teacher
    answer.graded_at = timezone.now()
    answer.save()
    attempt = recount(answer.attempt)
    if attempt.status == ExamAttempt.CHECKED:
        tell_graded(attempt)
    return answer


def tell_graded(attempt):
    """The student hears that the work is checked (once), when results are shown after checking."""
    exam = attempt.exam
    cfg = settings_of(exam)
    if not attempt.profile_id or not cfg['notify_graded'] or cfg['show_result'] == 'none':
        return
    if Notification.objects.filter(recipient_id=attempt.profile_id, kind=Notification.EXAM,
                                   data__what='graded', data__attempt=attempt.id).exists():
        return
    notify([attempt.profile_id], Notification.EXAM,
           {'what': 'graded', 'test': exam.title, 'grade': attempt.grade, 'attempt': attempt.id},
           url=reverse('exam_result', args=[exam.code, attempt.id]))


def decide(attempt, teacher, action, points=0, reason=''):
    if action not in dict(ExamDecision.ACTIONS):
        raise ExamError(_('Неизвестное решение.'))
    reason = str(reason or '').strip()[:500]
    if not reason and action != ExamDecision.NONE:
        raise ExamError(_('Укажите причину.'))
    try:
        points = abs(float(str(points or 0).replace(',', '.')))
    except ValueError:
        raise ExamError(_('Баллы должны быть числом.'))
    with transaction.atomic():
        attempt = ExamAttempt.objects.select_for_update().get(id=attempt.id)
        if action == ExamDecision.DEDUCT:
            if attempt.status == ExamAttempt.ACTIVE:
                raise ExamError(_('Работа ещё не сдана.'))
            attempt.penalty = round(min(attempt.penalty + points, attempt.max_score), 2)
        elif action == ExamDecision.ANNUL:
            if attempt.status == ExamAttempt.ACTIVE:
                attempt.submitted = timezone.now()
            attempt.status = ExamAttempt.ANNULLED
        elif action == ExamDecision.RETAKE:
            attempt.may_retake = True
        elif action == ExamDecision.RESTORE:
            attempt.penalty = 0
            if attempt.status == ExamAttempt.ANNULLED:
                attempt.status = ExamAttempt.SUBMITTED
        attempt.save()
        ExamDecision.objects.create(attempt=attempt, teacher=teacher, action=action,
                                    points=points if action == ExamDecision.DEDUCT else 0, reason=reason)
    if attempt.status != ExamAttempt.ANNULLED:
        recount(attempt)
    else:
        ExamAttempt.objects.filter(id=attempt.id).update(grade='')
        course_exams_changed(attempt)
    return attempt


# ---------------------------------------------------------------- results

def counted_attempts(exam, cfg=None):
    """The attempt that counts for each student by the policy (best, last or first), {owner: attempt}."""
    cfg = cfg or settings_of(exam)
    rows = exam.attempts.filter(status__in=ExamAttempt.DONE).select_related('profile__user').order_by('started')
    result = {}
    for attempt in rows:
        owner = ('p', attempt.profile_id) if attempt.profile_id else ('g', attempt.guest_token or attempt.id)
        current = result.get(owner)
        if current is None:
            result[owner] = attempt
        elif cfg['policy'] == 'last':
            result[owner] = attempt
        elif cfg['policy'] == 'best' and attempt.percent > current.percent:
            result[owner] = attempt
    return result


def result_visible(attempt, cfg=None):
    """What the student may see now: 'none', 'score', 'answers' or 'full'."""
    exam = attempt.exam
    cfg = cfg or settings_of(exam)
    if attempt.status == ExamAttempt.ACTIVE or not cfg['graded'] and cfg['show_result'] != 'full':
        return 'none' if cfg['show_result'] == 'none' or attempt.status == ExamAttempt.ACTIVE else 'answers'
    if attempt.status == ExamAttempt.ANNULLED:
        return 'none'
    show = cfg['show_result']
    if show == 'none':
        return 'none'
    when = cfg['show_when']
    if when == 'close' and exam.accepting():
        return 'none'
    if when == 'checked' and attempt.status != ExamAttempt.CHECKED:
        return 'none'
    if attempt.status == ExamAttempt.CHECKING and show in ('score',):
        return 'score'
    return show


def appeal_open(attempt, cfg=None):
    cfg = cfg or settings_of(attempt.exam)
    if not cfg['appeals'] or attempt.status != ExamAttempt.CHECKED or not attempt.profile_id:
        return False
    if result_visible(attempt, cfg) not in ('answers', 'full'):
        return False
    checked = attempt.answers.filter(graded_at__isnull=False).order_by('-graded_at') \
        .values_list('graded_at', flat=True).first() or attempt.submitted
    return checked is None or timezone.now() <= checked + timedelta(days=cfg['appeal_days'])


def create_appeal(answer, text):
    text = str(text or '').strip()[:2000]
    if len(text) < 10:
        raise ExamError(_('Укажите, с чем вы не согласны.'))
    attempt = answer.attempt
    if not appeal_open(attempt):
        raise ExamError(_('Апелляции по этой работе уже не принимаются.'))
    if answer.appeals.filter(status=ExamAppeal.OPEN).exists():
        raise ExamError(_('Апелляция по этому вопросу уже подана.'))
    if answer.appeals.count() >= 2:
        raise ExamError(_('По одному вопросу можно подать не более двух апелляций.'))
    appeal = ExamAppeal.objects.create(answer=answer, text=text)
    exam = attempt.exam
    notify([exam.author_id], Notification.EXAM, {'what': 'appeal', 'test': exam.title, 'user': attempt.name},
           url=reverse('exam_answers', args=[exam.key]) + '?tab=appeals', group='exam-appeal-%d' % exam.id)
    return appeal


def reply_appeal(appeal, teacher, accept, reply, points=None):
    if appeal.status != ExamAppeal.OPEN:
        raise ExamError(_('На апелляцию уже ответили.'))
    reply = str(reply or '').strip()[:2000]
    if not reply:
        raise ExamError(_('Напишите ответ ученику.'))
    if accept and points not in (None, ''):
        grade_answer(appeal.answer, teacher, points, appeal.answer.teacher_comment)
    appeal.status = ExamAppeal.ACCEPTED if accept else ExamAppeal.REJECTED
    appeal.reply = reply
    appeal.replied = timezone.now()
    appeal.save()
    attempt = appeal.answer.attempt
    if attempt.profile_id:
        notify([attempt.profile_id], Notification.EXAM, {'what': 'appeal_reply', 'test': attempt.exam.title},
               url=reverse('exam_result', args=[attempt.exam.code, attempt.id]))
    return appeal


def similarity(first, second):
    a, b = scoring.normalize_text(first), scoring.normalize_text(second)
    if min(len(a), len(b)) < SIMILAR_MIN_LENGTH:
        return 0.0
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if matcher.real_quick_ratio() < SIMILAR_RATIO or matcher.quick_ratio() < SIMILAR_RATIO:
        return 0.0
    return matcher.ratio()


def find_similar(attempt, limit=300):
    """Pairs of very similar open answers to the same question: this attempt's against the others."""
    mine = [a for a in attempt.answers.all() if isinstance(a.value, str) and len(a.value) >= SIMILAR_MIN_LENGTH]
    if not mine:
        return 0
    found = 0
    for answer in mine:
        others = ExamAnswer.objects.filter(attempt__exam_id=attempt.exam_id, question_key=answer.question_key) \
            .exclude(attempt=attempt).exclude(attempt__profile_id=attempt.profile_id) \
            .exclude(attempt__status=ExamAttempt.ACTIVE).order_by('-id')[:limit] if attempt.profile_id else \
            ExamAnswer.objects.filter(attempt__exam_id=attempt.exam_id, question_key=answer.question_key) \
            .exclude(attempt=attempt).exclude(attempt__status=ExamAttempt.ACTIVE).order_by('-id')[:limit]
        for other in others:
            if not isinstance(other.value, str):
                continue
            score = similarity(answer.value, other.value)
            if score >= SIMILAR_RATIO:
                ExamSimilarity.objects.get_or_create(exam_id=attempt.exam_id, question_key=answer.question_key,
                                                     first=other, second=answer, defaults={'score': round(score, 3)})
                found += 1
    return found


# ---------------------------------------------------------------- reminders

def participants(exam, cfg=None):
    """Profile ids of the people expected to take the test: the class, or the list of logins."""
    from judge.models import Profile
    cfg = cfg or settings_of(exam)
    if exam.group_id:
        ids = set(GroupMember.objects.filter(group_id=exam.group_id, is_removed=False)
                  .values_list('profile_id', flat=True))
    elif cfg['access'] == 'list' and cfg['allowed']:
        query = Q()
        for name in cfg['allowed']:
            query |= Q(user__username__iexact=name)
        ids = set(Profile.objects.filter(query).values_list('id', flat=True))
    else:
        ids = set()
    ids.discard(exam.author_id)
    return ids


def handed_in(exam):
    return set(exam.attempts.filter(status__in=ExamAttempt.DONE).exclude(profile=None)
               .values_list('profile_id', flat=True))


def check_all_done(exam, cfg=None):
    """Tells the teacher once when everybody of the class (or the list) has handed the work in."""
    cfg = cfg or settings_of(exam)
    if exam.done_notified or not cfg['notify_done']:
        return False
    expected = participants(exam, cfg)
    if not expected or not expected <= handed_in(exam):
        return False
    if not Exam.objects.filter(id=exam.id, done_notified=False).update(done_notified=True):
        return False
    exam.done_notified = True
    notify([exam.author_id], Notification.EXAM, {'what': 'all_done', 'test': exam.title},
           url=reverse('exam_answers', args=[exam.key]), group='exam-done-%d' % exam.id)
    return True


def send_reminders(now=None):
    """«The test closes soon» to those who have not handed it in, N hours before the closing (once a test)."""
    now = now or timezone.now()
    sent = 0
    rows = Exam.objects.filter(is_open=True, reminded=False, is_deleted=False, is_hidden=False,
                               closes_at__gt=now, closes_at__lte=now + timedelta(hours=MAX_REMIND_HOURS)) \
        .filter(Q(opens_at=None) | Q(opens_at__lte=now))
    for exam in rows:
        cfg = settings_of(exam)
        if not cfg['remind_hours'] or exam.closes_at - now > timedelta(hours=cfg['remind_hours']):
            continue
        if not Exam.objects.filter(id=exam.id, reminded=False).update(reminded=True):
            continue
        waiting = participants(exam, cfg) - handed_in(exam)
        if waiting:
            notify(sorted(waiting), Notification.EXAM,
                   {'what': 'closing', 'test': exam.title,
                    'when': timezone.localtime(exam.closes_at).strftime('%d.%m %H:%M')},
                   url=reverse('exam_start', args=[exam.code]), group='exam-closing-%d' % exam.id)
            sent += len(waiting)
    return sent


def tick(now=None):
    """The regular round (every few minutes from cron): late work handed in, reminders, AI waiting for a new day."""
    now = now or timezone.now()
    limit = now - timedelta(seconds=GRACE_SECONDS)
    late = Exam.objects.filter(attempts__status=ExamAttempt.ACTIVE).filter(
        Q(attempts__deadline__lt=limit) | Q(closes_at__lt=limit)).distinct()
    for exam in late[:200]:
        close_overdue(exam)
    reminded = send_reminders(now)
    from judge.utils import exam_ai
    waiting = Exam.objects.filter(attempts__answers__ai_status='wait', is_deleted=False).distinct()
    for exam in waiting[:50]:
        exam_ai.resume_waiting(exam)
    return reminded


# ---------------------------------------------------------------- teacher's views of the results

def close_overdue(exam):
    """Hands in the attempts whose time ran out while their page was closed."""
    now = timezone.now()
    limit = now - timedelta(seconds=GRACE_SECONDS)
    rows = exam.attempts.filter(status=ExamAttempt.ACTIVE)
    query = Q(deadline__lt=limit)
    if exam.closes_at and exam.closes_at < limit:
        query = Q()
    for attempt in rows.filter(query)[:500]:
        submit(attempt, by_timer=True)


def question_stats(exam, attempts):
    """For every question of the test (by question id): answers, average share of the points, most common wrong."""
    stats = {}
    answers = ExamAnswer.objects.filter(attempt__in=attempts).select_related('attempt')
    for answer in answers:
        entry = answer.attempt.variant[answer.index] if answer.index < len(answer.attempt.variant) else None
        if entry is None:
            continue
        row = stats.setdefault(entry['qid'], {'qid': entry['qid'], 'text': entry['text'], 'type': entry['type'],
                                              'count': 0, 'share': 0.0, 'right': 0, 'max': entry['points'],
                                              'wrong': {}, 'review': 0})
        row['count'] += 1
        if entry['points']:
            share = answer.points / entry['points']
            row['share'] += share
            if share >= 0.999:
                row['right'] += 1
            elif answer.value is not None:
                text = value_text(entry, answer.value)[:80]
                row['wrong'][text] = row['wrong'].get(text, 0) + 1
        if answer.needs_review:
            row['review'] += 1
    result = []
    for row in stats.values():
        row['share'] = round(100 * row['share'] / row['count']) if row['count'] else 0
        row['wrong'] = sorted(row['wrong'].items(), key=lambda kv: -kv[1])[:3]
        result.append(row)
    result.sort(key=lambda r: r['share'])
    return result


def value_text(entry, value):
    """An answer as a line of text, for tables and the export."""
    if value is None:
        return ''
    t = entry['type']
    labels = entry.get('labels') or {}
    if t == Question.MATCH:
        left = entry['match']['left']
        right = {r['i']: r['text'] for r in entry['match']['right']}
        return '; '.join('%s → %s' % (left[i], right.get(v, '—')) for i, v in enumerate(value) if i < len(left))
    if t == Question.FILL:
        return '; '.join(str(v) or '—' for v in value)
    if t == Question.GRID:
        grid = entry.get('grid') or {}
        rows, cols = grid.get('rows') or [], grid.get('cols') or []

        def col(v):
            return cols[v] if isinstance(v, int) and 0 <= v < len(cols) else '—'
        parts = []
        for i, cell in enumerate(value):
            if cell in (None, []):
                continue
            text = ', '.join(col(v) for v in cell) if isinstance(cell, list) else col(cell)
            parts.append('%s: %s' % (rows[i] if i < len(rows) else i + 1, text))
        return '; '.join(parts)
    if t == Question.FILE:
        return str(value.get('name') or '') if isinstance(value, dict) else ''
    if isinstance(value, list):
        return ', '.join(labels.get(str(v), '?') for v in value)
    if isinstance(value, dict):
        return '(%s; %s)' % (value.get('x'), value.get('y'))
    if isinstance(value, int) and t in (Question.SINGLE, Question.TRUEFALSE, Question.CODE, Question.POLL,
                                        Question.DROPDOWN):
        return labels.get(str(value), '?')
    if isinstance(value, float):
        return ('%.6g' % value)
    return str(value)


def review_queue(exam):
    return ExamAnswer.objects.filter(attempt__exam=exam, needs_review=True) \
        .exclude(attempt__status__in=(ExamAttempt.ACTIVE, ExamAttempt.ANNULLED)) \
        .select_related('attempt__profile__user').order_by('question_key', 'attempt__submitted', 'id')


def overview(exam):
    """Counts for the teacher's page."""
    rows = exam.attempts.aggregate(
        total=Count('id'), active=Count('id', filter=Q(status=ExamAttempt.ACTIVE)),
        done=Count('id', filter=Q(status__in=ExamAttempt.DONE)),
        checking=Count('id', filter=Q(status=ExamAttempt.CHECKING)))
    rows['review'] = review_queue(exam).count()
    rows['appeals'] = ExamAppeal.objects.filter(answer__attempt__exam=exam, status=ExamAppeal.OPEN).count()
    rows['events'] = exam.attempts.filter(events__gt=0).count()
    rows['similar'] = exam.similar_pairs.count()
    return rows


# ---------------------------------------------------------------- live mode

def live_state(exam):
    live = dict(exam.live or {})
    live.setdefault('status', 'lobby')
    live.setdefault('index', 0)
    return live


def live_length(exam):
    """Questions in a live test: everybody's variant has the same length."""
    attempt = exam.attempts.exclude(status=ExamAttempt.ANNULLED).order_by('-started').first()
    if attempt is not None:
        return len(attempt.variant)
    if exam.blocks.exists():
        return sum(block.count for block in exam.blocks.all())
    return exam.pool.questions.count()


def live_action(exam, action):
    live = live_state(exam)
    total = live_length(exam)
    if action == 'start':
        exam.is_open = True
        live.update({'status': 'question', 'index': 0, 'opened': timezone.now().timestamp()})
    elif action == 'next' and live['status'] == 'question':
        if live['index'] + 1 >= total:
            return live_action(exam, 'finish')
        live.update({'index': live['index'] + 1, 'opened': timezone.now().timestamp()})
    elif action == 'prev' and live['status'] == 'question' and live['index'] > 0:
        live.update({'index': live['index'] - 1, 'opened': timezone.now().timestamp()})
    elif action == 'finish':
        live.update({'status': 'finished'})
        exam.is_open = False
        exam.live = live
        exam.save(update_fields=['live', 'is_open', 'updated'])
        for attempt in exam.attempts.filter(status=ExamAttempt.ACTIVE):
            submit(attempt)
        return live
    elif action == 'reset':
        live = {'status': 'lobby', 'index': 0}
    exam.live = live
    exam.save(update_fields=['live', 'is_open', 'updated'])
    return live


def live_answered(exam, index):
    return ExamAnswer.objects.filter(attempt__exam=exam, attempt__status=ExamAttempt.ACTIVE, index=index,
                                     value__isnull=False).count()


# ---------------------------------------------------------------- journal

def push_to_journal(exam, teacher):
    """A homework of the class with this test in it (made once); the journal then shows the results."""
    from judge.models import Homework, HomeworkItem
    if exam.group_id is None:
        raise ExamError(_('Выберите класс в настройках формы.'))
    item = HomeworkItem.objects.filter(exam=exam, homework__group_id=exam.group_id,
                                       homework__is_deleted=False).select_related('homework').first()
    if item is not None:
        return item.homework
    homework = Homework.objects.create(group_id=exam.group_id, title=exam.title[:160], due=exam.closes_at)
    HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.EXAM, exam=exam, order=0, target=50)
    return homework


def journal_rows(exam, ids):
    """(profile id, share 0..1, time) of the counted attempts of these students, for the class journal."""
    cfg = settings_of(exam)
    rows = []
    for (kind, owner), attempt in counted_attempts(exam, cfg).items():
        if kind != 'p' or owner not in ids:
            continue
        if attempt.status != ExamAttempt.CHECKED and not attempt.score:
            continue
        rows.append((owner, attempt.percent / 100, attempt.submitted or attempt.started))
    return rows


def bank_stats(question_ids, limit=5000):
    """{question id: (answers, % of answers with full points)} from the handed-in works of the bank's questions."""
    rows = ExamAnswer.objects.filter(question_key__in=list(question_ids), attempt__status__in=ExamAttempt.DONE) \
        .order_by('-id').values_list('question_key', 'index', 'auto_points', 'final_points', 'attempt_id')[:limit]
    rows = list(rows)
    variants = dict(ExamAttempt.objects.filter(id__in={row[4] for row in rows}).values_list('id', 'variant'))
    counts = {}
    for qid, index, auto, final, attempt_id in rows:
        variant = variants.get(attempt_id) or []
        if index >= len(variant) or not variant[index].get('points'):
            continue
        points = final if final is not None else (auto or 0)
        done, right = counts.get(qid, (0, 0))
        counts[qid] = (done + 1, right + (points >= variant[index]['points'] - 1e-9))
    return {qid: (done, round(100 * right / done)) for qid, (done, right) in counts.items()}


def baseline_of(exam, cfg=None):
    """The entrance test that the final test is compared with."""
    cfg = cfg or settings_of(exam)
    if not cfg['baseline']:
        return None
    return Exam.objects.filter(key=cfg['baseline'], author_id=exam.author_id, is_deleted=False) \
        .exclude(id=exam.id).first()


def topic_shares(attempt, topics):
    """{topic: [points, maximum]} of one attempt (topics: question id -> topic, for old variants)."""
    result = {}
    points = {a.index: a.points for a in attempt.answers.all()}
    for index, entry in enumerate(attempt.variant):
        if not entry['scored'] or not entry['points']:
            continue
        topic = entry.get('topic') or topics.get(entry['qid']) or ''
        row = result.setdefault(topic, [0.0, 0.0])
        row[0] += points.get(index, 0)
        row[1] += entry['points']
    return result


def growth(exam, cfg=None):
    """The report of growth: {'base', 'rows': [(name, before %, after %, change)], 'topics': [(topic, before %,
    after %)]} for the students who did both tests; None without the entrance test."""
    base = baseline_of(exam, cfg)
    if base is None:
        return None
    before = {owner: a for owner, a in counted_attempts(base).items() if owner[0] == 'p'}
    after = {owner: a for owner, a in counted_attempts(exam, cfg).items() if owner[0] == 'p'}
    both = [owner for owner in after if owner in before]
    qids = {e['qid'] for owner in both for a in (before[owner], after[owner]) for e in a.variant}
    topics = dict(Question.objects.filter(id__in=qids).values_list('id', 'topic'))
    rows, sums = [], {}
    for owner in both:
        first, last = before[owner], after[owner]
        rows.append((last.name, first.percent, last.percent, round(last.percent - first.percent, 1)))
        for side, attempt in ((0, first), (1, last)):
            for topic, (got, most) in topic_shares(attempt, topics).items():
                row = sums.setdefault(topic, [[0.0, 0.0], [0.0, 0.0]])
                row[side][0] += got
                row[side][1] += most
    rows.sort(key=lambda r: (-r[3], r[0]))
    table = [(topic, round(100 * b[0] / b[1]) if b[1] else None, round(100 * a[0] / a[1]) if a[1] else None)
             for topic, (b, a) in sorted(sums.items())]
    return {'base': base, 'rows': rows, 'topics': table,
            'average': (round(sum(r[1] for r in rows) / len(rows), 1), round(sum(r[2] for r in rows) / len(rows), 1))
            if rows else None}


CHART_TYPES = (Question.SINGLE, Question.MULTI, Question.TRUEFALSE, Question.POLL)
WORD_TYPES = (Question.TEXT, Question.CLOUD, Question.WORD)


def live_chart(exam, index, entry):
    """The answers to the current question for the projector: [{'text', 'count'}]."""
    values = ExamAnswer.objects.filter(attempt__exam=exam, index=index, value__isnull=False) \
        .exclude(attempt__status=ExamAttempt.ANNULLED).values_list('value', flat=True)
    if entry['type'] in CHART_TYPES:
        counts = {}
        for value in values:
            for option in (value if isinstance(value, list) else [value]):
                counts[option] = counts.get(option, 0) + 1
        labels = entry.get('labels') or {}
        order = sorted(entry['options'], key=lambda o: str(labels.get(str(o['id']), '')))
        return [{'text': o['text'], 'count': counts.get(o['id'], 0)} for o in order]
    if entry['type'] in WORD_TYPES:
        counts = {}
        for value in values:
            text = ' '.join(str(value).split()).lower()[:40]
            if text:
                counts[text] = counts.get(text, 0) + 1
        return [{'text': text, 'count': n} for text, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]]
    return None


LIST_STATUSES = ('open', 'scheduled', 'ended', 'closed')


def filter_by_status(rows, status, now=None):
    """The teacher's tests with this status (the same as Exam.status)."""
    now = now or timezone.now()
    shown = Q(is_open=True, is_hidden=False)
    if status == 'closed':
        return rows.exclude(shown)
    if status == 'scheduled':
        return rows.filter(shown, opens_at__gt=now)
    started = Q(opens_at__isnull=True) | Q(opens_at__lte=now)
    if status == 'ended':
        return rows.filter(shown, started, closes_at__lte=now)
    if status == 'open':
        return rows.filter(shown, started).filter(Q(closes_at__isnull=True) | Q(closes_at__gt=now))
    return rows


def teacher_groups(profile):
    from judge.models import StudyGroup
    return StudyGroup.objects.filter(teacher=profile, is_archived=False).order_by('title')
