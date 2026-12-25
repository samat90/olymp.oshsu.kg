import importlib

from django.apps import apps
from django.test import TestCase

from judge.models import ProblemTranslation
from judge.models.tests.util import create_problem, needs_files

migration = importlib.import_module('judge.migrations.0251_top_problem_translations')

TEXTS = {
    'trtop1': {
        'ky': {'name': 'Эки сандын суммасы', 'description': 'Эки бүтүн сандын суммасын тапкыла.\n'},
        'en': {'name': 'Sum of Two Numbers', 'description': 'Find the sum of two integers.\n'},
    },
    'trtop2': {
        'ky': {'name': 'Жаңы аталыш', 'description': 'Жаңы текст.\n'},
        'en': {'name': 'New Name', 'description': 'New text.\n'},
    },
    'trnone': {
        'ky': {'name': 'Жок маселе', 'description': 'Текст.\n'},
    },
}


class TopProblemTranslationsTest(TestCase):
    def test_missing_translations_are_added(self):
        problem = create_problem(code='trtop1', name='Сумма двух чисел', description='Найдите сумму.')
        migration.add_translations(apps, None, data=TEXTS)
        self.assertEqual(problem.translations.get(language='ky').name, 'Эки сандын суммасы')
        en = problem.translations.get(language='en')
        self.assertEqual(en.name, 'Sum of Two Numbers')
        self.assertEqual(en.description, 'Find the sum of two integers.\n')
        problem.refresh_from_db()
        self.assertEqual(problem.description, 'Найдите сумму.')

    def test_existing_translation_is_kept(self):
        problem = create_problem(code='trtop2', name='Задача', description='Текст.')
        ProblemTranslation.objects.create(problem=problem, language='en', name='Old Name', description='Old text.')
        migration.add_translations(apps, None, data=TEXTS)
        self.assertEqual(problem.translations.get(language='en').name, 'Old Name')
        self.assertEqual(problem.translations.get(language='ky').name, 'Жаңы аталыш')
        self.assertEqual(problem.translations.count(), 2)

    def test_unknown_problem_is_skipped_and_rerun_adds_nothing(self):
        create_problem(code='trtop1', name='Сумма двух чисел', description='Найдите сумму.')
        migration.add_translations(apps, None, data=TEXTS)
        migration.add_translations(apps, None, data=TEXTS)
        self.assertEqual(ProblemTranslation.objects.filter(problem__code='trtop1').count(), 2)
        self.assertFalse(ProblemTranslation.objects.filter(name='Жок маселе').exists())

    @needs_files('judge/migrations/problem_translations_top100.json')
    def test_data_file(self):
        data = migration.load()
        self.assertEqual(len(data), 100)
        for code, languages in data.items():
            self.assertEqual(set(languages), {'ky', 'en'}, code)
            for language, text in languages.items():
                self.assertTrue(0 < len(text['name']) <= 100, (code, language))
                self.assertTrue(text['description'].strip(), (code, language))
                self.assertEqual(text['description'].count('```') % 2, 0, (code, language))
