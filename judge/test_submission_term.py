import re
from pathlib import Path

from django.test import SimpleTestCase
from django.utils import translation
from django.utils.translation import gettext, ngettext

from judge.user_translations import gettext as menu_gettext

ROOT = Path(__file__).resolve().parent.parent
ENTRY = re.compile(r'(?m)^msgid "(.*)"\r?\n(?:msgid_plural ".*"\r?\n)?((?:msgstr(?:\[\d\])? ".*"\r?\n?)+)')
# Russian texts where «решение» means solving a problem, not a submission.
SOLVING = {
    'There is a **%d bonus** for fully solving on your first non-CE submission.',
}


class SubmissionTermTest(SimpleTestCase):
    """A sent solution is called «посылка» everywhere, as in docs/GLOSSARY.md."""

    def test_menu_item(self):
        # The top menu takes its labels from the dmoj-user catalog.
        for lang, text in (('ru', 'Посылки'), ('ky', 'Жөнөтүүлөр'), ('en', 'Submissions')):
            with translation.override(lang):
                self.assertEqual(menu_gettext('Submissions'), text, lang)
                self.assertEqual(gettext('Submissions'), text, lang)

    def test_list_titles(self):
        with translation.override('ru'):
            self.assertEqual(gettext('All submissions'), 'Все посылки')
            self.assertEqual(gettext('My submissions'), 'Мои посылки')
            self.assertEqual(gettext('No submissions'), 'Посылок нет')
            self.assertEqual(ngettext('%(count)s submission', '%(count)s submissions', 5) % {'count': 5}, '5 посылок')

    def test_no_solution_word_for_submissions(self):
        for lang, word in (('ru', r'[Рр]ешени'), ('en', r'[Ss]olution')):
            text = (ROOT / 'locale' / lang / 'LC_MESSAGES' / 'django.po').read_text(encoding='utf-8')
            bad = [m.group(1) for m in ENTRY.finditer(text)
                   if 'submission' in m.group(1).lower() and m.group(1) not in SOLVING
                   and re.search(word, m.group(2))]
            self.assertEqual(bad, [], lang)
