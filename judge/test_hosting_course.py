"""The course step «Проект на хостинге» and the teacher's list of handed-in projects: the editor's mode, the
learner's choice of their own running project, the work with the commit of that moment, the grading page with the
address and the repository at that commit, no automatic or model check, and the teacher page with its restart."""
from unittest.mock import patch

from django.test import Client
from django.urls import reverse

from judge.models import Course, CourseBlock, CourseWork, HostedBuild, HostedProject, HostedSubmission
from judge.test_courses import CourseBase, add_block, add_lesson, make_course
from judge.utils import course_grader, course_hosting, course_logic

SHA = 'a1b2c3d4e5f60718293a4b5c6d7e8f9012345678'
OLD = '0' * 40


class HostingStepBase(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='Веб-разработка')
        self.lesson = add_lesson(self.course, title='Деплой')
        self.block = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, title='Свой сайт',
                               data=course_hosting.settings())
        self.enrollment = self.enroll(self.course)
        self.site = self.project(self.student, 'stud-site', repo_full_name='stud/site')
        self.build(self.site, 1, OLD)
        self.current = self.build(self.site, 2, SHA)
        HostedProject.objects.filter(id=self.site.id).update(current_build=self.current, last_commit=SHA)
        self.site.refresh_from_db()

    def project(self, user, slug, status=HostedProject.RUNNING, **kwargs):
        return HostedProject.objects.create(owner=user.profile, name=slug.title(), slug=slug, status=status, **kwargs)

    def build(self, project, number, commit, status=HostedBuild.SUCCESS):
        return HostedBuild.objects.create(project=project, number=number, commit=commit, status=status)

    def lesson_page(self, user=None):
        return self.login(user or self.student).get(reverse('course_lesson', args=[self.course.key, self.lesson.id]))

    def hand_in(self, project_id, user=None):
        return self.login(user or self.student).post(
            reverse('course_submit_work', args=[self.course.key, self.lesson.id, self.block.id]),
            {'project': project_id})


class EditorTest(HostingStepBase):
    def save(self, mode, **extra):
        post = {'action': 'block_save', 'block': self.block.id, 'title': 'Сайт', 'text': 'Разместите сайт',
                'points': '12', 'mode': mode, 'a_criteria': ''}
        post.update(extra)
        return self.login(self.teacher).post(reverse('course_edit_do', args=[self.course.key]), post)

    def test_the_teacher_picks_the_mode(self):
        self.block.data = {}
        self.block.save()
        self.save('hosting')
        self.block.refresh_from_db()
        self.assertTrue(course_hosting.is_hosting(self.block))
        self.assertEqual(self.block.points, 12)
        self.assertEqual(self.block.data['allow_file'], False)
        page = self.login(self.teacher).get(reverse('course_edit_lesson', args=[self.course.key, self.lesson.id]))
        self.assertContains(page, '<option value="hosting" selected>')
        self.assertNotContains(page, '<option value="" selected>')
        self.save('', allow_text='1')
        self.block.refresh_from_db()
        self.assertFalse(course_hosting.is_hosting(self.block))
        self.assertNotIn('mode', self.block.data)


