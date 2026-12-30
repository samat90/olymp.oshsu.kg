from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from judge.models import CourseBlock, CourseWork
from judge.models.tests.util import create_user
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import course_logic as logic


class StudentNameTests(CourseBase):
    """The course team sees learners by surname and name; the login only when the profile has no name."""

    def setUp(self):
        super().setUp()
        self.student.last_name, self.student.first_name = 'Асанов', 'Бакыт Маратович'
        self.student.save()
        self.course = make_course(self.teacher)
        self.lesson = add_lesson(self.course, mark_required=False)
        self.block = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10)
        self.named = CourseWork.objects.create(enrollment=self.enroll(self.course), block=self.block, text='ответ')
        self.unnamed = CourseWork.objects.create(enrollment=self.enroll(self.course, self.student2),
                                                 block=self.block, text='ответ 2')
        self.client = self.login(self.teacher)

    def test_student_name(self):
        self.assertEqual(logic.student_name(self.student), 'Асанов Бакыт')
        self.assertEqual(logic.student_name(self.student2), 'stud2')
        self.student2.first_name = 'Айгуль'
        self.assertEqual(logic.student_name(self.student2), 'Айгуль')

    def test_grading_shows_name_else_login(self):
        page = self.client.get(reverse('course_grading', args=[self.course.key]))
        self.assertContains(page, '>Асанов Бакыт</a>')
        self.assertContains(page, '>stud2</a>')
        self.assertNotContains(page, '>stud</a>')
        self.assertNotContains(page, 'Маратович')

    def test_students_page_search_and_sort(self):
        url = reverse('course_students', args=[self.course.key])
        page = self.client.get(url)
        self.assertContains(page, '>Асанов Бакыт</a>')
        self.assertContains(page, '>stud2</a>')
        for query in ('асанов', 'Бакыт Асанов', 'stud'):
            self.assertContains(self.client.get(url, {'q': query}), '>Асанов Бакыт</a>', msg_prefix=query)
        self.assertNotContains(self.client.get(url, {'q': 'асанов'}), '>stud2</a>')
        # By the shown name, not by the login: "aaa" is Бекова and goes after Асанов.
        third = create_user(username='aaa')
        third.last_name, third.first_name = 'Бекова', 'Айдана'
        third.save()
        self.enroll(self.course, third)
        text = self.client.get(url, {'sort': 'name'}).content.decode()
        self.assertLess(text.index('>Асанов Бакыт</a>'), text.index('>Бекова Айдана</a>'))

    def test_export_has_name_and_login(self):
        response = self.client.get(reverse('course_students_xlsx', args=[self.course.key]))
        book = load_workbook(BytesIO(response.content))
        people = [row[:2] for row in book.worksheets[0].iter_rows(min_row=2, values_only=True)]
        self.assertCountEqual(people, [('Асанов Бакыт', 'stud'), ('stud2', 'stud2')])
        works = [row[:2] for row in book.worksheets[1].iter_rows(min_row=2, values_only=True)]
        self.assertCountEqual(works, [('Асанов Бакыт', 'stud'), ('stud2', 'stud2')])

    def test_lesson_comments_show_name_else_login(self):
        url = reverse('course_comment', args=[self.course.key, self.lesson.id])
        self.login(self.student).post(url, {'text': 'Вопрос'})
        self.login(self.student2).post(url, {'text': 'Ещё вопрос'})
        page = self.client.get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, '>Асанов Бакыт</a>')
        self.assertContains(page, '>stud2</a>')
        self.assertNotContains(page, '>stud</a>')
