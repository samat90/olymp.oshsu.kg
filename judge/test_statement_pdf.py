"""PDF statements: what is accepted, who can download the file, where it is shown and that old files go away."""
import os
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models import Problem, ProblemGroup, ProblemType, TeacherProblem
from judge.models.tests.util import create_problem, create_user
from judge.test_teacher_problems import TeacherCase
from judge.utils import statement_pdf
from judge.utils.statement_pdf import set_statement_pdf, validate_pdf

PDF = b'%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n'


def pdf(name='statement.pdf', data=PDF):
    return SimpleUploadedFile(name, data, content_type='application/pdf')


class PdfFolderMixin:
    """Every test keeps its files in a temporary folder, never in the real problems folder."""

    def use_temporary_folder(self):
        folder = tempfile.mkdtemp()
        settings_override = override_settings(DMOJ_PROBLEM_DATA_ROOT=folder)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.addCleanup(shutil.rmtree, folder, True)
        self.pdf_folder = os.path.join(folder, statement_pdf.FOLDER)

    def stored(self):
        return sorted(os.listdir(self.pdf_folder)) if os.path.isdir(self.pdf_folder) else []


class ValidateTest(TestCase):
    def test_accepts_a_pdf(self):
        validate_pdf(pdf())
        validate_pdf(None)

    def test_rejects_other_files(self):
        for upload in (pdf('statement.docx'), pdf(data=b'<html>not a pdf</html>'),
                       pdf(data=PDF + b'0' * statement_pdf.MAX_SIZE)):
            with self.assertRaises(ValidationError):
                validate_pdf(upload)

    def test_check_does_not_eat_the_file(self):
        upload = pdf()
        validate_pdf(upload)
        self.assertEqual(upload.read(), PDF)


