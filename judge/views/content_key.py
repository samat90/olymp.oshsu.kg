"""The web server's public key for sealed content (judge/utils/sealed_content.py)."""
from django.http import Http404, HttpResponse
from django.views.decorators.cache import cache_control

from judge.models import MiscConfig

CONFIG_KEY = 'content_public_key'


@cache_control(public=True, max_age=300)
def content_key(request):
    value = MiscConfig.objects.filter(key=CONFIG_KEY).values_list('value', flat=True).first()
    if not value:
        raise Http404()
    return HttpResponse(value.strip() + '\n', content_type='text/plain; charset=utf-8')
