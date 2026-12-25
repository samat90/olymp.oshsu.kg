"""Levels of accounts, the activity log, users' own AI keys, the pool of keys and the limits of generation."""
import json
import re
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from impersonate.helpers import users_impersonable

from judge.models import ActivityLog, AIKey, AIUsage, PrivateMessage, Quiz
from judge.models.tests.util import create_user
from judge.test_exams import add, make_exam, teacher
from judge.test_quiz_ai import ANSWER, SyncThread
from judge.utils import ai_pool, ai_quota, quiz_ai, roles
from judge.views import ai_keys, quiz_editor


def logged(user):
    client = Client()
    client.force_login(user)
    return client


class DeveloperAccountTests(TestCase):
    def setUp(self):
        self.developer = create_user(username='samat1', is_superuser=True, is_staff=True)
        self.boss = create_user(username='boss', is_superuser=True, is_staff=True)

    def test_levels(self):
        self.assertEqual(roles.level(self.developer), roles.DEVELOPER)
        self.assertEqual(roles.level(self.boss), roles.SUPERUSER)
        self.assertEqual(roles.level(teacher('lead')), roles.TEACHER)
        self.assertEqual(roles.level(create_user(username='kid')), roles.USER)
        # The badge on the profile is only a mark: it gives no rights.
        kid = create_user(username='badge')
        kid.profile.is_developer = True
        kid.profile.save()
        self.assertFalse(roles.is_developer(kid))

    def test_nobody_renames_demotes_or_deletes_a_developer(self):
        for change in ({'username': 'other'}, {'is_superuser': False}, {'is_staff': False}, {'is_active': False}):
            user = type(self.developer).objects.get(id=self.developer.id)
            for name, value in change.items():
                setattr(user, name, value)
            with self.assertRaises(PermissionDenied), transaction.atomic():
                user.save()
        with self.assertRaises(PermissionDenied), transaction.atomic():
            self.developer.delete()
        with self.assertRaises(PermissionDenied), transaction.atomic():
            self.developer.profile.delete()
        # Ordinary saves (a visit, a new name) still work.
        self.developer.first_name = 'Самат'
        self.developer.save()

    def test_nobody_takes_a_developers_name(self):
        self.boss.username = 'admin312'
        with self.assertRaises(PermissionDenied):
            self.boss.save()

    def test_a_superuser_cannot_touch_a_developer_in_the_admin(self):
        client = logged(self.boss)
        url = reverse('admin:auth_user_change', args=[self.developer.id])
        page = client.get(url)
        self.assertNotContains(page, 'name="username"', status_code=200)
        client.post(url, {'username': 'hacked', 'is_superuser': '', 'is_staff': ''})
        self.developer.refresh_from_db()
        self.assertEqual((self.developer.username, self.developer.is_superuser), ('samat1', True))
        self.assertEqual(client.get(reverse('admin:auth_user_password_change', args=[self.developer.id]))
                         .status_code, 403)
        self.assertEqual(client.get(reverse('admin:auth_user_delete', args=[self.developer.id])).status_code, 403)
        client.post(reverse('admin:auth_user_changelist'),
                    {'action': 'delete_selected', '_selected_action': [self.developer.id], 'post': 'yes'})
        self.assertTrue(type(self.developer).objects.filter(id=self.developer.id).exists())
        # The developer opens their own account.
        self.assertContains(logged(self.developer).get(url), 'name="username"')

    def test_only_developers_sign_in_as_somebody_else(self):
        kid = create_user(username='kid')
        url = reverse('impersonate-start', args=[kid.id])
        logged(self.boss).get(url)
        self.assertFalse(ActivityLog.objects.filter(action='enter').exists())
        boss_page = logged(self.boss).get(reverse('user_page', args=['kid']))
        self.assertNotContains(boss_page, url)
        developer = logged(self.developer)
        self.assertContains(developer.get(reverse('user_page', args=['kid'])), url)
        developer.get(url)
        row = ActivityLog.objects.get(action='enter')
        self.assertEqual((row.username, row.object_id, row.object_repr), ('samat1', str(kid.id), 'kid'))
        # A superuser's session is not switched: they are still themselves.
        client = logged(self.boss)
        client.get(url)
        self.assertEqual(client.get(reverse('user_page')).wsgi_request.user.username, 'boss')

    def test_nobody_but_a_developer_acts_as_a_developer(self):
        request = type('R', (), {'user': self.boss})()
        self.assertNotIn(self.developer, users_impersonable(request))
        self.assertIn(self.boss, users_impersonable(type('R', (), {'user': self.developer})()))

    def test_the_limited_admin_of_a_superuser(self):
        boss, developer = logged(self.boss), logged(self.developer)
        for model in ('aikey', 'privatemessage', 'miscconfig', 'activitylog', 'aiusage', 'workspacefile'):
            url = reverse('admin:judge_%s_changelist' % model)
            self.assertEqual(boss.get(url).status_code, 403, model)
            self.assertEqual(developer.get(url).status_code, 200, model)
        for model in ('course', 'problem', 'contest', 'profile'):
            self.assertEqual(boss.get(reverse('admin:judge_%s_changelist' % model)).status_code, 200, model)
        self.assertEqual(boss.get(reverse('admin_integrations')).status_code, 403)
        self.assertEqual(boss.get(reverse('admin_user_files')).status_code, 403)
        self.assertNotContains(boss.get(reverse('admin:index')), reverse('admin:judge_activitylog_changelist'))
        self.assertContains(developer.get(reverse('admin:index')), reverse('admin:judge_activitylog_changelist'))


