"""«Олимп Класс»: «Мои компьютеры», «Все компьютеры» and the calls of the program (klass/PROTOCOL.md)."""
import functools
import json
import logging
import os
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from judge.models import Computer, PcAppToken, PcCommand, PcFile, PcGroup, Profile
from judge.utils import computers as logic, roles

logger = logging.getLogger('judge.computers')


# ---------------------------------------------------------------- pages of the teacher

def teacher_token(request):
    header = request.META.get('HTTP_AUTHORIZATION', '')
    return header[8:].strip() if header.startswith('Teacher ') else None


def manager_page(view):
    """Teachers with «Управление компьютерами» and the developers; for anybody else the section does not exist.

    The teacher's program calls the same views with "Authorization: Teacher <key>" (no cookie, so no CSRF);
    the pages of the site keep the session and its CSRF check."""
    @functools.wraps(view)
    def checked(request, *args, **kwargs):
        if not logic.can_manage(request.profile, request.user):
            raise Http404()
        return view(request, *args, **kwargs)

    session_view = csrf_protect(login_required(checked))

    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        raw = teacher_token(request)
        if raw is None:
            return session_view(request, *args, **kwargs)
        record = logic.app_token(raw)
        if record is None:
            return JsonResponse({'error': 'unauthorized'}, status=401)
        request.user = record.profile.user
        request.profile = record.profile
        request.pc_app_token = record
        if not logic.can_manage(request.profile, request.user):
            return JsonResponse({'error': 'unauthorized'}, status=401)
        return checked(request, *args, **kwargs)
    wrapped.csrf_exempt = True
    return wrapped


def owner_of_request(request):
    """Whose computers the page shows: one's own, or, for a developer, the teacher named in ?owner=."""
    username = (request.GET.get('owner') or request.POST.get('owner') or '').strip()
    if username and username != request.user.username:
        if not roles.is_developer(request.user):
            raise Http404()
        return get_object_or_404(Profile.objects.select_related('user'), user__username=username)
    return request.profile


def owned_computer(request, pk):
    computer = get_object_or_404(Computer.objects.select_related('owner__user', 'group'), pk=pk)
    if not logic.can_control(computer, request.user):
        raise Http404()
    return computer


@manager_page
def index(request):
    owner = owner_of_request(request)
    own = owner.id == request.profile.id
    if not own:
        from judge.utils import activity
        activity.log_view(request, 'Computer', '', 'computers of %s' % owner.user.username)
    groups = list(PcGroup.objects.filter(owner=owner))
    return render(request, 'computers/index.html', {
        'title': _('Мои компьютеры') if own else _('Компьютеры: %s') % owner.display_name,
        'owner': owner, 'own': own, 'groups': groups,
        'code': logic.code_for(owner) if own else '',
        'download_url': logic.DOWNLOAD_URL,
        'developer': roles.is_developer(request.user),
        'config': {
            'state': reverse('pc_state'), 'watch': reverse('pc_watch'), 'action': reverse('pc_action'),
            'file': reverse('pc_file'), 'group': reverse('pc_group'), 'owner': '' if own else owner.user.username,
            'share': reverse('pc_share'),
            'thumb': reverse('pc_thumb', args=[0]), 'open': reverse('pc_view', args=[0]),
        },
    })


def computer_json(computer, online, thumbs, viewers=None, mine=True, me=None, me_name='', latest='', errors=None):
    """`locked_by` and `live_by`: another teacher who locked it or has its screen open (shared groups)."""
    other = computer.locked and computer.locked_by_id and computer.locked_by_id != me
    locked_by = computer.locked_by if other else None
    live_by = (viewers or {}).get(computer.id) or ''
    return {
        'id': computer.id, 'name': computer.name, 'group': computer.group_id, 'locked': computer.locked,
        'online': computer.id in online, 'user': computer.user_name, 'os': computer.os,
        'version': computer.version, 'lan': computer.lan_ip, 'thumb': thumbs.get(computer.id, 0), 'mine': mine,
        'mac': computer.mac, 'net': computer.net,
        'update': logic.version_state(computer, latest), 'update_error': (errors or {}).get(computer.id, ''),
        'locked_by': locked_by.display_name if locked_by else '',
        'live_by': '' if me_name and live_by == me_name else live_by,
    }


