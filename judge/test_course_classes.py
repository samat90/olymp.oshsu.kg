from django.test import override_settings
from django.urls import reverse

from judge.models import Course, CourseBlock, CourseEnrollment, CourseMark, CourseWork, GroupMember, StudyGroup
from judge.models.tests.util import create_user
from judge.test_courses import CourseBase, add_block, add_lesson, make_course


@override_settings(LANGUAGE_CODE='ru')
class CourseClassesBase(CourseBase):
    """The author teach, the co-author teach2 and the course teacher lead own classes of one course."""

    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, kind=Course.SCHOOL, title='Информатика 8')
        self.lesson = add_lesson(self.course, 'Двоичная система', period=1)
        self.task = add_block(self.lesson, CourseBlock.ASSIGNMENT, points=10, work='home', text='Переведите 13.')
        self.lead = create_user(username='lead')
        self.course.coauthors.add(self.other_teacher.profile)
        self.course.teachers.add(self.lead.profile)
        self.pupils = {name: create_user(username=name) for name in ('qanna', 'qboris', 'qcyril', 'qstray')}
        self.class_a = self.new_class(self.teacher, '8 А', 'AAA234', 'qanna')
        self.class_b = self.new_class(self.other_teacher, '8 Б', 'BBB234', 'qboris')
        self.class_c = self.new_class(self.lead, '8 альфа', 'CCC234', 'qcyril')
        self.enrollments = {name: self.enroll(self.course, user) for name, user in self.pupils.items()}

    def new_class(self, teacher, title, code, *pupils):
        group = StudyGroup.objects.create(teacher=teacher.profile, title=title, code=code, course=self.course)
        for name in pupils:
            GroupMember.objects.create(group=group, profile=self.pupils[name].profile)
        return group

    def url(self, name, *args):
        return reverse(name, args=[self.course.key, *args])

    def journal(self, user, query=''):
        return self.login(user).get(self.url('course_journal') + query)


class RoleTests(CourseClassesBase):
    def test_a_course_teacher_sees_the_course_but_does_not_edit_it(self):
        client = self.login(self.lead)
        self.assertEqual(client.get(self.url('course_detail')).status_code, 200)
        self.assertEqual(client.get(self.url('course_lesson', self.lesson.id)).status_code, 200)
        self.assertEqual(client.get(self.url('course_edit')).status_code, 404)
        self.assertEqual(client.get(self.url('course_system')).status_code, 404)
        self.assertEqual(client.get(self.url('course_students')).status_code, 404)
        self.assertContains(client.get(self.url('course_detail')), self.url('course_journal'))

    def test_a_course_teacher_finds_the_course_among_own_courses(self):
        page = self.login(self.lead).get(reverse('course_my'))
        self.assertContains(page, 'Информатика 8')
        self.assertNotContains(page, self.url('course_edit'))

    def test_strangers_get_no_journal(self):
        for user in (self.student, self.pupils['qanna']):
            self.assertEqual(self.journal(user).status_code, 404)

    def test_a_draft_course_stays_closed_to_its_teacher(self):
        Course.objects.filter(id=self.course.id).update(status=Course.DRAFT)
        self.assertEqual(self.login(self.lead).get(self.url('course_lesson', self.lesson.id)).status_code, 404)


