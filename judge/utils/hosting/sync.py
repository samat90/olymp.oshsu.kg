"""The site's side of judge.utils.hosting.protocol: pairing, signed sync requests, events into the database.

For the administrator's page: approve(agent) allows a waiting agent (its key goes to the secrets file, every other
agent is switched off), revoke(agent) switches one off. An active agent that asks again with another key keeps
working with the old one: its row then has `pending_key` (and `fingerprint` of that new key) until approved.

The running log of a project lives in the cache only: watch(project) asks the agent for it for WATCH_SECONDS,
append_log() keeps what comes, read_log() gives it to the page.
"""
import hashlib
import json
import logging
import re
from datetime import timedelta

from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_noop

from judge.utils.hosting import config, protocol

logger = logging.getLogger('judge.hosting.sync')

AGENT_ID = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
KEY = re.compile(r'^[0-9a-f]{64}$')
MAX_PENDING_AGENTS = 20
PAIR_PER_MINUTE = 30
MAX_INFO = 4000
COMMANDS_PER_SYNC = 50
GITHUB_PER_SYNC = 5          # deploys whose repository is checked on GitHub in one sync
WATCH_KEY = 'hosting:watch'
WATCH_SECONDS = 30
LOG_KEY = 'hosting:runlog:%d'
LOG_LIMIT = 200 * 1024
LOG_SECONDS = 3600
CONFIG_VERSION_KEY = 'hosting:config:version'
CONFIG_SENT_KEY = 'hosting:config:sent:%s'
CONFIG_AGAIN_SECONDS = 600   # CONFIG goes again now and then, in case an answer was lost
FAST, NORMAL, OLYMPIAD = 1, 3, 15
WITH_TOKEN = ('deploy', 'rollback', 'unarchive')
ABUSE = {'mining': gettext_noop('Постоянная нагрузка на процессор без посетителей (майнинг)'),
         'disk': gettext_noop('Превышена квота диска')}


# ---------------------------------------------------------------- pairing and approval

def _pair_allowed(address):
    key = 'hosting:pair:%s' % (address or '-')
    count = cache.get(key, 0)
    if count >= PAIR_PER_MINUTE:
        return False
    cache.set(key, count + 1, 60)
    return True


def _info(value):
    if not isinstance(value, dict):
        return {}
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= MAX_INFO else {'too_long': True}


def pair(body, address):
    """Handles a pairing request; returns the answer dict ({"status": ...} or {"error": ...})."""
    from judge.models import HostingAgent
    if not isinstance(body, dict):
        return {'error': 'bad request'}
    agent_id, key = str(body.get('agent') or ''), str(body.get('key') or '').lower()
    if not AGENT_ID.match(agent_id) or not KEY.match(key):
        return {'error': 'bad request'}
    if not _pair_allowed(address):
        return {'error': 'too many requests'}
    version = str(body.get('version') or '')[:40]
    info, address, now = _info(body.get('info')), (address or '')[:45], timezone.now()
    with transaction.atomic():
        agent = HostingAgent.objects.select_for_update().filter(agent_id=agent_id).first()
        if agent is None:
            HostingAgent.objects.create(agent_id=agent_id, pending_key=key, fingerprint=protocol.fingerprint(key),
                                        version=version, info=info, address=address, last_seen=now)
            stale = HostingAgent.objects.filter(status=HostingAgent.PENDING).values_list('id', flat=True)[
                MAX_PENDING_AGENTS:]
            HostingAgent.objects.filter(id__in=list(stale)).delete()
            return {'status': HostingAgent.PENDING}
        agent.version, agent.info, agent.address, agent.last_seen = version, info, address, now
        if agent.status == HostingAgent.ACTIVE and key == config.secret(config.AGENT_KEY):
            agent.pending_key = ''
            agent.fingerprint = protocol.fingerprint(key)
            agent.save(update_fields=['version', 'info', 'address', 'last_seen', 'pending_key', 'fingerprint'])
            return {'status': HostingAgent.ACTIVE}
        # A new key (or a waiting or switched-off agent) is only a request: the key in use is never replaced here.
        agent.pending_key = key
        agent.fingerprint = protocol.fingerprint(key)
        agent.save(update_fields=['version', 'info', 'address', 'last_seen', 'pending_key', 'fingerprint'])
        return {'status': HostingAgent.REVOKED if agent.status == HostingAgent.REVOKED else HostingAgent.PENDING}


