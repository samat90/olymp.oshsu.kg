from django.contrib import admin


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
