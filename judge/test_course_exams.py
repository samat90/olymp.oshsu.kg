"""A course step that is a test from «Тесты»; the survey table of «Тесты»; the history of grades of a course."""
import os
import shutil
import tempfile
from io import BytesIO, StringIO

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from judge.models import Course, CourseBlock, CourseEnrollment, CourseGradeChange, CourseMark, CourseWork, Exam, \
    ExamAttempt, ExamDecision, QuizOption, QuizQuestion
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.test_exams import add, make_exam, post_json
from judge.utils import course_logic, exams, gradebook

Q = QuizQuestion


def two_questions(exam):
    add(exam.pool, Q.SINGLE, [('Бишкек', True), ('Ош', False)], text='Столица Кыргызстана?')
    add(exam.pool, Q.SINGLE, [('4', True), ('5', False)], text='Сколько будет 2 + 2?')


def answer_values(exam, attempt, right):
    """Values for every question: right ones, or wrong ones after the first `right` questions."""
    values = {}
    for index, entry in enumerate(attempt.variant):
        if entry['type'] == Q.OPEN:
            values[index] = 'Класс описывает, какие данные и действия есть у объектов.'
            continue
        options = QuizOption.objects.filter(question_id=entry['qid'])
        values[index] = options.get(is_correct=index < right).id
    return values


@override_settings(LANGUAGE_CODE='ru')
class CourseExamTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.teacher.profile.teacher_rights = ['tests']
        self.teacher.profile.save()
        self.course = make_course(self.teacher)
        self.lesson = add_lesson(self.course, 'Модуль 1', mark_required=False)
        self.exam = make_exam(self.teacher, 'control', show_result='score', show_when='submit',
                              shuffle_questions=False, fullscreen=False, attempts=3, policy='best')
        two_questions(self.exam)
        self.block = add_block(self.lesson, CourseBlock.EXAM, points=20, exam=self.exam, work='check')
        self.enrollment = self.enroll(self.course)

    def take(self, right, user=None, exam=None):
        exam = exam or self.exam
        client = self.login(user or self.student)
        self.assertEqual(client.post(reverse('exam_go', args=[exam.code])).status_code, 302)
        attempt = ExamAttempt.objects.filter(exam=exam, status=ExamAttempt.ACTIVE).latest('id')
        for index, value in answer_values(exam, attempt, right).items():
            post_json(client, reverse('exam_answer', args=[exam.code]), {'index': index, 'value': value})
        self.assertEqual(post_json(client, reverse('exam_submit', args=[exam.code]), {}).status_code, 200)
        return ExamAttempt.objects.get(id=attempt.id)

    def state(self):
        enrollment = CourseEnrollment.objects.get(id=self.enrollment.id)
        return course_logic.build_progress(enrollment).states[self.block.id]

    def test_the_lesson_links_to_the_test(self):
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, reverse('exam_start', args=[self.exam.code]))
        self.assertContains(page, 'Пройти тест')

    def test_the_result_goes_into_the_course(self):
        self.assertEqual(self.state().score, 0)
        self.take(1)
        state = self.state()
        self.assertEqual((state.score, state.attempts, state.done), (10, 1, True))
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, '10.0 / 20')

    def test_the_best_attempt_counts_by_the_policy_of_the_test(self):
        self.take(2)
        self.take(0)
        self.assertEqual(self.state().score, 20)
        self.exam.settings = dict(self.exam.settings, policy='last')
        self.exam.save()
        self.assertEqual(self.state().score, 0)

    def test_a_hidden_result_waits_until_it_is_checked(self):
        self.exam.settings = dict(self.exam.settings, show_when='checked')
        self.exam.save()
        add(self.exam.pool, Q.OPEN, points=2, text='Объясните, что такое класс, своими словами')
        attempt = self.take(2)
        self.assertEqual(attempt.status, ExamAttempt.CHECKING)
        state = self.state()
        self.assertTrue(state.pending)
        self.assertEqual(state.score, 0)
        self.assertTrue(state.done)   # handed in, and the step asks for no share
        self.assertIsNone(gradebook.block_entry(self.block, state, True, gradebook.config(self.course)))
        page = self.login(self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, 'На проверке')
        answer = attempt.answers.get(index=2)
        exams.grade_answer(answer, self.teacher.profile, 2)
        state = self.state()
        self.assertFalse(state.pending)
        self.assertEqual(state.score, 20)

    def test_an_annulled_attempt_gives_nothing(self):
        attempt = self.take(2)
        exams.decide(attempt, self.teacher.profile, ExamDecision.ANNUL, reason='Списывание')
        state = self.state()
        self.assertEqual((state.score, state.attempts, state.done), (0, 1, False))
        entry = gradebook.block_entry(self.block, state, False, gradebook.config(self.course))
        self.assertEqual(entry.percent, 0)

    def test_a_pass_share_of_the_step(self):
        self.block.data = {'pass_percent': 60}
        self.block.save()
        self.take(1)
        self.assertFalse(self.state().done)
        self.take(2)
        self.assertTrue(self.state().done)

    def test_a_survey_counts_when_handed_in(self):
        survey = make_exam(self.teacher, 'survey', guests=False, anonymous=False)
        add(survey.pool, Q.SINGLE, [('Да', False), ('Нет', False)], text='Понравилась лекция?')
        block = add_block(self.lesson, CourseBlock.EXAM, points=5, exam=survey, is_required=False)
        client = self.login(self.student)
        client.post(reverse('exam_go', args=[survey.code]))
        attempt = ExamAttempt.objects.get(exam=survey)
        option = QuizOption.objects.filter(question__quiz=survey.pool).first()
        post_json(client, reverse('exam_answer', args=[survey.code]), {'index': 0, 'value': option.id})
        post_json(client, reverse('exam_submit', args=[survey.code]), {})
        attempt.refresh_from_db()
        self.assertTrue(attempt.is_done)
        enrollment = CourseEnrollment.objects.get(id=self.enrollment.id)
        self.assertEqual(course_logic.build_progress(enrollment).states[block.id].score, 5)

    def test_the_course_is_finished_when_the_test_is_handed_in(self):
        self.course.pass_percent = 50
        self.course.save()
        course_logic.touch_lesson(self.enrollment, self.lesson)
        self.take(2)
        self.assertIsNotNone(CourseEnrollment.objects.get(id=self.enrollment.id).completed_at)

    def test_the_test_points_go_to_a_part_of_a_discipline(self):
        course = make_course(self.teacher, kind=Course.UNIVERSITY, grading={'show': 'points', 'parts': [
            {'title': 'Модуль 1', 'max': 25, 'items': [{'kind': 'check', 'points': 25, 'how': 'avg'}]}]})
        lesson = add_lesson(course, 'Рубежный контроль', period=1, mark_required=False)
        add_block(lesson, CourseBlock.EXAM, points=10, exam=self.exam, work='check')
        enrollment = self.enroll(course)
        self.take(1)
        book = gradebook.for_enrollment(CourseEnrollment.objects.get(id=enrollment.id))
        self.assertEqual(book.periods[1].points, 12.5)

    def test_journal_and_grades_pages_show_the_test(self):
        self.take(2)
        self.assertEqual(self.login(self.teacher).get(reverse('course_journal', args=[self.course.key])).status_code,
                         200)
        self.assertEqual(self.login(self.student).get(reverse('course_grades', args=[self.course.key])).status_code,
                         200)