def approve(agent, fingerprint=None):
    """Allows an agent that asked to be connected: its key goes to the secrets file, the others are switched off.
    `fingerprint`, when given, must be the one the administrator saw (the request may have changed since)."""
    from judge.models import HostingAgent
    from judge.utils.hosting.rules import HostingError
    with transaction.atomic():
        agent = HostingAgent.objects.select_for_update().get(pk=agent.pk)
        if not agent.pending_key:
            raise HostingError(_('Агент не просил подключения'))
        if fingerprint and fingerprint != agent.fingerprint:
            raise HostingError(_('Отпечаток изменился, проверьте ещё раз'))
        config.set_secrets({config.AGENT_KEY: agent.pending_key})
        agent.fingerprint = protocol.fingerprint(agent.pending_key)
        agent.pending_key = ''
        agent.status = HostingAgent.ACTIVE
        agent.approved = timezone.now()
        agent.last_time = 0
        agent.save()
        HostingAgent.objects.filter(status=HostingAgent.ACTIVE).exclude(pk=agent.pk).update(
            status=HostingAgent.REVOKED, pending_key='')
    cache.delete(CONFIG_SENT_KEY % agent.agent_id)
    return agent


def revoke(agent):
    """Switches an agent off; the key of an active one is removed from the secrets file."""
    from judge.models import HostingAgent
    with transaction.atomic():
        agent = HostingAgent.objects.select_for_update().get(pk=agent.pk)
        if agent.status == HostingAgent.ACTIVE:
            config.set_secrets({config.AGENT_KEY: ''})
        agent.status = HostingAgent.REVOKED
        agent.pending_key = ''
        agent.save(update_fields=['status', 'pending_key'])
    return agent


# ---------------------------------------------------------------- signatures

def authenticate(request):
    """The active HostingAgent of a correctly signed, fresh request (updates last_time), or None."""
    from judge.models import HostingAgent
    agent_id = request.META.get('HTTP_X_AGENT') or ''
    stamp = request.META.get('HTTP_X_TIME') or ''
    signature = request.META.get('HTTP_X_SIGN') or ''
    key = config.secret(config.AGENT_KEY)
    if not agent_id or not key or not protocol.verify(key, stamp, request.path, request.body, signature):
        return None
    with transaction.atomic():
        agent = HostingAgent.objects.select_for_update().filter(agent_id=agent_id,
                                                                status=HostingAgent.ACTIVE).first()
        if agent is None or not protocol.fresh(stamp, agent.last_time):
            return None
        agent.last_time = int(stamp)
        agent.last_seen = timezone.now()
        agent.address = (request.META.get('REMOTE_ADDR') or '')[:45]
        agent.save(update_fields=['last_time', 'last_seen', 'address'])
    return agent


def signed_response(agent, path, data):
    """JSON answer with X-Time and X-Sign for the agent."""
    raw = json.dumps(data, cls=DjangoJSONEncoder, ensure_ascii=False).encode()
    stamp = protocol.now_ms()
    response = HttpResponse(raw, content_type='application/json')
    response[protocol.HEADER_TIME] = str(stamp)
    response[protocol.HEADER_SIGN] = protocol.sign(config.secret(config.AGENT_KEY), stamp, path, raw)
    response['Cache-Control'] = 'no-store'
    return response


# ---------------------------------------------------------------- the running log (cache)

def watched(now=None):
    """Projects whose page asked for the running log in the last WATCH_SECONDS."""
    now = timezone.now().timestamp() if now is None else now
    found = cache.get(WATCH_KEY) or {}
    return sorted(int(pid) for pid, seen in found.items() if now - seen < WATCH_SECONDS)


