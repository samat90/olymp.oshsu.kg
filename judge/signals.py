import errno
import os
from typing import Optional

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver

from .caching import finished_submission
from .models import BlogPost, Comment, Contest, ContestProblem, ContestSubmission, EFFECTIVE_MATH_ENGINES, Judge, \
    Language, License, MiscConfig, Organization, Problem, Profile, Submission, TeacherRequest, WebAuthnCredential
from .utils import person_name
from .utils.institution_search import forget_institutions
from .utils.languages import LEGACY_LANGUAGES
from .utils.statement_pdf import delete_file as delete_statement_pdf


def get_pdf_path(basename: str) -> Optional[str]:
    if not settings.DMOJ_PDF_PROBLEM_CACHE:
        return None

    return os.path.join(settings.DMOJ_PDF_PROBLEM_CACHE, basename)


def unlink_if_exists(file):
    try:
        os.unlink(file)
    except OSError as e:
        if e.errno != errno.ENOENT:
            raise


@receiver(pre_save, sender=User)
def user_name_case(sender, instance, **kwargs):
    """Every way a name is saved (profile, course, test, admin, import, social login) gets capital first letters."""
    instance.first_name = person_name.normalize(instance.first_name)
    instance.last_name = person_name.normalize(instance.last_name)


def forget_problem_authors(problem_ids):
    """The cached author line of a problem page (surname and name of each author)."""
    cache.delete_many([make_template_fragment_key('problem_author_names', (pid, lang))
                       for pid in problem_ids for lang, _ in settings.LANGUAGES])


@receiver(post_save, sender=User)
def user_name_changed(sender, instance, created=False, update_fields=None, **kwargs):
    """A new surname or name shows at once on the pages of the problems this user wrote."""
    if created or (update_fields is not None and not {'first_name', 'last_name'} & set(update_fields)):
        return
    forget_problem_authors(list(Problem.objects.filter(authors__user=instance).values_list('id', flat=True)))


@receiver(pre_save, sender=TeacherRequest)
def teacher_request_name_case(sender, instance, **kwargs):
    for field in ('last_name', 'first_name', 'middle_name'):
        setattr(instance, field, person_name.normalize(getattr(instance, field)))


@receiver(pre_save, sender=Problem)
def problem_remember_pdf(sender, instance, **kwargs):
    """The PDF statement the problem had before this save, so that a replaced or removed file is deleted."""
    instance._old_statement_pdf = ''
    if instance.pk:
        instance._old_statement_pdf = sender.objects.filter(pk=instance.pk).values_list(
            'statement_pdf', flat=True).first() or ''


@receiver(post_save, sender=Problem)
def problem_delete_old_pdf(sender, instance, **kwargs):
    old = getattr(instance, '_old_statement_pdf', '')
    if old and old != (instance.statement_pdf.name if instance.statement_pdf else ''):
        delete_statement_pdf(old)


@receiver(post_delete, sender=Problem)
def problem_delete_pdf(sender, instance, **kwargs):
    if instance.statement_pdf:
        delete_statement_pdf(instance.statement_pdf.name)


@receiver(post_save, sender=Problem)
def problem_update(sender, instance, **kwargs):
    if hasattr(instance, '_updating_stats_only'):
        return

    cache.delete_many([
        make_template_fragment_key('submission_problem', (instance.id,)),
        make_template_fragment_key('problem_feed', (instance.id,)),
        'problem_tls:%s' % instance.id, 'problem_mls:%s' % instance.id,
    ])
    cache.delete_many([make_template_fragment_key('problem_html', (instance.id, engine, lang))
                       for lang, _ in settings.LANGUAGES for engine in EFFECTIVE_MATH_ENGINES])
    forget_problem_authors([instance.id])
    cache.delete_many(['generated-meta-problem:%s:%d' % (lang, instance.id) for lang, _ in settings.LANGUAGES])

    for lang, _ in settings.LANGUAGES:
        cached_pdf_filename = get_pdf_path('%s.%s.pdf' % (instance.code, lang))
        if cached_pdf_filename is not None:
            unlink_if_exists(cached_pdf_filename)


