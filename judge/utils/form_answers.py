"""The answers of a form as in Google Forms: a summary with charts, every answer to one question, one response at a
time, and the answer table for Excel."""
import math
from datetime import date

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import ExamAnswer, ExamAttempt, QuizQuestion as Question
from judge.utils.excel import safe_cell
from judge.utils.exams import answerable, entry_of, pool_questions, settings_of, value_text

PIE_TYPES = (Question.SINGLE, Question.DROPDOWN, Question.POLL, Question.TRUEFALSE)
CHOICE_TYPES = PIE_TYPES + (Question.MULTI,)
NUMBER_TYPES = (Question.NUMBER, Question.SLIDER, Question.SCALE)
LIST_LIMIT = 50       # answers shown at once in a card
LIST_CAP = 1000       # answers kept for «more»
FILE_CAP = 500
PALETTE = ('#3b6fd8', '#e8743b', '#19a979', '#f2b134', '#945ecf', '#13a4b4', '#d64d6f', '#6f8a2f', '#c27c1f',
           '#5c6bc0', '#8d99ae')
PIE_C = 100            # the pie is drawn in a 200 x 200 box
PIE_R = 96


def is_choice(entry):
    return entry['type'] in CHOICE_TYPES or (entry['type'] == Question.CODE and not entry.get('input'))


def is_pie(entry):
    return entry['type'] in PIE_TYPES or (entry['type'] == Question.CODE and not entry.get('input'))


def done_attempts(exam):
    """The handed-in responses, the first one first, as Google Forms numbers them."""
    attempts = list(exam.attempts.filter(status__in=ExamAttempt.DONE).select_related('profile__user')
                    .order_by('submitted', 'id'))
    for attempt in attempts:
        attempt.exam = exam     # attempt.name reads the settings of the form
    return attempts


def form_entries(exam, attempts):
    """The questions of the form in its order (sections too); questions that only variants have (from the bank or
    deleted since) go last."""
    cfg = settings_of(exam)
    entries, seen = [], set()
    for question in pool_questions(exam.pool):
        entries.append(entry_of(question, 'summary', cfg))
        seen.add(question.id)
    for attempt in attempts:
        for entry in attempt.variant:
            if entry['qid'] not in seen:
                seen.add(entry['qid'])
                entries.append(entry)
    return entries


def numbered(entries):
    """(number, entry) for the questions, sections not counted (number 0)."""
    result, number = [], 0
    for entry in entries:
        if answerable(entry):
            number += 1
            result.append((number, entry))
        else:
            result.append((0, entry))
    return result


def title_of(entry):
    return ' '.join((entry.get('source_text') or '').split())


def shown_text(entry, value):
    """An answer as a line of text for the page: a date as 01.05.2010."""
    if entry['type'] == Question.DATE and isinstance(value, str) and len(value) == 10:
        return '%s.%s.%s' % (value[8:10], value[5:7], value[:4])
    return ' '.join(value_text(entry, value).split())


def answers_by_entry(attempts):
    """{qid: [(entry, answer)]} of every given answer of the responses."""
    by_id = {attempt.id: attempt for attempt in attempts}
    result = {}
    answers = ExamAnswer.objects.filter(attempt_id__in=list(by_id), value__isnull=False).order_by('answered', 'id')
    for answer in answers:
        attempt = by_id[answer.attempt_id]
        answer.attempt = attempt
        if answer.index >= len(attempt.variant):
            continue
        entry = attempt.variant[answer.index]
        result.setdefault(entry['qid'], []).append((entry, answer))
    return result


# ---------------------------------------------------------------- «Сводка»

def form_summary(exam, attempts):
    """One card for every question of the form in its order: a pie for one choice, bars for several, columns for
    a scale, a table for a grid, the answers themselves for the rest."""
    given = answers_by_entry(attempts)
    result = []
    for number, entry in numbered(form_entries(exam, attempts)):
        row = summary_row(entry)
        row['number'] = number
        for answer_entry, answer in given.get(entry['qid'], ()):
            add_to_summary(row, answer_entry, answer)
        finish_summary(row)
        result.append(row)
    return result


