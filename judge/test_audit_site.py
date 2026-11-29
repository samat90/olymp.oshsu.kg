"""Problems found by the review of the quiz, courses, compiler files and the typing trainer."""
import io
import json
import zipfile

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.models import WorkspaceFile
from judge.models.tests.util import create_user
from judge.utils import quiz_import
from judge.utils.excel import safe_cell
from judge.views.course_edit import number


@override_settings(LANGUAGE_CODE='ru')
class SiteAuditTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='coder')
        self.client_ = Client()
        self.client_.force_login(self.user)

    def folder(self, name, parent=None):
        return WorkspaceFile.objects.create(owner=self.user.profile, name=name, is_folder=True, parent=parent)

    def api(self, name, file_id, body):
        return self.client_.post(reverse(name, args=(file_id,)), json.dumps(body), content_type='application/json')

    def test_a_folder_loop_cannot_hang_anything(self):
        a = self.folder('a')
        b = self.folder('b', a)
        WorkspaceFile.objects.filter(id=a.id).update(parent=b)  # as two racing moves could once leave it
        a.refresh_from_db()
        self.assertEqual(a.depth(), 1)
        self.assertTrue(a.is_inside(b))
        self.assertFalse(a.is_inside(self.folder('c')))

    def test_folder_cannot_move_into_its_own_child(self):
        a = self.folder('a')
        b = self.folder('b', a)
        self.assertEqual(self.api('workspace_api_move', a.id, {'parent': b.id}).status_code, 400)
        self.assertEqual(self.api('workspace_api_move', b.id, {'parent': None}).status_code, 200)

    def test_odd_json_is_refused_without_an_error(self):
        url = reverse('workspace_api_create')
        for body in ('[1, 2]', '{"name": 5}', '{"name": "a.py", "content": "x\\u0000"}'):
            response = self.client_.post(url, body, content_type='application/json')
            self.assertEqual(response.status_code, 400, body)
        response = self.client_.post(url, '{"name": "a.py", "language": ["x"]}', content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_naming_another_language_does_not_raise_the_size_limit(self):
        file = WorkspaceFile.objects.create(owner=self.user.profile, name='a.py', language='PY3')
        response = self.api('workspace_api_save', file.id, {'content': 'x' * 200000, 'language': 'NOPE'})
        self.assertEqual(response.status_code, 400)

    def test_typing_result_with_infinity_is_refused(self):
        response = self.client_.post(reverse('typing_save'),
                                     '{"mode": "test", "layout": "ru", "seconds": 10, "chars": 1e999, "errors": 0}',
                                     content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_qr_code_only_for_a_pin(self):
        self.assertEqual(Client().get(reverse('quiz_qr', args=('123456',))).status_code, 200)
        self.assertEqual(Client().get(reverse('quiz_qr', args=('9' * 3000,))).status_code, 404)

    def test_editor_numbers_survive_infinity(self):
        self.assertEqual(number('inf', 0, 10, 3), 3)

    def test_excel_text_is_never_a_formula(self):
        self.assertEqual(safe_cell('=HYPERLINK("x")'), '\'=HYPERLINK("x")')
        self.assertEqual(safe_cell('a\x02b'), 'ab')
        self.assertEqual(safe_cell(5), 5)

    def test_excel_import_refuses_an_archive_that_unpacks_into_something_huge(self):
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('xl/sharedStrings.xml', b'0' * (quiz_import.MAX_UNPACKED + 1))
        upload = SimpleUploadedFile('q.xlsx', packed.getvalue())
        with self.assertRaises(quiz_import.QuestionError):
            list(quiz_import.read_rows(upload))
