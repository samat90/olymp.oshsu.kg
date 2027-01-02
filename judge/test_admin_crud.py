"""The superuser can reach every record of the site: see docs/ADMIN-CRUD.md."""
from django.apps import apps
from django.contrib import admin
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from judge.models import Class, Comment, CommentVote, ContestCheatEvent, ContestMoss, \
    ContestQuestion, Course, CourseAIJob, CourseAttempt, CourseBlock, CourseEnrollment, CourseLesson, CourseMark, \
    CourseProgress, \
    GameSession, HintView, Homework, Judge, Language, LanguageLimit, \
    ProblemClarification, ProblemCodeAlias, ProblemHint, Quiz, QuizAnswer, \
    QuizPlayer, QuizQuestion, Rating, RuntimeVersion, StudyGroup, StudyStats, TeacherProblem
from judge.models.tests.util import create_contest, create_contest_participation, create_organization, \
    create_problem, create_user

# Tables with no admin page of their own, and where they are handled instead.
ELSEWHERE = {
    'judge.hostingconfig': 'the pages of «Проекты», /projects/admin/',
    'judge.hostingagent': 'the pages of «Проекты», /projects/admin/',
    'judge.githubaccount': 'the pages of «Проекты», /projects/admin/',
    'judge.hostedproject': 'the pages of «Проекты», /projects/admin/',
    'judge.hosteddomain': 'the pages of «Проекты», /projects/admin/',
    'judge.projectenv': 'the pages of «Проекты», /projects/admin/',
    'judge.hostedbuild': 'the pages of «Проекты», /projects/admin/',
    'judge.agentcommand': 'the pages of «Проекты», /projects/admin/',
    'judge.hostingquota': 'the pages of «Проекты», /projects/admin/',
    'judge.hostingmetric': 'the pages of «Проекты», /projects/admin/',
    'judge.projectmetric': 'the pages of «Проекты», /projects/admin/',
    'judge.hostedsubmission': 'the pages of «Проекты», /projects/admin/',
    'judge.pushsubscription': 'made by the browsers that allowed push notifications, switched off in the profile',
    'judge.pushkey': 'the key of the push notifications, made on the server and never shown',
    'judge.problemdata': 'the test data page of the problem',
    'judge.pccommand': 'the queue of commands to a computer, sent from «Мои компьютеры»',
    'judge.pcfile': 'files sent to computers from «Мои компьютеры», removed after 7 days',
    'judge.pcapptoken': 'keys of the teacher\'s program of «Олимп Класс», revoked by «Выйти», removed after 180 days',
    'judge.problemtestcase': 'the test data page of the problem',
    'auth.permission': 'made by migrations',
    'contenttypes.contenttype': 'made by migrations',
    'sessions.session': 'sign-in sessions',
    'reversion.revision': 'history of the admin pages',
    'reversion.version': 'history of the admin pages',
    'social_django.code': 'temporary sign-in records',
    'social_django.partial': 'temporary sign-in records',
    'registration.supervisedregistrationprofile': 'not used by this site',
    'judge.solutioncheck': 'the grading page of the course (solutions of problems)',
    'judge.problemopen': 'written by the problem page, read by the copy checks',
    'judge.coursegradechange': 'the page «История оценок» of the course journal',
    'judge.coursetopicchoice': 'the project step of the lesson (the topic a learner took)',
    'judge.coursejoinrequest': 'the page «Слушатели» of the course (requests to join)',
}


def superuser(username='crud_admin'):
    user = create_user(username=username)
    user.is_staff = user.is_superuser = True
    user.save()
    return user


class AdminCoverageTest(TestCase):
    def test_every_table_has_a_place(self):
        inlined = {inline.model for model_admin in admin.site._registry.values() for inline in model_admin.inlines}
        missing = [model._meta.label_lower for model in apps.get_models()
                   if model not in admin.site._registry and model not in inlined and
                   model._meta.label_lower not in ELSEWHERE and not model._meta.auto_created]
        self.assertEqual(missing, [])


class NewAdminPagesTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        self.admin = superuser()
        self.client.force_login(self.admin)

    def records(self):
        """One record of every model that got its admin page."""
        student = create_user(username='crud_student').profile
        problem = create_problem(code='crudp')
        language = Language.objects.get(key='PY3')
        judge = Judge.objects.create(name='crudj', auth_key='k' * 20)
        contest = create_contest(key='crudc')
        participation = create_contest_participation(contest=contest, user=student)
        comment = Comment.objects.create(page='p:crudp', author=student, body='text')
        course = Course.objects.create(author=self.admin.profile, title='C', key='crudcourse1')
        lesson = CourseLesson.objects.create(course=course, title='L')
        block = CourseBlock.objects.create(lesson=lesson)
        enrollment = CourseEnrollment.objects.create(course=course, profile=student)
        quiz = Quiz.objects.create(author=student, title='Q', key='crudquiz')
        question = QuizQuestion.objects.create(quiz=quiz, text='?')
        game = GameSession.objects.create(quiz=quiz, pin='123456', status=GameSession.FINISHED)
        player = QuizPlayer.objects.create(game=game, nickname='n', profile=student)
        QuizAnswer.objects.create(player=player, question=question, question_key=question.id)
        group = StudyGroup.objects.create(teacher=self.admin.profile, title='G', code='CRUD01')
        hint = ProblemHint.objects.create(problem=problem, text='h')
        return [
            ProblemClarification.objects.create(problem=problem, description='d'),
            LanguageLimit.objects.create(problem=problem, language=language, time_limit=1, memory_limit=65536),
            ProblemCodeAlias.objects.create(code='oldcrud', problem=problem),
            Rating.objects.create(user=student, contest=contest, participation=participation, rank=1, rating=1500,
                                  mean=1500, performance=1500, last_rated=timezone.now()),
            ContestCheatEvent.objects.create(participation=participation, kind=ContestCheatEvent.PASTE),
            ContestMoss.objects.create(contest=contest, problem=problem, language='C'),
            ContestQuestion.objects.create(contest=contest, author=student, text='?'),
            CommentVote.objects.create(voter=self.admin.profile, comment=comment, score=1),
            RuntimeVersion.objects.create(language=language, judge=judge, name='python3'),
            question, player,
            CourseMark.objects.create(enrollment=enrollment, lesson=lesson, mark=5),
            CourseProgress.objects.create(enrollment=enrollment, lesson=lesson),
            CourseAttempt.objects.create(enrollment=enrollment, block=block),
            CourseAIJob.objects.create(profile=student, course=course),
            HintView.objects.create(profile=student, hint=hint),
            Homework.objects.create(group=group, title='H'),
            StudyStats.objects.create(profile=student),
            TeacherProblem.objects.create(problem=problem, owner=student),
            group, lesson, enrollment,
        ]

    def test_list_view_and_delete_confirmation(self):
        for record in self.records():
            name = 'admin:judge_%s_' % record._meta.model_name
            with self.subTest(model=record._meta.model_name):
                self.assertEqual(self.client.get(reverse(name + 'changelist')).status_code, 200)
                self.assertEqual(self.client.get(reverse(name + 'change', args=[record.pk])).status_code, 200)
                confirmation = self.client.get(reverse(name + 'delete', args=[record.pk]))
                self.assertEqual(confirmation.status_code, 200)
                self.assertTrue(type(record).objects.filter(pk=record.pk).exists())

    def test_add_pages(self):
        for model in ('problemclarification', 'languagelimit', 'problemcodealias', 'question', 'coursemark',
                      'courseprogress', 'homework', 'teacherproblem', 'courselesson', 'class'):
            with self.subTest(model=model):
                self.assertEqual(self.client.get(reverse('admin:judge_%s_add' % model)).status_code, 200)

    def test_superuser_adds_a_class_without_running_the_organization(self):
        organization = create_organization(name='crudorg')
        response = self.client.post(reverse('admin:judge_class_add'), {
            'name': '11A', 'slug': '11a', 'organization': organization.pk, 'access_code': '', 'description': '',
            'admins': [self.admin.profile.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Class.objects.filter(name='11A', organization=organization).exists())

    def delete(self, record):
        name = 'admin:judge_%s_delete' % record._meta.model_name
        response = self.client.post(reverse(name, args=[record.pk]), {'post': 'yes'})
        self.assertEqual(response.status_code, 302)

    def test_deleting_a_comment_vote_takes_its_score_back(self):
        comment = Comment.objects.create(page='b:1', author=self.admin.profile, body='t', score=3)
        vote = CommentVote.objects.create(voter=self.admin.profile, comment=comment, score=1)
        self.delete(vote)
        comment.refresh_from_db()
        self.assertEqual(comment.score, 2)

    def test_deleting_an_enrollment_recounts_the_learners(self):
        course = Course.objects.create(author=self.admin.profile, title='C', key='crudcourse2', enrollments_count=1)
        self.delete(CourseEnrollment.objects.create(course=course, profile=create_user(username='crud_l').profile))
        course.refresh_from_db()
        self.assertEqual(course.enrollments_count, 0)

    def test_deleting_a_player_recounts_the_quiz(self):
        quiz = Quiz.objects.create(author=self.admin.profile, title='Q', key='crudquiz2', participations=1)
        question = QuizQuestion.objects.create(quiz=quiz, text='?')
        game = GameSession.objects.create(quiz=quiz, pin='654321', status=GameSession.FINISHED)
        player = QuizPlayer.objects.create(game=game, nickname='n')
        QuizAnswer.objects.create(player=player, question=question, question_key=question.id)
        with self.captureOnCommitCallbacks(execute=True):
            self.delete(player)
        quiz.refresh_from_db()
        self.assertEqual(quiz.participations, 0)

    def test_deleting_a_rating_returns_the_previous_one(self):
        profile = create_user(username='crud_r').profile
        ratings = []
        for number, value in enumerate((1200, 1400)):
            ended = timezone.now() - timezone.timedelta(days=2 - number)
            contest = create_contest(key='crudr%d' % number, end_time=ended)
            participation = create_contest_participation(contest=contest, user=profile)
            ratings.append(Rating.objects.create(user=profile, contest=contest, participation=participation, rank=1,
                                                 rating=value, mean=value, performance=value,
                                                 last_rated=timezone.now()))
        self.delete(ratings[1])
        profile.refresh_from_db()
        self.assertEqual(profile.rating, 1200)

    def test_staff_without_permissions_gains_nothing(self):
        staff = create_user(username='crud_staff')
        staff.is_staff = True
        staff.save()
        group = StudyGroup.objects.create(teacher=self.admin.profile, title='G', code='CRUD02')
        client = Client()
        client.force_login(staff)
        for url in (reverse('admin:judge_studygroup_delete', args=[group.pk]),
                    reverse('admin:judge_homework_changelist'), reverse('admin:judge_commentvote_changelist')):
            self.assertEqual(client.get(url).status_code, 403, url)
