"""Soft tab-leave and paste notes during a contest.

Nothing here punishes anyone: events are only shown to the organizers, who decide by hand.
A training olympiad records nothing: the page only reminds the participant of the rules.
"""
import json

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.urls import reverse
from django.views.generic import DetailView
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.models import ContestCheatEvent, ContestParticipation, Notification
from judge.utils.notifications import admins_with, notify
from judge.utils.views import TitleMixin
from judge.views.contests import ContestMixin

# A tab switch usually fires both "blur" and "hidden"; events this close count once.
MERGE_SECONDS = 4
MAX_EVENTS = 1000  # per participation


def anticheat_state(request):
    """Settings for the page script, or None when tracking does not apply."""
    participation = getattr(request, 'participation', None)
    if participation is None or not participation.live or participation.ended:
        return None
    contest = participation.contest
    training = contest.is_training
    if not (training or contest.anticheat_enabled) or participation.is_disqualified:
        return None
    if contest.is_editable_by(request.user) or contest.testers.filter(id=request.profile.id).exists():
        return None
    now = timezone.now()
    if participation.start > now:
        return None
    if training:
        # A training only reminds: the page shows the note, nothing is sent or recorded.
        return {'contest': contest.key, 'warnings': 0, 'max': contest.anticheat_max_warnings, 'remind': True}
    warnings = participation.cheat_events.filter(counted=True).count()
    return {
        'contest': contest.key,
        'warnings': warnings,
        'max': contest.anticheat_max_warnings,
        'remind': False,
    }


def jury_of(contest):
    """Profile ids of the people who watch a contest: its authors and curators and the system administrators."""
    ids = set(contest.authors.values_list('id', flat=True))
    ids.update(contest.curators.values_list('id', flat=True))
    ids.update(admins_with('judge.edit_all_contest').values_list('id', flat=True))
    return ids


def tell_jury(participation, kind, detail):
    """A notification under the bell of the jury; repeats of the same thing within minutes are counted, not added."""
    contest = participation.contest
    what = 'paste' if kind == ContestCheatEvent.PASTE else 'leave'
    recipients = jury_of(contest) - {participation.user_id}
    notify(recipients, Notification.VIOLATION,
           data={'user': participation.user.username, 'contest': contest.name, 'what': what, 'detail': detail},
           url=reverse('contest_violations', args=[contest.key]),
           group='violation:%d:%s' % (participation.id, what))


@login_required
@require_POST
def report(request, contest):
    participation = getattr(request, 'participation', None)
    if participation is None or participation.contest.key != contest:
        return JsonResponse({'ok': False, 'tracking': False})
    state = anticheat_state(request)
    if state is None or state['remind']:
        return JsonResponse({'ok': True, 'tracking': False, 'disqualified': participation.is_disqualified})

    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        data = {}
    kind = data.get('kind')
    if kind not in dict(ContestCheatEvent.KINDS):
        return JsonResponse({'ok': False, 'error': 'bad kind'}, status=400)
    detail = str(data.get('detail', ''))[:200]

    with transaction.atomic():
        # Lock the participation row so two quick events cannot both be the "last" warning.
        participation = ContestParticipation.objects.select_for_update().get(id=participation.id)
        last = participation.cheat_events.filter(counted=True).order_by('-time').first()
        now = timezone.now()
        # A paste is only a note (people copy their own code from another tab); it is never a warning.
        counted = kind != ContestCheatEvent.PASTE and not (
            last and (now - last.time).total_seconds() < MERGE_SECONDS)
        # A script posting in a loop must not fill the table; long before this the limit has been reached.
        recorded = participation.cheat_events.count() < MAX_EVENTS
        if recorded:
            ContestCheatEvent.objects.create(participation=participation, kind=kind, counted=counted,
                                             detail=detail, ip=request.META.get('REMOTE_ADDR'))
        warnings = participation.cheat_events.filter(counted=True).count()
        limit = participation.contest.anticheat_max_warnings
    if recorded:
        tell_jury(participation, kind, detail)
    return JsonResponse({
        'ok': True,
        'tracking': True,
        'recorded': recorded,
        'counted': counted,
        'warnings': warnings,
        'max': limit,
        'disqualified': participation.is_disqualified,
    })


class ContestViolations(ContestMixin, TitleMixin, DetailView):
    template_name = 'contest/violations.html'

    def get_object(self, queryset=None):
        contest = super().get_object(queryset)
        if not contest.is_editable_by(self.request.user):
            raise Http404()
        return contest

    def get_title(self):
        return _('Violations in %s') % self.object.name

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        contest = self.object
        participations = (contest.users.filter(virtual=ContestParticipation.LIVE)
                          .select_related('user__user')
                          .annotate(warnings=Count('cheat_events', filter=Q(cheat_events__counted=True)),
                                    events=Count('cheat_events'))
                          .filter(events__gt=0)
                          .order_by('-is_disqualified', '-warnings', 'user__user__username'))
        by_participation = {}
        for event in ContestCheatEvent.objects.filter(participation__contest=contest).order_by('time'):
            by_participation.setdefault(event.participation_id, []).append(event)
        context['rows'] = [(p, by_participation.get(p.id, [])) for p in participations]
        return context
