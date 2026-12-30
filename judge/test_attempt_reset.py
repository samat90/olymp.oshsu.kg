import json
from importlib import import_module
from io import StringIO
from unittest.mock import patch

from django.apps import apps
from django.core.management import call_command
from django.utils import timezone

from judge.models import (Course, CourseAttempt, CourseBlock, CourseEnrollment, CourseOption, CourseProgress,
                          CourseQuestion, CourseWork, MiscConfig, UserAchievement)
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.test_course_journal import own_key
from judge.utils import achievements, attempt_reset, course_grader, course_logic, quiz_ai

reset_migration = import_module('judge.migrations.0254_delete_first_answer_attempts')


def first_right_test(lesson, questions=3, right=(0, 0, 0)):
    """A test of single choice questions; `right` is the position (by creation) of each right option."""
    block = add_block(lesson, CourseBlock.TEST)
    for n in range(questions):
        question = CourseQuestion.objects.create(block=block, type=CourseQuestion.SINGLE, text='Q%d?' % n,
                                                 points=1, order=n)
        options = [CourseOption(question=question, text='o%d' % k, is_correct=k == right[n], order=k)
                   for k in range(4)]
        # The order shown now may differ from the creation order; only the creation order (the id) counts.
        for option, order in zip(options, (2, 0, 3, 1)):
            option.order = order
            option.save()
    return block


def opened(enrollment):
    """The learner opened every lesson (a lesson counts as done only then)."""
    for lesson in enrollment.course.lessons.all():
        CourseProgress.objects.get_or_create(enrollment=enrollment, lesson=lesson,
                                             defaults={'marked_at': timezone.now()})
    return enrollment


def full_attempt(enrollment, block):
    questions = block.questions.count()
    return CourseAttempt.objects.create(enrollment=enrollment, block=block, score=questions, total=questions)


class DetectionTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Свой курс')
        self.lesson = add_lesson(self.course)

    def blocks(self):
        return attempt_reset.first_right_blocks(CourseBlock, CourseOption)

    def test_all_first_is_found(self):
        block = first_right_test(self.lesson)
        self.assertEqual(self.blocks(), [block.id])

    def test_varied_answers_are_not(self):
        first_right_test(self.lesson, right=(0, 2, 1))
        first_right_test(self.lesson, questions=4, right=(1, 3, 2, 0))
        self.assertEqual(self.blocks(), [])

    def test_four_of_five_first_still_counts(self):
        block = first_right_test(self.lesson, questions=5, right=(0, 0, 0, 0, 2))
        self.assertEqual(self.blocks(), [block.id])

    def test_short_tests_count_only_in_ready_made_courses(self):
        first_right_test(self.lesson, questions=2, right=(0, 0))
        self.assertEqual(self.blocks(), [])
        ready = make_course(self.teacher, title='Python')
        Course.objects.filter(id=ready.id).update(key='python')
        block = first_right_test(add_lesson(ready), questions=2, right=(0, 0))
        self.assertEqual(self.blocks(), [block.id])

    def test_questions_with_several_right_options_do_not_count(self):
        block = first_right_test(self.lesson, questions=4, right=(0, 0, 0, 0))
        block.questions.first().options.update(is_correct=True)
        self.assertEqual(self.blocks(), [block.id])   # still 3 of 3 counted questions
        for question in block.questions.all()[1:]:
            question.options.update(is_correct=True)
        self.assertEqual(self.blocks(), [])


class MigrationTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Курс', certificate=True)
        lesson = add_lesson(self.course)
        self.bad = first_right_test(lesson)
        self.good = first_right_test(lesson, right=(1, 3, 2))
        self.enrollment = opened(self.enroll(self.course))
        self.bad_attempt = full_attempt(self.enrollment, self.bad)
        self.good_attempt = full_attempt(self.enrollment, self.good)
        course_logic.refresh(self.enrollment)
        achievements.evaluate(self.student.profile, notify=False)
        self.enrollment.refresh_from_db()

    def run_migration(self):
        with patch('builtins.print'):
            reset_migration.forwards(apps, None)
        self.enrollment.refresh_from_db()

    def test_the_course_was_finished_before(self):
        self.assertIsNotNone(self.enrollment.completed_at)
        self.assertTrue(self.enrollment.certificate_code)
        self.assertTrue(UserAchievement.objects.filter(profile=self.student.profile, key='course1').exists())

    def test_only_the_affected_attempts_go(self):
        self.run_migration()
        self.assertFalse(CourseAttempt.objects.filter(id=self.bad_attempt.id).exists())
        self.assertTrue(CourseAttempt.objects.filter(id=self.good_attempt.id).exists())

    def test_the_course_certificate_and_achievement_are_taken_back(self):
        code = self.enrollment.certificate_code
        self.run_migration()
        self.assertIsNone(self.enrollment.completed_at)
        self.assertIsNone(self.enrollment.certificate_code)
        self.assertFalse(UserAchievement.objects.filter(profile=self.student.profile, key='course1').exists())
        self.assertEqual(achievements.metrics(self.student.profile)['courses'], 0)
        record = json.loads(MiscConfig.objects.get(key='first_answer_reset').value)
        self.assertEqual(record, {'attempts': 1, 'tests': 1, 'learners': 1, 'courses_unfinished': 1,
                                  'certificates': 1, 'achievements': 2})   # course1 and cert1
        # The test taken again: the course is finished again, with a new certificate number.
        full_attempt(self.enrollment, self.bad)
        course_logic.refresh(self.enrollment)
        self.enrollment.refresh_from_db()
        self.assertIsNotNone(self.enrollment.completed_at)
        self.assertTrue(self.enrollment.certificate_code)
        self.assertNotEqual(self.enrollment.certificate_code, code)
        self.assertGreater(course_logic.CERT_RE.match(self.enrollment.certificate_code).group(2),
                           course_logic.CERT_RE.match(code).group(2))

    def test_a_course_finished_without_that_test_keeps_its_certificate(self):
        other = make_course(self.teacher, title='Другой', certificate=True)
        test = first_right_test(add_lesson(other), right=(2, 1, 3))
        enrollment = opened(self.enroll(other))
        full_attempt(enrollment, test)
        course_logic.refresh(enrollment)
        code = CourseEnrollment.objects.get(id=enrollment.id).certificate_code
        self.run_migration()
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.certificate_code, code)
        self.assertIsNotNone(enrollment.completed_at)

    def test_nothing_to_delete_writes_nothing(self):
        self.run_migration()
        MiscConfig.objects.filter(key='first_answer_reset').delete()
        self.run_migration()
        self.assertFalse(MiscConfig.objects.filter(key='first_answer_reset').exists())


class OldWorksBase(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Курс', certificate=True, ai_check=True, pass_percent=60)
        self.lesson = add_lesson(self.course)
        self.task = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, text='Напишите программу.')
        self.enrollment = opened(self.enroll(self.course))
        MiscConfig.objects.create(key='ai_gemini_key', value='test-key')
        own_key(self.teacher)

    def work(self, text='print(1)', **fields):
        fields.setdefault('status', CourseWork.GRADED)
        fields.setdefault('grade', 10)
        return CourseWork.objects.create(enrollment=fields.pop('enrollment', self.enrollment),
                                         block=fields.pop('block', self.task), text=text, **fields)

    def reply(self, percent, probability=10):
        return patch.object(quiz_ai, 'ask_gemini',
                            return_value='{"percent": %d, "ai_probability": %d}' % (percent, probability))


