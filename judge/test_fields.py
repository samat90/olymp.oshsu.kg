"""Fields and search across the site (resources/fields.css, resources/live-search.js): one look for every
field, lists that follow the search box while it is typed in, and the people search that opens a profile."""
import re
from pathlib import Path

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_problem, create_user

ROOT = Path(__file__).resolve().parent.parent
RESOURCES = ROOT / 'resources'
TEMPLATES = ROOT / 'templates'


def form_tag(page, marker):
    """The opening tag of the form that holds `marker`."""
    at = page.index(marker)
    start = page.rindex('<form', 0, at)
    return page[start:page.index('>', start) + 1]


class FieldStyleTest(SimpleTestCase):
    def setUp(self):
        self.css = (RESOURCES / 'fields.css').read_text(encoding='utf-8')

    def test_one_size_for_every_field(self):
        root = self.css[self.css.index(':root {'):]
        root = root[:root.index('}')]
        for token in ('--field-h: 42px', '--field-r: 10px', '--field-px: 12px', '--field-fs: 15px'):
            self.assertIn(token, root)
        # Phones: a bigger target and 16px, so that iOS does not zoom into a field.
        phone = self.css[self.css.index('@media (max-width: 799px) {\n    :root'):]
        self.assertIn('--field-h: 44px; --field-fs: 16px;', phone[:120])

    def test_field_rule_covers_text_boxes_lists_and_areas(self):
        head = self.css[self.css.index('/* ---------- the field ---------- */'):]
        head = head[:head.index('{\n')]
        for kind in ('[type=text]', '[type=search]', '[type=email]', '[type=password]', '[type=number]',
                     '[type=tel]', '[type=date]', 'select:where', 'textarea:where'):
            self.assertIn(kind, head)
        # Editors, the typing trainer and the game PIN keep their own look.
        for kept in ('.f-raw', '.ace_text-input', '.qz-join-input', '.ty-input', '.ote-area', '.gdb *', '.oe-solve *'):
            self.assertIn(kept, head)

    def test_focus_ring_and_search_magnifier(self):
        self.assertIn('--field-ring: 0 0 0 3px rgba(76, 141, 255, .2)', self.css)
        self.assertRegex(self.css, r':focus \{\s*border-color: var\(--field-focus\);\s*'
                                   r'box-shadow: var\(--field-ring\);')
        search = self.css[self.css.index('input[type=search]:where(:not(.f-raw, .select2-search__field))'):]
        search = search[:search.index('}')]
        self.assertIn('padding-left: 38px !important', search)
        self.assertIn('background-image: var(--field-icon-search) !important', search)

    def test_search_line_inside_select2_stays_part_of_its_box(self):
        # The topic picker of the problem list: its inline search line got the magnifier and a field's height.
        body = self.css[self.css.index('.select2-container .select2-search--inline .select2-search__field {'):]
        body = body[:body.index('}')]
        self.assertIn('border: 0 !important', body)
        self.assertIn('min-height: 0', body)

    def test_select2_lists_take_the_same_size(self):
        self.assertRegex(self.css, r'\.select2-container \.select2-selection--single,\s*'
                                   r'\.select2-container \.select2-selection--multiple \{'
                                   r'[^}]*min-height: var\(--field-h\)')

    def test_page_styles_take_the_shared_sizes(self):
        for path, selector in ((('quiz', 'quiz.css'), '.qz-input, .qz-search input, .qz-pin-small {'),
                               (('courses', 'courses.css'), '.co-input, .co-select, .co-area {'),
                               (('study', 'study.css'), '.st-input, .st-select, .st-area {'),
                               (('exam', 'exam.css'), '.ex input[type=search], .ex select, .ex textarea {'),
                               (('quiz', 'editor.css'),
                                '.qe input[type=text], .qe input[type=number], .qe textarea, .qe select {')):
            with self.subTest(selector=selector):
                css = RESOURCES.joinpath(*path).read_text(encoding='utf-8')
                body = css[css.index(selector):]
                body = body[:body.index('}')]
                self.assertIn('min-height: var(--field-h, 42px)', body)
                self.assertIn('border-radius: var(--field-r, 10px)', body)
                self.assertNotIn('background:', body, 'a shorthand would hide the arrow and the magnifier')

    def test_no_important_background_on_lists(self):
        modern = (RESOURCES / 'modern.css').read_text(encoding='utf-8')
        self.assertNotRegex(modern, r'select \{ background: [^}]*!important')

    def test_search_boxes_have_no_separate_button(self):
        for name in ('quiz/catalog.html', 'courses/catalog.html', 'teacher/problems.html',
                     'courses/students.html', 'exam/bank.html', 'exam/admin.html'):
            with self.subTest(template=name):
                html = (TEMPLATES / name).read_text(encoding='utf-8')
                form = html[html.index('data-live='):]
                form = form[:form.index('</form>')]
                self.assertNotIn('type="submit"', form)
                self.assertIn('type="search"', form)


