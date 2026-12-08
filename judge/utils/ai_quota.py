"""The daily allowance of AI generation (quizzes and course drafts together).

Stored in the database: the cache is emptied at every deploy and would give everybody a new allowance.
Only the usernames in `ai_unlimited_users` (misc config, default samat1) have no limit.
"""
from django.db.models import F
from django.utils import timezone

from judge.models import AIUsage
from judge.utils import quiz_ai

USER_LIMIT = 1   # generations a day for one user (misc config ai_user_limit)


def number(name, misc_key, default):
    try:
        return int(quiz_ai.config(name, misc_key, str(default)))
    except ValueError:
        return default


def unlimited(user):
    names = quiz_ai.config('QUIZ_AI_UNLIMITED_USERS', 'ai_unlimited_users', 'samat1')
    return user.username.lower() in {name.strip().lower() for name in names.split(',') if name.strip()}


def user_limit():
    return number('QUIZ_AI_USER_LIMIT', 'ai_user_limit', USER_LIMIT)


def take(user, profile):
    """Counts one generation; False when today's allowance is already used."""
    if unlimited(user):
        return True
    limit = user_limit()
    row, _created = AIUsage.objects.get_or_create(profile=profile, day=timezone.localdate())
    # The condition is checked by the database, so two quick presses cannot both pass.
    return bool(AIUsage.objects.filter(id=row.id, count__lt=limit).update(count=F('count') + 1))


def give_back(profile_id):
    """A generation that produced nothing does not use up the day."""
    AIUsage.objects.filter(profile_id=profile_id, day=timezone.localdate(), count__gt=0).update(count=F('count') - 1)
