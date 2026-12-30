"""When a hint of a problem may be opened."""
import datetime

from django.db.models import F, Q
from django.utils import timezone

from judge.models import ContestProblem, ProblemHint, Submission
from judge.utils import study

# What a new hint asks for by default: every next one needs more attempts.
FAILS_STEP = 3
ANALYSIS_FAILS = 10


def running_contest(problem, now=None):
    """A problem of an olympiad that is going on right now gives no hints to anybody."""
    now = now or timezone.now()
    return ContestProblem.objects.filter(problem=problem, contest__start_time__lte=now,
                                         contest__end_time__gt=now).exists()


def attempts(profile, problem):
    """(unsuccessful submissions, solved, time of the first submission) of a user on a problem."""
    submissions = Submission.objects.filter(user=profile, problem=problem, is_archived=False)
    full = Q(status='D', result='AC', case_points__gte=F('case_total'))
    solved = submissions.filter(full).exists()
    # A compile error says nothing about the idea, and a submission still being judged is not a failure yet.
    fails = submissions.filter(status='D').exclude(full).count()
    first = submissions.order_by('date').values_list('date', flat=True).first()
    return fails, solved, first


def is_open(hint, state, now=None):
    fails, solved, first = state
    if solved:
        return True
    if fails >= hint.after_fails:
        return True
    if hint.after_minutes is not None and first is not None:
        return (now or timezone.now()) >= first + datetime.timedelta(minutes=hint.after_minutes)
    return False


def hidden(request, problem):
    if study.in_contest(request):
        return True
    if study.disabled_note('hints') and not study.is_study_admin(request.user):
        return True
    return not problem.is_editable_by(request.user) and running_contest(problem)


def block(request, problem):
    """Rows for the problem page, or None when there is nothing to show."""
    if not request.user.is_authenticated or hidden(request, problem):
        return None
    editor = problem.is_editable_by(request.user)
    hints = list(ProblemHint.objects.filter(problem=problem).order_by('-kind', 'order', 'id'))
    hints.sort(key=lambda h: (h.kind == ProblemHint.ANALYSIS, h.order, h.id))
    if not hints and not editor:
        return None
    state = attempts(request.profile, problem)
    rows, number = [], 0
    for hint in hints:
        if hint.kind == ProblemHint.HINT:
            number += 1
        rows.append({'hint': hint, 'number': number, 'open': editor or is_open(hint, state),
                     'left': max(hint.after_fails - state[0], 0)})
    return {'rows': rows, 'editor': editor, 'fails': state[0], 'solved': state[1]}
