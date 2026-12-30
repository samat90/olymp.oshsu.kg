"""Publish problems once a scheduled contest has ended."""
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from judge.models import Contest, ContestProblem, Problem, Profile
from judge.signals import problem_update


def organizers_may_open(contest):
    """A test of whether the people who run the contest may open a problem to everyone: one of them has the
    right to change what is public, or wrote or looks after the problem. A contest without organizers was set up
    by an administrator."""
    theirs = Q(authored_contests=contest) | Q(curated_contests=contest)
    organizers = list(Profile.objects.filter(theirs).select_related('user').distinct())
    if not organizers or any(p.user.has_perm('judge.change_public_visibility') for p in organizers):
        return lambda problem: True
    ids = [p.id for p in organizers]
    return lambda problem: Problem.objects.filter(Q(authors__in=ids) | Q(curators__in=ids), pk=problem.pk).exists()


def publish_finished_contest_problems(now=None):
    now = now or timezone.now()
    # A contest for an organization or for invited people only must not open its problems to everyone.
    due = Contest.objects.filter(is_visible=True, is_private=False, is_organization_private=False,
                                 publish_problems_after_end=True, end_time__lte=now,
                                 problems_published_at__isnull=True)
    result = {'contests': 0, 'problems': 0, 'waiting': 0, 'refused': 0}
    for contest_id in due.order_by('pk').values_list('pk', flat=True):
        with transaction.atomic():
            contest = Contest.objects.select_for_update().get(pk=contest_id)
            if (not contest.is_visible or contest.is_private or contest.is_organization_private or
                    not contest.publish_problems_after_end or
                    contest.end_time > now or contest.problems_published_at is not None):
                continue
            problems = list(Problem.objects.select_for_update().filter(
                pk__in=ContestProblem.objects.filter(contest=contest).values('problem_id')).order_by('pk'))
            pending = [p for p in problems if not p.is_public or not p.is_listed or p.is_organization_private]
            # A hidden contest counts too: it may be the next olympiad that is still being prepared.
            blocked = set(ContestProblem.objects.filter(
                problem_id__in=[p.pk for p in pending],
                contest__end_time__gt=now).values_list('problem_id', flat=True))
            published, refused = [], 0
            may_open = organizers_may_open(contest) if pending else None
            for problem in pending:
                if problem.pk in blocked:
                    continue
                if not may_open(problem):
                    refused += 1
                    continue
                problem.is_public = True
                problem.is_listed = True
                problem.is_organization_private = False
                if problem.date is None:
                    problem.date = contest.end_time
                published.append(problem)
            if published:
                Problem.objects.bulk_update(published, ['is_public', 'is_listed', 'is_organization_private', 'date'])
                for problem in published:
                    transaction.on_commit(lambda problem=problem: problem_update(Problem, problem))
                transaction.on_commit(lambda: cache.delete(
                    'hot_problems:86400:%d' % settings.DMOJ_PROBLEM_HOT_PROBLEM_COUNT))
            # A refused problem keeps the contest unfinished: after the right is given it opens by itself.
            if not blocked and not refused:
                contest.problems_published_at = now
                contest.save(update_fields=['problems_published_at'])
                result['contests'] += 1
            result['problems'] += len(published)
            result['waiting'] += len(blocked)
            result['refused'] += refused
    return result
