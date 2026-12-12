"""The rules of "My problems": what a teacher may put into a problem, how it is saved and how it is deleted."""
import io
import json
import logging
import shutil
import uuid
import zipfile
import zlib

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import ContestProblem, CourseBlock, DailyProblem, HomeworkItem, Problem, ProblemData, ProblemGroup, \
    ProblemTestCase, ProblemType, Solution, TeacherProblem, problem_data_storage
from judge.utils.languages import problem_languages
from judge.utils.problem_data import ProblemDataCompiler
from judge.utils.problem_import import build_tests_zip
from judge.utils.test_files import pair_test_files
from judge.utils.topic_rules import DETAILED_TOPICS

logger = logging.getLogger('judge.teacher_problems')

# The two categories and the topics of the site: fourteen general ones (migrations 0171, 0172) and the
# detailed ones (migration 0221). Teachers cannot add more.
CATEGORIES = ('training', 'olympiad')
TOPICS = ('Реализация', 'Математика', 'Теория чисел', 'Комбинаторика', 'Геометрия', 'Строки', 'Массивы',
          'Сортировка', 'Двоичный поиск', 'Жадные', 'DP', 'Графы', 'Структуры данных',
          'Теория игр') + tuple(key for key, _ in DETAILED_TOPICS)
POINTS = 100
MAX_PROBLEMS = 500
MAX_TESTS = 200
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_UNPACKED_BYTES = 64 * 1024 * 1024
CHECKERS = ('standard', 'floats')
FLOAT_PRECISION = 6


class TestsError(Exception):
    """The archive with tests cannot be used; the message is for the teacher."""


def read_tests(upload):
    """[(input, answer)] from an uploaded zip."""
    if upload.size > MAX_ARCHIVE_BYTES:
        raise TestsError(_('Архив больше 64 МБ.'))
    try:
        with zipfile.ZipFile(io.BytesIO(upload.read())) as archive:
            pairs = pair_test_files(archive.namelist())
            if not pairs:
                raise TestsError(_('В архиве нет пар тестов. Назовите файлы 1.in и 1.out, 2.in и 2.out и так далее.'))
            if len(pairs) > MAX_TESTS:
                raise TestsError(_('Тестов больше %d.') % MAX_TESTS)
            # zipfile never reads past the declared size, so this also stops "zip bombs".
            if sum(archive.getinfo(name).file_size for pair in pairs for name in pair) > MAX_UNPACKED_BYTES:
                raise TestsError(_('Тесты в распакованном виде больше 64 МБ.'))
            return [(archive.read(inp), archive.read(out)) for inp, out in pairs]
    except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError, ValueError):
        # RuntimeError: the archive has a password; NotImplementedError: an unknown way of packing.
        raise TestsError(_('Не удалось прочитать архив: это должен быть обычный zip без пароля.'))


def own_records(profile):
    # An administrator takes a problem away from the teacher by removing them from its authors.
    records = TeacherProblem.objects.filter(owner=profile, is_deleted=False, problem__authors=profile)
    return records.select_related('problem', 'problem__group')


def in_unfinished_contest(problem):
    """Whether an olympiad that is running or still to come has the problem: then its teacher cannot touch it."""
    return ContestProblem.objects.filter(problem=problem, contest__end_time__gt=timezone.now()).exists()


def is_needed_by_others(problem, owner):
    return (problem.submission_set.exclude(user=owner).exists() or
            ContestProblem.objects.filter(problem=problem).exists() or
            HomeworkItem.objects.filter(problem=problem).exists() or
            CourseBlock.objects.filter(problem=problem).exists() or
            DailyProblem.objects.filter(problem=problem).exists())


def _new_code(problem):
    """A free code when problem numbers are off (with them the model numbers the problem itself)."""
    code = 't%06d' % problem.pk
    while Problem.objects.filter(code=code).exists():
        code = 't%06d%s' % (problem.pk, uuid.uuid4().hex[:4])
    return code


def _write_tests(problem, data, tests):
    """Replaces all tests: one point each, so a solution earns points for every test it passes."""
    archive = build_tests_zip(tests)
    data.zipfile.save('tests.zip', ContentFile(archive), save=False)
    data.generator = None
    data.save()
    names = zipfile.ZipFile(io.BytesIO(archive)).namelist()
    inputs = [name for name in names if name.endswith('.in')]
    problem.cases.all().delete()
    ProblemTestCase.objects.bulk_create([
        ProblemTestCase(dataset=problem, order=order, type='C', input_file=name, output_file=name[:-3] + '.out',
                        points=1, is_pretest=False)
        for order, name in enumerate(inputs, 1)
    ])


