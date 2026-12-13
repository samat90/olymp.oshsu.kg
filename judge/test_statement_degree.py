import importlib

from django.apps import apps
from django.test import TestCase

from judge.models import ProblemTranslation
from judge.models.tests.util import create_problem
from judge.utils.statement_math import clean_math

fix = importlib.import_module('judge.migrations.0225_statement_degree_sign').fix


class StatementDegreeTest(TestCase):
    def test_converter_writes_a_plain_degree_sign(self):
        self.assertEqual(clean_math(r'на $90^\circ$ и $45^{\circ}$, $n \le 10^5$'), 'на `90°` и `45°`, `n ≤ 10⁵`')

    def test_stored_statements_are_fixed(self):
        problem = create_problem(code='degfix', description='Поверните на `90^°` по часовой стрелке.')
        other = create_problem(code='degkeep', description='Угол `a^b`.')
        ProblemTranslation.objects.create(problem=other, language='en', name='Angle', description='Turn by `90^°`.')
        fix(apps, None)
        problem.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(problem.description, 'Поверните на `90°` по часовой стрелке.')
        self.assertEqual(other.description, 'Угол `a^b`.')
        self.assertEqual(other.translations.get(language='en').description, 'Turn by `90°`.')
