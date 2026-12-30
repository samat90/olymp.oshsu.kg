"""The module «Тесты», the parts added after the first version: time for a question, hiding the question, reminders,
the teacher's notices, required names, the language of a test, AI hints for short answers."""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import ExamAnswer, ExamAttempt, GroupMember, Notification, StudyGroup
from judge.models.tests.util import create_user
from judge.test_exams import Q, add, logged, make_exam, post_json, teacher
from judge.utils import exam_ai, exams


class ExamPartsBase(TestCase):
    def setUp(self):
        cache.clear()
        self.teacher = teacher('moreteacher', rights=('tests', 'classes'))
        self.student = create_user(username='morestudent', first_name='Айбек', last_name='Осмонов')
        self.student2 = create_user(username='morestudent2')
        self.group = StudyGroup.objects.create(teacher=self.teacher.profile, title='11 Б', code='MRG234')
        for user in (self.student, self.student2):
            GroupMember.objects.create(group=self.group, profile=user.profile)

    def exam(self, kind='homework', **settings):
        options = dict(duration=0, shuffle_questions=False, fullscreen=False, require_name=False)
        options.update(settings)
        exam = make_exam(self.teacher, kind, **options)
        for n in range(3):
            add(exam.pool, Q.SINGLE, [('Да', True), ('Нет', False)], text='Вопрос номер %d, текст подлиннее' % n)
        return exam

    def go(self, exam, user, data=None):
        client = logged(user)
        response = client.post(reverse('exam_go', args=[exam.code]), data or {})
        return client, response


class QuestionTimeTest(ExamPartsBase):
    def test_time_for_a_question(self):
        exam = self.exam(question_seconds=30, navigation='free', one_per_page=False)
        cfg = exams.settings_of(exam)
        self.assertTrue(cfg['one_per_page'])
        self.assertEqual(cfg['navigation'], 'forward')
        client, _r = self.go(exam, self.student)
        config = client.get(reverse('exam_take', args=[exam.code])).context['config']
        self.assertEqual(config['settings']['question_seconds'], 30)
        self.assertEqual(config['questionLeft'], 30)
        attempt = ExamAttempt.objects.get(exam=exam)
        self.assertIn('0', attempt.timing)
        url = reverse('exam_answer', args=[exam.code])
        self.assertEqual(post_json(client, url, {'index': 0, 'value': None}).status_code, 200)
        attempt.refresh_from_db()
        self.assertEqual(attempt.position, 1)
        self.assertIn('1', attempt.timing)
        # the time of the second question is over: the answer is refused and the student moves on
        attempt.timing['1'] -= 60
        ExamAttempt.objects.filter(id=attempt.id).update(timing=attempt.timing)
        response = post_json(client, url, {'index': 1, 'value': attempt.variant[1]['options'][0]['id']})
        self.assertEqual(response.status_code, 400)
        attempt.refresh_from_db()
        self.assertEqual(attempt.position, 2)
        self.assertIn('2', attempt.timing)
        # a reload does not restart the time of a question
        first = attempt.timing['2']
        client.get(reverse('exam_take', args=[exam.code]))
        attempt.refresh_from_db()
        self.assertEqual(attempt.timing['2'], first)

    def test_live_question_time(self):
        exam = self.exam(question_seconds=20)
        exam.mode = 'live'
        exam.save()
        client, _r = self.go(exam, self.student)
        exams.live_action(exam, 'start')
        url = reverse('exam_answer', args=[exam.code])
        right = ExamAttempt.objects.get(exam=exam).variant[0]['options'][0]['id']
        response = post_json(client, url, {'index': 0, 'value': right})
        self.assertEqual(response.status_code, 200, response.content.decode())
        exam.refresh_from_db()
        self.assertEqual(exams.shown_left(exams.live_question_left(exam)), 20)
        exam.live['opened'] -= 100
        exam.save()
        self.assertEqual(exams.live_question_left(exam), 0)
        self.assertEqual(post_json(client, url, {'index': 0, 'value': right}).status_code, 400)
        state = client.get(reverse('exam_state', args=[exam.code])).json()
        self.assertEqual(state['question_left'], 0)
        teacher_state = logged(self.teacher).get(reverse('exam_live_state', args=[exam.key])).json()
        self.assertEqual(teacher_state['left'], 0)


