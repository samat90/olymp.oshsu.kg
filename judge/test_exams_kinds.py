"""The module «Тесты»: self-check with an explanation right after each answer, the adaptive test, a test on
material, the anonymous survey, the growth report and the chart of answers for the projector."""
from django.test import Client
from django.urls import reverse

from judge.models import ExamAttempt, QuizQuestion as Question
from judge.test_exams import Q, add, logged, post_json
from judge.test_exams_more import ExamPartsBase
from judge.utils import exams


def right_and_wrong(attempt, index):
    entry = attempt.variant[index]
    question = Question.objects.get(id=entry['qid'])
    right = question.options.get(is_correct=True).id
    wrong = question.options.filter(is_correct=False).first().id
    return right, wrong


class InstantFeedbackTest(ExamPartsBase):
    def test_explanation_after_the_answer_and_the_lock(self):
        exam = self.exam('practice', shuffle_options=False)
        Question.objects.filter(quiz=exam.pool).update(explanation='Потому что так')
        self.assertTrue(exams.settings_of(exam)['instant_feedback'])
        client, _r = self.go(exam, self.student)
        attempt = ExamAttempt.objects.get(exam=exam)
        right, wrong = right_and_wrong(attempt, 0)
        url = reverse('exam_answer', args=[exam.code])
        data = post_json(client, url, {'index': 0, 'value': wrong}).json()
        self.assertFalse(data['feedback']['right'])
        self.assertTrue(data['feedback']['correct'])
        self.assertIn('Потому что так', data['feedback']['explanation'])
        response = post_json(client, url, {'index': 0, 'value': right})
        self.assertEqual(response.status_code, 400)          # the answer is locked once it is checked
        data = post_json(client, url, {'index': 1, 'value': right_and_wrong(attempt, 1)[0]}).json()
        self.assertTrue(data['feedback']['right'])
        config = client.get(reverse('exam_take', args=[exam.code])).context['config']
        self.assertEqual(set(config['feedback']), {'0', '1'})
        self.assertNotIn('correct', config['questions'][2])   # nothing is shown before the answer

    def test_no_feedback_in_a_control_test(self):
        exam = self.exam('control', shuffle_options=False)
        client, _r = self.go(exam, self.student)
        attempt = ExamAttempt.objects.get(exam=exam)
        data = post_json(client, reverse('exam_answer', args=[exam.code]),
                         {'index': 0, 'value': right_and_wrong(attempt, 0)[0]}).json()
        self.assertIsNone(data.get('feedback'))


class AdaptiveTest(ExamPartsBase):
    def adaptive_exam(self):
        exam = self.exam(adaptive=True, shuffle_options=False)
        exam.pool.questions.all().delete()
        for level in (Question.EASY, Question.MEDIUM, Question.HARD) * 2:
            add(exam.pool, Q.SINGLE, [('Да', True), ('Нет', False)], difficulty=level,
                text='Вопрос уровня %s, текст подлиннее' % level)
        return exam

    def test_harder_after_a_right_answer_easier_after_a_wrong_one(self):
        exam = self.adaptive_exam()
        cfg = exams.settings_of(exam)
        self.assertTrue(cfg['one_per_page'])
        self.assertEqual(cfg['navigation'], 'forward')
        client, _r = self.go(exam, self.student)
        attempt = ExamAttempt.objects.get(exam=exam)
        self.assertEqual(len(attempt.variant), 1)
        self.assertEqual(attempt.plan['total'], 6)
        level = lambda entry: Question.objects.get(id=entry['qid']).difficulty  # noqa: E731
        self.assertEqual(level(attempt.variant[0]), Question.MEDIUM)
        url = reverse('exam_answer', args=[exam.code])
        data = post_json(client, url, {'index': 0, 'value': right_and_wrong(attempt, 0)[0]}).json()
        self.assertEqual(data['next']['i'], 1)
        attempt.refresh_from_db()
        self.assertEqual(level(attempt.variant[1]), Question.HARD)
        post_json(client, url, {'index': 1, 'value': right_and_wrong(attempt, 1)[1]})
        attempt.refresh_from_db()
        self.assertEqual(level(attempt.variant[2]), Question.MEDIUM)
        self.assertEqual(len({e['qid'] for e in attempt.variant}), 3)
        config = client.get(reverse('exam_take', args=[exam.code])).context['config']
        self.assertEqual(config['total'], 6)
        self.assertEqual(len(config['questions']), 3)

    def test_the_test_ends_after_all_questions(self):
        exam = self.adaptive_exam()
        client, _r = self.go(exam, self.student)
        url = reverse('exam_answer', args=[exam.code])
        for index in range(6):
            attempt = ExamAttempt.objects.get(exam=exam)
            data = post_json(client, url, {'index': index, 'value': right_and_wrong(attempt, index)[0]}).json()
        self.assertIsNone(data.get('next'))
        attempt.refresh_from_db()
        self.assertEqual(len(attempt.variant), 6)
        post_json(client, reverse('exam_submit', args=[exam.code]), {})
        attempt.refresh_from_db()
        self.assertEqual(attempt.percent, 100)


