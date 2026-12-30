"""Admin of the section «Тесты»: tests, attempts and answers, events, decisions, appeals, AI keys and limits."""
from django import forms
from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from judge.models import (AICheckAllowance, AICheckUsage, AIKey, Exam, ExamAnswer, ExamAppeal, ExamAttempt,
                          ExamBlock, ExamDecision, ExamEvent, ExamSimilarity, ExamTemplate)
from judge.utils.exams import KINDS, recount


def user_link(profile):
    if profile is None:
        return '—'
    return format_html('<a href="{}">{}</a>', reverse('user_page', args=[profile.user.username]),
                       profile.user.username)


class KindFilter(admin.SimpleListFilter):
    title = _('тип')
    parameter_name = 'kind'

    def lookups(self, request, model_admin):
        return KINDS

    def queryset(self, request, queryset):
        return queryset.filter(kind=self.value()) if self.value() else queryset


class ExamForm(forms.ModelForm):
    kind = forms.ChoiceField(label=_('Тип'), choices=KINDS)

    class Meta:
        model = Exam
        fields = '__all__'


class ExamBlockInline(admin.TabularInline):
    model = ExamBlock
    extra = 0
    fields = ('order', 'source', 'topic', 'difficulty', 'count', 'points')


class ExamAdmin(admin.ModelAdmin):
    form = ExamForm
    list_display = ('title', 'code', 'author_link', 'kind_name', 'mode', 'is_open', 'is_hidden', 'is_deleted',
                    'attempt_count', 'updated')
    list_filter = (KindFilter, 'mode', 'is_open', 'is_hidden', 'is_deleted')
    search_fields = ('title', 'code', 'key', 'author__user__username')
    list_select_related = ('author__user',)
    raw_id_fields = ('author', 'pool', 'group')
    date_hierarchy = 'updated'
    readonly_fields = ('site_links', 'created', 'updated')
    fieldsets = (
        (None, {'fields': ('title', 'description', 'author', 'site_links', 'key', 'code', 'pool', 'group', 'kind',
                           'mode')}),
        (_('Доступ'), {'fields': ('is_open', 'opens_at', 'closes_at', 'is_hidden', 'is_deleted', 'reminded',
                                  'done_notified')}),
        (_('Настройки (JSON)'), {'classes': ('collapse',), 'fields': ('settings', 'live')}),
        (_('Время'), {'fields': ('created', 'updated')}),
    )
    inlines = (ExamBlockInline,)
    actions = ('hide', 'unhide', 'close', 'restore')

    @admin.display(description=_('Автор'), ordering='author__user__username')
    def author_link(self, obj):
        return user_link(obj.author)

    @admin.display(description=_('Тип'), ordering='kind')
    def kind_name(self, obj):
        return dict(KINDS).get(obj.kind, obj.kind)

    @admin.display(description=_('Попыток'))
    def attempt_count(self, obj):
        return obj.attempts.count()

    @admin.display(description=_('На сайте'))
    def site_links(self, obj):
        if not obj.pk:
            return '—'
        return format_html(_('<a href="{}">страница формы</a> · <a href="{}">ответы</a> · <a href="{}">ученику</a>'),
                           reverse('exam_dashboard', args=[obj.key]), reverse('exam_answers', args=[obj.key]),
                           reverse('exam_start', args=[obj.code]))

    @admin.action(description=_('Скрыть выбранные формы'))
    def hide(self, request, queryset):
        self.message_user(request, _('Скрыто: %d') % queryset.update(is_hidden=True), messages.SUCCESS)

    @admin.action(description=_('Показать выбранные формы'))
    def unhide(self, request, queryset):
        self.message_user(request, _('Показано: %d') % queryset.update(is_hidden=False), messages.SUCCESS)

    @admin.action(description=_('Закрыть приём ответов'))
    def close(self, request, queryset):
        self.message_user(request, _('Закрыто: %d') % queryset.update(is_open=False), messages.SUCCESS)

    @admin.action(description=_('Вернуть удалённые автором'))
    def restore(self, request, queryset):
        self.message_user(request, _('Восстановлено: %d') % queryset.update(is_deleted=False), messages.SUCCESS)


class ExamAnswerInline(admin.TabularInline):
    model = ExamAnswer
    extra = 0
    fields = ('index', 'question_key', 'value', 'auto_points', 'final_points', 'needs_review', 'ai_status',
              'ai_points', 'teacher_comment')
    readonly_fields = ('index', 'question_key')
    show_change_link = True


class ExamEventInline(admin.TabularInline):
    model = ExamEvent
    extra = 0
    fields = ('time', 'kind', 'counted', 'detail', 'ip')


class ExamDecisionInline(admin.TabularInline):
    model = ExamDecision
    extra = 0
    fields = ('action', 'points', 'reason', 'teacher', 'time')
    readonly_fields = ('time',)
    raw_id_fields = ('teacher',)


class ExamAttemptAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'exam', 'number', 'status', 'score', 'max_score', 'grade', 'events', 'started')
    list_filter = ('status',)
    search_fields = ('exam__title', 'exam__code', 'profile__user__username', 'guest_name', 'guest_group')
    list_select_related = ('exam', 'profile__user')
    raw_id_fields = ('exam', 'profile')
    date_hierarchy = 'started'
    readonly_fields = ('started',)
    inlines = (ExamAnswerInline, ExamEventInline, ExamDecisionInline)
    actions = ('recount_attempts', 'allow_retake')

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if form.instance.status != ExamAttempt.ACTIVE:
            recount(form.instance)

    @admin.action(description=_('Пересчитать баллы и оценки'))
    def recount_attempts(self, request, queryset):
        for attempt in queryset.exclude(status=ExamAttempt.ACTIVE):
            recount(attempt)
        self.message_user(request, _('Пересчитано'), messages.SUCCESS)

    @admin.action(description=_('Разрешить ещё одну попытку'))
    def allow_retake(self, request, queryset):
        self.message_user(request, _('Разрешено: %d') % queryset.update(may_retake=True), messages.SUCCESS)


