"""The course step «Проект на хостинге»: an assignment answered with one of the learner's projects in «Проекты».

The learner picks a running (or sleeping) project of their own and hands it in. The work keeps the address and the
commit that ran at that moment (judge.models.HostedSubmission), so the teacher checks exactly that version. Such
works are graded by the teacher only: no automatic grading and no model check.
"""
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils.translation import gettext as _

from judge.models import CourseBlock, CourseWork

MODE = 'hosting'
VERSIONS = 20         # versions of one step by one learner, as for other assignments


class StepError(ValueError):
    """A refusal to show to the learner as it is."""


def is_hosting(block):
    return block.type == CourseBlock.ASSIGNMENT and (block.data or {}).get('mode') == MODE


def settings():
    """What the editor stores for the step (the answer is a text: the address and the commit)."""
    return {'mode': MODE, 'allow_text': True, 'allow_file': False}


def good_builds(project_ref='pk'):
    from judge.models import HostedBuild
    return HostedBuild.objects.filter(project=OuterRef(project_ref), status=HostedBuild.SUCCESS)


def eligible(profile):
    """The learner's projects that can be handed in: running or asleep, a site with a successful build or a base
    for an app."""
    from judge.models import HostedProject
    return HostedProject.objects.filter(owner=profile, status__in=(HostedProject.RUNNING, HostedProject.SLEEPING)) \
        .filter(Q(kind=HostedProject.APP) | Q(Exists(good_builds()))).select_related('current_build') \
        .order_by('name', 'id')


def build_of(project):
    """The build that runs now, else the newest successful one."""
    from judge.models import HostedBuild
    build = project.current_build
    if build is not None and build.status == HostedBuild.SUCCESS:
        return build
    return project.builds.filter(status=HostedBuild.SUCCESS).order_by('-id').first()


def repo_url(repo, commit=''):
    if not repo:
        return ''
    return 'https://github.com/%s/tree/%s' % (repo, commit) if commit else 'https://github.com/%s' % repo


def submit(block, enrollment, project_id):
    """Hands in a project: a new CourseWork waiting for the teacher and its HostedSubmission. Returns the work."""
    from judge.models import HostedSubmission
    from judge.utils.hosting.config import project_url
    try:
        project_id = int(project_id)
    except (TypeError, ValueError):
        raise StepError(_('Выберите проект.'))
    project = eligible(enrollment.profile).filter(id=project_id).first()
    if project is None:
        raise StepError(_('Проект не найден или не работает.'))
    works = CourseWork.objects.filter(enrollment=enrollment, block=block)
    last = works.first()
    if last is not None and last.status == CourseWork.GRADED:
        raise StepError(_('Работа уже оценена.'))
    if works.count() >= VERSIONS:
        raise StepError(_('Слишком много версий этой работы. Дождитесь проверки.'))
    build = build_of(project)
    commit = (build.commit if build else '') or project.last_commit
    url = project_url(project)
    lines = [url]
    if project.repo_full_name:
        lines.append('%s@%s' % (project.repo_full_name, commit[:7]) if commit else project.repo_full_name)
    with transaction.atomic():
        work = CourseWork.objects.create(enrollment=enrollment, block=block, text='\n'.join(lines))
        HostedSubmission.objects.create(project=project, work=work, commit=commit, build=build, url=url)
    return work


def describe(submission):
    """What the learner and the teacher see of a handed-in project."""
    if submission is None:
        return None
    project = submission.project
    return {'url': submission.url, 'name': project.name or project.slug, 'repo': project.repo_full_name,
            'commit': submission.commit, 'short': submission.commit[:7],
            'repo_url': repo_url(project.repo_full_name, submission.commit),
            'project_url': reverse('hosting_view', args=[project.pk]), 'status': project.get_status_display(),
            'project_status': project.status}


def infos(works):
    """{work id: describe(...)} for works of this step, one query."""
    from judge.models import HostedSubmission
    ids = [work.id for work in works if is_hosting(work.block)]
    if not ids:
        return {}
    rows = HostedSubmission.objects.filter(work_id__in=ids).select_related('project')
    return {row.work_id: describe(row) for row in rows}


def context(block, enrollment, work):
    """The learner's view of the step: their projects to pick from and the last one handed in."""
    from judge.models import HostedSubmission
    from judge.utils.hosting.config import project_url
    choices = []
    if enrollment is not None:
        for project in eligible(enrollment.profile):
            choices.append({'id': project.id, 'name': project.name or project.slug, 'url': project_url(project),
                            'status': project.get_status_display()})
    handed = describe(HostedSubmission.objects.filter(work=work).select_related('project').first()) if work else None
    return {'on': True, 'projects': choices, 'handed': handed, 'new_url': reverse('hosting_new')}
