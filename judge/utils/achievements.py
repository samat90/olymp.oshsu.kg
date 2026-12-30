"""Achievements, experience and levels.

Everything is recounted from the facts in the database, so evaluating a user again changes nothing:
an achievement is stored once, and experience is a sum, not a running counter.
"""
from collections import namedtuple

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.utils.translation import gettext_lazy as _

from judge.models import ContestParticipation, CosmosExplored, CosmosProgress, CourseEnrollment, DailyActivity, \
    HanoiProgress, PyLandProgress, QuizPlayer, StudyStats, TypingResult, UserAchievement
from judge.utils import cosmos, cosmos_busy, daily, hanoi, pyland, study

Achievement = namedtuple('Achievement', 'key title text icon metric threshold xp group')

COSMOS_MISSIONS = len(cosmos.MISSIONS) or 37

ACHIEVEMENTS = (
    Achievement('solve1', _('Первая задача'), _('Решить первую задачу'), 'fa-flag', 'solved', 1, 20, 'problems'),
    Achievement('solve10', _('Десятка'), _('Решить 10 задач'), 'fa-puzzle-piece', 'solved', 10, 50, 'problems'),
    Achievement('solve50', _('Полсотни'), _('Решить 50 задач'), 'fa-cubes', 'solved', 50, 150, 'problems'),
    Achievement('solve100', _('Сотня'), _('Решить 100 задач'), 'fa-diamond', 'solved', 100, 300, 'problems'),
    Achievement('solve500', _('Пятьсот задач'), _('Решить 500 задач'), 'fa-rocket', 'solved', 500, 1000, 'problems'),
    Achievement('streak3', _('Три дня подряд'), _('Серия из 3 дней'), 'fa-fire', 'streak', 3, 30, 'streak'),
    Achievement('streak7', _('Неделя без пропусков'), _('Серия из 7 дней'), 'fa-fire', 'streak', 7, 80, 'streak'),
    Achievement('streak30', _('Месяц без пропусков'), _('Серия из 30 дней'), 'fa-fire', 'streak', 30, 400, 'streak'),
    Achievement('streak100', _('Сто дней подряд'), _('Серия из 100 дней'), 'fa-bolt', 'streak', 100, 1500, 'streak'),
    Achievement('course1', _('Курс пройден'), _('Пройти курс до конца'), 'fa-graduation-cap', 'courses', 1, 150,
                'courses'),
    Achievement('course3', _('Три курса'), _('Пройти 3 курса'), 'fa-university', 'courses', 3, 400, 'courses'),
    Achievement('contest1', _('Первое соревнование'), _('Участвовать в соревновании'), 'fa-trophy', 'contests', 1, 50,
                'contests'),
    Achievement('contest5', _('Пять соревнований'), _('Участвовать в 5 соревнованиях'), 'fa-trophy', 'contests', 5, 200,
                'contests'),
    Achievement('quizwin', _('Победа в викторине'), _('Первое место в игре с ведущим, от 3 игроков'), 'fa-star',
                'quiz_wins', 1, 80, 'quiz'),
    Achievement('typing150', _('Быстрые пальцы'), _('150 знаков в минуту в тренажёре'), 'fa-keyboard-o', 'cpm', 150, 50,
                'typing'),
    Achievement('typing250', _('Мастер печати'), _('250 знаков в минуту в тренажёре'), 'fa-keyboard-o', 'cpm', 250, 150,
                'typing'),
    Achievement('pyland1', _('Первый шаг в ПитонЛенде'), _('Пройти уровень в ПитонЛенде'), 'fa-paw', 'pl_levels', 1,
                10, 'games'),
    Achievement('pylandworld', _('Мир пройден'), _('Пройти все уровни одного мира ПитонЛенда'), 'fa-flag-checkered',
                'pl_worlds', 1, 50, 'games'),
    Achievement('pyland30', _('Полпути в ПитонЛенде'), _('Пройти 30 уровней ПитонЛенда'), 'fa-compass', 'pl_levels',
                30, 80, 'games'),
    Achievement('pylandall', _('Укротитель питона'), _('Пройти 60 уровней ПитонЛенда'), 'fa-magic', 'pl_levels',
                60, 200, 'games'),
    Achievement('cosmos1', _('Первый полёт'), _('Пройти миссию в Коде Вселенной'), 'fa-rocket', 'cs_missions', 1,
                10, 'games'),
    Achievement('cosmoslevel', _('Уровень пройден'), _('Пройти все миссии одного уровня Кода Вселенной'),
                'fa-globe', 'cs_levels', 1, 50, 'games'),
    Achievement('cosmosall', _('Код Вселенной'), _('Пройти все миссии Кода Вселенной'), 'fa-space-shuttle',
                'cs_missions', COSMOS_MISSIONS, 200, 'games'),
    Achievement('cosmos100', _('Исследователь'), _('Исследовать 100 объектов Вселенной'), 'fa-binoculars',
                'cs_explored', 100, 30, 'games'),
    Achievement('cosmos500', _('Звездочёт'), _('Исследовать 500 объектов Вселенной'), 'fa-star-o', 'cs_explored',
                500, 80, 'games'),
    Achievement('hanoi1', _('Первая башня'), _('Пройти уровень Ханойской башни'), 'fa-bars', 'hn_levels', 1, 10,
                'games'),
    Achievement('hanoiall', _('Мастер башен'), _('Пройти все уровни Ханойской башни'), 'fa-university', 'hn_levels',
                len(hanoi.LEVELS), 150, 'games'),
)
BY_KEY = {a.key: a for a in ACHIEVEMENTS}

