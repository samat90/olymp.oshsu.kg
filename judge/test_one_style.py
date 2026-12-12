"""One look across the site: every section shows its title in the same place and size, and the
profile and its settings are built from the same cards."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_user


def read(*parts):
    return (Path(settings.BASE_DIR) / 'resources').joinpath(*parts).read_text(encoding='utf-8')


def rule(css, selector):
    """The body of the first rule whose selector is exactly `selector`."""
    match = re.search(r'(?m)^' + re.escape(selector) + r' \{([^}]*)\}', css)
    assert match, selector
    return match.group(1)


@override_settings(LANGUAGE_CODE='ru')
class PageTitlesTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        self.user = create_user(username='reader')
        self.client.force_login(self.user)

    def get(self, name, *args):
        response = self.client.get(reverse(name, args=args))
        self.assertEqual(response.status_code, 200, name)
        return response.content.decode()

    def assert_tab_title(self, page):
        self.assertRegex(page, r'<div class="tabs">\s*<h2>\s*\S')

    def test_list_pages_show_their_title(self):
        for name in ('problem_list', 'contest_list', 'all_submissions', 'user_list'):
            with self.subTest(page=name):
                self.assert_tab_title(self.get(name))

    def test_own_profile_shows_the_title_too(self):
        self.assert_tab_title(self.get('user_page'))

    def test_catalogs_use_the_shared_page_title(self):
        for name in ('olympiads', 'course_catalog', 'quiz_catalog', 'typing'):
            with self.subTest(page=name):
                self.assertIn('page-title', self.get(name))

    def test_typing_title_is_a_heading_like_the_others(self):
        self.assertRegex(self.get('typing'), r'<h1 class="ty-hero-title page-title">')


@override_settings(LANGUAGE_CODE='ru')
class ProfileCardsTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        self.user = create_user(username='carded')
        self.user.profile.about = 'Люблю графы'
        self.user.profile.save()
        self.client.force_login(self.user)

    def test_profile_sections_are_cards(self):
        page = self.client.get(reverse('user_page')).content.decode()
        self.assertIn('class="up-self up-panel"', page)
        self.assertIn('class="sa"', page)

    def test_settings_page_is_grouped_in_cards(self):
        page = self.client.get(reverse('user_edit_profile')).content.decode()
        for section in ('settings-about', 'settings-account', 'settings-view', 'settings-more'):
            self.assertIn('id="%s"' % section, page)
        for text in ('О себе', 'Аккаунт и вход', 'Язык и редактор', 'Дополнительно', 'Сменить пароль',
                     'Сменить почту', 'Сохранить'):
            self.assertIn(text, page)
        # The old two-column tables and English headers are gone.
        self.assertNotIn('class="pane"', page)
        self.assertNotIn('Self-description', page)
        # Fields the scripts on the page rely on are still there.
        for marker in ('id="api-token-td"', 'id="generate-api-token-button"', 'name="user_script"',
                       'name="language"', 'name="ace_theme"', 'form="avatar-upload-form"'):
            self.assertIn(marker, page)

    def test_about_explains_the_first_solve_rule(self):
        page = self.client.get(reverse('user_edit_profile')).content.decode()
        self.assertIn('после первой решённой задачи', page)

    def test_settings_still_save(self):
        profile = self.user.profile
        response = self.client.post(reverse('user_edit_profile'), {
            'timezone': profile.timezone, 'language': profile.language_id, 'ace_theme': 'monokai',
            'site_theme': 'auto', 'about': 'Люблю графы', 'user_script': '', 'math_engine': 'auto',
        })
        self.assertEqual(response.status_code, 302)
        profile.refresh_from_db()
        self.assertEqual(profile.ace_theme, 'monokai')


class SharedStyleCssTest(SimpleTestCase):
    def test_one_page_title_rule(self):
        css = read('modern.css')
        body = rule(css, '#content > h2, .tabs h2, .page-title')
        self.assertIn('font-size: 28px', body)
        self.assertIn('font-weight: 800', body)
        self.assertIn('.page-head {', css)
        # Guests' list pages keep the title even with no tabs.
        self.assertIn('.tabs:not(:has(li)):not(:has(h2)) { display: none; }', css)
        self.assertNotIn('.tabs:not(:has(li)) { display: none; }', css)

    def test_section_titles_are_one_size(self):
        for path, selector in ((('study', 'study.css'), '.st-h1'), (('courses', 'courses.css'), '.co-h1'),
                               (('quiz', 'quiz.css'), '.qz-h1'), (('games', 'pyland', 'pyland.css'), '.pg-h1')):
            with self.subTest(selector=selector):
                self.assertIn('font-size: 28px', rule(read(*path), selector))
        for path, selector in ((('study', 'study.css'), '.st-h3'), (('courses', 'courses.css'), '.co-h3'),
                               (('quiz', 'quiz.css'), '.qz-h3')):
            with self.subTest(selector=selector):
                self.assertIn('font-size: 17px', rule(read(*path), selector))

    def test_buttons_are_one_size(self):
        for path, selector in ((('study', 'study.css'), '.st-btn'), (('courses', 'courses.css'), '.co-btn'),
                               (('quiz', 'quiz.css'), '.qz-btn')):
            with self.subTest(selector=selector):
                body = rule(read(*path), selector)
                self.assertIn('min-height: 40px', body)
                self.assertIn('padding: 0 16px', body)

    def test_heroes_are_plain_page_heads(self):
        for path, selector in ((('quiz', 'quiz.css'), '.qz-hero'), (('courses', 'courses.css'), '.co-hero'),
                               (('typing', 'typing.css'), '.ty-hero')):
            with self.subTest(selector=selector):
                self.assertNotIn('gradient', rule(read(*path), selector))

    def test_phone_category_picker_is_styled_at_any_width(self):
        # The page picks the phone's own picker when it loads narrow; widening the window later must not
        # leave a tiny unstyled box, so the rule sits outside the phone-only block.
        css = read('modern.css')
        self.assertRegex(css, r'(?m)^#filter-form select\.native-select \{')
