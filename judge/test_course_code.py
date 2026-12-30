"""Course tasks checked by hidden tests: the harness, grading, tries, variants, the editor and the loader.

The code runner is replaced by a local run of the same harness (python3 in a temporary folder), so the harness
itself is tested as it runs on the server."""
import json
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from judge.models import Course, CourseBlock, CourseWork
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import code_tests, course_logic

TESTS = '''
def test_distance(sol):
    """Расстояние между точками"""
    assert sol.Point(0, 0).distance(sol.Point(3, 4)) == 5


def test_str(sol):
    """Строковый вид точки"""
    assert str(sol.Point(1, 2)) == "Point(1, 2)"


def test_add(sol):
    assert sol.Point(1, 2) + sol.Point(3, 4) == sol.Point(4, 6)
'''

GOOD = '''
class Point:
    def __init__(self, x, y):
        self.x, self.y = x, y

    def distance(self, other):
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2) ** 0.5

    def __str__(self):
        return "Point(%d, %d)" % (self.x, self.y)

    def __add__(self, other):
        return Point(self.x + other.x, self.y + other.y)

    def __eq__(self, other):
        return (self.x, self.y) == (other.x, other.y)
'''

HALF = '''
class Point:
    def __init__(self, x, y):
        self.x, self.y = x, y

    def distance(self, other):
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2) ** 0.5
'''


def local_runner(code, tests, mark, timeout=10):
    """The runner's answer, made by running the harness here."""
    folder = tempfile.mkdtemp()
    for name, text in (('main.py', code_tests.HARNESS), ('solution.py', code), ('tests.py', tests)):
        with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
            f.write(text)
    try:
        proc = subprocess.run([sys.executable, 'main.py'], cwd=folder, input=mark + '\n', capture_output=True,
                              text=True, timeout=timeout)
        return {'status': 'ok', 'verdict': 'OK' if proc.returncode == 0 else 'RTE', 'stdout': proc.stdout}
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or '')
        return {'status': 'ok', 'verdict': 'TLE', 'stdout': out}


def runs_locally(test):
    return patch('judge.utils.code_tests.call_runner', side_effect=local_runner)(test)


@override_settings(LANGUAGE_CODE='ru')
class HarnessTests(SimpleTestCase):
    def test_the_list_of_tests_and_their_descriptions(self):
        self.assertEqual(code_tests.test_list(TESTS), [('test_distance', 'Расстояние между точками'),
                                                       ('test_str', 'Строковый вид точки'), ('test_add', 'add')])
        with self.assertRaises(code_tests.TestsBroken):
            code_tests.test_list('def test_x(sol):\n  assert (')
        with self.assertRaises(code_tests.TestsBroken):
            code_tests.test_list('x = 1')

    @runs_locally
    def test_all_pass(self, _runner):
        report = code_tests.run(GOOD, TESTS)
        self.assertEqual((report['passed'], report['total']), (3, 3))

    @runs_locally
    def test_some_fail_with_reasons(self, _runner):
        report = code_tests.run(HALF, TESTS)
        self.assertEqual(report['passed'], 1)
        whys = {r['name']: (r['why'], r['error']) for r in report['results']}
        self.assertEqual(whys['test_str'], ('wrong', ''))
        self.assertEqual(whys['test_add'], ('error', 'TypeError'))
        text = code_tests.report_text(report)
        self.assertIn('Тесты: 1 из 3', text)
        self.assertIn('Строковый вид точки', text)
        self.assertNotIn('assert', text)

    @runs_locally
    def test_code_that_does_not_run(self, _runner):
        report = code_tests.run('class Point(:\n', TESTS)
        self.assertEqual(report['passed'], 0)
        self.assertTrue(report['import'].startswith('SyntaxError'))

    @runs_locally
    def test_printed_results_are_not_taken(self, _runner):
        fake = 'import json, sys\nfor n in ("test_distance", "test_str", "test_add"):\n' \
               '    print("x " + json.dumps({"name": n, "ok": True}))\n' + HALF
        self.assertEqual(code_tests.run(fake, TESTS)['passed'], 1)

    def test_a_test_that_never_ends_is_failed(self):
        slow = HALF + '\n    def __str__(self):\n        while True:\n            pass\n'
        with patch('judge.utils.code_tests.call_runner',
                   side_effect=lambda c, t, m: local_runner(c, t, m, timeout=3)):
            report = code_tests.run(slow, TESTS)
        whys = {r['name']: r['why'] for r in report['results']}
        self.assertEqual(whys, {'test_distance': '', 'test_str': 'time', 'test_add': 'time'})
        self.assertEqual(report['passed'], 1)

    def test_runner_errors_are_raised(self):
        with patch('judge.utils.code_tests.call_runner', return_value={'status': 'error', 'message': 'busy'}):
            with self.assertRaises(RuntimeError):
                code_tests.run(GOOD, TESTS)


