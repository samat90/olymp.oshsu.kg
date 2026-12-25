"""Ready questions moved into course tests from quizzes."""
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.models import Course, CourseBlock, CourseLesson, CourseOption, CourseQuestion, HomeworkItem, \
    NavigationBar, Quiz, QuizOption, QuizQuestion, StudyGroup
from judge.models.tests.util import create_user


def client_of(user=None):
    client = Client()
    if user:
        client.force_login(user)
    return client


@override_settings(LANGUAGE_CODE='ru')
class ReadyQuestionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.student = create_user(username='stud')
        self.teacher = create_user(username='teach')
        self.other = create_user(username='teach2')
        for user in (self.teacher, self.other):
            user.profile.is_teacher = True
            user.profile.save()
        self.course = Course.objects.create(author=self.teacher.profile, key='ex000001', title='Курс')
        lesson = CourseLesson.objects.create(course=self.course, title='Урок')
        self.block = CourseBlock.objects.create(lesson=lesson, type=CourseBlock.TEST)
        placeholder = CourseQuestion.objects.create(block=self.block, text='Вопрос')
        CourseOption.objects.create(question=placeholder, text='Верный ответ', is_correct=True)
        CourseOption.objects.create(question=placeholder, text='Неверный ответ')
        self.course_url = reverse('question_insert_course', args=(self.course.key, self.block.id))
        self.quiz = Quiz.objects.create(author=self.teacher.profile, title='В', key='exq00001')

    def mine(self, count):
        for n in range(count):
            question = QuizQuestion.objects.create(quiz=self.quiz, type=QuizQuestion.SINGLE, text='слово %d' % n)
            QuizOption.objects.create(question=question, text='перевод %d' % n, is_correct=True)
            QuizOption.objects.create(question=question, text='не то')

    def test_random_questions_of_a_quiz_into_a_course_test(self):
        self.mine(5)
        client_of(self.teacher).post(self.course_url, {'link': 'https://x/quiz/exq00001/', 'mode': 'random',
                                                       'random': '3'})
        self.assertEqual(self.block.questions.count(), 3)
        for question in self.block.questions.all():
            right = [o.text for o in question.options.all() if o.is_correct]
            self.assertEqual(right, ['перевод %s' % question.text.split()[-1]])

    def test_picked_questions_into_a_course_test(self):
        self.mine(3)
        client = client_of(self.teacher)
        page = client.get(self.course_url, {'link': '/quiz/exq00001/'})
        ids = [item.id for item in page.context['items']][:2]
        result = client.post(self.course_url, {'link': '/quiz/exq00001/', 'mode': 'picked', 'pick': ids})
        self.assertEqual(result.context['result']['added'], 2)
        self.assertEqual(self.block.questions.count(), 2)

    def test_a_quiz_into_a_course_follows_the_copy_rules(self):
        theirs = Quiz.objects.create(author=self.other.profile, title='Ч', key='exq00002', access=Quiz.LINK)
        question = QuizQuestion.objects.create(quiz=theirs, type=QuizQuestion.SINGLE, text='Q?')
        QuizOption.objects.create(question=question, text='y', is_correct=True)
        QuizOption.objects.create(question=question, text='n')
        client = client_of(self.teacher)
        data = {'link': '/quiz/exq00002/', 'mode': 'picked', 'pick': [question.id]}
        self.assertContains(client.post(self.course_url, data), 'недоступна для копирования')
        self.assertEqual(self.block.questions.count(), 1)
        Quiz.objects.filter(id=theirs.id).update(access=Quiz.PUBLIC)
        client.post(self.course_url, data)
        self.assertEqual(list(self.block.questions.values_list('text', flat=True)), ['Q?'])

    def test_strangers(self):
        self.assertEqual(client_of(self.other).get(self.course_url).status_code, 404)
        self.assertEqual(client_of().get(self.course_url).status_code, 302)

    def test_the_button_is_in_the_course_editor(self):
        client = client_of(self.teacher)
        self.assertContains(client.get(reverse('course_edit_lesson', args=(self.course.key, self.block.lesson_id))),
                            self.course_url)
        self.assertNotContains(client.get(reverse('quiz_edit', args=(self.quiz.key,))), '/questions/add/')


@override_settings(LANGUAGE_CODE='ru')
class NoOrtTests(TestCase):
    def test_the_section_is_gone(self):
        teacher = create_user(username='teach')
        teacher.profile.is_teacher = True
        teacher.profile.save()
        client = client_of(teacher)
        self.assertEqual(client.get('/ort/').status_code, 404)
        self.assertFalse(NavigationBar.objects.filter(key='ort').exists())
        group = StudyGroup.objects.create(teacher=teacher.profile, title='9', code='ABC235')
        url = reverse('class_homework_new', args=(group.id,))
        self.assertNotContains(client.get(url), 'ОРТ')
        client.post(url, {'title': 'ДЗ', 'ort': ['math']})
        self.assertFalse(HomeworkItem.objects.exists())

    def test_tests_come_second_in_the_learning_menu(self):
        keys = list(NavigationBar.objects.filter(parent__key='learn').order_by('lft').values_list('key', flat=True))
        self.assertEqual(keys[:2], ['courses', 'tests'])
        self.assertNotIn('ort', NavigationBar.objects.get(key='learn').regex)

    def test_the_section_data_is_gone(self):
        from django.db import connection
        tables = connection.introspection.table_names()
        self.assertFalse([name for name in tables if name.startswith('judge_ort')])
        columns = [column.name for column in
                   connection.introspection.get_table_description(connection.cursor(), 'judge_homeworkitem')]
        self.assertNotIn('ort_section', columns)
        self.assertNotIn('ort', dict(HomeworkItem.KINDS))
