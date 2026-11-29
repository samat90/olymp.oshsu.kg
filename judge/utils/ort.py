"""Building ORT practice and mock tests, grading them and counting statistics."""
import datetime
import hashlib
import random

from django.db import IntegrityError, transaction
from django.utils import timezone

from judge.models import DailyActivity, OrtAttempt, OrtDayAnswer, OrtQuestion
from judge.models.ort import SECTIONS
from judge.utils import achievements, daily, study

# The mock test of the site: questions per section, in the order they are solved, and the time for all of them.
MOCK_PLAN = (('math', 20), ('analogy', 10), ('completion', 10), ('reading', 10), ('grammar', 15))
MOCK_MINUTES = 80
TRAIN_SIZE = 10
GRACE_SECONDS = 60  # a slow connection may deliver the last answers a little late
# The approximate score: the site's own straight line from the share of right answers. The real ORT score is
# computed differently, and the pages say so.
SCORE_FLOOR = 55
SCORE_CEILING = 245


def bank(language):
    return OrtQuestion.objects.filter(language=language, is_active=True)


def seen_ids(profile):
    seen = set()
    for ids in OrtAttempt.objects.filter(profile=profile).values_list('question_ids', flat=True)[:60]:
        seen.update(ids)
    return seen


def choose(questions, count, seen, rng):
    """Unseen questions first; questions about one text stay together and in their order."""
    groups = {}
    for question in questions:
        key = ('p', question.passage_id) if question.passage_id else ('q', question.id)
        groups.setdefault(key, []).append(question)
    ordered = list(groups.values())
    rng.shuffle(ordered)
    ordered.sort(key=lambda group: all(q.id in seen for q in group))
    chosen = []
    for group in ordered:
        if len(chosen) >= count:
            break
        chosen += sorted(group, key=lambda q: q.key)[:count - len(chosen)]
    return chosen


def mock_questions(profile, language, rng=random):
    seen = seen_ids(profile)
    result = []
    for section, count in MOCK_PLAN:
        questions = list(bank(language).filter(section=section))
        result += choose(questions, count, seen, rng)
    return result


def train_questions(profile, language, section, topic='', rng=random):
    questions = bank(language).filter(section=section)
    if topic:
        questions = questions.filter(topic=topic)
    return choose(list(questions), TRAIN_SIZE, seen_ids(profile), rng)


def start(profile, kind, language, section='', topic=''):
    """A new attempt, or None when there are no questions. An unfinished mock test is continued, not replaced."""
    if kind == OrtAttempt.MOCK:
        running = OrtAttempt.objects.filter(profile=profile, kind=kind, language=language, finished__isnull=True,
                                            deadline__gt=timezone.now()).first()
        if running:
            return running
        questions = mock_questions(profile, language)
    else:
        questions = train_questions(profile, language, section, topic)
    if not questions:
        return None
    deadline = timezone.now() + datetime.timedelta(minutes=MOCK_MINUTES) if kind == OrtAttempt.MOCK else None
    return OrtAttempt.objects.create(profile=profile, kind=kind, language=language, section=section, topic=topic,
                                     question_ids=[q.id for q in questions], total=len(questions), deadline=deadline)


def questions_of(attempt):
    found = {q.id: q for q in OrtQuestion.objects.filter(id__in=attempt.question_ids).select_related('passage')}
    return [found[i] for i in attempt.question_ids if i in found]


def accepts_answers(attempt, now=None):
    if attempt.finished:
        return False
    return attempt.deadline is None or \
        (now or timezone.now()) <= attempt.deadline + datetime.timedelta(seconds=GRACE_SECONDS)


def read_answers(attempt, data):
    """{question id: option number} from form fields q<id>; other fields and wrong values are ignored."""
    answers = {}
    allowed = {str(i) for i in attempt.question_ids}
    for name, value in data.items():
        number = name[1:]
        digit = len(str(value)) < 3 and str(value).isdecimal()
        if digit and name.startswith('q') and number in allowed and int(value) < 10:
            answers[number] = int(value)
    return answers


def save_answers(attempt, data):
    """Adds answers under a lock: two quick clicks must not overwrite each other, and nothing changes after
    grading. Returns False when the test no longer takes answers."""
    with transaction.atomic():
        locked = OrtAttempt.objects.select_for_update().get(id=attempt.id)
        if not accepts_answers(locked):
            return False
        locked.answers = dict(locked.answers, **read_answers(locked, data))
        locked.save(update_fields=['answers'])
    return True


def finish(attempt):
    """Grades the saved answers once."""
    with transaction.atomic():
        attempt = OrtAttempt.objects.select_for_update().get(id=attempt.id)
        if attempt.finished:
            return attempt
        sections = {}
        score = 0
        questions = questions_of(attempt)
        for question in questions:
            row = sections.setdefault(question.section, [0, 0])
            row[1] += 1
            if attempt.answers.get(str(question.id)) == question.correct:
                row[0] += 1
                score += 1
        attempt.score, attempt.total, attempt.by_section = score, len(questions), sections
        attempt.finished = min(timezone.now(), attempt.deadline) if attempt.deadline else timezone.now()
        attempt.save()
    achievements.forget(attempt.profile_id)
    return attempt


def finish_expired_of(profile_ids):
    """Mock tests whose time ran out while the page was closed are graded with what was saved."""
    limit = timezone.now() - datetime.timedelta(seconds=GRACE_SECONDS)
    for attempt in OrtAttempt.objects.filter(profile_id__in=profile_ids, finished__isnull=True, deadline__lt=limit):
        finish(attempt)


def finish_expired(profile):
    finish_expired_of([profile.id])


def approximate_score(attempt):
    """A rough score of a mock test, or None for practice."""
    if attempt.kind != OrtAttempt.MOCK or not attempt.total:
        return None
    return round(SCORE_FLOOR + (SCORE_CEILING - SCORE_FLOOR) * attempt.score / attempt.total)


def section_stats(profile, language):
    """[{'key', 'name', 'right', 'total', 'percent'}] over every finished attempt."""
    totals = {}
    attempts = OrtAttempt.objects.filter(profile=profile, language=language, finished__isnull=False)
    for by_section in attempts.values_list('by_section', flat=True):
        for key, (right, total) in by_section.items():
            row = totals.setdefault(key, [0, 0])
            row[0] += right
            row[1] += total
    result = []
    for key, name in SECTIONS:
        right, total = totals.get(key, (0, 0))
        result.append({'key': key, 'name': name, 'right': right, 'total': total,
                       'percent': round(100 * right / total) if total else None})
    return result


def question_of_day(language, date=None):
    """The same question for everybody on a day (reading questions need their text, so they are left out)."""
    date = date or study.today()
    ids = list(bank(language).filter(passage__isnull=True).order_by('id').values_list('id', flat=True))
    if not ids:
        return None
    number = int(hashlib.sha256(('%s:%s' % (date.isoformat(), language)).encode()).hexdigest(), 16)
    return OrtQuestion.objects.get(id=ids[number % len(ids)])


def answer_day(profile, question, chosen):
    """Stores the first answer of the day; a right one counts the day for the streak."""
    date = study.today()
    try:
        with transaction.atomic():
            item = OrtDayAnswer.objects.create(profile=profile, date=date, question=question, chosen=chosen,
                                               is_correct=chosen == question.correct)
    except IntegrityError:
        return OrtDayAnswer.objects.get(profile=profile, date=date)
    if item.is_correct and daily.record(profile, date, DailyActivity.QUESTION):
        achievements.forget(profile.id)
    return item
