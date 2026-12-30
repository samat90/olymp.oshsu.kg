"""Notifications of «Проекты»: who gets them, their texts, grouping, the once-a-day rule and the bell."""
from datetime import date, timedelta

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import HostedBuild, HostedProject, Notification
from judge.models.tests.util import create_user
from judge.utils import notifications
from judge.utils.hosting import notices
from judge.utils.hosting.config import forget, get_config


@override_settings(LANGUAGE_CODE='ru')
class NoticesTest(TestCase):
    def setUp(self):
        cache.clear()
        forget()
        self.user = create_user(username='hn_owner')
        self.project = HostedProject.objects.create(owner=self.user.profile, name='Магазин', slug='hn-shop')

    def rows(self):
        return Notification.objects.filter(recipient=self.user.profile, kind=Notification.HOSTING).order_by('id')

    def text(self, row=None):
        return notifications.describe(row or self.rows().last())

    def test_build_failed_and_fixed(self):
        build = HostedBuild.objects.create(project=self.project, number=3, status=HostedBuild.FAILED, error='npm')
        notices.build_failed(build)
        row = self.rows().get()
        self.assertEqual(row.url, reverse('hosting_view', args=[self.project.pk]))
        self.assertEqual(row.data['event'], 'build_failed')
        info = self.text(row)
        self.assertEqual(info['title'], 'Сборка не удалась')
        self.assertEqual(info['text'], 'Проект «Магазин»: сборка №3 с ошибкой.')
        self.assertEqual(info['icon'], 'fa-server')
        # Failures one after another update the same notification.
        notices.build_failed(HostedBuild.objects.create(project=self.project, number=4, status=HostedBuild.FAILED))
        self.assertEqual(self.rows().count(), 1)
        self.assertIn('Повторов: 2', self.text()['text'])
        self.assertIn('№4', self.text()['text'])
        notices.build_fixed(HostedBuild.objects.create(project=self.project, number=5, status=HostedBuild.SUCCESS))
        self.assertEqual(self.text()['text'], 'Проект «Магазин» снова работает: сборка №5.')

    def test_blocked(self):
        notices.blocked(self.project, 'майнинг')
        self.assertEqual(self.text()['title'], 'Проект заблокирован')
        self.assertEqual(self.text()['text'], 'Проект «Магазин» остановлен: майнинг')
        notices.blocked(self.project, '')
        self.assertEqual(self.text()['text'], 'Проект «Магазин» остановлен.')

    def test_slept_by_limit_once_a_day(self):
        self.assertTrue(notices.slept_by_limit(self.project))
        self.assertFalse(notices.slept_by_limit(self.project))
        notifications.mark_read(self.user.profile)
        self.assertFalse(notices.slept_by_limit(self.project))
        self.assertEqual(self.rows().count(), 1)
        self.assertIn('усыплён', self.text()['text'])
        self.rows().update(created=timezone.now() - timedelta(days=1, minutes=1))
        self.assertTrue(notices.slept_by_limit(self.project))
        self.assertEqual(self.rows().count(), 2)
        other = HostedProject.objects.create(owner=self.user.profile, name='Блог', slug='hn-blog')
        self.assertTrue(notices.slept_by_limit(other))

    def test_expiring_once_per_end_date(self):
        self.assertFalse(notices.expiring(self.project))
        self.project.expires = date(2027, 1, 31)
        self.assertTrue(notices.expiring(self.project))
        self.assertFalse(notices.expiring(self.project))
        self.assertEqual(self.text()['text'], 'Проект «Магазин» работает до 31.01.2027.')
        self.project.expires = date(2027, 6, 30)
        self.assertTrue(notices.expiring(self.project))

    def test_archived(self):
        config = get_config()
        config.archive_days = 10
        config.save()
        forget()
        notices.archived(self.project)
        removed = (timezone.localdate() + timedelta(days=10)).strftime('%d.%m.%Y')
        self.assertEqual(self.text()['text'], 'Проект «Магазин» в архиве. Удаление %s.' % removed)
        self.assertEqual(self.text()['title'], 'Проект в архиве')

    def test_unknown_or_empty_data(self):
        row = Notification(recipient=self.user.profile, kind=Notification.HOSTING, data={})
        self.assertEqual(notifications.describe(row)['title'], 'Проекты')
        row.data = {'event': 'expiring', 'project': 'X', 'date': 'bad'}
        self.assertEqual(notifications.describe(row)['text'], 'Проект «X» работает до .')

    def test_bell_shows_the_text(self):
        since = (timezone.now() - timedelta(seconds=5)).timestamp()
        notices.blocked(self.project, 'спам')
        client = Client()
        client.force_login(self.user)
        poll = client.get(reverse('notification_poll'), {'since': since}).json()
        self.assertEqual(poll['unread'], 1)
        item = poll['items'][0]
        self.assertEqual(item['kind'], 'hosting')
        self.assertEqual(item['title'], 'Проект заблокирован')
        self.assertEqual(item['text'], 'Проект «Магазин» остановлен: спам')
        page = client.get(reverse('notification_list'))
        self.assertContains(page, 'Проект «Магазин» остановлен: спам')
        opened = client.get(item['url'])
        self.assertEqual(opened['Location'], reverse('hosting_view', args=[self.project.pk]))

    def test_nobody_else_gets_it(self):
        stranger = create_user(username='hn_stranger')
        notices.blocked(self.project, 'x')
        self.assertFalse(Notification.objects.filter(recipient=stranger.profile).exists())
