"""«Проекты»: signatures shared with the agent, rights, quotas, limits and names (judge.utils.hosting)."""
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings

from judge.models import HostedProject, HostingQuota, Language, Profile
from judge.utils.hosting import config, protocol, rules

# The same example is in hosting/agent/tests/test_protocol.py: both sides must sign alike.
EXAMPLE_KEY = 'k' * 64
EXAMPLE_TIME = 1767000000000
EXAMPLE_PATH = '/projects/agent/sync'
EXAMPLE_BODY = b'{"events": []}'
EXAMPLE_SIGN = 'c86bdd6def9f6e3f1458de0974a220b2125f5214d0949f69865f33745652a8d9'
EXAMPLE_FINGERPRINT = '2519b49bcf69feac'


def make_profile(username, teacher=False):
    user = User.objects.create_user(username, '%s@example.invalid' % username, 'x')
    return Profile.objects.create(user=user, language=Language.get_default_language(), is_teacher=teacher)


class ProtocolTest(TestCase):
    def test_example_signature(self):
        self.assertEqual(protocol.sign(EXAMPLE_KEY, EXAMPLE_TIME, EXAMPLE_PATH, EXAMPLE_BODY), EXAMPLE_SIGN)
        self.assertEqual(protocol.sign(EXAMPLE_KEY, str(EXAMPLE_TIME), EXAMPLE_PATH, EXAMPLE_BODY), EXAMPLE_SIGN)
        self.assertEqual(protocol.fingerprint(EXAMPLE_KEY), EXAMPLE_FINGERPRINT)

    def test_verify(self):
        self.assertTrue(protocol.verify(EXAMPLE_KEY, EXAMPLE_TIME, EXAMPLE_PATH, EXAMPLE_BODY, EXAMPLE_SIGN))
        self.assertFalse(protocol.verify(EXAMPLE_KEY, EXAMPLE_TIME + 1, EXAMPLE_PATH, EXAMPLE_BODY, EXAMPLE_SIGN))
        self.assertFalse(protocol.verify(EXAMPLE_KEY, EXAMPLE_TIME, EXAMPLE_PATH, b'{}', EXAMPLE_SIGN))
        self.assertFalse(protocol.verify('', EXAMPLE_TIME, EXAMPLE_PATH, EXAMPLE_BODY, EXAMPLE_SIGN))
        self.assertFalse(protocol.verify(EXAMPLE_KEY, EXAMPLE_TIME, EXAMPLE_PATH, EXAMPLE_BODY, ''))

    def test_fresh(self):
        now = 2_000_000_000_000
        self.assertTrue(protocol.fresh(now, now - 10, now))
        self.assertFalse(protocol.fresh(now, now, now))            # replayed
        self.assertFalse(protocol.fresh(now - protocol.SKEW_MS - 1, 0, now))
        self.assertFalse(protocol.fresh('nope', 0, now))


