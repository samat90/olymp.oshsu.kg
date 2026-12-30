"""Courses, learner side: catalog, course page, lesson player, tests, assignments, comments, certificates."""
import os
from io import BytesIO

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import Course, CourseAttempt, CourseBlock, CourseComment, CourseEnrollment, CourseLesson, \
    CourseReview, CourseWork, MiscConfig
from judge.utils import ai_suspicion, code_tests, course_classes, course_grader, course_hosting, \
    course_logic as logic, course_revoke, course_requests, course_rules, feedback, gradebook, projects, \
    solution_checks, srsp, work_checks
from judge.utils.seo import plain_description

CATALOG_PAGE = 24
WORK_MAX = 10 * 1024 * 1024
WORK_VERSIONS = 20      # of one assignment by one learner: every version keeps its file
COMMENTS_PER_MINUTE = 10
WORK_EXT = {'.txt', '.md', '.pdf', '.doc', '.docx', '.odt', '.xls', '.xlsx', '.ods', '.ppt', '.pptx', '.zip', '.7z',
            '.rar', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.py', '.cpp', '.c', '.h', '.java', '.cs', '.js', '.go',
            '.kt', '.pas', '.csv', '.json', '.ipynb', '.html', '.css', '.sql'}


def section_closed():
    """Admins can close the section for a while: misc config `courses_disabled` holds the message."""
    value = cache.get('co:disabled')
    if value is None:
        value = MiscConfig.objects.filter(key='courses_disabled').values_list('value', flat=True).first() or ''
        cache.set('co:disabled', value, 30)
    return value.strip()


def message(request, text, back=None, status=200):
    return render(request, 'courses/message.html', {'title': _('Курсы'), 'message': text, 'back': back}, status=status)


def guard_write(request):
    """A reply for blocked changes while the section is closed (None when changes are allowed)."""
    note = section_closed()
    if note and not Course.is_admin(request.user):
        return message(request, note, status=403)
    return None


def get_course(request, key, edit=False):
    course = get_object_or_404(Course.objects.select_related('author__user', 'organization'), key=key)
    allowed = course.can_edit(request.user) if edit else course.can_view(request.user)
    if not allowed:
        raise Http404()
    return course


def get_led_course(request, key):
    """The course for whoever keeps its journal: the team and its teachers."""
    course = get_object_or_404(Course.objects.select_related('author__user', 'organization'), key=key)
    if not course.can_lead(request.user):
        raise Http404()
    return course


def can_teach(user):
    return user.is_authenticated and (user.profile.has_teacher_right('courses') or Course.is_admin(user))


def course_stats(courses):
    return courses.annotate(
        lesson_total=Count('lessons', filter=Q(lessons__is_draft=False), distinct=True),
        rating=Avg('reviews__rating'), review_total=Count('reviews', distinct=True),
    ).select_related('author__user')


def visible_courses():
    return Course.objects.filter(access=Course.PUBLIC, status=Course.PUBLISHED, is_hidden=False, is_deleted=False)


# ---------------------------------------------------------------- catalog

def catalog(request):
    courses = course_stats(visible_courses())
    query = request.GET.get('q', '').strip()[:100]
    subject = request.GET.get('subject', '').strip()[:60]
    language = request.GET.get('lang', '').strip()[:2]
    if query:
        courses = courses.filter(Q(title__icontains=query) | Q(description__icontains=query) |
                                 Q(subject__icontains=query))
    if subject:
        courses = courses.filter(subject__iexact=subject)
    if language in dict(Course.LANGUAGES):
        courses = courses.filter(language=language)
    order = request.GET.get('order')
    courses = courses.order_by('-enrollments_count', '-updated', '-id') if order == 'popular' else \
        courses.order_by('-updated', '-id')
    page = Paginator(courses, CATALOG_PAGE).get_page(request.GET.get('page'))
    subjects = cache.get('co:subjects')
    if subjects is None:
        subjects = list(visible_courses().exclude(subject='').values('subject').annotate(c=Count('id'))
                        .order_by('-c').values_list('subject', flat=True)[:20])
        cache.set('co:subjects', subjects, 300)
    return render(request, 'courses/catalog.html', {
        'title': _('Курсы'), 'page': page, 'query': query, 'subject': subject, 'subjects': subjects,
        'order': order or 'new', 'lang': language, 'closed': section_closed(),
        'can_teach': can_teach(request.user), 'learning': learning_ids(request, page.object_list),
    })


def learning_ids(request, courses):
    """Courses of the list the user is going through: their cards open the lesson where the learner stopped."""
    if not request.user.is_authenticated:
        return set()
    rows = CourseEnrollment.objects.filter(profile=request.profile, course__in=[c.id for c in courses],
                                           completed_at=None) \
        .exclude(Q(course__author=request.profile) | Q(course__coauthors=request.profile))
    return set(rows.values_list('course_id', flat=True))


