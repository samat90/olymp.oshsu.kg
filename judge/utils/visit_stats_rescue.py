"""Brings visit statistics into their own Redis database: from the database of the cache, where they were kept
before, and from copies of the Redis file made by the daily backup.

Merging is by kind: unique visitors (HyperLogLog) are united, "since" keeps the earliest day, counters are added
when moving (the source is deleted, so nothing is met twice) and take the larger figure when restoring from a
copy (a copy may hold the very visits already counted, so a sum could double them).
"""
import contextlib
import os
import shutil
import subprocess
import tempfile
import time

import redis
from django.core.cache import cache

from judge.utils import visit_stats

PATTERN = visit_stats.PREFIX + '*'
TEMP = 'olst-merge:'
TEMP_LIFE_MS = 60 * 1000
REDIS_DATABASES = 16
LOAD_SECONDS = 60
ADD, LARGER = 'SUM', 'MAX'


def cache_client():
    """The Redis client of the Django cache; None when the cache is not Redis."""
    getter = getattr(getattr(cache, '_cache', None), 'get_client', None)
    return None if getter is None else getter(write=True)


def _merge(target, temp, key, how, ttl):
    """Merges the temporary copy of a source key into the key itself. ttl is the source's, in milliseconds."""
    old_ttl = target.pttl(key)
    if old_ttl == -2:   # no such key yet
        target.rename(temp, key)
    else:
        kind = target.type(key)
        if kind == b'hash':
            for field, value in target.hgetall(temp).items():
                if how == ADD:
                    target.hincrby(key, field, int(value))
                elif int(value) > int(target.hget(key, field) or 0):
                    target.hset(key, field, value)
        elif kind == b'zset':
            target.zunionstore(key, [key, temp], aggregate=how)
        elif key == (visit_stats.PREFIX + 'since').encode():
            target.set(key, min(target.get(key), target.get(temp)))
        else:
            target.pfmerge(key, temp)
        target.delete(temp)
    if ttl < 0 or old_ttl == -1:
        target.persist(key)
    else:
        target.pexpire(key, max(ttl, old_ttl))


def absorb(source, target, how, delete=False):
    """Merges every statistics key of source into target; returns how many there were."""
    count = 0
    for key in list(source.scan_iter(match=PATTERN, count=500)):
        ttl, value = source.pttl(key), source.dump(key)
        if value is None or ttl == -2:  # expired meanwhile
            continue
        temp = TEMP.encode() + key
        target.restore(temp, TEMP_LIFE_MS, value, replace=True)
        _merge(target, temp, key, how, ttl)
        if delete:
            source.delete(key)
        count += 1
    return count


def _database_of(client):
    return int(client.connection_pool.connection_kwargs.get('db') or 0)


def move():
    """Moves the statistics out of the database of the cache; None when there is nothing separate to move."""
    source = cache_client()
    if source is None:
        return None
    target = visit_stats.get_client()
    if _database_of(source) == _database_of(target):
        return None     # moving a key onto itself would delete it
    return absorb(source, target, ADD, delete=True)


@contextlib.contextmanager
def _server_of(path):
    """A private redis-server holding a copy of an RDB file, reachable only through a socket in its folder."""
    with tempfile.TemporaryDirectory() as folder:
        shutil.copyfile(path, os.path.join(folder, 'dump.rdb'))
        socket = os.path.join(folder, 'redis.sock')
        server = subprocess.Popen(
            ['redis-server', '--port', '0', '--unixsocket', socket, '--dir', folder, '--dbfilename', 'dump.rdb',
             '--save', '', '--appendonly', 'no', '--databases', str(REDIS_DATABASES)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            _wait_for(server, socket)
            yield lambda db: redis.Redis(unix_socket_path=socket, db=db)
        finally:
            server.kill()   # nothing of it is to be saved
            server.wait()


def _wait_for(server, socket):
    deadline = time.monotonic() + LOAD_SECONDS
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError('redis-server could not load the copy (damaged file?)')
        try:
            redis.Redis(unix_socket_path=socket).ping()
            return
        except redis.RedisError:    # not listening yet, or still loading
            time.sleep(0.1)
    raise RuntimeError('redis-server did not load the copy in %d s' % LOAD_SECONDS)


def restore(path):
    """Merges the statistics found in one copy of the Redis file; returns how many keys it had."""
    target = visit_stats.get_client()
    with _server_of(path) as connect:
        return sum(absorb(connect(db), target, LARGER) for db in range(REDIS_DATABASES))
