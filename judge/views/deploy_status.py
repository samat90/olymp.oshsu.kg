import json
import os

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse, JsonResponse
from django.utils.html import escape

# One JSON object per line, written by scripts/server/autodeploy.sh after every deploy, rollback or skip.
DEFAULT_FILE = os.path.join(settings.BASE_DIR, '.deploy-history.jsonl')
# The last CI answer while a commit waits, also written by autodeploy.sh (one JSON object).
DEFAULT_CI_FILE = os.path.join(settings.BASE_DIR, '.deploy-ci.json')
LIMIT = 20
CI_WORDS = {
    'green': 'CI passed', 'red': 'CI failed: the commit is not deployed', 'pending': 'CI is running',
    'unknown': 'CI gave no verdict (no run yet or cancelled)',
    'unreachable': 'GitHub API cannot be asked (network or rate limit); a signed commit goes out after 15 minutes',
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


def ci_html(ci):
    if not ci:
        return ''
    line = '%s, commit %s: %s' % (ci.get('time', ''), ci.get('commit', ''), CI_WORDS.get(ci.get('ci'), ci.get('ci')))
    limit = 'GitHub requests left this hour: %s (%s)' % (
        '?' if ci.get('rate_remaining') is None else ci['rate_remaining'],
        'with the read-only token' if ci.get('token') else 'no token: 60 an hour shared by the university network')
    return '<h2>Last CI check</h2><p>%s<br>%s</p>' % (escape(line), escape(limit))


@staff_member_required
def deploy_status(request):
    rows = read_history()
    ci = read_ci()
    if request.GET.get('format') == 'json':
        return JsonResponse({'deploys': rows, 'ci': ci}, json_dumps_params={'ensure_ascii': False})
    head = ['time', 'commit', 'result', 'seconds', 'subject', 'error']
    body = ''.join(
        '<tr>%s</tr>' % ''.join('<td>%s</td>' % escape(row.get(k, '')) for k in head) for row in rows
    )
    html = (
        '<!doctype html><meta charset="utf-8"><title>Deploys</title>'
        '<style>body{font:14px sans-serif;margin:2em}td,th{border:1px solid #bbb;padding:4px 8px;text-align:left}'
        'table{border-collapse:collapse}</style>'
        '%s<h1>Last %d deploys</h1><table><tr>%s</tr>%s</table>'
        '<p>JSON: <a href="?format=json">?format=json</a></p>'
        % (ci_html(ci), LIMIT, ''.join('<th>%s</th>' % h for h in head),
           body or '<tr><td colspan="6">no records yet</td></tr>')
    )
    return HttpResponse(html)
