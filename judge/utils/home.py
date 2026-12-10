"""Data of the home page blocks.

The blocks everybody sees are cached for two minutes; the personal ones are a few small queries of the signed-in
user. Nothing here takes a lock, so one visitor never waits for another.
"""
from django.core.cache import cache
from django.db.models import Count, Max

from judge.models import CourseEnrollment, CourseProgress, Problem, Profile, Submission, UserAchievement
from judge.utils import achievements, course_logic, quiz_game, study
from judge.views.course import course_stats, section_closed, visible_courses
from judge.views.daily import daily_context
from judge.views.quiz import visible_quizzes

SHARED_KEY = 'hm:shared'
SHARED_SECONDS = 120
COUNTS_KEY = 'hm:counts'
COUNTS_SECONDS = 30
QUIZZES = 10
COURSES = 8


def _quiz_cards(order):
    return [{
        'key': quiz.key, 'title': quiz.title, 'subject': quiz.subject, 'theme': quiz.theme,
        'cover': quiz.cover.url if quiz.cover else '', 'letter': (quiz.subject or quiz.title)[:1].upper(),
        'questions': quiz.question_count, 'players': quiz.participations,
    } for quiz in visible_quizzes().order_by(*order)[:QUIZZES]]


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
            'users': Profile.objects.count(),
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
                  course=None, awards=None, showcase=None)
    if contest:
        # During an olympiad the page keeps to the contest: no games, courses or awards.
        result.update(popular_quizzes=[], new_quizzes=[], courses=[])
        return result
    if quiz_game.games_disabled() and not admin:
        result.update(popular_quizzes=[], new_quizzes=[])
    courses_closed = bool(section_closed()) and not admin
    if courses_closed:
        result['courses'] = []
    show_awards = admin or not study.disabled_note('achievements')
    if request.user.is_authenticated:
        if not courses_closed:
            result['course'] = continue_course(request)
        if show_awards:
            result['awards'] = awards(request.profile)
    elif show_awards:
        result['showcase'] = achievements.ACHIEVEMENTS[:1] + achievements.ACHIEVEMENTS[5:7] + \
            achievements.ACHIEVEMENTS[9:12]
    return result