def viewer_name(request):
    return request.profile.display_name if getattr(request, 'profile', None) else ''


def group_json(group, counts, own_groups=True):
    total, on = counts.get(group.id, (0, 0))
    data = {'id': group.id, 'name': group.name, 'total': total, 'online': on}
    if own_groups:
        data['share'] = [{'username': p.user.username, 'name': p.display_name} for p in group.shared_with.all()]
    else:
        data['shared'] = True
        data['owner'] = group.owner.display_name
    return data


@manager_page
@require_GET
def state(request):
    """The tabs (own groups, then groups other teachers shared, with how many are on) and the computers of the
    open one only."""
    owner = owner_of_request(request)
    own_page = owner.id == request.profile.id
    room = logic.room_key(request.GET.get('room'))
    everything = list(Computer.objects.filter(owner=owner).only('id', 'group_id'))
    shared = list(logic.shared_groups(owner)) if own_page else []
    shared_pcs = list(Computer.objects.filter(group__in=shared).only('id', 'group_id')) if shared else []
    online = logic.online_ids(everything + shared_pcs)
    counts = {}
    for c in everything + shared_pcs:
        key = c.group_id or 'none'
        total, on = counts.get(key, (0, 0))
        counts[key] = (total + 1, on + (c.id in online))
    own_groups = list(PcGroup.objects.filter(owner=owner).prefetch_related('shared_with__user'))
    rooms = [group_json(g, counts) for g in own_groups] + [group_json(g, counts, False) for g in shared]
    if room not in ('all', 'none') and not any(str(r['id']) == room for r in rooms):
        room = 'all'
    shared_ids = {g.id for g in shared}
    if room == 'none':
        computers = Computer.objects.filter(owner=owner, group__isnull=True)
    elif room == 'all':
        computers = Computer.objects.filter(owner=owner)
    else:
        computers = Computer.objects.filter(group_id=int(room))
    computers = list(computers.select_related('locked_by'))
    thumbs = logic.thumb_versions(computers)
    viewers = logic.live_viewers(computers)
    me = request.profile.id
    developer = roles.is_developer(request.user)
    latest, errors = logic.latest_version(), logic.update_errors(computers)
    response = JsonResponse({
        'room': room, 'latest': latest,
        'computers': [computer_json(c, online, thumbs, viewers, developer or c.group_id not in shared_ids, me,
                                    viewer_name(request), latest, errors) for c in computers],
        'groups': rooms,
        'total': len(everything), 'online': sum(1 for c in everything if c.id in online),
        'none': {'total': counts.get('none', (0, 0))[0], 'online': counts.get('none', (0, 0))[1]},
    })
    response['Cache-Control'] = 'no-store'
    return response


@manager_page
@require_POST
def watch(request):
    owner = owner_of_request(request)
    room = logic.room_key(request.POST.get('room'))
    if room.isdigit():
        group = PcGroup.objects.filter(id=int(room)).first()
        if group is not None and group.owner_id != owner.id:
            if not group.shared_with.filter(id=request.profile.id).exists():
                raise Http404()
            owner = group.owner
    if request.POST.get('leave'):
        logic.unwatch(owner.id, room)
    else:
        logic.watch(owner.id, room)
    return JsonResponse({'ok': True})


def selected_computers(request, owner, data, shared=True):
    """The computers an action is for: the page owner's, and with `shared` also those of groups shared with the
    teacher (lock, messages, files; not rename, move or remove)."""
    ids = data.get('ids')
    query = Q(owner=owner)
    if shared and owner.id == request.profile.id:
        query |= Q(group__shared_with=request.profile)
    computers = Computer.objects.filter(query).distinct().select_related('owner__user')
    if ids:
        try:
            ids = [int(i) for i in ids][:logic.MAX_COMPUTERS]
        except (TypeError, ValueError):
            return []
        computers = computers.filter(id__in=ids)
    elif data.get('group'):
        computers = computers.filter(group_id=data['group'])
    return list(computers)