class MaterialTest(ExamPartsBase):
    def test_questions_open_after_the_material(self):
        exam = self.exam('material', material='**Закон Ома**: I = U / R', shuffle_options=False)
        client, _r = self.go(exam, self.student)
        config = client.get(reverse('exam_take', args=[exam.code])).context['config']
        self.assertIn('Закон Ома', config['material']['html'])
        self.assertFalse(config['materialRead'])
        url = reverse('exam_answer', args=[exam.code])
        attempt = ExamAttempt.objects.get(exam=exam)
        value = right_and_wrong(attempt, 0)[0]
        self.assertEqual(post_json(client, url, {'index': 0, 'value': value}).status_code, 400)
        post_json(client, reverse('exam_event', args=[exam.code]), {'kind': 'read'})
        self.assertEqual(post_json(client, url, {'index': 0, 'value': value}).status_code, 200)
        self.assertTrue(client.get(reverse('exam_take', args=[exam.code])).context['config']['materialRead'])

    def test_only_youtube_video_is_kept(self):
        cfg = exams.clean_settings({'material_video': 'https://youtu.be/dQw4w9WgXcQ?t=30'}, 'material')
        self.assertTrue(cfg['material_video'])
        self.assertEqual(exams.material_of(cfg)['video'], {'id': 'dQw4w9WgXcQ', 'start': 30})
        other = exams.clean_settings({'material_video': 'https://example.com/x'}, 'material')
        self.assertEqual(other['material_video'], '')


class AnonymousTest(ExamPartsBase):
    def test_names_are_hidden(self):
        exam = self.exam('survey')
        self.assertTrue(exams.settings_of(exam)['anonymous'])
        self.go(exam, self.student)
        attempt = ExamAttempt.objects.get(exam=exam)
        self.assertNotIn('Осмонов', attempt.name)
        page = logged(self.teacher).get(reverse('exam_answers', args=[exam.key]))
        self.assertNotContains(page, 'Осмонов')

    def test_guest_needs_no_name(self):
        exam = self.exam('survey', guests=True)
        client = Client()
        response = client.post(reverse('exam_go', args=[exam.code]), {})
        self.assertNotIn('error=', response.url)
        self.assertIn('ex_guest', response.cookies)
        page = Client().get(reverse('exam_start', args=[exam.code]))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="name"')


class GrowthTest(ExamPartsBase):
    def test_report_of_growth(self):
        entrance = self.exam(shuffle_options=False)
        final = self.exam('final', shuffle_options=False)
        Question.objects.filter(quiz__in=[entrance.pool, final.pool]).update(topic='Дроби')
        client = logged(self.teacher)
        self.assertRedirects(client.get(reverse('exam_growth', args=[final.key])),
                             reverse('exam_settings', args=[final.key]) + '#f-baseline', fetch_redirect_response=False)
        for exam, right in ((entrance, 1), (final, 3)):
            student, _r = self.go(exam, self.student)
            attempt = ExamAttempt.objects.get(exam=exam)
            for index in range(3):
                good, bad = right_and_wrong(attempt, index)
                post_json(student, reverse('exam_answer', args=[exam.code]),
                          {'index': index, 'value': good if index < right else bad})
            post_json(student, reverse('exam_submit', args=[exam.code]), {})
        settings = exams.settings_of(final)
        settings['baseline'] = entrance.key
        final.settings = settings
        final.save()
        page = client.get(reverse('exam_growth', args=[final.key]))
        self.assertEqual(page.status_code, 200)
        report = page.context['report']
        self.assertEqual(len(report['rows']), 1)
        name, before, after, change = report['rows'][0]
        self.assertAlmostEqual(before, 33.3, places=0)
        self.assertEqual(after, 100)
        self.assertEqual(report['topics'], [('Дроби', 33, 100)])
        answers = client.get(reverse('exam_answers', args=[final.key]))
        self.assertContains(answers, reverse('exam_growth', args=[final.key]))

    def test_baseline_must_be_own_test(self):
        final = self.exam('final')
        other = self.exam()
        client = logged(self.teacher)
        page = client.get(reverse('exam_settings', args=[final.key]))
        self.assertIn(other.key, [e[0] for e in page.context['baselines']])
        self.assertNotIn(final.key, [e[0] for e in page.context['baselines']])


class LiveChartTest(ExamPartsBase):
    def test_answers_on_the_projector(self):
        exam = self.exam('survey', show_chart=True, shuffle_options=False)
        exam.mode = 'live'
        exam.save()
        clients = [self.go(exam, user)[0] for user in (self.student, self.student2)]
        exams.live_action(exam, 'start')
        attempt = ExamAttempt.objects.filter(exam=exam).first()
        right, wrong = right_and_wrong(attempt, 0)
        for client, value in zip(clients, (right, right)):
            post_json(client, reverse('exam_answer', args=[exam.code]), {'index': 0, 'value': value})
        state = logged(self.teacher).get(reverse('exam_live_state', args=[exam.key])).json()
        self.assertEqual(sorted(r['count'] for r in state['chart']), [0, 2])
