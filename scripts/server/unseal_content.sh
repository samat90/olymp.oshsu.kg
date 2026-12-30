#!/bin/bash
# Unpacks content/<kind>/<name>.sealed into $PRIVATE/<kind>/<name> (manage.py unseal_content). Runs on the web
# server as admin from scripts/deploy.sh and from scripts/server/autodeploy.sh in quiet time. The first run makes
# the server's key pair; the public key is shown at https://olymp.oshsu.kg/content-key.pub. Does nothing while the
# key exists and the sealed files have not changed.
set -uo pipefail

APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
PY=${OLYMP_PY:-$APP/venv/bin/python}
KEY=${OLYMP_CONTENT_KEY:-/home/admin/problemset-key/private.pem}
PRIVATE=${OLYMP_CONTENT_PRIVATE:-/home/admin/content-private}

mkdir -p "$PRIVATE" && chmod 700 "$PRIVATE"
listing=$( (cd "$APP/content" 2>/dev/null && find . -name '*.sealed' -type f | LC_ALL=C sort | xargs -r sha1sum) | sha1sum | cut -c1-16)
state=$PRIVATE/.listing
if [ -f "$KEY" ] && [ -f "$state" ] && [ "$(cat "$state")" = "$listing" ]; then
    exit 0
fi
out=$(cd "$APP" && "$PY" manage.py unseal_content content "$PRIVATE" --key "$KEY" --ensure-key 2>&1)
status=$?
echo "$out" | grep -v '^same ' | sed 's/^/[content] /'
[ "$status" = 0 ] && echo "$listing" > "$state"
exit $status