@manager_page
@require_POST
def action(request):
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        return JsonResponse({'error': _('Неверный запрос')}, status=400)
    owner = owner_of_request_named(request, str(data.get('owner') or request.user.username))
    kind = data.get('action')
    computers = selected_computers(request, owner, data, shared=kind not in ('rename', 'move', 'delete'))
    if not computers:
        return JsonResponse({'error': _('Компьютеры не выбраны')}, status=400)
    text = str(data.get('text') or '').strip()[:logic.MAX_TEXT]
    count, extra = len(computers), {}
    with transaction.atomic():
        if kind in ('lock', 'unlock'):
            Computer.objects.filter(id__in=[c.id for c in computers]).update(
                locked=kind == 'lock', locked_by=request.profile if kind == 'lock' else None)
            for computer in computers:
                logic.log(request, computer, kind)
        elif kind in ('message', 'clipboard'):
            if not text:
                return JsonResponse({'error': _('Пустой текст')}, status=400)
            for computer in computers:
                if kind == 'message':
                    logic.add_command(computer, 'message', text=text, full=bool(data.get('full')))
                else:
                    logic.add_command(computer, 'clipboard', text=text)
                logic.log(request, computer, kind, text)
        elif kind in ('shutdown', 'restart'):
            on = logic.online_ids(computers)
            targets = [c for c in computers if c.id in on]
            if not targets:
                return JsonResponse({'error': _('Компьютеры не в сети')}, status=400)
            for computer in targets:
                logic.add_command(computer, 'power', mode=kind)
                logic.log(request, computer, kind)
            count = len(targets)
        elif kind == 'wake':
            extra = logic.wake(computers)
            count = extra.pop('count')
            on = logic.online_ids(computers)
            for computer in computers:
                if computer.id not in on:
                    logic.log(request, computer, kind)
        elif kind == 'rename':
            name = str(data.get('name') or '').strip()[:64]
            if not name or len(computers) != 1:
                return JsonResponse({'error': _('Неверное имя')}, status=400)
            computers[0].name = name
            computers[0].save(update_fields=['name'])
            logic.log(request, computers[0], kind, name)
        elif kind == 'move':
            group = data.get('to')
            if group and str(group) != 'none':
                group = get_object_or_404(PcGroup, owner=owner, pk=group)
            else:
                group = None
            Computer.objects.filter(id__in=[c.id for c in computers]).update(group=group)
            for computer in computers:
                logic.log(request, computer, kind, group.name if group else '')
        elif kind == 'delete':
            for computer in computers:
                logic.log(request, computer, kind)
                logic.stop_live(computer.id)
            Computer.objects.filter(id__in=[c.id for c in computers]).delete()
        else:
            return JsonResponse({'error': _('Неизвестное действие')}, status=400)
    return JsonResponse(dict(extra, ok=True, count=count))


def owner_of_request_named(request, username):
    if username == request.user.username:
        return request.profile
    if not roles.is_developer(request.user):
        raise Http404()
    return get_object_or_404(Profile, user__username=username)


@manager_page
@require_POST
def send_file(request):
    owner = owner_of_request(request)
    upload = request.FILES.get('file')
    if upload is None:
        return JsonResponse({'error': _('Файл не выбран')}, status=400)
    if upload.size > logic.MAX_FILE:
        return JsonResponse({'error': _('Файл больше 50 МБ')}, status=400)
    wanted = {'ids': request.POST.getlist('ids'), 'group': request.POST.get('group')}
    computers = selected_computers(request, owner, wanted)
    if not computers:
        return JsonResponse({'error': _('Компьютеры не выбраны')}, status=400)
    name = os.path.basename(upload.name.replace('\\', '/'))[:200] or 'file'
    logic.cleanup()
    if logic.files_used(request.profile) + upload.size > logic.FILES_QUOTA:
        return JsonResponse({'error': _('Слишком много файлов за неделю, подождите')}, status=400)
    with transaction.atomic():
        record = PcFile(owner=request.profile, name=name, size=upload.size)
        record.file.save(name, upload, save=True)
        record.computers.set(computers)
        for computer in computers:
            logic.add_command(computer, 'file', file=record.id, name=name, size=upload.size)
            logic.log(request, computer, 'file', name)
    return JsonResponse({'ok': True, 'count': len(computers)})


