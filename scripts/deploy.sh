#!/bin/bash
# Deploys a git revision to olymp.oshsu.kg. Runs on the web server as admin.
#
#   scripts/deploy.sh [ref]          # default ref: main
#
# Called by the git hook in /home/admin/olymp.git (see docs/DEPLOY-2026-10.md),
# or by hand. Every run first makes a backup; scripts/rollback.sh restores it when the deploy fails. After a
# successful deploy it is removed (scripts/server/tidy_backups.sh): the one backup on the server is the daily set.
set -euo pipefail

APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
REPO=${OLYMP_REPO:-/home/admin/olymp.git}
REF=${1:-main}
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP_ROOT=${OLYMP_BACKUPS:-/var/backups/olymp/deploy}
BACKUP=$BACKUP_ROOT/$STAMP
PY=$APP/venv/bin/python
SERVICES="olymp-web olymp-bridge"
# The quiz pool (scripts/systemd/olymp-quiz.service) once scripts/server/sync_system.sh has installed it.
systemctl cat olymp-quiz.service > /dev/null 2>&1 && SERVICES="$SERVICES olymp-quiz"
RESTART=${OLYMP_RESTART:-sudo systemctl restart $SERVICES}
SITE=${OLYMP_SITE:-http://127.0.0.1:8000/}

log() { echo "[$(date +%H:%M:%S)] $*"; }

# Open pages show "the site is being updated" with the time left (resources/deploy-banner.js). The file is
# a static one, so nginx answers while the site itself restarts. It is cleared however the run ends.
banner() { [ -d "$APP/static" ] && echo "{\"until\": $1}" > "$APP/static/deploy.json" || true; }
banner $(( $(date +%s) + ${OLYMP_DEPLOY_SECONDS:-300} ))
trap 'banner 0' EXIT

log "Deploying $REF"
# The folder of the deploy backups may be gone (removed with every other copy by an older tidy_backups.sh) and
# /var/backups/olymp belongs to root: made again for admin with sudo, or kept in admin's home.
if ! mkdir -p "$BACKUP" 2>/dev/null; then
    if sudo -n install -d -o "$(id -un)" -g "$(id -gn)" "$BACKUP_ROOT" 2>/dev/null && mkdir -p "$BACKUP" 2>/dev/null; then
        log "Backup folder $BACKUP_ROOT made again"
    else
        log "Backup folder $BACKUP_ROOT cannot be made"
        BACKUP_ROOT=${OLYMP_BACKUPS_FALLBACK:-$HOME/olymp-deploy-backups}
        BACKUP=$BACKUP_ROOT/$STAMP
        mkdir -p "$BACKUP"
        log "Backup in $BACKUP"
    fi
fi

log "Backup: database"
sudo -u postgres pg_dump -Fc olymp_oshsu > "$BACKUP/database.dump"

log "Backup: code"
tar czf "$BACKUP/code.tgz" -C "$APP" \
    --exclude=./venv --exclude=./problems --exclude=./media --exclude=./static \
    --exclude=./resources/vendor --exclude=./.deploy-history.jsonl --exclude=./.deploy-ci.json --exclude='*.pyc' \
    --exclude=__pycache__ --exclude=./node_modules --exclude=./.git \
    --exclude=./dmoj/site_secrets.json .
git --git-dir="$REPO" rev-parse "$REF" > "$BACKUP/revision"
if [ -f "$APP/.deployed-revision" ]; then
    cp "$APP/.deployed-revision" "$BACKUP/previous-revision"
fi

log "Checkout"
git --git-dir="$REPO" --work-tree="$APP" checkout -f "$REF" -- .
# .deployed-revision is written only after the site answers (below): if this run is interrupted half
# way (timeout, reboot, lost power), the next auto-deploy run sees the old revision and repeats it.

cd "$APP"

# The machines' addresses live in a file here, not in git: its first version is taken from the installed settings
# before the site restarts with code that reads it (scripts/server/network.sh).
log "Network addresses"
# shellcheck source=scripts/server/network.sh
(. scripts/server/network.sh && bootstrap_network_web && [ -s "$NETWORK_FILE" ]) ||
    log "The machines' addresses are not known here: the site trusts no proxy and the code runner is not reached."
# The names of the site's developers left git the same way: taken once from the code deployed before.
(. scripts/server/network.sh && bootstrap_names "$REPO" "$(cat "$APP/.deployed-revision" 2> /dev/null)" &&
    grep -q '^OLYMP_DEVELOPERS=' "$NETWORK_FILE") ||
    log "The developers' accounts are not known here: set OLYMP_DEVELOPERS in the machine's settings file."

log "Python packages"
# pip is run only when requirements.txt changed since the last good install: it clones the git
# dependencies from GitHub every time, and over the slow university link a dropped connection
# (17.12.2026: "Connection reset by peer") failed a deploy that changed no package.
REQ_STAMP="$APP/venv/.requirements.sha256"
req_sum=$(sha256sum requirements.txt | cut -d' ' -f1)
if [ "$(cat "$REQ_STAMP" 2>/dev/null)" = "$req_sum" ]; then
    log "  requirements.txt unchanged, packages already installed"
else
    "$APP/venv/bin/pip" install -q -r requirements.txt
    echo "$req_sum" > "$REQ_STAMP"
fi

log "Front-end libraries"
bash scripts/fetch_vendor.sh

log "Database migrations"
if ! "$PY" manage.py migrate --noinput; then
    log "MIGRATION FAILED"
    exit 1
fi

# The visit statistics were once in the database of the cache: whatever is still there is moved to their own
# database first. If that fails, the cache is not cleared, because clearing would erase them.
log "Visit statistics"
keep_cache=0
"$PY" manage.py visit_stats_rescue --move || keep_cache=1

# Rendered statements, page fragments and similar are cached for a day: drop them so a fix reaches the
# pages at once. Sessions are kept in the database and survive. Rolled back together with the code if needed.
# clear() empties only the Redis database of the cache: the visit statistics (VISIT_STATS_REDIS_DB) stay.
log "Cache"
if [ "$keep_cache" = 1 ]; then
    log "The cache was not cleared: the visit statistics could not be moved (see above)."
else
    "$PY" manage.py shell -v 0 -c "from django.core.cache import cache; cache.clear()" || log "The cache was not cleared (see above); it expires by itself."
fi

log "Sealed content"
bash "$APP/scripts/server/unseal_content.sh" || log "Some sealed content could not be opened (see above)."

log "Ready-made quizzes (adds only the missing ones)"
"$PY" manage.py load_quizzes || log "Quizzes were not added (see above); the site is not affected."

log "Ready-made courses (adds only the missing ones)"
"$PY" manage.py load_courses || log "Courses were not added (see above); the site is not affected."

log "Course works and solutions by the copy checks (first time only)"
"$PY" manage.py course_recheck --once || log "Course works were not rechecked (see above); the site is not affected."
"$PY" manage.py course_give_back --once || log "Points of old course work were not given back (see above); the site is not affected."
"$PY" manage.py course_restore_old --once || log "Old course results were not given back (see above); the site is not affected."
"$PY" manage.py course_certificates_back --once || log "Course certificates were not given back (see above); the site is not affected."

log "Blanks of the next monthly olympiads (adds only the missing ones)"
# Seven months ahead, so a problem set prepared for half a year from now already has its olympiad to go into.
"$PY" manage.py create_monthly_contests --months 7 || log "The monthly olympiads were not added (see above); the site is not affected."

log "Achievements for earlier work (first time only, adds only)"
"$PY" manage.py study_backfill --once || log "Achievements were not counted (see above); the site is not affected."

log "Translations"
"$PY" - <<'PYEOF'
import os
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
for lang in ('ru', 'en', 'ky'):
    for name in ('django.po', 'djangojs.po', 'dmoj-user.po'):
        path = os.path.join('locale', lang, 'LC_MESSAGES', name)
        if os.path.isfile(path):
            with open(path, 'rb') as f:
                catalog = read_po(f)
            with open(path[:-3] + '.mo', 'wb') as f:
                write_mo(f, catalog)
PYEOF

if command -v sass >/dev/null 2>&1 && command -v postcss >/dev/null 2>&1; then
    log "Stylesheets"
    sh make_style.sh
fi

log "Static files"
"$PY" manage.py collectstatic --noinput -v 0
"$PY" manage.py compilejsi18n -v 0 || true

log "Restart"
$RESTART

log "Health check"
for i in $(seq 1 30); do
    code=$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: olymp.oshsu.kg' "$SITE" || true)
    if [ "$code" = "200" ]; then
        log "OK: site answers 200. Backup: $BACKUP"
        git --git-dir="$REPO" rev-parse "$REF" > "$APP/.deployed-revision"
        # What the old workers counted until the restart, and the statistics of the Redis backups (once).
        "$PY" manage.py visit_stats_rescue --move || log "The latest visits were not moved (see above)."
        bash scripts/server/restore_visit_stats.sh || log "The earlier visit statistics were not restored (see above)."
        # Server settings kept in git (systemd units, cron, logrotate, nginx): installed when they changed.
        bash scripts/server/sync_system.sh || log "Some server settings were not updated (see above); the site is not affected."
        bash scripts/server/sync_runner.sh || log "The code runner on the judge was not updated (see above)."
        bash scripts/server/sync_judge.sh || log "The judge machine was not updated (see above); grading goes on with the old files."
        # The site works on the new code: the backup of this deploy and every other copy go, the daily set stays.
        bash scripts/server/tidy_backups.sh || log "The extra backups were kept (see above)."
        # New problem sets are added by scripts/server/autodeploy.sh in the quiet runs after the deploy,
        # so a long test generation never holds back the next update.
        "$PY" manage.py security_report || true
        exit 0
    fi
    sleep 2
done

log "The site does not answer after the deploy (last code: $code)."
log "Roll back with: scripts/rollback.sh $BACKUP"
exit 1
