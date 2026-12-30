#!/bin/bash
# The whole «Проекты» stack on this machine's docker: the real compose file, a stand-in site (fake_site.py) that
# signs like olymp.oshsu.kg, and small repositories of four stacks. Checks through Traefik that every project
# answers, falls asleep, wakes with the waiting page, that Django works on PostgreSQL, the firewall, the landing
# and the fingerprint. Everything it made is removed at the end. Skips when docker is not available.
#
#   bash hosting/agent/tests/integration.sh          (HTTP_PORT=80 by default; KEEP=1 leaves the stack running)
#   TEST_CA=/path/ca.pem  a certificate bundle for networks that intercept TLS (passed to the builds)
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
COMPOSE="$ROOT/hosting/compose.yml"
HTTP_PORT=${HTTP_PORT:-80}
SITE_PORT=${SITE_PORT:-18099}
SUBNET=${OLYMPHOST_SUBNET:-172.30.0.0/16}
T=$(mktemp -d /tmp/olymphost-it-XXXXXX)
FAILED=0

if ! docker info > /dev/null 2>&1; then
    echo "SKIP: docker is not available"
    exit 0
fi
if docker ps -a --format '{{.Names}}' | grep -q '^olymphost-agent$'; then
    echo "SKIP: an olymphost stack already runs on this machine"
    exit 0
fi

log() { echo "[$(date '+%T')] $*"; }
fail() { echo "FAIL: $*"; FAILED=1; }
ok() { echo "ok: $*"; }

dc() { docker compose -p olymphost -f "$COMPOSE" -f "$T/override.yml" "$@"; }

cleanup() {
    if [ "${KEEP:-}" = 1 ]; then echo "kept; remove with: KEEP= bash $0 (cleanup runs at the end)"; return; fi
    log "cleaning up"
    docker ps -a --format '{{.Names}}' | grep -E '^olymphost-p[0-9]+$' | xargs -r docker rm -f > /dev/null 2>&1
    dc down -v --remove-orphans --timeout 5 > /dev/null 2>&1
    docker rm -f buildx_buildkit_olymphost0 > /dev/null 2>&1
    docker volume ls -q | grep -E '^(olymphost-data-[0-9]+|olymphost_.*|buildx_buildkit_olymphost.*)$' |
        xargs -r docker volume rm -f > /dev/null 2>&1
    docker image ls --format '{{.Repository}}:{{.Tag}}' | grep -E '^olymphost/' | xargs -r docker image rm -f \
        > /dev/null 2>&1
    docker network ls --format '{{.Name}}' | grep -E '^olymphost-' | xargs -r docker network rm > /dev/null 2>&1
    docker run --rm --network host --cap-add NET_ADMIN --cap-add NET_RAW -v "$ROOT/hosting/netguard/guard.sh:/g.sh:ro" \
        --entrypoint sh docker:29.10.2-dind /g.sh remove > /dev/null 2>&1
    docker image prune -f > /dev/null 2>&1
    rm -rf "$T"
}
trap cleanup EXIT

# --- repositories ---
repo() {  # repo NAME: commits what is in $T/repos/NAME
    (cd "$T/repos/$1" && git init -q -b main && git add -A &&
        git -c user.name=t -c user.email=t@t commit -q -m "$1 sample" &&
        git config uploadpack.allowAnySHA1InWant true && git rev-parse HEAD)
}
mkdir -p "$T/repos/static" "$T/repos/flask" "$T/repos/django/mysite" "$T/repos/react"
echo '<!doctype html><title>s</title><p>static sample works</p>' > "$T/repos/static/index.html"
cat > "$T/repos/flask/app.py" <<'EOF'
import os
from flask import Flask

app = Flask(__name__)


@app.route('/')
def index():
    path = os.path.join(app.instance_path, 'hits')
    os.makedirs(app.instance_path, exist_ok=True)
    hits = int(open(path).read()) + 1 if os.path.exists(path) else 1
    open(path, 'w').write(str(hits))
    return 'flask sample works, port %s' % os.environ.get('PORT')
EOF
echo 'flask' > "$T/repos/flask/requirements.txt"
cat > "$T/repos/django/manage.py" <<'EOF'
import os
import sys