@manager_page
@require_POST
def group(request):
    owner = owner_of_request(request)
    name = (request.POST.get('name') or '').strip()[:60]
    pk = request.POST.get('id')
    if request.POST.get('delete') and pk:
        get_object_or_404(PcGroup, owner=owner, pk=pk).delete()
        return JsonResponse({'ok': True})
    if not name:
        return JsonResponse({'error': _('Введите название')}, status=400)
    if not pk and PcGroup.objects.filter(owner=owner).count() >= logic.MAX_ROOMS:
        return JsonResponse({'error': _('Слишком много групп')}, status=400)
    if pk:
        record = get_object_or_404(PcGroup, owner=owner, pk=pk)
        record.name = name
        record.save(update_fields=['name'])
    else:
        record = PcGroup.objects.create(owner=owner, name=name)
    return JsonResponse({'ok': True, 'id': record.id, 'name': record.name})


@manager_page
@require_POST
def share(request):
    """The owner of a group lets other teachers (with «Управление компьютерами») use its computers, or stops it."""
    owner = owner_of_request(request)
    group = get_object_or_404(PcGroup, owner=owner, pk=request.POST.get('id'))
    username = (request.POST.get('username') or '').strip().lstrip('@')[:150]
    if username:
        teacher = Profile.objects.filter(user__username__iexact=username).select_related('user').first()
        if request.POST.get('remove'):
            if teacher is not None:
                group.shared_with.remove(teacher)
        else:
            if teacher is None or teacher.id == owner.id or not logic.can_manage(teacher, teacher.user):
                return JsonResponse({'error': _('Нет учителя с правом «Управление компьютерами»')}, status=400)
            if group.shared_with.count() >= logic.MAX_SHARES:
                return JsonResponse({'error': _('Слишком много учителей')}, status=400)
            group.shared_with.add(teacher)
    return JsonResponse({'ok': True, 'share': [{'username': p.user.username, 'name': p.display_name}
                                               for p in group.shared_with.select_related('user')]})


@manager_page
@require_POST
def new_code(request):
    code = logic.new_code(request.profile)
    return JsonResponse({'code': code})


@manager_page
@require_GET
def thumb(request, pk):
    computer = owned_computer(request, pk)
    value = logic.get_thumb(computer.id)
    if not value:
        raise Http404()
    response = HttpResponse(value[1], content_type='image/jpeg')
    response['Cache-Control'] = 'private, max-age=60'
    return response


@manager_page
def view(request, pk):
    computer = owned_computer(request, pk)
    logic.log(request, computer, 'open')
    return render(request, 'computers/view.html', {
        'title': computer.name, 'computer': computer,
        'own': computer.owner_id == request.profile.id,
        'config': {
            'frame': reverse('pc_frame', args=[computer.id]), 'input': reverse('pc_input', args=[computer.id]),
            'rtc': reverse('pc_rtc', args=[computer.id]), 'stop': reverse('pc_stop', args=[computer.id]),
            'action': reverse('pc_action'), 'id': computer.id, 'owner': computer.owner.user.username,
            'locked': computer.locked, 'back': reverse('pc_index') + (
                '' if computer.owner_id == request.profile.id else '?owner=' + computer.owner.user.username),
        },
    })


@manager_page
@require_GET
def frame(request, pk):
    computer = owned_computer(request, pk)
    logic.touch_live(computer.id, viewer_name(request))
    try:
        since = int(request.GET.get('since', 0))
    except ValueError:
        since = 0
    seq, screen, tiles = logic.tiles_since(computer.id, since)
    if since == 0 and not tiles:
        logic.request_key(computer.id)
    if not tiles:
        response = HttpResponse(status=204)
    else:
        response = HttpResponse(logic.pack_tiles(tiles), content_type='application/octet-stream')
    response['X-Seq'] = str(seq)
    response['X-Screen'] = '%dx%d' % screen
    response['X-Online'] = '1' if computer.id in logic.online_ids([computer]) else '0'
    response['Cache-Control'] = 'no-store'
    return response


@manager_page
@require_POST
def send_input(request, pk):
    computer = owned_computer(request, pk)
    try:
        events = json.loads(request.body or b'{}').get('events') or []
    except (ValueError, AttributeError):
        return JsonResponse({'error': _('Неверный запрос')}, status=400)
    if not isinstance(events, list):
        return JsonResponse({'error': _('Неверный запрос')}, status=400)
    count = logic.push_events(computer.id, events)
    return JsonResponse({'ok': True, 'count': count})


