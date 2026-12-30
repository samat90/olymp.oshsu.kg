"""Achievements, experience and levels.

Everything is recounted from the facts in the database, so evaluating a user again changes nothing:
an achievement is stored once, and experience is a sum, not a running counter.

Besides the fixed list, achievements appear by themselves for every game (judge/utils/game_catalog.py finds them by
their models) and for every course of the site (published, open to all, by the site's owners): its certificate is
an achievement.
Work given nothing for copying earns nothing here: a problem counts only with a solution that was not copied
(judge/utils/solution_checks.py), a course only while its result stands (judge/utils/course_revoke.py).
"""
from collections import namedtuple
from datetime import timedelta

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from judge.models import ContestParticipation, Course, CourseEnrollment, CourseWork, DailyActivity, HostedBuild, \
    HostedProject, HostedSubmission, Problem, QuizPlayer, SolutionCheck, StudyStats, TypingResult, UserAchievement
from judge.utils import ai_pool, cosmos_busy, daily, game_catalog, study
from judge.utils.ai_suspicion import CERTAIN

Achievement = namedtuple('Achievement', 'key title text icon metric threshold xp group section', defaults=('',))

# Sections of the page, in order; the games come between the typing trainer and the projects.
SECTION_TITLES = {
    'problems': _('Задачи'), 'streak': _('Серии дней'), 'courses': _('Курсы'), 'contests': _('Олимпиады'),
    'quiz': _('Викторины'), 'typing': _('Тренажёр печати'), 'projects': _('Проекты'),
}
# A section of the site closed by the administrators hides its achievements (MiscConfig `<name>_disabled`).
SECTION_SWITCH = {'streak': 'daily', 'courses': 'courses', 'quiz': 'quiz', 'typing': 'typing'}

FIXED = (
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
    Achievement('course5', _('Пять курсов'), _('Пройти 5 курсов'), 'fa-book', 'courses', 5, 700, 'courses'),
    Achievement('cert1', _('Первый сертификат'), _('Получить сертификат курса'), 'fa-certificate', 'certs', 1, 50,
                'courses'),
    Achievement('cert3', _('Три сертификата'), _('Получить 3 сертификата'), 'fa-certificate', 'certs', 3, 150,
                'courses'),
    Achievement('contest1', _('Первое соревнование'), _('Участвовать в соревновании'), 'fa-trophy', 'contests', 1, 50,
                'contests'),
    Achievement('contest5', _('Пять соревнований'), _('Участвовать в 5 соревнованиях'), 'fa-trophy', 'contests', 5, 200,
                'contests'),
    Achievement('contest10', _('Десять соревнований'), _('Участвовать в 10 соревнованиях'), 'fa-trophy', 'contests',
                10, 400, 'contests'),
    Achievement('contesttop3', _('Призёр'), _('Войти в тройку лучших соревнования'), 'fa-certificate',
                'contest_top3', 1, 300, 'contests'),
    Achievement('quizwin', _('Победа в викторине'), _('Первое место в игре с ведущим, от 3 игроков'), 'fa-star',
                'quiz_wins', 1, 80, 'quiz'),
    Achievement('quizwin5', _('Пять побед'), _('5 первых мест в играх с ведущим'), 'fa-star', 'quiz_wins', 5, 250,
                'quiz'),
    Achievement('quiz10', _('Знаток'), _('Сыграть 10 игр с ведущим'), 'fa-gamepad', 'quiz_games', 10, 50, 'quiz'),
    Achievement('typing150', _('Быстрые пальцы'), _('150 знаков в минуту в тренажёре'), 'fa-keyboard-o', 'cpm', 150, 50,
                'typing'),
    Achievement('typing250', _('Мастер печати'), _('250 знаков в минуту в тренажёре'), 'fa-keyboard-o', 'cpm', 250, 150,
                'typing'),
    Achievement('typing350', _('Скорость профи'), _('350 знаков в минуту в тренажёре'), 'fa-bolt', 'cpm', 350, 300,
                'typing'),
)

