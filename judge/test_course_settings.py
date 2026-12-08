"""Course settings by sections, and test rules inherited course -> module -> lesson -> step."""
from datetime import timedelta
from importlib import import_module

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from judge.models import Course, CourseAttempt, CourseBlock, CourseEnrollment, CourseModule
from judge.test_courses import CourseBase, add_block, add_lesson, add_test, make_course, right_answers
from judge.utils import course_rules, gradebook


class SettingsBase(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher)
        self.module = CourseModule.objects.create(course=self.course, title='Модуль', order=0)
        self.lesson = add_lesson(self.course, module=self.module)
        self.test = add_test(self.lesson)

    def url(self, name='course_system'):
        return reverse(name, args=[self.course.key])

    def save(self, section, user=None, **data):
        data.update(action='save', section=section)
        return self.login(user or self.teacher).post(self.url(), data)

    def send(self, block=None, user=None, answers=None):
        block = block or self.test
        url = reverse('course_submit_test', args=[self.course.key, block.lesson_id, block.id])
        return self.login(user or self.student).post(url, answers or {})

    def lesson_page(self, user=None):
        return self.login(user or self.student).get(
            reverse('course_lesson', args=[self.course.key, self.lesson.id]))

    def options(self, **values):
        Course.objects.filter(id=self.course.id).update(options=values)
        self.course.refresh_from_db()


class InheritanceTests(SettingsBase):
    def rules(self):
        self.course.refresh_from_db()
        self.module.refresh_from_db()
        self.lesson.refresh_from_db()
        self.lesson.module = self.module
        return course_rules.of_block(self.course, self.lesson, self.test)

    def test_nothing_set_means_no_limit(self):
        rules = self.rules()
        self.assertEqual((rules['attempts'], rules['pause'], rules['pass_percent'], rules['late']), (0, 0, 0, False))
        self.assertEqual((rules['shuffle'], rules['show_answers']), (False, True))

    def test_the_nearest_level_wins(self):
        self.options(attempts=5, pause=10)
        self.assertEqual(self.rules()['attempts'], 5)
        CourseModule.objects.filter(id=self.module.id).update(rules={'attempts': 4})
        self.assertEqual((self.rules()['attempts'], self.rules()['pause']), (4, 10))
        self.module.refresh_from_db()
        self.lesson.rules = {'attempts': 3}
        self.lesson.save()
        self.assertEqual(self.rules()['attempts'], 3)
        self.test.data = {'attempts': 0}   # zero is a choice of its own: no limit on this step
        self.assertEqual(self.rules()['attempts'], 0)

    def test_broken_values_are_ignored(self):
        self.options(attempts='many', pause=-5, pass_percent=1000, shuffle='maybe')
        rules = self.rules()
        self.assertEqual((rules['attempts'], rules['pause'], rules['pass_percent'], rules['shuffle']), (0, 0, 0, False))


