"""The menu of the site (templates/base.html): icons, the bottom menu of phones, the avatar menu,
the line of the loading page and the emoji panel of private messages."""
import re
from pathlib import Path

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from judge.models import Notification, PrivateMessage
from judge.models.tests.util import create_user
from judge.utils import notifications as notify_logic

RESOURCES = Path(__file__).resolve().parent.parent / 'resources'


class MenuPageTest(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='menu_user')

    def home(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_menu_items_carry_their_icons(self):
        page = self.home()
        # Items of the menu made by the migrations: compiler, trainer, quizzes, learning and its sub-items, games.
        icons = ('fa-code', 'fa-keyboard-o', 'fa-gamepad', 'fa-graduation-cap', 'fa-fire', 'fa-star', 'fa-puzzle-piece',
                 'fa-university')
        for icon in icons:
            self.assertRegex(page, r'<i class="fa %s nav-ic" style="--nc:#[0-9a-f]{6}"' % icon)
        self.assertIn('<span class="nav-label">', page)
        # The sub-menu opens with a chevron, no more a bare «>».
        self.assertIn('class="nav-expand" aria-hidden="true"><i class="fa fa-angle-right">', page)
        self.assertNotIn('<div class="nav-expand">&gt;</div>', page)

    def test_hamburger_backdrop_and_loading_line(self):
        page = self.home()
        self.assertIn('class="navicon-bars"', page)
        self.assertIn('id="nav-backdrop"', page)
        # The backdrop follows the list: the CSS opens it with «#nav-list.show-list + #nav-backdrop».
        self.assertRegex(page, r'</ul>\s*<div id="nav-backdrop"')
        self.assertIn('id="nav-progress"', page)
        self.assertIn('nav-motion.js', page)

    def test_bottom_menu_has_short_labels_on_pills(self):
        page = self.home()
        bottom = page[page.index('id="bottom-nav"'):]
        bottom = bottom[:bottom.index('</div>')]
        self.assertEqual(bottom.count('class="bn-ic"'), 5)
        self.assertEqual(bottom.count('class="bn-label"'), 5)
        self.assertIn('>Contests</span>', bottom)
        self.assertNotIn('bn-dot', bottom)

    def test_unread_notice_puts_a_dot_on_the_profile(self):
        self.client.force_login(self.user)
        page = self.home()
        self.assertNotIn('class="bn-dot"', page)
        notify_logic.notify([self.user.profile], Notification.CO_ORGANIZER, {})
        self.assertIn('class="bn-dot"', self.home())

    def test_avatar_menu_is_as_wide_as_its_items(self):
        self.client.force_login(self.user)
        page = self.home()
        self.assertNotIn('style="width: 150px"', page)
        self.assertIn('<ul class="user-menu">', page)
        self.assertIn('<i class="fa fa-pencil" aria-hidden="true"></i>Edit profile', page)
        self.assertIn('<i class="fa fa-sign-out" aria-hidden="true"></i>Log out', page)


class EmojiInMessagesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ann = create_user(username='emo_ann')
        create_user(username='emo_bob')
        self.client.force_login(self.ann)

    def test_dialog_has_the_emoji_button(self):
        page = self.client.get(reverse('message_dialog', args=('emo_bob',))).content.decode()
        self.assertIn('id="pm-emoji"', page)
        self.assertIn('id="pm-emoji-panel" hidden', page)
        self.assertIn('messages/emoji.js', page)
        # The button sits inside the form but never sends it.
        self.assertIn('<button type="button" class="pm-emoji-btn"', page)

    def test_emoji_are_kept_as_written(self):
        text = 'Решил с третьей попытки 😅🔥👍❤️'
        self.assertTrue(self.client.post(reverse('message_send', args=('emo_bob',)), {'text': text}).json()['ok'])
        self.assertEqual(PrivateMessage.objects.get().text, text)
        page = self.client.get(reverse('message_dialog', args=('emo_bob',)))
        self.assertContains(page, text)

    def test_dialog_has_no_footer_and_no_bottom_menu(self):
        # On phones they covered the field and its buttons.
        page = self.client.get(reverse('message_dialog', args=('emo_bob',))).content.decode()
        self.assertIn('class="pm-dialog-page"', page)
        self.assertNotIn('<footer', page)
        self.assertNotIn('id="bottom-nav"', page)
        self.assertIn('id="pm-form"', page)
        # The field follows the phone keyboard.
        self.assertIn('messages/keyboard.js', page)

    def test_other_pages_keep_footer_and_bottom_menu(self):
        page = self.client.get(reverse('message_inbox')).content.decode()
        self.assertIn('<footer class="footer-wide-only">', page)
        self.assertIn('id="bottom-nav"', page)

    def test_only_home_keeps_the_footer_on_phones(self):
        self.assertIn('<footer>', self.client.get(reverse('home')).content.decode())
        for name in ('problem_list', 'message_inbox'):
            self.assertIn('<footer class="footer-wide-only">', self.client.get(reverse(name)).content.decode())


class MenuStyleTest(SimpleTestCase):
    css = (RESOURCES / 'modern.css').read_text(encoding='utf-8')

    def rule(self, selector):
        match = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', self.css)
        self.assertIsNotNone(match, selector)
        return match.group(1)

    def test_bottom_labels_never_run_into_each_other(self):
        # Items as wide as their labels (the long «Соревнования» gets more room), then «…» as the last resort.
        self.assertIn('#bottom-nav a { flex: 1 1 auto;', self.css)
        rule = self.rule('#bottom-nav .bn-label')
        for part in ('overflow: hidden', 'text-overflow: ellipsis', 'white-space: nowrap'):
            self.assertIn(part, rule)

    def test_avatar_menu_has_no_fixed_width(self):
        self.assertIn('width: auto', self.rule('#user-links ul.user-menu'))
        # Notices and messages keep their labels next to the icon (notifications.css spreads them apart).
        self.assertIn('justify-content: flex-start', self.rule('#user-links ul.user-menu .nav-menu-link'))

    def test_drawer_is_hidden_from_tabbing_when_closed(self):
        drawer = self.css[self.css.index('#nav-list { display: block !important;'):]
        self.assertIn('visibility: hidden', drawer[:drawer.index('}')])

    def test_page_transitions_respect_reduced_motion(self):
        self.assertIn('@view-transition { navigation: auto; }', self.css)
        tail = self.css[self.css.index('@view-transition { navigation: auto; }'):]
        self.assertRegex(tail, r'prefers-reduced-motion: reduce\)\s*\{\s*@view-transition \{ navigation: none; \}')

    def test_top_icons_wait_for_the_measurement(self):
        # Hidden by default; shown on wide screens only with .nav-icons, which nav-motion.js sets.
        self.assertIn('display: none', self.rule('#nav-list .nav-ic'))
        self.assertIn('html.nav-icons #nav-list > li > a > .nav-ic', self.css)

    def test_snow_button_keeps_the_footer_one_line(self):
        # A second line made the footer taller than the room kept for it, and it covered the end of short pages.
        self.assertIn('flex-direction: row', self.rule('footer #footer-content:has(.ny-toggle)'))
        self.assertIn('margin: 0', self.rule('html.ny footer .ny-toggle'))

    def test_dialog_chat_fills_the_phone_screen(self):
        css = (RESOURCES / 'messages' / 'messages.css').read_text(encoding='utf-8')
        phone = css[css.index('@media (max-width: 799px)'):]
        self.assertIn('.st.pm-app-dialog { position: fixed; left: 0; right: 0; top: 0; z-index: 600; height: 100vh; '
                      'height: 100dvh; }', phone)
        self.assertIn('.pm-chat { flex: 1; min-height: 0; overflow-y: auto;', css)

    def test_footer_hides_on_phones_outside_home(self):
        tail = self.css[self.css.index('Phones: the footer stays on the home page only.'):]
        self.assertIn('@media (max-width: 799px)', tail[:80])
        self.assertIn('footer.footer-wide-only { display: none; }', tail)

    def test_emoji_button_icon_is_not_white_on_white(self):
        # Site buttons force white text with !important; this one has a light background.
        css = (RESOURCES / 'messages' / 'messages.css').read_text(encoding='utf-8')
        self.assertIn('color: var(--ui-muted, #667085) !important', css)

    def test_typing_on_phones_keeps_bars_at_the_keyboard(self):
        tail = self.css[self.css.index('Phones, while a field is being typed in'):]
        self.assertIn('.submit-bar-sticky, .pf-save) { bottom: 0 !important; }', tail)
        self.assertIn('#announcement { display: none; }', tail)
