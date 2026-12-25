"""A pause between two submissions of one user (OLYMP_SUBMISSION_COOLDOWN) and the notices after saving."""
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import Permission
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from judge.models import Judge, Language, Submission
from judge.models.tests.util import create_problem, create_user
from judge.views.problem import submission_wait


def submit_page_wait(page):
    return int(re.search(r'data-submit-wait="(\d+)"', page).group(1))


def ui_messages(page):
    raw = re.search(r'messages: \[(.*?)\]\s*\n', page).group(1)
    return re.findall(r"\['((?:[^'\\]|\\.)*)', '(\w+)'\]", raw)


@override_settings(OLYMP_SUBMISSION_COOLDOWN=30, LANGUAGE_CODE='en')
@mock.patch('judge.models.Submission.judge')
class SubmissionCooldownTest(TestCase):
    def setUp(self):
        self.language, _ = Language.objects.get_or_create(
            key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python', 'ace': 'python', 'pygments': 'python3'})
        self.judge = Judge.objects.create(name='cooldown-judge', auth_key='x', online=True)
        self.judge.runtimes.add(self.language)
        self.problem = create_problem('cool1', is_public=True, allowed_languages=['PY3'])
        self.judge.problems.add(self.problem)
        self.user = create_user(username='cooluser')
        self.client = Client()
        self.client.force_login(self.user)
        self.url = reverse('problem_submit', args=['cool1'])

    def submit(self, source='print(1)', client=None):
        return (client or self.client).post(self.url, {'language': self.language.id, 'source': source})

    def test_second_submission_waits(self, judge):
        self.assertEqual(self.submit().status_code, 302)
        response = self.submit('print(2)')
        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        self.assertIn('Next submission in', page)
        self.assertEqual(Submission.objects.filter(user=self.user.profile).count(), 1)
        # The code is not lost.
        self.assertIn('print(2)', page)
        self.assertGreater(submit_page_wait(page), 25)
        self.assertEqual(judge.call_count, 1)

    def test_submit_page_counts_down(self, judge):
        self.assertEqual(submit_page_wait(self.client.get(self.url).content.decode()), 0)
        self.submit()
        self.assertGreater(submit_page_wait(self.client.get(self.url).content.decode()), 25)

    def test_any_problem_counts(self, judge):
        self.judge.problems.add(create_problem('cool2', is_public=True, allowed_languages=['PY3']))
        self.submit()
        response = self.client.post(reverse('problem_submit', args=['cool2']),
                                    {'language': self.language.id, 'source': 'print(3)'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Submission.objects.filter(user=self.user.profile).count(), 1)

    def test_allowed_again_after_pause(self, judge):
        self.submit()
        Submission.objects.filter(user=self.user.profile).update(date=timezone.now() - timedelta(seconds=31))
        self.assertEqual(self.submit('print(4)').status_code, 302)
        self.assertEqual(Submission.objects.filter(user=self.user.profile).count(), 2)

    def test_other_users_are_not_held(self, judge):
        self.submit()
        other = create_user(username='cooluser2')
        client = Client()
        client.force_login(other)
        self.assertEqual(self.submit(client=client).status_code, 302)

    def test_admins_are_not_held(self, judge):
        admin = create_user(username='cooladmin', is_superuser=True, is_staff=True)
        client = Client()
        client.force_login(admin)
        self.assertEqual(self.submit(client=client).status_code, 302)
        self.assertEqual(self.submit('print(5)', client=client).status_code, 302)

    def test_spam_permission_is_not_held(self, judge):
        self.user.user_permissions.add(Permission.objects.get(codename='spam_submission'))
        self.submit()
        self.assertEqual(self.submit('print(6)').status_code, 302)


@override_settings(OLYMP_SUBMISSION_COOLDOWN=30)
class SubmissionWaitTest(TestCase):
    def setUp(self):
        self.user = create_user(username='waituser')
        self.problem = create_problem('wait1')
        self.language, _ = Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3'})

    def add(self, seconds_ago):
        submission = Submission.objects.create(user=self.user.profile, problem=self.problem, language=self.language)
        Submission.objects.filter(id=submission.id).update(date=timezone.now() - timedelta(seconds=seconds_ago))

    def test_values(self):
        self.assertEqual(submission_wait(self.user, self.user.profile), 0)
        self.add(10)
        self.assertEqual(submission_wait(self.user, self.user.profile), 20)
        Submission.objects.all().delete()
        self.add(29.5)
        self.assertEqual(submission_wait(self.user, self.user.profile), 1)
        Submission.objects.all().delete()
        self.add(45)
        self.assertEqual(submission_wait(self.user, self.user.profile), 0)

    @override_settings(OLYMP_SUBMISSION_COOLDOWN=0)
    def test_switched_off(self):
        self.add(1)
        self.assertEqual(submission_wait(self.user, self.user.profile), 0)


@override_settings(LANGUAGE_CODE='ru')
class SavedNoticeTest(TestCase):
    def test_notice_after_saving_is_shown_once(self):
        user = create_user(username='noticeuser')
        client = Client()
        client.force_login(user)
        response = client.post(reverse('user_avatar_delete'))
        self.assertEqual(response.status_code, 302)
        page = client.get(reverse('user_edit_profile')).content.decode()
        self.assertEqual(ui_messages(page), [('Фото удалено', 'success')])
        self.assertIn("saved: 'Изменения сохранены'", page)
        self.assertIn('ui.js', page)
        # Shown once: the next page has no notice.
        self.assertEqual(ui_messages(client.get(reverse('user_edit_profile')).content.decode()), [])
