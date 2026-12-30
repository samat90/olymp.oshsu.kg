from django.contrib import admin, messages
from django.contrib.auth.admin import GroupAdmin as OldGroupAdmin, UserAdmin as OldUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.forms import BooleanField, CheckboxSelectMultiple, ModelForm, MultipleChoiceField
from django.urls import reverse_lazy
from django.utils.dateformat import format as date_format
from django.utils.html import format_html
from django.utils.timezone import localtime
from django.utils.translation import gettext, gettext_lazy as _, ngettext
from reversion.admin import VersionAdmin

from judge.i18n_thirdparty import live_permissions
from judge.models import IMPLICIT_RIGHTS, Profile, TEACHER_RIGHTS, WebAuthnCredential
from judge.utils import profile_card, roles
from judge.utils.reserved_names import is_reserved
from judge.utils.views import NoBatchDeleteMixin
from judge.widgets import AdminAceWidget, AdminMartorWidget, AdminSelect2Widget


TEACHER_LABEL = _('Преподаватель')
TEACHER_HELP = _('Может создавать курсы и проверять работы слушателей.')
RIGHT_KEYS = [key for key, label in TEACHER_RIGHTS]


def rights_field():
    return MultipleChoiceField(label=_('Права преподавателя'), required=False, choices=TEACHER_RIGHTS,
                               widget=CheckboxSelectMultiple, help_text=_('Действуют, пока отмечено «Преподаватель».'))


def rights_initial(profile):
    if profile is None or profile.teacher_rights is None:
        return list(IMPLICIT_RIGHTS)
    return [key for key in RIGHT_KEYS if key in profile.teacher_rights]


def rights_value(selected):
    """Every ordinary right (or none picked: a teacher without rights makes no sense) is kept as None,
    so rights added to the site later reach the teacher too. Rights given by hand («Тесты») make a list."""
    selected = [key for key in RIGHT_KEYS if key in selected]
    return None if not selected or selected == list(IMPLICIT_RIGHTS) else selected


class ProfileForm(ModelForm):
    rights = rights_field()

    def __init__(self, *args, **kwargs):
        super(ProfileForm, self).__init__(*args, **kwargs)
        if 'rights' in self.fields:
            self.fields['rights'].initial = rights_initial(self.instance if self.instance.pk else None)
        if 'current_contest' in self.base_fields:
            # form.fields['current_contest'] does not exist when the user has only view permission on the model.
            self.fields['current_contest'].queryset = self.instance.contest_history.select_related('contest') \
                .only('contest__name', 'user_id', 'virtual')
            self.fields['current_contest'].label_from_instance = \
                lambda obj: '%s v%d' % (obj.contest.name, obj.virtual) if obj.virtual else obj.contest.name

    class Meta:
        labels = {'is_teacher': TEACHER_LABEL}
        help_texts = {'is_teacher': TEACHER_HELP}
        widgets = {
            'timezone': AdminSelect2Widget,
            'language': AdminSelect2Widget,
            'ace_theme': AdminSelect2Widget,
            'current_contest': AdminSelect2Widget,
            'about': AdminMartorWidget(attrs={'data-markdownfy-url': reverse_lazy('profile_preview')}),
        }


class TimezoneFilter(admin.SimpleListFilter):
    title = _('timezone')
    parameter_name = 'timezone'

    def lookups(self, request, model_admin):
        return Profile.objects.values_list('timezone', 'timezone').distinct().order_by('timezone')

    def queryset(self, request, queryset):
        if self.value() is None:
            return queryset
        return queryset.filter(timezone=self.value())


class WebAuthnInline(admin.TabularInline):
    model = WebAuthnCredential
    readonly_fields = ('cred_id', 'public_key', 'counter')
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False


def short_datetime(value):
    # 16.12.2026 16:11 keeps the date columns of the profile list narrow
    return date_format(localtime(value), 'd.m.Y H:i') if value else None


