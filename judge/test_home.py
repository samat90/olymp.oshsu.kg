from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import CourseEnrollment, Quiz, QuizQuestion
from judge.models.tests.util import create_contest, create_user
from judge.test_courses import add_lesson, make_course


def make_quiz(author, key, title, **kwargs):
    quiz = Quiz.objects.create(author=author.profile, key=key, title=title, **kwargs)
    QuizQuestion.objects.create(quiz=quiz, order=0, text='2+2?')
    return quiz


class HomePageTest(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.author = create_user(username='teacher')
        cls.student = create_user(username='student')
        make_quiz(cls.author, 'open1', 'Open quiz')
        make_quiz(cls.author, 'hidden1', 'Hidden quiz', is_hidden=True)
        cls.course = make_course(cls.author, title='Shown course')
        add_lesson(cls.course, title='First lesson')

    def setUp(self):
        cache.clear()

    def get(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        return response

    def test_guest_sees_public_blocks_only(self):
        response = self.get()
        self.assertContains(response, 'Open quiz')
        self.assertContains(response, 'Shown course')
        self.assertNotContains(response, 'Hidden quiz')
        self.assertContains(response, reverse('auth_login'))
        self.assertIsNone(response.context['hm']['course'])
        self.assertIsNone(response.context['hm']['awards'])

    def test_student_continues_the_course(self):
        CourseEnrollment.objects.create(course=self.course, profile=self.student.profile)
        self.client.force_login(self.student)
        response = self.get()
        block = response.context['hm']['course']
        self.assertEqual(block['course'], self.course)
        self.assertEqual(block['lesson'].title, 'First lesson')
        self.assertEqual((block['done'], block['total']), (0, 1))
        self.assertIsNotNone(response.context['hm']['awards'])

    def test_upcoming_contest_is_shown(self):
        create_contest(key='soon', name='Coming contest', is_visible=True,
                       start_time=timezone.now() + timedelta(days=1), end_time=timezone.now() + timedelta(days=2))
        self.assertContains(self.get(), 'Coming contest')

    def test_shared_blocks_are_cached(self):
        self.get()
        make_quiz(self.author, 'later1', 'Later quiz')
        self.assertNotContains(self.get(), 'Later quiz')
        cache.clear()
        self.assertContains(self.get(), 'Later quiz')

    def test_numbers_for_the_open_page(self):
        data = self.client.get(reverse('home_stats')).json()
        self.assertEqual(sorted(data), ['problems', 'solutions', 'today', 'users'])
        self.assertEqual((data['users'], data['today']), (2, 0))
