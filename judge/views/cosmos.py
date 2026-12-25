"""The game «Код Вселенной»: the map of missions, the 3D pages, the laboratory and the gallery of projects.

Programs run only in the browser. The server keeps them as text of limited size and never executes them.
While an olympiad runs (judge.utils.cosmos_busy) the game writes nothing and reads no progress: the browser keeps
its data and sends it when the server is free again.
"""
import base64
import functools
import json

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import get_language, gettext as _
from django.views.decorators.http import require_POST

from judge.models import CosmosExplored, CosmosProgress, CosmosProject
from judge.utils import achievements, cosmos, cosmos_busy, study

MAX_CODE = 8000
MAX_PROJECT_BODY = 60000
MAX_PROGRESS_BODY = 1300000
MAX_EXPLORED_BODY = 400000
MAX_ITEMS = 50
MAX_PROJECTS = 100
NEW_PROJECTS_PER_DAY = 20
SAVES_PER_MINUTE = 60
SAVE_PAUSE = 2  # seconds between two saves of the same thing by one user
EXPLORED_PAUSE = 10
MAX_OBJECTS = 2000
MAX_NAME = 80
MAX_VIEW = 600  # characters of the camera place in JSON
PAGE_SIZE = 24


def closed(request):
    return study.check_open(request, 'games', _('Игры'))


def sharing_closed(request):
    """Other people's programs stay closed while the user takes part in a contest."""
    if study.in_contest(request):
        return study.closed_page(request, _('Код Вселенной'), _('Во время соревнования проекты недоступны.'))
    return closed(request)


def is_moderator(request):
    return study.is_study_admin(request.user) or (request.user.is_authenticated and request.profile.is_teacher)


def is_ky():
    return (get_language() or '').startswith('ky')


def localized(pair):
    return pair['ky'] if is_ky() else pair['ru']


def stars_of(request, busy):
    """The user's stars by mission; nothing is read while an olympiad runs."""
    if busy or not request.user.is_authenticated:
        return {}
    return dict(CosmosProgress.objects.filter(profile=request.profile).values_list('mission', 'stars'))


def levels_data():
    return [{'number': item['number'], 'key': item['key'], 'title': localized(item['title']),
             'about': localized(item['about']), 'real': localized(item['real']), 'color': item['color'],
             'icon': item['icon']} for item in cosmos.LEVELS]


def level_cards(stars):
    cards = []
    for item in levels_data():
        missions = [{'id': mission['id'], 'number': mission['id'].split('-')[1],
                     'title': localized(mission['title']), 'stars': stars.get(mission['id'], 0)}
                    for mission in cosmos.missions_of(item['number'])]
        cards.append(dict(item, missions=missions, done=sum(1 for mission in missions if mission['stars'])))
    return cards


def totals(stars):
    known = [value for key, value in stars.items() if key in cosmos.BY_ID]
    count = len(cosmos.MISSIONS)
    return {'done': len(known), 'missions': count, 'stars': sum(known), 'max_stars': 3 * count}


def next_mission(stars):
    for item in cosmos.MISSIONS:
        if item['id'] not in stars:
            return item['id']
    return cosmos.MISSIONS[0]['id'] if cosmos.MISSIONS else None


def cosmos_map(request):
    blocked = closed(request)
    if blocked:
        return blocked
    busy = cosmos_busy.olympiad_running()
    stars = stars_of(request, busy)
    signed = request.user.is_authenticated
    return render(request, 'games/cosmos/map.html', {
        'title': _('Код Вселенной'), 'levels': level_cards(stars), 'totals': totals(stars),
        'continue_id': next_mission(stars), 'busy': busy,
        # Guests and everybody while the server is busy: the browser fills in the stars it keeps.
        'local_stars': 'cosmos:stars:%d' % (request.profile.id if signed else 0) if busy or not signed else '',
    })


# ---------------------------------------------------------------- the 3D pages


def mission_data(item):
    """What the page of a mission needs, in the language of the visitor."""
    return {
        'id': item['id'], 'level': item['level'], 'title': localized(item['title']), 'goal': localized(item['goal']),
        'hints': [localized(hint) for hint in item['hints']], 'check': item['check'], 'scene': item['scene'],
        'variants': item.get('variants'), 'start': item['start'], 'require': item['require'],
        'forbid': item['forbid'], 'par': item.get('par'), 'tol': item.get('tol'), 'steps': item.get('steps'),
        # Not a secret (the check runs in the browser), only not readable at a glance.
        'solution': base64.b64encode(item['solution'].encode()).decode(),
    }


def version_of(project):
    return int(project.updated.timestamp() * 1000)


