"""Achievements found by themselves (games by their models, the site's courses), copied work, «Проекты», contests,
quizzes, the page by sections and the recount of earlier work."""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Contest, ContestParticipation, CourseBlock, CourseEnrollment, CourseWork, HanoiProgress, \
    HostedBuild, HostedProject, HostedSubmission, Language, MiscConfig, PyLandProgress, PyLandProject, \
    SolutionCheck, StudyStats, UserAchievement
from judge.test_courses import add_block, add_lesson, make_course
from judge.test_study import make_problem, submit
from judge.models.tests.util import create_user
from judge.utils import achievements, game_catalog, hanoi, pyland


def keys_of(profile):
    return set(UserAchievement.objects.filter(profile=profile).values_list('key', flat=True))


@override_settings(LANGUAGE_CODE='ru')
class AchievementBase(TestCase):
    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        self.user = create_user(username='learner')
        self.profile = self.user.profile


class GameDiscoveryTests(AchievementBase):
    def test_games_come_from_their_models(self):
        self.assertEqual([game['key'] for game in game_catalog.GAMES], ['pyland', 'cosmos', 'hanoi'])
        self.assertEqual(achievements.SECTIONS[6:9], ('pyland', 'cosmos', 'hanoi'))
        self.assertEqual(achievements.BY_KEY['pylandfull'].threshold, len(pyland.LEVELS))
        self.assertEqual(achievements.BY_KEY['hanoihalf'].threshold, (len(hanoi.LEVELS) + 1) // 2)
        # Only a game played by hand too has a separate achievement for code; only a game with a gallery for it.
        self.assertIn('hanoicode', achievements.BY_KEY)
        self.assertNotIn('pylandcode', achievements.BY_KEY)
        self.assertNotIn('hanoiproject', achievements.BY_KEY)

    def test_a_new_game_gets_every_tier_without_code(self):
        spec = {'key': 'demo', 'prefix': 'dm', 'title': 'Демо', 'levels': 'judge.utils.hanoi.BY_ID', 'by_hand': True}
        with patch.object(HanoiProgress, 'achievement_game', spec):
            game = game_catalog.discover()[-1]
            self.assertEqual(game['key'], 'demo')
            items = {item.key: item for item in achievements._game_achievements(game)}
            self.assertEqual(sorted(items), ['demo1', 'demoall', 'democode', 'demohalf', 'demostars'])
            self.assertEqual(items['demoall'].threshold, len(hanoi.LEVELS))
            self.assertEqual(items['demostars'].metric, 'dm_stars3')
            first = hanoi.LEVELS[0]
            HanoiProgress.objects.create(profile=self.profile, level=first['id'], stars=3, moves=first['par'],
                                         code='print(1)')
            HanoiProgress.objects.create(profile=self.profile, level='nonexistent-9', stars=3)
            values = achievements._game(self.profile, game, dict)
            self.assertEqual(values, {'dm_levels': 1, 'dm_stars3': 1, 'dm_code': 1})

    def test_stars_code_and_gallery(self):
        for item in hanoi.LEVELS:
            HanoiProgress.objects.create(profile=self.profile, level=item['id'], stars=3, moves=item['par'])
        PyLandProject.objects.create(author=self.profile, title='Игра', is_public=True, is_hidden=True)
        achievements.evaluate(self.profile)
        got = keys_of(self.profile)
        self.assertTrue({'hanoi1', 'hanoihalf', 'hanoiall', 'hanoistars'} <= got)
        self.assertNotIn('hanoicode', got)
        self.assertNotIn('pylandproject', got)   # hidden by a moderator
        HanoiProgress.objects.filter(level=hanoi.LEVELS[0]['id']).update(code='hanoi(3)')
        PyLandProject.objects.create(author=self.profile, title='Своя', is_public=True)
        achievements.evaluate(self.profile)
        self.assertTrue({'hanoicode', 'pylandproject'} <= keys_of(self.profile))

    def test_pyland_keeps_its_own_achievements(self):
        for item in pyland.LEVELS[:60]:
            PyLandProgress.objects.create(profile=self.profile, level=item['id'], stars=3)
        achievements.evaluate(self.profile)
        got = keys_of(self.profile)
        self.assertTrue({'pyland1', 'pyland30', 'pylandall'} <= got)
        self.assertFalse({'pylandfull', 'pylandstars'} & got)
        for item in pyland.LEVELS[60:]:
            PyLandProgress.objects.create(profile=self.profile, level=item['id'], stars=3)
        achievements.evaluate(self.profile)
        self.assertTrue({'pylandfull', 'pylandstars'} <= keys_of(self.profile))
        self.assertEqual(achievements.experience({'pl_levels': 3, 'hn_levels': 1, 'cs_missions': 1}, []), 10)


class CourseTests(AchievementBase):
    def setUp(self):
        super().setUp()
        self.owner = create_user(username='owner1')   # a site owner in the test settings
        self.course = make_course(self.owner, title='Информатика 8')

    def enroll(self, course, **fields):
        fields.setdefault('completed_at', timezone.now())
        return CourseEnrollment.objects.create(course=course, profile=self.profile, **fields)

    def test_every_site_course_has_its_certificate(self):
        key = achievements.COURSE_PREFIX + self.course.key
        item = achievements.find(key)
        self.assertEqual((str(item.title), item.section), ('Информатика 8', 'courses'))
        other = make_course(create_user(username='teacher'), title='Чужой')
        self.assertIsNone(achievements.find(achievements.COURSE_PREFIX + other.key))
        enrollment = self.enroll(self.course)
        self.assertNotIn(key, achievements.evaluate(self.profile))   # finished, but no certificate yet
        enrollment.certificate_code = 'CERT0001'
        enrollment.certificate_withheld = True
        enrollment.save()
        self.assertNotIn(key, achievements.evaluate(self.profile))
        enrollment.certificate_withheld = False
        enrollment.save()
        self.assertEqual(sorted(achievements.evaluate(self.profile)), sorted(['cert1', key]))
        self.assertEqual([item.key for item in achievements.unseen(self.profile) if item.key == key], [key])

    def test_new_course_appears_by_itself(self):
        before = len(achievements.catalog())
        make_course(self.owner, title='Олимпиадное программирование')
        achievements.forget_courses()
        self.assertEqual(len(achievements.catalog()), before + 1)
        hidden = make_course(self.owner, title='Черновик', status='draft')
        achievements.forget_courses()
        self.assertIsNone(achievements.find(achievements.COURSE_PREFIX + hidden.key))

    def test_course_without_certificate_counts_when_finished(self):
        self.course.certificate = False
        self.course.save()
        achievements.forget_courses()
        self.enroll(self.course)
        self.assertIn(achievements.COURSE_PREFIX + self.course.key, achievements.evaluate(self.profile))

    def test_result_taken_back_takes_the_badges_back(self):
        enrollment = self.enroll(self.course, certificate_code='CERT0002')
        achievements.evaluate(self.profile)
        CourseEnrollment.objects.filter(id=enrollment.id).update(completed_at=None, certificate_code=None)
        taken, granted = achievements.recount(self.profile)
        self.assertEqual((taken, granted), (3, []))
        self.assertFalse(keys_of(self.profile))


class CopiedWorkTests(AchievementBase):
    def test_copied_solution_earns_nothing(self):
        problem = make_problem('copied', points=100, partial=True)
        submission = submit(self.user, problem, points=100, total=100)
        self.profile.calculate_points()
        check = SolutionCheck.objects.create(submission=submission, level=3)
        self.assertEqual(achievements.metrics(self.profile)['solved'], 0)
        self.assertNotIn('solve1', achievements.evaluate(self.profile))
        check.cleared = True
        check.save()
        self.assertIn('solve1', achievements.evaluate(self.profile))
        check.cleared = False
        check.save()
        self.assertEqual(achievements.recount(self.profile)[0], 1)
        self.assertNotIn('solve1', keys_of(self.profile))
        # Points given back count, and so does another honest solution of the same problem.
        SolutionCheck.objects.filter(id=check.id).update(restored=70)
        self.assertEqual(achievements.metrics(self.profile)['solved'], 1)
        SolutionCheck.objects.filter(id=check.id).update(restored=0)
        submit(self.user, problem, points=100, total=100)
        self.assertEqual(achievements.metrics(self.profile)['solved'], 1)

    def test_slightly_suspicious_solution_counts(self):
        problem = make_problem('quick', points=100, partial=True)
        SolutionCheck.objects.create(submission=submit(self.user, problem, points=100, total=100), level=2)
        self.profile.calculate_points()
        self.assertIn('solve1', achievements.evaluate(self.profile))


class ProjectTests(AchievementBase):
    def project(self, slug, status=HostedProject.RUNNING):
        return HostedProject.objects.create(owner=self.profile, name=slug, slug=slug, status=status)

    def build(self, project, number, status=HostedBuild.SUCCESS, days=0):
        build = HostedBuild.objects.create(project=project, number=number, status=status)
        HostedBuild.objects.filter(id=build.id).update(finished=timezone.now() - timedelta(days=days))
        return build

    def test_projects(self):
        site = self.project('stud-site')
        self.build(site, 1, HostedBuild.FAILED)
        self.assertEqual(achievements.metrics(self.profile)['hp_live'], 0)
        for number in range(2, 12):
            self.build(site, number)
        self.assertEqual(set(achievements.evaluate(self.profile)), {'proj1', 'proj10'})
        self.build(site, 12, days=31)
        self.assertIn('projmonth', achievements.evaluate(self.profile))

    def test_blocked_project_counts_nothing(self):
        site = self.project('blocked', HostedProject.BLOCKED)
        self.build(site, 1, days=40)
        values = achievements.metrics(self.profile)
        self.assertEqual((values['hp_live'], values['hp_month']), (0, 0))

    def test_handed_in_project_needs_points(self):
        site = self.project('handed')
        build = self.build(site, 1)
        teacher = create_user(username='teacher2')
        course = make_course(teacher, title='Веб')
        block = add_block(add_lesson(course), CourseBlock.ASSIGNMENT, points=10)
        enrollment = CourseEnrollment.objects.create(course=course, profile=self.profile)
        work = CourseWork.objects.create(enrollment=enrollment, block=block, status=CourseWork.GRADED, grade=0)
        HostedSubmission.objects.create(project=site, work=work, build=build)
        self.assertEqual(achievements.metrics(self.profile)['hp_graded'], 0)   # a copy given nothing
        CourseWork.objects.filter(id=work.id).update(grade=8)
        self.assertIn('projgraded', achievements.evaluate(self.profile))


class ContestTests(AchievementBase):
    def contest(self, key, ended=True):
        now = timezone.now()
        return Contest.objects.create(key=key, name=key, is_visible=True, start_time=now - timedelta(hours=5),
                                      end_time=now - timedelta(hours=1) if ended else now + timedelta(hours=1))

    def results(self, contest, scores):
        users = []
        for number, score in enumerate(scores):
            profile = self.profile if number == 0 else create_user(username='%s%d' % (contest.key, number)).profile
            ContestParticipation.objects.create(contest=contest, user=profile, score=score, cumtime=100 * number)
            users.append(profile)
        return users

    def test_top_three_of_a_finished_contest(self):
        self.results(self.contest('jan'), [50, 90, 80, 10, 5])          # third
        self.assertEqual(achievements._contests_top(self.profile), 1)
        self.assertEqual(achievements._contests(self.profile)['contest_top3'], 0)   # no submission: not taken part

    def test_not_top_small_or_running(self):
        self.results(self.contest('feb'), [10, 90, 80, 70, 5])          # fourth
        self.results(self.contest('mar'), [99, 10])                      # too few contestants
        self.results(self.contest('apr', ended=False), [99, 1, 2, 3, 4])  # still running
        self.assertEqual(achievements._contests_top(self.profile), 0)

    def test_tie_is_broken_by_time(self):
        self.results(self.contest('may'), [90, 90, 90, 90, 10])          # the fastest of four with 90
        self.assertEqual(achievements._contests_top(self.profile), 1)


class PageTests(AchievementBase):
    def page(self):
        client = Client()
        client.force_login(self.user)
        return client.get(reverse('achievements'))

    def test_page_by_sections(self):
        HanoiProgress.objects.create(profile=self.profile, level=hanoi.LEVELS[0]['id'], stars=1, moves=99)
        response = self.page()
        self.assertEqual(response.status_code, 200)
        for title in ('Задачи', 'Курсы', 'ПитонЛенд', 'Код Вселенной', 'Ханойская башня', 'Проекты'):
            self.assertContains(response, title)
        self.assertContains(response, 'id="ach-hanoi"')
        data = achievements.summary(self.profile)
        self.assertEqual(data['earned_count'], 1)
        self.assertEqual(data['total'], len(achievements.catalog()))
        hanoi_section = next(section for section in data['sections'] if section['key'] == 'hanoi')
        xps = [row['item'].xp for row in hanoi_section['items']]
        self.assertEqual(xps, sorted(xps))

    def test_closed_section_is_left_out_unless_earned(self):
        MiscConfig.objects.create(key='typing_disabled', value='Закрыто')
        cache.clear()
        sections = [section['key'] for section in achievements.summary(self.profile)['sections']]
        self.assertNotIn('typing', sections)
        self.assertIn('typing', [section['key'] for section in achievements.summary(self.profile, admin=True)
                                 ['sections']])

    def test_profile_and_home_use_the_whole_list(self):
        owner = create_user(username='owner1')
        course = make_course(owner, title='Основы Python')
        CourseEnrollment.objects.create(course=course, profile=self.profile, completed_at=timezone.now(),
                                        certificate_code='CERT0003')
        achievements.evaluate(self.profile)
        client = Client()
        client.force_login(self.user)
        self.assertContains(client.get(reverse('user_page', args=[self.user.username])), 'Основы Python')
        self.assertEqual(client.get(reverse('home')).status_code, 200)
        self.assertEqual(len(achievements.SHOWCASE), len([achievements.BY_KEY[key] for key in achievements.SHOWCASE]))


class BackfillTests(AchievementBase):
    def test_recount_once_with_pop_ups_and_takes_copies_back(self):
        problem = make_problem('old', points=100, partial=True)
        submission = submit(self.user, problem, points=100, total=100)
        self.profile.calculate_points()
        UserAchievement.objects.create(profile=self.profile, key='solve1', seen=True)
        SolutionCheck.objects.create(submission=submission, level=3)
        HanoiProgress.objects.create(profile=self.profile, level=hanoi.LEVELS[0]['id'], stars=3,
                                     moves=hanoi.LEVELS[0]['par'], code='x')
        out = StringIO()
        call_command('study_backfill', '--once', stdout=out)
        self.assertIn('taken back: 1', out.getvalue())
        self.assertEqual(keys_of(self.profile), {'hanoi1', 'hanoicode'})
        self.assertFalse(UserAchievement.objects.get(key='hanoi1').seen)
        self.assertEqual(StudyStats.objects.get(profile=self.profile).xp, 2 + 10 + 30)
        out = StringIO()
        call_command('study_backfill', '--once', stdout=out)
        self.assertIn('earlier', out.getvalue())
