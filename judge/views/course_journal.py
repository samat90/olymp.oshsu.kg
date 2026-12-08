"""Courses with marks: the grading system and invitation link, the teacher's journal, the learner's marks."""
import secrets
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import Course, CourseBlock, CourseEnrollment, CourseLesson, CourseMark, CourseWork
from judge.utils import course_grader, course_logic as logic, gradebook
from judge.utils.excel import safe_cell
from judge.views.course import get_course, get_enrollment, guard_write, message
from judge.views.course_edit import checked, number, student_rows

JOURNAL_PAGE = 60
INVITE_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'
ROMAN = ('', 'I', 'II', 'III', 'IV')


def period_name(course):
    return {Course.SCHOOL: _('четверть'), Course.UNIVERSITY: _('семестр')}.get(course.kind, _('модуль'))


def period_title(course, period):
    return '%s %s' % (ROMAN[period], period_name(course))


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


# ---------------------------------------------------------------- the grading system and the invitation

def new_invite_code():
    while True:
        code = ''.join(secrets.choice(INVITE_ALPHABET) for _unused in range(10))
        if not Course.objects.filter(invite_code=code).exists():
            return code


def save_system(request, course):
    post = request.POST
    was_auto = True
    kind = post.get('kind', '')
    if kind not in dict(Course.KINDS):
        kind = course.kind
    raw = {key: post.get(key) for key in ('show', 'method', 'periods', 'round_from', 'cert', 'min_mark', 'hide',
                                          'need_lessons', 'by_period')}
    raw['thresholds'] = {mark: post.get('t' + mark) for mark in gradebook.THRESHOLDS}
    raw['weights'] = {work: post.get('w_' + work) for work in gradebook.WEIGHTS}
    if kind != course.kind and kind and not course.kind:
        # With marks, handing something in must not give a five by itself.
        course.auto_mode = False
        raw['periods'] = raw['periods'] if raw['periods'] not in (None, '', '0') else None
    else:
        course.auto_mode, was_auto = checked(request, 'auto_mode'), course.auto_mode
    course.kind = kind
    cfg = gradebook.clean_config(raw, kind)
    # Left to the kind of course unless the teacher chose something.
    for key in ('cert', 'min_mark', 'by_period'):
        if raw[key] in (None, ''):
            del cfg[key]
    course.grading = cfg
    course.certificate = checked(request, 'certificate')
    course.ai_check = checked(request, 'ai_check')
    course.save(update_fields=['kind', 'grading', 'ai_check', 'auto_mode', 'certificate', 'updated'])
    if course.auto_mode and not was_auto:
        logic.autograde_pending(course)


@login_required
def system(request, key):
    course = get_course(request, key, edit=True)
    if request.method == 'POST':
        blocked = guard_write(request)
        if blocked:
            return blocked
        action = request.POST.get('action')
        if action == 'save':
            save_system(request, course)
        elif action == 'invite_on':
            Course.objects.filter(id=course.id).update(invite_code=new_invite_code())
        elif action == 'invite_off':
            Course.objects.filter(id=course.id).update(invite_code=None)
        else:
            raise Http404()
        return redirect('course_system', key=key)
    cfg = gradebook.config(course)
    invite = request.build_absolute_uri(reverse('course_join', args=[course.invite_code])) \
        if course.invite_code else ''
    return render(request, 'courses/system.html', {
        'title': _('Оценки и приглашение'), 'course': course, 'cfg': cfg, 'kinds': Course.KINDS, 'invite': invite,
        'chosen': course.grading if isinstance(course.grading, dict) else {},
        'works': [(work, label, '%g' % cfg['weights'][work]) for work, label in CourseBlock.WORKS],
        'ai_available': course_grader.is_available(),
    })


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
    })


# ---------------------------------------------------------------- the journal

def journal_enrollments(course, group):
    enrollments = CourseEnrollment.objects.filter(course=course).select_related('profile__user')
    if group:
        enrollments = enrollments.filter(group=group)
    return enrollments.order_by('group', 'profile__user__last_name', 'profile__user__first_name',
                                'profile__user__username')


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


