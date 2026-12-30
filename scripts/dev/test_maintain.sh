#!/bin/bash
# Tests of scripts/server/maintain.sh: clean-up after deploys, reboots only on request, the judge before the site,
# never while an olympiad, a quiz game or grading is on. The machines are stand-ins: ssh, systemctl, pgrep and the
# site's python only answer from files in a scratch folder, and every act is written to $T/state/calls.
#
#   bash scripts/dev/test_maintain.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
S="$T/state"
mkdir -p "$T/bin" "$T/app" "$S"

# The judge answers over "ssh" from $T/judge-*; what it is told to do goes to calls.
cat > "$T/bin/ssh" <<EOF
#!/bin/bash
shift
case "\$*" in
    true) [ -f "$T/judge-down" ] && exit 255; exit 0 ;;
    *'/proc/uptime'*) cat "$T/judge-uptime" ;;
    *'--failed'*) cat "$T/judge-failed" 2>/dev/null ;;
    *'pgrep'*) cat "$T/judge-apt" 2>/dev/null ;;
    *'bash -s -- light'*) cat > /dev/null; echo "judge cleanup" >> "$S/calls" ;;
    *'bash -s -- update'*) cat > /dev/null; echo "judge updates" >> "$S/calls"; [ ! -f "$T/judge-update-fails" ] ;;
    *'systemctl reboot'*) echo "judge reboot" >> "$S/calls" ;;
    *'systemctl restart'*) echo "judge \$(echo "\$*" | sed 's/.*sudo -n //')" >> "$S/calls" ;;
esac
EOF
cat > "$T/bin/systemctl" <<EOF
#!/bin/bash
case "\$1" in
    is-active) [ -f "$T/active-\${@: -1}" ] ;;
    show) cat "$T/projects-deploy-state" 2>/dev/null ;;
esac
EOF
cat > "$T/bin/pgrep" <<EOF
#!/bin/bash
[ -f "$T/pgrep-\$(echo "\$*" | tr -c 'a-z\n' _)" ]
EOF
printf '#!/bin/bash\nexit 1\n' > "$T/bin/fuser"
# The site's python: "busy" answers the busy question, "online" the judges count.
cat > "$T/bin/python" <<EOF
#!/bin/bash
case "\$*" in
    *Judge.objects*) cat "$T/online" ;;
    *) cat "$T/busy" ;;
esac
EOF
chmod +x "$T/bin/"*
pgrep_file() { echo "$T/pgrep-$(echo "$1" | tr -c 'a-z\n' _)"; }

reset() {
    rm -rf "$S" "$T"/active-* "$T"/pgrep-* "$T/judge-down" "$T/judge-failed" "$T/judge-apt" "$T/paused" \
        "$T/judge-update-fails"
    mkdir -p "$S"
    echo free > "$T/busy"
    echo 2 > "$T/online"
    echo 999999 > "$T/judge-uptime"
    echo rev1 > "$T/app/.deployed-revision"
    request "" "judge web projects"
}
request() {  # request ID MACHINES
    mkdir -p "$T/app/server-config"
    printf '# comment\nid=%s\nmachines=%s\n' "$1" "$2" > "$T/app/server-config/reboot.request"
}
NOW=1000000
run() {  # run ROLE [VAR=VALUE...]
    local role=$1; shift
    : > "$S/calls.new"
    [ -f "$S/calls" ] && mv "$S/calls" "$S/calls.old"
    env PATH="$T/bin:$PATH" OLYMP_MAINTAIN_TEST=1 OLYMP_APP="$T/app" OLYMP_PY="$T/bin/python" OLYMP_JUDGE=judge \
        OLYMP_JUDGE_SSH=ssh OLYMP_MAINTAIN_STATE="$S" OLYMP_REBOOT_PAUSED="$T/paused" OLYMP_UPTIME=999999 \
        OLYMP_MAINTAIN_NOW=$NOW OLYMP_MAINTAIN_HOUR=10 OLYMP_MAINTAIN_MINUTES=600 OLYMP_MAINTAIN_DAY=2026-12-28 \
        OLYMP_DEPLOYED_REVISION="$T/app/.deployed-revision" "$@" \
        bash "$ROOT/scripts/server/maintain.sh" "$role" > "$T/out" 2>&1
    touch "$S/calls"
}
failed=0
expect() {  # expect TEST CALLS
    local got
    got=$(tr '\n' ';' < "$S/calls")
    if [ "$got" != "$2" ]; then
        echo "FAIL: $1: expected '$2', got '$got'"
        sed 's/^/    /' "$T/out"
        failed=1
    fi
}
expect_log() {  # expect_log TEST TEXT
    grep -qF -- "$2" "$T/out" || { echo "FAIL: $1: no '$2' in the log"; sed 's/^/    /' "$T/out"; failed=1; }
}

