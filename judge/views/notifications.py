"""The notifications page, the header's poll for news and opening one notification."""
from datetime import datetime, timezone as dt_timezone

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from judge.models import Notification
from judge.utils import notifications as logic

PAGE_SIZE = 30
POLL_ITEMS = 5


@login_required
def notification_list(request):
    profile = request.profile
    logic.clean_old(profile)
    rows = Notification.objects.filter(recipient=profile).order_by('-created', '-id')
    page = Paginator(rows, PAGE_SIZE).get_page(request.GET.get('page'))
    items = [(row, logic.describe(row)) for row in page.object_list]
    response = render(request, 'notifications/list.html', {
        'title': _('Уведомления'), 'items': items, 'page_obj': page,
    })
    # What was shown is read now; it stays highlighted on this page.
    logic.mark_read(profile, [row.id for row, _info in items])
    return response


@login_required
def notification_open(request, pk):
    row = get_object_or_404(Notification, pk=pk, recipient=request.profile)
    logic.mark_read(request.profile, [row.id])
    url = row.url or '/notifications/'
    if not url.startswith('/') or not url_has_allowed_host_and_scheme(url, allowed_hosts=None):
        raise Http404()
    return HttpResponseRedirect(url)


@login_required
@require_POST
def notification_read_all(request):
    logic.mark_read(request.profile)
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
        return JsonResponse({'ok': True})
    return HttpResponseRedirect('/notifications/')


def _since(request):
    try:
        return datetime.fromtimestamp(float(request.GET.get('since', '')), tz=dt_timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


@never_cache
def notification_poll(request):
    """{'unread', 'messages', 'items': new unread notifications since `since`, 'now', 'interval'}."""
    if not request.user.is_authenticated:
        return JsonResponse({'unread': 0, 'messages': 0, 'items': [], 'interval': 0})
    profile = request.profile
    now = timezone.now()
    state = logic.state(profile)
    since = _since(request)
    items = []
    if since is not None and state['unread'] and state['changed'] > since.timestamp():
        rows = (Notification.objects.filter(recipient=profile, is_read=False, created__gt=since)
                .order_by('-created')[:POLL_ITEMS])
        items = [logic.as_json(row) for row in reversed(rows)]
    return JsonResponse({
        'unread': state['unread'],
        'messages': logic.unread_messages(profile),
        'items': items,
        'now': now.timestamp(),
        'interval': logic.poll_seconds(request.user),
    })
