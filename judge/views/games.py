"""The "Games" section: the PyLand levels, the workshop and the gallery of projects.

Programs run only in the browser. The server keeps them as text of limited size and never executes them.
"""
import base64
import json

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import get_language, gettext as _, gettext_lazy
from django.views.decorators.http import require_POST

from judge.models import PyLandProgress, PyLandProject
from judge.utils import achievements, cosmos_busy, pyland, study
from judge.views import cosmos as cosmos_views, hanoi as hanoi_views

MAX_CODE = 8000
MAX_BODY = 60000
MAX_PROJECTS = 100
NEW_PROJECTS_PER_DAY = 20
SAVES_PER_MINUTE = 60
SAVE_PAUSE = 2  # seconds between two saves of one user
PAGE_SIZE = 24
HEROES = ('cat', 'camel', 'car', 'robot')
BACKGROUNDS = ('meadow', 'desert', 'mountains', 'space', 'sea', 'night')


def closed(request):
    return study.check_open(request, 'games', _('Игры'))


def sharing_closed(request):
    """Other people's programs stay closed while the user takes part in a contest."""
    if study.in_contest(request):
        return study.closed_page(request, _('Игры'), _('Во время соревнования проекты недоступны.'))
    return closed(request)


def is_moderator(request):
    return study.is_study_admin(request.user) or (request.user.is_authenticated and request.profile.is_teacher)


def localized(pair):
    return pair['ky'] if get_language().startswith('ky') else pair['ru']


def stars_of(request):
    if not request.user.is_authenticated:
        return {}
    return dict(PyLandProgress.objects.filter(profile=request.profile).values_list('level', 'stars'))


def world_cards(stars):
    cards = []
    for world in pyland.WORLDS:
        levels = [{'id': item['id'], 'number': item['id'].split('-')[1], 'title': localized(item['title']),
                   'stars': stars.get(item['id'], 0)} for item in pyland.levels_of(world['number'])]
        cards.append({'number': world['number'], 'title': localized(world['title']),
                      'about': localized(world['about']), 'color': world['color'], 'icon': world['icon'],
                      'levels': levels, 'done': sum(1 for item in levels if item['stars'])})
    return cards


def totals(stars):
    known = [value for key, value in stars.items() if key in pyland.BY_ID]
    return {'done': len(known), 'levels': len(pyland.LEVELS), 'stars': sum(known), 'max_stars': 3 * len(pyland.LEVELS)}


def next_level(stars):
    for item in pyland.LEVELS:
        if item['id'] not in stars:
            return item['id']
    return pyland.LEVELS[0]['id']


def pyland_card(request, busy):
    stars = stars_of(request)
    found = totals(stars)
    return {'done': found['done'], 'total': found['levels'], 'stars': found['stars'],
            'play': reverse('pyland_level', args=[next_level(stars)]),
            'local': '' if request.user.is_authenticated else 'pyland:0:stars'}


def cosmos_card(request, busy):
    stars = cosmos_views.stars_of(request, busy)
    found = cosmos_views.totals(stars)
    following = cosmos_views.next_mission(stars)
    signed = request.user.is_authenticated
    return {'done': found['done'], 'total': found['missions'], 'stars': found['stars'],
            'play': reverse('cosmos_mission', args=[following]) if following else reverse('cosmos'),
            'local': 'cosmos:stars:%d' % (request.profile.id if signed else 0) if busy or not signed else ''}


def hanoi_card(request, busy):
    results = hanoi_views.results_of(request, busy)
    found = hanoi_views.totals(results)
    return {'done': found['done'], 'total': found['levels'], 'stars': found['stars'],
            'play': reverse('hanoi_level', args=[hanoi_views.next_level(results)]),
            'local': hanoi_views.local_key(request, busy)}


# The cards of the hub, in their order. A new game adds one entry here and a picture of 320x200 in
# resources/games/previews/<key>.svg; the hub and its grid need nothing else.
GAMES = (
    {'key': 'pyland', 'title': gettext_lazy('ПитонЛенд'),
     'about': gettext_lazy('Управляй героями настоящим Python: от блоков до своего кода.'),
     'unit': gettext_lazy('Уровни:'), 'progress': pyland_card, 'map': (gettext_lazy('Карта миров'), 'pyland'),
     'more': ((gettext_lazy('Мастерская'), 'pyland_workshop'), (gettext_lazy('Галерея'), 'pyland_gallery'))},
    {'key': 'cosmos', 'title': gettext_lazy('Код Вселенной'),
     'about': gettext_lazy('Вселенная живёт по формулам. Напиши их.'),
     'unit': gettext_lazy('Миссии:'), 'progress': cosmos_card, 'map': (gettext_lazy('Миссии'), 'cosmos'),
     'more': ((gettext_lazy('Обзор'), 'cosmos_view'), (gettext_lazy('Лаборатория'), 'cosmos_lab'),
              (gettext_lazy('Галерея'), 'cosmos_gallery'))},
    {'key': 'hanoi', 'title': gettext_lazy('Ханойская башня'),
     'about': gettext_lazy('Переложи башню руками или кодом на Python.'),
     'unit': gettext_lazy('Уровни:'), 'progress': hanoi_card, 'map': (gettext_lazy('Уровни'), 'hanoi'), 'more': ()},
)


