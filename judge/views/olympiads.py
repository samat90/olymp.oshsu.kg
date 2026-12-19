from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext as _

from judge.models import Contest, ContestParticipation
from judge.utils import olympiads


def schedule(user, now, count=6):
    """The next monthly olympiads: the date always, the contest once it is visible to this user."""
    keys = [olympiads.monthly_key(year, month) for year, month in olympiads.monthly_dates(now, count)]
    visible = {contest.key: contest for contest in
               Contest.get_visible_contests(user).filter(key__in=keys, is_visible=True)}
    result = []
    for year, month in olympiads.monthly_dates(now, count):
        start = olympiads.monthly_start(year, month)
        result.append({'start': start, 'end': start + olympiads.MONTHLY_LENGTH,
                       'label': olympiads.page_date_label(start), 'name': olympiads.monthly_name(year, month),
                       'contest': visible.get(olympiads.monthly_key(year, month)),
                       'running': start <= now})
    return result


def next_monthly(user, now):
    """The nearest monthly olympiad for the home page."""
    return schedule(user, now, 1)[0]


def olympiads_page(request):
    now = timezone.now()
    visible = Contest.get_visible_contests(request.user).filter(is_visible=True)
    upcoming = schedule(request.user, now)

    trainings = sorted(visible.filter(tags__name=olympiads.TRAINING_TAG, start_time__lte=now, end_time__gt=now)
                       .annotate(problem_count=Count('contest_problems', distinct=True)),
                       key=lambda contest: olympiads.training_order(contest.key))
    # Every finished olympiad, not only the monthly ones (StudExpo, Неделя науки); trainings never end.
    past = list(visible.filter(end_time__lte=now).exclude(tags__name=olympiads.TRAINING_TAG)
                .order_by('-start_time')[:12])
    winners = {}
    for participation in (ContestParticipation.objects
                          .filter(contest__in=past, virtual=ContestParticipation.LIVE, is_disqualified=False)
                          .order_by('contest_id', '-score', 'cumtime').select_related('user__user')):
        top = winners.setdefault(participation.contest_id, [])
        if len(top) < 3:
            top.append(participation)

    mine = {}
    if request.user.is_authenticated and trainings:
        for participation in ContestParticipation.objects.filter(
                user=request.profile, contest__in=trainings, virtual=ContestParticipation.LIVE):
            mine[participation.contest_id] = participation

    return render(request, 'olympiads.html', {
        'title': _('Соревнования'),
        'upcoming': upcoming,
        'trainings': [{'contest': contest, 'minutes': int(contest.time_limit.total_seconds() // 60)
                       if contest.time_limit else None, 'mine': mine.get(contest.id)} for contest in trainings],
        'past': [{'contest': contest, 'label': olympiads.page_date_label(contest.start_time),
                  'winners': winners.get(contest.id, [])} for contest in past],
        'now': now,
    })
