from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import AIKey, Course, CourseBlock, CourseEnrollment, CourseLesson, CourseMark, CourseWork, MiscConfig
from judge.models.tests.util import create_user
from judge.test_courses import CourseBase, add_block, add_lesson, add_test, make_course
from judge.utils import course_grader, gradebook, quiz_ai


@override_settings(LANGUAGE_CODE='ru')
def own_key(user, **fields):
    """A teacher's own key: without one the works of a course are not checked by a model."""
    fields.setdefault('provider', 'gemini')
    fields.setdefault('key', 'own-test-key')
    return AIKey.objects.create(owner=user.profile, **fields)


class SchoolBase(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.SCHOOL, title='Информатика 8')
        self.lesson = add_lesson(self.course, 'Двоичная система', period=1)
        self.test = add_test(self.lesson)
        self.task = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, work='home', text='Переведите 13.')

    def url(self, name, *args):
        return reverse(name, args=[self.course.key, *args])


class SystemTests(SchoolBase):
    def post(self, **data):
        base = {'action': 'save', 'section': 'grading', 'kind': 'school', 'show': 'five', 'method': 'marks',
                'periods': '4',
                'round_from': '0.6', 't5': '90', 't4': '75', 't3': '55', 'w_class': '1', 'w_practice': '2',
                'w_home': '1', 'w_test': '1', 'w_check': '4'}
        base.update(data)
        return self.login(self.teacher).post(self.url('course_system'), base)

    def test_the_teacher_sets_thresholds_and_weights(self):
        self.assertEqual(self.post().status_code, 302)
        self.course.refresh_from_db()
        self.assertEqual(self.course.grading['thresholds'], {'5': 90, '4': 75, '3': 55})
        self.assertEqual(self.course.grading['weights']['check'], 4)
        self.assertEqual(self.course.grading['round_from'], 0.6)

    def test_a_course_that_becomes_a_subject_stops_accepting_works_automatically(self):
        Course.objects.filter(id=self.course.id).update(kind='', auto_mode=True)
        self.post()
        self.course.refresh_from_db()
        self.assertFalse(self.course.auto_mode)

    def test_learners_may_not_change_the_system(self):
        response = self.login(self.student).post(self.url('course_system'), {'action': 'save', 'section': 'grading'})
        self.assertEqual(response.status_code, 404)

    def test_ai_checking_wins_over_counting_unchecked(self):
        Course.objects.filter(id=self.course.id).update(auto_mode=False)
        MiscConfig.objects.create(key='ai_gemini_key', value='test-key')
        own_key(self.teacher)
        self.post(auto_mode='1', ai_check='1')
        self.course.refresh_from_db()
        self.assertEqual((self.course.auto_mode, self.course.ai_check), (False, True))
        self.post(auto_mode='1')
        self.course.refresh_from_db()
        self.assertEqual((self.course.auto_mode, self.course.ai_check), (True, False))

    def test_without_ai_both_choices_are_stored_as_sent(self):
        self.post(auto_mode='1', ai_check='1')
        self.course.refresh_from_db()
        self.assertEqual((self.course.auto_mode, self.course.ai_check), (True, True))

    def test_the_page_says_when_there_is_no_key(self):
        response = self.login(self.teacher).get(self.url('course_system') + '?s=grading')
        self.assertContains(response, 'Нет ключа ИИ')


class CertificateChoiceTests(SchoolBase):
    def setUp(self):
        super().setUp()
        from django.utils import timezone
        enrollment = self.enroll(self.course)
        CourseMark.objects.create(enrollment=enrollment, lesson=self.lesson, work='class', mark=5)
        CourseEnrollment.objects.filter(id=enrollment.id).update(completed_at=timezone.now(),
                                                                 certificate_code='OL26-000002-AA')

    def page(self, **grading):
        Course.objects.filter(id=self.course.id).update(grading=grading)
        return self.client.get(reverse('course_certificate', args=['OL26-000002-AA'])).content.decode()

    def test_the_teacher_chooses_mark_percent_or_nothing(self):
        self.assertIn('Итоговая оценка: 5', self.page())
        self.assertRegex(self.page(cert='percent'), r'Итоговая оценка: \d+/100')
        self.assertNotIn('Итоговая оценка', self.page(cert='none'))

    def test_a_regular_course_prints_no_marks_unless_asked(self):
        Course.objects.filter(id=self.course.id).update(kind='')
        self.assertNotIn('Итоговая оценка', self.page())
        self.assertIn('Итоговая оценка: 5', self.page(cert='mark'))

    def test_the_kind_is_chosen_when_the_course_is_created(self):
        response = self.login(self.teacher).post(reverse('course_new'), {'title': 'Алгебра 9', 'kind': 'school'})
        course = Course.objects.get(title='Алгебра 9')
        self.assertEqual((course.kind, course.auto_mode), ('school', False))
        self.assertEqual(response['Location'], reverse('course_system', args=[course.key]) + '?s=grading')


