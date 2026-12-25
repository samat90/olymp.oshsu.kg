import re
from datetime import timedelta
from pathlib import Path

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import CourseEnrollment, Language, Quiz, QuizQuestion, Submission
from judge.models.tests.util import create_contest, create_problem, create_user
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
        self.assertEqual(sorted(data), ['problems', 'solutions', 'today'])
        self.assertEqual(data['today'], 0)

    def test_quiz_of_the_day_needs_a_cover(self):
        self.assertIsNone(self.get().context['hm']['quiz_day'])
        cache.clear()
        make_quiz(self.author, 'cover1', 'Covered quiz', cover='quiz/covers/a.png')
        self.assertEqual(self.get().context['hm']['quiz_day']['key'], 'cover1')

    def test_week_top_counts_only_new_solutions(self):
        problem = create_problem(code='week1', is_public=True, points=10)
        again = create_problem(code='week2', is_public=True, points=7)
        language = Language.objects.get(key='PY3')

        def solve(target, days):
            submission = Submission.objects.create(user=self.student.profile, problem=target, language=language,
                                                   result='AC', status='D', points=target.points)
            Submission.objects.filter(id=submission.id).update(date=timezone.now() - timedelta(days=days))

        solve(again, 30)
        solve(again, 1)
        solve(problem, 1)
        solve(problem, 0)
        top = self.get().context['hm']['week_top']
        self.assertEqual([(row['username'], row['points'], row['solved']) for row in top], [('student', 10, 1)])

    def test_signed_in_user_sees_streak_and_today(self):
        self.client.force_login(self.student)
        response = self.get()
        self.assertEqual(response.context['hm']['today']['solved'], 0)
        self.assertContains(response, 'hm-today')

    def test_guest_has_bottom_menu_and_no_personal_strip(self):
        response = self.get()
        self.assertContains(response, 'id="bottom-nav"')
        self.assertNotContains(response, 'hm-today')

    def test_big_numbers_are_spaced(self):
        cache.set('hm:counts', {'problems': 2096, 'solutions': 12067, 'today': 5})
        self.assertContains(self.get(), '>12 067</dd>')


class HeroSkyLayersTest(SimpleTestCase):
    """The sun, the moon and the stars always stay behind the clouds."""

    root = Path(__file__).resolve().parent.parent

    def read(self, name):
        return (self.root / name).read_text(encoding='utf-8')

    def test_sky_bodies_come_before_the_clouds(self):
        html = self.read('templates/home/hero.html')
        first_cloud = html.index('hm-cloud-1')
        for body in ('hm-stars', 'hm-sun', 'hm-moon'):
            self.assertLess(html.index(body), first_cloud, body)

    def test_nothing_in_the_sky_is_lifted_above_the_clouds(self):
        css = self.read('resources/home/home.css')
        for rule in re.findall(r'[^{}]*\.hm-(?:stars|sun|moon)\b[^{}]*\{[^}]*\}', css):
            self.assertNotIn('z-index', rule.split('{', 1)[1], rule)

    def test_clouds_are_solid_and_painted_in_the_sky_colour(self):
        css = self.read('resources/home/home.css')
        # Only a browser without color-mix keeps the old see-through clouds.
        modern = re.sub(r'@supports not \(color: color-mix[^{]*\{(?:[^{}]*\{[^}]*\})*\s*\}', '', css)
        self.assertNotEqual(modern, css)
        cloud_rules = re.findall(r'([^{}]*\.hm-cloud[^{}]*)\{([^}]*)\}', modern)
        self.assertTrue(cloud_rules)
        for selector, body in cloud_rules:
            self.assertNotRegex(body, r'(^|;)\s*opacity\s*:', selector.strip())
        self.assertIn('color-mix(in srgb, #fff var(--hm-cloud), var(--hm-cloud-sky))', css)
        self.assertIn("setProperty('--hm-cloud-sky'", self.read('resources/home/home.js'))
