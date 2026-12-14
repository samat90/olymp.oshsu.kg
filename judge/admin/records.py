"""Admin pages of the records that had none (see docs/ADMIN-CRUD.md).

Access follows the usual Django model permissions, so in practice the superuser. Records written by the
site itself (results, logs of answers) can be looked at and deleted, not typed in by hand.
"""
from django.contrib import admin
from django.db import transaction
from django.db.models import F

from judge.models import Comment, HomeworkItem, HomeworkMark, Profile, QuizAnswer, QuizOption, Rating
from judge.utils import quiz_images  # noqa: F401  (removes picture files together with their rows)
from judge.utils import quiz_stats


class RecordAdmin(admin.ModelAdmin):
    """Large tables: no second count of all rows, short pages."""
    show_full_result_count = False
    list_per_page = 50


class SiteRecordAdmin(RecordAdmin):
    """Written by the site: view and delete only."""

    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False


def username(path, title='пользователь'):
    """A column with the login behind the profile at `path`."""
    @admin.display(description=title, ordering=path + '__user__username')
    def column(obj):
        for part in path.split('__'):
            obj = getattr(obj, part)
        return obj.user.username
    return column


# Problems, contests, comments

class ProblemClarificationAdmin(RecordAdmin):
    list_display = ('problem', 'date', 'short')
    list_select_related = ('problem',)
    search_fields = ('problem__code', 'problem__name', 'description')
    raw_id_fields = ('problem',)

    @admin.display(description='Текст')
    def short(self, obj):
        return obj.description[:100]


class LanguageLimitAdmin(RecordAdmin):
    list_display = ('problem', 'language', 'time_limit', 'memory_limit')
    list_filter = ('language',)
    list_select_related = ('problem', 'language')
    search_fields = ('problem__code', 'problem__name')
    raw_id_fields = ('problem',)


class ProblemCodeAliasAdmin(RecordAdmin):
    list_display = ('code', 'problem')
    list_select_related = ('problem',)
    search_fields = ('code', 'problem__code', 'problem__name')
    raw_id_fields = ('problem',)


class RatingAdmin(SiteRecordAdmin):
    list_display = (username('user'), 'contest', 'rank', 'rating', 'performance', 'last_rated')
    list_select_related = ('user__user', 'contest')
    search_fields = ('user__user__username', 'contest__key', 'contest__name')

    def delete_model(self, request, obj):
        with transaction.atomic():
            super().delete_model(request, obj)
            self._restore([obj.user_id])

    def delete_queryset(self, request, queryset):
        users = list(queryset.values_list('user_id', flat=True))
        with transaction.atomic():
            super().delete_queryset(request, queryset)
            self._restore(users)

    def _restore(self, users):
        """The rating shown on the profile is the one of the latest contest that is left."""
        for user_id in set(users):
            latest = Rating.objects.filter(user_id=user_id).order_by('-contest__end_time') \
                .values_list('rating', flat=True).first()
            Profile.objects.filter(id=user_id).update(rating=latest)


class NotificationAdmin(SiteRecordAdmin):
    list_display = (username('recipient', 'получатель'), 'kind', 'created', 'is_read')
    list_filter = ('kind', 'is_read')
    list_select_related = ('recipient__user',)
    search_fields = ('recipient__user__username',)
    fields = ('kind', 'url', 'data', 'is_read', 'created')
    readonly_fields = ('created',)


class PrivateMessageAdmin(SiteRecordAdmin):
    list_display = (username('sender', 'от кого'), username('recipient', 'кому'), 'created', 'reported', 'short')
    list_filter = ('reported',)
    list_select_related = ('sender__user', 'recipient__user')
    search_fields = ('sender__user__username', 'recipient__user__username')
    fields = ('sender', 'recipient', 'text', 'created', 'read_at', 'reported')
    readonly_fields = ('created',)
    raw_id_fields = ('sender', 'recipient')

    @admin.display(description='текст')
    def short(self, obj):
        return obj.text[:80]


class UserBlockAdmin(SiteRecordAdmin):
    list_display = (username('blocker', 'кто'), username('blocked', 'кого'), 'created')
    list_select_related = ('blocker__user', 'blocked__user')
    search_fields = ('blocker__user__username', 'blocked__user__username')


