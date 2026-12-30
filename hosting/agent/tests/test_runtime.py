import json
import os
import unittest

import fakes
from olymphost.runtime import container_name


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.clock = fakes.Clock()
        self.agent, self.docker, self.site = fakes.make_agent(clock=self.clock)
        self.runtime = self.agent.runtime

    def project(self, pid=1, status='sleeping', image='olymphost/p1:b1', **spec):
        p = self.runtime.ensure(pid, fakes.spec(pid, **spec))
        p['image'] = image.replace('p1', 'p%d' % pid) if image else ''
        p['status'] = status
        if image:
            self.docker.images_[p['image']] = {'olymphost.project': pid}
        return p

    def routes(self):
        with open(os.path.join(self.agent.settings.dynamic_dir, 'routes.yml')) as f:
            return json.load(f)['http']['routers']

    def test_env(self):
        p = self.project(env={'SECRET': 'x', 'DB_DATABASE': 'mine'}, database='postgres')
        self.docker.images_[p['image']]['olymphost.db'] = 'postgres'
        self.runtime.prepare(p)
        env = self.runtime.env(p, p['image'])
        self.assertEqual(env['PORT'], '8080')
        self.assertEqual(env['OLYMP_HOST'], 'app1.oshsu.xyz')
        self.assertEqual(env['OLYMP_URL'], 'https://app1.oshsu.xyz/')
        self.assertEqual(env['SECRET'], 'x')
        self.assertEqual(env['DB_NAME'], 'p1')
        self.assertEqual(env['DB_HOST'], 'olymphost-postgres')
        self.assertEqual(env['DB_DATABASE'], 'mine')       # the user's own value stays
        self.assertEqual(env['DB_CONNECTION'], 'pgsql')
        self.assertTrue(env['DATABASE_URL'].startswith('postgresql://p1:'))
        self.assertTrue(env['DATABASE_URL'].endswith('@olymphost-postgres:5432/p1'))
        self.assertEqual((env['PGHOST'], env['PGDATABASE'], env['PGUSER']), ('olymphost-postgres', 'p1', 'p1'))

    def test_no_database_url_without_a_driver(self):
        p = self.project(status='new', database='postgres')
        self.assertEqual(self.runtime.start(p), '')
        env = self.docker.containers_[container_name(1)]['env']
        self.assertNotIn('DATABASE_URL', env)              # their getenv('DATABASE_URL', 'sqlite:...') keeps SQLite
        self.assertEqual(env['PGDATABASE'], 'p1')
        self.docker.images_[p['image']]['olymphost.db'] = 'mysql'      # a driver for another server
        self.assertNotIn('DATABASE_URL', self.runtime.env(p, p['image']))

    def test_the_image_keeps_its_own_database(self):
        p = self.project(status='new', database='postgres')
        self.docker.images_[p['image']]['olymphost.db'] = 'postgres'
        self.docker.image_envs[p['image']] = {'DATABASE_URL', 'PATH'}
        self.assertEqual(self.runtime.start(p), '')
        env = self.docker.containers_[container_name(1)]['env']
        self.assertNotIn('DATABASE_URL', env)              # sqlite from their Dockerfile stays
        self.assertEqual(env['DB_NAME'], 'p1')
        self.assertEqual(env['PORT'], '8080')

    def test_container_settings(self):
        p = self.project(status='new', limits={'memory_mb': 256, 'cpus': 0.5, 'disk_mb': 100})
        p['stack'] = 'flask'
        self.assertEqual(self.runtime.start(p), '')
        c = self.docker.containers_[container_name(1)]
        self.assertEqual(c['limits'], (256, 0.5, 512))
        self.assertEqual(c['network'], 'olymphost-hosting')
        self.assertEqual(c['mounts'], [('olymphost-data-1', '/app/data'), ('olymphost-data-1', '/data'),
                                       ('olymphost-data-1', '/app/instance')])
        self.assertIn('olymphost-data-1', self.docker.volumes)
        self.assertEqual(c['dns'], ('1.1.1.1',))

    def test_no_limits_for_the_owner(self):
        p = self.project(status='new', limits={'memory_mb': None, 'cpus': None, 'disk_mb': None})
        self.runtime.start(p)
        self.assertEqual(self.docker.containers_[container_name(1)]['limits'][:2], (None, None))

    def test_deploy_success_and_routes(self):
        p = self.project(status='new', image='')
        self.docker.images_['olymphost/p1:b2'] = {}
        self.assertEqual(self.runtime.deploy(p, 'olymphost/p1:b2', 2, 8080), '')
        self.assertEqual(p['status'], 'running')
        self.assertIn('p1', self.routes())
        self.assertIn('Host(`app1.oshsu.xyz`)', self.routes()['p1']['rule'])
        states = [e for e in fakes.drain(self.agent) if e['type'] == 'state']
        self.assertEqual(states[-1], {'type': 'state', 'project': 1, 'status': 'running', 'detail': ''})

    def test_deploy_failure_keeps_the_old_one(self):
        p = self.project(status='running')
        self.runtime.start(p)
        self.docker.start_fails.add('olymphost/p1:b2')
        self.docker.logs_text = 'Traceback: boom\n'
        reason = self.runtime.deploy(p, 'olymphost/p1:b2', 2, 8080)
        self.assertIn('exited with code 1', reason)
        self.assertIn('boom', reason)
        self.assertEqual(p['image'], 'olymphost/p1:b1')
        self.assertEqual(p['status'], 'running')
        self.assertEqual(self.docker.containers_[container_name(1)]['image'], 'olymphost/p1:b1')
        self.assertTrue(self.docker.containers_[container_name(1)]['running'])

    def test_deploy_failure_of_a_new_project(self):
        p = self.project(status='new', image='')
        self.docker.start_fails.add('olymphost/p1:b2')
        self.assertTrue(self.runtime.deploy(p, 'olymphost/p1:b2', 2, 8080))
        self.assertEqual(p['status'], 'error')
        self.assertNotIn('p1', self.routes())

    def test_deploy_of_a_blocked_project_does_not_run(self):
        p = self.project(status='blocked', blocked=True)
        self.assertEqual(self.runtime.deploy(p, 'olymphost/p1:b2', 2, 8080), '')
        self.assertEqual(p['status'], 'blocked')
        self.assertNotIn(container_name(1), [n for n, c in self.docker.containers_.items() if c['running']])

    def test_sleep_and_wake(self):
        p = self.project(status='running')
        self.runtime.start(p)
        self.runtime.sleep(p)
        self.assertEqual(p['status'], 'sleeping')
        self.assertNotIn('p1', self.routes())
        self.assertFalse(self.docker.containers_[container_name(1)]['running'])
        self.assertTrue(self.runtime.wake(p))
        for t in __import__('threading').enumerate():
            if t.name == 'wake-1':
                t.join(5)
        self.assertEqual(p['status'], 'running')
        self.assertIn('p1', self.routes())
        kinds = [e['type'] for e in fakes.drain(self.agent)]
        self.assertIn('visit', kinds)

    def test_max_awake(self):
        self.agent.store.set_config({'max_awake': 2})
        a = self.project(1, status='running')
        b = self.project(2, status='running', always_on=True)
        c = self.project(3, status='sleeping')
        for p in (a, b):
            self.runtime.start(p)
        a['last_visit'], b['last_visit'] = 100, 50
        fakes.drain(self.agent)
        self.runtime.make_room(3)
        self.assertEqual(a['status'], 'sleeping')        # b is always on
        self.assertEqual(a['detail'], 'limit')
        self.assertEqual(b['status'], 'running')
        events = [e for e in fakes.drain(self.agent) if e['type'] == 'state']
        self.assertEqual(events, [{'type': 'state', 'project': 1, 'status': 'sleeping', 'detail': 'limit'}])
        self.assertEqual(c['status'], 'sleeping')

    def test_reported_status_while_building(self):
        p = self.project(status='running')
        fakes.drain(self.agent)
        self.runtime.set_activity(p, 'building')
        self.runtime.set_activity(p, None)
        states = [e['status'] for e in fakes.drain(self.agent)]
        self.assertEqual(states, ['building', 'running'])

    def test_by_host(self):
        p = self.project(hosts=['App1.oshsu.xyz', 'my.example.com'])
        self.assertIs(self.runtime.by_host('my.example.com:443'), p)
        self.assertIs(self.runtime.by_host('app1.oshsu.xyz'), p)
        self.assertIsNone(self.runtime.by_host('x.oshsu.xyz'))

    def test_resync(self):
        a = self.project(1, status='running')
        b = self.project(2, status='running', always_on=True)
        c = self.project(3, status='blocked', blocked=True)
        self.runtime.start(a)
        self.docker.containers_[container_name(3)] = {'running': True, 'image': 'x'}
        for p in (a, b, c):
            self.runtime.save(p)
        fakes.drain(self.agent)
        self.runtime.resync()
        for t in __import__('threading').enumerate():
            if t.name.startswith('wake-'):
                t.join(5)
        self.assertEqual(a['status'], 'running')
        self.assertEqual(b['status'], 'running')          # woken again, it is always on
        self.assertEqual(c['status'], 'blocked')
        self.assertFalse(self.docker.containers_[container_name(3)]['running'])
        states = {e['project'] for e in fakes.drain(self.agent) if e['type'] == 'state'}
        self.assertEqual(states, {1, 2, 3})

    def test_state_files_have_no_token(self):
        p = self.project(clone_url='https://x-access-token:secret@github.com/me/app.git')
        self.runtime.save(p)
        text = fakes.read(self.agent.store.project_path(1))
        self.assertNotIn('secret', text)

    def test_remember_images_keeps_three(self):
        p = self.project(status='running', image='olymphost/p1:b5')
        for build in range(1, 6):
            tag = 'olymphost/p1:b%d' % build
            self.docker.images_[tag] = {}
            self.runtime.remember_image(p, build, tag, 8080)
        self.assertEqual([i['build'] for i in p['images']], [5, 4, 3])
        self.assertEqual(set(self.docker.images_), {'olymphost/p1:b5', 'olymphost/p1:b4', 'olymphost/p1:b3'})


if __name__ == '__main__':
    unittest.main()
