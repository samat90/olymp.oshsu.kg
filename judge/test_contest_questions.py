from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import ContestQuestion
from judge.models.tests.util import create_contest, create_contest_participation, create_contest_problem, \
    create_problem, create_user


class ContestQuestionsTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        now = timezone.now()
        self.jury = self.make_user('cq_jury')
        self.contest = create_contest(key='cqx', start_time=now - timezone.timedelta(hours=1),
                                      end_time=now + timezone.timedelta(hours=1), is_visible=True,
                                      authors=('cq_jury',))
        create_contest_problem(contest=self.contest, problem=create_problem(code='cqa', is_public=True))
        self.alice = self.make_user('cq_alice', join=True)
        self.bob = self.make_user('cq_bob', join=True)
        self.url = reverse('contest_questions', args=('cqx',))

    def make_user(self, name, join=False):
        user = create_user(username=name)
        user.set_password('pass-123-cq')
        user.save()
        if join:
            participation = create_contest_participation(contest=self.contest, user=user.profile)
            user.profile.current_contest = participation
            user.profile.save()
        return user

    def login(self, user):
        self.client.logout()
        self.client.login(username=user.username, password='pass-123-cq')

    def test_participant_asks_and_sees_only_own_private_question(self):
        self.login(self.alice)
        self.client.post(self.url, {'action': 'ask', 'text': 'Можно ли n = 0?', 'problem': 'cqa'})
        question = ContestQuestion.objects.get()
        self.assertEqual(question.author, self.alice.profile)
        self.assertEqual(question.problem.problem.code, 'cqa')
        self.assertContains(self.client.get(self.url), 'Можно ли n = 0?')
        self.login(self.bob)
        self.assertNotContains(self.client.get(self.url), 'Можно ли n = 0?')

    def test_public_answer_is_seen_by_everyone(self):
        question = ContestQuestion.objects.create(contest=self.contest, author=self.alice.profile, text='Q1')
        self.login(self.jury)
        self.assertContains(self.client.get(self.url), 'Q1')
        self.client.post(self.url, {'action': 'answer', 'question': question.id, 'answer': 'Да', 'public': '1'})
        question.refresh_from_db()
        self.assertEqual(question.answer, 'Да')
        self.assertTrue(question.is_public)
        self.assertEqual(question.answered_by, self.jury.profile)
        self.login(self.bob)
        page = self.client.get(self.url)
        self.assertContains(page, 'Q1')
        self.assertContains(page, 'Да')

    def test_participant_cannot_answer_or_announce(self):
        question = ContestQuestion.objects.create(contest=self.contest, author=self.alice.profile, text='Q1')
        self.login(self.bob)
        self.assertEqual(self.client.post(self.url, {'action': 'answer', 'question': question.id,
                                                     'answer': 'x'}).status_code, 403)
        self.assertEqual(self.client.post(self.url, {'action': 'announce', 'text': 'x'}).status_code, 403)
        question.refresh_from_db()
        self.assertEqual(question.answer, '')

    def test_announcement_reaches_everyone(self):
        self.login(self.jury)
        self.client.post(self.url, {'action': 'announce', 'text': 'Ограничение в задаче A исправлено'})
        self.login(self.bob)
        self.assertContains(self.client.get(self.url), 'Ограничение в задаче A исправлено')

    def test_no_questions_after_the_end(self):
        self.contest.end_time = timezone.now() - timezone.timedelta(minutes=1)
        self.contest.save()
        self.login(self.alice)
        self.client.post(self.url, {'action': 'ask', 'text': 'Поздно?'})
        self.assertFalse(ContestQuestion.objects.exists())

    def test_open_questions_are_limited(self):
        self.login(self.alice)
        for i in range(7):
            self.client.post(self.url, {'action': 'ask', 'text': 'q%d' % i})
        self.assertEqual(ContestQuestion.objects.count(), 5)

    def test_jury_tab_counts_open_questions(self):
        ContestQuestion.objects.create(contest=self.contest, author=self.alice.profile, text='Q1')
        ContestQuestion.objects.create(contest=self.contest, author=self.bob.profile, text='Q2')
        self.assertEqual(self.contest.question_badge(self.jury.profile, True), 2)
        self.login(self.jury)
        page = self.client.get(reverse('contest_view', args=('cqx',))).content.decode()
        # The tab name is translated, so only the number is checked.
        self.assertRegex(page, r'fa-question-circle"></i> [^<]*\(2\)')
