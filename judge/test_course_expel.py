"""Taking a learner off a course, requests to join and the other enrolment settings."""
from django.test import override_settings
from django.urls import reverse

from judge.models import Course, CourseEnrollment, CourseJoinRequest, CourseWork, GroupMember, Notification
from judge.models.tests.util import create_user
from judge.test_course_classes import CourseClassesBase
from judge.test_courses import CourseBase, add_lesson, make_course
from judge.utils import course_classes
from judge.utils.notifications import describe


class ExpelTests(CourseClassesBase):
    def expel(self, user, name, **extra):
        data = {'e': self.enrollments[name].id}
        data.update(extra)
        return self.login(user).post(self.url('course_expel'), data)

    def test_the_author_expels_a_learner(self):
        enrollment = self.enrollments['qanna']
        CourseWork.objects.create(enrollment=enrollment, block=self.task, text='1101', status=CourseWork.GRADED,
                                  grade=10)
        Course.objects.filter(id=self.course.id).update(enrollments_count=4)
        page = self.login(self.teacher).get(self.url('course_students'))
        self.assertContains(page, 'Отчислить')
        response = self.expel(self.teacher, 'qanna', back=self.url('course_students') + '?q=qanna')
        self.assertRedirects(response, self.url('course_students') + '?q=qanna', fetch_redirect_response=False)
        self.assertFalse(CourseEnrollment.objects.filter(id=enrollment.id).exists())
        self.assertFalse(CourseWork.objects.filter(block=self.task).exists())
        self.assertEqual(Course.objects.get(id=self.course.id).enrollments_count, 3)
        self.assertTrue(GroupMember.objects.get(group=self.class_a, profile=self.pupils['qanna'].profile).is_removed)
        course_classes.enrol_members(self.class_a)   # the class does not bring the learner back
        self.assertFalse(CourseEnrollment.objects.filter(course=self.course, profile=self.pupils['qanna'].profile)
                         .exists())

    def test_a_coauthor_expels_only_from_own_classes(self):
        self.assertEqual(self.expel(self.other_teacher, 'qanna').status_code, 404)
        self.expel(self.other_teacher, 'qboris')
        self.assertFalse(CourseEnrollment.objects.filter(id=self.enrollments['qboris'].id).exists())

    def test_others_cannot_expel(self):
        for user in (self.lead, self.student, self.pupils['qboris']):
            self.assertEqual(self.expel(user, 'qanna').status_code, 404)
        self.assertTrue(CourseEnrollment.objects.filter(id=self.enrollments['qanna'].id).exists())

    def test_a_learner_with_a_certificate_stays(self):
        CourseEnrollment.objects.filter(id=self.enrollments['qanna'].id).update(certificate_code='26-000001')
        response = self.expel(self.teacher, 'qanna')
        self.assertContains(response, 'У слушателя есть сертификат курса.')
        self.assertTrue(CourseEnrollment.objects.filter(id=self.enrollments['qanna'].id).exists())
        page = self.login(self.teacher).get(self.url('course_students') + '?q=qanna')
        self.assertNotContains(page, 'Отчислить')

    def test_only_by_post(self):
        self.assertEqual(self.login(self.teacher).get(self.url('course_expel')).status_code, 405)


