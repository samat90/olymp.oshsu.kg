from datetime import timedelta

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from judge.models import Course, CourseBlock, CourseMark, CourseWork
from judge.test_courses import CourseBase, add_block, add_lesson, add_test, make_course, right_answers
from judge.utils import gradebook


def entry(work, percent, cfg=None):
    return gradebook.entry(work, percent, cfg or gradebook.defaults(Course.SCHOOL))


class MarkRuleTests(SimpleTestCase):
    def setUp(self):
        self.cfg = gradebook.defaults(Course.SCHOOL)

    def test_thresholds_turn_percent_into_a_mark(self):
        for percent, mark in ((100, 5), (90, 5), (89.5, 4), (75, 4), (74, 3), (60, 3), (59, 2), (0, 2)):
            self.assertEqual(gradebook.mark_of(percent, self.cfg), mark, percent)

    def test_rounding_goes_up_from_the_configured_fraction(self):
        self.assertEqual(gradebook.round_mark(4.5, self.cfg), 5)
        self.assertEqual(gradebook.round_mark(4.49, self.cfg), 4)
        strict = dict(self.cfg, round_from=0.6)
        self.assertEqual(gradebook.round_mark(4.5, strict), 4)
        self.assertEqual(gradebook.round_mark(4.6, strict), 5)

    def test_average_uses_the_weights(self):
        # check (weight 3) gives 3, homework (weight 1) gives 5: (3*3 + 5) / 4 = 3.5 -> 4
        result = gradebook.average([entry('check', 65), entry('home', 95)], self.cfg)
        self.assertEqual(result.average, 3.5)
        self.assertEqual(result.mark, 4)

    def test_the_colour_of_a_hundred_point_cell_follows_its_percent(self):
        # a cell printed as 74 % must not be a four because the works' marks 3 and 5 average 3.5
        works = [entry('check', 65), entry('home', 100)]
        five = gradebook.average(works, self.cfg)
        points = gradebook.average(works, dict(self.cfg, show='percent'))
        self.assertEqual((five.percent, five.mark), (74, 4))
        self.assertEqual((points.percent, points.mark), (74, 3))
        self.assertEqual(points.mark, gradebook.mark_of(points.percent, self.cfg))

    def test_percent_method_averages_percents_first(self):
        cfg = dict(self.cfg, method='percent')
        result = gradebook.average([entry('home', 89, cfg), entry('class', 91, cfg)], cfg)
        self.assertEqual(result.percent, 90)
        self.assertEqual(result.mark, 5)

    def test_zero_weight_and_empty_lists_give_nothing(self):
        cfg = dict(self.cfg, weights=dict(self.cfg['weights'], home=0))
        self.assertIsNone(gradebook.average([entry('home', 90, cfg)], cfg))
        self.assertIsNone(gradebook.average([], cfg))

    def test_a_mark_given_by_hand_keeps_its_value(self):
        for mark in (5, 4, 3, 2):
            item = gradebook.manual_entry('class', mark, None, self.cfg)
            self.assertEqual(item.mark, mark)
            self.assertEqual(gradebook.mark_of(item.percent, self.cfg), mark)

    def test_broken_settings_fall_back_to_defaults(self):
        course = Course(kind=Course.SCHOOL, grading={'thresholds': {'5': 40, '4': 90, '3': 10}, 'round_from': 'x',
                                                     'weights': {'home': -4}, 'periods': 99, 'method': '?'})
        cfg = gradebook.config(course)
        self.assertEqual(cfg, gradebook.defaults(Course.SCHOOL))

    def test_periods_depend_on_the_kind(self):
        self.assertEqual(gradebook.config(Course(kind=Course.SCHOOL))['periods'], 4)
        self.assertEqual(gradebook.config(Course(kind=Course.UNIVERSITY))['periods'], 3)   # module 1, 2, exam
        self.assertEqual(gradebook.config(Course(kind=''))['periods'], 0)