class BaseLoadsTest(TestCase):
    def test_every_page_loads_the_fields_and_the_live_search(self):
        page = self.client.get(reverse('home')).content.decode()
        self.assertIn('/fields.css?v=', page)
        self.assertIn('/live-search.js?v=', page)
        # After the select2 library, so that its boxes take the shared size.
        self.assertLess(page.index('select2/select2.css'), page.index('/fields.css?v='))


@override_settings(LANGUAGE_CODE='ru')
class UserSearchTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='finder')
        create_user(username='zarina')

    def test_rating_has_people_search_that_opens_the_profile(self):
        page = self.client.get(reverse('user_list')).content.decode()
        tag = page[page.index('<input id="search-handle"'):]
        tag = tag[:tag.index('>')]
        self.assertIn('type="search"', tag)
        self.assertIn('data-user-search', tag)
        self.assertIn('data-url="%s"' % reverse('user_search_select2_ajax'), tag)
        self.assertIn('data-href="%s"' % reverse('user_page', args=['__username__']), tag)
        self.assertIn('data-empty="Не найдено"', tag)
        # The old select2 box with its second empty field and «Please enter 1 or more characters» is gone.
        self.assertNotIn("$('#search-handle').select2", page)
        self.assertIn('class="us-box"', page)
        # Without JavaScript the form still finds the person in the rating.
        self.assertIn('action="%s"' % reverse('user_ranking_redirect'), form_tag(page, 'id="search-handle"'))

    def test_search_answers_with_usernames_for_the_profile_link(self):
        data = self.client.get(reverse('user_search_select2_ajax'), {'term': 'zar'}).json()
        self.assertEqual([row['id'] for row in data['results']], ['zarina'])
        self.assertTrue(data['results'][0]['gravatar_url'])
        self.assertEqual(self.client.get(reverse('user_page', args=['zarina'])).status_code, 200)

    def test_user_search_is_used_for_contest_participation_too(self):
        html = (TEMPLATES / 'contest' / 'ranking.html').read_text(encoding='utf-8')
        self.assertIn('data-user-search', html)
        self.assertIn("url('contest_participation', contest.key, '__username__')", html)
        self.assertNotIn('.select2(', html)


@override_settings(LANGUAGE_CODE='ru')
class LiveListsTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='lister')
        self.client.force_login(self.user)

    def get(self, name, *args, **params):
        response = self.client.get(reverse(name, args=args), params)
        self.assertEqual(response.status_code, 200, name)
        return response.content.decode()

    def test_problem_list_search_without_heading(self):
        create_problem('livea', name='Сумма двух чисел', is_public=True)
        create_problem('liveb', name='Бисер', is_public=True)
        page = self.get('problem_list')
        self.assertNotIn('Поиск задачи', page)
        self.assertNotIn('<h3>Problem search', page)
        tag = form_tag(page, 'id="search"')
        self.assertIn('data-live="#content-left, #problem-pages"', tag)
        self.assertIn('data-live-keep="order"', tag)
        self.assertRegex(page, r'<input id="search" type="search" name="search"')
        # Everything applies at once: no «Применить» button, the random problem stays.
        self.assertNotIn('id="go"', page)
        self.assertIn('id="random"', page)
        self.assertIn('id="problem-pages"', page)

    def test_editorial_cell_hides_with_its_heading_on_phones(self):
        html = (TEMPLATES / 'problem' / 'list.html').read_text(encoding='utf-8')
        self.assertIn('<td class="editorial">', html)

    def test_problem_list_answer_for_live_search_has_the_parts(self):
        create_problem('livea', name='Сумма двух чисел', is_public=True)
        create_problem('liveb', name='Бисер', is_public=True)
        page = self.get('problem_list', search='Бисер')
        left = page[page.index('id="content-left"'):page.index('id="problem-pages"')]
        self.assertIn('Бисер', left)
        self.assertNotIn('Сумма двух чисел', left)
        empty = self.get('problem_list', search='нет-такой-задачи')
        self.assertIn('class="live-empty"', empty)
        self.assertIn('Задач нет', empty)

    def test_prefs_boxes_save_and_then_reload_the_list(self):
        page = self.get('problem_list')
        self.assertRegex(page, r'id="hide_solved" type="checkbox" name="hide_solved" value="1" data-live-manual')

    def test_contest_list_search_is_live(self):
        page = self.get('contest_list')
        if 'id="search"' in page:
            self.assertIn('data-live="#past-results"', form_tag(page, 'id="search"'))
        self.assertIn('id="past-results"', page)

    def test_catalogs_search_live(self):
        for name, target in (('quiz_catalog', '#qz-seg, #qz-results'), ('course_catalog', '#co-seg, #co-results')):
            with self.subTest(page=name):
                page = self.get(name)
                tag = form_tag(page, 'type="search" name="q"')
                self.assertIn('data-live="%s"' % target, tag)
                for part in target.split(', '):
                    self.assertIn('id="%s"' % part[1:], page)

    def test_search_keeps_the_sorting_and_subject(self):
        page = self.get('quiz_catalog', q='abc', order='popular')
        self.assertIn('data-live-keep="subject,order"', page)
        seg = page[page.index('id="qz-seg"'):]
        seg = seg[:seg.index('</div>')]
        self.assertIn('q=abc', seg, 'the sort links are part of the reloaded answer')


