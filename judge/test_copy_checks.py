"""Copy checks of course work and of solutions of course problems: the verdicts, the grading page, the recount and
taking back certificates that are no longer earned."""
import json
from datetime import timedelta
from importlib import import_module
from io import StringIO
from unittest import mock

from django.apps import apps as django_apps
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import (Course, CourseBlock, CourseEnrollment, CourseWork, Judge, Language, MiscConfig, ProblemOpen,
                          SolutionCheck, Submission, SubmissionSource, UserAchievement)
from judge.models.tests.util import create_problem
from judge.test_attempt_reset import opened
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import achievements, course_logic as logic, course_revoke, solution_checks as sc, work_checks

CODE = ('n = int(input())\n'
        'total = 0\n'
        'for i in range(1, n + 1):\n'
        '    if i % 3 == 0 or i % 5 == 0:\n'
        '        total += i\n'
        'print(total)\n')
OTHER_CODE = ('a, b = map(int, input().split())\n'
              'best = max(a, b) - min(a, b)\n'
              'while best > 7:\n'
              '    best -= 7\n'
              'print(best, a + b)\n')
GENERATED = ('def solve_the_problem(number_of_items: int) -> int:\n'
             '    """Return the sum of multiples."""\n'
             '    accumulated_total = 0  # running sum\n'
             '    for current_number in range(1, number_of_items + 1):  # every number\n'
             '        if current_number % 3 == 0:  # check divisibility\n'
             '            accumulated_total += current_number  # add it\n'
             '    return accumulated_total\n\n'
             'if __name__ == "__main__":\n'
             '    print(solve_the_problem(int(input())))\n')
COPY = CODE.replace('    ', '  ').replace(' = ', '=')   # the same code with other spaces
NOW = timezone.now()


def facts(code=CODE, signals=None, **kwargs):
    return sc.Facts(NOW, code, kwargs.pop('language', 'PY3'), signals, **kwargs)


def typed(code=CODE, **extra):
    signals = {'typed': sc.length(code), 'pasted': 0, 'base': 0}
    signals.update(extra)
    return signals