@override_settings(LANGUAGE_CODE='ru')
class DownloadTest(PdfFolderMixin, TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        self.use_temporary_folder()
        self.public = create_problem('pdfopen', name='Открытая', is_public=True)
        self.hidden = create_problem('pdfhide', name='Скрытая', is_public=False)
        set_statement_pdf(self.public, pdf())
        set_statement_pdf(self.hidden, pdf())

    def get(self, problem):
        return self.client.get(reverse('problem_statement_pdf', args=(problem.code,)))

    def test_file_is_kept_outside_media_under_a_random_name(self):
        names = self.stored()
        self.assertEqual(len(names), 2)
        for name in names:
            self.assertRegex(name, r'^[0-9a-f]{32}\.pdf$')

    def test_anyone_who_can_open_the_problem_gets_the_pdf(self):
        response = self.get(self.public)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(b''.join(response.streaming_content), PDF)
        self.assertIn('pdfopen.pdf', response['Content-Disposition'])

    def test_hidden_problem_pdf_is_not_given_away(self):
        self.assertEqual(self.get(self.hidden).status_code, 404)
        self.client.force_login(create_user(username='stranger'))
        self.assertEqual(self.get(self.hidden).status_code, 404)

    def test_author_of_a_hidden_problem_gets_it(self):
        author = create_user(username='pdfauthor')
        self.hidden.authors.add(author.profile)
        self.client.force_login(author)
        self.assertEqual(self.get(self.hidden).status_code, 200)

    def test_problem_without_pdf(self):
        plain = create_problem('pdfnone', is_public=True)
        self.assertEqual(self.get(plain).status_code, 404)
        self.assertEqual(self.client.get('/problem/nosuchproblem/statement.pdf').status_code, 404)

    def test_link_in_the_list_and_button_on_the_page(self):
        create_problem('pdfnone2', name='Без PDF', is_public=True)
        link = reverse('problem_statement_pdf', args=('pdfopen',))
        self.assertContains(self.client.get(reverse('problem_list')), link)
        self.assertNotContains(self.client.get(reverse('problem_list')),
                               reverse('problem_statement_pdf', args=('pdfnone2',)))
        page = self.client.get(reverse('problem_detail', args=('pdfopen',)))
        self.assertContains(page, link)
        self.assertContains(page, 'Условие в PDF')

    def test_opens_in_the_browser_or_downloads(self):
        self.assertTrue(self.get(self.public)['Content-Disposition'].startswith('inline'))
        url = reverse('problem_statement_pdf', args=(self.public.code,))
        response = self.client.get(url + '?download=1')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Disposition'].startswith('attachment'))
        self.assertIn('pdfopen.pdf', response['Content-Disposition'])
        self.assertEqual(self.client.get(url.replace('pdfopen', 'pdfhide') + '?download=1').status_code, 404)

    def test_pdf_block_is_apart_from_the_title(self):
        page = self.client.get(reverse('problem_detail', args=('pdfopen',))).content.decode()
        link = reverse('problem_statement_pdf', args=('pdfopen',))
        title = page[page.index('class="problem-title"'):page.index('class="info-float"')]
        self.assertNotIn(link, title)
        card = page[page.index('class="statement-pdf-card"'):]
        card = card[:card.index('</div>\n</div>')]
        self.assertIn('href="%s"' % link, card)
        self.assertIn('href="%s?download=1"' % link, card)
        self.assertIn('Открыть', card)
        self.assertIn('Скачать', card)
        # The block stands right above the statement text.
        self.assertLess(page.index('class="content-description'), page.index('class="statement-pdf-card"'))

    def test_no_pdf_block_without_a_pdf(self):
        create_problem('pdfnone3', name='Без файла', is_public=True)
        page = self.client.get(reverse('problem_detail', args=('pdfnone3',))).content.decode()
        self.assertNotIn('statement-pdf-card', page)
        self.assertNotIn('Условие в PDF', page)

    def test_editor_links_the_pdf(self):
        self.client.force_login(create_user(username='pdfsolver'))
        link = reverse('problem_statement_pdf', args=('pdfopen',))
        editor = self.client.get(reverse('problem_submit', args=('pdfopen',)))
        self.assertEqual(editor.status_code, 200)
        self.assertContains(editor, 'class="oe-statement-pdf" href="%s"' % link)
        self.assertContains(editor, 'Условие в PDF')
        create_problem('pdfnone4', name='Без файла', is_public=True)
        plain = self.client.get(reverse('problem_submit', args=('pdfnone4',)))
        self.assertEqual(plain.status_code, 200)
        self.assertNotContains(plain, 'oe-statement-pdf')

    def test_old_files_are_deleted(self):
        self.assertEqual(len(self.stored()), 2)
        set_statement_pdf(self.public, pdf(data=PDF + b'% new'))
        self.assertEqual(len(self.stored()), 2)
        self.public.refresh_from_db()
        with self.public.statement_pdf.open('rb') as handle:
            self.assertTrue(handle.read().endswith(b'% new'))
        set_statement_pdf(self.public, remove=True)
        self.assertEqual(len(self.stored()), 1)
        Problem.objects.get(code='pdfhide').delete()
        self.assertEqual(self.stored(), [])

    def test_nothing_given_changes_nothing(self):
        before = self.stored()
        set_statement_pdf(self.public)
        self.assertEqual(self.stored(), before)


class TeacherPdfTest(PdfFolderMixin, TeacherCase):
    def setUp(self):
        super().setUp()
        self.use_temporary_folder()

    def test_teacher_uploads_replaces_and_removes_the_pdf(self):
        problem = self.create(statement_pdf=pdf(), is_public='on')
        self.assertTrue(problem.statement_pdf)
        self.assertEqual(len(self.stored()), 1)
        url = reverse('my_problem_edit', args=(problem.code,))
        page = self.client.get(url)
        self.assertContains(page, reverse('problem_statement_pdf', args=(problem.code,)))
        self.assertContains(page, 'name="remove_pdf"')

        # Saving without a new file keeps the PDF.
        self.client.post(url, self.form(archive=None, is_public='on'))
        problem.refresh_from_db()
        self.assertTrue(problem.statement_pdf)

        self.client.post(url, self.form(archive=None, is_public='on', statement_pdf=pdf(data=PDF + b'% v2')))
        problem.refresh_from_db()
        self.assertEqual(len(self.stored()), 1)

        self.client.post(url, self.form(archive=None, is_public='on', remove_pdf='on'))
        problem.refresh_from_db()
        self.assertFalse(problem.statement_pdf)
        self.assertEqual(self.stored(), [])

    def test_teacher_gets_an_error_for_a_wrong_file(self):
        self.sign_in(self.teacher)
        response = self.client.post(reverse('my_problem_new'), self.form(statement_pdf=pdf('a.pdf', b'hello')))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Это не PDF-файл.')
        self.assertFalse(TeacherProblem.objects.exists())
        self.assertEqual(self.stored(), [])


@override_settings(LANGUAGE_CODE='ru')
class AdminPdfTest(PdfFolderMixin, TestCase):
    def setUp(self):
        self.use_temporary_folder()
        ProblemGroup.objects.get_or_create(name='training', defaults={'full_name': 'training'})
        ProblemType.objects.get_or_create(name='Графы', defaults={'full_name': 'Графы'})

    def test_admin_form_has_the_field(self):
        admin = create_user(username='pdfadmin', is_superuser=True, is_staff=True)
        self.client.force_login(admin)
        problem = create_problem('pdfadm', is_public=True)
        page = self.client.get(reverse('admin:judge_problem_change', args=(problem.id,)))
        self.assertContains(page, 'name="statement_pdf"')
        self.assertContains(page, 'multipart/form-data')


class PdfCardCssTest(SimpleTestCase):
    def test_card_and_phone_rule(self):
        css = (Path(settings.BASE_DIR) / 'resources' / 'modern.css').read_text(encoding='utf-8')
        start = css.index('.statement-pdf-card {')
        block = css[start:css.index('.oe-statement-pdf', start)]
        self.assertIn('border-left: 4px solid #d40e13', block)
        self.assertIn('background: var(--ui-surface-2)', block)
        phone = block[block.index('@media (max-width: 600px)'):]
        self.assertIn('.statement-pdf-card { flex-wrap: wrap; }', phone)
        self.assertIn('.statement-pdf-actions { width: 100%; }', phone)
        self.assertIn('min-height: 44px', phone)
        self.assertIn('.oe-statement-pdf { white-space: nowrap; }', css)