class ActivityLogTests(TestCase):
    def test_a_teacher_creating_changing_and_deleting_is_written(self):
        lead = teacher('lead')
        client = logged(lead)
        client.get(reverse('quiz_new'))
        quiz = Quiz.objects.get(author=lead.profile)
        client.post(reverse('quiz_api_save', args=[quiz.key]), json.dumps({'title': 'Горы'}),
                    content_type='application/json')
        client.post(reverse('quiz_delete', args=[quiz.key]))
        rows = list(ActivityLog.objects.filter(model='Quiz').order_by('id').values_list('action', 'username', 'level'))
        self.assertEqual(rows, [('create', 'lead', 'teacher'), ('update', 'lead', 'teacher'),
                                ('delete', 'lead', 'teacher')])
        self.assertIn('title', ActivityLog.objects.get(action='update', model='Quiz').fields)

    def test_an_ordinary_user_is_not_written(self):
        logged(create_user(username='kid')).get(reverse('quiz_new'))
        self.assertTrue(Quiz.objects.exists())
        self.assertFalse(ActivityLog.objects.exists())

    def test_nobody_changes_or_deletes_the_log(self):
        developer = create_user(username='samat1', is_superuser=True, is_staff=True)
        logged(developer).get(reverse('quiz_new'))
        row = ActivityLog.objects.get()
        row.object_repr = 'другое'
        with self.assertRaises(PermissionError):
            row.save()
        with self.assertRaises(PermissionError):
            row.delete()
        with self.assertRaises(PermissionError):
            ActivityLog.objects.all().delete()
        with self.assertRaises(PermissionError):
            ActivityLog.objects.update(username='x')
        if connection.vendor == 'postgresql':
            with self.assertRaises(Exception), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute('DELETE FROM judge_activitylog')
        client = logged(developer)
        self.assertEqual(client.get(reverse('admin:judge_activitylog_changelist')).status_code, 200)
        self.assertEqual(client.get(reverse('admin:judge_activitylog_delete', args=[row.id])).status_code, 403)
        self.assertEqual(client.get(reverse('admin:judge_activitylog_add')).status_code, 403)
        # Deleting a user leaves their rows.
        lead = teacher('lead')
        logged(lead).get(reverse('quiz_new'))
        lead.delete()
        self.assertTrue(ActivityLog.objects.filter(username='lead').exists())

    def test_a_developer_reading_messages_is_written(self):
        developer = create_user(username='admin312', is_superuser=True, is_staff=True)
        one, two = create_user(username='one'), create_user(username='two')
        message = PrivateMessage.objects.create(sender=one.profile, recipient=two.profile, text='привет')
        logged(developer).get(reverse('admin:judge_privatemessage_change', args=[message.id]))
        row = ActivityLog.objects.get(action='view')
        self.assertEqual((row.username, row.model, row.object_id), ('admin312', 'PrivateMessage', str(message.id)))


