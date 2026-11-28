"""The study part of the user profile: what the owner sees and what stays private."""
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Course, CourseEnrollment, Deck, Language, ProblemType, Quiz, Submission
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
                     'Личный набор', 'Личная викторина', 'Уровень', 'Первая задача'):
            self.assertContains(page, text)

    def test_visitors_see_only_public_things_and_no_certificate_link(self):
        for viewer in (None, create_user(username='other')):
            page = self.page(viewer)
            self.assertContains(page, 'Открытый курс')
            self.assertContains(page, 'Открытый набор')
            for text in ('Закрытый курс', 'Идущий курс', 'OL26-000001-AA', 'Личный набор', 'Личная викторина'):
                self.assertNotContains(page, text)

    def test_topics_count_distinct_public_solved_problems(self):
        rows = study_profile.solved_topics(self.user.profile)
        self.assertEqual([(topic.name, count) for topic, count, _share in rows], [('graphs', 1)])
        self.assertTrue(ProblemType.objects.filter(name='secrettopic').exists())