class GradingModeTests(SchoolBase):
    def setUp(self):
        super().setUp()
        self.enrollment = self.enroll(self.course)
        CourseMark.objects.create(enrollment=self.enrollment, lesson=self.lesson, work='class', mark=5)

    def setting(self, **grading):
        Course.objects.filter(id=self.course.id).update(grading=grading)

    def student_marks(self):
        return self.login(self.student).get(self.url('course_grades'))

    def test_marks_are_shown_as_five_four_three_or_percent(self):
        self.assertContains(self.student_marks(), 'data-mark="5"')
        self.setting(show='percent')
        response = self.student_marks()
        self.assertContains(response, 'Итог: ')

    def test_without_marks_and_hidden_marks_the_learner_sees_none(self):
        for grading in ({'show': 'none'}, {'hide': True}):
            self.setting(**grading)
            self.assertEqual(self.student_marks().status_code, 302)
            self.assertNotContains(self.login(self.student).get(self.url('course_detail')), 'Мои оценки')
        self.assertEqual(self.login(self.teacher).get(self.url('course_journal')).status_code, 200)

    def test_a_course_without_a_type_shows_the_learner_his_marks_too(self):
        Course.objects.filter(id=self.course.id).update(kind='')
        self.assertContains(self.student_marks(), 'data-mark="5"')
        self.assertContains(self.login(self.student).get(self.url('course_detail')), 'Мои оценки')

    def test_the_learner_sees_the_comment_of_the_teacher_but_never_the_one_of_the_check(self):
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='1', status=CourseWork.GRADED,
                                  grade=8, comment='Хорошо, но проверь границы')
        self.assertContains(self.student_marks(), 'Хорошо, но проверь границы')
        CourseWork.objects.filter(block=self.task).update(comment='Отзыв модели', checked_by_ai=True)
        page = self.student_marks()
        self.assertNotContains(page, 'Отзыв модели')
        self.assertNotContains(page, 'ИИ')

    def test_a_lesson_without_a_mark_says_why(self):
        CourseMark.objects.filter(enrollment=self.enrollment).delete()
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='1')
        self.assertContains(self.student_marks(), 'Ждёт проверки')
        CourseWork.objects.filter(block=self.task).delete()
        Course.objects.filter(id=self.course.id).update(kind='')
        CourseLesson.objects.filter(id=self.lesson.id).update(deadline=timezone.now() - timedelta(days=1))
        self.assertContains(self.student_marks(), 'Просрочено')

    def test_the_journal_of_a_course_without_quarters_has_no_period_switch(self):
        self.setting(periods=0)
        page = self.login(self.teacher).get(self.url('course_journal'))
        self.assertContains(page, 'Слушатель')
        self.assertNotContains(page, 'co-seg')
        self.assertNotContains(page, 'Ученик')
        self.assertContains(page, '>Итог<')

    def test_the_journal_of_a_course_with_quarters_keeps_the_switch(self):
        page = self.login(self.teacher).get(self.url('course_journal'))
        self.assertContains(page, 'co-seg')
        self.assertContains(page, '>Год<')

    def test_a_certificate_may_ask_for_a_share_of_the_lessons(self):
        add_lesson(self.course, 'Второй урок', period=2)
        client = self.login(self.student)
        self.test.is_required = False
        self.test.save()
        self.task.is_required = False
        self.task.save()
        self.setting(need_lessons=50)
        client.get(self.url('course_lesson', self.lesson.id))
        client.post(self.url('course_mark', self.lesson.id))
        self.enrollment.refresh_from_db()
        self.assertIsNotNone(self.enrollment.completed_at)
        self.assertIsNotNone(self.enrollment.certificate_code)

    def test_no_certificate_below_the_chosen_mark(self):
        CourseMark.objects.update(mark=3)
        self.test.is_required = self.task.is_required = False
        self.test.save()
        self.task.save()
        self.setting(min_mark=4)
        client = self.login(self.student)
        client.get(self.url('course_lesson', self.lesson.id))
        client.post(self.url('course_mark', self.lesson.id))
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.completed_at)


