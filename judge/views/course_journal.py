"""Courses with marks: the grading system and invitation link, the teacher's journal, the learner's marks."""
import secrets
from io import BytesIO
from urllib.parse import quote

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Value
from django.db.models.functions import Coalesce, Concat, Lower, NullIf, Trim
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import Course, CourseBlock, CourseEnrollment, CourseLesson, CourseMark, CourseWork
from judge.utils import course_classes, course_grader, course_logic as logic, course_rules, feedback, gradebook
from judge.utils.excel import safe_cell
from judge.views.course import get_course, get_enrollment, get_led_course, guard_write, message, pin_refusal
from judge.views.course_edit import number, student_rows

JOURNAL_PAGE = 60
INVITE_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'
ROMAN = ('', 'I', 'II', 'III', 'IV')


def period_name(course):
    return {Course.SCHOOL: _('четверть'), Course.UNIVERSITY: _('семестр')}.get(course.kind, _('модуль'))


def period_title(course, period):
    return '%s %s' % (ROMAN[period], period_name(course))


def year_name(cfg):
    """A course without quarters has a total, not a year."""
    return _('Год') if cfg['periods'] else _('Итог')


def student_name(enrollment):
    return logic.full_name(enrollment.profile.user) or enrollment.profile.user.username


def shown(result, cfg):
    """What the journal prints for a result: the mark or the percent."""
    if result is None:
        return ''
    if cfg['show'] == 'none':
        return '✓'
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
        with transaction.atomic():
            enrollment, created = CourseEnrollment.objects.get_or_create(course=course, profile=request.profile)
            if created:
                Course.objects.filter(id=course.id).update(enrollments_count=F('enrollments_count') + 1)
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
@require_POST
def journal_remove(request, key):
    """The author takes a learner who is in none of the classes off the course."""
    course = get_led_course(request, key)
    if not course.sees_all_classes(request.user):
        raise Http404()
    blocked = guard_write(request)
    if blocked:
        return blocked
    deleted = course_classes.without_class(course).filter(id=number(request.POST.get('e'), 0, 10 ** 9, 0)) \
        .delete()[1].get(CourseEnrollment._meta.label, 0)
    if deleted:
        Course.objects.filter(id=course.id, enrollments_count__gt=0) \
            .update(enrollments_count=F('enrollments_count') - 1)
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


def save_mark(request, enrollment, lesson, period, cfg):
    work = request.POST.get('work', '') if lesson else ''
    if work not in dict(CourseBlock.WORKS):
        work = ''
    where = {'enrollment': enrollment, 'lesson': lesson, 'period': period}
    if lesson:
        where['work'] = work
    mark = percent = None
    if 'remove' in request.POST:
        CourseMark.objects.filter(**where).delete()
        return
    if cfg['show'] == 'five':
        mark = number(request.POST.get('mark'), 2, 5, None)
    else:
        percent = number(request.POST.get('percent'), 0, 100, None)
    if mark is not None or percent is not None:
        CourseMark.objects.update_or_create(**where, defaults={
            'mark': mark, 'percent': percent, 'given_by': request.profile,
            'note': request.POST.get('note', '').strip()[:300]})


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
    labels = dict(CourseBlock.WORKS)
    if lesson:
        result = book.lessons.get(lesson.id)
        title = lesson.title
        entries = [(labels[x.work], x.mark if cfg['show'] == 'five' else '%d%%' % x.percent)
                   for x in book.entries.get(lesson.id, [])]
        marks = CourseMark.objects.filter(enrollment=enrollment, lesson=lesson).order_by('work')
        works = CourseWork.objects.filter(enrollment=enrollment, block__lesson=lesson).select_related('block')[:5]
    else:
        result = book.year if period == gradebook.YEAR else book.periods.get(period)
        title = year_name(cfg) if period == gradebook.YEAR else period_title(course, period)
        entries, works = [], []
        marks = CourseMark.objects.filter(enrollment=enrollment, lesson=None, period=period)
    return render(request, 'courses/journal_mark.html', {
        'title': title, 'course': course, 'enrollment': enrollment, 'name': student_name(enrollment),
        'lesson': lesson, 'period': period, 'result': shown(result, cfg), 'entries': entries, 'marks': marks,
        'works': works, 'work_choices': CourseBlock.WORKS, 'cfg': cfg, 'back': back, 'labels': labels,
    })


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
    if not course_grader.is_available():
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
    return {'year': final, 'periods': [(ROMAN[p], value) for p, value in periods.items()],
            'period_name': period_name(enrollment.course)}


def grade_summary(enrollment, progress=None):
    """{'year', 'periods': [(title, value)]} of a subject course, for the course page."""
    course = enrollment.course
    if not gradebook.learner_sees_marks(course):
        return None
    cfg = gradebook.config(course)
    book = gradebook.for_enrollment(enrollment, progress)
    return {'year': shown(book.year, cfg),
            'periods': [(ROMAN[p], shown(book.periods[p], cfg)) for p in sorted(book.periods)]}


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
        sections.append({'title': period_title(course, period) if period else _('Уроки'), 'lessons': lessons,
                         'total': _('не проходил') if period in skipped(book, cfg['periods']) else shown(total, cfg),
                         'result': total})
    return render(request, 'courses/grades.html', {
        'title': _('Мои оценки'), 'course': course, 'sections': sections, 'year': shown(book.year, cfg),
        'year_result': book.year,
    })
