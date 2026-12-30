"""Profile questionnaire: validation of fields, who sees what, and saving through the edit form."""
from datetime import date

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from judge.models.tests.util import create_user
from judge.utils import profile_card


class CleanTests(SimpleTestCase):
    def test_handle_accepts_name_at_sign_and_link(self):
        for raw in ('durov', '@durov', 'https://t.me/durov', 'http://www.t.me/durov/', 't.me/durov?start=1'):
            self.assertEqual(profile_card.clean_handle('telegram', raw), 'durov')

    def test_handle_rejects_junk(self):
        for kind, raw in (('telegram', 'ab'), ('telegram', 'a b c d e'), ('github', '-bad'),
                          ('instagram', 'x"onmouseover=1'), ('vk', 'a/b/c')):
            with self.assertRaises(ValidationError):
                profile_card.clean_handle(kind, raw)

    def test_codeforces_profile_link(self):
        self.assertEqual(profile_card.clean_handle('codeforces', 'https://codeforces.com/profile/tourist'), 'tourist')

    def test_empty_handle_is_allowed(self):
        self.assertEqual(profile_card.clean_handle('github', '  '), '')

    def test_phone_is_reduced_to_digits(self):
        self.assertEqual(profile_card.clean_phone('+996 (700) 123-456'), '+996700123456')
        self.assertEqual(profile_card.clean_phone('0700123456'), '0700123456')

    def test_bad_phone(self):
        for raw in ('abc', '12', '+' + '9' * 20, '700 123 4a6'):
            with self.assertRaises(ValidationError):
                profile_card.clean_phone(raw)

    def test_phone_formatting(self):
        self.assertEqual(profile_card.format_phone('+996700123456'), '+996 700 123 456')
        self.assertEqual(profile_card.format_phone('0700123456'), '0700123456')