# --- clean-up ---
reset
run web
expect "first run cleans both machines" "cleanup;judge cleanup;"
NOW=$((NOW + 600)); run web
expect "nothing new 10 minutes later: no clean-up" ""
echo rev2 > "$T/app/.deployed-revision"
NOW=$((NOW + 600)); run web
expect "a new deploy is cleaned at once" "cleanup;judge cleanup;"
NOW=$((NOW + 3600)); run web
expect "an hour later it is cleaned again" "cleanup;judge cleanup;"
NOW=$((NOW + 600)); run web OLYMP_MAINTAIN_HOUR=22
expect "04:00 in Bishkek: the full clean-up, once a day" "full judge;full web;"
NOW=$((NOW + 600)); run web OLYMP_MAINTAIN_HOUR=22
expect "the full clean-up is not repeated the same night" ""
touch "$T/judge-down"
NOW=$((NOW + 3600)); run web
expect "the judge is out of reach: only the site is cleaned" "cleanup;"
expect_log "the judge is out of reach" "no SSH access to the judge"

# --- no request, no reboot ---
reset; run web
expect "an empty id asks for no reboot" "cleanup;judge cleanup;"

# --- the judge first, then the site, each once per id ---
reset; request 2026-12-28a "judge web projects"
run web
expect "the judge reboots first, the site waits" "cleanup;judge cleanup;judge updates;judge reboot;"
expect_log "the site waits for the judge" "the judge came back less than 10 minutes ago"
NOW=$((NOW + 300)); run web
expect "5 minutes later the site still waits" ""
NOW=$((NOW + 600)); echo 0 > "$T/online"; run web
expect "no judge online yet: the site waits" ""
expect_log "no judge online" "no judge is online yet after its reboot"
echo 2 > "$T/online"; NOW=$((NOW + 60)); run web
expect "judges are back: the site reboots, once" "updates;cleanup;systemctl reboot;"
NOW=$((NOW + 600)); run web
expect "after the reboot nothing is repeated for the same id" ""
expect_log "the site reports it came back" "olymp.oshsu.kg перезагружен, все службы работают"
request 2026-12-28b "web"
NOW=$((NOW + 600)); run web
expect "a new id for the site alone reboots only the site" "updates;cleanup;systemctl reboot;"

# --- 30 minutes after the judge the site goes even with no judge online ---
reset; request r1 "judge web"
run web; echo 0 > "$T/online"
NOW=$((NOW + 1900)); run web
expect "after 30 minutes the site does not wait for the judges any more" "updates;cleanup;systemctl reboot;"

# --- busy: olympiad, quiz, grading, deploy, backup, packages, pause, just booted ---
for why in "olympiad running" "olympiad starts within 2 hours" "quiz game" "grading"; do
    reset; request r1 "judge web"; echo "$why" > "$T/busy"
    run web
    expect "$why: nothing reboots" "cleanup;judge cleanup;"
    expect_log "$why: the reason is logged" "$why"
