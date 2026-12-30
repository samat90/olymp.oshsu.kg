#!/bin/bash
# Brings the judge machine (the judge machine) up to date with the files of the deployed code that live there:
#   - the language executors scripts/judge/{CSHARP,FSHARP,SB3,RUST}.py -> ~/judge-server/dmoj/executors/;
#   - compilers that are downloaded on the judge itself (TOOLCHAINS below: Rust), as admin, no root needed;
#   - the judge-side systemd units from scripts/systemd/ (list JUDGE_UNITS below);
#   - every file under server-config/judge/, to the same path from / on the judge.
# Runs on olymp.oshsu.kg as admin at the end of scripts/deploy.sh and in the quiet auto-deploy runs,
# over the same SSH access as sync_runner.sh. By hand:
#
#   bash scripts/server/sync_judge.sh           # update when something changed
#   bash scripts/server/sync_judge.sh --check   # only show what differs, change nothing
#
# The judges are restarted only when no submission is being graded and no olympiad is running;
# otherwise nothing is copied and the next run tries again. The code runner of the editor loads the
# same executors once at its start, so it is restarted too whenever it started before the executors
# it uses were last changed (also when the judges got them in an earlier run). Old files go to
# /home/admin/judge-backup/<date>/ on the judge. The runner's own code is updated by sync_runner.sh.
set -uo pipefail

APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
PY=${OLYMP_PY:-$APP/venv/bin/python}
# shellcheck source=scripts/server/network.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/network.sh"
load_network
JUDGE=${OLYMP_JUDGE:-admin@${OLYMP_JUDGE_IP:-}}
SSH=${OLYMP_JUDGE_SSH:-ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=30 -o ServerAliveCountMax=4 -o StrictHostKeyChecking=accept-new}
JS=${OLYMP_JUDGE_SERVER:-/home/admin/judge-server}
STAMP_FILE=${OLYMP_JUDGE_STAMP:-/home/admin/.olymp-judge-version}
BACKUP=${OLYMP_JUDGE_BACKUP:-/home/admin/judge-backup}
EXECUTORS="CSHARP.py FSHARP.py SB3.py RUST.py"
# Installers run on the judge; each takes --check and does nothing when its compiler is already there.
TOOLCHAINS=${OLYMP_JUDGE_TOOLCHAINS:-scripts/judge/install_rust.sh}
JUDGE_UNITS="olymp-judge.service olymp-judge2.service olymp-runner.service olymp-runner-firewall.service"
CHECK=0
[ "${1:-}" = "--check" ] && CHECK=1

log() { echo "[$(date +%H:%M:%S)] judge: $*"; }

cd "$APP" || exit 1
# Bundle: files/<path on the judge>, the same layout for every kind of file.
bundle=$(mktemp -d)
trap 'rm -rf "$bundle"' EXIT
for f in $EXECUTORS; do
    [ -f "scripts/judge/$f" ] && install -D -m 644 "scripts/judge/$f" "$bundle/files$JS/dmoj/executors/$f"
done
# put SRC DEST: a copy for the judge, with the network's addresses filled in (scripts/server/network.sh).
put() {
    mkdir -p "$(dirname "$2")"
    if needs_render "$1"; then
        render "$1" > "$2" || { log "the machines' addresses are not known ($NETWORK_FILE), skipped"; exit 1; }
        chmod 644 "$2"
    else
        install -D -m 644 "$1" "$2"
    fi
}
for u in $JUDGE_UNITS; do
    [ -f "scripts/systemd/$u" ] && put "scripts/systemd/$u" "$bundle/files/etc/systemd/system/$u"
done
if [ -d server-config/judge ]; then
    while IFS= read -r -d '' f; do
        put "$f" "$bundle/files/${f#server-config/judge/}"
    done < <(find server-config/judge -type f ! -name README.md -print0)
fi

busy_now() {
    cd "$APP" && "$PY" manage.py shell -v 0 -c "
from datetime import timedelta
from django.db.models import F
from django.utils import timezone
from judge.models import Contest, Submission
now = timezone.now()
olympiad = Contest.objects.filter(start_time__lte=now, end_time__gt=now,
                                  end_time__lte=F('start_time') + timedelta(hours=48)).exists()
# Only fresh submissions count: one stuck in the queue for hours must not block the update forever.
grading = Submission.objects.filter(status__in=('QU', 'P', 'G'), date__gt=now - timedelta(minutes=30)).exists()
print('olympiad' if olympiad else 'grading' if grading else '')" 2>/dev/null || echo unknown
}

if ! $SSH "$JUDGE" true 2>/dev/null; then
    log "no SSH access to $JUDGE, skipped"
    exit 1
fi

# Compilers first: a new one becomes a changed file in the executors folder (.toolchains), so the judges and the
# runner restart and load its executor. A failed or postponed install is retried on a later run.
toolchains=
for t in $TOOLCHAINS; do
    [ -f "$t" ] || continue
    name=$(basename "$t" .sh)
    if $SSH "$JUDGE" "bash -s -- --check" < "$t" > /dev/null 2>&1; then
        toolchains="$toolchains$name ok\n"
        continue
    fi
    if [ "$CHECK" = 1 ]; then
        log "$name: not installed on the judge"
    elif [ -n "$(busy_now)" ]; then
        log "$name: waits for a quiet moment"
    elif $SSH "$JUDGE" "nice -n 19 bash -s" < "$t" 2>&1 | sed "s/^/    $name: /"; then
        log "$name: installed"
        toolchains="$toolchains$name ok\n"
        continue
    else
        log "$name: install failed (see above), grading goes on without it"
    fi
    toolchains="$toolchains$name missing\n"