@login_required
def my_courses(request):
    profile = request.profile
    learning = []
    for enrollment in CourseEnrollment.objects.filter(profile=profile, course__is_deleted=False) \
            .select_related('course__author__user', 'last_lesson').order_by('-joined'):
        course = enrollment.course
        progress = logic.build_progress(enrollment)
        learning.append({'enrollment': enrollment, 'course': course, 'progress': progress,
                         'visible': course.can_view(request.user)})
    teaching = course_stats(Course.objects.filter(Q(author=profile) | Q(coauthors=profile) | Q(teachers=profile),
                                                  is_deleted=False).distinct()).order_by('-updated')
    team = set(Course.objects.filter(Q(author=profile) | Q(coauthors=profile)).values_list('id', flat=True))
    waiting = logic.pending_works().filter(block__lesson__course__in=[c.id for c in teaching]).values(
        'block__lesson__course').annotate(c=Count('id')).order_by()
    waiting = {row['block__lesson__course']: row['c'] for row in waiting}
    for course in teaching:
        course.waiting = waiting.get(course.id, 0)
        course.in_team = course.id in team
        if course.waiting and not course.sees_all_classes(request.user):
            course.waiting = logic.pending_works().filter(
                block__lesson__course=course,
                enrollment__in=course_classes.visible_enrollments(course, request.user)).count()
    return render(request, 'courses/my.html', {
        'title': _('Мои курсы'), 'learning': learning, 'teaching': teaching, 'can_teach': can_teach(request.user),
    })


# ---------------------------------------------------------------- course page

def get_enrollment(request, course):
    if not request.user.is_authenticated:
        return None
    return CourseEnrollment.objects.filter(course=course, profile=request.profile).first()


def structure(course, lessons):
    """Lessons grouped by module for the program: [(module or None, [lessons])]."""
    groups, index = [], {}
    for lesson in lessons:
        key = lesson.module_id
        if key not in index:
            index[key] = (lesson.module, [])
            groups.append(index[key])
        index[key][1].append(lesson)
    return groups


def course_detail(request, key):
    from judge.views.course_journal import grade_summary
    from judge.views.course_materials import visible_materials
    course = get_course(request, key)
    can_edit = course.can_edit(request.user)
    lessons = logic.ordered_lessons(course, drafts=can_edit)
    enrollment = get_enrollment(request, course)
    progress = logic.build_progress(enrollment, [x for x in lessons if not x.is_draft]) if enrollment else None
    reviews = course.reviews.select_related('profile__user')
    summary = reviews.aggregate(avg=Avg('rating'), n=Count('id'))
    mine = reviews.filter(profile=request.profile).first() if request.user.is_authenticated else None
    first = next((x for x in lessons if not x.is_draft), None)
    join_request = course_requests.of(course, request.profile) \
        if request.user.is_authenticated and enrollment is None else None
    return render(request, 'courses/detail.html', {
        'title': course.title, 'meta_description': plain_description(course.description), 'course': course,
        'groups': structure(course, lessons), 'enrollment': enrollment,
        'progress': progress, 'can_edit': can_edit, 'lesson_total': sum(1 for x in lessons if not x.is_draft),
        'has_srsp': srsp.has_section(course),
        'reviews': reviews[:20], 'summary': summary, 'my_review': mine, 'first': first,
        'closed': section_closed(), 'can_review': enrollment is not None and course.reviews_on, 'now': timezone.now(),
        'authors': [course.author] + list(course.coauthors.select_related('user')),
        'grades': grade_summary(enrollment, progress) if enrollment else None,
        'materials': visible_materials(course) if enrollment or can_edit else [],
        'grades_hidden': gradebook.marks_hidden(course),
        'can_copy': can_edit, 'can_delete': course.can_delete(request.user),
        'enrollment_open': course_rules.enrollment_open(course),
        'by_request': not can_edit and (course_rules.by_request(course) or
                                        bool(join_request and join_request.was_expelled)),
        'is_full': course_rules.is_full(course), 'join_request': join_request,
        'requests': course_requests.pending(course).count() if can_edit else 0,
        'price': course_rules.price(course), 'paid': course_rules.is_paid(course),
        'may_leave': course_rules.may_leave(course), 'shows_count': course_rules.shows_count(course) or can_edit,
        'announcement': course_rules.announcement(course) if enrollment else '',
        'pin_needed': bool(course_rules.enroll_pin(course)) and not can_edit,
        'is_teacher': not can_edit and course.is_teacher(request.user),
        'class_join': course.study_groups.filter(is_archived=False, joining_open=True).exists(),
    })


PIN_TRIES = 10            # wrong PINs a user may type ...
PIN_WINDOW = 15 * 60      # ... in this many seconds


def pin_refusal(request, course):
    """Why a newcomer may not enrol with the PIN they typed; None when they may. The course team needs no PIN."""
    if not course_rules.enroll_pin(course) or course.can_edit(request.user):
        return None
    key = 'course-pin:%d:%d' % (course.id, request.user.id)
    if cache.get(key, 0) >= PIN_TRIES:
        return _('Слишком много попыток. Попробуйте позже.')
    if course_rules.pin_matches(course, request.POST.get('pin')):
        return None
    cache.add(key, 0, PIN_WINDOW)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, PIN_WINDOW)
    return _('Неверный пин-код.')


