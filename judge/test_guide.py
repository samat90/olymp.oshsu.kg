import os
import shutil
import tempfile

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation

GUIDE = '''{% extends "guide/base.html" %}
{% block toc %}<a href="#start">LANG</a>{% endblock %}
{% block guide %}<section id="start">{{ shot('register', 'LANG') }}</section>{% endblock %}
'''


class GuidePageTest(TestCase):
    def setUp(self):
        self.private = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.private)
        # A request leaves its language active in this thread; the next test classes expect none.
        self.addCleanup(translation.deactivate)
        self.addCleanup(cache.clear)
        folder = os.path.join(self.private, 'pages', 'guide')
        os.makedirs(folder)
        for lang in ('ru', 'ky', 'en'):
            with open(os.path.join(folder, 'guide_%s.html' % lang), 'w', encoding='utf-8') as f:
                f.write(GUIDE.replace('LANG', 'text-' + lang))

    def test_page_in_every_language(self):
        with override_settings(OLYMP_CONTENT_PRIVATE=self.private):
            for lang, marker, text in (('ru', 'Руководство пользователя', 'text-ru'),
                                       ('ky', 'Колдонуучунун колдонмосу', 'text-ky'),
                                       ('en', 'User guide', 'text-en'), ('de', 'User guide', 'text-en')):
                response = self.client.get(reverse('guide'), HTTP_ACCEPT_LANGUAGE=lang)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, marker)
                self.assertContains(response, text)

    def test_screenshots_exist(self):
        with override_settings(OLYMP_CONTENT_PRIVATE=self.private):
            text = self.client.get(reverse('guide')).content.decode()
        names = {part.split('.jpg')[0] for part in text.split('guide/shots/')[1:]}
        self.assertTrue(names)
        for name in names:
            path = os.path.join(settings.BASE_DIR, 'resources', 'guide', 'shots', name + '.jpg')
            self.assertTrue(os.path.isfile(path), name)

    def test_page_without_the_unsealed_texts(self):
        with override_settings(OLYMP_CONTENT_PRIVATE=os.path.join(self.private, 'none')):
            response = self.client.get(reverse('guide'), HTTP_ACCEPT_LANGUAGE='ru')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Руководство пользователя')
        self.assertContains(response, 'gd-empty')
