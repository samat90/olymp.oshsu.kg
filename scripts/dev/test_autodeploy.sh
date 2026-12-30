#!/bin/bash
# Tests of the decision "deploy now, wait for CI, or skip the commit" in scripts/server/autodeploy.sh.
#
#   bash scripts/dev/test_autodeploy.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
STATE=$(mktemp -d)
trap 'rm -rf "$STATE"' EXIT
# Only the functions under test are taken from the script: the rest of it deploys.
eval "$(sed -n '/^# --- ci gate ---$/,/^# --- end of ci gate ---$/p' "$ROOT/scripts/server/autodeploy.sh" | tr -d '\r')"
eval "$(sed -n '/^# --- signatures ---$/,/^# --- end of signatures ---$/p' "$ROOT/scripts/server/autodeploy.sh" | tr -d '\r')"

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

# Signatures: every commit between the deployed one and the new one has to be signed by a trusted key.
W="$STATE/repo"
# Only git's own defaults: no signing program or identity from this machine's settings.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
git init -q "$W"
ssh-keygen -q -t ed25519 -N '' -C test -f "$STATE/key"
ssh-keygen -q -t ed25519 -N '' -C other -f "$STATE/other"
echo "deploy@test $(cat "$STATE/key.pub")" > "$STATE/signers"
G="git --git-dir=$W/.git"
commit() {  # commit KEY|none MESSAGE
    if [ "$1" = none ]; then
        git -C "$W" -c user.name=t -c user.email=t@t commit -q --allow-empty -m "$2"
    else
        git -C "$W" -c user.name=t -c user.email=t@t -c gpg.format=ssh -c user.signingkey="$STATE/$1" \
            commit -q -S --allow-empty -m "$2"
    fi
    git -C "$W" rev-parse HEAD
}
signed() {  # signed EXPECTED_FIRST_UNSIGNED OLD NEW
    local got
    got=$(first_unsigned "$STATE/signers" "$2" "$3")
    if [ "$got" != "$1" ]; then
        echo "FAIL: $2..$3: expected unsigned ${1:-none}, got ${got:-none}"
        failed=1
    fi
}
base=$(commit key base)
good1=$(commit key one)
good2=$(commit key two)
signed "" "$base" "$good2"
hole=$(commit none unsigned)
top=$(commit key signed-on-top)
signed "$hole" "$base" "$top"
signed "" "$base" "$good2"
foreign=$(commit other foreign-key)
signed "$foreign" "$top" "$foreign"

# main written anew: the same files under a new signed commit are taken, other files or no signature are not.
rewrite() {  # rewrite EXPECTED(yes|no) OLD NEW
    local got=no
    same_files "$STATE/signers" "$2" "$3" && got=yes
    if [ "$got" != "$1" ]; then
        echo "FAIL: rewrite $2 -> $3: expected $1, got $got"
        failed=1
    fi
}
echo a > "$W/a.txt" && git -C "$W" add a.txt
deployed=$(commit key with-a-file)
tree=$($G rev-parse "$deployed^{tree}")
fresh=$(git -C "$W" -c user.name=t -c user.email=t@t -c gpg.format=ssh -c user.signingkey="$STATE/key" \
    commit-tree -S -m fresh "$tree")
rewrite yes "$deployed" "$fresh"
unsigned_fresh=$(git -C "$W" -c user.name=t -c user.email=t@t commit-tree -m fresh "$tree")
rewrite no "$deployed" "$unsigned_fresh"
foreign_fresh=$(git -C "$W" -c user.name=t -c user.email=t@t -c gpg.format=ssh -c user.signingkey="$STATE/other" \
    commit-tree -S -m fresh "$tree")
rewrite no "$deployed" "$foreign_fresh"
other_tree=$($G rev-parse "$base^{tree}")
changed=$(git -C "$W" -c user.name=t -c user.email=t@t -c gpg.format=ssh -c user.signingkey="$STATE/key" \
    commit-tree -S -m changed "$other_tree")
rewrite no "$deployed" "$changed"

[ "$failed" = 0 ] && echo "auto-deploy gate: all checks passed"
exit "$failed"
