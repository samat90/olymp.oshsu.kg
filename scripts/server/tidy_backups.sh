#!/bin/bash
# Leaves one backup on the servers: the daily set in /var/backups/olymp/daily (olymp-backup.sh, every night
# at 03:00 in Bishkek; it makes the new set, checks it and removes the previous one).
# Runs at the end of a successful scripts/deploy.sh, when the site already works on the new code, or by hand:
#
#   bash scripts/server/tidy_backups.sh
#   OLYMP_TIDY_DRY_RUN=1 bash scripts/server/tidy_backups.sh     # only show what would be removed
#
# Removed: everything in /var/backups/olymp except daily/ (the backup made by this deploy and older ones,
# copies of replaced settings, copies made by hand) and, on the judge, the copies of replaced files and of the
# database backups. When daily/ has no database dump yet, the newest deploy backup stays, so that one copy
# is always there. What was removed and what is left goes to the site settings (MiscConfig "server_backups",
# in the admin) and to the deploy log.
set -uo pipefail
shopt -s nullglob

APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
PY=${OLYMP_PY:-$APP/venv/bin/python}
ROOT=${OLYMP_BACKUP_ROOT:-/var/backups/olymp}
# shellcheck source=scripts/server/network.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/network.sh"
load_network
JUDGE=${OLYMP_JUDGE:-admin@${OLYMP_JUDGE_IP:-}}
SSH=${OLYMP_JUDGE_SSH:-ssh -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new}
JUDGE_DIRS=${OLYMP_JUDGE_BACKUP_DIRS:-/home/admin/judge-backup /home/admin/olymp-runner/backup /home/admin/olymp-backups}
SUDO=${OLYMP_TIDY_SUDO-sudo -n}
DRY=${OLYMP_TIDY_DRY_RUN:-0}
FALLBACK=${OLYMP_BACKUPS_FALLBACK:-$HOME/olymp-deploy-backups}

log() { echo "[$(date +%H:%M:%S)] backups: $*"; }
size_kb() { $SUDO du -sk "$@" 2>/dev/null | awk '{s += $1} END {print s + 0}'; }

daily=$ROOT/daily
if ! $SUDO test -d "$daily"; then
    log "ERROR: $daily is missing, nothing is removed"
    exit 1
fi
dumps=$($SUDO find "$daily" -maxdepth 1 -name 'db-[0-9]*-[0-9]*.dump' -size +0 2>/dev/null | wc -l)

removed=()
freed=0
while IFS= read -r path; do
    [ -n "$path" ] || continue
    kb=$(size_kb "$path"); freed=$((freed + kb)); removed+=("${path#"$ROOT"/}")
    [ "$DRY" = 1 ] || $SUDO rm -rf -- "$path"
done < <($SUDO find "$ROOT" -mindepth 1 -maxdepth 1 ! -name daily ! -name deploy 2>/dev/null | sort)
# The deploy folder itself stays (admin makes its backups there; /var/backups/olymp belongs to root), and so do
# the backups admin keeps in its home when that folder cannot be made (scripts/deploy.sh), except the newest one
# while the daily set has no database dump.
for dir_root in "$ROOT/deploy" "$FALLBACK"; do
    [ -d "$dir_root" ] || $SUDO test -d "$dir_root" || continue
    newest=$($SUDO find "$dir_root" -mindepth 1 -maxdepth 1 -type d -name '[0-9]*-[0-9]*' 2>/dev/null | sort | tail -n 1)
    while IFS= read -r dir; do
        [ -n "$dir" ] || continue
        if [ "$dumps" = 0 ] && [ "$dir" = "$newest" ]; then
            log "no database dump in $daily yet, the deploy backup ${newest##*/} is kept"
            continue
        fi
        kb=$(size_kb "$dir"); freed=$((freed + kb)); removed+=("${dir#"$ROOT"/}")
        [ "$DRY" = 1 ] || $SUDO rm -rf -- "$dir"
    done < <($SUDO find "$dir_root" -mindepth 1 -maxdepth 1 2>/dev/null | sort)
done

for item in "${removed[@]}"; do
    case $item in /*) ;; *) item=$ROOT/$item ;; esac
    log "$([ "$DRY" = 1 ] && echo 'would remove' || echo removed) $item"
done

judge_freed=""
if [ -n "$JUDGE" ] && $SSH "$JUDGE" true 2>/dev/null; then
    # On the judge: the size of what is removed, in KB.
    judge_freed=$($SSH "$JUDGE" "s=0; for d in $JUDGE_DIRS; do [ -d \"\$d\" ] || continue
        k=\$(find \"\$d\" -mindepth 1 -maxdepth 1 -exec du -sk {} + 2>/dev/null | awk '{t += \$1} END {print t + 0}')
        s=\$((s + k)); [ $DRY = 1 ] || find \"\$d\" -mindepth 1 -maxdepth 1 -exec rm -rf {} + 2>/dev/null
    done; echo \$s" 2>/dev/null | tail -n 1)
    log "judge: $([ "$DRY" = 1 ] && echo 'would free' || echo freed) ${judge_freed:-0} KB"
else
    log "judge: no SSH access, its copies are left for the next deploy"
fi

kept=()
while IFS= read -r line; do
    [ -n "$line" ] && kept+=("$line")
done < <($SUDO find "$daily" -maxdepth 1 -type f -printf '%f %s\n' 2>/dev/null | sort)
disk=$(df -h / 2>/dev/null | awk 'NR == 2 {print $4 " free of " $2}')
log "freed $freed KB here; kept: ${#kept[@]} file(s) in $daily; disk: $disk"

[ "$DRY" = 1 ] && exit 0
# The record for the admin (Site settings -> MiscConfig, key server_backups).
if [ -x "$PY" ]; then
    TIDY_TIME=$(date '+%F %T %Z') TIDY_FREED=$freed TIDY_JUDGE=${judge_freed:-} TIDY_DISK=$disk \
    TIDY_REMOVED=$(printf '%s\n' "${removed[@]}") TIDY_KEPT=$(printf '%s\n' "${kept[@]}") TIDY_DUMPS=$dumps \
    "$PY" "$APP/manage.py" shell -c "
import json, os
from judge.models import MiscConfig
lines = lambda key: [x for x in os.environ.get(key, '').split('\n') if x]
old = MiscConfig.objects.filter(key='server_backups').values_list('value', flat=True).first()
try:
    total = int(json.loads(old).get('freed_total_kb', 0)) if old else 0
except (ValueError, AttributeError):
    total = 0
freed = int(os.environ['TIDY_FREED']) + int(os.environ.get('TIDY_JUDGE') or 0)
value = dict(time=os.environ['TIDY_TIME'], schedule='every night at 03:00 Bishkek (21:00 UTC)',
             freed_kb=int(os.environ['TIDY_FREED']), judge_freed_kb=os.environ.get('TIDY_JUDGE') or None,
             freed_total_kb=total + freed, removed=lines('TIDY_REMOVED'), kept=lines('TIDY_KEPT'),
             daily_dumps=int(os.environ['TIDY_DUMPS']), disk=os.environ.get('TIDY_DISK', ''))
MiscConfig.objects.update_or_create(key='server_backups', defaults={'value': json.dumps(value, ensure_ascii=False)})
" 2>&1 | tail -n 3 || log "WARN: the record for the admin was not written"
fi
exit 0
