"""Editing code with the fingers on phones (resources/editor/touch-edit.js).

The behaviour itself is tested in scripts/dev/test_touch_edit.js; here: every editor page loads
the script before the editor, and the editor puts the phone's own text field over the code.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models import Language
from judge.models.tests.util import create_problem, create_user


def read(*parts):
    return Path(settings.BASE_DIR).joinpath(*parts).read_text(encoding='utf-8')


def editor_strings(page):
    return json.loads(re.search(r'window\.OLYMP_STRINGS = (\{.*?\});</script>', page).group(1))


def assert_loaded_before_editor(test, page):
    test.assertIn('editor/touch-edit.js', page)
    test.assertNotIn('editor/touch-select.js', page)
    test.assertLess(page.index('editor/touch-edit.js'), page.index('editor/olymp-editor.js'))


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
        self.assertEqual(editor_strings(page)['codeLabel'], 'Код')

    def test_problem_solve_page(self):
        client = Client()
        client.force_login(self.user)
        response = client.get(reverse('problem_submit', args=['touch1']))
        self.assertEqual(response.status_code, 200)
        assert_loaded_before_editor(self, response.content.decode())

    def test_shared_file_template(self):
        assert_loaded_before_editor(self, read('templates', 'workspace', 'shared.html'))


class EditorScriptTest(SimpleTestCase):
    def test_editor_puts_the_field_over_the_code_on_phones(self):
        js = read('resources', 'editor', 'olymp-editor.js')
        self.assertIn('window.OlympTouchEdit.isTouchDevice(window)', js)
        self.assertIn('touchEdit.attach(editor', js)
        # A paste in the field goes to the same contest check as a paste in the editor.
        self.assertIn('checkPaste(text, opts.onExternalPaste, undo)', js)
        # Lines are not wrapped and the font is at least 16 px (iPhones zoom in on smaller text fields).
        self.assertIn("options.wordWrap = 'off'", js)
        self.assertIn('Math.max(settings.fontSize, 16)', js)

    def test_field_is_transparent_and_editor_cursor_hidden(self):
        css = read('resources', 'editor', 'olymp-editor.css')
        rule = re.search(r'\.ote-area \{(.*?)\}', css, re.S).group(1)
        self.assertIn('color: transparent', rule)
        self.assertIn('-webkit-text-fill-color: transparent', rule)
        self.assertIn('white-space: pre', rule)
        self.assertIn('.monaco-editor.ote-on .cursors-layer', css)
        self.assertNotIn('.ots-', css)

    def test_old_selection_bar_is_gone(self):
        self.assertFalse((Path(settings.BASE_DIR) / 'resources' / 'editor' / 'touch-select.js').exists())
        self.assertNotIn('tsCopy', read('templates', 'workspace', 'strings.html'))