@override_settings(LANGUAGE_CODE='ru')
class VisibilityTests(TestCase):
    fixtures = ['language_small.json']

    @classmethod
    def setUpTestData(cls):
        cls.owner = create_user(username='owner')
        cls.other = create_user(username='other')
        cls.admin = create_user(username='boss', is_superuser=True)
        profile = cls.owner.profile
        profile.user.first_name, profile.user.last_name = 'Айбек', 'Султанов'
        profile.user.save()
        profile.city, profile.country = 'Ош', 'Кыргызстан'
        profile.institution, profile.grade = 'Школа 5', '10'
        profile.phone, profile.whatsapp = '+996700123456', '+996700123456'
        profile.telegram, profile.github = 'aibek', 'aibek-s'
        profile.birth_date = date(2009, 5, 17)
        profile.website = 'https://example.com/'
        profile.save()

    def keys(self, viewer):
        return [item.key for item in profile_card.build(self.owner.profile, viewer)]

    def test_defaults_hide_personal_data_from_strangers(self):
        self.assertEqual(self.keys(self.other), ['location', 'education', 'telegram', 'github', 'website'])

    def test_guest_sees_only_public(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertEqual(self.keys(AnonymousUser()), ['location', 'education', 'telegram', 'github', 'website'])

    def test_owner_and_admin_see_everything(self):
        everything = ['name', 'birth_date', 'location', 'education', 'phone', 'whatsapp', 'telegram', 'github',
                      'website']
        self.assertEqual(self.keys(self.owner), everything)
        self.assertEqual(self.keys(self.admin), everything)

    def test_owner_can_open_and_close_a_field(self):
        profile = self.owner.profile
        profile.privacy = {'phone': True, 'telegram': False}
        profile.save()
        shown = self.keys(self.other)
        self.assertIn('phone', shown)
        self.assertNotIn('telegram', shown)

    def test_hidden_items_are_marked_for_the_owner(self):
        items = {i.key: i for i in profile_card.build(self.owner.profile, self.owner)}
        self.assertFalse(items['phone'].public)
        self.assertTrue(items['telegram'].public)

    def test_links(self):
        items = {i.key: i for i in profile_card.build(self.owner.profile, self.owner)}
        self.assertEqual(items['telegram'].href, 'https://t.me/aibek')
        self.assertEqual(items['whatsapp'].href, 'https://wa.me/996700123456')
        self.assertEqual(items['phone'].href, 'tel:+996700123456')
        self.assertEqual(items['name'].text, 'Султанов Айбек')
        self.assertEqual(items['education'].text, 'Школа 5 (10)')

    def test_script_link_in_website_is_never_a_link(self):
        profile = self.owner.profile
        profile.website = 'javascript:alert(1)'
        self.assertNotIn('website', [i.key for i in profile_card.build(profile, self.owner)])

    def test_page_shows_only_public_to_others(self):
        self.client.force_login(self.other)
        page = self.client.get(reverse('user_page', args=['owner'])).content.decode()
        self.assertIn('t.me/aibek', page)
        self.assertNotIn('+996 700 123 456', page)
        self.assertNotIn('Султанов', page)
        self.client.force_login(self.owner)
        page = self.client.get(reverse('user_page', args=['owner'])).content.decode()
        self.assertIn('+996 700 123 456', page)
        self.assertIn('Султанов Айбек', page)


@override_settings(LANGUAGE_CODE='ru')
class EditFormTests(TestCase):
    fixtures = ['language_small.json']

    def setUp(self):
        self.user = create_user(username='student')
        self.client.force_login(self.user)

    def payload(self, **extra):
        profile = self.user.profile
        data = {'timezone': profile.timezone, 'language': profile.language_id, 'ace_theme': 'auto',
                'site_theme': 'auto', 'about': '', 'user_script': '', 'math_engine': 'auto'}
        data.update(extra)
        return data

    def test_form_page_opens_with_the_questionnaire(self):
        page = self.client.get(reverse('user_edit_profile'))
        self.assertEqual(page.status_code, 200)
        for name in ('last_name', 'phone', 'telegram', 'show_phone', 'show_name'):
            self.assertContains(page, 'name="%s"' % name)

    def test_saves_fields_names_and_switches(self):
        response = self.client.post(reverse('user_edit_profile'), self.payload(
            last_name='Султанов', first_name='Айбек', phone='+996 700 123 456', telegram='https://t.me/aibek',
            city='Ош', institution='ОшГУ', grade='2 курс', birth_date='2008-01-31',
            show_name='on', show_telegram='on',
        ))
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        profile = self.user.profile
        self.assertEqual((self.user.last_name, self.user.first_name), ('Султанов', 'Айбек'))
        self.assertEqual((profile.phone, profile.telegram, profile.grade), ('+996700123456', 'aibek', '2 курс'))
        self.assertEqual(profile.birth_date, date(2008, 1, 31))
        self.assertTrue(profile.privacy['name'])
        self.assertTrue(profile.privacy['telegram'])
        self.assertFalse(profile.privacy['phone'])

    def test_a_switch_that_is_not_sent_means_hidden(self):
        profile = self.user.profile
        profile.privacy = {'github': True}
        profile.save()
        self.client.post(reverse('user_edit_profile'), self.payload(github='octocat'))
        self.user.profile.refresh_from_db()
        self.assertFalse(self.user.profile.privacy['github'])

    def test_bad_values_are_rejected_and_nothing_is_saved(self):
        for field, value in (('telegram', 'a b'), ('phone', 'abc'), ('website', 'javascript:alert(1)'),
                             ('birth_date', '2999-01-01'), ('birth_date', '1800-01-01')):
            response = self.client.post(reverse('user_edit_profile'), self.payload(**{field: value}))
            self.assertEqual(response.status_code, 200, field)
            self.assertTrue(response.context['form'].errors, field)

    def test_website_needs_a_solved_problem(self):
        response = self.client.post(reverse('user_edit_profile'), self.payload(website='https://example.com'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('website', response.context['form'].errors)

    def test_existing_fields_still_work(self):
        response = self.client.post(reverse('user_edit_profile'), self.payload(ace_theme='monokai'))
        self.assertEqual(response.status_code, 302)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.ace_theme, 'monokai')

    def test_admin_page_shows_new_fields(self):
        admin = create_user(username='boss2', is_superuser=True, is_staff=True)
        self.client.force_login(admin)
        response = self.client.get(reverse('admin:judge_profile_change', args=[self.user.profile.id]))
        self.assertEqual(response.status_code, 200)
        for name in ('phone', 'telegram', 'institution'):
            self.assertContains(response, 'name="%s"' % name)
        self.assertContains(response, 'Только владельцу и администраторам')
