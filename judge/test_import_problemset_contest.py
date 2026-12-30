"""Problems of a coming olympiad: imported hidden into their contest, shown with the contest, editorial after it."""
import io
import json
import os
import shutil
import tempfile
from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from judge.models import Contest, ContestProblem, Problem, ProblemType, Solution, problem_data_storage
from judge.models.tests.util import create_user, needs_files


def write_problem(root, folder, **extra):
    path = os.path.join(root, folder)
    os.makedirs(os.path.join(path, 'tests'))
    for name, data in (('01.in', '1 2\n'), ('01.out', '3\n'), ('02.in', '2 2\n'), ('02.out', '4\n')):
        open(os.path.join(path, 'tests', name), 'w').write(data)
    open(os.path.join(path, 'statement.md'), 'w', encoding='utf-8').write('Сложите два числа.')
    manifest = {'name': 'Задача %s' % folder, 'time': 1, 'memory': 256, 'difficulty': 10, 'points': 100,
                'types': ['Реализация'], 'groups': [{'points': 50, 'batch': False}],
                'cases': [{'group': 0, 'in': '01.in', 'out': '01.out'}, {'group': 0, 'in': '02.in', 'out': '02.out'}],
                'images': []}
    manifest.update(extra)
    json.dump(manifest, open(os.path.join(path, 'manifest.json'), 'w', encoding='utf-8'), ensure_ascii=False)


class ImportIntoContestTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        temporary = tempfile.mkdtemp()
        old = problem_data_storage._location
        for attribute in ('base_location', 'location'):
            problem_data_storage.__dict__.pop(attribute, None)
        problem_data_storage._location = temporary

        def restore():
            problem_data_storage._location = old
            for attribute in ('base_location', 'location'):
                problem_data_storage.__dict__.pop(attribute, None)
            shutil.rmtree(temporary, ignore_errors=True)
        self.addCleanup(restore)
        self.build = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.build, True)
        create_user('jury1', is_superuser=True)
        start = timezone.now() + timedelta(days=30)
        self.contest = Contest.objects.create(key='monthly209901', name='Олимпиада', start_time=start,
                                              end_time=start + timedelta(hours=3), is_visible=False)

    def run_import(self, *only):
        out = io.StringIO()
        args = [self.build, '--public', '--author', 'jury1']
        if only:
            args += ['--only'] + list(only)
        call_command('import_problemset', *args, stdout=out)
        return out.getvalue()

    def test_problems_stay_hidden_and_the_contest_opens_when_complete(self):
        write_problem(self.build, 'a', contest='monthly209901', order=2, contest_size=2, editorial='Разбор A')
        write_problem(self.build, 'b', contest='monthly209901', order=1, contest_size=2)
        self.run_import('a')
        self.contest.refresh_from_db()
        self.assertFalse(self.contest.is_visible)
        a = Problem.objects.get(name='Задача a')
        self.assertFalse(a.is_public)
        self.assertEqual(ContestProblem.objects.get(contest=self.contest, problem=a).order, 2)

        output = self.run_import()
        self.contest.refresh_from_db()
        self.assertTrue(self.contest.is_visible)
        self.assertIn('shown now', output)
        b = Problem.objects.get(name='Задача b')
        self.assertFalse(b.is_public)
        self.assertEqual(list(self.contest.contest_problems.order_by('order').values_list('problem__name', flat=True)),
                         ['Задача b', 'Задача a'])

    def test_editorial_waits_for_the_end_of_the_contest(self):
        write_problem(self.build, 'a', contest='monthly209901', order=1, contest_size=7, editorial='Разбор A')
        self.run_import()
        solution = Solution.objects.get(problem__name='Задача a')
        self.assertEqual(solution.publish_on, self.contest.end_time)
        self.assertEqual(solution.content, 'Разбор A')
        self.assertFalse(solution.is_accessible_by(create_user('student')))

    def test_problem_of_a_missing_contest_is_not_added(self):
        write_problem(self.build, 'a', contest='monthly209912', order=1, contest_size=7)
        output = self.run_import()
        self.assertIn('does not exist yet', output)
        self.assertFalse(Problem.objects.filter(name='Задача a').exists())

    def test_ordinary_problem_is_still_public_with_editorial_at_once(self):
        write_problem(self.build, 'c', editorial='Разбор C')
        self.run_import()
        problem = Problem.objects.get(name='Задача c')
        self.assertTrue(problem.is_public)
        self.assertFalse(problem.contests.exists())
        self.assertLessEqual(problem.solution.publish_on, timezone.now())

    def test_second_import_changes_nothing(self):
        write_problem(self.build, 'a', contest='monthly209901', order=1, contest_size=7, editorial='Разбор A')
        self.run_import()
        self.run_import()
        self.assertEqual(Problem.objects.filter(name='Задача a').count(), 1)
        self.assertEqual(ContestProblem.objects.filter(contest=self.contest).count(), 1)
        self.assertEqual(Solution.objects.count(), 1)

    def test_topics_found_by_full_name_and_long_names_fit(self):
        ProblemType.objects.update_or_create(name='DP', defaults={'full_name': 'Динамическое программирование'})
        write_problem(self.build, 'dp', types=['Динамическое программирование', 'Очень длинное название темы'])
        self.run_import()
        problem = Problem.objects.get(name='Задача dp')
        self.assertEqual(sorted(problem.types.values_list('name', flat=True)), ['DP', 'Очень длинное назван'])
        self.assertEqual(problem.types.get(name='Очень длинное назван').full_name, 'Очень длинное название темы')
        self.run_import()
        self.assertEqual(ProblemType.objects.filter(full_name='Очень длинное название темы').count(), 1)