def summary_row(entry):
    t = entry['type']
    row = {'qid': entry['qid'], 'type': t, 'text': title_of(entry), 'count': 0, 'number': 0,
           'points': entry.get('points') or 0, 'scored': 0, 'earned': 0.0}
    if t == Question.SECTION:
        row.update(kind='section', title=entry.get('title') or '')
    elif is_choice(entry):
        correct = set((entry.get('key') or {}).get('correct') or [])
        labels = entry.get('labels') or {}
        row.update(kind='pie' if is_pie(entry) else 'bars',
                   bars=[{'id': i, 'label': labels[str(i)], 'count': 0, 'correct': i in correct}
                         for i in sorted(int(k) for k in labels)])
    elif t == Question.SCALE:
        scale = entry['scale']
        row.update(kind='scale', bars=[{'id': v, 'label': str(v), 'count': 0}
                                       for v in range(scale['min'], scale['max'] + 1)],
                   left=scale.get('left'), right=scale.get('right'), total=0)
    elif t == Question.GRID:
        grid = entry['grid']
        row.update(kind='grid', cols=grid['cols'],
                   grid=[{'label': r, 'counts': [0] * len(grid['cols'])} for r in grid['rows']])
    elif t == Question.FILE:
        row.update(kind='files', files=[])
    else:
        row.update(kind='list', values={}, numbers=[])
    return row


def add_to_summary(row, entry, answer):
    value = answer.value
    row['count'] += 1
    kind = row['kind']
    if entry.get('scored') and entry.get('points') and not answer.needs_review:
        row['scored'] += 1
        row['earned'] += min(answer.points / entry['points'], 1)
    if kind in ('pie', 'bars', 'scale'):
        by_id = {bar['id']: bar for bar in row['bars']}
        for pick in (value if isinstance(value, list) else [value]):
            if pick in by_id:
                by_id[pick]['count'] += 1
        if kind == 'scale' and isinstance(value, int):
            row['total'] += value
    elif kind == 'grid' and isinstance(value, list):
        for r, cell in enumerate(value[:len(row['grid'])]):
            for c in (cell if isinstance(cell, list) else [cell]):
                if isinstance(c, int) and 0 <= c < len(row['cols']):
                    row['grid'][r]['counts'][c] += 1
    elif kind == 'files':
        if len(row['files']) < FILE_CAP and isinstance(value, dict):
            row['files'].append({'answer': answer.id, 'name': value.get('name') or '', 'who': answer.attempt.name})
    elif kind == 'list':
        text = shown_text(entry, value)[:300]
        if text:
            item = row['values'].setdefault(text.lower(), {'text': text, 'count': 0})
            item['count'] += 1
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            row['numbers'].append(value)


def finish_summary(row):
    kind = row['kind']
    row['right_share'] = round(100 * row['earned'] / row['scored']) if row['scored'] else None
    if kind in ('pie', 'bars', 'scale'):
        count = row['count']
        top = max([bar['count'] for bar in row['bars']] + [1])
        for bar in row['bars']:
            bar['share'] = round(100 * bar['count'] / count, 1) if count else 0
            bar['width'] = round(100 * bar['count'] / count) if count else 0
            bar['height'] = round(100 * bar['count'] / top)
        if kind == 'pie':
            row['slices'] = pie(row['bars'])
        if kind == 'scale':
            row['average'] = round(row['total'] / count, 2) if count else None
    elif kind == 'grid':
        top = max([max(r['counts'] or [0]) for r in row['grid']] + [1])
        for r in row['grid']:
            r['cells'] = [{'count': n, 'alpha': round(n / top, 2)} for n in r['counts']]
    elif kind == 'list':
        values = sorted(row.pop('values').values(), key=lambda v: -v['count'])
        row['items'] = values[:LIST_LIMIT]
        row['extra'] = values[LIST_LIMIT:LIST_CAP]
        row['more'] = max(len(values) - LIST_CAP, 0)
        numbers = row.pop('numbers')
        row['average'] = round(sum(numbers) / len(numbers), 2) if numbers else None


def _f(number):
    return ('%.2f' % number).rstrip('0').rstrip('.')


def pie(bars):
    """The slices of a pie as SVG paths, the first one from the top clockwise; every option gets its colour."""
    total = sum(bar['count'] for bar in bars)
    slices, angle = [], -90.0
    for n, bar in enumerate(bars):
        bar['color'] = PALETTE[n % len(PALETTE)]
        if not bar['count'] or not total:
            continue
        sweep = 360.0 * bar['count'] / total
        piece = {'color': bar['color'], 'label': bar['label'], 'share': round(100 * bar['count'] / total, 1),
                 'full': sweep > 359.9}
        start, end = math.radians(angle), math.radians(angle + sweep)
        piece['d'] = 'M%d %dL%s %sA%d %d 0 %d 1 %s %sZ' % (
            PIE_C, PIE_C, _f(PIE_C + PIE_R * math.cos(start)), _f(PIE_C + PIE_R * math.sin(start)), PIE_R, PIE_R,
            1 if sweep > 180 else 0, _f(PIE_C + PIE_R * math.cos(end)), _f(PIE_C + PIE_R * math.sin(end)))
        if piece['full']:
            piece['tx'] = piece['ty'] = PIE_C
        elif sweep >= 20:
            middle = math.radians(angle + sweep / 2)
            piece['tx'] = _f(PIE_C + PIE_R * .62 * math.cos(middle))
            piece['ty'] = _f(PIE_C + PIE_R * .62 * math.sin(middle))
        slices.append(piece)
        angle += sweep
    return slices


