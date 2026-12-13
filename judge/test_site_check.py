"""Pages found broken by a walk through the whole site as a guest, a student and an admin."""
import re
import warnings
from unittest import mock

from django.core.cache import cache
from django.core.paginator import UnorderedObjectListWarning
from django.test import TestCase
from django.urls import get_resolver, reverse
from django.urls.resolvers import URLResolver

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
