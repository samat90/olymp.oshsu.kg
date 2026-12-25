"""Detailed problem topics: the topics themselves, the "any or all" filter, links in the list, the teacher form,
the suggestions from names and statements, and the migration that adds topics without removing any."""
import importlib

from django.apps import apps
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models import Problem, ProblemType
from judge.models.tests.util import create_problem, needs_files
from judge.utils import teacher_problems as logic
from judge.utils.topic_rules import DETAILED_TOPICS, suggest_topics

migration = importlib.import_module('judge.migrations.0221_detailed_topics')


class SuggestTopicsTest(SimpleTestCase):
    def test_methods_named_in_the_statement(self):
        self.assertEqual(suggest_topics('Остров', 'Посчитайте компоненты связности. Подойдёт поиск в ширину.'),
                         ['Обход графа'])
        self.assertEqual(suggest_topics('Дороги', 'Используйте алгоритм Дейкстры.'), ['Кратчайшие пути'])
        self.assertEqual(suggest_topics('Специи', 'Смесь задана битовой маской.'), ['Битовые операции'])
        self.assertEqual(suggest_topics('Шырдак', 'Сравните подстроки по хешу.'), ['Хеши строк'])
        self.assertEqual(suggest_topics('Отрезок', 'Это решается двумя указателями.'), ['Два указателя'])

    def test_name_only_words(self):
        self.assertEqual(suggest_topics('Дерево отрезков', ''), ['Деревья'])
        self.assertEqual(suggest_topics('Правильные скобки', ''), ['Стек и очередь'])
        self.assertEqual(suggest_topics('Все перестановки', ''), ['Перебор'])

    def test_words_that_only_look_alike(self):
        self.assertEqual(suggest_topics('Деревня у реки', 'В деревне растёт старое дерево.'), [])
        self.assertEqual(suggest_topics('Битва на перевале', ''), [])
        self.assertEqual(suggest_topics('Очередь за кымызом', 'Люди стоят в очереди.'), [])
        self.assertEqual(suggest_topics('Окно', 'Стекло разбито, нужно 64-битное число.'), [])
        self.assertEqual(suggest_topics('Запросы', 'Настоящий запрос: l = (x xor last) mod n.'), [])

    def test_order_follows_the_list(self):
        found = suggest_topics('Стек', 'Нужна рекурсия и битовые операции.')
        keys = [key for key, _ in DETAILED_TOPICS]
        self.assertEqual(found, sorted(found, key=keys.index))
        self.assertEqual(set(found), {'Перебор', 'Битовые операции', 'Стек и очередь'})


class TopicListTest(TestCase):
    def test_migration_keeps_the_same_list(self):
        self.assertEqual(tuple(migration.TOPICS), tuple(DETAILED_TOPICS))

    def test_every_topic_fits_and_exists(self):
        for key, full_name in DETAILED_TOPICS:
            self.assertLessEqual(len(key), 20)
            self.assertEqual(ProblemType.objects.get(name=key).full_name, full_name)

    def test_teacher_form_offers_the_full_list(self):
        from judge.views.teacher_problems import topic_choices
        keys = [key for key, _ in topic_choices()]
        self.assertIn('Графы', keys)
        for key, _ in DETAILED_TOPICS:
            self.assertIn(key, logic.TOPICS)
            self.assertIn(key, keys)


class TopicMigrationTest(TestCase):
    def test_only_adds(self):
        problem = create_problem('maze1', name='Лабиринт', is_public=True, types=('Графы',))
        plain = create_problem('plain1', name='Сумма', is_public=True, types=('Математика',))
        migration.add_topics(apps, None)
        migration.add_topics(apps, None)  # a second run changes nothing
        self.assertEqual(sorted(problem.types.values_list('name', flat=True)), ['Графы', 'Обход графа'])
        self.assertEqual(list(plain.types.values_list('name', flat=True)), ['Математика'])
        self.assertEqual(ProblemType.objects.filter(name='Обход графа').count(), 1)

    @needs_files('scripts/content/assign_topics.py')
    def test_script_plan_adds_only_missing(self):
        from scripts.content.assign_topics import plan
        create_problem('maze2', name='Лабиринт', is_public=True, types=('Графы', 'Обход графа'))
        create_problem('stack2', name='Стек', is_public=True, types=('Структуры данных',))
        types = {t.name: t for t in ProblemType.objects.all()}
        changes = plan(Problem.objects.prefetch_related('types').order_by('code'), types)
        self.assertEqual({p.code: [t.name for t in new] for p, new in changes.items()},
                         {'stack2': ['Стек и очередь']})


@override_settings(LANGUAGE_CODE='ru')
class TopicFilterTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        create_problem('both1', name='Обе темы', is_public=True, types=('Графы', 'DP'))
        create_problem('graph1', name='Только графы', is_public=True, types=('Графы',))
        create_problem('dp1', name='Только динамика', is_public=True, types=('DP',))
        self.graphs = ProblemType.objects.get(name='Графы').id
        self.dp = ProblemType.objects.get(name='DP').id

    def codes(self, **params):
        response = self.client.get(reverse('problem_list'), {'type': [self.graphs, self.dp], **params})
        return sorted(p.code for p in response.context['problems'])

    def test_any_of_the_chosen(self):
        self.assertEqual(self.codes(), ['both1', 'dp1', 'graph1'])
        self.assertEqual(self.codes(types_mode='any'), ['both1', 'dp1', 'graph1'])

    def test_all_of_the_chosen(self):
        self.assertEqual(self.codes(types_mode='all'), ['both1'])

    def test_topics_are_links_and_the_filter_is_always_there(self):
        page = self.client.get(reverse('problem_list')).content.decode()
        self.assertIn('href="%s?type=%d"' % (reverse('problem_list'), self.graphs), page)
        self.assertIn('id="types"', page)
        self.assertIn('name="types_mode" value="all"', page)
        self.assertNotIn('id="show_types"', page)

    def test_chosen_topic_opens_the_filters(self):
        page = self.client.get(reverse('problem_list'), {'type': self.dp, 'types_mode': 'all'}).content.decode()
        self.assertIn('filter-more open', page)
        self.assertIn('value="all" checked', page)