class NoHardcodedAdminTests(TestCase):
    def test_templates_reach_the_admin_by_its_name(self):
        # The admin lives under ADMIN_URL_PREFIX on the server: a written /admin/ link is a 404 there.
        bad = []
        for path in Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            if re.search(r'''href=["']/admin/''', path.read_text(encoding='utf-8')):
                bad.append(str(path))
        self.assertEqual(bad, [])

    @override_settings(LANGUAGE_CODE='ru')
    def test_the_developer_card_holds_the_keys_and_the_limits_stay_for_developers(self):
        developer = create_user(username='samat1', is_superuser=True, is_staff=True)
        index = logged(developer).get(reverse('admin:index'))
        for name in ('admin:judge_aikey_changelist', 'admin:judge_privatemessage_changelist',
                     'admin:judge_workspacefile_changelist', 'admin_user_files', 'admin_integrations'):
            self.assertContains(index, reverse(name))
        self.assertNotContains(logged(developer).get(reverse('exam_admin')), reverse('admin:judge_aikey_add'))
        boss = create_user(username='boss', is_superuser=True, is_staff=True)
        index = logged(boss).get(reverse('admin:index'))
        self.assertNotContains(index, reverse('admin_integrations'))
        self.assertNotContains(index, reverse('admin_user_files'))
        logged(boss).post(reverse('exam_admin'), {'action': 'limit', 'limit': '999'})
        self.assertNotEqual(quiz_ai.config('TEST_AI_CHECK_LIMIT', 'test_ai_check_limit', ''), '999')


class PoolTests(TestCase):
    def setUp(self):
        self.user = create_user(username='lend')
        self.site = AIKey.objects.create(provider='gemini', key='site-key', priority=1)
        self.lent = AIKey.objects.create(provider='groq', key='lent-key', owner=self.user.profile, shared=True)
        self.custom = AIKey.objects.create(provider='custom', key='custom-key', model='m', owner=self.user.profile,
                                           shared=True, base_url='https://example.com/v1')

    def ids(self, specs):
        return [spec.id for spec in specs]

    def test_order_of_the_keys(self):
        developer = create_user(username='samat1')
        self.assertEqual(self.ids(ai_pool.for_generation(developer, developer.profile)), [self.site.id, self.lent.id])
        kid = create_user(username='kid')
        self.assertEqual(self.ids(ai_pool.for_generation(kid, kid.profile)), [self.site.id])
        self.assertEqual(self.ids(ai_pool.for_generation(self.user, self.user.profile)),
                         [self.lent.id, self.custom.id])
        # Unticking takes the key out at once.
        AIKey.objects.filter(id=self.lent.id).update(shared=False)
        self.assertEqual(self.ids(ai_pool.for_generation(developer, developer.profile)), [self.site.id])

    def test_keys_of_the_site_owner_are_the_sites(self):
        developer = create_user(username='samat1')
        mine = AIKey.objects.create(provider='openai', key='samat-key', owner=developer.profile, priority=0)
        kid = create_user(username='kid')
        self.assertEqual(self.ids(ai_pool.for_generation(kid, kid.profile)), [mine.id, self.site.id])

    def test_a_rate_limited_key_rests_and_the_next_one_answers(self):
        developer = create_user(username='samat1')
        calls = []

        def gemini(key, model, system, prompt):
            calls.append(key)
            raise quiz_ai.RateLimited(30)

        def groq(key, model, system, prompt):
            calls.append(key)
            return '{"ok": true}'
        with patch.object(quiz_ai, 'ask_gemini', gemini), patch.object(quiz_ai, 'ask_groq', groq):
            data = quiz_ai.ask('x', 0, parse=quiz_ai.parse_object,
                               specs=ai_pool.for_generation(developer, developer.profile))
        self.assertEqual(data, {'ok': True})
        self.assertEqual(calls, ['site-key', 'lent-key'])
        self.site.refresh_from_db()
        self.assertIsNotNone(self.site.blocked_until)
        # A resting key is not offered until its time is over.
        self.assertEqual(self.ids(ai_pool.for_generation(developer, developer.profile)), [self.lent.id])

    def test_a_used_up_key_waits_for_the_next_day(self):
        AIKey.objects.filter(id=self.site.id).update(daily_limit=1, used_today=1, day='2000-01-01')
        kid = create_user(username='kid')
        # A new day: the counter starts again.
        self.assertEqual(self.ids(ai_pool.for_generation(kid, kid.profile)), [self.site.id])
        AIKey.objects.filter(id=self.site.id).update(used_today=1)
        self.assertEqual(self.ids(ai_pool.for_generation(kid, kid.profile)), [])

    def test_providers_are_asked_in_their_own_format(self):
        sent = []

        def post(url, headers, body):
            sent.append((url, headers, body))
            if 'anthropic' in url:
                return {'content': [{'type': 'text', 'text': '{"a": 1}'}]}
            return {'choices': [{'message': {'content': '{"a": 1}'}}]}
        specs = [quiz_ai.Spec('anthropic', 'k1', ('model-a',), '', None)]
        with patch.object(quiz_ai, 'post', post):
            self.assertEqual(quiz_ai.ask('p', 0, parse=quiz_ai.parse_object, specs=specs), {'a': 1})
            quiz_ai.ask('p', 0, parse=quiz_ai.parse_object,
                        specs=[quiz_ai.Spec('deepseek', 'k2', ('deepseek-chat',), '', None)])
        self.assertEqual(sent[0][1]['x-api-key'], 'k1')
        self.assertEqual(sent[0][2]['system'], quiz_ai.SYSTEM)
        self.assertEqual(sent[1][0], quiz_ai.OPENAI_URLS['deepseek'])
        self.assertEqual(sent[1][1]['Authorization'], 'Bearer k2')

    def test_a_custom_address_never_reaches_the_local_network(self):
        for url in ('http://example.com/v1', 'https://127.0.0.1/v1', 'https://localhost/v1', 'https://10.0.0.5/v1',
                    'https://192.168.1.17/v1'):
            with self.assertRaises(quiz_ai.AIError, msg=url):
                quiz_ai.public_url(url)


