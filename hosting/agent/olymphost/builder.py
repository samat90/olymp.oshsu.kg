"""Builds, one at a time in the order they came: clone the commit, find the stack, make the Dockerfile, build the
image, run it. The log goes to the site about once a second."""
import logging
import os
import re
import shutil
import subprocess
import threading
import time

from . import detect, templates
from .monitor import disk_low
from .docker import DockerError

log = logging.getLogger('olymphost.builder')

BRANCH_RE = re.compile(r'^[A-Za-z0-9._][A-Za-z0-9._/-]{0,199}$')
COMMIT_RE = re.compile(r'^[0-9a-f]{7,40}$')
TOKEN_RE = re.compile(r'(://[^/@\s:]*:)[^@\s]+@')
MAX_REPO_MB = 1024
FLUSH_SECONDS = 1.0


def mask(text, secret=''):
    """Text without the token of the clone address."""
    text = TOKEN_RE.sub(r'\1***@', text)
    if secret:
        text = text.replace(secret, '***')
    return text


def token_of(url):
    m = re.match(r'^https://[^/@:]*:([^@]+)@', url or '')
    return m.group(1) if m else ''


def folder_size_mb(path):
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total / 1024 / 1024


class BuildFailed(Exception):
    pass


class BuildLog:
    """The text of one build: kept below the cap, sent in pieces as build events."""

    def __init__(self, events, build, cap, secret=''):
        self.events = events
        self.build = build
        self.cap = cap
        self.secret = secret
        self.sent = 0
        self.pending = ''
        self.last = 0
        self.cut = False
        self.lock = threading.Lock()

    def write(self, text):
        text = mask(text, self.secret)
        with self.lock:
            if self.cut:
                return
            room = self.cap - self.sent - len(self.pending)
            if len(text) > room:
                text = text[:max(room, 0)] + '\n... the log is too long, the rest is not shown\n'
                self.cut = True
            self.pending += text
        if time.monotonic() - self.last >= FLUSH_SECONDS:
            self.flush()

    def line(self, text):
        self.write('==> %s\n' % text)

    def flush(self, **fields):
        with self.lock:
            text, self.pending = self.pending, ''
            self.sent += len(text)
            self.last = time.monotonic()
        if self.build is None:
            return
        if text or fields:
            event = {'type': 'build', 'build': self.build, 'status': 'building', 'log': text}
            event.update(fields)
            self.events.add(event)


