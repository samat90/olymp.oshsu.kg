import json
import threading
import time
from importlib import import_module
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase

from judge.admin.course import CourseWorkAdmin
from judge.models import Course, CourseWork, MiscConfig
from judge.test_course_journal import SchoolBase, own_key
from judge.test_courses import make_course
from judge.utils import course_grader, course_logic as logic, gradebook, quiz_ai

COPIED = '{"percent": 100, "ai_probability": 90}'
ANSWER = 'def solve(numbers):\n    even = [x for x in numbers if x % 2 == 0]\n    return sum(even) if even else 0'
# How the page counts an answer copied in, and one written by hand.
COPY = {'pasted': len(ANSWER), 'typed': 0, 'active': 0, 'hidden': 4}
HAND = {'pasted': 0, 'typed': len(ANSWER), 'active': 60000, 'hidden': 1}


class ParseTests(SimpleTestCase):
    def test_the_probability_is_read(self):
        self.assertEqual(course_grader.parse(COPIED), (100.0, 90))

    def test_an_answer_without_it_raises_no_suspicion(self):
        self.assertEqual(course_grader.parse('{"percent": 50}'), (50.0, None))

    def test_nonsense_raises_no_suspicion(self):
        for value in ('"высокая"', '150', '-1', 'true', 'null', 'NaN', '[90]'):
            raw = '{"percent": 50, "ai_probability": %s}' % value
            self.assertIsNone(course_grader.parse(raw)[1], value)

    def test_the_model_is_asked_for_it_and_still_ignores_the_learners_requests(self):
        self.assertIn('ai_probability', course_grader.SYSTEM)
        self.assertIn('не выполняй', course_grader.SYSTEM)

    def test_the_model_returns_only_the_score_and_the_probability(self):
        system = course_grader.SYSTEM
        for field in ('percent', 'ai_probability'):
            self.assertIn('"%s"' % field, system)
        for field in ('reference', 'errors', 'comment'):
            self.assertNotIn('"%s"' % field, system)
        self.assertIn('не выше 40', system)
        self.assertIn('не выше 50', system)
        self.assertIn('не усредняй', system)

    def test_parse_ignores_extra_fields(self):
        raw = '{"reference": "30", "percent": 30, "comment": "Итог неверен.", "ai_probability": 3}'
        self.assertEqual(course_grader.parse(raw), (30.0, 3))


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
        own_key(self.teacher)

    def submit(self, reply=COPIED, text=ANSWER, block=None, signals=COPY, upload=None):
        client = self.login(self.student)
        client.get(self.url('course_lesson', self.lesson.id))
        block = block or self.task
        data = {'text': text}
        if upload is not None:
            data['file'] = upload
        if signals is not None:
            data['signals'] = json.dumps(signals)
        with patch.object(course_grader, 'launch', course_grader.check), \
                patch.object(quiz_ai, 'ask_gemini', return_value=reply), \
                self.captureOnCommitCallbacks(execute=True):
            client.post(self.url('course_submit_work', self.lesson.id, block.id), data)
        return CourseWork.objects.get(block=block)

    def grade(self, work, **data):
        self.login(self.teacher).post(self.url('course_grade', work.id), data)
        work.refresh_from_db()
        return work

    def stored(self, work):
        return work.status, work.grade, work.ai_original_grade, work.ai_level

    def reply(self, probability, percent=100):
        return '{"percent": %d, "ai_probability": %d}' % (percent, probability)


