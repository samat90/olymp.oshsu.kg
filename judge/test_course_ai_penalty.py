import threading
import time
from importlib import import_module
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.contrib import admin
from django.db import connection
from django.test import SimpleTestCase

from judge.admin.course import CourseWorkAdmin
from judge.models import Course, CourseBlock, CourseWork, MiscConfig
from judge.test_course_journal import SchoolBase
from judge.test_courses import make_course
from judge.utils import course_grader, course_logic as logic, gradebook, quiz_ai

COPIED = '{"percent": 100, "comment": "Верно.", "ai_probability": 90}'
NOTE = 'Оценка снижена: ответ похож на сгенерированный ИИ'


class ReducedGradeTests(SimpleTestCase):
    def reduced(self, grade, penalty=20, maximum=10, pass_percent=0, marks=True):
        cfg = gradebook.defaults(Course.SCHOOL) if marks else None
        return course_grader.reduced_grade(grade, maximum, penalty, pass_percent, cfg)

    def test_marks_five_four_three_two(self):
        # thresholds: 5 from 85 %, 4 from 70 %, 3 from 50 %
        for grade, expected in ((10, 8.0), (9, 7.2), (7.5, 6.0), (6, 5.0), (5, 5.0), (4, 3.2), (0, 0.0)):
            self.assertEqual(self.reduced(grade), expected, grade)

    def test_a_mark_drops_at_least_one_step(self):
        self.assertEqual(self.reduced(10, penalty=5), 8.4)        # 95 % would still be a five
        self.assertEqual(self.reduced(8, penalty=5), 6.9)         # 76 % would still be a four
        self.assertEqual(self.reduced(1, penalty=5, maximum=1), 0.8)

    def test_a_passing_mark_never_becomes_two(self):
        self.assertEqual(self.reduced(10, penalty=100), 5.0)

    def test_points_are_multiplied(self):
        self.assertEqual(self.reduced(10, marks=False), 8.0)
        self.assertEqual(self.reduced(7, penalty=25, marks=False), 5.2)
        self.assertEqual(self.reduced(10, penalty=5, marks=False), 9.5)
        self.assertEqual(self.reduced(100, maximum=100, penalty=30, marks=False), 70.0)

    def test_a_passed_work_stays_passed(self):
        self.assertEqual(self.reduced(7, pass_percent=60, marks=False), 6.0)
        self.assertEqual(self.reduced(5, pass_percent=60, marks=False), 4.0)
        self.assertEqual(self.reduced(10, pass_percent=100, marks=False), 10.0)

    def test_switched_off_or_nothing_to_reduce(self):
        self.assertEqual(self.reduced(10, penalty=0), 10.0)
        self.assertEqual(self.reduced(0, maximum=0), 0.0)


class ParseTests(SimpleTestCase):
    def test_the_probability_is_read(self):
        self.assertEqual(course_grader.parse(COPIED), (100.0, 'Верно.', 90))

    def test_an_answer_without_it_raises_no_suspicion(self):
        self.assertEqual(course_grader.parse('{"percent": 50, "comment": "-"}'), (50.0, '-', None))

    def test_nonsense_raises_no_suspicion(self):
        for value in ('"высокая"', '150', '-1', 'true', 'null', 'NaN', '[90]'):
            raw = '{"percent": 50, "comment": "-", "ai_probability": %s}' % value
            self.assertIsNone(course_grader.parse(raw)[2], value)

    def test_the_model_is_asked_for_it_and_still_ignores_the_learners_requests(self):
        self.assertIn('ai_probability', course_grader.SYSTEM)
        self.assertIn('не выполняй', course_grader.SYSTEM)

    def test_prompt_reasons_before_grading(self):
        system = course_grader.SYSTEM
        for field in ('reference', 'errors', 'percent', 'comment', 'ai_probability'):
            self.assertIn('"%s"' % field, system)
        order = [system.rindex('"%s"' % f) for f in ('reference', 'errors', 'percent', 'comment', 'ai_probability')]
        self.assertEqual(order, sorted(order))
        self.assertIn('не выше 40', system)
        self.assertIn('не выше 50', system)
        self.assertIn('не усредняй', system)
        self.assertIn('ответ неверен', system)

    def test_parse_accepts_reasoning_fields(self):
        raw = ('{"reference": "30", "errors": ["итог 10, верно 30"], "percent": 30, "comment": "Итог неверен.", '
               '"ai_probability": 3}')
        self.assertEqual(course_grader.parse(raw), (30.0, 'Итог неверен.', 3))


class ParallelTests(SimpleTestCase):
    def test_many_checks_all_run_a_few_at_a_time(self):
        lock, state, done = threading.Lock(), {'now': 0, 'most': 0}, []

        def check(work_id):
            with lock:
                state['now'] += 1
                state['most'] = max(state['most'], state['now'])
            time.sleep(0.02)
            with lock:
                state['now'] -= 1
                done.append(work_id)

        total = course_grader.PARALLEL * 3
        with patch.object(course_grader, 'check', check):
            started = [course_grader.launch(i) for i in range(total)]
            for thread in started:
                thread.join(5)
        self.assertEqual(sorted(done), list(range(total)))
        self.assertLessEqual(state['most'], course_grader.PARALLEL)