class SafetyTests(SchoolBase):
    def setUp(self):
        super().setUp()
        self.enrollment = self.enroll(self.course)

    def test_leaving_does_not_wipe_the_teachers_marks(self):
        CourseMark.objects.create(enrollment=self.enrollment, lesson=self.lesson, work='class', mark=2)
        self.login(self.student).post(self.url('course_leave'))
        self.assertTrue(CourseMark.objects.exists())

    def test_lessons_without_a_quarter_still_count_and_show(self):
        other = add_lesson(self.course, 'Без четверти')
        CourseMark.objects.create(enrollment=self.enrollment, lesson=other, work='class', mark=2)
        self.assertEqual(gradebook.for_enrollment(self.enrollment).year.mark, 2)
        self.assertContains(self.login(self.teacher).get(self.url('course_journal') + '?p=1'), 'data-mark="2"')

    def test_a_course_without_quarters_has_a_lesson_journal(self):
        Course.objects.filter(id=self.course.id).update(grading={'periods': 0})
        self.assertContains(self.login(self.teacher).get(self.url('course_journal')), 'Двоичная система')

    def test_a_file_the_model_cannot_read_is_left_to_the_teacher(self):
        MiscConfig.objects.create(key='ai_gemini_key', value='test-key')
        own_key(self.teacher)
        work = CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='в файле',
                                         file=SimpleUploadedFile('a.pdf', b'%PDF-1.4'), file_name='a.pdf')
        self.addCleanup(work.file.delete, False)
        with patch.object(quiz_ai, 'ask_gemini') as ask:
            self.assertFalse(course_grader.check(work.id))
        ask.assert_not_called()

    def test_no_certificate_while_a_work_waits_and_it_keeps_its_marks(self):
        self.test.is_required = False
        self.test.save()
        self.task.is_required = False
        self.task.save()
        work = CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='1101')
        client = self.login(self.student)
        client.get(self.url('course_lesson', self.lesson.id))
        client.post(self.url('course_mark', self.lesson.id))
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.certificate_code)
        self.login(self.teacher).post(self.url('course_grade', work.id), {'grade': '10', 'result': 'grade'})
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.certificate_result['year'][0], 5)
        # a deadline or a changed weight does not rewrite an issued certificate; the teacher's mark does
        CourseWork.objects.update(grade=1)
        self.assertEqual(gradebook.certificate_marks(self.enrollment)[0], '5')
        self.login(self.teacher).post(self.url('course_journal_mark'),
                                      {'e': self.enrollment.id, 'p': gradebook.YEAR, 'mark': '4'})
        self.enrollment.refresh_from_db()
        self.assertEqual(gradebook.certificate_marks(self.enrollment)[0], '4')


class InviteTests(SchoolBase):
    def setUp(self):
        super().setUp()
        Course.objects.filter(id=self.course.id).update(access=Course.INVITE)
        self.login(self.teacher).post(self.url('course_system'), {'action': 'invite_on'})
        self.course.refresh_from_db()
        self.join = reverse('course_join', args=[self.course.invite_code])

    def test_an_invitation_only_course_is_hidden_from_others(self):
        self.assertEqual(self.login(self.student).get(self.url('course_detail')).status_code, 404)

    def test_the_link_enrols_into_the_class(self):
        client = self.login(self.student)
        self.assertContains(client.get(self.join + '?g=8А'), 'Информатика 8')
        self.assertEqual(CourseEnrollment.objects.count(), 0)
        client.post(self.join, {'group': '8А'})
        enrollment = CourseEnrollment.objects.get()
        self.assertEqual(enrollment.group, '8А')
        self.assertEqual(client.get(self.url('course_detail')).status_code, 200)
        client.post(self.join, {'group': '8Б'})
        self.assertEqual(CourseEnrollment.objects.get().group, '8А')
        self.course.refresh_from_db()
        self.assertEqual(self.course.enrollments_count, 1)

    def test_a_switched_off_link_stops_working(self):
        self.login(self.teacher).post(self.url('course_system'), {'action': 'invite_off'})
        self.assertEqual(self.login(self.student).post(self.join).status_code, 404)

    def test_guests_are_sent_to_login(self):
        response = self.client.get(self.join)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_a_copy_gets_no_invitation(self):
        self.login(self.teacher).post(self.url('course_copy'))
        self.assertIsNone(Course.objects.exclude(id=self.course.id).get().invite_code)