@override_settings(QUIZ_AI_GEMINI_KEY='', QUIZ_AI_GROQ_KEY='')
class SiteOwnerChecksTests(TestCase):
    """Only samat1's learners are checked by the site's keys without a limit; admin312 follows the common rules."""

    def setUp(self):
        self.site = AIKey.objects.create(provider='gemini', key='site-key', priority=1)

    def test_tests(self):
        from judge.utils import exam_ai
        owner, other_developer = create_user(username='samat1'), create_user(username='admin312')
        self.assertIsNone(exam_ai.daily_limit(owner.profile))
        self.assertEqual(exam_ai.daily_limit(other_developer.profile), exam_ai.DEFAULT_LIMIT)
        self.assertEqual([s.id for s in ai_pool.for_checks(other_developer.profile)], [self.site.id])

    def test_courses(self):
        from judge.test_courses import make_course
        other_developer = create_user(username='admin312')
        course = make_course(other_developer, title='Курс')
        self.assertFalse(ai_pool.course_has_ai(course))
        self.assertEqual(ai_pool.for_course(course), [])
        course.teachers.add(create_user(username='samat1').profile)
        self.assertTrue(ai_pool.course_has_ai(course))
        self.assertEqual([s.id for s in ai_pool.for_course(course)], [self.site.id])


