import os
import shutil
import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings

from judge.models.tests.util import create_user


class MediaReportTests(TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        for name in ('avatars/used.jpg', 'avatars/lost.jpg', 'martor/picture.png'):
            os.makedirs(os.path.dirname(os.path.join(self.root, name)), exist_ok=True)
            with open(os.path.join(self.root, name), 'wb') as handle:
                handle.write(b'x')
        profile = create_user(username='azamat').profile
        profile.avatar = 'avatars/used.jpg'
        profile.save()

    def test_unused_files_are_listed_and_nothing_is_removed(self):
        out = StringIO()
        with override_settings(MEDIA_ROOT=self.root):
            call_command('media_report', '--list', stdout=out)
        self.assertIn('avatars/lost.jpg', out.getvalue())
        self.assertNotIn('avatars/used.jpg', out.getvalue())
        self.assertNotIn('martor/picture.png', out.getvalue())
        self.assertTrue(os.path.exists(os.path.join(self.root, 'avatars', 'lost.jpg')))
