"""How the site looks: the colours and the New Year decorations set on the administrator's page, the dates (Osh time),
the quiet pages and what the pages carry."""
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

FORM = {'header_color': '', 'footer_color': '', 'accent_color': '', 'mode': 'auto', 'start_day': 15,
        'start_month': 12, 'end_day': 10, 'end_month': 1, 'garland': 'on', 'snow': 'on'}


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
        response = self.client.post(url, dict(FORM, mode='off'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SiteTheme.objects.get().mode, 'off')
        self.assertFalse(new_year.in_season(osh(2026, 12, 31, 12, 0)))

    def test_colours_from_the_admin(self):
        theme = SiteTheme.objects.get()
        url = reverse('admin:judge_sitetheme_change', args=[theme.pk])
        page = self.client.get(url).content.decode()
        self.assertIn('type="color"', page)
        self.assertIn('name="_reset"', page)
        response = self.client.post(url, dict(FORM, header_color='#2B4A2F', accent_color='#e0662b', snow=''))
        self.assertEqual(response.status_code, 302)
        theme.refresh_from_db()
        self.assertEqual((theme.header_color, theme.footer_color, theme.accent_color, theme.garland, theme.snow),
                         ('#2b4a2f', '', '#e0662b', True, False))

    def test_wrong_colour_is_not_saved(self):
        theme = SiteTheme.objects.get()
        url = reverse('admin:judge_sitetheme_change', args=[theme.pk])
        for value in ('red', '#12345', '#f5f5f5'):
            response = self.client.post(url, dict(FORM, header_color=value))
            self.assertEqual(response.status_code, 200, value)
        self.assertEqual(SiteTheme.objects.get().header_color, '')

    def test_reset_to_defaults(self):
        SiteTheme.objects.update(mode=SiteTheme.OFF, header_color='#2b4a2f', footer_color='#000000',
                                 accent_color='#e0662b', garland=False, snow=False, start_day=1, end_month=2)
        theme = SiteTheme.objects.get()
        url = reverse('admin:judge_sitetheme_change', args=[theme.pk])
        response = self.client.post(url, {'_reset': '1'})
        self.assertRedirects(response, url)
        theme.refresh_from_db()
        self.assertEqual((theme.mode, theme.header_color, theme.footer_color, theme.accent_color, theme.garland,
                          theme.snow, theme.start_day, theme.start_month, theme.end_day, theme.end_month),
                         ('auto', '', '', '', True, True, 15, 12, 10, 1))

    def test_reset_needs_the_right_to_change(self):
        SiteTheme.objects.update(header_color='#2b4a2f')
        theme = SiteTheme.objects.get()
        staff = create_user(username='theme_staff', is_staff=True)
        self.client.force_login(staff)
        response = self.client.post(reverse('admin:judge_sitetheme_change', args=[theme.pk]), {'_reset': '1'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(SiteTheme.objects.get().header_color, '#2b4a2f')

    def test_easy_to_find(self):
        url = reverse('admin:judge_sitetheme_changelist')
        self.assertIn('href="%s"' % url, self.client.get(reverse('admin:index')).content.decode())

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
                     '/compiler/', '/typing/', '/games/', '/quiz/flagi/', '/quiz/g/abc/', '/forms/', '/f/abc/',
                     '/tests/', '/t/abc/',
                     '/courses/python/learn/3/', '/courses/python/edit/lesson/3/', '/edit/profile/', '/my-problems/',
                     '/problem/000201/edit'):
            self.assertTrue(self.quiet(path), path)

    def test_other_pages_snow(self):
        for path in ('/', '/problems/', '/contests/', '/olympiads/', '/courses/', '/courses/python/', '/users/',
                     '/user/owner1', '/about/', '/post/3-olimpiady', '/organizations/', '/achievements/'):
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
        self.assertIn('class="ny ny-quiet', self.html_tag(response.content.decode()))

    def test_problem_list_snows(self):
        with at(osh(2027, 1, 3, 12, 0)):
            content = self.client.get(reverse('problem_list')).content.decode()
        self.assertRegex(self.html_tag(content), r'class="ny[ "]')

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


@override_settings(CACHES=LOCMEM)
class LookTest(TestCase):
    def setUp(self):
        cache.clear()
        self.theme = SiteTheme.objects.get()

    def page(self, when=osh(2026, 12, 20, 12, 0)):
        with at(when):
            return self.client.get(reverse('home')).content.decode()

    def test_default_look_adds_nothing(self):
        self.assertEqual(new_year.look_css(), '')
        content = self.page()
        self.assertNotIn('site-look', content)
        self.assertIn('<meta name="theme-color" content="#1e3a5f">', content)

    def test_colours_on_the_page(self):
        self.theme.header_color = '#2B4A2F'
        self.theme.footer_color = '#101820'
        self.theme.accent_color = '#e0662b'
        self.theme.save()
        content = self.page(osh(2027, 3, 1, 12, 0))
        self.assertIn('<style id="site-look">', content)
        self.assertIn('#nav-container, nav ul li ul { background: #2b4a2f; }', content)
        self.assertIn('#nav-list { background: #2b4a2f !important; }', content)
        self.assertIn('footer { background: #101820;', content)
        self.assertIn('color: #eef2f7;', content)
        self.assertIn('--ui-accent: #e0662b;', content)
        self.assertIn('<meta name="theme-color" content="#2b4a2f">', content)

    def test_light_footer_gets_dark_text(self):
        self.assertIn('color: #1b2430;', new_year.look_css(dict(new_year.DEFAULT, footer='#f4f1e8')))
        self.assertIn('color: #eef2f7;', new_year.look_css(dict(new_year.DEFAULT, footer='#1e3a5f')))

    def test_only_real_colours_reach_the_page(self):
        css = new_year.look_css(dict(new_year.DEFAULT, header='red;}</style><script>', footer='#12', accent='x'))
        self.assertEqual(css, '')

    def test_check_of_the_colours(self):
        self.theme.header_color = '#ffffff'
        with self.assertRaises(ValidationError) as error:
            self.theme.full_clean()
        self.assertIn('header_color', error.exception.message_dict)
        self.theme.header_color = 'blue'
        with self.assertRaises(ValidationError):
            self.theme.full_clean()
        self.theme.header_color = '#1e3a5f'
        self.theme.footer_color = '#ffffff'
        self.theme.full_clean()

    def test_reset(self):
        self.theme.header_color = '#2b4a2f'
        self.theme.snow = False
        self.theme.mode = SiteTheme.ON
        self.theme.reset()
        self.assertEqual((self.theme.header_color, self.theme.snow, self.theme.mode), ('', True, 'auto'))

    def test_garland_off(self):
        SiteTheme.objects.update(garland=False)
        new_year.forget()
        content = self.page()
        self.assertNotIn('ny-garland"', content)
        self.assertIn('newyear/newyear.js', content)
        self.assertIn('id="ny-toggle"', content)

    def test_snow_off_hides_the_button(self):
        SiteTheme.objects.update(snow=False)
        new_year.forget()
        content = self.page()
        self.assertIn('class="ny-garland"', content)
        self.assertNotIn('newyear/newyear.js', content)
        self.assertNotIn('ny-toggle', content)
        self.assertNotIn("localStorage.getItem('oshsu-ny')", content)

    def test_garland_and_snow_off(self):
        SiteTheme.objects.update(garland=False, snow=False)
        new_year.forget()
        content = self.page()
        self.assertNotIn('newyear/', content)
        self.assertNotIn('ny-toggle', content)