@override_settings(LANGUAGE_CODE='ru')
class SolutionVerdictTests(TestCase):
    cfg = sc.config({})

    def assess(self, *args, **kwargs):
        return sc.assess(facts(*args, **kwargs), self.cfg)

    def test_config_falls_back_on_broken_values(self):
        self.assertEqual(sc.config({'cheat_code_chars_per_second': 'x', 'cheat_code_similar': '10'}),
                         {'cps': 2.0, 'similar': 50})

    def test_typed_by_hand_counts(self):
        level, why = self.assess(signals=typed())
        self.assertEqual((level, why['why']), (0, []))

    def test_short_code_is_never_judged(self):
        self.assertEqual(self.assess('print(int(input()) * 2)', signals={}), (0, {}))

    def test_scratch_programs_are_never_judged(self):
        self.assertEqual(self.assess(signals={'file': 1}, language='SB3'), (0, {}))

    def test_pasted_code_is_held_back(self):
        level, why = self.assess(signals={'typed': 5, 'pasted': sc.length(CODE), 'base': 0})
        self.assertEqual((level, why['why']), (3, ['paste']))

    def test_code_not_typed_on_the_page(self):
        for signals in ({}, {'file': 1}, {'typed': 3, 'pasted': 0, 'base': 0}):
            level, why = self.assess(signals=signals)
            self.assertEqual((level, why['why']), (3, ['editor']), signals)

    def test_own_earlier_code_counts_as_typed(self):
        level, _why = self.assess(signals={'typed': 4, 'pasted': 0, 'base': sc.length(CODE)})
        self.assertEqual(level, 0)

    def test_old_solutions_are_not_judged_by_the_editor(self):
        level, why = self.assess(signals=None)
        self.assertEqual((level, why['why']), (0, []))

    def test_too_quick_after_opening(self):
        level, why = self.assess(signals=typed(), opened=NOW - timedelta(seconds=5))
        self.assertEqual((level, why['why'], why['need']), (1, ['quick'], sc.length(CODE) // 2))

    def test_typing_time_measured_by_the_editor_wins(self):
        level, _why = self.assess(signals=typed(spent=10 ** 6), opened=NOW - timedelta(seconds=5),
                                  previous=NOW - timedelta(seconds=5))
        self.assertEqual(level, 0)

    def test_quick_and_right_after_another_problem(self):
        level, why = self.assess(signals=typed(), opened=NOW - timedelta(seconds=5),
                                 previous=NOW - timedelta(seconds=3))
        self.assertEqual((level, why['why'], why['gap']), (2, ['quick', 'rush'], 3))

    def test_old_solutions_sent_one_after_another_count(self):
        # Without the editor's numbers the code may have been typed long before it was sent.
        level, why = self.assess(signals=None, previous=NOW - timedelta(seconds=3))
        self.assertEqual((level, why['why']), (0, []))

    def test_same_code_as_another_learner(self):
        level, why = self.assess(COPY, others=[(41, OTHER_CODE), (42, CODE)])
        self.assertEqual((level, why['why'], why['similar_to']), (3, ['similar'], 42))
        self.assertGreaterEqual(why['similar'], 90)

    def test_different_code_is_not_similar(self):
        level, _why = self.assess(others=[(41, OTHER_CODE)])
        self.assertEqual(level, 0)

    def test_generated_look(self):
        level, why = self.assess(GENERATED)
        self.assertEqual((level, why['why']), (1, ['look']))
        self.assertIn('comments', why['look'])

    def test_clean_signals(self):
        self.assertEqual(sc.clean_signals('{"typed": 50, "pasted": 3, "base": 1, "spent": 9000, "x": 1}'),
                         {'typed': 50, 'pasted': 3, 'base': 1, 'spent': 9000})
        self.assertEqual(sc.clean_signals('{"file": 1}'), {'file': 1})
        for raw in ('', 'nonsense', '[1]', '{"typed": -1}', '{"typed": true}', None):
            self.assertEqual(sc.clean_signals(raw), {}, raw)

    def test_reasons_for_the_teacher(self):
        check = SolutionCheck(level=3, why={'why': ['quick', 'similar'], 'need': 40, 'similar': 95,
                                            'similar_to': 7})
        with translation.override('ru'):
            labels = sc.reasons(check, {7: 'Иванов'})
        self.assertEqual(labels,
                         ['Решено слишком быстро (нужно от 40 с)', 'Совпадает с решением другого (Иванов): 95%'])


class WorkVerdictTests(TestCase):
    def test_caps(self):
        cfg = work_checks.config({})
        self.assertEqual([work_checks.capped(10, 10, level, cfg) for level in (0, 1, 2, 3)], [10, 5.0, 5.0, 0.0])
        self.assertEqual(work_checks.config({'cheat_caps': 'bad'})['caps'], cfg['caps'])

    def test_levels(self):
        cfg = work_checks.config({})
        self.assertEqual(work_checks.level_from(0, 0, 95, 500, cfg), 3)
        self.assertEqual(work_checks.level_from(0, 2, 0, 500, cfg), 1)
        self.assertEqual(work_checks.level_from(0, 0, 0, 500, cfg), 0)
        self.assertEqual(work_checks.level_from(2, 0, 0, 500, cfg), 1)
        self.assertEqual(work_checks.level_from(3, 0, 0, 500, cfg), 2)
        self.assertEqual(work_checks.level_from(2, 2, 0, 500, cfg), 2)   # by hand: never level 3
        self.assertEqual(work_checks.level_from(9, 2, 0, 500, cfg), 2)
        self.assertEqual(work_checks.level_from(0, 0, 0, 500, cfg, copied=True), 3)
        self.assertEqual(work_checks.level_from(5, 2, 0, 5, cfg), 0)

    def test_generated_look_of_an_answer(self):
        self.assertEqual(work_checks.looks('Конечно! Вот решение:\n```python\nprint(1)\n```'), ['chat', 'markdown'])
        self.assertEqual(work_checks.looks('n = int(input())\nprint(n * 2)'), [])
        self.assertEqual(work_checks.look_style(work_checks.looks(GENERATED)), 2)


@override_settings(OLYMP_SUBMISSION_COOLDOWN=0, DMOJ_SUBMISSION_LIMIT=100, DMOJ_SUBMISSION_RATELIMIT=100)
@mock.patch('judge.models.Submission.judge')
class SolutionCheckTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.language, _ = Language.objects.get_or_create(
            key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python', 'ace': 'python', 'pygments': 'python3'})
        judge = Judge.objects.create(name='copy-judge', auth_key='x', online=True)
        judge.runtimes.add(self.language)
        self.problem = create_problem('copy1', is_public=True, allowed_languages=['PY3'])
        self.free = create_problem('copy2', is_public=True, allowed_languages=['PY3'])
        judge.problems.add(self.problem, self.free)
        self.course = make_course(self.teacher, title='Курс', certificate=True, pass_percent=60)
        self.lesson = add_lesson(self.course)
        self.block = add_block(self.lesson, CourseBlock.PROBLEM, points=10, problem=self.problem,
                               data={'pass_percent': 100})
        self.enrollment = opened(self.enroll(self.course))
        self.client = self.login(self.student)

    def submit(self, signals, problem=None, code=CODE, client=None):
        problem = problem or self.problem
        response = (client or self.client).post(reverse('problem_submit', args=[problem.code]), {
            'language': self.language.id, 'source': code,
            'signals': signals if isinstance(signals, str) else json.dumps(signals)})
        self.assertEqual(response.status_code, 302)
        return Submission.objects.filter(problem=problem).latest('id')

    def accept(self, submission):
        Submission.objects.filter(id=submission.id).update(status='D', result='AC', case_points=10, case_total=10)

    def score(self):
        progress = logic.build_progress(CourseEnrollment.objects.get(id=self.enrollment.id))
        return progress.states[self.block.id].score

    def test_typed_solution_counts_toward_the_course(self, judge):
        submission = self.submit(typed(spent=10 ** 6))
        self.assertEqual(submission.cheat_check.level, 0)
        self.accept(submission)
        self.assertEqual(self.score(), 10)

    def test_pasted_solution_does_not_count(self, judge):
        submission = self.submit({'typed': 2, 'pasted': sc.length(CODE), 'base': 0})
        check = submission.cheat_check
        self.assertEqual((check.level, check.why['why'], check.signals['pasted']), (3, ['paste'], sc.length(CODE)))
        self.accept(submission)
        self.assertEqual(self.score(), 0)
        # The problem itself is still solved.
        self.assertEqual(Submission.objects.get(id=submission.id).result, 'AC')

    def test_code_sent_without_the_editor_does_not_count(self, judge):
        for signals in ('', '{"file": 1}', 'garbage'):
            submission = self.submit(signals)
            self.assertEqual(submission.cheat_check.why['why'], ['editor'], signals)

    def test_problems_outside_courses_are_not_checked(self, judge):
        submission = self.submit('', problem=self.free)
        self.assertFalse(SolutionCheck.objects.filter(submission=submission).exists())

    def test_opening_is_remembered_for_course_problems_only(self, judge):
        self.client.get(reverse('problem_detail', args=[self.problem.code]))
        self.client.get(reverse('problem_detail', args=[self.free.code]))
        self.client.get(reverse('problem_submit', args=[self.problem.code]))
        self.assertEqual(list(ProblemOpen.objects.values_list('problem_id', flat=True)), [self.problem.id])

    def test_solved_too_soon_after_opening(self, judge):
        self.client.get(reverse('problem_detail', args=[self.problem.code]))
        submission = self.submit(typed())
        self.assertEqual((submission.cheat_check.level, submission.cheat_check.why['why']), (1, ['quick']))
        # Typed by hand: half the points, and the problem counts as solved.
        self.accept(submission)
        progress = logic.build_progress(CourseEnrollment.objects.get(id=self.enrollment.id))
        self.assertEqual((progress.states[self.block.id].score, progress.states[self.block.id].done), (5.0, True))
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]) + '?show=code')
        self.assertContains(page, 'Засчитано частично')
        self.assertContains(page, 'Засчитать полностью')

    def test_own_code_is_capped_by_earlier_solutions(self, judge):
        # Code pasted and sent once cannot become "own code" for the next try.
        first = self.submit({'typed': 2, 'pasted': sc.length(CODE), 'base': 0})
        self.assertEqual(first.cheat_check.level, 3)
        second = self.submit({'typed': 3, 'pasted': 0, 'base': sc.length(CODE)})
        self.assertEqual((second.cheat_check.signals['base'], second.cheat_check.level), (0, 3))
        # An honest earlier solution is the learner's own code.
        SolutionCheck.objects.filter(id=first.cheat_check.id).update(cleared=True)
        third = self.submit({'typed': 3, 'pasted': 0, 'base': sc.length(CODE)})
        self.assertEqual((third.cheat_check.signals['base'], third.cheat_check.level), (sc.length(CODE), 0))

    def test_teacher_sees_and_clears_a_held_solution(self, judge):
        submission = self.submit({'typed': 2, 'pasted': sc.length(CODE), 'base': 0})
        self.accept(submission)
        teacher = self.login(self.teacher)
        url = reverse('course_grading', args=[self.course.key]) + '?show=code'
        page = teacher.get(url).content.decode()
        self.assertIn('Код вставлен', page)
        self.assertIn('Не засчитано в курс', page)
        self.assertIn('total += i', page)
        clear = reverse('course_clear_solution', args=[self.course.key, submission.cheat_check.id])
        self.assertEqual(teacher.post(clear, {'result': 'clear'}).status_code, 302)
        self.assertEqual(self.score(), 10)
        self.assertIn('Засчитано', teacher.get(url).content.decode())
        teacher.post(clear, {'result': 'hold'})
        self.assertEqual(self.score(), 0)
        # Not for learners or other teachers.
        self.assertEqual(self.client.post(clear, {'result': 'clear'}).status_code, 404)
        self.assertEqual(self.login(self.other_teacher).post(clear, {'result': 'clear'}).status_code, 404)
        self.assertFalse(SolutionCheck.objects.get(id=submission.cheat_check.id).cleared)

    def test_the_learner_sees_a_short_reason_only(self, judge):
        lesson_url = reverse('course_lesson', args=[self.course.key, self.lesson.id])
        honest = self.submit(typed(spent=10 ** 6))
        self.accept(honest)
        self.assertNotContains(self.client.get(lesson_url), 'data-cheat-label')
        Submission.objects.all().delete()
        pasted = self.submit({'typed': 2, 'pasted': sc.length(CODE), 'base': 0})
        self.accept(pasted)
        page = self.client.get(lesson_url)
        self.assertContains(page, 'Код вставлен, а не набран')
        self.assertNotContains(page, 'Код вставлен<')
        SolutionCheck.objects.filter(submission=pasted).update(level=1, why={'why': ['quick'], 'need': 40})
        page = self.client.get(lesson_url)
        self.assertContains(page, 'Сдано слишком быстро для такого объёма')
        self.assertNotContains(page, '40 с')
        SolutionCheck.objects.filter(submission=pasted).update(level=3, why={'why': ['similar']})
        self.assertContains(self.client.get(lesson_url), 'Совпадает с работой другого студента')
        SolutionCheck.objects.filter(submission=pasted).update(level=1, why={'why': ['look']})
        self.assertContains(self.client.get(lesson_url), 'Похоже на сгенерированный код')
        SolutionCheck.objects.filter(submission=pasted).update(cleared=True)
        self.assertNotContains(self.client.get(lesson_url), 'data-cheat-label')

    def test_no_held_solutions(self, judge):
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]) + '?show=code')
        self.assertContains(page, 'Решений нет.')

    def test_submit_page_sends_the_editor_numbers(self, judge):
        page = self.client.get(reverse('problem_submit', args=[self.problem.code])).content.decode()
        self.assertIn('id="id_signals"', page)
        self.assertIn('editor/typing.js', page)


class RevokeTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.problem = create_problem('copy3', is_public=True)
        self.language, _ = Language.objects.get_or_create(
            key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python', 'ace': 'python', 'pygments': 'python3'})
        self.course = make_course(self.teacher, title='Курс', certificate=True, pass_percent=60)
        lesson = add_lesson(self.course)
        add_block(lesson, CourseBlock.PROBLEM, points=10, problem=self.problem, data={'pass_percent': 100})
        self.enrollment = opened(self.enroll(self.course))

    def solve(self, user=None, code=CODE, date=None, **check):
        user = user or self.student
        submission = Submission.objects.create(user=user.profile, problem=self.problem, language=self.language,
                                               status='D', result='AC', case_points=10, case_total=10)
        if date:
            Submission.objects.filter(id=submission.id).update(date=date)
        SubmissionSource.objects.create(submission=submission, source=code)
        if check:
            SolutionCheck.objects.create(submission=submission, **check)
        return submission

    def finish(self):
        logic.refresh(self.enrollment)
        achievements.evaluate(self.student.profile, notify=False)
        self.enrollment.refresh_from_db()
        self.assertTrue(self.enrollment.certificate_code)
        return self.enrollment.certificate_code

    def test_certificate_kept_while_the_solution_counts(self):
        self.solve(signals={'typed': 100}, level=0, why={})
        self.finish()
        self.assertEqual(course_revoke.recheck(self.enrollment), course_revoke.KEPT)

    def test_held_solution_takes_the_certificate_back(self):
        submission = self.solve()
        code = self.finish()
        self.assertTrue(UserAchievement.objects.filter(profile=self.student.profile, key='course1').exists())
        SolutionCheck.objects.create(submission=submission, signals={}, level=3, why={'why': ['editor']})
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(course_revoke.recheck(self.enrollment), course_revoke.REVOKED)
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)
        self.assertIsNone(self.enrollment.completed_at)
        self.assertEqual(self.enrollment.revoked_certificates[0]['code'], code)
        self.assertFalse(UserAchievement.objects.filter(profile=self.student.profile, key='course1').exists())
        page = self.login(self.student2).get(reverse('course_certificate', args=[code]))
        self.assertEqual(page.status_code, 410)
        self.assertContains(page, 'Сертификат отозван', status_code=410)
        # Nothing more to take back.
        self.assertIsNone(course_revoke.recheck(self.enrollment))

    def test_recount_holds_old_copied_solutions_and_takes_certificates_back(self):
        earlier = timezone.now() - timedelta(days=2)
        self.solve(self.student2, date=earlier)
        self.enroll(self.course, self.student2)
        self.solve(code=COPY, date=earlier + timedelta(hours=1))
        self.finish()
        out = StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_command('course_recheck', '--once', stdout=out)
        self.assertIn('solutions judged: 2, held back: 1', out.getvalue())
        self.assertIn('certificates revoked: 1', out.getvalue())
        held = SolutionCheck.objects.get(submission__user=self.student.profile)
        self.assertEqual((held.level, held.signals, held.why['why']), (3, None, ['similar']))
        self.assertEqual(SolutionCheck.objects.get(submission__user=self.student2.profile).level, 0)
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)
        summary = json.loads(MiscConfig.objects.get(key='course_recheck_v2').value)
        self.assertEqual((summary['total']['held'], summary['total']['revoked']), (1, 1))
        course = summary['courses']['Курс']
        self.assertEqual((course['before']['certificates'], course['after']['certificates']), (1, 0))
        self.assertEqual((course['before']['average'], course['after']['average']), (100, 50))
        self.assertEqual(course['held_by'], {'similar': 1})
        # Once only, and the same result when run again.
        self.assertIn('earlier', self.run_again('--once'))
        again = self.run_again()
        self.assertIn('held back: 1', again)
        self.assertIn('certificates revoked: 0', again)
        self.assertEqual(SolutionCheck.objects.count(), 2)

    def test_recount_gives_back_old_solutions_halved_for_the_time_between_them(self):
        mine = self.solve(signals=None, level=1, why={'why': ['rush'], 'gap': 3})
        self.assertIn('raised: 1, learners affected: 1, learners with points given back: 1', self.run_again())
        check = SolutionCheck.objects.get(submission=mine)
        self.assertEqual((check.level, check.why['why']), (0, []))
        self.finish()

    def test_recount_keeps_a_solution_a_teacher_cleared(self):
        self.solve(self.student2, date=timezone.now() - timedelta(days=2))
        mine = self.solve(code=COPY)
        SolutionCheck.objects.create(submission=mine, signals=None, level=3, why={'why': ['similar']}, cleared=True)
        code = self.finish()
        self.run_again()
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.certificate_code, code)
        self.assertTrue(SolutionCheck.objects.get(submission=mine).cleared)

    def run_again(self, *args):
        out = StringIO()
        call_command('course_recheck', *args, stdout=out)
        return out.getvalue()


