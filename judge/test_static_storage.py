"""Static addresses carry a hash of the file, so browsers fetch a changed script or style at once."""
import os
import tempfile

from django.contrib.staticfiles.storage import staticfiles_storage
from django.templatetags.static import static
from django.test import SimpleTestCase, override_settings

from judge.utils import static_storage
from judge.utils.static_storage import VersionedStaticFilesStorage


class VersionedStaticTest(SimpleTestCase):
    def test_site_uses_versioned_storage(self):
        self.assertIsInstance(staticfiles_storage, VersionedStaticFilesStorage)

    def test_hash_follows_the_content(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'app.js')
            with open(path, 'w') as f:
                f.write('one')
            storage = VersionedStaticFilesStorage(location=root, base_url='/static/')
            first = storage.url('app.js')
            self.assertRegex(first, r'^/static/app\.js\?v=[0-9a-f]{10}$')
            self.assertEqual(storage.url('app.js'), first)
            with open(path, 'w') as f:
                f.write('two, longer')
            static_storage._hashes.clear()
            self.assertNotEqual(storage.url('app.js'), first)

    def test_missing_file_and_folder_stay_plain(self):
        with tempfile.TemporaryDirectory() as root:
            storage = VersionedStaticFilesStorage(location=root, base_url='/static/')
            self.assertEqual(storage.url('nothing.js'), '/static/nothing.js')
            self.assertEqual(storage.url('games/cosmos/'), '/static/games/cosmos/')

    @override_settings(STATIC_ROOT=None)
    def test_source_files_before_collectstatic(self):
        self.assertRegex(static('editor/olymp-editor.js'), r'\?v=[0-9a-f]{10}$')

    @override_settings(STATIC_ROOT=None)
    def test_widget_scripts_are_versioned(self):
        from martor.widgets import AdminMartorWidget
        from django_ace.widgets import AceWidget
        for media in (AdminMartorWidget().media, AceWidget().media):
            for url in media._js:
                self.assertRegex(static(url) if not url.startswith('/') else url, r'\?v=[0-9a-f]{10}$')
        rendered = str(AdminMartorWidget().media)
        self.assertIn('martor/js/martor.js?v=', rendered)