class AttemptTests(SettingsBase):
    def setUp(self):
        super().setUp()
        self.enrollment = self.enroll(self.course)

    def count(self):
        return CourseAttempt.objects.filter(enrollment=self.enrollment).count()

    def test_unlimited_by_default(self):
        for _unused in range(6):
            self.assertEqual(self.send().status_code, 302)
        self.assertEqual(self.count(), 6)

    def test_course_limit_and_step_override(self):
        self.options(attempts=2)
        self.send()
        self.send()
        self.assertContains(self.send(), 'Попытки закончились')
        self.assertContains(self.lesson_page(), 'Попытки: 2/2')
        self.test.data = {'attempts': 0}
        self.test.save()
        self.assertEqual(self.send().status_code, 302)

    def test_pause_between_attempts_keeps_the_key_hidden(self):
        self.options(pause=30, pass_percent=100)
        self.send()
        self.assertContains(self.send(), 'Следующая попытка')
        self.assertEqual(self.count(), 1)
        page = self.lesson_page()
        self.assertContains(page, 'Следующая попытка')
        self.assertNotContains(page, 'co-opt co-key')
        CourseAttempt.objects.all().update(created=timezone.now() - timedelta(minutes=31))
        self.assertEqual(self.send().status_code, 302)

    def test_pass_percent_comes_from_the_course(self):
        self.options(pass_percent=100)
        self.send()
        self.assertFalse(self.progress(self.enrollment).states[self.test.id].done)
        self.options(pass_percent=0)
        self.assertTrue(self.progress(self.enrollment).states[self.test.id].done)

    def test_work_after_the_deadline(self):
        self.lesson.deadline = timezone.now() + timedelta(seconds=-5)
        self.lesson.save()
        CourseEnrollment.objects.filter(id=self.enrollment.id).update(joined=timezone.now() - timedelta(days=2))
        self.enrollment.refresh_from_db()
        self.assertContains(self.send(), 'Срок сдачи прошёл')
        cfg = gradebook.config(self.course)
        self.assertTrue(gradebook.build(self.progress(self.enrollment), [], cfg).entries)
        self.options(late=True)
        self.enrollment.course.refresh_from_db()
        self.assertFalse(gradebook.build(self.progress(self.enrollment), [], cfg).entries)
        self.assertEqual(self.send(answers=right_answers(self.test)).status_code, 302)

    def test_late_work_for_assignments(self):
        work = add_block(self.lesson, CourseBlock.ASSIGNMENT)
        self.lesson.deadline = timezone.now() - timedelta(days=1)
        self.lesson.rules = {'late': True}
        self.lesson.save()
        url = reverse('course_submit_work', args=[self.course.key, self.lesson.id, work.id])
        self.assertEqual(self.login(self.student).post(url, {'text': 'ответ'}).status_code, 302)
        self.assertEqual(work.submissions.count(), 1)


