"""Building ORT practice and mock tests, grading them and counting statistics."""
import datetime
import hashlib
import random

from django.db import IntegrityError, transaction
from django.utils import timezone

from judge.models import DailyActivity, MiscConfig, OrtAttempt, OrtDayAnswer, OrtQuestion, OrtSection
from judge.utils import achievements, daily, study

# The time for the whole mock test; administrators change it on the page of ORT sections.
MOCK_MINUTES = 80
MINUTES_KEY = 'ort_mock_minutes'
TRAIN_SIZE = 10
# A topic is weak when enough of its questions were met and too few of them are answered right now.
WEAK_MIN_QUESTIONS = 3
WEAK_PERCENT = 70
# How many finished tests the list of mistakes and the topics look back at.
STATE_ATTEMPTS = 400
CHART_POINTS = 30
GRACE_SECONDS = 60  # a slow connection may deliver the last answers a little late
# The approximate score: the site's own straight line from the share of right answers. The real ORT score is
# computed differently, and the pages say so.
SCORE_FLOOR = 55
SCORE_CEILING = 245


def sections():
    """The sections students see, in the order of the mock test."""
    return list(OrtSection.objects.filter(is_deleted=False, is_hidden=False))


def section_names():
    """{key: title} of every section, also of removed ones: old results and homework keep their titles."""
    return {section.key: section.name for section in OrtSection.objects.all()}


def mock_plan():
    """[(section, how many questions)] of the mock test, in the order they are solved."""
    return [(section.key, section.mock_count) for section in sections() if section.mock_count]


def mock_minutes():
    value = MiscConfig.objects.filter(key=MINUTES_KEY).values_list('value', flat=True).first() or ''
    return int(value) if value.isdecimal() and 5 <= int(value) <= 300 else MOCK_MINUTES


def bank(language):
    """The questions new tests are built from."""
    visible = OrtSection.objects.filter(is_deleted=False, is_hidden=False).values('key')
    return OrtQuestion.objects.filter(language=language, is_active=True, is_deleted=False, section__in=visible)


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
    for section, count in mock_plan():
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
    elif kind == OrtAttempt.FIX:
        questions = mistake_questions(profile, language)
    elif kind == OrtAttempt.WEAK:
        questions = weak_questions(profile, language)
    else:
        questions = train_questions(profile, language, section, topic)
    if not questions:
        return None
    deadline = timezone.now() + datetime.timedelta(minutes=mock_minutes()) if kind == OrtAttempt.MOCK else None
    return OrtAttempt.objects.create(profile=profile, kind=kind, language=language, section=section, topic=topic,
                                     question_ids=[q.id for q in questions], total=len(questions), deadline=deadline)


def times_used(question):
    """How many finished or running tests have this question: shown before a teacher rewrites it."""
    return OrtAttempt.objects.filter(question_ids__contains=question.id).count()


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


def counted_attempts(profile, language):
    """Finished mock tests and practice: the attempts statistics are counted from."""
    return OrtAttempt.objects.filter(profile=profile, language=language, finished__isnull=False,
                                     kind__in=OrtAttempt.COUNTED)


def section_stats(profile, language):
    """[{'key', 'name', 'right', 'total', 'percent'}] over every finished test and practice."""
    totals = {}
    for by_section in counted_attempts(profile, language).values_list('by_section', flat=True):
        for key, (right, total) in by_section.items():
            row = totals.setdefault(key, [0, 0])
            row[0] += right
            row[1] += total
    result = []
    for section in sections():
        right, total = totals.get(section.key, (0, 0))
        result.append({'key': section.key, 'name': section.name, 'right': right, 'total': total,
                       'percent': round(100 * right / total) if total else None})
    return result


def question_states(profile, language):
    """{question id: whether the latest meeting with it ended with the right answer}, over every finished
    attempt, work on mistakes included. A question left without an answer counts as not known."""
    rows = list(OrtAttempt.objects.filter(profile=profile, language=language, finished__isnull=False)
                .order_by('-finished', '-id').values_list('question_ids', 'answers')[:STATE_ATTEMPTS])
    met = {i for ids, _answers in rows for i in ids}
    correct = dict(OrtQuestion.objects.filter(id__in=met).values_list('id', 'correct'))
    states = {}
    for ids, answers in reversed(rows):
        for i in ids:
            if i in correct:
                states[i] = answers.get(str(i)) == correct[i]
    return states


def study_state(profile, language):
    """(questions still answered wrong, topics from the weakest), only about questions that are in the bank."""
    states = question_states(profile, language)
    met = list(bank(language).filter(id__in=states).values('id', 'section', 'topic'))
    mistakes = [row['id'] for row in met if not states[row['id']]]
    found = {}
    for row in met:
        if row['topic']:
            totals = found.setdefault((row['section'], row['topic']), [0, 0])
            totals[0] += states[row['id']]
            totals[1] += 1
    names = section_names()
    topics = [{'section': section, 'section_name': names.get(section, section), 'topic': topic,
               'right': right, 'total': total, 'percent': round(100 * right / total),
               'weak': total >= WEAK_MIN_QUESTIONS and 100 * right < WEAK_PERCENT * total}
              for (section, topic), (right, total) in found.items()]
    topics.sort(key=lambda t: (not t['weak'], t['percent'], -t['total'], t['topic']))
    return mistakes, topics


def mistake_questions(profile, language, rng=random):
    mistakes, _topics = study_state(profile, language)
    return choose(list(bank(language).filter(id__in=mistakes)), TRAIN_SIZE, set(), rng)


def weak_questions(profile, language, rng=random):
    """A round on the weak topics: questions answered wrong first, then new ones, then the rest."""
    mistakes, topics = study_state(profile, language)
    weak = {(t['section'], t['topic']) for t in topics if t['weak']}
    if not weak:
        return []
    questions = [q for q in bank(language).filter(topic__in=[topic for _section, topic in weak])
                 if (q.section, q.topic) in weak]
    wrong = choose([q for q in questions if q.id in set(mistakes)], TRAIN_SIZE, set(), rng)
    taken = {q.id for q in wrong}
    rest = [q for q in questions if q.id not in taken]
    return wrong + choose(rest, TRAIN_SIZE - len(wrong), seen_ids(profile), rng) if len(wrong) < TRAIN_SIZE else wrong


def score_history(profile, language):
    """The latest tests and practice rounds, oldest first: what the chart of the progress page shows."""
    latest = list(counted_attempts(profile, language).order_by('-finished', '-id')[:CHART_POINTS])
    for attempt in latest:
        attempt.approximate = approximate_score(attempt)
    return latest[::-1]


def unfinished_practice(profile, language):
    """Practice left half way with some answers saved, to be continued."""
    since = timezone.now() - datetime.timedelta(days=7)
    rows = OrtAttempt.objects.filter(profile=profile, language=language, finished__isnull=True,
                                     deadline__isnull=True, started__gte=since).order_by('-started')[:20]
    return [attempt for attempt in rows if attempt.answers][:5]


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