def watch(project):
    """The project's page shows the running log: the agent sends it for the next WATCH_SECONDS. A watch that
    starts again begins a new part of the log, so the agent's first 200 lines are not shown twice."""
    now = timezone.now().timestamp()
    found = {pid: seen for pid, seen in (cache.get(WATCH_KEY) or {}).items() if now - seen < WATCH_SECONDS}
    if project.id not in found:
        buffer = cache.get(LOG_KEY % project.id)
        if buffer:
            cache.set(LOG_KEY % project.id, {'start': buffer['start'] + len(buffer['text']), 'text': ''},
                      LOG_SECONDS)
    found[project.id] = now
    cache.set(WATCH_KEY, found, WATCH_SECONDS * 4)


def append_log(project_id, text):
    if not text:
        return
    key = LOG_KEY % project_id
    buffer = cache.get(key) or {'start': 0, 'text': ''}
    whole = buffer['text'] + text
    if len(whole) > LOG_LIMIT:
        cut = len(whole) - LOG_LIMIT
        newline = whole.find('\n', cut)
        cut = newline + 1 if 0 <= newline < cut + 1024 else cut
        buffer['start'] += cut
        whole = whole[cut:]
    buffer['text'] = whole
    cache.set(key, buffer, LOG_SECONDS)


def read_log(project_id, after=0):
    """(text, position): the log after `after`; the whole kept text when `after` is outside it."""
    buffer = cache.get(LOG_KEY % project_id) or {'start': 0, 'text': ''}
    start, text = buffer['start'], buffer['text']
    end = start + len(text)
    try:
        after = int(after)
    except (TypeError, ValueError):
        after = 0
    if start <= after <= end:
        return text[after - start:], end
    return text, end


# ---------------------------------------------------------------- config

def config_dict():
    conf = config.get_config()
    found = config.domains(conf)
    return {'domain': found[0] if found else '', 'old_domain': found[1] if len(found) > 1 else '',
            'sleep_minutes': conf.sleep_minutes, 'max_awake': conf.max_awake, 'rate_limit': conf.rate_limit,
            'site_urls': config.site_urls(conf)}


def bump_config():
    """The agent gets CONFIG again with its next sync."""
    try:
        cache.incr(CONFIG_VERSION_KEY)
    except ValueError:
        cache.set(CONFIG_VERSION_KEY, 1, None)


def _config_for(agent):
    data = config_dict()
    mark = '%s:%s' % (cache.get(CONFIG_VERSION_KEY) or 0,
                      hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16])
    key = CONFIG_SENT_KEY % agent.agent_id
    if cache.get(key) == mark:
        return None
    cache.set(key, mark, CONFIG_AGAIN_SECONDS)
    return data


# ---------------------------------------------------------------- events

def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _project(project_id, lock=True):
    from judge.models import HostedProject
    pid = _int(project_id)
    if pid is None:
        return None
    query = HostedProject.objects.select_for_update() if lock else HostedProject.objects
    return query.filter(pk=pid).first()


def _fail_build(build, error, was=''):
    """A build that never reached the agent's builder; the project gets back the status it had (`was`)."""
    from judge.models import HostedBuild, HostedProject
    from judge.utils.hosting import notices
    if build.status in HostedBuild.DONE:
        return
    build.status = HostedBuild.FAILED
    build.error = (error or '')[:300]
    build.finished = timezone.now()
    build.save(update_fields=['status', 'error', 'finished'])
    project = HostedProject.objects.select_for_update().get(pk=build.project_id)
    if project.status in (HostedProject.QUEUED, HostedProject.BUILDING, HostedProject.NEW):
        settled = {key for key, _label in HostedProject.STATUS} - {
            HostedProject.QUEUED, HostedProject.BUILDING, HostedProject.NEW, HostedProject.DELETING}
        project.status = HostedProject.ERROR if project.current_build_id is None else (
            was if was in settled else HostedProject.SLEEPING)
        project.status_detail = build.error
        project.save(update_fields=['status', 'status_detail', 'updated'])
    notices.build_failed(build)


