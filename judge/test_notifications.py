"""Notifications: sending, grouping, the bell in the header, the poll, the page, and teacher requests."""
import time
from datetime import timedelta

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Notification, Profile, TeacherRequest
from judge.models.tests.util import create_contest, create_user
from judge.utils import notifications as logic, teacher_request as teacher_logic

FORM = {'last_name': 'Асанова', 'first_name': 'Айгуль', 'middle_name': '', 'phone': '+996 555 000 111',
        'workplace': 'Школа № 5', 'position': 'Учитель информатики', 'comment': ''}


def client_of(user):
    client = Client()
    client.force_login(user)
    return client


class NotifyTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='nt_user')
        self.profile = self.user.profile

    def test_notify_and_count(self):
        self.assertEqual(logic.state(self.profile)['unread'], 0)
        logic.notify([self.profile], Notification.CO_ORGANIZER, {'contest': 'Тур', 'by': 'boss'}, url='/contest/x')
        # The cached count is dropped when something arrives.
        self.assertEqual(logic.state(self.profile)['unread'], 1)
        logic.mark_read(self.profile)
        self.assertEqual(logic.state(self.profile)['unread'], 0)

    def test_group_updates_one_row(self):
        for i in range(3):
            logic.notify([self.profile.id], Notification.VIOLATION, {'user': 'kid', 'detail': str(i)},
                         url='/v', group='violation:1')
        rows = Notification.objects.filter(recipient=self.profile)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().data['count'], 3)
        self.assertEqual(rows.get().data['detail'], '2')
        self.assertIn('3', logic.describe(rows.get())['text'])
        # Once read, the next event is new again.
        logic.mark_read(self.profile)
        logic.notify([self.profile.id], Notification.VIOLATION, {'user': 'kid'}, url='/v', group='violation:1')
        self.assertEqual(rows.count(), 2)

    def test_old_group_starts_a_new_row(self):
        logic.notify([self.profile], Notification.VIOLATION, {}, group='g')
        Notification.objects.update(created=timezone.now() - timedelta(hours=1))
        logic.notify([self.profile], Notification.VIOLATION, {}, group='g')
        self.assertEqual(Notification.objects.count(), 2)

    def test_every_kind_has_a_text(self):
        for kind, _label in Notification.KINDS:
            row = Notification(recipient=self.profile, kind=kind, data={})
            info = logic.describe(row)
            self.assertTrue(info['title'])

    def test_admins_with(self):
        boss = create_user(username='nt_boss', is_superuser=True)
        clerk = create_user(username='nt_clerk')
        clerk.user_permissions.add(Permission.objects.get(codename='change_teacherrequest'))
        create_user(username='nt_gone', is_superuser=True, is_active=False)
        ids = set(logic.admins_with('judge.change_teacherrequest').values_list('id', flat=True))
        self.assertEqual(ids, {boss.profile.id, clerk.profile.id})


class PagesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='nt_page')
        self.client = client_of(self.user)

    def test_bell_in_the_header(self):
        response = self.client.get(reverse('notification_list'))
        self.assertContains(response, 'data-badge="notices" hidden')
        logic.notify([self.user.profile], Notification.CO_ORGANIZER, {'contest': 'Тур'}, url='/contests/')
        response = self.client.get(reverse('home'))
        self.assertContains(response, 'data-badge="notices">1</b>')
        self.assertContains(response, 'window.OLYMP_NOTICES')

    def test_counts_show_only_when_unread(self):
        html = self.client.get(reverse('home')).content.decode()
        # Nothing new: the icons stand alone, every count is hidden, and the phone menu has no count of its own.
        self.assertEqual(html.count('data-badge="notices" hidden'), 2)
        self.assertEqual(html.count('data-badge="messages" hidden'), 2)
        self.assertNotIn('data-badge="total"', html)
        # A count is never a plain span in the header: the header's rule for spans would turn it into a block.
        self.assertNotIn('<span class="nav-badge"', html)

    def test_big_count_is_short(self):
        for i in range(12):
            logic.notify([self.user.profile], Notification.CO_ORGANIZER, {'contest': 'Тур %d' % i},
                         url='/contests/', group='g%d' % i)
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn('data-badge="notices">9+</b>', html)
        self.assertIn('class="nav-menu-count" data-badge="notices">9+</b>', html)

    def test_empty_page_card(self):
        response = self.client.get(reverse('notification_list'))
        self.assertContains(response, 'class="nt-empty"')
        self.assertContains(response, 'fa-bell-o')

    def test_header_styles(self):
        import os
        from django.conf import settings
        css = open(os.path.join(settings.BASE_DIR, 'resources', 'notifications', 'notifications.css'),
                   encoding='utf-8').read()
        # A hidden count stays hidden whatever else styles it, and the icons sit in one row with the avatar.
        self.assertIn('.nav-badge[hidden], .nav-menu-count[hidden] { display: none !important; }', css)
        row = '#user-links > ul { display: flex; align-items: center; height: 100%; white-space: nowrap; }'
        self.assertIn(row, css)

    def test_anonymous_has_no_bell(self):
        response = Client().get(reverse('home'))
        self.assertNotContains(response, 'window.OLYMP_NOTICES')
        self.assertEqual(Client().get(reverse('notification_poll')).json()['unread'], 0)

    def test_page_shows_and_marks_read(self):
        logic.notify([self.user.profile], Notification.CO_ORGANIZER, {'contest': 'Зимний тур'}, url='/contests/')
        response = self.client.get(reverse('notification_list'))
        self.assertContains(response, 'Зимний тур')
        self.assertContains(response, 'nt-item nt-new')
        self.assertFalse(Notification.objects.filter(is_read=False).exists())
        self.assertEqual(logic.state(self.user.profile)['unread'], 0)

    def test_open_marks_read_and_goes_to_the_link(self):
        logic.notify([self.user.profile], Notification.CO_ORGANIZER, {}, url='/contests/')
        row = Notification.objects.get()
        response = self.client.get(reverse('notification_open', args=[row.id]))
        self.assertRedirects(response, '/contests/', fetch_redirect_response=False)
        row.refresh_from_db()
        self.assertTrue(row.is_read)

    def test_open_refuses_other_peoples_and_outside_links(self):
        other = create_user(username='nt_other')
        logic.notify([other.profile], Notification.CO_ORGANIZER, {}, url='/contests/')
        row = Notification.objects.get()
        self.assertEqual(self.client.get(reverse('notification_open', args=[row.id])).status_code, 404)
        bad = Notification.objects.create(recipient=self.user.profile, kind=Notification.CO_ORGANIZER,
                                          url='//evil.example/')
        self.assertEqual(self.client.get(reverse('notification_open', args=[bad.id])).status_code, 404)

    def test_read_all(self):
        logic.notify([self.user.profile], Notification.CO_ORGANIZER, {})
        self.client.post(reverse('notification_read_all'))
        self.assertFalse(Notification.objects.filter(is_read=False).exists())

    def test_poll_returns_new_items_only(self):
        since = time.time() - 1
        poll = self.client.get(reverse('notification_poll'), {'since': since}).json()
        self.assertEqual(poll['items'], [])
        self.assertEqual(poll['interval'], logic.POLL_SECONDS)
        logic.notify([self.user.profile], Notification.CO_ORGANIZER, {'contest': 'Тур'}, url='/contests/')
        poll = self.client.get(reverse('notification_poll'), {'since': since}).json()
        self.assertEqual(poll['unread'], 1)
        self.assertEqual(len(poll['items']), 1)
        self.assertIn('Тур', poll['items'][0]['text'])
        self.assertTrue(poll['items'][0]['url'].startswith('/notifications/'))
        again = self.client.get(reverse('notification_poll'), {'since': poll['now']}).json()
        self.assertEqual(again['items'], [])
        self.assertEqual(again['unread'], 1)

    def test_poll_is_fast_for_the_jury_of_a_running_olympiad(self):
        now = timezone.now()
        create_contest(key='ntjury', start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1),
                       anticheat_enabled=True, authors=('nt_page',))
        poll = self.client.get(reverse('notification_poll')).json()
        self.assertEqual(poll['interval'], logic.POLL_SECONDS_JURY)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class TeacherRequestNoticeTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='nt_applicant')
        self.admin = create_user(username='nt_admin', is_superuser=True, is_staff=True)
        self.plain = create_user(username='nt_plain')

    def test_new_request_reaches_the_administrators(self):
        with self.captureOnCommitCallbacks(execute=True):
            client_of(self.user).post(reverse('teacher_request'), FORM)
        row = TeacherRequest.objects.get()
        notice = Notification.objects.get(kind=Notification.TEACHER_REQUEST)
        self.assertEqual(notice.recipient, self.admin.profile)
        self.assertEqual(notice.url, reverse('admin:judge_teacherrequest_change', args=[row.id]))
        self.assertFalse(Notification.objects.filter(recipient=self.plain.profile).exists())
        # The administrator follows it to the page where the request is approved.
        response = client_of(self.admin).get(reverse('notification_open', args=[notice.id]))
        self.assertRedirects(response, notice.url, fetch_redirect_response=False)
        self.assertEqual(client_of(self.admin).get(notice.url).status_code, 200)

    def test_decision_reaches_the_applicant(self):
        row = TeacherRequest.objects.create(user=self.user.profile, last_name='А', first_name='Б', phone='1',
                                            workplace='Ш', position='У')
        teacher_logic.approve(row, self.admin.profile, ['problems'])
        notice = Notification.objects.get(recipient=self.user.profile)
        self.assertEqual(notice.kind, Notification.TEACHER_DECISION)
        self.assertEqual(notice.data['status'], 'approved')
        self.assertTrue(Profile.objects.get(id=self.user.profile.id).is_teacher)
