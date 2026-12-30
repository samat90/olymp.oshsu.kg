"""The agent: pairing, the sync loop with the site and the commands it hands out."""
import logging
import os
import platform
import socket
import threading
import time
from collections import defaultdict, deque

from . import VERSION, protocol, templates
from .backups import Backups
from .builder import Builder
from .databases import Databases, DatabaseError
from .docker import Docker, DockerError
from .events import EventQueue
from .monitor import LogWatch, Monitor
from .runtime import Runtime, container_name
from .site import Refused, SiteClient, SiteError
from .state import Store
from .waker import Waker

log = logging.getLogger('olymphost.agent')

PAIR_SECONDS = 60
MIN_SYNC = 1
MAX_SYNC = 60


class ProjectQueues:
    """Commands of one project run one after another, in their order; different projects run side by side."""

    def __init__(self, handler):
        self.handler = handler
        self.lock = threading.Lock()
        self.queues = defaultdict(deque)
        self.running = set()

    def put(self, key, command):
        with self.lock:
            self.queues[key].append(command)
            if key in self.running:
                return
            self.running.add(key)
        threading.Thread(target=self._work, args=(key,), name='project-%s' % key, daemon=True).start()

    def _work(self, key):
        while True:
            with self.lock:
                if not self.queues[key]:
                    self.running.discard(key)
                    del self.queues[key]
                    return
                command = self.queues[key].popleft()
            try:
                self.handler(command)
            except Exception:
                log.exception('command %s', command.get('id'))

    def idle(self):
        with self.lock:
            return not self.running