class ContestCheatEventAdmin(RecordAdmin):
    list_display = (username('participation__user'), 'contest', 'kind', 'time', 'counted', 'detail')
    list_filter = ('kind', 'counted')
    list_select_related = ('participation__user__user', 'participation__contest')
    search_fields = ('participation__user__user__username', 'participation__contest__key')
    fields = ('kind', 'counted', 'detail', 'ip', 'time')
    readonly_fields = ('ip', 'time')

    def has_add_permission(self, request):
        return False

    @admin.display(description='Олимпиада')
    def contest(self, obj):
        return obj.participation.contest.name


class ContestMossAdmin(SiteRecordAdmin):
    list_display = ('contest', 'problem', 'language', 'submission_count', 'url')
    list_select_related = ('contest', 'problem')
    search_fields = ('contest__key', 'problem__code')


class ContestQuestionAdmin(RecordAdmin):
    list_display = ('contest', username('author'), 'problem', 'is_announcement', 'is_public', 'time', 'answer_time')
    list_filter = ('is_announcement', 'is_public')
    list_select_related = ('contest', 'author__user', 'problem__problem')
    search_fields = ('contest__key', 'author__user__username', 'text', 'answer')
    raw_id_fields = ('contest', 'problem', 'author', 'answered_by')
    readonly_fields = ('time',)


class CommentVoteAdmin(SiteRecordAdmin):
    list_display = (username('voter'), 'comment_id', 'score')
    list_select_related = ('voter__user',)
    search_fields = ('voter__user__username', '=comment__id')

    def delete_model(self, request, obj):
        with transaction.atomic():
            self._take_back([obj])
            super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        with transaction.atomic():
            self._take_back(queryset)
            super().delete_queryset(request, queryset)

    def _take_back(self, votes):
        for vote in votes:
            Comment.objects.filter(id=vote.comment_id).update(score=F('score') - vote.score)


class RuntimeVersionAdmin(SiteRecordAdmin):
    list_display = ('language', 'judge', 'name', 'version')
    list_filter = ('judge',)
    list_select_related = ('language', 'judge')
    search_fields = ('name', 'language__key')


# Quiz

class OptionInline(admin.TabularInline):
    model = QuizOption
    fields = ('order', 'text', 'image', 'is_correct')
    extra = 0


class QuestionAdmin(RecordAdmin):
    list_display = ('short', 'quiz', 'type', 'order', 'weight')
    list_filter = ('type',)
    list_select_related = ('quiz',)
    search_fields = ('text', 'quiz__title', '=quiz__key')
    raw_id_fields = ('quiz',)
    inlines = [OptionInline]

    @admin.display(description='Вопрос')
    def short(self, obj):
        return obj.text[:80] or '#%d' % obj.pk


class AnswerInline(admin.TabularInline):
    model = QuizAnswer
    fields = ('question_key', 'value', 'is_correct', 'points', 'time_ms')
    readonly_fields = fields
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False


class PlayerAdmin(RecordAdmin):
    """Rename or remove a player of a game; the results themselves come from the game."""
    list_display = ('nickname', 'game', 'profile_name', 'score', 'rank', 'is_removed', 'joined')
    list_filter = ('is_removed',)
    list_select_related = ('game__quiz', 'profile__user')
    search_fields = ('nickname', 'profile__user__username', 'game__pin')
    fields = ('nickname', 'is_removed', 'game', 'profile', 'score', 'rank', 'correct', 'joined')
    readonly_fields = ('game', 'profile', 'score', 'rank', 'correct', 'joined')
    inlines = [AnswerInline]

    def has_add_permission(self, request):
        return False

    @admin.display(description='пользователь', ordering='profile__user__username')
    def profile_name(self, obj):
        return obj.profile.user.username if obj.profile else '—'

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        self._recount([form.instance.game.quiz_id])

    def delete_model(self, request, obj):
        quiz_id = obj.game.quiz_id
        super().delete_model(request, obj)
        self._recount([quiz_id])

    def delete_queryset(self, request, queryset):
        quizzes = list(queryset.values_list('game__quiz_id', flat=True))
        super().delete_queryset(request, queryset)
        self._recount(quizzes)

    def _recount(self, quizzes):
        for quiz_id in set(quizzes):
            transaction.on_commit(lambda quiz_id=quiz_id: quiz_stats.recount_safely(quiz_id))


# Courses

class CourseMarkAdmin(RecordAdmin):
    list_display = (username('enrollment__profile'), 'course', 'lesson', 'period', 'work', 'mark', 'updated')
    list_filter = ('work', 'period')
    list_select_related = ('enrollment__profile__user', 'enrollment__course', 'lesson')
    search_fields = ('enrollment__profile__user__username', 'enrollment__course__title')
    raw_id_fields = ('enrollment', 'lesson', 'given_by')

    @admin.display(description='Курс')
    def course(self, obj):
        return obj.enrollment.course.title


