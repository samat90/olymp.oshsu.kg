from importlib import import_module

from django.apps import apps
from django.test import TestCase
from django.utils import timezone

from judge.models import Contest, ContestTag, Language
from judge.models.tests import test_contest_formats
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_problem, create_user
from judge.utils import olympiads

# Olympiad problems: samples worth 0 points, then unbatched tests (problemsets/*/build.py).
FULL = [(None, 0, 0), (None, 0, 0)] + [(None, 5, 5)] * 20
NINE_OF_TEN = [(None, 10, 10)] * 9 + [(None, 0, 10)]


class OlympiadScoringTest(TestCase):
    """A solved olympiad problem is worth 100, a partly solved one its share of passed tests."""

    fixtures = ['language_small.json']
    submit = test_contest_formats.ContestFormatScoringTest.submit
    make_contest = test_contest_formats.ContestFormatScoringTest.make_contest

    def setUp(self):
        self.language = Language.objects.first()
        self.user = create_user(username='olscore_user')
        self.problem_a = create_problem(code='olsa', points=100, partial=True)
        self.problem_b = create_problem(code='olsb', points=100, partial=True)

    def test_olympiad_format_counts_passed_tests(self):
        contest, participation, cp_a, cp_b = self.make_contest('olscore', olympiads.MONTHLY_FORMAT)
        self.submit(participation, cp_a, FULL, 10)
        self.submit(participation, cp_b, NINE_OF_TEN, 20)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 190)
        self.assertEqual(participation.format_data[str(cp_a.id)]['points'], 100)
        self.assertEqual(participation.format_data[str(cp_b.id)]['points'], 90)


class OlympiadScoringMigrationTest(TestCase):
    fixtures = ['language_small.json']
    submit = test_contest_formats.ContestFormatScoringTest.submit

    def setUp(self):
        self.language = Language.objects.first()
        self.user = create_user(username='olmig_user')
        self.problem = create_problem(code='olmig', points=100, partial=True)
        self.monthly = ContestTag.objects.get_or_create(name='monthly', defaults={'color': '#d9822b'})[0]
        self.training = ContestTag.objects.get_or_create(name='training', defaults={'color': '#1d8a5c'})[0]

    def contest(self, key, tag=None, finished=False):
        contest = create_contest(key=key, format_name='ioi16')
        if finished:
            Contest.objects.filter(id=contest.id).update(
                start_time=timezone.now() - timezone.timedelta(days=10),
                end_time=timezone.now() - timezone.timedelta(days=9))
        if tag:
            contest.tags.add(tag)
        return contest

    def run_forward(self):
        migration = import_module('judge.migrations.0224_olympiads_partial_scoring')
        migration.to_legacy_ioi(apps, None)

    def test_open_olympiads_switch_and_rescore(self):
        training = self.contest('olmig_training', self.training)
        cp = create_contest_problem(contest=training, problem=self.problem, points=100, partial=True)
        participation = create_contest_participation(contest=training, user=self.user.profile)
        self.submit(participation, cp, FULL, 5)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 0)  # the worst test of an unbatched problem is a 0-point sample
        monthly = self.contest('olmig_monthly', self.monthly)

        self.run_forward()

        self.assertEqual(Contest.objects.get(id=training.id).format_name, 'ioi')
        self.assertEqual(Contest.objects.get(id=monthly.id).format_name, 'ioi')
        participation.refresh_from_db()
        self.assertEqual(participation.score, 100)

    def test_finished_and_other_contests_stay(self):
        finished = self.contest('olmig_finished', self.monthly, finished=True)
        other = self.contest('olmig_other')
        self.run_forward()
        self.assertEqual(Contest.objects.get(id=finished.id).format_name, 'ioi16')
        self.assertEqual(Contest.objects.get(id=other.id).format_name, 'ioi16')