if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
EOF
touch "$T/repos/django/mysite/__init__.py"
cat > "$T/repos/django/mysite/settings.py" <<'EOF'
SECRET_KEY = 'sample'
DEBUG = False
ALLOWED_HOSTS = []
INSTALLED_APPS = ['django.contrib.contenttypes', 'django.contrib.auth', 'django.contrib.staticfiles']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware', 'django.middleware.common.CommonMiddleware']
ROOT_URLCONF = 'mysite.urls'
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': 'db.sqlite3'}}
STATIC_URL = 'static/'
USE_TZ = True
EOF
cat > "$T/repos/django/mysite/urls.py" <<'EOF'
from django.contrib.auth.models import User
from django.db import connection
from django.http import HttpResponse
from django.urls import path


def index(request):
    return HttpResponse('django sample works, db=%s users=%d secure=%s' % (
        connection.vendor, User.objects.count(), request.is_secure()))


urlpatterns = [path('', index)]
EOF
echo 'django>=5,<6' > "$T/repos/django/requirements.txt"
cat > "$T/repos/react/package.json" <<'EOF'
{"name": "sample", "private": true, "type": "module",
 "scripts": {"build": "vite build"}, "devDependencies": {"vite": "^6.0.0"}}
EOF
cat > "$T/repos/react/index.html" <<'EOF'
<!doctype html><html><head><title>r</title></head><body><div id="app"></div>
<script type="module" src="/main.js"></script></body></html>
EOF
echo 'document.getElementById("app").textContent = "react sample " + import.meta.env.VITE_WORD;' \
    > "$T/repos/react/main.js"
declare -A SHA
for name in static flask django react; do SHA[$name]=$(repo "$name") || { echo "git failed"; exit 1; }; done

# --- the stack ---
CA_LINE="" CA_MOUNT=""
if [ -n "${TEST_CA:-}" ] && [ -f "$TEST_CA" ]; then
    CA_LINE="      OLYMPHOST_EXTRA_CA: /test-ca.pem"
    CA_MOUNT="      - $TEST_CA:/test-ca.pem:ro"
fi
cat > "$T/override.yml" <<EOF
services:
  testsite:
    image: olymphost/agent:local
    container_name: olymphost-testsite
    entrypoint: ["python3", "/t/fake_site.py", "8000"]
    command: []
    volumes:
      - $HERE:/t:ro
    ports:
      - "127.0.0.1:$SITE_PORT:8000"
    networks: [edge]
    healthcheck:
      disable: true
    depends_on:
      init:
        condition: service_completed_successfully
  agent:
    environment:
      OLYMP_SITE_URLS: "http://10.255.255.1:9 http://olymphost-testsite:8000"
      OLYMPHOST_TEST_MODE: "1"
      OLYMPHOST_TICK: "5"
$CA_LINE
    volumes:
      - $T/repos:/test-repos:ro
$CA_MOUNT
    depends_on:
      testsite:
        condition: service_started
EOF
export OLYMPHOST_HTTP_PORT=$HTTP_PORT
log "building and starting the stack"
if ! dc up -d --build --remove-orphans --wait --wait-timeout 300 > "$T/up.log" 2>&1; then
    tail -30 "$T/up.log"
    dc ps -a
    fail "the stack did not start"
    exit 1
fi
ok "compose up --wait"

site() { curl -s --noproxy 127.0.0.1 "http://127.0.0.1:$SITE_PORT$1" "${@:2}"; }
events() {  # every event the stand-in site got (retried: the site may be busy)
    local out
    for _ in 1 2 3 4 5; do
        out=$(site /control/events) && [ -n "$out" ] && { echo "$out"; return; }
        sleep 1
    done
    echo '{"events": [], "agent": ""}'
}
order() { site /control/command -X POST -H 'Content-Type: application/json' -d "$1" > /dev/null; }
get() {  # get HOST [PATH]: "<code> <body>"
    curl -s --noproxy 127.0.0.1 -o "$T/body" -w '%{http_code}' -H "Host: $1" "http://127.0.0.1:$HTTP_PORT${2:-/}"
    echo " $(tr -d '\n' < "$T/body")"
}
pyq() { python3 -c "import json,sys; e=json.load(sys.stdin)['events']; $1"; }

