"""Problems found by the review of the study sections."""
import datetime

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Deck, DeckResult, GroupMember, Homework, HomeworkItem, Language, StudyGroup
from judge.models.tests.util import create_problem, create_user
from judge.utils import achievements, classroom
from judge.utils.cards import add_cards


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

    def done_deck_item(self, homework):
        deck = Deck.objects.create(author=self.teacher.profile, title='Слова', key='auditdk%d' % homework.id)
        add_cards(deck, [('a', 'b'), ('c', 'd')])
        HomeworkItem.objects.create(homework=homework, kind=HomeworkItem.DECK, deck=deck, target=50)
        DeckResult.objects.create(profile=self.student.profile, deck=deck, score=2, total=2)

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
        self.done_deck_item(done)
        late = Homework.objects.create(group=self.group, title='Пропущено', due=now - datetime.timedelta(days=1))
        HomeworkItem.objects.create(homework=late, kind=HomeworkItem.PROBLEM, problem=self.problem)
        before = Homework.objects.create(group=self.group, title='До вступления',
                                         due=now - datetime.timedelta(days=30))
        HomeworkItem.objects.create(homework=before, kind=HomeworkItem.PROBLEM, problem=self.problem)
        self.assertEqual(classroom.journal(self.group)[1][0]['average'], 50)

    def test_a_task_whose_problem_was_deleted_does_not_count(self):
        homework = Homework.objects.create(group=self.group, title='ДЗ')
        self.done_deck_item(homework)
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
        self.assertEqual(Client().get('/cards/?q=%00').status_code, 400)
        deck = Deck.objects.create(author=self.student.profile, title='x', key='nul00001')
        add_cards(deck, [('a', 'b')])
        response = self.client_of(self.student).post(reverse('deck_edit', args=(deck.key,)), {'title': 'a\x00b'})
        self.assertEqual(response.status_code, 400)

    def test_huge_card_number_is_refused(self):
        deck = Deck.objects.create(author=self.student.profile, title='x', key='big00001')
        response = self.client_of(self.student).post(
            reverse('deck_review', args=(deck.key,)), '{"card": 1e999, "known": true}',
            content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_excel_text_loses_control_characters(self):
        self.assertEqual(classroom.safe_cell('a\x01b'), 'ab')
        self.assertEqual(classroom.safe_cell('\x01=1+1'), "'=1+1")

    def test_cards_stop_giving_experience_after_the_cap(self):
        self.assertEqual(achievements.experience({'cards': 5000}, []), 500)
        self.assertEqual(achievements.experience({'cards': 20, 'solved': 2}, []), 40)
