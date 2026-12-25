import json
import os

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.translation import gettext as _, gettext_lazy

# One JSON object per line, written by scripts/server/autodeploy.sh after every deploy, rollback or skip.
DEFAULT_FILE = os.path.join(settings.BASE_DIR, '.deploy-history.jsonl')
# The last CI answer while a commit waits, also written by autodeploy.sh (one JSON object).
DEFAULT_CI_FILE = os.path.join(settings.BASE_DIR, '.deploy-ci.json')
LIMIT = 20
CI_WORDS = {
    'green': gettext_lazy('Проверки пройдены'),
    'red': gettext_lazy('Проверки не пройдены, коммит не выкладывается'),
    'pending': gettext_lazy('Проверки идут'),
    'unknown': gettext_lazy('Проверки не дали ответа (ещё не запускались или отменены)'),
    'unreachable': gettext_lazy(
        'GitHub недоступен (сеть или лимит запросов); подписанный коммит выйдет через 15 минут'),
}
RESULTS = {
    'ok': gettext_lazy('выложено'), 'rolled_back': gettext_lazy('откат'), 'refused': gettext_lazy('отклонено'),
    'skipped_ci_red': gettext_lazy('пропущено: проверки не пройдены'),
}


def read_history(limit=LIMIT):
    path = getattr(settings, 'DMOJ_DEPLOY_HISTORY_FILE', DEFAULT_FILE)
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.readlines()[-limit:]
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    rows.reverse()
    return rows


def read_ci():
    try:
        with open(getattr(settings, 'DMOJ_DEPLOY_CI_FILE', DEFAULT_CI_FILE), encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def ci_lines(ci):
    if not ci:
        return '', ''
    line = _('%(time)s, коммит %(commit)s: %(state)s') % {
        'time': ci.get('time', ''), 'commit': ci.get('commit', ''), 'state': CI_WORDS.get(ci.get('ci'), ci.get('ci')),
    }
    limit = _('Запросов к GitHub в этот час осталось: %(left)s (%(token)s)') % {
        'left': '?' if ci.get('rate_remaining') is None else ci['rate_remaining'],
        'token': (_('с токеном только для чтения') if ci.get('token')
                  else _('без токена: 60 в час на всю сеть университета')),
    }
    return line, limit


@staff_member_required
def deploy_status(request):
    rows = read_history()
    ci = read_ci()
    if request.GET.get('format') == 'json':
        return JsonResponse({'deploys': rows, 'ci': ci}, json_dumps_params={'ensure_ascii': False})
    head = ['time', 'commit', 'result', 'seconds', 'subject', 'error']
    titles = [_('Время'), _('Коммит'), _('Результат'), _('Секунд'), _('Описание'), _('Ошибка')]

    def cell(row, key):
        value = row.get(key, '')
        return RESULTS.get(value, value) if key == 'result' else value
    ci_line, ci_limit = ci_lines(ci)
    return render(request, 'admin/deploy_status.html', {
        **admin.site.each_context(request),
        'title': _('Выкладки'),
        'ci_title': _('Последняя проверка'),
        'ci_line': ci_line,
        'ci_limit': ci_limit,
        'history_title': _('Последние выкладки: %d') % LIMIT,
        'titles': titles,
        'rows': [[cell(row, k) for k in head] for row in rows],
        'empty': _('Записей пока нет'),
    })
