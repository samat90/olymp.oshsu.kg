"""Files sent as answers to a question «Файл» of a form.

They are kept in the media folder (it is in the backups and the deploy leaves it alone), one folder per form, under
random names nobody can guess; the original name is only in the answer. The content must match the extension (no
programs under a picture's name), a form has a limit of space, and the file goes away with its answer
(judge.signals). The site gives them out only to the person who sent the file and to whoever checks the form
(judge.views.exam.answer_file), always as a download.
"""
import os
import secrets

from django.conf import settings
from django.utils.translation import gettext as _

IMAGES = ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.heic', '.bmp')
DOCUMENTS = ('.pdf', '.doc', '.docx', '.odt', '.rtf', '.txt', '.xls', '.xlsx', '.ods', '.csv', '.ppt', '.pptx',
             '.odp', '.md')
ARCHIVES = ('.zip', '.rar', '.7z')
CODE = ('.py', '.cpp', '.c', '.h', '.java', '.pas', '.js', '.cs', '.kt', '.go', '.rs', '.sql', '.ipynb')
KINDS = {
    'image': IMAGES, 'pdf': ('.pdf',), 'document': DOCUMENTS, 'archive': ARCHIVES,
    'any': IMAGES + DOCUMENTS + ARCHIVES + CODE,
}
MAX_MB = 10
MAX_FORM_MB = 2048         # all the files of one form
ZIPPED = ('.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp', '.zip')
PROGRAMS = (b'MZ', b'\x7fELF', b'#!', b'\xca\xfe\xba\xbe', b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe')


class FileError(Exception):
    pass


def root():
    return getattr(settings, 'FORM_FILES_ROOT', None) or os.path.join(settings.MEDIA_ROOT, 'form-files')


def accept(kind):
    """The `accept` attribute of the file field on the page."""
    return ','.join(KINDS.get(kind, KINDS['any']))


def store(exam_id, upload, spec):
    """Saves an uploaded file for a question with `spec` ({'kind', 'size'}); the stored answer value."""
    if upload is None:
        raise FileError(_('Выберите файл'))
    name = os.path.basename(str(upload.name or 'file')).strip()[:120] or 'file'
    ext = os.path.splitext(name)[1].lower()
    if ext not in KINDS.get(spec.get('kind'), KINDS['any']):
        raise FileError(_('Такой файл не подходит'))
    limit = min(int(spec.get('size') or MAX_MB), MAX_MB) * 1024 * 1024
    if upload.size > limit:
        raise FileError(_('Файл больше %d МБ') % (limit // (1024 * 1024)))
    head = b''
    for chunk in upload.chunks():
        head = chunk[:16]
        break
    if not content_fits(head, ext):
        raise FileError(_('Файл повреждён или не того типа'))
    folder = os.path.join(root(), str(int(exam_id)))
    if used(folder) + upload.size > MAX_FORM_MB * 1024 * 1024:
        raise FileError(_('Место для файлов этой формы закончилось'))
    relative = '%d/%s%s' % (int(exam_id), secrets.token_hex(16), ext)
    path = os.path.join(root(), relative)
    os.makedirs(folder, exist_ok=True)
    part = path + '.part'
    try:
        with open(part, 'wb') as out:
            for chunk in upload.chunks():
                out.write(chunk)
        os.replace(part, path)
    except OSError:
        if os.path.exists(part):
            os.remove(part)
        raise FileError(_('Не удалось сохранить файл'))
    return {'file': relative, 'name': name, 'size': upload.size}


def content_fits(head, ext):
    """The first bytes agree with the extension: a picture is a picture, a PDF a PDF, and no program hides
    under any name."""
    if not head or head.startswith(PROGRAMS):
        return False
    if ext in ('.jpg', '.jpeg'):
        return head.startswith(b'\xff\xd8\xff')
    if ext == '.png':
        return head.startswith(b'\x89PNG')
    if ext == '.gif':
        return head.startswith(b'GIF8')
    if ext == '.webp':
        return head.startswith(b'RIFF') and head[8:12] == b'WEBP'
    if ext == '.bmp':
        return head.startswith(b'BM')
    if ext == '.pdf':
        return head.startswith(b'%PDF')
    if ext in ZIPPED:
        return head.startswith(b'PK')
    if ext == '.rar':
        return head.startswith(b'Rar!')
    if ext == '.7z':
        return head.startswith(b"7z\xbc\xaf")
    return True


def used(folder):
    """Bytes the files of one form take."""
    total = 0
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_file():
                    total += entry.stat().st_size
    except OSError:
        return 0
    return total


def path_of(value):
    """The file of a stored answer, or None (missing, or a name that leads out of the folder)."""
    if not isinstance(value, dict) or not isinstance(value.get('file'), str):
        return None
    base = os.path.realpath(root())
    path = os.path.realpath(os.path.join(base, value['file']))
    if not path.startswith(base + os.sep) or not os.path.isfile(path):
        return None
    return path


def remove(value):
    path = path_of(value)
    if path:
        try:
            os.remove(path)
        except OSError:
            pass
