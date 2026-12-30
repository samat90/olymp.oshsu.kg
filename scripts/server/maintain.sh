#!/bin/bash
# Keeps the three machines clean, updates and reboots them when a commit asks for it. Runs as root.
#
#   olymp.oshsu.kg:    /etc/cron.d/olymp-maintain, every 10 minutes: maintain.sh web
#                      (also looks after the judge machine over the SSH access of sync_judge.sh)
#   projects: olymp-maintain.timer (server-config/projects, installed by hand once): maintain.sh projects
#   by hand:           sudo bash scripts/server/maintain.sh web|projects|light|update
#
# Clean-up, on every machine (the judge included), after every deploy and at least once an hour:
#   apt download cache, old kernels (only linux-image/headers/modules packages that apt itself calls unneeded,
#   never the running kernel), system journal older than 14 days, rotated logs older than 30 days, old files in
#   /tmp and /var/tmp (systemd-tmpfiles), pip/npm caches, Docker build cache older than 3 days and untagged
#   images (containers, volumes and tagged images stay). Never while packages are being installed.
# Once a night (04:00 in Bishkek) on the site and the judge also the full scripts/server/cleanup.sh (deploy
# backups, git gc, problem-set leftovers, expired sessions, VACUUM ANALYZE).
#
# Updates and reboot only on request: server-config/reboot.request names a new id and the machines. Each machine
# reboots once per id, as soon as nothing runs: no packages being installed, no auto-deploy or backup (nor in the half hour before
# the nightly one), and on olymp and the judge no olympiad running or starting within 2 hours, no quiz game, nothing
# being graded. Just before its reboot the machine installs all waiting apt updates, the new kernel included, and is
# cleaned; when they fail to install it does not reboot and tries again on the next run. The judge goes first;
# the site waits until the judge has been back for 10 minutes with a judge online (or 30 minutes have passed), so
# the two are never down together. After a reboot the next run checks that the services came back (a failed one
# is restarted once) and reports it.
#
# Log: /var/log/olymp/maintain.log. Telegram (optional): /etc/olymp-monitor.env, as healthcheck.sh.
# Hold back requested reboots on one machine: sudo touch /etc/olymp/reboot.paused
set -uo pipefail

ROLE=${1:-}
case "$ROLE" in web|projects|light|update) ;; *) echo "usage: maintain.sh web|projects|light|update"; exit 2 ;; esac
TEST=${OLYMP_MAINTAIN_TEST:-}
[ -n "$TEST" ] || [ "$(id -u)" = 0 ] || { echo "run as root"; exit 2; }

HERE=$(cd "$(dirname "$0")" && pwd)
if [ "$ROLE" = projects ]; then
    APP=${OLYMP_APP:-/srv/olymp.oshsu.kg}
    REVISION=${OLYMP_DEPLOYED_REVISION:-/home/admin/.autodeploy/deployed-revision}
else
    APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
    REVISION=${OLYMP_DEPLOYED_REVISION:-$APP/.deployed-revision}
fi
REQUEST=${OLYMP_REBOOT_REQUEST:-$APP/server-config/reboot.request}
PY=${OLYMP_PY:-$APP/venv/bin/python}
STATE=${OLYMP_MAINTAIN_STATE:-/var/lib/olymp-maintain}
PAUSED=${OLYMP_REBOOT_PAUSED:-/etc/olymp/reboot.paused}
# "light" and "update" come to the judge over ssh as this one file: there is no network.sh next to it, nor a need of it.
if [ "$ROLE" = web ] || [ "$ROLE" = projects ]; then
    # shellcheck source=scripts/server/network.sh
    . "$HERE/network.sh"
    load_network
fi
JUDGE=${OLYMP_JUDGE:-admin@${OLYMP_JUDGE_IP:-}}
SSH=${OLYMP_JUDGE_SSH:-ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=30 -o ServerAliveCountMax=4 -o StrictHostKeyChecking=accept-new}
FULL_HOUR=${OLYMP_FULL_CLEANUP_HOUR:-22}  # UTC: 04:00 in Bishkek, after the 03:00 backup
NOW=${OLYMP_MAINTAIN_NOW:-$(date +%s)}
HOUR=${OLYMP_MAINTAIN_HOUR:-$(date -u +%H)}
DAY=${OLYMP_MAINTAIN_DAY:-$(date -u +%F)}
BACKUP_AT=1260  # minutes after 00:00 UTC: 21:00, 03:00 in Bishkek (server-config/web/etc/cron.d/olymp-backup)
BACKUP_MARGIN=30
[ -f /etc/olymp-monitor.env ] && [ -z "$TEST" ] && . /etc/olymp-monitor.env