class LearnerTest(HostingStepBase):
    def test_the_picker_lists_only_own_running_projects(self):
        self.project(self.student, 'stud-broken', status=HostedProject.ERROR)
        never_built = self.project(self.student, 'stud-new')
        self.build(never_built, 1, SHA, status=HostedBuild.FAILED)
        HostedProject.objects.filter(id=never_built.id).update(status=HostedProject.SLEEPING)
        base = self.project(self.student, 'stud-base', status=HostedProject.SLEEPING, kind=HostedProject.APP)
        self.project(self.student2, 'other-site')
        page = self.lesson_page()
        self.assertContains(page, 'data-hosting-step')
        self.assertContains(page, 'value="%d"' % self.site.id)
        self.assertContains(page, 'value="%d"' % base.id)
        self.assertContains(page, 'stud-site.oshsu.xyz')
        for slug in ('stud-broken', 'stud-new', 'other-site'):
            self.assertNotContains(page, slug)

    def test_no_projects_link_to_a_new_one(self):
        self.enroll(self.course, self.student2)
        page = self.lesson_page(self.student2)
        self.assertContains(page, reverse('hosting_new'))
        self.assertNotContains(page, 'name="project"')

    def test_hand_in_keeps_the_commit_of_that_moment(self):
        response = self.hand_in(self.site.id)
        self.assertEqual(response.status_code, 302)
        work = CourseWork.objects.get(enrollment=self.enrollment, block=self.block)
        self.assertEqual(work.status, CourseWork.PENDING)
        self.assertEqual(work.text, 'https://stud-site.oshsu.xyz/\nstud/site@a1b2c3d')
        handed = HostedSubmission.objects.get(work=work)
        self.assertEqual((handed.project_id, handed.commit, handed.build_id, handed.url),
                         (self.site.id, SHA, self.current.id, 'https://stud-site.oshsu.xyz/'))
        self.site.refresh_from_db()
        self.assertFalse(self.site.keep)
        page = self.lesson_page()
        self.assertContains(page, 'Ждёт проверки')
        self.assertContains(page, 'https://github.com/stud/site/tree/%s' % SHA)

        # A later push does not change what was handed in; handing in again makes a new version.
        newer = self.build(self.site, 3, 'f' * 40)
        HostedProject.objects.filter(id=self.site.id).update(current_build=newer)
        self.hand_in(self.site.id)
        works = CourseWork.objects.filter(enrollment=self.enrollment, block=self.block).order_by('id')
        self.assertEqual(works.count(), 2)
        self.assertEqual(works[0].hosted.commit, SHA)
        self.assertEqual(works[1].hosted.commit, 'f' * 40)

    def test_a_failed_current_build_hands_in_the_last_good_one(self):
        broken = self.build(self.site, 3, 'e' * 40, status=HostedBuild.FAILED)
        HostedProject.objects.filter(id=self.site.id).update(current_build=broken)
        self.hand_in(self.site.id)
        self.assertEqual(HostedSubmission.objects.get().build_id, self.current.id)

    def test_other_learners_projects_and_nonsense_are_refused(self):
        foreign = self.project(self.student2, 'other-site', repo_full_name='x/y')
        self.build(foreign, 1, SHA)
        for value in (foreign.id, 'abc', '', 10 ** 9):
            with self.subTest(value=value):
                response = self.hand_in(value)
                self.assertEqual(response.status_code, 200)
        self.assertFalse(CourseWork.objects.exists())
        self.assertFalse(HostedSubmission.objects.exists())

    def test_graded_work_is_not_replaced(self):
        self.hand_in(self.site.id)
        CourseWork.objects.update(status=CourseWork.GRADED, grade=9)
        self.assertContains(self.hand_in(self.site.id), 'Работа уже оценена.')
        self.assertEqual(CourseWork.objects.count(), 1)
        self.assertNotContains(self.lesson_page(), 'name="project"')

    def test_no_automatic_or_model_check(self):
        Course.objects.filter(id=self.course.id).update(auto_mode=True, ai_check=True)
        with patch.object(course_grader, 'is_available', return_value=True), \
                patch.object(course_grader, 'launch') as launch, \
                patch.object(course_logic, 'autograde') as autograde:
            self.hand_in(self.site.id)
            launch.assert_not_called()
            autograde.assert_not_called()
            work = CourseWork.objects.get()
            self.assertFalse(course_grader.check(work.id))
            self.assertEqual(course_logic.autograde_pending(self.course), 0)
            response = self.login(self.teacher).post(reverse('course_ai_check', args=[self.course.key, work.id]))
            self.assertContains(response, 'Проект на хостинге проверяет преподаватель.')
            launch.assert_not_called()
            page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]))
        self.assertNotContains(page, 'Проверить с ИИ')
        work.refresh_from_db()
        self.assertEqual(work.status, CourseWork.PENDING)
        self.assertFalse(course_grader.unchecked_old_works().filter(id=work.id).exists())


class GradingTest(HostingStepBase):
    def test_the_teacher_sees_the_address_and_the_commit_and_grades(self):
        self.hand_in(self.site.id)
        work = CourseWork.objects.get()
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]))
        self.assertContains(page, 'id="work-%d"' % work.id)
        self.assertContains(page, 'data-hosted')
        self.assertContains(page, 'https://stud-site.oshsu.xyz/')
        self.assertContains(page, 'https://github.com/stud/site/tree/%s' % SHA)
        self.assertContains(page, reverse('hosting_view', args=[self.site.id]))
        self.assertContains(page, 'data-hosting-list')
        self.login(self.teacher).post(reverse('course_grade', args=[self.course.key, work.id]),
                                      {'result': 'grade', 'grade': '8', 'comment': 'Хорошо'})
        work.refresh_from_db()
        self.assertEqual((work.status, work.grade), (CourseWork.GRADED, 8))

    def test_no_projects_link_without_such_steps(self):
        plain = make_course(self.teacher, title='Без проектов')
        page = self.login(self.teacher).get(reverse('course_grading', args=[plain.key]))
        self.assertNotContains(page, 'data-hosting-list')

    def test_one_work_opened_from_the_teacher_page(self):
        self.hand_in(self.site.id)
        other = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=5, title='Эссе', data={})
        CourseWork.objects.create(enrollment=self.enrollment, block=other, text='Текст эссе')
        work = CourseWork.objects.get(block=self.block)
        page = self.login(self.teacher).get(reverse('course_grading', args=[self.course.key]),
                                            {'work': work.id})
        self.assertContains(page, 'id="work-%d"' % work.id)
        self.assertNotContains(page, 'Текст эссе')


