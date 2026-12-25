"""Courses on points: parts with their own points, kinds of work, the teacher's figures, settings and journal."""
from datetime import timedelta

from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Course, CourseBlock, CourseEnrollment, CourseLesson, CourseMark, CourseWork
from judge.test_courses import CourseBase, add_block, add_lesson, add_test, make_course, right_answers
from judge.utils import gradebook


def two_parts():
    return [{'title': 'Модуль 1', 'max': 25, 'items': [{'kind': 'lecture', 'points': 5, 'how': 'avg'},
                                                         {'kind': 'lab', 'points': 10, 'how': 'avg'},
                                                         {'kind': 'test', 'points': 10, 'how': 'avg'}]},
            {'title': 'Экзамен', 'max': 50, 'items': [{'kind': 'test', 'points': 20, 'how': 'avg'},
                                                       {'kind': 'project', 'points': 30, 'how': 'manual'}]}]


class PointsConfigTests(SimpleTestCase):
    def test_a_discipline_starts_with_two_modules_and_an_exam(self):
        cfg = gradebook.config(Course(kind=Course.UNIVERSITY))
        self.assertEqual(cfg['show'], 'points')
        self.assertEqual([p['max'] for p in cfg['parts']], [25, 25, 50])
        self.assertEqual(cfg['periods'], 3)
        self.assertEqual(cfg['thresholds'], {'5': 87, '4': 74, '3': 61})
        self.assertEqual(sum(i['points'] for i in cfg['parts'][0]['items']), 25)

    def test_school_and_free_courses_keep_their_settings(self):
        school = gradebook.config(Course(kind=Course.SCHOOL))
        self.assertEqual((school['show'], school['periods'], school['thresholds']['5']), ('five', 4, 90))
        self.assertEqual(gradebook.config(Course(kind=''))['show'], 'five')

    def test_broken_parts_are_cleaned(self):
        raw = {'show': 'points', 'parts': [
            {'title': '', 'max': 10, 'items': []},                               # no name
            {'title': 'A', 'max': 'x', 'items': []},                              # no points
            {'title': 'B', 'max': 30, 'closes': '2027-13-40', 'items': [
                {'kind': 'nope', 'points': 5}, {'kind': 'lab', 'points': 0}, {'kind': 'lab', 'points': 10, 'how': '?'},
                {'kind': 'lab', 'points': 3}]}]}
        cfg = gradebook.clean_config(raw, Course.UNIVERSITY)
        self.assertEqual(len(cfg['parts']), 1)
        self.assertEqual(cfg['parts'][0]['items'], [{'kind': 'lab', 'points': 10, 'how': 'avg'}])
        self.assertEqual(cfg['parts'][0]['closes'], '')
        self.assertEqual(cfg['periods'], 1)

    def test_own_kinds_of_work(self):
        cfg = gradebook.clean_config({'kinds': [['u1', 'Коллоквиум'], ['x', 'плохой'], ['u1', 'дубль']],
                                      'parts': [{'title': 'M', 'max': 10, 'items': [{'kind': 'u1', 'points': 10}]}],
                                      'show': 'points'}, Course.UNIVERSITY)
        self.assertEqual(cfg['kinds'], [['u1', 'Коллоквиум']])
        self.assertEqual(cfg['parts'][0]['items'][0]['kind'], 'u1')
        self.assertIn(('u1', 'Коллоквиум'), gradebook.kind_choices(cfg))
        self.assertEqual(gradebook.kind_title(cfg, 'u1'), 'Коллоквиум')

    def test_how_a_kind_of_work_is_counted(self):
        values = [(100, 1), (50, 3)]
        self.assertEqual(gradebook.item_percent('avg', values), 75)
        self.assertEqual(gradebook.item_percent('sum', values), 62.5)
        self.assertEqual(gradebook.item_percent('best', values), 100)
        self.assertIsNone(gradebook.item_percent('avg', []))


