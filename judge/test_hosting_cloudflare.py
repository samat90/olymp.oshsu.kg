"""«Проекты»: the tunnel's routes and DNS records in Cloudflare (judge/utils/hosting/cloudflare.py), fake API."""
import datetime
import os
import shutil
import tempfile
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from judge.models import HostedDomain, HostedProject, HostingConfig, Language, Profile
from judge.utils.hosting import cloudflare, config

ACCOUNT = 'a' * 32
TUNNEL = '11111111-2222-3333-4444-555555555555'
TARGET = TUNNEL + '.cfargotunnel.com'
SERVICE = 'http://localhost:80'


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self.data


def ok(result, **extra):
    return Reply(dict({'success': True, 'errors': [], 'result': result}, **extra))


class FakeCloudflare:
    """Zones, DNS records and one tunnel's configuration kept in memory, answered like the API."""

    def __init__(self):
        self.zones = [
            {'id': 'z1', 'name': 'oshsu.xyz', 'account': {'id': ACCOUNT}},
            {'id': 'z2', 'name': 'example.kg', 'account': {'id': ACCOUNT}},
            {'id': 'z3', 'name': 'shop.example.kg', 'account': {'id': ACCOUNT}},
        ]
        self.records = {'z1': [], 'z2': [], 'z3': []}
        self.ingress = [
            {'hostname': 'ssh.other-zone.kg', 'service': 'ssh://localhost:22'},
            {'hostname': 'oshsu.xyz', 'service': SERVICE},
            {'hostname': '*.oshsu.xyz', 'service': SERVICE},
            {'service': 'http_status:404'},
        ]
        self.tunnel_extra = {'warp-routing': {'enabled': False}}
        self.calls = []
        self.next_id = 1
        self.verify = 'active'
        self.fail = None

    def __call__(self, method, url, params=None, json=None, timeout=None, headers=None):
        assert url.startswith(cloudflare.API)
        assert headers['Authorization'] == 'Bearer tok'
        assert timeout
        path = url[len(cloudflare.API):]
        self.calls.append((method, path, params, json))
        if self.fail:
            return self.fail
        parts = path.strip('/').split('/')
        if path == '/user/tokens/verify':
            return ok({'status': self.verify})
        if path == '/zones':
            page = params['page']
            size = params['per_page']
            return ok(self.zones[(page - 1) * size:page * size],
                      result_info={'total_pages': (len(self.zones) + size - 1) // size})
        if parts[0] == 'accounts' and parts[2] == 'cfd_tunnel' and len(parts) == 3:
            found = [{'id': TUNNEL, 'name': 'projects'}] if params.get('name') == 'projects' else []
            return ok(found)
        if parts[0] == 'accounts' and parts[-1] == 'configurations':
            assert parts[3] == TUNNEL
            if method == 'GET':
                return ok({'tunnel_id': TUNNEL, 'config': dict(self.tunnel_extra, ingress=self.ingress)})
            self.ingress = json['config']['ingress']
            self.tunnel_extra = {k: v for k, v in json['config'].items() if k != 'ingress'}
            return ok({})
        if parts[0] == 'zones' and parts[2] == 'dns_records':
            zone = self.records[parts[1]]
            if method == 'GET':
                return ok([r for r in zone if r['name'] == params['name']] + [{'name': 'unrelated', 'type': 'A'}])
            if method == 'POST':
                record = dict(json, id='r%d' % self.next_id)
                self.next_id += 1
                zone.append(record)
                return ok(record)
            record = next(r for r in zone if r['id'] == parts[3])
            if method == 'PUT':
                record.update(json)
                return ok(record)
            zone.remove(record)
            return ok({'id': record['id']})
        raise AssertionError('unexpected call %s %s' % (method, path))

    def writes(self):
        return [(m, p) for m, p, _params, _json in self.calls if m != 'GET']


@override_settings(OLYMP_DEVELOPERS=('boss',), LANGUAGE_CODE='ru')
class CloudflareCase(TestCase):
    def setUp(self):
        cache.clear()
        config.forget()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        override = override_settings(OLYMP_SECRETS_FILE=os.path.join(folder, 'secrets.json'))
        override.enable()
        self.addCleanup(override.disable)
        config.set_secrets({config.CLOUDFLARE_TOKEN: 'tok'})
        config.get_config()
        self.api = FakeCloudflare()
        patcher = mock.patch.object(cloudflare.requests, 'request', side_effect=self.api)
        patcher.start()
        self.addCleanup(patcher.stop)
        user = User.objects.create_user('stud', 'stud@example.invalid', 'x')
        self.owner = Profile.objects.create(user=user, language=Language.get_default_language())

    def project(self, slug='app'):
        return HostedProject.objects.create(owner=self.owner, name=slug, slug=slug)


class MergeTest(CloudflareCase):
    def test_merge_keeps_other_rules_and_ends_with_404(self):
        current = [
            {'hostname': 'ssh.other-zone.kg', 'service': 'ssh://localhost:22'},
            {'hostname': 'gone.org', 'service': SERVICE},
            {'hostname': 'oshsu.xyz', 'service': 'http://elsewhere:9000'},
            {'service': 'http_status:404'},
            'junk',
        ]
        merged = cloudflare.merge_ingress(current, ['new.kg', '*.new.kg', 'oshsu.xyz'], SERVICE)
        self.assertEqual(merged, [
            {'hostname': 'ssh.other-zone.kg', 'service': 'ssh://localhost:22'},
            {'hostname': 'new.kg', 'service': SERVICE},
            {'hostname': '*.new.kg', 'service': SERVICE},
            {'hostname': 'oshsu.xyz', 'service': SERVICE},
            {'service': 'http_status:404'},
        ])
        self.assertEqual(cloudflare.merge_ingress(None, [], SERVICE), [{'service': 'http_status:404'}])

    def test_wanted_hosts(self):
        row = config.get_config()
        row.old_domain = 'old.kg'
        row.old_domain_until = timezone.now() + datetime.timedelta(days=3)
        HostedDomain.objects.create(project=self.project(), domain='shop.example.kg')
        self.assertEqual(cloudflare.wanted_hosts(row),
                         ['oshsu.xyz', '*.oshsu.xyz', 'old.kg', '*.old.kg', 'shop.example.kg'])
        row.old_domain_until = timezone.now() - datetime.timedelta(days=1)
        self.assertEqual(cloudflare.wanted_hosts(row), ['oshsu.xyz', '*.oshsu.xyz', 'shop.example.kg'])

    def test_zone_match_is_the_longest(self):
        client = cloudflare.Client()
        self.assertEqual(client.zone_for('a.shop.example.kg')['id'], 'z3')
        self.assertEqual(client.zone_for('shop.example.kg')['id'], 'z3')
        self.assertEqual(client.zone_for('www.example.kg')['id'], 'z2')
        self.assertEqual(client.zone_for('*.oshsu.xyz')['id'], 'z1')
        self.assertIsNone(client.zone_for('example.kg.evil.com'))
        self.assertIsNone(client.zone_for('xexample.kg'))
        client.zone_for('oshsu.xyz')
        self.assertEqual(len([c for c in self.api.calls if c[1] == '/zones']), 1)    # read once

    def test_zone_pages(self):
        self.api.zones += [{'id': 'z%d' % n, 'name': 'zone%d.kg' % n, 'account': {'id': ACCOUNT}} for n in range(60)]
        client = cloudflare.Client()
        self.assertEqual(client.zone_for('zone59.kg')['id'], 'z59')
        self.assertEqual(len(client.zones()), 63)


class SyncTest(CloudflareCase):
    def test_sync_finds_ids_routes_and_creates_records(self):
        HostedDomain.objects.create(project=self.project(), domain='shop.example.kg')
        HostedDomain.objects.create(project=self.project('b'), domain='foreign.net')
        row = config.get_config()
        lines = cloudflare.sync_domain(row)
        saved = HostingConfig.objects.get(pk=1)
        self.assertEqual((saved.cf_account_id, saved.cf_tunnel_id), (ACCOUNT, TUNNEL))
        self.assertEqual(self.api.ingress, [
            {'hostname': 'ssh.other-zone.kg', 'service': 'ssh://localhost:22'},
            {'hostname': 'oshsu.xyz', 'service': SERVICE},
            {'hostname': '*.oshsu.xyz', 'service': SERVICE},
            {'hostname': 'foreign.net', 'service': SERVICE},
            {'hostname': 'shop.example.kg', 'service': SERVICE},
            {'service': 'http_status:404'},
        ])
        self.assertEqual(self.api.tunnel_extra, {'warp-routing': {'enabled': False}})
        names = {r['name']: r for r in self.api.records['z1']}
        self.assertEqual(set(names), {'oshsu.xyz', '*.oshsu.xyz'})
        for record in names.values():
            self.assertEqual((record['type'], record['content'], record['proxied']), ('CNAME', TARGET, True))
        self.assertEqual([r['name'] for r in self.api.records['z3']], ['shop.example.kg'])
        self.assertEqual(self.api.records['z2'], [])
        text = '\n'.join(lines)
        self.assertIn('Маршруты туннеля обновлены', text)
        self.assertIn('oshsu.xyz: запись создана', text)
        self.assertIn('foreign.net: зоны нет в аккаунте', text)
        self.assertIn(TARGET, text)
        # Nothing to change the second time.
        self.api.calls = []
        lines = cloudflare.sync_domain(config.get_config())
        self.assertEqual(self.api.writes(), [])
        self.assertIn('Маршруты туннеля в порядке', lines)
        self.assertIn('oshsu.xyz: запись в порядке', lines)
        self.assertFalse(any('/cfd_tunnel?' in c[1] or c[1].endswith('/cfd_tunnel') for c in self.api.calls))

    def test_domain_change_updates_records_and_drops_old_routes(self):
        self.api.records['z2'].append({'id': 'old', 'type': 'CNAME', 'name': 'example.kg', 'content': 'x.example.net',
                                       'proxied': False})
        self.api.records['z2'].append({'id': 'mail', 'type': 'MX', 'name': 'example.kg', 'content': 'mx.example.net'})
        HostingConfig.objects.filter(pk=1).update(domain='example.kg', old_domain='oshsu.xyz', cf_account_id=ACCOUNT,
                                                  cf_tunnel_id=TUNNEL,
                                                  old_domain_until=timezone.now() - datetime.timedelta(days=1))
        config.forget()
        lines = cloudflare.sync_domain(config.get_config())
        self.assertEqual([r.get('hostname') for r in self.api.ingress],
                         ['ssh.other-zone.kg', 'example.kg', '*.example.kg', None])
        record = next(r for r in self.api.records['z2'] if r['id'] == 'old')
        self.assertEqual((record['content'], record['proxied']), (TARGET, True))
        self.assertTrue(any(r['type'] == 'MX' for r in self.api.records['z2']))
        self.assertIn('example.kg: запись изменена', lines)

    def test_a_record_conflict_is_reported(self):
        self.api.records['z1'].append({'id': 'a', 'type': 'A', 'name': 'oshsu.xyz', 'content': '1.2.3.4'})
        lines = cloudflare.sync_domain(config.get_config())
        self.assertTrue(any('oshsu.xyz: мешают записи A/AAAA' in line for line in lines))
        self.assertEqual(self.api.records['z1'][0]['content'], '1.2.3.4')

    def test_errors(self):
        self.api.fail = Reply({'success': False, 'errors': [{'code': 10000, 'message': 'Authentication error'}]}, 403)
        with self.assertRaisesRegex(cloudflare.CloudflareError, 'Authentication error'):
            cloudflare.sync_domain(config.get_config())
        self.api.fail = Reply(ValueError('html'), 502)
        with self.assertRaisesRegex(cloudflare.CloudflareError, '502'):
            cloudflare.sync_domain(config.get_config())
        with mock.patch.object(cloudflare.requests, 'request', side_effect=requests.ConnectionError()):
            with self.assertRaisesRegex(cloudflare.CloudflareError, 'не отвечает'):
                cloudflare.sync_domain(config.get_config())
        config.set_secrets({config.CLOUDFLARE_TOKEN: ''})
        self.assertFalse(cloudflare.configured())
        with self.assertRaisesRegex(cloudflare.CloudflareError, 'не задан'):
            cloudflare.sync_domain(config.get_config())

    def test_missing_zone_or_tunnel(self):
        HostingConfig.objects.filter(pk=1).update(domain='nowhere.org')
        config.forget()
        with self.assertRaisesRegex(cloudflare.CloudflareError, 'nowhere.org'):
            cloudflare.sync_domain(config.get_config())
        HostingConfig.objects.filter(pk=1).update(domain='oshsu.xyz', cf_tunnel_name='other')
        config.forget()
        with self.assertRaisesRegex(cloudflare.CloudflareError, 'other'):
            cloudflare.sync_domain(config.get_config())


class CustomDomainTest(CloudflareCase):
    def test_add_and_remove(self):
        project = self.project()
        HostedDomain.objects.create(project=project, domain='shop.example.kg')
        self.assertEqual(cloudflare.add_custom_domain('shop.example.kg'), 'ok')
        self.assertIn({'hostname': 'shop.example.kg', 'service': SERVICE}, self.api.ingress)
        self.assertEqual(self.api.records['z3'][0]['content'], TARGET)
        HostedDomain.objects.create(project=project, domain='foreign.net')
        self.assertEqual(cloudflare.add_custom_domain('foreign.net'), 'manual: CNAME → %s' % TARGET)
        self.assertIn({'hostname': 'foreign.net', 'service': SERVICE}, self.api.ingress)
        self.api.records['z3'].append({'id': 'keep', 'type': 'CNAME', 'name': 'shop.example.kg',
                                       'content': 'other.example.net'})
        HostedDomain.objects.filter(domain='shop.example.kg').delete()
        self.assertEqual(cloudflare.remove_custom_domain('shop.example.kg'), 'ok')
        self.assertNotIn('shop.example.kg', [r.get('hostname') for r in self.api.ingress])
        self.assertEqual([r['id'] for r in self.api.records['z3']], ['keep'])

    def test_failure_text(self):
        self.api.fail = Reply({'success': False, 'errors': [{'message': 'Invalid request headers'}]}, 400)
        self.assertEqual(cloudflare.add_custom_domain('shop.example.kg'), 'Cloudflare: Invalid request headers')
        self.assertEqual(cloudflare.remove_custom_domain('shop.example.kg'), 'Cloudflare: Invalid request headers')


class CheckTokenTest(CloudflareCase):
    def test_valid(self):
        ok_, text = cloudflare.check_token()
        self.assertTrue(ok_)
        self.assertIn('Токен действует', text)
        self.assertIn('oshsu.xyz, example.kg', text)
        self.assertIn(TUNNEL, text)

    def test_inactive_and_missing(self):
        self.api.verify = 'disabled'
        self.assertEqual(cloudflare.check_token(), (False, 'Токен не действует'))
        config.set_secrets({config.CLOUDFLARE_TOKEN: ''})
        self.assertFalse(cloudflare.check_token()[0])

    def test_account_token(self):
        HostingConfig.objects.filter(pk=1).update(cf_account_id=ACCOUNT)
        config.forget()
        real = self.api.__call__

        def answer(method, url, **kw):
            if url.endswith('/user/tokens/verify'):
                return Reply({'success': False, 'errors': [{'message': 'Invalid API Token'}]}, 401)
            if url.endswith('/accounts/%s/tokens/verify' % ACCOUNT):
                return ok({'status': 'active'})
            return real(method, url, **kw)
        with mock.patch.object(cloudflare.requests, 'request', side_effect=answer):
            ok_, text = cloudflare.check_token()
        self.assertTrue(ok_, text)

    def test_no_zones(self):
        self.api.zones = []
        ok_, text = cloudflare.check_token()
        self.assertFalse(ok_)
        self.assertIn('Зоны не видны', text)
