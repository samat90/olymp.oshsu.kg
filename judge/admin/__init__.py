from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group, User
from django.contrib.flatpages.models import FlatPage
from django.utils.translation import gettext_lazy as _

from judge.admin.activity import ActivityLogAdmin
from judge.admin.comments import CommentAdmin
from judge.admin.contest import ContestAdmin, ContestParticipationAdmin, ContestTagAdmin
from judge.admin.course import CourseAdmin, CourseBlockAdmin, CourseCommentAdmin, CourseEnrollmentAdmin, \
    CourseLessonAdmin, CourseMaterialAdmin, CourseQuestionAdmin, CourseReviewAdmin, CourseWorkAdmin
from judge.admin.games import CosmosExploredAdmin, CosmosProgressAdmin, CosmosProjectAdmin, HanoiProgressAdmin, \
    PyLandProgressAdmin, PyLandProjectAdmin
from judge.admin.interface import BlogPostAdmin, FlatPageAdmin, LicenseAdmin, LogEntryAdmin, MiscConfigAdmin, \
    NavigationBarAdmin, SiteThemeAdmin
from judge.admin.organization import ClassAdmin, InstitutionRequestAdmin, OrganizationAdmin, OrganizationRequestAdmin
from judge.admin.problem import ProblemAdmin, ProblemPointsVoteAdmin
from judge.admin.profile import GroupAdmin, ProfileAdmin, UserAdmin
from judge.admin.exam import EXAM_ADMINS
from judge.admin.quiz import GameSessionAdmin, QuizAdmin, QuizReportAdmin
from judge.admin.records import CommentVoteAdmin, ContestCheatEventAdmin, ContestMossAdmin, \
    ContestQuestionAdmin, \
    CourseAIJobAdmin, CourseAttemptAdmin, CourseMarkAdmin, CourseProgressAdmin, HintViewAdmin, \
    HomeworkAdmin, LanguageLimitAdmin, NotificationAdmin, PlayerAdmin, \
    ProblemClarificationAdmin, ProblemCodeAliasAdmin, QuestionAdmin, RatingAdmin, RuntimeVersionAdmin, \
    StudyStatsAdmin, TeacherProblemAdmin
from judge.admin.records import AIUsageAdmin
from judge.admin.computers import ComputerAdmin, PcActionAdmin, PcCodeAdmin, PcGroupAdmin
from judge.admin.records import PrivateMessageAdmin, UserBlockAdmin
from judge.admin.runtime import JudgeAdmin, LanguageAdmin
from judge.admin.study import DailyActivityAdmin, DailyProblemAdmin, StudyGroupAdmin, \
    UserAchievementAdmin
from judge.admin.submission import SubmissionAdmin
from judge.admin.taxon import ProblemGroupAdmin, ProblemTypeAdmin
from judge.admin.teacher_request import TeacherRequestAdmin
from judge.admin.ticket import TicketAdmin
from judge.admin.workspace import TypingResultAdmin, WorkspaceFileAdmin
from judge.models import BlogPost, Class, Comment, CommentLock, Contest, ContestParticipation, \
    ContestTag, Course, CourseBlock, CourseComment, CourseEnrollment, CourseLesson, CourseQuestion, CourseReview, \
    CourseWork, GameSession, Judge, Language, License, MiscConfig, NavigationBar, Organization, SiteTheme, \
    OrganizationRequest, Problem, ProblemGroup, ProblemPointsVote, ProblemType, Profile, Quiz, QuizReport, \
    Submission, Ticket, TypingResult, WorkspaceFile