@override_settings(LANGUAGE_CODE='ru')
class CourseExamEditorTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.teacher.profile.teacher_rights = ['tests']
        self.teacher.profile.save()
        self.course = make_course(self.teacher)
        self.lesson = add_lesson(self.course, 'Модуль 1')
        self.block = add_block(self.lesson, CourseBlock.EXAM, points=10)

    def save(self, user=None, **data):
        post = {'action': 'block_save', 'block': self.block.id, 'title': 'Рубежный контроль', 'text': '',
                'points': '25', 'pass_percent': '0', 'exam': ''}
        post.update(data)
        return self.login(user or self.teacher).post(reverse('course_edit_do', args=[self.course.key]), post)

    def test_a_new_test_is_made_in_the_tests_section(self):
        self.save(exam='new', work='check')
        self.block.refresh_from_db()
        exam = self.block.exam
        self.assertIsNotNone(exam)
        self.assertEqual((exam.author_id, exam.title, exam.kind), (self.teacher.profile.id, 'Рубежный контроль',
                                                                   'control'))
        self.assertFalse(exam.is_open)
        self.assertEqual(self.block.points, 25)
        page = self.login(self.teacher).get(reverse('course_edit_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, reverse('exam_questions', args=[exam.key]))
        self.assertContains(page, 'Новая форма')

    def test_an_own_test_is_linked(self):
        exam = make_exam(self.teacher)
        self.save(exam=str(exam.id))
        self.block.refresh_from_db()
        self.assertEqual(self.block.exam_id, exam.id)
        self.save(exam='')
        self.block.refresh_from_db()
        self.assertIsNone(self.block.exam_id)

    def test_another_teachers_test_is_refused(self):
        other = self.other_teacher
        other.profile.teacher_rights = ['tests']
        other.profile.save()
        exam = make_exam(other)
        response = self.save(exam=str(exam.id))
        self.assertContains(response, 'Тест не найден.')
        self.block.refresh_from_db()
        self.assertIsNone(self.block.exam_id)

    def test_a_teacher_without_the_right_cannot_make_tests(self):
        self.teacher.profile.teacher_rights = []
        self.teacher.profile.save()
        response = self.save(exam='new')
        self.assertContains(response, 'Создавать тесты могут преподаватели')
        self.assertFalse(Exam.objects.exists())


@override_settings(LANGUAGE_CODE='ru')
class LoadExamTests(CourseBase):
    def write_course(self, root, version, count, rules=''):
        folder = os.path.join(root, 'oop')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'course.py'), 'w', encoding='utf-8') as f:
            f.write("META = {'key': 'oope', 'title': 'ООП', 'version': %d, 'kind': 'uni', 'auto_mode': False}\n"
                    % version)
        with open(os.path.join(folder, 'm1.py'), 'w', encoding='utf-8') as f:
            f.write("QS = [Q('Вопрос %%d?' %% n, ['да', 'нет'], 0, 'Да', topic='Классы', level='easy') "
                    "for n in range(6)]\n"
                    "QS.append(QN('2+2?', 4, 'Четыре', topic='Классы', level='hard'))\n"
                    "MODULE = module('Модуль 1', [{'title': 'Рубежный контроль 1', 'work': 'check', 'blocks': [\n"
                    "    {'type': 'exam', 'title': 'Тест модуля 1', 'points': 7, 'count': %d, 'minutes': 30,\n"
                    "     'attempts': 1, %s'questions': QS}]}], period=1)\n" % (count, rules))

    def test_the_course_file_makes_a_closed_test(self):
        root = tempfile.mkdtemp()
        try:
            shutil.copy('scripts/content/courses/_dsl.py', root)
            self.write_course(root, 1, 5)
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            block = CourseBlock.objects.get(lesson__course__key='oope')
            exam = block.exam
            self.assertEqual((block.type, block.points, block.is_required), (CourseBlock.EXAM, 7, True))
            self.assertFalse(exam.is_open)
            self.assertEqual(exam.pool.questions.count(), 7)
            self.assertEqual(exam.pool.questions.filter(difficulty='hard', topic='Классы').count(), 1)
            self.assertEqual(list(exam.blocks.values_list('count', flat=True)), [5])
            cfg = exams.settings_of(exam)
            self.assertEqual((cfg['duration'], cfg['attempts'], cfg['guests']), (30, 1, False))
            number = exam.pool.questions.get(type=Q.NUMBER)
            self.assertEqual(number.data, {'answer': '4'})
            self.assertEqual(exam.pool.questions.get(order=0).options.filter(is_correct=True).count(), 1)
            # a newer version refreshes the test while nobody has taken it
            self.write_course(root, 2, 3)
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            self.assertEqual(list(Exam.objects.get(id=exam.id).blocks.values_list('count', flat=True)), [3])
            ExamAttempt.objects.create(exam=exam, profile=self.student.profile, status=ExamAttempt.SUBMITTED)
            self.write_course(root, 3, 4)
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            self.assertEqual(list(Exam.objects.get(id=exam.id).blocks.values_list('count', flat=True)), [3])
        finally:
            shutil.rmtree(root)

    def test_rules_by_topic_and_level(self):
        from judge.management.commands.load_courses import CourseContentError
        root = tempfile.mkdtemp()
        try:
            shutil.copy('scripts/content/courses/_dsl.py', root)
            self.write_course(root, 1, 0, "'rules': [{'topic': 'Классы', 'level': 'hard', 'count': 2}], ")
            with self.assertRaises(CourseContentError):
                call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            self.assertFalse(Course.objects.filter(key='oope').exists())
            self.write_course(root, 1, 0, "'rules': [{'topic': 'Классы', 'level': 'easy', 'count': 4}, "
                                          "{'level': 'hard', 'count': 1}], ")
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            exam = CourseBlock.objects.get(lesson__course__key='oope').exam
            self.assertEqual(list(exam.blocks.values_list('difficulty', 'count')), [('easy', 4), ('hard', 1)])
            self.assertEqual(len(exams.chosen_questions(exam, 'seed')), 5)
        finally:
            shutil.rmtree(root)


