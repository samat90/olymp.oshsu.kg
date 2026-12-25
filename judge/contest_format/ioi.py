from django.utils.translation import gettext as _, gettext_lazy

from judge.contest_format.legacy_ioi import LegacyIOIContestFormat
from judge.contest_format.registry import register_contest_format


@register_contest_format('ioi16')
class IOIContestFormat(LegacyIOIContestFormat):
    name = gettext_lazy('IOI (2016 and later)')
    config_defaults = {'cumtime': False}
    """
        cumtime: Specify True if time penalties are to be computed. Defaults to False.
    """

    def update_participation(self, participation):
        """Best result of every batch over all submissions. Tests outside batches count one by one."""
        from judge.models import SubmissionTestCase

        cumtime = 0
        score = 0
        format_data = {}

        rows = (SubmissionTestCase.objects
                .filter(submission__contest__participation=participation, submission__status='D')
                .values_list('submission__contest__problem_id', 'submission_id', 'submission__date',
                             'batch', 'case', 'points', 'total'))
        # problem -> submission -> part -> [earned, possible]; a part is a batch or a single unbatched test
        parts = {}
        dates = {}
        for problem_id, sub_id, date, batch, case, points, total in rows:
            key = ('b', batch) if batch is not None else ('t', case)
            part = parts.setdefault(problem_id, {}).setdefault(sub_id, {}).setdefault(key, [None, 0.0])
            points = points or 0.0
            part[0] = points if part[0] is None or batch is None else min(part[0], points)
            part[1] = max(part[1], total or 0.0) if batch is not None else (total or 0.0)
            dates[sub_id] = date

        contest_points = dict(participation.contest.contest_problems.values_list('id', 'points'))
        for problem_id, submissions in parts.items():
            best = {}
            possible = {}
            for sub_id, sub_parts in submissions.items():
                for key, (earned, total) in sub_parts.items():
                    possible[key] = max(possible.get(key, 0.0), total)
                    if key not in best or earned > best[key][0] or \
                            (earned == best[key][0] and dates[sub_id] < best[key][1]):
                        best[key] = (earned, dates[sub_id])
            full = sum(possible.values())
            earned = sum(points for points, date in best.values())
            if not full:
                continue
            points = contest_points.get(problem_id, 0) * earned / full
            time = max(date for points_, date in best.values() if points_) if earned else None
            dt = (time - participation.start).total_seconds() if self.config['cumtime'] and time else 0
            format_data[str(problem_id)] = {'points': round(points, self.contest.points_precision), 'time': dt}
            if self.config['cumtime'] and points:
                cumtime += dt
            score += points

        participation.cumtime = max(cumtime, 0)
        participation.score = round(score, self.contest.points_precision)
        participation.tiebreaker = 0
        participation.format_data = format_data
        participation.save()

    def get_short_form_display(self):
        yield _('The maximum score for each problem batch will be used.')

        if self.config['cumtime']:
            yield _('Ties will be broken by the sum of the last score altering submission time on problems with a '
                    'non-zero score.')
        else:
            yield _('Ties by score will **not** be broken.')
