"""Selecting code with the fingers in the editor on phones (resources/editor/touch-select.js).

The behaviour itself is tested in scripts/dev/test_touch_select.js; here: every editor page loads
the script before the editor, with its button labels in the site language.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from judge.models import Language
from judge.models.tests.util import create_problem, create_user


def read(*parts):
    return (Path(settings.BASE_DIR) / 'resources').joinpath(*parts).read_text(encoding='utf-8')


def editor_strings(page):
    return json.loads(re.search(r'window\.OLYMP_STRINGS = (\{.*?\});</script>', page).group(1))


def assert_loaded_before_editor(test, page):
    test.assertIn('editor/touch-select.js', page)
    test.assertLess(page.index('editor/touch-select.js'), page.index('editor/olymp-editor.js'))


@override_settings(LANGUAGE_CODE='ru')
class EditorPagesTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        create_problem('touch1', name='Сумма', is_public=True)
        self.user = create_user(username='touchuser')

    def test_compiler_page(self):
        page = Client().get(reverse('workspace')).content.decode()
        assert_loaded_before_editor(self, page)
        strings = editor_strings(page)
        for key, label in (('tsCopy', 'Копировать'), ('tsCut', 'Вырезать'), ('tsPaste', 'Вставить'),
                           ('tsDelete', 'Удалить'), ('tsSelectAll', 'Выделить всё')):
            self.assertEqual(strings[key], label)

    def test_problem_solve_page(self):
        client = Client()
        client.force_login(self.user)
        response = client.get(reverse('problem_submit', args=['touch1']))
        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        assert_loaded_before_editor(self, page)
        self.assertEqual(editor_strings(page)['tsSelectAll'], 'Выделить всё')

    def test_shared_file_template(self):
        text = (Path(settings.BASE_DIR) / 'templates' / 'workspace' / 'shared.html').read_text(encoding='utf-8')
        assert_loaded_before_editor(self, text)


class LabelsTest(SimpleTestCase):
    def test_labels_in_every_site_language(self):
        expected = {'en': ('Select all', 'Paste'), 'ru': ('Выделить всё', 'Вставить'), 'ky': ('Баарын белгилөө', 'Коюу')}
        for lang, (select_all, paste) in expected.items():
            with translation.override(lang):
                self.assertEqual(translation.gettext('Select all'), select_all)
                self.assertEqual(translation.gettext('Paste'), paste)


class EditorScriptTest(SimpleTestCase):
    def test_editor_attaches_touch_selection(self):
        js = read('editor', 'olymp-editor.js')
        self.assertIn('touchSelect.attach(editor', js)
        # Monaco's own menu would cover the bar on phones.
        self.assertIn("options.contextmenu = !(touchSelect && touchSelect.isTouchDevice(window))", js)
        # Text copied with the bar counts as copied inside the site for the contest paste check.
        self.assertIn('remember: remember', js)

    def test_handles_do_not_scroll_the_page(self):
        css = read('editor', 'olymp-editor.css')
        handle = css[css.index('.ots-handle {'):]
        self.assertIn('touch-action: none', handle[:handle.index('}')])
