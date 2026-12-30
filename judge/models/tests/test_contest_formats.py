from django.test import TestCase
from django.utils import timezone

from judge.models import ContestSubmission, Language, Submission, SubmissionTestCase
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_problem, create_user


class ContestFormatScoringTest(TestCase):
    """Every contest format must score submissions on the database we run in production (PostgreSQL)."""

    fixtures = ['language_small.json']

    def setUp(self):
        self.language = Language.objects.first()
        self.user = create_user(username='scoring_user')
        self.problem_a = create_problem(code='fmta', points=100, partial=True)
        self.problem_b = create_problem(code='fmtb', points=100, partial=True)

    def make_contest(self, key, format_name):
        contest = create_contest(key=key, format_name=format_name)
        cp_a = create_contest_problem(contest=contest, problem=self.problem_a, points=100, partial=True, order=1)
        cp_b = create_contest_problem(contest=contest, problem=self.problem_b, points=100, partial=True, order=2)
        participation = create_contest_participation(contest=contest, user=self.user.profile)
        return contest, participation, cp_a, cp_b

    def submit(self, participation, contest_problem, cases, minutes):
        """cases: list of (batch, points, total)."""
        sub = Submission.objects.create(user=self.user.profile, problem=contest_problem.problem,
                                        language=self.language, status='D', result='AC')
        Submission.objects.filter(id=sub.id).update(date=participation.start + timezone.timedelta(minutes=minutes))
        got = 0
        total = 0
        for i, (batch, points, case_total) in enumerate(cases, 1):
            SubmissionTestCase.objects.create(submission=sub, case=i, status='AC' if points else 'WA',
                                              points=points, total=case_total, batch=batch)
            got += points
            total += case_total
        sub.case_points = got
        sub.case_total = total
        sub.points = contest_problem.points * got / total
        sub.save()
        Submission.objects.filter(id=sub.id).update(date=participation.start + timezone.timedelta(minutes=minutes))
        ContestSubmission.objects.create(submission=sub, problem=contest_problem, participation=participation,
                                         points=sub.points)
        return sub

    def test_ioi16_takes_best_batch_from_different_submissions(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_ioi16', 'ioi16')
        # First try solves batch 1 only, second try solves batch 2 only: IOI 2016+ adds the best of each.
        self.submit(participation, cp_a, [(1, 50, 50), (2, 0, 50)], 10)
        self.submit(participation, cp_a, [(1, 0, 50), (2, 50, 50)], 20)
        self.submit(participation, cp_b, [(None, 30, 100)], 5)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 130)
        self.assertEqual(participation.format_data[str(cp_a.id)]['points'], 100)

    def test_legacy_ioi(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_ioi', 'ioi')
        self.submit(participation, cp_a, [(None, 40, 100)], 10)
        self.submit(participation, cp_a, [(None, 70, 100)], 20)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 70)

    def test_icpc(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_icpc', 'icpc')
        self.submit(participation, cp_a, [(None, 0, 100)], 10)
        self.submit(participation, cp_a, [(None, 100, 100)], 20)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 100)

    def test_atcoder(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_atcoder', 'atcoder')
        self.submit(participation, cp_a, [(None, 100, 100)], 15)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 100)

    def test_default(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_default', 'default')
        self.submit(participation, cp_b, [(None, 60, 100)], 15)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 60)

    def test_ioi16_counts_unbatched_tests_one_by_one(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_ioi16_tests', 'ioi16')
        # Two 0-point samples, then ten tests: nine passed.
        self.submit(participation, cp_a, [(None, 0, 0)] * 2 + [(None, 10, 10)] * 9 + [(None, 0, 10)], 10)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 90)

    def test_ioi16_scales_to_contest_points(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_ioi16_scale', 'ioi16')
        cp_a.points = 50
        cp_a.save()
        self.submit(participation, cp_a, [(1, 30, 30), (2, 0, 70)], 10)
        self.submit(participation, cp_a, [(1, 0, 30), (2, 70, 70)], 20)
        self.submit(participation, cp_b, [(None, 5, 5)] * 3 + [(None, 0, 5)], 30)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.format_data[str(cp_a.id)]['points'], 50)
        self.assertEqual(participation.format_data[str(cp_b.id)]['points'], 75)
        self.assertEqual(participation.score, 125)

    def test_codeforces(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_cf', 'codeforces')
        self.submit(participation, cp_a, [(None, 40, 100)], 5)
        self.submit(participation, cp_a, [(None, 0, 100)], 10)
        self.submit(participation, cp_a, [(None, 100, 100)], 25)
        self.submit(participation, cp_a, [(None, 100, 100)], 30)  # after the solution: changes nothing
        self.submit(participation, cp_b, [(None, 90, 100)], 15)
        participation.recompute_results()
        participation.refresh_from_db()
        # 100 * (1 - 25 / 250) = 90, minus 10% for each of the two wrong tries
        self.assertEqual(participation.format_data[str(cp_a.id)]['points'], 70)
        self.assertEqual(participation.format_data[str(cp_a.id)]['wrong'], 2)
        self.assertEqual(participation.format_data[str(cp_b.id)]['points'], 0)
        self.assertEqual(participation.score, 70)

    def test_codeforces_keeps_a_minimum(self):
        contest, participation, cp_a, cp_b = self.make_contest('fmt_cf_min', 'codeforces')
        for minute in range(5):
            self.submit(participation, cp_a, [(None, 0, 100)], minute)
        self.submit(participation, cp_a, [(None, 100, 100)], 240)
        participation.recompute_results()
        participation.refresh_from_db()
        self.assertEqual(participation.score, 30)

    def test_codeforces_config(self):
        from django.core.exceptions import ValidationError
        from judge.contest_format import CodeforcesContestFormat
        CodeforcesContestFormat.validate({'decay_minutes': 120, 'minimum': 50})
        for bad in ({'decay_minutes': 0}, {'minimum': 150}, {'other': 1}, {'wrong_penalty': 'x'}, []):
            with self.assertRaises(ValidationError):
                CodeforcesContestFormat.validate(bad)

    def test_every_format_renders_ranking_cells(self):
        from judge.contest_format import formats
        for number, name in enumerate(sorted(formats)):
            contest, participation, cp_a, cp_b = self.make_contest('fmt_cell%d' % number, name)
            self.submit(participation, cp_a, [(None, 100, 100)], 10)
            participation.recompute_results()
            participation.refresh_from_db()
            self.assertIn('<td', str(contest.format.display_user_problem(participation, cp_a)), name)
            self.assertIn('<td', str(contest.format.display_participation_result(participation)), name)
            self.assertTrue(list(contest.format.get_short_form_display()), name)
