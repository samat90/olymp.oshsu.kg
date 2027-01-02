from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.sitemaps.views import sitemap
from django.http import Http404, HttpResponsePermanentRedirect
from django.templatetags.static import static
from django.urls import include, path, re_path, reverse
from django.utils.functional import lazy
from django.utils.translation import gettext_lazy as _
from django.views.generic import RedirectView

from judge.admin import restrict_admin
from judge.feed import AtomBlogFeed, AtomCommentFeed, AtomProblemFeed, BlogFeed, CommentFeed, ProblemFeed
from judge.sitemap import sitemaps
from judge.views import TitledTemplateView, ai_keys, api, blog, comment, contests, language, license, mailgun, \
    organization, preview, problem, problem_manage, ranked_submission, register, stats, status, submission, tasks, \
    ticket, two_factor, user, widgets, workspace
from judge.views import about, admin_files, anticheat, contest_organizers, contest_tools, course as course_views, \
    course_edit as course_editor, guide, legal, quiz as quiz_views, quiz_editor, typing as typing_views
from judge.views import achievements as achievement_views, daily as daily_views
from judge.views import classroom as class_views, course_ai as course_ai_views, course_journal, course_materials, \
    course_settings, hints as hint_views
from judge.views import cosmos as cosmos_views, games as game_views, hanoi as hanoi_views, \
    question_insert as question_insert_views
from judge.views import tour as tour_views
from judge.views import computers as pc_views
from judge.views import teacher_problems as teacher_views, teacher_request as teacher_request_views
from judge.views import contest_questions, notifications as notification_views, olympiads as olympiad_views
from judge.views import exam as exam_views
from judge.views import push as push_views
from judge.views.content_key import content_key
from judge.views import messages as message_views
from judge.views.default_avatar import default_avatar
from judge.views.deploy_status import deploy_status
from judge.views.generate_users import GenerateUsersView
from judge.views.integrations import integrations
from judge.views.online import online_dashboard, online_dashboard_data, online_hello, online_now, presence_ping
from judge.views.problem_import import import_problem
from judge.views.problem_data import ProblemDataView, ProblemSubmissionDiff, \
    problem_data_file, problem_init_view
from judge.views.register import ActivationView, RegistrationView
from judge.views.select2 import AssigneeSelect2View, ClassSelect2View, CommentSelect2View, ContestSelect2View, \
    ContestUserSearchSelect2View, InstitutionSelect2View, OrganizationSelect2View, ProblemSelect2View, \
    TicketUserSelect2View, UserSearchSelect2View, UserSelect2View
from judge.views.widgets import martor_image_uploader
from martor.views import markdown_search_user

admin.autodiscover()
restrict_admin()

register_patterns = [
    path('activate/complete/',
         TitledTemplateView.as_view(template_name='registration/activation_complete.html',
                                    title=_('Activation Successful!')),
         name='registration_activation_complete'),
    # Let's use <str:activation_key>, because a bad activation key should still get to the view;
    # that way, it can return a sensible "invalid key" message instead of a confusing 404.
    path('activate/<str:activation_key>/', ActivationView.as_view(), name='registration_activate'),
    path('register/', RegistrationView.as_view(), name='registration_register'),
    path('register/complete/',
         TitledTemplateView.as_view(template_name='registration/registration_complete.html',
                                    title=_('Registration Completed')),
         name='registration_complete'),
    path('register/closed/',
         TitledTemplateView.as_view(template_name='registration/registration_closed.html',
                                    title=_('Registration Not Allowed')),
         name='registration_disallowed'),
    path('login/', user.CustomLoginView.as_view(), name='auth_login'),
    path('logout/', user.UserLogoutView.as_view(), name='auth_logout'),
    path('password/change/', user.CustomPasswordChangeView.as_view(), name='password_change'),
    path('password/change/done/', auth_views.PasswordChangeDoneView.as_view(
        template_name='registration/password_change_done.html',
    ), name='password_change_done'),
    path('password/reset/', user.CustomPasswordResetView.as_view(), name='password_reset'),
    re_path(r'^password/reset/confirm/(?P<uidb64>[0-9A-Za-z]+)-(?P<token>.+)/$',
            auth_views.PasswordResetConfirmView.as_view(
                template_name='registration/password_reset_confirm.html', extra_context={'title': _('Новый пароль')},
            ), name='password_reset_confirm'),
    path('password/reset/complete/', auth_views.PasswordResetCompleteView.as_view(
        template_name='registration/password_reset_complete.html', extra_context={'title': _('Новый пароль')},
    ), name='password_reset_complete'),
    path('password/reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='registration/password_reset_done.html', extra_context={'title': _('Восстановление пароля')},
    ), name='password_reset_done'),
    path('social/error/', register.social_auth_error, name='social_auth_error'),
    path('email/change/', user.EmailChangeRequestView.as_view(), name='email_change'),
    path('email/change/activate/<str:activation_key>/',
         user.EmailChangeActivateView.as_view(), name='email_change_activate'),

    path('2fa/', two_factor.TwoFactorLoginView.as_view(), name='login_2fa'),
    path('2fa/enable/', two_factor.TOTPEnableView.as_view(), name='enable_2fa'),
    path('2fa/edit/', two_factor.TOTPEditView.as_view(), name='edit_2fa'),
    path('2fa/disable/', two_factor.TOTPDisableView.as_view(), name='disable_2fa'),
    path('2fa/webauthn/attest/', two_factor.WebAuthnAttestationView.as_view(), name='webauthn_attest'),
    path('2fa/webauthn/assert/', two_factor.WebAuthnAttestView.as_view(), name='webauthn_assert'),
    path('2fa/webauthn/delete/<int:pk>', two_factor.WebAuthnDeleteView.as_view(), name='webauthn_delete'),
    path('2fa/scratchcode/generate/', user.generate_scratch_codes, name='generate_scratch_codes'),

    path('api/token/generate/', user.generate_api_token, name='generate_api_token'),
    path('api/token/remove/', user.remove_api_token, name='remove_api_token'),
]


def exception(request):
    if not request.user.is_superuser:
        raise Http404()
    raise RuntimeError('@Xyene asked me to cause this')