@override_settings(LANGUAGE_CODE='ru')
class PointsTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.UNIVERSITY, title='Программирование',
                                  grading={'show': 'points', 'parts': two_parts()})
        self.lecture = add_lesson(self.course, 'Классы', period=1, work='lecture')
        self.quiz = add_test(self.lecture)
        self.lab = add_lesson(self.course, 'Лаба 1', period=1, work='lab')
        self.task = add_block(self.lab, CourseBlock.ASSIGNMENT, points=10, text='Класс Точка')
        self.exam = add_lesson(self.course, 'Экзамен', period=2)
        self.exam_test = add_test(self.exam)
        self.enrollment = self.enroll(self.course)

    def book(self):
        return gradebook.for_enrollment(CourseEnrollment.objects.get(id=self.enrollment.id))

    def solve(self, lesson, test):
        self.login(self.student).post('/courses/%s/learn/%d/test/%d/' % (self.course.key, lesson.id, test.id),
                                      right_answers(test))

    def grade(self, block, grade):
        return CourseWork.objects.create(enrollment=self.enrollment, block=block, text='-', status=CourseWork.GRADED,
                                         grade=grade)

    def test_nothing_done_means_no_points(self):
        book = self.book()
        self.assertEqual(book.periods, {})
        self.assertIsNone(book.year)

    def test_the_lesson_kind_decides_where_points_go(self):
        self.solve(self.lecture, self.quiz)
        book = self.book()
        self.assertEqual(book.periods[1].points, 5)          # lectures: 5 of 5, the lab is not done yet
        self.assertEqual(book.periods[1].maximum, 25)
        self.assertEqual(book.year.points, 5)
        self.assertEqual(book.year.maximum, 75)
        self.grade(self.task, 7)                              # the lab: 70% of 10
        self.assertEqual(self.book().periods[1].points, 12)

    def test_a_step_may_have_its_own_kind(self):
        self.quiz.work = 'test'
        self.quiz.save()
        self.solve(self.lecture, self.quiz)
        details = {item['kind']: got for item, _p, got in self.book().details[1]}
        self.assertEqual(details, {'lecture': 0, 'lab': 0, 'test': 10})

    def test_missing_work_counts_after_the_deadline_or_when_the_part_closes(self):
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(joined=timezone.now() - timedelta(days=10))
        self.solve(self.lecture, self.quiz)
        second = add_lesson(self.course, 'Лаба 2', period=1, work='lab')
        other = add_block(second, CourseBlock.ASSIGNMENT, points=10, is_required=True)
        self.grade(self.task, 10)
        self.assertEqual(self.book().periods[1].points, 15)  # lab 2 has no deadline: not a zero yet
        CourseLesson.objects.filter(id=second.id).update(deadline=timezone.now() - timedelta(days=1))
        self.assertEqual(self.book().periods[1].points, 10)  # lab 2 counts as 0: labs 50% of 10
        CourseLesson.objects.filter(id=second.id).update(deadline=None)
        parts = two_parts()
        parts[0]['closed'] = True
        Course.objects.filter(id=self.course.id).update(grading={'show': 'points', 'parts': parts})
        self.assertEqual(self.book().periods[1].points, 10)
        self.assertIsNotNone(other)

    def test_a_manual_kind_waits_for_the_teacher(self):
        self.solve(self.exam, self.exam_test)
        book = self.book()
        self.assertEqual(book.periods[2].points, 20)
        CourseMark.objects.create(enrollment=self.enrollment, lesson=None, period=2, work='project', percent=80)
        book = self.book()
        self.assertEqual(book.periods[2].points, 44)          # 20 + 30 * 0.8
        self.assertEqual(book.year.points, 44)

    def test_the_teacher_may_replace_a_part_and_the_total(self):
        self.solve(self.lecture, self.quiz)
        CourseMark.objects.create(enrollment=self.enrollment, lesson=None, period=1, work='', percent=80)
        book = self.book()
        self.assertEqual(book.periods[1].points, 20)
        self.assertTrue(book.periods[1].by_hand)
        CourseMark.objects.create(enrollment=self.enrollment, lesson=None, period=gradebook.YEAR, percent=100)
        self.assertEqual(self.book().year.points, 75)

    def test_marks_follow_the_share_of_all_points(self):
        parts = [{'title': 'Всё', 'max': 100, 'items': [{'kind': 'lecture', 'points': 100, 'how': 'avg'}]}]
        Course.objects.filter(id=self.course.id).update(grading={'show': 'points', 'parts': parts})
        for percent, mark in ((87, 5), (86, 4), (74, 4), (73, 3), (61, 3), (60, 2)):
            CourseMark.objects.update_or_create(enrollment=self.enrollment, lesson=self.lecture, work='lecture',
                                                defaults={'percent': percent})
            self.assertEqual((self.book().year.points, self.book().year.mark), (percent, mark))

    def test_admission_to_the_last_part(self):
        Course.objects.filter(id=self.course.id).update(grading={'show': 'points', 'parts': two_parts(), 'admit': 10})
        self.solve(self.lecture, self.quiz)
        self.assertFalse(self.book().admitted)
        self.grade(self.task, 10)
        self.assertTrue(self.book().admitted)

    def test_the_certificate_keeps_the_points(self):
        self.solve(self.lecture, self.quiz)
        snapshot = gradebook.result_snapshot(self.enrollment)
        self.assertEqual(snapshot['year'][2:], [5, 75])
        self.enrollment.certificate_result = snapshot
        self.assertEqual(gradebook.certificate_marks(self.enrollment)[0], '5/75')

    def test_journal_and_grades_show_points(self):
        self.solve(self.lecture, self.quiz)
        page = self.login(self.teacher).get(reverse('course_journal', args=[self.course.key]) + '?p=year')
        self.assertContains(page, 'Модуль 1')
        self.assertContains(page, 'Экзамен')
        page = self.login(self.student).get(reverse('course_grades', args=[self.course.key]))
        self.assertContains(page, '5 / 25')
        self.assertContains(page, '5 / 75')

    def test_the_teacher_puts_points_for_a_kind_of_work(self):
        url = reverse('course_journal_mark', args=[self.course.key])
        page = self.login(self.teacher).get(url + '?e=%d&p=2' % self.enrollment.id)
        self.assertContains(page, 'name="points"')
        self.assertContains(page, 'value="project"')
        self.login(self.teacher).post(url, {'e': self.enrollment.id, 'p': 2, 'work': 'project', 'points': '27'})
        mark = CourseMark.objects.get(enrollment=self.enrollment, period=2, work='project')
        self.assertAlmostEqual(mark.percent, 90)
        self.assertEqual(self.book().periods[2].points, 27)
        self.login(self.teacher).post(url, {'e': self.enrollment.id, 'p': 2, 'work': 'project', 'points': '99'})
        self.assertEqual(self.book().periods[2].points, 30)   # never more than the kind gives


