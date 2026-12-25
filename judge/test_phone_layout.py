"""Pages on phones: the problem info folds, and the phone rules for the pages that broke stay in place."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_problem


def read(*parts):
    return (Path(settings.BASE_DIR) / 'resources').joinpath(*parts).read_text(encoding='utf-8')


def phone_block(css, query):
    """The text of the first @media block for this query (up to the next top-level @media)."""
    start = css.index('@media (%s)' % query)
    end = css.find('\n@media', start + 1)
    return css[start:] if end == -1 else css[start:end]


@override_settings(LANGUAGE_CODE='ru')
class ProblemPageFoldTest(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        create_problem('fold1', name='Сумма', is_public=True, time_limit=1.5, memory_limit=65536)

    def test_limits_button_and_folded_panel(self):
        page = self.client.get(reverse('problem_detail', args=['fold1'])).content.decode()
        self.assertIn('class="info-more-toggle"', page)
        self.assertIn('aria-controls="problem-info-more"', page)
        self.assertIn('id="problem-info-more"', page)
        start = page.index('class="info-more-toggle"')
        button = page[start:page.index('</button>', start)]
        self.assertIn('1.5s', button)
        # The panel still holds the full limits for desktop.
        panel = page[page.index('id="problem-info-more"'):]
        self.assertIn('pi-value', panel)

    def test_toggle_script_present(self):
        page = self.client.get(reverse('problem_detail', args=['fold1'])).content.decode()
        self.assertIn("$('.info-more-toggle').on('click'", page)


class PhoneCssTest(SimpleTestCase):
    def test_problem_info_hidden_on_desktop_folded_on_phones(self):
        css = read('modern.css')
        self.assertIn('.info-more-toggle { display: none; }', css)
        block = css[css.index('/* ---------- Phones: page-by-page fixes'):]
        self.assertIn('.info-more { display: none; }', block)
        self.assertIn('.info-more.open { display: block; }', block)
        self.assertIn('color: var(--ui-text) !important', block)

    def test_contest_join_button_own_row_and_narrow_ranking(self):
        block = read('modern.css').split('/* ---------- Phones: page-by-page fixes')[1]
        self.assertIn('.tabs > ul > form.contest-join-pseudotab', block)
        self.assertIn('flex: 1 0 100%', block)
        self.assertIn('#ranking-table .user-name { min-width: 0; max-width: 9em', block)
        self.assertIn('.auth-flow-form > *', block)

    def test_typing_titles_not_cut_mid_word(self):
        css = read('typing', 'typing.css')
        self.assertIn('word-break: normal', css)
        self.assertIn('.ty-group-wide', phone_block(css, 'max-width: 600px'))
        self.assertIn("group.classList.add('ty-group-wide')", read('typing', 'typing.js'))

    def test_profile_topic_count_not_cut(self):
        block = phone_block(read('study', 'study.css'), 'max-width: 520px')
        self.assertIn('.st-topics li { grid-template-columns: minmax(0, 1fr) auto;', block)
        self.assertIn('.st-topics li > .st-bar { grid-column: 1 / -1;', block)

    def test_compiler_no_shadow_when_closed_and_stacked_input(self):
        css = read('editor', 'compiler.css')
        block = phone_block(css, 'max-width: 860px')
        nav = block[block.index('.gdb-nav {'):]
        self.assertIn('box-shadow: none;', nav[:nav.index('}')])
        self.assertIn('.gdb.gdb-drawer .gdb-nav { transform: none; box-shadow:', block)
        self.assertIn('.gdb-console-body { flex-direction: column; }', phone_block(css, 'max-width: 600px'))

    def test_course_enroll_block_before_description(self):
        css = read('courses', 'courses.css')
        block = phone_block(css, 'max-width: 900px')
        self.assertIn('.co-course-main { display: contents; }', block)
        self.assertIn('.co-course-head > .co-side { order: 1;', block)
