#!/bin/bash
# Tests of scripts/server/projects/autodeploy.sh: signed commits that continue the history are deployed, a main
# written anew with the same files is taken without a deploy, anything else is refused.
#
#   bash scripts/dev/test_projects_autodeploy.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
G="git -c user.name=t -c user.email=t@t -c gpg.format=ssh -c gpg.ssh.program=ssh-keygen -c user.signingkey=$T/key"
ssh-keygen -q -t ed25519 -N '' -f "$T/key"
echo "t namespaces=\"git\" $(cat "$T/key.pub")" > "$T/signers"
git init -q -b main "$T/remote"
(cd "$T/remote" && $G commit -q -S --allow-empty -m one && echo a > f && git add f && $G commit -q -S -m two)
base=$(git -C "$T/remote" rev-parse HEAD~1)
failed=0
run() {
    OLYMP_APP="$T/app" OLYMP_REMOTE="$T/remote" OLYMP_SIGNERS="$T/signers" OLYMP_PAUSED="$T/none" \
        OLYMP_AUTODEPLOY_STATE="$T/state" OLYMP_BASE="$base" bash "$ROOT/scripts/server/projects/autodeploy.sh" \
        > "$T/out" 2>&1
}
check() {
    if ! eval "$2"; then
        echo "FAIL: $1"
        sed 's/^/    /' "$T/out"
        failed=1
    fi
}
newmain() {  # newmain MESSAGE: one signed commit of the current files in place of the history
    local c
    c=$(cd "$T/remote" && $G commit-tree -S "$(git write-tree)" -m "$1") && git -C "$T/remote" reset -q --hard "$c"
    echo "$c"
}

run
check "a signed continuation is deployed" \
    '[ "$(cat "$T/state/deployed-revision")" = "$(git -C "$T/remote" rev-parse HEAD)" ] && [ -f "$T/app/f" ]'
clean=$(newmain clean)
run
check "a main written anew with the same files is taken" \
    '[ "$(cat "$T/state/deployed-revision")" = "$clean" ] && grep -q "taken without a deploy" "$T/out"'
echo b > "$T/remote/f"
git -C "$T/remote" add f
other=$(newmain other)
run
check "a new history with other files is refused" \
    '[ "$(cat "$T/state/deployed-revision")" = "$clean" ] && [ -f "$T/state/refused-${other:0:9}" ]'

[ "$failed" = 0 ] && echo "projects autodeploy: all tests passed"
exit $failed