done
[ -n "$toolchains" ] && install -D -m 644 /dev/null "$bundle/files$JS/dmoj/executors/.toolchains" \
    && printf "%b" "$toolchains" > "$bundle/files$JS/dmoj/executors/.toolchains"
version=$(cd "$bundle/files" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)
current=$($SSH "$JUDGE" "cat $STAMP_FILE 2>/dev/null")
# "stale" when the runner started before the newest change of the executors it uses.
RUNNER_STALE="ts=\$(systemctl show -p ActiveEnterTimestamp --value olymp-runner 2>/dev/null)
    [ -n \"\$ts\" ] || exit 0; started=\$(date -d \"\$ts\" +%s 2>/dev/null) || exit 0
    newest=\$(cd $JS/dmoj/executors && stat -c %Y $EXECUTORS 2>/dev/null | sort -n | tail -1)
    [ -n \"\$newest\" ] && [ \"\$newest\" -gt \"\$started\" ] && echo stale"
runner_only=0
if [ "$current" = "$version" ] && [ "$CHECK" = 0 ]; then
    [ "$($SSH "$JUDGE" "$RUNNER_STALE")" = stale ] || exit 0
    runner_only=1
fi

if [ "$CHECK" = 1 ]; then
    log "version here $version, on the judge ${current:-none}"
    (cd "$bundle/files" && tar cf - .) | $SSH "$JUDGE" "t=\$(mktemp -d); tar xf - -C \$t; cd \$t;
        find . -type f | while read -r f; do p=\${f#.}; if ! cmp -s \"\$f\" \"\$p\" 2>/dev/null; then
            echo \"differs: \$p\"; diff -u \"\$p\" \"\$f\" 2>/dev/null | head -30; fi; done; rm -rf \$t"
    exit 0
fi

busy=$(busy_now)
if [ -n "$busy" ]; then
    log "update $version is waiting ($busy), the next run will try again"
    exit 0
fi

if [ "$runner_only" = 1 ]; then
    if $SSH "$JUDGE" "sudo -n systemctl restart olymp-runner"; then
        log "OK: code runner restarted, it now uses the executors of version $version"
        exit 0
    fi
    log "the code runner could not be restarted (sudo without a password needed there)"
    exit 1
fi

log "installing version $version (was ${current:-none})"
# On the judge: back up what is replaced, install what differs, then reload/restart only what is needed.
if (cd "$bundle/files" && tar cf - .) | $SSH "$JUDGE" "set -u
    b=$BACKUP/\$(date +%Y%m%d-%H%M%S); t=\$(mktemp -d); tar xf - -C \$t; cd \$t
    units=0; execs=0; runner=0; sysctl=0; fail=0
    for f in \$(find . -type f | sort); do
        p=\${f#.}
        cmp -s \"\$f\" \"\$p\" 2>/dev/null && continue
        if [ -f \"\$p\" ]; then mkdir -p \"\$b\$(dirname \"\$p\")\"; cp -p \"\$p\" \"\$b\$p\" 2>/dev/null || sudo -n cp -p \"\$p\" \"\$b\$p\"; fi
        case \"\$p\" in
            /home/admin/*) install -D -m 644 \"\$f\" \"\$p\" || fail=1 ;;
            *) sudo -n install -D -m 644 \"\$f\" \"\$p\" || fail=1 ;;
        esac
        echo \"    installed \$p\"
        case \"\$p\" in
            */systemd/system/olymp-runner*) units=1; runner=1 ;;
            */systemd/system/*) units=1 ;;
            */dmoj/executors/*) execs=1 ;;
            /etc/sysctl.d/*) sysctl=1 ;;
        esac
    done
    rm -rf \$t
    # Only the newest backup stays on the judge (the one just made), when everything was installed.
    [ \$fail = 0 ] && [ -d \$b ] && find $BACKUP -mindepth 1 -maxdepth 1 -type d ! -path \$b -exec rm -rf {} + 2>/dev/null
    [ \$units = 1 ] && { sudo -n systemctl daemon-reload || fail=1; }
    [ \$sysctl = 1 ] && { sudo -n sysctl -q --system || fail=1; }
    # The runner of the editor uses the same executors.
    [ \$execs = 1 ] && runner=1
    [ \$runner = 1 ] && { sudo -n systemctl restart olymp-runner || fail=1; }
    if [ \$execs = 1 ]; then
        js=\$(systemctl list-units --plain --no-legend 'olymp-judge*.service' | awk '{print \$1}')
        sudo -n systemctl restart \$js || fail=1
        echo \"    restarted: \"\$js
    fi
    exit \$fail"; then
    $SSH "$JUDGE" "echo $version > $STAMP_FILE"
    sleep 30
    online=$(cd "$APP" && "$PY" manage.py shell -v 0 -c "
from judge.models import Judge
print(Judge.objects.filter(online=True).count())" 2>/dev/null)
    log "OK: judge files at version $version, judges online: ${online:-?}"
else
    log "some files were not installed on the judge (sudo without a password needed there), see above"
    exit 1
fi