def project_data(request, project, level=1):
    if project is None:
        return {'key': '', 'title': '', 'code': '', 'level': level, 'mine': True, 'public': False, 'hidden': False,
                'version': 0}
    mine = request.user.is_authenticated and project.author_id == request.profile.id
    return {'key': project.key, 'title': project.title, 'code': project.code, 'level': project.level, 'mine': mine,
            'public': project.is_public, 'hidden': project.is_hidden, 'version': version_of(project)}


def page_data(request, mode, busy, mission=None, project=None, info=None):
    signed = request.user.is_authenticated
    contest = study.in_contest(request)
    explored, last_view = [], None
    if signed and not busy:
        row = CosmosExplored.objects.filter(profile=request.profile).values_list('names', 'view').first()
        if row:
            explored, last_view = row[0] or [], row[1] or None
    moderator = project is not None and is_moderator(request)
    mine = info['mine'] if info else False
    return {
        'mode': mode, 'signedIn': signed, 'user': request.profile.id if signed else 0, 'busy': busy,
        'lang': 'ky' if is_ky() else 'ru',
        'urls': {
            'map': reverse('cosmos'), 'view': reverse('cosmos_view'), 'lab': reverse('cosmos_lab'),
            'gallery': reverse('cosmos_gallery'), 'my': reverse('cosmos_my'),
            'progress': reverse('cosmos_progress') if signed else None,
            'save': reverse('cosmos_save') if signed and not contest else None,
            'explored': reverse('cosmos_explored') if signed else None,
            'project': reverse('cosmos_project', args=['KEY']),
            'moderate': reverse('cosmos_moderate', args=[project.key]) if moderator else None,
            'delete': reverse('cosmos_delete', args=[project.key]) if project is not None and mine else None,
            'login': '%s?%s' % (reverse('auth_login'), urlencode({'next': request.get_full_path()})),
        },
        'explored': explored, 'lastView': last_view, 'mission': mission_data(mission) if mission else None,
        'saved': '', 'stars': 0, 'next': None, 'project': info,
        'readOnly': bool(info) and not mine, 'moderator': moderator,
        'canSave': signed and not contest, 'levels': levels_data(),
    }


def render_play(request, title, data, **context):
    context.update({'title': title, 'data': data, 'mode': data['mode'], 'busy': data['busy']})
    return render(request, 'games/cosmos/play.html', context)


def view(request):
    blocked = closed(request)
    if blocked:
        return blocked
    data = page_data(request, 'view', cosmos_busy.olympiad_running())
    return render_play(request, _('Обзор'), data, mission=None, project=None)


def mission(request, mission_id):
    blocked = closed(request)
    if blocked:
        return blocked
    item = cosmos.BY_ID.get(mission_id)
    if item is None:
        raise Http404()
    busy = cosmos_busy.olympiad_running()
    data = page_data(request, 'mission', busy, mission=item)
    if request.user.is_authenticated and not busy:
        progress = CosmosProgress.objects.filter(profile=request.profile, mission=mission_id) \
            .values_list('code', 'stars').first()
        if progress:
            data['saved'], data['stars'] = progress
    following = cosmos.next_id(mission_id)
    data['next'] = reverse('cosmos_mission', args=[following]) if following else None
    level = cosmos.LEVELS[item['level'] - 1]
    return render_play(request, '%s %s' % (mission_id, localized(item['title'])), data, mission=item,
                       mission_title=localized(item['title']), goal=localized(item['goal']),
                       level_title=localized(level['title']), level_number=level['number'], project=None)


def lab_page(request, project):
    try:
        level = int(request.GET.get('level', 1))
    except (TypeError, ValueError):
        level = 1
    info = project_data(request, project, level if 1 <= level <= len(cosmos.LEVELS) else 1)
    data = page_data(request, 'lab', cosmos_busy.olympiad_running(), project=project, info=info)
    return render_play(request, project.title if project else _('Лаборатория'), data, mission=None,
                       project=project, info=info, moderator=data['moderator'], can_save=data['canSave'])


def lab(request):
    blocked = closed(request)
    if blocked:
        return blocked
    return lab_page(request, None)


def project(request, key):
    blocked = sharing_closed(request)
    if blocked:
        return blocked
    item = get_object_or_404(CosmosProject.objects.select_related('author__user'), key=key, is_deleted=False)
    owner = request.user.is_authenticated and item.author_id == request.profile.id
    if item.is_hidden and not owner and not is_moderator(request):
        raise Http404()
    return lab_page(request, item)


def project_list(request, queryset, title, mine=False):
    page = Paginator(queryset.select_related('author__user'), PAGE_SIZE).get_page(request.GET.get('page'))
    levels = {item['number']: item for item in levels_data()}
    for item in page.object_list:
        item.level_info = levels.get(item.level) or levels[1]
    return render(request, 'games/cosmos/list.html', {
        'title': title, 'page_obj': page, 'mine': mine, 'moderator': is_moderator(request),
    })


