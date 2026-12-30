"""СРСП: the section of the course, criteria and variants of a task, the model's check and «Объясни свой код»."""
import os
import shutil
import tempfile
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from judge.models import Course, CourseBlock, CourseGradeChange, CourseWork
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import course_grader, projects, srsp

CODE = '''
class Time:
    def __init__(self, hours, minutes):
        self.hours, self.minutes = hours, minutes

    def __add__(self, other):
        total = self.minutes + other.minutes + 60 * (self.hours + other.hours)
        return Time(total // 60 % 24, total % 60)

    def __str__(self):
        return "%02d:%02d" % (self.hours, self.minutes)
'''


def fake_ask(prompt, deadline, system=None, parse=None, specs=None):
    return parse('{"criteria": [100, 50], "ai_probability": 5}')


def fake_model(course, prompt, system, parse):
    if system == srsp.QUESTIONS_SYSTEM:
        return ['Что делает метод __add__?', 'Зачем % 24?', 'Как добавить вычитание?']
    return [80.0, 90.0, 70.0]


@override_settings(LANGUAGE_CODE='ru')
@patch('judge.utils.projects.ask_model', side_effect=fake_model)
@patch('judge.utils.quiz_ai.ask', side_effect=fake_ask)
@patch('judge.utils.ai_pool.for_course', return_value=['key'])
@patch('judge.utils.course_grader.is_available', return_value=True)
class SrspTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.UNIVERSITY, ai_check=True)
        self.lesson = add_lesson(self.course, 'СРСП 3', work='srsp', mark_required=False)
        self.block = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, title='Класс «Время»',
                               text='Напишите класс', data={
                                   'allow_text': True, 'allow_file': False, 'code_answer': True,
                                   'criteria': [{'name': 'Правильность', 'points': 3},
                                                {'name': 'Применение ООП', 'points': 2}],
                                   'variants': [{'title': 'Время', 'text': 'часы и минуты'},
                                                {'title': 'Дата', 'text': 'день и месяц'}]})
        self.enrollment = self.enroll(self.course)

    def hand_in(self, text=CODE):
        with self.captureOnCommitCallbacks(execute=False):
            self.login(self.student).post(reverse('course_submit_work', args=[
                self.course.key, self.lesson.id, self.block.id]), {'text': text, 'signals': '{"typed": 400}'})
        work = CourseWork.objects.get(block=self.block, enrollment=self.enrollment)
        course_grader.check(work.id)
        work.refresh_from_db()
        return work

    def lesson_page(self):
        return self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))

    def test_variants_go_in_turn(self, *mocks):
        second = self.enroll(self.course, self.student2)
        third = self.enroll(self.course, self.other_teacher)
        numbers = [srsp.variant_for(self.block, e)[0] for e in (self.enrollment, second, third)]
        self.assertEqual(numbers, [1, 2, 1])
        self.assertIn('Вариант 1. Время', srsp.task_text(self.block, self.enrollment))
        page = self.lesson_page()
        self.assertContains(page, 'Вариант 1')
        self.assertContains(page, 'часы и минуты')
        self.assertContains(page, 'data-code-editor')

    def test_the_model_checks_by_the_criteria_and_asks_about_the_code(self, *mocks):
        work = self.hand_in()
        self.assertEqual(work.signals['criteria'], [1.0, 0.5])
        self.assertEqual(work.signals['base_grade'], 8.0)   # (3 + 1) of 5 is 80% of 10
        self.assertEqual(work.grade, 5)                     # half until the code is explained
        self.assertEqual(len(work.signals['explain']['questions']), 3)
        page = self.lesson_page()
        self.assertContains(page, 'Правильность')
        self.assertContains(page, '6.0 / 6.0')
        self.assertContains(page, 'Объясните свой код')
        url = reverse('course_project_explain', args=[self.course.key, self.lesson.id, self.block.id])
        self.login(self.student).post(url, {'start': '1'})
        self.assertContains(self.lesson_page(), 'Что делает метод __add__?')
        self.login(self.student).post(url, {'a0': 'Складывает время', 'a1': 'Чтобы часы шли по кругу',
                                            'a2': 'Метод __sub__', 'signals': '{"hidden": 0}'})
        work.refresh_from_db()
        self.assertEqual(work.signals['explain']['share'], 0.8)
        self.assertEqual(work.grade, 8)
        changes = list(CourseGradeChange.objects.filter(work=work).order_by('id').values_list('old', 'new', 'source'))
        self.assertEqual(changes, [('', '5', 'ai'), ('5', '8', 'ai')])

    def test_a_weak_explanation_keeps_half(self, ask_model_unused, *mocks):
        work = self.hand_in()
        url = reverse('course_project_explain', args=[self.course.key, self.lesson.id, self.block.id])
        self.login(self.student).post(url, {'start': '1'})
        with patch('judge.utils.projects.ask_model', return_value=[10.0, 20.0, 30.0]):
            self.login(self.student).post(url, {'a0': 'не знаю', 'a1': 'не знаю', 'a2': 'не знаю'})
        work.refresh_from_db()
        self.assertEqual(work.grade, 5)

    def test_a_task_without_code_has_no_questions(self, *mocks):
        self.block.data = dict(self.block.data, code_answer=False)
        self.block.save()
        work = self.hand_in('Принципы ООП: инкапсуляция, наследование, полиморфизм, абстракция.')
        self.assertEqual(work.grade, 8)
        self.assertNotIn('explain', work.signals)
        url = reverse('course_project_explain', args=[self.course.key, self.lesson.id, self.block.id])
        self.assertEqual(self.login(self.student).post(url, {'start': '1'}).status_code, 404)

    def test_the_section_shows_the_cards(self, *mocks):
        page = self.login(self.student).get(reverse('course_detail', args=[self.course.key]))
        self.assertContains(page, reverse('course_srsp', args=[self.course.key]))
        page = self.login(self.student).get(reverse('course_srsp', args=[self.course.key]))
        self.assertContains(page, 'Класс «Время»')
        self.assertContains(page, 'Вариант 1')
        self.assertContains(page, 'Не сдано')
        self.hand_in()
        page = self.login(self.student).get(reverse('course_srsp', args=[self.course.key]))
        self.assertContains(page, '5.0 / 10')
        self.assertEqual(self.login(self.teacher).get(reverse('course_srsp', args=[self.course.key])).status_code,
                         200)
        self.assertEqual(self.login(self.student2).get(reverse('course_srsp', args=[self.course.key])).status_code,
                         302)

    def test_no_section_without_srsp(self, *mocks):
        course = make_course(self.teacher)
        add_block(add_lesson(course, 'Урок'), CourseBlock.ASSIGNMENT)
        page = self.login(self.teacher).get(reverse('course_detail', args=[course.key]))
        self.assertNotContains(page, reverse('course_srsp', args=[course.key]))


