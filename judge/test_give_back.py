"""70% of the points old course work lost on 18.12.2026 given back (judge/utils/give_back.py)."""
import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command

from judge.models import (CourseBlock, CourseEnrollment, CourseWork, Language, MiscConfig, SolutionCheck, Submission,
                          SubmissionSource)
from judge.models.tests.util import create_problem
from judge.test_attempt_reset import OldWorksBase, opened
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import course_grader, course_logic as logic, give_back, quiz_ai

OLD = give_back.OLD_BEFORE - timedelta(days=5)
ESSAY = 'Алгоритм это точная последовательность действий, которая приводит к результату.'


class GiveBackTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Курс', certificate=True, pass_percent=60)
        self.lesson = add_lesson(self.course)
        self.task = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, text='Что такое алгоритм?')
        self.enrollment = opened(self.enroll(self.course))

    def work(self, when=OLD, enrollment=None, block=None, text=ESSAY, **fields):
        fields.setdefault('status', CourseWork.GRADED)
        work = CourseWork.objects.create(enrollment=enrollment or self.enrollment, block=block or self.task,
                                         text=text, **fields)
        CourseWork.objects.filter(id=work.id).update(submitted=when)
        return work

    def run_command(self, *args):
        out = StringIO()
        call_command('course_give_back', *args, stdout=out)
        return out.getvalue()

    def progress(self, **kwargs):
        return logic.build_progress(CourseEnrollment.objects.get(id=self.enrollment.id), **kwargs)

    def test_old_copied_work_keeps_70_percent(self):
        work = self.work(grade=0.0, ai_original_grade=10, ai_level=3, signals={'why': ['paste']})
        self.assertIn('works 1, solutions 0, learners 1', self.run_command())
        work.refresh_from_db()
        self.assertEqual((work.grade, work.signals['restored_from'], work.signals['why']), (7.0, 0.0, ['paste']))
        self.assertEqual(self.progress().score_percent, 70)
        self.assertTrue(self.progress().restored)
        self.assertEqual(self.progress(restored=False).score_percent, 0)
        record = json.loads(MiscConfig.objects.get(key='course_give_back').value)
        self.assertEqual(record['courses']['Курс'], {'works': 1, 'solutions': 0, 'learners': 1})
        # Once only, and nothing is given twice.
        self.assertIn('earlier', self.run_command('--once'))
        self.assertIn('works 0', self.run_command())
        work.refresh_from_db()
        self.assertEqual(work.grade, 7.0)

    def test_halved_work_gets_up_to_70_percent(self):
        work = self.work(grade=5.0, ai_original_grade=10, ai_level=2)
        self.run_command()
        work.refresh_from_db()
        self.assertEqual(work.grade, 7.0)

    def test_old_answer_graded_again_by_the_model_keeps_70_percent_of_full_points(self):
        work = self.work(grade=2.0, ai_original_grade=2.0, checked_by_ai=True)
        CourseWork.objects.filter(id=work.id).update(graded_at=give_back.MODEL_RECHECK_FROM + timedelta(hours=1))
        self.run_command()
        work.refresh_from_db()
        self.assertEqual(work.grade, 7.0)

    def test_what_stays_as_it_is(self):
        def task():
            return add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10)
        kept = [
            self.work(grade=8.0, ai_original_grade=10, ai_level=1),                                # above 70% already
            self.work(block=task(), grade=0.0, ai_original_grade=10, graded_by=self.teacher.profile),  # teacher
            self.work(block=task(), when=give_back.OLD_BEFORE + timedelta(minutes=1), grade=0.0,
                      ai_original_grade=10, ai_level=3),                                          # new work
            self.work(block=task(), text='  ', grade=0.0, ai_original_grade=10, ai_level=3),      # nothing written
            self.work(block=task(), grade=3.0, ai_original_grade=3.0, checked_by_ai=True),        # graded at once
        ]
        before = [w.grade for w in kept]
        self.assertIn('works 0', self.run_command())
        self.assertEqual([CourseWork.objects.get(id=w.id).grade for w in kept], before)

    def test_old_held_solution_counts_70_percent(self):
        problem = create_problem('back1', is_public=True)
        language, _ = Language.objects.get_or_create(
            key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python', 'ace': 'python', 'pygments': 'python3'})
        block = add_block(self.lesson, CourseBlock.PROBLEM, points=10, problem=problem, data={'pass_percent': 100})

        def solve(when, **check):
            submission = Submission.objects.create(user=self.student.profile, problem=problem, language=language,
                                                   status='D', result='AC', case_points=10, case_total=10)
            Submission.objects.filter(id=submission.id).update(date=when)
            SubmissionSource.objects.create(submission=submission, source='print(1)')
            return SolutionCheck.objects.create(submission=submission, **check)
        old = solve(OLD, signals=None, level=3, why={'why': ['similar']})
        new = solve(give_back.OLD_BEFORE + timedelta(hours=1), signals={'pasted': 9}, level=3, why={'why': ['paste']})
        self.assertIn('solutions 1', self.run_command())
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual((old.restored, new.restored), (70, 0))
        state = self.progress().states[block.id]
        self.assertEqual((state.score, state.done), (7.0, False))
        self.assertTrue(self.progress().restored)
        self.assertEqual(self.progress(restored=False).states[block.id].score, 0)

    def test_no_certificate_for_points_given_back(self):
        self.work(grade=0.0, ai_original_grade=10, ai_level=3)
        self.run_command()
        logic.refresh(self.enrollment)
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)
        self.assertIsNone(self.enrollment.completed_at)
        # Earned again by a new work: the certificate comes.
        self.work(when=give_back.OLD_BEFORE + timedelta(days=1), grade=10.0, ai_original_grade=10)
        logic.refresh(CourseEnrollment.objects.get(id=self.enrollment.id))
        self.enrollment.refresh_from_db()
        self.assertTrue(self.enrollment.certificate_code)

    def test_regular_course_still_finishes_on_points_earned_beside_points_given_back(self):
        other = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10)
        self.work(grade=0.0, ai_original_grade=10, ai_level=3)
        self.work(block=other, grade=10.0, ai_original_grade=10)
        self.run_command()
        self.assertEqual((self.progress().score_percent, self.progress(restored=False).score_percent), (85, 50))
        logic.refresh(self.enrollment)
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)   # 50% earned is below the pass mark of 60%


class GiveBackModelTests(OldWorksBase):
    def test_old_answer_the_model_grades_later_keeps_70_percent(self):
        work = self.work(text='hello')
        CourseWork.objects.filter(id=work.id).update(submitted=OLD)
        with self.reply(20):
            fields = course_grader.recheck(work.id)
        work.refresh_from_db()
        self.assertEqual((work.grade, work.signals['restored_from'], fields['old_grade']), (7.0, 2.0, 10))

    def test_an_empty_old_answer_still_gets_zero(self):
        work = self.work(text='  ')
        CourseWork.objects.filter(id=work.id).update(submitted=OLD)
        with patch.object(quiz_ai, 'ask_gemini'):
            course_grader.recheck(work.id)
        work.refresh_from_db()
        self.assertEqual(work.grade, 0.0)
