"""The interface follows the language of the site: every Russian string in templates has an English and a Kyrgyz
translation, and pages show no Russian controls in English or Kyrgyz. Materials keep their own language."""
import ast
import glob
import os
import re
from datetime import datetime, timezone

from babel.messages.pofile import read_po
from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from django.utils.dateformat import format as date_format
from django.utils.translation import trans_real

from judge.models.tests.util import create_user
from judge.utils import olympiads
from judge.utils.event_detail import event_detail
from judge.utils.problem_import import read_upload
from judge.utils.quiz_i18n import JS_STRINGS

CYRILLIC = re.compile('[а-яА-ЯёЁ]')
GETTEXT = {'_', '_l', 'gettext', 'gettext_lazy', 'gettext_noop'}
TEMPLATE_STRING = re.compile(r"""_\(\s*'((?:[^'\\]|\\.)*)'\s*\)|_\(\s*"((?:[^"\\]|\\.)*)"\s*\)""")


# As on the server: Russian is the default language.
AS_ON_SERVER = override_settings(LANGUAGE_CODE='ru')


class CatalogsAsOnServer:
    """Builds the catalogs again with Russian as the default, as on the server. A catalog cached while another
    default language was set would fall back to that language instead of the Russian original."""
    def setUp(self):
        super().setUp()
        trans_real._translations = {}


def client_in(language):
    client = Client(HTTP_ACCEPT_LANGUAGE=language)
    client.cookies['django_language'] = language
    return client


def catalog(language):
    with open(os.path.join(settings.BASE_DIR, 'locale', language, 'LC_MESSAGES', 'django.po'), 'rb') as f:
        return read_po(f)


@AS_ON_SERVER
class CatalogTest(CatalogsAsOnServer, SimpleTestCase):
    def test_every_russian_template_string_is_translated(self):
        strings = set()
        for path in glob.glob(os.path.join(settings.BASE_DIR, 'templates', '**', '*.html'), recursive=True):
            with open(path, encoding='utf-8') as f:
                for match in TEMPLATE_STRING.finditer(f.read()):
                    text = match.group(1) if match.group(1) is not None else match.group(2)
                    if CYRILLIC.search(text):
                        strings.add(text.replace("\\'", "'"))
        self.assertGreater(len(strings), 1000)
        for language in ('en', 'ky'):
            messages = catalog(language)
            missing = sorted(s for s in strings if not (messages.get(s) and messages.get(s).string))
            self.assertEqual(missing, [], language)

    def test_every_russian_python_message_is_translated(self):
        strings = set()
        for path in glob.glob(os.path.join(settings.BASE_DIR, 'judge', '**', '*.py'), recursive=True):
            if os.sep + 'migrations' + os.sep in path or os.sep + 'tests' + os.sep in path or \
                    os.path.basename(path).startswith('test'):
                continue
            with open(path, encoding='utf-8') as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                name = getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)
                text = node.args[0].value if isinstance(node.args[0], ast.Constant) else None
                if name in GETTEXT and isinstance(text, str) and CYRILLIC.search(text):
                    strings.add(text)
        self.assertGreater(len(strings), 500)
        for language in ('en', 'ky'):
            messages = catalog(language)
            missing = sorted(s for s in strings if not (messages.get(s) and messages.get(s).string))
            self.assertEqual(missing, [], language)

    def test_anticheat_notes_follow_the_language(self):
        with translation.override('en'):
            self.assertEqual(event_detail('отсутствовал 45 с'), 'away for 45 s')
            self.assertEqual(event_detail('вставлено 120 символов'), '120 characters pasted')
            self.assertEqual(event_detail('другое'), 'другое')
        with translation.override('ru'):
            self.assertEqual(event_detail('отсутствовал 45 с'), 'отсутствовал 45 с')

    def test_problem_import_warnings_follow_the_language(self):
        with translation.override('en'):
            parsed = read_upload('task.md', 'Условие без названия'.encode(), None)
        self.assertIn('No tests found.', parsed.warnings)

    def test_quiz_avatar_names_are_translated(self):
        for name in ('Кот', 'Робот', 'Осьминог'):
            self.assertIn(name, JS_STRINGS)
        for language in ('en', 'ky'):
            messages = catalog(language)
            self.assertTrue(messages.get('Осьминог').string, language)

    def test_olympiad_dates_follow_the_language(self):
        moment = datetime(2027, 1, 14, 12, 0, tzinfo=timezone.utc)
        expected = {'ru': '14 января, 18:00', 'en': 'January 14, 18:00'}
        for language, text in expected.items():
            with translation.override(language):
                self.assertEqual(olympiads.page_date_label(moment), text)
        with translation.override('ky'):
            self.assertNotIn('января', olympiads.page_date_label(moment))

    def test_kyrgyz_dates_have_lowercase_months(self):
        with translation.override('ky'):
            text = date_format(datetime(2026, 4, 28, 3, 0), translation.gettext('N j, Y, g:i a'))
        self.assertEqual(text, '28-апрель 2026, 3:00')