@override_settings(LANGUAGE_CODE='ru')
class SurveyTableTests(CourseBase):
    def test_one_row_for_each_person_and_a_column_for_each_question(self):
        from openpyxl import load_workbook
        self.teacher.profile.teacher_rights = ['tests']
        self.teacher.profile.save()
        survey = make_exam(self.teacher, 'survey', anonymous=False, guests=False)
        first = add(survey.pool, Q.SINGLE, [('Да', False), ('Нет', False)], text='Понятна ли тема?')
        add(survey.pool, Q.TEXT, text='Что улучшить?')
        for user, choice, text in ((self.student, 0, 'Больше примеров'), (self.student2, 1, 'Ничего')):
            client = self.login(user)
            client.post(reverse('exam_go', args=[survey.code]))
            option = first.options.order_by('order')[choice]
            post_json(client, reverse('exam_answer', args=[survey.code]), {'index': 0, 'value': option.id})
            post_json(client, reverse('exam_answer', args=[survey.code]), {'index': 1, 'value': text})
            post_json(client, reverse('exam_submit', args=[survey.code]), {})
        response = self.login(self.teacher).get(reverse('exam_export', args=[survey.key]))
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames[0], 'Ответы')
        rows = list(book['Ответы'].iter_rows(values_only=True))
        self.assertEqual(rows[0][-2:], ('Понятна ли тема?', 'Что улучшить?'))
        self.assertEqual(len(rows), 3)
        self.assertEqual({(r[-2], r[-1]) for r in rows[1:]}, {('Да', 'Больше примеров'), ('Нет', 'Ничего')})

    def test_an_anonymous_survey_has_no_names(self):
        from openpyxl import load_workbook
        self.teacher.profile.teacher_rights = ['tests']
        self.teacher.profile.save()
        survey = make_exam(self.teacher, 'survey', guests=False)
        add(survey.pool, Q.TEXT, text='Отзыв')
        client = self.login(self.student)
        client.post(reverse('exam_go', args=[survey.code]))
        post_json(client, reverse('exam_answer', args=[survey.code]), {'index': 0, 'value': 'Хорошо'})
        post_json(client, reverse('exam_submit', args=[survey.code]), {})
        book = load_workbook(BytesIO(self.login(self.teacher).get(reverse('exam_export', args=[survey.key])).content))
        rows = list(book['Ответы'].iter_rows(values_only=True))
        self.assertEqual(rows[0][0], 'Отметка времени')
        self.assertNotIn('stud', str(rows))


