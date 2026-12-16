"""New Year decorations: the setting on the administrator's page, the dates (Osh time), the quiet pages and what
the pages carry."""
import datetime
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models import SiteTheme
from judge.models.tests.util import create_user
from judge.utils import new_year

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

UTC = datetime.timezone.utc


def osh(*args):
    return datetime.datetime(*args, tzinfo=new_year.OSH)


def at(moment):
    return mock.patch.object(new_year.timezone, 'now', return_value=moment.astimezone(UTC))


@override_settings(CACHES=LOCMEM)
class SeasonTest(TestCase):
    def setUp(self):
        cache.clear()

    def test_first_and_last_day_in_osh_time(self):
        self.assertFalse(new_year.in_season(osh(2026, 12, 14, 23, 59)))
        self.assertTrue(new_year.in_season(osh(2026, 12, 15, 0, 0)))
        self.assertTrue(new_year.in_season(osh(2026, 12, 31, 23, 59)))
        self.assertTrue(new_year.in_season(osh(2027, 1, 1, 0, 0)))
        self.assertTrue(new_year.in_season(osh(2027, 1, 10, 23, 59)))
        self.assertFalse(new_year.in_season(osh(2027, 1, 11, 0, 0)))

    def test_server_clock_in_utc(self):
        # January 10, 19:00 UTC is already January 11 in Osh.
        self.assertFalse(new_year.in_season(datetime.datetime(2027, 1, 10, 19, 0, tzinfo=UTC)))
        self.assertTrue(new_year.in_season(datetime.datetime(2027, 1, 10, 17, 59, tzinfo=UTC)))
        # December 14, 18:00 UTC is already December 15 in Osh.
        self.assertTrue(new_year.in_season(datetime.datetime(2026, 12, 14, 18, 0, tzinfo=UTC)))

    def test_rest_of_the_year(self):
        for month in range(2, 12):
            self.assertFalse(new_year.in_season(osh(2027, month, 15, 12, 0)), month)

    def test_next_year_by_itself(self):
        self.assertTrue(new_year.in_season(osh(2027, 12, 20, 12, 0)))
        self.assertTrue(new_year.in_season(osh(2028, 1, 5, 12, 0)))


@override_settings(CACHES=LOCMEM)
class SettingTest(TestCase):
    def setUp(self):
        cache.clear()
        self.theme = SiteTheme.objects.get()

    def test_one_row_with_the_default_dates(self):
        self.assertEqual(SiteTheme.objects.count(), 1)
        self.assertEqual((self.theme.mode, self.theme.start_day, self.theme.start_month, self.theme.end_day,
                          self.theme.end_month), ('auto', 15, 12, 10, 1))

    def test_off(self):
        self.theme.mode = SiteTheme.OFF
        self.theme.save()
        self.assertFalse(new_year.in_season(osh(2026, 12, 31, 12, 0)))

    def test_always_on(self):
        self.theme.mode = SiteTheme.ON
        self.theme.save()
        self.assertTrue(new_year.in_season(osh(2027, 6, 1, 12, 0)))

    def test_saving_takes_effect_at_once(self):
        self.assertTrue(new_year.in_season(osh(2026, 12, 31, 12, 0)))
        self.theme.mode = SiteTheme.OFF
        self.theme.save()
        self.assertFalse(new_year.in_season(osh(2026, 12, 31, 12, 0)))

    def test_other_dates_over_the_new_year(self):
        self.theme.start_day, self.theme.start_month, self.theme.end_day, self.theme.end_month = 1, 12, 15, 1
        self.theme.save()
        self.assertFalse(new_year.in_season(osh(2026, 11, 30, 23, 59)))
        self.assertTrue(new_year.in_season(osh(2026, 12, 1, 0, 0)))
        self.assertTrue(new_year.in_season(osh(2027, 1, 15, 23, 59)))
        self.assertFalse(new_year.in_season(osh(2027, 1, 16, 0, 0)))

    def test_dates_inside_one_year(self):
        self.theme.start_day, self.theme.start_month, self.theme.end_day, self.theme.end_month = 20, 3, 22, 3
        self.theme.save()
        self.assertFalse(new_year.in_season(osh(2027, 3, 19, 12, 0)))
        self.assertTrue(new_year.in_season(osh(2027, 3, 21, 12, 0)))
        self.assertFalse(new_year.in_season(osh(2027, 12, 31, 12, 0)))

    def test_day_that_the_month_lacks(self):
        self.theme.start_day, self.theme.start_month = 31, 11
        with self.assertRaises(ValidationError):
            self.theme.full_clean()
        self.theme.start_day, self.theme.start_month = 29, 2
        self.theme.full_clean()

    def test_no_row_means_the_default(self):
        SiteTheme.objects.all().delete()
        new_year.forget()
        self.assertTrue(new_year.in_season(osh(2026, 12, 20, 12, 0)))
        self.assertFalse(new_year.in_season(osh(2027, 2, 1, 12, 0)))


