"""The teacher's room: classes, joining by code, homework results, marks, the journal and who may see what."""
import datetime
from io import BytesIO

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from judge.models import Deck, DeckResult, GroupMember, Homework, HomeworkItem, HomeworkMark, Language, \
    MiscConfig, NavigationBar, StudyGroup, Submission
from judge.models.tests.util import create_problem, create_user
from judge.utils import classroom, study
from judge.utils.cards import add_cards


@override_settings(LANGUAGE_CODE='ru')
class ClassroomTests(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.teacher = create_user(username='teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save()
        self.student = create_user(username='stud')
        self.outsider = create_user(username='outsider')
        self.group = StudyGroup.objects.create(teacher=self.teacher.profile, title='9 Б', code='ABC234')
        self.problem = create_problem(code='hw1', is_public=True, name='Сумма')
        self.deck = Deck.objects.create(author=self.teacher.profile, title='Слова', key='hwdeck01')
        add_cards(self.deck, [('a', 'b'), ('c', 'd')])

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

    def join(self, user=None, code='ABC234'):
        return self.client_of(user or self.student).post(reverse('class_join_study'), {'code': code})

    def member(self, user=None):
        return GroupMember.objects.get_or_create(group=self.group, profile=(user or self.student).profile)[0]

    def homework(self, due=None, **items):
        homework = Homework.objects.create(group=self.group, title='ДЗ 1', due=due)
        HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.PROBLEM, problem=self.problem, order=0)
        HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.DECK, deck=self.deck, order=1, target=80)
        return homework

    def solve(self, points=1.0, when=None):
        submission = Submission.objects.create(
            user=self.student.profile, problem=self.problem, language=Language.get_python3(), status='D',
            result='AC' if points == 1 else 'WA', case_points=points, case_total=1, points=points)
        if when:
            Submission.objects.filter(id=submission.id).update(date=when)

    def cell(self, homework, user=None):
        pid = (user or self.student).profile.id
        return classroom.homework_cells(homework, [pid])[pid]

    def test_only_teachers_create_classes(self):
        self.assertEqual(self.client_of(self.student).get(reverse('class_new_study')).status_code, 404)
        response = self.client_of(self.teacher).post(reverse('class_new_study'), {'title': '10 А'})
        group = StudyGroup.objects.get(title='10 А')
        self.assertEqual(response.url, reverse('class_detail_study', args=(group.id,)))
        self.assertRegex(group.code, r'^[A-HJ-NP-Z2-9]{6}$')

    def test_join_by_code(self):
        self.assertEqual(self.join(code='abc-234').status_code, 302)
        self.join()
        self.assertEqual(GroupMember.objects.count(), 1)
        self.assertContains(self.join(self.outsider, 'WRONG1'), 'не найден')
        StudyGroup.objects.filter(id=self.group.id).update(joining_open=False)
        self.assertContains(self.join(self.outsider), 'набор в него закрыт')

    def test_guessing_codes_is_limited(self):
        client = self.client_of(self.outsider)
        for number in range(20):
            client.post(reverse('class_join_study'), {'code': 'NOPE%02d' % number})
        self.assertContains(client.post(reverse('class_join_study'), {'code': 'ABC234'}), 'Слишком много попыток')
        self.assertFalse(GroupMember.objects.exists())

    def test_removed_student_cannot_return(self):
        member = self.member()
        self.client_of(self.teacher).post(reverse('class_manage', args=(self.group.id,)),
                                          {'action': 'remove', 'member': member.id})
        self.assertContains(self.join(), 'исключил')
        self.assertEqual(self.client_of(self.student).get(
            reverse('class_detail_study', args=(self.group.id,))).status_code, 404)

    def test_who_sees_and_manages(self):
        self.member()
        homework = self.homework()
        pages = [('class_journal', (self.group.id,)), ('class_journal_xlsx', (self.group.id,)),
                 ('class_homework_new', (self.group.id,)), ('class_homework_edit', (self.group.id, homework.id))]
        for name, args in pages:
            for user in (self.student, self.outsider):
                self.assertEqual(self.client_of(user).get(reverse(name, args=args)).status_code, 404, name)
            self.assertEqual(self.client_of(self.teacher).get(reverse(name, args=args)).status_code, 200, name)
        for name in ('class_marks', 'class_homework_delete'):
            response = self.client_of(self.student).post(reverse(name, args=(self.group.id, homework.id)))
            self.assertEqual(response.status_code, 404, name)
        response = self.client_of(self.student).post(reverse('class_manage', args=(self.group.id,)),
                                                     {'action': 'newcode'})
        self.assertEqual(response.status_code, 404)
        detail = reverse('class_detail_study', args=(self.group.id,))
        self.assertEqual(self.client_of(self.outsider).get(detail).status_code, 404)
        self.assertNotContains(self.client_of(self.student).get(detail), 'ABC234')
        admin = create_user(username='root', is_superuser=True, is_staff=True)
        self.assertContains(self.client_of(admin).get(detail), 'ABC234')

    def test_teacher_status_taken_away_closes_the_cabinet(self):
        self.teacher.profile.is_teacher = False
        self.teacher.profile.save()
        url = reverse('class_journal', args=(self.group.id,))
        self.assertEqual(self.client_of(self.teacher).get(url).status_code, 404)

    def test_results_come_from_the_work_itself(self):
        self.member()
        homework = self.homework()
        self.assertIsNone(self.cell(homework).grade)
        self.solve(points=0.5)
        cell = self.cell(homework)
        self.assertEqual((cell.grade, cell.done, cell.complete), (25, 0, False))
        self.solve()
        DeckResult.objects.create(profile=self.student.profile, deck=self.deck, score=1, total=1)  # not a whole test
        self.assertEqual(self.cell(homework).done, 1)
        DeckResult.objects.create(profile=self.student.profile, deck=self.deck, score=2, total=2)
        cell = self.cell(homework)
        self.assertEqual((cell.grade, cell.done, cell.complete, cell.late), (100, 2, True, False))

    def test_card_tests_before_the_homework_do_not_count(self):
        self.member()
        old = DeckResult.objects.create(profile=self.student.profile, deck=self.deck, score=2, total=2)
        homework = self.homework()
        DeckResult.objects.filter(id=old.id).update(created=homework.created - datetime.timedelta(days=1))
        self.assertEqual(self.cell(homework).done, 0)

    def test_work_after_the_due_date_is_marked_late(self):
        self.member()
        homework = self.homework(due=timezone.now() - datetime.timedelta(days=1))
        self.solve(when=timezone.now() - datetime.timedelta(days=2))
        self.assertFalse(self.cell(homework).late)
        DeckResult.objects.create(profile=self.student.profile, deck=self.deck, score=2, total=2)
        self.assertTrue(self.cell(homework).late)

    def test_a_task_whose_deck_is_gone_does_not_count(self):
        self.member()
        homework = self.homework()
        HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.DECK, deck=None, target=70, order=9)
        self.solve()
        cell = self.cell(homework)
        self.assertEqual((cell.grade, cell.count), (50, 2))
        page = self.client_of(self.student).get(reverse('class_homework', args=(self.group.id, homework.id)))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Задание больше не доступно')

    def test_manual_mark_wins_and_can_be_cleared(self):
        self.member()
        homework = self.homework()
        self.solve()
        url = reverse('class_marks', args=(self.group.id, homework.id))
        pid = self.student.profile.id
        client = self.client_of(self.teacher)
        client.post(url, {'grade_%d' % pid: '95', 'comment_%d' % pid: 'Молодец',
                          'grade_%d' % self.outsider.profile.id: '1'})
        cell = self.cell(homework)
        self.assertEqual((cell.grade, cell.manual), (95, True))
        self.assertEqual(HomeworkMark.objects.count(), 1)
        page = self.client_of(self.student).get(reverse('class_homework', args=(self.group.id, homework.id)))
        self.assertContains(page, 'Молодец')
        client.post(url, {'grade_%d' % pid: '', 'comment_%d' % pid: ''})
        self.assertEqual(self.cell(homework).grade, 50)

    def test_homework_form_adds_tasks_and_reports_unknown_ones(self):
        create_problem(code='secret', is_public=False)
        client = self.client_of(self.teacher)
        url = reverse('class_homework_new', args=(self.group.id,))
        response = client.post(url, {'title': 'ДЗ', 'due': '2026-12-01T18:00', 'problems': 'hw1 secret',
                                     'decks': 'https://olymp.oshsu.kg/cards/hwdeck01/', 'ort': ['math'],
                                     'target_deck': '60'})
        self.assertContains(client.get(response.url), 'secret')
        homework = Homework.objects.get()
        self.assertEqual(list(homework.items.values_list('kind', 'target')),
                         [('problem', 100), ('deck', 60)])
        self.assertEqual(timezone.localtime(homework.due, study.STUDY_TZ).hour, 18)

    def test_deleted_homework_is_kept_in_the_database(self):
        homework = self.homework()
        self.client_of(self.teacher).post(reverse('class_homework_delete', args=(self.group.id, homework.id)))
        self.assertTrue(Homework.objects.filter(id=homework.id, is_deleted=True).exists())
        self.assertEqual(self.client_of(self.teacher).get(
            reverse('class_homework', args=(self.group.id, homework.id))).status_code, 404)

    def test_excel_journal_never_runs_formulas(self):
        self.member()
        self.student.first_name = '=HYPERLINK("http://example.com")'
        self.student.save()
        homework = self.homework()
        Homework.objects.filter(id=homework.id).update(title='=1+1')
        self.solve()
        response = self.client_of(self.teacher).get(reverse('class_journal_xlsx', args=(self.group.id,)))
        sheet = load_workbook(BytesIO(response.content)).active
        values = [cell for row in sheet.iter_rows(values_only=True) for cell in row]
        self.assertFalse([v for v in values if isinstance(v, str) and v.startswith('=')])
        self.assertIn(50, values)

    def test_section_switch_and_menu(self):
        self.assertTrue(NavigationBar.objects.filter(key='classes', parent__key='learn').exists())
        MiscConfig.objects.create(key='groups_disabled', value='Пауза')
        cache.clear()
        response = self.client_of(self.student).get(reverse('class_list_study'))
        self.assertContains(response, 'Пауза', status_code=403)
