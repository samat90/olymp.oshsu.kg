from datetime import timedelta

from django.core.exceptions import ValidationError
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy

from judge.contest_format.default import DefaultContestFormat
from judge.contest_format.registry import register_contest_format
from judge.utils.timedelta import nice_repr


@register_contest_format('codeforces')
class CodeforcesContestFormat(DefaultContestFormat):
    """Only a full solution scores. The value of a problem falls with time and with every wrong try,
    but never below a share of its points."""

    name = gettext_lazy('Codeforces')
    config_defaults = {'decay_minutes': 250, 'wrong_penalty': 10, 'minimum': 30}
    config_validators = {
        'decay_minutes': lambda x: x > 0,
        'wrong_penalty': lambda x: 0 <= x <= 100,
        'minimum': lambda x: 0 <= x <= 100,
    }
    """
        decay_minutes: minutes in which a problem would lose all its points. Defaults to 250.
        wrong_penalty: percent of the points taken for every wrong try before the solution. Defaults to 10.
        minimum: a solved problem is worth at least this percent of its points. Defaults to 30.
    """

    @classmethod
    def validate(cls, config):
        if config is None:
            return

        if not isinstance(config, dict):
            raise ValidationError(_('Codeforces-styled contest expects no config or dict as config'))

        for key, value in config.items():
            if key not in cls.config_defaults:
                raise ValidationError(_('unknown config key "%s"') % key)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValidationError(_('invalid type for config key "%s"') % key)
            if not cls.config_validators[key](value):
                raise ValidationError('invalid value "%s" for config key "%s"' % (value, key))

    def __init__(self, contest, config):
        self.config = self.config_defaults.copy()
        self.config.update(config or {})
        self.contest = contest

    def problem_value(self, full_points, minutes, wrong):
        value = full_points * (1 - minutes / self.config['decay_minutes'])
        value -= full_points * self.config['wrong_penalty'] / 100 * wrong
        return max(value, full_points * self.config['minimum'] / 100)

    def update_participation(self, participation):
        score = 0
        format_data = {}

        tries = (participation.submissions
                 .exclude(submission__result__isnull=True)
                 .exclude(submission__result__in=['IE', 'CE'])
                 .values_list('problem_id', 'problem__points', 'points', 'submission__date')
                 .order_by('submission__date', 'submission_id'))
        problems = {}
        for problem_id, full_points, points, date in tries:
            state = problems.setdefault(problem_id, {'full': full_points, 'wrong': 0, 'time': None})
            if state['time'] is not None:
                continue
            if full_points and points >= full_points - 1e-9:
                state['time'] = date
            else:
                state['wrong'] += 1

        for problem_id, state in problems.items():
            if state['time'] is None:
                format_data[str(problem_id)] = {'points': 0, 'time': 0, 'wrong': state['wrong']}
                continue
            dt = max((state['time'] - participation.start).total_seconds(), 0)
            points = round(self.problem_value(state['full'], dt / 60, state['wrong']),
                           self.contest.points_precision)
            format_data[str(problem_id)] = {'points': points, 'time': dt, 'wrong': state['wrong']}
            score += points

        participation.cumtime = 0
        participation.score = round(score, self.contest.points_precision)
        participation.tiebreaker = 0
        participation.format_data = format_data
        participation.save()

    def display_user_problem(self, participation, contest_problem):
        format_data = (participation.format_data or {}).get(str(contest_problem.id))
        if not format_data:
            return mark_safe('<td></td>')
        url = reverse('contest_user_submissions',
                      args=[self.contest.key, participation.user.user.username, contest_problem.problem.code])
        if not format_data['points']:
            return format_html('<td class="failed-score"><a href="{url}">-{wrong}</a></td>',
                               url=url, wrong=format_data.get('wrong', 0))
        return format_html(
            '<td class="{state}"><a href="{url}">{points}<div class="solving-time">{time}</div></a></td>',
            state=self.best_solution_state(contest_problem.points, contest_problem.points),
            url=url,
            points=floatformat(format_data['points']),
            time=nice_repr(timedelta(seconds=format_data['time']), 'noday'),
        )

    def display_participation_result(self, participation):
        return format_html(
            '<td class="user-points"><a href="{url}">{points}</a></td>',
            url=reverse('contest_all_user_submissions', args=[self.contest.key, participation.user.user.username]),
            points=floatformat(participation.score, -self.contest.points_precision),
        )

    def get_short_form_display(self):
        yield _('Only a full solution of a problem scores.')
        yield _('A problem loses points with time and with every wrong try before the solution, '
                'but keeps at least %d%% of them.') % self.config['minimum']
        yield _('Ties by score will **not** be broken.')