@override_settings(OLYMP_DEVELOPERS=('boss',))
class RulesTest(TestCase):
    def setUp(self):
        config.forget()
        self.boss = make_profile('boss')
        self.student = make_profile('student')
        self.teacher = make_profile('teach', teacher=True)

    def project(self, owner, slug, **kw):
        return HostedProject.objects.create(owner=owner, name=slug, slug=slug, **kw)

    def test_quotas(self):
        self.assertIsNone(rules.project_quota(self.boss))
        self.assertEqual(rules.project_quota(self.student), 1)
        self.assertIsNone(rules.can_create(self.student))
        self.project(self.student, 'one')
        self.assertIn('1', rules.can_create(self.student))
        HostingQuota.objects.create(profile=self.student, projects=5)
        self.assertIsNone(rules.can_create(self.student))
        for n in range(5):
            self.project(self.boss, 'b%d' % n)
        self.assertIsNone(rules.can_create(self.boss))

    def test_blocked(self):
        HostingQuota.objects.create(profile=self.student, blocked=True)
        self.assertTrue(rules.can_create(self.student))
        p = self.project(self.student, 'x')
        self.assertFalse(rules.can_manage(self.student.user, p))
        self.assertTrue(rules.can_view(self.student.user, p))

    def test_limits(self):
        p = self.project(self.student, 'x')
        self.assertEqual(rules.limits(p), {'memory_mb': 512, 'cpus': 0.5, 'disk_mb': 1024})
        HostingQuota.objects.create(profile=self.student, memory_mb=1024)
        self.assertEqual(rules.limits(p)['memory_mb'], 1024)
        p.cpus = 1.0
        self.assertEqual(rules.limits(p)['cpus'], 1.0)
        app = self.project(self.student, 'y', kind=HostedProject.APP)
        HostingQuota.objects.filter(profile=self.student).update(memory_mb=None)
        self.assertEqual(rules.limits(app)['memory_mb'], 96)
        self.assertEqual(rules.limits(self.project(self.boss, 'z')), {'memory_mb': None, 'cpus': None, 'disk_mb': None})
        self.assertTrue(rules.default_always_on(self.boss))
        self.assertFalse(rules.default_always_on(self.student))

    def test_rights(self):
        p = self.project(self.student, 'x')
        self.assertTrue(rules.can_manage(self.boss.user, p))
        self.assertTrue(rules.can_admin(self.boss.user))
        self.assertFalse(rules.can_admin(self.student.user))
        self.assertFalse(rules.can_view(self.teacher.user, p))
        self.assertFalse(rules.can_restart(self.teacher.user, p))

    def test_slug(self):
        self.assertEqual(rules.check_slug(' MyApp '), 'myapp')
        for bad in ('', '-a', 'a-', 'a_b', 'www', 'a--b', 'x' * 41, 'кир'):
            with self.assertRaises(rules.HostingError):
                rules.check_slug(bad)
        p = self.project(self.student, 'taken')
        with self.assertRaises(rules.HostingError):
            rules.check_slug('taken')
        self.assertEqual(rules.check_slug('taken', exclude_id=p.id), 'taken')
        self.assertEqual(rules.suggest_slug(self.student, 'Shop'), 'student-shop')
        self.project(self.student, 'student-shop')
        self.assertEqual(rules.suggest_slug(self.student, 'Shop'), 'student-shop-2')

    def test_env_and_domain(self):
        self.assertEqual(rules.check_env_key('SECRET_KEY'), 'SECRET_KEY')
        for bad in ('1A', 'A-B', 'PORT', 'database_url', 'OLYMP_X'):
            with self.assertRaises(rules.HostingError):
                rules.check_env_key(bad)
        self.assertEqual(rules.check_domain('https://Shop.Example.com/'), 'shop.example.com')
        with self.assertRaises(rules.HostingError):
            rules.check_domain('localhost')

    def test_hosts(self):
        p = self.project(self.student, 'shop')
        self.assertEqual(config.project_url(p), 'https://shop.oshsu.xyz/')
        self.assertEqual(config.project_hosts(p), ['shop.oshsu.xyz'])
        cfg = config.get_config()
        cfg.old_domain = 'old.xyz'
        cfg.save()
        config.forget()
        p.domains.create(domain='shop.example.com')
        self.assertEqual(config.project_hosts(p), ['shop.oshsu.xyz', 'shop.old.xyz', 'shop.example.com'])


class HintsTest(SimpleTestCase):
    def test_agent_reasons_in_the_learners_language(self):
        from django.utils import translation
        from judge.utils.hosting.hints import error_text
        with translation.override('ru'):
            self.assertEqual(error_text('build failed'), 'Сборка не удалась')
            self.assertEqual(error_text('index.html not found'), 'Не найден index.html')
            self.assertIn('Flask', error_text('Flask application not found (for example app = Flask(__name__))'))
            self.assertIn('8080', error_text('the application did not start: no answer on port 8080'))
            self.assertEqual(error_text('clone: repository moved'), 'clone: repository moved')
            self.assertEqual(error_text(''), '')

    def test_known_causes(self):
        from django.utils import translation
        from judge.utils.hosting.hints import hint
        with translation.override('ru'):
            self.assertIn('postgresql://', hint("sqlalchemy.exc.NoSuchModuleError: Can't load plugin: "
                                                'sqlalchemy.dialects:postgres'))
            self.assertIn('psycopg2-binary', hint("ModuleNotFoundError: No module named 'psycopg2'"))
            self.assertIn('flask_login', hint("ModuleNotFoundError: No module named 'flask_login.utils'"))
            self.assertIn('express', hint("Error: Cannot find module 'express'"))
            self.assertIn('5000', hint('', 'the application did not start: no answer on port 5000'))
            self.assertIn('./app.jsx', hint('error during build:\nCould not resolve "./app.jsx" from "src/main.jsx"'))
            self.assertIn('регистр', hint("Module not found: Error: Can't resolve './Header' in '/app/src'"))
            self.assertEqual(hint('all good', ''), '')
            self.assertEqual(hint('', ''), '')
