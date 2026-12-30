"""Daily problem, streaks and achievements."""
import datetime
from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from judge.models import Course, CourseEnrollment, DailyActivity, DailyProblem, GameSession as QuizGame, Language, \
    MiscConfig, NavigationBar, Quiz, QuizPlayer, StudyStats, Submission, UserAchievement
from judge.models.tests.util import create_problem, create_user
from judge.utils import achievements, daily, study

DAY = datetime.date(2026, 11, 29)


def make_problem(code, **kwargs):
    kwargs.setdefault('is_public', True)
    kwargs.setdefault('difficulty', 10)
    return create_problem(code=code, **kwargs)


def submit(user, problem, result='AC', points=1.0, total=1.0, when=None):
    submission = Submission.objects.create(user=user.profile, problem=problem, language=Language.get_python3(),
                                           status='D', result=result, case_points=points, case_total=total,
                                           points=points)
    if when is not None:
        Submission.objects.filter(id=submission.id).update(date=when)
        submission.refresh_from_db()
    return submission


@override_settings(LANGUAGE_CODE='ru')
class DailyTests(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.user = create_user(username='stud')
        self.problems = [make_problem('daily%d' % n) for n in range(5)]

    def test_same_date_gives_same_problem(self):
        self.assertEqual(daily.pick(DAY), daily.pick(DAY))
        with patch.object(study, 'today', return_value=DAY):
            first = daily.get_daily()
            self.assertEqual(daily.get_daily().problem_id, first.problem_id)
        self.assertEqual(DailyProblem.objects.count(), 1)

    def test_no_repeat_while_unused_problems_remain(self):
        used = set()
        for offset in range(5):
            day = DAY + datetime.timedelta(days=offset)
            with patch.object(study, 'today', return_value=day):
                used.add(daily.get_daily().problem_id)
        self.assertEqual(len(used), 5)

    def test_hidden_and_hard_problems_are_not_picked(self):
        for problem in self.problems:
            problem.is_public = False
            problem.save()
        make_problem('hard', difficulty=95)
        good = make_problem('easy', difficulty=5)
        self.assertEqual(daily.pick(DAY), good.id)

    def test_manual_choice_wins(self):
        DailyProblem.objects.create(date=DAY, problem=self.problems[3])
        with patch.object(study, 'today', return_value=DAY):
            self.assertEqual(daily.get_daily().problem, self.problems[3])

    def test_automatic_choice_is_replaced_when_the_problem_is_hidden(self):
        with patch.object(study, 'today', return_value=DAY):
            problem = daily.get_daily().problem
            problem.is_public = False
            problem.save()
            self.assertNotEqual(daily.get_daily().problem_id, problem.id)

    def test_hidden_problem_name_never_leaks(self):
        secret = make_problem('secret', is_public=False, name='Secret olympiad task')
        today = study.today()
        DailyProblem.objects.create(date=today, problem=secret)
        DailyProblem.objects.create(date=today - datetime.timedelta(days=1), problem=secret)
        self.assertIsNone(daily.get_daily())
        client = Client()
        for user in (None, self.user):
            if user:
                client.force_login(user)
            for name in ('daily_problem', 'home'):
                self.assertNotContains(client.get(reverse(name)), 'Secret olympiad task')

    def test_streak_rules(self):
        days = [DAY - datetime.timedelta(days=n) for n in (1, 2, 3, 7, 8)]
        result = daily.streak_of(days, DAY)
        self.assertEqual((result.current, result.best, result.done_today), (3, 3, False))
        self.assertEqual(daily.streak_of(days + [DAY], DAY).current, 4)
        self.assertEqual(daily.streak_of(days, DAY + datetime.timedelta(days=1)).current, 0)
        self.assertEqual(daily.streak_of([], DAY), (0, 0, False, 0))

    def test_day_is_bishkek_time(self):
        late = datetime.datetime(2026, 11, 28, 19, 0, tzinfo=datetime.timezone.utc)  # 01:00 on the 29th
        self.assertEqual(study.local_date(late), DAY)

    def test_graded_full_solution_counts_once(self):
        today = study.today()
        DailyProblem.objects.create(date=today, problem=self.problems[0])
        self.assertFalse(daily.on_graded(submit(self.user, self.problems[0], 'WA', 0.0)))
        self.assertFalse(daily.on_graded(submit(self.user, self.problems[0], 'AC', 0.5)))
        self.assertTrue(daily.on_graded(submit(self.user, self.problems[0])))
        self.assertFalse(daily.on_graded(submit(self.user, self.problems[0])))
        self.assertEqual(DailyActivity.objects.filter(profile=self.user.profile).count(), 1)

    def test_another_problem_does_not_count(self):
        DailyProblem.objects.create(date=study.today(), problem=self.problems[0])
        self.assertFalse(daily.on_graded(submit(self.user, self.problems[1])))

    def test_sync_finds_missed_days_only_with_a_solution_of_that_day(self):
        today = study.today()
        yesterday = today - datetime.timedelta(days=1)
        DailyProblem.objects.create(date=yesterday, problem=self.problems[0])
        submit(self.user, self.problems[0])  # sent today, after the day of the problem
        self.assertFalse(daily.sync(self.user.profile))
        submit(self.user, self.problems[0], when=timezone.now() - datetime.timedelta(days=1))
        self.assertTrue(daily.sync(self.user.profile))
        self.assertEqual(DailyActivity.objects.get().date, yesterday)

    def test_page_and_home_card(self):
        client = Client()
        response = client.get(reverse('daily_problem'))
        self.assertContains(response, 'Задача дня')
        client.force_login(self.user)
        self.assertContains(client.get(reverse('daily_problem')), 'Текущая серия')
        self.assertContains(client.get(reverse('home')), 'hm-daily')

    def test_past_days_show_their_dates(self):
        yesterday = study.today() - datetime.timedelta(days=1)
        DailyProblem.objects.create(date=yesterday, problem=self.problems[0])
        page = Client().get(reverse('daily_problem')).content.decode()
        self.assertIn('<span class="st-list-date">%s</span>' % yesterday.strftime('%d.%m'), page)
        self.assertNotIn('<span class="st-list-date"></span>', page)

    def test_section_can_be_closed(self):
        MiscConfig.objects.create(key='daily_disabled', value='Закрыто на время олимпиады')
        cache.clear()
        response = Client().get(reverse('daily_problem'))
        self.assertContains(response, 'Закрыто на время олимпиады', status_code=403)
        self.assertNotContains(Client().get(reverse('home')), 'hm-daily')

    def test_menu_is_called_obuchenie(self):
        from judge.user_translations import gettext
        for language, label in (('ru', 'Обучение'), ('ky', 'Окутуу'), ('en', 'Learning')):
            with translation.override(language):
                self.assertEqual(gettext('Learning'), label)

    def test_menu_has_learning_drop_down(self):
        self.assertTrue(NavigationBar.objects.filter(key='daily', parent__key='learn').exists())


@override_settings(LANGUAGE_CODE='ru')
class AchievementTests(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.user = create_user(username='stud')

    def solve(self, count):
        for n in range(count):
            problem = make_problem('ach%d' % n, points=100, partial=True)
            submit(self.user, problem, points=100, total=100)
        self.user.profile.calculate_points()

    def test_levels(self):
        self.assertEqual(achievements.level_info(0)['level'], 1)
        self.assertEqual(achievements.level_info(99)['level'], 1)
        self.assertEqual(achievements.level_info(100)['level'], 2)
        self.assertEqual(achievements.level_info(300), {'level': 3, 'xp': 300, 'next': 600, 'left': 300,
                                                        'percent': 0})

    def test_granted_once_and_experience_does_not_grow_on_recount(self):
        self.solve(10)
        self.assertEqual(sorted(achievements.evaluate(self.user.profile)), ['solve1', 'solve10'])
        xp = StudyStats.objects.get(profile=self.user.profile).xp
        self.assertEqual(xp, 10 * 10 + 20 + 50)
        self.assertEqual(achievements.evaluate(self.user.profile), [])
        self.assertEqual(StudyStats.objects.get(profile=self.user.profile).xp, xp)
        self.assertEqual(UserAchievement.objects.count(), 2)

    def test_streak_achievement(self):
        for n in range(3):
            daily.record(self.user.profile, study.today() - datetime.timedelta(days=n))
        self.assertIn('streak3', achievements.evaluate(self.user.profile))

    def test_own_course_does_not_count(self):
        course = Course.objects.create(author=self.user.profile, key='own00001', title='Мой')
        CourseEnrollment.objects.create(course=course, profile=self.user.profile, completed_at=timezone.now())
        self.assertNotIn('course1', achievements.evaluate(self.user.profile))
        other = Course.objects.create(author=create_user(username='teacher').profile, key='oth00001', title='Чужой')
        CourseEnrollment.objects.create(course=other, profile=self.user.profile, completed_at=timezone.now())
        self.assertIn('course1', achievements.evaluate(self.user.profile))

    def test_quiz_win_needs_another_host_and_three_players(self):
        quiz = Quiz.objects.create(author=self.user.profile, title='В', key='qz000001')
        game = QuizGame.objects.create(quiz=quiz, host=self.user.profile, pin='111111', status='finished')
        QuizPlayer.objects.create(game=game, profile=self.user.profile, nickname='a', rank=1)
        for name in 'bc':
            QuizPlayer.objects.create(game=game, nickname=name)
        self.assertEqual(achievements.metrics(self.user.profile)['quiz_wins'], 0)
        game.host = create_user(username='host').profile
        game.save()
        self.assertEqual(achievements.metrics(self.user.profile)['quiz_wins'], 1)
        QuizPlayer.objects.filter(nickname='c').delete()
        self.assertEqual(achievements.metrics(self.user.profile)['quiz_wins'], 0)

    def test_popup_is_shown_until_reported_seen(self):
        self.solve(1)
        achievements.evaluate(self.user.profile)
        client = Client()
        client.force_login(self.user)
        self.assertContains(client.get(reverse('achievements')), 'st-toasts')
        self.assertEqual(client.post(reverse('achievements_seen')).status_code, 204)
        self.assertNotContains(client.get(reverse('achievements')), 'st-toasts')

    def test_page_needs_login(self):
        self.assertEqual(Client().get(reverse('achievements')).status_code, 302)

    def test_backfill_adds_silently_and_only_once(self):
        self.solve(1)
        call_command('study_backfill', '--once', '--silent', stdout=StringIO())
        item = UserAchievement.objects.get()
        self.assertTrue(item.seen)
        out = StringIO()
        call_command('study_backfill', '--once', stdout=out)
        self.assertIn('earlier', out.getvalue())
        call_command('study_backfill', stdout=StringIO())
        self.assertEqual(UserAchievement.objects.count(), 1)