@needs_files('problemsets/monthly202612')
class MonthlySetsTest(TestCase):
    """Every problemsets/monthly<YYYYMM> folder fills the olympiad of that month: 7 problems, easiest first."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        sets = sorted(d for d in os.listdir(base) if d.startswith('monthly'))
        self.assertIn('monthly202612', sets)
        names = set()
        for name in sets:
            root = os.path.join(base, name)
            self.assertTrue(os.path.exists(os.path.join(root, 'build.py')), name)
            metas = []
            for folder in sorted(os.listdir(root)):
                path = os.path.join(root, folder, 'problem.json')
                if not os.path.exists(path):
                    continue
                meta = json.load(open(path, encoding='utf-8'))
                metas.append(meta)
                where = '%s/%s' % (name, folder)
                for needed in ('statement.md', 'editorial.md', 'sol.cpp', 'gen.py'):
                    self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (where, needed))
                brute = [os.path.join(root, folder, 'brute' + ext) for ext in ('.py', '.cpp')]
                self.assertTrue(any(os.path.exists(path) for path in brute), where)
                self.assertEqual(100 % len(meta['tests']), 0, where)
                self.assertNotIn(meta['name'], names, where)
                names.add(meta['name'])
            self.assertEqual(len(metas), 7, name)
            self.assertEqual({m['contest'] for m in metas}, {name}, name)
            self.assertEqual(sorted(m['order'] for m in metas), list(range(1, 8)), name)
            self.assertTrue(all(m['contest_size'] == 7 for m in metas), name)
            by_order = sorted(metas, key=lambda m: m['order'])
            self.assertEqual([m['difficulty'] for m in by_order], sorted(m['difficulty'] for m in metas), name)


class ImportTranslationsTest(TestCase):
    """Statements in Kyrgyz and English come with the problem and open in those languages."""
    fixtures = ['language_small.json']
    setUp = ImportIntoContestTest.setUp
    run_import = ImportIntoContestTest.run_import

    def test_translations_are_imported(self):
        write_problem(self.build, 'tr', translations={
            'ky': {'name': 'Эки сан', 'description': 'Эки санды кошуңуз.'},
            'en': {'name': 'Two Numbers', 'description': 'Add two numbers.'}})
        self.run_import()
        problem = Problem.objects.get(name='Задача tr')
        self.assertEqual(dict(problem.translations.values_list('language', 'name')),
                         {'ky': 'Эки сан', 'en': 'Two Numbers'})
        problem.is_public = True
        problem.save()
        for language, name, text in (('ky', 'Эки сан', 'Эки санды кошуңуз.'), ('en', 'Two Numbers', 'Add two numbers.'),
                                     ('ru', 'Задача tr', 'Сложите два числа.')):
            self.client.cookies['django_language'] = language
            page = self.client.get('/problem/%s' % problem.code).content.decode()
            self.assertIn(name, page, msg=language)
            self.assertIn(text, page, msg=language)

    def test_without_translations(self):
        write_problem(self.build, 'plain')
        self.run_import()
        self.assertFalse(Problem.objects.get(name='Задача plain').translations.exists())


@needs_files('problemsets/hard2026')
class HardSetTest(TestCase):
    """problemsets/hard2026: four hard problems, each with statements in Russian, Kyrgyz and English."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        root = os.path.join(base, 'hard2026')
        folders = sorted(f for f in os.listdir(root) if os.path.exists(os.path.join(root, f, 'problem.json')))
        self.assertEqual(folders, ['caravans', 'kayles', 'rivals', 'squares'])
        others = set()
        for name in os.listdir(base):
            if name == 'hard2026' or not os.path.isdir(os.path.join(base, name)):
                continue
            for folder in os.listdir(os.path.join(base, name)):
                path = os.path.join(base, name, folder, 'problem.json')
                if os.path.exists(path):
                    others.add(json.load(open(path, encoding='utf-8'))['name'])
        for folder in folders:
            meta = json.load(open(os.path.join(root, folder, 'problem.json'), encoding='utf-8'))
            for needed in ('statement.md', 'statement.ky.md', 'statement.en.md', 'editorial.md', 'sol.cpp', 'gen.py',
                           'brute.py'):
                self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (folder, needed))
            self.assertTrue(meta['name_ky'] and meta['name_en'], folder)
            self.assertNotIn(meta['name'], others, folder)
            self.assertNotIn('contest', meta, folder)
            self.assertEqual(100 % len(meta['tests']), 0, folder)
            self.assertGreaterEqual(meta['difficulty'], 90, folder)
            samples = sorted(os.listdir(os.path.join(root, folder, 'samples')))
            for language in ('', '.ky', '.en'):
                text = open(os.path.join(root, folder, 'statement%s.md' % language), encoding='utf-8').read()
                for sample in samples:
                    if sample.endswith('.in'):
                        self.assertIn('{{sample %s}}' % sample[:-3], text, '%s%s' % (folder, language))


