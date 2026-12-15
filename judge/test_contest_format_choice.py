from django.test import TestCase
from django.urls import reverse

from judge.contest_format import formats
from judge.models.tests.util import create_user


class ContestFormatChoiceTest(TestCase):
    """Every contest format can be picked in the admin; IOI (until 2016) stays the default for a new one."""

    def setUp(self):
        self.admin = create_user(username='fmt_admin', is_superuser=True, is_staff=True)
        self.client.force_login(self.admin)

    def test_new_contest_offers_every_format(self):
        response = self.client.get(reverse('admin:judge_contest_add'))
        self.assertEqual(response.status_code, 200)
        field = response.context['adminform'].form.fields['format_name']
        self.assertEqual({key for key, label in field.choices}, set(formats))
        self.assertEqual(response.context['adminform'].form.initial['format_name'], 'ioi')
        self.assertContains(response, '<option value="ioi" selected>')
        self.assertContains(response, '<option value="codeforces">')

    def test_popular_formats_are_there(self):
        for key in ('default', 'ioi', 'ioi16', 'icpc', 'atcoder', 'ecoo', 'codeforces'):
            self.assertIn(key, formats)
