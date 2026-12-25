from django.test import TestCase
from django.urls import reverse

# Colours that occur only in the own flags of the language switcher.
FLAGS = {'ru': '#0039a6', 'en': '#b22234', 'ky': '#e8112d'}


class LanguageFlagsTest(TestCase):
    def page(self, lang):
        return self.client.get(reverse('tos'), HTTP_ACCEPT_LANGUAGE=lang)

    def test_the_menu_shows_the_flags_of_the_three_languages(self):
        for lang in FLAGS:
            response = self.page(lang)
            self.assertEqual(response.status_code, 200)
            for colour in FLAGS.values():
                self.assertContains(response, colour)

    def test_the_button_shows_the_flag_of_the_current_language(self):
        for lang, colour in FLAGS.items():
            html = self.page(lang).content.decode()
            button = html[html.index('class="lang-switch-toggle"'):html.index('class="lang-switch-menu"')]
            self.assertIn(colour, button)
            for other, other_colour in FLAGS.items():
                if other != lang:
                    self.assertNotIn(other_colour, button)

    def test_the_flags_are_inline_and_hidden_from_screen_readers(self):
        html = self.page('ru').content.decode()
        self.assertIn('class="lang-flag"', html)
        self.assertIn('aria-hidden="true"', html)
        self.assertNotIn('flagcdn', html)

    def test_switching_language_still_posts_the_code(self):
        html = self.page('ru').content.decode()
        for lang in FLAGS:
            self.assertIn('name="language" value="%s"' % lang, html)

    def test_the_names_of_the_languages_keep_a_readable_colour(self):
        html = self.page('en').content.decode()
        self.assertIn('.lang-option { color: var(--ui-text', html)