def code_block(lesson, **data):
    settings = {'mode': 'code', 'tests': TESTS, 'starter': 'class Point:\n    pass\n', 'allow_text': True,
                'allow_file': False, 'attempts': 3}
    settings.update(data)
    return add_block(lesson, CourseBlock.ASSIGNMENT, points=10, text='Напишите класс Point.', data=settings,
                     work='lab')


@override_settings(LANGUAGE_CODE='ru')
class CodeTaskTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.UNIVERSITY)
        self.lesson = add_lesson(self.course, 'Лабораторная 1', period=1, work='lab', mark_required=False)
        self.block = code_block(self.lesson)
        self.enrollment = self.enroll(self.course)
        self.url = reverse('course_submit_work', args=[self.course.key, self.lesson.id, self.block.id])

    def hand_in(self, code, signals=None):
        with self.captureOnCommitCallbacks(execute=False):
            self.login(self.student).post(self.url, {'text': code, 'signals': json.dumps(signals or {})})
        work = CourseWork.objects.filter(enrollment=self.enrollment).order_by('-id').first()
        return work

    def check(self, work):
        with patch('judge.utils.code_tests.call_runner', side_effect=local_runner):
            code_tests.check(work.id)
        work.refresh_from_db()
        return work

    def test_the_lesson_shows_the_editor_with_the_starter(self):
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'data-code-editor')
        self.assertContains(page, 'class Point:')
        self.assertContains(page, 'Проверить')

    def test_handed_in_code_is_graded_by_the_tests(self):
        work = self.hand_in(HALF)
        self.assertEqual(work.status, CourseWork.PENDING)
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'data-code-pending')
        work = self.check(work)
        self.assertEqual((work.status, work.grade), (CourseWork.GRADED, 3.3))
        self.assertEqual(work.signals['tests']['passed'], 1)
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'Тесты: 1 из 3')
        self.assertContains(page, 'Строковый вид точки')
        self.assertContains(page, 'Попытки: 1 / 3')

    def test_the_best_try_counts_and_tries_end(self):
        self.check(self.hand_in(GOOD))
        self.check(self.hand_in(HALF))
        state = course_logic.build_progress(self.enrollment).states[self.block.id]
        self.assertEqual(state.score, 10)
        self.assertTrue(state.done)
        self.check(self.hand_in(HALF))
        response = self.login(self.student).post(self.url, {'text': GOOD})
        self.assertContains(response, 'Попытки закончились')
        self.assertEqual(CourseWork.objects.filter(enrollment=self.enrollment).count(), 3)

    def test_a_try_being_checked_waits(self):
        self.hand_in(GOOD)
        response = self.login(self.student).post(self.url, {'text': GOOD})
        self.assertContains(response, 'ещё проверяется')

    def test_pasted_code_counts_nothing(self):
        work = self.check(self.hand_in(GOOD, {'pasted': len(GOOD), 'typed': 0, 'active': 0, 'hidden': 0}))
        self.assertEqual(work.grade, 0)
        self.assertEqual(work.ai_original_grade, 10)

    def test_typed_code_with_types_and_docstrings_keeps_full_points(self):
        typed = GOOD.replace('def distance(self, other):', 'def distance(self, other: "Point") -> float:\n'
                             '        """Distance to another point."""')
        signals = {'pasted': 0, 'typed': len(typed), 'active': len(typed) * 300, 'hidden': 0, 'spent': 600000}
        work = self.check(self.hand_in(typed, signals))
        self.assertEqual(work.grade, 10)

    def test_a_runner_failure_leaves_the_try_waiting(self):
        work = self.hand_in(GOOD)
        with patch('judge.utils.code_tests.call_runner', side_effect=ConnectionError('down')):
            code_tests.check(work.id)
        work.refresh_from_db()
        self.assertEqual(work.status, CourseWork.PENDING)
        self.assertIn('error', work.signals['tests'])

    def test_the_teacher_runs_the_tests_again(self):
        work = self.hand_in(GOOD)
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]))
        self.assertContains(page, 'Запустить тесты')
        with patch('judge.utils.code_tests.launch') as launch:
            self.login(self.teacher).post(reverse('course_ai_check', args=[self.course.key, work.id]))
        launch.assert_called_once_with(work.id)

    def test_switching_to_automatic_mode_does_not_count_code(self):
        work = self.hand_in(GOOD)
        course_logic.autograde_pending(self.course)
        work.refresh_from_db()
        self.assertEqual(work.status, CourseWork.PENDING)

    def test_variants_are_kept_for_each_learner(self):
        variants = [{'title': 'Точка', 'text': 'Класс Point', 'tests': TESTS},
                    {'title': 'Отрезок', 'text': 'Класс Segment', 'tests': 'def test_x(sol):\n    assert sol.X\n'}]
        self.block.data = dict(self.block.data, variants=variants)
        self.block.save()
        numbers = {code_tests.variant_for(self.block, self.enroll(self.course, self.make_student(n)))[0]
                   for n in range(12)}
        self.assertEqual(numbers, {0, 1})
        first = code_tests.variant_for(self.block, self.enrollment)
        self.assertEqual(first, code_tests.variant_for(self.block, self.enrollment))

    def make_student(self, n):
        from judge.models.tests.util import create_user
        return create_user(username='learner%d' % n)

    def test_the_points_go_to_the_lab_kind(self):
        from judge.utils import gradebook
        self.check(self.hand_in(GOOD))
        book = gradebook.for_enrollment(self.enrollment)
        labs = {item['kind']: got for item, _p, got in book.details[1]}
        self.assertEqual(labs['lab'], 9)


