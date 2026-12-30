"""The projects' domain in Cloudflare: the tunnel's routes and DNS records, through the API with the token kept in
the secrets file.

The token needs, in the Cloudflare token form: Zone / Zone / Read and Zone / DNS / Edit for the zones of the
projects' domains (or all zones of the account), and Account / Cloudflare Tunnel / Edit for the account of the tunnel.

The tunnel sends the projects' names to config.tunnel_service (traefik on the VM). Rules of the tunnel for other
names and other services are kept as they are; DNS records are only created or changed for the names of the
projects (a proxied CNAME to <tunnel id>.cfargotunnel.com), nothing else in a zone is touched.
"""
import requests
from django.utils.translation import gettext as _

from judge.utils.hosting import config as hosting_config

API = 'https://api.cloudflare.com/client/v4'
TIMEOUT = 15
PAGE = 50


class CloudflareError(Exception):
    pass


def token():
    return hosting_config.secret(hosting_config.CLOUDFLARE_TOKEN)


def configured():
    return bool(token())


def tunnel_target(tunnel_id):
    return '%s.cfargotunnel.com' % tunnel_id


def manual_text(tunnel_id):
    return 'manual: CNAME → %s' % tunnel_target(tunnel_id)


class Client:
    """One conversation with the API: the zones are read once."""

    def __init__(self, key=None):
        self.key = key if key is not None else token()
        if not self.key:
            raise CloudflareError(_('Токен Cloudflare не задан'))
        self._zones = None

    def call(self, method, path, params=None, body=None):
        try:
            response = requests.request(method, API + path, params=params, json=body, timeout=TIMEOUT,
                                        headers={'Authorization': 'Bearer %s' % self.key})
        except requests.RequestException:
            raise CloudflareError(_('Cloudflare не отвечает'))
        try:
            data = response.json()
        except ValueError:
            raise CloudflareError('Cloudflare: HTTP %d' % response.status_code)
        if not isinstance(data, dict) or not data.get('success'):
            errors = data.get('errors') if isinstance(data, dict) else None
            words = '; '.join(str(e.get('message') or e.get('code')) for e in errors or [] if isinstance(e, dict))
            raise CloudflareError('Cloudflare: %s' % (words or 'HTTP %d' % response.status_code))
        return data

    def pages(self, path, params=None):
        found, page = [], 1
        while True:
            data = self.call('GET', path, params=dict(params or {}, page=page, per_page=PAGE))
            found += data.get('result') or []
            info = data.get('result_info') or {}
            if page >= (info.get('total_pages') or 1):
                return found
            page += 1

    def zones(self):
        if self._zones is None:
            self._zones = self.pages('/zones')
        return self._zones

    def zone_for(self, name):
        """The zone of the account that holds `name` (the longest matching zone name), or None."""
        name = name.lower().lstrip('*.')
        best = None
        for zone in self.zones():
            zone_name = (zone.get('name') or '').lower()
            if zone_name and (name == zone_name or name.endswith('.' + zone_name)):
                if best is None or len(zone_name) > len(best['name']):
                    best = zone
        return best

    def find_tunnel(self, account_id, name):
        found = self.call('GET', '/accounts/%s/cfd_tunnel' % account_id,
                          params={'name': name, 'is_deleted': 'false'}).get('result') or []
        for tunnel in found:
            if tunnel.get('name') == name and not tunnel.get('deleted_at'):
                return tunnel['id']
        return None

    def tunnel_config(self, account_id, tunnel_id):
        result = self.call('GET', '/accounts/%s/cfd_tunnel/%s/configurations' % (account_id, tunnel_id)).get('result')
        return (result or {}).get('config') or {}

    def put_tunnel_config(self, account_id, tunnel_id, tunnel):
        self.call('PUT', '/accounts/%s/cfd_tunnel/%s/configurations' % (account_id, tunnel_id),
                  body={'config': tunnel})

    def records(self, zone_id, name):
        found = self.call('GET', '/zones/%s/dns_records' % zone_id,
                          params={'name': name, 'per_page': 100}).get('result') or []
        return [r for r in found if (r.get('name') or '').lower() == name]

    def point(self, zone_id, name, target):
        """A proxied CNAME name → target: "created", "updated", "unchanged" or "conflict" (A/AAAA records there)."""
        existing = self.records(zone_id, name)
        cname = [r for r in existing if r.get('type') == 'CNAME']
        if not cname and any(r.get('type') in ('A', 'AAAA') for r in existing):
            return 'conflict'
        body = {'type': 'CNAME', 'name': name, 'content': target, 'proxied': True, 'ttl': 1}
        if cname:
            record = cname[0]
            if (record.get('content') or '').lower() == target and record.get('proxied'):
                return 'unchanged'
            self.call('PUT', '/zones/%s/dns_records/%s' % (zone_id, record['id']), body=body)
            return 'updated'
        self.call('POST', '/zones/%s/dns_records' % zone_id, body=body)
        return 'created'

    def unpoint(self, zone_id, name, target):
        """Removes the CNAME name → target; a record pointing elsewhere stays. True when one was removed."""
        removed = False
        for record in self.records(zone_id, name):
            if record.get('type') == 'CNAME' and (record.get('content') or '').lower() == target:
                self.call('DELETE', '/zones/%s/dns_records/%s' % (zone_id, record['id']))
                removed = True
        return removed


