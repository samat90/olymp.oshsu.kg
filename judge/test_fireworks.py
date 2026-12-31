"""Fireworks at midnight of January 1, Osh time: when pages carry the script and what it is told."""
import datetime
from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_user
from judge.utils import fireworks
from judge.utils.new_year import OSH

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
UTC = datetime.timezone.utc


def osh(*args):
    return datetime.datetime(*args, tzinfo=OSH)


def at(moment):
    return mock.patch.object(fireworks.timezone, 'now', return_value=moment.astimezone(UTC))


def ms(moment):
    return int(moment.timestamp() * 1000)


class PlanTest(TestCase):
    def test_midnight_in_osh_time(self):
        self.assertEqual(fireworks.midnight(osh(2026, 12, 31, 20, 0)), osh(2027, 1, 1))
        self.assertEqual(fireworks.midnight(osh(2027, 1, 1, 0, 3)), osh(2027, 1, 1))
        # 18:00 UTC on December 31 is already midnight in Osh.
        self.assertEqual(ms(fireworks.midnight(datetime.datetime(2026, 12, 31, 18, 0, tzinfo=UTC))),
                         ms(datetime.datetime(2026, 12, 31, 18, 0, tzinfo=UTC)))

    def test_only_around_the_new_year(self):
        self.assertIsNone(fireworks.plan(osh(2026, 12, 30, 23, 59)))
        self.assertIsNotNone(fireworks.plan(osh(2026, 12, 31, 0, 0)))
        self.assertIsNotNone(fireworks.plan(osh(2027, 1, 1, 0, 4, 59)))
        self.assertIsNone(fireworks.plan(osh(2027, 1, 1, 0, 5)))
        self.assertIsNone(fireworks.plan(osh(2027, 1, 1, 12, 0)))
        for month in range(1, 13):
            self.assertIsNone(fireworks.plan(osh(2027, month, 15, 0, 0)), month)

    def test_every_year(self):
        plan = fireworks.plan(osh(2027, 12, 31, 23, 50))
        self.assertEqual(plan['at'], ms(osh(2028, 1, 1)))

    def test_what_the_page_is_told(self):
        now = osh(2026, 12, 31, 21, 30)
        self.assertEqual(fireworks.plan(now), {'at': ms(osh(2027, 1, 1)), 'now': ms(now), 'length': 300})


@override_settings(CACHES=LOCMEM)
class PagesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = create_user(username='fw_owner', is_superuser=True, is_staff=True)
        cls.learner = create_user(username='fw_learner')

    def setUp(self):
        cache.clear()

    def test_new_years_eve_pages_carry_the_script(self):
        for name in ('home', 'problem_list', 'typing'):
            with at(osh(2026, 12, 31, 22, 0)):
                content = self.client.get(reverse(name)).content.decode()
            self.assertIn('fireworks/fireworks.js', content, name)
            self.assertIn('data-at="%d"' % ms(osh(2027, 1, 1)), content, name)
            self.assertIn('data-length="300"', content, name)

    def test_other_days_nothing(self):
        for moment in (osh(2026, 12, 20, 12, 0), osh(2027, 1, 1, 0, 6), osh(2027, 1, 3, 12, 0)):
            with at(moment):
                content = self.client.get(reverse('home')).content.decode()
            self.assertNotIn('fireworks', content, moment)

    def test_try_only_for_the_owner(self):
        request = RequestFactory().get('/', {'fireworks': ''})
        request.user = self.learner
        with at(osh(2026, 12, 20, 12, 0)):
            self.assertIsNone(fireworks.context(request)['FIREWORKS'])
        request.user = self.owner
        with at(osh(2026, 12, 20, 12, 0)):
            plan = fireworks.context(request)['FIREWORKS']
        self.assertEqual(plan['at'] - plan['now'], 1500)
        self.assertEqual(plan['length'], fireworks.TRY_LENGTH)

        self.client.force_login(self.learner)
        with at(osh(2026, 12, 20, 12, 0)):
            content = self.client.get(reverse('home') + '?fireworks').content.decode()
        self.assertNotIn('fireworks/fireworks.js', content)
