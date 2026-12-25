"""The open olympiad of January 2027: the problem shown early leaves it, the new third problem, the statements in
Kyrgyz and English, a problem of a coming olympiad kept out of other contests, sets looked at again after a change."""
import importlib
import json
import os
import subprocess
import tempfile
from datetime import timedelta

from django.apps import apps
from django.forms import modelform_factory
from django.test import TestCase
from django.utils import timezone

from judge.admin.contest import ContestProblemInlineForm as BaseForm
from judge.models import Contest, ContestProblem, Solution
from judge.models.tests.util import create_problem, needs_files

migration = importlib.import_module('judge.migrations.0270_january_olympiad_problems')
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SET = os.path.join(BASE, 'problemsets', 'monthly202701')
# The admin builds the inline form for ContestProblem the same way.
ContestProblemInlineForm = modelform_factory(ContestProblem, form=BaseForm,
                                             fields=('problem', 'points', 'partial', 'max_submissions', 'order'))


def make_contest(key, start, **extra):
    # The data migrations may have made the blank of a monthly olympiad already.
    contest, _ = Contest.objects.update_or_create(key=key, defaults=dict(
        name='Олимпиада %s' % key, start_time=start, end_time=start + timedelta(hours=3), **extra))
    contest.contest_problems.all().delete()
    return contest


class ShownProblemTest(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.contest = make_contest('monthly202701', self.now + timedelta(days=20), publish_problems_after_end=True)
        self.shown = create_problem(code='002114', name=migration.SHOWN_EARLY, is_public=False)
        self.other = create_problem(code='002115', name='Монеты базара Жайма', is_public=False)
        ContestProblem.objects.create(contest=self.contest, problem=self.shown, order=3, points=100)
        ContestProblem.objects.create(contest=self.contest, problem=self.other, order=2, points=100)
        self.editorial = Solution.objects.create(problem=self.shown, is_public=True, content='Разбор',
                                                 publish_on=self.contest.end_time)

    def test_problem_leaves_the_olympiad_for_the_archive(self):
        migration.forward(apps, None, data={}, now=self.now)
        self.assertEqual(list(self.contest.contest_problems.values_list('problem__code', flat=True)), ['002115'])
        self.shown.refresh_from_db()
        self.assertTrue(self.shown.is_public and self.shown.is_listed)
        self.assertIsNotNone(self.shown.date)
        self.editorial.refresh_from_db()
        self.assertLessEqual(self.editorial.publish_on, self.now)
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_public)

    def test_started_olympiad_is_left_alone(self):
        migration.forward(apps, None, data={}, now=self.contest.start_time + timedelta(minutes=1))
        self.assertEqual(self.contest.contest_problems.count(), 2)
        self.shown.refresh_from_db()
        self.assertFalse(self.shown.is_public)

    def test_translations_by_name(self):
        data = {'Монеты базара Жайма': {'ky': {'name': 'Жайма базарынын монеталары', 'description': 'Текст.\n'},
                                         'en': {'name': 'Coins of the Jayma Bazaar', 'description': 'Text.\n'}},
                'Нет такой задачи': {'ky': {'name': 'Жок', 'description': 'Жок.\n'}}}
        migration.forward(apps, None, data=data, now=self.now)
        migration.forward(apps, None, data=data, now=self.now)
        self.assertEqual(sorted(self.other.translations.values_list('language', flat=True)), ['en', 'ky'])
        self.assertEqual(self.other.translations.get(language='en').name, 'Coins of the Jayma Bazaar')

    @needs_files('judge/migrations/monthly202701_translations.json', 'problemsets/monthly202701')
    def test_data_file_covers_the_six_problems(self):
        data = migration.load()
        names = {}
        for folder in os.listdir(SET):
            path = os.path.join(SET, folder, 'problem.json')
            if os.path.exists(path):
                names[folder] = json.load(open(path, encoding='utf-8'))['name']
        self.assertEqual(set(data), set(names.values()) - {names['jantablo']})
        self.assertNotIn(migration.SHOWN_EARLY, names.values())
        for name, languages in data.items():
            self.assertEqual(set(languages), {'ky', 'en'}, name)
            for text in languages.values():
                self.assertTrue(text['name'] and text['description'].strip(), name)
                self.assertEqual(text['description'].count('```') % 2, 0, name)
                self.assertNotIn('{{', text['description'], name)