def gallery(request):
    blocked = sharing_closed(request)
    if blocked:
        return blocked
    projects = CosmosProject.objects.filter(is_public=True, is_deleted=False)
    if not is_moderator(request):
        visible = Q(is_hidden=False)
        if request.user.is_authenticated:
            visible |= Q(author=request.profile)
        projects = projects.filter(visible)
    return project_list(request, projects, _('Галерея проектов'))


@login_required
def my_projects(request):
    blocked = closed(request)
    if blocked:
        return blocked
    projects = CosmosProject.objects.filter(author=request.profile, is_deleted=False)
    return project_list(request, projects, _('Мои проекты'), mine=True)


# ---------------------------------------------------------------- saving


def error(message, status=400):
    return JsonResponse({'ok': False, 'error': message}, status=status)


def busy_reply():
    response = JsonResponse({'ok': False, 'busy': True}, status=503)
    response['Retry-After'] = str(cosmos_busy.RETRY_AFTER)
    return response


def unless_busy(view_func):
    """While an olympiad runs a write answers at once and touches no table; the browser sends it again later."""
    @functools.wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if cosmos_busy.olympiad_running():
            return busy_reply()
        return view_func(request, *args, **kwargs)
    return wrapper


def read_body(request, limit):
    """The JSON object of a request, or None."""
    if len(request.body) > limit:
        return None
    try:
        data = json.loads(request.body or b'{}')
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def clean_text(value, limit):
    """A string the database accepts (no NUL, no lone surrogates), or None when it is not usable."""
    if not isinstance(value, str) or len(value) > limit:
        return None
    return value.replace('\x00', '').encode('utf-8', 'ignore').decode('utf-8')


def count_saves(request, amount=1):
    """A cap for the minute stops a script that invents new things to save."""
    counter = 'cosmos:rate:%d' % request.profile.id
    cache.add(counter, 0, 60)
    try:
        return cache.incr(counter, amount) > SAVES_PER_MINUTE
    except ValueError:  # expired between the two calls
        return False


def just_saved(request, what, seconds=SAVE_PAUSE):
    """One save of the same thing in a couple of seconds; other missions and projects do not wait."""
    return not cache.add('cosmos:save:%d:%s' % (request.profile.id, what), 1, seconds)


def progress_item(value):
    """(mission, stars, code) of a valid item, or None."""
    if not isinstance(value, dict):
        return None
    mission_id, stars = value.get('mission'), value.get('stars')
    code = clean_text(value.get('code'), MAX_CODE)
    if not isinstance(mission_id, str) or mission_id not in cosmos.BY_ID or type(stars) is not int or \
            not 1 <= stars <= 3 or code is None or not code.strip():
        return None
    return mission_id, stars, code


@require_POST
@unless_busy
@login_required
def save_progress(request):
    """Passed missions, one (`mission`, `stars`, `code`) or a batch `items` the browser kept while it was offline."""
    if closed(request):
        return error(_('Раздел закрыт'), 403)
    data = read_body(request, MAX_PROGRESS_BODY)
    if data is None:
        return error(_('Неверный запрос'))
    raw = data['items'] if 'items' in data else [data]
    if not isinstance(raw, list) or not raw or len(raw) > MAX_ITEMS:
        return error(_('Неверный запрос'))
    best, rejected = {}, []
    for index, value in enumerate(raw):
        item = progress_item(value)
        if item is None:
            rejected.append(index)
        elif item[0] not in best or best[item[0]][0] <= item[1]:
            best[item[0]] = item[1:]
    if not best:
        return error(_('Неверный запрос'))
    fresh = {key: value for key, value in best.items() if not just_saved(request, key)}
    if not fresh:
        return error(_('Слишком часто. Подождите пару секунд.'), 429)
    if count_saves(request, len(fresh)):
        return error(_('Слишком часто. Подождите пару секунд.'), 429)
    profile = request.profile
    have = dict(CosmosProgress.objects.filter(profile=profile, mission__in=list(fresh))
                .values_list('mission', 'stars'))
    now = timezone.now()
    for mission_id, (stars, code) in fresh.items():
        if mission_id not in have:
            try:
                with transaction.atomic():
                    CosmosProgress.objects.create(profile=profile, mission=mission_id, stars=stars, code=code)
                continue
            except IntegrityError:  # saved by another request just now
                pass
        # The saved solution is the best one: a weaker rewrite does not replace it.
        CosmosProgress.objects.filter(profile=profile, mission=mission_id, stars__lte=stars) \
            .update(stars=stars, code=code, updated=now)
    achievements.forget(profile.id)
    return JsonResponse({'ok': True, 'saved': sorted(fresh), 'skipped': sorted(set(best) - set(fresh)),
                         'rejected': rejected})