class Agent:
    def __init__(self, settings, docker=None, site=None, clock=time.time):
        self.settings = settings
        self.clock = clock
        self.store = Store(settings.state_dir)
        self.docker = docker or Docker()
        self.events = EventQueue()
        self.dbs = Databases(self.docker, settings)
        self.runtime = Runtime(settings, self.store, self.docker, self.dbs, self.events, clock=clock)
        self.backups = Backups(settings, self.store, self.docker, self.dbs, self.runtime, self.events, clock=clock)
        self.runtime.backups = self.backups
        self.builder = Builder(settings, self.store, self.docker, self.runtime, self.events, self.ack)
        self.backups.busy = self.builder.busy
        self.monitor = Monitor(settings, self.store, self.docker, self.runtime, self.backups, self.events, clock)
        self.logwatch = LogWatch(self.docker, self.runtime, self.events)
        self.key = self.store.agent['key']
        self.fingerprint = protocol.fingerprint(self.key)
        urls = self.store.config.get('site_urls') or list(settings.site_urls)
        self.site = site or SiteClient(self.store.agent['id'], self.key, urls)
        self.waker = Waker(self.runtime, self.store, self.fingerprint, settings.waker_port)
        self.queues = ProjectQueues(self.handle)
        self.in_progress = set()
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.interval = 3

    # --- acknowledgements ---
    def ack(self, command_id, ok, error=''):
        with self.lock:
            self.in_progress.discard(command_id)
        self.store.mark_done(command_id, ok, error)
        self.events.add({'type': 'ack', 'id': command_id, 'ok': bool(ok), 'error': (error or '')[:300]})

    # --- commands ---
    def receive(self, commands):
        """Commands of a sync answer: done ones are acknowledged again, running ones ignored."""
        for command in commands or []:
            if not isinstance(command, dict) or 'id' not in command:
                continue
            cid = command['id']
            done = self.store.done(cid)
            if done is not None:
                self.events.add({'type': 'ack', 'id': cid, 'ok': done[0], 'error': done[1]})
                continue
            with self.lock:
                if cid in self.in_progress:
                    continue
                self.in_progress.add(cid)
            kind = command.get('kind')
            if kind not in protocol.COMMANDS:
                self.ack(cid, False, 'unknown command')
            elif kind == 'deploy':
                self.deploy(command)
            elif kind == 'cancel':
                found = self.builder.cancel(command.get('build'))
                self.ack(cid, True, '' if found else 'not found')
            elif kind == 'config':
                self.apply_config(command.get('config') or {})
                self.ack(cid, True)
            elif command.get('project') is None:
                self.ack(cid, False, 'no project')
            else:
                self.queues.put(int(command['project']), command)

    def deploy(self, command):
        spec = command.get('spec') or {}
        pid = command.get('project') or spec.get('project')
        if pid is None or command.get('build') is None:
            self.ack(command['id'], False, 'no project or build')
            return
        spec['project'] = int(pid)
        self.builder.submit({'build': command['build'], 'project': int(pid), 'spec': spec, 'ack': None})
        self.ack(command['id'], True)

    def apply_config(self, config):
        merged = self.store.set_config({k: v for k, v in config.items() if k in (
            'domain', 'old_domain', 'sleep_minutes', 'max_awake', 'rate_limit', 'site_urls')})
        self.site.set_urls(merged.get('site_urls') or list(self.settings.site_urls))
        self.runtime.refresh_routes()

    def handle(self, command):
        """One command of a project (in that project's queue)."""
        cid, kind = command['id'], command['kind']
        pid = int(command['project'])
        try:
            error = getattr(self, 'do_' + kind)(pid, command)
        except (DockerError, DatabaseError, OSError) as e:
            error = str(e)[:300] or kind + ' failed'
        if error is None:
            return
        self.ack(cid, not error, error)

    def _project(self, pid, command):
        spec = command.get('spec')
        p = self.runtime.ensure(pid, dict(spec, project=pid) if spec else None)
        return p

    def do_apply(self, pid, command):
        p = self._project(pid, command)
        spec = p['spec']
        with self.runtime.locks[pid]:
            if spec.get('blocked'):
                if p['status'] not in ('archived',):
                    self.runtime.stop(p, 'blocked')
                return ''
            if p['status'] == 'blocked':
                self.runtime.set_status(p, 'sleeping' if p.get('image') else 'new')
            if p['status'] == 'running':
                reason = self.runtime.start(p, recreate=True)
                if reason:
                    self.runtime.stop(p, 'error', reason)
                    return reason
            elif p['status'] in ('sleeping', 'stopped', 'error') and p.get('image'):
                self.docker.remove(container_name(pid))
                if spec.get('always_on') and p['status'] == 'sleeping':
                    self.runtime.wake(p, visitor=False)
            self.runtime.save(p)
            self.runtime.refresh_routes()
        return ''

    def do_start(self, pid, command):
        p = self._project(pid, command)
        if (p.get('spec') or {}).get('blocked') or p['status'] == 'blocked':
            return 'blocked'
        if p['status'] == 'archived':
            return 'archived'
        with self.runtime.locks[pid]:
            if p['status'] == 'running':
                return ''
            self.runtime.make_room(pid)
            reason = self.runtime.start(p)
            if reason:
                self.runtime.stop(p, 'error', reason)
                return reason
            self.runtime.set_status(p, 'running')
        return ''

    def do_stop(self, pid, command):
        p = self._project(pid, command)
        if p['status'] in ('archived', 'blocked'):
            return ''
        self.runtime.stop(p, 'stopped')
        return ''

    def do_restart(self, pid, command):
        p = self._project(pid, command)
        if (p.get('spec') or {}).get('blocked') or p['status'] in ('blocked', 'archived'):
            return p['status']
        with self.runtime.locks[pid]:
            self.runtime.make_room(pid)
            self.docker.stop(container_name(pid))
            reason = self.runtime.start(p, recreate=True)
            if reason:
                self.runtime.stop(p, 'error', reason)
                return reason
            self.runtime.set_status(p, 'running')
        return ''

    def do_delete(self, pid, command):
        p = self.runtime.get(pid)
        self.builder.drop_project(pid)
        if p is None:
            # Nothing kept about it; whatever is left with its name goes anyway.
            for engine in ('postgres', 'mariadb'):
                try:
                    self.dbs.drop({'engine': engine, 'name': 'p%d' % pid})
                except DatabaseError:
                    pass
            self.backups.remove_everything({'id': pid, 'db': None, 'images': []})
            return ''
        with self.runtime.locks[pid]:
            self.backups.remove_everything(p)
            self.runtime.forget(pid)
        return ''

    def do_archive(self, pid, command):
        p = self.runtime.get(pid)
        if p is None:
            return 'unknown project'
        if p['status'] == 'archived':
            return ''
        self.builder.drop_project(pid)
        self.backups.archive(p)
        return ''

    def do_unarchive(self, pid, command):
        p = self._project(pid, command)
        if p['status'] != 'archived':
            return ''
        self.builder.submit({'build': None, 'project': pid, 'spec': p['spec'] if not command.get('spec') else
                             dict(command['spec'], project=pid), 'ack': command['id'], 'unarchive': True})
        return None  # acknowledged by the builder when it is done

    def do_backup(self, pid, command):
        p = self.runtime.get(pid)
        if p is None:
            return 'unknown project'
        done = self.backups.backup(p)
        if done is None:
            return 'nothing to back up'
        return '' if done else 'backup failed'

    def do_restore_db(self, pid, command):
        p = self.runtime.get(pid)
        if p is None:
            return 'unknown project'
        return self.backups.restore(p)

    def do_rollback(self, pid, command):
        p = self._project(pid, command)
        image = command.get('image') or ''
        if not image or not self.docker.image_exists(image):
            return 'image gone'
        port = 8080
        for entry in p.get('images') or []:
            if entry.get('image') == image:
                port = entry.get('port') or 8080
        reason = self.runtime.deploy(p, image, command.get('build'), port)
        if reason:
            return reason.split('\n')[0][:300]
        self.runtime.remember_image(p, command.get('build'), image, port)
        return ''

    # --- the loops ---
    def info(self):
        return {'hostname': socket.gethostname(), 'docker': self.docker.available(),
                'python': platform.python_version(), 'fingerprint': self.fingerprint}

    def pair(self):
        """Asks the site until the owner allows this agent."""
        while not self.stop_event.is_set():
            try:
                status = self.site.pair(self.info())
            except SiteError as e:
                log.warning('pairing: %s', e)
                status = 'error'
            if status == 'active':
                self.store.agent['paired'] = True
                self.store.save_agent()
                log.info('allowed by the site')
                return True
            if status != 'error':
                log.info('waiting for the site to allow this agent, fingerprint %s (%s)', self.fingerprint, status)
            self.stop_event.wait(PAIR_SECONDS if status != 'revoked' else 5 * PAIR_SECONDS)
        return False

    def sync_once(self):
        batch = self.events.take()
        try:
            answer = self.site.sync(batch)
        except Exception:
            self.events.give_back(batch)
            raise
        if answer.get('config'):
            self.apply_config(answer['config'])
        self.logwatch.set(answer.get('watch') or [])
        self.receive(answer.get('commands'))
        try:
            self.interval = min(max(float(answer.get('next') or 3), MIN_SYNC), MAX_SYNC)
        except (TypeError, ValueError):
            self.interval = 3
        return answer

    def sync_loop(self):
        failures = 0
        while not self.stop_event.is_set():
            started = time.monotonic()
            try:
                self.sync_once()
                failures = 0
                wait = self.interval
            except Refused as e:
                log.warning('the site refused the key: %s', e)
                self.store.agent['paired'] = False
                self.store.save_agent()
                if not self.pair():
                    return
                continue
            except SiteError as e:
                failures += 1
                if failures in (1, 10) or failures % 100 == 0:
                    log.warning('sync: %s', e)
                wait = min(5 * failures, 60)
            # News (a finished step, new log text) goes at once, but not more than once a second.
            self.events.news.wait(max(wait - (time.monotonic() - started), 0))
            spent = time.monotonic() - started
            if spent < MIN_SYNC:
                self.stop_event.wait(MIN_SYNC - spent)

    def prepare_builder(self):
        if not self.settings.builder:
            return
        config = ca = None
        if self.settings.extra_ca and os.path.isfile(self.settings.extra_ca):
            ca = self.settings.extra_ca
            config = os.path.join(self.settings.state_dir, 'buildkitd.toml')
            with open(config, 'w') as f:
                for registry in ('docker.io', 'registry-1.docker.io', 'ghcr.io'):
                    f.write('[registry."%s"]\n  ca = ["%s"]\n' % (registry, self.settings.extra_ca))
        try:
            self.docker.ensure_builder(self.settings.builder, self.settings.network, self.settings.builder_image,
                                       self.settings.builder_memory, self.settings.builder_cpus, config, ca,
                                       pids=self.settings.builder_pids)
        except DockerError as e:
            log.error('build container not ready: %s', e)

    def trust_extra_ca(self):
        """The extra certificates count for the agent itself as well: its requests, git and the docker CLI (which
        fetches the registry tokens for the builds)."""
        if not (self.settings.extra_ca and os.path.isfile(self.settings.extra_ca)):
            return
        bundle = os.path.join(self.settings.state_dir, 'ca-bundle.pem')
        templates._write_ca(self.settings.extra_ca, bundle)
        os.environ['SSL_CERT_FILE'] = bundle
        os.environ['GIT_SSL_CAINFO'] = bundle

    def run(self):
        log.info('olymphost %s, agent %s, fingerprint %s', VERSION, self.store.agent['id'], self.fingerprint)
        self.trust_extra_ca()
        while not self.docker.available():
            log.warning('docker is not available, waiting')
            if self.stop_event.wait(10):
                return
        os.makedirs(self.settings.work_dir, exist_ok=True)
        self.waker.start()
        self.prepare_builder()
        self.runtime.resync()
        try:
            self.backups.prune_when_empty()
        except Exception:
            log.exception('clean-up at start')
        self.builder.start()
        threading.Thread(target=self.monitor.loop, args=(self.stop_event,), name='monitor', daemon=True).start()
        threading.Thread(target=self.logwatch.loop, args=(self.stop_event,), name='logs', daemon=True).start()
        if not self.store.agent.get('paired'):
            if not self.pair():
                return
        self.sync_loop()

    def shutdown(self):
        self.stop_event.set()
        self.events.news.set()
        self.waker.stop()
