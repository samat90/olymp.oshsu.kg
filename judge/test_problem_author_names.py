"""Problem and contest pages show their authors by surname and name; the login only when the profile has no name."""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import Contest, Solution
from judge.models.tests.util import create_problem, create_user


class ProblemAuthorNameTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.named = create_user(username='samat1', first_name='Самат Эркинович', last_name='Карабаев')
        cls.unnamed = create_user(username='jury2')
        cls.problem = create_problem(code='hardnames', name='Задача', is_public=True,
                                     authors=('samat1', 'jury2'))
        Solution.objects.create(problem=cls.problem, is_public=True, publish_on=timezone.now() - timedelta(days=1),
                                content='Разбор').authors.add(cls.named.profile, cls.unnamed.profile)
        start = timezone.now() - timedelta(days=2)
        cls.contest = Contest.objects.create(key='namescontest', name='Соревнование', start_time=start,
                                             end_time=start + timedelta(hours=3), is_visible=True,
                                             show_short_display=True)
        cls.contest.authors.add(cls.named.profile, cls.unnamed.profile)

    def setUp(self):
        cache.clear()

    def assert_names(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        text = response.content.decode()
        self.assertIn('title="samat1">Карабаев Самат</a>', text)
        self.assertIn('>jury2</a>', text)
        self.assertNotIn('>samat1</a>', text)
        self.assertNotIn('Эркинович', text)
        return text

    def test_problem_page(self):
        self.assert_names(reverse('problem_detail', args=['hardnames']))

    def test_problem_page_in_every_language(self):
        for language in ('ky', 'en'):
            self.client.cookies['django_language'] = language
            self.assert_names(reverse('problem_detail', args=['hardnames']))

    def test_editorial(self):
        self.assert_names(reverse('problem_editorial', args=['hardnames']))

    def test_contest_page(self):
        self.assert_names(reverse('contest_view', args=['namescontest']))

    def test_new_name_shows_at_once(self):
        url = reverse('problem_detail', args=['hardnames'])
        self.assert_names(url)
        user = self.unnamed
        user.first_name, user.last_name = 'Айгуль', 'Осмонова'
        user.save(update_fields=['first_name', 'last_name'])
        text = self.client.get(url).content.decode()
        self.assertIn('title="jury2">Осмонова Айгуль</a>', text)
        self.assertNotIn('>jury2</a>', text)

    def test_other_changes_keep_the_cache(self):
        url = reverse('problem_detail', args=['hardnames'])
        self.assert_names(url)
        user = self.unnamed
        user.first_name, user.last_name = 'Айгуль', 'Осмонова'
        user.save(update_fields=['email'])
        # Only a change of surname or name clears the cached line.
        self.assertIn('>jury2</a>', self.client.get(url).content.decode())