def merge_ingress(current, hosts, service):
    """The tunnel's rules: the kept rules of other names and services first, then every name of the projects to
    `service`, then the obligatory last rule. A rule to `service` for a name no longer in `hosts` is dropped."""
    hosts = [h.lower() for h in hosts]
    wanted = set(hosts)
    kept = []
    for rule in current or []:
        if not isinstance(rule, dict):
            continue
        hostname = (rule.get('hostname') or '').lower()
        if not hostname or hostname in wanted or rule.get('service') == service:
            continue
        kept.append(rule)
    return kept + [{'hostname': h, 'service': service} for h in hosts] + [{'service': 'http_status:404'}]


def wanted_hosts(config):
    """Every name the tunnel brings to the projects: each domain and its wildcard, then the custom domains."""
    from judge.models import HostedDomain
    hosts = []
    for domain in hosting_config.domains(config):
        hosts += [domain, '*.' + domain]
    for name in HostedDomain.objects.values_list('domain', flat=True):
        if name not in hosts:
            hosts.append(name)
    return hosts


def locate(client, config, lines=None):
    """(account id, tunnel id), found through the domain's zone and the tunnel's name when not set; the found ids
    are saved in the settings."""
    from judge.models import HostingConfig
    account_id, tunnel_id = config.cf_account_id.strip(), config.cf_tunnel_id.strip()
    changed = {}
    if not account_id:
        zone = client.zone_for(config.domain)
        if zone is None:
            raise CloudflareError(_('Зона домена %s не найдена в аккаунте Cloudflare') % config.domain)
        account_id = (zone.get('account') or {}).get('id') or ''
        if not account_id:
            raise CloudflareError(_('Не удалось узнать аккаунт Cloudflare'))
        changed['cf_account_id'] = account_id
    if not tunnel_id:
        tunnel_id = client.find_tunnel(account_id, config.cf_tunnel_name)
        if not tunnel_id:
            raise CloudflareError(_('Туннель %s не найден') % config.cf_tunnel_name)
        changed['cf_tunnel_id'] = tunnel_id
    if changed:
        HostingConfig.objects.filter(pk=config.pk).update(**changed)
        for name, value in changed.items():
            setattr(config, name, value)
        hosting_config.forget()
        if lines is not None:
            lines.append(_('Найден туннель %s') % tunnel_id)
    return account_id, tunnel_id


def route(client, config, account_id, tunnel_id):
    """Writes the tunnel's rules when they differ; True when they were changed."""
    tunnel = client.tunnel_config(account_id, tunnel_id)
    ingress = merge_ingress(tunnel.get('ingress'), wanted_hosts(config), config.tunnel_service)
    if ingress == tunnel.get('ingress'):
        return False
    tunnel = dict(tunnel, ingress=ingress)
    client.put_tunnel_config(account_id, tunnel_id, tunnel)
    return True