def insights(attempts, graded):
    """The average result and its spread over the responses of a graded form."""
    if not graded:
        return None
    percents = [a.percent for a in attempts if a.max_score]
    if not percents:
        return None
    bins = [0] * 10
    for value in percents:
        bins[min(int(value // 10), 9)] += 1
    top = max(bins) or 1
    return {'average': round(sum(percents) / len(percents), 1),
            'bins': [{'label': '%d' % (n * 10), 'count': c, 'height': round(100 * c / top)}
                     for n, c in enumerate(bins)]}


# ---------------------------------------------------------------- «Вопрос»

def question_list(entries):
    """The questions to choose from: (number, entry), sections left out."""
    return [(number, entry) for number, entry in numbered(entries) if number]


def question_answers(attempts, qid):
    """Every answer to one question, the same ones together, the most frequent first; files one by one."""
    indexes = {}
    for attempt in attempts:
        for index, entry in enumerate(attempt.variant):
            if entry['qid'] == qid:
                indexes[attempt.id] = index
    if not indexes:
        return {'count': 0, 'groups': [], 'files': []}
    by_id = {attempt.id: attempt for attempt in attempts}
    query = Q()
    for index in set(indexes.values()):
        query |= Q(index=index, attempt_id__in=[a for a, i in indexes.items() if i == index])
    groups, files, count = {}, [], 0
    for answer in ExamAnswer.objects.filter(query, value__isnull=False).order_by('answered', 'id'):
        attempt = by_id[answer.attempt_id]
        answer.attempt = attempt
        entry = attempt.variant[answer.index]
        count += 1
        if entry['type'] == Question.FILE:
            if isinstance(answer.value, dict):
                files.append({'answer': answer.id, 'name': answer.value.get('name') or '', 'who': attempt.name})
            continue
        text = shown_text(entry, answer.value)
        if text:
            group = groups.setdefault(text.lower(), {'text': text, 'count': 0})
            group['count'] += 1
    return {'count': count, 'groups': sorted(groups.values(), key=lambda g: -g['count']), 'files': files}


# ---------------------------------------------------------------- «Отдельные ответы»

def response_rows(attempt):
    """The questions of one response with its answers, ready to show as the filled form."""
    by_index = {a.index: a for a in attempt.answers.all()}
    rows, number = [], 0
    for index, entry in enumerate(attempt.variant):
        answer = by_index.get(index)
        value = answer.value if answer else None
        row = {'index': index, 'entry': entry, 'answer': answer, 'kind': 'text', 'value': value}
        if not answerable(entry):
            row['kind'] = 'section'
            rows.append(row)
            continue
        number += 1
        row['number'] = number
        row['title'] = title_of(entry)
        if is_choice(entry) and entry['type'] != Question.DROPDOWN:
            picked = set(value if isinstance(value, list) else [value])
            labels = entry.get('labels') or {}
            row['kind'] = 'choice'
            row['multi'] = entry['type'] == Question.MULTI
            row['options'] = [{'text': labels.get(str(o['id'])) or o.get('text') or '', 'image': o.get('image'),
                               'on': o['id'] in picked} for o in entry.get('options') or []]
        elif entry['type'] == Question.SCALE:
            scale = entry['scale']
            row['kind'] = 'scale'
            row['scale'] = {'left': scale.get('left'), 'right': scale.get('right'),
                            'values': [{'v': v, 'on': v == value} for v in range(scale['min'], scale['max'] + 1)]}
        elif entry['type'] == Question.GRID:
            grid = entry['grid']
            cells = value if isinstance(value, list) else []
            lines = []
            for r, label in enumerate(grid['rows']):
                cell = cells[r] if r < len(cells) else None
                picks = set(cell) if isinstance(cell, list) else {cell}
                lines.append({'label': label, 'cells': [c in picks for c in range(len(grid['cols']))]})
            row['kind'] = 'grid'
            row['grid'] = {'cols': grid['cols'], 'rows': lines, 'multi': grid.get('multi')}
        elif entry['type'] == Question.FILE:
            row['kind'] = 'file'
            row['text'] = value.get('name') if isinstance(value, dict) else ''
        elif isinstance(value, str) and entry['type'] != Question.DATE:
            row['text'] = value.strip()       # a paragraph keeps its lines
        else:
            row['text'] = shown_text(entry, value) if value is not None else ''
        rows.append(row)
    return rows


# ---------------------------------------------------------------- Excel

def excel_value(entry, value):
    """A cell of the answer table: a date as a date, numbers as numbers, the rest as readable text."""
    if value is None:
        return None
    t = entry['type']
    if t == Question.DATE and isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    if t in NUMBER_TYPES and isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return safe_cell(value_text(entry, value)) or None


def local_time(moment):
    """A naive local time: Excel keeps no time zones."""
    return timezone.localtime(moment).replace(tzinfo=None) if moment else None


def answer_table(exam, attempts, graded, file_url):
    """The answer table of a form: a header and one row for every response. Returns (header, rows, kinds), where
    kinds tells the column of each cell: 'time', 'date', 'long' (a question) or ''."""
    entries = [entry for entry in form_entries(exam, attempts) if answerable(entry)]
    anonymous = bool((exam.settings or {}).get('anonymous'))
    groups = any(attempt.guest_group for attempt in attempts)
    header, kinds = [_('Отметка времени')], ['time']
    if graded:
        header += [_('Баллы'), _('Из'), _('Оценка')]
        kinds += ['', '', '']
    if not anonymous:
        header += [_('ФИО'), _('Логин')]
        kinds += ['', '']
        if groups:
            header.append(_('Группа'))
            kinds.append('')
    for entry in entries:
        header.append(safe_cell(title_of(entry)[:1000]))
        kinds.append('date' if entry['type'] == Question.DATE else 'long')
    columns = {entry['qid']: n for n, entry in enumerate(entries)}
    rows = []
    answers = {}
    for answer in ExamAnswer.objects.filter(attempt_id__in=[a.id for a in attempts], value__isnull=False):
        answers.setdefault(answer.attempt_id, []).append(answer)
    for attempt in attempts:
        row = [local_time(attempt.submitted)]
        if graded:
            row += [attempt.score, attempt.max_score, attempt.grade or None]
        if not anonymous:
            row += [safe_cell(attempt.name), safe_cell(attempt.profile.user.username if attempt.profile_id else '')]
            if groups:
                row.append(safe_cell(attempt.guest_group))
        cells, links = [None] * len(entries), {}
        for answer in answers.get(attempt.id, ()):
            if answer.index >= len(attempt.variant):
                continue
            entry = attempt.variant[answer.index]
            n = columns.get(entry['qid'])
            if n is None:
                continue
            cells[n] = excel_value(entry, answer.value)
            if entry['type'] == Question.FILE and file_url:
                links[len(row) + n] = file_url(answer)
        rows.append((row + cells, links))
    return header, rows, kinds


def answers_sheet(sheet, exam, attempts, graded, file_url=None):
    """Fills the sheet «Ответы»: bold header, frozen first row, filter, widths, wrapped long text."""
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    header, rows, kinds = answer_table(exam, attempts, graded, file_url)
    sheet.append(header)
    wrap = Alignment(wrap_text=True, vertical='top')
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.alignment = wrap
    for values, links in rows:
        sheet.append(values)
        line = sheet.max_row
        for column, url in links.items():
            cell = sheet.cell(row=line, column=column + 1)
            cell.hyperlink = url
            cell.style = 'Hyperlink'
    for n, kind in enumerate(kinds, start=1):
        letter = get_column_letter(n)
        cells = [row[0][n - 1] for row in rows[:300]]
        if kind == 'time':
            width = 17
            for line in range(2, sheet.max_row + 1):
                sheet.cell(row=line, column=n).number_format = 'dd.mm.yyyy hh:mm'
        elif kind == 'date':
            width = max(12, min(len(str(header[n - 1])), 30))
            for line in range(2, sheet.max_row + 1):
                sheet.cell(row=line, column=n).number_format = 'dd.mm.yyyy'
        else:
            longest = max([len(str(c)) for c in cells if c is not None] + [0])
            width = min(max(longest, min(len(str(header[n - 1])), 30), 8) + 2, 60)
        sheet.column_dimensions[letter].width = width
        if kind == 'long':
            for line in range(2, sheet.max_row + 1):
                sheet.cell(row=line, column=n).alignment = wrap
    sheet.freeze_panes = 'A2'
    if rows:
        sheet.auto_filter.ref = sheet.dimensions
    return sheet
