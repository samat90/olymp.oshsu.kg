import re

from django.urls import reverse

from judge.models import Course, CourseEnrollment
from judge.test_course_journal import SchoolBase
from judge.utils import course_rules
from judge.views.course import PIN_TRIES

PIN = '4321'


def page_text(response):
    # the ?v= number of styles and scripts is a file time and may hold the same four digits as the PIN
    return re.sub(r'\?v=\d+', '', response.content.decode())


class EnrollPinTests(SchoolBase):
    def set_pin(self, pin, **extra):
        post = {'action': 'save', 'section': 'access', 'access': self.course.access, 'enroll_open': '1',
                'enroll_pin': pin}
        post.update(extra)
        response = self.login(self.teacher).post(self.url('course_system'), post)
        self.course.refresh_from_db()
        return response

    def enroll(self, user, pin=None):
        data = {} if pin is None else {'pin': pin}
        return self.login(user).post(self.url('course_enroll'), data)

    def enrolled(self, user):
        return CourseEnrollment.objects.filter(course=self.course, profile=user.profile).exists()

    def test_the_teacher_sets_and_removes_the_pin(self):
        self.set_pin(' 43 21 ')
        self.assertEqual(course_rules.enroll_pin(self.course), PIN)
        page = self.login(self.teacher).get(self.url('course_system') + '?s=access')
        self.assertContains(page, 'name="enroll_pin"')
        self.set_pin('')
        self.assertEqual(course_rules.enroll_pin(self.course), '')
        self.assertNotIn('enroll_pin', self.course.options)

    def test_saving_other_access_settings_keeps_dates(self):
        self.set_pin(PIN, enroll_until='2030-01-01')
        self.assertEqual(self.course.options['enroll_until'], '2030-01-01')
        self.assertEqual(self.course.options['enroll_pin'], PIN)

    def test_without_a_pin_enrolment_is_as_before(self):
        self.assertEqual(self.enroll(self.student).status_code, 302)
        self.assertTrue(self.enrolled(self.student))
        self.assertNotContains(self.login(self.student2).get(self.url('course_detail')), 'name="pin"')

    def test_a_newcomer_needs_the_right_pin(self):
        self.set_pin(PIN)
        self.assertContains(self.login(self.student).get(self.url('course_detail')), 'name="pin"')
        self.assertEqual(self.enroll(self.student).status_code, 403)
        self.assertEqual(self.enroll(self.student, '1111').status_code, 403)
        self.assertFalse(self.enrolled(self.student))
        self.assertEqual(self.enroll(self.student, ' 4321 ').status_code, 302)
        self.assertTrue(self.enrolled(self.student))
        self.course.refresh_from_db()
        self.assertEqual(self.course.enrollments_count, 1)

    def test_those_already_enrolled_stay(self):
        self.enroll(self.student)
        self.set_pin(PIN)
        self.assertTrue(self.enrolled(self.student))
        page = self.login(self.student).get(self.url('course_detail'))
        self.assertNotContains(page, 'name="pin"')
        lesson = self.url('course_lesson', self.lesson.id)
        self.assertRedirects(self.login(self.student).get(self.url('course_learn')), lesson)
        self.assertEqual(self.login(self.student).get(lesson).status_code, 200)
        self.assertEqual(self.enroll(self.student).status_code, 302)   # pressing again changes nothing

    def test_the_pin_is_not_shown_to_students(self):
        self.set_pin(PIN)
        self.enroll(self.student, PIN)
        for user in (self.student, self.student2):
            self.assertNotIn(PIN, page_text(self.login(user).get(self.url('course_detail'))))
        self.assertNotIn(PIN, page_text(self.login(self.student).get(self.url('course_lesson', self.lesson.id))))
        self.assertNotEqual(self.login(self.student).get(self.url('course_system')).status_code, 200)

    def test_the_team_needs_no_pin(self):
        self.set_pin(PIN)
        self.assertNotContains(self.login(self.teacher).get(self.url('course_detail')), 'name="pin"')
        self.assertEqual(self.enroll(self.teacher).status_code, 302)
        self.assertTrue(self.enrolled(self.teacher))

    def test_guessing_is_limited(self):
        self.set_pin(PIN)
        for _unused in range(PIN_TRIES):
            self.assertEqual(self.enroll(self.student, '0000').status_code, 403)
        response = self.enroll(self.student, PIN)
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'Слишком много попыток', status_code=403)
        self.assertFalse(self.enrolled(self.student))
        self.assertEqual(self.enroll(self.student2, PIN).status_code, 302)   # others are not affected

    def test_the_invitation_link_also_asks_for_the_pin(self):
        Course.objects.filter(id=self.course.id).update(access=Course.INVITE)
        self.course.refresh_from_db()
        self.login(self.teacher).post(self.url('course_system'), {'action': 'invite_on'})
        self.set_pin(PIN)
        join = reverse('course_join', args=[self.course.invite_code])
        client = self.login(self.student)
        self.assertContains(client.get(join), 'name="pin"')
        self.assertEqual(client.post(join, {'group': '8А'}).status_code, 403)
        self.assertFalse(self.enrolled(self.student))
        self.assertEqual(client.post(join, {'group': '8А', 'pin': PIN}).status_code, 302)
        self.assertEqual(CourseEnrollment.objects.get(course=self.course).group, '8А')

    def test_a_copy_drops_the_pin(self):
        self.set_pin(PIN)
        self.login(self.teacher).post(self.url('course_copy'))
        copy = Course.objects.exclude(id=self.course.id).get()
        self.assertEqual(course_rules.enroll_pin(copy), '')

    def test_wrong_pin_page_in_kyrgyz_and_english(self):
        self.set_pin(PIN)
        for lang, text in (('ky', 'Пин-код туура эмес.'), ('en', 'Wrong PIN.')):
            client = self.login(self.student)
            client.cookies['django_language'] = lang
            response = client.post(self.url('course_enroll'), {'pin': '0'}, HTTP_ACCEPT_LANGUAGE=lang)
            self.assertContains(response, text, status_code=403)