def on_ack(event):
    from judge.models import AgentCommand, HostedBuild, HostedProject
    command = AgentCommand.objects.select_for_update().filter(pk=_int(event.get('id'))).first()
    if command is None or command.done is not None:
        return
    ok, error = bool(event.get('ok')), str(event.get('error') or '')[:300]
    command.done, command.ok, command.error = timezone.now(), ok, error
    command.save(update_fields=['done', 'ok', 'error'])
    project = _project(command.project_id) if command.project_id else None
    if project is None:
        return
    kind = command.kind
    if kind == 'delete' and ok:
        domains = list(project.domains.values_list('domain', flat=True))
        project.delete()
        if domains:
            # The project's own domains leave the tunnel and DNS once the rows are gone.
            from judge.utils.hosting import cloudflare
            transaction.on_commit(lambda: [cloudflare.remove_custom_domain(d) for d in domains])
    elif kind == 'deploy' and not ok:
        build = HostedBuild.objects.select_for_update().filter(pk=_int(command.payload.get('build'))).first()
        if build is not None:
            _fail_build(build, error or _('Агент не принял сборку'), command.payload.get('_was', ''))
    elif kind == 'archive':
        if ok:
            project.status, project.archived_at, project.status_detail = HostedProject.ARCHIVED, timezone.now(), ''
        else:
            project.status_detail = error
        project.save(update_fields=['status', 'archived_at', 'status_detail', 'updated'])
    elif kind == 'unarchive':
        if ok:
            project.archived_at = None
            project.status_detail = ''
        else:
            project.status = HostedProject.ARCHIVED
            project.status_detail = error
        project.save(update_fields=['status', 'archived_at', 'status_detail', 'updated'])
    elif kind == 'rollback' and ok:
        build = HostedBuild.objects.filter(pk=_int(command.payload.get('build')), project=project).first()
        if build is not None:
            project.current_build = build
            project.last_commit, project.last_commit_message = build.commit, build.commit_message
            project.save(update_fields=['current_build', 'last_commit', 'last_commit_message', 'updated'])
    elif kind == 'delete' and not ok:
        project.status_detail = error
        project.save(update_fields=['status_detail', 'updated'])
    elif not ok and kind in ('start', 'restart', 'rollback', 'restore_db', 'backup', 'apply'):
        project.status_detail = error
        project.save(update_fields=['status_detail', 'updated'])


def on_build(event):
    from judge.models import HostedBuild, HostedProject
    from judge.utils.hosting import notices
    build = HostedBuild.objects.select_for_update().filter(pk=_int(event.get('build'))).first()
    if build is None:
        return
    status = event.get('status')
    if status not in (HostedBuild.BUILDING, HostedBuild.SUCCESS, HostedBuild.FAILED, HostedBuild.CANCELLED):
        return
    if build.status in HostedBuild.DONE and (status == HostedBuild.BUILDING or build.status == status):
        return       # late news of a build already finished
    now = timezone.now()
    text = str(event.get('log') or '')
    if text and len(build.log) < HostedBuild.LOG_LIMIT:
        room = HostedBuild.LOG_LIMIT - len(build.log)
        build.log += text if len(text) <= room else text[:room] + '\n...\n'
    for field, key, size in (('stack', 'stack', 10), ('image', 'image', 200), ('commit', 'commit', 40),
                             ('commit_message', 'message', 300), ('error', 'error', 300)):
        value = str(event.get(key) or '')
        if value:
            setattr(build, field, value.strip()[:size] if field != 'commit_message' else
                    value.strip().split('\n')[0][:size])
    if build.started is None:
        build.started = now
    previous = build.status
    build.status = status
    if status != HostedBuild.BUILDING:
        build.finished = now
    build.save()
    project = HostedProject.objects.select_for_update().get(pk=build.project_id)
    fields = []
    if status == HostedBuild.BUILDING and previous != HostedBuild.BUILDING and project.status not in (
            HostedProject.BLOCKED, HostedProject.ARCHIVED, HostedProject.DELETING):
        project.status = HostedProject.BUILDING
        fields.append('status')
    elif status == HostedBuild.SUCCESS:
        project.current_build = build
        project.last_commit, project.last_commit_message = build.commit, build.commit_message
        fields += ['current_build', 'last_commit', 'last_commit_message']
        if build.stack and build.stack in HostedProject.BUILT_STACKS:
            project.detected_stack = build.stack
            fields.append('detected_stack')
        if project.status in (HostedProject.QUEUED, HostedProject.BUILDING, HostedProject.NEW,
                              HostedProject.ERROR):
            project.status, project.status_detail = HostedProject.RUNNING, ''
            fields += ['status', 'status_detail']
    elif status == HostedBuild.FAILED and project.current_build_id is None and project.status in (
            HostedProject.QUEUED, HostedProject.BUILDING, HostedProject.NEW):
        project.status, project.status_detail = HostedProject.ERROR, build.error
        fields += ['status', 'status_detail']
    if fields:
        project.save(update_fields=fields + ['updated'])
    if status == HostedBuild.FAILED:
        notices.build_failed(build)
    elif status == HostedBuild.SUCCESS:
        before = HostedBuild.objects.filter(project_id=build.project_id, id__lt=build.id,
                                            status__in=(HostedBuild.SUCCESS, HostedBuild.FAILED)) \
            .order_by('-id').values_list('status', flat=True).first()
        if before == HostedBuild.FAILED:
            notices.build_fixed(build)


