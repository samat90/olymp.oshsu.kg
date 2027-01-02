from reversion import revisions

from judge.models.choices import ACE_THEMES, EFFECTIVE_MATH_ENGINES, MATH_ENGINES_CHOICES, TIMEZONE
from judge.models.comment import Comment, CommentLock, CommentVote
from judge.models.computers import Computer, PcAction, PcAppToken, PcCode, PcCommand, PcFile, PcGroup
from judge.models.contest import Contest, ContestCheatEvent, ContestMoss, ContestParticipation, ContestProblem, \
    ContestQuestion, ContestSubmission, ContestTag, Rating
from judge.models.cosmos import CosmosExplored, CosmosProgress, CosmosProject
from judge.models.course import Course, CourseAttempt, CourseBlock, CourseComment, CourseEnrollment, \
    CourseGradeChange, CourseJoinRequest, CourseLesson, CourseMark, CourseMaterial, CourseModule, CourseOption, \
    CourseProgress, CourseQuestion, CourseReview, CourseTopicChoice, CourseWork, ProblemOpen, SolutionCheck
from judge.models.course_ai import AIUsage, CourseAIJob
from judge.models.games import PyLandProgress, PyLandProject
from judge.models.hanoi import HanoiProgress
from judge.models.hints import HintView, ProblemHint
from judge.models.interface import BlogPost, MiscConfig, NavigationBar, SiteTheme, validate_regex
from judge.models.problem import LanguageLimit, License, Problem, ProblemCodeAlias, ProblemClarification, \
    ProblemGroup, ProblemPointsVote, ProblemTranslation, ProblemType, Solution, SubmissionSourceAccess, \
    TranslatedProblemQuerySet, taxon_label
from judge.models.problem_data import CHECKERS, ProblemData, ProblemTestCase, problem_data_storage, \
    problem_directory_file
from judge.models.profile import Class, EXPLICIT_RIGHTS, IMPLICIT_RIGHTS, InstitutionRequest, Organization, \
    OrganizationRequest, Profile, TEACHER_RIGHTS, WebAuthnCredential
from judge.models.quiz import Answer as QuizAnswer, GameSession, Option as QuizOption, Player as QuizPlayer, \
    Question as QuizQuestion, Quiz, QuizReport
from judge.models.runtime import Judge, Language, RuntimeVersion
from judge.models.study import DailyActivity, DailyProblem, StudyStats, UserAchievement
from judge.models.submission import SUBMISSION_RESULT, Submission, SubmissionSource, SubmissionTestCase
from judge.models.ticket import Ticket, TicketMessage
from judge.models.typing import TypingResult
from judge.models.workspace import WorkspaceFile
from judge.models.classroom import GroupMember, Homework, HomeworkItem, HomeworkMark, StudyGroup  # noqa: I100
from judge.models.teacher import TeacherProblem, TeacherRequest
from judge.models.notification import Notification  # noqa: I100
from judge.models.exam import AICheckAllowance, AICheckUsage, AIKey, Exam, ExamAnswer, ExamAppeal, ExamAttempt, \
    ExamBlock, ExamDecision, ExamEvent, ExamSimilarity, ExamTemplate  # noqa: I100
from judge.models.message import MESSAGE_MAX_LENGTH, PrivateMessage, UserBlock  # noqa: I100
from judge.models.activity import ActivityLog  # noqa: I100
from judge.models.push import PushKey, PushSubscription  # noqa: I100
from judge.models.hosting import AgentCommand, GithubAccount, HostedBuild, HostedDomain, HostedProject, \
    HostedSubmission, HostingAgent, HostingConfig, HostingMetric, HostingQuota, ProjectEnv, ProjectMetric  # noqa: I100

revisions.register(Profile, exclude=['points', 'last_access', 'ip', 'rating', 'tour_version', 'notify_sounds'])
revisions.register(Problem, follow=['language_limits'])
revisions.register(LanguageLimit)
revisions.register(Contest, follow=['contest_problems'])
revisions.register(ContestProblem)
revisions.register(Organization)
revisions.register(BlogPost)
revisions.register(Solution)
revisions.register(Judge, fields=['name', 'created', 'auth_key', 'description'])
revisions.register(Language)
revisions.register(Comment, fields=['author', 'time', 'page', 'score', 'body', 'hidden', 'parent'])
del revisions
