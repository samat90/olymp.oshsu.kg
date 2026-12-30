"""How the site and the agent on the projects machine talk. The agent keeps its own copy of the signing code
(hosting/agent/olymphost/protocol.py); both are tested against the same example (judge/test_hosting_protocol.py,
hosting/agent/tests/test_protocol.py).

Only the agent opens connections: it posts to the site from inside the university network (HostingConfig.site_urls,
the first address that answers), so no port of the VM has to be open.

Pairing
    POST /projects/agent/pair, JSON {"agent": <id>, "key": <64 hex>, "version": ..., "info": {...}}, unsigned.
    The site keeps the request as a HostingAgent waiting for the owner of the platform; the agent repeats it every
    minute and gets {"status": "pending" | "active" | "revoked"}. Once allowed, the key moves to the secrets file.
    The agent shows the fingerprint (first 16 hex digits of sha256(key)) in its log, the site shows the same one.

Signed requests
    Headers: X-Agent: <id>, X-Time: <unix milliseconds>, X-Sign: hex HMAC-SHA256(key, "<time>\n<path>\n<sha256 hex
    of the body>"). The site refuses a time more than SKEW_MS away from its clock or not later than the last one
    taken (no replays). The answer carries X-Time and X-Sign made the same way with the path of the request, and the
    agent refuses an answer whose signature does not match.

POST /projects/agent/sync, every `next` seconds (1 while a build runs or logs are watched, else 3; 15 while an
olympiad runs on the site), and at once when the agent has news. Body:
    {"version": "...", "events": [event, ...]}
Answer:
    {"commands": [command, ...], "watch": [<project id>, ...], "config": {...} | null, "next": <seconds>}

Commands (site -> agent), each {"id": <AgentCommand id>, "kind": ..., "project": <id or null>, ...payload}.
The agent answers every command with an "ack" event; a command not acknowledged is sent again after RESEND_SECONDS.
    deploy    {"build": <HostedBuild id>, "spec": SPEC}: clone, build, run (builds go one at a time, in order)
    apply     {"spec": SPEC}: run the current image again with new settings (domains, limits, flags, env)
    start | stop | restart | delete | archive | backup | restore_db   {}
    rollback  {"build": <id>, "image": <image of that build>, "spec": SPEC}
    unarchive {"spec": SPEC}
    cancel    {"build": <id>}
    config    {"config": CONFIG}

SPEC = {
    "project": id, "slug": "myapp", "kind": "web" | "app", "stack": "auto" | one of HostedProject.BUILT_STACKS,
    "hosts": ["myapp.oshsu.xyz", ...],              # the main address first, then old domain and custom domains
    "repo": "owner/name", "clone_url": "https://x-access-token:<token>@github.com/owner/name.git" | "",
    "branch": "main", "commit": "<sha>" | "", "root_dir": "",
    "env": {"KEY": "value", ...},
    "limits": {"memory_mb": 512 | null, "cpus": 0.5 | null, "disk_mb": 1024 | null},   # null: no limit
    "always_on": false, "blocked": false, "build_minutes": 15,
    "database": "postgres" | "mariadb" | "",        # mariadb for PHP, postgres for the others, none for app
}
CONFIG = {"domain": ..., "old_domain": ..., "sleep_minutes": 20, "max_awake": 20, "rate_limit": 50,
          "site_urls": ["http://<site inside the network>", ...]}

Events (agent -> site):
    {"type": "ack", "id": <command id>, "ok": true | false, "error": ""}
    {"type": "build", "build": id, "status": "building" | "success" | "failed" | "cancelled", "log": "<new text>",
     "stack": "django", "image": "...", "error": "", "commit": "<sha>", "message": "<commit subject>"}
    {"type": "state", "project": id, "status": one of HostedProject.STATUS keys, "detail": ""}
    {"type": "logs", "project": id, "lines": "<new text of the running container>"}
    {"type": "metrics", "vm": {"cpu": %, "mem_used": MB, "mem_total": MB, "disk_used": MB, "disk_total": MB,
     "awake": n, "sleeping": n}, "projects": {"<id>": {"cpu": % of a core, "mem": MB, "disk": MB, "visits": n}}}
     (every minute; visits are counted since the previous metrics event)
    {"type": "visit", "project": id}            (a sleeping project was woken by a visitor)
    {"type": "abuse", "project": id, "reason": "..."}   (the agent has stopped it: mining, disk over the limit)
    {"type": "backup", "project": id, "ok": true, "size": bytes, "error": ""}
"""
import hashlib
import hmac
import time

SKEW_MS = 5 * 60 * 1000
RESEND_SECONDS = 60
HEADER_AGENT = 'X-Agent'
HEADER_TIME = 'X-Time'
HEADER_SIGN = 'X-Sign'

COMMANDS = ('deploy', 'apply', 'start', 'stop', 'restart', 'delete', 'archive', 'unarchive', 'backup',
            'restore_db', 'rollback', 'cancel', 'config')
EVENTS = ('ack', 'build', 'state', 'logs', 'metrics', 'visit', 'abuse', 'backup')


def now_ms():
    return int(time.time() * 1000)


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def sign(key, stamp, path, body):
    """The signature of a request or an answer: `body` is bytes, `stamp` the milliseconds as an int or a str."""
    message = '%s\n%s\n%s' % (stamp, path, hashlib.sha256(body).hexdigest())
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


def verify(key, stamp, path, body, signature):
    if not key or not signature:
        return False
    return hmac.compare_digest(sign(key, stamp, path, body), signature)


def fresh(stamp, last, now=None):
    """The time of a request is near the site's clock and later than the last request taken."""
    try:
        stamp = int(stamp)
    except (TypeError, ValueError):
        return False
    now = now_ms() if now is None else now
    return abs(now - stamp) <= SKEW_MS and stamp > (last or 0)