from judge.models import ActivityLog
from judge.utils import activity, roles
from judge.models import DailyActivity, DailyProblem, StudyGroup, UserAchievement
from judge.models import TeacherRequest
from judge.models import AIUsage, CourseMaterial
from judge.models import CosmosExplored, CosmosProgress, CosmosProject, HanoiProgress, PyLandProgress, PyLandProject
from judge.models import InstitutionRequest
from judge.models import Notification
from judge.models import Computer, PcAction, PcCode, PcGroup, PrivateMessage, UserBlock
from judge.models import CommentVote, ContestCheatEvent, ContestMoss, ContestQuestion, CourseAIJob, \
    CourseAttempt, \
    CourseMark, CourseProgress, HintView, Homework, LanguageLimit, \
    ProblemClarification, ProblemCodeAlias, QuizPlayer, QuizQuestion, Rating, RuntimeVersion, StudyStats, TeacherProblem

admin.site.register(BlogPost, BlogPostAdmin)
admin.site.register(Comment, CommentAdmin)
admin.site.register(CommentLock)
admin.site.register(Contest, ContestAdmin)
admin.site.register(ContestParticipation, ContestParticipationAdmin)
admin.site.register(ContestTag, ContestTagAdmin)
admin.site.unregister(FlatPage)
admin.site.register(FlatPage, FlatPageAdmin)
admin.site.register(Judge, JudgeAdmin)
admin.site.register(Language, LanguageAdmin)
admin.site.register(License, LicenseAdmin)
admin.site.register(LogEntry, LogEntryAdmin)
admin.site.register(MiscConfig, MiscConfigAdmin)
admin.site.register(SiteTheme, SiteThemeAdmin)
admin.site.register(NavigationBar, NavigationBarAdmin)
admin.site.register(Class, ClassAdmin)
admin.site.register(Organization, OrganizationAdmin)
admin.site.register(OrganizationRequest, OrganizationRequestAdmin)
admin.site.register(InstitutionRequest, InstitutionRequestAdmin)
admin.site.register(Problem, ProblemAdmin)
admin.site.register(ProblemGroup, ProblemGroupAdmin)
admin.site.register(ProblemPointsVote, ProblemPointsVoteAdmin)
admin.site.register(ProblemType, ProblemTypeAdmin)
admin.site.register(Profile, ProfileAdmin)
admin.site.register(Submission, SubmissionAdmin)
admin.site.register(Ticket, TicketAdmin)
admin.site.register(WorkspaceFile, WorkspaceFileAdmin)
admin.site.register(TypingResult, TypingResultAdmin)
admin.site.register(Quiz, QuizAdmin)
admin.site.register(QuizReport, QuizReportAdmin)
admin.site.register(GameSession, GameSessionAdmin)
admin.site.register(Course, CourseAdmin)
admin.site.register(CourseLesson, CourseLessonAdmin)
admin.site.register(CourseBlock, CourseBlockAdmin)
admin.site.register(CourseQuestion, CourseQuestionAdmin)
admin.site.register(CourseEnrollment, CourseEnrollmentAdmin)
admin.site.register(CourseWork, CourseWorkAdmin)
admin.site.register(CourseComment, CourseCommentAdmin)
admin.site.register(CourseMaterial, CourseMaterialAdmin)
admin.site.register(AIUsage, AIUsageAdmin)
admin.site.register(CourseReview, CourseReviewAdmin)
admin.site.register(DailyProblem, DailyProblemAdmin)
admin.site.register(DailyActivity, DailyActivityAdmin)
admin.site.register(UserAchievement, UserAchievementAdmin)
admin.site.register(StudyGroup, StudyGroupAdmin)
admin.site.register(TeacherRequest, TeacherRequestAdmin)
for _model, _model_admin in (
        (ProblemClarification, ProblemClarificationAdmin), (LanguageLimit, LanguageLimitAdmin),
        (ProblemCodeAlias, ProblemCodeAliasAdmin), (Rating, RatingAdmin), (ContestCheatEvent, ContestCheatEventAdmin),
        (ContestMoss, ContestMossAdmin), (ContestQuestion, ContestQuestionAdmin), (CommentVote, CommentVoteAdmin),
        (RuntimeVersion, RuntimeVersionAdmin),
        (QuizQuestion, QuestionAdmin), (QuizPlayer, PlayerAdmin), (CourseMark, CourseMarkAdmin),
        (CourseProgress, CourseProgressAdmin), (CourseAttempt, CourseAttemptAdmin), (CourseAIJob, CourseAIJobAdmin),
        (HintView, HintViewAdmin),
        (Homework, HomeworkAdmin), (StudyStats, StudyStatsAdmin), (TeacherProblem, TeacherProblemAdmin),
        (PyLandProgress, PyLandProgressAdmin), (PyLandProject, PyLandProjectAdmin),
        (CosmosProgress, CosmosProgressAdmin), (CosmosProject, CosmosProjectAdmin),
        (CosmosExplored, CosmosExploredAdmin), (HanoiProgress, HanoiProgressAdmin),
        (Notification, NotificationAdmin), (PrivateMessage, PrivateMessageAdmin), (UserBlock, UserBlockAdmin),
        (Computer, ComputerAdmin), (PcGroup, PcGroupAdmin), (PcAction, PcActionAdmin), (PcCode, PcCodeAdmin)):
    admin.site.register(_model, _model_admin)
