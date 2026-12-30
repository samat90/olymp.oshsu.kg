"""Figures of «Проекты»: the agent's minutes stored in ten-minute rows, series averaged in the database, the
administrator's dashboard and the monthly clean-up."""
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from judge.models import HostedBuild, HostedProject, HostingAgent, HostingMetric, ProjectMetric
from judge.models.tests.util import create_user
from judge.utils.hosting import stats

# 12:01 UTC: one minute into a ten-minute row.
START = datetime(2027, 3, 10, 12, 1, 0, tzinfo=dt_timezone.utc)


def at(moment):
    return patch('django.utils.timezone.now', return_value=moment)


def project(owner, slug, **kwargs):
    return HostedProject.objects.create(owner=owner.profile, name=slug.title(), slug=slug, **kwargs)


def vm(**values):
    data = {'cpu': 10, 'mem_used': 2000, 'mem_total': 8000, 'disk_used': 30000, 'disk_total': 120000, 'awake': 2,
            'sleeping': 5}
    data.update(values)
    return data


class IngestTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='hs_owner')
        self.agent = HostingAgent.objects.create(agent_id='vm-1', status=HostingAgent.ACTIVE)
        self.one = project(self.user, 'one')
        self.two = project(self.user, 'two')

    def send(self, moment, projects, **values):
        with at(moment):
            stats.ingest(self.agent, {'type': 'metrics', 'vm': vm(**values), 'projects': projects})

    def test_minutes_go_into_ten_minute_rows(self):
        self.send(START, {str(self.one.id): {'cpu': 50, 'mem': 100, 'disk': 10, 'visits': 3}})
        row = ProjectMetric.objects.get(project=self.one)
        self.assertEqual(row.time, datetime(2027, 3, 10, 12, 0, tzinfo=dt_timezone.utc))
        self.assertEqual((row.visits, row.cpu, row.mem, row.disk), (3, 50, 100, 10))

        self.send(START + timedelta(minutes=1), {str(self.one.id): {'cpu': 10, 'mem': 200, 'disk': 12, 'visits': 2}})
        row.refresh_from_db()
        # Visits add up, CPU and memory are the average of the two minutes, disk is the last value.
        self.assertEqual((row.visits, row.cpu, row.mem, row.disk), (5, 30, 150, 12))

        self.send(START + timedelta(minutes=2), {str(self.one.id): {'cpu': 30, 'mem': 150, 'disk': 12, 'visits': 0}})
        row.refresh_from_db()
        self.assertEqual((row.visits, row.cpu, row.mem), (5, 30, 150))

        self.send(START + timedelta(minutes=10), {str(self.one.id): {'cpu': 5, 'mem': 50, 'disk': 12, 'visits': 1}})
        self.assertEqual(ProjectMetric.objects.filter(project=self.one).count(), 2)
        self.assertEqual(HostingMetric.objects.count(), 4)

    def test_a_project_appearing_late_counts_the_earlier_minutes_as_idle(self):
        self.send(START, {str(self.one.id): {'cpu': 10, 'mem': 10, 'disk': 1, 'visits': 0}})
        self.send(START + timedelta(minutes=1), {str(self.two.id): {'cpu': 40, 'mem': 300, 'disk': 1, 'visits': 0}})
        row = ProjectMetric.objects.get(project=self.two)
        self.assertEqual((row.cpu, row.mem), (20, 150))

    def test_vm_figures_and_visits(self):
        self.send(START, {str(self.one.id): {'cpu': 1, 'mem': 1, 'disk': 1, 'visits': 4},
                          str(self.two.id): {'cpu': 1, 'mem': 1, 'disk': 1, 'visits': 0}}, cpu=37.5, awake=3)
        metric = HostingMetric.objects.get()
        self.assertEqual((metric.cpu, metric.mem_used, metric.awake, metric.sleeping), (37.5, 2000, 3, 5))
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.last_metrics['awake'], 3)
        self.assertEqual(self.agent.last_metrics['disk_total'], 120000)
        self.assertTrue(self.agent.last_metrics['time'].startswith('2027-03-10T12:01'))
        self.one.refresh_from_db()
        self.two.refresh_from_db()
        self.assertEqual(self.one.last_visit, START)
        self.assertIsNone(self.two.last_visit)

    def test_broken_figures_and_unknown_projects_are_ignored(self):
        self.send(START, {'999999': {'cpu': 1, 'visits': 5}, 'x': {'cpu': 1}, str(self.one.id): 'bad'},
                  cpu='a lot', mem_used=-5, awake=None)
        metric = HostingMetric.objects.get()
        self.assertEqual((metric.cpu, metric.mem_used, metric.awake), (0, 0, 0))
        self.assertFalse(ProjectMetric.objects.exists())
        self.send(START, {str(self.one.id): {'cpu': float('nan'), 'mem': 'many', 'disk': None, 'visits': -3}})
        row = ProjectMetric.objects.get()
        self.assertEqual((row.cpu, row.mem, row.disk, row.visits), (0, 0, 0, 0))
        with at(START):
            stats.ingest(self.agent, {'type': 'metrics'})
        self.assertEqual(HostingMetric.objects.count(), 3)


class SeriesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='hs_series')
        self.project = project(self.user, 'series')
        self.now = datetime(2027, 3, 10, 12, 0, 30, tzinfo=dt_timezone.utc)

    def test_day_is_averaged_into_at_most_150_points(self):
        HostingMetric.objects.bulk_create([
            HostingMetric(time=self.now - timedelta(minutes=m), cpu=20 if m % 2 else 40, mem_used=4000,
                          mem_total=8000, disk_used=60000, disk_total=120000, awake=2, sleeping=1)
            for m in range(0, 24 * 60)])
        HostingMetric.objects.create(time=self.now - timedelta(days=2), cpu=99, mem_total=8000)
        with at(self.now):
            series = stats.vm_series('day')
        self.assertLessEqual(len(series['t']), 150)
        self.assertGreater(len(series['t']), 140)
        self.assertEqual(series['step'], 600)
        # Whole ten-minute points average 20 and 40; the partial ones at the edges hold fewer minutes.
        self.assertEqual(set(series['cpu'][1:-1]), {30.0})
        self.assertEqual(set(series['mem']), {50.0})
        self.assertEqual(set(series['disk']), {50.0})
        self.assertEqual(set(series['mem_mb']), {4000})
        self.assertEqual((series['mem_total'], series['disk_total']), (8000, 120000))
        self.assertEqual(series['t'], sorted(series['t']))
        datetime.fromisoformat(series['t'][0])

    def test_week_and_month(self):
        HostingMetric.objects.bulk_create([
            HostingMetric(time=self.now - timedelta(minutes=10 * n), cpu=n % 7, mem_used=1, mem_total=2)
            for n in range(0, 6 * 24 * 30)])
        with at(self.now):
            week, month = stats.vm_series('week'), stats.vm_series('month')
        self.assertLessEqual(len(week['t']), 150)
        self.assertGreater(len(week['t']), 100)
        self.assertLessEqual(len(month['t']), 150)
        self.assertEqual(month['step'] % 600, 0)
        # Seven ten-minute rows per point of a week: the average of 0..6.
        self.assertIn(3.0, week['cpu'])
        self.assertEqual(stats.vm_series('nonsense')['period'], 'day')

    def test_project_series_adds_visits_and_averages_resources(self):
        base = datetime(2027, 3, 10, 0, 0, tzinfo=dt_timezone.utc)
        ProjectMetric.objects.bulk_create([
            ProjectMetric(project=self.project, time=base + timedelta(minutes=10 * n), visits=2, cpu=10 * (n % 2),
                          mem=100, disk=n) for n in range(72)])
        with at(self.now):
            day = stats.project_series(self.project, 'day')
            week = stats.project_series(self.project, 'week')
        self.assertEqual(len(day['t']), 72)
        self.assertEqual(sum(day['visits']), 144)
        self.assertEqual(sum(week['visits']), 144)
        self.assertLess(len(week['t']), len(day['t']))
        self.assertEqual(set(week['mem']), {100})
        self.assertEqual(day['disk'][-1], 71)
        other = project(self.user, 'other')
        with at(self.now):
            self.assertEqual(stats.project_series(other, 'day')['t'], [])


