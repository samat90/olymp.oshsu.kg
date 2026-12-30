"""End of life of projects: semester ends, the expiry of a new project, the nightly warnings, archiving and removal
(the orders to the agent are replaced by mocks), and the `hosting_daily` command."""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from judge.models import HostedProject, HostingMetric, Notification
from judge.models.tests.util import create_user
from judge.utils.hosting import lifetime
from judge.utils.hosting.config import forget, get_config


def configure(**values):
    config = get_config()
    for key, value in values.items():
        setattr(config, key, value)
    config.save()
    forget()


class SemesterTest(TestCase):
    def setUp(self):
        cache.clear()
        forget()

    def test_default_ends(self):
        cases = [
            (date(2026, 9, 1), date(2027, 1, 31)),     # autumn
            (date(2026, 12, 31), date(2027, 1, 31)),   # the year turns inside the autumn semester
            (date(2027, 1, 31), date(2027, 1, 31)),
            (date(2027, 2, 1), date(2027, 6, 30)),     # spring
            (date(2027, 6, 30), date(2027, 6, 30)),
            (date(2027, 7, 1), date(2028, 1, 31)),     # summer: until the end of the autumn one
            (date(2027, 8, 31), date(2028, 1, 31)),
        ]
        for day, end in cases:
            with self.subTest(day=day):
                self.assertEqual(lifetime.semester_end(day), end)

    def test_own_ends_and_broken_values(self):
        configure(fall_end='12-25', spring_end='05-31')
        self.assertEqual(lifetime.semester_end(date(2026, 12, 26)), date(2027, 5, 31))
        self.assertEqual(lifetime.semester_end(date(2027, 6, 1)), date(2027, 12, 25))
        configure(fall_end='13-40', spring_end='junk')
        self.assertEqual(lifetime.semester_end(date(2027, 3, 1)), date(2027, 6, 30))
        configure(fall_end='02-29', spring_end='06-30')
        self.assertEqual(lifetime.semester_end(date(2027, 1, 10)), date(2027, 2, 28))
        self.assertEqual(lifetime.semester_end(date(2028, 1, 10)), date(2028, 2, 29))


class ExpiryTest(TestCase):
    def setUp(self):
        cache.clear()
        forget()
        self.student = create_user(username='hl_student')
        self.owner = create_user(username='hl_owner', is_superuser=True)

    def project(self, user, **kwargs):
        return HostedProject(owner=user.profile, name='p', slug='p', **kwargs)

    def test_until_the_end_of_the_semester(self):
        self.assertEqual(lifetime.expiry_for(self.project(self.student), date(2026, 10, 5)), date(2027, 1, 31))
        self.assertEqual(lifetime.expiry_for(self.project(self.student), date(2027, 7, 20)), date(2028, 1, 31))

    def test_last_days_of_a_semester_give_the_next_one(self):
        self.assertEqual(lifetime.expiry_for(self.project(self.student), date(2027, 1, 25)), date(2027, 6, 30))
        self.assertEqual(lifetime.expiry_for(self.project(self.student), date(2027, 6, 20)), date(2028, 1, 31))
        self.assertEqual(lifetime.expiry_for(self.project(self.student), date(2027, 1, 17)), date(2027, 1, 31))

    def test_forever(self):
        with patch('judge.utils.roles.is_developer', side_effect=lambda user: user.username == 'hl_owner'):
            self.assertIsNone(lifetime.expiry_for(self.project(self.owner)))
            self.assertIsNone(lifetime.expiry_for(self.project(self.student, keep=True)))
            self.assertIsNotNone(lifetime.expiry_for(self.project(self.student)))


NOW = datetime(2027, 2, 10, 22, 30, tzinfo=dt_timezone.utc)     # 04:30 in Bishkek on 11 February
TODAY = date(2027, 2, 11)


