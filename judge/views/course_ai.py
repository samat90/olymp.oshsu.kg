"""«Создать с ИИ» for courses: the teacher's form, the progress page and continuing an interrupted draft.

The writing runs in a background thread and keeps its progress in the database; the page asks for it over
plain HTTP, so no request waits for the model.
"""
import threading

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import close_old_connections
from django.db.models import F
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import Course, CourseAIJob
from judge.utils import ai_pool, ai_quota, course_ai, course_logic, study
from judge.views.course import can_teach, guard_write, message

# The whole site may start this many drafts a day (ai_course_site_limit): one course is up to 17 requests to
# the model. The limit of one user is shared with the quiz generator (judge.utils.ai_quota).
SITE_LIMIT = 20
MAX_RUNNING = 3     # drafts being written at the same time


def blocked(request):
    """The reply when the generator may not be used by this user right now, else None."""
    if not can_teach(request.user):
        return message(request, _('Создавать курсы могут только преподаватели.'),
                       reverse('course_catalog'), 403)
    note = study.disabled_note('course_ai')
    if note and not Course.is_admin(request.user):
        return message(request, note, reverse('course_my'), 403)
    return guard_write(request)


def running_jobs():
    return CourseAIJob.objects.filter(status=CourseAIJob.RUNNING, heartbeat__gt=timezone.now() - course_ai.STALE)


def limit_error(request):
    """Why a new draft cannot be started now, or None."""
    if running_jobs().filter(profile=request.profile).exists():
        return _('Предыдущий курс ещё создаётся, подождите.')
    if running_jobs().count() >= MAX_RUNNING:
        return _('Сейчас создаётся несколько курсов. Попробуйте через несколько минут.')
    if ai_quota.unlimited(request.user, request.profile):
        return None   # their own key, or a developer: neither uses up the site's day
    start, _end = study.day_bounds(study.today())
    today = CourseAIJob.objects.filter(created__gte=start)
    if today.count() >= ai_quota.number('COURSE_AI_SITE_LIMIT', 'ai_course_site_limit', SITE_LIMIT):
        return _('Лимит на сегодня исчерпан, попробуйте завтра.')
    return None


def instructor_of(user):
    return course_logic.full_name(user) or user.get_username()


def work(job_id, token, instructor):
    close_old_connections()
    try:
        course_ai.run(job_id, token, instructor)
    finally:
        close_old_connections()


def launch(job, token, instructor):
    threading.Thread(target=work, args=(job.id, token, instructor), daemon=True).start()


@login_required
def start_page(request):
    reply = blocked(request)
    if reply:
        return reply
    error = None
    language = (request.LANGUAGE_CODE or 'ru')[:2]
    values = {'language': language if language in course_ai.LANGUAGE_NAMES else 'ru', 'level': 'easy', 'modules': 2,
              'lessons': 3, 'questions': 5, 'tests': True, 'assignments': False, 'topic': '', 'details': '',
              'subject': ''}
    if request.method == 'POST':
        values = course_ai.clean_params(request.POST)
        if not values['topic']:
            error = _('Напишите тему')
        elif not ai_pool.for_generation(request.user, request.profile):
            error = _('Ваш ключ ИИ сейчас не работает.') if ai_pool.has_own_key(request.profile) \
                else _('ИИ не подключён.')
        else:
            # Two quick presses of the button must not pass the limits together.
            lock = 'course:ai:start:%d' % request.profile.id
            if not cache.add(lock, 1, 30):
                error = _('Предыдущий курс ещё создаётся, подождите.')
            else:
                try:
                    error = limit_error(request)
                    if error is None and not ai_quota.take(request.user, request.profile):
                        error = _('Лимит на сегодня исчерпан, попробуйте завтра.')
                    if error is None:
                        token = course_ai.new_token()
                        job = CourseAIJob.objects.create(profile=request.profile, params=values, token=token)
                        launch(job, token, instructor_of(request.user))
                        return redirect('course_ai_job', job.id)
                finally:
                    cache.delete(lock)
    return render(request, 'courses/ai_new.html', {
        'title': _('Создать курс с ИИ'), 'values': values, 'error': error, 'languages': Course.LANGUAGES,
        'module_choices': range(1, course_ai.MAX_MODULES + 1),
        'lesson_choices': range(1, course_ai.MAX_PER_MODULE + 1), 'max_lessons': course_ai.MAX_LESSONS,
        'max_details': course_ai.MAX_DETAILS,
        'jobs': CourseAIJob.objects.filter(profile=request.profile).select_related('course')[:5],
    })


def own_job(request, job_id):
    job = get_object_or_404(CourseAIJob.objects.select_related('course', 'profile__user'), id=job_id)
    if job.profile_id != request.profile.id and not Course.is_admin(request.user):
        raise Http404()
    return job


def state(job):
    done = sum(row['status'] == 'done' for row in job.plan)
    course = job.course if job.course is not None and not job.course.is_deleted else None
    return {
        'status': job.status, 'stale': course_ai.is_stale(job), 'resume': course_ai.can_resume(job),
        'done': done, 'total': len(job.plan),
        'lessons': [{'module': row['module'], 'title': row['title'], 'status': row['status']} for row in job.plan],
        'title': course.title if course else job.params.get('topic', ''),
        'url': reverse('course_edit', args=[course.key]) if course else None,
    }


@login_required
def job_page(request, job_id):
    job = own_job(request, job_id)
    return render(request, 'courses/ai_job.html', {'title': _('Создать курс с ИИ'), 'job': job, 'state': state(job)})


@login_required
def job_status(request, job_id):
    return JsonResponse(state(own_job(request, job_id)))


@login_required
@require_POST
def resume(request, job_id):
    job = own_job(request, job_id)
    reply = blocked(request)
    if reply:
        return reply
    others = running_jobs().exclude(id=job.id)
    # A draft that produced nothing was given back to the day's allowance: starting it again counts.
    if job.course is None and course_ai.can_resume(job) and job.profile_id == request.profile.id and \
            not ai_quota.take(request.user, request.profile):
        return message(request, _('Лимит на сегодня исчерпан, попробуйте завтра.'),
                       reverse('course_ai_job', args=[job.id]))
    if course_ai.can_resume(job) and ai_pool.generation_specs(job.profile_id) and others.count() < MAX_RUNNING and \
            not others.filter(profile=job.profile).exists():
        token = course_ai.new_token()
        plan = [dict(row, status='wait') if row['status'] == 'failed' else row for row in job.plan]
        # The old token in the filter lets only one of two simultaneous requests restart the job.
        if CourseAIJob.objects.filter(id=job.id, token=job.token).update(
                token=token, status=CourseAIJob.RUNNING, plan=plan, runs=F('runs') + 1, heartbeat=timezone.now()):
            launch(job, token, instructor_of(job.profile.user))
    return redirect('course_ai_job', job.id)
