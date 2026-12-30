import importlib
from datetime import timedelta

from django.apps import apps
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import Contest, ContestParticipation, ContestTag
from judge.models.tests.util import create_contest, create_user
from judge.utils import olympiads

migration = importlib.import_module('judge.migrations.0259_studexpo_open')


class PastOlympiadsTest(TestCase):
    def setUp(self):
        now = timezone.now()
        ContestTag.objects.get_or_create(name=olympiads.TRAINING_TAG, defaults={'color': '#1d8a5c'})
        ContestTag.objects.get_or_create(name=olympiads.MONTHLY_TAG, defaults={'color': '#d9822b'})
        self.expo = create_contest(key='studexpo2026', name='Олимпиада по программированию StudExpo 2026',
                                   start_time=now - timedelta(days=50), end_time=now - timedelta(days=50, hours=-2),
                                   is_visible=True, is_private=True)
        self.expo.private_contestants.set([create_user(username='studexpo2026001').profile])
        create_contest(key='pastmonthly', name='Ежемесячная', start_time=now - timedelta(days=5),
                       end_time=now - timedelta(days=5, hours=-3), is_visible=True, tags=(olympiads.MONTHLY_TAG,))
        create_contest(key='oldtrain', name='Старая тренировка', start_time=now - timedelta(days=9),
                       end_time=now - timedelta(days=8), is_visible=True, tags=(olympiads.TRAINING_TAG,))
        self.user = create_user(username='pastviewer')

    def past_keys(self):
        return [item['contest'].key for item in self.client.get(reverse('olympiads')).context['past']]

    def test_private_contest_is_hidden_until_the_migration(self):
        self.client.force_login(self.user)
        self.assertEqual(self.past_keys(), ['pastmonthly'])

        migration.open_contest(apps, None)

        self.expo.refresh_from_db()
        self.assertFalse(self.expo.is_private)
        self.assertEqual(self.expo.private_contestants.count(), 1)
        self.assertEqual(self.past_keys(), ['pastmonthly', 'studexpo2026'])
        self.client.logout()
        self.assertEqual(self.past_keys(), ['pastmonthly', 'studexpo2026'])

    def test_anyone_takes_it_virtually_after_the_migration(self):
        migration.open_contest(apps, None)
        self.client.force_login(self.user)
        page = self.client.get(reverse('contest_view', args=('studexpo2026',)))
        self.assertContains(page, 'Virtual join')
        self.client.post(reverse('contest_join', args=('studexpo2026',)))
        participation = ContestParticipation.objects.get(contest=self.expo, user=self.user.profile)
        self.assertEqual(participation.virtual, 1)

    def test_list_links_the_contest_page_and_wraps_on_phones(self):
        migration.open_contest(apps, None)
        html = self.client.get(reverse('olympiads')).content.decode()
        past = html[html.index('ol-past'):]
        self.assertIn('href="%s"' % reverse('contest_view', args=('studexpo2026',)), past)
        self.assertNotIn('oldtrain', past)
        with open('resources/olympiads/olympiads.css', encoding='utf-8') as f:
            css = f.read()
        self.assertIn('.st ul.ol-past > li { flex-wrap: wrap;', css)
        self.assertIn('.st ul.ol-past > li > a { flex-basis: 100%; }', css)

    def test_migration_does_nothing_without_the_contest(self):
        Contest.objects.filter(key='studexpo2026').delete()
        migration.open_contest(apps, None)
        self.assertFalse(Contest.objects.filter(key='studexpo2026').exists())
