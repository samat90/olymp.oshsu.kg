"""Co-organizers of an olympiad: an administrator, or an author of the olympiad, adds teachers to its jury.

A co-organizer is a curator of the contest. A teacher who is a curator can watch the olympiad as its jury
(violations, questions, the participants, extending the time) without any rights in the admin site.
Creating olympiads stays with the administrators.
"""
from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django.views.generic import DetailView

from judge.models import Contest, Notification, Profile
from judge.utils.notifications import notify
from judge.utils.views import TitleMixin
from judge.views.contests import ContestMixin


def can_manage(user, contest):
    """Who may add and remove co-organizers: administrators and the olympiad's own authors."""
    if not user.is_authenticated:
        return False
    if user.has_perm('judge.edit_all_contest'):
        return True
    return contest.is_editable_by(user) and contest.authors.filter(id=user.profile.id).exists()


def teachers_to_add(contest):
    taken = set(contest.authors.values_list('id', flat=True)) | set(contest.curators.values_list('id', flat=True))
    return (Profile.objects.filter(is_teacher=True, user__is_active=True).exclude(id__in=taken)
            .select_related('user').order_by('user__last_name', 'user__first_name', 'user__username'))


class ContestOrganizers(ContestMixin, TitleMixin, DetailView):
    template_name = 'contest/organizers.html'

    def get_object(self, queryset=None):
        contest = super().get_object(queryset)
        if not contest.is_editable_by(self.request.user):
            raise Http404()
        return contest

    def get_title(self):
        return _('Organizers of %s') % self.object.name

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        contest = self.object
        context['authors'] = contest.authors.select_related('user').order_by('user__username')
        context['co_organizers'] = contest.curators.select_related('user').order_by('user__username')
        context['can_manage'] = can_manage(self.request.user, contest)
        if context['can_manage']:
            context['candidates'] = teachers_to_add(contest)
        return context


def _back(contest):
    return HttpResponseRedirect(reverse('contest_organizers', args=[contest.key]))


@require_POST
def organizer_add(request, contest):
    contest = get_object_or_404(Contest, key=contest)
    if not can_manage(request.user, contest):
        raise Http404()
    profile = (Profile.objects.filter(user__username=request.POST.get('username', '').strip(), is_teacher=True,
                                      user__is_active=True).select_related('user').first())
    if profile is None:
        messages.error(request, _('Only a teacher can be added as an organizer.'))
    elif profile.id in set(contest.authors.values_list('id', flat=True)) or \
            contest.curators.filter(id=profile.id).exists():
        messages.info(request, _('%(user)s is already an organizer.') % {'user': profile.username})
    else:
        contest.curators.add(profile)
        notify([profile], Notification.CO_ORGANIZER,
               data={'contest': contest.name, 'by': request.user.username},
               url=reverse('contest_view', args=[contest.key]))
        messages.success(request, _('%(user)s is now an organizer of this olympiad.') % {'user': profile.username})
    return _back(contest)


@require_POST
def organizer_remove(request, contest):
    contest = get_object_or_404(Contest, key=contest)
    if not can_manage(request.user, contest):
        raise Http404()
    profile = contest.curators.filter(id=request.POST.get('profile') or 0).select_related('user').first()
    if profile is not None:
        contest.curators.remove(profile)
        messages.success(request, _('%(user)s is no longer an organizer.') % {'user': profile.username})
    return _back(contest)
