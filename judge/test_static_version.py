"""The ?v= cache-buster on the site's own CSS and JS changes when any of them changes."""
import os
import tempfile

from django.test import SimpleTestCase, override_settings

from judge import template_context


class StaticVersionTest(SimpleTestCase):
    def test_every_own_folder_counts(self):
        with tempfile.TemporaryDirectory() as base:
            resources = os.path.join(base, 'resources')
            for folder in ('notifications', 'messages', 'libs'):
                os.makedirs(os.path.join(resources, folder))

            def touch(rel, when):
                path = os.path.join(resources, rel)
                open(path, 'w').close()
                os.utime(path, (when, when))

            touch('modern.css', 1000)
            touch('contest-rules.js', 1100)
            touch(os.path.join('notifications', 'notifications.css'), 1200)
            touch(os.path.join('messages', 'messages.css'), 1300)
            touch(os.path.join('libs', 'jquery.js'), 9999)
            touch(os.path.join('messages', 'photo.png'), 8888)
            with override_settings(BASE_DIR=base, STATIC_ROOT=None):
                # The newest own style counts; outside libraries and pictures do not.
                self.assertEqual(template_context._compute_static_version(), '1300')
                touch(os.path.join('notifications', 'notifications.css'), 1400)
                self.assertEqual(template_context._compute_static_version(), '1400')