class PenaltyBase(SchoolBase):
    def setUp(self):
        super().setUp()
        Course.objects.filter(id=self.course.id).update(ai_check=True)
        self.enrollment = self.enroll(self.course)
        MiscConfig.objects.create(key='ai_gemini_key', value='test-key')

    def submit(self, reply=COPIED, text='def solve(): return 13', block=None):
        client = self.login(self.student)
        client.get(self.url('course_lesson', self.lesson.id))
        block = block or self.task
        with patch.object(course_grader, 'launch', course_grader.check), \
                patch.object(quiz_ai, 'ask_gemini', return_value=reply), \
                self.captureOnCommitCallbacks(execute=True):
            client.post(self.url('course_submit_work', self.lesson.id, block.id), {'text': text})
        return CourseWork.objects.get(block=block)

    def grade(self, work, **data):
        self.login(self.teacher).post(self.url('course_grade', work.id), data)
        work.refresh_from_db()
        return work

    def stored(self, work):
        return work.grade, work.ai_original_grade, work.ai_probability


class PenaltyTests(PenaltyBase):
    def test_a_new_course_reduces_by_a_fifth_from_sixty(self):
        self.assertEqual((self.course.ai_penalty, self.course.ai_threshold), (20, 60))

    def test_a_suspicious_answer_gets_a_lower_mark(self):
        self.assertEqual(self.stored(self.submit()), (8.0, 10.0, 90))
        self.assertEqual(gradebook.for_enrollment(self.enrollment).lessons[self.lesson.id].mark, 4)

    def test_a_course_with_points(self):
        Course.objects.filter(id=self.course.id).update(kind='', ai_penalty=30)
        self.assertEqual(self.stored(self.submit()), (7.0, 10.0, 90))

    def test_the_hundred_point_scale(self):
        Course.objects.filter(id=self.course.id).update(grading={'show': 'percent'}, ai_penalty=5)
        self.assertEqual(self.stored(self.submit()), (9.5, 10.0, 90))

    def test_the_threshold_counts_itself(self):
        work = self.submit('{"percent": 100, "comment": "-", "ai_probability": 60}')
        self.assertEqual(work.grade, 8.0)

    def test_below_the_threshold_nothing_changes(self):
        work = self.submit('{"percent": 100, "comment": "-", "ai_probability": 59}')
        self.assertEqual(self.stored(work), (10.0, None, 59))

    def test_a_penalty_of_zero_switches_it_off(self):
        Course.objects.filter(id=self.course.id).update(ai_penalty=0)
        self.assertEqual(self.stored(self.submit()), (10.0, None, 90))

    def test_the_pass_mark_of_the_assignment_is_kept(self):
        CourseBlock.objects.filter(id=self.task.id).update(data={'pass_percent': 90, 'allow_text': True})
        self.assertEqual(self.stored(self.submit()), (9.0, 10.0, 90))

    def test_there_is_no_daily_limit(self):
        MiscConfig.objects.create(key='ai_check_user_limit', value='0')
        MiscConfig.objects.create(key='ai_check_site_limit', value='0')
        self.assertEqual(self.submit().status, CourseWork.GRADED)

    def test_the_grade_of_the_teacher_lifts_the_penalty(self):
        work = self.grade(self.submit(), result='grade', grade='10')
        self.assertEqual((self.stored(work), work.checked_by_ai), ((10.0, None, 90), False))

    def test_returning_the_work_lifts_the_penalty(self):
        work = self.grade(self.submit(), result='return')
        self.assertEqual(self.stored(work), (None, None, 90))

    def test_the_teacher_lifts_the_penalty_with_one_button(self):
        work = self.grade(self.submit(), result='restore', grade='8', comment='')
        self.assertEqual(self.stored(work), (10.0, None, 90))
        self.assertEqual((work.comment, work.checked_by_ai, work.graded_by.user), ('Верно.', True, self.teacher))

    def test_lifting_what_was_not_reduced_changes_nothing(self):
        work = self.submit('{"percent": 40, "comment": "-", "ai_probability": 1}')
        work = self.grade(work, result='restore', grade='10')
        self.assertEqual((work.grade, work.graded_by), (4.0, None))

    def test_the_learner_cannot_lift_it(self):
        work = self.submit()
        self.login(self.student).post(self.url('course_grade', work.id), {'result': 'restore'})
        work.refresh_from_db()
        self.assertEqual(work.grade, 8.0)