for _model, _model_admin in EXAM_ADMINS:
    admin.site.register(_model, _model_admin)
admin.site.unregister(User)
admin.site.register(User, UserAdmin)
admin.site.unregister(Group)
admin.site.register(Group, GroupAdmin)
admin.site.register(ActivityLog, ActivityLogAdmin)


# Superusers have a limited admin: only the developers (judge/utils/roles.py) see these, and their opening of
# somebody's private messages or files goes to the activity log.
DEVELOPER_ONLY = {
    'judge.aikey', 'judge.aicheckusage', 'judge.aicheckallowance', 'judge.aiusage', 'judge.privatemessage',
    'judge.userblock', 'judge.workspacefile', 'judge.miscconfig', 'judge.activitylog', 'admin.logentry',
    'judge.computer', 'judge.pcgroup', 'judge.pcaction', 'judge.pccode',
}
DEVELOPER_ONLY_APPS = {'social_django', 'impersonate'}
PRIVATE = {'judge.privatemessage', 'judge.userblock', 'judge.workspacefile', 'judge.computer', 'judge.pcaction'}
PERMISSION_CHECKS = ('has_view_permission', 'has_add_permission', 'has_change_permission', 'has_delete_permission',
                     'has_module_permission')


def developers_only(model_admin):
    for name in PERMISSION_CHECKS:
        original = getattr(model_admin, name)

        def check(request, *args, _original=original, **kwargs):
            return roles.is_developer(request.user) and _original(request, *args, **kwargs)
        setattr(model_admin, name, check)


def logged_views(model_admin):
    for name in ('changelist_view', 'change_view'):
        original = getattr(model_admin, name)

        def view(request, *args, _original=original, _name=name, **kwargs):
            object_id = kwargs.get('object_id') or (args[0] if args else '')
            activity.log_view(request, model_admin.model.__name__, object_id,
                              request.GET.urlencode()[:200] if _name == 'changelist_view' else '')
            return _original(request, *args, **kwargs)
        setattr(model_admin, name, view)


def restrict_admin():
    """Called after every app has registered its models (dmoj/urls.py)."""
    for model, model_admin in list(admin.site._registry.items()):
        if getattr(model_admin, '_restricted', False):
            continue
        model_admin._restricted = True
        label = model._meta.label_lower
        if label in DEVELOPER_ONLY or model._meta.app_label in DEVELOPER_ONLY_APPS:
            developers_only(model_admin)
        if label in PRIVATE:
            logged_views(model_admin)


restrict_admin()