@receiver(post_save, sender=Profile)
def profile_update(sender, instance, **kwargs):
    if hasattr(instance, '_updating_stats_only'):
        return

    cache.delete_many([make_template_fragment_key('user_about', (instance.id, engine))
                       for engine in EFFECTIVE_MATH_ENGINES] +
                      [make_template_fragment_key('org_member_count', (org_id,))
                       for org_id in instance.organizations.values_list('id', flat=True)])


@receiver(post_delete, sender=WebAuthnCredential)
def webauthn_delete(sender, instance, **kwargs):
    profile = instance.user
    if profile.webauthn_credentials.count() == 0:
        profile.is_webauthn_enabled = False
        profile.save(update_fields=['is_webauthn_enabled'])


@receiver(post_save, sender=Contest)
def contest_update(sender, instance, **kwargs):
    if hasattr(instance, '_updating_stats_only'):
        return

    cache.delete_many(['generated-meta-contest:%d' % instance.id] +
                      [make_template_fragment_key('contest_html', (instance.id, engine))
                       for engine in EFFECTIVE_MATH_ENGINES])


@receiver(post_delete, sender=ContestProblem)
def contest_problem_delete(sender, instance, **kwargs):
    # `contest_object` is the `Contest` object indirectly associated with the `Submission` object
    # `contest` is the `ContestSubmission` object associated with the `Submission` object
    Submission.objects.filter(contest_object=instance.contest, contest__isnull=True).update(contest_object=None)


@receiver(post_save, sender=ContestProblem)
def contest_problem_publication_pending(sender, instance, created=False, raw=False, **kwargs):
    if raw:
        return
    if created or not Problem.objects.filter(pk=instance.problem_id, is_public=True, is_listed=True,
                                             is_organization_private=False).exists():
        # A problem added/replaced after the contest ends must also reach the archive.
        Contest.objects.filter(pk=instance.contest_id, problems_published_at__isnull=False).update(
            problems_published_at=None)


@receiver(post_save, sender=License)
def license_update(sender, instance, **kwargs):
    cache.delete(make_template_fragment_key('license_html', (instance.id,)))


@receiver(post_save, sender=Language)
def language_update(sender, instance, created=False, raw=False, **kwargs):
    cache.delete_many([make_template_fragment_key('language_html', (instance.id,)),
                       'lang:cn_map'])
    # OshSU: a new language becomes available in every problem at once.
    if created and not raw and instance.key not in LEGACY_LANGUAGES:
        links = Problem.allowed_languages.through
        links.objects.bulk_create([links(problem_id=pid, language_id=instance.id)
                                   for pid in Problem.objects.values_list('id', flat=True)],
                                  ignore_conflicts=True)


@receiver(post_save, sender=Judge)
def judge_update(sender, instance, **kwargs):
    cache.delete(make_template_fragment_key('judge_html', (instance.id,)))


@receiver(post_save, sender=Comment)
def comment_update(sender, instance, **kwargs):
    cache.delete('comment_feed:%d' % instance.id)


@receiver(post_save, sender=BlogPost)
def post_update(sender, instance, **kwargs):
    cache.delete_many([
        make_template_fragment_key('post_summary', (instance.id,)),
        'blog_slug:%d' % instance.id,
        'blog_feed:%d' % instance.id,
    ])
    cache.delete_many([make_template_fragment_key('post_content', (instance.id, engine))
                       for engine in EFFECTIVE_MATH_ENGINES])


@receiver(post_delete, sender=Submission)
def submission_delete(sender, instance, **kwargs):
    finished_submission(instance)
    instance.user._updating_stats_only = True
    instance.user.calculate_points()
    instance.problem._updating_stats_only = True
    instance.problem.update_stats()