class OldWorksTests(OldWorksBase):
    def test_which_works_are_checked_again(self):
        def task():
            return add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10)
        plain = self.work()
        self.work(block=task(), file='course_works/a.txt')
        self.work(block=task(), graded_by=self.teacher.profile)
        self.work(block=task(), checked_by_ai=True)
        self.work(block=task(), status=CourseWork.PENDING)
        older = self.work(enrollment=self.enroll(self.course, self.student2))
        newer = self.work(enrollment=older.enrollment)
        off = make_course(self.teacher, title='Без проверки', ai_check=False)
        off_task = add_block(add_lesson(off), CourseBlock.ASSIGNMENT, points=10)
        self.work(enrollment=self.enroll(off), block=off_task)
        self.assertEqual(sorted(course_grader.unchecked_old_works().values_list('id', flat=True)),
                         sorted([plain.id, newer.id]))

    def test_junk_gets_the_grade_it_deserves(self):
        work = self.work(text='asdf')
        with self.reply(0):
            fields = course_grader.recheck(work.id)
        work.refresh_from_db()
        self.assertEqual((work.status, work.grade, work.checked_by_ai, fields['old_grade']),
                         (CourseWork.GRADED, 0.0, True, 10))
        self.assertIsNone(course_grader.recheck(work.id))   # checked once only

    def test_an_empty_answer_gets_zero_without_the_model(self):
        work = self.work(text='   ')
        with patch.object(quiz_ai, 'ask_gemini') as ask:
            course_grader.recheck(work.id)
        ask.assert_not_called()
        work.refresh_from_db()
        self.assertEqual((work.grade, work.checked_by_ai), (0.0, True))

    def test_a_failed_check_leaves_the_work_as_it_was(self):
        work = self.work()
        with patch.object(quiz_ai, 'ask_gemini', side_effect=quiz_ai.AIError('down')):
            self.assertIsNone(course_grader.recheck(work.id))
        work.refresh_from_db()
        self.assertEqual((work.grade, work.checked_by_ai), (10, False))


class OldWorksCommandTests(OldWorksBase):
    def run_command(self):
        out = StringIO()
        call_command('recheck_old_works', '--limit', '10', stdout=out)
        return out.getvalue()

    def record(self):
        return json.loads(MiscConfig.objects.get(key='old_works_recheck').value)

    def test_lower_grades_take_the_certificate_back(self):
        self.work(text='hello')
        course_logic.refresh(self.enrollment)
        self.enrollment.refresh_from_db()
        self.assertTrue(self.enrollment.certificate_code)
        with self.reply(20):
            self.assertIn('1 checked, 0 left', self.run_command())
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)
        self.assertIsNone(self.enrollment.completed_at)
        record = self.record()
        self.assertEqual((record['checked'], record['lower'], record['left'], record['certificates']), (1, 1, 0, 1))
        self.assertEqual(record['lower_learners'], [self.student.profile.id])
        # Safe to run again: nothing is left, nothing changes.
        with patch.object(quiz_ai, 'ask_gemini') as ask:
            self.assertEqual(self.run_command(), '')
        ask.assert_not_called()
        self.assertEqual(self.record()['checked'], 1)

    def test_a_good_answer_keeps_its_points(self):
        self.work(text='n = int(input())\nprint(n * 2)')
        with self.reply(100):
            self.run_command()
        work = CourseWork.objects.get()
        self.assertEqual((work.grade, work.checked_by_ai), (10.0, True))
        self.assertEqual(self.record()['lower'], 0)

    def test_a_work_the_model_keeps_failing_on_is_skipped_after_three_tries(self):
        work = self.work()
        with patch.object(quiz_ai, 'ask_gemini', side_effect=quiz_ai.AIError('down')):
            for _ in range(3):
                self.run_command()
        self.assertEqual(self.record()['failed'], {str(work.id): 3})
        with patch.object(quiz_ai, 'ask_gemini') as ask:
            self.run_command()
        ask.assert_not_called()

    def test_without_the_model_nothing_happens(self):
        MiscConfig.objects.filter(key='ai_gemini_key').delete()
        work = self.work()
        self.assertIn('not configured', self.run_command())
        work.refresh_from_db()
        self.assertFalse(work.checked_by_ai)