class Builder:
    def __init__(self, settings, store, docker, runtime, events, acks):
        self.settings = settings
        self.store = store
        self.docker = docker
        self.runtime = runtime
        self.events = events
        self.acks = acks                  # acks(command_id, ok, error): for unarchive, acknowledged at the end
        self.lock = threading.Condition()
        self.queue = store.load_queue()
        self.current = None
        self.cancel_event = threading.Event()
        self.stopping = False
        self.thread = None
        for job in self.queue:
            p = self.runtime.ensure(job['project'], job.get('spec'))
            self.runtime.set_activity(p, 'queued')

    # --- the queue ---
    def _persist(self):
        items = list(self.queue)
        if self.current is not None:
            items.insert(0, self.current)
        self.store.save_queue(items)

    def submit(self, job):
        """job: {"build": id or None, "project": id, "spec": SPEC, "ack": command id or None, "unarchive": bool}."""
        with self.lock:
            for old in [j for j in self.queue if j['project'] == job['project'] and j.get('build') is not None]:
                self.queue.remove(old)
                self.events.add({'type': 'build', 'build': old['build'], 'status': 'cancelled', 'log': '',
                                 'error': 'newer build'})
            self.queue.append(job)
            self._persist()
            self.lock.notify_all()
        p = self.runtime.ensure(job['project'], job.get('spec'))
        if not (self.current and self.current['project'] == job['project']):
            self.runtime.set_activity(p, 'queued')

    def cancel(self, build):
        """True when the build was found queued or running."""
        with self.lock:
            for job in self.queue:
                if job.get('build') == build:
                    self.queue.remove(job)
                    self._persist()
                    self.events.add({'type': 'build', 'build': build, 'status': 'cancelled', 'log': '', 'error': ''})
                    self._idle(job['project'])
                    return True
            if self.current and self.current.get('build') == build:
                self.cancel_event.set()
                return True
        return False

    def busy(self, pid):
        with self.lock:
            current = self.current and self.current['project'] == pid
            return bool(current) or any(j['project'] == pid for j in self.queue)

    def drop_project(self, pid):
        """A deleted or archived project: its queued builds go."""
        with self.lock:
            for job in [j for j in self.queue if j['project'] == pid]:
                self.queue.remove(job)
                if job.get('build') is not None:
                    self.events.add({'type': 'build', 'build': job['build'], 'status': 'cancelled', 'log': '',
                                     'error': ''})
            if self.current and self.current['project'] == pid:
                self.cancel_event.set()
            self._persist()

    def _idle(self, pid):
        if not any(j['project'] == pid for j in self.queue):
            p = self.runtime.get(pid)
            if p is not None:
                self.runtime.set_activity(p, None)

    def start(self):
        self.thread = threading.Thread(target=self.loop, name='builder', daemon=True)
        self.thread.start()

    def loop(self):
        while True:
            with self.lock:
                while not self.queue and not self.stopping:
                    self.lock.wait(5)
                if self.stopping:
                    return
                self.current = self.queue.pop(0)
                self.cancel_event.clear()
                self._persist()
            job = self.current
            try:
                self.run(job)
            except Exception:
                log.exception('build %s crashed', job.get('build'))
            finally:
                with self.lock:
                    self.current = None
                    self._persist()
                    self._idle(job['project'])

    # --- one build ---
    def run(self, job):
        pid, build, spec = job['project'], job.get('build'), dict(job.get('spec') or {})
        p = self.runtime.ensure(pid, spec)
        self.runtime.set_activity(p, 'building')
        url = spec.get('clone_url') or ''
        out = BuildLog(self.events, build, self.settings.log_cap, token_of(url))
        work = os.path.join(self.settings.work_dir, 'b%s' % (build if build is not None else 'p%d' % pid))
        result = {'status': 'failed', 'error': '', 'image': ''}
        try:
            out.flush()
            image, commit, message, stack = self._build(job, p, spec, work, out)
            port = 8080
            if stack in ('docker', 'node'):
                ports = self.docker.image_ports(image)
                if ports and 8080 not in ports and len(ports) == 1:
                    port = ports[0]
            if job.get('unarchive'):
                self._restore_archive(p, out)
            out.line('starting')
            out.flush()
            reason = self.runtime.deploy(p, image, build, port)
            if reason:
                first, _, rest = reason.partition('\n')
                if rest:
                    out.write(rest + '\n')
                raise BuildFailed('the application did not start: %s' % first)
            p['commit'], p['message'], p['stack'] = commit, message, stack
            self.runtime.remember_image(p, build, image, port)
            out.line('running')
            result.update(status='success', image=image)
        except BuildFailed as e:
            result['error'] = str(e)[:300]
            out.line('failed: %s' % e)
        except (DockerError, OSError, detect.DetectError) as e:
            result['error'] = mask(str(e), token_of(url))[:300]
            out.line('failed: %s' % result['error'])
        finally:
            shutil.rmtree(work, ignore_errors=True)
        if result['status'] == 'failed' and self.cancel_event.is_set():
            result.update(status='cancelled', error='')
        out.flush()
        if build is not None:
            event = {'type': 'build', 'build': build, 'status': result['status'], 'log': '', 'error': result['error'],
                     'image': result['image'], 'stack': p.get('stack') or '', 'commit': p.get('commit') or '',
                     'message': p.get('message') or ''}
            if result['status'] != 'success':
                event.update(stack=job.get('_stack', ''), commit=job.get('_commit', ''),
                             message=job.get('_message', ''))
            self.events.add(event)
        if result['status'] != 'success' and p['status'] == 'new':
            self.runtime.set_status(p, 'error', result['error'] or result['status'])
        if job.get('unarchive') and result['status'] == 'success':
            self.runtime.backups.drop_archive(pid)
        if job.get('ack') is not None:
            self.acks(job['ack'], result['status'] == 'success', result['error'])

    def _git(self, args, cwd, out, secret, timeout):
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_ASKPASS='/bin/true', GIT_CONFIG_NOSYSTEM='1')
        base = ['git', '-c', 'protocol.allow=never', '-c', 'protocol.https.allow=always',
                '-c', 'core.hooksPath=/dev/null', '-c', 'advice.detachedHead=false']
        if self.settings.test_mode:
            base += ['-c', 'protocol.file.allow=always']
        try:
            p = subprocess.run(base + args, cwd=cwd, capture_output=True, timeout=max(timeout, 10), env=env)
        except subprocess.TimeoutExpired:
            raise BuildFailed('the repository could not be downloaded in time')
        text = mask((p.stdout + p.stderr).decode(errors='replace'), secret)
        return p.returncode, text

    def _clone(self, spec, src, out, deadline):
        url = spec.get('clone_url') or ''
        secret = token_of(url)
        allowed = url.startswith('https://') or (self.settings.test_mode and url.startswith('file://'))
        if not allowed:
            raise BuildFailed('no access to the repository')
        branch = spec.get('branch') or 'main'
        commit = (spec.get('commit') or '').lower()
        if not BRANCH_RE.match(branch) or (commit and not COMMIT_RE.match(commit)):
            raise BuildFailed('bad branch or commit')
        os.makedirs(src)

        def left():
            return int(deadline - time.monotonic())
        self._git(['init', '-q', '.'], src, out, secret, 30)
        out.line('clone %s %s' % (spec.get('repo') or '', commit[:12] or branch))
        rc, text = self._git(['fetch', '-q', '--depth', '1', '--no-tags', url, commit or branch], src, out, secret,
                             left())
        if rc != 0 and commit:
            rc, text = self._git(['fetch', '-q', '--depth', '200', '--no-tags', url, branch], src, out, secret, left())
        if rc != 0:
            out.write(text)
            raise BuildFailed('the repository could not be downloaded')
        rc, text = self._git(['checkout', '-q', '--detach', commit or 'FETCH_HEAD'], src, out, secret, 60)
        if rc != 0:
            out.write(text)
            raise BuildFailed('commit %s not found' % commit[:12])
        rc, text = self._git(['log', '-1', '--format=%H%n%s'], src, out, secret, 30)
        sha, _, subject = text.strip().partition('\n')
        shutil.rmtree(os.path.join(src, '.git'), ignore_errors=True)
        if folder_size_mb(src) > MAX_REPO_MB:
            raise BuildFailed('the repository is larger than %d MB' % MAX_REPO_MB)
        return sha.strip(), subject.strip()[:300]

    def _build(self, job, p, spec, work, out):
        build = job.get('build')
        minutes = int(spec.get('build_minutes') or 15)
        deadline = time.monotonic() + minutes * 60
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        src = os.path.join(work, 'src')
        commit, message = '', ''
        if spec.get('clone_url') or spec.get('kind') != 'app':
            commit, message = self._clone(spec, src, out, deadline)
            job['_commit'], job['_message'] = commit, message
        else:
            os.makedirs(src)
        root_dir = (spec.get('root_dir') or '').strip().strip('/')
        root = os.path.realpath(os.path.join(src, root_dir))
        if root_dir and ('..' in root_dir.split('/') or not root.startswith(os.path.realpath(src) + os.sep) or
                         not os.path.isdir(root)):
            raise BuildFailed('folder %s not found in the repository' % root_dir)
        stack = 'pocketbase' if spec.get('kind') == 'app' else (spec.get('stack') or 'auto')
        if stack == 'auto':
            stack = detect.stack(root)
        job['_stack'] = stack
        out.flush(stack=stack, commit=commit, message=message)
        out.line('stack: %s' % stack)
        generated = templates.generate(stack, root, spec.get('env') or {}, self.settings.templates_dir,
                                       os.path.join(work, 'olymphost'), self.settings.extra_ca,
                                       self.store.agent.get('pocketbase', ''))
        if stack == 'pocketbase':
            self.store.agent['pocketbase'] = generated.info.split()[-1]
        if generated.info:
            out.line(generated.info)
        tag = 'olymphost/p%d:%s' % (p['id'], 'b%d' % build if build is not None else 'r%d' % int(time.time()))
        out.line('build %s' % tag)
        contexts = {'olymphost': generated.support} if generated.support else {}
        drivers = detect.db_drivers(root, stack)
        if drivers:
            out.line('database drivers: %s' % ', '.join(drivers))
        if disk_low(self.settings):
            raise BuildFailed('not enough disk space on the server, try later')
        self.docker.harden_builder(self.settings.builder, self.settings.builder_pids)
        error = self.docker.build(root, generated.dockerfile, tag, builder=self.settings.builder, contexts=contexts,
                                  args=generated.args, labels={'olymphost.project': p['id'],
                                                               'olymphost.build': build or 0,
                                                               'olymphost.db': ','.join(drivers) or 'none'},
                                  timeout=max(int(deadline - time.monotonic()), 30), output=out.write,
                                  cancel=self.cancel_event, low_disk=lambda: disk_low(self.settings))
        if error == 'disk':
            raise BuildFailed('not enough disk space on the server, the build was stopped')
        if error == 'cancelled':
            raise BuildFailed('cancelled')
        if error == 'timeout':
            raise BuildFailed('the build took longer than %d minutes' % minutes)
        if error:
            raise BuildFailed(error)
        size_mb = self.docker.image_size(tag) // (1024 * 1024)
        if size_mb > self.settings.max_image_mb:
            self.docker.remove_image(tag)
            raise BuildFailed('the image is %d MB, more than %d MB' % (size_mb, self.settings.max_image_mb))
        return tag, commit, message, stack

    def _restore_archive(self, p, out):
        out.line('restoring the archive')
        self.runtime.backups.restore_archive(p)