@login_required
@require_POST
def enroll(request, key):
    course = get_course(request, key)
    blocked = guard_write(request)
    if blocked:
        return blocked
    if course.status != Course.PUBLISHED:
        return message(request, _('Курс ещё не опубликован.'), reverse('course_detail', args=[key]))
    back = reverse('course_detail', args=[key])
    if get_enrollment(request, course) is None:
        if not course_rules.enrollment_open(course):
            return message(request, _('Запись на курс закрыта.'), back)
        team = course.can_edit(request.user)
        if course_rules.is_full(course) and not team:
            return message(request, _('Мест на курсе нет.'), back)
        refusal = pin_refusal(request, course)
        if refusal:
            return message(request, refusal, back, status=403)
        if (course_rules.by_request(course) or course_requests.is_expelled(course, request.profile)) and not team:
            course_requests.send(course, request.profile, request.POST.get('text', ''))
            return redirect(back)
        if course_requests.of(course, request.profile) and course_requests.of(course, request.profile).was_expelled \
                and not team:
            return redirect(back)   # an expelled learner's request waits for the team
    course_requests.enrol(course, request.profile)
    return redirect('course_learn', key=key)


@login_required
@require_POST
def unenroll(request, key):
    course = get_course(request, key)
    blocked = guard_write(request)
    if blocked:
        return blocked
    enrollment = get_enrollment(request, course)
    if enrollment is not None and not course_rules.may_leave(course):
        return message(request, _('Отписка с курса закрыта.'), reverse('course_detail', args=[key]))
    if enrollment is not None and (enrollment.attempts.exists() or enrollment.submissions.exists() or
                                   enrollment.marks.exists()):
        # Leaving would wipe test attempts and works (and reset attempt limits).
        return message(request, _('Нельзя отписаться: у вас есть сданные тесты или задания.'),
                       reverse('course_detail', args=[key]))
    deleted = CourseEnrollment.objects.filter(course=course, profile=request.profile, completed_at=None,
                                              certificate_code=None).delete()[0]
    if deleted:
        Course.objects.filter(id=course.id, enrollments_count__gt=0) \
            .update(enrollments_count=F('enrollments_count') - 1)
    return redirect('course_detail', key=key)


@login_required
@require_POST
def withdraw_request(request, key):
    course = get_course(request, key)
    course_requests.withdraw(course, request.profile)
    return redirect('course_detail', key=key)


@login_required
@require_POST
def rate(request, key):
    course = get_course(request, key)
    blocked = guard_write(request)
    if blocked:
        return blocked
    if not course.reviews_on or get_enrollment(request, course) is None:
        raise Http404()
    try:
        rating = min(5, max(1, int(request.POST.get('rating', '5'))))
    except ValueError:
        rating = 5
    CourseReview.objects.update_or_create(course=course, profile=request.profile, defaults={
        'rating': rating, 'text': request.POST.get('text', '').strip()[:2000]})
    feedback.saved(request)
    return redirect(reverse('course_detail', args=[key]) + '#reviews')


# ---------------------------------------------------------------- lessons

def learn(request, key):
    """The next lesson to continue with."""
    course = get_course(request, key)
    enrollment = get_enrollment(request, course)
    lessons = [x for x in logic.ordered_lessons(course)]
    if not lessons:
        return message(request, _('В курсе пока нет уроков.'), reverse('course_detail', args=[key]))
    if enrollment is None:
        if not (course.can_edit(request.user) or course.is_teacher(request.user)):
            return redirect('course_detail', key=key)
        return redirect('course_lesson', key=key, lesson_id=lessons[0].id)
    progress = logic.build_progress(enrollment, lessons)
    return redirect('course_lesson', key=key, lesson_id=resume_lesson(enrollment, lessons, progress).id)


def resume_lesson(enrollment, lessons, progress):
    """Where the learner goes on: the lesson opened last if it is not done yet, else the first open lesson not
    done, else the first open one."""
    by_id = {x.id: x for x in lessons}
    last = enrollment.last_lesson_id
    if last in by_id and progress.available.get(last) and not progress.complete.get(last):
        return by_id[last]
    return next((x for x in lessons if progress.available.get(x.id) and not progress.complete.get(x.id)), None) or \
        next((x for x in lessons if progress.available.get(x.id)), lessons[0])


def test_context(request, block, rules, state, enrollment, last_attempt_id):
    """Questions without answers for the form, plus the review of the last attempt."""
    questions = logic.test_questions(block, rules['shuffle'], enrollment.id if enrollment else 0)
    limit = rules['attempts']
    info = {'questions': questions, 'limit': limit, 'used': state.attempts if state else 0, 'last': None,
            'show': rules['show_answers'], 'pass_percent': rules['pass_percent'], 'wait': 0}
    # `exhausted` opens the answer key; a pause between attempts must not.
    info['exhausted'] = bool(limit) and info['used'] >= limit
    info['can_try'] = enrollment is not None and not info['exhausted']
    if enrollment is not None:
        attempts = CourseAttempt.objects.filter(enrollment=enrollment, block=block)
        attempt = attempts.filter(id=last_attempt_id).first() if last_attempt_id else attempts.first()
        latest = attempts.first()
        seconds = course_rules.wait_seconds(rules, latest.created if latest else None)
        info['wait'] = (seconds + 59) // 60
        if attempt:
            results = {}
            for q in questions:
                results[q.id] = logic.check_answer(q, attempt.answers.get(str(q.id)), list(q.options.all()))
            info['last'] = {'attempt': attempt, 'results': results, 'answers': attempt.answers}
    return info


