"""The interface follows the language of the site: every Russian string in templates has an English and a Kyrgyz
translation, and pages show no Russian controls in English or Kyrgyz. Materials keep their own language."""
import glob
import os
import re
from datetime import datetime, timezone

from babel.messages.pofile import read_po
from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase
from django.utils import translation

from judge.utils import olympiads
from judge.utils.quiz_i18n import JS_STRINGS

CYRILLIC = re.compile('[а-яА-ЯёЁ]')
TEMPLATE_STRING = re.compile(r"""_\(\s*'((?:[^'\\]|\\.)*)'\s*\)|_\(\s*"((?:[^"\\]|\\.)*)"\s*\)""")


def client_in(language):
    client = Client(HTTP_ACCEPT_LANGUAGE=language)
    client.cookies['django_language'] = language
    return client


def catalog(language):
    with open(os.path.join(settings.BASE_DIR, 'locale', language, 'LC_MESSAGES', 'django.po'), 'rb') as f:
        return read_po(f)


class CatalogTest(SimpleTestCase):
    def test_every_russian_template_string_is_translated(self):
        strings = set()
        for path in glob.glob(os.path.join(settings.BASE_DIR, 'templates', '**', '*.html'), recursive=True):
            with open(path, encoding='utf-8') as f:
                for match in TEMPLATE_STRING.finditer(f.read()):
                    text = match.group(1) if match.group(1) is not None else match.group(2)
                    if CYRILLIC.search(text):
                        strings.add(text.replace("\\'", "'"))
        self.assertGreater(len(strings), 1000)
        for language in ('en', 'ky'):
            messages = catalog(language)
            missing = sorted(s for s in strings if not (messages.get(s) and messages.get(s).string))
            self.assertEqual(missing, [], language)

    def test_quiz_avatar_names_are_translated(self):
        for name in ('Кот', 'Робот', 'Осьминог'):
            self.assertIn(name, JS_STRINGS)
        for language in ('en', 'ky'):
            messages = catalog(language)
            self.assertTrue(messages.get('Осьминог').string, language)

    def test_olympiad_dates_follow_the_language(self):
        moment = datetime(2027, 1, 14, 12, 0, tzinfo=timezone.utc)
        expected = {'ru': '14 января, 18:00', 'en': 'January 14, 18:00'}
        for language, text in expected.items():
            with translation.override(language):
                self.assertEqual(olympiads.page_date_label(moment), text)
        with translation.override('ky'):
            self.assertNotIn('января', olympiads.page_date_label(moment))


class InterfacePagesTest(TestCase):
    def test_problem_filters(self):
        words = {'en': ('Filters', 'any of the selected', 'all selected'),
                 'ky': ('Чыпкалар', 'тандалгандардын бири', 'бардык тандалгандар')}
        for language, expected in words.items():
            html = client_in(language).get('/problems/').content.decode()
            for text in expected:
                self.assertIn(text, html)
            for text in ('Фильтры', 'любая из выбранных', 'все выбранные'):
                self.assertNotIn(text, html, language)

    def test_about_page_and_footer(self):
        html = client_in('en').get('/about/').content.decode()
        self.assertIn('About the platform', html)
        self.assertIn('OshSU · IMPEIT · ISP Department', html)
        self.assertNotIn('Кафедра ИСП', html)
        html = client_in('ky').get('/about/').content.decode()
        self.assertIn('Платформа тууралуу', html)
        self.assertIn('МСП кафедрасы', html)
