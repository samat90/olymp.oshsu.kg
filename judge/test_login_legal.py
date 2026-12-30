"""The sign-in page leads to the terms of use and the privacy policy."""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse


class LoginLegalLinksTest(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(LANGUAGE_CODE='ru')
    def test_links_under_the_form(self):
        page = self.client.get(reverse('auth_login')).content.decode()
        legal = page[page.index('class="auth-legal"'):]
        legal = legal[:legal.index('</p>')]
        self.assertIn('href="%s">Условия использования</a>' % reverse('tos'), legal)
        self.assertIn('href="%s">Конфиденциальность</a>' % reverse('privacy'), legal)
        self.assertLess(page.index('name="password"'), page.index('class="auth-legal"'))

    @override_settings(LANGUAGE_CODE='en')
    def test_links_are_translated(self):
        page = self.client.get(reverse('auth_login')).content.decode()
        self.assertIn('>Terms of use</a>', page)
        self.assertIn('>Privacy</a>', page)

    def test_both_pages_open(self):
        for name in ('tos', 'privacy'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