@needs_files('problemsets/monthly202701')
class NewThirdProblemTest(TestCase):
    def test_folder(self):
        root = os.path.join(SET, 'jantablo')
        meta = json.load(open(os.path.join(root, 'problem.json'), encoding='utf-8'))
        self.assertEqual((meta['contest'], meta['order'], meta['contest_size']), ('monthly202701', 3, 7))
        self.assertTrue(meta['name_ky'] and meta['name_en'])
        for language in ('', '.ky', '.en'):
            text = open(os.path.join(root, 'statement%s.md' % language), encoding='utf-8').read()
            self.assertIn('{{sample 1}}', text)
            self.assertIn('{{sample 2}}', text)
            self.assertIn('2·10⁴', text)
        self.assertTrue(all(test[0] <= 20000 for test in meta['tests']))
        # The set's builder renders the translations into the manifest.
        self.assertIn("statement.%s.md' % lang", open(os.path.join(SET, 'build.py'), encoding='utf-8').read())

    def test_six_other_problems_have_translations(self):
        for folder in os.listdir(SET):
            path = os.path.join(SET, folder, 'problem.json')
            if os.path.exists(path):
                meta = json.load(open(path, encoding='utf-8'))
                self.assertTrue(meta.get('name_ky') and meta.get('name_en'), folder)
                for language in ('ky', 'en'):
                    self.assertTrue(os.path.exists(os.path.join(SET, folder, 'statement.%s.md' % language)), folder)


class ComingOlympiadProblemTest(TestCase):
    def setUp(self):
        now = timezone.now()
        self.olympiad = make_contest('olymp1', now + timedelta(days=20), publish_problems_after_end=True)
        self.exam = make_contest('exam1', now - timedelta(days=1), is_private=True)
        self.secret = create_problem(code='secret1', name='Секретная', is_public=False)
        self.open = create_problem(code='open1', name='Открытая', is_public=True)
        ContestProblem.objects.create(contest=self.olympiad, problem=self.secret, order=1, points=100)
        ContestProblem.objects.create(contest=self.olympiad, problem=self.open, order=2, points=100)

    def form(self, contest, problem):
        return ContestProblemInlineForm(
            data={'problem': problem.pk, 'points': 100, 'partial': True, 'order': 1},
            instance=ContestProblem(contest=contest))

    def test_secret_problem_is_refused_in_another_contest(self):
        form = self.form(self.exam, self.secret)
        self.assertFalse(form.is_valid())
        self.assertIn('olymp1', str(form.errors['problem']))

    def test_public_problem_and_own_contest_are_fine(self):
        self.assertTrue(self.form(self.exam, self.open).is_valid(), self.form(self.exam, self.open).errors)
        own = ContestProblemInlineForm(data={'problem': self.secret.pk, 'points': 100, 'partial': True, 'order': 1},
                                       instance=ContestProblem.objects.get(contest=self.olympiad, problem=self.secret))
        self.assertTrue(own.is_valid(), own.errors)

    def test_after_the_olympiad_the_problem_is_free(self):
        self.olympiad.start_time = timezone.now() - timedelta(days=2)
        self.olympiad.end_time = timezone.now() - timedelta(days=1)
        self.olympiad.save()
        self.assertTrue(self.form(self.exam, self.secret).is_valid())


class SetMarkerTest(TestCase):
    """scripts/server/problemset_done.sh: a set is looked at again when its folders change."""

    def done(self, src, marker):
        return subprocess.run(['bash', os.path.join(BASE, 'scripts', 'server', 'problemset_done.sh'), src, marker],
                              capture_output=True).returncode == 0

    def test_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'monthly209901')
            old = os.path.join(tmp, 'graph2099')
            for path in (os.path.join(src, 'a'), os.path.join(src, 'build'), os.path.join(old, 'x')):
                os.makedirs(path)
            marker = os.path.join(tmp, 'monthly209901.done')
            self.assertFalse(self.done(src, marker))  # never imported
            open(marker, 'w').close()
            self.assertFalse(self.done(src, marker))  # an old empty marker of a monthly set: looked at again
            old_marker = os.path.join(tmp, 'graph2099.done')
            open(old_marker, 'w').close()
            self.assertTrue(self.done(old, old_marker))  # an old archive set: the marker is taken as it is
            self.assertTrue(open(old_marker).read().strip())
            subprocess.run('cd %s && LC_ALL=C ls -1 | grep -vx build | sha1sum | cut -c1-16 > %s' % (src, marker),
                           shell=True, check=True)
            self.assertTrue(self.done(src, marker))
            os.makedirs(os.path.join(src, 'b'))
            self.assertFalse(self.done(src, marker))  # a new problem folder
