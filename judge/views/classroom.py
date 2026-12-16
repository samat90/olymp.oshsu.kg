"""Classes: the teacher creates one and sets homework, students join by its code and see their results."""
import datetime
import re
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import Course, CourseLesson, Deck, Exam, GroupMember, Homework, HomeworkItem, HomeworkMark, Problem, \
    StudyGroup
from judge.models.classroom import led_courses, may_lead_classes, new_join_code
from judge.utils import classroom as logic, course_classes, course_logic, feedback, study
from judge.utils.cards import TEST_SIZE

MAX_GROUPS = 50
MAX_MEMBERS = 500
MAX_ITEMS = 20
MAX_HOMEWORK = 100
JOIN_TRIES_PER_HOUR = 20


def can_teach(user):
    """Teachers with the "classes" right, whoever keeps a course journal, and administrators create classes."""
    return user.is_authenticated and (may_lead_classes(user.profile) or StudyGroup.is_admin(user) or
                                      Course.is_admin(user))


def course_choices(user):
    return led_courses(user.profile).filter(status=Course.PUBLISHED).order_by('title')


def read_course(request, user):
    """The course picked for a class, if the user keeps its journal; None for no course."""
    value = request.POST.get('course', '')
    if not value.isdecimal() or len(value) > 9:
        return None
    return course_choices(user).filter(id=int(value)).first()


def closed(request):
    return study.check_open(request, 'groups', _('Мои классы'))


def class_page(view):
    """Every page of the section: signed-in users only, and only while the section is open."""
    @login_required
    def wrapped(request, *args, **kwargs):
        return closed(request) or view(request, *args, **kwargs)
    wrapped.__name__ = view.__name__
    return wrapped


def membership(request, group):
    return GroupMember.objects.filter(group=group, profile=request.profile, is_removed=False).first()


def get_group(request, group_id, manage=False):
    """The class for its teacher, an administrator or (without `manage`) a member."""
    group = get_object_or_404(StudyGroup.objects.select_related('teacher__user', 'course'), id=group_id)
    if group.can_manage(request.user):
        return group, True
    if manage or membership(request, group) is None:
        raise Http404()
    return group, False


def get_homework(group, homework_id):
    return get_object_or_404(Homework, id=homework_id, group=group, is_deleted=False)


@class_page
def my_classes(request):
    profile = request.profile
    members = Count('members', filter=Q(members__is_removed=False))
    teaching = StudyGroup.objects.filter(teacher=profile).select_related('course').annotate(size=members) \
        if may_lead_classes(profile) else []
    joined = StudyGroup.objects.filter(members__profile=profile, members__is_removed=False, is_archived=False) \
        .select_related('teacher__user')
    everything = []
    if StudyGroup.is_admin(request.user):
        everything = StudyGroup.objects.exclude(teacher=profile).select_related('teacher__user') \
            .annotate(size=members)[:200]
    return render(request, 'classes/list.html', {
        'title': _('Мои классы'), 'teaching': teaching, 'joined': joined, 'everything': everything,
        'can_teach': can_teach(request.user),
    })


@class_page
def new_class(request):
    if not can_teach(request.user):
        raise Http404()
    error = None
    title, subject = '', ''
    course = None
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()[:120]
        subject = request.POST.get('subject', '').strip()[:60]
        course = read_course(request, request.user)
        if not title:
            error = _('Введите название.')
        elif StudyGroup.objects.filter(teacher=request.profile, is_archived=False).count() >= MAX_GROUPS:
            error = _('Слишком много классов. Перенесите ненужные в архив.')
        else:
            group = StudyGroup.objects.create(teacher=request.profile, title=title, subject=subject,
                                              code=new_join_code(), course=course)
            return redirect('class_detail_study', group.id)
    courses = list(course_choices(request.user))
    if course is None and request.GET.get('course'):
        course = next((c for c in courses if c.key == request.GET['course']), None)
    return render(request, 'classes/new.html', {'title': _('Новый класс'), 'name': title, 'subject': subject,
                                                'error': error, 'courses': courses, 'course': course})


