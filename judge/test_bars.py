"""Phones: the header and the bottom menu make room for the work (templates/base.html, resources/bars.js,
resources/shell.css); on the solve page they are gone and an arrow leads back.

How the bars react to scrolling is tested in scripts/dev/test_bars.js.
"""
import re
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from judge.models import Language
from judge.models.tests.util import create_problem, create_user


def read(*parts):
    return Path(settings.BASE_DIR).joinpath(*parts).read_text(encoding='utf-8')


def html_classes(page):
    tag = page[page.index('<html'):]
    tag = tag[:tag.index('>')]
    match = re.search(r'class="([^"]*)"', tag)
    return set(match.group(1).split()) if match else set()


class BarsPagesTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        cache.clear()
        Language.objects.get_or_create(key='PY3', defaults={'name': 'Python 3', 'common_name': 'Python'})
        create_problem('bars1', name='Bars', is_public=True)
        self.user = create_user(username='bars_user')
        self.client = Client()
        self.client.force_login(self.user)

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.content.decode()

    def test_inner_pages_let_the_bars_move_away(self):
        for url in (reverse('problem_detail', args=['bars1']), reverse('typing'), reverse('daily_problem'),
                    reverse('problem_list'), reverse('olympiads')):
            page = self.page(url)
            self.assertIn('bars-auto', html_classes(page), url)
            self.assertIn('bars.js', page, url)
            self.assertIn('id="bottom-nav"', page, url)

    def test_home_keeps_them(self):
        page = self.page(reverse('home'))
        self.assertNotIn('bars-auto', html_classes(page))
        self.assertNotIn('bars.js', page)

    def test_solve_page_has_no_menus_and_an_arrow_back(self):
        page = self.page(reverse('problem_submit', args=['bars1']))
        self.assertNotIn('id="bottom-nav"', page)
        self.assertNotIn('<footer', page)
        tabs = page[page.index('id="oe-mtabs"'):]
        tabs = tabs[:tabs.index('</div>')]
        self.assertIn('class="oe-mback" href="%s"' % reverse('problem_detail', args=['bars1']), tabs)
        self.assertLess(tabs.index('oe-mback'), tabs.index('data-pane="statement"'))


class BarsStyleTest(SimpleTestCase):
    def test_bars_move_with_a_transform_only_while_away(self):
        css = read('resources', 'shell.css')
        self.assertIn('html.bars-off #navigation { transform: translateY(calc(-100% - 16px)); visibility: hidden; }',
                      css)
        self.assertIn('html.bars-off #bottom-nav { transform: translateY(100%); visibility: hidden; }', css)
        self.assertIn('html.bars-off body:has(#bottom-nav) { --bottom-nav: 0px; }', css)
        # A transform on the shown header would pin the burger's fixed list to it.
        self.assertNotRegex(css, r'html\.bars-auto #navigation[^{]*\{[^}]*transform:')

    def test_phone_on_its_side_gets_the_same_bars(self):
        side = '(max-width: 799px), (max-width: 999px) and (max-height: 500px)'
        self.assertIn('@media %s {\n    html.bars-auto #navigation' % side, read('resources', 'shell.css'))
        self.assertIn("'%s'" % side, read('resources', 'bars.js'))

    def test_page_keeps_its_length_when_the_menu_moves_away(self):
        css = read('resources', 'modern.css')
        self.assertIn('padding-bottom: var(--bottom-nav-room);', css)
        self.assertIn('min-height: calc(100dvh - var(--bottom-nav-room))', css)

    def test_solve_page_fills_the_phone(self):
        css = read('resources', 'editor', 'olymp-editor.css')
        phone = css[css.index('@media (max-width: 799px) {\n    body.oe-fullpage #navigation'):]
        phone = phone[:phone.index('\n}\n')]
        self.assertIn('display: none;', phone)
        self.assertIn('height: calc(100dvh - 88px', phone)

    def test_page_classes_on_body_survive_the_visibility_script(self):
        # common.js marks <body> visible or hidden; it used to replace every class, so «oe-fullpage» and the
        # other classes of the templates never reached the styles.
        js = read('resources', 'common.js')
        self.assertNotIn('document.body.className =', js)
        self.assertIn('document.body.classList.remove(v, h);', js)