@override_settings(LANGUAGE_CODE='ru')
class PointsSettingsTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.UNIVERSITY)

    def post(self, **data):
        base = {'action': 'save', 'section': 'grading', 'kind': 'uni', 'show': 'points', 'kinds_form': '1',
                't5': '87', 't4': '74', 't3': '61', 'on_lecture': 'on', 'on_lab': 'on', 'on_test': 'on',
                'part_0_title': 'Модуль 1', 'part_0_max': '40',
                'part_0_item_0_kind': 'lecture', 'part_0_item_0_points': '10', 'part_0_item_0_how': 'avg',
                'part_0_item_1_kind': 'lab', 'part_0_item_1_points': '30', 'part_0_item_1_how': 'sum',
                'part_0_item_2_kind': '', 'part_0_item_2_points': '', 'part_0_item_2_how': 'avg',
                'part_1_title': 'Экзамен', 'part_1_max': '60', 'part_1_closes': '2027-06-20',
                'part_1_item_0_kind': 'test', 'part_1_item_0_points': '60', 'part_1_item_0_how': 'best',
                'part_2_title': '', 'part_2_max': '', 'part_2_item_0_kind': '', 'part_2_item_0_points': '',
                'part_2_item_0_how': 'avg', 'kind_new0': 'Коллоквиум', 'kind_new1': '', 'admit': '20'}
        base.update(data)
        return self.login(self.teacher).post(reverse('course_system', args=[self.course.key]), base)

    def test_the_page_shows_the_parts(self):
        page = self.login(self.teacher).get(reverse('course_system', args=[self.course.key]) + '?s=grading')
        self.assertContains(page, 'value="Модуль 1"')
        self.assertContains(page, 'value="Экзамен"')
        self.assertContains(page, 'name="part_3_title"')     # an empty part to add
        self.assertContains(page, 'Баллы по частям')

    def test_the_teacher_builds_the_parts(self):
        self.assertEqual(self.post().status_code, 302)
        cfg = gradebook.config(Course.objects.get(id=self.course.id))
        self.assertEqual([(p['title'], p['max']) for p in cfg['parts']], [('Модуль 1', 40), ('Экзамен', 60)])
        self.assertEqual(cfg['parts'][0]['items'][1], {'kind': 'lab', 'points': 30, 'how': 'sum'})
        self.assertEqual(cfg['parts'][1]['closes'], '2027-06-20')
        self.assertEqual(cfg['kinds'], [['u1', 'Коллоквиум']])
        self.assertEqual(cfg['enabled'], ['test', 'lecture', 'lab'])
        self.assertEqual(cfg['admit'], 20)
        self.assertEqual(cfg['periods'], 2)

    def test_own_kinds_keep_their_keys(self):
        self.post()
        self.post(kind_u1='Коллоквиум 1', kind_new0='Эссе')
        cfg = gradebook.config(Course.objects.get(id=self.course.id))
        self.assertEqual(cfg['kinds'], [['u1', 'Коллоквиум 1'], ['u2', 'Эссе']])

    def test_another_kind_of_course_starts_from_its_own_settings(self):
        self.post()
        self.post(kind='school')
        course = Course.objects.get(id=self.course.id)
        self.assertEqual(course.kind, 'school')
        cfg = gradebook.config(course)
        self.assertEqual((cfg['show'], cfg['periods']), ('five', 4))

    def test_a_school_course_gets_its_own_kinds_too(self):
        course = make_course(self.teacher, kind=Course.SCHOOL)
        self.login(self.teacher).post(reverse('course_system', args=[course.key]), {
            'action': 'save', 'section': 'grading', 'kind': 'school', 'show': 'five', 'periods': '4',
            'kinds_form': '1', 'on_class': 'on', 'on_test': 'on', 'kind_new0': 'Диктант', 'w_u1': '2'})
        cfg = gradebook.config(Course.objects.get(id=course.id))
        self.assertEqual(cfg['kinds'], [['u1', 'Диктант']])
        self.assertEqual(gradebook.kind_choices(cfg), [('class', 'Классная работа'), ('test', 'Тест'),
                                                       ('u1', 'Диктант')])

    def test_lesson_kind_and_part_in_the_editor(self):
        lesson = add_lesson(self.course, 'Лекция 1')
        page = self.login(self.teacher).get(reverse('course_edit_lesson', args=[self.course.key, lesson.id]))
        self.assertContains(page, 'name="work"')
        self.assertContains(page, '>Экзамен<')
        self.login(self.teacher).post(reverse('course_edit_do', args=[self.course.key]), {
            'action': 'lesson_save', 'lesson': lesson.id, 'title': 'Лекция 1', 'period': '3', 'work': 'lecture'})
        lesson.refresh_from_db()
        self.assertEqual((lesson.period, lesson.work), (3, 'lecture'))

    def test_old_university_courses_keep_their_marks(self):
        from importlib import import_module
        from django.apps import apps
        migration = import_module('judge.migrations.0263_course_kinds_of_work')
        old = make_course(self.teacher, kind=Course.UNIVERSITY, grading={'hide': False})
        migration.keep_old_settings(apps, None)
        cfg = gradebook.config(Course.objects.get(id=old.id))
        self.assertEqual((cfg['show'], cfg['periods'], cfg['thresholds']['5'], cfg['by_period']), ('five', 2, 90, True))


