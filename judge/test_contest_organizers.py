"""Co-organizers: an administrator or an author adds teachers to the jury of an olympiad."""
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import Notification
from judge.models.tests.util import create_contest, create_user


class ContestOrganizersTest(TestCase):
    def setUp(self):
        now = timezone.now()
        self.root = create_user(username='co_root', is_superuser=True, is_staff=True)
        self.author = create_user(username='co_author')
        self.author.user_permissions.add(Permission.objects.get(codename='edit_own_contest'))
        self.teacher = create_user(username='co_teacher')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save()
        self.student = create_user(username='co_student')
        self.contest = create_contest(key='cox', name='Весенний тур', start_time=now - timezone.timedelta(hours=1),
                                      end_time=now + timezone.timedelta(hours=1), is_visible=True,
                                      authors=('co_author',))

    def add(self, username):
        return self.client.post(reverse('contest_organizer_add', args=('cox',)), {'username': username})

    def fresh(self):
        self.contest.refresh_from_db()
        for name in ('editor_ids', 'author_ids'):
            self.contest.__dict__.pop(name, None)
        return self.contest

    def test_admin_adds_a_teacher_who_becomes_jury(self):
        self.assertFalse(self.contest.is_editable_by(self.teacher))
        self.client.force_login(self.root)
        self.assertEqual(self.add('co_teacher').status_code, 302)
        self.assertTrue(self.contest.curators.filter(id=self.teacher.profile.id).exists())
        self.assertTrue(self.fresh().is_editable_by(self.teacher))
        note = Notification.objects.get(recipient=self.teacher.profile)
        self.assertEqual(note.kind, Notification.CO_ORGANIZER)
        self.assertEqual(note.data['contest'], 'Весенний тур')

    def test_teacher_organizer_sees_jury_pages_but_not_admin_edit(self):
        self.contest.curators.add(self.teacher.profile)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('contest_violations', args=('cox',))).status_code, 200)
        page = self.client.get(reverse('contest_organizers', args=('cox',)))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, reverse('admin:judge_contest_change', args=(self.contest.id,)))
        # A co-organizer does not add other organizers.
        self.assertNotContains(page, reverse('contest_organizer_add', args=('cox',)))
        self.assertEqual(self.add('co_student').status_code, 404)

    def test_only_teachers_can_be_added(self):
        self.client.force_login(self.root)
        self.add('co_student')
        self.assertFalse(self.contest.curators.exists())
        self.assertFalse(Notification.objects.exists())

    def test_author_manages_own_olympiad(self):
        self.client.force_login(self.author)
        page = self.client.get(reverse('contest_organizers', args=('cox',)))
        self.assertContains(page, 'co_teacher')
        self.add('co_teacher')
        self.assertTrue(self.contest.curators.filter(id=self.teacher.profile.id).exists())
        self.client.post(reverse('contest_organizer_remove', args=('cox',)), {'profile': self.teacher.profile.id})
        self.assertFalse(self.contest.curators.exists())
        self.assertFalse(self.fresh().is_editable_by(self.teacher))

    def test_strangers_get_nothing(self):
        for user in (self.student, self.teacher):
            self.client.force_login(user)
            # The contest pages answer a stranger with their usual "no such contest" message.
            self.assertNotContains(self.client.get(reverse('contest_organizers', args=('cox',))), 'organizers-note')
            self.assertEqual(self.add('co_teacher').status_code, 404)
        self.assertFalse(self.contest.curators.exists())

    def test_a_curator_who_is_not_a_teacher_gets_no_new_rights(self):
        self.contest.curators.add(self.student.profile)
        self.assertFalse(self.fresh().is_editable_by(self.student))

    def test_adding_twice_does_not_notify_twice(self):
        self.client.force_login(self.root)
        self.add('co_teacher')
        self.add('co_teacher')
        self.assertEqual(Notification.objects.filter(recipient=self.teacher.profile).count(), 1)

    def test_admin_still_sees_the_edit_tab(self):
        self.client.force_login(self.root)
        page = self.client.get(reverse('contest_organizers', args=('cox',)))
        self.assertContains(page, reverse('admin:judge_contest_change', args=(self.contest.id,)))
        self.assertContains(page, reverse('contest_organizer_add', args=('cox',)))

    def test_teacher_organizer_is_not_watched_as_a_participant(self):
        self.contest.curators.add(self.teacher.profile)
        self.assertFalse(self.fresh().asks_integrity_rules(self.teacher))