@manager_page
@require_POST
def stop(request, pk):
    computer = owned_computer(request, pk)
    logic.stop_live(computer.id)
    return JsonResponse({'ok': True})


@login_required
def all_computers(request):
    """For the developers: every teacher who has computers, like the private messages in the admin."""
    if not roles.is_developer(request.user):
        raise Http404()
    from judge.utils import activity
    activity.log_view(request, 'Computer', '', 'all computers')
    query = request.GET.get('q', '').strip()[:100]
    owners = Profile.objects.filter(computers__isnull=False).select_related('user')
    if query:
        owners = owners.filter(Q(user__username__icontains=query) | Q(computers__name__icontains=query))
    owners = owners.annotate(pc_count=Count('computers', distinct=True), pc_rooms=Count('pc_groups', distinct=True),
                             pc_shared=Count('pc_groups__shared_with', distinct=True),
                             pc_seen=Max('computers__last_seen')).order_by('-pc_seen', 'user__username')
    rows = list(owners[:500])
    computers = list(Computer.objects.filter(owner__in=rows).only('id', 'owner_id'))
    online = logic.online_ids(computers)
    for row in rows:
        row.pc_online = sum(1 for c in computers if c.owner_id == row.id and c.id in online)
    return render(request, 'computers/all.html', {'title': _('Все компьютеры'), 'rows': rows, 'query': query})


# ---------------------------------------------------------------- calls of the program (no session, no CSRF)

def agent_api(view):
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except Exception:
            logger.exception('computers API error')
            return JsonResponse({'error': 'Ошибка сервера'}, status=500)
    wrapper.short_circuit_middleware = True
    wrapper.csrf_exempt = True
    return wrapper


def bearer(request):
    header = request.META.get('HTTP_AUTHORIZATION', '')
    if header.startswith('Bearer '):
        return header[7:].strip()
    return ''


def agent_computer(request):
    return logic.computer_for_token(bearer(request))


def unpaired():
    return JsonResponse({'error': 'unpaired'}, status=401)


