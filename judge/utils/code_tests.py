"""Course tasks checked by hidden tests: the learner writes code, the code runner runs the teacher's tests on it.

A task of this kind is an assignment whose data says mode = 'code'. Its data holds:

    starter    the code the editor starts with
    tests      the hidden tests: every function test_<name>(sol) is one test, `sol` is the learner's module,
               checks are plain `assert`s; the function's docstring is what the learner sees about it
    variants   [{'title', 'text', 'starter', 'tests'}]: every learner gets one of them (the same one every time)
    attempts   how many times the code may be handed in (the best result counts)

The code goes to the runner as solution.py with the tests as tests.py, under a small harness (main.py). The harness
imports the learner's code first, only then reads a one-time mark from its input and prints each result after that
mark, so text the learner's code prints is never taken for a result. A test that did not finish in time is failed.
The learner sees which tests passed and the docstrings of the failed ones, never the tests or their messages.
"""
import ast
import hashlib
import json
import logging
import secrets
import threading

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import CourseBlock, CourseGradeChange, CourseWork
from judge.utils import grade_history

log = logging.getLogger('judge.code_tests')

LANGUAGE = 'PY3'
TIME = 5.0            # CPU seconds for all the tests of one run (the runner's own cap)
MAX_CODE = 60000
MAX_TESTS = 60
DEFAULT_ATTEMPTS = 10
MAX_ATTEMPTS = 20
MAX_VARIANTS = 5

HARNESS = r'''
import contextlib
import io
import os
import sys


def _run():
    sink = io.StringIO()
    error = None
    solution = None
    try:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            import solution
    except BaseException as e:
        error = type(e).__name__
        if isinstance(e, SyntaxError):
            error += ': line %s' % e.lineno
    mark = sys.stdin.readline().strip()
    import json
    import tests

    def emit(item):
        os.write(1, (mark + ' ' + json.dumps(item) + '\n').encode('utf-8'))

    found = [(name, fn) for name, fn in vars(tests).items() if name.startswith('test_') and callable(fn)]
    emit({'total': len(found), 'import': error})
    for name, fn in found:
        if solution is None:
            emit({'name': name, 'ok': False, 'why': 'import'})
            continue
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                fn(solution)
        except AssertionError:
            emit({'name': name, 'ok': False, 'why': 'wrong'})
        except BaseException as e:
            emit({'name': name, 'ok': False, 'why': 'error', 'error': type(e).__name__})
        else:
            emit({'name': name, 'ok': True})
    emit({'end': True})


_run()
'''


class TestsBroken(ValueError):
    pass


def is_code(block):
    return block.type == CourseBlock.ASSIGNMENT and (block.data or {}).get('mode') == 'code'


def test_list(source):
    """[(name, description)] of the tests in the teacher's code, in their order; raises TestsBroken."""
    try:
        tree = ast.parse(source or '')
    except SyntaxError as e:
        raise TestsBroken(_('Ошибка в тестах, строка %(line)s.') % {'line': e.lineno})
    tests = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith('test_'):
            tests.append((node.name, (ast.get_docstring(node) or node.name[5:].replace('_', ' ')).strip()))
    if not tests:
        raise TestsBroken(_('В тестах нет функций test_...'))
    if len(tests) > MAX_TESTS:
        raise TestsBroken(_('Слишком много тестов.'))
    return tests


def variants(block):
    """The versions of the task: the block itself, or its variants."""
    data = block.data or {}
    base = {'title': '', 'text': block.text, 'starter': data.get('starter', ''), 'tests': data.get('tests', '')}
    found = [dict(base, **{k: v for k, v in item.items() if v}) for item in data.get('variants') or []
             if isinstance(item, dict) and (item.get('tests') or item.get('text'))]
    return found or [base]


def variant_number(block, enrollment_id, count):
    """The same variant every time; neighbours on a list most often get different ones."""
    if count <= 1:
        return 0
    digest = hashlib.sha256(('%d:%d' % (block.id, enrollment_id)).encode()).digest()
    return int.from_bytes(digest[:4], 'big') % count


def variant_for(block, enrollment):
    found = variants(block)
    number = variant_number(block, enrollment.id if enrollment else 0, len(found)) if enrollment else 0
    return number, found[number]


def attempts_allowed(block):
    try:
        value = int((block.data or {}).get('attempts') or DEFAULT_ATTEMPTS)
    except (TypeError, ValueError):
        value = DEFAULT_ATTEMPTS
    return max(1, min(MAX_ATTEMPTS, value))


def runner_url():
    return getattr(settings, 'DMOJ_RUNNER_INTERNAL_URL', 'http://10.10.8.227:9910').rstrip('/')


def call_runner(code, tests, mark):
    """The runner's answer for one run: {'status', 'verdict', 'stdout', ...}."""
    import requests
    from judge.utils.runner import make_token
    token, _expires = make_token('course-tests', languages=[LANGUAGE], time_limit=TIME)
    response = requests.post(runner_url() + '/run', json={
        'token': token, 'language': LANGUAGE, 'source': HARNESS, 'main': 'main.py',
        'files': {'solution.py': code, 'tests.py': tests}, 'stdin': mark + '\n'}, timeout=60)
    return response.json()