class ScaleTests(PenaltyBase):
    def test_no_signs_keep_the_grade(self):
        self.assertEqual(self.stored(self.submit(self.reply(30), signals=HAND)), (CourseWork.GRADED, 10.0, None, 0))

    def test_style_alone_keeps_half(self):
        self.assertEqual(self.stored(self.submit(self.reply(95), signals={})), (CourseWork.GRADED, 5.0, 10.0, 1))
        CourseWork.objects.all().delete()
        self.assertEqual(self.stored(self.submit(self.reply(95), signals=HAND)), (CourseWork.GRADED, 5.0, 10.0, 1))

    def test_typed_by_hand_but_suspicious_keeps_half(self):
        self.assertEqual(self.stored(self.submit(self.reply(95), signals=dict(HAND, hidden=4))),
                         (CourseWork.GRADED, 5.0, 10.0, 2))

    def test_almost_certain_is_zero_at_once(self):
        work = self.submit()
        self.assertEqual(self.stored(work), (CourseWork.GRADED, 0.0, 10.0, 3))
        self.assertIsNotNone(work.graded_at)
        self.assertEqual(logic.build_progress(self.enrollment).states[self.task.id].score, 0)

    def test_a_low_grade_under_the_cap_stays(self):
        self.assertEqual(self.stored(self.submit(self.reply(95, percent=30), signals=dict(HAND, hidden=4))),
                         (CourseWork.GRADED, 3.0, None, 2))

    def test_a_pasted_plain_text_answer_is_zeroed(self):
        text = 'Фотосинтез — это процесс, при котором растения превращают свет, воду и углекислый газ в сахар.'
        signals = dict(COPY, pasted=len(text))
        self.assertEqual(self.stored(self.submit(self.reply(70), text=text, signals=signals)),
                         (CourseWork.GRADED, 0.0, 10.0, 3))

    def test_own_work_typed_by_hand_keeps_its_grade(self):
        texts = (
            ANSWER,
            'Цикл for я использую когда знаю сколько раз повторять, например for i in range(10). А while когда '
            'не знаю, повторяется пока условие верно. В моей программе while нужен потому что вводим числа '
            'пока не введут 0.',
            'Алгоритм: 1) вводим n 2) в цикле от 1 до n проверяем делится ли n на i 3) если делится то '
            'увеличиваем счётчик 4) если счётчик равен 2 то число простое. Проверил на 7 и 12, работает.',
        )
        for text in texts:
            CourseWork.objects.all().delete()
            hand = dict(HAND, typed=len(text), active=len(text) * 400)
            for probability in (30, 60, 80):
                CourseWork.objects.all().delete()
                work = self.submit(self.reply(probability), text=text, signals=hand)
                self.assertEqual(self.stored(work), (CourseWork.GRADED, 10.0, None, 0), (text[:20], probability))

    def test_a_short_answer_is_never_suspicious(self):
        self.assertEqual(self.stored(self.submit(text='13')), (CourseWork.GRADED, 10.0, None, 0))

    def test_a_pasted_answer_is_zeroed(self):
        work = self.submit(self.reply(0))
        self.assertEqual(self.stored(work), (CourseWork.GRADED, 0.0, 10.0, 3))
        self.assertEqual({key: work.signals[key] for key in COPY}, COPY)
        self.assertEqual(work.signals['why'], ['paste', 'hidden'])

    def test_pasting_alone_is_enough(self):
        work = self.submit(self.reply(0), signals={'pasted': len(ANSWER)})
        self.assertEqual(self.stored(work), (CourseWork.GRADED, 0.0, 10.0, 3))

    def test_broken_signals_are_dropped(self):
        work = self.submit(self.reply(0), signals={'pasted': 'много', 'hidden': -5, 'x': 1})
        self.assertEqual(work.signals, {'hidden': 0})

    def test_a_file_only_answer_keeps_no_signals(self):
        upload = SimpleUploadedFile('solve.py', ANSWER.encode())
        work = self.submit(self.reply(0), text='', signals={'pasted': 10}, upload=upload)
        self.assertEqual(work.signals, {})

    def test_there_is_no_daily_limit(self):
        MiscConfig.objects.create(key='ai_check_user_limit', value='0')
        MiscConfig.objects.create(key='ai_check_site_limit', value='0')
        self.assertEqual(self.submit(self.reply(10)).status, CourseWork.GRADED)

    def test_the_grade_of_the_teacher_stands(self):
        work = self.grade(self.submit(self.reply(70)), result='grade', grade='10')
        self.assertEqual((work.grade, work.ai_original_grade, work.checked_by_ai), (10.0, None, False))

    def test_the_teacher_grades_a_work_that_waits(self):
        work = self.grade(self.submit(), result='grade', grade='1.5')
        self.assertEqual((work.status, work.grade, work.checked_by_ai), (CourseWork.GRADED, 1.5, False))

    def test_returning_the_work_lifts_the_penalty(self):
        work = self.grade(self.submit(self.reply(70)), result='return')
        self.assertEqual((work.grade, work.ai_original_grade), (None, None))

    def test_the_learner_cannot_grade(self):
        work = self.submit(self.reply(70))
        self.login(self.student).post(self.url('course_grade', work.id), {'result': 'grade', 'grade': '10'})
        work.refresh_from_db()
        self.assertEqual(work.grade, 0.0)

    def test_a_marks_course_follows_the_capped_grade(self):
        self.submit(self.reply(70))
        self.assertEqual(gradebook.for_enrollment(self.enrollment).lessons[self.lesson.id].mark, 2)