PROJECTS = (
    Achievement('proj1', _('Первый запуск'), _('Выложить проект в «Проектах»'), 'fa-cloud-upload', 'hp_live', 1, 50,
                'projects'),
    Achievement('proj10', _('Десять выкладок'), _('10 удачных сборок проекта'), 'fa-refresh', 'hp_builds', 10, 80,
                'projects'),
    Achievement('projmonth', _('Месяц в сети'), _('Проект работает 30 дней'), 'fa-calendar-check-o', 'hp_month', 1, 150,
                'projects'),
    Achievement('projgraded', _('Проект сдан'), _('Получить оценку за проект в курсе'), 'fa-check-circle',
                'hp_graded', 1, 100, 'projects'),
)

# The tiers every game gets unless its entry in the catalogue says otherwise: (tier, metric, title, text, icon, xp).
GAME_TIERS = (
    ('first', 'levels', _('Первый уровень'), _('Пройти уровень'), 'fa-play', 10),
    ('half', 'levels', _('Полпути'), _('Пройти половину уровней'), 'fa-adjust', 60),
    ('all', 'levels', _('Все уровни'), _('Пройти все уровни'), 'fa-trophy', 150),
    ('stars', 'stars3', _('Три звезды'), _('Три звезды на всех уровнях'), 'fa-star', 200),
    ('code', 'code', _('Решено кодом'), _('Решить уровень программой'), 'fa-code', 30),
    ('project', 'public', _('Свой проект'), _('Выложить проект в галерею'), 'fa-paint-brush', 30),
)


