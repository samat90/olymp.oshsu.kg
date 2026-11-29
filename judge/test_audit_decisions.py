"""Decisions taken after the project review: real addresses, guests, certificates, first attempts, copying
quizzes during a game and publishing problems after a contest."""
import datetime

from django.core.cache import cache
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.middleware import RealIPMiddleware
from judge.models import Contest, ContestProblem, Course, CourseEnrollment, Deck, DeckResult, GameSession, \
    GroupMember, Homework, HomeworkItem, Language, OrtAttempt, Problem, ProblemGroup, Quiz, QuizOption, \
    QuizQuestion, StudyGroup
from judge.models.tests.util import create_user
from judge.utils import classroom, course_logic
from judge.utils.cards import add_cards
from judge.utils.client_ip import real_ip
from judge.utils.contest_publication import publish_finished_contest_problems
from judge.views import quiz as quiz_views

PROXY = '10.10.8.178'


class RealAddressTests(SimpleTestCase):
    def ip(self, remote='127.0.0.1', real=None, forwarded=None):
        meta = {'REMOTE_ADDR': remote}
        if real is not None:
            meta['HTTP_X_REAL_IP'] = real
        if forwarded is not None:
            meta['HTTP_X_FORWARDED_FOR'] = forwarded
        return real_ip(meta)

    def test_visitor_behind_the_university_proxy(self):
        self.assertEqual(self.ip(real=PROXY, forwarded='212.42.1.5, %s' % PROXY), '212.42.1.5')

    def test_header_written_by_the_visitor_is_not_believed(self):
        self.assertEqual(self.ip(real=PROXY, forwarded='1.1.1.1, 212.42.1.5, %s' % PROXY), '212.42.1.5')
        # Somebody connecting directly (inside the university network) cannot pretend to be someone else.
        self.assertEqual(self.ip(real='10.10.3.7', forwarded='1.1.1.1, 10.10.3.7'), '10.10.3.7')
        self.assertEqual(self.ip(remote='198.51.100.9', real='1.1.1.1', forwarded='2.2.2.2'), '198.51.100.9')

    def test_nginx_already_gave_the_visitor(self):
        self.assertEqual(self.ip(real='212.42.1.5', forwarded='212.42.1.5, 212.42.1.5'), '212.42.1.5')

    def test_proxy_that_sends_nothing_useful(self):
        for forwarded in (None, '', PROXY, 'garbage, %s' % PROXY):
            self.assertEqual(self.ip(real=PROXY, forwarded=forwarded), PROXY, forwarded)

    def test_middleware_sets_what_the_site_reads(self):
        request = RequestFactory().get('/', REMOTE_ADDR='127.0.0.1', HTTP_X_REAL_IP=PROXY,
                                       HTTP_X_FORWARDED_FOR='212.42.1.5, ' + PROXY)
        RealIPMiddleware(lambda r: None)(request)
        self.assertEqual((request.META['REMOTE_ADDR'], request.META['HTTP_X_REAL_IP']),
                         ('212.42.1.5', '212.42.1.5'))