def code_context(block, enrollment, work):
    """A task checked by tests: the learner's variant, the code to start from, tries and the last report."""
    number, variant = code_tests.variant_for(block, enrollment)
    tries = list(CourseWork.objects.filter(enrollment=enrollment, block=block).order_by('-submitted', '-id')) \
        if enrollment else []
    latest = tries[0] if tries else None
    tests = (latest.signals or {}).get('tests') or {} if latest else {}
    return {'variant': number + 1 if len(code_tests.variants(block)) > 1 else 0, 'title': variant['title'],
            'text': variant['text'] if variant['text'] != block.text else '',
            'code': latest.text if latest else variant['starter'],
            'used': len(tries), 'allowed': code_tests.attempts_allowed(block),
            'pending': latest is not None and latest.status == CourseWork.PENDING,
            'report': tests.get('report', ''), 'error': tests.get('error', '')}


def lesson_blocks(request, course, lesson, lessons_blocks, progress, enrollment, last_attempt_id):
    items = []
    for block in lessons_blocks:
        item = {'block': block, 'state': progress.states.get(block.id) if progress else None}
        if block.type == CourseBlock.TEST:
            rules = course_rules.of_block(course, lesson, block)
            item['test'] = test_context(request, block, rules, item['state'], enrollment, last_attempt_id)
        elif block.type == CourseBlock.ASSIGNMENT:
            item['allow_text'] = bool(logic.block_setting(block, 'allow_text', True))
            item['allow_file'] = bool(logic.block_setting(block, 'allow_file', True))
            item['work'] = item['state'].work if item['state'] else None
            item['cheat_label'] = work_checks.learner_label(item['work']) if item['work'] else None
            if code_tests.is_code(block):
                item['code'] = code_context(block, enrollment, item['work'])
            elif projects.is_project(block):
                item['project'] = project_context(block, enrollment, item['work'])
            elif course_hosting.is_hosting(block):
                item['hosting'] = course_hosting.context(block, enrollment, item['work'])
            else:
                item['variant_number'], item['variant'] = srsp.variant_for(block, enrollment)
                item['criteria'] = srsp.criteria(block)
                item['code_answer'] = srsp.code_answer(block)
                work = item['work']
                item['criteria_got'] = srsp.criteria_points(block, work) if work and \
                    work.status == CourseWork.GRADED else []
                explain = projects.explain_state(work) if work and work.status == CourseWork.GRADED else {}
                if explain.get('questions'):
                    item['explain'], item['minutes'] = explain, projects.EXPLAIN_MINUTES
                    item['capped'] = explain.get('share') is None or explain['share'] * 100 < projects.EXPLAIN_NEED
                    item['left'] = projects.seconds_left(explain) if explain.get('started') else \
                        projects.EXPLAIN_MINUTES * 60
        elif block.type == CourseBlock.EXAM:
            item['exam'] = block.exam if block.exam_id and not block.exam.is_deleted else None
            item['pass_percent'] = int(logic.block_setting(block, 'pass_percent', 0))
        elif block.type == CourseBlock.PROBLEM and block.problem_id:
            item['problem'] = block.problem
            item['pass_percent'] = int(logic.block_setting(block, 'pass_percent', 100))
            item['cheat_label'] = solution_checks.learner_label(enrollment.profile_id, block.problem_id) \
                if enrollment else None
        items.append(item)
    return items