@receiver(post_save, sender=Submission)
def submission_update(sender, instance, update_fields, **kwargs):
    if update_fields and 'is_archived' in update_fields:
        finished_submission(instance)
        instance.user._updating_stats_only = True
        instance.user.calculate_points()
        instance.problem._updating_stats_only = True
        instance.problem.update_stats()


@receiver(post_delete, sender=ContestSubmission)
def contest_submission_delete(sender, instance, **kwargs):
    participation = instance.participation
    participation.recompute_results()
    Submission.objects.filter(id=instance.submission_id).update(contest_object=None)


@receiver(post_save, sender=Organization)
def organization_update(sender, instance, **kwargs):
    cache.delete_many([make_template_fragment_key('organization_html', (instance.id, engine))
                       for engine in EFFECTIVE_MATH_ENGINES])


post_save.connect(forget_institutions, sender=Organization, dispatch_uid='forget_institutions_save')
post_delete.connect(forget_institutions, sender=Organization, dispatch_uid='forget_institutions_delete')


@receiver(post_save, sender=MiscConfig)
def misc_config_update(sender, instance, **kwargs):
    cache.delete('misc_config')


@receiver(post_delete, sender=MiscConfig)
def misc_config_delete(sender, instance, **kwargs):
    cache.delete('misc_config')


@receiver(post_save, sender=ContestSubmission)
def contest_submission_update(sender, instance, **kwargs):
    Submission.objects.filter(id=instance.submission_id).update(contest_object_id=instance.participation.contest_id)


# ---------------------------------------------------------------- developer accounts (judge/utils/roles.py)

@receiver(pre_save, sender=User)
def keep_developers(sender, instance, raw=False, **kwargs):
    """A developer account keeps its name and rights; no other account can take a developer's name."""
    if raw:
        return
    from django.core.exceptions import PermissionDenied
    from judge.utils import roles
    old = None
    if instance.pk is not None:
        old = User.objects.filter(pk=instance.pk).values('username', 'is_active', 'is_staff', 'is_superuser').first()
    guard_site_request(instance, old)
    if old is None:
        return
    if roles.is_developer_name(old['username']):
        if instance.username != old['username'] or any(old[f] and not getattr(instance, f)
                                                         for f in ('is_active', 'is_staff', 'is_superuser')):
            raise PermissionDenied('a developer account cannot be changed this way')
    elif roles.is_developer_name(instance.username):
        raise PermissionDenied('this name belongs to a developer')


def guard_site_request(instance, old):
    """On the site (not in a server command) only a developer may take a service name or give admin rights."""
    from django.core.exceptions import PermissionDenied
    from judge.utils import roles
    from judge.utils.activity import current_request
    from judge.utils.reserved_names import is_reserved
    request = current_request()
    if request is None or roles.is_developer(getattr(request, 'user', None)):
        return
    renamed = old is None or old['username'] != instance.username
    if renamed and is_reserved(instance.username):
        raise PermissionDenied('this name is taken')
    for field in ('is_superuser', 'is_staff'):
        if getattr(instance, field) and not (old and old[field]):
            raise PermissionDenied('only a developer gives admin rights')


def refuse_developer_delete(sender, instance, **kwargs):
    from django.core.exceptions import PermissionDenied
    from judge.utils import roles
    user = instance if isinstance(instance, User) else getattr(instance, 'user', None)
    if user is not None and roles.is_developer_name(user.username):
        raise PermissionDenied('a developer account cannot be deleted')


pre_delete.connect(refuse_developer_delete, sender=User, dispatch_uid='refuse_developer_delete_user')
pre_delete.connect(refuse_developer_delete, sender=Profile, dispatch_uid='refuse_developer_delete_profile')


@receiver(post_delete, sender='judge.ExamAnswer')
def exam_answer_file_delete(sender, instance, **kwargs):
    """The file of a «Файл» answer goes away with the answer (a deleted attempt or form takes them along)."""
    if isinstance(instance.value, dict) and instance.value.get('file'):
        from .utils import form_files
        form_files.remove(instance.value)
