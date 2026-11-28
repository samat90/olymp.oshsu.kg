"""The study part of a user's profile: level, streak, badges, courses, solved topics, own materials."""
from django.db.models import Count, F, Q

from judge.models import CourseEnrollment, Deck, ProblemType, Quiz, StudyStats, Submission, UserAchievement
from judge.utils import achievements, daily, study

TOPICS_SHOWN = 10
BADGES_SHOWN = 12


def solved_topics(profile):
    """[(topic name, solved problems, share of the largest in percent)] over fully solved public problems."""
    solved = Submission.objects.filter(
        user=profile, is_archived=False, result='AC', case_points__gte=F('case_total'), problem__is_public=True,
        problem__is_organization_private=False).values('problem_id')
    rows = list(ProblemType.objects.filter(problem__id__in=solved)
                .annotate(solved=Count('problem', filter=Q(problem__id__in=solved), distinct=True))
                .order_by('-solved', 'full_name')[:TOPICS_SHOWN])
    top = max([row.solved for row in rows] or [1])
    return [(row, row.solved, int(100 * row.solved / top)) for row in rows]


def build(request, profile):
    """Everything the profile shows; None for the parts that are switched off."""
    if study.in_contest(request):
        return None
    own = request.user.is_authenticated and request.profile.id == profile.id
    show_badges = not study.disabled_note('achievements')
    if own and show_badges:
        achievements.ensure_fresh(profile)
    level = badges = None
    if show_badges:
        stats = StudyStats.objects.filter(profile=profile).first()
        level = achievements.level_info(stats.xp if stats else 0)
        keys = UserAchievement.objects.filter(profile=profile).values_list('key', flat=True)
        badges = [achievements.BY_KEY[key] for key in keys if key in achievements.BY_KEY]
    if own:
        daily.sync(profile)
    streak = None if study.disabled_note('daily') else daily.streak(profile)

    enrollments = CourseEnrollment.objects.filter(profile=profile, course__is_deleted=False,
                                                  course__is_hidden=False).select_related('course')
    # Courses reachable by a link or inside an organization stay private on somebody else's page.
    if not own:
        enrollments = enrollments.filter(course__access='public', course__status='published',
                                         completed_at__isnull=False)
    courses = list(enrollments.order_by(F('completed_at').desc(nulls_last=True), '-joined')[:12])
    quizzes = Quiz.objects.filter(author=profile, is_deleted=False, is_hidden=False)
    decks = Deck.objects.filter(author=profile, is_deleted=False, is_hidden=False)
    if not own:
        quizzes, decks = quizzes.filter(access=Quiz.PUBLIC), decks.filter(access=Deck.PUBLIC)
    return {
        'own': own, 'level': level, 'badges': badges[:BADGES_SHOWN] if badges is not None else None,
        'badge_count': len(badges) if badges is not None else 0, 'badge_total': len(achievements.ACHIEVEMENTS),
        'streak': streak, 'courses': courses,
        # A certificate carries the full name: its link is for the owner and administrators.
        'certificates': own or study.is_study_admin(request.user),
        'topics': solved_topics(profile),
        'quizzes': list(quizzes.order_by('-updated')[:6]), 'decks': list(decks.order_by('-updated')[:6]),
    }
