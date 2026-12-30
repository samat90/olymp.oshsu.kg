"""Projects handed in as answers to steps of a teacher's courses: the newest handed-in version of every learner's
step, with the address, the repository at the handed-in commit, the state of the project, a restart and the way to
grade the work on the course's grading page. Teachers never delete projects or change limits."""
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from judge.models import CourseWork, HostedProject, HostedSubmission
from judge.utils import course_logic
from judge.utils.course_hosting import repo_url
from judge.utils.hosting import rules

PAGE = 50
RESTARTABLE = (HostedProject.RUNNING, HostedProject.SLEEPING, HostedProject.STOPPED, HostedProject.ERROR)
STATE_TAGS = {HostedProject.RUNNING: 'st-tag-ok', HostedProject.SLEEPING: '', HostedProject.QUEUED: 'st-tag-warn',
              HostedProject.BUILDING: 'st-tag-warn', HostedProject.ERROR: 'st-tag-bad',
              HostedProject.BLOCKED: 'st-tag-bad'}


def handed_in(request):
    """Submissions this person may see: of the courses they teach (any course for the administrator); None when
    there is nothing for them here at all."""
    rows = HostedSubmission.objects.filter(work__in=course_logic.latest_works())
    if not rules.can_admin(request.user):
        courses = rules.taught_courses(request.profile)
        if not courses.exists():
            return None
        rows = rows.filter(work__block__lesson__course__in=courses)
    return rows


def search(rows, query):
    for word in query.split()[:5]:
        rows = rows.filter(
            Q(work__enrollment__profile__user__username__icontains=word) |
            Q(work__enrollment__profile__user__first_name__icontains=word) |
            Q(work__enrollment__profile__user__last_name__icontains=word) |
            Q(work__block__lesson__course__title__icontains=word) |
            Q(work__block__lesson__title__icontains=word) | Q(work__block__title__icontains=word) |
            Q(project__name__icontains=word) | Q(project__slug__icontains=word) |
            Q(project__repo_full_name__icontains=word))
    return rows


def row_of(submission):
    work, project = submission.work, submission.project
    course = work.block.lesson.course
    return {
        'id': submission.id, 'student': course_logic.student_name(work.enrollment.profile.user),
        'username': work.enrollment.profile.user.username, 'course': course.title,
        'step': ' · '.join(part for part in (work.block.lesson.title, work.block.title) if part),
        'url': submission.url, 'repo': project.repo_full_name, 'short': submission.commit[:7],
        'repo_url': repo_url(project.repo_full_name, submission.commit), 'submitted': submission.created,
        'project': project, 'state': project.get_status_display(), 'tag': STATE_TAGS.get(project.status, ''),
        'restartable': project.status in RESTARTABLE, 'project_url': reverse('hosting_view', args=[project.pk]),
        'grade_url': '%s?work=%d' % (reverse('course_grading', args=[course.key]), work.id),
        'graded': work.status == CourseWork.GRADED, 'grade': work.grade, 'points': work.block.points,
        'returned': work.status == CourseWork.RETURNED,
    }


def restart(request, rows):
    from judge.utils.hosting import service
    wanted = request.POST.get('project', '')
    submission = rows.filter(project_id=int(wanted)).select_related('project__owner__user').first() \
        if wanted.isdigit() and len(wanted) < 12 else None
    if submission is None:
        raise Http404()
    project = submission.project
    back = request.POST.get('back', '')
    if not url_has_allowed_host_and_scheme(back, allowed_hosts=None) or not back.startswith('/'):
        back = reverse('hosting_teacher')
    if not rules.can_restart(request.user, project) or project.status not in RESTARTABLE:
        return redirect(back)
    try:
        service.restart(project, by=request.profile)
    except rules.HostingError as error:
        context = {'title': _('Проекты учеников'), 'text': str(error), 'back': back}
        return render(request, 'hosting/teacher/message.html', context, status=400)
    return redirect('%s%sdone=%d' % (back, '&' if '?' in back else '?', project.id))


@login_required
def index(request, *args, **kwargs):
    rows = handed_in(request)
    if rows is None:
        raise Http404()
    if request.method == 'POST':
        return restart(request, rows)
    query = request.GET.get('q', '').strip()[:100]
    found = search(rows, query).select_related(
        'project', 'work__enrollment__profile__user', 'work__block__lesson__course').order_by('-created', '-id')
    page = Paginator(found, PAGE).get_page(request.GET.get('page'))
    done = request.GET.get('done', '')
    return render(request, 'hosting/teacher/index.html', {
        'title': _('Проекты учеников'), 'query': query, 'page': page,
        'rows': [row_of(submission) for submission in page.object_list],
        'done': int(done) if done.isdigit() and len(done) < 12 else 0,
    })
