from django.contrib import admin
from django.utils import timezone

from judge.models import Card, GroupMember


class GroupMemberInline(admin.TabularInline):
    model = GroupMember
    fields = ('profile', 'is_removed', 'joined')
    readonly_fields = ('joined',)
    raw_id_fields = ('profile',)
    extra = 0


class StudyGroupAdmin(admin.ModelAdmin):
    list_display = ('title', 'teacher', 'code', 'subject', 'is_archived', 'created')
    list_filter = ('is_archived',)
    search_fields = ('title', 'code', 'teacher__user__username')
    raw_id_fields = ('teacher',)
    inlines = [GroupMemberInline]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('teacher__user')

    def has_add_permission(self, request):
        return False  # classes are made on the site: /classes/

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser  # classes keep marks: normally they go to the archive instead


class OrtPassageAdmin(admin.ModelAdmin):
    list_display = ('title', 'language', 'key')
    list_filter = ('language',)
    search_fields = ('title', 'text', 'key')
    readonly_fields = ('author', 'edited_at', 'edited_by')

    def save_model(self, request, obj, form, change):
        obj.edited_at, obj.edited_by = timezone.now(), request.profile  # load_ort leaves it alone now
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class OrtQuestionAdmin(admin.ModelAdmin):
    """Turn a wrong question off with "in use" instead of deleting it: finished tests keep showing it."""
    list_display = ('key', 'section', 'language', 'topic', 'short_text', 'is_active')
    list_filter = ('language', 'section', 'is_active')
    search_fields = ('key', 'text', 'topic')
    raw_id_fields = ('passage',)
    readonly_fields = ('author', 'edited_at', 'edited_by', 'verified_at', 'verified_by')

    def save_model(self, request, obj, form, change):
        obj.edited_at, obj.edited_by = timezone.now(), request.profile  # load_ort leaves it alone now
        super().save_model(request, obj, form, change)

    @admin.display(description='Вопрос')
    def short_text(self, obj):
        return obj.text[:80]

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class CardInline(admin.TabularInline):
    model = Card
    fields = ('order', 'front', 'back')
    extra = 0


class DeckAdmin(admin.ModelAdmin):
    list_display = ('title', 'subject', 'author', 'cards_count', 'access', 'is_hidden', 'is_deleted', 'updated')
    list_filter = ('is_hidden', 'is_deleted', 'access', 'language')
    search_fields = ('title', 'subject', 'key', 'author__user__username')
    raw_id_fields = ('author',)
    readonly_fields = ('cards_count', 'key')
    inlines = [CardInline]
    actions = ['hide', 'show']

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('author__user')

    def has_add_permission(self, request):
        return False

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recount()

    @admin.action(description='Скрыть выбранные наборы')
    def hide(self, request, queryset):
        queryset.update(is_hidden=True)

    @admin.action(description='Вернуть выбранные наборы')
    def show(self, request, queryset):
        queryset.update(is_hidden=False)


class UserAchievementAdmin(admin.ModelAdmin):
    list_display = ('profile', 'key', 'earned')
    list_filter = ('key',)
    search_fields = ('profile__user__username',)
    raw_id_fields = ('profile',)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('profile__user')


class DailyProblemAdmin(admin.ModelAdmin):
    """Set a problem for any date; dates without an entry are chosen automatically on that day."""
    list_display = ('date', 'problem', 'is_manual')
    list_filter = ('is_manual',)
    raw_id_fields = ('problem',)
    date_hierarchy = 'date'

    def save_model(self, request, obj, form, change):
        obj.is_manual = True
        super().save_model(request, obj, form, change)

    def get_fields(self, request, obj=None):
        return ('date', 'problem')


class DailyActivityAdmin(admin.ModelAdmin):
    list_display = ('profile', 'date', 'source')
    list_filter = ('source',)
    search_fields = ('profile__user__username',)
    raw_id_fields = ('profile',)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('profile__user')
