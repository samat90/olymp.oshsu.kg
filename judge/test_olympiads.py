import io
import os
import re
from datetime import datetime, timedelta, timezone as dt_timezone

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import Contest, ContestProblem, ContestTag, Problem, Profile
from judge.models.tests.util import create_problem, create_user
from judge.utils import olympiads


def osh(*args):
    return datetime(*args, tzinfo=olympiads.OSH)


class ScheduleTest(TestCase):
    def test_dates_skip_an_olympiad_that_has_ended(self):
        self.assertEqual(olympiads.monthly_dates(osh(2026, 12, 12, 10, 0), 2), [(2026, 12), (2027, 1)])
        # During the olympiad it is still the nearest one, after 21:00 the next month is.
        self.assertEqual(olympiads.monthly_dates(osh(2026, 12, 14, 20, 0), 1), [(2026, 12)])
        self.assertEqual(olympiads.monthly_dates(osh(2026, 12, 14, 21, 0), 1), [(2027, 1)])
        self.assertEqual(olympiads.monthly_dates(osh(2027, 12, 20), 2), [(2028, 1), (2028, 2)])

    def test_start_is_18_00_in_osh(self):
        start = olympiads.monthly_start(2027, 1)
        self.assertEqual(start.astimezone(dt_timezone.utc), datetime(2027, 1, 14, 12, 0, tzinfo=dt_timezone.utc))
        self.assertEqual(olympiads.date_label(start), '14 января, 18:00')
        self.assertEqual(olympiads.monthly_name(2027, 1), 'Открытая олимпиада ОшГУ, январь 2027')


class CreateOlympiadsTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        # The data migration made blanks on the test database too; these tests start from nothing.
        Contest.objects.all().delete()
        admin = create_user(username='ol_admin')
        admin.is_superuser = True
        admin.save()

    def test_monthly_blanks_are_hidden_and_made_once(self):
        now = osh(2026, 12, 20)
        created = olympiads.ensure_monthly(Contest, ContestTag, Profile, now, 3)
        self.assertEqual([c.key for c in created], ['monthly202701', 'monthly202702', 'monthly202703'])
        contest = Contest.objects.get(key='monthly202701')
        self.assertFalse(contest.is_visible)
        self.assertEqual(contest.format_name, 'ioi')
        self.assertEqual(contest.end_time - contest.start_time, timedelta(hours=3))
        self.assertEqual(list(contest.tags.values_list('name', flat=True)), ['monthly'])
        self.assertEqual(list(contest.authors.values_list('user__username', flat=True)), ['ol_admin'])
        self.assertEqual(olympiads.ensure_monthly(Contest, ContestTag, Profile, now, 3), [])

    def test_deploy_keeps_half_a_year_of_olympiads(self):
        """deploy.sh adds the blanks of the coming olympiads, so a set prepared months ahead has its olympiad."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        deploy = open(os.path.join(root, 'scripts', 'deploy.sh'), encoding='utf-8').read()
        found = re.search(r'manage\.py create_monthly_contests --months (\d+)', deploy)
        self.assertIsNotNone(found)
        self.assertGreaterEqual(int(found.group(1)), 7)

    def test_create_monthly_contests_command(self):
        out = io.StringIO()
        call_command('create_monthly_contests', '--months', '7', stdout=out)
        self.assertEqual(Contest.objects.filter(tags__name='monthly').count(), 7)
        self.assertIn('new olympiads: 7', out.getvalue())
        out = io.StringIO()
        call_command('create_monthly_contests', '--months', '7', stdout=out)
        self.assertIn('new olympiads: 0', out.getvalue())

    def test_training_sets_from_the_archive(self):
        for i in range(60):
            create_problem(code='olp%02d' % i, is_public=True, difficulty=i + 1)
        create_problem(code='olhidden', is_public=False, difficulty=5)
        created = olympiads.ensure_training(Contest, ContestTag, ContestProblem, Problem, Profile, timezone.now())
        self.assertEqual(len(created), 8)
        used = list(ContestProblem.objects.values_list('problem__code', flat=True))
        self.assertEqual(len(used), 40)
        self.assertEqual(len(set(used)), 40)
        self.assertNotIn('olhidden', used)
        novice = Contest.objects.get(key='trainnovice1')
        self.assertTrue(novice.is_visible)
        self.assertEqual(novice.time_limit, timedelta(minutes=120))
        difficulties = [cp.problem.difficulty for cp in novice.contest_problems.order_by('order')]
        self.assertEqual(difficulties, sorted(difficulties))
        self.assertLessEqual(max(difficulties), 15)
        advanced = Contest.objects.get(key='trainadvanced2')
        self.assertGreaterEqual(min(advanced.contest_problems.values_list('problem__difficulty', flat=True)), 45)
        self.assertEqual(olympiads.ensure_training(Contest, ContestTag, ContestProblem, Problem, Profile,
                                                   timezone.now()), [])

    def test_too_few_problems_make_no_training(self):
        create_problem(code='olone', is_public=True, difficulty=10)
        self.assertEqual(olympiads.ensure_training(Contest, ContestTag, ContestProblem, Problem, Profile,
                                                   timezone.now()), [])


class OlympiadsPageTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        Contest.objects.all().delete()
        for i in range(40):
            create_problem(code='olq%02d' % i, is_public=True, difficulty=i + 1)
        olympiads.ensure_training(Contest, ContestTag, ContestProblem, Problem, Profile, timezone.now())
        olympiads.ensure_monthly(Contest, ContestTag, Profile, timezone.now())

    def test_page_shows_next_olympiad_and_trainings(self):
        page = self.client.get(reverse('olympiads'))
        self.assertEqual(page.status_code, 200)
        year, month = olympiads.monthly_dates(timezone.now(), 1)[0]
        self.assertContains(page, olympiads.monthly_name(year, month))
        self.assertContains(page, reverse('contest_view', args=('trainnovice1',)))
        # A blank without problems is hidden: no link to it yet.
        self.assertNotContains(page, reverse('contest_view', args=(olympiads.monthly_key(year, month),)))

    def test_trainings_go_from_the_easiest_level(self):
        page = self.client.get(reverse('olympiads'))
        keys = [item['contest'].key for item in page.context['trainings']]
        self.assertEqual(keys, ['trainnovice1', 'trainnovice2', 'trainbeginner1', 'trainbeginner2',
                                'trainmiddle1', 'trainmiddle2', 'trainadvanced1', 'trainadvanced2'])
        self.assertEqual(olympiads.training_order('trainmiddle10')[:2], (2, 10))
        self.assertEqual(olympiads.training_order('other')[0], len(olympiads.TRAINING_LEVELS))

    def test_visible_monthly_olympiad_is_linked(self):
        year, month = olympiads.monthly_dates(timezone.now(), 1)[0]
        key = olympiads.monthly_key(year, month)
        Contest.objects.filter(key=key).update(is_visible=True)
        self.assertContains(self.client.get(reverse('olympiads')), reverse('contest_view', args=(key,)))

    def test_home_does_not_show_trainings_as_running(self):
        page = self.client.get(reverse('home'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, reverse('olympiads'))
        self.assertNotIn('trainnovice1', [c.key for c in page.context['current_contests']])

    def test_contest_list_keeps_trainings_apart(self):
        page = self.client.get(reverse('contest_list'))
        self.assertEqual(page.status_code, 200)
        self.assertIn('trainnovice1', [c.key for c in page.context['training_contests']])
        self.assertNotIn('trainnovice1', [c.key for c in page.context['current_contests']])
        html = page.content.decode()
        self.assertIn('id="training-contests"', html)
        # No countdown to an end years away, and no five-year date range.
        training = html[html.index('id="training-contests"'):]
        training = training[:training.index('</table>')]
        self.assertNotIn('time-left"', training.replace('time-left training-time"', ''))
        self.assertNotIn('Ends in', training)

    def test_tags_show_a_word_not_the_slug(self):
        tag = ContestTag.objects.get(name=olympiads.TRAINING_TAG)
        with self.settings(LANGUAGE_CODE='ru'):
            from django.utils import translation
            with translation.override('ru'):
                self.assertEqual(tag.label, 'тренировка')
                self.assertEqual(ContestTag.objects.get(name=olympiads.MONTHLY_TAG).label, 'ежемесячное')
        self.assertEqual(ContestTag(name='other-tag', color='#000').label, 'other-tag')
        with self.settings(LANGUAGE_CODE='ru'):
            html = self.client.get(reverse('contest_list'), HTTP_ACCEPT_LANGUAGE='ru').content.decode()
        self.assertIn('>тренировка<', html)
        self.assertNotIn('>training<', html)


class ContestWordingTest(TestCase):
    """Olympiads are called contests on the site; the names of the olympiads themselves stay."""
    fixtures = ['language_small.json']

    def setUp(self):
        Contest.objects.all().delete()
        for i in range(40):
            create_problem(code='olw%02d' % i, is_public=True, difficulty=i + 1)
        olympiads.ensure_training(Contest, ContestTag, ContestProblem, Problem, Profile, timezone.now())
        olympiads.ensure_monthly(Contest, ContestTag, Profile, timezone.now())

    def page(self, name, language):
        with self.settings(LANGUAGE_CODE=language):
            response = self.client.get(reverse(name), HTTP_ACCEPT_LANGUAGE=language)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_contests_page_in_three_languages(self):
        for language, title, everything in (('ru', 'Соревнования', 'Все соревнования'),
                                            ('ky', 'Мелдештер', 'Бардык мелдештер'),
                                            ('en', 'Contests', 'All contests')):
            html = self.page('olympiads', language)
            self.assertIn('>%s</h1>' % title, html)
            self.assertIn(everything, html)
            # Only the name of the monthly olympiad keeps the word.
            rest = re.sub(r'Открытая олимпиада ОшГУ[^<"]*', '', html)
            self.assertNotRegex(rest, r'(?i)олимпиад|olympiad(?!s/|s\.css|s\.js|s/olympiads)')

    def test_menu_and_home(self):
        for language, word in (('ru', 'Соревнования'), ('ky', 'Мелдештер'), ('en', 'Contests')):
            html = self.page('home', language)
            self.assertIn(word, html)
            self.assertNotIn('>Олимпиады<', html)

    def test_new_trainings_say_training(self):
        contest = Contest.objects.get(key='trainnovice1')
        self.assertTrue(contest.summary.startswith('Тренировка, уровень «Новичок»'))
        self.assertNotIn('олимпиад', contest.description)
        self.assertEqual(ContestTag.objects.get(name=olympiads.TRAINING_TAG).description,
                         'Тренировка: открыта всегда.')

    def test_migration_rewords_open_contests_only(self):
        import importlib
        from django.apps import apps
        from django.db import connection
        migration = importlib.import_module('judge.migrations.0238_contest_wording')
        now = timezone.now()
        old = Contest.objects.create(
            key='oldtrain', name='Тренировка: Новичок, вариант 9', start_time=now - timedelta(days=1),
            end_time=now + timedelta(days=30), description=migration.OLD_TRAINING + '\n',
            summary='Тренировочная олимпиада, уровень «Новичок». Открыта всегда.')
        past = Contest.objects.create(
            key='pasttrain', name='Тренировка', start_time=now - timedelta(days=3),
            end_time=now - timedelta(days=2), description=migration.OLD_TRAINING,
            summary='Тренировочная олимпиада, уровень «Новичок». Открыта всегда.')
        monthly = Contest.objects.create(
            key='monthly209912', name='Открытая олимпиада ОшГУ, декабрь 2099', start_time=now + timedelta(days=1),
            end_time=now + timedelta(days=1, hours=3),
            description='Открытая олимпиада ОшГУ по программированию.\n\n- После окончания результаты открыты всем, '
                        'олимпиаду можно пройти виртуально.\n')
        ContestTag.objects.filter(name=olympiads.TRAINING_TAG).update(
            description='Тренировочная олимпиада: открыта всегда.')
        migration.forward(apps, connection.schema_editor())
        old.refresh_from_db()
        past.refresh_from_db()
        monthly.refresh_from_db()
        self.assertEqual(old.description, migration.NEW_TRAINING)
        self.assertEqual(old.summary, 'Тренировка, уровень «Новичок». Открыта всегда.')
        self.assertEqual(past.description, migration.OLD_TRAINING)
        self.assertTrue(monthly.description.startswith('Открытая олимпиада ОшГУ'))
        self.assertIn('соревнование можно пройти виртуально', monthly.description)
        self.assertEqual(monthly.name, 'Открытая олимпиада ОшГУ, декабрь 2099')
        self.assertEqual(ContestTag.objects.get(name=olympiads.TRAINING_TAG).description, 'Тренировка: открыта всегда.')