ESSAY = ('Алгоритм это точная последовательность действий которая приводит к нужному результату за конечное число '
         'шагов. Свойства алгоритма: дискретность, понятность, определенность, результативность и массовость. '
         'Алгоритм можно записать словами, блок-схемой или на языке программирования.')


class WorkRecountTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Курс', certificate=True, pass_percent=60)
        lesson = add_lesson(self.course)
        self.task = add_block(lesson, CourseBlock.ASSIGNMENT, points=10, text='Что такое алгоритм?')
        self.enrollment = opened(self.enroll(self.course))
        self.other = self.enroll(self.course, self.student2)

    def work(self, enrollment, text, when, **fields):
        fields.setdefault('status', CourseWork.GRADED)
        fields.setdefault('grade', 10)
        work = CourseWork.objects.create(enrollment=enrollment, block=self.task, text=text, **fields)
        CourseWork.objects.filter(id=work.id).update(submitted=when)
        return work

    def test_copied_work_is_zeroed_and_the_certificate_taken_back(self):
        earlier = timezone.now() - timedelta(days=3)
        first = self.work(self.other, ESSAY, earlier)
        copied = self.work(self.enrollment, ESSAY + ' Конец.', earlier + timedelta(hours=2))
        teacher_graded = self.work(self.enrollment, ESSAY, earlier + timedelta(hours=3),
                                   graded_by=self.teacher.profile)
        teacher_graded.delete()   # only the newest work of a learner counts; this one just must not crash
        logic.refresh(self.enrollment)
        self.enrollment.refresh_from_db()
        self.assertTrue(self.enrollment.certificate_code)
        out = StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_command('course_recheck', stdout=out)
        self.assertIn('Works judged: 2, lowered: 1, zeroed: 1', out.getvalue())
        copied.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual((copied.grade, copied.ai_original_grade, copied.ai_level), (0.0, 10, 3))
        self.assertEqual(copied.signals['why'], ['similar'])
        self.assertEqual(copied.signals['similar_to'], first.id)
        self.assertEqual((first.grade, first.ai_level), (10, 0))
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)
        # The teacher sees it among the suspicious works with the reason, and may grade it by hand.
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]) + '?show=suspect')
        self.assertContains(page, 'Совпадает с работой другого')

    def test_old_works_handed_in_one_after_another_keep_their_points(self):
        earlier = timezone.now() - timedelta(days=3)
        other_task = add_block(self.task.lesson, CourseBlock.ASSIGNMENT, points=10, text='Что такое программа?')
        CourseWork.objects.filter(id=CourseWork.objects.create(
            enrollment=self.enrollment, block=other_task, text=ESSAY.replace('Алгоритм', 'Программа'),
            status=CourseWork.GRADED, grade=10).id).update(submitted=earlier)
        halved = self.work(self.enrollment, ESSAY, earlier + timedelta(seconds=20), grade=5.0,
                           ai_original_grade=10, ai_level=2, signals={'why': ['rush']})
        call_command('course_recheck', stdout=StringIO())
        halved.refresh_from_db()
        self.assertEqual((halved.grade, halved.ai_level), (10, 0))

    def test_a_work_graded_by_the_teacher_stays(self):
        earlier = timezone.now() - timedelta(days=3)
        self.work(self.other, ESSAY, earlier)
        mine = self.work(self.enrollment, ESSAY, earlier + timedelta(hours=1), graded_by=self.teacher.profile)
        call_command('course_recheck', stdout=StringIO())
        mine.refresh_from_db()
        self.assertEqual(mine.grade, 10)


