"""Data of the home page blocks.

The blocks everybody sees are cached for two minutes; the personal ones are a few small queries of the signed-in
user. Nothing here takes a lock, so one visitor never waits for another.
"""
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, Max
from django.utils import timezone

from judge.models import CourseEnrollment, CourseProgress, Problem, Profile, Submission, UserAchievement
from judge.utils import achievements, course_logic, daily as daily_logic, quiz_game, study
from judge.views.course import course_stats, section_closed, visible_courses
from judge.views.daily import daily_context
from judge.views.quiz import visible_quizzes

SHARED_KEY = 'hm:shared'
SHARED_SECONDS = 120
COUNTS_KEY = 'hm:counts'
COUNTS_SECONDS = 30
WEEK_KEY = 'hm:week'
WEEK_SECONDS = 600
QUIZZES = 10
COURSES = 8
WEEK_TOP = 5
NEW_QUIZ_DAYS = 3


def _quiz_card(quiz):
    return {
        'key': quiz.key, 'title': quiz.title, 'subject': quiz.subject, 'theme': quiz.theme,
        'cover': quiz.cover.url if quiz.cover else '', 'letter': (quiz.subject or quiz.title)[:1].upper(),
        'questions': quiz.question_count, 'players': quiz.participations,
    }


def _quiz_cards(order):
    return [_quiz_card(quiz) for quiz in visible_quizzes().order_by(*order)[:QUIZZES]]


def quiz_of_day(date):
    """The same quiz with a cover all day, chosen by the date."""
    ids = list(visible_quizzes().exclude(cover='').order_by('id').values_list('id', flat=True))
    if not ids:
        return None
    return _quiz_card(visible_quizzes().get(id=ids[date.toordinal() % len(ids)]))


def week_top():
    """Who earned the most points in the last seven days: problems solved for the first time in that period."""
    data = cache.get(WEEK_KEY)
    if data is not None:
        return data
    since = timezone.now() - timedelta(days=7)
    accepted = Submission.objects.filter(result='AC', problem__is_public=True, problem__is_organization_private=False)
    recent = list(accepted.filter(date__gte=since, user__is_unlisted=False, user__user__is_active=True)
                  .values('user_id', 'problem_id').annotate(best=Max('points')).order_by())
    before = set(accepted.filter(date__lt=since, user_id__in={row['user_id'] for row in recent},
                                 problem_id__in={row['problem_id'] for row in recent})
                 .values_list('user_id', 'problem_id').distinct().order_by())
    totals = {}
    for row in recent:
        if row['best'] and (row['user_id'], row['problem_id']) not in before:
            points, solved = totals.get(row['user_id'], (0, 0))
            totals[row['user_id']] = (points + row['best'], solved + 1)
    best = sorted(totals.items(), key=lambda item: (-item[1][0], -item[1][1], item[0]))[:WEEK_TOP]
    profiles = Profile.objects.select_related('user').in_bulk([user_id for user_id, _ in best])
    data = [{
        'username': profiles[user_id].user.username, 'name': profiles[user_id].display_name,
        'css': profiles[user_id].css_class, 'points': int(round(points)), 'solved': solved,
    } for user_id, (points, solved) in best]
    cache.set(WEEK_KEY, data, WEEK_SECONDS)
    return data


def solved_today(profile):
    start = study.day_bounds(study.today())[0]
    return Submission.objects.filter(user=profile, result='AC', date__gte=start) \
        .values('problem_id').distinct().order_by().count()


def _course_cards():
    courses = course_stats(visible_courses()).annotate(students=Count('enrollments', distinct=True)) \
        .order_by('-students', '-updated', '-id')[:COURSES]
    return [{
        'id': course.id, 'key': course.key, 'title': course.title, 'subject': course.subject,
        'cover': course.cover.url if course.cover else '', 'letter': (course.subject or course.title)[:1].upper(),
        'hue': (course.id * 47) % 360, 'lessons': course.lesson_total, 'students': course.students,
    } for course in courses]


