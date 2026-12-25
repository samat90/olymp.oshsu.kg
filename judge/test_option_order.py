import importlib
import os
import re
import shutil
import tempfile
from collections import Counter
from io import StringIO
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.urls import reverse

from judge.management.commands.load_courses import read_folder, test_orders
from judge.models import Course, CourseAttempt, CourseBlock, CourseOption, CourseQuestion, Quiz
from judge.models.quiz import Option as QuizOption, Question as QuizQuestion
from judge.models.tests.util import create_user, needs_files
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import course_logic as logic
from judge.utils.option_order import block_orders, shuffled

COURSES = os.path.join(settings.BASE_DIR, 'scripts', 'content', 'courses')
PLACE_WORDS = re.compile(
    r'(перв|втор|трет|четв[её]рт|последн)\w*\s+(вариант|случа|услови|задач|функци|запис|порядок|утвержден)'
    r'|вариант\w*\s+(перв|втор|трет|четв)\w*\b(?! (действи|шаг))|(первые|последние) (два|две|три)'
    r'|\b(в|во) (первом|втором|третьем|четв[её]ртом|последнем) (варианте|случае)', re.I)


def migration():
    return importlib.import_module('judge.migrations.0253_spread_right_answers')


def ready_made_tests():
    """(course folder, [question specs], their new option orders) for every test of every ready-made course."""
    for name in sorted(os.listdir(COURSES)):
        folder = os.path.join(COURSES, name)
        if not os.path.isfile(os.path.join(folder, 'course.py')):
            continue
        meta, modules = read_folder(folder)
        for module in modules:
            for lesson in module['lessons']:
                for block in lesson['blocks']:
                    if block['type'] == 'test':
                        yield name, block['questions'], test_orders(block['questions'], meta.get('lang', 'python'))


def single_test(n, options=4, right=0):
    return [('single', 'Вопрос %d?' % i, ['ответ %d.%d' % (i, j) for j in range(options)], {right}) for i in range(n)]


class BlockOrderTests(CourseBase):
    def test_right_answers_are_spread_evenly_in_one_test(self):
        orders = block_orders(single_test(8))
        places = Counter(order.index(0) for order in orders)
        self.assertEqual(sorted(places.values()), [2, 2, 2, 2])
        for order in orders:
            self.assertEqual(sorted(order), [0, 1, 2, 3])
        self.assertEqual(block_orders(single_test(8)), orders)

    def test_short_tests_do_not_repeat_one_place(self):
        for n in (2, 3, 4):
            places = [order.index(0) for order in block_orders(single_test(n))]
            self.assertEqual(len(set(places)), n)

    def test_multi_and_text_questions(self):
        orders = block_orders([('multi', 'Какие?', ['a', 'b', 'c', 'd'], {0, 1}), ('number', 'Сколько?', ['5'], {0}),
                               ('text', 'Как?', ['так', 'этак'], {0, 1})])
        self.assertEqual(sorted(orders[0]), [0, 1, 2, 3])
        self.assertEqual(orders[1:], [None, None])

    def test_learner_order_is_fixed_per_learner(self):
        items = list(range(10))
        self.assertEqual(shuffled(items, 'a:1'), shuffled(items, 'a:1'))
        self.assertNotEqual(shuffled(items, 'a:1'), shuffled(items, 'b:1'))
        self.assertEqual(sorted(shuffled(items, 'a:1')), items)


class ReadyMadeContentTests(CourseBase):
    @needs_files('scripts/content/courses/python/course.py')
    def test_right_answers_are_spread_in_every_course(self):
        places = {}
        for name, questions, orders in ready_made_tests():
            block = Counter()
            for q, order in zip(questions, orders):
                if q.get('type', 'single') == 'single' and len(q['options']) == 4:
                    place = order.index(q['answer'])
                    block[place] += 1
                    places.setdefault(name, Counter())[place] += 1
            if sum(block.values()) >= 4:
                self.assertLessEqual(max(block.values()) / sum(block.values()), 0.5, (name, questions[0]['text']))
        self.assertGreaterEqual(len(places), 10)
        for name, counts in places.items():
            total = sum(counts.values())
            for place in range(4):
                self.assertGreaterEqual(counts[place] / total, 0.15, (name, place, counts))
                self.assertLessEqual(counts[place] / total, 0.35, (name, place, counts))

    def test_explanations_do_not_name_option_places(self):
        for name, questions, _ in ready_made_tests():
            for q in questions:
                # «Что выведет программа?» explains the code («первая функция»), not the options.
                if q.get('type', 'single') in ('single', 'multi') and not q['text'].startswith('Что выведет'):
                    self.assertIsNone(PLACE_WORDS.search(q['expl']), (name, q['text'], q['expl']))


