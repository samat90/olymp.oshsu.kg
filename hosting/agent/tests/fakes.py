"""Stand-ins for docker and the clock in the agent's unit tests."""
import atexit
import logging
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from olymphost.settings import Settings  # noqa: E402

logging.disable(logging.CRITICAL)


def tempdir(prefix='olymphost-test-'):
    """A scratch folder removed when the tests end."""
    path = tempfile.mkdtemp(prefix=prefix)
    atexit.register(shutil.rmtree, path, True)
    return path


class Clock:
    def __init__(self, now=1767000000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeDocker:
    """Containers, images and volumes in dictionaries; every call is written to `calls`."""

    def __init__(self):
        self.calls = []
        self.containers_ = {}     # name -> {"running", "image", "env", "mounts", "limits", "exit_code", "oom"}
        self.images_ = {}         # tag -> labels
        self.volumes = set()
        self.build_result = ''
        self.build_output = ['#1 building\n', '#2 done\n']
        self.start_fails = set()  # images whose containers exit at once
        self.exec_results = []    # (rc, out, err) answered in order; default (0, b'', b'')
        self.exec_calls = []
        self.stats_ = {}
        self.sizes_ = {}
        self.logs_text = ''
        self.ports = {}
        self.image_envs = {}      # tag -> names the image sets
        self.image_sizes = {}
        self.low_disk_seen = None

    def available(self):
        return '29.0'

    def container(self, name):
        c = self.containers_.get(name)
        if c is None:
            return None
        return {'running': c['running'], 'status': 'running' if c['running'] else 'exited',
                'exit_code': c.get('exit_code', 0), 'started': '', 'image': c['image'], 'oom': c.get('oom', False)}

    def containers(self, prefix):
        return {n: c['running'] for n, c in self.containers_.items() if n.startswith(prefix)}

    def run_container(self, name, image, env, mounts, network, memory_mb=None, cpus=None, pids=512, dns=(),
                      labels=None, hostname=None, entrypoint=None, command=()):
        self.calls.append(('run', name, image))
        if name in self.containers_:
            raise AssertionError('container %s exists' % name)
        running = image not in self.start_fails
        self.containers_[name] = {'running': running, 'image': image, 'env': dict(env), 'mounts': list(mounts),
                                  'limits': (memory_mb, cpus, pids), 'network': network, 'dns': tuple(dns),
                                  'exit_code': 0 if running else 1}

    def start(self, name):
        self.calls.append(('start', name))
        c = self.containers_[name]
        c['running'] = c['image'] not in self.start_fails

    def stop(self, name, timeout=10):
        self.calls.append(('stop', name))
        if name in self.containers_:
            self.containers_[name]['running'] = False

    def remove(self, name):
        self.calls.append(('rm', name))
        self.containers_.pop(name, None)

    def logs(self, name, since=None, tail=None):
        self.calls.append(('logs', name, since, tail))
        return self.logs_text

    def stats(self, names):
        return {n: self.stats_.get(n, (0.0, 0)) for n in names}

    def sizes(self, prefix):
        return dict(self.sizes_)

    def exec(self, name, command, input=None, env=None, timeout=600):
        self.exec_calls.append((name, list(command), input))
        if self.exec_results:
            return self.exec_results.pop(0)
        return 0, b'', b''

    def exec_to_file(self, name, command, path, timeout=3600):
        self.exec_calls.append((name, list(command), None))
        with open(path, 'wb') as f:
            f.write(b'dump of ' + name.encode())

    def exec_from_file(self, name, command, path, timeout=3600):
        with open(path, 'rb') as f:
            self.exec_calls.append((name, list(command), f.read()))

    def volume_create(self, name, labels=None):
        self.calls.append(('volume', name))
        self.volumes.add(name)

    def volume_remove(self, name):
        self.calls.append(('volume rm', name))
        self.volumes.discard(name)

    def volume_exists(self, name):
        return name in self.volumes

    def volume_to_file(self, volume, path, image, timeout=3600):
        with open(path, 'wb') as f:
            f.write(b'tar of ' + volume.encode())

    def file_to_volume(self, path, volume, image, timeout=3600):
        self.calls.append(('untar', volume, read(path, 'rb')))

    def image_exists(self, tag):
        return tag in self.images_

    def image_ports(self, tag):
        return self.ports.get(tag, [8080])

    def image_config(self, tag):
        return {'env': set(self.image_envs.get(tag, ())),
                'labels': {k: str(v) for k, v in (self.images_.get(tag) or {}).items()}}

    def remove_image(self, tag):
        self.calls.append(('rmi', tag))
        self.images_.pop(tag, None)

    def images(self, label):
        key, _, value = label.partition('=')
        return [t for t, labels in self.images_.items() if key in labels and (not value or
                                                                              str(labels[key]) == value)]

    def prune_dangling(self):
        self.calls.append(('prune',))

    def builder_prune_all(self, name):
        self.calls.append(('builder_prune_all', name))

    def prune_anonymous_volumes(self):
        self.calls.append(('prune_volumes',))

    def builder_prune_stale(self, name, hours=24):
        self.calls.append(('builder_prune_stale', name))

    def ensure_builder(self, *args, **kwargs):
        self.calls.append(('builder',))

    def harden_builder(self, name, pids=4096):
        self.calls.append(('harden builder', name, pids))

    def volumes_of(self, name):
        c = self.containers_.get(name)
        return [src for src, _ in c.get('mounts') or ()] + list(c.get('anonymous') or ()) if c else []

    def image_size(self, tag):
        return self.image_sizes.get(tag, 100 * 1024 * 1024)

    def builder_prune(self, name, keep_gb):
        self.calls.append(('builder prune', name, keep_gb))

    def build(self, context, dockerfile, tag, builder='', contexts=None, args=None, labels=None, timeout=900,
              output=None, cancel=None, env=None, low_disk=None):
        self.low_disk_seen = low_disk
        self.calls.append(('build', tag, dockerfile, dict(contexts or {}), dict(args or {})))
        self.last_build = {'context': context, 'dockerfile': read(dockerfile), 'tag': tag,
                           'contexts': dict(contexts or {}), 'args': dict(args or {})}
        for line in self.build_output:
            if output:
                output(line)
        if cancel is not None and cancel.is_set():
            return 'cancelled'
        if not self.build_result:
            self.images_[tag] = {k: v for k, v in (labels or {}).items()}
        return self.build_result


def settings(root=None):
    root = root or tempdir()
    s = Settings()
    s.state_dir = os.path.join(root, 'state')
    s.backups_dir = os.path.join(root, 'backups')
    s.dynamic_dir = os.path.join(root, 'dynamic')
    s.access_log = os.path.join(root, 'logs', 'access.log')
    s.secrets_dir = '/secrets'
    s.volumes_dir = os.path.join(root, 'volumes')
    s.work_dir = os.path.join(root, 'work')
    s.dns = ('1.1.1.1',)
    s.builder = 'olymphost'
    s.test_mode = True
    s.route_delay = 0
    s.min_free_gb = s.min_free_percent = 0
    for path in (s.state_dir, s.backups_dir, s.dynamic_dir, os.path.dirname(s.access_log), s.volumes_dir):
        os.makedirs(path, exist_ok=True)
    return s


def spec(pid=1, **extra):
    data = {'project': pid, 'slug': 'app%d' % pid, 'kind': 'web', 'stack': 'auto',
            'hosts': ['app%d.oshsu.xyz' % pid], 'repo': 'me/app', 'clone_url': '', 'branch': 'main', 'commit': '',
            'root_dir': '', 'env': {}, 'limits': {'memory_mb': 512, 'cpus': 0.5, 'disk_mb': 1024},
            'always_on': False, 'blocked': False, 'build_minutes': 15, 'database': 'postgres'}
    data.update(extra)
    return data


def read(path, mode='r'):
    with open(path, mode) as f:
        return f.read()


class FakeSite:
    """Answers sync requests from a list; records what the agent sent."""

    def __init__(self):
        self.sent = []
        self.answers = []
        self.pair_status = 'active'
        self.urls = []

    def set_urls(self, urls):
        self.urls = list(urls)

    def pair(self, info):
        return self.pair_status

    def sync(self, events):
        self.sent.extend(events)
        if self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return {'commands': [], 'watch': [], 'config': None, 'next': 3}


def make_agent(root=None, clock=None):
    from olymphost.agent import Agent
    s = settings(root)
    docker = FakeDocker()
    site = FakeSite()
    agent = Agent(s, docker=docker, site=site, clock=clock or Clock())
    agent.runtime.probe = lambda host, port: True
    return agent, docker, site


def drain(agent):
    """Every event waiting, oldest first."""
    found = []
    while True:
        batch = agent.events.take()
        if not batch:
            return found
        found.extend(batch)
