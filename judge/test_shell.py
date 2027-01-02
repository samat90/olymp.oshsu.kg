"""The frame of the pages (templates/base.html, resources/shell.css, resources/shell.js): the row of
sections in the phone header, «Вы» in the bottom menu and its sheet, the language and theme buttons in the
avatar menu, the home banner across the whole width and the placeholders of loading content."""
import re
from pathlib import Path

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from judge.models.tests.util import create_user

RESOURCES = Path(__file__).resolve().parent.parent / 'resources'


def part(page, start, end):
    page = page[page.index(start):]
    return page[:page.index(end)]


class HeaderTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='shell_user')

    def get(self, name='home', *args):
        response = self.client.get(reverse(name, args=args))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_row_of_sections_skips_what_the_bottom_menu_holds(self):
        strip = part(self.get(), 'id="nav-strip"', '</div>')
        chips = re.findall(r'<a href="([^"]+)" class="ns-chip', strip)
        self.assertTrue(chips)
        for path in chips:
            self.assertNotIn(path.strip('/').split('/')[0], ('', 'problems', 'olympiads', 'contests', 'compiler'), path)
        # The learning items come out of their sub-menu, and the courses lead the row.
        self.assertEqual(chips[0], '/courses/')
        self.assertIn('/daily/', chips)
        self.assertEqual(len(chips), len(set(chips)), 'no section twice')
        self.assertNotIn(' active', strip)

    def test_open_section_is_marked_in_the_row(self):
        strip = part(self.get('course_catalog'), 'id="nav-strip"', '</div>')
        self.assertRegex(strip, r'<a href="/courses/" class="ns-chip active"')

    def test_guest_keeps_language_and_theme_in_the_header(self):
        page = self.get()
        self.assertIn('id="theme-toggle"', page)
        self.assertIn('id="nav-lang"', page)
        self.assertNotIn('class="prefs-in-menu"', page)

    def test_signed_in_user_finds_language_and_theme_in_the_avatar_menu(self):
        self.client.force_login(self.user)
        page = self.get()
        self.assertNotIn('id="theme-toggle"', page)
        self.assertNotIn('id="nav-lang"', page)
        self.assertIn('id="user-links" class="prefs-in-menu"', page)
        menu = part(page, '<ul class="user-menu">', '</ul>')
        self.assertIn('<li class="um-prefs">', menu)
        for code in ('ru', 'ky', 'en'):
            self.assertIn('name="language" value="%s"' % code, menu)
        for theme in ('light', 'dark', 'auto'):
            self.assertIn('data-set-theme="%s"' % theme, menu)
        self.assertIn('data-lang-form', menu)


class YouSheetTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='you_user')

    def home(self):
        return self.client.get(reverse('home')).content.decode()

    def test_bottom_menu_ends_with_you(self):
        self.client.force_login(self.user)
        bottom = part(self.home(), 'id="bottom-nav"', '</div>')
        self.assertIn('id="bn-me"', bottom)
        self.assertIn('aria-controls="me-sheet"', bottom)
        self.assertIn('class="bn-avatar"', bottom)
        self.assertIn('>You</span>', bottom)
        self.assertNotIn('>Profile</span>', bottom)

    def test_sheet_of_a_signed_in_user(self):
        self.client.force_login(self.user)
        page = self.home()
        sheet = page[page.index('id="me-sheet"'):]
        self.assertIn('hidden>', sheet[:200], 'closed until «Вы» is tapped')
        self.assertIn('class="me-head" href="%s"' % reverse('user_page'), sheet)
        self.assertIn('data-set-theme="dark"', sheet)
        self.assertIn('name="language" value="ky"', sheet)
        self.assertIn(reverse('user_edit_profile'), sheet)
        self.assertIn('action="%s"' % reverse('auth_logout'), sheet)
        self.assertNotIn(reverse('admin:index'), sheet, 'no admin link for an ordinary account')

    def test_sheet_of_a_guest_signs_in(self):
        page = self.home()
        bottom = part(page, 'id="bottom-nav"', '</div>')
        # Without scripts «Вы» still leads to the sign-in page.
        self.assertIn('href="%s?next=' % reverse('auth_login'), bottom)
        sheet = page[page.index('id="me-sheet"'):]
        self.assertIn('class="me-btn me-btn-main" href="%s' % reverse('auth_login'), sheet)
        self.assertIn(reverse('registration_register'), sheet)
        self.assertIn('data-set-theme="auto"', sheet)
        self.assertNotIn(reverse('auth_logout'), sheet)

    def test_no_sheet_where_there_is_no_bottom_menu(self):
        create_user(username='you_peer')
        self.client.force_login(self.user)
        page = self.client.get(reverse('message_dialog', args=('you_peer',))).content.decode()
        self.assertNotIn('id="me-sheet"', page)

    def test_frame_files_are_on_every_page(self):
        page = self.client.get(reverse('problem_list')).content.decode()
        self.assertIn('shell.css', page)
        self.assertIn('shell.js', page)