class TeacherPageTest(HostingStepBase):
    def setUp(self):
        super().setUp()
        self.hand_in(self.site.id)
        self.work = CourseWork.objects.get()
        self.url = reverse('hosting_teacher')

    def test_who_may_open_it(self):
        self.assertEqual(Client().get(self.url).status_code, 302)
        self.assertEqual(self.login(self.student).get(self.url).status_code, 404)
        make_course(self.other_teacher, title='Другой курс')
        page = self.login(self.other_teacher).get(self.url)
        self.assertContains(page, 'Проектов нет')
        self.assertNotContains(page, 'stud-site')

    def test_rows(self):
        page = self.login(self.teacher).get(self.url)
        self.assertContains(page, 'stud')
        self.assertContains(page, 'Веб-разработка')
        self.assertContains(page, 'Деплой · Свой сайт')
        self.assertContains(page, 'https://stud-site.oshsu.xyz/')
        self.assertContains(page, 'https://github.com/stud/site/tree/%s' % SHA)
        self.assertContains(page, 'stud/site@a1b2c3d')
        self.assertContains(page, '%s?work=%d' % (reverse('course_grading', args=[self.course.key]), self.work.id))
        self.assertContains(page, reverse('hosting_view', args=[self.site.id]))
        self.assertContains(page, 'Работает')
        self.assertContains(page, 'Перезапустить')
        self.assertContains(page, 'data-live="#ht-rows"')

    def test_only_the_newest_version(self):
        self.hand_in(self.site.id)
        page = self.login(self.teacher).get(self.url)
        self.assertEqual(page.content.decode().count('data-submission='), 1)

    def test_search(self):
        found = self.login(self.teacher).get(self.url, {'q': 'stud-site'})
        self.assertContains(found, 'https://stud-site.oshsu.xyz/')
        found = self.login(self.teacher).get(self.url, {'q': 'веб'})
        self.assertContains(found, 'https://stud-site.oshsu.xyz/')
        empty = self.login(self.teacher).get(self.url, {'q': 'нет-такого'})
        self.assertContains(empty, 'Ничего не нашлось.')

    def test_restart(self):
        with patch('judge.utils.hosting.service.restart') as restart:
            response = self.login(self.teacher).post(self.url, {'project': self.site.id, 'back': self.url + '?q=stud'})
        self.assertEqual(response['Location'], '%s?q=stud&done=%d' % (self.url, self.site.id))
        restart.assert_called_once()
        self.assertEqual(restart.call_args.args[0].id, self.site.id)
        self.assertEqual(restart.call_args.kwargs['by'], self.teacher.profile)
        page = self.login(self.teacher).get(self.url, {'done': self.site.id})
        self.assertContains(page, 'Перезапускается')

    def test_restart_refused(self):
        make_course(self.other_teacher, title='Другой курс')
        stranger = self.project(self.student2, 'free-site')
        with patch('judge.utils.hosting.service.restart') as restart:
            self.assertEqual(self.login(self.other_teacher).post(self.url, {'project': self.site.id}).status_code, 404)
            self.assertEqual(self.login(self.teacher).post(self.url, {'project': stranger.id}).status_code, 404)
            self.assertEqual(self.login(self.teacher).post(self.url, {'project': 'x'}).status_code, 404)
            HostedProject.objects.filter(id=self.site.id).update(status=HostedProject.ARCHIVED)
            response = self.login(self.teacher).post(self.url, {'project': self.site.id,
                                                                'back': 'https://evil.example'})
            self.assertEqual(response['Location'], self.url)
        restart.assert_not_called()

    def test_restart_error_is_shown(self):
        from judge.utils.hosting.rules import HostingError
        with patch('judge.utils.hosting.service.restart', side_effect=HostingError('Агент не на связи')):
            response = self.login(self.teacher).post(self.url, {'project': self.site.id})
        self.assertContains(response, 'Агент не на связи', status_code=400)
