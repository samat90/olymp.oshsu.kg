"""The game «Ханойская башня»: the map of levels, a level, saving the results.

Everything is played and checked in the browser (resources/games/hanoi/core.js); the server keeps the best result
of each level. A result is accepted only with at least the fewest moves of the level, and its stars never exceed
what those moves give. While an olympiad runs (judge.utils.cosmos_busy) nothing is written and no progress is read:
the browser keeps its results and sends them later.
"""
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import get_language, gettext as _
from django.views.decorators.http import require_POST

from judge.models import HanoiProgress
from judge.utils import achievements, cosmos_busy, hanoi, study
from judge.views.cosmos import clean_text, count_saves, error, just_saved, read_body, unless_busy

MAX_CODE = 8000
MAX_BODY = 600000
MAX_ITEMS = 40
MAX_MOVES = 20000


def closed(request):
    return study.check_open(request, 'games', _('Игры'))


def localized(pair):
    return pair[1] if (get_language() or '').startswith('ky') else pair[0]


def results_of(request, busy):
    """{level: (stars, moves)} of the user; nothing is read while an olympiad runs."""
    if busy or not request.user.is_authenticated:
        return {}
    rows = HanoiProgress.objects.filter(profile=request.profile).values_list('level', 'stars', 'moves')
    return {level: (stars, moves) for level, stars, moves in rows if level in hanoi.BY_ID}


def totals(results):
    return {'done': len(results), 'levels': len(hanoi.LEVELS), 'stars': sum(item[0] for item in results.values()),
            'max_stars': 3 * len(hanoi.LEVELS)}


def next_level(results):
    for item in hanoi.LEVELS:
        if item['id'] not in results:
            return item['id']
    return hanoi.LEVELS[0]['id']


def variant_cards(results):
    cards = []
    for variant in hanoi.VARIANTS:
        levels = [{'id': item['id'], 'n': item['n'], 'par': item['par'],
                   'stars': results.get(item['id'], (0, 0))[0]} for item in hanoi.levels_of(variant['key'])]
        cards.append({'key': variant['key'], 'title': localized(variant['title']), 'rule': localized(variant['rule']),
                      'color': variant['color'], 'icon': variant['icon'], 'levels': levels,
                      'done': sum(1 for item in levels if item['stars'])})
    return cards


def local_key(request, busy):
    """Guests, and everybody while the server is busy: the browser fills in the stars it keeps."""
    signed = request.user.is_authenticated
    return 'hanoi:stars:%d' % (request.profile.id if signed else 0) if busy or not signed else ''


def hanoi_map(request):
    blocked = closed(request)
    if blocked:
        return blocked
    busy = cosmos_busy.olympiad_running()
    results = results_of(request, busy)
    return render(request, 'games/hanoi/map.html', {
        'title': _('Ханойская башня'), 'variants': variant_cards(results), 'totals': totals(results),
        'continue_id': next_level(results), 'busy': busy, 'local_stars': local_key(request, busy),
    })


def level(request, level_id):
    blocked = closed(request)
    if blocked:
        return blocked
    item = hanoi.BY_ID.get(level_id)
    if item is None:
        raise Http404()
    busy = cosmos_busy.olympiad_running()
    signed = request.user.is_authenticated
    saved = None
    if signed and not busy:
        saved = HanoiProgress.objects.filter(profile=request.profile, level=level_id) \
            .values_list('stars', 'moves', 'code').first()
    variant = hanoi.BY_KEY[item['variant']]
    following = hanoi.next_id(level_id)
    data = {
        'level': {'id': item['id'], 'variant': item['variant'], 'n': item['n'], 'rods': item['rods'],
                  'start': item['start'], 'par': item['par']},
        'signedIn': signed, 'user': request.profile.id if signed else 0, 'busy': busy,
        'lang': 'ky' if (get_language() or '').startswith('ky') else 'ru',
        'stars': saved[0] if saved else 0, 'moves': saved[1] if saved else 0, 'saved': saved[2] if saved else '',
        'next': reverse('hanoi_level', args=[following]) if following else None, 'map': reverse('hanoi'),
        'saveUrl': reverse('hanoi_progress') if signed else None,
    }
    title = '%s · %d' % (localized(variant['title']), item['n'])
    return render(request, 'games/hanoi/play.html', {
        'title': title, 'data': data, 'level': item, 'variant_title': localized(variant['title']),
        'rule': localized(variant['rule']), 'color': variant['color'],
    })


def progress_item(value):
    """(level, stars, moves, code) of a valid result, or None."""
    if not isinstance(value, dict):
        return None
    level_id, stars, moves = value.get('level'), value.get('stars'), value.get('moves')
    code = clean_text(value.get('code', ''), MAX_CODE)
    item = hanoi.BY_ID.get(level_id) if isinstance(level_id, str) else None
    if item is None or type(stars) is not int or type(moves) is not int or code is None or \
            not 1 <= stars <= 3 or not item['par'] <= moves <= MAX_MOVES:
        return None
    return level_id, min(stars, hanoi.stars_for(moves, item['par'])), moves, code


def better(new, old):
    """A result replaces the stored one when it has more stars, or as many in fewer moves."""
    return old is None or new[0] > old[0] or (new[0] == old[0] and new[1] < old[1])


@require_POST
@unless_busy
@login_required
def save_progress(request):
    """Passed levels: one (`level`, `stars`, `moves`, `code`) or a batch `items` kept by the browser."""
    if closed(request):
        return error(_('Раздел закрыт'), 403)
    data = read_body(request, MAX_BODY)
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
        elif better(item[1:3], best.get(item[0])):
            best[item[0]] = item[1:]
    if not best:
        return error(_('Неверный запрос'))
    fresh = {key: value for key, value in best.items() if not just_saved(request, 'hanoi:' + key)}
    if not fresh or count_saves(request, len(fresh)):
        return error(_('Слишком часто. Подождите пару секунд.'), 429)
    profile = request.profile
    for level_id, (stars, moves, code) in fresh.items():
        with transaction.atomic():
            row = HanoiProgress.objects.select_for_update().filter(profile=profile, level=level_id).first()
            if row is None:
                try:
                    with transaction.atomic():
                        HanoiProgress.objects.create(profile=profile, level=level_id, stars=stars, moves=moves,
                                                     code=code)
                    continue
                except IntegrityError:  # saved by another request just now
                    row = HanoiProgress.objects.select_for_update().get(profile=profile, level=level_id)
            if better((stars, moves), (row.stars, row.moves)):
                row.stars, row.moves = stars, moves
                # A solution by hand keeps the program saved before.
                if code.strip():
                    row.code = code
                row.save(update_fields=['stars', 'moves', 'code', 'updated'])
            elif code.strip() and not row.code.strip():
                row.code = code
                row.save(update_fields=['code', 'updated'])
    achievements.forget(profile.id)
    return JsonResponse({'ok': True, 'saved': sorted(fresh), 'skipped': sorted(set(best) - set(fresh)),
                         'rejected': rejected})
