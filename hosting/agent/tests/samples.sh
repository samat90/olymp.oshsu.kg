#!/bin/bash
# Typical student projects through the real agent and this machine's docker: Django (root and subfolder, SQLite
# kept), Flask without requirements.txt, FastAPI with SQLAlchemy and with Poetry, Create React App, PHP with SQLite
# and with MariaDB, Express (fixed port, SQLite), Node with PostgreSQL and an own Dockerfile. Checks that each
# answers, that SQLite data outlives a new build and that deleting leaves nothing. Removes everything at the end.
#
#   TEST_CA=/path/ca.pem bash hosting/agent/tests/samples.sh
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
COMPOSE="$ROOT/hosting/compose.yml"
HTTP_PORT=${HTTP_PORT:-80}
SITE_PORT=${SITE_PORT:-18099}

T=$(mktemp -d /tmp/olymphost-samples-XXXXXX)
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

# --- repositories: what students usually push ---
mk() { mkdir -p "$T/repos/$1/$(dirname "$2")"; cat > "$T/repos/$1/$2"; }

# Django, manage.py at the root, SQLite in settings, nothing committed: PostgreSQL of the platform.
mk djroot manage.py <<'EOF'
import os, sys
if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
EOF
mk djroot mysite/__init__.py < /dev/null
mk djroot mysite/settings.py <<'EOF'
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = 'x'
DEBUG = False
ALLOWED_HOSTS = ['localhost']
INSTALLED_APPS = ['django.contrib.contenttypes', 'django.contrib.auth']
ROOT_URLCONF = 'mysite.urls'
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'db.sqlite3'}}
EOF
mk djroot mysite/urls.py <<'EOF'
from django.db import connection
from django.http import HttpResponse
from django.urls import path
urlpatterns = [path('', lambda r: HttpResponse('djroot db=%s' % connection.vendor))]
EOF
echo 'Django>=5,<6' | mk djroot requirements.txt

# Django in a subfolder with its db.sqlite3 committed: the data stays and lives in the volume.
mk djsub site/manage.py <<'EOF'
import os, sys
if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'conf.settings')
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
EOF
mk djsub site/conf/__init__.py < /dev/null
mk djsub site/conf/settings.py <<'EOF'
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = 'x'
DEBUG = True
ALLOWED_HOSTS = ['*']
INSTALLED_APPS = ['django.contrib.contenttypes', 'django.contrib.auth']
ROOT_URLCONF = 'conf.urls'
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'db.sqlite3'}}
EOF
mk djsub site/conf/urls.py <<'EOF'
from django.db import connection
from django.http import HttpResponse
from django.urls import path
def index(request):
    with connection.cursor() as c:
        c.execute('INSERT INTO notes (text) VALUES (%s)', ['visit'])
        c.execute('SELECT COUNT(*) FROM notes')
        return HttpResponse('djsub db=%s notes=%d' % (connection.vendor, c.fetchone()[0]))