class ProfileAdmin(NoBatchDeleteMixin, VersionAdmin):
    fields = ('user', 'full_name', 'is_teacher', 'rights', 'is_developer', 'display_rank', 'about', 'organizations',
              'timezone',
              'language',
              'birth_date', 'city', 'country', 'institution', 'grade', 'faculty', 'phone', 'whatsapp', 'telegram',
              'instagram', 'vk', 'github', 'codeforces', 'website', 'visibility', 'ace_theme',
              'math_engine', 'last_access', 'ip', 'mute', 'is_unlisted', 'is_banned_from_problem_voting',
              'username_display_override', 'notes', 'is_totp_enabled', 'user_script', 'current_contest')
    readonly_fields = ('user', 'full_name', 'visibility')
    list_display = ('admin_user_admin', 'email', 'teacher_flag', 'totp_flag', 'timezone_full',
                    'date_joined', 'list_last_access', 'list_ip', 'show_public')
    ordering = ('user__username',)
    search_fields = ('user__username', 'ip', 'user__email')
    list_filter = ('is_teacher', 'is_developer', 'language', TimezoneFilter)
    actions_on_top = True
    actions_on_bottom = True
    form = ProfileForm
    inlines = [WebAuthnInline]

    def has_add_permission(self, request, obj=None):
        return False

    # We can't use has_delete_permission here because we still want user profiles to be
    # deleteable through related objects (i.e. User). Thus, we simply hide the delete button.
    # If an admin wants to go directly to the delete endpoint to delete a profile, more
    # power to them.
    def render_change_form(self, request, context, **kwargs):
        context['show_delete'] = request.user.is_superuser
        return super().render_change_form(request, context, **kwargs)

    def get_queryset(self, request):
        return super(ProfileAdmin, self).get_queryset(request).select_related('user')

    def has_change_permission(self, request, obj=None):
        if obj is not None and roles.is_developer_name(obj.user.username) and not roles.is_developer(request.user):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and roles.is_developer_name(obj.user.username):
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if 'rights' in form.cleaned_data:
            obj.teacher_rights = rights_value(form.cleaned_data['rights'])
        super().save_model(request, obj, form, change)

    def get_fields(self, request, obj=None):
        fields = list(self.fields)
        if not request.user.is_superuser:
            fields.remove('is_developer')  # only the superuser names the developer of the site
        if request.user.has_perm('judge.totp'):
            fields.insert(fields.index('is_totp_enabled') + 1, 'totp_key')
            fields.insert(fields.index('totp_key') + 1, 'scratch_codes')
        return tuple(fields)

    def get_readonly_fields(self, request, obj=None):
        fields = self.readonly_fields
        if not request.user.has_perm('judge.totp'):
            fields += ('is_totp_enabled',)
        return fields

    def get_actions(self, request):
        actions = super(ProfileAdmin, self).get_actions(request)

        names = ['recalculate_points', 'mute_users']
        if self.has_change_permission(request):
            names += ['make_teachers', 'remove_teachers']  # teacher status lets a user create courses
        for action in names:
            func, name, desc = self.get_action(action)
            actions[name] = (func, name, desc)

        if request.user.has_perm('judge.deactivate_users') or \
                request.user.has_perm('auth.change_user'):
            func, name, desc = self.get_action('deactivate_users')
            actions[name] = (func, name, desc)

        return actions

    @admin.display(description=_('Фамилия и имя'))
    def full_name(self, obj):
        return ' '.join(part for part in (obj.user.last_name, obj.user.first_name) if part) or '—'

    @admin.display(description=_('Что видно всем в анкете'))
    def visibility(self, obj):
        shown = [str(profile_card.LABELS[key]) for key in profile_card.KEYS if profile_card.is_public(obj, key)]
        hidden = [str(profile_card.LABELS[key]) for key in profile_card.KEYS if not profile_card.is_public(obj, key)]
        return _('Видно всем: %s. Только владельцу и администраторам: %s.') % (
            ', '.join(shown) or '—', ', '.join(hidden) or '—')

    @admin.display(description=_('Учитель'), ordering='is_teacher', boolean=True)
    def teacher_flag(self, obj):
        return obj.is_teacher

    @admin.display(description='')
    def show_public(self, obj):
        return format_html('<a href="{0}" style="white-space:nowrap;">{1}</a>',
                           obj.get_absolute_url(), gettext('View on site'))

    @admin.display(description=_('user'), ordering='user__username')
    def admin_user_admin(self, obj):
        return obj.username

    @admin.display(description=_('email'), ordering='user__email')
    def email(self, obj):
        return obj.user.email

    @admin.display(description='2FA', ordering='is_totp_enabled', boolean=True)
    def totp_flag(self, obj):
        return obj.is_totp_enabled

    @admin.display(description=_('Последний вход'), ordering='last_access')
    def list_last_access(self, obj):
        return short_datetime(obj.last_access)

    @admin.display(description='IP', ordering='ip', empty_value='—')
    def list_ip(self, obj):
        return obj.ip

    @admin.display(description=_('Пояс'), ordering='timezone')
    def timezone_full(self, obj):
        return obj.timezone

    @admin.display(description=_('Регистрация'), ordering='user__date_joined')
    def date_joined(self, obj):
        return short_datetime(obj.user.date_joined)

    @admin.display(description=_('Recalculate scores'))
    def recalculate_points(self, request, queryset):
        count = 0
        for profile in queryset:
            profile.calculate_points()
            count += 1
        self.message_user(request, ngettext('%d user had scores recalculated.',
                                            '%d users had scores recalculated.',
                                            count) % count)

    @admin.display(description=_('Deactivate users'))
    def deactivate_users(self, request, queryset):
        queryset = untouchable_excluded(request, queryset, 'user__')
        if not request.user.has_perm('judge.deactivate_users') and not request.user.has_perm('auth.change_user'):
            self.message_user(request, gettext('You do not have permission to deactivate users.'), level=messages.ERROR)
            return

        count = 0
        for profile in queryset.select_related('user'):
            profile.user.is_active = False
            profile.user.save()
            count += 1
        self.message_user(request, ngettext('%d user was banned.',
                                            '%d users were banned.',
                                            count) % count)

    @admin.display(description=_('Сделать преподавателями'))
    def make_teachers(self, request, queryset):
        queryset = untouchable_excluded(request, queryset, 'user__')
        self.message_user(request, _('Преподавателей назначено: %d') % queryset.update(is_teacher=True))

    @admin.display(description=_('Снять статус преподавателя'))
    def remove_teachers(self, request, queryset):
        queryset = untouchable_excluded(request, queryset, 'user__')
        self.message_user(request, _('Статус снят у: %d') % queryset.update(is_teacher=False))

    @admin.display(description=_('Mute users'))
    def mute_users(self, request, queryset):
        queryset = untouchable_excluded(request, queryset, 'user__')
        count = queryset.update(mute=True)
        self.message_user(request, ngettext('%d user was muted.',
                                            '%d users were muted.',
                                            count) % count)

    def get_form(self, request, obj=None, **kwargs):
        form = super(ProfileAdmin, self).get_form(request, obj, **kwargs)
        if 'user_script' in form.base_fields:
            # form.base_fields['user_script'] does not exist when the user has only view permission on the model.
            form.base_fields['user_script'].widget = AdminAceWidget(
                mode='javascript', theme=request.profile.resolved_ace_theme,
            )
        return form


