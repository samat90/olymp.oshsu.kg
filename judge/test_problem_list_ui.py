"""Problem list: filters fold away on phones and difficulty is shown by level."""
from django.test import TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_problem


@override_settings(LANGUAGE_CODE='ru')
class ProblemListUiTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        create_problem('easy1', name='Лёгкая', is_public=True, difficulty=10)
        create_problem('mid1', name='Средняя', is_public=True, difficulty=40)
        create_problem('hard1', name='Сложная', is_public=True, difficulty=80)
        create_problem('none1', name='Без оценки', is_public=True)

    def test_difficulty_levels(self):
        page = self.client.get(reverse('problem_list')).content.decode()
        self.assertIn('difficulty-easy', page)
        self.assertIn('difficulty-medium', page)
        self.assertIn('difficulty-hard', page)
        self.assertIn('>10%<', page)

    def test_filters_folded_without_active_filter(self):
        page = self.client.get(reverse('problem_list')).content.decode()
        self.assertIn('id="filter-toggle"', page)
        self.assertIn('class="filter-more"', page)
        self.assertNotIn('filter-more open', page)

    def test_filters_open_when_a_filter_is_on(self):
        page = self.client.get(reverse('problem_list'), {'difficulty_start': 30}).content.decode()
        self.assertIn('filter-more open', page)
        self.assertIn('aria-expanded="true"', page)
