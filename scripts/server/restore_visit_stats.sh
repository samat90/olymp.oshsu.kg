#!/bin/bash
# One-time recovery of the visit statistics lost to `cache.clear()` (they shared the Redis database of the
# cache until November 2026). Runs at the end of scripts/deploy.sh (as admin, needs `sudo -n`).
#
# The copies of the Redis file made by the daily backup are first set aside in KEEP, so that the next backup
# cannot remove them, and then merged into the statistics database (manage.py visit_stats_rescue --rdb).
# Merging reads only the statistics keys, takes the larger figure and never sums, so repeating it is harmless.
# The backups themselves and the database of the site are not changed.
set -uo pipefail
shopt -s nullglob

APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
BACKUPS=${OLYMP_BACKUP_ROOT:-/var/backups/olymp}
KEEP=$BACKUPS/visit-stats-20261129
DONE=${OLYMP_VISIT_RESTORE_DONE:-/home/admin/.autodeploy/visit-stats-restored}
PY=${OLYMP_PY:-$APP/venv/bin/python}

log() { echo "[$(date +%H:%M:%S)] visit statistics: $*"; }

[ -f "$DONE" ] && exit 0
if ! sudo -n true 2>/dev/null; then
    log "admin has no sudo without a password here: nothing was restored"
    exit 1
fi

if ! sudo -n test -d "$KEEP"; then
    found=$(sudo -n find "$BACKUPS" -maxdepth 3 -type f -name 'redis*.rdb') || exit 1
    if [ -z "$found" ]; then
        log "no copies of the Redis file in $BACKUPS: nothing to restore"
        exit 0
    fi
    sudo -n mkdir -p "$KEEP.part" || exit 1
    while IFS= read -r f; do
        folder=$(basename "$(dirname "$f")")
        sudo -n cp -p "$f" "$KEEP.part/$folder-$(basename "$f")" || exit 1
    done <<< "$found"
    sudo -n mv "$KEEP.part" "$KEEP" || exit 1
    log "the copies of the Redis file are set aside in $KEEP"
fi

work=$(mktemp -d) || exit 1     # only admin can enter it
trap 'rm -rf "$work"' EXIT
copies=$(sudo -n find "$KEEP" -type f -name '*.rdb' | sort)
while IFS= read -r f; do
    [ -n "$f" ] || continue
    sudo -n cat "$f" > "$work/$(basename "$f")" || exit 1
done <<< "$copies"
files=("$work"/*.rdb)
[ ${#files[@]} -gt 0 ] || { log "$KEEP is empty: nothing to restore"; exit 0; }

cd "$APP" || exit 1
if "$PY" manage.py visit_stats_rescue --rdb "${files[@]}"; then
    mkdir -p "$(dirname "$DONE")" && touch "$DONE"
    log "restored from ${#files[@]} copies"
else
    log "some copies were not read (see above), the next deploy tries again"
    exit 1
fi
