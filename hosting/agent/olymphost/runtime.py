"""The projects' containers: running an image with the project's settings, sleeping and waking, the routes.

A project's own status (`status`) is what its container does: new, running, sleeping, stopped, error, blocked,
archived. While a build is queued or runs, the site is told "queued" or "building" instead (`activity`), and the
old container keeps serving."""
import logging
import socket
import threading
import time
from collections import defaultdict

from . import databases, routes
from .docker import DockerError

log = logging.getLogger('olymphost.runtime')

STARTED = ('running',)
READY_SECONDS = 180


def container_name(pid):
    return 'olymphost-p%d' % int(pid)


def volume_name(pid):
    return 'olymphost-data-%d' % int(pid)


def tcp_probe(host, port, timeout=2):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class Runtime:
    def __init__(self, settings, store, docker, dbs, events, probe=tcp_probe, clock=time.time):
        self.settings = settings
        self.store = store
        self.docker = docker
        self.dbs = dbs
        self.events = events
        self.probe = probe
        self.clock = clock
        self.lock = threading.RLock()
        self.locks = defaultdict(threading.RLock)
        self.projects = store.load_projects()
        self.waking = set()
        for p in self.projects.values():
            p['activity'] = None

    # --- bookkeeping ---
    def get(self, pid):
        with self.lock:
            return self.projects.get(int(pid))

    def all(self):
        with self.lock:
            return list(self.projects.values())

    def ensure(self, pid, spec=None):
        pid = int(pid)
        with self.lock:
            p = self.projects.get(pid)
            if p is None:
                p = {'id': pid, 'spec': {}, 'status': 'new', 'detail': '', 'image': '', 'build': None, 'port': 8080,
                     'images': [], 'db': None, 'stack': '', 'commit': '', 'message': '', 'last_visit': 0,
                     'awake_since': 0, 'activity': None, 'disk_mb': 0}
                self.projects[pid] = p
            if spec:
                p['spec'] = dict(spec)
            return p

    def save(self, p):
        self.store.save_project(p)

    def forget(self, pid):
        with self.lock:
            self.projects.pop(int(pid), None)
        self.store.remove_project(pid)
        self.refresh_routes()

    def reported(self, p):
        return p.get('activity') or p['status']

    def emit_state(self, p):
        self.events.add({'type': 'state', 'project': p['id'], 'status': self.reported(p),
                         'detail': p.get('detail', '')})

    def set_status(self, p, status, detail=''):
        before = (self.reported(p), p.get('detail', ''))
        p['status'] = status
        p['detail'] = detail
        self.save(p)
        if (self.reported(p), detail) != before:
            self.emit_state(p)
        self.refresh_routes()

    def set_activity(self, p, activity):
        before = self.reported(p)
        p['activity'] = activity
        if self.reported(p) != before:
            self.emit_state(p)

    def config(self):
        return self.store.config

    # --- routes ---
    def hosts(self, p):
        return routes.clean_hosts((p.get('spec') or {}).get('hosts'))

    def by_host(self, host):
        host = (host or '').split(':')[0].strip().lower().rstrip('.')
        with self.lock:
            for p in self.projects.values():
                if host in self.hosts(p):
                    return p
        return None

    def refresh_routes(self):
        with self.lock:
            awake = {p['id']: (self.hosts(p), p.get('port') or 8080) for p in self.projects.values()
                     if p['status'] in STARTED}
            config = routes.build(awake, self.settings.waker_url, self.config().get('rate_limit'), container_name)
            try:
                routes.write(self.settings.dynamic_dir, config)
            except OSError as e:
                log.error('routes not written: %s', e)

    # --- containers ---
    def env(self, p, image=None):
        """The container's variables. DATABASE_URL only for an app that can use it (detect.db_drivers, kept in the
        image's label); without a driver the app keeps its own SQLite. A database variable the image sets itself
        (ENV in their Dockerfile) stays theirs."""
        spec = p.get('spec') or {}
        hosts = self.hosts(p)
        values = {str(k): str(v) for k, v in (spec.get('env') or {}).items()}
        db = p.get('db')
        own, drivers = set(), set()
        if image:
            try:
                config = self.docker.image_config(image)
            except Exception as e:  # noqa: BLE001 - the platform's values then
                log.warning('image config of %s: %s', image, e)
                config = {}
            own = set(config.get('env') or ()) & set(databases.DB_KEYS)
            drivers = set((config.get('labels') or {}).get('olymphost.db', '').split(','))
        wants_url = bool(db) and {'postgres': 'postgres', 'mariadb': 'mysql'}.get(db.get('engine')) in drivers
        for key, value in databases.aliases(db).items():
            if key not in own:
                values.setdefault(key, value)
        for key, value in databases.env(db).items():
            if key in own or (key == 'DATABASE_URL' and not wants_url):
                continue
            values[key] = value
        values['PORT'] = str(p.get('port') or 8080)
        if hosts:
            values['OLYMP_HOST'] = hosts[0]
            values['OLYMP_URL'] = 'https://%s/' % hosts[0]
            values['OLYMP_HOSTS'] = ','.join(hosts)
        return values

    def mounts(self, p):
        volume = volume_name(p['id'])
        # One volume, also where apps usually keep their SQLite file. The first mount takes the image's own files
        # into a new volume, so a database file committed in data/ survives.
        found = [(volume, '/app/data'), (volume, '/data')]
        if p.get('stack') == 'flask':
            found.append((volume, '/app/instance'))
        return found

    def prepare(self, p):
        """The database and the volume of a project, made when missing."""
        engine = (p.get('spec') or {}).get('database') or ''
        if engine:
            db = self.dbs.ensure(p['id'], engine, p.get('db'))
            if db != p.get('db'):
                p['db'] = db
                self.save(p)
        if not self.docker.volume_exists(volume_name(p['id'])):
            self.docker.volume_create(volume_name(p['id']), {'olymphost.project': p['id']})

    def create(self, p, image):
        """A new container of the image with the project's current settings (not started yet means: run -d)."""
        limits = (p.get('spec') or {}).get('limits') or {}
        name = container_name(p['id'])
        self.docker.remove(name)
        self.prepare(p)
        self.docker.run_container(name, image, self.env(p, image), self.mounts(p), self.settings.network,
                                  memory_mb=limits.get('memory_mb'), cpus=limits.get('cpus'),
                                  pids=self.settings.pids_limit, dns=self.settings.dns,
                                  labels={'olymphost.project': p['id']}, hostname='p%d' % p['id'])
        now = self.clock()
        p['awake_since'] = now
        p['last_visit'] = max(p.get('last_visit') or 0, now)

    def wait_ready(self, p, timeout=READY_SECONDS):
        """'' once the container answers on its port, else why not."""
        name = container_name(p['id'])
        deadline = self.clock() + timeout
        while True:
            state = self.docker.container(name)
            if state is None:
                return 'container missing'
            if not state['running']:
                if state.get('oom'):
                    return 'out of memory'
                return 'exited with code %s' % state.get('exit_code')
            if self.probe(name, p.get('port') or 8080):
                return ''
            if self.clock() >= deadline:
                return 'no answer on port %d' % (p.get('port') or 8080)
            time.sleep(1)

    def start(self, p, recreate=False):
        """Starts the project's container (made again from its image when needed); '' or the reason."""
        if not p.get('image'):
            return 'no image'
        name = container_name(p['id'])
        state = self.docker.container(name)
        try:
            if recreate or state is None or state.get('image') != p['image']:
                self.create(p, p['image'])
            elif not state['running']:
                self.prepare(p)
                self.docker.start(name)
                now = self.clock()
                p['awake_since'] = now
                p['last_visit'] = max(p.get('last_visit') or 0, now)
        except (DockerError, databases.DatabaseError) as e:
            return str(e)
        return self.wait_ready(p)

    def logs_tail(self, p, lines=60):
        return self.docker.logs(container_name(p['id']), tail=lines)

    def deploy(self, p, image, build, port):
        """Runs a freshly built image; when it does not start, the previous one comes back. '' or the reason."""
        with self.locks[p['id']]:
            previous = (p.get('image'), p.get('build'), p.get('port'))
            before = p['status']
            spec = p.get('spec') or {}
            p['image'], p['build'], p['port'] = image, build, port or 8080
            if spec.get('blocked'):
                self.docker.stop(container_name(p['id']))
                self.set_status(p, 'blocked')
                return ''
            reason = self.start(p, recreate=True)
            if not reason:
                self.set_status(p, 'running')
                return ''
            tail = self.logs_tail(p)
            self.docker.stop(container_name(p['id']), timeout=2)
            p['image'], p['build'], p['port'] = previous
            if not previous[0]:
                self.set_status(p, 'error', reason)
            elif before in STARTED:
                again = self.start(p, recreate=True)
                self.set_status(p, 'error' if again else 'running', again)
            else:
                # The old image starts again on the next visit.
                self.docker.remove(container_name(p['id']))
                self.set_status(p, before if before in ('sleeping', 'stopped') else 'sleeping')
            return reason + ('\n' + tail if tail else '')

    def remember_image(self, p, build, image, port):
        """Keeps the newest successful images (rollback), removes older ones except the running one."""
        images = [i for i in p.get('images') or [] if i.get('image') != image]
        images.insert(0, {'build': build, 'image': image, 'port': port})
        keep = self.settings.keep_images
        for old in images[keep:]:
            if old.get('image') and old.get('image') != p.get('image'):
                self.docker.remove_image(old['image'])
        p['images'] = [i for i in images[:keep]] + [i for i in images[keep:] if i.get('image') == p.get('image')]
        self.save(p)

    def sleep(self, p, detail=''):
        with self.locks[p['id']]:
            if p['status'] not in STARTED:
                return
            self.stop(p, 'sleeping', detail)

    def stop(self, p, status='stopped', detail=''):
        """The routes go first: later requests reach the waker, not a stopped container."""
        with self.locks[p['id']]:
            was_up = p['status'] in STARTED
            self.set_status(p, status, detail)
            if was_up and self.settings.route_delay:
                time.sleep(self.settings.route_delay)
            self.docker.stop(container_name(p['id']))

    def awake(self):
        with self.lock:
            return [p for p in self.projects.values() if p['status'] in STARTED]

    def make_room(self, exclude):
        """Puts the least recently visited projects to sleep while max_awake projects are awake."""
        limit = int(self.config().get('max_awake') or 20)
        while True:
            awake = [p for p in self.awake() if p['id'] != exclude]
            if len(awake) < limit:
                return
            candidates = [p for p in awake if not (p.get('spec') or {}).get('always_on')]
            if not candidates:
                return
            oldest = min(candidates, key=lambda p: (p.get('last_visit') or 0, p['id']))
            log.info('project %d sleeps to make room', oldest['id'])
            self.sleep(oldest, 'limit')

    def wake(self, p, visitor=True):
        """Starts a sleeping project in the background; the waker shows the waiting page meanwhile."""
        pid = p['id']
        with self.lock:
            if pid in self.waking:
                return False
            self.waking.add(pid)

        def work():
            try:
                with self.locks[pid]:
                    if p['status'] != 'sleeping' or (p.get('spec') or {}).get('blocked'):
                        return
                    self.make_room(pid)
                    if visitor:
                        p['last_visit'] = self.clock()
                        self.events.add({'type': 'visit', 'project': pid})
                    reason = self.start(p)
                    if reason:
                        log.warning('project %d did not wake: %s', pid, reason)
                        self.docker.stop(container_name(pid), timeout=2)
                        self.set_status(p, 'error', reason)
                    else:
                        self.set_status(p, 'running')
            finally:
                with self.lock:
                    self.waking.discard(pid)

        threading.Thread(target=work, name='wake-%d' % pid, daemon=True).start()
        return True

    def resync(self):
        """After the agent starts: the real state of every container, and the always-on projects up again."""
        found = self.docker.containers('olymphost-p')
        for p in self.all():
            if p['status'] == 'archived':
                continue
            running = found.get(container_name(p['id']), False)
            spec = p.get('spec') or {}
            if spec.get('blocked'):
                if running:
                    self.docker.stop(container_name(p['id']))
                p['status'] = 'blocked'
            elif running and p['status'] in ('running', 'sleeping'):
                p['status'] = 'running'
                p['awake_since'] = p['last_visit'] = self.clock()
            elif p['status'] == 'running':
                p['status'] = 'sleeping'
            if p['status'] == 'sleeping' and spec.get('always_on') and p.get('image'):
                self.wake(p, visitor=False)
            self.save(p)
            self.emit_state(p)
        self.refresh_routes()