class SectionTests(SettingsBase):
    def test_every_section_opens_for_the_team_only(self):
        for section in ('general', 'access', 'study', 'grading', 'attempts', 'certificate', 'team'):
            url = self.url() + '?s=' + section
            self.assertContains(self.login(self.teacher).get(url), 'co-settings')
            self.assertEqual(self.login(self.student).get(url).status_code, 404)
            self.assertEqual(self.save(section, user=self.student).status_code, 404)

    def test_unknown_section(self):
        self.assertEqual(self.save('nothing').status_code, 404)

    def test_general_does_not_touch_other_sections(self):
        self.options(attempts=3, enroll_open=False)
        Course.objects.filter(id=self.course.id).update(sequential=True, certificate=False, access=Course.LINK)
        response = self.save('general', title='Геометрия', subject='Математика', language='en', status='published')
        self.assertRedirects(response, self.url() + '?s=general')
        self.course.refresh_from_db()
        self.assertEqual((self.course.title, self.course.language), ('Геометрия', 'en'))
        self.assertEqual((self.course.sequential, self.course.certificate, self.course.access),
                         (True, False, Course.LINK))
        self.assertEqual(self.course.options, {'attempts': 3, 'enroll_open': False})
        self.assertContains(self.save('general', title=' '), 'Назовите курс')

    def test_study(self):
        self.save('study', sequential='1')
        self.course.refresh_from_db()
        self.assertEqual((self.course.sequential, self.course.reviews_on), (True, False))
        self.assertFalse(self.course.options['comments'])

    def test_attempts_course_values(self):
        self.save('attempts', attempts='3', pause='5', pass_percent='', shuffle='1', show_answers='0', late='')
        self.course.refresh_from_db()
        self.assertEqual(self.course.options, {'attempts': 3, 'pause': 5, 'shuffle': True, 'show_answers': False})

    def test_attempts_of_modules_and_lessons(self):
        self.lesson.rules = {'pause': 1}
        self.lesson.save()
        data = {'action': 'overrides', 'section': 'attempts', 'm%d_attempts' % self.module.id: '7',
                'l%d_attempts' % self.lesson.id: '2', 'l%d_late' % self.lesson.id: '1'}
        self.assertEqual(self.login(self.teacher).post(self.url(), data).status_code, 302)
        self.module.refresh_from_db()
        self.lesson.refresh_from_db()
        self.assertEqual(self.module.rules, {'attempts': 7})
        self.assertEqual(self.lesson.rules, {'attempts': 2, 'late': True})

    def test_reset_overrides_keeps_everything_else(self):
        self.options(attempts=4)
        CourseModule.objects.filter(id=self.module.id).update(rules={'attempts': 7})
        self.lesson.rules = {'late': True}
        self.lesson.save()
        self.test.data = {'attempts': 1, 'pass_percent': 60, 'note': 'x'}
        self.test.save()
        task = add_block(self.lesson, CourseBlock.ASSIGNMENT, data={'pass_percent': 50, 'allow_file': False})
        self.login(self.teacher).post(self.url(), {'action': 'reset', 'section': 'attempts'})
        for row in (self.module, self.lesson, self.test, task, self.course):
            row.refresh_from_db()
        self.assertEqual((self.module.rules, self.lesson.rules), ({}, {}))
        self.assertEqual(self.test.data, {'pass_percent': 60, 'note': 'x'})   # the course sets no pass mark
        self.assertEqual(task.data, {'pass_percent': 50, 'allow_file': False})
        self.assertEqual(self.course.options, {'attempts': 4})
        self.options(pass_percent=50)
        self.login(self.teacher).post(self.url(), {'action': 'reset', 'section': 'attempts'})
        self.test.refresh_from_db()
        self.assertEqual(self.test.data, {'note': 'x'})

    def test_certificate_and_grading_keep_each_other(self):
        self.save('grading', kind='school', show='five', method='marks', periods='4', t5='90', t4='75', t3='55')
        self.save('certificate', certificate='1', pass_percent='70', need_lessons='80', cert='percent',
                  min_mark='4', by_period='no')
        self.course.refresh_from_db()
        cfg = gradebook.config(self.course)
        self.assertEqual((self.course.pass_percent, cfg['need_lessons'], cfg['cert'], cfg['min_mark']),
                         (70, 80, 'percent', 4))
        self.assertEqual((cfg['by_period'], cfg['thresholds']['5'], cfg['periods']), (False, 90, 4))
        self.save('grading', kind='school', show='five', method='marks', periods='4', t5='88', t4='70', t3='50')
        self.course.refresh_from_db()
        cfg = gradebook.config(self.course)
        self.assertEqual((cfg['need_lessons'], cfg['cert'], cfg['thresholds']['5']), (80, 'percent', 88))
        self.assertTrue(self.course.certificate)

    def test_certificate_choice_left_to_the_kind_of_course(self):
        self.save('certificate', cert='', min_mark='', by_period='', need_lessons='100')
        self.course.refresh_from_db()
        for key in ('cert', 'min_mark', 'by_period'):
            self.assertNotIn(key, self.course.grading)

    def team(self, action, user=None, **data):
        data.update(action=action, section='team')
        return self.login(user or self.teacher).post(self.url(), data)

    def test_an_added_coauthor_edits_the_course(self):
        edit = self.url('course_edit')
        self.assertEqual(self.login(self.other_teacher).get(edit).status_code, 404)
        self.assertEqual(self.team('coauthor_add', login='teach2').status_code, 302)
        client = self.login(self.other_teacher)
        self.assertEqual(client.get(edit).status_code, 200)
        self.assertContains(client.get(reverse('course_my')), self.course.title)
        client.post(self.url('course_edit_do'), {'action': 'lesson_add', 'title': 'Урок соавтора'})
        self.assertTrue(self.course.lessons.filter(title='Урок соавтора').exists())
        self.assertEqual(self.save('study', user=self.other_teacher, sequential='1').status_code, 302)
        self.assertContains(self.login(self.teacher).get(self.url() + '?s=team'), 'teach2')

    def test_only_the_author_manages_coauthors(self):
        self.course.coauthors.add(self.other_teacher.profile)
        self.assertEqual(self.team('coauthor_add', user=self.other_teacher, login='stud').status_code, 404)
        gone = self.team('coauthor_remove', user=self.other_teacher, profile=self.other_teacher.profile.id)
        self.assertEqual(gone.status_code, 404)
        self.assertContains(self.team('coauthor_add', login='teach'), 'Это автор курса')
        self.team('coauthor_remove', profile=self.other_teacher.profile.id)
        self.assertEqual(self.course.coauthors.count(), 0)

    def test_an_empty_module_keeps_its_rules(self):
        empty = CourseModule.objects.create(course=self.course, title='Пустой', order=5, rules={'attempts': 9})
        self.login(self.teacher).post(self.url(), {'action': 'overrides', 'section': 'attempts',
                                                   'l%d_attempts' % self.lesson.id: '2'})
        empty.refresh_from_db()
        self.assertEqual(empty.rules, {'attempts': 9})