@override_settings(LANGUAGE_CODE='ru')
class GradeHistoryTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.UNIVERSITY, grading={'show': 'points', 'parts': [
            {'title': 'Модуль 1', 'max': 25, 'items': [
                {'kind': 'srsp', 'points': 5, 'how': 'manual'}, {'kind': 'lab', 'points': 20, 'how': 'manual'}]}]})
        self.lesson = add_lesson(self.course, 'СРСП 1', period=1, work='srsp')
        self.task = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, text='Эссе')
        self.enrollment = self.enroll(self.course)

    def test_the_teacher_changes_a_grade_given_by_the_ai(self):
        from unittest.mock import patch
        from judge.utils import course_grader
        work = CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='Ответ студента',
                                         status=CourseWork.PENDING)
        fields = {'status': CourseWork.GRADED, 'grade': 6.0, 'comment': '', 'checked_by_ai': True,
                  'ai_probability': None, 'ai_original_grade': None, 'ai_level': 0, 'signals': {}}
        with patch.object(course_grader, 'evaluate', return_value=fields), \
                patch.object(course_grader, 'is_available', return_value=True):
            self.assertTrue(course_grader.check(work.id))
        self.login(self.teacher).post(reverse('course_grade', args=[self.course.key, work.id]),
                                      {'grade': '8', 'comment': ''})
        changes = list(CourseGradeChange.objects.order_by('id').values_list('old', 'new', 'source', 'by'))
        self.assertEqual(changes, [('', '6', 'ai', None), ('6', '8', 'teacher', self.teacher.profile.id)])
        page = self.login(self.teacher).get(reverse('course_grade_history', args=[self.course.key]))
        self.assertContains(page, 'СРСП 1')
        self.assertContains(page, 'ИИ')
        page = self.login(self.teacher).get(reverse('course_grade_history', args=[self.course.key]),
                                            {'s': self.enrollment.id})
        self.assertContains(page, 'СРСП 1')
        self.assertEqual(self.login(self.student).get(
            reverse('course_grade_history', args=[self.course.key])).status_code, 404)

    def test_journal_points_for_two_kinds_of_one_part(self):
        url = reverse('course_journal_mark', args=[self.course.key])
        client = self.login(self.teacher)
        client.post(url, {'e': self.enrollment.id, 'p': 1, 'work': 'srsp', 'points': '4'})
        client.post(url, {'e': self.enrollment.id, 'p': 1, 'work': 'lab', 'points': '15'})
        client.post(url, {'e': self.enrollment.id, 'p': 1, 'work': 'lab', 'points': '18'})
        self.assertEqual(CourseMark.objects.filter(enrollment=self.enrollment, lesson=None).count(), 2)
        changes = list(CourseGradeChange.objects.order_by('id').values_list('what', 'old', 'new'))
        self.assertEqual(changes, [('Модуль 1: СРСП', '', '4'), ('Модуль 1: Лабораторная работа', '', '15'),
                                   ('Модуль 1: Лабораторная работа', '15', '18')])
        client.post(url, {'e': self.enrollment.id, 'p': 1, 'work': 'lab', 'remove': '1'})
        self.assertEqual(CourseGradeChange.objects.latest('id').new, '')

    def test_nothing_is_stored_when_the_value_stays(self):
        url = reverse('course_journal_mark', args=[self.course.key])
        client = self.login(self.teacher)
        for _n in range(2):
            client.post(url, {'e': self.enrollment.id, 'p': 1, 'work': 'srsp', 'points': '4'})
        self.assertEqual(CourseGradeChange.objects.count(), 1)

    def test_the_page_is_empty_at_first(self):
        page = self.login(self.teacher).get(reverse('course_grade_history', args=[self.course.key]))
        self.assertContains(page, 'Изменений нет.')


