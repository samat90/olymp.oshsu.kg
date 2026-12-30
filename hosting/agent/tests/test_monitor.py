import datetime
import json
import os
import unittest

import fakes
from olymphost import monitor
from olymphost.runtime import container_name


class ParsingTest(unittest.TestCase):
    def test_proc(self):
        folder = fakes.tempdir()
        stat = os.path.join(folder, 'stat')
        with open(stat, 'w') as f:
            f.write('cpu  100 0 100 700 100 0 0 0 0 0\ncpu0 1 1 1 1\n')
        self.assertEqual(monitor.read_cpu(stat), (200, 1000))
        meminfo = os.path.join(folder, 'meminfo')
        with open(meminfo, 'w') as f:
            f.write('MemTotal:        8000000 kB\nMemFree:  100 kB\nMemAvailable:    6000000 kB\n')
        self.assertEqual(monitor.read_memory(meminfo), (1953, 7812))
        used, total = monitor.read_disk(folder)
        self.assertGreater(total, 0)

    def test_time_and_visits(self):
        self.assertAlmostEqual(monitor.parse_time('2026-12-29T19:00:00.5Z', 0),
                               datetime.datetime(2026, 12, 29, 19, tzinfo=datetime.timezone.utc).timestamp() + 0.5)
        self.assertEqual(monitor.parse_time('garbage', 7), 7)
        self.assertTrue(monitor.counts_as_visit('GET', '/shop?x=1'))
        self.assertFalse(monitor.counts_as_visit('GET', '/static/app.js?v=2'))
        self.assertFalse(monitor.counts_as_visit('HEAD', '/'))

    def test_access_log_follows_truncation(self):
        path = os.path.join(fakes.tempdir(), 'access.log')
        reader = monitor.AccessLog(path)
        self.assertEqual(reader.read(), [])
        with open(path, 'a') as f:
            f.write('{"a": 1}\n{"a": 2}\n{"a"')
        self.assertEqual(reader.read(), [{'a': 1}, {'a': 2}])
        with open(path, 'a') as f:
            f.write(': 3}\n')
        self.assertEqual(reader.read(), [{'a': 3}])
        with open(path, 'r+') as f:
            f.truncate(0)
        with open(path, 'a') as f:
            f.write('{"b": 1}\n')
        self.assertEqual(reader.read(), [{'b': 1}])


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.clock = fakes.Clock()
        self.agent, self.docker, _ = fakes.make_agent(clock=self.clock)
        self.runtime = self.agent.runtime
        self.monitor = self.agent.monitor

    def running(self, pid=1, **spec):
        p = self.runtime.ensure(pid, fakes.spec(pid, **spec))
        p['image'] = 'olymphost/p%d:b1' % pid
        self.docker.images_[p['image']] = {}
        self.runtime.start(p)
        self.runtime.set_status(p, 'running')
        return p

    def log(self, *rows):
        with open(self.agent.settings.access_log, 'a') as f:
            for row in rows:
                f.write(json.dumps(row) + '\n')

    def test_visits_and_idle_sleep(self):
        a = self.running(1)
        b = self.running(2, always_on=True)
        self.monitor.read_log()
        when = datetime.datetime.fromtimestamp(self.clock.now + 600, datetime.timezone.utc)
        self.clock.advance(19 * 60)
        self.log({'RouterName': 'p1@file', 'RequestPath': '/', 'RequestMethod': 'GET',
                  'StartUTC': when.strftime('%Y-%m-%dT%H:%M:%S.123456789Z')},
                 {'RouterName': 'p1@file', 'RequestPath': '/a.css', 'RequestMethod': 'GET'},
                 {'RouterName': 'waker@file', 'RequestPath': '/', 'RequestMethod': 'GET'})
        self.monitor.minute()
        events = fakes.drain(self.agent)
        metrics = [e for e in events if e['type'] == 'metrics'][0]
        self.assertEqual(metrics['projects']['1']['visits'], 1)
        self.assertEqual(set(metrics['vm']), {'cpu', 'mem_used', 'mem_total', 'disk_used', 'disk_total', 'awake',
                                              'sleeping'})
        self.assertEqual(metrics['vm']['awake'], 2)
        self.assertEqual(set(metrics['projects']['1']), {'cpu', 'mem', 'disk', 'visits'})
        self.assertEqual(a['status'], 'running')     # requests at +10 and +19 minutes
        self.assertEqual(a['last_visit'], self.clock.now)
        self.clock.advance(19 * 60)
        self.monitor.check_idle(self.clock())
        self.assertEqual(a['status'], 'running')
        self.clock.advance(60)
        self.monitor.check_idle(self.clock())
        self.assertEqual(a['status'], 'sleeping')
        self.assertEqual(b['status'], 'running')

    def test_mining(self):
        p = self.running(1, limits={'memory_mb': 256, 'cpus': 0.5, 'disk_mb': 100})
        owner = self.running(2, limits={'memory_mb': None, 'cpus': None, 'disk_mb': None})
        busy = {container_name(1): (49.0, 0), container_name(2): (190.0, 0)}
        for _ in range(31):
            self.monitor.check_mining(self.clock(), busy)
            self.clock.advance(60)
        self.assertEqual((p['status'], p['detail']), ('stopped', 'mining'))
        self.assertEqual(owner['status'], 'running')
        abuse = [e for e in fakes.drain(self.agent) if e['type'] == 'abuse']
        self.assertEqual(abuse, [{'type': 'abuse', 'project': 1, 'reason': 'mining'}])

    def test_busy_with_visitors_is_not_mining(self):
        p = self.running(1)
        busy = {container_name(1): (50.0, 0)}
        for _ in range(31):
            self.monitor.high_visits[1] += 1
            self.monitor.check_mining(self.clock(), busy)
            self.clock.advance(60)
        self.assertEqual(p['status'], 'running')

    def test_disk(self):
        p = self.running(1, limits={'memory_mb': 256, 'cpus': 0.5, 'disk_mb': 10})
        volume = os.path.join(self.agent.settings.volumes_dir, 'olymphost-data-1', '_data')
        os.makedirs(volume)
        with open(os.path.join(volume, 'big'), 'wb') as f:
            f.write(b'x' * 6 * 1024 * 1024)
        self.docker.sizes_ = {container_name(1): 5 * 1024 * 1024}
        self.monitor.scan_disk(self.clock())
        self.assertGreaterEqual(p['disk_mb'], 11)
        self.monitor.check_disk()
        self.assertEqual((p['status'], p['detail']), ('stopped', 'disk'))

    def test_nightly_time(self):
        # 03:29 and 03:31 in Bishkek are 21:29 and 21:31 UTC.
        base = datetime.datetime(2026, 12, 29, 21, 29, tzinfo=datetime.timezone.utc).timestamp()
        self.assertIsNone(self.monitor.nightly_due(base))
        self.assertEqual(self.monitor.nightly_due(base + 120), '2026-12-30')
        self.agent.store.agent['nightly'] = '2026-12-30'
        self.assertIsNone(self.monitor.nightly_due(base + 3600))

    def test_logwatch(self):
        p = self.running(1)  # noqa: F841
        watch = self.agent.logwatch
        watch.set([1, 'bad'])
        self.docker.logs_text = ('2026-12-29T19:00:00.000000001Z started\n'
                                 '2026-12-29T19:00:01.000000000Z GET /\n')
        watch.poll()
        self.assertEqual(self.docker.calls[-1], ('logs', container_name(1), None, 200))
        watch.poll()
        self.assertEqual(self.docker.calls[-1], ('logs', container_name(1), '2026-12-29T19:00:01.000000000Z', None))
        logs = [e for e in fakes.drain(self.agent) if e['type'] == 'logs']
        self.assertEqual(logs, [{'type': 'logs', 'project': 1, 'lines': 'started\nGET /\n'}])
        watch.set([])
        self.assertEqual(watch.since, {})


if __name__ == '__main__':
    unittest.main()
