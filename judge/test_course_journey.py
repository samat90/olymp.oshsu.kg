"""A whole discipline passed by one student: a lecture test, a lab checked by tests, an СРСП checked by criteria,
the module test and the exam test from «Тесты», the exam project with its explanation; then the points of each
part, the total, the mark, the journal and the history of grades.

The code runner and the model are replaced as in the tests of each step (judge/test_course_code.py,
judge/test_course_projects.py, judge/test_course_srsp.py)."""
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse

from judge.models import Course, CourseBlock, CourseEnrollment, CourseGradeChange, CourseWork, ExamAttempt
from judge.test_course_code import GOOD, local_runner
from judge.test_course_exams import answer_values, two_questions
from judge.test_course_projects import HIDDEN, MODELS, OWN_TESTS, as_zip, local_run, model_answers
from judge.test_courses import CourseBase, add_block, add_lesson, add_test, make_course, right_answers
from judge.test_exams import make_exam, post_json
from judge.utils import code_tests, course_grader, gradebook, projects

CODE_TESTS = '''
def test_distance(sol):
    """Расстояние между точками"""
    assert sol.Point(0, 0).distance(sol.Point(3, 4)) == 5


def test_add(sol):
    """Сложение точек"""
    assert sol.Point(1, 2) + sol.Point(3, 4) == sol.Point(4, 6)
'''


def parts():
    return [{'title': 'Модуль 1', 'max': 25, 'items': [
        {'kind': 'lecture', 'points': 4, 'how': 'avg'}, {'kind': 'lab', 'points': 9, 'how': 'avg'},
        {'kind': 'srsp', 'points': 5, 'how': 'avg'}, {'kind': 'check', 'points': 7, 'how': 'avg'}]},
        {'title': 'Экзамен', 'max': 50, 'items': [
            {'kind': 'exam', 'points': 20, 'how': 'avg'}, {'kind': 'project', 'points': 30, 'how': 'avg'}]}]


def criteria_answer(prompt, deadline, system=None, parse=None, specs=None):
    return parse('{"criteria": [100, 50], "ai_probability": 5}')