@patch('judge.utils.roles.is_developer', side_effect=lambda user: user.username == 'hl_boss')
class DailyTest(TestCase):
    def setUp(self):
        cache.clear()
        forget()
        self.student = create_user(username='hl_kid')
        self.boss = create_user(username='hl_boss')
        self.archive = patch('judge.utils.hosting.service.archive', side_effect=self.archived)
        self.delete = patch('judge.utils.hosting.service.delete_project')
        self.archive_mock = self.archive.start()
        self.delete_mock = self.delete.start()
        self.addCleanup(self.archive.stop)
        self.addCleanup(self.delete.stop)
        configure(archive_days=60)

    @staticmethod
    def archived(project):
        HostedProject.objects.filter(id=project.id).update(status=HostedProject.ARCHIVED)

    def make(self, slug, user=None, **kwargs):
        kwargs.setdefault('status', HostedProject.RUNNING)
        return HostedProject.objects.create(owner=(user or self.student).profile, name=slug, slug=slug, **kwargs)

    def run_daily(self):
        with patch('django.utils.timezone.now', return_value=NOW):
            self.assertEqual(timezone.localdate(), TODAY)
            return lifetime.daily()

    def test_warns_a_week_before_once(self, _dev):
        soon = self.make('soon', expires=TODAY + timedelta(days=7))
        self.make('later', expires=TODAY + timedelta(days=8))
        self.make('kept', expires=TODAY + timedelta(days=2), keep=True)
        self.make('gone', expires=TODAY + timedelta(days=2), status=HostedProject.ARCHIVED)
        counts = self.run_daily()
        self.assertEqual(counts['warned'], 1)
        rows = Notification.objects.filter(kind=Notification.HOSTING)
        self.assertEqual([(r.recipient_id, r.data['event']) for r in rows], [(self.student.profile.id, 'expiring')])
        self.assertEqual(rows.get().data['project_id'], soon.id)
        self.assertEqual(self.run_daily()['warned'], 0)

    def test_archives_expired_projects(self, _dev):
        old = self.make('old', expires=TODAY - timedelta(days=1), status=HostedProject.ERROR)
        self.make('today', expires=TODAY)
        self.make('kept', expires=TODAY - timedelta(days=5), keep=True)
        self.make('boss', user=self.boss, expires=TODAY - timedelta(days=5))
        self.make('forever')
        counts = self.run_daily()
        self.assertEqual(counts['archived'], 1)
        self.assertEqual([call.args[0].id for call in self.archive_mock.call_args_list], [old.id])
        old.refresh_from_db()
        self.assertEqual(old.archived_at, NOW)
        notice = Notification.objects.get(kind=Notification.HOSTING, data__event='archived')
        self.assertEqual(notice.data['project_id'], old.id)
        self.assertEqual(notice.data['date'], (TODAY + timedelta(days=60)).isoformat())
        # The next night it is already in the archive.
        self.assertEqual(self.run_daily()['archived'], 0)

    def test_failure_of_one_project_does_not_stop_the_rest(self, _dev):
        self.make('first', expires=TODAY - timedelta(days=1))
        self.make('second', expires=TODAY - timedelta(days=1))
        self.archive_mock.side_effect = [RuntimeError('agent'), None]
        with self.assertLogs('judge.hosting', 'ERROR'):
            self.assertEqual(self.run_daily()['archived'], 1)

    def test_removes_old_archives(self, _dev):
        old = self.make('old', status=HostedProject.ARCHIVED, archived_at=NOW - timedelta(days=61))
        self.make('fresh', status=HostedProject.ARCHIVED, archived_at=NOW - timedelta(days=59))
        self.make('kept', status=HostedProject.ARCHIVED, archived_at=NOW - timedelta(days=100), keep=True)
        self.make('boss', user=self.boss, status=HostedProject.ARCHIVED, archived_at=NOW - timedelta(days=100))
        counts = self.run_daily()
        self.assertEqual(counts['deleted'], 1)
        self.assertEqual([call.args[0].id for call in self.delete_mock.call_args_list], [old.id])

    def test_cleans_figures(self, _dev):
        HostingMetric.objects.create(time=NOW - timedelta(days=40))
        self.assertEqual(self.run_daily()['figures'], 1)

    def test_nothing_during_an_olympiad(self, _dev):
        self.make('old', expires=TODAY - timedelta(days=1))
        with patch('judge.utils.cosmos_busy.olympiad_running', return_value=True):
            counts = self.run_daily()
        self.assertTrue(counts['skipped'])
        self.archive_mock.assert_not_called()

    def test_command(self, _dev):
        self.make('old', expires=TODAY - timedelta(days=1))
        out = StringIO()
        with patch('django.utils.timezone.now', return_value=NOW):
            call_command('hosting_daily', stdout=out)
        self.assertEqual(out.getvalue().strip(), 'warned 0, archived 1, deleted 0, figures 0')
        out = StringIO()
        with patch('judge.utils.cosmos_busy.olympiad_running', return_value=True):
            call_command('hosting_daily', stdout=out)
        self.assertIn('skipped', out.getvalue())


class CronTest(SimpleTestCase):
    def test_nightly_line(self):
        text = (Path(settings.BASE_DIR) / 'server-config/web/etc/cron.d/olymp-hosting').read_text()
        lines = [line for line in text.splitlines() if line and not line.startswith('#')]
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith('30 22 * * * admin '))
        self.assertIn('manage.py hosting_daily', lines[0])
        self.assertIn('flock -n', lines[0])
        self.assertTrue(text.endswith('\n'))
