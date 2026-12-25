from django.shortcuts import render
from django.utils.translation import gettext as _

from judge.utils import achievements, daily as logic, study


def daily_context(request):
    """Data of the daily problem card (also used by the home page); None when it should not be shown."""
    if study.in_contest(request) or (study.disabled_note('daily') and not study.is_study_admin(request.user)):
        return None
    entry = logic.get_daily()
    if entry is None:
        return None
    profile = request.profile if request.user.is_authenticated else None
    streak = None
    if profile is not None:
        logic.sync(profile)
        achievements.ensure_fresh(profile)
        streak = logic.streak(profile)
    return {'entry': entry, 'problem': entry.problem, 'streak': streak,
            'name': entry.problem.translated_name(request.LANGUAGE_CODE)}


def daily_page(request):
    blocked = study.check_open(request, 'daily', _('Задача дня'))
    if blocked:
        return blocked
    profile = request.profile if request.user.is_authenticated else None
    card = daily_context(request)
    today = study.today()
    history = []
    for date, problem, done in logic.history(profile):
        if date != today:
            history.append({'date': date, 'problem': problem, 'done': done})
    return render(request, 'study/daily.html', {
        'title': _('Задача дня'), 'daily': card, 'history': history,
    })