# Experience for each unit of a metric, besides the experience of the achievements themselves.
XP_PER = {'solved': 10, 'daily_days': 5, 'courses': 100, 'contests': 20, 'quiz_wins': 30, 'pl_levels': 2,
          'cs_missions': 2, 'hn_levels': 2}

MIN_PLAYERS_FOR_WIN = 3
FRESH_SECONDS = 600


def _quiz_wins(profile):
    """First places in hosted games run by somebody else with enough players (no farming alone)."""
    won = QuizPlayer.objects.filter(profile=profile, rank=1, is_removed=False, game__status='finished') \
        .exclude(game__mode='solo').exclude(game__host=profile)
    return won.annotate(rivals=Count('game__players', filter=Q(game__players__is_removed=False))) \
        .filter(rivals__gte=MIN_PLAYERS_FOR_WIN).count()


def _contests(profile):
    """Olympiads the user really took part in: a live participation with at least one submission."""
    return ContestParticipation.objects.filter(user=profile, virtual=0, submission__isnull=False) \
        .values('contest_id').distinct().count()


def _pyland(profile):
    """Levels passed in PyLand and the worlds passed completely."""
    done = set(PyLandProgress.objects.filter(profile=profile).values_list('level', flat=True)) & set(pyland.BY_ID)
    worlds = sum(1 for world in pyland.WORLDS if all(item['id'] in done for item in pyland.levels_of(world['number'])))
    return {'pl_levels': len(done), 'pl_worlds': worlds}


COSMOS_METRICS = ('cs_missions', 'cs_levels', 'cs_explored')


def _cosmos(profile):
    """Missions passed in «Код Вселенной», levels passed completely and objects explored.

    While an olympiad runs the game tables are not read: the numbers stored last time stay."""
    if cosmos_busy.olympiad_running():
        stats = StudyStats.objects.filter(profile=profile).values_list('data', flat=True).first() or {}
        return {name: stats.get(name, 0) for name in COSMOS_METRICS}
    done = set(CosmosProgress.objects.filter(profile=profile).values_list('mission', flat=True)) & set(cosmos.BY_ID)
    levels = 0
    for item in cosmos.LEVELS:
        missions = cosmos.missions_of(item['number'])
        if missions and all(mission['id'] in done for mission in missions):
            levels += 1
    names = CosmosExplored.objects.filter(profile=profile).values_list('names', flat=True).first() or []
    return {'cs_missions': len(done), 'cs_levels': levels, 'cs_explored': len(names)}


def _hanoi(profile):
    """Levels passed in «Ханойская башня»; while an olympiad runs the number stored last time stays."""
    if cosmos_busy.olympiad_running():
        stats = StudyStats.objects.filter(profile=profile).values_list('data', flat=True).first() or {}
        return {'hn_levels': stats.get('hn_levels', 0)}
    done = set(HanoiProgress.objects.filter(profile=profile).values_list('level', flat=True)) & set(hanoi.BY_ID)
    return {'hn_levels': len(done)}


