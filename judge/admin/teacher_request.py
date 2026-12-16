"""Requests for the teacher status: the list, and one page per request to approve or reject it."""
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from judge.models import EXPLICIT_RIGHTS, TEACHER_RIGHTS, TeacherRequest
from judge.utils import teacher_request as logic

STATUS_COLORS = {TeacherRequest.PENDING: '#b9770e', TeacherRequest.APPROVED: '#0b7a72',
                 TeacherRequest.REJECTED: '#c93a52'}


class TeacherRequestAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'account', 'workplace', 'position', 'created', 'status_badge')
    list_display_links = ('full_name',)
    list_filter = ('status',)
    search_fields = ('last_name', 'first_name', 'middle_name', 'workplace', 'user__user__username', 'phone')
    list_select_related = ('user__user',)

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user__user', 'decided_by__user')

    @admin.display(description=_('ФИО'), ordering='last_name')
    def full_name(self, obj):
        return obj.full_name

    @admin.display(description=_('Аккаунт'), ordering='user__user__username')
    def account(self, obj):
        return format_html('<a href="{}">{}</a>', reverse('user_page', args=[obj.user.user.username]),
                           obj.user.user.username)

    @admin.display(description=_('Статус'), ordering='status')
    def status_badge(self, obj):
        return format_html('<b style="color:{}">{}</b>', STATUS_COLORS[obj.status], obj.get_status_display())

    def change_view(self, request, object_id, form_url='', extra_context=None):
        row = get_object_or_404(self.get_queryset(request), pk=object_id)
        if not self.has_view_permission(request, row):
            raise PermissionDenied()
        can_decide = self.has_change_permission(request, row) and row.status == TeacherRequest.PENDING
        if request.method == 'POST':
            if not can_decide:
                raise PermissionDenied()
            return self.decide(request, row)
        profile = row.user
        context = dict(
            self.admin_site.each_context(request),
            title=row.full_name, opts=self.model._meta, row=row, applicant=profile,
            rights=TEACHER_RIGHTS, explicit_rights=EXPLICIT_RIGHTS, can_decide=can_decide,
            granted=[label for key, label in TEACHER_RIGHTS if key in row.rights],
            already_teacher=profile.is_teacher and row.status == TeacherRequest.PENDING,
            earlier=TeacherRequest.objects.filter(user=profile).exclude(id=row.id)[:10],
        )
        return TemplateResponse(request, 'admin/judge/teacherrequest/decide.html', context)

    def decide(self, request, row):
        link = request.build_absolute_uri(reverse('user_page', args=[row.user.user.username]))
        try:
            if request.POST.get('action') == 'approve':
                rights = request.POST.getlist('rights')
                if not rights:
                    messages.error(request, _('Отметьте хотя бы одно право.'))
                    return redirect(request.path)
                logic.approve(row, request.profile, rights, link)
                messages.success(request, _('Заявка одобрена: %s теперь преподаватель.') % row.full_name)
            elif request.POST.get('action') == 'reject':
                logic.reject(row, request.profile, request.POST.get('reason', ''), link)
                messages.success(request, _('Заявка отклонена.'))
            else:
                return redirect(request.path)
        except logic.RequestError:
            messages.error(request, _('По этой заявке уже принято решение.'))
            return redirect(request.path)
        return redirect('admin:judge_teacherrequest_changelist')