@AS_ON_SERVER
class InterfacePagesTest(CatalogsAsOnServer, TestCase):
    def test_problem_filters(self):
        words = {'en': ('Filters', 'any of the selected', 'all selected'),
                 'ky': ('Чыпкалар', 'тандалгандардын бири', 'бардык тандалгандар')}
        for language, expected in words.items():
            html = client_in(language).get('/problems/').content.decode()
            for text in expected:
                self.assertIn(text, html)
            for text in ('Фильтры', 'любая из выбранных', 'все выбранные'):
                self.assertNotIn(text, html, language)

    def test_about_page_and_footer(self):
        html = client_in('en').get('/about/').content.decode()
        self.assertIn('About the platform', html)
        self.assertIn('OshSU · IMPEIT · ISP Department', html)
        self.assertNotIn('Кафедра ИСП', html)
        html = client_in('ky').get('/about/').content.decode()
        self.assertIn('Платформа тууралуу', html)
        self.assertIn('МСП кафедрасы', html)

    @override_settings(SITE_LONG_NAME='OshSU Olymp — Олимпиады по программированию ОшГУ')
    def test_tab_title_follows_the_language(self):
        html = client_in('en').get('/about/').content.decode()
        self.assertIn('OshSU Olymp — OshSU programming contests', html)
        self.assertNotIn('Олимпиады по программированию', html)
        html = client_in('ky').get('/about/').content.decode()
        self.assertIn('программалоо боюнча мелдештери', html)
        html = client_in('ru').get('/about/').content.decode()
        self.assertIn('Олимпиады по программированию ОшГУ', html)

    def test_admin_follows_the_language(self):
        admin = create_user(username='boss', is_superuser=True, is_staff=True)
        words = {'en': ('Site administration', 'Learning'), 'ky': ('Сайтты башкаруу', 'Окуу')}
        for language, expected in words.items():
            client = client_in(language)
            client.force_login(admin)
            html = client.get(reverse('admin:index')).content.decode()
            for text in expected:
                self.assertIn(text, html, language)
            self.assertNotIn('Администрирование сайта', html, language)

    def test_every_admin_list_opens_in_english(self):
        from django.contrib import admin as django_admin
        admin = create_user(username='chief', is_superuser=True, is_staff=True)
        client = client_in('en')
        client.force_login(admin)
        for model in django_admin.site._registry:
            url = reverse('admin:%s_%s_changelist' % (model._meta.app_label, model._meta.model_name))
            response = client.get(url, follow=True)   # a single-row model goes straight to its page
            self.assertEqual(response.status_code, 200, url)

    def test_admin_menu_and_page_title(self):
        admin = create_user(username='head', is_superuser=True, is_staff=True)
        words = {'en': ('Dashboard', 'Site administration'), 'ky': ('Башкаруу панели', 'Сайтты башкаруу'),
                 'ru': ('Панель управления', 'Администрирование сайта')}
        for language, expected in words.items():
            client = client_in(language)
            client.force_login(admin)
            html = client.get(reverse('admin:judge_problem_changelist')).content.decode()
            for text in expected:
                self.assertIn(text, html, language)
            self.assertNotIn('DMOJ Admin', html, language)
            if language != 'en':
                self.assertNotIn('>Dashboard<', html, language)

    def test_permissions_follow_the_language(self):
        from django.contrib.auth.models import Permission
        perm = Permission.objects.get(codename='add_notification')
        names = {'en': 'Can add', 'ky': 'Кошуу:', 'ru': 'Добавление:'}
        for language, text in names.items():
            with translation.override(language):
                self.assertIn(text, str(perm), language)
        hidden = Permission.objects.get(codename='see_private_problem')
        with translation.override('ky'):
            self.assertNotIn('See hidden', str(hidden))
        visibility = Permission.objects.get(codename='change_public_visibility')
        cases = Permission.objects.get(codename='add_problemtestcase')
        with translation.override('en'):
            self.assertIn('Contests and problems', str(visibility))
            self.assertIn('Change problem visibility', str(visibility))
        with translation.override('ky'):
            self.assertIn('Мелдештер жана маселелер', str(visibility))
            self.assertNotIn('is_public', str(visibility))
            self.assertIn('маселенин тести', str(cases))

    def test_rights_of_removed_models_are_hidden(self):
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType
        gone = ContentType.objects.create(app_label='judge', model='ortattempt')
        Permission.objects.create(content_type=gone, codename='add_ortattempt', name='Can add ORT attempt')
        admin = create_user(username='lead', is_superuser=True, is_staff=True)
        client = client_in('en')
        client.force_login(admin)
        for url in (reverse('admin:auth_group_add'), reverse('admin:auth_user_change', args=[admin.pk])):
            html = client.get(url).content.decode()
            self.assertIn('Change problem visibility', html, url)
            self.assertNotIn('ORT attempt', html, url)

    def test_third_party_admin_sections(self):
        from django.apps import apps
        admin = create_user(username='lead', is_superuser=True, is_staff=True)
        client = client_in('ru')
        client.force_login(admin)
        html = client.get(reverse('admin:index')).content.decode()
        if apps.is_installed('social_django'):
            self.assertIn('Вход через соцсети', html)
            self.assertNotIn('Python Social Auth', html)
        if apps.is_installed('impersonate'):
            self.assertNotIn('Impersonation logs', html)


@AS_ON_SERVER
class KyrgyzCatalogTest(CatalogsAsOnServer, SimpleTestCase):
    def test_everything_russian_has_kyrgyz(self):
        """A string with no Kyrgyz version falls back to Russian on Kyrgyz pages."""
        for domain in ('django', 'djangojs'):
            files = {}
            for language in ('ru', 'ky'):
                path = os.path.join(settings.BASE_DIR, 'locale', language, 'LC_MESSAGES', domain + '.po')
                with open(path, 'rb') as f:
                    files[language] = read_po(f)
            missing = []
            for message in files['ru']:
                text = message.string if isinstance(message.string, str) else message.string[0]
                if not message.id or not text:
                    continue
                kyrgyz = files['ky'].get(message.id, context=message.context)
                if kyrgyz is None or not (kyrgyz.string if isinstance(kyrgyz.string, str) else kyrgyz.string[0]):
                    missing.append(message.id)
            self.assertEqual(missing, [], domain)