for _ in $(seq 60); do
    [ -n "$(events | python3 -c 'import json,sys; print(json.load(sys.stdin)["agent"])')" ] && break
    sleep 1
done
events | grep -q '"agent": "vm-' && ok "paired (the dead first address was skipped)" || fail "no pairing"

site /control/config -X POST -d '{"domain": "oshsu.xyz", "old_domain": "", "sleep_minutes": 1, "max_awake": 10,
    "rate_limit": 100}' > /dev/null

deploy() {  # deploy ID NAME DATABASE ENV-JSON (NAME "app": a PocketBase without a repository)
    order "$(python3 - "$@" "${SHA[$2]:-}" <<'PY'
import json, sys
pid, name, database, env, sha = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
app = name == 'app'
spec = {'project': int(pid), 'slug': 'it-' + name, 'kind': 'app' if app else 'web',
        'stack': 'pocketbase' if app else 'auto', 'hosts': ['it-%s.oshsu.xyz' % name],
        'repo': '' if app else 'me/' + name, 'clone_url': '' if app else 'file:///test-repos/' + name,
        'branch': 'main', 'commit': sha,
        'root_dir': '', 'env': json.loads(env), 'limits': {'memory_mb': 512, 'cpus': 1.0, 'disk_mb': 2048},
        'always_on': False, 'blocked': False, 'build_minutes': 15, 'database': database}
print(json.dumps({'kind': 'deploy', 'project': int(pid), 'build': 100 + int(pid), 'spec': spec}))
PY
)"
}
deploy 1 static mariadb '{}'
deploy 2 flask postgres '{"SECRET_WORD": "x"}'
deploy 3 django postgres '{}'
deploy 4 react '' '{"VITE_WORD": "hello"}'
deploy 5 app '' '{}'

log "waiting for the builds"
for _ in $(seq 180); do
    done_count=$(events | pyq "print(sum(1 for x in e if x['type'] == 'build' and x['status'] in ('success', 'failed', 'cancelled')))")
    [ "$done_count" -ge 5 ] && break
    sleep 5
done
events > "$T/events.json"
python3 - "$T/events.json" <<'EOF'
import json, sys
events = json.load(open(sys.argv[1]))['events']
logs = {}
for e in events:
    if e['type'] == 'build':
        logs.setdefault(e['build'], []).append(e)
for build, items in sorted(logs.items()):
    final = items[-1]
    print('build %s: %s stack=%s commit=%s message=%r error=%r' % (build, final['status'], final.get('stack'),
          final.get('commit', '')[:8], final.get('message'), final.get('error')))
    if final['status'] != 'success':
        print(''.join(i.get('log', '') for i in items)[-3000:])
EOF
for b in 101 102 103 104 105; do
    pyq "import sys; sys.exit(0 if any(x['type'] == 'build' and x['build'] == $b and x['status'] == 'success' for x in e) else 1)" \
        < "$T/events.json" && ok "build $b" || fail "build $b"
done