def counts():
    """The numbers under the title. The page asks for them again while it stays open."""
    data = cache.get(COUNTS_KEY)
    if data is None:
        data = {
            'problems': Problem.get_public_problems().count(),
            'solutions': Submission.objects.aggregate(max_id=Max('id'))['max_id'] or 0,
            'today': Submission.objects.filter(date__gte=study.day_bounds(study.today())[0]).count(),
        }
        cache.set(COUNTS_KEY, data, COUNTS_SECONDS)
    return data


def shared():
    data = cache.get(SHARED_KEY)
    if data is None:
        data = {
            'popular_quizzes': _quiz_cards(('-participations', '-plays', '-updated', '-id')),
            'new_quizzes': _quiz_cards(('-created', '-id')),
            'courses': _course_cards(),
            'quiz_day': quiz_of_day(study.today()),
            'new_quiz': visible_quizzes().filter(created__gte=timezone.now() - timedelta(days=NEW_QUIZ_DAYS)).exists(),
        }
        cache.set(SHARED_KEY, data, SHARED_SECONDS)
    return data


def continue_course(request):
    """The unfinished course the user opened last, with the progress and the lesson to go on with."""
    profile = request.profile
    last = CourseProgress.objects.filter(enrollment__profile=profile, enrollment__completed_at=None,
                                         enrollment__course__is_deleted=False) \
        .order_by('-opened').values_list('enrollment_id', flat=True)[:1]
    enrollments = CourseEnrollment.objects.select_related('course')
    enrollment = enrollments.filter(id__in=list(last)).first() or \
        enrollments.filter(profile=profile, completed_at=None, course__is_deleted=False).order_by('-joined').first()
    if enrollment is None or not enrollment.course.can_view(request.user):
        return None
    progress = course_logic.build_progress(enrollment)
    open_lessons = [lesson for lesson in progress.lessons if progress.available[lesson.id]]
    lesson = next((x for x in open_lessons if x.id == enrollment.last_lesson_id and not progress.complete[x.id]),
                  None) or next((x for x in open_lessons if not progress.complete[x.id]), None)
    return {'course': enrollment.course, 'lesson': lesson, 'percent': progress.percent,
            'done': sum(1 for x in progress.counted if progress.complete[x.id]), 'total': len(progress.counted)}


def awards(profile):
    """The level, the newest awards and the ones closest to being earned."""
    data = achievements.summary(profile)
    newest = {a.key: a.earned for a in UserAchievement.objects.filter(profile=profile)}
    earned = sorted((row for row in data['items'] if row['earned']),
                    key=lambda row: newest[row['item'].key], reverse=True)[:3]
    close = sorted((row for row in data['items'] if not row['earned']), key=lambda row: -row['percent'])
    return {'level': data['level'], 'earned_count': data['earned_count'], 'total': data['total'],
            'cards': earned + close[:6 - len(earned)]}


def blocks(request):
    """Everything the home page shows besides the news and the side column."""
    contest = study.in_contest(request)
    admin = study.is_study_admin(request.user)
    result = dict(shared(), counts=counts(), contest=contest, daily=daily_context(request),
                  course=None, awards=None, showcase=None, today=None, week_top=[])
    if contest:
        # During an olympiad the page keeps to the contest: no games, courses or awards.
        result.update(popular_quizzes=[], new_quizzes=[], courses=[], quiz_day=None, new_quiz=False)
        return result
    if quiz_game.games_disabled() and not admin:
        result.update(popular_quizzes=[], new_quizzes=[], quiz_day=None, new_quiz=False)
    result['week_top'] = week_top()
    courses_closed = bool(section_closed()) and not admin
    if courses_closed:
        result['courses'] = []
    show_awards = admin or not study.disabled_note('achievements')
    if request.user.is_authenticated:
        daily = result['daily']
        streak = daily['streak'] if daily else daily_logic.streak(request.profile)
        result['today'] = {'solved': solved_today(request.profile), 'streak': streak}
        if not courses_closed:
            result['course'] = continue_course(request)
        if show_awards:
            result['awards'] = awards(request.profile)
    elif show_awards:
        result['showcase'] = achievements.ACHIEVEMENTS[:1] + achievements.ACHIEVEMENTS[5:7] + \
            achievements.ACHIEVEMENTS[9:12]
    return result
