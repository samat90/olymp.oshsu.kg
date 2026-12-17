"""What search engines read on the site, and the clean-up of 17.12.2026: quiz copies, one contests page, the
pinned April news, and the code spans of Markdown."""
import importlib
import json
import re
import time
from pathlib import Path

from django.apps import apps as django_apps
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override

from judge.jinja2.markdown import CodeSpanPattern, markdown
from judge.models import BlogPost, Course, MiscConfig, NavigationBar, Quiz
from judge.models.quiz import Question
from judge.models.tests.util import create_contest, create_organization, create_user
from judge.utils.seo import PAGE_DESCRIPTIONS, plain_description


cleanup = importlib.import_module('judge.migrations.0250_site_cleanup')


@override_settings(LANGUAGE_CODE='ru')
class RussianTestCase(TestCase):
    """The site's own default language is Russian; the test settings default to English."""
    def setUp(self):
        cache.clear()
        self.client.defaults['HTTP_ACCEPT_LANGUAGE'] = 'ru'


def head_of(response):
    html = response.content.decode()
    return html[:html.index('</head>')]


@override_settings(DMOJ_SSL=2, DMOJ_CANONICAL='olymp.oshsu.kg')
class CanonicalAddressTest(RussianTestCase):
    def canonical(self, path):
        head = head_of(self.client.get(path))
        return (re.search(r'<link rel="canonical" href="([^"]*)"', head).group(1),
                re.search(r'<meta property="og:url" content="([^"]*)"', head).group(1))

    def test_https_and_no_sorting_or_filters(self):
        self.assertEqual(self.canonical('/problems/?order=-points&search=abc'),
                         ('https://olymp.oshsu.kg/problems/',) * 2)

    def test_page_number_of_a_list_stays(self):
        self.assertEqual(self.canonical('/problems/?page=3&order=code')[0], 'https://olymp.oshsu.kg/problems/?page=3')
        self.assertEqual(self.canonical('/problems/?page=1')[0], 'https://olymp.oshsu.kg/problems/')
        self.assertEqual(self.canonical('/problems/?page=x"y')[0], 'https://olymp.oshsu.kg/problems/')

    def test_verification_codes_from_the_admin(self):
        self.assertNotIn('site-verification', head_of(self.client.get('/')))
        MiscConfig.objects.update_or_create(key='google_site_verification', defaults={'value': 'g-code-1'})
        MiscConfig.objects.update_or_create(key='yandex_verification', defaults={'value': 'y-code-2'})
        cache.clear()
        head = head_of(self.client.get('/problems/'))
        self.assertIn('<meta name="google-site-verification" content="g-code-1">', head)
        self.assertIn('<meta name="yandex-verification" content="y-code-2">', head)


class TitleAndDescriptionTest(RussianTestCase):
    def description(self, response):
        found = re.findall(r'<meta name="description" content="([^"]*)"', head_of(response))
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_home_page_title(self):
        head = head_of(self.client.get('/'))
        self.assertIn('<title>OshSU Olymp — соревнования и курсы по программированию ОшГУ</title>', head)

    def test_contest_list_is_described_in_russian(self):
        text = self.description(self.client.get(reverse('contest_list')))
        self.assertTrue(text.startswith('Соревнования по программированию'), text)

    def test_every_described_page_opens_with_its_description(self):
        for name in PAGE_DESCRIPTIONS:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.description(response), str(PAGE_DESCRIPTIONS[name]))

    def test_descriptions_are_translated(self):
        for name, text in PAGE_DESCRIPTIONS.items():
            with override('ru'):
                russian = str(text)
            for language in ('ky', 'en'):
                with override(language), self.subTest(language=language, page=name):
                    self.assertNotEqual(str(text), russian)

    def test_plain_description(self):
        self.assertEqual(plain_description('## Курс **C++**\n\n[сайт](https://x.kg) <b>и</b> `код`'),
                         'Курс C++ сайт и код')
        self.assertLessEqual(len(plain_description('слово ' * 100)), 160)


