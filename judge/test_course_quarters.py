from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Course, CourseBlock, CourseEnrollment, CourseMark, CourseWork
from judge.test_courses import CourseBase, add_block, add_lesson, add_test, make_course, right_answers
from judge.utils import gradebook


@override_settings(LANGUAGE_CODE='ru')
class QuarterCertificateTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.SCHOOL, title='Информатика 8')
        self.lessons = {}
        self.tests = {}
        for quarter in (1, 2, 3):
            self.lessons[quarter] = add_lesson(self.course, 'Урок %d' % quarter, period=quarter)
            self.tests[quarter] = add_test(self.lessons[quarter], pass_percent=60)
        self.enrollment = self.enroll(self.course)
        self.client_ = self.login(self.student)

    def study(self, quarter):
        lesson = self.lessons[quarter]
        self.client_.get(reverse('course_lesson', args=[self.course.key, lesson.id]))
        self.client_.post(reverse('course_submit_test', args=[self.course.key, lesson.id, self.tests[quarter].id]),
                          right_answers(self.tests[quarter]))
        self.client_.post(reverse('course_mark', args=[self.course.key, lesson.id]))
        self.enrollment.refresh_from_db()

    def certificate(self):
        return self.client.get(reverse('course_certificate', args=[self.enrollment.certificate_code])).content.decode()

    def test_one_quarter_gives_a_certificate_with_that_quarter_only(self):
        self.student.first_name, self.student.last_name = 'Бегимай', 'Орозова'
        self.student.save()
        self.study(2)
        self.assertIsNotNone(self.enrollment.certificate_code)
        self.assertIsNone(self.enrollment.completed_at)
        page = self.certificate()
        self.assertIn('II четверть: 5', page)
        self.assertNotIn('I четверть: ', page.replace('II четверть', ''))
        self.assertNotIn('Итоговая оценка', page)
        pdf = self.client.get(reverse('course_certificate_pdf', args=[self.enrollment.certificate_code]))
        self.assertEqual(pdf.status_code, 200)

    def test_more_quarters_are_added_to_the_same_number_and_all_give_the_year(self):
        self.study(2)
        code = self.enrollment.certificate_code
        self.study(3)
        self.assertEqual(self.enrollment.certificate_result['done'], [2, 3])
        self.assertNotIn('Итоговая оценка', self.certificate())
        self.study(1)
        self.assertEqual(self.enrollment.certificate_code, code)
        self.assertIsNotNone(self.enrollment.completed_at)
        page = self.certificate()
        self.assertIn('Итоговая оценка: 5', page)
        for roman in ('I четверть: 5', 'II четверть: 5', 'III четверть: 5'):
            self.assertIn(roman, page)

    def test_the_teacher_may_switch_quarter_certificates_off(self):
        Course.objects.filter(id=self.course.id).update(grading={'by_period': False})
        self.study(2)
        self.assertIsNone(self.enrollment.certificate_code)

    def test_a_regular_course_gives_nothing_for_a_part(self):
        Course.objects.filter(id=self.course.id).update(kind='')
        self.study(1)
        self.assertIsNone(self.enrollment.certificate_code)

    def test_a_quarter_below_the_threshold_mark_gives_nothing(self):
        Course.objects.filter(id=self.course.id).update(grading={'min_mark': 5})
        CourseMark.objects.create(enrollment=self.enrollment, lesson=self.lessons[1], work='', mark=3)
        self.study(1)
        self.assertIsNone(self.enrollment.certificate_code)

    def test_a_quarter_waits_for_unchecked_work(self):
        task = add_block(self.lessons[1], CourseBlock.ASSIGNMENT, points=10, is_required=False)
        CourseWork.objects.create(enrollment=self.enrollment, block=task, text='-')
        self.study(1)
        self.assertIsNone(self.enrollment.certificate_code)

    def test_a_quarter_mark_given_by_the_teacher_counts_as_passed(self):
        self.study(2)
        self.study(3)
        self.login(self.teacher).post(reverse('course_journal_mark', args=[self.course.key]),
                                      {'e': self.enrollment.id, 'p': '1', 'mark': '4'})
        self.enrollment.refresh_from_db()
        self.assertIsNotNone(self.enrollment.completed_at)
        self.assertEqual(self.enrollment.certificate_result['year'][0], 5)

    def test_skipped_quarters_are_not_twos_and_there_is_no_year_yet(self):
        for lesson in self.lessons.values():
            lesson.deadline = timezone.now() - timedelta(days=5)
            lesson.save()
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(joined=timezone.now())
        self.enrollment.refresh_from_db()
        book = gradebook.for_enrollment(self.enrollment)
        self.assertEqual((book.periods, book.year), ({}, None))
        CourseMark.objects.create(enrollment=self.enrollment, lesson=self.lessons[2], work='class', mark=4)
        book = gradebook.for_enrollment(self.enrollment)
        self.assertEqual((sorted(book.periods), book.year), ([2], None))
        journal = self.login(self.teacher).get(reverse('course_journal', args=[self.course.key]) + '?p=year')
        self.assertContains(journal, 'не проходил')
        self.assertContains(self.client_.get(reverse('course_grades', args=[self.course.key])), 'не проходил')

    def test_one_cannot_leave_once_a_certificate_is_issued(self):
        self.study(1)
        self.client_.post(reverse('course_leave', args=[self.course.key]))
        self.assertTrue(CourseEnrollment.objects.filter(id=self.enrollment.id).exists())
