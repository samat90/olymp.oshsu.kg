from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.utils import achievements as logic, study


def hidden(request):
    return study.in_contest(request) or (study.disabled_note('achievements') and
                                         not study.is_study_admin(request.user))


def popups(request):
    """Achievements to announce on this page (used by base.html)."""
    if request is None or not getattr(request, 'user', None) or not request.user.is_authenticated or \
            not hasattr(request, 'profile') or hidden(request):
        return []
    return logic.unseen(request.profile)


@login_required
def achievements_page(request):
    blocked = study.check_open(request, 'achievements', _('Достижения'))
    if blocked:
        return blocked
    logic.evaluate(request.profile)
    data = logic.summary(request.profile, admin=study.is_study_admin(request.user))
    return render(request, 'study/achievements.html', dict(data, title=_('Достижения')))


@login_required
@require_POST
def seen(request):
    logic.mark_seen(request.profile)
    return HttpResponse(status=204)
