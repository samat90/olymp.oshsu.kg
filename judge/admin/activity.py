from django.contrib import admin

from judge.models import ActivityLog


class ActivityLogAdmin(admin.ModelAdmin):
    """Read only for everybody: a log that can be edited proves nothing."""
    list_display = ('time', 'username', 'level', 'action', 'model', 'object_repr', 'fields', 'ip')
    list_filter = ('level', 'action', 'model')
    search_fields = ('username', 'object_repr', 'object_id', 'path', 'ip')
    date_hierarchy = 'time'
    readonly_fields = [f.name for f in ActivityLog._meta.fields]
    list_display_links = ('time',)
    list_per_page = 100
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_model_perms(self, request):
        # Shown in the menu although nothing in it can be changed.
        return {'view': self.has_view_permission(request)}