def read_json(request):
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@agent_api
def api_pair(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    data = read_json(request)
    if data is None:
        return JsonResponse({'error': 'Неверный запрос'}, status=400)
    if not logic.pair_allowed(request.META.get('REMOTE_ADDR') or ''):
        return JsonResponse({'error': 'Слишком много попыток. Подождите минуту.'}, status=429)
    code = str(data.get('code') or '').strip()
    name = str(data.get('name') or '').strip()[:64]
    machine = str(data.get('machine') or '').strip()[:64]
    if not (len(code) == 6 and code.isdigit()):
        logic.pair_failed()
        return JsonResponse({'error': 'Неверный код'}, status=400)
    if not name:
        return JsonResponse({'error': 'Введите имя компьютера'}, status=400)
    try:
        computer, token = logic.pair(code, name, machine, str(data.get('os') or ''), str(data.get('version') or ''))
    except ValueError as error:
        if str(error) == 'Неверный код':
            logic.pair_failed()
        return JsonResponse({'error': str(error)}, status=400)
    logic.pair_succeeded()
    return JsonResponse({'token': token, 'id': computer.id, 'name': computer.name,
                         'owner': logic.owner_label(computer.owner)})


@agent_api
def api_poll(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    computer = agent_computer(request)
    if computer is None:
        return unpaired()
    data = read_json(request) or {}
    fields = []
    for key, attr, limit in (('user', 'user_name', 100), ('os', 'os', 100), ('version', 'version', 20),
                             ('lan', 'lan_ip', 45)):
        if key in data:
            value = str(data.get(key) or '')[:limit]
            if getattr(computer, attr) != value:
                setattr(computer, attr, value)
                fields.append(attr)
    for key, attr, clean in (('mac', 'mac', logic.clean_mac), ('net', 'net', logic.clean_net)):
        if key in data:
            value = clean(data.get(key))
            if getattr(computer, attr) != value:
                setattr(computer, attr, value)
                fields.append(attr)
    if 'update_error' in data:
        logic.set_update_error(computer.id, data.get('update_error'))
    wan = (request.META.get('REMOTE_ADDR') or '')[:45]
    if wan and computer.wan_ip != wan:
        computer.wan_ip = wan
        fields.append('wan_ip')
    screen = data.get('screen')
    if isinstance(screen, list) and len(screen) == 2:
        try:
            value = '%dx%d' % (int(screen[0]), int(screen[1]))
        except (TypeError, ValueError):
            value = computer.screen
        if value != computer.screen:
            computer.screen = value
            fields.append('screen')
    if logic.mark_seen(computer):
        fields.append('last_seen')
    if fields:
        computer.save(update_fields=fields)
    done = data.get('done')
    if isinstance(done, list) and done:
        ids = [i for i in done if isinstance(i, int)][:200]
        PcCommand.objects.filter(computer=computer, id__in=ids).delete()
    commands = logic.pending_commands(computer)
    watched = logic.is_watched(computer)
    live = logic.live_session(computer.id)
    answer = {
        'interval': logic.WATCHED_INTERVAL if watched or live else logic.IDLE_INTERVAL,
        'watched': watched,
        'thumb': logic.THUMB_INTERVAL if watched else 0,
        'live': {'session': live['session'], 'fps': logic.LIVE_FPS} if live else None,
        'locked': computer.locked,
        'commands': commands,
    }
    offers = logic.take_offers(computer.id)
    if offers:
        answer['rtc'] = offers
    update = logic.update_for(computer, data.get('version'))
    if update:
        answer['update'] = update
    response = JsonResponse(answer)
    response['Cache-Control'] = 'no-store'
    return response


@agent_api
def api_version(request):
    """The latest program, for the teacher's copy that updates itself (no token needed)."""
    response = JsonResponse(logic.latest_release() or {})
    response['Cache-Control'] = 'no-store'
    return response


@agent_api
def api_thumb(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    computer = agent_computer(request)
    if computer is None:
        return unpaired()
    body = request.body
    if not body or len(body) > logic.MAX_THUMB or not body.startswith(b'\xff\xd8'):
        return JsonResponse({'error': 'Неверная картинка'}, status=400)
    logic.store_thumb(computer.id, body)
    return HttpResponse(status=204)


@agent_api
def api_file(request, pk):
    computer = agent_computer(request)
    if computer is None:
        return unpaired()
    record = PcFile.objects.filter(pk=pk, computers=computer).first()
    if record is None or not record.file:
        return JsonResponse({'error': 'Нет файла'}, status=404)
    if request.META.get('HTTP_X_OLYMP_ACCEL') == '1' and record.file.name.startswith('pc-files/'):
        # Behind nginx a big file does not hold a process of the small pool for minutes.
        response = HttpResponse()
        response['X-Accel-Redirect'] = '/internal/' + quote(record.file.name)
        response['Content-Type'] = 'application/octet-stream'
        response['Content-Disposition'] = content_disposition_header(True, record.name)
        return response
    try:
        handle = record.file.open('rb')
    except (OSError, ValueError):
        return JsonResponse({'error': 'Нет файла'}, status=404)
    return FileResponse(handle, as_attachment=True, filename=record.name)


@agent_api
def api_frame(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    computer = agent_computer(request)
    if computer is None:
        return unpaired()
    live = logic.live_session(computer.id)
    if live is None or request.GET.get('session') != live['session']:
        return JsonResponse({'live': False})
    body = request.body
    if len(body) > logic.MAX_FRAME:
        return JsonResponse({'error': 'Слишком большой кадр'}, status=400)
    try:
        width, height = int(request.GET.get('w', 0)), int(request.GET.get('h', 0))
        tiles = logic.parse_tiles(body)
    except ValueError:
        return JsonResponse({'error': 'Неверный кадр'}, status=400)
    if tiles:
        logic.store_tiles(computer.id, width, height, tiles)
    logic.mark_seen(computer)
    return JsonResponse({'live': True, 'key': logic.take_key(computer.id),
                         'events': logic.take_events(computer.id)})


@agent_api
def api_rtc(request):
    """The computer's answer to an offer of the direct link ({"id", "sdp"}), or why it could not ({"id", "error"})."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    computer = agent_computer(request)
    if computer is None:
        return unpaired()
    data = read_json(request)
    if data is None or not isinstance(data.get('id'), str):
        return JsonResponse({'error': 'Неверный запрос'}, status=400)
    sdp = data.get('sdp') or ''
    error = str(data.get('error') or '')
    if not error and (not isinstance(sdp, str) or not sdp or len(sdp) > logic.RTC_MAX_SDP):
        return JsonResponse({'error': 'Неверный запрос'}, status=400)
    if not logic.set_answer(computer.id, data['id'][:32], '' if error else sdp, error):
        return JsonResponse({'error': 'Нет такого запроса'}, status=404)
    return HttpResponse(status=204)


@manager_page
def rtc(request, pk):
    """The direct link: the teacher's side gives its offer (POST {"sdp", "kind"}), says it still watches
    (POST {"alive": true}) and asks for the computer's answer (GET ?id=)."""
    computer = owned_computer(request, pk)
    if request.method == 'GET':
        value = logic.get_answer(computer.id, request.GET.get('id', ''))
        if value is None:
            return JsonResponse({'error': 'gone'}, status=404)
        if value['state'] == 'wait':
            return HttpResponse(status=204)
        if value['state'] == 'error':
            return JsonResponse({'error': value.get('error') or 'error'})
        return JsonResponse({'sdp': value['sdp']})
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    data = read_json(request)
    if data is None:
        return JsonResponse({'error': _('Неверный запрос')}, status=400)
    if data.get('alive'):
        logic.touch_live(computer.id, viewer_name(request))
        return JsonResponse({'ok': True})
    sdp = data.get('sdp')
    if not isinstance(sdp, str) or len(sdp) > logic.RTC_MAX_SDP or 'webrtc-datachannel' not in sdp:
        return JsonResponse({'error': _('Неверный запрос')}, status=400)
    offer_id = logic.add_offer(computer.id, sdp)
    if offer_id is None:
        return JsonResponse({'error': _('Слишком много запросов')}, status=429)
    if data.get('kind') == 'live':
        logic.log(request, computer, 'open')
    return JsonResponse({'id': offer_id})


# ---------------------------------------------------------------- the teacher's program: sign-in through the site

@agent_api
def app_login(request):
    """The program asks for a code; the teacher opens the link, signed in on the site, and presses «Разрешить»."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    if not logic.app_login_allowed(request.META.get('REMOTE_ADDR') or ''):
        return JsonResponse({'error': 'Слишком много попыток. Подождите минуту.'}, status=429)
    data = read_json(request) or {}
    code, secret = logic.new_app_login(str(data.get('name') or '').strip())
    url = request.build_absolute_uri(reverse('pc_app_allow', args=[code]))
    if url.startswith('http://') and not settings.DEBUG:
        url = 'https://' + url[7:]
    return JsonResponse({'code': code, 'secret': secret, 'url': url, 'interval': 2,
                         'expires': logic.APP_LOGIN_SECONDS})


@agent_api
def app_token(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST'}, status=405)
    data = read_json(request) or {}
    status, entry = logic.take_app_login(data.get('secret'))
    if status == 'wait':
        return JsonResponse({'wait': True}, status=202)
    if status == 'gone':
        return JsonResponse({'error': 'Вход отменён или код устарел'}, status=410)
    return JsonResponse({'token': entry['token'], 'username': entry['username'], 'name': entry['display']})


@manager_page
def app_allow(request, code):
    key, entry = logic.app_login_by_code(code)
    done = ''
    if request.method == 'POST' and entry is not None:
        allow = 'allow' in request.POST
        logic.decide_app_login(key, entry, request.profile, allow)
        done = 'allowed' if allow else 'denied'
    return render(request, 'computers/app_allow.html', {
        'title': _('Вход в «Олимп Класс»'), 'code': code, 'entry': entry, 'done': done,
    })


@manager_page
@require_GET
def app_me(request):
    return JsonResponse({'username': request.user.username, 'name': request.profile.display_name,
                         'code': logic.code_for(request.profile), 'developer': roles.is_developer(request.user)})


@manager_page
@require_POST
def app_logout(request):
    record = getattr(request, 'pc_app_token', None)
    if record is not None:
        PcAppToken.objects.filter(id=record.id).delete()
    return JsonResponse({'ok': True})
