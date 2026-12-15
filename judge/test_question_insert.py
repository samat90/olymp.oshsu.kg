"""Ready questions moved into course tests and quizzes from card decks and quizzes."""
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.models import Card, Course, CourseBlock, CourseLesson, CourseOption, CourseQuestion, Deck, \
    HomeworkItem, NavigationBar, Quiz, QuizOption, QuizQuestion, StudyGroup
from judge.models.tests.util import create_user
from judge.utils import question_exchange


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
        self.quiz_url = reverse('question_insert_quiz', args=(self.quiz.key,))
        self.deck = Deck.objects.create(author=self.teacher.profile, title='Слова', key='exd00001')
        for n in range(5):
            Card.objects.create(deck=self.deck, order=n, front='слово %d' % n, back='перевод %d' % n)

    def test_sources(self):
        page = client_of(self.teacher).get(self.course_url)
        self.assertEqual([code for code, name in page.context['sources']], ['deck', 'quiz'])
        page = client_of(self.teacher).get(self.quiz_url, {'source': 'ort'})
        self.assertEqual([code for code, name in page.context['sources']], ['deck'])
        self.assertEqual(page.context['source'], 'deck')

    def test_random_cards_into_a_course_test(self):
        client_of(self.teacher).post(self.course_url, {'source': 'deck', 'link': 'https://x/cards/exd00001/',
                                                       'mode': 'random', 'random': '3'})
        self.assertEqual(self.block.questions.count(), 3)
        for question in self.block.questions.all():
            right = [o.text for o in question.options.all() if o.is_correct]
            self.assertEqual(right, ['перевод %s' % question.text.split()[-1]])
            self.assertEqual(question.options.count(), 4)

    def test_picked_cards_into_a_quiz(self):
        client = client_of(self.teacher)
        page = client.get(self.quiz_url, {'source': 'deck', 'link': '/cards/exd00001/'})
        ids = [item.id for item in page.context['items']][:2]
        result = client.post(self.quiz_url, {'source': 'deck', 'link': '/cards/exd00001/', 'mode': 'picked',
                                             'pick': ids})
        self.assertEqual(result.context['result']['added'], 2)
        question = self.quiz.questions.first()
        self.assertEqual((question.type, question.time_limit, question.options.count()),
                         (QuizQuestion.SINGLE, 60, 4))

    def test_six_options_become_four_in_a_quiz_and_keep_the_right_one(self):
        item = question_exchange.Item(1, 'Q', ['a', 'b', 'c', 'd', 'e', 'f'], {5})
        kind, options, correct = question_exchange.quiz_shape(item)
        self.assertEqual((kind, options, correct), (QuizQuestion.SINGLE, ['a', 'b', 'c', 'f'], {3}))

    def test_a_quiz_into_a_course_follows_the_copy_rules(self):
        theirs = Quiz.objects.create(author=self.other.profile, title='Ч', key='exq00002', access=Quiz.LINK)
        question = QuizQuestion.objects.create(quiz=theirs, type=QuizQuestion.SINGLE, text='Q?')
        QuizOption.objects.create(question=question, text='y', is_correct=True)
        QuizOption.objects.create(question=question, text='n')
        client = client_of(self.teacher)
        data = {'source': 'quiz', 'link': '/quiz/exq00002/', 'mode': 'picked', 'pick': [question.id]}
        self.assertContains(client.post(self.course_url, data), 'недоступна для копирования')
        self.assertEqual(self.block.questions.count(), 1)
        Quiz.objects.filter(id=theirs.id).update(access=Quiz.PUBLIC)
        client.post(self.course_url, data)
        self.assertEqual(list(self.block.questions.values_list('text', flat=True)), ['Q?'])

    def test_strangers(self):
        for url in (self.course_url, self.quiz_url):
            self.assertEqual(client_of(self.other).get(url).status_code, 404, url)
            self.assertEqual(client_of().get(url).status_code, 302, url)

    def test_buttons_are_in_the_editors(self):
        client = client_of(self.teacher)
        self.assertContains(client.get(reverse('course_edit_lesson', args=(self.course.key, self.block.lesson_id))),
                            self.course_url)
        self.assertContains(client.get(reverse('quiz_edit', args=(self.quiz.key,))), self.quiz_url)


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