class JournalTests(SchoolBase):
    def setUp(self):
        super().setUp()
        self.enrollment = self.enroll(self.course)
        self.student.first_name, self.student.last_name = 'Айбек', 'Токтогулов'
        self.student.save()

    def set_mark(self, **data):
        base = {'e': self.enrollment.id, 'l': self.lesson.id, 'work': 'class', 'mark': '4'}
        base.update(data)
        return self.login(self.teacher).post(self.url('course_journal_mark'), base)

    def test_the_teacher_puts_and_removes_a_mark(self):
        self.assertEqual(self.set_mark().status_code, 302)
        self.assertEqual(CourseMark.objects.get().mark, 4)
        self.set_mark(mark='5')
        self.assertEqual(CourseMark.objects.get().mark, 5)
        self.set_mark(mark='')
        self.assertEqual(CourseMark.objects.get().mark, 5)
        self.set_mark(remove='1')
        self.assertFalse(CourseMark.objects.exists())

    def test_quarter_and_year_marks(self):
        self.set_mark(l='', p='1', mark='3')
        mark = CourseMark.objects.get()
        self.assertEqual((mark.lesson_id, mark.period, mark.mark), (None, 1, 3))

    def test_the_journal_shows_the_student_and_the_marks(self):
        self.set_mark()
        client = self.login(self.teacher)
        response = client.get(self.url('course_journal'))
        self.assertContains(response, 'Токтогулов Айбек')
        self.assertContains(response, 'data-mark="4"')
        self.assertEqual(client.get(self.url('course_journal') + '?p=year').status_code, 200)
        self.assertEqual(client.get(self.url('course_journal_mark') +
                                    '?e=%d&l=%d' % (self.enrollment.id, self.lesson.id)).status_code, 200)

    def test_the_journal_is_only_for_the_team(self):
        client = self.login(self.student)
        for name in ('course_journal', 'course_journal_xlsx', 'course_journal_mark'):
            self.assertEqual(client.get(self.url(name)).status_code, 404, name)
        self.assertEqual(self.login(self.other_teacher).post(self.url('course_journal_mark'),
                                                             {'e': self.enrollment.id}).status_code, 404)

    def test_the_excel_file_has_a_sheet_per_quarter_and_the_year(self):
        from openpyxl import load_workbook
        self.set_mark()
        response = self.login(self.teacher).get(self.url('course_journal_xlsx'))
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(len(book.sheetnames), 5)
        rows = list(book.worksheets[0].iter_rows(values_only=True))
        self.assertEqual(rows[1][0], 'Токтогулов Айбек')
        self.assertIn(4, rows[1])

    def test_the_student_sees_own_marks(self):
        self.set_mark()
        response = self.login(self.student).get(self.url('course_grades'))
        self.assertContains(response, 'Двоичная система')
        self.assertContains(response, 'data-mark="4"')
        self.assertEqual(self.login(self.student2).get(self.url('course_grades')).status_code, 302)

    def test_the_certificate_of_a_subject_carries_the_marks(self):
        self.set_mark()
        from django.utils import timezone
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(completed_at=timezone.now(),
                                                                      certificate_code='OL26-000001-AA')
        response = self.client.get(reverse('course_certificate', args=['OL26-000001-AA']))
        self.assertContains(response, 'Итоговая оценка: 4')
        self.assertEqual(self.client.get(reverse('course_certificate_pdf', args=['OL26-000001-AA'])).status_code, 200)

    def test_editor_saves_the_quarter_and_the_kind_of_work(self):
        client = self.login(self.teacher)
        client.post(self.url('course_edit_do'), {'action': 'lesson_save', 'lesson': self.lesson.id,
                                                 'title': 'Урок', 'period': '2'})
        client.post(self.url('course_edit_do'), {'action': 'block_save', 'block': self.task.id, 'points': '10',
                                                 'allow_text': '1', 'work': 'check'})
        self.lesson.refresh_from_db()
        self.task.refresh_from_db()
        self.assertEqual((self.lesson.period, self.task.work), (2, 'check'))


