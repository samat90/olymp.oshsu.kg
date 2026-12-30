"""Courses with marks: the grading system and invitation link, the teacher's journal, the learner's marks."""
import secrets
from io import BytesIO
from urllib.parse import quote

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Value
from django.db.models.functions import Coalesce, Concat, Lower, NullIf, Trim
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import Course, CourseEnrollment, CourseGradeChange, CourseLesson, CourseMark, CourseWork
from judge.utils import code_tests, course_classes, course_grader, course_hosting, course_logic as logic, \
    course_requests, course_rules, feedback, grade_history, gradebook, projects
from judge.utils.excel import safe_cell
from judge.views.course import get_course, get_enrollment, get_led_course, guard_write, message, pin_refusal
from judge.views.course_edit import number, student_rows

JOURNAL_PAGE = 60
INVITE_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'
ROMAN = ('', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII')


def period_name(course):
    return {Course.SCHOOL: _('четверть'), Course.UNIVERSITY: _('семестр')}.get(course.kind, _('модуль'))


def period_title(course, period, cfg=None):
    cfg = cfg or gradebook.config(course)
    if cfg['show'] == 'points' and 1 <= period <= len(cfg['parts']):
        return cfg['parts'][period - 1]['title']
    return '%s %s' % (ROMAN[period], period_name(course))


def period_short(course, period, cfg):
    """I, II... or the part's own name on a course on points."""
    return period_title(course, period, cfg) if cfg['show'] == 'points' else ROMAN[period]


def year_name(cfg):
    """A course without quarters has a total, not a year."""
    return _('Год') if cfg['periods'] and cfg['show'] != 'points' else _('Итог')


def student_name(enrollment):
    return logic.full_name(enrollment.profile.user) or enrollment.profile.user.username


def shown(result, cfg):
    """What the journal prints for a result: the mark or the percent."""
    if result is None:
        return ''
    if cfg['show'] == 'none':
        return '✓'
    if cfg['show'] == 'points':
        return gradebook.points_text(result.points) if result.points is not None else '%d%%' % result.percent
    return result.mark if cfg['show'] == 'five' else result.percent


def read_period(value, cfg):
    if value == 'year' or not cfg['periods']:
        return 'year'
    return number(value, 1, cfg['periods'], 1)


# ---------------------------------------------------------------- the invitation (settings: course_settings.py)

def new_invite_code():
    while True:
        code = ''.join(secrets.choice(INVITE_ALPHABET) for _unused in range(10))
        if not Course.objects.filter(invite_code=code).exists():
            return code


@login_required
def join(request, code):
    course = get_object_or_404(Course, invite_code=code, is_deleted=False, is_hidden=False)
    if course.status != Course.PUBLISHED:
        return message(request, _('Курс ещё не опубликован.'))
    enrollment = get_enrollment(request, course)
    if request.method == 'POST':
        blocked = guard_write(request)
        if blocked:
            return blocked
        group = ' '.join(request.POST.get('group', '').split())[:30]
        if enrollment is None and not course_rules.enrollment_open(course):
            return message(request, _('Запись на курс закрыта.'))
        refusal = pin_refusal(request, course) if enrollment is None else None
        if refusal:
            return message(request, refusal, reverse('course_join', args=[code]), status=403)
        if enrollment is None and course_requests.is_expelled(course, request.profile) and \
                not course.can_edit(request.user):
            return message(request, _('Вы отчислены с курса. Вернуться можно по заявке.'),
                           reverse('course_detail', args=[course.key]))
        enrollment = course_requests.enrol(course, request.profile)
        if group and not enrollment.group:
            CourseEnrollment.objects.filter(id=enrollment.id).update(group=group)
        return redirect('course_learn', key=course.key)
    return render(request, 'courses/join.html', {
        'title': course.title, 'course': course, 'enrollment': enrollment,
        'group': ' '.join(request.GET.get('g', '').split())[:30],
        'name': logic.full_name(request.user),
        'pin_needed': bool(course_rules.enroll_pin(course)) and not course.can_edit(request.user),
    })


# ---------------------------------------------------------------- the journal

def journal_enrollments(enrollments, group=''):
    enrollments = enrollments.select_related('profile__user')
    if group:
        enrollments = enrollments.filter(group=group)
    # By the name the journal prints (surname and name, else login), ignoring case.
    full = Trim(Concat('profile__user__last_name', Value(' '), 'profile__user__first_name'))
    shown_name = Lower(Coalesce(NullIf(full, Value('')), 'profile__user__username'))
    return enrollments.order_by('group', shown_name, 'profile__user__username')


def cell(result, cfg, **link):
    return {'value': shown(result, cfg), 'result': result,
            'query': '&'.join('%s=%s' % pair for pair in link.items())}


def skipped(book, periods):
    """Quarters with no result although a later one has: the learner did not take them."""
    return {p for p in range(1, periods + 1) if p not in book.periods and any(q > p for q in book.periods)}


def journal_rows(course, enrollments, lessons, period, cfg):
    """Table rows for one quarter (a column per lesson) or for the year (a column per quarter)."""
    rows = student_rows(course, enrollments, logic.ordered_lessons(course))
    books = gradebook.for_rows(course, rows)
    result = []
    for row in rows:
        enrollment = row['enrollment']
        book = books[enrollment.id]
        if by_quarters(period, cfg):
            missed = skipped(book, cfg['periods'])
            cells = [cell(book.periods.get(p), cfg, e=enrollment.id, p=p) for p in range(1, cfg['periods'] + 1)]
            for p, item in enumerate(cells, 1):
                if p in missed:
                    item['value'] = _('не проходил')
        else:
            cells = [cell(book.lessons.get(x.id), cfg, e=enrollment.id, l=x.id) for x in lessons]
        if period == 'year':
            total = cell(book.year, cfg, e=enrollment.id, p=gradebook.YEAR)
        else:
            total = cell(book.periods.get(period), cfg, e=enrollment.id, p=period)
        result.append({'enrollment': enrollment, 'name': student_name(enrollment), 'cells': cells, 'total': total})
    names = course_classes.class_names(course, [row['enrollment'].profile_id for row in result])
    for row in result:
        row['classes'] = names.get(row['enrollment'].profile_id) or row['enrollment'].group
    return result


def by_quarters(period, cfg):
    """The year view of a course with quarters shows quarters; every other view shows lessons."""
    return period == 'year' and cfg['periods'] > 0


def period_lessons(course, period, cfg):
    lessons = logic.ordered_lessons(course)
    if not cfg['periods']:
        return lessons
    return [x for x in lessons if gradebook.period_of(x, cfg) == period]


def columns(course, lessons, period, cfg):
    if by_quarters(period, cfg):
        return [(period_title(course, p), '') for p in range(1, cfg['periods'] + 1)]
    numbers = {x.id: n for n, x in enumerate(logic.ordered_lessons(course), 1)}
    return [(numbers[x.id], x.title) for x in lessons]


def journal_scope(request, course):
    """(enrollments, class choice, legacy group, the user's classes) of the journal page and its Excel file."""
    groups = list(course_classes.classes_of(course, request.user))
    enrollments, choice = course_classes.chosen(course, request.user, request.GET.get('cls', '').strip(), groups)
    group = request.GET.get('group', '').strip()[:30] if course.sees_all_classes(request.user) else ''
    return enrollments, choice, group, groups


def scope_query(choice, group):
    if choice:
        return 'cls=%s' % choice
    return 'group=%s' % quote(group) if group else ''


@login_required
def journal(request, key):
    course = get_led_course(request, key)
    cfg = gradebook.config(course)
    period = read_period(request.GET.get('p'), cfg)
    enrollments, choice, group, groups = journal_scope(request, course)
    page = Paginator(journal_enrollments(enrollments, group), JOURNAL_PAGE).get_page(request.GET.get('page'))
    lessons = period_lessons(course, period, cfg)
    sees_all = course.sees_all_classes(request.user)
    # Typed «class or group» of the old invitation form, for the author while classes are not set up.
    typed = CourseEnrollment.objects.filter(course=course).exclude(group='').order_by('group') \
        .values_list('group', flat=True).distinct() if sees_all else []
    pending = logic.pending_works().filter(block__lesson__course=course)
    if not sees_all:
        pending = pending.filter(enrollment__in=course_classes.visible_enrollments(course, request.user))
    return render(request, 'courses/journal.html', {
        'title': _('Журнал: %s') % course.title, 'course': course, 'page': page, 'period': period, 'group': group,
        'groups': typed, 'classes': groups, 'choice': choice, 'sees_all': sees_all,
        'no_class': course_classes.NO_CLASS, 'scope': scope_query(choice, group),
        'can_edit': course.can_edit(request.user),
        'periods': [(p, period_title(course, p)) for p in range(1, cfg['periods'] + 1)],
        'columns': columns(course, lessons, period, cfg),
        'rows': journal_rows(course, page.object_list, lessons, period, cfg),
        'year_name': year_name(cfg), 'total_name': year_name(cfg) if period == 'year' else period_title(course, period),
        'pending': pending.count(),
    })


@login_required
def history(request, key):
    """Who changed the results of the learners, when, from which value to which."""
    course = get_led_course(request, key)
    visible = course_classes.visible_enrollments(course, request.user)
    chosen = visible.filter(id=number(request.GET.get('s'), 0, 10 ** 9, 0)).select_related('profile__user').first() \
        if request.GET.get('s') else None
    ids = [chosen.id] if chosen else None if course.sees_all_classes(request.user) else \
        list(visible.values_list('id', flat=True))
    rows = [{'change': change, 'name': student_name(change.enrollment),
             'by': student_name_of(change.by) if change.by_id else change.get_source_display()}
            for change in grade_history.changes(course, ids)]
    return render(request, 'courses/history.html', {
        'title': _('История оценок: %s') % course.title, 'course': course, 'rows': rows, 'chosen': chosen,
        'student': student_name(chosen) if chosen else '', 'limit': grade_history.LIMIT,
    })


def student_name_of(profile):
    return logic.full_name(profile.user) or profile.user.username


@login_required
@require_POST
def journal_remove(request, key):
    """The author takes a learner who is in none of the classes off the course."""
    course = get_led_course(request, key)
    if not course.sees_all_classes(request.user):
        raise Http404()
    blocked = guard_write(request)
    if blocked:
        return blocked
    enrollment = course_classes.without_class(course).filter(id=number(request.POST.get('e'), 0, 10 ** 9, 0),
                                                             certificate_code=None) \
        .select_related('profile__user', 'course').first()
    if enrollment is not None:
        course_requests.expel(enrollment)
    feedback.saved(request)
    return redirect(reverse('course_journal', args=[key]) + '?cls=' + course_classes.NO_CLASS)


@login_required
def journal_xlsx(request, key):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    course = get_led_course(request, key)
    cfg = gradebook.config(course)
    enrollments, _choice, group, _groups = journal_scope(request, course)
    enrollments = list(journal_enrollments(enrollments, group))
    book = Workbook()
    book.remove(book.active)
    for period in list(range(1, cfg['periods'] + 1)) + ['year']:
        lessons = period_lessons(course, period, cfg)
        name = year_name(cfg) if period == 'year' else period_title(course, period)
        sheet = book.create_sheet(name[:30])
        heads = [head if by_quarters(period, cfg) else '%s. %s' % (head, title)
                 for head, title in columns(course, lessons, period, cfg)]
        sheet.append([_('Слушатель'), _('Класс')] + [safe_cell(h) for h in heads] + [name])
        for row in journal_rows(course, enrollments, lessons, period, cfg):
            sheet.append([safe_cell(row['name']), safe_cell(row['classes'])] +
                         [c['value'] for c in row['cells']] + [row['total']['value']])
        for item in sheet[1]:
            item.font = Font(bold=True)
            item.alignment = Alignment(wrap_text=True, vertical='top')
        sheet.column_dimensions['A'].width = 32
        sheet.freeze_panes = 'C2'
    buf = BytesIO()
    book.save(buf)
    response = HttpResponse(buf.getvalue(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="journal-%s.xlsx"' % course.key
    return response


def mark_target(course, data, cfg, user):
    """(enrollment, lesson or None, period) named by a journal cell of a learner the user may mark."""
    enrollment = get_object_or_404(course_classes.visible_enrollments(course, user).select_related('profile__user'),
                                   id=number(data.get('e'), 0, 10 ** 9, 0))
    lesson, period = None, 0
    if data.get('l'):
        lesson = get_object_or_404(CourseLesson, id=number(data.get('l'), 0, 10 ** 9, 0), course=course)
    else:
        period = number(data.get('p'), 0, 10 ** 6, 0)
        if period != gradebook.YEAR and not 1 <= period <= cfg['periods']:
            raise Http404()
    enrollment.course = course
    return enrollment, lesson, period


def read_points(value, high):
    try:
        value = float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return None
    return min(max(value, 0.0), high) if value == value else None


def mark_cap(cfg, period, work):
    """(kind of work, its points) a teacher's figure for a part or the total of a course on points stands for."""
    if period == gradebook.YEAR:
        return '', sum(part['max'] for part in cfg['parts'])
    part = cfg['parts'][period - 1]
    items = {item['kind']: item['points'] for item in part['items']}
    return (work, items[work]) if work in items else ('', part['max'])


def save_mark(request, enrollment, lesson, period, cfg):
    work = request.POST.get('work', '')
    if work not in dict(gradebook.all_kinds(cfg)) or (not lesson and cfg['show'] != 'points'):
        work = ''
    where = {'enrollment': enrollment, 'lesson': lesson, 'period': period}
    cap = None
    if lesson:
        where['work'] = work
    elif cfg['show'] == 'points':
        work, cap = mark_cap(cfg, period, work)
        where['work'] = work
    mark = percent = None
    before = CourseMark.objects.filter(**where).first()
    old = mark_value(before, cap)
    what = mark_what(enrollment.course, lesson, period, work, cfg)
    if 'remove' in request.POST:
        CourseMark.objects.filter(**where).delete()
        grade_history.record(enrollment, what, old, '', CourseGradeChange.TEACHER, request.profile)
        return
    if cap is not None:
        points = read_points(request.POST.get('points'), cap)
        percent = 100.0 * points / cap if points is not None and cap else None
    elif cfg['show'] == 'five':
        mark = number(request.POST.get('mark'), 2, 5, None)
    else:
        percent = number(request.POST.get('percent'), 0, 100, None)
    if mark is not None or percent is not None:
        saved, _created = CourseMark.objects.update_or_create(**where, defaults={
            'mark': mark, 'percent': percent, 'given_by': request.profile,
            'note': request.POST.get('note', '').strip()[:300]})
        grade_history.record(enrollment, what, old, mark_value(saved, cap), CourseGradeChange.TEACHER, request.profile)


def mark_value(mark, cap=None):
    """A journal mark as the history shows it: points, a mark or a percent."""
    if mark is None:
        return ''
    if cap is not None and mark.percent is not None:
        return grade_history.number(mark.percent * cap / 100)
    if mark.mark is not None:
        return str(mark.mark)
    return grade_history.number(mark.percent) + '%' if mark.percent is not None else ''


def mark_what(course, lesson, period, work, cfg):
    kind = dict(gradebook.all_kinds(cfg)).get(work, '') if work else ''
    if lesson:
        where = lesson.title
    elif period == gradebook.YEAR:
        where = year_name(cfg)
    else:
        where = period_title(course, period, cfg)
    return '%s: %s' % (where, kind) if kind else where


@login_required
def journal_mark(request, key):
    course = get_led_course(request, key)
    cfg = gradebook.config(course)
    data = request.POST if request.method == 'POST' else request.GET
    enrollment, lesson, period = mark_target(course, data, cfg, request.user)
    back = reverse('course_journal', args=[key]) + '?p=%s' % (
        gradebook.period_of(lesson, cfg) if lesson else 'year' if period == gradebook.YEAR else period)
    if request.method == 'POST':
        blocked = guard_write(request)
        if blocked:
            return blocked
        if 'group' in request.POST:
            CourseEnrollment.objects.filter(id=enrollment.id).update(
                group=' '.join(request.POST['group'].split())[:30])
        else:
            save_mark(request, enrollment, lesson, period, cfg)
            logic.refresh(enrollment)
            gradebook.keep_certificate_marks(enrollment)
        feedback.saved(request)
        return redirect(back)
    progress = logic.build_progress(enrollment)
    book = gradebook.for_enrollment(enrollment, progress)
    labels = dict(gradebook.all_kinds(cfg))
    choices, parts_of = gradebook.kind_choices(cfg), []
    if lesson:
        result = book.lessons.get(lesson.id)
        title = lesson.title
        entries = [(labels.get(x.work, x.work), x.mark if cfg['show'] == 'five' else '%d%%' % x.percent)
                   for x in book.entries.get(lesson.id, [])]
        marks = CourseMark.objects.filter(enrollment=enrollment, lesson=lesson).order_by('work')
        works = CourseWork.objects.filter(enrollment=enrollment, block__lesson=lesson).select_related('block')[:5]
    else:
        result = book.year if period == gradebook.YEAR else book.periods.get(period)
        title = year_name(cfg) if period == gradebook.YEAR else period_title(course, period, cfg)
        entries, works = [], []
        if cfg['show'] == 'points' and period != gradebook.YEAR:
            entries = [('%s, %s' % (labels.get(item['kind'], item['kind']), gradebook.points_text(item['points'])),
                        gradebook.points_text(got) if percent is not None else '—')
                       for item, percent, got in book.details.get(period, [])]
            parts_of = [(item['kind'], labels.get(item['kind'], item['kind']), gradebook.points_text(item['points']))
                        for item in cfg['parts'][period - 1]['items']]
        marks = CourseMark.objects.filter(enrollment=enrollment, lesson=None, period=period)
    cap = mark_cap(cfg, period, '')[1] if cfg['show'] == 'points' and not lesson else None
    return render(request, 'courses/journal_mark.html', {
        'title': title, 'course': course, 'enrollment': enrollment, 'name': student_name(enrollment),
        'lesson': lesson, 'period': period, 'result': shown(result, cfg), 'entries': entries, 'marks': marks,
        'works': works, 'work_choices': choices, 'cfg': cfg, 'back': back, 'labels': labels,
        'part_items': parts_of, 'cap': gradebook.points_text(cap) if cap else '',
        'mark_text': {m.id: mark_text(m, cfg, period, lesson) for m in marks},
    })


def mark_text(mark, cfg, period, lesson):
    """A teacher's own figure as the journal shows it: a mark, a percent, or points on a course on points."""
    if mark.mark:
        return str(mark.mark)
    if mark.percent is None:
        return ''
    if cfg['show'] == 'points' and not lesson:
        return gradebook.points_text(mark.percent * mark_cap(cfg, period, mark.work)[1] / 100)
    return '%g%%' % round(mark.percent, 1)


@login_required
@require_POST
def ai_check(request, key, work_id):
    """The teacher asks the model to look at a waiting work."""
    course = get_led_course(request, key)
    blocked = guard_write(request)
    if blocked:
        return blocked
    work = get_object_or_404(CourseWork, id=work_id, block__lesson__course=course, status=CourseWork.PENDING,
                             enrollment__in=course_classes.visible_enrollments(course, request.user))
    back = reverse('course_grading', args=[key])
    if code_tests.is_code(work.block):
        code_tests.launch(work.id)
        return message(request, _('Код отправлен на проверку тестами.'), back)
    if projects.is_project(work.block):
        projects.launch(work.id)
        return message(request, _('Проект отправлен на проверку.'), back)
    if course_hosting.is_hosting(work.block):
        return message(request, _('Проект на хостинге проверяет преподаватель.'), back)
    if not course_grader.is_available(course):
        return message(request, _('ИИ не подключён.'), back)
    course_grader.launch(work.id)
    return message(request, _('Работа отправлена на проверку ИИ.'), back)


# ---------------------------------------------------------------- the learner's marks

def parts_title(enrollment):
    """'I, III четверть' for a certificate covering only some quarters, '' for a full one."""
    parts = gradebook.certificate_parts(enrollment)
    if not parts:
        return ''
    return '%s: %s' % (period_name(enrollment.course), ', '.join(ROMAN[p] for p in parts))


def certificate_summary(enrollment):
    marks = gradebook.certificate_marks(enrollment)
    if marks is None:
        return None
    final, periods = marks
    cfg = gradebook.config(enrollment.course)
    return {'year': final,
            'periods': [(period_short(enrollment.course, p, cfg), value) for p, value in periods.items()],
            'period_name': '' if cfg['show'] == 'points' else period_name(enrollment.course)}


def grade_summary(enrollment, progress=None):
    """{'year', 'periods': [(title, value)]} of a subject course, for the course page."""
    course = enrollment.course
    if not gradebook.learner_sees_marks(course):
        return None
    cfg = gradebook.config(course)
    book = gradebook.for_enrollment(enrollment, progress)
    return {'year': shown(book.year, cfg),
            'periods': [(period_short(course, p, cfg), shown(book.periods[p], cfg)) for p in sorted(book.periods)]}


def lesson_status(course, progress, lesson, now):
    """Why a lesson has no mark yet: 'waiting' for the teacher, 'missed' after the deadline, or '' (still to do)."""
    blocks = [b for b in progress.blocks.get(lesson.id, ()) if b.graded]
    works = [progress.states[b.id].work for b in blocks if progress.states[b.id].work is not None]
    if any(w.status == CourseWork.PENDING for w in works):
        return 'waiting'
    if blocks and logic.lesson_is_closed(course, lesson, now):
        return 'missed'
    return ''


@login_required
def grades(request, key):
    course = get_course(request, key)
    enrollment = get_enrollment(request, course)
    if enrollment is None:
        return redirect('course_journal' if course.can_lead(request.user) else 'course_detail', key=key)
    cfg = gradebook.config(course)
    if cfg['show'] == 'none' or cfg['hide']:
        return redirect('course_detail', key=key)
    progress = logic.build_progress(enrollment)
    book = gradebook.for_enrollment(enrollment, progress)
    notes = {}
    for mark in CourseMark.objects.filter(enrollment=enrollment, lesson__isnull=False).exclude(note=''):
        notes.setdefault(mark.lesson_id, []).append(mark.note)
    # the teacher's own words about a work; nothing the automatic check wrote
    own_words = CourseWork.objects.filter(enrollment=enrollment, status=CourseWork.GRADED, checked_by_ai=False)
    for work in own_words.exclude(comment='').select_related('block'):
        notes.setdefault(work.block.lesson_id, []).append(work.comment)
    now = timezone.now()
    sections = []
    for period in (range(1, cfg['periods'] + 1) if cfg['periods'] else [0]):
        lessons = [{'lesson': x, 'value': shown(book.lessons.get(x.id), cfg), 'result': book.lessons.get(x.id),
                    'status': '' if book.lessons.get(x.id) else lesson_status(course, progress, x, now),
                    'notes': notes.get(x.id, [])}
                   for x in progress.lessons if gradebook.period_of(x, cfg) == period]
        total = book.periods.get(period)
        items, value = [], shown(total, cfg)
        if cfg['show'] == 'points' and period:
            labels = dict(gradebook.all_kinds(cfg))
            items = [(labels.get(item['kind'], item['kind']), gradebook.points_text(got),
                      gradebook.points_text(item['points'])) for item, _percent, got in book.details.get(period, [])]
            value = '%s / %s' % (value or 0, gradebook.points_text(cfg['parts'][period - 1]['max']))
        elif period in skipped(book, cfg['periods']):
            value = _('не проходил')
        sections.append({'title': period_title(course, period, cfg) if period else _('Уроки'), 'lessons': lessons,
                         'total': value, 'result': total, 'items': items})
    year = shown(book.year, cfg)
    if cfg['show'] == 'points' and year:
        year = '%s / %s' % (year, gradebook.points_text(sum(part['max'] for part in cfg['parts'])))
    return render(request, 'courses/grades.html', {
        'title': _('Мои оценки'), 'course': course, 'sections': sections, 'year': year,
        'year_result': book.year, 'admitted': book.admitted,
    })