@override_settings(LANGUAGE_CODE='ru')
class DecisionTests(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.teacher = create_user(username='teach')
        self.teacher.profile.is_teacher = True
        self.teacher.profile.save()
        self.student = create_user(username='stud')

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

    def quiz(self, author, key='dq000001'):
        quiz = Quiz.objects.create(author=author.profile, title='В', key=key)
        question = QuizQuestion.objects.create(quiz=quiz, type=QuizQuestion.SINGLE, text='2+2?')
        QuizOption.objects.create(question=question, text='4', is_correct=True)
        QuizOption.objects.create(question=question, text='5')
        return quiz

    # ---- certificate

    def certificate(self, **user_fields):
        for name, value in user_fields.items():
            setattr(self.student, name, value)
        self.student.save()
        course = Course.objects.create(author=self.teacher.profile, key='cert0001', title='Курс',
                                       status=Course.PUBLISHED)
        enrollment = CourseEnrollment.objects.create(course=course, profile=self.student.profile,
                                                     completed_at=timezone.now())
        course_logic.issue_certificate(enrollment)
        return enrollment

    def rename(self, enrollment, surname):
        return self.client_of(self.student).post(
            reverse('course_certificate_name', args=(enrollment.certificate_code,)),
            {'surname': surname, 'name': 'Айбек', 'patronymic': ''})

    def test_name_is_fixed_when_the_certificate_is_issued(self):
        enrollment = self.certificate(last_name='Токтосунов', first_name='Айбек')
        self.rename(enrollment, 'Другой')
        self.student.refresh_from_db()
        self.student.last_name = 'Чужой'
        self.student.save()
        page = self.client_of(self.student).get(
            reverse('course_certificate', args=(enrollment.certificate_code,)) + '?edit=1')
        self.assertContains(page, 'Токтосунов Айбек')
        self.assertNotContains(page, 'name="surname"')
        self.assertNotContains(page, 'Чужой Айбек')

    def test_name_can_be_given_once_when_it_was_empty(self):
        enrollment = self.certificate()
        self.rename(enrollment, 'Асанов')
        self.rename(enrollment, 'Другой')
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.certificate_name, 'Асанов Айбек')

    # ---- guests and solo games

    def test_guest_solo_games_are_limited(self):
        quiz = self.quiz(self.teacher)
        client = Client()
        old = quiz_views.SOLO_PER_GUEST
        quiz_views.SOLO_PER_GUEST = 2
        self.addCleanup(setattr, quiz_views, 'SOLO_PER_GUEST', old)
        codes = [client.post(reverse('quiz_solo', args=(quiz.key,)), {'nickname': 'Гость%d' % n}).status_code
                 for n in range(3)]
        self.assertEqual(codes, [302, 302, 429])
        self.assertEqual(GameSession.objects.count(), 2)

    def test_guest_compiler_offers_no_interactive_console(self):
        page = Client().get(reverse('workspace'))
        self.assertContains(page, 'value="terminal" disabled')
        self.assertNotContains(self.client_of(self.student).get(reverse('workspace')), 'value="terminal" disabled')

    # ---- copying a quiz while it is being played

    def test_no_copy_while_a_game_is_on(self):
        quiz = self.quiz(self.teacher)
        game = GameSession.objects.create(quiz=quiz, host=self.teacher.profile, pin='222222', status='question')
        client = self.client_of(self.student)
        copy = reverse('quiz_copy', args=(quiz.key,))
        self.assertContains(client.post(copy), 'идёт игра', status_code=400)
        deck = Deck.objects.create(author=self.student.profile, title='x', key='dqdeck01')
        client.post(reverse('deck_edit', args=(deck.key,)), {'title': 'x', 'quiz': quiz.key})
        self.assertEqual((Quiz.objects.count(), deck.cards.count()), (1, 0))
        self.assertEqual(self.client_of(self.teacher).post(copy).status_code, 302)  # the author may
        GameSession.objects.filter(id=game.id).update(status=GameSession.FINISHED)
        self.assertEqual(client.post(copy).status_code, 302)

    def test_solo_and_forgotten_games_do_not_block_copying(self):
        quiz = self.quiz(self.teacher)
        GameSession.objects.create(quiz=quiz, pin='333333', mode=GameSession.SOLO, status='question')
        old = GameSession.objects.create(quiz=quiz, pin='444444', status='lobby')
        GameSession.objects.filter(id=old.id).update(created=timezone.now() - datetime.timedelta(hours=5))
        self.assertEqual(self.client_of(self.student).post(reverse('quiz_copy', args=(quiz.key,))).status_code, 302)

    # ---- the first attempt only

    def homework(self, **form):
        group = StudyGroup.objects.create(teacher=self.teacher.profile, title='9 Б', code='ABC234')
        GroupMember.objects.create(group=group, profile=self.student.profile)
        deck = Deck.objects.create(author=self.teacher.profile, title='Слова', key='first001')
        add_cards(deck, [('a', 'b'), ('c', 'd')])
        self.client_of(self.teacher).post(reverse('class_homework_new', args=(group.id,)),
                                          dict({'title': 'КР', 'decks': 'first001', 'ort': ['math']}, **form))
        return Homework.objects.get(), deck

    def attempts(self, deck):
        for score in (1, 2):
            DeckResult.objects.create(profile=self.student.profile, deck=deck, score=score, total=2)
            OrtAttempt.objects.create(profile=self.student.profile, kind='train',
                                      finished=timezone.now() + datetime.timedelta(seconds=score),
                                      by_section={'math': [score * 5, 10]})

    def grade(self, homework):
        pid = self.student.profile.id
        return classroom.homework_cells(homework, [pid])[pid].grade

    def test_control_work_counts_the_first_attempt(self):
        homework, deck = self.homework(first_only='1')
        self.assertTrue(all(item.first_only for item in homework.items.all()))
        self.attempts(deck)
        self.assertEqual(self.grade(homework), 50)

    def test_ordinary_homework_counts_the_best_attempt(self):
        homework, deck = self.homework()
        self.attempts(deck)
        self.assertEqual(self.grade(homework), 100)

    def test_cards_added_later_do_not_undo_a_finished_test(self):
        homework, deck = self.homework()
        self.assertEqual(homework.items.get(kind=HomeworkItem.DECK).min_questions, 2)
        self.attempts(deck)
        add_cards(deck, [('e', 'f'), ('g', 'h')])
        self.assertEqual(self.grade(homework), 100)

    # ---- publishing problems after a contest

    def finished_contest(self, **organizer):
        now = timezone.now()
        contest = Contest.objects.create(key='after', name='After', is_visible=True,
                                         start_time=now - datetime.timedelta(hours=3), end_time=now)
        if organizer:
            contest.authors.add(create_user(**organizer).profile)
        group = ProblemGroup.objects.create(name='after', full_name='After')
        problem = Problem.objects.create(code='after1', name='after1', group=group, description='x', time_limit=1,
                                         memory_limit=65536, points=100, is_listed=False)
        ContestProblem.objects.create(contest=contest, problem=problem, points=100, order=0)
        return contest, problem

    def test_organizer_without_the_right_cannot_open_somebody_elses_problem(self):
        contest, problem = self.finished_contest(username='helper')
        self.assertEqual(publish_finished_contest_problems()['refused'], 1)
        problem.refresh_from_db()
        self.assertFalse(problem.is_public)
        contest.refresh_from_db()
        self.assertIsNone(contest.problems_published_at)
        problem.authors.add(contest.authors.get())
        self.assertEqual(publish_finished_contest_problems()['problems'], 1)

    def test_organizer_with_the_right_opens_problems(self):
        _contest, problem = self.finished_contest(username='boss', user_permissions=('change_public_visibility',))
        self.assertEqual(publish_finished_contest_problems()['problems'], 1)
        problem.refresh_from_db()
        self.assertTrue(problem.is_public)