@override_settings(CACHES=LOCMEM)
class AdminTest(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = create_user(username='theme_admin', is_superuser=True, is_staff=True)
        self.client.force_login(self.admin)

    def test_list_opens_the_one_row(self):
        theme = SiteTheme.objects.get()
        response = self.client.get(reverse('admin:judge_sitetheme_changelist'))
        self.assertRedirects(response, reverse('admin:judge_sitetheme_change', args=[theme.pk]))

    def test_change_from_the_admin(self):
        theme = SiteTheme.objects.get()
        url = reverse('admin:judge_sitetheme_change', args=[theme.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {'mode': 'off', 'start_day': 15, 'start_month': 12, 'end_day': 10,
                                          'end_month': 1})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SiteTheme.objects.get().mode, 'off')
        self.assertFalse(new_year.in_season(osh(2026, 12, 31, 12, 0)))

    def test_no_second_row_and_no_delete(self):
        self.assertEqual(self.client.get(reverse('admin:judge_sitetheme_add')).status_code, 403)
        theme = SiteTheme.objects.get()
        self.assertEqual(self.client.get(reverse('admin:judge_sitetheme_delete', args=[theme.pk])).status_code, 403)


class QuietPagesTest(SimpleTestCase):
    def quiet(self, path, in_contest=False):
        request = RequestFactory().get(path)
        request.in_contest = in_contest
        return new_year.is_quiet(request)

    def test_work_pages_are_quiet(self):
        for path in ('/problem/000201', '/problem/000201/submit', '/submission/15', '/src/15', '/contest/monthly202701',
                     '/compiler/', '/typing/', '/games/', '/quiz/flagi/', '/quiz/g/abc/', '/tests/', '/t/abc/',
                     '/courses/python/learn/3/', '/courses/python/edit/lesson/3/', '/edit/profile/', '/my-problems/',
                     '/cards/abc/learn/', '/problem/000201/edit'):
            self.assertTrue(self.quiet(path), path)

    def test_other_pages_snow(self):
        for path in ('/', '/problems/', '/contests/', '/olympiads/', '/courses/', '/courses/python/', '/users/',
                     '/user/samat1', '/about/', '/post/3-olimpiady', '/organizations/', '/achievements/'):
            self.assertFalse(self.quiet(path), path)

    def test_contest_is_quiet_on_every_page(self):
        self.assertTrue(self.quiet('/', in_contest=True))
        self.assertTrue(self.quiet('/problems/', in_contest=True))


@override_settings(CACHES=LOCMEM)
class PagesTest(TestCase):
    def setUp(self):
        cache.clear()

    def html_tag(self, content):
        start = content.index('<html')
        return content[start:content.index('>', start) + 1]

    def test_home_in_season(self):
        with at(osh(2026, 12, 20, 12, 0)):
            content = self.client.get(reverse('home')).content.decode()
        self.assertIn('class="ny"', self.html_tag(content))
        self.assertIn('newyear/newyear.css', content)
        self.assertIn('newyear/newyear.js', content)
        self.assertIn('id="ny-toggle"', content)
        self.assertIn('class="ny-garland"', content)

    def test_quiet_page_in_season(self):
        with at(osh(2026, 12, 20, 12, 0)):
            response = self.client.get(reverse('typing'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('class="ny ny-quiet"', self.html_tag(response.content.decode()))

    def test_problem_list_snows(self):
        with at(osh(2027, 1, 3, 12, 0)):
            content = self.client.get(reverse('problem_list')).content.decode()
        self.assertIn('class="ny"', self.html_tag(content))

    def test_nothing_after_january_10(self):
        with at(osh(2027, 1, 11, 0, 1)):
            content = self.client.get(reverse('home')).content.decode()
        self.assertNotIn('class=', self.html_tag(content))
        self.assertNotIn('newyear/', content)
        self.assertNotIn('ny-toggle', content)
        self.assertNotIn('ny-garland', content)

    def test_nothing_before_december_15(self):
        with at(osh(2026, 12, 14, 12, 0)):
            content = self.client.get(reverse('home')).content.decode()
        self.assertNotIn('newyear/', content)

    def test_turned_off_in_the_admin(self):
        SiteTheme.objects.update(mode=SiteTheme.OFF)
        new_year.forget()
        with at(osh(2026, 12, 20, 12, 0)):
            content = self.client.get(reverse('home')).content.decode()
        self.assertNotIn('newyear/', content)
