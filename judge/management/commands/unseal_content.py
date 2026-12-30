"""Unpack content/<kind>/<name>.sealed into <private_dir>/<kind>/<name> (judge/utils/sealed_content.py).

    python manage.py unseal_content content /home/admin/content-private \
        --key /home/admin/problemset-key/private.pem --ensure-key

--ensure-key makes the key pair if the key file does not exist yet and publishes the public key (MiscConfig
content_public_key, shown at /content-key.pub). A folder is unpacked again only when its sealed file changes; the
folder of a sealed file that is gone is removed. Prints one line per folder: "opened <kind>/<name>",
"same <kind>/<name>", "removed <kind>/<name>" or "error <kind>/<name>: ...".
"""
import os
import re
import shutil

from django.core.management.base import BaseCommand, CommandError

from judge.models import MiscConfig
from judge.utils import sealed_content as sealed
from judge.views.content_key import CONFIG_KEY

STATE = '.digest'
NAME = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*')
KINDS = ('problemsets', 'courses', 'quizzes', 'files', 'pages')


class Command(BaseCommand):
    help = 'unpack sealed content into a private folder'

    def add_arguments(self, parser):
        parser.add_argument('sealed_dir', help='folder with <kind>/<name>.sealed files')
        parser.add_argument('private_dir', help='where to unpack (outside git and the site)')
        parser.add_argument('--key', required=True, help='private key file of this server')
        parser.add_argument('--ensure-key', action='store_true', help='make the key pair if there is none')

    def handle(self, *args, **options):
        key_path = options['key']
        if not os.path.exists(key_path):
            if not options['ensure_key']:
                raise CommandError('No key file: %s' % key_path)
            self.make_key(key_path)
        with open(key_path, 'rb') as f:
            private_pem = f.read()
        self.publish(sealed.public_key_line(private_pem))

        root = options['private_dir']
        os.makedirs(root, mode=0o700, exist_ok=True)
        os.chmod(root, 0o700)
        failed = 0
        for kind in KINDS:
            failed += self.unseal_kind(kind, os.path.join(options['sealed_dir'], kind), os.path.join(root, kind),
                                       private_pem)
        if failed:
            raise CommandError('%d sealed files could not be opened' % failed)

    def unseal_kind(self, kind, src, dest, private_pem):
        names = sorted(n[:-len(sealed.SUFFIX)] for n in os.listdir(src)
                       if n.endswith(sealed.SUFFIX) and NAME.fullmatch(n[:-len(sealed.SUFFIX)])) \
            if os.path.isdir(src) else []
        if not names and not os.path.isdir(dest):
            return 0
        os.makedirs(dest, exist_ok=True)
        failed = 0
        for name in names:
            with open(os.path.join(src, name + sealed.SUFFIX), 'rb') as f:
                blob = f.read()
            digest = sealed.blob_digest(blob)
            folder = os.path.join(dest, name)
            state = os.path.join(dest, '.%s%s' % (name, STATE))
            if os.path.isdir(folder) and os.path.exists(state) and open(state).read().strip() == digest:
                self.stdout.write('same %s/%s' % (kind, name))
                continue
            try:
                sealed.unseal_into(blob, private_pem, folder)
            except sealed.SealError as e:
                self.stdout.write('error %s/%s: %s' % (kind, name, e))
                failed += 1
                continue
            with open(state, 'w') as f:
                f.write(digest + '\n')
            self.stdout.write('opened %s/%s' % (kind, name))

        for entry in sorted(os.listdir(dest)):
            path = os.path.join(dest, entry)
            if entry.startswith('.'):
                if entry.endswith(STATE) and entry[1:-len(STATE)] not in names:
                    os.remove(path)
                continue
            if entry not in names and os.path.isdir(path):
                shutil.rmtree(path)
                self.stdout.write('removed %s/%s' % (kind, entry))
        return failed

    def make_key(self, path):
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(sealed.generate_private_key())
        self.stdout.write('new key %s' % path)

    def publish(self, line):
        if MiscConfig.objects.filter(key=CONFIG_KEY, value=line).count() == 1:
            return
        MiscConfig.objects.filter(key__in=(CONFIG_KEY, 'problemset_public_key')).delete()
        MiscConfig.objects.create(key=CONFIG_KEY, value=line)
        self.stdout.write('public key %s' % sealed.fingerprint(sealed.parse_public_key(line)))
