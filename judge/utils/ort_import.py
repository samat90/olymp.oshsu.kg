"""Many ORT questions at once from an Excel or CSV file, and the template for it.

A file is added whole or not at all: with one wrong row nothing is written, so it can be corrected and sent
again without making doubles.
"""
import csv
import io
import zipfile

from django.db import transaction
from django.utils import translation
from django.utils.translation import gettext as _

from judge.models import OrtPassage, OrtSection
from judge.utils import ort_bank
from judge.utils.excel import safe_cell
from judge.utils.ort_bank import BankError, MAX_OPTIONS

MAX_FILE = 5 * 1024 * 1024
MAX_UNPACKED = 60 * 1024 * 1024
MAX_ROWS = 2000
MAX_SCANNED_ROWS = 10000  # empty rows count too
MAX_COLUMNS = 40
MAX_ERRORS = 50
LETTERS = 'АБВГДЕ'  # Cyrillic, as on the test pages: the Latin B and the Cyrillic В look the same
LANGUAGE_NAMES = {'ru': 'ru', 'русский': 'ru', 'орусча': 'ru', 'ky': 'ky', 'кыргызча': 'ky', 'кыргызский': 'ky'}
COLUMNS = ['Раздел', 'Язык', 'Тема', 'Вопрос'] + ['Вариант %d' % n for n in range(1, MAX_OPTIONS + 1)] + \
    ['Правильный', 'Пояснение', 'Заголовок текста', 'Текст для чтения']
HEADERS = {'раздел': 'section', 'язык': 'language', 'тема': 'topic', 'вопрос': 'text', 'правильный': 'correct',
           'верный': 'correct', 'правильный ответ': 'correct', 'пояснение': 'explanation',
           'заголовок текста': 'passage_title', 'текст для чтения': 'passage_text'}
HEADERS.update({'вариант %d' % n: 'option%d' % n for n in range(1, MAX_OPTIONS + 1)})
REQUIRED = ('section', 'text', 'correct', 'option1', 'option2')


