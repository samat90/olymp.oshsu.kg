"""Where the visit statistics are kept: a Redis database of their own that clearing the cache does not touch.

Most tests here start a private redis-server and are skipped where there is none.
"""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, override_settings

from judge.utils import visit_stats, visit_stats_rescue

NOW = 1795600000    # 2026-11-25
CHROME = 'Mozilla/5.0 (Windows NT 10.0) Chrome/126.0 Safari/537.36'


def redis_caches(location):
    return {'default': {'BACKEND': 'judge.utils.redis_cache.RedisCache', 'LOCATION': location}}


class StatsClientTest(SimpleTestCase):
    """No server is needed: a client does not connect until the first command."""

    def database(self, client):
        return int(client.connection_pool.connection_kwargs.get('db', 0))

    def test_the_default_is_not_the_database_of_the_cache(self):
        self.assertEqual(settings.VISIT_STATS_REDIS_DB, 5)

    def test_own_database_on_the_server_of_the_cache(self):
        for location in ('redis://127.0.0.1:6379/1', 'redis://:secret@10.0.0.5:6400/1?db=1'):
            with override_settings(CACHES=redis_caches(location)):
                client = visit_stats.get_client()
                self.assertEqual(self.database(client), 5, location)
                self.assertIs(visit_stats.get_client(), client)     # one per process
        self.assertEqual(client.connection_pool.connection_kwargs['host'], '10.0.0.5')
        self.assertEqual(client.connection_pool.connection_kwargs['password'], 'secret')

    def test_unix_socket(self):
        with override_settings(CACHES=redis_caches('unix:///run/redis.sock?db=1')):
            client = visit_stats.get_client()
        self.assertEqual(self.database(client), 5)
        self.assertEqual(client.connection_pool.connection_kwargs['path'], '/run/redis.sock')

    def test_the_number_is_a_setting(self):
        with override_settings(CACHES=redis_caches('redis://127.0.0.1:6379/1'), VISIT_STATS_REDIS_DB=7):
            self.assertEqual(self.database(visit_stats.get_client()), 7)

    def test_without_redis_the_django_cache_is_used(self):
        with override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}):
            self.assertIsInstance(visit_stats.get_client(), visit_stats.CacheRedis)


def start_redis(folder):
    socket = os.path.join(folder, 'redis.sock')
    server = subprocess.Popen(['redis-server', '--port', '0', '--unixsocket', socket, '--dir', folder,
                               '--dbfilename', 'dump.rdb', '--save', '', '--appendonly', 'no'],
                              stdout=subprocess.DEVNULL)
    for _ in range(100):
        if os.path.exists(socket):
            return server, socket
        time.sleep(0.05)
    server.kill()
    raise RuntimeError('redis-server did not start')


@unittest.skipUnless(shutil.which('redis-server'), 'no redis-server here')
class RealRedisTest(SimpleTestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        server, socket = start_redis(self.folder)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        override = override_settings(CACHES=redis_caches('unix://%s?db=1' % socket))
        override.enable()
        self.addCleanup(override.disable)

    def track(self, member, now=NOW, ref='aplusb', **extra):
        request = RequestFactory().get('/', HTTP_USER_AGENT=CHROME, **extra)
        visit_stats.track(request, member, 'problem', ref, True, now=now)

    def cache(self):
        from django.core.cache import cache
        return cache

    def old_track(self, *args, **kwargs):
        """A visit written the old way, into the database of the cache."""
        with override_settings(VISIT_STATS_REDIS_DB=1):
            self.track(*args, **kwargs)

    def today(self, now=NOW):
        return visit_stats.read(now=now)['today']

    def test_clearing_the_cache_keeps_the_statistics(self):
        self.track('u1')
        self.cache().set('page', 'rendered')
        self.cache().clear()
        self.assertIsNone(self.cache().get('page'))
        self.assertEqual((self.today()['users'], self.today()['views']), (1, 1))
        self.assertEqual(visit_stats.read(now=NOW)['since'], '2026-11-25')

    def test_move_from_the_cache_database(self):
        self.old_track('u1', now=NOW - 86400)
        self.old_track('u1', HTTP_REFERER='https://google.com/')
        self.cache().set('page', 'rendered')
        self.track('u2', HTTP_REFERER='https://google.com/')    # written by the new code already
        call_command('visit_stats_rescue', '--move', stdout=StringIO())
        call_command('visit_stats_rescue', '--move', stdout=StringIO())     # nothing is counted twice
        data = visit_stats.read(now=NOW)
        self.assertEqual((data['today']['users'], data['today']['views']), (2, 2))
        self.assertEqual(data['yesterday']['views'], 1)
        self.assertEqual(data['since'], '2026-11-24')
        self.assertEqual(data['pages']['today'], [('problem|aplusb', 2)])
        self.assertEqual(data['sources']['today'], [('google.com', 2)])
        self.assertEqual(self.cache().get('page'), 'rendered')
        self.assertEqual(list(visit_stats_rescue.cache_client().scan_iter(match='olst:*')), [])
        self.assertGreater(visit_stats.get_client().ttl('olst:views:20261125'), 90 * 86400)
        self.assertEqual(visit_stats.get_client().ttl('olst:since'), -1)

    def test_move_does_nothing_when_both_are_one_database(self):
        with override_settings(VISIT_STATS_REDIS_DB=1):
            self.track('u1')
            call_command('visit_stats_rescue', '--move', stdout=StringIO())
            self.assertEqual(self.today()['views'], 1)

    def backup(self):
        client = visit_stats_rescue.cache_client()
        client.save()
        copy = os.path.join(self.folder, 'backup-%d.rdb' % time.monotonic_ns())
        shutil.copy(os.path.join(self.folder, 'dump.rdb'), copy)
        return copy

    def test_restore_from_backups_never_counts_twice(self):
        self.old_track('u1', now=NOW - 86400)
        self.old_track('u1')
        self.old_track('u2')
        first = self.backup()
        self.old_track('u3')
        second = self.backup()
        self.cache().clear()                    # what the deploy did
        self.track('u4')                        # counted after the loss
        self.assertEqual(self.today()['views'], 1)
        for _ in range(2):
            call_command('visit_stats_rescue', '--rdb', first, second, stdout=StringIO())
        data = visit_stats.read(now=NOW)
        self.assertEqual(data['today']['users'], 4)     # u1, u2, u3 from the copies and u4
        self.assertEqual(data['today']['views'], 3)     # the larger figure of one period, never a sum
        self.assertEqual(data['yesterday'], {'users': 1, 'guests': 0, 'bots': 0, 'visitors': 1, 'total': 1,
                                             'views': 1})
        self.assertEqual(data['since'], '2026-11-24')
        self.assertEqual(data['pages']['today'], [('problem|aplusb', 3)])

    def test_restore_reports_a_broken_copy(self):
        broken = os.path.join(self.folder, 'broken.rdb')
        with open(broken, 'wb') as f:
            f.write(b'not a redis file')
        self.old_track('u1')
        good = self.backup()
        self.cache().clear()
        with self.assertRaises(SystemExit):
            call_command('visit_stats_rescue', '--rdb', broken, good, stdout=StringIO(), stderr=StringIO())
        self.assertEqual(self.today()['users'], 1)      # the good copy was still read