@override_settings(LANGUAGE_CODE='ru')
class WholeDisciplineTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.teacher.profile.teacher_rights = ['tests']
        self.teacher.profile.save()
        self.student.first_name, self.student.last_name = 'Айбек', 'Токтогулов'
        self.student.save()
        self.course = make_course(self.teacher, kind=Course.UNIVERSITY, title='Программирование 2', ai_check=True,
                                  certificate=True, grading={'show': 'points', 'parts': parts(), 'cert': 'percent'})
        c = self.course
        self.lecture = add_lesson(c, 'Классы и объекты', period=1, work='lecture')
        self.quiz = add_test(self.lecture)
        self.lab = add_lesson(c, 'Точка', period=1, work='lab', mark_required=False)
        self.code = add_block(self.lab, CourseBlock.ASSIGNMENT, points=10, text='Класс Point', data={
            'mode': 'code', 'tests': CODE_TESTS, 'starter': 'class Point:\n    pass\n', 'attempts': 3,
            'allow_text': True, 'allow_file': False, 'pass_percent': 0})
        self.srsp_lesson = add_lesson(c, 'СРСП 2', period=1, work='srsp', mark_required=False)
        self.srsp = add_block(self.srsp_lesson, CourseBlock.ASSIGNMENT, points=10, text='Четыре принципа ООП',
                              data={'allow_text': True, 'allow_file': False,
                                    'criteria': [{'name': 'Полнота', 'points': 3}, {'name': 'Примеры', 'points': 2}]})
        self.module_test = make_exam(self.teacher, 'control', show_result='score', show_when='submit',
                                     shuffle_questions=False, fullscreen=False, leave_limit=3)
        two_questions(self.module_test)
        self.check_lesson = add_lesson(c, 'Тест модуля 1', period=1, work='check', mark_required=False)
        self.check_step = add_block(self.check_lesson, CourseBlock.EXAM, points=10, exam=self.module_test)
        self.final_test = make_exam(self.teacher, 'final', show_result='score', show_when='submit',
                                    shuffle_questions=False, fullscreen=False)
        two_questions(self.final_test)
        self.exam_lesson = add_lesson(c, 'Экзамен', period=2, mark_required=False)
        self.exam_step = add_block(self.exam_lesson, CourseBlock.EXAM, points=20, exam=self.final_test, work='exam')
        self.project = add_block(self.exam_lesson, CourseBlock.ASSIGNMENT, points=30, work='project', data={
            'mode': 'project', 'allow_text': False, 'allow_file': True, 'per_group': 2, 'attempts': 2,
            'parts': projects.DEFAULT_PARTS, 'criteria': [{'name': 'Классы', 'points': 3},
                                                          {'name': 'Ошибки', 'points': 2}],
            'topics': [{'title': 'Библиотека', 'text': 'models.py: Library, Book, Reader', 'tests': HIDDEN}]})

    def take(self, client, exam, right):
        client.post(reverse('exam_go', args=[exam.code]))
        attempt = ExamAttempt.objects.filter(exam=exam, status=ExamAttempt.ACTIVE).latest('id')
        for index, value in answer_values(exam, attempt, right).items():
            post_json(client, reverse('exam_answer', args=[exam.code]), {'index': index, 'value': value})
        post_json(client, reverse('exam_submit', args=[exam.code]), {})

    @patch('judge.utils.code_tests.call_runner', side_effect=local_runner)
    @patch('judge.utils.projects.run_files', side_effect=local_run)
    @patch('judge.utils.projects.ask_model', side_effect=model_answers)
    @patch('judge.utils.quiz_ai.ask', side_effect=criteria_answer)
    @patch('judge.utils.ai_pool.for_course', return_value=['key'])
    @patch('judge.utils.course_grader.is_available', return_value=True)
    def test_from_joining_to_the_final_mark(self, *mocks):
        c = self.course
        teacher = self.login(self.teacher)
        student = self.login(self.student)
        enrollment = self.enroll(c)
        url = lambda name, lesson, block: reverse(name, args=[c.key, lesson.id, block.id])   # noqa: E731

        # Module 1: the lecture test, the lab, the СРСП, the module test.
        student.get(reverse('course_lesson', args=[c.key, self.lecture.id]))
        student.post(url('course_submit_test', self.lecture, self.quiz), right_answers(self.quiz))
        student.post(reverse('course_mark', args=[c.key, self.lecture.id]))
        with self.captureOnCommitCallbacks(execute=False):
            student.post(url('course_submit_work', self.lab, self.code), {'text': GOOD, 'signals': '{}'})
        code_tests.check(CourseWork.objects.get(block=self.code).id)
        with self.captureOnCommitCallbacks(execute=False):
            student.post(url('course_submit_work', self.srsp_lesson, self.srsp), {
                'text': 'Инкапсуляция скрывает данные, наследование, полиморфизм и абстракция с примерами.',
                'signals': '{"typed": 90}'})
        course_grader.check(CourseWork.objects.get(block=self.srsp).id)
        self.take(student, self.module_test, 1)

        book = gradebook.for_enrollment(CourseEnrollment.objects.get(id=enrollment.id))
        self.assertEqual(book.periods[1].points, 20.5)   # 4 + 9 + 4 + 3.5

        # The exam: the final test and the project with its explanation.
        self.take(student, self.final_test, 2)
        student.post(url('course_project_topic', self.exam_lesson, self.project), {'topic': 0})
        with self.captureOnCommitCallbacks(execute=False):
            student.post(url('course_submit_work', self.exam_lesson, self.project),
                         {'files': [as_zip({'models.py': MODELS, 'test_models.py': OWN_TESTS})]})
        work = CourseWork.objects.get(block=self.project)
        projects.check(work.id)
        student.post(url('course_project_explain', self.exam_lesson, self.project), {'start': '1'})
        student.post(url('course_project_explain', self.exam_lesson, self.project),
                     {'a0': 'Выдаёт книгу', 'a1': 'Состояние книги', 'a2': 'Новый метод'})
        work.refresh_from_db()
        self.assertEqual(work.grade, 24.3)

        enrollment = CourseEnrollment.objects.get(id=enrollment.id)
        book = gradebook.for_enrollment(enrollment)
        self.assertEqual(book.periods[2].points, 44.3)   # 20 + 24.3
        self.assertEqual(book.year.points, 65)           # 64.8 rounded to a whole point
        self.assertEqual(book.year.mark, 4)              # 65 of 75 is 86%: 74–86 is «хорошо»

        # The teacher's pages and the student's.
        for name in ('course_journal', 'course_grade_history', 'course_grading', 'course_srsp'):
            self.assertEqual(teacher.get(reverse(name, args=[c.key])).status_code, 200, name)
        self.assertEqual(teacher.get(reverse('course_journal_xlsx', args=[c.key])).status_code, 200)
        grades = student.get(reverse('course_grades', args=[c.key]))
        self.assertContains(grades, '20.5')
        self.assertContains(grades, '44.3')
        self.assertTrue(CourseGradeChange.objects.filter(enrollment=enrollment, source='tests').exists())
        self.assertTrue(CourseGradeChange.objects.filter(enrollment=enrollment, source='ai').exists())

        # The teacher raises the СРСП by hand: the history keeps who changed it from what to what.
        srsp_work = CourseWork.objects.get(block=self.srsp)
        teacher.post(reverse('course_grade', args=[c.key, srsp_work.id]), {'grade': '10', 'comment': ''})
        change = CourseGradeChange.objects.filter(work=srsp_work).latest('id')
        self.assertEqual((change.old, change.new, change.by_id), ('8', '10', self.teacher.profile.id))
        book = gradebook.for_enrollment(CourseEnrollment.objects.get(id=enrollment.id))
        self.assertEqual(book.periods[1].points, 21.5)
