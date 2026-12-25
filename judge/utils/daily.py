"""The daily problem and the streak of days on which a user solved it."""
import datetime
import hashlib
from collections import namedtuple

from django.db import IntegrityError, transaction
from django.db.models import F

from judge.models import DailyActivity, DailyProblem, Problem, Submission
from judge.utils import study

MAX_DIFFICULTY = 50  # the daily problem should be within reach of a beginner
NO_REPEAT_DAYS = 180
SYNC_DAYS = 7

Streak = namedtuple('Streak', 'current best done_today total')


def public_pool():
    return Problem.objects.filter(is_public=True, is_organization_private=False, is_listed=True)


def pick(date):
    """The same date always gives the same problem as long as the set of problems does not change."""
    recent = DailyProblem.objects.filter(date__gte=date - datetime.timedelta(days=NO_REPEAT_DAYS),
                                         date__lt=date).values_list('problem_id', flat=True)
    pool = public_pool()
    easy = pool.filter(difficulty__lte=MAX_DIFFICULTY)
    for candidates in (easy.exclude(id__in=list(recent)), easy, pool):
        ids = list(candidates.order_by('id').values_list('id', flat=True))
        if ids:
            number = int(hashlib.sha256(date.isoformat().encode()).hexdigest(), 16)
            return ids[number % len(ids)]
    return None


def is_open(problem):
    """Only a problem everybody may see is ever shown as a daily problem."""
    return problem.is_public and not problem.is_organization_private


def get_daily(date=None):
    """Today's (or the date's) problem; chosen and stored on first request.

    None when there is nothing to offer, including a hidden problem chosen by hand: its name must not leak.
    """
    today = study.today()
    date = date or today
    entry = DailyProblem.objects.filter(date=date).select_related('problem').first()
    if entry is not None:
        if is_open(entry.problem):
            return entry
        if entry.is_manual or date != today:
            return None
    if date != today:
        return None
    problem_id = pick(date)
    if problem_id is None:
        return None
    try:
        with transaction.atomic():
            DailyProblem.objects.update_or_create(date=date, defaults={'problem_id': problem_id, 'is_manual': False})
    except IntegrityError:
        pass  # another worker stored it first
    entry = DailyProblem.objects.filter(date=date).select_related('problem').first()
    return entry if entry is not None and is_open(entry.problem) else None


def record(profile, date, source=DailyActivity.PROBLEM):
    """Counts a day for the streak; returns True when the day is new."""
    return DailyActivity.objects.get_or_create(profile=profile, date=date, defaults={'source': source})[1]


def solved_on(profile_id, problem_id, date):
    start, end = study.day_bounds(date)
    return Submission.objects.filter(user_id=profile_id, problem_id=problem_id, status='D', result='AC',
                                     case_points__gte=F('case_total'), date__gte=start, date__lt=end).exists()


def sync(profile):
    """Counts the days of the last week on which the daily problem was solved but not yet recorded."""
    today = study.today()
    first = today - datetime.timedelta(days=SYNC_DAYS - 1)
    done = set(DailyActivity.objects.filter(profile=profile, date__gte=first).values_list('date', flat=True))
    added = False
    for entry in DailyProblem.objects.filter(date__gte=first, date__lte=today):
        if entry.date not in done and solved_on(profile.id, entry.problem_id, entry.date):
            added = record(profile, entry.date) or added
    return added


def on_graded(submission):
    """Called by the judge bridge after a submission is graded."""
    if submission.result != 'AC' or submission.case_points < submission.case_total:
        return False
    date = study.local_date(submission.date)
    if not DailyProblem.objects.filter(date=date, problem_id=submission.problem_id).exists():
        return False
    return record(submission.user, date)


def streak_of(dates, today):
    """Current and best run of consecutive days; today not yet done does not break the current run."""
    days = sorted(set(dates))
    best = run = 0
    previous = None
    for day in days:
        run = run + 1 if previous is not None and (day - previous).days == 1 else 1
        best = max(best, run)
        previous = day
    current = run if previous is not None and (today - previous).days <= 1 else 0
    return Streak(current, best, previous == today, len(days))


def streak(profile):
    dates = DailyActivity.objects.filter(profile=profile).values_list('date', flat=True)
    return streak_of(dates, study.today())


def history(profile, days=14):
    """[(date, problem or None, counted)] for the last days, newest first."""
    today = study.today()
    first = today - datetime.timedelta(days=days - 1)
    entries = {e.date: e.problem for e in DailyProblem.objects.filter(date__gte=first, date__lte=today)
               .select_related('problem') if is_open(e.problem)}
    done = set()
    if profile is not None:
        done = set(DailyActivity.objects.filter(profile=profile, date__gte=first).values_list('date', flat=True))
    result = []
    for offset in range(days):
        date = today - datetime.timedelta(days=offset)
        result.append((date, entries.get(date), date in done))
    return result
