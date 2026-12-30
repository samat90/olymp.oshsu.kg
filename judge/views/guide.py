"""«Руководство пользователя»: инструкции со снимками экрана на русском, кыргызском и английском. Тексты
запечатаны (content/pages/guide.sealed) и открыты сервером в OLYMP_CONTENT_PRIVATE/pages/guide/guide_<язык>.html."""
import os

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.template import engines
from django.utils.translation import get_language

TITLES = {'ru': 'Руководство пользователя', 'ky': 'Колдонуучунун колдонмосу', 'en': 'User guide'}


def guide_language():
    """Русский и кыргызский тексты свои, остальные языки получают английский."""
    code = (get_language() or 'en').split('-')[0]
    return code if code in ('ru', 'ky') else 'en'


def guide_source(lang):
    path = os.path.join(getattr(settings, 'OLYMP_CONTENT_PRIVATE', '') or '', 'pages', 'guide',
                        'guide_%s.html' % lang)
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return None


def jinja():
    return next(engine for engine in engines.all() if hasattr(engine, 'env'))


def guide(request):
    lang = guide_language()
    context = {'title': TITLES[lang], 'lang': lang}
    source = guide_source(lang)
    if source is None:
        return render(request, 'guide/empty.html', context)
    return HttpResponse(jinja().from_string(source).render(context, request))