@needs_files('problemsets/graph2026')
class GraphSetTest(TestCase):
    """problemsets/graph2026: four graph problems of growing difficulty, statements in Russian, Kyrgyz and English."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        root = os.path.join(base, 'graph2026')
        folders = sorted(f for f in os.listdir(root) if os.path.exists(os.path.join(root, f, 'problem.json')))
        self.assertEqual(folders, ['lights', 'oneway', 'paths', 'vouchers'])
        others = set()
        for name in os.listdir(base):
            if name == 'graph2026' or not os.path.isdir(os.path.join(base, name)):
                continue
            for folder in os.listdir(os.path.join(base, name)):
                path = os.path.join(base, name, folder, 'problem.json')
                if os.path.exists(path):
                    others.add(json.load(open(path, encoding='utf-8'))['name'])
            names = os.path.join(base, name, 'names.txt')
            if os.path.exists(names):
                others.update(line.rstrip('\n').split('\t')[-1] for line in open(names, encoding='utf-8') if line.strip())
        difficulties = []
        for folder in folders:
            meta = json.load(open(os.path.join(root, folder, 'problem.json'), encoding='utf-8'))
            for needed in ('statement.md', 'statement.ky.md', 'statement.en.md', 'editorial.md', 'sol.cpp', 'gen.py',
                           'brute.py'):
                self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (folder, needed))
            self.assertTrue(meta['name_ky'] and meta['name_en'], folder)
            self.assertNotIn(meta['name'], others, folder)
            self.assertNotIn('contest', meta, folder)
            self.assertIn('Графы', meta['types'], folder)
            self.assertEqual(100 % len(meta['tests']), 0, folder)
            difficulties.append(meta['difficulty'])
            samples = sorted(os.listdir(os.path.join(root, folder, 'samples')))
            for language in ('', '.ky', '.en'):
                text = open(os.path.join(root, folder, 'statement%s.md' % language), encoding='utf-8').read()
                for sample in samples:
                    if sample.endswith('.in'):
                        self.assertIn('{{sample %s}}' % sample[:-3], text, '%s%s' % (folder, language))
        self.assertEqual(len(set(difficulties)), 4)

    def test_in_auto_deploy(self):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'server',
                              'autodeploy.sh')
        self.assertIn('-name build.py', open(script, encoding='utf-8').read())


@needs_files('problemsets/numgraph2026')
class NumGraphSetTest(TestCase):
    """problemsets/numgraph2026: hard problems on graphs and number theory, statements in Russian, Kyrgyz and English."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        root = os.path.join(base, 'numgraph2026')
        folders = sorted(f for f in os.listdir(root) if os.path.exists(os.path.join(root, f, 'problem.json')))
        self.assertEqual(folders, ['checkpoints', 'gcdtable', 'lcmsum', 'stages'])
        others = set()
        for name in os.listdir(base):
            if name == 'numgraph2026' or not os.path.isdir(os.path.join(base, name)):
                continue
            for folder in os.listdir(os.path.join(base, name)):
                path = os.path.join(base, name, folder, 'problem.json')
                if os.path.exists(path):
                    others.add(json.load(open(path, encoding='utf-8'))['name'])
            names = os.path.join(base, name, 'names.txt')
            if os.path.exists(names):
                others.update(line.rstrip('\n').split('\t')[-1] for line in open(names, encoding='utf-8') if line.strip())
        difficulties, topics = [], set()
        for folder in folders:
            meta = json.load(open(os.path.join(root, folder, 'problem.json'), encoding='utf-8'))
            for needed in ('statement.md', 'statement.ky.md', 'statement.en.md', 'editorial.md', 'sol.cpp', 'gen.py',
                           'brute.py'):
                self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (folder, needed))
            self.assertTrue(meta['name_ky'] and meta['name_en'], folder)
            self.assertNotIn(meta['name'], others, folder)
            self.assertNotIn('contest', meta, folder)
            self.assertGreaterEqual(meta['difficulty'], 70, folder)
            self.assertEqual(100 % len(meta['tests']), 0, folder)
            topics.update(meta['types'])
            difficulties.append(meta['difficulty'])
            samples = sorted(os.listdir(os.path.join(root, folder, 'samples')))
            for language in ('', '.ky', '.en'):
                text = open(os.path.join(root, folder, 'statement%s.md' % language), encoding='utf-8').read()
                for sample in samples:
                    if sample.endswith('.in'):
                        self.assertIn('{{sample %s}}' % sample[:-3], text, '%s%s' % (folder, language))
        self.assertEqual(len(set(difficulties)), 4)
        self.assertIn('Графы', topics)
        self.assertIn('Теория чисел', topics)

    def test_in_auto_deploy(self):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'server',
                              'autodeploy.sh')
        self.assertIn('-name build.py', open(script, encoding='utf-8').read())


