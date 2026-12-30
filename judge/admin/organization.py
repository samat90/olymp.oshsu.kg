from django.contrib import admin, messages
from django.db.models import Q
from django.forms import ModelForm
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext, gettext_lazy as _
from reversion.admin import VersionAdmin

from judge.models import Organization
from judge.utils.institution_search import institution_slug
from judge.widgets import AdminHeavySelect2MultipleWidget, AdminHeavySelect2Widget, AdminMartorWidget


class ClassForm(ModelForm):
    class Meta:
        widgets = {
            'admins': AdminHeavySelect2MultipleWidget(data_view='profile_select2'),
        }


class ClassAdmin(VersionAdmin):
    fields = ('name', 'slug', 'organization', 'is_active', 'access_code', 'admins', 'description', 'members')
    list_display = ('name', 'organization', 'is_active')
    prepopulated_fields = {'slug': ('name',)}
    form = ClassForm

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if not request.user.has_perm('judge.edit_all_organization'):
            queryset = queryset.filter(
                Q(admins__id=request.profile.id) |
                Q(organization__admins__id=request.profile.id),
            ).distinct()
        return queryset

    def has_add_permission(self, request):
        return request.user.is_superuser or (
            request.user.has_perm('judge.add_class') and
            Organization.objects.filter(admins__id=request.profile.id).exists())

    def has_change_permission(self, request, obj=None):
        if not request.user.has_perm('judge.change_class'):
            return False
        if request.user.has_perm('judge.edit_all_organization') or obj is None:
            return True
        return (obj.admins.filter(id=request.profile.id).exists() or
                obj.organization.admins.filter(id=request.profile.id).exists())

    def get_readonly_fields(self, request, obj=None):
        fields = []
        if obj:
            fields.append('organization')
            if not (request.user.is_superuser or
                    obj.organization.admins.filter(id=request.profile.id).exists()):
                fields.append('admins')
        return fields

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change, **kwargs)
        if 'organization' in form.base_fields and not request.user.is_superuser:
            form.base_fields['organization'].queryset = Organization.objects.filter(admins__id=request.profile.id)
        return form


class OrganizationForm(ModelForm):
    class Meta:
        widgets = {
            'admins': AdminHeavySelect2MultipleWidget(data_view='profile_select2'),
            'about': AdminMartorWidget(attrs={'data-markdownfy-url': reverse_lazy('organization_preview')}),
        }


class OrganizationAdmin(VersionAdmin):
    readonly_fields = ('creation_date',)
    fields = ('name', 'slug', 'short_name', 'kind', 'city', 'aliases', 'is_open', 'class_required', 'about',
              'logo_override_image', 'slots', 'creation_date', 'admins')
    list_display = ('name', 'short_name', 'kind', 'city', 'is_open', 'slots', 'show_public')
    list_filter = ('kind',)
    search_fields = ('name', 'short_name', 'aliases', 'city')
    prepopulated_fields = {'slug': ('name',)}
    actions_on_top = True
    actions_on_bottom = True
    form = OrganizationForm

    @admin.display(description='')
    def show_public(self, obj):
        return format_html('<a href="{0}" style="white-space:nowrap;">{1}</a>',
                           obj.get_absolute_url(), gettext('View on site'))

    def get_readonly_fields(self, request, obj=None):
        fields = self.readonly_fields
        if not request.user.has_perm('judge.organization_admin'):
            return fields + ('admins', 'is_open', 'slots', 'class_required')
        return fields

    def get_queryset(self, request):
        queryset = Organization.objects.all()
        if request.user.has_perm('judge.edit_all_organization'):
            return queryset
        else:
            return queryset.filter(admins=request.profile.id)

    def has_change_permission(self, request, obj=None):
        if not request.user.has_perm('judge.change_organization'):
            return False
        if request.user.has_perm('judge.edit_all_organization') or obj is None:
            return True
        return obj.admins.filter(id=request.profile.id).exists()


class OrganizationRequestAdmin(admin.ModelAdmin):
    list_display = ('username', 'organization', 'state', 'time')
    readonly_fields = ('user', 'organization', 'state', 'request_class')

    @admin.display(description=_('username'), ordering='user__user__username')
    def username(self, obj):
        return obj.user.user.username


class InstitutionRequestForm(ModelForm):
    class Meta:
        widgets = {
            'organization': AdminHeavySelect2Widget(data_view='institution_select2', attrs={'style': 'width:400px'}),
        }


class InstitutionRequestAdmin(admin.ModelAdmin):
    """People who could not find their school, college or university: add it to the list or point to an existing one."""
    list_display = ('name', 'city', 'kind', 'username', 'status', 'suggested', 'from_old_profile', 'created')
    list_filter = ('status', 'kind', 'from_old_profile')
    search_fields = ('name', 'city', 'profile__user__username')
    readonly_fields = ('profile', 'created', 'reviewed', 'from_old_profile')
    fields = ('profile', 'name', 'city', 'kind', 'status', 'organization', 'from_old_profile', 'created', 'reviewed')
    actions = ('approve_as_new', 'merge_into_chosen', 'reject')
    form = InstitutionRequestForm

    def has_module_permission(self, request):
        return request.user.has_perm('judge.edit_all_organization')

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('judge.edit_all_organization')

    def has_change_permission(self, request, obj=None):
        return request.user.has_perm('judge.edit_all_organization')

    def has_add_permission(self, request):
        return False

    @admin.display(description=_('username'), ordering='profile__user__username')
    def username(self, obj):
        return obj.profile.user.username

    @admin.display(description=_('Куда отнести'))
    def suggested(self, obj):
        return obj.organization or ''

    @admin.action(description=_('Добавить в список как новую и отметить пользователя'))
    def approve_as_new(self, request, queryset):
        done = 0
        for item in queryset.filter(status='pending'):
            org = Organization.objects.filter(name__iexact=item.name, kind__in=Organization.INSTITUTION_KINDS).first()
            if org is None:
                org = Organization.objects.create(
                    name=item.name, slug=institution_slug(item.name), short_name=item.name[:20], kind=item.kind,
                    city=item.city, about=item.name, is_open=True,
                )
            move_into(item, org, 'approved')
            done += 1
        self.message_user(request, gettext('Добавлено: %d.') % done, messages.SUCCESS)

    @admin.action(description=_('Объединить с выбранной организацией (поле «Организация»)'))
    def merge_into_chosen(self, request, queryset):
        done = skipped = 0
        for item in queryset.filter(status='pending'):
            if item.organization is None:
                skipped += 1
                continue
            move_into(item, item.organization, 'merged')
            done += 1
        self.message_user(request, gettext('Объединено: %d.') % done, messages.SUCCESS)
        if skipped:
            self.message_user(request, gettext('Пропущено без выбранной организации: %d.') % skipped, messages.WARNING)

    @admin.action(description=_('Отклонить'))
    def reject(self, request, queryset):
        count = queryset.filter(status='pending').update(status='rejected', reviewed=timezone.now())
        self.message_user(request, gettext('Отклонено: %d.') % count, messages.SUCCESS)


def move_into(item, org, status):
    """Put the person into the organization, show its name in the profile and close the request."""
    profile = item.profile
    profile.organizations.remove(*profile.organizations.filter(kind__in=Organization.INSTITUTION_KINDS)
                                 .exclude(pk=org.pk))
    profile.organizations.add(org)
    profile.institution = org.name
    profile.save(update_fields=['institution'])
    item.organization = org
    item.status = status
    item.reviewed = timezone.now()
    item.save(update_fields=['organization', 'status', 'reviewed'])
