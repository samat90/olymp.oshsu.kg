"""The visitor's own address behind nginx and the university's reverse proxy.

Outside visitors reach the site through the university proxy, so without this every one of them has the same
address and shares every per-address limit. The X-Forwarded-For header is believed only when the request really
came from that proxy: anybody can send the header, so from anyone else it is ignored.
"""
import ipaddress

from django.conf import settings

UNIVERSITY_PROXY = ('10.10.8.178',)


def _address(value):
    try:
        return str(ipaddress.ip_address((value or '').strip()))
    except ValueError:
        return None


def _local(value):
    address = _address(value)
    return address is not None and ipaddress.ip_address(address).is_loopback


def real_ip(meta):
    trusted = getattr(settings, 'OLYMP_TRUSTED_PROXIES', UNIVERSITY_PROXY)
    peer = meta.get('REMOTE_ADDR', '')
    # nginx on the same machine says who connected to it.
    if _local(peer):
        peer = _address(meta.get('HTTP_X_REAL_IP')) or peer
    if peer not in trusted:
        return peer
    # From the right: each proxy appends the address it was called from. The first one that is not ours
    # is the visitor; whatever stands left of it was written by the visitor and proves nothing.
    for part in reversed(meta.get('HTTP_X_FORWARDED_FOR', '').split(',')):
        address = _address(part)
        if address is None:
            break
        if address not in trusted and not _local(address):
            return address
    return peer