@class_page
def join(request):
    code = re.sub(r'[^A-Za-z0-9]', '', request.POST.get('code') or request.GET.get('code') or '').upper()[:12]
    error = None
    if request.method == 'POST':
        # Counted before the code is looked up, and atomically: parallel requests cannot slip through.
        counter = 'class:join:%d' % request.profile.id
        cache.add(counter, 0, 3600)
        try:
            tries = cache.incr(counter)
        except ValueError:
            tries = 1
        group = StudyGroup.objects.filter(code=code, is_archived=False).first() if code else None
        if tries > JOIN_TRIES_PER_HOUR:
            error = _('Слишком много попыток. Подождите час.')
        elif group is None or not group.joining_open:
            error = _('Класс с таким кодом не найден или набор в него закрыт.')
        elif group.teacher_id == request.profile.id:
            return redirect('class_detail_study', group.id)
        elif group.members.filter(is_removed=False).count() >= MAX_MEMBERS:
            error = _('В этом классе нет свободных мест.')
        else:
            member, created = GroupMember.objects.get_or_create(group=group, profile=request.profile)
            if member.is_removed:
                error = _('Преподаватель исключил вас из этого класса.')
            else:
                course_classes.enrol(group, request.profile)
                return redirect('class_detail_study', group.id)
    return render(request, 'classes/join.html', {'title': _('Вступить в класс'), 'code': code, 'error': error,
                                                 'no_name': not course_logic.full_name(request.user)})


@class_page
def detail(request, group_id):
    group, manage = get_group(request, group_id)
    homeworks = list(group.homework.filter(is_deleted=False))
    context = {'title': group.title, 'group': group, 'manage': manage}
    if manage:
        members = logic.members_of(group)
        ids = [m.profile_id for m in members]
        for homework in homeworks:
            cells = logic.homework_cells(homework, ids)
            homework.done_by = sum(cell.complete for cell in cells.values())
        removed = list(group.members.filter(is_removed=True).select_related('profile__user'))
        context.update(members=members, removed=removed, join_url=request.build_absolute_uri(
            '/classes/join/?code=%s' % group.code), courses=list(course_choices(group.teacher.user)))
    else:
        for homework in homeworks:
            homework.cell = logic.homework_cells(homework, [request.profile.id])[request.profile.id]
    context['homeworks'] = homeworks
    context['now'] = timezone.now()
    return render(request, 'classes/detail.html', context)


@class_page
@require_POST
def manage_class(request, group_id):
    group, _manage = get_group(request, group_id, manage=True)
    action = request.POST.get('action')
    if action in ('archive', 'restore'):
        group.is_archived = action == 'archive'
        group.save(update_fields=['is_archived'])
    elif action in ('open', 'close'):
        group.joining_open = action == 'open'
        group.save(update_fields=['joining_open'])
    elif action == 'course':
        course = read_course(request, group.teacher.user)
        if course is not None or request.POST.get('course') == '':
            group.course = course
            group.save(update_fields=['course'])
            if course is not None:
                course_classes.enrol_members(group)
    elif action == 'newcode':
        group.code = new_join_code()
        group.save(update_fields=['code'])
    elif action in ('remove', 'return'):
        value = request.POST.get('member', '')
        if value.isdecimal() and len(value) < 10:
            GroupMember.objects.filter(group=group, id=int(value)).update(is_removed=action == 'remove')
    feedback.saved(request)
    return redirect('class_detail_study', group.id)


@class_page
@require_POST
def leave(request, group_id):
    # Leaving deletes only the membership: marks and work stay, and the code lets the student come back.
    GroupMember.objects.filter(group_id=group_id, profile=request.profile, is_removed=False).delete()
    return redirect('class_list_study')


# ---------------------------------------------------------------- homework

def lesson_choices(user):
    """Lessons a teacher may set: of their own courses and of public published ones."""
    mine = Q(course__author=user.profile) | Q(course__coauthors=user.profile)
    public = Q(course__access=Course.PUBLIC)
    return CourseLesson.objects.filter(mine | public, course__is_deleted=False, course__is_hidden=False,
                                       course__status=Course.PUBLISHED, is_draft=False) \
        .select_related('course').order_by('course__title', 'module__order', 'order', 'id').distinct()


