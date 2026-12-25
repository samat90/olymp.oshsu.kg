"""A user's own keys of language models, in the profile settings (no admin needed).

One key works for everything that needs a model: quizzes, courses and questions of tests with no daily limit, and
the checks of works and test answers of the user's own courses and tests. The key is stored encrypted and never
shown back. With the box ticked the site may also use it when its own keys are used up (judge/utils/ai_pool.py);
unticking or deleting takes it out at once.
"""
import threading

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import close_old_connections
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from judge.models import AIKey
from judge.utils import ai_quota, quiz_ai

MAX_KEYS = 5
CHECK_PROMPT = 'Ответь JSON-объектом {"ok": true} и ничем больше.'


def check_key(key_id):
    close_old_connections()
    try:
        key = AIKey.objects.filter(id=key_id).first()
        if key is None:
            return
        spec = quiz_ai.Spec(key.provider, key.key, quiz_ai.models_of(key.provider, key.model)[:1], key.base_url,
                            key.id)
        try:
            quiz_ai.ask(CHECK_PROMPT, 0, system='Ты отвечаешь только JSON.', parse=quiz_ai.parse_object,
                        specs=[spec])
            result = 'ok'
        except quiz_ai.AIError:
            result = 'error'
        cache.set('aikey:check:%d' % key_id, result, 3600)
    finally:
        close_old_connections()


def clean_new_key(post):
    provider = post.get('provider', '')
    value = ''.join(post.get('key', '').split())
    model = post.get('model', '').strip()[:120]
    base_url = post.get('base_url', '').strip()[:300] if provider == 'custom' else ''
    if provider not in dict(AIKey.PROVIDERS):
        return None, _('Выберите провайдера.')
    if not 8 <= len(value) <= 300:
        return None, _('Неверный ключ.')
    if provider in quiz_ai.NEEDS_MODEL and not model:
        return None, _('Укажите модель.')
    if provider == 'custom':
        try:
            quiz_ai.public_url(base_url)
        except quiz_ai.AIError:
            return None, _('Неверный адрес.')
    shared = post.get('shared') == 'on' and provider != 'custom'
    return {'provider': provider, 'key': value, 'model': model, 'base_url': base_url, 'shared': shared}, None


@sensitive_post_parameters('key')
@login_required
def keys_page(request):
    profile = request.profile
    own = AIKey.objects.filter(owner=profile).order_by('id')
    if request.method == 'POST':
        if own.count() >= MAX_KEYS:
            messages.error(request, _('Не больше %d ключей.') % MAX_KEYS)
            return redirect('user_ai_keys')
        fields, error = clean_new_key(request.POST)
        if error:
            messages.error(request, error)
            return redirect('user_ai_keys')
        key = AIKey.objects.create(owner=profile, daily_limit=None, priority=10, **fields)
        threading.Thread(target=check_key, args=(key.id,), daemon=True).start()
        messages.success(request, _('Ключ добавлен.'))
        return redirect('user_ai_keys')
    rows = list(own)
    for key in rows:
        key.check = cache.get('aikey:check:%d' % key.id)
    return render(request, 'user/ai-keys.html', {
        'title': _('Ключи ИИ'), 'keys': rows, 'providers': AIKey.PROVIDERS, 'needs_model': quiz_ai.NEEDS_MODEL,
        'defaults': {name: models[0] for name, models in quiz_ai.DEFAULT_MODELS.items()},
        'unlimited': ai_quota.unlimited(request.user, profile), 'used': ai_quota.used_today(profile),
        'limit': ai_quota.user_limit(), 'max_keys': MAX_KEYS,
    })


def own_key(request, key_id):
    return get_object_or_404(AIKey, id=key_id, owner=request.profile)


@login_required
@require_POST
def key_action(request, key_id):
    key = own_key(request, key_id)
    action = request.POST.get('action')
    if action == 'delete':
        key.delete()
        messages.success(request, _('Ключ удалён.'))
    elif action == 'share':
        key.shared = request.POST.get('shared') == 'on' and key.provider != 'custom'
        key.save(update_fields=['shared'])
    elif action == 'toggle':
        key.is_active = not key.is_active
        key.save(update_fields=['is_active'])
    elif action == 'check':
        AIKey.objects.filter(id=key.id).update(blocked_until=None)
        cache.delete('aikey:check:%d' % key.id)
        threading.Thread(target=check_key, args=(key.id,), daemon=True).start()
        messages.info(request, _('Ключ проверяется. Обновите страницу через минуту.'))
    return redirect('user_ai_keys')
