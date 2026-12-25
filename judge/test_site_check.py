"""Pages found broken by a walk through the whole site as a guest, a student and an admin."""
import datetime
import os
import re
import warnings
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.core.paginator import UnorderedObjectListWarning
from django.test import SimpleTestCase, TestCase
from django.urls import get_resolver, reverse
from django.urls.resolvers import URLResolver
from django.utils import dateformat, translation

from judge.models.tests.util import create_user
from judge.views.two_factor import TOTPEnableView


class SiteCheckTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = [create_user(username='user%02d' % i) for i in range(45)]

    def setUp(self):
        cache.clear()
        self.client.force_login(self.users[0])

    def test_two_factor_setup_page_opens(self):
        response = self.client.get(reverse('enable_2fa'))
        self.assertEqual(response.status_code, 200)
        qr = TOTPEnableView.render_qr_code('user00', 'JBSWY3DPEHPK3PXP')
        self.assertTrue(qr.startswith('data:image/png;base64,'))

    def collect(self, name, key):
        seen, page = [], 1
        while True:
            response = self.client.get(reverse(name), {'term': 'user', 'page': page})
            self.assertEqual(response.status_code, 200)
            data = response.json()
            seen += [item[key] for item in data['results']]
            if not data['more']:
                return seen
            page += 1

    def test_user_pickers_show_every_user_once_across_pages(self):
        names = sorted(u.username for u in self.users)
        with warnings.catch_warnings():
            warnings.simplefilter('error', UnorderedObjectListWarning)
            self.assertEqual(self.collect('user_search_select2_ajax', 'id'), names)
            self.assertEqual(self.collect('profile_select2', 'text'), names)
            for name in ('problem_select2', 'contest_select2', 'organization_select2', 'comment_select2',
                         'ticket_user_select2_ajax', 'ticket_assignee_select2_ajax'):
                self.assertEqual(self.client.get(reverse(name), {'term': ''}).status_code, 200, name)

    def test_sitemap_pages_are_stable(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error', UnorderedObjectListWarning)
            self.assertEqual(self.client.get('/sitemap.xml').status_code, 200)


# Pages that change something on a plain visit, fail on purpose or need outside services.
SKIP = re.compile(r'logout|impersonate|^/500/|^/tasks/|/event|/oauth|/login/(google|github|facebook)|/download|/export'
                  r'|/stop/?$|/abort|deploy-status|/backup|/random/?$')


def pages_without_arguments():
    found = []

    def walk(patterns, prefix):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            else:
                path = prefix + str(pattern.pattern)
                if not re.search(r'[<(]', path):
                    path = '/' + path.lstrip('^').rstrip('$').replace('\\', '')
                    if not SKIP.search(path):
                        found.append(path)
    walk(get_resolver().url_patterns, '')
    return sorted(set(found))


class EveryPageOpensTest(TestCase):
    fixtures = ['language_small.json']

    @classmethod
    def setUpTestData(cls):
        cls.student = create_user(username='student')
        cls.admin = create_user(username='boss', is_superuser=True, is_staff=True)

    @mock.patch('judge.utils.weather._ask', return_value=None)  # no requests to the weather services
    def test_every_page_opens_for_a_guest_a_student_and_an_admin(self, ask):
        pages = pages_without_arguments()
        self.assertGreater(len(pages), 100)
        for user in (None, self.student, self.admin):
            cache.clear()
            self.client.logout()
            if user is not None:
                self.client.force_login(user)
            for page in pages:
                with self.subTest(user=user and user.username, page=page):
                    self.assertLess(self.client.get(page).status_code, 500)


class RussianWordingTest(SimpleTestCase):
    """Russian texts for dates, countdowns and contest badges read as plain Russian."""

    expected = {
        'Starting in %(countdown)s.': 'Начнётся через %(countdown)s.',
        'Ends in %(countdown)s.': 'Закончится через %(countdown)s.',
        'Window ends in %(countdown)s': 'Ваше время закончится через %(countdown)s',
        'posted on %(time)s': 'опубликовано %(time)s',
        'posted on {time}': 'опубликовано {time}',
        'Started on {time}': 'Начато {time}',
        'N j, Y, g:i a': 'j E Y, G:i',
        'M j, Y, G:i': 'j E Y, G:i',
        'F Y': 'F Y',
        '%(duration)s long': 'длительность %(duration)s',
        'private': 'закрытая',
        'rated': 'рейтинговая',
        'private to organizations': 'только для организаций',
        'F j, Y, G:i T': 'j E Y, G:i T',
        'Editor': 'Редактор',
        'Preview': 'Просмотр',
        'Bold': 'Жирный',
    }

    def test_profile_language_label(self):
        path = os.path.join(settings.BASE_DIR, 'templates', 'user', 'edit-profile.html')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        self.assertIn("_('Язык программирования по умолчанию') }}</span>{{ form.language }}", text)
        self.assertNotIn("_('Язык сайта')", text)

    def test_catalog(self):
        from babel.messages.pofile import read_po
        path = os.path.join(settings.BASE_DIR, 'locale', 'ru', 'LC_MESSAGES', 'django.po')
        with open(path, 'rb') as f:
            catalog = read_po(f)
        for msgid, msgstr in self.expected.items():
            with self.subTest(msgid=msgid):
                message = catalog.get(msgid)
                self.assertIsNotNone(message)
                self.assertFalse(message.fuzzy)
                self.assertEqual(message.string, msgstr)

    def test_date_formats_render(self):
        when = datetime.datetime(2026, 12, 14, 18, 5)
        with translation.override('ru'):
            self.assertEqual(dateformat.format(when, 'j E Y, G:i'), '14 декабря 2026, 18:05')