@override_settings(LANGUAGE_CODE='ru')
class EnrolmentSettingsTests(CourseBase):
    def setUp(self):
        super().setUp()
        self.course = make_course(self.teacher, title='ООП на Python')
        add_lesson(self.course, 'Классы')
        self.course.coauthors.add(self.other_teacher.profile)

    def url(self, name):
        return reverse(name, args=[self.course.key])

    def save_access(self, **data):
        data.update(section='access', action='save')
        return self.login(self.teacher).post(self.url('course_system'), data)

    def save_study(self, **data):
        data.update(section='study', action='save')
        return self.login(self.teacher).post(self.url('course_system'), data)

    def reload(self):
        self.course.refresh_from_db()
        return self.course

    def test_access_settings_are_saved(self):
        self.save_access(access='public', enroll_mode='request', seats='30', paid='on', price='1500  сом')
        options = self.reload().options
        self.assertEqual((options['by_request'], options['seats'], options['paid'], options['price']),
                         (True, 30, True, '1500 сом'))
        self.save_access(access='public', enroll_mode='closed')
        options = self.reload().options
        self.assertEqual(options, {'enroll_open': False})
        page = self.login(self.teacher).get(self.url('course_system') + '?s=access')
        self.assertContains(page, 'По заявке')
        self.assertContains(page, 'Мест на курсе')

    def test_study_settings_are_saved(self):
        self.save_study(sequential='on', comments='on', reviews_on='on', announcement=' Пара в 301 ')
        options = self.reload().options
        self.assertEqual((options['leave'], options['show_count'], options['announcement']),
                         (False, False, 'Пара в 301'))
        self.save_study(comments='on', leave='on', show_count='on')
        self.assertEqual(self.reload().options, {})

    def test_a_request_is_approved(self):
        self.save_access(access='public', enroll_mode='request')
        client = self.login(self.student)
        self.assertContains(client.get(self.url('course_detail')), 'Отправить заявку')
        client.post(self.url('course_enroll'), {'text': 'Оплатил наличными'})
        self.assertFalse(CourseEnrollment.objects.filter(course=self.course).exists())
        row = CourseJoinRequest.objects.get(course=self.course, profile=self.student.profile)
        self.assertEqual((row.status, row.text), (CourseJoinRequest.PENDING, 'Оплатил наличными'))
        self.assertContains(client.get(self.url('course_detail')), 'Заявка отправлена.')
        for user in (self.teacher, self.other_teacher):
            note = Notification.objects.get(recipient=user.profile, kind=Notification.COURSE)
            self.assertIn(self.student.username, describe(note)['text'])
        page = self.login(self.teacher).get(self.url('course_students'))
        self.assertContains(page, 'Оплатил наличными')
        self.login(self.teacher).post(self.url('course_request_decide'), {'r': row.id, 'decision': 'approve'})
        self.assertTrue(CourseEnrollment.objects.filter(course=self.course, profile=self.student.profile).exists())
        self.assertFalse(CourseJoinRequest.objects.exists())
        self.assertEqual(self.reload().enrollments_count, 1)
        note = Notification.objects.get(recipient=self.student.profile)
        self.assertEqual(describe(note)['text'], 'Вы записаны на курс «ООП на Python».')

    def test_a_request_is_rejected_and_sent_again(self):
        self.save_access(access='public', enroll_mode='open', paid='on')
        client = self.login(self.student)
        client.post(self.url('course_enroll'))
        row = CourseJoinRequest.objects.get()
        self.login(self.teacher).post(self.url('course_request_decide'), {'r': row.id, 'decision': 'reject'})
        self.assertEqual(CourseJoinRequest.objects.get().status, CourseJoinRequest.REJECTED)
        self.assertFalse(CourseEnrollment.objects.filter(course=self.course).exists())
        page = client.get(self.url('course_detail'))
        self.assertContains(page, 'Заявка отклонена.')
        self.assertContains(page, 'Платный')
        client.post(self.url('course_enroll'))
        self.assertEqual(CourseJoinRequest.objects.get().status, CourseJoinRequest.PENDING)
        client.post(self.url('course_request_withdraw'))
        self.assertFalse(CourseJoinRequest.objects.exists())

    def test_strangers_cannot_decide(self):
        self.save_access(access='public', enroll_mode='request')
        self.login(self.student).post(self.url('course_enroll'))
        row = CourseJoinRequest.objects.get()
        stranger = create_user(username='stranger')
        response = self.login(stranger).post(self.url('course_request_decide'), {'r': row.id, 'decision': 'approve'})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(CourseEnrollment.objects.filter(course=self.course).exists())

    def test_seats_limit_newcomers(self):
        self.save_access(access='public', enroll_mode='open', seats='1')
        self.enroll(self.course, self.other_teacher)
        Course.objects.filter(id=self.course.id).update(enrollments_count=1)
        client = self.login(self.student)
        self.assertContains(client.get(self.url('course_detail')), 'Мест на курсе нет.')
        self.assertContains(client.post(self.url('course_enroll')), 'Мест на курсе нет.')
        self.assertFalse(CourseEnrollment.objects.filter(profile=self.student.profile).exists())

    def test_leaving_can_be_closed(self):
        self.enroll(self.course)
        self.save_study(comments='on', show_count='on', announcement='Пара в 301')
        client = self.login(self.student)
        page = client.get(self.url('course_detail'))
        self.assertNotContains(page, 'Отписаться')
        self.assertContains(page, 'Пара в 301')
        self.assertContains(client.post(self.url('course_leave')), 'Отписка с курса закрыта.')
        self.assertTrue(CourseEnrollment.objects.filter(profile=self.student.profile).exists())

    def test_an_expelled_learner_comes_back_only_by_request(self):
        enrollment = self.enroll(self.course)
        Course.objects.filter(id=self.course.id).update(enrollments_count=1)
        self.login(self.teacher).post(self.url('course_expel'), {'e': enrollment.id})
        self.assertFalse(CourseEnrollment.objects.filter(id=enrollment.id).exists())
        note = Notification.objects.get(recipient=self.student.profile)
        self.assertEqual(describe(note)['title'], 'Вы отчислены с курса')
        client = self.login(self.student)
        page = client.get(self.url('course_detail'))
        self.assertContains(page, 'Вы отчислены с курса.')
        self.assertContains(page, 'Отправить заявку')
        client.post(self.url('course_enroll'), {'text': 'Простите'})
        self.assertFalse(CourseEnrollment.objects.filter(profile=self.student.profile).exists())
        row = CourseJoinRequest.objects.get()
        self.assertEqual((row.status, row.was_expelled), (CourseJoinRequest.PENDING, True))
        client.post(self.url('course_request_withdraw'))
        self.assertEqual(CourseJoinRequest.objects.get().status, CourseJoinRequest.EXPELLED)
        client.post(self.url('course_enroll'))
        row = CourseJoinRequest.objects.get()
        self.assertContains(self.login(self.teacher).get(self.url('course_students')), 'был отчислен')
        self.login(self.teacher).post(self.url('course_request_decide'),
                                      {'r': row.id, 'decision': 'reject', 'reply': 'Нет оплаты'})
        row.refresh_from_db()
        self.assertEqual((row.status, row.reply), (CourseJoinRequest.EXPELLED, 'Нет оплаты'))
        self.assertContains(client.get(self.url('course_detail')), 'Нет оплаты')
        client.post(self.url('course_enroll'))
        self.login(self.teacher).post(self.url('course_request_decide'), {'r': row.id, 'decision': 'approve'})
        self.assertTrue(CourseEnrollment.objects.filter(profile=self.student.profile).exists())
        self.assertFalse(CourseJoinRequest.objects.exists())

    def test_the_invitation_link_does_not_bring_an_expelled_learner_back(self):
        Course.objects.filter(id=self.course.id).update(invite_code='INV12345')
        enrollment = self.enroll(self.course)
        self.login(self.teacher).post(self.url('course_expel'), {'e': enrollment.id})
        response = self.login(self.student).post(reverse('course_join', args=['INV12345']))
        self.assertContains(response, 'Вернуться можно по заявке.')
        self.assertFalse(CourseEnrollment.objects.filter(profile=self.student.profile).exists())

    def test_all_requests_are_approved_at_once(self):
        self.save_access(access='public', enroll_mode='request')
        others = [create_user(username='learner%d' % n) for n in range(3)]
        for user in others:
            self.login(user).post(self.url('course_enroll'))
        note = Notification.objects.get(recipient=self.teacher.profile)
        self.assertIn('новых заявок 3', describe(note)['text'])
        self.assertContains(self.login(self.teacher).get(self.url('course_edit')), 'Заявки: 3')
        self.login(self.teacher).post(self.url('course_request_decide'), {'decision': 'approve_all'})
        self.assertEqual(CourseEnrollment.objects.filter(course=self.course).count(), 3)
        self.assertEqual(self.reload().enrollments_count, 3)
        self.assertFalse(CourseJoinRequest.objects.exists())

    def test_switching_to_open_enrolment_lets_a_waiting_learner_in(self):
        self.save_access(access='public', enroll_mode='request')
        client = self.login(self.student)
        client.post(self.url('course_enroll'))
        self.save_access(access='public', enroll_mode='open')
        self.assertContains(client.get(self.url('course_detail')), 'Заявка отправлена.')
        client.post(self.url('course_request_withdraw'))
        client.post(self.url('course_enroll'))
        self.assertTrue(CourseEnrollment.objects.filter(profile=self.student.profile).exists())
        self.assertFalse(CourseJoinRequest.objects.exists())
