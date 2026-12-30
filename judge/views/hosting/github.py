"""Connecting GitHub (the App's installation with OAuth) and the push webhook.

After the callback the user is sent to /projects/ with a message of the messages framework (success or error
text) and the query flag ?github=connected | error | off, which the projects page may use as well.
"""
import functools
import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from judge.utils.hosting import github as hub, service
from judge.utils.hosting.github import GithubError, NotInstalled

logger = logging.getLogger('judge.hosting.github')

MAX_WEBHOOK = 2 * 1024 * 1024


def _back(flag):
    return HttpResponseRedirect('%s?github=%s' % (reverse('hosting_index'), flag))


@login_required
def connect(request, *args, **kwargs):
    if not hub.configured():
        messages.error(request, _('Подключение GitHub ещё не настроено'))
        return _back('off')
    return HttpResponseRedirect(hub.connect_url(request))


@login_required
def callback(request, *args, **kwargs):
    if not hub.configured():
        messages.error(request, _('Подключение GitHub ещё не настроено'))
        return _back('off')
    # The App was already installed, so GitHub sent the installation without a code: ask the user to sign in.
    if not request.GET.get('code') and request.GET.get('installation_id') and request.GET.get('state'):
        try:
            hub.check_state(request)
        except GithubError as e:
            messages.error(request, str(e))
            return _back('error')
        return HttpResponseRedirect(hub.authorize_url(request.GET['state']))
    try:
        account = hub.finish(request)
    except NotInstalled:
        # Signed in, nothing installed yet: the installation page, which comes back here with the same state.
        if request.GET.get('installation_id'):
            messages.error(request, _('Приложение не установлено на ваш аккаунт GitHub'))
            return _back('error')
        return HttpResponseRedirect(hub.install_url(request.GET.get('state') or ''))
    except GithubError as e:
        messages.error(request, str(e))
        return _back('error')
    messages.success(request, _('GitHub подключён: %s') % account.login)
    return _back('connected')


@login_required
@require_POST
def disconnect(request, *args, **kwargs):
    hub.disconnect(request.user.profile)
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or \
            'application/json' in request.headers.get('accept', ''):
        return JsonResponse({'ok': True})
    messages.success(request, _('GitHub отключён'))
    return HttpResponseRedirect(reverse('hosting_index'))


def webhook_api(view):
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except Exception:
            logger.exception('GitHub webhook error')
            return JsonResponse({'error': 'server error'}, status=500)
    wrapper.short_circuit_middleware = True
    wrapper.csrf_exempt = True
    return wrapper


def _installation_event(action, installation):
    from judge.models import GithubAccount
    account = installation.get('account') or {}
    if action in ('deleted', 'suspend'):
        for row in GithubAccount.objects.filter(installation_id=installation.get('id')):
            hub.forget_account(row)
        GithubAccount.objects.filter(installation_id=installation.get('id')).update(installation_id=None)
    elif action in ('created', 'unsuspend') and account.get('type', 'User') == 'User' and installation.get('id'):
        for row in GithubAccount.objects.filter(github_id=account.get('id')):
            hub.forget_account(row)
        GithubAccount.objects.filter(github_id=account.get('id')).update(installation_id=installation['id'])


@webhook_api
def webhook(request, *args, **kwargs):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST only'}, status=405)
    try:
        size = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        size = -1
    if size < 0 or size > MAX_WEBHOOK:
        return JsonResponse({'error': 'too large'}, status=413)
    body = request.body
    if not hub.verify_webhook(body, request.META.get('HTTP_X_HUB_SIGNATURE_256') or ''):
        return JsonResponse({'error': 'bad signature'}, status=403)
    event = request.META.get('HTTP_X_GITHUB_EVENT') or ''
    try:
        data = json.loads(body or b'{}')
    except ValueError:
        return JsonResponse({'error': 'bad request'}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({'error': 'bad request'}, status=400)
    if event == 'ping':
        return JsonResponse({'ok': True})
    if event == 'push':
        ref = data.get('ref') or ''
        repo_id = (data.get('repository') or {}).get('id')
        after = data.get('after') or ''
        if not ref.startswith('refs/heads/') or data.get('deleted') or not isinstance(repo_id, int) or \
                not after.strip('0'):
            return JsonResponse({'builds': 0}, status=202)
        message = ((data.get('head_commit') or {}).get('message') or '').strip().split('\n')[0][:300]
        count = service.on_push(repo_id, ref[len('refs/heads/'):], after[:40], message)
        return JsonResponse({'builds': count}, status=202)
    if event == 'installation' and isinstance(data.get('installation'), dict):
        _installation_event(data.get('action'), data['installation'])
    elif event == 'installation_repositories' and isinstance(data.get('installation'), dict):
        from judge.models import GithubAccount
        for row in GithubAccount.objects.filter(installation_id=data['installation'].get('id')):
            hub.forget_account(row)
    return JsonResponse({'ok': True}, status=202)