# Every table of the judge app goes into one of these blocks, in this order, in the menu and on the main page.
JUDGE_SECTIONS = (
    (_('Соревнования'), ('Contest', 'ContestParticipation', 'ContestTag', 'ContestQuestion', 'ContestCheatEvent',
                         'ContestMoss', 'Rating')),
    (_('Задачи'), ('Problem', 'ProblemGroup', 'ProblemType', 'ProblemClarification', 'ProblemCodeAlias',
                   'LanguageLimit', 'ProblemPointsVote', 'License')),
    (_('Посылки и проверка'), ('Submission', 'Judge', 'Language', 'RuntimeVersion')),
    (_('Пользователи'), ('Profile', 'Organization', 'Class', 'OrganizationRequest', 'InstitutionRequest')),
    (_('Курсы'), ('Course', 'CourseLesson', 'CourseBlock', 'CourseMaterial', 'CourseQuestion', 'CourseEnrollment',
                  'CourseWork', 'CourseComment', 'CourseReview', 'TeacherRequest', 'CourseMark', 'CourseProgress',
                  'CourseAttempt', 'CourseAIJob')),
    (_('Обучение'), ('DailyProblem', 'DailyActivity', 'UserAchievement', 'StudyGroup', 'Homework', 'StudyStats',
                     'HintView', 'TeacherProblem', 'TypingResult',
                     'PyLandProgress', 'PyLandProject', 'CosmosProgress', 'CosmosProject', 'CosmosExplored',
                     'HanoiProgress')),
    (_('Формы'), ('Exam', 'ExamTemplate', 'ExamAttempt', 'ExamAnswer', 'ExamEvent', 'ExamDecision', 'ExamAppeal',
                  'ExamSimilarity')),
    (_('Викторины'), ('Quiz', 'QuizReport', 'GameSession', 'Question', 'Player')),
    (_('Общение'), ('Comment', 'CommentLock', 'CommentVote', 'Ticket', 'Notification')),
    (_('Сайт'), ('SiteTheme', 'NavigationBar', 'BlogPost')),
    # Only the developers see these tables (DEVELOPER_ONLY), so for anybody else these blocks are not there.
    (_('Олимп Класс'), ('Computer', 'PcGroup', 'PcAction', 'PcCode')),
    (_('Разработчик'), ('ActivityLog', 'AIKey', 'AIUsage', 'AICheckUsage', 'AICheckAllowance', 'PrivateMessage',
                        'UserBlock', 'WorkspaceFile', 'MiscConfig')),
)
QUIZ_MODELS = set(JUDGE_SECTIONS[7][1])
# Other apps go after the judge blocks: the ones used more often first.
OTHER_APPS = ('auth', 'flatpages', 'registration', 'impersonate', 'social_django', 'redirects', 'sites', 'admin')
_judge_app_list = admin.site.get_app_list


def get_app_list(request, app_label=None):
    judge, others = [], []
    for app in _judge_app_list(request, app_label):
        if app['app_label'] != 'judge':
            others.append(app)
            continue
        models = {m['object_name']: m for m in app['models']}
        for name, object_names in JUDGE_SECTIONS:
            section = [models.pop(n) for n in object_names if n in models]
            if section:
                judge.append(dict(app, name=name, models=section,
                                  app_url=section[0].get('admin_url') or app['app_url']))
        if models:
            judge.append(dict(app, name=_('Другое'), models=sorted(models.values(), key=lambda m: str(m['name']))))
    others.sort(key=lambda a: OTHER_APPS.index(a['app_label']) if a['app_label'] in OTHER_APPS else len(OTHER_APPS))
    return judge + others


admin.site.get_app_list = get_app_list
_app_index = admin.site.app_index


def app_index(request, app_label, extra_context=None):
    # One app is shown as several blocks, so the page takes the app's own name.
    from django.apps import apps
    context = {'title': apps.get_app_config(app_label).verbose_name, **(extra_context or {})}
    return _app_index(request, app_label, context)


admin.site.app_index = app_index


_each_context = admin.site.each_context


def each_context(request):
    context = _each_context(request)
    context['is_developer'] = roles.is_developer(request.user)
    return context


admin.site.each_context = each_context


admin.site.site_header = 'OshSU Olymp'
admin.site.site_title = 'OshSU Olymp'
admin.site.index_title = _('Администрирование сайта')
