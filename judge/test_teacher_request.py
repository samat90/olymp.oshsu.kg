"""Teacher status requests: the form, the administrator's decision, rights, news and the teacher mark."""
import re
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from judge.jinja2.reference import link_user
from judge.models import Profile, TeacherRequest
from judge.models.tests.util import create_user
from judge.utils import teacher_request as logic
from judge.views.classroom import can_teach as can_teach_classes
from judge.views.course import can_teach as can_teach_courses
from judge.views.teacher_problems import teacher_record_of

FORM = {'last_name': 'Асанова', 'first_name': 'Айгуль', 'middle_name': '', 'phone': '+996 555 000 111',
        'workplace': 'Школа № 5', 'position': 'Учитель информатики', 'comment': 'Веду кружок'}


@override_settings(LANGUAGE_CODE='ru', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class TeacherRequestTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='applicant', email='applicant@example.com')
        self.admin = create_user(username='boss', is_superuser=True, is_staff=True)
        self.teacher = create_user(username='oldteacher')
        Profile.objects.filter(user=self.teacher).update(is_teacher=True)

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

    def profile(self, user=None):
        return Profile.objects.get(user=user or self.user)

    def send(self, **changes):
        return self.client_of(self.user).post(reverse('teacher_request'), dict(FORM, **changes))

    def decide(self, row, **data):
        return self.client_of(self.admin).post(reverse('admin:judge_teacherrequest_change', args=[row.id]), data)

    # --- the applicant's side ---

    def test_profile_offers_the_request_to_non_teachers_only(self):
        page = self.client_of(self.user).get(reverse('user_page', args=['applicant']))
        self.assertContains(page, reverse('teacher_request'))
        page = self.client_of(self.teacher).get(reverse('user_page', args=['oldteacher']))
        self.assertNotContains(page, reverse('teacher_request'))
        # Somebody else's profile never shows it.
        page = self.client_of(self.user).get(reverse('user_page', args=['oldteacher']))
        self.assertNotContains(page, reverse('teacher_request'))

    def test_form_is_prefilled_from_the_account_and_questionnaire(self):
        Profile.objects.filter(user=self.user).update(phone='0700 123 456', institution='ОшГУ')
        self.user.last_name, self.user.first_name = 'Асанова', 'Айгуль'
        self.user.save()
        page = self.client_of(self.user).get(reverse('teacher_request'))
        for value in ('0700 123 456', 'ОшГУ', 'Асанова', 'Айгуль'):
            self.assertContains(page, 'value="%s"' % value)

    def test_sending_creates_one_pending_request(self):
        response = self.send()
        self.assertRedirects(response, reverse('user_page', args=['applicant']), fetch_redirect_response=False)
        row = TeacherRequest.objects.get()
        self.assertEqual((row.status, row.workplace, row.comment), ('pending', 'Школа № 5', 'Веду кружок'))
        # A second request while the first waits is refused, and the form is gone.
        self.send(workplace='Другое место')
        self.assertEqual(TeacherRequest.objects.count(), 1)
        self.assertRedirects(self.client_of(self.user).get(reverse('teacher_request')),
                             reverse('user_page', args=['applicant']), fetch_redirect_response=False)
        page = self.client_of(self.user).get(reverse('user_page', args=['applicant']))
        self.assertContains(page, 'на рассмотрении')

    def test_required_fields(self):
        response = self.send(workplace='  ', phone='')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'tr-missing', count=2)
        self.assertFalse(TeacherRequest.objects.exists())

    def test_teachers_and_guests_cannot_ask(self):
        self.client_of(self.teacher).post(reverse('teacher_request'), FORM)
        self.assertFalse(TeacherRequest.objects.exists())
        response = Client().post(reverse('teacher_request'), FORM)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])
        self.assertFalse(TeacherRequest.objects.exists())

    # --- the administrator's side ---

    def test_admin_list_and_page(self):
        self.send()
        row = TeacherRequest.objects.get()
        admin = self.client_of(self.admin)
        self.assertContains(admin.get(reverse('admin:judge_teacherrequest_changelist')), 'Асанова')
        page = admin.get(reverse('admin:judge_teacherrequest_change', args=[row.id]))
        self.assertContains(page, 'Школа № 5')
        self.assertContains(page, 'name="rights"', count=5)
        self.assertContains(page, 'name="rights" value="tests">')   # «Тесты» is not ticked by itself
        self.assertContains(page, 'name="rights" value="computers">')   # nor «Управление компьютерами»
        self.assertContains(page, 'value="reject"')
        # Not for ordinary users.
        self.assertNotEqual(self.client_of(self.user).get(
            reverse('admin:judge_teacherrequest_change', args=[row.id])).status_code, 200)

    def test_approve_with_chosen_rights(self):
        self.send()
        row = TeacherRequest.objects.get()
        self.decide(row, action='approve', rights=['courses', 'classes'])
        row.refresh_from_db()
        profile = self.profile()
        self.assertEqual(row.status, 'approved')
        self.assertEqual(row.decided_by.user, self.admin)
        self.assertTrue(profile.is_teacher)
        self.assertEqual(profile.teacher_rights, ['courses', 'classes'])
        self.assertTrue(can_teach_courses(profile.user))
        self.assertTrue(can_teach_classes(profile.user))
        self.assertEqual(self.client_of(self.user).get(reverse('my_problems')).status_code, 404)
        self.assertEqual(self.client_of(self.user).get(reverse('class_new_study')).status_code, 200)

    def test_admin_messages_follow_the_language(self):
        self.send()
        row = TeacherRequest.objects.get()
        admin = self.client_of(self.admin)
        admin.cookies['django_language'] = 'en'
        url = reverse('admin:judge_teacherrequest_change', args=[row.id])
        response = admin.post(url, {'action': 'approve'}, follow=True)
        self.assertContains(response, 'Select at least one permission.')
        response = admin.post(url, {'action': 'approve', 'rights': ['courses']}, follow=True)
        self.assertContains(response, 'is now a teacher.')
        self.assertNotContains(response, 'Заявка одобрена')

    def test_approve_with_every_right_keeps_none(self):
        self.send()
        self.decide(TeacherRequest.objects.get(), action='approve',
                    rights=['courses', 'problems', 'classes'])
        self.assertIsNone(self.profile().teacher_rights)
        self.assertFalse(self.profile().has_teacher_right('tests'))   # given only by hand
        self.assertEqual(self.client_of(self.user).get(reverse('my_problems')).status_code, 200)

    def test_approve_with_tests_keeps_a_list(self):
        self.send()
        self.decide(TeacherRequest.objects.get(), action='approve',
                    rights=['courses', 'problems', 'classes', 'tests'])
        profile = self.profile()
        self.assertEqual(profile.teacher_rights, ['courses', 'problems', 'classes', 'tests'])
        self.assertTrue(profile.has_teacher_right('tests'))

    def test_approve_needs_a_right(self):
        self.send()
        row = TeacherRequest.objects.get()
        self.decide(row, action='approve')
        row.refresh_from_db()
        self.assertEqual(row.status, 'pending')
        self.assertFalse(self.profile().is_teacher)

    def test_reject_then_ask_again(self):
        self.send()
        row = TeacherRequest.objects.get()
        self.decide(row, action='reject', reason='Укажите школу полностью')
        row.refresh_from_db()
        self.assertEqual((row.status, row.reason), ('rejected', 'Укажите школу полностью'))
        self.assertFalse(self.profile().is_teacher)
        page = self.client_of(self.user).get(reverse('user_page', args=['applicant']))
        self.assertContains(page, 'Укажите школу полностью')
        self.assertContains(page, 'Подать заявку снова')
        # The form starts from the last request.
        self.assertContains(self.client_of(self.user).get(reverse('teacher_request')), 'value="Школа № 5"')
        self.send(workplace='Школа № 5 им. Ленина')
        self.assertEqual(TeacherRequest.objects.filter(status='pending').count(), 1)

    def test_decided_request_cannot_be_decided_again(self):
        self.send()
        row = TeacherRequest.objects.get()
        self.decide(row, action='reject')
        response = self.decide(row, action='approve', rights=['courses'])
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.profile().is_teacher)
        with self.assertRaises(logic.RequestError):
            logic.approve(row, self.admin.profile, ['courses'])

    # --- news for the applicant ---

    def test_decision_is_mailed_and_shown_until_the_profile_is_opened(self):
        self.send()
        self.decide(TeacherRequest.objects.get(), action='approve', rights=['courses'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['applicant@example.com'])
        self.assertIn('одобрена', mail.outbox[0].subject)
        self.assertIn('/user/applicant', mail.outbox[0].body)
        client = self.client_of(self.user)
        self.assertContains(client.get(reverse('home')), 'teacher-news-approved')
        page = client.get(reverse('user_page', args=['applicant']))
        self.assertContains(page, 'вы преподаватель')
        self.assertNotContains(client.get(reverse('home')), 'teacher-news')

    def test_approval_note_disappears_after_two_weeks(self):
        self.send()
        row = TeacherRequest.objects.get()
        self.decide(row, action='approve', rights=['courses'])
        url = reverse('user_page', args=['applicant'])
        self.assertContains(self.client_of(self.user).get(url), 'up-tr-ok')
        TeacherRequest.objects.filter(id=row.id).update(decided=row.created - timedelta(days=20))
        self.assertNotContains(self.client_of(self.user).get(url), 'up-tr-ok')

    def test_rejection_mail_has_the_reason(self):
        self.send()
        self.decide(TeacherRequest.objects.get(), action='reject', reason='Нет данных о школе')
        self.assertIn('Нет данных о школе', mail.outbox[0].body)
        self.assertIn('teacher-news-rejected', self.client_of(self.user).get(reverse('home')).content.decode())

    def test_mail_failure_does_not_undo_the_decision(self):
        self.send()
        with override_settings(EMAIL_BACKEND='judge.test_teacher_request.BrokenBackend'), \
                self.assertLogs('judge.teacher_request', 'ERROR'):
            self.decide(TeacherRequest.objects.get(), action='approve', rights=['courses'])
        self.assertTrue(self.profile().is_teacher)

    # --- rights of teachers made before the rights existed, and the admin pages ---

    def test_existing_teachers_keep_every_right(self):
        old = self.profile(self.teacher)
        self.assertIsNone(old.teacher_rights)
        for key in ('courses', 'problems', 'classes'):
            self.assertTrue(old.has_teacher_right(key))
        self.assertFalse(old.has_teacher_right('tests'))
        self.assertFalse(self.profile().has_teacher_right('courses'))

    def test_rights_take_away_sections(self):
        Profile.objects.filter(user=self.teacher).update(teacher_rights=['courses'])
        teacher = self.profile(self.teacher).user
        self.assertTrue(can_teach_courses(teacher))
        self.assertFalse(can_teach_classes(teacher))
        self.assertIsNone(teacher_record_of(teacher, None))
        client = self.client_of(self.teacher)
        self.assertEqual(client.get(reverse('my_problems')).status_code, 404)
        self.assertNotContains(client.get(reverse('user_page', args=['oldteacher'])), reverse('my_problems'))

    def test_user_admin_page_edits_rights(self):
        admin = self.client_of(self.admin)
        page = admin.get(reverse('admin:auth_user_change', args=[self.teacher.id]))
        box = re.search(r'<input[^>]*value="classes"[^>]*>', page.content.decode()).group(0)
        self.assertIn('checked', box)
        page = admin.get(reverse('admin:judge_profile_change', args=[self.profile(self.teacher).id]))
        self.assertContains(page, 'name="rights"')


class BrokenBackend:
    def __init__(self, *args, **kwargs):
        pass

    def send_messages(self, messages):
        raise OSError('mail server is down')


class TeacherMarkTests(TestCase):
    def test_link_user_marks_teachers(self):
        teacher = create_user(username='markt')
        Profile.objects.filter(user=teacher).update(is_teacher=True)
        student = create_user(username='marks')
        self.assertIn('teacher-mark', link_user(Profile.objects.get(user=teacher)))
        self.assertNotIn('teacher-mark', link_user(Profile.objects.get(user=student)))

    def test_profile_shows_the_teacher_label(self):
        teacher = create_user(username='markt2')
        Profile.objects.filter(user=teacher).update(is_teacher=True)
        page = Client().get(reverse('user_page', args=['markt2']))
        self.assertContains(page, 'teacher-label')
