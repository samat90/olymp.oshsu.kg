"""What the agent watches: Traefik's access log (visits and idle time), the figures of the VM and of every project
each minute, projects that abuse the platform, the logs the site asks to see, and the nightly work."""
import datetime
import json
import logging
import os
import re
import threading
import time
from collections import defaultdict

from .runtime import container_name

log = logging.getLogger('olymphost.monitor')

ASSET_RE = re.compile(r'\.(?:js|mjs|css|map|png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|eot|otf|mp4|webm|mp3|json|'
                      r'txt|xml|wasm)$', re.I)
BISHKEK = datetime.timezone(datetime.timedelta(hours=6))
NIGHTLY_AT = (3, 30)
MINING_MINUTES = 30
MINING_SHARE = 0.9
DISK_SCAN_SECONDS = 120
LOG_LIMIT_MB = 50


def counts_as_visit(method, path):
    return method not in ('OPTIONS', 'HEAD') and not ASSET_RE.search((path or '').split('?')[0])


def parse_time(text, default):
    """RFC 3339 with nanoseconds -> unix seconds."""
    if not text:
        return default
    m = re.match(r'^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)?$', text.strip())
    if not m:
        return default
    zone = m.group(3) or 'Z'
    stamp = datetime.datetime.fromisoformat(m.group(1) + ('+00:00' if zone == 'Z' else zone))
    return stamp.timestamp() + float(m.group(2) or 0)