def on_state(event):
    from judge.models import HostedProject
    from judge.utils.hosting import notices
    project = _project(event.get('project'))
    status = event.get('status')
    known = {key for key, _label in HostedProject.STATUS}
    if project is None or status not in known or status == HostedProject.DELETING or \
            project.status == HostedProject.DELETING:
        return
    detail = str(event.get('detail') or '')[:300]
    was = (project.status, project.status_detail)
    project.status, project.status_detail = status, detail
    project.save(update_fields=['status', 'status_detail', 'updated'])
    if status == HostedProject.SLEEPING and detail == 'limit' and was != (status, detail):
        notices.slept_by_limit(project)


def on_logs(event):
    pid = _int(event.get('project'))
    if pid is not None:
        append_log(pid, str(event.get('lines') or ''))


def on_metrics(agent, event):
    from judge.utils.hosting import stats
    stats.ingest(agent, event)


def on_visit(event):
    from judge.models import HostedProject
    pid = _int(event.get('project'))
    if pid is not None:
        HostedProject.objects.filter(pk=pid).update(last_visit=timezone.now())


def on_abuse(event):
    from judge.models import HostedProject
    from judge.utils.hosting import service
    project = _project(event.get('project'))
    if project is None or project.status in (HostedProject.DELETING, HostedProject.ARCHIVED):
        return
    reason = str(event.get('reason') or '')
    service.block(project, _(ABUSE[reason]) if reason in ABUSE else (reason[:300] or _(ABUSE['mining'])))


def on_backup(event):
    from judge.models import HostedProject
    pid = _int(event.get('project'))
    if pid is None:
        return
    if event.get('ok'):
        HostedProject.objects.filter(pk=pid).update(backup_at=timezone.now(), backup_size=_int(event.get('size')))
    else:
        logger.warning('backup of project %s failed: %s', pid, str(event.get('error') or '')[:300])


HANDLERS = {'ack': on_ack, 'build': on_build, 'state': on_state, 'logs': on_logs, 'visit': on_visit,
            'abuse': on_abuse, 'backup': on_backup}


def apply_event(agent, event):
    """One event in its own transaction: a broken one does not stop the others."""
    kind = event.get('type') if isinstance(event, dict) else None
    try:
        with transaction.atomic():
            if kind == 'metrics':
                on_metrics(agent, event)
            elif kind in HANDLERS:
                HANDLERS[kind](event)
    except Exception:
        logger.exception('hosting event %s', kind)


# ---------------------------------------------------------------- commands for the agent

class _Skip(Exception):
    """GitHub did not answer: the command waits for the next sync."""


def _account(project):
    from judge.models import GithubAccount
    return GithubAccount.objects.filter(profile_id=project.owner_id).first()