class DashboardTest(TestCase):
    def setUp(self):
        cache.clear()
        self.now = timezone.now()
        self.alice = create_user(username='hs_alice')
        self.bob = create_user(username='hs_bob')
        self.a = project(self.alice, 'alpha', status=HostedProject.RUNNING)
        self.b = project(self.alice, 'beta', status=HostedProject.SLEEPING)
        self.c = project(self.bob, 'gamma', status=HostedProject.ERROR)
        project(self.bob, 'gone', status=HostedProject.DELETING)

    def build(self, project, number, status, days=0):
        row = HostedBuild.objects.create(project=project, number=number, status=status)
        if days:
            HostedBuild.objects.filter(id=row.id).update(created=self.now - timedelta(days=days))

    def test_counts_and_tops(self):
        HostingAgent.objects.create(agent_id='vm', status=HostingAgent.ACTIVE, last_seen=self.now,
                                    last_metrics=vm(awake=4, sleeping=9))
        self.build(self.a, 1, HostedBuild.SUCCESS)
        self.build(self.a, 2, HostedBuild.FAILED)
        self.build(self.b, 1, HostedBuild.SUCCESS, days=3)
        self.build(self.c, 1, HostedBuild.FAILED, days=10)
        recent = stats.bucket_of(self.now)
        ProjectMetric.objects.bulk_create([
            ProjectMetric(project=self.a, time=recent, visits=5, cpu=10, mem=300),
            ProjectMetric(project=self.b, time=recent - timedelta(days=2), visits=50, cpu=90, mem=900),
            ProjectMetric(project=self.c, time=recent, visits=0, cpu=40, mem=100),
            ProjectMetric(project=self.c, time=recent - timedelta(days=20), visits=500),
        ])
        info = stats.dashboard()
        self.assertEqual(info['projects'], 3)
        self.assertEqual(info['by_status'], {'running': 1, 'sleeping': 1, 'error': 1})
        self.assertEqual(info['users'], 2)
        self.assertEqual((info['awake'], info['sleeping']), (4, 9))
        self.assertEqual(info['builds']['week_ok'], 2)
        self.assertEqual(info['builds']['week_failed'], 1)
        self.assertLessEqual(info['builds']['today_ok'], 1)
        self.assertEqual([p['slug'] for p in info['top_visits']], ['beta', 'alpha'])
        self.assertEqual(info['top_visits'][0]['value'], 50)
        self.assertEqual(info['top_visits'][0]['owner'], 'hs_alice')
        self.assertEqual([p['slug'] for p in info['top_memory']], ['alpha', 'gamma'])
        self.assertEqual([p['slug'] for p in info['top_cpu']], ['gamma', 'alpha'])
        self.assertTrue(info['agent']['online'])
        self.assertEqual(info['warnings'], [])

    def test_warnings(self):
        HostingAgent.objects.create(agent_id='vm', status=HostingAgent.ACTIVE,
                                    last_seen=self.now - timedelta(minutes=5),
                                    last_metrics=vm(disk_used=110000, disk_total=120000))
        HostingMetric.objects.bulk_create([HostingMetric(time=self.now - timedelta(minutes=m), mem_used=7800,
                                                         mem_total=8000) for m in range(5)])
        HostingMetric.objects.create(time=self.now - timedelta(minutes=30), mem_used=0, mem_total=8000)
        info = stats.dashboard()
        kinds = [w['kind'] for w in info['warnings']]
        self.assertEqual(kinds, ['disk', 'memory', 'agent'])
        self.assertIn('91.7', info['warnings'][0]['text'])
        self.assertFalse(info['agent']['online'])

    def test_no_agent_and_no_figures(self):
        info = stats.dashboard()
        self.assertEqual([w['kind'] for w in info['warnings']], ['agent'])
        self.assertEqual((info['awake'], info['sleeping']), (1, 1))
        self.assertEqual(info['top_visits'], [])


class CleanupTest(TestCase):
    def test_older_than_a_month_goes(self):
        user = create_user(username='hs_clean')
        item = project(user, 'clean')
        now = timezone.now()
        HostingMetric.objects.create(time=now - timedelta(days=32))
        HostingMetric.objects.create(time=now - timedelta(days=30))
        ProjectMetric.objects.create(project=item, time=now - timedelta(days=40))
        ProjectMetric.objects.create(project=item, time=now - timedelta(days=1))
        self.assertEqual(stats.cleanup(), 2)
        self.assertEqual(HostingMetric.objects.count(), 1)
        self.assertEqual(ProjectMetric.objects.count(), 1)