def game_cards(request):
    busy = cosmos_busy.olympiad_running()
    cards = []
    for game in GAMES:
        found = game['progress'](request, busy)
        total = max(found['total'], 1)
        label, name = game['map']
        cards.append(dict(found, key=game['key'], title=game['title'], about=game['about'], unit=game['unit'],
                          home=reverse(name), map_label=label, preview='games/previews/%s.svg' % game['key'],
                          more=[(text, reverse(page)) for text, page in game['more']],
                          percent=min(100, round(100 * found['done'] / total)), max_stars=3 * found['total']))
    return cards


def hub(request):
    blocked = closed(request)
    if blocked:
        return blocked
    return render(request, 'games/hub.html', {'title': _('Игры'), 'games': game_cards(request)})


def pyland_map(request):
    blocked = closed(request)
    if blocked:
        return blocked
    stars = stars_of(request)
    return render(request, 'games/map.html', {
        'title': _('ПитонЛенд'), 'worlds': world_cards(stars), 'totals': totals(stars),
        'continue_id': next_level(stars),
    })


def level_data(item):
    """What the page of a level needs, in the language of the visitor."""
    return {
        'id': item['id'], 'check': item['check'], 'scene': item['scene'], 'variants': item.get('variants'),
        'blocks': item['blocks'], 'view': item['view'], 'start': item['start'], 'require': item['require'],
        'forbid': item['forbid'], 'par': item.get('par'), 'hints': [localized(hint) for hint in item['hints']],
        # Not a secret (the check runs in the browser), only not readable at a glance.
        'solution': base64.b64encode(item['solution'].encode()).decode(),
    }


def page_base(request):
    signed = request.user.is_authenticated
    return {'signedIn': signed, 'user': request.profile.id if signed else 0, 'mapUrl': reverse('pyland')}


def level(request, level_id):
    blocked = closed(request)
    if blocked:
        return blocked
    item = pyland.BY_ID.get(level_id)
    if item is None:
        raise Http404()
    progress = None
    if request.user.is_authenticated:
        progress = PyLandProgress.objects.filter(profile=request.profile, level=level_id).first()
    following = pyland.next_id(level_id)
    data = dict(page_base(request), level=level_data(item), saved=progress.code if progress else '',
                stars=progress.stars if progress else 0,
                next=reverse('pyland_level', args=[following]) if following else None,
                saveUrl=reverse('pyland_progress') if request.user.is_authenticated else None)
    world = pyland.WORLDS[item['world'] - 1]
    return render(request, 'games/play.html', {
        'title': '%s %s' % (level_id, localized(item['title'])), 'data': data, 'level': item,
        'level_title': localized(item['title']), 'goal': localized(item['goal']),
        'world_title': localized(world['title']), 'world_number': world['number'], 'project': None,
    })


def version_of(project):
    return int(project.updated.timestamp() * 1000)


def project_data(request, project):
    mine = project is not None and request.user.is_authenticated and project.author_id == request.profile.id
    if project is None:
        return {'key': '', 'title': '', 'code': '', 'hero': 'cat', 'background': 'meadow', 'mine': True,
                'public': False, 'hidden': False, 'version': 0}
    return {'key': project.key, 'title': project.title, 'code': project.code, 'hero': project.hero,
            'background': project.background, 'mine': mine, 'public': project.is_public, 'hidden': project.is_hidden,
            'version': version_of(project)}


def workshop_page(request, project):
    info = project_data(request, project)
    signed = request.user.is_authenticated
    contest = study.in_contest(request)
    moderator = bool(project) and is_moderator(request)
    data = dict(page_base(request), level=None, project=info,
                readOnly=not info['mine'],
                saveUrl=reverse('pyland_save') if signed and not contest else None,
                projectUrl=reverse('pyland_project', args=['KEY']), myUrl=reverse('pyland_my'),
                moderateUrl=reverse('pyland_moderate', args=[project.key]) if moderator else None,
                deleteUrl=reverse('pyland_delete', args=[project.key]) if project and info['mine'] else None)
    return render(request, 'games/play.html', {
        'title': project.title if project else _('Мастерская'), 'data': data, 'level': None, 'project': project,
        'info': info, 'moderator': moderator, 'can_save': signed and not contest,
    })


def workshop(request):
    blocked = closed(request)
    if blocked:
        return blocked
    return workshop_page(request, None)


def project(request, key):
    blocked = sharing_closed(request)
    if blocked:
        return blocked
    item = get_object_or_404(PyLandProject.objects.select_related('author__user'), key=key, is_deleted=False)
    owner = request.user.is_authenticated and item.author_id == request.profile.id
    if item.is_hidden and not owner and not is_moderator(request):
        raise Http404()
    return workshop_page(request, item)