sleep 3
r=$(get it-static.oshsu.xyz); [[ "$r" == "200 "*"static sample works"* ]] && ok "static answers" || fail "static: $r"
r=$(get it-flask.oshsu.xyz); [[ "$r" == "200 flask sample works, port 8080" ]] && ok "flask answers" || fail "flask: $r"
r=$(curl -s --noproxy 127.0.0.1 -H 'Host: it-django.oshsu.xyz' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:$HTTP_PORT/")
[[ "$r" == "django sample works, db=postgresql users=0 secure=True" ]] && ok "django on postgres" || fail "django: $r"
r=$(get it-react.oshsu.xyz /); [[ "$r" == "200 "*'src="/assets/'* ]] && ok "react built page" || fail "react: $r"
asset=$(grep -o '/assets/[^"]*\.js' "$T/body" | head -1)
r=$(get it-react.oshsu.xyz "$asset"); [[ "$r" == *"hello"* ]] && ok "react env at build" || fail "react asset: $r"
r=$(get it-react.oshsu.xyz /some/route); [[ "$r" == "200 "* ]] && ok "react SPA fallback" || fail "react route: $r"
r=$(get it-app.oshsu.xyz /api/health); [[ "$r" == "200 "*'"code":200'* ]] && ok "pocketbase" || fail "pocketbase: $r"

# MariaDB: the project's user sees only its own database.
password=$(docker exec olymphost-p1 printenv DB_PASSWORD)
r=$(docker exec -e MYSQL_PWD="$password" olymphost-mariadb mariadb -up1 -N -B -e 'SHOW DATABASES' 2>&1 | tr '\n' ' ')
[ "$r" = "information_schema p1 " ] && ok "mariadb rights" || fail "mariadb: $r"

# The database user reaches only its own database.
r=$(docker exec olymphost-p3 python -c "
import os, psycopg
url = os.environ['DATABASE_URL']
try:
    psycopg.connect(url.rsplit('/', 1)[0] + '/postgres').close(); print('postgres open')
except Exception as e:
    print('postgres closed')
" 2>&1)
[ "$r" = "postgres closed" ] && ok "other databases closed" || fail "database rights: $r"

# The firewall: no private networks, no host, but the hosting network itself. A listener on every address of the
# host shows the difference: the stand-in site (another network) reaches it, a project does not.
python3 -m http.server --bind 0.0.0.0 18098 > /dev/null 2>&1 &
LISTENER=$!
sleep 1
gateway=$(docker network inspect olymphost-hosting -f '{{(index .IPAM.Config 0).Gateway}}')
edge=$(docker network inspect olymphost-edge -f '{{(index .IPAM.Config 0).Gateway}}')
probe='
import socket, sys
def can(host, port):
    try:
        socket.create_connection((host, int(port)), timeout=3).close(); return "open"
    except OSError:
        return "closed"
print(" ".join(can(*a.split(":")) for a in sys.argv[1:]))'
r=$(docker exec olymphost-p2 python -c "$probe" 10.255.255.53:53 192.168.1.1:80 "$gateway:18098" "$edge:18098" \
    olymphost-postgres:5432 2>&1)
[ "$r" = "closed closed closed closed open" ] && ok "netguard" || fail "netguard: $r"
# Inside the hosting network a project reaches nothing but the databases: not another project, the agent, Traefik.
r=$(docker exec olymphost-p2 python -c "$probe" olymphost-p1:8080 olymphost-p3:8080 olymphost-agent:8090 \
    olymphost-traefik:80 olymphost-mariadb:3306 2>&1)
[ "$r" = "closed closed closed closed open" ] && ok "projects isolated from each other" || fail "isolation: $r"
r=$(docker exec olymphost-p2 cat /proc/self/status | grep -E '^(CapEff|NoNewPrivs|Seccomp):' | tr -s '\t ' ' ' | tr '\n' ' ')
[ "$r" = "NoNewPrivs: 1 Seccomp: 2 CapEff: 00000000000004fb " ] || [ "$r" = "CapEff: 00000000000004fb NoNewPrivs: 1 Seccomp: 2 " ] &&
    ok "capabilities, no new privileges, seccomp" || fail "privileges: $r"
python3 - "$T/events.json" <<'PY' && ok "no platform addresses in the logs sent to the site" || fail "addresses in logs"
import json, re, sys
text = json.dumps(json.load(open(sys.argv[1]))['events'], ensure_ascii=False)
found = re.findall(r'(?<![\d.])(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+(?![\d.])', text)
sys.exit(1 if found else 0)
PY
r=$(docker exec olymphost-testsite python3 -c "$probe" "$edge:18098" 2>&1)
[ "$r" = "open" ] && ok "the host listener is reachable from outside the hosting network" || fail "listener: $r"
kill "$LISTENER" 2> /dev/null
# Our chain stays the first rule of FORWARD even when another one (Tailscale's) puts itself on top.
iptables -I FORWARD 1 -d 100.64.0.0/10 -j ACCEPT
sleep 8
iptables -S FORWARD | sed -n '2p' | grep -q 'OLYMPHOST-FWD' && ok "first in FORWARD" || fail "not first: $(iptables -S FORWARD | sed -n '2,3p')"
iptables -D FORWARD -d 100.64.0.0/10 -j ACCEPT

r=$(get oshsu.xyz); [[ "$r" == "200 "*"Проекты студентов ОшГУ"* ]] && ok "landing" || fail "landing: $r"
key_fp=$(docker exec olymphost-agent python3 -m olymphost fingerprint)
r=$(get oshsu.xyz /.well-known/olymp-agent)
[[ "$r" == "404 "* && "$r" != *"$key_fp"* ]] && ok "no fingerprint once paired" || fail "fingerprint: $r"
r=$(get nobody.oshsu.xyz); [[ "$r" == "404 "* ]] && ok "unknown project" || fail "unknown: $r"

log "waiting for the static project to fall asleep"
asleep() { events | pyq "print(sum(1 for x in e if x['type'] == 'state' and x['project'] == 1 and x['status'] == 'sleeping'))"; }
before=$(asleep)
for _ in $(seq 40); do
    [ "$(asleep)" -gt "$before" ] && [ "$(docker inspect -f '{{.State.Running}}' olymphost-p1 2> /dev/null)" != true ] && break
    sleep 5
done
r=$(get it-static.oshsu.xyz)
[[ "$r" == "503 "*"Проект запускается"* ]] && ok "waiting page while waking" || fail "waking: $r"
for _ in $(seq 30); do
    r=$(get it-static.oshsu.xyz); [[ "$r" == "200 "* ]] && break
    sleep 1
done
[[ "$r" == "200 "*"static sample works"* ]] && ok "woken" || fail "not woken: $r"
events | pyq "import sys; sys.exit(0 if any(x['type'] == 'visit' and x['project'] == 1 for x in e) else 1)" &&
    ok "visit event" || fail "no visit event"
events | pyq "import sys; sys.exit(0 if any(x['type'] == 'metrics' and '1' in x['projects'] for x in e) else 1)" &&
    ok "metrics event" || fail "no metrics"

# A container that dies while its route is up: the platform's short page, nothing of Traefik's or the server's.
site /control/config -X POST -d '{"domain": "oshsu.xyz", "old_domain": "", "sleep_minutes": 60, "max_awake": 10,
    "rate_limit": 100}' > /dev/null
sleep 6
for _ in $(seq 60); do
    r=$(get it-django.oshsu.xyz); [[ "$r" == "200 "* ]] && break
    sleep 1
done
docker kill olymphost-p3 > /dev/null 2>&1
sleep 1
r=$(get it-django.oshsu.xyz)
[[ "$r" == "503 "*"временно недоступен"* ]] && ok "page for a container that does not answer" || fail "down: $r"
for _ in $(seq 30); do
    events | pyq "import sys; sys.exit(0 if any(x['type'] == 'state' and x['project'] == 3 and x['status'] == 'error' and 'exited' in x['detail'] for x in e) else 1)" && break
    sleep 1
done
sleep 3  # Traefik reads the routes without the project
r=$(get it-django.oshsu.xyz)
[[ "$r" == "503 "*"Ошибка проекта"* ]] && ok "a stopped container is seen as an error" || fail "crash: $r"

order '{"kind": "stop", "project": 2}'
order '{"kind": "backup", "project": 3}'
order '{"kind": "delete", "project": 4}'
sleep 8
r=$(get it-flask.oshsu.xyz); [[ "$r" == "503 "*"остановлен"* ]] && ok "stopped page" || fail "stopped: $r"
docker ps -a --format '{{.Names}}' | grep -q '^olymphost-p4$' && fail "deleted container left" || ok "deleted"
events | pyq "import sys; sys.exit(0 if any(x['type'] == 'backup' and x['project'] == 3 and x['ok'] for x in e) else 1)" &&
    ok "backup" || fail "backup"
acks=$(events | pyq "print(sorted({(x['id'], x['ok']) for x in e if x['type'] == 'ack'}))")
echo "acks: $acks"

# Last: it takes a while, and the projects above fall asleep after a minute.
log "selftest (what a hostile project would try)"
if docker exec olymphost-agent python3 -m olymphost selftest > "$T/selftest.log" 2>&1; then
    ok "selftest"
else
    cat "$T/selftest.log"
    fail "selftest"
fi
grep -E '^(FAIL|warn)' "$T/selftest.log"
docker ps -aq --filter label=olymphost.selftest | grep -q . && fail "selftest left containers" || ok "selftest cleaned up"
if [ "$FAILED" = 0 ]; then echo "integration: all checks passed"; else echo "integration: FAILED"; fi
exit "$FAILED"