def clean_new_username(form):
    username = form.cleaned_data.get('username')
    if username != getattr(form.instance, 'username', None) and is_reserved(username):
        from django.core.exceptions import ValidationError
        raise ValidationError(User._meta.get_field('username').error_messages['unique'], code='unique')
    return username


class UserAddForm(AdminUserCreationForm):
    def clean_username(self):
        clean = getattr(super(), 'clean_username', None)
        if clean:
            clean()
        return clean_new_username(self)


class UserForm(UserChangeForm):
    """The user page also sets the teacher status, so nobody has to look for it in the profile."""
    is_teacher = BooleanField(label=TEACHER_LABEL, required=False, help_text=TEACHER_HELP)
    rights = rights_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        profile = None
        if self.instance.pk:
            profile = Profile.objects.filter(user_id=self.instance.pk).only('is_teacher', 'teacher_rights').first()
        self.fields['is_teacher'].initial = bool(profile and profile.is_teacher)
        self.fields['rights'].initial = rights_initial(profile)

    def clean_username(self):
        return clean_new_username(self)


class GroupAdmin(OldGroupAdmin):
    def formfield_for_manytomany(self, db_field, request=None, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == 'permissions':
            field.queryset = live_permissions(field.queryset)
        return field


def untouchable_excluded(request, queryset, prefix=''):
    """Developer accounts are changed only by developers."""
    if roles.is_developer(request.user):
        return queryset
    return queryset.exclude(**{prefix + 'username__in': roles.developer_names()})


class UserAdmin(OldUserAdmin):
    form = UserForm
    add_form = UserAddForm
    fieldsets = ((_('Роль на сайте'), {'fields': ('is_teacher', 'rights')}),) + tuple(OldUserAdmin.fieldsets)
    list_display = OldUserAdmin.list_display + ('teacher_flag',)
    list_filter = ('profile__is_teacher',) + tuple(OldUserAdmin.list_filter)
    list_select_related = ('profile',)
    actions = ['make_teachers', 'remove_teachers']

    # Rights that only a developer may hand out; otherwise a staff member could raise their own.
    SUPERUSER_ONLY = ('is_superuser', 'is_staff', 'groups', 'user_permissions')

    def formfield_for_manytomany(self, db_field, request=None, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == 'user_permissions':
            field.queryset = live_permissions(field.queryset)
        return field

    def get_readonly_fields(self, request, obj=None):
        fields = tuple(super().get_readonly_fields(request, obj))
        if not roles.is_developer(request.user):
            fields += self.SUPERUSER_ONLY
        return fields

    def get_deleted_objects(self, objs, request):
        """The admin's own history of an account goes with it when a developer deletes the account."""
        deleted, counts, perms_needed, protected = super().get_deleted_objects(objs, request)
        if roles.is_developer(request.user):
            from django.contrib.admin.models import LogEntry
            perms_needed = set(perms_needed) - {str(LogEntry._meta.verbose_name)}
        return deleted, counts, perms_needed, protected

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        if obj is not None and roles.is_developer_name(obj.username) and not roles.is_developer(request.user):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        if obj is not None and roles.is_developer_name(obj.username):
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset.exclude(username__in=roles.developer_names()))

    def user_change_password(self, request, id, form_url=''):
        user = self.get_object(request, id)
        if user is not None and user.is_superuser and not request.user.is_superuser:
            raise PermissionDenied
        if user is not None and roles.is_developer_name(user.username) and not roles.is_developer(request.user):
            raise PermissionDenied
        return super().user_change_password(request, id, form_url)

    @admin.display(description=TEACHER_LABEL, ordering='profile__is_teacher', boolean=True)
    def teacher_flag(self, obj):
        profile = getattr(obj, 'profile', None)
        return bool(profile and profile.is_teacher)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            Profile.objects.create(user=obj)
        elif 'is_teacher' in form.cleaned_data:
            Profile.objects.filter(user=obj).update(is_teacher=form.cleaned_data['is_teacher'],
                                                    teacher_rights=rights_value(form.cleaned_data.get('rights', [])))

    @admin.action(description=_('Сделать преподавателями'), permissions=['change'])
    def make_teachers(self, request, queryset):
        queryset = untouchable_excluded(request, queryset)
        self.message_user(request, _('Преподавателей назначено: %d') % Profile.objects.filter(user__in=queryset)
                          .update(is_teacher=True))

    @admin.action(description=_('Снять статус преподавателя'), permissions=['change'])
    def remove_teachers(self, request, queryset):
        queryset = untouchable_excluded(request, queryset)
        self.message_user(request, _('Статус снят у: %d') % Profile.objects.filter(user__in=queryset)
                          .update(is_teacher=False))