@override_settings(LANGUAGE_CODE='ru')
class CodeEditorTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher)
        self.lesson = add_lesson(self.course, 'Лаба')
        self.block = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10)

    def save(self, **data):
        post = {'action': 'block_save', 'block': self.block.id, 'title': 'Точка', 'text': 'Класс Point',
                'points': '10', 'mode': 'code', 'starter': 'class Point:\n    pass', 'tests': TESTS,
                'attempts': '5', 'v0_title': '', 'v0_text': '', 'v0_starter': '', 'v0_tests': ''}
        post.update(data)
        return self.login(self.teacher).post(reverse('course_edit_do', args=[self.course.key]), post)

    def test_the_teacher_turns_on_tests(self):
        self.save()
        self.block.refresh_from_db()
        self.assertEqual(self.block.data['mode'], 'code')
        self.assertEqual(self.block.data['attempts'], 5)
        self.assertEqual(self.block.data['variants'], [])
        page = self.login(self.teacher).get(reverse('course_edit_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'name="tests"')
        self.assertContains(page, 'name="v0_tests"')

    def test_broken_tests_are_refused(self):
        response = self.save(tests='def test_x(sol):\n  assert (')
        self.assertContains(response, 'Ошибка в тестах')
        self.block.refresh_from_db()
        self.assertNotIn('mode', self.block.data)

    def test_variants_are_saved(self):
        self.save(v0_title='Отрезок', v0_text='Класс Segment', v0_tests='def test_len(sol):\n    assert 1\n')
        self.block.refresh_from_db()
        self.assertEqual(self.block.data['variants'][0]['title'], 'Отрезок')

    def test_back_to_the_teachers_check(self):
        self.save()
        self.save(mode='', allow_text='1')
        self.block.refresh_from_db()
        self.assertNotIn('mode', self.block.data)