@needs_files('problemsets/combgame2026')
class CombGameSetTest(TestCase):
    """problemsets/combgame2026: hard problems on combinatorics and game theory, statements in Russian, Kyrgyz and
    English."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        root = os.path.join(base, 'combgame2026')
        folders = sorted(f for f in os.listdir(root) if os.path.exists(os.path.join(root, f, 'problem.json')))
        self.assertEqual(folders, ['concert', 'cycles', 'mnim', 'sheep'])
        others = set()
        for name in os.listdir(base):
            if name == 'combgame2026' or not os.path.isdir(os.path.join(base, name)):
                continue
            for folder in os.listdir(os.path.join(base, name)):
                path = os.path.join(base, name, folder, 'problem.json')
                if os.path.exists(path):
                    others.add(json.load(open(path, encoding='utf-8'))['name'])
            names = os.path.join(base, name, 'names.txt')
            if os.path.exists(names):
                others.update(line.rstrip('\n').split('\t')[-1] for line in open(names, encoding='utf-8') if line.strip())
        difficulties, topics = [], set()
        for folder in folders:
            meta = json.load(open(os.path.join(root, folder, 'problem.json'), encoding='utf-8'))
            for needed in ('statement.md', 'statement.ky.md', 'statement.en.md', 'editorial.md', 'sol.cpp', 'gen.py',
                           'brute.py'):
                self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (folder, needed))
            self.assertTrue(meta['name_ky'] and meta['name_en'], folder)
            self.assertNotIn(meta['name'], others, folder)
            self.assertNotIn('contest', meta, folder)
            self.assertGreaterEqual(meta['difficulty'], 70, folder)
            self.assertEqual(100 % len(meta['tests']), 0, folder)
            topics.update(meta['types'])
            difficulties.append(meta['difficulty'])
            samples = sorted(os.listdir(os.path.join(root, folder, 'samples')))
            for language in ('', '.ky', '.en'):
                text = open(os.path.join(root, folder, 'statement%s.md' % language), encoding='utf-8').read()
                for sample in samples:
                    if sample.endswith('.in'):
                        self.assertIn('{{sample %s}}' % sample[:-3], text, '%s%s' % (folder, language))
        self.assertEqual(len(set(difficulties)), 4)
        self.assertIn('Комбинаторика', topics)
        self.assertIn('Теория игр', topics)

    def test_in_auto_deploy(self):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'server',
                              'autodeploy.sh')
        self.assertIn('-name build.py', open(script, encoding='utf-8').read())


class MixSetTest(TestCase):
    """problemsets/mix2026: two problems on different topics, statements in Russian, Kyrgyz and English."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        root = os.path.join(base, 'mix2026')
        folders = sorted(f for f in os.listdir(root) if os.path.exists(os.path.join(root, f, 'problem.json')))
        self.assertEqual(folders, ['shyrdak', 'tandyr'])
        others = set()
        for name in os.listdir(base):
            if name == 'mix2026' or not os.path.isdir(os.path.join(base, name)):
                continue
            for folder in os.listdir(os.path.join(base, name)):
                path = os.path.join(base, name, folder, 'problem.json')
                if os.path.exists(path):
                    others.add(json.load(open(path, encoding='utf-8'))['name'])
            names = os.path.join(base, name, 'names.txt')
            if os.path.exists(names):
                others.update(line.rstrip('\n').split('\t')[-1] for line in open(names, encoding='utf-8') if line.strip())
        difficulties, topics = [], set()
        for folder in folders:
            meta = json.load(open(os.path.join(root, folder, 'problem.json'), encoding='utf-8'))
            for needed in ('statement.md', 'statement.ky.md', 'statement.en.md', 'editorial.md', 'sol.cpp', 'gen.py',
                           'brute.py'):
                self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (folder, needed))
            self.assertTrue(meta['name_ky'] and meta['name_en'], folder)
            self.assertNotIn(meta['name'], others, folder)
            self.assertNotIn('contest', meta, folder)
            self.assertEqual(100 % len(meta['tests']), 0, folder)
            topics.update(meta['types'])
            difficulties.append(meta['difficulty'])
            samples = sorted(os.listdir(os.path.join(root, folder, 'samples')))
            for language in ('', '.ky', '.en'):
                text = open(os.path.join(root, folder, 'statement%s.md' % language), encoding='utf-8').read()
                for sample in samples:
                    if sample.endswith('.in'):
                        self.assertIn('{{sample %s}}' % sample[:-3], text, '%s%s' % (folder, language))
        self.assertEqual(len(set(difficulties)), 2)
        self.assertGreaterEqual(len(topics), 2)

    def test_in_auto_deploy(self):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertTrue(os.path.exists(os.path.join(base, 'problemsets', 'mix2026', 'build.py')))
        script = open(os.path.join(base, 'scripts', 'server', 'autodeploy.sh'), encoding='utf-8').read()
        self.assertIn('-name build.py', script)


