"""«Олимп Класс» in the admin: only the developers see it (DEVELOPER_ONLY), and their opening of these pages goes to
the activity log (PRIVATE), as with private messages."""
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from judge.admin.records import RecordAdmin, SiteRecordAdmin, username
from judge.utils import computers as logic


class ComputerAdmin(RecordAdmin):
    list_display = ('name', username('owner', _('Преподаватель')), 'group', 'online', 'locked', 'user_name',
                    'version', 'os', 'last_seen', 'manage')
    list_filter = ('locked',)
    list_select_related = ('owner__user', 'group')
    search_fields = ('name', 'owner__user__username', 'user_name', 'lan_ip')
    fields = ('owner', 'group', 'name', 'locked', 'machine', 'os', 'version', 'user_name', 'lan_ip', 'screen',
              'created', 'last_seen')
    readonly_fields = ('machine', 'os', 'version', 'user_name', 'lan_ip', 'screen', 'created', 'last_seen')
    raw_id_fields = ('owner',)

    def has_add_permission(self, request):
        return False

    @admin.display(description=_('В сети'), boolean=True)
    def online(self, obj):
        return obj.id in logic.online_ids([obj])

    @admin.display(description=_('Управление'))
    def manage(self, obj):
        return format_html('<a href="{}">{}</a>', reverse('pc_view', args=[obj.id]), _('Открыть'))


class PcGroupAdmin(RecordAdmin):
    list_display = ('name', username('owner', _('Преподаватель')), 'created')
    list_select_related = ('owner__user',)
    search_fields = ('name', 'owner__user__username')
    raw_id_fields = ('owner',)


class PcActionAdmin(SiteRecordAdmin):
    list_display = ('created', 'computer_name', 'owner_name', 'actor_name', 'kind', 'detail', 'ip')
    list_filter = ('kind',)
    list_select_related = ('owner__user', 'actor__user')
    search_fields = ('computer_name', 'owner__user__username', 'actor__user__username', 'detail')

    @admin.display(description=_('Чей компьютер'), ordering='owner__user__username')
    def owner_name(self, obj):
        return obj.owner.user.username if obj.owner else ''

    @admin.display(description=_('Кто'), ordering='actor__user__username')
    def actor_name(self, obj):
        return obj.actor.user.username if obj.actor else ''


class PcCodeAdmin(RecordAdmin):
    list_display = ('code', username('owner', _('Преподаватель')), 'created')
    list_select_related = ('owner__user',)
    search_fields = ('code', 'owner__user__username')
    raw_id_fields = ('owner',)