@login_required
def journal(request, key):
    course = get_course(request, key, edit=True)
    cfg = gradebook.config(course)
    period = read_period(request.GET.get('p'), cfg)
    group = request.GET.get('group', '').strip()[:30]
    page = Paginator(journal_enrollments(course, group), JOURNAL_PAGE).get_page(request.GET.get('page'))
    lessons = period_lessons(course, period, cfg)
    groups = CourseEnrollment.objects.filter(course=course).exclude(group='') \
        .order_by('group').values_list('group', flat=True).distinct()
    return render(request, 'courses/journal.html', {
        'title': _('Журнал: %s') % course.title, 'course': course, 'page': page, 'period': period, 'group': group,
        'groups': groups, 'periods': [(p, period_title(course, p)) for p in range(1, cfg['periods'] + 1)],
        'columns': columns(course, lessons, period, cfg),
        'rows': journal_rows(course, page.object_list, lessons, period, cfg),
        'total_name': _('Год') if period == 'year' else period_title(course, period),
        'pending': CourseWork.objects.filter(block__lesson__course=course, status=CourseWork.PENDING).count(),
    })


@login_required
def journal_xlsx(request, key):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    course = get_course(request, key, edit=True)
    cfg = gradebook.config(course)
    group = request.GET.get('group', '').strip()[:30]
    enrollments = list(journal_enrollments(course, group))
    book = Workbook()
    book.remove(book.active)
    for period in list(range(1, cfg['periods'] + 1)) + ['year']:
        lessons = period_lessons(course, period, cfg)
        name = _('Год') if period == 'year' else period_title(course, period)
        sheet = book.create_sheet(name[:30])
        heads = [head if by_quarters(period, cfg) else '%s. %s' % (head, title)
                 for head, title in columns(course, lessons, period, cfg)]
        sheet.append([_('Ученик'), _('Класс')] + [safe_cell(h) for h in heads] + [name])
        for row in journal_rows(course, enrollments, lessons, period, cfg):
            sheet.append([safe_cell(row['name']), safe_cell(row['enrollment'].group)] +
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


def mark_target(course, data, cfg):
    """(enrollment, lesson or None, period) named by a journal cell."""
    enrollment = get_object_or_404(CourseEnrollment.objects.select_related('profile__user'),
                                   id=number(data.get('e'), 0, 10 ** 9, 0), course=course)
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
    course = get_course(request, key, edit=True)
    cfg = gradebook.config(course)
    data = request.POST if request.method == 'POST' else request.GET
    enrollment, lesson, period = mark_target(course, data, cfg)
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
        title = _('Год') if period == gradebook.YEAR else period_title(course, period)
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
    course = get_course(request, key, edit=True)
    blocked = guard_write(request)
    if blocked:
        return blocked
    work = get_object_or_404(CourseWork, id=work_id, block__lesson__course=course, status=CourseWork.PENDING)
    back = reverse('course_grading', args=[key])
    if not course_grader.is_available():
        return message(request, _('ИИ не подключён. Оцените работу вручную.'), back)
    course_grader.launch(work.id)
    return message(request, _('Работа отправлена на проверку ИИ. Обновите страницу через минуту.'), back)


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


@login_required
def grades(request, key):
    course = get_course(request, key)
    enrollment = get_enrollment(request, course)
    if enrollment is None:
        return redirect('course_journal' if course.can_edit(request.user) else 'course_detail', key=key)
    cfg = gradebook.config(course)
    if cfg['show'] == 'none' or cfg['hide']:
        return redirect('course_detail', key=key)
    progress = logic.build_progress(enrollment)
    book = gradebook.for_enrollment(enrollment, progress)
    notes = {}
    for mark in CourseMark.objects.filter(enrollment=enrollment, lesson__isnull=False).exclude(note=''):
        notes.setdefault(mark.lesson_id, []).append(mark.note)
    sections = []
    for period in (range(1, cfg['periods'] + 1) if cfg['periods'] else [0]):
        lessons = [{'lesson': x, 'value': shown(book.lessons.get(x.id), cfg), 'result': book.lessons.get(x.id),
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