@override_settings(LANGUAGE_CODE='ru')
class LeaveLimitTests(CourseBase):
    def test_the_attempt_ends_after_the_third_leave(self):
        from datetime import timedelta
        from django.db.models import F
        from judge.models import ExamEvent
        exam = make_exam(self.teacher, 'control', leave_limit=3, track_leave=True, fullscreen=False,
                         shuffle_questions=False)
        two_questions(exam)
        client = self.login(self.student)
        client.post(reverse('exam_go', args=[exam.code]))
        attempt = ExamAttempt.objects.get(exam=exam)
        value = answer_values(exam, attempt, 1)[0]
        post_json(client, reverse('exam_answer', args=[exam.code]), {'index': 0, 'value': value})
        url = reverse('exam_event', args=[exam.code])
        replies = []
        for kind in ('hidden', 'blur', 'hidden'):
            replies.append(post_json(client, url, {'kind': kind}).json())
            ExamEvent.objects.update(time=F('time') - timedelta(minutes=10))
        self.assertEqual([(r['leaves'], r['active']) for r in replies], [(1, True), (2, True), (3, False)])
        attempt.refresh_from_db()
        self.assertTrue(attempt.is_done)
        self.assertEqual(attempt.score, 1)   # what was answered counts

    def test_no_limit_by_default(self):
        exam = make_exam(self.teacher, 'control', fullscreen=False)
        two_questions(exam)
        client = self.login(self.student)
        client.post(reverse('exam_go', args=[exam.code]))
        reply = post_json(client, reverse('exam_event', args=[exam.code]), {'kind': 'hidden'}).json()
        self.assertNotIn('limit', reply)
        self.assertEqual(ExamAttempt.objects.get(exam=exam).status, ExamAttempt.ACTIVE)

    def test_the_setting_is_kept_and_needs_tracking(self):
        self.assertEqual(exams.clean_settings({'leave_limit': '3'})['leave_limit'], 3)
        self.assertEqual(exams.clean_settings({'leave_limit': '99'})['leave_limit'], 10)
        self.assertEqual(exams.clean_settings({'leave_limit': '3', 'track_leave': ''})['leave_limit'], 0)