def _compile(problem, data):
    files = zipfile.ZipFile(data.zipfile.path).namelist() if data.zipfile else []
    ProblemDataCompiler.generate(problem, data, problem.cases.order_by('order'), files)


def save_problem(profile, values, tests=None, problem=None):
    """Creates the teacher's problem or changes it. `values` is the cleaned form, `tests` replaces the tests."""
    created = problem is None
    with transaction.atomic():
        if created:
            problem = Problem(code='tp' + uuid.uuid4().hex[:12])
        problem.name = values['name']
        problem.description = values['description']
        problem.group = ProblemGroup.objects.get(name=values['category'])
        problem.time_limit = values['time_limit']
        problem.memory_limit = values['memory_mb'] * 1024
        problem.points = POINTS
        problem.partial = True
        # Never raw HTML: the statement is shown through the sanitizing Markdown style.
        problem.is_full_markup = False
        if values['is_public'] and not problem.is_public and problem.date is None:
            problem.date = timezone.now()
        problem.is_public = values['is_public']
        problem.save()
        if created:
            if not getattr(settings, 'DMOJ_NUMERIC_PROBLEM_CODES', False):
                problem.code = _new_code(problem)
                problem.save()
            problem.authors.add(profile)
            problem.allowed_languages.set(problem_languages())
            TeacherProblem.objects.create(problem=problem, owner=profile)
        else:
            TeacherProblem.objects.filter(problem=problem).update(updated=timezone.now())
        # One time limit and one memory limit for every language.
        problem.language_limits.all().delete()
        problem.types.set(ProblemType.objects.filter(name__in=values['topics']))

        _save_editorial(profile, problem, values['editorial'].strip(), values['editorial_public'])

        data, new_data = ProblemData.objects.get_or_create(problem=problem)
        checker = '' if values['checker'] == 'standard' else values['checker']
        # A special checker an administrator set up stays unless the teacher picked another comparison.
        checker_changed = values['checker'] != current_checker(data) and values['checker'] in CHECKERS
        if checker_changed:
            data.checker = checker
            data.checker_args = json.dumps({'precision': FLOAT_PRECISION}) if checker == 'floats' else ''
            data.save()
        if tests:
            _write_tests(problem, data, tests)
        if tests or checker_changed:
            _compile(problem, data)
    return problem


def _save_editorial(profile, problem, text, public):
    """The editorial of the teacher's problem. An emptied one is hidden, its record stays."""
    solution = Solution.objects.filter(problem=problem).first()
    if solution is None:
        if not text:
            return
        solution = Solution(problem=problem, publish_on=timezone.now())
    public = bool(public and text)
    if public and not solution.is_public:
        solution.publish_on = min(solution.publish_on, timezone.now())
    solution.content, solution.is_public = text, public
    solution.save()
    if not solution.authors.exists():
        solution.authors.add(profile)


def current_checker(data):
    if data is None or data.checker in ('', 'standard'):
        return 'standard'
    return data.checker


def _remove_files(code):
    # `code` is never empty for a saved problem; an empty one would mean the whole tests folder.
    if code:
        shutil.rmtree(problem_data_storage.path(code), ignore_errors=True)


def delete_problem(record):
    """Returns 'deleted', or 'hidden' when other people's work depends on the problem."""
    problem, owner = record.problem, record.owner
    with transaction.atomic():
        # Locks the row so that nobody's first submission slips in between the check and the delete.
        problem = Problem.objects.select_for_update().get(pk=problem.pk)
        if not is_needed_by_others(problem, owner):
            code = problem.code
            try:
                with transaction.atomic():
                    problem.delete()
            except ProtectedError:
                logger.warning('Problem %s is protected and is hidden instead of deleted', code)
                problem = Problem.objects.get(pk=record.problem_id)
            else:
                transaction.on_commit(lambda: _remove_files(code))
                # The author's own trial submissions are gone with it.
                owner._updating_stats_only = True
                owner.calculate_points()
                return 'deleted'
        problem.is_public = False
        problem.is_listed = False
        problem.save()
        TeacherProblem.objects.filter(pk=record.pk).update(is_deleted=True, updated=timezone.now())
    return 'hidden'
