"""The module «Тесты»: assistants of the teacher and the paper copy of the variants."""
from django.urls import reverse

from judge.models import ExamAnswer, ExamAttempt
from judge.models.tests.util import create_user
from judge.test_exams import Q, add, logged, post_json
from judge.test_exams_more import ExamPartsBase
from judge.utils import exams


class AssistantTest(ExamPartsBase):
    def settings_data(self, exam, assistants):
        return {'title': exam.title, 'kind': exam.kind, 'mode': 'self', 'access': 'link', 'navigation': 'free',
                'protection': 'soft', 'scale': 'five', 'show_result': 'score', 'show_when': 'submit',
                'assistants': assistants}

    def test_assistant_checks_but_does_not_change(self):
        exam = self.exam()
        add(exam.pool, Q.OPEN, text='Объясните своими словами, что такое цикл')
        helper = create_user(username='Helper1')
        client = logged(self.teacher)
        url = reverse('exam_settings', args=[exam.key])
        response = client.post(url, self.settings_data(exam, 'nobody_here'))
        self.assertEqual(response.status_code, 200)            # an unknown login is an error
        response = client.post(url, self.settings_data(exam, 'helper1, moreteacher'))
        self.assertEqual(response.status_code, 302)
        exam.refresh_from_db()
        self.assertEqual(exams.settings_of(exam)['assistants'], ['Helper1'])   # the real login, not the author

        student, _r = self.go(exam, self.student)
        post_json(student, reverse('exam_answer', args=[exam.code]), {'index': 3, 'value': 'Повторение действий'})
        post_json(student, reverse('exam_submit', args=[exam.code]), {})
        attempt = ExamAttempt.objects.get(exam=exam)
        answer = ExamAnswer.objects.get(attempt=attempt, index=3)

        assistant = logged(helper)
        page = assistant.get(reverse('exam_answers', args=[exam.key]) + '?tab=review')
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, reverse('exam_settings', args=[exam.key]))
        self.assertEqual(assistant.get(reverse('exam_answers', args=[exam.key]) + '?tab=events').status_code, 200)
        self.assertEqual(assistant.get(reverse('exam_attempt', args=[exam.key, attempt.id])).status_code, 200)
        response = assistant.post(reverse('exam_grade', args=[exam.key, answer.id]), {'points': '1'})
        self.assertIn(response.status_code, (200, 302))
        answer.refresh_from_db()
        self.assertEqual(answer.points, 1)
        self.assertFalse(answer.needs_review)
        for name in ('exam_settings', 'exam_questions', 'exam_dashboard', 'exam_print'):
            self.assertEqual(assistant.get(reverse(name, args=[exam.key])).status_code, 404, name)
        self.assertEqual(assistant.post(reverse('exam_delete', args=[exam.key])).status_code, 404)
        self.assertEqual(assistant.post(reverse('exam_decide', args=[exam.key, attempt.id]),
                                        {'action': 'annul'}).status_code, 404)
        home = assistant.get(reverse('exam_home'))
        self.assertIn(exam, list(home.context['assisting']))
        # someone else sees nothing
        self.assertEqual(logged(self.student2).get(reverse('exam_answers', args=[exam.key])).status_code, 404)

    def test_no_more_than_ten(self):
        exam = self.exam()
        names = ['helper%d' % n for n in range(11)]
        for name in names:
            create_user(username=name)
        response = logged(self.teacher).post(reverse('exam_settings', args=[exam.key]),
                                             self.settings_data(exam, ' '.join(names)))
        self.assertEqual(response.status_code, 200)


class PrintTest(ExamPartsBase):
    def test_paper_variants_are_the_tickets(self):
        exam = self.exam(variants=2, shuffle_questions=True, shuffle_options=True)
        client = logged(self.teacher)
        page = client.get(reverse('exam_print', args=[exam.key]))
        self.assertEqual(page.status_code, 200)
        variants = page.context['variants']
        self.assertEqual([n for n, _e in variants], [1, 2])
        self.go(exam, self.student)
        online = ExamAttempt.objects.get(exam=exam)
        self.assertEqual(online.variant_no, 1)
        self.assertEqual([e['qid'] for e in variants[0][1]], [e['qid'] for e in online.variant])
        self.assertEqual([[o['id'] for o in e['options']] for e in variants[0][1]],
                         [[o['id'] for o in e['options']] for e in online.variant])
        one = client.get(reverse('exam_print', args=[exam.key]) + '?v=2&key=1')
        self.assertEqual([n for n, _e in one.context['variants']], [2])
        self.assertTrue(one.context['with_key'])
        self.assertContains(one, 'class="pr-key"')
        self.assertNotContains(page, 'class="pr-key"')

    def test_one_variant_without_tickets(self):
        exam = self.exam()
        page = logged(self.teacher).get(reverse('exam_print', args=[exam.key]))
        self.assertEqual(len(page.context['variants']), 1)
        self.assertEqual(len(page.context['variants'][0][1]), 3)
        self.assertContains(logged(self.teacher).get(reverse('exam_dashboard', args=[exam.key])),
                            reverse('exam_print', args=[exam.key]))