class ShellStyleTest(SimpleTestCase):
    css = (RESOURCES / 'shell.css').read_text(encoding='utf-8')

    def block(self, start):
        tail = self.css[self.css.index(start):]
        return tail[:tail.index('\n}\n') + 2]

    def test_phone_header_hands_language_theme_and_avatar_to_you(self):
        phone = self.block('/* ---------- phones: header ---------- */')
        self.assertIn('@media (max-width: 799px)', phone)
        self.assertIn('#navigation .theme-toggle, #navigation #nav-lang', phone)
        self.assertIn('#user-links > ul > li:not(.nav-notice-item) { display: none !important; }', phone)
        self.assertIn('overflow-x: auto', phone)

    def test_sheet_never_shows_on_wide_screens_and_keeps_clear_of_the_home_bar(self):
        self.assertIn('@media (min-width: 800px) { .me-sheet { display: none !important; } }', self.css)
        self.assertIn('env(safe-area-inset-bottom', self.block('.me-sheet-panel {'))

    def test_home_banner_spans_the_window(self):
        self.assertIn('margin-left: calc(50% - 50vw + var(--sbw, 0px) / 2)', self.css)
        self.assertIn('html:has(.hm-hero) { overflow-x: clip; }', self.css)

    def test_placeholders_respect_reduced_motion(self):
        tail = self.css[self.css.index('---------- grey placeholders'):]
        self.assertIn('prefers-reduced-motion: reduce', tail)
        self.assertIn('.skel', tail)

    def test_language_and_theme_buttons_beat_the_site_button_style(self):
        self.assertIn('background: transparent !important; color: var(--ui-text) !important;', self.css)

    def test_only_the_site_header_is_pinned_to_the_top(self):
        navbar = (RESOURCES / 'navbar.scss').read_text(encoding='utf-8')
        pinned = navbar[navbar.index('#navigation {'):]
        self.assertIn('position: fixed;', pinned[:pinned.index('}')])
        for block in re.findall(r'(?m)^nav \{(.*?)^\}', navbar, re.S):
            self.assertNotIn('position: fixed', block.split('{')[0])
        # Section tabs inside a page stay where the page puts them.
        templates = RESOURCES.parent / 'templates'
        for path in templates.rglob('*.html'):
            for tag in re.findall(r'<nav\b[^>]*>', path.read_text(encoding='utf-8')):
                self.assertTrue('id="navigation"' in tag or 'class="' in tag, f'{path.name}: {tag}')