@override_settings(LANGUAGE_CODE='ru')
class SrspEditorTests(CourseBase):
    def test_the_teacher_sets_criteria_and_variants(self):
        course = make_course(self.teacher)
        lesson = add_lesson(course, 'СРСП 1', work='srsp')
        block = add_block(lesson, CourseBlock.ASSIGNMENT, points=10, data={'allow_text': True, 'allow_file': True})
        self.login(self.teacher).post(reverse('course_edit_do', args=[course.key]), {
            'action': 'block_save', 'block': block.id, 'title': 'UML', 'text': 'Диаграмма', 'points': '10',
            'pass_percent': '0', 'mode': '', 'allow_file': '1', 'code_answer': '1',
            'a_criteria': 'Соответствие теме; 3\nПравильность; 4\nОформление',
            'sv0_title': 'Библиотека', 'sv0_text': 'Книги и читатели', 'sv1_title': '', 'sv1_text': ''})
        block.refresh_from_db()
        self.assertEqual(srsp.criteria(block), [{'name': 'Соответствие теме', 'points': 3.0},
                                                {'name': 'Правильность', 'points': 4.0},
                                                {'name': 'Оформление', 'points': 1.0}])
        self.assertEqual(srsp.variants(block), [{'title': 'Библиотека', 'text': 'Книги и читатели'}])
        self.assertTrue(srsp.code_answer(block))
        self.assertTrue(block.data['allow_text'])
        page = self.login(self.teacher).get(reverse('course_edit_lesson', args=[course.key, lesson.id]))
        self.assertContains(page, 'Правильность; 4')
        self.assertContains(page, 'name="sv1_title"')


@override_settings(LANGUAGE_CODE='ru')
class LoadSrspTests(CourseBase):
    def test_the_course_file_sets_criteria_variants_and_answers(self):
        root = tempfile.mkdtemp()
        try:
            shutil.copy('scripts/content/courses/_dsl.py', root)
            folder = os.path.join(root, 'oop')
            os.makedirs(folder)
            with open(os.path.join(folder, 'course.py'), 'w', encoding='utf-8') as f:
                f.write("META = {'key': 'oops', 'title': 'ООП', 'version': 1, 'kind': 'uni', 'auto_mode': False}\n")
            with open(os.path.join(folder, 'm1.py'), 'w', encoding='utf-8') as f:
                f.write("MODULE = module('Модуль 1', [{'title': 'СРСП 3', 'work': 'srsp', 'mark': False, "
                        "'blocks': [{'type': 'assignment', 'title': 'Класс «Время»', 'text': 'Класс', "
                        "'accept': ['code'], 'criteria': [{'name': 'Правильность', 'points': 6}, "
                        "{'name': 'ООП', 'points': 4}], 'variants': [{'title': 'Время', 'text': 'чч:мм'}]}]}], "
                        "period=1)\n")
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            block = CourseBlock.objects.get(lesson__course__key='oops')
            self.assertTrue(srsp.code_answer(block))
            self.assertEqual((block.data['allow_text'], block.data['allow_file']), (True, False))
            self.assertEqual(len(srsp.criteria(block)), 2)
            self.assertEqual(srsp.variants(block)[0]['title'], 'Время')
            self.assertTrue(srsp.has_section(block.lesson.course))
        finally:
            shutil.rmtree(root)


class CriteriaPointsTests(CourseBase):
    def test_points_scale_to_the_step(self):
        course = make_course(self.teacher)
        block = add_block(add_lesson(course), CourseBlock.ASSIGNMENT, points=5, data={
            'criteria': [{'name': 'А', 'points': 6}, {'name': 'Б', 'points': 4}]})
        work = CourseWork(block=block, signals={'criteria': [0.5, 1.0]})
        self.assertEqual(srsp.criteria_points(block, work), [('А', 1.5, 3.0), ('Б', 2.0, 2.0)])
        self.assertEqual(srsp.criteria_points(block, CourseWork(block=block, signals={})), [])
        self.assertEqual(projects.EXPLAIN_NEED, 40)