@override_settings(LANGUAGE_CODE='ru')
class DisciplineJourneyTests(CourseBase):
    """A discipline from the teacher's settings to the student's certificate, through the pages."""

    def test_one_module_and_an_exam_from_start_to_certificate(self):
        teacher = self.login(self.teacher)
        teacher.post(reverse('course_new'), {'title': 'Программирование 2', 'kind': 'uni'})
        course = Course.objects.get(title='Программирование 2')
        self.assertEqual(gradebook.config(course)['periods'], 3)
        # one module of 40 and an exam of 60, the exam's project is put by hand
        teacher.post(reverse('course_system', args=[course.key]), {
            'action': 'save', 'section': 'grading', 'kind': 'uni', 'show': 'points', 'kinds_form': '1',
            't5': '87', 't4': '74', 't3': '61', 'on_lecture': 'on', 'on_lab': 'on', 'on_test': 'on',
            'on_project': 'on',
            'part_0_title': 'Модуль', 'part_0_max': '40',
            'part_0_item_0_kind': 'lecture', 'part_0_item_0_points': '10', 'part_0_item_0_how': 'avg',
            'part_0_item_1_kind': 'lab', 'part_0_item_1_points': '30', 'part_0_item_1_how': 'avg',
            'part_1_title': 'Экзамен', 'part_1_max': '60',
            'part_1_item_0_kind': 'test', 'part_1_item_0_points': '20', 'part_1_item_0_how': 'avg',
            'part_1_item_1_kind': 'project', 'part_1_item_1_points': '40', 'part_1_item_1_how': 'manual'})
        course.refresh_from_db()
        self.assertEqual([p['title'] for p in gradebook.config(course)['parts']], ['Модуль', 'Экзамен'])
        lecture = add_lesson(course, 'Классы и объекты', period=1, work='lecture')
        add_block(lecture, CourseBlock.TEXT, text='# Классы\n\nЛутц, «Изучаем Python», гл. 26.')
        quiz = add_test(lecture)
        lab = add_lesson(course, 'Лабораторная 1', period=1, work='lab', mark_required=False)
        task = add_block(lab, CourseBlock.ASSIGNMENT, points=10, data={'allow_text': True})
        exam = add_lesson(course, 'Экзамен', period=2, mark_required=False)
        exam_test = add_test(exam)
        Course.objects.filter(id=course.id).update(status=Course.PUBLISHED, auto_mode=False)
        teacher.post(reverse('course_system', args=[course.key]), {'action': 'invite_on', 'section': 'access'})
        course.refresh_from_db()

        self.student.first_name, self.student.last_name = 'Айбек', 'Осмонов'
        self.student.save()
        student = self.login(self.student)
        student.post(reverse('course_join', args=[course.invite_code]), {'group': 'ИСТ-1-25'})
        enrollment = CourseEnrollment.objects.get(course=course, profile=self.student.profile)
        page = student.get(reverse('course_lesson', args=[course.key, lecture.id]))
        self.assertContains(page, 'Лутц')
        student.post(reverse('course_mark', args=[course.key, lecture.id]))
        student.post(reverse('course_submit_test', args=[course.key, lecture.id, quiz.id]), right_answers(quiz))
        student.post(reverse('course_submit_work', args=[course.key, lab.id, task.id]), {'text': 'class Point: ...'})
        work = CourseWork.objects.get(enrollment=enrollment)
        teacher.post(reverse('course_grade', args=[course.key, work.id]), {'result': 'grade', 'grade': '8'})
        student.post(reverse('course_submit_test', args=[course.key, exam.id, exam_test.id]), right_answers(exam_test))
        page = student.get(reverse('course_grades', args=[course.key]))
        self.assertContains(page, '34 / 40')                 # 10 + 30 * 0.8
        self.assertContains(page, '54 / 100')                # the project is still to come
        teacher.post(reverse('course_journal_mark', args=[course.key]),
                     {'e': enrollment.id, 'p': 2, 'work': 'project', 'points': '36'})
        book = gradebook.for_enrollment(CourseEnrollment.objects.get(id=enrollment.id))
        self.assertEqual((book.year.points, book.year.mark), (90, 5))
        journal = teacher.get(reverse('course_journal', args=[course.key]) + '?p=year')
        self.assertContains(journal, '>90<')
        self.assertEqual(teacher.get(reverse('course_journal_xlsx', args=[course.key])).status_code, 200)
        enrollment.refresh_from_db()
        self.assertIsNotNone(enrollment.certificate_code)
        self.assertEqual(gradebook.certificate_marks(enrollment)[0], '90/100')
        page = student.get(reverse('course_certificate', args=[enrollment.certificate_code]))
        self.assertContains(page, '90/100')
        self.assertContains(page, 'Модуль: 34/40')
        pdf = student.get(reverse('course_certificate_pdf', args=[enrollment.certificate_code]))
        self.assertEqual(pdf.status_code, 200)
        from judge.utils.course_certificate import TEXTS, grade_line
        self.assertIn('90/100 (Модуль — 34/40, Экзамен — 56/60)', grade_line(enrollment, TEXTS['ru']))