def _game_achievements(game):
    total = game_catalog.level_count(game)
    _progress, projects = game_catalog.models_of(game)
    thresholds = {'first': 1, 'half': (total + 1) // 2, 'all': total, 'stars': total, 'code': 1, 'project': 1}
    items = []
    for tier, metric, title, text, icon, xp in GAME_TIERS:
        if (tier == 'code' and not game['by_hand']) or (tier == 'project' and projects is None) or \
                (tier == 'half' and total < 4):
            continue
        spec = game.get('tiers', {}).get(tier, {})
        if spec is None:
            continue  # the game has its own achievement in place of this tier
        items.append(Achievement(
            spec.get('key', '%s%s' % (game['key'], '1' if tier == 'first' else tier)), spec.get('title', title),
            spec.get('text', text), spec.get('icon', icon), game_catalog.metric_name(game, metric),
            thresholds[tier], spec.get('xp', xp), 'games', game['key']))
    for key, title, text, icon, metric, threshold, xp in game.get('extra_achievements', ()):
        items.append(Achievement(key, title, text, icon, metric, threshold, xp, 'games', game['key']))
    return tuple(items)


GAMES = tuple(item for game in game_catalog.GAMES for item in _game_achievements(game))
ACHIEVEMENTS = FIXED + GAMES + PROJECTS
BY_KEY = {a.key: a for a in ACHIEVEMENTS}
# What guests see on the home page.
SHOWCASE = ('solve1', 'streak7', 'course1', 'contesttop3', 'hanoi1', 'proj1')
SECTIONS = ('problems', 'streak', 'courses', 'contests', 'quiz', 'typing') + \
    tuple(game['key'] for game in game_catalog.GAMES) + ('projects',)

COURSE_PREFIX = 'crs'
COURSE_XP = 50
COURSES_CACHE = 'ach:courses'
COURSES_SECONDS = 600

# Experience for each unit of a metric, besides the experience of the achievements themselves.
# Every passed level of every game gives 2.
XP_PER = {'solved': 10, 'daily_days': 5, 'courses': 100, 'contests': 20, 'quiz_wins': 30,
          **{game_catalog.metric_name(game, 'levels'): 2 for game in game_catalog.GAMES}}
# Numbers that may fall (work found copied, a course result taken back): a recount takes their achievements back.
REVOCABLE = ('solved', 'courses', 'certs')

MIN_PLAYERS_FOR_WIN = 3
MIN_CONTESTANTS_FOR_TOP = 5
PROJECT_MONTH_DAYS = 30
FRESH_SECONDS = 600


# ---------- the list ----------

def _site_courses():
    """[(key, title, has certificate)] of the site's own courses in the catalogue, cached for ten minutes."""
    rows = cache.get(COURSES_CACHE)
    if rows is None:
        owners = ai_pool.site_owner_names()
        rows = list(Course.objects.filter(
            access=Course.PUBLIC, status=Course.PUBLISHED, is_hidden=False, is_deleted=False,
            author__user__username__in=owners).order_by('title', 'id').values_list('key', 'title', 'certificate')) \
            if owners else []
        cache.set(COURSES_CACHE, rows, COURSES_SECONDS)
    return rows


def course_achievements():
    return [Achievement(COURSE_PREFIX + key, title,
                        _('Получить сертификат курса') if certificate else _('Пройти курс до конца'),
                        'fa-certificate' if certificate else 'fa-graduation-cap', '%s:%s' % (COURSE_PREFIX, key), 1,
                        COURSE_XP, 'courses', 'courses')
            for key, title, certificate in _site_courses()]


def catalog():
    """Every achievement there is now: the fixed ones, the games' and the site's courses'."""
    return list(FIXED) + course_achievements() + list(GAMES + PROJECTS)


def find(key):
    item = BY_KEY.get(key)
    if item is None and key.startswith(COURSE_PREFIX):
        item = next((a for a in course_achievements() if a.key == key), None)
    return item


def forget_courses():
    """The list of the site's courses is read again (a course was published, hidden or loaded)."""
    cache.delete(COURSES_CACHE)


# ---------- the numbers ----------

def _quiz(profile):
    """First places in hosted games run by somebody else with enough players (no farming alone), and such games."""
    played = QuizPlayer.objects.filter(profile=profile, is_removed=False, game__status='finished') \
        .exclude(game__mode='solo').exclude(game__host=profile)
    won = played.filter(rank=1).annotate(rivals=Count('game__players', filter=Q(game__players__is_removed=False))) \
        .filter(rivals__gte=MIN_PLAYERS_FOR_WIN).count()
    return {'quiz_wins': won, 'quiz_games': played.values('game_id').distinct().count()}


def _contests_top(profile):
    """Finished contests with at least five scoring contestants where the user was among the best three."""
    top = 0
    mine = ContestParticipation.objects.filter(
        user=profile, virtual=ContestParticipation.LIVE, is_disqualified=False, score__gt=0,
        contest__is_visible=True, contest__end_time__lt=timezone.now()).values_list('contest_id', 'score', 'cumtime')
    for contest_id, score, cumtime in mine:
        rivals = ContestParticipation.objects.filter(contest_id=contest_id, virtual=ContestParticipation.LIVE,
                                                     is_disqualified=False, score__gt=0)
        if rivals.count() < MIN_CONTESTANTS_FOR_TOP:
            continue
        if rivals.filter(Q(score__gt=score) | Q(score=score, cumtime__lt=cumtime)).count() < 3:
            top += 1
    return top


def _contests(profile):
    """Olympiads the user really took part in (a live participation with at least one submission) and the places
    among the best three."""
    taken = ContestParticipation.objects.filter(user=profile, virtual=0, submission__isnull=False) \
        .values('contest_id').distinct().count()
    return {'contests': taken, 'contest_top3': _contests_top(profile) if taken else 0}


def _solved(profile):
    """Public problems solved completely by a solution that was not copied (a copy cleared by a teacher or given
    points back counts)."""
    profile.refresh_from_db(fields=['problem_count'])
    if not profile.problem_count:
        return 0
    if not SolutionCheck.objects.filter(submission__user=profile, level__gte=CERTAIN, cleared=False,
                                        restored=0).exists():
        return profile.problem_count
    honest = Q(submission__cheat_check__isnull=True) | Q(submission__cheat_check__level__lt=CERTAIN) | \
        Q(submission__cheat_check__cleared=True) | Q(submission__cheat_check__restored__gt=0)
    return Problem.get_public_problems().filter(
        Q(submission__user=profile, submission__is_archived=False, submission__result='AC',
          submission__case_points__gte=F('submission__case_total')) & honest).values('id').distinct().count()


def _courses(profile):
    """Finished courses and certificates (one's own courses do not count) and the site's courses with their result."""
    mine = CourseEnrollment.objects.filter(profile=profile, course__is_deleted=False).exclude(course__author=profile)
    values = {
        'courses': mine.filter(completed_at__isnull=False).count(),
        'certs': mine.filter(certificate_code__isnull=False, certificate_withheld=False).count(),
    }
    keys = [key for key, _title, _certificate in _site_courses()]
    if keys and values['courses']:
        rows = mine.filter(completed_at__isnull=False, course__key__in=keys) \
            .values_list('course__key', 'course__certificate', 'certificate_code', 'certificate_withheld')
        for key, certificate, code, withheld in rows:
            if not certificate or (code and not withheld):
                values['%s:%s' % (COURSE_PREFIX, key)] = 1
    return values


def _game_metrics(game):
    names = [game_catalog.metric_name(game, name) for name in ('levels', 'stars3')]
    if game['by_hand']:
        names.append(game_catalog.metric_name(game, 'code'))
    if game.get('projects'):
        names.append(game_catalog.metric_name(game, 'public'))
    return names + list(game.get('extra_metrics', ()))


def _game(profile, game, stored):
    """Levels passed, levels with three stars, levels solved with code and projects in the gallery of one game.

    While an olympiad runs the tables of a busy game are not read: the numbers stored last time stay."""
    if game['busy'] and cosmos_busy.olympiad_running():
        data = stored()
        return {name: data.get(name, 0) for name in _game_metrics(game)}
    progress, projects = game_catalog.models_of(game)
    ids = game['ids']()
    field = game['level_field']
    rows = list(progress.objects.filter(profile=profile).values_list(field, 'stars'))
    done = {level for level, _stars in rows if level in ids}
    values = {game_catalog.metric_name(game, 'levels'): len(done),
              game_catalog.metric_name(game, 'stars3'): sum(1 for level, stars in rows if level in ids and stars >= 3)}
    if game['by_hand']:
        values[game_catalog.metric_name(game, 'code')] = progress.objects.filter(
            profile=profile, **{field + '__in': done}).exclude(code='').count() if done else 0
    if projects is not None:
        values[game_catalog.metric_name(game, 'public')] = projects.objects.filter(
            author=profile, is_public=True, is_hidden=False, is_deleted=False).count()
    if game.get('extra'):
        values.update(game['extra'](profile, done))
    return values


def _projects(profile):
    """«Проекты»: projects that were built at least once, successful builds, projects working a month after their
    first build, projects handed in for a course and given points (a copy given nothing does not count)."""
    builds = HostedBuild.objects.filter(project__owner=profile, status=HostedBuild.SUCCESS) \
        .exclude(project__status=HostedProject.BLOCKED)
    live = builds.values('project_id').distinct().count()
    if not live:
        return {'hp_live': 0, 'hp_builds': 0, 'hp_month': 0, 'hp_graded': 0}
    month_ago = timezone.now() - timedelta(days=PROJECT_MONTH_DAYS)
    month = HostedProject.objects.filter(
        owner=profile, status__in=(HostedProject.RUNNING, HostedProject.SLEEPING), builds__status=HostedBuild.SUCCESS,
        builds__finished__lte=month_ago).values('id').distinct().count()
    graded = HostedSubmission.objects.filter(project__owner=profile, work__status=CourseWork.GRADED,
                                             work__grade__gt=0).values('project_id').distinct().count()
    return {'hp_live': live, 'hp_builds': builds.count(), 'hp_month': month, 'hp_graded': graded}


def metrics(profile):
    cached = {}

    def stored():
        if 'data' not in cached:
            cached['data'] = StudyStats.objects.filter(profile=profile).values_list('data', flat=True).first() or {}
        return cached['data']

    dates = list(DailyActivity.objects.filter(profile=profile).values_list('date', flat=True))
    streak = daily.streak_of(dates, study.today())
    cpm = TypingResult.objects.filter(user=profile, checked=True, accuracy__gte=90).aggregate(m=Max('cpm'))['m']
    values = {'solved': _solved(profile), 'streak': streak.best, 'daily_days': streak.total, 'cpm': cpm or 0}
    values.update(_courses(profile))
    values.update(_contests(profile))
    values.update(_quiz(profile))
    for game in game_catalog.GAMES:
        values.update(_game(profile, game, stored))
    values.update(_projects(profile))
    return values


# ---------- experience and levels ----------

def experience(values, keys):
    total = sum(values.get(name, 0) * weight for name, weight in XP_PER.items())
    found = (find(key) for key in keys)
    return total + sum(item.xp for item in found if item is not None)


def level_floor(level):
    """Experience at which a level starts: 0, 100, 300, 600, 1000 ..."""
    return 50 * level * (level - 1)


def level_info(xp):
    level = 1
    while level_floor(level + 1) <= xp:
        level += 1
    low, high = level_floor(level), level_floor(level + 1)
    return {'level': level, 'xp': xp, 'next': high, 'left': high - xp, 'percent': int(100 * (xp - low) / (high - low))}


# ---------- granting ----------

def _flag(profile_id):
    return 'ach:new:%d' % profile_id


def evaluate(profile, notify=True, values=None):
    """Grants what is due and stores the statistics; returns the keys granted now."""
    if values is None:
        values = metrics(profile)
    have = set(UserAchievement.objects.filter(profile=profile).values_list('key', flat=True))
    granted = []
    for item in catalog():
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


def lost(values, items=None):
    """Keys of achievements whose falling numbers no longer reach them."""
    return [item.key for item in (items if items is not None else catalog())
            if (item.metric in REVOCABLE or item.metric.startswith(COURSE_PREFIX + ':')) and
            values.get(item.metric, 0) < item.threshold]


def recount(profile, notify=False):
    """Takes back what is no longer earned (copied work, a course result taken back), grants what is due and
    recounts the experience; returns (taken back, granted)."""
    values = metrics(profile)
    taken = UserAchievement.objects.filter(profile=profile, key__in=lost(values)).delete()[0]
    granted = evaluate(profile, notify=notify, values=values)
    forget(profile.id)
    return taken, granted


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


# ---------- showing ----------

def unseen(profile):
    if not cache.get(_flag(profile.id)):
        return []
    keys = UserAchievement.objects.filter(profile=profile, seen=False).values_list('key', flat=True)
    items = [item for item in map(find, keys) if item is not None]
    if not items:
        cache.delete(_flag(profile.id))
    return items


def mark_seen(profile):
    UserAchievement.objects.filter(profile=profile, seen=False).update(seen=True)
    cache.delete(_flag(profile.id))


def earned_items(profile):
    """The user's achievements that still exist, the newest first."""
    keys = UserAchievement.objects.filter(profile=profile).values_list('key', flat=True)
    return [item for item in map(find, keys) if item is not None]


def section_title(key):
    game = game_catalog.BY_KEY.get(key)
    return game['title'] if game else SECTION_TITLES.get(key, key)


def _section_open(key, admin):
    if admin:
        return True
    if key == 'projects':
        from judge.utils.hosting import config as hosting_config
        return hosting_config.get_config().enabled
    if key in game_catalog.BY_KEY:
        return not study.disabled_note('games')
    switch = SECTION_SWITCH.get(key)
    return not (switch and study.disabled_note(switch))


def summary(profile, admin=False):
    """Level and every achievement with the user's progress towards it, also by sections of the page.

    A section of a closed part of the site is left out unless something in it is already earned."""
    stats = StudyStats.objects.filter(profile=profile).first()
    values = stats.data if stats else {}
    earned = dict(UserAchievement.objects.filter(profile=profile).values_list('key', 'earned'))
    rows = {}
    for item in catalog():
        value = min(values.get(item.metric, 0), item.threshold)
        rows.setdefault(item.section or item.group, []).append(
            {'item': item, 'earned': earned.get(item.key), 'value': value,
             'percent': 100 if item.key in earned else int(100 * value / item.threshold)})
    sections = []
    for key in SECTIONS:
        # Within a section from the easiest to the hardest (experience follows the effort).
        items = sorted(rows.get(key, []), key=lambda row: row['item'].xp)
        done = sum(1 for row in items if row['earned'])
        if not items or (not done and not _section_open(key, admin)):
            continue
        sections.append({'key': key, 'title': section_title(key), 'items': items, 'earned': done,
                         'total': len(items)})
    items = [row for section in sections for row in section['items']]
    flat = sorted(items, key=lambda row: row['earned'] is None)
    return {'level': level_info(stats.xp if stats else 0), 'items': flat, 'sections': sections,
            'earned_count': sum(section['earned'] for section in sections),
            'total': len(items), 'values': values}