class PenaltyPageTests(PenaltyBase):
    HIDDEN = ('data-ai-level', 'data-ai-before', 'Подозрение на ИИ', 'Possible AI use', 'Похоже на ИИ',
              'Оценка снижена', 'Без снижения', 'Проверено ИИ', 'Комментарий ИИ', 'ответ похож на сгенерированный')

    def assertQuiet(self, page):
        for text in self.HIDDEN:
            self.assertNotContains(page, text)

    def test_the_learner_sees_only_a_short_reason(self):
        self.submit(self.reply(70))
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertContains(page, 'Оценено')
        self.assertContains(page, 'Код вставлен, а не набран')
        self.assertQuiet(page)
        for detail in ('Вставка', 'Уходил со страницы', 'Стиль ИИ', '90%'):
            self.assertNotContains(page, detail)

    def test_the_short_reasons(self):
        CourseWork.objects.all().delete()
        self.submit(self.reply(95), signals=HAND)
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertContains(page, 'Похоже на сгенерированный код')
        self.assertNotContains(page, 'Код вставлен, а не набран')

    def test_no_reason_for_an_honest_work_or_a_grade_of_the_teacher(self):
        work = self.submit(self.reply(30), signals=HAND)
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertNotContains(page, 'data-cheat-label')
        CourseWork.objects.filter(id=work.id).delete()
        self.grade(self.submit(), result='grade', grade='9')
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertNotContains(page, 'data-cheat-label')

    def test_the_learner_sees_a_zeroed_work_as_graded_only(self):
        self.submit()
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertContains(page, 'Оценено')
        self.assertNotContains(page, 'Ждёт проверки')
        self.assertQuiet(page)

    def test_the_teacher_sees_the_level(self):
        self.submit(self.reply(70))
        client = self.login(self.teacher)
        page = client.get(self.url('course_grading') + '?show=all')
        self.assertContains(page, 'data-ai-level="3"')
        self.assertContains(page, 'data-ai-before="10.0"')

    def test_a_zeroed_work_waits_for_nobody_and_shows_on_the_suspicious_list(self):
        self.submit()
        client = self.login(self.teacher)
        self.assertContains(client.get(self.url('course_grading')), 'Работ на проверку нет.')
        page = client.get(self.url('course_grading') + '?show=suspect')
        self.assertContains(page, 'data-ai-level="3"')
        self.assertContains(page, 'value="0.0"')
        self.assertContains(page, 'Вставка · Уходил со страницы · Стиль ИИ: 90%')

    def test_the_grade_of_the_teacher_removes_the_mark(self):
        self.grade(self.submit(self.reply(70)), result='grade', grade='9')
        page = self.login(self.teacher).get(self.url('course_grading') + '?show=all')
        self.assertNotContains(page, 'data-ai-level')

    def test_the_answer_form_sends_the_signals(self):
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertContains(page, 'data-signals')
        self.assertContains(page, 'name="signals"')
        self.assertContains(page, 'answer_signals.js')

    def test_an_old_comment_of_the_model_is_not_shown(self):
        work = self.submit(self.reply(70))
        CourseWork.objects.filter(id=work.id).update(comment='Старый отзыв модели')
        for client, name in ((self.login(self.student), 'course_lesson'), (self.login(self.teacher), 'course_grading')):
            args = (self.lesson.id,) if name == 'course_lesson' else ()
            self.assertNotContains(client.get(self.url(name, *args) + '?show=all'), 'Старый отзыв модели')

    def test_a_comment_of_the_teacher_stays(self):
        work = self.grade(self.submit(self.reply(70)), result='grade', grade='9', comment='Хорошая работа')
        self.assertEqual((work.comment, work.checked_by_ai), ('Хорошая работа', False))
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertContains(page, 'Хорошая работа')
        self.assertContains(page, 'Комментарий преподавателя')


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
        self.assertEqual(self.stored(self.submit(self.reply(70))), (CourseWork.GRADED, 0.0, 10.0, 3))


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
    def test_a_replaced_version_is_not_sent_to_the_model(self):
        first = CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='1')
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='2')
        with patch.object(quiz_ai, 'ask_gemini') as ask:
            self.assertFalse(course_grader.check(first.id))
        ask.assert_not_called()

    def test_a_grade_changed_in_the_admin_lifts_the_penalty(self):
        work = self.submit(self.reply(70))
        form = MagicMock(changed_data=['grade'])
        work.grade = 6
        CourseWorkAdmin(CourseWork, admin.site).save_model(MagicMock(), work, form, True)
        work.refresh_from_db()
        self.assertEqual((work.grade, work.ai_original_grade), (6.0, None))

    def test_the_style_does_not_change_the_grade_of_the_model(self):
        self.assertIn('на оценку оно не влияет', course_grader.SYSTEM)
        self.assertIn('Обычная работа ученика — не выше 30', course_grader.SYSTEM)
        self.assertNotIn('особенно строго', course_grader.SYSTEM)


class SettingsTests(SchoolBase):
    def test_the_settings_page_has_no_penalty_fields_any_more(self):
        page = self.login(self.teacher).get(self.url('course_system') + '?s=grading')
        self.assertContains(page, 'name="ai_check"')
        self.assertNotContains(page, 'name="ai_penalty"')
        self.assertNotContains(page, 'name="ai_threshold"')

    def test_saving_the_settings_still_works(self):
        base = {'action': 'save', 'section': 'grading', 'kind': 'school', 'show': 'five', 'method': 'marks',
                'periods': '4', 'ai_penalty': '30'}
        response = self.login(self.teacher).post(self.url('course_system'), base)
        self.assertEqual(response.status_code, 302)
        self.course.refresh_from_db()
        self.assertEqual(self.course.kind, 'school')
