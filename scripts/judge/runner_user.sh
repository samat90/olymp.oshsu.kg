#!/bin/bash
# Moves the code runner (olymp-runner) on the judge machine from admin to its own user "runner".
# Run once on the judge machine as admin, from the deployed code or a copy of it:
#
#   sudo bash scripts/judge/runner_user.sh            # switch, check, roll back by itself if the check fails
#   sudo bash scripts/judge/runner_user.sh --undo     # back to admin
#
# What it does:
#   1. creates the system user runner (no login, home /var/lib/olymp-runner);
#   2. /etc/olymp-runner/runner.yml: judge.yml without the judge key; runner.secret: a copy of the runner secret;
#   3. lets runner read the judge-server code and olymp-runner/ (ACL), and nothing else of admin's;
#   4. installs scripts/systemd/olymp-runner.service.d/runner-user.conf and restarts the runner;
#   5. checks: /health answers, a Python program runs and prints, the process belongs to runner.
# If the check fails, the drop-in is removed and the runner is started as admin again, as before.
set -uo pipefail

HERE=$(cd "$(dirname "$0")/../.." && pwd)
ADMIN_HOME=/home/admin
JUDGE_YML=${OLYMP_JUDGE_YML:-$ADMIN_HOME/judge-config/judge.yml}
SECRET=${OLYMP_RUNNER_SECRET:-$ADMIN_HOME/olymp-runner/runner.secret}
CONF=/etc/olymp-runner
HOME_DIR=/var/lib/olymp-runner
DROPIN_DIR=/etc/systemd/system/olymp-runner.service.d
DROPIN=$DROPIN_DIR/runner-user.conf
URL=http://127.0.0.1:9910
PY=$ADMIN_HOME/judge-server/venv/bin/python

say() { echo "[$(date +%H:%M:%S)] $*"; }
die() { say "STOP: $*"; exit 1; }

[ "$(id -u)" = 0 ] || die "run with sudo"

drop_rules() {
    iptables -D OUTPUT -m owner --uid-owner runner -j REJECT 2>/dev/null
    iptables -D OUTPUT -m owner --uid-owner runner -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null
    ip6tables -D OUTPUT -m owner --uid-owner runner -j REJECT 2>/dev/null
    ip6tables -D OUTPUT -m owner --uid-owner runner -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null
    true
}

back_to_admin() {
    rm -f "$DROPIN"
    rmdir "$DROPIN_DIR" 2>/dev/null
    systemctl daemon-reload
    systemctl restart olymp-runner
    drop_rules
    sleep 5
    say "runner is back under admin: $(curl -s -m 5 $URL/health)"
}

if [ "${1:-}" = "--undo" ]; then
    back_to_admin
    exit 0
fi

command -v setfacl >/dev/null || die "setfacl is missing: sudo apt install acl, then run again"
command -v iptables >/dev/null || die "iptables is missing"
[ -f "$JUDGE_YML" ] || die "no $JUDGE_YML"
[ -f "$SECRET" ] || die "no $SECRET"
[ -x "$PY" ] || die "no $PY"
[ -f "$HERE/scripts/systemd/olymp-runner.service.d/runner-user.conf" ] || die "run from the repository folder"
curl -s -m 5 "$URL/health" | grep -q '"ok"' || die "the runner does not answer now: fix that first"

say "1. user runner"
id runner >/dev/null 2>&1 || useradd --system --home-dir "$HOME_DIR" --create-home --shell /usr/sbin/nologin runner \
    || die "useradd failed"
install -d -o runner -g runner -m 700 "$HOME_DIR" "$HOME_DIR/tmp"

say "2. settings without the judge key"
install -d -o root -g runner -m 750 "$CONF"
# The top-level "key:" is the judge's password to the site; the runner never talks to the site.
# A tempdir under admin's home would be read-only for the runner: its own folder instead.
sed -e '/^key:/d' -e "s|^tempdir:.*|tempdir: $HOME_DIR/tmp|" "$JUDGE_YML" > "$CONF/runner.yml"
install -o root -g runner -m 640 "$SECRET" "$CONF/runner.secret"
chown root:runner "$CONF/runner.yml"
chmod 640 "$CONF/runner.yml"
grep -q '^key:' "$CONF/runner.yml" && die "the judge key is still in $CONF/runner.yml"

say "3. read access to the code, nothing else of admin's"
setfacl -m u:runner:--x "$ADMIN_HOME"
setfacl -R -m u:runner:rX "$ADMIN_HOME/judge-server" "$ADMIN_HOME/olymp-runner"
setfacl -R -d -m u:runner:rX "$ADMIN_HOME/olymp-runner"
for private in "$ADMIN_HOME/judge-config" "$SECRET" "$ADMIN_HOME/.ssh"; do
    [ -e "$private" ] && setfacl -m u:runner:--- "$private"
done
# Every folder above the code must be passable for runner (for example a judge-server symlinked elsewhere).
for path in "$ADMIN_HOME/judge-server/venv/bin/python" "$ADMIN_HOME/olymp-runner/server.py"; do
    sudo -u runner test -r "$path" || die "runner cannot read $path"
done
sudo -u runner test -r "$JUDGE_YML" && die "runner can read $JUDGE_YML, it must not"

say "4. the runner as runner"
install -d -m 755 "$DROPIN_DIR"
install -m 644 "$HERE/scripts/systemd/olymp-runner.service.d/runner-user.conf" "$DROPIN"
systemctl daemon-reload
systemctl restart olymp-runner

say "5. checks"
ok=0
for _ in $(seq 1 20); do
    sleep 3
    curl -s -m 5 "$URL/health" | grep -q '"ok"' && { ok=1; break; }
done
owner=$(ps -o user= -p "$(systemctl show -p MainPID --value olymp-runner)" 2>/dev/null | tr -d ' ')
# As root: new outgoing connections of runner, to 127.0.0.1 too, are closed by the firewall rules.
run=$("$PY" - "$CONF/runner.secret" "$URL" <<'PYEOF' 2>&1
import base64, hashlib, hmac, json, sys, time, urllib.request
secret = open(sys.argv[1], 'rb').read().strip()
body = base64.urlsafe_b64encode(json.dumps({'u': 'runner-check', 'exp': time.time() + 120}).encode()).decode().rstrip('=')
sig = base64.urlsafe_b64encode(hmac.new(secret, body.encode(), hashlib.sha256).digest()).decode().rstrip('=')
langs = json.load(urllib.request.urlopen(sys.argv[2] + '/languages', timeout=10))['languages']
lang = next((name for name in ('PY3', 'PYPY3', 'PY2') if name in langs), None)
if lang is None:
    print('no Python among', langs[:10]); sys.exit(0)
data = json.dumps({'token': body + '.' + sig, 'language': lang, 'source': 'print("runner-ok", 6 * 7)'}).encode()
request = urllib.request.Request(sys.argv[2] + '/run', data, {'Content-Type': 'application/json'})
print(urllib.request.urlopen(request, timeout=60).read().decode())
PYEOF
)
say "   health: $ok, process user: ${owner:-?}"
say "   test run: ${run:0:300}"
if [ "$ok" != 1 ] || [ "$owner" != runner ] || ! echo "$run" | grep -q 'runner-ok 42'; then
    say "the check failed: going back to admin"
    journalctl -u olymp-runner -n 30 --no-pager
    back_to_admin
    exit 1
fi
say "OK: the code runner works as runner. To go back: sudo bash scripts/judge/runner_user.sh --undo"
