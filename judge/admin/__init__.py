from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.contrib.flatpages.models import FlatPage

from judge.admin.comments import CommentAdmin
from judge.admin.contest import ContestAdmin, ContestParticipationAdmin, ContestTagAdmin
from judge.admin.course import CourseAdmin, CourseBlockAdmin, CourseCommentAdmin, CourseEnrollmentAdmin, \
    CourseLessonAdmin, CourseMaterialAdmin, CourseQuestionAdmin, CourseReviewAdmin, CourseWorkAdmin
from judge.admin.games import PyLandProgressAdmin, PyLandProjectAdmin
from judge.admin.interface import BlogPostAdmin, FlatPageAdmin, LicenseAdmin, LogEntryAdmin, NavigationBarAdmin
from judge.admin.organization import ClassAdmin, InstitutionRequestAdmin, OrganizationAdmin, OrganizationRequestAdmin
from judge.admin.problem import ProblemAdmin, ProblemPointsVoteAdmin
from judge.admin.profile import ProfileAdmin, UserAdmin
from judge.admin.exam import EXAM_ADMINS
from judge.admin.quiz import GameSessionAdmin, QuizAdmin, QuizReportAdmin
from judge.admin.records import CardStateAdmin, CommentVoteAdmin, ContestCheatEventAdmin, ContestMossAdmin, \
    ContestQuestionAdmin, \
    CourseAIJobAdmin, CourseAttemptAdmin, CourseMarkAdmin, CourseProgressAdmin, DeckResultAdmin, HintViewAdmin, \
    HomeworkAdmin, LanguageLimitAdmin, NotificationAdmin, OrtAttemptAdmin, OrtDayAnswerAdmin, OrtSectionAdmin, \
    PlayerAdmin, \
    ProblemClarificationAdmin, ProblemCodeAliasAdmin, QuestionAdmin, RatingAdmin, RuntimeVersionAdmin, \
    StudyStatsAdmin, TeacherProblemAdmin
from judge.admin.records import AIUsageAdmin
from judge.admin.records import PrivateMessageAdmin, UserBlockAdmin
from judge.admin.runtime import JudgeAdmin, LanguageAdmin
from judge.admin.study import DailyActivityAdmin, DailyProblemAdmin, DeckAdmin, OrtPassageAdmin, \
    OrtQuestionAdmin, StudyGroupAdmin, UserAchievementAdmin
from judge.admin.submission import SubmissionAdmin
from judge.admin.taxon import ProblemGroupAdmin, ProblemTypeAdmin
from judge.admin.teacher_request import TeacherRequestAdmin
from judge.admin.ticket import TicketAdmin
from judge.admin.workspace import TypingResultAdmin, WorkspaceFileAdmin
from judge.models import BlogPost, Class, Comment, CommentLock, Contest, ContestParticipation, \
    ContestTag, Course, CourseBlock, CourseComment, CourseEnrollment, CourseLesson, CourseQuestion, CourseReview, \
    CourseWork, GameSession, Judge, Language, License, MiscConfig, NavigationBar, Organization, \
    OrganizationRequest, Problem, ProblemGroup, ProblemPointsVote, ProblemType, Profile, Quiz, QuizReport, \
    Submission, Ticket, TypingResult, WorkspaceFile
from judge.models import DailyActivity, DailyProblem, Deck, OrtPassage, OrtQuestion, StudyGroup, UserAchievement
from judge.models import TeacherRequest
from judge.models import AIUsage, CourseMaterial
from judge.models import PyLandProgress, PyLandProject
from judge.models import InstitutionRequest
from judge.models import Notification
from judge.models import PrivateMessage, UserBlock
from judge.models import CardState, CommentVote, ContestCheatEvent, ContestMoss, ContestQuestion, CourseAIJob, \
    CourseAttempt, \
    CourseMark, CourseProgress, DeckResult, HintView, Homework, LanguageLimit, OrtAttempt, OrtDayAnswer, OrtSection, \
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
admin.site.register(MiscConfig)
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
admin.site.register(Deck, DeckAdmin)
admin.site.register(OrtQuestion, OrtQuestionAdmin)
admin.site.register(OrtPassage, OrtPassageAdmin)
admin.site.register(StudyGroup, StudyGroupAdmin)
admin.site.register(TeacherRequest, TeacherRequestAdmin)
for _model, _model_admin in (
        (ProblemClarification, ProblemClarificationAdmin), (LanguageLimit, LanguageLimitAdmin),
        (ProblemCodeAlias, ProblemCodeAliasAdmin), (Rating, RatingAdmin), (ContestCheatEvent, ContestCheatEventAdmin),
        (ContestMoss, ContestMossAdmin), (ContestQuestion, ContestQuestionAdmin), (CommentVote, CommentVoteAdmin),
        (RuntimeVersion, RuntimeVersionAdmin),
        (QuizQuestion, QuestionAdmin), (QuizPlayer, PlayerAdmin), (CourseMark, CourseMarkAdmin),
        (CourseProgress, CourseProgressAdmin), (CourseAttempt, CourseAttemptAdmin), (CourseAIJob, CourseAIJobAdmin),
        (HintView, HintViewAdmin), (CardState, CardStateAdmin), (DeckResult, DeckResultAdmin),
        (OrtSection, OrtSectionAdmin), (OrtAttempt, OrtAttemptAdmin), (OrtDayAnswer, OrtDayAnswerAdmin),
        (Homework, HomeworkAdmin), (StudyStats, StudyStatsAdmin), (TeacherProblem, TeacherProblemAdmin),
        (PyLandProgress, PyLandProgressAdmin), (PyLandProject, PyLandProjectAdmin),
        (Notification, NotificationAdmin), (PrivateMessage, PrivateMessageAdmin), (UserBlock, UserBlockAdmin)):
    admin.site.register(_model, _model_admin)