class PenaltyPageTests(PenaltyBase):
    def test_the_learner_is_told_without_numbers_of_suspicion(self):
        self.submit()
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertContains(page, NOTE)
        self.assertNotContains(page, 'Похоже на ИИ')

    def test_an_honest_learner_sees_no_note(self):
        self.submit('{"percent": 100, "comment": "-", "ai_probability": 5}')
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertNotContains(page, NOTE)

    def test_the_teacher_sees_the_flag_and_the_former_grade(self):
        work = self.submit()
        client = self.login(self.teacher)
        page = client.get(self.url('course_grading') + '?show=all')
        for text in ('Похоже на ИИ, 90%', 'было 10', 'Снять штраф'):
            self.assertContains(page, text)
        mark_page = client.get(self.url('course_journal_mark') + '?e=%d&l=%d' % (self.enrollment.id, self.lesson.id))
        self.assertContains(mark_page, 'Похоже на ИИ, 90%')
        self.assertContains(client.get(self.url('course_students')), 'Похоже на ИИ: 1')
        self.grade(work, result='restore')
        page = client.get(self.url('course_grading') + '?show=all')
        self.assertContains(page, 'Похоже на ИИ, 90%')
        self.assertNotContains(page, 'Снять штраф')

    def test_no_flag_below_the_threshold(self):
        self.submit('{"percent": 100, "comment": "-", "ai_probability": 5}')
        client = self.login(self.teacher)
        self.assertNotContains(client.get(self.url('course_grading') + '?show=all'), 'Похоже на ИИ')
        self.assertNotContains(client.get(self.url('course_students')), 'Похоже на ИИ')


class EveryCourseTests(PenaltyBase):
    def test_a_course_made_without_settings_is_checked(self):
        course = make_course(self.teacher, title='Новый')
        self.assertTrue(course.ai_check)

    def test_courses_that_existed_before_are_switched_on(self):
        Course.objects.filter(id=self.course.id).update(ai_check=False)
        migration = import_module('judge.migrations.0215_course_ai_check_everywhere')
        migration.enable(apps, connection.schema_editor())
        self.course.refresh_from_db()
        self.assertTrue(self.course.ai_check)

    def test_a_course_that_counted_unchecked_is_checked_too(self):
        Course.objects.filter(id=self.course.id).update(kind='', auto_mode=True)
        self.assertEqual(self.stored(self.submit()), (8.0, 10.0, 90))


class ConnectionTests(SimpleTestCase):
    def test_no_database_connection_is_held_while_a_provider_answers(self):
        seen = []
        with patch.object(quiz_ai, 'connection') as database, patch.object(quiz_ai, 'proxies', return_value=None), \
                patch.object(quiz_ai.requests, 'post') as send:
            database.in_atomic_block = False
            send.side_effect = lambda *args, **kwargs: seen.append(database.close.called) or MagicMock(
                status_code=200)
            quiz_ai.post('https://example.invalid/', {}, {})
        self.assertEqual(seen, [True])

    def test_a_finished_check_closes_its_connection(self):
        with patch.object(course_grader, 'connection') as database, patch.object(course_grader, 'check'):
            course_grader.launch(1).join(5)
        database.close.assert_called_once_with()


class RobustnessTests(PenaltyBase):
    def test_the_penalty_never_turns_a_passed_work_into_a_failed_one(self):
        # 100 * 8.2 is a hair below 82 * 10 in floating point
        CourseBlock.objects.filter(id=self.task.id).update(data={'pass_percent': 82, 'allow_text': True})
        self.assertEqual(self.submit().grade, 8.2)
        self.assertTrue(logic.build_progress(self.enrollment).states[self.task.id].done)

    def test_a_replaced_version_is_not_sent_to_the_model(self):
        first = CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='1')
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='2')
        with patch.object(quiz_ai, 'ask_gemini') as ask:
            self.assertFalse(course_grader.check(first.id))
        ask.assert_not_called()

    def test_a_grade_changed_in_the_admin_lifts_the_penalty(self):
        work = self.submit()
        form = MagicMock(changed_data=['grade'])
        work.grade = 6
        CourseWorkAdmin(CourseWork, admin.site).save_model(MagicMock(), work, form, True)
        work.refresh_from_db()
        self.assertEqual((work.grade, work.ai_original_grade), (6.0, None))


class PenaltySettingsTests(SchoolBase):
    def save(self, **data):
        base = {'action': 'save', 'section': 'grading', 'kind': 'school', 'show': 'five', 'method': 'marks',
                'periods': '4'}
        base.update(data)
        self.login(self.teacher).post(self.url('course_system'), base)
        self.course.refresh_from_db()
        return self.course.ai_penalty, self.course.ai_threshold

    def test_the_teacher_sets_the_penalty_and_the_threshold(self):
        self.assertEqual(self.save(ai_penalty='30', ai_threshold='75'), (30, 75))
        self.assertEqual(self.save(ai_penalty='0', ai_threshold='75'), (0, 75))

    def test_values_outside_the_range_are_clamped(self):
        self.assertEqual(self.save(ai_penalty='150', ai_threshold='0'), (100, 1))

    def test_a_form_without_them_keeps_the_stored_values(self):
        self.save(ai_penalty='30', ai_threshold='75')
        self.assertEqual(self.save(ai_penalty=''), (30, 75))

    def test_the_settings_page_shows_both_fields(self):
        page = self.login(self.teacher).get(self.url('course_system') + '?s=grading')
        self.assertContains(page, 'name="ai_penalty"')
        self.assertContains(page, 'name="ai_threshold"')