class JournalTests(CourseClassesBase):
    def test_the_author_sees_every_class_and_learners_without_a_class(self):
        page = self.journal(self.teacher)
        for name in ('qanna', 'qboris', 'qcyril', 'qstray'):
            self.assertContains(page, name)
        for title in ('8 А', '8 Б', '8 альфа', 'Без класса'):
            self.assertContains(page, title)
        alone = self.journal(self.teacher, '?cls=none')
        self.assertContains(alone, 'qstray')
        self.assertNotContains(alone, 'qanna')
        self.assertContains(alone, reverse('course_journal_remove', args=[self.course.key]))

    def test_the_author_opens_one_class(self):
        page = self.journal(self.teacher, '?cls=%d' % self.class_b.id)
        self.assertContains(page, 'qboris')
        self.assertNotContains(page, 'qstray')

    def test_a_coauthor_and_a_teacher_see_only_their_own_classes(self):
        for user, own, others in ((self.other_teacher, 'qboris', ('qanna', 'qcyril', 'qstray')),
                                  (self.lead, 'qcyril', ('qanna', 'qboris', 'qstray'))):
            page = self.journal(user)
            self.assertContains(page, own)
            for name in others:
                self.assertNotContains(page, name)
            self.assertNotContains(page, 'Без класса')
            self.assertNotContains(self.journal(user, '?cls=%d' % self.class_a.id), 'qanna')
            self.assertNotContains(self.journal(user, '?cls=none'), 'qstray')

    def test_without_classes_a_teacher_gets_an_empty_journal(self):
        StudyGroup.objects.filter(id=self.class_c.id).update(is_archived=True)
        page = self.journal(self.lead)
        self.assertContains(page, 'Классов нет.')
        self.assertNotContains(page, 'qcyril')

    def test_the_excel_file_holds_only_the_classes_one_may_see(self):
        from io import BytesIO

        from openpyxl import load_workbook

        def names(user):
            response = self.login(user).get(self.url('course_journal_xlsx'))
            self.assertEqual(response.status_code, 200)
            sheet = load_workbook(BytesIO(response.content)).active
            return {cell for row in sheet.iter_rows(values_only=True) for cell in row if isinstance(cell, str)}

        self.assertTrue({'qanna', 'qboris', 'qcyril', 'qstray'} <= names(self.teacher))
        mine = names(self.lead)
        self.assertIn('qcyril', mine)
        self.assertFalse({'qanna', 'qboris', 'qstray'} & mine)
        self.assertIn('8 альфа', mine)

    def test_one_marks_only_learners_of_own_classes(self):
        mark = self.url('course_journal_mark')
        data = {'l': self.lesson.id, 'work': 'class', 'mark': '5'}
        own = self.login(self.lead).post(mark, dict(data, e=self.enrollments['qcyril'].id))
        self.assertEqual(own.status_code, 302)
        self.assertTrue(CourseMark.objects.filter(enrollment=self.enrollments['qcyril']).exists())
        other = self.login(self.lead).post(mark, dict(data, e=self.enrollments['qanna'].id))
        self.assertEqual(other.status_code, 404)
        self.assertFalse(CourseMark.objects.filter(enrollment=self.enrollments['qanna']).exists())
        self.assertEqual(self.login(self.teacher).post(mark, dict(data, e=self.enrollments['qstray'].id)).status_code,
                         302)

    def test_a_learner_in_two_classes_keeps_one_set_of_marks(self):
        GroupMember.objects.create(group=self.class_c, profile=self.pupils['qanna'].profile)
        self.assertContains(self.journal(self.lead), 'qanna')
        self.assertContains(self.journal(self.teacher), '8 А, 8 альфа')


class RemoveTests(CourseClassesBase):
    def remove(self, user, name):
        return self.login(user).post(self.url('course_journal_remove'), {'e': self.enrollments[name].id})

    def test_the_author_takes_a_stray_learner_off_the_course(self):
        Course.objects.filter(id=self.course.id).update(enrollments_count=4)
        self.assertEqual(self.remove(self.teacher, 'qstray').status_code, 302)
        self.assertFalse(CourseEnrollment.objects.filter(id=self.enrollments['qstray'].id).exists())
        self.course.refresh_from_db()
        self.assertEqual(self.course.enrollments_count, 3)

    def test_learners_of_a_class_stay(self):
        self.remove(self.teacher, 'qanna')
        self.assertTrue(CourseEnrollment.objects.filter(id=self.enrollments['qanna'].id).exists())

    def test_only_the_author_removes(self):
        for user in (self.other_teacher, self.lead):
            self.assertEqual(self.remove(user, 'qstray').status_code, 404)
        self.assertTrue(CourseEnrollment.objects.filter(id=self.enrollments['qstray'].id).exists())