class LiveScriptMarkupTest(SimpleTestCase):
    def test_live_search_reads_only_its_own_markup(self):
        js = (RESOURCES / 'live-search.js').read_text(encoding='utf-8')
        self.assertIn("querySelectorAll('form[data-live]')", js)
        self.assertIn("querySelectorAll('input[data-user-search]')", js)
        self.assertIn("'X-Requested-With': 'XMLHttpRequest'", js)
        self.assertRegex(js, r'TYPE_DELAY = \d{3};')

    def test_pages_of_long_lists_are_found_again_after_a_search(self):
        js = (RESOURCES / 'infinite-scroll.js').read_text(encoding='utf-8')
        self.assertIn('window.infinite_scan = function (root)', js)
        self.assertIn('if (pager.inf_done) return;', js)

    def test_problem_page_script_refreshes_through_the_live_form(self):
        html = (TEMPLATES / 'problem' / 'list.html').read_text(encoding='utf-8')
        self.assertIn("form.dispatchEvent(new CustomEvent('live:refresh'))", html)
        self.assertNotIn('clean_submit', html)
        self.assertTrue(re.search(r"on\('select2:select select2:unselect', refresh\)", html))


class FormsWithoutHeadingsTest(TestCase):
    """Where a field can name itself, its name stands inside it and there is no heading over it."""

    def setUp(self):
        cache.clear()
        self.user = create_user(username='fields_form')
        self.client.force_login(self.user)

    def test_form_macro_puts_names_inside_text_fields(self):
        page = self.client.get(reverse('password_change')).content.decode()
        self.assertIn('class="f-stack"', page)
        self.assertNotIn('<table', page[page.index('class="f-stack"'):page.index('</form>')])
        for name in ('old_password', 'new_password1', 'new_password2'):
            tag = re.search(r'<input[^>]*name="%s"[^>]*>' % name, page).group(0)
            self.assertIn('placeholder="', tag)
            self.assertIn('aria-label="', tag)
        self.assertNotIn('<label for="id_old_password"', page)

    def test_questionnaire_names_live_inside_the_fields(self):
        page = self.client.get(reverse('user_edit_profile')).content.decode()
        for name in ('first_name', 'last_name', 'city', 'country', 'phone'):
            match = re.search(r'<input[^>]*name="%s"[^>]*>' % name, page)
            if match:
                self.assertIn('placeholder="', match.group(0), name)
        self.assertIn('class="pf-inrow"', page)

    def test_quiz_join_has_no_headings(self):
        page = self.client.get(reverse('quiz_join')).content.decode()
        start = page.index('class="qz-join-form"')
        form = page[start:page.index('</form>', start)]
        self.assertNotIn('<label', form)
        self.assertIn('placeholder="', form)

    def test_registration_names_live_inside_the_fields(self):
        self.client.logout()
        page = self.client.get(reverse('registration_register')).content.decode()
        for name in ('username', 'email', 'password1', 'password2'):
            tag = re.search(r'<input[^>]*name="%s"[^>]*>' % name, page).group(0)
            self.assertIn('placeholder="', tag, name)
        self.assertNotIn('<label for="id_username"', page)


class FormsWithoutHeadingsMarkupTest(SimpleTestCase):
    def read(self, name):
        return (TEMPLATES / name).read_text(encoding='utf-8')

    def test_short_create_forms_keep_names_inside(self):
        for name in ('exam/home.html', 'courses/new.html', 'classes/new.html',
                     'courses/ai_new.html', 'quiz/ai_dialog.html', 'courses/join.html', 'classes/join.html'):
            self.assertIn('placeholder=', self.read(name), name)

    def test_old_tables_of_fields_are_gone(self):
        for path in TEMPLATES.rglob('*.html'):
            text = path.read_text(encoding='utf-8')
            self.assertIsNone(re.search(r'(?<![\w.])form\.as_(table|p)\(\)', text), path)

    def test_form_stack_is_styled(self):
        css = (RESOURCES / 'fields.css').read_text(encoding='utf-8')
        for rule in ('.f-stack {', '.f-label {', '.f-check {', '.f-help {'):
            self.assertIn(rule, css)
