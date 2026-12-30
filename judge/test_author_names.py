"""Authors of courses, quizzes and problems are shown by surname and name, the login when the profile has none."""
from django.test import TestCase, override_settings
from django.urls import reverse

from judge.jinja2.reference import author_name, link_author
from judge.models.tests.util import create_user
from judge.test_courses import add_lesson, make_course
from judge.test_quiz import make_quiz


@override_settings(LANGUAGE_CODE='ru')
class AuthorNameTests(TestCase):
    def setUp(self):
        self.named = create_user(username='karabaev', first_name='Самат', last_name='Карабаев')
        self.bare = create_user(username='nobody7')

    def test_the_helper(self):
        self.assertEqual(author_name(self.named.profile), 'Карабаев Самат')
        self.assertEqual(author_name(self.bare), 'nobody7')
        self.assertIn('Карабаев Самат', link_author(self.named))

    def test_course_pages(self):
        course = make_course(self.named, title='ООП на Python')
        add_lesson(course, 'Классы')
        catalog = self.client.get(reverse('course_catalog'))
        self.assertContains(catalog, 'Карабаев Самат')
        self.assertContains(self.client.get(reverse('course_detail', args=[course.key])), 'Карабаев Самат')

    def test_quiz_pages(self):
        quiz = make_quiz(self.named, title='Циклы')
        self.assertContains(self.client.get(reverse('quiz_detail', args=[quiz.key])), 'Карабаев Самат')
        quiz = make_quiz(self.bare, title='Списки')
        self.assertContains(self.client.get(reverse('quiz_detail', args=[quiz.key])), 'nobody7')