@override_settings(LANGUAGE_CODE='ru')
class GradebookTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.SCHOOL)
        self.first = add_lesson(self.course, 'Системы счисления', period=1)
        self.test = add_test(self.first)
        self.second = add_lesson(self.course, 'Контрольная', period=2)
        self.task = add_block(self.second, CourseBlock.ASSIGNMENT, points=10, work='check', is_required=True)
        self.enrollment = self.enroll(self.course)

    def book(self):
        return gradebook.for_enrollment(self.enrollment)

    def solve_test(self):
        client = self.login(self.student)
        client.post('/courses/%s/learn/%d/test/%d/' % (self.course.key, self.first.id, self.test.id),
                    right_answers(self.test))

    def test_nothing_done_means_no_marks(self):
        book = self.book()
        self.assertEqual(book.lessons, {})
        self.assertIsNone(book.year)

    def test_a_test_gives_the_lesson_and_quarter_mark(self):
        self.solve_test()
        book = self.book()
        self.assertEqual(book.lessons[self.first.id].mark, 5)
        self.assertEqual(book.periods[1].mark, 5)
        self.assertNotIn(2, book.periods)
        self.assertIsNone(book.year)          # the second quarter has not been taken yet

    def test_year_is_the_average_of_quarters(self):
        self.solve_test()
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='-', status=CourseWork.GRADED,
                                  grade=6)
        book = self.book()
        self.assertEqual(book.periods[2].mark, 3)
        self.assertEqual(book.year.mark, 4)

    def test_a_quarter_is_the_average_of_lesson_marks(self):
        third = add_lesson(self.course, 'Логика', period=1)
        CourseMark.objects.create(enrollment=self.enrollment, lesson=third, work='class', mark=3)
        for work in ('class', 'home', 'test'):
            CourseMark.objects.create(enrollment=self.enrollment, lesson=self.first, work=work, mark=5)
        # two lessons, marks 5 and 3: 4, however many works each lesson had
        self.assertEqual(self.book().periods[1].average, 4.0)

    def test_points_of_the_hundred_scale_count_only_works_with_a_result(self):
        self.course.grading = {'show': 'percent'}
        self.course.save()
        self.enrollment.course = self.course
        self.assertIsNone(self.book().year)
        self.solve_test()                                  # the control work is not done yet: not a zero
        book = self.book()
        self.assertEqual(book.year.percent, 100)
        self.assertEqual(book.periods[1].percent, 100)
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='-', status=CourseWork.GRADED,
                                  grade=10)
        self.assertEqual(self.book().year.percent, 100)

    def test_a_pending_work_is_not_counted_twice(self):
        self.course.grading = {'show': 'percent'}
        self.course.save()
        self.enrollment.course = self.course
        CourseMark.objects.create(enrollment=self.enrollment, lesson=self.second, work='check', percent=60)
        self.assertEqual(self.book().year.percent, 60)     # the lessons without a result do not count

    def test_a_work_not_done_in_a_marked_lesson_is_not_a_zero(self):
        self.course.grading = {'show': 'percent'}
        self.course.save()
        self.enrollment.course = self.course
        self.solve_test()
        # the lesson has more graded works than the learner has done: the year follows the done ones
        self.assertEqual(self.book().year.percent, self.book().lessons[self.first.id].percent)

    def grade_work(self, grade):
        CourseWork.objects.filter(enrollment=self.enrollment, block=self.task).delete()
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='-', status=CourseWork.GRADED,
                                  grade=grade)

    def switch(self, **grading):
        Course.objects.filter(id=self.course.id).update(grading=grading)
        self.course.refresh_from_db()
        self.enrollment.course = self.course

    def test_the_default_thresholds_are_90_75_60(self):
        for grade, mark in ((9, 5), (8.9, 4), (7.5, 4), (7.4, 3), (6, 3), (5.9, 2), (10, 5), (0, 2)):
            self.grade_work(grade)
            self.assertEqual(self.book().lessons[self.second.id].mark, mark, grade)

    def test_switching_the_scale_recounts_from_the_stored_percent(self):
        self.grade_work(7.4)
        stored = CourseWork.objects.get(block=self.task).grade
        self.switch(show='percent')
        self.assertEqual(self.book().lessons[self.second.id].percent, 74)
        self.assertEqual(self.book().lessons[self.second.id].mark, 3)
        self.switch(show='five', thresholds={'5': 95, '4': 70, '3': 50})
        self.assertEqual(self.book().lessons[self.second.id].mark, 4)       # 74 % is a four by the new thresholds
        self.switch(show='five')
        self.assertEqual(self.book().lessons[self.second.id].mark, 3)       # and a three by the defaults again
        self.assertEqual(CourseWork.objects.get(block=self.task).grade, stored)   # the stored grade is never touched

    def test_a_course_with_saved_thresholds_keeps_them(self):
        self.grade_work(8)
        self.switch(show='five', thresholds={'5': 80, '4': 65, '3': 40})
        self.assertEqual(self.book().lessons[self.second.id].mark, 5)

    def test_pending_work_is_not_counted(self):
        CourseWork.objects.create(enrollment=self.enrollment, block=self.task, text='-')
        self.assertNotIn(self.second.id, self.book().lessons)

    def test_missed_required_work_counts_as_two_after_the_deadline(self):
        self.enrollment.joined = timezone.now() - timedelta(days=30)
        self.second.deadline = timezone.now() - timedelta(days=1)
        self.second.save()
        self.assertEqual(self.book().lessons[self.second.id].mark, 2)

    def test_the_teacher_mark_replaces_the_work_of_the_same_kind(self):
        self.solve_test()
        CourseMark.objects.create(enrollment=self.enrollment, lesson=self.first, work='test', mark=3)
        self.assertEqual(self.book().lessons[self.first.id].mark, 3)

    def test_the_teacher_may_replace_the_quarter_and_the_year(self):
        self.solve_test()
        CourseMark.objects.create(enrollment=self.enrollment, period=1, mark=4)
        CourseMark.objects.create(enrollment=self.enrollment, period=gradebook.YEAR, mark=3)
        book = self.book()
        self.assertEqual(book.periods[1].mark, 4)
        self.assertEqual(book.year.mark, 3)

    def test_a_year_two_does_not_finish_a_school_course(self):
        self.task.is_required = False
        self.task.save()
        self.test.is_required = False
        self.test.save()
        CourseMark.objects.create(enrollment=self.enrollment, period=gradebook.YEAR, mark=2)
        client = self.login(self.student)
        for lesson in (self.first, self.second):
            client.get('/courses/%s/learn/%d/' % (self.course.key, lesson.id))
            client.post('/courses/%s/learn/%d/mark/' % (self.course.key, lesson.id))
        self.enrollment.refresh_from_db()
        self.assertIsNone(self.enrollment.completed_at)
