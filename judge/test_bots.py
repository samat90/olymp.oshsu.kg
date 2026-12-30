import os

from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from judge.utils import bots

CHROME = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
          'Chrome/120.0 Safari/537.36')
IPHONE = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) '
          'Version/17.5 Mobile/15E148 Safari/604.1')
SCRAPERS = (
    'Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)',
    'Mozilla/5.0 (compatible; Timpibot/0.8; +http://www.timpi.io)',
    'CCBot/2.0 (https://commoncrawl.org/faq/)',
    'Mozilla/5.0 (Linux; Android 5.0) AppleWebKit/537.36 (KHTML, like Gecko) Mobile Safari/537.36 '
    '(compatible; Bytespider; spider-feedback@bytedance.com)',
    'Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0)',
    'meta-externalagent/1.1 (+https://developers.facebook.com/docs/sharing/webmasters/crawler)',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) '
    'Version/8.0.2 Safari/600.2.5 (Amazonbot/0.1; +https://developer.amazon.com/support/amazonbot)',
)
SEARCH = (
    'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)',
    'Mozilla/5.0 (compatible; YandexBot/3.0; +http://yandex.com/bots)',
    'Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)',
    'facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)',
    'TelegramBot (like TwitterBot)',
)
BASE = settings.BASE_DIR
NGINX = os.path.join(BASE, 'server-config', 'web', 'etc', 'nginx', 'sites-enabled', 'olymp.oshsu.kg')


class UserAgentTest(SimpleTestCase):
    def test_people_and_programs(self):
        for ua in (CHROME, IPHONE):
            self.assertFalse(bots.is_bot(ua), ua)
        for ua in SCRAPERS + SEARCH + ('', None, 'curl/8.5.0', 'python-requests/2.31', 'okhttp/4.12.0', 'axios/1.6.0',
                                       'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
                                       'HeadlessChrome/120.0.0.0 Safari/537.36'):
            self.assertTrue(bots.is_bot(ua), ua)

    def test_nginx_lets_every_program_in_and_keeps_the_guest_limits(self):
        with open(NGINX) as f:
            config = f.read()
        self.assertNotIn('$http_user_agent', config)
        location = config[config.index('    location / {'):]
        location = location[:location.index('proxy_pass')]
        self.assertNotIn('return 403', location)
        self.assertIn('limit_req zone=guest_req', location)
        self.assertIn('limit_req zone=guest_minute burst=240 nodelay;', location)
        self.assertIn('limit_req_zone $guest_minute_key zone=guest_minute:10m rate=120r/m;', config)

    def test_robots_txt_closes_no_program(self):
        with open(os.path.join(BASE, 'robots.txt')) as f:
            text = f.read()
        groups = [block.strip().splitlines() for block in text.split('\n\n') if 'User-agent' in block]
        self.assertEqual([[line for line in g if line.startswith('User-agent:')] for g in groups],
                         [['User-agent: *']])
        self.assertNotIn('Disallow: /\n', text)
        self.assertIn('Sitemap: https://olymp.oshsu.kg/sitemap.xml', text)


class EverybodyIsServedTest(TestCase):
    def setUp(self):
        cache.clear()

    def test_programs_search_engines_and_people_are_served(self):
        for ua in SCRAPERS + SEARCH + (CHROME, IPHONE):
            self.assertEqual(self.client.get(reverse('home'), HTTP_USER_AGENT=ua).status_code, 200, ua)
        self.assertEqual(self.client.get('/sitemap.xml', HTTP_USER_AGENT=SCRAPERS[0]).status_code, 200)
