#!/bin/bash
# Installs the server settings that are kept in git, so that they change through GitHub like the code.
# Runs at the end of scripts/deploy.sh on olymp.oshsu.kg (as admin, needs `sudo -n`), or by hand:
#
#   bash scripts/server/sync_system.sh            # install what changed
#   bash scripts/server/sync_system.sh --check    # only show what differs, change nothing
#
# What is installed:
#   - the systemd units of the web machine from scripts/systemd/ (list WEB_UNITS below);
#   - every file under server-config/web/, to the same path from / (for example
#     server-config/web/etc/cron.d/olymp-health -> /etc/cron.d/olymp-health).
# Addresses of the university network are filled in from the machine's own file (scripts/server/network.sh).
# Only files that differ are touched; the old file is kept in /var/backups/olymp/system/<date>/.
# nginx settings are checked with `nginx -t` before the reload; if the check fails, the old files are
# put back and nginx keeps running as before. Secrets (dmoj/local_settings.py, keys) are never in git.
set -uo pipefail

APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
ROOT=${OLYMP_SYSTEM_ROOT:-}            # tests install into a scratch folder instead of /
BACKUP=${OLYMP_SYSTEM_BACKUPS:-$ROOT/var/backups/olymp/system}/$(date +%Y%m%d-%H%M%S)
CHECK=0
[ "${1:-}" = "--check" ] && CHECK=1
WEB_UNITS="olymp-web.service olymp-quiz.service olymp-bridge.service olymp-event.service
           olymp-autodeploy.service olymp-autodeploy.timer olymp-bridge-firewall.service
           olymp-publish-problems.service olymp-publish-problems.timer"
# Services that are switched on (enable --now) the first time they arrive from git.
START_UNITS="olymp-quiz.service"

log() { echo "[$(date +%H:%M:%S)] system: $*"; }
if [ -z "$ROOT" ]; then
    SUDO="sudo -n"
    if [ "$CHECK" = 0 ] && ! sudo -n true 2>/dev/null; then
        log "admin has no sudo without a password here: server settings were not updated"
        exit 1
    fi
else
    SUDO=""
fi

# shellcheck source=scripts/server/network.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/network.sh"
[ "$CHECK" = 1 ] || bootstrap_network_web
load_network
rendered=$(mktemp -d)
trap 'rm -rf "$rendered"' EXIT

# Pairs "source destination".
pairs=()
for unit in $WEB_UNITS; do
    [ -f "$APP/scripts/systemd/$unit" ] && pairs+=("$APP/scripts/systemd/$unit $ROOT/etc/systemd/system/$unit")
done
if [ -d "$APP/server-config/web" ]; then
    while IFS= read -r -d '' f; do
        rel=${f#"$APP/server-config/web"}
        case "$rel" in */README.md) continue ;; esac
        pairs+=("$f $ROOT$rel")
    done < <(find "$APP/server-config/web" -type f -print0 | sort -z)
fi

changed_systemd=0 changed_nginx=0 changed_sysctl=0 changed_pg=0 status=0
installed=()
for pair in "${pairs[@]}"; do
    src=${pair%% *} dst=${pair#* }
    if needs_render "$src"; then
        out="$rendered/$(printf '%s' "$dst" | tr '/' '_')"
        if ! render "$src" > "$out"; then
            log "skipped $dst: the machine's addresses are not known ($NETWORK_FILE)"
            status=1
            continue
        fi
        src=$out
    fi
    if $SUDO test -f "$dst" && $SUDO cmp -s "$src" "$dst"; then
        continue
    fi
    if [ "$CHECK" = 1 ]; then
        echo "differs: $dst"
        $SUDO test -f "$dst" && $SUDO diff -u "$dst" "$src" | head -40
        continue
    fi
    if $SUDO test -f "$dst"; then
        $SUDO mkdir -p "$BACKUP$(dirname "$dst")"
        $SUDO cp -p "$dst" "$BACKUP$dst"
    fi
    mode=644
    case "$dst" in */bin/*|*.sh) mode=755 ;; esac
    if $SUDO install -D -m "$mode" "$src" "$dst"; then
        log "installed $dst"
        installed+=("$dst")
        case "$dst" in
            */systemd/system/*) changed_systemd=1 ;;
            */nginx/*) changed_nginx=1 ;;
            */sysctl.d/*) changed_sysctl=1 ;;
            */postgresql/*) changed_pg=1 ;;
        esac
    else
        log "could not install $dst"; status=1
    fi
done

[ "$CHECK" = 1 ] && exit 0
[ -n "$ROOT" ] && exit $status

if [ "$changed_systemd" = 1 ]; then
    $SUDO systemctl daemon-reload && log "systemd reloaded"
    for unit in $START_UNITS; do
        if $SUDO test -f "/etc/systemd/system/$unit" && ! systemctl is-enabled -q "$unit" 2>/dev/null; then
            $SUDO systemctl enable --now "$unit" && log "started $unit" || { log "could not start $unit"; status=1; }
        fi
    done
fi
if [ "$changed_sysctl" = 1 ]; then
    $SUDO sysctl -q --system && log "kernel settings applied" || { log "could not apply kernel settings"; status=1; }
fi
# A reload applies the logging settings; shared_buffers and max_connections wait for a restart of PostgreSQL,
# which is never done here (it would break every open connection in the middle of the day).
if [ "$changed_pg" = 1 ]; then
    $SUDO systemctl reload postgresql && log "PostgreSQL settings reloaded" || { log "could not reload PostgreSQL"; status=1; }
fi
if [ "$changed_nginx" = 1 ]; then
    if $SUDO nginx -t 2>&1 | sed 's/^/    /'; [ "${PIPESTATUS[0]}" = 0 ]; then
        $SUDO systemctl reload nginx && log "nginx reloaded"
    else
        log "nginx rejected the new settings, putting the old ones back"
        for dst in "${installed[@]}"; do
            case "$dst" in */nginx/*)
                if $SUDO test -f "$BACKUP$dst"; then $SUDO cp -p "$BACKUP$dst" "$dst"; else $SUDO rm -f "$dst"; fi ;;
            esac
        done
        $SUDO nginx -t > /dev/null 2>&1 && log "old nginx settings are valid again"
        status=1
    fi
fi
[ ${#installed[@]} = 0 ] && log "nothing to update"
# Only the newest backup of the old settings stays (the one just made), when everything went well.
if [ "$status" = 0 ] && $SUDO test -d "$BACKUP"; then
    $SUDO find "$(dirname "$BACKUP")" -mindepth 1 -maxdepth 1 -type d ! -path "$BACKUP" -exec rm -rf {} +
fi
exit $status