for _model, _model_admin in EXAM_ADMINS:
    admin.site.register(_model, _model_admin)
admin.site.unregister(User)
admin.site.register(User, UserAdmin)


# The quiz lives in the judge app too; show it as its own block in the admin, apart from olympiads.
QUIZ_MODELS = {'Quiz', 'QuizReport', 'GameSession', 'Question', 'Player'}
COURSE_MODELS = {'Course', 'CourseLesson', 'CourseBlock', 'CourseQuestion', 'CourseEnrollment', 'CourseWork',
                 'CourseComment', 'CourseReview', 'TeacherRequest', 'CourseMark', 'CourseProgress', 'CourseAttempt',
                 'CourseAIJob'}
STUDY_MODELS = {'DailyProblem', 'DailyActivity', 'UserAchievement', 'Deck', 'OrtQuestion', 'OrtPassage', 'StudyGroup',
                'CardState', 'DeckResult', 'OrtSection', 'OrtAttempt', 'OrtDayAnswer', 'Homework', 'StudyStats',
                'HintView', 'TeacherProblem', 'PyLandProgress', 'PyLandProject'}
EXAM_MODELS = {'Exam', 'ExamAttempt', 'ExamAnswer', 'ExamEvent', 'ExamDecision', 'ExamAppeal', 'ExamSimilarity',
               'AIKey', 'AICheckUsage', 'AICheckAllowance'}
_judge_app_list = admin.site.get_app_list


def get_app_list(request, app_label=None):
    apps = []
    for app in _judge_app_list(request, app_label):
        if app['app_label'] != 'judge':
            apps.append(app)
            continue
        quiz = [m for m in app['models'] if m['object_name'] in QUIZ_MODELS]
        courses = [m for m in app['models'] if m['object_name'] in COURSE_MODELS]
        study = [m for m in app['models'] if m['object_name'] in STUDY_MODELS]
        tests = [m for m in app['models'] if m['object_name'] in EXAM_MODELS]
        rest = [m for m in app['models']
                if m['object_name'] not in QUIZ_MODELS | COURSE_MODELS | STUDY_MODELS | EXAM_MODELS]
        if rest:
            apps.append(dict(app, name='Олимпиады и задачи', models=rest))
        if quiz:
            apps.append(dict(app, name='Викторины', models=quiz, app_url=quiz[0].get('admin_url') or app['app_url']))
        if courses:
            apps.append(dict(app, name='Курсы', models=courses,
                             app_url=courses[0].get('admin_url') or app['app_url']))
        if study:
            apps.append(dict(app, name='Обучение', models=study, app_url=study[0].get('admin_url') or app['app_url']))
        if tests:
            apps.append(dict(app, name='Тесты', models=tests, app_url=tests[0].get('admin_url') or app['app_url']))
    return apps


admin.site.get_app_list = get_app_list


def _use_site_avatars():
    """The admin top bar shows the same avatar as the site instead of a gravatar identicon."""
    try:
        from wpadmin.templatetags import wpadmin_menu_tags
    except ImportError:
        return
    from judge.jinja2.gravatar import gravatar

    def render(self, context):
        user = context.get('user')
        value = gravatar(user) if user is not None and getattr(user, 'is_authenticated', False) else gravatar('')
        if self.variable is not None:
            context[self.variable] = value
            return ''
        return value

    wpadmin_menu_tags.GravatarUrlNode.render = render


_use_site_avatars()

admin.site.site_header = 'OshSU Olymp'
admin.site.site_title = 'OshSU Olymp'
admin.site.index_title = 'Администрирование сайта'
