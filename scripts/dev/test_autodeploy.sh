#!/bin/bash
# Tests of the decision "deploy now, wait for CI, or skip the commit" in scripts/server/autodeploy.sh.
#
#   bash scripts/dev/test_autodeploy.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
STATE=$(mktemp -d)
trap 'rm -rf "$STATE"' EXIT
# Only the function under test is taken from the script: the rest of it deploys.
eval "$(sed -n '/^# --- ci gate ---$/,/^# --- end of ci gate ---$/p' "$ROOT/scripts/server/autodeploy.sh" | tr -d '\r')"

failed=0
check() {  # check EXPECTED SHORT CI NOW
    local got
    got=$(ci_gate "$2" "$3" "$4")
    if [ "$got" != "$1" ]; then
        echo "FAIL: commit $2, CI $3 at $4: expected $1, got ${got:-nothing}"
        failed=1
    fi
}

check deploy aaa green 1000
check skip bbb red 1000
# A running CI is waited for, up to an hour.
check wait ccc pending 1000
check wait ccc pending 4599
check deploy ccc pending 4600
# It turned green or red while we waited.
check wait ddd pending 1000
check deploy ddd green 1300
check skip ddd red 1300
# GitHub cannot say: half an hour.
check wait eee unknown 1000
check wait eee unknown 2799
check deploy eee unknown 2800
# The API cannot be asked at all (network, rate limit): 15 minutes counted from the first failure in a row,
# even when newer commits arrive meanwhile.
check wait ggg unreachable 10000
check wait hhh unreachable 10600
check deploy iii unreachable 10900
# An answer from the API ends the streak: the next outage counts from its own start.
check wait jjj pending 11000
check wait kkk unreachable 11100
check wait kkk unreachable 11999
check deploy kkk unreachable 12000
# The deploy itself clears the streak (autodeploy.sh, after the gate).
rm -f "$STATE/ci-unreachable-since"
# Red stays red even right after an outage.
check wait lll unreachable 20000
check skip lll red 20100
check wait lll unreachable 20200
# A damaged state file starts the wait again instead of breaking the script.
echo garbage > "$STATE/ci-wait-fff"
check wait fff pending 5000

[ "$failed" = 0 ] && echo "auto-deploy gate: all checks passed"
exit "$failed"