class ProtectionAndNamesTest(ExamPartsBase):
    def test_blur_setting_reaches_the_page(self):
        exam = self.exam(kind='control', protection='strict')
        client, _r = self.go(exam, self.student)
        response = client.get(reverse('exam_take', args=[exam.code]))
        self.assertTrue(response.context['config']['settings']['blur'])
        self.assertContains(response, 'ex-blur-note')
        off = self.exam(kind='control', protection='off')
        self.assertFalse(exams.settings_of(off)['blur'])

    def test_settings_page_saves_the_new_items(self):
        exam = self.exam()
        client = logged(self.teacher)
        self.assertEqual(client.get(reverse('exam_settings', args=[exam.key])).status_code, 200)
        response = client.post(reverse('exam_settings', args=[exam.key]), {
            'title': 'Новый', 'kind': exam.kind, 'mode': 'self', 'access': 'link', 'navigation': 'free',
            'protection': 'soft', 'blur': 'on', 'require_name': 'on', 'question_seconds': '45',
            'language': 'ky', 'remind_hours': '3', 'scale': 'five', 'show_result': 'score', 'show_when': 'submit'})
        self.assertEqual(response.status_code, 302)
        cfg = exams.settings_of(exam.__class__.objects.get(id=exam.id))
        self.assertEqual((cfg['blur'], cfg['require_name'], cfg['question_seconds'], cfg['language'],
                          cfg['remind_hours'], cfg['notify_done']), (True, True, 45, 'ky', 3, False))

    def test_name_before_a_control_test(self):
        exam = self.exam(kind='control', require_name=True)
        client = logged(self.student2)
        self.assertContains(client.get(reverse('exam_start', args=[exam.code])), 'name="last_name"')
        response = client.post(reverse('exam_go', args=[exam.code]))
        self.assertIn('error', response.url)
        self.assertFalse(ExamAttempt.objects.filter(exam=exam).exists())
        response = client.post(reverse('exam_go', args=[exam.code]), {'last_name': ' Асанов ', 'first_name': 'Бакыт'})
        self.assertTrue(response.url.endswith(reverse('exam_take', args=[exam.code])))
        self.student2.refresh_from_db()
        self.assertEqual((self.student2.last_name, self.student2.first_name), ('Асанов', 'Бакыт'))
        # with the name in the profile nothing is asked
        self.assertNotContains(logged(self.student).get(reverse('exam_start', args=[exam.code])), 'name="last_name"')

    def test_language_of_the_test(self):
        exam = self.exam(language='ky')
        response = logged(self.student).get(reverse('exam_start', args=[exam.code]))
        self.assertContains(response, 'Баштоо')
        exam.settings['language'] = ''
        exam.save()
        response = logged(self.student).get(reverse('exam_start', args=[exam.code]))
        self.assertNotContains(response, 'Баштоо')


class NoticesTest(ExamPartsBase):
    def test_closing_reminder(self):
        exam = self.exam(remind_hours=2)
        exam.group = self.group
        exam.closes_at = timezone.now() + timedelta(hours=5)
        exam.save()
        self.assertEqual(exams.send_reminders(), 0)       # too early
        exam.closes_at = timezone.now() + timedelta(hours=1)
        exam.save()
        client, _r = self.go(exam, self.student)
        post_json(client, reverse('exam_submit', args=[exam.code]), {})
        self.assertEqual(exams.send_reminders(), 1)       # only the one who has not handed it in
        rows = Notification.objects.filter(data__what='closing')
        self.assertEqual([r.recipient_id for r in rows], [self.student2.profile.id])
        self.assertEqual(exams.send_reminders(), 0)       # once
        off = self.exam(remind_hours=0)
        off.group = self.group
        off.closes_at = timezone.now() + timedelta(minutes=30)
        off.save()
        self.assertEqual(exams.send_reminders(), 0)

    def test_everybody_handed_in(self):
        exam = self.exam()
        exam.group = self.group
        exam.save()
        for user in (self.student, self.student2):
            self.assertFalse(Notification.objects.filter(data__what='all_done').exists())
            client, _r = self.go(exam, user)
            post_json(client, reverse('exam_submit', args=[exam.code]), {})
        rows = Notification.objects.filter(data__what='all_done')
        self.assertEqual([r.recipient_id for r in rows], [self.teacher.profile.id])
        exam.refresh_from_db()
        self.assertTrue(exam.done_notified)

    def test_tick_hands_in_late_work(self):
        exam = self.exam(duration=5)
        self.go(exam, self.student)
        attempt = ExamAttempt.objects.get(exam=exam)
        ExamAttempt.objects.filter(id=attempt.id).update(deadline=timezone.now() - timedelta(minutes=10))
        call_command('exam_tick')
        attempt.refresh_from_db()
        self.assertNotEqual(attempt.status, ExamAttempt.ACTIVE)


