"""Push notifications and sounds (judge.utils.webpush, resources/push.js, resources/sw.js).

/sw.js is the service worker: served from the root so that it serves the whole site.
"""
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from judge.models import PushSubscription
from judge.utils.webpush import MAX_PER_PROFILE, unb64u

SW_PATH = Path(settings.BASE_DIR) / 'resources' / 'sw.js'


def service_worker(request):
    response = HttpResponse(SW_PATH.read_bytes(), content_type='application/javascript; charset=utf-8')
    response['Cache-Control'] = 'no-cache'
    response['Service-Worker-Allowed'] = '/'
    return response


def _valid_keys(p256dh, auth):
    try:
        return len(unb64u(p256dh)) == 65 and len(unb64u(auth)) == 16
    except (ValueError, TypeError):
        return False


@login_required
@require_POST
@never_cache
def subscribe(request):
    endpoint = request.POST.get('endpoint', '').strip()
    p256dh = request.POST.get('p256dh', '').strip()
    auth = request.POST.get('auth', '').strip()
    if not endpoint.startswith('https://') or len(endpoint) > 1000 or not _valid_keys(p256dh, auth):
        return HttpResponseBadRequest('bad subscription')
    profile = request.profile
    language = (getattr(request, 'LANGUAGE_CODE', '') or settings.LANGUAGE_CODE)[:8]
    PushSubscription.objects.update_or_create(endpoint=endpoint, defaults={
        'profile': profile, 'p256dh': p256dh, 'auth': auth, 'language': language,
        'user_agent': request.META.get('HTTP_USER_AGENT', '')[:255]})
    extra = list(PushSubscription.objects.filter(profile=profile).order_by('-id')
                 .values_list('id', flat=True)[MAX_PER_PROFILE:])
    if extra:
        PushSubscription.objects.filter(id__in=extra).delete()
    return JsonResponse({'ok': True})


@login_required
@require_POST
@never_cache
def unsubscribe(request):
    endpoint = request.POST.get('endpoint', '').strip()
    PushSubscription.objects.filter(profile=request.profile, endpoint=endpoint).delete()
    return JsonResponse({'ok': True})


@login_required
@require_POST
@never_cache
def sounds(request):
    profile = request.profile
    profile.notify_sounds = request.POST.get('on') == '1'
    profile.save(update_fields=['notify_sounds'])
    return JsonResponse({'ok': True, 'sounds': profile.notify_sounds})
