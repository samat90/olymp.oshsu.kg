"""Problem hints: when they open, who sees them, the editor."""
import datetime

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestProblem, HintView, Language, MiscConfig, ProblemHint, Submission
from judge.models.tests.util import create_contest, create_problem, create_user
from judge.utils import hints


@override_settings(LANGUAGE_CODE='ru')
class HintTests(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.student = create_user(username='stud')
        self.author = create_user(username='author', user_permissions=('edit_own_problem',))
        self.problem = create_problem(code='hinted', is_public=True, authors=('author',))
        self.first = ProblemHint.objects.create(problem=self.problem, order=1, text='Первая **идея**', after_fails=2)
        self.analysis = ProblemHint.objects.create(problem=self.problem, kind=ProblemHint.ANALYSIS,
                                                   text='Секретный разбор', after_fails=5)

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

    def submit(self, result='WA', points=0, status='D'):
        return Submission.objects.create(user=self.student.profile, problem=self.problem, status=status,
                                         language=Language.get_python3(), result=result, case_points=points,
                                         case_total=1, points=points)

    def open(self, hint, user=None):
        url = reverse('problem_hint_open', args=(self.problem.code, hint.id))
        return self.client_of(user or self.student).post(url)

    def test_hint_opens_after_enough_failed_submissions(self):
        self.assertEqual(self.open(self.first).status_code, 403)
        self.submit()
        self.submit(result='CE', status='CE')  # a compile error is not counted
        self.assertEqual(self.open(self.first).status_code, 403)
        self.submit()
        response = self.open(self.first)
        self.assertIn('<strong>идея</strong>', response.json()['html'])
        self.assertEqual(HintView.objects.count(), 1)
        self.open(self.first)
        self.assertEqual(HintView.objects.count(), 1)
        self.assertEqual(self.open(self.analysis).status_code, 403)

    def test_solution_opens_everything(self):
        self.submit(result='AC', points=1)
        self.assertEqual(self.open(self.analysis).status_code, 200)

    def test_time_opens_a_hint_only_after_a_first_submission(self):
        ProblemHint.objects.filter(id=self.first.id).update(after_minutes=30)
        self.assertEqual(self.open(self.first).status_code, 403)
        submission = self.submit()
        self.assertEqual(self.open(self.first).status_code, 403)
        Submission.objects.filter(id=submission.id).update(date=timezone.now() - datetime.timedelta(minutes=31))
        self.assertEqual(self.open(self.first).status_code, 200)

    def test_problem_page_never_contains_hint_text(self):
        for _n in range(6):
            self.submit()
        page = self.client_of(self.student).get(reverse('problem_detail', args=(self.problem.code,)))
        self.assertContains(page, 'st-hint-button')
        self.assertNotContains(page, 'Секретный разбор')
        self.assertNotContains(page, 'Первая')

    def test_no_hints_while_the_problem_is_in_a_running_olympiad(self):
        for _n in range(6):
            self.submit()
        contest = create_contest(key='live', start_time=timezone.now() - datetime.timedelta(hours=1),
                                 end_time=timezone.now() + datetime.timedelta(hours=1))
        ContestProblem.objects.create(contest=contest, problem=self.problem, points=100, order=1)
        self.assertTrue(hints.running_contest(self.problem))
        self.assertEqual(self.open(self.first).status_code, 404)
        page = self.client_of(self.student).get(reverse('problem_detail', args=(self.problem.code,)))
        self.assertNotContains(page, 'st-hint-button')
        self.assertEqual(self.open(self.first, self.author).status_code, 200)

    def test_hidden_problem_gives_nothing(self):
        for _n in range(6):
            self.submit()
        self.problem.is_public = False
        self.problem.save()
        self.assertEqual(self.open(self.first).status_code, 404)

    def test_section_switch(self):
        for _n in range(6):
            self.submit()
        MiscConfig.objects.create(key='hints_disabled', value='1')
        cache.clear()
        self.assertEqual(self.open(self.first).status_code, 404)

    def test_only_problem_editors_edit(self):
        url = reverse('problem_hints', args=(self.problem.code,))
        self.assertEqual(self.client_of(self.student).get(url).status_code, 404)
        self.assertEqual(Client().get(url).status_code, 302)
        client = self.client_of(self.author)
        self.assertContains(client.get(url), 'Секретный разбор')
        prefix, other = 'h%d_' % self.first.id, 'h%d_' % self.analysis.id
        client.post(url, {
            prefix + 'text': 'Новая идея', prefix + 'kind': 'hint', prefix + 'order': '1', prefix + 'fails': '4',
            other + 'delete': 'on',
            'new0_text': 'Ещё одна', 'new0_kind': 'hint', 'new0_order': '2', 'new0_fails': '', 'new1_text': '  ',
        })
        self.assertEqual(
            list(ProblemHint.objects.order_by('order').values_list('text', 'after_fails', 'after_minutes')),
            [('Новая идея', 4, None), ('Ещё одна', 6, None)])