def project_list(request, queryset, title, mine=False):
    page = Paginator(queryset.select_related('author__user'), PAGE_SIZE).get_page(request.GET.get('page'))
    return render(request, 'games/list.html', {
        'title': title, 'page_obj': page, 'mine': mine, 'moderator': is_moderator(request),
    })


def gallery(request):
    blocked = sharing_closed(request)
    if blocked:
        return blocked
    projects = PyLandProject.objects.filter(is_public=True, is_deleted=False)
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
    projects = PyLandProject.objects.filter(author=request.profile, is_deleted=False)
    return project_list(request, projects, _('Мои проекты'), mine=True)


# ---------------------------------------------------------------- saving


def error(message, status=400):
    return JsonResponse({'ok': False, 'error': message}, status=status)


def read_body(request):
    """The JSON object of a request, or None."""
    if len(request.body) > MAX_BODY:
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


def too_often(request, what):
    """One save of the same thing in a couple of seconds; other levels and projects do not wait.
    A cap for the minute stops a script that invents new things to save."""
    if not cache.add('pyland:save:%d:%s' % (request.profile.id, what), 1, SAVE_PAUSE):
        return True
    counter = 'pyland:rate:%d' % request.profile.id
    cache.add(counter, 0, 60)
    try:
        return cache.incr(counter) > SAVES_PER_MINUTE
    except ValueError:  # expired between the two calls
        return False


@login_required
@require_POST
def save_progress(request):
    if closed(request):
        return error(_('Раздел закрыт'), 403)
    data = read_body(request)
    if data is None:
        return error(_('Неверный запрос'))
    level_id, stars = data.get('level'), data.get('stars')
    code = clean_text(data.get('code'), MAX_CODE)
    if not isinstance(level_id, str) or level_id not in pyland.BY_ID or type(stars) is not int or \
            not 1 <= stars <= 3 or code is None or not code.strip():
        return error(_('Неверный запрос'))
    if too_often(request, level_id):
        return error(_('Слишком часто. Подождите пару секунд.'), 429)
    progress, created = PyLandProgress.objects.get_or_create(
        profile=request.profile, level=level_id, defaults={'stars': stars, 'code': code})
    if not created:
        # The saved solution is the best one: a longer rewrite does not replace it.
        PyLandProgress.objects.filter(pk=progress.pk, stars__lte=stars) \
            .update(stars=stars, code=code, updated=timezone.now())
    achievements.forget(request.profile.id)
    return JsonResponse({'ok': True})


def may_create(profile):
    """Why another project cannot be created, or None."""
    own = PyLandProject.objects.filter(author=profile)
    if own.filter(is_deleted=False).count() >= MAX_PROJECTS:
        return _('Слишком много проектов. Удалите ненужные.')
    day_ago = timezone.now() - timezone.timedelta(days=1)
    if own.filter(created__gte=day_ago).count() >= NEW_PROJECTS_PER_DAY:
        return _('Сегодня создано слишком много проектов. Попробуйте завтра.')
    return None


@login_required
@require_POST
def save_project(request):
    if closed(request) or study.in_contest(request):
        return error(_('Раздел закрыт'), 403)
    data = read_body(request)
    if data is None:
        return error(_('Неверный запрос'))
    code = clean_text(data.get('code'), MAX_CODE)
    if code is None:
        return error(_('Программа слишком длинная.'))
    title = clean_text(data.get('title') or '', 200)
    hero, background, key = data.get('hero'), data.get('background'), data.get('key') or ''
    if title is None or hero not in HEROES or background not in BACKGROUNDS or not isinstance(key, str):
        return error(_('Неверный запрос'))
    if too_often(request, 'p' + key[:12]):
        return error(_('Слишком часто. Подождите пару секунд.'), 429)
    fields = {
        'title': ' '.join(title.split())[:60] or _('Без названия'), 'code': code, 'hero': hero,
        'background': background,
        # Muted users keep their projects to themselves.
        'is_public': bool(data.get('public')) and not request.profile.mute,
    }
    with transaction.atomic():
        if key:
            item = PyLandProject.objects.select_for_update() \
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
            item = PyLandProject.objects.create(author=request.profile, **fields)
    return JsonResponse({'ok': True, 'key': item.key, 'version': version_of(item)})


@login_required
@require_POST
def delete_project(request, key):
    """Hides a project of one's own for good; the row stays in the database."""
    item = get_object_or_404(PyLandProject, key=key, author=request.profile, is_deleted=False)
    item.is_deleted = True
    item.save(update_fields=['is_deleted', 'updated'])
    return JsonResponse({'ok': True})


@login_required
@require_POST
def moderate_project(request, key):
    """Teachers and administrators hide or show a project."""
    if not is_moderator(request):
        return error(_('Нет доступа'), 403)
    data = read_body(request)
    if data is None or not isinstance(data.get('hidden'), bool):
        return error(_('Неверный запрос'))
    item = get_object_or_404(PyLandProject, key=key, is_deleted=False)
    PyLandProject.objects.filter(pk=item.pk).update(is_hidden=data['hidden'])
    return JsonResponse({'ok': True})