def last_part(value):
    """A code or key from what the teacher pasted: the bare value or a link to the page."""
    return value.strip().rstrip('/').split('/')[-1].split('?')[0]


def read_target(value, kind):
    value = (value or '').strip()
    if len(value) < 4 and value.isdecimal() and 1 <= int(value) <= 100:
        return int(value)
    return logic.DEFAULT_TARGETS[kind]


def new_items(request, homework, start):
    """Creates the tasks typed into the form; returns the messages about what could not be added."""
    problems, order = [], start
    first_only = bool(request.POST.get('first_only'))

    def add(kind, **fields):
        nonlocal order
        if order < MAX_ITEMS:
            HomeworkItem.objects.create(homework=homework, kind=kind, order=order,
                                        target=read_target(request.POST.get('target_%s' % kind), kind), **fields)
            order += 1
        else:
            problems.append(_('В задании может быть не больше 20 пунктов.'))

    for code in re.split(r'[\s,;]+', request.POST.get('problems', '')[:4000]):
        if not code:
            continue
        problem = Problem.objects.filter(code=last_part(code), is_public=True, is_organization_private=False).first()
        if problem is None:
            problems.append('%s %s' % (_('Задача не найдена или закрыта:'), code[:40]))
        else:
            add(HomeworkItem.PROBLEM, problem=problem)
    for link in request.POST.get('decks', '')[:4000].split():
        deck = Deck.objects.filter(key=last_part(link), is_deleted=False, is_hidden=False).first()
        if deck is None or not deck.cards_count:
            problems.append('%s %s' % (_('Набор карточек не найден:'), link[:60]))
        else:
            add(HomeworkItem.DECK, deck=deck, first_only=first_only, min_questions=min(deck.cards_count, TEST_SIZE))
    wanted = [int(v) for v in request.POST.getlist('lesson') if v.isdecimal()]
    if wanted:
        for lesson in lesson_choices(request.user).filter(id__in=wanted):
            add(HomeworkItem.LESSON, lesson=lesson)
    wanted = [int(v) for v in request.POST.getlist('exam') if v.isdecimal()]
    if wanted:
        for exam in exam_choices(request.user).filter(id__in=wanted):
            add(HomeworkItem.EXAM, exam=exam)
    return problems


def exam_choices(user):
    """The teacher's own tests that can go into a homework."""
    return Exam.objects.filter(author=user.profile, is_deleted=False, is_hidden=False).order_by('-created')


def read_due(value):
    """The due date from a datetime-local field, in the site's time; None when empty or wrong."""
    try:
        moment = datetime.datetime.strptime(value.strip(), '%Y-%m-%dT%H:%M')
    except ValueError:
        return None
    if not 2000 <= moment.year <= 2100:
        return None
    return timezone.make_aware(moment, study.STUDY_TZ)


@class_page
def edit_homework(request, group_id, homework_id=None):
    group, _manage = get_group(request, group_id, manage=True)
    homework = get_homework(group, homework_id) if homework_id else Homework(group=group)
    errors = request.session.pop('homework_errors', []) if request.method == 'GET' else []
    if request.method == 'POST':
        homework.title = request.POST.get('title', '').strip()[:160]
        homework.description = request.POST.get('description', '').strip()[:3000]
        homework.due = read_due(request.POST.get('due', ''))
        if not homework.title:
            errors.append(_('Введите название.'))
        elif homework.id is None and group.homework.filter(is_deleted=False).count() >= MAX_HOMEWORK:
            errors.append(_('Слишком много заданий в одном классе.'))
        else:
            with transaction.atomic():
                homework.save()
                remove = [int(v) for v in request.POST.getlist('remove') if v.isdecimal()]
                homework.items.filter(id__in=remove).delete()
                errors = new_items(request, homework, homework.items.count())
            if not errors:
                feedback.saved(request)
                return redirect('class_homework', group.id, homework.id)
            # The homework exists now: continue on its own page, or saving again would make a second one.
            request.session['homework_errors'] = [str(error) for error in errors]
            return redirect('class_homework_edit', group.id, homework.id)
    due = timezone.localtime(homework.due, study.STUDY_TZ).strftime('%Y-%m-%dT%H:%M') if homework.due else ''
    return render(request, 'classes/homework_edit.html', {
        'title': _('Домашнее задание'), 'group': group, 'homework': homework, 'due': due, 'errors': errors,
        'items': logic.items_of(homework) if homework.id else [],
        'lessons': lesson_choices(request.user)[:500],
        'exams': exam_choices(request.user)[:200],
    })


