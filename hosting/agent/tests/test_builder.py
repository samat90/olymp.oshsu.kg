import os
import shutil
import subprocess
import tempfile
import threading
import unittest

import fakes
from olymphost import builder
from olymphost.runtime import container_name


def git_repo(files):
    root = tempfile.mkdtemp(prefix='olymphost-git-')
    for name, text in files.items():
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t',
               GIT_COMMITTER_EMAIL='t@t')
    for args in (['init', '-q', '-b', 'main'], ['add', '-A'], ['commit', '-q', '-m', 'First page'],
                 ['config', 'uploadpack.allowAnySHA1InWant', 'true']):
        subprocess.run(['git'] + args, cwd=root, check=True, env=env, capture_output=True)
    sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, check=True).stdout.decode()
    return root, sha.strip()


class MaskTest(unittest.TestCase):
    def test_mask(self):
        url = 'https://x-access-token:ghs_abc123@github.com/me/app.git'
        self.assertEqual(builder.token_of(url), 'ghs_abc123')
        text = 'fatal: unable to access %s: 403; token ghs_abc123' % url
        masked = builder.mask(text, 'ghs_abc123')
        self.assertNotIn('ghs_abc123', masked)
        self.assertIn('x-access-token:***@github.com', masked)

    def test_log_cap(self):
        q = fakes.FakeSite()  # noqa: F841
        events = __import__('olymphost.events', fromlist=['EventQueue']).EventQueue()
        log = builder.BuildLog(events, 7, 50)
        log.write('a' * 40)
        log.write('b' * 40)
        log.write('c' * 40)
        log.flush()
        text = ''.join(e['log'] for e in events.take())
        self.assertTrue(text.startswith('a' * 40 + 'b' * 10))
        self.assertIn('too long', text)
        self.assertNotIn('c', text.replace('the rest is not shown', ''))


