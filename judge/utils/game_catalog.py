"""The games of the «Игры» section as the achievements see them.

A game is found by itself: any model of passed levels (profile, a level, stars, code) with the attribute
`achievement_game` is one. It gets its achievements with no change here (judge/utils/achievements.py): the first
level, half of the levels, all of them, three stars everywhere, a level solved with code when it may also be played by
hand, and a project of its workshop in the gallery when it has one. New levels move the thresholds by themselves.

`achievement_game`: key (the start of the achievement keys and the section of the page), prefix (the start of the
numbers kept in the statistics), title, order, levels (dotted path of the levels that exist), level_field ('level'),
projects (model of workshop projects: author, is_public, is_hidden, is_deleted), busy (while an olympiad runs the
tables are not read and the numbers stored last time stay), by_hand (a level may be passed without code).

OWN below keeps what the first three games had before this catalogue: their titles and keys, and achievements of
their own (worlds of PyLand, explored objects of «Код Вселенной»).
"""
from django.db.models import Model
from django.utils.module_loading import import_string
from django.utils.translation import gettext_lazy as _


def _pyland_extra(profile, done):
    from judge.utils import pyland
    worlds = sum(1 for world in pyland.WORLDS if all(item['id'] in done for item in pyland.levels_of(world['number'])))
    return {'pl_worlds': worlds}


def _cosmos_extra(profile, done):
    from judge.models import CosmosExplored
    from judge.utils import cosmos
    levels = 0
    for item in cosmos.LEVELS:
        missions = cosmos.missions_of(item['number'])
        if missions and all(mission['id'] in done for mission in missions):
            levels += 1
    names = CosmosExplored.objects.filter(profile=profile).values_list('names', flat=True).first() or []
    return {'cs_levels': levels, 'cs_explored': len(names)}


OWN = {
    'pyland': {
        'extra': _pyland_extra, 'extra_metrics': ('pl_worlds',),
        'tiers': {
            'first': {'key': 'pyland1', 'title': _('Первый шаг в ПитонЛенде'),
                      'text': _('Пройти уровень в ПитонЛенде'), 'icon': 'fa-paw'},
            'half': None,  # «Полпути в ПитонЛенде» (30 levels) is older
            'all': {'key': 'pylandfull', 'title': _('Весь ПитонЛенд'), 'text': _('Пройти все уровни ПитонЛенда'),
                    'xp': 300},
            'stars': {'key': 'pylandstars', 'title': _('Звёздный питон'),
                      'text': _('Три звезды на всех уровнях ПитонЛенда'), 'xp': 300},
            'project': {'key': 'pylandproject', 'title': _('Своя игра'),
                        'text': _('Выложить проект Мастерской в галерею')},
        },
        'extra_achievements': (
            ('pylandworld', _('Мир пройден'), _('Пройти все уровни одного мира ПитонЛенда'), 'fa-flag-checkered',
             'pl_worlds', 1, 50),
            ('pyland30', _('Полпути в ПитонЛенде'), _('Пройти 30 уровней ПитонЛенда'), 'fa-compass', 'pl_levels',
             30, 80),
            ('pylandall', _('Укротитель питона'), _('Пройти 60 уровней ПитонЛенда'), 'fa-magic', 'pl_levels', 60,
             200),
        ),
    },
    'cosmos': {
        'extra': _cosmos_extra, 'extra_metrics': ('cs_levels', 'cs_explored'),
        'metric_names': {'levels': 'cs_missions'},
        'tiers': {
            'first': {'key': 'cosmos1', 'title': _('Первый полёт'), 'text': _('Пройти миссию в Коде Вселенной'),
                      'icon': 'fa-rocket'},
            'half': {'key': 'cosmoshalf', 'title': _('Полпути к звёздам'),
                     'text': _('Пройти половину миссий Кода Вселенной'), 'icon': 'fa-moon-o', 'xp': 80},
            'all': {'key': 'cosmosall', 'title': _('Код Вселенной'), 'text': _('Пройти все миссии Кода Вселенной'),
                    'icon': 'fa-space-shuttle', 'xp': 200},
            'stars': {'key': 'cosmosstars', 'title': _('Звёздный капитан'),
                      'text': _('Три звезды во всех миссиях Кода Вселенной')},
            'project': {'key': 'cosmosproject', 'title': _('Своя вселенная'),
                        'text': _('Выложить проект Лаборатории в галерею'), 'icon': 'fa-flask'},
        },
        'extra_achievements': (
            ('cosmoslevel', _('Уровень пройден'), _('Пройти все миссии одного уровня Кода Вселенной'), 'fa-globe',
             'cs_levels', 1, 50),
            ('cosmos100', _('Исследователь'), _('Исследовать 100 объектов Вселенной'), 'fa-binoculars',
             'cs_explored', 100, 30),
            ('cosmos500', _('Звездочёт'), _('Исследовать 500 объектов Вселенной'), 'fa-star-o', 'cs_explored', 500,
             80),
        ),
    },
    'hanoi': {
        'tiers': {
            'first': {'key': 'hanoi1', 'title': _('Первая башня'), 'text': _('Пройти уровень Ханойской башни'),
                      'icon': 'fa-bars'},
            'half': {'key': 'hanoihalf', 'title': _('Половина башен'),
                     'text': _('Пройти половину уровней Ханойской башни'), 'icon': 'fa-align-center'},
            'all': {'key': 'hanoiall', 'title': _('Мастер башен'), 'text': _('Пройти все уровни Ханойской башни'),
                    'icon': 'fa-university'},
            'stars': {'key': 'hanoistars', 'title': _('Без лишних ходов'),
                      'text': _('Наименьшее число ходов на всех уровнях')},
            'code': {'key': 'hanoicode', 'title': _('Башня кодом'), 'text': _('Решить уровень программой на Python')},
        },
    },
}


def _levels(path):
    return lambda: import_string(path)


def discover():
    """Every game: its description from the model of passed levels, completed with OWN, in the order of `order`."""
    from judge import models
    found = []
    for value in vars(models).values():
        if not (isinstance(value, type) and issubclass(value, Model)) or value._meta.abstract:
            continue
        spec = value.__dict__.get('achievement_game')
        if not isinstance(spec, dict):
            continue
        game = {'level_field': 'level', 'busy': False, 'by_hand': False, 'order': 100}
        game.update(OWN.get(spec['key'], {}))
        game.update(spec)
        game['progress'] = value
        game['ids'] = _levels(spec['levels'])
        found.append(game)
    found.sort(key=lambda game: (game['order'], game['key']))
    return tuple(found)


GAMES = discover()
BY_KEY = {game['key']: game for game in GAMES}


def models_of(game):
    """(progress model, project model or None)."""
    from judge import models
    projects = game.get('projects')
    return game['progress'], getattr(models, projects) if projects else None


def metric_name(game, tier):
    """The number behind a tier: levels, stars3, code or public, prefixed with the game's prefix."""
    return game.get('metric_names', {}).get(tier, '%s_%s' % (game['prefix'], tier))


def level_count(game):
    return len(game['ids']())