class GradingTests(CourseClassesBase):
    def setUp(self):
        super().setUp()
        self.works = {name: CourseWork.objects.create(enrollment=self.enrollments[name], block=self.task, text=name)
                      for name in ('qanna', 'qcyril')}

    def test_the_review_shows_only_works_of_own_classes(self):
        page = self.login(self.lead).get(self.url('course_grading'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, self.url('course_grade', self.works['qcyril'].id))
        self.assertNotContains(page, self.url('course_grade', self.works['qanna'].id))
        everything = self.login(self.teacher).get(self.url('course_grading'))
        self.assertContains(everything, self.url('course_grade', self.works['qanna'].id))

    def test_one_grades_only_works_of_own_classes(self):
        client = self.login(self.lead)
        self.assertEqual(client.post(self.url('course_grade', self.works['qcyril'].id), {'grade': '8'}).status_code,
                         302)
        self.assertEqual(client.post(self.url('course_grade', self.works['qanna'].id), {'grade': '8'}).status_code, 404)
        self.works['qanna'].refresh_from_db()
        self.assertEqual(self.works['qanna'].status, CourseWork.PENDING)
        self.assertEqual(self.login(self.lead).post(self.url('course_ai_check', self.works['qanna'].id)).status_code,
                         404)

    def test_strangers_get_no_review(self):
        self.assertEqual(self.login(self.student).get(self.url('course_grading')).status_code, 404)


class TeamTests(CourseClassesBase):
    def team(self, action, user=None, **data):
        data.update(action=action, section='team')
        return self.login(user or self.teacher).post(self.url('course_system'), data)

    def test_the_author_adds_and_removes_a_teacher(self):
        newcomer = create_user(username='newlead')
        self.assertEqual(self.team('teacher_add', login='newlead').status_code, 302)
        self.assertTrue(self.course.teachers.filter(id=newcomer.profile.id).exists())
        self.assertContains(self.login(self.teacher).get(self.url('course_system') + '?s=team'), 'newlead')
        self.team('teacher_remove', profile=newcomer.profile.id)
        self.assertFalse(self.course.teachers.filter(id=newcomer.profile.id).exists())

    def test_a_coauthor_is_not_added_as_a_teacher(self):
        self.assertContains(self.team('teacher_add', login='teach2'), 'Это соавтор курса.')
        self.assertFalse(self.course.teachers.filter(id=self.other_teacher.profile.id).exists())

    def test_a_teacher_made_coauthor_leaves_the_teachers(self):
        self.team('coauthor_add', login='lead')
        self.assertTrue(self.course.coauthors.filter(id=self.lead.profile.id).exists())
        self.assertFalse(self.course.teachers.filter(id=self.lead.profile.id).exists())

    def test_only_the_author_manages_teachers(self):
        for user in (self.other_teacher, self.lead):
            self.assertEqual(self.team('teacher_add', user=user, login='stud').status_code, 404)
            self.assertEqual(self.team('teacher_remove', user=user, profile=self.lead.profile.id).status_code, 404)
        self.assertTrue(self.course.teachers.filter(id=self.lead.profile.id).exists())


@override_settings(LANGUAGE_CODE='ru')
class ClassCourseTests(CourseClassesBase):
    def test_a_course_teacher_creates_a_class_of_the_course(self):
        client = self.login(self.lead)
        self.assertContains(client.get(reverse('class_list_study')), reverse('class_new_study'))
        form = client.get(reverse('class_new_study') + '?course=' + self.course.key)
        self.assertContains(form, 'Информатика 8')
        client.post(reverse('class_new_study'), {'title': '8 бета', 'course': self.course.id})
        group = StudyGroup.objects.get(teacher=self.lead.profile, title='8 бета')
        self.assertEqual(group.course, self.course)
        self.assertRegex(group.code, r'^[0-9]{6}$')

    def test_a_class_links_only_to_courses_its_teacher_leads(self):
        foreign = make_course(self.admin, title='Чужой курс')
        self.login(self.lead).post(reverse('class_new_study'), {'title': '8 гамма', 'course': foreign.id})
        self.assertIsNone(StudyGroup.objects.get(title='8 гамма').course)

    def test_joining_by_the_class_code_enrols_on_the_course(self):
        Course.objects.filter(id=self.course.id).update(options={'enroll_pin': '1234', 'enroll_open': False},
                                                        enrollments_count=4)
        newcomer = create_user(username='newbie')
        response = self.login(newcomer).post(reverse('class_join_study'), {'code': 'CCC234'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(CourseEnrollment.objects.filter(course=self.course, profile=newcomer.profile).exists())
        self.course.refresh_from_db()
        self.assertEqual(self.course.enrollments_count, 5)
        self.assertContains(self.journal(self.lead), 'newbie')

    def test_a_class_without_a_course_enrols_nowhere(self):
        group = StudyGroup.objects.create(teacher=self.teacher.profile, title='Кружок', code='FRE234')
        newcomer = create_user(username='newbie')
        self.login(newcomer).post(reverse('class_join_study'), {'code': group.code})
        self.assertFalse(CourseEnrollment.objects.filter(profile=newcomer.profile).exists())

    def test_linking_a_class_enrols_its_members(self):
        group = StudyGroup.objects.create(teacher=self.lead.profile, title='9 В', code='DDD234')
        newcomer = create_user(username='newbie')
        GroupMember.objects.create(group=group, profile=newcomer.profile)
        page = self.login(self.lead).get(reverse('class_detail_study', args=[group.id]))
        self.assertContains(page, 'Информатика 8')
        manage = reverse('class_manage', args=[group.id])
        self.login(self.lead).post(manage, {'action': 'course', 'course': self.course.id})
        group.refresh_from_db()
        self.assertEqual(group.course, self.course)
        self.assertTrue(CourseEnrollment.objects.filter(course=self.course, profile=newcomer.profile).exists())
        self.login(self.lead).post(manage, {'action': 'course', 'course': ''})
        group.refresh_from_db()
        self.assertIsNone(group.course)

    def test_a_member_sees_the_course_of_the_class(self):
        page = self.login(self.pupils['qcyril']).get(reverse('class_detail_study', args=[self.class_c.id]))
        self.assertContains(page, reverse('course_detail', args=[self.course.key]))

    def test_the_course_page_offers_the_class_code(self):
        page = self.login(self.student).get(self.url('course_detail'))
        self.assertContains(page, 'Вступить по коду класса')

    def test_a_removed_teacher_no_longer_leads(self):
        self.course.teachers.remove(self.lead.profile)
        self.assertEqual(self.journal(self.lead).status_code, 404)
        group = StudyGroup.objects.get(id=self.class_c.id)
        self.assertFalse(group.can_manage(self.lead))
