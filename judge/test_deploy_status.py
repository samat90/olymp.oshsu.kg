import json
import os
import tempfile

from django.test import TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_user


class DeployStatusTest(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.ci_file = os.path.join(self.dir, 'ci.json')
        self.history = os.path.join(self.dir, 'history.jsonl')
        staff = create_user(username='deploy_staff', is_staff=True)
        staff.set_password('deploy-pass-123')
        staff.save()
        self.url = reverse('admin_deploy_status')

    def tearDown(self):
        for name in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, name))
        os.rmdir(self.dir)

    def get(self, **params):
        self.client.login(username='deploy_staff', password='deploy-pass-123')
        with override_settings(DMOJ_DEPLOY_CI_FILE=self.ci_file, DMOJ_DEPLOY_HISTORY_FILE=self.history):
            return self.client.get(self.url, params)

    def test_shows_the_last_ci_check(self):
        with open(self.ci_file, 'w', encoding='utf-8') as f:
            json.dump({'time': '2026-12-03 10:00:00', 'commit': 'abc123456', 'ci': 'unreachable', 'gate': 'wait',
                       'token': False, 'rate_remaining': 0}, f)
        page = self.get()
        self.assertContains(page, 'GitHub API cannot be asked')
        self.assertContains(page, 'no token')
        data = self.get(format='json').json()
        self.assertEqual(data['ci']['ci'], 'unreachable')
        self.assertEqual(data['deploys'], [])

    def test_without_ci_file(self):
        page = self.get()
        self.assertNotContains(page, 'Last CI check')
        self.assertIsNone(self.get(format='json').json()['ci'])

    def test_guests_are_sent_to_login(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