@needs_files('problemsets/dpstr2026')
class DpStrSetTest(TestCase):
    """problemsets/dpstr2026: two problems on dynamic programming and two on strings, statements in Russian, Kyrgyz
    and English."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        root = os.path.join(base, 'dpstr2026')
        folders = sorted(f for f in os.listdir(root) if os.path.exists(os.path.join(root, f, 'problem.json')))
        self.assertEqual(folders, ['bazaars', 'pieces', 'transfer', 'typo'])
        others = set()
        for name in os.listdir(base):
            if name == 'dpstr2026' or not os.path.isdir(os.path.join(base, name)):
                continue
            for folder in os.listdir(os.path.join(base, name)):
                path = os.path.join(base, name, folder, 'problem.json')
                if os.path.exists(path):
                    others.add(json.load(open(path, encoding='utf-8'))['name'])
            names = os.path.join(base, name, 'names.txt')
            if os.path.exists(names):
                others.update(line.rstrip('\n').split('\t')[-1] for line in open(names, encoding='utf-8') if line.strip())
        difficulties, dp, strings = [], 0, 0
        for folder in folders:
            meta = json.load(open(os.path.join(root, folder, 'problem.json'), encoding='utf-8'))
            for needed in ('statement.md', 'statement.ky.md', 'statement.en.md', 'editorial.md', 'sol.cpp', 'gen.py',
                           'brute.py'):
                self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (folder, needed))
            self.assertTrue(meta['name_ky'] and meta['name_en'], folder)
            self.assertNotIn(meta['name'], others, folder)
            self.assertNotIn('contest', meta, folder)
            self.assertEqual(100 % len(meta['tests']), 0, folder)
            dp += 'DP' in meta['types']
            strings += 'Строки' in meta['types']
            difficulties.append(meta['difficulty'])
            samples = sorted(os.listdir(os.path.join(root, folder, 'samples')))
            for language in ('', '.ky', '.en'):
                text = open(os.path.join(root, folder, 'statement%s.md' % language), encoding='utf-8').read()
                for sample in samples:
                    if sample.endswith('.in'):
                        self.assertIn('{{sample %s}}' % sample[:-3], text, '%s%s' % (folder, language))
        self.assertEqual(len(set(difficulties)), 4)
        self.assertEqual((dp, strings), (2, 2))

    def test_in_auto_deploy(self):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'server',
                              'autodeploy.sh')
        self.assertIn('-name build.py', open(script, encoding='utf-8').read())


@needs_files('problemsets/winter2026')
class WinterSetTest(TestCase):
    """problemsets/winter2026: four problems of different difficulty (greedy on a ring, a binary trie, a convex hull
    with Pick's theorem, a Kruskal reconstruction tree), statements in Russian, Kyrgyz and English."""

    def test_manifests(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'problemsets')
        root = os.path.join(base, 'winter2026')
        folders = sorted(f for f in os.listdir(root) if os.path.exists(os.path.join(root, f, 'problem.json')))
        self.assertEqual(folders, ['garland', 'pasture', 'radios', 'snow'])
        others = set()
        for name in os.listdir(base):
            if name == 'winter2026' or not os.path.isdir(os.path.join(base, name)):
                continue
            for folder in os.listdir(os.path.join(base, name)):
                path = os.path.join(base, name, folder, 'problem.json')
                if os.path.exists(path):
                    others.add(json.load(open(path, encoding='utf-8'))['name'])
            names = os.path.join(base, name, 'names.txt')
            if os.path.exists(names):
                others.update(line.rstrip('\n').split('\t')[-1] for line in open(names, encoding='utf-8') if line.strip())
        difficulties, types = [], set()
        for folder in folders:
            meta = json.load(open(os.path.join(root, folder, 'problem.json'), encoding='utf-8'))
            for needed in ('statement.md', 'statement.ky.md', 'statement.en.md', 'editorial.md', 'sol.cpp', 'gen.py',
                           'brute.py'):
                self.assertTrue(os.path.exists(os.path.join(root, folder, needed)), '%s: %s' % (folder, needed))
            self.assertTrue(meta['name_ky'] and meta['name_en'], folder)
            self.assertNotIn(meta['name'], others, folder)
            self.assertNotIn('contest', meta, folder)
            self.assertEqual(100 % len(meta['tests']), 0, folder)
            self.assertTrue(meta.get('stress') and meta.get('brute_tests'), folder)
            types.update(meta['types'])
            difficulties.append(meta['difficulty'])
            samples = sorted(os.listdir(os.path.join(root, folder, 'samples')))
            for language in ('', '.ky', '.en'):
                text = open(os.path.join(root, folder, 'statement%s.md' % language), encoding='utf-8').read()
                for sample in samples:
                    if sample.endswith('.in'):
                        self.assertIn('{{sample %s}}' % sample[:-3], text, '%s%s' % (folder, language))
        self.assertEqual(len(set(difficulties)), 4)
        self.assertLessEqual({'Геометрия', 'Графы', 'Битовые операции', 'Жадные'}, types)

    def test_in_auto_deploy(self):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'server',
                              'autodeploy.sh')
        self.assertIn('-name build.py', open(script, encoding='utf-8').read())