def clean_view(value):
    """The last place of the camera: a small JSON object, or None."""
    if not isinstance(value, dict):
        return None
    try:
        text = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return None
    return value if len(text) <= MAX_VIEW else None


@require_POST
@unless_busy
@login_required
def save_explored(request):
    """Names of the objects the user has looked at (merged, at most 2000) and the last place of the camera."""
    if closed(request):
        return error(_('Раздел закрыт'), 403)
    data = read_body(request, MAX_EXPLORED_BODY)
    if data is None:
        return error(_('Неверный запрос'))
    names, place = data.get('objects', []), data.get('view')
    if not isinstance(names, list) or len(names) > MAX_OBJECTS or (place is not None and clean_view(place) is None):
        return error(_('Неверный запрос'))
    clean = []
    for name in names:
        name = clean_text(name, MAX_NAME * 4)
        name = ' '.join(name.split()) if name else ''
        if name and len(name) <= MAX_NAME:
            clean.append(name)
    if just_saved(request, 'explored', EXPLORED_PAUSE):
        return error(_('Слишком часто. Подождите пару секунд.'), 429)
    with transaction.atomic():
        row, _created = CosmosExplored.objects.select_for_update().get_or_create(profile=request.profile)
        known = list(row.names or [])
        seen = set(known)
        for name in clean:
            if len(known) >= MAX_OBJECTS:
                break
            if name not in seen:
                seen.add(name)
                known.append(name)
        added = len(known) - len(row.names or [])
        fields = []
        if added:
            row.names = known
            fields.append('names')
        if place is not None:
            row.view = place
            fields.append('view')
        if fields:
            row.save(update_fields=fields + ['updated'])
    if added:
        achievements.forget(request.profile.id)
    return JsonResponse({'ok': True, 'count': len(known), 'added': added})


def may_create(profile):
    """Why another project cannot be created, or None."""
    own = CosmosProject.objects.filter(author=profile)
    if own.filter(is_deleted=False).count() >= MAX_PROJECTS:
        return _('Слишком много проектов. Удалите ненужные.')
    day_ago = timezone.now() - timezone.timedelta(days=1)
    if own.filter(created__gte=day_ago).count() >= NEW_PROJECTS_PER_DAY:
        return _('Сегодня создано слишком много проектов. Попробуйте завтра.')
    return None


@require_POST
@unless_busy
@login_required
def save_project(request):
    if closed(request) or study.in_contest(request):
        return error(_('Раздел закрыт'), 403)
    data = read_body(request, MAX_PROJECT_BODY)
    if data is None:
        return error(_('Неверный запрос'))
    code = clean_text(data.get('code'), MAX_CODE)
    if code is None:
        return error(_('Программа слишком длинная.'))
    title = clean_text(data.get('title') or '', 200)
    level, key = data.get('level', 1), data.get('key') or ''
    if title is None or type(level) is not int or not 1 <= level <= len(cosmos.LEVELS) or not isinstance(key, str):
        return error(_('Неверный запрос'))
    if just_saved(request, 'p' + key[:12]) or count_saves(request):
        return error(_('Слишком часто. Подождите пару секунд.'), 429)
    fields = {
        'title': ' '.join(title.split())[:60] or _('Без названия'), 'code': code, 'level': level,
        # Muted users keep their projects to themselves.
        'is_public': bool(data.get('public')) and not request.profile.mute,
    }
    with transaction.atomic():
        if key:
            item = CosmosProject.objects.select_for_update() \
                .filter(key=key[:12], author=request.profile, is_deleted=False).first()
            if item is None:
                return error(_('Проект не найден'), 404)
            for name, value in fields.items():
                setattr(item, name, value)
            item.save(update_fields=list(fields) + ['updated'])
        else:
            reason = may_create(request.profile)
            if reason:
                return error(reason, 429)
            item = CosmosProject.objects.create(author=request.profile, **fields)
    return JsonResponse({'ok': True, 'key': item.key, 'version': version_of(item)})


@require_POST
@unless_busy
@login_required
def delete_project(request, key):
    """Hides a project of one's own for good; the row stays in the database."""
    item = get_object_or_404(CosmosProject, key=key, author=request.profile, is_deleted=False)
    item.is_deleted = True
    item.save(update_fields=['is_deleted', 'updated'])
    return JsonResponse({'ok': True})


@require_POST
@unless_busy
@login_required
def moderate_project(request, key):
    """Teachers and administrators hide or show a project."""
    if not is_moderator(request):
        return error(_('Нет доступа'), 403)
    data = read_body(request, MAX_PROJECT_BODY)
    if data is None or not isinstance(data.get('hidden'), bool):
        return error(_('Неверный запрос'))
    item = get_object_or_404(CosmosProject, key=key, is_deleted=False)
    CosmosProject.objects.filter(pk=item.pk).update(is_hidden=data['hidden'])
    return JsonResponse({'ok': True})