def cell_text(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def excel_table(content):
    from openpyxl import load_workbook
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            unpacked = sum(item.file_size for item in archive.infolist())
    except zipfile.BadZipFile:
        raise BankError(_('Это не файл Excel (.xlsx).'))
    if unpacked > MAX_UNPACKED:
        raise BankError(_('Файл слишком большой после распаковки.'))
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = book.worksheets[0]
        rows = []
        for row in sheet.iter_rows(max_row=MAX_SCANNED_ROWS + 1, max_col=MAX_COLUMNS, values_only=True):
            rows.append([cell_text(value) for value in row])
        book.close()
    except Exception:
        # openpyxl raises many kinds of errors on a damaged file.
        raise BankError(_('Не удалось прочитать файл Excel.'))
    return rows


def csv_table(content):
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = content.decode('cp1251', errors='replace')  # Excel in Russian Windows saves CSV like this
    first = text.split('\n', 1)[0]
    delimiter = max(';,\t', key=first.count)
    rows = []
    try:
        for row in csv.reader(io.StringIO(text.replace('\x00', '')), delimiter=delimiter):
            rows.append([value.strip() for value in row[:MAX_COLUMNS]])
            if len(rows) > MAX_SCANNED_ROWS:
                break
    except csv.Error:
        raise BankError(_('Не удалось прочитать файл CSV.'))
    return rows


def read_rows(upload):
    """[(row number in the file, {field: text})] of the filled rows."""
    if upload.size > MAX_FILE:
        raise BankError(_('Файл больше 5 МБ.'))
    content = upload.read(MAX_FILE + 1)
    name = upload.name.lower()
    if name.endswith('.xlsx'):
        table = excel_table(content)
    elif name.endswith('.csv'):
        table = csv_table(content)
    else:
        raise BankError(_('Нужен файл .xlsx или .csv.'))
    if not table:
        raise BankError(_('Файл пустой.'))
    fields = [HEADERS.get(' '.join(value.lower().split())) for value in table[0]]
    if any(name not in fields for name in REQUIRED):
        raise BankError(_('В первой строке должны быть заголовки столбцов, как в шаблоне: %s.') %
                        'Раздел, Вопрос, Вариант 1, Вариант 2, Правильный')
    rows = []
    for number, values in enumerate(table[1:], 2):
        if any(values):
            rows.append((number, {field: value for field, value in zip(fields, values) if field}))
    if not rows:
        raise BankError(_('В файле нет строк с вопросами.'))
    if len(rows) > MAX_ROWS:
        raise BankError(_('Не больше %d вопросов за раз.') % MAX_ROWS)
    return rows


def section_lookup():
    """{what a teacher may write in the "section" column: section key}: the key or a title in any language."""
    found = {}
    for section in OrtSection.objects.filter(is_deleted=False):
        names = [section.key, section.title_ru, section.title_ky, section.title_en]
        for language in ('ky', 'en'):
            with translation.override(language):
                names.append(section.name)
        for name in names:
            if name:
                found[name.strip().lower()] = section.key
    return found


def parse_correct(value):
    """A place from 0: the number of the option from 1, or its Cyrillic letter."""
    value = value.strip().upper().rstrip(').')
    if len(value) == 1 and value in LETTERS:
        return LETTERS.index(value)
    if len(value) == 1 and value.isdecimal() and 1 <= int(value) <= MAX_OPTIONS:
        return int(value) - 1
    raise BankError(_('«Правильный»: укажите номер варианта от 1 до %d.') % MAX_OPTIONS)


def find_passage(row, language, profile, made):
    title = row.get('passage_title', '')
    text = row.get('passage_text', '').replace('\r\n', '\n')
    if not title:
        if text:
            raise BankError(_('У текста для чтения нужен заголовок.'))
        return None
    passage = OrtPassage.objects.filter(language=language, title=title, is_deleted=False).order_by('id').first()
    if passage is None:
        if not text:
            raise BankError(_('Текста «%s» ещё нет: добавьте столбец «Текст для чтения».') % title[:60])
        passage = ort_bank.save_passage(None, {'language': language, 'title': title, 'text': text}, profile)
        made.append(passage.id)
    elif text and text.strip() != passage.text.strip():
        raise BankError(_('Текст с заголовком «%s» уже есть и отличается. Дайте новому другой заголовок.') %
                        title[:60])
    return passage


def import_rows(rows, default_language, profile, check_only=False):
    """{'added', 'skipped' (already in the bank), 'passages', 'errors': [(row, message)], 'written'}."""
    sections = section_lookup()
    result = {'added': 0, 'skipped': 0, 'passages': 0, 'errors': [], 'written': False}
    made = []
    with transaction.atomic():
        for number, row in rows:
            try:
                section = sections.get(row.get('section', '').lower())
                if section is None:
                    raise BankError(_('Неизвестный раздел: «%s».') % row.get('section', '')[:60])
                written = row.get('language', '').lower()
                language = LANGUAGE_NAMES.get(written) if written else default_language
                if language is None:
                    raise BankError(_('Язык: напишите ru или ky.'))
                with transaction.atomic():
                    fields = ort_bank.clean_question({
                        'section': section, 'language': language, 'topic': row.get('topic', ''),
                        'text': row.get('text', ''), 'explanation': row.get('explanation', ''),
                        'options': [row.get('option%d' % n, '') for n in range(1, MAX_OPTIONS + 1)],
                        'correct': parse_correct(row.get('correct', '')),
                        'passage': find_passage(row, language, profile, made),
                    })
                if ort_bank.has_twin(fields):
                    result['skipped'] += 1
                    continue
                ort_bank.save_question(None, fields, profile, verified=False, active=True)
                result['added'] += 1
            except BankError as error:
                result['errors'].append((number, str(error)))
                if len(result['errors']) >= MAX_ERRORS:
                    break
        result['passages'] = OrtPassage.objects.filter(id__in=made).count()
        if check_only or result['errors']:
            transaction.set_rollback(True)
        else:
            result['written'] = True
    return result


def template_bytes():
    """The empty table to fill in, with an example and the list of sections on separate sheets."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    book = Workbook()
    sheet = book.active
    sheet.title = 'Вопросы'
    example = book.create_sheet('Пример')
    for target in (sheet, example):
        target.append(COLUMNS)
        for index, cell in enumerate(target[1]):
            cell.font = Font(bold=True)
            cell.alignment = Alignment(wrap_text=True, vertical='top')
            target.column_dimensions[cell.column_letter].width = 40 if index in (3, 13) else 18
        target.freeze_panes = 'A2'
    example.append(['Математика', 'ru', 'Проценты', 'Сколько будет 20% от 150?', '30', '20', '35', '15', '', '', '1',
                    '150 · 0,2 = 30', '', ''])
    example.append(['analogy', 'ru', 'Аналогии', 'КНИГА : СТРАНИЦА', 'дом : этаж', 'река : берег', 'лес : гриб',
                    'стол : стул', '', '', '1', 'Часть, из которых состоит целое.', '', ''])
    sections = book.create_sheet('Разделы')
    sections.append(['Раздел', 'Короткое имя'])
    for section in OrtSection.objects.filter(is_deleted=False):
        sections.append([safe_cell(section.title_ru), section.key])
    sections.column_dimensions['A'].width = 40
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()