class StructuredDataTest(RussianTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = create_user(username='teacher')

    def blocks(self, response):
        return [json.loads(x) for x in
                re.findall(r'<script type="application/ld\+json">(.*?)</script>', response.content.decode(), re.S)]

    def test_course_in_the_catalog(self):
        course = Course.objects.create(author=self.author.profile, key='seocourse1', title='Основы <C++>',
                                       description='Первый **курс**', status=Course.PUBLISHED)
        data = self.blocks(self.client.get(reverse('course_detail', args=[course.key])))
        self.assertEqual(len(data), 1)
        self.assertEqual((data[0]['@type'], data[0]['name'], data[0]['description']),
                         ('Course', 'Основы <C++>', 'Первый курс'))
        Course.objects.filter(id=course.id).update(access=Course.LINK)
        self.assertEqual(self.blocks(self.client.get(reverse('course_detail', args=[course.key]))), [])

    def test_contest_with_a_date_is_an_event(self):
        create_contest(key='monthly1', name='Олимпиада "ОшГУ"', is_visible=True)
        data = self.blocks(self.client.get(reverse('contest_view', args=['monthly1'])))
        self.assertEqual([(x['@type'], x['name']) for x in data], [('Event', 'Олимпиада "ОшГУ"')])

    def test_training_with_a_personal_window_is_not(self):
        create_contest(key='train1', is_visible=True, time_limit=timezone.timedelta(hours=2))
        self.assertEqual(self.blocks(self.client.get(reverse('contest_view', args=['train1']))), [])


class SitemapTest(RussianTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.solver = create_user(username='solver')
        cls.solver.profile.problem_count = 3
        cls.solver.profile.save()
        cls.idle = create_user(username='idle')
        cls.empty_school = create_organization(name='school_empty', kind='school')
        cls.school = create_organization(name='school_full', kind='school')
        cls.solver.profile.organizations.add(cls.school)
        cls.group = create_organization(name='club', kind='')
        Course.objects.create(author=cls.solver.profile, key='mapcourse', title='Курс', status=Course.PUBLISHED)
        Course.objects.create(author=cls.solver.profile, key='draftcourse', title='Курс')
        quiz = Quiz.objects.create(author=cls.solver.profile, title='Тест', key='mapquiz1', access=Quiz.PUBLIC)
        Question.objects.create(quiz=quiz, type=Question.SINGLE, order=0, text='?')

    def test_contents(self):
        xml = self.client.get('/sitemap.xml').content.decode()
        for path in ('/olympiads/', '/courses/', '/tests/', '/typing/', '/compiler/', '/daily/',
                     '/courses/mapcourse/', '/quiz/mapquiz1/', '/user/solver', '/organization/%d-school_full' %
                     self.school.id, '/organization/%d-club' % self.group.id):
            self.assertIn(path + '<', xml)
        for path in ('/courses/draftcourse/', '/user/idle', '-school_empty'):
            self.assertNotIn(path, xml)


class RobotsTest(TestCase):
    def test_yandex_drops_sorting_and_filters(self):
        robots = (Path(__file__).resolve().parent.parent / 'robots.txt').read_text()
        line = next(x for x in robots.splitlines() if x.startswith('Clean-param:'))
        self.assertLessEqual(len(line), 500)
        self.assertNotIn('page', line.split(':', 1)[1].split('&'))
        self.assertIn('Sitemap: https://olymp.oshsu.kg/sitemap.xml', robots)


class QuizVisibilityTest(RussianTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = create_user(username='author')
        cls.other = create_user(username='other')

    def test_a_copy_is_not_in_the_catalog(self):
        source = Quiz.objects.create(author=self.author.profile, title='Алгоритмы', key='src00001',
                                     access=Quiz.PUBLIC)
        Question.objects.create(quiz=source, type=Question.SINGLE, order=0, text='?')
        self.client.force_login(self.other)
        self.client.post(reverse('quiz_copy', args=[source.key]))
        copy = Quiz.objects.get(copied_from=source)
        self.assertEqual(copy.access, Quiz.LINK)

    def test_old_copies_and_empty_drafts_leave_the_catalog(self):
        def quiz(title, questions=1, access=Quiz.PUBLIC):
            q = Quiz.objects.create(author=self.author.profile, title=title, key='k%07d' % Quiz.objects.count(),
                                    access=access)
            for i in range(questions):
                Question.objects.create(quiz=q, type=Question.SINGLE, order=i, text='?')
            return q

        copies = [quiz('Копия: Алгоритмы'), quiz('Көчүрмө: Көчүрмө: Тест'), quiz('Copy: Loops')]
        drafts = [quiz('Новая викторина'), quiz('Жаңы викторина', questions=0)]
        kept = [quiz('Новая викторина', questions=5), quiz('Циклы'), quiz('Моя копия: тест')]
        cleanup.forward(django_apps, connection.schema_editor())
        for q in copies + drafts:
            self.assertEqual(Quiz.objects.get(id=q.id).access, Quiz.LINK, q.title)
        for q in kept:
            self.assertEqual(Quiz.objects.get(id=q.id).access, Quiz.PUBLIC, q.title)
        self.assertEqual(Quiz.objects.count(), 8)   # nothing is deleted


class CleanupMigrationTest(TestCase):
    def test_top_menu_and_pinned_news(self):
        NavigationBar.objects.all().delete()
        NavigationBar.objects.create(key='contest', label='Contests', path='/contests/', regex='^/contest', order=5)
        news = BlogPost.objects.create(title='Неделя науки 2026: анонс', slug='nn', sticky=True,
                                       publish_on=timezone.now())
        other = BlogPost.objects.create(title='Олимпиады каждый месяц', slug='om', sticky=True,
                                        publish_on=timezone.now())
        cleanup.forward(django_apps, connection.schema_editor())
        item = NavigationBar.objects.get(key='contest')
        self.assertEqual(item.path, '/olympiads/')
        self.assertTrue(re.match(item.regex, '/olympiads/') and re.match(item.regex, '/contest/x/'))
        self.assertFalse(BlogPost.objects.get(id=news.id).sticky)
        self.assertTrue(BlogPost.objects.get(id=other.id).sticky)
        self.assertEqual(set(MiscConfig.objects.filter(key__in=('google_site_verification', 'yandex_verification'))
                             .values_list('value', flat=True)), {''})


class CodeSpanTest(TestCase):
    EXPRESSION = re.compile(r'^(`+)\s*([\s\S]*?[^`])\s*\1(?!`)')

    def test_same_match_as_the_old_expression(self):
        import random
        rnd = random.Random(17)
        alphabet = ['`', '`', '`', ' ', 'a', '\n', '\t', '\u00a0', '\u2003', '*']
        pattern = CodeSpanPattern()
        for _ in range(30000):
            text = ''.join(rnd.choice(alphabet) for _ in range(rnd.randint(1, 12)))
            old, new = self.EXPRESSION.match(text), pattern.match(text)
            self.assertEqual(None if old is None else old.group(0, 1, 2),
                             None if new is None else (new.group(0), new.group(1), new.group(2)), repr(text))

    def test_rendering(self):
        self.assertEqual(str(markdown('a `x < y` b ``c ` d``', 'default')).strip(),
                         '<p>a <code>x &lt; y</code> b <code>c ` d</code></p>')

    def test_many_backticks_render_at_once(self):
        start = time.time()
        markdown('`' * 8000 + 'a', 'comment')
        markdown(('`' * 50 + 'a') * 160, 'comment')
        self.assertLess(time.time() - start, 2)