def read_results(answer, mark, tests):
    """{'passed', 'total', 'results': [{'name', 'ok', 'why', 'error'}], 'import', 'verdict'} from a run."""
    found = {}
    imported = None
    if answer.get('status') == 'error':
        raise RuntimeError(answer.get('message') or 'runner error')
    for line in (answer.get('stdout') or '').splitlines():
        if not line.startswith(mark + ' '):
            continue
        try:
            item = json.loads(line[len(mark) + 1:])
        except ValueError:
            continue
        if 'import' in item:
            imported = item['import']
        elif item.get('name') in dict(tests) and item['name'] not in found:
            found[item['name']] = item
    results = []
    verdict = answer.get('verdict') or answer.get('status')
    for name, description in tests:
        item = found.get(name) or {'ok': False, 'why': 'time' if verdict == 'TLE' else 'crash'}
        results.append({'name': name, 'description': description, 'ok': bool(item.get('ok')),
                        'why': item.get('why', ''), 'error': str(item.get('error', ''))[:40]})
    return {'passed': sum(1 for r in results if r['ok']), 'total': len(results), 'results': results,
            'import': imported, 'verdict': verdict}


def run(code, tests_source):
    """Runs the tests on the code. Raises TestsBroken for broken tests, other errors when the runner fails."""
    tests = test_list(tests_source)
    mark = secrets.token_hex(16)
    return read_results(call_runner(code, tests_source, mark), mark, tests)


def report_text(report):
    """What the learner reads under the work: passed tests and why the others failed."""
    why = {'wrong': _('неверный результат'), 'error': _('ошибка'), 'time': _('не успел за время'),
           'import': _('код не запускается'), 'crash': _('программа завершилась раньше')}
    lines = [_('Тесты: %(passed)d из %(total)d') % report]
    if report.get('import'):
        lines.append(_('Код не запускается: %(error)s') % {'error': report['import']})
    for item in report['results']:
        if not item['ok']:
            reason = why.get(item['why'], item['why'])
            if item['why'] == 'error' and item['error']:
                reason = '%s %s' % (reason, item['error'])
            lines.append('✗ %s — %s' % (item['description'], reason))
    return '\n'.join(lines)


def new_lines(work, starter):
    """The lines the learner wrote for this try: the editor starts from the code of the try before (or the
    starter), so only what is new can tell how it was entered."""
    before = CourseWork.objects.filter(enrollment_id=work.enrollment_id, block_id=work.block_id,
                                       submitted__lt=work.submitted).exclude(id=work.id).order_by('-submitted', '-id')
    previous = before.values_list('text', flat=True).first()
    known = {line.strip() for line in (previous if previous is not None else starter or '').splitlines()}
    return '\n'.join(line for line in work.text.splitlines() if line.strip() and line.strip() not in known)


def grade_work(work, report=None):
    """Grades a handed-in work by its tests and the checks of judge/utils/work_checks.py. Returns the report."""
    from judge.utils import course_logic, work_checks
    block = work.block
    _number, variant = variant_for(block, work.enrollment)
    if report is None:
        report = run(work.text, variant['tests'])
    maximum = course_logic.block_max(block)
    earned = round(maximum * report['passed'] / report['total'], 1) if report['total'] else 0.0
    task = '\n'.join([block.text or '', variant['text'] or '', variant['starter'] or ''])
    grade, original, level, signals = work_checks.judge(work, None, new_lines(work, variant['starter']), earned,
                                                        maximum, task_text=task)
    signals = dict(signals or {}, tests={'passed': report['passed'], 'total': report['total'],
                                         'report': report_text(report)})
    best = CourseWork.objects.filter(enrollment_id=work.enrollment_id, block_id=work.block_id,
                                     status=CourseWork.GRADED).exclude(id=work.id).order_by('-grade') \
        .values_list('grade', flat=True).first()
    work.status, work.grade, work.graded_at = CourseWork.GRADED, grade, timezone.now()
    work.ai_original_grade, work.ai_level, work.signals = original, level, signals
    work.save(update_fields=['status', 'grade', 'graded_at', 'ai_original_grade', 'ai_level', 'signals'])
    # The best try counts: the history shows when the best result grows.
    grade_history.record(work.enrollment, grade_history.work_title(work), grade_history.number(best),
                         grade_history.number(max(grade, best or 0) if best is not None else grade),
                         CourseGradeChange.TESTS, work=work)
    course_logic.refresh(work.enrollment)
    return report


def check(work_id):
    """Runs the tests of one waiting work; a failure leaves it waiting, with a note for the teacher."""
    work = CourseWork.objects.select_related('block__lesson__course', 'enrollment__course').filter(
        id=work_id, status=CourseWork.PENDING).first()
    if work is None:
        return None
    try:
        return grade_work(work)
    except TestsBroken as e:
        note = str(e)
    except Exception:
        log.exception('code tests of work %d failed', work_id)
        note = _('Проверка не запустилась, попробуйте позже.')
    CourseWork.objects.filter(id=work.id).update(signals=dict(work.signals or {}, tests={'error': note}))
    return None


def launch(work_id):
    """The runner may take a few seconds: it never holds a web worker."""
    thread = threading.Thread(target=check, args=(work_id,), daemon=True)
    thread.start()
    return thread
