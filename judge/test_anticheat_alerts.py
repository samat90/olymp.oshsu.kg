"""A recorded leave or paste reaches the jury under the bell, and the participant is told it was recorded."""
import json

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestCheatEvent, Notification
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_problem, create_user
from judge.utils import notifications


class AnticheatAlertTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        now = timezone.now()
        self.author = create_user(username='al_author').profile
        self.curator = create_user(username='al_curator').profile
        self.bystander = create_user(username='al_other').profile
        self.root = create_user(username='al_root', is_superuser=True, is_staff=True).profile
        self.editor = create_user(username='al_editor', is_staff=True).profile
        self.editor.user.user_permissions.add(Permission.objects.get(codename='edit_all_contest'))
        self.contest = create_contest(key='alx', name='Зимний тур', start_time=now - timezone.timedelta(hours=1),
                                      end_time=now + timezone.timedelta(hours=1), is_visible=True,
                                      authors=('al_author',), curators=('al_curator',))
        create_contest_problem(contest=self.contest, problem=create_problem(code='alp'))
        self.user = create_user(username='al_user')
        self.participation = create_contest_participation(contest=self.contest, user=self.user.profile)
        profile = self.user.profile
        profile.current_contest = self.participation
        profile.save()
        self.client.force_login(self.user)

    def report(self, kind='hidden', detail='отсутствовал 45 с'):
        return self.client.post(reverse('contest_anticheat_report', args=('alx',)),
                                json.dumps({'kind': kind, 'detail': detail}),
                                content_type='application/json').json()

    def alerts(self):
        return Notification.objects.filter(kind=Notification.VIOLATION)

    def test_leave_reaches_authors_curators_and_admins(self):
        data = self.report()
        self.assertTrue(data['recorded'])
        recipients = set(self.alerts().values_list('recipient_id', flat=True))
        self.assertEqual(recipients, {self.author.id, self.curator.id, self.root.id, self.editor.id})
        row = self.alerts().get(recipient=self.author)
        self.assertEqual(row.data['user'], 'al_user')
        self.assertEqual(row.data['what'], 'leave')
        self.assertEqual(row.url, reverse('contest_violations', args=('alx',)))

    def test_participant_and_others_get_nothing(self):
        self.report()
        self.assertFalse(self.alerts().filter(recipient__in=[self.user.profile, self.bystander]).exists())

    def test_repeats_are_counted_in_one_alert(self):
        self.report()
        ContestCheatEvent.objects.update(time=timezone.now() - timezone.timedelta(minutes=1))
        self.report()
        rows = self.alerts().filter(recipient=self.author)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().data['count'], 2)

    def test_paste_is_a_separate_alert(self):
        self.report()
        self.report('paste', 'вставлено 120 символов')
        rows = self.alerts().filter(recipient=self.author)
        self.assertEqual(sorted(r.data['what'] for r in rows), ['leave', 'paste'])

    def test_alert_text_names_the_participant(self):
        since = timezone.now().timestamp() - 60
        self.report('paste', 'вставлено 120 символов')
        self.client.force_login(self.author.user)
        item = self.client.get(reverse('notification_poll'), {'since': since}).json()['items'][0]
        self.assertIn('al_user', item['title'])
        self.assertIn('Зимний тур', item['text'])
        self.assertIn('вставлено 120 символов', item['text'])

    def test_jury_poll_shows_the_alert(self):
        since = timezone.now().timestamp() - 60
        self.report()
        self.client.force_login(self.author.user)
        data = self.client.get(reverse('notification_poll'), {'since': since}).json()
        self.assertEqual(data['unread'], 1)
        self.assertEqual(data['items'][0]['kind'], 'violation')
        self.assertEqual(data['interval'], notifications.POLL_SECONDS_JURY)

    def test_not_tracked_means_no_alert(self):
        self.contest.anticheat_enabled = False
        self.contest.save()
        data = self.report()
        self.assertFalse(data['tracking'])
        self.assertFalse(self.alerts().exists())

    def test_participant_page_has_the_notice_texts(self):
        with self.settings(LANGUAGE_CODE='ru'):
            page = self.client.get(reverse('contest_view', args=('alx',)), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertContains(page, 'recordedLeave')
        self.assertContains(page, 'juryNote')
