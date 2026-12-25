"""Problems found by the review of the study sections."""
import datetime

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import GroupMember, Homework, HomeworkItem, Language, StudyGroup, Submission
from judge.models.tests.util import create_problem, create_user
from judge.utils import achievements, classroom


@override_settings(LANGUAGE_CODE='ru')
class StudyAuditTests(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.teacher = create_user(username='teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save()
        self.student = create_user(username='stud')
        self.group = StudyGroup.objects.create(teacher=self.teacher.profile, title='9 Б', code='ABC234')
        self.member = GroupMember.objects.create(group=self.group, profile=self.student.profile)
        self.problem = create_problem(code='audit1', is_public=True)

    def done_problem_item(self, homework):
        problem = create_problem(code='auditdone%d' % homework.id, is_public=True)
        HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.PROBLEM, problem=problem, target=50)
        Submission.objects.create(user=self.student.profile, problem=problem, language=Language.get_python3(),
                                  status='D', result='AC', case_points=1, case_total=1, points=1)

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

    def test_a_mistake_in_the_homework_form_does_not_make_two_homeworks(self):
        client = self.client_of(self.teacher)
        response = client.post(reverse('class_homework_new', args=(self.group.id,)),
                               {'title': 'ДЗ', 'problems': 'audit1 nothing'})
        homework = Homework.objects.get()
        edit = reverse('class_homework_edit', args=(self.group.id, homework.id))
        self.assertEqual(response.url, edit)
        self.assertContains(client.get(edit), 'nothing')
        client.post(edit, {'title': 'ДЗ'})
        self.assertEqual(Homework.objects.count(), 1)

    def test_homework_missed_after_its_due_date_lowers_the_average(self):
        now = timezone.now()
        GroupMember.objects.filter(id=self.member.id).update(joined=now - datetime.timedelta(days=10))
        done = Homework.objects.create(group=self.group, title='Сделано')
        self.done_problem_item(done)
        late = Homework.objects.create(group=self.group, title='Пропущено', due=now - datetime.timedelta(days=1))
        HomeworkItem.objects.create(homework=late, kind=HomeworkItem.PROBLEM, problem=self.problem)
        before = Homework.objects.create(group=self.group, title='До вступления',
                                         due=now - datetime.timedelta(days=30))
        HomeworkItem.objects.create(homework=before, kind=HomeworkItem.PROBLEM, problem=self.problem)
        self.assertEqual(classroom.journal(self.group)[1][0]['average'], 50)

    def test_a_task_whose_problem_was_deleted_does_not_count(self):
        homework = Homework.objects.create(group=self.group, title='ДЗ')
        self.done_problem_item(homework)
        HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.PROBLEM, problem=None, order=1)
        cell = classroom.homework_cells(homework, [self.student.profile.id])[self.student.profile.id]
        self.assertEqual((cell.grade, cell.complete), (100, True))

    def test_teacher_can_return_a_removed_student(self):
        client = self.client_of(self.teacher)
        url = reverse('class_manage', args=(self.group.id,))
        client.post(url, {'action': 'remove', 'member': self.member.id})
        self.assertContains(client.get(reverse('class_detail_study', args=(self.group.id,))), 'Вернуть')
        client.post(url, {'action': 'return', 'member': self.member.id})
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_removed)

    def test_nul_character_is_refused_not_an_error(self):
        self.assertEqual(Client().get('/quiz/?q=%00').status_code, 400)
        response = self.client_of(self.teacher).post(reverse('class_homework_new', args=(self.group.id,)),
                                                     {'title': 'a\x00b'})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Homework.objects.exists())

    def test_excel_text_loses_control_characters(self):
        self.assertEqual(classroom.safe_cell('a\x01b'), 'ab')
        self.assertEqual(classroom.safe_cell('\x01=1+1'), "'=1+1")

    def test_experience_is_a_sum_of_the_metrics(self):
        self.assertEqual(achievements.experience({'solved': 2, 'cards': 5000}, []), 20)