log() { echo "[$(date '+%F %T')] maintain $ROLE: $*"; }
notify() {
    log "$1"
    if [ -n "${TELEGRAM_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT:-}" ]; then
        curl -s -m 15 "https://api.telegram.org/bot$TELEGRAM_TOKEN/sendMessage" \
            --data-urlencode "chat_id=$TELEGRAM_CHAT" --data-urlencode "text=$1" > /dev/null || true
    fi
}
# In tests the acts that change a machine are only written down.
act() { if [ -n "$TEST" ]; then echo "$*" >> "$STATE/calls"; else "$@"; fi; }
uptime_s() { if [ -n "${OLYMP_UPTIME:-}" ]; then echo "$OLYMP_UPTIME"; else cut -d. -f1 /proc/uptime; fi; }
# Commands of the site run as admin, like everywhere else on olymp.
as_admin() {
    if [ -z "$TEST" ] && [ "$(id -u)" = 0 ]; then runuser -u admin -- "$@"; else "$@"; fi
}
judge_ssh() { as_admin $SSH "$JUDGE" "$@"; }

# Prints why packages cannot be touched now, nothing when they can.
apt_busy() {
    pgrep -x 'apt|apt-get|dpkg|aptitude' > /dev/null 2>&1 && { echo "packages are being installed"; return; }
    # Not by the process name: it is the same for unattended-upgrade-shutdown, which always runs and only waits.
    # [u] keeps the shell that carries this very line over ssh from matching itself.
    pgrep -f '[u]nattended-upgrade( |$)' > /dev/null 2>&1 && { echo "packages are being installed"; return; }
    if command -v fuser > /dev/null 2>&1; then
        fuser /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock > /dev/null 2>&1 && echo "the package database is locked"
    fi
}

# --- old kernels ---
# old_kernels RUNNING: reads `apt-get -s autoremove --purge` and prints the kernel packages it would remove,
# never one of the running kernel and never anything that is not a kernel.
old_kernels() {
    awk '/^Purg|^Remv/ {print $2}' |
        grep -E '^linux-(image|headers|modules|modules-extra|tools|hwe-[0-9.]+-(image|headers|tools))-[0-9]' |
        grep -vF -- "$1" | tr '\n' ' ' | sed 's/ $//'
}
# --- end of old kernels ---

light_cleanup() {
    local before after kernels
    if [ -n "$TEST" ]; then echo "cleanup" >> "$STATE/calls"; return; fi
    before=$(df -Pk / | awk 'NR == 2 {print $4}')
    if [ -z "$(apt_busy)" ]; then
        apt-get -qq clean 2>/dev/null
        kernels=$(apt-get -s autoremove --purge 2>/dev/null | old_kernels "$(uname -r)")
        if [ -n "$kernels" ]; then
            # shellcheck disable=SC2086  # one word per package
            DEBIAN_FRONTEND=noninteractive apt-get -y -qq purge $kernels > /dev/null 2>&1 &&
                log "old kernels removed: $kernels"
        fi
    fi
    journalctl --vacuum-time=14d --vacuum-size=500M > /dev/null 2>&1
    find /var/log -type f \( -name '*.gz' -o -name '*.[0-9]' -o -name '*.old' \) -mtime +30 -delete 2>/dev/null
    systemd-tmpfiles --clean > /dev/null 2>&1
    rm -rf /root/.cache/pip /home/*/.cache/pip /root/.npm/_cacache /home/*/.npm/_cacache 2>/dev/null
    if command -v docker > /dev/null 2>&1 && docker info > /dev/null 2>&1; then
        docker builder prune -f --filter until=72h > /dev/null 2>&1
        docker image prune -f > /dev/null 2>&1
    fi
    after=$(df -Pk / | awk 'NR == 2 {print $4}')
    if [ -n "$before" ] && [ -n "$after" ] && [ $((after - before)) -gt 10240 ]; then
        log "freed $(( (after - before) / 1024 )) MB, free now $(( after / 1048576 )) GB"
    fi
}