class BuilderTest(unittest.TestCase):
    def setUp(self):
        self.agent, self.docker, self.site = fakes.make_agent()
        self.builder = self.agent.builder
        self.repo, self.sha = git_repo({'index.html': '<p>hi</p>'})

    def tearDown(self):
        shutil.rmtree(self.repo)

    def job(self, build, pid=1, **spec):
        data = fakes.spec(pid, clone_url='file://' + self.repo, **spec)
        return {'build': build, 'project': pid, 'spec': data, 'ack': None}

    def run_all(self):
        while self.builder.queue:
            job = self.builder.queue.pop(0)
            self.builder.current = job
            self.builder._persist()
            self.builder.run(job)
            self.builder.current = None
            self.builder._persist()
            self.builder._idle(job['project'])

    def builds(self):
        return [e for e in fakes.drain(self.agent) if e['type'] == 'build']

    def test_static_build_runs(self):
        self.builder.submit(self.job(10, commit=self.sha))
        self.run_all()
        events = self.builds()
        final = events[-1]
        self.assertEqual(final['status'], 'success', events)
        self.assertEqual(final['image'], 'olymphost/p1:b10')
        self.assertEqual(final['stack'], 'static')
        self.assertEqual(final['commit'], self.sha)
        self.assertEqual(final['message'], 'First page')
        log = ''.join(e['log'] for e in events)
        self.assertIn('==> stack: static', log)
        self.assertIn('#2 done', log)
        self.assertEqual(set(final), {'type', 'build', 'status', 'log', 'stack', 'image', 'error', 'commit',
                                      'message'})
        p = self.agent.runtime.get(1)
        self.assertEqual(p['status'], 'running')
        self.assertEqual(p['images'][0]['image'], 'olymphost/p1:b10')
        self.assertTrue(self.docker.containers_[container_name(1)]['running'])
        self.assertIn('olymphost', self.docker.last_build['contexts'])
        self.assertFalse(os.path.exists(os.path.join(self.agent.settings.work_dir, 'b10')))

    def test_branch_head(self):
        self.builder.submit(self.job(11))
        self.run_all()
        self.assertEqual(self.builds()[-1]['commit'], self.sha)

    def test_newer_deploy_cancels_queued(self):
        self.builder.submit(self.job(1))
        self.builder.submit(self.job(2))
        self.builder.submit(self.job(3, pid=2))
        self.assertEqual([j['build'] for j in self.builder.queue], [2, 3])
        cancelled = [e for e in self.builds() if e['status'] == 'cancelled']
        self.assertEqual([e['build'] for e in cancelled], [1])

    def test_cancel(self):
        self.builder.submit(self.job(1))
        self.assertTrue(self.builder.cancel(1))
        self.assertFalse(self.builder.cancel(99))
        self.assertEqual(self.builder.queue, [])
        self.assertEqual(self.builds()[-1]['status'], 'cancelled')
        self.assertIsNone(self.agent.runtime.get(1)['activity'])

    def test_cancel_running(self):
        job = self.job(5)
        self.builder.current = job
        self.assertTrue(self.builder.cancel(5))
        self.builder.run(job)
        self.assertEqual(self.builds()[-1]['status'], 'cancelled')

    def test_failed_build_keeps_old(self):
        self.builder.submit(self.job(1))
        self.run_all()
        self.docker.build_result = 'build failed'
        self.builder.submit(self.job(2))
        self.run_all()
        final = self.builds()[-1]
        self.assertEqual((final['status'], final['error']), ('failed', 'build failed'))
        p = self.agent.runtime.get(1)
        self.assertEqual(p['image'], 'olymphost/p1:b1')
        self.assertEqual(p['status'], 'running')

    def test_app_that_does_not_start(self):
        self.docker.start_fails.add('olymphost/p1:b1')
        self.docker.logs_text = 'ImportError: no module\n'
        self.builder.submit(self.job(1))
        self.run_all()
        events = self.builds()
        self.assertEqual(events[-1]['status'], 'failed')
        self.assertIn('did not start', events[-1]['error'])
        self.assertIn('ImportError', ''.join(e['log'] for e in events))
        self.assertEqual(self.agent.runtime.get(1)['status'], 'error')

    def test_bad_inputs(self):
        for spec in ({'branch': '--upload-pack=x'}, {'commit': 'zz'}, {'root_dir': '../etc'},
                     {'root_dir': 'missing'}):
            self.builder.submit(self.job(1, **spec))
            self.run_all()
            self.assertEqual(self.builds()[-1]['status'], 'failed', spec)
        self.agent.settings.test_mode = False
        self.builder.submit(self.job(2))
        self.run_all()
        self.assertEqual(self.builds()[-1]['error'], 'no access to the repository')

    def test_unknown_stack(self):
        shutil.rmtree(self.repo)
        self.repo, self.sha = git_repo({'README.md': 'x'})
        self.builder.submit(self.job(1))
        self.run_all()
        self.assertIn('stack not recognised', self.builds()[-1]['error'])

    def test_token_never_in_events(self):
        spec = fakes.spec(1, clone_url='https://x-access-token:ghs_secret@127.0.0.1:9/me/app.git')
        self.builder.submit({'build': 1, 'project': 1, 'spec': spec, 'ack': None})
        self.run_all()
        self.assertNotIn('ghs_secret', repr(self.site.sent) + repr(fakes.drain(self.agent)))
        # Kept only while the build waits; gone once it is done.
        self.assertNotIn('ghs_secret', fakes.read(self.agent.store.queue_path))
        self.assertEqual(oct(os.stat(self.agent.store.queue_path).st_mode & 0o777), '0o600')

    def test_queue_survives_restart(self):
        self.builder.submit(self.job(4))
        again = builder.Builder(self.agent.settings, self.agent.store, self.docker, self.agent.runtime,
                                self.agent.events, self.agent.ack)
        self.assertEqual([j['build'] for j in again.queue], [4])

    def test_pocketbase_without_repo(self):
        spec = fakes.spec(3, kind='app', stack='pocketbase', clone_url='', repo='', database='')
        with __import__('unittest.mock', fromlist=['patch']).patch(
                'olymphost.templates.pocketbase_version', return_value='0.30.0'):
            self.builder.submit({'build': 9, 'project': 3, 'spec': spec, 'ack': None})
            self.run_all()
        final = self.builds()[-1]
        self.assertEqual((final['status'], final['stack']), ('success', 'pocketbase'))
        self.assertIn('pocketbase_0.30.0', self.docker.last_build['dockerfile'])

    def test_thread_loop(self):
        self.builder.start()
        self.builder.submit(self.job(21))
        done = threading.Event()
        for _ in range(100):
            if any(e['type'] == 'build' and e['status'] == 'success' for e in self.agent.events.items):
                done.set()
                break
            threading.Event().wait(0.05)
        self.builder.stopping = True
        with self.builder.lock:
            self.builder.lock.notify_all()
        self.assertTrue(done.is_set())


if __name__ == '__main__':
    unittest.main()