def _prepare(command, budget):
    """The command as the agent gets it; a fresh token in the spec of builds from a repository."""
    from judge.utils.hosting import github
    from judge.utils.hosting.github import GithubError
    payload = {k: v for k, v in (command.payload or {}).items() if not k.startswith('_')}
    data = dict(payload, id=command.id, kind=command.kind, project=command.project_id)
    project = command.project
    if command.kind not in WITH_TOKEN or project is None or not project.repo_full_name:
        return data
    if budget[0] <= 0:
        raise _Skip()
    budget[0] -= 1
    account = _account(project)
    try:
        if command.payload.get('_check') and not command.attempts:
            repo = github.check_repo(account, project.repo_full_name, project.repo_id) if account else None
            if repo and repo['full_name'] != project.repo_full_name:
                project.repo_full_name = repo['full_name']
                project.save(update_fields=['repo_full_name', 'updated'])
        data['spec'] = dict(data.get('spec') or {}, repo=project.repo_full_name,
                            clone_url=github.clone_url(account, project.repo_full_name))
    except GithubError as e:
        if e.temporary:
            raise _Skip()
        raise _Refused(str(e))
    return data


class _Refused(Exception):
    """GitHub refused the repository (not connected, not own, a fork): the command fails."""


def _refuse(command, error):
    from judge.models import HostedBuild, HostedProject
    command.done, command.ok, command.error = timezone.now(), False, error[:300]
    command.save(update_fields=['done', 'ok', 'error'])
    if command.kind == 'deploy':
        build = HostedBuild.objects.select_for_update().filter(pk=_int(command.payload.get('build'))).first()
        if build is not None:
            _fail_build(build, error, command.payload.get('_was', ''))
    elif command.kind == 'unarchive' and command.project_id:
        HostedProject.objects.filter(pk=command.project_id).update(status=HostedProject.ARCHIVED,
                                                                   status_detail=error[:300])
    elif command.project_id:
        HostedProject.objects.filter(pk=command.project_id).update(status_detail=error[:300])


def pending_commands(now=None):
    """Commands to hand out now (never sent, or sent and not acknowledged for RESEND_SECONDS); marks them sent.
    Returns (commands, more): `more` when some wait for the next sync."""
    from judge.models import AgentCommand
    now = now or timezone.now()
    due = Q(sent__isnull=True) | Q(sent__lt=now - timedelta(seconds=protocol.RESEND_SECONDS))
    out, skipped, budget, more = [], set(), [GITHUB_PER_SYNC], False
    with transaction.atomic():
        rows = list(AgentCommand.objects.select_for_update(skip_locked=True, of=('self',)).select_related('project')
                    .filter(done__isnull=True).filter(due).order_by('id')[:COMMANDS_PER_SYNC + 1])
        if len(rows) > COMMANDS_PER_SYNC:
            rows, more = rows[:COMMANDS_PER_SYNC], True
        for command in rows:
            # The commands of a project go in their order: after one that waits, the rest wait too.
            if command.project_id in skipped:
                more = True
                continue
            try:
                data = _prepare(command, budget)
            except _Skip:
                skipped.add(command.project_id)
                more = True
                continue
            except _Refused as e:
                _refuse(command, str(e))
                continue
            command.sent = now
            command.attempts = min(command.attempts + 1, 32767)
            command.save(update_fields=['sent', 'attempts'])
            out.append(data)
    return out, more


def _busy():
    from judge.models import HostedBuild
    return HostedBuild.objects.filter(status__in=(HostedBuild.QUEUED, HostedBuild.BUILDING)).exists()


def handle(agent, data):
    """Applies the events of a sync request and returns the answer dict (commands, watch, config, next)."""
    from judge.utils.cosmos_busy import olympiad_running
    data = data if isinstance(data, dict) else {}
    version = str(data.get('version') or '')[:40]
    if version and version != agent.version:
        type(agent).objects.filter(pk=agent.pk).update(version=version)
        agent.version = version
    events = data.get('events')
    for event in events if isinstance(events, list) else []:
        apply_event(agent, event)
    commands, more = pending_commands()
    watch_list = watched()
    busy = _busy()
    if busy or more:
        step = FAST
    elif olympiad_running():
        step = OLYMPIAD
    elif watch_list:
        step = FAST
    else:
        step = NORMAL
    return {'commands': commands, 'watch': watch_list, 'config': _config_for(agent), 'next': step}