def metrics(profile):
    dates = list(DailyActivity.objects.filter(profile=profile).values_list('date', flat=True))
    streak = daily.streak_of(dates, study.today())
    # Courses of one's own do not count.
    courses = CourseEnrollment.objects.filter(profile=profile, completed_at__isnull=False, course__is_deleted=False) \
        .exclude(course__author=profile).count()
    cpm = TypingResult.objects.filter(user=profile, checked=True, accuracy__gte=90).aggregate(m=Max('cpm'))['m']
    profile.refresh_from_db(fields=['problem_count'])
    return {
        'solved': profile.problem_count, 'streak': streak.best, 'daily_days': streak.total, 'courses': courses,
        'contests': _contests(profile), 'quiz_wins': _quiz_wins(profile), 'cpm': cpm or 0,
        **_pyland(profile), **_cosmos(profile), **_hanoi(profile),
    }


def experience(values, keys):
    total = sum(values.get(name, 0) * weight for name, weight in XP_PER.items())
    return total + sum(BY_KEY[key].xp for key in keys if key in BY_KEY)


def level_floor(level):
    """Experience at which a level starts: 0, 100, 300, 600, 1000 ..."""
    return 50 * level * (level - 1)


def level_info(xp):
    level = 1
    while level_floor(level + 1) <= xp:
        level += 1
    low, high = level_floor(level), level_floor(level + 1)
    return {'level': level, 'xp': xp, 'next': high, 'left': high - xp, 'percent': int(100 * (xp - low) / (high - low))}


def _flag(profile_id):
    return 'ach:new:%d' % profile_id


def evaluate(profile, notify=True):
    """Grants what is due and stores the statistics; returns the keys granted now."""
    values = metrics(profile)
    have = set(UserAchievement.objects.filter(profile=profile).values_list('key', flat=True))
    granted = []
    for item in ACHIEVEMENTS:
        if item.key in have or values.get(item.metric, 0) < item.threshold:
            continue
        try:
            with transaction.atomic():
                UserAchievement.objects.create(profile=profile, key=item.key, seen=not notify)
        except IntegrityError:
            continue  # granted by another process just now
        granted.append(item.key)
    StudyStats.objects.update_or_create(
        profile=profile, defaults={'xp': experience(values, have | set(granted)), 'data': values})
    if granted and notify:
        cache.set(_flag(profile.id), 1, 7 * 86400)
    return granted


def recount(profile):
    """After a course result was taken back: the course achievements no longer earned go, the experience follows."""
    values = metrics(profile)
    gone = [item.key for item in ACHIEVEMENTS if item.metric == 'courses' and values['courses'] < item.threshold]
    UserAchievement.objects.filter(profile=profile, key__in=gone).delete()
    evaluate(profile, notify=False)
    forget(profile.id)


def ensure_fresh(profile):
    """Evaluates a user who opens a page, at most once in ten minutes."""
    if not cache.add('ach:fresh:%d' % profile.id, 1, FRESH_SECONDS):
        return
    evaluate(profile)
    if UserAchievement.objects.filter(profile=profile, seen=False).exists():
        cache.set(_flag(profile.id), 1, 7 * 86400)


def forget(profile_id):
    """The next page of this user recounts at once (after finishing a course, a test, a typing run)."""
    cache.delete('ach:fresh:%d' % profile_id)


def unseen(profile):
    if not cache.get(_flag(profile.id)):
        return []
    keys = UserAchievement.objects.filter(profile=profile, seen=False).values_list('key', flat=True)
    items = [BY_KEY[key] for key in keys if key in BY_KEY]
    if not items:
        cache.delete(_flag(profile.id))
    return items


def mark_seen(profile):
    UserAchievement.objects.filter(profile=profile, seen=False).update(seen=True)
    cache.delete(_flag(profile.id))


def summary(profile):
    """Level and every achievement with the user's progress towards it."""
    stats = StudyStats.objects.filter(profile=profile).first()
    values = stats.data if stats else {}
    earned = dict(UserAchievement.objects.filter(profile=profile).values_list('key', 'earned'))
    items = []
    for item in ACHIEVEMENTS:
        value = min(values.get(item.metric, 0), item.threshold)
        items.append({'item': item, 'earned': earned.get(item.key), 'value': value,
                      'percent': 100 if item.key in earned else int(100 * value / item.threshold)})
    items.sort(key=lambda row: row['earned'] is None)
    return {'level': level_info(stats.xp if stats else 0), 'items': items, 'earned_count': len(earned),
            'total': len(ACHIEVEMENTS), 'values': values}
