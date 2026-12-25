from django.contrib import admin

from judge.models import GroupMember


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
