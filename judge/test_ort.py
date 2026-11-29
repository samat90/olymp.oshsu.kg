"""ORT preparation: the question bank, mock tests with a timer, practice, statistics, question of the day."""
import datetime
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import DailyActivity, MiscConfig, NavigationBar, OrtAttempt, OrtDayAnswer, OrtPassage, OrtQuestion
from judge.models.ort import SECTION_NAMES
from judge.models.tests.util import create_user
from judge.utils import achievements, ort, ort_content

# The mock test of the sections the site starts with (migration 0201).
MOCK_PLAN = (('math', 20), ('analogy', 10), ('completion', 10), ('reading', 10), ('grammar', 15))


class BankFileTests(SimpleTestCase):
    """The files of the bank themselves: a mistake here would reach every student."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.passages, cls.questions = ort_content.load()

    def test_size_and_unique_keys(self):
        keys = [q['key'] for q in self.questions]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertGreaterEqual(sum(q['language'] == 'ru' for q in self.questions), 150)

    def test_every_question_is_well_formed(self):
        passages = {p['key'] for p in self.passages}
        for q in self.questions:
            self.assertIn(q['section'], SECTION_NAMES, q['key'])
            self.assertEqual(len(q['options']), 4, q['key'])
            self.assertEqual(len(set(q['options'])), 4, q['key'])
            self.assertIn(q['correct'], range(4), q['key'])
            self.assertTrue(q['text'] and q['explanation'] and q['topic'], q['key'])
            self.assertLessEqual(len(q['key']), 40)
            self.assertEqual(q['section'] == 'reading', q['passage'] in passages, q['key'])

    def test_no_question_is_written_twice(self):
        seen = [(q['language'], q['text'], tuple(sorted(q['options']))) for q in self.questions]
        self.assertEqual(len(seen), len(set(seen)))

    def test_comparisons_agree_with_arithmetic(self):
        checked = 0
        for module in ort_content.modules():
            for row in getattr(module, 'COMPARE', []):
                answer, check = row[4], row[6]
                if check is None:
                    continue
                left, right = check
                expected = '=' if abs(left - right) < 1e-9 else ('A' if left > right else 'B')
                self.assertEqual(answer, expected, row[:4])
                checked += 1
        self.assertGreater(checked, 25)

    def test_each_language_can_fill_a_mock_test(self):
        for language in ('ru', 'ky'):
            for section, count in MOCK_PLAN:
                have = sum(q['language'] == language and q['section'] == section for q in self.questions)
                self.assertGreaterEqual(have, count, (language, section))

    def test_shuffling_is_stable_and_keeps_the_right_answer(self):
        options, correct = ort_content.shuffled('key-1', ['right', 'b', 'c', 'd'])
        self.assertEqual(options[correct], 'right')
        self.assertEqual((options, correct), ort_content.shuffled('key-1', ['right', 'b', 'c', 'd']))


@override_settings(LANGUAGE_CODE='ru')
class OrtTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('load_ort', stdout=StringIO())

    def setUp(self):
        cache.clear()
        self.user = create_user(username='stud')
        self.client = Client()
        self.client.force_login(self.user)

    def start(self, **data):
        response = self.client.post(reverse('ort_start'), dict({'lang': 'ru'}, **data))
        self.assertEqual(response.status_code, 302, response.content[:300])
        return OrtAttempt.objects.get(id=int(response.url.rstrip('/').split('/')[-1]))

    def answers(self, attempt, wrong=0):
        data = {}
        for number, question in enumerate(ort.questions_of(attempt)):
            value = question.correct if number >= wrong else (question.correct + 1) % 4
            data['q%d' % question.id] = value
        return data

    def test_loading_twice_adds_nothing_and_keeps_admin_edits(self):
        total = OrtQuestion.objects.count()
        question = OrtQuestion.objects.first()
        OrtQuestion.objects.filter(id=question.id).update(explanation='исправлено')
        call_command('load_ort', stdout=StringIO())
        self.assertEqual(OrtQuestion.objects.count(), total)
        self.assertEqual(OrtQuestion.objects.get(id=question.id).explanation, 'исправлено')
        self.assertEqual(OrtPassage.objects.count(), 8)
        MiscConfig.objects.filter(key='ort_bank_version').update(value='0')
        call_command('load_ort', stdout=StringIO())
        self.assertNotEqual(OrtQuestion.objects.get(id=question.id).explanation, 'исправлено')

    def test_mock_test_has_the_planned_sections_and_whole_texts(self):
        attempt = self.start(kind='mock')
        questions = ort.questions_of(attempt)
        self.assertEqual([q.section for q in questions],
                         [section for section, count in MOCK_PLAN for _n in range(count)])
        reading = [q.passage_id for q in questions if q.section == 'reading']
        self.assertEqual([reading.count(p) for p in dict.fromkeys(reading)], [5, 5])
        self.assertIsNotNone(attempt.deadline)
        self.assertEqual(self.start(kind='mock').id, attempt.id)

    def test_page_does_not_reveal_answers_and_saves_them(self):
        attempt = self.start(kind='train', section='math')
        page = self.client.get(reverse('ort_attempt', args=(attempt.id,)))
        self.assertEqual(page.status_code, 200)
        question = ort.questions_of(attempt)[0]
        self.assertNotContains(page, question.explanation)
        response = self.client.post(reverse('ort_save', args=(attempt.id,)),
                                    {'q%d' % question.id: question.correct, 'q999999': 1})
        self.assertEqual(response.json(), {'ok': True})
        attempt.refresh_from_db()
        self.assertEqual(attempt.answers, {str(question.id): question.correct})

    def test_finishing_grades_once_and_shows_mistakes(self):
        attempt = self.start(kind='train', section='analogy')
        url = reverse('ort_attempt', args=(attempt.id,))
        response = self.client.post(url, self.answers(attempt, wrong=3))
        self.assertEqual(response.url, reverse('ort_result', args=(attempt.id,)))
        attempt.refresh_from_db()
        self.assertEqual((attempt.score, attempt.total, attempt.by_section), (7, 10, {'analogy': [7, 10]}))
        self.client.post(url, self.answers(attempt))
        attempt.refresh_from_db()
        self.assertEqual(attempt.score, 7)
        page = self.client.get(response.url + '?show=wrong')
        self.assertEqual(page.content.decode().count('st-review-bad'), 3)
        self.assertNotContains(page, 'Примерный балл')
        stats = {row['key']: row for row in ort.section_stats(self.user.profile, 'ru')}
        self.assertEqual(stats['analogy']['percent'], 70)
        self.assertIsNone(stats['math']['percent'])

    def test_late_answers_are_not_accepted(self):
        attempt = self.start(kind='mock')
        OrtAttempt.objects.filter(id=attempt.id).update(
            deadline=timezone.now() - datetime.timedelta(seconds=ort.GRACE_SECONDS + 5))
        response = self.client.post(reverse('ort_save', args=(attempt.id,)), self.answers(attempt))
        self.assertEqual(response.status_code, 409)
        self.client.post(reverse('ort_attempt', args=(attempt.id,)), self.answers(attempt))
        attempt.refresh_from_db()
        self.assertEqual((attempt.score, attempt.answers), (0, {}))
        self.assertIsNotNone(attempt.finished)

    def test_saved_answers_count_when_the_time_ran_out(self):
        attempt = self.start(kind='mock')
        OrtAttempt.objects.filter(id=attempt.id).update(
            answers={name[1:]: value for name, value in self.answers(attempt).items()},
            deadline=timezone.now() - datetime.timedelta(hours=1))
        self.client.get(reverse('ort_home'))
        attempt.refresh_from_db()
        self.assertEqual(attempt.score, attempt.total)
        self.assertEqual(ort.approximate_score(attempt), 245)
        self.assertContains(self.client.get(reverse('ort_result', args=(attempt.id,))), 'Примерный балл')

    def test_only_a_really_taken_mock_gives_experience_once_a_day(self):
        now = timezone.now().replace(hour=6)

        def mock(minutes, answered, score):
            attempt = OrtAttempt.objects.create(
                profile=self.user.profile, kind='mock', total=10, score=score, finished=now,
                answers={str(n): 0 for n in range(answered)})
            OrtAttempt.objects.filter(id=attempt.id).update(started=now - datetime.timedelta(minutes=minutes))

        mock(1, 10, 9)   # too fast
        mock(30, 4, 4)   # less than half answered
        mock(30, 10, 3)  # no better than guessing
        self.assertEqual(achievements.metrics(self.user.profile)['ort_mocks'], 0)
        mock(30, 10, 5)
        mock(40, 10, 6)  # the same day
        self.assertEqual(achievements.metrics(self.user.profile)['ort_mocks'], 1)
        self.assertIn('ort1', achievements.evaluate(self.user.profile))

    def test_attempts_are_private(self):
        attempt = self.start(kind='train', section='math')
        other = Client()
        other.force_login(create_user(username='other'))
        for name in ('ort_attempt', 'ort_result'):
            self.assertEqual(other.get(reverse(name, args=(attempt.id,))).status_code, 404)
        self.assertEqual(other.post(reverse('ort_save', args=(attempt.id,))).status_code, 404)
        self.assertEqual(Client().post(reverse('ort_save', args=(attempt.id,))).status_code, 403)

    def test_kyrgyz_questions_for_the_kyrgyz_choice(self):
        attempt = self.start(kind='train', section='grammar', lang='ky')
        self.assertEqual({q.language for q in ort.questions_of(attempt)}, {'ky'})

    def test_question_of_the_day_counts_once_and_keeps_the_streak(self):
        question = ort.question_of_day('ru')
        self.assertIsNone(question.passage_id)
        self.assertEqual(question, ort.question_of_day('ru'))
        wrong = (question.correct + 1) % 4
        self.client.post(reverse('ort_day'), {'lang': 'ru', 'question': question.id, 'answer': wrong})
        self.client.post(reverse('ort_day'), {'lang': 'ru', 'question': question.id, 'answer': question.correct})
        self.assertEqual(OrtDayAnswer.objects.get().chosen, wrong)
        self.assertFalse(DailyActivity.objects.exists())
        second = create_user(username='second')
        ort.answer_day(second.profile, question, question.correct)
        self.assertEqual(DailyActivity.objects.get().source, DailyActivity.QUESTION)

    def test_pages_for_guests_and_closed_section(self):
        self.assertContains(Client().get(reverse('ort_home')), 'Пробный тест')
        self.assertTrue(NavigationBar.objects.filter(key='ort', parent__key='learn').exists())
        MiscConfig.objects.create(key='ort_disabled', value='Пауза')
        cache.clear()
        self.assertContains(Client().get(reverse('ort_home')), 'Пауза', status_code=403)
