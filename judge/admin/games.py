from django.contrib import admin

from judge.admin.records import SiteRecordAdmin, username


class PyLandProgressAdmin(SiteRecordAdmin):
    list_display = (username('profile'), 'level', 'stars', 'updated')
    list_filter = ('stars',)
    search_fields = ('profile__user__username', 'level')
    list_select_related = ('profile__user',)


class PyLandProjectAdmin(admin.ModelAdmin):
    """Moderation of the gallery; the same hide and show buttons are on the project page."""

    list_display = ('title', username('author', 'автор'), 'is_public', 'is_hidden', 'is_deleted', 'updated')
    list_filter = ('is_public', 'is_hidden', 'is_deleted')
    search_fields = ('title', 'author__user__username', 'code')
    list_select_related = ('author__user',)
    raw_id_fields = ('author',)
    readonly_fields = ('key', 'created', 'updated')
    actions = ('hide', 'show')

    @admin.action(description='Скрыть из галереи', permissions=['change'])
    def hide(self, request, queryset):
        queryset.update(is_hidden=True)

    @admin.action(description='Показать', permissions=['change'])
    def show(self, request, queryset):
        queryset.update(is_hidden=False)
