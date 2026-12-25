"""Course drafts written by AI. The model is always replaced: no request leaves the test."""
import datetime
import json
from unittest.mock import patch

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Course, CourseAIJob, CourseBlock, CourseQuestion, MiscConfig
from judge.models.tests.util import create_user
from judge.utils import ai_quota, course_ai, quiz_ai
from judge.views import course_ai as views

OUTLINE = {'title': 'Дроби', 'description': 'Курс о дробях. [Ссылка](http://bad.example/x)', 'subject': 'Математика',
           'modules': [{'title': 'Основы', 'lessons': [{'title': 'Что такое дробь', 'about': 'Доли'},
                                                       {'title': 'Сравнение', 'about': 'Какая больше'}]},
                       {'title': 'Действия', 'lessons': [{'title': 'Сложение', 'about': 'Общий знаменатель'}]}]}
LESSON = {
    'text': '## Дробь\n\n' + 'Дробь показывает, сколько долей взяли от целого. ' * 12 + '![x](http://bad.example/p.png)'
            ' <script>alert(1)</script>',
    'questions': [
        {'type': 'single', 'text': '1/2 + 1/2?', 'explanation': 'Две половины.',
         'options': [{'text': '1', 'correct': True}, {'text': '2', 'correct': False}, {'text': '1/4'}]},
        {'type': 'number', 'text': 'Сколько половин в целом?', 'answers': ['2']},
        {'type': 'text', 'text': 'Как называется число под чертой?', 'answers': ['знаменатель']},
        {'type': 'single', 'text': 'Сломанный: два верных', 'options': [
            {'text': 'а', 'correct': True}, {'text': 'б', 'correct': True}, {'text': 'в'}]},
    ],
    'assignment': 'Нарежьте яблоко на доли и запишите дроби.',
}
FORM = {'topic': 'Дроби', 'language': 'ru', 'level': 'easy', 'modules': '2', 'lessons': '2', 'questions': '5',
        'tests': '1', 'assignments': '1'}


class FakeModel:
    """Stands in for quiz_ai.ask: answers go through the same parsers as real ones."""

    def __init__(self, fail_lessons=(), outline=OUTLINE, lesson=LESSON):
        self.fail_lessons, self.outline, self.lesson = set(fail_lessons), outline, lesson
        self.prompts = []

    def __call__(self, prompt, deadline, system=None, parse=None, specs=None):
        self.prompts.append(prompt)
        if 'Составь план курса' in prompt:
            return parse(json.dumps(self.outline))
        for number in self.fail_lessons:
            if 'урок №%d ' % number in prompt:
                raise quiz_ai.AIError('down')
        return parse('```json\n%s\n```' % json.dumps(self.lesson))


