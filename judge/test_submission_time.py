from django.test import TestCase
from django.urls import reverse

from judge.models import Language, Submission, SubmissionTestCase
from judge.models.tests.util import create_problem, create_user
from judge.utils.submission_time import attach_max_case_times, time_over_limit


class SubmissionTimeTest(TestCase):
    """Lists show the slowest test, not the sum; a TLE test reads as ">limit"."""
    fixtures = ['language_small.json']

    @classmethod
    def setUpTestData(cls):
        cls.user = create_user(username='st_user')
        cls.problem = create_problem(code='stp', points=100, is_public=True, time_limit=3)

    def submit(self, result, times, statuses=None):
        statuses = statuses or ['AC'] * len(times)
        sub = Submission.objects.create(user=self.user.profile, problem=self.problem,
                                        language=Language.objects.first(), status='D', result=result,
                                        time=sum(times), memory=1000, points=0, case_points=0, case_total=10)
        for i, (t, st) in enumerate(zip(times, statuses), 1):
            SubmissionTestCase.objects.create(submission=sub, case=i, status=st, time=t, memory=1000,
                                              points=0, total=1)
        return sub

    def test_slowest_test_not_sum(self):
        sub = self.submit('AC', [1.1, 0.7, 0.7, 0.7, 0.7, 0.7, 0.7, 0.6])
        [got] = attach_max_case_times(Submission.objects.filter(id=sub.id).select_related('problem'))
        self.assertAlmostEqual(got.time, 5.9)
        self.assertAlmostEqual(got.shown_time, 1.1)
        self.assertFalse(got.max_case_tle)

    def test_tle_shown_over_limit(self):
        sub = self.submit('TLE', [0.1, 8.99], ['AC', 'TLE'])
        [got] = attach_max_case_times([Submission.objects.select_related('problem').get(id=sub.id)])
        self.assertTrue(got.max_case_tle)

    def test_without_cases_falls_back_to_sum(self):
        sub = self.submit('AC', [])
        [got] = attach_max_case_times([Submission.objects.select_related('problem').get(id=sub.id)])
        self.assertIsNone(got.max_case_time)
        self.assertEqual(got.shown_time, sub.time)

    def test_one_query_per_page(self):
        subs = [self.submit('AC', [0.2, 0.3]) for _ in range(5)]
        rows = list(Submission.objects.filter(id__in=[s.id for s in subs]).select_related('problem'))
        with self.assertNumQueries(1):
            attach_max_case_times(rows)

    def test_over_limit_rules(self):
        self.assertTrue(time_over_limit(3.0, 1, 1))
        self.assertFalse(time_over_limit(0.9, 1, 1))
        self.assertFalse(time_over_limit(5.0, 0, 1))
        self.assertFalse(time_over_limit(None, 1, 1))

    def test_list_and_row_show_slowest(self):
        sub = self.submit('AC', [1.1, 2.4, 2.4])
        page = self.client.get(reverse('all_submissions')).content.decode()
        self.assertIn('2.40s', page)
        self.assertNotIn('5.90s', page)
        row = self.client.get(reverse('submission_single_query') + '?id=%d' % sub.id).content.decode()
        self.assertIn('2.40s', row)

    def test_tle_row(self):
        sub = self.submit('TLE', [0.1, 9.0], ['AC', 'TLE'])
        row = self.client.get(reverse('submission_single_query') + '?id=%d' % sub.id).content.decode()
        self.assertIn('&gt;3.00s', row)