@override_settings(QUIZ_AI_GEMINI_KEY='g', LANGUAGE_CODE='ru')
class OwnKeyPageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = create_user(username='owner')
        self.client = logged(self.user)
        patcher = patch.object(ai_keys.threading, 'Thread')
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, **data):
        data.setdefault('provider', 'openai')
        data.setdefault('key', 'sk-secret-123456')
        return self.client.post(reverse('user_ai_keys'), data)

    def test_add_list_and_delete(self):
        self.add(shared='on')
        key = AIKey.objects.get()
        self.assertEqual((key.owner, key.key, key.shared, key.daily_limit), (self.user.profile, 'sk-secret-123456',
                                                                             True, None))
        page = self.client.get(reverse('user_ai_keys'))
        self.assertNotContains(page, 'sk-secret-123456')
        self.assertContains(page, '…3456')
        self.assertContains(page, 'Без лимита')
        self.client.post(reverse('user_ai_key_action', args=[key.id]), {'action': 'share'})
        key.refresh_from_db()
        self.assertFalse(key.shared)
        self.client.post(reverse('user_ai_key_action', args=[key.id]), {'action': 'delete'})
        self.assertFalse(AIKey.objects.exists())

    def test_wrong_keys_are_refused(self):
        self.add(key='short')
        self.add(provider='openrouter')                        # needs a model
        self.add(provider='custom', model='m', base_url='https://10.1.1.1/v1')
        self.add(provider='nope')
        self.assertFalse(AIKey.objects.exists())
        self.add(provider='custom', model='m', base_url='https://93.184.215.14/v1', shared='on')
        self.assertFalse(AIKey.objects.get().shared)          # a custom address is never lent

    def test_somebody_elses_key_is_out_of_reach(self):
        other = create_user(username='other')
        key = AIKey.objects.create(owner=other.profile, provider='groq', key='theirs-key-1')
        response = self.client.post(reverse('user_ai_key_action', args=[key.id]), {'action': 'delete'})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(AIKey.objects.filter(id=key.id).exists())

    def test_at_most_five(self):
        for n in range(6):
            self.add(key='sk-secret-%07d' % n)
        self.assertEqual(AIKey.objects.count(), ai_keys.MAX_KEYS)


