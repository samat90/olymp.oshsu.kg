"""Rights around making accounts, publishing problems and importing them."""
from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import Contest, ContestProblem, Language, Problem, ProblemGroup
from judge.models.tests.util import create_user
from judge.utils.contest_publication import publish_finished_contest_problems


class GenerateUsersRightsTests(TestCase):
    def setUp(self):
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        now = timezone.now()
        self.contest = Contest.objects.create(key='open', name='Open', is_visible=True,
                                              start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1))

    def post(self, user, **data):
        client = Client()
        client.force_login(user)
        form = {'count': '2', 'prefix': 'gen', 'password_length': '8', 'start_number': '1'}
        return client.post(reverse('admin_generate_users'), dict(form, **data))

    def users(self):
        from django.contrib.auth.models import User
        return User.objects.filter(username__startswith='gen')

    def test_staff_without_the_right_to_add_users_gets_nothing(self):
        moderator = create_user(username='moderator', is_staff=True)
        self.assertEqual(self.post(moderator).status_code, 403)
        self.assertFalse(self.users().exists())

    def test_a_contest_one_cannot_manage_cannot_be_made_private(self):
        helper = create_user(username='helper', is_staff=True, user_permissions=('add_user',))
        self.post(helper, contest=str(self.contest.id))
        self.contest.refresh_from_db()
        self.assertFalse(self.contest.is_private)
        self.assertFalse(self.users().exists())
        self.assertEqual(self.post(helper).status_code, 200)
        self.assertEqual(self.users().count(), 2)

    def test_administrator_still_works_and_prefix_is_checked(self):
        admin = create_user(username='root', is_superuser=True, is_staff=True)
        self.post(admin, prefix='gen/../x')
        self.assertFalse(self.users().exists())
        self.post(admin, contest=str(self.contest.id))
        self.contest.refresh_from_db()
        self.assertTrue(self.contest.is_private)
        self.assertEqual(self.contest.private_contestants.count(), 2)


class PublicationTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.group = ProblemGroup.objects.create(name='pub2', full_name='Publication')
        self.contest = self.make_contest('done', end=self.now)
        self.problem = Problem.objects.create(code='pub2', name='pub2', group=self.group, description='x',
                                              time_limit=1, memory_limit=65536, points=100, is_listed=False)
        ContestProblem.objects.create(contest=self.contest, problem=self.problem, points=100, order=0)

    def make_contest(self, key, end, **fields):
        fields.setdefault('is_visible', True)
        return Contest.objects.create(key=key, name=key, start_time=self.now - timedelta(hours=3), end_time=end,
                                      **fields)

    def published(self):
        publish_finished_contest_problems(self.now)
        self.problem.refresh_from_db()
        return self.problem.is_public

    def test_organization_contest_keeps_its_problems_closed(self):
        Contest.objects.filter(id=self.contest.id).update(is_organization_private=True)
        self.assertFalse(self.published())

    def test_problem_prepared_for_a_hidden_future_contest_stays_closed(self):
        later = self.make_contest('draft', end=self.now + timedelta(days=3), is_visible=False)
        ContestProblem.objects.create(contest=later, problem=self.problem, points=100, order=0)
        self.assertFalse(self.published())

    def test_ordinary_contest_still_publishes(self):
        self.assertTrue(self.published())
