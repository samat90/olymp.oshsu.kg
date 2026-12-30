"""What keeps the learners' code in its box: the flags of every container, the builder's limits, the disk guard,
nothing of the platform's inside in what goes to the site, short pages on errors."""
import os
import unittest

import fakes
from olymphost import docker as docker_mod, redact, waker
from olymphost.monitor import disk_low
from olymphost.runtime import container_name
from test_builder import BuilderTest


class Recorder(docker_mod.Docker):
    def __init__(self):
        super().__init__()
        self.args = []

    def _run(self, args, input=None, timeout=120, env=None, check=True):
        self.args.append(list(args))

        class Done:
            returncode = 0
            stdout = b''
            stderr = b''
        return Done()


class ContainerFlagsTest(unittest.TestCase):
    def test_run_flags(self):
        d = Recorder()
        d.run_container('olymphost-p1', 'img', {'SECRET': 'v'}, [('olymphost-data-1', '/data')], 'olymphost-hosting',
                        memory_mb=256, cpus=0.5, pids=512)
        args = d.args[0]
        joined = ' '.join(args)
        self.assertIn('--cap-drop ALL', joined)
        adds = [args[i + 1] for i, a in enumerate(args) if a == '--cap-add']
        self.assertEqual(sorted(adds), sorted(docker_mod.CAPABILITIES))
        for dangerous in ('SYS_ADMIN', 'NET_ADMIN', 'NET_RAW', 'SYS_PTRACE', 'MKNOD', 'SYS_CHROOT', 'SETPCAP'):
            self.assertNotIn(dangerous, adds)
        for needed in ('--security-opt no-new-privileges', '--pids-limit 512', '--memory 256m', '--memory-swap 256m',
                       '--cpus 0.5', '--network olymphost-hosting', '--restart no', '--ulimit nofile=8192:8192',
                       'max-size=5m'):
            self.assertIn(needed, joined)
        for never in ('--privileged', 'docker.sock', 'seccomp=unconfined', 'apparmor=unconfined', '--network host',
                      '--pid=', '--pid ', '--ipc', '--userns', '--device', 'type=bind', '-v '):
            self.assertNotIn(never, joined + ' ')
        # Values never on the command line.
        self.assertNotIn('v', [a for a in args if a.startswith('SECRET')][0].replace('SECRET', ''))

    def test_remove_takes_anonymous_volumes(self):
        d = Recorder()
        d.remove('olymphost-p1')
        self.assertEqual(d.args[0], ['rm', '-f', '-v', 'olymphost-p1'])

    def test_builder_gets_a_pids_limit(self):
        d = Recorder()
        d.ensure_builder('olymphost', 'olymphost-hosting', 'moby/buildkit', '3g', 1.5, pids=2048)
        self.assertIn(['update', '--pids-limit', '2048', 'buildx_buildkit_olymphost0'], d.args)
        self.assertFalse(any('--allow' in a or 'insecure' in ' '.join(a) for a in d.args))


class DiskTest(unittest.TestCase):
    def test_disk_low(self):
        s = fakes.settings()
        s.min_free_gb, s.min_free_percent = 5, 5
        self.assertTrue(disk_low(s, read=lambda path: (100 * 1024 - 4 * 1024, 100 * 1024)))
        self.assertFalse(disk_low(s, read=lambda path: (100 * 1024 - 6 * 1024, 100 * 1024)))
        self.assertTrue(disk_low(s, read=lambda path: (1000 * 1024 - 40 * 1024, 1000 * 1024)))  # 4 % free

    def setUp(self):
        self.clock = fakes.Clock()
        self.agent, self.docker, _ = fakes.make_agent(clock=self.clock)
        self.monitor = self.agent.monitor

    def running(self, pid, **spec):
        p = self.agent.runtime.ensure(pid, fakes.spec(pid, **spec))
        p['image'] = 'olymphost/p%d:b1' % pid
        self.docker.images_[p['image']] = {}
        self.agent.runtime.start(p)
        self.agent.runtime.set_status(p, 'running')
        return p

    def write(self, volume, mb):
        folder = os.path.join(self.agent.settings.volumes_dir, volume, '_data')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'f%d' % len(os.listdir(folder))), 'wb') as f:
            f.write(b'x' * mb * 1024 * 1024)

    def test_anonymous_volumes_count(self):
        p = self.running(1, limits={'memory_mb': 256, 'cpus': 0.5, 'disk_mb': 5})
        self.docker.containers_[container_name(1)]['anonymous'] = ['abc123']
        self.docker.sizes_ = {container_name(1): 0}
        self.write('abc123', 6)
        self.monitor.scan_disk(self.clock())
        self.assertGreaterEqual(p['disk_mb'], 6)
        self.monitor.check_disk()
        self.assertEqual((p['status'], p['detail']), ('stopped', 'disk'))

    def test_almost_full_disk_stops_the_fastest_writer(self):
        quiet = self.running(1, limits={'memory_mb': 256, 'cpus': 0.5, 'disk_mb': None})
        writer = self.running(2, limits={'memory_mb': 256, 'cpus': 0.5, 'disk_mb': None})
        self.docker.sizes_ = {container_name(1): 0, container_name(2): 0}
        self.monitor.scan_disk(self.clock())
        self.docker.sizes_[container_name(2)] = 900 * 1024 * 1024
        self.agent.settings.min_free_gb = 10 ** 9
        self.clock.advance(60)
        self.monitor.minute()
        self.assertEqual((writer['status'], writer['detail']), ('stopped', 'disk'))
        self.assertEqual(quiet['status'], 'running')
        self.assertTrue(any(e['type'] == 'abuse' and e['project'] == 2 for e in fakes.drain(self.agent)))