@override_settings(QUIZ_AI_GEMINI_KEY='g', LANGUAGE_CODE='ru')
class GenerationLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.lead = teacher('lead')
        self.client = logged(self.lead)

    def generate(self, **body):
        body.setdefault('topic', 'Горы')
        with patch.object(quiz_ai, 'ask_gemini', return_value=json.dumps(ANSWER)), \
                patch.object(quiz_editor.threading, 'Thread', SyncThread):
            return self.client.post(reverse('quiz_ai_start'), json.dumps(body), content_type='application/json')

    def test_questions_for_a_test_share_the_daily_limit(self):
        exam = make_exam(self.lead, 'control')
        add(exam.pool, 'single', [('a', True), ('b', False)])
        response = self.generate(target=exam.pool.key, count=5)
        self.assertEqual(response.status_code, 200)
        status = self.client.get(response.json()['status']).json()
        self.assertEqual(status['status'], 'done')
        self.assertEqual(exam.pool.questions.count(), 6)
        self.assertEqual(list(exam.pool.questions.order_by('order').values_list('order', flat=True))[:2], [0, 1])
        self.assertEqual(Quiz.objects.filter(purpose=Quiz.QUIZ).count(), 0)
        # The day's one generation is used: neither a quiz nor more test questions.
        self.assertEqual(self.generate().status_code, 429)
        self.assertEqual(self.generate(target=exam.pool.key).status_code, 429)
        self.assertEqual(AIUsage.objects.get(profile=self.lead.profile).count, 1)

    def test_somebody_elses_test_is_refused(self):
        exam = make_exam(teacher('other'), 'control')
        self.assertEqual(self.generate(target=exam.pool.key).status_code, 404)

    def test_quizzes_without_ai_have_no_limit(self):
        Quiz.objects.bulk_create([Quiz(author=self.lead.profile, title='Q%d' % n, key='kq%04d' % n)
                                  for n in range(60)])
        before = Quiz.objects.count()
        response = self.client.get(reverse('quiz_new'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Quiz.objects.count(), before + 1)

    def test_the_editor_of_a_test_offers_generation(self):
        exam = make_exam(self.lead, 'control')
        page = self.client.get(reverse('exam_questions', args=[exam.key]))
        self.assertContains(page, 'data-qz-ai="%s"' % exam.pool.key)

    def test_an_own_key_lifts_the_limit(self):
        self.assertFalse(ai_quota.unlimited(self.lead, self.lead.profile))
        AIKey.objects.create(owner=self.lead.profile, provider='gemini', key='own-key-1')
        self.assertTrue(ai_quota.unlimited(self.lead, self.lead.profile))
        self.assertEqual([self.generate().status_code for _n in range(3)], [200, 200, 200])


class OneListOfKeysTests(TestCase):
    def setUp(self):
        from judge.test_signin import SecretsMixin
        SecretsMixin.setUp(self)
        self.developer = create_user(username='samat1', is_superuser=True, is_staff=True)

    def move(self):
        from importlib import import_module
        from django.apps import apps
        import_module('judge.migrations.0261_ai_keys_one_list').move_file_keys(apps, None)

    @override_settings(QUIZ_AI_GEMINI_KEY='gemini-old-1', QUIZ_AI_GEMINI_MODEL='gemini-x', QUIZ_AI_GROQ_KEY=None)
    def test_the_saved_keys_move_into_the_list(self):
        from judge.utils import site_secrets
        site_secrets.save({'ai_groq_key': 'groq-old-1', 'ai_proxy': 'http://proxy:1', 'email_host': 'mail'})
        self.assertEqual([spec.provider for spec in quiz_ai.file_specs()], ['gemini', 'groq'])
        self.move()
        self.move()   # twice changes nothing
        keys = {key.provider: key for key in AIKey.objects.all()}
        self.assertEqual(sorted(keys), ['gemini', 'groq'])
        self.assertEqual((keys['gemini'].key, keys['gemini'].model, keys['gemini'].owner), ('gemini-old-1', 'gemini-x',
                                                                                            self.developer.profile))
        self.assertEqual((keys['groq'].key, keys['groq'].priority), ('groq-old-1', 0))
        self.assertEqual(site_secrets.load(), {'ai_proxy': 'http://proxy:1', 'email_host': 'mail'})
        # The key of the settings is in the list now, so it is not tried twice.
        self.assertEqual(quiz_ai.file_specs(), [])
        self.assertEqual([spec.id for spec in ai_pool.site_specs()], [keys['gemini'].id, keys['groq'].id])

    def test_a_key_switched_off_for_generation_still_checks(self):
        key = AIKey.objects.create(provider='gemini', key='site-key', for_generation=False)
        self.assertEqual(ai_pool.for_generation(self.developer, self.developer.profile), [])
        self.assertEqual([spec.id for spec in ai_pool.for_checks(self.developer.profile)], [key.id])
        AIKey.objects.filter(id=key.id).update(for_generation=True, for_checks=False)
        self.assertEqual(ai_pool.for_checks(self.developer.profile), [])
        self.assertEqual([spec.id for spec in ai_pool.for_generation(self.developer, self.developer.profile)],
                         [key.id])

    def test_the_list_shows_who_added_a_key_and_only_its_end(self):
        lender = create_user(username='lender')
        AIKey.objects.create(provider='deepseek', key='sk-secret-tail9', owner=lender.profile, shared=True)
        page = logged(self.developer).get(reverse('admin:judge_aikey_changelist'))
        self.assertContains(page, 'lender')
        self.assertContains(page, '…ail9')
        self.assertNotContains(page, 'sk-secret')

    def test_developer_tables_are_only_in_the_developer_block(self):
        from django.contrib import admin
        from django.test import RequestFactory
        request = RequestFactory().get('/')
        request.user = self.developer
        blocks = {str(app['name']): [m['object_name'] for m in app['models']]
                  for app in admin.site.get_app_list(request)}
        self.assertIn('AIKey', blocks['Разработчик'])
        self.assertIn('PrivateMessage', blocks['Разработчик'])
        for name, models in blocks.items():
            if name != 'Разработчик':
                hidden = {'AIKey', 'PrivateMessage', 'WorkspaceFile', 'MiscConfig', 'ActivityLog'}
                self.assertFalse(hidden & set(models), name)
        boss = create_user(username='boss', is_superuser=True, is_staff=True)
        request.user = boss
        self.assertNotIn('Разработчик', {str(app['name']) for app in admin.site.get_app_list(request)})