class LoaderTests(CourseBase):
    def write(self, root, version, intro):
        folder = os.path.join(root, 'demo')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'course.py'), 'w', encoding='utf-8') as f:
            f.write("META = {'key': 'demo', 'title': 'Демо', 'version': %d, 'lang': 'python'}\n" % version)
        questions = ', '.join("Q('Вопрос %d?', ['верно %d', 'нет %d', 'мимо %d', 'другое %d'], 0, 'п')" % ((i,) * 5)
                              for i in range(8))
        with open(os.path.join(folder, 'm01.py'), 'w', encoding='utf-8') as f:
            f.write("MODULE = module('Модуль', pair('Урок', %r, '- a', [%s]))\n" % (intro, questions))

    def test_loader_mixes_options_and_a_refresh_keeps_them(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        shutil.copy(os.path.join(COURSES, '_dsl.py'), root)
        create_user(username='samat1')
        self.write(root, 1, 'Текст')
        call_command('load_courses', dir=root, stdout=StringIO())
        course = Course.objects.get(key='demo')
        places = Counter(o.order for o in CourseOption.objects.filter(question__block__lesson__course=course,
                                                                      is_correct=True))
        self.assertEqual(sorted(places.values()), [2, 2, 2, 2])
        ids = list(CourseOption.objects.order_by('id').values_list('id', 'order'))
        self.write(root, 2, 'Новый текст')
        out = StringIO()
        call_command('load_courses', dir=root, stdout=out)
        self.assertIn('refreshed to version 2', out.getvalue())
        self.assertEqual(list(CourseOption.objects.order_by('id').values_list('id', 'order')), ids)


class MigrationTests(CourseBase):
    def make_test(self, course, count=6):
        lesson = add_lesson(course)
        block = add_block(lesson, CourseBlock.TEST)
        for i in range(count):
            question = CourseQuestion.objects.create(block=block, type=CourseQuestion.SINGLE, order=i,
                                                     text='Вопрос %d?' % i, explanation='Пояснение')
            for j, text in enumerate(['верно', 'нет', 'мимо', 'другое']):
                CourseOption.objects.create(question=question, order=j, text='%s %d' % (text, i), is_correct=j == 0)
        return block

    def test_options_move_and_attempts_still_match(self):
        course = make_course(self.teacher)
        block = self.make_test(course, 8)
        enrollment = self.enroll(course)
        answers = {str(q.id): q.options.get(is_correct=True).id for q in block.questions.all()}
        CourseAttempt.objects.create(enrollment=enrollment, block=block, answers=answers, score=8, total=8)
        ids = set(CourseOption.objects.values_list('id', flat=True))
        old = block.questions.first()
        fix = ('Первый вариант верен.', 'Вариант с `return x;` верен.')
        CourseQuestion.objects.filter(id=old.id).update(explanation=fix[0])
        with mock.patch.object(migration(), 'EXPLANATIONS', (fix,)):
            migration().forwards(apps, None)
        self.assertEqual(set(CourseOption.objects.values_list('id', flat=True)), ids)
        places = Counter(CourseOption.objects.filter(is_correct=True).values_list('order', flat=True))
        self.assertEqual(sorted(places.values()), [2, 2, 2, 2])
        for question in block.questions.all():
            self.assertEqual(sorted(question.options.values_list('order', flat=True)), [0, 1, 2, 3])
        self.assertEqual(logic.grade_test(block, answers)[0], 8)
        old.refresh_from_db()
        self.assertEqual(old.explanation, fix[1])
        # a second run changes nothing
        before = list(CourseOption.objects.order_by('id').values_list('id', 'order'))
        migration().forwards(apps, None)
        self.assertEqual(list(CourseOption.objects.order_by('id').values_list('id', 'order')), before)

    def test_seminar_quiz_answers_are_spread(self):
        quiz = Quiz.objects.create(author=self.teacher.profile, title='Семинар', key='1pgfekqp')
        for i in range(8):
            question = QuizQuestion.objects.create(quiz=quiz, order=i, type='single', text='Суроо %d?' % i)
            for j in range(4):
                QuizOption.objects.create(question=question, order=j, text='жооп %d.%d' % (i, j), is_correct=j == 1)
        migration().forwards(apps, None)
        right = QuizOption.objects.filter(question__quiz=quiz, is_correct=True)
        places = Counter(right.values_list('order', flat=True))
        self.assertEqual(sorted(places.values()), [2, 2, 2, 2])


class LearnerPageTests(CourseBase):
    def test_shuffle_rule_mixes_options_for_each_learner(self):
        course = make_course(self.teacher)
        block = MigrationTests.make_test(self, course, 6)
        stored = {q.id: list(q.options.values_list('id', flat=True)) for q in block.questions.all()}
        plain = logic.test_questions(block)
        self.assertEqual({q.id: [o.id for o in q.shown_options] for q in plain}, stored)
        first = logic.test_questions(block, True, 1)
        again = logic.test_questions(block, True, 1)
        other = logic.test_questions(block, True, 2)
        shown = {q.id: [o.id for o in q.shown_options] for q in first}
        self.assertEqual(shown, {q.id: [o.id for o in q.shown_options] for q in again})
        self.assertNotEqual(shown, {q.id: [o.id for o in q.shown_options] for q in other})
        for question_id, ids in shown.items():
            self.assertEqual(sorted(ids), sorted(stored[question_id]))

    def test_lesson_page_shows_options_in_shown_order(self):
        course = make_course(self.teacher, options={'shuffle': True})
        block = MigrationTests.make_test(self, course, 3)
        enrollment = self.enroll(course)
        page = self.login(self.student).get(reverse('course_lesson', kwargs={'key': course.key,
                                                                             'lesson_id': block.lesson_id}))
        self.assertEqual(page.status_code, 200)
        body = page.content.decode()
        for question in logic.test_questions(block, True, enrollment.id):
            positions = [body.index('value="%d"' % o.id) for o in question.shown_options]
            self.assertEqual(positions, sorted(positions))