class AICheckTests(SchoolBase):
    def setUp(self):
        super().setUp()
        Course.objects.filter(id=self.course.id).update(ai_check=True)
        self.enrollment = self.enroll(self.course)
        MiscConfig.objects.create(key='ai_gemini_key', value='test-key')
        own_key(self.teacher)

    def submit(self, **data):
        client = self.login(self.student)
        client.get(self.url('course_lesson', self.lesson.id))
        with self.captureOnCommitCallbacks(execute=True):
            return client.post(self.url('course_submit_work', self.lesson.id, self.task.id), data)

    def reply(self, text):
        return patch.object(quiz_ai, 'ask_gemini', return_value=text)

    def run_inline(self):
        return patch.object(course_grader, 'launch', course_grader.check)

    def test_the_model_grades_the_work(self):
        with self.run_inline(), self.reply('{"percent": 80, "comment": "Почти верно."}'):
            self.submit(text='1101')
        work = CourseWork.objects.get()
        self.assertEqual((work.status, work.grade, work.checked_by_ai), (CourseWork.GRADED, 8.0, True))
        self.assertEqual(work.comment, '')
        page = self.login(self.student).get(self.url('course_lesson', self.lesson.id))
        self.assertNotContains(page, 'Почти верно.')
        self.assertNotContains(page, 'Комментарий')

    def test_ai_checks_a_course_that_also_counts_unchecked(self):
        Course.objects.filter(id=self.course.id).update(auto_mode=True)
        with self.run_inline(), self.reply('{"percent": 50, "comment": "Половина."}'):
            self.submit(text='1101')
        work = CourseWork.objects.get()
        self.assertEqual((work.grade, work.checked_by_ai), (5.0, True))

    def test_a_text_file_is_read(self):
        seen = []

        def answer(key, model, system, prompt):
            seen.append(prompt)
            return '{"percent": 100, "comment": "Верно."}'

        with self.run_inline(), patch.object(quiz_ai, 'ask_gemini', answer):
            self.submit(file=SimpleUploadedFile('a.py', 'print("Нурлан")'.encode()))
        self.assertIn('Нурлан', seen[0])

    def test_a_broken_answer_leaves_the_work_for_the_teacher(self):
        with self.run_inline(), self.reply('отлично, пять'):
            self.submit(text='1101')
        self.assertEqual(CourseWork.objects.get().status, CourseWork.PENDING)

    def test_without_keys_nothing_is_called(self):
        AIKey.objects.all().delete()
        with patch.object(course_grader, 'launch') as launch:
            self.submit(text='1101')
        launch.assert_not_called()
        self.assertEqual(CourseWork.objects.get().status, CourseWork.PENDING)

    def test_the_site_keys_do_not_check_a_teachers_course(self):
        # Only the teacher's own key checks the works of their course; the site's key (set up above) does not.
        AIKey.objects.all().delete()
        self.assertTrue(course_grader.is_available())
        self.assertFalse(course_grader.is_available(self.course))
        with patch.object(course_grader, 'launch') as launch:
            self.submit(text='1101')
        launch.assert_not_called()

    def test_a_course_led_by_a_developer_is_checked_by_the_site_keys(self):
        AIKey.objects.all().delete()
        developer = create_user(username='samat1')
        self.course.teachers.add(developer.profile)
        with self.run_inline(), self.reply('{"percent": 100, "ai_probability": 0}') as ask:
            self.submit(text='1101')
        self.assertEqual(ask.call_args[0][0], 'test-key')
        self.assertEqual(CourseWork.objects.get().status, CourseWork.GRADED)

    def test_the_teacher_overrides_the_model(self):
        with self.run_inline(), self.reply('{"percent": 20, "comment": "Слабо."}'):
            self.submit(text='1101')
        work = CourseWork.objects.get()
        self.login(self.teacher).post(self.url('course_grade', work.id), {'grade': '10', 'result': 'grade'})
        work.refresh_from_db()
        self.assertEqual((work.grade, work.checked_by_ai), (10.0, False))

    def test_a_grade_of_the_teacher_is_not_replaced_by_a_late_answer(self):
        work = CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='1101',
                                         status=CourseWork.GRADED, grade=10)
        with self.reply('{"percent": 0, "comment": "-"}'):
            course_grader.check(work.id)
        work.refresh_from_db()
        self.assertEqual(work.grade, 10)
