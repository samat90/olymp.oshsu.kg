"""Addresses of static files carry a short hash of the file: ?v=<hash>.

nginx gives static files max-age=30d, so a browser keeps a script or a style until its address changes.
Every static() call (templates, form widgets such as martor and django_ace, the admin) goes through
url() here, so a changed file gets a new address at once and an unchanged one keeps its cached copy.
"""
import hashlib
import os
import threading

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage

_lock = threading.Lock()
_hashes = {}  # path -> (mtime_ns, size, hash)


def file_hash(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (st.st_mtime_ns, st.st_size)
    known = _hashes.get(path)
    if known and known[:2] == key:
        return known[2]
    digest = hashlib.md5(usedforsecurity=False)
    try:
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 16), b''):
                digest.update(chunk)
    except OSError:
        return None
    value = digest.hexdigest()[:10]
    with _lock:
        _hashes[path] = key + (value,)
    return value


class VersionedStaticFilesStorage(StaticFilesStorage):
    def source_path(self, name):
        """The file nginx serves (STATIC_ROOT), or the source file before collectstatic."""
        if self.location:
            path = self.path(name)
            if os.path.isfile(path):
                return path
        found = finders.find(name)
        return found if isinstance(found, str) and os.path.isfile(found) else None

    def url(self, name):
        url = super().url(name)
        if not name or name.endswith('/') or '?' in name:
            return url
        path = self.source_path(name)
        version = file_hash(path) if path else None
        return '%s?v=%s' % (url, version) if version else url

    def plain_url(self, name):
        return super().url(name)