# Installs every waiting apt update (new kernels too; nothing is ever removed for them, changed settings are kept).
# needrestart stays quiet: the reboot that follows restarts everything.
install_updates() {
    if [ -n "$TEST" ]; then echo "updates" >> "$STATE/calls"; [ ! -f "$STATE/updates-fail" ]; return; fi
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1
    export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
    local opts=(-y -qq -o DPkg::Lock::Timeout=300 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
    dpkg --configure -a < /dev/null > /dev/null &&
        apt-get "${opts[@]}" update < /dev/null > /dev/null &&
        apt-get "${opts[@]}" --with-new-pkgs upgrade < /dev/null > /dev/null
}
[ "$ROLE" = light ] && { light_cleanup; exit 0; }
[ "$ROLE" = update ] && { install_updates || exit 1; light_cleanup; exit 0; }

mkdir -p "$STATE"
exec 9> "$STATE/lock"
flock -n 9 || exit 0

# Clean-up is due after a new deploy and once an hour.
cleanup_due() {
    local rev last
    rev=$(cat "$REVISION" 2>/dev/null)
    last=$(cat "$STATE/cleaned-at" 2>/dev/null || echo 0)
    [ "$rev" != "$(cat "$STATE/cleaned-revision" 2>/dev/null)" ] || [ $((NOW - last)) -ge 3600 ]
}
cleaned() {
    echo "$NOW" > "$STATE/cleaned-at"
    cat "$REVISION" > "$STATE/cleaned-revision" 2>/dev/null
}

# request_field id|machines: from the request of the deployed revision.
request_field() {
    sed -n "s/^$1=//p" "$REQUEST" 2>/dev/null | tail -n 1 | tr -d '\r' | sed 's/[[:space:]]*$//'
}
REQ_ID=$(request_field id)
REQ_MACHINES=" $(request_field machines) "
# requested MACHINE: true when the request names it and it has not rebooted for this id yet.
requested() {
    [ -n "$REQ_ID" ] && [[ "$REQ_MACHINES" == *" $1 "* ]] && [ "$(cat "$STATE/done-$1" 2>/dev/null)" != "$REQ_ID" ]
}

# --- reboot gate ---
# reboot_gate UPTIME BUSY: prints "reboot" or why it waits. A machine up for less than 10 minutes waits: it has
# just come back. Tested by scripts/dev/test_maintain.sh.
reboot_gate() {
    [ -f "$PAUSED" ] && { echo "paused by /etc/olymp/reboot.paused"; return; }
    [ "${1:-0}" -ge 600 ] 2>/dev/null || { echo "up for less than 10 minutes"; return; }
    [ -z "$2" ] || { echo "$2"; return; }
    echo reboot
}
# --- end of reboot gate ---

# update_machine MACHINE COMMAND...: installs the updates once per request; false when they failed.
update_machine() {
    local machine=$1; shift
    log "$machine: installing updates for $REQ_ID"
    if "$@"; then
        echo "$REQ_ID" > "$STATE/updated-$machine"
        log "$machine: updates installed"
        return 0
    fi
    if [ "$(cat "$STATE/update-failed-$machine" 2>/dev/null)" = "$REQ_ID" ]; then
        log "$machine: updates failed again"
    else
        echo "$REQ_ID" > "$STATE/update-failed-$machine"
        notify "$machine: обновления не установились, перезагрузка отложена"
    fi
    return 1
}
# ready_to_reboot MACHINE UPTIME_COMMAND BUSY_COMMAND UPDATE_COMMAND: installs the updates when nothing runs, then
# asks once more (a quiz game may have begun meanwhile). True when the machine may go down now.
ready_to_reboot() {
    local gate
    gate=$(reboot_gate "$("$2")" "$("$3")")
    if [ "$gate" = reboot ] && [ "$(cat "$STATE/updated-$1" 2>/dev/null)" != "$REQ_ID" ]; then
        update_machine "$1" "$4" || return 1
        gate=$(reboot_gate "$("$2")" "$("$3")")
    fi
    [ "$gate" = reboot ] && return 0
    log "$1: reboot $REQ_ID waits: $gate"
    return 1
}
update_self() { install_updates && light_cleanup; }

FAILED_RE='^(olymp|nginx|postgresql|redis|docker|cloudflared|ssh)'
failed_units() {
    if [ -n "$TEST" ]; then cat "$STATE/failed" 2>/dev/null; return; fi
    systemctl --failed --plain --no-legend 2>/dev/null | awk '{print $1}' | grep -E "$FAILED_RE" | tr '\n' ' '
}
# after_reboot NAME: did the services come back after the reboot this script made?
after_reboot() {
    local failed
    [ -f "$STATE/rebooted" ] || return 0
    failed=$(failed_units)
    if [ -n "$failed" ]; then
        # shellcheck disable=SC2086
        act systemctl restart $failed
        [ -n "$TEST" ] || sleep 20
        failed=$(failed_units)
    fi
    if [ -n "$failed" ]; then
        notify "$1 перезагружен, но не поднялись: $failed"
    else
        notify "$1 перезагружен, все службы работают"
    fi
    rm -f "$STATE/rebooted"
}

reboot_self() {  # reboot_self MACHINE NAME
    echo "$REQ_ID" > "$STATE/done-$1"
    touch "$STATE/rebooted"
    notify "$2: перезагрузка по запросу $REQ_ID"
    sync
    act systemctl reboot
}

# Prints why the site and the judge must not go down now, nothing when they may.
site_busy() {
    local out
    out=$(cd "$APP" && as_admin "$PY" manage.py shell -v 0 -c "
from datetime import timedelta
from django.db.models import F
from django.utils import timezone
from judge.models import Contest, Submission
from judge.utils.quiz_game import running_games
now = timezone.now()
short = dict(end_time__lte=F('start_time') + timedelta(hours=48))
why = []
if Contest.objects.filter(start_time__lte=now, end_time__gt=now, **short).exists():
    why.append('olympiad running')
elif Contest.objects.filter(start_time__gt=now, start_time__lte=now + timedelta(hours=2), **short).exists():
    why.append('olympiad starts within 2 hours')
if running_games().exists():
    why.append('quiz game')
if Submission.objects.filter(status__in=('QU', 'P', 'G'), date__gt=now - timedelta(minutes=30)).exists():
    why.append('grading')
print(', '.join(why) or 'free')" 2>/dev/null | tail -n 1)
    case "$out" in
        free) ;;
        '') echo "the database cannot be asked" ;;
        *) echo "$out" ;;
    esac
}
# backup_soon MINUTES: is it the last half hour before the nightly backup? (MINUTES after 00:00 UTC)
backup_soon() { [ "$1" -ge $((BACKUP_AT - BACKUP_MARGIN)) ] && [ "$1" -lt "$BACKUP_AT" ]; }
web_busy() {
    local why minutes
    minutes=${OLYMP_MAINTAIN_MINUTES:-$((10#$(date -u +%H) * 60 + 10#$(date -u +%M)))}
    backup_soon "$minutes" && { echo "the backup starts soon"; return; }
    why=$(apt_busy); [ -n "$why" ] && { echo "$why"; return; }
    systemctl is-active -q olymp-autodeploy.service 2>/dev/null && { echo "auto-deploy is running"; return; }
    pgrep -f olymp-backup.sh > /dev/null 2>&1 && { echo "the backup is running"; return; }
    site_busy
}
judges_online() {
    (cd "$APP" && as_admin "$PY" manage.py shell -v 0 -c "
from judge.models import Judge
print(Judge.objects.filter(online=True).count())" 2>/dev/null | tail -n 1)
}

judge_uptime() { judge_ssh 'cut -d. -f1 /proc/uptime'; }
judge_busy() {
    local why
    why=$(web_busy)
    [ -n "$why" ] || why=$(judge_ssh "$(declare -f apt_busy); apt_busy")
    echo "$why"
}
judge_update() { judge_ssh "sudo -n bash -s -- update" < "$HERE/maintain.sh" 2>&1 | sed 's/^/  judge: /'; }
# The site goes after the judge: why it still waits for it, or for anything of its own.
site_wait() {
    local since online
    if requested judge; then echo "the judge reboots first"; return; fi
    if [[ "$REQ_MACHINES" == *" judge "* ]]; then
        since=$(( NOW - $(cat "$STATE/judge-reboot-at" 2>/dev/null || echo 0) ))
        if [ "$since" -lt 600 ]; then
            echo "the judge came back less than 10 minutes ago"; return
        elif [ "$since" -lt 1800 ]; then
            online=$(judges_online)
            case "$online" in ''|*[!0-9]*|0) echo "no judge is online yet after its reboot"; return ;; esac
        fi
    fi
    web_busy
}

if [ "$ROLE" = web ]; then
    after_reboot "olymp.oshsu.kg"
    due=0; cleanup_due && due=1
    full=0
    [ "$((10#$HOUR))" = "$((10#$FULL_HOUR))" ] && [ "$(cat "$STATE/full-cleanup" 2>/dev/null)" != "$DAY" ] && full=1
    [ "$due" = 1 ] && light_cleanup

    if judge_ssh true > /dev/null 2>&1; then
        if [ -f "$STATE/judge-rebooted" ]; then
            failed=$(judge_ssh "systemctl --failed --plain --no-legend | awk '{print \$1}' | grep -E '^(olymp|ssh)' | tr '\n' ' '")
            [ -n "$failed" ] && judge_ssh "sudo -n systemctl restart $failed" > /dev/null 2>&1
            online=$(judges_online)
            if [ -n "$failed" ]; then
                notify "Сервер judge перезагружен, перезапустил: $failed (судей онлайн: ${online:-?})"
            else
                notify "Сервер judge перезагружен, судей онлайн: ${online:-?}"
            fi
            rm -f "$STATE/judge-rebooted"
        fi
        [ "$due" = 1 ] && judge_ssh "sudo -n bash -s -- light" < "$HERE/maintain.sh" 2>&1 | sed 's/^/  judge: /'
        if [ "$full" = 1 ]; then
            if [ -n "$TEST" ]; then echo "full judge" >> "$STATE/calls"
            else
                judge_ssh "sudo -n bash -s -- judge --apply" < "$HERE/cleanup.sh" > "$STATE/cleanup-judge.log" 2>&1 &&
                    log "judge: full clean-up done ($(grep '^== Total' "$STATE/cleanup-judge.log" | sed 's/^== //'))"
            fi
        fi
        if requested judge && ready_to_reboot judge judge_uptime judge_busy judge_update; then
            echo "$REQ_ID" > "$STATE/done-judge"
            # The time now, not of the start of this run: the updates took minutes.
            echo "${OLYMP_MAINTAIN_NOW:-$(date +%s)}" > "$STATE/judge-reboot-at"
            touch "$STATE/judge-rebooted"
            notify "Сервер judge: перезагрузка по запросу $REQ_ID"
            judge_ssh "sudo -n systemctl reboot" > /dev/null 2>&1
        fi
    else
        log "no SSH access to the judge"
    fi

    if [ "$full" = 1 ]; then
        if [ -n "$TEST" ]; then echo "full web" >> "$STATE/calls"
        else
            bash "$HERE/cleanup.sh" web --apply > "$STATE/cleanup-web.log" 2>&1 &&
                log "full clean-up done ($(grep '^== Total' "$STATE/cleanup-web.log" | sed 's/^== //'))"
        fi
        echo "$DAY" > "$STATE/full-cleanup"
    fi
    [ "$due" = 1 ] && cleaned

    if requested web && ready_to_reboot web uptime_s site_wait update_self; then
        reboot_self web "olymp.oshsu.kg"
    fi
fi

projects_busy() {
    local why unit
    why=$(apt_busy); [ -n "$why" ] && { echo "$why"; return; }
    [ "$(systemctl show -p ActiveState --value olymp-projects-autodeploy.service 2>/dev/null)" = activating ] &&
        { echo "auto-deploy is running"; return; }
    for unit in projects-setup projects-finish; do
        systemctl is-active -q "$unit" 2>/dev/null && { echo "$unit is running"; return; }
    done
}
if [ "$ROLE" = projects ]; then
    after_reboot "Сервер projects"
    if cleanup_due; then light_cleanup; cleaned; fi
    if requested projects && ready_to_reboot projects uptime_s projects_busy update_self; then
        reboot_self projects "Сервер projects"
    fi
fi
exit 0
