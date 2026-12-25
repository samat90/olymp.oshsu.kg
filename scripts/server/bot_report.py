#!/usr/bin/env python3
"""Who made a burst of visits: reads nginx access logs (rotated and .gz too) and prints the top addresses,
subnets, browsers (User-Agent) and pages in a time window. Changes nothing.

    sudo python3 scripts/server/bot_report.py --from '2026-12-16 03:00' --to '2026-12-16 06:00'
    sudo python3 scripts/server/bot_report.py --from ... --to ... --dns     # also names of the top addresses

Times are Bishkek time (UTC+6) unless --utc is given. Logs: /var/log/nginx/access.log* by default.
158.181.16.160 is the shared outside address of the OshGU network: many real people behind one address.
"""
import argparse
import collections
import glob
import gzip
import ipaddress
import re
import socket
from datetime import datetime, timedelta, timezone

LINE = re.compile(r'(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] "(?P<request>[^"]*)" (?P<status>\d{3}) \S+'
                  r'(?: "(?P<referer>[^"]*)" "(?P<agent>[^"]*)")?')
BISHKEK = timezone(timedelta(hours=6))
UNIVERSITY = '158.181.16.160'


def lines(pattern):
    for name in sorted(glob.glob(pattern)):
        opener = gzip.open if name.endswith('.gz') else open
        try:
            with opener(name, 'rt', encoding='utf-8', errors='replace') as f:
                yield from f
        except OSError as error:
            print('cannot read %s: %s' % (name, error))


def subnet(ip, bits=24):
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    return str(ipaddress.ip_network('%s/%d' % (ip, bits if address.version == 4 else bits * 2), strict=False))


def bot_kind(agent):
    lower = agent.lower()
    for word in ('gptbot', 'ccbot', 'bytespider', 'perplexity', 'amazonbot', 'googlebot', 'bingbot',
                 'yandex', 'petalbot', 'ahrefs', 'semrush', 'mj12bot', 'dotbot', 'dataforseo', 'facebookexternal',
                 'applebot', 'python-requests', 'curl', 'wget', 'go-http-client', 'scrapy', 'headless', 'bot',
                 'spider', 'crawl'):
        if word in lower:
            return word
    return 'browser' if agent and agent != '-' else 'no user-agent'


def show(title, counter, top, total):
    print('\n== %s' % title)
    for key, count in counter.most_common(top):
        print('%7d  %5.1f%%  %s' % (count, 100.0 * count / total, key))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--from', dest='start', required=True, help="'YYYY-MM-DD HH:MM'")
    parser.add_argument('--to', dest='end', required=True, help="'YYYY-MM-DD HH:MM'")
    parser.add_argument('--utc', action='store_true', help='the times above are UTC')
    parser.add_argument('--logs', default='/var/log/nginx/access.log*')
    parser.add_argument('--top', type=int, default=15)
    parser.add_argument('--dns', action='store_true', help='look up the names of the top addresses')
    args = parser.parse_args()
    zone = timezone.utc if args.utc else BISHKEK
    start = datetime.strptime(args.start, '%Y-%m-%d %H:%M').replace(tzinfo=zone)
    end = datetime.strptime(args.end, '%Y-%m-%d %H:%M').replace(tzinfo=zone)

    ips, nets, wide, agents, kinds, pages, statuses, hours = (collections.Counter() for _ in range(8))
    agents_of = collections.defaultdict(collections.Counter)
    total = unreadable = 0
    for line in lines(args.logs):
        match = LINE.match(line)
        if not match:
            unreadable += 1
            continue
        try:
            when = datetime.strptime(match['time'], '%d/%b/%Y:%H:%M:%S %z')
        except ValueError:
            unreadable += 1
            continue
        if not start <= when < end:
            continue
        total += 1
        ip = match['ip']
        agent = (match['agent'] or '-')[:160]
        parts = match['request'].split()
        path = parts[1].split('?')[0] if len(parts) > 1 else match['request'][:80]
        ips[ip] += 1
        nets[subnet(ip)] += 1
        wide[subnet(ip, 16)] += 1
        agents[agent] += 1
        kinds[bot_kind(agent)] += 1
        pages[path[:100]] += 1
        statuses[match['status']] += 1
        hours[when.astimezone(zone).strftime('%m-%d %H:00')] += 1
        agents_of[ip][agent] += 1

    print('window %s .. %s (%s), requests %d, distinct addresses %d, subnets %d, unreadable lines %d' % (
        start, end, 'UTC' if args.utc else 'Bishkek', total, len(ips), len(nets), unreadable))
    if not total:
        print('no requests in the window: check the dates and that the logs for that day still exist')
        return
    show('requests per hour', collections.Counter(dict(sorted(hours.items()))), len(hours), total)
    show('kind of client (by User-Agent)', kinds, args.top, total)
    show('top User-Agent', agents, args.top, total)
    show('top subnets (/24)', nets, args.top, total)
    show('top networks (/16, one provider or cloud)', wide, args.top, total)
    print('\n== top addresses')
    for ip, count in ips.most_common(args.top):
        name = ''
        if args.dns:
            try:
                name = socket.gethostbyaddr(ip)[0]
            except OSError:
                name = '?'
        note = ' (OshGU network)' if ip == UNIVERSITY else ''
        print('%7d  %-40s %s%s  | %s' % (count, ip, name, note, agents_of[ip].most_common(1)[0][0][:80]))
    show('top pages', pages, args.top, total)
    show('status codes', statuses, 10, total)
    one = sum(1 for count in ips.values() if count == 1)
    print('\naddresses with exactly one request: %d of %d' % (one, len(ips)))


if __name__ == '__main__':
    main()