class PassMarkTests(CourseBase):
    """A regular course: every required lesson and at least 60% of the points; school subjects keep their rules."""

    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Курс', certificate=True, pass_percent=0)
        lesson = add_lesson(self.course)
        self.task = add_block(lesson, CourseBlock.ASSIGNMENT, points=10, text='Что такое алгоритм?')
        self.enrollment = opened(self.enroll(self.course))

    def graded(self, grade):
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text=ESSAY, status=CourseWork.GRADED,
                                  grade=grade, graded_by=self.teacher.profile)
        logic.refresh(self.enrollment)
        self.enrollment.refresh_from_db()
        return self.enrollment.certificate_code

    def test_new_regular_courses_need_60_percent(self):
        self.assertEqual(make_course(self.teacher).pass_percent, 60)
        self.login(self.teacher).post(reverse('course_new'), {'title': 'Python', 'instructor_name': 'Учитель'})
        self.assertEqual(Course.objects.get(title='Python').pass_percent, 60)
        self.login(self.teacher).post(reverse('course_new'), {'title': 'Алгебра 9', 'kind': 'school',
                                                              'instructor_name': 'Учитель'})
        self.assertEqual(Course.objects.get(title='Алгебра 9').pass_percent, 0)

    def test_a_course_that_becomes_a_subject_passes_by_marks(self):
        Course.objects.filter(id=self.course.id).update(pass_percent=60)
        grading = {'action': 'save', 'section': 'grading', 'show': 'five', 'method': 'marks', 'periods': '4'}
        self.login(self.teacher).post(reverse('course_system', args=[self.course.key]), dict(grading, kind='school'))
        self.course.refresh_from_db()
        self.assertEqual((self.course.kind, self.course.pass_percent), (Course.SCHOOL, 0))
        self.login(self.teacher).post(reverse('course_system', args=[self.course.key]), dict(grading, kind=''))
        self.course.refresh_from_db()
        self.assertEqual((self.course.kind, self.course.pass_percent), ('', 60))

    def test_an_empty_pass_mark_in_the_settings_means_60(self):
        self.login(self.teacher).post(reverse('course_system', args=[self.course.key]),
                                      {'action': 'save', 'section': 'certificate', 'certificate': 'on',
                                       'pass_percent': ''})
        self.course.refresh_from_db()
        self.assertEqual(self.course.pass_percent, 60)

    def test_below_the_pass_mark_there_is_no_certificate(self):
        Course.objects.filter(id=self.course.id).update(pass_percent=60)
        self.enrollment = CourseEnrollment.objects.get(id=self.enrollment.id)
        self.assertIsNone(self.graded(5))
        self.assertFalse(logic.build_progress(self.enrollment).finished)

    def test_the_migration_sets_60_percent_for_regular_courses_only(self):
        migration = import_module('judge.migrations.0256_course_pass_mark')
        Course.objects.filter(id=self.course.id).update(grading={'need_lessons': 70, 'cert': 'percent'})
        school = make_course(self.teacher, kind=Course.SCHOOL, pass_percent=0, grading={'need_lessons': 80})
        migration.pass_mark(django_apps, None)
        self.course.refresh_from_db()
        school.refresh_from_db()
        self.assertEqual((self.course.pass_percent, self.course.grading), (60, {'cert': 'percent'}))
        self.assertEqual((school.pass_percent, school.grading), (0, {'need_lessons': 80}))

    def test_recount_takes_back_certificates_below_the_pass_mark(self):
        code = self.graded(5)
        self.assertTrue(code)
        Course.objects.filter(id=self.course.id).update(pass_percent=60)
        out = StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_command('course_recheck', '--once', stdout=out)
        self.assertIn('certificates revoked: 1', out.getvalue())
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)
        self.assertEqual(self.enrollment.revoked_certificates[0]['code'], code)
        self.assertEqual(CourseWork.objects.get().grade, 5)   # the teacher's grade stays
        course = json.loads(MiscConfig.objects.get(key='course_recheck_v2').value)['courses']['Курс']
        self.assertEqual((course['before']['certificates'], course['after']['certificates']), (1, 0))
        self.assertEqual((course['before']['below_pass'], course['before']['pass_percent']), (1, 60))

    def test_at_the_pass_mark_the_certificate_stays(self):
        code = self.graded(6)
        Course.objects.filter(id=self.course.id).update(pass_percent=60)
        call_command('course_recheck', stdout=StringIO())
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.certificate_code, code)

    def test_school_subjects_ignore_the_regular_pass_mark(self):
        Course.objects.filter(id=self.course.id).update(kind=Course.SCHOOL, pass_percent=60)
        self.course.refresh_from_db()
        progress = logic.build_progress(self.enrollment)
        progress.score_percent = 50
        self.assertFalse(course_revoke.below_pass(self.course, progress))
