"""The study part of the user profile: what the owner sees and what stays private."""
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Course, CourseEnrollment, Deck, Language, ProblemType, Quiz, QuizQuestion, Submission
from judge.models.tests.util import create_problem, create_user
from judge.utils import daily, study, study_profile


@override_settings(LANGUAGE_CODE='ru')
class ProfileStudyTests(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.user = create_user(username='stud')
        teacher = create_user(username='teach')
        for name in ('graphs', 'secrettopic'):
            ProblemType.objects.get_or_create(name=name, defaults={'full_name': name})
        problem = create_problem(code='topic1', is_public=True, types=('graphs',))
        secret = create_problem(code='topic2', is_public=False, types=('secrettopic',))
        for item in (problem, problem, secret):
            Submission.objects.create(user=self.user.profile, problem=item, language=Language.get_python3(),
                                      status='D', result='AC', case_points=1, case_total=1, points=1)
        self.user.profile.calculate_points()
        daily.record(self.user.profile, study.today())
        self.done = self.enroll(teacher, 'Открытый курс', 'public01', completed=True, code='OL26-000001-AA')
        self.enroll(teacher, 'Закрытый курс', 'link0001', completed=True, access=Course.LINK)
        self.enroll(teacher, 'Идущий курс', 'public02', completed=False)
        Deck.objects.create(author=self.user.profile, key='mine0001', title='Открытый набор')
        Deck.objects.create(author=self.user.profile, key='mine0002', title='Личный набор', access=Deck.LINK)
        Quiz.objects.create(author=self.user.profile, key='mine0003', title='Личная викторина', access=Quiz.LINK)

    def enroll(self, teacher, title, key, completed, access=Course.PUBLIC, code=None):
        course = Course.objects.create(author=teacher.profile, title=title, key=key, access=access,
                                       status=Course.PUBLISHED)
        return CourseEnrollment.objects.create(course=course, profile=self.user.profile, certificate_code=code,
                                               completed_at=timezone.now() if completed else None)

    def page(self, viewer=None):
        client = Client()
        if viewer:
            client.force_login(viewer)
        response = client.get(reverse('user_page', args=('stud',)))
        self.assertEqual(response.status_code, 200)
        return response

    def test_owner_sees_everything(self):
        page = self.page(self.user)
        for text in ('Открытый курс', 'Закрытый курс', 'Идущий курс', 'OL26-000001-AA', 'Открытый набор',
                     'Личный набор', 'Уровень', 'Первая задача'):
            self.assertContains(page, text)

    def test_visitors_see_only_public_things_and_no_certificate_link(self):
        for viewer in (None, create_user(username='other')):
            page = self.page(viewer)
            self.assertContains(page, 'Открытый курс')
            self.assertContains(page, 'Открытый набор')
            for text in ('Закрытый курс', 'Идущий курс', 'OL26-000001-AA', 'Личный набор', 'Личная викторина'):
                self.assertNotContains(page, text)
            # The author has no open quizzes, so other people get no quiz tab.
            self.assertNotContains(page, reverse('user_quizzes', args=('stud',)))

    def test_quizzes_are_a_profile_tab(self):
        opened = Quiz.objects.create(author=self.user.profile, key='mine0004', title='Открытая викторина')
        QuizQuestion.objects.create(quiz=opened, type=QuizQuestion.SINGLE, order=0, text='Вопрос')
        Quiz.objects.create(author=self.user.profile, key='mine0007', title='Пустая викторина')
        Quiz.objects.create(author=self.user.profile, key='mine0005', title='Скрытая викторина', is_hidden=True)
        Quiz.objects.create(author=self.user.profile, key='mine0006', title='Удалённая викторина', is_deleted=True)
        url = reverse('user_quizzes', args=('stud',))
        client = Client()
        client.force_login(self.user)
        for page in (client.get(url), client.get(reverse('quiz_my'))):
            for text in ('Открытая викторина', 'Скрытая викторина', 'Личная викторина', 'Мои викторины',
                         reverse('quiz_delete', args=('mine0003',)), reverse('quiz_new')):
                self.assertContains(page, text)
            self.assertNotContains(page, 'Удалённая викторина')
        self.assertContains(client.get(reverse('user_page', args=('stud',))), url)
        for viewer in (None, create_user(username='other')):
            other = Client()
            if viewer:
                other.force_login(viewer)
            self.assertContains(other.get(reverse('user_page', args=('stud',))), url)
            page = other.get(url)
            self.assertContains(page, 'Открытая викторина')
            for text in ('Скрытая викторина', 'Личная викторина', 'Удалённая викторина', 'Пустая викторина',
                         reverse('quiz_delete', args=('mine0004',)), reverse('quiz_edit', args=('mine0004',))):
                self.assertNotContains(page, text)

    def test_quiz_tab_pages_without_numbers(self):
        for n in range(25):
            Quiz.objects.create(author=self.user.profile, key='page%04d' % n, title='Викторина %02d' % n)
        url = reverse('user_quizzes', args=('stud',))
        client = Client()
        client.force_login(self.user)
        first = client.get(url)
        self.assertContains(first, 'data-infinite')
        self.assertContains(first, 'rel="next"')
        second = client.get(url + '?page=2')
        self.assertEqual(second.status_code, 200)
        self.assertNotContains(second, 'rel="next"')
        self.assertEqual(first.content.decode().count('qz-myrow"') + second.content.decode().count('qz-myrow"'), 26)

    def test_solved_problems_tab(self):
        page = Client().get(reverse('user_problems', args=('stud',)))
        self.assertContains(page, reverse('problem_detail', args=('topic1',)))
        self.assertNotContains(page, reverse('problem_detail', args=('topic2',)))
        self.assertNotContains(page, 'pp-table')

    def test_topics_count_distinct_public_solved_problems(self):
        rows = study_profile.solved_topics(self.user.profile)
        self.assertEqual([(topic.name, count) for topic, count, _share in rows], [('graphs', 1)])
        self.assertTrue(ProblemType.objects.filter(name='secrettopic').exists())
