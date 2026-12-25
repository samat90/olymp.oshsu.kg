from django.core.cache import cache
from django.test import TestCase

from judge.models.tests.util import CommonDataMixin


class SessionTests(CommonDataMixin, TestCase):
    def test_a_login_survives_the_cache_being_emptied_by_a_deploy(self):
        self.client.force_login(self.users['normal'])
        cache.clear()
        response = self.client.get('/accounts/password/change/')
        self.assertEqual(response.wsgi_request.user, self.users['normal'])