def lesson(request, key, lesson_id):
    from judge.views.course_materials import visible_materials
    course = get_course(request, key)
    team = course.can_edit(request.user)
    enrollment = get_enrollment(request, course)
    current = get_object_or_404(CourseLesson, id=lesson_id, course=course)
    if current.is_draft and not team:
        raise Http404()
    # A teacher of the course looks through the lessons as the team does, without drafts and editing.
    looks = team or course.is_teacher(request.user)
    if enrollment is None and not looks:
        return redirect('course_detail', key=key)
    lessons = logic.ordered_lessons(course, drafts=team and enrollment is None)
    visible = [x for x in lessons if not x.is_draft]
    block_map = logic.blocks_by_lesson(course)
    progress = logic.build_progress(enrollment, visible, block_map) if enrollment else None
    if progress is None:
        # Preview for the team: everything open, nothing is saved.
        class Preview:
            states, complete, available, percent, score_percent = {}, {}, {}, 0, None
        progress_view = Preview()
        for x in lessons:
            progress_view.available[x.id] = True
            progress_view.complete[x.id] = False
    else:
        progress_view = progress
    if not progress_view.available.get(current.id, False) and not looks:
        text = _('Урок откроется %s.') % timezone.localtime(current.open_at).strftime('%d.%m.%Y %H:%M') \
            if current.open_at and current.open_at > timezone.now() else _('Сначала пройдите предыдущие уроки.')
        return message(request, text, reverse('course_detail', args=[key]))
    if enrollment is not None:
        logic.touch_lesson(enrollment, current)
        if enrollment.last_lesson_id != current.id:
            CourseEnrollment.objects.filter(id=enrollment.id).update(last_lesson=current)
        progress = logic.build_progress(enrollment, visible, block_map)
        logic.refresh(enrollment, progress)
        progress_view = progress
    index = next((i for i, x in enumerate(lessons) if x.id == current.id), 0)
    previous = lessons[index - 1] if index > 0 else None
    following = lessons[index + 1] if index + 1 < len(lessons) else None
    last_attempt = request.GET.get('attempt')
    items = lesson_blocks(request, course, current, block_map.get(current.id, []), progress, enrollment,
                          int(last_attempt) if last_attempt and last_attempt.isdigit() else None)
    comments = list(CourseComment.objects.filter(lesson=current).select_related('author__user'))
    roots = [c for c in comments if c.parent_id is None]
    replies = {}
    for c in comments:
        if c.parent_id:
            replies.setdefault(c.parent_id, []).append(c)
    is_closed = logic.lesson_is_closed(course, current)
    return render(request, 'courses/learn.html', {
        'title': current.title, 'course': course, 'lesson': current, 'groups': structure(course, lessons),
        'items': items, 'enrollment': enrollment, 'progress': progress_view, 'team': team,
        'preview': enrollment is None, 'previous': previous, 'following': following, 'roots': roots,
        'replies': replies, 'closed': is_closed, 'comment_error': None,
        'comments_on': course_rules.comments_on(course),
        'marked': bool(progress and current.id in progress.progress and progress.progress[current.id].marked_at),
        'complete': progress_view.complete.get(current.id, False), 'draft': current.is_draft,
        'finished': enrollment is not None and enrollment.completed_at is not None,
        'certificate': enrollment.certificate_code if enrollment else None,
        'materials': visible_materials(course, current), 'disabled': section_closed(),
        'sees_marks': gradebook.learner_sees_marks(course),
        'grades_hidden': gradebook.marks_hidden(course),
    })


def learner_context(request, key, lesson_id):
    """(course, enrollment, lesson) for learner actions; None when the learner may not act."""
    course = get_course(request, key)
    enrollment = get_enrollment(request, course)
    current = get_object_or_404(CourseLesson, id=lesson_id, course=course, is_draft=False)
    return course, enrollment, current


def back_to(key, lesson_id, anchor='', **params):
    url = reverse('course_lesson', args=[key, lesson_id])
    if params:
        url += '?' + '&'.join('%s=%s' % kv for kv in params.items())
    return url + anchor


@login_required
@require_POST
def mark(request, key, lesson_id):
    course, enrollment, current = learner_context(request, key, lesson_id)
    blocked = guard_write(request)
    if blocked:
        return blocked
    if enrollment is None:
        return redirect('course_detail', key=key)
    progress = logic.build_progress(enrollment)
    if not progress.available.get(current.id):
        raise Http404()
    logic.touch_lesson(enrollment, current, mark=True)
    logic.refresh(enrollment)
    return redirect('course_lesson', key=key, lesson_id=lesson_id)