class CrashTest(DiskTest):
    def test_a_container_that_stopped_by_itself(self):
        p = self.running(1)
        other = self.running(2)
        c = self.docker.containers_[container_name(1)]
        c['running'], c['exit_code'] = False, 137
        self.monitor.minute()
        self.assertEqual((p['status'], p['detail']), ('error', 'exited with code 137'))
        self.assertEqual(other['status'], 'running')
        code, _, body = self.agent.waker.respond('app1.oshsu.xyz', '/')
        self.assertEqual(code, 503)
        self.assertIn('Ошибка проекта', body.decode())

    def test_busy_project_is_left_alone(self):
        p = self.running(1)
        self.docker.containers_[container_name(1)]['running'] = False
        with self.agent.runtime.locks[1]:
            done = []
            import threading
            t = threading.Thread(target=lambda: (self.monitor.check_crashed([p]), done.append(1)))
            t.start()
            t.join(5)
        self.assertEqual(done, [1])
        self.assertEqual(p['status'], 'running')


class BuildLimitsTest(BuilderTest):
    def test_huge_image_refused(self):
        self.docker.image_sizes['olymphost/p1:b20'] = 5000 * 1024 * 1024
        self.builder.submit(self.job(20, commit=self.sha))
        self.run_all()
        final = self.builds()[-1]
        self.assertEqual(final['status'], 'failed')
        self.assertIn('the image is 5000 MB', final['error'])
        self.assertIn(('rmi', 'olymphost/p1:b20'), self.docker.calls)
        self.assertNotIn(container_name(1), self.docker.containers_)

    def test_no_build_on_a_full_disk(self):
        self.agent.settings.min_free_gb = 10 ** 9
        self.builder.submit(self.job(21, commit=self.sha))
        self.run_all()
        final = self.builds()[-1]
        self.assertEqual(final['status'], 'failed')
        self.assertIn('not enough disk space', final['error'])
        self.assertFalse(any(c[0] == 'build' for c in self.docker.calls))

    def test_build_watches_the_disk_and_hardens_the_builder(self):
        self.builder.submit(self.job(22, commit=self.sha))
        self.run_all()
        self.assertEqual(self.builds()[-1]['status'], 'success')
        self.assertIsNotNone(self.docker.low_disk_seen)
        self.assertFalse(self.docker.low_disk_seen())
        self.assertIn(('harden builder', 'olymphost', self.agent.settings.builder_pids), self.docker.calls)


class RedactTest(unittest.TestCase):
    def test_inside_of_the_platform_hidden(self):
        cases = {
            'lookup pypi.org on 10.20.30.1:53: no such host': 'lookup pypi.org on ***:53: no such host',
            'dial 172.30.0.3:8090 and 100.101.102.103:22 and 192.168.5.20': 'dial ***:8090 and ***:22 and ***',
            'fatal: https://x-access-token:ghs_AbCdEfGhIjKlMnOpQrStUv12@github.com/a/b':
                'fatal: https://x-access-token:***@github.com/a/b',
            'token ghs_AbCdEfGhIjKlMnOpQrStUv12 left': 'token *** left',
            'open /tmp/olymphost/b12/src/app.py': 'open /app.py',
            'mount /var/lib/docker/overlay2/x/merged failed': 'mount *** failed',
            'see /secrets/postgres_password': 'see ***',
            'projects.tail000000.ts.net': '***',
        }
        for raw, clean in cases.items():
            self.assertEqual(redact.text(raw), clean, raw)

    def test_the_projects_own_text_stays(self):
        for keep in ('GET /state/12 200', 'https://olymp.oshsu.kg/', 'pip 24.0.1.2', 'server 8.8.8.8:53',
                     'app on 0.0.0.0:8080', 'v1.2.3.4'):
            self.assertEqual(redact.text(keep), keep)

    def test_every_event_is_cleaned(self):
        agent, _, _ = fakes.make_agent()
        agent.events.add({'type': 'build', 'build': 1, 'status': 'building', 'log': 'at 10.0.0.5\n'})
        agent.events.add({'type': 'state', 'project': 1, 'status': 'error', 'detail': 'no route to 10.0.0.5'})
        agent.events.add({'type': 'logs', 'project': 1, 'lines': 'connect 172.30.0.4:5432\n'})
        agent.events.add({'type': 'ack', 'id': 3, 'ok': False, 'error': 'agent at 10.20.30.40'})
        text = repr(agent.events.take())
        self.assertNotIn('10.0.0.5', text)
        self.assertNotIn('172.30.0.4', text)
        self.assertNotIn('10.20.30.40', text)


class PagesTest(unittest.TestCase):
    def test_no_page_says_more(self):
        for kind, (code, ru, ky, reload) in waker.PAGES.items():
            self.assertNotIn(code, (500, 502, 504), kind)
            status, body, _ = waker.page(kind)
            text = body.decode()
            for word in ('olymphost', 'python', 'traefik', 'docker', '172.', '10.', 'nginx'):
                self.assertNotIn(word, text.lower(), kind)

    def test_container_down(self):
        agent, _, _ = fakes.make_agent()
        p = agent.runtime.ensure(1, fakes.spec(1))
        p['status'], p['image'] = 'running', 'img'
        code, headers, body = agent.waker.respond('app1.oshsu.xyz', '/.olymphost/unavailable')
        self.assertEqual(code, 503)
        self.assertIn('временно недоступен', body.decode())
        self.assertEqual(headers['Retry-After'], '10')


if __name__ == '__main__':
    unittest.main()