done
reset; request r1 "judge web"; : > "$T/busy"
run web
expect "the database cannot be asked: nothing reboots" "cleanup;judge cleanup;"
expect_log "no database" "the database cannot be asked"
reset; request r1 "judge web"; touch "$T/active-olymp-autodeploy.service"
run web
expect "a deploy is running: nothing reboots" "cleanup;judge cleanup;"
reset; request r1 "judge web"; touch "$(pgrep_file "-f olymp-backup.sh")"
run web
expect "the backup is running: nothing reboots" "cleanup;judge cleanup;"
reset; request r1 "judge web"; echo "packages are being installed on the judge" > "$T/judge-apt"
run web
expect "the judge installs packages: it waits" "cleanup;judge cleanup;"
reset; request r1 "judge web"; touch "$T/paused"
run web
expect "paused: nothing reboots" "cleanup;judge cleanup;"
reset; request r1 "web"
run web OLYMP_UPTIME=120
expect "just booted: no second reboot" "cleanup;judge cleanup;"
reset; request r1 "judge web"; echo 300 > "$T/judge-uptime"
run web
expect "the judge has just booted: it is not rebooted again" "cleanup;judge cleanup;"
expect_log "the site waits while the judge is not done" "the judge reboots first"
reset; request r1 "judge web"
echo "olympiad running" > "$T/busy"; run web
echo free > "$T/busy"; NOW=$((NOW + 600)); run web
expect "the olympiad is over: the judge reboots now" "judge updates;judge reboot;"

# --- unattended-upgrade at work counts, its helper that always waits for a shutdown does not ---
upgrader=$(sed -n "s/.*pgrep -f '\(\[u\][^']*\)'.*/\1/p" "$ROOT/scripts/server/maintain.sh")
for line in "/usr/bin/python3 /usr/bin/unattended-upgrade" "/usr/bin/python3 /usr/bin/unattended-upgrade --download-only"; do
    echo "$line" | grep -qE -- "$upgrader" || { echo "FAIL: not seen as an upgrade: $line"; failed=1; }
done
for line in "/usr/bin/python3 /usr/share/unattended-upgrades/unattended-upgrade-shutdown --wait-for-signal" \
            "bash -c pgrep -f '$upgrader'"; do
    [ -n "$upgrader" ] && ! echo "$line" | grep -qE -- "$upgrader" || { echo "FAIL: taken for an upgrade: $line"; failed=1; }
done

# --- updates before the reboot ---
reset; request u1 "judge web"; touch "$T/judge-update-fails"
run web
expect "the judge's updates failed: nothing reboots" "cleanup;judge cleanup;judge updates;"
expect_log "the failure is reported" "judge: обновления не установились"
rm -f "$T/judge-update-fails"; NOW=$((NOW + 600)); run web
expect "the next run installs them and reboots" "judge updates;judge reboot;"
reset; request u2 "web"; touch "$S/updates-fail"
run web
expect "the site's updates failed: it does not reboot" "cleanup;judge cleanup;updates;"
reset; request u3 "web"; echo u3 > "$S/updated-web"
run web
expect "updates of this request are in: only the reboot is left" "cleanup;judge cleanup;systemctl reboot;"
# A quiz game begins while the updates are being installed: the reboot waits, the updates are not repeated.
reset; request u4 "web"
printf '#!/bin/bash\n[ -f "%s" ] && grep -q "^updates" "%s" && echo "quiz game" || echo free\n' "$S/calls" "$S/calls" > "$T/bin/python-late"
chmod +x "$T/bin/python-late"
run web OLYMP_PY="$T/bin/python-late"
expect "a quiz game began meanwhile: no reboot" "cleanup;judge cleanup;updates;cleanup;"
expect_log "the reason is logged" "quiz game"
NOW=$((NOW + 600)); run web
expect "the game is over: the reboot, without a second update" "systemctl reboot;"
for m in 1230 1259; do
    reset; request u5 "judge web"
    run web OLYMP_MAINTAIN_MINUTES=$m
    expect "minute $m, just before the backup: nothing begins" "cleanup;judge cleanup;"