@override_settings(LANGUAGE_CODE='ru')
class LoadDisciplineTests(CourseBase):
    """Ready-made content of a discipline: parts on points and the kind of work of each lesson."""

    def write_course(self, root, version, lab_title):
        import os
        folder = os.path.join(root, 'oop')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'course.py'), 'w', encoding='utf-8') as f:
            f.write("META = {'key': 'oopt', 'title': 'ООП', 'version': %d, 'kind': 'uni', 'auto_mode': False,\n"
                    "        'grading': {'show': 'points', 'parts': [{'title': 'Модуль 1', 'max': 25, 'items': [\n"
                    "            {'kind': 'lecture', 'points': 5}, {'kind': 'lab', 'points': 20}]}]}}\n" % version)
        with open(os.path.join(folder, 'm1.py'), 'w', encoding='utf-8') as f:
            f.write("MODULE = module('Модуль 1', [\n"
                    "    {'title': 'Лекция 1', 'work': 'lecture', 'blocks': [{'type': 'text', 'text': 'Классы'},\n"
                    "        {'type': 'test', 'questions': [Q('2+2?', ['3', '4'], 1, 'Четыре', topic='Арифметика')]}]},\n"
                    "    {'title': '%s', 'work': 'lab', 'mark': False, 'blocks': [\n"
                    "        {'type': 'assignment', 'title': 'Точка', 'text': 'Класс Point'}]},\n"
                    "], period=1)\n" % lab_title)

    def test_lessons_get_their_kind_and_part(self):
        import shutil
        import tempfile
        from io import StringIO
        from django.core.management import call_command
        root = tempfile.mkdtemp()
        try:
            shutil.copy('scripts/content/courses/_dsl.py', root)
            self.write_course(root, 1, 'Лаба 1')
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            course = Course.objects.get(key='oopt')
            self.assertEqual(gradebook.config(course)['parts'][0]['title'], 'Модуль 1')
            lessons = list(course.lessons.order_by('order'))
            self.assertEqual([(x.work, x.period) for x in lessons], [('lecture', 1), ('lab', 1)])
            self.write_course(root, 2, 'Лабораторная 1')
            CourseLesson.objects.filter(id=lessons[1].id).update(work='')
            call_command('load_courses', '--dir', root, '--author', self.teacher.username, stdout=StringIO())
            lab = CourseLesson.objects.get(id=lessons[1].id)
            self.assertEqual((lab.title, lab.work), ('Лабораторная 1', 'lab'))
        finally:
            shutil.rmtree(root)
