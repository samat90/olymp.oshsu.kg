#!/bin/bash
# Tests of scripts/server/sync_judge.sh: the judges and the code runner of the editor get new executors.
# The judge machine is played by a local folder: ssh, sudo, systemctl and the site's python are stand-ins.
#
#   bash scripts/dev/test_sync_judge.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

mkdir -p "$T/bin" "$T/app/scripts/judge" "$T/judge/dmoj/executors"
for f in CSHARP.py FSHARP.py SB3.py; do echo "# $f v1" > "$T/app/scripts/judge/$f"; done
# Stand-ins. systemctl writes what it was asked to do into $T/calls; the runner start time is in $T/runner-start.
cat > "$T/bin/ssh" <<'EOF'
#!/bin/bash
while [ "${1:-}" = -o ]; do shift 2; done
shift
exec bash -c "$*"
EOF
cat > "$T/bin/sudo" <<'EOF'
#!/bin/bash
[ "$1" = -n ] && shift
exec "$@"
EOF
cat > "$T/bin/systemctl" <<EOF
#!/bin/bash
case "\$1" in
    show) cat "$T/runner-start" ;;
    list-units) echo "olymp-judge.service loaded active running" ;;
    *) echo "\$*" >> "$T/calls" ;;
esac
EOF
cat > "$T/bin/python" <<EOF
#!/bin/bash
cat "$T/busy"
EOF
chmod +x "$T/bin/"*
: > "$T/busy"

run() {
    : > "$T/calls"
    PATH="$T/bin:$PATH" OLYMP_APP="$T/app" OLYMP_PY="$T/bin/python" OLYMP_JUDGE=judge \
        OLYMP_JUDGE_SSH=ssh OLYMP_JUDGE_SERVER="$T/judge" OLYMP_JUDGE_STAMP="$T/stamp" OLYMP_JUDGE_BACKUP="$T/backup" \
        bash "$ROOT/scripts/server/sync_judge.sh" > "$T/out" 2>&1
    sed -i '/^sleep\|online/d' "$T/out"
}
failed=0
expect_calls() {  # expect_calls TEST CALLS
    local got
    got=$(tr '\n' ';' < "$T/calls")
    if [ "$got" != "$2" ]; then
        echo "FAIL: $1: expected '$2', got '$got'"
        sed 's/^/    /' "$T/out"
        failed=1
    fi
}
# The real script waits 30 s for the judges to come back: not here.
sleep() { :; }
export -f sleep

# 1. New executors: installed, the judges and the runner are restarted.
date -d '-1 hour' '+%a %F %T UTC' > "$T/runner-start"
run
expect_calls "new executors" "restart olymp-runner;restart olymp-judge.service;"
cmp -s "$T/app/scripts/judge/CSHARP.py" "$T/judge/dmoj/executors/CSHARP.py" || { echo "FAIL: CSHARP.py not installed"; failed=1; }

# 2. Nothing new and the runner started after the executors: nothing is done.
date -d '+1 minute' '+%a %F %T UTC' > "$T/runner-start"
run
expect_calls "up to date" ""

# 3. The judges got the executors earlier, but the runner still runs the old ones: only the runner is restarted.
date -d '-1 hour' '+%a %F %T UTC' > "$T/runner-start"
run
expect_calls "runner behind" "restart olymp-runner;"

# 4. The same during an olympiad: it waits.
echo olympiad > "$T/busy"
run
expect_calls "runner behind, olympiad" ""
grep -q waiting "$T/out" || { echo "FAIL: no waiting message"; failed=1; }
: > "$T/busy"

# 5. A runner that is not a systemd service (no start time): left alone.
: > "$T/runner-start"
run
expect_calls "no start time" ""

# 6. A changed executor while busy: nothing copied; later both are updated.
date -d '-1 hour' '+%a %F %T UTC' > "$T/runner-start"
echo "# CSHARP.py v2" > "$T/app/scripts/judge/CSHARP.py"
echo grading > "$T/busy"
run
expect_calls "busy" ""
: > "$T/busy"
run
expect_calls "after busy" "restart olymp-runner;restart olymp-judge.service;"

# 7. A compiler downloaded on the judge (install_rust.sh): installed in a quiet moment, then the judges and the
#    runner restart to load its executor; the next run does nothing.
cat > "$T/app/scripts/judge/install_tool.sh" <<STUB
#!/bin/bash
if [ "\${1:-}" = --check ]; then [ -f "$T/judge/tool" ]; exit; fi
[ -f "$T/tool-fail" ] && { echo "download failed"; exit 1; }
touch "$T/judge/tool"
STUB
export OLYMP_JUDGE_TOOLCHAINS=scripts/judge/install_tool.sh
date -d '+1 minute' '+%a %F %T UTC' > "$T/runner-start"
echo olympiad > "$T/busy"
run
expect_calls "compiler, olympiad" ""
[ -f "$T/judge/tool" ] && { echo "FAIL: compiler installed during an olympiad"; failed=1; }
: > "$T/busy"
touch "$T/tool-fail"
run
expect_calls "compiler download failed" "restart olymp-runner;restart olymp-judge.service;"
grep -q "install failed" "$T/out" || { echo "FAIL: no message about the failed install"; failed=1; }
grep -qx "install_tool missing" "$T/judge/dmoj/executors/.toolchains" || { echo "FAIL: .toolchains not written"; failed=1; }
date -d '+1 minute' '+%a %F %T UTC' > "$T/runner-start"
run
expect_calls "compiler still failing" ""
rm "$T/tool-fail"
run
expect_calls "compiler installed" "restart olymp-runner;restart olymp-judge.service;"
[ -f "$T/judge/tool" ] || { echo "FAIL: compiler not installed"; failed=1; }
grep -qx "install_tool ok" "$T/judge/dmoj/executors/.toolchains" || { echo "FAIL: .toolchains not updated"; failed=1; }
date -d '+1 minute' '+%a %F %T UTC' > "$T/runner-start"
run
expect_calls "compiler up to date" ""

# 8. RUST.py is one of the executors that are copied.
echo "# RUST.py v1" > "$T/app/scripts/judge/RUST.py"
run
expect_calls "new RUST.py" "restart olymp-runner;restart olymp-judge.service;"
cmp -s "$T/app/scripts/judge/RUST.py" "$T/judge/dmoj/executors/RUST.py" || { echo "FAIL: RUST.py not installed"; failed=1; }

[ "$failed" = 0 ] && echo "sync_judge: all checks passed"
exit "$failed"