done
reset; request u5 "judge"
run web OLYMP_MAINTAIN_MINUTES=1229
expect "31 minutes before the backup it may go" "cleanup;judge cleanup;judge updates;judge reboot;"
# The judge gets this file alone over ssh: no other file may be asked for.
out=$(cd "$T" && env PATH="$T/bin:$PATH" OLYMP_MAINTAIN_TEST=1 OLYMP_MAINTAIN_STATE="$S" bash -s -- update < "$ROOT/scripts/server/maintain.sh" 2>&1) ||
    { echo "FAIL: update over ssh"; failed=1; }
[ -z "$out" ] || { echo "FAIL: update over ssh says: $out"; failed=1; }

# --- after a reboot a failed service is restarted ---
reset; request r1 "web"; run web
echo "olymp-web.service " > "$S/failed"; NOW=$((NOW + 600)); run web
expect "a failed service is restarted after the reboot" "systemctl restart olymp-web.service;"
expect_log "and reported" "не поднялись: olymp-web.service"
reset; request r1 "judge"; run web
echo "olymp-judge.service" > "$T/judge-failed"; NOW=$((NOW + 600)); run web
expect "a failed judge service is restarted" "judge systemctl restart olymp-judge.service;"

# --- projects ---
reset; request p1 "judge web projects"
run projects
expect "projects cleans and reboots on request" "cleanup;updates;cleanup;systemctl reboot;"
NOW=$((NOW + 600)); run projects
expect "projects: once per id" ""
reset; request p1 "projects"; touch "$T/active-projects-setup"
run projects
expect "projects waits for its setup" "cleanup;"
expect_log "setup" "projects-setup is running"
reset; request p1 "projects"; echo activating > "$T/projects-deploy-state"
run projects
expect "projects waits for its deploy" "cleanup;"
rm -f "$T/projects-deploy-state"
reset; request p1 "judge web"
run projects
expect "projects is not in the request" "cleanup;"
reset; request p1 "projects"; touch "$(pgrep_file "-x apt|apt-get|dpkg|aptitude")"
run projects
expect "projects: packages are being installed" "cleanup;"

# --- old kernels ---
# shellcheck disable=SC1090
source <(sed -n '/^# --- old kernels ---$/,/^# --- end of old kernels ---$/p' "$ROOT/scripts/server/maintain.sh")
apt_out='Purg linux-image-6.8.0-45-generic [6.8.0-45.45]
Purg linux-modules-6.8.0-45-generic [6.8.0-45.45]
Purg linux-headers-6.8.0-45 [6.8.0-45.45]
Purg linux-image-6.8.0-51-generic [6.8.0-51.52]
Purg python3-yaml [6.0.1-2]
Remv libfoo1 [1.0]
Inst nothing'
got=$(echo "$apt_out" | old_kernels 6.8.0-51-generic)
want="linux-image-6.8.0-45-generic linux-modules-6.8.0-45-generic linux-headers-6.8.0-45"
[ "$got" = "$want" ] || { echo "FAIL: old kernels: expected '$want', got '$got'"; failed=1; }
got=$(echo "Purg python3-yaml [1]" | old_kernels 6.8.0-51-generic)
[ -z "$got" ] || { echo "FAIL: non-kernel packages are never removed, got '$got'"; failed=1; }

# --- the files that install it ---
grep -q 'maintain.sh web' "$ROOT/server-config/web/etc/cron.d/olymp-maintain" || { echo "FAIL: cron line"; failed=1; }
grep -q '^id=$' "$ROOT/server-config/reboot.request" || { echo "FAIL: the request in git must be empty unless a reboot is wanted now"; }
bash -n "$ROOT/scripts/server/maintain.sh" || failed=1

[ "$failed" = 0 ] && echo "OK: maintain.sh"
exit "$failed"
