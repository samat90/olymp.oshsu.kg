"""Copies of the projects' data: the nightly dump of every database (one copy: the new one is written, then the old
one goes), the PocketBase data, archives at the end of a semester, and the clean-up of images and logs."""
import glob
import json
import logging
import os
import shutil
import time

from . import databases
from .docker import DockerError
from .runtime import container_name, volume_name

log = logging.getLogger('olymphost.backups')


def _ext(db):
    return 'dump' if db['engine'] == 'postgres' else 'sql.gz'


def newest(folder, prefix):
    files = sorted(glob.glob(os.path.join(folder, prefix + '-*')), key=os.path.getmtime)
    files = [f for f in files if not f.endswith('.part')]
    return files[-1] if files else None


def rotate(folder, prefix, keep):
    """Removes every copy but `keep`."""
    for path in glob.glob(os.path.join(folder, prefix + '-*')):
        if path != keep:
            try:
                os.unlink(path)
            except OSError:
                pass


class Backups:
    def __init__(self, settings, store, docker, dbs, runtime, events, clock=time.time):
        self.settings = settings
        self.store = store
        self.docker = docker
        self.dbs = dbs
        self.runtime = runtime
        self.events = events
        self.clock = clock
        self.busy = lambda pid: False     # the builder works on the project now

    def nightly_dir(self, pid):
        return os.path.join(self.settings.backups_dir, 'nightly', 'p%d' % pid)

    def archive_dir(self, pid):
        return os.path.join(self.settings.backups_dir, 'archive', 'p%d' % pid)

    @staticmethod
    def has_data(p):
        return (p.get('spec') or {}).get('kind') == 'app' or p.get('stack') == 'pocketbase'

    # --- nightly copies ---
    def backup(self, p):
        """A fresh copy of the project's database (and PocketBase data); sends the backup event. True when done."""
        if not p.get('db') and not self.has_data(p):
            return None
        folder = self.nightly_dir(p['id'])
        os.makedirs(folder, exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S', time.gmtime(self.clock()))
        size, error = 0, ''
        try:
            if p.get('db'):
                path = os.path.join(folder, 'db-%s.%s' % (stamp, _ext(p['db'])))
                size += self.dbs.dump(p['db'], path)
                rotate(folder, 'db', path)
            if self.has_data(p) and self.docker.volume_exists(volume_name(p['id'])):
                path = os.path.join(folder, 'data-%s.tar.gz' % stamp)
                self.docker.volume_to_file(volume_name(p['id']), path + '.part', self.settings.helper_image)
                os.replace(path + '.part', path)
                size += os.path.getsize(path)
                rotate(folder, 'data', path)
        except (DockerError, databases.DatabaseError, OSError) as e:
            error = str(e)[:300]
            for part in glob.glob(os.path.join(folder, '*.part')):
                os.unlink(part)
        self.events.add({'type': 'backup', 'project': p['id'], 'ok': not error, 'size': size, 'error': error})
        return not error

    def restore(self, p):
        """The project's database (and PocketBase data) back from the nightly copy; '' or the reason."""
        folder = self.nightly_dir(p['id'])
        db_copy = newest(folder, 'db') if p.get('db') else None
        data_copy = newest(folder, 'data') if self.has_data(p) else None
        if not db_copy and not data_copy:
            return 'no backup'
        with self.runtime.locks[p['id']]:
            was_up = p['status'] == 'running'
            try:
                if data_copy:
                    self.docker.stop(container_name(p['id']))
                    self.docker.file_to_volume(data_copy, volume_name(p['id']), self.settings.helper_image)
                if db_copy:
                    self.dbs.restore(p['db'], db_copy)
            except (DockerError, databases.DatabaseError) as e:
                return str(e)[:300]
            finally:
                if was_up:
                    reason = self.runtime.start(p)
                    if reason:
                        self.runtime.set_status(p, 'error', reason)
        return ''

    def nightly(self):
        for p in self.runtime.all():
            if p['status'] in ('archived',):
                continue
            try:
                self.backup(p)
            except Exception:
                log.exception('backup of %d', p['id'])
        self.prune()
        self.truncate_logs(0)

    # --- archives ---
    def archive(self, p):
        """Everything of a project in one folder, then the container, the images, the volume and the database go."""
        folder = self.archive_dir(p['id'])
        os.makedirs(folder, exist_ok=True)
        with self.runtime.locks[p['id']]:
            self.docker.stop(container_name(p['id']))
            if p.get('db'):
                self.dbs.dump(p['db'], os.path.join(folder, 'db.' + _ext(p['db'])))
            if self.docker.volume_exists(volume_name(p['id'])):
                part = os.path.join(folder, 'data.tar.gz.part')
                self.docker.volume_to_file(volume_name(p['id']), part, self.settings.helper_image)
                os.replace(part, os.path.join(folder, 'data.tar.gz'))
            with open(os.path.join(folder, 'project.json'), 'w') as f:
                json.dump({'id': p['id'], 'db': p.get('db'), 'stack': p.get('stack'), 'commit': p.get('commit'),
                           'at': int(self.clock())}, f)
            self.remove_everything(p, keep_archive=True)
            p['images'], p['image'] = [], ''
            self.runtime.set_status(p, 'archived')

    def restore_archive(self, p):
        """Brings the database and the data of an archived project back (its image is built again)."""
        folder = self.archive_dir(p['id'])
        if not os.path.isdir(folder):
            raise OSError('archive not found')
        engine = (p.get('spec') or {}).get('database') or ''
        if engine:
            p['db'] = self.dbs.ensure(p['id'], engine, p.get('db'))
            copy = os.path.join(folder, 'db.' + _ext(p['db']))
            if os.path.isfile(copy):
                self.dbs.restore(p['db'], copy)
        data = os.path.join(folder, 'data.tar.gz')
        if not self.docker.volume_exists(volume_name(p['id'])):
            self.docker.volume_create(volume_name(p['id']), {'olymphost.project': p['id']})
        if os.path.isfile(data):
            self.docker.file_to_volume(data, volume_name(p['id']), self.settings.helper_image)

    def drop_archive(self, pid):
        shutil.rmtree(self.archive_dir(pid), ignore_errors=True)

    def remove_everything(self, p, keep_archive=False):
        """The container, every image, the volume, the database and the copies of a project."""
        pid = p['id']
        self.docker.remove(container_name(pid))
        for tag in self.docker.images('olymphost.project=%d' % pid):
            self.docker.remove_image(tag)
        for entry in p.get('images') or []:
            if entry.get('image'):
                self.docker.remove_image(entry['image'])
        self.docker.volume_remove(volume_name(pid))
        if p.get('db'):
            self.dbs.drop(p['db'])
            p['db'] = None
        shutil.rmtree(self.nightly_dir(pid), ignore_errors=True)
        if not keep_archive:
            self.drop_archive(pid)
            # Leftovers of its builds: dangling layers, unnamed volumes and the whole build cache (its layers can't be
            # told apart there; other projects only build a little slower next time). Base images stay.
            self.docker.prune_dangling()
            self.docker.prune_anonymous_volumes()
            self.docker.builder_prune_all(self.settings.builder)

    # --- clean-up ---
    def prune(self):
        """Dangling images, images of projects that are gone or beyond the kept ones, the build cache over its size.
        Base images (nginx, python, node...) are never removed: they are tagged and not ours."""
        kept = set()
        for p in self.runtime.all():
            if p.get('image'):
                kept.add(p['image'])
            for entry in p.get('images') or []:
                kept.add(entry.get('image'))
        for tag in self.docker.images('olymphost.project'):
            repo = tag.split(':')[0]
            if not repo.startswith('olymphost/p'):
                continue
            pid = repo[len('olymphost/p'):]
            if tag not in kept and not (pid.isdigit() and self.busy(int(pid))):
                self.docker.remove_image(tag)
        self.docker.prune_dangling()
        self.docker.prune_anonymous_volumes()
        self.docker.builder_prune(self.settings.builder, self.settings.builder_cache_gb)

    def prune_when_empty(self):
        """No project left: nothing of the deleted ones stays (build cache, unnamed volumes, dangling layers)."""
        if self.runtime.all():
            return False
        self.docker.prune_dangling()
        self.docker.prune_anonymous_volumes()
        self.docker.builder_prune_all(self.settings.builder)
        return True

    def truncate_logs(self, limit_mb=50):
        """Traefik appends to its access log, so cutting it to nothing is safe."""
        path = self.settings.access_log
        try:
            if os.path.getsize(path) > limit_mb * 1024 * 1024:
                with open(path, 'r+') as f:
                    f.truncate(0)
                return True
        except OSError:
            pass
        return False