@class_page
@require_POST
def delete_homework(request, group_id, homework_id):
    group, _manage = get_group(request, group_id, manage=True)
    homework = get_homework(group, homework_id)
    homework.is_deleted = True
    homework.save(update_fields=['is_deleted'])
    feedback.deleted(request)
    return redirect('class_detail_study', group.id)


@class_page
def homework_page(request, group_id, homework_id):
    group, manage = get_group(request, group_id)
    homework = get_homework(group, homework_id)
    items = logic.items_of(homework)
    context = {'title': homework.title, 'group': group, 'homework': homework, 'manage': manage, 'items': items}
    if manage:
        members = logic.members_of(group)
        cells = logic.homework_cells(homework, [m.profile_id for m in members], items)
        context['rows'] = [{'member': m, 'cell': cells[m.profile_id]} for m in members]
    else:
        context['cell'] = logic.homework_cells(homework, [request.profile.id], items)[request.profile.id]
    return render(request, 'classes/homework.html', context)


@class_page
@require_POST
def save_marks(request, group_id, homework_id):
    group, _manage = get_group(request, group_id, manage=True)
    homework = get_homework(group, homework_id)
    for member in group.members.filter(is_removed=False):
        field = 'grade_%d' % member.profile_id
        if field not in request.POST:
            continue
        raw = request.POST.get(field, '').strip()
        grade = min(int(raw), 100) if len(raw) < 4 and raw.isdecimal() else None
        comment = request.POST.get('comment_%d' % member.profile_id, '').strip()[:500]
        if grade is None and not comment:
            HomeworkMark.objects.filter(homework=homework, profile_id=member.profile_id).delete()
        else:
            HomeworkMark.objects.update_or_create(homework=homework, profile_id=member.profile_id,
                                                  defaults={'grade': grade, 'comment': comment})
    feedback.saved(request)
    return redirect('class_homework', group.id, homework.id)


# ---------------------------------------------------------------- journal

@class_page
def journal(request, group_id):
    group, _manage = get_group(request, group_id, manage=True)
    homeworks, rows = logic.journal(group)
    return render(request, 'classes/journal.html', {
        'title': _('Журнал: %s') % group.title, 'group': group, 'homeworks': homeworks, 'rows': rows,
    })


@class_page
def journal_xlsx(request, group_id):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    group, _manage = get_group(request, group_id, manage=True)
    homeworks, rows = logic.journal(group)
    book = Workbook()
    sheet = book.active
    sheet.title = _('Журнал')[:30]
    head = [_('Ученик'), _('Пользователь')]
    for homework in homeworks:
        due = timezone.localtime(homework.due, study.STUDY_TZ).strftime(' (%d.%m)') if homework.due else ''
        head.append(logic.safe_cell(homework.title[:60] + due))
    sheet.append(head + [_('Средняя')])
    late = PatternFill('solid', fgColor='FCE8C3')
    for number, row in enumerate(rows, 2):
        member = row['member']
        sheet.append([logic.safe_cell(member.name), logic.safe_cell(member.profile.username)] +
                     [cell.grade for cell in row['cells']] + [row['average']])
        for column, cell in enumerate(row['cells'], 3):
            if cell.late:
                sheet.cell(row=number, column=column).fill = late
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical='top')
    for column in range(1, len(head) + 2):
        sheet.column_dimensions[get_column_letter(column)].width = 28 if column == 1 else 16
    sheet.freeze_panes = 'C2'
    buffer = BytesIO()
    book.save(buffer)
    response = HttpResponse(buffer.getvalue(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="class-%d.xlsx"' % group.id
    return response
