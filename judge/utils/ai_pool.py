"""Which keys of language models serve a request, in the order they are tried.

- A key without an owner or of the site's owner (settings.OLYMP_SITE_OWNERS, samat1) is a key of the site.
- A user's own key serves only that user's requests, with no daily limit of the site.
- With `shared` (the owner ticked it) a user's key also serves the site when the site's keys are used up: the
  developers' generations and the checks of the courses and tests the developers lead. A key of a custom address
  never does: the work of other people's learners would go to its owner's server.

Generation (quizzes, courses, questions of tests): developers by the site's keys, then the shared ones; a user with
a key of their own by it; anybody else by the site's keys once a day (judge/utils/ai_quota.py).
Checks of course works: the site's owner (samat1) is in the course's team → the site's keys and the shared ones;
else the team's own keys; without them the works wait for the teacher. Checks of test answers: the same, except
that a teacher without a key keeps the daily allowance of judge/utils/exam_ai.py on the site's keys.
A developer may switch any key off for generation or for checks (for_generation, for_checks).
The counters start again at midnight in Bishkek.
"""
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from judge.utils import quiz_ai, roles, study

DEFAULT_SITE_OWNERS = ('samat1',)
GENERATION, CHECKS = 'for_generation', 'for_checks'


def site_owner_names():
    return [name for name in getattr(settings, 'OLYMP_SITE_OWNERS', DEFAULT_SITE_OWNERS)]


def site_keys_filter():
    return Q(owner=None) | Q(owner__user__username__in=site_owner_names())


def keys(purpose=None):
    from judge.models import AIKey
    today = study.today()
    AIKey.objects.filter(~Q(day=today) | Q(day=None)).update(day=today, used_today=0)
    now = timezone.now()
    found = AIKey.objects.filter(is_active=True).filter(Q(blocked_until=None) | Q(blocked_until__lte=now))
    return found.filter(**{purpose: True}) if purpose else found


def ready(key):
    """The key is stored encrypted, so the database can't tell an empty one: these are checked here."""
    if not key.key:
        return False
    if key.daily_limit is not None and key.used_today >= key.daily_limit:
        return False
    if key.provider in quiz_ai.NEEDS_MODEL and not key.model:
        return False
    return key.provider != 'custom' or bool(key.base_url)


def spec_of(key):
    return quiz_ai.Spec(key.provider, key.key, quiz_ai.models_of(key.provider, key.model), key.base_url, key.id)


def specs_of(queryset):
    return [spec_of(k) for k in queryset.order_by('priority', 'used_today', 'id') if ready(k)]


def site_specs(shared=False, purpose=None):
    """The site's keys of the table, the keys of the settings, and with `shared` the keys users lent."""
    found = specs_of(keys(purpose).filter(site_keys_filter())) + quiz_ai.file_specs()
    if shared:
        found += specs_of(keys(purpose).filter(shared=True).exclude(site_keys_filter()).exclude(provider='custom'))
    return found


def has_own_key(profile):
    from judge.models import AIKey
    return profile is not None and AIKey.objects.filter(owner=profile, is_active=True).exists()


def own_specs(profile, purpose=None):
    return specs_of(keys(purpose).filter(owner=profile)) if profile is not None else []


def unlimited(user, profile):
    """No daily limit of generation: a developer, or a user with a key of their own."""
    return roles.is_developer(user) or has_own_key(profile)


def for_generation(user, profile):
    if roles.is_developer(user):
        return site_specs(shared=True, purpose=GENERATION)
    if has_own_key(profile):
        return own_specs(profile, GENERATION)
    return site_specs(purpose=GENERATION)


def generation_specs(profile_id):
    """The same for a background job that knows only the profile."""
    from judge.models import Profile
    profile = Profile.objects.select_related('user').filter(id=profile_id).first()
    if profile is None:
        return []
    return for_generation(profile.user, profile)


def is_site_owner(profile):
    """Whose learners are checked by the site's keys without a limit (samat1, not every developer)."""
    return profile is not None and profile.user.is_active and \
        profile.user.username.lower() in {name.lower() for name in site_owner_names()}


def course_team(course):
    team = [course.author]
    team += [p for p in course.coauthors.select_related('user') if p.id != course.author_id]
    team += [p for p in course.teachers.select_related('user') if p.id not in {t.id for t in team}]
    return team


def for_course(course):
    team = course_team(course)
    if any(is_site_owner(p) for p in team):
        return site_specs(shared=True, purpose=CHECKS)
    found = []
    for profile in team:
        found += own_specs(profile, CHECKS)
    return found


def course_has_ai(course):
    """Whether works of the course can be checked by a model at all (the keys may still rest for a while)."""
    team = course_team(course)
    return any(is_site_owner(p) or has_own_key(p) for p in team)


def checks_unlimited(profile):
    """A teacher with no daily allowance of test checks."""
    return is_site_owner(profile) or has_own_key(profile)


def for_checks(profile):
    """Keys for checking the test answers of this author."""
    if is_site_owner(profile):
        return site_specs(shared=True, purpose=CHECKS)
    if has_own_key(profile):
        return own_specs(profile, CHECKS)
    return site_specs(purpose=CHECKS)