@override_settings(LANGUAGE_CODE='ru', QUIZ_AI_GEMINI_KEY='test-key')
class CourseAITests(TestCase):
    def setUp(self):
        cache.clear()
        self.teacher = create_user(username='teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save()
        self.student = create_user(username='stud')
        # The job runs inside the test instead of a thread.
        patches = [patch.object(views, 'launch',
                                lambda job, token, name: course_ai.run(job.id, token, name)),
                   patch.object(course_ai.time, 'sleep')]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

    def create(self, model=None, user=None, **form):
        model = model or FakeModel()
        with patch.object(quiz_ai, 'ask', model):
            response = self.client_of(user or self.teacher).post(reverse('course_ai_new'), dict(FORM, **form))
        return response, model

    def test_builds_a_draft_course_with_lessons_tests_and_assignments(self):
        response, model = self.create()
        job = CourseAIJob.objects.get()
        self.assertEqual(response.url, reverse('course_ai_job', args=(job.id,)))
        self.assertEqual(job.status, CourseAIJob.DONE)
        course = job.course
        self.assertEqual((course.status, course.author, course.title),
                         (Course.DRAFT, self.teacher.profile, 'Дроби'))
        self.assertEqual([m.title for m in course.modules.order_by('order')], ['Основы', 'Действия'])
        self.assertEqual(course.lessons.count(), 3)
        self.assertEqual(len(model.prompts), 4)
        blocks = list(course.lessons.order_by('order').first().blocks.all())
        self.assertEqual([b.type for b in blocks], [CourseBlock.TEXT, CourseBlock.TEST, CourseBlock.ASSIGNMENT])
        self.assertNotIn('bad.example', blocks[0].text + course.description)
        self.assertIn('Ссылка', course.description)
        questions = list(CourseQuestion.objects.filter(block=blocks[1]))
        self.assertEqual([q.type for q in questions], ['single', 'number', 'text'])
        self.assertEqual([o.text for o in questions[0].options.all() if o.is_correct], ['1'])

    def test_draft_is_invisible_to_students_and_model_html_is_not_run(self):
        self.create()
        course = Course.objects.get()
        url = reverse('course_detail', args=(course.key,))
        self.assertEqual(self.client_of(self.student).get(url).status_code, 404)
        lesson = course.lessons.order_by('order').first()
        page = self.client_of(self.teacher).get(reverse('course_lesson', args=(course.key, lesson.id)))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, '<script>alert(1)')

    def test_without_tests_and_assignments(self):
        self.create(tests='', assignments='')
        self.assertEqual(set(CourseBlock.objects.values_list('type', flat=True)), {CourseBlock.TEXT})

    def test_only_teachers(self):
        self.assertIn('/accounts/login/', Client().get(reverse('course_ai_new')).url)
        response, model = self.create(user=self.student)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(CourseAIJob.objects.exists())
        self.assertEqual(model.prompts, [])

    def test_limits_a_day(self):
        self.create()
        response, model = self.create()
        self.assertContains(response, 'Лимит на сегодня')
        self.assertEqual((CourseAIJob.objects.count(), model.prompts), (1, []))

    def test_a_quiz_and_a_course_share_the_allowance(self):
        self.assertTrue(ai_quota.take(self.teacher, self.teacher.profile))   # as the quiz generator does
        self.assertContains(self.create()[0], 'Лимит на сегодня')
        self.assertFalse(CourseAIJob.objects.exists())

    def test_a_draft_that_produced_nothing_is_given_back(self):
        def down(*args, **kwargs):
            raise quiz_ai.AIError('down')

        with patch.object(quiz_ai, 'ask', down):
            self.client_of(self.teacher).post(reverse('course_ai_new'), FORM)
        self.assertEqual(CourseAIJob.objects.get().status, CourseAIJob.FAILED)
        self.create()
        self.assertEqual(CourseAIJob.objects.count(), 2)

    def test_one_draft_at_a_time_and_section_switches(self):
        job = CourseAIJob.objects.create(profile=self.teacher.profile, params={'topic': 'x'}, token='t')
        self.assertContains(self.create()[0], 'ещё создаётся')
        CourseAIJob.objects.filter(id=job.id).delete()
        MiscConfig.objects.create(key='course_ai_disabled', value='Отключено')
        cache.clear()
        response = self.create()[0]
        self.assertContains(response, 'Отключено', status_code=403)
        self.assertFalse(CourseAIJob.objects.exists())

    @override_settings(QUIZ_AI_GEMINI_KEY=None)
    def test_without_a_key_nothing_starts(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertContains(self.create()[0], 'ИИ не подключён')
        self.assertFalse(CourseAIJob.objects.exists())

    def test_failed_lesson_can_be_written_later(self):
        self.create(FakeModel(fail_lessons=[2]))
        job = CourseAIJob.objects.get()
        self.assertEqual(job.status, CourseAIJob.PARTIAL)
        self.assertEqual([row['status'] for row in job.plan], ['done', 'failed', 'done'])
        model = FakeModel()
        with patch.object(quiz_ai, 'ask', model):
            self.client_of(self.teacher).post(reverse('course_ai_resume', args=(job.id,)))
        job.refresh_from_db()
        self.assertEqual((job.status, job.runs, len(model.prompts)), (CourseAIJob.DONE, 2, 1))
        self.assertEqual([x.title for x in job.course.lessons.order_by('order')],
                         ['Что такое дробь', 'Сравнение', 'Сложение'])

    def test_stops_after_two_failures_in_a_row(self):
        _response, model = self.create(FakeModel(fail_lessons=[1, 2]))
        job = CourseAIJob.objects.get()
        self.assertEqual((job.status, [r['status'] for r in job.plan]),
                         (CourseAIJob.FAILED, ['failed', 'failed', 'wait']))
        self.assertEqual(len(model.prompts), 5)

    def test_model_down_for_the_plan_leaves_no_course(self):
        with patch.object(quiz_ai, 'ask', side_effect=quiz_ai.AIError('down')):
            self.client_of(self.teacher).post(reverse('course_ai_new'), FORM)
        self.assertEqual(CourseAIJob.objects.get().status, CourseAIJob.FAILED)
        self.assertFalse(Course.objects.exists())

    def test_lost_thread_can_be_continued_and_the_old_one_has_no_say(self):
        job = CourseAIJob.objects.create(profile=self.teacher.profile, token='old',
                                         params=course_ai.clean_params(FORM))
        self.assertFalse(course_ai.can_resume(job))
        CourseAIJob.objects.filter(id=job.id).update(heartbeat=timezone.now() - datetime.timedelta(minutes=30))
        job.refresh_from_db()
        self.assertTrue(course_ai.can_resume(job))
        with patch.object(quiz_ai, 'ask', FakeModel()):
            self.client_of(self.teacher).post(reverse('course_ai_resume', args=(job.id,)))
            course_ai.run(job.id, 'old', 'Старый поток')
        self.assertEqual(Course.objects.count(), 1)
        with self.assertRaises(course_ai.Superseded):
            course_ai.save_job(job, 'old')

    def test_lessons_added_to_a_published_course_stay_drafts(self):
        self.create(FakeModel(fail_lessons=[2]))
        job = CourseAIJob.objects.get()
        Course.objects.filter(id=job.course_id).update(status=Course.PUBLISHED)
        with patch.object(quiz_ai, 'ask', FakeModel()):
            self.client_of(self.teacher).post(reverse('course_ai_resume', args=(job.id,)))
        self.assertEqual(list(job.course.lessons.order_by('order').values_list('is_draft', flat=True)),
                         [False, True, False])

    def test_progress_belongs_to_its_teacher(self):
        self.create()
        job = CourseAIJob.objects.get()
        other = create_user(username='teach2')
        other.profile.is_teacher = True
        other.profile.save()
        for name in ('course_ai_job', 'course_ai_status'):
            self.assertEqual(self.client_of(other).get(reverse(name, args=(job.id,))).status_code, 404)
            self.assertEqual(Client().get(reverse(name, args=(job.id,))).status_code, 302)
        self.assertEqual(self.client_of(other).post(reverse('course_ai_resume', args=(job.id,))).status_code, 404)
        state = self.client_of(self.teacher).get(reverse('course_ai_status', args=(job.id,))).json()
        self.assertEqual((state['status'], state['done'], state['total']), ('done', 3, 3))
        self.assertContains(self.client_of(self.teacher).get(reverse('course_ai_job', args=(job.id,))),
                            'Черновик готов')

    def test_wishes_stay_within_limits(self):
        params = course_ai.clean_params({'topic': ' x ' * 500, 'modules': '99', 'lessons': '99', 'questions': '0',
                                         'language': 'xx', 'level': 'xx', 'details': 'д' * 50000})
        self.assertLessEqual(params['modules'] * params['lessons'], course_ai.MAX_LESSONS)
        self.assertEqual((len(params['topic']), len(params['details']), params['language'], params['level'],
                          params['questions']), (200, 15000, 'ru', 'easy', 3))

    def test_bad_questions_are_dropped(self):
        for bad in ({'type': 'number', 'text': 'q', 'answers': ['много']},
                    {'type': 'text', 'text': 'q', 'answers': ['очень длинный ответ из многих разных слов']},
                    {'type': 'multi', 'text': 'q', 'options': [{'text': t, 'correct': True} for t in 'abc']},
                    {'type': 'single', 'text': 'q', 'options': [{'text': 'a', 'correct': True}, {'text': 'A '}]},
                    {'type': 'essay', 'text': 'q'}, 'строка'):
            self.assertIsNone(course_ai.clean_question(bad), bad)