class ExamAnswerAdmin(admin.ModelAdmin):
    list_display = ('attempt', 'index', 'auto_points', 'final_points', 'needs_review', 'ai_status', 'ai_points',
                    'is_fast')
    list_filter = ('needs_review', 'ai_status', 'is_fast')
    search_fields = ('attempt__exam__title', 'attempt__exam__code', 'attempt__profile__user__username',
                     'attempt__guest_name')
    list_select_related = ('attempt__exam', 'attempt__profile__user')
    raw_id_fields = ('attempt', 'graded_by')

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.attempt.status != ExamAttempt.ACTIVE:
            recount(obj.attempt)


class ExamEventAdmin(admin.ModelAdmin):
    list_display = ('attempt', 'kind', 'time', 'counted', 'detail', 'ip')
    list_filter = ('kind', 'counted')
    search_fields = ('attempt__exam__code', 'attempt__profile__user__username', 'attempt__guest_name')
    list_select_related = ('attempt__exam', 'attempt__profile__user')
    raw_id_fields = ('attempt',)
    date_hierarchy = 'time'


class ExamDecisionAdmin(admin.ModelAdmin):
    list_display = ('attempt', 'action', 'points', 'reason', 'teacher', 'time')
    list_filter = ('action',)
    search_fields = ('attempt__exam__code', 'attempt__profile__user__username', 'reason')
    list_select_related = ('attempt__exam', 'attempt__profile__user', 'teacher__user')
    raw_id_fields = ('attempt', 'teacher')


class ExamAppealAdmin(admin.ModelAdmin):
    list_display = ('answer', 'status', 'created', 'replied')
    list_filter = ('status',)
    search_fields = ('text', 'reply', 'answer__attempt__exam__code', 'answer__attempt__profile__user__username')
    list_select_related = ('answer__attempt__exam', 'answer__attempt__profile__user')
    raw_id_fields = ('answer',)


class ExamSimilarityAdmin(admin.ModelAdmin):
    list_display = ('exam', 'question_key', 'first', 'second', 'score')
    search_fields = ('exam__title', 'exam__code')
    list_select_related = ('exam', 'first__attempt__profile__user', 'second__attempt__profile__user')
    raw_id_fields = ('exam', 'first', 'second')


class ExamTemplateAdmin(admin.ModelAdmin):
    list_display = ('title', 'author', 'kind', 'mode', 'created')
    search_fields = ('title', 'author__user__username')
    list_select_related = ('author__user',)
    raw_id_fields = ('author',)


class AIKeyAdmin(admin.ModelAdmin):
    """Developers only (judge/admin/__init__.py). The key itself is never shown."""
    list_display = ('__str__', 'added_by', 'key_tail', 'model', 'priority', 'is_active', 'for_generation',
                    'for_checks', 'shared', 'used_today', 'daily_limit', 'blocked_until', 'last_error')
    list_editable = ('priority', 'is_active', 'for_generation', 'for_checks', 'shared')
    list_filter = ('provider', 'is_active', 'for_generation', 'for_checks', 'shared')
    search_fields = ('note', 'owner__user__username', 'model')
    list_select_related = ('owner__user',)
    raw_id_fields = ('owner',)
    readonly_fields = ('used_today', 'day', 'last_error', 'created')
    fields = ('provider', 'model', 'base_url', 'key', 'owner', 'note', 'priority', 'is_active', 'for_generation',
              'for_checks', 'shared', 'daily_limit', 'blocked_until', 'used_today', 'day', 'last_error', 'created')

    @admin.display(description=_('Кто добавил'), ordering='owner__user__username')
    def added_by(self, obj):
        return obj.owner.user.username if obj.owner else _('сайт')

    @admin.display(description=_('key'))
    def key_tail(self, obj):
        return obj.tail()

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if 'key' in form.base_fields:
            # The key is never shown back: an empty field keeps the saved one.
            form.base_fields['key'].widget = forms.PasswordInput(render_value=False)
            form.base_fields['key'].required = obj is None
            form.base_fields['key'].help_text = _('Ключ не показывается. Оставьте пустым, чтобы не менять.')
        return form

    def save_model(self, request, obj, form, change):
        if change and not form.cleaned_data.get('key'):
            obj.key = AIKey.objects.get(pk=obj.pk).key
        super().save_model(request, obj, form, change)


class AICheckUsageAdmin(admin.ModelAdmin):
    list_display = ('profile', 'day', 'count')
    search_fields = ('profile__user__username',)
    list_select_related = ('profile__user',)
    raw_id_fields = ('profile',)
    date_hierarchy = 'day'


class AICheckAllowanceAdmin(admin.ModelAdmin):
    list_display = ('profile', 'daily_limit')
    search_fields = ('profile__user__username',)
    list_select_related = ('profile__user',)
    raw_id_fields = ('profile',)


EXAM_ADMINS = (
    (Exam, ExamAdmin), (ExamAttempt, ExamAttemptAdmin), (ExamAnswer, ExamAnswerAdmin), (ExamEvent, ExamEventAdmin),
    (ExamDecision, ExamDecisionAdmin), (ExamAppeal, ExamAppealAdmin), (ExamSimilarity, ExamSimilarityAdmin),
    (ExamTemplate, ExamTemplateAdmin),
    (AIKey, AIKeyAdmin), (AICheckUsage, AICheckUsageAdmin), (AICheckAllowance, AICheckAllowanceAdmin),
)