urlpatterns = [path('', index)]
EOF
echo 'django' | mk djsub requirements.txt
python3 -c "
import sqlite3; c = sqlite3.connect('$T/repos/djsub/site/db.sqlite3')
c.execute('CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT)'); c.execute(\"INSERT INTO notes (text) VALUES ('seed')\")
c.commit()"

# Flask with no requirements.txt, a hardcoded port and an SQLite file next to the code.
mk flasknr app.py <<'EOF'
import sqlite3
from flask import Flask
app = Flask(__name__)

@app.route('/')
def index():
    db = sqlite3.connect('hits.db')
    db.execute('CREATE TABLE IF NOT EXISTS hits (n INTEGER)')
    db.execute('INSERT INTO hits VALUES (1)')
    db.commit()
    return 'flask hits=%d' % db.execute('SELECT COUNT(*) FROM hits').fetchone()[0]

if __name__ == '__main__':
    app.run(port=5000, debug=True)
EOF

# FastAPI + SQLAlchemy with getenv('DATABASE_URL', 'sqlite:...') and no driver: stays on SQLite.
mk fastenv main.py <<'EOF'
import os
from fastapi import FastAPI
from sqlalchemy import create_engine, text
engine = create_engine(os.getenv('DATABASE_URL', 'sqlite:///./app.db'))
app = FastAPI()

@app.get('/')
def index():
    with engine.begin() as c:
        c.execute(text('CREATE TABLE IF NOT EXISTS t (n INTEGER)'))
        c.execute(text('INSERT INTO t VALUES (1)'))
        n = c.execute(text('SELECT COUNT(*) FROM t')).scalar()
    return {'dialect': engine.dialect.name, 'rows': n}
EOF
printf 'fastapi\nsqlalchemy>=2\n' | mk fastenv requirements.txt

# FastAPI described by Poetry's pyproject.toml only.
mk fastpoetry pyproject.toml <<'EOF'
[tool.poetry]
name = "api"
version = "0.1.0"
description = ""
authors = ["x"]
package-mode = false

[tool.poetry.dependencies]
python = "^3.11"
fastapi = "^0.115"
EOF
mk fastpoetry app/main.py <<'EOF'
from fastapi import FastAPI
app = FastAPI()

@app.get('/')
def index():
    return {'poetry': 'ok'}
EOF
mk fastpoetry app/__init__.py < /dev/null

# Create React App (react-scripts builds into build/).
mk cra package.json <<'EOF'
{"name": "cra", "private": true, "dependencies": {"react": "18.3.1", "react-dom": "18.3.1", "react-scripts": "5.0.1"},
 "scripts": {"start": "react-scripts start", "build": "react-scripts build"},
 "browserslist": {"production": [">0.2%", "not dead"]}}
EOF
mk cra public/index.html <<'EOF'
<!doctype html><html><head><title>cra</title></head><body><div id="root"></div></body></html>
EOF
mk cra src/index.js <<'EOF'
import React from 'react';
import ReactDOM from 'react-dom/client';
ReactDOM.createRoot(document.getElementById('root')).render(<p>cra sample</p>);
EOF

# PHP with SQLite through PDO, and PHP with the MariaDB of the platform.
mk phplite index.php <<'EOF'
<?php
$db = new PDO('sqlite:data.sqlite');
$db->exec('CREATE TABLE IF NOT EXISTS hits (n INTEGER)');
$db->exec('INSERT INTO hits VALUES (1)');
echo 'php hits=' . $db->query('SELECT COUNT(*) FROM hits')->fetchColumn();
EOF
mk phpmy index.php <<'EOF'
<?php
$db = new mysqli(getenv('DB_HOST'), getenv('DB_USER'), getenv('DB_PASSWORD'), getenv('DB_NAME'), (int) getenv('DB_PORT'));
echo 'php mysql=' . $db->query('SELECT 1')->fetch_row()[0];
EOF

# Express: no start script, port 3000 in the code.
mk expr3000 package.json <<'EOF'
{"name": "e", "version": "1.0.0", "dependencies": {"express": "^4.21.0"}}
EOF
mk expr3000 server.js <<'EOF'
const express = require('express');
const app = express();
app.get('/', (req, res) => res.send('express port 3000'));
app.listen(3000, () => console.log('listening'));
EOF

# Express with a start script, PORT from the environment and better-sqlite3.
mk exprlite package.json <<'EOF'
{"name": "e", "version": "1.0.0", "main": "src/app.js", "scripts": {"start": "node src/app.js"},
 "dependencies": {"express": "^4.21.0", "better-sqlite3": "^11.0.0"}}
EOF
mk exprlite src/app.js <<'EOF'
const express = require('express');
const Database = require('better-sqlite3');
const db = new Database('shop.db');
db.exec('CREATE TABLE IF NOT EXISTS hits (n INTEGER)');
const app = express();
app.get('/', (req, res) => {
  db.prepare('INSERT INTO hits VALUES (1)').run();
  res.send('express hits=' + db.prepare('SELECT COUNT(*) AS c FROM hits').get().c);
});
app.listen(process.env.PORT || 3000);
EOF

# Node with the pg driver: DATABASE_URL of the platform's PostgreSQL.
mk nodepg package.json <<'EOF'
{"name": "p", "version": "1.0.0", "scripts": {"start": "node index.js"}, "dependencies": {"pg": "^8.13.0"}}
EOF
mk nodepg index.js <<'EOF'
const http = require('http');
const { Client } = require('pg');
http.createServer(async (req, res) => {
  const c = new Client({ connectionString: process.env.DATABASE_URL });
  try { await c.connect(); const r = await c.query('SELECT 1 AS one'); res.end('node pg=' + r.rows[0].one); }
  catch (e) { res.end('node pg error ' + e.message); } finally { c.end().catch(() => {}); }
}).listen(process.env.PORT || 3000);
EOF

# Their own Dockerfile on port 5000.
mk dockerown Dockerfile <<'EOF'
FROM python:3.12-slim
WORKDIR /srv
RUN echo 'own dockerfile works' > index.html
EXPOSE 5000
CMD ["python", "-m", "http.server", "5000"]
EOF

NAMES="djroot djsub flasknr fastenv fastpoetry cra phplite phpmy expr3000 exprlite nodepg dockerown"
# SKIP="phplite phpmy" leaves cases out (a network without the Alpine mirrors cannot build PHP).
for skip in ${SKIP:-}; do NAMES=$(echo " $NAMES " | sed "s/ $skip / /; s/^ //; s/ $//"); done
declare -A SHA
for name in $NAMES; do SHA[$name]=$(repo "$name") || { echo "git failed: $name"; exit 1; }; done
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

deploy() {  # deploy ID NAME DATABASE BUILD
    order "$(python3 - "$1" "$2" "$3" "$4" "${SHA[$2]}" <<'PY'
import json, sys
pid, name, database, build, sha = sys.argv[1:6]
spec = {'project': int(pid), 'slug': 's-' + name, 'kind': 'web', 'stack': 'auto', 'hosts': ['s-%s.oshsu.xyz' % name],
        'repo': 'me/' + name, 'clone_url': 'file:///test-repos/' + name, 'branch': 'main', 'commit': sha,
        'root_dir': '', 'env': {}, 'limits': {'memory_mb': 1024, 'cpus': 1.0, 'disk_mb': 4096},
        'always_on': True, 'blocked': False, 'build_minutes': 15, 'database': database}
print(json.dumps({'kind': 'deploy', 'project': int(pid), 'build': int(build), 'spec': spec}))
PY
)"
}
wait_builds() {  # wait_builds BUILD...: until each has ended
    for _ in $(seq 240); do
        left=$(events | python3 -c "
import json, sys
e = json.load(sys.stdin)['events']
done = {x['build'] for x in e if x['type'] == 'build' and x['status'] in ('success', 'failed', 'cancelled')}
print(len([b for b in sys.argv[1:] if int(b) not in done]))" "$@")
        [ "$left" = 0 ] && return
        sleep 5
    done
}
report() {  # the end of every build's log, for the failed ones
    events > "$T/events.json"
    python3 - "$T/events.json" <<'PY'
import json, sys
logs = {}
for e in json.load(open(sys.argv[1]))['events']:
    if e['type'] == 'build':
        logs.setdefault(e['build'], []).append(e)
for build, items in sorted(logs.items()):
    final = items[-1]
    print('build %s: %s stack=%s error=%r' % (build, final['status'], final.get('stack'), final.get('error')))
    if final['status'] != 'success':
        print(''.join(i.get('log', '') for i in items)[-2500:])
PY
}
expect() {  # expect NAME PATTERN [PATH]
    local r=""
    [[ " $NAMES " == *" $1 "* ]] || { echo "skip: $1"; return; }
    for _ in $(seq 20); do
        r=$(get "s-$1.oshsu.xyz" "${3:-/}")
        [[ "$r" == $2 ]] && break
        sleep 2
    done
    [[ "$r" == $2 ]] && ok "$1: ${r:0:80}" || fail "$1: ${r:0:300}"
}

i=0
declare -A PID
for name in $NAMES; do
    i=$((i + 1)); PID[$name]=$i
    db=postgres; [[ "$name" == php* ]] && db=mariadb
    deploy "$i" "$name" "$db" $((100 + i))
done
log "waiting for the builds"
wait_builds $(seq 101 $((100 + i)))
report | grep -E '^build|failed' | head -40
report | grep -q ': failed' && report | grep -vE '^build .*: success' | head -150

expect djroot '200 djroot db=postgresql'
expect djsub '200 djsub db=sqlite notes=2'
expect flasknr '200 flask hits=1'
expect fastenv '200 {"dialect":"sqlite","rows":1}'
expect fastpoetry '200 {"poetry":"ok"}'
expect cra '200 *<div id="root">*'
expect phplite '200 php hits=1'
expect phpmy '200 php mysql=1'
expect expr3000 '200 express port 3000'
expect exprlite '200 express hits=1'
expect nodepg '200 node pg=1'
expect dockerown '200 own dockerfile works*'

log "new builds: the SQLite data must stay"
for name in djsub flasknr fastenv phplite exprlite; do [[ " $NAMES " == *" $name "* ]] || continue; deploy "${PID[$name]}" "$name" "$([[ $name == php* ]] && echo mariadb || echo postgres)" $((200 + PID[$name])); done
wait_builds $(for name in djsub flasknr fastenv phplite exprlite; do [ -n "${PID[$name]:-}" ] && echo $((200 + PID[$name])); done)
sleep 3
expect djsub '200 djsub db=sqlite notes=3'
expect flasknr '200 flask hits=2'
expect fastenv '200 {"dialect":"sqlite","rows":2}'
expect phplite '200 php hits=2'
expect exprlite '200 express hits=2'

log "delete: nothing may stay"
for name in flasknr nodepg; do order "{\"kind\": \"delete\", \"project\": ${PID[$name]}}"; done
sleep 15
for name in flasknr nodepg; do
    p=${PID[$name]}
    left=""
    docker ps -a --format '{{.Names}}' | grep -qx "olymphost-p$p" && left="$left container"
    docker image ls --format '{{.Repository}}' | grep -qx "olymphost/p$p" && left="$left images"
    docker volume ls -q | grep -qx "olymphost-data-$p" && left="$left volume"
    docker exec olymphost-postgres psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='p$p'" | grep -q 1 &&
        left="$left database"
    docker exec olymphost-postgres psql -U postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='p$p'" | grep -q 1 &&
        left="$left role"
    [ -z "$left" ] && ok "$name deleted, nothing left" || fail "$name deleted, left:$left"
done
r=$(get s-flasknr.oshsu.xyz); [[ "$r" == "404 "* ]] && ok "deleted project answers 404" || fail "after delete: ${r:0:80}"

if [ "$FAILED" = 0 ]; then echo "samples: all checks passed"; else echo "samples: FAILED"; fi
exit "$FAILED"