@login_required
@require_POST
def submit_test(request, key, lesson_id, block_id):
    course, enrollment, current = learner_context(request, key, lesson_id)
    block = get_object_or_404(CourseBlock, id=block_id, lesson=current, type=CourseBlock.TEST)
    blocked = guard_write(request)
    if blocked:
        return blocked
    if enrollment is None:
        return redirect('course_detail', key=key)
    progress = logic.build_progress(enrollment)
    if not progress.available.get(current.id):
        raise Http404()
    if logic.lesson_is_closed(course, current):
        return message(request, _('Срок сдачи прошёл.'), back_to(key, lesson_id))
    rules = course_rules.of_block(course, current, block)
    here = back_to(key, lesson_id, '#block-%d' % block.id)
    with transaction.atomic():
        # Locking the enrollment makes parallel requests wait: rows that do not exist yet cannot be locked.
        CourseEnrollment.objects.select_for_update().get(id=enrollment.id)
        earlier = CourseAttempt.objects.filter(enrollment=enrollment, block=block)
        if rules['attempts'] and earlier.count() >= rules['attempts']:
            return message(request, _('Попытки закончились.'), here)
        latest = earlier.first()
        seconds = course_rules.wait_seconds(rules, latest.created if latest else None)
        if seconds:
            return message(request, _('Следующая попытка через %d мин.') % ((seconds + 59) // 60), here)
        questions = list(block.questions.all())
        answers = logic.read_answers(questions, request.POST)
        score, total, _results = logic.grade_test(block, answers)
        attempt = CourseAttempt.objects.create(enrollment=enrollment, block=block, answers=answers,
                                               score=score, total=total)
    logic.touch_lesson(enrollment, current)
    logic.refresh(enrollment)
    return redirect(back_to(key, lesson_id, '#block-%d' % block.id, attempt=attempt.id))


def clean_work_file(upload):
    """(ok, error). Files of learners: limited in size and kind, never served as pages."""
    ext = os.path.splitext(upload.name)[1].lower()
    if ext not in WORK_EXT:
        return _('Этот тип файла не принимается.')
    if upload.size > WORK_MAX:
        return _('Файл больше 10 МБ.')
    return None


@login_required
@require_POST
def submit_work(request, key, lesson_id, block_id):
    course, enrollment, current = learner_context(request, key, lesson_id)
    block = get_object_or_404(CourseBlock, id=block_id, lesson=current, type=CourseBlock.ASSIGNMENT)
    blocked = guard_write(request)
    if blocked:
        return blocked
    if enrollment is None:
        return redirect('course_detail', key=key)
    progress = logic.build_progress(enrollment)
    if not progress.available.get(current.id):
        raise Http404()
    back = back_to(key, lesson_id, '#block-%d' % block.id)
    if logic.lesson_is_closed(course, current):
        return message(request, _('Срок сдачи прошёл.'), back)
    if code_tests.is_code(block):
        return submit_code(request, course, enrollment, current, block, back)
    if projects.is_project(block):
        try:
            projects.submit(block, enrollment, request.FILES.getlist('files'))
        except projects.ProjectError as error:
            return message(request, str(error), back)
        logic.touch_lesson(enrollment, current)
        return redirect(back)
    if course_hosting.is_hosting(block):
        # Checked by the teacher only: no automatic grade and no model check.
        try:
            course_hosting.submit(block, enrollment, request.POST.get('project'))
        except course_hosting.StepError as error:
            return message(request, str(error), back)
        logic.touch_lesson(enrollment, current)
        return redirect(back)
    last = CourseWork.objects.filter(enrollment=enrollment, block=block).first()
    if last is not None and last.status == CourseWork.GRADED:
        return message(request, _('Работа уже оценена.'), back)
    if CourseWork.objects.filter(enrollment=enrollment, block=block).count() >= WORK_VERSIONS:
        return message(request, _('Слишком много версий этой работы. Дождитесь проверки.'), back)
    text = request.POST.get('text', '').strip()[:20000]
    upload = request.FILES.get('file')
    if not logic.block_setting(block, 'allow_text', True):
        text = ''
    if not logic.block_setting(block, 'allow_file', True):
        upload = None
    if not text and upload is None:
        return message(request, _('Напишите ответ или приложите файл.'), back)
    if upload is not None:
        error = clean_work_file(upload)
        if error:
            return message(request, error, back)
    work = CourseWork(enrollment=enrollment, block=block, text=text,
                      signals=ai_suspicion.signals_from_post(request.POST.get('signals')) if text else {})
    if upload is not None:
        work.file_name = os.path.basename(upload.name)[:120]
        work.file = upload
    work.save()
    logic.touch_lesson(enrollment, current)
    by_ai = course.ai_check and course_grader.is_available(course)   # wins over counting unchecked
    if course.auto_mode and not by_ai:
        logic.autograde(work, block)
        logic.refresh(enrollment)
    elif by_ai:
        transaction.on_commit(lambda: course_grader.launch(work.id))
    return redirect(back)


def submit_code(request, course, enrollment, lesson, block, back):
    """Code checked by hidden tests: handed in again while tries are left, the best try counts."""
    works = CourseWork.objects.filter(enrollment=enrollment, block=block)
    if works.filter(status=CourseWork.PENDING).exists():
        return message(request, _('Предыдущая попытка ещё проверяется.'), back)
    if works.count() >= code_tests.attempts_allowed(block):
        return message(request, _('Попытки закончились.'), back)
    code = request.POST.get('text', '').replace('\r\n', '\n')[:code_tests.MAX_CODE]
    if not code.strip():
        return message(request, _('Напишите код.'), back)
    work = CourseWork.objects.create(enrollment=enrollment, block=block, text=code,
                                     signals=ai_suspicion.signals_from_post(request.POST.get('signals')))
    logic.touch_lesson(enrollment, lesson)
    transaction.on_commit(lambda: code_tests.launch(work.id))
    return redirect(back)


def srsp_section(request, key):
    """The cards of the СРСП of the course: the task, the variant, the criteria and the learner's result."""
    course = get_course(request, key)
    enrollment = get_enrollment(request, course)
    if enrollment is None and not (course.can_edit(request.user) or course.is_teacher(request.user)):
        return redirect('course_detail', key=key)
    progress = logic.build_progress(enrollment) if enrollment else None
    cards = srsp.section(course, enrollment)
    for card in cards:
        card['open'] = progress is None or progress.available.get(card['lesson'].id, False)
        card['closed'] = logic.lesson_is_closed(course, card['lesson'])
    return render(request, 'courses/srsp.html', {
        'title': _('СРСП: %s') % course.title, 'course': course, 'cards': cards, 'enrollment': enrollment,
        'grades_hidden': gradebook.marks_hidden(course),
    })


def project_step(request, key, lesson_id, block_id):
    """(enrollment, block, back) of a project step the learner may act on now; raises Http404."""
    course, enrollment, current = learner_context(request, key, lesson_id)
    block = get_object_or_404(CourseBlock, id=block_id, lesson=current, type=CourseBlock.ASSIGNMENT)
    if enrollment is None or not (projects.is_project(block) or srsp.code_answer(block)) or \
            not logic.build_progress(enrollment).available.get(current.id):
        raise Http404()
    return course, enrollment, block, back_to(key, lesson_id, '#block-%d' % block.id)


@login_required
@require_POST
def project_topic(request, key, lesson_id, block_id):
    course, enrollment, block, back = project_step(request, key, lesson_id, block_id)
    blocked = guard_write(request)
    if blocked:
        return blocked
    try:
        projects.choose(block, enrollment, int(request.POST.get('topic', '-1')))
    except (ValueError, projects.ProjectError) as error:
        return message(request, str(error) if isinstance(error, projects.ProjectError) else _('Нет такой темы.'), back)
    return redirect(back)


@login_required
@require_POST
def project_explain(request, key, lesson_id, block_id):
    """«Объясни свой код»: opening the questions starts the timer; the answers are sent once."""
    course, enrollment, block, back = project_step(request, key, lesson_id, block_id)
    blocked = guard_write(request)
    if blocked:
        return blocked
    work = CourseWork.objects.filter(enrollment=enrollment, block=block).order_by('-id').first()
    if work is None or work.status != CourseWork.GRADED:
        raise Http404()
    if request.POST.get('start'):
        projects.start_explain(work)
        return redirect(back)
    questions = projects.explain_state(work).get('questions') or []
    answers = [request.POST.get('a%d' % n, '') for n in range(len(questions))]
    try:
        projects.answer_explain(work, answers, ai_suspicion.signals_from_post(request.POST.get('signals')))
    except projects.ProjectError as error:
        return message(request, str(error), back)
    return redirect(back)


def project_context(block, enrollment, work):
    """Topics, the chosen one, tries, the report of the last version and the questions about its code."""
    number, topic = projects.chosen_topic(block, enrollment)
    taken = projects.taken(block, enrollment) if enrollment and number is None else {}
    limit = projects.per_group(block)
    rows = [{'n': n, 'title': t['title'], 'full': bool(limit and taken.get(n, 0) >= limit)}
            for n, t in enumerate(projects.topics(block))]
    tries = CourseWork.objects.filter(enrollment=enrollment, block=block).count() if enrollment else 0
    explain = projects.explain_state(work) if work else {}
    return {'topics': rows, 'topic': topic, 'number': number, 'used': tries,
            'allowed': projects.attempts_allowed(block), 'report': projects.report(work) if work and
            work.status == CourseWork.GRADED else None, 'pending': work is not None and
            work.status == CourseWork.PENDING, 'explain': explain,
            'left': projects.seconds_left(explain) if explain.get('started') else projects.EXPLAIN_MINUTES * 60,
            'minutes': projects.EXPLAIN_MINUTES}


@login_required
@require_POST
def add_comment(request, key, lesson_id):
    course = get_course(request, key)
    current = get_object_or_404(CourseLesson, id=lesson_id, course=course)
    blocked = guard_write(request)
    if blocked:
        return blocked
    team = course.can_edit(request.user)
    if get_enrollment(request, course) is None and not team:
        raise Http404()
    if current.is_draft and not team:
        raise Http404()
    if not team and not course_rules.comments_on(course):
        raise Http404()
    if not team and not logic.build_progress(get_enrollment(request, course)).available.get(current.id):
        raise Http404()
    text = request.POST.get('text', '').strip()[:3000]
    parent = None
    if request.POST.get('parent', '').isdigit():
        parent = CourseComment.objects.filter(id=int(request.POST['parent']), lesson=current, parent=None).first()
    if text and not request.profile.mute:
        counter = 'course:comments:%d' % request.profile.id
        cache.add(counter, 0, 60)
        if not team and cache.incr(counter) > COMMENTS_PER_MINUTE:
            return message(request, _('Слишком много комментариев подряд. Подождите минуту.'),
                           back_to(key, lesson_id, '#comments'))
        CourseComment.objects.create(lesson=current, author=request.profile, text=text, parent=parent)
    return redirect(back_to(key, lesson_id, '#comments'))


@login_required
@require_POST
def delete_comment(request, key, comment_id):
    course = get_course(request, key)
    comment = get_object_or_404(CourseComment, id=comment_id, lesson__course=course)
    if comment.author_id == request.profile.id or course.can_edit(request.user):
        lesson_id = comment.lesson_id
        comment.delete()
        return redirect(back_to(key, lesson_id, '#comments'))
    raise Http404()


# ---------------------------------------------------------------- files (served only to those who may see them)

def send_file(field, name=None):
    if not field:
        raise Http404()
    try:
        handle = field.open('rb')
    except (FileNotFoundError, ValueError):
        raise Http404()
    response = FileResponse(handle, as_attachment=True, filename=name or os.path.basename(field.name))
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response


@login_required
def block_file(request, key, block_id):
    course = get_course(request, key)
    block = get_object_or_404(CourseBlock, id=block_id, lesson__course=course, type=CourseBlock.FILE)
    if block.lesson.is_draft and not course.can_edit(request.user):
        raise Http404()
    if not course.can_edit(request.user):
        enrollment = get_enrollment(request, course)
        if enrollment is None or not logic.build_progress(enrollment).available.get(block.lesson_id):
            raise Http404()
    return send_file(block.file, block.title and (block.title + os.path.splitext(block.file.name)[1]))


@login_required
def work_file(request, key, work_id):
    course = get_course(request, key)
    work = get_object_or_404(CourseWork.objects.select_related('enrollment'), id=work_id,
                             block__lesson__course=course)
    if work.enrollment.profile_id != request.profile.id and not course.can_edit(request.user):
        raise Http404()
    return send_file(work.file, work.file_name)


# ---------------------------------------------------------------- certificate

CERT_MISS_LIMIT = 100  # wrong numbers one address may try per hour: the number is short, the check part is a secret


def certificate_enrollment(request, code):
    """The finished enrollment with this number. Past the limit of wrong guesses an address is refused, except for
    the owner of the certificate (a shared university address must not lock students out of their own certificate)."""
    key = 'cert-miss:%s' % (request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '?')
    found = CourseEnrollment.objects.select_related('course__author__user', 'profile__user').filter(
        Q(completed_at__isnull=False) | Q(certificate_result__isnull=False),
        certificate_code=code.upper(), course__is_deleted=False).first()
    blocked = cache.get(key, 0) >= CERT_MISS_LIMIT
    if found is None:
        if not blocked:
            cache.add(key, 0, 3600)
            try:
                cache.incr(key)
            except ValueError:
                cache.set(key, 1, 3600)
        raise PermissionDenied() if blocked else Http404()
    if blocked and not (request.user.is_authenticated and request.profile.id == found.profile_id):
        raise PermissionDenied()
    return found


def certificate_page(request, code):
    from judge.views.course_journal import certificate_summary, parts_title
    try:
        enrollment = certificate_enrollment(request, code)
    except Http404:
        taken = course_revoke.revoked_holder(code)
        if taken is None:
            raise
        return render(request, 'courses/certificate_revoked.html', {
            'title': _('Сертификат отозван'), 'code': code.upper(), 'course': taken.course}, status=410)
    is_owner = request.user.is_authenticated and request.profile.id == enrollment.profile_id
    name = logic.holder_name(enrollment)
    locked = bool(enrollment.certificate_name)
    surname, first, patronymic = logic.split_name(enrollment.profile.user)
    return render(request, 'courses/certificate.html', {
        'title': _('Сертификат'), 'enrollment': enrollment, 'course': enrollment.course,
        'grades': certificate_summary(enrollment), 'issued': logic.certificate_date(enrollment),
        'parts': parts_title(enrollment),
        'instructor': logic.short_name(logic.instructor_name(enrollment.course)),
        'code': enrollment.certificate_code, 'is_owner': is_owner, 'name': name,
        'ask_name': is_owner and not locked and (not name or request.GET.get('edit') == '1'), 'locked': locked,
        'form': {'surname': surname, 'name': first, 'patronymic': patronymic}, 'error': request.GET.get('error'),
    })


@login_required
@require_POST
def certificate_name(request, code):
    enrollment = certificate_enrollment(request, code)
    if request.profile.id != enrollment.profile_id:
        raise Http404()
    if enrollment.certificate_name:
        return redirect('course_certificate', code=enrollment.certificate_code)  # only an administrator renames it
    surname, name, patronymic = (' '.join(request.POST.get(key, '').split())
                                 for key in ('surname', 'name', 'patronymic'))
    if not surname or not name or len(surname) > 60 or len(name) > 60 or len(patronymic) > 60:
        return redirect(reverse('course_certificate', args=[enrollment.certificate_code]) + '?edit=1&error=1')
    logic.save_name(request.user, surname, name, patronymic)
    CourseEnrollment.objects.filter(id=enrollment.id, certificate_name='').update(
        certificate_name=logic.full_name(request.user)[:200])
    feedback.saved(request)
    return redirect('course_certificate', code=enrollment.certificate_code)


def certificate_qr(request, code):
    import qrcode
    import qrcode.image.svg
    enrollment = certificate_enrollment(request, code)
    url = request.build_absolute_uri(reverse('course_certificate', args=[enrollment.certificate_code]))
    image = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=1)
    buf = BytesIO()
    image.save(buf)
    response = HttpResponse(buf.getvalue(), content_type='image/svg+xml')
    response['Cache-Control'] = 'public, max-age=3600'
    return response


def certificate_pdf(request, code):
    from judge.utils.course_certificate import certificate_pdf as render_pdf
    enrollment = certificate_enrollment(request, code)
    if not logic.holder_name(enrollment):
        # No name to print: the owner is asked for it on the certificate page, nobody else gets a PDF.
        if request.user.is_authenticated and request.profile.id == enrollment.profile_id:
            return redirect('course_certificate', code=enrollment.certificate_code)
        raise Http404()
    url = request.build_absolute_uri(reverse('course_certificate', args=[enrollment.certificate_code]))
    response = HttpResponse(render_pdf(enrollment, url), content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="certificate-%s.pdf"' % enrollment.certificate_code
    return response