class ProblemListLayoutTest(SimpleTestCase):
    """The problem list on tablets and the MathJax start (resources/modern.css, templates/mathjax-load.html)."""

    def test_tablet_puts_search_above_the_table_and_drops_wide_columns(self):
        css = (RESOURCES / 'modern.css').read_text(encoding='utf-8')
        side = '(min-width: 700px) and (max-width: 999px) and (max-height: 500px)'
        tablet = css[css.index('@media (min-width: 700px) and (max-width: 799px), %s {' % side):]
        tablet = tablet[:tablet.index('}\n}')]
        self.assertIn('#common-content:has(> #content-right.problems) { display: block; }', tablet)
        self.assertIn('@media (max-width: 1279px) {\n    #problem-table .problem-code, #problem-table .editorial', css)

    def test_math_waits_for_mathjax_to_start(self):
        templates = RESOURCES.parent / 'templates'
        for name in ('mathjax-load.html', 'problem/raw.html'):
            page = (templates / name).read_text(encoding='utf-8')
            self.assertIn('MathJax.startup.promise.then(', page, name)
            self.assertNotIn('MathJax.typesetPromise()', page, name)

    def test_tabs_are_one_scrolling_row_on_phones_also_in_the_profile(self):
        css = (RESOURCES / 'modern.css').read_text(encoding='utf-8')
        phone = css[css.index('@media (max-width: 799px) {\n    .tabs > ul {'):]
        self.assertIn('flex-wrap: nowrap', phone[:phone.index('}\n}')])
        profile = (RESOURCES / 'profile' / 'profile.css').read_text(encoding='utf-8')
        wide = profile[profile.index('@media (min-width: 800px) {\n    .tabs > ul {'):]
        self.assertIn('flex-wrap: wrap', wide[:wide.index('}\n}')])
        self.assertNotIn('\n.tabs > ul {', profile)


class SmallFixesTest(SimpleTestCase):
    """Save bar of the profile, colours of both themes, variant titles and admin filter names."""

    def test_profile_save_button_stays_inside_its_sticky_bar(self):
        css = (RESOURCES / 'profile' / 'profile.css').read_text(encoding='utf-8')
        self.assertIn('.pf-save .submit-bar { float: none; display: block;', css)
        self.assertIn('html.bars-off .pf-save { padding-bottom: calc(10px + env(safe-area-inset-bottom, 0px)); }', css)
        modern = (RESOURCES / 'modern.css').read_text(encoding='utf-8')
        self.assertIn(':is(.st-sticky, .qz-sticky-actions, .submit-bar-sticky, .pf-save) { bottom: 0 !important; }',
                      modern)

    def test_theme_colours(self):
        modern = (RESOURCES / 'modern.css').read_text(encoding='utf-8')
        self.assertIn('.info-float .button .fa, .info-float button .fa', modern)
        self.assertIn('html[data-theme="dark"] { color-scheme: dark; }', modern)
        self.assertIn('.tab-martor-menu a.item.active { color: var(--ui-text) !important; }', modern)
        pygments = (RESOURCES / 'pygment-github.scss').read_text(encoding='utf-8')
        light = pygments[:pygments.index('@else')]
        self.assertNotIn('#999988', light)
        self.assertNotIn('.bp { color: #999999 }', light)

    def test_text_editor_follows_the_site_theme_not_the_device(self):
        js = (RESOURCES.parent / 'martor' / 'static' / 'martor' / 'js' / 'martor.js').read_text(encoding='utf-8')
        self.assertIn("document.documentElement.getAttribute('data-theme')", js)
        self.assertIn("attributeFilter: ['data-theme']", js)

    def test_variant_title_drops_its_own_number(self):
        from judge.jinja2 import variant_title
        self.assertEqual(variant_title('Вариант 1. Точка и прямоугольник'), 'Точка и прямоугольник')
        self.assertEqual(variant_title('Вариант 1.'), '')
        self.assertEqual(variant_title('Банковский счёт'), 'Банковский счёт')
        self.assertEqual(variant_title(None), '')

    def test_admin_filters_have_translated_names(self):
        from django.utils import translation

        from judge.admin.problem import ProblemCreatorListFilter
        from judge.admin.submission import SubmissionResultFilter, SubmissionStatusFilter
        with translation.override('ru'):
            self.assertEqual(str(ProblemCreatorListFilter.title), 'автор')
            self.assertEqual(str(SubmissionStatusFilter.title), 'статус')
            self.assertEqual(str(SubmissionResultFilter.title), 'результат')
