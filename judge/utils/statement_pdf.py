"""PDF statements uploaded for a problem: problems from paper olympiads and scans.

The files are kept next to the test data, outside the public media folder, and the site hands them out only to
those who can open the problem. Otherwise the statement of a problem from a future olympiad could be downloaded
before the start.
"""
import os
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext as _

MAX_SIZE = 10 * 1024 * 1024
FOLDER = '.statement-pdf'


@deconstructible
class StatementPdfStorage(FileSystemStorage):
    """A folder inside the problem data root; read from the settings each time, so tests can move it."""

    def __init__(self):
        super().__init__()

    @property
    def base_location(self):
        return os.path.join(settings.DMOJ_PROBLEM_DATA_ROOT, FOLDER)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def url(self, name):
        raise ValueError('PDF statements are served by the problem_statement_pdf view.')


statement_pdf_storage = StatementPdfStorage()


def statement_pdf_name(instance, filename):
    """A random name, so that a file cannot be guessed and a new upload never serves an old cached copy."""
    return '%s.pdf' % uuid4().hex


def validate_pdf(upload):
    if not upload:
        return
    if not upload.name.lower().endswith('.pdf'):
        raise ValidationError(_('Загрузите файл в формате PDF.'))
    if upload.size > MAX_SIZE:
        raise ValidationError(_('PDF-файл больше 10 МБ.'))
    position = upload.tell() if hasattr(upload, 'tell') else 0
    try:
        upload.seek(0)
        head = upload.read(5)
    finally:
        upload.seek(position)
    if head != b'%PDF-':
        raise ValidationError(_('Это не PDF-файл.'))


def delete_file(name):
    if name and statement_pdf_storage.exists(name):
        statement_pdf_storage.delete(name)


def set_statement_pdf(problem, upload=None, remove=False):
    """Puts a new PDF on the problem or takes it off. The old file is deleted by the signals in judge/signals.py."""
    if upload:
        problem.statement_pdf = upload
    elif remove:
        problem.statement_pdf = None
    else:
        return
    problem.save(update_fields=['statement_pdf'])
