"""Phones: the subjects over the quizzes stand in one row that scrolls sideways."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


def read(*parts):
    return Path(settings.BASE_DIR).joinpath(*parts).read_text(encoding='utf-8')


class SubjectChipsTest(SimpleTestCase):
    def check(self, css, row, chip):
        phone = css[css.index('@media (max-width: 799px) {\n    .%s {' % row):]
        phone = phone[:phone.index('\n}\n')]
        self.assertIn('flex-wrap: nowrap; overflow-x: auto;', phone)
        self.assertIn('.%s { flex: none; white-space: nowrap; }' % chip, phone)

    def test_quizzes(self):
        self.check(read('resources', 'quiz', 'quiz.css'), 'qz-chips', 'qz-chip')
        self.assertIn("document.querySelector('.qz-chips .qz-on')", read('templates', 'quiz', 'catalog.html'))