def dns_line(client, name, target):
    zone = client.zone_for(name)
    if zone is None:
        return '%s: %s' % (name, _('зоны нет в аккаунте, нужна запись CNAME → %s') % target)
    result = client.point(zone['id'], name, target)
    words = {
        'created': _('запись создана'), 'updated': _('запись изменена'), 'unchanged': _('запись в порядке'),
        'conflict': _('мешают записи A/AAAA, удалите их в Cloudflare'),
    }
    return '%s: %s' % (name, words[result])


def sync_domain(config):
    """The tunnel routes the domain, its wildcard, the old domain while it works and every custom domain to
    config.tunnel_service; DNS has a proxied CNAME to the tunnel for each. Returns a list of lines about what was
    done."""
    client = Client()
    lines = []
    account_id, tunnel_id = locate(client, config, lines)
    lines.append(_('Маршруты туннеля обновлены') if route(client, config, account_id, tunnel_id)
                 else _('Маршруты туннеля в порядке'))
    target = tunnel_target(tunnel_id)
    for name in wanted_hosts(config):
        try:
            lines.append(dns_line(client, name, target))
        except CloudflareError as error:
            lines.append('%s: %s' % (name, error))
    return lines


def add_custom_domain(domain):
    """DNS record and tunnel route for a project's own domain; returns HostedDomain.dns_status text."""
    config = hosting_config.get_config()
    try:
        client = Client()
        account_id, tunnel_id = locate(client, config)
        route(client, config, account_id, tunnel_id)
        zone = client.zone_for(domain)
        if zone is None:
            return manual_text(tunnel_id)
        if client.point(zone['id'], domain, tunnel_target(tunnel_id)) == 'conflict':
            return _('мешают записи A/AAAA')
        return 'ok'
    except CloudflareError as error:
        return str(error)[:200]


def remove_custom_domain(domain):
    """Takes the domain out of the tunnel's routes (its HostedDomain row is already gone) and removes its CNAME to
    the tunnel; returns "ok" or the error text."""
    config = hosting_config.get_config()
    try:
        client = Client()
        account_id, tunnel_id = locate(client, config)
        route(client, config, account_id, tunnel_id)
        zone = client.zone_for(domain)
        if zone is not None:
            client.unpoint(zone['id'], domain, tunnel_target(tunnel_id))
        return 'ok'
    except CloudflareError as error:
        return str(error)[:200]


def check_token():
    """(ok, text) about the token: valid, what it can reach."""
    try:
        client = Client()
    except CloudflareError as error:
        return False, str(error)
    config = hosting_config.get_config()
    try:
        status = client.call('GET', '/user/tokens/verify').get('result', {}).get('status')
    except CloudflareError as error:
        # Tokens owned by an account are verified under the account.
        if not config.cf_account_id:
            return False, str(error)
        try:
            status = client.call('GET', '/accounts/%s/tokens/verify' % config.cf_account_id) \
                .get('result', {}).get('status')
        except CloudflareError as error:
            return False, str(error)
    if status != 'active':
        return False, _('Токен не действует')
    lines = [_('Токен действует')]
    try:
        names = [zone.get('name') for zone in client.zones()]
    except CloudflareError as error:
        return False, '. '.join(lines + [_('Зоны не видны: %s') % error])
    if not names:
        return False, '. '.join(lines + [_('Зоны не видны')])
    lines.append(_('Зоны: %s') % ', '.join(names))
    ok = client.zone_for(config.domain) is not None
    if not ok:
        lines.append(_('Зоны домена %s нет') % config.domain)
    try:
        _account, tunnel_id = locate(client, config)
        lines.append(_('Туннель: %s') % tunnel_id)
    except CloudflareError as error:
        ok = False
        lines.append(str(error))
    return ok, '. '.join(lines)
