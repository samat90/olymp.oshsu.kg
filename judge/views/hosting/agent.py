"""Endpoints of the agent on the projects machine (judge.utils.hosting.protocol); signed, no session, no CSRF."""
import functools
import json
import logging

from django.http import JsonResponse

from judge.utils.hosting import sync as link

logger = logging.getLogger('judge.hosting.agent')

MAX_PAIR = 64 * 1024
MAX_SYNC = 2 * 1024 * 1024


def agent_api(view):
    """POST only, JSON, a size limit, all middleware skipped (no session, no CSRF); errors become JSON."""
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method != 'POST':
            return JsonResponse({'error': 'POST only'}, status=405)
        try:
            size = int(request.META.get('CONTENT_LENGTH') or 0)
        except ValueError:
            size = -1
        if size < 0 or size > view.max_body:
            return JsonResponse({'error': 'too large'}, status=413)
        try:
            return view(request, *args, **kwargs)
        except Exception:
            logger.exception('hosting agent API error')
            return JsonResponse({'error': 'server error'}, status=500)
    wrapper.short_circuit_middleware = True
    wrapper.csrf_exempt = True
    return wrapper


def read_json(request):
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def limit(size):
    def decorate(view):
        view.max_body = size
        return view
    return decorate


@agent_api
@limit(MAX_PAIR)
def pair(request, *args, **kwargs):
    data = read_json(request)
    if data is None:
        return JsonResponse({'error': 'bad request'}, status=400)
    answer = link.pair(data, request.META.get('REMOTE_ADDR') or '')
    if 'error' in answer:
        return JsonResponse(answer, status=429 if answer['error'] == 'too many requests' else 400)
    return JsonResponse(answer)


@agent_api
@limit(MAX_SYNC)
def sync(request, *args, **kwargs):
    agent = link.authenticate(request)
    if agent is None:
        return JsonResponse({'error': 'unauthorized'}, status=401)
    data = read_json(request)
    if data is None:
        return JsonResponse({'error': 'bad request'}, status=400)
    return link.signed_response(agent, request.path, link.handle(agent, data))


# ---------------------------------------------------------------- the VM's deploy report

VM_REPORT_KEY = 'hosting:vm-report'
VM_REPORT_SECONDS = 60 * 60 * 24 * 30
MAX_REPORT = 256 * 1024


def vm_addresses():
    """Addresses of the VM (HostingConfig.vm_address resolved); empty when the name does not resolve."""
    import socket
    from judge.utils.hosting.config import get_config
    name = (get_config().vm_address or '').strip()
    if not name:
        return set()
    try:
        return {info[4][0] for info in socket.getaddrinfo(name, None)}
    except OSError:
        return set()


def report_allowed(address):
    """Only machines inside the university network may send the report (the VM's own address is shown with it)."""
    import ipaddress
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_private and not ip.is_loopback


@agent_api
@limit(MAX_REPORT)
def vm_report(request, *args, **kwargs):
    """scripts/server/projects/deploy.sh posts what each deploy did (plain text); the owner reads it on
    /projects/admin/ without going to the VM."""
    from django.core.cache import cache
    from django.utils import timezone
    from judge.utils.client_ip import real_ip
    address = real_ip(request.META)
    if not report_allowed(address):
        return JsonResponse({'error': 'forbidden'}, status=403)
    result = (request.META.get('HTTP_X_DEPLOY_RESULT') or '').strip().lower()
    known = vm_addresses()
    cache.set(VM_REPORT_KEY, {
        'address': address if not known or address in known else '%s (%s)' % (address, ', '.join(sorted(known))),
        'time': timezone.now().isoformat(),
        'ok': result == 'ok',
        'revision': (request.META.get('HTTP_X_DEPLOY_REVISION') or '')[:40],
        'text': request.body.decode('utf-8', 'replace')[-MAX_REPORT:],
    }, VM_REPORT_SECONDS)
    return JsonResponse({'ok': True})


def last_vm_report():
    from django.core.cache import cache
    from django.utils.dateparse import parse_datetime
    report = cache.get(VM_REPORT_KEY)
    if not report:
        return None
    report = dict(report)
    report['time'] = parse_datetime(report.get('time') or '')
    return report
