"""Time shown for a submission: the slowest test, not the sum over all tests.

Submission.time keeps the sum (rankings and tie-breaks use it). A test stopped for TLE is shown as ">limit":
the judge stops it by wall time (3 x limit), so the CPU time it reports says nothing useful.
"""
from django.db.models import Count, Max, Q

from judge.models import SubmissionTestCase


def time_over_limit(max_time, has_tle, time_limit):
    """Whether the slowest test is a TLE that should read ">limit"."""
    return bool(has_tle) and max_time is not None and time_limit is not None and max_time >= time_limit


def attach_max_case_times(submissions):
    """Set max_case_time and max_case_tle on each submission with one query for the whole page."""
    submissions = list(submissions)
    ids = [sub.id for sub in submissions]
    if not ids:
        return submissions
    rows = (SubmissionTestCase.objects.filter(submission_id__in=ids).order_by()
            .values('submission_id')
            .annotate(max_time=Max('time'), tle=Count('id', filter=Q(status='TLE'))))
    by_id = {row['submission_id']: row for row in rows}
    for sub in submissions:
        row = by_id.get(sub.id)
        if row is None or row['max_time'] is None:
            continue
        sub.max_case_time = row['max_time']
        sub.max_case_tle = time_over_limit(row['max_time'], row['tle'], sub.problem.time_limit)
    return submissions
