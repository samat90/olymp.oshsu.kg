import json
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from judge.models import ExamAnswer, ExamAttempt, QuizQuestion as Q
from judge.test_exams import add, logged, make_exam, post_json, teacher
from judge.models.tests.util import create_user
from judge.utils import ai_suspicion as ai, exam_ai

LONG = 'Цикл while повторяет тело, пока условие истинно; for проходит по элементам последовательности.'


# How the page counts an answer written by hand, and one copied in.
TYPED = {'pasted': 0, 'typed': 300, 'active': 150000, 'hidden': 1}
COPIED = {'pasted': 300, 'typed': 0, 'active': 0, 'hidden': 4}


class LevelTests(SimpleTestCase):
    def test_style_alone_is_slight_at_most(self):
        for probability, level in ((None, 0), (0, 0), (59, 0), (60, 0), (84, 0), (85, 1), (100, 1)):
            self.assertEqual(ai.level_of(probability, {}, 300), level, probability)
            self.assertEqual(ai.level_of(probability, TYPED, 300), level, probability)

    def test_short_answers_are_never_suspicious(self):
        self.assertEqual(ai.level_of(100, {'pasted': 39, 'hidden': 9}, 39), 0)
        self.assertEqual(ai.level_of(100, {}, ai.MIN_LENGTH), 1)

    def test_style_with_the_page(self):
        pasted = {'pasted': 300}
        self.assertEqual(ai.level_of(30, pasted, 300), 0)
        self.assertEqual(ai.level_of(60, pasted, 300), 1)
        self.assertEqual(ai.level_of(90, pasted, 300), 2)
        self.assertEqual(ai.level_of(60, COPIED, 300), 2)
        self.assertEqual(ai.level_of(90, COPIED, 300), 3)

    def test_the_page_alone(self):
        self.assertEqual(ai.level_of(0, {'pasted': 300}, 300), 0)
        self.assertEqual(ai.level_of(0, {'hidden': 9}, 300), 0)
        self.assertEqual(ai.level_of(0, COPIED, 300), 1)
        self.assertEqual(ai.level_of(None, COPIED, 300), 1)

    def test_answers_written_by_hand_are_left_alone(self):
        # A learner who writes well, looks at the lesson now and then and pastes a line or two from it.
        for signals in (TYPED, {'pasted': 60, 'typed': 240, 'active': 90000, 'hidden': 2}, {}):
            for probability in (0, 30, 60, 80):
                self.assertEqual(ai.level_of(probability, signals, 300), 0, (signals, probability))

    def test_signals(self):
        self.assertEqual(ai.behaviour({'pasted': 79}, 100), 0)
        self.assertEqual(ai.behaviour({'pasted': 80}, 100), 1)
        self.assertEqual(ai.behaviour({'pasted': 79}, 79), 0)                     # too short to tell
        self.assertEqual(ai.behaviour({'typed': 200, 'active': 20000}, 200), 1)   # 10 a second
        self.assertEqual(ai.behaviour({'typed': 200, 'active': 40000}, 200), 0)   # 5 a second
        self.assertEqual(ai.behaviour({'typed': 100, 'active': 1000}, 200), 0)    # too few to tell
        self.assertEqual(ai.behaviour({'typed': 200, 'active': 0}, 200), 0)
        self.assertEqual(ai.behaviour({'hidden': 2}, 200), 0)
        self.assertEqual(ai.behaviour({'hidden': 3}, 200), 1)
        self.assertEqual(ai.behaviour(TYPED, 300), 0)
        self.assertEqual(ai.behaviour(COPIED, 300), 2)

    def test_caps(self):
        self.assertEqual(ai.capped(10, 10, 0), 10)
        self.assertEqual(ai.capped(10, 10, 1), 7.0)
        self.assertEqual(ai.capped(10, 10, 2), 4.0)
        self.assertEqual(ai.capped(10, 10, 3), 2.0)
        self.assertEqual(ai.capped(3, 10, 2), 3)          # under the cap: as it was
        self.assertEqual(ai.capped(3, 3, 2), 1.2)
        self.assertEqual(ai.capped(4, 4, 1), 2.8)
        self.assertEqual(ai.capped(1, 1, 3), 0.2)
        self.assertEqual(ai.capped(None, 10, 3), None)
        self.assertEqual(ai.capped(0, 0, 3), 0)

    def test_only_the_highest_level_needs_the_teacher(self):
        self.assertEqual([ai.needs_teacher(level) for level in ai.LEVELS], [False, False, False, True])

    def test_clean_and_merge(self):
        self.assertEqual(ai.clean_signals({'pasted': '12', 'typed': True, 'active': -3, 'hidden': 1e20, 'x': 1}),
                         {'pasted': 12, 'active': 0, 'hidden': ai.SIGNAL_LIMIT})
        self.assertEqual(ai.clean_signals('nonsense'), {})
        self.assertEqual(ai.merged({'pasted': 50, 'hidden': 1}, {'pasted': 10, 'hidden': 2}),
                         {'pasted': 50, 'hidden': 2})
        self.assertEqual(ai.merged(None, None), {})

    def test_from_the_form(self):
        self.assertEqual(ai.signals_from_post('{"pasted": 5, "hidden": 1}'), {'pasted': 5, 'hidden': 1})
        for raw in (None, '', '{', '[1]', 'x' * 501):
            self.assertEqual(ai.signals_from_post(raw), {}, raw)

    def test_text_length_squeezes_spaces(self):
        self.assertEqual(ai.text_length('  a \n\n  b  '), 3)
        self.assertEqual(ai.text_length(None), 0)