class EnrollmentTests(SettingsBase):
    def enroll_post(self):
        return self.login(self.student).post(self.url('course_enroll'))

    def joined(self):
        return CourseEnrollment.objects.filter(course=self.course, profile=self.student.profile).exists()

    def test_closed_enrollment(self):
        self.save('access', access='public')   # the box is not ticked
        self.assertContains(self.enroll_post(), 'Запись на курс закрыта')
        self.assertFalse(self.joined())
        page = self.login(self.student).get(self.url('course_detail'))
        self.assertContains(page, 'Запись на курс закрыта')
        Course.objects.filter(id=self.course.id).update(invite_code='abcde23456')
        join = reverse('course_join', args=['abcde23456'])
        self.assertContains(self.login(self.student).post(join), 'Запись на курс закрыта')
        self.assertFalse(self.joined())

    def test_enrollment_dates(self):
        today = timezone.localdate()
        self.save('access', access='public', enroll_open='1', enroll_from=str(today + timedelta(days=1)))
        self.assertContains(self.enroll_post(), 'Запись на курс закрыта')
        self.save('access', access='public', enroll_open='1', enroll_until=str(today - timedelta(days=1)))
        self.assertContains(self.enroll_post(), 'Запись на курс закрыта')
        self.save('access', access='public', enroll_open='1', enroll_from=str(today), enroll_until=str(today))
        self.assertEqual(self.enroll_post().status_code, 302)
        self.assertTrue(self.joined())

    def test_those_who_joined_stay(self):
        self.enroll(self.course)
        self.options(enroll_open=False)
        self.assertEqual(self.lesson_page().status_code, 200)
        self.assertEqual(self.send().status_code, 302)

    def test_comments_can_be_switched_off(self):
        self.enroll(self.course)
        self.options(comments=False)
        self.assertNotContains(self.lesson_page(), 'id="comments"')
        url = reverse('course_comment', args=[self.course.key, self.lesson.id])
        self.assertEqual(self.login(self.student).post(url, {'text': 'привет'}).status_code, 404)


class StepEditorTests(SettingsBase):
    def block_save(self, **data):
        data.update(action='block_save', block=self.test.id)
        response = self.login(self.teacher).post(self.url('course_edit_do'), data)
        self.assertEqual(response.status_code, 302)
        self.test.refresh_from_db()
        return self.test.data

    def test_empty_fields_follow_the_lesson(self):
        self.test.data = {'attempts': 3, 'pass_percent': 60}
        self.test.save()
        self.assertEqual(self.block_save(attempts='', pause='', pass_percent='', shuffle='', show_answers=''), {})
        self.assertEqual(self.block_save(attempts='0', shuffle='1', show_answers='0'),
                         {'attempts': 0, 'shuffle': True, 'show_answers': False})

    def test_copy_keeps_the_rules(self):
        self.options(attempts=2, enroll_open=False, enroll_until='2026-01-01')
        CourseModule.objects.filter(id=self.module.id).update(rules={'pause': 3})
        self.login(self.teacher).post(self.url('course_copy'))
        copy = Course.objects.exclude(id=self.course.id).get()
        self.assertEqual((copy.options, copy.modules.get().rules), ({'attempts': 2}, {'pause': 3}))


class LimitRemovalTests(SettingsBase):
    def test_the_migration_lifts_stored_limits_only(self):
        self.test.data = {'attempts': 3, 'pass_percent': 60, 'shuffle': True, 'show_answers': True}
        self.test.save()
        task = add_block(self.lesson, CourseBlock.ASSIGNMENT, data={'pass_percent': 50})
        self.enroll(self.course)
        self.send()
        migration = import_module('judge.migrations.0212_course_rules')
        migration.lift_limits(apps, None)
        self.test.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(self.test.data, {'pass_percent': 60, 'shuffle': True})
        self.assertEqual(task.data, {'pass_percent': 50})
        self.assertEqual(CourseAttempt.objects.count(), 1)