def paged_list_view(view, name):
    return include([
        path('', view.as_view(), name=name),
        path('<int:page>', view.as_view(), name=name),
    ])


urlpatterns = [
    path('', blog.HomeView.as_view(title=_('Home')), kwargs={'page': 1}, name='home'),
    path('home-stats/', blog.home_stats, name='home_stats'),
    path('home-weather/', blog.home_weather, name='home_weather'),
    path('about/', about.about, name='about'),
    path('guide/', guide.guide, name='guide'),
    path('tos/', legal.tos, name='tos'),
    path('privacy/', legal.privacy, name='privacy'),
    path('online/now.json', online_now, name='online_now'),
    path('online/hello', online_hello, name='online_hello'),
    path('online/presence', presence_ping, name='online_presence'),
    path('500/', exception),
    path(f'{settings.ADMIN_URL_PREFIX}/generate-users/', GenerateUsersView.as_view(), name='admin_generate_users'),
    path(f'{settings.ADMIN_URL_PREFIX}/import-problem/', import_problem, name='admin_import_problem'),
    path(f'{settings.ADMIN_URL_PREFIX}/integrations/', integrations, name='admin_integrations'),
    path(f'{settings.ADMIN_URL_PREFIX}/user-files/', include([
        path('', admin_files.user_files, name='admin_user_files'),
        path('list/', admin_files.file_list, name='admin_user_files_list'),
        path('item/<int:file_id>/', admin_files.file_item, name='admin_user_files_item'),
        path('item/<int:file_id>/save/', admin_files.file_save, name='admin_user_files_save'),
        path('item/<int:file_id>/rename/', admin_files.file_rename, name='admin_user_files_rename'),
        path('item/<int:file_id>/move/', admin_files.file_move, name='admin_user_files_move'),
        path('folders/', admin_files.folder_list, name='admin_user_files_folders'),
        path('create/', admin_files.file_create, name='admin_user_files_create'),
        path('delete/', admin_files.file_delete, name='admin_user_files_delete'),
        path('download/', admin_files.file_download, name='admin_user_files_download'),
    ])),
    path(f'{settings.ADMIN_URL_PREFIX}/deploy-status/', deploy_status, name='admin_deploy_status'),
    path(f'{settings.ADMIN_URL_PREFIX}/attendance/', online_dashboard, name='online_dashboard'),
    path(f'{settings.ADMIN_URL_PREFIX}/attendance/data.json', online_dashboard_data, name='online_dashboard_data'),
    path(f'{settings.ADMIN_URL_PREFIX}/', admin.site.urls),
    path('i18n/', include('django.conf.urls.i18n')),
    path('accounts/', include(register_patterns)),
    path('', include('social_django.urls')),

    path('runner/token/', workspace.runner_token, name='runner_token'),
    path('compiler/', include([
        path('', workspace.workspace, name='workspace'),
        path('share/<str:key>/', workspace.shared_file, name='workspace_shared'),
        path('api/files/', workspace.api_list, name='workspace_api_list'),
        path('api/files/new/', workspace.api_create, name='workspace_api_create'),
        path('api/files/<int:file_id>/', workspace.api_get, name='workspace_api_get'),
        path('api/files/<int:file_id>/save/', workspace.api_save, name='workspace_api_save'),
        path('api/files/<int:file_id>/rename/', workspace.api_rename, name='workspace_api_rename'),
        path('api/files/<int:file_id>/move/', workspace.api_move, name='workspace_api_move'),
        path('api/files/<int:file_id>/delete/', workspace.api_delete, name='workspace_api_delete'),
        path('api/files/<int:file_id>/share/', workspace.api_share, name='workspace_api_share'),
        path('api/fork/<str:key>/', workspace.api_fork, name='workspace_api_fork'),
        path('api/download/', workspace.api_download, name='workspace_api_download'),
    ])),
    path('typing/', include([
        path('', typing_views.trainer, name='typing'),
        path('records/', typing_views.records, name='typing_records'),
        path('api/start/', typing_views.start_run, name='typing_start'),
        path('api/save/', typing_views.save_result, name='typing_save'),
    ])),
    path('daily/', daily_views.daily_page, name='daily_problem'),
    path('olympiads/', olympiad_views.olympiads_page, name='olympiads'),
    path('questions/add/', include([
        path('course/<str:key>/<int:block_id>/', question_insert_views.into_course, name='question_insert_course'),
    ])),
    path('classes/', include([
        path('', class_views.my_classes, name='class_list_study'),
        path('new/', class_views.new_class, name='class_new_study'),
        path('join/', class_views.join, name='class_join_study'),
        path('<int:group_id>/', class_views.detail, name='class_detail_study'),
        path('<int:group_id>/manage/', class_views.manage_class, name='class_manage'),
        path('<int:group_id>/leave/', class_views.leave, name='class_leave'),
        path('<int:group_id>/journal/', class_views.journal, name='class_journal'),
        path('<int:group_id>/journal.xlsx', class_views.journal_xlsx, name='class_journal_xlsx'),
        path('<int:group_id>/homework/new/', class_views.edit_homework, name='class_homework_new'),
        path('<int:group_id>/homework/<int:homework_id>/', class_views.homework_page, name='class_homework'),
        path('<int:group_id>/homework/<int:homework_id>/edit/', class_views.edit_homework,
             name='class_homework_edit'),
        path('<int:group_id>/homework/<int:homework_id>/marks/', class_views.save_marks, name='class_marks'),
        path('<int:group_id>/homework/<int:homework_id>/delete/', class_views.delete_homework,
             name='class_homework_delete'),
    ])),
    path('games/', include([
        path('', game_views.hub, name='games'),
        path('pyland/', game_views.pyland_map, name='pyland'),
        path('pyland/workshop/', game_views.workshop, name='pyland_workshop'),
        path('pyland/gallery/', game_views.gallery, name='pyland_gallery'),
        path('pyland/my/', game_views.my_projects, name='pyland_my'),
        path('pyland/api/progress/', game_views.save_progress, name='pyland_progress'),
        path('pyland/api/save/', game_views.save_project, name='pyland_save'),
        path('pyland/p/<str:key>/', game_views.project, name='pyland_project'),
        path('pyland/p/<str:key>/delete/', game_views.delete_project, name='pyland_delete'),
        path('pyland/p/<str:key>/moderate/', game_views.moderate_project, name='pyland_moderate'),
        path('pyland/<str:level_id>/', game_views.level, name='pyland_level'),
        path('cosmos/', cosmos_views.cosmos_map, name='cosmos'),
        path('cosmos/view/', cosmos_views.view, name='cosmos_view'),
        path('cosmos/lab/', cosmos_views.lab, name='cosmos_lab'),
        path('cosmos/gallery/', cosmos_views.gallery, name='cosmos_gallery'),
        path('cosmos/my/', cosmos_views.my_projects, name='cosmos_my'),
        path('cosmos/api/progress/', cosmos_views.save_progress, name='cosmos_progress'),
        path('cosmos/api/save/', cosmos_views.save_project, name='cosmos_save'),
        path('cosmos/api/explored/', cosmos_views.save_explored, name='cosmos_explored'),
        path('cosmos/p/<str:key>/', cosmos_views.project, name='cosmos_project'),
        path('cosmos/p/<str:key>/delete/', cosmos_views.delete_project, name='cosmos_delete'),
        path('cosmos/p/<str:key>/moderate/', cosmos_views.moderate_project, name='cosmos_moderate'),
        path('cosmos/<str:mission_id>/', cosmos_views.mission, name='cosmos_mission'),
        path('hanoi/', hanoi_views.hanoi_map, name='hanoi'),
        path('hanoi/api/progress/', hanoi_views.save_progress, name='hanoi_progress'),
        path('hanoi/<str:level_id>/', hanoi_views.level, name='hanoi_level'),
    ])),

    path('achievements/', achievement_views.achievements_page, name='achievements'),
    path('achievements/seen/', achievement_views.seen, name='achievements_seen'),

    path('courses/', include([
        path('', course_views.catalog, name='course_catalog'),
        path('my/', course_views.my_courses, name='course_my'),
        path('new/', course_editor.new_course, name='course_new'),
        path('ai/', course_ai_views.start_page, name='course_ai_new'),
        path('ai/<int:job_id>/', course_ai_views.job_page, name='course_ai_job'),
        path('ai/<int:job_id>/status/', course_ai_views.job_status, name='course_ai_status'),
        path('ai/<int:job_id>/resume/', course_ai_views.resume, name='course_ai_resume'),
        path('certificate/<str:code>/', course_views.certificate_page, name='course_certificate'),
        path('certificate/<str:code>/name/', course_views.certificate_name, name='course_certificate_name'),
        path('certificate/<str:code>/qr.svg', course_views.certificate_qr, name='course_certificate_qr'),
        path('certificate/<str:code>/file.pdf', course_views.certificate_pdf, name='course_certificate_pdf'),
        path('join/<str:code>/', course_journal.join, name='course_join'),
        path('<str:key>/', course_views.course_detail, name='course_detail'),
        path('<str:key>/system/', course_settings.settings_page, name='course_system'),
        path('<str:key>/materials/', course_materials.materials, name='course_materials'),
        path('<str:key>/material/<int:material_id>/', course_materials.material_file, name='course_material_file'),
        path('<str:key>/journal/', course_journal.journal, name='course_journal'),
        path('<str:key>/journal.xlsx', course_journal.journal_xlsx, name='course_journal_xlsx'),
        path('<str:key>/journal/mark/', course_journal.journal_mark, name='course_journal_mark'),
        path('<str:key>/journal/remove/', course_journal.journal_remove, name='course_journal_remove'),
        path('<str:key>/journal/history/', course_journal.history, name='course_grade_history'),
        path('<str:key>/grades/', course_journal.grades, name='course_grades'),
        path('<str:key>/srsp/', course_views.srsp_section, name='course_srsp'),
        path('<str:key>/grading/<int:work_id>/ai/', course_journal.ai_check, name='course_ai_check'),
        path('<str:key>/enroll/', course_views.enroll, name='course_enroll'),
        path('<str:key>/leave/', course_views.unenroll, name='course_leave'),
        path('<str:key>/request/withdraw/', course_views.withdraw_request, name='course_request_withdraw'),
        path('<str:key>/students/requests/', course_editor.decide_request, name='course_request_decide'),
        path('<str:key>/rate/', course_views.rate, name='course_rate'),
        path('<str:key>/learn/', course_views.learn, name='course_learn'),
        path('<str:key>/learn/<int:lesson_id>/', course_views.lesson, name='course_lesson'),
        path('<str:key>/learn/<int:lesson_id>/mark/', course_views.mark, name='course_mark'),
        path('<str:key>/learn/<int:lesson_id>/test/<int:block_id>/', course_views.submit_test,
             name='course_submit_test'),
        path('<str:key>/learn/<int:lesson_id>/work/<int:block_id>/', course_views.submit_work,
             name='course_submit_work'),
        path('<str:key>/learn/<int:lesson_id>/project/<int:block_id>/topic/', course_views.project_topic,
             name='course_project_topic'),
        path('<str:key>/learn/<int:lesson_id>/project/<int:block_id>/explain/', course_views.project_explain,
             name='course_project_explain'),
        path('<str:key>/learn/<int:lesson_id>/comment/', course_views.add_comment, name='course_comment'),
        path('<str:key>/comment/<int:comment_id>/delete/', course_views.delete_comment,
             name='course_comment_delete'),
        path('<str:key>/file/<int:block_id>/', course_views.block_file, name='course_block_file'),
        path('<str:key>/work/<int:work_id>/file/', course_views.work_file, name='course_work_file'),
        path('<str:key>/edit/', course_editor.edit, name='course_edit'),
        path('<str:key>/edit/do/', course_editor.edit_do, name='course_edit_do'),
        path('<str:key>/edit/lesson/<int:lesson_id>/', course_editor.edit_lesson, name='course_edit_lesson'),
        path('<str:key>/students/', course_editor.students, name='course_students'),
        path('<str:key>/students.xlsx', course_editor.students_xlsx, name='course_students_xlsx'),
        path('<str:key>/students/expel/', course_editor.expel, name='course_expel'),
        path('<str:key>/grading/', course_editor.grading, name='course_grading'),
        path('<str:key>/grading/<int:work_id>/', course_editor.grade, name='course_grade'),
        path('<str:key>/grading/code/<int:check_id>/', course_editor.clear_solution, name='course_clear_solution'),
        path('<str:key>/copy/', course_editor.copy_course, name='course_copy'),
        path('<str:key>/delete/', course_editor.delete_course, name='course_delete'),
    ])),
    path('quiz/', include([
        path('', quiz_views.catalog, name='quiz_catalog'),
        path('my/', user.UserQuizzesPage.as_view(), name='quiz_my'),
        path('join/', quiz_views.join, name='quiz_join'),
        path('join/check/', quiz_views.pin_lookup, name='quiz_pin_lookup'),
        path('qr/<str:pin>.svg', quiz_views.qr_code, name='quiz_qr'),
        path('g/<str:pin>/', quiz_views.play, name='quiz_play'),
        path('g/<str:pin>/host/', quiz_views.host, name='quiz_host'),
        path('g/<str:pin>/state', quiz_views.state_view, name='quiz_state'),
        path('g/<str:pin>/question', quiz_views.question_view, name='quiz_question'),
        path('g/<str:pin>/answer', quiz_views.answer_view, name='quiz_answer'),
        path('g/<str:pin>/result', quiz_views.result_view, name='quiz_result'),
        path('g/<str:pin>/final', quiz_views.final_view, name='quiz_final'),
        path('g/<str:pin>/next', quiz_views.solo_next, name='quiz_solo_next'),
        path('g/<str:pin>/host/state', quiz_views.host_state, name='quiz_host_state'),
        path('g/<str:pin>/host/action', quiz_views.host_action, name='quiz_host_action'),
        path('game/<int:game_id>/report/', quiz_views.game_report, name='quiz_game_report'),
        path('game/<int:game_id>/report.xlsx', quiz_views.game_report_xlsx, name='quiz_game_report_xlsx'),
        path('new/', quiz_editor.new_quiz, name='quiz_new'),
        path('ai/', quiz_editor.ai_start, name='quiz_ai_start'),
        path('ai/<str:job>/', quiz_editor.ai_status, name='quiz_ai_status'),
        path('import-template/', quiz_editor.import_template, name='quiz_import_template'),
        path('<str:key>/edit/', quiz_editor.edit, name='quiz_edit'),
        path('<str:key>/copy/', quiz_editor.copy_quiz, name='quiz_copy'),
        path('<str:key>/delete/', quiz_editor.delete_quiz, name='quiz_delete'),
        path('<str:key>/edit/api/', quiz_editor.api_data, name='quiz_api_data'),
        path('<str:key>/edit/api/settings/', quiz_editor.api_settings, name='quiz_api_save'),
        path('<str:key>/edit/api/cover/', quiz_editor.api_cover, name='quiz_api_cover'),
        path('<str:key>/edit/api/reorder/', quiz_editor.api_reorder, name='quiz_api_reorder'),
        path('<str:key>/edit/api/import/', quiz_editor.api_import, name='quiz_api_import'),
        path('<str:key>/edit/api/question/', quiz_editor.api_question_add, name='quiz_api_question_add'),
        path('<str:key>/edit/api/question/<int:question_id>/', quiz_editor.api_question_save,
             name='quiz_api_question_save'),
        path('<str:key>/edit/api/question/<int:question_id>/delete/', quiz_editor.api_question_delete,
             name='quiz_api_question_delete'),
        path('<str:key>/edit/api/question/<int:question_id>/duplicate/', quiz_editor.api_question_duplicate,
             name='quiz_api_question_duplicate'),
        path('<str:key>/edit/api/question/<int:question_id>/image/', quiz_editor.api_question_image,
             name='quiz_api_question_image'),
        path('<str:key>/edit/api/question/<int:question_id>/preview/', quiz_editor.api_question_preview,
             name='quiz_api_question_preview'),
        path('<str:key>/', quiz_views.quiz_detail, name='quiz_detail'),
        path('<str:key>/launch/', quiz_views.launch, name='quiz_launch'),
        path('<str:key>/solo/', quiz_views.solo, name='quiz_solo'),
        path('<str:key>/records/', quiz_views.records, name='quiz_records'),
        path('<str:key>/complain/', quiz_views.complain, name='quiz_complain'),
    ])),
    path('forms/', include([
        path('', exam_views.home, name='exam_home'),
        path('enter/', exam_views.enter, name='exam_enter'),
        path('new/', exam_views.create, name='exam_new'),
        path('bank/', exam_views.bank, name='exam_bank'),
        path('bank/edit/', exam_views.bank_edit, name='exam_bank_edit'),
        path('bank/import/', exam_views.bank_import, name='exam_bank_import'),
        path('bank/to-test/', exam_views.bank_to_exam, name='exam_bank_to_exam'),
        path('bank/delete/', exam_views.bank_delete, name='exam_bank_delete'),
        path('admin/', exam_views.admin_page, name='exam_admin'),
        path('template/<int:template_id>/delete/', exam_views.template_delete, name='exam_template_delete'),
        path('<str:key>/', exam_views.dashboard, name='exam_dashboard'),
        path('<str:key>/questions/', exam_views.questions, name='exam_questions'),
        path('<str:key>/preview/', exam_views.preview, name='exam_preview'),
        path('<str:key>/meta/', exam_views.meta_api, name='exam_meta'),
        path('<str:key>/settings/', exam_views.settings_page, name='exam_settings'),
        path('<str:key>/template/', exam_views.template_save, name='exam_template_save'),
        path('<str:key>/growth/', exam_views.growth_page, name='exam_growth'),
        path('<str:key>/print/', exam_views.print_page, name='exam_print'),
        path('<str:key>/toggle/', exam_views.toggle, name='exam_toggle'),
        path('<str:key>/delete/', exam_views.delete, name='exam_delete'),
        path('<str:key>/copy/', exam_views.duplicate, name='exam_copy'),
        path('<str:key>/journal/', exam_views.journal, name='exam_journal'),
        path('<str:key>/to-bank/', exam_views.exam_to_bank, name='exam_to_bank'),
        path('<str:key>/answers/', exam_views.answers, name='exam_answers'),
        path('<str:key>/answers.xlsx', exam_views.export, name='exam_export'),
        path('<str:key>/attempt/<int:attempt_id>/', exam_views.attempt_page, name='exam_attempt'),
        path('<str:key>/attempt/<int:attempt_id>/decide/', exam_views.decide, name='exam_decide'),
        path('<str:key>/attempt/<int:attempt_id>/finish/', exam_views.finish_attempt, name='exam_finish_attempt'),
        path('<str:key>/answer/<int:answer_id>/grade/', exam_views.grade, name='exam_grade'),
        path('<str:key>/appeal/<int:appeal_id>/', exam_views.reply_appeal, name='exam_reply_appeal'),
        path('<str:key>/ai/accept/', exam_views.accept_ai, name='exam_accept_ai'),
        path('<str:key>/ai/recheck/', exam_views.ai_recheck, name='exam_ai_recheck'),
        path('<str:key>/live/', exam_views.live, name='exam_live'),
        path('<str:key>/live/state', exam_views.live_state, name='exam_live_state'),
        path('<str:key>/live/action', exam_views.live_action, name='exam_live_action'),
    ])),
    # The section was «Тесты» at /tests/ and /t/ until December 2026: old links and printed QR codes still lead here.
    re_path(r'^tests/(?P<rest>.*)$', exam_views.legacy_redirect, {'prefix': '/forms/'}),
    re_path(r'^t/(?P<rest>.*)$', exam_views.legacy_redirect, {'prefix': '/f/'}),
    path('f/', include([
        path('', lambda request: HttpResponsePermanentRedirect('/forms/')),
        path('<str:code>/', exam_views.start_page, name='exam_start'),
        path('<str:code>/go/', exam_views.go, name='exam_go'),
        path('<str:code>/take/', exam_views.take, name='exam_take'),
        path('<str:code>/answer/', exam_views.answer_api, name='exam_answer'),
        path('<str:code>/upload/', exam_views.upload_api, name='exam_upload'),
        path('<str:code>/file/<int:answer_id>/', exam_views.answer_file, name='exam_answer_file'),
        path('<str:code>/event/', exam_views.event_api, name='exam_event'),
        path('<str:code>/submit/', exam_views.submit_api, name='exam_submit'),
        path('<str:code>/state/', exam_views.state_api, name='exam_state'),
        path('<str:code>/result/<int:attempt_id>/', exam_views.result, name='exam_result'),
        path('<str:code>/appeal/<int:answer_id>/', exam_views.appeal, name='exam_appeal'),
        path('<str:code>/qr.svg', exam_views.qr_code, name='exam_qr'),
    ])),
    path('sandbox/', lambda request: HttpResponsePermanentRedirect('/compiler/')),
    path('sandbox/share/<str:key>/', lambda request, key: HttpResponsePermanentRedirect('/compiler/share/%s/' % key)),

    path('teacher-request/', teacher_request_views.ask, name='teacher_request'),
    path('sw.js', push_views.service_worker, name='service_worker'),
    path('push/', include([
        path('subscribe', push_views.subscribe, name='push_subscribe'),
        path('unsubscribe', push_views.unsubscribe, name='push_unsubscribe'),
        path('sounds', push_views.sounds, name='push_sounds'),
    ])),
    path('notifications/', include([
        path('', notification_views.notification_list, name='notification_list'),
        path('poll', notification_views.notification_poll, name='notification_poll'),
        path('read', notification_views.notification_read_all, name='notification_read_all'),
        path('<int:pk>/open', notification_views.notification_open, name='notification_open'),
    ])),
    path('messages/', include([
        path('', message_views.inbox, name='message_inbox'),
        path('report/<int:pk>', message_views.report, name='message_report'),
        path('edit/<int:pk>', message_views.edit, name='message_edit'),
        path('delete/<int:pk>', message_views.delete, name='message_delete'),
        path('forward/<int:pk>', message_views.forward, name='message_forward'),
        path('<str:username>/', message_views.dialog, name='message_dialog'),
        path('<str:username>/poll', message_views.dialog_poll, name='message_poll'),
        path('<str:username>/send', message_views.dialog_send, name='message_send'),
        path('<str:username>/block', message_views.block, name='message_block'),
    ])),
    path('projects/', include('judge.views.hosting.urls')),
    path('tour/done/', tour_views.done, name='site_tour_done'),
    path('pc/', include([
        path('', pc_views.index, name='pc_index'),
        path('all/', pc_views.all_computers, name='pc_all'),
        path('state', pc_views.state, name='pc_state'),
        path('watch', pc_views.watch, name='pc_watch'),
        path('action', pc_views.action, name='pc_action'),
        path('file', pc_views.send_file, name='pc_file'),
        path('group', pc_views.group, name='pc_group'),
        path('code', pc_views.new_code, name='pc_code'),
        path('<int:pk>/', pc_views.view, name='pc_view'),
        path('<int:pk>/thumb', pc_views.thumb, name='pc_thumb'),
        path('<int:pk>/frame', pc_views.frame, name='pc_frame'),
        path('<int:pk>/input', pc_views.send_input, name='pc_input'),
        path('<int:pk>/stop', pc_views.stop, name='pc_stop'),
        path('api/pair', pc_views.api_pair, name='pc_api_pair'),
        path('api/poll', pc_views.api_poll, name='pc_api_poll'),
        path('api/thumb', pc_views.api_thumb, name='pc_api_thumb'),
        path('api/file/<int:pk>', pc_views.api_file, name='pc_api_file'),
        path('api/frame', pc_views.api_frame, name='pc_api_frame'),
        path('api/version', pc_views.api_version, name='pc_api_version'),
        path('share', pc_views.share, name='pc_share'),
        path('<int:pk>/rtc', pc_views.rtc, name='pc_rtc'),
        path('api/rtc', pc_views.api_rtc, name='pc_api_rtc'),
        path('app/login', pc_views.app_login, name='pc_app_login'),
        path('app/token', pc_views.app_token, name='pc_app_token'),
        path('app/allow/<str:code>', pc_views.app_allow, name='pc_app_allow'),
        path('app/me', pc_views.app_me, name='pc_app_me'),
        path('app/logout', pc_views.app_logout, name='pc_app_logout'),
    ])),
    path('my-problems/', include([
        path('', teacher_views.my_problems, name='my_problems'),
        path('new/', teacher_views.new_problem, name='my_problem_new'),
        path('<str:problem>/edit/', teacher_views.edit_problem, name='my_problem_edit'),
        path('<str:problem>/delete/', teacher_views.delete_problem, name='my_problem_delete'),
        path('<str:problem>/tests.zip', teacher_views.download_tests, name='my_problem_tests'),
    ])),
    path('problems/', problem.ProblemList.as_view(), name='problem_list'),
    path('problems/random/', problem.RandomProblem.as_view(), name='problem_random'),

    path('problem/<str:problem>', include([
        path('', problem.ProblemDetail.as_view(), name='problem_detail'),
        path('/editorial', problem.ProblemSolution.as_view(), name='problem_editorial'),
        path('/pdf', problem.ProblemPdfView.as_view(), name='problem_pdf'),
        path('/statement.pdf', problem.problem_statement_pdf, name='problem_statement_pdf'),
        path('/pdf/<slug:language>', problem.ProblemPdfView.as_view(), name='problem_pdf'),
        path('/clone', problem.ProblemClone.as_view(), name='problem_clone'),
        path('/submit', problem.ProblemSubmit.as_view(), name='problem_submit'),
        path('/hints', hint_views.edit, name='problem_hints'),
        path('/hints/<int:hint_id>/open', hint_views.open_hint, name='problem_hint_open'),
        path('/resubmit/<int:submission>', problem.ProblemSubmit.as_view(), name='problem_submit'),

        path('/rank/', paged_list_view(ranked_submission.RankedSubmissions, 'ranked_submissions')),
        path('/submissions/', paged_list_view(submission.ProblemSubmissions, 'chronological_submissions')),
        path('/submissions/<str:user>/', paged_list_view(submission.UserProblemSubmissions, 'user_submissions')),

        path('/', lambda _, problem: HttpResponsePermanentRedirect(reverse('problem_detail', args=[problem]))),

        path('/test_data', ProblemDataView.as_view(), name='problem_data'),
        path('/test_data/init', problem_init_view, name='problem_data_init'),
        path('/test_data/diff', ProblemSubmissionDiff.as_view(), name='problem_submission_diff'),
        path('/data/<path:path>', problem_data_file, name='problem_data_file'),

        path('/tickets', ticket.ProblemTicketListView.as_view(), name='problem_ticket_list'),
        path('/tickets/new', ticket.NewProblemTicketView.as_view(), name='new_problem_ticket'),

        path('/vote', problem.ProblemVote.as_view(), name='problem_vote'),
        path('/vote/delete', problem.DeleteProblemVote.as_view(), name='delete_problem_vote'),
        path('/vote/stats', problem.ProblemVoteStats.as_view(), name='problem_vote_stats'),

        path('/manage/submission', include([
            path('', problem_manage.ManageProblemSubmissionView.as_view(), name='problem_manage_submissions'),
            path('/rejudge', problem_manage.RejudgeSubmissionsView.as_view(), name='problem_submissions_rejudge'),
            path('/rejudge/preview', problem_manage.PreviewRejudgeSubmissionsView.as_view(),
                 name='problem_submissions_rejudge_preview'),
            path('/rejudge/success/<slug:task_id>', problem_manage.rejudge_success,
                 name='problem_submissions_rejudge_success'),
            path('/rescore/all', problem_manage.RescoreAllSubmissionsView.as_view(),
                 name='problem_submissions_rescore_all'),
            path('/rescore/success/<slug:task_id>', problem_manage.rescore_success,
                 name='problem_submissions_rescore_success'),
        ])),
    ])),

    path('submissions/', paged_list_view(submission.AllSubmissions, 'all_submissions')),
    path('submissions/user/<str:user>/', paged_list_view(submission.AllUserSubmissions, 'all_user_submissions')),

    path('src/<int:submission>', submission.SubmissionSource.as_view(), name='submission_source'),
    path('src/<int:submission>/raw', submission.SubmissionSourceRaw.as_view(), name='submission_source_raw'),

    path('submission/<int:submission>', include([
        path('', submission.SubmissionStatus.as_view(), name='submission_status'),
        path('/abort', submission.abort_submission, name='submission_abort'),
    ])),

    path('users/', include([
        path('', user.users, name='user_list'),
        path('<int:page>', lambda request, page:
             HttpResponsePermanentRedirect('%s?page=%s' % (reverse('user_list'), page))),
        path('find', user.user_ranking_redirect, name='user_ranking_redirect'),
    ])),

    path('user', user.UserAboutPage.as_view(), name='user_page'),
    path('edit/profile/', user.edit_profile, name='user_edit_profile'),
    path('edit/ai-keys/', ai_keys.keys_page, name='user_ai_keys'),
    path('edit/ai-keys/<int:key_id>/', ai_keys.key_action, name='user_ai_key_action'),
    path('avatar/<str:seed>.svg', default_avatar, name='default_avatar'),
    path('edit/profile/avatar/', user.upload_avatar, name='user_avatar_upload'),
    path('edit/profile/avatar/delete/', user.delete_avatar, name='user_avatar_delete'),
    path('data/prepare/', user.UserPrepareData.as_view(), name='user_prepare_data'),
    path('data/download/', user.UserDownloadData.as_view(), name='user_download_data'),
    path('user/<str:user>', include([
        path('', user.UserAboutPage.as_view(), name='user_page'),
        path('/solved', user.UserProblemsPage.as_view(), name='user_problems'),
        path('/quizzes', user.UserQuizzesPage.as_view(), name='user_quizzes'),
        path('/submissions/', paged_list_view(submission.AllUserSubmissions, 'all_user_submissions_old')),
        path('/submissions/', lambda _, user:
             HttpResponsePermanentRedirect(reverse('all_user_submissions', args=[user]))),

        path('/', lambda _, user: HttpResponsePermanentRedirect(reverse('user_page', args=[user]))),
    ])),

    path('comments/upvote/', comment.upvote_comment, name='comment_upvote'),
    path('comments/downvote/', comment.downvote_comment, name='comment_downvote'),
    path('comments/hide/', comment.comment_hide, name='comment_hide'),
    path('comments/<int:id>/', include([
        path('edit', comment.CommentEdit.as_view(), name='comment_edit'),
        path('history/ajax', comment.CommentRevisionAjax.as_view(), name='comment_revision_ajax'),
        path('edit/ajax', comment.CommentEditAjax.as_view(), name='comment_edit_ajax'),
        path('votes/ajax', comment.CommentVotesAjax.as_view(), name='comment_votes_ajax'),
        path('render', comment.CommentContent.as_view(), name='comment_content'),
    ])),

    path('contests/', paged_list_view(contests.ContestList, 'contest_list')),
    path('contests.ics', contests.ContestICal.as_view(), name='contest_ical'),
    path('contests/<int:year>/<int:month>/', contests.ContestCalendar.as_view(), name='contest_calendar'),
    re_path(r'^contests/tag/(?P<name>[a-z-]+)', include([
        path('', contests.ContestTagDetail.as_view(), name='contest_tag'),
        path('/ajax', contests.ContestTagDetailAjax.as_view(), name='contest_tag_ajax'),
    ])),

    path('contest/<str:contest>', include([
        path('', contests.ContestDetail.as_view(), name='contest_view'),
        path('/moss', contests.ContestMossView.as_view(), name='contest_moss'),
        path('/moss/delete', contests.ContestMossDelete.as_view(), name='contest_moss_delete'),
        path('/clone', contests.ContestClone.as_view(), name='contest_clone'),
        path('/ranking/', contests.ContestRanking.as_view(), name='contest_ranking'),
        path('/ranking/ajax', contests.contest_ranking_ajax, name='contest_ranking_ajax'),
        path('/join', contests.ContestJoin.as_view(), name='contest_join'),
        path('/leave', contests.ContestLeave.as_view(), name='contest_leave'),
        path('/stats', contests.ContestStats.as_view(), name='contest_stats'),
        path('/questions/', contest_questions.ContestQuestions.as_view(), name='contest_questions'),

        path('/rank/<str:problem>/',
             paged_list_view(ranked_submission.ContestRankedSubmission, 'contest_ranked_submissions')),

        path('/submissions/<str:user>/',
             paged_list_view(submission.UserAllContestSubmissions, 'contest_all_user_submissions')),
        path('/submissions/<str:user>/<str:problem>/',
             paged_list_view(submission.UserContestSubmissions, 'contest_user_submissions')),

        path('/participations', contests.ContestParticipationList.as_view(), name='contest_participation_own'),
        path('/participations/<str:user>',
             contests.ContestParticipationList.as_view(), name='contest_participation'),
        path('/participation/disqualify', contests.ContestParticipationDisqualify.as_view(),
             name='contest_participation_disqualify'),
        path('/anticheat', anticheat.report, name='contest_anticheat_report'),
        path('/violations', anticheat.ContestViolations.as_view(), name='contest_violations'),
        path('/organizers', contest_organizers.ContestOrganizers.as_view(), name='contest_organizers'),
        path('/organizers/add', contest_organizers.organizer_add, name='contest_organizer_add'),
        path('/organizers/remove', contest_organizers.organizer_remove, name='contest_organizer_remove'),
        path('/results.xlsx', contest_tools.contest_ranking_xlsx, name='contest_ranking_xlsx'),
        path('/extend', contest_tools.contest_extend, name='contest_extend'),

        path('/', lambda _, contest: HttpResponsePermanentRedirect(reverse('contest_view', args=[contest]))),
    ])),

    path('organizations/', organization.OrganizationList.as_view(), name='organization_list'),
    path('organization/<int:pk>-<slug:slug>', include([
        path('', organization.OrganizationHome.as_view(), name='organization_home'),
        path('/users', organization.OrganizationUsers.as_view(), name='organization_users'),
        path('/join', organization.JoinOrganization.as_view(), name='join_organization'),
        path('/leave', organization.LeaveOrganization.as_view(), name='leave_organization'),
        path('/edit', organization.EditOrganization.as_view(), name='edit_organization'),
        path('/kick', organization.KickUserWidgetView.as_view(), name='organization_user_kick'),

        path('/request', organization.RequestJoinOrganization.as_view(), name='request_organization'),
        path('/request/<int:rpk>', organization.OrganizationRequestDetail.as_view(),
             name='request_organization_detail'),
        path('/requests/', include([
            path('pending', organization.OrganizationRequestView.as_view(), name='organization_requests_pending'),
            path('log', organization.OrganizationRequestLog.as_view(), name='organization_requests_log'),
            path('approved', organization.OrganizationRequestLog.as_view(states=('A',), tab='approved'),
                 name='organization_requests_approved'),
            path('rejected', organization.OrganizationRequestLog.as_view(states=('R',), tab='rejected'),
                 name='organization_requests_rejected'),
        ])),

        path('/class/<int:cpk>-<slug:cslug>', include([
            path('', organization.ClassHome.as_view(), name='class_home'),
            path('/join', organization.RequestJoinClass.as_view(), name='class_join'),
        ])),

        path('/', lambda _, pk, slug: HttpResponsePermanentRedirect(reverse('organization_home', args=[pk, slug]))),
    ])),

    path('runtimes/', language.LanguageList.as_view(), name='runtime_list'),
    path('runtimes/matrix/', status.version_matrix, name='version_matrix'),
    path('status/', status.status_all, name='status_all'),

    path('api/v2/', include([
        path('contests', api.api_v2.APIContestList.as_view()),
        path('contest/<str:contest>', api.api_v2.APIContestDetail.as_view()),
        path('problems', api.api_v2.APIProblemList.as_view()),
        path('problem/<str:problem>', api.api_v2.APIProblemDetail.as_view()),
        path('users', api.api_v2.APIUserList.as_view()),
        path('user/<str:user>', api.api_v2.APIUserDetail.as_view()),
        path('submissions', api.api_v2.APISubmissionList.as_view()),
        path('submission/<int:submission>', api.api_v2.APISubmissionDetail.as_view()),
        path('organizations', api.api_v2.APIOrganizationList.as_view()),
        path('participations', api.api_v2.APIContestParticipationList.as_view()),
        path('languages', api.api_v2.APILanguageList.as_view()),
        path('judges', api.api_v2.APIJudgeList.as_view()),
    ])),

    path('blog/', paged_list_view(blog.PostList, 'blog_post_list')),
    path('post/<int:id>-<slug:slug>', blog.PostView.as_view(), name='blog_post'),

    path('license/<str:key>', license.LicenseDetail.as_view(), name='license'),

    path('mailgun/mail_activate/', mailgun.MailgunActivationView.as_view(), name='mailgun_activate'),

    path('widgets/', include([
        path('rejudge', widgets.rejudge_submission, name='submission_rejudge'),
        path('single_submission', submission.single_submission, name='submission_single_query'),
        path('submission_testcases', submission.SubmissionTestCaseQuery.as_view(), name='submission_testcases_query'),
        path('status-table', status.status_table, name='status_table'),

        path('template', problem.LanguageTemplateAjax.as_view(), name='language_template_ajax'),

        path('select2/', include([
            path('user_search', UserSearchSelect2View.as_view(), name='user_search_select2_ajax'),
            path('contest_users/<str:contest>', ContestUserSearchSelect2View.as_view(),
                 name='contest_user_search_select2_ajax'),
            path('ticket_user', TicketUserSelect2View.as_view(), name='ticket_user_select2_ajax'),
            path('ticket_assignee', AssigneeSelect2View.as_view(), name='ticket_assignee_select2_ajax'),
        ])),

        path('preview/', include([
            path('default', preview.DefaultMarkdownPreviewView.as_view(), name='default_preview'),
            path('problem', preview.ProblemMarkdownPreviewView.as_view(), name='problem_preview'),
            path('blog', preview.BlogMarkdownPreviewView.as_view(), name='blog_preview'),
            path('contest', preview.ContestMarkdownPreviewView.as_view(), name='contest_preview'),
            path('comment', preview.CommentMarkdownPreviewView.as_view(), name='comment_preview'),
            path('flatpage', preview.FlatPageMarkdownPreviewView.as_view(), name='flatpage_preview'),
            path('profile', preview.ProfileMarkdownPreviewView.as_view(), name='profile_preview'),
            path('organization', preview.OrganizationMarkdownPreviewView.as_view(), name='organization_preview'),
            path('solution', preview.SolutionMarkdownPreviewView.as_view(), name='solution_preview'),
            path('license', preview.LicenseMarkdownPreviewView.as_view(), name='license_preview'),
            path('ticket', preview.TicketMarkdownPreviewView.as_view(), name='ticket_preview'),
        ])),

        path('martor/', include([
            path('upload-image', martor_image_uploader, name='martor_image_uploader'),
            path('search-user', markdown_search_user, name='martor_search_user'),
        ])),
    ])),

    path('feed/', include([
        path('problems/rss/', ProblemFeed(), name='problem_rss'),
        path('problems/atom/', AtomProblemFeed(), name='problem_atom'),
        path('comment/rss/', CommentFeed(), name='comment_rss'),
        path('comment/atom/', AtomCommentFeed(), name='comment_atom'),
        path('blog/rss/', BlogFeed(), name='blog_rss'),
        path('blog/atom/', AtomBlogFeed(), name='blog_atom'),
    ])),

    path('stats/', include([
        path('language/', include([
            path('', stats.language, name='language_stats'),
            path('data/all/', stats.language_data, name='language_stats_data_all'),
            path('data/ac/', stats.ac_language_data, name='language_stats_data_ac'),
            path('data/status/', stats.status_data, name='stats_data_status'),
            path('data/ac_rate/', stats.ac_rate, name='language_stats_data_ac_rate'),
        ])),
    ])),

    path('tickets/', include([
        path('', ticket.TicketList.as_view(), name='ticket_list'),
        path('ajax', ticket.TicketListDataAjax.as_view(), name='ticket_ajax'),
    ])),

    path('ticket/<int:pk>', include([
        path('', ticket.TicketView.as_view(), name='ticket'),
        path('/ajax', ticket.TicketMessageDataAjax.as_view(), name='ticket_message_ajax'),
        path('/open', ticket.TicketStatusChangeView.as_view(open=True), name='ticket_open'),
        path('/close', ticket.TicketStatusChangeView.as_view(open=False), name='ticket_close'),
        path('/notes', ticket.TicketNotesEditView.as_view(), name='ticket_notes'),
    ])),

    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}),
    path('content-key.pub', content_key, name='content_key'),

    path('judge-select2/', include([
        path('profile/', UserSelect2View.as_view(), name='profile_select2'),
        path('organization/', OrganizationSelect2View.as_view(), name='organization_select2'),
        path('institution/', InstitutionSelect2View.as_view(), name='institution_select2'),
        path('class/', ClassSelect2View.as_view(), name='class_select2'),
        path('problem/', ProblemSelect2View.as_view(), name='problem_select2'),
        path('contest/', ContestSelect2View.as_view(), name='contest_select2'),
        path('comment/', CommentSelect2View.as_view(), name='comment_select2'),
    ])),

    path('tasks/', include([
        path('status/<slug:task_id>', tasks.task_status, name='task_status'),
        path('ajax_status', tasks.task_status_ajax, name='task_status_ajax'),
        path('success', tasks.demo_success),
        path('failure', tasks.demo_failure),
        path('progress', tasks.demo_progress),
    ])),
]

favicon_paths = ['favicon-96x96.png', 'icon.svg', 'favicon.ico', 'apple-touch-icon.png', 'site.webmanifest',
                 'web-app-manifest-192x192.png', 'web-app-manifest-512x512.png']

static_lazy = lazy(static, str)
for favicon in favicon_paths:
    urlpatterns.append(path(favicon, RedirectView.as_view(
        url=static_lazy('icons/' + favicon),
    )))

handler404 = 'judge.views.error.error404'
handler403 = 'judge.views.error.error403'
handler500 = 'judge.views.error.error500'

if 'newsletter' in settings.INSTALLED_APPS:
    urlpatterns.append(path('newsletter/', include('newsletter.urls')))
if 'impersonate' in settings.INSTALLED_APPS:
    urlpatterns.append(path('impersonate/', include('impersonate.urls')))