class ExamSuspicionTest(TestCase):
    def setUp(self):
        cache.clear()
        self.teacher = teacher('susteacher')
        self.exam = make_exam(self.teacher, 'control', ai_check='score', duration=0, fullscreen=False,
                              shuffle_questions=False)
        self.open = add(self.exam.pool, Q.OPEN, points=10,
                        rubric={'criteria': [{'text': 'Отличия циклов', 'points': 10}]})
        self.student = create_user(username='susstudent')

    def answer(self, probability, text=LONG, signals=None, confidence=0.9):
        def ask(owner, prompt, parse):
            ids = [json.loads(line)['id'] for line in prompt.splitlines() if line.startswith('{')]
            return [{'id': i, 'criteria': [10], 'comment': 'Верно', 'confidence': confidence,
                     'ai_probability': probability} for i in ids]
        client = logged(self.student)
        client.post(reverse('exam_go', args=[self.exam.code]))
        body = {'index': 0, 'value': text}
        if signals is not None:
            body['signals'] = signals
        with patch.object(exam_ai, 'ask_pool', side_effect=ask):
            post_json(client, reverse('exam_answer', args=[self.exam.code]), body)
            post_json(client, reverse('exam_submit', args=[self.exam.code]), {})
        return ExamAnswer.objects.get(attempt__exam=self.exam)

    def test_no_signs(self):
        answer = self.answer(10, signals=TYPED)
        self.assertEqual((answer.final_points, answer.ai_points, answer.ai_level), (10, 10, 0))

    def test_a_well_written_answer_typed_by_hand_keeps_its_points(self):
        answer = self.answer(80, signals=TYPED)
        self.assertEqual((answer.final_points, answer.ai_level, answer.ai_probability), (10, 0, 80))

    def test_style_alone_is_slight(self):
        answer = self.answer(95)
        self.assertEqual((answer.final_points, answer.ai_level), (7.0, 1))
        self.assertEqual(answer.attempt.status, ExamAttempt.CHECKED)

    def test_style_and_the_page_together(self):
        answer = self.answer(70, signals=COPIED)
        self.assertEqual((answer.final_points, answer.ai_level), (4.0, 2))
        self.assertEqual(answer.signals, COPIED)

    def test_almost_certain_waits_for_the_teacher(self):
        answer = self.answer(95, signals=COPIED)
        self.assertEqual((answer.final_points, answer.ai_points, answer.needs_review), (None, 2.0, True))
        self.assertNotEqual(answer.attempt.status, ExamAttempt.CHECKED)

    def test_the_hint_mode_suggests_the_capped_points(self):
        cfg = dict(self.exam.settings)
        cfg['ai_check'] = 'hint'
        type(self.exam).objects.filter(id=self.exam.id).update(settings=cfg)
        answer = self.answer(70, signals=COPIED)
        self.assertEqual((answer.final_points, answer.ai_points, answer.needs_review), (None, 4.0, True))

    def test_a_short_answer_is_not_suspicious(self):
        answer = self.answer(95, text='Цикл for', signals=COPIED)
        self.assertEqual((answer.final_points, answer.ai_level), (10, 0))

    def test_a_reload_does_not_wipe_the_signals(self):
        client = logged(self.student)
        client.post(reverse('exam_go', args=[self.exam.code]))
        url = reverse('exam_answer', args=[self.exam.code])
        post_json(client, url, {'index': 0, 'value': LONG, 'signals': {'pasted': 90, 'hidden': 1}})
        post_json(client, url, {'index': 0, 'value': LONG, 'signals': {'pasted': 0, 'hidden': 2}})
        self.assertEqual(ExamAnswer.objects.get().signals, {'pasted': 90, 'hidden': 2})

    def test_the_student_never_sees_the_level(self):
        self.answer(70, signals=COPIED)
        attempt = ExamAttempt.objects.get()
        client = logged(self.student)
        page = client.get(reverse('exam_result', args=[self.exam.code, attempt.id]))
        self.assertNotContains(page, 'data-ai-level')
        self.assertNotContains(page, 'сгенерирован')

    def test_the_teacher_sees_it(self):
        self.answer(95, signals=COPIED)
        page = logged(self.teacher).get(reverse('exam_answers', args=[self.exam.key]), {'tab': 'review'})
        self.assertContains(page, 'data-ai-level="3"')
        attempt = ExamAttempt.objects.get()
        page = logged(self.teacher).get(reverse('exam_attempt', args=[self.exam.key, attempt.id]))
        self.assertContains(page, 'data-ai-level="3"')

    def test_the_model_is_asked_for_a_number_and_not_to_tell(self):
        self.assertIn('ai_probability', exam_ai.prompt_for({'source_text': 'x', 'points': 1, 'rubric': {
            'criteria': [{'text': 'a', 'points': 1}]}}, []))
        self.assertIn('В комментарии не пиши, похож ли ответ на сгенерированный', exam_ai.SYSTEM)
        self.assertIn('Обычная работа ученика — не выше 30', exam_ai.SYSTEM)
        self.assertNotIn('особенно строго', exam_ai.SYSTEM)

    def test_the_take_page_loads_the_tracker(self):
        client = logged(self.student)
        client.post(reverse('exam_go', args=[self.exam.code]))
        page = client.get(reverse('exam_take', args=[self.exam.code]))
        self.assertContains(page, 'answer_signals.js')