class CourseProgressAdmin(RecordAdmin):
    list_display = (username('enrollment__profile'), 'lesson', 'opened', 'marked_at', 'completed_at')
    list_select_related = ('enrollment__profile__user', 'lesson')
    search_fields = ('enrollment__profile__user__username', 'lesson__title')
    raw_id_fields = ('enrollment', 'lesson')


class CourseAttemptAdmin(SiteRecordAdmin):
    list_display = (username('enrollment__profile'), 'block_id', 'score', 'total', 'created')
    list_select_related = ('enrollment__profile__user',)
    search_fields = ('enrollment__profile__user__username', 'enrollment__course__title')


class CourseAIJobAdmin(SiteRecordAdmin):
    list_display = (username('profile'), 'course', 'status', 'runs', 'created')
    list_filter = ('status',)
    list_select_related = ('profile__user', 'course')
    search_fields = ('profile__user__username', 'course__title')


# Study tools

class HintViewAdmin(SiteRecordAdmin):
    list_display = (username('profile'), 'hint_id', 'opened')
    list_select_related = ('profile__user',)
    search_fields = ('profile__user__username', 'hint__problem__code')


class CardStateAdmin(SiteRecordAdmin):
    list_display = (username('profile'), 'card_id', 'box', 'due', 'reviews', 'correct')
    list_select_related = ('profile__user',)
    search_fields = ('profile__user__username', 'card__deck__title')


class DeckResultAdmin(SiteRecordAdmin):
    list_display = (username('profile'), 'deck', 'score', 'total', 'created')
    list_select_related = ('profile__user', 'deck')
    search_fields = ('profile__user__username', 'deck__title')


class OrtSectionAdmin(RecordAdmin):
    list_display = ('title_ru', 'key', 'order', 'mock_count', 'is_hidden', 'is_deleted')
    search_fields = ('key', 'title_ru')

    def get_readonly_fields(self, request, obj=None):
        return ('key',) if obj else ()  # the questions point at the section by its key


class OrtAttemptAdmin(SiteRecordAdmin):
    list_display = (username('profile'), 'kind', 'section', 'score', 'total', 'started', 'finished')
    list_filter = ('kind', 'language')
    list_select_related = ('profile__user',)
    search_fields = ('profile__user__username',)


class OrtDayAnswerAdmin(SiteRecordAdmin):
    list_display = (username('profile'), 'date', 'question_id', 'chosen', 'is_correct')
    list_filter = ('is_correct',)
    list_select_related = ('profile__user',)
    search_fields = ('profile__user__username',)


class HomeworkItemInline(admin.TabularInline):
    model = HomeworkItem
    fields = ('order', 'kind', 'problem', 'deck', 'lesson', 'ort_section', 'first_only', 'min_questions', 'target')
    raw_id_fields = ('problem', 'deck', 'lesson')
    extra = 0


class HomeworkMarkInline(admin.TabularInline):
    model = HomeworkMark
    fields = ('profile', 'grade', 'comment')
    raw_id_fields = ('profile',)
    extra = 0


class HomeworkAdmin(RecordAdmin):
    list_display = ('title', 'group', 'due', 'is_deleted', 'created')
    list_filter = ('is_deleted',)
    list_select_related = ('group',)
    search_fields = ('title', 'group__title', 'group__code')
    raw_id_fields = ('group',)
    inlines = [HomeworkItemInline, HomeworkMarkInline]


class StudyStatsAdmin(RecordAdmin):
    list_display = (username('profile'), 'xp', 'updated')
    list_select_related = ('profile__user',)
    search_fields = ('profile__user__username',)
    raw_id_fields = ('profile',)

    def has_add_permission(self, request):
        return False


class TeacherProblemAdmin(RecordAdmin):
    list_display = ('problem', username('owner', 'преподаватель'), 'is_deleted', 'created')
    list_filter = ('is_deleted',)
    list_select_related = ('problem', 'owner__user')
    search_fields = ('problem__code', 'problem__name', 'owner__user__username')
    raw_id_fields = ('problem', 'owner')


class AIUsageAdmin(RecordAdmin):
    list_display = (username('profile'), 'day', 'count')
    list_select_related = ('profile__user',)
    search_fields = ('profile__user__username',)
    raw_id_fields = ('profile',)
