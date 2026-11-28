"""Flashcards: spaced repetition, self-tests, editor and access rules."""
import datetime
from io import StringIO

from django.core import signing
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Card, CardState, Deck, DeckResult, MiscConfig, NavigationBar, Quiz, QuizOption, \
    QuizQuestion
from judge.models.tests.util import create_user
from judge.utils import achievements, cards as logic
from judge.views.cards import TEST_SALT

WORDS = [('apple', 'яблоко'), ('book', 'книга'), ('water', 'вода; водичка'), ('house', 'дом'), ('sun', 'солнце')]


@override_settings(LANGUAGE_CODE='ru')
class CardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = create_user(username='author')
        self.student = create_user(username='stud')
        self.deck = Deck.objects.create(author=self.author.profile, title='Слова', key='deck0001')
        logic.add_cards(self.deck, WORDS)

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

    def url(self, name, *args):
        return reverse(name, args=(self.deck.key,) + args)

    def test_parse_lines(self):
        cards, bad = logic.parse_lines('a - b\n\nc\td\nx — y = z\nбез разделителя\nсанкт-петербург = город')
        self.assertEqual(cards, [('a', 'b'), ('c', 'd'), ('x', 'y = z'), ('санкт-петербург', 'город')])
        self.assertEqual(bad, ['без разделителя'])

    def test_boxes_move_up_and_reset(self):
        card = self.deck.cards.first()
        now = timezone.now()
        for box, days in ((1, 1), (2, 3), (3, 7), (4, 16), (5, 35), (5, 35)):
            state = logic.review(self.student.profile, card, True, now=now)
            self.assertEqual((state.box, state.due), (box, now + datetime.timedelta(days=days)))
        state = logic.review(self.student.profile, card, False, now=now)
        self.assertEqual((state.box, state.due), (0, now + datetime.timedelta(minutes=10)))
        self.assertEqual((state.reviews, state.correct), (7, 6))

    def test_session_takes_due_cards_first_and_skips_scheduled(self):
        first, second = self.deck.cards.all()[:2]
        logic.review(self.student.profile, first, True)
        logic.review(self.student.profile, second, False, now=timezone.now() - datetime.timedelta(hours=1))
        batch = logic.session(self.student.profile, self.deck)
        self.assertEqual(batch[0], second)
        self.assertNotIn(first, batch)
        self.assertEqual(len(batch), 4)

    def test_choice_test_has_the_right_answer_among_options(self):
        for question in logic.build_test(self.deck):
            card = Card.objects.get(id=question['card'])
            self.assertIn(card.back, question['options'])
            self.assertEqual(len(set(question['options'])), len(question['options']))

    def test_typed_answers_accept_variants(self):
        water = self.deck.cards.get(front='water')
        questions = [{'card': water.id, 'options': None}]
        for answer in ('Вода', ' водичка. ', 'вода; водичка'):
            self.assertEqual(logic.grade_test(self.deck, questions, {'0': answer})[0], 1, answer)
        self.assertEqual(logic.grade_test(self.deck, questions, {'0': 'чай'})[0], 0)
        self.assertEqual(logic.grade_test(self.deck, questions, {})[0], 0)

    def test_test_flow_is_graded_on_the_server_and_counted_once(self):
        client = self.client_of(self.student)
        response = client.get(self.url('deck_test') + '?mode=type')
        self.assertEqual(response.status_code, 200)
        questions = logic.build_test(self.deck, typed=True)
        token = signing.dumps({'deck': self.deck.id, 'user': self.student.profile.id, 'questions': questions,
                               'nonce': 'n1'}, salt=TEST_SALT, compress=True)
        backs = {c.id: c.back for c in self.deck.cards.all()}
        post = {'q%d' % n: backs[q['card']] for n, q in enumerate(questions)}
        post['token'] = token
        first = client.post(self.url('deck_test'), post)
        second = client.post(self.url('deck_test'), post)
        self.assertEqual(first.url, second.url)
        result = DeckResult.objects.get()
        self.assertEqual((result.score, result.total, result.percent), (5, 5, 100))
        self.assertContains(client.get(first.url), '5 / 5')

    def test_token_of_another_user_is_refused(self):
        token = signing.dumps({'deck': self.deck.id, 'user': self.author.profile.id, 'questions': [], 'nonce': 'n2'},
                              salt=TEST_SALT)
        self.client_of(self.student).post(self.url('deck_test'), {'token': token})
        self.client_of(self.student).post(self.url('deck_test'), {'token': 'broken'})
        self.assertFalse(DeckResult.objects.exists())

    def test_review_saves_progress_for_signed_in_users_only(self):
        card = self.deck.cards.first()
        data = '{"card": %d, "known": true}' % card.id
        self.assertEqual(Client().post(self.url('deck_review'), data, content_type='application/json').status_code,
                         403)
        response = self.client_of(self.student).post(self.url('deck_review'), data, content_type='application/json')
        self.assertEqual(response.json(), {'ok': True, 'box': 1})
        self.assertEqual(CardState.objects.count(), 1)
        other = Deck.objects.create(author=self.author.profile, title='Другой', key='deck0002')
        logic.add_cards(other, [('q', 'a')])
        foreign = '{"card": %d, "known": true}' % other.cards.get().id
        response = self.client_of(self.student).post(self.url('deck_review'), foreign, content_type='application/json')
        self.assertEqual(response.status_code, 404)

    def test_pages_open_for_guests_and_script_data_is_escaped(self):
        logic.add_cards(self.deck, [('</script><script>alert(1)</script>', 'x')])
        for name in ('deck_catalog', 'deck_detail', 'deck_learn'):
            response = Client().get(reverse(name) if name == 'deck_catalog' else self.url(name))
            self.assertEqual(response.status_code, 200, name)
            self.assertNotContains(response, '<script>alert(1)')

    def test_only_author_edits(self):
        self.assertEqual(self.client_of(self.student).get(self.url('deck_edit')).status_code, 404)
        self.assertEqual(self.client_of(self.student).post(self.url('deck_delete')).status_code, 404)
        client = self.client_of(self.author)
        card, gone = self.deck.cards.all()[:2]
        client.post(self.url('deck_edit'), {
            'title': 'Новые слова', 'language': 'ru', 'access': 'link', 'front_%d' % card.id: 'pear',
            'back_%d' % card.id: 'груша', 'delete_%d' % gone.id: 'on', 'bulk': 'cat - кошка\nплохая строка'})
        self.deck.refresh_from_db()
        self.assertEqual((self.deck.title, self.deck.access, self.deck.cards_count), ('Новые слова', 'link', 5))
        self.assertTrue(self.deck.cards.filter(front='pear', back='груша').exists())
        self.assertNotContains(Client().get(reverse('deck_catalog')), 'Новые слова')

    def test_new_deck_and_deletion_is_soft(self):
        client = self.client_of(self.student)
        response = client.post(reverse('deck_new'), {'title': 'Мой набор', 'language': 'ky', 'access': 'public',
                                                     'bulk': 'а - б'})
        deck = Deck.objects.get(title='Мой набор')
        self.assertEqual((response.url, deck.cards_count, deck.language), ('/cards/%s/' % deck.key, 1, 'ky'))
        client.post(reverse('deck_delete', args=(deck.key,)))
        self.assertTrue(Deck.objects.filter(id=deck.id, is_deleted=True).exists())
        self.assertEqual(client.get(reverse('deck_detail', args=(deck.key,))).status_code, 404)

    def test_import_from_quiz(self):
        quiz = Quiz.objects.create(author=self.author.profile, title='В', key='quizc001')
        question = QuizQuestion.objects.create(quiz=quiz, type=QuizQuestion.SINGLE, text='2+2?')
        QuizOption.objects.create(question=question, text='4', is_correct=True)
        QuizOption.objects.create(question=question, text='5')
        QuizQuestion.objects.create(quiz=quiz, type=QuizQuestion.POLL, text='Опрос', order=1)
        self.client_of(self.author).post(self.url('deck_edit'), {
            'title': 'Слова', 'quiz': 'https://olymp.oshsu.kg/quiz/quizc001/'})
        self.assertTrue(self.deck.cards.filter(front='2+2?', back='4').exists())
        self.assertEqual(self.deck.cards.count(), 6)

    def test_answers_of_a_closed_quiz_cannot_be_imported(self):
        secret = Quiz.objects.create(author=self.student.profile, title='Контрольная', key='quizc002',
                                     access=Quiz.LINK)
        hidden = Quiz.objects.create(author=self.student.profile, title='Скрытая', key='quizc003', is_hidden=True)
        for quiz in (secret, hidden):
            question = QuizQuestion.objects.create(quiz=quiz, type=QuizQuestion.TEXT, text='Секрет?')
            QuizOption.objects.create(question=question, text='ответ', is_correct=True)
            self.client_of(self.author).post(self.url('deck_edit'), {'title': 'Слова', 'quiz': quiz.key})
        self.assertFalse(self.deck.cards.filter(front='Секрет?').exists())
        own = Deck.objects.create(author=self.student.profile, title='Мой', key='deck0003')
        self.client_of(self.student).post(reverse('deck_edit', args=(own.key,)), {'title': 'Мой', 'quiz': secret.key})
        self.assertEqual(own.cards.count(), 1)

    def test_own_cards_give_no_achievement_progress(self):
        card = self.deck.cards.first()
        logic.review(self.author.profile, card, True)
        logic.review(self.student.profile, card, True)
        self.assertEqual(achievements.metrics(self.author.profile)['cards'], 0)
        self.assertEqual(achievements.metrics(self.student.profile)['cards'], 1)

    def test_section_can_be_closed(self):
        MiscConfig.objects.create(key='cards_disabled', value='Пауза')
        cache.clear()
        self.assertContains(Client().get(reverse('deck_catalog')), 'Пауза', status_code=403)

    def test_ready_made_decks_are_added_once(self):
        create_user(username='samat1')
        call_command('load_decks', stdout=StringIO())
        count = Deck.objects.count()
        self.assertGreater(count, 3)
        call_command('load_decks', stdout=StringIO())
        self.assertEqual(Deck.objects.count(), count)

    def test_menu_entry(self):
        self.assertTrue(NavigationBar.objects.filter(key='cards', parent__key='learn').exists())