def read_cpu(path='/proc/stat'):
    """(busy, total) jiffies of all cores."""
    with open(path) as f:
        values = [int(v) for v in f.readline().split()[1:]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    total = sum(values[:8])
    return total - idle, total


def read_memory(path='/proc/meminfo'):
    """(used MB, total MB)."""
    info = {}
    with open(path) as f:
        for line in f:
            key, _, value = line.partition(':')
            info[key] = int(value.split()[0]) if value.split() else 0
    total = info.get('MemTotal', 0)
    available = info.get('MemAvailable', info.get('MemFree', 0))
    return (total - available) // 1024, total // 1024


def read_disk(path):
    """(used MB, total MB) of the file system holding `path`."""
    st = os.statvfs(path)
    total = st.f_blocks * st.f_frsize
    free = st.f_bavail * st.f_frsize
    return (total - free) // (1024 * 1024), total // (1024 * 1024)


def disk_low(settings, read=read_disk):
    """True when the disk of docker's data (the volumes folder is on it) has less free space than allowed."""
    path = settings.volumes_dir if os.path.isdir(settings.volumes_dir) else '/'
    try:
        used, total = read(path)
    except OSError:
        return False
    free = total - used
    return total > 0 and free < max(settings.min_free_gb * 1024, total * settings.min_free_percent / 100.0)


def folder_mb(path):
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_blocks * 512
            except OSError:
                pass
    return total // (1024 * 1024)


class AccessLog:
    """Reads what Traefik wrote since the last time."""

    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.inode = None
        self.rest = b''

    def read(self, limit=8 * 1024 * 1024):
        try:
            st = os.stat(self.path)
        except OSError:
            return []
        if st.st_ino != self.inode or st.st_size < self.offset:
            self.inode, self.offset, self.rest = st.st_ino, 0, b''
        if st.st_size == self.offset:
            return []
        with open(self.path, 'rb') as f:
            f.seek(self.offset)
            data = f.read(limit)
        self.offset += len(data)
        lines = (self.rest + data).split(b'\n')
        self.rest = lines.pop()
        found = []
        for line in lines:
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
        return found


class Monitor:
    def __init__(self, settings, store, docker, runtime, backups, events, clock=time.time):
        self.settings = settings
        self.store = store
        self.docker = docker
        self.runtime = runtime
        self.backups = backups
        self.events = events
        self.clock = clock
        self.log = AccessLog(settings.access_log)
        self.visits = defaultdict(int)
        self.cpu_prev = None
        self.high_since = {}
        self.high_visits = defaultdict(int)
        self.disk = {}
        self.disk_at = 0
        self.grown = {}
        self.low_logged = False
        self.nightly_thread = None

    # --- visits ---
    def read_log(self):
        now = self.clock()
        for row in self.log.read():
            router = str(row.get('RouterName') or '')
            m = re.match(r'^p(\d+)@', router)
            if not m:
                continue
            p = self.runtime.get(int(m.group(1)))
            if p is None:
                continue
            seen = min(parse_time(row.get('StartUTC') or row.get('time'), now), now)
            if seen > (p.get('last_visit') or 0):
                p['last_visit'] = seen
            if counts_as_visit(row.get('RequestMethod'), row.get('RequestPath')):
                self.visits[p['id']] += 1
                self.high_visits[p['id']] += 1

    # --- the VM ---
    def vm(self):
        cpu = 0.0
        try:
            busy, total = read_cpu()
            if self.cpu_prev and total > self.cpu_prev[1]:
                cpu = round(100.0 * (busy - self.cpu_prev[0]) / (total - self.cpu_prev[1]), 1)
            self.cpu_prev = (busy, total)
        except (OSError, ValueError, IndexError):
            pass
        try:
            mem_used, mem_total = read_memory()
        except (OSError, ValueError):
            mem_used = mem_total = 0
        try:
            disk_used, disk_total = read_disk(self.settings.volumes_dir if os.path.isdir(self.settings.volumes_dir)
                                              else '/')
        except OSError:
            disk_used = disk_total = 0
        projects = self.runtime.all()
        awake = sum(1 for p in projects if p['status'] == 'running')
        sleeping = sum(1 for p in projects if p['status'] == 'sleeping')
        return {'cpu': cpu, 'mem_used': mem_used, 'mem_total': mem_total, 'disk_used': disk_used,
                'disk_total': disk_total, 'awake': awake, 'sleeping': sleeping}

    def scan_disk(self, now):
        """The space of every project: what its container wrote, its data volume and the anonymous volumes of its
        image (VOLUME lines of an own Dockerfile)."""
        sizes = self.docker.sizes('olymphost-p')
        self.grown = {}
        for p in self.runtime.all():
            name = container_name(p['id'])
            own = sizes.get(name, 0) // (1024 * 1024)
            volumes = {'olymphost-data-%d' % p['id']}
            if name in sizes:
                volumes.update(self.docker.volumes_of(name))
            data = 0
            for volume in volumes:
                folder = os.path.join(self.settings.volumes_dir, volume, '_data')
                if os.path.isdir(folder):
                    data += folder_mb(folder)
            before = self.disk.get(p['id'])
            self.disk[p['id']] = own + data
            if before is not None:
                self.grown[p['id']] = own + data - before
            p['disk_mb'] = own + data
        self.disk_at = now

    def check_free_space(self, now):
        """The VM's disk almost full: projects over their limit stop at once; if none is, the awake project that
        grew the most since the last scan (by at least 500 MB) stops."""
        if not disk_low(self.settings):
            self.low_logged = False
            return
        self.scan_disk(now)
        stopped = self.check_disk()
        if stopped:
            return
        awake = {p['id']: p for p in self.runtime.awake()}
        growth = sorted(((mb, pid) for pid, mb in self.grown.items() if pid in awake and mb >= 500), reverse=True)
        if growth:
            self.abuse(awake[growth[0][1]], 'disk')
        elif not self.low_logged:
            log.warning('the disk is almost full, no project grows')
        self.low_logged = True

    # --- every minute ---
    def minute(self):
        now = self.clock()
        self.read_log()
        if now - self.disk_at >= DISK_SCAN_SECONDS:
            try:
                self.scan_disk(now)
                self.check_disk()
            except Exception:
                log.exception('disk scan')
        try:
            self.check_free_space(now)
        except Exception:
            log.exception('free space')
        awake = self.runtime.awake()
        stats = self.docker.stats([container_name(p['id']) for p in awake])
        figures = {}
        for p in self.runtime.all():
            if p['status'] == 'archived':
                continue
            cpu, mem = stats.get(container_name(p['id']), (0.0, 0))
            figures[str(p['id'])] = {'cpu': round(cpu, 1), 'mem': mem // (1024 * 1024),
                                     'disk': self.disk.get(p['id'], p.get('disk_mb') or 0),
                                     'visits': self.visits.pop(p['id'], 0)}
        self.events.add({'type': 'metrics', 'vm': self.vm(), 'projects': figures}, urgent=False)
        self.check_mining(now, stats)
        self.check_crashed(awake)
        self.check_idle(now)
        if self.backups.truncate_logs(LOG_LIMIT_MB):
            self.log.offset = 0

    def check_crashed(self, awake):
        """An awake project whose container has stopped by itself (the app exited, out of memory): its state says
        so, the route goes and visitors see the project's error page."""
        if not awake:
            return
        found = self.docker.containers('olymphost-p')
        for p in awake:
            name = container_name(p['id'])
            if found.get(name):
                continue
            lock = self.runtime.locks[p['id']]
            if not lock.acquire(blocking=False):
                continue
            try:
                if p['status'] != 'running':
                    continue
                state = self.docker.container(name)
                if state is not None and state['running']:
                    continue
                if state is None:
                    reason = 'container missing'
                elif state.get('oom'):
                    reason = 'out of memory'
                else:
                    reason = 'exited with code %s' % state.get('exit_code')
                log.warning('project %d stopped by itself: %s', p['id'], reason)
                self.runtime.set_status(p, 'error', reason)
            finally:
                lock.release()

    def check_idle(self, now):
        minutes = int(self.store.config.get('sleep_minutes') or 20)
        for p in self.runtime.awake():
            if (p.get('spec') or {}).get('always_on'):
                continue
            last = max(p.get('last_visit') or 0, p.get('awake_since') or 0)
            if now - last >= minutes * 60:
                log.info('project %d sleeps after %d idle minutes', p['id'], minutes)
                self.runtime.sleep(p)

    def check_mining(self, now, stats):
        for p in self.runtime.awake():
            cpus = ((p.get('spec') or {}).get('limits') or {}).get('cpus')
            cpu = stats.get(container_name(p['id']), (0.0, 0))[0]
            if not cpus or cpu < MINING_SHARE * float(cpus) * 100:
                self.high_since.pop(p['id'], None)
                self.high_visits.pop(p['id'], None)
                continue
            if p['id'] not in self.high_since:
                self.high_since[p['id']] = now
                self.high_visits[p['id']] = 0
                continue
            if now - self.high_since[p['id']] >= MINING_MINUTES * 60:
                if self.high_visits.get(p['id'], 0) == 0:
                    self.abuse(p, 'mining')
                self.high_since.pop(p['id'], None)
                self.high_visits.pop(p['id'], None)

    def check_disk(self):
        stopped = 0
        for p in self.runtime.awake():
            limit = ((p.get('spec') or {}).get('limits') or {}).get('disk_mb')
            if limit and self.disk.get(p['id'], 0) > int(limit):
                self.abuse(p, 'disk')
                stopped += 1
        return stopped

    def abuse(self, p, reason):
        log.warning('project %d stopped: %s', p['id'], reason)
        self.runtime.stop(p, 'stopped', reason)
        self.events.add({'type': 'abuse', 'project': p['id'], 'reason': reason})

    # --- the night ---
    def nightly_due(self, now):
        local = datetime.datetime.fromtimestamp(now, BISHKEK)
        today = local.strftime('%Y-%m-%d')
        if (local.hour, local.minute) < NIGHTLY_AT or self.store.agent.get('nightly') == today:
            return None
        return today

    def maybe_nightly(self):
        today = self.nightly_due(self.clock())
        if not today or (self.nightly_thread and self.nightly_thread.is_alive()):
            return
        self.store.agent['nightly'] = today
        self.store.save_agent()
        self.nightly_thread = threading.Thread(target=self.backups.nightly, name='nightly', daemon=True)
        self.nightly_thread.start()

    def loop(self, stop):
        last_minute = 0
        while not stop.is_set():
            try:
                self.read_log()
                if self.clock() - last_minute >= self.settings.tick:
                    last_minute = self.clock()
                    self.minute()
                self.maybe_nightly()
            except Exception:
                log.exception('monitor')
            stop.wait(min(15, self.settings.tick))


class LogWatch:
    """New lines of the containers the site watches (the project page is open)."""
    FIRST_LINES = 200
    MAX_CHUNK = 64 * 1024

    def __init__(self, docker, runtime, events):
        self.docker = docker
        self.runtime = runtime
        self.events = events
        self.watched = set()
        self.since = {}
        self.lock = threading.Lock()

    def set(self, ids):
        with self.lock:
            ids = {int(i) for i in ids or () if str(i).lstrip('-').isdigit()}
            for gone in self.watched - ids:
                self.since.pop(gone, None)
            self.watched = ids

    def poll(self):
        with self.lock:
            watched = list(self.watched)
        for pid in watched:
            p = self.runtime.get(pid)
            if p is None:
                continue
            last = self.since.get(pid)
            text = self.docker.logs(container_name(pid), since=last, tail=None if last else self.FIRST_LINES)
            lines, newest = [], last
            border = parse_time(last, 0) if last else 0
            for line in text.splitlines():
                stamp, _, rest = line.partition(' ')
                if last and parse_time(stamp, 0) <= border:
                    continue
                newest = stamp
                lines.append(rest)
            if newest:
                self.since[pid] = newest
            if lines:
                chunk = '\n'.join(lines) + '\n'
                self.events.add({'type': 'logs', 'project': pid, 'lines': chunk[-self.MAX_CHUNK:]})

    def loop(self, stop):
        while not stop.is_set():
            try:
                self.poll()
            except Exception:
                log.exception('logs')
            stop.wait(2)
