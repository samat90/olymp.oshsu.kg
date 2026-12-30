"""The course step «Проект»: files, requirements, hidden and own tests, copies, «Объясни свой код», editor, loader.

The runner is replaced by a local run of the same harnesses (python in a temporary folder) and the model by fixed
answers, so the harnesses themselves are tested as they run on the server."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Course, CourseBlock, CourseGradeChange, CourseTopicChoice, CourseWork, GroupMember, \
    StudyGroup
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import projects

MODELS = '''
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum


class LibraryError(Exception):
    pass


class NotFound(LibraryError):
    pass


class Status(Enum):
    FREE = 1
    TAKEN = 2


class Item(ABC):
    @abstractmethod
    def describe(self) -> str:
        ...


@dataclass
class Book(Item):
    title: str
    author: str
    status: Status = Status.FREE

    def describe(self) -> str:
        return "%s (%s)" % (self.title, self.author)


@dataclass
class Reader:
    name: str
    books: list = field(default_factory=list)


class Library:
    def __init__(self) -> None:
        self.books = []

    def add(self, book: Book) -> None:
        self.books.append(book)

    def count(self) -> int:
        return len(self.books)

    def take(self, title: str, reader: Reader) -> Book:
        for book in self.books:
            if book.title == title and book.status is Status.FREE:
                book.status = Status.TAKEN
                reader.books.append(book)
                return book
        raise NotFound(title)

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump([b.title for b in self.books], f)


class Journal:
    def __init__(self) -> None:
        self.lines = []

    def write(self, text: str) -> None:
        self.lines.append(text)
'''

OWN_TESTS = '\n'.join(['from models import Book, Library, NotFound, Reader', ''] + [
    'def test_count_%d():\n    library = Library()\n    for i in range(%d):\n'
    '        library.add(Book("b%%d" %% i, "a"))\n    assert library.count() == %d\n' % (n, n, n) for n in range(9)] + [
    'def test_take_missing():\n    try:\n        Library().take("x", Reader("r"))\n    except NotFound:\n        pass\n'
    '    else:\n        assert False\n'])

HIDDEN = '''
def test_empty():
    """Пустая библиотека"""
    from models import Library
    assert Library().count() == 0


def test_take():
    """Выдача книги"""
    from models import Book, Library, Reader
    library = Library()
    library.add(Book("Мцыри", "Лермонтов"))
    reader = Reader("Айбек")
    library.take("Мцыри", reader)
    assert len(reader.books) == 1


def test_describe():
    """Описание книги"""
    from models import Book
    assert Book("A", "B").describe() == "A, B"
'''


def as_zip(files, folder='project/'):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, text in files.items():
            archive.writestr(folder + name, text)
    return SimpleUploadedFile('project.zip', buffer.getvalue(), content_type='application/zip')


def local_run(found, harness, extra=None):
    folder = tempfile.mkdtemp()
    mark = 'm%s' % os.getpid()
    try:
        files = dict(found, **(extra or {}))
        files['_olymp_main.py'] = harness
        for name, text in files.items():
            with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                f.write(text)
        proc = subprocess.run([sys.executable, '_olymp_main.py'], cwd=folder, input=mark + '\n',
                              capture_output=True, text=True, timeout=30)
        return mark, {'status': 'ok', 'verdict': 'OK' if proc.returncode == 0 else 'RTE', 'stdout': proc.stdout}
    finally:
        shutil.rmtree(folder)


def model_answers(course, prompt, system, parse):
    if system == projects.REVIEW_SYSTEM:
        return [100.0, 50.0], ['Что делает метод take класса Library?', 'Зачем нужен Status?',
                               'Как добавить продление выдачи?']
    return [90.0, 80.0, 100.0]


@override_settings(LANGUAGE_CODE='ru')
class FilesTests(SimpleTestCase):
    def test_a_zip_with_one_folder(self):
        found = projects.read_upload([as_zip({'models.py': MODELS, 'notes.md': 'x', 'pic.png': 'x'})])
        self.assertEqual(sorted(found), ['models.py', 'notes.md'])

    def test_nested_folders_are_refused(self):
        upload = as_zip({'models.py': MODELS, 'pkg/inner.py': 'x = 1'})
        with self.assertRaisesMessage(projects.ProjectError, 'одну папку'):
            projects.read_upload([upload])

    def test_python_files_and_bad_names(self):
        files = [SimpleUploadedFile('models.py', MODELS.encode()), SimpleUploadedFile('test_models.py', b'x=1')]
        self.assertEqual(sorted(projects.read_upload(files)), ['models.py', 'test_models.py'])
        with self.assertRaises(projects.ProjectError):
            projects.read_upload([SimpleUploadedFile('virus.exe', b'x')])
        with self.assertRaises(projects.ProjectError):
            projects.read_upload([SimpleUploadedFile('_olymp_main.py', b'x')])
        with self.assertRaises(projects.ProjectError):
            projects.read_upload([as_zip({'notes.txt': 'no code'})])
        with self.assertRaises(projects.ProjectError):
            projects.read_upload([])

    def test_too_big_or_too_many(self):
        with self.assertRaises(projects.ProjectError):
            projects.read_upload([as_zip({'big.py': 'x = 1\n' * 50000})])
        with self.assertRaises(projects.ProjectError):
            projects.read_upload([as_zip({'m%d.py' % n: 'x = 1' for n in range(projects.MAX_FILES + 1)})])


class RequirementsTests(SimpleTestCase):
    def test_everything_is_found(self):
        found = projects.requirements({'models.py': MODELS, 'test_models.py': OWN_TESTS})
        self.assertEqual(found, {key: True for key, _label in projects.REQUIREMENTS})

    def test_what_is_missing(self):
        found = projects.requirements({'main.py': 'class A:\n    pass\n\n\ndef f(x):\n    return x\n'})
        self.assertFalse(any(found.values()))

    def test_tests_do_not_count_as_code(self):
        found = projects.requirements({'models.py': 'x = 1', 'test_models.py': MODELS})
        self.assertFalse(found['classes'])


class StructureTests(SimpleTestCase):
    def test_renamed_names_are_still_a_copy(self):
        renamed = MODELS.replace('Library', 'Biblio').replace('books', 'items').replace('title', 'name') \
            .replace('reader', 'person').replace('Journal', 'Log')
        self.assertGreaterEqual(projects.likeness(projects.fingerprint({'a.py': MODELS}),
                                                  projects.fingerprint({'b.py': renamed})), projects.SAME_STRUCTURE)

    def test_another_project_is_not(self):
        other = '\n'.join('def f%d(a, b):\n    if a > b:\n        return [a * %d for _ in range(b)]\n    '
                          'return {"x": b}\n' % (n, n) for n in range(15))
        self.assertLess(projects.likeness(projects.fingerprint({'a.py': MODELS}),
                                          projects.fingerprint({'b.py': other})), 0.5)


@override_settings(LANGUAGE_CODE='ru')
@patch('judge.utils.projects.run_files', side_effect=local_run)
@patch('judge.utils.projects.ask_model', side_effect=model_answers)
class ProjectStepTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.UNIVERSITY)
        self.lesson = add_lesson(self.course, 'Экзамен', mark_required=False)
        self.block = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=30, text='Общие требования', data={
            'mode': 'project', 'allow_text': False, 'allow_file': True, 'per_group': 1, 'attempts': 2,
            'parts': projects.DEFAULT_PARTS,
            'criteria': [{'name': 'Классы', 'points': 3}, {'name': 'Ошибки', 'points': 2}],
            'topics': [{'title': 'Библиотека', 'text': 'Классы Library, Book, Reader', 'tests': HIDDEN},
                       {'title': 'Магазин', 'text': 'Классы Shop', 'tests': ''}]})
        self.enrollment = self.enroll(self.course)

    def url(self, name):
        return reverse(name, args=[self.course.key, self.lesson.id, self.block.id])

    def hand_in(self, user=None, files=None):
        client = self.login(user or self.student)
        with self.captureOnCommitCallbacks(execute=False):
            url = reverse('course_submit_work', args=[self.course.key, self.lesson.id, self.block.id])
            response = client.post(url, {'files': [as_zip(files or {'models.py': MODELS,
                                                                    'test_models.py': OWN_TESTS})]})
        work = CourseWork.objects.filter(block=self.block).latest('id')
        projects.check(work.id)
        work.refresh_from_db()
        return response, work

    def test_the_topic_comes_first_and_is_limited_in_a_group(self, *mocks):
        response = self.login(self.student).post(reverse('course_submit_work', args=[
            self.course.key, self.lesson.id, self.block.id]), {'files': [as_zip({'models.py': MODELS})]})
        self.assertContains(response, 'Сначала выберите тему')
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'Выбрать тему')
        group = StudyGroup.objects.create(title='ИСТ-1-24', teacher=self.teacher.profile, course=self.course)
        other = self.enroll(self.course, self.student2)
        for user in (self.student, self.student2):
            GroupMember.objects.create(group=group, profile=user.profile)
        self.login(self.student).post(self.url('course_project_topic'), {'topic': 0})
        self.assertEqual(CourseTopicChoice.objects.get(enrollment=self.enrollment).topic, 0)
        response = self.login(self.student2).post(self.url('course_project_topic'), {'topic': 0})
        self.assertContains(response, 'уже взяли')
        page = self.login(self.student2).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'занята')
        self.login(self.student2).post(self.url('course_project_topic'), {'topic': 1})
        self.assertEqual(CourseTopicChoice.objects.get(enrollment=other).topic, 1)

    def test_the_whole_project_from_upload_to_explanation(self, *mocks):
        self.login(self.student).post(self.url('course_project_topic'), {'topic': 0})
        _response, work = self.hand_in()
        info = work.signals['project']
        self.assertEqual(info['tests'], {'passed': 2, 'total': 3, 'failed': ['Описание книги']})
        self.assertEqual(info['own']['passed'], 10)
        self.assertGreaterEqual(info['own']['coverage'], 60)
        self.assertTrue(all(info['requirements'].values()))
        self.assertAlmostEqual(info['review'], 0.8)
        self.assertEqual(work.status, CourseWork.GRADED)
        self.assertEqual(work.grade, 15)    # 8 + 3 + 3 + 4 = 18 without an explanation: half of 30 at most
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'Объясните свой код')
        self.assertContains(page, 'Описание книги')
        self.assertContains(page, 'Открыть вопросы')
        self.assertNotContains(page, 'Что делает метод take')   # the questions wait for the timer
        self.login(self.student).post(self.url('course_project_explain'), {'start': '1'})
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'Что делает метод take')
        self.assertContains(page, 'data-no-paste')
        self.login(self.student).post(self.url('course_project_explain'), {
            'a0': 'Ищет свободную книгу и отдаёт читателю', 'a1': 'Состояние книги', 'a2': 'Новый метод',
            'signals': '{"hidden": 0}'})
        work.refresh_from_db()
        self.assertAlmostEqual(work.signals['project']['explain']['share'], 0.9)
        self.assertEqual(work.grade, 24.3)   # 18 + 0.9 × 7
        changes = list(CourseGradeChange.objects.filter(work=work).order_by('id').values_list('old', 'new'))
        self.assertEqual(changes, [('', '15'), ('15', '24.3')])
        response = self.login(self.student).post(self.url('course_project_explain'), {'a0': 'ещё раз'})
        self.assertContains(response, 'уже отправлены')
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]) + '?status=all')
        self.assertEqual(page.status_code, 200)

    def test_answers_after_the_time_give_nothing(self, *mocks):
        self.login(self.student).post(self.url('course_project_topic'), {'topic': 0})
        _response, work = self.hand_in()
        self.login(self.student).post(self.url('course_project_explain'), {'start': '1'})
        work.refresh_from_db()
        info = work.signals['project']
        info['explain']['started'] = (timezone.now() - timedelta(minutes=30)).isoformat()
        CourseWork.objects.filter(id=work.id).update(signals=dict(work.signals, project=info))
        self.login(self.student).post(self.url('course_project_explain'), {'a0': 'Ответ', 'a1': 'Ответ',
                                                                           'a2': 'Ответ'})
        work.refresh_from_db()
        self.assertEqual(work.signals['project']['explain']['share'], 0)
        self.assertEqual(work.grade, 15)

    def test_a_copy_of_an_earlier_project_gets_nothing(self, *mocks):
        self.login(self.student).post(self.url('course_project_topic'), {'topic': 0})
        self.hand_in()
        self.enroll(self.course, self.student2)
        self.login(self.student2).post(self.url('course_project_topic'), {'topic': 1})
        renamed = MODELS.replace('Library', 'Biblio').replace('reader', 'person')
        _response, work = self.hand_in(self.student2, {'models.py': renamed, 'test_models.py': OWN_TESTS})
        self.assertTrue(work.signals['project'].get('copy_of'))
        self.assertEqual(work.grade, 0)

    def test_versions_and_tries(self, *mocks):
        self.login(self.student).post(self.url('course_project_topic'), {'topic': 0})
        self.hand_in()
        self.hand_in()
        response, _work = self.hand_in()
        self.assertContains(response, 'Попытки закончились')
        response = self.login(self.student).post(self.url('course_project_topic'), {'topic': 1})
        self.assertContains(response, 'нельзя сменить')

    def test_a_failed_runner_leaves_the_work_waiting(self, ask, run):
        self.login(self.student).post(self.url('course_project_topic'), {'topic': 0})
        with patch('judge.utils.projects.run_files', side_effect=RuntimeError('down')):
            _response, work = self.hand_in()
        self.assertEqual(work.status, CourseWork.PENDING)
        self.assertEqual(work.signals['project']['error'], 'down')
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]))
        self.assertContains(page, 'Запустить тесты')

    def test_without_a_model_the_questions_come_from_the_code(self, ask, run):
        ask.side_effect = lambda *args: None
        self.login(self.student).post(self.url('course_project_topic'), {'topic': 0})
        _response, work = self.hand_in()
        info = work.signals['project']
        self.assertIsNone(info['review'])
        self.assertIn('take', info['explain']['questions'][0])
        self.assertEqual(work.grade, 14)   # 8 + 3 + 3 without the review, and no more than half


@override_settings(LANGUAGE_CODE='ru')
class ProjectEditorTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher)
        self.lesson = add_lesson(self.course, 'Экзамен')
        self.block = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=30)

    def save(self, **data):
        post = {'action': 'block_save', 'block': self.block.id, 'title': 'Проект', 'text': 'Требования',
                'points': '30', 'mode': 'project', 'p_attempts': '2', 'per_group': '2',
                'criteria': 'Структура классов; 3\nЧитаемость; 2', 'part_tests': '12', 'part_requirements': '3',
                'part_own_tests': '3', 'part_review': '5', 'part_explain': '7',
                't0_title': 'Библиотека', 't0_text': 'Library', 't0_tests': HIDDEN,
                't1_title': '', 't1_text': '', 't1_tests': ''}
        post.update(data)
        return self.login(self.teacher).post(reverse('course_edit_do', args=[self.course.key]), post)

    def test_the_teacher_sets_up_a_project(self):
        self.save()
        self.block.refresh_from_db()
        data = self.block.data
        self.assertEqual((data['mode'], data['attempts'], data['per_group']), ('project', 2, 2))
        self.assertEqual(data['criteria'], [{'name': 'Структура классов', 'points': 3.0},
                                            {'name': 'Читаемость', 'points': 2.0}])
        self.assertEqual([t['title'] for t in data['topics']], ['Библиотека'])
        page = self.login(self.teacher).get(reverse('course_edit_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'name="t1_title"')
        self.assertContains(page, 'Структура классов; 3')

    def test_broken_hidden_tests_are_refused(self):
        response = self.save(t0_tests='def test_x(:\n')
        self.assertContains(response, 'Ошибка в тестах')
        self.block.refresh_from_db()
        self.assertNotIn('mode', self.block.data)

    def test_parts_must_have_points(self):
        response = self.save(part_tests='0', part_requirements='0', part_own_tests='0', part_review='0',
                             part_explain='0')
        self.assertContains(response, 'Распределите баллы')

    def test_parts_scale_to_the_points_of_the_step(self):
        self.save(points='60')
        self.block.refresh_from_db()
        self.assertEqual(projects.parts(self.block)['tests'], 24)


@override_settings(LANGUAGE_CODE='ru')
class LoadProjectTests(CourseBase):
    def test_the_course_file_makes_a_project_step(self):
        root = tempfile.mkdtemp()
        try:
            shutil.copy('scripts/content/courses/_dsl.py', root)
            folder = os.path.join(root, 'oop')
            os.makedirs(folder)
            with open(os.path.join(folder, 'course.py'), 'w', encoding='utf-8') as f:
                f.write("META = {'key': 'oopp', 'title': 'ООП', 'version': 1, 'kind': 'uni', 'auto_mode': False}\n")
            with open(os.path.join(folder, 'm1.py'), 'w', encoding='utf-8') as f:
                f.write("MODULE = module('Экзамен', [{'title': 'Проект', 'work': 'project', 'mark': False, "
                        "'blocks': [{'type': 'project', 'title': 'Экзаменационный проект', 'points': 30, "
                        "'per_group': 2, 'criteria': [{'name': 'Классы', 'points': 5}], "
                        "'topics': [{'title': 'Библиотека', 'text': 'Library', 'tests': %r}]}]}], period=3)\n"
                        % HIDDEN)
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            block = CourseBlock.objects.get(lesson__course__key='oopp')
            self.assertTrue(projects.is_project(block))
            self.assertEqual((block.points, block.is_required, projects.per_group(block)), (30, True, 2))
            self.assertEqual(projects.topics(block)[0]['title'], 'Библиотека')
        finally:
            shutil.rmtree(root)
