"""The daily allowance of AI generation: quizzes, course drafts and questions of tests together.

Stored in the database: the cache is emptied at every deploy and would give everybody a new allowance.
The developers and users with a key of their own have no limit (judge/utils/ai_pool.py). The day is Bishkek's.
"""
from django.db.models import F

from judge.models import AIUsage
from judge.utils import ai_pool, quiz_ai, study

USER_LIMIT = 1   # generations a day for one user (misc config ai_user_limit)


def number(name, misc_key, default):
    try:
        return int(quiz_ai.config(name, misc_key, str(default)))
    except ValueError:
        return default


def unlimited(user, profile=None):
    return ai_pool.unlimited(user, profile if profile is not None else getattr(user, 'profile', None))


def user_limit():
    return number('QUIZ_AI_USER_LIMIT', 'ai_user_limit', USER_LIMIT)


def used_today(profile):
    return AIUsage.objects.filter(profile=profile, day=study.today()).values_list('count', flat=True).first() or 0


def take(user, profile):
    """Counts one generation; False when today's allowance is already used."""
    if unlimited(user, profile):
        return True
    limit = user_limit()
    row, _created = AIUsage.objects.get_or_create(profile=profile, day=study.today())
    # The condition is checked by the database, so two quick presses cannot both pass.
    return bool(AIUsage.objects.filter(id=row.id, count__lt=limit).update(count=F('count') + 1))


def give_back(profile_id):
    """A generation that produced nothing does not use up the day."""
    AIUsage.objects.filter(profile_id=profile_id, day=study.today(), count__gt=0).update(count=F('count') - 1)