class MeaningHintTest(ExamPartsBase):
    def test_short_answer_that_means_the_same(self):
        exam = make_exam(self.teacher, 'control', ai_check='hint', duration=0, fullscreen=False,
                         shuffle_questions=False, require_name=False)
        add(exam.pool, Q.TEXT, data={'answers': ['Бишкек']}, points=2, text='Столица Кыргызстана, одним словом?')

        def ask(owner, prompt, parse):
            self.assertIn('Бишкек', prompt)
            self.assertNotIn('morestudent', prompt)
            ids = [int(line.split('"id": ')[1].split(',')[0]) for line in prompt.splitlines() if line.startswith('{')]
            return [{'id': i, 'same': True, 'confidence': 0.9, 'comment': 'Опечатка'} for i in ids]
        with patch.object(exam_ai, 'ask_pool', side_effect=ask) as asked:
            client, _r = self.go(exam, self.student)
            post_json(client, reverse('exam_answer', args=[exam.code]), {'index': 0, 'value': 'Бишкекк'})
            post_json(client, reverse('exam_submit', args=[exam.code]), {})
            client, _r = self.go(exam, self.student2)
            post_json(client, reverse('exam_answer', args=[exam.code]), {'index': 0, 'value': 'Бишкек'})
            post_json(client, reverse('exam_submit', args=[exam.code]), {})
        self.assertEqual(asked.call_count, 1)          # the right answer is not sent
        answer = ExamAnswer.objects.get(attempt__profile=self.student.profile)
        self.assertEqual((answer.ai_points, answer.ai_criteria, answer.needs_review), (2, ['same'], True))
        self.assertEqual(answer.attempt.__class__.objects.get(id=answer.attempt_id).status, ExamAttempt.CHECKING)
        page = logged(self.teacher).get(reverse('exam_attempt', args=[exam.key, answer.attempt_id]))
        self.assertContains(page, 'ex-ai-same')


class DigitCodesTest(ExamPartsBase):
    def test_new_tests_get_digits(self):
        client = logged(self.teacher)
        client.post(reverse('exam_new'), {'kind': 'control', 'title': 'Цифры'})
        exam = exams.Exam.objects.get(title='Цифры')
        self.assertTrue(exam.code.isdigit() and len(exam.code) == 6, exam.code)
        add(exam.pool, Q.SINGLE, [('Да', True), ('Нет', False)])
        exam.is_open = True
        exam.save()
        self.assertEqual(logged(self.student).get(reverse('exam_start', args=[exam.code])).status_code, 200)
        # the code works where a game PIN goes, and on the page of the tests
        self.assertRedirects(self.client.get(reverse('quiz_join'), {'pin': exam.code}),
                             reverse('exam_start', args=[exam.code]), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse('exam_enter'), {'code': exam.code}),
                             reverse('exam_start', args=[exam.code]), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('exam_enter'), {'code': '000001'}).status_code, 404)

    def test_old_letter_codes_still_open(self):
        exam = self.exam()
        self.assertTrue(exam.code.isalpha())
        self.assertEqual(logged(self.student).get(reverse('exam_start', args=[exam.code])).status_code, 200)

    def test_game_pins_never_take_a_test_code(self):
        from judge.utils import quiz_game
        exam = self.exam()
        exam.code = '123456'
        exam.save()
        with patch('random.SystemRandom.randint', side_effect=[123456, 654321]):
            self.assertEqual(quiz_game.new_pin(), '654321')


class AttemptNameTest(ExamPartsBase):
    """In «Тесты» a student is shown by surname and name, the login only when the profile has no name."""

    def test_name_else_login(self):
        self.student.first_name = 'Айбек Талантович'
        self.student.save()
        exam = self.exam()
        self.go(exam, self.student)
        self.go(exam, self.student2)
        names = {a.profile.user.username: a.name for a in ExamAttempt.objects.filter(exam=exam)}
        self.assertEqual(names, {'morestudent': 'Осмонов Айбек', 'morestudent2': 'morestudent2'})
        page = logged(self.teacher).get(reverse('exam_answers', args=[exam.key]), {'tab': 'summary'})
        self.assertContains(page, 'Осмонов Айбек')
        self.assertNotContains(page, 'Талантович')
